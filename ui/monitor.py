"""常驻监控的快照、稳定性判定与差异计算。

GUI 线程只负责定时调度和把结果应用到界面上；目录枚举、stat 和差异
计算都在 MonitorScanWorker 所在的后台线程里完成，网络盘/大目录也不会
卡住主线程。

稳定性规则：
- 指纹使用 st_mtime_ns + st_size，避免 float mtime 的精度问题；
- 文件必须在连续两张快照里指纹一致（稳定）才会被交给检查 Worker；
- 检查失败（Worker 异常或单个文件 status=error）时不写入 known，
  留在 pending 里，下一轮继续重试；
- 只有检查成功的结果才写入 known，避免"先记 known 再检查"。
"""

from __future__ import annotations

import os
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional, Tuple

from PySide2.QtCore import QObject, QThread, Signal

from core.scanner import collect_models

RECENT_MINUTES = 10
_DEBUG = bool(os.environ.get("FPC_MONITOR_DEBUG"))


def debug_log(message: str) -> None:
    """设置 FPC_MONITOR_DEBUG=1 时，把快照线程/耗时写到临时日志，便于排查。"""
    if not _DEBUG:
        return
    try:
        log = Path(tempfile.gettempdir()) / "fpc_inspect_monitor.log"
        with open(log, "a", encoding="utf-8") as fh:
            fh.write(f"{time.strftime('%H:%M:%S')} [{threading.current_thread().name}] {message}\n")
    except Exception:
        pass


@dataclass(frozen=True)
class FileStamp:
    """文件指纹：纳秒级修改时间 + 字节大小。"""

    mtime_ns: int
    size: int

    @classmethod
    def from_stat(cls, st) -> "FileStamp":
        return cls(int(st.st_mtime_ns), int(st.st_size))


@dataclass
class SnapshotEntry:
    model: str
    version: str
    path: Path
    kind: str
    all_drl: tuple
    stamp: FileStamp

    def item(self):
        """转成 core.service.check_items 需要的元组。"""
        return (self.model, self.version, self.path, self.kind, list(self.all_drl))


@dataclass
class MonitorPlan:
    """一张快照算出来的增量计划。"""

    items: list = field(default_factory=list)
    stamps: dict = field(default_factory=dict)   # 本次要检查的 key -> 快照指纹
    pending: dict = field(default_factory=dict)  # 快照后仍待检查/待稳定的 key -> 指纹
    removed: list = field(default_factory=list)  # 已从目录消失、需要从 known 移除的 key
    total: int = 0


@dataclass
class SnapshotBundle:
    """后台快照线程回传的完整结果。"""

    snapshot: dict = field(default_factory=dict)
    plan: Optional[MonitorPlan] = None
    # stat 失败的文件：[(path, 原因)]，界面据此提示"暂时无法读取"。
    diagnostics: list = field(default_factory=list)
    # prime 模式下由后台线程算好的启动基线
    baseline_known: dict = field(default_factory=dict)
    baseline_pending: dict = field(default_factory=dict)
    recent_count: int = 0
    elapsed_ms: float = 0.0
    thread_name: str = ""


@dataclass
class MonitorState:
    """监控状态。known 只保存"检查成功"的指纹；pending 保存候选/重试文件。"""

    known: dict = field(default_factory=dict)
    pending: dict = field(default_factory=dict)

    def reset(self) -> None:
        self.known.clear()
        self.pending.clear()

    def apply_plan(self, plan: MonitorPlan) -> None:
        for key in plan.removed:
            self.known.pop(key, None)
        self.pending = dict(plan.pending)

    def mark_checked(self, key: str, stamp: FileStamp) -> None:
        """检查成功后才写 known；pending 里同一指纹可以清掉。"""
        self.known[key] = stamp
        if self.pending.get(key) == stamp:
            self.pending.pop(key, None)

    def known_copy(self) -> dict:
        return dict(self.known)

    def pending_copy(self) -> dict:
        return dict(self.pending)


class MonitorCancelled(Exception):
    """后台快照被 requestInterruption 取消。"""


def collect_snapshot(root, should_cancel: Optional[Callable[[], bool]] = None) -> Tuple[dict, list]:
    """枚举目录并生成 ({str(path): SnapshotEntry}, [(path, 原因)])。

    stat 失败的文件不再静默丢弃，而是进入 diagnostics 交给界面提示；
    entries 只包含能读到状态的稳定候选文件。

    这是阻塞操作，只能在后台线程调用。
    """
    root_path = Path(root)
    if not root_path.is_dir():
        raise FileNotFoundError(f"扫描目录不存在：{root_path}")
    models = collect_models(root_path)
    entries: dict = {}
    diagnostics: list = []
    for mf in models:
        if should_cancel is not None and should_cancel():
            raise MonitorCancelled()
        all_drl = tuple(mf.drl)
        groups = (("jg", mf.jg), ("gerber", mf.gerber), ("drl", mf.drl))
        for kind, paths in groups:
            for path in paths:
                if should_cancel is not None and should_cancel():
                    raise MonitorCancelled()
                try:
                    st = path.stat()
                except OSError as exc:
                    diagnostics.append((path, f"无法读取文件状态：{exc}"))
                    continue
                entries[str(path)] = SnapshotEntry(
                    model=mf.model,
                    version=mf.version,
                    path=path,
                    kind=kind,
                    all_drl=all_drl,
                    stamp=FileStamp.from_stat(st),
                )
    return entries, diagnostics


def plan_snapshot(known: dict, pending: dict, snapshot: dict) -> MonitorPlan:
    """纯函数：比较上一轮状态和本张快照，算出需要检查的稳定文件。

    known 中的指纹表示检查已成功，完全相同的文件直接跳过；
    pending 中已有相同指纹，说明这是连续第二张快照，文件稳定，可以检查。
    """
    next_pending: dict = {}
    items: list = []
    stamps: dict = {}
    for key, entry in snapshot.items():
        stamp = entry.stamp
        if known.get(key) == stamp:
            continue
        if pending.get(key) == stamp:
            items.append(entry.item())
            stamps[key] = stamp
        next_pending[key] = stamp
    removed = [key for key in known if key not in snapshot]
    return MonitorPlan(items=items, stamps=stamps, pending=next_pending,
                       removed=removed, total=len(snapshot))


def prime_state(state: MonitorState, snapshot: dict,
                recent_minutes: int = RECENT_MINUTES,
                now_ns: Optional[int] = None) -> int:
    """用启动时的第一张快照建立基线。

    历史文件直接进 known（不重复检查）；最近修改过的文件只进 pending，
    等下一张快照确认稳定后再检查。返回最近文件数量。
    """
    now_ns = time.time_ns() if now_ns is None else now_ns
    cutoff = now_ns - int(recent_minutes * 60 * 1_000_000_000)
    state.reset()
    for key, entry in snapshot.items():
        if entry.stamp.mtime_ns >= cutoff:
            state.pending[key] = entry.stamp
        else:
            state.known[key] = entry.stamp
    return len(state.pending)


class MonitorScanWorker(QObject):
    """后台线程任务：枚举目录 + 生成快照 + 计算差异。

    信号签名与 ui.main_window.Worker 保持一致，主窗口可以复用同一套
    线程生命周期管理。prime=True 时只回传快照，不做增量计划。
    """

    finished = Signal(int, object)
    failed = Signal(int, str)

    def __init__(self, root, known=None, pending=None, scan_id: int = 0,
                 prime: bool = False, recent_minutes: int = RECENT_MINUTES):
        super().__init__()
        self.root = root
        self._known = dict(known or {})
        self._pending = dict(pending or {})
        self.scan_id = int(scan_id)
        self.prime = bool(prime)
        self.recent_minutes = int(recent_minutes)

    @staticmethod
    def _should_cancel() -> bool:
        return QThread.currentThread().isInterruptionRequested()

    def run(self) -> None:
        started = time.perf_counter()
        try:
            snapshot, diagnostics = collect_snapshot(self.root, self._should_cancel)
            baseline = None
            recent = 0
            if self.prime:
                # 启动基线也在这里算，避免主线程遍历大目录的快照字典。
                baseline = MonitorState()
                recent = prime_state(baseline, snapshot, self.recent_minutes)
                plan = None
            else:
                plan = plan_snapshot(self._known, self._pending, snapshot)
            bundle = SnapshotBundle(
                snapshot=snapshot,
                plan=plan,
                diagnostics=diagnostics,
                baseline_known=baseline.known if baseline is not None else {},
                baseline_pending=baseline.pending if baseline is not None else {},
                recent_count=recent,
                elapsed_ms=(time.perf_counter() - started) * 1000.0,
                thread_name=threading.current_thread().name,
            )
        except MonitorCancelled:
            debug_log(f"snapshot scan#{self.scan_id} cancelled")
            self.failed.emit(self.scan_id, "已取消")
            return
        except Exception as exc:
            debug_log(f"snapshot scan#{self.scan_id} failed: {type(exc).__name__}: {exc}")
            self.failed.emit(self.scan_id, f"{type(exc).__name__}: {exc}")
            return
        debug_log(
            f"snapshot scan#{self.scan_id} files={len(snapshot)} "
            f"unreadable={len(diagnostics)} "
            f"items={len(plan.items) if plan is not None else 0} "
            f"recent={bundle.recent_count} "
            f"elapsed={bundle.elapsed_ms:.0f}ms"
        )
        self.finished.emit(self.scan_id, bundle)

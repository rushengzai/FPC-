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
import re
import tempfile
import threading
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable, Optional, Tuple

from PySide2.QtCore import QObject, QThread, Signal

from core import checks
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
    """文件指纹：纳秒级修改时间 + 字节大小 + 影响结论的外部依赖。"""

    mtime_ns: int
    size: int
    # 依赖指纹：比例 DRL 的 1:1 基准、连片 gko1 依赖的 gko2 是否存在，
    # 以及顶层/底层 JG 的 GKO 和配对层参考文件。
    # 依赖变化时即使文件自身没改，也要在依赖稳定后重新检查。
    deps: tuple = ()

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


def _drill_deps(path: Path, all_drill: tuple, stamps: dict) -> tuple:
    """比例钻带依赖实际选中的 1:1 基准文件指纹；非比例文件无依赖。"""
    if not checks.is_ratio_drill(path.name):
        return ()
    base = checks.drill_base_for(path, all_drill)
    if base is None:
        return ("drill_base", None)
    stamp = stamps.get(str(base))
    if stamp is None:
        return ("drill_base", str(base), "unreadable")
    return ("drill_base", str(base), stamp.mtime_ns, stamp.size)


def _connector_deps(path: Path, sibling_cache: dict) -> tuple:
    """连片模式下 gko1 是否检查取决于同目录有没有 gko2；gko2 增删必须触发重检。"""
    stem = path.stem.lower()
    if "gko" not in stem or "gko1" not in stem:
        return ()
    names = checks.sibling_dxf_names(path.parent, sibling_cache)
    return ("gko2", any("gko2" in n.lower() for n in names))


def _reference_deps(path: Path, sibling_cache: dict, stamps: dict) -> tuple:
    """返回板向和字向判定所依赖的同目录文件指纹。

    这里只枚举依赖文件并读取已有 stat 结果，不解析 DXF。GKO 或配对层新增、删除、
    修改时，依赖元组变化，监控会重新检查当前 JG 文件。
    """
    name = path.name.lower()
    if not (("cb" in name) or ("ct" in name) or ("ym-1" in name) or
            ("ym1" in name) or ("ym-2" in name) or ("ym2" in name)):
        return ()

    cache_key = ("reference", str(path.parent), path.suffix.lower())
    siblings = sibling_cache.get(cache_key)
    if siblings is None:
        try:
            siblings = tuple(
                p for p in path.parent.iterdir()
                if p.is_file() and p.suffix.lower() == path.suffix.lower())
        except OSError:
            return ()
        sibling_cache[cache_key] = siblings
    low_stem = path.stem.lower()
    model = re.split(r"[-_ ](?:cb|ct|ym|gko)", low_stem, maxsplit=1)[0].strip("-_ ")
    candidates = []

    for sibling in siblings:
        if sibling == path:
            continue
        sibling_name = sibling.name.lower()
        if "gko" in sibling.stem.lower() and (not model or model in sibling_name):
            candidates.append(("board", sibling))

    pair_stems = []
    if "ym-2" in low_stem:
        idx = low_stem.index("ym-2")
        pair_stems.append(low_stem[:idx] + "ym-1" + low_stem[idx + 4:])
    elif "ym-1" in low_stem:
        idx = low_stem.index("ym-1")
        pair_stems.append(low_stem[:idx] + "ym-2" + low_stem[idx + 4:])
    elif "ym2" in low_stem:
        idx = low_stem.index("ym2")
        pair_stems.append(low_stem[:idx] + "ym1" + low_stem[idx + 3:])
    elif "ym1" in low_stem:
        idx = low_stem.index("ym1")
        pair_stems.append(low_stem[:idx] + "ym2" + low_stem[idx + 3:])
    elif "cb" in low_stem:
        idx = low_stem.index("cb")
        pair_stems.append(low_stem[:idx] + "ct" + low_stem[idx + 2:])
    elif "ct" in low_stem:
        idx = low_stem.index("ct")
        pair_stems.append(low_stem[:idx] + "cb" + low_stem[idx + 2:])

    for sibling in siblings:
        if sibling.stem.lower() in pair_stems:
            candidates.append(("pair", sibling))

    deps = []
    for kind, dependency in sorted(candidates, key=lambda item: (item[0], str(item[1]).lower())):
        stamp = stamps.get(str(dependency))
        if stamp is not None:
            deps.append((kind, str(dependency), stamp.mtime_ns, stamp.size))
    return tuple(deps)


def collect_snapshot(root, should_cancel: Optional[Callable[[], bool]] = None,
                     connector_mode: bool = False) -> Tuple[dict, list]:
    """枚举目录并生成 ({str(path): SnapshotEntry}, [(path, 原因)])。

    stat 失败的文件不再静默丢弃，而是进入 diagnostics 交给界面提示；
    entries 只包含能读到状态的稳定候选文件。

    依赖指纹（第二遍计算）：比例 DRL 依赖实际选中的 1:1 基准，连片模式下 gko1
    依赖同目录有没有 gko2，顶层/底层 JG 依赖同目录的 GKO 和配对层文件。依赖变化
    会让指纹变化，从而触发重检。

    这是阻塞操作，只能在后台线程调用。
    """
    root_path = Path(root)
    if not root_path.is_dir():
        raise FileNotFoundError(f"扫描目录不存在：{root_path}")
    models = collect_models(root_path)
    entries: dict = {}
    diagnostics: list = []
    stamps: dict = {}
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
                stamp = FileStamp.from_stat(st)
                stamps[str(path)] = stamp
                entries[str(path)] = SnapshotEntry(
                    model=mf.model,
                    version=mf.version,
                    path=path,
                    kind=kind,
                    all_drl=all_drl,
                    stamp=stamp,
                )
    # 第二遍：依赖文件用第一遍的指纹，不重复 stat；依赖未变时指纹不变，不会重复排队。
    sibling_cache: dict = {}
    for mf in models:
        all_drl = tuple(mf.drl)
        for kind, paths in (("jg", mf.jg), ("gerber", mf.gerber), ("drl", mf.drl)):
            for path in paths:
                if should_cancel is not None and should_cancel():
                    raise MonitorCancelled()
                deps = ()
                if kind == "drl":
                    deps = _drill_deps(path, all_drl, stamps)
                elif kind == "jg" and connector_mode:
                    deps = _connector_deps(path, sibling_cache)
                if kind == "jg":
                    deps = deps + _reference_deps(path, sibling_cache, stamps)
                if deps:
                    # 第一遍 stat 失败的文件没有条目：保留诊断，本轮不为它附加依赖
                    entry = entries.get(str(path))
                    if entry is None:
                        continue
                    entry.stamp = replace(entry.stamp, deps=deps)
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
                 prime: bool = False, recent_minutes: int = RECENT_MINUTES,
                 connector_mode: bool = False):
        super().__init__()
        self.root = root
        self._known = dict(known or {})
        self._pending = dict(pending or {})
        self.scan_id = int(scan_id)
        self.prime = bool(prime)
        self.recent_minutes = int(recent_minutes)
        self.connector_mode = bool(connector_mode)

    @staticmethod
    def _should_cancel() -> bool:
        return QThread.currentThread().isInterruptionRequested()

    def run(self) -> None:
        started = time.perf_counter()
        try:
            snapshot, diagnostics = collect_snapshot(
                self.root, self._should_cancel, self.connector_mode)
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

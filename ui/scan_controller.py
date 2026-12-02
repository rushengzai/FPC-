"""后台扫描任务的线程生命周期：任务 ID、QThread/Worker 管理、取消与收尾。

MainWindow 只负责提交任务、接收结果/失败信号；"当前任务是否仍然有效"
统一由自增的 scan_id 判断，迟到的旧结果一律丢弃。
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from PySide2.QtCore import QObject, QThread, Signal

from core.service import ScanCancelledError, check_items, scan_and_check

def _log_exception(exc: BaseException) -> None:
    import traceback
    try:
        log = Path(tempfile.gettempdir()) / "fpc_inspect_error.log"
        with open(log, "a", encoding="utf-8") as fh:
            fh.write("\n--- worker ---\n")
            traceback.print_exception(type(exc), exc, exc.__traceback__, file=fh)
    except Exception:
        pass


class Worker(QObject):
    finished = Signal(int, object)
    failed = Signal(int, str)
    progress = Signal(int, int, int, str)
    cancelled = Signal(int)

    def __init__(self, root=None, connector=False, minutes=None, preview_dir=None, items=None,
                 scan_id=0, board_width=250.0):
        super().__init__()
        self.root = root
        self.connector = connector
        self.minutes = minutes
        self.board_width = float(board_width)
        self.preview_dir = preview_dir
        self.items = items
        self.scan_id = scan_id

    def run(self):
        def _on_progress(done, total, stage_text):
            self.progress.emit(self.scan_id, int(done), int(total), str(stage_text))

        def _is_cancelled():
            thread = QThread.currentThread()
            return bool(thread is not None and thread.isInterruptionRequested())

        try:
            if self.items is not None:
                results = check_items(self.items, self.connector, Path(self.preview_dir),
                                      board_width=self.board_width, progress_cb=_on_progress,
                                      cancel_check=_is_cancelled)
            else:
                results = scan_and_check(self.root, self.connector, Path(self.preview_dir),
                                         self.minutes, board_width=self.board_width,
                                         progress_cb=_on_progress, cancel_check=_is_cancelled)
        except ScanCancelledError:
            self.cancelled.emit(self.scan_id)
            return
        except Exception as exc:
            _log_exception(exc)
            self.failed.emit(self.scan_id, f"{type(exc).__name__}: {exc}")
            return
        self.finished.emit(self.scan_id, results)


class ScanController(QObject):
    """当前后台任务的所有权：同一时间最多一个 QThread。"""

    state_changed = Signal()

    def __init__(self, owner: QObject):
        super().__init__(owner)
        self._owner = owner
        self._scan_seq = 0
        self._active_scan = 0
        self._thread = None  # type: QThread | None
        self._worker = None  # type: QObject | None
        self._task_kind = ""
        self._shutting_down = False

    # ------------------------------------------------------------ 状态
    @property
    def active_scan(self) -> int:
        return self._active_scan

    @property
    def task_kind(self) -> str:
        return self._task_kind

    @property
    def thread(self):
        return self._thread

    @property
    def busy(self) -> bool:
        return self._thread is not None

    @property
    def shutting_down(self) -> bool:
        return self._shutting_down

    @shutting_down.setter
    def shutting_down(self, value: bool) -> None:
        self._shutting_down = bool(value)

    def next_scan_id(self) -> int:
        self._scan_seq += 1
        self._active_scan = self._scan_seq
        return self._scan_seq

    def invalidate_active_scan(self) -> None:
        """让当前 session 失效：自增 id，之后到达的旧任务结果一律丢弃。"""
        self._scan_seq += 1
        self._active_scan = self._scan_seq

    def request_interruption(self) -> None:
        if self._thread is not None:
            self._thread.requestInterruption()

    # ------------------------------------------------------------ 生命周期
    def launch(self, worker, kind: str, on_finished, on_failed, on_progress=None,
               on_cancelled=None) -> bool:
        if self._thread is not None or self._shutting_down:
            return False
        self._task_kind = kind
        self._worker = worker
        thread = QThread(self._owner)
        self._thread = thread
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.finished.connect(on_finished)
        worker.failed.connect(on_failed)
        if on_progress is not None:
            worker.progress.connect(on_progress)
        if on_cancelled is not None:
            worker.cancelled.connect(on_cancelled)
        # 标准收尾链：结果信号 → thread.quit() → worker/thread deleteLater。
        # 完成回调跑在 GUI 线程，这里不能 wait()，否则会冻结界面。
        worker.finished.connect(thread.quit)
        worker.failed.connect(thread.quit)
        worker.finished.connect(worker.deleteLater)
        worker.failed.connect(worker.deleteLater)
        worker.cancelled.connect(thread.quit)
        worker.cancelled.connect(worker.deleteLater)
        thread.finished.connect(self._on_thread_finished)
        thread.finished.connect(thread.deleteLater)
        thread.start()
        return True

    def finish(self) -> None:
        """结果已回 GUI：只请求退出线程，deleteLater 由信号链收尾。"""
        if self._thread is not None:
            self._thread.quit()

    def _on_thread_finished(self) -> None:
        """线程真正退出后再清引用，避免 worker 在 deleteLater 前被 Python 回收。"""
        thread = self.sender()
        if thread is self._thread:
            self._thread = None
            self._worker = None
            self._task_kind = ""
            self.state_changed.emit()

    def wait_current_task(self, timeout_ms: int = 10000) -> None:
        """退出前停止并等待当前后台任务，避免销毁仍在运行的 QThread。"""
        thread = self._thread
        self._thread = None
        self._task_kind = ""
        if thread is not None:
            thread.requestInterruption()
            thread.quit()
            if not thread.wait(timeout_ms):
                _log_exception(RuntimeError("退出时后台线程未在超时内结束"))
                # 最后手段：只在进程退出路径使用，避免 Qt 销毁运行中的 QThread。
                thread.terminate()
                thread.wait(1000)
        # 线程停下来之后才释放 worker，防止 Python 在 run() 执行期间回收对象。
        self._worker = None

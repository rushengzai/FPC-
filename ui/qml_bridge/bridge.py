"""QML 视图层的应用桥接：属性、命令与后台任务。

边界：
- 只认识 core 领域对象与 ui.scan_controller，不认识任何具体控件；
- 可写属性都带 notify 信号，QML 端可直接双向绑定；
- 后台扫描复用 ScanController，遵循「自增 scan_id 丢弃迟到结果」的约定。
"""

from __future__ import annotations

import time
from pathlib import Path

from PySide2.QtCore import Property, QObject, QUrl, Signal, Slot
from PySide2.QtGui import QDesktopServices
from PySide2.QtWidgets import QFileDialog

import config
from ui import status
from ui.qml_bridge.models import CheckListModel, FileListModel, status_kind
from ui.scan_controller import ScanController, Worker

SHIPPING_MODES = ("panel", "single")
TIME_RANGE_VALUES = (0, 7, 30)


class AppBridge(QObject):
    scanDirChanged = Signal()
    shippingModeChanged = Signal()
    boardWidthChanged = Signal()
    timeRangeChanged = Signal()
    scanningChanged = Signal()
    summaryChanged = Signal()
    currentChanged = Signal()
    errorOccurred = Signal(str)
    noticeOccurred = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._scan_dir = ""
        self._shipping = "panel"
        self._board_width = float(config.BOARD_WIDTH)
        self._time_range = None
        self._scanning = False
        self._scans = ScanController(self)
        self._previous = []
        self._results = []
        self._current = -1
        self._summary = "尚未扫描"
        self._scanned_at = ""
        self.files = FileListModel(self)
        self.checks = CheckListModel(self)
        self._load_last_root()

    def _load_last_root(self):
        try:
            last = config.load().get("last_root") or ""
        except Exception:
            last = ""
        if last:
            self._scan_dir = str(last)

    # ------------------------------------------------------------ 可写属性
    @Property(str, notify=scanDirChanged)
    def scanDir(self):
        return self._scan_dir

    @scanDir.setter
    def scanDir(self, value):
        value = str(value or "")
        if value != self._scan_dir:
            self._scan_dir = value
            self.scanDirChanged.emit()

    @Property(str, notify=shippingModeChanged)
    def shippingMode(self):
        return self._shipping

    @shippingMode.setter
    def shippingMode(self, value):
        value = value if value in SHIPPING_MODES else "panel"
        if value != self._shipping:
            self._shipping = value
            self.shippingModeChanged.emit()

    @Property(float, notify=boardWidthChanged)
    def boardWidth(self):
        return self._board_width

    @boardWidth.setter
    def boardWidth(self, value):
        value = float(value)
        if abs(value - self._board_width) > 1e-6:
            self._board_width = value
            self.boardWidthChanged.emit()

    @Property(int, notify=timeRangeChanged)
    def timeRange(self):
        """0 = 全部时间，其余为天数。"""
        return 0 if self._time_range is None else int(self._time_range // (24 * 60))

    @timeRange.setter
    def timeRange(self, value):
        days = int(value)
        if days not in TIME_RANGE_VALUES:
            days = 0
        minutes = None if days == 0 else days * 24 * 60
        if minutes != self._time_range:
            self._time_range = minutes
            self.timeRangeChanged.emit()

    # ------------------------------------------------------------ 只读状态
    @Property(bool, notify=scanningChanged)
    def scanning(self):
        return self._scanning

    @Property(str, notify=summaryChanged)
    def summary(self):
        return self._summary

    @Property(str, notify=summaryChanged)
    def scannedAt(self):
        return self._scanned_at

    @Property(int, notify=currentChanged)
    def currentIndex(self):
        return self._current

    @Property(int, notify=summaryChanged)
    def totalFiles(self):
        return len(self._results)

    @Property(str, notify=currentChanged)
    def currentTitle(self):
        result = self._current_result()
        if result is None:
            return "尚未选择文件"
        return "检查项明细 · %s %s %s" % (result.model, result.version, result.path.name)

    @Property(str, notify=currentChanged)
    def currentBreadcrumb(self):
        result = self._current_result()
        if result is None:
            return ""
        return "%s / %s" % (result.model, result.version)

    @Property(str, notify=currentChanged)
    def currentStatusText(self):
        result = self._current_result()
        return status.file_status_text(result) if result is not None else ""

    @Property(str, notify=currentChanged)
    def currentStatusKind(self):
        result = self._current_result()
        return status_kind(status.file_status_text(result)) if result is not None else "na"

    @Property(str, notify=currentChanged)
    def previewSource(self):
        result = self._current_result()
        if result is None or result.preview is None:
            return ""
        try:
            return QUrl.fromLocalFile(str(result.preview)).toString()
        except Exception:
            return ""

    @Property(bool, notify=currentChanged)
    def hasSelection(self):
        return self._current_result() is not None

    @Property(int, notify=summaryChanged)
    def countOk(self):
        return self._count("ok")

    @Property(int, notify=summaryChanged)
    def countBad(self):
        return self._count("bad")

    @Property(int, notify=summaryChanged)
    def countWarn(self):
        return self._count("warn")

    @Property(int, notify=summaryChanged)
    def countNa(self):
        return self._count("na")

    @Property(str, notify=scanningChanged)
    def scanButtonText(self):
        if self._scanning:
            return "扫描中…"
        return "重新扫描" if self._results else "扫描"

    # ------------------------------------------------------------ 内部
    def _current_result(self):
        return self.files.result_at(self._current)

    def _count(self, kind):
        return sum(1 for r in self._results
                   if status_kind(status.file_status_text(r)) == kind)

    def _refresh_summary(self, prefix=""):
        if not self._results:
            self._summary = prefix or "尚未扫描"
        else:
            self._summary = "共扫描 %d 个文件，合格 %d 个，不合格 %d 个" % (
                len(self._results), self._count("ok"), self._count("bad"))
        self.summaryChanged.emit()

    def _set_current(self, row):
        if row == self._current:
            return
        self._current = row
        result = self.files.result_at(row)
        self.checks.set_checks(result.checks if result is not None else [])
        self.currentChanged.emit()

    # ------------------------------------------------------------ 命令
    @Slot()
    def browseScanDir(self):
        start = self._scan_dir or str(Path.home())
        chosen = QFileDialog.getExistingDirectory(None, "选择扫描目录", start)
        if chosen:
            self.scanDir = chosen

    @Slot()
    def startScan(self):
        if self._scanning or self._scans.busy:
            self.noticeOccurred.emit("正在检查，请稍候…")
            return
        root = self._scan_dir.strip()
        if not root or not Path(root).is_dir():
            self.errorOccurred.emit("路径无效：请选择存在的扫描目录。")
            return
        self._scanning = True
        self.scanningChanged.emit()
        self._refresh_summary("扫描中…")
        self.checks.set_checks([])
        preview_dir = config.config_dir() / "preview"
        try:
            preview_dir.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
        worker = Worker(
            root,
            self._shipping == "panel",
            self._time_range,
            str(preview_dir),
            scan_id=self._scans.next_scan_id(),
            board_width=self._board_width,
        )
        if not self._scans.launch(worker, "scan", self._on_done, self._on_failed):
            self._scanning = False
            self.scanningChanged.emit()
            self.errorOccurred.emit("扫描任务未能启动。")

    @Slot(int)
    def selectRow(self, row):
        self._set_current(int(row))

    @Slot()
    def nextAbnormal(self):
        total = len(self._results)
        if total == 0:
            return
        for offset in range(1, total + 1):
            row = (self._current + offset) % total
            result = self.files.result_at(row)
            if result is not None and status.is_actionable(result):
                self._set_current(row)
                return
        self.noticeOccurred.emit("本轮没有待复核文件。")

    @Slot()
    def openInFolder(self):
        result = self._current_result()
        if result is not None:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(result.path.parent)))

    @Slot()
    def openScanDir(self):
        if self._scan_dir and Path(self._scan_dir).is_dir():
            QDesktopServices.openUrl(QUrl.fromLocalFile(self._scan_dir))

    # ------------------------------------------------------------ 回调
    def _on_failed(self, scan_id, message):
        self._scans.finish()
        if scan_id != self._scans.active_scan:
            return
        self._scanning = False
        self.scanningChanged.emit()
        self._refresh_summary("扫描失败")
        self.errorOccurred.emit("扫描失败：%s" % message)

    def _on_done(self, scan_id, results):
        self._scans.finish()
        if scan_id != self._scans.active_scan:
            return
        self._scanning = False
        self.scanningChanged.emit()
        results = list(results or [])
        labels = status.compare_rounds(self._previous, results)
        self._results = results
        self._previous = list(results)
        self.files.set_results(results, labels)
        self._scanned_at = time.strftime("%H:%M:%S")
        self._refresh_summary()
        self._current = -1
        first = status.first_actionable_row(results)
        self._set_current(first if first >= 0 else (0 if results else -1))
        self.currentChanged.emit()
        if results:
            self.noticeOccurred.emit("扫描完成，共 %d 个文件" % len(results))

    def shutdown(self):
        try:
            self._scans.shutting_down = True
            self._scans.wait_current_task(5000)
        except Exception:
            pass

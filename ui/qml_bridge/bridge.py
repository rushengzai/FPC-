"""QML 视图层的应用桥接：属性、命令与后台任务。

边界：
- 只认识 core 领域对象与 ui.scan_controller，不认识任何具体控件；
- 可写属性都带 notify 信号，QML 端可直接双向绑定；
- 后台扫描复用 ScanController，遵循「自增 scan_id 丢弃迟到结果」的约定。
"""

from __future__ import annotations

import logging
import tempfile
import time
from collections import OrderedDict
from pathlib import Path

from PySide2.QtCore import Property, QObject, QUrl, Signal, Slot
from PySide2.QtGui import QDesktopServices
from PySide2.QtWidgets import QApplication, QFileDialog

import config
from core import nesting, vector_scene
from core.render import render_dxf
from ui import status
from ui.autostart import set_autostart
from ui.qml_bridge.models import CheckListModel, FileListModel, status_kind
from ui.scan_controller import ScanController, Worker

SHIPPING_MODES = ("panel", "single")
TIME_RANGE_VALUES = (0, 7, 30)
NOTIFY_MODES = ("balloon", "dialog", "off")
logger = logging.getLogger(__name__)


def _preview_directory() -> Path:
    candidates = []
    try:
        candidates.append(config.config_dir() / "preview")
    except OSError:
        pass
    candidates.append(Path(tempfile.gettempdir()) / "fpc_inspect_preview")
    for candidate in candidates:
        try:
            candidate.mkdir(parents=True, exist_ok=True)
            probe = candidate / ".write-test"
            probe.write_bytes(b"")
            probe.unlink()
            return candidate
        except OSError:
            continue
    raise OSError("没有可写的预览图目录")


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
    nestingChanged = Signal()
    scanCompleted = Signal(object)
    settingsDefaultPathChanged = Signal()
    settingsNotifyIndexChanged = Signal()
    settingsAutoStartChanged = Signal()
    appVersionChanged = Signal()
    introAvailableChanged = Signal()
    scanProgressChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._scan_dir = ""
        self._shipping = "panel"
        self._board_width = float(config.BOARD_WIDTH)
        self._time_range = None
        self._scanning = False
        self._scan_progress = 0.0
        self._scan_indeterminate = False
        self._scan_done = 0
        self._scan_total = 0
        self._scan_stage_text = ""
        self._scan_cancelled = False
        self._scans = ScanController(self)
        self._previous = []
        self._results = []
        self._current = -1
        self._summary = "尚未扫描"
        self._scanned_at = ""
        self._nesting_source = ""
        self._nesting_preview = ""
        self._nesting_preview_png = ""
        self._nesting_preview_revision = 0
        self._nesting_scene_revision = 0
        self._vector_scenes = {}
        self._preview_scene_revision = 0
        self._has_preview_scene = False
        self._preview_scene_cache = OrderedDict()
        self._nesting_unit_width = 0.0
        self._nesting_unit_height = 0.0
        self._nesting_result = {}
        self._nesting_plan = None
        self._settings_default_path = str(Path.home() / "Desktop")
        self._settings_notify = "balloon"
        self._settings_auto_start = False
        self._app_version = self._resolve_app_version()
        self._intro_available = False
        self.files = FileListModel(self)
        self.checks = CheckListModel(self)
        self._load_last_root()

    def _load_last_root(self):
        try:
            cfg = config.load()
        except Exception:
            cfg = dict(config.DEFAULT)
        last = cfg.get("last_root") or ""
        if last:
            self._scan_dir = str(last)
            self._settings_default_path = str(last)
        self._settings_notify = cfg.get("notify", "balloon")
        self._settings_auto_start = bool(cfg.get("auto_start"))
        seen = set(cfg.get("seen_intro_versions") or [])
        self._intro_available = not self._app_version or self._app_version not in seen

    @staticmethod
    def _resolve_app_version():
        app = QApplication.instance()
        if app is not None:
            version = str(app.applicationVersion() or "").strip().lstrip("v")
            if version and version != "0.0.0+unknown":
                return version
        try:
            from build.version import VERSION
            return str(VERSION).strip().lstrip("v")
        except (ImportError, AttributeError):
            return ""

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

    @Property(str, notify=settingsDefaultPathChanged)
    def settingsDefaultPath(self):
        return self._settings_default_path

    @settingsDefaultPath.setter
    def settingsDefaultPath(self, value):
        value = str(value or "")
        if value != self._settings_default_path:
            self._settings_default_path = value
            self.settingsDefaultPathChanged.emit()

    @Property(int, notify=settingsNotifyIndexChanged)
    def settingsNotifyIndex(self):
        try:
            return NOTIFY_MODES.index(self._settings_notify)
        except ValueError:
            return 0

    @Property(bool, notify=settingsAutoStartChanged)
    def settingsAutoStart(self):
        return self._settings_auto_start

    @Property(str, notify=appVersionChanged)
    def appVersion(self):
        return self._app_version

    @Property(bool, notify=introAvailableChanged)
    def introAvailable(self):
        return self._intro_available

    # ------------------------------------------------------------ 只读状态
    @Property(bool, notify=scanningChanged)
    def scanning(self):
        return self._scanning

    @Property(float, notify=scanProgressChanged)
    def scanProgress(self):
        return self._scan_progress

    @Property(bool, notify=scanProgressChanged)
    def scanIndeterminate(self):
        return self._scan_indeterminate

    @Property(int, notify=scanProgressChanged)
    def scanDone(self):
        return self._scan_done

    @Property(int, notify=scanProgressChanged)
    def scanTotal(self):
        return self._scan_total

    @Property(str, notify=scanProgressChanged)
    def scanStageText(self):
        return self._scan_stage_text

    @Property(bool, notify=scanProgressChanged)
    def scanCancelled(self):
        return self._scan_cancelled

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
            preview = result.preview
            vector_preview = preview.with_suffix(".svg")
            if vector_preview.exists():
                preview = vector_preview
            return QUrl.fromLocalFile(str(preview)).toString()
        except Exception:
            return ""

    @Property(int, notify=currentChanged)
    def previewSceneRevision(self):
        return self._preview_scene_revision

    @Property(bool, notify=currentChanged)
    def hasPreviewScene(self):
        return self._has_preview_scene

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

    @Property(str, notify=nestingChanged)
    def nestingSource(self):
        return self._nesting_source

    @Property(str, notify=nestingChanged)
    def nestingPreview(self):
        return ""

    @Property(str, notify=nestingChanged)
    def nestingPreviewPng(self):
        return ""

    @Property(int, notify=nestingChanged)
    def nestingSceneRevision(self):
        return self._nesting_scene_revision

    @Property(float, notify=nestingChanged)
    def nestingUnitWidth(self):
        return self._nesting_unit_width

    @Property(float, notify=nestingChanged)
    def nestingUnitHeight(self):
        return self._nesting_unit_height

    @Property(str, notify=nestingChanged)
    def nestingResultText(self):
        result = self._nesting_result
        if not result:
            return ""
        return ("框宽 %.2f mm · 框高 %.2f mm · 图形 %d 个 · 间距 %.2f / %.2f mm · 余量 %.2f mm" %
                (result["board_width"], result["board_height"], result["quantity"],
                 result["spacing_x"], result["spacing_y"], result["margin"]))

    @Property(bool, notify=nestingChanged)
    def nestingReady(self):
        return self._nesting_plan is not None

    @Property(str, notify=scanningChanged)
    def scanButtonText(self):
        if self._scanning:
            return "扫描中…"
        return "重新扫描" if self._results else "扫描"

    @Slot()
    def chooseNestingFile(self):
        path, _filter = QFileDialog.getOpenFileName(
            None, "选择单件 DXF", self._scan_dir or str(Path.home()),
            "DXF 文件 (*.dxf)")
        if path:
            self.setNestingSource(path)

    @Slot(str)
    def setNestingSource(self, path):
        try:
            width, height, _source, _extents = nesting.inspect_source(Path(str(path)))
        except Exception as exc:
            self.errorOccurred.emit(str(exc))
            return
        self._nesting_source = str(path)
        self._nesting_unit_width = width
        self._nesting_unit_height = height
        self._nesting_plan = None
        self._nesting_result = {}
        self._nesting_preview = ""
        self._nesting_preview_png = ""
        self._vector_scenes.pop("nesting", None)
        self._nesting_scene_revision += 1
        self.nestingChanged.emit()

    @Slot(float, float, float, bool, bool, float, bool, int)
    def runNesting(self, spacing_x, spacing_y, margin, mirrored,
                   height_enabled, target_height, quantity_enabled, target_quantity):
        if not self._nesting_source:
            self._vector_scenes.pop("nesting", None)
            self._nesting_scene_revision += 1
            self.nestingChanged.emit()
            self.errorOccurred.emit("请先选择单件 DXF")
            return
        try:
            plan, _doc, scene = nesting.plan_and_build_scene(
                Path(self._nesting_source),
                float(spacing_x),
                float(spacing_y),
                float(margin),
                bool(mirrored),
                float(target_height) if height_enabled else None,
                int(target_quantity) if quantity_enabled else None,
            )
            self._nesting_plan = plan
            self._vector_scenes["nesting"] = scene
            self._nesting_result = {
                "board_width": plan.board_width,
                "board_height": plan.board_height,
                "quantity": plan.quantity,
                "spacing_x": plan.spacing_x,
                "spacing_y": plan.spacing_y,
                "margin": plan.margin,
            }
            self._nesting_preview = ""
            self._nesting_preview_png = ""
            self._nesting_scene_revision += 1
            self.nestingChanged.emit()
            self.noticeOccurred.emit("拼版完成")
        except Exception as exc:
            self._nesting_plan = None
            self._nesting_result = {}
            self._nesting_preview = ""
            self._nesting_preview_png = ""
            self._vector_scenes.pop("nesting", None)
            self._nesting_scene_revision += 1
            self.nestingChanged.emit()
            self.errorOccurred.emit(str(exc))

    def get_vector_scene(self, key):
        key = str(key)
        if key == "nesting":
            return self._vector_scenes.get("nesting")
        if key != "preview" or not self._has_preview_scene:
            return None
        result = self._current_result()
        if result is None or result.kind != "jg" or result.status not in ("bad", "error"):
            return None
        try:
            stat = Path(result.path).stat()
        except OSError:
            logger.warning("复核预览文件状态读取失败：%s", result.path,
                           exc_info=True)
            return None
        markers = vector_scene.collect_issue_markers(result.issues)
        cache_key = (str(result.path), stat.st_mtime_ns, stat.st_size, markers)
        cached = self._preview_scene_cache.get(cache_key)
        if cached is not None:
            self._preview_scene_cache.move_to_end(cache_key)
            return cached
        try:
            scene = vector_scene.load_file_vector_scene(
                result.path, result.issues)
        except Exception:
            logger.warning("复核预览场景加载失败：%s", result.path,
                           exc_info=True)
            return None
        self._preview_scene_cache[cache_key] = scene
        self._preview_scene_cache.move_to_end(cache_key)
        while len(self._preview_scene_cache) > 16:
            self._preview_scene_cache.popitem(last=False)
        return scene

    @Slot()
    def exportNesting(self):
        if self._nesting_plan is None:
            self.errorOccurred.emit("请先执行拼版")
            return
        try:
            nesting.export_plan(self._nesting_plan, Path(self._nesting_source))
            self.noticeOccurred.emit("已覆盖导出：%s" % self._nesting_source)
        except Exception as exc:
            self.errorOccurred.emit(str(exc))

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
        if row == self._current and row != -1:
            return
        self._current = row
        result = self.files.result_at(row)
        self.checks.set_checks(result.checks if result is not None else [])
        self._has_preview_scene = bool(
            result is not None and result.kind == "jg" and
            result.status in ("bad", "error"))
        self._preview_scene_revision += 1
        self.currentChanged.emit()

    # ------------------------------------------------------------ 命令
    @Slot()
    def browseScanDir(self):
        start = self._scan_dir or str(Path.home())
        chosen = QFileDialog.getExistingDirectory(None, "选择扫描目录", start)
        if chosen:
            self.scanDir = chosen

    @Slot()
    def browseDefaultScanDir(self):
        start = self._settings_default_path or str(Path.home())
        chosen = QFileDialog.getExistingDirectory(None, "选择默认扫描路径", start)
        if chosen:
            self.settingsDefaultPath = chosen

    @Slot(str, int, bool, result=bool)
    def saveSettings(self, default_path, notify_index, auto_start):
        path = str(default_path or "").strip()
        try:
            index = int(notify_index)
        except (TypeError, ValueError):
            index = 0
        if index < 0 or index >= len(NOTIFY_MODES):
            index = 0
        notify = NOTIFY_MODES[index]
        cfg = config.load()
        cfg["last_root"] = path
        cfg["notify"] = notify
        cfg["auto_start"] = bool(auto_start)
        saved = config.save(cfg)
        try:
            auto_ok = set_autostart(bool(auto_start))
        except Exception:
            auto_ok = False
        self.settingsDefaultPath = path
        self._settings_notify = notify
        self._settings_auto_start = bool(auto_start)
        self.settingsNotifyIndexChanged.emit()
        self.settingsAutoStartChanged.emit()
        self.scanDir = path
        if not saved or not auto_ok:
            problems = []
            if not saved:
                problems.append("设置文件写入失败")
            if not auto_ok:
                problems.append("开机自启动注册失败")
            self.errorOccurred.emit("设置保存失败：%s" % "；".join(problems))
            return False
        self.noticeOccurred.emit("设置已保存")
        return True

    @Slot(result=bool)
    def markIntroSeen(self):
        if not self._app_version:
            self.errorOccurred.emit("当前版本号不可用，功能介绍确认未记录。")
            return False
        cfg = config.load()
        versions = list(cfg.get("seen_intro_versions") or [])
        if self._app_version not in versions:
            versions.append(self._app_version)
        cfg["seen_intro_versions"] = versions
        if not config.save(cfg):
            self.errorOccurred.emit("功能介绍确认记录写入失败，下次启动仍会显示。")
            return False
        if self._intro_available:
            self._intro_available = False
            self.introAvailableChanged.emit()
        return True

    @Slot()
    def startScan(self):
        if self._scanning or self._scans.busy:
            self.noticeOccurred.emit("正在检查，请稍候…")
            return
        root = self._scan_dir.strip()
        if not root or not Path(root).is_dir():
            self.errorOccurred.emit("路径无效：请选择存在的扫描目录。")
            return
        self._has_preview_scene = False
        self._preview_scene_revision += 1
        self.currentChanged.emit()
        self._scan_progress = 0.0
        self._scan_indeterminate = True
        self._scan_done = 0
        self._scan_total = 0
        self._scan_stage_text = "正在扫描目录…"
        self._scan_cancelled = False
        self.scanProgressChanged.emit()
        self._scanning = True
        self.scanningChanged.emit()
        self._refresh_summary("扫描中…")
        self.checks.set_checks([])
        try:
            preview_dir = _preview_directory()
        except OSError as exc:
            self._scanning = False
            self._scan_indeterminate = False
            self._scan_stage_text = ""
            self.scanProgressChanged.emit()
            self.scanningChanged.emit()
            self.errorOccurred.emit("预览图目录不可写：%s" % exc)
            return
        worker = Worker(
            root,
            self._shipping == "panel",
            self._time_range,
            str(preview_dir),
            scan_id=self._scans.next_scan_id(),
            board_width=self._board_width,
        )
        if not self._scans.launch(worker, "scan", self._on_done, self._on_failed,
                                  on_progress=self._on_progress,
                                  on_cancelled=self._on_cancelled):
            self._scanning = False
            self._scan_indeterminate = False
            self._scan_stage_text = ""
            self.scanProgressChanged.emit()
            self.scanningChanged.emit()
            self.errorOccurred.emit("扫描任务未能启动。")

    @Slot()
    def cancelScan(self):
        if not self._scanning and not self._scans.busy:
            return
        self._scan_cancelled = True
        self._scan_indeterminate = False
        self._scan_stage_text = "已取消扫描"
        self._scanning = False
        self._scans.request_interruption()
        self._scans.invalidate_active_scan()
        self.scanProgressChanged.emit()
        self.scanningChanged.emit()
        self.noticeOccurred.emit("已取消扫描")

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
    def _on_progress(self, scan_id, done, total, stage_text):
        if scan_id != self._scans.active_scan or self._scan_cancelled:
            return
        total = max(0, int(total))
        done = max(0, int(done))
        if total <= 0:
            self._scan_indeterminate = True
            self._scan_progress = 0.0
            self._scan_done = 0
            self._scan_total = 0
        else:
            self._scan_indeterminate = False
            self._scan_done = min(done, total)
            self._scan_total = total
            self._scan_progress = min(1.0, max(0.0, float(done) / float(total)))
        self._scan_stage_text = str(stage_text or "")
        self.scanProgressChanged.emit()

    def _on_failed(self, scan_id, message):
        self._scans.finish()
        if scan_id != self._scans.active_scan:
            return
        self._scan_indeterminate = False
        self._scan_stage_text = ""
        self._scanning = False
        self._has_preview_scene = False
        self._preview_scene_revision += 1
        self.scanProgressChanged.emit()
        self.currentChanged.emit()
        self.scanningChanged.emit()
        self._refresh_summary("扫描失败")
        self.errorOccurred.emit("扫描失败：%s" % message)

    def _on_done(self, scan_id, results):
        self._scans.finish()
        if scan_id != self._scans.active_scan:
            return
        results = list(results or [])
        if results or self._scan_total > 0:
            self._scan_progress = 1.0
            self._scan_indeterminate = False
            self._scan_done = max(self._scan_done, len(results))
            self._scan_total = max(self._scan_total, len(results))
            self._scan_stage_text = "扫描完成"
        else:
            self._scan_progress = 0.0
            self._scan_indeterminate = False
            self._scan_done = 0
            self._scan_total = 0
            self._scan_stage_text = ""
        self._scan_cancelled = False
        self._scanning = False
        self.scanProgressChanged.emit()
        self.scanningChanged.emit()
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
        self.scanCompleted.emit(results)
        if results:
            self.noticeOccurred.emit("扫描完成，共 %d 个文件" % len(results))

    def _on_cancelled(self, scan_id):
        self._scans.finish()
        if scan_id != self._scans.active_scan:
            return
        self._scan_cancelled = True
        self._scan_indeterminate = False
        self._scan_stage_text = "已取消扫描"
        self._scanning = False
        self._has_preview_scene = False
        self._preview_scene_revision += 1
        self.scanProgressChanged.emit()
        self.currentChanged.emit()
        self.scanningChanged.emit()

    def shutdown(self):
        try:
            self._scans.shutting_down = True
            self._scans.wait_current_task(5000)
        except Exception:
            pass

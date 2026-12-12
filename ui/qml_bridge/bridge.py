"""QML 视图层的应用桥接：属性、命令与后台任务。

边界：
- 只认识 core 领域对象与 ui.scan_controller，不认识任何具体控件；
- 可写属性都带 notify 信号，QML 端可直接双向绑定；
- 后台扫描复用 ScanController，遵循「自增 scan_id 丢弃迟到结果」的约定。
"""

from __future__ import annotations

import logging
import math
from copy import copy
import tempfile
import time
from pathlib import Path

from PySide2.QtCore import Property, QObject, QRunnable, QThreadPool, Qt, QUrl, Signal, Slot
from PySide2.QtGui import QDesktopServices
from PySide2.QtWidgets import QApplication, QFileDialog

import config
from app_common import MI_EDITION_GENERIC, MI_EDITION_XYTD, fpc_app_version
from core.lru import LRUCache
from core import nesting, service, vector_scene
from ui import status
from ui.autostart import is_autostart_enabled, set_autostart
from ui.qml_bridge.mi_bridge import MiBridge
from ui.qml_bridge.models import CheckListModel, FileFilterProxyModel, FileListModel
from ui.scan_controller import ScanController, Worker

SHIPPING_MODES = ("panel", "single")
TIME_RANGE_VALUES = (0, 7, 30)
_PREVIEW_KINDS = ("jg", "gerber")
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


class _PreviewTask(QRunnable):
    def __init__(self, request_id, key, result, completed):
        super().__init__()
        self.request_id = request_id
        self.key = key
        # render_fallback_preview 会写 preview。后台只操作快照，主线程校验请求后再发布。
        self.result = copy(result)
        self.completed = completed

    def run(self):
        scene = preview = None
        try:
            scene = vector_scene.load_file_vector_scene(self.result.path, self.result.issues)
        except Exception:
            logger.exception("复核预览场景加载失败：%s", self.result.path)
            if self.result.kind == "jg":
                try:
                    preview = service.render_fallback_preview(self.result, _preview_directory())
                except Exception:
                    logger.exception("回退预览生成失败：%s", self.result.path)
        self.completed.emit(self.request_id, self.key, scene, preview)


class AppBridge(QObject):
    previewSceneChanged = Signal()
    _previewCompleted = Signal(int, object, object, object)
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

    def __init__(self, parent=None, *, mi_db_path=None, mi_edition=MI_EDITION_XYTD):
        super().__init__(parent)
        self._mi_edition = mi_edition
        self.mi = MiBridge(self, db_path=mi_db_path, edition=mi_edition)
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
        self._results = []
        self._status_counts = {}
        self._current = -1
        self._summary = "尚未扫描"
        self._scanned_at = ""
        self._nesting_source = ""
        self._nesting_scene_revision = 0
        self._vector_scenes = {}
        self._preview_scene_revision = 0
        self._has_preview_scene = False
        self._preview_scene_cache = LRUCache(16)
        self._preview_pool = QThreadPool(self)
        self._preview_pool.setMaxThreadCount(1)
        self._scene_req_id = 0
        self._preview_loading = False
        self._scene_requested = False
        self._ready_scene = None
        self._previewCompleted.connect(self._on_preview_ready, Qt.QueuedConnection)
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
        self.filtered_files = FileFilterProxyModel(self)
        self.filtered_files.setSourceModel(self.files)
        self.checks = CheckListModel(self)
        self._load_last_root()

    def _load_last_root(self):
        try:
            cfg = config.load()
        except Exception:
            logger.exception("加载设置失败")
            cfg = dict(config.DEFAULT)
        last = cfg.get("last_root") or ""
        if last:
            self._scan_dir = str(last)
            self._settings_default_path = str(last)
        self._settings_notify = cfg.get("notify", "balloon")
        if self._mi_edition == MI_EDITION_GENERIC:
            try:
                self._settings_auto_start = is_autostart_enabled(MI_EDITION_GENERIC)
            except (ImportError, OSError):
                logger.exception("读取通用版开机启动设置失败")
        else:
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
        return fpc_app_version().strip().lstrip("v")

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

    def _board_width_options(self):
        return list(config.BOARD_WIDTH_OPTIONS)

    boardWidthOptions = Property("QVariantList", _board_width_options, constant=True)

    @Property(float, notify=boardWidthChanged)
    def boardWidth(self):
        return self._board_width

    @boardWidth.setter
    def boardWidth(self, value):
        value = float(value)
        if math.isfinite(value) and value > 0 and value != self._board_width:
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
            return config.NOTIFY_MODES.index(self._settings_notify)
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
        return self.files.row_data(self._current).get("statusText", "")

    @Property(str, notify=currentChanged)
    def currentStatusKind(self):
        return self.files.row_data(self._current).get("statusKind", "na")

    @Property(bool, notify=previewSceneChanged)
    def previewLoading(self):
        return self._preview_loading

    @Property(str, notify=previewSceneChanged)
    def previewSource(self):
        result = self._current_result()
        if self._scanning or result is None or result.preview is None:
            return ""
        try:
            return QUrl.fromLocalFile(str(result.preview)).toString()
        except Exception:
            logger.warning("解析预览路径失败：%s", result.preview, exc_info=True)
            return ""

    @Property(int, notify=previewSceneChanged)
    def previewSceneRevision(self):
        return self._preview_scene_revision

    @Property(bool, notify=previewSceneChanged)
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
            logger.exception("拼版操作失败")
            self.errorOccurred.emit(str(exc))
            return
        self._nesting_source = str(path)
        self._nesting_unit_width = width
        self._nesting_unit_height = height
        self._nesting_plan = None
        self._nesting_result = {}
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
            self._nesting_scene_revision += 1
            self.nestingChanged.emit()
            self.noticeOccurred.emit("拼版完成")
        except Exception as exc:
            logger.exception("生成拼版失败")
            self._nesting_plan = None
            self._nesting_result = {}
            self._vector_scenes.pop("nesting", None)
            self._nesting_scene_revision += 1
            self.nestingChanged.emit()
            self.errorOccurred.emit(str(exc))

    @staticmethod
    def _preview_key(result):
        try:
            stat = result.path.stat()
        except OSError:
            logger.warning("复核预览文件状态读取失败：%s", result.path, exc_info=True)
            return None
        markers = vector_scene.collect_issue_markers(result.issues)
        return (str(result.path), stat.st_mtime_ns, stat.st_size, markers)

    def _invalidate_preview_request(self):
        self._scene_req_id += 1
        self._preview_pool.clear()
        self._scene_requested = False
        self._ready_scene = None
        self._preview_loading = False

    @Slot()
    def requestPreviewScene(self):
        result = self._current_result()
        if (self._scans.shutting_down or self._scanning or self._preview_loading
                or result is None or result.kind not in _PREVIEW_KINDS
                or result.status not in ("bad", "error")):
            return
        key = self._preview_key(result)
        self._scene_requested = True
        cached = self._preview_scene_cache.get(key)
        if cached is not None:
            if self._ready_scene is not cached:
                self._ready_scene = cached
                self._has_preview_scene = True
                self._preview_scene_revision += 1
                self.previewSceneChanged.emit()
            return
        if result.preview is not None and result.preview.is_file():
            return
        self._scene_req_id += 1
        self._preview_loading = True
        self._preview_pool.start(_PreviewTask(self._scene_req_id, key, result, self._previewCompleted))
        self.previewSceneChanged.emit()

    @Slot(int, object, object, object)
    def _on_preview_ready(self, request_id, key, scene, preview):
        if request_id != self._scene_req_id or self._scans.shutting_down:
            return
        self._preview_loading = False
        self._ready_scene = scene
        self._has_preview_scene = scene is not None
        if scene is not None and key is not None:
            self._preview_scene_cache.put(key, scene)
        self.files.set_preview(self._current, preview)
        self._preview_scene_revision += 1
        self.previewSceneChanged.emit()

    def get_vector_scene(self, key):
        if key == "nesting":
            return self._vector_scenes.get("nesting")
        if key != "preview" or not self._has_preview_scene or self._preview_loading:
            return None
        if self._scene_requested:
            return self._ready_scene
        result = self._current_result()
        if result is None:
            return None
        cache_key = self._preview_key(result)
        if cache_key is None:
            return None
        scene = self._preview_scene_cache.get(cache_key)
        if scene is not None:
            return scene
        # 保留直接调用的同步接口；抽屉请求已派发后只读取缓存。
        try:
            scene = vector_scene.load_file_vector_scene(result.path, result.issues)
        except Exception:
            logger.exception("复核预览场景加载失败：%s", result.path)
            return None
        self._preview_scene_cache.put(cache_key, scene)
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
            logger.exception("拼版操作失败")
            self.errorOccurred.emit(str(exc))

    # ------------------------------------------------------------ 内部
    def _current_result(self):
        return self.files.result_at(self._current)

    def _count(self, kind):
        return self._status_counts.get(kind, 0)

    def _refresh_summary(self, prefix=""):
        if self._scanning:
            self._summary = "正在扫描文件…"
        elif prefix or not self._results:
            self._summary = prefix or "尚未扫描"
        else:
            self._summary = "共扫描 %d 个文件，合格 %d 个，不合格 %d 个" % (
                len(self._results), self._count("ok"), self._count("bad"))
            for kind, label in (("warn", "待复核"), ("na", "不适用")):
                if self._count(kind):
                    self._summary += f"，{label} {self._count(kind)} 个"
        self.summaryChanged.emit()

    def _set_current(self, row):
        if row == self._current and row != -1:
            return
        self._invalidate_preview_request()
        self._current = row
        result = self.files.result_at(row)
        self.checks.set_checks(result.checks if result is not None else [])
        self._has_preview_scene = bool(
            result is not None and result.kind in _PREVIEW_KINDS and
            result.status in ("bad", "error") and result.preview is None)
        self._preview_scene_revision += 1
        self.previewSceneChanged.emit()
        self.currentChanged.emit()

    # ------------------------------------------------------------ 命令
    @Slot()
    def browseScanDir(self):
        start = self._scan_dir or str(Path.home())
        chosen = QFileDialog.getExistingDirectory(None, "选择扫描目录", start)
        if chosen:
            self.scanDir = chosen

    @Slot(str, result=str)
    def browseDefaultScanDir(self, current_path=""):
        start = current_path or self._settings_default_path or str(Path.home())
        return QFileDialog.getExistingDirectory(None, "选择默认扫描路径", start)

    @Slot(str, int, bool, result=bool)
    def saveSettings(self, default_path, notify_index, auto_start):
        path = str(default_path or "").strip()
        try:
            index = int(notify_index)
        except (TypeError, ValueError):
            index = 0
        if index < 0 or index >= len(config.NOTIFY_MODES):
            index = 0
        notify = config.NOTIFY_MODES[index]
        cfg = config.load()
        cfg["last_root"] = path
        cfg["notify"] = notify
        if self._mi_edition != MI_EDITION_GENERIC:
            cfg["auto_start"] = bool(auto_start)
        saved = config.save(cfg)
        try:
            if self._mi_edition == MI_EDITION_GENERIC:
                auto_ok = set_autostart(bool(auto_start), edition=MI_EDITION_GENERIC)
            else:
                auto_ok = set_autostart(bool(auto_start))
        except Exception:
            logger.exception("保存开机启动设置失败")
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
                reason = config.last_save_error(consume=True)
                problems.append("设置文件写入失败（%s）" % reason if reason else "设置文件写入失败")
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
            reason = config.last_save_error(consume=True)
            message = "功能介绍确认记录写入失败"
            if reason:
                message += "（%s）" % reason
            self.errorOccurred.emit(message + "，下次启动仍会显示。")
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
        self._scanning = True
        self._clear_preview()
        self._scan_progress = 0.0
        self._scan_indeterminate = True
        self._scan_done = 0
        self._scan_total = 0
        self._scan_stage_text = "正在扫描目录…"
        self._scan_cancelled = False
        self.scanProgressChanged.emit()
        self.scanningChanged.emit()
        self._refresh_summary()
        self.checks.set_checks([])
        worker = Worker(
            root,
            self._shipping == "panel",
            self._time_range,
            None,
            scan_id=self._scans.next_scan_id(),
            board_width=self._board_width,
        )
        if not self._scans.launch(worker, self._on_done, self._on_failed,
                                  on_progress=self._on_progress,
                                  on_cancelled=self._on_cancelled):
            self._end_scan()
            self._refresh_summary("扫描失败")
            self.errorOccurred.emit("扫描任务未能启动。")

    @Slot()
    def cancelScan(self):
        if not self._scanning and not self._scans.busy:
            return
        self._scans.request_interruption()
        self._scans.invalidate_active_scan()
        self._end_scan("已取消扫描", cancelled=True, clear_preview=True)
        self._refresh_summary()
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

    def _clear_preview(self):
        self._invalidate_preview_request()
        self._has_preview_scene = False
        self._preview_scene_revision += 1
        self.previewSceneChanged.emit()
        self.currentChanged.emit()

    def _end_scan(self, stage_text="", cancelled=False, clear_preview=False):
        self._scan_stage_text = stage_text
        self._scan_cancelled = cancelled
        self._scan_indeterminate = False
        self._scanning = False
        if clear_preview:
            self._clear_preview()
        self.scanProgressChanged.emit()
        self.scanningChanged.emit()

    def _on_failed(self, scan_id, message):
        self._scans.finish()
        if scan_id != self._scans.active_scan:
            return
        self._end_scan(clear_preview=True)
        self._refresh_summary("扫描失败")
        self.errorOccurred.emit("扫描失败：%s" % message)

    def _on_done(self, scan_id, results):
        self._scans.finish()
        if scan_id != self._scans.active_scan:
            return
        results = list(results or [])
        if results or self._scan_total > 0:
            self._scan_progress = 1.0
            self._scan_done = max(self._scan_done, len(results))
            self._scan_total = max(self._scan_total, len(results))
            stage = "扫描完成"
        else:
            self._scan_progress = 0.0
            self._scan_done = 0
            self._scan_total = 0
            stage = ""
        self._end_scan(stage)
        labels = status.compare_rounds(self._results, results)
        self._results = results
        self.files.set_results(results, labels)
        self._status_counts = self.files.status_counts()
        self._scanned_at = time.strftime("%H:%M:%S")
        self._refresh_summary()
        self._current = -1
        first = status.first_actionable_row(results)
        self._set_current(first if first >= 0 else (0 if results else -1))
        self.scanCompleted.emit(results)
        if results:
            self.noticeOccurred.emit("扫描完成，共 %d 个文件" % len(results))

    def _on_cancelled(self, scan_id):
        self._scans.finish()
        if scan_id != self._scans.active_scan:
            return
        self._end_scan("已取消扫描", cancelled=True, clear_preview=True)
        self._refresh_summary()

    def shutdown(self):
        try:
            self._scans.shutting_down = True
            self._invalidate_preview_request()
            self._preview_pool.waitForDone()
            self._scans.wait_current_task(5000)
        except Exception:
            logger.exception("应用退出停止扫描线程失败")
        finally:
            self.mi.shutdown()

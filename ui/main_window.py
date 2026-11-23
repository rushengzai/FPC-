from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

from PySide2.QtCore import QEvent, QUrl, Qt, QTimer
from PySide2.QtGui import QColor, QDesktopServices, QIcon, QPixmap
from PySide2.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSystemTrayIcon,
    QTableWidgetItem,
    QVBoxLayout,
)

import config
from ui.main_window_ui import build_ui as build_main_window_ui
from ui.monitor_service import MonitorService
from ui.notifications import NotificationService
from ui.result_store import ResultStore
from ui.scan_controller import ScanController, Worker
from ui.settings_repo import SettingsRepository
from ui.single_instance import SingleInstanceGuard
from ui import status
from ui.welcome_dialog import WelcomeDialog


class _PannableScrollArea(QScrollArea):
    """全屏浏览图支持按住左键拖动平移。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._drag_pos = None
        self.viewport().installEventFilter(self)

    def eventFilter(self, watched, event):
        if watched is self.viewport():
            if event.type() == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
                self._drag_pos = event.pos()
                self.viewport().setCursor(Qt.ClosedHandCursor)
                return True
            if event.type() == QEvent.MouseMove and self._drag_pos is not None:
                delta = event.pos() - self._drag_pos
                self._drag_pos = event.pos()
                self.horizontalScrollBar().setValue(
                    self.horizontalScrollBar().value() - delta.x())
                self.verticalScrollBar().setValue(
                    self.verticalScrollBar().value() - delta.y())
                return True
            if event.type() == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton:
                self._drag_pos = None
                self.viewport().unsetCursor()
                return True
        return super().eventFilter(watched, event)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        # 单实例：抢不到本地监听说明已有程序在运行，通知它唤醒主窗口后本进程退出。
        self._instance_guard = SingleInstanceGuard()
        if not self._instance_guard.try_acquire():
            raise SystemExit(0)
        version = ""
        app = QApplication.instance()
        if app is not None:
            version = app.applicationVersion() or ""
        title = "鑫盈通达 FPC 工程自检工具"
        if version:
            title += f" v{version}"
        self.setWindowTitle(title)
        self.resize(1340, 800)
        self._cfg = config.load()
        self._syncing = False
        self._scans = ScanController(self)
        self._scans.state_changed.connect(self._refresh_start_button)
        self._scans.state_changed.connect(self._update_scan_button_label)
        self._preview_dir = Path(tempfile.gettempdir()) / "fpc_inspect_preview"
        self._notifications = NotificationService(self)
        self._tray_available = False
        self._background_arg = any(arg == "--background" for arg in sys.argv[1:])
        self._background_start = False
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._monitor_tick)
        self._build_ui()
        self._results = ResultStore(self.table, self.summary, self.preview,
                                    self.statusBar().showMessage)
        self._applied = {}
        self._last_applied = {}
        self._last_scanned_root = None
        self._previous_results = []
        self._preview_pixmap = QPixmap()
        self._monitor = MonitorService(self, self._scans, self._timer)
        self._setup_tray()
        self._settings = SettingsRepository(self)
        self._background_start = bool(self._background_arg and self._tray_available)
        self._apply_config(self._cfg)
        self._instance_guard.activated.connect(self._show_window)
        if self._background_start:
            self.statusBar().showMessage("已按 --background 启动：仅驻留托盘，双击托盘图标打开主窗口")
        elif not self._tray_available:
            self.statusBar().showMessage("系统托盘不可用：关闭窗口将直接退出程序")
        app = QApplication.instance()
        if app is not None:
            # 兜底：无论从托盘还是系统退出，都先等后台任务收尾。
            app.aboutToQuit.connect(self._wait_current_task)
        self._intro_version = self._resolve_intro_version()
        QTimer.singleShot(0, self._show_welcome_if_needed)

    def show(self) -> None:
        """--background 启动时只驻留托盘，app.py 里的 win.show() 不会弹出主窗口。"""
        if self._background_start and self._tray_available:
            return
        super().show()

    # ------------------------------------------------------------------ UI
    def _logo_pixmap(self) -> QPixmap:
        base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
        for name in ("logo_xy.png", "logo.png"):
            p = base / "assets" / name
            if p.exists():
                pix = QPixmap(str(p))
                if not pix.isNull():
                    return pix
        return QPixmap()

    def _app_icon(self) -> QIcon:
        pix = self._logo_pixmap()
        if not pix.isNull():
            return QIcon(pix)
        return self.style().standardIcon(self.style().StandardPixmap.SP_ComputerIcon)

    def _build_ui(self) -> None:
        build_main_window_ui(self)
        self.table.currentCellChanged.connect(self._on_current_changed)
        self.next_bad_btn.clicked.connect(self._next_bad)
        self.path_edit.textChanged.connect(self._update_scan_button_label)
        for combo in (self.ship_combo, self.width_combo, self.time_combo):
            combo.currentIndexChanged.connect(self._update_pending_hint)

    def _setup_tray(self) -> None:
        self._tray_available = bool(QSystemTrayIcon.isSystemTrayAvailable())
        self.tray = QSystemTrayIcon(self._app_icon(), self)
        self.tray.setToolTip("鑫盈通达 FPC 工程自检工具")
        # 菜单和动作都挂在 MainWindow 上，避免局部变量被回收后菜单失效。
        self.tray_menu = QMenu(self)
        self.show_action = self.tray_menu.addAction("显示主窗口")
        self.show_action.triggered.connect(self._show_window)
        self.monitor_action = self.tray_menu.addAction("开始监控")
        self.monitor_action.triggered.connect(self._on_tray_monitor)
        self.tray_menu.addSeparator()
        self.settings_action = self.tray_menu.addAction("设置")
        self.settings_action.triggered.connect(self._open_settings)
        self.tray_menu.addSeparator()
        self.quit_action = self.tray_menu.addAction("退出")
        self.quit_action.triggered.connect(self._quit_app)
        self.tray.setContextMenu(self.tray_menu)
        self.tray.activated.connect(self._on_tray_activated)
        if self._tray_available:
            self.tray.show()
        else:
            # 托盘不可用时不能把窗口藏起来，否则用户无法找回；关闭窗口直接退出。
            self.statusBar().showMessage("系统托盘不可用：关闭窗口将直接退出程序")
        self._notifications.set_tray(self.tray, self._tray_available)

    def _apply_config(self, cfg: dict) -> None:
        self._settings.apply_config(cfg)

    def _resolve_intro_version(self) -> str:
        app = QApplication.instance()
        version = app.applicationVersion().strip() if app is not None else ""
        if version and version != "0.0.0+unknown":
            return version.lstrip("v")
        try:
            from build.version import VERSION
            return str(VERSION).strip().lstrip("v")
        except (ImportError, AttributeError):
            return ""

    def _show_welcome_if_needed(self) -> None:
        version = self._intro_version
        if not version:
            self.statusBar().showMessage("版本号不可用，功能介绍将在每次启动时显示")
        elif version in set(self._cfg.get("seen_intro_versions") or []):
            return
        dialog = WelcomeDialog(self, version or "未知版本")
        if dialog.exec_() != QDialog.Accepted:
            return
        if not version:
            self.statusBar().showMessage("功能介绍已确认，但当前版本号不可用，下一次启动仍会显示")
            return
        if not self._settings.mark_intro_seen(version):
            self.statusBar().showMessage("功能介绍确认记录写入失败，下次启动仍会显示")

    # ------------------------------------------------------------- 动作
    def _browse(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "选择扫描目录", self.path_edit.text())
        if folder:
            self.path_edit.setText(folder)

    def _open_settings(self) -> None:
        self._settings.open_settings()

    def _on_start(self) -> None:
        if self.rb_watch.isChecked():
            self._toggle_monitor()
            return
        self._start_scan()

    def _next_scan_id(self) -> int:
        return self._scans.next_scan_id()

    def _invalidate_active_scan(self) -> None:
        """让当前 session 失效：自增 id，之后到达的旧任务结果一律丢弃。"""
        self._scans.invalidate_active_scan()

    def _set_mode(self, watch: bool) -> None:
        self._syncing = True
        try:
            if watch:
                self.rb_watch.setChecked(True)
            else:
                self.rb_manual.setChecked(True)
        finally:
            self._syncing = False

    def _show_loading(self, text: str = "正在扫描…") -> None:
        self.loading_label.setText(text)
        self.loading_row.setVisible(True)
        self.spinner.start()

    def _hide_loading(self) -> None:
        self.spinner.stop()
        self.loading_row.setVisible(False)

    def _launch_worker(self, worker, kind: str, on_finished, on_failed) -> bool:
        return self._scans.launch(worker, kind, on_finished, on_failed)

    def _finish_worker(self) -> None:
        self._scans.finish()

    def _wait_current_task(self, timeout_ms: int = 10000) -> None:
        self._scans.wait_current_task(timeout_ms)

    @property
    def _thread(self):
        """兼容旧脚本/外部调用：当前后台线程，None 表示空闲。"""
        return self._scans.thread

    @property
    def _task_kind(self) -> str:
        return self._scans.task_kind

    @property
    def _active_scan(self) -> int:
        return self._scans.active_scan

    @property
    def _shutting_down(self) -> bool:
        return self._scans.shutting_down

    @_shutting_down.setter
    def _shutting_down(self, value: bool) -> None:
        self._scans.shutting_down = bool(value)

    def _start_scan(self) -> None:
        """手动扫描入口：校验前置条件、记录本轮条件快照，再交给后台线程。

        _applied 必须在启动前写入：结果回来时要靠它判断「界面条件已改、
        下方仍是上轮结果」，在回调里补会漏掉扫描期间的改动。
        """
        if self._shutting_down:
            return
        if self._thread is not None:
            self.statusBar().showMessage("正在检查，请稍候…")
            return
        if self._monitor_active:
            self.statusBar().showMessage("请先停止常驻监控")
            return
        root = self.path_edit.text().strip()
        if not root or not Path(root).is_dir():
            QMessageBox.warning(self, "路径无效", "请选择存在的扫描目录。")
            return
        self._applied = {
            "root": root,
            "connector": bool(self.ship_combo.currentData()),
            "board_width": float(self.width_combo.currentData()),
            "minutes": self.time_combo.currentData(),
            "time": time.strftime("%H:%M:%S"),
        }
        self._results.clear()
        self._update_count_badges()
        self._clear_details()
        self.summary.setText("扫描中…")
        self.pending_label.setVisible(False)
        self.start_btn.setText("扫描中…")
        self._set_scan_controls_locked(True)
        self._update_applied_label("正在扫描")
        self._show_loading("正在扫描…")
        worker = Worker(root, bool(self.ship_combo.currentData()),
                        self.time_combo.currentData(), str(self._preview_dir),
                        scan_id=self._next_scan_id(),
                        board_width=float(self.width_combo.currentData()))
        if not self._launch_worker(worker, "scan", self._on_done, self._on_scan_failed):
            self._set_scan_controls_locked(False)
            self._hide_loading()
            self.summary.setText("扫描未启动")
            self._update_scan_button_label()

    def _on_scan_failed(self, scan_id: int, message: str) -> None:
        self._finish_worker()
        if scan_id != self._active_scan or self._shutting_down:
            return
        self._set_scan_controls_locked(False)
        self._hide_loading()
        self._results.clear()
        self._clear_details()
        self.summary.setText("扫描失败")
        self.preview.setText(f"扫描失败：{message}")
        self._update_count_badges()
        self._update_scan_button_label()
        self._update_applied_label(failed=True)
        self.statusBar().showMessage("扫描失败")

    def _on_done(self, scan_id: int, results) -> None:
        """扫描成功的唯一收敛点。

        顺序不能调换：先按 scan_id 丢弃迟到结果（用户可能已发起新扫描或程序在退出），
        再释放线程与控件，然后结果入库并刷新按钮、计数、条件条、待复核提示，
        最后自动选中首个待复核文件，没有则退回第一行。
        """
        self._finish_worker()
        if scan_id != self._active_scan or self._shutting_down:
            return
        self._set_scan_controls_locked(False)
        self._hide_loading()
        self._results.set_results(results, previous=self._previous_results)
        self._previous_results = list(self._results.results)
        self._last_scanned_root = self._path_key(self._applied.get("root", ""))
        self._update_scan_button_label()
        self._update_count_badges()
        self._update_result_context()
        self._update_pending_hint()
        self._update_applied_label(previous=self._last_applied)
        self._last_applied = dict(self._applied)
        self._select_first_actionable()
        self._notify_bad_results(self._results.results)

    @staticmethod
    def _path_key(value: str) -> str:
        if not value:
            return ""
        try:
            return str(Path(value).resolve()).casefold()
        except OSError:
            return str(value).casefold()

    def _update_scan_button_label(self) -> None:
        if self._thread is not None:
            return
        current = self._path_key(self.path_edit.text().strip())
        self.start_btn.setText("重新扫描" if current and current == self._last_scanned_root else "扫描")

    def _set_scan_controls_locked(self, locked: bool) -> None:
        for widget in (self.path_edit, self.ship_combo, self.width_combo, self.time_combo):
            widget.setEnabled(not locked)
        self.start_btn.setEnabled(not locked and self._thread is None)

    def _refresh_start_button(self) -> None:
        if self._shutting_down:
            return
        self.start_btn.setEnabled(self._thread is None and not self._monitor_active)

    def _update_applied_label(self, pending: str = "", failed: bool = False,
                              previous=None) -> None:
        if not self._applied:
            self.applied_label.setText("尚未扫描")
            return
        connector = "连片出货" if self._applied.get("connector") else "单 PCS 出货"
        minutes = self._applied.get("minutes")
        time_text = "全部时间" if minutes is None else f"最近 {int(minutes)} 分钟"
        text = (f"本轮条件：{connector} · 订单板宽 {self._applied['board_width']:.0f} mm · "
                f"{time_text} · 扫描时间 {self._applied.get('time', '—')}")
        if failed:
            text = "（扫描失败）" + text
        elif pending:
            text = f"（{pending}）" + text
        old_width = (previous or {}).get("board_width")
        width = self._applied.get("board_width")
        if old_width is not None and width is not None and abs(old_width - width) > 0.01:
            text += f" · 规格变化：{old_width:.0f} → {width:.0f} mm"
        labels = self._results.round_labels
        fixed = sum(value == status.FIXED for value in labels.values())
        still = sum(value == status.STILL_BAD for value in labels.values())
        missing = sum(value == status.MISSING for value in labels.values())
        unverified = sum(value == status.UNVERIFIED for value in labels.values())
        if fixed or still or missing or unverified:
            text += (f" · 复扫对比：已修复 {fixed}，仍不合格 {still}，"
                     f"本轮未扫到 {missing}，本轮未验证 {unverified}")
        self.applied_label.setText(text)

    def _select_first_actionable(self) -> None:
        row = self._results.first_actionable_row()
        if row < 0 and self._results.results:
            row = 0
        if row >= 0:
            self.table.selectRow(row)
            self.table.setCurrentCell(row, 0)
            self._select_row(row)
        else:
            self._clear_details()
        self.next_bad_btn.setEnabled(bool(self._results.results))

    def _update_result_context(self) -> None:
        results = self._results.results
        if not results:
            self.files_subtitle.setText("当前料号")
            self.scan_time_label.setText("本轮未发现文件")
            return
        pairs = {(result.model, result.version) for result in results}
        if len(pairs) == 1:
            model, version = next(iter(pairs))
            self.files_subtitle.setText(f"当前料号　{model} / {version}")
        else:
            self.files_subtitle.setText(f"当前批次　{len(pairs)} 个料号")
        self.scan_time_label.setText(f"本轮扫描 {self._applied.get('time', '—')}")

    def _update_pending_hint(self) -> None:
        if not self._applied or self._thread is not None:
            self.pending_label.setVisible(False)
            return
        changes = []
        if bool(self.ship_combo.currentData()) != bool(self._applied.get("connector")):
            changes.append("出货方式")
        if float(self.width_combo.currentData()) != float(self._applied.get("board_width", 0)):
            changes.append("板宽规格")
        if self.time_combo.currentData() != self._applied.get("minutes"):
            changes.append("时间范围")
        if not changes:
            self.pending_label.setVisible(False)
            return
        self.pending_label.setText("上方条件已更改，下方仍为上轮结果。请重新扫描后再复核。")
        self.pending_label.setVisible(True)

    def _update_count_badges(self) -> None:
        while self.counts_row.count():
            item = self.counts_row.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        self.count_labels = []
        counts = {}
        for result in self._results.results:
            text = status.file_status_text(result)
            counts[text] = counts.get(text, 0) + 1
        colors = {
            status.OK: ("#e7f2e9", "#29694b"),
            status.BAD: ("#faeae4", "#9b392a"),
            status.READ_FAILED: ("#fbefcf", "#785511"),
            status.REVIEW: ("#fbefcf", "#785511"),
            status.NA: ("#edf3ef", "#35584b"),
        }
        for text, count in counts.items():
            label = QLabel(f"{count} {text}")
            background, foreground = colors.get(text, ("#edf3ef", "#35584b"))
            label.setStyleSheet(
                f"background:{background}; color:{foreground}; border-radius:4px; "
                "padding:3px 8px; font-size:12px; font-weight:600;"
            )
            self.counts_row.addWidget(label)
            self.count_labels.append(label)
        self.counts_row.addStretch(1)

    def _next_bad(self) -> None:
        total = len(self._results.results)
        if not total:
            return
        start = max(0, self.table.currentRow() + 1)
        for row in list(range(start, total)) + list(range(0, start)):
            result = self._results.result_at(row)
            if result is not None and status.is_actionable(result):
                self.table.selectRow(row)
                self.table.setCurrentCell(row, 0)
                self._select_row(row)
                return
        self.statusBar().showMessage("没有其他需要处理的文件")

    def _clear_details(self) -> None:
        self.detail_title.setText("检查项明细")
        self.detail_table.setRowCount(0)
        self.preview.clear()
        self.preview.setText("选中文件后显示浏览图与明细")
        self._preview_pixmap = QPixmap()
        self.locate_btn.setEnabled(False)
        self.preview_fullscreen_btn.setEnabled(False)
        self.next_bad_btn.setEnabled(False)

    # ------------------------------------------------------------- 监控
    # 状态机在 MonitorService；这里只做转发，让托盘菜单、按钮、定时器共用同一入口。
    def _on_watch_toggled(self, checked: bool) -> None:
        if self._syncing:
            return
        self._monitor.on_watch_toggled(checked)

    def _on_tray_monitor(self) -> None:
        self._monitor.on_tray_monitor()

    def _toggle_monitor(self) -> None:
        self._monitor.toggle()

    def _monitor_tick(self) -> None:
        self._monitor.tick()

    def _start_monitor(self) -> None:
        self._monitor.start()

    def _stop_monitor(self) -> None:
        self._monitor.stop()

    def _start_incremental(self, items, stamps, notify: bool = True) -> bool:
        return self._monitor.start_incremental(items, stamps, notify)

    # 兼容旧脚本/外部调用：只读转发监控状态。
    @property
    def _monitor_active(self) -> bool:
        return self._monitor.active

    @_monitor_active.setter
    def _monitor_active(self, value: bool) -> None:
        self._monitor.active = bool(value)

    @property
    def _first_tick_done(self) -> bool:
        return self._monitor.first_tick_done

    @_first_tick_done.setter
    def _first_tick_done(self, value: bool) -> None:
        self._monitor.first_tick_done = bool(value)

    @property
    def _queued_stamps(self) -> dict:
        return self._monitor.queued_stamps

    @_queued_stamps.setter
    def _queued_stamps(self, value: dict) -> None:
        self._monitor.queued_stamps = value

    @property
    def _notify_on_results(self) -> bool:
        return self._monitor.notify_on_results

    @_notify_on_results.setter
    def _notify_on_results(self, value: bool) -> None:
        self._monitor.notify_on_results = bool(value)

    def _tray_balloon(self, title: str, msg: str,
                      icon=QSystemTrayIcon.Information, msecs: int = 3000) -> None:
        self._notifications.balloon(title, msg, icon, msecs)

    def _notify_bad_results(self, results) -> None:
        self._notifications.notify_bad_results(results)

    # ----------------------------------------------------------------- 结果
    def _on_row_clicked(self, row: int, _col: int) -> None:
        self._select_row(row)

    def _on_current_changed(self, row: int, _column: int,
                            _previous_row: int, _previous_column: int) -> None:
        if row >= 0:
            self._select_row(row)

    def _select_row(self, row: int) -> None:
        r = self._results.result_at(row)
        if r is None:
            return
        self._show_details(r)
        self.detail_title.setText(f"检查项明细 · {r.model} {r.version} {r.path.name}")
        self.locate_btn.setEnabled(r.path.exists())
        self._preview_pixmap = QPixmap()
        self.preview_fullscreen_btn.setEnabled(False)
        if r.preview and r.preview.exists():
            pix = QPixmap(str(r.preview))
            if not pix.isNull():
                self._preview_pixmap = pix
                self.preview_fullscreen_btn.setEnabled(True)
                self.preview.setPixmap(pix.scaled(self.preview.size(), Qt.KeepAspectRatio,
                                                  Qt.SmoothTransformation))
                return
        if r.issues:
            self.preview.setText("\n".join(i.message for i in r.issues))
        else:
            self.preview.setText("该文件没有浏览图")

    def _open_result_folder(self) -> None:
        row = self.table.currentRow()
        result = self._results.result_at(row)
        if result is None:
            return
        folder = result.path.parent
        if folder.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def _open_preview_fullscreen(self) -> None:
        if self._preview_pixmap.isNull():
            return
        dialog = QDialog(self)
        dialog.setObjectName("preview_dialog")
        dialog.setWindowTitle("浏览图 · 全屏查看")
        dialog.setWindowFlag(Qt.Window)
        area = _PannableScrollArea()
        area.setWidgetResizable(False)
        area.setAlignment(Qt.AlignCenter)
        image = QLabel()
        image.setAlignment(Qt.AlignCenter)
        scale = {"value": 1.0}

        def update_image(value: float) -> None:
            scale["value"] = max(0.25, min(4.0, value))
            size = self._preview_pixmap.size() * scale["value"]
            image.setFixedSize(size)
            image.setPixmap(self._preview_pixmap.scaled(
                size, Qt.KeepAspectRatio, Qt.SmoothTransformation))

        def fit_image() -> None:
            viewport = area.viewport().size()
            if viewport.width() <= 0 or viewport.height() <= 0:
                return
            ratio = min(viewport.width() / self._preview_pixmap.width(),
                        viewport.height() / self._preview_pixmap.height())
            update_image(max(0.25, min(1.0, ratio)))

        toolbar = QHBoxLayout()
        zoom_out = QPushButton("−")
        zoom_in = QPushButton("＋")
        fit = QPushButton("适应窗口")
        reset = QPushButton("原图")
        close = QPushButton("退出全屏")
        zoom_out.clicked.connect(lambda: update_image(scale["value"] / 1.25))
        zoom_in.clicked.connect(lambda: update_image(scale["value"] * 1.25))
        fit.clicked.connect(fit_image)
        reset.clicked.connect(lambda: update_image(1.0))
        close.clicked.connect(dialog.close)
        toolbar.addStretch(1)
        toolbar.addWidget(zoom_out)
        toolbar.addWidget(fit)
        toolbar.addWidget(reset)
        toolbar.addWidget(zoom_in)
        toolbar.addWidget(close)
        toolbar.addStretch(1)
        area.setWidget(image)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.addLayout(toolbar)
        layout.addWidget(area)
        dialog.showFullScreen()
        QTimer.singleShot(0, fit_image)
        dialog.exec_()

    def _show_details(self, r) -> None:
        """右侧明细面板：检查项 / 结论 / 依据或未执行原因。"""
        table = self.detail_table
        table.setRowCount(0)
        checks = list(getattr(r, "checks", []) or [])
        if not checks:
            table.setRowCount(1)
            table.setItem(0, 0, QTableWidgetItem("无检查明细"))
            return
        text = {"pass": "✓ 通过", "fail": "✗ 不通过", "error": "! 无法判定", "skip": "— 不适用"}
        color = {"pass": "#15803d", "fail": "#dc2626", "error": "#b45309", "skip": "#6b7280"}
        for i, c in enumerate(checks):
            table.insertRow(i)
            table.setItem(i, 0, QTableWidgetItem(c.name))
            verdict = QTableWidgetItem(text.get(c.verdict, c.verdict))
            verdict.setForeground(QColor(color.get(c.verdict, "#24292f")))
            table.setItem(i, 1, verdict)
            detail = c.evidence or c.reason
            item = QTableWidgetItem(detail)
            item.setToolTip(detail)
            table.setItem(i, 2, item)

    # ------------------------------------------------------------- 窗口与托盘
    def _show_window(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _on_tray_activated(self, reason) -> None:
        if reason == QSystemTrayIcon.DoubleClick:
            self._show_window()

    def _quit_app(self) -> None:
        self._shutting_down = True
        self._monitor.shutdown()
        self._invalidate_active_scan()
        self._wait_current_task()
        self.tray.hide()
        if self._instance_guard is not None:
            self._instance_guard.close()
        app = QApplication.instance()
        if app is not None:
            app.quit()

    def closeEvent(self, event) -> None:
        if self._shutting_down:
            event.accept()
            return
        if not self._tray_available or not QSystemTrayIcon.isSystemTrayAvailable():
            # 托盘不可用时隐藏窗口就再也找不回来：关闭窗口直接退出。
            self.statusBar().showMessage("系统托盘不可用，程序退出")
            event.accept()
            self._quit_app()
            return
        # 关闭窗口 = 缩到托盘常驻，托盘菜单里"退出"才真正结束程序
        event.ignore()
        self.hide()
        msg = ("已最小化到托盘，监控继续运行。" if self._monitor_active
               else "已最小化到托盘，双击图标可恢复。")
        self._tray_balloon("鑫盈通达 FPC 工程自检工具", msg,
                           QSystemTrayIcon.Information, 3000)

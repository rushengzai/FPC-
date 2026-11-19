from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

from PySide2.QtCore import Qt, QTimer
from PySide2.QtGui import QColor, QIcon, QPixmap
from PySide2.QtWidgets import (
    QApplication,
    QFileDialog,
    QMainWindow,
    QMenu,
    QMessageBox,
    QSystemTrayIcon,
    QTableWidgetItem,
)

import config
from ui.main_window_ui import build_ui as build_main_window_ui
from ui.monitor_service import MonitorService
from ui.notifications import NotificationService
from ui import status
from ui.result_store import ResultStore
from ui.scan_controller import ScanController, Worker
from ui.settings_repo import SettingsRepository
from ui.single_instance import SingleInstanceGuard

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
        self._previous_results = []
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
        self._clear_details()
        self.summary.setText("扫描中…")
        self._set_controls_locked(True)
        self._update_applied_label("正在扫描")
        self._show_loading("正在扫描…")
        worker = Worker(root, bool(self.ship_combo.currentData()),
                        self.time_combo.currentData(), str(self._preview_dir),
                        scan_id=self._next_scan_id(),
                        board_width=float(self.width_combo.currentData()))
        if not self._launch_worker(worker, "scan", self._on_done, self._on_scan_failed):
            self.start_btn.setEnabled(True)
            self._hide_loading()
            self.summary.setText("扫描未启动")

    def _on_scan_failed(self, scan_id: int, message: str) -> None:
        self._finish_worker()
        if scan_id != self._active_scan or self._shutting_down:
            return
        self._set_controls_locked(False)
        self._hide_loading()
        self._results.clear()
        self._clear_details()
        self.summary.setText("扫描失败")
        self.preview.setText(f"扫描失败：{message}")
        self._update_applied_label(failed=True)
        self.statusBar().showMessage("扫描失败")

    def _on_done(self, scan_id: int, results) -> None:
        self._finish_worker()
        if scan_id != self._active_scan or self._shutting_down:
            return
        self._set_controls_locked(False)
        self._hide_loading()
        self._results.set_results(results, previous=self._previous_results)
        self._previous_results = list(self._results.results)
        self._update_applied_label(previous=self._last_applied)
        self._last_applied = dict(self._applied)
        self._select_first_actionable()
        self._notify_bad_results(self._results.results)

    # ------------------------------------------------------------- 监控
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

    def _select_row(self, row: int) -> None:
        r = self._results.result_at(row)
        if r is None:
            return
        self._show_details(r)
        self.detail_title.setText(f"检查项明细 · {r.model} {r.version} {r.path.name}")
        if r.preview and r.preview.exists():
            pix = QPixmap(str(r.preview))
            if not pix.isNull():
                self.preview.setPixmap(pix.scaled(self.preview.size(), Qt.KeepAspectRatio,
                                                  Qt.SmoothTransformation))
                self.preview.setToolTip(str(r.preview))
                return
        if r.issues:
            self.preview.setText("\n".join(i.message for i in r.issues))
        else:
            self.preview.setText("该文件没有浏览图")

    def _on_current_changed(self, row: int, _c: int, _pr: int, _pc: int) -> None:
        if row >= 0:
            self._select_row(row)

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

    def _next_bad(self) -> None:
        total = len(self._results.results)
        if total == 0:
            return
        start = max(0, self.table.currentRow() + 1)
        for row in list(range(start, total)) + list(range(0, start)):
            r = self._results.result_at(row)
            if r is not None and status.file_status_text(r) != status.OK:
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
        if hasattr(self, "next_bad_btn"):
            self.next_bad_btn.setEnabled(False)

    def _set_controls_locked(self, locked: bool) -> None:
        for widget in (self.path_edit, self.ship_combo, self.width_combo, self.time_combo):
            widget.setEnabled(not locked)
        self.start_btn.setEnabled(not locked and self._thread is None)

    def _update_applied_label(self, pending: str = "", failed: bool = False,
                             previous=None) -> None:
        cond = self._applied
        if not cond:
            self.applied_label.setText("尚未扫描")
            return
        ship = "连片出货" if cond.get("connector") else "单 PCS 出货"
        width = cond.get("board_width")
        width_text = f"{width:.0f} mm" if width else "—"
        minutes = cond.get("minutes")
        time_text = "全部时间" if minutes is None else f"最近 {int(minutes)} 分钟"
        parts = [f"本轮条件：{ship}", width_text, time_text]
        if cond.get("time"):
            parts.append(f"扫描时间 {cond['time']}")
        text = " · ".join(parts)
        if failed:
            text = f"（扫描失败）{text}"
        elif pending:
            text = f"（{pending}）{text}"
        old_width = (previous or {}).get("board_width")
        if old_width is not None and width and abs(float(old_width) - float(width)) > 0.01:
            text += f" · 规格变化：{float(old_width):.0f} → {float(width):.0f} mm"
        labels = self._results.round_labels
        if labels:
            fixed = sum(1 for v in labels.values() if v == status.FIXED)
            still = sum(1 for v in labels.values() if v == status.STILL_BAD)
            missing = sum(1 for v in labels.values() if v == status.MISSING)
            if fixed or still or missing:
                text += f" · 复扫对比：已修复 {fixed}，仍不合格 {still}，本轮未扫到 {missing}"
        self.applied_label.setText(text)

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

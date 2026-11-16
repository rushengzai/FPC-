from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from PySide2.QtCore import QObject, QRectF, Qt, QThread, QTimer, Signal
from PySide2.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide2.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QSplitter,
    QSystemTrayIcon,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

import config
from core.models import FileResult
from core.service import check_items, scan_and_check
from ui.monitor import FileStamp, MonitorScanWorker, MonitorState, prime_state
from ui.options import TIME_OPTIONS
from ui.settings_dialog import SettingsDialog
from ui.single_instance import SingleInstanceGuard
from ui.style import STYLE, card_shadow

STATUS_TEXT = {"ok": "合格", "bad": "不合格", "error": "读取失败"}
STATUS_COLOR = {"ok": "#15803d", "bad": "#dc2626", "error": "#b45309"}

AUTOSTART_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
AUTOSTART_NAME = "FPCInspect"

MONITOR_TASK_KINDS = ("monitor-prime", "monitor-tick", "incremental")

# 一次通知里最多列出的不合格文件数；其余只报数量。
NOTIFY_LIST_LIMIT = 5


def _log_exception(exc: BaseException) -> None:
    import traceback
    try:
        log = Path(tempfile.gettempdir()) / "fpc_inspect_error.log"
        with open(log, "a", encoding="utf-8") as fh:
            fh.write("\n--- worker ---\n")
            traceback.print_exception(type(exc), exc, exc.__traceback__, file=fh)
    except Exception:
        pass


def set_autostart(enabled: bool) -> bool:
    """设置开机自启；返回注册表是否真正写入成功。"""
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_KEY, 0, winreg.KEY_SET_VALUE) as key:
            if enabled:
                # 登录自启只进托盘，不把主窗口弹到桌面上。
                if getattr(sys, "frozen", False):
                    cmd = f'"{sys.executable}" --background'
                else:
                    cmd = f'"{sys.executable}" "{Path(sys.argv[0]).resolve()}" --background'
                winreg.SetValueEx(key, AUTOSTART_NAME, 0, winreg.REG_SZ, cmd)
            else:
                try:
                    winreg.DeleteValue(key, AUTOSTART_NAME)
                except FileNotFoundError:
                    pass
        return True
    except Exception:
        return False


class Spinner(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._angle = 0
        self._timer = QTimer(self)
        self._timer.setInterval(70)
        self._timer.timeout.connect(self._tick)
        self.setFixedSize(22, 22)
        self.hide()

    def start(self):
        self.show()
        self._timer.start()

    def stop(self):
        self._timer.stop()
        self.hide()

    def _tick(self):
        self._angle = (self._angle + 30) % 360
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = min(self.width(), self.height()) - 4
        rect = QRectF((self.width() - r) / 2, (self.height() - r) / 2, r, r)
        pen = QPen(QColor("#2b7a78"), 3)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.drawArc(rect, self._angle * 16, 110 * 16)


class Worker(QObject):
    finished = Signal(int, object)
    failed = Signal(int, str)

    def __init__(self, root=None, connector=False, minutes=None, preview_dir=None, items=None, scan_id=0):
        super().__init__()
        self.root = root
        self.connector = connector
        self.minutes = minutes
        self.preview_dir = preview_dir
        self.items = items
        self.scan_id = scan_id

    def run(self):
        try:
            if self.items is not None:
                results = check_items(self.items, self.connector, Path(self.preview_dir))
            else:
                results = scan_and_check(self.root, self.connector, Path(self.preview_dir), self.minutes)
        except Exception as exc:
            _log_exception(exc)
            self.failed.emit(self.scan_id, f"{type(exc).__name__}: {exc}")
            return
        self.finished.emit(self.scan_id, results)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        # 单实例：抢不到本地监听说明已有程序在运行，通知它唤醒主窗口后本进程退出。
        self._instance_guard = SingleInstanceGuard()
        if not self._instance_guard.try_acquire():
            raise SystemExit(0)
        self.setWindowTitle("鑫盈通达 FPC 工程自检工具")
        self.resize(1340, 800)
        self._cfg = config.load()
        self._results: list[FileResult] = []
        self._monitor = MonitorState()
        self._monitor_active = False
        self._first_tick_done = False
        self._notify_on_results = True
        self._queued_stamps: dict[str, FileStamp] = {}
        self._syncing = False
        self._scan_seq = 0
        self._active_scan = 0
        self._thread: QThread | None = None
        self._worker: QObject | None = None
        self._task_kind = ""
        self._shutting_down = False
        self._stuck_threads: list[QThread] = []
        self._preview_dir = Path(tempfile.gettempdir()) / "fpc_inspect_preview"
        self._notify_box = None
        self._tray_available = False
        self._background_arg = any(arg == "--background" for arg in sys.argv[1:])
        self._background_start = False
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._monitor_tick)
        self._build_ui()
        self._setup_tray()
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
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(18, 16, 18, 12)
        root.setSpacing(14)

        top_card = QFrame()
        top_card.setObjectName("card")
        card_shadow(top_card)
        top = QVBoxLayout(top_card)
        top.setContentsMargins(18, 14, 18, 16)
        top.setSpacing(10)

        logo_row = QHBoxLayout()
        base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
        logo_pix = self._logo_pixmap()
        if not logo_pix.isNull():
            self.logo_label = QLabel()
            self.logo_label.setPixmap(logo_pix.scaledToHeight(42, Qt.SmoothTransformation))
            logo_row.addWidget(self.logo_label)
        title = QLabel("鑫盈通达 FPC 工程自检工具")
        title.setStyleSheet("font-size: 19px; font-weight: 700; color: #0b3d2c; margin-left: 12px;")
        logo_row.addWidget(title)
        logo_row.addStretch(1)
        self.settings_btn = QPushButton("设置")
        self.settings_btn.clicked.connect(self._open_settings)
        logo_row.addWidget(self.settings_btn)
        top.addLayout(logo_row)

        row1 = QHBoxLayout()
        row1.setSpacing(8)
        row1.addWidget(QLabel("扫描目录："))
        self.path_edit = QLineEdit(str(Path.home() / "Desktop"))
        row1.addWidget(self.path_edit, 1)
        browse = QPushButton("浏览…")
        browse.clicked.connect(self._browse)
        row1.addWidget(browse)
        top.addLayout(row1)

        row2 = QHBoxLayout()
        row2.setSpacing(10)
        self.rb_manual = QRadioButton("手动扫描")
        self.rb_watch = QRadioButton("常驻监控")
        self.rb_manual.setChecked(True)
        self.rb_watch.toggled.connect(self._on_watch_toggled)
        row2.addWidget(self.rb_manual)
        row2.addWidget(self.rb_watch)
        row2.addSpacing(20)
        row2.addWidget(QLabel("出货方式："))
        self.ship_combo = QComboBox()
        self.ship_combo.addItem("单 PCS 出货", False)
        self.ship_combo.addItem("连片出货", True)
        row2.addWidget(self.ship_combo)
        row2.addSpacing(12)
        row2.addWidget(QLabel("时间范围："))
        self.time_combo = QComboBox()
        for label, minutes in TIME_OPTIONS:
            self.time_combo.addItem(label, minutes)
        row2.addWidget(self.time_combo)
        row2.addStretch(1)
        self.start_btn = QPushButton("开始扫描")
        self.start_btn.setObjectName("primary")
        self.start_btn.setMinimumHeight(38)
        self.start_btn.setStyleSheet("padding: 8px 26px; font-size: 14px;")
        self.start_btn.clicked.connect(self._on_start)
        row2.addWidget(self.start_btn)
        top.addLayout(row2)
        root.addWidget(top_card)

        splitter = QSplitter(Qt.Horizontal)

        left_card = QFrame()
        left_card.setObjectName("card")
        card_shadow(left_card)
        left = QVBoxLayout(left_card)
        left.setContentsMargins(10, 10, 10, 10)
        self.loading_row = QWidget()
        lr = QHBoxLayout(self.loading_row)
        lr.setContentsMargins(10, 4, 10, 8)
        lr.setSpacing(10)
        self.spinner = Spinner()
        self.loading_label = QLabel("正在扫描…")
        self.loading_label.setStyleSheet("color:#4b5563;")
        lr.addWidget(self.spinner)
        lr.addWidget(self.loading_label)
        lr.addStretch(1)
        self.loading_row.setVisible(False)
        left.addWidget(self.loading_row)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["料号", "文件", "状态", "说明"])
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.cellClicked.connect(self._on_row_clicked)
        left.addWidget(self.table)

        right_card = QFrame()
        right_card.setObjectName("card")
        card_shadow(right_card)
        right = QVBoxLayout(right_card)
        right.setContentsMargins(12, 12, 12, 12)
        self.preview = QLabel("点击不合格的文件，这里显示浏览图")
        self.preview.setObjectName("preview")
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumWidth(360)
        right.addWidget(self.preview)

        splitter.addWidget(left_card)
        splitter.addWidget(right_card)
        splitter.setSizes([780, 540])
        root.addWidget(splitter, 1)

        bottom = QHBoxLayout()
        self.summary = QLabel("尚未扫描")
        self.summary.setObjectName("summary")
        bottom.addWidget(self.summary, 1)
        root.addLayout(bottom)

        self.setStyleSheet(STYLE)
        self.statusBar().showMessage("就绪")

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

    def _apply_config(self, cfg: dict) -> None:
        self._cfg = cfg
        root = cfg.get("last_root") or str(Path.home() / "Desktop")
        self.path_edit.setText(root)
        idx = self.time_combo.findData(cfg.get("minutes"))
        if idx >= 0:
            self.time_combo.setCurrentIndex(idx)
        self._timer.setInterval(int(cfg.get("watch_interval", 10)) * 1000)

    # ------------------------------------------------------------- 动作
    def _browse(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "选择扫描目录", self.path_edit.text())
        if folder:
            self.path_edit.setText(folder)

    def _open_settings(self) -> None:
        dlg = SettingsDialog(self, config.load())
        if not dlg.exec():
            return
        cfg = dlg.result_config()
        saved = config.save(cfg)
        auto_ok = set_autostart(bool(cfg.get("auto_start")))
        self._apply_config(cfg)
        if saved and auto_ok:
            self.statusBar().showMessage("设置已保存")
            return
        problems = []
        if not saved:
            problems.append("设置文件写入失败")
        if not auto_ok:
            problems.append("开机自启动注册失败")
        message = "；".join(problems)
        self.statusBar().showMessage(f"设置保存失败：{message}")
        QMessageBox.warning(self, "设置未完全保存", message)

    def _on_start(self) -> None:
        if self.rb_watch.isChecked():
            self._toggle_monitor()
            return
        self._start_scan()

    def _next_scan_id(self) -> int:
        self._scan_seq += 1
        self._active_scan = self._scan_seq
        return self._scan_seq

    def _invalidate_active_scan(self) -> None:
        """让当前 session 失效：自增 id，之后到达的旧任务结果一律丢弃。"""
        self._scan_seq += 1
        self._active_scan = self._scan_seq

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

    def _monitor_status(self) -> str:
        root = self.path_edit.text().strip()
        interval = max(1, self._timer.interval() // 1000)
        return f"监控中：{root}（每 {interval} 秒检查一次）"

    def _launch_worker(self, worker: QObject, kind: str, on_finished, on_failed) -> bool:
        if self._thread is not None or self._shutting_down:
            return False
        self._task_kind = kind
        self._worker = worker
        thread = QThread(self)
        self._thread = thread
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.finished.connect(on_finished)
        worker.failed.connect(on_failed)
        # 标准收尾链：结果信号 → thread.quit() → worker/thread deleteLater。
        # 完成回调跑在 GUI 线程，这里不能 wait()，否则会冻结界面。
        worker.finished.connect(thread.quit)
        worker.failed.connect(thread.quit)
        worker.finished.connect(worker.deleteLater)
        worker.failed.connect(worker.deleteLater)
        thread.finished.connect(self._on_worker_thread_finished)
        thread.finished.connect(thread.deleteLater)
        thread.start()
        return True

    def _on_worker_thread_finished(self) -> None:
        """线程真正退出后再清引用，避免 worker 在 deleteLater 前被 Python 回收。"""
        thread = self.sender()
        if thread is self._thread:
            self._thread = None
            self._worker = None
            self._task_kind = ""

    def _finish_worker(self) -> None:
        """结果已回 GUI：只请求退出线程，deleteLater 由信号链收尾。"""
        if self._thread is not None:
            self._thread.quit()

    def _wait_current_task(self, timeout_ms: int = 10000) -> None:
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
        for extra in list(self._stuck_threads):
            extra.requestInterruption()
            if extra.wait(1000):
                self._stuck_threads.remove(extra)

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
        self.table.setRowCount(0)
        self._results.clear()
        self.preview.clear()
        self.summary.setText("扫描中…")
        self.start_btn.setEnabled(False)
        self._show_loading("正在扫描…")
        worker = Worker(root, bool(self.ship_combo.currentData()),
                        self.time_combo.currentData(), str(self._preview_dir),
                        scan_id=self._next_scan_id())
        if not self._launch_worker(worker, "scan", self._on_done, self._on_scan_failed):
            self.start_btn.setEnabled(True)
            self._hide_loading()
            self.summary.setText("扫描未启动")

    def _on_scan_failed(self, scan_id: int, message: str) -> None:
        self._finish_worker()
        if scan_id != self._active_scan or self._shutting_down:
            return
        self.start_btn.setEnabled(True)
        self._hide_loading()
        self._results = []
        self.table.setRowCount(0)
        self.summary.setText("扫描失败")
        self.preview.setText(f"扫描失败：{message}")
        self.statusBar().showMessage("扫描失败")

    def _on_done(self, scan_id: int, results) -> None:
        self._finish_worker()
        if scan_id != self._active_scan or self._shutting_down:
            return
        self.start_btn.setEnabled(True)
        self._hide_loading()
        self._results = list(results)
        self._fill_table()
        self._notify_bad_results(self._results)

    # ------------------------------------------------------------- 监控
    def _on_watch_toggled(self, checked: bool) -> None:
        if self._syncing:
            return
        if checked:
            self._start_monitor()
        else:
            self._stop_monitor()

    def _on_tray_monitor(self) -> None:
        if self._monitor_active:
            self._stop_monitor()
        else:
            self._start_monitor()

    def _toggle_monitor(self) -> None:
        if self._monitor_active:
            self._stop_monitor()
        else:
            self._start_monitor()

    def _start_monitor(self) -> None:
        if self._shutting_down or self._monitor_active:
            return
        if self._thread is not None:
            self.statusBar().showMessage("正在检查，请稍候再开始监控")
            self._set_mode(False)
            return
        root = self.path_edit.text().strip()
        if not root or not Path(root).is_dir():
            QMessageBox.warning(self, "路径无效", "请选择存在的扫描目录。")
            self._set_mode(False)
            return
        self._monitor.reset()
        self._monitor_active = True
        self._first_tick_done = False
        self._queued_stamps = {}
        self._set_mode(True)
        self.start_btn.setText("停止监控")
        self.start_btn.setEnabled(True)
        self.monitor_action.setText("停止监控")
        self.tray.setToolTip(f"监控中：{root}")
        self.statusBar().showMessage("正在准备监控…")
        self._show_loading("正在准备监控…")
        # 目录枚举放后台线程，GUI 只等信号。
        worker = MonitorScanWorker(root, {}, {}, scan_id=self._next_scan_id(), prime=True)
        if not self._launch_worker(worker, "monitor-prime",
                                   self._on_monitor_prime, self._on_monitor_failed):
            self._stop_monitor()

    def _stop_monitor(self) -> None:
        was_active = self._monitor_active or self._timer.isActive()
        if not was_active:
            self._set_mode(False)
            return
        self._monitor_active = False
        self._timer.stop()
        # 关键：让当前 session 失效，迟到结果会被 scan_id 检查丢弃。
        self._invalidate_active_scan()
        if self._thread is not None and self._task_kind in MONITOR_TASK_KINDS:
            self._thread.requestInterruption()
        self._queued_stamps = {}
        self._first_tick_done = False
        self._set_mode(False)
        self.start_btn.setText("开始扫描")
        self.start_btn.setEnabled(True)
        self.monitor_action.setText("开始监控")
        self.tray.setToolTip("鑫盈通达 FPC 工程自检工具")
        self._hide_loading()
        self.statusBar().showMessage("监控已停止")

    def _monitor_tick(self) -> None:
        """GUI 定时器只负责调度；枚举/差异计算都在 MonitorScanWorker 中。"""
        if self._shutting_down or not self._monitor_active:
            return
        if self._thread is not None:
            return
        root = self.path_edit.text().strip()
        if not root:
            return
        worker = MonitorScanWorker(
            root,
            known=self._monitor.known_copy(),
            pending=self._monitor.pending_copy(),
            scan_id=self._next_scan_id(),
        )
        self._launch_worker(worker, "monitor-tick",
                            self._on_monitor_snapshot, self._on_monitor_failed)

    def _on_monitor_prime(self, scan_id: int, bundle) -> None:
        self._finish_worker()
        if scan_id != self._active_scan or not self._monitor_active or self._shutting_down:
            return
        snapshot = getattr(bundle, "snapshot", {}) if bundle is not None else {}
        baseline_known = getattr(bundle, "baseline_known", None) if bundle is not None else None
        if baseline_known is None:
            # 兼容旧结果对象；正常路径由后台线程算好基线。
            recent = prime_state(self._monitor, snapshot)
        else:
            self._monitor.known = dict(baseline_known)
            self._monitor.pending = dict(getattr(bundle, "baseline_pending", {}) or {})
            recent = int(getattr(bundle, "recent_count", len(self._monitor.pending)))
        root = self.path_edit.text().strip()
        self.table.setRowCount(0)
        self._results.clear()
        self.preview.clear()
        self._first_tick_done = False
        self._timer.start()
        self.statusBar().showMessage(self._monitor_status())
        self.tray.setToolTip(f"监控中：{root}")
        self._tray_balloon("已开始常驻监控", "只检查新文件；历史资料不重复扫描。",
                           QSystemTrayIcon.Information, 3000)
        if recent:
            self._show_loading(f"发现 {recent} 个最近文件，正在确认…")
        else:
            self._hide_loading()
        # 立即做第二张快照，对最近文件做“连续两次一致”的稳定性确认。
        QTimer.singleShot(0, self._monitor_tick)

    def _on_monitor_failed(self, scan_id: int, message: str) -> None:
        kind = self._task_kind
        self._finish_worker()
        if scan_id != self._active_scan or self._shutting_down:
            return
        if not self._monitor_active:
            return
        if kind == "monitor-prime":
            self._stop_monitor()
            self.statusBar().showMessage(f"准备监控失败：{message}")
            self._tray_balloon("监控启动失败", message, QSystemTrayIcon.Warning, 5000)
            return
        if not self._first_tick_done:
            self._first_tick_done = True
            self._hide_loading()
            self.summary.setText("监控中，等待重试…")
        self.statusBar().showMessage(f"监控检查失败，稍后重试：{message}")

    def _on_monitor_snapshot(self, scan_id: int, bundle) -> None:
        self._finish_worker()
        if scan_id != self._active_scan or not self._monitor_active or self._shutting_down:
            return
        plan = getattr(bundle, "plan", None) if bundle is not None else None
        if plan is None:
            return
        self._monitor.apply_plan(plan)
        first = not self._first_tick_done
        self._first_tick_done = True
        if plan.items:
            if first:
                self._show_loading(f"正在检查 {len(plan.items)} 个文件…")
                self.summary.setText("正在检查最近文件…")
            else:
                self.statusBar().showMessage(f"发现 {len(plan.items)} 个新文件，检查中…")
            self._start_incremental(plan.items, plan.stamps, notify=not first)
        elif first:
            self._hide_loading()
            if self._monitor.pending:
                self.summary.setText("监控中，等待文件稳定…")
                self.preview.setText("监控中，等待文件稳定…")
            else:
                self.summary.setText("监控中，等待新文件…")
                self.preview.setText("监控中，等待新文件…")

    def _start_incremental(self, items, stamps, notify: bool = True) -> bool:
        if self._thread is not None or self._shutting_down:
            return False
        self._queued_stamps = dict(stamps)
        self._notify_on_results = bool(notify)
        worker = Worker(items=items, connector=bool(self.ship_combo.currentData()),
                        preview_dir=str(self._preview_dir), scan_id=self._next_scan_id())
        return self._launch_worker(worker, "incremental",
                                   self._on_incremental_done, self._on_incremental_failed)

    def _on_incremental_done(self, scan_id: int, results) -> None:
        queued = self._queued_stamps
        self._queued_stamps = {}
        notify = self._notify_on_results
        self._finish_worker()
        if scan_id != self._active_scan or not self._monitor_active or self._shutting_down:
            return
        results = list(results or [])
        by_path = {str(r.path): r for r in results}
        for key, stamp in queued.items():
            result = by_path.get(key)
            # 只有检查成功（ok / bad）才写 known；error 留在 pending 下一轮重试。
            if result is not None and result.status != "error":
                self._monitor.mark_checked(key, stamp)
        self._hide_loading()
        if results:
            self._append_results(results, incremental=True)
            self.statusBar().showMessage(self._monitor_status())
        else:
            self.summary.setText("监控中，等待新文件…")
        if notify:
            self._notify_bad_results(results)

    def _on_incremental_failed(self, scan_id: int, message: str) -> None:
        self._queued_stamps = {}
        self._finish_worker()
        if scan_id != self._active_scan or not self._monitor_active or self._shutting_down:
            return
        # 保持 pending 不动，下一轮快照稳定后会再次检查。
        if not self._first_tick_done:
            self._first_tick_done = True
            self._hide_loading()
            self.summary.setText("监控中，等待重试…")
        self.statusBar().showMessage(f"检查失败，稍后重试：{message}")

    def _notify_mode(self) -> str:
        return str(self._cfg.get("notify", "balloon") or "balloon")

    def _notifications_enabled(self) -> bool:
        return self._notify_mode() != "off"

    def _tray_balloon(self, title: str, msg: str,
                      icon=QSystemTrayIcon.Information, msecs: int = 3000) -> None:
        """所有气泡都走这里：不提醒或托盘不可用时完全不弹。"""
        if not self._notifications_enabled() or not self._tray_available:
            return
        try:
            self.tray.showMessage(title, msg, icon, msecs)
        except Exception:
            pass

    def _bad_results_message(self, bad) -> str:
        lines = [f"{r.model}：{r.path.name}" for r in bad[:NOTIFY_LIST_LIMIT]]
        remaining = len(bad) - NOTIFY_LIST_LIMIT
        if remaining > 0:
            lines.append(f"另有 {remaining} 个未列出")
        return "\n".join(lines)

    def _notify_bad_results(self, results) -> None:
        """一次扫描最多一个通知；超过上限只列前几条并说明剩余数量。"""
        if not self._notifications_enabled():
            return
        bad = [r for r in results if r.status == "bad"]
        if bad:
            self._notify("发现不合格文件", self._bad_results_message(bad))

    def _notify(self, title: str, msg: str) -> None:
        if not self._notifications_enabled():
            return
        if self._notify_mode() == "dialog":
            self._show_notify_dialog(title, msg)
        else:
            self._tray_balloon(title, msg, QSystemTrayIcon.Warning, 8000)

    def _show_notify_dialog(self, title: str, msg: str) -> None:
        # 同一时间只保留一个结果弹窗。
        if self._notify_box is not None:
            try:
                self._notify_box.close()
            except Exception:
                pass
            self._notify_box = None
        box = QMessageBox()
        box.setWindowTitle(title)
        box.setText(msg)
        box.setIcon(QMessageBox.Warning)
        # 非模态 + 置顶可见；不 setFocus / activateWindow，避免打断用户正在做的事。
        box.setWindowModality(Qt.NonModal)
        box.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        box.setAttribute(Qt.WA_ShowWithoutActivating, True)
        box.setAttribute(Qt.WA_DeleteOnClose, True)
        box.finished.connect(self._on_notify_box_closed)
        self._notify_box = box
        box.show()

    def _on_notify_box_closed(self, _result: int = 0) -> None:
        self._notify_box = None

    # ----------------------------------------------------------------- 结果
    def _fill_table(self) -> None:
        self.table.setRowCount(0)
        for r in self._results:
            self._insert_row(r)
        self._update_summary()

    def _append_results(self, results, incremental: bool = False) -> None:
        index = {str(r.path): i for i, r in enumerate(self._results)}
        for r in results:
            key = str(r.path)
            if key in index:
                row = index[key]
                self._results[row] = r
                self._fill_row(row, r)
            else:
                index[key] = len(self._results)
                self._results.append(r)
                self._insert_row(r)
        self._update_summary(incremental)

    def _insert_row(self, r: FileResult) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)
        self._fill_row(row, r)

    def _fill_row(self, row: int, r: FileResult) -> None:
        self.table.setItem(row, 0, QTableWidgetItem(r.model))
        name_item = QTableWidgetItem(r.path.name)
        name_item.setToolTip(str(r.path))
        self.table.setItem(row, 1, name_item)
        status_item = QTableWidgetItem(STATUS_TEXT.get(r.status, r.status))
        font = status_item.font()
        font.setPointSize(12)
        font.setBold(True)
        status_item.setFont(font)
        status_item.setForeground(QColor(STATUS_COLOR.get(r.status, "#24292f")))
        self.table.setItem(row, 2, status_item)
        seen_msgs = []
        for issue in r.issues:
            if issue.message not in seen_msgs:
                seen_msgs.append(issue.message)
        self.table.setItem(row, 3, QTableWidgetItem("；".join(seen_msgs)))
        self.table.setRowHeight(row, 34)

    def _update_summary(self, incremental: bool = False) -> None:
        total = len(self._results)
        bad = sum(1 for r in self._results if r.status == "bad")
        err = sum(1 for r in self._results if r.status == "error")
        ok = total - bad - err
        if total == 0:
            self.summary.setText("未发现可检查资料")
            if not incremental:
                self.preview.setText("未发现可检查资料")
                self.statusBar().showMessage("扫描完成：未发现可检查资料")
            return
        self.summary.setText(f"共扫描 {total} 个文件：合格 {ok} 个，不合格 {bad} 个，读取失败 {err} 个")
        if incremental:
            # 监控增量：预览和状态栏由监控流程维护，不覆盖用户正在看的内容。
            return
        self.statusBar().showMessage("扫描完成")
        if err > 0:
            self.preview.setText(f"有 {err} 个文件读取失败，结果不完整，请检查")
        elif bad > 0:
            self.preview.setText(f"发现 {bad} 个不合格文件，点击对应行查看浏览图")
        else:
            self.preview.setText("全部合格")

    def _on_row_clicked(self, row: int, _col: int) -> None:
        if not (0 <= row < len(self._results)):
            return
        r = self._results[row]
        if r.preview and r.preview.exists():
            pix = QPixmap(str(r.preview))
            if not pix.isNull():
                self.preview.setPixmap(pix.scaled(self.preview.size(), Qt.KeepAspectRatio,
                                                  Qt.SmoothTransformation))
                return
        if r.issues:
            self.preview.setText("\n".join(i.message for i in r.issues))
        else:
            self.preview.setText("该文件没有浏览图")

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
        self._monitor_active = False
        self._timer.stop()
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

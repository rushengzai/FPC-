"""QML 版正式源码入口。"""

from __future__ import annotations

import sys
from pathlib import Path

from PySide2.QtCore import QEvent, QObject, Qt, QUrl
from PySide2.QtGui import QIcon
from PySide2.QtQml import QQmlApplicationEngine
from PySide2.QtWidgets import QApplication, QMenu, QSystemTrayIcon

import config
from app_common import (
    APP_NAME,
    MI_EDITION_GENERIC,
    MI_EDITION_XYTD,
    _install_excepthook,
    _notify_startup_failure,
    create_install_mutex,
    fpc_app_version,
    fpc_log_path,
    resolve_mi_edition,
    setup_logging,
)
from ui.qml_bridge import AppBridge, register_qml_types
from ui.notifications import NotificationService
from ui.single_instance import SingleInstanceGuard

ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))


def create_engine(bridge: AppBridge) -> QQmlApplicationEngine:
    register_qml_types()
    engine = QQmlApplicationEngine()
    ctx = engine.rootContext()
    ctx.setContextProperty("bridge", bridge)
    ctx.setContextProperty("fileModel", bridge.files)
    ctx.setContextProperty("filteredFileModel", bridge.filtered_files)
    ctx.setContextProperty("checkModel", bridge.checks)
    bridge.mi.initialize()
    ctx.setContextProperty("miBridge", bridge.mi)
    engine.load(QUrl.fromLocalFile(str(ROOT / "ui" / "qml" / "Main.qml")))
    return engine


class QmlSystemShell(QObject):
    """把托盘、单实例和 QML 顶层窗口生命周期接到一起。"""

    def __init__(self, app: QApplication, window, logger, guard, background=False,
                 bridge=None, mi_edition=MI_EDITION_XYTD):
        super().__init__(app)
        self.app = app
        self.window = window
        self.logger = logger
        self.guard = guard
        self.bridge = bridge
        self.display_name = ("FPC 工程自检工具（通用版）" if mi_edition == MI_EDITION_GENERIC
                             else "鑫盈通达 FPC 工程自检工具")
        self.background = bool(background)
        self.quitting = False
        self.tray_available = bool(QSystemTrayIcon.isSystemTrayAvailable())
        self.tray = None
        self.notifications = None
        self._setup_tray()
        self._setup_notifications()
        self.window.installEventFilter(self)
        self.guard.activated.connect(self.show_window)
        self.app.setQuitOnLastWindowClosed(not self.tray_available)
        if self.background and self.tray_available:
            self.window.hide()
        else:
            self.window.show()
            if self.background:
                self.logger.warning("系统托盘不可用，--background 改为显示主窗口")

    def _setup_tray(self):
        self.tray = QSystemTrayIcon(self.app.windowIcon(), self)
        self.tray.setToolTip(self.display_name)
        self.menu = QMenu()
        self.menu.addAction("显示主窗口", self.show_window)
        self.menu.addAction("设置", self.open_settings)
        self.menu.addSeparator()
        self.menu.addAction("退出", self.quit_app)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(self._on_tray_activated)
        if self.tray_available:
            self.tray.show()

    def _setup_notifications(self):
        self.notifications = NotificationService(self)
        self.notifications.set_tray(self.tray, self.tray_available)
        if self.bridge is None:
            return
        self._sync_notification_config()
        self.bridge.scanCompleted.connect(self._notify_results)
        self.bridge.settingsNotifyIndexChanged.connect(self._sync_notification_config)

    def _sync_notification_config(self):
        modes = config.NOTIFY_MODES
        index = int(getattr(self.bridge, "settingsNotifyIndex", 0))
        index = max(0, min(index, len(modes) - 1))
        self.notifications.set_config({"notify": modes[index]})

    def _notify_results(self, results):
        if self.notifications is not None:
            self.notifications.notify_bad_results(results)

    def eventFilter(self, watched, event):
        if watched is self.window and event.type() == QEvent.Close:
            if self.quitting:
                return False
            if self.tray_available and QSystemTrayIcon.isSystemTrayAvailable():
                event.ignore()
                self.window.hide()
                self.tray.showMessage(
                    self.display_name,
                    "已最小化到托盘，双击图标可恢复。",
                    QSystemTrayIcon.Information,
                    3000,
                )
                return True
        return super().eventFilter(watched, event)

    def _on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.DoubleClick:
            self.show_window()

    def show_window(self):
        self.window.show()
        self.window.raise_()
        self.window.requestActivate()

    def open_settings(self):
        if hasattr(self.window, "openSettings"):
            self.window.openSettings()
        else:
            self.logger.info("托盘请求打开设置，QML 设置页尚未注册入口")
            self.show_window()

    def quit_app(self):
        if self.quitting:
            return
        self.quitting = True
        self.tray.hide()
        self.guard.close()
        self.app.quit()

    def close(self):
        self.tray.hide()
        self.guard.close()
        self.window.removeEventFilter(self)


def configure_high_dpi() -> None:
    """在创建 QApplication 前启用高 DPI 缩放与非整数倍率直通。"""
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)

    policy_enum = getattr(Qt, "HighDpiScaleFactorRoundingPolicy", None)
    if policy_enum is not None and hasattr(QApplication, "setHighDpiScaleFactorRoundingPolicy"):
        QApplication.setHighDpiScaleFactorRoundingPolicy(policy_enum.PassThrough)


def main() -> int:
    logger = setup_logging()
    mi_edition = resolve_mi_edition()
    logger.info(
        "启动 %s %s（Python %s，frozen=%s，入口=QML）",
        APP_NAME,
        fpc_app_version(),
        sys.version.split()[0],
        getattr(sys, "frozen", False),
    )
    logger.info("日志文件：%s", fpc_log_path())
    _install_excepthook(logger)
    create_install_mutex(mi_edition)
    try:
        import ctypes

        app_id = "FPCInspect.Generic" if mi_edition == MI_EDITION_GENERIC else "XYTD.FPCInspect"
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)
    except Exception:
        logger.debug("设置 AppUserModelID 失败", exc_info=True)

    configure_high_dpi()
    qapp = QApplication(sys.argv)
    qapp.setApplicationName(APP_NAME)
    qapp.setApplicationVersion(fpc_app_version())
    icon = ROOT / "assets" / "app.ico"
    if icon.exists():
        qapp.setWindowIcon(QIcon(str(icon)))

    guard = (SingleInstanceGuard(server_name="FPCInspectSingleInstance_Generic")
             if mi_edition == MI_EDITION_GENERIC else SingleInstanceGuard())
    if not guard.try_acquire():
        logger.info("已有实例，已发送激活请求")
        return 0

    bridge = None
    shell = None
    try:
        bridge = AppBridge(mi_edition=mi_edition)
        engine = create_engine(bridge)
        roots = engine.rootObjects()
        if not roots:
            raise RuntimeError("QML 加载失败：Main.qml 未产生根对象")
        background_mode = any(arg == "--background" for arg in sys.argv[1:])
        roots[0].setProperty("backgroundMode", background_mode)
        shell = QmlSystemShell(
            qapp,
            roots[0],
            logger,
            guard,
            background=background_mode,
            bridge=bridge,
            mi_edition=mi_edition,
        )
        qapp.aboutToQuit.connect(bridge.shutdown)
        qapp.aboutToQuit.connect(shell.close)
        return qapp.exec_()
    finally:
        if shell is None:
            if bridge is not None:
                bridge.shutdown()
            guard.close()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except BaseException as exc:
        _notify_startup_failure(exc)
        raise

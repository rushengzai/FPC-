"""QML 正式入口的系统壳回归测试。"""

from __future__ import annotations

import ast
import inspect
import logging
import os
import sys
import unittest
from unittest import mock
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    import app_qml
    from PySide2.QtCore import QEvent, QObject, Qt, Signal
    from PySide2.QtGui import QWindow
    from PySide2.QtWidgets import QApplication, QSystemTrayIcon
    from app_qml import QmlSystemShell, configure_high_dpi, main
    from ui.qml_bridge import AppBridge
except Exception as exc:  # pragma: no cover - 环境缺少 Qt 时跳过
    QApplication = None
    QmlSystemShell = None
    IMPORT_ERROR = exc
else:
    IMPORT_ERROR = None


@unittest.skipUnless(QmlSystemShell is not None, "QML 入口不可用：%s" % IMPORT_ERROR)
class TestHighDpiStartup(unittest.TestCase):
    def test_configure_high_dpi_enables_fractional_scaling(self):
        attribute_patch = mock.patch.object(QApplication, "setAttribute")
        policy_patch = mock.patch.object(QApplication, "setHighDpiScaleFactorRoundingPolicy")
        with attribute_patch as set_attribute, policy_patch as set_policy:
            configure_high_dpi()

        set_attribute.assert_any_call(Qt.AA_EnableHighDpiScaling, True)
        set_attribute.assert_any_call(Qt.AA_UseHighDpiPixmaps, True)
        set_policy.assert_called_once_with(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)

    def test_main_configures_high_dpi_before_creating_application(self):
        main_body = ast.parse(inspect.getsource(main)).body[0].body
        calls = [
            ast.dump(statement.value)
            for statement in main_body
            if isinstance(statement, (ast.Expr, ast.Assign, ast.AnnAssign))
            and isinstance(statement.value, ast.Call)
        ]
        configure_call = ast.dump(ast.parse("configure_high_dpi()", mode="eval").body)
        create_call = ast.dump(ast.parse("QApplication(sys.argv)", mode="eval").body)

        self.assertIn(configure_call, calls)
        self.assertIn(create_call, calls)
        self.assertLess(calls.index(configure_call), calls.index(create_call))


@unittest.skipUnless(QmlSystemShell is not None, "QML 入口不可用：%s" % IMPORT_ERROR)
class TestMiEditionStartup(unittest.TestCase):
    def test_main_passes_edition_and_only_generic_uses_a_separate_instance_name(self):
        for edition, app_id in (("xytd", "XYTD.FPCInspect"), ("generic", "FPCInspect.Generic")):
            with self.subTest(edition=edition):
                make_guard = mock.Mock()
                make_bridge = mock.Mock()
                make_shell = mock.Mock()
                create_mutex = mock.Mock()
                ctypes = mock.Mock()
                app = mock.Mock()
                app.exec_.return_value = 0
                engine = mock.Mock()
                engine.rootObjects.return_value = [mock.Mock()]
                with mock.patch.multiple(
                    app_qml, setup_logging=mock.Mock(), fpc_log_path=mock.Mock(),
                    _install_excepthook=mock.Mock(), create_install_mutex=create_mutex,
                    resolve_mi_edition=mock.Mock(return_value=edition),
                    configure_high_dpi=mock.Mock(), QApplication=mock.Mock(return_value=app), QIcon=mock.Mock(),
                    SingleInstanceGuard=make_guard, AppBridge=make_bridge,
                    create_engine=mock.Mock(return_value=engine), QmlSystemShell=make_shell,
                ), mock.patch.dict(sys.modules, {"ctypes": ctypes}):
                    self.assertEqual(main(), 0)

                create_mutex.assert_called_once_with(edition)
                ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID.assert_called_once_with(app_id)
                make_bridge.assert_called_once_with(mi_edition=edition)
                self.assertEqual(make_shell.call_args.kwargs["mi_edition"], edition)
                if edition == "generic":
                    make_guard.assert_called_once_with(server_name="FPCInspectSingleInstance_Generic")
                else:
                    make_guard.assert_called_once_with()


@unittest.skipUnless(QmlSystemShell is not None, "QML 入口不可用：%s" % IMPORT_ERROR)
class TestQmlSystemShell(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _shell(self, tray_available, bridge=None, **kwargs):
        window = QWindow()
        guard = mock.Mock()
        logger = logging.getLogger("test.qml.entry")
        patcher = mock.patch.object(
            QSystemTrayIcon, "isSystemTrayAvailable", return_value=tray_available
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        shell = QmlSystemShell(self.app, window, logger, guard, bridge=bridge, **kwargs)
        self.addCleanup(shell.close)
        return shell, window, guard

    def test_close_hides_window_when_tray_is_available(self):
        shell, window, _guard = self._shell(True)
        event = QEvent(QEvent.Close)

        handled = shell.eventFilter(window, event)

        self.assertTrue(handled)
        self.assertFalse(window.isVisible())
        self.assertFalse(event.isAccepted())

    def test_generic_tray_uses_generic_display_name(self):
        shell, window, _guard = self._shell(True, mi_edition="generic")
        name = "FPC 工程自检工具（通用版）"

        self.assertEqual(shell.tray.toolTip(), name)
        with mock.patch.object(shell.tray, "showMessage") as show_message:
            self.assertTrue(shell.eventFilter(window, QEvent(QEvent.Close)))

        self.assertEqual(show_message.call_args.args[0], name)

    def test_generic_autostart_does_not_reuse_xytd_setting(self):
        cfg = {"auto_start": True}
        with mock.patch("ui.qml_bridge.bridge.config.load", return_value=cfg), \
                mock.patch("ui.qml_bridge.bridge.config.save", return_value=True), \
                mock.patch("ui.qml_bridge.bridge.is_autostart_enabled", return_value=False) as read_auto, \
                mock.patch("ui.qml_bridge.bridge.set_autostart", return_value=True) as write_auto:
            bridge = AppBridge(mi_edition="generic")
            self.addCleanup(bridge.shutdown)
            self.assertFalse(bridge.settingsAutoStart)
            self.assertTrue(bridge.saveSettings("", 0, False))

        read_auto.assert_called_once_with("generic")
        write_auto.assert_called_once_with(False, edition="generic")
        self.assertTrue(cfg["auto_start"])

    def test_close_is_allowed_when_tray_is_unavailable(self):
        shell, window, _guard = self._shell(False)
        event = QEvent(QEvent.Close)

        handled = shell.eventFilter(window, event)

        self.assertFalse(handled)
        self.assertTrue(event.isAccepted())

    def test_quit_closes_single_instance_guard(self):
        shell, _window, guard = self._shell(False)

        shell.quit_app()

        guard.close.assert_called_once_with()

    def test_scan_results_use_notification_service(self):
        class BridgeProbe(QObject):
            scanCompleted = Signal(object)
            settingsNotifyIndexChanged = Signal()
            settingsNotifyIndex = 0

        bridge = BridgeProbe()
        shell, _window, _guard = self._shell(False, bridge=bridge)
        shell.notifications.notify_bad_results = mock.Mock()
        results = [mock.Mock(status="bad")]

        bridge.scanCompleted.emit(results)

        shell.notifications.notify_bad_results.assert_called_once_with(results)

    def test_background_mode_skips_first_intro_timer(self):
        qml = (Path(__file__).resolve().parents[1] / "ui" / "qml" / "Main.qml").read_text(encoding="utf-8")
        self.assertIn("property bool backgroundMode: false", qml)
        self.assertIn("api.introAvailable && !win.backgroundMode", qml)


if __name__ == "__main__":
    unittest.main()

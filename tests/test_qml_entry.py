"""QML 正式入口的系统壳回归测试。"""

from __future__ import annotations

import logging
import os
import unittest
from unittest import mock
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide2.QtCore import QEvent, QObject, Signal
    from PySide2.QtGui import QWindow
    from PySide2.QtWidgets import QApplication, QSystemTrayIcon
    from app_qml import QmlSystemShell
except Exception as exc:  # pragma: no cover - 环境缺少 Qt 时跳过
    QApplication = None
    QmlSystemShell = None
    IMPORT_ERROR = exc
else:
    IMPORT_ERROR = None


@unittest.skipUnless(QmlSystemShell is not None, "QML 入口不可用：%s" % IMPORT_ERROR)
class TestQmlSystemShell(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _shell(self, tray_available, bridge=None):
        window = QWindow()
        guard = mock.Mock()
        logger = logging.getLogger("test.qml.entry")
        patcher = mock.patch.object(
            QSystemTrayIcon, "isSystemTrayAvailable", return_value=tray_available
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        shell = QmlSystemShell(self.app, window, logger, guard, bridge=bridge)
        self.addCleanup(shell.close)
        return shell, window, guard

    def test_close_hides_window_when_tray_is_available(self):
        shell, window, _guard = self._shell(True)
        event = QEvent(QEvent.Close)

        handled = shell.eventFilter(window, event)

        self.assertTrue(handled)
        self.assertFalse(window.isVisible())
        self.assertFalse(event.isAccepted())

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

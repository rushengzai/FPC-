"""QML 应用桥接层的关键状态回归测试。"""

from __future__ import annotations

import unittest
from unittest import mock

try:
    from PySide2.QtWidgets import QApplication
    from ui.qml_bridge import AppBridge
except Exception as exc:  # pragma: no cover - 环境缺少 PySide2 时跳过
    QApplication = None
    AppBridge = None
    IMPORT_ERROR = exc
else:
    IMPORT_ERROR = None


@unittest.skipUnless(AppBridge is not None, "QML 桥接层不可用：%s" % (IMPORT_ERROR,))
class TestQmlTimeRange(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _bridge(self):
        with mock.patch.object(AppBridge, "_load_last_root"):
            return AppBridge()

    def test_days_are_converted_to_service_minutes(self):
        bridge = self._bridge()

        bridge.timeRange = 7

        self.assertEqual(bridge.timeRange, 7)
        self.assertEqual(bridge._time_range, 7 * 24 * 60)

    def test_unknown_time_range_falls_back_to_all_files(self):
        bridge = self._bridge()

        bridge.timeRange = 1

        self.assertEqual(bridge.timeRange, 0)
        self.assertIsNone(bridge._time_range)


if __name__ == "__main__":
    unittest.main()

"""QML 应用桥接层的关键状态回归测试。"""

from __future__ import annotations

import unittest
from pathlib import Path
from unittest import mock

try:
    from PySide2.QtWidgets import QApplication
    from ui.qml_bridge import AppBridge, FileListModel
    from ui.qml_bridge.bridge import _preview_directory
except Exception as exc:  # pragma: no cover - 环境缺少 PySide2 时跳过
    QApplication = None
    AppBridge = None
    FileListModel = None
    _preview_directory = None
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

    def test_preview_directory_falls_back_when_config_directory_is_blocked(self):
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            blocked = Path(td) / "blocked"
            blocked.write_text("file", encoding="utf-8")
            with mock.patch("ui.qml_bridge.bridge.config.config_dir", return_value=blocked):
                preview_dir = _preview_directory()
            self.assertTrue(preview_dir.exists())
            probe = preview_dir / "test-write.tmp"
            probe.write_bytes(b"ok")
            probe.unlink()

    def test_preview_source_prefers_vector_file(self):
        import tempfile
        from types import SimpleNamespace

        with tempfile.TemporaryDirectory() as td:
            png = Path(td) / "preview.png"
            svg = png.with_suffix(".svg")
            png.write_bytes(b"png")
            svg.write_text("<svg />", encoding="utf-8")
            bridge = self._bridge()
            result = SimpleNamespace(preview=png)
            with mock.patch.object(bridge, "_current_result", return_value=result):
                self.assertTrue(bridge.previewSource.endswith("preview.svg"))

    def test_nesting_preview_uses_a_new_url_for_each_run(self):
        import tempfile
        from types import SimpleNamespace
        from core import nesting

        with tempfile.TemporaryDirectory() as td:
            bridge = self._bridge()
            bridge._nesting_source = str(Path(td) / "source.dxf")
            plan = SimpleNamespace(
                board_width=250.0, board_height=100.0, quantity=1,
                spacing_x=2.0, spacing_y=2.0, margin=10.0,
            )
            output_paths = []

            def write_preview(_plan, path):
                output_paths.append(path)
                path.write_bytes(b"dxf")
                return path

            def render_preview(_path, _issues, output, **_kwargs):
                output.write_bytes(b"png")
                return output

            with mock.patch.object(nesting, "make_plan", return_value=plan), \
                    mock.patch.object(nesting, "write_preview", side_effect=write_preview), \
                    mock.patch("ui.qml_bridge.bridge.render_dxf", side_effect=render_preview):
                bridge.runNesting(2.0, 2.0, 10.0, False, False, 0.0, False, 0)
                first = bridge.nestingPreviewPng
                bridge.runNesting(2.0, 2.0, 10.0, False, False, 0.0, False, 0)
                second = bridge.nestingPreviewPng

            self.assertNotEqual(first, second)
            self.assertNotEqual(output_paths[0], output_paths[1])


@unittest.skipUnless(AppBridge is not None, "QML 桥接层不可用：%s" % (IMPORT_ERROR,))
class TestQmlSettingsAndIntro(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _bridge(self):
        with mock.patch.object(AppBridge, "_load_last_root"):
            return AppBridge()

    def test_save_settings_updates_bridge_and_persists_values(self):
        bridge = self._bridge()
        saved = {}
        with mock.patch("ui.qml_bridge.bridge.config.load", return_value={}), \
                mock.patch("ui.qml_bridge.bridge.config.save", side_effect=lambda cfg: saved.update(cfg) or True), \
                mock.patch("ui.qml_bridge.bridge.set_autostart", return_value=True):
            self.assertTrue(bridge.saveSettings("C:/FPC", 1, True))

        self.assertEqual(saved["last_root"], "C:/FPC")
        self.assertEqual(saved["notify"], "dialog")
        self.assertTrue(saved["auto_start"])
        self.assertEqual(bridge.scanDir, "C:/FPC")
        self.assertEqual(bridge.settingsDefaultPath, "C:/FPC")
        self.assertEqual(bridge.settingsNotifyIndex, 1)
        self.assertTrue(bridge.settingsAutoStart)

    def test_failed_settings_save_reports_error(self):
        bridge = self._bridge()
        errors = []
        bridge.errorOccurred.connect(errors.append)
        with mock.patch("ui.qml_bridge.bridge.config.load", return_value={}), \
                mock.patch("ui.qml_bridge.bridge.config.save", return_value=False), \
                mock.patch("ui.qml_bridge.bridge.set_autostart", return_value=True):
            self.assertFalse(bridge.saveSettings("C:/FPC", 0, False))
        self.assertTrue(any("设置文件写入失败" in message for message in errors))

    def test_mark_intro_seen_persists_current_version(self):
        bridge = self._bridge()
        self.assertTrue(bridge.appVersion)
        cfg = {"seen_intro_versions": []}
        saved = {}
        with mock.patch("ui.qml_bridge.bridge.config.load", return_value=cfg), \
                mock.patch("ui.qml_bridge.bridge.config.save", side_effect=lambda value: saved.update(value) or True):
            self.assertTrue(bridge.markIntroSeen())
        self.assertIn(bridge.appVersion, saved["seen_intro_versions"])
        self.assertFalse(bridge.introAvailable)

    def test_failed_intro_save_keeps_intro_available(self):
        bridge = self._bridge()
        bridge._intro_available = True
        with mock.patch("ui.qml_bridge.bridge.config.load", return_value={"seen_intro_versions": []}), \
                mock.patch("ui.qml_bridge.bridge.config.save", return_value=False):
            self.assertFalse(bridge.markIntroSeen())
        self.assertTrue(bridge.introAvailable)


@unittest.skipUnless(FileListModel is not None, "QML 文件模型不可用：%s" % (IMPORT_ERROR,))
class TestFileRowDetails(unittest.TestCase):
    def test_counts_exclude_skip_and_project_all_details(self):
        from core.models import CheckDetail, FileResult

        result = FileResult(
            model="M1",
            version="A0",
            path=Path("M1-A0.dxf"),
            kind="jg",
            checks=[
                CheckDetail("通过项", "pass", evidence="通过依据"),
                CheckDetail("失败项", "fail", evidence="失败依据"),
                CheckDetail("复核项", "error", evidence="复核依据"),
                CheckDetail("跳过项", "skip", reason="不适用"),
            ],
        )
        model = FileListModel()
        model.set_results([result])
        index = model.index(0, 0)

        self.assertEqual(model.data(index, FileListModel.CheckTotalRole), 3)
        self.assertEqual(model.data(index, FileListModel.IssueTotalRole), 2)
        details = model.data(index, FileListModel.DetailsRole)
        self.assertEqual(len(details), 4)
        self.assertEqual(details[-1]["verdict"], "不适用")
        self.assertEqual(details[-1]["evidence"], "不适用")


@unittest.skipUnless(AppBridge is not None, "QML 桥接层不可用：%s" % (IMPORT_ERROR,))
class TestQmlScanProgress(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _bridge(self):
        with mock.patch.object(AppBridge, "_load_last_root"):
            return AppBridge()

    def test_start_scan_initializes_indeterminate_progress(self):
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            bridge = self._bridge()
            bridge.scanDir = td
            with mock.patch("ui.qml_bridge.bridge._preview_directory",
                            return_value=Path(td)), \
                    mock.patch.object(bridge._scans, "launch", return_value=True):
                bridge.startScan()

            self.assertTrue(bridge.scanning)
            self.assertEqual(bridge.scanProgress, 0.0)
            self.assertTrue(bridge.scanIndeterminate)
            self.assertFalse(bridge.scanCancelled)
            self.assertEqual(bridge.scanStageText, "正在扫描目录…")

    def test_progress_updates_and_ignores_old_scan_id(self):
        bridge = self._bridge()
        scan_id = bridge._scans.next_scan_id()
        bridge._on_progress(scan_id, 2, 4, "正在检查 2 / 4 个文件")

        self.assertEqual(bridge.scanProgress, 0.5)
        self.assertFalse(bridge.scanIndeterminate)
        self.assertEqual((bridge.scanDone, bridge.scanTotal), (2, 4))
        self.assertEqual(bridge.scanStageText, "正在检查 2 / 4 个文件")

        bridge._on_progress(scan_id - 1, 4, 4, "旧任务")
        self.assertEqual(bridge.scanProgress, 0.5)
        self.assertEqual(bridge.scanStageText, "正在检查 2 / 4 个文件")

    def test_cancel_scan_preserves_current_progress(self):
        bridge = self._bridge()
        bridge._scanning = True
        bridge._scan_progress = 0.5
        with mock.patch.object(bridge._scans, "request_interruption"), \
                mock.patch.object(bridge._scans, "invalidate_active_scan"):
            bridge.cancelScan()

        self.assertTrue(bridge.scanCancelled)
        self.assertFalse(bridge.scanIndeterminate)
        self.assertEqual(bridge.scanProgress, 0.5)
        self.assertEqual(bridge.scanStageText, "已取消扫描")
        self.assertFalse(bridge.scanning)

    def test_done_sets_full_progress_or_keeps_empty_progress(self):
        bridge = self._bridge()
        scan_id = bridge._scans.next_scan_id()
        bridge._scan_total = 1
        with mock.patch.object(bridge.files, "set_results"), \
                mock.patch.object(bridge, "_refresh_summary"), \
                mock.patch.object(bridge, "_set_current"):
            bridge._on_done(scan_id, [])
        self.assertEqual(bridge.scanProgress, 1.0)
        self.assertFalse(bridge.scanIndeterminate)

        empty_id = bridge._scans.next_scan_id()
        bridge._scan_total = 0
        bridge._scan_progress = 0.4
        with mock.patch.object(bridge.files, "set_results"), \
                mock.patch.object(bridge, "_refresh_summary"), \
                mock.patch.object(bridge, "_set_current"):
            bridge._on_done(empty_id, [])
        self.assertEqual(bridge.scanProgress, 0.0)


if __name__ == "__main__":
    unittest.main()

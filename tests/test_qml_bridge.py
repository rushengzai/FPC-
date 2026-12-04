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

    def test_browse_uses_draft_and_only_returns_selection(self):
        bridge = self._bridge()
        original = bridge.settingsDefaultPath
        with mock.patch("ui.qml_bridge.bridge.QFileDialog.getExistingDirectory",
                        side_effect=["new", ""]) as dialog:
            self.assertEqual(bridge.browseDefaultScanDir(""), "new")
            self.assertEqual(dialog.call_args.args[-1], original)
            self.assertEqual(bridge.browseDefaultScanDir("draft"), "")
            self.assertEqual(dialog.call_args.args[-1], "draft")
        self.assertEqual(bridge.settingsDefaultPath, original)
        self.assertEqual(bridge.boardWidthOptions, [250, 260])
        bridge.boardWidth = 272.25
        self.assertEqual(bridge.boardWidth, 272.25)

    def test_proxy_mapping_and_summary_share_status_counts(self):
        from core.models import FileResult, CheckDetail
        bridge = self._bridge()
        proxy = bridge.filtered_files
        rows = [FileResult("M", "A0", Path(f"{i}.dxf"), "jg", verdict)
                for i, verdict in enumerate(("ok", "bad", "error", "ok"))]
        rows[3].checks = [CheckDetail("检查", "skip")]
        bridge._on_done(bridge._scans.active_scan, rows)
        self.assertEqual(bridge.summary, "共扫描 4 个文件，合格 1 个，不合格 1 个，待复核 1 个，不适用 1 个")
        for kind, source in (("bad", 1), ("warn", 2), ("na", 3), ("ok", 0)):
            proxy.statusFilter = kind
            self.assertEqual(proxy.rowCount(), 1)
            self.assertEqual(proxy.sourceRow(0), source)
            self.assertEqual(proxy.proxyRow(source), 0)
            self.assertEqual(proxy.proxyRow((source + 1) % 4), -1)
            self.assertEqual(proxy.row_data(0), bridge.files.row_data(source))
            self.assertEqual(proxy.row_data(1), {})
        proxy.statusFilter = ""
        self.assertEqual(proxy.rowCount(), 4)
        self.assertEqual(proxy.sourceRow(3), 3)
        self.assertEqual(proxy.proxyRow(-1), -1)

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

    def test_preview_source_returns_fallback_png_even_with_old_svg(self):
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
                self.assertTrue(bridge.previewSource.endswith("preview.png"))

    def test_nesting_scene_revision_and_memory_scene(self):
        import tempfile
        from types import SimpleNamespace
        from core import nesting
        from core.vector_scene import VectorPath, VectorScene
        from helpers import make_dxf_doc

        with tempfile.TemporaryDirectory() as td:
            source = make_dxf_doc(
                td, "source.dxf",
                lambda doc: doc.modelspace().add_lwpolyline(
                    [(0, 0), (20, 0), (20, 10), (0, 10)], close=True))
            bridge = self._bridge()
            bridge.setNestingSource(str(source))
            plan = SimpleNamespace(
                board_width=250.0, board_height=100.0, quantity=1,
                spacing_x=2.0, spacing_y=2.0, margin=10.0,
            )
            scene = VectorScene((0.0, 0.0, 250.0, 100.0), (
                VectorPath("frame", ((0.0, 0.0), (250.0, 100.0))),))
            with mock.patch.object(nesting, "plan_and_build_scene",
                                  return_value=(plan, object(), scene)):
                source_revision = bridge.nestingSceneRevision
                bridge.runNesting(2.0, 2.0, 10.0, False, False, 0.0, False, 0)
                first_revision = bridge.nestingSceneRevision
                self.assertGreater(first_revision, source_revision)
                self.assertIs(bridge.get_vector_scene("nesting"), scene)
                bridge.runNesting(2.0, 2.0, 10.0, False, False, 0.0, False, 0)
                self.assertGreater(bridge.nestingSceneRevision, first_revision)
                self.assertIs(bridge.get_vector_scene("nesting"), scene)

            bridge.setNestingSource(str(source))
            self.assertIsNone(bridge.get_vector_scene("nesting"))
            failed_revision = bridge.nestingSceneRevision
            with mock.patch.object(nesting, "plan_and_build_scene",
                                  side_effect=ValueError("bad nesting")):
                bridge.runNesting(2.0, 2.0, 10.0, False, False, 0.0, False, 0)
            self.assertGreater(bridge.nestingSceneRevision, failed_revision)
            self.assertIsNone(bridge.get_vector_scene("nesting"))


@unittest.skipUnless(AppBridge is not None, "QML 桥接层不可用：%s" % (IMPORT_ERROR,))
class TestQmlPreviewScene(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _bridge(self):
        with mock.patch.object(AppBridge, "_load_last_root"):
            return AppBridge()

    def _result(self, path, kind="jg", status="bad"):
        from core.models import FileResult, Issue
        return FileResult(
            model="M1", version="A0", path=Path(path), kind=kind,
            status=status, issues=[Issue("solid", "问题", [(3.0, 4.0)])])

    def test_preview_scene_is_lazy_cached_and_invalidated_by_mtime(self):
        import os
        import tempfile
        from core import vector_scene
        from helpers import make_dxf_doc

        with tempfile.TemporaryDirectory() as td:
            source = make_dxf_doc(
                td, "preview.dxf",
                lambda doc: doc.modelspace().add_lwpolyline(
                    [(0, 0), (20, 0), (20, 10), (0, 10)], close=True))
            bridge = self._bridge()
            result = self._result(source)
            bridge._results = [result]
            bridge.files.set_results([result])
            bridge.selectRow(0)
            self.assertTrue(bridge.hasPreviewScene)
            with mock.patch.object(
                    vector_scene, "load_file_vector_scene",
                    wraps=vector_scene.load_file_vector_scene) as loader:
                first = bridge.get_vector_scene("preview")
                second = bridge.get_vector_scene("preview")
                self.assertIsNotNone(first)
                self.assertIs(first, second)
                self.assertEqual(loader.call_count, 1)
                stat = source.stat()
                os.utime(source, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1000000))
                third = bridge.get_vector_scene("preview")
                self.assertIsNotNone(third)
                self.assertEqual(loader.call_count, 2)

    def test_error_jg_preview_scene_includes_issue_marker(self):
        import tempfile
        from core.models import FileResult, Issue
        from helpers import make_dxf_doc

        with tempfile.TemporaryDirectory() as td:
            source = make_dxf_doc(
                td,
                "review.dxf",
                lambda doc: doc.modelspace().add_line((0, 0), (20, 10)),
            )
            bridge = self._bridge()
            result = FileResult(
                model="M1",
                version="A0",
                path=Path(source),
                kind="jg",
                status="error",
                issues=[Issue("error", "需人工复核", [(10.0, 20.0)])],
            )
            bridge._results = [result]
            bridge.files.set_results([result])
            bridge.selectRow(0)

            self.assertTrue(bridge.hasPreviewScene)
            scene = bridge.get_vector_scene("preview")
            self.assertIsNotNone(scene)
            self.assertIn((10.0, 20.0), scene.markers)

    def test_jg_preview_depends_on_status_and_revision_refreshes(self):
        import tempfile
        from helpers import make_dxf_doc

        with tempfile.TemporaryDirectory() as td:
            source = make_dxf_doc(
                td, "preview.dxf",
                lambda doc: doc.modelspace().add_line((0, 0), (10, 10)))
            bridge = self._bridge()
            bad = self._result(source, "jg", "bad")
            bridge._results = [bad]
            bridge.files.set_results([bad])
            bridge.selectRow(0)
            revision = bridge.previewSceneRevision
            self.assertTrue(bridge.hasPreviewScene)
            self.assertIsNotNone(bridge.get_vector_scene("preview"))

            good = self._result(source, "jg", "ok")
            bridge._results = [good]
            bridge.files.set_results([good])
            bridge._current = -1
            bridge.selectRow(0)
            self.assertGreater(bridge.previewSceneRevision, revision)
            self.assertFalse(bridge.hasPreviewScene)
            self.assertIsNone(bridge.get_vector_scene("preview"))

            bridge._current = -1
            before_rescan = bridge.previewSceneRevision
            bridge._set_current(-1)
            self.assertGreater(bridge.previewSceneRevision, before_rescan)

    def test_gerber_preview_status_markers_and_cache(self):
        import tempfile
        from core import vector_scene

        with tempfile.TemporaryDirectory() as td:
            source = Path(td) / "preview.gbr"
            source.write_text(
                "%FSLAX24Y24*%\n%MOMM*%\n%ADD10C,0.100*%\nD10*\n"
                "X0Y0D02*\nX200000Y100000D01*\nM02*\n", encoding="ascii")
            invalid = source.with_name("invalid.gbr")
            invalid.write_text("M02*\n", encoding="ascii")
            bridge = self._bridge()
            results = [self._result(source, "gerber", status) for status in ("bad", "error", "ok")]
            results.extend((self._result(source.with_suffix(".drl"), "drl", "bad"),
                            self._result(invalid, "gerber", "error")))
            bridge._results = results
            bridge.files.set_results(results)

            with mock.patch.object(vector_scene, "load_file_vector_scene",
                                   wraps=vector_scene.load_file_vector_scene) as loader:
                bridge.selectRow(0)
                self.assertTrue(bridge.hasPreviewScene)
                self.assertEqual(loader.call_count, 0)
                scene = bridge.get_vector_scene("preview")
                self.assertIsInstance(scene, vector_scene.VectorScene)
                self.assertEqual(scene.markers, ((3.0, 4.0),))

                bridge.selectRow(1)
                self.assertTrue(bridge.hasPreviewScene)
                self.assertIs(bridge.get_vector_scene("preview"), scene)

                for row in (2, 3):
                    bridge.selectRow(row)
                    self.assertFalse(bridge.hasPreviewScene)
                    self.assertIsNone(bridge.get_vector_scene("preview"))

                bridge.selectRow(0)
                self.assertIs(bridge.get_vector_scene("preview"), scene)
                self.assertEqual(loader.call_count, 1)

            bridge.selectRow(4)
            self.assertTrue(bridge.hasPreviewScene)
            with self.assertLogs("ui.qml_bridge.bridge", level="WARNING"):
                self.assertIsNone(bridge.get_vector_scene("preview"))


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

    def test_failed_settings_save_includes_config_error_reason(self):
        bridge = self._bridge()
        errors = []
        bridge.errorOccurred.connect(errors.append)
        reason = "无写入权限或被安全软件拦截（如火绒/360）"
        with mock.patch("ui.qml_bridge.bridge.config.load", return_value={}), \
                mock.patch("ui.qml_bridge.bridge.config.save", return_value=False), \
                mock.patch("ui.qml_bridge.bridge.config.last_save_error", return_value=reason) as last_error, \
                mock.patch("ui.qml_bridge.bridge.set_autostart", return_value=True):
            self.assertFalse(bridge.saveSettings("C:/FPC", 0, False))
        self.assertEqual(errors, [f"设置保存失败：设置文件写入失败（{reason}）"])
        last_error.assert_called_once_with(consume=True)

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

    def test_failed_intro_save_includes_config_error_reason(self):
        bridge = self._bridge()
        bridge._intro_available = True
        errors = []
        bridge.errorOccurred.connect(errors.append)
        reason = "无写入权限或被安全软件拦截（如火绒/360）"
        with mock.patch("ui.qml_bridge.bridge.config.load", return_value={}), \
                mock.patch("ui.qml_bridge.bridge.config.save", return_value=False), \
                mock.patch("ui.qml_bridge.bridge.config.last_save_error", return_value=reason) as last_error:
            self.assertFalse(bridge.markIntroSeen())
        self.assertEqual(errors, [f"功能介绍确认记录写入失败（{reason}），下次启动仍会显示。"])
        self.assertTrue(bridge.introAvailable)
        last_error.assert_called_once_with(consume=True)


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
                            side_effect=AssertionError("扫描期不需要预览目录")), \
                    mock.patch.object(bridge._scans, "launch", return_value=True):
                bridge.startScan()

            self.assertEqual(bridge.summary, "正在扫描文件…")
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

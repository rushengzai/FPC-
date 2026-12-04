"""正式扫描与按需预览的跨线程回归。"""
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from PySide2.QtCore import QUrl
from PySide2.QtGui import QImage
from PySide2.QtWidgets import QApplication

from core import service, vector_scene
from core.models import FileResult, Issue
from helpers import make_dxf
from ui.qml_bridge.bridge import AppBridge


class TestPreviewOnDemand(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.jg = self.root / "A0" / "JG"
        self.jg.mkdir(parents=True)
        self.path = make_dxf(self.jg, "shape.dxf", self._duplicate)
        with mock.patch.object(AppBridge, "_load_last_root"):
            self.bridge = AppBridge()
        self.addCleanup(self.bridge.shutdown)

    @staticmethod
    def _duplicate(msp):
        for _ in range(2):
            msp.add_line((0, 0), (10, 10))

    def _wait(self, condition):
        deadline = time.monotonic() + 5
        while not condition() and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(0.005)
        self.assertTrue(condition())

    def _select(self, paths):
        results = [FileResult("M", "A0", p, "jg", "bad", [Issue("dup", "重线")]) for p in paths]
        self.bridge._on_done(self.bridge._scans.active_scan, results)
        return results

    def test_scan_skips_render_and_reuses_bad_jg(self):
        self.bridge.scanDir = str(self.root / "A0")
        with mock.patch.object(service, "render_dxf") as render, \
                mock.patch.object(service, "_jg_checks", wraps=service._jg_checks) as check:
            for _ in range(2):
                self.bridge.startScan()
                self._wait(lambda: not self.bridge.scanning and not self.bridge._scans.busy)
                result = self.bridge.files.result_at(0)
                self.assertEqual(result.status, "bad")
                self.assertIsNone(result.preview)
                self.assertEqual(self.bridge.previewSource, "")
            render.assert_not_called()
            self.assertEqual(check.call_count, 1)

    def test_async_ready_reuses_cache_and_ignores_late_result(self):
        other = make_dxf(self.jg, "other.dxf", self._duplicate)
        self._select([self.path, other])
        started, release = threading.Event(), threading.Event()
        threads, states = [], []
        load = vector_scene.load_file_vector_scene
        def slow(path, issues):
            threads.append(threading.get_ident())
            if path == self.path:
                started.set()
                release.wait(4)
            return load(path, issues)
        self.bridge.previewSceneChanged.connect(lambda: states.append(self.bridge.previewLoading))
        with mock.patch.object(vector_scene, "load_file_vector_scene", side_effect=slow) as loader:
            self.bridge.requestPreviewScene()
            self.assertTrue(started.wait(2))
            self.assertIsNone(self.bridge.get_vector_scene("preview"))
            self.bridge.selectRow(1)
            revision = self.bridge.previewSceneRevision
            self.bridge.requestPreviewScene()
            release.set()
            self._wait(lambda: not self.bridge.previewLoading)
            self.assertEqual(self.bridge.previewSceneRevision, revision + 1)
            self.assertTrue(self.bridge.hasPreviewScene)
            self.assertIsNotNone(self.bridge.get_vector_scene("preview"))
            self.bridge.requestPreviewScene()
            self.assertEqual(loader.call_count, 2)
        self.assertIn(True, states)
        self.assertFalse(states[-1])
        self.assertEqual(len(set(threads)), 1)
        self.assertNotIn(threading.get_ident(), threads)

    def test_vector_failure_renders_only_png_in_same_worker(self):
        result, = self._select([self.path])
        threads = []
        def fail(*args):
            threads.append(threading.get_ident())
            raise ValueError("无法提取矢量场景")
        render = service.render_fallback_preview
        def fallback(snapshot, directory):
            threads.append(threading.get_ident())
            return render(snapshot, directory)
        with mock.patch.object(vector_scene, "load_file_vector_scene", side_effect=fail), \
                mock.patch.object(service, "render_fallback_preview", side_effect=fallback), \
                mock.patch("ui.qml_bridge.bridge._preview_directory", return_value=self.root), \
                self.assertLogs("ui.qml_bridge.bridge", "ERROR"):
            self.bridge.requestPreviewScene()
            self._wait(lambda: not self.bridge.previewLoading)
        self.assertEqual(len(threads), 2)
        self.assertEqual(threads[0], threads[1])
        self.assertNotEqual(threads[0], threading.get_ident())
        self.assertFalse(self.bridge.hasPreviewScene)
        url = QUrl(self.bridge.previewSource)
        self.assertEqual(Path(url.toLocalFile()), result.preview)
        self.assertFalse(QImage(url.toLocalFile()).isNull())
        self.assertFalse(result.preview.with_suffix(".svg").exists())

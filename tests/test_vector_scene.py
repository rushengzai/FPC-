"""矢量场景提取与内存拼版回归。"""

from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import ezdxf
from PySide2.QtCore import QPointF
from PySide2.QtGui import QImage, QPainter
from PySide2.QtWidgets import QApplication

from core.nesting import plan_and_build_scene
from core.models import Issue
from core.vector_scene import (
    VectorPath,
    VectorScene,
    collect_issue_markers,
    extract_vector_scene,
    load_file_vector_scene,
)
from helpers import make_dxf_doc
from ui.qml_bridge.dxf_canvas import DxfCanvas


class TestVectorScene(unittest.TestCase):
    def test_extracts_frame_content_fills_and_points(self):
        doc = ezdxf.new()
        frame = doc.layers.new("FRAME")
        del frame
        msp = doc.modelspace()
        msp.add_line((0, 0), (10, 0), dxfattribs={"layer": "FRAME"})
        msp.add_point((2, 3), dxfattribs={"layer": "FRAME"})
        msp.add_lwpolyline([(1, 1), (4, 1), (4, 4)], close=True)
        msp.add_solid([(5, 1), (7, 1), (7, 3), (5, 3)])

        scene = extract_vector_scene(doc)

        self.assertIsInstance(scene, VectorScene)
        self.assertEqual(scene.bounds, (0.0, 0.0, 10.0, 4.0))
        self.assertTrue(any(path.layer_kind == "frame" for path in scene.paths))
        self.assertTrue(any(path.layer_kind == "content" for path in scene.paths))
        self.assertTrue(any(path.filled for path in scene.paths))
        self.assertIn(("frame", 2.0, 3.0), scene.points)

    def test_empty_document_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "没有可绘制"):
            extract_vector_scene(ezdxf.new())

    def test_issue_markers_are_deduplicated_and_included_in_bounds(self):
        issues = [
            Issue("a", "a", [(1.00001, 2.00001), (4.0, 5.0)]),
            Issue("b", "b", [(1.00002, 2.00002), (9.0, 9.0)]),
        ]
        markers = collect_issue_markers(issues, per_issue_limit=1)
        self.assertEqual(markers, ((1.00001, 2.00001),))
        doc = ezdxf.new()
        doc.modelspace().add_line((0, 0), (2, 2))
        scene = extract_vector_scene(doc, markers=((20.0, -5.0),))
        self.assertEqual(scene.markers, ((20.0, -5.0),))
        self.assertEqual(scene.bounds, (0.0, -5.0, 20.0, 2.0))

    def test_load_file_vector_scene_reads_dxf_and_reports_errors(self):
        with tempfile.TemporaryDirectory() as td:
            source = make_dxf_doc(
                td, "unit.dxf",
                lambda doc: doc.modelspace().add_lwpolyline(
                    [(0, 0), (20, 0), (20, 10), (0, 10)], close=True))
            issue = Issue("solid", "bad", [(7.0, 3.0), (7.00001, 3.00001)])
            scene = load_file_vector_scene(source, [issue])
            self.assertEqual(scene.markers, ((7.0, 3.0),))
            with self.assertRaises(Exception):
                load_file_vector_scene(Path(td) / "missing.dxf")
            broken = Path(td) / "broken.dxf"
            broken.write_bytes(b"not a dxf")
            with self.assertRaises(Exception):
                load_file_vector_scene(broken)

    def test_load_gerber_geometry_and_issue_markers(self):
        commands = (
            "%FSLAX24Y24*%", "%MOMM*%", "%ADD10C,0.200*%", "%ADD11C,1.000*%",
            "%ADD12R,2.000X1.000*%", "%ADD13O,2.000X1.000*%",
            "%AMTARGET*6,0,0,1.5,0.05,0.05,3,0.1,0.9,0*%", "%ADD14TARGET*%",
            "D10*", "G01*",
            "X0Y0D02*", "X20000Y0D01*", "X20000Y0D01*",
            "X40000Y0D02*", "G75*", "G03X30000Y10000I-10000J0D01*",
            "X70000Y10000D02*", "G02X70000Y10000I-10000J0D01*",
            "G01*", "G36*", "X0Y20000D02*", "X20000Y20000D01*",
            "X20000Y40000D01*", "X0Y40000D01*", "X0Y20000D01*", "G37*",
            "D11*", "X30000Y30000D03*", "D12*", "X50000Y30000D03*",
            "D13*", "X80000Y30000D03*", "D14*", "X15000Y60000D03*",
            "%LPC*%", "D10*", "X30000Y30000D03*", "M02*",
        )
        with tempfile.TemporaryDirectory() as td:
            source = Path(td) / "board.GBR"
            source.write_text("\n".join(commands), encoding="ascii")
            scene = load_file_vector_scene(source, [Issue("board", "缺图", [(10.0, 20.0)])])

        line, arc, circle, region, round_pad, rect_pad, obround_pad, target, clear_pad = scene.paths
        self.assertEqual(line.points, ((0.0, 0.0), (2.0, 0.0)))
        self.assertIn(("content", 2.0, 0.0), scene.points)
        self.assertEqual((arc.points[0], arc.points[-1]), ((4.0, 0.0), (3.0, 1.0)))
        self.assertTrue(all(x > 3.0 and y > 0.0 for x, y in arc.points[1:-1]))
        self.assertEqual(len(circle.points), 17)
        self.assertEqual(circle.points[0], circle.points[-1])
        self.assertLess(circle.points[1][1], circle.points[0][1])
        for shape, size in ((region, 5), (round_pad, 13), (rect_pad, 5), (obround_pad, 9)):
            self.assertEqual(len(shape.points), size)
            self.assertEqual(shape.points[0], shape.points[-1])
            self.assertEqual(shape.layer_kind, "content")
            self.assertTrue(shape.filled)
        self.assertEqual(clear_pad.layer_kind, "frame")
        self.assertEqual(len(clear_pad.points), 9)
        self.assertFalse(clear_pad.filled)
        self.assertEqual(target.points[0], (0.75, 5.25))
        self.assertEqual(target.points[2], (2.25, 6.75))
        self.assertFalse(target.filled)
        self.assertEqual(scene.markers, ((10.0, 20.0),))
        self.assertEqual(scene.bounds, (0.0, 0.0, 10.0, 20.0))

    def test_gerber_missing_empty_and_malformed_files_raise(self):
        with tempfile.TemporaryDirectory() as td:
            source = Path(td) / "board.gbr"
            with self.assertRaises(FileNotFoundError):
                load_file_vector_scene(source)
            source.write_text("M02*\n", encoding="ascii")
            with self.assertRaisesRegex(ValueError, "没有可绘制"):
                load_file_vector_scene(source, [Issue("board", "缺图", [(10.0, 20.0)])])
            source.write_text("%FSLAX24Y24*%\n%MOMM*%\nD99*\nM02*\n", encoding="ascii")
            with self.assertRaises(SyntaxError):
                load_file_vector_scene(source)

    def test_plan_and_build_scene_stays_in_memory(self):
        with tempfile.TemporaryDirectory() as td:
            source = make_dxf_doc(
                td, "unit.dxf",
                lambda doc: doc.modelspace().add_lwpolyline(
                    [(0, 0), (20, 0), (20, 10), (0, 10)], close=True))
            before = {path.name for path in Path(td).iterdir()}
            plan, _doc, scene = plan_and_build_scene(
                source, 2.0, 2.0, 10.0, False, None, None)
            after = {path.name for path in Path(td).iterdir()}

        self.assertEqual(scene.bounds, (0.0, 0.0, 250.0, plan.board_height))
        self.assertEqual(before, after)


class TestCanvasCache(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["canvas-test", "-platform", "offscreen"])

    def canvas(self, count=2500):
        line = VectorPath("frame", ((0, 0), (100, 100)))
        scene = VectorScene((0, 0, 100, 100), (line,) * count, markers=((55, 65),))
        canvas = DxfCanvas()
        canvas.setWidth(320)
        canvas.setHeight(200)
        canvas.bridge = SimpleNamespace(get_vector_scene=lambda key: scene if key == "preview" else None)
        canvas.sceneKey = "preview"
        return canvas

    def paint(self, canvas, dpr=1, painter_class=QPainter):
        image = QImage(round(canvas.width() * dpr), round(canvas.height() * dpr),
                       QImage.Format_ARGB32_Premultiplied)
        image.setDevicePixelRatio(dpr)
        painter = painter_class(image)
        try:
            canvas.paint(painter)
        finally:
            painter.end()
        return image

    def test_interaction_blits_until_timer_settles_and_markers_stay_aligned(self):
        canvas = self.canvas()
        with mock.patch.object(canvas, "_render_vector_layer", wraps=canvas._render_vector_layer) as render:
            self.paint(canvas)
            cached = canvas._cached_image
            self.paint(canvas)
            marker = (55, 65)
            old = QPointF(*canvas._world_to_screen(*marker))
            self.assertLess(cached.pixelColor(round(old.x()), round(old.y())).red(), 80)
            projected = []

            class TrackingPainter(QPainter):
                def drawImage(self, origin, image):
                    projected.append(self.worldTransform().map(old + origin))
                    super().drawImage(origin, image)

            canvas.panBy(30, -20)
            canvas.zoomBy(1.5, 120, 70)
            self.assertTrue(canvas._interacting)
            moving = self.paint(canvas, painter_class=TrackingPainter)
            self.assertIs(canvas._cached_image, cached)
            self.assertEqual(render.call_count, 1)
            sx, sy = canvas._world_to_screen(*marker)
            self.assertEqual(len(projected), 1)
            self.assertAlmostEqual(projected[0].x(), sx, delta=1e-6)
            self.assertAlmostEqual(projected[0].y(), sy, delta=1e-6)

            self.assertEqual(canvas._settle_timer.interval(), 120)
            deadline = time.monotonic() + 2
            while canvas._interacting and time.monotonic() < deadline:
                self.app.processEvents()
                time.sleep(0.005)
            self.assertFalse(canvas._interacting)
            settled = self.paint(canvas)
            self.paint(canvas)
            self.assertEqual(render.call_count, 2)
            self.assertEqual(canvas._cache_state[2:5], (canvas.zoom, canvas._pan_x, canvas._pan_y))
            for image in (moving, settled):
                for dx in (0, 11):
                    color = image.pixelColor(round(sx + dx), round(sy))
                    self.assertGreater(color.red(), color.green() + 50)
                outside = image.pixelColor(round(sx + 16), round(sy))
                self.assertLessEqual(outside.red(), outside.green() + 50)

    def test_theme_reset_resize_and_revision_invalidate_during_interaction(self):
        canvas = self.canvas()
        self.paint(canvas)
        for name, change in (
                ("theme", lambda: setattr(canvas, "darkBackground", False)),
                ("reset", canvas.resetView),
                ("width", lambda: canvas.setWidth(400)),
                ("height", lambda: canvas.setHeight(240)),
                ("revision", lambda: setattr(canvas, "revision", 1))):
            with self.subTest(name=name):
                canvas.panBy(10, 5)
                self.assertTrue(canvas._settle_timer.isActive())
                change()
                self.assertIsNone(canvas._cached_image)
                self.assertIsNone(canvas._cache_state)
                self.assertFalse(canvas._settle_timer.isActive())
                self.assertFalse(canvas._interacting)
                image = self.paint(canvas)
                self.assertEqual(image.pixelColor(0, 0).name(), "#f6f8f5")
                self.assertEqual(canvas._cache_state[:2], (canvas.width(), canvas.height()))
                if name == "reset":
                    self.assertEqual(canvas._cache_state[2:5], (1, 0, 0))
        canvas.sceneKey = "missing"
        self.assertFalse(canvas.hasScene)
        self.assertIsNone(canvas._cached_image)
        self.assertEqual(self.paint(canvas).pixelColor(200, 120).name(), "#f6f8f5")

    def test_device_scale_change_regenerates_at_native_resolution(self):
        canvas = self.canvas()
        self.paint(canvas)
        canvas.panBy(5, 2)
        image = self.paint(canvas, dpr=2)
        self.assertEqual(canvas._cached_image.size(), image.size())
        self.assertEqual(canvas._cached_image.devicePixelRatio(), 2)
        self.assertEqual(canvas._cache_state[2:5], (1, 5, 2))

    def test_small_scene_stays_vector_and_fills_are_only_compiled_once(self):
        canvas = self.canvas(count=2000)
        with mock.patch.object(canvas, "_render_vector_layer", wraps=canvas._render_vector_layer) as render:
            self.paint(canvas)
            canvas.panBy(2, 3)
            self.paint(canvas)
            self.assertEqual(render.call_count, 2)
            self.assertIsNone(canvas._cached_image)
            self.assertFalse(canvas._settle_timer.isActive())

        polygon = ((0, 0), (1, 1), (0, 1))
        scene = VectorScene((0, 0, 1, 1), tuple(VectorPath(layer, polygon, True)
                                                 for layer in ("frame", "content")))
        canvas._compile_scene(scene)
        for fill, stroke in ((canvas._frame_fill_path, canvas._frame_stroke_path),
                             (canvas._content_fill_path, canvas._content_stroke_path)):
            self.assertFalse(fill.isEmpty())
            self.assertTrue(stroke.isEmpty())


if __name__ == "__main__":
    unittest.main()


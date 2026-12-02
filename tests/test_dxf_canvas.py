"""原生 Qt 矢量画布回归。"""

from __future__ import annotations

import os
import tempfile
import unittest
from dataclasses import replace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide2.QtCore import QUrl
from PySide2.QtGui import QImage, QPainter
from PySide2.QtQml import QQmlApplicationEngine
from PySide2.QtWidgets import QApplication

from core.nesting import plan_and_build_scene
from helpers import make_dxf_doc
from ui.qml_bridge.dxf_canvas import DxfCanvas, register_qml_types


class _Bridge:
    def __init__(self, scene):
        self.scene = scene

    def get_vector_scene(self, key):
        return self.scene if key in ("nesting", "preview") else None


class TestDxfCanvas(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        register_qml_types()
        with tempfile.TemporaryDirectory() as td:
            source = make_dxf_doc(
                td, "unit.dxf",
                lambda doc: doc.modelspace().add_lwpolyline(
                    [(0, 0), (20, 0), (20, 10), (0, 10)], close=True))
            _plan, _doc, cls.scene = plan_and_build_scene(
                source, 2.0, 2.0, 10.0, False, None, None)

    def _canvas(self):
        canvas = DxfCanvas()
        canvas.setWidth(320)
        canvas.setHeight(200)
        canvas.bridge = _Bridge(self.scene)
        canvas.sceneKey = "nesting"
        canvas.revision = 1
        return canvas

    def test_scene_loads_and_paints_in_both_themes(self):
        canvas = self._canvas()
        self.assertTrue(canvas.hasScene)
        self.assertEqual(canvas.zoom, 1.0)
        for dark in (True, False):
            canvas.darkBackground = dark
            image = QImage(320, 200, QImage.Format_ARGB32)
            image.fill(0)
            painter = QPainter(image)
            canvas.paint(painter)
            painter.end()
            colors = [image.pixelColor(x, y)
                      for x in range(image.width())
                      for y in range(image.height())]
            self.assertTrue(any(color.alpha() > 0 for color in colors))
            self.assertTrue(any(color.green() > color.red() + 20 for color in colors))

        hole_x, hole_y = canvas._world_to_screen(237.0, 5.0)
        self.assertGreater(hole_x, canvas.width() / 2.0)
        self.assertGreater(hole_y, canvas.height() / 2.0)

    def test_zoom_pan_and_reset_keep_anchor(self):
        canvas = self._canvas()
        anchor = (110.0, 80.0)
        xmin, ymin, xmax, ymax = self.scene.bounds
        scale = canvas._base_scale()
        world = ((anchor[0] - canvas.width() / 2.0) / scale + (xmin + xmax) / 2.0,
                 (canvas.height() / 2.0 - anchor[1]) / scale + (ymin + ymax) / 2.0)
        before = canvas._world_to_screen(*world)
        canvas.zoomBy(2.0, anchor[0], anchor[1])
        after = canvas._world_to_screen(*world)
        self.assertEqual(canvas.zoom, 2.0)
        self.assertAlmostEqual(before[0], after[0], places=3)
        self.assertAlmostEqual(before[1], after[1], places=3)
        canvas.panBy(12.0, -8.0)
        self.assertEqual((canvas._pan_x, canvas._pan_y), (62.0, 12.0))
        canvas.darkBackground = not canvas.darkBackground
        self.assertEqual(canvas.zoom, 2.0)
        self.assertEqual((canvas._pan_x, canvas._pan_y), (62.0, 12.0))
        canvas.resetView()
        self.assertEqual(canvas.zoom, 1.0)
        self.assertEqual((canvas._pan_x, canvas._pan_y), (0.0, 0.0))
        canvas.zoomBy(1000.0, 0.0, 0.0)
        self.assertEqual(canvas.zoom, 50.0)
        canvas.zoomBy(0.001, 0.0, 0.0)
        self.assertEqual(canvas.zoom, 0.5)

    def test_markers_render_red_and_follow_world_projection_after_zoom(self):
        scene = replace(self.scene, markers=((125.0, 15.0),))
        canvas = DxfCanvas()
        canvas.setWidth(320)
        canvas.setHeight(200)
        canvas.bridge = _Bridge(scene)
        canvas.sceneKey = "preview"
        canvas.revision = 1
        canvas.darkBackground = True
        canvas.zoomBy(10.0, canvas.width() / 2.0, canvas.height() / 2.0)
        sx, sy = canvas._world_to_screen(125.0, 15.0)
        self.assertAlmostEqual(sx, canvas.width() / 2.0, places=3)
        self.assertAlmostEqual(sy, canvas.height() / 2.0, places=3)
        image = QImage(320, 200, QImage.Format_ARGB32)
        image.fill(0)
        painter = QPainter(image)
        canvas.paint(painter)
        painter.end()
        red = [image.pixelColor(x, y) for x in range(320) for y in range(200)
               if image.pixelColor(x, y).red() > 180 and
               image.pixelColor(x, y).red() > image.pixelColor(x, y).green() + 50]
        self.assertTrue(red)
        canvas.darkBackground = False
        image.fill(0)
        painter = QPainter(image)
        canvas.paint(painter)
        painter.end()
        self.assertTrue(any(color.red() > 150 and color.red() > color.green() + 40
                            for x in range(320) for y in range(200)
                            for color in (image.pixelColor(x, y),)))

    def test_qml_module_loads(self):
        with tempfile.NamedTemporaryFile(suffix=".qml", mode="w", encoding="utf-8", delete=False) as handle:
            handle.write("import QtQuick 2.15\nimport FPCInspect 1.0\nDxfCanvas { width: 100; height: 80 }\n")
            path = handle.name
        try:
            engine = QQmlApplicationEngine()
            engine.load(QUrl.fromLocalFile(path))
            self.assertEqual(len(engine.rootObjects()), 1)
        finally:
            os.unlink(path)


if __name__ == "__main__":
    unittest.main()


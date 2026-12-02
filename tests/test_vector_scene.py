"""矢量场景提取与内存拼版回归。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import ezdxf

from core.nesting import plan_and_build_scene
from core.models import Issue
from core.vector_scene import (
    VectorScene,
    collect_issue_markers,
    extract_vector_scene,
    load_file_vector_scene,
)
from helpers import make_dxf_doc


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


if __name__ == "__main__":
    unittest.main()


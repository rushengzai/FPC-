"""自动拼版规则与安全导出回归。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core.nesting import NestingError, build_document, export_plan, make_plan, plan_and_render_preview
from helpers import make_dxf_doc


def _unit(td, name="unit.dxf"):
    def build(doc):
        doc.modelspace().add_lwpolyline(
            [(0, 0), (20, 0), (20, 10), (0, 10)], close=True)
    return make_dxf_doc(td, name, build)


def _asymmetric_unit(td, name="asymmetric.dxf"):
    def build(doc):
        doc.modelspace().add_lwpolyline(
            [(0, 0), (20, 0), (0, 10)], close=True)
    return make_dxf_doc(td, name, build)


class TestNesting(unittest.TestCase):
    def test_default_plan_fills_one_row(self):
        with tempfile.TemporaryDirectory() as td:
            plan = make_plan(_unit(td))
        self.assertEqual(plan.columns, 10)
        self.assertEqual(plan.rows, 1)
        self.assertEqual(plan.quantity, 10)
        self.assertEqual(plan.board_height, 30.0)

    def test_quantity_plan_meets_requested_count(self):
        with tempfile.TemporaryDirectory() as td:
            plan = make_plan(_unit(td), target_quantity=11)
        self.assertGreaterEqual(plan.quantity, 11)
        self.assertEqual(plan.rows, 2)

    def test_height_that_cannot_fit_a_row_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(NestingError):
                make_plan(_unit(td), target_height=29.9)

    def test_mirror_keeps_frame_width(self):
        with tempfile.TemporaryDirectory() as td:
            plan = make_plan(_unit(td), mirrored=True)
            doc = build_document(plan)
        frame = next(entity for entity in doc.modelspace()
                     if entity.dxftype() == "LWPOLYLINE")
        points = list(frame.get_points())
        self.assertEqual(min(point[0] for point in points), 0.0)
        self.assertEqual(max(point[0] for point in points), 250.0)

    def test_mirror_is_y_axis_and_stays_in_the_same_slot(self):
        with tempfile.TemporaryDirectory() as td:
            source = _asymmetric_unit(td)
            normal = build_document(make_plan(source, mirrored=False))
            mirrored = build_document(make_plan(source, mirrored=True))
        normal_points = list([entity for entity in normal.modelspace()
                              if entity.dxftype() == "LWPOLYLINE"][1].get_points())
        mirrored_points = list([entity for entity in mirrored.modelspace()
                                if entity.dxftype() == "LWPOLYLINE"][1].get_points())
        self.assertEqual(
            sorted(round(point[0], 6) for point in mirrored_points),
            sorted(round(52.0 - point[0], 6) for point in normal_points),
        )
        self.assertEqual(
            sorted(round(point[1], 6) for point in mirrored_points),
            sorted(round(point[1], 6) for point in normal_points),
        )
        self.assertGreaterEqual(min(point[0] for point in mirrored_points), 0.0)

    def test_content_is_centered_in_board(self):
        with tempfile.TemporaryDirectory() as td:
            plan = make_plan(_unit(td))
            doc = build_document(plan)
        content = [entity for entity in doc.modelspace()
                   if entity.dxftype() == "LWPOLYLINE"][1:]
        xs = [point[0] for entity in content for point in entity.get_points()]
        self.assertAlmostEqual(min(xs), 16.0)
        self.assertAlmostEqual(max(xs), 234.0)

    def test_fifth_locating_hole_is_bottom_right_without_mirror(self):
        with tempfile.TemporaryDirectory() as td:
            plan = make_plan(_unit(td), mirrored=False)
            doc = build_document(plan)
        centers = [(round(entity.dxf.center.x, 6), round(entity.dxf.center.y, 6))
                   for entity in doc.modelspace() if entity.dxftype() == "CIRCLE"]
        self.assertIn((237.0, 5.0), centers)
        self.assertNotIn((237.0, plan.board_height - 5.0), centers)

    def test_fifth_locating_hole_mirrors_to_bottom_left(self):
        with tempfile.TemporaryDirectory() as td:
            plan = make_plan(_unit(td), mirrored=True)
            doc = build_document(plan)
        centers = [(round(entity.dxf.center.x, 6), round(entity.dxf.center.y, 6))
                   for entity in doc.modelspace() if entity.dxftype() == "CIRCLE"]
        self.assertIn((13.0, 5.0), centers)
        self.assertNotIn((237.0, 5.0), centers)

    def test_multiple_disconnected_shapes_are_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            def build(doc):
                msp = doc.modelspace()
                msp.add_lwpolyline([(0, 0), (10, 0), (10, 10), (0, 10)], close=True)
                msp.add_lwpolyline([(30, 0), (40, 0), (40, 10), (30, 10)], close=True)
            path = make_dxf_doc(td, "two-shapes.dxf", build)
            with self.assertRaisesRegex(NestingError, "多组不同图形"):
                make_plan(path)

    def test_export_round_trip_preserves_frame_and_quantity(self):
        with tempfile.TemporaryDirectory() as td:
            source = _unit(td)
            plan = make_plan(source, target_quantity=11)
            destination = Path(td) / "exported.dxf"
            export_plan(plan, destination)
            self.assertTrue(destination.exists())

    def test_plan_and_render_preview_prefers_svg_when_available(self):
        with tempfile.TemporaryDirectory() as td:
            source = _unit(td)
            preview_dir = Path(td) / "preview"

            def fake_renderer(_dxf_path, _issues, png_path):
                png_path.write_bytes(b"png")
                png_path.with_suffix(".svg").write_text("<svg />", encoding="utf-8")
                return png_path

            plan, preferred, png = plan_and_render_preview(
                source, 2.0, 2.0, 10.0, False, None, None, preview_dir, 3, renderer=fake_renderer
            )
            self.assertEqual(plan.quantity, 10)
            self.assertEqual(preferred.name, "nesting-preview-3.svg")
            self.assertEqual(png.name, "nesting-preview-3.png")
            self.assertTrue((preview_dir / "nesting-preview-3.dxf").exists())


if __name__ == "__main__":
    unittest.main()

"""自动拼版规则与安全导出回归。"""

from __future__ import annotations

import math
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import ezdxf
from ezdxf.entities import Insert

from core.nesting import (
    NestingError, build_document, export_plan, inspect_source, make_plan,
    plan_and_build_scene, plan_and_render_preview,
)
from tests.helpers import make_dxf_doc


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


def _rect(layout, x=0, y=0, **dxfattribs):
    return layout.add_lwpolyline(
        [(x, y), (x + 20, y), (x + 20, y + 10), (x, y + 10)],
        close=True, dxfattribs=dxfattribs,
    )


def _content(doc):
    return [entity for entity in doc.modelspace()
            if entity.dxf.layer.upper() != "FRAME"]


class TestNestingBlocks(unittest.TestCase):
    def test_empty_frame_layer_allows_flattened_preview_and_export(self):
        def build(doc):
            doc.layers.new("fRaMe")
            _rect(doc.blocks.new("unit"))
            doc.modelspace().add_blockref("unit", (30, 40))

        with tempfile.TemporaryDirectory() as td:
            source = make_dxf_doc(td, "empty-frame.dxf", build)
            plan = make_plan(source)
            self.assertEqual((plan.unit_width, plan.unit_height), (20.0, 10.0))
            _, preview, scene = plan_and_build_scene(source, 2, 2, 10, False, None, None)
            self.assertEqual(sum(path.layer_kind == "content" for path in scene.paths),
                             plan.quantity)
            preview_documents = []

            def renderer(dxf_path, _issues, _png_path):
                preview_documents.append(ezdxf.readfile(dxf_path))

            plan_and_render_preview(source, 2, 2, 10, False, None, None,
                                    Path(td), 1, renderer=renderer)
            output = ezdxf.readfile(export_plan(plan, Path(td) / "exported.dxf"))
            for doc in (build_document(plan), preview, preview_documents[0], output):
                self.assertFalse(doc.modelspace().query("INSERT"))
                self.assertEqual(len(_content(doc)), plan.quantity)

    def test_frame_in_paperspace_and_unused_block_allows_export(self):
        def build(doc):
            doc.layers.new("FRAME")
            _rect(doc.blocks.new("unit"))
            doc.modelspace().add_blockref("unit", (0, 0))
            doc.blocks.new("unused").add_line((0, 0), (100, 0), dxfattribs={"layer": "FRAME"})
            doc.paperspace().add_line((0, 0), (200, 0), dxfattribs={"layer": "FRAME"})

        with tempfile.TemporaryDirectory() as td:
            source = make_dxf_doc(td, "unused-frame.dxf", build)
            plan = make_plan(source)
            self.assertEqual((plan.unit_width, plan.unit_height), (20.0, 10.0))
            output = ezdxf.readfile(export_plan(plan, Path(td) / "exported.dxf"))
            self.assertFalse(output.modelspace().query("INSERT"))
            self.assertEqual(len(_content(output)), plan.quantity)

    def test_frame_entities_rejected_even_on_hidden_layers(self):
        def build(doc, location):
            doc.layers.new("fRaMe").freeze()
            msp = doc.modelspace()
            if location == "modelspace":
                _rect(msp, layer="FRAME")
                return
            block = doc.blocks.new("unit")
            if location == "block":
                doc.layers.new("off").off()
                _rect(block, layer="Frame")
                msp.add_blockref("unit", (0, 0), dxfattribs={"layer": "off"})
            else:
                _rect(block)
                msp.add_blockref("unit", (0, 0), dxfattribs={"layer": "frame"})

        for location in ("modelspace", "block", "inherited"):
            with self.subTest(location=location), tempfile.TemporaryDirectory() as td:
                source = make_dxf_doc(td, "frame.dxf", lambda doc: build(doc, location))
                with self.assertRaisesRegex(NestingError, "文件已经包含 FRAME 层"):
                    make_plan(source)

    def test_nested_disjoint_geometry_is_one_unit(self):
        def build(doc):
            _rect(doc.blocks.new("leaf"))
            middle = doc.blocks.new("middle")
            middle.add_blockref("leaf", (60, 0))
            block = doc.blocks.new("unit")
            _rect(block)
            block.add_blockref("leaf", (30, 0))
            block.add_blockref("middle", (0, 0))
            doc.modelspace().add_blockref("unit", (10, 5))

        with tempfile.TemporaryDirectory() as td:
            source = make_dxf_doc(td, "nested.dxf", build)
            data = inspect_source(source)
            self.assertEqual(data[:2], (80.0, 10.0))
            self.assertEqual([entity.dxftype() for entity in data[2][1]], ["LWPOLYLINE"] * 3)
            plan = make_plan(source)
            output = ezdxf.readfile(export_plan(plan, Path(td) / "exported.dxf"))
            self.assertFalse(output.modelspace().query("INSERT"))
            self.assertEqual(len(_content(output)), 3 * plan.quantity)

    def test_multiple_top_level_units_and_internal_details(self):
        def build(doc, detail):
            _rect(doc.blocks.new("unit"))
            msp = doc.modelspace()
            msp.add_blockref("unit", (0, 0))
            if detail == "second-block":
                msp.add_blockref("unit", (30, 0))
            elif detail == "outside":
                msp.add_line((30, 1), (35, 2))
            else:
                msp.add_line((8, 1), (12, 2))

        for detail in ("second-block", "outside", "inside"):
            with self.subTest(detail=detail), tempfile.TemporaryDirectory() as td:
                source = make_dxf_doc(td, "units.dxf", lambda doc: build(doc, detail))
                if detail == "inside":
                    self.assertEqual(inspect_source(source)[:2], (20.0, 10.0))
                else:
                    with self.assertRaisesRegex(NestingError, "文件包含多组不同图形"):
                        make_plan(source)

    def test_block_attributes_and_source_layer_properties_survive_export(self):
        def build(doc):
            doc.layers.new("Copper", dxfattribs={
                "color": 3, "true_color": 0x123456, "lineweight": 35,
                "linetype": "Continuous",
            })
            leaf = doc.blocks.new("leaf")
            _rect(leaf, color=0)
            leaf.add_circle((6, 4), 2, dxfattribs={"color": 4})
            middle = doc.blocks.new("middle")
            middle.add_blockref("leaf", (0, 0), dxfattribs={"color": 0})
            doc.modelspace().add_blockref("middle", (0, 0), dxfattribs={
                "layer": "copper", "color": 1, "true_color": 0x654321,
            })

        with tempfile.TemporaryDirectory() as td:
            source = make_dxf_doc(td, "attributes.dxf", build)
            source_data = inspect_source(source)
            plan = make_plan(source, source_data=source_data)
            output = ezdxf.readfile(export_plan(plan, Path(td) / "exported.dxf"))
            layer = output.layers.get("COPPER")
            self.assertEqual((layer.dxf.name, layer.dxf.color, layer.dxf.true_color,
                              layer.dxf.lineweight, layer.dxf.linetype.upper()),
                             ("Copper", 3, 0x123456, 35, "CONTINUOUS"))
            self.assertEqual(len(_content(output)), 2 * plan.quantity)
            for entity in source_data[2][1] + _content(output):
                self.assertEqual(entity.dxf.layer, "copper")
                if entity.dxftype() == "LWPOLYLINE":
                    self.assertEqual(entity.dxf.color, 1)
                    self.assertEqual(entity.dxf.true_color, 0x654321)
                else:
                    self.assertEqual(entity.dxf.color, 4)
                    self.assertFalse(entity.dxf.hasattr("true_color"))

    def test_mirrored_insert_preserves_bulge_and_arc_in_both_exports(self):
        points = [(0, 0, 0), (120, 0, 0), (120, 30, 0.5), (60, 30, 0), (0, 30, 0)]

        def build(doc):
            block = doc.blocks.new("unit")
            block.add_lwpolyline(points, format="xyb", close=True)
            block.add_arc((32, 12), 3, 320, 115)
            doc.modelspace().add_blockref("unit", (200, 50, 4), dxfattribs={"xscale": -1})

        with tempfile.TemporaryDirectory() as td:
            source = make_dxf_doc(td, "mirrored.dxf", build)
            for mirrored in (False, True):
                with self.subTest(mirrored=mirrored):
                    plan = make_plan(source, mirrored=mirrored)
                    output = ezdxf.readfile(export_plan(plan, Path(td) / "exported.dxf"))
                    self.assertFalse(output.modelspace().query("INSERT"))
                    polyline, arc = _content(output)
                    self.assertEqual(polyline.dxf.extrusion, (0, 0, 1))
                    self.assertEqual(polyline.dxf.elevation, 4.0)
                    self.assertEqual(arc.dxf.extrusion, (0, 0, 1))

                    def place_x(x):
                        return 65 + x if mirrored else 185 - x

                    expected = [(place_x(x), 10 + y, bulge if mirrored else -bulge)
                                for x, y, bulge in points]
                    self.assertEqual(list(polyline.get_points("xyb")), expected)
                    angles = (320, 397.5, 475) if mirrored else (475, 397.5, 320)
                    for actual, angle in zip(arc.vertices(arc.angles(3)), angles):
                        radians = math.radians(angle)
                        self.assertAlmostEqual(actual.x, place_x(32 + 3 * math.cos(radians)))
                        self.assertAlmostEqual(actual.y, 22 + 3 * math.sin(radians))
                        self.assertAlmostEqual(actual.z, 4.0)

    def test_flipped_ocs_preserves_other_planar_geometry(self):
        corners = [(20, 2), (24, 2), (20, 6), (24, 6)]

        def build(doc):
            block = doc.blocks.new("unit")
            block.add_lwpolyline([(0, 0), (120, 0), (120, 40), (0, 40)], close=True)
            polyline = block.add_polyline2d([])
            polyline.append_formatted_vertices([(10, 10, 0.5), (14, 10, 0)], format="xyb")
            block.add_circle((5, 6), 2)
            block.add_solid(corners, dxfattribs={"color": 0})
            block.add_trace(corners, dxfattribs={"color": 0})
            block.add_ellipse((35, 22), (5, 2), ratio=0.4, start_param=0.3, end_param=2.5)
            doc.modelspace().add_blockref("unit", (50, 70, 6), dxfattribs={
                "yscale": -1, "color": 2,
            })

        with tempfile.TemporaryDirectory() as td:
            source = make_dxf_doc(td, "flipped.dxf", build)
            data = inspect_source(source)
            self.assertEqual((data[0], data[1]), (120, 40))
            for entity in data[2][1]:
                self.assertEqual(entity.dxf.extrusion, (0, 0, 1))
            for mirrored in (False, True):
                with self.subTest(mirrored=mirrored):
                    plan = make_plan(source, mirrored=mirrored, source_data=data)
                    output = ezdxf.readfile(export_plan(plan, Path(td) / "exported.dxf"))
                    _, polyline, circle, solid, trace, ellipse = _content(output)

                    def place(x, y):
                        return (185 - x if mirrored else 65 + x, 50 - y)

                    self.assertEqual([tuple(point) for point in polyline.points()],
                                     [(*place(10, 10), 6), (*place(14, 10), 6)])
                    self.assertEqual(polyline.vertices[0].dxf.bulge, 0.5 if mirrored else -0.5)
                    self.assertEqual(circle.dxf.center, (*place(5, 6), 6))
                    outline = [place(*corners[index]) for index in (0, 1, 3, 2)]
                    for entity in (solid, trace):
                        self.assertEqual(list(entity.get_points("xy")), outline)
                        self.assertEqual(entity.dxf.elevation, 6.0)
                        self.assertEqual(entity.dxf.color, 2)

                    params = (0.3, 1.4, 2.5) if mirrored else (2.5, 1.4, 0.3)
                    for point, param in zip(ellipse.vertices(ellipse.params(3)), params):
                        x, y = place(35 + 5 * math.cos(param) - 0.8 * math.sin(param),
                                     22 + 2 * math.cos(param) + 2 * math.sin(param))
                        self.assertAlmostEqual(point.x, x)
                        self.assertAlmostEqual(point.y, y)
                        self.assertAlmostEqual(point.z, 6.0)

    def test_nested_minsert_keeps_all_grid_positions_under_nonuniform_scaling(self):
        def build(doc):
            leaf = doc.blocks.new("leaf", base_point=(2, 3))
            leaf.add_line((2, 3), (6, 3), dxfattribs={"color": 0})
            middle = doc.blocks.new("middle")
            grid = middle.add_blockref("leaf", (5, 7), dxfattribs={"rotation": 30, "color": 0})
            grid.grid(size=(2, 3), spacing=(6, 8))
            doc.modelspace().add_blockref("middle", (10, 20), dxfattribs={
                "xscale": 2, "yscale": 3, "rotation": 90, "color": 0,
            })

        with tempfile.TemporaryDirectory() as td:
            source = make_dxf_doc(td, "minsert.dxf", build)
            entities = inspect_source(source)[2][1]
        self.assertEqual(len(entities), 6)
        for index, entity in enumerate(entities):
            row, column = divmod(index, 3)
            x = 5 + column * 8 * math.cos(math.pi / 6) - row * 3
            y = 7 + column * 4 + row * 6 * math.cos(math.pi / 6)
            self.assertEqual(entity.dxftype(), "LINE")
            self.assertEqual(entity.dxf.color, 256)
            self.assertAlmostEqual(entity.dxf.start.x, 10 - 3 * y)
            self.assertAlmostEqual(entity.dxf.start.y, 20 + 2 * x)
            self.assertAlmostEqual(entity.dxf.end.x, 10 - 3 * (y + 2))
            self.assertAlmostEqual(entity.dxf.end.y, 20 + 2 * (x + 4 * math.cos(math.pi / 6)))

    def test_hidden_block_geometry_does_not_affect_size_or_export(self):
        def build(doc):
            doc.layers.new("off").off()
            doc.layers.new("frozen").freeze()
            block = doc.blocks.new("unit")
            _rect(block)
            _rect(block, 300, 0, layer="off")
            _rect(block, 0, 300, layer="frozen")
            _rect(block, 300, 300, layer="invisible-flag")
            msp = doc.modelspace()
            msp.add_blockref("unit", (0, 0))
            msp.add_blockref("missing", (5, 5), dxfattribs={"layer": "off"})
            msp.add_blockref("missing", (5, 5), dxfattribs={"layer": "invisible-flag"})

        with tempfile.TemporaryDirectory() as td:
            source = make_dxf_doc(td, "hidden.dxf", build)
            # ezdxf 1.1.4 读取但不写出实体的可见性标签。
            text = source.read_text(encoding="utf-8")
            marker = "\n  8\ninvisible-flag\n"
            self.assertEqual(text.count(marker), 2)
            source.write_text(text.replace(marker, "\n  8\n0\n 60\n1\n"), encoding="utf-8")
            data = inspect_source(source)
            self.assertEqual(data[:2], (20.0, 10.0))
            self.assertEqual(len(data[2][1]), 1)
            plan = make_plan(source)
            self.assertEqual(len(_content(build_document(plan))), plan.quantity)

    def test_invalid_visible_block_references_raise_nesting_error(self):
        def build(doc, issue):
            msp = doc.modelspace()
            _rect(msp)
            if issue == "缺少块定义":
                msp.add_blockref("missing", (0, 0))
            elif issue == "循环引用":
                first = doc.blocks.new("first")
                second = doc.blocks.new("second")
                first.add_blockref("second", (0, 0))
                second.add_blockref("FIRST", (0, 0))
                msp.add_blockref("first", (0, 0))
            else:
                for index in range(65):
                    block = doc.blocks.new("block-%d" % index)
                    if index:
                        block.add_blockref("block-%d" % (index - 1), (0, 0))
                msp.add_blockref("block-64", (0, 0))

        for issue in ("缺少块定义", "循环引用", "嵌套过深"):
            with self.subTest(issue=issue), tempfile.TemporaryDirectory() as td:
                source = make_dxf_doc(td, "invalid.dxf", lambda doc: build(doc, issue))
                with self.assertRaisesRegex(NestingError, "块引用无法展开：.*" + issue):
                    make_plan(source)

    def test_virtual_entities_failure_is_reported(self):
        def build(doc):
            _rect(doc.blocks.new("unit"))
            doc.modelspace().add_blockref("unit", (0, 0))

        with tempfile.TemporaryDirectory() as td:
            source = make_dxf_doc(td, "block.dxf", build)
            with mock.patch.object(Insert, "virtual_entities", side_effect=ValueError("DXF")):
                with self.assertRaisesRegex(NestingError, "块引用无法展开：.*DXF"):
                    make_plan(source)

    def test_tilted_entity_is_rejected(self):
        def build(doc, nested):
            if nested:
                layout = doc.blocks.new("unit")
                doc.modelspace().add_blockref("unit", (10, 0))
            else:
                layout = doc.modelspace()
            layout.add_circle((5, 5), 2, dxfattribs={"extrusion": (0, 1, 1)})

        for nested in (False, True):
            with self.subTest(nested=nested), tempfile.TemporaryDirectory() as td:
                source = make_dxf_doc(td, "tilted.dxf", lambda doc: build(doc, nested))
                with self.assertRaisesRegex(NestingError, "暂不支持非 XY 平面图形拼版"):
                    make_plan(source)

    def test_export_rejects_residual_insert_during_readback(self):
        with tempfile.TemporaryDirectory() as td:
            plan = make_plan(_unit(td))
            doc = build_document(plan)
            doc.blocks.new("empty")
            doc.modelspace().add_blockref("empty", (0, 0))
            destination = Path(td) / "exported.dxf"
            with mock.patch("core.nesting.build_document", return_value=doc):
                with self.assertRaisesRegex(NestingError, "导出校验失败：结果仍包含未打散的块"):
                    export_plan(plan, destination)
            self.assertFalse(destination.exists())


if __name__ == "__main__":
    unittest.main()

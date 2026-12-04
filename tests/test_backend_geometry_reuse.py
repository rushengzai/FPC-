"""几何热点的结果、遍历次数和规模回归。"""
from __future__ import annotations

import random
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import ezdxf

from core import checks, nesting
from core.checks import board_array, connector


def dense_pin_board():
    doc = ezdxf.new()
    corners = {(0, 0), (245, 0), (0, 305), (245, 305)}
    rng = random.Random(71)
    for point in sorted(corners) + [(rng.uniform(15, 230), rng.uniform(15, 290)) for _ in range(150)]:
        doc.modelspace().add_circle(point, radius=1)
    return doc, corners


class TestGeometryReuse(unittest.TestCase):
    def test_dense_pins_match_corners_in_half_a_second(self):
        doc, corners = dense_pin_board()
        start = time.perf_counter()
        self.assertEqual(board_array._find_pin_rectangles(checks.pins_from_doc(doc)),
                         [(245.0, 0), (305.0, 0)])
        self.assertEqual(board_array._board_edge_pin_points(doc), corners)
        self.assertLess(time.perf_counter() - start, 0.5)

    def test_invisible_connector_and_two_modelspace_traversals(self):
        doc = ezdxf.new()
        for layer in ("gko1-", "gko2-"):
            doc.layers.new(layer)
        msp = doc.modelspace()
        for i in range(5):
            layer = "gko1-" if i % 2 == 0 else "gko2-"
            msp.add_line((i * 5.35, 0), (i * 5.35 + 5, 0), dxfattribs={"layer": layer})
        msp.add_line((26.55, 0), (32, 0), dxfattribs={"layer": "gko1-", "invisible": 1})
        by_layer, _closed = connector._endpoints_by_layer_meta(doc)
        self.assertEqual(len(by_layer["gko1-"]), 3)
        with mock.patch.object(doc, "modelspace", wraps=doc.modelspace) as calls:
            issues, evidence = checks.check_connector_doc(doc, gko_path=Path("M-gko-.dxf"))
        self.assertEqual(issues, [])
        self.assertIn("4 个断口", evidence)
        self.assertLessEqual(calls.call_count, 2)

    def test_scene_and_export_each_parse_source_once(self):
        with tempfile.TemporaryDirectory() as td:
            source = Path(td) / "part.dxf"
            doc = ezdxf.new()
            doc.modelspace().add_circle((0, 0), 10)
            doc.saveas(source)
            with mock.patch.object(checks, "load_dxf", wraps=checks.load_dxf) as load:
                plan, _, _ = nesting.plan_and_build_scene(source, 2, 2, 10, False, None, 1)
                nesting.export_plan(plan, Path(td) / "panel.dxf")
            self.assertEqual(load.call_args_list, [mock.call(source), mock.call(source)])

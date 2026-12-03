"""连接位不限尺寸、跨层断口与曲线端点回归测试。"""
from __future__ import annotations

import math
import tempfile
import unittest
from pathlib import Path

import ezdxf

from core import checks
from core.models import CHECK_NAMES
from core.service import check_items


def _save_doc(td, name, build):
    doc = ezdxf.new()
    build(doc)
    path = Path(td) / name
    doc.saveas(path)
    return path


def _line_chain(doc, layer, gaps, y=0.0, start=0.0, length=5.0):
    """用开放直线链构造一组指定断口尺寸。"""
    if layer not in doc.layers:
        doc.layers.new(layer)
    msp = doc.modelspace()
    x = start
    for gap in gaps:
        msp.add_line((x, y), (x + length, y), dxfattribs={"layer": layer})
        x += length + gap
    msp.add_line((x, y), (x + length, y), dxfattribs={"layer": layer})


class TestFlexibleConnector(unittest.TestCase):
    def test_closed_gko_has_no_connection(self):
        def build(doc):
            doc.layers.new("gko1-")
            doc.modelspace().add_lwpolyline(
                [(0, 0), (10, 0), (10, 5), (0, 5)],
                close=True,
                dxfattribs={"layer": "gko1-"},
            )

        with tempfile.TemporaryDirectory() as td:
            issues = checks.check_connector(_save_doc(td, "closed-gko1-.dxf", build))

        self.assertEqual([issue.rule for issue in issues], ["connector"])
        self.assertIn("没有找到连接位", issues[0].message)

    def test_small_gap_is_manual_review_and_marks_minimum(self):
        def build(doc):
            _line_chain(doc, "gko1-", [0.15, 0.35, 0.35, 0.35])

        with tempfile.TemporaryDirectory() as td:
            issues = checks.check_connector(_save_doc(td, "small-gko1-.dxf", build))

        self.assertEqual([issue.rule for issue in issues], ["error"])
        self.assertIn("最小 0.150mm", issues[0].message)
        self.assertIn("人工复核", issues[0].message)
        self.assertTrue(issues[0].points)
        self.assertAlmostEqual(issues[0].points[0][0], 5.075, places=4)
        self.assertAlmostEqual(issues[0].points[0][1], 0.0, places=4)

    def test_large_gap_is_manual_review(self):
        def build(doc):
            _line_chain(doc, "gko1-", [0.60, 0.60, 0.60, 0.60])

        with tempfile.TemporaryDirectory() as td:
            issues = checks.check_connector(_save_doc(td, "large-gko1-.dxf", build))

        self.assertEqual([issue.rule for issue in issues], ["error"])
        self.assertIn("最小 0.600mm", issues[0].message)
        self.assertIn("最大 0.600mm", issues[0].message)
        self.assertTrue(issues[0].points)

    def test_standard_same_layer_chain_passes(self):
        def build(doc):
            _line_chain(doc, "gko1-", [0.35, 0.35, 0.35, 0.35])

        with tempfile.TemporaryDirectory() as td:
            issues = checks.check_connector(_save_doc(td, "standard-gko1-.dxf", build))

        self.assertEqual(issues, [])

    def test_standard_cross_layer_chain_passes(self):
        def build(doc):
            x = 0.0
            for index in range(5):
                layer = "gko2-" if index % 2 == 0 else "gko3-"
                if layer not in doc.layers:
                    doc.layers.new(layer)
                doc.modelspace().add_line(
                    (x, 0.0), (x + 5.0, 0.0), dxfattribs={"layer": layer}
                )
                x += 5.35

        with tempfile.TemporaryDirectory() as td:
            issues = checks.check_connector(_save_doc(td, "cross-gko-.dxf", build))

        self.assertEqual(issues, [])

    def test_arc_gap_is_scanned_with_real_tangent(self):
        radius = 10.0
        delta = math.degrees(2.0 * math.asin(0.2 / (2.0 * radius)))

        def build(doc):
            doc.layers.new("gko1-")
            msp = doc.modelspace()
            msp.add_arc((0, 0), radius, 0.0, 90.0, dxfattribs={"layer": "gko1-"})
            msp.add_arc(
                (0, 0), radius, 90.0 + delta, 180.0,
                dxfattribs={"layer": "gko1-"},
            )

        with tempfile.TemporaryDirectory() as td:
            issues = checks.check_connector(_save_doc(td, "arc-gko1-.dxf", build))

        self.assertEqual([issue.rule for issue in issues], ["error"])
        self.assertIn("最小 0.200mm", issues[0].message)

    def test_bulge_gap_is_scanned_with_curve_tangent(self):
        def build(doc):
            doc.layers.new("gko1-")
            msp = doc.modelspace()
            msp.add_lwpolyline(
                [(0.0, 0.0, 0.1), (5.0, 0.0, 0.0)],
                dxfattribs={"layer": "gko1-"},
            )
            msp.add_lwpolyline(
                [(5.2, 0.0, 0.1), (10.2, 0.0, 0.0)],
                dxfattribs={"layer": "gko1-"},
            )

        with tempfile.TemporaryDirectory() as td:
            issues = checks.check_connector(_save_doc(td, "bulge-gko1-.dxf", build))

        self.assertEqual([issue.rule for issue in issues], ["error"])
        self.assertIn("最小 0.200mm", issues[0].message)

    def test_parallel_lines_are_not_connection(self):
        def build(doc):
            doc.layers.new("gko1-")
            msp = doc.modelspace()
            msp.add_line((0, 0), (5, 0), dxfattribs={"layer": "gko1-"})
            msp.add_line((0, 0.2), (5, 0.2), dxfattribs={"layer": "gko1-"})

        with tempfile.TemporaryDirectory() as td:
            issues = checks.check_connector(_save_doc(td, "parallel-gko1-.dxf", build))

        self.assertEqual([issue.rule for issue in issues], ["connector"])
        self.assertIn("没有找到连接位", issues[0].message)

    def test_single_pcs_mode_still_skips_connector(self):
        def build(doc):
            _line_chain(doc, "gko1-", [0.15, 0.35, 0.35, 0.35])

        with tempfile.TemporaryDirectory() as td:
            path = _save_doc(td, "single-pcs-gko1-.dxf", build)
            results = check_items([("M", "A0", path, "jg", [])], connector_mode=False)

        detail = {check.name: check for check in results[0].checks}[CHECK_NAMES["connector"]]
        self.assertEqual(detail.verdict, "skip")


if __name__ == "__main__":
    unittest.main()

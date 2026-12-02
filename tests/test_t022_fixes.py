"""T022 回归：严谨识别定位孔，禁止包围盒替代订单板宽。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import ezdxf

from core import service
from core.models import CHECK_NAMES
from core.service import check_items
from helpers import make_dxf_doc

CORNERS = [(2.5, 2.5), (247.5, 2.5), (2.5, 253.5), (247.5, 253.5)]


def _build(td, pins, width=250.0, height=260.0, name="M-gko-.dxf"):
    def build(doc):
        msp = doc.modelspace()
        msp.add_lwpolyline([(0, 0), (width, 0), (width, height), (0, height)], close=True)
        for x, y in pins:
            msp.add_circle((x, y), 1.0)
    return make_dxf_doc(td, name, build)


def _bare(td, width):
    def build(doc):
        msp = doc.modelspace()
        msp.add_line((0, 0), (width, 0))
        msp.add_line((0, 10), (width, 10))
    return make_dxf_doc(td, "M-gko-.dxf", build)


def _board(path, board_width=250.0):
    service._result_cache.clear()
    result = check_items([("M", "A0", path, "jg", [])], False, None, None,
                         board_width=board_width)[0]
    return result, {c.name: c for c in result.checks}[CHECK_NAMES["board"]]


class TestNoFallbackToBbox(unittest.TestCase):
    def test_no_pins_with_various_bbox_widths_never_pass(self):
        for width in (240.0, 245.0, 260.0, 504.2):
            with self.subTest(width=width), tempfile.TemporaryDirectory() as td:
                _result, detail = _board(_bare(td, width))
                self.assertEqual(detail.verdict, "fail")
                self.assertIn("板宽无法从本图确认", detail.evidence)

    def test_blank_frame_without_pins_never_pass(self):
        with tempfile.TemporaryDirectory() as td:
            _result, detail = _board(_build(td, []))
        self.assertEqual(detail.verdict, "fail")
        self.assertIn("板宽无法从本图确认", detail.evidence)

    def test_single_row_and_missing_corner_fail(self):
        cases = [
            [(2.5, 2.5), (15.5, 2.5), (247.5, 2.5)],
            [(2.5, 2.5), (247.5, 2.5), (2.5, 253.5)],
        ]
        for pins in cases:
            with self.subTest(pins=len(pins)), tempfile.TemporaryDirectory() as td:
                _result, detail = _board(_build(td, pins))
                self.assertEqual(detail.verdict, "fail")
                self.assertIn("板宽无法从本图确认", detail.evidence)

    def test_extra_same_radius_holes_do_not_change_distance(self):
        pins = CORNERS + [(120.0, 2.5), (120.0, 40.0)]
        with tempfile.TemporaryDirectory() as td:
            _result, detail = _board(_build(td, pins))
        self.assertEqual(detail.verdict, "pass")
        self.assertIn("四角孔距 245.00mm", detail.evidence)

    def test_insert_block_pins_are_expanded(self):
        def build(doc):
            block = doc.blocks.new(name="PINS")
            block.add_circle((2.5, 2.5), 1.0)
            block.add_circle((247.5, 2.5), 1.0)
            block.add_circle((2.5, 253.5), 1.0)
            block.add_circle((247.5, 253.5), 1.0)
            block.add_circle((15.5, 2.5), 1.0)
            msp = doc.modelspace()
            msp.add_lwpolyline([(0, 0), (250, 0), (250, 260), (0, 260)], close=True)
            msp.add_blockref("PINS", (0, 0))
        with tempfile.TemporaryDirectory() as td:
            path = make_dxf_doc(td, "M-gko-.dxf", build)
            _result, detail = _board(path)
        self.assertEqual(detail.verdict, "pass")
        self.assertIn("四角孔距 245.00mm", detail.evidence)


class TestWidthInvariance(unittest.TestCase):
    def test_translation_and_mirror_keep_width(self):
        transforms = (lambda p: (p[0] + 10.0, p[1] + 5.0),
                      lambda p: (-p[0], p[1]))
        for transform in transforms:
            pins = [transform(p) for p in CORNERS + [(15.5, 2.5)]]
            with tempfile.TemporaryDirectory() as td:
                _result, detail = _board(_build(td, pins))
            self.assertEqual(detail.verdict, "pass")
            self.assertIn("四角孔距 245.00mm", detail.evidence)


if __name__ == "__main__":
    unittest.main()

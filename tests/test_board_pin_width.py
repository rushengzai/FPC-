"""验证定位孔还原板宽、订单板宽匹配及缺少定位孔时的判定。"""

from __future__ import annotations

import math
import tempfile
import unittest
from pathlib import Path

import ezdxf

from core import service
from core.models import CHECK_NAMES
from core.service import check_items
from helpers import make_dxf_doc


SHORT_BOARD_CORNERS = [(2.5, 2.5), (247.5, 2.5), (2.5, 157.5), (247.5, 157.5)]


def _build_unframed_board(td, pins):
    def build(doc):
        msp = doc.modelspace()
        msp.add_lwpolyline([(0, 0), (250, 0), (250, 160), (0, 160)], close=True)
        for x, y in pins:
            msp.add_circle((x, y), 1.0)
    return make_dxf_doc(td, "M-gko-.dxf", build)


def _check_without_order_width(path):
    service._result_cache.clear()
    result = check_items([("M", "A0", path, "jg", [])], False, None, None,
                         board_width=250.0)[0]
    return result, {c.name: c for c in result.checks}[CHECK_NAMES["board"]]


class TestPinWidth(unittest.TestCase):
    def test_pin_width_restores_250(self):
        with tempfile.TemporaryDirectory() as td:
            _result, detail = _check_without_order_width(_build_unframed_board(td, SHORT_BOARD_CORNERS))
        self.assertEqual(detail.verdict, "pass")
        self.assertIn("按定位孔中心距还原板宽 250.00mm", detail.evidence)

    def test_shifted_right_pins_report_251(self):
        pins = [(2.5, 2.5), (248.5, 2.5), (2.5, 157.5), (248.5, 157.5)]
        with tempfile.TemporaryDirectory() as td:
            _result, detail = _check_without_order_width(_build_unframed_board(td, pins))
        self.assertEqual(detail.verdict, "fail")
        self.assertIn("板宽不符", detail.evidence)
        self.assertIn("251.00mm", detail.evidence)

    def test_one_row_shifted_is_inconsistent(self):
        pins = [(2.5, 2.5), (248.5, 2.5), (2.5, 157.5), (247.5, 157.5)]
        with tempfile.TemporaryDirectory() as td:
            _result, detail = _check_without_order_width(_build_unframed_board(td, pins))
        self.assertEqual(detail.verdict, "fail")
        self.assertIn("板宽无法从本图确认", detail.evidence)


PINS = [(2.5, 2.5), (247.5, 2.5), (2.5, 253.5), (247.5, 253.5), (15.5, 2.5)]


def _rotate(points, deg):
    th = math.radians(deg)
    c, s = math.cos(th), math.sin(th)
    return [(x * c - y * s, x * s + y * c) for x, y in points]


def _build_order_board(td, pins, width=250.0, height=260.0):
    def build(doc):
        msp = doc.modelspace()
        msp.add_lwpolyline([(0, 0), (width, 0), (width, height), (0, height)], close=True)
        for x, y in pins:
            msp.add_circle((x, y), 1.0)
    return make_dxf_doc(td, "M-gko-.dxf", build)


def _check_order_width(path, board_width=250.0):
    service._result_cache.clear()
    result = check_items([("M", "A0", path, "jg", [])], False, None, None,
                         board_width=board_width)[0]
    return result, {c.name: c for c in result.checks}[CHECK_NAMES["board"]]


class TestOrderBoardWidth(unittest.TestCase):
    def test_rotated_pin_group_measures_250(self):
        for deg in (5.0, 90.0):
            with self.subTest(deg=deg), tempfile.TemporaryDirectory() as td:
                _result, detail = _check_order_width(_build_order_board(td, _rotate(PINS, deg)))
                self.assertEqual(detail.verdict, "pass")
                self.assertIn("250.00mm", detail.evidence)

    def test_single_row_pins_rejected(self):
        pins = [(2.5, 2.5), (15.5, 2.5), (150.0, 2.5), (247.5, 2.5)]
        with tempfile.TemporaryDirectory() as td:
            _result, detail = _check_order_width(_build_order_board(td, pins))
        self.assertEqual(detail.verdict, "fail")
        self.assertIn("板宽无法从本图确认", detail.evidence)

    def test_spec_250_and_260_with_cache_switch(self):
        with tempfile.TemporaryDirectory() as td:
            path = _build_order_board(td, PINS)
            _r, d250 = _check_order_width(path, 250.0)
            _r2, d260 = _check_order_width(path, 260.0)
            _r3, d250b = _check_order_width(path, 250.0)
        self.assertEqual(d250.verdict, "pass")
        self.assertIn("要求 250.00mm", d250.evidence)
        self.assertEqual(d260.verdict, "fail")
        self.assertIn("要求 260.00mm", d260.evidence)
        self.assertIn("实测 250.00mm", d260.evidence)
        self.assertIn("偏差 -10.00mm", d260.evidence)
        self.assertEqual(d250b.verdict, "pass")

    def test_260_board_measured_260(self):
        pins = [(2.5, 2.5), (257.5, 2.5), (2.5, 253.5), (257.5, 253.5), (15.5, 2.5)]
        with tempfile.TemporaryDirectory() as td:
            path = _build_order_board(td, pins, width=260.0)
            _r, d260 = _check_order_width(path, 260.0)
            _r2, d250 = _check_order_width(path, 250.0)
        self.assertEqual(d260.verdict, "pass")
        self.assertIn("260.00mm", d260.evidence)
        self.assertEqual(d250.verdict, "fail")

    def test_no_pins_wide_bbox_cannot_prove(self):
        def build(doc):
            msp = doc.modelspace()
            msp.add_line((0, 0), (504.2, 0))
            msp.add_line((0, 10), (504.2, 10))
        with tempfile.TemporaryDirectory() as td:
            path = make_dxf_doc(td, "M-gko-.dxf", build)
            _result, detail = _check_order_width(path)
        self.assertEqual(detail.verdict, "fail")
        self.assertIn("板宽无法从本图确认", detail.evidence)


CORNERS = [(2.5, 2.5), (247.5, 2.5), (2.5, 253.5), (247.5, 253.5)]


def _build_pin_board(td, pins, width=250.0, height=260.0, name="M-gko-.dxf"):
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


def _check_pin_width(path, board_width=250.0):
    service._result_cache.clear()
    result = check_items([("M", "A0", path, "jg", [])], False, None, None,
                         board_width=board_width)[0]
    return result, {c.name: c for c in result.checks}[CHECK_NAMES["board"]]


class TestNoFallbackToBbox(unittest.TestCase):
    def test_no_pins_with_various_bbox_widths_never_pass(self):
        for width in (240.0, 245.0, 260.0, 504.2):
            with self.subTest(width=width), tempfile.TemporaryDirectory() as td:
                _result, detail = _check_pin_width(_bare(td, width))
                self.assertEqual(detail.verdict, "fail")
                self.assertIn("板宽无法从本图确认", detail.evidence)

    def test_blank_frame_without_pins_never_pass(self):
        with tempfile.TemporaryDirectory() as td:
            _result, detail = _check_pin_width(_build_pin_board(td, []))
        self.assertEqual(detail.verdict, "fail")
        self.assertIn("板宽无法从本图确认", detail.evidence)

    def test_single_row_and_missing_corner_fail(self):
        cases = [
            [(2.5, 2.5), (15.5, 2.5), (247.5, 2.5)],
            [(2.5, 2.5), (247.5, 2.5), (2.5, 253.5)],
        ]
        for pins in cases:
            with self.subTest(pins=len(pins)), tempfile.TemporaryDirectory() as td:
                _result, detail = _check_pin_width(_build_pin_board(td, pins))
                self.assertEqual(detail.verdict, "fail")
                self.assertIn("板宽无法从本图确认", detail.evidence)

    def test_extra_same_radius_holes_do_not_change_distance(self):
        pins = CORNERS + [(120.0, 2.5), (120.0, 40.0)]
        with tempfile.TemporaryDirectory() as td:
            _result, detail = _check_pin_width(_build_pin_board(td, pins))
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
            _result, detail = _check_pin_width(path)
        self.assertEqual(detail.verdict, "pass")
        self.assertIn("四角孔距 245.00mm", detail.evidence)


class TestWidthInvariance(unittest.TestCase):
    def test_translation_and_mirror_keep_width(self):
        transforms = (lambda p: (p[0] + 10.0, p[1] + 5.0),
                      lambda p: (-p[0], p[1]))
        for transform in transforms:
            pins = [transform(p) for p in CORNERS + [(15.5, 2.5)]]
            with tempfile.TemporaryDirectory() as td:
                _result, detail = _check_pin_width(_build_pin_board(td, pins))
            self.assertEqual(detail.verdict, "pass")
            self.assertIn("四角孔距 245.00mm", detail.evidence)


if __name__ == "__main__":
    unittest.main()

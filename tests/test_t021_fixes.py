"""T021 回归：订单板宽选择与按规格验收。"""

from __future__ import annotations

import math
import tempfile
import unittest
from pathlib import Path

from core import service
from core.models import CHECK_NAMES
from core.service import check_items
from helpers import make_dxf_doc

PINS = [(2.5, 2.5), (247.5, 2.5), (2.5, 253.5), (247.5, 253.5), (15.5, 2.5)]


def _rotate(points, deg):
    th = math.radians(deg)
    c, s = math.cos(th), math.sin(th)
    return [(x * c - y * s, x * s + y * c) for x, y in points]


def _build(td, pins, width=250.0, height=260.0):
    def build(doc):
        msp = doc.modelspace()
        msp.add_lwpolyline([(0, 0), (width, 0), (width, height), (0, height)], close=True)
        for x, y in pins:
            msp.add_circle((x, y), 1.0)
    return make_dxf_doc(td, "M-gko-.dxf", build)


def _board(path, board_width=250.0):
    service._result_cache.clear()
    result = check_items([("M", "A0", path, "jg", [])], False, None, None,
                         board_width=board_width)[0]
    return result, {c.name: c for c in result.checks}[CHECK_NAMES["board"]]


class TestOrderBoardWidth(unittest.TestCase):
    def test_rotated_pin_group_measures_250(self):
        for deg in (5.0, 90.0):
            with self.subTest(deg=deg), tempfile.TemporaryDirectory() as td:
                _result, detail = _board(_build(td, _rotate(PINS, deg)))
                self.assertEqual(detail.verdict, "pass")
                self.assertIn("250.00mm", detail.evidence)

    def test_single_row_pins_rejected(self):
        pins = [(2.5, 2.5), (15.5, 2.5), (150.0, 2.5), (247.5, 2.5)]
        with tempfile.TemporaryDirectory() as td:
            _result, detail = _board(_build(td, pins))
        self.assertEqual(detail.verdict, "fail")
        self.assertIn("板宽无法从本图确认", detail.evidence)

    def test_spec_250_and_260_with_cache_switch(self):
        with tempfile.TemporaryDirectory() as td:
            path = _build(td, PINS)
            _r, d250 = _board(path, 250.0)
            _r2, d260 = _board(path, 260.0)
            _r3, d250b = _board(path, 250.0)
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
            path = _build(td, pins, width=260.0)
            _r, d260 = _board(path, 260.0)
            _r2, d250 = _board(path, 250.0)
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
            _result, detail = _board(path)
        self.assertEqual(detail.verdict, "fail")
        self.assertIn("板宽无法从本图确认", detail.evidence)


if __name__ == "__main__":
    unittest.main()

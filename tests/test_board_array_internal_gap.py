"""验证整板 DXF 阵列内部缺图、边缘单元和非阵列图形。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core import service
from core.models import CHECK_NAMES
from core.service import check_items
from helpers import make_dxf_doc


def _build(td, missing=None, circle_only=False):
    def build(doc):
        msp = doc.modelspace()
        msp.add_lwpolyline([(0, 0), (250, 0), (250, 180), (0, 180)], close=True)
        for x, y in [(2.5, 2.5), (247.5, 2.5), (2.5, 177.5), (247.5, 177.5)]:
            msp.add_circle((x, y), 1.0)
        for c in range(5):
            for r in range(3):
                if missing == (c, r) and not circle_only:
                    continue
                x0 = 30 + c * 40
                y0 = 30 + r * 45
                msp.add_lwpolyline([(x0, y0), (x0 + 14, y0),
                                    (x0 + 14, y0 + 12), (x0, y0 + 12)], close=True)
                if not (missing == (c, r) and circle_only):
                    msp.add_circle((x0 + 4, y0 + 3), 1.3)
    return make_dxf_doc(td, "M-gko-.dxf", build)


def _build_no_array(td):
    def build(doc):
        msp = doc.modelspace()
        msp.add_lwpolyline([(0, 0), (250, 0), (250, 180), (0, 180)], close=True)
        for x, y in [(2.5, 2.5), (247.5, 2.5), (2.5, 177.5), (247.5, 177.5)]:
            msp.add_circle((x, y), 1.0)
    return make_dxf_doc(td, "M-gko-.dxf", build)


def _build_polyline_gap(td, missing=None):
    def build(doc):
        msp = doc.modelspace()
        msp.add_lwpolyline([(0, 0), (250, 0), (250, 180), (0, 180)], close=True)
        for x, y in [(2.5, 2.5), (247.5, 2.5), (2.5, 177.5), (247.5, 177.5)]:
            msp.add_circle((x, y), 1.0)
        for c in range(5):
            for r in range(3):
                x0 = 30 + c * 40
                y0 = 30 + r * 45
                msp.add_circle((x0 + 4, y0 + 3), 1.3)
                if missing == (c, r):
                    continue
                msp.add_lwpolyline([(x0, y0), (x0 + 14, y0),
                                    (x0 + 14, y0 + 12), (x0, y0 + 12)], close=True)
    return make_dxf_doc(td, "M-gko-.dxf", build)


def _board_detail(path):
    service._result_cache.clear()
    result = check_items([("M", "A0", path, "jg", [])], False, None, None)[0]
    return result, {c.name: c for c in result.checks}[CHECK_NAMES["board"]]


class TestArrayGap(unittest.TestCase):
    def test_complete_array_passes(self):
        with tempfile.TemporaryDirectory() as td:
            _result, detail = _board_detail(_build(td))
        self.assertEqual(detail.verdict, "pass")

    def test_missing_whole_unit_fails(self):
        with tempfile.TemporaryDirectory() as td:
            _result, detail = _board_detail(_build(td, missing=(2, 1)))
        self.assertEqual(detail.verdict, "fail")
        self.assertIn("缺一组", detail.evidence)
        self.assertIn("第 3 列第 2 行", detail.evidence)

    def test_missing_circle_only_reports_partial(self):
        with tempfile.TemporaryDirectory() as td:
            _result, detail = _board_detail(_build(td, missing=(2, 1), circle_only=True))
        self.assertEqual(detail.verdict, "fail")
        self.assertIn("缺少重复特征", detail.evidence)

    def test_no_array_does_not_fail(self):
        with tempfile.TemporaryDirectory() as td:
            result, detail = _board_detail(_build_no_array(td))
        self.assertEqual(result.status, "ok")
        self.assertEqual(detail.verdict, "pass")

    def test_missing_polyline_with_anchor_still_fails(self):
        with tempfile.TemporaryDirectory() as td:
            _result, detail = _board_detail(_build_polyline_gap(td, missing=(2, 1)))
        self.assertEqual(detail.verdict, "fail")
        self.assertIn("缺一组图形", detail.evidence)
        self.assertIn("第 3 列第 2 行", detail.evidence)


if __name__ == "__main__":
    unittest.main()

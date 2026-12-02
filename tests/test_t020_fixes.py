"""T020 回归：按定位孔中心距还原无板框 DXF 的板宽。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core import service
from core.models import CHECK_NAMES
from core.service import check_items
from helpers import make_dxf_doc

CORNERS = [(2.5, 2.5), (247.5, 2.5), (2.5, 157.5), (247.5, 157.5)]


def _build(td, pins):
    def build(doc):
        msp = doc.modelspace()
        msp.add_lwpolyline([(0, 0), (250, 0), (250, 160), (0, 160)], close=True)
        for x, y in pins:
            msp.add_circle((x, y), 1.0)
    return make_dxf_doc(td, "M-gko-.dxf", build)


def _board(path):
    service._result_cache.clear()
    result = check_items([("M", "A0", path, "jg", [])], False, None, None,
                         board_width=250.0)[0]
    return result, {c.name: c for c in result.checks}[CHECK_NAMES["board"]]


class TestPinWidth(unittest.TestCase):
    def test_pin_width_restores_250(self):
        with tempfile.TemporaryDirectory() as td:
            _result, detail = _board(_build(td, CORNERS))
        self.assertEqual(detail.verdict, "pass")
        self.assertIn("按定位孔中心距还原板宽 250.00mm", detail.evidence)

    def test_shifted_right_pins_report_251(self):
        pins = [(2.5, 2.5), (248.5, 2.5), (2.5, 157.5), (248.5, 157.5)]
        with tempfile.TemporaryDirectory() as td:
            _result, detail = _board(_build(td, pins))
        self.assertEqual(detail.verdict, "fail")
        self.assertIn("板宽不符", detail.evidence)
        self.assertIn("251.00mm", detail.evidence)

    def test_one_row_shifted_is_inconsistent(self):
        pins = [(2.5, 2.5), (248.5, 2.5), (2.5, 157.5), (247.5, 157.5)]
        with tempfile.TemporaryDirectory() as td:
            _result, detail = _board(_build(td, pins))
        self.assertEqual(detail.verdict, "fail")
        self.assertIn("板宽无法从本图确认", detail.evidence)


if __name__ == "__main__":
    unittest.main()

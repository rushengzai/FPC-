"""阵列缺图只使用板内图形，排除板边工艺定位孔。"""

from __future__ import annotations

import tempfile
import unittest

from core import checks
from core.checks import board_array
from helpers import make_dxf_doc


class TestArrayInternalScope(unittest.TestCase):
    def test_edge_pins_are_excluded_from_array_anchors(self):
        def build(doc):
            msp = doc.modelspace()
            msp.add_lwpolyline([(0, 0), (250, 0), (250, 180), (0, 180)], close=True)
            for point in [(2.5, 2.5), (247.5, 2.5),
                          (2.5, 177.5), (247.5, 177.5)]:
                msp.add_circle(point, 1.0)
            # 工艺边辅助孔与阵列锚点半径不同，且可能向板内偏移数毫米。
            for y in (40.0, 80.0, 120.0):
                msp.add_circle((7.5, y), 0.75)
            for x in (40.0, 80.0, 120.0, 160.0):
                for y in (40.0, 80.0, 120.0):
                    if (x, y) != (80.0, 80.0):
                        msp.add_circle((x, y), 1.0)

        with tempfile.TemporaryDirectory() as td:
            path = make_dxf_doc(td, "internal.dxf", build)
            doc, error = checks.load_dxf(path)
            self.assertIsNone(error)
            issue = board_array._array_gap_from_doc(doc)

        self.assertIsNotNone(issue)
        self.assertIn("第 2 列第 2 行", issue.message)


if __name__ == "__main__":
    unittest.main()

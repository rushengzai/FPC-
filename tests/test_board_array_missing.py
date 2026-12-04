"""整板阵列缺图的全图元与边缘缺位回归。"""

from __future__ import annotations

import tempfile
import unittest

from core import checks
from core.checks import board_array
from helpers import make_dxf_doc


def _board(msp):
    msp.add_lwpolyline([(0, 0), (250, 0), (250, 180), (0, 180)], close=True)
    for point in ((2.5, 2.5), (247.5, 2.5),
                  (2.5, 177.5), (247.5, 177.5)):
        msp.add_circle(point, 1.0)


def _check(build):
    with tempfile.TemporaryDirectory() as td:
        path = make_dxf_doc(td, "array.dxf", build)
        doc, error = checks.load_dxf(path)
        if error is not None:
            raise error
        return board_array._array_gap_from_doc(doc)


class TestBoardArrayMissing(unittest.TestCase):
    def test_open_gko_array_reports_missing_corner(self):
        def build(doc):
            msp = doc.modelspace()
            _board(msp)
            for column in range(5):
                for row in range(4):
                    if (column, row) == (4, 3):
                        continue
                    x, y = 25 + column * 35, 25 + row * 30
                    msp.add_lwpolyline([(x, y), (x + 12, y),
                                        (x + 12, y + 10), (x, y + 10)])
                    msp.add_line((x, y), (x + 12, y))

        issue = _check(build)
        self.assertIsNotNone(issue)
        self.assertEqual(issue.rule, "board")
        self.assertIn("第 5 列第 4 行", issue.message)
        self.assertEqual(len(issue.points), 1)

    def test_closed_ct_array_reports_all_four_missing_windows(self):
        def build(doc):
            msp = doc.modelspace()
            _board(msp)
            for column in range(5):
                for row in range(32):
                    if column == 3 and row in (10, 11, 12, 13):
                        continue
                    x, y = 20 + column * 30, 10 + row * 5
                    msp.add_lwpolyline([(x, y), (x + 10, y),
                                        (x + 10, y + 4), (x, y + 4)], close=True)

        issue = _check(build)
        self.assertIsNotNone(issue)
        self.assertEqual(len(issue.points), 4)
        self.assertTrue(all(abs(point[0] - 115.0) < 0.01
                            for point in issue.points))

    def test_mirrored_and_reversed_units_share_the_same_fingerprint(self):
        def build(doc):
            msp = doc.modelspace()
            _board(msp)
            for column in range(4):
                for row in range(4):
                    if (column, row) == (1, 2):
                        continue
                    x, y = 35 + column * 35, 35 + row * 30
                    points = [(x, y), (x + 14, y), (x + 14, y + 12), (x, y + 12)]
                    msp.add_lwpolyline(points if (column + row) % 2 else list(reversed(points)),
                                       close=True)

        issue = _check(build)
        self.assertIsNotNone(issue)
        self.assertIn("第 2 列第 3 行", issue.message)

    def test_one_dimensional_array_reports_internal_gap(self):
        def build(doc):
            msp = doc.modelspace()
            _board(msp)
            for column in range(10):
                if column == 4:
                    continue
                x = 20 + column * 15
                msp.add_lwpolyline([(x, 50), (x + 10, 50),
                                    (x + 10, 60), (x, 60)], close=True)

        issue = _check(build)
        self.assertIsNotNone(issue)
        self.assertIn("第 5 列第 1 行", issue.message)

    def test_one_dimensional_array_multiple_gaps_report_exact_coordinates(self):
        def build(doc):
            msp = doc.modelspace()
            _board(msp)
            for column in range(10):
                if column in (2, 6):
                    continue
                x = 30 + column * 15
                msp.add_lwpolyline([(x - 5, 50), (x + 5, 50),
                                    (x + 5, 60), (x - 5, 60)], close=True)

        issue = _check(build)
        self.assertIsNotNone(issue)
        self.assertEqual(len(issue.points), 2)
        self.assertEqual([round(point[0], 2) for point in issue.points],
                         [60.0, 120.0])
        self.assertIn("第 3 列第 1 行", issue.message)
        self.assertIn("第 7 列第 1 行", issue.message)

    def test_one_dimensional_isolated_small_feature_is_ignored(self):
        def build(doc):
            msp = doc.modelspace()
            _board(msp)
            for column in range(10):
                if column == 4:
                    continue
                x = 30 + column * 10
                msp.add_lwpolyline([(x - 3, 50), (x + 3, 50),
                                    (x + 3, 56), (x - 3, 56)], close=True)

        self.assertIsNone(_check(build))

    def test_two_dimensional_mixed_internal_and_corner_gap_keeps_internal(self):
        def build(doc):
            msp = doc.modelspace()
            _board(msp)
            for column in range(4):
                for row in range(4):
                    if (column, row) in ((1, 1), (3, 3)):
                        continue
                    msp.add_circle((30 + column * 20, 30 + row * 20), 2.0)

        issue = _check(build)
        self.assertIsNotNone(issue)
        self.assertEqual(len(issue.points), 1)
        self.assertIn("第 2 列第 2 行", issue.message)

    def test_sparse_auxiliary_same_radius_does_not_replace_main_grid(self):
        def build(doc):
            msp = doc.modelspace()
            _board(msp)
            for column in range(5):
                for row in range(4):
                    if (column, row) == (4, 3):
                        continue
                    msp.add_circle((30 + column * 35, 35 + row * 30), 6.0)
            for y in (40.0, 80.0, 120.0):
                msp.add_circle((8.0, y), 6.0)

        issue = _check(build)
        self.assertIsNotNone(issue)
        self.assertIn("第 5 列第 4 行", issue.message)

    def test_complete_array_with_text_circles_has_no_issue(self):
        def build(doc):
            msp = doc.modelspace()
            _board(msp)
            for column in range(5):
                for row in range(4):
                    msp.add_circle((30 + column * 35, 35 + row * 30), 6.0)
            for index in range(40):
                msp.add_circle((20 + (index % 10) * 2,
                                165 + (index // 10) * 0.5), 0.25)

        self.assertIsNone(_check(build))

    def test_isolated_small_corner_feature_is_not_a_missing_array_cell(self):
        def build(doc):
            msp = doc.modelspace()
            _board(msp)
            for column in range(5):
                for row in range(4):
                    if (column, row) == (4, 3):
                        continue
                    msp.add_circle((30 + column * 35, 35 + row * 30), 1.0)
            msp.add_circle((225.0, 155.0), 0.8)

        self.assertIsNone(_check(build))


if __name__ == "__main__":
    unittest.main()


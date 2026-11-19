"""T016 回归：板向相对 GKO 的几何证据（只改明细，不改文件状态）。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core import service
from core.models import CHECK_NAMES
from core.service import check_items
from helpers import make_dxf_doc

HOLES = [(2.5, 3.5), (247.5, 3.5), (247.5, 146.5), (2.5, 146.5), (15.5, 3.5)]


def _build(td, name, points, board_mirror=False):
    def build(doc):
        msp = doc.modelspace()
        if board_mirror:
            msp.add_lwpolyline([(-250, 0), (0, 0), (0, 150), (-250, 150)], close=True)
        else:
            msp.add_lwpolyline([(0, 0), (250, 0), (250, 150), (0, 150)], close=True)
        for x, y in points:
            msp.add_circle((x, y), 1.005)
    return make_dxf_doc(td, name, build)


def _transform(points, mirror=False, rotate=False):
    out = []
    for x, y in points:
        if mirror:
            x = -x
        if rotate:
            x, y = 250 - x, 150 - y
        out.append((x, y))
    return out


def _scan(path: Path):
    service._result_cache.clear()
    service._pair_ref_cache.clear()
    service._board_ref_cache.clear()
    result = check_items([("M", "A0", path, "jg", [])], False, None, None)[0]
    return result, {c.name: c for c in result.checks}


class TestBoardOrientation(unittest.TestCase):
    def test_ct_same_and_cb_mirrored(self):
        with tempfile.TemporaryDirectory() as td:
            _build(td, "M-gko.dxf", HOLES)
            _build(td, "M-ct.dxf", HOLES)
            _build(td, "M-cb.dxf", _transform(HOLES, mirror=True), board_mirror=True)
            result_ct, details_ct = _scan(Path(td) / "M-ct.dxf")
            result_cb, details_cb = _scan(Path(td) / "M-cb.dxf")
        self.assertIn("板向相对基准同向", details_ct[CHECK_NAMES["ct_mirror"]].evidence)
        self.assertIn("板向相对基准镜像", details_cb[CHECK_NAMES["mirror"]].evidence)

    def test_rotated_180_gko_still_same(self):
        with tempfile.TemporaryDirectory() as td:
            _build(td, "M-gko.dxf", _transform(HOLES, rotate=True))
            _build(td, "M-ct.dxf", HOLES)
            _result, details = _scan(Path(td) / "M-ct.dxf")
        self.assertIn("板向相对基准同向", details[CHECK_NAMES["ct_mirror"]].evidence)

    def test_symmetric_holes_cannot_orient(self):
        with tempfile.TemporaryDirectory() as td:
            _build(td, "M-gko.dxf", HOLES[:4])
            _build(td, "M-ct.dxf", HOLES)
            _result, details = _scan(Path(td) / "M-ct.dxf")
        self.assertIn("板向无法定向", details[CHECK_NAMES["ct_mirror"]].evidence)

    def test_missing_gko_reports_reason(self):
        with tempfile.TemporaryDirectory() as td:
            _build(td, "M-ct.dxf", HOLES)
            _result, details = _scan(Path(td) / "M-ct.dxf")
        self.assertIn("板向无法定向", details[CHECK_NAMES["ct_mirror"]].evidence)


if __name__ == "__main__":
    unittest.main()

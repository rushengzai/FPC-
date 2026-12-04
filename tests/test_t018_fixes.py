"""T018 回归：文件间结论隔离与板向参与判定。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core import service
from core.models import CHECK_NAMES
from core.service import check_items
from helpers import make_dxf_doc

HOLES = [(2.5, 3.5), (247.5, 3.5), (247.5, 146.5), (2.5, 146.5), (15.5, 3.5)]
REF = ([(i * 0.5, 0.0) for i in range(11)] + [(0.0, i * 0.5) for i in range(1, 7)])


def _glyphs(x0, y0):
    out = []
    for i in range(4):
        for x, y in REF:
            out.append((x0 + i * 6.5 + x, y0 + y))
    return out


def _build(td, name, holes, glyph_pts, board_min, board_max):
    def build(doc):
        msp = doc.modelspace()
        msp.add_lwpolyline([(board_min, 0), (board_max, 0),
                            (board_max, 150), (board_min, 150)], close=True)
        for x, y in holes:
            msp.add_circle((x, y), 1.005)
        for x, y in glyph_pts:
            msp.add_circle((x, y), 0.2)
    return make_dxf_doc(td, name, build)


def _mirror(points):
    return [(-x, y) for x, y in points]


def _scan(paths):
    service._result_cache.clear()
    service._pair_ref_cache.clear()
    service._board_ref_cache.clear()
    results = check_items([("M", "A0", p, "jg", []) for p in paths], False, None, None)
    return {r.path.name: ({c.name: c for c in r.checks}, r.status) for r in results}


class TestIsolation(unittest.TestCase):
    def _fixtures(self, td, with_gko=True, gko_points=None, gko_w=250.0):
        ct_glyph = _glyphs(100.0, 140.0)
        cb_glyph = _mirror(ct_glyph)
        _build(td, "M-ct.dxf", HOLES, ct_glyph, 0.0, 250.0)
        _build(td, "M-cb.dxf", _mirror(HOLES), cb_glyph, -250.0, 0.0)
        if with_gko:
            _build(td, "M-gko.dxf", gko_points if gko_points is not None else HOLES,
                   [], 0.0, gko_w)

    def test_board_orientation_opposite_fails_top_mirror(self):
        with tempfile.TemporaryDirectory() as td:
            self._fixtures(td)
            # CT 的孔组相对 GKO 镜像（板向与顶层“同向”要求相反）
            _build(td, "M-ct.dxf", _mirror(HOLES), _glyphs(100.0, 140.0), 0.0, 250.0)
            details, _status = _scan([Path(td) / "M-ct.dxf"])["M-ct.dxf"]
        self.assertEqual(details[CHECK_NAMES["ct_mirror"]].verdict, "fail")
        self.assertIn("板向与工艺要求相反", details[CHECK_NAMES["ct_mirror"]].evidence)

    def test_single_pcs_gko_does_not_affect_layers(self):
        with tempfile.TemporaryDirectory() as td:
            self._fixtures(td, gko_points=[(2.5, 3.5), (55.5, 3.5), (2.5, 146.5), (55.5, 146.5)],
                           gko_w=60.0)
            res = _scan([Path(td) / "M-gko.dxf", Path(td) / "M-ct.dxf",
                         Path(td) / "M-cb.dxf"])
        self.assertNotEqual(res["M-gko.dxf"][1], "ok")
        self.assertEqual(res["M-ct.dxf"][1], "ok")
        self.assertEqual(res["M-cb.dxf"][1], "ok")
        self.assertIn("板向不参与判定", res["M-ct.dxf"][0][CHECK_NAMES["ct_mirror"]].evidence)

    def test_missing_gko_keeps_isolated_results(self):
        with tempfile.TemporaryDirectory() as td:
            self._fixtures(td, with_gko=False)
            details, status = _scan([Path(td) / "M-ct.dxf"])["M-ct.dxf"]
        self.assertEqual(status, "ok")
        self.assertIn("板向无法定向", details[CHECK_NAMES["ct_mirror"]].evidence)


if __name__ == "__main__":
    unittest.main()

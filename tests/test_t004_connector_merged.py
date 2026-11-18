"""T004 回归：合并 GKO 文件的跨图层连接位识别。"""

from __future__ import annotations

import math
import tempfile
import unittest
from pathlib import Path

from core import checks, service
from core.models import CHECK_NAMES
from core.service import check_items
from helpers import make_dxf_doc

SAMPLE = Path(r"C:/Users/Administrator/Desktop/2S43180A0/A0/JG/2S43180A0-gko-.dxf")


def _unit(msp, y, gap_count, reverse=False):
    """跨层单元：gko1 链 gap_count+1 段（gap_count 个 0.35mm 断口），
    gko2 在链首尾端点处各接一条竖线（端点重合，构成跨层连通）。"""
    segs = []
    x = 0.0
    for _ in range(gap_count + 1):
        segs.append((x, x + 5.0))
        x += 5.35
    end = segs[-1][1]
    if reverse:
        msp.add_line((0.0, y), (0.0, y - 3.0), dxfattribs={"layer": "gko2-"})
        msp.add_line((end, y), (end, y - 3.0), dxfattribs={"layer": "gko2-"})
    for x0, x1 in segs:
        msp.add_line((x0, y), (x1, y), dxfattribs={"layer": "gko1-"})
    if not reverse:
        msp.add_line((0.0, y), (0.0, y - 3.0), dxfattribs={"layer": "gko2-"})
        msp.add_line((end, y), (end, y - 3.0), dxfattribs={"layer": "gko2-"})


def _build(td, units, reverse=False, aux_gap=False, detached=False):
    def build(doc):
        order = ["gko2-", "gko1-"] if reverse else ["gko1-", "gko2-"]
        for name in order:
            doc.layers.new(name)
        doc.layers.new("aux-")
        msp = doc.modelspace()
        for gap_count, y in units:
            if detached:
                x = 0.0
                for _ in range(gap_count + 1):
                    msp.add_line((x, y), (x + 5.0, y), dxfattribs={"layer": "gko1-"})
                    x += 5.35
                msp.add_line((50.0, y), (50.0, y - 3.0), dxfattribs={"layer": "gko2-"})
            else:
                _unit(msp, y, gap_count, reverse=reverse)
        if aux_gap:
            msp.add_line((0.35, 0.0), (0.35, -1.0), dxfattribs={"layer": "aux-"})
    return make_dxf_doc(td, "M-gko-.dxf", build)


class TestMergedConnector(unittest.TestCase):
    def test_cross_layer_unit_passes(self):
        with tempfile.TemporaryDirectory() as td:
            path = _build(td, [(4, 0.0)])
            self.assertEqual(checks.check_connector(path), [])

    def test_order_independent(self):
        with tempfile.TemporaryDirectory() as td:
            normal = _build(td, [(4, 0.0)], reverse=False)
            doc, err = checks.load_dxf(normal)
            issues_normal = checks.check_connector(normal)
            _, ev_normal = checks._connector_from_doc(doc, err, normal)

            reversed_path = _build(td, [(4, 0.0)], reverse=True)
            doc2, err2 = checks.load_dxf(reversed_path)
            issues_reversed = checks.check_connector(reversed_path)
            _, ev_reversed = checks._connector_from_doc(doc2, err2, reversed_path)

        self.assertEqual(issues_normal, [])
        self.assertEqual(issues_reversed, [])
        self.assertIn("1 个连片单元", ev_normal)
        self.assertIn("4 个断口", ev_normal)
        self.assertIn("1 个连片单元", ev_reversed)
        self.assertIn("4 个断口", ev_reversed)

    def test_aux_layer_gap_does_not_count(self):
        with tempfile.TemporaryDirectory() as td:
            path = _build(td, [(1, 0.0)], aux_gap=True)
            issues = checks.check_connector(path)

        self.assertEqual([i.rule for i in issues], ["connector"])
        self.assertIn("不足 4 个", issues[0].message)

    def test_units_3_and_5_gaps_reports_shortage(self):
        with tempfile.TemporaryDirectory() as td:
            path = _build(td, [(3, 0.0), (5, 30.0)])
            issues = checks.check_connector(path)

        self.assertEqual([i.rule for i in issues], ["connector"])
        self.assertIn("1 个连片单元", issues[0].message)

    def test_layers_without_coincidence_reports_issue(self):
        with tempfile.TemporaryDirectory() as td:
            path = _build(td, [(4, 0.0)], detached=True)
            issues = checks.check_connector(path)

        self.assertEqual([i.rule for i in issues], ["connector"])
        self.assertIn("跨图层", issues[0].message)


class TestMergedSample(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not SAMPLE.exists():
            raise unittest.SkipTest("样本不存在")
        cls.doc, cls.error = checks.load_dxf(SAMPLE)

    def test_sample_240_units_960_gaps(self):
        issues, evidence = checks._connector_from_doc(self.doc, self.error, SAMPLE)
        self.assertEqual(issues, [])
        self.assertIn("240 个连片单元", evidence)
        self.assertIn("960 个断口", evidence)

    def test_sample_gap_distribution(self):
        by_layer = checks._endpoints_by_layer(self.doc)
        layers = [ly for ly in by_layer if "gko" in ly.lower() and by_layer[ly]]
        units, gaps = checks._merged_connector_groups(by_layer, layers)
        self.assertEqual(len(units), 240)
        self.assertEqual(len(gaps), 960)
        self.assertEqual(sorted(u["gaps"] for u in units), [4] * 240)

    def test_sample_handle_coordinates(self):
        coords = {}
        for e in self.doc.modelspace():
            h = e.dxf.handle.upper()
            if h not in ("33", "34"):
                continue
            t = e.dxftype()
            if t == "LINE":
                coords[h] = ((e.dxf.start.x, e.dxf.start.y),
                             (e.dxf.end.x, e.dxf.end.y))
            elif t == "LWPOLYLINE":
                pts = [(p[0], p[1]) for p in e.get_points()]
                coords[h] = (pts[0], pts[-1])
        if not {"33", "34"} <= set(coords):
            self.skipTest("样本句柄 33/34 不是可识别轮廓")
        d, p, q = min(
            ((math.hypot(b[0] - a[0], b[1] - a[1]), a, b)
             for a in coords["33"] for b in coords["34"]),
            key=lambda t: t[0])
        self.assertAlmostEqual(d, 0.35, delta=5e-6)
        mid = ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)
        by_layer = checks._endpoints_by_layer(self.doc)
        layers = [ly for ly in by_layer if "gko" in ly.lower() and by_layer[ly]]
        _units, gaps = checks._merged_connector_groups(by_layer, layers)
        self.assertTrue(any(abs(gx - mid[0]) < 1e-3 and abs(gy - mid[1]) < 1e-3
                            for gx, gy, *_ in gaps))

    def test_sample_via_check_items_connector_mode(self):
        service._result_cache.clear()
        results = check_items([("2S43180A0", "A0", SAMPLE, "jg", [])], connector_mode=True)
        detail = {c.name: c for c in results[0].checks}[CHECK_NAMES["connector"]]
        self.assertEqual(detail.verdict, "pass")
        self.assertIn("240 个连片单元", detail.evidence)
        self.assertIn("960 个断口", detail.evidence)


if __name__ == "__main__":
    unittest.main()

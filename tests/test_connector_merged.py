"""验证合并 GKO 的跨层连片单元、闭合轮廓、共享端点与歧义配对。"""

from __future__ import annotations

import itertools
import math
import tempfile
import unittest
from pathlib import Path

from core import checks, service
from core.checks import connector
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
            _, ev_normal = checks.check_connector_doc(doc, err, normal)

            reversed_path = _build(td, [(4, 0.0)], reverse=True)
            doc2, err2 = checks.load_dxf(reversed_path)
            issues_reversed = checks.check_connector(reversed_path)
            _, ev_reversed = checks.check_connector_doc(doc2, err2, reversed_path)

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
        issues, evidence = checks.check_connector_doc(self.doc, self.error, SAMPLE)
        self.assertEqual(issues, [])
        self.assertIn("240 个连片单元", evidence)
        self.assertIn("960 个断口", evidence)

    def test_sample_gap_distribution(self):
        by_layer = connector._endpoints_by_layer(self.doc)
        layers = [ly for ly in by_layer if "gko" in ly.lower() and by_layer[ly]]
        units, gaps, ambiguous = connector._merged_connector_groups(by_layer, layers)
        self.assertFalse(ambiguous)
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
        by_layer = connector._endpoints_by_layer(self.doc)
        layers = [ly for ly in by_layer if "gko" in ly.lower() and by_layer[ly]]
        _units, gaps, _ambiguous = connector._merged_connector_groups(by_layer, layers)
        self.assertTrue(any(abs(gx - mid[0]) < 1e-3 and abs(gy - mid[1]) < 1e-3
                            for gx, gy, *_ in gaps))

    def test_sample_via_check_items_connector_mode(self):
        service._result_cache.clear()
        results = check_items([("2S43180A0", "A0", SAMPLE, "jg", [])], connector_mode=True)
        detail = {c.name: c for c in results[0].checks}[CHECK_NAMES["connector"]]
        self.assertEqual(detail.verdict, "pass")
        self.assertIn("240 个连片单元", detail.evidence)
        self.assertIn("960 个断口", detail.evidence)


class TestContinuousContours(unittest.TestCase):
    """连续轮廓拆分/填实断口不能改变单元与断口计数。"""

    @staticmethod
    def _build(td, name, split_third=False, fill_gaps=0):
        def build(doc):
            doc.layers.new("gko1-")
            doc.layers.new("gko2-")
            msp = doc.modelspace()
            segs = [(5.35 * i, 5.35 * i + 5.0) for i in range(5)]
            for idx, (x0, x1) in enumerate(segs):
                if split_third and idx == 2:
                    msp.add_line((x0, 0), (13.0, 0), dxfattribs={"layer": "gko1-"})
                    msp.add_line((13.0, 0), (x1, 0), dxfattribs={"layer": "gko1-"})
                else:
                    msp.add_line((x0, 0), (x1, 0), dxfattribs={"layer": "gko1-"})
            msp.add_line((0.0, 0.0), (0.0, -3.0), dxfattribs={"layer": "gko2-"})
            msp.add_line((26.4, 0.0), (26.4, -3.0), dxfattribs={"layer": "gko2-"})
            for i in range(fill_gaps):
                left = segs[i][1]
                right = segs[i + 1][0]
                msp.add_line((left, 0.0), (right, 0.0), dxfattribs={"layer": "gko1-"})
        return make_dxf_doc(td, name, build)

    @staticmethod
    def _counts(path):
        doc, err = checks.load_dxf(path)
        assert err is None
        by_layer = connector._endpoints_by_layer(doc)
        layers = [ly for ly in by_layer if "gko" in ly.lower() and by_layer[ly]]
        return connector._merged_connector_groups(by_layer, layers)

    def test_base_and_split_third_pass(self):
        with tempfile.TemporaryDirectory() as td:
            base = self._build(td, "base.dxf")
            units, gaps, ambiguous = self._counts(base)
            self.assertFalse(ambiguous)
            self.assertEqual(len(units), 1)
            self.assertEqual(units[0]["gaps"], 4)
            self.assertEqual(len(gaps), 4)
            self.assertTrue(all(0.3499 <= d <= 0.3501 for d in units[0]["dists"]))
            self.assertEqual(checks.check_connector(base), [])

            split = self._build(td, "split.dxf", split_third=True)
            units2, gaps2, ambiguous2 = self._counts(split)
            self.assertFalse(ambiguous2)
            self.assertEqual(len(units2), 1)
            self.assertEqual(units2[0]["gaps"], 4)
            self.assertEqual(len(gaps2), 4)
            self.assertEqual(checks.check_connector(split), [])

    def test_one_gap_filled_reports_three_and_fails(self):
        with tempfile.TemporaryDirectory() as td:
            path = self._build(td, "fill1.dxf", fill_gaps=1)
            units, _gaps, ambiguous = self._counts(path)
            self.assertFalse(ambiguous)
            self.assertEqual(len(units), 1)
            self.assertEqual(units[0]["gaps"], 3)
            issues = checks.check_connector(path)
            self.assertEqual([i.rule for i in issues], ["connector"])
            self.assertIn("不足 4 个", issues[0].message)

    def test_all_gaps_filled_reports_zero_and_fails(self):
        with tempfile.TemporaryDirectory() as td:
            path = self._build(td, "fill4.dxf", fill_gaps=4)
            units, gaps, ambiguous = self._counts(path)
            self.assertFalse(ambiguous)
            self.assertEqual(len(units), 1)
            self.assertEqual(units[0]["gaps"], 0)
            self.assertEqual(gaps, [])
            issues = checks.check_connector(path)
            self.assertEqual([i.rule for i in issues], ["connector"])
            self.assertIn("0 个", issues[0].message)


class TestClosedAndSharedEndpoints(unittest.TestCase):
    """闭合轮廓不产生开放端点；同一物理端点至多参与一个断口。"""

    def setUp(self):
        service._result_cache.clear()

    @staticmethod
    def _closed_rects(td, rotate=False):
        def build(doc):
            doc.layers.new("gko1-")
            doc.layers.new("gko2-")
            msp = doc.modelspace()
            for i in range(5):
                x = 5.35 * i
                pts = [(x, 0), (x, 2), (x + 5, 2), (x + 5, 0)]
                if rotate:
                    pts = pts[1:] + pts[:1]
                msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": "gko1-"})
            msp.add_line((0, 0), (0, -3), dxfattribs={"layer": "gko2-"})
        return make_dxf_doc(td, "M-gko-.dxf", build)

    @staticmethod
    def _shared_endpoints(td, reverse=False):
        lines = [((-5, -5), (0, 0)), ((-5, 5), (0, 0.35)),
                 ((5, 5), (0.35, 0.35)), ((5, -5), (0.35, 0))]
        if reverse:
            lines = list(reversed(lines))

        def build(doc):
            doc.layers.new("gko1-")
            doc.layers.new("gko2-")
            msp = doc.modelspace()
            for (x1, y1), (x2, y2) in lines:
                msp.add_line((x1, y1), (x2, y2), dxfattribs={"layer": "gko1-"})
            for (x, y), _inner in lines:
                msp.add_line((x, y), (2 * x, 2 * y), dxfattribs={"layer": "gko2-"})
        return make_dxf_doc(td, "M-gko-.dxf", build)

    @staticmethod
    def _counts(path):
        doc, err = checks.load_dxf(path)
        assert err is None
        by_layer, closed = connector._endpoints_by_layer_meta(doc)
        layers = [ly for ly in by_layer if "gko" in ly.lower() and by_layer[ly]]
        return connector._merged_connector_groups(by_layer, layers, closed)

    @staticmethod
    def _connector_detail(path):
        service._result_cache.clear()
        results = check_items([("M", "A0", path, "jg", [])], connector_mode=True)
        return {c.name: c for c in results[0].checks}[CHECK_NAMES["connector"]]

    def test_closed_rects_have_no_open_gap(self):
        for rotate in (False, True):
            with self.subTest(rotate=rotate), tempfile.TemporaryDirectory() as td:
                path = self._closed_rects(td, rotate=rotate)
                units, gaps, ambiguous = self._counts(path)
                self.assertFalse(ambiguous)
                self.assertEqual(gaps, [])
                self.assertEqual(units, [])
                self.assertEqual(self._connector_detail(path).verdict, "fail")

    def test_shared_endpoints_limited_to_two_pairs(self):
        for reverse in (False, True):
            with self.subTest(reverse=reverse), tempfile.TemporaryDirectory() as td:
                path = self._shared_endpoints(td, reverse=reverse)
                units, gaps, ambiguous = self._counts(path)
                self.assertTrue(ambiguous)
                self.assertLessEqual(len(gaps), 2)
                self.assertNotEqual(len(gaps), 4)
                self.assertEqual(self._connector_detail(path).verdict, "fail")


class TestAmbiguousPairing(unittest.TestCase):
    """四支内端等距：配对多解时不得因实体顺序不同而放行。"""

    BRANCHES = {
        "A": ((0.0, 0.0), (-10.0, -10.0), 3),
        "B": ((0.0, 0.375), (-10.0, 10.0), 3),
        "C": ((0.375, 0.375), (10.0, 10.0), 0),
        "D": ((0.375, 0.0), (10.0, -10.0), 0),
    }

    @staticmethod
    def _branch(msp, inner, outer, extra_gaps):
        ix, iy = inner
        ox, oy = outer
        msp.add_line((ix, iy), (ox, oy), dxfattribs={"layer": "gko1-"})
        s = 1 if ox > 0 else -1
        x, y = ox, oy
        for _ in range(extra_gaps):
            msp.add_line((x + s * 0.35, y), (x + s * 5, y), dxfattribs={"layer": "gko1-"})
            x += s * 5
        msp.add_line((x, y), (x, y + (1 if y > 0 else -1) * 3.0),
                     dxfattribs={"layer": "gko2-"})

    def _build(self, td, order):
        def build(doc):
            doc.layers.new("gko1-")
            doc.layers.new("gko2-")
            msp = doc.modelspace()
            for key in order:
                inner, outer, extra = self.BRANCHES[key]
                self._branch(msp, inner, outer, extra)
        return make_dxf_doc(td, "M-gko-.dxf", build)

    def _detail(self, path):
        service._result_cache.clear()
        results = check_items([("M", "A0", path, "jg", [])], connector_mode=True)
        return {c.name: c for c in results[0].checks}[CHECK_NAMES["connector"]]

    def test_abcd_and_adcb_both_fail_with_ambiguity(self):
        for order in ("ABCD", "ADCB"):
            with self.subTest(order=order), tempfile.TemporaryDirectory() as td:
                detail = self._detail(self._build(td, order))
                self.assertEqual(detail.verdict, "fail")
                self.assertIn("歧义", detail.evidence)

    def test_all_permutations_fail_with_ambiguity(self):
        for order in itertools.permutations("ABCD"):
            key = "".join(order)
            with self.subTest(order=key), tempfile.TemporaryDirectory() as td:
                detail = self._detail(self._build(td, key))
                self.assertEqual(detail.verdict, "fail")
                self.assertIn("歧义", detail.evidence)


class TestIsolatedAmbiguity(unittest.TestCase):
    """完全独立的单层多候选图形不应影响跨层单元的连接位结论。"""

    def setUp(self):
        service._result_cache.clear()

    @staticmethod
    def _build(td, gap_count=4):
        def build(doc):
            doc.layers.new("gko1-")
            doc.layers.new("gko2-")
            msp = doc.modelspace()
            x = 0.0
            for _ in range(gap_count + 1):
                msp.add_line((x, 0), (x + 5, 0), dxfattribs={"layer": "gko1-"})
                x += 5.35
            end = x - 0.35
            msp.add_line((0, 0), (0, -3), dxfattribs={"layer": "gko2-"})
            msp.add_line((end, 0), (end, -3), dxfattribs={"layer": "gko2-"})
            # 完全独立的单层图形：中心端点有 0.32 与 0.38 两个候选
            msp.add_line((1000, 1000), (1000, 1010), dxfattribs={"layer": "gko1-"})
            msp.add_line((1000.32, 1000), (1010, 999), dxfattribs={"layer": "gko1-"})
            msp.add_line((999.62, 1000), (989, 999), dxfattribs={"layer": "gko1-"})
        return make_dxf_doc(td, "M-gko-.dxf", build)

    @staticmethod
    def _counts(path):
        doc, err = checks.load_dxf(path)
        assert err is None
        by_layer, closed = connector._endpoints_by_layer_meta(doc)
        layers = [ly for ly in by_layer if "gko" in ly.lower() and by_layer[ly]]
        return connector._merged_connector_groups(by_layer, layers, closed)

    @staticmethod
    def _detail(path):
        service._result_cache.clear()
        results = check_items([("M", "A0", path, "jg", [])], connector_mode=True)
        return {c.name: c for c in results[0].checks}[CHECK_NAMES["connector"]]

    def test_isolated_multicandidate_does_not_block_unit(self):
        with tempfile.TemporaryDirectory() as td:
            path = self._build(td)
            units, _gaps, ambiguous = self._counts(path)
            self.assertFalse(ambiguous)
            self.assertEqual(len(units), 1)
            self.assertEqual(units[0]["gaps"], 4)
            detail = self._detail(path)
            self.assertEqual(detail.verdict, "pass")
            self.assertIn("4 个断口", detail.evidence)

    def test_isolated_multicandidate_does_not_hide_short_unit(self):
        with tempfile.TemporaryDirectory() as td:
            path = self._build(td, gap_count=3)
            detail = self._detail(path)
            self.assertEqual(detail.verdict, "fail")
            self.assertIn("不足 4 个", detail.evidence)
            self.assertNotIn("歧义", detail.evidence)


if __name__ == "__main__":
    unittest.main()

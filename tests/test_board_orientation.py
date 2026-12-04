"""验证相对 GKO 的板向、参考缓存失效，以及单文件与批量检查的结论。"""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

import ezdxf

from core import checks, service
from core.models import CHECK_NAMES
from core.service import check_items
from helpers import make_dxf_doc


HOLES = [(2.5, 3.5), (247.5, 3.5), (247.5, 146.5), (2.5, 146.5), (15.5, 3.5)]


def _build_orientation_board(td, name, points, board_mirror=False):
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


def _scan_orientation(path: Path):
    service._result_cache.clear()
    service._pair_ref_cache.clear()
    service._board_ref_cache.clear()
    result = check_items([("M", "A0", path, "jg", [])], False, None, None)[0]
    return result, {c.name: c for c in result.checks}


class TestBoardOrientation(unittest.TestCase):
    def test_ct_same_and_cb_mirrored(self):
        with tempfile.TemporaryDirectory() as td:
            _build_orientation_board(td, "M-gko.dxf", HOLES)
            _build_orientation_board(td, "M-ct.dxf", HOLES)
            _build_orientation_board(td, "M-cb.dxf", _transform(HOLES, mirror=True), board_mirror=True)
            result_ct, details_ct = _scan_orientation(Path(td) / "M-ct.dxf")
            result_cb, details_cb = _scan_orientation(Path(td) / "M-cb.dxf")
        self.assertIn("板向相对基准同向", details_ct[CHECK_NAMES["ct_mirror"]].evidence)
        self.assertIn("板向相对基准镜像", details_cb[CHECK_NAMES["mirror"]].evidence)

    def test_rotated_180_gko_still_same(self):
        with tempfile.TemporaryDirectory() as td:
            _build_orientation_board(td, "M-gko.dxf", _transform(HOLES, rotate=True))
            _build_orientation_board(td, "M-ct.dxf", HOLES)
            _result, details = _scan_orientation(Path(td) / "M-ct.dxf")
        self.assertIn("板向相对基准同向", details[CHECK_NAMES["ct_mirror"]].evidence)

    def test_symmetric_holes_cannot_orient(self):
        with tempfile.TemporaryDirectory() as td:
            _build_orientation_board(td, "M-gko.dxf", HOLES[:4])
            _build_orientation_board(td, "M-ct.dxf", HOLES)
            _result, details = _scan_orientation(Path(td) / "M-ct.dxf")
        self.assertIn("板向无法定向", details[CHECK_NAMES["ct_mirror"]].evidence)

    def test_missing_gko_reports_reason(self):
        with tempfile.TemporaryDirectory() as td:
            _build_orientation_board(td, "M-ct.dxf", HOLES)
            _result, details = _scan_orientation(Path(td) / "M-ct.dxf")
        self.assertIn("板向无法定向", details[CHECK_NAMES["ct_mirror"]].evidence)


REF = ([(i * 0.5, 0.0) for i in range(11)] + [(0.0, i * 0.5) for i in range(1, 7)])


def _glyphs(x0, y0):
    out = []
    for i in range(4):
        for x, y in REF:
            out.append((x0 + i * 6.5 + x, y0 + y))
    return out


def _build_glyph_board(td, name, holes, glyph_pts, board_min, board_max):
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


def _scan_layers(paths):
    service._result_cache.clear()
    service._pair_ref_cache.clear()
    service._board_ref_cache.clear()
    results = check_items([("M", "A0", p, "jg", []) for p in paths], False, None, None)
    return {r.path.name: ({c.name: c for c in r.checks}, r.status) for r in results}


class TestIsolation(unittest.TestCase):
    def _fixtures(self, td, with_gko=True, gko_points=None, gko_w=250.0):
        ct_glyph = _glyphs(100.0, 140.0)
        cb_glyph = _mirror(ct_glyph)
        _build_glyph_board(td, "M-ct.dxf", HOLES, ct_glyph, 0.0, 250.0)
        _build_glyph_board(td, "M-cb.dxf", _mirror(HOLES), cb_glyph, -250.0, 0.0)
        if with_gko:
            _build_glyph_board(td, "M-gko.dxf", gko_points if gko_points is not None else HOLES,
                   [], 0.0, gko_w)

    def test_board_orientation_opposite_fails_top_mirror(self):
        with tempfile.TemporaryDirectory() as td:
            self._fixtures(td)
            # CT 的孔组相对 GKO 镜像（板向与顶层“同向”要求相反）
            _build_glyph_board(td, "M-ct.dxf", _mirror(HOLES), _glyphs(100.0, 140.0), 0.0, 250.0)
            details, _status = _scan_layers([Path(td) / "M-ct.dxf"])["M-ct.dxf"]
        self.assertEqual(details[CHECK_NAMES["ct_mirror"]].verdict, "fail")
        self.assertIn("板向与工艺要求相反", details[CHECK_NAMES["ct_mirror"]].evidence)

    def test_single_pcs_gko_does_not_affect_layers(self):
        with tempfile.TemporaryDirectory() as td:
            self._fixtures(td, gko_points=[(2.5, 3.5), (55.5, 3.5), (2.5, 146.5), (55.5, 146.5)],
                           gko_w=60.0)
            res = _scan_layers([Path(td) / "M-gko.dxf", Path(td) / "M-ct.dxf",
                         Path(td) / "M-cb.dxf"])
        self.assertNotEqual(res["M-gko.dxf"][1], "ok")
        self.assertEqual(res["M-ct.dxf"][1], "ok")
        self.assertEqual(res["M-cb.dxf"][1], "ok")
        self.assertIn("板向不参与判定", res["M-ct.dxf"][0][CHECK_NAMES["ct_mirror"]].evidence)

    def test_missing_gko_keeps_isolated_results(self):
        with tempfile.TemporaryDirectory() as td:
            self._fixtures(td, with_gko=False)
            details, status = _scan_layers([Path(td) / "M-ct.dxf"])["M-ct.dxf"]
        self.assertEqual(status, "ok")
        self.assertIn("板向无法定向", details[CHECK_NAMES["ct_mirror"]].evidence)


BASE = Path(r"C:/Users/Administrator/Desktop/测试")
HAS_42988 = (BASE / "4S42988A0 CT.dxf").exists() and (BASE / "4S42988A0 CB.dxf").exists()
HAS_SAMPLES = (BASE / "1S43186A0-ct.dxf").exists() and HAS_42988
CORNERS = [(2.5, 2.5), (247.5, 2.5), (2.5, 253.5), (247.5, 253.5), (15.5, 2.5)]


def _reflect_dxf(src, dst, axis=0.0):
    doc = ezdxf.readfile(str(src))
    for e in doc.modelspace():
        t = e.dxftype()
        try:
            if t == "LINE":
                s, en = e.dxf.start, e.dxf.end
                e.dxf.start = (axis - s.x, s.y, s.z)
                e.dxf.end = (axis - en.x, en.y, en.z)
            elif t == "CIRCLE":
                c = e.dxf.center
                e.dxf.center = (axis - c.x, c.y, c.z)
            elif t == "ARC":
                c = e.dxf.center
                e.dxf.center = (axis - c.x, c.y, c.z)
                e.dxf.start_angle, e.dxf.end_angle = 180 - e.dxf.end_angle, 180 - e.dxf.start_angle
            elif t == "LWPOLYLINE":
                pts = [(-p[0] + axis, p[1]) for p in e.get_points()]
                e.set_points(pts, format="xy")
        except Exception:
            continue
    doc.saveas(str(dst))
    return dst


def _board(path, board_width=250.0):
    service._result_cache.clear()
    result = check_items([("M", "A0", path, "jg", [])], False, None, None,
                         board_width=board_width)[0]
    return result, {c.name: c for c in result.checks}


class TestRealBoardOrientation(unittest.TestCase):
    @unittest.skipUnless(HAS_SAMPLES, "样本文件不存在")
    def test_six_models_orientation(self):
        cases = {
            "1S43186A0-ct.dxf": ("1S43186A0-gko.dxf", "同向"),
            "2S43061A0-ct.dxf": ("2S43061A0-gko.dxf", "同向"),
            "2S43061A0-cb.dxf": ("2S43061A0-gko.dxf", "镜像"),
            "4S42988A0 CT.dxf": ("4S42988A0 GKO.dxf", "同向"),
            "4S42988A0 CB.dxf": ("4S42988A0 GKO.dxf", "镜像"),
        }
        for layer, (gko, expected) in cases.items():
            with self.subTest(layer=layer):
                gko_doc, _err = checks.load_dxf(BASE / gko)
                doc, _err2 = checks.load_dxf(BASE / layer)
                kind, evidence = checks.check_board_orientation_doc(
                    doc, checks.circle_features(gko_doc))
                self.assertEqual(kind, expected, f"{layer}: {evidence}")

    @unittest.skipUnless(HAS_SAMPLES, "样本文件不存在")
    def test_unpaired_models_report_unconfirmed(self):
        for layer, gko in (("2s42909a0 ct.dxf", "2s42909a0 gko.dxf"),
                           ("2s43075a0 ct.dxf", "2s43075a0 gko.dxf")):
            with self.subTest(layer=layer):
                gko_doc, _err = checks.load_dxf(BASE / gko)
                doc, _err2 = checks.load_dxf(BASE / layer)
                kind, evidence = checks.check_board_orientation_doc(
                    doc, checks.circle_features(gko_doc))
                self.assertIsNone(kind)
                self.assertIn("板向无法定向", evidence)


class TestBoardCache(unittest.TestCase):
    @unittest.skipUnless(HAS_42988, "42988 样本不存在")
    def test_gko_change_invalidates_cached_orientation(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            shutil.copy(BASE / "4S42988A0 CT.dxf", td / "M-ct.dxf")
            shutil.copy(BASE / "4S42988A0 GKO.dxf", td / "M-gko.dxf")
            _r1, d1 = _board(td / "M-ct.dxf")
            self.assertIn("板向相对基准同向", d1[CHECK_NAMES["ct_mirror"]].evidence)
            # 整块 GKO 绕自身竖直线反射：板向应变镜像，旧缓存不得沿用
            _reflect_dxf(td / "M-gko.dxf", td / "M-gko.dxf")
            _r2, d2 = _board(td / "M-ct.dxf")
            self.assertIn("板向相对基准镜像", d2[CHECK_NAMES["ct_mirror"]].evidence)

    @unittest.skipUnless(HAS_42988, "42988 样本不存在")
    def test_gko_removed_reports_unconfirmed(self):
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            shutil.copy(BASE / "4S42988A0 CT.dxf", td / "M-ct.dxf")
            shutil.copy(BASE / "4S42988A0 GKO.dxf", td / "M-gko.dxf")
            _r1, d1 = _board(td / "M-ct.dxf")
            self.assertIn("板向相对基准同向", d1[CHECK_NAMES["ct_mirror"]].evidence)
            (td / "M-gko.dxf").rename(td / "M-tmp.dxf")
            _r2, d2 = _board(td / "M-ct.dxf")
            self.assertIn("板向无法定向", d2[CHECK_NAMES["ct_mirror"]].evidence)


class TestT018Isolation(unittest.TestCase):
    @unittest.skipUnless(HAS_42988, "42988 样本不存在")
    def test_batch_and_single_scan_agree(self):
        files = [BASE / "4S42988A0 CT.dxf", BASE / "4S42988A0 CB.dxf",
                 BASE / "4S42988A0 GKO.dxf"]
        service._result_cache.clear()
        batch = check_items([("4S42988A0", "A0", p, "jg", []) for p in files],
                            False, None, None, board_width=250.0)
        batch_map = {r.path.name: r for r in batch}
        for p in files:
            single = check_items([("4S42988A0", "A0", p, "jg", [])], False, None, None,
                                 board_width=250.0)[0]
            b = batch_map[p.name]
            self.assertEqual(single.status, b.status, p.name)
            for key in (CHECK_NAMES["mirror"], CHECK_NAMES["ct_mirror"],
                        CHECK_NAMES["text_break"]):
                single_detail = {c.name: c for c in single.checks}.get(key)
                batch_detail = {c.name: c for c in b.checks}.get(key)
                if single_detail is not None and batch_detail is not None:
                    self.assertEqual(single_detail.verdict, batch_detail.verdict, f"{p.name} {key}")

    def test_board_orientation_opposite_fails_mirror(self):
        with tempfile.TemporaryDirectory() as td:
            def build(name, points, mirror=False):
                def _b(doc):
                    msp = doc.modelspace()
                    msp.add_lwpolyline([(0, 0), (250, 0), (250, 260), (0, 260)], close=True)
                    for x, y in points:
                        msp.add_circle(((-x if mirror else x), y), 1.0)
                return make_dxf_doc(td, name, _b)
            build("M-gko.dxf", CORNERS)
            build("M-ct.dxf", CORNERS, mirror=True)
            _r, details = _board(Path(td) / "M-ct.dxf")
        self.assertEqual(details[CHECK_NAMES["ct_mirror"]].verdict, "fail")
        self.assertIn("板向与工艺要求相反", details[CHECK_NAMES["ct_mirror"]].evidence)


def _doc_with(td, name, corners, glyph_flip=False):
    def build(doc):
        msp = doc.modelspace()
        msp.add_lwpolyline([(0, 0), (250, 0), (250, 260), (0, 260)], close=True)
        for x, y in corners:
            msp.add_circle((x, y), 1.0)
        for g in (10.0, 12.0, 14.0):
            msp.add_circle(((230.0 - g) if glyph_flip else g, 100.0), 0.2)
    return make_dxf_doc(td, name, build)


class TestT016Synthetic(unittest.TestCase):
    @staticmethod
    def _orientation(path, gko_path):
        doc, _err = checks.load_dxf(path)
        gko, _err2 = checks.load_dxf(gko_path)
        return checks.check_board_orientation_doc(doc, checks.circle_features(gko))

    def test_translation_keeps_same(self):
        with tempfile.TemporaryDirectory() as td:
            gko = _doc_with(td, "M-gko.dxf", CORNERS)
            moved = _doc_with(td, "M-ct.dxf", [(x + 10.0, y + 5.0) for x, y in CORNERS])
            kind, evidence = self._orientation(moved, gko)
        self.assertEqual(kind, "同向", evidence)

    def test_board_reflection_flips_to_mirror(self):
        with tempfile.TemporaryDirectory() as td:
            gko = _doc_with(td, "M-gko.dxf", CORNERS)
            reflected = _doc_with(td, "M-ct.dxf", [(-x, y) for x, y in CORNERS])
            kind, evidence = self._orientation(reflected, gko)
        self.assertEqual(kind, "镜像", evidence)

    def test_band_only_reflection_keeps_board_same(self):
        with tempfile.TemporaryDirectory() as td:
            gko = _doc_with(td, "M-gko.dxf", CORNERS)
            band = _doc_with(td, "M-ct.dxf", CORNERS, glyph_flip=True)
            kind, evidence = self._orientation(band, gko)
        self.assertEqual(kind, "同向", evidence)


if __name__ == "__main__":
    unittest.main()

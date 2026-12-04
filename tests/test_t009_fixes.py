"""T009/T010 回归：侧边点阵字带、独立参考字形与镜像证据。"""

from __future__ import annotations

import math
import tempfile
import unittest
from pathlib import Path

import ezdxf

from core import checks, service
from core.checks import mirror_text
from core.models import CHECK_NAMES
from core.service import check_items
from helpers import make_dxf_doc

SAMPLE = Path(r"C:/Users/Administrator/Desktop/cb.dxf")

# 非对称 L 形字符点阵（17 个 0.2mm 小圆），用于字形朝向判定。
REF_GLYPH = ([(i * 0.5, 0.0) for i in range(11)]
             + [(0.0, i * 0.5) for i in range(1, 7)])


def _transform(pts, tx, ty, mirror=False, rotate=False):
    out = []
    for x, y in pts:
        if mirror:
            x = -x
        if rotate:
            x, y = -y, x
        out.append((x + tx, y + ty))
    return out


def _reference_pts():
    """独立于被测图的已知正常朝向参考（横排布局）。"""
    out = []
    for i in range(4):
        out.extend(_transform(REF_GLYPH, 10 + i * 6.5, 115))
    return out


def _build(td, correct=True, shift_x=0.0, flip_x=None):
    def build(doc):
        msp = doc.modelspace()
        msp.add_lwpolyline([(shift_x, 0), (shift_x + 60, 0),
                            (shift_x + 60, 120), (shift_x, 120)], close=True)
        pts = []
        for i in range(4):
            pts.extend(_transform(REF_GLYPH, shift_x + 3, 50 - i * 6.5,
                                  mirror=correct, rotate=True))
        for x, y in pts:
            if flip_x is not None:
                x = flip_x - x
            msp.add_circle((x, y), 0.2)
    return make_dxf_doc(td, "M-cb-.dxf", build)


def _hole_build(td, top=False):
    def build(doc):
        msp = doc.modelspace()
        msp.add_lwpolyline([(0, 0), (250, 0), (250, 150), (0, 150)], close=True)
        if top:
            for i in range(61):
                msp.add_circle((2, 143 + i * 0.1), 0.2)
        else:
            for i in range(61):
                msp.add_circle((2, 30 + i * 0.5), 0.2)
    return make_dxf_doc(td, "M-cb-.dxf", build)


def _rotate_sample_90(src: Path, dst: Path) -> Path:
    doc = ezdxf.readfile(str(src))
    for e in doc.modelspace():
        t = e.dxftype()
        if t == "CIRCLE":
            c = e.dxf.center
            e.dxf.center = (-c.y, c.x, c.z)
        elif t == "LINE":
            s, en = e.dxf.start, e.dxf.end
            e.dxf.start = (-s.y, s.x, s.z)
            e.dxf.end = (-en.y, en.x, en.z)
        elif t == "LWPOLYLINE":
            pts = [(p[0], p[1]) for p in e.get_points()]
            e.set_points([(-y, x) for x, y in pts])
    doc.saveas(str(dst))
    return dst


class TestIndependentGlyphReference(unittest.TestCase):
    def setUp(self):
        service._result_cache.clear()

    @staticmethod
    def _details(path, reference=None):
        result = check_items([("M", "A0", path, "jg", [])], False, None, reference)[0]
        return {c.name: c for c in result.checks}

    def test_correct_mirror_with_independent_reference_passes(self):
        with tempfile.TemporaryDirectory() as td:
            path = _build(td, correct=True, shift_x=100.0)
            detail = self._details(path, _reference_pts())[CHECK_NAMES["mirror"]]
        self.assertEqual(detail.verdict, "pass")
        self.assertIn("字形已镜像", detail.evidence)
        self.assertIn("X 正区", detail.evidence)

    def test_reflected_whole_file_fails(self):
        with tempfile.TemporaryDirectory() as td:
            path = _build(td, correct=True, shift_x=100.0, flip_x=300.0)
            detail = self._details(path, _reference_pts())[CHECK_NAMES["mirror"]]
        self.assertEqual(detail.verdict, "fail")

    def test_missing_reference_is_unconfirmed(self):
        with tempfile.TemporaryDirectory() as td:
            path = _build(td, correct=True, shift_x=100.0)
            detail = self._details(path)[CHECK_NAMES["mirror"]]
        self.assertEqual(detail.verdict, "error")
        self.assertIn("独立", detail.evidence)

    def test_x_region_labels(self):
        for shift, label in ((100.0, "X 正区"), (-300.0, "X 负区"), (-30.0, "跨 X=0")):
            with self.subTest(shift=shift), tempfile.TemporaryDirectory() as td:
                path = _build(td, shift_x=shift)
                doc, _error = checks.load_dxf(path)
                self.assertIn(label, checks.x_region_label(doc))

    def test_cloud_reflected_is_translation_and_rotation_invariant(self):
        ref = REF_GLYPH
        mirrored_rotated = [(-y, x) for x, y in [(-x, y) for x, y in ref]]
        rotated_only = [(-y, x) for x, y in ref]
        shifted = [(x + 120.0, y + 40.0) for x, y in mirrored_rotated]

        self.assertTrue(mirror_text._cloud_reflected(ref, mirrored_rotated))
        self.assertTrue(mirror_text._cloud_reflected(ref, shifted))
        self.assertFalse(mirror_text._cloud_reflected(ref, rotated_only))


class TestEdgeBands(unittest.TestCase):
    def setUp(self):
        service._result_cache.clear()

    @staticmethod
    def _text_detail(path):
        result = check_items([("M", "A0", path, "jg", [])], False, None, None)[0]
        return {c.name: c for c in result.checks}[CHECK_NAMES["text_break"]]

    def test_side_band_text_break_passes(self):
        with tempfile.TemporaryDirectory() as td:
            path = _build(td, correct=True)
            detail = self._text_detail(path)
        self.assertEqual(detail.verdict, "pass")
        self.assertIn("空心小圆", detail.evidence)

    def test_collinear_holes_side_and_top_fail(self):
        for top in (False, True):
            with self.subTest(top=top), tempfile.TemporaryDirectory() as td:
                path = _hole_build(td, top=top)
                self.assertEqual(self._text_detail(path).verdict, "fail")


class TestRotatedSample(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not SAMPLE.exists():
            raise unittest.SkipTest("样本 cb.dxf 不存在")

    def setUp(self):
        service._result_cache.clear()

    @unittest.skipUnless(SAMPLE.exists(), "样本 cb.dxf 不存在")
    def test_rotated_sample_keeps_text_break_and_unconfirmed_mirror(self):
        with tempfile.TemporaryDirectory() as td:
            rotated = _rotate_sample_90(SAMPLE, Path(td) / "rotated-cb.dxf")
            result = check_items([("2S43195A0", "A0", rotated, "jg", [])], False, None, None)[0]
        details = {c.name: c for c in result.checks}
        self.assertEqual(details[CHECK_NAMES["text_break"]].verdict, "pass")
        self.assertEqual(details[CHECK_NAMES["mirror"]].verdict, "error")
        self.assertIn("独立", details[CHECK_NAMES["mirror"]].evidence)


class TestRealSample(unittest.TestCase):
    def setUp(self):
        service._result_cache.clear()

    @unittest.skipUnless(SAMPLE.exists(), "样本 cb.dxf 不存在")
    def test_sample_text_break_and_mirror_evidence(self):
        result = check_items([("2S43195A0", "A0", SAMPLE, "jg", [])], False, None, None)[0]
        details = {c.name: c for c in result.checks}

        text_break = details[CHECK_NAMES["text_break"]]
        self.assertEqual(text_break.verdict, "pass")
        self.assertIn("左侧竖排", text_break.evidence)
        self.assertIn("199", text_break.evidence)

        mirror = details[CHECK_NAMES["mirror"]]
        self.assertEqual(mirror.verdict, "error")
        self.assertIn("独立", mirror.evidence)


def _o_glyph():
    """11×7 点阵的矩形边界（整数格点）。"""
    return [(x, y) for x in range(11) for y in range(7)
            if x in (0, 10) or y in (0, 6)]


def _o_reference():
    """四个完全对称的 O 形参考（横排）。"""
    return [(0.5 * x + 6.5 * i, 0.5 * y) for i in range(4) for x, y in _o_glyph()]


def _o_build(td):
    def build(doc):
        msp = doc.modelspace()
        msp.add_lwpolyline([(0, 0), (60, 0), (60, 80), (0, 80)], close=True)
        for i in range(4):
            for x, y in _o_glyph():
                a = 0.5 * x + 6.5 * i
                b = 0.5 * y
                msp.add_circle((3 + b, 30 + a), 0.2)
    return make_dxf_doc(td, "M-cb-.dxf", build)


def _top_grid_build(td):
    def build(doc):
        msp = doc.modelspace()
        msp.add_lwpolyline([(0, 0), (250, 0), (250, 150), (0, 150)], close=True)
        for i in range(10):
            for j in range(5):
                msp.add_circle((20 + 0.5 * i, 146 + 0.5 * j), 0.2)
    return make_dxf_doc(td, "M-cb-.dxf", build)


class TestReferenceCache(unittest.TestCase):
    """同一进程内切换参考必须与冷启动结果一致。"""

    def setUp(self):
        service._result_cache.clear()

    @staticmethod
    def _mirror(path, reference):
        result = check_items([("M", "A0", path, "jg", [])], False, None, reference)[0]
        return {c.name: c for c in result.checks}[CHECK_NAMES["mirror"]]

    def test_reference_switch_pass_then_none_then_pass(self):
        with tempfile.TemporaryDirectory() as td:
            path = _build(td, correct=True, shift_x=100.0)
            ref = _reference_pts()
            first = self._mirror(path, ref)
            second = self._mirror(path, None)
            third = self._mirror(path, ref)
        self.assertEqual(first.verdict, "pass")
        self.assertEqual(second.verdict, "error")
        self.assertEqual(third.verdict, "pass")

    def test_inplace_reference_change_invalidates_cache(self):
        with tempfile.TemporaryDirectory() as td:
            path = _build(td, correct=True, shift_x=100.0)
            ref = _reference_pts()
            first = self._mirror(path, ref)
            ref.pop()  # 原地修改参考内容：点数变化后必须重新计算
            second = self._mirror(path, ref)
        self.assertEqual(first.verdict, "pass")
        self.assertEqual(second.verdict, "error")


class TestDenseAndSymmetricGlyphs(unittest.TestCase):
    def setUp(self):
        service._result_cache.clear()

    @staticmethod
    def _details(path, reference=None):
        result = check_items([("M", "A0", path, "jg", [])], False, None, reference)[0]
        return {c.name: c for c in result.checks}, result

    def test_top_dense_grid_is_not_text_evidence(self):
        with tempfile.TemporaryDirectory() as td:
            path = _top_grid_build(td)
            details, _result = self._details(path)
        self.assertEqual(details[CHECK_NAMES["text_break"]].verdict, "fail")
        mirror = details[CHECK_NAMES["mirror"]]
        self.assertNotIn("文字判定正常", mirror.evidence)
        self.assertIn("位置判定", mirror.evidence)

    def test_symmetric_o_reference_is_unconfirmed(self):
        with tempfile.TemporaryDirectory() as td:
            path = _o_build(td)
            details, _result = self._details(path, _o_reference())
        self.assertEqual(details[CHECK_NAMES["text_break"]].verdict, "pass")
        self.assertEqual(details[CHECK_NAMES["mirror"]].verdict, "error")


class TestUniformGridIsNotText(unittest.TestCase):
    """均匀孔阵不能因节距变化或位置变化被当作点阵字。"""

    def setUp(self):
        service._result_cache.clear()

    @staticmethod
    def _grid(td, sx, sy, x0=20.0, y0=146.0, cols=10, rows=5):
        def build(doc):
            msp = doc.modelspace()
            msp.add_lwpolyline([(0, 0), (250, 0), (250, 150), (0, 150)], close=True)
            for i in range(cols):
                for j in range(rows):
                    msp.add_circle((x0 + i * sx, y0 + j * sy), 0.2)
        return make_dxf_doc(td, "M-cb-.dxf", build)

    @staticmethod
    def _text(path):
        result = check_items([("M", "A0", path, "jg", [])], False, None, None)[0]
        return {c.name: c for c in result.checks}[CHECK_NAMES["text_break"]]

    def test_top_uniform_grids_with_three_pitches_fail(self):
        for sx, sy in ((0.5, 0.5), (1.2, 0.5), (1.2, 0.7)):
            with self.subTest(sx=sx, sy=sy), tempfile.TemporaryDirectory() as td:
                # 10 列 × 5 行共 50 个孔，全部在顶部 6mm 带内
                path = self._grid(td, sx, sy, x0=20.0, y0=146.0)
                self.assertEqual(self._text(path).verdict, "fail")

    def test_translated_top_grid_fails(self):
        with tempfile.TemporaryDirectory() as td:
            path = self._grid(td, 1.2, 0.7, x0=60.0, y0=146.0)
            self.assertEqual(self._text(path).verdict, "fail")

    def test_rotated_side_grid_fails(self):
        with tempfile.TemporaryDirectory() as td:
            # 竖排孔阵：x 步 0.7、y 步 1.2，靠板左边，高 22.8mm 满足字带长度
            path = self._grid(td, 0.7, 1.2, x0=2.0, y0=30.0, cols=5, rows=20)
            self.assertEqual(self._text(path).verdict, "fail")


def _rotated_grid_build(td, angle_deg, side=False):
    def build(doc):
        msp = doc.modelspace()
        msp.add_lwpolyline([(0, 0), (250, 0), (250, 150), (0, 150)], close=True)
        th = math.radians(angle_deg)
        c, s = math.cos(th), math.sin(th)
        for i in range(10):
            for j in range(5):
                lx, ly = 1.2 * i, 0.5 * j
                if side:
                    rx, ry = -ly, lx
                    rx, ry = rx * c - ry * s, rx * s + ry * c
                    x, y = 2 + rx, 30 + ry
                else:
                    x, y = 20 + lx * c - ly * s, 146 + lx * s + ly * c
                msp.add_circle((x, y), 0.2)
    return make_dxf_doc(td, "M-cb-.dxf", build)


def _rotated_glyph_build(td, angle_deg=1.0):
    def build(doc):
        msp = doc.modelspace()
        msp.add_lwpolyline([(0, 0), (60, 0), (60, 120), (0, 120)], close=True)
        th = math.radians(angle_deg)
        c, s = math.cos(th), math.sin(th)
        for i in range(4):
            for x, y in _transform(REF_GLYPH, 10 + i * 6.5, 115):
                msp.add_circle((x * c - y * s, x * s + y * c), 0.2)
    return make_dxf_doc(td, "M-cb-.dxf", build)


class TestRotatedGrids(unittest.TestCase):
    """轻微旋转的规则孔阵仍不能当作文字。"""

    def setUp(self):
        service._result_cache.clear()

    @staticmethod
    def _text(path):
        result = check_items([("M", "A0", path, "jg", [])], False, None, None)[0]
        return {c.name: c for c in result.checks}[CHECK_NAMES["text_break"]]

    def test_slightly_rotated_grids_fail(self):
        for angle in (0.0, 1.0, -1.0, 2.0):
            with self.subTest(angle=angle), tempfile.TemporaryDirectory() as td:
                detail = self._text(_rotated_grid_build(td, angle))
                self.assertEqual(detail.verdict, "fail")
                if angle != 0.0:
                    self.assertIn("没有字符结构", detail.evidence)

    def test_rotated_side_grid_fails(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(self._text(_rotated_grid_build(td, 1.0, side=True)).verdict, "fail")

    def test_rotated_asymmetric_glyph_still_passes(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(self._text(_rotated_glyph_build(td, 1.0)).verdict, "pass")


if __name__ == "__main__":
    unittest.main()

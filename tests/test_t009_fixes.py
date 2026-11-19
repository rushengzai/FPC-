"""T009 回归：侧边点阵字带与字形镜像证据。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core import checks, service
from core.models import CHECK_NAMES
from core.service import check_items
from helpers import make_dxf_doc

SAMPLE = Path(r"C:/Users/Administrator/Desktop/cb.dxf")

# 非对称 L 形字符点阵（8 个 0.2mm 小圆），用于字形朝向判定。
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


def _build(td, correct=True, shift_x=0.0, with_reference=True, holes_only=False):
    def build(doc):
        msp = doc.modelspace()
        msp.add_lwpolyline([(shift_x, 0), (shift_x + 60, 0),
                            (shift_x + 60, 120), (shift_x, 120)], close=True)
        if holes_only:
            # 规则排列的板边工艺孔：没有字符结构，不能当打散文字
            for i in range(30):
                msp.add_circle((shift_x + 10, 20 + i * 4), 0.2)
            return
        if with_reference:
            for i in range(4):
                for x, y in _transform(REF_GLYPH, shift_x + 10 + i * 6, 115):
                    msp.add_circle((x, y), 0.2)
        for i in range(4):
            for x, y in _transform(REF_GLYPH, shift_x + 3, 50 - i * 6,
                                   mirror=correct, rotate=True):
                msp.add_circle((x, y), 0.2)
    return make_dxf_doc(td, "M-cb-.dxf", build)


class TestGlyphMirror(unittest.TestCase):
    def setUp(self):
        service._result_cache.clear()

    @staticmethod
    def _details(path):
        result = check_items([("M", "A0", path, "jg", [])], connector_mode=False)[0]
        return {c.name: c for c in result.checks}

    def test_correct_mirrored_glyph_passes_in_x_positive(self):
        with tempfile.TemporaryDirectory() as td:
            path = _build(td, correct=True, shift_x=100.0)
            detail = self._details(path)[CHECK_NAMES["mirror"]]
        self.assertEqual(detail.verdict, "pass")
        self.assertIn("字形已镜像", detail.evidence)
        self.assertIn("X 正区", detail.evidence)

    def test_wrong_orientation_fails(self):
        with tempfile.TemporaryDirectory() as td:
            path = _build(td, correct=False, shift_x=100.0)
            detail = self._details(path)[CHECK_NAMES["mirror"]]
        self.assertEqual(detail.verdict, "fail")

    def test_missing_reference_is_unconfirmed(self):
        with tempfile.TemporaryDirectory() as td:
            path = _build(td, with_reference=False)
            detail = self._details(path)[CHECK_NAMES["mirror"]]
        self.assertEqual(detail.verdict, "error")
        self.assertIn("参考字形", detail.evidence)

    def test_cloud_reflected_is_translation_and_rotation_invariant(self):
        ref = REF_GLYPH
        mirrored_rotated = [(-y, x) for x, y in [(-x, y) for x, y in ref]]
        rotated_only = [(-y, x) for x, y in ref]
        shifted = [(x + 120.0, y + 40.0) for x, y in mirrored_rotated]

        self.assertTrue(checks._cloud_reflected(ref, mirrored_rotated))
        self.assertTrue(checks._cloud_reflected(ref, shifted))
        self.assertFalse(checks._cloud_reflected(ref, rotated_only))

    def test_side_band_text_break_passes(self):
        with tempfile.TemporaryDirectory() as td:
            path = _build(td, correct=True)
            detail = self._details(path)[CHECK_NAMES["text_break"]]
        self.assertEqual(detail.verdict, "pass")
        self.assertIn("空心小圆", detail.evidence)

    def test_regular_holes_do_not_pass_text_break(self):
        with tempfile.TemporaryDirectory() as td:
            path = _build(td, holes_only=True)
            detail = self._details(path)[CHECK_NAMES["text_break"]]
        self.assertEqual(detail.verdict, "fail")


class TestRealSample(unittest.TestCase):
    def setUp(self):
        service._result_cache.clear()

    @unittest.skipUnless(SAMPLE.exists(), "样本 cb.dxf 不存在")
    def test_sample_text_break_and_mirror_evidence(self):
        result = check_items([("2S43195A0", "A0", SAMPLE, "jg", [])],
                             connector_mode=False)[0]
        details = {c.name: c for c in result.checks}

        text_break = details[CHECK_NAMES["text_break"]]
        self.assertEqual(text_break.verdict, "pass")
        self.assertIn("左侧竖排", text_break.evidence)
        self.assertIn("199", text_break.evidence)

        mirror = details[CHECK_NAMES["mirror"]]
        self.assertEqual(mirror.verdict, "error")
        self.assertIn("参考字形", mirror.evidence)


if __name__ == "__main__":
    unittest.main()

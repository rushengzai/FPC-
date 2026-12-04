"""验证顶层和底层料号点阵字与配对参考的镜像关系。"""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

import ezdxf

from core import service
from core.models import CHECK_NAMES
from core.service import check_items


BASE = Path(r"C:/Users/Administrator/Desktop/测试")
CB_42837 = BASE / "2S42837A0-S-cb.dxf"
CT_42837 = BASE / "2S42837A0-S-ct.dxf"
YM2 = BASE / "2S42837A0-S-ym-2.dxf"
YM1 = BASE / "2S42837A0-S-ym-1.dxf"


def _reflect_band(src: Path, dst: Path) -> Path:
    doc = ezdxf.readfile(str(src))
    xs = [float(e.dxf.center.x) for e in doc.modelspace()
          if e.dxftype() == "CIRCLE" and 0.15 <= float(e.dxf.radius) <= 0.22]
    x0 = (min(xs) + max(xs)) / 2
    for e in doc.modelspace():
        if e.dxftype() != "CIRCLE":
            continue
        try:
            if 0.15 <= float(e.dxf.radius) <= 0.22:
                c = e.dxf.center
                e.dxf.center = (2 * x0 - c.x, c.y, c.z)
        except Exception:
            pass
    doc.saveas(str(dst))
    return dst


def _detail(path: Path):
    service._result_cache.clear()
    service._pair_ref_cache.clear()
    result = check_items([("2S42837A0-S", "A0", path, "jg", [])], False, None, None)[0]
    return result, {c.name: c for c in result.checks}


class TestBottomPairReference(unittest.TestCase):
    @unittest.skipUnless(CB_42837.exists() and CT_42837.exists(), "42837 样本不存在")
    def test_cb_and_ym2_pass_with_pair_reference(self):
        for path, marker in ((CB_42837, "190"), (YM2, "206")):
            with self.subTest(path=path.name):
                _result, details = _detail(path)
                self.assertEqual(details[CHECK_NAMES["mirror"]].verdict, "pass")
                self.assertIn("字形已镜像", details[CHECK_NAMES["mirror"]].evidence)
                self.assertEqual(details[CHECK_NAMES["text_break"]].verdict, "pass")
                self.assertIn(marker, details[CHECK_NAMES["text_break"]].evidence)

    @unittest.skipUnless(CB_42837.exists() and CT_42837.exists(), "42837 样本不存在")
    def test_reflected_band_fails_mirror_but_keeps_text(self):
        with tempfile.TemporaryDirectory() as td:
            shutil.copy(CT_42837, Path(td) / "M-ct.dxf")
            path = _reflect_band(CB_42837, Path(td) / "M-cb.dxf")
            _result, details = _detail(path)
        self.assertEqual(details[CHECK_NAMES["mirror"]].verdict, "fail")
        self.assertIn("未镜像", details[CHECK_NAMES["mirror"]].evidence)
        self.assertEqual(details[CHECK_NAMES["text_break"]].verdict, "pass")


CT_42988 = BASE / "4S42988A0 CT.dxf"
CB_42988 = BASE / "4S42988A0 CB.dxf"


def _transform_band(src: Path, dst: Path, mode: str) -> Path:
    doc = ezdxf.readfile(str(src))
    xs = [float(e.dxf.center.x) for e in doc.modelspace()
          if e.dxftype() == "CIRCLE" and 0.15 <= float(e.dxf.radius) <= 0.22]
    ys = [float(e.dxf.center.y) for e in doc.modelspace()
          if e.dxftype() == "CIRCLE" and 0.15 <= float(e.dxf.radius) <= 0.22]
    cx = (min(xs) + max(xs)) / 2
    cy = (min(ys) + max(ys)) / 2
    for e in doc.modelspace():
        if e.dxftype() != "CIRCLE":
            continue
        try:
            if 0.15 <= float(e.dxf.radius) <= 0.22:
                c = e.dxf.center
                if mode == "reflect":
                    e.dxf.center = (2 * cx - c.x, c.y, c.z)
                else:  # rotate 180
                    e.dxf.center = (2 * cx - c.x, 2 * cy - c.y, c.z)
        except Exception:
            pass
    doc.saveas(str(dst))
    return dst


def _scan(path: Path):
    service._result_cache.clear()
    service._pair_ref_cache.clear()
    result = check_items([("4S42988A0", "A0", path, "jg", [])], False, None, None)[0]
    return result, {c.name: c for c in result.checks}


class TestTopGlyphOrientation(unittest.TestCase):
    @unittest.skipUnless(CT_42988.exists() and CB_42988.exists(), "42988 样本不存在")
    def test_ct_and_cb_pass(self):
        for path, key in ((CT_42988, "ct_mirror"), (CB_42988, "mirror")):
            with self.subTest(path=path.name):
                result, details = _scan(path)
                self.assertEqual(result.status, "ok")
                self.assertEqual(details[CHECK_NAMES[key]].verdict, "pass")
                self.assertIn("字形已镜像", details[CHECK_NAMES[key]].evidence)
                self.assertEqual(details[CHECK_NAMES["text_break"]].verdict, "pass")

    @unittest.skipUnless(CT_42988.exists() and CB_42988.exists(), "42988 样本不存在")
    def test_reflected_ct_band_fails(self):
        with tempfile.TemporaryDirectory() as td:
            shutil.copy(CB_42988, Path(td) / "M-cb.dxf")
            path = _transform_band(CT_42988, Path(td) / "M-ct.dxf", "reflect")
            _result, details = _scan(path)
        self.assertEqual(details[CHECK_NAMES["ct_mirror"]].verdict, "fail")
        self.assertEqual(details[CHECK_NAMES["text_break"]].verdict, "pass")

    @unittest.skipUnless(CT_42988.exists() and CB_42988.exists(), "42988 样本不存在")
    def test_rotate_180_is_not_treated_as_reflection(self):
        with tempfile.TemporaryDirectory() as td:
            shutil.copy(CB_42988, Path(td) / "M-cb.dxf")
            path = _transform_band(CT_42988, Path(td) / "M-ct.dxf", "rotate")
            _result, details = _scan(path)
        self.assertNotEqual(details[CHECK_NAMES["ct_mirror"]].verdict, "fail")
        self.assertEqual(details[CHECK_NAMES["text_break"]].verdict, "pass")


if __name__ == "__main__":
    unittest.main()

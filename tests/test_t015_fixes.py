"""T015 回归：顶层竖排料号字按字形方向判定，而不是按字带位置。"""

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
CT = BASE / "4S42988A0 CT.dxf"
CB = BASE / "4S42988A0 CB.dxf"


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
    @unittest.skipUnless(CT.exists() and CB.exists(), "42988 样本不存在")
    def test_ct_and_cb_pass(self):
        for path, key in ((CT, "ct_mirror"), (CB, "mirror")):
            with self.subTest(path=path.name):
                result, details = _scan(path)
                self.assertEqual(result.status, "ok")
                self.assertEqual(details[CHECK_NAMES[key]].verdict, "pass")
                self.assertIn("字形已镜像", details[CHECK_NAMES[key]].evidence)
                self.assertEqual(details[CHECK_NAMES["text_break"]].verdict, "pass")

    @unittest.skipUnless(CT.exists() and CB.exists(), "42988 样本不存在")
    def test_reflected_ct_band_fails(self):
        with tempfile.TemporaryDirectory() as td:
            shutil.copy(CB, Path(td) / "M-cb.dxf")
            path = _transform_band(CT, Path(td) / "M-ct.dxf", "reflect")
            _result, details = _scan(path)
        self.assertEqual(details[CHECK_NAMES["ct_mirror"]].verdict, "fail")
        self.assertEqual(details[CHECK_NAMES["text_break"]].verdict, "pass")

    @unittest.skipUnless(CT.exists() and CB.exists(), "42988 样本不存在")
    def test_rotate_180_is_not_treated_as_reflection(self):
        with tempfile.TemporaryDirectory() as td:
            shutil.copy(CB, Path(td) / "M-cb.dxf")
            path = _transform_band(CT, Path(td) / "M-ct.dxf", "rotate")
            _result, details = _scan(path)
        self.assertNotEqual(details[CHECK_NAMES["ct_mirror"]].verdict, "fail")
        self.assertEqual(details[CHECK_NAMES["text_break"]].verdict, "pass")


if __name__ == "__main__":
    unittest.main()

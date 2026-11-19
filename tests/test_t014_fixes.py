"""T014 回归：底层料号点阵字借助同料号顶层参考判定镜像方向。"""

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
CB = BASE / "2S42837A0-S-cb.dxf"
CT = BASE / "2S42837A0-S-ct.dxf"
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
    @unittest.skipUnless(CB.exists() and CT.exists(), "42837 样本不存在")
    def test_cb_and_ym2_pass_with_pair_reference(self):
        for path, marker in ((CB, "190"), (YM2, "206")):
            with self.subTest(path=path.name):
                result, details = _detail(path)
                self.assertEqual(result.status, "ok")
                self.assertEqual(details[CHECK_NAMES["mirror"]].verdict, "pass")
                self.assertIn("字形已镜像", details[CHECK_NAMES["mirror"]].evidence)
                self.assertEqual(details[CHECK_NAMES["text_break"]].verdict, "pass")
                self.assertIn(marker, details[CHECK_NAMES["text_break"]].evidence)

    @unittest.skipUnless(CB.exists() and CT.exists(), "42837 样本不存在")
    def test_reflected_band_fails_mirror_but_keeps_text(self):
        with tempfile.TemporaryDirectory() as td:
            shutil.copy(CT, Path(td) / "M-ct.dxf")
            path = _reflect_band(CB, Path(td) / "M-cb.dxf")
            _result, details = _detail(path)
        self.assertEqual(details[CHECK_NAMES["mirror"]].verdict, "fail")
        self.assertIn("未镜像", details[CHECK_NAMES["mirror"]].evidence)
        self.assertEqual(details[CHECK_NAMES["text_break"]].verdict, "pass")


if __name__ == "__main__":
    unittest.main()

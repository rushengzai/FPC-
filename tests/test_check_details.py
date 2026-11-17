"""检查项明细四态（pass / fail / error / skip）回归。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import ezdxf

from core.service import check_items


def _make_dxf(path: Path, negative: bool = False, text_side: str = "right") -> None:
    doc = ezdxf.new()
    msp = doc.modelspace()
    if negative:
        msp.add_lwpolyline([(-240, 0), (-10, 0), (-10, 200)])
        msp.add_circle((-240, 50), 0.5)
        msp.add_circle((-10, 50), 0.5)
        tx = -200 if text_side == "left" else -60
    else:
        msp.add_lwpolyline([(10, 0), (240, 0), (240, 200)])
        msp.add_circle((10, 50), 0.5)
        msp.add_circle((240, 50), 0.5)
        tx = 200 if text_side == "right" else 60
    msp.add_circle((tx, 100), 0.2)
    doc.saveas(path)


def _run(path: Path, connector: bool = False):
    return check_items([("M", "A0", path, "jg", [])], connector_mode=connector, preview_dir=None)[0]


class TestCheckDetails(unittest.TestCase):
    def test_normal_dxf_details(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "M-ct-n.dxf"
            _make_dxf(p)
            res = _run(p)
            by_name = {c.name: c for c in res.checks}
            self.assertEqual(by_name["实心检查"].verdict, "pass")
            self.assertEqual(by_name["整板检查"].verdict, "pass")
            self.assertIn("宽度", by_name["整板检查"].evidence)
            self.assertEqual(by_name["底层镜像"].verdict, "skip")
            self.assertIn("非底层文件", by_name["底层镜像"].reason)
            self.assertEqual(by_name["CT 镜像"].verdict, "pass")
            self.assertEqual(by_name["连接位检查"].verdict, "skip")
            self.assertIn("单 PCS 出货模式", by_name["连接位检查"].reason)

    def test_bottom_file_mirror_evidence(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "M-cb-.dxf"
            _make_dxf(p, negative=True, text_side="left")
            res = _run(p)
            by_name = {c.name: c for c in res.checks}
            self.assertEqual(by_name["底层镜像"].verdict, "pass")
            self.assertIn("位置判定正常", by_name["底层镜像"].evidence)
            self.assertEqual(by_name["CT 镜像"].verdict, "skip")

    def test_parse_failure_no_pass(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "M-ct-bad.dxf"
            p.write_text("not a dxf", encoding="utf-8")
            res = _run(p)
            self.assertEqual(res.status, "error")
            self.assertEqual(res.checks[0].name, "文件解析")
            self.assertEqual(res.checks[0].verdict, "error")
            self.assertFalse(any(c.verdict == "pass" for c in res.checks))
            self.assertTrue(all(c.verdict in ("error", "skip") for c in res.checks))

    def test_single_pcs_mode_connector_skip(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "M-gko2-.dxf"
            _make_dxf(p)
            res = _run(p, connector=False)
            by_name = {c.name: c for c in res.checks}
            self.assertEqual(by_name["连接位检查"].verdict, "skip")
            self.assertIn("单 PCS 出货模式", by_name["连接位检查"].reason)

    def test_bad_detail_has_evidence(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "M-ct-single.dxf"
            doc = ezdxf.new()
            msp = doc.modelspace()
            msp.add_lwpolyline([(0, 0), (60, 0), (60, 100)])
            msp.add_circle((5, 50), 0.5)
            msp.add_circle((50, 80), 0.2)
            doc.saveas(p)
            res = _run(p)
            by_name = {c.name: c for c in res.checks}
            for item in res.checks:
                if item.verdict == "fail":
                    self.assertTrue(item.evidence)
            self.assertEqual(by_name["整板检查"].verdict, "fail")


if __name__ == "__main__":
    unittest.main()

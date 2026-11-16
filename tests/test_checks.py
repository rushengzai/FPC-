from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import ezdxf

from core import checks
from core.render import render_dxf
from core.service import check_items

# 真实样例（存在时才跑连接位测试）
GKO2 = Path(r"C:\Users\Administrator\Desktop\2S43142A0-S\A0\JG\2S43142A0-S-gko2-.dxf")


def _make_dxf(td, name, build):
    doc = ezdxf.new()
    build(doc.modelspace())
    p = Path(td) / name
    doc.saveas(p)
    return p


def _write_excellon(path, holes):
    """写一个最小可解析的 Excellon 钻孔文件（公制 3:3，坐标 mm）。"""
    lines = ["M48", "METRIC,TZ", ";FILE_FORMAT=3:3", "T1C0.300", "%", "T1"]
    lines.extend(f"X{x:.3f}Y{y:.3f}" for x, y in holes)
    lines.append("M30")
    path.write_text("\n".join(lines) + "\n", encoding="ascii")
    return path


class TestChecks(unittest.TestCase):
    def _make_dxf(self, td, name, build):
        return _make_dxf(td, name, build)

    def test_solid_ok(self):
        with tempfile.TemporaryDirectory() as td:
            p = self._make_dxf(td, "a.dxf",
                               lambda msp: msp.add_lwpolyline([(0, 0), (100, 0), (100, 100), (0, 100)], close=True))
            self.assertEqual(checks.check_solid(p), [])

    def test_solid_bad(self):
        with tempfile.TemporaryDirectory() as td:
            p = self._make_dxf(td, "b.dxf", lambda msp: msp.add_solid([(0, 0), (1, 0), (0, 1), (1, 1)]))
            issues = checks.check_solid(p)
            self.assertTrue(any(i.rule == "solid" for i in issues))

    def test_mirror_ok(self):
        with tempfile.TemporaryDirectory() as td:
            p = self._make_dxf(td, "m.dxf",
                               lambda msp: msp.add_lwpolyline([(-100, 0), (-1, 0), (-1, 100)]))
            self.assertEqual(checks.check_mirror(p), [])

    def test_mirror_bad(self):
        with tempfile.TemporaryDirectory() as td:
            p = self._make_dxf(td, "m2.dxf",
                               lambda msp: msp.add_lwpolyline([(1, 0), (100, 0), (100, 100)]))
            issues = checks.check_mirror(p)
            self.assertTrue(any(i.rule == "mirror" for i in issues))

    def test_board_ok(self):
        with tempfile.TemporaryDirectory() as td:
            p = self._make_dxf(td, "w.dxf",
                               lambda msp: msp.add_lwpolyline([(0, 0), (245, 0), (245, 100)]))
            self.assertEqual(checks.check_board_dxf(p), [])

    def test_board_bad(self):
        with tempfile.TemporaryDirectory() as td:
            p = self._make_dxf(td, "w2.dxf",
                               lambda msp: msp.add_lwpolyline([(0, 0), (29, 0), (29, 18)]))
            issues = checks.check_board_dxf(p)
            self.assertTrue(any(i.rule == "board" for i in issues))

    def test_ct_mirror_ok(self):
        with tempfile.TemporaryDirectory() as td:
            p = self._make_dxf(td, "ct.dxf",
                               lambda msp: msp.add_lwpolyline([(1, 0), (100, 0), (100, 100), (1, 1)]))
            self.assertEqual(checks.check_ct_mirror(p), [])

    def test_ct_mirror_bad(self):
        with tempfile.TemporaryDirectory() as td:
            p = self._make_dxf(td, "ct2.dxf",
                               lambda msp: msp.add_lwpolyline([(-100, 0), (-1, 0), (-1, 100), (-100, 1)]))
            issues = checks.check_ct_mirror(p)
            self.assertTrue(any(i.rule == "ct_mirror" for i in issues))
            self.assertIn("0 的左侧", issues[0].message)

    @unittest.skipUnless(GKO2.exists(), "gko2 样例不存在")
    def test_connector_ok(self):
        self.assertEqual(checks.check_connector(GKO2), [])


class TestDocReuse(unittest.TestCase):
    def test_solid_from_doc_matches_public(self):
        with tempfile.TemporaryDirectory() as td:
            p = _make_dxf(td, "s.dxf",
                          lambda msp: msp.add_solid([(0, 0), (1, 0), (0, 1), (1, 1)]))
            doc, error = checks.load_dxf(p)
            self.assertIsNone(error)
            self.assertEqual(checks._solid_from_doc(doc), checks.check_solid(p))

    def test_load_dxf_failure_keeps_message(self):
        with tempfile.TemporaryDirectory() as td:
            missing = Path(td) / "nope.dxf"
            issues = checks.check_solid(missing)
            self.assertEqual(len(issues), 1)
            self.assertTrue(issues[0].message.startswith("无法解析 DXF："))
            self.assertEqual(checks._solid_from_doc(None, RuntimeError("boom"))[0].message,
                             "无法解析 DXF：boom")

    def test_check_items_reads_each_dxf_once(self):
        with tempfile.TemporaryDirectory() as td:
            p1 = _make_dxf(td, "m-cb-.dxf",
                           lambda msp: msp.add_lwpolyline([(-100, 0), (-1, 0), (-1, 100)]))
            p2 = _make_dxf(td, "m-ct-.dxf",
                           lambda msp: msp.add_lwpolyline([(1, 0), (100, 0), (100, 100)]))
            p3 = _make_dxf(td, "m.dxf",
                           lambda msp: msp.add_lwpolyline([(0, 0), (245, 0), (245, 100)]))
            calls = []
            real = checks._read_dxf

            def counting(path):
                calls.append(path)
                return real(path)

            items = [("M", "A0", p, "jg", []) for p in (p1, p2, p3)]
            with mock.patch.object(checks, "_read_dxf", counting):
                results = check_items(items)
            self.assertEqual(len(results), 3)
            self.assertEqual(len(calls), 3)

    def test_render_dxf_accepts_parsed_doc(self):
        with tempfile.TemporaryDirectory() as td:
            p = _make_dxf(td, "r.dxf",
                          lambda msp: msp.add_lwpolyline([(0, 0), (10, 0), (10, 10)], close=True))
            doc = ezdxf.readfile(str(p))
            out = Path(td) / "r.png"
            self.assertEqual(render_dxf(p, [], out, doc=doc), out)
            self.assertTrue(out.exists())


class TestCtCombined(unittest.TestCase):
    def _make(self, td, name, line_pts, text_xs, shape_xs):
        doc = ezdxf.new()
        msp = doc.modelspace()
        msp.add_lwpolyline(line_pts)
        for x in shape_xs:
            msp.add_circle((x, 50), 0.5)
        for x in text_xs:
            msp.add_circle((x, 100), 0.2)
        p = Path(td) / name
        doc.saveas(p)
        return p

    def test_ct_ok(self):
        from core.service import check_items

        with tempfile.TemporaryDirectory() as td:
            p = self._make(td, "ct.dxf", [(10, 0), (240, 0), (240, 200)], [200, 205, 210], [10, 240])
            r = check_items([("M", "A0", p, "jg", [])], False, None)[0]
            self.assertEqual(r.status, "ok")

    def test_ct_text_mirror_only(self):
        from core.service import check_items

        with tempfile.TemporaryDirectory() as td:
            p = self._make(td, "ct.dxf", [(10, 0), (240, 0), (240, 200)], [60, 65, 70], [10, 240])
            r = check_items([("M", "A0", p, "jg", [])], False, None)[0]
            self.assertEqual(r.status, "bad")
            self.assertIn("文字判定", r.issues[0].message)
            self.assertIn("位置判定正常", r.issues[0].message)

    def test_ct_both_mirror(self):
        from core.service import check_items

        with tempfile.TemporaryDirectory() as td:
            p = self._make(td, "ct.dxf", [(-240, 0), (-10, 0), (-10, 200)], [-200, -195, -190], [-240, -10])
            r = check_items([("M", "A0", p, "jg", [])], False, None)[0]
            self.assertEqual(r.status, "bad")
            self.assertIn("均判定为镜像", r.issues[0].message)


class TestBottomCombined(unittest.TestCase):
    """底层（cb / ym-2）镜像两条口径：位置 + 文字。"""

    def _make(self, td, name, line_pts, text_xs, shape_xs):
        doc = ezdxf.new()
        msp = doc.modelspace()
        msp.add_lwpolyline(line_pts)
        for x in shape_xs:
            msp.add_circle((x, 50), 0.5)
        for x in text_xs:
            msp.add_circle((x, 100), 0.2)
        p = Path(td) / name
        doc.saveas(p)
        return p

    def test_bottom_ok(self):
        from core.service import check_items

        with tempfile.TemporaryDirectory() as td:
            p = self._make(td, "m-cb-.dxf", [(-240, 0), (-10, 0), (-10, 200)],
                           [-200, -205, -210], [-240, -10])
            r = check_items([("M", "A0", p, "jg", [])], False, None)[0]
            self.assertEqual(r.status, "ok", [i.message for i in r.issues])

    def test_bottom_not_mirrored(self):
        from core.service import check_items

        with tempfile.TemporaryDirectory() as td:
            p = self._make(td, "m-cb-.dxf", [(10, 0), (240, 0), (240, 200)],
                           [200, 205, 210], [10, 240])
            r = check_items([("M", "A0", p, "jg", [])], False, None)[0]
            self.assertEqual(r.status, "bad")
            self.assertIn("两条口径均判定为未镜像", r.issues[0].message)

    def test_bottom_pos_ok_but_text_right(self):
        from core.service import check_items

        with tempfile.TemporaryDirectory() as td:
            p = self._make(td, "m-ym-2-.dxf", [(-240, 0), (-10, 0), (-10, 200)],
                           [-60, -65, -70], [-240, -10])
            r = check_items([("M", "A0", p, "jg", [])], False, None)[0]
            self.assertEqual(r.status, "bad")
            self.assertIn("位置判定正常", r.issues[0].message)
            self.assertIn("文字判定", r.issues[0].message)

    def test_bottom_without_text_circles_ok(self):
        from core.service import check_items

        with tempfile.TemporaryDirectory() as td:
            p = _make_dxf(td, "m-ym-2-.dxf",
                          lambda msp: msp.add_lwpolyline([(-240, 0), (-10, 0), (-10, 200)]))
            r = check_items([("M", "A0", p, "jg", [])], False, None)[0]
            self.assertEqual(r.status, "ok", [i.message for i in r.issues])


class TestEmptyAndFailure(unittest.TestCase):
    def test_empty_dir_returns_empty(self):
        from core.service import scan_and_check

        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(scan_and_check(td), [])


class TestDrillHoleCompare(unittest.TestCase):
    """方案 A：比例钻带逐孔坐标比对。"""

    def _pair(self, td, base_holes, ratio_holes):
        drl = Path(td) / "DRL"
        (drl / "一比一").mkdir(parents=True)
        base = _write_excellon(drl / "一比一" / "LOT F01.DRL", base_holes)
        ratio = _write_excellon(drl / "LOT F01X+1.0Y+3.0.DRL", ratio_holes)
        return base, ratio

    @staticmethod
    def _scaled(holes):
        return [(round(x * 1.0001, 3), round(y * 1.0003, 3)) for x, y in holes]

    def test_1to1_x_span_kept(self):
        with tempfile.TemporaryDirectory() as td:
            drl = Path(td) / "DRL"
            drl.mkdir()
            good = _write_excellon(drl / "LOT F01.DRL", [(2.0, 10.0), (246.0, 20.0)])
            self.assertEqual(checks.check_drill(good, [good]), [])
            bad = _write_excellon(drl / "LOT F02.DRL", [(10.0, 10.0), (240.0, 20.0)])
            issues = checks.check_drill(bad, [bad])
            self.assertTrue(any(i.rule == "ratio" for i in issues))

    def test_ratio_holes_match_ok(self):
        with tempfile.TemporaryDirectory() as td:
            base_holes = [(10.0, 20.0), (30.0, 40.0), (50.0, 60.0)]
            base, ratio = self._pair(td, base_holes, self._scaled(base_holes))
            self.assertEqual(checks.check_drill(ratio, [ratio, base]), [])

    def test_ratio_holes_reordered_ok(self):
        with tempfile.TemporaryDirectory() as td:
            base_holes = [(10.0, 20.0), (30.0, 40.0), (50.0, 60.0)]
            ratio_holes = list(reversed(self._scaled(base_holes)))
            base, ratio = self._pair(td, base_holes, ratio_holes)
            self.assertEqual(checks.check_drill(ratio, [ratio, base]), [])

    def test_ratio_hole_offset_fails(self):
        with tempfile.TemporaryDirectory() as td:
            base_holes = [(10.0, 20.0), (30.0, 40.0), (50.0, 60.0), (70.0, 80.0)]
            ratio_holes = self._scaled(base_holes)
            ratio_holes[2] = (ratio_holes[2][0] + 0.05, ratio_holes[2][1])
            base, ratio = self._pair(td, base_holes, ratio_holes)
            issues = checks.check_drill(ratio, [ratio, base])
            self.assertEqual(len(issues), 1)
            self.assertEqual(issues[0].rule, "ratio")
            self.assertIn("逐孔", issues[0].message)
            self.assertIn("0.05", issues[0].message)

    def test_ratio_hole_count_mismatch_requires_confirmation(self):
        with tempfile.TemporaryDirectory() as td:
            base_holes = [(10.0, 20.0), (30.0, 40.0), (50.0, 60.0)]
            base, ratio = self._pair(td, base_holes, self._scaled(base_holes)[:2])
            issues = checks.check_drill(ratio, [ratio, base])
            self.assertEqual(issues[0].rule, "error")
            self.assertIn("无法判定", issues[0].message)
            self.assertIn("孔数不一致", issues[0].message)

    def test_ratio_missing_base_requires_confirmation(self):
        with tempfile.TemporaryDirectory() as td:
            drl = Path(td) / "DRL"
            drl.mkdir()
            ratio = _write_excellon(drl / "LOT F01X+1.0Y+3.0.DRL",
                                    self._scaled([(10.0, 20.0)]))
            issues = checks.check_drill(ratio, [ratio])
            self.assertEqual(issues[0].rule, "error")
            self.assertIn("找不到同料号", issues[0].message)

    def test_ratio_unsupported_object_reports_diagnostic(self):
        with tempfile.TemporaryDirectory() as td:
            drl = Path(td) / "DRL"
            drl.mkdir()
            ratio = drl / "LOT F01X+1.0Y+3.0.DRL"
            fake = (tuple([(10.0, 20.0)]), (9.85, 19.85, 10.15, 20.15),
                    (("Line", 2),))
            with mock.patch.object(checks, "_drill_scan", return_value=fake):
                issues = checks.check_drill(ratio, [ratio])
            self.assertEqual(issues[0].rule, "error")
            self.assertIn("无法提取孔位坐标", issues[0].message)
            self.assertIn("Line×2", issues[0].message)


if __name__ == "__main__":
    unittest.main()

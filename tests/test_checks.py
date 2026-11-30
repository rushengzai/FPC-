from __future__ import annotations

import math
import random
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

import ezdxf

from core import checks
from core.render import render_dxf
from core.service import check_items
from helpers import make_dxf, make_dxf_doc

# 真实样例（存在时才跑连接位测试）
GKO2 = Path(r"E:\资料库\2S43142A0-S\A0\JG\2S43142A0-S-gko2-.dxf")


def _write_excellon(path, holes):
    """写一个最小可解析的 Excellon 钻孔文件（公制 3:3，坐标 mm）。"""
    lines = ["M48", "METRIC,TZ", ";FILE_FORMAT=3:3", "T1C0.300", "%", "T1"]
    lines.extend(f"X{x:.3f}Y{y:.3f}" for x, y in holes)
    lines.append("M30")
    path.write_text("\n".join(lines) + "\n", encoding="ascii")
    return path


class TestChecks(unittest.TestCase):
    def test_solid_ok(self):
        with tempfile.TemporaryDirectory() as td:
            p = make_dxf(td, "a.dxf",
                         lambda msp: msp.add_lwpolyline([(0, 0), (100, 0), (100, 100), (0, 100)], close=True))
            self.assertEqual(checks.check_solid(p), [])

    def test_solid_bad(self):
        with tempfile.TemporaryDirectory() as td:
            p = make_dxf(td, "b.dxf", lambda msp: msp.add_solid([(0, 0), (1, 0), (0, 1), (1, 1)]))
            issues = checks.check_solid(p)
            self.assertTrue(any(i.rule == "solid" for i in issues))

    def test_mirror_ok(self):
        with tempfile.TemporaryDirectory() as td:
            p = make_dxf(td, "m.dxf",
                         lambda msp: msp.add_lwpolyline([(-100, 0), (-1, 0), (-1, 100)]))
            self.assertEqual(checks.check_mirror(p), [])

    def test_mirror_bad(self):
        with tempfile.TemporaryDirectory() as td:
            p = make_dxf(td, "m2.dxf",
                         lambda msp: msp.add_lwpolyline([(1, 0), (100, 0), (100, 100)]))
            issues = checks.check_mirror(p)
            self.assertTrue(any(i.rule == "mirror" for i in issues))

    def test_board_ok(self):
        with tempfile.TemporaryDirectory() as td:
            p = make_dxf(td, "w.dxf",
                         lambda msp: msp.add_lwpolyline([(0, 0), (245, 0), (245, 100)]))
            self.assertEqual(checks.check_board_dxf(p), [])

    def test_board_bad(self):
        with tempfile.TemporaryDirectory() as td:
            p = make_dxf(td, "w2.dxf",
                         lambda msp: msp.add_lwpolyline([(0, 0), (29, 0), (29, 18)]))
            issues = checks.check_board_dxf(p)
            self.assertTrue(any(i.rule == "board" for i in issues))

    def test_ct_mirror_ok(self):
        with tempfile.TemporaryDirectory() as td:
            p = make_dxf(td, "ct.dxf",
                         lambda msp: msp.add_lwpolyline([(1, 0), (100, 0), (100, 100), (1, 1)]))
            self.assertEqual(checks.check_ct_mirror(p), [])

    def test_ct_mirror_bad(self):
        with tempfile.TemporaryDirectory() as td:
            p = make_dxf(td, "ct2.dxf",
                         lambda msp: msp.add_lwpolyline([(-100, 0), (-1, 0), (-1, 100), (-100, 1)]))
            issues = checks.check_ct_mirror(p)
            self.assertTrue(any(i.rule == "ct_mirror" for i in issues))
            self.assertIn("0 的左侧", issues[0].message)

    @unittest.skipUnless(GKO2.exists(), "gko2 样例不存在")
    def test_connector_ok(self):
        self.assertEqual(checks.check_connector(GKO2), [])


class TestConnectorMarkUnits(unittest.TestCase):
    """P0-2：按 MARK 点识别连片单元，逐单元统计断口。"""

    def _make(self, td, a_segments, b_segments, extra_mark=False):
        doc = ezdxf.new()
        doc.layers.new("mk-")
        doc.layers.new("gko2-")
        msp = doc.modelspace()
        msp.add_circle((2.5, 0), 0.5, dxfattribs={"layer": "mk-"})
        msp.add_circle((37.5, 0), 0.5, dxfattribs={"layer": "mk-"})
        if extra_mark:
            msp.add_circle((55.0, 0), 0.5, dxfattribs={"layer": "mk-"})
        x = 5.0
        for _ in range(a_segments):
            msp.add_line((x, 5), (x + 4.65, 5), dxfattribs={"layer": "gko2-"})
            x += 5.0
        x = 40.0
        for _ in range(b_segments):
            msp.add_line((x, 5), (x + 4.65, 5), dxfattribs={"layer": "gko2-"})
            x += 5.0
        path = Path(td) / "M-gko2-.dxf"
        doc.saveas(path)
        return path

    def test_units_all_meet_minimum_ok(self):
        with tempfile.TemporaryDirectory() as td:
            p = self._make(td, 5, 5)  # 两个单元各 4 个断口
            self.assertEqual(checks.check_connector(p), [])

    def test_one_unit_below_minimum_fails(self):
        with tempfile.TemporaryDirectory() as td:
            p = self._make(td, 2, 2)  # 两个单元各只有 1 个断口，平均低于下限
            issues = checks.check_connector(p)
            self.assertTrue(issues)
            self.assertIn("连接位", issues[0].message)

    def test_second_mark_same_unit_merged(self):
        with tempfile.TemporaryDirectory() as td:
            p = self._make(td, 5, 5, extra_mark=True)  # 第三个 MARK 距 B 仅 20.5，应独立成簇但不影响判定
            issues = checks.check_connector(p)
            self.assertEqual(issues, [])


class TestDocReuse(unittest.TestCase):
    def test_solid_from_doc_matches_public(self):
        with tempfile.TemporaryDirectory() as td:
            p = make_dxf(td, "s.dxf",
                          lambda msp: msp.add_solid([(0, 0), (1, 0), (0, 1), (1, 1)]))
            doc, error = checks.load_dxf(p)
            self.assertIsNone(error)
            self.assertEqual(checks._solid_from_doc(doc)[0], checks.check_solid(p))

    def test_load_dxf_failure_keeps_message(self):
        with tempfile.TemporaryDirectory() as td:
            missing = Path(td) / "nope.dxf"
            issues = checks.check_solid(missing)
            self.assertEqual(len(issues), 1)
            self.assertTrue(issues[0].message.startswith("无法解析 DXF："))
            self.assertEqual(checks._solid_from_doc(None, RuntimeError("boom"))[0][0].message,
                             "无法解析 DXF：boom")

    def test_check_items_reads_each_dxf_once(self):
        with tempfile.TemporaryDirectory() as td:
            p1 = make_dxf(td, "m-cb-.dxf",
                           lambda msp: msp.add_lwpolyline([(-100, 0), (-1, 0), (-1, 100)]))
            p2 = make_dxf(td, "m-ct-.dxf",
                           lambda msp: msp.add_lwpolyline([(1, 0), (100, 0), (100, 100)]))
            p3 = make_dxf(td, "m.dxf",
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
            # cb 文件会为字形配对再读一次同料号的 ct；每个文件检查时仍只读一次
            counts = Counter(str(p) for p in calls)
            self.assertEqual(len(counts), 3)
            self.assertTrue(all(v <= 2 for v in counts.values()), counts)

    def test_render_dxf_accepts_parsed_doc(self):
        with tempfile.TemporaryDirectory() as td:
            p = make_dxf(td, "r.dxf",
                          lambda msp: msp.add_lwpolyline([(0, 0), (10, 0), (10, 10)], close=True))
            doc = ezdxf.readfile(str(p))
            out = Path(td) / "r.png"
            self.assertEqual(render_dxf(p, [], out, doc=doc), out)
            self.assertTrue(out.exists())
            self.assertTrue(out.with_suffix(".svg").exists())


class TestCtCombined(unittest.TestCase):
    def _make(self, td, name, line_pts, text_xs, shape_xs):
        doc = ezdxf.new()
        msp = doc.modelspace()
        msp.add_lwpolyline(line_pts)
        for x in shape_xs:
            msp.add_circle((x, 50), 0.5)
        for x in text_xs:
            msp.add_circle((x, 100), 0.2)
        # 文字打散检查上线后，ct/cb 夹具需要有顶部打散小圆；放在文字同侧，
        # 保持文字镜像口径不变。按字符笔画排布（每字符 8 圆、字符间距 4mm）。
        base = text_xs[0] if text_xs else line_pts[0][0]
        for i in range(40):
            msp.add_circle((base + (i // 8) * 4.0 + (i % 2) * 0.5,
                            195.0 + ((i % 8) // 2) * 0.5), 0.2)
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
        # 同 TestCtCombined：顶部补足打散小圆，避免新增文字打散检查改变本组用例结论。
        base = text_xs[0] if text_xs else line_pts[0][0]
        for i in range(40):
            msp.add_circle((base + (i // 8) * 4.0 + (i % 2) * 0.5,
                            195.0 + ((i % 8) // 2) * 0.5), 0.2)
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

    def test_bottom_ok_with_top_text_markers(self):
        """底层镜像本身仍按位置+文字两条口径判定。

        cb/ym-2 同时命中文字打散检查，夹具补足顶部打散小圆；缺文字标记的
        底层明细仍由 test_p1p2_fixes 的单元用例覆盖。
        """
        from core.service import check_items

        def build(msp):
            msp.add_lwpolyline([(-240, 0), (-10, 0), (-10, 200)])
            for i in range(40):
                msp.add_circle((-200 + (i // 8) * 4.0 + (i % 2) * 0.5,
                                195.0 + ((i % 8) // 2) * 0.5), 0.2)

        with tempfile.TemporaryDirectory() as td:
            p = make_dxf(td, "m-ym-2-.dxf", build)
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
            self.assertEqual(checks.check_drill(good, [good])[0], [])
            bad = _write_excellon(drl / "LOT F02.DRL", [(10.0, 10.0), (240.0, 20.0)])
            issues = checks.check_drill(bad, [bad])[0]
            self.assertTrue(any(i.rule == "ratio" for i in issues))

    def test_ratio_holes_match_ok(self):
        with tempfile.TemporaryDirectory() as td:
            base_holes = [(10.0, 20.0), (30.0, 40.0), (50.0, 60.0)]
            base, ratio = self._pair(td, base_holes, self._scaled(base_holes))
            self.assertEqual(checks.check_drill(ratio, [ratio, base])[0], [])

    def test_ratio_holes_reordered_ok(self):
        with tempfile.TemporaryDirectory() as td:
            base_holes = [(10.0, 20.0), (30.0, 40.0), (50.0, 60.0)]
            ratio_holes = list(reversed(self._scaled(base_holes)))
            base, ratio = self._pair(td, base_holes, ratio_holes)
            self.assertEqual(checks.check_drill(ratio, [ratio, base])[0], [])

    def test_ratio_hole_offset_fails(self):
        with tempfile.TemporaryDirectory() as td:
            base_holes = [(10.0, 20.0), (30.0, 40.0), (50.0, 60.0), (70.0, 80.0)]
            ratio_holes = self._scaled(base_holes)
            ratio_holes[2] = (ratio_holes[2][0] + 0.05, ratio_holes[2][1])
            base, ratio = self._pair(td, base_holes, ratio_holes)
            issues = checks.check_drill(ratio, [ratio, base])[0]
            self.assertEqual(len(issues), 1)
            self.assertEqual(issues[0].rule, "ratio")
            self.assertIn("逐孔", issues[0].message)
            self.assertIn("0.05", issues[0].message)

    def test_ratio_hole_count_mismatch_requires_confirmation(self):
        with tempfile.TemporaryDirectory() as td:
            base_holes = [(10.0, 20.0), (30.0, 40.0), (50.0, 60.0)]
            base, ratio = self._pair(td, base_holes, self._scaled(base_holes)[:2])
            issues = checks.check_drill(ratio, [ratio, base])[0]
            self.assertEqual(issues[0].rule, "error")
            self.assertIn("无法判定", issues[0].message)
            self.assertIn("孔数不一致", issues[0].message)

    def test_ratio_missing_base_requires_confirmation(self):
        with tempfile.TemporaryDirectory() as td:
            drl = Path(td) / "DRL"
            drl.mkdir()
            ratio = _write_excellon(drl / "LOT F01X+1.0Y+3.0.DRL",
                                    self._scaled([(10.0, 20.0)]))
            issues = checks.check_drill(ratio, [ratio])[0]
            self.assertEqual(issues[0].rule, "error")
            self.assertIn("找不到同料号", issues[0].message)

    def test_ratio_from_filename_other_percent_ok(self):
        with tempfile.TemporaryDirectory() as td:
            drl = Path(td) / "DRL"
            (drl / "一比一").mkdir(parents=True)
            base_holes = [(10.0, 20.0), (100.0, 150.0), (250.0, 260.0)]
            base = _write_excellon(drl / "一比一" / "LOT F01.DRL", base_holes)
            # 文件名 X+20.0Y+50.0 = 万分比 20/50，即 ×1.002 / ×1.005
            scaled = [(round(x * 1.002, 3), round(y * 1.005, 3)) for x, y in base_holes]
            ratio = _write_excellon(drl / "LOT F01X+20.0Y+50.0.DRL", scaled)
            issues, evidence = checks.check_drill(ratio, [ratio, base])
            self.assertEqual(issues, [])
            self.assertIn("X+20.0Y+50.0", evidence)

    def test_ratio_filename_mismatch_fails(self):
        with tempfile.TemporaryDirectory() as td:
            drl = Path(td) / "DRL"
            (drl / "一比一").mkdir(parents=True)
            base_holes = [(10.0, 20.0), (100.0, 150.0), (250.0, 260.0)]
            base = _write_excellon(drl / "一比一" / "LOT F01.DRL", base_holes)
            # 文件名声明 X+2.0Y+5.0，孔位却按 1.0001/1.0003 生成 → 偏差在配对半径内，必须报比例错误
            wrong = [(round(x * 1.0001, 3), round(y * 1.0003, 3)) for x, y in base_holes]
            ratio = _write_excellon(drl / "LOT F01X+2.0Y+5.0.DRL", wrong)
            issues, _ = checks.check_drill(ratio, [ratio, base])
            self.assertTrue(issues)
            self.assertEqual(issues[0].rule, "ratio")

    def test_ratio_unsupported_object_reports_diagnostic(self):
        with tempfile.TemporaryDirectory() as td:
            drl = Path(td) / "DRL"
            drl.mkdir()
            ratio = drl / "LOT F01X+1.0Y+3.0.DRL"
            fake = (tuple([(10.0, 20.0)]), (9.85, 19.85, 10.15, 20.15),
                    (("Line", 2),))
            with mock.patch.object(checks, "_drill_scan", return_value=fake):
                issues = checks.check_drill(ratio, [ratio])[0]
            self.assertEqual(issues[0].rule, "error")
            self.assertIn("无法提取孔位坐标", issues[0].message)
            self.assertIn("Line×2", issues[0].message)


def _doc_bbox(path):
    doc, error = checks.load_dxf(path)
    if error is not None:
        raise error
    points = []
    for e in checks._iter_entities(doc):
        points.extend(checks._entity_points(e))
    return checks._bbox(points)


class TestBlockReferenceGeometry(unittest.TestCase):
    """P1-09：INSERT 的平移/旋转/缩放/镜像必须进入可见范围，未引用块不参与。"""

    def test_insert_translation_applied(self):
        def build(doc):
            seg = doc.blocks.new("SEG")
            seg.add_lwpolyline([(0, 0), (120, 0)])
            msp = doc.modelspace()
            msp.add_lwpolyline([(0, 0), (120, 0)])
            msp.add_blockref("SEG", (120, 0))

        with tempfile.TemporaryDirectory() as td:
            p = make_dxf_doc(td, "ins-translate.dxf", build)
            self.assertEqual(_doc_bbox(p), (0.0, 0.0, 240.0, 0.0))
            self.assertEqual(checks.check_board_dxf(p), [])

    def test_insert_scale_applied(self):
        def build(doc):
            seg = doc.blocks.new("SEG")
            seg.add_lwpolyline([(0, 0), (120, 0)])
            doc.modelspace().add_blockref("SEG", (0, 0), dxfattribs={"xscale": 2})

        with tempfile.TemporaryDirectory() as td:
            p = make_dxf_doc(td, "ins-scale.dxf", build)
            self.assertEqual(_doc_bbox(p), (0.0, 0.0, 240.0, 0.0))
            self.assertEqual(checks.check_board_dxf(p), [])

    def test_insert_rotation_applied(self):
        def build(doc):
            lshape = doc.blocks.new("L")
            lshape.add_lwpolyline([(0, 0), (100, 0), (100, 10)])
            doc.modelspace().add_blockref(
                "L", (50, 50), dxfattribs={"rotation": 90, "xscale": 2})

        with tempfile.TemporaryDirectory() as td:
            p = make_dxf_doc(td, "ins-rotate.dxf", build)
            xmin, ymin, xmax, ymax = _doc_bbox(p)
            self.assertAlmostEqual(xmin, 40.0, places=6)
            self.assertAlmostEqual(ymin, 50.0, places=6)
            self.assertAlmostEqual(xmax, 50.0, places=6)
            self.assertAlmostEqual(ymax, 250.0, places=6)

    def test_insert_mirror_applied(self):
        def build(doc):
            seg = doc.blocks.new("SEG")
            seg.add_lwpolyline([(0, 0), (120, 0)])
            msp = doc.modelspace()
            msp.add_lwpolyline([(0, 0), (120, 0)])
            msp.add_blockref("SEG", (240, 0), dxfattribs={"xscale": -1})

        with tempfile.TemporaryDirectory() as td:
            p = make_dxf_doc(td, "ins-mirror.dxf", build)
            self.assertEqual(_doc_bbox(p), (0.0, 0.0, 240.0, 0.0))
            self.assertEqual(checks.check_board_dxf(p), [])

    def test_nested_insert_transforms_compose(self):
        def build(doc):
            inner = doc.blocks.new("INNER")
            inner.add_lwpolyline([(0, 0), (100, 0)])
            outer = doc.blocks.new("OUTER")
            outer.add_blockref("INNER", (50, 0), dxfattribs={"xscale": 2})
            doc.modelspace().add_blockref("OUTER", (100, 0))

        with tempfile.TemporaryDirectory() as td:
            p = make_dxf_doc(td, "ins-nested.dxf", build)
            self.assertEqual(_doc_bbox(p), (150.0, 0.0, 350.0, 0.0))

    def test_unreferenced_block_does_not_affect_board(self):
        def build(doc):
            unused = doc.blocks.new("UNUSED")
            unused.add_lwpolyline([(0, 0), (500, 0)])
            doc.modelspace().add_lwpolyline([(0, 0), (100, 0)])

        with tempfile.TemporaryDirectory() as td:
            p = make_dxf_doc(td, "unused-block.dxf", build)
            self.assertEqual(_doc_bbox(p), (0.0, 0.0, 100.0, 0.0))
            issues = checks.check_board_dxf(p)
            self.assertEqual([i.rule for i in issues], ["board"])
            self.assertIn("100.0mm", issues[0].message)

    def test_unreferenced_block_solid_is_ignored(self):
        def build(doc):
            unused = doc.blocks.new("UNUSED")
            unused.add_solid([(0, 0), (1, 0), (0, 1), (1, 1)])
            doc.modelspace().add_lwpolyline([(0, 0), (100, 0)])

        with tempfile.TemporaryDirectory() as td:
            p = make_dxf_doc(td, "unused-solid.dxf", build)
            self.assertEqual(checks.check_solid(p), [])

    def test_inserted_block_solid_is_checked(self):
        def build(doc):
            block = doc.blocks.new("SOLIDBLK")
            block.add_solid([(0, 0), (1, 0), (0, 1), (1, 1)])
            doc.modelspace().add_blockref("SOLIDBLK", (10, 10))

        with tempfile.TemporaryDirectory() as td:
            p = make_dxf_doc(td, "block-solid.dxf", build)
            issues = checks.check_solid(p)
            self.assertTrue(any(i.rule == "solid" for i in issues))

    def test_insert_geometry_counts_for_mirror(self):
        def build(doc):
            pos = doc.blocks.new("POS")
            pos.add_lwpolyline([(100, 0), (200, 0)])
            msp = doc.modelspace()
            msp.add_lwpolyline([(-100, 0), (-1, 0)])
            msp.add_blockref("POS", (0, 0))

        with tempfile.TemporaryDirectory() as td:
            p = make_dxf_doc(td, "block-mirror.dxf", build)
            issues = checks.check_mirror(p)
            self.assertEqual([i.rule for i in issues], ["mirror"])
            self.assertIn("跨越 x=0", issues[0].message)

    def test_text_marker_in_inserted_block_is_visible(self):
        def build(doc):
            mark = doc.blocks.new("TEXTMARK")
            mark.add_circle((0, 0), 0.2)
            msp = doc.modelspace()
            msp.add_lwpolyline([(0, 0), (240, 0)])
            msp.add_circle((10, 50), 0.5)
            msp.add_circle((240, 50), 0.5)
            msp.add_blockref("TEXTMARK", (60, 100))

        with tempfile.TemporaryDirectory() as td:
            p = make_dxf_doc(td, "block-text.dxf", build)
            issues = checks.check_ct_text_mirror(p)
            self.assertTrue(any(i.rule == "ct_text_mirror" for i in issues))


class TestRealGeometryExtents(unittest.TestCase):
    """P1-10：CIRCLE/ARC/ELLIPSE/POLYLINE/SPLINE 必须按真实边界计算。"""

    def test_circle_radius_counts_toward_board_width(self):
        def build(doc):
            msp = doc.modelspace()
            msp.add_lwpolyline([(0, 0), (220, 0)])
            msp.add_circle((225, 0), 10)

        with tempfile.TemporaryDirectory() as td:
            p = make_dxf_doc(td, "circle-extents.dxf", build)
            self.assertEqual(_doc_bbox(p), (0.0, -10.0, 235.0, 10.0))
            self.assertEqual(checks.check_board_dxf(p), [])

    def test_arc_sweep_counts_toward_board_width(self):
        def build(doc):
            msp = doc.modelspace()
            msp.add_lwpolyline([(0, 0), (220, 0)])
            msp.add_arc((225, 0), 10, 0, 90)

        with tempfile.TemporaryDirectory() as td:
            p = make_dxf_doc(td, "arc-extents.dxf", build)
            self.assertEqual(_doc_bbox(p), (0.0, 0.0, 235.0, 10.0))
            self.assertEqual(checks.check_board_dxf(p), [])

    def test_ellipse_extents_count_toward_board_width(self):
        def build(doc):
            msp = doc.modelspace()
            msp.add_lwpolyline([(0, 0), (220, 0)])
            msp.add_ellipse((225, 0), major_axis=(10, 0), ratio=0.5)

        with tempfile.TemporaryDirectory() as td:
            p = make_dxf_doc(td, "ellipse-extents.dxf", build)
            self.assertEqual(_doc_bbox(p), (0.0, -5.0, 235.0, 5.0))
            self.assertEqual(checks.check_board_dxf(p), [])

    def test_lwpolyline_bulge_uses_arc_boundary(self):
        def build(doc):
            doc.modelspace().add_lwpolyline(
                [(0, 0, 0, 0, 1), (100, 0, 0, 0, 1)], format="xyseb")

        with tempfile.TemporaryDirectory() as td:
            p = make_dxf_doc(td, "bulge-extents.dxf", build)
            self.assertEqual(_doc_bbox(p), (0.0, -50.0, 100.0, 0.0))

    def test_old_polyline_bulge_uses_arc_boundary(self):
        def build(doc):
            doc.modelspace().add_polyline2d(
                [(0, 0, 0, 0, 1), (100, 0, 0, 0, 1)], format="xyseb")

        with tempfile.TemporaryDirectory() as td:
            p = make_dxf_doc(td, "polyline-extents.dxf", build)
            self.assertEqual(_doc_bbox(p), (0.0, -50.0, 100.0, 0.0))

    def test_insert_entity_points_include_block_extents(self):
        def build(doc):
            block = doc.blocks.new("SEG")
            block.add_lwpolyline([(0, 0), (100, 0)])
            doc.modelspace().add_blockref("SEG", (50, 0), dxfattribs={"xscale": 2})

        with tempfile.TemporaryDirectory() as td:
            p = make_dxf_doc(td, "insert-points.dxf", build)
            doc, error = checks.load_dxf(p)
            self.assertIsNone(error)
            insert = list(doc.modelspace())[0]
            self.assertEqual(checks._bbox(checks._entity_points(insert)),
                             (50.0, 0.0, 250.0, 0.0))

    def test_spline_uses_curve_boundary_not_control_points(self):
        def build(doc):
            doc.modelspace().add_spline([(0, 0), (50, 100), (100, -100), (150, 0)])

        with tempfile.TemporaryDirectory() as td:
            p = make_dxf_doc(td, "spline-extents.dxf", build)
            _xmin, _ymin, xmax, ymax = _doc_bbox(p)
            self.assertAlmostEqual(xmax, 150.0, places=6)
            self.assertGreater(ymax, 100.0)  # 曲线越过控制点，取真实边界


class TestCoverageDiagnostics(unittest.TestCase):
    """无法提取边界的几何必须报覆盖不足，不能静默跳过。"""

    def test_unsupported_geometry_reports_coverage_gap(self):
        def build(doc):
            msp = doc.modelspace()
            msp.add_lwpolyline([(0, 0), (245, 0)])
            msp.add_xline((0, 0), (1, 0))

        with tempfile.TemporaryDirectory() as td:
            p = make_dxf_doc(td, "coverage-xline.dxf", build)
            issues = checks.check_board_dxf(p)
            self.assertEqual(len(issues), 1)
            self.assertEqual(issues[0].rule, "error")
            self.assertIn("覆盖不足", issues[0].message)

    def test_missing_block_reports_coverage_gap(self):
        def build(doc):
            msp = doc.modelspace()
            msp.add_lwpolyline([(0, 0), (245, 0)])
            msp.add_blockref("MISSING", (0, 0))

        with tempfile.TemporaryDirectory() as td:
            p = make_dxf_doc(td, "coverage-missing.dxf", build)
            issues = checks.check_board_dxf(p)
            self.assertEqual(len(issues), 1)
            self.assertEqual(issues[0].rule, "error")
            self.assertIn("覆盖不足", issues[0].message)

    def test_missing_block_reports_solid_coverage_gap(self):
        def build(doc):
            doc.modelspace().add_blockref("MISSING", (0, 0))

        with tempfile.TemporaryDirectory() as td:
            p = make_dxf_doc(td, "coverage-solid.dxf", build)
            issues = checks.check_solid(p)
            self.assertEqual(len(issues), 1)
            self.assertEqual(issues[0].rule, "error")
            self.assertIn("覆盖不足", issues[0].message)


class TestConnectorGapIndex(unittest.TestCase):
    """P2-36：断口网格索引与逐对比较结果一致，分量判定保持原语义。"""

    @staticmethod
    def _brute_force_gaps(ents):
        eps = []
        for idx, (p1, p2) in enumerate(ents):
            eps.append((p1[0], p1[1], idx))
            eps.append((p2[0], p2[1], idx))
        gaps = []
        n = len(eps)
        for i in range(n):
            x1, y1, a = eps[i]
            for j in range(i + 1, n):
                x2, y2, b = eps[j]
                if a == b:
                    continue
                d = math.hypot(x2 - x1, y2 - y1)
                if checks.GAP_MIN <= d <= checks.GAP_MAX:
                    gaps.append(((x1 + x2) / 2, (y1 + y2) / 2, a, b))
        return gaps

    def test_grid_gaps_match_bruteforce(self):
        rng = random.Random(20261116)
        ents = []
        for _ in range(60):
            x = rng.uniform(0.0, 10.0)
            y = rng.uniform(0.0, 10.0)
            ents.append(((x, y), (x + rng.uniform(0.01, 0.5), y + rng.uniform(-0.2, 0.2))))
        for i in range(0, 30, 2):
            a, b = ents[i]
            ents[i + 1] = ((a[0] + 0.35, a[1]), (b[0] + 0.35, b[1] + 1.0))

        self.assertEqual(checks._find_gaps(ents), self._brute_force_gaps(ents))

    @staticmethod
    def _gko2(td, chains):
        def build(doc):
            doc.layers.new("GKO2")
            msp = doc.modelspace()
            for y, gap_count in chains:
                x = 0.0
                for _ in range(gap_count + 1):
                    msp.add_line((x, y), (x + 5.0, y), dxfattribs={"layer": "GKO2"})
                    x += 5.35

        return make_dxf_doc(td, "M-gko2-.dxf", build)

    def test_only_small_units_reports_shortage(self):
        with tempfile.TemporaryDirectory() as td:
            path = self._gko2(td, [(0.0, 2)])
            issues = checks.check_connector(path)

            self.assertEqual([i.rule for i in issues], ["connector"])
            self.assertIn("1 个单元", issues[0].message)

    def test_small_unit_next_to_big_unit_keeps_original_verdict(self):
        with tempfile.TemporaryDirectory() as td:
            path = self._gko2(td, [(0.0, 4), (50.0, 2)])
            self.assertEqual(checks.check_connector(path), [])


if __name__ == "__main__":
    unittest.main()

"""扫描性能优化的回归测试：Gerber 快速包围盒 + 扫描结果缓存。

对应开发任务书第 4 节的要求：
1-7  Gerber 快速包围盒等价类：圆/矩形 Flash、旋转矩形/obround/polygon/宏光圈回退、
       Line + 跨 0° 多象限 Arc、带弧 Region、混合单位整体回退、空文件错误路径、
       种子随机批量。圆弧按几何真值校验（库自带的相对圆心算法不作真值）。
8-16 结果缓存行为：命中不重解析、mtime/size/connector_mode/兄弟文件失效、预览被删
       重建、drl 不走结果缓存（1:1 基准修改后结论更新）、LRU 256 淘汰、解析失败缓存。
17  既有 193 个测试的全量回归由 python -m unittest discover tests 覆盖。

所有夹具都在临时目录里生成，不依赖桌面真实文件。
"""

from __future__ import annotations

import math
import os
import random
import tempfile
import unittest
import warnings
from pathlib import Path
from unittest import mock

import ezdxf
import gerbonara
from gerbonara import GerberFile
from gerbonara.apertures import (CircleAperture, ObroundAperture, PolygonAperture,
                                 RectangleAperture)
from gerbonara.graphic_objects import Arc, Flash, GraphicObject, Line, Region
from gerbonara.utils import MM, Inch

from core import checks, service
from core.checks import gerber_drill
from core.service import check_items
from helpers import make_dxf

TOL = 1e-6

MACRO_GERBER = (
    "%FSLAX46Y46*%\n"
    "%MOMM*%\n"
    "%AMMAC1*1,1,1.000,0,0*%\n"
    "%ADD15MAC1*%\n"
    "D15*\n"
    "X0Y0D03*\n"
    "M02*\n"
)

ARC_GERBER = (
    "%FSLAX46Y46*%\n"
    "%MOMM*%\n"
    "%ADD10C,0.200*%\n"
    "D10*\n"
    "G75*\n"
    "X0Y0D02*\n"
    "G03X0Y20000000I0J10000000D01*\n"
    "M02*\n"
)

REGION_GERBER = (
    "%FSLAX46Y46*%\n"
    "%MOMM*%\n"
    "G75*\n"
    "G36*\n"
    "X0Y0D02*\n"
    "G03X20000000Y0I10000000J0D01*\n"
    "X20000000Y20000000D01*\n"
    "X0Y20000000D01*\n"
    "X0Y0D01*\n"
    "G37*\n"
    "M02*\n"
)


def _write_line_gerber(path: Path, end_mm: float) -> Path:
    """最小 RS-274X：0.1mm 圆光圈从 x=0 画到 x=end_mm（4.6 格式，mm）。"""
    end = int(round(end_mm * 1_000_000))
    path.write_text(
        "%FSLAX46Y46*%\n"
        "%MOMM*%\n"
        "%ADD10C,0.100*%\n"
        "D10*\n"
        "X0Y0D02*\n"
        "X{}Y0D01*\n".format(end) +
        "M02*\n",
        encoding="ascii")
    return path


def _open_gerber(path: Path) -> GerberFile:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return GerberFile.open(str(path))


def _write_excellon(path: Path, holes) -> Path:
    """最小可解析 Excellon（公制 3:3，坐标 mm），与 test_checks 的 helper 同口径。"""
    lines = ["M48", "METRIC,TZ", ";FILE_FORMAT=3:3", "T1C0.300", "%", "T1"]
    lines.extend("X%.3fY%.3f" % (x, y) for x, y in holes)
    lines.append("M30")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="ascii")
    return path


def _assert_bbox_close(testcase, fast, ref):
    testcase.assertIsNotNone(fast)
    testcase.assertIsNotNone(ref)
    diff = max(abs(a - b) for p, q in zip(fast, ref) for a, b in zip(p, q))
    testcase.assertLessEqual(diff, TOL, msg="fast=%r ref=%r diff=%r" % (fast, ref, diff))


def _arc_truth_bbox(arc):
    """按几何定义计算圆光圈弧的包围盒，不以库对相对圆心的既有算法为真值。

    包围盒 = 端点圆 ∪ 弧段外沿：覆盖到的四个轴向极值点上，外沿为
    圆心沿该方向偏移 (半径 + 光圈半径)。
    """
    r = arc.aperture.diameter / 2
    cx, cy = arc.x1 + arc.cx, arc.y1 + arc.cy
    radius = math.hypot(arc.cx, arc.cy)
    a1 = math.atan2(arc.y1 - cy, arc.x1 - cx)
    a2 = math.atan2(arc.y2 - cy, arc.x2 - cx)
    span = ((a1 - a2) if arc.clockwise else (a2 - a1)) % (2 * math.pi)
    xs = [arc.x1 - r, arc.x1 + r, arc.x2 - r, arc.x2 + r]
    ys = [arc.y1 - r, arc.y1 + r, arc.y2 - r, arc.y2 + r]
    for angle in (0.0, math.pi / 2, math.pi, 3 * math.pi / 2):
        delta = ((a1 - angle) if arc.clockwise else (angle - a1)) % (2 * math.pi)
        if delta <= span:
            xs.append(cx + (radius + r) * math.cos(angle))
            ys.append(cy + (radius + r) * math.sin(angle))
    return ((min(xs), min(ys)), (max(xs), max(ys)))


def _objects_truth_bbox(objects):
    """对象集包围盒真值：圆弧用几何公式，其余对象用库自身结果。"""
    boxes = []
    for obj in objects:
        if (type(obj).__name__ == "Arc"
                and type(getattr(obj, "aperture", None)).__name__ == "CircleAperture"):
            boxes.append(_arc_truth_bbox(obj))
        else:
            boxes.append(obj.bounding_box())
    (x0, y0), (x1, y1) = boxes[0]
    for (bx0, by0), (bx1, by1) in boxes[1:]:
        x0, y0 = min(x0, bx0), min(y0, by0)
        x1, y1 = max(x1, bx1), max(y1, by1)
    return ((x0, y0), (x1, y1))


def _snapshot(result):
    """把 FileResult 压成可比较的值（dataclass 没有 eq，逐字段比较）。"""
    return (
        result.model,
        result.version,
        str(result.path),
        result.kind,
        result.status,
        [(i.rule, i.message, [tuple(p) for p in i.points]) for i in result.issues],
        [(c.name, c.verdict, c.evidence, c.reason) for c in result.checks],
        str(result.preview) if result.preview is not None else None,
    )


def _detail(result, name):
    for detail in result.checks:
        if detail.name == name:
            return detail
    raise AssertionError("缺少检查项：%s（现有：%r）" % (name, [c.name for c in result.checks]))


def _counting_open():
    """记录 GerberFile.open 被调用的次数；返回 (calls, patch context manager)。"""
    calls = []
    real_open = gerbonara.GerberFile.open

    def counting_open(path, *args, **kwargs):
        calls.append(path)
        return real_open(path, *args, **kwargs)

    return calls, mock.patch.object(gerbonara.GerberFile, "open", counting_open)


class TestGerberFastBbox(unittest.TestCase):
    """快速包围盒与 gerbonara 原算法的等价类（1e-6）。"""

    # 1. 圆光圈 Flash / 无旋转矩形 Flash
    def test_circle_and_unrotated_rect_flash_match(self):
        g = GerberFile(objects=[
            Flash(1.0, 2.0, CircleAperture(0.2, unit=MM), unit=MM),
            Flash(50.0, 60.0, RectangleAperture(3.0, 5.0, unit=MM), unit=MM),
            Flash(-7.0, 8.0, CircleAperture(2.0, unit=MM), unit=MM),
        ])
        self.assertIsNotNone(gerber_drill._gerber_fast_bbox(g))
        _assert_bbox_close(self, gerber_drill._gerber_fast_bbox(g), g.bounding_box(unit=MM))

    def test_width_evidence_matches_old_algorithm(self):
        """整板宽度文案与数值（0.1mm 位）不因快速路径改变。"""
        with tempfile.TemporaryDirectory() as td:
            wide = _write_line_gerber(Path(td) / "wide.gbr", 245.0)
            narrow = _write_line_gerber(Path(td) / "narrow.gbr", 100.0)

            issues, evidence = checks.check_board_gerber(wide)
            self.assertEqual(issues, [])
            g = _open_gerber(wide)
            (xmin, _ymin), (xmax, _ymax) = g.bounding_box(unit=MM)
            self.assertEqual(evidence, "宽度 %.1fmm，满足整板 230mm 要求" % (xmax - xmin))

            issues, evidence = checks.check_board_gerber(narrow)
            self.assertEqual(evidence, "")
            self.assertEqual([i.rule for i in issues], ["board"])
            g = _open_gerber(narrow)
            (xmin, _ymin), (xmax, _ymax) = g.bounding_box(unit=MM)
            self.assertEqual(issues[0].message, "只导出了单个 PCS（宽度 %.1fmm）" % (xmax - xmin))

    # 2. 旋转矩形、obround、polygon、宏光圈 → 落回退且整体一致
    def test_rotated_rect_obround_polygon_and_macro_fall_back(self):
        cases = {
            "rotated_rect": RectangleAperture(3.0, 5.0, rotation=30.0, unit=MM),
            "obround": ObroundAperture(2.0, 4.0, unit=MM),
            "polygon": PolygonAperture(2.0, 5, unit=MM),
        }
        real_bound = GraphicObject.bounding_box
        for name, aperture in cases.items():
            with self.subTest(name=name):
                g = GerberFile(objects=[Flash(3.0, 4.0, aperture, unit=MM)])
                calls = []

                def spy(self, unit=None, _calls=calls):
                    _calls.append(type(self).__name__)
                    return real_bound(self, unit)

                with mock.patch.object(GraphicObject, "bounding_box", spy):
                    fast = gerber_drill._gerber_fast_bbox(g)
                self.assertIn("Flash", calls, "该光圈类型必须走 obj.bounding_box() 回退")
                _assert_bbox_close(self, fast, g.bounding_box(unit=MM))

        # 宏光圈只能从 Gerber 解析出来（ApertureMacroInstance）
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "macro.gbr"
            path.write_text(MACRO_GERBER, encoding="ascii")
            g = _open_gerber(path)
            self.assertEqual([type(o.aperture).__name__ for o in g.objects],
                             ["ApertureMacroInstance"])
            calls = []

            def spy(self, unit=None, _calls=calls):
                _calls.append(type(self).__name__)
                return real_bound(self, unit)

            with mock.patch.object(GraphicObject, "bounding_box", spy):
                fast = gerber_drill._gerber_fast_bbox(g)
            self.assertIn("Flash", calls)
            _assert_bbox_close(self, fast, g.bounding_box(unit=MM))

    # 3. Line + 跨 0° 多象限 Arc（圆光圈）
    def test_line_and_multiquadrant_arc_match(self):
        aperture = CircleAperture(0.2, unit=MM)
        # 270° 弧：从西经南、东到北，跨越 0°/270° 两个象限分界
        arc = Arc(-10.0, 0.0, 0.0, 10.0, 10.0, 0.0, False, aperture, unit=MM)
        line = Line(0.0, 0.0, 60.0, 0.0, aperture, unit=MM)
        for name, objs in (("arc", [arc]), ("line+arc", [line, arc])):
            with self.subTest(name=name):
                g = GerberFile(objects=objs)
                _assert_bbox_close(self, gerber_drill._gerber_fast_bbox(g), _objects_truth_bbox(objs))

        # 解析路径：从 (0,0) 到 (0,20) 的半圆，跨 0° 轴
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "arc.gbr"
            path.write_text(ARC_GERBER, encoding="ascii")
            g = _open_gerber(path)
            self.assertEqual([type(o).__name__ for o in g.objects], ["Arc"])
            _assert_bbox_close(self, gerber_drill._gerber_fast_bbox(g), _objects_truth_bbox(g.objects))

    # 4. 带弧 Region（arc_centers 非空）
    def test_region_with_arcs_match(self):
        region = Region(
            outline=[(0.0, 0.0), (20.0, 0.0), (20.0, 20.0), (0.0, 20.0)],
            arc_centers=[None, (False, (-10.0, 10.0)), None, None],
            unit=MM, polarity_dark=True)
        self.assertTrue(any(entry is not None for entry in region.arc_centers))
        g = GerberFile(objects=[region])
        _assert_bbox_close(self, gerber_drill._gerber_fast_bbox(g), g.bounding_box(unit=MM))

        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "region.gbr"
            path.write_text(REGION_GERBER, encoding="ascii")
            g = _open_gerber(path)
            self.assertEqual([type(o).__name__ for o in g.objects], ["Region"])
            self.assertTrue(any(entry is not None for entry in g.objects[0].arc_centers))
            _assert_bbox_close(self, gerber_drill._gerber_fast_bbox(g), g.bounding_box(unit=MM))

    # 5. 混合单位 → 整体回退且一致
    def test_mixed_units_falls_back_whole(self):
        g = GerberFile(objects=[
            Flash(0.0, 0.0, CircleAperture(0.2, unit=MM), unit=MM),
            Flash(1.0, 1.0, CircleAperture(0.1, unit=Inch), unit=Inch),
        ])
        self.assertEqual(len({o.unit for o in g.objects}), 2)
        self.assertIsNone(gerber_drill._gerber_fast_bbox(g), "多单位必须整体回退")
        (xmin, ymin), (xmax, ymax) = g.bounding_box(unit=MM)
        # mm 圆：r=0.1；inch 圆：圆心 25.4mm，r=0.05in=1.27mm
        self.assertAlmostEqual(xmin, -0.1, delta=TOL)
        self.assertAlmostEqual(ymin, -0.1, delta=TOL)
        self.assertAlmostEqual(xmax, 25.4 + 1.27, delta=TOL)
        self.assertAlmostEqual(ymax, 25.4 + 1.27, delta=TOL)

    # 6. 空文件 → 错误路径与文案与现状完全一致
    def test_empty_gerber_keeps_existing_error_path(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "empty.gbr"
            path.write_text("%FSLAX46Y46*%\n%MOMM*%\nM02*%\n", encoding="ascii")
            g = _open_gerber(path)
            self.assertEqual(g.objects, [])
            self.assertIsNone(gerber_drill._gerber_fast_bbox(g))
            self.assertIsNone(g.bounding_box(unit=MM))

            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                issues, evidence = checks.check_board_gerber(path)

            # 逐字复现改动前的行为：bounding_box 返回 None 后解包抛错，被同一 except 捕获
            try:
                (xmin, _ymin), (xmax, _ymax) = g.bounding_box(unit=MM)
                old_message = None
            except Exception as exc:
                old_message = "无法解析 Gerber：%s" % exc

            self.assertIsNotNone(old_message)
            self.assertEqual(evidence, "")
            self.assertEqual(len(issues), 1)
            self.assertEqual(issues[0].rule, "error")
            self.assertEqual(issues[0].message, old_message)

    # 7. 种子随机批量 Gerber（覆盖上述类型混合）
    def test_seeded_random_batch_matches(self):
        rnd = random.Random(20261117)
        seen_types = set()
        for index in range(12):
            objs = [
                Flash(rnd.uniform(-100, 100), rnd.uniform(-100, 100),
                      CircleAperture(rnd.uniform(0.05, 1.0), unit=MM), unit=MM),
                Flash(rnd.uniform(-100, 100), rnd.uniform(-100, 100),
                      RectangleAperture(rnd.uniform(0.2, 2.0), rnd.uniform(0.2, 2.0), unit=MM),
                      unit=MM),
            ]
            for _ in range(rnd.randint(6, 14)):
                choice = rnd.choice(["circle", "rect", "rot_rect", "obround", "polygon",
                                     "line", "arc", "region"])
                if choice == "circle":
                    objs.append(Flash(rnd.uniform(-100, 100), rnd.uniform(-100, 100),
                                      CircleAperture(rnd.uniform(0.05, 1.0), unit=MM), unit=MM))
                elif choice == "rect":
                    objs.append(Flash(rnd.uniform(-100, 100), rnd.uniform(-100, 100),
                                      RectangleAperture(rnd.uniform(0.2, 2.0),
                                                        rnd.uniform(0.2, 2.0), unit=MM), unit=MM))
                elif choice == "rot_rect":
                    objs.append(Flash(rnd.uniform(-100, 100), rnd.uniform(-100, 100),
                                      RectangleAperture(rnd.uniform(0.2, 2.0),
                                                        rnd.uniform(0.2, 2.0),
                                                        rotation=rnd.uniform(0, 90), unit=MM), unit=MM))
                elif choice == "obround":
                    objs.append(Flash(rnd.uniform(-100, 100), rnd.uniform(-100, 100),
                                      ObroundAperture(rnd.uniform(0.2, 2.0),
                                                      rnd.uniform(0.2, 2.0), unit=MM), unit=MM))
                elif choice == "polygon":
                    objs.append(Flash(rnd.uniform(-100, 100), rnd.uniform(-100, 100),
                                      PolygonAperture(rnd.uniform(0.2, 2.0),
                                                      rnd.randint(3, 8), unit=MM), unit=MM))
                elif choice == "line":
                    aperture = CircleAperture(rnd.uniform(0.05, 0.5), unit=MM)
                    objs.append(Line(rnd.uniform(-100, 100), rnd.uniform(-100, 100),
                                     rnd.uniform(-100, 100), rnd.uniform(-100, 100),
                                     aperture, unit=MM))
                elif choice == "arc":
                    objs.append(self._random_arc(rnd))
                else:
                    objs.append(self._random_region(rnd))
                seen_types.add(choice)

            g = GerberFile(objects=objs)
            fast = gerber_drill._gerber_fast_bbox(g)
            self.assertIsNotNone(fast, "第 %d 个随机文件意外整体回退" % index)
            _assert_bbox_close(self, fast, _objects_truth_bbox(objs))

        self.assertTrue({"arc", "region"} <= seen_types)

    @staticmethod
    def _random_arc(rnd):
        aperture = CircleAperture(rnd.uniform(0.05, 0.4), unit=MM)
        center_x = rnd.uniform(-80, 80)
        center_y = rnd.uniform(-80, 80)
        radius = rnd.uniform(0.5, 25)
        start = rnd.uniform(0, 2 * math.pi)
        sweep = rnd.uniform(0.2, 5.9)
        end = start + sweep
        x1 = center_x + radius * math.cos(start)
        y1 = center_y + radius * math.sin(start)
        x2 = center_x + radius * math.cos(end)
        y2 = center_y + radius * math.sin(end)
        # Arc.cx/cy 是相对起点的圆心
        return Arc(x1, y1, x2, y2, center_x - x1, center_y - y1, False, aperture, unit=MM)

    @staticmethod
    def _random_region(rnd):
        x = rnd.uniform(-80, 80)
        y = rnd.uniform(-80, 80)
        w = rnd.uniform(1.0, 40)
        h = rnd.uniform(1.0, 40)
        clockwise = rnd.random() < 0.5
        outline = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
        arc_centers = [None, (clockwise, (0.0, h / 2)), None, None]
        return Region(outline=outline, arc_centers=arc_centers, unit=MM, polarity_dark=True)


class TestScanResultCache(unittest.TestCase):
    """扫描结果缓存：命中、失效、LRU 与解析失败缓存。"""

    def setUp(self):
        service._result_cache.clear()
        gerber_drill._drill_scan_cached.cache_clear()
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.root = Path(self._td.name)

    def _count_loads(self):
        calls = []
        real_load = checks.load_dxf

        def counting_load(path):
            calls.append(path)
            return real_load(path)

        return calls, mock.patch.object(checks, "load_dxf", counting_load)

    def _wide_dxf(self, name="M-gko-plate.dxf"):
        return make_dxf(self.root, name,
                        lambda msp: msp.add_lwpolyline([(0, 0), (245, 0), (245, 100)]))

    def _narrow_dxf(self, name="M-gko-single.dxf"):
        return make_dxf(self.root, name,
                        lambda msp: msp.add_lwpolyline([(0, 0), (100, 0)]))

    # 8. 命中不重解析 / 不重判定：第二次调用解析次数不增且结果相等
    def test_cache_hit_skips_parse_for_jg_and_gerber(self):
        jg = self._wide_dxf()
        gerber = _write_line_gerber(self.root / "board.gbr", 245.0)
        items = [("M", "A0", jg, "jg", []), ("M", "A0", gerber, "gerber", [])]

        loads, load_patch = self._count_loads()
        opens, open_patch = _counting_open()
        with load_patch, open_patch:
            first = check_items(items)
        with load_patch, open_patch:
            second = check_items(items)

        self.assertEqual(len(loads), 1, "DXF 第二次必须命中缓存，不再解析")
        self.assertEqual(len(opens), 1, "Gerber 第二次必须命中缓存，不再解析")
        self.assertEqual([_snapshot(r) for r in first], [_snapshot(r) for r in second])
        self.assertEqual([r.status for r in first], ["ok", "ok"])

        # 命中也不重渲染：坏文件第一次出图，第二次直接返回缓存
        bad = self._narrow_dxf("M-gko-bad.dxf")
        preview_dir = self.root / "previews"
        with mock.patch("core.service.render_dxf", wraps=service.render_dxf) as patched:
            check_items([("M", "A0", bad, "jg", [])], False, preview_dir)
            first_render_calls = patched.call_count
            check_items([("M", "A0", bad, "jg", [])], False, preview_dir)
        self.assertEqual(first_render_calls, 1)
        self.assertEqual(patched.call_count, 1, "缓存命中不得重新渲染预览")

    # 9. mtime 变化 → 重算
    def test_mtime_change_invalidates(self):
        path = _write_line_gerber(self.root / "board.gbr", 245.0)
        items = [("M", "A0", path, "gerber", [])]
        opens, open_patch = _counting_open()
        with open_patch:
            first = check_items(items)[0]
        stat = path.stat()
        os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))
        with open_patch:
            second = check_items(items)[0]
        self.assertEqual(len(opens), 2)
        self.assertEqual(_snapshot(first), _snapshot(second))

    # 10. size 变化 → 重算
    def test_size_change_invalidates(self):
        jg = self._narrow_dxf()
        items = [("M", "A0", jg, "jg", [])]
        loads, load_patch = self._count_loads()
        with load_patch:
            first = check_items(items)[0]
        old_stat = jg.stat()

        doc = ezdxf.new()
        doc.modelspace().add_lwpolyline([(0, 0), (245, 0), (245, 100)])
        doc.saveas(jg)
        # 只回拨 mtime，确保失效来自 size 而不是时间
        os.utime(jg, ns=(old_stat.st_atime_ns, old_stat.st_mtime_ns))
        self.assertNotEqual(old_stat.st_size, jg.stat().st_size)
        self.assertEqual(old_stat.st_mtime_ns, jg.stat().st_mtime_ns)

        with load_patch:
            second = check_items(items)[0]
        self.assertEqual(len(loads), 2)
        self.assertEqual(first.status, "bad")
        self.assertEqual(second.status, "ok")

    # 11. connector_mode 切换 → jg 重算
    def test_connector_mode_change_invalidates(self):
        jg = make_dxf(self.root, "2S-gko1-.dxf",
                      lambda msp: msp.add_lwpolyline([(0, 0), (245, 0), (245, 100)]))
        items = [("M", "A0", jg, "jg", [])]
        loads, load_patch = self._count_loads()
        with load_patch:
            first = check_items(items, connector_mode=False)[0]
        with load_patch:
            second = check_items(items, connector_mode=True)[0]
        self.assertEqual(len(loads), 2, "connector_mode 参与缓存键，切换必须重算")
        self.assertEqual(_detail(first, "连接位检查").verdict, "skip")
        self.assertEqual(_detail(second, "连接位检查").verdict, "fail")

    # 12. 同目录新增/删除 gko2 → gko1 的 connector 项随之变化
    def test_sibling_file_set_invalidates_connector_result(self):
        jg_dir = self.root / "JG"
        jg_dir.mkdir()
        gko1 = make_dxf(jg_dir, "2S-gko1-.dxf",
                        lambda msp: msp.add_lwpolyline([(0, 0), (245, 0), (245, 100)]))
        gko2 = make_dxf(jg_dir, "2S-gko2-.dxf",
                        lambda msp: msp.add_lwpolyline([(0, 0), (245, 0), (245, 100)]))
        items = [("M", "A0", gko1, "jg", [])]
        loads, load_patch = self._count_loads()
        with load_patch:
            with_gko2 = check_items(items, connector_mode=True)[0]
        self.assertEqual(_detail(with_gko2, "连接位检查").verdict, "skip")
        self.assertIn("gko1 不检查", _detail(with_gko2, "连接位检查").reason)

        os.remove(gko2)
        with load_patch:
            without_gko2 = check_items(items, connector_mode=True)[0]
        self.assertEqual(len(loads), 2, "兄弟文件集合参与缓存键，删除 gko2 必须重算")
        self.assertEqual(_detail(without_gko2, "连接位检查").verdict, "fail")
        self.assertIn("没有 gko 图层", _detail(without_gko2, "连接位检查").evidence)

    # 13. 预览 PNG 被删除 → 重算并重新出图
    def test_deleted_preview_triggers_rebuild(self):
        jg = self._narrow_dxf()
        preview_dir = self.root / "previews"
        items = [("M", "A0", jg, "jg", [])]
        loads, load_patch = self._count_loads()
        with load_patch:
            first = check_items(items, False, preview_dir)[0]
        self.assertIsNotNone(first.preview)
        self.assertTrue(first.preview.exists())

        first.preview.unlink()
        with load_patch:
            second = check_items(items, False, preview_dir)[0]
        self.assertEqual(len(loads), 2, "预览图被删必须视为未命中并重建")
        self.assertIsNotNone(second.preview)
        self.assertTrue(second.preview.exists())

    # 14. drl 不走结果缓存：修改 1:1 基准文件后比例结果更新
    def test_drill_result_not_cached(self):
        drl_dir = self.root / "DRL"
        (drl_dir / "一比一").mkdir(parents=True)
        base_holes = [(10.0, 20.0), (30.0, 40.0), (50.0, 60.0)]
        base = _write_excellon(drl_dir / "一比一" / "LOT F01.DRL", base_holes)
        scaled = [(round(x * 1.0001, 3), round(y * 1.0003, 3)) for x, y in base_holes]
        ratio = _write_excellon(drl_dir / "LOT F01X+1.0Y+3.0.DRL", scaled)
        items = [("M", "A0", ratio, "drl", [ratio, base])]

        first = check_items(items)[0]
        self.assertEqual(first.status, "ok")
        self.assertFalse(any(isinstance(key, tuple) and key and key[0] == str(ratio)
                             for key in service._result_cache),
                         "drl 结果不得进入结果缓存")

        # 改造 1:1 基准（孔位整体偏移 0.5mm），比例文件内容与 mtime 不变
        _write_excellon(base, [(x + 0.1, y) for x, y in base_holes])
        stat = base.stat()
        os.utime(base, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))

        second = check_items(items)[0]
        self.assertNotEqual(first.status, second.status)
        self.assertTrue(any(issue.rule == "ratio" for issue in second.issues))

    # 15. LRU 淘汰：超 256 条后旧键淘汰，再查旧键重算且结果正确
    def test_lru_eviction_after_limit(self):
        self.assertEqual(service._RESULT_CACHE_LIMIT, 256)
        paths = [_write_line_gerber(self.root / ("g%03d.gbr" % i), 245.0)
                 for i in range(257)]
        items = [("M", "A0", path, "gerber", []) for path in paths]

        opens, open_patch = _counting_open()
        with open_patch:
            results = check_items(items)

        self.assertEqual(len(results), 257)
        self.assertEqual(len(service._result_cache), 256)
        cached_paths = {key[0] for key in service._result_cache}
        self.assertNotIn(str(paths[0]), cached_paths, "最旧的键应被 LRU 淘汰")
        self.assertIn(str(paths[-1]), cached_paths)

        before = len(opens)
        with open_patch:
            again = check_items([("M", "A0", paths[0], "gerber", [])])[0]
        self.assertEqual(len(opens), before + 1, "被淘汰的旧键必须重新解析")
        self.assertEqual(_snapshot(again), _snapshot(results[0]))

    # 16. 解析失败缓存：坏文件第二次不重解析；改写修复后重算
    def test_parse_failure_is_cached_and_invalidated_by_rewrite(self):
        bad = self.root / "broken.dxf"
        bad.write_text("this is not a dxf file\n", encoding="ascii")
        items = [("M", "A0", bad, "jg", [])]
        loads, load_patch = self._count_loads()
        with load_patch:
            first = check_items(items)[0]
        with load_patch:
            second = check_items(items)[0]
        self.assertEqual(len(loads), 1, "解析失败结果也要缓存，坏文件不能反复解析")
        self.assertEqual(first.status, "error")
        self.assertEqual(_snapshot(first), _snapshot(second))

        old_stat = bad.stat()
        doc = ezdxf.new()
        doc.modelspace().add_lwpolyline([(0, 0), (245, 0), (245, 100)])
        doc.saveas(bad)
        os.utime(bad, ns=(old_stat.st_atime_ns, old_stat.st_mtime_ns + 1_000_000_000))

        with load_patch:
            repaired = check_items(items)[0]
        self.assertEqual(len(loads), 2, "文件修好后必须重算")
        self.assertEqual(repaired.status, "ok")


if __name__ == "__main__":
    unittest.main()

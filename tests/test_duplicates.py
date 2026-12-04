"""重线检查（dup）单元测试：对齐《开发任务书：重线检查》第 5 节的 22 类用例。

用例 22「既有全部测试通过」由全量测试（unittest discover）保证，这里不重复。
夹具说明：本检查对整条实体复制按「源实体对」计组，points 上限 20。
"""

from __future__ import annotations

import re
import tempfile
import time
import unittest
from pathlib import Path

from core import checks
from core.checks import duplicates
from core.models import CHECK_NAMES
from core.service import check_items
from helpers import make_dxf, make_dxf_doc


def _seg_groups(message: str):
    found = re.search(r"线段重叠 (\d+) 组", message)
    return int(found.group(1)) if found else None


def _arc_groups(message: str):
    found = re.search(r"圆/弧重叠 (\d+) 组", message)
    return int(found.group(1)) if found else None


def _check(path):
    return checks.check_duplicates(path)


def _run_service(path, connector: bool = False):
    return check_items([("M", "A0", path, "jg", [])], connector_mode=connector,
                       preview_dir=None)[0]


def _clean_board(msp):
    """240mm 整板轮廓：其它检查合格，重线检查也没有重叠。"""
    msp.add_lwpolyline([(0, 0), (240, 0), (240, 100), (0, 100)], close=True)


class TestDuplicateLines(unittest.TestCase):
    """用例 1~12：线段重叠、误报源、容差边界。"""

    def test_exact_duplicate(self):
        """1. 两条完全重复 LINE（同图层）→ fail，rule=dup，线段组数 ≥ 1。"""

        def build(msp):
            msp.add_line((0, 0), (100, 0))
            msp.add_line((0, 0), (100, 0))

        with tempfile.TemporaryDirectory() as td:
            issues = _check(make_dxf(td, "M-ct-.dxf", build))

        self.assertEqual([i.rule for i in issues], ["dup"])
        self.assertGreaterEqual(_seg_groups(issues[0].message), 1)
        self.assertEqual(_seg_groups(issues[0].message), 1)
        self.assertTrue(issues[0].points)

    def test_partial_overlap(self):
        """2. 部分搭接（0→10 与 5→15）→ fail。"""

        def build(msp):
            msp.add_line((0, 0), (10, 0))
            msp.add_line((5, 0), (15, 0))

        with tempfile.TemporaryDirectory() as td:
            issues = _check(make_dxf(td, "M-ct-.dxf", build))

        self.assertEqual([i.rule for i in issues], ["dup"])
        self.assertEqual(_seg_groups(issues[0].message), 1)

    def test_contains(self):
        """3. 包含（0→10 与 2→8）→ fail。"""

        def build(msp):
            msp.add_line((0, 0), (10, 0))
            msp.add_line((2, 0), (8, 0))

        with tempfile.TemporaryDirectory() as td:
            issues = _check(make_dxf(td, "M-ct-.dxf", build))

        self.assertEqual([i.rule for i in issues], ["dup"])
        self.assertEqual(_seg_groups(issues[0].message), 1)

    def test_touching_endpoints_pass(self):
        """4. 仅端点相接（0→10 与 10→20）→ pass（最高优先级防误报用例）。"""

        def build(msp):
            msp.add_line((0, 0), (10, 0))
            msp.add_line((10, 0), (20, 0))

        with tempfile.TemporaryDirectory() as td:
            issues = _check(make_dxf(td, "M-ct-.dxf", build))

        self.assertEqual(issues, [])

    def test_parallel_not_collinear_pass(self):
        """5. 平行不共线（间距 0.5mm）→ pass。"""

        def build(msp):
            msp.add_line((0, 0), (10, 0))
            msp.add_line((0, 0.5), (10, 0.5))

        with tempfile.TemporaryDirectory() as td:
            issues = _check(make_dxf(td, "M-ct-.dxf", build))

        self.assertEqual(issues, [])

    def test_reversed_duplicate(self):
        """6. 反向重复（A→B 与 B→A）→ fail。"""

        def build(msp):
            msp.add_line((0, 0), (10, 0))
            msp.add_line((10, 0), (0, 0))

        with tempfile.TemporaryDirectory() as td:
            issues = _check(make_dxf(td, "M-ct-.dxf", build))

        self.assertEqual([i.rule for i in issues], ["dup"])
        self.assertEqual(_seg_groups(issues[0].message), 1)

    def test_cross_layer_duplicate(self):
        """7. 跨图层重复 LINE → fail（跨层也算重线）。"""

        def build(doc):
            doc.layers.add("L1")
            doc.layers.add("L2")
            msp = doc.modelspace()
            msp.add_line((0, 0), (10, 0), dxfattribs={"layer": "L1"})
            msp.add_line((0, 0), (10, 0), dxfattribs={"layer": "L2"})

        with tempfile.TemporaryDirectory() as td:
            issues = _check(make_dxf_doc(td, "M-ct-.dxf", build))

        self.assertEqual([i.rule for i in issues], ["dup"])
        self.assertEqual(_seg_groups(issues[0].message), 1)

    def test_polyline_segment_vs_line(self):
        """8. LWPOLYLINE 某段与独立 LINE 重合 → fail（跨实体类型）。"""

        def build(msp):
            msp.add_lwpolyline([(0, 0), (20, 0), (20, 20)])
            msp.add_line((5, 0), (15, 0))

        with tempfile.TemporaryDirectory() as td:
            issues = _check(make_dxf(td, "M-ct-.dxf", build))

        self.assertEqual([i.rule for i in issues], ["dup"])
        self.assertEqual(_seg_groups(issues[0].message), 1)

    def test_shared_edge_between_polylines(self):
        """9. 两条不同多段线共享一条边 → fail。"""

        def build(msp):
            msp.add_lwpolyline([(0, 0), (40, 0), (40, 20)], close=True)
            msp.add_lwpolyline([(0, 0), (40, 0), (0, 20)], close=True)

        with tempfile.TemporaryDirectory() as td:
            issues = _check(make_dxf(td, "M-ct-.dxf", build))

        self.assertEqual([i.rule for i in issues], ["dup"])
        self.assertEqual(_seg_groups(issues[0].message), 1)

    def test_whole_polyline_copied_counts_one_group(self):
        """10. 整条闭合多顶点多段线零偏移复制 → fail，且只计 1 组（实体对计数）。"""

        def build(msp):
            points = [(0, 0), (60, 0), (60, 30), (50, 30), (50, 10),
                      (10, 10), (10, 30), (0, 30)]
            msp.add_lwpolyline(points, close=True)
            msp.add_lwpolyline(points, close=True)

        with tempfile.TemporaryDirectory() as td:
            issues = _check(make_dxf(td, "M-ct-.dxf", build))

        self.assertEqual([i.rule for i in issues], ["dup"])
        self.assertEqual(_seg_groups(issues[0].message), 1)
        self.assertEqual(len(issues[0].points), 1)

    def test_closed_two_vertex_polyline_pass(self):
        """11. 2 顶点闭合多段线单独存在 → pass（实体内往返段去重）。"""

        def build(msp):
            msp.add_lwpolyline([(0, 0), (10, 5)], close=True)
            msp.add_lwpolyline([(20, 0), (30, 5)], close=True)

        with tempfile.TemporaryDirectory() as td:
            issues = _check(make_dxf(td, "M-ct-.dxf", build))

        self.assertEqual(issues, [])

    def test_tolerance_half_thousandth_fails(self):
        """12a. 端点偏移 0.0005mm 的准重复 → fail（容差 0.001mm 内）。"""

        def build(msp):
            msp.add_line((0, 0), (10, 0))
            msp.add_line((0, 0.0005), (10, 0.0005))

        with tempfile.TemporaryDirectory() as td:
            issues = _check(make_dxf(td, "M-ct-.dxf", build))

        self.assertEqual([i.rule for i in issues], ["dup"])
        self.assertEqual(_seg_groups(issues[0].message), 1)

    def test_tolerance_two_thousandths_pass(self):
        """12b. 端点偏移 0.002mm → pass（超出容差）。"""

        def build(msp):
            msp.add_line((0, 0), (10, 0))
            msp.add_line((0, 0.002), (10, 0.002))

        with tempfile.TemporaryDirectory() as td:
            issues = _check(make_dxf(td, "M-ct-.dxf", build))

        self.assertEqual(issues, [])


class TestDuplicateArcs(unittest.TestCase):
    """用例 13~17：圆/弧重叠、跨图层、角度回绕、bulge 弧。"""

    def test_same_layer_duplicate_circle(self):
        """13a. 同图层重复圆 → fail。"""

        def build(msp):
            msp.add_circle((50, 50), 0.5)
            msp.add_circle((50, 50), 0.5)

        with tempfile.TemporaryDirectory() as td:
            issues = _check(make_dxf(td, "M-ct-.dxf", build))

        self.assertEqual([i.rule for i in issues], ["dup"])
        self.assertEqual(_arc_groups(issues[0].message), 1)

    def test_cross_layer_duplicate_circle(self):
        """13b. 跨图层重复圆（gko-/mk- MARK 圆）→ fail。"""

        def build(doc):
            doc.layers.add("gko-")
            doc.layers.add("mk-")
            msp = doc.modelspace()
            msp.add_circle((50, 50), 0.5, dxfattribs={"layer": "gko-"})
            msp.add_circle((50, 50), 0.5, dxfattribs={"layer": "mk-"})

        with tempfile.TemporaryDirectory() as td:
            issues = _check(make_dxf_doc(td, "M-gko-.dxf", build))

        self.assertEqual([i.rule for i in issues], ["dup"])
        self.assertEqual(_arc_groups(issues[0].message), 1)

    def test_same_center_different_radius_pass(self):
        """14. 同圆心不同半径（差 > 0.001）→ pass。"""

        def build(msp):
            msp.add_circle((50, 50), 0.5)
            msp.add_circle((50, 50), 0.502)

        with tempfile.TemporaryDirectory() as td:
            issues = _check(make_dxf(td, "M-ct-.dxf", build))

        self.assertEqual(issues, [])

    def test_arcs_overlap_fail(self):
        """15a. 同圆两弧角度重叠 → fail。"""

        def build(msp):
            msp.add_arc((0, 0), 10, 0, 90)
            msp.add_arc((0, 0), 10, 45, 135)

        with tempfile.TemporaryDirectory() as td:
            issues = _check(make_dxf(td, "M-ct-.dxf", build))

        self.assertEqual([i.rule for i in issues], ["dup"])
        self.assertEqual(_arc_groups(issues[0].message), 1)

    def test_arcs_touching_endpoints_pass(self):
        """15b. 同圆两弧仅端点相接 → pass。"""

        def build(msp):
            msp.add_arc((0, 0), 10, 0, 90)
            msp.add_arc((0, 0), 10, 90, 180)

        with tempfile.TemporaryDirectory() as td:
            issues = _check(make_dxf(td, "M-ct-.dxf", build))

        self.assertEqual(issues, [])

    def test_arcs_wrap_zero_degree_fail(self):
        """15c. 跨 0° 回绕重叠（350°→10° 与 5°→20°）→ fail。"""

        def build(msp):
            msp.add_arc((0, 0), 10, 350, 10)
            msp.add_arc((0, 0), 10, 5, 20)

        with tempfile.TemporaryDirectory() as td:
            issues = _check(make_dxf(td, "M-ct-.dxf", build))

        self.assertEqual([i.rule for i in issues], ["dup"])
        self.assertEqual(_arc_groups(issues[0].message), 1)

    def test_full_circle_vs_arc_fail(self):
        """16. 整圆 + 同圆弧 → fail。"""

        def build(msp):
            msp.add_circle((30, 30), 10)
            msp.add_arc((30, 30), 10, 30, 120)

        with tempfile.TemporaryDirectory() as td:
            issues = _check(make_dxf(td, "M-ct-.dxf", build))

        self.assertEqual([i.rule for i in issues], ["dup"])
        self.assertEqual(_arc_groups(issues[0].message), 1)

    def test_bulge_arc_vs_arc(self):
        """17. 多段线 bulge 弧段与独立 ARC 重合 → fail（bulge 换算正确性）。"""

        def build(msp):
            msp.add_lwpolyline([(0, 0, 0, 0, 1.0), (10, 0, 0, 0, 0.0)])
            msp.add_arc((5, 0), 5, 180, 360)

        with tempfile.TemporaryDirectory() as td:
            issues = _check(make_dxf(td, "M-ct-.dxf", build))

        self.assertEqual([i.rule for i in issues], ["dup"])
        self.assertEqual(_arc_groups(issues[0].message), 1)
        self.assertEqual(_seg_groups(issues[0].message), 0)


class TestDuplicateScope(unittest.TestCase):
    """用例 18~19 与错误路径：可见性口径、非目标几何。"""

    def test_hidden_layer_duplicate_ignored(self):
        """18. 关闭图层上的重复线不参与（只查可见图形）→ pass。"""

        def build(doc):
            doc.layers.add("HID")
            doc.layers.get("HID").off()
            msp = doc.modelspace()
            msp.add_line((0, 0), (40, 0))
            msp.add_line((0, 0), (40, 0), dxfattribs={"layer": "HID"})

        with tempfile.TemporaryDirectory() as td:
            issues = _check(make_dxf_doc(td, "M-ct-.dxf", build))

        self.assertEqual(issues, [])

    def test_spline_not_participating(self):
        """19. SPLINE 不参与判定、不报覆盖不足；正常线段仍判定 → pass。"""

        def build(msp):
            msp.add_spline([(0, 0), (5, 5), (10, 0)])
            msp.add_spline([(0, 0), (5, 5), (10, 0)])
            msp.add_line((0, 10), (20, 10))

        with tempfile.TemporaryDirectory() as td:
            issues = _check(make_dxf(td, "M-ct-.dxf", build))

        self.assertEqual(issues, [])

    def test_spline_only_reports_no_geometry(self):
        """19b. 只有 SPLINE 时无任何参与实体 → error（不静默空结果）。"""

        def build(msp):
            msp.add_spline([(0, 0), (5, 5), (10, 0)])

        with tempfile.TemporaryDirectory() as td:
            issues = _check(make_dxf(td, "M-ct-.dxf", build))

        self.assertEqual([i.rule for i in issues], ["error"])
        self.assertIn("没有可识别的图形", issues[0].message)

    def test_points_capped_at_20(self):
        """2.6. points 上限 20：30 组重复圆只圈出 20 处。"""

        def build(msp):
            for i in range(30):
                msp.add_circle((i * 5.0, 0), 0.5)
                msp.add_circle((i * 5.0, 0), 0.5)

        with tempfile.TemporaryDirectory() as td:
            issues = _check(make_dxf(td, "M-ct-.dxf", build))

        self.assertEqual([i.rule for i in issues], ["dup"])
        self.assertEqual(_arc_groups(issues[0].message), 30)
        self.assertEqual(len(issues[0].points), duplicates.DUP_PREVIEW_MAX)


class TestDuplicateService(unittest.TestCase):
    """用例 20：service 明细（全 JG 范围、解析失败 skip）。"""

    def test_jg_detail_present_and_pass(self):
        """20a. JG 文件明细里出现「重线检查」且合格。"""
        with tempfile.TemporaryDirectory() as td:
            res = _run_service(make_dxf(td, "M-ct-.dxf", _clean_board))

        by_name = {c.name: c for c in res.checks}
        self.assertIn(CHECK_NAMES["dup"], by_name)
        self.assertEqual(by_name[CHECK_NAMES["dup"]].verdict, "pass")
        self.assertIn("未发现重线", by_name[CHECK_NAMES["dup"]].evidence)

    def test_jg_detail_fail(self):
        """20b. 重线时明细判 fail 并带证据。"""

        def build(msp):
            _clean_board(msp)
            msp.add_line((0, 10), (30, 10))
            msp.add_line((0, 10), (30, 10))

        with tempfile.TemporaryDirectory() as td:
            res = _run_service(make_dxf(td, "M-ct-.dxf", build))

        by_name = {c.name: c for c in res.checks}
        self.assertEqual(by_name[CHECK_NAMES["dup"]].verdict, "fail")
        self.assertIn("存在重线", by_name[CHECK_NAMES["dup"]].evidence)

    def test_parse_failure_marks_skip(self):
        """20c. 解析失败文件该项 skip。"""
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "M-ct-bad.dxf"
            p.write_text("not a dxf", encoding="utf-8")
            res = _run_service(p)

        by_name = {c.name: c for c in res.checks}
        self.assertIn(CHECK_NAMES["dup"], by_name)
        self.assertEqual(by_name[CHECK_NAMES["dup"]].verdict, "skip")
        self.assertIn("文件解析失败", by_name[CHECK_NAMES["dup"]].reason)

    def test_gko_skipped_pi_checked(self):
        """20d. gko 不做重线检查（skip 并写明原因）；pi 等其它 JG 文件执行。"""
        with tempfile.TemporaryDirectory() as td:
            gko = _run_service(make_dxf(td, "M-gko-.dxf", _clean_board))
        by_name = {c.name: c for c in gko.checks}
        self.assertIn(CHECK_NAMES["dup"], by_name)
        self.assertEqual(by_name[CHECK_NAMES["dup"]].verdict, "skip")
        self.assertIn("GKO", by_name[CHECK_NAMES["dup"]].reason)

        with tempfile.TemporaryDirectory() as td:
            pi = _run_service(make_dxf(td, "M-pi-b-.dxf", _clean_board))
        by_name = {c.name: c for c in pi.checks}
        self.assertIn(CHECK_NAMES["dup"], by_name)
        self.assertEqual(by_name[CHECK_NAMES["dup"]].verdict, "pass")


class TestDuplicatePerformance(unittest.TestCase):
    """用例 21：分桶算法非 O(n²) 的性能冒烟。"""

    def test_3000_segments_under_two_seconds(self):
        def build(msp):
            for i in range(3000):
                x = (i % 60) * 4.0
                y = (i // 60) * 4.0
                msp.add_line((x, y), (x + 2.0, y))

        with tempfile.TemporaryDirectory() as td:
            path = make_dxf(td, "M-ct-perf.dxf", build)
            started = time.time()
            issues = _check(path)
            elapsed = time.time() - started

        self.assertEqual(issues, [])
        self.assertLess(elapsed, 2.0, "3000 段耗时 %.2fs，疑似退化为 O(n²)" % elapsed)


if __name__ == "__main__":
    unittest.main()

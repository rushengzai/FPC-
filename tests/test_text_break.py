"""文字打散检查（text_break）与 YM-1 顶层镜像扩展。

覆盖开发任务书第 5 节的 1~14 类用例；第 15 类“既有测试全量通过”由全量测试
结果保证。夹具按任务书要求：顶部小圆放在 y≈96~99、线路放在 y≤80，保证
6mm 顶部带与线路区分离。
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core import checks
from core.models import CHECK_NAMES
from core.service import check_items
from helpers import make_dxf, make_dxf_doc


def _routing(msp):
    """线路区：最高 y=80，与顶部文字带留出 6mm 以上空隙。"""
    msp.add_lwpolyline([(0, 0), (240, 0), (240, 80), (0, 80)])


def _circles(msp, count=40, x0=10.0, y0=96.0, radius=0.2):
    """顶部点阵字：每个字符 8 个小圆（2 列 × 4 行），字符间距 4mm。

    保留原夹具的数量语义（默认 40 圆 = 5 个字符），但改成有笔画占位、
    字符边界明确的点阵字，避免均匀孔阵被当作文字正例。
    """
    for i in range(count):
        char = i // 8
        k = i % 8
        msp.add_circle((x0 + char * 4.0 + (k % 2) * 0.5,
                        y0 + (k // 2) * 0.5), radius)


def _load(path):
    doc, error = checks.load_dxf(path)
    if error is not None:
        raise error
    return doc


def _line_glyph(msp):
    """顶部线条字形（LWPOLYLINE + LINE + ARC 拼的框形笔画），没有小圆。"""
    msp.add_lwpolyline([(10, 96), (40, 96), (40, 99), (10, 99)], close=True)
    msp.add_line((50, 96), (80, 99))
    msp.add_arc((95, 97.5), 1.5, 0, 180)


def _edge_glyph(msp, side="top", radius=0.25):
    """五字符、0.6mm 步距、1.2mm 字距的板边点阵字。"""
    msp.add_lwpolyline([(0, 0), (250, 0), (250, 150), (0, 150)], close=True)
    if radius <= 0.1:
        x_step, y_step = 0.3, 0.45
        pattern = [(x * x_step, y * y_step)
                   for x in range(4) for y in range(4)]
        char_count, char_step = 9, 1.8
    else:
        x_step = y_step = 0.6
        pattern = [(x * x_step, y * y_step) for x, y in (
            (0, 0), (1, 0), (0, 1), (1, 1), (0, 2), (1, 2), (0, 3), (1, 3))]
        char_count, char_step = 5, 3.0
    points = []
    for char in range(char_count):
        points.extend((x + char * char_step, y) for x, y in pattern)
    if side == "top":
        points = [(x + 100.0, y + 145.0) for x, y in points]
    elif side == "bottom":
        points = [(x + 100.0, y + 1.0) for x, y in points]
    elif side == "left":
        points = [(y + 1.0, x + 60.0) for x, y in points]
    else:
        points = [(y + 245.0, x + 60.0) for x, y in points]
    for x, y in points:
        msp.add_circle((x, y), radius)


class TestTextBreakRule(unittest.TestCase):
    """用例 1~10：判定顺序、顶部带统计、大圆容忍、错误路径。"""

    def test_text_entity_fails(self):
        """1. 顶部 TEXT 实体 → fail，points 非空。"""

        def build(msp):
            _routing(msp)
            msp.add_text("MB CT- -FK", height=4.2, dxfattribs={"insert": (10, 95)})

        with tempfile.TemporaryDirectory() as td:
            p = make_dxf(td, "M-ct-.dxf", build)
            issues = checks.check_text_break(p)

        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0].rule, "text_break")
        self.assertIn("未打散", issues[0].message)
        self.assertTrue(issues[0].points)

    def test_mtext_fails(self):
        """2. MTEXT 实体（不限顶部）→ fail。"""

        def build(msp):
            _routing(msp)
            msp.add_mtext("MB CT- -FK", dxfattribs={"char_height": 4.2, "insert": (10, 40)})

        with tempfile.TemporaryDirectory() as td:
            p = make_dxf(td, "M-ct-.dxf", build)
            issues = checks.check_text_break(p)

        self.assertEqual([i.rule for i in issues], ["text_break"])
        self.assertIn("TEXT/MTEXT", issues[0].message)

    def test_text_in_block_fails(self):
        """3. TEXT 在块内（INSERT 引用）→ fail，验证虚拟实体展开路径。"""

        def build(doc):
            block = doc.blocks.new("TXTB")
            block.add_text("MB CT- -FK", height=4.2, dxfattribs={"insert": (0, 0)})
            msp = doc.modelspace()
            _routing(msp)
            msp.add_blockref("TXTB", (10, 96))

        with tempfile.TemporaryDirectory() as td:
            p = make_dxf_doc(td, "M-ct-block.dxf", build)
            issues = checks.check_text_break(p)

        self.assertEqual([i.rule for i in issues], ["text_break"])
        self.assertIn("未打散", issues[0].message)

    def test_hidden_text_ignored(self):
        """4. TEXT 在关闭图层 + 顶部正常小圆群 → pass（可见性口径）。"""

        def build(doc):
            doc.layers.new("HID")
            doc.layers.get("HID").off()
            msp = doc.modelspace()
            _routing(msp)
            _circles(msp)
            msp.add_text("OLD", height=4.2,
                         dxfattribs={"layer": "HID", "insert": (10, 96)})

        with tempfile.TemporaryDirectory() as td:
            p = make_dxf_doc(td, "M-ct-hidden.dxf", build)
            issues, evidence = checks.check_text_break_doc(_load(p))

        self.assertEqual(issues, [])
        self.assertIn("40", evidence)

    def test_top_circles_pass(self):
        """5. 顶部 40 个 r=0.2 小圆 + 下方线路 → pass，evidence 含数量。"""

        def build(msp):
            _routing(msp)
            _circles(msp)

        with tempfile.TemporaryDirectory() as td:
            p = make_dxf(td, "M-cb-.dxf", build)
            issues, evidence = checks.check_text_break_doc(_load(p))

        self.assertEqual(issues, [])
        self.assertIn("40", evidence)
        self.assertIn("空心小圆", evidence)

    def test_line_glyph_fails(self):
        """6. 顶部线条字形、无小圆 → fail，消息含“不是空心小圆组成”。"""

        def build(msp):
            _routing(msp)
            _line_glyph(msp)

        with tempfile.TemporaryDirectory() as td:
            p = make_dxf(td, "M-ym-1-.dxf", build)
            issues = checks.check_text_break(p)

        self.assertEqual([i.rule for i in issues], ["text_break"])
        self.assertIn("不是空心小圆组成", issues[0].message)

    def test_routing_only_fails(self):
        """7. 只有线路、无任何文字 → fail。"""

        with tempfile.TemporaryDirectory() as td:
            p = make_dxf(td, "M-ct-.dxf", _routing)
            issues = checks.check_text_break(p)

        self.assertEqual([i.rule for i in issues], ["text_break"])
        self.assertIn("不是空心小圆组成", issues[0].message)

    def test_large_circles_tolerated(self):
        """8. 顶部小圆群 + 顶部两侧大圆（仿 MB 定位孔）→ pass。"""

        def build(msp):
            _routing(msp)
            _circles(msp)
            msp.add_circle((5, 97), 1.0)
            msp.add_circle((235, 97), 1.0)

        with tempfile.TemporaryDirectory() as td:
            p = make_dxf(td, "M-ym1-.dxf", build)
            issues, evidence = checks.check_text_break_doc(_load(p))

        self.assertEqual(issues, [])
        self.assertIn("40", evidence)

    def test_circles_outside_top_band_not_counted(self):
        """9. 40 个 0.2 小圆全部在线路区、顶部线条 → fail（过孔不误判）。"""

        def build(msp):
            _line_glyph(msp)
            _routing(msp)
            _circles(msp, count=40, y0=40.0)

        with tempfile.TemporaryDirectory() as td:
            p = make_dxf(td, "M-cb-.dxf", build)
            issues = checks.check_text_break(p)

        self.assertEqual([i.rule for i in issues], ["text_break"])
        self.assertIn("仅 0 个", issues[0].message)

    def test_fewer_than_minimum_fails(self):
        """10. 顶部仅 10 个小圆（<30）→ fail。"""

        def build(msp):
            _routing(msp)
            _circles(msp, count=10)

        with tempfile.TemporaryDirectory() as td:
            p = make_dxf(td, "M-ct-.dxf", build)
            issues = checks.check_text_break(p)

        self.assertEqual([i.rule for i in issues], ["text_break"])
        self.assertIn("仅 10 个", issues[0].message)

    def test_empty_file_reports_error(self):
        """错误路径：没有可识别图形 → error（禁止静默空结果）。"""

        with tempfile.TemporaryDirectory() as td:
            p = make_dxf(td, "M-ct-empty.dxf", lambda msp: None)
            issues = checks.check_text_break(p)

        self.assertEqual([i.rule for i in issues], ["error"])
        self.assertIn("没有可识别的图形", issues[0].message)

    def test_coverage_gap_reports_error(self):
        """错误路径：块引用无法展开（覆盖不足）→ error。"""

        def build(msp):
            msp.add_blockref("MISSING", (0, 0))

        with tempfile.TemporaryDirectory() as td:
            p = make_dxf(td, "M-ct-missing.dxf", build)
            issues = checks.check_text_break(p)

        self.assertEqual([i.rule for i in issues], ["error"])
        self.assertIn("图形覆盖不足", issues[0].message)
        self.assertIn("文字打散检查需人工确认", issues[0].message)

    def test_r025_realistic_glyph_passes_with_decoy_holes(self):
        def build(msp):
            _edge_glyph(msp, "top", 0.25)
            for radius in (0.5, 0.75, 1.5):
                msp.add_circle((20.0 + radius, 75.0), radius)

        with tempfile.TemporaryDirectory() as td:
            path = make_dxf(td, "M-ct-r025.dxf", build)
            issues, evidence = checks.check_text_break_doc(_load(path))
        self.assertEqual(issues, [])
        self.assertIn("r=0.25mm", evidence)
        self.assertIn("空心小圆", evidence)
        self.assertIn("40", evidence)

    def test_boundary_marker_radii_pass_and_out_of_range_radii_fail(self):
        for radius in (0.10, 0.35):
            with self.subTest(radius=radius), tempfile.TemporaryDirectory() as td:
                path = make_dxf(td, "M-ct-boundary.dxf",
                                lambda msp, r=radius: _edge_glyph(msp, "top", r))
                self.assertEqual(checks.check_text_break(path), [])
        for radius in (0.05, 0.50):
            with self.subTest(radius=radius), tempfile.TemporaryDirectory() as td:
                path = make_dxf(td, "M-ct-outside.dxf",
                                lambda msp, r=radius: _edge_glyph(msp, "top", r))
                self.assertTrue(checks.check_text_break(path))

    def test_all_four_board_edges_are_supported(self):
        for side in ("top", "bottom", "left", "right"):
            with self.subTest(side=side), tempfile.TemporaryDirectory() as td:
                path = make_dxf(td, "M-ct-%s.dxf" % side,
                                lambda msp, s=side: _edge_glyph(msp, s, 0.25))
                issues, evidence = checks.check_text_break_doc(_load(path))
            self.assertEqual(issues, [])
            self.assertIn({"top": "顶部横排", "bottom": "底部横排",
                           "left": "左侧竖排", "right": "右侧竖排"}[side], evidence)

    def test_unsorted_edge_uniform_holes_report_regular_grid_reason(self):
        def build(msp):
            msp.add_lwpolyline([(0, 0), (250, 0), (250, 180), (0, 180)], close=True)
            points = [(20 + index * 3.0, 168.0) for index in range(34)]
            points.append((50.0, 157.0))
            for point in [points[0]] + points[2:-1] + [points[1], points[-1]]:
                msp.add_circle(point, 0.25)

        with tempfile.TemporaryDirectory() as td:
            path = make_dxf(td, "M-ct-unsorted-edge.dxf", build)
            issues = checks.check_text_break(path)

        self.assertEqual([issue.rule for issue in issues], ["text_break"])
        self.assertIn("35 个空心小圆", issues[0].message)
        self.assertIn("没有字符结构", issues[0].message)

    def test_interior_and_uniform_or_sparse_holes_fail(self):
        def interior(msp):
            msp.add_lwpolyline([(0, 0), (250, 0), (250, 150), (0, 150)], close=True)
            for i in range(40):
                msp.add_circle((100.0 + (i % 8) * 0.6, 60.0 + (i // 8) * 0.6), 0.25)

        def uniform(msp):
            msp.add_lwpolyline([(0, 0), (250, 0), (250, 150), (0, 150)], close=True)
            for i in range(10):
                for j in range(5):
                    msp.add_circle((100.0 + i * 1.2, 145.0 + j * 0.5), 0.25)

        def sparse(msp):
            msp.add_lwpolyline([(0, 0), (250, 0), (250, 150), (0, 150)], close=True)
            for i in range(40):
                msp.add_circle((5.0 + i * 5.0, 145.0), 0.25)

        for build in (interior, uniform, sparse):
            with self.subTest(build=build.__name__), tempfile.TemporaryDirectory() as td:
                path = make_dxf(td, "M-ct-negative.dxf", build)
                issues = checks.check_text_break(path)
            self.assertEqual([issue.rule for issue in issues], ["text_break"])

    def test_visible_text_fails_even_with_valid_glyphs(self):
        def build(msp):
            _edge_glyph(msp, "top", 0.25)
            msp.add_text("UNEXPLODED", height=4.0, dxfattribs={"insert": (20, 120)})

        with tempfile.TemporaryDirectory() as td:
            path = make_dxf(td, "M-ct-text-and-glyph.dxf", build)
            issues = checks.check_text_break(path)
        self.assertEqual([issue.rule for issue in issues], ["text_break"])
        self.assertIn("TEXT/MTEXT", issues[0].message)


class TestTextBreakServiceScope(unittest.TestCase):
    """用例 11~12：触发范围与解析失败明细。"""

    @staticmethod
    def _build(msp):
        _routing(msp)
        _circles(msp)

    def _detail(self, td, name):
        p = make_dxf(td, name, self._build)
        result = check_items([("M", "A0", p, "jg", [])], False, None)[0]
        return {c.name: c for c in result.checks}[CHECK_NAMES["text_break"]]

    def test_ct_cb_ym_variants_run(self):
        """11a. ct / cb / ym-1 / ym1 / ym-2 / Sym-1 变体均执行检查。"""
        with tempfile.TemporaryDirectory() as td:
            for name in ("xx-ct-.dxf", "xx-cb-.dxf", "xx-ym-1-.dxf",
                         "xx-ym1-.dxf", "xx-ym-2-.dxf", "Sym-1.dxf"):
                with self.subTest(name=name):
                    detail = self._detail(td, name)
                    self.assertEqual(detail.verdict, "pass", name)
                    self.assertIn("40", detail.evidence)

    def test_other_jg_files_skip(self):
        """11b. gko / pi-b 等其余 JG 文件 skip，reason 正确。"""
        with tempfile.TemporaryDirectory() as td:
            for name in ("xx-gko2-.dxf", "xx-pi-b-.dxf"):
                with self.subTest(name=name):
                    detail = self._detail(td, name)
                    self.assertEqual(detail.verdict, "skip")
                    self.assertEqual(detail.reason, "非 CT/CB/YM 文件，不检查文字打散")

    def test_parse_failure_detail_has_skip(self):
        """12. 解析失败文件的明细含“文字打散检查”skip 项。"""
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "M-ct-bad.dxf"
            p.write_text("this is not a dxf file", encoding="utf-8")
            result = check_items([("M", "A0", p, "jg", [])], False, None)[0]

        self.assertEqual(result.status, "error")
        by_name = {c.name: c for c in result.checks}
        detail = by_name[CHECK_NAMES["text_break"]]
        self.assertEqual(detail.verdict, "skip")
        self.assertIn("文件解析失败", detail.reason)


class TestTopMirrorYm1(unittest.TestCase):
    """用例 13~14：YM-1 纳入顶层镜像；YM-2 / GKO 回归。"""

    @staticmethod
    def _build(negative):
        def build(msp):
            if negative:
                msp.add_lwpolyline([(-240, 0), (-10, 0), (-10, 200)])
                msp.add_circle((-240, 50), 0.5)
                msp.add_circle((-10, 50), 0.5)
                _circles(msp, x0=-200.0)
            else:
                msp.add_lwpolyline([(10, 0), (240, 0), (240, 200)])
                msp.add_circle((10, 50), 0.5)
                msp.add_circle((240, 50), 0.5)
                _circles(msp, x0=200.0)
        return build

    def _result(self, td, name, negative):
        p = make_dxf(td, name, self._build(negative))
        return check_items([("M", "A0", p, "jg", [])], False, None)[0]

    def test_ym1_top_mirror_pass(self):
        """13a. ym-1 图形在 x 正区 + 文字小圆在右 → 顶层镜像 pass。"""
        with tempfile.TemporaryDirectory() as td:
            result = self._result(td, "M-ym-1-.dxf", negative=False)
        by_name = {c.name: c for c in result.checks}
        self.assertEqual(by_name[CHECK_NAMES["ct_mirror"]].verdict, "pass")
        self.assertIn("位置判定正常", by_name[CHECK_NAMES["ct_mirror"]].evidence)

    def test_ym1_top_mirror_fail(self):
        """13b. ym-1 图形全在 x 负区 → 顶层镜像 fail（rule=ct_mirror，前缀正确）。"""
        with tempfile.TemporaryDirectory() as td:
            result = self._result(td, "M-ym-1-.dxf", negative=True)
        self.assertEqual(result.status, "bad")
        self.assertEqual(result.issues[0].rule, "ct_mirror")
        self.assertTrue(result.issues[0].message.startswith("顶层镜像"))

    def test_ym2_keeps_bottom_mirror_and_skips_top(self):
        """14a. ym-2 仍走底层镜像；顶层镜像 skip 且 reason 正确。"""

        def build(msp):
            msp.add_lwpolyline([(-240, 0), (-10, 0), (-10, 200)])
            msp.add_circle((-240, 50), 0.5)
            msp.add_circle((-10, 50), 0.5)
            _circles(msp, x0=-200.0)

        with tempfile.TemporaryDirectory() as td:
            p = make_dxf(td, "M-ym-2-.dxf", build)
            result = check_items([("M", "A0", p, "jg", [])], False, None)[0]
        by_name = {c.name: c for c in result.checks}
        self.assertEqual(by_name[CHECK_NAMES["mirror"]].verdict, "pass")
        self.assertEqual(by_name[CHECK_NAMES["ct_mirror"]].verdict, "skip")
        self.assertEqual(by_name[CHECK_NAMES["ct_mirror"]].reason,
                         "非顶层文件（CT/YM-1），不检查顶层镜像")

    def test_gko_skips_top_mirror(self):
        """14b. gko 仍 skip 顶层镜像（回归）。"""

        def build(msp):
            _routing(msp)
            _circles(msp)

        with tempfile.TemporaryDirectory() as td:
            p = make_dxf(td, "M-gko2-.dxf", build)
            result = check_items([("M", "A0", p, "jg", [])], False, None)[0]
        by_name = {c.name: c for c in result.checks}
        self.assertEqual(by_name[CHECK_NAMES["ct_mirror"]].verdict, "skip")
        self.assertEqual(by_name[CHECK_NAMES["ct_mirror"]].reason,
                         "非顶层文件（CT/YM-1），不检查顶层镜像")


if __name__ == "__main__":
    unittest.main()

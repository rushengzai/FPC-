"""P1-4.1 整板判定图层口径：可见性过滤 + 三档判定。

对应开发任务书《整板判定图层口径（P1-4.1）》第 6 节的 15 类用例：
1  报告复现样例（关闭图层 245mm）      2  同上但图层冻结
3  可见图形够宽时隐藏图形不影响合格    4  可见单 PCS 不合格（宽度报可见宽度）
5  隐藏图形存在但全实体仍不足阈值      6  图形全部在关闭图层上
7  空文件保持原文案                    8  实体 invisible 非 0 不计入
9  INSERT 自身在关闭图层，整块不计入   10 块内 "0" 层继承 INSERT 有效图层
11 块内实体在自己的关闭图层上          12 嵌套块的继承链
13 被过滤实体不产生 unsupported        14 连带回归：底层镜像 / 实心
15 既有测试全量通过（不新增用例，见全量测试结果）
附加：合格路径只遍历一次、文字标记在关闭图层上按“标记缺失”处理（4.3 预期行为）。
"""

from __future__ import annotations

import tempfile
import unittest
from unittest import mock

from core import checks
from core.checks import board_array, dxf_io
from core.models import CHECK_NAMES
from core.service import check_items
from helpers import make_dxf_doc


def _closed(doc, name):
    """新建图层并关闭它（可见性过滤应跳过其上的实体）。"""
    doc.layers.new(name)
    doc.layers.get(name).off()


def _frozen(doc, name):
    """新建图层并冻结它（与关闭同属不可见）。"""
    doc.layers.new(name)
    doc.layers.get(name).freeze()


def _make(td, name, build):
    """生成夹具 DXF 并解析成 doc，返回 (路径, doc)。"""
    path = make_dxf_doc(td, name, build)
    doc, error = checks.load_dxf(path)
    if error is not None:
        raise error
    return path, doc


def _mark_invisible(path, handle):
    """在 DXF 文本里给指定句柄的实体补写组码 60（invisible=1）。

    ezdxf 1.1.4 的 DXFGraphic.export_acdb_entity 不导出 invisible 属性，
    用 ezdxf 写出的夹具无法自带该标志；这里按 DXF 标准在 ENTITIES 段该实体
    的 AcDbLine 子类标记前插入 60/1，读入后与 AutoCAD 导出的文件等价。
    """
    text = path.read_text(encoding="utf-8")
    head = text.index("\nENTITIES\n")
    start = text.index("  0\nLINE\n  5\n" + handle + "\n", head)
    marker = text.index("100\nAcDbLine\n", start)
    path.write_text(text[:marker] + " 60\n1\n" + text[marker:], encoding="utf-8")


def _width(doc, include_hidden=False):
    """包围盒宽度；没有可识别图形时返回 None。"""
    points = checks.visible_points(doc, include_hidden=include_hidden)
    if not points:
        return None
    xmin, _ymin, xmax, _ymax = checks.bbox(points)
    return xmax - xmin


class TestBoardVisibilityTiers(unittest.TestCase):
    """第 3 节三档判定 + 第 6 节 1-7、性能要求。"""

    def test_hidden_layer_wide_geometry_requires_confirmation(self):
        """用例 1：可见 100mm + 关闭图层 245mm → error 转人工确认。"""

        def build(doc):
            _closed(doc, "HID")
            msp = doc.modelspace()
            msp.add_line((0, 0), (100, 0))
            msp.add_line((0, 10), (245, 10), dxfattribs={"layer": "HID"})

        with tempfile.TemporaryDirectory() as td:
            p, doc = _make(td, "M-gko-.dxf", build)
            issues = checks.check_board_dxf(p)
            self.assertEqual([i.rule for i in issues], ["error"])
            self.assertIn("需人工确认", issues[0].message)
            self.assertIn("100.0mm", issues[0].message)
            self.assertIn("245.0mm", issues[0].message)
            self.assertEqual(_width(doc), 100.0)
            self.assertEqual(_width(doc, include_hidden=True), 245.0)
            # 服务层四态：error（无法判定），既不是 pass 也不是 fail
            result = check_items([("M", "A0", p, "jg", [])], False, None)[0]
            self.assertEqual(result.status, "error")
            board = [c for c in result.checks if c.name == CHECK_NAMES["board"]][0]
            self.assertEqual(board.verdict, "error")
            self.assertIn("需人工确认", board.evidence)

    def test_frozen_layer_wide_geometry_requires_confirmation(self):
        """用例 2：关闭换成冻结 → 同样 error。"""

        def build(doc):
            _frozen(doc, "FZ")
            msp = doc.modelspace()
            msp.add_line((0, 0), (100, 0))
            msp.add_line((0, 10), (245, 10), dxfattribs={"layer": "FZ"})

        with tempfile.TemporaryDirectory() as td:
            p, _doc = _make(td, "M-frozen.dxf", build)
            issues = checks.check_board_dxf(p)
            self.assertEqual([i.rule for i in issues], ["error"])
            self.assertIn("100.0mm", issues[0].message)
            self.assertIn("245.0mm", issues[0].message)
            self.assertIn("需人工确认", issues[0].message)

    def test_visible_wide_ignores_hidden_geometry(self):
        """用例 3：可见 245mm 已达标，隐藏图层更宽的图形不影响合格。"""

        def build(doc):
            _closed(doc, "HID")
            msp = doc.modelspace()
            msp.add_line((0, 0), (245, 0))
            msp.add_line((0, 10), (400, 10), dxfattribs={"layer": "HID"})

        with tempfile.TemporaryDirectory() as td:
            p, doc = _make(td, "M-wide.dxf", build)
            self.assertEqual(checks.check_board_dxf(p), [])
            issues, evidence = checks.check_board_doc(doc)
            self.assertEqual(issues, [])
            self.assertEqual(evidence, "宽度 245.0mm，满足整板 230mm 要求")

    def test_visible_narrow_without_hidden_fails(self):
        """用例 4：可见 100mm、没有隐藏图形 → 单 PCS 不合格，宽度报 100mm。"""

        def build(doc):
            doc.modelspace().add_line((0, 0), (100, 0))

        with tempfile.TemporaryDirectory() as td:
            p, _doc = _make(td, "M-pcs.dxf", build)
            issues = checks.check_board_dxf(p)
            self.assertEqual([i.rule for i in issues], ["board"])
            self.assertIn("100.0mm", issues[0].message)
            self.assertIn("250mm", issues[0].message)

    def test_hidden_geometry_below_threshold_still_fails(self):
        """用例 5：隐藏图形存在但全实体宽度仍 <230mm → fail，不是 error。"""

        def build(doc):
            _closed(doc, "HID")
            msp = doc.modelspace()
            msp.add_line((0, 0), (100, 0))
            msp.add_line((0, 10), (200, 10), dxfattribs={"layer": "HID"})

        with tempfile.TemporaryDirectory() as td:
            p, doc = _make(td, "M-pcs-hidden.dxf", build)
            issues = checks.check_board_dxf(p)
            self.assertEqual([i.rule for i in issues], ["board"])
            self.assertIn("100.0mm", issues[0].message)
            self.assertEqual(_width(doc, include_hidden=True), 200.0)

    def test_all_geometry_on_closed_layer_requires_confirmation(self):
        """用例 6：全部图形都在关闭图层上 → 可见为空，明确要求人工确认。"""

        def build(doc):
            _closed(doc, "HID")
            doc.modelspace().add_line((0, 0), (245, 0), dxfattribs={"layer": "HID"})

        with tempfile.TemporaryDirectory() as td:
            p, doc = _make(td, "M-all-hidden.dxf", build)
            issues = checks.check_board_dxf(p)
            self.assertEqual([i.rule for i in issues], ["error"])
            self.assertIn("可见图层上没有可识别的图形", issues[0].message)
            self.assertIn("需人工确认", issues[0].message)
            self.assertIsNone(_width(doc))
            self.assertEqual(_width(doc, include_hidden=True), 245.0)

    def test_empty_file_keeps_original_message(self):
        """用例 7：空文件保持现有“文件里没有可识别的图形”。"""

        with tempfile.TemporaryDirectory() as td:
            p, _doc = _make(td, "M-empty.dxf", lambda doc: None)
            issues = checks.check_board_dxf(p)
            self.assertEqual([i.rule for i in issues], ["error"])
            self.assertEqual(issues[0].message, "文件里没有可识别的图形")

    def test_pass_path_traverses_entities_once(self):
        """性能要求：合格只遍历一次；可见宽度不足才做第二遍全实体遍历。"""
        calls = []
        real = checks.iter_entities

        def counting(doc, *args, **kwargs):
            calls.append(kwargs.get("include_hidden", False))
            return real(doc, *args, **kwargs)

        def wide(doc):
            _closed(doc, "HID")
            msp = doc.modelspace()
            msp.add_line((0, 0), (245, 0))
            msp.add_line((0, 10), (400, 10), dxfattribs={"layer": "HID"})

        def narrow(doc):
            _closed(doc, "HID")
            msp = doc.modelspace()
            msp.add_line((0, 0), (100, 0))
            msp.add_line((0, 10), (245, 10), dxfattribs={"layer": "HID"})

        with tempfile.TemporaryDirectory() as td:
            wide_path, _wide_doc = _make(td, "M-wide.dxf", wide)
            narrow_path, _narrow_doc = _make(td, "M-narrow.dxf", narrow)
            calls.clear()
            with mock.patch.object(dxf_io, "iter_entities", counting), \
                    mock.patch.object(board_array, "iter_entities", counting):
                self.assertEqual(checks.check_board_dxf(wide_path), [])
            # 合格路径：可见图形一次；阵列漏图检查再遍历一次实体（定位孔走展开遍历，不经过 iter_entities）
            self.assertEqual(calls, [False, False])
            calls.clear()
            with mock.patch.object(dxf_io, "iter_entities", counting), \
                    mock.patch.object(board_array, "iter_entities", counting):
                self.assertEqual([i.rule for i in checks.check_board_dxf(narrow_path)], ["error"])
            self.assertEqual(calls, [False, True])


class TestVisibilityFilterRules(unittest.TestCase):
    """第 4.1 节逐条过滤规则 + 第 6 节 8-13。"""

    def test_invisible_entity_not_counted(self):
        """用例 8：图层开着但实体 invisible=1 → 不计入宽度（走完整文件读取路径）。"""

        def build(doc):
            msp = doc.modelspace()
            msp.add_line((0, 10), (150, 10))
            msp.add_line((0, 0), (100, 0))

        with tempfile.TemporaryDirectory() as td:
            p, doc = _make(td, "M-invisible.dxf", build)
            handle = str(list(doc.modelspace())[0].dxf.handle)
            _mark_invisible(p, handle)
            doc, error = checks.load_dxf(p)
            self.assertIsNone(error)
            hidden = list(doc.modelspace())[0]
            self.assertEqual(hidden.dxf.get("invisible", 0), 1)
            self.assertTrue(dxf_io._entity_hidden(doc, hidden, None))
            self.assertEqual(_width(doc), 100.0)
            self.assertEqual(_width(doc, include_hidden=True), 150.0)
            self.assertEqual(len(list(checks.iter_entities(doc))), 1)
            issues = checks.check_board_dxf(p)
            self.assertEqual([i.rule for i in issues], ["board"])
            self.assertIn("100.0mm", issues[0].message)

    def test_insert_on_closed_layer_skips_whole_block(self):
        """用例 9：INSERT 自身在关闭图层 → 整块不计入，块内开着的图层也不计入。"""

        def build(doc):
            _closed(doc, "HID")
            doc.layers.new("BVIS")
            block = doc.blocks.new("BLK")
            block.add_line((0, 0), (150, 0), dxfattribs={"layer": "BVIS"})
            msp = doc.modelspace()
            msp.add_line((0, 0), (100, 0))
            msp.add_blockref("BLK", (0, 0), dxfattribs={"layer": "HID"})

        with tempfile.TemporaryDirectory() as td:
            p, doc = _make(td, "M-insert-hidden.dxf", build)
            issues = checks.check_board_dxf(p)
            self.assertEqual([i.rule for i in issues], ["board"])
            self.assertIn("100.0mm", issues[0].message)
            self.assertEqual(_width(doc), 100.0)
            self.assertEqual(_width(doc, include_hidden=True), 150.0)

    def test_block_layer_zero_inherits_insert_layer(self):
        """用例 10：块内 "0" 层实体继承 INSERT 有效图层（关闭不计入，开着计入）。"""

        def build(doc):
            doc.layers.new("VIS")
            block = doc.blocks.new("BLK")
            block.add_line((0, 0), (150, 0))
            msp = doc.modelspace()
            msp.add_line((0, 0), (100, 0))
            msp.add_blockref("BLK", (100, 0), dxfattribs={"layer": "VIS"})

        def build_closed(doc):
            _closed(doc, "HID")
            block = doc.blocks.new("BLK")
            block.add_line((0, 0), (150, 0))
            msp = doc.modelspace()
            msp.add_line((0, 0), (100, 0))
            msp.add_blockref("BLK", (0, 0), dxfattribs={"layer": "HID"})

        with tempfile.TemporaryDirectory() as td:
            # INSERT 在开着图层：块内 "0" 层实体继承 VIS，计入（100..250）
            open_path, open_doc = _make(td, "M-insert-vis.dxf", build)
            self.assertEqual(_width(open_doc), 250.0)
            self.assertEqual(checks.check_board_dxf(open_path), [])
            # INSERT 在关闭图层：块内 "0" 层实体随 INSERT 一起排除，只剩 100mm
            closed_path, closed_doc = _make(td, "M-insert-hidden.dxf", build_closed)
            self.assertEqual(_width(closed_doc), 100.0)
            self.assertEqual(_width(closed_doc, include_hidden=True), 150.0)
            issues = checks.check_board_dxf(closed_path)
            self.assertEqual([i.rule for i in issues], ["board"])
            self.assertIn("100.0mm", issues[0].message)
            # 继承规则本身：块内 "0" 层实体按 insert_layer 判可见性
            block_entity = list(closed_doc.blocks.get("BLK"))[0]
            self.assertEqual(dxf_io._effective_layer(block_entity, None), "0")
            self.assertTrue(dxf_io._entity_hidden(closed_doc, block_entity, "HID"))
            self.assertFalse(dxf_io._entity_hidden(closed_doc, block_entity, "VIS"))

    def test_block_entity_on_own_closed_layer_filtered(self):
        """用例 11：块内实体在自己的非 0 关闭图层上 → 只排除它，块内其它可见实体仍计入。"""

        def build(doc):
            _closed(doc, "BHID")
            doc.layers.new("VIS")
            doc.layers.new("BVIS2")
            block = doc.blocks.new("BLK")
            block.add_line((0, 0), (150, 0), dxfattribs={"layer": "BHID"})
            block.add_line((0, 20), (120, 20))
            block.add_line((0, 30), (130, 30), dxfattribs={"layer": "BVIS2"})
            msp = doc.modelspace()
            msp.add_line((0, 0), (100, 0))
            msp.add_blockref("BLK", (0, 0), dxfattribs={"layer": "VIS"})

        with tempfile.TemporaryDirectory() as td:
            p, doc = _make(td, "M-block-layer.dxf", build)
            self.assertEqual(_width(doc), 130.0)
            self.assertEqual(_width(doc, include_hidden=True), 150.0)
            issues = checks.check_board_dxf(p)
            self.assertEqual([i.rule for i in issues], ["board"])
            self.assertIn("130.0mm", issues[0].message)

    def test_nested_insert_inheritance_chain(self):
        """用例 12：嵌套块——内层 INSERT 在 "0" 层，外层 INSERT 在关闭图层 → 全部不计入。"""

        def build(doc):
            _closed(doc, "HID")
            doc.layers.new("VIS")
            inner = doc.blocks.new("INNER")
            inner.add_line((0, 0), (300, 0))
            mid = doc.blocks.new("MID")
            mid.add_blockref("INNER", (0, 0))
            msp = doc.modelspace()
            msp.add_line((0, 0), (100, 0))
            msp.add_blockref("MID", (0, 0), dxfattribs={"layer": "HID"})

        with tempfile.TemporaryDirectory() as td:
            p, doc = _make(td, "M-nested-hidden.dxf", build)
            self.assertEqual(_width(doc), 100.0)
            self.assertEqual(_width(doc, include_hidden=True), 300.0)
            issues = checks.check_board_dxf(p)
            self.assertEqual([i.rule for i in issues], ["error"])
            self.assertIn("100.0mm", issues[0].message)
            self.assertIn("300.0mm", issues[0].message)
            # 继承链：内层 INSERT 在 "0" 层，只有在拿到外层有效图层后才能判断可见性
            inner_insert = list(doc.blocks.get("MID"))[0]
            self.assertEqual(inner_insert.dxftype(), "INSERT")
            self.assertEqual(dxf_io._effective_layer(inner_insert, None), "0")
            self.assertTrue(dxf_io._entity_hidden(doc, inner_insert, "HID"))
            self.assertFalse(dxf_io._entity_hidden(doc, inner_insert, "VIS"))

    def test_all_hidden_without_recognizable_geometry_requires_confirmation(self):
        """可见为空但全实体有图形（即便取不到边界）→ 仍按“图形在隐藏图层”报人工确认。"""

        def build(doc):
            _closed(doc, "HID")
            doc.modelspace().add_xline((0, 0), (1, 0), dxfattribs={"layer": "HID"})

        with tempfile.TemporaryDirectory() as td:
            p, _doc = _make(td, "M-hidden-xline-only.dxf", build)
            issues = checks.check_board_dxf(p)
            self.assertEqual([i.rule for i in issues], ["error"])
            self.assertIn("可见图层上没有可识别的图形", issues[0].message)

    def test_filtered_entities_do_not_report_coverage_gap(self):
        """用例 13：关闭图层上的不可提取几何（XLINE）不产生 unsupported / 覆盖不足。"""

        def build(doc):
            _closed(doc, "HID")
            msp = doc.modelspace()
            msp.add_line((0, 0), (100, 0))
            msp.add_xline((0, 10), (1, 0), dxfattribs={"layer": "HID"})
            msp.add_spline([(0, 20), (10, 30), (20, 20)], dxfattribs={"layer": "HID"})

        with tempfile.TemporaryDirectory() as td:
            p, doc = _make(td, "M-hidden-xline.dxf", build)
            issues = checks.check_board_dxf(p)
            self.assertEqual([i.rule for i in issues], ["board"])
            self.assertNotIn("覆盖不足", issues[0].message)
            self.assertEqual(len(list(checks.iter_entities(doc))), 1)
            self.assertEqual(len(list(checks.iter_entities(doc, include_hidden=True))), 3)


class TestVisibilityCollateral(unittest.TestCase):
    """第 4.3 节连带影响：其它 DXF 检查同步改为只算可见图形。"""

    def test_mirror_ignores_hidden_geometry(self):
        """用例 14a：底层镜像——隐藏图层上的 x>0 干扰图形不再改变判定。"""

        def build(doc):
            _closed(doc, "HID")
            msp = doc.modelspace()
            msp.add_lwpolyline([(-100, 0), (-1, 0), (-1, 100)])
            msp.add_lwpolyline([(10, 0), (200, 0)], dxfattribs={"layer": "HID"})

        with tempfile.TemporaryDirectory() as td:
            p, _doc = _make(td, "M-cb-.dxf", build)
            self.assertEqual(checks.check_mirror(p), [])

    def test_solid_ignores_hidden_geometry(self):
        """用例 14b：实心检查——隐藏图层上的填充实体不再判成实心。"""

        def build(doc):
            _closed(doc, "HID")
            msp = doc.modelspace()
            msp.add_lwpolyline([(0, 0), (100, 0), (100, 100)], close=True)
            msp.add_solid([(0, 0), (1, 0), (0, 1), (1, 1)], dxfattribs={"layer": "HID"})

        with tempfile.TemporaryDirectory() as td:
            p, doc = _make(td, "M-solid-hidden.dxf", build)
            issues, evidence = checks.check_solid_doc(doc)
            self.assertEqual(issues, [])
            self.assertEqual(evidence, "图形为线条导出，无填充实体")
            self.assertEqual(checks.check_solid(p), [])

    def test_hidden_text_marker_falls_back_to_position_only(self):
        """4.3 预期行为：料号文字在关闭图层上时按“文字标记缺失”处理，不开后门。"""

        def build(doc):
            _closed(doc, "HID")
            msp = doc.modelspace()
            msp.add_lwpolyline([(10, 0), (240, 0), (240, 200)])
            for x in (60, 65, 70):
                msp.add_circle((x, 100), 0.2, dxfattribs={"layer": "HID"})

        with tempfile.TemporaryDirectory() as td:
            _p, doc = _make(td, "M-ct-.dxf", build)
            issues, evidence = checks.check_text_mirror_doc(doc, "top")
            self.assertEqual(issues, [])
            self.assertEqual(evidence, "文字标记缺失，仅按位置判定")


if __name__ == "__main__":
    unittest.main()

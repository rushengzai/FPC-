"""验证多图层 GKO 的有效图层选择、跨层断口统计及无有效连接位时的判定。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core import service
from core.models import CHECK_NAMES
from core.service import check_items
from helpers import make_dxf_doc


CONNECTOR = CHECK_NAMES["connector"]


def _pair_entities(msp, layer, base_x, y=0.0):
    """两个线段端点相距 0.35mm，构成一个连接位断口。"""
    msp.add_line((base_x, y), (base_x + 10.0, y), dxfattribs={"layer": layer})
    msp.add_line((base_x + 10.35, y), (base_x + 20.0, y), dxfattribs={"layer": layer})


def _build_layer_counts(td, name, layers):
    """layers: {layer_name: 断口对数}；0 表示只建层、不放轮廓实体。"""
    def build(doc):
        for layer, count in layers.items():
            if layer != "0":
                doc.layers.new(layer)
            msp = doc.modelspace()
            if count == 0:
                # 有轮廓但没有任何 0.30~0.40mm 断口
                msp.add_line((0.0, -10.0), (50.0, -10.0), dxfattribs={"layer": layer})
            for k in range(count):
                _pair_entities(msp, layer, 30.0 + k * 30.0)
    return make_dxf_doc(td, name, build)


def _connector(path):
    service._result_cache.clear()
    result = check_items([("M", "A0", path, "jg", [])], connector_mode=True)[0]
    return result, {c.name: c for c in result.checks}[CONNECTOR]


class TestConnectorLayerPick(unittest.TestCase):
    def test_single_valid_layer_used(self):
        with tempfile.TemporaryDirectory() as td:
            path = _build_layer_counts(td, "M-gko2-.dxf", {"gko2-": 4, "gko3-": 0})
            _result, detail = _connector(path)
        self.assertEqual(detail.verdict, "pass")
        self.assertIn("使用 gko2- 层", detail.evidence)

    def test_empty_gko2_falls_back_to_gko3(self):
        with tempfile.TemporaryDirectory() as td:
            path = _build_layer_counts(td, "M-gko2-.dxf", {"gko2-": 0, "gko3-": 4})
            _result, detail = _connector(path)
        self.assertEqual(detail.verdict, "pass")
        self.assertIn("使用 gko3- 层", detail.evidence)

    def test_all_layers_without_gaps(self):
        with tempfile.TemporaryDirectory() as td:
            path = _build_layer_counts(td, "M-gko2-.dxf", {"gko2-": 0, "gko3-": 0})
            _result, detail = _connector(path)
        self.assertEqual(detail.verdict, "fail")
        self.assertIn("没有找到连接位", detail.evidence)
        self.assertIn("已扫描", detail.evidence)

    def test_gko1_still_skips(self):
        with tempfile.TemporaryDirectory() as td:
            _build_layer_counts(td, "M-gko2-.dxf", {"gko2-": 4})
            path = _build_layer_counts(td, "M-gko1-.dxf", {"gko2-": 4})
            _result, detail = _connector(path)
        self.assertEqual(detail.verdict, "skip")


SAMPLE = Path(r"C:/Users/Administrator/Desktop/2S43195A0/A0/JG/2S43195A0-gko2-.dxf")


def _pair(msp, layer, base_x, y=0.0):
    msp.add_line((base_x, y), (base_x + 10.0, y), dxfattribs={"layer": layer})
    msp.add_line((base_x + 10.35, y), (base_x + 20.0, y), dxfattribs={"layer": layer})


def _build_layer_layout(td, name, layers):
    """layers: {层名: 断口对数} 或 {层名: [(x, y), ...]}；0 表示只建层。"""
    def build(doc):
        for layer, spec in layers.items():
            if layer != "0":
                doc.layers.new(layer)
            msp = doc.modelspace()
            if isinstance(spec, int):
                for k in range(spec):
                    _pair(msp, layer, 30.0 + k * 30.0)
            else:
                for x, y in spec:
                    _pair(msp, layer, x, y)
    return make_dxf_doc(td, name, build)




class TestAllGkoLayers(unittest.TestCase):
    def test_gko10_single_layer_detected(self):
        with tempfile.TemporaryDirectory() as td:
            path = _build_layer_layout(td, "M-gko2-.dxf", {"gko10-": 4})
            _result, detail = _connector(path)
        self.assertEqual(detail.verdict, "pass")
        self.assertIn("使用 gko10- 层", detail.evidence)

    def test_gko10_plain_gko_filename(self):
        with tempfile.TemporaryDirectory() as td:
            path = _build_layer_layout(td, "M-gko-.dxf", {"gko10-": 4})
            _result, detail = _connector(path)
        self.assertEqual(detail.verdict, "pass")
        self.assertIn("使用 gko10- 层", detail.evidence)

    def test_two_layers_chain_merged(self):
        """gko7 链末尾与 gko10 链首端重合：两层各 2 个断口，合并成 1 个单元 4 个断口。"""
        with tempfile.TemporaryDirectory() as td:
            def build(doc):
                for name in ("gko7-", "gko10-"):
                    doc.layers.new(name)
                msp = doc.modelspace()
                for x0, x1 in ((0.0, 5.0), (5.35, 10.0), (10.35, 15.0)):
                    msp.add_line((x0, 0.0), (x1, 0.0), dxfattribs={"layer": "gko7-"})
                for y0, y1 in ((0.0, 5.0), (5.35, 10.0), (10.35, 15.0)):
                    msp.add_line((15.0, y0), (15.0, y1), dxfattribs={"layer": "gko10-"})
            path = make_dxf_doc(td, "M-gko2-.dxf", build)
            _result, detail = _connector(path)
        self.assertEqual(detail.verdict, "pass")
        self.assertIn("使用 2 个有效图层", detail.evidence)
        self.assertIn("4 个断口", detail.evidence)

    def test_scan_detail_lists_inactive_layers(self):
        with tempfile.TemporaryDirectory() as td:
            path = _build_layer_layout(td, "M-gko2-.dxf", {"gko2-": 4, "gko10-": 0})
            _result, detail = _connector(path)
        self.assertEqual(detail.verdict, "pass")
        self.assertIn("gko10-: 0 实体/0 断口", detail.evidence)
        self.assertIn("gko2-: 8 实体/4 断口", detail.evidence)


@unittest.skipUnless(SAMPLE.exists(), "真实样本不存在")
class TestRealSample(unittest.TestCase):
    def test_gko2_sample_uses_gko3_layer(self):
        _result, detail = _connector(SAMPLE)
        self.assertEqual(detail.verdict, "pass")
        self.assertIn("224 个连片单元", detail.evidence)
        self.assertIn("896 个断口", detail.evidence)
        self.assertIn("使用 gko3- 层", detail.evidence)


if __name__ == "__main__":
    unittest.main()

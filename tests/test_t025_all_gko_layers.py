"""T025：扫描所有 GKO 图层识别连接位。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core import service
from core.models import CHECK_NAMES
from core.service import check_items
from helpers import make_dxf_doc

CONNECTOR = CHECK_NAMES["connector"]
SAMPLE = Path(r"C:/Users/Administrator/Desktop/2S43195A0/A0/JG/2S43195A0-gko2-.dxf")


def _pair(msp, layer, base_x, y=0.0):
    msp.add_line((base_x, y), (base_x + 10.0, y), dxfattribs={"layer": layer})
    msp.add_line((base_x + 10.35, y), (base_x + 20.0, y), dxfattribs={"layer": layer})


def _build(td, name, layers):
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


def _connector(path):
    service._result_cache.clear()
    result = check_items([("M", "A0", path, "jg", [])], connector_mode=True)[0]
    return result, {c.name: c for c in result.checks}[CONNECTOR]


class TestAllGkoLayers(unittest.TestCase):
    def test_gko10_single_layer_detected(self):
        with tempfile.TemporaryDirectory() as td:
            path = _build(td, "M-gko2-.dxf", {"gko10-": 4})
            _result, detail = _connector(path)
        self.assertEqual(detail.verdict, "pass")
        self.assertIn("使用 gko10- 层", detail.evidence)

    def test_gko10_plain_gko_filename(self):
        with tempfile.TemporaryDirectory() as td:
            path = _build(td, "M-gko-.dxf", {"gko10-": 4})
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
            path = _build(td, "M-gko2-.dxf", {"gko2-": 4, "gko10-": 0})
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

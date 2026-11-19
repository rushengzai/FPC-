"""T024：GKO2 多图层连接位回归（T025 起改为扫描全部 GKO 图层）。"""

from __future__ import annotations

import tempfile
import unittest

from core import service
from core.models import CHECK_NAMES
from core.service import check_items
from helpers import make_dxf_doc

CONNECTOR = CHECK_NAMES["connector"]


def _pair_entities(msp, layer, base_x, y=0.0):
    """两个线段端点相距 0.35mm，构成一个连接位断口。"""
    msp.add_line((base_x, y), (base_x + 10.0, y), dxfattribs={"layer": layer})
    msp.add_line((base_x + 10.35, y), (base_x + 20.0, y), dxfattribs={"layer": layer})


def _build(td, name, layers):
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
            path = _build(td, "M-gko2-.dxf", {"gko2-": 4, "gko3-": 0})
            _result, detail = _connector(path)
        self.assertEqual(detail.verdict, "pass")
        self.assertIn("使用 gko2- 层", detail.evidence)

    def test_empty_gko2_falls_back_to_gko3(self):
        with tempfile.TemporaryDirectory() as td:
            path = _build(td, "M-gko2-.dxf", {"gko2-": 0, "gko3-": 4})
            _result, detail = _connector(path)
        self.assertEqual(detail.verdict, "pass")
        self.assertIn("使用 gko3- 层", detail.evidence)

    def test_all_layers_without_gaps(self):
        with tempfile.TemporaryDirectory() as td:
            path = _build(td, "M-gko2-.dxf", {"gko2-": 0, "gko3-": 0})
            _result, detail = _connector(path)
        self.assertEqual(detail.verdict, "fail")
        self.assertIn("没有找到连接位", detail.evidence)
        self.assertIn("已扫描", detail.evidence)

    def test_gko1_still_skips(self):
        with tempfile.TemporaryDirectory() as td:
            _build(td, "M-gko2-.dxf", {"gko2-": 4})
            path = _build(td, "M-gko1-.dxf", {"gko2-": 4})
            _result, detail = _connector(path)
        self.assertEqual(detail.verdict, "skip")


if __name__ == "__main__":
    unittest.main()

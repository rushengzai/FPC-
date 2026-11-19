"""T024：GKO2 多图层连接位选层回归。"""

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


def _build(td, name, layers):
    """layers: {layer_name: 断口对数}。"""
    def build(doc):
        for layer, count in layers.items():
            if layer != "0":
                doc.layers.new(layer)
            msp = doc.modelspace()
            for k in range(count):
                _pair_entities(msp, layer, 30.0 + k * 30.0)
    return make_dxf_doc(td, name, build)


def _connector(path, connector_mode=True):
    service._result_cache.clear()
    result = check_items([("M", "A0", path, "jg", [])], connector_mode=connector_mode)[0]
    return result, {c.name: c for c in result.checks}[CONNECTOR]


class TestConnectorLayerPick(unittest.TestCase):
    def test_gko2_layer_with_gaps_is_preferred(self):
        with tempfile.TemporaryDirectory() as td:
            path = _build(td, "M-gko2-.dxf", {"gko2-": 4, "gko3-": 6})
            _result, detail = _connector(path)
        self.assertEqual(detail.verdict, "pass")
        self.assertIn("按文件名优先使用 gko2- 层", detail.evidence)

    def test_empty_gko2_falls_back_to_gko3(self):
        with tempfile.TemporaryDirectory() as td:
            path = _build(td, "M-gko2-.dxf", {"gko2-": 0, "gko3-": 4})
            _result, detail = _connector(path)
        self.assertEqual(detail.verdict, "pass")
        self.assertIn("改用 gko3- 层", detail.evidence)
        self.assertNotIn("没有找到连接位", detail.evidence)

    def test_both_layers_without_gaps_is_unconfirmed(self):
        with tempfile.TemporaryDirectory() as td:
            path = _build(td, "M-gko2-.dxf", {"gko2-": 0, "gko3-": 0})
            _result, detail = _connector(path)
        self.assertEqual(detail.verdict, "fail")
        self.assertIn("连接位图层无法判定", detail.evidence)

    def test_gko1_still_skips(self):
        with tempfile.TemporaryDirectory() as td:
            _build(td, "M-gko2-.dxf", {"gko2-": 4})
            path = _build(td, "M-gko1-.dxf", {"gko2-": 4})
            _result, detail = _connector(path)
        self.assertEqual(detail.verdict, "skip")


if __name__ == "__main__":
    unittest.main()

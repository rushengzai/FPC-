from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import ezdxf

from core import checks

# 真实样例（存在时才跑连接位测试）
GKO2 = Path(r"C:\Users\Administrator\Desktop\2S43142A0-S\A0\JG\2S43142A0-S-gko2-.dxf")


class TestChecks(unittest.TestCase):
    def _make_dxf(self, td, name, build):
        doc = ezdxf.new()
        build(doc.modelspace())
        p = Path(td) / name
        doc.saveas(p)
        return p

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


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import unittest
from pathlib import Path

from core import checks

DESKTOP = Path(r"C:\Users\Administrator\Desktop")
MODEL = DESKTOP / "2S43142A0-S" / "A0"
JG = MODEL / "JG"

NEED = [
    JG / "2S43142A0-S-gko2-.dxf",
    JG / "2S43142A0-S-cb-.dxf",
    JG / "2S43142A0-S-ct-.dxf",
    MODEL / "2s43142a0-s-cb.dxf",
]


@unittest.skipIf(not all(p.exists() for p in NEED), "样例文件不存在")
class TestChecks(unittest.TestCase):
    def test_solid_ok(self):
        self.assertEqual(checks.check_solid(JG / "2S43142A0-S-ct-.dxf"), [])

    def test_mirror_ok(self):
        self.assertEqual(checks.check_mirror(JG / "2S43142A0-S-cb-.dxf"), [])

    def test_mirror_bad(self):
        issues = checks.check_mirror(MODEL / "2s43142a0-s-cb.dxf")
        self.assertTrue(any(i.rule == "mirror" for i in issues))

    def test_board_ok(self):
        self.assertEqual(checks.check_board_dxf(JG / "2S43142A0-S-ct-.dxf"), [])

    def test_board_bad(self):
        issues = checks.check_board_dxf(MODEL / "2s43142a0-s-cb.dxf")
        self.assertTrue(any(i.rule == "board" for i in issues))

    def test_connector_ok(self):
        self.assertEqual(checks.check_connector(JG / "2S43142A0-S-gko2-.dxf"), [])


if __name__ == "__main__":
    unittest.main()

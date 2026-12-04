"""Gerber 快速外框与 Excellon 定位孔快照回归。"""
from __future__ import annotations

import builtins
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import gerbonara

from core import checks
from core.checks import gerber_drill


def large_gerber(path):
    lines = ["%FSLAX46Y46*%", "%MOMM*%", "%ADD10C,0.100*%", "D10*"]

    def coordinate(x, y, op):
        return f"X{round(x * 1e6)}Y{round(y * 1e6)}D{op:02d}*"

    # 角标外缘为 260×110mm，中心线内缩半个光圈直径。
    for x, y, dx, dy in ((0.05, 0.05, 10, 10), (259.95, 0.05, -10, 10),
                         (259.95, 109.95, -10, -10), (0.05, 109.95, 10, -10)):
        lines.extend((coordinate(x + dx, y, 2), coordinate(x, y, 1),
                      coordinate(x, y + dy, 1)))
    lines.extend((coordinate(5.05, 5.05, 3), coordinate(254.95, 104.95, 3)))
    for i in range(5100):
        x, y = 12 + i % 120, 12 + i // 120
        lines.extend((coordinate(x, y, 3), coordinate(x, y, 2), coordinate(x + 0.6, y, 1)))
    path.write_text("\n".join(lines + ["M02*", ""]), encoding="ascii")


class TestCamScanReuse(unittest.TestCase):
    def test_large_gerber_strips_marks_without_per_object_import(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "M-gto.gbr"
            large_gerber(path)
            original_import = builtins.__import__

            def guard(name, globals=None, locals=None, fromlist=(), level=0):
                if name == "gerbonara.utils" and (globals or {}).get("__name__") == checks.gerber_drill.__name__:
                    self.fail("毫米单位应在对象循环前加载")
                return original_import(name, globals, locals, fromlist, level)

            with mock.patch("builtins.__import__", guard):
                issues, evidence = checks.check_board_gerber(path, board_width=250)
            self.assertEqual(issues, [])
            self.assertIn("250.0mm", evidence)

    def test_excellon_pins_share_scan_and_follow_file_fingerprint(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "M.drl"
            content = "M48\nMETRIC,TZ\n;FILE_FORMAT=3:3\nT1C2.010\n%\nT1\n"
            content += "X2.500Y2.500\nX247.500Y2.500\nX2.500Y302.500\nX247.500Y302.500\n"
            path.write_text(content + "M30\n", encoding="ascii")
            with mock.patch.object(gerbonara.ExcellonFile, "open", wraps=gerbonara.ExcellonFile.open) as opened:
                self.assertEqual(checks.check_drill(path, [path], board_width=250)[0], [])
                self.assertEqual(len(gerber_drill._drill_pin_holes(path)), 4)
                self.assertEqual(opened.call_count, 1)
                path.write_text(content + "X12.500Y2.500\nM30\n", encoding="ascii")
                self.assertEqual(len(gerber_drill._drill_pin_holes(path)), 5)
                self.assertEqual(opened.call_count, 2)

"""JG 文件检查范围回归测试。"""

from __future__ import annotations

import unittest
from pathlib import Path
from unittest import mock

from core import service
from core.models import CHECK_NAMES


class TestJgScope(unittest.TestCase):
    def test_layer_tokens_do_not_match_substrings(self):
        self.assertTrue(service._is_top("M-ct-.dxf"))
        self.assertTrue(service._is_bottom("M-cb-.dxf"))
        self.assertTrue(service._is_top("M-ym-1-.dxf"))
        self.assertTrue(service._is_bottom("M-ym2-.dxf"))
        self.assertTrue(service._is_top("M-EMI-top-.dxf"))
        self.assertTrue(service._is_bottom("M-EMI-bottom-.dxf"))
        self.assertTrue(service._is_top("M-emi-t-.dxf"))
        self.assertTrue(service._is_bottom("M-emi-b-.dxf"))
        self.assertFalse(service._is_bottom("M-EMI-top-.dxf"))
        self.assertFalse(service._is_top("M-EMI-bottom-.dxf"))
        self.assertTrue(service._is_gko("M-gko10-.dxf"))
        self.assertFalse(service._is_top("M-contact-.dxf"))
        self.assertFalse(service._is_bottom("M-cable-.dxf"))
        self.assertFalse(service._jg_full_scope(Path("M-pi-b-.dxf")))
        self.assertFalse(service._jg_full_scope(Path("M-unknown-layer.dxf")))

    def test_strict_whitelist_variants(self):
        excluded = (
            "1S43401A0-pi1-2.dxf",
            "M-pi2-.dxf",
            "M-fr4-1.dxf",
            "M-gp-.dxf",
            "M-3m-.dxf",
            "M-unknown-layer.dxf",
            "M-contact-.dxf",
            "M-cable-.dxf",
        )
        included = (
            "M-ym-1-.dxf",
            "M-ym-2-.dxf",
            "M-ym1-.dxf",
            "M-ym2-.dxf",
            "M-sym-1-.dxf",
            "M-sym-2-.dxf",
            "M-sym1-.dxf",
            "M-sym2-.dxf",
            "M-ct-.dxf",
            "M-cb-.dxf",
            "M-sct-.dxf",
            "M-scb-.dxf",
            "M-gko-.dxf",
            "M-gko2-.dxf",
            "M-emi-t-.dxf",
            "M-emi-b-.dxf",
            "M-emi-top-.dxf",
            "M-emi-bottom-.dxf",
            "M-emi1-.dxf",
            "M-emi2-.dxf",
        )
        for name in excluded:
            self.assertFalse(service._jg_full_scope(Path(name)), name)
        for name in included:
            self.assertTrue(service._jg_full_scope(Path(name)), name)

    def test_other_jg_runs_only_duplicate_check(self):
        with mock.patch.object(service.checks, "check_solid_doc") as solid, \
                mock.patch.object(service.checks, "check_board_doc") as board, \
                mock.patch.object(service.checks, "check_duplicate_doc",
                                  return_value=([], "未发现重线")) as duplicate:
            issues, details = service._jg_checks(
                object(), Path("1S43401A0-pi1-2.dxf"), connector_mode=True
            )

        self.assertEqual(issues, [])
        self.assertFalse(solid.called)
        self.assertFalse(board.called)
        self.assertTrue(duplicate.called)
        by_name = {detail.name: detail for detail in details}
        for key in ("solid", "board", "mirror", "ct_mirror", "text_break", "connector"):
            self.assertEqual(by_name[CHECK_NAMES[key]].verdict, "skip")
            expected_reason = ("非 CT/CB/YM 文件，不检查文字打散"
                               if key == "text_break" else "该 JG 类型只检查重线")
            self.assertEqual(by_name[CHECK_NAMES[key]].reason, expected_reason)
        self.assertEqual(by_name[CHECK_NAMES["dup"]].verdict, "pass")

    def test_other_jg_parse_failure_only_lists_duplicate(self):
        details = service._parse_failure_checks(
            RuntimeError("bad dxf"), "jg", Path("M-fr4.dxf")
        )
        self.assertEqual(
            [detail.name for detail in details],
            ["文件解析", CHECK_NAMES["dup"]],
        )


if __name__ == "__main__":
    unittest.main()

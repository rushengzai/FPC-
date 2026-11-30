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
        self.assertFalse(service._is_bottom("M-EMI-top-.dxf"))
        self.assertFalse(service._is_top("M-EMI-bottom-.dxf"))
        self.assertTrue(service._is_gko("M-gko10-.dxf"))
        self.assertFalse(service._is_top("M-contact-.dxf"))
        self.assertFalse(service._is_bottom("M-cable-.dxf"))
        self.assertFalse(service._jg_full_scope(Path("M-pi-b-.dxf")))
        self.assertTrue(service._jg_full_scope(Path("M-unknown-layer.dxf")))

    def test_other_jg_runs_only_duplicate_check(self):
        with mock.patch.object(service.checks, "_solid_from_doc") as solid, \
                mock.patch.object(service.checks, "_board_from_doc") as board, \
                mock.patch.object(service.checks, "_duplicate_from_doc",
                                  return_value=([], "未发现重线")) as duplicate:
            issues, details = service._jg_checks(
                object(), Path("M-pi-b-.dxf"), connector_mode=True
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

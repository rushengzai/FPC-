"""T023：UI 状态命名与复扫对比的纯逻辑测试。"""

from __future__ import annotations

import unittest
from pathlib import Path

from core.models import CheckDetail, FileResult, Issue
from ui import status


def _result(status="ok", verdicts=(), issues=(), name="a.dxf"):
    r = FileResult(model="M", version="A0", path=Path(name), kind="jg", status=status)
    r.checks = [CheckDetail("检查", v, evidence="e") for v in verdicts]
    r.issues = list(issues)
    return r


class TestStatusText(unittest.TestCase):
    def test_ok_and_bad(self):
        self.assertEqual(status.file_status_text(_result("ok", ["pass"])), status.OK)
        self.assertEqual(status.file_status_text(_result("bad", ["fail"])), status.BAD)

    def test_all_skip_is_not_applicable(self):
        self.assertEqual(status.file_status_text(_result("ok", ["skip"])), status.NA)

    def test_parse_error_is_read_failure(self):
        issue = Issue("error", "解析失败", [], error_kind="parse")
        self.assertEqual(status.file_status_text(_result("error", ["error"], [issue])), status.READ_FAILED)

    def test_review_error_without_read_marker(self):
        issue = Issue("error", "无法判定：图形覆盖不足，需人工确认")
        self.assertEqual(status.file_status_text(_result("error", ["error"], [issue])), status.REVIEW)

    def test_first_actionable_row(self):
        results = [_result("ok", ["pass"]), _result("bad", ["fail"])]
        self.assertEqual(status.first_actionable_row(results), 1)
        self.assertEqual(status.first_actionable_row([_result("ok", ["pass"])]), -1)


class TestCompareRounds(unittest.TestCase):
    def test_fixed_still_missing(self):
        path = Path("a.dxf")
        old_bad = _result("bad", ["fail"], name="a.dxf")
        new_ok = _result("ok", ["pass"], name="a.dxf")
        labels = status.compare_rounds([old_bad], [new_ok])
        self.assertEqual(labels[str(path)], status.FIXED)

        old_ok = _result("ok", ["pass"], name="b.dxf")
        labels = status.compare_rounds([old_ok], [])
        self.assertEqual(labels[str(Path("b.dxf"))], status.MISSING)

        labels = status.compare_rounds([old_bad], [_result("bad", ["fail"], name="a.dxf")])
        self.assertEqual(labels[str(path)], status.STILL_BAD)

    def test_connector_skipped_is_unverified_not_fixed(self):
        old = _result("bad", ["fail"], name="a.dxf")
        old.checks.append(CheckDetail("连接位检查", "pass", evidence="ok"))
        new = _result("ok", ["pass"], name="a.dxf")
        new.checks.append(CheckDetail("连接位检查", "skip", reason="单 PCS 出货不查连接位"))
        labels = status.compare_rounds([old], [new])
        self.assertEqual(labels[str(Path("a.dxf"))], status.UNVERIFIED)


if __name__ == "__main__":
    unittest.main()

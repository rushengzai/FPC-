"""P1-28 / P1-29：Gerber 整板检查、解析失败路径与 check_items 批量容错。

- check_board_gerber：整板合格 / 单 PCS / 230mm 阈值 / 解析失败。
- check_drill、check_connector：文件损坏、缺文件、没有 gko 图层。
- service.check_items：DXF 解析失败生成 error 结果、坏文件不中断整批、
  preview 渲染失败不影响工艺结论。

所有夹具都在临时目录里生成（Gerber 为最小 RS-274X，DXF 用 ezdxf，
Excellon 与 tests/test_checks.py 的 _write_excellon 同口径）。
"""

from __future__ import annotations

import os
import re
import tempfile
import unittest
import warnings
from pathlib import Path
from unittest import mock

import ezdxf

from core import checks
from core.checks import dxf_io
from core.render import render_dxf
from core.scanner import ModelFiles
from core.service import ScanCancelledError, _result_cache, check_items, scan_and_check
from helpers import make_dxf


GERBER_TEMPLATE = (
    "G04 minimal test board*\n"
    "%FSLAX46Y46*%\n"
    "%MOMM*%\n"
    "%ADD10C,0.100*%\n"
    "D10*\n"
    "X0Y0D02*\n"
    "X{end}Y0D01*\n"
    "M02*\n"
)


def _write_gerber(path: Path, length_mm: float) -> Path:
    """最小 RS-274X：0.1mm 光圈从 x=0 画到 x=length_mm（4.6 格式，单位 mm）。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        GERBER_TEMPLATE.format(end=int(round(length_mm * 1_000_000))), encoding="ascii")
    return path


def _write_excellon(path: Path, holes) -> Path:
    """最小可解析 Excellon（公制 3:3，坐标 mm），与 test_checks 的同名 helper 同口径。"""
    lines = ["M48", "METRIC,TZ", ";FILE_FORMAT=3:3", "T1C0.300", "%", "T1"]
    lines.extend("X%.3fY%.3f" % (x, y) for x, y in holes)
    lines.append("M30")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="ascii")
    return path


def _gerber_width(message: str):
    matched = re.search(r"宽度\s*([0-9.]+)mm", message)
    return float(matched.group(1)) if matched else None


def _quiet(func, *args, **kwargs):
    """故意喂坏文件时屏蔽 gerbonara 的 SyntaxWarning，保持测试输出干净。"""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return func(*args, **kwargs)


class TestBoardGerber(unittest.TestCase):
    """P1-28：Gerber 整板宽度检查。"""

    def test_full_board_gerber_is_ok(self):
        with tempfile.TemporaryDirectory() as td:
            path = _write_gerber(Path(td) / "wide.gbr", 245.0)

            self.assertEqual(checks.check_board_gerber(path)[0], [])

    def test_single_pcs_gerber_reports_board(self):
        with tempfile.TemporaryDirectory() as td:
            path = _write_gerber(Path(td) / "narrow.gbr", 100.0)

            issues = checks.check_board_gerber(path)[0]

            self.assertEqual(len(issues), 1)
            self.assertEqual(issues[0].rule, "board")
            self.assertIn("只导出了单个 PCS", issues[0].message)
            self.assertAlmostEqual(_gerber_width(issues[0].message), 100.1, delta=0.2)

    def test_width_threshold_is_230mm(self):
        with tempfile.TemporaryDirectory() as td:
            near_limit = _write_gerber(Path(td) / "near.gbr", 229.9)  # 含光圈半径约 230.0
            below_limit = _write_gerber(Path(td) / "below.gbr", 229.0)

            self.assertEqual(checks.check_board_gerber(near_limit)[0], [])
            issues = checks.check_board_gerber(below_limit)[0]
            self.assertEqual([i.rule for i in issues], ["board"])

    def test_corrupt_gerber_reports_parse_error(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "broken.gbr"
            path.write_text("this is not a gerber file\n", encoding="ascii")

            issues = _quiet(checks.check_board_gerber, path)[0]

            self.assertEqual(len(issues), 1)
            self.assertEqual(issues[0].rule, "error")
            self.assertTrue(issues[0].message.startswith("无法解析 Gerber："))

    def test_missing_gerber_reports_parse_error(self):
        with tempfile.TemporaryDirectory() as td:
            issues = checks.check_board_gerber(Path(td) / "missing.gbr")[0]

            self.assertEqual(len(issues), 1)
            self.assertEqual(issues[0].rule, "error")
            self.assertTrue(issues[0].message.startswith("无法解析 Gerber："))


class TestCheckFailurePaths(unittest.TestCase):
    """P1-28：钻带与连接位检查的失败路径。"""

    def test_corrupt_drill_reports_parse_error(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "broken.drl"
            path.write_text("this is not an excellon file\n", encoding="ascii")

            issues = checks.check_drill(path, [path])[0]

            self.assertEqual(len(issues), 1)
            self.assertEqual(issues[0].rule, "error")
            self.assertTrue(issues[0].message.startswith("无法解析钻孔文件："))

    def test_missing_drill_reports_parse_error(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "missing.drl"

            issues = checks.check_drill(path, [path])[0]

            self.assertEqual(len(issues), 1)
            self.assertEqual(issues[0].rule, "error")
            self.assertTrue(issues[0].message.startswith("无法解析钻孔文件："))

    def test_connector_without_gko_layer_requires_confirmation(self):
        with tempfile.TemporaryDirectory() as td:
            path = make_dxf(td, "no-gko.dxf",
                             lambda msp: msp.add_lwpolyline([(0, 0), (100, 0), (100, 100)]))

            issues = checks.check_connector(path)

            self.assertEqual(len(issues), 1)
            self.assertEqual(issues[0].rule, "connector")
            self.assertIn("没有 gko 图层", issues[0].message)
            self.assertIn("需人工确认", issues[0].message)

    def test_connector_gko_layer_without_entities(self):
        with tempfile.TemporaryDirectory() as td:
            doc = ezdxf.new()
            doc.layers.new("GKO2")
            path = Path(td) / "empty-gko2.dxf"
            doc.saveas(path)

            issues = checks.check_connector(path)

            self.assertEqual(len(issues), 1)
            self.assertEqual(issues[0].rule, "connector")
            self.assertIn("GKO2", issues[0].message)
            self.assertIn("连接位图层无法判定", issues[0].message)

    def test_missing_gko_reports_parse_error(self):
        with tempfile.TemporaryDirectory() as td:
            issues = checks.check_connector(Path(td) / "missing.dxf")

            self.assertEqual(len(issues), 1)
            self.assertEqual(issues[0].rule, "error")
            self.assertTrue(issues[0].message.startswith("无法解析 GKO："))


class TestCheckItemsFailurePaths(unittest.TestCase):
    """P1-29：check_items 的失败结果与批量容错。"""

    def test_dxf_parse_failure_creates_error_result(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "broken.dxf"
            path.write_text("this is not a dxf file\n", encoding="ascii")

            results = check_items([("M9", "A0", path, "jg", [])])

            self.assertEqual(len(results), 1)
            result = results[0]
            self.assertEqual((result.model, result.version, result.kind), ("M9", "A0", "jg"))
            self.assertEqual(result.path, path)
            self.assertEqual(result.status, "error")
            self.assertTrue(result.issues)
            self.assertTrue(all(issue.rule == "error" for issue in result.issues))
            self.assertTrue(result.issues[0].message.startswith("无法解析 DXF："))

    def test_dxf_parse_failure_reads_once_and_skips_preview(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "broken.dxf"
            path.write_text("this is not a dxf file\n", encoding="ascii")
            preview_dir = Path(td) / "previews"
            calls = []
            real_read = dxf_io._read_dxf

            def counting_read(p):
                calls.append(p)
                return real_read(p)

            with mock.patch.object(dxf_io, "_read_dxf", counting_read):
                results = check_items([("M9", "A0", path, "jg", [])], False, preview_dir)

            self.assertEqual(len(results), 1)
            result = results[0]
            self.assertEqual(result.status, "error")
            self.assertEqual(len(result.issues), 1)
            self.assertTrue(result.issues[0].message.startswith("无法解析 DXF："))
            self.assertEqual(len(calls), 1)
            self.assertIsNone(result.preview)
            self.assertFalse(preview_dir.exists())

    def test_corrupt_files_do_not_interrupt_batch(self):
        with tempfile.TemporaryDirectory() as td:
            ver = Path(td) / "M1" / "A0"
            bad_jg = ver / "JG" / "bad.dxf"
            bad_jg.parent.mkdir(parents=True)
            bad_jg.write_text("not a dxf\n", encoding="ascii")
            bad_gbr = ver / "GERBER" / "bad.gbr"
            bad_gbr.parent.mkdir(parents=True)
            bad_gbr.write_text("not gerber\n", encoding="ascii")
            bad_drl = ver / "DRL" / "bad.drl"
            bad_drl.parent.mkdir(parents=True, exist_ok=True)
            bad_drl.write_text("not excellon\n", encoding="ascii")
            good_jg = make_dxf(
                td, "good.dxf", lambda msp: msp.add_lwpolyline([(0, 0), (245, 0), (245, 100)]))
            good_drl = _write_excellon(ver / "DRL" / "good.drl", [(2.0, 10.0), (246.0, 20.0)])
            paths = [bad_jg, bad_gbr, bad_drl, good_jg, good_drl]
            items = [
                ("M1", "A0", bad_jg, "jg", []),
                ("M1", "A0", bad_gbr, "gerber", []),
                ("M1", "A0", bad_drl, "drl", [bad_drl]),
                ("M1", "A0", good_jg, "jg", []),
                ("M1", "A0", good_drl, "drl", [good_drl]),
            ]

            results = _quiet(check_items, items)

            self.assertEqual(len(results), len(items))
            self.assertEqual([r.path for r in results], paths)
            self.assertEqual(
                [r.status for r in results], ["error", "error", "error", "ok", "ok"])
            for result in results[:3]:
                self.assertTrue(all(issue.rule == "error" for issue in result.issues))

    def test_preview_render_failure_keeps_conclusion(self):
        with tempfile.TemporaryDirectory() as td:
            path = make_dxf(td, "M-gko-single.dxf",
                             lambda msp: msp.add_lwpolyline([(0, 0), (100, 0)]))
            preview_dir = Path(td) / "previews"

            with mock.patch("core.service.render_dxf",
                            side_effect=RuntimeError("模拟渲染失败")) as patched:
                results = check_items([("M", "A0", path, "jg", [])], False, preview_dir)

            self.assertTrue(patched.called)
            result = results[0]
            self.assertEqual(result.status, "bad")
            self.assertEqual([issue.rule for issue in result.issues], ["board"])
            self.assertIsNone(result.preview)

    def test_preview_render_failure_does_not_interrupt_batch(self):
        with tempfile.TemporaryDirectory() as td:
            bad_one = make_dxf(td, "M-gko-bad1.dxf",
                                lambda msp: msp.add_lwpolyline([(0, 0), (100, 0)]))
            bad_two = make_dxf(td, "M-gko-bad2.dxf",
                                lambda msp: msp.add_lwpolyline([(0, 0), (90, 0)]))
            good = make_dxf(td, "M-gko-good.dxf",
                             lambda msp: msp.add_lwpolyline([(0, 0), (245, 0), (245, 100)]))
            preview_dir = Path(td) / "previews"
            items = [("M", "A0", bad_one, "jg", []),
                     ("M", "A0", bad_two, "jg", []),
                     ("M", "A0", good, "jg", [])]

            with mock.patch("core.service.render_dxf",
                            side_effect=RuntimeError("模拟渲染失败")) as patched:
                results = check_items(items, False, preview_dir)

            self.assertEqual(patched.call_count, 2)
            self.assertEqual([r.status for r in results], ["bad", "bad", "ok"])
            self.assertEqual([r.preview for r in results], [None, None, None])

    def test_preview_generated_for_bad_dxf(self):
        with tempfile.TemporaryDirectory() as td:
            path = make_dxf(td, "M-gko-single.dxf",
                             lambda msp: msp.add_lwpolyline([(0, 0), (100, 0)]))
            preview_dir = Path(td) / "previews"

            result = check_items([("M", "A0", path, "jg", [])], False, preview_dir)[0]

            self.assertEqual(result.status, "bad")
            self.assertIsNotNone(result.preview)
            self.assertTrue(result.preview.exists())
            self.assertTrue(result.preview.name.startswith("M_M-gko-single_"))
            self.assertTrue(result.preview.name.endswith(".png"))

    def test_cached_bad_result_without_preview_is_retried(self):
        with tempfile.TemporaryDirectory() as td:
            path = make_dxf(td, "M-gko-retry-preview.dxf",
                            lambda msp: msp.add_lwpolyline([(0, 0), (100, 0)]))
            preview_dir = Path(td) / "previews"
            _result_cache.clear()
            try:
                with mock.patch("core.service.render_dxf",
                                side_effect=RuntimeError("首次渲染失败")):
                    first = check_items([("M", "A0", path, "jg", [])], False,
                                        preview_dir)[0]
                self.assertIsNone(first.preview)
                with mock.patch("core.service.render_dxf",
                                wraps=render_dxf) as patched:
                    second = check_items([("M", "A0", path, "jg", [])], False,
                                         preview_dir)[0]
                self.assertTrue(patched.called)
                self.assertIsNotNone(second.preview)
                self.assertTrue(second.preview.exists())
            finally:
                _result_cache.clear()

    def test_ok_dxf_has_no_preview(self):
        with tempfile.TemporaryDirectory() as td:
            path = make_dxf(td, "M-gko-wide.dxf",
                             lambda msp: msp.add_lwpolyline([(0, 0), (245, 0), (245, 100)]))

            result = check_items([("M", "A0", path, "jg", [])], False, Path(td) / "previews")[0]

            self.assertEqual(result.status, "ok")
            self.assertIsNone(result.preview)


class TestScanProgressAndCancellation(unittest.TestCase):
    def test_scan_and_check_reports_directory_and_file_progress(self):
        with tempfile.TemporaryDirectory() as td:
            paths = [Path(td) / ("file%d.dxf" % index) for index in range(3)]
            for path in paths:
                path.write_text("not a dxf\n", encoding="ascii")
            model = ModelFiles(model="M1", version="A0", root=Path(td), jg=paths)
            progress = []
            callback = lambda done, total, text: progress.append((done, total, text))

            with mock.patch("core.service.collect_models", return_value=[model]):
                _quiet(scan_and_check, td, progress_cb=callback)

            self.assertEqual(progress[0], (0, 0, "正在扫描目录…"))
            self.assertEqual(
                progress[1:],
                [(0, 3, "正在检查 0 / 3 个文件"),
                 (1, 3, "正在检查 1 / 3 个文件"),
                 (2, 3, "正在检查 2 / 3 个文件"),
                 (3, 3, "正在检查 3 / 3 个文件")],
            )

    def test_cached_items_still_report_each_progress_step(self):
        with tempfile.TemporaryDirectory() as td:
            paths = [Path(td) / ("file%d.dxf" % index) for index in range(2)]
            for path in paths:
                path.write_text("not a dxf\n", encoding="ascii")
            items = [("M1", "A0", path, "jg", []) for path in paths]
            _result_cache.clear()
            try:
                check_items(items)
                progress = []
                check_items(items, progress_cb=lambda d, t, s: progress.append((d, t, s)))
            finally:
                _result_cache.clear()

            self.assertEqual(
                progress,
                [(0, 2, "正在检查 0 / 2 个文件"),
                 (1, 2, "正在检查 1 / 2 个文件"),
                 (2, 2, "正在检查 2 / 2 个文件")],
            )

    def test_cancellation_stops_before_next_file(self):
        with tempfile.TemporaryDirectory() as td:
            paths = [Path(td) / ("file%d.gbr" % index) for index in range(3)]
            items = [("M1", "A0", path, "gerber", []) for path in paths]
            calls = []
            cancel_calls = [0]

            def cancel_check():
                cancel_calls[0] += 1
                return cancel_calls[0] >= 3

            with mock.patch("core.service.checks.check_board_gerber",
                            side_effect=lambda path: calls.append(path) or ([], "通过")):
                with self.assertRaises(ScanCancelledError):
                    check_items(items, cancel_check=cancel_check)

            self.assertEqual(calls, [paths[0]])


class TestMinutesOption(unittest.TestCase):
    """P2-35：minutes 只允许 None 或正数；cutoff 每次扫描只算一次；stat 失败进入诊断。"""

    def test_invalid_minutes_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            for bad in (0, -1, -0.5, "10", float("nan")):
                with self.assertRaises(ValueError):
                    scan_and_check(td, minutes=bad)

    def test_cutoff_computed_once_per_scan(self):
        with tempfile.TemporaryDirectory() as td:
            jg = Path(td) / "M1" / "A0" / "JG"
            jg.mkdir(parents=True)
            (jg / "a.dxf").write_text("x", encoding="ascii")
            (jg / "b.dxf").write_text("x", encoding="ascii")

            with mock.patch("core.service.time.time", return_value=1000.0) as now:
                results = scan_and_check(td, minutes=10)

            self.assertEqual(len(results), 2)
            self.assertEqual(now.call_count, 1)

    def test_positive_minutes_filters_old_files(self):
        with tempfile.TemporaryDirectory() as td:
            jg = Path(td) / "M1" / "A0" / "JG"
            jg.mkdir(parents=True)
            old = jg / "old.dxf"
            old.write_text("x", encoding="ascii")
            os.utime(old, (1, 1))
            new = jg / "new.dxf"
            new.write_text("x", encoding="ascii")

            with mock.patch("core.service.time.time", return_value=1_000_000_000.0):
                results = scan_and_check(td, minutes=10)

            self.assertEqual([r.path for r in results], [new])

    def test_stat_failure_becomes_error_result(self):
        with tempfile.TemporaryDirectory() as td:
            missing = Path(td) / "M1" / "A0" / "JG" / "gone.dxf"
            model = ModelFiles(model="M1", version="A0", root=Path(td), jg=[missing])
            with mock.patch("core.service.collect_models", return_value=[model]):
                results = scan_and_check(td, minutes=10)

            self.assertEqual(len(results), 1)
            result = results[0]
            self.assertEqual((result.model, result.version, result.kind), ("M1", "A0", "jg"))
            self.assertEqual(result.path, missing)
            self.assertEqual(result.status, "error")
            self.assertTrue(result.issues[0].message.startswith("无法读取文件状态："))


if __name__ == "__main__":
    unittest.main()

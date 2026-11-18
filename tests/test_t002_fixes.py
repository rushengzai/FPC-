"""T002 回归：整圆 Gerber、正式读取重试、快照 stat 失败、兄弟目录枚举范围。"""

from __future__ import annotations

import ctypes
import tempfile
import unittest
import warnings
from pathlib import Path
from unittest import mock

import gerbonara
from gerbonara import GerberFile
from gerbonara.apertures import CircleAperture
from gerbonara.graphic_objects import Arc
from gerbonara.utils import MM

from core import checks, service
from core.scanner import ModelFiles
from core.service import check_items
from helpers import make_dxf
from ui.monitor import collect_snapshot, plan_snapshot


def _write_circle_gerber(path: Path, g_code: str) -> Path:
    """G75 多象限整圆：起点与终点同为 (120,0)，圆心偏移 (120,0)，光圈 0.2mm。"""
    path.write_text(
        "%FSLAX46Y46*%\n%MOMM*%\n%ADD10C,0.200*%\nD10*\nG75*\n"
        "X120000000Y0D02*\n" + g_code + "X120000000Y0I120000000J0D01*\nM02*\n",
        encoding="ascii")
    return path


def _quiet(func, *args, **kwargs):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return func(*args, **kwargs)


class TestGerberFullCircle(unittest.TestCase):
    def _arc(self, clockwise):
        return Arc(120.0, 0.0, 120.0, 0.0, 120.0, 0.0, clockwise,
                   CircleAperture(0.2, unit=MM), unit=MM)

    def _width(self, arc):
        g = GerberFile(objects=[arc])
        (xmin, _ymin), (xmax, _ymax) = checks._gerber_fast_bbox(g)
        return xmax - xmin

    def test_full_circle_both_directions(self):
        for clockwise in (False, True):
            with self.subTest(clockwise=clockwise):
                self.assertAlmostEqual(self._width(self._arc(clockwise)), 240.2, delta=1e-6)

    def test_parsed_full_circle_is_full_board(self):
        for g_code in ("G02", "G03"):
            with self.subTest(code=g_code), tempfile.TemporaryDirectory() as td:
                path = _write_circle_gerber(Path(td) / "circle.gbr", g_code)
                issues, evidence = _quiet(checks.check_board_gerber, path)
                self.assertEqual(issues, [])
                self.assertIn("240.2mm", evidence)


class TestFormalReadRetry(unittest.TestCase):
    def setUp(self):
        service._result_cache.clear()

    def test_jg_formal_read_permission_error_is_retried(self):
        with tempfile.TemporaryDirectory() as td:
            path = make_dxf(td, "wide.dxf",
                            lambda msp: msp.add_lwpolyline([(0, 0), (245, 0), (245, 100)]))
            items = [("M", "A0", path, "jg", [])]
            calls = []
            real_read = checks._read_dxf

            def flaky(p):
                calls.append(p)
                if len(calls) == 1:
                    raise PermissionError("locked")
                return real_read(p)

            with mock.patch.object(checks, "_read_dxf", flaky):
                first = check_items(items)[0]
                second = check_items(items)[0]

        self.assertEqual(first.status, "error")
        self.assertEqual(second.status, "ok")
        self.assertEqual(len(calls), 2, "第二次必须真正调用正式读取入口")

    def test_gerber_formal_read_permission_error_is_retried(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "board.gbr"
            path.write_text(
                "%FSLAX46Y46*%\n%MOMM*%\n%ADD10C,0.100*%\nD10*\n"
                "X0Y0D02*\nX245000000Y0D01*\nM02*\n", encoding="ascii")
            items = [("M", "A0", path, "gerber", [])]
            calls = []
            real_open = gerbonara.GerberFile.open

            def flaky(p, *args, **kwargs):
                calls.append(p)
                if len(calls) == 1:
                    raise PermissionError("locked")
                return real_open(p, *args, **kwargs)

            with mock.patch.object(gerbonara.GerberFile, "open", flaky):
                first = check_items(items)[0]
                second = check_items(items)[0]

        self.assertEqual(first.status, "error")
        self.assertEqual(second.status, "ok")
        self.assertEqual(len(calls), 2, "第二次必须真正调用正式读取入口")


class TestWindowsTransientErrors(unittest.TestCase):
    """共享目录断连/超时：winerror 64/121 同样允许同指纹重试。"""

    def setUp(self):
        service._result_cache.clear()

    def _run_jg(self, winerror):
        with tempfile.TemporaryDirectory() as td:
            path = make_dxf(td, "wide.dxf",
                            lambda msp: msp.add_lwpolyline([(0, 0), (245, 0), (245, 100)]))
            before = path.stat()
            items = [("M", "A0", path, "jg", [])]
            calls = []
            real_read = checks._read_dxf

            def flaky(p):
                calls.append(p)
                if len(calls) == 1:
                    raise ctypes.WinError(winerror)
                return real_read(p)

            with mock.patch.object(checks, "_read_dxf", flaky):
                first = check_items(items)[0]
                second = check_items(items)[0]
            after = path.stat()
        self.assertEqual((before.st_size, before.st_mtime_ns),
                         (after.st_size, after.st_mtime_ns))
        return first, second, calls

    def _run_gerber(self, winerror):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "board.gbr"
            path.write_text(
                "%FSLAX46Y46*%\n%MOMM*%\n%ADD10C,0.100*%\nD10*\n"
                "X0Y0D02*\nX245000000Y0D01*\nM02*\n", encoding="ascii")
            before = path.stat()
            items = [("M", "A0", path, "gerber", [])]
            calls = []
            real_open = gerbonara.GerberFile.open

            def flaky(p, *args, **kwargs):
                calls.append(p)
                if len(calls) == 1:
                    raise ctypes.WinError(winerror)
                return real_open(p, *args, **kwargs)

            with mock.patch.object(gerbonara.GerberFile, "open", flaky):
                first = check_items(items)[0]
                second = check_items(items)[0]
            after = path.stat()
        self.assertEqual((before.st_size, before.st_mtime_ns),
                         (after.st_size, after.st_mtime_ns))
        return first, second, calls

    def test_jg_winerror_64_and_121_retry(self):
        for winerror in (64, 121):
            with self.subTest(winerror=winerror):
                first, second, calls = self._run_jg(winerror)
                self.assertEqual(first.status, "error")
                self.assertEqual(first.issues[0].error_kind, "transient_io")
                self.assertEqual(second.status, "ok")
                self.assertEqual(len(calls), 2)

    def test_gerber_winerror_64_and_121_retry(self):
        for winerror in (64, 121):
            with self.subTest(winerror=winerror):
                first, second, calls = self._run_gerber(winerror)
                self.assertEqual(first.status, "error")
                self.assertEqual(first.issues[0].error_kind, "transient_io")
                self.assertEqual(second.status, "ok")
                self.assertEqual(len(calls), 2)


class TestSnapshotStatFailure(unittest.TestCase):
    def test_gko1_stat_failure_keeps_diagnostics_and_recovers(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            jg = root / "A0" / "JG"
            jg.mkdir(parents=True)
            gko1 = make_dxf(jg, "M-gko1-.dxf",
                            lambda msp: msp.add_lwpolyline([(0, 0), (245, 0), (245, 100)]))
            ok = make_dxf(jg, "M-ct-.dxf",
                          lambda msp: msp.add_lwpolyline([(0, 0), (245, 0), (245, 100)]))
            models = [ModelFiles(model="M", version="A0", root=root, jg=[gko1, ok])]
            # 枚举之后文件消失：第一遍 stat 失败，第二遍依赖计算不能 KeyError
            gko1.unlink()
            with mock.patch("ui.monitor.collect_models", return_value=models):
                entries, diagnostics = collect_snapshot(str(root), connector_mode=True)

            self.assertNotIn(str(gko1), entries)
            self.assertIn(str(ok), entries)
            self.assertTrue(any(str(path) == str(gko1) for path, _reason in diagnostics))

            # 恢复后可读：连续两张正常快照应把它排进检查
            make_dxf(jg, "M-gko1-.dxf",
                     lambda msp: msp.add_lwpolyline([(0, 0), (245, 0), (245, 100)]))
            recovered, _ = collect_snapshot(str(root), connector_mode=True)
            first = plan_snapshot({}, {}, recovered)
            second = plan_snapshot({}, first.pending, recovered)
            self.assertIn(gko1, [item[2] for item in second.items])

    def test_ratio_drill_stat_failure_keeps_diagnostics_and_recovers(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            drl = root / "A0" / "DRL"
            (drl / "一比一").mkdir(parents=True)
            base = _write_excellon(drl / "一比一" / "LOT F01.DRL", [(10.0, 20.0)])
            ratio = _write_excellon(drl / "LOT F01X+1.0Y+3.0.DRL", [(10.001, 20.006)])
            models = [ModelFiles(model="M", version="A0", root=root, drl=[ratio, base])]
            ratio.unlink()
            with mock.patch("ui.monitor.collect_models", return_value=models):
                entries, diagnostics = collect_snapshot(str(root))

            self.assertNotIn(str(ratio), entries)
            self.assertIn(str(base), entries)
            self.assertTrue(any(str(path) == str(ratio) for path, _reason in diagnostics))

            # 恢复比例文件后，依赖指纹应重新指向基准
            _write_excellon(drl / "LOT F01X+1.0Y+3.0.DRL", [(10.001, 20.006)])
            recovered, _ = collect_snapshot(str(root))
            self.assertIn(str(ratio), recovered)
            self.assertEqual(recovered[str(ratio)].stamp.deps[1], str(base))


def _write_excellon(path: Path, holes) -> Path:
    lines = ["M48", "METRIC,TZ", ";FILE_FORMAT=3:3", "T1C0.300", "%", "T1"]
    lines.extend("X%.3fY%.3f" % (x, y) for x, y in holes)
    lines.append("M30")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="ascii")
    return path


class TestSiblingEnumerationScope(unittest.TestCase):
    def setUp(self):
        service._result_cache.clear()

    def _counts(self):
        calls = []
        real = checks.sibling_dxf_names

        def wrapper(parent, cache=None):
            if cache is None or parent not in cache:
                calls.append(Path(parent))
            return real(parent, cache)

        return calls, wrapper

    def test_gko2_and_plain_gko_do_not_enumerate(self):
        with tempfile.TemporaryDirectory() as td:
            jg = Path(td) / "A0" / "JG"
            jg.mkdir(parents=True)
            names = ["M-gko2-.dxf", "M-gko-.dxf"]
            paths = [make_dxf(jg, name,
                              lambda msp: msp.add_lwpolyline([(0, 0), (245, 0), (245, 100)]))
                     for name in names]
            items = [("M", "A0", path, "jg", []) for path in paths]
            calls, wrapper = self._counts()
            with mock.patch.object(checks, "sibling_dxf_names", wrapper):
                check_items(items, connector_mode=True)

        self.assertEqual(calls, [], "gko2 与普通 gko 不依赖同目录兄弟文件")

    def test_single_pcs_gko1_does_not_enumerate(self):
        with tempfile.TemporaryDirectory() as td:
            jg = Path(td) / "A0" / "JG"
            jg.mkdir(parents=True)
            gko1 = make_dxf(jg, "M-gko1-.dxf",
                            lambda msp: msp.add_lwpolyline([(0, 0), (245, 0), (245, 100)]))
            calls, wrapper = self._counts()
            with mock.patch.object(checks, "sibling_dxf_names", wrapper):
                check_items([("M", "A0", gko1, "jg", [])], connector_mode=False)

        self.assertEqual(calls, [])

    def test_connector_mode_gko1_still_detects_gko2_changes(self):
        with tempfile.TemporaryDirectory() as td:
            jg = Path(td) / "A0" / "JG"
            jg.mkdir(parents=True)
            gko1 = make_dxf(jg, "M-gko1-.dxf",
                            lambda msp: msp.add_lwpolyline([(0, 0), (245, 0), (245, 100)]))
            gko2 = make_dxf(jg, "M-gko2-.dxf",
                            lambda msp: msp.add_lwpolyline([(0, 0), (245, 0), (245, 100)]))
            items = [("M", "A0", gko1, "jg", [])]
            calls, wrapper = self._counts()
            with mock.patch.object(checks, "sibling_dxf_names", wrapper):
                with_gko2 = check_items(items, connector_mode=True)[0]
                first_batch = len(calls)
                gko2.unlink()
                without_gko2 = check_items(items, connector_mode=True)[0]
                second_batch = len(calls) - first_batch

        self.assertEqual(first_batch, 1)
        self.assertEqual(second_batch, 1)
        self.assertEqual(_detail(with_gko2, "连接位检查").verdict, "skip")
        self.assertEqual(_detail(without_gko2, "连接位检查").verdict, "fail")


def _detail(result, name):
    for item in result.checks:
        if item.name == name:
            return item
    raise AssertionError("缺少检查项：%s" % name)


if __name__ == "__main__":
    unittest.main()

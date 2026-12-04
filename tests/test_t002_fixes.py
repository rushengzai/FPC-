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
from core.checks import dxf_io, gerber_drill
from core.scanner import ModelFiles
from core.service import check_items
from helpers import make_dxf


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
        (xmin, _ymin), (xmax, _ymax) = gerber_drill._gerber_fast_bbox(g)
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
            real_read = dxf_io._read_dxf

            def flaky(p):
                calls.append(p)
                if len(calls) == 1:
                    raise PermissionError("locked")
                return real_read(p)

            with mock.patch.object(dxf_io, "_read_dxf", flaky):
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
            real_read = dxf_io._read_dxf

            def flaky(p):
                calls.append(p)
                if len(calls) == 1:
                    raise ctypes.WinError(winerror)
                return real_read(p)

            with mock.patch.object(dxf_io, "_read_dxf", flaky):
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

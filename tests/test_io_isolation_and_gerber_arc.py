"""验证 DXF 错误隔离、临时读取重试、目录依赖失效及 Gerber 圆弧和整圆边界。"""

from __future__ import annotations

import ctypes
import os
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
from core.checks import dxf_io, gerber_drill, mirror_text
from core.models import CHECK_NAMES, Issue
from core.scanner import ModelFiles
from core.service import _combine_ct_issues, check_items
from helpers import make_dxf, make_dxf_doc


def _write_excellon(path: Path, holes) -> Path:
    """最小可解析 Excellon（公制 3:3，坐标 mm）。"""
    lines = ["M48", "METRIC,TZ", ";FILE_FORMAT=3:3", "T1C0.300", "%", "T1"]
    lines.extend("X%.3fY%.3f" % (x, y) for x, y in holes)
    lines.append("M30")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="ascii")
    return path


def _stamps(entries) -> dict:
    return {key: entry.stamp for key, entry in entries.items()}


def _advance_mtime(path: Path) -> None:
    """推进 mtime，避免同一时钟精度内改写不被识别。"""
    stat = path.stat()
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 10_000_000))


def _detail(result, name):
    for item in result.checks:
        if item.name == name:
            return item
    raise AssertionError("缺少检查项：%s" % name)


class TestDxfErrorIsolation(unittest.TestCase):
    """单个 DXF 的读取异常不能中断同批其余文件。"""

    def setUp(self):
        service._result_cache.clear()

    def test_hidden_layer_cb_reports_error_without_breaking_batch(self):
        def build(doc):
            doc.layers.add("HIDE")
            doc.layers.get("HIDE").off()
            doc.modelspace().add_lwpolyline(
                [(0, 0), (100, 0), (100, 100)], dxfattribs={"layer": "HIDE"})

        with tempfile.TemporaryDirectory() as td:
            hidden = make_dxf_doc(td, "M-cb.dxf", build)
            good = make_dxf(td, "M-plate.dxf",
                            lambda msp: msp.add_lwpolyline([(0, 0), (245, 0), (245, 100)]))
            results = check_items([("M", "A0", hidden, "jg", []),
                                   ("M", "A0", good, "jg", [])])

        self.assertEqual(len(results), 2)
        self.assertEqual(results[0].status, "error")
        self.assertEqual(results[1].status, "ok")
        self.assertEqual(_detail(results[0], CHECK_NAMES["mirror"]).verdict, "error")
        self.assertIn("没有可识别的图形", results[0].issues[0].message)

    def test_solid_read_failure_returns_pair(self):
        with tempfile.TemporaryDirectory() as td:
            path = make_dxf(td, "a.dxf", lambda msp: msp.add_lwpolyline([(0, 0), (10, 0)]))
            doc, error = checks.load_dxf(path)
            self.assertIsNone(error)
            with mock.patch.object(mirror_text, "iter_entities", side_effect=RuntimeError("boom")):
                issues, evidence = checks.check_solid_doc(doc)

        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0].rule, "error")
        self.assertIn("读取实体失败", issues[0].message)
        self.assertEqual(evidence, "")

    def test_combine_ct_issues_keeps_error(self):
        combined = _combine_ct_issues([Issue("error", "文件里没有可识别的图形")], [])
        self.assertEqual([issue.rule for issue in combined], ["error"])
        self.assertIn("没有可识别的图形", combined[0].message)


class TestGerberArcBoundingBox(unittest.TestCase):
    """圆光圈弧按绝对圆心计算，几何宽以真值为准（不以库的弧算法为真值）。"""

    def _arc(self, x1, y1, x2, y2, cx, cy, clockwise):
        return Arc(x1, y1, x2, y2, cx, cy, clockwise,
                   CircleAperture(0.2, unit=MM), unit=MM)

    def _width(self, arc):
        g = GerberFile(objects=[arc])
        (xmin, _ymin), (xmax, _ymax) = gerber_drill._gerber_fast_bbox(g)
        return xmax - xmin

    def test_half_circle_width_240_2(self):
        arc = self._arc(120.0, 0.0, 360.0, 0.0, 120.0, 0.0, False)
        self.assertAlmostEqual(self._width(arc), 240.2, delta=1e-6)

    def test_translation_keeps_width(self):
        arc = self._arc(1120.0, 500.0, 1360.0, 500.0, 120.0, 0.0, False)
        self.assertAlmostEqual(self._width(arc), 240.2, delta=1e-6)

    def test_clockwise_half_circle_same_width(self):
        arc = self._arc(120.0, 0.0, 360.0, 0.0, 120.0, 0.0, True)
        self.assertAlmostEqual(self._width(arc), 240.2, delta=1e-6)

    def test_parsed_gerber_is_full_board(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "arc.gbr"
            path.write_text(
                "%FSLAX46Y46*%\n%MOMM*%\n%ADD10C,0.200*%\nD10*\nG75*\n"
                "X120000000Y0D02*\nG03X360000000Y0I120000000J0D01*\nM02*\n",
                encoding="ascii")
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                issues, evidence = checks.check_board_gerber(path)
        self.assertEqual(issues, [])
        self.assertIn("240.2mm", evidence)


class TestTransientIoRetry(unittest.TestCase):
    """打开阶段的临时 I/O 错误不写缓存，同指纹下一轮重试。"""

    def setUp(self):
        service._result_cache.clear()

    @staticmethod
    def _flaky_open():
        real_open = open
        state = {"first": True}

        def opener(*args, **kwargs):
            if state["first"]:
                state["first"] = False
                raise PermissionError("文件被占用")
            return real_open(*args, **kwargs)

        return opener

    def test_jg_transient_open_error_is_retried(self):
        with tempfile.TemporaryDirectory() as td:
            path = make_dxf(td, "wide.dxf",
                            lambda msp: msp.add_lwpolyline([(0, 0), (245, 0), (245, 100)]))
            items = [("M", "A0", path, "jg", [])]
            with mock.patch("builtins.open", self._flaky_open()):
                first = check_items(items)[0]
                second = check_items(items)[0]

        self.assertEqual(first.status, "error")
        self.assertEqual(second.status, "ok")

    def test_gerber_transient_open_error_is_retried(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "board.gbr"
            path.write_text(
                "%FSLAX46Y46*%\n%MOMM*%\n%ADD10C,0.100*%\nD10*\n"
                "X0Y0D02*\nX245000000Y0D01*\nM02*\n", encoding="ascii")
            items = [("M", "A0", path, "gerber", [])]
            with mock.patch("builtins.open", self._flaky_open()):
                first = check_items(items)[0]
                second = check_items(items)[0]

        self.assertEqual(first.status, "error")
        self.assertEqual(second.status, "ok")


class TestSiblingEnumeration(unittest.TestCase):
    """兄弟文件枚举只在连片 gko 场景发生，每批每目录最多一次。"""

    def setUp(self):
        service._result_cache.clear()

    def _count_calls(self):
        calls = []
        real = checks.sibling_dxf_names

        def wrapper(parent, cache=None):
            # 只统计真正发生的目录枚举：命中批次缓存不算
            if cache is None or parent not in cache:
                calls.append(Path(parent))
            return real(parent, cache)

        return calls, wrapper

    def test_plain_jg_never_enumerates_siblings(self):
        with tempfile.TemporaryDirectory() as td:
            jg = Path(td) / "A0" / "JG"
            jg.mkdir(parents=True)
            paths = [make_dxf(jg, "a%d.dxf" % i,
                              lambda msp: msp.add_lwpolyline([(0, 0), (245, 0), (245, 100)]))
                     for i in range(3)]
            items = [("M", "A0", path, "jg", []) for path in paths]
            calls, wrapper = self._count_calls()
            with mock.patch.object(checks, "sibling_dxf_names", wrapper):
                check_items(items, connector_mode=True)
                check_items(items, connector_mode=False)

        self.assertEqual(calls, [], "普通 JG / 单 PCS 批次不得枚举兄弟文件")

    def test_gko1_same_dir_enumerated_once_per_batch(self):
        with tempfile.TemporaryDirectory() as td:
            jg = Path(td) / "A0" / "JG"
            jg.mkdir(parents=True)
            names = ["M-gko1-a.dxf", "M-gko1-b.dxf", "M-gko2-.dxf"]
            paths = [make_dxf(jg, name,
                              lambda msp: msp.add_lwpolyline([(0, 0), (245, 0), (245, 100)]))
                     for name in names]
            items = [("M", "A0", path, "jg", []) for path in paths]
            calls, wrapper = self._count_calls()
            with mock.patch.object(checks, "sibling_dxf_names", wrapper):
                check_items(items, connector_mode=True)
                first_batch = len(calls)
                check_items(items, connector_mode=True)  # 缓存命中批次
                second_batch = len(calls) - first_batch

        self.assertEqual(first_batch, 1, "同批同目录多个 gko1 只能枚举一次")
        self.assertEqual(second_batch, 1, "缓存命中批次仍需一次枚举来构造缓存键")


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


if __name__ == "__main__":
    unittest.main()

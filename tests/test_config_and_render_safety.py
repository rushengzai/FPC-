"""配置校验、预览文件命名与绘图资源释放，以及文字标记缺失时的检查结果。"""

from __future__ import annotations

import errno
import json
import os
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

import ezdxf
import matplotlib.pyplot as plt
from PIL import Image

import config
from core.models import CHECK_NAMES, Issue
from core.render import render_dxf
from core.service import _render_preview, check_items
from helpers import make_dxf


def _write_config(td, payload):
    """在临时目录写 config.json，返回路径；payload 为 str 时原样写入。"""
    path = Path(td) / "config.json"
    text = payload if isinstance(payload, str) else json.dumps(payload)
    path.write_text(text, encoding="utf-8")
    return path


class TestConfigValidation(unittest.TestCase):
    """P1：config.load() 逐项校验，非法值回退 DEFAULT。"""

    def _load(self, td, payload):
        path = _write_config(td, payload)
        with mock.patch("config._config_path", return_value=path):
            return config.load()

    def test_invalid_minutes_falls_back_to_none(self):
        for bad in (0, -5, "30", True, 1.5):
            with self.subTest(bad=bad), tempfile.TemporaryDirectory() as td:
                data = self._load(td, {"minutes": bad})
                self.assertIsNone(data["minutes"])

    def test_invalid_auto_start_falls_back_to_false(self):
        for bad in ("yes", 1, None):
            with self.subTest(bad=bad), tempfile.TemporaryDirectory() as td:
                data = self._load(td, {"auto_start": bad})
                self.assertIs(data["auto_start"], False)

    def test_invalid_notify_falls_back_to_balloon(self):
        for bad in ("email", "BALLOON", None, 123):
            with self.subTest(bad=bad), tempfile.TemporaryDirectory() as td:
                data = self._load(td, {"notify": bad})
                self.assertEqual(data["notify"], "balloon")

    def test_corrupt_json_falls_back_to_all_defaults(self):
        for bad in ("{\"minutes\": 30, ", "[]", "null"):
            with self.subTest(bad=bad), tempfile.TemporaryDirectory() as td:
                self.assertEqual(self._load(td, bad), dict(config.DEFAULT))


class TestConfigSaveSafety(unittest.TestCase):
    def setUp(self):
        config.last_save_error(consume=True)
        self.addCleanup(config.last_save_error, consume=True)

    def test_save_writes_valid_json_atomically_without_leaving_tmp_files(self):
        data = {"last_root": "C:/工程资料", "auto_start": False}
        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / "config.json"
            with mock.patch("config._config_path", return_value=target), \
                    mock.patch("config.os.replace", wraps=os.replace) as replace:
                self.assertTrue(config.save(data))
            temporary, destination = map(Path, replace.call_args.args)
            self.assertEqual(replace.call_count, 1)
            self.assertEqual(temporary.parent, target.parent)
            self.assertNotEqual(temporary, target)
            self.assertEqual(destination, target)
            self.assertEqual(json.loads(target.read_text(encoding="utf-8")), data)
            self.assertEqual(list(target.parent.iterdir()), [target])
            self.assertEqual(config.last_save_error(), "")

    def test_save_retries_transient_permission_error_and_succeeds(self):
        real_replace = os.replace
        attempts = []
        with tempfile.TemporaryDirectory() as td:
            target = _write_config(td, {"minutes": 7})
            original = target.read_bytes()

            def replace_after_lock(source, destination):
                self.assertEqual(target.read_bytes(), original)
                temporary = Path(source)
                self.assertEqual(json.loads(temporary.read_text(encoding="utf-8")), {"minutes": 30})
                attempts.append(temporary)
                if len(attempts) == 1:
                    raise PermissionError("locked")
                self.assertFalse(attempts[0].exists())
                real_replace(source, destination)

            with mock.patch("config._config_path", return_value=target), \
                    mock.patch("config.os.replace", side_effect=replace_after_lock), \
                    mock.patch("config.time.sleep") as sleep:
                self.assertTrue(config.save({"minutes": 30}))
            self.assertEqual(len(set(attempts)), 2)
            sleep.assert_called_once_with(0.05)
            self.assertEqual(json.loads(target.read_text(encoding="utf-8")), {"minutes": 30})
            self.assertEqual(list(target.parent.iterdir()), [target])
            self.assertEqual(config.last_save_error(), "")

    def test_save_failure_preserves_existing_file_and_records_reason(self):
        lock = PermissionError(errno.EACCES, "sharing violation")
        lock.winerror = 32
        cases = (
            (PermissionError("blocked"), "安全软件", [mock.call(0.05), mock.call(0.1)]),
            (lock, "正被其他程序占用", [mock.call(0.05), mock.call(0.1)]),
            (OSError(errno.ENOSPC, "full"), "磁盘空间不足", []),
        )
        for exc, expected_reason, waits in cases:
            with self.subTest(reason=expected_reason), tempfile.TemporaryDirectory() as td:
                target = _write_config(td, {"minutes": 7})
                original = target.read_bytes()
                with mock.patch("config._config_path", return_value=target), \
                        mock.patch("config.os.replace", side_effect=exc) as replace, \
                        mock.patch("config.time.sleep") as sleep, \
                        self.assertLogs("config", level="WARNING") as log:
                    self.assertFalse(config.save({"minutes": 30}))
                self.assertEqual(replace.call_count, len(waits) + 1)
                self.assertEqual(sleep.call_args_list, waits)
                self.assertIsNotNone(log.records[0].exc_info)
                self.assertEqual(target.read_bytes(), original)
                self.assertEqual(list(target.parent.iterdir()), [target])
                self.assertIn(expected_reason, config.last_save_error())
                self.assertIn(expected_reason, config.last_save_error(consume=True))
                self.assertEqual(config.last_save_error(), "")


class TestPreviewFilename(unittest.TestCase):
    """P1：同一 stem 的不同版本/目录必须生成不同预览文件名。"""

    def test_same_stem_different_source_paths_get_distinct_names(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source_a = root / "A0" / "single.dxf"
            source_b = root / "B0" / "single.dxf"
            for source in (source_a, source_b):
                source.parent.mkdir(parents=True)
                source.write_bytes(b"placeholder")
            preview_dir = root / "previews"
            issues = [Issue("board", "整板宽度不足（测试）")]

            def fake_render(path, issues, out, doc=None):
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(b"png")
                return out

            with mock.patch("core.service.render_dxf", side_effect=fake_render):
                preview_a = _render_preview("M", source_a, issues, preview_dir)
                preview_b = _render_preview("M", source_b, issues, preview_dir)

            self.assertIsNotNone(preview_a)
            self.assertIsNotNone(preview_b)
            self.assertEqual(preview_a.parent, preview_dir)
            self.assertEqual(preview_b.parent, preview_dir)
            self.assertNotEqual(preview_a.name, preview_b.name)
            self.assertRegex(preview_a.name, r"^M_single_[0-9a-f]{8}\.png$")
            self.assertRegex(preview_b.name, r"^M_single_[0-9a-f]{8}\.png$")
            self.assertTrue(preview_a.exists())
            self.assertTrue(preview_b.exists())


class TestTextMarkerMissing(unittest.TestCase):
    """P1：没有 0.2mm 文字小圆时，明细要说明“文字标记缺失”。"""

    def _detail(self, path, name):
        result = check_items([("M", "A0", path, "jg", [])])[0]
        return {c.name: c for c in result.checks}[name]

    def test_ct_detail_reports_missing_text_marker(self):
        def build(msp):
            msp.add_lwpolyline([(1, 0), (100, 0), (100, 100)])
            msp.add_circle((1, 50), 0.5)
            msp.add_circle((100, 50), 0.5)

        with tempfile.TemporaryDirectory() as td:
            path = make_dxf(td, "M-ct-n.dxf", build)
            detail = self._detail(path, CHECK_NAMES["ct_mirror"])

        self.assertEqual(detail.verdict, "pass")
        self.assertIn("文字标记缺失", detail.evidence)
        self.assertNotIn("文字判定正常", detail.evidence)

    def test_bottom_detail_reports_missing_text_marker(self):
        def build(msp):
            msp.add_lwpolyline([(-100, 0), (-1, 0), (-1, 100)])
            msp.add_circle((-100, 50), 0.5)
            msp.add_circle((-1, 50), 0.5)

        with tempfile.TemporaryDirectory() as td:
            path = make_dxf(td, "M-cb.dxf", build)
            detail = self._detail(path, CHECK_NAMES["mirror"])

        self.assertEqual(detail.verdict, "pass")
        self.assertIn("文字标记缺失", detail.evidence)
        self.assertNotIn("文字判定正常", detail.evidence)


class TestRenderFigureCleanup(unittest.TestCase):
    """P1：render_dxf 失败路径也要关闭 figure，不泄漏到常驻进程。"""

    def test_savefig_failure_closes_figure(self):
        with tempfile.TemporaryDirectory() as td:
            path = make_dxf(td, "fig.dxf",
                            lambda msp: msp.add_lwpolyline([(0, 0), (10, 0), (10, 10)], close=True))
            out = Path(td) / "fig.png"
            plt.close("all")

            with mock.patch("matplotlib.figure.Figure.savefig",
                            side_effect=RuntimeError("模拟保存失败")) as patched:
                result = render_dxf(path, [], out)

            self.assertIsNone(result)
            self.assertFalse(out.exists())
            self.assertTrue(patched.called)
            self.assertEqual(plt.get_fignums(), [])


class TestRenderTransparentBackground(unittest.TestCase):
    """预览图背景透明，交由 QML 画布提供对比度。"""

    def test_png_background_is_transparent(self):
        with tempfile.TemporaryDirectory() as td:
            path = make_dxf(
                td,
                "transparent.dxf",
                lambda msp: msp.add_lwpolyline(
                    [(0, 0), (10, 0), (10, 10)], close=True
                ),
            )
            out = Path(td) / "transparent.png"

            self.assertEqual(render_dxf(path, [], out, emit_svg=True), out)
            with Image.open(out) as image:
                self.assertEqual(image.mode, "RGBA")
                self.assertEqual(image.getpixel((0, 0))[3], 0)
                self.assertEqual(image.getpixel((image.width - 1, image.height - 1))[3], 0)

            svg = out.with_suffix(".svg")
            root = ET.parse(svg).getroot()
            self.assertEqual(root.tag.rsplit("}", 1)[-1], "svg")
            self.assertNotIn('style="fill: #ffffff"', svg.read_text(encoding="utf-8"))

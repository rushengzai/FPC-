"""P1-28：目录扫描识别回归测试。

- core.scanner.collect_models：版本目录 / 料号目录 / 上级目录三种入口，
  A0模板与隐藏目录跳过，版本选择（B0/C0 优先、A1/A2/A10 取数值最新）。
所有用例都用临时目录造小型文件，不依赖桌面上的真实样例。
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from core.scanner import ModelFiles, _latest_version, collect_models


def _touch(path: Path, text: str = "x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="ascii")
    return path


def _layout(models) -> list:
    return [(m.model, m.version) for m in models]


class TestCollectModels(unittest.TestCase):
    """P1-28：collect_models 的三种输入路径与版本选择规则。"""

    def test_version_dir_collects_all_three_kinds(self):
        with tempfile.TemporaryDirectory() as td:
            ver = Path(td) / "2S43142A0-S" / "A0"
            jg = _touch(ver / "JG" / "a.dxf")
            gbr = _touch(ver / "GERBER" / "inner" / "b.gbr")
            drl = _touch(ver / "DRL" / "1-1" / "c.drl")

            models = collect_models(ver)

            self.assertEqual(len(models), 1)
            mf = models[0]
            self.assertEqual((mf.model, mf.version), ("2S43142A0-S", "A0"))
            self.assertEqual(mf.root, ver)
            self.assertEqual(mf.jg, [jg])
            self.assertEqual(mf.gerber, [gbr])
            self.assertEqual(mf.drl, [drl])

    def test_model_dir_returns_each_version(self):
        with tempfile.TemporaryDirectory() as td:
            model = Path(td) / "M1"
            for version in ("A0", "B0", "C0"):
                _touch(model / version / "JG" / (version + ".dxf"))

            models = collect_models(model)

            self.assertEqual(_layout(models), [("M1", "A0"), ("M1", "B0"), ("M1", "C0")])
            self.assertEqual([m.root.name for m in models], ["A0", "B0", "C0"])

    def test_parent_dir_picks_newest_numeric_version(self):
        with tempfile.TemporaryDirectory() as td:
            model = Path(td) / "M1"
            for version in ("A1", "A2", "A10"):
                _touch(model / version / "JG" / (version + ".dxf"))

            models = collect_models(Path(td))

            self.assertEqual(_layout(models), [("M1", "A10")])

    def test_parent_dir_prefers_letter_prefixed_versions(self):
        with tempfile.TemporaryDirectory() as td:
            for name, versions in (("M2", ("A0", "B0")), ("M3", ("A0", "B0", "C0"))):
                for version in versions:
                    _touch(Path(td) / name / version / "JG" / (version + ".dxf"))

            got = {m.model: m.version for m in collect_models(Path(td))}

            self.assertEqual(got, {"M2": "B0", "M3": "C0"})

    def test_parent_dir_skips_template_and_hidden_dirs(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            _touch(root / "A0模板" / "JG" / "template.dxf")
            _touch(root / ".cache" / "JG" / "hidden.dxf")
            _touch(root / "M5" / "A0" / "JG" / "real.dxf")

            models = collect_models(root)

            self.assertEqual(_layout(models), [("M5", "A0")])

    def test_model_dir_with_empty_data_dirs_is_skipped(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "M1" / "A0" / "JG").mkdir(parents=True)
            (root / "M2" / "B0" / "GERBER").mkdir(parents=True)

            self.assertEqual(collect_models(root), [])

    def test_nested_dirs_and_case_insensitive_suffixes(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ver = root / "M4" / "A0"
            jg = _touch(ver / "JG" / "UPPER.DXF")
            gbr = _touch(ver / "GERBER" / "deep" / "board.gbr")
            drl = _touch(ver / "DRL" / "deep" / "holes.DRL")
            _touch(ver / "JG" / "ignore.txt")

            models = collect_models(root)

            self.assertEqual(_layout(models), [("M4", "A0")])
            mf = models[0]
            self.assertEqual(mf.jg, [jg])
            self.assertEqual(mf.gerber, [gbr])
            self.assertEqual(mf.drl, [drl])

    def test_latest_version_ignores_non_version_dirs(self):
        with tempfile.TemporaryDirectory() as td:
            model = Path(td) / "M1"
            for version in ("A0", "B0", "C0"):
                (model / version / "JG").mkdir(parents=True)
            empty = Path(td) / "empty"
            empty.mkdir()

            self.assertEqual(_latest_version(model), model / "C0")
            self.assertIsNone(_latest_version(empty))

    def test_missing_root_returns_empty(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(collect_models(Path(td) / "missing"), [])

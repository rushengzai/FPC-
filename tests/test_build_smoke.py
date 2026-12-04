# -*- coding: utf-8 -*-
"""构建脚本绿色版产物冒烟校验测试。"""
from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_build_module():
    spec = importlib.util.spec_from_file_location("fpc_build_script", ROOT / "build" / "build.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


BUILD = _load_build_module()


def _make_valid_green(base: Path) -> Path:
    for rel in BUILD.REQUIRED_GREEN_FILES:
        target = base / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if rel == BUILD.VERSION_JSON_NAME:
            target.write_text(json.dumps({"name": "FPCInspect", "version": BUILD.VERSION}), encoding="utf-8")
        else:
            target.write_bytes(b"ok")
    return base


class TestBuildSmoke(unittest.TestCase):
    def test_installer_run_entry_uses_runasoriginaluser(self):
        script = (ROOT / "build" / "installer.iss").read_text(encoding="utf-8-sig")
        run_section = script.split("[Run]", 1)[1].split("\n[", 1)[0]
        app_entry, = (line for line in run_section.splitlines()
                      if line.startswith('Filename:') and "{#MyAppExeName}" in line)
        flags = app_entry.split("Flags:", 1)[1].split()
        self.assertIn("runasoriginaluser", flags)

    def test_installer_cleans_stale_qml_dirs_on_upgrade(self):
        script = (ROOT / "build" / "installer.iss").read_text(encoding="utf-8-sig")
        delete_section = script.split("[InstallDelete]", 1)[1].split("\n[", 1)[0]
        self.assertIn(r'Name: "{app}\ui\qml"', delete_section)
        self.assertIn(r'Name: "{app}\_internal\ui\qml"', delete_section)

    def test_valid_green_bundle_passes(self):
        with tempfile.TemporaryDirectory() as td:
            green = _make_valid_green(Path(td) / "FPCInspect")
            BUILD.verify_green_bundle(green)

    def test_missing_qml_fails(self):
        with tempfile.TemporaryDirectory() as td:
            green = _make_valid_green(Path(td) / "FPCInspect")
            (green / "ui" / "qml" / "Main.qml").unlink()
            with self.assertRaises(BUILD.BuildError) as ctx:
                BUILD.verify_green_bundle(green)
            self.assertIn("ui/qml/Main.qml", str(ctx.exception))

    def test_mismatched_version_json_fails(self):
        with tempfile.TemporaryDirectory() as td:
            green = _make_valid_green(Path(td) / "FPCInspect")
            (green / BUILD.VERSION_JSON_NAME).write_text(
                json.dumps({"name": "FPCInspect", "version": "0.0.0"}), encoding="utf-8"
            )
            with self.assertRaises(BUILD.BuildError) as ctx:
                BUILD.verify_green_bundle(green)
            self.assertIn("版本不一致", str(ctx.exception))

    def test_leaked_demo_file_fails(self):
        with tempfile.TemporaryDirectory() as td:
            green = _make_valid_green(Path(td) / "FPCInspect")
            demo = green / "ui" / "qml" / "FlowerProgressDemo.qml"
            demo.write_text("import QtQuick 2.15", encoding="utf-8")
            with self.assertRaises(BUILD.BuildError) as ctx:
                BUILD.verify_green_bundle(green)
            self.assertIn("FlowerProgressDemo.qml", str(ctx.exception))

    def test_formal_flower_progress_component_is_allowed(self):
        with tempfile.TemporaryDirectory() as td:
            green = _make_valid_green(Path(td) / "FPCInspect")
            component = green / "ui" / "qml" / "components" / "FlowerProgress.qml"
            component.parent.mkdir(parents=True, exist_ok=True)
            component.write_text("import QtQuick 2.15", encoding="utf-8")
            BUILD.verify_green_bundle(green)


if __name__ == "__main__":
    unittest.main()

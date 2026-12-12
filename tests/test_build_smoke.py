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
    def test_release_version_and_mi_resources(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertEqual(BUILD.VERSION, "1.3.0")
        self.assertIn("**%s**" % BUILD.VERSION, readme.splitlines()[2])
        required = {"ui/qml/views/IntroDialog.qml", "ui/qml/views/MiPage.qml",
                    "ui/qml/views/mi/MiShared.js", "ui/qml/views/mi/MiAlignUtil.js",
                    "PySide2/qml/Qt/labs/settings/qmldir"}
        self.assertTrue(required.issubset(BUILD.REQUIRED_GREEN_FILES))

    def test_upgrade_scope_and_original_user_migration(self):
        script = (ROOT / "build" / "installer.iss").read_text(encoding="utf-8-sig")
        guid = "{8F3A2C4E-7B1D-4E5A-9C2F-6D8B4A1E5F73}"
        for contract in ('#define MyAppId "{%s"' % guid, "AppId={#MyAppId}",
                         "UsePreviousAppDir=yes", "UsePreviousTasks=yes", "PrivilegesRequired=admin",
                         "AppMutex=FPCInspectMutex", "InitializeSetup", "StopRunningApp", "PrepareToInstall",
                         "CurStepChanged", "ExecAsOriginalUser", "Uninstall\\" + guid + "_is1",
                         "'DesktopDirectory'',''Programs'", "MyAppName}.lnk", "--background"):
            self.assertIn(contract, script)
        deletes = script.split("[InstallDelete]", 1)[1].split("\n[", 1)[0]
        entries = [line for line in deletes.splitlines() if line.startswith("Type:")]
        expected = [r"ui\qml", r"_internal\ui\qml", "_internal", "assets", "PySide2", "version.json"]
        self.assertEqual([entry.split('"')[1] for entry in entries], ["{app}\\" + name for name in expected])
        self.assertTrue(all("Check: UpgradingMachineInstall" in entry for entry in entries))
        self.assertNotIn("DelTree(", script)

    def test_installer_launches_as_original_user_from_app_directory(self):
        script = (ROOT / "build" / "installer.iss").read_text(encoding="utf-8-sig")
        run_section = script.split("[Run]", 1)[1].split("\n[", 1)[0]
        app_entry, = (line for line in run_section.splitlines()
                      if line.startswith('Filename:') and "{#MyAppExeName}" in line)
        flags = app_entry.split("Flags:", 1)[1].split()
        self.assertIn('WorkingDir: "{app}"', [field.strip() for field in app_entry.split(";")])
        self.assertIn("runasoriginaluser", flags)

    def test_upgrade_uses_original_desktop_account_without_creating_a_token(self):
        script = (ROOT / "build" / "installer.iss").read_text(encoding="utf-8-sig")
        for obsolete in ("Get-WmiObject", "exit 45", "exit 47", "SaferCreateLevel",
                         "CreateRestrictedToken", "CreateProcessAsUser", "RunFiltered"):
            self.assertNotIn(obsolete, script)
        self.assertIn("if EqualSid(LeftSid, RightSid) then Result := 0 else Result := 40", script)
        init = script.split("function InitializeSetup(): Boolean;", 1)[1].split("\nend;", 1)[0]
        self.assertLess(init.index("DesktopAccountStatus()"), init.index("StopRunningApp()"))
        worker = script.split("function RunAsDesktopUser(", 1)[1].split("\nend;", 1)[0]
        self.assertIn("ExecAsOriginalUser(App, Params,", worker)
        self.assertIn("ewWaitUntilTerminated, Code) then\n    Result := Code", worker)

    def test_admin_migration_cleans_only_the_standard_install_without_running_its_uninstaller(self):
        script = (ROOT / "build" / "installer.iss").read_text(encoding="utf-8-sig")
        migration = script.split("function UninstallLegacyPerUserInstall()", 1)[1].split("\nend;", 1)[0]
        checks = ("$standard=$path.TrimEnd", "$admin=$who.IsInRole(",
                  "if ($admin -and !$standard) {exit 43}", "if (!$admin -and [IO.File]::Exists($exe))",
                  "[Diagnostics.Process]::Start($info)", "if ($standard) {", "RemovePackageTree $folder")
        positions = [migration.index(check) for check in checks]
        self.assertEqual(positions, sorted(positions))

    def test_legacy_uninstaller_waits_for_completion_before_standard_fallback(self):
        script = (ROOT / "build" / "installer.iss").read_text(encoding="utf-8-sig")
        migration = script.split("function UninstallLegacyPerUserInstall()", 1)[1].split("\nend;", 1)[0]
        sequence = ["$p.WaitForExit()", "$i -lt 50", "[Threading.Thread]::Sleep(200)",
                    "if (!$standard -and ((TestLegacyKey)", "if ($standard) {",
                    "RemovePackageTree $folder", "$hkcu.DeleteSubKeyTree($sub)"]
        self.assertEqual(sorted(migration.index(part) for part in sequence),
                         [migration.index(part) for part in sequence])
        self.assertIn("$standard=$path.TrimEnd([char]92) -ieq $dir", migration)
        self.assertIn("$k.Close(); return $true", migration)
        self.assertIn("CheckAncestors $folder", migration)
        self.assertIn("ReparsePoint", migration)
        self.assertIn("$rel -eq ''_internal''", migration)
        self.assertIn("''mi_data''", migration)
        for package in ("shiboken2", "contourpy", "ezdxf", "fontTools", "kiwisolver", "matplotlib",
                        "matplotlib.libs", "numpy", "PIL"):
            self.assertIn("''%s''" % package, migration)
        self.assertIn(r"unins[0-9]+\.(exe|dat)", migration)

    def test_tray_shutdown_requires_consent_and_filters_every_attempt_by_session(self):
        script = (ROOT / "build" / "installer.iss").read_text(encoding="utf-8-sig")
        stop = script.split("function StopRunningApp(): Boolean;", 1)[1].split("\nend;", 1)[0]
        steps = ["IDNO) <> IDYES then Exit", "ProcessIdToSessionId", "$p.SessionId -eq ",
                 "ExecAsOriginalUser(PowerShell, StopCommand", "WaitForAppExit(5)",
                 "Exec(PowerShell, StopCommand", "WaitForAppExit(10)", '/FI "SESSION eq ',
                 "Exec(ExpandConstant('{sys}\\taskkill.exe'), Params"]
        offsets = [stop.index(step) for step in steps]
        self.assertEqual(offsets, sorted(offsets))
        self.assertNotIn("/F /IM", stop)

    def test_fresh_install_needs_no_powershell_or_wmi(self):
        script = (ROOT / "build" / "installer.iss").read_text(encoding="utf-8-sig")
        prepare = script.split("function PrepareToInstall(", 1)[1].split("\nend;", 1)[0]
        self.assertLess(prepare.index("UnderUserData("), prepare.index("HasUserInstallArtifacts()"))
        self.assertIn("if HasUserInstallArtifacts() then begin\n      Code := UninstallLegacyPerUserInstall()", prepare)
        self.assertNotIn("RunAsDesktopUser(", prepare)
        post = script.split("procedure CurStepChanged(", 1)[1].split("\nend;", 1)[0]
        self.assertLess(post.index("not RegValueExists("), post.index("RunAsDesktopUser("))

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

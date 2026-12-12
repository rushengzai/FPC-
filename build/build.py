# -*- coding: utf-8 -*-
"""FPCInspect 一键构建脚本。

流程：读取版本 -> 生成 build/version.iss -> 运行单元测试 -> PyInstaller 绿色版
      -> 写入 version.json -> 调用 Inno Setup 生成安装包。

用法（在项目根目录执行）：
    python build/build.py                 # 完整构建（测试 + 绿色版 + 安装包）
    python build/build.py --skip-tests    # 跳过单元测试（不建议）
    python build/build.py --green-only    # 只生成绿色版
    python build/build.py --iscc "D:\Inno Setup 6\ISCC.exe"

Inno Setup 编译器查找顺序：--iscc 参数 -> 环境变量 ISCC -> PATH -> 注册表安装记录
-> 常见安装目录（Program Files / 用户目录）。找不到时给出明确提示，
不在脚本里写死某台机器的路径；可用环境变量 ISCC 指定。
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

BUILD_DIR = Path(__file__).resolve().parent
ROOT = BUILD_DIR.parent
DIST_DIR = ROOT / "dist"
GREEN_DIR = DIST_DIR / "FPCInspect"
GENERIC_GREEN_DIR = DIST_DIR / "FPCInspect_Generic"
INSTALLER_DIR = DIST_DIR / "installer"
WORK_DIR = BUILD_DIR / "pyinstaller"
SPEC_FILE = ROOT / "FPCInspect.spec"
ISS_FILE = BUILD_DIR / "installer.iss"
GENERIC_ISS_FILE = BUILD_DIR / "installer_generic.iss"
VERSION_ISS = BUILD_DIR / "version.iss"
VERSION_JSON_NAME = "version.json"
MI_EDITION_JSON_NAME = "mi_edition.json"
LOG_FILE = DIST_DIR / "build.log"
INSTALLER_LAUNCHER_NAME = "启动安装.cmd"
GENERIC_INSTALLER_LAUNCHER_NAME = "启动安装_通用版.cmd"
EDITION_XYTD = "xytd"
EDITION_GENERIC = "generic"
INSTALLER_PREFIX = "FPC工程自检工具_安装_v"
GENERIC_INSTALLER_PREFIX = "FPC工程自检工具_通用版_安装_v"

if str(BUILD_DIR) not in sys.path:
    sys.path.insert(0, str(BUILD_DIR))

from version import VERSION  # noqa: E402  （版本唯一来源：build/version.py）


class BuildError(Exception):
    """构建过程中的可预期失败。"""


def _safe_print(text: str = "") -> None:
    """控制台编码不是 UTF-8 时也不至于让构建因为中文输出崩掉。"""
    try:
        print(text, flush=True)
    except UnicodeEncodeError:
        encoding = getattr(sys.stdout, "encoding", None) or "utf-8"
        sys.stdout.write(text.encode(encoding, "replace").decode(encoding) + "\n")
        sys.stdout.flush()


class BuildLog:
    """同时写控制台和 dist/build.log。"""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = self.path.open("a", encoding="utf-8")

    def write(self, text: str = "") -> None:
        _safe_print(text)
        self._fh.write(text + "\n")
        self._fh.flush()

    def close(self) -> None:
        try:
            self._fh.close()
        except Exception:
            pass


def _run(cmd, log: BuildLog, cwd: Path = ROOT) -> int:
    log.write("[cmd] " + " ".join(str(part) for part in cmd))
    started = time.time()
    code = subprocess.run([str(part) for part in cmd], cwd=str(cwd)).returncode
    log.write("[cmd] 退出码 %d，耗时 %.1fs" % (code, time.time() - started))
    if code != 0:
        raise BuildError("命令失败（退出码 %d）：%s" % (code, " ".join(str(part) for part in cmd)))
    return code


def collect_env_info(log: BuildLog) -> None:
    """把解释器和依赖版本写进构建日志，便于复现问题现场。"""
    log.write("[env] 构建时间 %s" % datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    log.write("[env] 应用版本 %s（唯一来源 build/version.py）" % VERSION)
    log.write("[env] Python %s" % sys.version.replace("\n", " "))
    log.write("[env] 解释器 %s" % sys.executable)
    log.write("[env] 系统 %s / %s" % (platform.platform(), platform.machine()))
    try:
        from importlib import metadata  # Python 3.8+
    except Exception:
        metadata = None
    for name in ("PyInstaller", "PySide2", "shiboken2", "ezdxf", "gerbonara", "matplotlib", "numpy", "openpyxl"):
        version_text = "未安装"
        if metadata is not None:
            try:
                version_text = metadata.version(name)
            except Exception:
                version_text = "未安装"
        log.write("[env] %-12s %s" % (name, version_text))


def write_version_iss(log: BuildLog) -> None:
    """生成 installer.iss 的 #include 片段，版本号只来自 build/version.py。"""
    content = (
        "; 本文件由 build/build.py 自动生成，请勿手工修改。\n"
        "; 版本唯一来源：build/version.py 的 VERSION 常量。\n"
        '#define MyAppVersion "%s"\n' % VERSION
    )
    VERSION_ISS.write_text(content, encoding="utf-8")
    log.write("[version] 已生成 %s（MyAppVersion=%s）" % (VERSION_ISS, VERSION))


def run_tests(log: BuildLog) -> None:
    log.write("[test] 运行单元测试（失败将中止打包）")
    tests_dir = ROOT / "tests"
    if not tests_dir.is_dir():
        raise BuildError("未找到 tests 目录：%s" % tests_dir)
    _run([sys.executable, "-m", "unittest", "discover", "tests", "-v"], log)


def _make_writable(path: Path) -> None:
    try:
        path.chmod(path.stat().st_mode | 0o200)
    except OSError:
        pass


def clean_green_dir(log: BuildLog, edition: str = EDITION_XYTD) -> None:
    """清理上一次的绿色版产物。

    旧产物可能带只读属性（从只读的 assets 复制而来），直接 rmtree 会
    PermissionError，所以先去掉只读位再删；删不掉通常是程序还在运行。
    """
    green_dir = GENERIC_GREEN_DIR if edition == EDITION_GENERIC else GREEN_DIR
    resolved_green = green_dir.resolve()
    if resolved_green != DIST_DIR.resolve() / green_dir.name:
        raise BuildError("绿色版输出目录不能指向其他位置：%s" % green_dir)
    if not green_dir.exists():
        return
    log.write("[pyinstaller] 清理旧产物 %s" % green_dir)
    for item in green_dir.rglob("*"):
        if item.is_file() and resolved_green in item.resolve().parents:
            _make_writable(item)
    _make_writable(green_dir)
    last_error = None
    for _ in range(3):
        try:
            shutil.rmtree(str(green_dir))
            return
        except OSError as exc:
            last_error = exc
            time.sleep(0.5)
    raise BuildError(
        "无法清理旧产物目录 %s（%s）。请先关闭正在运行的 FPCInspect 后重试。" % (green_dir, last_error)
    )


def _build_with_pyinstaller(log: BuildLog, dist_dir: Path, work_dir: Path) -> Path:
    log.write("[pyinstaller] 工作目录 %s" % work_dir)
    log.write("[pyinstaller] 输出目录 %s" % dist_dir)
    _run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--clean",
            "--distpath",
            str(dist_dir),
            "--workpath",
            str(work_dir),
            str(SPEC_FILE),
        ],
        log,
    )
    bundle = dist_dir / "FPCInspect"
    exe = bundle / "FPCInspect.exe"
    if not exe.is_file():
        raise BuildError("PyInstaller 未生成主程序：%s" % exe)
    return bundle


def build_green(log: BuildLog, edition: str = EDITION_XYTD) -> None:
    if not SPEC_FILE.is_file():
        raise BuildError("未找到 PyInstaller 配置：%s" % SPEC_FILE)
    if edition == EDITION_GENERIC:
        DIST_DIR.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".generic-", dir=str(DIST_DIR)) as tmp:
            staging = Path(tmp)
            bundle = _build_with_pyinstaller(log, staging / "dist", staging / "work")
            write_version_json(log, edition, green_dir=bundle)
            (bundle / MI_EDITION_JSON_NAME).write_text(
                json.dumps({"edition": EDITION_GENERIC}), encoding="utf-8"
            )
            verify_green_bundle(bundle, log, edition)
            clean_green_dir(log, edition)
            bundle.replace(GENERIC_GREEN_DIR)
        green_dir = GENERIC_GREEN_DIR
    else:
        clean_green_dir(log)
        green_dir = _build_with_pyinstaller(log, DIST_DIR, WORK_DIR)
    log.write("[pyinstaller] 主程序 %s" % (green_dir / "FPCInspect.exe"))


def write_version_json(
    log: BuildLog, edition: str = EDITION_XYTD, *, green_dir: Path = None
) -> Path:
    """打包目录里写一份版本信息，程序启动时读取用于界面/日志显示。"""
    payload = {
        "name": "FPCInspect",
        "version": VERSION,
        "built_at": datetime.now().isoformat(timespec="seconds"),
    }
    if edition == EDITION_GENERIC:
        payload["edition"] = EDITION_GENERIC
    if green_dir is None:
        green_dir = GENERIC_GREEN_DIR if edition == EDITION_GENERIC else GREEN_DIR
    target = green_dir / VERSION_JSON_NAME
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    log.write("[version] 已写入 %s" % target)
    return target


REQUIRED_GREEN_FILES = (
    "FPCInspect.exe",
    VERSION_JSON_NAME,
    "ui/qml/Main.qml",
    "ui/qml/Theme.qml",
    "ui/qml/views/IntroDialog.qml",
    "ui/qml/views/MiPage.qml",
    "ui/qml/views/mi/MiShared.js",
    "ui/qml/views/mi/MiAlignUtil.js",
    "PySide2/qml/Qt/labs/settings/qmldir",
    "assets/app.ico",
)
FORBIDDEN_GREEN_NAMES = (
    "FlowerProgressDemo.qml",
    "app_progress_demo.py",
    "_audit.py",
    "_audit2.py",
)


def _locate_bundle_file(green_dir: Path, rel_path: str):
    """兼容 PyInstaller 5 根目录与 _internal 目录布局。"""
    for base in (green_dir, green_dir / "_internal"):
        candidate = base / rel_path
        if candidate.is_file():
            return candidate
    return None


def _read_bundle_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, RecursionError) as exc:
        raise BuildError("绿色版 %s 无法解析：%s" % (path.name, exc)) from exc
    if not isinstance(data, dict):
        raise BuildError("绿色版 %s 必须为 JSON 对象" % path.name)
    return data


def verify_green_bundle(
    green_dir: Path = GREEN_DIR, log: BuildLog = None, edition: str = EDITION_XYTD
) -> None:
    """校验绿色版关键资源齐全、版本一致，且未混入演示或临时审计脚本。"""
    missing = [rel for rel in REQUIRED_GREEN_FILES if _locate_bundle_file(green_dir, rel) is None]
    if missing:
        raise BuildError("绿色版产物缺少必要文件：%s" % ", ".join(missing))

    if edition == EDITION_GENERIC:
        metadata = _read_bundle_json(green_dir / MI_EDITION_JSON_NAME)
        if metadata.get("edition") != EDITION_GENERIC:
            raise BuildError("绿色版 %s 的 edition 必须为 generic" % MI_EDITION_JSON_NAME)

    payload = _read_bundle_json(green_dir / VERSION_JSON_NAME)
    if payload.get("version") != VERSION:
        raise BuildError(
            "绿色版 version.json 版本不一致：期望 %s，实际 %r" % (VERSION, payload.get("version"))
        )

    forbidden_set = {name.lower() for name in FORBIDDEN_GREEN_NAMES}
    leaked = sorted(
        str(item.relative_to(green_dir)).replace("\\", "/")
        for item in green_dir.rglob("*")
        if item.is_file() and (item.name.lower() in forbidden_set or item.name.lower().endswith("demo.qml"))
    )
    if leaked:
        raise BuildError("绿色版混入了演示或临时文件：%s" % ", ".join(leaked))

    if log is not None:
        log.write("[smoke] 绿色版产物校验通过（%d 项必需资源齐全，无演示残留）" % len(REQUIRED_GREEN_FILES))


def write_installer_launcher(log: BuildLog, edition: str = EDITION_XYTD) -> Path:
    """生成绕过受限系统 TEMP 的安装启动脚本。"""
    generic = edition == EDITION_GENERIC
    target = INSTALLER_DIR / (GENERIC_INSTALLER_LAUNCHER_NAME if generic else INSTALLER_LAUNCHER_NAME)
    prefix = GENERIC_INSTALLER_PREFIX if generic else INSTALLER_PREFIX
    content = r'''@echo off
chcp 65001 >nul
setlocal
set "BASE=%~dp0"
set "TEMP=%BASE%_installer_tmp@TEMP_SUFFIX@"
set "TMP=%TEMP%"
if not exist "%TEMP%" mkdir "%TEMP%" >nul 2>&1
if not exist "%TEMP%\." (
  echo 无法创建安装临时目录：%TEMP%
  exit /b 1
)
set "PACKAGE=%BASE%@PREFIX@@VERSION@.exe"
if exist "%PACKAGE%" (
  start "" "%PACKAGE%"
  exit /b 0
)
echo 未找到安装包：%PACKAGE%
exit /b 1
'''
    content = content.replace("@PREFIX@", prefix).replace("@VERSION@", VERSION)
    content = content.replace("@TEMP_SUFFIX@", "_generic" if generic else "")
    target.write_text(content, encoding="utf-8")
    log.write("[installer] 已生成临时目录兼容启动脚本 %s" % target)
    return target


def _iscc_from_registry():
    """从卸载注册表项里读 Inno Setup 的安装目录（不依赖任何固定路径）。"""
    results = []
    try:
        import winreg
    except Exception:
        return results
    locations = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
    ]
    for root, sub_key in locations:
        try:
            parent = winreg.OpenKey(root, sub_key)
        except OSError:
            continue
        try:
            total = winreg.QueryInfoKey(parent)[0]
            for index in range(total):
                try:
                    with winreg.OpenKey(parent, winreg.EnumKey(parent, index)) as entry:
                        try:
                            display = str(winreg.QueryValueEx(entry, "DisplayName")[0])
                        except OSError:
                            continue
                        if "inno setup" not in display.lower():
                            continue
                        for value_name in ("InstallLocation", "DisplayIcon", "UninstallString"):
                            try:
                                raw = str(winreg.QueryValueEx(entry, value_name)[0])
                            except OSError:
                                continue
                            raw = raw.split(",")[0].strip().strip('"')
                            if not raw:
                                continue
                            path = Path(raw)
                            base = path if path.is_dir() else path.parent
                            results.append(base / "ISCC.exe")
                except OSError:
                    continue
        finally:
            try:
                parent.Close()
            except Exception:
                pass
    return results


def find_iscc(explicit=None):
    """按 --iscc / ISCC 环境变量 / PATH / 注册表 / 常见目录 顺序查找 ISCC.exe。"""
    candidates = []
    if explicit:
        candidates.append(Path(explicit).expanduser())
    env_iscc = os.environ.get("ISCC")
    if env_iscc:
        candidates.append(Path(env_iscc.strip().strip('"')).expanduser())
    located = shutil.which("ISCC") or shutil.which("iscc")
    if located:
        candidates.append(Path(located))
    candidates.extend(_iscc_from_registry())
    bases = [
        os.environ.get("ProgramFiles(x86)"),
        os.environ.get("ProgramFiles"),
    ]
    local_appdata = os.environ.get("LOCALAPPDATA")
    if local_appdata:
        bases.append(str(Path(local_appdata) / "Programs"))
    for base in bases:
        if not base:
            continue
        for folder in ("Inno Setup 7", "Inno Setup 6", "Inno Setup 5"):
            candidates.append(Path(base) / folder / "ISCC.exe")
    user_profile = os.environ.get("USERPROFILE")
    if user_profile:
        home = Path(user_profile)
        for folder in ("InnoSetup", "Inno Setup 7", "Inno Setup 6", "Inno Setup 5"):
            candidates.append(home / folder / "ISCC.exe")
        try:
            candidates.extend(sorted(home.glob("InnoSetup/*/ISCC.exe")))
        except OSError:
            pass
    seen = set()
    for candidate in candidates:
        try:
            key = str(candidate).lower()
        except Exception:
            continue
        if key in seen:
            continue
        seen.add(key)
        try:
            if candidate.is_file():
                return candidate
        except OSError:
            continue
    return None


def report(log: BuildLog, installer: bool, edition: str = EDITION_XYTD) -> int:
    generic = edition == EDITION_GENERIC
    green_dir = GENERIC_GREEN_DIR if generic else GREEN_DIR
    prefix = GENERIC_INSTALLER_PREFIX if generic else INSTALLER_PREFIX
    log.write("")
    log.write("=" * 64)
    log.write("[完成] FPCInspect %s" % VERSION)
    exe = green_dir / "FPCInspect.exe"
    if exe.is_file():
        total = sum(item.stat().st_size for item in green_dir.rglob("*") if item.is_file())
        log.write(
            "[产物] 绿色版 %s（主程序 %.2f MB，目录合计 %.1f MB）"
            % (exe, exe.stat().st_size / 1048576, total / 1048576)
        )
    else:
        log.write("[警告] 未找到绿色版主程序 %s" % exe)
    packages = []
    if INSTALLER_DIR.is_dir():
        packages = sorted(INSTALLER_DIR.glob(prefix + "*.exe"), key=lambda p: p.stat().st_mtime, reverse=True)
    for item in packages[:3]:
        log.write("[产物] 安装包 %s（%.2f MB）" % (item, item.stat().st_size / 1048576))
    if installer and generic:
        package = INSTALLER_DIR / (prefix + VERSION + ".exe")
        if not package.is_file():
            log.write("[失败] 未找到安装包 %s" % package)
            return 1
    if installer and not packages:
        log.write("[失败] 未在 %s 找到安装包" % INSTALLER_DIR)
        return 1
    log.write("[日志] %s" % LOG_FILE)
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="FPCInspect 一键构建（测试 -> 绿色版 -> 安装包）")
    parser.add_argument("--skip-tests", action="store_true", help="跳过单元测试（不建议，构建前应当测试通过）")
    parser.add_argument("--green-only", action="store_true", help="只生成绿色版，不生成安装包")
    parser.add_argument("--iscc", metavar="PATH", help="Inno Setup 编译器 ISCC.exe 路径（默认自动查找）")
    parser.add_argument("--edition", choices=(EDITION_XYTD, EDITION_GENERIC), default=EDITION_XYTD,
                        help="构建版本，默认为 xytd")
    args = parser.parse_args(argv)

    log = BuildLog(LOG_FILE)
    try:
        log.write("")
        log.write("=" * 64)
        collect_env_info(log)
        write_version_iss(log)
        if args.skip_tests:
            log.write("[test] 已按参数跳过单元测试")
        else:
            run_tests(log)
        build_green(log, args.edition)
        if args.edition == EDITION_XYTD:
            write_version_json(log)
            verify_green_bundle(GREEN_DIR, log)
        if args.green_only:
            log.write("[installer] 已按参数跳过安装包")
            return report(log, installer=False, edition=args.edition)
        iscc = find_iscc(args.iscc)
        if iscc is None:
            log.write("[installer] 未找到 Inno Setup 编译器 ISCC.exe。")
            log.write("[installer] 已尝试：--iscc 参数、环境变量 ISCC、PATH、注册表安装记录、常见安装目录。")
            log.write('[installer] 请设置环境变量 ISCC="C:\路径\ISCC.exe"，或加参数 --iscc "C:\路径\ISCC.exe"。')
            raise BuildError("缺少 Inno Setup 编译器 ISCC.exe，安装包未生成")
        log.write("[installer] 使用 %s" % iscc)
        iss_file = GENERIC_ISS_FILE if args.edition == EDITION_GENERIC else ISS_FILE
        _run([str(iscc), str(iss_file)], log)
        write_installer_launcher(log, edition=args.edition)
        return report(log, installer=True, edition=args.edition)
    except BuildError as exc:
        log.write("[失败] %s" % exc)
        log.write("[失败] 构建中止，详见 %s" % LOG_FILE)
        return 1
    finally:
        log.close()


if __name__ == "__main__":
    sys.exit(main())

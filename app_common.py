from __future__ import annotations

import json
import logging
import os
import re
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

APP_NAME = "FPCInspect"
LOG_FILENAME = "app.log"
LOG_MAX_BYTES = 1024 * 1024      # 单个日志文件 1 MB
LOG_BACKUP_COUNT = 5             # 保留 5 个历史文件（app.log.1 ~ app.log.5）

MI_EDITION_XYTD = "xytd"
MI_EDITION_GENERIC = "generic"
MI_EDITIONS = (MI_EDITION_XYTD, MI_EDITION_GENERIC)

_logger = None

INSTALL_MUTEX_NAME = "FPCInspectMutex"
INSTALL_MUTEX_NAME_GENERIC = "FPCInspectGenericMutex"
_install_mutex_handle = None  # 进程存活期间保持，退出时由系统自动释放


def install_mutex_name(edition: str = MI_EDITION_XYTD) -> str:
    return INSTALL_MUTEX_NAME_GENERIC if edition == MI_EDITION_GENERIC else INSTALL_MUTEX_NAME


def create_install_mutex(edition: str = MI_EDITION_XYTD) -> None:
    """创建命名互斥体，供 Inno Setup 的 AppMutex 检测程序是否正在运行。

    单实例保护用的是 QLocalServer（命名管道），安装程序认不出来；这里补一个
    真正的 Windows 命名互斥体。进程退出时句柄关闭、互斥体消失，安装即可继续。
    """
    global _install_mutex_handle
    try:
        import ctypes

        _install_mutex_handle = ctypes.windll.kernel32.CreateMutexW(None, False, install_mutex_name(edition))
    except Exception:
        _install_mutex_handle = None


def fpc_log_dir() -> Path:
    """日志目录：%LOCALAPPDATA%\\FPCInspect\\logs（可用环境变量 FPC_LOG_DIR 覆盖）。"""
    override = os.environ.get("FPC_LOG_DIR")
    if override:
        base = Path(override)
    else:
        local_appdata = os.environ.get("LOCALAPPDATA")
        if not local_appdata:
            local_appdata = str(Path.home() / "AppData" / "Local")
        base = Path(local_appdata) / APP_NAME / "logs"
    base.mkdir(parents=True, exist_ok=True)
    return base


def fpc_log_path() -> Path:
    """当前日志文件路径，界面可以直接显示给用户。"""
    return fpc_log_dir() / LOG_FILENAME


def _packaged_dirs():
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        yield Path(meipass)
    if getattr(sys, "frozen", False):
        yield Path(sys.executable).resolve().parent


def _edition_candidate(value, source):
    if value in MI_EDITIONS:
        return value
    logging.getLogger(APP_NAME).warning("忽略 %s 中无效的 MI 版本：%r", source, value)
    return None


def resolve_mi_edition(argv=None) -> str:
    """按命令行、环境变量和配置文件的顺序选择 MI 版本。"""
    args = list(sys.argv[1:] if argv is None else argv)
    option = "--mi-edition"
    for index, arg in enumerate(args):
        if arg == "--":
            break
        if arg == option:
            value = args[index + 1] if index + 1 < len(args) else ""
            if value.startswith("--"):
                value = ""
        elif arg.startswith(option + "="):
            value = arg.partition("=")[2]
        else:
            continue
        edition = _edition_candidate(value, option)
        if edition is not None:
            return edition

    env_value = os.environ.get("FPC_MI_EDITION")
    if env_value is not None:
        edition = _edition_candidate(env_value, "FPC_MI_EDITION")
        if edition is not None:
            return edition

    for directory in dict.fromkeys((*_packaged_dirs(), Path(__file__).resolve().parent)):
        path = directory / "mi_edition.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except FileNotFoundError:
            continue
        except (OSError, ValueError, RecursionError) as exc:
            logging.getLogger(APP_NAME).warning("无法读取 MI 版本配置 %s：%s", path, exc)
            continue
        if not isinstance(data, dict):
            logging.getLogger(APP_NAME).warning("MI 版本配置必须为 JSON 对象：%s", path)
            continue
        edition = _edition_candidate(data.get("edition"), path)
        if edition is not None:
            return edition
    return MI_EDITION_XYTD


def fpc_app_version() -> str:
    """版本号：打包后读程序目录的 version.json，源码运行读 build/version.py。"""
    candidates = [directory / "version.json" for directory in _packaged_dirs()]
    candidates.append(Path(__file__).resolve().parent / "build" / "version.py")
    for path in candidates:
        try:
            text = path.read_text(encoding="utf-8")
        except Exception:
            continue
        if path.suffix == ".json":
            pattern = r'"version"\s*:\s*"([^"]+)"'
        else:
            pattern = r'VERSION\s*=\s*["\']([^"\']+)["\']'
        match = re.search(pattern, text)
        if match:
            return match.group(1)
    return "0.0.0+unknown"


def setup_logging() -> logging.Logger:
    """初始化文件日志（UTF-8、按大小轮转）；目录不可写时降级，不影响启动。"""
    global _logger
    if _logger is not None:
        return _logger
    logger = logging.getLogger(APP_NAME)
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    if not logger.handlers:
        try:
            handler = RotatingFileHandler(
                str(fpc_log_path()),
                maxBytes=LOG_MAX_BYTES,
                backupCount=LOG_BACKUP_COUNT,
                encoding="utf-8",
            )
            handler.setFormatter(
                logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
            )
            logger.addHandler(handler)
        except Exception:
            logger.addHandler(logging.NullHandler())
    _logger = logger
    return logger


def _install_excepthook(logger: logging.Logger) -> None:
    def hook(exc_type, exc, tb):
        try:
            logger.critical("未捕获异常", exc_info=(exc_type, exc, tb))
        except Exception:
            pass
        try:
            sys.__excepthook__(exc_type, exc, tb)
        except Exception:
            pass

    sys.excepthook = hook


def _notify_startup_failure(exc: BaseException) -> None:
    """启动早期异常：先写日志，再尽量弹窗告知日志路径（无控制台时也能看到）。"""
    try:
        log_path = str(fpc_log_path())
    except Exception:
        log_path = "<日志目录不可用>"
    try:
        logger = setup_logging()
        logger.critical("启动失败：%s", exc, exc_info=(type(exc), exc, exc.__traceback__))
    except Exception:
        pass
    message = "程序启动失败：%s\n\n日志文件：%s\n\n请把该日志文件发给开发者。" % (exc, log_path)
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, message, APP_NAME, 0x10)
    except Exception:
        pass

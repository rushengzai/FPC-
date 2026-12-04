from __future__ import annotations

import errno
import json
import logging
import os
import time
import uuid
from pathlib import Path

APP_NAME = "FPCInspect"
logger = logging.getLogger(__name__)
_last_save_error: str = ""

# ---- 用户设置（可在设置页修改） ----
DEFAULT = {
    "last_root": "",
    "minutes": None,        # 默认时间范围：None = 全部
    "auto_start": False,    # 开机自启
    "notify": "balloon",    # 通知方式：balloon / dialog / off
    "seen_intro_versions": [],
}

# ---- 判定参数（集中配置） ----
BOARD_WIDTH = 250.0
BOARD_WIDTH_OPTIONS = (250.0, 260.0)
BOARD_PIN_MIN_SPAN = 225.0
BOARD_PIN_EDGE = 2.5
BOARD_PIN_EDGE_TOTAL = 2 * BOARD_PIN_EDGE
BOARD_MIN_WIDTH = 230.0
DRILL_1TO1_RANGE = (244.0, 250.0)
CONNECTOR_GAP_MIN = 0.30
CONNECTOR_GAP_MAX = 0.40
CONNECTOR_MIN_PER_UNIT = 4
MIRROR_TOL = 0.001

FILL_TYPES = {"SOLID", "TRACE", "HATCH", "MPOLYGON", "3DFACE", "WIPEOUT"}

JG_EXT = ".dxf"
GERBER_EXT = ".gbr"
DRILL_EXT = ".drl"


def config_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    path = Path(base) / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def _config_path() -> Path:
    return config_dir() / "config.json"


NOTIFY_MODES = ("balloon", "dialog", "off")


def _validated(raw: dict) -> dict:
    """逐项校验配置：类型/范围不对就用默认值，脏配置不得静默生效。"""
    data = dict(DEFAULT)
    root = raw.get("last_root")
    if isinstance(root, str):
        data["last_root"] = root
    minutes = raw.get("minutes")
    if minutes is None or (isinstance(minutes, int) and not isinstance(minutes, bool) and minutes > 0):
        data["minutes"] = minutes
    auto = raw.get("auto_start")
    if isinstance(auto, bool):
        data["auto_start"] = auto
    notify = raw.get("notify")
    if notify in NOTIFY_MODES:
        data["notify"] = notify
    seen = raw.get("seen_intro_versions")
    if isinstance(seen, list):
        data["seen_intro_versions"] = list(dict.fromkeys(
            value.strip() for value in seen
            if isinstance(value, str) and value.strip()))
    return data


def load() -> dict:
    try:
        raw = json.loads(_config_path().read_text(encoding="utf-8"))
    except Exception as exc:
        logger.warning("配置读取失败，使用默认配置：%s", exc)
        return dict(DEFAULT)
    if not isinstance(raw, dict):
        return dict(DEFAULT)
    return _validated(raw)


def _describe_save_error(exc: BaseException) -> str:
    winerror = getattr(exc, "winerror", None)
    error_number = getattr(exc, "errno", None)
    # Windows 也可能把共享冲突映射为 PermissionError，优先使用具体错误码。
    if winerror in (32, 33):
        return "配置文件正被其他程序占用"
    if error_number == errno.ENOSPC or winerror == 112:
        return "磁盘空间不足"
    if isinstance(exc, PermissionError) or winerror == 5 or error_number == errno.EACCES:
        return "无写入权限或被安全软件拦截（如火绒/360）"
    return str(exc).strip() or exc.__class__.__name__


def _is_retryable_save_error(exc: BaseException) -> bool:
    return isinstance(exc, PermissionError) or getattr(exc, "winerror", None) in (5, 32, 33)


def last_save_error(consume: bool = False) -> str:
    """读取最近一次保存失败的原因，可在读取后清除。"""
    global _last_save_error
    reason = _last_save_error
    if consume:
        _last_save_error = ""
    return reason


def save(data: dict) -> bool:
    """原子替换配置文件，并在短暂占用或拒绝访问时重试。"""
    global _last_save_error
    _last_save_error = ""
    try:
        payload = json.dumps(data, ensure_ascii=False, indent=2)
        for delay in (0.05, 0.1, None):
            tmp = None
            try:
                target = _config_path()
                tmp = target.with_name(f"{target.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
                tmp.write_text(payload, encoding="utf-8")
                os.replace(str(tmp), str(target))
            except Exception as exc:
                if tmp is not None:
                    try:
                        tmp.unlink()
                    except OSError:
                        pass
                if delay is None or not _is_retryable_save_error(exc):
                    raise
                time.sleep(delay)
            else:
                return True
    except Exception as exc:
        _last_save_error = _describe_save_error(exc)
        logger.warning("配置写入失败：%s", exc, exc_info=True)
        return False

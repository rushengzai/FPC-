from __future__ import annotations

import json
import os
from pathlib import Path

APP_NAME = "FPCInspect"

# ---- 用户设置（可在设置页修改） ----
DEFAULT = {
    "last_root": "",
    "minutes": None,        # 默认时间范围：None = 全部
    "watch_interval": 10,   # 监控间隔（秒）
    "auto_start": False,    # 开机自启
    "notify": "balloon",    # 通知方式：balloon / dialog / off
    "seen_intro_versions": [],
}

# ---- 判定参数（集中配置） ----
BOARD_WIDTH = 250.0
BOARD_MIN_WIDTH = 230.0
DRILL_1TO1_RANGE = (244.0, 250.0)
DRILL_X_FACTOR = 1.0001
DRILL_Y_FACTOR = 1.0003
DRILL_TOL = 0.03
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


_ALLOWED_INTERVALS = (5, 10, 30, 60)
_ALLOWED_NOTIFY = ("balloon", "dialog", "off")


def _validated(raw: dict) -> dict:
    """逐项校验配置：类型/范围不对就用默认值，脏配置不得静默生效。"""
    data = dict(DEFAULT)
    root = raw.get("last_root")
    if isinstance(root, str):
        data["last_root"] = root
    minutes = raw.get("minutes")
    if minutes is None or (isinstance(minutes, int) and not isinstance(minutes, bool) and minutes > 0):
        data["minutes"] = minutes
    interval = raw.get("watch_interval")
    if isinstance(interval, int) and not isinstance(interval, bool) and interval in _ALLOWED_INTERVALS:
        data["watch_interval"] = interval
    auto = raw.get("auto_start")
    if isinstance(auto, bool):
        data["auto_start"] = auto
    notify = raw.get("notify")
    if notify in _ALLOWED_NOTIFY:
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
    except Exception:
        return dict(DEFAULT)
    if not isinstance(raw, dict):
        return dict(DEFAULT)
    return _validated(raw)


def save(data: dict) -> bool:
    """写入设置；返回是否真正写盘成功（供界面显示真实结果）。"""
    try:
        _config_path().write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return True
    except Exception:
        return False

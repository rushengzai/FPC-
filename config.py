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
SHAPE_TYPES = {"LWPOLYLINE", "POLYLINE", "LINE", "CIRCLE", "ARC", "SPLINE", "ELLIPSE"}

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


def load() -> dict:
    data = dict(DEFAULT)
    try:
        data.update(json.loads(_config_path().read_text(encoding="utf-8")))
    except Exception:
        pass
    return data


def save(data: dict) -> bool:
    """写入设置；返回是否真正写盘成功（供界面显示真实结果）。"""
    try:
        _config_path().write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return True
    except Exception:
        return False

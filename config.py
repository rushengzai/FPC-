from __future__ import annotations

# ---- 判定参数（集中配置，后续可做成设置项） ----
BOARD_WIDTH = 250.0            # 公司固定板宽
BOARD_MIN_WIDTH = 230.0        # 整板判定：图形宽度 >= 此值
DRILL_1TO1_RANGE = (244.0, 250.0)   # 1:1 钻带 x 跨度合格范围
DRILL_X_FACTOR = 1.0001        # x 方向涨万分之一
DRILL_Y_FACTOR = 1.0003        # y 方向涨万分之三
DRILL_TOL = 0.03               # 比例误差容差（mm）
CONNECTOR_GAP_MIN = 0.30       # 连接位断口范围
CONNECTOR_GAP_MAX = 0.40
CONNECTOR_MIN_PER_UNIT = 4     # 每个单元最少连接位
MIRROR_TOL = 0.001

FILL_TYPES = {"SOLID", "TRACE", "HATCH", "MPOLYGON", "3DFACE", "WIPEOUT"}
SHAPE_TYPES = {"LWPOLYLINE", "POLYLINE", "LINE", "CIRCLE", "ARC", "SPLINE", "ELLIPSE"}

JG_EXT = ".dxf"
GERBER_EXT = ".gbr"
DRILL_EXT = ".drl"

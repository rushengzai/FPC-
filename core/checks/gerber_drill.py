"""Gerber 整板检查与钻孔比例检查。"""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

import config
from ..models import Issue
from .dxf_io import (
    AXIS_RATIO_RE,
    RATIO_RE,
    _as_transient,
    _ensure_readable,
    _parse_error,
    _unsupported_detail,
)

GERBER_RATIO_TOL_10K = 0.25
DRILL_RATIO_TOL_10K = 0.15


# ------------------------------------------------------------------ 4 整板（Gerber）
def _gerber_fast_bbox(g):
    """在对象本地单位下直接聚合 Gerber 包围盒，避免 gerbonara 的逐对象单位换算。

    为什么这样算：gerbonara.bounding_box(unit=MM) 会把每个对象展开成 primitive 再逐个
    换算成 MM，47 万个对象要 4.9s；本函数按对象类型用 O(1) 标量公式在 native 单位下
    求并集，最后只对 4 个标量各换算一次，12 个真实 gerber 实测与 gerbonara 完全一致。

    语义必须与 gerbonara 完全一致，否则整板宽度判定口径会变：
    - 对全部对象求并集，包含 clear 极性对象；gerbonara 的 bounding_box 本来就忽略极性，
      这里同样不区分。
    - 只有“恰好一个非 None 单位”时才走快速路径；空文件、混合单位、无单位一律返回
      None，由调用方回退原算法（现有 try/except 与错误文案保持不变）。
    - 表外组合（旋转矩形、obround、polygon、宏光圈、ExcellonTool、未知类型等）逐个
      回退 obj.bounding_box()（native 单位）参与并集；回退是内部安全网，不产生用户
      可见错误。
    - Arc 必须复现 gerbonara.graphic_primitives.Arc.bounding_box 的实际算法：两端点
      先沿半径外扩 r 得到两个端点圆，再对外扩后的端点调用 arc_bounds，最后取并集。
      直接对原始端点 arc_bounds 后四边各 ±r 会比 gerbonara 大出至多 r——弧线单独
      决定板宽时会把“单 PCS”误判成整板，所以这里照抄其外扩方式，保证 1e-6 等价。

    返回 ((xmin, ymin), (xmax, ymax))（MM），或 None 表示走原路径。
    """
    from gerbonara import graphic_primitives as gp
    from gerbonara.utils import MM, arc_bounds

    units = {obj.unit for obj in g.objects}
    if len(units) != 1:
        return None
    unit = units.pop()
    if unit is None:
        return None

    xmin = ymin = xmax = ymax = None
    for obj in g.objects:
        kind = type(obj).__name__
        aperture = getattr(obj, "aperture", None)
        ap_kind = type(aperture).__name__ if aperture is not None else ""
        box = None
        if kind == "Flash" and ap_kind == "CircleAperture":
            # 中心孔（hole_dia）只挖空内部，不影响外包围盒，忽略
            r = aperture.diameter / 2
            box = ((obj.x - r, obj.y - r), (obj.x + r, obj.y + r))
        elif kind == "Flash" and ap_kind == "RectangleAperture" and not aperture.rotation:
            w, h = aperture.w / 2, aperture.h / 2
            box = ((obj.x - w, obj.y - h), (obj.x + w, obj.y + h))
        elif kind == "Line" and ap_kind == "CircleAperture":
            r = aperture.diameter / 2
            box = ((min(obj.x1, obj.x2) - r, min(obj.y1, obj.y2) - r),
                   (max(obj.x1, obj.x2) + r, max(obj.y1, obj.y2) + r))
        elif kind == "Arc" and ap_kind == "CircleAperture":
            r = aperture.diameter / 2
            # gerbonara 的 Arc.cx/cy 是“圆心相对起点”的偏移，不是绝对圆心：
            # 半径 = 偏移模长；外扩沿“端点→绝对圆心”方向；arc_bounds 仍按相对圆心调用。
            arc_r = math.hypot(obj.cx, obj.cy)
            if arc_r <= 1e-12:
                box = obj.bounding_box()  # 退化弧：回退库自身算法
            elif math.hypot(obj.x2 - obj.x1, obj.y2 - obj.y1) <= 1e-9:
                # 起点与终点重合即整圆：G02/G03 都画完整圆环，
                # 范围 = 绝对圆心 ±（弧半径 + 光圈半径），不能按弧段端点算。
                cx_abs = obj.x1 + obj.cx
                cy_abs = obj.y1 + obj.cy
                box = ((cx_abs - arc_r - r, cy_abs - arc_r - r),
                       (cx_abs + arc_r + r, cy_abs + arc_r + r))
            else:
                ax1 = obj.x1 - obj.cx / arc_r * r
                ay1 = obj.y1 - obj.cy / arc_r * r
                dx = obj.x2 - (obj.x1 + obj.cx)
                dy = obj.y2 - (obj.y1 + obj.cy)
                ax2 = obj.x2 + dx / arc_r * r
                ay2 = obj.y2 + dy / arc_r * r
                # arc_bounds 的圆心是“相对起点”的偏移；起点已沿径向外扩 r，圆心偏移要
                # 跟着修正，否则绝对圆心会偏一个光圈半径，弧段极值点算错。
                cx_abs = obj.x1 + obj.cx
                cy_abs = obj.y1 + obj.cy
                (bx0, by0), (bx1, by1) = arc_bounds(
                    ax1, ay1, ax2, ay2, cx_abs - ax1, cy_abs - ay1, obj.clockwise)
                box = ((min(obj.x1 - r, obj.x2 - r, bx0), min(obj.y1 - r, obj.y2 - r, by0)),
                       (max(obj.x1 + r, obj.x2 + r, bx1), max(obj.y1 + r, obj.y2 + r, by1)))
        elif kind == "Region":
            box = gp.ArcPoly(obj.outline, obj.arc_centers).bounding_box()
        if box is None or box[0][0] is None:
            box = obj.bounding_box()  # 表外组合：native 单位回退
        bx0, by0 = box[0]
        bx1, by1 = box[1]
        xmin = bx0 if xmin is None else min(xmin, bx0)
        ymin = by0 if ymin is None else min(ymin, by0)
        xmax = bx1 if xmax is None else max(xmax, bx1)
        ymax = by1 if ymax is None else max(ymax, by1)

    if xmin is None:
        return None
    return ((MM.convert_from(unit, xmin), MM.convert_from(unit, ymin)),
            (MM.convert_from(unit, xmax), MM.convert_from(unit, ymax)))


def _mm(value, unit=None):
    try:
        from gerbonara.utils import MM
        return float(MM.convert_from(unit, value))
    except Exception:
        return float(value)


def _gerber_point(obj, x, y):
    return _mm(x, getattr(obj, "unit", None)), _mm(y, getattr(obj, "unit", None))


def _gerber_object_box(obj):
    try:
        box = obj.bounding_box(unit=__import__("gerbonara.utils", fromlist=["MM"]).MM)
        if box is not None and box[0][0] is not None:
            return tuple(tuple(float(v) for v in p) for p in box)
    except Exception:
        pass
    kind = type(obj).__name__
    if kind == "Line" and hasattr(obj, "x1"):
        x1, y1 = _gerber_point(obj, obj.x1, obj.y1)
        x2, y2 = _gerber_point(obj, obj.x2, obj.y2)
        r = _mm(getattr(getattr(obj, "aperture", None), "diameter", 0.0), getattr(obj, "unit", None)) / 2.0
        return ((min(x1, x2) - r, min(y1, y2) - r), (max(x1, x2) + r, max(y1, y2) + r))
    if kind == "Flash" and hasattr(obj, "x"):
        x, y = _gerber_point(obj, obj.x, obj.y)
        ap = getattr(obj, "aperture", None)
        if ap is not None and hasattr(ap, "diameter"):
            r = _mm(ap.diameter, getattr(obj, "unit", None)) / 2.0
            return ((x - r, y - r), (x + r, y + r))
    return None


def _gerber_full_box(g):
    box = _gerber_fast_bbox(g)
    if box is not None:
        return box
    from gerbonara.utils import MM
    return g.bounding_box(unit=MM)


def _analyze_gerber_corner_marks(g, full_box):
    """识别四角各一水平、一垂直短臂，并返回剥离角标后的板框。"""
    if not full_box:
        return {"body_box": full_box, "has_marks": False, "arm_x": 0.0,
                "arm_y": 0.0, "mark_w": 0.0, "mark_h": 0.0}
    (xmin, ymin), (xmax, ymax) = full_box
    corners = ((xmin, ymin), (xmax, ymin), (xmax, ymax), (xmin, ymax))
    found = {i: {"h": [], "v": []} for i in range(4)}
    mark_ids = set()
    for idx, obj in enumerate(getattr(g, "objects", ())):
        if type(obj).__name__ != "Line" or not hasattr(obj, "x1"):
            continue
        x1, y1 = _gerber_point(obj, obj.x1, obj.y1)
        x2, y2 = _gerber_point(obj, obj.x2, obj.y2)
        dx, dy = abs(x2 - x1), abs(y2 - y1)
        length = math.hypot(dx, dy)
        if not (2.0 <= length <= 20.0):
            continue
        orient = "h" if dy <= 0.1 else "v" if dx <= 0.1 else None
        if orient is None:
            continue
        for ci, (cx, cy) in enumerate(corners):
            d = min(math.hypot(x1 - cx, y1 - cy), math.hypot(x2 - cx, y2 - cy))
            if d <= 0.25:
                found[ci][orient].append(length)
                mark_ids.add(idx)
                break
    if not all(found[i]["h"] and found[i]["v"] for i in range(4)):
        return {"body_box": full_box, "has_marks": False, "arm_x": 0.0,
                "arm_y": 0.0, "mark_w": xmax - xmin, "mark_h": ymax - ymin}
    rest = []
    for idx, obj in enumerate(getattr(g, "objects", ())):
        if idx in mark_ids:
            continue
        box = _gerber_object_box(obj)
        if box:
            rest.append(box)
    if not rest:
        return {"body_box": full_box, "has_marks": False, "arm_x": 0.0,
                "arm_y": 0.0, "mark_w": xmax - xmin, "mark_h": ymax - ymin}
    bx0 = min(b[0][0] for b in rest)
    by0 = min(b[0][1] for b in rest)
    bx1 = max(b[1][0] for b in rest)
    by1 = max(b[1][1] for b in rest)
    if xmax - xmin - (bx1 - bx0) < 6.0 or ymax - ymin - (by1 - by0) < 6.0:
        return {"body_box": full_box, "has_marks": False, "arm_x": 0.0,
                "arm_y": 0.0, "mark_w": xmax - xmin, "mark_h": ymax - ymin}
    arm_x = sum(v for i in range(4) for v in found[i]["h"]) / sum(len(found[i]["h"]) for i in range(4))
    arm_y = sum(v for i in range(4) for v in found[i]["v"]) / sum(len(found[i]["v"]) for i in range(4))
    return {"body_box": ((bx0, by0), (bx1, by1)), "has_marks": True,
            "arm_x": arm_x, "arm_y": arm_y, "mark_w": xmax - xmin,
            "mark_h": ymax - ymin}


def parse_drill_ratio(name: str):
    """解析钻带文件名中的 X/Y 万分比声明。"""
    hits = list(AXIS_RATIO_RE.finditer(Path(name).stem))
    if not hits:
        return None
    dx = dy = 0.0
    seen = set()
    for hit in hits:
        axis = hit.group(1).lower()
        if axis in seen:
            continue
        seen.add(axis)
        if axis == "x":
            dx = float(hit.group(2))
        else:
            dy = float(hit.group(2))
    if not seen:
        return None
    first, last = hits[0].start(), hits[-1].end()
    return dx, dy, Path(name).stem[first:last]


def parse_gerber_ratio(name: str):
    stem = Path(name).stem
    marker = re.search(r"(?:gto|gbo)", stem, re.IGNORECASE)
    if marker:
        tail = stem[marker.end():]
        explicit_hits = list(re.finditer(r"(?<![a-z])([xy])([+-]\d+(?:\.\d+)?)", tail, re.IGNORECASE))
        if not explicit_hits:
            explicit_hits = list(re.finditer(r"(?<![a-z0-9])([xy])([+-]\d+(?:\.\d+)?)", tail, re.IGNORECASE))
        if explicit_hits:
            dx = dy = 0.0
            for hit in explicit_hits:
                if hit.group(1).lower() == "x":
                    dx = float(hit.group(2))
                else:
                    dy = float(hit.group(2))
            return dx, dy, tail[explicit_hits[0].start():explicit_hits[-1].end()]
    explicit = parse_drill_ratio(stem)
    if explicit is not None:
        return explicit
    compact = re.search(r"(?:gto|gbo)\s*([+-]\d+(?:\.\d+)?)\s*([+-]\d+(?:\.\d+)?)(?!\d)", stem, re.IGNORECASE)
    if compact is None:
        return None
    return float(compact.group(1)), float(compact.group(2)), compact.group(1) + compact.group(2)


def _gerber_array_gap(g, body_box):
    """将 Gerber 几何投影成 board_array 兼容的重复特征组。"""
    from . import board_array
    groups = defaultdict(list)
    if not body_box:
        return None, 0
    (bx0, by0), (bx1, by1) = body_box
    bw, bh = bx1 - bx0, by1 - by0
    for obj in getattr(g, "objects", ()):
        if not getattr(obj, "polarity_dark", True):
            continue
        box = _gerber_object_box(obj)
        if not box:
            continue
        cx = (box[0][0] + box[1][0]) / 2.0
        cy = (box[0][1] + box[1][1]) / 2.0
        if min(cx - bx0, bx1 - cx, cy - by0, by1 - cy) <= 5.5:
            continue
        kind = type(obj).__name__
        ap = getattr(obj, "aperture", None)
        if kind == "Flash" and ap is not None:
            ak = type(ap).__name__
            if ak == "CircleAperture":
                d = _mm(getattr(ap, "diameter", 0.0), getattr(obj, "unit", None))
                if 0.1 <= d < 50.0:
                    groups[("FLASH", round(d, 1))].append((cx, cy, d, d))
            elif ak in ("RectangleAperture", "ObroundAperture"):
                w = _mm(getattr(ap, "w", getattr(ap, "width", 0.0)), getattr(obj, "unit", None))
                h = _mm(getattr(ap, "h", getattr(ap, "height", 0.0)), getattr(obj, "unit", None))
                if 0.1 <= max(w, h) < 50.0:
                    groups[("FLASH", round(w, 1), round(h, 1))].append((cx, cy, w, h))
        elif kind == "Region":
            w, h = box[1][0] - box[0][0], box[1][1] - box[0][1]
            if 0.4 <= max(w, h) < 180.0 and w < bw * 0.85 and h < bh * 0.85:
                groups[("REG", round(w, 1), round(h, 1))].append((cx, cy, w, h))
        elif kind == "Line":
            x1, y1 = _gerber_point(obj, obj.x1, obj.y1)
            x2, y2 = _gerber_point(obj, obj.x2, obj.y2)
            dx, dy = abs(x2 - x1), abs(y2 - y1)
            length = math.hypot(dx, dy)
            if 0.5 <= length < 180.0 and dx < bw * 0.85 and dy < bh * 0.85:
                groups[("LINE", round(dx, 1), round(dy, 1))].append((cx, cy, dx, dy))
        elif kind == "Arc":
            radius = _mm(math.hypot(getattr(obj, "cx", 0.0), getattr(obj, "cy", 0.0)), getattr(obj, "unit", None))
            if 0.3 <= radius < 80.0:
                groups[("ARC", round(radius, 2))].append((cx, cy, 2 * radius, 2 * radius))
    groups = {key: items for key, items in groups.items() if 4 <= len(items) <= 2000}
    if not groups:
        return None, 0
    return board_array._select_primary_gap_issue(board_array._detect_array_candidates(groups)), len(groups)


def _gerber_pin_width_axis(g, body_box):
    """从四个约 2mm 去铜定位孔的边距差异判断板宽轴。"""
    if not body_box:
        return None
    points = []
    for obj in getattr(g, "objects", ()):
        if type(obj).__name__ != "Flash" or not hasattr(obj, "x"):
            continue
        ap = getattr(obj, "aperture", None)
        if ap is None or not hasattr(ap, "diameter"):
            continue
        d = _mm(ap.diameter, getattr(obj, "unit", None))
        if not (1.9 <= d <= 2.1):
            continue
        points.append(_gerber_point(obj, obj.x, obj.y))
    if len(points) != 4:
        return None
    xs = sorted({round(p[0], 4) for p in points})
    ys = sorted({round(p[1], 4) for p in points})
    if len(xs) != 2 or len(ys) != 2:
        return None
    corners = {(x, y) for x in xs for y in ys}
    if {(round(x, 4), round(y, 4)) for x, y in points} != corners:
        return None
    x0, x1 = xs[0], xs[-1]
    y0, y1 = ys[0], ys[-1]
    bx0, by0 = body_box[0]
    bx1, by1 = body_box[1]
    margin_x = ((x0 - bx0) + (bx1 - x1)) / 2.0
    margin_y = ((y0 - by0) + (by1 - y1)) / 2.0
    if abs(margin_x - margin_y) < 2.0:
        return None
    return "X" if margin_x > margin_y else "Y"


def check_board_gerber(path: Path, board_width: float | None = None,
                       ref_board_size: tuple[float, float] | None = None) -> tuple[list[Issue], str]:
    try:
        _ensure_readable(path)
    except OSError as exc:
        # 打开阶段的失败：临时 I/O，结果不写缓存，下一轮重试
        return [Issue("error", f"无法解析 Gerber：{exc}", error_kind="transient_io")], ""
    try:
        import gerbonara
        from gerbonara.utils import MM
        g = gerbonara.GerberFile.open(str(path))
        box = _gerber_fast_bbox(g)
        if box is None:
            box = g.bounding_box(unit=MM)
        (xmin, _ymin), (xmax, _ymax) = box
    except Exception as exc:
        return _parse_error(_as_transient(exc), "无法解析 Gerber"), ""
    full_box = ((xmin, _ymin), (xmax, _ymax))
    marks = _analyze_gerber_corner_marks(g, full_box)
    body_box = marks["body_box"]
    bw = body_box[1][0] - body_box[0][0]
    bh = body_box[1][1] - body_box[0][1]
    ratio_ev = ""
    ratio = parse_gerber_ratio(path.name)
    if ("gto" in path.stem.lower() or "gbo" in path.stem.lower()) and (board_width is not None or ratio is not None):
        exp_dx, exp_dy, label = ratio or (0.0, 0.0, "1:1")
        if not marks["has_marks"]:
            if ratio is not None:
                return [Issue("error", f"无法判定：字符菲林声明涨缩（{label}），但未识别到四角 L 形角标，需人工确认")], ""
        else:
            fx = marks["arm_x"] / 10.0
            fy = marks["arm_y"] / 10.0
            if ref_board_size:
                candidates = [(ref_board_size[0] + 10.0, ref_board_size[1] + 10.0),
                              (ref_board_size[1] + 10.0, ref_board_size[0] + 10.0)]
                measured = (marks["mark_w"] / max(fx, 1e-9), marks["mark_h"] / max(fy, 1e-9))
                base_mark = min(candidates, key=lambda p: abs(p[0] - measured[0]) + abs(p[1] - measured[1]))
            else:
                base_mark = (round(marks["mark_w"] / max(fx, 1e-9)), round(marks["mark_h"] / max(fy, 1e-9)))
            actual_dx = (marks["mark_w"] / base_mark[0] - 1.0) * 10000.0
            actual_dy = (marks["mark_h"] / base_mark[1] - 1.0) * 10000.0
            if abs(actual_dx - exp_dx) > GERBER_RATIO_TOL_10K or abs(actual_dy - exp_dy) > GERBER_RATIO_TOL_10K:
                return [Issue("ratio", f"字符菲林涨缩不符：声明 {label}（要求 X{exp_dx:+.1f}/Y{exp_dy:+.1f} 万分比），实测 X{actual_dx:+.2f}/Y{actual_dy:+.2f}（角标臂长 {marks['arm_x']:.3f}×{marks['arm_y']:.3f}mm，外框 {marks['mark_w']:.3f}×{marks['mark_h']:.3f}mm）")], ""
            ratio_ev = f"涨缩核验一致（声明 {label}，实测 X{actual_dx:+.2f}/Y{actual_dy:+.2f} 万分比）"
            bw, bh = base_mark[0] - 10.0, base_mark[1] - 10.0
    if board_width is None:
        if max(bw, bh) < config.BOARD_MIN_WIDTH:
            return [Issue("board", f"只导出了单个 PCS（宽度 {bw:.1f}mm）")], ""
        gap_issue, group_count = _gerber_array_gap(g, body_box)
        if gap_issue is not None:
            return [gap_issue], ""
        return [], f"宽度 {bw:.1f}mm，满足整板 {config.BOARD_MIN_WIDTH:.0f}mm 要求"
    target = float(board_width)
    pin_axis = _gerber_pin_width_axis(g, body_box)
    axis = (bw, "X") if pin_axis == "X" else (bh, "Y") if pin_axis == "Y" else max((bw, "X"), (bh, "Y"), key=lambda item: item[0])
    valid = ((target - 8.0 <= axis[0] <= target + 1.0) if pin_axis else
             (target - 8.0 <= bw <= target + 1.0) or
             (target - 8.0 <= bh <= target + 1.0))
    if not valid:
        return [Issue("board", f"板宽不符：要求 {target:.1f}mm，实测 {bw:.1f}×{bh:.1f}mm")], ""
    if pin_axis is None:
        axis = (bw, "X") if target - 8.0 <= bw <= target + 1.0 else (bh, "Y")
    gap_issue, group_count = _gerber_array_gap(g, body_box)
    if gap_issue is not None:
        gap_issue.message += (f"；板宽要求 {target:.1f}mm，实测 {axis[0]:.1f}mm" +
                              (f"；{ratio_ev}" if ratio_ev else ""))
        return [gap_issue], ""
    summary = f"板宽 {axis[0]:.1f}mm，满足 {target:.1f}mm 要求"
    if ratio_ev:
        summary = ratio_ev + "；" + summary
    if group_count:
        summary += "；阵列完整无缺图"
    return [], summary


# ------------------------------------------------------------------ 5 钻带比例
DRILL_HOLE_TOL = 0.005      # 逐孔比对：单孔允许偏差（mm）
DRILL_MATCH_RADIUS = 0.20   # 逐孔配对搜索半径（mm），超出即视为无法配对


@lru_cache(maxsize=64)
def _drill_scan_cached(path_str: str, _mtime_ns: int, _size: int):
    """读取一次钻孔文件，返回 (孔位, 包围盒, 无法提取坐标的对象统计)。

    孔位按 gerbonara 对象顺序返回，单位统一为 mm；包围盒仍由 gerbonara 按全部
    对象计算，保留 1:1 文件原有的 x 跨度判定口径。缓存键为路径 + mtime + size，
    比例文件或其 1:1 基准被修改后会自动失效。
    """
    import gerbonara
    from gerbonara.utils import MM
    g = gerbonara.ExcellonFile.open(path_str)
    holes = []
    unsupported = Counter()
    for obj in g.objects:
        cls = type(obj).__name__
        if cls == "Flash" and hasattr(obj, "x") and hasattr(obj, "y"):
            try:
                unit = getattr(obj, "unit", None)
                holes.append((float(MM.convert_from(unit, obj.x)),
                              float(MM.convert_from(unit, obj.y))))
            except Exception:
                unsupported[f"{cls}(坐标读取失败)"] += 1
            continue
        # 槽孔等非 Flash 对象无法作为圆孔参与逐孔比对，明确记账而不是静默跳过
        unsupported[cls] += 1
    bbox = g.bounding_box(unit=MM)
    if bbox is not None:
        (xmin, ymin), (xmax, ymax) = bbox
        bbox = (float(xmin), float(ymin), float(xmax), float(ymax))
    return tuple(holes), bbox, tuple(sorted(unsupported.items()))


def _drill_scan(path: Path):
    st = path.stat()
    return _drill_scan_cached(str(path), st.st_mtime_ns, st.st_size)


def _is_ratio_file(name: str) -> bool:
    return parse_drill_ratio(name) is not None


def _drill_lot(name: str) -> str:
    """取料号：去掉比例标记后、第一个空格前的部分（大小写不敏感）。"""
    stem = re.sub(r"(?:(?<![a-z])|(?<=\d))[xy][+-]\d+(?:\.\d+)?", "", Path(name).stem, flags=re.IGNORECASE).strip()
    m = re.match(r"(\S+)", stem)
    return (m.group(1) if m else stem).upper()


def _drill_base_stem(name: str) -> str:
    """去掉比例标记后的文件名主干，用于优先选择同名 1:1 文件。"""
    return re.sub(r"(?:(?<![a-z])|(?<=\d))[xy][+-]\d+(?:\.\d+)?", "", Path(name).stem, flags=re.IGNORECASE).strip().lower()


def _drl_root(path: Path) -> Path:
    """返回文件所属的 DRL 目录树根；文件名里没有 DRL 目录时退回所在目录。"""
    for parent in path.parents:
        if parent.name.lower() == "drl":
            return parent
    return path.parent


def _same_path(a: Path, b: Path) -> bool:
    try:
        return a.resolve() == b.resolve()
    except OSError:
        return a == b


def _find_drill_base(path: Path, all_drill: list[Path]) -> Path | None:
    """在同一个 DRL 目录树里找同料号、非比例、非 FR4 的 1:1 钻带。"""
    lot = _drill_lot(path.name)
    stem = _drill_base_stem(path.name)
    root = _drl_root(path)
    candidates = []
    for other in all_drill or []:
        if _same_path(other, path):
            continue
        if _is_ratio_file(other.name) or "FR4" in other.name.upper():
            continue
        if _drill_lot(other.name) != lot:
            continue
        if _drl_root(other) != root:
            continue
        candidates.append(other)
    if not candidates:
        return None
    # 优先同目录、同名主干；再按路径排序，保证同一批文件里结果稳定
    candidates.sort(key=lambda p: (p.parent != path.parent,
                                   _drill_base_stem(p.name) != stem,
                                   str(p).lower()))
    return candidates[0]


def is_ratio_drill(name: str) -> bool:
    """文件名是否为涨缩比例钻带（X+2.0Y+5.0 形式）。"""
    return _is_ratio_file(name)


def drill_base_for(path: Path, all_drill) -> Path | None:
    """监控依赖用：比例钻带返回实际选中的 1:1 基准；非比例文件返回 None。"""
    if not _is_ratio_file(path.name):
        return None
    return _find_drill_base(path, list(all_drill))


def _unsupported_message(label: str, unsupported) -> str:
    total = sum(count for _kind, count in unsupported)
    return (f"无法判定：{label}含 {total} 个无法提取孔位坐标的对象"
            f"（{_unsupported_detail(unsupported)}），逐孔比对无法覆盖，需人工确认")


def _match_drill_holes(base_holes, ratio_holes, fx: float, fy: float):
    """把比例文件孔位与“1:1 孔位 × 涨缩系数”的期望坐标做一对一配对。

    匹配策略（方案 A）：
    1. 期望坐标以原点为基准：expected = (base_x * fx, base_y * fy)，不做平移/旋转；
       这与文件名 X+1.0Y+3.0（万分之一涨缩）的定义一致。
    2. 同序快速路径：两文件孔数相同且逐孔同序偏差都 ≤ DRILL_HOLE_TOL 时直接通过；
       真实 CAM 输出通常保持孔序，可避免不必要的匹配开销。
    3. 否则用 DRILL_MATCH_RADIUS 网格索引比例文件孔位，对每个期望点只取附近
       3×3 网格的候选，所有候选边按距离升序做全局贪心，一孔只配一次；这样
       孔序变化或局部重排也能正确配对。
    4. 配对半径内找不到的孔返回为“无法配对”，绝不静默丢弃。

    返回 (配对列表[(base_idx, ratio_idx, 偏差)], 无法配对的期望点列表,
          未使用的比例孔索引)。
    """
    expected = [(x * fx, y * fy) for x, y in base_holes]
    pairs = []
    if len(expected) == len(ratio_holes):
        same_order = [(i, i, math.hypot(ratio_holes[i][0] - expected[i][0],
                                        ratio_holes[i][1] - expected[i][1]))
                      for i in range(len(expected))]
        if all(d <= DRILL_HOLE_TOL for _bi, _ri, d in same_order):
            return same_order, [], []

    cell = DRILL_MATCH_RADIUS
    grid = defaultdict(list)
    for ri, (rx, ry) in enumerate(ratio_holes):
        grid[(int(math.floor(rx / cell)), int(math.floor(ry / cell)))].append(ri)

    edges = []
    for bi, (ex, ey) in enumerate(expected):
        gx = int(math.floor(ex / cell))
        gy = int(math.floor(ey / cell))
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for ri in grid.get((gx + dx, gy + dy), ()):
                    rx, ry = ratio_holes[ri]
                    d = math.hypot(rx - ex, ry - ey)
                    if d <= DRILL_MATCH_RADIUS:
                        edges.append((d, bi, ri))
    edges.sort()
    used_base = set()
    used_ratio = set()
    for d, bi, ri in edges:
        if bi in used_base or ri in used_ratio:
            continue
        used_base.add(bi)
        used_ratio.add(ri)
        pairs.append((bi, ri, d))
    unpaired = [expected[i] for i in range(len(expected)) if i not in used_base]
    leftover = [i for i in range(len(ratio_holes)) if i not in used_ratio]
    return pairs, unpaired, leftover


def drill_ratio_factors(name: str) -> tuple[float, float] | None:
    """文件名里的涨缩比例：X+2.0Y+5.0 表示万分比 2.0 / 5.0，即 ×1.0002 / ×1.0005。"""
    parsed = parse_drill_ratio(name)
    if parsed is None:
        return None
    return 1.0 + parsed[0] / 10000.0, 1.0 + parsed[1] / 10000.0


def _drill_pin_holes(path: Path):
    """读取直径约 2.01mm 的定位孔，返回孔心坐标。"""
    try:
        import gerbonara
        from gerbonara.utils import MM
        g = gerbonara.ExcellonFile.open(str(path))
    except Exception:
        return []
    groups = defaultdict(list)
    for obj in getattr(g, "objects", ()):
        if type(obj).__name__ != "Flash" or not hasattr(obj, "x"):
            continue
        ap = getattr(obj, "aperture", None)
        diameter = getattr(ap, "diameter", None)
        if diameter is None:
            continue
        d = float(MM.convert_from(getattr(obj, "unit", None), diameter))
        if 1.95 <= d <= 2.10:
            x = float(MM.convert_from(getattr(obj, "unit", None), obj.x))
            y = float(MM.convert_from(getattr(obj, "unit", None), obj.y))
            groups[round(d, 2)].append((x, y))
    choices = [(d, items) for d, items in groups.items() if len(items) >= 4]
    if not choices:
        return []
    _diameter, selected = min(choices, key=lambda item: (abs(item[0] - 2.01), -len(item[1])))
    return selected


def _pin_spans(pins):
    """返回四角定位孔矩形的宽边、高边及兼容的宽边字段。"""
    from . import board_array

    rects = board_array._find_pin_rectangles(pins)
    if not rects:
        return None

    all_spans = {span for span, _ in rects}
    guided = {span for span, guides in rects if guides >= 1}
    candidates = guided or all_spans
    standard_spans = [span for span in candidates if 225.0 <= span <= 280.0]
    select_width = max if guided else min
    width_span = select_width(standard_spans or candidates)
    other_spans = [span for span in all_spans if abs(span - width_span) > 0.05]
    height_span = max(other_spans, default=width_span)
    return width_span, height_span, width_span


def _linear_factor(base, actual, axis):
    if len(base) < 2:
        return 1.0
    mean_b = sum(base) / len(base)
    mean_a = sum(actual) / len(actual)
    denom = sum((v - mean_b) ** 2 for v in base)
    if denom <= 1e-12:
        return 1.0
    return sum((b - mean_b) * (a - mean_a) for b, a in zip(base, actual)) / denom


def check_drill(path: Path, all_drill: list[Path], board_width: float | None = None,
                ref_board_size: tuple[float, float] | None = None) -> tuple[list[Issue], str]:
    name = path.name
    if "FR4" in name.upper():
        return [], ""  # 局部补强钻带不查比例（明细里标记为不适用）
    try:
        holes, bbox, unsupported = _drill_scan(path)
    except Exception as exc:
        return _parse_error(exc, "无法解析钻孔文件"), ""

    parsed = parse_drill_ratio(name)
    factors = drill_ratio_factors(name)
    if parsed is None:
        # 1:1 文件保留原规则：x 跨度必须在 244~250mm
        if bbox is None:
            return [Issue("error", "无法判定：钻孔文件里没有可识别的图形")], ""
        pins = _drill_pin_holes(path) if board_width is not None else []
        spans = _pin_spans(pins)
        if board_width is not None and spans:
            expected = float(board_width) - 5.0
            actual, other, _ = spans
            if abs(actual - expected) > 0.008:
                return [Issue("ratio", f"1:1 钻带板宽或比例异常：定位孔宽边跨度实测 {actual:.3f}mm，1:1 要求 {expected:.3f}mm（疑似误加涨缩或板宽不符）")], ""
            if ref_board_size:
                expected_h = float(ref_board_size[1]) - 5.0
                if abs(other - expected_h) > 0.008 and abs(other - (float(ref_board_size[0]) - 5.0)) > 0.008:
                    return [Issue("ratio", f"1:1 钻带高边定位孔跨度异常：实测 {other:.3f}mm，参考要求 {expected_h:.3f}mm")], ""
            return [], f"1:1 定位孔宽边跨度 {actual:.3f}mm，满足 {expected:.3f}mm 要求"
        xmin, _ymin, xmax, _ymax = bbox
        w = xmax - xmin
        if board_width is None:
            lo, hi = config.DRILL_1TO1_RANGE
        else:
            lo, hi = float(board_width) - 6.0, float(board_width)
        if lo <= w <= hi or (bbox[3] - bbox[1] >= lo and bbox[3] - bbox[1] <= hi):
            return [], f"钻带跨度 {max(w, bbox[3] - bbox[1]):.1f}mm，在 {lo:.0f}~{hi:.0f}mm 范围内"
        return [Issue("ratio", f"1:1 钻带比例不对（跨度 {max(w, bbox[3] - bbox[1]):.1f}mm，应在 {lo:.0f}~{hi:.0f}mm）")], ""

    # 比例文件：逐孔比对，任何不能完成比对的情况都必须明确报“无法判定”
    if unsupported:
        return [Issue("error", _unsupported_message("比例文件", unsupported))], ""
    if not holes:
        return [Issue("error", "无法判定：比例文件里没有可提取的孔位，需人工确认")], ""
    base = _find_drill_base(path, all_drill)
    if base is None:
        pins = _drill_pin_holes(path)
        spans = _pin_spans(pins)
        if not spans:
            return [Issue("error", f"无法判定：找不到同料号（{_drill_lot(name)}）的 1:1 钻带作基准，需人工确认")], ""
        width_span, height_span, _ = spans
        exp_dx, exp_dy, label = parsed
        fx, fy = factors
        if ref_board_size:
            base_w, base_h = ref_board_size[0] - 5.0, ref_board_size[1] - 5.0
        elif board_width is not None:
            base_w = float(board_width) - 5.0
            estimate = height_span / max(fy, 1e-9)
            base_h = round(estimate) if abs(estimate - round(estimate)) <= 0.05 else estimate
        else:
            return [Issue("error", f"无法判定：找不到同料号（{_drill_lot(name)}）的 1:1 钻带作基准，需人工确认")], ""
        actual_dx = (width_span / base_w - 1.0) * 10000.0
        actual_dy = (height_span / base_h - 1.0) * 10000.0
        if abs(actual_dx - exp_dx) > DRILL_RATIO_TOL_10K or abs(actual_dy - exp_dy) > DRILL_RATIO_TOL_10K:
            return [Issue("ratio", f"钻带涨缩不符：声明 {label}，实测 X{actual_dx:+.2f}/Y{actual_dy:+.2f} 万分比")], ""
        return [], f"符合 {label} 比例（无 1:1 钻带，按四角定位孔核验：实测 X{actual_dx:+.2f}/Y{actual_dy:+.2f} 万分比）"
    try:
        base_holes, _base_bbox, base_unsupported = _drill_scan(base)
    except Exception as exc:
        return [Issue("error", f"无法判定：1:1 基准文件无法解析（{base.name}）：{exc}")], ""
    if base_unsupported:
        return [Issue("error", _unsupported_message(f"1:1 基准文件（{base.name}）", base_unsupported))], ""
    if not base_holes:
        return [Issue("error", f"无法判定：1:1 基准文件（{base.name}）里没有可提取的孔位")], ""
    if len(holes) != len(base_holes):
        return [Issue("error",
                      f"无法判定：孔数不一致（比例文件 {len(holes)}，1:1 基准 {len(base_holes)}），"
                      f"不能逐孔比对，需人工确认")], ""

    fx, fy = factors
    pairs, unpaired, leftover = _match_drill_holes(base_holes, holes, fx, fy)
    if unpaired or leftover:
        point = unpaired[0] if unpaired else holes[leftover[0]]
        return [Issue("error",
                      f"无法判定：有 {len(unpaired)} 个孔无法与 1:1 基准配对"
                      f"（比例文件多余 {len(leftover)} 个；配对半径 {DRILL_MATCH_RADIUS:.2f}mm），"
                      f"需人工确认（示例坐标 {point[0]:.3f},{point[1]:.3f}）",
                      [point])], ""

    exp_dx, exp_dy, label = parsed
    ratio_text = f"符合 {label} 比例（要求 X{exp_dx:+.1f}/Y{exp_dy:+.1f}）"
    bad = [(bi, ri, d) for bi, ri, d in pairs if d > DRILL_HOLE_TOL]
    base_x = [base_holes[bi][0] for bi, _ri, _d in pairs]
    base_y = [base_holes[bi][1] for bi, _ri, _d in pairs]
    actual_x = [holes[ri][0] for _bi, ri, _d in pairs]
    actual_y = [holes[ri][1] for _bi, ri, _d in pairs]
    actual_dx = (_linear_factor(base_x, actual_x, "x") - 1.0) * 10000.0
    actual_dy = (_linear_factor(base_y, actual_y, "y") - 1.0) * 10000.0
    x_span = max(base_x) - min(base_x) if base_x else 0.0
    y_span = max(base_y) - min(base_y) if base_y else 0.0
    coeff_bad = ((x_span >= 100.0 and abs(actual_dx - exp_dx) > DRILL_RATIO_TOL_10K) or
                 (y_span >= 100.0 and abs(actual_dy - exp_dy) > DRILL_RATIO_TOL_10K))
    max_d = max((d for _bi, _ri, d in pairs), default=0.0)
    if not bad and not coeff_bad:
        return [], f"{ratio_text}，实测 X{actual_dx:+.2f}/Y{actual_dy:+.2f} 万分比，最大单孔偏差 {max_d:.3f}mm，{len(pairs)} 孔逐孔比对一致"
    if bad:
        bi, ri, d = max(bad, key=lambda t: t[2])
    else:
        bi, ri, d = 0, 0, max_d
    bx, by = base_holes[bi]
    ex, ey = bx * fx, by * fy
    rx, ry = holes[ri]
    return [Issue(
        "ratio",
        f"比例错误：逐孔比对 {len(bad)} 个孔偏差超过 {DRILL_HOLE_TOL:.3f}mm"
        f"（最大 {max_d:.3f}mm）；实测 X{actual_dx:+.2f}/Y{actual_dy:+.2f}，要求 X{exp_dx:+.1f}/Y{exp_dy:+.1f}；首个超差孔 基准({bx:.3f},{by:.3f}) "
        f"期望({ex:.3f},{ey:.3f}) 实际({rx:.3f},{ry:.3f})",
        [(rx, ry)])], ""

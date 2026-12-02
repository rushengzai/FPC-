"""DXF 整板、定位孔还原板宽与阵列内部缺图检查。"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from pathlib import Path

import config
from ..models import Issue
from .dxf_io import (
    _bbox,
    _iter_all_entities,
    _iter_entities,
    _parse_error,
    _unsupported_detail,
    _visible_points,
    load_dxf,
)


# ------------------------------------------------------------------ 3 整板（DXF）
ARRAY_MIN_POINTS = 9
BOARD_PIN_RADIUS_MIN = 0.95
BOARD_PIN_RADIUS_MAX = 1.05
BOARD_PIN_EDGE = 2.5
BOARD_WIDTH_SUSPECT = 300.0
ARRAY_MATCH_TOL = 0.15
POLYLINE_ARRAY_MIN = 12
POLYLINE_ARRAY_TOL = 0.25


def _grid_axis(values, tol=ARRAY_MATCH_TOL):
    """合并近似相同的坐标值，返回 (唯一坐标列表, 中位间距)。

    只保留至少两个点支持的坐标，过滤板外样板或零星图形造成的离群行/列。
    """
    merged = []
    for v in sorted(values):
        if merged and v - merged[-1] <= tol:
            continue
        merged.append(v)
    counts = [sum(1 for v in values if abs(v - m) <= tol) for m in merged]
    merged = [m for m, c in zip(merged, counts) if c >= 2]
    diffs = sorted(b - a for a, b in zip(merged, merged[1:]) if b - a > tol)
    gap = diffs[len(diffs) // 2] if diffs else 0.0
    return merged, gap


def _largest_cluster(values, gap):
    """按间距把坐标值聚成连续簇，返回最大簇的 (起, 止)。"""
    if not values:
        return None
    runs = []
    start = prev = values[0]
    count = 1
    for v in values[1:]:
        if gap > 0 and v - prev <= gap * 1.5:
            count += 1
        else:
            runs.append((count, start, prev))
            start = v
            count = 1
        prev = v
    runs.append((count, start, prev))
    best = max(runs, key=lambda r: r[0])
    return best[1], best[2]


def _polyline_array_gap_from_groups(groups):
    """检测重复闭合轮廓阵列中的缺失单元。"""
    for _shape, points in groups.items():
        if len(points) < POLYLINE_ARRAY_MIN:
            continue
        columns, _gap_x = _grid_axis([point[0] for point in points], POLYLINE_ARRAY_TOL)
        rows, _gap_y = _grid_axis([point[1] for point in points], POLYLINE_ARRAY_TOL)
        if len(columns) < 3 or len(rows) < 3:
            continue
        expected = len(columns) * len(rows)
        if len(points) / expected < 0.90:
            continue

        present = set()
        for x, y in points:
            column = min(range(len(columns)), key=lambda index: abs(columns[index] - x))
            row = min(range(len(rows)), key=lambda index: abs(rows[index] - y))
            if (abs(columns[column] - x) <= POLYLINE_ARRAY_TOL and
                    abs(rows[row] - y) <= POLYLINE_ARRAY_TOL):
                present.add((column, row))
        missing = [(column, row)
                   for column in range(len(columns))
                   for row in range(len(rows))
                   if (column, row) not in present]
        if not missing or len(missing) > max(8, expected * 0.10):
            continue

        internal = [
            (column, row) for column, row in missing
            if 0 < column < len(columns) - 1 and 0 < row < len(rows) - 1
        ]
        if not internal:
            continue
        column, row = internal[0]
        label = f"第 {column + 1} 列第 {row + 1} 行（{columns[column]:.2f}, {rows[row]:.2f}）"
        return Issue("board", f"整板阵列缺一组图形：{label}",
                     [(columns[column], rows[row])])
    return None


def _array_gap_from_doc(doc):
    """检测规则阵列内部的空位和局部缺图；无法建立阵列时返回 None。

    以高频重复的圆（同一半径、规则行列）作为单元锚点；只在锚点网格内部
    缺失且四邻完整时判确定缺失，其余情况标疑似（不判不合格）。
    """
    if doc is None:
        return None
    edge_pin_points = _board_edge_pin_points(doc)
    circles = []
    other_points = []
    polyline_groups = defaultdict(list)
    for e in _iter_entities(doc):
        kind = e.dxftype()
        try:
            if kind == "CIRCLE":
                c = e.dxf.center
                point = (round(float(c.x), 6), round(float(c.y), 6))
                if point in edge_pin_points:
                    continue
                circles.append((round(float(e.dxf.radius), 3), c.x, c.y))
                other_points.append((c.x, c.y))
            elif kind == "LINE":
                other_points.append((e.dxf.start.x, e.dxf.start.y))
                other_points.append((e.dxf.end.x, e.dxf.end.y))
            elif kind == "LWPOLYLINE":
                points = list(e.get_points())
                for p in points:
                    other_points.append((p[0], p[1]))
                if len(points) >= 4 and bool(getattr(e, "closed", False)):
                    xs = [float(point[0]) for point in points]
                    ys = [float(point[1]) for point in points]
                    key = (len(points), round(max(xs) - min(xs), 2),
                           round(max(ys) - min(ys), 2))
                    polyline_groups[key].append((sum(xs) / len(xs), sum(ys) / len(ys)))
            elif kind == "ARC":
                other_points.append((e.dxf.center.x, e.dxf.center.y))
        except Exception:
            continue
    polyline_issue = _polyline_array_gap_from_groups(polyline_groups)
    if polyline_issue is not None:
        return polyline_issue
    if not circles:
        return None
    by_radius = defaultdict(list)
    for r, x, y in circles:
        by_radius[r].append((x, y))
    best_anchor = None
    for radius, pts in by_radius.items():
        if len(pts) < ARRAY_MIN_POINTS:
            continue
        merged_x, gap_x = _grid_axis([p[0] for p in pts])
        merged_y, gap_y = _grid_axis([p[1] for p in pts])
        if len(merged_x) < 3 or len(merged_y) < 3:
            continue
        cluster_x = _largest_cluster(merged_x, gap_x)
        cluster_y = _largest_cluster(merged_y, gap_y)
        if cluster_x is None or cluster_y is None:
            continue
        cols = [v for v in merged_x if cluster_x[0] - ARRAY_MATCH_TOL <= v <= cluster_x[1] + ARRAY_MATCH_TOL]
        rows = [v for v in merged_y if cluster_y[0] - ARRAY_MATCH_TOL <= v <= cluster_y[1] + ARRAY_MATCH_TOL]
        if len(cols) < 3 or len(rows) < 3:
            continue
        in_grid = [p for p in pts if p[0] in cols or any(abs(p[0] - c) <= ARRAY_MATCH_TOL for c in cols)]
        in_grid = [p for p in in_grid if any(abs(p[1] - r) <= ARRAY_MATCH_TOL for r in rows)]
        if len(in_grid) < len(cols) * len(rows) * 0.8:
            continue
        score = len(cols) * len(rows)
        if best_anchor is None or score > best_anchor[0]:
            best_anchor = (score, radius, cols, rows, in_grid)
    if best_anchor is None:
        return None
    _score, radius, cols, rows, anchors = best_anchor
    present = set()
    for x, y in anchors:
        ci = min(range(len(cols)), key=lambda i: abs(cols[i] - x))
        rj = min(range(len(rows)), key=lambda j: abs(rows[j] - y))
        if abs(cols[ci] - x) <= ARRAY_MATCH_TOL and abs(rows[rj] - y) <= ARRAY_MATCH_TOL:
            present.add((ci, rj))
    missing = [(i, j) for i in range(len(cols)) for j in range(len(rows)) if (i, j) not in present]
    if not missing:
        return None
    gap_x = (cols[-1] - cols[0]) / max(1, len(cols) - 1)
    gap_y = (rows[-1] - rows[0]) / max(1, len(rows) - 1)
    def nearest_index(values, v):
        best = min(range(len(values)), key=lambda k: abs(values[k] - v))
        return best if abs(values[best] - v) <= min(gap_x, gap_y) * 0.45 else None

    unit_points = defaultdict(list)
    for p in other_points:
        ci = nearest_index(cols, p[0])
        rj = nearest_index(rows, p[1])
        if ci is not None and rj is not None:
            unit_points[(ci, rj)].append(p)
    if not unit_points:
        return None
    template_key = max(unit_points, key=lambda k: len(unit_points[k]))
    template_anchor = (cols[template_key[0]], rows[template_key[1]])
    template_offsets = [(p[0] - template_anchor[0], p[1] - template_anchor[1])
                        for p in unit_points[template_key]]
    cell = 0.5
    point_grid = defaultdict(list)
    for p in other_points:
        point_grid[(math.floor(p[0] / cell), math.floor(p[1] / cell))].append(p)

    def point_exists(px, py, tol=0.05):
        gx = math.floor(px / cell)
        gy = math.floor(py / cell)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for q in point_grid.get((gx + dx, gy + dy), ()):
                    if abs(q[0] - px) <= tol and abs(q[1] - py) <= tol:
                        return True
        return False

    confirmed = []
    partial = []
    suspicious = []
    for i, j in missing:
        neighbors = [(i - 1, j), (i + 1, j), (i, j - 1), (i, j + 1)]
        inner = i > 0 and i < len(cols) - 1 and j > 0 and j < len(rows) - 1
        complete = all(0 <= a < len(cols) and 0 <= b < len(rows) and (a, b) in present
                       for a, b in neighbors)
        cx, cy = cols[i], rows[j]
        label = f"第 {i + 1} 列第 {j + 1} 行（{cx:.2f}, {cy:.2f}）"
        matched = sum(1 for ox, oy in template_offsets
                      if point_exists(cx + ox, cy + oy))
        ratio = matched / len(template_offsets) if template_offsets else 0.0
        if inner and complete and ratio < 0.75:
            confirmed.append(label)
        elif inner and complete:
            partial.append(label)
        else:
            suspicious.append(label)
    if confirmed:
        more = ""
        if partial:
            more = "；另有局部缺图 " + "、".join(partial[:3])
        elif suspicious:
            more = "；另有疑似空位 " + "、".join(suspicious[:3])
        return Issue("board",
                     f"整板阵列缺一组覆盖膜开窗：{confirmed[0]}{more}",
                     [(cols[missing[0][0]], rows[missing[0][1]])])
    if partial:
        return Issue("board",
                     f"阵列单元缺少重复特征：{'、'.join(partial[:3])}",
                     [(cols[missing[0][0]], rows[missing[0][1]])])
    if suspicious:
        return Issue("board",
                     f"疑似阵列空位（需复核）：{'、'.join(suspicious[:3])}",
                     [(cols[missing[0][0]], rows[missing[0][1]])])
    return None


def _pins_from_doc(doc):
    """半径约 1.0mm 的定位孔圆心（含块内孔）。"""
    pins = []
    for e in _iter_all_entities(doc):
        if e.dxftype() != "CIRCLE":
            continue
        try:
            r = float(e.dxf.radius)
            c = e.dxf.center
        except Exception:
            continue
        if BOARD_PIN_RADIUS_MIN <= r <= BOARD_PIN_RADIUS_MAX:
            pins.append((c.x, c.y))
    return pins


def _convex_hull_points(points, tol=0.02):
    """孔组的凸包顶点；定位孔四角应当在凸包上。"""
    pts = sorted({(round(p[0], 4), round(p[1], 4)) for p in points})
    if len(pts) <= 2:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower = []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 1e-9:
            lower.pop()
        lower.append(p)
    upper = []
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 1e-9:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def _find_pin_rectangles(pins, max_span=400.0, tol=0.02):
    """从候选圆中找四角定位孔矩形：返回 [(跨度, 排内方向孔数)]。

    以任意两个孔为一条边的两端，要求存在一条平行的第二排（对边两端都有孔），
    并统计该排两孔之间是否还有其他同排孔（方向孔）。额外同半径孔只能成为
    新的候选边，不能直接扩大已确认边的跨度。
    """
    hull = _convex_hull_points(pins, tol)

    def on_hull(p):
        return any(abs(p[0] - h[0]) <= tol and abs(p[1] - h[1]) <= tol for h in hull)

    results = set()
    total = len(pins)
    for i in range(total):
        if not on_hull(pins[i]):
            continue
        for j in range(i + 1, total):
            if not on_hull(pins[j]):
                continue
            ax, ay = pins[i]
            bx, by = pins[j]
            dx = bx - ax
            dy = by - ay
            span = math.hypot(dx, dy)
            if span < 100.0 or span > max_span:
                continue
            ux, uy = dx / span, dy / span
            guides = 0
            for k in range(total):
                if k in (i, j):
                    continue
                px = pins[k][0] - ax
                py = pins[k][1] - ay
                cross = abs(px * uy - py * ux)
                proj = px * ux + py * uy
                if cross <= tol and 0.5 < proj < span - 0.5:
                    guides += 1
            for k in range(total):
                if k in (i, j):
                    continue
                vx = pins[k][0] - ax
                vy = pins[k][1] - ay
                if abs(vx * ux + vy * uy) > 0.5:
                    continue
                vlen = math.hypot(vx, vy)
                if vlen < 1.0:
                    continue
                cx, cy = ax + vx, ay + vy
                ex, ey = bx + vx, by + vy
                has_c = any(abs(p[0] - cx) <= tol and abs(p[1] - cy) <= tol for p in pins)
                has_d = any(abs(p[0] - ex) <= tol and abs(p[1] - ey) <= tol for p in pins)
                if not (has_c and has_d):
                    continue
                if not (on_hull((cx, cy)) and on_hull((ex, ey))):
                    continue
                results.add((round(span, 3), guides))
    return sorted(results)


def _board_edge_pin_points(doc):
    """返回可靠板边定位孔组，供阵列检查排除工艺边孔。"""
    pins = _pins_from_doc(doc)
    if len(pins) < 4:
        return set()
    hull = _convex_hull_points(pins, 0.05)

    def on_hull(point):
        return any(abs(point[0] - h[0]) <= 0.05 and abs(point[1] - h[1]) <= 0.05
                   for h in hull)

    candidates = []
    total = len(pins)
    for i in range(total):
        if not on_hull(pins[i]):
            continue
        for j in range(i + 1, total):
            if not on_hull(pins[j]):
                continue
            ax, ay = pins[i]
            bx, by = pins[j]
            dx, dy = bx - ax, by - ay
            span = math.hypot(dx, dy)
            if span < 225.0 or span > 400.0:
                continue
            ux, uy = dx / span, dy / span
            for k in range(total):
                if k in (i, j):
                    continue
                vx, vy = pins[k][0] - ax, pins[k][1] - ay
                if abs(vx * ux + vy * uy) > 0.5:
                    continue
                height = math.hypot(vx, vy)
                if height < 1.0:
                    continue
                cx, cy = ax + vx, ay + vy
                ex, ey = bx + vx, by + vy
                has_c = any(abs(p[0] - cx) <= 0.05 and abs(p[1] - cy) <= 0.05
                            for p in pins)
                has_d = any(abs(p[0] - ex) <= 0.05 and abs(p[1] - ey) <= 0.05
                            for p in pins)
                if not (has_c and has_d and on_hull((cx, cy)) and on_hull((ex, ey))):
                    continue
                guides = sum(
                    1 for p in pins
                    if abs((p[0] - ax) * uy - (p[1] - ay) * ux) <= 0.05
                    and 0.5 < (p[0] - ax) * ux + (p[1] - ay) * uy < span - 0.5
                )
                candidates.append((span, guides, (ax, ay), (bx, by), (cx, cy), (ex, ey)))
    if not candidates:
        return set()
    _span, _guides, a, b, c, _d = max(candidates, key=lambda item: (item[0], item[1]))
    ax, ay = a
    bx, by = b
    ux, uy = (bx - ax) / _span, (by - ay) / _span
    vx, vy = (c[0] - ax) / math.hypot(c[0] - ax, c[1] - ay), \
             (c[1] - ay) / math.hypot(c[0] - ax, c[1] - ay)
    height = math.hypot(c[0] - ax, c[1] - ay)
    # 工艺边上的辅助孔可能比四角定位孔再向板内偏移数毫米，按定位孔中心
    # 向内扩展 3mm 覆盖这段工艺边，仍远小于正常板内阵列的间距。
    edge_margin = BOARD_PIN_EDGE + 3.0
    excluded = set()
    edge_candidates = list(pins)
    # 工艺边孔的半径不一定是 1.0mm。阵列检查只需排除位于已确认板边带内的
    # 圆，不能把半径作为工艺孔的唯一判据。
    for e in _iter_entities(doc):
        if e.dxftype() != "CIRCLE":
            continue
        try:
            c = e.dxf.center
            edge_candidates.append((float(c.x), float(c.y)))
        except Exception:
            continue
    for px, py in edge_candidates:
        along = (px - ax) * ux + (py - ay) * uy
        across = (px - ax) * vx + (py - ay) * vy
        inside = -edge_margin <= along <= _span + edge_margin and \
                 -edge_margin <= across <= height + edge_margin
        on_edge = min(along, _span - along) <= edge_margin or \
                   min(across, height - across) <= edge_margin
        if inside and on_edge:
            excluded.add((round(px, 6), round(py, 6)))
    return excluded


def _board_width_from_pins(doc):
    """用上下两排定位孔（半径约 1.0mm）的中心距还原板宽。

    先按共线关系分排，再要求存在一条平行的第二排且两排跨度一致；这样
    旋转后不打乱判定，同一排孔也不能同时充当上、下两排。返回
    (width, evidence, state)，state 为 ok / absent / inconsistent。
    """
    pins = _pins_from_doc(doc)
    if len(pins) < 4:
        return None, "", "absent"
    rects = [r for r in _find_pin_rectangles(pins) if r[0] >= 225.0]
    if not rects:
        return None, "未找到整板定位孔组（四角定位孔跨度不足），板宽无法从本图确认", "inconsistent"
    spans = sorted({r[0] for r in rects})
    if len(spans) > 1:
        guides = sorted({r[0] for r in rects if r[1] >= 1})
        if len(guides) == 1:
            span = guides[0]
        else:
            listed = ", ".join(f"{s:.2f}" for s in spans[:4])
            return None, (f"定位孔候选冲突（跨度 {listed}mm），板宽无法从本图确认"), "inconsistent"
    else:
        span = spans[0]
    width = span + 2 * BOARD_PIN_EDGE
    return width, (f"按定位孔中心距还原板宽 {width:.2f}mm"
                   f"（四角孔距 {span:.2f}mm，孔径约 1.0mm，边距 {BOARD_PIN_EDGE:.2f}mm）"), "ok"


def _board_from_doc(doc, dxf_error=None,
                  board_width=None) -> tuple[list[Issue], str]:
    """整板判定：只算可见图形，隐藏图层上另有超宽图形时转人工确认。

    三档口径（阈值 config.BOARD_MIN_WIDTH）：
    - 可见宽度达标：整板合格，只遍历一次；
    - 可见宽度不足且全实体宽度也不足：单 PCS，不合格（宽度用可见宽度）；
    - 可见宽度不足但全实体宽度达标：关闭/冻结图层上有超宽图形，需人工确认。
    可见图形为空时区分“空文件”和“图形全在关闭/冻结图层”。全实体第二遍
    遍历只用于宽度对比，不收集 unsupported，不产生额外诊断。
    """
    if doc is None:
        return _parse_error(dxf_error), ""
    unsupported = Counter()
    points = _visible_points(doc, unsupported)
    if unsupported:
        detail = _unsupported_detail(unsupported)
        return [Issue("error", f"无法判定：图形覆盖不足（{detail}），无法提取真实范围，需人工确认")], ""
    if not points:
        seen = Counter()
        all_points = _visible_points(doc, None, include_hidden=True, seen=seen)
        if all_points or seen["entities"]:
            return [Issue("error", "可见图层上没有可识别的图形（图形可能全部位于关闭/冻结图层），需人工确认")], ""
        return [Issue("error", "文件里没有可识别的图形")], ""
    xmin, ymin, xmax, ymax = _bbox(points)
    width = xmax - xmin
    min_width = config.BOARD_MIN_WIDTH
    pin_width, pin_evidence, pin_state = _board_width_from_pins(doc)
    if pin_state == "inconsistent" and board_width is not None:
        return [Issue("board", pin_evidence)], ""
    if pin_width is not None:
        if board_width is None:
            array_issue = _array_gap_from_doc(doc)
            if array_issue is not None:
                return [array_issue], ""
            return [], pin_evidence
        deviation = pin_width - board_width
        if abs(deviation) > 0.01:
            return [Issue("board",
                          f"板宽不符：要求 {board_width:.2f}mm，实测 {pin_width:.2f}mm，"
                          f"偏差 {deviation:+.2f}mm；{pin_evidence}")], ""
        array_issue = _array_gap_from_doc(doc)
        if array_issue is not None:
            array_issue.message = (array_issue.message + f"；{pin_evidence}；"
                                   f"要求 {board_width:.2f}mm，实测 {pin_width:.2f}mm，"
                                   f"偏差 {deviation:+.2f}mm")
            return [array_issue], ""
        return [], (f"{pin_evidence}；要求 {board_width:.2f}mm，实测 {pin_width:.2f}mm，"
                    f"偏差 {deviation:+.2f}mm")
    if board_width is not None:
        return [Issue("board",
                      "板宽无法从本图确认（未识别到可靠的四角定位孔组）")], ""
    if width > BOARD_WIDTH_SUSPECT:
        return [Issue("board",
                      "无可靠定位孔且可见范围异常超宽，板宽无法从本图确认")], ""
    if width >= min_width:
        array_issue = _array_gap_from_doc(doc)
        if array_issue is not None:
            return [array_issue], ""
        return [], f"宽度 {width:.1f}mm，满足整板 {min_width:.0f}mm 要求"
    all_points = _visible_points(doc, None, include_hidden=True)
    if all_points:
        axmin, _aymin, axmax, _aymax = _bbox(all_points)
        all_width = axmax - axmin
        if all_width >= min_width:
            return [Issue("error",
                          f"可见图形宽度 {width:.1f}mm 不满足整板要求，"
                          f"但关闭/冻结图层上存在宽度 {all_width:.1f}mm 的图形，需人工确认")], ""
    center = ((xmin + xmax) / 2, (ymin + ymax) / 2)
    return [Issue("board", f"只导出了单个 PCS（宽度 {width:.1f}mm，应为 {config.BOARD_WIDTH:.0f}mm 整板）", [center])], ""


def check_board_dxf(path: Path) -> list[Issue]:
    doc, exc = load_dxf(path)
    return _board_from_doc(doc, exc)[0]

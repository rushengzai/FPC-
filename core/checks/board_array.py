"""DXF 整板、定位孔还原板宽与阵列内部缺图检查。"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from pathlib import Path

import config
from ..models import Issue
from .dxf_io import (
    _bbox,
    _entity_points,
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


def _cluster_axis_1d(values, tol=0.45, require_support=True):
    """Cluster one coordinate axis and return ``(centers, members)``."""
    runs = []
    for value in sorted(float(v) for v in values):
        if runs and value - runs[-1][-1] <= tol:
            runs[-1].append(value)
        else:
            runs.append([value])
    if require_support:
        runs = [run for run in runs if len(run) >= 2]
    centers = [sum(run) / len(run) for run in runs]
    return centers, [len(run) for run in runs]


def _prune_sparse_axis(items, axis, tol=0.45):
    values = [item[axis] for item in items]
    centers, _counts = _cluster_axis_1d(values, tol, require_support=True)
    if len(centers) < 3:
        return centers
    counts = [sum(abs(item[axis] - center) <= tol for item in items)
              for center in centers]
    median = sorted(counts)[len(counts) // 2]
    threshold = max(2.0, median * 0.40)
    return [center for center, count in zip(centers, counts)
            if count >= threshold]


def _feature_rep_span(items):
    spans = [max(float(item[2]), float(item[3])) for item in items]
    return sorted(spans)[len(spans) // 2] if spans else 0.0


def _assign_grid(items, cols, rows, tol=0.45):
    present = set()
    for item in items:
        x, y = item[0], item[1]
        ci = min(range(len(cols)), key=lambda index: abs(cols[index] - x))
        rj = min(range(len(rows)), key=lambda index: abs(rows[index] - y))
        if abs(cols[ci] - x) <= tol and abs(rows[rj] - y) <= tol:
            present.add((ci, rj))
    return present


def _candidate_2d(key, items, tol=0.45):
    if len(items) < 6:
        return None
    cols = _prune_sparse_axis(items, 0, tol)
    rows = _prune_sparse_axis(items, 1, tol)
    if len(cols) < 2 or len(rows) < 2:
        return None
    expected = len(cols) * len(rows)
    if expected < 6:
        return None
    present = _assign_grid(items, cols, rows, tol)
    occupancy = len(present) / float(expected)
    if occupancy < 0.85 or len(present) >= expected:
        return None
    missing = [(ci, rj) for ci in range(len(cols)) for rj in range(len(rows))
               if (ci, rj) not in present]
    if not missing or len(missing) > max(6, int(expected * 0.15)):
        return None
    selected = []
    cell_full_lines = []
    for ci, rj in missing:
        row_present = sum((column, rj) in present for column in range(len(cols)))
        col_present = sum((ci, row) in present for row in range(len(rows)))
        row_fill = (row_present / float(len(cols) - 1)
                    if len(cols) > 1 else 0.0)
        col_fill = (col_present / float(len(rows) - 1)
                    if len(rows) > 1 else 0.0)
        if row_fill >= 0.75 and col_fill >= 0.75:
            selected.append((ci, rj))
            cell_full_lines.append(
                row_present == len(cols) - 1 and col_present == len(rows) - 1)
    if not selected:
        return None
    return {
        "key": key,
        "cols": tuple(cols),
        "rows": tuple(rows),
        "missing": tuple(selected),
        "points": tuple((cols[ci], rows[rj]) for ci, rj in selected),
        "cell_full_lines": tuple(cell_full_lines),
        "occupancy": occupancy,
        "rep_span": _feature_rep_span(items),
        "gap_x": (cols[-1] - cols[0]) / max(1, len(cols) - 1),
        "gap_y": (rows[-1] - rows[0]) / max(1, len(rows) - 1),
        "large_full_lines": all(
            sum((column, rj) in present for column in range(len(cols))) == len(cols) - 1
            for _ci, rj in selected) and all(
            sum((ci, row) in present for row in range(len(rows))) == len(rows) - 1
            for ci, _rj in selected),
    }


def _candidate_1d(key, items, tol=0.45):
    if len(items) < 4:
        return None
    cols, _ = _cluster_axis_1d([item[0] for item in items], tol, False)
    rows, _ = _cluster_axis_1d([item[1] for item in items], tol, False)
    horizontal = len(cols) >= 4 and len(rows) == 1
    vertical = len(rows) >= 4 and len(cols) == 1
    if not (horizontal or vertical):
        return None
    axis = cols if horizontal else rows
    axis.sort()
    diffs = [right - left for left, right in zip(axis, axis[1:])]
    pitch = sorted(diffs)[len(diffs) // 2]
    if pitch <= 1.0:
        return None
    regular = [diff for diff in diffs if 0.95 * pitch <= diff <= 1.05 * pitch]
    if len(regular) / float(len(diffs)) < 0.60:
        return None
    complete_axis = [axis[0]]
    missing_slots = []
    for index in range(1, len(axis)):
        prev_val = axis[index - 1]
        cur_val = axis[index]
        gap = cur_val - prev_val
        if abs(gap - 2.0 * pitch) <= max(0.6, 0.08 * pitch):
            mid = (prev_val + cur_val) / 2.0
            complete_axis.append(mid)
            missing_slots.append((len(complete_axis) - 1, mid))
        else:
            while cur_val - complete_axis[-1] > 1.5 * pitch:
                complete_axis.append(complete_axis[-1] + pitch)
        complete_axis.append(cur_val)
    if not missing_slots:
        return None
    if horizontal:
        points = tuple((mid, rows[0]) for _slot, mid in missing_slots)
        cells = tuple((slot, 0) for slot, _mid in missing_slots)
        shape = (len(complete_axis), 1)
        complete_cols = complete_axis
        complete_rows = rows
    else:
        points = tuple((cols[0], mid) for _slot, mid in missing_slots)
        cells = tuple((0, slot) for slot, _mid in missing_slots)
        shape = (1, len(complete_axis))
        complete_cols = cols
        complete_rows = complete_axis
    if _feature_rep_span(items) < 5.0:
        return None
    return {
        "key": key,
        "cols": tuple(complete_cols if horizontal else cols),
        "rows": tuple(rows if horizontal else complete_rows),
        "missing": cells,
        "points": points,
        "occupancy": len(items) / float(shape[0] * shape[1]),
        "rep_span": _feature_rep_span(items),
        "gap_x": pitch if horizontal else 0.0,
        "gap_y": 0.0 if horizontal else pitch,
        "large_full_lines": False,
        "one_d": True,
    }


def _detect_2d_array_gaps(key, items, tol=0.45):
    return _candidate_2d(key, items, tol)


def _detect_1d_array_gaps(key, items, tol=0.45):
    return _candidate_1d(key, items, tol)


def _collect_array_feature_groups(doc):
    edge_pins = _board_edge_pin_points(doc)
    visible_points = []
    groups = defaultdict(list)
    for entity in _iter_entities(doc):
        kind = entity.dxftype()
        try:
            entity_points = _entity_points(entity) or []
            visible_points.extend((float(point[0]), float(point[1]))
                                  for point in entity_points)
            if kind == "LWPOLYLINE":
                points = list(entity.get_points())
                if len(points) < 2:
                    continue
                xs = [float(point[0]) for point in points]
                ys = [float(point[1]) for point in points]
                xmin, xmax = min(xs), max(xs)
                ymin, ymax = min(ys), max(ys)
                width, height = xmax - xmin, ymax - ymin
                if max(width, height) < 0.5 or max(width, height) >= 200.0:
                    continue
                key = ("LW", bool(getattr(entity, "closed", False)), len(points),
                       round(width, 1), round(height, 1))
                groups[key].append(((xmin + xmax) / 2.0,
                                    (ymin + ymax) / 2.0, width, height))
            elif kind == "LINE":
                start, end = entity.dxf.start, entity.dxf.end
                dx, dy = abs(float(end.x) - float(start.x)), abs(float(end.y) - float(start.y))
                length = math.hypot(dx, dy)
                if length < 0.5 or length >= 200.0:
                    continue
                key = ("LINE", round(dx, 1), round(dy, 1))
                groups[key].append(((float(start.x) + float(end.x)) / 2.0,
                                    (float(start.y) + float(end.y)) / 2.0, dx, dy))
            elif kind == "ARC":
                radius = float(entity.dxf.radius)
                if radius < 0.2 or radius >= 100.0:
                    continue
                span = (float(entity.dxf.end_angle) - float(entity.dxf.start_angle)) % 360.0
                center = entity.dxf.center
                key = ("ARC", round(radius, 2), int(round(span / 5.0) * 5))
                groups[key].append((float(center.x), float(center.y),
                                    2.0 * radius, 2.0 * radius))
            elif kind == "CIRCLE":
                radius = float(entity.dxf.radius)
                center = entity.dxf.center
                point = (round(float(center.x), 6), round(float(center.y), 6))
                if radius <= 0.35 or point in edge_pins:
                    continue
                key = ("CIRCLE", round(radius, 2))
                groups[key].append((float(center.x), float(center.y),
                                    2.0 * radius, 2.0 * radius))
        except Exception:
            continue
    if visible_points:
        xmin, ymin, xmax, ymax = _bbox(visible_points)
        board_w, board_h = xmax - xmin, ymax - ymin
        for key in list(groups):
            groups[key] = [item for item in groups[key]
                           if not (item[2] >= board_w * 0.85 or
                                   item[3] >= board_h * 0.85)]
            if not groups[key]:
                del groups[key]
    return groups


def _detect_array_candidates(groups):
    candidates = []
    for key, items in groups.items():
        candidate = _detect_2d_array_gaps(key, items)
        if candidate is None:
            candidate = _detect_1d_array_gaps(key, items)
        if candidate is not None:
            candidates.append(candidate)
    return candidates


def _candidate_vote_count(candidate, candidates):
    if candidate.get("one_d"):
        threshold = max(25.0, min(value for value in (candidate["gap_x"], candidate["gap_y"]) if value > 0) * 0.65)
    else:
        threshold = max(25.0, min(candidate["gap_x"], candidate["gap_y"]) * 0.65)
    vote = 1
    for other in candidates:
        if other is candidate or other.get("key") == candidate.get("key"):
            continue
        if any(math.hypot(x - ox, y - oy) <= threshold
               for x, y in candidate["points"] for ox, oy in other["points"]):
            vote += 1
        elif (len(candidate["cols"]) == len(other["cols"]) and
              len(candidate["rows"]) == len(other["rows"]) and
              set(candidate["missing"]) & set(other["missing"])):
            vote += 1
    return vote


def _select_primary_gap_issue(candidates):
    confirmed = []
    for candidate in candidates:
        vote_count = _candidate_vote_count(candidate, candidates)
        if candidate.get("one_d"):
            if vote_count < 2 and candidate["rep_span"] < 10.0:
                continue
        else:
            filtered = []
            filtered_points = []
            for missing, point, cell_full in zip(
                    candidate["missing"], candidate["points"],
                    candidate.get("cell_full_lines", ())):
                ci, rj = missing
                is_edge = (ci in (0, len(candidate["cols"]) - 1) or
                           rj in (0, len(candidate["rows"]) - 1))
                if (not is_edge or vote_count >= 2 or
                        (candidate["rep_span"] >= 10.0 and
                         candidate["occupancy"] >= 0.90 and cell_full)):
                    filtered.append(missing)
                    filtered_points.append(point)
            if not filtered:
                continue
            candidate = dict(candidate)
            candidate["missing"] = tuple(filtered)
            candidate["points"] = tuple(filtered_points)
        candidate = dict(candidate)
        candidate["vote_count"] = vote_count
        confirmed.append(candidate)
    if not confirmed:
        return None
    primary = max(confirmed, key=lambda item: (
        _candidate_vote_count(item, confirmed), item["rep_span"],
        item["occupancy"], len(item["missing"])))
    points = list(primary["points"])
    points = points[:20]
    cols = len(primary["cols"])
    rows = len(primary["rows"])
    labels = []
    for (ci, rj), point in zip(primary["missing"], points):
        labels.append(f"第 {ci + 1} 列第 {rj + 1} 行（{point[0]:.2f}, {point[1]:.2f}）")
    if len(labels) == 1:
        if (primary["key"][0] == "CIRCLE" and
                primary["rep_span"] < 10.0):
            return Issue("board", f"阵列单元缺少重复特征：{labels[0]}", points)
        vote_text = (f"，{primary['vote_count']} 组特征确认"
                     if primary["vote_count"] >= 2 else "")
        message = f"整板阵列缺一组图形（{cols}×{rows} 阵列{vote_text}）：{labels[0]}"
    else:
        summary = "、".join(labels[:3])
        if len(labels) > 3:
            summary += f"等共 {len(labels)} 处"
        message = f"整板阵列缺一组图形（{cols}×{rows} 阵列）：{summary}"
    return Issue("board", message, points)


def _array_gap_from_doc(doc):
    """Detect missing cells in repeated geometry without orientation assumptions."""
    if doc is None:
        return None
    groups = _collect_array_feature_groups(doc)
    return _select_primary_gap_issue(_detect_array_candidates(groups))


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

"""DXF 重线与重弧检查。"""
from __future__ import annotations

import math
from collections import defaultdict
from pathlib import Path

from ..models import Issue
from .dxf_io import (
    _is_wcs_normal,
    _iter_entities,
    _ocs_point,
    _parse_error,
    load_dxf,
)


# ------------------------------------------------------------------ 7 重线
DUP_TOL = 0.001          # mm：共线/同圆/重叠长度判定容差（重叠长度 ≤ 容差不算）
DUP_PREVIEW_MAX = 20     # 个：预览图最多圈注的重线位置
DUP_DIR_STEP = 0.0012    # rad：线段方向分桶步长（大于 DUP_TOL，桶差 ≤ 1 即覆盖全部共线方向）
DUP_DIR_BUCKETS = int(math.ceil(math.pi / DUP_DIR_STEP))
DUP_CENTER_CELL = 1.0    # mm：圆/弧圆心网格边长（3×3 邻域覆盖同圆）
_FULL_ARC_EPS = 1e-9


def _dup_dir_index(seg):
    """线段的无向方向桶索引；方向角归一化到 [0, π)，与画图方向无关。"""
    theta = math.atan2(seg[3] - seg[1], seg[2] - seg[0]) % math.pi
    idx = int(theta / DUP_DIR_STEP)
    return DUP_DIR_BUCKETS - 1 if idx >= DUP_DIR_BUCKETS else idx


def _dup_seg_key(seg):
    """线段的几何归一化键：端点排序后量化到 1e-6mm，用于实体内去重。"""
    a = (round(seg[0], 6), round(seg[1], 6))
    b = (round(seg[2], 6), round(seg[3], 6))
    if a > b:
        a, b = b, a
    return a + b


def _dup_arc_key(arc):
    """圆/弧的几何归一化键，用于实体内去重。"""
    return (round(arc[0], 6), round(arc[1], 6), round(arc[2], 6),
            round(arc[3] % 360.0, 6), round(arc[4], 6))


def _dup_bulge_arc(x1, y1, x2, y2, bulge):
    """bulge 段换算成 (圆心x, 圆心y, 半径, 起始角°, 跨度°)；退化时返回 None。"""
    from ezdxf.math import bulge_to_arc
    try:
        center, start, end, radius = bulge_to_arc((x1, y1), (x2, y2), float(bulge))
    except Exception:
        return None
    radius = float(radius)
    if radius <= DUP_TOL:
        return None
    start = math.degrees(float(start)) % 360.0
    end = math.degrees(float(end)) % 360.0
    sweep = (end - start) % 360.0
    if sweep <= 1e-12:
        sweep = 360.0
    return (float(center[0]), float(center[1]), radius, start, sweep)


def _dup_lw_points(e):
    """LWPOLYLINE 顶点 (x, y, bulge)，OCS 统一到 WCS（常规平面图形不变）。"""
    pts = [(float(p[0]), float(p[1]), float(p[2])) for p in e.get_points("xyb")]
    if not pts or _is_wcs_normal(e):
        return pts
    z = float(getattr(e.dxf, "elevation", 0.0))
    out = []
    for x, y, bulge in pts:
        q = _ocs_point(e, x, y, z)
        out.append((q[0], q[1], bulge))
    return out


def _dup_poly_points(e):
    """POLYLINE 顶点 (x, y, bulge)，OCS 统一到 WCS（3D 多段线直接用 WCS）。"""
    verts = list(e.vertices)
    if not verts:
        return []
    wcs = bool(getattr(e, "is_3d_polyline", False)) or _is_wcs_normal(e)
    out = []
    for v in verts:
        loc = v.dxf.location
        x, y, z = float(loc.x), float(loc.y), float(loc.z)
        if not wcs:
            q = _ocs_point(e, x, y, z)
            x, y = q[0], q[1]
        try:
            bulge = float(v.dxf.bulge)
        except Exception:
            bulge = 0.0
        out.append((x, y, bulge))
    return out


def _dup_split_polyline(points, closed):
    """多段线按顶点顺序拆段：bulge ≠ 0 的段是圆弧，闭合多段线补首尾闭合段。"""
    segments = []
    arcs = []
    count = len(points)
    if count < 2:
        return segments, arcs
    last = count if closed else count - 1
    for i in range(last):
        x1, y1, bulge = points[i]
        x2, y2 = points[(i + 1) % count][0], points[(i + 1) % count][1]
        if abs(bulge) > 1e-12:
            arc = _dup_bulge_arc(x1, y1, x2, y2, bulge)
            if arc is not None:
                arcs.append(arc)
                continue
        segments.append((x1, y1, x2, y2))
    return segments, arcs


def _dup_entity_geometry(e):
    """实体分解为 (直线段列表, 圆/弧列表)；不参与重线判定的类型返回 None。

    参与判定的类型：LINE / LWPOLYLINE / POLYLINE / ARC / CIRCLE。SPLINE、ELLIPSE
    等曲线不参与重线判定（明示的能力边界），也不报覆盖不足。
    """
    kind = e.dxftype()
    segments = []
    arcs = []
    if kind == "LINE":
        start = e.dxf.start
        end = e.dxf.end
        segments.append((float(start.x), float(start.y), float(end.x), float(end.y)))
    elif kind == "CIRCLE":
        center = e.dxf.center
        p = _ocs_point(e, float(center.x), float(center.y), float(center.z))
        arcs.append((p[0], p[1], float(e.dxf.radius), 0.0, 360.0))
    elif kind == "ARC":
        center = e.dxf.center
        p = _ocs_point(e, float(center.x), float(center.y), float(center.z))
        start = float(e.dxf.start_angle) % 360.0
        end = float(e.dxf.end_angle) % 360.0
        sweep = (end - start) % 360.0
        if sweep <= 1e-12:
            sweep = 360.0
        arcs.append((p[0], p[1], float(e.dxf.radius), start, sweep))
    elif kind == "LWPOLYLINE":
        segments, arcs = _dup_split_polyline(_dup_lw_points(e), bool(e.closed))
    elif kind == "POLYLINE":
        segments, arcs = _dup_split_polyline(_dup_poly_points(e), bool(e.is_closed))
    else:
        return None
    return segments, arcs


def _dup_segment_overlap(a, b):
    """两条直线段共线重叠时返回重叠段中点，否则 None（判定口径见任务书 2.3）。"""
    ax1, ay1, ax2, ay2 = a[0], a[1], a[2], a[3]
    bx1, by1, bx2, by2 = b[0], b[1], b[2], b[3]
    adx, ady = ax2 - ax1, ay2 - ay1
    bdx, bdy = bx2 - bx1, by2 - by1
    alen = math.hypot(adx, ady)
    blen = math.hypot(bdx, bdy)
    if alen <= DUP_TOL or blen <= DUP_TOL:
        return None
    aux, auy = adx / alen, ady / alen
    bux, buy = bdx / blen, bdy / blen
    # 1) 方向平行（单位向量叉积 ≤ 容差）
    if abs(aux * buy - auy * bux) > DUP_TOL:
        return None
    # 2) 共线：两端点到对方所在直线的距离都在容差内
    if abs(-auy * (bx1 - ax1) + aux * (by1 - ay1)) > DUP_TOL:
        return None
    if abs(-auy * (bx2 - ax1) + aux * (by2 - ay1)) > DUP_TOL:
        return None
    if abs(-buy * (ax1 - bx1) + bux * (ay1 - by1)) > DUP_TOL:
        return None
    if abs(-buy * (ax2 - bx1) + bux * (ay2 - by1)) > DUP_TOL:
        return None
    # 3) 投影到 a 的方向后区间重叠长度必须 > 容差（仅端点相接不算）
    t1 = (bx1 - ax1) * aux + (by1 - ay1) * auy
    t2 = (bx2 - ax1) * aux + (by2 - ay1) * auy
    if t1 > t2:
        t1, t2 = t2, t1
    lo = max(0.0, t1)
    hi = min(alen, t2)
    if hi - lo <= DUP_TOL:
        return None
    mid = (lo + hi) / 2.0
    return (ax1 + aux * mid, ay1 + auy * mid)


def _dup_arc_spans(start, sweep):
    """弧的角度区间（度）；跨 0° 回绕时拆成两段，整圆返回整圈。"""
    start = start % 360.0
    if sweep >= 360.0 - _FULL_ARC_EPS:
        return ((0.0, 360.0),)
    end = start + sweep
    if end <= 360.0:
        return ((start, end),)
    return ((start, 360.0), (0.0, end - 360.0))


def _dup_arc_overlap_deg(a, b):
    """两条弧角度区间的重叠量（度），已处理跨 0° 回绕。"""
    total = 0.0
    for s1, e1 in _dup_arc_spans(a[3], a[4]):
        for s2, e2 in _dup_arc_spans(b[3], b[4]):
            total += max(0.0, min(e1, e2) - max(s1, s2))
    return total


def _dup_arc_overlap_point(a, b):
    """同圆（圆心距、半径差都在容差内）的两个圆/弧是否重叠；重叠时返回圆心。"""
    if math.hypot(a[0] - b[0], a[1] - b[1]) > DUP_TOL:
        return None
    if abs(a[2] - b[2]) > DUP_TOL:
        return None
    radius = max(a[2], b[2])
    if a[4] >= 360.0 - _FULL_ARC_EPS or b[4] >= 360.0 - _FULL_ARC_EPS:
        return (a[0], a[1])          # 整圆：与任何同圆的弧/圆都重叠
    deg = _dup_arc_overlap_deg(a, b)
    if deg <= 0.0:
        return None                  # 仅端点相接（如 0°~90° 与 90°~180°）
    if radius * math.radians(deg) <= DUP_TOL:
        return None                  # 重叠弧长不超过容差
    return (a[0], a[1])


def _dup_find_segments(segments):
    """线段跨实体重叠：方向桶 + 法向区间排序扫描，复杂度 O(n log n + 候选数)。

    每个方向桶与下一个方向桶合成一组（覆盖相邻桶边界的共线方向），组内按桶
    边界法线投影排序，只扫描投影区间相接的相邻段；同一实体拆出的段已先按几何
    去重，实体内部的往返段因此不会互相配对。返回 (实体对集合, 每个实体对的中点)。
    """
    buckets = defaultdict(list)
    for seg in segments:
        buckets[_dup_dir_index(seg)].append(seg)
    pairs = set()
    points = []
    for base in sorted(buckets):
        nxt = (base + 1) % DUP_DIR_BUCKETS
        group = list(buckets[base])
        if nxt != base:
            group.extend(buckets.get(nxt, ()))
        # 桶 base 与 base+1 共用同一条法线；π 处回绕用 0° 的同一条法线
        theta = 0.0 if base == DUP_DIR_BUCKETS - 1 else (base + 1) * DUP_DIR_STEP
        nx, ny = -math.sin(theta), math.cos(theta)
        items = []
        for seg in group:
            s1 = nx * seg[0] + ny * seg[1]
            s2 = nx * seg[2] + ny * seg[3]
            if s1 > s2:
                s1, s2 = s2, s1
            items.append((s1, s2, _dup_dir_index(seg), seg))
        items.sort(key=lambda it: it[0])
        count = len(items)
        for i in range(count):
            _lo_i, hi_i, bucket_i, seg_i = items[i]
            limit = hi_i + 2.0 * DUP_TOL
            ent_i = seg_i[4]
            for j in range(i + 1, count):
                lo_j, _hi_j, bucket_j, seg_j = items[j]
                if lo_j > limit:
                    break
                if bucket_i != base and bucket_j != base:
                    continue          # 两个都落在下一桶：由下一桶那一轮处理
                if ent_i == seg_j[4]:
                    continue          # 实体内部自重叠不在本检查范围
                pair = (ent_i, seg_j[4]) if ent_i < seg_j[4] else (seg_j[4], ent_i)
                if pair in pairs:
                    continue
                mid = _dup_segment_overlap(seg_i, seg_j)
                if mid is None:
                    continue
                pairs.add(pair)
                points.append((pair, mid))
    return pairs, points


def _dup_find_arcs(arcs):
    """圆/弧跨实体重叠：圆心按网格分桶，只查 3×3 邻域，复杂度 O(n + 候选数)。"""
    grid = defaultdict(list)
    for idx, arc in enumerate(arcs):
        key = (int(math.floor(arc[0] / DUP_CENTER_CELL)),
               int(math.floor(arc[1] / DUP_CENTER_CELL)))
        grid[key].append(idx)
    pairs = set()
    points = []
    for idx, arc in enumerate(arcs):
        gx = int(math.floor(arc[0] / DUP_CENTER_CELL))
        gy = int(math.floor(arc[1] / DUP_CENTER_CELL))
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for jdx in grid.get((gx + dx, gy + dy), ()):
                    if jdx <= idx:
                        continue
                    other = arcs[jdx]
                    if arc[5] == other[5]:
                        continue
                    pair = ((arc[5], other[5]) if arc[5] < other[5]
                            else (other[5], arc[5]))
                    if pair in pairs:
                        continue
                    point = _dup_arc_overlap_point(arc, other)
                    if point is None:
                        continue
                    pairs.add(pair)
                    points.append((pair, point))
    return pairs, points


def _duplicate_from_doc(doc, dxf_error=None) -> tuple[list[Issue], str]:
    """重线（几何重叠）检查：跨实体的线段共线重叠、同圆的圆/弧重叠。

    口径（任务书第 2 节）：
    - 跨图层、跨实体类型一律算重线；只查可见图形，沿用 _iter_entities 的默认过滤；
    - 仅端点相接、平行不共线、实体内部往返段（2 顶点闭合多段线）不报；
    - 组数按源实体对计数，整条多段线被复制也只算 1 组；points 上限 DUP_PREVIEW_MAX。
    """
    if doc is None:
        return _parse_error(dxf_error), ""
    segments = []
    arcs = []
    try:
        for ent_id, e in enumerate(_iter_entities(doc)):
            geometry = _dup_entity_geometry(e)
            if geometry is None:
                continue
            ent_segments, ent_arcs = geometry
            seen_seg = set()
            for seg in ent_segments:
                key = _dup_seg_key(seg)
                if key in seen_seg:
                    continue
                seen_seg.add(key)
                segments.append((seg[0], seg[1], seg[2], seg[3], ent_id))
            seen_arc = set()
            for arc in ent_arcs:
                key = _dup_arc_key(arc)
                if key in seen_arc:
                    continue
                seen_arc.add(key)
                arcs.append((arc[0], arc[1], arc[2], arc[3], arc[4], ent_id))
    except Exception as exc:
        return [Issue("error", f"读取实体失败：{exc}")], ""
    if not segments and not arcs:
        return [Issue("error", "文件里没有可识别的图形")], ""
    seg_pairs, seg_hits = _dup_find_segments(segments)
    _arc_pairs, arc_hits = _dup_find_arcs(arcs)
    # 同一实体对只归入一类（线段优先）：整条多段线被复制时线段与弧会同时重合，
    # 只报线段重叠，避免同一条实体复制被重复计数（真实样例 cb 应为 3+2 而非 3+5）。
    arc_hits = [(pair, point) for pair, point in arc_hits if pair not in seg_pairs]
    arc_pairs = set(pair for pair, _point in arc_hits)
    if not seg_pairs and not arc_pairs:
        return [], f"未发现重线（线段 {len(segments)} 条、圆/弧 {len(arcs)} 个）"
    points = [point for _pair, point in seg_hits] + [point for _pair, point in arc_hits]
    message = (f"存在重线：线段重叠 {len(seg_pairs)} 组、圆/弧重叠 {len(arc_pairs)} 组，"
               f"请在 Genesis 清理后重新导出")
    return [Issue("dup", message, points[:DUP_PREVIEW_MAX])], ""


def check_duplicates(path: Path) -> list[Issue]:
    doc, exc = load_dxf(path)
    return _duplicate_from_doc(doc, exc)[0]

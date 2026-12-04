"""GKO 单层与跨图层连接位检查。"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from pathlib import Path

import config
from ..models import Issue
from ..scanner import layer_tokens
from .geom import UnionFind, iter_grid_pairs
from .dxf_io import GAP_MAX, GAP_MIN, _entity_hidden, _parse_error, load_dxf


# ------------------------------------------------------------------ 6 连接位
GAP_CELL = 0.5  # mm，端点网格边长；大于 GAP_MAX，相邻 3×3 桶即可覆盖全部可能配对

# 连片模式下，连接位尺寸只用于判定是否需要人工复核。标准尺寸仍由
# ``config.CONNECTOR_GAP_MIN/MAX`` 控制，扫描范围放宽到常见的 0.02~5mm。
FLEX_GAP_MIN = 0.02
FLEX_GAP_MAX = 5.0
COLLINEAR_DOT_MIN = 0.85


def _unit(dx, dy):
    length = math.hypot(dx, dy)
    if length <= 1e-12:
        return None
    return dx / length, dy / length


def _rotate(vector, angle):
    x, y = vector
    c = math.cos(angle)
    s = math.sin(angle)
    return x * c - y * s, x * s + y * c


def _open_curve_endpoints(doc, layers):
    """收集指定图层开放曲线端点及其向外切向量。

    返回的每项包含 ``point``、``tangent``、``layer`` 和模型空间实体序号。
    实体序号用于阻止同一实体首尾自配，也让调用方能稳定追踪连接位来源。
    """
    layer_names = set(layers)
    endpoints = []
    for ent_index, entity in enumerate(doc.modelspace()):
        layer = entity.dxf.layer
        if layer not in layer_names:
            continue
        if _entity_hidden(doc, entity, None):
            continue
        kind = entity.dxftype()
        if kind == "LINE":
            p1 = (float(entity.dxf.start.x), float(entity.dxf.start.y))
            p2 = (float(entity.dxf.end.x), float(entity.dxf.end.y))
            direction = _unit(p2[0] - p1[0], p2[1] - p1[1])
            if direction is None:
                continue
            endpoints.extend((
                {"point": p1, "tangent": (-direction[0], -direction[1]),
                 "layer": layer, "ent": ent_index},
                {"point": p2, "tangent": direction,
                 "layer": layer, "ent": ent_index},
            ))
        elif kind == "LWPOLYLINE":
            points = list(entity.get_points("xyb"))
            if len(points) < 2 or bool(getattr(entity, "closed", False)):
                continue
            p1 = (float(points[0][0]), float(points[0][1]))
            p2 = (float(points[-1][0]), float(points[-1][1]))
            if math.hypot(p2[0] - p1[0], p2[1] - p1[1]) <= 1e-5:
                continue
            first = (float(points[1][0]) - p1[0],
                     float(points[1][1]) - p1[1])
            first_direction = _unit(first[0], first[1])
            if first_direction is None:
                continue
            first_bulge = float(points[0][2] or 0.0)
            first_forward = _rotate(first_direction,
                                    -2.0 * math.atan(first_bulge))
            last = (p2[0] - float(points[-2][0]),
                    p2[1] - float(points[-2][1]))
            last_direction = _unit(last[0], last[1])
            if last_direction is None:
                continue
            last_bulge = float(points[-2][2] or 0.0)
            last_forward = _rotate(last_direction,
                                   2.0 * math.atan(last_bulge))
            endpoints.extend((
                {"point": p1,
                 "tangent": (-first_forward[0], -first_forward[1]),
                 "layer": layer, "ent": ent_index},
                {"point": p2, "tangent": last_forward,
                 "layer": layer, "ent": ent_index},
            ))
        elif kind == "ARC":
            radius = float(entity.dxf.radius)
            if radius <= 1e-6:
                continue
            start = math.radians(float(entity.dxf.start_angle))
            end = math.radians(float(entity.dxf.end_angle))
            cx = float(entity.dxf.center.x)
            cy = float(entity.dxf.center.y)
            p1 = (cx + radius * math.cos(start),
                  cy + radius * math.sin(start))
            p2 = (cx + radius * math.cos(end),
                  cy + radius * math.sin(end))
            endpoints.extend((
                {"point": p1, "tangent": (math.sin(start), -math.cos(start)),
                 "layer": layer, "ent": ent_index},
                {"point": p2, "tangent": (-math.sin(end), math.cos(end)),
                 "layer": layer, "ent": ent_index},
            ))
    return endpoints


def _scan_collinear_gaps(doc, layers, endpoints=None):
    """扫描同层及跨层的头对头共线开放端点断口。"""
    if endpoints is None:
        endpoints = _open_curve_endpoints(doc, layers)
    if not endpoints:
        return []

    joined = set()
    cell = 1e-4
    for index, other_index in iter_grid_pairs(endpoints, cell, key=lambda ep: ep["point"]):
        item = endpoints[index]
        x, y = item["point"]
        other = endpoints[other_index]
        if item["ent"] == other["ent"]:
            continue
        if math.hypot(other["point"][0] - x,
                      other["point"][1] - y) <= cell:
            joined.add(index)
            joined.add(other_index)

    cell = FLEX_GAP_MAX * 1.05
    endpoints = [ep for index, ep in enumerate(endpoints) if index not in joined]
    candidates = []
    for index, other_index in iter_grid_pairs(endpoints, cell, key=lambda ep: ep["point"]):
        item = endpoints[index]
        x, y = item["point"]
        other = endpoints[other_index]
        if item["ent"] == other["ent"]:
            continue
        vx = other["point"][0] - x
        vy = other["point"][1] - y
        distance = math.hypot(vx, vy)
        if not FLEX_GAP_MIN <= distance <= FLEX_GAP_MAX:
            continue
        ux, uy = vx / distance, vy / distance
        dot1 = item["tangent"][0] * ux + item["tangent"][1] * uy
        dot2 = -(other["tangent"][0] * ux +
                 other["tangent"][1] * uy)
        if dot1 < COLLINEAR_DOT_MIN or dot2 < COLLINEAR_DOT_MIN:
            continue
        candidates.append((distance, index, other_index,
                           (x + other["point"][0]) / 2.0,
                           (y + other["point"][1]) / 2.0))
    candidates.sort()
    used = set()
    found = []
    for distance, index, other_index, mx, my in candidates:
        if index in used or other_index in used:
            continue
        used.add(index)
        used.add(other_index)
        left = endpoints[index]
        right = endpoints[other_index]
        found.append({"mid": (mx, my), "dist": distance,
                      "layer_a": left["layer"], "layer_b": right["layer"],
                      "ent_a": left["ent"], "ent_b": right["ent"]})

    deduped = []
    seen = set()
    for gap in found:
        key = (round(gap["mid"][0], 4), round(gap["mid"][1], 4),
               round(gap["dist"], 4))
        if key in seen:
            continue
        seen.add(key)
        deduped.append(gap)
    return deduped


def _endpoints_by_layer_meta(doc):
    """一次遍历按图层收集端点，并标记闭合折线。

    返回 (by_layer, closed)：
      by_layer: {layer: [((x1,y1),(x2,y2)), ...]}，顺序与模型空间一致
      closed:   {layer: {index}}；闭合 LWPOLYLINE 的首末顶点由闭合边相连，
                不是开放端点，不能参与断口配对
    """
    by_layer = {}
    closed = {}
    for e in doc.modelspace():
        t = e.dxftype()
        if t not in ("LINE", "LWPOLYLINE") or _entity_hidden(doc, e, None):
            continue
        is_closed = False
        if t == "LINE":
            seg = ((e.dxf.start.x, e.dxf.start.y), (e.dxf.end.x, e.dxf.end.y))
        else:
            pts = [(p[0], p[1]) for p in e.get_points()]
            if len(pts) < 2:
                continue
            seg = (pts[0], pts[-1])
            is_closed = bool(getattr(e, "closed", False))
        layer = e.dxf.layer
        lst = by_layer.setdefault(layer, [])
        if is_closed:
            closed.setdefault(layer, set()).add(len(lst))
        lst.append(seg)
    return by_layer, closed


def _endpoints_by_layer(doc):
    """一次遍历模型空间，按图层收集轮廓实体端点：{layer: [((x1,y1),(x2,y2)), ...]}。"""
    return _endpoints_by_layer_meta(doc)[0]


def _find_gaps(ents, lo=None, hi=None):
    """返回同一图层内的实体间断口：[(gx, gy, ent_a_index, ent_b_index)]。

    端点按 GAP_CELL 网格分桶，只比较同桶和相邻 8 个桶；GAP_MAX < GAP_CELL，
    距离在 [GAP_MIN, GAP_MAX] 内的两个端点必然落在 3×3 范围内，不会漏配。
    结果按端点序号排序，与逐对比较的旧实现顺序一致。
    lo/hi 可临时放宽范围（用于诊断连接位尺寸超差）。
    """
    lo = GAP_MIN if lo is None else lo
    hi = GAP_MAX if hi is None else hi
    eps = []
    for idx, (p1, p2) in enumerate(ents):
        eps.append((p1[0], p1[1], idx))
        eps.append((p2[0], p2[1], idx))
    cell = max(GAP_CELL, hi * 1.05)  # 放宽范围时网格也要放大，否则 3×3 邻域会漏配
    found = []
    for i, j in iter_grid_pairs(eps, cell):
        x1, y1, a = eps[i]
        x2, y2, b = eps[j]
        if a == b:
            continue
        d = math.hypot(x2 - x1, y2 - y1)
        if lo <= d <= hi:
            found.append((i, j, (x1 + x2) / 2, (y1 + y2) / 2, a, b))
    found.sort()
    return [(gx, gy, a, b) for _i, _j, gx, gy, a, b in found]


COINCIDENT_TOL = 1e-5           # mm，合并 GKO 的跨层重合端点容差（按 5 位小数核对）


def _pair_min_dist(seg_a, seg_b) -> float:
    """两个实体端点之间的最小距离（断口配对即取此值）。"""
    return min(math.hypot(q[0] - p[0], q[1] - p[1]) for p in seg_a for q in seg_b)


def _merged_connector_groups(by_layer, layers, closed_by_layer=None, include_single=False):
    """合并 GKO：按“同层断口 + 同层/跨层重合端点”把实体连成跨层分组。

    只统计开放端点之间的断口：与任何端点重合（≤ COINCIDENT_TOL）的端点视为已相接，
    闭合折线没有开放端点；每个物理端点至多参与一个断口，候选按距离确定性排序后配对。

    include_single=True 供“扫描全部 GKO 图层”使用：单层但有断口的分量也作为单元，
    同一物理位置（中点+距离相同）的跨层重复断口只计一次，避免叠层重复计数。

    返回 (units, gaps)：
      units: 含 ≥2 个 gko 图层实体的分量；include_single 时含单层断口分量，
             每项 {"gaps": 断口数, "dists": [断口距离]}
      gaps: 全部断口 [(mid_x, mid_y, dist, a_global, b_global)]
    """
    nodes = []
    offsets = {}
    for ly in layers:
        offsets[ly] = len(nodes)
        for seg in by_layer[ly]:
            nodes.append((ly, seg))
    groups = UnionFind(len(nodes))

    # 端点表：pos = 2 * 全局实体索引 + 端点序号（0/1）。
    # 闭合折线的首末顶点由闭合边相连，不是开放端点，不参与任何配对。
    closed_by_layer = closed_by_layer or {}
    endpoints = []
    for ly in layers:
        off = offsets[ly]
        closed_set = closed_by_layer.get(ly, ())
        for k, (p1, p2) in enumerate(by_layer[ly]):
            if k in closed_set:
                continue
            gi = off + k
            endpoints.append((p1[0], p1[1], gi, 2 * gi))
            endpoints.append((p2[0], p2[1], gi, 2 * gi + 1))

    # 1) 重合端点（同层或跨层）都算“已相接”：实体合并，端点标记为闭合。
    #    同层连续轮廓被拆成多段时，拆分点在这里重新连上，且不产生断口。
    joined = set()  # 已与其他端点相接的端点（epos 值）
    cell = COINCIDENT_TOL
    for i, other in iter_grid_pairs(endpoints, cell):
        x, y, gi, epos = endpoints[i]
        x2, y2, gj, epos2 = endpoints[other]
        if gi == gj:
            continue
        if math.hypot(x2 - x, y2 - y) <= COINCIDENT_TOL:
            joined.add(epos)
            joined.add(epos2)
            groups.union(gi, gj)

    # 2) 只有开放端点之间才可能是真实断口：每个物理端点至多参与一个断口。
    #    候选按（距离，端点号）确定性排序后贪心配对，多候选时不会凭遍历顺序凑数。
    gaps = []
    all_candidates = []
    degrees = Counter()
    paired_eps = set()
    snapshot = list(groups.parent)  # 贪心前的确定连接（重合端点），供歧义可达分析
    for ly in layers:
        off = offsets[ly]
        closed_set = closed_by_layer.get(ly, ())
        open_eps = []
        for k, (p1, p2) in enumerate(by_layer[ly]):
            if k in closed_set:
                continue
            gi = off + k
            for end, p in enumerate((p1, p2)):
                epos = 2 * gi + end
                if epos in joined:
                    continue
                open_eps.append((p[0], p[1], gi, epos))
        candidates = []
        for i, j in iter_grid_pairs(open_eps, GAP_CELL):
            x, y, gi, epos = open_eps[i]
            x2, y2, gj, epos2 = open_eps[j]
            if gi == gj:
                continue
            d = math.hypot(x2 - x, y2 - y)
            if GAP_MIN <= d <= GAP_MAX:
                candidates.append((d, epos, epos2, (x + x2) / 2,
                                   (y + y2) / 2, gi, gj))
        for _d, epos, epos2, _mx, _my, _ga, _gb in candidates:
            degrees[epos] += 1
            degrees[epos2] += 1
        all_candidates.extend(candidates)
        candidates.sort()
        used = set()
        for d, epos, epos2, mx, my, ga, gb in candidates:
            if epos in used or epos2 in used or epos in paired_eps or epos2 in paired_eps:
                continue
            used.add(epos)
            used.add(epos2)
            paired_eps.add(epos)
            paired_eps.add(epos2)
            groups.union(ga, gb)
            gaps.append((mx, my, d, ga, gb))

    # 3) 跨图层标准断口。旧实现只在每个图层内部配对，导致两层端头
    # 相隔 0.35mm 时无法组成同一个连片单元。这里沿用同层的确定性贪心，
    # 但加入向外切向量约束，避免平行或垂直实体被误并。
    cross_eps = []
    for ly in layers:
        off = offsets[ly]
        closed_set = closed_by_layer.get(ly, ())
        for k, (p1, p2) in enumerate(by_layer[ly]):
            if k in closed_set:
                continue
            gi = off + k
            direction = _unit(p2[0] - p1[0], p2[1] - p1[1])
            if direction is None:
                continue
            for end, point in enumerate((p1, p2)):
                epos = 2 * gi + end
                if epos in joined or epos in paired_eps:
                    continue
                tangent = ((-direction[0], -direction[1]) if end == 0
                           else direction)
                cross_eps.append((point[0], point[1], gi, epos, ly, tangent))
    cross_candidates = []
    for index, other_index in iter_grid_pairs(cross_eps, GAP_CELL):
        x, y, gi, epos, ly, tangent = cross_eps[index]
        x2, y2, gj, epos2, ly2, tangent2 = cross_eps[other_index]
        if ly == ly2 or gi == gj or epos2 in paired_eps:
            continue
        d = math.hypot(x2 - x, y2 - y)
        if not GAP_MIN <= d <= GAP_MAX:
            continue
        ux, uy = (x2 - x) / d, (y2 - y) / d
        if (tangent[0] * ux + tangent[1] * uy < COLLINEAR_DOT_MIN
                or -(tangent2[0] * ux + tangent2[1] * uy)
                < COLLINEAR_DOT_MIN):
            continue
        cross_candidates.append((d, epos, epos2,
                                 (x + x2) / 2.0,
                                 (y + y2) / 2.0, gi, gj))
    all_candidates.extend(cross_candidates)
    cross_candidates.sort()
    for d, epos, epos2, mx, my, ga, gb in cross_candidates:
        degrees[epos] += 1
        degrees[epos2] += 1
    for d, epos, epos2, mx, my, ga, gb in cross_candidates:
        if epos in paired_eps or epos2 in paired_eps:
            continue
        paired_eps.add(epos)
        paired_eps.add(epos2)
        groups.union(ga, gb)
        gaps.append((mx, my, d, ga, gb))

    if include_single:
        # 叠层同一物理断口只计一次：中点与距离都相同（≤1e-6mm）视为重复。
        seen = set()
        deduped = []
        for g in gaps:
            key = (round(g[0], 6), round(g[1], 6), round(g[2], 6))
            if key in seen:
                continue
            seen.add(key)
            deduped.append(g)
        gaps = deduped
    comp_gaps = Counter()
    comp_dists = defaultdict(list)
    for _gx, _gy, d, a, _b in gaps:
        r = groups.find(a)
        comp_gaps[r] += 1
        comp_dists[r].append(d)
    comp_layers = defaultdict(set)
    for idx, (ly, _seg) in enumerate(nodes):
        comp_layers[groups.find(idx)].add(ly)
    units = [{"gaps": comp_gaps.get(r, 0), "dists": comp_dists.get(r, [])}
             for r, layer_set in comp_layers.items()
             if len(layer_set) >= 2 or (include_single and comp_gaps.get(r, 0) > 0)]

    # 多候选只在可能影响跨层被检单元时才需要人工确认：
    # 用“贪心前的确定连接 + 全部候选边”判断可达分量，不能只看贪心选中的连接。
    ambiguous = False
    if all_candidates:
        reach = UnionFind(len(nodes))
        for idx in range(len(nodes)):
            if snapshot[idx] != idx:
                reach.union(idx, snapshot[idx])
        for _d, _epos, _epos2, _mx, _my, ga, gb in all_candidates:
            reach.union(ga, gb)
        reach_layers = defaultdict(set)
        for idx, (ly, _seg) in enumerate(nodes):
            reach_layers[reach.find(idx)].add(ly)
        for _d, epos, epos2, _mx, _my, ga, _gb in all_candidates:
            if ((degrees[epos] > 1 or degrees[epos2] > 1)
                    and len(reach_layers[reach.find(ga)]) >= 2):
                ambiguous = True
                break
    return units, gaps, ambiguous


def _merged_connector_from_doc(doc, gko_path, meta=None):
    """无编号合并 GKO：识别跨层单元并逐单元核算断口；非合并场景返回 None。"""
    by_layer, closed = meta if meta is not None else _endpoints_by_layer_meta(doc)
    layers = [ly for ly in by_layer if "gko" in ly.lower() and by_layer[ly]]
    if len(layers) < 2:
        return None
    units, _gaps, ambiguous = _merged_connector_groups(by_layer, layers, closed)
    if ambiguous:
        return [Issue("connector",
                      "连接位配对有歧义：相关跨层单元存在多个候选端点对，无法确定唯一方案，需人工确认")], "", True
    if not units:
        return [Issue("connector", "合并 GKO 中没有找到跨图层构成的连片单元，不能连片出货")], "", False
    min_per_unit = config.CONNECTOR_MIN_PER_UNIT
    short = [u for u in units if u["gaps"] < min_per_unit]
    total = sum(u["gaps"] for u in units)
    if short:
        return [Issue("connector",
                      f"有 {len(short)} 个连片单元连接位不足 {min_per_unit} 个"
                      f"（共 {len(units)} 个单元、{total} 个 {GAP_MIN:.2f}~{GAP_MAX:.2f}mm 断口）")], "", False
    dists = [d for u in units for d in u["dists"]]
    return [], (f"{len(units)} 个连片单元、{total} 个断口"
                f"（{min(dists):.3f}~{max(dists):.3f}mm，平均 {total / len(units):.1f} 个/单元）"), False


def _connector_stats(doc):
    """扫描所有“名字含 gko”的图层，返回 [(layer, 端点实体列表, 断口列表)] 与 by_layer/closed。"""
    by_layer, closed = _endpoints_by_layer_meta(doc)
    stats = []
    for ly in doc.layers:
        name = ly.dxf.name
        if "gko" not in name.lower():
            continue
        ents = by_layer.get(name, [])
        stats.append((name, ents, _find_gaps(ents) if ents else []))
    return stats, by_layer, closed


def _estimate_units(n_comp, gaps_count):
    """按最少连接位数量把断口分量折算成连片单元数（单层与多图层共用）。"""
    min_per_unit = config.CONNECTOR_MIN_PER_UNIT
    per_comp = gaps_count / n_comp if n_comp else 0
    # 每个单元由若干个断口分量组成：单元内断口数 = 分量均值 × 分量数，
    # 取满足下限所需的最小分量数（ceil），使“平均每单元断口数”贴近实际设计值。
    if per_comp > 0:
        comps_per_unit = max(1, math.ceil(min_per_unit / per_comp))
    else:
        comps_per_unit = 1
    units = max(1, int(round(n_comp / comps_per_unit)))
    return units, gaps_count / units


def _single_layer_connector(ents, gaps, min_per_unit):
    """单层断口统计；返回 (问题列表, 单元数, 断口距离列表, 平均每单元断口数)。"""
    groups = UnionFind(len(ents))
    for _gx, _gy, a, b in gaps:
        groups.union(a, b)
    comp_gaps = Counter()
    for _gx, _gy, a, _b in gaps:
        comp_gaps[groups.find(a)] += 1
    units, avg = _estimate_units(len(comp_gaps), len(gaps))
    dists = [_pair_min_dist(ents[a], ents[b]) for _gx, _gy, a, b in gaps]
    if avg < min_per_unit:
        return [Issue("connector",
                      f"有连片单元连接位不足 {min_per_unit} 个"
                      f"（共 {units} 个单元、{len(gaps)} 个断口，平均 {avg:.1f} 个/单元）")], units, dists, avg
    return [], units, dists, avg


def _connector_from_doc(doc, dxf_error=None, gko_path=None) -> tuple[list[Issue], str]:
    """空图层先报无法判定，有实体却无柔性断口则不能连片。
    无编号多层 GKO 优先核算跨层单元，保留歧义与孤立辅助层的处理。
    确认参与判定的非标断口转人工复核，并定位最小间隙。
    余下标准断口按单层分量或多层连通单元估算连接位数。
    所有路径使用本次读取的端点，避免重复扫描模型空间。
    """
    if doc is None:
        return _parse_error(dxf_error, "无法解析 GKO"), ""
    stats, by_layer, closed = _connector_stats(doc)
    declared = [ly.dxf.name for ly in doc.layers if "gko" in ly.dxf.name.lower()]
    curve_endpoints = _open_curve_endpoints(doc, declared)
    active_layers = sorted(set(
        [ly for ly, ents, _gaps in stats if ents
         and not doc.layers.get(ly).is_off()
         and not doc.layers.get(ly).is_frozen()]
        + [item["layer"] for item in curve_endpoints]
    ))
    if not active_layers:
        if declared:
            scan = "；".join(f"{ly}: 0 实体/0 断口" for ly in declared)
            return [Issue("connector", f"连接位图层无法判定（{scan}），需人工确认")], ""
        return [Issue("connector", "无法确定连接位图层（文件里没有 gko 图层），需人工确认")], ""

    flex_gaps = _scan_collinear_gaps(doc, active_layers, curve_endpoints)
    if not flex_gaps:
        scan = "；".join(f"{ly}: {len(ents)} 实体/{len(gaps)} 断口"
                         for ly, ents, gaps in stats)
        return [Issue(
            "connector",
            f"GKO 上没有找到连接位（0 个；未检出 {FLEX_GAP_MIN:.2f}~{FLEX_GAP_MAX:.2f}mm 有效断口），"
            f"不能连片出货；已扫描 {scan or '无可用开放曲线'}",
        )], ""

    non_std = [gap for gap in flex_gaps
               if gap["dist"] < config.CONNECTOR_GAP_MIN
               or gap["dist"] > config.CONNECTOR_GAP_MAX]
    path = gko_path or Path("")
    stem = path.stem.lower()
    numbered = bool(layer_tokens(stem) & {"gko1", "gko2", "gko3"})
    merged = None
    if not numbered:
        merged = _merged_connector_from_doc(doc, path, (by_layer, closed))
        if merged is not None and not merged[0]:
            if not non_std:
                if len(flex_gaps) < config.CONNECTOR_MIN_PER_UNIT:
                    return [Issue(
                        "connector",
                        f"有连片单元连接位不足 {config.CONNECTOR_MIN_PER_UNIT} 个"
                        f"（共 1 个单元、{len(flex_gaps)} 个断口）",
                    )], ""
                return merged[:2]
        elif merged is not None and (not non_std
                                     or merged[2]):
            return merged[:2]
        if merged is not None and non_std:
            cross_non_std = [gap for gap in non_std
                             if gap["layer_a"] != gap["layer_b"]]
            if not cross_non_std:
                return merged[:2]
    if non_std:
        min_gap = min(flex_gaps, key=lambda gap: gap["dist"])
        max_gap = max(flex_gaps, key=lambda gap: gap["dist"])
        distribution = Counter(round(gap["dist"], 3) for gap in flex_gaps)
        dist_summary = "、".join(
            f"{distance:.3f}mm×{count}"
            for distance, count in distribution.most_common(5)
        )
        points = [min_gap["mid"]]
        abnormal = sorted(
            non_std,
            key=lambda gap: min(
                abs(gap["dist"] - config.CONNECTOR_GAP_MIN),
                abs(gap["dist"] - config.CONNECTOR_GAP_MAX),
            ),
            reverse=True,
        )
        for gap in abnormal:
            point = gap["mid"]
            if point not in points:
                points.append(point)
            if len(points) >= 20:
                break
        return [Issue(
            "error",
            f"检测到 {len(flex_gaps)} 处连接位，存在非标准尺寸（最小 {min_gap['dist']:.3f}mm，"
            f"最大 {max_gap['dist']:.3f}mm；主要分布：{dist_summary}），超出 "
            f"{config.CONNECTOR_GAP_MIN:.2f}~{config.CONNECTOR_GAP_MAX:.2f}mm 标准范围，请人工复核是否符合标准",
            points,
        )], ""

    scan = "；".join(f"{ly}: {len(ents)} 实体/{len(gaps)} 断口"
                     for ly, ents, gaps in stats)
    valid = [ly for ly, ents, gaps in stats if ly in active_layers and ents and gaps]
    min_per_unit = config.CONNECTOR_MIN_PER_UNIT
    if not valid:
        # ARC 或带 bulge 的折线不在旧统计表中。标准尺寸仍可按扫描出的
        # 物理断口核验，避免把支持的新实体类型当成“无连接位”。
        if len(active_layers) == 1:
            if len(flex_gaps) < min_per_unit:
                return [Issue("connector",
                              f"有连片单元连接位不足 {min_per_unit} 个"
                              f"（共 1 个单元、{len(flex_gaps)} 个断口）")], ""
            return [], (f"使用 {active_layers[0]} 层；1 个连片单元、{len(flex_gaps)} 个断口"
                        f"（{min(gap['dist'] for gap in flex_gaps):.3f}~"
                        f"{max(gap['dist'] for gap in flex_gaps):.3f}mm）")
        group_layers = [ly for ly in active_layers if ly in by_layer and by_layer[ly]]
        units, _groups, ambiguous = _merged_connector_groups(
            by_layer, group_layers, closed, include_single=True) if group_layers else ([], [], False)
        if ambiguous:
            return [Issue("connector",
                          "连接位配对有歧义：相关跨层单元存在多个候选端点对，无法确定唯一方案，需人工确认")], ""
        if not units:
            if len(flex_gaps) < min_per_unit:
                return [Issue("connector",
                              f"有连片单元连接位不足 {min_per_unit} 个"
                              f"（共 1 个单元、{len(flex_gaps)} 个断口）")], ""
            return [], (f"{len(active_layers)} 个图层、{len(flex_gaps)} 个断口"
                        f"（{min(gap['dist'] for gap in flex_gaps):.3f}~"
                        f"{max(gap['dist'] for gap in flex_gaps):.3f}mm）")
        total = sum(unit["gaps"] for unit in units)
        dists = [distance for unit in units for distance in unit["dists"]]
        if not dists:
            dists = [gap["dist"] for gap in flex_gaps]
        unit_count, avg = _estimate_units(len(units), total)
        if avg < min_per_unit:
            return [Issue("connector",
                          f"有连片单元连接位不足 {min_per_unit} 个"
                          f"（共 {unit_count} 个单元、{total} 个断口，平均 {avg:.1f} 个/单元）")], ""
        return [], (f"{unit_count} 个连片单元、{total} 个断口"
                    f"（{min(dists):.3f}~{max(dists):.3f}mm，平均 {avg:.1f} 个/单元）")
    if len(valid) == 1:
        layer = valid[0]
        ents = by_layer[layer]
        gaps = next(g for ly, _e, g in stats if ly == layer)
        issues, units, dists, avg = _single_layer_connector(ents, gaps, min_per_unit)
        if issues:
            return issues, ""
        return [], (f"扫描图层：{scan}；使用 {layer} 层；{units} 个连片单元、{len(gaps)} 个断口"
                    f"（{min(dists):.3f}~{max(dists):.3f}mm，平均 {avg:.1f} 个/单元）")
    group_layers = [ly for ly in active_layers if ly in by_layer and by_layer[ly]]
    units, gaps, ambiguous = _merged_connector_groups(
        by_layer, group_layers, closed, include_single=True)
    if ambiguous:
        return [Issue("connector",
                      "连接位配对有歧义：相关跨层单元存在多个候选端点对，无法确定唯一方案，需人工确认")], ""
    if not units:
        return [Issue("connector",
                      f"合并 GKO 中没有找到连片单元（有效图层：{'、'.join(valid)}），不能连片出货")], ""
    total = sum(u["gaps"] for u in units)
    unit_count, avg = _estimate_units(len(units), total)
    dists = [d for u in units for d in u["dists"]]
    if avg < min_per_unit:
        return [Issue("connector",
                      f"有连片单元连接位不足 {min_per_unit} 个"
                      f"（共 {unit_count} 个单元、{total} 个断口，平均 {avg:.1f} 个/单元）")], ""
    return [], (f"扫描图层：{scan}；使用 {len(active_layers)} 个有效图层（{'、'.join(active_layers)}）；"
                f"{unit_count} 个连片单元、{total} 个断口"
                f"（{min(dists):.3f}~{max(dists):.3f}mm，平均 {avg:.1f} 个/单元）")

def check_connector(gko_path: Path) -> list[Issue]:
    doc, exc = load_dxf(gko_path)
    return _connector_from_doc(doc, exc, gko_path)[0]

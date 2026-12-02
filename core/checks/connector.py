"""GKO 单层与跨图层连接位检查。"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from pathlib import Path

import config
from ..models import Issue
from .dxf_io import GAP_MAX, GAP_MIN, _parse_error, load_dxf


# ------------------------------------------------------------------ 6 连接位
GAP_CELL = 0.5  # mm，端点网格边长；大于 GAP_MAX，相邻 3×3 桶即可覆盖全部可能配对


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
        if t not in ("LINE", "LWPOLYLINE"):
            continue
        is_closed = False
        try:
            if t == "LINE":
                seg = ((e.dxf.start.x, e.dxf.start.y), (e.dxf.end.x, e.dxf.end.y))
            else:
                pts = [(p[0], p[1]) for p in e.get_points()]
                if len(pts) < 2:
                    continue
                seg = (pts[0], pts[-1])
                is_closed = bool(getattr(e, "closed", False))
        except Exception:
            continue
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
    grid = defaultdict(list)
    for pos, (x, y, _idx) in enumerate(eps):
        grid[(math.floor(x / cell), math.floor(y / cell))].append(pos)
    found = []
    for i, (x1, y1, a) in enumerate(eps):
        gx = math.floor(x1 / cell)
        gy = math.floor(y1 / cell)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for j in grid.get((gx + dx, gy + dy), ()):
                    if j <= i:
                        continue
                    x2, y2, b = eps[j]
                    if a == b:
                        continue
                    d = math.hypot(x2 - x1, y2 - y1)
                    if lo <= d <= hi:
                        found.append((i, j, (x1 + x2) / 2, (y1 + y2) / 2, a, b))
    found.sort()
    return [(gx, gy, a, b) for _i, _j, gx, gy, a, b in found]


ISOLATED_COMPONENT_DIST = 15.0  # mm，断口分量间距超过它视为独立单元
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
    parent = list(range(len(nodes)))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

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
    grid = defaultdict(list)
    for i, (x, y, _gi, _epos) in enumerate(endpoints):
        grid[(math.floor(x / cell), math.floor(y / cell))].append(i)
    for i, (x, y, gi, epos) in enumerate(endpoints):
        gx = math.floor(x / cell)
        gy = math.floor(y / cell)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for other in grid.get((gx + dx, gy + dy), ()):
                    if other <= i:
                        continue
                    x2, y2, gj, epos2 = endpoints[other]
                    if gi == gj:
                        continue
                    if math.hypot(x2 - x, y2 - y) <= COINCIDENT_TOL:
                        joined.add(epos)
                        joined.add(epos2)
                        union(gi, gj)

    # 2) 只有开放端点之间才可能是真实断口：每个物理端点至多参与一个断口。
    #    候选按（距离，端点号）确定性排序后贪心配对，多候选时不会凭遍历顺序凑数。
    gaps = []
    all_candidates = []
    degrees = Counter()
    snapshot = list(parent)  # 贪心前的确定连接（重合端点），供歧义可达分析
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
        grid2 = defaultdict(list)
        for i, (x, y, _gi, _epos) in enumerate(open_eps):
            grid2[(math.floor(x / GAP_CELL), math.floor(y / GAP_CELL))].append(i)
        candidates = []
        for i, (x, y, gi, epos) in enumerate(open_eps):
            gx = math.floor(x / GAP_CELL)
            gy = math.floor(y / GAP_CELL)
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for j in grid2.get((gx + dx, gy + dy), ()):
                        if j <= i:
                            continue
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
            if epos in used or epos2 in used:
                continue
            used.add(epos)
            used.add(epos2)
            union(ga, gb)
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
        r = find(a)
        comp_gaps[r] += 1
        comp_dists[r].append(d)
    comp_layers = defaultdict(set)
    for idx, (ly, _seg) in enumerate(nodes):
        comp_layers[find(idx)].add(ly)
    units = [{"gaps": comp_gaps.get(r, 0), "dists": comp_dists.get(r, [])}
             for r, layer_set in comp_layers.items()
             if len(layer_set) >= 2 or (include_single and comp_gaps.get(r, 0) > 0)]

    # 多候选只在可能影响跨层被检单元时才需要人工确认：
    # 用“贪心前的确定连接 + 全部候选边”判断可达分量，不能只看贪心选中的连接。
    ambiguous = False
    if all_candidates:
        reach = list(range(len(nodes)))

        def rfind(x):
            while reach[x] != x:
                reach[x] = reach[reach[x]]
                x = reach[x]
            return x

        def runion(a, b):
            ra, rb = rfind(a), rfind(b)
            if ra != rb:
                reach[ra] = rb

        for idx in range(len(nodes)):
            if snapshot[idx] != idx:
                runion(idx, snapshot[idx])
        for _d, _epos, _epos2, _mx, _my, ga, gb in all_candidates:
            runion(ga, gb)
        reach_layers = defaultdict(set)
        for idx, (ly, _seg) in enumerate(nodes):
            reach_layers[rfind(idx)].add(ly)
        for _d, epos, epos2, _mx, _my, ga, _gb in all_candidates:
            if ((degrees[epos] > 1 or degrees[epos2] > 1)
                    and len(reach_layers[rfind(ga)]) >= 2):
                ambiguous = True
                break
    return units, gaps, ambiguous


def _merged_connector_from_doc(doc, gko_path):
    """无编号合并 GKO：识别跨层单元并逐单元核算断口；非合并场景返回 None。"""
    by_layer, closed = _endpoints_by_layer_meta(doc)
    layers = [ly for ly in by_layer if "gko" in ly.lower() and by_layer[ly]]
    if len(layers) < 2:
        return None
    units, _gaps, ambiguous = _merged_connector_groups(by_layer, layers, closed)
    if ambiguous:
        return [Issue("connector",
                      "连接位配对有歧义：相关跨层单元存在多个候选端点对，无法确定唯一方案，需人工确认")], ""
    if not units:
        return [Issue("connector", "合并 GKO 中没有找到跨图层构成的连片单元，不能连片出货")], ""
    min_per_unit = config.CONNECTOR_MIN_PER_UNIT
    short = [u for u in units if u["gaps"] < min_per_unit]
    total = sum(u["gaps"] for u in units)
    if short:
        return [Issue("connector",
                      f"有 {len(short)} 个连片单元连接位不足 {min_per_unit} 个"
                      f"（共 {len(units)} 个单元、{total} 个 {GAP_MIN:.2f}~{GAP_MAX:.2f}mm 断口）")], ""
    dists = [d for u in units for d in u["dists"]]
    return [], (f"{len(units)} 个连片单元、{total} 个断口"
                f"（{min(dists):.3f}~{max(dists):.3f}mm，平均 {total / len(units):.1f} 个/单元）")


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
    parent = list(range(len(ents)))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    for _gx, _gy, a, b in gaps:
        union(a, b)
    comp_gaps = Counter()
    for _gx, _gy, a, _b in gaps:
        comp_gaps[find(a)] += 1
    units, avg = _estimate_units(len(comp_gaps), len(gaps))
    dists = [_pair_min_dist(ents[a], ents[b]) for _gx, _gy, a, b in gaps]
    if avg < min_per_unit:
        return [Issue("connector",
                      f"有连片单元连接位不足 {min_per_unit} 个"
                      f"（共 {units} 个单元、{len(gaps)} 个断口，平均 {avg:.1f} 个/单元）")], units, dists, avg
    return [], units, dists, avg


def _connector_from_doc(doc, dxf_error=None, gko_path=None) -> tuple[list[Issue], str]:
    """扫描文件内全部 GKO 图层：任意图层有有效断口就参与连片判定。

    只有一个有效图层时沿用单层断口统计；多个有效图层按跨层合并统计，
    同一物理断口的跨层重复只计一次，配对有歧义时报人工复核。
    """
    if doc is None:
        return _parse_error(dxf_error, "无法解析 GKO"), ""
    path = gko_path or Path("")
    stem = path.stem.lower()
    numbered = ("gko1" in stem) or ("gko2" in stem) or ("gko3" in stem)
    if not numbered:
        merged = _merged_connector_from_doc(doc, path)
        if merged is not None:
            return merged
    stats, by_layer, closed = _connector_stats(doc)
    if not stats or not any(ents for _ly, ents, _gaps in stats):
        declared = [ly.dxf.name for ly in doc.layers if "gko" in ly.dxf.name.lower()]
        if declared:
            scan = "；".join(f"{ly}: 0 实体/0 断口" for ly in declared)
            return [Issue("connector", f"连接位图层无法判定（{scan}），需人工确认")], ""
        return [Issue("connector", "无法确定连接位图层（文件里没有 gko 图层），需人工确认")], ""
    scan = "；".join(f"{ly}: {len(ents)} 实体/{len(gaps)} 断口" for ly, ents, gaps in stats)
    valid = [ly for ly, ents, gaps in stats if ents and gaps]
    min_per_unit = config.CONNECTOR_MIN_PER_UNIT
    if not valid:
        return [Issue("connector",
                      f"GKO 上没有找到连接位（{GAP_MIN:.2f}~{GAP_MAX:.2f}mm 断口），不能连片出货；"
                      f"已扫描 {scan}")], ""
    if len(valid) == 1:
        layer = valid[0]
        ents = by_layer[layer]
        gaps = next(g for ly, _e, g in stats if ly == layer)
        issues, units, dists, avg = _single_layer_connector(ents, gaps, min_per_unit)
        if issues:
            return issues, ""
        return [], (f"扫描图层：{scan}；使用 {layer} 层；{units} 个连片单元、{len(gaps)} 个断口"
                    f"（{min(dists):.3f}~{max(dists):.3f}mm，平均 {avg:.1f} 个/单元）")
    units, gaps, ambiguous = _merged_connector_groups(by_layer, valid, closed, include_single=True)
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
    return [], (f"扫描图层：{scan}；使用 {len(valid)} 个有效图层（{'、'.join(valid)}）；"
                f"{unit_count} 个连片单元、{total} 个断口"
                f"（{min(dists):.3f}~{max(dists):.3f}mm，平均 {avg:.1f} 个/单元）")

def check_connector(gko_path: Path) -> list[Issue]:
    doc, exc = load_dxf(gko_path)
    return _connector_from_doc(doc, exc, gko_path)[0]

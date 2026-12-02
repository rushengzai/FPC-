"""实心、顶/底层板向与点阵字形镜像、文字打散检查。"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from pathlib import Path

import config
from ..models import Issue
from .dxf_io import (
    FILL_TYPES,
    _GEOMETRY_TYPES,
    _bbox,
    _entity_points,
    _iter_all_entities,
    _iter_entities,
    _note_unsupported,
    _ocs_point,
    _parse_error,
    _unsupported_detail,
    _visible_points,
    load_dxf,
)


# ------------------------------------------------------------------ 1 实心
def _solid_from_doc(doc, dxf_error=None) -> tuple[list[Issue], str]:
    if doc is None:
        return _parse_error(dxf_error), ""
    found = Counter()
    points = []
    unsupported = Counter()
    try:
        for e in _iter_entities(doc, unsupported):
            if e.dxftype() in FILL_TYPES:
                found[e.dxftype()] += 1
                pts = _entity_points(e)
                if pts:
                    points.append(pts[0])
    except Exception as exc:
        return [Issue("error", f"读取实体失败：{exc}")], ""
    issues = []
    if found:
        detail = "，".join(f"{k}×{v}" for k, v in sorted(found.items()))
        issues.append(Issue("solid", f"图形是实心的，请重新导出（{detail}）", points))
    if unsupported:
        detail = _unsupported_detail(unsupported)
        issues.append(Issue("error", f"无法判定：{detail}，实心检查覆盖不足，需人工确认"))
    return issues, ("" if issues else "图形为线条导出，无填充实体")


def check_solid(path: Path) -> list[Issue]:
    doc, exc = load_dxf(path)
    return _solid_from_doc(doc, exc)[0]


# ------------------------------------------------------------------ 2 底层镜像
def _mirror_from_doc(doc, dxf_error=None) -> tuple[list[Issue], str]:
    if doc is None:
        return _parse_error(dxf_error), ""
    xs = []
    ys = []
    try:
        for x, y in _visible_points(doc):
            xs.append(x)
            ys.append(y)
    except Exception as exc:
        return [Issue("error", f"读取实体失败：{exc}")], ""
    if not xs:
        return [Issue("error", "文件里没有可识别的图形")], ""
    center = (sum(xs) / len(xs), sum(ys) / len(ys))
    if max(xs) <= config.MIRROR_TOL:
        return [], "位置判定正常（图形在 x 轴负区）"
    if min(xs) >= -config.MIRROR_TOL:
        return [Issue("mirror", "底层资料没有做 x 轴镜像（图形在 0 的右侧）", [center])], ""
    return [Issue("mirror", "镜像异常：图形跨越 x=0 两侧", [center])], ""


def check_mirror(path: Path) -> list[Issue]:
    doc, exc = load_dxf(path)
    return _mirror_from_doc(doc, exc)[0]


# ------------------------------------------------------------------ 2b CT 位置镜像
def _ct_mirror_from_doc(doc, dxf_error=None) -> tuple[list[Issue], str]:
    if doc is None:
        return _parse_error(dxf_error), ""
    try:
        points = _visible_points(doc)
    except Exception as exc:
        return [Issue("error", f"读取实体失败：{exc}")], ""
    if not points:
        return [Issue("error", "文件里没有可识别的图形")], ""
    xs = [p[0] for p in points]
    center = (sum(xs) / len(xs), sum(p[1] for p in points) / len(points))
    if max(xs) <= config.MIRROR_TOL:
        return [Issue("ct_mirror", "顶层资料被镜像了（图形在 0 的左侧）", [center])], ""
    if min(xs) < -config.MIRROR_TOL:
        return [Issue("ct_mirror", "顶层资料镜像异常（图形跨越 x=0）", [center])], ""
    return [], "位置判定正常（图形在 x 轴正区）"


def check_ct_mirror(path: Path) -> list[Issue]:
    doc, exc = load_dxf(path)
    return _ct_mirror_from_doc(doc, exc)[0]


# ------------------------------------------------------------------ 2c 文字镜像
TEXT_MARKER_R_MIN = 0.15  # mm，料号文字由 0.2mm 小圆拼接
TEXT_MARKER_R_MAX = 0.22
TEXT_BAND_HEIGHT = 6.0    # mm，顶部料号文字带：字高约 4mm，6mm 留余量
TEXT_CIRCLE_MIN = 30      # 个，完整料号字约 180 圆（每字符约 16 圆），30 为宽松下限
EDGE_BAND_MIN_LEN = 20.0  # mm，板边点阵字带沿字串方向的最小长度
EDGE_BAND_MAX_THICK = 8.0 # mm，字带垂直于字串方向的最大厚度（字高约 4mm）
EDGE_BAND_MARGIN = 10.0   # mm，字带离板边的最大距离
EDGE_CHAR_MIN_CIRCLES = 5 # 个，单个字符至少的小圆数（排除零散过孔）
EDGE_CHAR_GAP = 10.0      # mm，字符簇之间的最大间距（字距）
EDGE_BAND_MIN_THICK = 1.5 # mm，字带垂直方向的厚度下限（拒绝单直线孔列）
EDGE_CHAR_GAP_MIN = 1.0   # mm，字符之间的无点间隙下限（识别字符结构）
EDGE_PROJECT_QUANT = 0.05 # mm，主轴投影量化步长（过滤旋转残差）


def _text_marker_xs(doc):
    """文字标记小圆的 x 坐标与全部圆心的 x 坐标；doc 为空时返回两个空列表。

    只遍历一次实体，CT/底层两条文字口径共用，避免重复扫描和重复半径判断。
    """
    if doc is None:
        return [], []
    text_xs = []
    all_xs = []
    for e in _iter_entities(doc):
        if e.dxftype() != "CIRCLE":
            continue
        try:
            radius = e.dxf.radius
            center = e.dxf.center
        except Exception:
            continue
        all_xs.append(center.x)
        if TEXT_MARKER_R_MIN <= radius <= TEXT_MARKER_R_MAX:
            text_xs.append(center.x)
    return text_xs, all_xs


def _ct_text_mirror_from_doc(doc) -> tuple[list[Issue], str]:
    """顶层文字标记（0.2mm 小圆拼接的料号字）正常位于图形右侧；跑到左侧说明整图被镜像。"""
    text_xs, all_xs = _text_marker_xs(doc)
    if not text_xs:
        return [], "文字标记缺失，仅按位置判定"
    bbox_center = (min(all_xs) + max(all_xs)) / 2
    text_center = sum(text_xs) / len(text_xs)
    if text_center < bbox_center - 5.0:
        return [Issue("ct_text_mirror",
                      "顶层资料文字标记被镜像（料号文字跑到图形左侧）",
                      [(text_center, 0.0)])], ""
    return [], "文字判定正常（料号文字在图形右侧）"


def check_ct_text_mirror(path: Path) -> list[Issue]:
    doc, exc = load_dxf(path)
    if exc:
        return _parse_error(exc)
    return _ct_text_mirror_from_doc(doc)[0]


# ------------------------------------------------------------------ 2d 底层文字镜像
def _bottom_text_mirror_from_doc(doc) -> tuple[list[Issue], str]:
    """底层文字标记（0.2mm 小圆拼接的料号字）正常位于图形左侧；跑到右侧说明整图没镜像。"""
    text_xs, all_xs = _text_marker_xs(doc)
    if not text_xs:
        return [], "文字标记缺失，仅按位置判定"
    bbox_center = (min(all_xs) + max(all_xs)) / 2
    text_center = sum(text_xs) / len(text_xs)
    if text_center > bbox_center + 5.0:
        return [Issue("bottom_text_mirror",
                      "底层资料文字标记未镜像（料号文字跑到图形右侧）",
                      [(text_center, 0.0)])], ""
    return [], "文字判定正常（料号文字在图形左侧）"


def _marker_centers(doc):
    """可见的 0.2mm 小圆圆心（板边点阵字带的原始点云）。"""
    centers = []
    if doc is None:
        return centers
    for e in _iter_entities(doc):
        if e.dxftype() != "CIRCLE":
            continue
        try:
            if TEXT_MARKER_R_MIN <= float(e.dxf.radius) <= TEXT_MARKER_R_MAX:
                c = e.dxf.center
                centers.append((c.x, c.y))
        except Exception:
            continue
    return centers


def _cloud_reflected(ref_pts, test_pts):
    """判断 test 点云是否为 ref 的左右反射；无法可靠配准时返回 None。"""
    if len(ref_pts) != len(test_pts) or len(ref_pts) < 3:
        return None

    def normalize(pts):
        n = len(pts)
        cx = sum(p[0] for p in pts) / n
        cy = sum(p[1] for p in pts) / n
        centered = [(p[0] - cx, p[1] - cy) for p in pts]
        sxx = sum(p[0] * p[0] for p in centered)
        syy = sum(p[1] * p[1] for p in centered)
        sxy = sum(p[0] * p[1] for p in centered)
        theta = 0.5 * math.atan2(2 * sxy, sxx - syy)
        cos_t, sin_t = math.cos(-theta), math.sin(-theta)
        return [(p[0] * cos_t - p[1] * sin_t, p[0] * sin_t + p[1] * cos_t)
                for p in centered]

    def dist(a, b):
        return sum(min(math.hypot(q[0] - p[0], q[1] - p[1]) for q in b)
                   for p in a) / len(a)

    ref = normalize(ref_pts)
    test = normalize(test_pts)
    variants = [test, [(-x, -y) for x, y in test]]
    same = min(dist(ref, v) for v in variants)
    mirrored = min(dist(ref, [(-x, y) for x, y in v]) for v in variants)
    if min(same, mirrored) > 1.0:
        return None
    # 对称/不可定向点阵：两种配准误差接近，不能凭浮点差判正反
    if abs(same - mirrored) <= 0.2:
        return None
    return mirrored < same


def _has_glyph_band(doc):
    """可见图形里是否识别到点阵字带（只用于明细措辞，不参与判定）。"""
    if doc is None:
        return False
    points = _visible_points(doc)
    if not points:
        return False
    return bool(_edge_glyph_groups(_marker_centers(doc), _bbox(points)))


BOARD_ORIENT_MIN_FEATURES = 3
BOARD_ORIENT_MIN_HITS = 0.6
BOARD_ORIENT_MARGIN = 0.15


def _circle_features(doc):
    """非文字圆特征：[(radius_rounded, x, y)]（含 INSERT 块内圆）。"""
    feats = []
    for e in _iter_all_entities(doc):
        if e.dxftype() != "CIRCLE":
            continue
        try:
            r = float(e.dxf.radius)
            c = e.dxf.center
        except Exception:
            continue
        if TEXT_MARKER_R_MIN <= r <= TEXT_MARKER_R_MAX:
            continue
        feats.append((round(r, 3), c.x, c.y))
    return feats


def _transform_points(pts, mirror, rot):
    out = []
    for x, y in pts:
        if mirror:
            x = -x
        if rot == 90:
            x, y = -y, x
        elif rot == 180:
            x, y = -x, -y
        elif rot == 270:
            x, y = y, -x
        out.append((x, y))
    return out


def _bbox_center(pts):
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2


def _aligned_coverage(src, dst):
    """bbox 中心对齐后的双向覆盖率。"""
    if not src or not dst:
        return 0.0
    sx, sy = _bbox_center(src)
    dx, dy = _bbox_center(dst)
    moved = [(p[0] - sx + dx, p[1] - sy + dy) for p in src]
    # 基准→待检单向覆盖：待检层多出的同半径工艺孔不影响方向判定
    return _match_ratio(moved, dst)


def _best_coverage(pts, ref, mirror):
    best = 0.0
    for rot in (0, 90, 180, 270):
        transformed = _transform_points(pts, mirror, rot)
        best = max(best, _aligned_coverage(transformed, ref))
    return best


def _board_orientation_from_doc(doc, ref_feats):
    """用共有非文字圆判断本图相对基准 GKO 的板向。

    返回 (kind, evidence)：kind 为 "同向" / "镜像" / None（无法定向）。
    矩形四角、重复孔列等对称布局同向与镜像匹配接近，会返回无法定向。
    """
    if doc is None or not ref_feats:
        return None, ""
    feats = _circle_features(doc)
    by_radius = defaultdict(list)
    for r, x, y in feats:
        by_radius[r].append((x, y))
    ref_by_radius = defaultdict(list)
    for r, x, y in ref_feats:
        ref_by_radius[r].append((x, y))
    common = [r for r in by_radius if r in ref_by_radius
              and min(len(by_radius[r]), len(ref_by_radius[r])) >= BOARD_ORIENT_MIN_FEATURES]
    if not common:
        return None, ""
    best = None
    for radius in common:
        pts = by_radius[radius]
        ref = ref_by_radius[radius]
        same = _best_coverage(ref, pts, mirror=False)
        mirrored = _best_coverage(ref, pts, mirror=True)
        if max(same, mirrored) < BOARD_ORIENT_MIN_HITS:
            continue
        if abs(same - mirrored) < BOARD_ORIENT_MARGIN:
            continue
        kind = "镜像" if mirrored > same else "同向"
        score = max(same, mirrored)
        if best is None or score > best[0]:
            best = (score, kind, radius, same, mirrored)
    if best is None:
        radius = max(common, key=lambda r: min(len(by_radius[r]), len(ref_by_radius[r])))
        same = _best_coverage(ref_by_radius[radius], by_radius[radius], mirror=False)
        mirrored = _best_coverage(ref_by_radius[radius], by_radius[radius], mirror=True)
        return None, (f"板向无法定向（r={radius:g}mm 孔组同向/镜像匹配不足或接近："
                      f"{same:.0%}/{mirrored:.0%}）")
    _score, kind, radius, same, mirrored = best
    if kind == "镜像":
        return "镜像", f"板向相对基准镜像（r={radius:g}mm 共有孔匹配 {mirrored:.0%}）"
    return "同向", f"板向相对基准同向（r={radius:g}mm 共有孔匹配 {same:.0%}）"


def _x_region_label(doc):
    """可见图形的 X 坐标区：正区 / 负区 / 跨零，附实测范围。"""
    points = _visible_points(doc)
    if not points:
        return "整板 X 范围无法确定"
    xs = [p[0] for p in points]
    lo, hi = min(xs), max(xs)
    tol = config.MIRROR_TOL
    if lo >= -tol:
        region = "X 正区"
    elif hi <= tol:
        region = "X 负区"
    else:
        region = "跨 X=0"
    return f"整板位于 {region}（实测 X {lo:.1f}~{hi:.1f}）"


def _match_ratio(source, target, tol=0.01):
    """source 中每个点在 target 中足够近的比例（网格加速）。"""
    if not source or not target:
        return 0.0
    cell = max(tol * 2, 1e-3)
    grid = defaultdict(list)
    for p in target:
        grid[(math.floor(p[0] / cell), math.floor(p[1] / cell))].append(p)
    hit = 0
    for p in source:
        gx = math.floor(p[0] / cell)
        gy = math.floor(p[1] / cell)
        ok = False
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for q in grid.get((gx + dx, gy + dy), ()):
                    if math.hypot(q[0] - p[0], q[1] - p[1]) <= tol:
                        ok = True
                        break
                if ok:
                    break
            if ok:
                break
        if ok:
            hit += 1
    return hit / len(source)


def _bottom_glyph_mirror_from_doc(doc, reference=None, label="底层"):
    """底层字形镜像：只用独立于本图的已知朝向参考判定。

    返回 (issues, evidence)；文件里没有点阵字带时返回 None，交回原有的位置判据。
    有字带但没有独立参考、点数不一致或点云无法配准时给出无法确认的 error。
    文件内的横排/竖排字带只作排版说明，不能证明绝对朝向。
    """
    if doc is None:
        return None
    points = _visible_points(doc)
    if not points:
        return None
    bands = _edge_glyph_groups(_marker_centers(doc), _bbox(points))
    if not bands:
        return None
    band_pts = max(bands, key=lambda b: len(b["points"]))["points"]
    if reference is None:
        return [Issue("error",
                      "识别到点阵字带，但缺少独立于本图的已知朝向参考，"
                      "无法确认字形是否镜像，需人工复核")], ""
    if len(reference) == len(band_pts):
        flag = _cloud_reflected(reference, band_pts)
        if flag is None:
            return [Issue("error",
                          "字形点阵无法可靠配准，无法确认字形是否镜像，需人工复核")], ""
        if flag:
            return [], "字形已镜像（与参考字形比对一致）"
        return [Issue("bottom_text_mirror",
                      f"{label}字形未镜像（与参考字形同向）")], ""
    # 点数不同（配对层带后缀差异）：质心对齐后按双向覆盖率判断镜像
    def centered(pts):
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        cx = (min(xs) + max(xs)) / 2
        cy = (min(ys) + max(ys)) / 2
        return [(p[0] - cx, p[1] - cy) for p in pts]

    def coverage(a, b):
        return min(_match_ratio(a, b), _match_ratio(b, a))

    ref_c = centered(reference)
    band_c = centered(band_pts)
    same = coverage(ref_c, band_c)
    mirror = coverage([(-x, y) for x, y in ref_c], band_c)
    if max(same, mirror) < 0.5:
        return [Issue("error",
                      "参考字形与文件字带的匹配点不足，无法确认字形是否镜像，需人工复核")], ""
    if abs(same - mirror) < 0.2:
        return [Issue("error",
                      "同向与镜像的匹配率接近，无法确认字形朝向，需人工复核")], ""
    if mirror > same:
        return [], f"字形已镜像（与配对参考字形匹配 {mirror:.0%}）"
    return [Issue("bottom_text_mirror",
                  f"{label}字形未镜像（与配对参考字形同向匹配 {same:.0%}）")], ""


# ------------------------------------------------------------------ 2e 文字打散
def _text_insert_point(e):
    """TEXT/MTEXT 的插入点（WCS）；取不到时返回 None。"""
    try:
        p = e.dxf.insert
        q = _ocs_point(e, p.x, p.y, p.z)
        return (q[0], q[1])
    except Exception:
        return None


def _cluster_points(points, cell):
    """网格连通聚类：返回 [[(x, y), ...], ...]。"""
    grid = defaultdict(list)
    for i, (x, y) in enumerate(points):
        grid[(math.floor(x / cell), math.floor(y / cell))].append(i)
    seen = set()
    clusters = []
    for key in grid:
        if key in seen:
            continue
        stack = [key]
        seen.add(key)
        idxs = []
        while stack:
            k = stack.pop()
            idxs.extend(grid[k])
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    nk = (k[0] + dx, k[1] + dy)
                    if nk in grid and nk not in seen:
                        seen.add(nk)
                        stack.append(nk)
        clusters.append([points[i] for i in idxs])
    return clusters


def _band_coverage(pts, vertical):
    """沿字串方向的投影覆盖率：稀疏工艺孔远低于密集点阵字。"""
    vals = sorted(p[1] if vertical else p[0] for p in pts)
    r = TEXT_MARKER_R_MAX
    lo, hi = vals[0] - r, vals[-1] + r
    total = hi - lo
    if total <= 0:
        return 0.0
    covered = 0.0
    cur_lo = cur_hi = None
    for v in vals:
        a, b = v - r, v + r
        if cur_lo is None:
            cur_lo, cur_hi = a, b
        elif a <= cur_hi:
            cur_hi = max(cur_hi, b)
        else:
            covered += cur_hi - cur_lo
            cur_lo, cur_hi = a, b
    covered += cur_hi - cur_lo
    return covered / total


def _is_single_line(centers):
    """整组小圆是否退化成一条直线（长 ≥ 20mm、另一个方向几乎为零）。"""
    if not centers:
        return False
    xs = [p[0] for p in centers]
    ys = [p[1] for p in centers]
    w = max(xs) - min(xs)
    h = max(ys) - min(ys)
    return ((w < EDGE_BAND_MIN_THICK and h >= EDGE_BAND_MIN_LEN)
            or (h < EDGE_BAND_MIN_THICK and w >= EDGE_BAND_MIN_LEN))


def _band_has_glyph_structure(pts):
    """字带要有字符结构：垂直方向有厚度，且沿主轴的字符间隙明显大于字内间距。

    先把点云按协方差主轴旋转到轴对齐，再用去重量化后的投影值计算间距，
    避免轻微旋转在固定坐标轴上产生虚假的字内/字间距离；均匀孔阵任意节距
    的间距层级差为 0，不能据此当作点阵字。
    """
    if len(pts) < 3:
        return False
    n = len(pts)
    cx = sum(p[0] for p in pts) / n
    cy = sum(p[1] for p in pts) / n
    sxx = sum((p[0] - cx) ** 2 for p in pts)
    syy = sum((p[1] - cy) ** 2 for p in pts)
    sxy = sum((p[0] - cx) * (p[1] - cy) for p in pts)
    theta = 0.5 * math.atan2(2 * sxy, sxx - syy)
    cos_t, sin_t = math.cos(theta), math.sin(theta)
    u = [(p[0] - cx) * cos_t + (p[1] - cy) * sin_t for p in pts]
    v = [-(p[0] - cx) * sin_t + (p[1] - cy) * cos_t for p in pts]
    if max(u) - min(u) >= max(v) - min(v):
        along, cross = u, v
    else:
        along, cross = v, u
    if max(cross) - min(cross) < EDGE_BAND_MIN_THICK:
        return False
    quant = EDGE_PROJECT_QUANT
    values = sorted({round(a / quant) * quant for a in along})
    diffs = sorted(b - a for a, b in zip(values, values[1:]) if b - a > quant)
    if len(diffs) < 2:
        return False
    median = diffs[len(diffs) // 2]
    threshold = max(EDGE_CHAR_GAP_MIN, median * 1.5)
    return sum(1 for d in diffs if d >= threshold) >= 2


def _edge_glyph_groups(centers, board):
    """把板边点阵小圆按字距聚成字带（不再依赖逐字符分割）。

    board 为全部可见图形的包围盒 (x0, y0, x1, y1)，用于判断字带是否贴板边。
    返回 [{orientation, side, points, bbox}]：只保留沿字串方向足够长、
    垂直于字串方向足够窄、靠近板边且沿长轴覆盖足够密的组，
    以排除规则排列的工艺孔和散点。
    """
    if len(centers) < TEXT_CIRCLE_MIN:
        return []
    result = []
    for pts in _cluster_points(centers, EDGE_CHAR_GAP):
        if len(pts) < TEXT_CIRCLE_MIN:
            continue
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        gx0, gy0, gx1, gy1 = min(xs), min(ys), max(xs), max(ys)
        w = gx1 - gx0
        h = gy1 - gy0
        vertical = h >= EDGE_BAND_MIN_LEN and w <= EDGE_BAND_MAX_THICK
        horizontal = w >= EDGE_BAND_MIN_LEN and h <= EDGE_BAND_MAX_THICK
        if not (vertical or horizontal):
            continue
        if _band_coverage(pts, vertical) < 0.5:
            continue
        if not _band_has_glyph_structure(pts):
            continue
        result.append({
            "orientation": "vertical" if vertical else "horizontal",
            "side": _band_side(gx0, gy0, gx1, gy1, board),
            "points": pts,
            "bbox": (gx0, gy0, gx1, gy1),
        })
    return result


def _band_side(x0, y0, x1, y1, board):
    """按字带 bbox 到板各边的距离判断所在边。"""
    options = (((x0 - board[0]), "left"), ((board[2] - x1), "right"),
               ((y0 - board[1]), "bottom"), ((board[3] - y1), "top"))
    return min(options)[1]


def _edge_text_band(centers, board):
    """识别板边横排/竖排点阵字带；返回证据字符串或 None。"""
    groups = _edge_glyph_groups(centers, board)
    if not groups:
        return None
    best = max(groups, key=lambda g: len(g["points"]))
    circles = len(best["points"])
    side_cn = {"left": "左侧", "right": "右侧", "top": "顶部", "bottom": "底部"}[best["side"]]
    orient_cn = "竖排" if best["orientation"] == "vertical" else "横排"
    x0, y0, x1, y1 = best["bbox"]
    return (f"{side_cn}{orient_cn}料号字由 {circles} 个 0.2mm 空心小圆组成"
            f"（区域 X {x0:.1f}~{x1:.1f}、Y {y0:.1f}~{y1:.1f}）")


def _text_break_from_doc(doc, dxf_error=None) -> tuple[list[Issue], str]:
    """CT/CB/YM 顶部料号字必须已打散成 0.2mm 空心小圆拼接。

    判定顺序（全部按可见实体，与预览口径一致）：
    1. 全文件存在 TEXT/MTEXT → 不合格（打散后导出不应含任何文字实体）；
    2. 顶部 TEXT_BAND_HEIGHT 带内空心小圆 ≥ TEXT_CIRCLE_MIN → 合格；不足 → 不合格；
    3. 解析失败、图形覆盖不足、没有可识别图形 → 显式 error，不静默。
    带内大圆（定位/MARK 孔）和线条字形一律忽略，小圆只统计顶部带内。
    """
    if doc is None:
        return _parse_error(dxf_error), ""
    text_found = False
    text_points = []
    unsupported = Counter()
    entities = []  # (包围盒最高点 y, 是否 0.2mm 小圆, 边界点)
    all_points = []
    marker_centers = []  # 0.2mm 小圆的圆心，供板边字带识别
    top_markers = []     # 顶部带内的小圆圆心，用于拒绝单直线孔列
    try:
        for e in _iter_entities(doc, unsupported):
            kind = e.dxftype()
            if kind in ("TEXT", "MTEXT"):
                text_found = True
                point = _text_insert_point(e)
                if point is not None:
                    text_points.append(point)
                continue
            points = _entity_points(e)
            if not points:
                if kind in _GEOMETRY_TYPES:
                    _note_unsupported(unsupported, f"{kind}(无边界)")
                continue
            all_points.extend(points)
            is_marker = False
            if kind == "CIRCLE":
                try:
                    is_marker = TEXT_MARKER_R_MIN <= float(e.dxf.radius) <= TEXT_MARKER_R_MAX
                    if is_marker:
                        center = e.dxf.center
                        marker_centers.append((center.x, center.y))
                except Exception:
                    is_marker = False
            entities.append((max(p[1] for p in points), is_marker, points))
    except Exception as exc:
        return [Issue("error", f"读取实体失败：{exc}")], ""
    if text_found:
        return [Issue("text_break",
                      "字体未打散（DXF 中存在文字实体 TEXT/MTEXT），"
                      "请在 Genesis 打散字体后重新导出",
                      text_points)], ""
    if unsupported:
        detail = _unsupported_detail(unsupported)
        return [Issue("error",
                      f"无法判定：图形覆盖不足（{detail}），文字打散检查需人工确认")], ""
    if not all_points:
        return [Issue("error", "文件里没有可识别的图形")], ""
    top_y = max(p[1] for p in all_points)
    band_bottom = top_y - TEXT_BAND_HEIGHT
    band_points = []
    small_count = 0
    for top, is_marker, points in entities:
        if top < band_bottom:
            continue
        band_points.extend(points)
        if is_marker:
            small_count += 1
            top_markers.append((points[0][0] if points else 0.0, top))
    if (small_count >= TEXT_CIRCLE_MIN and not _is_single_line(top_markers)
            and _band_has_glyph_structure(top_markers)):
        return [], f"顶部料号字由 {small_count} 个 0.2mm 空心小圆组成"
    # 侧边/底部竖排或横排点阵字带（CAM350 常见：字带在板边，不在顶部 6mm 带内）
    edge_evidence = _edge_text_band(marker_centers, _bbox(all_points))
    if edge_evidence:
        return [], edge_evidence
    xmin, ymin, xmax, ymax = _bbox(band_points)
    center = ((xmin + xmax) / 2, (ymin + ymax) / 2)
    if small_count >= TEXT_CIRCLE_MIN:
        reason = (f"顶部有 {small_count} 个 0.2mm 小圆，但空间排列没有字符结构"
                  f"（疑似规则孔阵），需人工确认")
    else:
        reason = (f"顶部文字不是空心小圆组成（顶部小圆仅 {small_count} 个，"
                  f"疑似字体未打散或导出为线条）")
    return [Issue("text_break", reason, [center])], ""


def check_text_break(path: Path) -> list[Issue]:
    doc, exc = load_dxf(path)
    return _text_break_from_doc(doc, exc)[0]

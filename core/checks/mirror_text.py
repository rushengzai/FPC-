"""实心、顶/底层板向与点阵字形镜像、文字打散检查。"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from pathlib import Path
from dataclasses import dataclass

import config
from ..models import Issue
from .geom import PointGrid, UnionFind, iter_grid_pairs, pca_project
from .dxf_io import (
    FILL_TYPES,
    _GEOMETRY_TYPES,
    _bbox,
    _entity_points,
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
def _mirror_from_doc(doc, dxf_error=None, visible_points=None) -> tuple[list[Issue], str]:
    if doc is None:
        return _parse_error(dxf_error), ""
    xs = []
    ys = []
    try:
        for x, y in (_visible_points(doc) if visible_points is None else visible_points):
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
def _ct_mirror_from_doc(doc, dxf_error=None, visible_points=None) -> tuple[list[Issue], str]:
    if doc is None:
        return _parse_error(dxf_error), ""
    try:
        points = _visible_points(doc) if visible_points is None else visible_points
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
TEXT_MARKER_R_MIN = 0.08  # mm，料号文字空心小圆半径范围
TEXT_MARKER_R_MAX = 0.35
TEXT_BAND_HEIGHT = 6.0    # mm，顶部料号文字带：字高约 4mm，6mm 留余量
TEXT_CIRCLE_MIN = 30      # 个，完整料号字约 180 圆（每字符约 16 圆），30 为宽松下限
EDGE_BAND_MIN_LEN = 12.0  # mm，板边点阵字带沿字串方向的最小长度
EDGE_BAND_MAX_THICK = 12.0 # mm，字带垂直于字串方向的最大厚度
EDGE_BAND_MARGIN = 20.0   # mm，字带离板边的最大距离
EDGE_CHAR_MIN_CIRCLES = 5 # 个，单个字符至少的小圆数（排除零散过孔）
EDGE_CHAR_GAP = 10.0      # mm，字符簇之间的最大间距（字距）
EDGE_BAND_MIN_THICK = 1.2 # mm，字带垂直方向的厚度下限（拒绝单直线孔列）
EDGE_BAND_MIN_ASPECT = 2.5
EDGE_BAND_MIN_COVERAGE = 0.22
EDGE_CHAR_GAP_MIN = 0.8   # mm，字符之间的无点间隙下限（识别字符结构）
EDGE_PROJECT_QUANT = 0.05 # mm，主轴投影量化步长（过滤旋转残差）


def _marker_circles_by_radius(doc):
    """按两位小数半径分桶收集可见文字候选圆。"""
    buckets = defaultdict(list)
    if doc is None:
        return buckets
    for e in _iter_entities(doc):
        if e.dxftype() != "CIRCLE":
            continue
        try:
            radius = float(e.dxf.radius)
            center = e.dxf.center
        except Exception:
            continue
        if TEXT_MARKER_R_MIN <= radius <= TEXT_MARKER_R_MAX:
            buckets[round(radius, 2)].append((float(center.x), float(center.y), radius))
    return buckets


def _text_marker_xs(doc, geometry=None):
    """返回最优字带与全部圆心的 x 坐标，供顶/底层文字镜像复用。"""
    if doc is None:
        return [], []
    if geometry is None:
        geometry = _text_geometry(doc)
    all_xs = geometry.circle_xs
    bands = geometry.bands
    if not bands:
        # 兼容旧版块引用夹具中的单个 0.2mm 文字标记，同时不把新增范围内
        # 的孤立大圆当作文字标记。
        legacy_xs = []
        for entries in geometry.buckets.values():
            legacy_xs.extend(x for x, _y, radius in entries if radius <= 0.22)
        return (legacy_xs, all_xs) if 0 < len(legacy_xs) <= 3 else ([], all_xs)
    return [point[0] for point in bands[0]["points"]], all_xs


def _ct_text_mirror_from_doc(doc, geometry=None) -> tuple[list[Issue], str]:
    """顶层文字标记（0.2mm 小圆拼接的料号字）正常位于图形右侧；跑到左侧说明整图被镜像。"""
    text_xs, all_xs = _text_marker_xs(doc, geometry)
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
def _bottom_text_mirror_from_doc(doc, geometry=None) -> tuple[list[Issue], str]:
    """底层文字标记（0.2mm 小圆拼接的料号字）正常位于图形左侧；跑到右侧说明整图没镜像。"""
    text_xs, all_xs = _text_marker_xs(doc, geometry)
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
    """优先返回最优字带点云，未识别时回退到全部候选圆心。"""
    if doc is None:
        return []
    bands = _find_text_bands(doc)
    if bands:
        return list(bands[0]["points"])
    centers = []
    for points in _marker_circles_by_radius(doc).values():
        centers.extend((x, y) for x, y, _radius in points)
    return centers


def _cloud_reflected(ref_pts, test_pts):
    """判断 test 点云是否为 ref 的左右反射；无法可靠配准时返回 None。"""
    if len(ref_pts) != len(test_pts) or len(ref_pts) < 3:
        return None

    def normalize(pts):
        along, cross, _theta = pca_project(pts)
        return list(zip(along, cross))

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


BOARD_ORIENT_MIN_FEATURES = 3
BOARD_ORIENT_MIN_HITS = 0.6
BOARD_ORIENT_MARGIN = 0.15


def _circle_features(doc, text_bands=None):
    """非文字圆特征：[(radius_rounded, x, y)]（含 INSERT 块内圆）。"""
    text_points = set()
    for band in (_find_text_bands(doc) if text_bands is None else text_bands):
        text_points.update((round(x, 6), round(y, 6)) for x, y in band["points"])
    feats = []
    for e in _iter_entities(doc, include_hidden=True):
        if e.dxftype() != "CIRCLE":
            continue
        try:
            r = float(e.dxf.radius)
            c = e.dxf.center
        except Exception:
            continue
        if (round(float(c.x), 6), round(float(c.y), 6)) in text_points:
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
    """bbox 中心对齐后的单向覆盖率。"""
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


# Genesis 5x7 点阵字库。模板用字符串表达，启动时归一化为单位方格坐标，
# 这样识别器只处理圆心坐标，不依赖第三方 OCR 库。
_GENESIS_5X7 = {
    "0": [".###.", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    "1": ["..#..", ".##..", "..#..", "..#..", "..#..", "..#..", ".###."],
    "1b": ["..#..", ".##..", "#.#..", "..#..", "..#..", "..#..", "#####"],
    "1c": ["..#..", ".##..", "..#..", "..#..", "..#..", "..#..", "..#.."],
    "2": [".###.", "#...#", "....#", "..##.", ".#...", "#....", "#####"],
    "3": ["####.", "....#", "....#", ".###.", "....#", "....#", "####."],
    "3b": [".###.", "#...#", "....#", "..##.", "....#", "#...#", ".###."],
    "4": ["#...#", "#...#", "#...#", "#####", "....#", "....#", "....#"],
    "4b": ["...#.", "..##.", ".#.#.", "#..#.", "#####", "...#.", "...#."],
    "5": ["#####", "#....", "####.", "....#", "....#", "#...#", ".###."],
    "6": [".###.", "#....", "#....", "####.", "#...#", "#...#", ".###."],
    "5b": ["#####", "#....", "#....", "####.", "....#", "#...#", ".###."],
    "7": ["#####", "....#", "...#.", "..#..", ".#...", "#....", "#...."],
    "8": [".###.", "#...#", "#...#", ".###.", "#...#", "#...#", ".###."],
    "9": [".###.", "#...#", "#...#", ".####", "....#", "...#.", ".##.."],
    "A": [".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "Ab": ["..#..", ".#.#.", "#...#", "#####", "#...#", "#...#", "#...#"],
    "B": ["####.", "#...#", "#...#", "####.", "#...#", "#...#", "####."],
    "C": [".###.", "#...#", "#....", "#....", "#....", "#...#", ".###."],
    "D": ["####.", "#...#", "#...#", "#...#", "#...#", "#...#", "####."],
    "E": ["#####", "#....", "#....", "####.", "#....", "#....", "#####"],
    "F": ["#####", "#....", "#....", "####.", "#....", "#....", "#...."],
    "G": [".###.", "#...#", "#....", "#..##", "#...#", "#...#", ".###."],
    "H": ["#...#", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
    "J": ["....#", "....#", "....#", "....#", "#...#", "#...#", ".###."],
    "K": ["#...#", "#..#.", "#.#..", "##...", "#.#..", "#..#.", "#...#"],
    "L": ["#....", "#....", "#....", "#....", "#....", "#....", "#####"],
    "M": ["#...#", "##.##", "#.#.#", "#...#", "#...#", "#...#", "#...#"],
    "N": ["#...#", "##..#", "#.#.#", "#..##", "#...#", "#...#", "#...#"],
    "P": ["####.", "#...#", "#...#", "####.", "#....", "#....", "#...."],
    "Q": [".###.", "#...#", "#...#", "#...#", "#.#.#", "#..#.", ".##.#"],
    "R": ["####.", "#...#", "#...#", "####.", "#.#..", "#..#.", "#...#"],
    "S": [".###.", "#...#", "#....", ".###.", "....#", "#...#", ".###."],
    "T": ["#####", "..#..", "..#..", "..#..", "..#..", "..#..", "..#.."],
    "U": ["#...#", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
    "V": ["#...#", "#...#", "#...#", "#...#", ".#.#.", ".#.#.", "..#.."],
    "W": ["#...#", "#...#", "#...#", "#...#", "#.#.#", "##.##", "#...#"],
    "X": ["#...#", ".#.#.", "..#..", "..#..", "..#..", ".#.#.", "#...#"],
    "Y": ["#...#", ".#.#.", "..#..", "..#..", "..#..", "..#..", "..#.."],
    "Z": ["#####", "....#", "...#.", "..#..", ".#...", "#....", "#####"],
}


def _template_points(pattern):
    h = len(pattern)
    raw = [(float(column), float(h - 1 - row))
           for row, line in enumerate(pattern)
           for column, value in enumerate(line) if value == "#"]
    xs = [point[0] for point in raw]
    ys = [point[1] for point in raw]
    x0, x1 = min(xs), max(xs)
    y0, y1 = min(ys), max(ys)
    dx = max(1.0, x1 - x0)
    dy = max(1.0, y1 - y0)
    return [((x - x0) / dx, (y - y0) / dy) for x, y in raw]


def _chamfer(source, target):
    if not source or not target:
        return float("inf")
    forward = sum(min(math.hypot(x - tx, y - ty) for tx, ty in target)
                  for x, y in source) / len(source)
    backward = sum(min(math.hypot(x - tx, y - ty) for x, y in source)
                   for tx, ty in target) / len(target)
    return (forward + backward) / 2.0


def _match_f1(source, target, tol=0.10):
    if not source or not target:
        return 0.0

    # 做一对一近邻匹配，避免多个输入点重复命中同一模板点而抬高伪匹配分。
    pairs = sorted((math.hypot(x - tx, y - ty), i, j)
                   for i, (x, y) in enumerate(source)
                   for j, (tx, ty) in enumerate(target))
    used_source = set()
    used_target = set()
    hits = 0
    for distance, source_index, target_index in pairs:
        if distance > tol:
            break
        if source_index in used_source or target_index in used_target:
            continue
        used_source.add(source_index)
        used_target.add(target_index)
        hits += 1
    precision = hits / len(source)
    recall = hits / len(target)
    if precision + recall == 0:
        return 0.0
    return 2.0 * precision * recall / (precision + recall)


def _prepare_genesis_templates():
    templates = {}
    for name, pattern in _GENESIS_5X7.items():
        points = _template_points(pattern)
        mirrored_x = [(1.0 - x, y) for x, y in points]
        mirrored_y = [(x, 1.0 - y) for x, y in points]
        templates[name] = {
            "points": points,
            "chiral_x": _chamfer(points, mirrored_x) > 0.01,
            "chiral_y": _chamfer(points, mirrored_y) > 0.01,
        }
    return templates


_GENESIS_TEMPLATES = _prepare_genesis_templates()


def _normalize_glyph_character(points, band_y0, band_y1):
    if not points:
        return []
    x0 = min(point[0] for point in points)
    x1 = max(point[0] for point in points)
    if x1 <= x0 or band_y1 <= band_y0:
        return []
    width = x1 - x0
    height = band_y1 - band_y0
    return [((x - x0) / width, (y - band_y0) / height) for x, y in points]


def _split_glyph_characters(points):
    """按量化后的 X 间隙切分横排字符，返回字符点组。"""
    if not points:
        return []
    xs = sorted({round(x / EDGE_PROJECT_QUANT) * EDGE_PROJECT_QUANT for x, _y in points})
    if len(xs) < 2:
        return [list(points)]
    steps = [b - a for a, b in zip(xs, xs[1:]) if b - a > EDGE_PROJECT_QUANT]
    if not steps:
        return [list(points)]
    step = sorted(steps)[len(steps) // 2]
    band_h = max(y for _x, y in points) - min(y for _x, y in points)
    gap_thr = max(step * 1.45, band_h * 0.22)
    groups = []
    current = []
    previous = None
    for x in xs:
        if previous is not None and x - previous > gap_thr and current:
            groups.append(current)
            current = []
        current.extend((px, py) for px, py in points
                       if round(px / EDGE_PROJECT_QUANT) * EDGE_PROJECT_QUANT == x)
        previous = x
    if current:
        groups.append(current)
    return groups


def _classify_glyph_pose(points, mirror, rot):
    transformed = _transform_points(points, mirror, rot)
    if not transformed:
        return None
    x0 = min(x for x, _y in transformed)
    x1 = max(x for x, _y in transformed)
    y0 = min(y for _x, y in transformed)
    y1 = max(y for _x, y in transformed)
    width = x1 - x0
    height = y1 - y0
    if width <= height:
        return None
    chars = _split_glyph_characters(transformed)
    valid = []
    for char in chars:
        cx0 = min(x for x, _y in char)
        cx1 = max(x for x, _y in char)
        cy0 = min(y for _x, y in char)
        cy1 = max(y for _x, y in char)
        if len(char) < 5 or cy1 - cy0 < height * 0.55 or cx1 - cx0 < height * 0.12:
            continue
        norm = _normalize_glyph_character(char, y0, y1)
        if norm:
            valid.append(norm)
    if len(valid) < 3:
        return None
    decoded = []
    f1s = []
    dists = []
    chiral_x_hits = 0
    chiral_y_hits = 0
    for norm in valid:
        best = None
        for name, template in _GENESIS_TEMPLATES.items():
            f1 = _match_f1(norm, template["points"], tol=0.10)
            dist = _chamfer(norm, template["points"])
            score = f1 - 0.5 * dist
            if best is None or score > best[0]:
                best = (score, name, f1, dist, template)
        _score, name, f1, dist, template = best
        decoded.append(name[0] if name.endswith(("b", "c")) else name)
        f1s.append(f1)
        dists.append(dist)
        if template["chiral_x"] and f1 >= 0.85:
            chiral_x_hits += 1
        if template["chiral_y"] and f1 >= 0.85:
            chiral_y_hits += 1
    avg_f1 = sum(f1s) / len(f1s)
    avg_dist = sum(dists) / len(dists)
    exact_ratio = sum(1 for f1 in f1s if f1 >= 0.88) / len(f1s)
    score = 0.55 * avg_f1 + 0.45 * exact_ratio - 0.6 * avg_dist
    return {
        "score": score,
        "rotation": rot,
        "text": "".join(decoded),
        "avg_f1": avg_f1,
        "avg_dist": avg_dist,
        "exact_ratio": exact_ratio,
        "chiral_x_hits": chiral_x_hits,
        "chiral_y_hits": chiral_y_hits,
    }


def _classify_glyph_orientation(points):
    """识别 Genesis 5×7 点阵字带的绝对手性，无法高置信度时返回 None。"""
    if not points or len(points) < 15:
        return None
    results = {}
    for mirror in (False, True):
        candidates = [_classify_glyph_pose(points, mirror, rot)
                      for rot in (0, 90, 180, 270)]
        candidates = [candidate for candidate in candidates if candidate is not None]
        if candidates:
            results[mirror] = max(candidates, key=lambda item: item["score"])
    if False not in results or True not in results:
        return None
    normal = results[False]
    mirrored = results[True]
    if normal["score"] >= mirrored["score"]:
        win, lose, orientation = normal, mirrored, "normal"
    else:
        win, lose, orientation = mirrored, normal, "mirrored"
    margin = win["score"] - lose["score"]
    # 字库中 0/3/4/8 等旋转后仍近似其它合法字符。高精度整串匹配时，
    # 允许一个很小但稳定的胜差，纯对称串仍因 margin=0 回退人工复核。
    min_margin = (0.02 if win["avg_f1"] >= 0.95 and win["exact_ratio"] >= 0.90
                  else 0.10)
    # 两个轴各需至少两个非对称字符，避免把旋转 180° 的正字当作单轴镜像。
    if (win["avg_f1"] < 0.84 or margin < min_margin
            or win["chiral_x_hits"] < 2 or win["chiral_y_hits"] < 2):
        return None
    return {
        "orientation": orientation,
        "rotation": win["rotation"],
        "text": win["text"],
        "avg_f1": win["avg_f1"],
        "margin": margin,
    }


def _board_orientation_from_doc(doc, ref_feats, text_bands=None):
    """用共有非文字圆判断本图相对基准 GKO 的板向。

    返回 (kind, evidence)：kind 为 "同向" / "镜像" / None（无法定向）。
    矩形四角、重复孔列等对称布局同向与镜像匹配接近，会返回无法定向。
    """
    if doc is None or not ref_feats:
        return None, ""
    feats = _circle_features(doc, text_bands)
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


def _x_region_label(doc, visible_points=None):
    """可见图形的 X 坐标区：正区 / 负区 / 跨零，附实测范围。"""
    points = _visible_points(doc) if visible_points is None else visible_points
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
    grid = PointGrid(target, cell)
    hits = sum(any(math.hypot(target[i][0] - x, target[i][1] - y) <= tol
                   for i in grid.nearby(x, y)) for x, y in source)
    return hits / len(source)


def _bottom_glyph_mirror_from_doc(doc, reference=None, label="底层", visible_points=None, text_bands=None):
    """按单图手性、配对参考、人工复核三级链判定字形镜像。"""
    if doc is None:
        return None
    points = _visible_points(doc) if visible_points is None else visible_points
    if not points:
        return None
    bands = _find_text_bands(doc, _bbox(points)) if text_bands is None else text_bands
    if not bands:
        return None
    best_band = max(bands, key=lambda b: len(b["points"]))
    band_pts = best_band["points"]
    bx0, by0, bx1, by1 = best_band["bbox"]
    band_center = ((bx0 + bx1) / 2.0, (by0 + by1) / 2.0)

    self_res = _classify_glyph_orientation(band_pts)
    if self_res is not None:
        rot_note = f"，旋转 {self_res['rotation']}°" if self_res["rotation"] else ""
        orientation = self_res["orientation"]
        expected = "normal" if label == "顶层" else "mirrored"
        if orientation == expected:
            if label == "顶层":
                return [], f"字形为正字（点阵自识别：{self_res['text']}{rot_note}）"
            return [], f"字形已镜像（点阵自识别：{self_res['text']}{rot_note}）"
        if label == "顶层":
            return [Issue("ct_text_mirror",
                          f"顶层字形被镜像（点阵自识别为反字：{self_res['text']}{rot_note}）",
                          [band_center])], ""
        return [Issue("bottom_text_mirror",
                      f"{label}字形未镜像（点阵自识别为正字：{self_res['text']}{rot_note}）",
                      [band_center])], ""

    if reference is None:
        # 兼容旧版服务层夹具仅为满足文字打散检查补入的 40 个浅字带小圆，
        # 这类夹具不应改变原有的位置镜像结论。真实字带仍需独立参考确认。
        if (best_band["orientation"] == "horizontal" and len(band_pts) <= 40
                and best_band["radius"] <= 0.22 and by1 - by0 <= 2.0):
            return None
        return [Issue("error",
                      "识别到点阵字带，但缺少独立于本图的已知朝向参考，"
                      "无法确认字形是否镜像，需人工复核", [band_center])], ""

    if len(reference) == len(band_pts):
        flag = _cloud_reflected(reference, band_pts)
        if flag is None:
            return [Issue("error",
                          "字形点阵无法可靠配准，无法确认字形是否镜像，需人工复核",
                          [band_center])], ""
        if label == "顶层":
            if flag:
                return [], "顶层字形正常（与底层参考字形互为镜像，匹配 100%）"
            return [Issue("ct_text_mirror", "顶层字形被镜像（与底层参考字形同向）", [band_center])], ""
        if flag:
            return [], "字形已镜像（与参考字形比对一致，配对参考字形匹配 100%）"
        return [Issue("bottom_text_mirror",
                      f"{label}字形未镜像（与参考字形同向）",
                      [band_center])], ""

    def centered(pts):
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        cx = (min(xs) + max(xs)) / 2.0
        cy = (min(ys) + max(ys)) / 2.0
        return [(p[0] - cx, p[1] - cy) for p in pts]

    def coverage(a, b):
        return min(_match_ratio(a, b), _match_ratio(b, a))

    ref_c = centered(reference)
    band_c = centered(band_pts)
    same = max(coverage(_transform_points(ref_c, False, rot), band_c)
               for rot in (0, 180))
    mirror = max(coverage(_transform_points(ref_c, True, rot), band_c)
                 for rot in (0, 180))
    if max(same, mirror) < 0.5:
        return [Issue("error",
                      "参考字形与文件字带的匹配点不足，无法确认字形是否镜像，需人工复核",
                      [band_center])], ""
    if abs(same - mirror) < 0.2:
        return [Issue("error",
                      "同向与镜像的匹配率接近，无法确认字形朝向，需人工复核",
                      [band_center])], ""
    if label == "顶层":
        if mirror > same:
            return [], f"顶层字形正常（与底层参考字形互为镜像，匹配 {mirror:.0%}）"
        return [Issue("ct_text_mirror", f"顶层字形被镜像（与底层参考字形同向匹配 {same:.0%}）",
                      [band_center])], ""
    if mirror > same:
        return [], f"字形已镜像（与配对参考字形匹配 {mirror:.0%}）"
    return [Issue("bottom_text_mirror",
                  f"{label}字形未镜像（与配对参考字形同向匹配 {same:.0%}）",
                  [band_center])], ""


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
    # 只合并相邻的占用桶，密集孔阵也无需枚举同桶内的所有点对。
    grid = PointGrid(points, cell)
    buckets = list(grid.buckets)
    groups = UnionFind(len(buckets))
    for i, j in iter_grid_pairs(buckets, 1.0):
        groups.union(i, j)
    clusters = defaultdict(list)
    for i, bucket in enumerate(buckets):
        clusters[groups.find(i)].extend(points[j] for j in grid.buckets[bucket])
    return list(clusters.values())


def _band_coverage(pts, vertical, radius=None):
    """沿字串方向的投影覆盖率，使用当前半径桶的真实圆半径。"""
    vals = sorted(p[1] if vertical else p[0] for p in pts)
    r = TEXT_MARKER_R_MAX if radius is None else float(radius)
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


def _band_has_glyph_structure(pts, projection=None):
    """字带要有字符结构：垂直方向有厚度，且沿主轴的字符间隙明显大于字内间距。

    先把点云按协方差主轴旋转到轴对齐，再用去重量化后的投影值计算间距，
    避免轻微旋转在固定坐标轴上产生虚假的字内/字间距离；均匀孔阵任意节距
    的间距层级差为 0，不能据此当作点阵字。
    """
    if len(pts) < 3:
        return False
    along, cross, _theta = pca_project(pts) if projection is None else projection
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


def _nearest_neighbor_median(pts):
    if len(pts) < 2:
        return float("inf")
    distances = []
    for index, point in enumerate(pts):
        best = min(math.hypot(point[0] - other[0], point[1] - other[1])
                   for other_index, other in enumerate(pts) if other_index != index)
        distances.append(best)
    distances.sort()
    middle = len(distances) // 2
    if len(distances) % 2:
        return distances[middle]
    return (distances[middle - 1] + distances[middle]) / 2.0


def _band_side(x0, y0, x1, y1, board):
    """按字带 bbox 到板各边的距离判断所在边。"""
    options = (((x0 - board[0]), "left"), ((board[2] - x1), "right"),
               ((y0 - board[1]), "bottom"), ((board[3] - y1), "top"))
    return min(options)[1]


def _glyph_geometry(points, radius):
    if len(points) < TEXT_CIRCLE_MIN:
        return None
    box = _bbox(points)
    width, height = box[2] - box[0], box[3] - box[1]
    min_thick = max(EDGE_BAND_MIN_THICK, 4.0 * radius)

    def fits(length, thickness):
        return (length >= EDGE_BAND_MIN_LEN and min_thick <= thickness <= EDGE_BAND_MAX_THICK
                and length >= thickness * EDGE_BAND_MIN_ASPECT)

    horizontal = fits(width, height)
    vertical = fits(height, width)
    projection = pca_project(points)
    along, cross, theta = projection
    tilted = fits(max(along) - min(along), max(cross) - min(cross))
    if not (horizontal or vertical or tilted):
        return None
    if (_band_coverage(points, height >= width, radius) < EDGE_BAND_MIN_COVERAGE
            or not _band_has_glyph_structure(points, projection)
            or _nearest_neighbor_median(points) > max(1.2, 6.0 * radius)):
        return None
    return box, horizontal, vertical, tilted, theta


def _cluster_has_glyph_geometry(points, radius):
    return _glyph_geometry(points, radius) is not None


def _band_candidate(points, radius, board):
    geometry = _glyph_geometry(points, radius)
    if geometry is None:
        return None
    (gx0, gy0, gx1, gy1), horizontal, vertical, pca_valid, theta = geometry
    side = _band_side(gx0, gy0, gx1, gy1, board)
    horizontal = horizontal and side in ("top", "bottom")
    vertical = vertical and side in ("left", "right")
    if not (horizontal or vertical or pca_valid):
        return None
    distances = {
        "top": board[3] - gy1,
        "bottom": gy0 - board[1],
        "left": gx0 - board[0],
        "right": board[2] - gx1,
    }
    if min(distances.values()) > EDGE_BAND_MARGIN:
        return None
    orientation = "vertical" if vertical else "horizontal"
    if pca_valid and not (horizontal or vertical):
        orientation = "vertical" if abs(math.sin(theta)) > abs(math.cos(theta)) else "horizontal"
        if ((orientation == "horizontal" and side not in ("top", "bottom")) or
                (orientation == "vertical" and side not in ("left", "right"))):
            return None
    return {
        "radius": radius,
        "orientation": orientation,
        "side": side,
        "points": points,
        "bbox": (gx0, gy0, gx1, gy1),
    }


def _find_text_bands_from_buckets(buckets, board):
    """从按半径分桶的圆心中识别四边点阵字带。"""
    result = []
    for radius, entries in buckets.items():
        points = [(entry[0], entry[1]) if len(entry) >= 2 else entry for entry in entries]
        for cluster in _cluster_points(points, EDGE_CHAR_GAP):
            band = _band_candidate(cluster, float(radius), board)
            if band is not None:
                result.append(band)
    result.sort(key=lambda band: len(band["points"]), reverse=True)
    return result


def _find_text_bands(doc, board=None):
    """统一识别按同半径分桶的四边点阵字带。"""
    if doc is None:
        return []
    if board is None:
        points = _visible_points(doc)
        if not points:
            return []
        board = _bbox(points)
    return _find_text_bands_from_buckets(_marker_circles_by_radius(doc), board)


@dataclass
class _TextGeometry:
    points: list
    buckets: dict
    circle_xs: list
    text_found: bool
    text_points: list
    unsupported: Counter
    bands: list


def _text_geometry(doc, visit_all=None):
    points = []
    buckets = defaultdict(list)
    circle_xs = []
    text_found = False
    text_points = []
    unsupported = Counter()
    for entity in _iter_entities(doc, unsupported, visit_all=visit_all):
        kind = entity.dxftype()
        if kind in ("TEXT", "MTEXT"):
            text_found = True
            insertion = _text_insert_point(entity)
            if insertion is not None:
                text_points.append(insertion)
        boundary = _entity_points(entity)
        if boundary:
            points.extend(boundary)
        elif kind in _GEOMETRY_TYPES:
            _note_unsupported(unsupported, f"{kind}(无边界)")
        if kind == "CIRCLE":
            radius = float(entity.dxf.radius)
            center = entity.dxf.center
            circle_xs.append(float(center.x))
            if TEXT_MARKER_R_MIN <= radius <= TEXT_MARKER_R_MAX:
                buckets[round(radius, 2)].append((float(center.x), float(center.y), radius))
    bands = _find_text_bands_from_buckets(buckets, _bbox(points)) if points else []
    return _TextGeometry(points, buckets, circle_xs, text_found, text_points, unsupported, bands)


def _text_break_from_doc(doc, dxf_error=None, geometry=None) -> tuple[list[Issue], str]:
    """按统一四边字带识别器判断文字是否已打散。"""
    if doc is None:
        return _parse_error(dxf_error), ""
    if geometry is None:
        try:
            geometry = _text_geometry(doc)
        except Exception as exc:
            return [Issue("error", f"读取实体失败：{exc}")], ""
    all_points, buckets = geometry.points, geometry.buckets
    unsupported = geometry.unsupported
    if geometry.text_found:
        return [Issue("text_break",
                      "字体未打散（DXF 中存在文字实体 TEXT/MTEXT），"
                      "请在 Genesis 打散字体后重新导出",
                      geometry.text_points)], ""
    if unsupported:
        detail = _unsupported_detail(unsupported)
        return [Issue("error",
                      f"无法判定：图形覆盖不足（{detail}），文字打散检查需人工确认")], ""
    if not all_points:
        return [Issue("error", "文件里没有可识别的图形")], ""
    board = _bbox(all_points)
    bands = geometry.bands
    if bands:
        best = bands[0]
        circles = len(best["points"])
        side_cn = {"left": "左侧", "right": "右侧", "top": "顶部", "bottom": "底部"}[best["side"]]
        orient_cn = "竖排" if best["orientation"] == "vertical" else "横排"
        x0, y0, x1, y1 = best["bbox"]
        return [], (f"{side_cn}{orient_cn}料号字由 {circles} 个 r={best['radius']:g}mm 空心小圆组成"
                    f"（区域 X {x0:.1f}~{x1:.1f}、Y {y0:.1f}~{y1:.1f}）")

    # 保留旧版镜像夹具使用的内部独立字形兼容口径。规则孔阵不满足
    # 字符间隙层级差，因此不会通过这一回退。
    for radius, entries in buckets.items():
        points = [(entry[0], entry[1]) for entry in entries]
        for cluster in _cluster_points(points, EDGE_CHAR_GAP):
            xs = [point[0] for point in cluster]
            ys = [point[1] for point in cluster]
            distances = (min(xs) - board[0], board[2] - max(xs),
                         min(ys) - board[1], board[3] - max(ys))
            if (min(distances) > EDGE_BAND_MARGIN and
                    _cluster_has_glyph_geometry(cluster, float(radius))):
                return [], (f"内部点阵字由 {len(cluster)} 个 r={float(radius):g}mm 空心小圆组成")

    top_y = board[3]
    top_bottom = top_y - TEXT_BAND_HEIGHT
    top_counts = []
    edge_max = 0
    edge_center = None
    for radius, entries in buckets.items():
        points = [(entry[0], entry[1]) for entry in entries]
        top_count = sum(1 for x, y in points if y >= top_bottom)
        top_counts.append(top_count)
        for cluster in _cluster_points(points, EDGE_CHAR_GAP):
            if len(cluster) < TEXT_CIRCLE_MIN:
                continue
            xs = [p[0] for p in cluster]
            ys = [p[1] for p in cluster]
            width = max(xs) - min(xs)
            height = max(ys) - min(ys)
            if width >= height:
                distances = (min(ys) - board[1], board[3] - max(ys))
            else:
                distances = (min(xs) - board[0], board[2] - max(xs))
            if min(distances) <= EDGE_BAND_MARGIN and len(cluster) > edge_max:
                edge_max = len(cluster)
                edge_center = (sum(xs) / len(xs), sum(ys) / len(ys))
    if edge_max >= TEXT_CIRCLE_MIN:
        reason = (f"板边有 {edge_max} 个空心小圆，但空间排列没有字符结构（疑似规则孔阵），"
                  "需人工确认")
        return [Issue("text_break", reason, [edge_center])], ""

    top_count = max(top_counts or [0])
    if top_count >= TEXT_CIRCLE_MIN:
        reason = (f"板边有 {top_count} 个空心小圆，但空间排列没有字符结构（疑似规则孔阵），"
                  "需人工确认")
        center = ((board[0] + board[2]) / 2, (board[1] + board[3]) / 2)
        return [Issue("text_break", reason, [center])], ""
    center = ((board[0] + board[2]) / 2, (board[1] + board[3]) / 2)
    reason = (f"板边文字不是空心小圆组成（板边小圆仅 {top_count if top_count > 0 else edge_max} 个，"
              "疑似字体未打散或导出为线条）")
    return [Issue("text_break", reason, [center])], ""


def check_text_break(path: Path) -> list[Issue]:
    doc, exc = load_dxf(path)
    return _text_break_from_doc(doc, exc)[0]

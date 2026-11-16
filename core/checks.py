from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

import config
from .models import Issue

FILL_TYPES = config.FILL_TYPES
RATIO_RE = re.compile(r"X\+([\d.]+)Y\+([\d.]+)", re.IGNORECASE)


# ------------------------------------------------------------------ 工具
def _iter_entities(doc):
    for e in doc.modelspace():
        yield e
    for block in doc.blocks:
        if block.name.startswith("*"):
            continue
        for e in block:
            yield e


def _entity_points(e):
    t = e.dxftype()
    try:
        if t == "LWPOLYLINE":
            return [(p[0], p[1]) for p in e.get_points()]
        if t == "POLYLINE":
            return [(v.dxf.location.x, v.dxf.location.y) for v in e.vertices]
        if t == "LINE":
            return [(e.dxf.start.x, e.dxf.start.y), (e.dxf.end.x, e.dxf.end.y)]
        if t in ("CIRCLE", "ARC"):
            c = e.dxf.center
            return [(c.x, c.y)]
        if t == "SPLINE":
            return [(p[0], p[1]) for p in e.control_points]
    except Exception:
        pass
    return []


def _bbox(points):
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def _read_dxf(path: Path):
    import ezdxf
    return ezdxf.readfile(str(path))


def load_dxf(path: Path):
    """只解析一次 DXF：成功返回 (doc, None)，失败返回 (None, 异常)。"""
    try:
        return _read_dxf(path), None
    except Exception as exc:
        return None, exc


# ------------------------------------------------------------------ 1 实心
def check_solid(path: Path) -> list[Issue]:
    doc, error = load_dxf(path)
    return _solid_from_doc(doc, error)


def _solid_from_doc(doc, error=None) -> list[Issue]:
    if doc is None:
        return [Issue("error", f"无法解析 DXF：{error}")]
    found = Counter()
    points = []
    try:
        for e in _iter_entities(doc):
            if e.dxftype() in FILL_TYPES:
                found[e.dxftype()] += 1
                pts = _entity_points(e)
                if pts:
                    points.append(pts[0])
    except Exception as exc:
        return [Issue("error", f"读取实体失败：{exc}")]
    if found:
        detail = "，".join(f"{k}×{v}" for k, v in sorted(found.items()))
        return [Issue("solid", f"图形是实心的，请重新导出（{detail}）", points)]
    return []


# ------------------------------------------------------------------ 2 镜像
def check_mirror(path: Path) -> list[Issue]:
    doc, error = load_dxf(path)
    return _mirror_from_doc(doc, error)


def _mirror_from_doc(doc, error=None) -> list[Issue]:
    if doc is None:
        return [Issue("error", f"无法解析 DXF：{error}")]
    xs = []
    ys = []
    for e in doc.modelspace():
        for x, y in _entity_points(e):
            xs.append(x)
            ys.append(y)
    if not xs:
        return [Issue("error", "文件里没有可识别的图形")]
    center = (sum(xs) / len(xs), sum(ys) / len(ys)) if ys else (0.0, 0.0)
    if max(xs) <= config.MIRROR_TOL:
        return []
    if min(xs) >= -config.MIRROR_TOL:
        return [Issue("mirror", "底层资料没有做 x 轴镜像（图形在 0 的右侧）", [center])]
    return [Issue("mirror", "镜像异常：图形跨越 x=0 两侧", [center])]


# ------------------------------------------------------------------ 2c CT 文字镜像
def _ct_text_mirror_from_doc(doc, dxf_error=None) -> list[Issue]:
    """顶层文字标记（0.2mm 小圆拼接的料号字）正常位于图形左侧；跑到右侧说明整图被镜像。"""
    if doc is None:
        return []
    text_xs = []
    all_xs = []
    for e in doc.modelspace():
        if e.dxftype() != "CIRCLE":
            continue
        try:
            r = e.dxf.radius
            c = e.dxf.center
        except Exception:
            continue
        all_xs.append(c.x)
        if 0.15 <= r <= 0.22:
            text_xs.append(c.x)
    if not text_xs or not all_xs:
        return []
    bbox_center = (min(all_xs) + max(all_xs)) / 2
    text_center = sum(text_xs) / len(text_xs)
    if text_center > bbox_center + 5.0:
        return [Issue("ct_text_mirror",
                      "顶层资料文字标记被镜像（料号文字跑到图形右侧）",
                      [(text_center, 0.0)])]
    return []


def check_ct_text_mirror(path: Path) -> list[Issue]:
    doc, exc = load_dxf(path)
    if exc:
        return [Issue("error", f"无法解析 DXF：{exc}")]
    return _ct_text_mirror_from_doc(doc, exc)


# ------------------------------------------------------------------ 2b CT 镜像
def check_ct_mirror(path: Path) -> list[Issue]:
    """顶层 CT 资料应位于 x 轴正区：整体在 0 左侧=被镜像，跨越 x=0=异常。"""
    doc, error = load_dxf(path)
    return _ct_mirror_from_doc(doc, error)


def _ct_mirror_from_doc(doc, error=None) -> list[Issue]:
    if doc is None:
        return [Issue("error", f"无法解析 DXF：{error}")]
    points = []
    for e in doc.modelspace():
        points.extend(_entity_points(e))
    if not points:
        return [Issue("error", "文件里没有可识别的图形")]
    xs = [p[0] for p in points]
    center = (sum(xs) / len(xs), sum(p[1] for p in points) / len(points))
    if max(xs) <= config.MIRROR_TOL:
        return [Issue("ct_mirror", "顶层资料被镜像了（图形在 0 的左侧）", [center])]
    if min(xs) < -config.MIRROR_TOL:
        return [Issue("ct_mirror", "顶层资料镜像异常（图形跨越 x=0）", [center])]
    return []


# ------------------------------------------------------------------ 3 整板（DXF）
def check_board_dxf(path: Path) -> list[Issue]:
    doc, error = load_dxf(path)
    return _board_from_doc(doc, error)


def _board_from_doc(doc, error=None) -> list[Issue]:
    if doc is None:
        return [Issue("error", f"无法解析 DXF：{error}")]
    points = []
    for e in _iter_entities(doc):
        points.extend(_entity_points(e))
    if not points:
        return [Issue("error", "文件里没有可识别的图形")]
    xmin, _ymin, xmax, _ymax = _bbox(points)
    width = xmax - xmin
    if width >= config.BOARD_MIN_WIDTH:
        return []
    center = ((xmin + xmax) / 2, (_ymin + _ymax) / 2)
    return [Issue("board", f"只导出了单个 PCS（宽度 {width:.1f}mm，应为 {config.BOARD_WIDTH:.0f}mm 整板）", [center])]


# ------------------------------------------------------------------ 4 整板（Gerber）
def check_board_gerber(path: Path) -> list[Issue]:
    try:
        import gerbonara
        from gerbonara.utils import MM
        g = gerbonara.GerberFile.open(str(path))
        (xmin, _ymin), (xmax, _ymax) = g.bounding_box(unit=MM)
    except Exception as exc:
        return [Issue("error", f"无法解析 Gerber：{exc}")]
    width = xmax - xmin
    if width >= config.BOARD_MIN_WIDTH:
        return []
    return [Issue("board", f"只导出了单个 PCS（宽度 {width:.1f}mm）")]


# ------------------------------------------------------------------ 5 钻带比例
@lru_cache(maxsize=256)
def _drill_bbox_cached(path_str: str, mtime_ns, size):
    import gerbonara
    from gerbonara.utils import MM
    g = gerbonara.ExcellonFile.open(path_str)
    (xmin, ymin), (xmax, ymax) = g.bounding_box(unit=MM)
    return xmin, ymin, xmax, ymax


def _drill_bbox(path: Path):
    # 同一料号的 1:1 与比例钻带互查时，同一文件只解析一次；
    # key 带 mtime/size，文件被重写后缓存自动失效。
    try:
        st = path.stat()
        key = (str(path), st.st_mtime_ns, st.st_size)
    except OSError:
        key = (str(path), None, None)
    return _drill_bbox_cached(*key)


def _is_ratio_file(name: str) -> bool:
    return bool(RATIO_RE.search(name))


def check_drill(path: Path, all_drill: list[Path]) -> list[Issue]:
    name = path.name
    if "FR4" in name.upper():
        return []  # 局部补强钻带不查比例
    try:
        xmin, ymin, xmax, ymax = _drill_bbox(path)
    except Exception as exc:
        return [Issue("error", f"无法解析钻孔文件：{exc}")]
    w = xmax - xmin
    h = ymax - ymin
    m = RATIO_RE.search(name)
    if m:
        # 找同料号的 1:1 基准
        base = None
        for other in all_drill:
            if other == path or _is_ratio_file(other.name) or "FR4" in other.name.upper():
                continue
            base = other
            break
        if base is None:
            return [Issue("error", "找不到同料号的 1:1 钻带作基准")]
        try:
            bx1, by1, bx2, by2 = _drill_bbox(base)
        except Exception as exc:
            return [Issue("error", f"1:1 基准文件无法解析：{exc}")]
        bw = bx2 - bx1
        bh = by2 - by1
        expect_w = bw * config.DRILL_X_FACTOR
        expect_h = bh * config.DRILL_Y_FACTOR
        if abs(w - expect_w) > config.DRILL_TOL or abs(h - expect_h) > config.DRILL_TOL:
            return [Issue("ratio", f"比例错误：x 应为 {expect_w:.2f}mm（实际 {w:.2f}），y 应为 {expect_h:.2f}mm（实际 {h:.2f}）")]
        return []
    # 1:1 文件
    lo, hi = config.DRILL_1TO1_RANGE
    if lo <= w <= hi:
        return []
    return [Issue("ratio", f"1:1 钻带比例不对（x 跨度 {w:.1f}mm，应在 {lo:.0f}~{hi:.0f}mm）")]


# ------------------------------------------------------------------ 6 连接位
def _segments(doc, layer: str):
    segs = []
    for e in doc.modelspace():
        if e.dxf.layer != layer:
            continue
        t = e.dxftype()
        try:
            if t == "LINE":
                segs.append(((e.dxf.start.x, e.dxf.start.y), (e.dxf.end.x, e.dxf.end.y)))
            elif t == "LWPOLYLINE":
                pts = [(p[0], p[1]) for p in e.get_points()]
                for i in range(len(pts) - 1):
                    segs.append((pts[i], pts[i + 1]))
        except Exception:
            pass
    return segs


def check_connector(gko_path: Path) -> list[Issue]:
    doc, error = load_dxf(gko_path)
    return _connector_from_doc(doc, error)


def _connector_from_doc(doc, error=None) -> list[Issue]:
    if doc is None:
        return [Issue("error", f"无法解析 GKO：{error}")]

    # 找到有连接位断口的图层（优先 gko2-，其次全部图层）
    layers = [ly.dxf.name for ly in doc.layers]
    has_connector_layer = any(("gko2" in ly.lower()) or ("gko3" in ly.lower()) for ly in layers)
    if not has_connector_layer:
        return [Issue("connector", "该 GKO 不是连片文件（没有连接位标记），不能连片出货")]
    candidate = [ly for ly in layers if "gko" in ly.lower()]
    if not candidate:
        candidate = layers

    gaps_by_layer = {}
    for layer in candidate:
        segs = _segments(doc, layer)
        if not segs:
            continue
        eps = []
        for idx, (p1, p2) in enumerate(segs):
            eps.append((p1[0], p1[1], idx))
            eps.append((p2[0], p2[1], idx))
        gaps = []
        n = len(eps)
        for i in range(n):
            x1, y1, a = eps[i]
            for j in range(i + 1, n):
                x2, y2, b = eps[j]
                if a == b:
                    continue
                d = math.hypot(x2 - x1, y2 - y1)
                if config.CONNECTOR_GAP_MIN <= d <= config.CONNECTOR_GAP_MAX:
                    gaps.append(((x1 + x2) / 2, (y1 + y2) / 2, a, b))
        if gaps:
            gaps_by_layer[layer] = gaps

    if not gaps_by_layer:
        return [Issue("connector", "GKO 上没有找到连接位（0.35mm 断口），不能连片出货")]

    gaps = max(gaps_by_layer.values(), key=len)
    # 连通分量：按断口把线段连成若干段
    parent = list(range(len(segs)))
    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb
    for gx, gy, a, b in gaps:
        union(a, b)
    comp_gaps = Counter()
    comp_center = {}
    for gx, gy, a, b in gaps:
        r = find(a)
        comp_gaps[r] += 1
        comp_center.setdefault(r, []).append((gx, gy))
    # 三分量可与其他分量配对补足（一个单元被断口切成两组）
    counts = sorted(comp_gaps.values())
    issues = []
    if counts and min(counts) < config.CONNECTOR_MIN_PER_UNIT and len(counts) > 1:
        # 小于 4 的分量，与最近分量合并后判断
        small = [r for r, c in comp_gaps.items() if c < config.CONNECTOR_MIN_PER_UNIT]
        big = [r for r, c in comp_gaps.items() if c >= config.CONNECTOR_MIN_PER_UNIT]
        bad_units = 0
        for r in small:
            if not comp_center.get(r) or not big:
                bad_units += 1
                continue
            cx = sum(p[0] for p in comp_center[r]) / len(comp_center[r])
            cy = sum(p[1] for p in comp_center[r]) / len(comp_center[r])
            best = min(big, key=lambda b: (sum(p[0] for p in comp_center[b]) / len(comp_center[b]) - cx) ** 2
                       + (sum(p[1] for p in comp_center[b]) / len(comp_center[b]) - cy) ** 2)
            if comp_gaps[r] + comp_gaps[best] < config.CONNECTOR_MIN_PER_UNIT:
                bad_units += 1
        if bad_units:
            return [Issue("connector", f"有 {bad_units} 个单元连接位不足 {config.CONNECTOR_MIN_PER_UNIT} 个")]
    elif counts and min(counts) < config.CONNECTOR_MIN_PER_UNIT:
        return [Issue("connector", f"连接位不足：每个单元至少需要 {config.CONNECTOR_MIN_PER_UNIT} 个")]
    return []

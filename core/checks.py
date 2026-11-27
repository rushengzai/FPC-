from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

import config
from .models import Issue


def _ensure_gerbonara_moire_support() -> None:
    """CAM350 等导出的 MARK 点用 Moiré 光圈宏（RS-274X 原语 6），gerbonara 0.13 未实现会直接 KeyError。

    这里补一个「外径圆」近似：MARK 点的位置与外部尺寸正确，足够整板宽度判定和预览，
    不改变任何判定口径（内部细环不参与检测）。
    """
    try:
        from gerbonara.aperture_macros import primitive as ap
    except Exception:
        return
    if 6 in ap.PRIMITIVE_CLASSES:
        return

    class _Moire(ap.Primitive):
        code = 6
        x: ap.UnitExpression
        y: ap.UnitExpression
        outer_diameter: ap.UnitExpression
        ring_thickness: ap.UnitExpression
        gap: ap.UnitExpression
        max_rings: ap.Expression
        cross_thickness: ap.UnitExpression
        cross_length: ap.UnitExpression
        rotation: ap.Expression = None

        def __init__(self, unit, args):
            super().__init__(unit, args)
            if self.rotation is None:
                self.rotation = ap.ConstantExpression(0)

        def to_graphic_primitives(self, offset, rotation, variable_binding={}, unit=None, polarity_dark=True):
            with self.Calculator(self, variable_binding, unit) as calc:
                x, y = ap.gp.rotate_point(calc.x, calc.y, ap.deg_to_rad(calc.rotation) + rotation, 0, 0)
                x, y = x + offset[0], y + offset[1]
                return [ap.gp.Circle(x, y, calc.outer_diameter / 2, polarity_dark=polarity_dark)]

    ap.PRIMITIVE_CLASSES[6] = _Moire


_ensure_gerbonara_moire_support()

FILL_TYPES = config.FILL_TYPES
RATIO_RE = re.compile(r"X\+(\d+(?:\.\d+)?)Y\+(\d+(?:\.\d+)?)", re.IGNORECASE)
GAP_MIN = config.CONNECTOR_GAP_MIN
GAP_MAX = config.CONNECTOR_GAP_MAX


# ------------------------------------------------------------------ 工具
_MAX_BLOCK_DEPTH = 64
_GEOMETRY_TYPES = (FILL_TYPES
                   | {"LWPOLYLINE", "POLYLINE", "LINE", "CIRCLE", "ARC", "SPLINE", "ELLIPSE",
                      "POINT", "REGION", "3DSOLID", "BODY", "MESH", "SURFACE",
                      "XLINE", "RAY"})


def _note_unsupported(counter, kind):
    if counter is not None:
        counter[kind] = counter.get(kind, 0) + 1


class TransientReadError(OSError):
    """打开文件阶段的临时 I/O 错误（被占用/权限暂缺/网络盘抖动）。

    与解析阶段的错误严格区分：ezdxf 对格式损坏的 DXF 也会抛裸 OSError，不能靠
    异常类型区分，所以只在“打开文件”这一步标记临时错误，由调用方跳过结果缓存。
    """


def _ensure_readable(path: Path) -> None:
    """探测文件能否打开；打开失败抛 TransientReadError。"""
    try:
        with open(path, "rb") as fh:
            fh.read(1)
    except OSError as exc:
        raise TransientReadError(str(exc)) from exc


# 正式读取阶段仍可按类型识别的临时 I/O 异常：ezdxf 对格式损坏抛裸 OSError，
# 但权限/超时/被信号中断明确属于“下次可能可读”，允许同指纹重试。
_TRANSIENT_READ_TYPES = (PermissionError, TimeoutError, BlockingIOError, InterruptedError)
# 共享目录断连/超时的结构化系统错误码（不依赖异常消息文字）：
# 64 = ERROR_NETNAME_DELETED（网络名不可用），121 = ERROR_SEM_TIMEOUT（等待超时）。
_TRANSIENT_WINERRORS = frozenset({64, 121})


def _as_transient(exc):
    """正式读取阶段的临时 I/O 异常转为 TransientReadError；其余原样返回。"""
    if isinstance(exc, _TRANSIENT_READ_TYPES):
        return TransientReadError(str(exc))
    if getattr(exc, "winerror", None) in _TRANSIENT_WINERRORS:
        return TransientReadError(str(exc))
    return exc


def is_transient_io_error(exc) -> bool:
    return isinstance(exc, TransientReadError)


def _parse_error(exc, prefix: str = "无法解析 DXF") -> list[Issue]:
    """统一的“文件无法解析”错误（DXF/GKO/Gerber/钻孔文件共用，前缀保持原文案）。"""
    kind = "transient_io" if is_transient_io_error(exc) else "parse"
    return [Issue("error", f"{prefix}：{exc}", error_kind=kind)]


def _unsupported_detail(unsupported):
    # Counter/dict 与 (kind, count) 元组列表都能格式化
    return "，".join(f"{kind}×{count}" for kind, count in sorted(dict(unsupported).items()))


def _layer_hidden(doc, name):
    """图层关闭或冻结即不可见；图层表里没有的图层名按可见处理。"""
    try:
        layer = doc.layers.get(name)
    except Exception:
        return False
    try:
        return bool(layer.is_off() or layer.is_frozen())
    except Exception:
        return False


def _effective_layer(e, insert_layer):
    """实体有效图层：非 "0" 用自己的图层，块内 "0" 层继承 INSERT 的有效图层。"""
    try:
        name = str(e.dxf.layer)
    except Exception:
        name = "0"
    if name != "0":
        return name
    return insert_layer if insert_layer else "0"


def _entity_hidden(doc, e, insert_layer):
    """实体是否不可见：实体 invisible 非 0，或有效图层关闭/冻结。

    与预览（ezdxf drawing Frontend）的过滤口径一致，不考虑 plot 标志。
    """
    try:
        if int(e.dxf.get("invisible", 0) or 0) != 0:
            return True
    except Exception:
        pass
    return _layer_hidden(doc, _effective_layer(e, insert_layer))


def _iter_entities(doc, unsupported=None, include_hidden=False):
    """遍历可见几何：从模型空间出发，遇到 INSERT 递归展开块内实体。

    块内实体经 ezdxf 的 virtual_entities() 应用插入点、旋转、x/y/z 缩放、
    镜像和 OCS 变换；未被 INSERT 引用的块定义不会出现在结果里。无法展开的
    块引用记入 unsupported（Counter），不静默丢弃。

    include_hidden=False（默认）按预览口径跳过不可见实体：实体 invisible
    非 0、有效图层关闭/冻结、块内 "0" 层继承 INSERT 有效图层、INSERT 自身
    不可见时整块不展开；被过滤的实体不计入 unsupported，也不产生 Issue。
    include_hidden=True 时完全不过滤，供整板检查对比全实体宽度。
    """
    yield from _iter_entities_in(doc, doc.modelspace(), unsupported, 0, (), None,
                                 include_hidden)


def _iter_entities_in(doc, entities, unsupported, depth, block_stack,
                      insert_layer=None, include_hidden=False):
    for e in entities:
        if not include_hidden and _entity_hidden(doc, e, insert_layer):
            continue
        if e.dxftype() != "INSERT":
            yield e
            continue
        layer = _effective_layer(e, insert_layer)
        name = ""
        try:
            name = str(e.dxf.name)
        except Exception:
            pass
        if depth >= _MAX_BLOCK_DEPTH or name in block_stack:
            _note_unsupported(unsupported, "INSERT(循环引用或嵌套过深)")
            continue
        try:
            children = list(e.virtual_entities())
        except Exception:
            _note_unsupported(unsupported, f"INSERT({name or '?'}无法展开)")
            continue
        if not children:
            continue
        yield from _iter_entities_in(doc, children, unsupported, depth + 1,
                                     block_stack + (name,), layer, include_hidden)


def _bbox_points(e):
    """用 ezdxf.bbox 求实体真实边界；返回四个角点，失败时返回 []。"""
    try:
        from ezdxf import bbox as ezbbox
        box = ezbbox.extents([e], fast=False)
    except Exception:
        return []
    if not box.has_data:
        return []
    xmin, ymin = float(box.extmin.x), float(box.extmin.y)
    xmax, ymax = float(box.extmax.x), float(box.extmax.y)
    return [(xmin, ymin), (xmax, ymin), (xmax, ymax), (xmin, ymax)]


def _ocs_point(e, x, y, z=0.0):
    try:
        p = e.ocs().to_wcs((x, y, z))
        return (p.x, p.y, p.z)
    except Exception:
        return (x, y, z)


def _circle_points(e):
    c = e.dxf.center
    p = _ocs_point(e, c.x, c.y, c.z)
    r = float(e.dxf.radius)
    return [(p[0] - r, p[1] - r), (p[0] + r, p[1] - r),
            (p[0] + r, p[1] + r), (p[0] - r, p[1] + r)]


def _arc_points(e):
    """按 DXF 逆时针角度范围取起点、终点和经过的象限点。"""
    c = e.dxf.center
    r = float(e.dxf.radius)
    start = float(e.dxf.start_angle) % 360.0
    end = float(e.dxf.end_angle) % 360.0
    sweep = (end - start) % 360.0
    if sweep == 0.0:
        sweep = 360.0
    angles = [start, end]
    for cardinal in (0.0, 90.0, 180.0, 270.0):
        if (cardinal - start) % 360.0 <= sweep:
            angles.append(cardinal)
    points = []
    for angle in angles:
        rad = math.radians(angle)
        p = _ocs_point(e, c.x + r * math.cos(rad), c.y + r * math.sin(rad), c.z)
        points.append((p[0], p[1]))
    return points


def _is_wcs_plane(e):
    """实体是否落在 WCS 的 XY 平面（常规 DXF 绝大多数实体都是）。"""
    try:
        ext = e.dxf.extrusion
        return (abs(ext.x) < 1e-9 and abs(ext.y) < 1e-9
                and abs(abs(ext.z) - 1.0) < 1e-9)
    except Exception:
        return True


def _is_wcs_normal(e):
    """实体 OCS 是否与 WCS 完全重合（extrusion 为 +Z）。"""
    try:
        ext = e.dxf.extrusion
        return (abs(ext.x) < 1e-9 and abs(ext.y) < 1e-9
                and abs(ext.z - 1.0) < 1e-9)
    except Exception:
        return True


def _lwpolyline_points(e):
    """无 bulge/宽度的 LWPOLYLINE 直接用顶点；否则返回 None 交给 bbox。"""
    pts = list(e.get_points())
    if any(abs(float(p[2])) > 1e-12 or abs(float(p[3])) > 1e-12
           or abs(float(p[4])) > 1e-12 for p in pts):
        return None
    if _is_wcs_normal(e):
        return [(p[0], p[1]) for p in pts]
    z = float(getattr(e.dxf, "elevation", 0.0))
    out = []
    for p in pts:
        q = _ocs_point(e, p[0], p[1], z)
        out.append((q[0], q[1]))
    return out


def _polyline_points(e):
    """无 bulge/宽度的 POLYLINE 直接用顶点；否则返回 None 交给 bbox。"""
    verts = list(e.vertices)
    if any(abs(float(v.dxf.bulge)) > 1e-12
           or abs(float(v.dxf.start_width)) > 1e-12
           or abs(float(v.dxf.end_width)) > 1e-12 for v in verts):
        return None
    if getattr(e, "is_3d_polyline", False) or _is_wcs_normal(e):
        return [(v.dxf.location.x, v.dxf.location.y) for v in verts]
    out = []
    for v in verts:
        loc = v.dxf.location
        q = _ocs_point(e, loc.x, loc.y, loc.z)
        out.append((q[0], q[1]))
    return out


def _vertices_points(e):
    try:
        if e.dxftype() == "LWPOLYLINE":
            return [(p[0], p[1]) for p in e.get_points()]
        if e.dxftype() == "POLYLINE":
            return [(v.dxf.location.x, v.dxf.location.y) for v in e.vertices]
        if e.dxftype() == "LINE":
            return [(e.dxf.start.x, e.dxf.start.y), (e.dxf.end.x, e.dxf.end.y)]
        if e.dxftype() == "POINT":
            return [(e.dxf.location.x, e.dxf.location.y)]
        if e.dxftype() == "SPLINE":
            return [(p[0], p[1]) for p in e.control_points]
    except Exception:
        pass
    return []


def _entity_points(e):
    """返回实体真实边界的采样点；无法提取时返回 []。

    圆/圆弧按几何范围取点；无 bulge 的多段线直接用顶点；椭圆、含 bulge
    的多段线、样条等交给 ezdxf.bbox 求真实边界，避免只取圆心或控制点
    导致范围被低估。快速路径只处理没有宽度/凸度的简单几何，结果与 bbox
    一致，同时避免每个实体都走一次昂贵的 disassemble。
    """
    t = e.dxftype()
    if t == "INSERT":
        return _bbox_points(e)
    if t not in _GEOMETRY_TYPES:
        return []
    try:
        if t == "LINE":
            return [(e.dxf.start.x, e.dxf.start.y), (e.dxf.end.x, e.dxf.end.y)]
        if t == "POINT":
            return [(e.dxf.location.x, e.dxf.location.y)]
        if t == "CIRCLE":
            if _is_wcs_plane(e):
                return _circle_points(e)
            return _bbox_points(e) or _circle_points(e)
        if t == "ARC":
            if _is_wcs_plane(e):
                return _arc_points(e)
            return _bbox_points(e) or _arc_points(e)
        if t == "LWPOLYLINE":
            points = _lwpolyline_points(e)
            if points:
                return points
        if t == "POLYLINE":
            points = _polyline_points(e)
            if points:
                return points
    except Exception:
        pass
    points = _bbox_points(e)
    if points:
        return points
    return _vertices_points(e)


def _visible_points(doc, unsupported=None, include_hidden=False, seen=None):
    """可见实体的边界点；无法提取边界的几何实体记入 unsupported。

    include_hidden=True 时遍历全部实体（不看图层/实体可见性），供整板检查
    对比隐藏图形宽度。seen 传入 Counter 时累加遍历到的实体数，用于区分
    “空文件”与“图形全部位于关闭/冻结图层”。
    """
    points = []
    for e in _iter_entities(doc, unsupported, include_hidden=include_hidden):
        if seen is not None:
            seen["entities"] += 1
        pts = _entity_points(e)
        if pts:
            points.extend(pts)
        elif e.dxftype() in _GEOMETRY_TYPES:
            _note_unsupported(unsupported, f"{e.dxftype()}(无边界)")
    return points


def _bbox(points):
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def _read_dxf(path: Path):
    import ezdxf
    return ezdxf.readfile(str(path))


def load_dxf(path: Path):
    """读取一次 DXF，返回 (doc, error)；供多个检查复用。

    打开阶段的失败标记为 TransientReadError（临时 I/O，同指纹允许重试）；
    解析阶段的失败保持原异常（格式损坏，按确定错误缓存）。
    """
    try:
        _ensure_readable(path)
    except OSError as exc:
        return None, exc
    try:
        return _read_dxf(path), None
    except Exception as exc:
        return None, _as_transient(exc)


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


def _iter_all_entities(doc):
    """展开 INSERT 后的实体（块内定位孔也要参与识别）。"""
    def walk(entities, depth=0):
        if depth > 8:
            return
        for e in entities:
            if e.dxftype() == "INSERT":
                try:
                    children = list(e.virtual_entities())
                except Exception:
                    continue
                yield from walk(children, depth + 1)
            else:
                yield e

    try:
        yield from walk(doc.modelspace())
    except Exception:
        return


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


def check_board_gerber(path: Path) -> tuple[list[Issue], str]:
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
    width = xmax - xmin
    if width >= config.BOARD_MIN_WIDTH:
        return [], f"宽度 {width:.1f}mm，满足整板 {config.BOARD_MIN_WIDTH:.0f}mm 要求"
    return [Issue("board", f"只导出了单个 PCS（宽度 {width:.1f}mm）")], ""


# ------------------------------------------------------------------ 5 钻带比例
DRILL_HOLE_TOL = 0.02       # 逐孔比对：单孔允许偏差（mm），方案 A 由工艺确认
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
    return bool(RATIO_RE.search(name))


def _drill_lot(name: str) -> str:
    """取料号：去掉比例标记后、第一个空格前的部分（大小写不敏感）。"""
    stem = RATIO_RE.sub("", Path(name).stem).strip()
    m = re.match(r"(\S+)", stem)
    return (m.group(1) if m else stem).upper()


def _drill_base_stem(name: str) -> str:
    """去掉比例标记后的文件名主干，用于优先选择同名 1:1 文件。"""
    return RATIO_RE.sub("", Path(name).stem).strip().lower()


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


def sibling_dxf_names(parent: Path, cache: dict | None = None) -> tuple:
    """同目录 DXF 文件名集合；传入 cache 时同一批次同一目录只枚举一次。"""
    parent = Path(parent)
    if cache is not None and parent in cache:
        return cache[parent]
    names = tuple(sorted(p.name for p in parent.glob("*.dxf")))
    if cache is not None:
        cache[parent] = names
    return names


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
    m = RATIO_RE.search(name)
    if not m:
        return None
    try:
        return 1.0 + float(m.group(1)) / 10000.0, 1.0 + float(m.group(2)) / 10000.0
    except ValueError:
        return None


def check_drill(path: Path, all_drill: list[Path]) -> tuple[list[Issue], str]:
    name = path.name
    if "FR4" in name.upper():
        return [], ""  # 局部补强钻带不查比例（明细里标记为不适用）
    try:
        holes, bbox, unsupported = _drill_scan(path)
    except Exception as exc:
        return _parse_error(exc, "无法解析钻孔文件"), ""

    m = RATIO_RE.search(name)
    factors = drill_ratio_factors(name)
    if m and factors is None:
        return [Issue("error", f"无法判定：文件名里的涨缩比例无法解析（{m.group(0)}），需人工确认")], ""
    if not m:
        # 1:1 文件保留原规则：x 跨度必须在 244~250mm
        if bbox is None:
            return [Issue("error", "无法判定：钻孔文件里没有可识别的图形")], ""
        xmin, _ymin, xmax, _ymax = bbox
        w = xmax - xmin
        lo, hi = config.DRILL_1TO1_RANGE
        if lo <= w <= hi:
            return [], f"x 跨度 {w:.1f}mm，在 {lo:.0f}~{hi:.0f}mm 范围内"
        return [Issue("ratio", f"1:1 钻带比例不对（x 跨度 {w:.1f}mm，应在 {lo:.0f}~{hi:.0f}mm）")], ""

    # 比例文件：逐孔比对，任何不能完成比对的情况都必须明确报“无法判定”
    if unsupported:
        return [Issue("error", _unsupported_message("比例文件", unsupported))], ""
    if not holes:
        return [Issue("error", "无法判定：比例文件里没有可提取的孔位，需人工确认")], ""
    base = _find_drill_base(path, all_drill)
    if base is None:
        return [Issue("error",
                      f"无法判定：找不到同料号（{_drill_lot(name)}）的 1:1 钻带作基准，需人工确认")], ""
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

    ratio_text = f"符合 {m.group(0)} 比例（×{fx:.4f} / ×{fy:.4f}）"
    bad = [(bi, ri, d) for bi, ri, d in pairs if d > DRILL_HOLE_TOL]
    if not bad:
        return [], f"{ratio_text}，与全套钻带逐孔比对一致"
    bi, ri, d = max(bad, key=lambda t: t[2])
    bx, by = base_holes[bi]
    ex, ey = bx * config.DRILL_X_FACTOR, by * config.DRILL_Y_FACTOR
    rx, ry = holes[ri]
    return [Issue(
        "ratio",
        f"{ratio_text}；比例错误：逐孔比对 {len(bad)} 个孔偏差超过 {DRILL_HOLE_TOL:.2f}mm"
        f"（最大 {d:.3f}mm）；首个超差孔 基准({bx:.3f},{by:.3f}) "
        f"期望({ex:.3f},{ey:.3f}) 实际({rx:.3f},{ry:.3f})",
        [(rx, ry)])], ""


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

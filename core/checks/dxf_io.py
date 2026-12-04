from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

import config
from ..models import Issue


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
# 通用涨缩声明。钻带允许单轴、负值和任意轴顺序，Gerber 字符菲林也复用
# 同一组 token 解析，但保留上面的 RATIO_RE 兼容旧调用方的两个捕获组。
AXIS_RATIO_RE = re.compile(
    r"(?:(?<![a-z])|(?<=\d))([xy])([+-]\d+(?:\.\d+)?)(?!\d)",
    re.IGNORECASE,
)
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


def sibling_dxf_names(parent: Path, cache: dict | None = None) -> tuple:
    """同目录 DXF 文件名集合；传入 cache 时同一批次同一目录只枚举一次。"""
    parent = Path(parent)
    if cache is not None and parent in cache:
        return cache[parent]
    names = tuple(sorted(p.name for p in parent.glob("*.dxf")))
    if cache is not None:
        cache[parent] = names
    return names

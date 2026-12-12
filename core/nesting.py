"""单件 DXF 的规则拼版计算与安全写出。"""

from __future__ import annotations

import math
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

from ezdxf.entities import Insert
from ezdxf.lldxf.const import MIRROR_Y
from ezdxf.math import Matrix44, Vec3, arc_angle_span_deg, ellipse_param_span

import config
from . import checks
from .checks.geom import UnionFind


_MAX_BLOCK_DEPTH = 64


class NestingError(ValueError):
    """用户输入或源文件不满足拼版规则。"""


@dataclass
class NestingPlan:
    source: Path
    unit_width: float
    unit_height: float
    margin: float
    spacing_x: float
    spacing_y: float
    board_width: float
    board_height: float
    columns: int
    rows: int
    quantity: int
    mirrored: bool


def _read_source(path: Path):
    if not path.exists() or path.suffix.lower() != ".dxf":
        raise NestingError("请选择存在的 DXF 图形文件")
    doc, error = checks.load_dxf(path)
    if error is not None:
        raise NestingError("DXF 解析失败：%s" % error) from error
    if _has_reachable_frame(doc):
        raise NestingError("文件已经包含 FRAME 层，请选择未拼版的单件图形")
    return doc


def _has_reachable_frame(doc):
    """检查模型空间可达的 FRAME 实体，包括隐藏的块引用。"""
    pending = [doc.modelspace()]
    visited = set()
    while pending:
        for entity in pending.pop():
            # 继承 FRAME 的实体必然有一个显式处于 FRAME 层的祖先 INSERT。
            if getattr(entity.dxf, "layer", "").upper() == "FRAME":
                return True
            if entity.dxftype() != "INSERT":
                continue
            name = entity.dxf.name
            key = name.casefold()
            if key in visited:
                continue
            visited.add(key)
            block = doc.blocks.get(name)
            if block is not None and not block.is_any_layout:
                pending.append(block)
    return False


class _PlacedBlockGeometry(Insert):
    """把单个基础实体交给 ezdxf 展开，嵌套引用由拼版遍历处理。"""

    def __init__(self, entity, matrix):
        super().__init__()
        self._entity = entity
        self._matrix = matrix

    def block(self):
        return (self._entity,)

    def matrix44(self):
        return self._matrix


def _xy_extrusion(entity):
    extrusion = getattr(entity.dxf, "extrusion", Vec3(0, 0, 1))
    if abs(extrusion.x) > 1e-6 or abs(extrusion.y) > 1e-6:
        raise NestingError("暂不支持非 XY 平面图形拼版")
    return extrusion


def _reverse_arc(dxf, angle_in_xy):
    start, end = dxf.start_angle, dxf.end_angle
    dxf.start_angle = angle_in_xy(end) % 360.0
    if math.isclose(arc_angle_span_deg(start, end), 360.0):
        dxf.end_angle = dxf.start_angle + 360.0
    else:
        dxf.end_angle = angle_in_xy(start) % 360.0


def _reverse_ellipse(dxf):
    start, end = dxf.start_param, dxf.end_param
    if math.isclose(ellipse_param_span(start, end), math.tau):
        dxf.start_param, dxf.end_param = 0.0, math.tau
    else:
        dxf.start_param, dxf.end_param = (-end) % math.tau, (-start) % math.tau


def _normalize_xy(entity):
    if _xy_extrusion(entity).z >= 0:
        return
    dxf = entity.dxf
    kind = entity.dxftype()
    to_wcs = entity.ocs().to_wcs

    def angle_in_xy(angle):
        return to_wcs(Vec3.from_deg_angle(angle)).angle_deg

    if kind == "LWPOLYLINE":
        elevation = dxf.elevation
        points = []
        for x, y, start_width, end_width, bulge in entity.get_points("xyseb"):
            point = to_wcs((x, y, elevation))
            points.append((point.x, point.y, start_width, end_width, -bulge))
        entity.set_points(points, format="xyseb")
        dxf.elevation = to_wcs((0, 0, elevation)).z
    elif kind in ("CIRCLE", "ARC"):
        dxf.center = to_wcs(dxf.center)
        if kind == "ARC":
            _reverse_arc(dxf, angle_in_xy)
    elif kind in ("SOLID", "TRACE"):
        for name in ("vtx0", "vtx1", "vtx2", "vtx3"):
            if dxf.hasattr(name):
                dxf.set(name, to_wcs(dxf.get(name)))
    elif kind == "POLYLINE" and entity.is_2d_polyline:
        elevation = dxf.elevation.z
        for vertex in entity.vertices:
            vertex.dxf.location = to_wcs(vertex.dxf.location.replace(z=elevation))
            vertex.dxf.bulge = -vertex.dxf.bulge
        dxf.elevation = (0, 0, to_wcs((0, 0, elevation)).z)
    elif kind == "ELLIPSE":
        # ELLIPSE 的中心和主轴原本就在 WCS，法向只决定副轴方向。
        _reverse_ellipse(dxf)
    elif kind == "TEXT":
        dxf.insert = to_wcs(dxf.insert)
        if dxf.hasattr("align_point"):
            dxf.align_point = to_wcs(dxf.align_point)
        dxf.rotation = angle_in_xy(dxf.rotation)
        dxf.oblique = -dxf.oblique
        dxf.text_generation_flag ^= MIRROR_Y
    elif kind not in ("LINE", "POINT", "POLYLINE"):
        return

    if dxf.hasattr("thickness"):
        dxf.thickness = -dxf.thickness
    dxf.extrusion = (0, 0, 1)


def _flatten_entity(doc, entity, parent_layer="0", parent_color=256,
                    parent_true_color=None, block_stack=(), matrix=None):
    dxf = entity.dxf
    layer = getattr(dxf, "layer", "0") or "0"
    if layer == "0":
        layer = parent_layer
    if getattr(dxf, "invisible", 0):
        return
    if doc.layers.has_entry(layer):
        layer_entry = doc.layers.get(layer)
        if layer_entry.is_off() or layer_entry.is_frozen():
            return

    color = getattr(dxf, "color", 256)
    true_color = dxf.get("true_color") if dxf.hasattr("true_color") else None
    if color == 0:
        color = parent_color
        if true_color is None:
            true_color = parent_true_color

    if entity.dxftype() == "INSERT":
        _xy_extrusion(entity)
        yield from _expand_insert(doc, entity, layer, color, true_color, block_stack, matrix)
        return

    if matrix is None:
        copies = (entity.copy(),)
    else:
        def reject_skipped(skipped, reason):
            raise NestingError("块引用无法展开：%s 中的 %s（%s）"
                               % (block_stack[-1], skipped.dxftype(), reason))

        copies = _PlacedBlockGeometry(entity, matrix).virtual_entities(
            skipped_entity_callback=reject_skipped)
    for clone in copies:
        if clone.dxftype() == "INSERT":
            raise NestingError("块引用无法展开：%s" % clone.dxf.name)
        clone.dxf.layer = layer
        clone.dxf.color = color
        if true_color is not None:
            clone.dxf.true_color = true_color
        _normalize_xy(clone)
        yield clone


def _expand_insert(doc, entity, layer, color, true_color, block_stack, parent_matrix):
    name = entity.dxf.name
    key = name.casefold()
    if key in block_stack:
        raise NestingError("块引用无法展开：%s 存在循环引用" % name)
    if len(block_stack) >= _MAX_BLOCK_DEPTH:
        raise NestingError("块引用无法展开：%s 嵌套过深" % name)
    block = doc.blocks.get(name)
    if block is None:
        raise NestingError("块引用无法展开：缺少块定义 %s" % name)
    stack = block_stack + (key,)
    try:
        placements = entity.multi_insert() if entity.mcount > 1 else (entity,)
        for placement in placements:
            matrix = placement.matrix44()
            if parent_matrix is not None:
                matrix = matrix @ parent_matrix
            for child in block:
                yield from _flatten_entity(doc, child, layer, color, true_color, stack, matrix)
    except NestingError:
        raise
    except Exception as exc:
        raise NestingError("块引用无法展开：%s（%s）" % (name, exc)) from exc


def _entity_boxes(entities):
    from ezdxf import bbox as ezbbox
    result = []
    for entity in entities:
        try:
            box = ezbbox.extents([entity], fast=False)
        except Exception as exc:
            raise NestingError("无法计算图形边界：%s" % exc) from exc
        if box.has_data:
            result.append((float(box.extmin.x), float(box.extmin.y),
                           float(box.extmax.x), float(box.extmax.y)))
    return result


def _reject_multiple_shapes(boxes):
    """拒绝同一文件中并列的多个外部图形，保留外框内部的孔和细节。"""
    if len(boxes) < 2:
        return
    groups_index = UnionFind(len(boxes))
    tolerance = 0.25
    for left, first in enumerate(boxes):
        for right in range(left + 1, len(boxes)):
            second = boxes[right]
            if (first[0] <= second[2] + tolerance and
                    second[0] <= first[2] + tolerance and
                    first[1] <= second[3] + tolerance and
                    second[1] <= first[3] + tolerance):
                groups_index.union(left, right)
    groups = {}
    for index, box in enumerate(boxes):
        root = groups_index.find(index)
        current = groups.setdefault(root, [box[0], box[1], box[2], box[3]])
        current[0] = min(current[0], box[0])
        current[1] = min(current[1], box[1])
        current[2] = max(current[2], box[2])
        current[3] = max(current[3], box[3])
    bounds = list(groups.values())
    independent = 0
    for candidate in bounds:
        contained = any(other is not candidate and
                        other[0] <= candidate[0] and other[1] <= candidate[1] and
                        other[2] >= candidate[2] and other[3] >= candidate[3]
                        for other in bounds)
        if not contained:
            independent += 1
    if independent > 1:
        raise NestingError("文件包含多组不同图形，请先拆分成单组")


def _bounds(boxes):
    return (min(box[0] for box in boxes), min(box[1] for box in boxes),
            max(box[2] for box in boxes), max(box[3] for box in boxes))


def inspect_source(path: Path) -> Tuple[float, float, object, List]:
    """返回单件外框尺寸、解析文档和可复制实体。"""
    doc = _read_source(Path(path))
    entities, extents, unit_boxes = [], [], []
    for entity in doc.modelspace():
        primitives = list(_flatten_entity(doc, entity))
        boxes = _entity_boxes(primitives)
        entities.extend(primitives)
        extents.extend(boxes)
        if boxes:
            unit_boxes.append(_bounds(boxes))
    if not entities:
        raise NestingError("文件中没有可识别的图形")
    if not extents:
        raise NestingError("没有可识别的图形边界")
    _reject_multiple_shapes(unit_boxes)
    xmin, ymin, xmax, ymax = _bounds(extents)
    width = xmax - xmin
    height = ymax - ymin
    if width <= 0 or height <= 0:
        raise NestingError("图形尺寸无效")
    return width, height, (doc, entities, xmin, ymin), extents


def make_plan(path: Path, spacing_x: float = 2.0, spacing_y: float = 2.0,
              margin: float = 10.0, mirrored: bool = False,
              target_height: Optional[float] = None,
              target_quantity: Optional[int] = None, source_data=None) -> NestingPlan:
    if spacing_x < 0 or spacing_y < 0 or margin < 0:
        raise NestingError("间距和余量不能为负数")
    width, height, _source, _extents = source_data if source_data is not None else inspect_source(Path(path))
    usable_width = config.BOARD_WIDTH - margin * 2
    if usable_width <= 0 or width > usable_width + 1e-6:
        raise NestingError("图形宽度超过可用宽度，无法排一行")
    columns = int((usable_width + spacing_x + 1e-9) // (width + spacing_x))
    columns = max(1, columns)
    if target_height is not None:
        if target_height <= 0:
            raise NestingError("指定高度必须大于 0")
        usable_height = target_height - margin * 2
        rows = int((usable_height + spacing_y + 1e-9) // (height + spacing_y))
        if rows < 1:
            raise NestingError("指定高度放不下任何一行")
        board_height = float(target_height)
    elif target_quantity is not None:
        # 数量模式按整行容量向上取行数，最终计划数量是完整矩阵数量。
        if int(target_quantity) != target_quantity or target_quantity <= 0:
            raise NestingError("指定数量必须是大于 0 的整数")
        rows = (int(target_quantity) + columns - 1) // columns
        board_height = rows * height + max(0, rows - 1) * spacing_y + margin * 2
    else:
        rows = 1
        board_height = height + margin * 2
    return NestingPlan(Path(path), width, height, margin, spacing_x, spacing_y,
                       config.BOARD_WIDTH, board_height, columns, rows, columns * rows,
                       bool(mirrored))


def _mirror_point(point, dx, dy, mirror_sum):
    return (mirror_sum + dx - float(point[0]),
            float(point[1]) + dy,
            float(point[2]) if len(point) > 2 else 0.0)


def _mirror_entity(entity, dx, dy, mirror_sum):
    """Copy an entity with a local Y-axis mirror and slot translation.

    ezdxf's generic negative-scale transform keeps some entity types, such as
    LWPOLYLINE and CIRCLE, in their original orientation. Their coordinates
    are therefore transformed explicitly here.
    """
    clone = entity.copy()
    kind = entity.dxftype()
    if kind == "LWPOLYLINE":
        points = []
        for x, y, start_width, end_width, bulge in entity.get_points("xyseb"):
            points.append((mirror_sum + dx - float(x), float(y) + dy,
                           start_width, end_width, -bulge))
        clone.set_points(points, format="xyseb")
        return clone
    if kind in ("LINE", "3DFACE", "SOLID", "TRACE"):
        names = ("start", "end") if kind == "LINE" else (
            "vtx0", "vtx1", "vtx2", "vtx3")
        for name in names:
            if clone.dxf.hasattr(name):
                clone.dxf.set(name, _mirror_point(entity.dxf.get(name), dx, dy, mirror_sum))
        return clone
    if kind in ("CIRCLE", "ARC", "ELLIPSE"):
        clone.dxf.center = _mirror_point(entity.dxf.center, dx, dy, mirror_sum)
        if kind == "ARC":
            _reverse_arc(clone.dxf, lambda angle: 180.0 - angle)
        elif kind == "ELLIPSE":
            axis = entity.dxf.major_axis
            clone.dxf.major_axis = (-axis.x, axis.y, axis.z)
            _reverse_ellipse(clone.dxf)
        return clone
    if kind in ("POINT", "XLINE", "RAY", "TEXT", "MTEXT"):
        if clone.dxf.hasattr("insert"):
            clone.dxf.insert = _mirror_point(entity.dxf.insert, dx, dy, mirror_sum)
        if clone.dxf.hasattr("base_point"):
            clone.dxf.base_point = _mirror_point(entity.dxf.base_point, dx, dy, mirror_sum)
        if clone.dxf.hasattr("xscale"):
            clone.dxf.xscale = -float(entity.dxf.xscale)
        if clone.dxf.hasattr("rotation"):
            clone.dxf.rotation = (180.0 - float(entity.dxf.rotation)) % 360.0
        return clone
    if kind == "SPLINE":
        for name in ("control_points", "fit_points"):
            points = getattr(entity, name, None)
            if points:
                setattr(clone, name, [_mirror_point(point, dx, dy, mirror_sum)
                                      for point in points])
        return clone
    if kind == "POLYLINE":
        for vertex in clone.vertices:
            if not vertex.is_face_record:
                vertex.dxf.location = _mirror_point(vertex.dxf.location, dx, dy, mirror_sum)
                if clone.is_2d_polyline:
                    vertex.dxf.bulge = -vertex.dxf.bulge
        return clone
    raise NestingError("暂不支持镜像实体类型：%s" % kind)


def _clone_entity(entity, dx, dy, mirrored, mirror_sum):
    if mirrored:
        return _mirror_entity(entity, dx, dy, mirror_sum)
    clone = entity.copy()
    clone.transform(Matrix44.translate(dx, dy, 0))
    return clone


def _add_hollow_solid(msp, entity, dx, dy, mirrored, mirror_sum):
    vertices = entity.vertices()
    if len(vertices) < 3:
        raise NestingError("实心图形转换为空心轮廓失败")
    points = [(mirror_sum - vertex.x + dx if mirrored else vertex.x + dx,
               vertex.y + dy) for vertex in vertices]
    attribs = entity.graphic_properties()
    attribs["elevation"] = vertices[0].z
    msp.add_lwpolyline(points, close=True, dxfattribs=attribs)


def _add_frame(msp, width, height, mirrored):
    # FRAME 与定位孔一起生成，导出校验依赖这里固定的 1 个框和 5 个孔。
    points = [(0, 0), (width, 0), (width, height), (0, height)]
    msp.add_lwpolyline(points, close=True, dxfattribs={"layer": "FRAME"})
    # (237, 5) 是防呆孔。模板孔半径为 1.5mm，检测成品四角定位孔采用约 1.0mm。
    holes = [(5, 5), (width - 5, 5), (5, height - 5), (width - 5, height - 5), (width - 13, 5)]
    if mirrored:
        holes = [(width - x, y) for x, y in holes]
    for x, y in holes:
        msp.add_circle((x, y), 1.5, dxfattribs={"layer": "FRAME"})


def _copy_source_layers(source_doc, doc, entities):
    names = sorted({entity.dxf.layer.casefold() for entity in entities} - {"0", "frame"})
    for name in names:
        if not source_doc.layers.has_entry(name):
            continue
        layer = source_doc.layers.get(name)
        attribs = {"color": layer.dxf.color}
        for key in ("true_color", "lineweight"):
            if layer.dxf.hasattr(key):
                attribs[key] = layer.dxf.get(key)
        if doc.linetypes.has_entry(layer.dxf.linetype):
            attribs["linetype"] = layer.dxf.linetype
        if doc.layers.has_entry(name):
            doc.layers.get(name).update_dxf_attribs(attribs)
        else:
            doc.layers.new(layer.dxf.name, dxfattribs=attribs)


def build_document(plan: NestingPlan, source_data=None):
    import ezdxf
    width, height, source, _extents = source_data if source_data is not None else inspect_source(plan.source)
    source_doc, entities, xmin, ymin = source
    doc = ezdxf.new("R2010")
    doc.layers.new("FRAME")
    _copy_source_layers(source_doc, doc, entities)
    msp = doc.modelspace()
    _add_frame(msp, plan.board_width, plan.board_height, plan.mirrored)
    occupied_width = plan.columns * width + max(0, plan.columns - 1) * plan.spacing_x
    occupied_height = plan.rows * height + max(0, plan.rows - 1) * plan.spacing_y
    x_offset = (plan.board_width - occupied_width) / 2.0
    y_offset = (plan.board_height - occupied_height) / 2.0
    mirror_sum = 2.0 * xmin + width
    for column in range(plan.columns):
        for row in range(plan.rows):
            dx = x_offset + column * (width + plan.spacing_x) - xmin
            dy = y_offset + row * (height + plan.spacing_y) - ymin
            for entity in entities:
                try:
                    if entity.dxftype() in ("SOLID", "TRACE"):
                        _add_hollow_solid(msp, entity, dx, dy, plan.mirrored, mirror_sum)
                    else:
                        msp.add_entity(_clone_entity(entity, dx, dy, plan.mirrored, mirror_sum))
                except Exception as exc:
                    raise NestingError("图形复制失败：%s" % exc)
    return doc


def plan_and_build_scene(
    source: Path,
    spacing_x: float,
    spacing_y: float,
    margin: float,
    mirrored: bool,
    target_height,
    target_quantity,
) -> Tuple[NestingPlan, object, "VectorScene"]:
    """Build the in-memory nesting document and its vector scene."""
    source_data = inspect_source(Path(source))
    plan = make_plan(
        Path(source),
        float(spacing_x),
        float(spacing_y),
        float(margin),
        bool(mirrored),
        target_height,
        target_quantity,
        source_data=source_data,
    )
    doc = build_document(plan, source_data)
    from .vector_scene import extract_vector_scene
    scene = extract_vector_scene(doc)
    return plan, doc, scene


def write_preview(plan: NestingPlan, out_path: Path, source_data=None) -> Path:
    doc = build_document(plan, source_data)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.saveas(str(out_path))
    return out_path


def plan_and_render_preview(
    source: Path,
    spacing_x: float,
    spacing_y: float,
    margin: float,
    mirrored: bool,
    target_height,
    target_quantity,
    preview_dir: Path,
    revision: int,
    renderer=None,
):
    """生成拼版方案并输出预览文件，返回 (plan, preferred_preview_path, png_path)。"""
    source_data = inspect_source(Path(source))
    plan = make_plan(
        Path(source),
        float(spacing_x),
        float(spacing_y),
        float(margin),
        bool(mirrored),
        target_height,
        target_quantity,
        source_data=source_data,
    )
    preview_dir = Path(preview_dir)
    # 每次生成使用新文件名，避免 Qt ImageProvider 按 URL 缓存旧位图。
    dxf_path = preview_dir / ("nesting-preview-%d.dxf" % int(revision))
    write_preview(plan, dxf_path, source_data)
    png_path = preview_dir / ("nesting-preview-%d.png" % int(revision))
    if renderer is None:
        from .render import render_dxf as renderer
    rendered = renderer(dxf_path, [], png_path)
    if not rendered:
        return plan, None, None
    rendered = Path(rendered)
    vector_preview = rendered.with_suffix(".svg")
    preferred = vector_preview if vector_preview.exists() else rendered
    return plan, preferred, rendered


def _validate_export(path: Path, plan: NestingPlan, expected_entity_count=None):
    import ezdxf
    try:
        doc = ezdxf.readfile(str(path))
    except Exception as exc:
        raise NestingError("导出结果无法回读：%s" % exc)
    msp = doc.modelspace()
    if any(entity.dxftype() == "INSERT" for entity in msp):
        raise NestingError("导出校验失败：结果仍包含未打散的块")
    frame_entities = []
    content_entities = []
    for entity in msp:
        layer = str(entity.dxf.get("layer", "")).upper()
        if layer == "FRAME":
            frame_entities.append(entity)
        else:
            content_entities.append(entity)
    if len(frame_entities) != 6:
        raise NestingError("导出校验失败：定位框或定位孔数量不正确")
    from ezdxf import bbox as ezbbox
    frame_box = ezbbox.extents(frame_entities, fast=False)
    if not frame_box.has_data:
        raise NestingError("导出校验失败：缺少定位框")
    frame_width = float(frame_box.extmax.x - frame_box.extmin.x)
    frame_height = float(frame_box.extmax.y - frame_box.extmin.y)
    if abs(frame_width - plan.board_width) > 1e-5 or abs(frame_height - plan.board_height) > 1e-5:
        raise NestingError("导出校验失败：框尺寸与排版结果不一致")
    if expected_entity_count is None:
        source = inspect_source(plan.source)[2]
        expected_entity_count = len(source[1]) * plan.quantity
    if len(content_entities) != expected_entity_count:
        raise NestingError("导出校验失败：图形数量与排版结果不一致")


def export_plan(plan: NestingPlan, destination: Path) -> Path:
    destination = Path(destination)
    if destination.suffix.lower() != ".dxf":
        raise NestingError("导出路径必须是 DXF")
    source_data = inspect_source(plan.source)
    doc = build_document(plan, source_data)
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".fpc-nesting-", suffix=".dxf",
                                     dir=str(destination.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        doc.saveas(str(tmp_path))
        _validate_export(tmp_path, plan, len(source_data[2][1]) * plan.quantity)
        os.replace(str(tmp_path), str(destination))
    except Exception as exc:
        try:
            tmp_path.unlink()
        except OSError:
            pass
        if isinstance(exc, NestingError):
            raise
        raise NestingError("导出校验失败：%s" % exc)
    return destination

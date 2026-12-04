"""单件 DXF 的规则拼版计算与安全写出。"""

from __future__ import annotations

import copy
import os
import tempfile
from dataclasses import dataclass
import config
from pathlib import Path
from typing import Tuple

from ezdxf.math import Matrix44

from . import checks
from .checks.geom import UnionFind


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
    if any(str(layer.dxf.name).upper() == "FRAME" for layer in doc.layers):
        raise NestingError("文件已经包含 FRAME 层，请选择未拼版的单件图形")
    entities = list(checks._iter_entities(doc))
    if not entities:
        raise NestingError("文件中没有可识别的图形")
    return doc, entities


def _entity_boxes(entities):
    from ezdxf import bbox as ezbbox
    result = []
    for entity in entities:
        try:
            box = ezbbox.extents([entity], fast=False)
        except Exception:
            continue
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


def inspect_source(path: Path) -> tuple[float, float, object, list]:
    """返回单件外框尺寸、解析文档和可复制实体。"""
    doc, entities = _read_source(Path(path))
    # 多实体图形的总边界只取可解析实体，和多图形拒绝逻辑使用同一口径。
    extents = _entity_boxes(entities)
    _reject_multiple_shapes(extents)
    if not extents:
        raise NestingError("没有可识别的图形边界")
    xmin = min(item[0] for item in extents)
    ymin = min(item[1] for item in extents)
    xmax = max(item[2] for item in extents)
    ymax = max(item[3] for item in extents)
    width = xmax - xmin
    height = ymax - ymin
    if width <= 0 or height <= 0:
        raise NestingError("图形尺寸无效")
    return width, height, (doc, entities, xmin, ymin), extents


def make_plan(path: Path, spacing_x: float = 2.0, spacing_y: float = 2.0,
              margin: float = 10.0, mirrored: bool = False,
              target_height: float | None = None,
              target_quantity: int | None = None, source_data=None) -> NestingPlan:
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
            start = float(entity.dxf.start_angle)
            end = float(entity.dxf.end_angle)
            clone.dxf.start_angle = (180.0 - end) % 360.0
            clone.dxf.end_angle = (180.0 - start) % 360.0
        elif kind == "ELLIPSE":
            axis = entity.dxf.major_axis
            clone.dxf.major_axis = (-float(axis[0]), float(axis[1]), float(axis[2]))
            start = float(entity.dxf.get("start_param", 0.0))
            end = float(entity.dxf.get("end_param", 6.283185307179586))
            clone.dxf.start_param = 3.141592653589793 - end
            clone.dxf.end_param = 3.141592653589793 - start
        return clone
    if kind in ("POINT", "XLINE", "RAY", "INSERT", "TEXT", "MTEXT"):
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
            vertex.dxf.location = _mirror_point(vertex.dxf.location, dx, dy, mirror_sum)
        return clone
    raise NestingError("暂不支持镜像实体类型：%s" % kind)


def _clone_entity(entity, dx, dy, mirrored, mirror_sum):
    if mirrored:
        return _mirror_entity(entity, dx, dy, mirror_sum)
    clone = entity.copy()
    clone.transform(Matrix44.translate(dx, dy, 0))
    return clone


def _add_hollow_solid(msp, entity, dx, dy, mirrored, mirror_sum):
    points = []
    for name in ("vtx0", "vtx1", "vtx2", "vtx3"):
        vertex = entity.dxf.get(name)
        if vertex is None:
            continue
        x, y = float(vertex[0]) + dx, float(vertex[1]) + dy
        if mirrored:
            x = mirror_sum - float(vertex[0]) + dx
        points.append((x, y))
    if len(points) < 3:
        raise NestingError("实心图形转换为空心轮廓失败")
    msp.add_lwpolyline(points, close=True,
                       dxfattribs={"layer": str(entity.dxf.get("layer", "0"))})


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


def build_document(plan: NestingPlan, source_data=None):
    import ezdxf
    width, height, source, _extents = source_data if source_data is not None else inspect_source(plan.source)
    source_doc, entities, xmin, ymin = source
    doc = ezdxf.new("R2010")
    if not doc.layers.has_entry("FRAME"):
        doc.layers.new("FRAME")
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
    frame_entities = []
    content_entities = []
    for entity in checks._iter_entities(doc, include_hidden=True):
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

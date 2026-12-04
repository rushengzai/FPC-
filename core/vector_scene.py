"""Qt-free extraction of DXF and Gerber geometry into 2D vector scenes."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Tuple

from ezdxf.addons.drawing import Frontend, RenderContext
from ezdxf.addons.drawing.backend import Backend

import config


Point = Tuple[float, float]


@dataclass(frozen=True)
class VectorPath:
    # Gerber 去铜（clear）与 DXF 的 FRAME 共用次级绘制通道，保留两者相对主体的层次。
    layer_kind: str
    points: Tuple[Point, ...]
    filled: bool = False


@dataclass(frozen=True)
class VectorScene:
    bounds: Tuple[float, float, float, float]
    paths: Tuple[VectorPath, ...]
    points: Tuple[Tuple[str, float, float], ...] = ()
    markers: Tuple[Point, ...] = ()


def _layer_kind(properties) -> str:
    layer = str(getattr(properties, "layer", "") or "").strip().upper()
    return "frame" if layer == "FRAME" else "content"


def _point(value) -> Point:
    return float(value.x), float(value.y)


def _closed_points(values: Iterable) -> Tuple[Point, ...]:
    if hasattr(values, "vertices"):
        values = values.vertices()
    result = tuple(_point(value) for value in values)
    if len(result) >= 2 and result[0] != result[-1]:
        return result + (result[0],)
    return result


class _VectorBackend(Backend):
    def __init__(self, flatten_distance: float):
        super().__init__()
        self.flatten_distance = float(flatten_distance)
        self.paths: List[VectorPath] = []
        self.points: List[Tuple[str, float, float]] = []

    def set_background(self, color) -> None:
        return None

    def clear(self) -> None:
        self.paths[:] = []
        self.points[:] = []

    def draw_point(self, pos, properties) -> None:
        x, y = _point(pos)
        self.points.append((_layer_kind(properties), x, y))

    def draw_line(self, start, end, properties) -> None:
        self.paths.append(VectorPath(
            _layer_kind(properties), (_point(start), _point(end)), False))

    def draw_solid_lines(self, lines, properties) -> None:
        for start, end in lines:
            if start.isclose(end):
                self.draw_point(start, properties)
            else:
                self.draw_line(start, end, properties)

    def draw_path(self, path, properties) -> None:
        points = tuple(_point(value) for value in path.flattening(
            distance=self.flatten_distance))
        if len(points) >= 2:
            self.paths.append(VectorPath(_layer_kind(properties), points, False))

    def draw_filled_polygon(self, points, properties) -> None:
        values = _closed_points(points)
        if len(values) >= 3:
            self.paths.append(VectorPath(_layer_kind(properties), values, True))

    def draw_filled_paths(self, paths, properties) -> None:
        for path in paths:
            self.draw_filled_polygon(
                path.flattening(distance=self.flatten_distance), properties)

    def finalize(self) -> None:
        return None


def _scene_bounds(paths: Iterable[VectorPath],
                  points: Iterable[Tuple[str, float, float]],
                  markers: Iterable[Point] = ()):
    coordinates = [(x, y) for path in paths for x, y in path.points]
    coordinates.extend((x, y) for _kind, x, y in points)
    coordinates.extend((float(x), float(y)) for x, y in markers)
    if not coordinates:
        raise ValueError("图形中没有可绘制的矢量图元")
    xmin = min(value[0] for value in coordinates)
    ymin = min(value[1] for value in coordinates)
    xmax = max(value[0] for value in coordinates)
    ymax = max(value[1] for value in coordinates)
    if xmax - xmin == 0:
        xmin -= 0.5
        xmax += 0.5
    if ymax - ymin == 0:
        ymin -= 0.5
        ymax += 0.5
    return float(xmin), float(ymin), float(xmax), float(ymax)


def extract_vector_scene(doc, flatten_distance: float = 0.05,
                         markers: Iterable[Point] = ()) -> VectorScene:
    """Extract modelspace entities into immutable vector data."""
    if flatten_distance <= 0:
        raise ValueError("flatten_distance 必须大于 0")
    collector = _VectorBackend(flatten_distance)
    context = RenderContext(doc)
    Frontend(context, collector).draw_layout(doc.modelspace(), finalize=True)
    if not collector.paths and not collector.points:
        raise ValueError("图形中没有可绘制的矢量图元")
    paths = tuple(collector.paths)
    points = tuple(collector.points)
    marker_points = tuple((float(x), float(y)) for x, y in markers)
    return VectorScene(_scene_bounds(paths, points, marker_points), paths,
                       points, marker_points)


def collect_issue_markers(issues, per_issue_limit: int = 50) -> Tuple[Point, ...]:
    """Flatten issue points, preserving order while removing overlaps."""
    limit = max(0, int(per_issue_limit))
    seen = set()
    markers = []
    for issue in issues or ():
        for point in (getattr(issue, "points", ()) or ())[:limit]:
            value = (float(point[0]), float(point[1]))
            key = (round(value[0], 4), round(value[1], 4))
            if key in seen:
                continue
            seen.add(key)
            markers.append(value)
    return tuple(markers)


_FLASH_CIRCLE_VERTICES = {
    count: tuple((math.cos(math.tau * i / count), math.sin(math.tau * i / count))
                 for i in range(count))
    for count in (8, 12)
}


def _gerber_arc_points(start: Point, end: Point, offset: Point,
                       clockwise: bool) -> Tuple[Point, ...]:
    radius = math.hypot(*offset)
    chord = math.hypot(end[0] - start[0], end[1] - start[1])
    if radius <= 1e-6:
        return (start,) if chord <= 1e-6 else (start, end)
    cx, cy = start[0] + offset[0], start[1] + offset[1]
    start_angle = math.atan2(-offset[1], -offset[0])
    if chord <= 1e-9:
        end = start
        sweep = -math.tau if clockwise else math.tau
        steps = 16
    else:
        end_angle = math.atan2(end[1] - cy, end[0] - cx)
        sweep = (end_angle - start_angle) % math.tau
        if clockwise:
            sweep = -((start_angle - end_angle) % math.tau)
        steps = max(4, min(32, math.ceil(abs(sweep) / (math.pi / 12.0))))
    angles = (start_angle + sweep * i / steps for i in range(1, steps))
    return (start,) + tuple((cx + radius * math.cos(angle), cy + radius * math.sin(angle))
                            for angle in angles) + (end,)


def _gerber_region_points(region, scale: float) -> Tuple[Point, ...]:
    outline = tuple((x * scale, y * scale) for x, y in region.outline)
    if not outline:
        return ()
    points = [outline[0]]
    for index, end in enumerate(outline[1:]):
        arc = region.arc_centers[index] if index < len(region.arc_centers) else None
        if arc is None:
            points.append(end)
        else:
            clockwise, (dx, dy) = arc
            points.extend(_gerber_arc_points(points[-1], end,
                                             (dx * scale, dy * scale), clockwise)[1:])
    if len(points) < 3:
        return ()
    if points[-1] != points[0]:
        points.append(points[0])
    return tuple(points)


def _gerber_flash_points(aperture, center: Point, scale: float) -> Tuple[Point, ...]:
    from gerbonara.apertures import CircleAperture, ObroundAperture, RectangleAperture

    x, y = center
    if isinstance(aperture, CircleAperture):
        radius = aperture.diameter * scale / 2.0
        vertices = _FLASH_CIRCLE_VERTICES[8 if radius <= 0.12 else 12]
        points = tuple((x + dx * radius, y + dy * radius) for dx, dy in vertices)
        return points + (points[0],)
    if not isinstance(aperture, (RectangleAperture, ObroundAperture)):
        return ()

    half_w, half_h = aperture.w * scale / 2.0, aperture.h * scale / 2.0
    vertices = ((-half_w, -half_h), (half_w, -half_h),
                (half_w, half_h), (-half_w, half_h))
    if isinstance(aperture, ObroundAperture):
        long, short = max(half_w, half_h), min(half_w, half_h)
        cut = short * (math.sqrt(2.0) - 1.0)
        vertices = ((long, cut), (long - cut, short), (-long + cut, short), (-long, cut),
                    (-long, -cut), (-long + cut, -short), (long - cut, -short), (long, -cut))
        if half_h > half_w:
            vertices = tuple((-dy, dx) for dx, dy in vertices)

    rotation = aperture.rotation or 0.0  # gerbonara 使用顺时针弧度。
    if rotation:
        cos_angle, sin_angle = math.cos(rotation), math.sin(rotation)
        points = tuple((x + dx * cos_angle + dy * sin_angle,
                        y - dx * sin_angle + dy * cos_angle) for dx, dy in vertices)
    else:
        points = tuple((x + dx, y + dy) for dx, dy in vertices)
    return points + (points[0],)


def _gerber_box_points(obj, unit) -> Tuple[Point, ...]:
    box = obj.bounding_box(unit=unit)
    if box is None:
        return ()
    (xmin, ymin), (xmax, ymax) = box
    if None in (xmin, ymin, xmax, ymax):
        return ()
    return (xmin, ymin), (xmax, ymin), (xmax, ymax), (xmin, ymax), (xmin, ymin)


def extract_gerber_vector_scene(gerber_file, markers: Iterable[Point] = ()) -> VectorScene:
    """将 Gerber 图元转换为毫米坐标，去铜对象用轮廓区分。"""
    from gerbonara.graphic_objects import Arc, Flash, Line, Region
    from gerbonara.utils import MM

    objects = gerber_file.objects
    units = {obj.unit for obj in objects}
    scale_map = {unit: float(MM.convert_from(unit, 1.0)) for unit in units if unit is not None}
    paths = []
    points = []
    xmin = ymin = math.inf
    xmax = ymax = -math.inf
    marker_points = tuple((float(x), float(y)) for x, y in markers)
    for x, y in marker_points:
        xmin, ymin = min(xmin, x), min(ymin, y)
        xmax, ymax = max(xmax, x), max(ymax, y)

    for obj in objects:
        scale = scale_map.get(obj.unit, 1.0)
        dark = bool(obj.polarity_dark)
        layer_kind = "content" if dark else "frame"
        filled = False
        if isinstance(obj, (Line, Arc)):
            start = (obj.x1 * scale, obj.y1 * scale)
            end = (obj.x2 * scale, obj.y2 * scale)
            if isinstance(obj, Arc):
                vertices = _gerber_arc_points(start, end, (obj.cx * scale, obj.cy * scale),
                                              obj.clockwise)
            elif math.hypot(end[0] - start[0], end[1] - start[1]) <= 1e-6:
                vertices = (start,)
            else:
                vertices = (start, end)
        elif isinstance(obj, Region):
            vertices = _gerber_region_points(obj, scale)
            filled = dark
        elif isinstance(obj, Flash):
            center = (obj.x * scale, obj.y * scale)
            vertices = _gerber_flash_points(obj.aperture, center, scale)
            if vertices:
                filled = dark
            else:
                vertices = _gerber_box_points(obj, MM) or (center,)
        else:
            vertices = _gerber_box_points(obj, MM)

        if len(vertices) > 1:
            paths.append(VectorPath(layer_kind, vertices, filled))
        elif vertices:
            x, y = vertices[0]
            points.append((layer_kind, x, y))
        for x, y in vertices:
            if x < xmin:
                xmin = x
            if x > xmax:
                xmax = x
            if y < ymin:
                ymin = y
            if y > ymax:
                ymax = y

    if not paths and not points:
        raise ValueError("Gerber 图形中没有可绘制的矢量图元")
    if xmin == xmax:
        xmin, xmax = xmin - 0.5, xmax + 0.5
    if ymin == ymax:
        ymin, ymax = ymin - 0.5, ymax + 0.5
    return VectorScene((xmin, ymin, xmax, ymax), tuple(paths), tuple(points), marker_points)


def load_gerber_vector_scene(path: Path, issues=()) -> VectorScene:
    """读取 Gerber 文件并生成带异常标记的矢量场景。"""
    from gerbonara import GerberFile

    from .checks.dxf_io import _ensure_gerbonara_moire_support

    _ensure_gerbonara_moire_support()
    return extract_gerber_vector_scene(GerberFile.open(path), collect_issue_markers(issues))


def load_file_vector_scene(path: Path, issues=(),
                           flatten_distance: float = 0.05) -> VectorScene:
    """Read a DXF or Gerber file and extract its vector scene with issue markers."""
    path = Path(path)
    if path.suffix.lower() == config.GERBER_EXT:
        return load_gerber_vector_scene(path, issues=issues)

    from core import checks

    doc, dxf_error = checks.load_dxf(path)
    if dxf_error is not None:
        if isinstance(dxf_error, BaseException):
            raise dxf_error
        raise RuntimeError(str(dxf_error))
    if doc is None:
        raise RuntimeError("DXF 解析失败")
    markers = collect_issue_markers(issues)
    return extract_vector_scene(doc, flatten_distance=flatten_distance,
                                markers=markers)


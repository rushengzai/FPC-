"""Qt-free extraction of a DXF document into a small 2D vector scene."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Tuple

from ezdxf.addons.drawing import Frontend, RenderContext
from ezdxf.addons.drawing.backend import Backend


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


def load_file_vector_scene(path: Path, issues=(),
                           flatten_distance: float = 0.05) -> VectorScene:
    """Read a DXF file and extract its vector scene with issue markers."""
    from core import checks

    doc, dxf_error = checks.load_dxf(Path(path))
    if dxf_error is not None:
        if isinstance(dxf_error, BaseException):
            raise dxf_error
        raise RuntimeError(str(dxf_error))
    if doc is None:
        raise RuntimeError("DXF 解析失败")
    markers = collect_issue_markers(issues)
    return extract_vector_scene(doc, flatten_distance=flatten_distance,
                                markers=markers)


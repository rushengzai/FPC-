"""Native Qt Quick vector canvas for an in-memory DXF scene."""

from __future__ import annotations

from PySide2.QtCore import QObject, QPointF, Property, Qt, Signal, Slot
from PySide2.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide2.QtQuick import QQuickPaintedItem
from PySide2.QtQml import qmlRegisterType


_REGISTERED = False


class DxfCanvas(QQuickPaintedItem):
    sceneChanged = Signal()
    viewChanged = Signal()
    darkBackgroundChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAntialiasing(True)
        self.setRenderTarget(QQuickPaintedItem.Image)
        self._bridge = None
        self._scene_key = ""
        self._revision = 0
        self._dark_background = True
        self._scene = None
        self._zoom = 1.0
        self._pan_x = 0.0
        self._pan_y = 0.0
        self._frame_stroke_path = QPainterPath()
        self._content_stroke_path = QPainterPath()
        self._frame_fill_path = QPainterPath()
        self._content_fill_path = QPainterPath()
        self._frame_points = ()
        self._content_points = ()
        self._markers = ()
        self.widthChanged.connect(self.update)
        self.heightChanged.connect(self.update)

    @Property(QObject, notify=sceneChanged)
    def bridge(self):
        return self._bridge

    @bridge.setter
    def bridge(self, value):
        if self._bridge is value:
            return
        self._bridge = value
        self._reload_scene()

    @Property(str, notify=sceneChanged)
    def sceneKey(self):
        return self._scene_key

    @sceneKey.setter
    def sceneKey(self, value):
        value = str(value or "")
        if value == self._scene_key:
            return
        self._scene_key = value
        self._reload_scene()

    @Property(int, notify=sceneChanged)
    def revision(self):
        return self._revision

    @revision.setter
    def revision(self, value):
        value = int(value)
        if value == self._revision:
            return
        self._revision = value
        self._reload_scene()

    @Property(bool, notify=darkBackgroundChanged)
    def darkBackground(self):
        return self._dark_background

    @darkBackground.setter
    def darkBackground(self, value):
        value = bool(value)
        if value == self._dark_background:
            return
        self._dark_background = value
        self.darkBackgroundChanged.emit()
        self.update()

    @Property(bool, notify=sceneChanged)
    def hasScene(self):
        return self._scene is not None

    @Property(float, notify=viewChanged)
    def zoom(self):
        return self._zoom

    def _reload_scene(self):
        scene = None
        bridge = self._bridge
        if bridge is not None and self._scene_key:
            getter = getattr(bridge, "get_vector_scene", None)
            if getter is not None:
                scene = getter(self._scene_key)
        self._scene = scene
        self._compile_scene(scene)
        self._zoom = 1.0
        self._pan_x = 0.0
        self._pan_y = 0.0
        self.sceneChanged.emit()
        self.viewChanged.emit()
        self.update()

    def _compile_scene(self, scene):
        self._frame_stroke_path = QPainterPath()
        self._content_stroke_path = QPainterPath()
        self._frame_fill_path = QPainterPath()
        self._content_fill_path = QPainterPath()
        self._frame_points = ()
        self._content_points = ()
        self._markers = ()
        if scene is None:
            return
        for vector_path in scene.paths:
            stroke = (self._frame_stroke_path if vector_path.layer_kind == "frame"
                      else self._content_stroke_path)
            fill = (self._frame_fill_path if vector_path.layer_kind == "frame"
                    else self._content_fill_path)
            points = vector_path.points
            if not points:
                continue
            stroke.moveTo(points[0][0], points[0][1])
            for x, y in points[1:]:
                stroke.lineTo(x, y)
            if vector_path.filled:
                fill.moveTo(points[0][0], points[0][1])
                for x, y in points[1:]:
                    fill.lineTo(x, y)
                fill.closeSubpath()
        self._frame_points = tuple((x, y) for kind, x, y in scene.points
                                   if kind == "frame")
        self._content_points = tuple((x, y) for kind, x, y in scene.points
                                     if kind != "frame")
        self._markers = tuple((float(x), float(y))
                              for x, y in (getattr(scene, "markers", ()) or ()))

    @staticmethod
    def _clamp_zoom(value):
        return max(0.5, min(50.0, float(value)))

    def _base_scale(self):
        if self._scene is None or self.width() <= 0 or self.height() <= 0:
            return 1.0
        xmin, ymin, xmax, ymax = self._scene.bounds
        scene_width = max(xmax - xmin, 1e-9)
        scene_height = max(ymax - ymin, 1e-9)
        pad = max(min(float(self.width()), float(self.height())) * 0.08, 12.0)
        available_width = max(float(self.width()) - 2.0 * pad, 1.0)
        available_height = max(float(self.height()) - 2.0 * pad, 1.0)
        return min(available_width / scene_width, available_height / scene_height)

    def _world_to_screen(self, x, y):
        xmin, ymin, xmax, ymax = self._scene.bounds
        cx = (xmin + xmax) / 2.0
        cy = (ymin + ymax) / 2.0
        scale = self._base_scale() * self._zoom
        return (self.width() / 2.0 + self._pan_x + (x - cx) * scale,
                self.height() / 2.0 + self._pan_y - (y - cy) * scale)

    @staticmethod
    def _pen(color, width):
        pen = QPen(QColor(color))
        pen.setWidthF(float(width))
        pen.setCosmetic(True)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        return pen

    def _paint_path(self, painter, path, pen, brush=None):
        painter.setPen(pen)
        if brush is not None:
            painter.setBrush(brush)
        else:
            painter.setBrush(Qt.NoBrush)
        painter.drawPath(path)

    def paint(self, painter):
        background = QColor("#161A17") if self._dark_background else QColor("#F6F8F5")
        painter.fillRect(self.boundingRect(), background)
        if self._scene is None or self.width() <= 0 or self.height() <= 0:
            return
        xmin, ymin, xmax, ymax = self._scene.bounds
        cx = (xmin + xmax) / 2.0
        cy = (ymin + ymax) / 2.0
        scale = self._base_scale() * self._zoom
        painter.save()
        painter.translate(self.width() / 2.0 + self._pan_x,
                          self.height() / 2.0 + self._pan_y)
        painter.scale(scale, -scale)
        painter.translate(-cx, -cy)
        content_color = "#F4F7F2" if self._dark_background else "#1F2420"
        frame_color = "#4ADE80" if self._dark_background else "#0F766E"
        content_fill = QColor(244, 247, 242, 42) if self._dark_background else QColor(31, 36, 32, 36)
        frame_fill = QColor(74, 222, 128, 20) if self._dark_background else QColor(15, 118, 110, 20)
        self._paint_path(painter, self._content_fill_path,
                         self._pen(content_color, 1.25), content_fill)
        self._paint_path(painter, self._frame_fill_path,
                         self._pen(frame_color, 1.6), frame_fill)
        self._paint_path(painter, self._content_stroke_path,
                         self._pen(content_color, 1.25))
        self._paint_path(painter, self._frame_stroke_path,
                         self._pen(frame_color, 1.6))
        painter.restore()
        painter.setBrush(Qt.NoBrush)
        for x, y in self._content_points:
            sx, sy = self._world_to_screen(x, y)
            painter.setPen(self._pen(content_color, 1.25))
            painter.drawEllipse(QPointF(sx, sy), 2.0, 2.0)
        for x, y in self._frame_points:
            sx, sy = self._world_to_screen(x, y)
            painter.setPen(self._pen(frame_color, 1.6))
            painter.drawEllipse(QPointF(sx, sy), 2.0, 2.0)
        marker_color = "#FF5A5F" if self._dark_background else "#DC2626"
        marker_glow = (QColor(255, 90, 95, 36) if self._dark_background
                       else QColor(220, 38, 38, 30))
        for x, y in self._markers:
            sx, sy = self._world_to_screen(x, y)
            painter.setPen(self._pen(marker_color, 2.2))
            painter.setBrush(marker_glow)
            painter.drawEllipse(QPointF(sx, sy), 11.0, 11.0)
            painter.setBrush(Qt.NoBrush)
            painter.setPen(self._pen(marker_color, 1.2))
            painter.drawLine(QPointF(sx - 3.5, sy), QPointF(sx + 3.5, sy))
            painter.drawLine(QPointF(sx, sy - 3.5), QPointF(sx, sy + 3.5))

    @Slot()
    def resetView(self):
        self._zoom = 1.0
        self._pan_x = 0.0
        self._pan_y = 0.0
        self.viewChanged.emit()
        self.update()

    @Slot(float, float, float)
    def zoomBy(self, factor, anchor_x, anchor_y):
        factor = float(factor)
        if factor <= 0:
            return
        old_zoom = self._zoom
        new_zoom = self._clamp_zoom(old_zoom * factor)
        ratio = new_zoom / old_zoom
        self._pan_x = (float(anchor_x) - self.width() / 2.0) * (1.0 - ratio) + self._pan_x * ratio
        self._pan_y = (float(anchor_y) - self.height() / 2.0) * (1.0 - ratio) + self._pan_y * ratio
        self._zoom = new_zoom
        self.viewChanged.emit()
        self.update()

    @Slot(float)
    def zoomAtCenter(self, factor):
        self.zoomBy(float(factor), self.width() / 2.0, self.height() / 2.0)

    @Slot(float, float)
    def panBy(self, dx, dy):
        self._pan_x += float(dx)
        self._pan_y += float(dy)
        self.viewChanged.emit()
        self.update()


def register_qml_types():
    global _REGISTERED
    if _REGISTERED:
        return
    qmlRegisterType(DxfCanvas, "FPCInspect", 1, 0, "DxfCanvas")
    _REGISTERED = True


"""Native Qt Quick vector canvas for an in-memory DXF scene."""

from __future__ import annotations

from math import ceil, hypot

from PySide2.QtCore import QObject, QPointF, Property, Qt, QTimer, Signal, Slot
from PySide2.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PySide2.QtQuick import QQuickPaintedItem
from PySide2.QtQml import qmlRegisterType


_REGISTERED = False


class DxfCanvas(QQuickPaintedItem):
    _CACHE_PATH_THRESHOLD = 2000
    _SETTLE_DELAY_MS = 120
    _ANTIALIAS_PATH_LIMIT = 30000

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
        self._heavy_scene = False
        self._cached_image = None
        self._cache_state = None
        self._interacting = False
        self._settle_timer = QTimer(self)
        self._settle_timer.setSingleShot(True)
        self._settle_timer.setTimerType(Qt.PreciseTimer)
        self._settle_timer.setInterval(self._SETTLE_DELAY_MS)
        self._settle_timer.timeout.connect(self._finish_interaction)
        self.widthChanged.connect(self._invalidate_cache)
        self.heightChanged.connect(self._invalidate_cache)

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
        self._invalidate_cache()
        self.darkBackgroundChanged.emit()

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
        self._invalidate_cache()
        self.sceneChanged.emit()
        self.viewChanged.emit()

    def _compile_scene(self, scene):
        self._frame_stroke_path = QPainterPath()
        self._content_stroke_path = QPainterPath()
        self._frame_fill_path = QPainterPath()
        self._content_fill_path = QPainterPath()
        self._frame_points = ()
        self._content_points = ()
        self._markers = ()
        self._heavy_scene = scene is not None and len(scene.paths) > self._CACHE_PATH_THRESHOLD
        if scene is None:
            return
        for vector_path in scene.paths:
            points = vector_path.points
            if not points:
                continue
            if vector_path.layer_kind == "frame":
                path = self._frame_fill_path if vector_path.filled else self._frame_stroke_path
            else:
                path = self._content_fill_path if vector_path.filled else self._content_stroke_path
            path.moveTo(*points[0])
            for x, y in points[1:]:
                path.lineTo(x, y)
            if vector_path.filled:
                path.closeSubpath()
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

    def _invalidate_cache(self):
        self._settle_timer.stop()
        self._interacting = False
        self._cached_image = None
        self._cache_state = None
        self.update()

    def _finish_interaction(self):
        self._interacting = False
        self.update()

    def _view_moved(self):
        if self._heavy_scene and self._cached_image is not None:
            self._interacting = True
            self._settle_timer.start()
        self.viewChanged.emit()
        self.update()

    def paint(self, painter):
        width, height = self.width(), self.height()
        background = QColor("#161A17" if self._dark_background else "#F6F8F5")
        if self._scene is None or width <= 0 or height <= 0:
            painter.fillRect(self.boundingRect(), background)
            return
        if self._heavy_scene:
            self._paint_cached_layer(painter, width, height, background)
        else:
            painter.fillRect(self.boundingRect(), background)
            self._render_vector_layer(painter, width, height, self._zoom, self._pan_x, self._pan_y)
        self._paint_markers(painter)

    def _paint_cached_layer(self, painter, width, height, background):
        # Qt Quick 可通过 painter 变换传入屏幕倍率；底图按实际设备像素生成。
        transform = painter.deviceTransform()
        dpr = max(hypot(transform.m11(), transform.m12()),
                  hypot(transform.m21(), transform.m22()))
        if dpr <= 0:
            return
        w_px, h_px = max(1, ceil(width * dpr)), max(1, ceil(height * dpr))
        state = (w_px, h_px, self._zoom, self._pan_x, self._pan_y, self._dark_background)
        image = self._cached_image
        compatible = (image is not None and self._cache_state[:2] == state[:2]
                      and image.devicePixelRatio() == dpr)
        if compatible and self._cache_state == state:
            painter.drawImage(QPointF(0, 0), image)
            return
        if compatible and self._interacting:
            painter.fillRect(self.boundingRect(), background)
            _, _, old_zoom, old_x, old_y, _ = self._cache_state
            ratio = self._zoom / old_zoom
            # 新旧视图的世界中心相同，左上角位移由两次投影之差确定。
            dx = width / 2 + self._pan_x - (width / 2 + old_x) * ratio
            dy = height / 2 + self._pan_y - (height / 2 + old_y) * ratio
            painter.save()
            painter.setRenderHint(QPainter.SmoothPixmapTransform, False)
            painter.translate(dx, dy)
            painter.scale(ratio, ratio)
            painter.drawImage(QPointF(0, 0), image)
            painter.restore()
            return

        image = QImage(w_px, h_px, QImage.Format_ARGB32_Premultiplied)
        if image.isNull():
            painter.fillRect(self.boundingRect(), background)
            self._render_vector_layer(painter, width, height, self._zoom, self._pan_x, self._pan_y)
            return
        image.setDevicePixelRatio(dpr)
        image.fill(background)
        layer = QPainter(image)
        try:
            self._render_vector_layer(layer, width, height, self._zoom, self._pan_x, self._pan_y)
        finally:
            layer.end()
        self._cached_image, self._cache_state = image, state
        painter.drawImage(QPointF(0, 0), image)

    def _render_vector_layer(self, painter, width, height, zoom, pan_x, pan_y):
        xmin, ymin, xmax, ymax = self._scene.bounds
        cx = (xmin + xmax) / 2.0
        cy = (ymin + ymax) / 2.0
        scale = self._base_scale() * zoom
        origin_x, origin_y = width / 2 + pan_x, height / 2 + pan_y
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, len(self._scene.paths) <= self._ANTIALIAS_PATH_LIMIT)
        painter.save()
        painter.translate(origin_x, origin_y)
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
        for points, color, pen_width in ((self._content_points, content_color, 1.25),
                                         (self._frame_points, frame_color, 1.6)):
            if not points:
                continue
            painter.setPen(self._pen(color, pen_width))
            for x, y in points:
                center = QPointF(origin_x + (x - cx) * scale, origin_y - (y - cy) * scale)
                painter.drawEllipse(center, 2.0, 2.0)
        painter.restore()

    def _paint_markers(self, painter):
        if not self._markers:
            return
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        marker_color = "#FF5A5F" if self._dark_background else "#DC2626"
        marker_glow = (QColor(255, 90, 95, 36) if self._dark_background
                       else QColor(220, 38, 38, 30))
        ring_pen = self._pen(marker_color, 2.2)
        cross_pen = self._pen(marker_color, 1.2)
        for x, y in self._markers:
            sx, sy = self._world_to_screen(x, y)
            painter.setPen(ring_pen)
            painter.setBrush(marker_glow)
            painter.drawEllipse(QPointF(sx, sy), 11.0, 11.0)
            painter.setBrush(Qt.NoBrush)
            painter.setPen(cross_pen)
            painter.drawLine(QPointF(sx - 3.5, sy), QPointF(sx + 3.5, sy))
            painter.drawLine(QPointF(sx, sy - 3.5), QPointF(sx, sy + 3.5))
        painter.restore()

    @Slot()
    def resetView(self):
        self._zoom = 1.0
        self._pan_x = 0.0
        self._pan_y = 0.0
        self._invalidate_cache()
        self.viewChanged.emit()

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
        self._view_moved()

    @Slot(float)
    def zoomAtCenter(self, factor):
        self.zoomBy(float(factor), self.width() / 2.0, self.height() / 2.0)

    @Slot(float, float)
    def panBy(self, dx, dy):
        self._pan_x += float(dx)
        self._pan_y += float(dy)
        self._view_moved()


def register_qml_types():
    global _REGISTERED
    if _REGISTERED:
        return
    qmlRegisterType(DxfCanvas, "FPCInspect", 1, 0, "DxfCanvas")
    _REGISTERED = True


"""通用小型控件：加载转圈动画。"""

from __future__ import annotations

from PySide2.QtCore import QRectF, Qt, QTimer
from PySide2.QtGui import QColor, QPainter, QPen
from PySide2.QtWidgets import QWidget


class Spinner(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._angle = 0
        self._timer = QTimer(self)
        self._timer.setInterval(70)
        self._timer.timeout.connect(self._tick)
        self.setFixedSize(22, 22)
        self.hide()

    def start(self):
        self.show()
        self._timer.start()

    def stop(self):
        self._timer.stop()
        self.hide()

    def _tick(self):
        self._angle = (self._angle + 30) % 360
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = min(self.width(), self.height()) - 4
        rect = QRectF((self.width() - r) / 2, (self.height() - r) / 2, r, r)
        pen = QPen(QColor("#2b7a78"), 3)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.drawArc(rect, self._angle * 16, 110 * 16)

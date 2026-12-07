"""Read-only projection of acknowledged WASD hold time."""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget
from mouse_events.adhd_strafe import LIMIT


class StrafePlot(QWidget):
    def __init__(self, snapshot, parent=None):
        super().__init__(parent)
        self.snapshot = snapshot
        self.setFixedHeight(126)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setToolTip("Estimate based on WASD hold duration, not screen coordinates. Collisions, camera angle and movement speed may cause drift.")

    def paintEvent(self, event):
        position, trace, keys = self.snapshot()
        painter = QPainter(self)
        painter.setFont(QFont("Segoe UI", 9))
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(12, 12, 100, 100)
        painter.setPen(QPen(QColor('#58636b'), 1))
        painter.setBrush(QColor(20, 22, 28, 140))
        painter.drawRoundedRect(box, 4, 4)
        painter.setPen(QPen(QColor('#424a52'), 1, Qt.PenStyle.DashLine))
        painter.drawLine(QPointF(62, 12), QPointF(62, 112))
        painter.drawLine(QPointF(12, 62), QPointF(112, 62))
        def point(value):
            return QPointF(62+max(-LIMIT,min(LIMIT,value[0]))/LIMIT*48,
                           62-max(-LIMIT,min(LIMIT,value[1]))/LIMIT*48)
        path = QPainterPath()
        if trace:
            path.moveTo(point(trace[0]))
            for value in trace[1:]:
                path.lineTo(point(value))
        painter.setPen(QPen(QColor('#668c83'), 1.4))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)
        painter.setBrush(QColor('#f1cf77'))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(point(position), 3, 3)
        painter.setPen(QColor('#c6cdd1'))
        painter.drawText(QRectF(127, 12, self.width()-132, 24), 'Sensor Sweep · 2D')
        painter.drawText(QRectF(127, 38, self.width()-132, 24), f'X: {position[0]:+.2f}   Y: {position[1]:+.2f}')
        painter.drawText(QRectF(127, 64, self.width()-132, 24), 'Keys: '+(' + '.join(keys) or '—'))
        painter.setPen(QColor('#858f99'))
        painter.drawText(QRectF(127, 90, self.width()-132, 24), 'Center: 0;0 · Time-based estimate')

"""Dibuja el icono: un sobre con franjas de correo aéreo. Uso: python packaging/icono.py"""

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PIL import Image
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPainterPath, QPen, QPolygonF

app = QGuiApplication([])
raiz = Path(__file__).parent
imagen = QImage(512, 512, QImage.Format.Format_ARGB32)
imagen.fill(Qt.GlobalColor.transparent)
p = QPainter(imagen)
p.setRenderHint(QPainter.RenderHint.Antialiasing)
sobre = QPainterPath()
sobre.addRoundedRect(QRectF(16, 92, 480, 328), 30, 30)
p.fillPath(sobre, QColor("#1D4F9C"))
p.setClipPath(sobre)
p.setPen(Qt.PenStyle.NoPen)
for n in range(-1, 7):
    p.setBrush(QColor("#CE2F3B" if n % 2 else "#FFFFFF"))
    x = 16 + n * 88
    p.drawPolygon(
        QPolygonF(
            [QPointF(x + 50, 352), QPointF(x + 94, 352), QPointF(x + 54, 420), QPointF(x + 10, 420)]
        )
    )
p.setPen(
    QPen(
        QColor("#FFFFFF"),
        30,
        Qt.PenStyle.SolidLine,
        Qt.PenCapStyle.RoundCap,
        Qt.PenJoinStyle.RoundJoin,
    )
)
p.setBrush(Qt.BrushStyle.NoBrush)
p.drawPolyline(QPolygonF([QPointF(52, 128), QPointF(256, 270), QPointF(460, 128)]))
p.end()
destino = raiz.parent / "src/trasluz/gui/icono.png"
imagen.scaled(256, 256, mode=Qt.TransformationMode.SmoothTransformation).save(str(destino))
Image.open(destino).save(raiz / "icono.ico", sizes=[(n, n) for n in (16, 24, 32, 48, 64, 128, 256)])

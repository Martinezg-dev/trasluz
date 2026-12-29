"""Animaciones de la ventana. Todas pasan por aquí, así que se apagan en un solo sitio."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QAbstractAnimation, QEasingCurve, QObject, Qt, QVariantAnimation
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QWidget

SUAVE = QEasingCurve.Type.OutCubic
ESTADO = {"activo": True}


def activo() -> bool:
    return ESTADO["activo"]


def ajustar(reducir: bool | None = None) -> None:
    """Sin preferencia propia, vale la del sistema."""
    if reducir is None:
        # Hay que conservar ``pistas``: al soltarlas, Qt da por borrado lo que cuelga de ellas.
        pistas = QApplication.styleHints()
        ayudas = pistas.accessibility() if hasattr(pistas, "accessibility") else None
        reducir = (
            hasattr(ayudas, "motionPreference")
            and ayudas.motionPreference() == Qt.MotionPreference.ReducedMotion
        )
    ESTADO["activo"] = not reducir


def animar(
    dueno: QObject,
    desde: float,
    hasta: float,
    duracion: int,
    paso: Callable[[float], None],
    fin: Callable[[], None] | None = None,
    curva: QEasingCurve.Type = SUAVE,
) -> QVariantAnimation | None:
    """Llama a ``paso`` con valores intermedios. Sin animaciones, va directo al final."""
    if not activo():
        paso(hasta)
        if fin:
            fin()
        return None
    animacion = QVariantAnimation(dueno)
    animacion.setStartValue(float(desde))
    animacion.setEndValue(float(hasta))
    animacion.setDuration(duracion)
    animacion.setEasingCurve(curva)
    animacion.valueChanged.connect(paso)
    if fin:
        animacion.finished.connect(fin)
    animacion.start(QAbstractAnimation.DeletionPolicy.DeleteWhenStopped)
    return animacion


class _Velo(QWidget):
    """Foto de lo que había antes, que se desvanece sobre lo nuevo."""

    def __init__(self, padre: QWidget, foto: QPixmap):
        super().__init__(padre)
        self.foto, self.opacidad = foto, 1.0
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setGeometry(padre.rect())

    def poner(self, valor: float) -> None:
        self.opacidad = valor
        self.update()

    def paintEvent(self, _evento) -> None:
        pintor = QPainter(self)
        pintor.setOpacity(self.opacidad)
        pintor.drawPixmap(0, 0, self.foto)


def fundir(pieza: QWidget, duracion: int = 150) -> None:
    """Se llama justo antes de cambiar el contenido de ``pieza``."""
    if not activo() or not pieza.isVisible() or pieza.size().isEmpty():
        return
    for anterior in pieza.findChildren(_Velo, options=Qt.FindChildOption.FindDirectChildrenOnly):
        anterior.hide()
        anterior.deleteLater()
    velo = _Velo(pieza, pieza.grab())
    velo.show()
    velo.raise_()
    animar(velo, 1.0, 0.0, duracion, velo.poner, velo.deleteLater)

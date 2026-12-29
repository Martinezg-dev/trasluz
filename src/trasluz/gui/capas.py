"""Capas que flotan sobre la ventana: foco del teclado, avisos breves y zona para soltar."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFrame,
    QGraphicsView,
    QHBoxLayout,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QTextEdit,
    QWidget,
)

from ..idioma import tr
from . import movimiento
from .estilo import color, tema
from .piezas import BotonIcono, etiqueta, pintar_franjas


class _Anillo(QWidget):
    def __init__(self, padre: QWidget):
        super().__init__(padre)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintEvent(self, _evento) -> None:
        pintor = QPainter(self)
        pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
        caja = QRectF(self.rect())
        for grosor, tono in ((4.5, tema.c.papel), (2.0, tema.c.azul)):
            pintor.setPen(QPen(color(tono), grosor))
            pintor.drawRoundedRect(caja.adjusted(2.5, 2.5, -2.5, -2.5), 7, 7)


class Foco(QObject):
    """Señala el elemento activo solo cuando la persona usa el teclado."""

    MARGEN = 5
    # Los campos de texto ya enseñan su foco, y la página del editor, sus tachones.
    PROPIOS = (QLineEdit, QPlainTextEdit, QTextEdit, QGraphicsView)
    TECLAS = {
        Qt.Key.Key_Tab,
        Qt.Key.Key_Backtab,
        Qt.Key.Key_Up,
        Qt.Key.Key_Down,
        Qt.Key.Key_Left,
        Qt.Key.Key_Right,
    }

    def __init__(self, app: QApplication):
        super().__init__(app)
        self.anillo: _Anillo | None = None
        self.con_teclado = False
        # Lo señalado puede moverse al desplazar o desplegar: se sigue mientras se vea.
        self.reloj = QTimer(self)
        self.reloj.setInterval(30)
        self.reloj.timeout.connect(self._seguir)
        app.installEventFilter(self)
        app.focusChanged.connect(lambda _antes, _ahora: self._seguir())

    def eventFilter(self, _objeto, evento) -> bool:
        if evento.type() == QEvent.Type.KeyPress and evento.key() in self.TECLAS:
            if not self.con_teclado:
                self.con_teclado = True
                QTimer.singleShot(0, self._seguir)
        elif evento.type() == QEvent.Type.MouseButtonPress and self.con_teclado:
            self.con_teclado = False
            self._seguir()
        return False

    def _zona(self, pieza: QWidget) -> QRect | None:
        """Lo que hay que rodear, en coordenadas de su ventana."""
        if isinstance(pieza, QAbstractItemView):
            fila = pieza.visualRect(pieza.currentIndex())
            pieza, zona = pieza.viewport(), fila & pieza.viewport().rect()
        else:
            zona = pieza.visibleRegion().boundingRect()
        if zona.isEmpty():
            return None
        return QRect(pieza.mapTo(pieza.window(), zona.topLeft()), zona.size())

    def _seguir(self) -> None:
        pieza = QApplication.focusWidget() if self.con_teclado else None
        zona = None
        if pieza and pieza.isVisible() and not isinstance(pieza, self.PROPIOS):
            zona = self._zona(pieza)
        if zona is None:
            if self.anillo:
                self.anillo.hide()
            if not self.con_teclado:
                self.reloj.stop()
            return
        if self.anillo is None or self.anillo.parent() is not pieza.window():
            if self.anillo:
                self.anillo.deleteLater()
            self.anillo = _Anillo(pieza.window())
            self.anillo.destroyed.connect(self._olvidar)
        self.anillo.setGeometry(zona.adjusted(-self.MARGEN, -self.MARGEN, self.MARGEN, self.MARGEN))
        self.anillo.show()
        self.anillo.raise_()
        self.reloj.start()

    def _olvidar(self) -> None:
        # La ventana que lo contenía se ha cerrado y se lo ha llevado.
        if self.anillo is not None and self.sender() is self.anillo:
            self.anillo = None


class Nota(QFrame):
    """Aviso breve que no interrumpe, con una acción opcional."""

    DURACION = 6000

    def __init__(self, padre: QWidget):
        super().__init__(padre)
        self.setObjectName("nota")
        self.hide()
        fila = QHBoxLayout(self)
        fila.setContentsMargins(18, 9, 9, 9)
        fila.setSpacing(12)
        self.texto = etiqueta("", "nota_texto")
        self.texto.setWordWrap(False)
        self.texto.setMinimumWidth(0)
        self.boton = QPushButton()
        self.boton.setObjectName("nota_boton")
        self.boton.setCursor(Qt.CursorShape.PointingHandCursor)
        self.boton.clicked.connect(self._pulsar)
        self.cerrar = BotonIcono("cerrar", tr("Cerrar aviso"), lado=16)
        self.cerrar.claro = True
        self.cerrar._pintar_icono()
        self.cerrar.clicked.connect(self.esconder)
        for pieza in (self.texto, self.boton, self.cerrar):
            fila.addWidget(pieza)
        self.accion: Callable[[], None] | None = None
        self.altura, self.margen = 0.0, 96  # deja a la vista la barra de abajo
        self.reloj = QTimer(self)
        self.reloj.setSingleShot(True)
        self.reloj.timeout.connect(self.esconder)
        padre.installEventFilter(self)

    def mostrar(
        self, texto: str, boton: str = "", accion: Callable[[], None] | None = None
    ) -> None:
        self.texto.setText(texto)
        self.boton.setText(boton)
        self.boton.setVisible(bool(boton))
        self.accion = accion
        self.adjustSize()
        self.show()
        self.raise_()
        movimiento.animar(self, 0.0, 1.0, 220, self._situar)
        self.reloj.start(self.DURACION)

    def _situar(self, altura: float | None = None) -> None:
        self.altura = self.altura if altura is None else altura
        padre = self.parentWidget()
        x = (padre.width() - self.width()) // 2
        y = padre.height() - round((self.height() + self.margen) * self.altura)
        self.move(QPoint(max(8, x), y))

    def _pulsar(self) -> None:
        accion, self.accion = self.accion, None
        self.esconder()
        if accion:
            accion()

    def esconder(self) -> None:
        self.reloj.stop()
        if self.isVisible():
            movimiento.animar(self, self.altura, 0.0, 160, self._situar, self._acabar)

    def _acabar(self) -> None:
        # Puede haber llegado otro aviso mientras este se iba.
        if not self.reloj.isActive():
            self.hide()

    def enterEvent(self, evento) -> None:
        self.reloj.stop()  # no desaparece mientras se lee
        super().enterEvent(evento)

    def leaveEvent(self, evento) -> None:
        if self.isVisible():
            self.reloj.start(self.DURACION // 2)
        super().leaveEvent(evento)

    def eventFilter(self, _objeto, evento) -> bool:
        if evento.type() == QEvent.Type.Resize and self.isVisible():
            self._situar()
        return False


class Soltar(QWidget):
    """Cubre el informe mientras se arrastra algo encima."""

    def __init__(self, padre: QWidget):
        super().__init__(padre)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.fuerza = 0.0
        self.hide()

    def marcar(self, si: bool) -> None:
        if si:
            self.setGeometry(self.parentWidget().rect())
            self.show()
            self.raise_()
            movimiento.animar(self, self.fuerza, 1.0, 140, self._poner)
        elif self.isVisible():
            movimiento.animar(self, self.fuerza, 0.0, 120, self._poner, self._acabar)

    def _acabar(self) -> None:
        if self.fuerza == 0:
            self.hide()

    def _poner(self, valor: float) -> None:
        self.fuerza = valor
        self.update()

    def paintEvent(self, _evento) -> None:
        pintor = QPainter(self)
        pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
        pintor.setOpacity(self.fuerza)
        caja = QRectF(self.rect())
        pintor.fillRect(caja, color(tema.c.papel, 0.93))
        fuera, dentro = QPainterPath(), QPainterPath()
        marco = caja.adjusted(18, 18, -18, -18)
        fuera.addRoundedRect(marco, 8, 8)
        dentro.addRect(marco.adjusted(14, 14, -14, -14))
        pintar_franjas(pintor, fuera.subtracted(dentro), marco)
        fuente = self.font()
        fuente.setPixelSize(30)
        fuente.setBold(True)
        pintor.setFont(fuente)
        pintor.setPen(color(tema.c.tinta))
        pintor.drawText(caja, Qt.AlignmentFlag.AlignCenter, tr("Suéltalo para añadirlo"))

"""Piezas propias de la ventana."""

from __future__ import annotations

import math
import re
from collections.abc import Iterable

from PySide6.QtCore import (
    QDate,
    QEasingCurve,
    QLocale,
    QPointF,
    QRectF,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QFont,
    QFontMetrics,
    QFontMetricsF,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
    QTextLayout,
    QTextOption,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..idioma import pendiente, tr
from ..motor import Arreglo, Gravedad, Hallazgo
from . import movimiento
from .estilo import color, icono, tema

TONOS = {Gravedad.ALTA: "rojo", Gravedad.MEDIA: "ambar", Gravedad.BAJA: ""}
NIVELES = {
    Gravedad.ALTA: ("parar", pendiente("Importante")),
    Gravedad.MEDIA: ("revisar", pendiente("Conviene revisarlo")),
    Gravedad.BAJA: ("menor", pendiente("Menor")),
}


def _partible(texto: str) -> str:
    """Permite cortar por cualquier sitio las palabras larguísimas, como rutas o claves."""
    return re.sub(r"\S{40,}", lambda m: "\u200b".join(m.group()), texto)


class Texto(QLabel):
    """Párrafo sin formato con aire entre líneas, algo que QLabel no permite ajustar."""

    INTERLINEA = 1.34

    def __init__(self, texto: str):
        super().__init__(texto)
        self.setTextFormat(Qt.TextFormat.PlainText)
        norma = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        norma.setHeightForWidth(True)
        self.setSizePolicy(norma)

    def _paso(self) -> float:
        medida = QFontMetricsF(self.font())
        grande = self.font().pixelSize() >= 26  # los titulares necesitan menos aire
        return medida.height() * (1.02 if grande else self.INTERLINEA / 1.15)

    def _componer(self, ancho: float) -> list[QTextLayout]:
        opcion = QTextOption(self.alignment() & Qt.AlignmentFlag.AlignHorizontal_Mask)
        modo = QTextOption.WrapMode
        opcion.setWrapMode(
            modo.WrapAtWordBoundaryOrAnywhere if self.wordWrap() else modo.ManualWrap
        )
        bloques, y, paso = [], 0.0, self._paso()
        for parrafo in self.text().split("\n"):
            bloque = QTextLayout(parrafo, self.font())
            bloque.setTextOption(opcion)
            bloque.beginLayout()
            while (linea := bloque.createLine()).isValid():
                linea.setLineWidth(max(1.0, ancho))
                linea.setPosition(QPointF(0, y + (paso - linea.height()) / 2))
                y += paso
            bloque.endLayout()
            bloques.append(bloque)
        return bloques

    def _alto(self, ancho: float) -> int:
        lineas = sum(b.lineCount() for b in self._componer(ancho))
        return math.ceil(lineas * self._paso())

    def hasHeightForWidth(self) -> bool:
        return self.wordWrap()

    def heightForWidth(self, ancho: int) -> int:
        self.ensurePolished()
        return self._alto(ancho)

    def sizeHint(self) -> QSize:
        self.ensurePolished()
        medida = QFontMetricsF(self.font())
        natural = max(medida.horizontalAdvance(t) for t in self.text().split("\n"))
        ancho = math.ceil(min(natural + 1, 560) if self.wordWrap() else natural + 1)
        return QSize(ancho, self._alto(ancho))

    def minimumSizeHint(self) -> QSize:
        if self.wordWrap():
            return QSize(1, math.ceil(self._paso()))
        return self.sizeHint()

    def paintEvent(self, _evento) -> None:
        pintor = QPainter(self)
        pintor.setPen(self.palette().color(self.foregroundRole()))
        sobra = max(0, self.height() - self._alto(self.width()))
        arriba = bool(self.alignment() & Qt.AlignmentFlag.AlignTop)
        origen = QPointF(0, 0 if arriba else sobra / 2)
        for bloque in self._componer(self.width()):
            bloque.draw(pintor, origen)


def etiqueta(texto: str, nombre: str = "", tono: str = "", copiar: bool = False) -> QLabel:
    """Texto sin formato: lo que venga del archivo nunca se interpreta como HTML."""
    pieza = QLabel(_partible(texto)) if copiar else Texto(texto)
    pieza.setTextFormat(Qt.TextFormat.PlainText)
    pieza.setWordWrap(True)
    pieza.setObjectName(nombre)
    pieza.setProperty("tono", tono)
    # Un texto largo sin espacios no debe ensanchar la ventana.
    pieza.setMinimumWidth(1)
    if copiar:
        pieza.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return pieza


def entonar(pieza: QWidget, tono: str) -> None:
    """Cambia el color de una pieza ya creada."""
    if pieza.property("tono") != tono:
        pieza.setProperty("tono", tono)
        pieza.style().unpolish(pieza)
        pieza.style().polish(pieza)
        pieza.update()


def pruebas(textos: Iterable[str]) -> QFrame:
    """Recuadro con lo encontrado, una línea por prueba. El texto se puede copiar."""
    marco = QFrame()
    marco.setObjectName("prueba")
    caja = QVBoxLayout(marco)
    caja.setContentsMargins(14, 10, 14, 11)
    caja.setSpacing(6)
    for texto in textos:
        caja.addWidget(etiqueta(texto, "prueba_texto", copiar=True))
    return marco


def separador() -> QFrame:
    linea = QFrame()
    linea.setObjectName("separador")
    return linea


class BotonIcono(QPushButton):
    """Botón con icono que se redibuja al cambiar de tema."""

    def __init__(self, dibujo: str, nombre: str, texto: str = "", lado: int = 20):
        super().__init__(texto)
        self.dibujo, self.lado = dibujo, lado
        self.claro = False  # sobre un fondo con los colores al revés
        self.setIconSize(QSize(lado, lado))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        if not texto:
            self.setObjectName("icono")
            self.setToolTip(nombre)
        self.setAccessibleName(nombre)
        self._pintar_icono()
        tema.cambiado.connect(self._pintar_icono)

    def poner(self, dibujo: str) -> None:
        self.dibujo = dibujo
        self._pintar_icono()

    def _pintar_icono(self) -> None:
        azul = bool(self.text()) and self.objectName() != "resumen"
        tono = tema.c.nota if self.claro else tema.c.azul if azul else tema.c.suave
        self.setIcon(icono(self.dibujo, tono, self.lado))


# ---------------------------------------------------------------- correo aéreo


def pintar_franjas(
    pintor: QPainter, zona: QPainterPath, caja: QRectF, avance: float = 0.0, ancho: float = 22.0
) -> None:
    """Franjas diagonales de un sobre de correo aéreo."""
    pintor.save()
    pintor.setClipPath(zona)
    pintor.setPen(Qt.PenStyle.NoPen)
    alto, salto = caja.height(), caja.height() * 0.55
    x, turno = caja.left() - salto - ancho * 5 + avance % (ancho * 4), 0
    while x < caja.right() + ancho:
        tinta = (tema.c.franja_roja, None, tema.c.franja_azul, None)[turno % 4]
        if tinta:
            pintor.setBrush(color(tinta))
            pintor.drawPolygon(
                QPolygonF(
                    [
                        QPointF(x + salto, caja.top()),
                        QPointF(x + salto + ancho, caja.top()),
                        QPointF(x + ancho, caja.top() + alto),
                        QPointF(x, caja.top() + alto),
                    ]
                )
            )
        x += ancho
        turno += 1
    pintor.restore()


class Franja(QWidget):
    """Tira de correo aéreo. Avanza mientras el programa trabaja."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(8)
        self.avance = 0.0
        self.reloj = QTimer(self)
        self.reloj.setInterval(33)
        self.reloj.timeout.connect(self._avanzar)

    def trabajar(self, si: bool) -> None:
        if si and not self.reloj.isActive() and movimiento.activo():
            self.reloj.start()
        elif not si:
            self.reloj.stop()

    def _avanzar(self) -> None:
        self.avance += 1.6
        self.update()

    def paintEvent(self, _evento) -> None:
        pintor = QPainter(self)
        pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
        caja = QRectF(self.rect())
        pintor.fillRect(caja, color(tema.c.papel))
        zona = QPainterPath()
        zona.addRect(caja)
        pintar_franjas(pintor, zona, caja, self.avance)


class Progreso(QWidget):
    """Barra de avance con las franjas del sobre."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(10)
        self.setAccessibleName(tr("Avance"))
        self.valor, self.avance = 0.0, 0.0
        self.destino = 0.0
        self.reloj = QTimer(self)
        self.reloj.setInterval(33)
        self.reloj.timeout.connect(self._avanzar)

    def poner(self, valor: float) -> None:
        if valor == self.destino:
            return
        self.destino = valor
        movimiento.animar(self, self.valor, valor, 260, self._mover)
        if movimiento.activo() and valor < 1:
            self.reloj.start()

    def _mover(self, valor: float) -> None:
        self.valor = valor
        self.setAccessibleDescription(f"{valor:.0%}")
        self.update()

    def _avanzar(self) -> None:
        if not self.isVisible():
            self.reloj.stop()
        self.avance += 1.2
        self.update()

    def paintEvent(self, _evento) -> None:
        pintor = QPainter(self)
        pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
        caja = QRectF(self.rect())
        carril, lleno = QPainterPath(), QPainterPath()
        carril.addRoundedRect(caja, 5, 5)
        pintor.fillPath(carril, color(tema.c.linea))
        if self.valor <= 0:
            return
        lleno.addRoundedRect(QRectF(0, 0, max(10.0, caja.width() * self.valor), 10), 5, 5)
        pintor.fillPath(lleno, color("#FFFFFF"))
        pintar_franjas(pintor, lleno, caja, self.avance, 14.0)


class Escaner(QWidget):
    """Hoja recorrida por una línea de luz mientras se revisa un archivo."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(168, 208)
        self.fase = 0.0
        self.reloj = QTimer(self)
        self.reloj.setInterval(16)
        self.reloj.timeout.connect(self._avanzar)
        if movimiento.activo():
            self.reloj.start()

    def _avanzar(self) -> None:
        self.fase = (self.fase + 0.0085) % 2
        self.update()

    def paintEvent(self, _evento) -> None:
        c = tema.c
        pintor = QPainter(self)
        pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
        hoja = QRectF(12, 6, 144, 190)
        pintor.setPen(QPen(color(c.borde), 1.5))
        pintor.setBrush(color(c.papel))
        pintor.drawRoundedRect(hoja, 4, 4)
        ida = self.fase if self.fase <= 1 else 2 - self.fase
        suave = ida * ida * (3 - 2 * ida)
        y = hoja.top() + 10 + suave * (hoja.height() - 20)
        pintor.setPen(Qt.PenStyle.NoPen)
        for n, largo in enumerate((74, 112, 104, 112, 60, 0, 112, 98, 108, 44)):
            if not largo:
                continue
            renglon = QRectF(hoja.left() + 16, hoja.top() + 20 + n * 16, largo, 6)
            cerca = max(0.0, 1 - abs(renglon.center().y() - y) / 26)
            pintor.setBrush(color(c.linea))
            pintor.drawRoundedRect(renglon, 2, 2)
            pintor.setBrush(color(c.azul, cerca * 0.75))
            pintor.drawRoundedRect(renglon, 2, 2)
        pluma = QPen(color(c.franja_roja), 2.5)
        pluma.setCapStyle(Qt.PenCapStyle.RoundCap)
        pintor.setPen(pluma)
        pintor.drawLine(QPointF(3, y), QPointF(165, y))


class Matasellos(QWidget):
    """Sello de correos que se estampa cuando un archivo queda listo."""

    LADO = 128

    def __init__(self, abajo: str, estampar: bool):
        super().__init__()
        self.abajo = abajo
        self.setFixedSize(self.LADO, self.LADO)
        self.setAccessibleName(tr("Revisado. {0}", abajo.capitalize()))
        self.fuerza = 1.0
        if estampar:
            movimiento.animar(self, 0.0, 1.0, 300, self._poner, curva=QEasingCurve.Type.OutQuart)

    def _poner(self, valor: float) -> None:
        self.fuerza = valor
        self.update()

    def _en_arco(
        self, pintor: QPainter, texto: str, radio: float, centro: float, giro: int
    ) -> None:
        """Escribe siguiendo un círculo. ``giro`` es 1 por arriba y -1 por abajo."""
        medida = QFontMetricsF(pintor.font())
        anchos = [medida.horizontalAdvance(letra) + 1.6 for letra in texto]
        angulo = centro - giro * math.degrees(sum(anchos) / radio) / 2
        for letra, ancho in zip(texto, anchos, strict=True):
            mitad = math.degrees(ancho / radio) / 2
            angulo += giro * mitad
            pintor.save()
            pintor.rotate(angulo)
            pintor.translate(0, -radio)
            if giro < 0:
                pintor.rotate(180)
            pintor.drawText(QPointF(-(ancho - 1.6) / 2, 0), letra)
            pintor.restore()
            angulo += giro * mitad

    def paintEvent(self, _evento) -> None:
        pintor = QPainter(self)
        pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
        pintor.translate(self.LADO / 2, self.LADO / 2)
        pintor.rotate(-12)
        tamano = 1.0 + (1 - self.fuerza) * 0.55
        pintor.scale(tamano * 0.92, tamano * 0.92)
        pintor.setOpacity(min(1.0, self.fuerza * 1.6) * 0.92)
        tinta = color(tema.c.verde)
        pintor.setBrush(Qt.BrushStyle.NoBrush)
        for radio, grosor in ((62, 2.4), (41, 1.4)):
            pintor.setPen(QPen(tinta, grosor))
            pintor.drawEllipse(QPointF(0, 0), radio, radio)
        fuente = QFont(self.font())
        fuente.setPixelSize(12)
        fuente.setBold(True)
        pintor.setFont(fuente)
        pintor.setPen(tinta)
        self._en_arco(pintor, tr("REVISADO"), 47, 0, 1)
        self._en_arco(pintor, self.abajo, 56, 180, -1)
        hoy, idioma = QDate.currentDate(), QLocale()
        mes = idioma.monthName(hoy.month(), QLocale.FormatType.ShortFormat).strip(".")
        for texto, lado, y in (
            (str(hoy.day()), 26, -17),
            (f"{mes.upper()} {hoy.year()}", 11, 12),
        ):
            fuente.setPixelSize(lado)
            pintor.setFont(fuente)
            caja = QRectF(-40, y - 14, 80, 32)
            pintor.drawText(caja, Qt.AlignmentFlag.AlignCenter, texto)


class Sobre(QWidget):
    """Zona donde se sueltan los archivos, dibujada como un sobre con su sello."""

    elegir = Signal()
    elegir_carpeta = Signal()
    BORDE = 15

    def __init__(self):
        super().__init__()
        self.encima = False
        self.trazo, self.avance = 0.0, 0.0
        self.luz, self.brillo = QPointF(150, 100), 0.0
        self.meta = QPointF(self.luz)
        self.carta: QPixmap | None = None  # lo que se ve al trasluz
        self.setMouseTracking(True)
        self.reloj = QTimer(self)
        self.reloj.setInterval(16)
        self.reloj.timeout.connect(self._avanzar)
        self.setMinimumSize(560, 300)
        self.setMaximumSize(720, 390)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        caja = QVBoxLayout(self)
        caja.setContentsMargins(56, 0, 56, 50)
        caja.setSpacing(6)
        self.titulo = etiqueta(tr("Suelta aquí lo que vas a enviar"), "grupo")
        self.boton = QPushButton(tr("Elegir archivos"))
        self.boton.setObjectName("principal")
        self.boton.setCursor(Qt.CursorShape.PointingHandCursor)
        self.boton.clicked.connect(self.elegir)
        caja.addStretch(1)
        caja.addWidget(self.titulo)
        self.ayuda = etiqueta(
            tr("Archivos o carpetas con fotos, PDF, Word, Excel y PowerPoint"), "suave"
        )
        caja.addWidget(self.ayuda)
        caja.addSpacing(16)
        carpeta = QPushButton(tr("Elegir carpeta"))
        carpeta.setCursor(Qt.CursorShape.PointingHandCursor)
        carpeta.clicked.connect(self.elegir_carpeta)
        botones = QHBoxLayout()
        botones.setSpacing(10)
        botones.addWidget(self.boton)
        botones.addWidget(carpeta)
        botones.addStretch(1)
        caja.addLayout(botones)
        tema.cambiado.connect(self._cambiar_tema)

    def marcar(self, encima: bool) -> None:
        self.encima = encima
        self.titulo.setText(
            tr("Suéltalo para revisarlo") if encima else tr("Suelta aquí lo que vas a enviar")
        )
        if encima and movimiento.activo():
            self.reloj.start()
        self.update()

    def _avanzar(self) -> None:
        if self.encima:
            self.avance += 0.8
        # La luz persigue al ratón en vez de saltar.
        self.luz += (self.meta - self.luz) * 0.14
        if not self.encima and (self.meta - self.luz).manhattanLength() < 0.5:
            self.reloj.stop()
        self.update()

    def showEvent(self, evento) -> None:
        super().showEvent(evento)
        if self.trazo:
            return
        # Una sola vez, al abrir el programa: la luz recorre el sobre y enseña qué lleva.
        if movimiento.activo():
            movimiento.animar(
                self, 0.0, 1.0, 2600, self._recorrer, curva=QEasingCurve.Type.InOutSine
            )
        else:
            self.trazo, self.brillo = 1.0, 1.0

    def _recorrer(self, valor: float) -> None:
        self.trazo = max(min(1.0, valor * 2.4), 0.001)
        if not self.reloj.isActive() and not self.underMouse():
            self.luz = QPointF(
                80 + valor * (self.width() - 230), 90 + valor * (self.height() - 210)
            )
            self.meta = QPointF(self.luz)
            self.brillo = min(1.0, valor * 6, (1 - valor) * 5 + 0.0)
        self.update()

    def _encender(self, si: bool) -> None:
        if movimiento.activo():
            movimiento.animar(self, self.brillo, 1.0 if si else 0.0, 260, self._brillar)

    def _brillar(self, valor: float) -> None:
        self.brillo = valor
        self.update()

    def enterEvent(self, evento) -> None:
        self.luz = self.meta = QPointF(evento.position())
        self._encender(True)
        super().enterEvent(evento)

    def leaveEvent(self, evento) -> None:
        self._encender(False)
        super().leaveEvent(evento)

    def mouseMoveEvent(self, evento) -> None:
        self.meta = QPointF(evento.position())
        # Volver a arrancar un reloj en marcha lo pone a cero: no llegaría a sonar nunca.
        if movimiento.activo() and not self.reloj.isActive():
            self.reloj.start()
        super().mouseMoveEvent(evento)

    def _escribir_carta(self) -> QPixmap:
        """Lo que hay dentro del sobre: texto normal y, entre líneas, lo que no debería ir."""
        densidad = self.devicePixelRatioF()
        carta = QPixmap(round(self.width() * densidad), round(self.height() * densidad))
        carta.setDevicePixelRatio(densidad)
        carta.fill(Qt.GlobalColor.transparent)
        pintor = QPainter(carta)
        pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
        fuente = QFont(self.font())
        fuente.setPixelSize(15)
        fuente.setWeight(QFont.Weight.DemiBold)
        pintor.setFont(fuente)
        medida = QFontMetricsF(fuente)

        def escribir(textos: list[str], x: float, y: float, fin_x: float, fin_y: float) -> None:
            """Los reparte por renglones y se deja los que no caben."""
            izquierda = x
            for texto in textos:
                ancho = medida.horizontalAdvance(texto)
                if x > izquierda and x + ancho > fin_x:
                    x, y = izquierda, y + 30
                if y > fin_y or izquierda + ancho > fin_x:
                    continue
                pintor.setPen(color(tema.c.rojo))
                pintor.drawText(QPointF(x, y), texto)
                x += ancho + 34

        # Ni debajo del título ni del sello: lo escondido no estorba a lo que se lee.
        escribir(
            [
                tr("Autor: Clara Inventada"),
                "40.41670, -3.70378",
                tr("Nos cuesta 8.000, bajar hasta 12.500"),
                tr("Hoja oculta: márgenes"),
                tr("Número de serie 00417"),
                tr("No decir que vamos con retraso"),
                tr("Borrador 7, última versión buena"),
            ],
            56,
            56,
            self.width() - 236,
            self.titulo.y() - 14,
        )
        ayuda = self.ayuda.x() + QFontMetricsF(self.ayuda.font()).horizontalAdvance(
            self.ayuda.text()
        )
        escribir(
            [tr("clara@example.com"), tr("Contraseña: verano2026"), tr("Página 3 borrada")],
            ayuda + 26,
            self.titulo.y() + 14,
            self.width() - 24,
            self.height() - 34,
        )
        pintor.end()
        return carta

    def _alumbrar(self, pintor: QPainter, dentro: QRectF) -> None:
        if self.brillo <= 0:
            return
        if self.carta is None or self.carta.deviceIndependentSize().toSize() != self.size():
            self.carta = self._escribir_carta()
        radio = 128.0
        halo = QRadialGradient(self.luz, radio)
        for parada, fuerza in ((0.0, 0.85), (0.55, 0.5), (1.0, 0.0)):
            halo.setColorAt(parada, color(tema.c.luz, fuerza * self.brillo))
        pintor.save()
        pintor.setClipRect(dentro)
        pintor.fillRect(dentro, halo)
        visto = QPixmap(self.carta)
        mascara = QPainter(visto)
        mascara.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        corte = QRadialGradient(self.luz, radio)
        corte.setColorAt(0.0, color("#000000", self.brillo))
        corte.setColorAt(0.5, color("#000000", 0.85 * self.brillo))
        corte.setColorAt(1.0, color("#000000", 0.0))
        mascara.fillRect(self.rect(), corte)
        mascara.end()
        pintor.drawPixmap(0, 0, visto)
        pintor.restore()

    def resizeEvent(self, evento) -> None:
        super().resizeEvent(evento)
        self.carta = None

    def _cambiar_tema(self) -> None:
        self.carta = None
        self.update()

    def paintEvent(self, _evento) -> None:
        c = tema.c
        pintor = QPainter(self)
        pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
        fuera = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        dentro = fuera.adjusted(self.BORDE, self.BORDE, -self.BORDE, -self.BORDE)
        silueta = QPainterPath()
        silueta.addRoundedRect(fuera, 6, 6)
        pintor.fillPath(silueta, color(c.papel))
        interior = QPainterPath()
        interior.addRect(dentro)
        pintar_franjas(pintor, silueta.subtracted(interior), fuera, self.avance)
        pintor.setPen(QPen(color(c.linea), 1))
        pintor.setBrush(Qt.BrushStyle.NoBrush)
        pintor.drawPath(silueta)
        self._alumbrar(pintor, dentro)
        self._sello(pintor, QRectF(dentro.right() - 104, dentro.top() + 24, 80, 96))
        if self.encima:
            pintor.setBrush(Qt.BrushStyle.NoBrush)
            pintor.setPen(QPen(color(c.azul), 2, Qt.PenStyle.DashLine))
            pintor.drawRoundedRect(dentro.adjusted(9, 9, -9, -9), 4, 4)

    def _sello(self, pintor: QPainter, caja: QRectF) -> None:
        """Sello dentado con una lupa sobre un documento."""
        c = tema.c
        papel, radio, paso = QPainterPath(), 2.6, 8.0
        papel.addRect(caja)
        mordiscos = QPainterPath()
        for n in range(int(caja.width() / paso) + 1):
            for y in (caja.top(), caja.bottom()):
                mordiscos.addEllipse(QPointF(caja.left() + n * paso, y), radio, radio)
        for n in range(1, int(caja.height() / paso)):
            for x in (caja.left(), caja.right()):
                mordiscos.addEllipse(QPointF(x, caja.top() + n * paso), radio, radio)
        # Matasellos: ondas que salen del sello.
        pintor.save()
        pintor.setClipRect(QRectF(caja.left() - 106, caja.top(), 110 * self.trazo, caja.height()))
        pintor.setBrush(Qt.BrushStyle.NoBrush)
        pintor.setPen(QPen(color(c.suave, 0.55), 1.6))
        for n in range(4):
            y = caja.top() + 30 + n * 11
            onda = QPainterPath(QPointF(caja.left() - 104, y))
            for m in range(4):
                x = caja.left() - 104 + m * 26
                onda.cubicTo(x + 9, y - 7, x + 17, y + 7, x + 26, y)
            pintor.drawPath(onda)
        pintor.restore()
        silueta = papel.subtracted(mordiscos)
        pintor.setPen(QPen(color(c.borde, 0.6), 1))
        pintor.setBrush(color(c.papel))
        pintor.drawPath(silueta)
        fondo = caja.adjusted(8, 8, -8, -8)
        pintor.fillRect(fondo, color(c.franja_azul))
        pintor.setPen(Qt.PenStyle.NoPen)
        blanco = color("#FFFFFF")
        pintor.setBrush(blanco)
        pagina = QRectF(fondo.left() + 13, fondo.top() + 12, 34, 46)
        pintor.drawRoundedRect(pagina, 2, 2)
        pintor.setBrush(color(c.franja_azul, 0.45))
        for n, ancho in enumerate((22, 16, 22, 12)):
            pintor.drawRect(QRectF(pagina.left() + 6, pagina.top() + 8 + n * 8, ancho, 2.6))
        centro = QPointF(fondo.left() + 41, fondo.top() + 48)
        pintor.setPen(QPen(blanco, 9, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        pintor.drawLine(centro + QPointF(9, 9), centro + QPointF(16, 17))
        pintor.setBrush(blanco)
        pintor.drawEllipse(centro, 13, 13)
        pintor.setPen(QPen(color(c.franja_roja), 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        pintor.drawLine(centro + QPointF(8, 8), centro + QPointF(16, 17))
        pintor.setBrush(color("#FFFFFF"))
        pintor.drawEllipse(centro, 10, 10)


# ---------------------------------------------------------------- estados


class Punto(QWidget):
    """Estado o gravedad: cada uno tiene su forma, no solo su color."""

    def __init__(self, estado: str = "espera", nombre: str = ""):
        super().__init__()
        self.setFixedSize(QSize(18, 18))
        self.poner(estado, nombre)

    def poner(self, estado: str, nombre: str = "") -> None:
        self.estado = estado
        self.setToolTip(nombre)
        self.setAccessibleName(nombre)
        self.update()

    def paintEvent(self, _evento) -> None:
        c = tema.c
        pintor = QPainter(self)
        pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
        tono = {
            "parar": c.rojo,
            "revisar": c.ambar,
            "incompleto": c.ambar,
            "nada": c.verde,
            "hecho": c.verde,
        }.get(self.estado, c.suave)
        pluma = QPen(color(tono), 2)
        pluma.setCapStyle(Qt.PenCapStyle.RoundCap)
        pluma.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        pintor.setPen(pluma)
        if self.estado in ("nada", "hecho"):
            pintor.drawPolyline(QPolygonF([QPointF(4, 9.5), QPointF(7.5, 13), QPointF(14, 5.5)]))
        elif self.estado == "parar":
            pintor.setBrush(color(tono))
            pintor.drawEllipse(QRectF(2, 2, 14, 14))
            pluma.setColor(color(c.papel))
            pintor.setPen(pluma)
            pintor.drawLine(QPointF(5.8, 9), QPointF(12.2, 9))
        elif self.estado == "error":
            pintor.drawLine(QPointF(5, 5), QPointF(13, 13))
            pintor.drawLine(QPointF(13, 5), QPointF(5, 13))
        elif self.estado == "espera":
            for x in (4, 9, 14):
                pintor.drawPoint(QPointF(x, 9))
        elif self.estado == "menor":
            pintor.setBrush(color(tono))
            pintor.drawEllipse(QPointF(9, 9), 2, 2)
        else:
            pintor.drawPolygon(QPolygonF([QPointF(9, 2.5), QPointF(16, 15), QPointF(2, 15)]))
            pintor.drawLine(QPointF(9, 7.5), QPointF(9, 10))
            pintor.drawPoint(QPointF(9, 12.7))


class Interruptor(QAbstractButton):
    """Interruptor con su estado escrito al lado: «Se queda» o «Se quita»."""

    ANCHO, ALTO = 42, 24

    def __init__(self, nombre: str, puesto: bool = False, si: str = "", no: str = ""):
        super().__init__()
        self.si, self.no = si or tr("Se quita"), no or tr("Se queda")
        self.setCheckable(True)
        self.setChecked(puesto)
        self.setAccessibleName(nombre)
        self.setToolTip(nombre)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.posicion = 1.0 if puesto else 0.0
        self.toggled.connect(self._cambiar)

    def _cambiar(self, puesto: bool) -> None:
        movimiento.animar(self, self.posicion, 1.0 if puesto else 0.0, 140, self._mover)

    def _mover(self, valor: float) -> None:
        self.posicion = valor
        self.update()

    def _letra(self):
        fuente = self.font()
        fuente.setPixelSize(14)
        return fuente

    def sizeHint(self) -> QSize:
        texto = max(QFontMetrics(self._letra()).horizontalAdvance(t) for t in (self.si, self.no))
        return QSize(texto + 10 + self.ANCHO + 6, self.ALTO + 6)

    def paintEvent(self, _evento) -> None:
        c = tema.c
        pintor = QPainter(self)
        pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            pintor.setOpacity(0.5)
        carril = QRectF(self.width() - self.ANCHO - 3, 3, self.ANCHO, self.ALTO)
        pintor.setFont(self._letra())
        pintor.setPen(color(c.tinta if self.isChecked() else c.suave))
        zona = QRectF(0, 0, carril.left() - 10, self.height())
        texto = self.si if self.isChecked() else self.no
        pintor.drawText(zona, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, texto)
        if self.isChecked():
            pintor.setPen(Qt.PenStyle.NoPen)
            pintor.setBrush(color(c.azul))
        else:
            pintor.setPen(QPen(color(c.borde), 1.5))
            pintor.setBrush(color(c.papel))
        borde = 0 if self.isChecked() else 0.75
        cuerpo = carril.adjusted(borde, borde, -borde, -borde)
        pintor.drawRoundedRect(cuerpo, cuerpo.height() / 2, cuerpo.height() / 2)
        x = carril.left() + 12 + self.posicion * (self.ANCHO - 24)
        pintor.setPen(Qt.PenStyle.NoPen)
        pintor.setBrush(color(c.sobre_azul if self.isChecked() else c.borde))
        radio = (8.5 if self.isDown() else 7) + 1.5 * self.posicion
        pintor.drawEllipse(QPointF(x, carril.center().y()), radio, radio)


# ---------------------------------------------------------------- filas del informe


class Cita(QLabel):
    """Primera prueba en una sola línea, recortada al ancho disponible."""

    def __init__(self, texto: str, tono: str = "", corte=Qt.TextElideMode.ElideRight):
        super().__init__()
        self.corte = corte
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setObjectName("cita")
        self.setProperty("tono", tono)
        self.setMinimumWidth(1)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.entero = texto
        self.setText(texto)

    def resizeEvent(self, evento) -> None:
        super().resizeEvent(evento)
        self._recortar()

    def poner(self, texto: str) -> None:
        self.entero = texto
        self._recortar()

    def _recortar(self) -> None:
        ancho = self.contentsRect().width()
        self.setText(self.fontMetrics().elidedText(self.entero, self.corte, ancho))


class Fila(QWidget):
    """Un hallazgo. Se despliega para leer la explicación y todas las pruebas."""

    cambiada = Signal(str, bool)

    def __init__(self, hallazgo: Hallazgo, elegido: bool | None = None, abierta: bool = False):
        """``elegido`` es None cuando no hay nada que decidir."""
        super().__init__()
        self.hallazgo = hallazgo
        self.interruptor: Interruptor | None = None
        decidir = hallazgo.arreglo is Arreglo.DECIDIR and elegido is not None
        todo = QVBoxLayout(self)
        todo.setContentsMargins(0, 10, 0, 14)
        todo.setSpacing(0)
        cabecera = QHBoxLayout()
        cabecera.setSpacing(12)
        simbolo, nivel = NIVELES[hallazgo.gravedad]
        cabecera.addWidget(Punto(simbolo, tr(nivel)))
        cabecera.addWidget(etiqueta(hallazgo.titulo, "hallazgo"), 1)
        if decidir:
            self.interruptor = Interruptor(hallazgo.accion, bool(elegido))
            self.interruptor.setAccessibleDescription(hallazgo.explicacion)
            self.interruptor.toggled.connect(lambda si: self.cambiada.emit(hallazgo.clave, si))
            cabecera.addWidget(self.interruptor)
        self.flecha = BotonIcono("abajo", "")
        self.flecha.setFixedSize(32, 32)
        self.flecha.clicked.connect(self.alternar)
        cabecera.addWidget(self.flecha)
        todo.addLayout(cabecera)

        texto = QVBoxLayout()
        texto.setContentsMargins(30, 0, 0, 0)
        self.cita = Cita("   ".join(hallazgo.pruebas[:2]))
        texto.addWidget(self.cita)
        self.detalle = QWidget()
        caja = QVBoxLayout(self.detalle)
        caja.setContentsMargins(0, 0, 0, 2)
        caja.setSpacing(10)
        caja.addWidget(etiqueta(hallazgo.explicacion, "suave"))
        if hallazgo.pruebas:
            caja.addWidget(pruebas(hallazgo.pruebas))
        texto.addWidget(self.detalle)
        todo.addLayout(texto)
        self.abrir(abierta)

    def abrir(self, si: bool) -> None:
        self.abierta = si
        self.detalle.setVisible(si)
        self.cita.setVisible(not si and bool(self.hallazgo.pruebas))
        self.flecha.poner("arriba" if si else "abajo")
        accion = tr("Ocultar detalles") if si else tr("Ver detalles")
        self.flecha.setToolTip(accion)
        self.flecha.setAccessibleName(tr("{0}: {1}", accion, self.hallazgo.titulo))

    def alternar(self) -> None:
        """Despliega o recoge moviendo el resto del informe poco a poco."""
        si, corta = not self.abierta, self.cita.sizeHint().height()
        if si:
            self.abrir(True)
            entera = self.detalle.layout().totalHeightForWidth(self.cita.width() or self.width())
            movimiento.animar(self, corta, entera, 170, self._estirar, self._soltar)
        else:
            entera = self.detalle.height()
            self.abierta = False
            movimiento.animar(self, entera, corta, 150, self._estirar, self._recoger)

    def _estirar(self, alto: float) -> None:
        self.detalle.setFixedHeight(round(alto))

    def _soltar(self) -> None:
        self.detalle.setMinimumHeight(0)
        self.detalle.setMaximumHeight(16777215)

    def _recoger(self) -> None:
        self._soltar()
        self.abrir(self.abierta)

    def mouseReleaseEvent(self, evento) -> None:
        # Toda la fila sirve para desplegar, no solo la flecha.
        if evento.button() == Qt.MouseButton.LeftButton and self.rect().contains(
            evento.position().toPoint()
        ):
            self.alternar()

    def mousePressEvent(self, evento) -> None:
        evento.accept()


class EnLista(QWidget):
    """Archivo en la lista lateral."""

    def __init__(self, nombre: str, dibujo: str):
        super().__init__()
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.dibujo = dibujo
        fila = QHBoxLayout(self)
        self.setMinimumHeight(60)
        fila.setContentsMargins(10, 9, 10, 9)
        fila.setSpacing(11)
        self.figura = QLabel()
        self.figura.setTextFormat(Qt.TextFormat.PlainText)
        fila.addWidget(self.figura)
        texto = QVBoxLayout()
        texto.setSpacing(3)
        titulo = Cita(nombre, corte=Qt.TextElideMode.ElideMiddle)
        titulo.setObjectName("en_lista")
        titulo.setMinimumHeight(20)
        self.estado = etiqueta(tr("Revisando…"), "pequeno")
        self.estado.setWordWrap(False)
        texto.addWidget(titulo)
        texto.addWidget(self.estado)
        fila.addLayout(texto, 1)
        self.punto = Punto()
        fila.addWidget(self.punto)
        self._pintar_icono()
        tema.cambiado.connect(self._pintar_icono)

    def _pintar_icono(self) -> None:
        self.figura.setPixmap(icono(self.dibujo, tema.c.suave, 22).pixmap(22, 22))

    def poner(self, estado: str, texto: str) -> None:
        self.punto.poner(estado, texto)
        self.estado.setText(texto)


class Tarjeta(QFrame):
    """Un archivo en el resumen. Se abre con el ratón o con el teclado."""

    abierta = Signal()

    def __init__(self, nombre: str, dibujo: str):
        super().__init__()
        self.setObjectName("tarjeta")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.nombre, self.dibujo = nombre, dibujo
        fila = QHBoxLayout(self)
        fila.setContentsMargins(12, 12, 12, 12)
        fila.setSpacing(14)
        self.figura = QLabel()
        self.figura.setTextFormat(Qt.TextFormat.PlainText)
        fila.addWidget(self.figura)
        texto = QVBoxLayout()
        texto.setSpacing(4)
        titulo = Cita(nombre, corte=Qt.TextElideMode.ElideMiddle)
        titulo.setObjectName("hallazgo")
        texto.addWidget(titulo)
        self.detalle = Cita("")
        texto.addWidget(self.detalle)
        # La misma altura con detalle o sin él: la lista no salta al terminar cada archivo.
        self.setMinimumHeight(66)
        fila.addLayout(texto, 1)
        self.situacion = etiqueta("", "pequeno")
        self.situacion.setWordWrap(False)
        self.situacion.setMinimumWidth(0)
        fila.addWidget(self.situacion)
        self.punto = Punto()
        fila.addWidget(self.punto)
        self._pintar_icono()
        tema.cambiado.connect(self._pintar_icono)

    def poner(self, detalle: str, simbolo: str, estado: str, tono: str) -> None:
        self.setAccessibleName(f"{self.nombre}. {estado}")
        self.detalle.poner(detalle)
        self.detalle.setVisible(bool(detalle))
        self.punto.poner(simbolo, estado)
        self.situacion.setText(estado)
        entonar(self.situacion, tono)

    def _pintar_icono(self) -> None:
        self.figura.setPixmap(icono(self.dibujo, tema.c.suave, 24).pixmap(24, 24))

    def mouseReleaseEvent(self, evento) -> None:
        if evento.button() == Qt.MouseButton.LeftButton and self.rect().contains(
            evento.position().toPoint()
        ):
            self.abierta.emit()

    def keyPressEvent(self, evento) -> None:
        if evento.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.abierta.emit()
        else:
            super().keyPressEvent(evento)

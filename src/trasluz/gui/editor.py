"""Editor para tachar zonas de un PDF o una foto."""

from __future__ import annotations

import copy
import math
from collections.abc import Callable

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QBrush, QImage, QKeySequence, QPainter, QPen, QShortcut
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGraphicsItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsView,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..idioma import tr
from ..motor.modelo import Vista, Zona, Zonas
from .estilo import CLARO, color, tema
from .piezas import BotonIcono, etiqueta

MINIMO = 4.0  # píxeles de la vista previa
TIRADOR = 7.0  # radio en pantalla para agarrar una esquina
HISTORIA = 100


def contar(zonas: Zonas) -> str:
    total = sum(map(len, zonas.values()))
    if not total:
        return tr("Sin tachones")
    paginas = sum(bool(lista) for lista in zonas.values())
    texto = tr("1 tachón") if total == 1 else tr("{0} tachones", total)
    return texto if paginas == 1 else tr("{0} en {1} páginas", texto, paginas)


class Tachon(QGraphicsRectItem):
    """Rectángulo negro que se mueve y se estira por las esquinas."""

    def __init__(self, caja: QRectF, limite: QRectF):
        super().__init__(caja)
        self.limite = limite
        self.setBrush(QBrush(color("#000000", 0.82)))
        self.setPen(QPen(Qt.PenStyle.NoPen))
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
        self.setCursor(Qt.CursorShape.SizeAllCursor)

    def escala(self) -> float:
        vistas = self.scene().views() if self.scene() else []
        return vistas[0].transform().m11() if vistas else 1.0

    def esquinas(self) -> list[QPointF]:
        r = self.rect()
        return [r.topLeft(), r.topRight(), r.bottomRight(), r.bottomLeft()]

    def esquina_en(self, punto: QPointF) -> int | None:
        radio = (TIRADOR + 3) / self.escala()
        for n, esquina in enumerate(self.esquinas()):
            if abs(esquina.x() - punto.x()) <= radio and abs(esquina.y() - punto.y()) <= radio:
                return n
        return None

    def boundingRect(self) -> QRectF:
        margen = (TIRADOR + 3) / self.escala()
        return self.rect().adjusted(-margen, -margen, margen, margen)

    def paint(self, pintor: QPainter, _opcion, _pieza=None) -> None:
        pintor.setPen(Qt.PenStyle.NoPen)
        pintor.setBrush(self.brush())
        pintor.drawRect(self.rect())
        if not self.isSelected():
            return
        pluma = QPen(color(CLARO.franja_roja), 2)
        pluma.setCosmetic(True)
        pintor.setPen(pluma)
        pintor.setBrush(Qt.BrushStyle.NoBrush)
        pintor.drawRect(self.rect())
        radio = TIRADOR * 0.65 / self.escala()
        pintor.setBrush(color("#FFFFFF"))
        for esquina in self.esquinas():
            pintor.drawEllipse(esquina, radio, radio)

    def poner(self, caja: QRectF) -> None:
        self.prepareGeometryChange()
        self.setRect(caja.normalized().intersected(self.limite))

    def mover(self, dx: float, dy: float) -> None:
        r, m = self.rect(), self.limite
        dx = min(max(dx, m.left() - r.left()), m.right() - r.right())
        dy = min(max(dy, m.top() - r.top()), m.bottom() - r.bottom())
        self.poner(r.translated(dx, dy))


class Pagina(QGraphicsItem):
    """Imagen de fondo. Se reduce con calidad para que la letra pequeña se lea al alejar."""

    def __init__(self, imagen: QImage):
        super().__init__()
        self.imagen, self.mini, self.escala = imagen, imagen, 1.0
        self.setZValue(-1)

    def boundingRect(self) -> QRectF:
        return QRectF(self.imagen.rect())

    def paint(self, pintor: QPainter, _opcion, _pieza=None) -> None:
        escala = min(1.0, pintor.worldTransform().m11() * pintor.device().devicePixelRatioF())
        if abs(escala - self.escala) > 0.002:
            self.escala = escala
            self.mini = self.imagen.scaled(
                max(1, round(self.imagen.width() * escala)),
                max(1, round(self.imagen.height() * escala)),
                Qt.AspectRatioMode.IgnoreAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        pintor.fillRect(self.boundingRect(), Qt.GlobalColor.white)
        pintor.drawImage(self.boundingRect(), self.mini, QRectF(self.mini.rect()))


class Mesa(QGraphicsView):
    """Página donde se dibujan los tachones."""

    cambiada = Signal()

    def __init__(self):
        super().__init__()
        self.escena = QGraphicsScene(self)
        self.setScene(self.escena)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setRenderHints(
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
        )
        self.setAccessibleName(tr("Página para tachar"))
        self.setAcceptDrops(False)
        self.palabras: list[tuple[str, float, float, float, float]] = []
        self.pagina = QRectF()
        self.origen: QPointF | None = None
        self.activo: Tachon | None = None
        self.esquina: int | None = None  # None: mover entero
        self.antes = QRectF()
        self.nuevo = False
        self.ajustada = True
        self._colorear()
        tema.cambiado.connect(self._colorear)

    def _colorear(self) -> None:
        self.setBackgroundBrush(color(tema.c.mesa))

    # ------------------------------------------------------------ contenido

    def poner(self, vista: Vista, zonas: list[Zona]) -> None:
        self.escena.clear()
        self.activo = None
        imagen = QImage.fromData(vista.imagen, "PNG")
        self.pagina = QRectF(0, 0, imagen.width(), imagen.height())
        self.escena.addItem(Pagina(imagen))
        self.escena.setSceneRect(self.pagina.adjusted(-24, -24, 24, 24))
        self.palabras = vista.palabras
        self.poner_zonas(zonas)
        if self.ajustada:
            self.ajustar()

    def poner_zonas(self, zonas: list[Zona]) -> None:
        for tachon in self.tachones():
            self.escena.removeItem(tachon)
        self.activo = None
        for zona in zonas:
            self.escena.addItem(Tachon(self._a_escena(zona), self.pagina))

    def vaciar(self) -> None:
        self.escena.clear()
        self.activo, self.palabras, self.pagina = None, [], QRectF()

    def tachones(self) -> list[Tachon]:
        return [e for e in self.escena.items() if isinstance(e, Tachon)]

    def zonas(self) -> list[Zona]:
        ancho, alto = self.pagina.width(), self.pagina.height()
        lista = []
        for tachon in reversed(self.tachones()):
            r = tachon.rect()
            lista.append((r.x() / ancho, r.y() / alto, r.width() / ancho, r.height() / alto))
        return lista

    def _a_escena(self, zona: Zona) -> QRectF:
        x, y, an, al = zona
        ancho, alto = self.pagina.width(), self.pagina.height()
        return QRectF(x * ancho, y * alto, an * ancho, al * alto)

    # ------------------------------------------------------------ tamaño

    def ajustar(self) -> None:
        self.ajustada = True
        if not self.pagina.isEmpty():
            self.fitInView(self.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def acercar(self, factor: float) -> None:
        actual = self.transform().m11()
        nuevo = min(max(actual * factor, 0.1), 6.0)
        self.ajustada = False
        self.scale(nuevo / actual, nuevo / actual)

    def resizeEvent(self, evento) -> None:
        super().resizeEvent(evento)
        if self.ajustada:
            self.ajustar()

    def wheelEvent(self, evento) -> None:
        if evento.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.setTransformationAnchor(self.ViewportAnchor.AnchorUnderMouse)
            self.acercar(math.pow(1.0015, evento.angleDelta().y()))
            self.setTransformationAnchor(self.ViewportAnchor.AnchorViewCenter)
            evento.accept()
        else:
            super().wheelEvent(evento)

    # ------------------------------------------------------------ ratón

    def _en_pagina(self, evento) -> QPointF:
        punto = self.mapToScene(evento.position().toPoint())
        return QPointF(
            min(max(punto.x(), 0.0), self.pagina.width()),
            min(max(punto.y(), 0.0), self.pagina.height()),
        )

    def _elegir(self, tachon: Tachon | None) -> None:
        self.escena.clearSelection()
        if tachon:
            tachon.setSelected(True)

    def mousePressEvent(self, evento) -> None:
        if evento.button() != Qt.MouseButton.LeftButton or self.pagina.isEmpty():
            super().mousePressEvent(evento)
            return
        punto = self._en_pagina(evento)
        elegidos = [t for t in self.tachones() if t.isSelected()]
        self.esquina, self.nuevo = None, False
        for tachon in elegidos:
            self.esquina = tachon.esquina_en(punto)
            if self.esquina is not None:
                self.activo = tachon
                break
        else:
            self.activo = next((t for t in self.tachones() if t.rect().contains(punto)), None)
        if self.activo is None:
            self.activo = Tachon(QRectF(punto, punto), self.pagina)
            self.escena.addItem(self.activo)
            self.nuevo = True
        self.origen, self.antes = punto, QRectF(self.activo.rect())
        self._elegir(self.activo)

    def mouseMoveEvent(self, evento) -> None:
        if self.activo is None or self.origen is None:
            super().mouseMoveEvent(evento)
            return
        punto = self._en_pagina(evento)
        if self.nuevo:
            self.activo.poner(QRectF(self.origen, punto))
        elif self.esquina is None:
            self.activo.poner(self.antes)
            self.activo.mover(punto.x() - self.origen.x(), punto.y() - self.origen.y())
        else:
            caja = QRectF(self.antes)
            fija = [caja.bottomRight(), caja.bottomLeft(), caja.topLeft(), caja.topRight()]
            self.activo.poner(QRectF(fija[self.esquina], punto))

    def mouseReleaseEvent(self, evento) -> None:
        tachon, self.activo, self.origen = self.activo, None, None
        if tachon is None:
            super().mouseReleaseEvent(evento)
            return
        caja = tachon.rect()
        if caja.width() < MINIMO or caja.height() < MINIMO:
            if self.nuevo:
                self.escena.removeItem(tachon)
            else:
                tachon.poner(self.antes)
        elif self.nuevo or caja != self.antes:
            self.cambiada.emit()

    def mouseDoubleClickEvent(self, evento) -> None:
        if self.pagina.isEmpty():
            return
        punto = self._en_pagina(evento)
        x, y = punto.x() / self.pagina.width(), punto.y() / self.pagina.height()
        for _, a, b, ancho, alto in self.palabras:
            if a <= x <= a + ancho and b <= y <= b + alto:
                caja = self._a_escena((a, b, ancho, alto)).adjusted(-2.5, -2.5, 2.5, 2.5)
                if any(t.rect().contains(caja.center()) for t in self.tachones()):
                    return
                tachon = Tachon(caja.intersected(self.pagina), self.pagina)
                self.escena.addItem(tachon)
                self._elegir(tachon)
                self.cambiada.emit()
                return

    # ------------------------------------------------------------ teclado

    def borrar(self) -> None:
        elegidos = [t for t in self.tachones() if t.isSelected()]
        for tachon in elegidos:
            self.escena.removeItem(tachon)
        if elegidos:
            self.cambiada.emit()

    def keyPressEvent(self, evento) -> None:
        elegidos = [t for t in self.tachones() if t.isSelected()]
        flechas = {
            Qt.Key.Key_Left: (-1, 0),
            Qt.Key.Key_Right: (1, 0),
            Qt.Key.Key_Up: (0, -1),
            Qt.Key.Key_Down: (0, 1),
        }
        if evento.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.borrar()
        elif elegidos and evento.key() in flechas:
            paso = 10 if evento.modifiers() & Qt.KeyboardModifier.ShiftModifier else 2
            dx, dy = flechas[evento.key()]
            for tachon in elegidos:
                tachon.mover(dx * paso, dy * paso)
            self.cambiada.emit()
        else:
            super().keyPressEvent(evento)


class Editor(QDialog):
    """Ventana para tachar. ``pedir(accion, bien, mal, *argumentos)`` habla con el motor."""

    def __init__(
        self,
        padre: QWidget,
        nombre: str,
        zonas: Zonas,
        pagina: int,
        es_pdf: bool,
        palabras: list[str],
        pedir: Callable,
    ):
        super().__init__(padre)
        self.setWindowTitle(tr("Tachar: {0}", nombre))
        self.zonas: Zonas = copy.deepcopy(zonas)
        self.pagina, self.total = pagina, 1
        self.privadas, self.pedir = palabras, pedir
        self.vistas: dict[int, Vista] = {}
        self.pasado: list[Zonas] = []
        self.futuro: list[Zonas] = []
        self.cerrado = False
        self._construir(es_pdf)
        self._atajos()
        self._cargar()

    def _construir(self, es_pdf: bool) -> None:
        todo = QVBoxLayout(self)
        todo.setContentsMargins(0, 0, 0, 0)
        todo.setSpacing(0)
        arriba = QWidget()
        arriba.setObjectName("cabecera")
        caja = QVBoxLayout(arriba)
        caja.setContentsMargins(24, 16, 24, 14)
        caja.setSpacing(12)
        fila = QHBoxLayout()
        fila.setSpacing(10)
        self.campo = QLineEdit()
        self.campo.setPlaceholderText(tr("Nombre, dirección, importe…"))
        self.campo.setAccessibleName(tr("Texto que quieres tachar en todo el PDF"))
        self.campo.setMaxLength(100)
        self.campo.textChanged.connect(lambda t: self.buscar.setEnabled(len(t.strip()) > 1))
        self.campo.returnPressed.connect(self.tachar_texto)
        self.buscar = QPushButton(tr("Tachar en todo el PDF"))
        self.buscar.setEnabled(False)
        self.buscar.setAutoDefault(False)
        self.buscar.clicked.connect(self.tachar_texto)
        self.datos = QPushButton(tr("Tachar datos personales"))
        self.datos.setAutoDefault(False)
        self.datos.setToolTip(
            tr(
                "Documentos de identidad, cuentas, tarjetas, correos, teléfonos, contraseñas y "
                "tus palabras privadas"
            )
        )
        self.datos.clicked.connect(self.tachar_datos)
        if es_pdf:
            fila.addWidget(self.campo, 1)
            fila.addWidget(self.buscar)
            fila.addWidget(self.datos)
            caja.addLayout(fila)
        else:
            for pieza in (self.campo, self.buscar, self.datos):
                pieza.setParent(self)
                pieza.hide()
        ayuda = tr("Arrastra sobre la página para tapar una zona.")
        if es_pdf:
            ayuda = tr(
                "Arrastra sobre la página para tapar una zona. Con un doble clic se tapa una "
                "palabra entera."
            )
        self.ayuda = etiqueta(ayuda, "suave")
        self.cuenta = etiqueta("", "hallazgo")
        self.cuenta.setWordWrap(False)
        self.cuenta.setMinimumWidth(0)
        fila = QHBoxLayout()
        fila.setSpacing(16)
        fila.addWidget(self.ayuda, 1)
        fila.addWidget(self.cuenta, 0, Qt.AlignmentFlag.AlignTop)
        caja.addLayout(fila)
        todo.addWidget(arriba)

        self.mesa = Mesa()
        self.mesa.cambiada.connect(self._guardar_pagina)
        todo.addWidget(self.mesa, 1)

        abajo = QWidget()
        abajo.setObjectName("barra")
        fila = QHBoxLayout(abajo)
        fila.setContentsMargins(24, 12, 24, 12)
        fila.setSpacing(8)
        self.deshacer_ = BotonIcono("deshacer", tr("Deshacer"))
        self.rehacer_ = BotonIcono("rehacer", tr("Rehacer"))
        self.deshacer_.clicked.connect(self.deshacer)
        self.rehacer_.clicked.connect(self.rehacer)
        self.antes = BotonIcono("izquierda", tr("Página anterior"))
        self.despues = BotonIcono("derecha", tr("Página siguiente"))
        self.antes.clicked.connect(lambda: self.ir(self.pagina - 1))
        self.despues.clicked.connect(lambda: self.ir(self.pagina + 1))
        self.numero = etiqueta("", "suave")
        self.numero.setWordWrap(False)
        self.numero.setMinimumWidth(0)
        menos, mas = BotonIcono("menos", tr("Alejar")), BotonIcono("mas", tr("Acercar"))
        ajustar = BotonIcono("ampliar", tr("Ajustar a la ventana"))
        menos.clicked.connect(lambda: self.mesa.acercar(0.8))
        mas.clicked.connect(lambda: self.mesa.acercar(1.25))
        ajustar.clicked.connect(self.mesa.ajustar)
        cancelar = QPushButton(tr("Cancelar"))
        cancelar.setAutoDefault(False)
        cancelar.clicked.connect(self.reject)
        self.listo = QPushButton(tr("Guardar tachones"))
        self.listo.setObjectName("principal")
        self.listo.setAutoDefault(False)
        self.listo.clicked.connect(self.accept)
        for pieza in (self.deshacer_, self.rehacer_, menos, mas, ajustar):
            fila.addWidget(pieza)
        fila.addSpacing(8)
        for pieza in (self.antes, self.numero, self.despues):
            fila.addWidget(pieza)
        for boton in abajo.findChildren(BotonIcono):
            boton.setAutoDefault(False)
        fila.addStretch(1)
        fila.addWidget(cancelar)
        fila.addWidget(self.listo)
        todo.addWidget(abajo)

        hueco = self.screen().availableSize()
        self.resize(min(1080, hueco.width() - 60), min(900, hueco.height() - 80))
        self._pintar()

    def _atajos(self) -> None:
        for tecla, accion in (
            (QKeySequence.StandardKey.Undo, self.deshacer),
            (QKeySequence.StandardKey.Redo, self.rehacer),
            (QKeySequence.StandardKey.ZoomIn, lambda: self.mesa.acercar(1.25)),
            (QKeySequence.StandardKey.ZoomOut, lambda: self.mesa.acercar(0.8)),
            (QKeySequence.StandardKey.Find, self.campo.setFocus),
            (QKeySequence.StandardKey.MoveToNextPage, lambda: self.ir(self.pagina + 1)),
            (QKeySequence.StandardKey.MoveToPreviousPage, lambda: self.ir(self.pagina - 1)),
        ):
            QShortcut(QKeySequence(tecla), self, accion)

    # ------------------------------------------------------------ páginas

    def ir(self, pagina: int) -> None:
        if 0 <= pagina < self.total and pagina != self.pagina:
            self.pagina = pagina
            self._cargar()

    def _cargar(self) -> None:
        pagina = self.pagina
        if pagina in self.vistas:
            vista = self.vistas[pagina]
            self.total = vista.total
            self.mesa.poner(vista, self.zonas.get(pagina, []))
            self._pintar()
            return
        self.mesa.vaciar()
        self._pintar()

        def bien(vista: Vista) -> None:
            if self.cerrado:
                return
            self.vistas[pagina] = vista
            if self.pagina == pagina:
                self._cargar()

        self.pedir("ver", bien, self._fallo, pagina)

    def _fallo(self, mensaje: str) -> None:
        if not self.cerrado:
            self.ayuda.setText(mensaje)
            self._esperar(False)

    def _pintar(self) -> None:
        varias = self.total > 1
        for pieza in (self.antes, self.numero, self.despues):
            pieza.setVisible(varias)
        self.numero.setText(tr("Página {0} de {1}", self.pagina + 1, self.total))
        self.antes.setEnabled(self.pagina > 0)
        self.despues.setEnabled(self.pagina < self.total - 1)
        self.cuenta.setText(contar(self.zonas))
        self.deshacer_.setEnabled(bool(self.pasado))
        self.rehacer_.setEnabled(bool(self.futuro))

    # ------------------------------------------------------------ cambios

    def _recordar(self) -> None:
        self.pasado.append(copy.deepcopy(self.zonas))
        del self.pasado[:-HISTORIA]
        self.futuro.clear()

    def _guardar_pagina(self) -> None:
        self._recordar()
        if zonas := self.mesa.zonas():
            self.zonas[self.pagina] = zonas
        else:
            self.zonas.pop(self.pagina, None)
        self._pintar()

    def _volver(self, desde: list[Zonas], hacia: list[Zonas]) -> None:
        if not desde:
            return
        hacia.append(copy.deepcopy(self.zonas))
        self.zonas = desde.pop()
        if self.pagina in self.vistas:
            self.mesa.poner_zonas(self.zonas.get(self.pagina, []))
        self._pintar()

    def deshacer(self) -> None:
        self._volver(self.pasado, self.futuro)

    def rehacer(self) -> None:
        self._volver(self.futuro, self.pasado)

    # ------------------------------------------------------------ tachar por texto

    def tachar_texto(self) -> None:
        texto = " ".join(self.campo.text().split())
        if len(texto) > 1 and self.campo.isEnabled():
            self._localizar([texto], False, tr("No aparece «{0}» en el texto del PDF.", texto))

    def tachar_datos(self) -> None:
        self._localizar(
            self.privadas, True, tr("No se han encontrado datos personales en el texto del PDF.")
        )

    def _esperar(self, si: bool) -> None:
        for pieza in (self.campo, self.datos, self.listo):
            pieza.setEnabled(not si)
        self.buscar.setEnabled(not si and len(self.campo.text().strip()) > 1)

    def _localizar(self, frases: list[str], personales: bool, nada: str) -> None:
        self._esperar(True)
        self.ayuda.setText(tr("Buscando en todas las páginas…"))

        def bien(resultado: tuple[Zonas, int]) -> None:
            if self.cerrado:
                return
            self._esperar(False)
            encontradas, total = resultado
            nuevas = self._sumar(encontradas)
            if not total:
                self.ayuda.setText(nada)
                return
            paginas = ", ".join(str(n + 1) for n in sorted(encontradas)[:12])
            veces = tr("1 coincidencia") if total == 1 else tr("{0} coincidencias", total)
            if not nuevas:
                texto = tr("{0}, ya tachadas.", veces)
            elif len(encontradas) == 1:
                texto = tr("{0} en la página {1}.", veces, paginas)
            else:
                texto = tr("{0} en las páginas {1}.", veces, paginas)
            self.ayuda.setText(
                tr("{0} Repasa las páginas: puede faltar algo que no sea texto.", texto)
            )
            if self.pagina not in encontradas:
                self.ir(min(encontradas))

        self.pedir("localizar", bien, self._fallo, frases, personales)

    def _sumar(self, encontradas: Zonas) -> int:
        """Añade las zonas que no estén ya tapadas por otra."""
        nuevas: Zonas = {}
        for pagina, lista in encontradas.items():
            actuales = self.zonas.get(pagina, [])
            for x, y, an, al in lista:
                tapada = any(
                    a <= x + 1e-6
                    and b <= y + 1e-6
                    and a + c >= x + an - 1e-6
                    and b + d >= y + al - 1e-6
                    for a, b, c, d in actuales
                )
                if not tapada:
                    nuevas.setdefault(pagina, []).append((x, y, an, al))
        if nuevas:
            self._recordar()
            for pagina, lista in nuevas.items():
                self.zonas[pagina] = [*self.zonas.get(pagina, []), *lista]
            if self.pagina in self.vistas:
                self.mesa.poner_zonas(self.zonas.get(self.pagina, []))
            self._pintar()
        return sum(map(len, nuevas.values()))

    def done(self, resultado: int) -> None:
        self.cerrado = True
        super().done(resultado)

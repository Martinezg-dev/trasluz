"""Panel con la vista previa del archivo y las zonas señaladas."""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import (
    QBrush,
    QFont,
    QImage,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
    QTextFrameFormat,
    QTextLength,
    QTextTableFormat,
)
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ..idioma import pendiente, tr
from ..motor.modelo import Marca, Vista, texto_seguro
from . import movimiento
from .estilo import CLARO, color, tema
from .piezas import BotonIcono, etiqueta

# El papel es blanco en los dos temas, así que las marcas usan siempre los tonos claros.
MARCAS = {
    "tachon": ("#000000", pendiente("Lo que vas a tachar")),
    "tapado": (CLARO.franja_roja, pendiente("Texto tapado que se puede leer")),
    "invisible": ("#C97A00", pendiente("Texto que no se ve")),
    "nota": (CLARO.franja_azul, pendiente("Nota")),
    "borrado": (CLARO.franja_roja, pendiente("Borrado")),
    "anadido": (CLARO.verde, pendiente("Añadido")),
    "oculto": ("#C97A00", pendiente("Oculto")),
    "fuera": ("#C97A00", pendiente("Fuera del borde")),
    "comentado": (CLARO.franja_azul, pendiente("Con comentario")),
}


class Lienzo(QWidget):
    """Página o foto con sus marcas. Al cambiar de imagen, la anterior se desvanece."""

    def __init__(self):
        super().__init__()
        self.imagen, self.marcas = QImage(), []
        self.anterior: tuple[QImage, list[Marca]] | None = None
        self.mezcla = 1.0
        self.minis: dict[tuple[int, int, int], QImage] = {}
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def poner(self, imagen: QImage, marcas: list[Marca]) -> None:
        cambia = not self.imagen.isNull() and self.isVisible()
        self.anterior = (self.imagen, self.marcas) if cambia else None
        self.imagen, self.marcas = imagen, marcas
        self.minis.clear()
        movimiento.animar(self, 0.0, 1.0, 220 if cambia else 1, self._mezclar, self._olvidar)

    def _mezclar(self, valor: float) -> None:
        self.mezcla = valor
        self.update()

    def _olvidar(self) -> None:
        if self.mezcla >= 1:
            self.anterior = None

    def _mini(self, imagen: QImage, ancho: float, alto: float) -> QImage:
        """Se reduce antes de pintar: queda más nítido que reducir en el lienzo."""
        densidad = self.devicePixelRatioF()
        medida = max(1, round(ancho * densidad)), max(1, round(alto * densidad))
        clave = (imagen.cacheKey(), *medida)
        if clave not in self.minis:
            if len(self.minis) > 3:
                self.minis.clear()
            self.minis[clave] = imagen.scaled(
                *medida,
                Qt.AspectRatioMode.IgnoreAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        return self.minis[clave]

    def paintEvent(self, _evento) -> None:
        pintor = QPainter(self)
        pintor.setRenderHints(
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
        )
        if self.anterior:
            pintor.setOpacity(1.0 if self.mezcla < 0.5 else 2 - 2 * self.mezcla)
            self._dibujar(pintor, *self.anterior)
        pintor.setOpacity(self.mezcla)
        self._dibujar(pintor, self.imagen, self.marcas)

    def _dibujar(self, pintor: QPainter, imagen: QImage, marcas: list[Marca]) -> None:
        if imagen.isNull():
            return
        hueco = QRectF(self.rect()).adjusted(6, 4, -6, -9)
        escala = min(hueco.width() / imagen.width(), hueco.height() / imagen.height(), 1.0)
        ancho, alto = imagen.width() * escala, imagen.height() * escala
        hoja = QRectF(hueco.center().x() - ancho / 2, hueco.top(), ancho, alto)
        # Sombra corta: la hoja descansa sobre la mesa.
        pintor.setPen(Qt.PenStyle.NoPen)
        for n in range(5, 0, -1):
            pintor.setBrush(color("#0B1626", 0.035))
            pintor.drawRoundedRect(hoja.adjusted(-n, -n + 2, n, n + 2), n, n)
        pintor.fillRect(hoja, Qt.GlobalColor.white)
        mini = self._mini(imagen, ancho, alto)
        pintor.drawImage(hoja, mini, QRectF(mini.rect()))
        for marca in marcas:
            tono = MARCAS[marca.clase][0]
            caja = QRectF(
                hoja.x() + marca.x * ancho,
                hoja.y() + marca.y * alto,
                marca.ancho * ancho,
                marca.alto * alto,
            )
            if marca.clase == "tachon":
                pintor.fillRect(caja, color("#000000"))
                continue
            caja.adjust(-4, -4, 4, 4)
            pintor.setPen(QPen(color("#FFFFFF"), 4))
            pintor.setBrush(Qt.BrushStyle.NoBrush)
            pintor.drawRoundedRect(caja, 3, 3)
            pintor.setPen(QPen(color(tono), 2))
            pintor.setBrush(QBrush(color(tono, 0.14)))
            pintor.drawRoundedRect(caja, 3, 3)


class HojaTexto(QTextEdit):
    """Texto de Word sobre papel. Se escribe con el cursor, nunca como HTML."""

    def __init__(self):
        super().__init__()
        self.setReadOnly(True)
        self.setAcceptDrops(False)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setAccessibleName(tr("Texto del documento"))
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.TextSelectableByKeyboard
        )
        self.document().setDocumentMargin(20)
        self.setStyleSheet(
            f"QTextEdit {{ background: #FFFFFF; color: {CLARO.tinta}; "
            f"border: 1px solid {CLARO.borde}; }}"
        )
        paleta = self.palette()
        paleta.setColor(QPalette.ColorRole.Highlight, color(CLARO.azul))
        self.setPalette(paleta)

    def poner(self, vista: Vista) -> None:
        self.clear()
        # Una tabla ancha se recorre de lado; el texto corrido se ajusta al papel.
        self.setLineWrapMode(
            self.LineWrapMode.NoWrap if vista.tabla else self.LineWrapMode.WidgetWidth
        )
        self.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
            if vista.tabla
            else Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        if vista.tabla:
            self._poner_tabla(vista)
            return
        cursor = QTextCursor(self.document())
        parrafos = list(vista.parrafos)
        if vista.cortado:
            parrafos.append(
                (False, [(tr("El documento sigue, pero aquí solo se ve el principio."), "imagen")])
            )
        for n, (titulo, segmentos) in enumerate(parrafos):
            bloque = QTextBlockFormat()
            bloque.setBottomMargin(9)
            bloque.setLineHeight(130, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
            if n:
                cursor.insertBlock(bloque)
            else:
                cursor.setBlockFormat(bloque)
            for texto, clase in segmentos:
                cursor.insertText(texto, self._formato(titulo, clase))
        self.moveCursor(QTextCursor.MoveOperation.Start)

    def _poner_tabla(self, vista: Vista) -> None:
        forma = QTextTableFormat()
        forma.setBorder(1)
        forma.setBorderCollapse(True)
        forma.setBorderBrush(QBrush(color(CLARO.linea)))
        forma.setBorderStyle(QTextFrameFormat.BorderStyle.BorderStyle_Solid)
        forma.setCellPadding(5)
        forma.setCellSpacing(0)
        columnas = len(vista.tabla[0])
        forma.setColumnWidthConstraints(
            [QTextLength(QTextLength.Type.VariableLength, 0)] * (columnas + 1)
        )
        forma.setHeaderRowCount(1)
        cursor = QTextCursor(self.document())
        rejilla = cursor.insertTable(len(vista.tabla) + 1, columnas + 1, forma)
        cabecera = self._formato(False, "imagen")

        def escribir(fila: int, columna: int, texto: str, formato: QTextCharFormat) -> None:
            celda = rejilla.cellAt(fila, columna)
            celda.firstCursorPosition().insertText(texto, formato)

        for n in range(columnas):
            escribir(0, n + 1, chr(65 + n), cabecera)
        for f, fila in enumerate(vista.tabla, 1):
            escribir(f, 0, str(f), cabecera)
            for c, (texto, clase) in enumerate(fila, 1):
                if texto:
                    escribir(f, c, texto, self._formato(False, clase))
        if vista.cortado:
            cursor.movePosition(QTextCursor.MoveOperation.End)
            cursor.insertText(tr("La hoja sigue, pero aquí solo se ve el principio."), cabecera)
        self.moveCursor(QTextCursor.MoveOperation.Start)

    @staticmethod
    def _formato(titulo: bool, clase: str) -> QTextCharFormat:
        formato = QTextCharFormat()
        fuente = QFont("Archivo")
        fuente.setPixelSize(17 if titulo else 13)
        fuente.setBold(titulo)
        formato.setFont(fuente)
        formato.setForeground(color(CLARO.tinta))
        if clase == "imagen":
            formato.setForeground(color(CLARO.suave))
        elif clase:
            tono = MARCAS[clase][0]
            formato.setBackground(color(tono, 0.14))
            if clase != "comentado":
                formato.setForeground(color(tono).darker(125))
            formato.setFontStrikeOut(clase == "borrado")
            if clase == "anadido":
                formato.setUnderlineStyle(QTextCharFormat.UnderlineStyle.SingleUnderline)
            elif clase == "oculto":
                formato.setUnderlineStyle(QTextCharFormat.UnderlineStyle.DotLine)
        return formato


class _Muestra(QWidget):
    def __init__(self, tono: str):
        super().__init__()
        self.tono = tono
        self.setFixedSize(14, 14)

    def paintEvent(self, _evento) -> None:
        pintor = QPainter(self)
        pintor.setRenderHint(QPainter.RenderHint.Antialiasing)
        zona = QPainterPath()
        zona.addRoundedRect(QRectF(1, 1, 12, 12), 2.5, 2.5)
        pintor.fillPath(zona, color("#FFFFFF"))
        pintor.fillPath(zona, color(self.tono, 1 if self.tono == "#000000" else 0.2))
        pintor.setPen(QPen(color(self.tono), 1.6))
        pintor.drawPath(zona)


class Visor(QWidget):
    """Página, foto o texto, con su leyenda y el paso de página."""

    pedir = Signal(int)

    def __init__(self):
        super().__init__()
        self.vista: Vista | None = None
        caja = QVBoxLayout(self)
        caja.setContentsMargins(0, 0, 0, 0)
        caja.setSpacing(12)
        self.pila = QStackedWidget()
        self.aviso = etiqueta("", "suave")
        self.aviso.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lienzo, self.texto = Lienzo(), HojaTexto()
        for pieza in (self.aviso, self.lienzo, self.texto):
            self.pila.addWidget(pieza)
        caja.addWidget(self.pila, 1)
        self.leyenda = QGridLayout()
        self.leyenda.setHorizontalSpacing(14)
        self.leyenda.setVerticalSpacing(5)
        caja.addLayout(self.leyenda)
        self.paso = QWidget()
        fila = QHBoxLayout(self.paso)
        fila.setContentsMargins(0, 0, 0, 0)
        self.antes = BotonIcono("izquierda", tr("Página anterior"))
        self.despues = BotonIcono("derecha", tr("Página siguiente"))
        self.numero = etiqueta("", "suave")
        self.numero.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.antes.clicked.connect(lambda: self.pedir.emit(self.vista.pagina - 1))
        self.despues.clicked.connect(lambda: self.pedir.emit(self.vista.pagina + 1))
        fila.addWidget(self.antes)
        fila.addWidget(self.numero, 1)
        fila.addWidget(self.despues)
        caja.addWidget(self.paso)
        self.esperar()
        tema.cambiado.connect(self.lienzo.update)

    def esperar(self, mensaje: str = "") -> None:
        self.vista = None
        self.aviso.setText(mensaje or tr("Preparando la vista previa…"))
        self.pila.setCurrentWidget(self.aviso)
        self.paso.hide()
        self._leyenda(set())

    def ensenar(self, vista: Vista) -> None:
        self.vista = vista
        if not (vista.imagen and self.pila.currentWidget() is self.lienzo):
            movimiento.fundir(self.pila)
        if vista.imagen:
            self.lienzo.poner(QImage.fromData(vista.imagen, "PNG"), vista.marcas)
            self.pila.setCurrentWidget(self.lienzo)
            clases = {m.clase for m in vista.marcas}
        elif vista.parrafos or vista.tabla:
            self.texto.poner(vista)
            self.pila.setCurrentWidget(self.texto)
            clases = {clase for _, partes in vista.parrafos for _, clase in partes}
            clases |= {clase for fila in vista.tabla for _, clase in fila}
        else:
            self.aviso.setText(tr("La hoja está vacía.") if vista.nombre else tr("No hay texto."))
            self.pila.setCurrentWidget(self.aviso)
            clases = set()
        self._leyenda(clases)
        self.paso.setVisible(vista.total > 1)
        numero = tr("{0} de {1}", vista.pagina + 1, vista.total)
        self.numero.setText(
            f"{texto_seguro(vista.nombre, 60)}\n{numero}"
            if vista.nombre
            else tr("Página {0}", numero)
        )
        self.antes.setEnabled(vista.pagina > 0)
        self.despues.setEnabled(vista.pagina < vista.total - 1)

    def _leyenda(self, clases: set[str]) -> None:
        while self.leyenda.count():
            pieza = self.leyenda.takeAt(0).widget()
            pieza.hide()
            pieza.deleteLater()
        presentes = [(c, tr(nombre)) for clase, (c, nombre) in MARCAS.items() if clase in clases]
        columnas = 1 if any(len(nombre) > 16 for _, nombre in presentes) else 2
        for n, (tono, nombre) in enumerate(presentes):
            pieza = QWidget()
            fila = QHBoxLayout(pieza)
            fila.setContentsMargins(0, 0, 0, 0)
            fila.setSpacing(8)
            fila.addWidget(_Muestra(tono))
            fila.addWidget(etiqueta(nombre, "pequeno"), 1)
            self.leyenda.addWidget(pieza, n // columnas, n % columnas)


class PanelVista(QWidget):
    """Vista previa junto al informe, con comparación entre original y copia."""

    pedir = Signal(int)  # página
    comparar = Signal(bool)  # True: enseñar la copia

    def __init__(self):
        super().__init__()
        self.setObjectName("mesa")
        self.setProperty("lado", "derecho")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setFixedWidth(384)
        caja = QVBoxLayout(self)
        caja.setContentsMargins(24, 18, 24, 18)
        caja.setSpacing(10)
        arriba = QHBoxLayout()
        arriba.addWidget(etiqueta(tr("Vista previa"), "hallazgo"), 1)
        self.tramos = QWidget()
        fila = QHBoxLayout(self.tramos)
        fila.setContentsMargins(0, 0, 0, 0)
        fila.setSpacing(0)
        grupo = QButtonGroup(self)
        self.original, self.copia = QPushButton(tr("Original")), QPushButton(tr("Copia"))
        for boton, extremo in ((self.original, "izquierdo"), (self.copia, "derecho")):
            boton.setCheckable(True)
            boton.setProperty("tramo", "si")
            boton.setProperty("extremo", extremo)
            grupo.addButton(boton)
            fila.addWidget(boton)
        self.copia.toggled.connect(self.comparar)
        arriba.addWidget(self.tramos)
        self.ampliar = BotonIcono("ampliar", tr("Ampliar la vista previa"), lado=18)
        self.ampliar.clicked.connect(self.abrir_grande)
        arriba.addWidget(self.ampliar)
        caja.addLayout(arriba)
        self.visor = Visor()
        self.visor.pedir.connect(self.pedir)
        caja.addWidget(self.visor, 1)
        self.grande: QDialog | None = None
        self.poner_copia(False, False)

    def poner_copia(self, hay: bool, puesta: bool) -> None:
        for boton in (self.original, self.copia):
            boton.blockSignals(True)
        (self.copia if puesta else self.original).setChecked(True)
        for boton in (self.original, self.copia):
            boton.blockSignals(False)
        self.tramos.setVisible(hay)

    def esperar(self, mensaje: str = "") -> None:
        self.ampliar.setEnabled(False)
        self.visor.esperar(mensaje)
        if self.grande:
            self.visor_grande.esperar(mensaje)

    def ensenar(self, vista: Vista) -> None:
        self.ampliar.setEnabled(True)
        self.visor.ensenar(vista)
        if self.grande:
            self.visor_grande.ensenar(vista)

    def abrir_grande(self) -> None:
        if self.visor.vista is None:
            return
        self.grande = QDialog(self.window())
        self.grande.setWindowTitle(tr("Vista previa"))
        caja = QVBoxLayout(self.grande)
        caja.setContentsMargins(24, 24, 24, 20)
        self.visor_grande = Visor()
        self.visor_grande.pedir.connect(self.pedir)
        caja.addWidget(self.visor_grande)
        self.visor_grande.ensenar(self.visor.vista)
        hueco = self.screen().availableSize()
        self.grande.resize(min(940, hueco.width() - 60), min(960, hueco.height() - 80))
        self.grande.exec()
        self.grande.deleteLater()
        self.grande = None

"""Ventana principal."""

from __future__ import annotations

import contextlib
import html
import logging
import shutil
from dataclasses import dataclass, field, replace
from pathlib import Path

from PySide6.QtCore import (
    QMimeData,
    QObject,
    QRunnable,
    QSettings,
    Qt,
    QTemporaryDir,
    QThread,
    QThreadPool,
    QTimer,
    QUrl,
    Signal,
)
from PySide6.QtGui import QActionGroup, QDesktopServices, QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import __version__, constancia, idioma, integracion, preferencias
from ..idioma import pendiente, tr
from ..motor import Arreglo, Gravedad, Informe, NoSePuedeRevisar, Resultado, Veredicto
from ..motor.aislado import ejecutar
from ..motor.lotes import buscar
from ..motor.modelo import Marca, Vista, Zonas, texto_seguro
from ..motor.nucleo import EXTENSIONES, TODAS
from . import lengua, movimiento
from .capas import Nota, Soltar
from .editor import Editor, contar
from .estilo import tema
from .palabras import DialogoPalabras
from .piezas import (
    BotonIcono,
    Cita,
    EnLista,
    Escaner,
    Fila,
    Franja,
    Interruptor,
    Matasellos,
    Progreso,
    Punto,
    Sobre,
    Tarjeta,
    entonar,
    etiqueta,
    pruebas,
    separador,
)
from .vista import PanelVista

MAX_ARCHIVOS = 300
ANCHO_CON_VISTA = 1040
EJEMPLOS = Path(__file__).parent / "ejemplos"

FRASES = {
    Veredicto.PARAR: (
        pendiente("No lo envíes así"),
        "rojo",
        pendiente("Lleva información que quizá no quieras compartir."),
    ),
    Veredicto.REVISAR: (
        pendiente("Revísalo antes de enviarlo"),
        "ambar",
        pendiente("No hay nada grave, pero dice más de lo que parece."),
    ),
    Veredicto.INCOMPLETO: (
        pendiente("Revisado solo en parte"),
        "ambar",
        pendiente("No ha aparecido nada, pero hay partes que no se han podido mirar."),
    ),
    Veredicto.NADA: (
        pendiente("No se ha encontrado nada"),
        "verde",
        pendiente("No aparece ningún dato oculto de los que se buscan."),
    ),
}
GRUPOS = (
    (
        Arreglo.DECIDIR,
        pendiente("Tú decides"),
        pendiente("Es parte del contenido. Elige qué quitar en la copia."),
    ),
    (
        Arreglo.AUTOMATICO,
        pendiente("Se quita siempre en la copia"),
        pendiente("Son datos técnicos. Lo que se ve en el documento no cambia."),
    ),
    (
        Arreglo.AVISO,
        pendiente("Solo es un aviso"),
        pendiente("El programa no lo cambia. Si no debe salir, corrígelo en el original."),
    ),
)


@dataclass
class Documento:
    ruta: Path
    informe: Informe | None = None
    resultado: Resultado | None = None
    error: str = ""
    aviso: str = ""  # fallo al crear la copia
    limpiando: bool = False
    elegidos: set[str] = field(default_factory=set)
    pagina: int = 0
    ver_copia: bool = False
    vistas: dict[tuple[Path, int], Vista | str] = field(default_factory=dict)
    zonas: Zonas = field(default_factory=dict)
    vuelta: int = 0  # descarta revisiones que ya no valen
    sellado: bool = False  # el matasellos ya se ha estampado una vez

    @property
    def dibujo(self) -> str:
        final = self.ruta.suffix.lower()
        for tipo in ("pdf", "word", "excel", "powerpoint"):
            if final in EXTENSIONES[tipo]:
                return tipo
        return "foto" if final in TODAS else "archivo"

    def retraducir(self) -> None:
        self.informe = idioma.retraducir(self.informe)
        self.resultado = idioma.retraducir(self.resultado)
        self.error, self.aviso = idioma.retraducir((self.error, self.aviso))
        self.vistas.clear()

    @property
    def estado(self) -> tuple[str, str]:
        """Símbolo y texto para la lista."""
        if self.error:
            return "error", tr("No se puede revisar")
        if self.limpiando:
            return "espera", tr("Creando la copia…")
        if self.resultado:
            veredicto = self.resultado.informe.veredicto
            if veredicto is Veredicto.PARAR or self.resultado.repetidos:
                return "parar", tr("Copia por revisar")
            return "hecho", tr("Copia creada")
        if self.informe is None:
            return "espera", tr("Revisando…")
        graves = sum(h.gravedad is Gravedad.ALTA for h in self.informe.hallazgos)
        if graves:
            texto = tr("1 cosa importante") if graves == 1 else tr("{0} cosas importantes", graves)
        elif self.informe.hallazgos:
            texto = tr("Conviene revisarlo")
        elif self.informe.sin_revisar:
            texto = tr("Revisado en parte")
        else:
            texto = tr("Nada encontrado")
        return self.informe.veredicto.value, texto

    @property
    def se_puede_limpiar(self) -> bool:
        """Si queda algo por quitar y nadie lo está haciendo ya."""
        return bool(
            self.informe
            and self.informe.se_puede_limpiar
            and not (self.resultado or self.limpiando or self.error)
            and (self.zonas or any(h.arreglo is not Arreglo.AVISO for h in self.informe.hallazgos))
        )

    def a_quitar(self, todo: bool) -> set[str]:
        return {h.clave for h in self.informe.de(Arreglo.DECIDIR)} if todo else set(self.elegidos)


class _Aviso(QObject):
    bien = Signal(object)
    mal = Signal(str)


class _Tarea(QRunnable):
    def __init__(self, accion: str, *argumentos):
        super().__init__()
        self.setAutoDelete(False)  # la ventana la guarda hasta que termina
        self.accion, self.argumentos = accion, argumentos
        self.aviso = _Aviso()

    def run(self) -> None:
        try:
            valor = ejecutar(self.accion, *self.argumentos)
        except NoSePuedeRevisar as error:
            self.aviso.mal.emit(str(error))
        except Exception:
            logging.exception("Fallo al preparar el proceso de lectura")
            self.aviso.mal.emit(
                tr("No se ha podido iniciar la revisión. Cierra y abre el programa.")
            )
        else:
            self.aviso.bien.emit(valor)


class Ventana(QMainWindow):
    def __init__(self, recordar: bool = True):
        super().__init__()
        self.recordar = recordar
        self.documentos: list[Documento] = []
        self.tareas: set[_Tarea] = set()
        self.filas: list[Fila] = []
        self.hilos = QThreadPool(self)
        self.hilos.setMaxThreadCount(max(2, min(4, QThread.idealThreadCount() - 1)))
        self.ejemplos: QTemporaryDir | None = None
        self.tablero: dict | None = None  # piezas del resumen, que se actualizan en su sitio
        self.en_resumen = False
        self.todo_en_lote = False
        self.palabras = self._leer_palabras()
        # Con muchos archivos, el resumen se repinta como mucho ocho veces por segundo.
        self.repintar = QTimer(self)
        self.repintar.setSingleShot(True)
        self.repintar.setInterval(120)
        self.repintar.timeout.connect(self._repintar_resumen)

        self.setWindowTitle("Trasluz")
        self.setMinimumSize(860, 600)
        self.resize(1240, 800)
        self.setAcceptDrops(True)
        self.paginas = QStackedWidget()
        self.setCentralWidget(self.paginas)
        self._montar()
        if recordar and (forma := QSettings().value("ventana")):
            self.restoreGeometry(forma)
        QShortcut(QKeySequence.StandardKey.Open, self, self.elegir)
        for tecla in ("Ctrl+Return", "Ctrl+Enter"):
            QShortcut(QKeySequence(tecla), self, self._crear_con_teclado)

    # ------------------------------------------------------------ construcción

    def _montar(self) -> None:
        """Crea las dos pantallas y las capas. Se repite al cambiar de idioma."""
        self.filas, self.tablero = [], None
        while anterior := self.paginas.widget(0):
            self.paginas.removeWidget(anterior)
            anterior.deleteLater()
        self.paginas.addWidget(self._crear_inicio())
        self.paginas.addWidget(self._crear_informe())
        self.nota = Nota(self)
        self.soltar = Soltar(self)
        QShortcut(
            QKeySequence.StandardKey.Delete,
            self.lista,
            self.quitar_de_lista,
            context=Qt.ShortcutContext.WidgetShortcut,
        )
        self.sobre.boton.setFocus()

    def cambiar_idioma(self, codigo: str) -> None:
        """Cambia todo al momento, también los informes que ya están hechos."""
        if codigo == idioma.actual():
            return
        fila, en_informe = self.lista.currentRow(), self.paginas.currentIndex() == 1
        lengua.aplicar(codigo)
        if self.recordar:
            # Si no se puede guardar, vale para esta vez.
            with contextlib.suppress(OSError):
                preferencias.guardar_idioma(codigo)
        if integracion.disponible() and self.recordar and integracion.instalada():
            self._integrar(True, avisar=False)
        for capa in (self.nota, self.soltar):
            capa.hide()
            capa.deleteLater()
        documentos, self.documentos = self.documentos, []
        self._montar()
        for documento in documentos:
            documento.retraducir()
            self._apuntar(documento)
            self._elemento(documento).poner(*documento.estado)
        if en_informe:
            self.paginas.setCurrentIndex(1)
            if self.en_resumen:
                self.ir_a_resumen()
            else:
                self._ir_a_archivo(fila)

    def _boton_ajustes(self) -> BotonIcono:
        boton = BotonIcono("ajustes", tr("Ajustes"))
        menu = QMenu(boton)
        grupo = QActionGroup(menu)
        acciones = {}
        for modo, texto in (
            ("sistema", tr("Tema del sistema")),
            ("claro", tr("Tema claro")),
            ("oscuro", tr("Tema oscuro")),
        ):
            accion = menu.addAction(texto)
            accion.setCheckable(True)
            grupo.addAction(accion)
            accion.triggered.connect(lambda _si, m=modo: self._cambiar_tema(m))
            acciones[modo] = accion
        menu.aboutToShow.connect(lambda: acciones[tema.modo].setChecked(True))
        menu.addSeparator()
        lenguas = QActionGroup(menu)
        for codigo, nombre in idioma.IDIOMAS.items():
            accion = menu.addAction(nombre)
            accion.setCheckable(True)
            accion.setChecked(codigo == idioma.actual())
            lenguas.addAction(accion)
            # El menú desaparece con el cambio: se espera a que termine de cerrarse.
            accion.triggered.connect(
                lambda _si, c=codigo: QTimer.singleShot(0, self, lambda: self.cambiar_idioma(c))
            )
        menu.addSeparator()
        menu.addAction(tr("Palabras privadas…"), self.editar_palabras)
        if integracion.disponible():
            derecho = menu.addAction(tr("Añadir al clic derecho"))
            derecho.setCheckable(True)
            derecho.triggered.connect(self._integrar)
            menu.aboutToShow.connect(lambda: derecho.setChecked(integracion.instalada()))
            menu.addSeparator()
        quieto = menu.addAction(tr("Reducir animaciones"))
        quieto.setCheckable(True)
        quieto.triggered.connect(self._reducir_animaciones)
        menu.aboutToShow.connect(lambda: quieto.setChecked(not movimiento.activo()))
        menu.addSeparator()
        menu.addAction(tr("Atajos de teclado"), self._atajos)
        menu.addAction(tr("Acerca de Trasluz"), self._acerca_de)
        boton.setMenu(menu)
        return boton

    def _crear_inicio(self) -> QWidget:
        pagina = QWidget()
        pagina.setObjectName("mesa")
        caja = QVBoxLayout(pagina)
        caja.setContentsMargins(28, 22, 28, 28)
        arriba = QHBoxLayout()
        arriba.addWidget(etiqueta("Trasluz", "marca"), 1)
        # El otro idioma, a la vista y escrito en él: quien lo necesita no entiende este.
        otro = next(c for c in idioma.IDIOMAS if c != idioma.actual())
        self.otro_idioma = QPushButton(idioma.IDIOMAS[otro])
        self.otro_idioma.setObjectName("enlace")
        self.otro_idioma.setCursor(Qt.CursorShape.PointingHandCursor)
        self.otro_idioma.clicked.connect(
            lambda: QTimer.singleShot(0, self, lambda: self.cambiar_idioma(otro))
        )
        arriba.addWidget(self.otro_idioma)
        arriba.addWidget(self._boton_ajustes())
        caja.addLayout(arriba)
        caja.addStretch(2)

        columna = QWidget()
        columna.setMaximumWidth(720)
        dentro = QVBoxLayout(columna)
        dentro.setContentsMargins(0, 0, 0, 0)
        dentro.setSpacing(0)
        dentro.addWidget(etiqueta(tr("Míralo al trasluz\nantes de enviarlo"), "portada"))
        dentro.addSpacing(12)
        subtitulo = etiqueta(
            tr(
                "Encuentra ubicaciones, comentarios, hojas ocultas, texto borrado y tachones que "
                "no tapan. Después crea una copia limpia."
            ),
            "suave",
        )
        subtitulo.setMaximumWidth(600)
        dentro.addWidget(subtitulo)
        dentro.addSpacing(26)
        self.sobre = Sobre()
        self.sobre.elegir.connect(self.elegir)
        self.sobre.elegir_carpeta.connect(self.elegir_carpeta)
        dentro.addWidget(self.sobre, 1)
        dentro.addSpacing(14)
        pie = QHBoxLayout()
        pie.addWidget(
            etiqueta(
                tr("Todo se revisa en este equipo, sin internet. El original nunca se modifica."),
                "pequeno",
            ),
            1,
        )
        self.boton_ejemplos = QPushButton(tr("Probar con unos ejemplos"))
        self.boton_ejemplos.setObjectName("enlace")
        self.boton_ejemplos.setCursor(Qt.CursorShape.PointingHandCursor)
        self.boton_ejemplos.clicked.connect(self.abrir_ejemplos)
        pie.addWidget(self.boton_ejemplos)
        dentro.addLayout(pie)

        fila = QHBoxLayout()
        fila.addStretch(1)
        fila.addWidget(columna, 100)
        fila.addStretch(1)
        caja.addLayout(fila, 12)
        caja.addStretch(3)
        return pagina

    def _crear_informe(self) -> QWidget:
        pagina = QWidget()
        pagina.setObjectName("papel")
        todo = QHBoxLayout(pagina)
        todo.setContentsMargins(0, 0, 0, 0)
        todo.setSpacing(0)

        lateral = QWidget()
        lateral.setObjectName("lateral")
        lateral.setFixedWidth(268)
        caja = QVBoxLayout(lateral)
        caja.setContentsMargins(14, 18, 14, 18)
        caja.setSpacing(12)
        arriba = QHBoxLayout()
        arriba.setContentsMargins(10, 0, 0, 0)
        arriba.addWidget(etiqueta("Trasluz", "marca"), 1)
        arriba.addWidget(self._boton_ajustes())
        caja.addLayout(arriba)
        self.ver_resumen = BotonIcono("resumen", tr("Resumen"), tr("Resumen"))
        self.ver_resumen.setObjectName("resumen")
        self.ver_resumen.setCheckable(True)
        self.ver_resumen._pintar_icono()
        self.ver_resumen.clicked.connect(self.ir_a_resumen)
        caja.addWidget(self.ver_resumen)
        self.lista = QListWidget()
        self.lista.setAccessibleName(tr("Archivos revisados"))
        self.lista.setSpacing(1)
        self.lista.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.lista.currentRowChanged.connect(self._ir_a_archivo)
        self.lista.itemClicked.connect(lambda _elemento: self._ir_a_archivo())
        caja.addWidget(self.lista, 1)
        otro = BotonIcono("mas", tr("Añadir archivos"), tr("Añadir archivos"), 18)
        otro.clicked.connect(self.elegir)
        caja.addWidget(otro)
        vaciar = QPushButton(tr("Vaciar la lista"))
        vaciar.setObjectName("enlace")
        vaciar.clicked.connect(self.vaciar)
        caja.addWidget(vaciar)
        todo.addWidget(lateral)

        derecha = QVBoxLayout()
        derecha.setSpacing(0)
        self.franja = Franja()
        derecha.addWidget(self.franja)
        centro = QHBoxLayout()
        centro.setSpacing(0)
        columna = QVBoxLayout()
        columna.setSpacing(0)
        self.zona = QScrollArea()
        self.zona.setWidgetResizable(True)
        self.zona.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        columna.addWidget(self.zona, 1)
        centro.addLayout(columna, 1)
        self.panel = PanelVista()
        self.panel.pedir.connect(self._ir_a_pagina)
        self.panel.comparar.connect(self._comparar)
        centro.addWidget(self.panel)
        derecha.addLayout(centro, 1)

        self.barra = QWidget()
        self.barra.setObjectName("barra")
        fila = QHBoxLayout(self.barra)
        fila.setContentsMargins(32, 14, 24, 14)
        fila.setSpacing(10)
        texto = QVBoxLayout()
        texto.setSpacing(1)
        self.resumen = etiqueta("", "hallazgo")
        self.resto = etiqueta("", "pequeno")
        texto.addWidget(self.resumen)
        texto.addWidget(self.resto)
        self.copiar = QPushButton(tr("Copiar archivo"))
        self.copiar.setToolTip(tr("Después pégala en un correo, un chat o una carpeta"))
        self.copiar.clicked.connect(self.copiar_archivos)
        self.segundo = QPushButton()
        self.segundo.clicked.connect(self._secundario)
        self.principal = QPushButton()
        self.principal.setObjectName("principal")
        self.principal.clicked.connect(self._principal)
        fila.addLayout(texto, 1)
        fila.addWidget(self.segundo)
        fila.addWidget(self.copiar)
        fila.addWidget(self.principal)
        derecha.addWidget(self.barra)
        todo.addLayout(derecha, 1)
        return pagina

    # ------------------------------------------------------------ archivos

    def elegir(self) -> None:
        patrones = " ".join(f"*{e} *{e.upper()}" for e in TODAS)
        rutas, _ = QFileDialog.getOpenFileNames(
            self,
            tr("Elige qué quieres revisar"),
            "",
            tr("Fotos, PDF y Office ({0});;Todos (*)", patrones),
        )
        self.anadir([Path(r) for r in rutas])

    def elegir_carpeta(self) -> None:
        if carpeta := QFileDialog.getExistingDirectory(self, tr("Elige una carpeta")):
            self.anadir([Path(carpeta)])

    def abrir_ejemplos(self) -> None:
        """Abre copias temporales: así se puede probar todo sin tocar la instalación."""
        self.ejemplos = self.ejemplos or QTemporaryDir()
        if not self.ejemplos.isValid():
            return
        rutas = []
        for origen in sorted((EJEMPLOS / idioma.actual()).iterdir()):
            destino = Path(self.ejemplos.path()) / origen.name
            if not destino.exists():
                shutil.copyfile(origen, destino)
            rutas.append(destino)
        self.anadir(rutas)

    def anadir(self, rutas: list[Path]) -> None:
        """Añade archivos y lo que haya dentro de las carpetas."""
        conocidas = {d.ruta: n for n, d in enumerate(self.documentos)}
        encontrados, cortado = buscar(rutas, MAX_ARCHIVOS)
        nuevos = [r for r in encontrados if r not in conocidas]
        hueco = MAX_ARCHIVOS - len(self.documentos)
        cortado, nuevos = cortado or len(nuevos) > hueco, nuevos[:hueco]
        self.tablero = None
        for ruta in nuevos:
            documento = Documento(ruta)
            self._apuntar(documento)
            self._revisar(documento)
        if rutas and not encontrados:
            self._avisar(
                tr("No hay nada que revisar"), tr("En esa carpeta no hay fotos, PDF ni Office.")
            )
        if encontrados:
            if self.paginas.currentIndex() == 0:
                movimiento.fundir(self.paginas, 240)
            self.paginas.setCurrentIndex(1)
            self.nota.margen = 96
            if len(encontrados) > 1:
                self.ir_a_resumen()
                self.ver_resumen.setFocus()
            else:
                self.lista.setFocus()
                primera = conocidas.get(encontrados[0], len(self.documentos) - 1)
                self._ir_a_archivo(primera)
        if cortado:
            self._avisar(
                tr("Hay demasiados archivos"),
                tr(
                    "Se revisan {0} como mucho. Vacía la lista para seguir con el resto, o usa la "
                    "terminal para carpetas grandes.",
                    MAX_ARCHIVOS,
                ),
            )

    def _avisar(self, titulo: str, detalle: str) -> None:
        cuadro = QMessageBox(self)
        cuadro.setWindowTitle("Trasluz")
        cuadro.setTextFormat(Qt.TextFormat.PlainText)
        cuadro.setText(titulo)
        cuadro.setInformativeText(detalle)
        cuadro.addButton(tr("Entendido"), QMessageBox.ButtonRole.AcceptRole)
        cuadro.open()

    def ir_a_resumen(self) -> None:
        movimiento.fundir(self.zona)
        self.en_resumen, self.tablero = True, None
        self.lista.blockSignals(True)
        self.lista.setCurrentRow(-1)
        self.lista.blockSignals(False)
        self._pintar()

    def _ir_a_archivo(self, fila: int | None = None) -> None:
        movimiento.fundir(self.zona)
        self.en_resumen = False
        if fila is not None and fila != self.lista.currentRow():
            self.lista.blockSignals(True)
            self.lista.setCurrentRow(fila)
            self.lista.blockSignals(False)
        self._pintar()

    def quitar_de_lista(self) -> None:
        fila = self.lista.currentRow()
        if not 0 <= fila < len(self.documentos):
            return
        antes = list(self.documentos)
        if len(antes) == 1:
            self._vaciar_lista()
        else:
            self.lista.blockSignals(True)
            del self.documentos[fila]
            self.lista.takeItem(fila)
            self.lista.blockSignals(False)
            self._ir_a_archivo(min(fila, len(self.documentos) - 1))
        self.nota.mostrar(
            tr("Archivo quitado de la lista"), tr("Deshacer"), lambda: self._restaurar(antes, fila)
        )

    def vaciar(self) -> None:
        antes = list(self.documentos)
        self._vaciar_lista()
        if antes:
            self.nota.mostrar(
                tr("Lista vaciada"), tr("Deshacer"), lambda: self._restaurar(antes, None)
            )

    def _vaciar_lista(self) -> None:
        self.nota.margen = 26
        movimiento.fundir(self.paginas, 200)
        self.documentos.clear()
        self.lista.blockSignals(True)
        self.lista.clear()
        self.lista.blockSignals(False)
        self.en_resumen, self.tablero = False, None
        self.paginas.setCurrentIndex(0)
        self.sobre.boton.setFocus()

    def _restaurar(self, documentos: list[Documento], fila: int | None) -> None:
        """Devuelve a la lista lo que se había quitado, con todo lo que se había elegido."""
        nuevos = [d for d in self.documentos if d not in documentos]
        self._vaciar_lista()
        for documento in [*documentos, *nuevos]:
            self._apuntar(documento)
            self._elemento(documento).poner(*documento.estado)
        self.paginas.setCurrentIndex(1)
        self.nota.margen = 96
        if fila is None and len(self.documentos) > 1:
            self.ir_a_resumen()
        else:
            self._ir_a_archivo(fila or 0)

    def _apuntar(self, documento: Documento) -> None:
        self.documentos.append(documento)
        pieza = EnLista(texto_seguro(documento.ruta.name, 300), documento.dibujo)
        elemento = QListWidgetItem()
        elemento.setSizeHint(pieza.sizeHint())
        # Un globo de ayuda interpreta HTML, y el nombre del archivo puede traerlo.
        elemento.setToolTip(f"<qt>{html.escape(texto_seguro(str(documento.ruta), 500))}</qt>")
        elemento.setData(Qt.ItemDataRole.AccessibleTextRole, texto_seguro(documento.ruta.name))
        self.lista.blockSignals(True)
        self.lista.addItem(elemento)
        self.lista.setItemWidget(elemento, pieza)
        self.lista.blockSignals(False)

    def _elemento(self, documento: Documento) -> EnLista:
        posicion = next(n for n, d in enumerate(self.documentos) if d is documento)
        return self.lista.itemWidget(self.lista.item(posicion))

    def _lanzar(self, tarea: _Tarea, bien, mal, prioridad: int = 0) -> None:
        self.tareas.add(tarea)
        tarea.aviso.bien.connect(bien)
        tarea.aviso.mal.connect(mal)
        for senal in (tarea.aviso.bien, tarea.aviso.mal):
            senal.connect(lambda *_: self.tareas.discard(tarea))
        self.hilos.start(tarea, prioridad)

    @staticmethod
    def _leer_palabras() -> list[str]:
        try:
            return preferencias.leer_palabras()
        except (OSError, UnicodeError):
            logging.exception(tr("No se puede leer la lista de palabras privadas"))
            return []

    def editar_palabras(self) -> None:
        dialogo = DialogoPalabras(self, self.palabras)
        if not dialogo.exec():
            return
        try:
            self.palabras = preferencias.guardar_palabras(dialogo.palabras())
        except OSError:
            self._avisar(
                tr("No se ha podido guardar la lista"), tr("Comprueba los permisos de tu cuenta.")
            )
            return
        # Lo que ya estaba revisado se vuelve a mirar con la lista nueva.
        for documento in self.documentos:
            if not (documento.resultado or documento.limpiando or documento.error):
                self._revisar(documento)

    def _revisar(self, documento: Documento) -> None:
        documento.vuelta += 1
        vuelta, previos = documento.vuelta, set(documento.elegidos)
        documento.informe = None
        self._refrescar(documento)

        def bien(informe: Informe) -> None:
            if documento.vuelta != vuelta:
                return
            documento.informe = informe
            decidibles = {h.clave for h in informe.de(Arreglo.DECIDIR)}
            documento.elegidos = {h.clave for h in informe.hallazgos if h.marcado}
            documento.elegidos |= previos & decidibles
            documento.pagina = informe.paginas[0] if informe.paginas else 0
            self._refrescar(documento)

        def mal(mensaje: str) -> None:
            if documento.vuelta == vuelta:
                documento.error = mensaje
                self._refrescar(documento)

        self._lanzar(_Tarea("analizar", documento.ruta, self.palabras), bien, mal)

    def _refrescar(self, documento: Documento) -> None:
        posicion = next((n for n, d in enumerate(self.documentos) if d is documento), None)
        if posicion is None:
            return  # se quitó de la lista mientras se revisaba
        self._elemento(documento).poner(*documento.estado)
        if self.en_resumen:
            if not self.repintar.isActive():
                self.repintar.start()
        elif self.lista.currentRow() == posicion:
            self._pintar()

    def _repintar_resumen(self) -> None:
        if self.en_resumen and self.documentos:
            self._pintar_resumen()

    def _actual(self) -> Documento | None:
        if self.en_resumen:
            return None
        fila = self.lista.currentRow()
        return self.documentos[fila] if 0 <= fila < len(self.documentos) else None

    # ------------------------------------------------------------ informe

    @staticmethod
    def _crear_hoja(arriba: int) -> tuple[QWidget, QVBoxLayout]:
        """Hoja con una columna que no se ensancha más de lo que se lee bien."""
        hoja = QWidget()
        hoja.setObjectName("papel")
        fuera = QHBoxLayout(hoja)
        fuera.setContentsMargins(32, arriba, 24, 36)
        fuera.setSpacing(0)
        columna = QWidget()
        columna.setMaximumWidth(860)
        caja = QVBoxLayout(columna)
        caja.setContentsMargins(0, 0, 0, 0)
        caja.setSpacing(4)
        fuera.addWidget(columna, 100)
        fuera.addStretch(1)
        return hoja, caja

    @staticmethod
    def _titular(
        caja: QVBoxLayout, titulo: str, tono: str, detalle: str, sello: Matasellos | None = None
    ) -> None:
        texto = QVBoxLayout()
        texto.setSpacing(6)
        texto.addWidget(etiqueta(titulo, "veredicto", tono))
        texto.addWidget(etiqueta(detalle, "suave"))
        texto.addStretch(1)
        fila = QHBoxLayout()
        fila.setSpacing(20)
        fila.addLayout(texto, 1)
        if sello:
            fila.addWidget(sello, 0, Qt.AlignmentFlag.AlignTop)
        caja.addLayout(fila)

    def _sello(self, documento: Documento, abajo: str) -> Matasellos:
        estampar, documento.sellado = not documento.sellado, True
        return Matasellos(abajo, estampar)

    def _poner_hoja(self, hoja: QWidget) -> None:
        # El botón pulsado puede estar en la hoja anterior: se borra cuando termine su aviso.
        if anterior := self.zona.takeWidget():
            anterior.hide()
            anterior.deleteLater()
        self.zona.setWidget(hoja)

    def _pintar(self) -> None:
        self.ver_resumen.setVisible(len(self.documentos) > 1)
        self.ver_resumen.setChecked(self.en_resumen)
        if self.en_resumen:
            self._pintar_resumen()
            return
        documento = self._actual()
        if documento is None:
            return
        hoja, caja = self._crear_hoja(22)
        self.filas = []
        cabecera = QHBoxLayout()
        nombre = Cita(texto_seguro(documento.ruta.name, 300), corte=Qt.TextElideMode.ElideMiddle)
        nombre.setObjectName("archivo")
        cabecera.addWidget(nombre, 1)
        if documento.informe and documento.informe.se_puede_tachar and not documento.resultado:
            tachar = BotonIcono("tachar", tr("Tachar zonas"), tr("Tachar zonas"), 16)
            tachar.setObjectName("enlace")
            tachar.setEnabled(not documento.limpiando)
            tachar.clicked.connect(self.tachar)
            cabecera.addWidget(tachar, 0, Qt.AlignmentFlag.AlignTop)
        if documento.informe:
            guardar = QPushButton(tr("Guardar informe"))
            guardar.setObjectName("enlace")
            guardar.clicked.connect(self.guardar_informe)
            cabecera.addWidget(guardar, 0, Qt.AlignmentFlag.AlignTop)
        fuera = BotonIcono("cerrar", tr("Quitar de la lista"), lado=18)
        fuera.clicked.connect(self.quitar_de_lista)
        cabecera.addWidget(fuera, 0, Qt.AlignmentFlag.AlignTop)
        caja.addLayout(cabecera)
        informe = documento.resultado.informe if documento.resultado else documento.informe
        if documento.error:
            self._titular(caja, tr("No se puede revisar"), "", documento.error)
        elif documento.resultado:
            self._pintar_resultado(caja, documento)
        elif informe is None:
            self._titular(
                caja, tr("Revisando…"), "", tr("Los archivos grandes pueden tardar un poco.")
            )
            caja.addSpacing(40)
            caja.addWidget(Escaner(), 0, Qt.AlignmentFlag.AlignHCenter)
        else:
            titulo, tono, detalle = FRASES[informe.veredicto]
            limpio = informe.veredicto is Veredicto.NADA
            sello = self._sello(documento, tr("SIN HALLAZGOS")) if limpio else None
            self._titular(caja, tr(titulo), tono, tr(detalle), sello)
            if documento.aviso:
                caja.addSpacing(14)
                caja.addWidget(pruebas([tr("No se ha creado la copia. {0}", documento.aviso)]))
            if documento.zonas:
                self._pintar_tachones(caja, documento)
            self._pintar_hallazgos(caja, documento, informe)
        if informe is not None and not documento.error:
            self._pintar_limites(caja, informe, bool(documento.resultado))
        caja.addStretch(1)
        self._poner_hoja(hoja)
        self._pintar_barra()
        self._pintar_vista()

    def _pintar_tachones(self, caja: QVBoxLayout, documento: Documento) -> None:
        caja.addSpacing(28)
        caja.addWidget(etiqueta(tr("Tus tachones"), "grupo"))
        fila = QHBoxLayout()
        fila.setSpacing(8)
        fila.addWidget(
            etiqueta(
                tr(
                    "{0}. Lo que hay debajo desaparece de la copia. Esas páginas pasan a ser una imagen."
                    if documento.dibujo == "pdf"
                    else "{0}. Lo que hay debajo desaparece de la copia.",
                    contar(documento.zonas),
                ),
                "suave",
            ),
            1,
        )
        for texto, accion in ((tr("Editar"), self.tachar), (tr("Quitar"), self._quitar_tachones)):
            boton = QPushButton(texto)
            boton.setObjectName("enlace")
            boton.setEnabled(not documento.limpiando)
            boton.clicked.connect(accion)
            fila.addWidget(boton, 0, Qt.AlignmentFlag.AlignTop)
        caja.addLayout(fila)

    def _quitar_tachones(self) -> None:
        if documento := self._actual():
            documento.zonas = {}
            self._pintar()

    def tachar(self) -> None:
        documento = self._actual()
        if documento is None or documento.informe is None or documento.limpiando:
            return

        def pedir(accion: str, bien, mal, *argumentos) -> None:
            self._lanzar(_Tarea(accion, documento.ruta, *argumentos), bien, mal, 1)

        editor = Editor(
            self,
            texto_seguro(documento.ruta.name, 100),
            documento.zonas,
            documento.pagina,
            documento.informe.familia == "pdf",
            self.palabras,
            pedir,
        )
        if editor.exec():
            documento.zonas = editor.zonas
            documento.pagina = editor.pagina
        editor.deleteLater()
        self._pintar()

    def _pintar_resultado(self, caja: QVBoxLayout, documento: Documento) -> None:
        resultado = documento.resultado
        graves = resultado.informe.veredicto is Veredicto.PARAR or bool(resultado.repetidos)
        detalle = tr(
            "Se llama «{0}». Todavía contiene información importante."
            if graves
            else "Se llama «{0}». Es la que debes enviar. El original sigue como estaba.",
            texto_seguro(resultado.copia.name, 300),
        )
        self._titular(
            caja,
            tr("Copia creada, pero revísala") if graves else tr("Copia creada"),
            "ambar" if graves else "verde",
            detalle,
            None if graves else self._sello(documento, tr("COPIA LIMPIA")),
        )
        if avisos := resultado.repetidos + resultado.avisos:
            caja.addSpacing(16)
            caja.addWidget(pruebas(avisos))
        quedan = resultado.informe.hallazgos
        if quedan:
            caja.addSpacing(28)
            caja.addWidget(etiqueta(tr("Sigue en la copia"), "grupo"))
            caja.addWidget(etiqueta(tr("Compruébalo antes de enviarla."), "suave"))
            for n, hallazgo in enumerate(quedan):
                if n:
                    caja.addWidget(separador())
                caja.addWidget(Fila(hallazgo))
        caja.addSpacing(28)
        caja.addWidget(etiqueta(tr("Se ha quitado"), "grupo"))
        caja.addSpacing(6)
        for titulo in resultado.quitado:
            fila = QHBoxLayout()
            fila.setContentsMargins(0, 4, 0, 4)
            fila.setSpacing(12)
            fila.addWidget(Punto("hecho", tr("Quitado")), 0, Qt.AlignmentFlag.AlignTop)
            fila.addWidget(etiqueta(titulo), 1)
            caja.addLayout(fila)

    def _pintar_hallazgos(self, caja: QVBoxLayout, documento: Documento, informe: Informe) -> None:
        for arreglo, titulo, detalle in GRUPOS:
            hallazgos = informe.de(arreglo)
            if not hallazgos:
                continue
            decidir = arreglo is Arreglo.DECIDIR and informe.se_puede_limpiar
            caja.addSpacing(28)
            cabecera = QHBoxLayout()
            cabecera.addWidget(etiqueta(tr(titulo), "grupo"), 1)
            if decidir and len(hallazgos) > 1:
                todo = QPushButton(tr("Quitar todo"))
                todo.setObjectName("enlace")
                todo.setCursor(Qt.CursorShape.PointingHandCursor)
                todo.clicked.connect(self.elegir_todo)
                cabecera.addWidget(todo)
            caja.addLayout(cabecera)
            caja.addWidget(etiqueta(tr(detalle), "suave"))
            caja.addSpacing(4)
            for n, hallazgo in enumerate(hallazgos):
                if n:
                    caja.addWidget(separador())
                # Lo que hay que decidir se enseña ya explicado.
                fila = Fila(
                    hallazgo,
                    hallazgo.clave in documento.elegidos if decidir else None,
                    abierta=arreglo is Arreglo.DECIDIR,
                )
                if fila.interruptor:
                    fila.interruptor.setEnabled(not documento.limpiando)
                    fila.cambiada.connect(self._marcar)
                    self.filas.append(fila)
                caja.addWidget(fila)

    @staticmethod
    def _pintar_limites(caja: QVBoxLayout, informe: Informe, copia: bool) -> None:
        avisos = [] if copia else informe.advertencias
        for titulo, textos in (
            (tr("Ten en cuenta"), avisos),
            (tr("Lo que no se ha revisado"), informe.sin_revisar),
        ):
            if textos:
                caja.addSpacing(28)
                caja.addWidget(etiqueta(titulo, "grupo"))
                for texto in textos:
                    caja.addWidget(etiqueta(texto, "suave"))
        if informe.familia == "imagen":
            caja.addSpacing(24)
            caja.addWidget(
                etiqueta(
                    tr(
                        "No se analiza lo que aparece en la imagen, como caras, matrículas o pantallas."
                    ),
                    "pequeno",
                )
            )

    def elegir_todo(self) -> None:
        for fila in self.filas:
            fila.interruptor.setChecked(True)

    def _marcar(self, clave: str, si: bool) -> None:
        documento = self._actual()
        if documento is not None:
            (documento.elegidos.add if si else documento.elegidos.discard)(clave)
            self._pintar_barra()

    # ------------------------------------------------------------ resumen

    def _pintar_resumen(self) -> None:
        """Crea el resumen una vez y después solo actualiza lo que cambia."""
        trabajando = self._trabajando()
        if self.tablero is None or (self.tablero["trabajando"] and not trabajando):
            # Al terminar se rehace para poner lo más urgente arriba.
            self._crear_resumen()
        tablero = self.tablero
        tablero["trabajando"] = trabajando
        titulo, tono, detalle = self._frase_resumen()
        tablero["titulo"].setText(titulo)
        entonar(tablero["titulo"], tono)
        tablero["detalle"].setText(detalle)
        total = len(self.documentos)
        if any(d.limpiando for d in self.documentos):
            hechos = sum(not d.limpiando for d in self.documentos)
        else:
            hechos = sum(bool(d.informe or d.error) for d in self.documentos)
        tablero["progreso"].poner(hechos / total)
        tablero["progreso"].setVisible(trabajando)
        tablero["opcion"].setVisible(
            any(d.se_puede_limpiar and d.informe.de(Arreglo.DECIDIR) for d in self.documentos)
        )
        for documento, tarjeta in tablero["tarjetas"]:
            tarjeta.poner(*self._resumir_archivo(documento))
        self._pintar_barra_resumen()

    def _trabajando(self) -> bool:
        return any(d.limpiando or (d.informe is None and not d.error) for d in self.documentos)

    def _frase_resumen(self) -> tuple[str, str, str]:
        total = len(self.documentos)
        limpiando = sum(d.limpiando for d in self.documentos)
        pendientes = sum(d.informe is None and not d.error for d in self.documentos)
        graves = sum(self._es_grave(d) for d in self.documentos)
        if pendientes:
            return (
                tr("Revisando…"),
                "",
                tr("{0} de {1} archivos revisados.", total - pendientes, total),
            )
        if limpiando:
            return tr("Creando las copias…"), "", tr("Quedan {0} de {1}.", limpiando, total)
        if graves:
            detalle = tr("{0} de {1} archivos llevan algo importante.", graves, total)
            return tr("Hay archivos que no deberías enviar así"), "rojo", detalle
        if any(d.se_puede_limpiar for d in self.documentos):
            detalle = tr("Puedes quitarlos creando copias limpias.")
            return tr("Nada importante, pero hay detalles"), "ambar", detalle
        if any(d.resultado for d in self.documentos):
            return tr("Todo revisado"), "verde", tr("Envía las copias limpias, no los originales.")
        return tr("Todo revisado"), "verde", tr("Mira cada archivo para ver los avisos.")

    @staticmethod
    def _resumir_archivo(documento: Documento) -> tuple[str, str, str, str]:
        simbolo, estado = documento.estado
        tono = {"parar": "rojo", "revisar": "ambar", "incompleto": "ambar"}.get(
            simbolo, "verde" if simbolo in ("hecho", "nada") else ""
        )
        informe = documento.resultado.informe if documento.resultado else documento.informe
        detalle = documento.error or documento.aviso
        if informe and not detalle:
            detalle = ", ".join(
                h.titulo if k == 0 else h.titulo[0].lower() + h.titulo[1:]
                for k, h in enumerate(informe.hallazgos[:4])
            )
        return detalle, simbolo, estado, tono

    def _crear_resumen(self) -> None:
        self.filas = []
        altura = self.zona.verticalScrollBar().value() if self.tablero else 0
        hoja, caja = self._crear_hoja(26)
        titulo, detalle = etiqueta("", "veredicto"), etiqueta("", "suave")
        progreso = Progreso()
        caja.addWidget(titulo)
        caja.addSpacing(2)
        caja.addWidget(detalle)
        caja.addSpacing(14)
        caja.addWidget(progreso)
        caja.addSpacing(8)

        opcion = QWidget()
        fila = QHBoxLayout(opcion)
        fila.setContentsMargins(0, 0, 0, 14)
        fila.setSpacing(16)
        texto = QVBoxLayout()
        texto.setSpacing(3)
        texto.addWidget(etiqueta(tr("Quitar también el contenido oculto"), "hallazgo"))
        texto.addWidget(
            etiqueta(
                tr(
                    "Comentarios, notas, cambios, hojas y diapositivas ocultas, adjuntos y texto "
                    "tapado. Si lo dejas apagado, vale lo que elijas en cada archivo."
                ),
                "suave",
            )
        )
        fila.addLayout(texto, 1)
        interruptor = Interruptor(
            tr("Quitar también el contenido oculto"), self.todo_en_lote, tr("Sí"), tr("No")
        )
        interruptor.toggled.connect(self._elegir_lote)
        fila.addWidget(interruptor)
        caja.addWidget(opcion)
        caja.addWidget(separador())
        caja.addSpacing(6)

        tarjetas = []
        orden = sorted(
            range(len(self.documentos)), key=lambda n: self._urgencia(self.documentos[n])
        )
        for n in orden:
            documento = self.documentos[n]
            tarjeta = Tarjeta(texto_seguro(documento.ruta.name, 300), documento.dibujo)
            tarjeta.abierta.connect(lambda d=documento: self._abrir_documento(d))
            caja.addWidget(tarjeta)
            tarjetas.append((documento, tarjeta))
        caja.addStretch(1)
        self.tablero = {
            "titulo": titulo,
            "detalle": detalle,
            "progreso": progreso,
            "opcion": opcion,
            "tarjetas": tarjetas,
            "trabajando": False,
        }
        self._poner_hoja(hoja)
        self.panel.hide()
        if altura:
            hoja.adjustSize()
            self.zona.verticalScrollBar().setValue(altura)

    def _abrir_documento(self, documento: Documento) -> None:
        self._ir_a_archivo(next(n for n, d in enumerate(self.documentos) if d is documento))

    @staticmethod
    def _es_grave(documento: Documento) -> bool:
        informe = documento.resultado.informe if documento.resultado else documento.informe
        repetidos = documento.resultado and documento.resultado.repetidos
        return bool(repetidos) or bool(informe) and informe.veredicto is Veredicto.PARAR

    def _urgencia(self, documento: Documento) -> int:
        if self._es_grave(documento):
            return 0
        if documento.resultado:
            return 4
        if documento.error:
            return 3
        return 1 if documento.informe is None or documento.informe.hallazgos else 2

    def _elegir_lote(self, si: bool) -> None:
        self.todo_en_lote = si
        self._pintar_barra_resumen()

    def _pintar_barra_resumen(self) -> None:
        trabajando = self._trabajando()
        self.franja.trabajar(trabajando)
        self.barra.show()
        copias = self._copias()
        self.copiar.setVisible(bool(copias) and not trabajando)
        self.copiar.setText(tr("Copiar archivos") if len(copias) > 1 else tr("Copiar archivo"))
        listos = [d for d in self.documentos if self._para_lote(d)]
        hechas = sum(d.resultado is not None for d in self.documentos)
        if listos:
            copias = (
                tr("1 copia limpia") if len(listos) == 1 else tr("{0} copias limpias", len(listos))
            )
            self._resumir(
                tr("Se crearán {0}", copias), tr("Cada una se guarda junto a su original.")
            )
        elif hechas:
            copias = tr("1 copia creada") if hechas == 1 else tr("{0} copias creadas", hechas)
            self._resumir(copias, tr("Están junto a los originales."))
        else:
            self._resumir(
                tr("Revisando los archivos") if trabajando else tr("No hay nada que quitar"), ""
            )
        self.segundo.setText(tr("Guardar informe"))
        self.segundo.setEnabled(not trabajando)
        if self._carpeta_comun() and not listos and not trabajando:
            self.principal.setText(tr("Abrir la carpeta"))
            self.principal.setEnabled(True)
            return
        self.principal.setText(tr("Limpiar todos"))
        self.principal.setEnabled(bool(listos) and not trabajando)

    def _carpeta_comun(self) -> Path | None:
        """Carpeta de las copias, si están todas en la misma."""
        carpetas = {d.resultado.copia.parent for d in self.documentos if d.resultado}
        return carpetas.pop() if len(carpetas) == 1 else None

    def _para_lote(self, documento: Documento) -> bool:
        return documento.se_puede_limpiar and bool(
            documento.zonas
            or documento.informe.de(Arreglo.AUTOMATICO)
            or documento.a_quitar(self.todo_en_lote)
        )

    def limpiar_todos(self) -> None:
        for documento in self.documentos:
            if self._para_lote(documento):
                documento.elegidos = documento.a_quitar(self.todo_en_lote)
                self._limpiar(documento, None)
        self._pintar()

    def guardar_informe(self) -> None:
        destino, _ = QFileDialog.getSaveFileName(
            self, tr("Guardar informe"), tr("Informe de Trasluz.html"), tr("Página web (*.html)")
        )
        if destino:
            self._escribir_informe(Path(destino))

    def _escribir_informe(self, destino: Path) -> None:
        actual = self._actual()
        texto = constancia.crear(
            constancia.Revisado(d.ruta, d.informe, d.resultado, d.error)
            for d in ([actual] if actual else self.documentos)
        )
        try:
            destino.write_text(texto, encoding="utf-8")
        except OSError:
            self._avisar(
                tr("No se ha podido guardar"), tr("Elige otra carpeta y vuelve a intentarlo.")
            )
            return
        self.nota.mostrar(
            tr("Informe guardado"),
            tr("Abrir"),
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(destino))),
        )

    # ------------------------------------------------------------ barra inferior

    def _pintar_barra(self) -> None:
        documento = self._actual()
        if documento is None:
            return
        informe = documento.informe
        self.copiar.setVisible(bool(documento.resultado))
        self.copiar.setText(tr("Copiar archivo"))
        self.franja.trabajar(documento.limpiando or (informe is None and not documento.error))
        if documento.resultado:
            self.barra.show()
            carpeta = texto_seguro(str(documento.resultado.copia.parent), 300)
            self._resumir(tr("Guardada en"), carpeta)
            self.segundo.setText(tr("Crear otra copia"))
            self.segundo.setEnabled(True)
            self.principal.setText(tr("Abrir la carpeta"))
            self.principal.setEnabled(True)
            return
        self.segundo.setText(tr("Elegir carpeta"))
        self.principal.setText(
            tr("Creando la copia…") if documento.limpiando else tr("Crear copia limpia")
        )
        if informe is None or documento.error or not (informe.hallazgos or documento.zonas):
            self.barra.hide()
            return
        self.barra.show()
        quitar = [
            h
            for h in informe.hallazgos
            if h.arreglo is Arreglo.AUTOMATICO or h.clave in documento.elegidos
        ]
        quedan = [h for h in informe.hallazgos if h not in quitar]
        graves = sum(h.gravedad is Gravedad.ALTA for h in quedan)
        if not informe.se_puede_limpiar:
            self._resumir(tr("No se puede crear una copia de este archivo"), "")
        elif not quitar and documento.zonas:
            self._resumir(contar(documento.zonas), "")
        elif not quitar:
            posible = bool(informe.de(Arreglo.DECIDIR))
            self._resumir(
                tr("Elige algo que quitar")
                if posible
                else tr("Aquí no hay nada que se pueda quitar"),
                "",
            )
        else:
            hechas = (
                tr("Se quita 1 cosa")
                if len(quitar) == 1
                else tr("Se quitan {0} cosas", len(quitar))
            )
            resto = tr("No queda nada de lo encontrado")
            if quedan:
                n = len(quedan)
                if n == 1:
                    resto = tr("Queda 1 y es importante") if graves else tr("Queda 1")
                elif graves == n:
                    resto = tr("Quedan {0} y son importantes", n)
                elif graves == 1:
                    resto = tr("Quedan {0}, 1 importante", n)
                else:
                    resto = (
                        tr("Quedan {0}, {1} importantes", n, graves)
                        if graves
                        else tr("Quedan {0}", n)
                    )
            if documento.zonas:
                hechas = tr("{0}, más {1}", hechas, contar(documento.zonas))
            self._resumir(hechas, resto, "rojo" if graves else "")
        activo = (
            bool(quitar or documento.zonas) and informe.se_puede_limpiar and not documento.limpiando
        )
        self.principal.setEnabled(activo)
        self.segundo.setEnabled(activo)

    def _resumir(self, titulo: str, detalle: str, tono: str = "") -> None:
        self.resumen.setText(titulo)
        self.resto.setText(detalle)
        self.resto.setVisible(bool(detalle))
        entonar(self.resto, tono)

    # ------------------------------------------------------------ vista previa

    def _pintar_vista(self) -> None:
        documento = self._actual()
        cabe = self.width() >= ANCHO_CON_VISTA
        self.panel.setVisible(cabe and documento is not None and not documento.error)
        if documento is None or not cabe or documento.error:
            return
        self.panel.poner_copia(bool(documento.resultado), documento.ver_copia)
        if documento.informe is None:
            self.panel.esperar()
            return
        ruta = documento.resultado.copia if documento.ver_copia else documento.ruta
        clave = (ruta, documento.pagina)
        if clave in documento.vistas:
            vista = documento.vistas[clave]
            if isinstance(vista, str):
                self.panel.esperar(vista)
            else:
                if not documento.ver_copia and (zonas := documento.zonas.get(vista.pagina)):
                    marcas = [*vista.marcas, *(Marca("tachon", *z) for z in zonas)]
                    vista = replace(vista, marcas=marcas)
                self.panel.ensenar(vista)
            return
        documento.vistas[clave] = tr("Preparando la vista previa…")
        self.panel.esperar()

        def bien(vista: Vista) -> None:
            documento.vistas[clave] = vista
            if self._actual() is documento:
                self._pintar_vista()

        def mal(mensaje: str) -> None:
            documento.vistas[clave] = tr("No se puede mostrar. {0}", mensaje)
            if self._actual() is documento:
                self._pintar_vista()

        # Menos prioridad que revisar y limpiar.
        self._lanzar(_Tarea("ver", ruta, documento.pagina), bien, mal, prioridad=-1)

    def _ir_a_pagina(self, pagina: int) -> None:
        documento = self._actual()
        if documento is not None:
            documento.pagina = pagina
            self._pintar_vista()

    def _comparar(self, copia: bool) -> None:
        documento = self._actual()
        if documento is not None and documento.resultado:
            documento.ver_copia = copia
            self._pintar_vista()

    def resizeEvent(self, evento) -> None:
        super().resizeEvent(evento)
        cabe = self.width() >= ANCHO_CON_VISTA
        if not self.en_resumen and cabe == self.panel.isHidden():
            self._pintar_vista()

    # ------------------------------------------------------------ acciones

    def _crear_con_teclado(self) -> None:
        documento = self._actual()
        if self.en_resumen and self.principal.isEnabled():
            self.limpiar_todos()
        if documento and not documento.resultado and self.principal.isEnabled():
            self._principal()

    def _integrar(self, si: bool, avisar: bool = True) -> None:
        try:
            (integracion.instalar if si else integracion.quitar)()
        except OSError:
            self._avisar(
                tr("No se ha podido cambiar el menú"), tr("Comprueba los permisos de tu cuenta.")
            )
            return
        if si and avisar:
            self._avisar(
                tr("Añadido al clic derecho"),
                tr(
                    "Verás «{0}» en el menú de tus archivos. En Windows 11 está en «Mostrar más "
                    "opciones», y en GNOME, dentro de «Scripts».",
                    tr(integracion.TITULO),
                ),
            )

    def _copias(self) -> list[Path]:
        elegidos = self.documentos if self.en_resumen else [self._actual()]
        return [d.resultado.copia for d in elegidos if d and d.resultado]

    def copiar_archivos(self) -> None:
        """Deja las copias en el portapapeles, como al copiarlas en el explorador."""
        copias = [c for c in self._copias() if c.exists()]
        if not copias:
            self.nota.mostrar(tr("La copia ya no está donde se guardó"))
            return
        datos = QMimeData()
        datos.setUrls([QUrl.fromLocalFile(str(c)) for c in copias])
        QGuiApplication.clipboard().setMimeData(datos)
        self.nota.mostrar(
            tr("Copia lista para pegar en tu correo o chat")
            if len(copias) == 1
            else tr("{0} copias listas para pegar en tu correo o chat", len(copias))
        )

    def _reducir_animaciones(self, si: bool) -> None:
        movimiento.ajustar(si)
        if self.recordar:
            QSettings().setValue("reducir", si)

    def _atajos(self) -> None:
        atajos = (
            ("Ctrl+O", tr("Añadir archivos")),
            (tr("Ctrl+Intro"), tr("Crear la copia limpia")),
            (tr("Supr"), tr("Quitar un archivo de la lista")),
            (tr("Tab y flechas"), tr("Moverse por la ventana")),
            ("Ctrl+Z", tr("Deshacer un tachón")),
            ("Ctrl+F", tr("Buscar texto para tachar")),
            (tr("Ctrl y rueda"), tr("Acercar la página al tachar")),
        )
        cuadro = QDialog(self)
        cuadro.setWindowTitle(tr("Atajos de teclado"))
        caja = QVBoxLayout(cuadro)
        caja.setContentsMargins(30, 26, 30, 24)
        caja.setSpacing(12)
        for tecla, accion in atajos:
            fila = QHBoxLayout()
            fila.setSpacing(28)
            fila.addWidget(etiqueta(accion), 1)
            combinacion = etiqueta(tecla, "hallazgo")
            combinacion.setWordWrap(False)
            combinacion.setMinimumWidth(0)
            fila.addWidget(combinacion)
            caja.addLayout(fila)
        caja.addSpacing(10)
        cerrar = QPushButton(tr("Cerrar"))
        cerrar.clicked.connect(cuadro.accept)
        caja.addWidget(cerrar, 0, Qt.AlignmentFlag.AlignRight)
        cuadro.setMinimumWidth(430)
        cuadro.exec()
        cuadro.deleteLater()

    def _principal(self) -> None:
        if self.en_resumen:
            if any(self._para_lote(d) for d in self.documentos):
                self.limpiar_todos()
            elif carpeta := self._carpeta_comun():
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(carpeta)))
            return
        documento = self._actual()
        if documento is None:
            return
        if documento.resultado:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(documento.resultado.copia.parent)))
        else:
            self._limpiar(documento, None)

    def _secundario(self) -> None:
        if self.en_resumen:
            self.guardar_informe()
            return
        documento = self._actual()
        if documento is None:
            return
        if documento.resultado:
            documento.resultado, documento.ver_copia = None, False
            documento.sellado = False
            self._refrescar(documento)
            return
        carpeta = QFileDialog.getExistingDirectory(
            self, tr("Dónde guardar la copia"), str(documento.ruta.parent)
        )
        if carpeta:
            self._limpiar(documento, Path(carpeta))

    def _limpiar(self, documento: Documento, carpeta: Path | None) -> None:
        if documento.limpiando or documento.informe is None:
            return
        documento.limpiando, documento.aviso = True, ""
        if not self.en_resumen:
            for fila in self.filas:
                fila.interruptor.setEnabled(False)
        self._elemento(documento).poner(*documento.estado)
        if not self.en_resumen:
            self._pintar_barra()

        def bien(resultado: Resultado) -> None:
            documento.limpiando, documento.resultado = False, resultado
            documento.ver_copia = True
            self._refrescar(documento)

        def mal(mensaje: str) -> None:
            documento.limpiando, documento.aviso = False, mensaje
            self._refrescar(documento)

        huella = documento.informe.huella
        elegidos = set(documento.elegidos)
        tarea = _Tarea(
            "limpiar",
            documento.ruta,
            elegidos,
            carpeta,
            huella,
            {n: list(z) for n, z in documento.zonas.items()},
            self.palabras,
        )
        self._lanzar(tarea, bien, mal, 1)

    def _cambiar_tema(self, modo: str) -> None:
        tema.aplicar(modo)
        if self.recordar:
            QSettings().setValue("tema", modo)

    def _acerca_de(self) -> None:
        cuadro = QMessageBox(self)
        cuadro.setWindowTitle(tr("Acerca de"))
        cuadro.setTextFormat(Qt.TextFormat.PlainText)
        cuadro.setIconPixmap(self.windowIcon().pixmap(56, 56))
        cuadro.setText(f"Trasluz {__version__}")
        cuadro.setInformativeText(
            tr(
                "Programa libre con licencia MIT. Funciona sin internet y no guarda "
                "estadísticas.\n\nNinguna herramienta puede asegurar que un archivo no revela "
                "nada. Mira siempre la copia antes de enviarla."
            )
        )
        cuadro.addButton(tr("Cerrar"), QMessageBox.ButtonRole.AcceptRole)
        cuadro.exec()

    # ------------------------------------------------------------ arrastrar y soltar

    @staticmethod
    def _rutas(evento) -> list[Path]:
        return [Path(u.toLocalFile()) for u in evento.mimeData().urls() if u.isLocalFile()]

    def dragEnterEvent(self, evento) -> None:
        if self._rutas(evento):
            evento.setDropAction(Qt.DropAction.CopyAction)
            evento.accept()
            self._encima(True)

    def dragLeaveEvent(self, _evento) -> None:
        self._encima(False)

    def _encima(self, si: bool) -> None:
        if self.paginas.currentIndex() == 0:
            self.sobre.marcar(si)
        else:
            self.soltar.marcar(si)

    def dropEvent(self, evento) -> None:
        self._encima(False)
        # Copiar y no mover: el explorador nunca debe borrar el original.
        evento.setDropAction(Qt.DropAction.CopyAction)
        evento.accept()
        self.anadir(self._rutas(evento))

    def closeEvent(self, evento) -> None:
        if self.recordar:
            QSettings().setValue("ventana", self.saveGeometry())
        self.hilos.clear()
        super().closeEvent(evento)

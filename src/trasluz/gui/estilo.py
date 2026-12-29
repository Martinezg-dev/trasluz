"""Colores, tipografía, iconos y hoja de estilo. Toma los azules y rojos del correo aéreo."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QByteArray, QObject, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

FUENTES = Path(__file__).parent / "fuentes"


@dataclass(frozen=True)
class Colores:
    mesa: str  # fondo sobre el que descansan el sobre y la vista previa
    papel: str
    relieve: str  # selección, pruebas y controles al pasar por encima
    tinta: str
    suave: str
    linea: str
    borde: str  # contornos de controles, con contraste suficiente
    azul: str
    azul_encima: str
    sobre_azul: str
    rojo: str
    ambar: str
    verde: str
    franja_azul: str
    franja_roja: str
    luz: str  # resplandor al trasluz
    nota: str  # acción sobre el aviso breve, que va con los colores al revés
    nota_encima: str


CLARO = Colores(
    mesa="#E4EAF1",
    papel="#FFFFFF",
    relieve="#EFF3F8",
    tinta="#16243A",
    suave="#4E5C70",
    linea="#D9E0E9",
    borde="#7A889B",
    azul="#1D4F9C",
    azul_encima="#163E7C",
    sobre_azul="#FFFFFF",
    rojo="#B3202C",
    ambar="#855000",
    verde="#17663F",
    franja_azul="#1D4F9C",
    franja_roja="#CE2F3B",
    luz="#FFE28A",
    nota="#A9C8F7",
    nota_encima="#2B3B55",
)
OSCURO = Colores(
    mesa="#111927",
    papel="#1A2436",
    relieve="#243047",
    tinta="#EDF1F6",
    suave="#A9B5C5",
    linea="#303D54",
    borde="#8493A8",
    azul="#8DB4F0",
    azul_encima="#AAC8F6",
    sobre_azul="#0F1A2B",
    rojo="#FF8F96",
    ambar="#F0B95B",
    verde="#76CFA0",
    franja_azul="#4C7FCC",
    franja_roja="#D9505A",
    luz="#8A6A1E",
    nota="#1D4F9C",
    nota_encima="#D3DCE8",
)


class Tema(QObject):
    """Tema en uso. Las piezas leen los colores al pintarse, así que cambia al momento."""

    cambiado = Signal()

    def __init__(self):
        super().__init__()
        self.modo = "sistema"
        self.c = CLARO

    @property
    def oscuro(self) -> bool:
        return self.c is OSCURO

    def aplicar(self, modo: str | None = None) -> None:
        self.modo = modo or self.modo
        app = QApplication.instance()
        oscuro = self.modo == "oscuro" or (
            self.modo == "sistema" and app.styleHints().colorScheme() == Qt.ColorScheme.Dark
        )
        self.c = OSCURO if oscuro else CLARO
        app.setStyleSheet(hoja(self.c))
        self.cambiado.emit()


tema = Tema()


# ---------------------------------------------------------------- iconos

_TRAZOS = {
    "foto": '<rect x="3" y="4.5" width="18" height="15" rx="2"/><circle cx="8.5" cy="10" r="1.6"/>'
    '<path d="M3.5 17l5-4.2 3.5 3 4-4.3 4.7 5"/>',
    "word": '<path d="M6 3h8.5L19 7.5V21H6z"/><path d="M14 3v5h5M9 12.5h7M9 16h7"/>',
    "pdf": '<path d="M6 3h8.5L19 7.5V21H6z"/><path d="M14 3v5h5"/>'
    '<path d="M9 13h7v3.5H9z" fill="currentColor"/>',
    "excel": '<path d="M6 3h8.5L19 7.5V21H6z"/><path d="M14 3v5h5M9 12h7v5.5H9zM12.5 12v5.5M9 14.8h7"/>',
    "powerpoint": '<rect x="3" y="4.5" width="18" height="12" rx="1.5"/>'
    '<path d="M12 16.5V20M8.5 20.5h7M7.5 13v-2.5M12 13V8M16.5 13V9.5"/>',
    "resumen": '<path d="M4 6h2M4 12h2M4 18h2M9.5 6H20M9.5 12H20M9.5 18H20"/>',
    "ampliar": '<path d="M14 4h6v6M20 4l-7 7M10 20H4v-6M4 20l7-7"/>',
    "archivo": '<path d="M6 3h8.5L19 7.5V21H6z"/><path d="M14 3v5h5"/>',
    "mas": '<path d="M12 5v14M5 12h14"/>',
    "menos": '<path d="M5 12h14"/>',
    "deshacer": '<path d="M9 14L4.5 9.5 9 5"/><path d="M5 9.5h9a5 5 0 0 1 0 10h-4"/>',
    "rehacer": '<path d="M15 14l4.5-4.5L15 5"/><path d="M19 9.5h-9a5 5 0 0 0 0 10h4"/>',
    "tachar": '<rect x="3" y="8" width="18" height="8" rx="1" fill="currentColor"/>',
    "cerrar": '<path d="M6 6l12 12M18 6L6 18"/>',
    "abajo": '<path d="M6 9.5l6 6 6-6"/>',
    "arriba": '<path d="M6 14.5l6-6 6 6"/>',
    "izquierda": '<path d="M14.5 6l-6 6 6 6"/>',
    "derecha": '<path d="M9.5 6l6 6-6 6"/>',
    "ajustes": '<path d="M4 7.5h9M19 7.5h1M4 16.5h1M11 16.5h9"/><circle cx="16" cy="7.5" r="2.6"/>'
    '<circle cx="8" cy="16.5" r="2.6"/>',
    "carpeta": '<path d="M3 6.5h6l2 2.5h10v10H3z"/>',
}


def icono(nombre: str, color: str, lado: int = 20) -> QIcon:
    trazo = _TRAZOS[nombre].replace("currentColor", color)
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
        f'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">{trazo}</svg>'
    )
    dibujante = QSvgRenderer(QByteArray(svg.encode()))
    resultado = QIcon()
    for escala in (1, 1.25, 1.5, 2, 3):
        mapa = QPixmap(round(lado * escala), round(lado * escala))
        mapa.fill(Qt.GlobalColor.transparent)
        pintor = QPainter(mapa)
        dibujante.render(pintor, QRectF(0, 0, mapa.width(), mapa.height()))
        pintor.end()
        mapa.setDevicePixelRatio(escala)
        resultado.addPixmap(mapa)
    return resultado


def color(valor: str, opacidad: float = 1.0) -> QColor:
    resultado = QColor(valor)
    resultado.setAlphaF(opacidad)
    return resultado


def cargar_fuente() -> QFont:
    for archivo in sorted(FUENTES.glob("*.ttf")):
        QFontDatabase.addApplicationFont(str(archivo))
    fuente = QFont("Archivo")
    fuente.setPixelSize(15)
    fuente.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return fuente


def hoja(c: Colores) -> str:
    return f"""
    QWidget {{ color: {c.tinta}; font-family: "Archivo"; font-size: 15px; }}
    QMainWindow, QMessageBox, QDialog, #mesa {{ background: {c.mesa}; }}
    #papel, #lateral, #barra, #cabecera {{ background: {c.papel}; }}
    #lateral {{ border-right: 1px solid {c.linea}; }}
    #mesa[lado="derecho"] {{ border-left: 1px solid {c.linea}; }}
    #cabecera {{ border-bottom: 1px solid {c.linea}; }}
    #barra {{ border-top: 1px solid {c.linea}; }}
    QLabel {{ background: transparent; }}
    #portada {{ font-size: 38px; font-weight: 700; }}
    #marca {{ font-size: 16px; font-weight: 700; }}
    #archivo {{ font-size: 15px; font-weight: 600; color: {c.suave}; }}
    #veredicto {{ font-size: 33px; font-weight: 700; }}
    [tono="rojo"] {{ color: {c.rojo}; }}
    [tono="ambar"] {{ color: {c.ambar}; }}
    [tono="verde"] {{ color: {c.verde}; }}
    #grupo {{ font-size: 18px; font-weight: 700; }}
    #hallazgo {{ font-weight: 600; }}
    #suave {{ color: {c.suave}; }}
    #pequeno {{ font-size: 13px; }}
    #pequeno[tono=""] {{ color: {c.suave}; }}
    #cita {{ font-size: 14px; }}
    #cita[tono=""] {{ color: {c.suave}; }}
    #prueba {{ background: {c.relieve}; border-radius: 5px; }}
    #prueba_texto {{ font-size: 14px; }}
    #en_lista {{ font-size: 15px; }}
    #nota {{ background: {c.tinta}; border-radius: 8px; }}
    #nota_texto {{ color: {c.papel}; }}
    #nota QPushButton#nota_boton {{
        background: transparent; border: none; color: {c.nota}; padding: 6px 10px;
    }}
    #nota QPushButton:hover {{ background: {c.nota_encima}; }}
    #separador {{ background: {c.linea}; border: none; max-height: 1px; min-height: 1px; }}

    QPushButton {{
        background: {c.papel}; color: {c.azul}; border: 1px solid {c.borde};
        border-radius: 5px; padding: 9px 16px; font-weight: 600;
    }}
    QPushButton:hover {{ border-color: {c.azul}; background: {c.relieve}; }}
    QPushButton:pressed {{ background: {c.linea}; }}
    QPushButton:disabled {{ color: {c.suave}; border-color: {c.linea}; background: transparent; }}
    QPushButton#principal {{
        background: {c.azul}; color: {c.sobre_azul}; border: 2px solid {c.azul}; padding: 9px 20px;
    }}
    QPushButton#principal:hover {{ background: {c.azul_encima}; border-color: {c.azul_encima}; }}
    QPushButton#principal:pressed {{ background: {c.tinta}; border-color: {c.tinta}; }}
    QPushButton#principal:disabled {{
        background: {c.linea}; border-color: {c.linea}; color: {c.suave};
    }}
    QPushButton#enlace {{
        background: transparent; border: 2px solid transparent; padding: 4px 6px; font-size: 14px;
    }}
    QPushButton#enlace:hover {{ background: {c.relieve}; }}
    QPushButton#icono {{
        background: transparent; border: 2px solid transparent; padding: 5px;
    }}
    QPushButton#icono:hover {{ background: {c.relieve}; }}
    QPushButton#icono::menu-indicator {{ image: none; width: 0; }}

    QLineEdit, QPlainTextEdit {{
        background: {c.papel}; border: 1px solid {c.borde}; border-radius: 5px; padding: 9px 12px;
        selection-background-color: {c.azul}; selection-color: {c.sobre_azul};
    }}
    QLineEdit:focus, QPlainTextEdit:focus {{ border: 2px solid {c.azul}; padding: 8px 11px; }}
    QLineEdit:disabled {{ color: {c.suave}; border-color: {c.linea}; }}

    QPushButton[tramo="si"] {{
        background: transparent; color: {c.suave}; border: 1px solid {c.borde}; border-radius: 0;
        padding: 6px 14px; font-size: 14px;
    }}
    QPushButton[tramo="si"][extremo="izquierdo"] {{
        border-top-left-radius: 5px; border-bottom-left-radius: 5px; border-right: none;
    }}
    QPushButton[tramo="si"][extremo="derecho"] {{
        border-top-right-radius: 5px; border-bottom-right-radius: 5px;
    }}
    QPushButton[tramo="si"]:checked {{ background: {c.azul}; color: {c.sobre_azul}; }}

    QPushButton#resumen {{
        background: transparent; color: {c.tinta}; border: 1px solid transparent; text-align: left;
        padding: 11px 10px; border-radius: 5px;
    }}
    QPushButton#resumen:hover, QPushButton#resumen:checked {{ background: {c.relieve}; }}
    #tarjeta {{ background: transparent; border-radius: 5px; }}
    #tarjeta:hover {{ background: {c.relieve}; }}

    QListWidget {{ background: transparent; border: none; outline: none; }}
    QListWidget::item {{ border-radius: 5px; border: 1px solid transparent; }}
    QListWidget::item:selected {{ background: {c.relieve}; }}
    QListWidget::item:hover:!selected {{ background: {c.relieve}; }}

    QMenu {{ background: {c.papel}; border: 1px solid {c.borde}; padding: 6px; }}
    QMenu::item {{ padding: 8px 28px 8px 30px; border-radius: 4px; }}
    QMenu::item:selected {{ background: {c.relieve}; }}
    QMenu::separator {{ height: 1px; background: {c.linea}; margin: 6px 8px; }}

    QScrollArea {{ border: none; background: {c.papel}; }}
    QScrollBar:vertical {{ background: transparent; width: 12px; margin: 2px; }}
    QScrollBar::handle:vertical {{ background: {c.borde}; border-radius: 4px; min-height: 36px; }}
    QScrollBar:horizontal {{ background: transparent; height: 12px; margin: 2px; }}
    QScrollBar::handle:horizontal {{ background: {c.borde}; border-radius: 4px; min-width: 36px; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
    QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
    QToolTip {{ background: {c.papel}; color: {c.tinta}; border: 1px solid {c.borde}; padding: 5px; }}
    """

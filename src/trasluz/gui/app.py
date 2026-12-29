"""Arranque de la ventana."""

from __future__ import annotations

import multiprocessing
import sys
from pathlib import Path

from PySide6.QtCore import QSettings
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from .. import __version__, idioma, preferencias
from . import lengua, movimiento
from .capas import Foco
from .estilo import cargar_fuente, tema
from .ventana import Ventana


def crear(argumentos: list[str], modo: str | None = None) -> tuple[QApplication, Ventana]:
    """Prepara la aplicación. Con ``modo`` no se leen ni guardan preferencias."""
    nueva = QApplication.instance() is None
    app = QApplication.instance() or QApplication(argumentos)
    app.setOrganizationName("Trasluz")
    app.setApplicationName("Trasluz")
    app.setApplicationVersion(__version__)
    app.setDesktopFileName("trasluz")
    app.setStyle("Fusion")
    app.setWindowIcon(QIcon(str(Path(__file__).parent / "icono.png")))
    lengua.aplicar(idioma.actual() if modo else preferencias.leer_idioma())
    app.setFont(cargar_fuente())
    guardado = modo or QSettings().value("tema", "sistema")
    tema.aplicar(guardado if guardado in ("sistema", "claro", "oscuro") else "sistema")
    reducir = None if modo else QSettings().value("reducir", None)
    movimiento.ajustar(None if reducir is None else str(reducir).lower() == "true")
    if nueva:
        app.styleHints().colorSchemeChanged.connect(_seguir_sistema)
        Foco(app)
    return app, Ventana(recordar=modo is None)


def _seguir_sistema(_esquema) -> None:
    if tema.modo == "sistema":
        tema.aplicar()


def main() -> int:
    multiprocessing.freeze_support()
    app, ventana = crear(sys.argv[:1])
    ventana.show()
    # El clic derecho del explorador pasa aquí los archivos elegidos.
    if rutas := [Path(r).absolute() for r in sys.argv[1:] if Path(r).exists()]:
        ventana.anadir(rutas)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())

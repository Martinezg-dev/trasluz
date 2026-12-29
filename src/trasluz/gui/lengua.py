"""Cambia el idioma del programa y el de los cuadros propios de Qt, como el de abrir archivos."""

from __future__ import annotations

from PySide6.QtCore import QLibraryInfo, QLocale, QTranslator
from PySide6.QtWidgets import QApplication

from .. import idioma

_ESTADO: dict[str, QTranslator] = {}


def aplicar(codigo: str) -> None:
    idioma.poner(codigo)
    QLocale.setDefault(QLocale(codigo))
    app = QApplication.instance()
    if anterior := _ESTADO.pop("qt", None):
        app.removeTranslator(anterior)
    traductor = QTranslator(app)
    carpeta = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    if codigo != "en" and traductor.load(QLocale(codigo), "qtbase", "_", carpeta):
        app.installTranslator(traductor)
        _ESTADO["qt"] = traductor

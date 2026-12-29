"""Idioma del programa. Los textos se escriben en español y se traducen con idiomas/*.json.

``tr`` devuelve un texto normal que recuerda de qué frase sale. Por eso se puede enviar de un
proceso a otro, o copiar tras cambiar de idioma, y aparece ya en el idioma del momento.
"""

from __future__ import annotations

import copy
import json
import locale
import os
import sys
from collections.abc import Iterable
from pathlib import Path

IDIOMAS = {"es": "Español", "en": "English"}
# Quien usa el sistema en una de estas lenguas suele preferir el español al inglés.
_CERCANOS = ("es", "ca", "gl", "eu", "ast")
_CARPETA = Path(__file__).parent / "idiomas"
_ESTADO: dict = {"codigo": "es", "textos": {}}


def actual() -> str:
    return _ESTADO["codigo"]


def poner(codigo: str) -> None:
    if codigo not in IDIOMAS:
        raise ValueError(f"Idioma desconocido: {codigo}")
    if codigo == actual():
        return
    textos = {}
    if codigo != "es":
        textos = json.loads((_CARPETA / f"{codigo}.json").read_text(encoding="utf-8"))
    _ESTADO.update(codigo=codigo, textos=textos)


def del_sistema() -> str:
    """Español o inglés, según el idioma del sistema. TRASLUZ_IDIOMA manda sobre él."""
    pedido = os.environ.get("TRASLUZ_IDIOMA", "").lower()
    if pedido in IDIOMAS:
        return pedido
    nombre = ""
    if sys.platform == "win32":
        import ctypes

        numero = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        nombre = locale.windows_locale.get(numero, "")
    else:
        variables = ("LC_ALL", "LC_MESSAGES", "LANG")
        nombre = next((v for k in variables if (v := os.environ.get(k))), "")
    return "es" if nombre.lower().split("_")[0].split(".")[0] in _CERCANOS else "en"


class Mensaje(str):
    """Texto ya traducido, con lo necesario para volver a traducirlo."""

    clave: str
    datos: tuple

    def __new__(cls, clave: str, datos: tuple = ()):
        plantilla = _ESTADO["textos"].get(clave, clave)
        nuevo = super().__new__(cls, plantilla.format(*datos) if datos else plantilla)
        nuevo.clave, nuevo.datos = clave, datos
        return nuevo

    def __reduce__(self):
        return Mensaje, (self.clave, self.datos)


def tr(clave: str, *datos) -> Mensaje:
    """Traduce una frase. Los ``datos`` ocupan {0}, {1}… y nunca se interpretan."""
    return Mensaje(clave, datos)


def pendiente(texto: str) -> str:
    """Señala una frase que se traducirá más tarde con ``tr``."""
    return texto


def enumerar(partes: Iterable[str]) -> Mensaje:
    """Une textos con comas sin perder la traducción de cada uno."""
    partes = tuple(partes)
    return Mensaje(", ".join(f"{{{n}}}" for n in range(len(partes))), partes)


def en_todos(texto: str) -> list[str]:
    """La misma frase en cada idioma."""
    otros = (json.loads(r.read_text(encoding="utf-8")) for r in sorted(_CARPETA.glob("*.json")))
    return [texto, *(textos.get(texto, texto) for textos in otros)]


def retraducir(objeto):
    """Copia un informe o un resultado con sus textos en el idioma de ahora."""
    return copy.deepcopy(objeto)

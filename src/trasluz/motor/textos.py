"""Texto de un documento que recuerda de dónde sale cada trozo."""

from __future__ import annotations

import bisect
import re
import unicodedata
from collections.abc import Iterable

from ..idioma import tr

_CORTE = "\0"  # no es letra ni espacio: ninguna búsqueda salta de un trozo a otro


class Textos:
    def __init__(self, trozos: Iterable[tuple[str, str]] = ()):
        self.trozos = [(lugar, texto.replace(_CORTE, " ")) for lugar, texto in trozos if texto]
        self.principios, total = [], 0
        for _, texto in self.trozos:
            self.principios.append(total)
            total += len(texto) + 1
        self.todo = _CORTE.join(texto for _, texto in self.trozos)

    def sitio(self, posicion: int) -> str:
        """«Página 3», «Ventas, B2» o nada."""
        if not self.trozos:
            return ""
        return self.trozos[bisect.bisect_right(self.principios, posicion) - 1][0]

    def situar(self, posicion: int, detalle: str) -> str:
        """El detalle, precedido del sitio donde está."""
        sitio = self.sitio(posicion)
        return tr("{0}. {1}", sitio, detalle) if sitio else detalle

    def contexto(self, inicio: int, fin: int, margen: int = 32) -> str:
        """Lo encontrado con algo de texto alrededor, sin partir palabras."""
        n = bisect.bisect_right(self.principios, inicio) - 1
        base = self.principios[n]
        texto = self.trozos[n][1]
        a, b = max(0, inicio - base - margen), min(len(texto), fin - base + margen)
        antes, despues = texto[a : inicio - base], texto[fin - base : b]
        # Basta con la misma línea o el mismo párrafo.
        if salto := max(antes.rfind("\n"), antes.rfind("\r")) + 1:
            antes = antes[salto:]
        elif a:
            antes = "…" + re.sub(r"^\S*\s", "", antes, count=1)
        linea = re.split(r"[\r\n]", despues, maxsplit=1)
        if len(linea) > 1:
            despues = linea[0]
        elif b < len(texto):
            despues = re.sub(r"\s\S*$", "", despues, count=1) + "…"
        return f"{antes}{texto[inicio - base : fin - base]}{despues}"


def plano(texto: str) -> str:
    """Sin tildes ni mayúsculas, con el mismo largo para no perder las posiciones."""
    if texto.isascii():
        return texto.lower()
    letras = []
    for letra in texto:
        simple = unicodedata.normalize("NFD", letra)[0].lower()
        letras.append(simple if len(simple) == 1 else letra)
    return "".join(letras)


def patron(frases: Iterable[str]) -> re.Pattern | None:
    """Busca palabras completas; un asterisco al final acepta cualquier terminación."""
    partes = []
    for frase in sorted({" ".join(f.split()) for f in frases}, key=len, reverse=True):
        abierta = frase.endswith("*")
        frase = unicodedata.normalize("NFC", frase.rstrip("*").strip())
        if not frase:
            continue
        cuerpo = r"\s+".join(re.escape(p) for p in plano(frase).split())
        antes = r"(?<!\w)" if frase[0].isalnum() else ""
        despues = r"\w*" if abierta else r"(?!\w)" if frase[-1].isalnum() else ""
        partes.append(f"{antes}{cuerpo}{despues}")
    return re.compile("|".join(partes)) if partes else None


def buscar(frases: Iterable[str], texto: str) -> list[tuple[int, int]]:
    expresion = patron(frases)
    if expresion is None:
        return []
    return [m.span() for m in expresion.finditer(plano(texto)) if m.end() > m.start()]

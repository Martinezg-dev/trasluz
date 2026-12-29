"""Palabras que la persona no quiere que salgan: clientes, proyectos, precios."""

from __future__ import annotations

from collections.abc import Iterable

from ..idioma import tr
from .modelo import Arreglo, Gravedad, Hallazgo
from .textos import Textos, buscar

MAX_PALABRAS = 500
LARGO = (2, 100)


def limpiar_lista(palabras: Iterable[str]) -> list[str]:
    """Quita repetidas, vacías y las demasiado cortas o largas."""
    vistas: dict[str, None] = {}
    for palabra in palabras:
        palabra = " ".join(palabra.split())
        if LARGO[0] <= len(palabra.rstrip("*").strip()) <= LARGO[1]:
            vistas.setdefault(palabra)
    return list(vistas)[:MAX_PALABRAS]


def hallazgos(textos: Textos, palabras: Iterable[str]) -> list[Hallazgo]:
    encontradas = [
        textos.situar(a, textos.contexto(a, b)) for a, b in buscar(palabras, textos.todo)
    ]
    if not encontradas:
        return []
    return [
        Hallazgo.crear(
            "texto.privadas",
            tr("Palabras de tu lista privada"),
            tr(
                "Están escritas en el archivo o en su nombre. En un PDF o una foto puedes "
                "tacharlas aquí; en los demás, cámbialas en el original."
            ),
            Gravedad.ALTA,
            Arreglo.AVISO,
            encontradas,
        )
    ]

"""Lista de palabras privadas. Se guarda solo en la cuenta de la persona."""

from __future__ import annotations

import os
import sys
from collections.abc import Iterable
from pathlib import Path

from . import idioma
from .motor.privadas import limpiar_lista


def carpeta() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "trasluz"


def _archivo() -> Path:
    return carpeta() / "palabras.txt"


def leer_idioma() -> str:
    """El elegido en el programa o, si no hay ninguno, el del sistema."""
    try:
        elegido = (carpeta() / "idioma.txt").read_text(encoding="utf-8").strip()
    except (OSError, UnicodeError):
        elegido = ""
    return elegido if elegido in idioma.IDIOMAS else idioma.del_sistema()


def guardar_idioma(codigo: str) -> None:
    carpeta().mkdir(parents=True, exist_ok=True)
    (carpeta() / "idioma.txt").write_text(codigo, encoding="utf-8")


def leer_palabras(archivo: Path | None = None) -> list[str]:
    """Lee la lista, una por línea. Si no existe la propia, no hay ninguna."""
    try:
        texto = (archivo or _archivo()).read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        if archivo:
            raise
        return []
    return limpiar_lista(texto.splitlines())


def guardar_palabras(palabras: Iterable[str]) -> list[str]:
    limpias = limpiar_lista(palabras)
    destino = _archivo()
    destino.parent.mkdir(parents=True, exist_ok=True)
    # Se crea ya con permisos solo para su dueño: la lista también es información privada.
    temporal = destino.with_suffix(".nuevo")
    temporal.unlink(missing_ok=True)
    descriptor = os.open(temporal, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as archivo:
        archivo.write("".join(f"{p}\n" for p in limpias))
    os.replace(temporal, destino)
    return limpias

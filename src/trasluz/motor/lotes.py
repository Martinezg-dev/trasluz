"""Busca en carpetas los archivos que el programa sabe revisar."""

from __future__ import annotations

import os
import re
from collections.abc import Iterable
from pathlib import Path

from .nucleo import TODAS

MAX_VISITAS = 50_000
# En cualquier idioma: la copia pudo crearse antes de cambiarlo.
_COPIA = re.compile(r"_(?:limpio|clean)(?:_\d+)?$")


def buscar(rutas: Iterable[Path], maximo: int = 300) -> tuple[list[Path], bool]:
    """Devuelve los archivos y si se ha dejado alguno por llegar al máximo.

    Los archivos indicados uno a uno se incluyen siempre. Dentro de las carpetas se saltan los
    ocultos, los enlaces, los formatos que no se revisan y las copias que ya creó el programa.
    """
    encontrados: dict[Path, None] = {}
    visitas = 0
    for ruta in rutas:
        if not ruta.is_dir():
            if len(encontrados) >= maximo:
                return list(encontrados), True
            encontrados[ruta] = None
            continue
        for carpeta, subcarpetas, nombres in os.walk(ruta):
            subcarpetas[:] = sorted(n for n in subcarpetas if not n.startswith("."))
            for nombre in sorted(nombres):
                visitas += 1
                archivo = Path(carpeta, nombre)
                if (
                    nombre.startswith((".", "~$"))
                    or archivo.suffix.lower() not in TODAS
                    or _COPIA.search(archivo.stem)
                    or archivo.is_symlink()
                ):
                    continue
                if len(encontrados) >= maximo:
                    return list(encontrados), True
                encontrados[archivo] = None
            if visitas > MAX_VISITAS:
                return list(encontrados), True
    return list(encontrados), False

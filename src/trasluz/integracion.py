"""Añade «Revisar antes de enviar» al clic derecho. Solo cambia la cuenta del usuario."""

from __future__ import annotations

import os
import shlex
import shutil
import sys
from pathlib import Path

from .idioma import en_todos, pendiente, tr
from .motor.nucleo import TODAS

TITULO = pendiente("Revisar antes de enviar")
_ICONO = Path(__file__).parent / "gui" / "icono.png"
_MIME = (
    "image/jpeg;image/png;image/webp;image/heic;image/heif;application/pdf;"
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document;"
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet;"
    "application/vnd.openxmlformats-officedocument.presentationml.presentation;"
)
_CLASES = r"Software\Classes"
_NOMBRE = "Trasluz"


def _orden() -> list[str]:
    if getattr(sys, "frozen", False):
        # El programa de terminal vive junto al de ventana.
        final = ".exe" if sys.platform == "win32" else ""
        return [str(Path(sys.executable).with_name(f"Trasluz{final}"))]
    python = Path(sys.executable)
    if sys.platform == "win32" and python.with_name("pythonw.exe").exists():
        python = python.with_name("pythonw.exe")  # sin ventana negra
    return [str(python), "-m", "trasluz.gui.app"]


# ---------------------------------------------------------------- Linux


def _datos() -> Path:
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")


def _exec(orden: list[str]) -> str:
    """Orden con las comillas que pide la norma de los archivos .desktop."""
    partes = []
    for parte in orden:
        for signo in ("\\", '"', "`", "$"):
            parte = parte.replace(signo, "\\" + signo)
        partes.append('"' + parte.replace("\\", "\\\\").replace("%", "%%") + '"')
    return " ".join(partes) + " %F"


def _archivos_linux() -> dict[Path, tuple[str, int]]:
    datos, orden, titulo = _datos(), _orden(), tr(TITULO)
    aplicacion = (
        "[Desktop Entry]\nType=Application\nName=Trasluz\n"
        f"Comment={tr('Mira qué datos ocultos lleva un archivo')}\n"
        f"Exec={_exec(orden)}\nIcon=trasluz\nTerminal=false\n"
        f"Categories=Utility;Security;\nMimeType={_MIME}inode/directory;\n"
    )
    dolphin = (
        "[Desktop Entry]\nType=Service\nX-KDE-ServiceTypes=KonqPopupMenu/Plugin\n"
        f"MimeType={_MIME}inode/directory;\nActions=revisar\n\n"
        f"[Desktop Action revisar]\nName={titulo}\nIcon=trasluz\nExec={_exec(orden)}\n"
    )
    nemo = (
        f"[Nemo Action]\nName={titulo}\nExec={_exec(orden)}\nIcon-Name=trasluz\n"
        "Selection=notnone\nExtensions=dir;" + "".join(f"{e[1:]};" for e in TODAS) + "\n"
    )
    guion = f'#!/bin/sh\nexec {shlex.join(orden)} "$@"\n'
    return {
        datos / "applications/trasluz.desktop": (aplicacion, 0o644),
        datos / "kio/servicemenus/trasluz.desktop": (dolphin, 0o755),
        datos / "nemo/actions/trasluz.nemo_action": (nemo, 0o644),
        datos / f"nautilus/scripts/{titulo}": (guion, 0o755),
    }


def _icono_linux() -> Path:
    return _datos() / "icons/hicolor/256x256/apps/trasluz.png"


# ---------------------------------------------------------------- Windows


def _claves_windows() -> list[str]:
    por_tipo = [rf"{_CLASES}\SystemFileAssociations\{e}\shell\{_NOMBRE}" for e in TODAS]
    return [*por_tipo, rf"{_CLASES}\Directory\shell\{_NOMBRE}"]


def _instalar_windows() -> None:
    import winreg

    orden = " ".join(f'"{parte}"' if not parte.startswith("-") else parte for parte in _orden())
    icono = _orden()[0]
    for clave in _claves_windows():
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, clave) as nodo:
            winreg.SetValueEx(nodo, "", 0, winreg.REG_SZ, tr(TITULO))
            winreg.SetValueEx(nodo, "Icon", 0, winreg.REG_SZ, icono)
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"{clave}\command") as nodo:
            winreg.SetValueEx(nodo, "", 0, winreg.REG_SZ, f'{orden} "%1"')


def _quitar_windows() -> None:
    import winreg

    for clave in _claves_windows():
        for ruta in (rf"{clave}\command", clave):
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, ruta)
            except FileNotFoundError:
                continue


def _instalada_windows() -> bool:
    import winreg

    try:
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CURRENT_USER, _claves_windows()[0]))
        return True
    except FileNotFoundError:
        return False


# ---------------------------------------------------------------- uso


def disponible() -> bool:
    return sys.platform == "win32" or sys.platform.startswith("linux")


def instalada() -> bool:
    if sys.platform == "win32":
        return _instalada_windows()
    return (_datos() / "applications/trasluz.desktop").exists()


def instalar() -> None:
    if sys.platform == "win32":
        _instalar_windows()
        return
    quitar()  # el nombre puede estar en otro idioma
    for ruta, (texto, permisos) in _archivos_linux().items():
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(texto, encoding="utf-8")
        ruta.chmod(permisos)
    _icono_linux().parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(_ICONO, _icono_linux())


def quitar() -> None:
    if sys.platform == "win32":
        _quitar_windows()
        return
    guiones = [_datos() / "nautilus/scripts" / t for t in en_todos(TITULO)]
    for ruta in (*_archivos_linux(), *guiones, _icono_linux()):
        ruta.unlink(missing_ok=True)

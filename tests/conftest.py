import os
import sys
from pathlib import Path

import pytest

from trasluz import idioma

sys.path.insert(0, str(Path(__file__).parent))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")  # sin pantalla


@pytest.fixture
def guardar(tmp_path):
    def _guardar(nombre: str, datos: bytes) -> Path:
        ruta = tmp_path / nombre
        ruta.write_bytes(datos)
        return ruta

    return _guardar


@pytest.fixture(autouse=True)
def sin_red(monkeypatch):
    """Ninguna prueba puede abrir una conexión: si el motor lo intentara, fallaría."""
    import socket

    def prohibido(*_, **__):
        raise AssertionError("El programa ha intentado usar la red")

    monkeypatch.setattr(socket.socket, "connect", prohibido)
    monkeypatch.setattr(socket, "getaddrinfo", prohibido)


@pytest.fixture(autouse=True)
def preferencias_aparte(monkeypatch, tmp_path_factory):
    """Las pruebas no leen ni cambian la lista de palabras de quien las ejecuta."""
    carpeta = tmp_path_factory.mktemp("config")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(carpeta))
    monkeypatch.setenv("APPDATA", str(carpeta))
    monkeypatch.setenv("TRASLUZ_IDIOMA", "es")
    idioma.poner("es")
    yield
    idioma.poner("es")

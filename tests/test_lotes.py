import sys
import types
from pathlib import Path

import crear
import pytest

from trasluz import constancia, integracion
from trasluz.motor import aislado, analizar, limpiar
from trasluz.motor.lotes import buscar
from trasluz.terminal import main


@pytest.fixture
def carpeta(tmp_path):
    base = tmp_path / "trabajo"
    (base / "sub").mkdir(parents=True)
    (base / ".oculta").mkdir()
    (base / "a.jpg").write_bytes(crear.jpeg())
    (base / "sub" / "b.PDF").write_bytes(crear.pdf_simple())
    for nombre in ("notas.txt", "a_limpio.jpg", "a_limpio_2.jpg", "~$c.docx", ".oculta/d.jpg"):
        (base / nombre).write_bytes(b"x")
    return base


def test_buscar(carpeta):
    encontrados, cortado = buscar([carpeta, carpeta / "notas.txt"])
    assert [r.name for r in encontrados] == ["a.jpg", "b.PDF", "notas.txt"] and not cortado
    assert buscar([carpeta], maximo=1) == ([carpeta / "a.jpg"], True)


def test_terminal_con_carpetas_e_informe(carpeta, tmp_path, capsys):
    destino = tmp_path / "informe.html"
    assert main(["revisar", "--informe", str(destino), str(carpeta)]) == 1
    texto = destino.read_text(encoding="utf-8")
    assert "a.jpg" in texto and "b.PDF" in texto and "Coordenadas" in texto
    assert main(["limpiar", str(carpeta)]) in (0, 1)
    assert (carpeta / "sub" / "b_limpio.PDF").exists()
    capsys.readouterr()


def test_informe_no_ejecuta_nada(guardar):
    from docx import Document

    ruta = guardar("a.docx", b"")
    documento = Document()
    documento.core_properties.author = "<script>alert(1)</script>"
    documento.save(str(ruta))
    resultado = limpiar(ruta)
    malo = Path("<img src=x onerror=alert(1)>.pdf")
    texto = constancia.crear(
        [
            constancia.Revisado(ruta, analizar(ruta), resultado),
            constancia.Revisado(malo, error="<b>"),
        ]
    )
    assert "<script>" not in texto and "<img" not in texto and "<b>" not in texto
    assert "&lt;script&gt;" in texto and resultado.informe.huella in texto


def test_procesos_reutilizados(guardar):
    aislado.cerrar()
    ruta = guardar("a.jpg", crear.jpeg())
    aislado.ejecutar("analizar", ruta)
    primero = aislado._libres[-1].proceso.pid
    aislado.ejecutar("analizar", ruta)
    assert aislado._libres[-1].proceso.pid == primero
    aislado._libres[-1].proceso.kill()
    aislado._libres[-1].proceso.join()
    assert aislado.ejecutar("analizar", ruta).hallazgos  # se recupera solo
    aislado._libres[-1].usos = aislado.USOS - 1
    aislado.ejecutar("analizar", ruta)
    assert not aislado._libres


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="menús de Linux")
def test_integrar_en_linux(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "datos"))
    monkeypatch.setattr(integracion, "_orden", lambda: ["/opt/mi $app/100%/x"])
    assert not integracion.instalada()
    assert main(["integrar"]) == 0 and integracion.instalada()
    escritorio = (tmp_path / "datos/applications/trasluz.desktop").read_text()
    assert r'Exec="/opt/mi \\$app/100%%/x" %F' in escritorio
    guion = tmp_path / "datos/nautilus/scripts" / integracion.TITULO
    assert guion.stat().st_mode & 0o100 and "'/opt/mi $app/100%/x' \"$@\"" in guion.read_text()
    assert main(["integrar", "--quitar"]) == 0 and not integracion.instalada()
    assert not [p for p in (tmp_path / "datos").rglob("*") if p.is_file()]
    capsys.readouterr()


def test_integrar_en_windows(monkeypatch):
    """Comprueba las claves con un registro de mentira; en Windows no toca el de verdad."""
    registro: dict[str, dict] = {}

    class Clave:
        def __init__(self, ruta):
            self.ruta = ruta

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return None

    def crear_clave(_raiz, ruta):
        registro.setdefault(ruta, {})
        return Clave(ruta)

    def abrir(_raiz, ruta):
        if ruta not in registro:
            raise FileNotFoundError
        return Clave(ruta)

    falso = types.SimpleNamespace(
        HKEY_CURRENT_USER=1,
        REG_SZ=1,
        CreateKey=crear_clave,
        OpenKey=abrir,
        CloseKey=lambda _c: None,
        SetValueEx=lambda c, nombre, _r, _t, valor: registro[c.ruta].__setitem__(nombre, valor),
        DeleteKey=lambda _r, ruta: registro.pop(ruta) if ruta in registro else abrir(1, ruta),
    )
    monkeypatch.setitem(sys.modules, "winreg", falso)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(integracion, "_orden", lambda: [r"C:\Mis programas\Trasluz.exe"])
    integracion.instalar()
    assert integracion.instalada()
    clave = r"Software\Classes\SystemFileAssociations\.docx\shell\Trasluz\command"
    assert registro[clave][""] == r'"C:\Mis programas\Trasluz.exe" "%1"'
    integracion.quitar()
    assert registro == {} and not integracion.instalada()

"""El programa en inglés: catálogo completo, informes que cambian y ningún resto en español."""

import ast
import html
import json
import pickle
import re
import string
import subprocess
import sys
import time
from pathlib import Path

import crear
import pytest
from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QAbstractButton, QLabel

from trasluz import constancia, idioma, preferencias
from trasluz.gui import app as arranque
from trasluz.idioma import Mensaje, enumerar, tr
from trasluz.motor import analizar, limpiar
from trasluz.motor.aislado import ejecutar
from trasluz.motor.lotes import buscar
from trasluz.motor.sensibles import buscar as sensibles
from trasluz.terminal import main

RAIZ = Path(idioma.__file__).parent
CATALOGOS = sorted((RAIZ / "idiomas").glob("*.json"))
EJEMPLOS = RAIZ / "gui" / "ejemplos"


def frases_del_codigo() -> set[str]:
    frases = set()
    for ruta in RAIZ.rglob("*.py"):
        for nodo in ast.walk(ast.parse(ruta.read_text(encoding="utf-8"))):
            if (
                isinstance(nodo, ast.Call)
                and isinstance(nodo.func, ast.Name)
                and nodo.func.id in ("tr", "pendiente")
            ):
                # Con «a if x else b» cuentan las dos frases, pero no la condición.
                ramas = [nodo.args[0]]
                while ramas:
                    rama = ramas.pop()
                    if isinstance(rama, ast.IfExp):
                        ramas += [rama.body, rama.orelse]
                    elif isinstance(rama, ast.Constant):
                        frases.add(rama.value)
    return frases


def huecos(texto: str) -> set[str]:
    return {f"{n}:{f}" for _, n, f, _ in string.Formatter().parse(texto) if n is not None}


@pytest.mark.parametrize("ruta", CATALOGOS, ids=lambda r: r.stem)
def test_catalogo_completo(ruta):
    textos = json.loads(ruta.read_text(encoding="utf-8"))
    usadas = {
        f
        for f in frases_del_codigo()
        if re.search(r"[^\W\d_]", re.sub(r"\{[^}]*\}", "", f)) or f.startswith("{0}/")
    }
    assert usadas - textos.keys() == set()
    assert textos.keys() - usadas == set()
    for origen, destino in textos.items():
        assert destino.strip() and huecos(origen) == huecos(destino), origen


def test_mensaje_cambia_al_viajar():
    aviso = tr("Página {0}: {1}", 3, enumerar([tr("Hojas ocultas"), "{0} <b>"]))
    guardado = pickle.dumps(aviso)
    assert aviso == "Página 3: Hojas ocultas, {0} <b>"
    idioma.poner("en")
    assert pickle.loads(guardado) == "Page 3: Hidden sheets, {0} <b>"  # noqa: S301
    assert isinstance(idioma.retraducir(aviso), Mensaje)
    with pytest.raises(ValueError):
        idioma.poner("xx")


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [("es_ES.UTF-8", "es"), ("ca_ES", "es"), ("de_DE.UTF-8", "en"), ("C", "en"), ("", "en")],
)
@pytest.mark.skipif(sys.platform == "win32", reason="Windows no usa estas variables")
def test_idioma_del_sistema(monkeypatch, valor, esperado):
    monkeypatch.delenv("TRASLUZ_IDIOMA")
    for nombre in ("LC_ALL", "LC_MESSAGES"):
        monkeypatch.delenv(nombre, raising=False)
    monkeypatch.setenv("LANG", valor)
    assert preferencias.leer_idioma() == esperado
    preferencias.guardar_idioma("es")
    assert preferencias.leer_idioma() == "es"


def espanol(texto: str) -> str | None:
    """Una frase del catálogo español que haya quedado sin traducir dentro del texto."""
    catalogo = json.loads(CATALOGOS[0].read_text(encoding="utf-8"))
    for origen, destino in catalogo.items():
        if origen != destino and re.search(r"\w{4}", re.sub(r"\{[^}]*\}", " ", origen)):
            partes = [re.escape(p) for p in re.split(r"\{[^}]*\}", origen)]
            if re.search(rf"(?<!\w){'.+?'.join(partes)}(?!\w)", texto):
                return origen
    return re.search(r"[áéíóúñ¿¡«»]", texto) and texto


def test_informes_en_ingles(tmp_path):
    originales = [ejecutar("analizar", r) for r in sorted((EJEMPLOS / "en").iterdir())]
    idioma.poner("en")
    for antes in originales:
        informe = idioma.retraducir(antes)
        assert informe == ejecutar("analizar", antes.ruta) == analizar(antes.ruta)
        elegidos = {h.clave for h in informe.hallazgos if h.accion}
        resultado = limpiar(informe.ruta, elegidos, tmp_path)
        pagina = constancia.crear([constancia.Revisado(informe.ruta, informe, resultado)])
        textos = [*re.findall(r">([^<]+)<", html.unescape(pagina.split("</style>")[1]))]
        for h in informe.hallazgos:
            textos += [h.titulo, h.explicacion, h.accion, *h.pruebas]
        for texto in textos:
            assert not espanol(texto), texto


def test_decimales(guardar):
    ruta = next((EJEMPLOS / "en").glob("*.xlsx"))
    celdas = lambda: [t for fila in ejecutar("ver", ruta).tabla for t, _ in fila]  # noqa: E731
    assert "39,6" in celdas()
    idioma.poner("en")
    assert "39.6" in celdas()


def test_copias_en_ingles(guardar):
    idioma.poner("en")
    ruta = guardar("a.docx", crear.docx())
    resultado = ejecutar("limpiar", ruta, set())
    assert resultado.copia.name == "a_clean.docx"
    idioma.poner("es")
    assert limpiar(ruta).copia.name == "a_limpio.docx"
    assert buscar([ruta.parent])[0] == [ruta]


def test_terminal_en_ingles(guardar, tmp_path, capsys):
    ruta = guardar("a.docx", crear.docx())
    assert main(["--lang", "en", "check", str(ruta)]) == 1
    salida = capsys.readouterr().out
    assert "Don't send it like this" in salida and "You decide" in salida
    assert main(["--lang", "en", "clean", "--remove-all", str(ruta)]) in (0, 1)
    assert (tmp_path / "a_clean.docx").exists()
    # Las órdenes en español siguen valiendo en inglés, y al revés.
    assert main(["--idioma", "en", "revisar", str(ruta)]) == 1
    assert main(["check", "--report", str(tmp_path / "r.html"), str(ruta)]) == 1
    capsys.readouterr()
    with pytest.raises(SystemExit):
        main(["--lang", "en", "clean", "--help"])
    ayuda = capsys.readouterr().out
    assert "--remove" in ayuda and not espanol(ayuda.replace("«", ""))


def test_programa_reconoce_ordenes(tmp_path):
    foto = tmp_path / "f.jpg"
    foto.write_bytes(crear.jpeg())
    orden = [sys.executable, "-m", "trasluz", "check", str(foto)]
    hecho = subprocess.run(orden, capture_output=True, text=True, encoding="utf-8", timeout=60)  # noqa: S603
    assert hecho.returncode == 1 and "Ubicación exacta" in hecho.stdout


def visibles(ventana) -> list[str]:
    textos = [e.text() for e in ventana.findChildren(QLabel)]
    for boton in ventana.findChildren(QAbstractButton):
        textos += [boton.text(), boton.toolTip(), boton.accessibleName()]
        if hasattr(boton, "menu") and boton.menu():
            textos += [a.text() for a in boton.menu().actions()]
    # Los nombres de los idiomas se escriben siempre en el suyo.
    return [t for t in textos if t and t not in idioma.IDIOMAS.values()]


def esperar(app, condicion, segundos=60):
    limite = time.monotonic() + segundos
    while not condicion():
        assert time.monotonic() < limite, "la ventana no terminó"
        app.processEvents()
        time.sleep(0.01)
    app.processEvents()


def test_ventana_cambia_de_idioma():
    app, ventana = arranque.crear(["prueba"], "claro")
    ventana.show()
    listo = lambda: not ventana.tareas  # noqa: E731
    assert "Ajustes" in visibles(ventana)
    ventana.otro_idioma.click()
    esperar(app, lambda: idioma.actual() == "en")

    def todo_en_ingles():
        app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        for texto in visibles(ventana):
            assert not espanol(texto), texto

    todo_en_ingles()
    ventana.abrir_ejemplos()
    esperar(app, listo)
    ventana._repintar_resumen()
    todo_en_ingles()
    # Informes hechos en un idioma pasan al otro, con lo que ya se había elegido.
    ventana._ir_a_archivo(0)
    ventana.filas[0].interruptor.setChecked(True)
    elegidos = set(ventana.documentos[0].elegidos)
    ventana.cambiar_idioma("es")
    assert ventana.documentos[0].elegidos == elegidos and ventana.filas[0].interruptor.isChecked()
    assert ventana.filas[0].hallazgo.titulo == "Un comentario interno"
    ventana.cambiar_idioma("en")
    for fila in range(5):
        ventana._ir_a_archivo(fila)
        esperar(app, listo)
        todo_en_ingles()
    ventana.ir_a_resumen()
    ventana.limpiar_todos()
    esperar(app, listo)
    ventana._repintar_resumen()
    todo_en_ingles()
    ventana.close()


@pytest.mark.parametrize(
    ("texto", "clave"),
    [
        ("SSN 219-09-9998", "texto.identidad"),
        ("Call +44 20 7946 0958 today", "texto.contacto"),
        ("+1 (415) 555-0132", "texto.contacto"),
        ("+49 1512 3456789", "texto.contacto"),
        ("API key: abcd1234efgh", "texto.secretos"),
    ],
)
def test_datos_de_otros_paises(texto, clave):
    assert [h.clave for h in sensibles(texto)] == [clave]


@pytest.mark.parametrize(
    "texto",
    ["000-12-3456", "219-00-9999", "1219-09-99991", "A1+2500+3400",
     "+3,5 % sobre 2025", "ISBN 978-84-376-0494-7", "+1 +2 +3", "2024-05-1234"],
)  # fmt: skip
def test_cifras_que_no_son_datos(texto):
    assert sensibles(texto) == []

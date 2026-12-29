import os
import sys

import crear
import pytest

from trasluz.motor import NoSePuedeRevisar, Veredicto, aislado, analizar, limpiar, sensibles
from trasluz.motor.modelo import texto_seguro


def test_no_pisa_archivos(guardar):
    ruta = guardar("foto.jpg", crear.jpeg())
    previo = guardar("foto_limpio.jpg", b"no me toques")
    assert limpiar(ruta).copia.name == "foto_limpio_2.jpg"
    assert previo.read_bytes() == b"no me toques"


@pytest.mark.skipif(sys.platform == "win32", reason="permisos de Unix")
def test_conserva_permisos_privados(guardar):
    ruta = guardar("foto.jpg", crear.jpeg())
    ruta.chmod(0o600)
    assert limpiar(ruta).copia.stat().st_mode & 0o777 == 0o600


def test_si_cambia_no_se_limpia(guardar):
    ruta = guardar("foto.jpg", crear.jpeg())
    huella = analizar(ruta).huella
    ruta.write_bytes(crear.jpeg(gps=False))
    with pytest.raises(NoSePuedeRevisar, match="ha cambiado"):
        limpiar(ruta, huella=huella)


def test_no_guarda_si_queda_algo(guardar, monkeypatch, tmp_path):
    ruta = guardar("foto.jpg", crear.jpeg())
    monkeypatch.setattr("trasluz.motor.imagenes.limpiar_bytes", lambda datos: datos)
    with pytest.raises(NoSePuedeRevisar, match="quitar del todo"):
        limpiar(ruta)
    assert [p.name for p in tmp_path.iterdir()] == ["foto.jpg"]


def test_rechazos(guardar, tmp_path):
    casos = {
        "vacío": b"",
        "todavía no": b"hola",
        "comprimido": crear.cambiar_zip(crear.docx_limpio(), {"[Content_Types].xml": None}),
    }
    for mensaje, datos in casos.items():
        with pytest.raises(NoSePuedeRevisar, match=mensaje):
            analizar(guardar("x.docx", datos))
    with pytest.raises(NoSePuedeRevisar, match="carpeta"):
        analizar(tmp_path)
    with pytest.raises(NoSePuedeRevisar, match="ya no está"):
        analizar(tmp_path / "nada.pdf")
    if hasattr(os, "mkfifo"):
        os.mkfifo(tmp_path / "tubo.pdf")
        with pytest.raises(NoSePuedeRevisar, match="normal"):
            analizar(tmp_path / "tubo.pdf")


def test_extension_falsa(guardar):
    informe = analizar(guardar("foto.pdf", crear.jpeg()))
    assert informe.tipo == "Foto JPEG" and "por dentro" in informe.advertencias[0]


def test_nada_que_quitar(guardar):
    ruta = limpiar(guardar("a.png", crear.png())).copia
    assert analizar(ruta).veredicto is Veredicto.NADA
    with pytest.raises(NoSePuedeRevisar, match="No hay nada"):
        limpiar(ruta)


def test_proceso_aislado(guardar):
    ruta = guardar("foto.jpg", crear.jpeg())
    assert aislado.ejecutar("analizar", ruta).veredicto is Veredicto.PARAR
    with pytest.raises(NoSePuedeRevisar, match="ya no está"):
        aislado.ejecutar("analizar", ruta.with_name("otro.jpg"))
    aislado.cerrar()  # un proceso nuevo tarda más de una centésima en arrancar
    with pytest.raises(NoSePuedeRevisar, match="tarda demasiado"):
        aislado.ejecutar("analizar", ruta, espera=0.01)


@pytest.mark.parametrize(
    "texto,clave",
    [
        ("DNI 12345678Z", "texto.identidad"),
        ("NIE X1234567L", "texto.identidad"),
        ("ES9121000418450200051332", "texto.identidad"),
        ("4111 1111 1111 1111", "texto.identidad"),
        ("+34 612 345 678", "texto.contacto"),
        ("612 34 56 78", "texto.contacto"),
        ("ana@example.com", "texto.contacto"),
        ("password: hunter2024", "texto.secretos"),
        ("AKIAIOSFODNN7EXAMPLE", "texto.secretos"),
        ("ghp_" + "a1B2" * 9, "texto.secretos"),
    ],
)
def test_sensibles(texto, clave):
    encontrados = sensibles.buscar(f"Antes {texto} después")
    assert [h.clave for h in encontrados] == [clave]
    assert texto not in " ".join(encontrados[0].pruebas)


@pytest.mark.parametrize(
    "texto",
    [
        "12345678A",
        "ES9121000418450200051333",
        "4111 1111 1111 1112",
        "pedido 100200300",
        "1.234.567,89",
        "v612.345.678",
        "0000 0000 0000 0000",
        "ISBN 978-84-376-0494-7",
    ],
)
def test_sin_falsas_alarmas(texto):
    assert sensibles.buscar(f"Antes {texto} después") == []


def test_texto_seguro():
    assert texto_seguro("a\x1b[31mb\u202ec\nd") == "a [31mb c d"
    assert len(texto_seguro("x" * 999)) == 160

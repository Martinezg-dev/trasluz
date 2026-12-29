import io

import crear
import pytest
from PIL import Image

from trasluz.motor import NoSePuedeRevisar, analizar, limpiar
from trasluz.motor.nucleo import ver


@pytest.mark.parametrize("giro", [0, 90, 180, 270])
def test_pdf_senala_el_tachon(guardar, giro):
    ruta = guardar("a.pdf", crear.pdf_tachado(giro, recorte=True))
    assert analizar(ruta).paginas == [0]
    vista = ver(ruta, 0)
    assert vista.total == 2
    imagen = Image.open(io.BytesIO(vista.imagen))
    assert {m.clase for m in vista.marcas} == {"tapado", "invisible"}
    for marca in vista.marcas:
        punto = (
            int((marca.x + marca.ancho / 2) * imagen.width),
            int((marca.y + marca.alto / 2) * imagen.height),
        )
        claro = imagen.convert("L").getpixel(punto) > 128
        assert claro == (marca.clase == "invisible")  # el centro cae sobre el tachón
    assert ver(ruta, 99).pagina == 1
    assert ver(limpiar(ruta, {"pdf.tachado"}).copia).marcas == []


def test_pdf_senala_notas(guardar):
    ruta = guardar("a.pdf", crear.pdf_cargado())
    assert analizar(ruta).paginas == [0]
    assert [m.clase for m in ver(ruta).marcas] == ["nota"]


def test_word_en_contexto(guardar):
    ruta = guardar("a.docx", crear.docx())
    vista = ver(ruta)
    clases = {clase: texto for _, partes in vista.parrafos for texto, clase in partes}
    assert clases["borrado"] == "dos semanas"
    assert clases["anadido"] == "un mes"
    assert clases["oculto"] == "margen real del 60 %"
    assert clases["comentado"] == "El precio es de 900 euros."
    assert vista.parrafos[0] == (True, [("Propuesta", "")])
    copia = ver(limpiar(ruta, {"word.comentarios", "word.cambios", "word.oculto"}).copia)
    assert {c for _, partes in copia.parrafos for _, c in partes} == {"", "imagen"}


@pytest.mark.parametrize("giro", range(1, 9))
def test_foto_girada(guardar, giro):
    from PIL import ImageOps

    datos = crear.jpeg(orientacion=giro)
    vista = Image.open(io.BytesIO(ver(guardar("a.jpg", datos)).imagen))
    bien = ImageOps.exif_transpose(Image.open(io.BytesIO(datos)))
    assert vista.width / vista.height == pytest.approx(bien.width / bien.height)
    uno, dos = vista.resize((8, 8)).convert("L"), bien.resize((8, 8)).convert("L")
    assert max(abs(a - b) for a, b in zip(uno.tobytes(), dos.tobytes(), strict=True)) < 30
    assert not Image.open(io.BytesIO(ver(guardar("a.jpg", datos)).imagen)).getexif()


def test_danados(guardar):
    for nombre, datos in (("a.jpg", crear.jpeg()[:900]), ("a.pdf", crear.pdf_cargado()[:900])):
        with pytest.raises(NoSePuedeRevisar):
            ver(guardar(nombre, datos))

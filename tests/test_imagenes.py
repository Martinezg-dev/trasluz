import io

import crear
import pytest
from PIL import Image

from trasluz.motor import NoSePuedeRevisar, Veredicto, analizar, limpiar


def claves(informe):
    return {h.clave for h in informe.hallazgos}


@pytest.mark.parametrize(
    "nombre,datos", [("a.jpg", crear.jpeg()), ("a.png", crear.png()), ("a.webp", crear.webp())]
)
def test_detecta_y_quita_todo(guardar, nombre, datos):
    ruta = guardar(nombre, datos)
    informe = analizar(ruta)
    assert informe.veredicto is Veredicto.PARAR
    assert {"imagen.gps", "imagen.autor", "imagen.equipo"} <= claves(informe)
    assert any("40.41670, -3.70378" in p for h in informe.hallazgos for p in h.pruebas)

    resultado = limpiar(ruta)
    copia = resultado.copia.read_bytes()
    assert resultado.informe.veredicto is Veredicto.NADA
    for rastro in (b"Luc", b"Acme", b"SERIE", b"gato", b"GPS"):
        assert rastro not in copia
    assert ruta.read_bytes() == datos
    antes, despues = Image.open(ruta), Image.open(resultado.copia)
    assert antes.mode == despues.mode and antes.tobytes() == despues.tobytes()


@pytest.mark.parametrize("giro", range(2, 9))
def test_la_foto_no_se_gira(guardar, giro):
    copia = limpiar(guardar("a.jpg", crear.jpeg(orientacion=giro))).copia
    assert Image.open(copia).getexif()[0x0112] == giro
    assert not analizar(copia).hallazgos


def test_progresiva_con_perfil_y_miniatura(guardar):
    from PIL import ImageCms

    perfil = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    copia = limpiar(guardar("a.jpg", crear.jpeg(progressive=True, icc_profile=perfil))).copia
    assert Image.open(copia).info["icc_profile"] == perfil


def test_datos_detras_de_la_foto(guardar):
    ruta = guardar("a.jpg", crear.jpeg() + b"....ftypmp42 video secreto")
    assert "imagen.cola" in claves(analizar(ruta))
    assert b"secreto" not in limpiar(ruta).copia.read_bytes()


def test_animaciones(guardar):
    cuadros = [crear.dibujo().rotate(g) for g in (0, 40, 80)]
    for formato in ("PNG", "WEBP"):
        salida = io.BytesIO()
        cuadros[0].save(
            salida,
            formato,
            save_all=True,
            append_images=cuadros[1:],
            exif=crear.exif(),
            lossless=True,
        ) if formato == "WEBP" else cuadros[0].save(
            salida, formato, save_all=True, append_images=cuadros[1:], exif=crear.exif()
        )
        copia = limpiar(guardar(f"a.{formato.lower()}", salida.getvalue())).copia
        assert Image.open(copia).n_frames == 3


@pytest.mark.parametrize("datos", [crear.jpeg(), crear.png(), crear.webp()])
def test_truncadas_no_revientan(guardar, datos):
    for corte in range(3, len(datos) - 13, 37):
        ruta = guardar("a.bin", datos[:corte])
        try:
            informe = analizar(ruta)
            assert informe.hallazgos or informe.veredicto
        except NoSePuedeRevisar:
            pass


def test_imagen_gigante(guardar, monkeypatch):
    monkeypatch.setattr("trasluz.motor.imagenes.MAX_PIXELES", 100)
    with pytest.raises(NoSePuedeRevisar, match="demasiado grande"):
        analizar(guardar("a.png", crear.png()))


def test_ubicacion_en_xmp_y_nombre_en_utf8(guardar):
    xmp = b'<x:xmpmeta exif:GPSLatitude="40,25N" exif:GPSLongitude="3,42W"/>'
    datos = crear.exif(gps=False).tobytes().replace(b"Luc?a", "Lucía".encode()[:3] + b"\xc3\xad")
    salida = io.BytesIO()
    crear.dibujo().save(salida, "JPEG", exif=datos, xmp=xmp)
    informe = analizar(guardar("a.jpg", salida.getvalue()))
    assert informe.veredicto is Veredicto.PARAR
    assert any("í" in p for h in informe.hallazgos for p in h.pruebas)


def test_exif_ilegible_se_quita_igual(guardar):
    roto = crear.exif().tobytes().replace(b"MM\0*", b"MM\0x").replace(b"II*\0", b"IIx\0")
    salida = io.BytesIO()
    crear.dibujo().save(salida, "PNG", exif=roto)
    ruta = guardar("a.png", salida.getvalue())
    assert "imagen.otros" in claves(analizar(ruta))
    assert b"SERIE" not in limpiar(ruta).copia.read_bytes()

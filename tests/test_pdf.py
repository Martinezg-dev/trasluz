import contextlib
import io
import re

import crear
import pikepdf
import pypdfium2 as pdfium
import pytest

from trasluz.motor import NoSePuedeRevisar, Veredicto, analizar, limpiar


def por_clave(informe):
    return {h.clave: h for h in informe.hallazgos}


def textos(ruta):
    documento = pdfium.PdfDocument(ruta.read_bytes())
    return [p.get_textpage().get_text_range() for p in documento]


@pytest.mark.parametrize("giro", [0, 90, 180, 270])
@pytest.mark.parametrize("recorte", [False, True])
def test_tachon_mal_hecho(guardar, giro, recorte):
    ruta = guardar("a.pdf", crear.pdf_tachado(giro, recorte))
    informe = analizar(ruta)
    hallazgos = por_clave(informe)
    assert informe.veredicto is Veredicto.PARAR
    # Ni las letras grandes, ni las pequeñas, ni el texto claro sobre azul dan falsa alarma.
    assert hallazgos["pdf.tachado"].pruebas == (f"Página 1: {crear.SECRETO}",)
    assert hallazgos["pdf.invisible"].pruebas == ("Página 1: blanco sobre blanco",)
    assert hallazgos["pdf.tachado"].marcado

    resultado = limpiar(ruta, {"pdf.tachado", "pdf.invisible"})
    primera, segunda = textos(resultado.copia)
    assert primera.strip() == ""
    assert "HOLA" in segunda
    with pikepdf.open(resultado.copia) as pdf:
        for objeto in pdf.objects:
            if isinstance(objeto, pikepdf.Stream) and objeto.get("/Subtype") != "/Image":
                assert b"Marta" not in objeto.read_bytes()
    antes = pdfium.PdfDocument(ruta.read_bytes())[0]
    despues = pdfium.PdfDocument(resultado.copia.read_bytes())[0]
    assert despues.get_size() == pytest.approx(antes.get_size(), abs=0.1)
    uno = antes.render(scale=1).to_pil().convert("L").resize((40, 50))
    dos = despues.render(scale=1).to_pil().convert("L").resize((40, 50))
    assert max(abs(a - b) for a, b in zip(uno.tobytes(), dos.tobytes(), strict=True)) < 30


def test_quitar_notas_no_destapa_texto(guardar):
    ruta = guardar("a.pdf", crear.pdf_cuadro_anotado())
    assert {"pdf.tachado", "pdf.notas"} <= set(por_clave(analizar(ruta)))
    with pytest.raises(NoSePuedeRevisar, match="tapando texto"):
        limpiar(ruta, {"pdf.notas"})
    copia = limpiar(ruta, {"pdf.notas", "pdf.tachado"}).copia
    assert textos(copia)[0].strip() == ""
    pagina = pdfium.PdfDocument(copia.read_bytes())[0].render(scale=1).to_pil().convert("L")
    assert pagina.getpixel((150, 500 - 384)) < 20  # el tachón sigue siendo negro


def test_notas_adjuntos_fotos_y_rastros(guardar):
    ruta = guardar("a.pdf", crear.pdf_cargado())
    hallazgos = por_clave(analizar(ruta))
    assert hallazgos["pdf.notas"].pruebas == ("Página 1. Jefe Prueba: cobrar el doble",)
    assert hallazgos["pdf.adjuntos"].pruebas == ("costes.xlsx",)
    assert "Coordenadas" in hallazgos["pdf.imagenes"].pruebas[0]
    assert "Autor: Lucía Prueba" in hallazgos["pdf.autor"].pruebas

    resultado = limpiar(ruta, {"pdf.notas", "pdf.adjuntos"})
    assert set(por_clave(resultado.informe)) == {"texto.contacto"}
    with pikepdf.open(resultado.copia) as pdf:
        assert "/Info" not in pdf.trailer and "/Metadata" not in pdf.Root
        assert len(pdf.Root.AcroForm.Fields) == 1  # el formulario sigue funcionando
        assert "/Outlines" in pdf.Root
        for objeto in pdf.objects:
            if isinstance(objeto, pikepdf.Stream):
                try:
                    contenido = objeto.read_bytes()
                except pikepdf.PdfError:
                    contenido = objeto.read_raw_bytes()
                assert b"costes" not in contenido and b"Acme" not in contenido
    assert textos(ruta) == textos(resultado.copia)


def test_formulario_en_pagina_convertida(guardar):
    datos = crear.pdf_cargado()
    from pikepdf import Array, Dictionary, Name

    def tapar(pdf):
        extra = pdf.make_stream(b"0 g 55 412 250 20 re f")
        pdf.pages[0].contents_add(extra)

    ruta = guardar("a.pdf", crear._con_pikepdf(datos, tapar))
    assert Array and Dictionary and Name
    copia = limpiar(ruta, {"pdf.tachado"}).copia
    with pikepdf.open(copia) as pdf:
        assert "/AcroForm" not in pdf.Root
        assert not any(isinstance(o, pikepdf.Dictionary) and "/V" in o for o in pdf.objects)


def test_versiones_anteriores(guardar):
    datos = crear.pdf_simple()
    inicio = datos.rfind(b"startxref")
    anterior = datos[inicio:].split()[1]
    raiz = re.search(rb"/Root \d+ 0 R\s*/Size \d+", datos).group()
    encima = (
        datos
        + b"\nxref\n0 0\ntrailer\n<<"
        + raiz
        + b"/Prev "
        + anterior
        + b">>\nstartxref\n"
        + str(len(datos) + 1).encode()
        + b"\n%%EOF\n"
    )
    ruta = guardar("a.pdf", encima)
    assert "pdf.versiones" in por_clave(analizar(ruta))
    assert "pdf.versiones" not in por_clave(limpiar(ruta).informe)


def test_linealizado_no_cuenta_como_editado(guardar):
    salida = io.BytesIO()
    with pikepdf.open(io.BytesIO(crear.pdf_simple())) as pdf:
        pdf.save(salida, linearize=True)
    assert "pdf.versiones" not in por_clave(analizar(guardar("a.pdf", salida.getvalue())))


def test_protegidos(guardar):
    for clave, mensaje in (("abre", "contraseña"), ("", "restricciones")):
        salida = io.BytesIO()
        with pikepdf.open(io.BytesIO(crear.pdf_simple())) as pdf:
            pdf.save(salida, encryption=pikepdf.Encryption(owner="dueño", user=clave))
        ruta = guardar("a.pdf", salida.getvalue())
        with pytest.raises(NoSePuedeRevisar, match=mensaje):
            limpiar(ruta)


def test_tachado_sin_aplicar(guardar):
    def marcar(pdf):
        zona = pikepdf.Dictionary(
            Type=pikepdf.Name.Annot,
            Subtype=pikepdf.Name.Redact,
            Rect=pikepdf.Array([50, 410, 200, 430]),
        )
        pdf.pages[0].obj.Annots = pikepdf.Array([zona])

    ruta = guardar("a.pdf", crear._con_pikepdf(crear.pdf_simple(), marcar))
    assert analizar(ruta).veredicto is Veredicto.PARAR


def test_escaneado_queda_como_incompleto(guardar):
    salida = io.BytesIO()
    crear.dibujo().save(salida, "PDF")
    ruta = guardar("a.pdf", salida.getvalue())
    limpio = limpiar(ruta).informe
    assert limpio.veredicto is Veredicto.INCOMPLETO
    assert "escaneadas" in limpio.sin_revisar[0]


def test_truncados(guardar):
    datos = crear.pdf_cargado()
    for corte in range(10, len(datos), len(datos) // 25):
        with contextlib.suppress(NoSePuedeRevisar):
            analizar(guardar("a.pdf", datos[:corte]))

"""HEIC, palabras privadas y tachones: lo que se tapa desaparece y lo demás no cambia."""

import contextlib
import io
import random
import struct

import crear
import pikepdf
import pypdfium2 as pdfium
import pytest
from PIL import Image
from reportlab.pdfgen.canvas import Canvas

from trasluz import preferencias
from trasluz.motor import NoSePuedeRevisar, Veredicto, aislado, analizar, limpiar
from trasluz.motor.nucleo import localizar, ver
from trasluz.motor.textos import Textos, buscar, plano
from trasluz.terminal import main


def claves(informe):
    return {h.clave: h.pruebas for h in informe.hallazgos}


def textos_pdf(ruta):
    return [p.get_textpage().get_text_range() for p in pdfium.PdfDocument(ruta.read_bytes())]


# ---------------------------------------------------------------- HEIC


def test_heic(guardar):
    datos = crear.heic()
    ruta = guardar("IMG_0001.HEIC", datos)
    informe = analizar(ruta)
    assert informe.tipo == "Foto HEIC" and informe.veredicto is Veredicto.PARAR
    assert "40.41670, -3.70378" in claves(informe)["imagen.gps"][0]
    resultado = limpiar(ruta)
    copia = resultado.copia.read_bytes()
    assert resultado.informe.veredicto is Veredicto.NADA and len(copia) == len(datos)
    for rastro in (b"Luc", b"Acme", b"SERIE", b"Movil"):
        assert rastro in datos and rastro not in copia
    antes, despues = (Image.open(io.BytesIO(d)) for d in (datos, copia))
    assert antes.tobytes() == despues.tobytes()
    assert Image.open(io.BytesIO(ver(ruta).imagen)).size == antes.size


def test_heic_con_restos_y_cajas_extra(guardar):
    datos = crear.heic() + struct.pack(">I4s", 24, b"uuid") + b"secreto oculto!!"
    ruta = guardar("a.heic", datos)
    assert "imagen.otros" in claves(analizar(ruta))
    assert b"secreto" not in limpiar(ruta).copia.read_bytes()


def test_heic_danadas(guardar):
    """El lector externo puede llegar a cerrarse: el proceso aparte lo absorbe."""
    datos = crear.heic()
    azar = random.Random(3)
    for _ in range(150):
        roto = bytearray(datos[: azar.randrange(8, len(datos))] if azar.random() < 0.4 else datos)
        for _ in range(3):
            roto[azar.randrange(min(700, len(roto)))] = azar.randrange(256)
        with contextlib.suppress(NoSePuedeRevisar):
            aislado.ejecutar("limpiar", guardar("a.heic", bytes(roto)))
    assert aislado.ejecutar("analizar", guardar("bien.heic", datos)).hallazgos


# ---------------------------------------------------------------- palabras privadas


@pytest.mark.parametrize(
    "frase,texto,veces",
    [
        ("Acme", "acme, ACME y Ácme", 3),
        ("Acme", "acmeteria y miacme", 0),
        ("Acme*", "Acme, acmeteria", 2),
        ("José Núñez", "JOSE   NUNEZ\nfirma; José\r\nNúñez", 2),
        ("C++", "sabe C++ y C", 1),
        ("14.800", "14.800 euros y 114.800", 1),
        (".*", "cualquier cosa", 0),
        ("(", "a(b)", 1),
    ],
)
def test_buscar(frase, texto, veces):
    assert len(buscar([frase], texto)) == veces


def test_plano_conserva_posiciones():
    texto = "ÁÉñ İ ß ﬁ Ǆ 日本"
    assert len(plano(texto)) == len(texto)


def test_lugar_y_contexto():
    textos = Textos(
        [
            ("Página 1", "nada"),
            ("", "x"),
            ("Página 3", "a" * 50 + " con Acme por medio " + "b" * 50),
        ]
    )
    a, b = buscar(["acme"], textos.todo)[0]
    assert (
        textos.situar(a, "x") == "Página 3. x" and textos.contexto(a, b) == "…con Acme por medio…"
    )
    assert not buscar(["nada x"], textos.todo)  # no salta de un sitio a otro


def test_privadas_en_cada_formato(guardar):
    palabras = [
        "dos semanas",
        "un mes",
        "maderas ficticias",
        "deuda",
        "sin problema",
        "propuesta",
        "55",
    ]
    esperado = {
        "propuesta_x.docx": (crear.docx(), "Plazo: un mes."),
        "a.xlsx": (crear.xlsx(), "Costes, A2. Maderas Ficticias"),
        "a.pptx": (crear.pptx(), "Notas de la diapositiva 1. no mencionar la deuda"),
        "a.pdf": (crear.pdf_tachado(), "Página 1. Este texto se lee sin problema."),
    }
    for nombre, (datos, prueba) in esperado.items():
        encontradas = claves(analizar(guardar(nombre, datos), palabras))["texto.privadas"]
        assert any(prueba in p for p in encontradas), encontradas
    word = claves(analizar(guardar("propuesta_x.docx", crear.docx()), palabras))["texto.privadas"]
    assert word[0].startswith("Nombre del archivo. propuesta")
    assert any(
        p == "Costes, B2. 55"
        for p in claves(analizar(guardar("a.xlsx", crear.xlsx()), palabras))["texto.privadas"]
    )


def test_datos_sensibles_dicen_donde(guardar):
    informe = analizar(guardar("a.docx", crear.docx()))
    assert claves(informe)["texto.identidad"][0].startswith("Cuenta bancaria")
    pdf = analizar(guardar("a.pdf", crear.pdf_simple("DNI 12345678Z")))
    assert claves(pdf)["texto.identidad"] == ("Página 1. DNI o NIE: 12••••••8Z",)


def test_lista_guardada(guardar, capsys):
    assert preferencias.leer_palabras() == []
    assert preferencias.guardar_palabras([" Hola  a ", "Hola a", "x", "", "a" * 101]) == ["Hola a"]
    assert preferencias.leer_palabras() == ["Hola a"]
    archivo = preferencias.carpeta() / "palabras.txt"
    import sys

    if sys.platform != "win32":
        assert archivo.stat().st_mode & 0o777 == 0o600
    main(["revisar", str(guardar("a.pdf", crear.pdf_simple()))])
    assert "Palabras de tu lista privada" in capsys.readouterr().out


# ---------------------------------------------------------------- tachar


@pytest.mark.parametrize("giro", [0, 90, 180, 270])
def test_buscar_y_tachar(guardar, giro):
    ruta = guardar("a.pdf", crear.pdf_tachado(giro, recorte=True))
    zonas, total = localizar(ruta, ["texto se lee"])
    assert total == 1 and list(zonas) == [0] and len(zonas[0]) == 1
    resultado = limpiar(ruta, {"pdf.tachado", "pdf.invisible"}, zonas=zonas)
    assert resultado.quitado[0] == "1 zona tachada" and not resultado.repetidos
    primera, segunda = textos_pdf(resultado.copia)
    assert not primera.strip() and "HOLA" in segunda
    imagen = Image.open(io.BytesIO(ver(resultado.copia).imagen)).convert("L")
    x, y, an, al = zonas[0][0]
    centro = imagen.getpixel((int((x + an / 2) * imagen.width), int((y + al / 2) * imagen.height)))
    assert centro < 15


def test_tachar_datos_personales(guardar, capsys):
    ruta = guardar(
        "a.pdf", crear.pdf_simple("Marta, DNI 12345678Z, marta@example.com, 600 000 000")
    )
    preferencias.guardar_palabras(["Marta"])
    main(["limpiar", "--tachar-datos", str(ruta)])
    assert "4 coincidencias" in capsys.readouterr().out
    copia = ruta.with_name("a_limpio.pdf")
    assert not textos_pdf(copia)[0].strip()


def test_avisa_si_sigue_en_otro_sitio(guardar):
    salida = io.BytesIO()
    lienzo = Canvas(salida, pagesize=(400, 400))
    for texto in ("Cliente: Rosa Inventada", "Firmado por ROSA INVENTADA", "Otra cosa"):
        lienzo.drawString(50, 300, texto)
        lienzo.showPage()
    lienzo.save()
    ruta = guardar("a.pdf", salida.getvalue())
    zonas, total = localizar(ruta, ["rosa inventada"])
    assert total == 2 and set(zonas) == {0, 1}
    solo_una = limpiar(ruta, zonas={0: zonas[0]})
    assert (
        "«Rosa Inventada» en la página 1" in solo_una.repetidos[0]
        and "Página 2" in solo_una.repetidos[0]
    )
    assert limpiar(ruta, zonas=zonas).repetidos == []


def test_marcador_que_repite_lo_tachado(guardar):
    ruta = guardar("a.pdf", crear.pdf_cargado())
    zonas, _ = localizar(ruta, ["Contrato"])
    datos = ruta.read_bytes()

    def titulo(pdf):
        pdf.Root.Outlines.First.Title = "Contrato secreto"

    ruta = guardar("b.pdf", crear._con_pikepdf(datos, titulo))
    with pikepdf.open(limpiar(ruta, zonas=zonas).copia) as pdf:
        assert "/Outlines" not in pdf.Root and "/AcroForm" not in pdf.Root


@pytest.mark.parametrize(
    "nombre,datos",
    [
        ("a.jpg", crear.jpeg(orientacion=6)),
        ("a.png", crear.png()),
        ("a.webp", crear.webp()),
        ("a.heic", crear.heic()),
    ],
)
def test_tachar_fotos(guardar, nombre, datos):
    ruta = guardar(nombre, datos)
    assert analizar(ruta).se_puede_tachar
    vista = Image.open(io.BytesIO(ver(ruta).imagen)).convert("RGB")
    resultado = limpiar(ruta, zonas={0: [(0.1, 0.2, 0.3, 0.4)]})
    copia = Image.open(resultado.copia).convert("RGB")
    assert resultado.copia.suffix == (".jpg" if nombre == "a.heic" else ruta.suffix)
    assert bool(resultado.avisos) == (nombre == "a.heic")
    assert resultado.informe.veredicto is Veredicto.NADA
    assert copia.size == vista.size
    dentro = copia.crop(
        [int(copia.size[i % 2] * v) for i, v in enumerate((0.13, 0.25, 0.37, 0.55))]
    )
    assert max(alto for _, alto in dentro.getextrema()) < 25
    for x, y in ((0.7, 0.5), (0.05, 0.9), (0.9, 0.1)):
        punto = int(x * copia.width), int(y * copia.height)
        assert (
            max(
                abs(a - b)
                for a, b in zip(copia.getpixel(punto), vista.getpixel(punto), strict=True)
            )
            < 30
        )


def test_tachones_imposibles(guardar):
    word = guardar("a.docx", crear.docx())
    with pytest.raises(NoSePuedeRevisar, match="PDF primero"):
        limpiar(word, zonas={0: [(0.1, 0.1, 0.1, 0.1)]})
    pdf = guardar("a.pdf", crear.pdf_simple())
    for zonas in (
        {5: [(0.1, 0.1, 0.1, 0.1)]},
        {0: [(-0.1, 0.1, 0.1, 0.1)]},
        {0: [(0, 0, float("nan"), 1)]},
    ):
        with pytest.raises(NoSePuedeRevisar):
            limpiar(pdf, zonas=zonas)


def test_tachones_de_una_letra_y_en_diagonal(guardar):
    salida = io.BytesIO()
    lienzo = Canvas(salida, pagesize=(400, 400))
    lienzo.drawString(50, 300, "Nota: 7")
    lienzo.rect(80, 296, 14, 14, fill=1)
    lienzo.saveState()
    lienzo.translate(100, 100)
    lienzo.rotate(35)
    lienzo.drawString(0, 0, "diagonal")
    lienzo.rect(-6, -8, 80, 24, fill=1)
    lienzo.restoreState()
    lienzo.setFont("Helvetica-Bold", 60)
    lienzo.drawString(200, 200, "I l")  # letras macizas que sí se ven
    lienzo.save()
    informe = analizar(guardar("a.pdf", salida.getvalue()))
    assert claves(informe)["pdf.tachado"] == ("Página 1: 7", "Página 1: diagonal")


@pytest.mark.parametrize("semilla", range(12))
def test_paginas_al_azar(guardar, semilla):
    """Se detecta exactamente lo tapado y se tacha exactamente lo pedido."""
    azar = random.Random(semilla)
    salida = io.BytesIO()
    ancho, alto = azar.choice([(420, 595), (595, 842), (612, 400)])
    lienzo = Canvas(salida, pagesize=(ancho, alto))
    tapadas, visibles, y = [], [], alto - 30
    while y > 90:
        cuerpo = azar.choice([7, 9, 11, 14, 20])
        y -= cuerpo * 1.8
        lienzo.setFont(
            azar.choice(["Helvetica", "Times-Roman", "Courier", "Helvetica-Bold"]), cuerpo
        )
        lienzo.setFillGray(azar.choice([0, 0.3, 0.55]))
        palabra = "".join(azar.choices("abcdefghijklmnoprstuvz", k=azar.randint(4, 12))) + str(
            azar.randint(10, 99)
        )
        lienzo.drawString(50, y, palabra)
        if azar.random() < 0.35:
            lienzo.setFillGray(azar.choice([0, 0.2]))
            largo = lienzo.stringWidth(palabra)
            lienzo.rect(47, y - cuerpo * 0.35, largo + 6, cuerpo * 1.4, fill=1, stroke=0)
            tapadas.append(palabra)
        else:
            visibles.append(palabra)
        y -= cuerpo * 0.7
    lienzo.save()
    giro = azar.choice([0, 90, 180, 270])
    datos = crear._con_pikepdf(
        salida.getvalue(), lambda pdf: setattr(pdf.pages[0].obj, "Rotate", giro)
    )
    ruta = guardar("a.pdf", datos)
    from trasluz.motor import pdf as motor

    assert sorted(t.texto for t in motor._leer_paginas(datos)[0]) == sorted(tapadas)
    elegidas = azar.sample(visibles, 2)
    zonas, total = localizar(ruta, elegidas)
    assert total == 2
    assert sorted(t for _, t in motor.texto_en(datos, zonas)) == sorted(elegidas)
    copia = limpiar(ruta, zonas=zonas).copia
    assert not textos_pdf(copia)[0].strip()

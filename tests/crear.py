"""Crea los archivos trampa. Todos los datos son inventados."""

from __future__ import annotations

import io
import zipfile

import pikepdf
from docx import Document
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from pikepdf import Array, Dictionary, Name
from PIL import Image, PngImagePlugin
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas


def dibujo(modo="RGB", lado=96) -> Image.Image:
    base = Image.radial_gradient("L").resize((lado, lado // 2))
    imagen = Image.merge("RGB", (base, base.transpose(0), base.transpose(1)))
    return imagen.convert(modo)


def exif(gps=True, orientacion=None) -> Image.Exif:
    datos = Image.Exif()
    datos[0x010F], datos[0x0110] = "Acme", "Movil 9"
    datos[0x013B] = "Lucía Prueba"
    datos[0x0131] = "Editor 3"
    if orientacion:
        datos[0x0112] = orientacion
    datos.get_ifd(0x8769)[0x9003] = "2026:05:01 10:20:30"
    datos.get_ifd(0x8769)[0xA431] = "SERIE-123"
    if gps:
        datos.get_ifd(0x8825).update({1: "N", 2: (40.0, 25.0, 0.12), 3: "W", 4: (3.0, 42.0, 13.6)})
    return datos


def jpeg(gps=True, orientacion=None, **extra) -> bytes:
    salida = io.BytesIO()
    dibujo().save(salida, "JPEG", quality=90, exif=exif(gps, orientacion), **extra)
    return salida.getvalue()


def png() -> bytes:
    textos = PngImagePlugin.PngInfo()
    textos.add_text("parameters", "un gato secreto con sombrero")
    salida = io.BytesIO()
    dibujo("RGBA").save(salida, "PNG", pnginfo=textos, exif=exif())
    return salida.getvalue()


def webp() -> bytes:
    salida = io.BytesIO()
    dibujo().save(salida, "WEBP", exif=exif(), xmp=b"<x:xmpmeta>Lucia</x:xmpmeta>")
    return salida.getvalue()


def heic(gps=True, **extra) -> bytes:
    import pillow_heif

    # Sin registrar el formato en Pillow: el programa usa su propio lector.
    foto = pillow_heif.from_pillow(dibujo(lado=256))
    foto.info["exif"] = exif(gps).tobytes()
    foto.info["xmp"] = b"<x:xmpmeta>Lucia en xmp</x:xmpmeta>"
    salida = io.BytesIO()
    foto.save(salida, quality=80, **extra)
    return salida.getvalue()


# ---------------------------------------------------------------- Word


def _r(texto: str, propiedades: str = "", etiqueta: str = "t") -> str:
    return f'<w:r><w:rPr>{propiedades}</w:rPr><w:{etiqueta} xml:space="preserve">{texto}</w:{etiqueta}></w:r>'


def _p(contenido: str, propiedades: str = ""):
    return parse_xml(f"<w:p {nsdecls('w')}><w:pPr>{propiedades}</w:pPr>{contenido}</w:p>")


QUIEN = 'w:id="{}" w:author="Lucía Prueba" w:date="2026-05-01T10:00:00Z"'


def docx_limpio() -> bytes:
    documento = Document()
    documento.add_paragraph("Un texto sin nada especial.")
    salida = io.BytesIO()
    documento.save(salida)
    return salida.getvalue()


def docx() -> bytes:
    documento = Document()
    ficha = documento.core_properties
    ficha.author, ficha.last_modified_by = "Lucía Prueba", "Jefe Prueba"
    ficha.title = "Borrador v7"
    documento.add_heading("Propuesta", 1)
    parrafo = documento.add_paragraph("El precio es de 900 euros.")
    documento.add_comment(parrafo.runs, text="exagerar un poco esto", author="Lucía Prueba")
    cuerpo = documento.element.body
    final = cuerpo.sectPr
    final.addprevious(
        _p(
            _r("Plazo: ")
            + f"<w:del {QUIEN.format(90)}>{_r('dos semanas', etiqueta='delText')}</w:del>"
            + f"<w:ins {QUIEN.format(91)}>{_r('un mes')}</w:ins>"
            + _r(".")
        )
    )
    final.addprevious(_p(_r("Primera parte "), f"<w:rPr><w:del {QUIEN.format(92)}/></w:rPr>"))
    final.addprevious(_p(_r("y segunda parte.")))
    final.addprevious(_p(_r("Visible. ") + _r("margen real del 60 %", "<w:vanish/>")))
    final.addprevious(_p(_r("Cuenta ES91 2100 0418 4502 0005 1332 y DNI 12345678Z.")))
    documento.add_picture(io.BytesIO(jpeg()))
    documento.sections[0].header.paragraphs[0].text = "Cabecera"
    salida = io.BytesIO()
    documento.save(salida)
    return salida.getvalue()


def cambiar_zip(datos: bytes, cambios: dict[str, bytes | None], repetir: str = "") -> bytes:
    salida = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(datos)) as viejo, zipfile.ZipFile(salida, "w", 8) as nuevo:
        for nombre in viejo.namelist():
            if nombre not in cambios:
                nuevo.writestr(nombre, viejo.read(nombre))
        for nombre, contenido in cambios.items():
            if contenido is not None:
                nuevo.writestr(nombre, contenido)
        if repetir:
            nuevo.writestr(repetir, b"x")
    return salida.getvalue()


# ---------------------------------------------------------------- PDF

SECRETO = "Nombre: Marta Ficticia Lopez"


def _lienzo() -> tuple[Canvas, io.BytesIO]:
    salida = io.BytesIO()
    lienzo = Canvas(salida, pagesize=(400, 500), pageCompression=1)
    lienzo.setAuthor("Lucía Prueba")
    lienzo.setTitle("Expediente 7")
    return lienzo, salida


def _con_pikepdf(datos: bytes, funcion) -> bytes:
    salida = io.BytesIO()
    with pikepdf.open(io.BytesIO(datos)) as pdf:
        funcion(pdf)
        pdf.save(salida)
    return salida.getvalue()


def pdf_tachado(giro=0, recorte=False) -> bytes:
    lienzo, salida = _lienzo()
    lienzo.setFont("Helvetica", 12)
    lienzo.drawString(60, 420, "Este texto se lee sin problema.")
    lienzo.drawString(60, 380, SECRETO)
    lienzo.rect(55, 374, 200, 20, fill=1)
    lienzo.setFillColorRGB(1, 1, 1)
    lienzo.drawString(60, 340, "blanco sobre blanco")
    lienzo.showPage()
    lienzo.setFont("Helvetica-Bold", 40)
    lienzo.setFillColorRGB(0, 0, 0)
    lienzo.drawString(60, 420, "III lll HOLA")
    lienzo.setFont("Helvetica", 5)
    lienzo.drawString(60, 300, "letra muy pequeña pero visible")
    lienzo.setFillColorRGB(0.1, 0.1, 0.4)
    lienzo.rect(50, 200, 250, 40, fill=1)
    lienzo.setFillColorRGB(1, 1, 1)
    lienzo.setFont("Helvetica", 12)
    lienzo.drawString(60, 215, "titulo claro sobre azul ______ -----")
    lienzo.showPage()
    lienzo.save()

    def girar(pdf):
        for pagina in pdf.pages:
            if giro:
                pagina.obj.Rotate = giro
            if recorte:
                pagina.obj.CropBox = Array([30, 40, 380, 470])

    return _con_pikepdf(salida.getvalue(), girar)


def pdf_cuadro_anotado() -> bytes:
    """El tachón es una anotación: al quitar las notas, el texto quedaría a la vista."""
    lienzo, salida = _lienzo()
    lienzo.drawString(60, 380, SECRETO)
    lienzo.save()

    def anotar(pdf):
        aspecto = pdf.make_stream(b"0 g 0 0 200 20 re f")
        aspecto.Type, aspecto.Subtype = Name.XObject, Name.Form
        aspecto.BBox = Array([0, 0, 200, 20])
        cuadro = Dictionary(
            Type=Name.Annot, Subtype=Name.Square, Rect=Array([55, 374, 255, 394]), F=4,
            T="Lucía Prueba", AP=Dictionary(N=pdf.make_indirect(aspecto)),
        )  # fmt: skip
        pdf.pages[0].obj.Annots = Array([pdf.make_indirect(cuadro)])

    return _con_pikepdf(salida.getvalue(), anotar)


def pdf_cargado() -> bytes:
    """Notas, adjunto, foto con GPS, formulario, marcadores y datos de programa."""
    lienzo, salida = _lienzo()
    lienzo.drawString(60, 420, "Contrato con lucia@example.com")
    lienzo.bookmarkPage("a")
    lienzo.addOutlineEntry("Inicio", "a")
    lienzo.acroForm.textfield(name="campo", x=60, y=300, value="valor", width=100, height=20)
    lienzo.drawImage(ImageReader(io.BytesIO(jpeg())), 60, 100, 96, 48)
    lienzo.save()

    def cargar(pdf):
        foto = next(
            o
            for o in pdf.objects
            if isinstance(o, pikepdf.Stream) and o.get("/Subtype") == Name.Image
        )
        foto.write(jpeg(), filter=Name.DCTDecode)
        nota = Dictionary(
            Type=Name.Annot, Subtype=Name.Text, Rect=Array([10, 10, 30, 30]),
            Contents="cobrar el doble", T="Jefe Prueba",
        )  # fmt: skip
        pdf.pages[0].obj.Annots.append(pdf.make_indirect(nota))
        pdf.pages[0].obj.PieceInfo = Dictionary(App=Dictionary(Private="secreto"))
        pdf.attachments["costes.xlsx"] = b"hoja de costes"

    return _con_pikepdf(salida.getvalue(), cargar)


def pdf_simple(texto="Hola a todos") -> bytes:
    lienzo, salida = _lienzo()
    lienzo.drawString(60, 420, texto)
    lienzo.save()
    return salida.getvalue()


# ---------------------------------------------------------------- Excel y PowerPoint


def xlsx() -> bytes:
    """Libro con resultados guardados, como los que deja Excel al cerrar."""
    from openpyxl import Workbook
    from openpyxl.comments import Comment
    from openpyxl.drawing.image import Image as Dibujo
    from openpyxl.workbook.defined_name import DefinedName

    libro = Workbook()
    libro.properties.creator = "Lucía Prueba"
    ventas = libro.active
    ventas.title = "Ventas"
    for fila in (
        ("Producto", "Precio", "Margen", "Secreto"),
        ("Mesa", 100, "=Costes!B2/B2", "col oculta"),
        ("Silla", 40, "=B3*2", "otra"),
        ("Total", "=SUM(B2:B3)", "=tasa*2", "fin"),
        ("Fila", "escondida", None, None),
        ("Nota", '="ver Costes!"', "='Lista de precios'!A1", None),
    ):
        ventas.append(fila)
    ventas.column_dimensions["D"].hidden = True
    ventas.row_dimensions[5].hidden = True
    ventas["B2"].comment = Comment("bajar si insisten", "Jefe Prueba")
    ventas.add_image(Dibujo(io.BytesIO(jpeg())), "F2")
    precios = libro.create_sheet("Lista de precios")
    precios["A1"] = "publico"
    costes = libro.create_sheet("Costes", 0)
    costes.append(("Proveedor", "Coste"))
    costes.append(("Maderas Ficticias", 55))
    costes.sheet_state = "veryHidden"
    libro.defined_names["tasa"] = DefinedName("tasa", attr_text="Costes!$B$2")
    libro.defined_names["bueno"] = DefinedName("bueno", attr_text="Ventas!$B$2")
    ventas.print_area = "A1:C4"
    libro.active = 1
    salida = io.BytesIO()
    libro.save(salida)
    return _con_resultados(salida.getvalue())


RESULTADOS = {
    "C2": "0.55",
    "C3": "80",
    "B4": "140",
    "C4": "110",
    "B6": "ver Costes!",
    "C6": "publico",
}


def _con_resultados(datos: bytes, senal: bytes = b"SUM(B2:B3)") -> bytes:
    from lxml import etree

    with zipfile.ZipFile(io.BytesIO(datos)) as z:
        nombre = next(n for n in z.namelist() if senal in z.read(n))
        raiz = etree.fromstring(z.read(nombre))
    for celda in raiz.iter("{*}c"):
        if celda.find("{*}f") is not None:
            valor = celda.find("{*}v")
            valor.text = RESULTADOS[celda.get("r")]
            if not valor.text.replace(".", "").isdigit():
                celda.set("t", "str")
    return cambiar_zip(datos, {nombre: etree.tostring(raiz)})


def pptx() -> bytes:
    from pptx import Presentation
    from pptx.util import Inches

    presentacion = Presentation()
    presentacion.core_properties.author = "Lucía Prueba"
    blanco = presentacion.slide_layouts[1]
    for n, (titulo, cuerpo) in enumerate(
        (
            ("Plan 2027", "Crecer un 10 %"),
            ("Diapositiva guardada", "despidos en marzo"),
            ("Gracias", "Fin"),
        )
    ):
        hoja = presentacion.slides.add_slide(blanco)
        hoja.shapes.title.text = titulo
        hoja.placeholders[1].text = cuerpo
        if n == 0:
            hoja.notes_slide.notes_text_frame.text = "no mencionar la deuda"
            hoja.shapes.add_picture(io.BytesIO(jpeg()), Inches(1), Inches(4)).crop_left = 0.3
            fuera = hoja.shapes.add_textbox(Inches(-4), Inches(1), Inches(2), Inches(1))
            fuera.text_frame.text = "aparcado fuera"
        if n == 1:
            hoja._element.set("show", "0")
    primera, segunda = presentacion.slides[0], presentacion.slides[1]
    primera.shapes.title.click_action.target_slide = segunda
    salida = io.BytesIO()
    presentacion.save(salida)
    return _con_comentario(salida.getvalue())


def _con_comentario(datos: bytes) -> bytes:
    ns = 'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
    base = "application/vnd.openxmlformats-officedocument.presentationml."
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
    with zipfile.ZipFile(io.BytesIO(datos)) as z:
        tipos = z.read("[Content_Types].xml").decode()
        hoja = z.read("ppt/slides/_rels/slide1.xml.rels").decode()
        raiz = z.read("ppt/_rels/presentation.xml.rels").decode()
    return cambiar_zip(
        datos,
        {
            "[Content_Types].xml": tipos.replace(
                "</Types>",
                f'<Override PartName="/ppt/comments/comment1.xml" ContentType="{base}comments+xml"/>'
                f'<Override PartName="/ppt/commentAuthors.xml" ContentType="{base}commentAuthors+xml"/></Types>',
            ).encode(),
            "ppt/slides/_rels/slide1.xml.rels": hoja.replace(
                "</Relationships>",
                f'<Relationship Id="rId99" Type="{rel}comments" Target="../comments/comment1.xml"/></Relationships>',
            ).encode(),
            "ppt/_rels/presentation.xml.rels": raiz.replace(
                "</Relationships>",
                f'<Relationship Id="rId99" Type="{rel}commentAuthors" Target="commentAuthors.xml"/></Relationships>',
            ).encode(),
            "ppt/comments/comment1.xml": f'<p:cmLst {ns}><p:cm authorId="0" idx="1"><p:pos x="1" y="1"/><p:text>exagera la cifra</p:text></p:cm></p:cmLst>'.encode(),
            "ppt/commentAuthors.xml": f'<p:cmAuthorLst {ns}><p:cmAuthor id="0" name="Jefe Prueba" initials="JP" lastIdx="1" clrIdx="0"/></p:cmAuthorLst>'.encode(),
        },
    )

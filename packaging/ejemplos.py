"""Crea los archivos de ejemplo del programa. Todo es inventado. Uso: python packaging/ejemplos.py"""

import io
import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
raiz = Path(__file__).parent.parent
sys.path.insert(0, str(raiz / "tests"))

import crear
from docx import Document
from PIL import Image
from PySide6.QtCore import QBuffer, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QLinearGradient, QPainter, QPolygonF
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas

EN = {
    "Clara Inventada": "Jane Sample",
    "Propuesta v3 (subir precio)": "Proposal v3 (raise the price)",
    "Propuesta de reforma": "Renovation proposal",
    "Preparada para la familia Ejemplo.": "Prepared for the Example family.",
    "Alcance": "Scope",
    "Reforma completa de la cocina: derribo, instalación eléctrica, fontanería, alicatado y montaje de muebles.": "Full kitchen renovation: demolition, wiring, plumbing, tiling and fitting of units.",
    "Precio y plazo": "Price and schedule",
    "El precio total es de 14.800 euros, IVA incluido.": "The total price is 14,800 euros, taxes included.",
    "Nos cuesta 8.000. Si regatean, bajar hasta 12.500.": "It costs us 8,000. If they haggle, go down to 12,500.",
    "La obra dura ": "The work takes ",
    "seis semanas, aunque solemos retrasarnos": "six weeks, although we usually run late",
    "seis semanas": "six weeks",
    " desde la firma.": " from signing.",
    "Incluye dos años de garantía. ": "Includes a two-year warranty. ",
    "Cliente con prisa: no ofrecer descuento.": "Client in a hurry: don't offer a discount.",
    "Contacto": "Contact",
    "Clara Inventada, clara@example.com": "Jane Sample, jane@example.com",
    "Reclamación 0147": "Claim 0147",
    "Marcos Ficticio": "Mark Fictional",
    "Editor de documentos": "Document editor",
    "Informe de reclamación": "Claim report",
    "Expediente 0147. Versión para compartir, sin datos personales.": "Case 0147. Version for sharing, without personal data.",
    "La persona reclamante solicita la devolución de un pago duplicado": "The claimant requests a refund of a duplicate payment made",
    "realizado en su última factura. Tras revisar los movimientos, se": "on their last invoice. After reviewing the transactions, the",
    "confirma el error y se propone el reembolso completo.": "error is confirmed and a full refund is proposed.",
    "Reclamante": "Claimant",
    "Marcos Ficticio Ejemplo": "Mark Fictional Example",
    "Teléfono": "Phone",
    "600 000 000": "+44 1632 960 001",
    "Dirección": "Address",
    "Calle Inventada 12, 3.º B": "12 Made-up Street, Flat 3B",
    "Importe a devolver: 86,40 euros.": "Amount to refund: 86.40 euros.",
    "Plazo: catorce días desde la aprobación de este informe.": "Term: fourteen days from the approval of this report.",
    "Los datos personales se han tachado antes de publicar el documento.": "Personal data was redacted before publishing this document.",
    "Anexo": "Appendix",
    "No hay más documentación.": "There is no further documentation.",
    "Presupuesto": "Quote",
    "Concepto": "Item",
    "Unidades": "Units",
    "Precio": "Price",
    "Muebles de cocina": "Kitchen units",
    "Encimera": "Worktop",
    "Mano de obra (horas)": "Labour (hours)",
    "Aceptamos 9.900 si pagan por adelantado": "We'll take 9,900 if they pay upfront",
    "Costes": "Costs",
    "Lo que nos cuesta": "What it costs us",
    "Hora de trabajo": "Hour of work",
    "Margen": "Margin",
    "80 %": "80%",
    "Reformas Ejemplo": "Example Renovations",
    "Cocinas y baños llave en mano": "Turnkey kitchens and bathrooms",
    "Nuestros plazos": "Our schedules",
    "El 95 % de las obras termina a tiempo": "95% of our jobs finish on time",
    "Si preguntan: el dato es de 2019. No sacar el tema.": "If they ask: the figure is from 2019. Don't bring it up.",
    "Clientes descontentos": "Unhappy customers",
    "Tres reclamaciones abiertas este año": "Three open claims this year",
    "Hablamos": "Let's talk",
    "clara@example.com": "jane@example.com",
    "cambiar logo antes de enviar": "change logo before sending",
    "1 Propuesta de reforma.docx": "1 Renovation proposal.docx",
    "2 Informe tachado.pdf": "2 Redacted report.pdf",
    "3 Casa en venta.jpg": "3 House for sale.jpg",
    "4 Presupuesto.xlsx": "4 Quote.xlsx",
    "5 Presentación.pptx": "5 Presentation.pptx",
}
idioma = "es"


def T(texto: str) -> str:
    return texto if idioma == "es" else EN[texto]


app = QGuiApplication([])


def foto() -> bytes:
    """Una casa en venta, dibujada, con la ubicación de una plaza pública."""
    imagen = QImage(1600, 1200, QImage.Format.Format_RGB32)
    p = QPainter(imagen)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    cielo = QLinearGradient(0, 0, 0, 800)
    cielo.setColorAt(0, QColor("#7FB2DB"))
    cielo.setColorAt(1, QColor("#E9F1F4"))
    p.fillRect(imagen.rect(), cielo)
    p.setPen(Qt.PenStyle.NoPen)

    def figura(tono, *puntos):
        p.setBrush(QColor(tono))
        p.drawPolygon(QPolygonF([QPointF(*q) for q in puntos]))

    def caja(tono, x, y, an, al):
        p.fillRect(QRectF(x, y, an, al), QColor(tono))

    figura(
        "#A9BFA6", (0, 640), (380, 470), (760, 620), (1150, 450), (1600, 600), (1600, 900), (0, 900)
    )
    caja("#7E9C62", 0, 800, 1600, 400)
    figura("#C9BFAF", (700, 1200), (780, 860), (900, 860), (1100, 1200))
    caja("#F3EBDD", 420, 480, 780, 390)
    caja("#E2D6C3", 420, 480, 60, 390)
    figura("#A6483A", (360, 500), (560, 300), (1060, 300), (1260, 500))
    figura("#8E3B2F", (360, 500), (1260, 500), (1250, 520), (370, 520))
    caja("#B9A48C", 940, 250, 70, 110)
    caja("#3E5F55", 780, 640, 130, 230)
    caja("#D9B45B", 884, 755, 10, 22)
    for x in (520, 980):
        caja("#FFFFFF", x, 600, 170, 150)
        caja("#6D93AC", x + 10, 610, 70, 130)
        caja("#6D93AC", x + 90, 610, 70, 130)
        caja("#B5533F", x, 750, 170, 22)
    for x, y, r in ((190, 700, 150), (290, 760, 110), (1420, 690, 170), (1320, 780, 100)):
        p.setBrush(QColor("#557A47"))
        p.drawEllipse(QPointF(x, y), r, r)
    caja("#6B4F3A", 215, 820, 34, 130)
    caja("#6B4F3A", 1390, 820, 38, 150)
    p.end()
    memoria = QBuffer()
    memoria.open(QBuffer.OpenModeFlag.WriteOnly)
    imagen.save(memoria, "PNG")
    salida = io.BytesIO()
    datos = crear.exif()
    datos[0x013B] = T("Clara Inventada")
    Image.open(io.BytesIO(bytes(memoria.data()))).convert("RGB").save(
        salida, "JPEG", quality=88, exif=datos
    )
    return salida.getvalue()


def propuesta() -> bytes:
    d = Document()
    ficha = d.core_properties
    ficha.author, ficha.last_modified_by = T("Clara Inventada"), T("Clara Inventada")
    ficha.title = T("Propuesta v3 (subir precio)")
    d.add_heading(T("Propuesta de reforma"), 1)
    d.add_paragraph(T("Preparada para la familia Ejemplo."))
    d.add_heading(T("Alcance"), 2)
    d.add_paragraph(
        T(
            "Reforma completa de la cocina: derribo, instalación eléctrica, fontanería, alicatado y montaje de muebles."
        )
    )
    d.add_heading(T("Precio y plazo"), 2)
    precio = d.add_paragraph(T("El precio total es de 14.800 euros, IVA incluido."))
    d.add_comment(
        precio.runs,
        text=T("Nos cuesta 8.000. Si regatean, bajar hasta 12.500."),
        author=T("Clara Inventada"),
    )
    fin = d.element.body.sectPr
    quien = crear.QUIEN.replace("Lucía Prueba", T("Clara Inventada"))
    fin.addprevious(
        crear._p(
            crear._r(T("La obra dura "))
            + f"<w:del {quien.format(90)}>{crear._r(T('seis semanas, aunque solemos retrasarnos'), etiqueta='delText')}</w:del>"
            + f"<w:ins {quien.format(91)}>{crear._r(T('seis semanas'))}</w:ins>"
            + crear._r(T(" desde la firma."))
        )
    )
    fin.addprevious(
        crear._p(
            crear._r(T("Incluye dos años de garantía. "))
            + crear._r(T("Cliente con prisa: no ofrecer descuento."), "<w:vanish/>")
        )
    )
    d.add_heading(T("Contacto"), 2)
    d.add_paragraph(T("Clara Inventada, clara@example.com"))
    salida = io.BytesIO()
    d.save(salida)
    return salida.getvalue()


def informe() -> bytes:
    salida = io.BytesIO()
    c = Canvas(salida, pagesize=A4)
    c.setAuthor(T("Clara Inventada"))
    c.setTitle(T("Reclamación 0147"))
    c.setSubject(T("Marcos Ficticio"))
    c.setCreator(T("Editor de documentos"))
    c.setFont("Helvetica-Bold", 20)
    c.drawString(64, 760, T("Informe de reclamación"))
    c.setFont("Helvetica", 11)
    y = 722
    for linea in (
        T("Expediente 0147. Versión para compartir, sin datos personales."),
        "",
        T("La persona reclamante solicita la devolución de un pago duplicado"),
        T("realizado en su última factura. Tras revisar los movimientos, se"),
        T("confirma el error y se propone el reembolso completo."),
    ):
        c.drawString(64, y, linea)
        y -= 18
    y -= 14
    for nombre, valor in (
        (T("Reclamante"), T("Marcos Ficticio Ejemplo")),
        (T("Teléfono"), T("600 000 000")),
        (T("Dirección"), T("Calle Inventada 12, 3.º B")),
    ):
        c.setFont("Helvetica-Bold", 11)
        c.drawString(64, y, nombre)
        c.setFont("Helvetica", 11)
        c.drawString(160, y, valor)
        c.rect(156, y - 5, 200, 18, fill=1, stroke=0)
        y -= 28
    y -= 10
    for linea in (
        T("Importe a devolver: 86,40 euros."),
        T("Plazo: catorce días desde la aprobación de este informe."),
        "",
        T("Los datos personales se han tachado antes de publicar el documento."),
    ):
        c.drawString(64, y, linea)
        y -= 18
    c.showPage()
    c.setFont("Helvetica-Bold", 14)
    c.drawString(64, 760, T("Anexo"))
    c.setFont("Helvetica", 11)
    c.drawString(64, 730, T("No hay más documentación."))
    c.save()
    return salida.getvalue()


def presupuesto() -> bytes:
    from openpyxl import Workbook
    from openpyxl.comments import Comment
    from openpyxl.styles import Font, PatternFill

    libro = Workbook()
    libro.properties.creator = T("Clara Inventada")
    hoja = libro.active
    hoja.title = T("Presupuesto")
    filas = (
        (T("Concepto"), T("Unidades"), T("Precio"), "Total"),
        (T("Muebles de cocina"), 1, f"={T('Costes')}!B2*1.8", "=B2*C2"),
        (T("Encimera"), 1, f"={T('Costes')}!B3*1.8", "=B3*C3"),
        (T("Mano de obra (horas)"), 60, f"={T('Costes')}!B4*1.8", "=B4*C4"),
        ("Total", None, None, "=SUM(D2:D4)"),
    )
    for fila in filas:
        hoja.append(fila)
    for celda in hoja[1]:
        celda.font = Font(bold=True, color="FFFFFF")
        celda.fill = PatternFill("solid", fgColor="1D4F9C")
    hoja.column_dimensions["A"].width = 26
    hoja["D5"].comment = Comment(T("Aceptamos 9.900 si pagan por adelantado"), T("Clara Inventada"))
    costes = libro.create_sheet(T("Costes"))
    for fila in (
        (T("Lo que nos cuesta"), "Euros"),
        (T("Muebles de cocina"), 2900),
        (T("Encimera"), 650),
        (T("Hora de trabajo"), 22),
        (T("Margen"), T("80 %")),
    ):
        costes.append(fila)
    costes.sheet_state = "hidden"
    salida = io.BytesIO()
    libro.save(salida)
    crear.RESULTADOS = {
        "C2": "5220", "D2": "5220", "C3": "1170", "D3": "1170", "C4": "39.6", "D4": "2376",
        "D5": "8766",
    }  # fmt: skip
    return crear._con_resultados(salida.getvalue(), b"SUM(D2:D4)")


def presentacion() -> bytes:
    from pptx import Presentation
    from pptx.util import Inches

    p = Presentation()
    p.core_properties.author = p.core_properties.last_modified_by = T("Clara Inventada")
    p.core_properties.comments = ""
    diseno = p.slide_layouts[1]
    for titulo, cuerpo, notas, oculta in (
        (T("Reformas Ejemplo"), T("Cocinas y baños llave en mano"), "", False),
        (
            T("Nuestros plazos"),
            T("El 95 % de las obras termina a tiempo"),
            T("Si preguntan: el dato es de 2019. No sacar el tema."),
            False,
        ),
        (T("Clientes descontentos"), T("Tres reclamaciones abiertas este año"), "", True),
        (T("Hablamos"), T("clara@example.com"), "", False),
    ):
        d = p.slides.add_slide(diseno)
        d.shapes.title.text = titulo
        d.placeholders[1].text = cuerpo
        if notas:
            d.notes_slide.notes_text_frame.text = notas
        if oculta:
            d._element.set("show", "0")
    caja = p.slides[0].shapes.add_textbox(Inches(-3), Inches(1), Inches(2), Inches(1))
    caja.text_frame.text = T("cambiar logo antes de enviar")
    salida = io.BytesIO()
    p.save(salida)
    return salida.getvalue()


for idioma in ("es", "en"):  # noqa: B007
    destino = raiz / "src/trasluz/gui/ejemplos" / idioma
    destino.mkdir(parents=True, exist_ok=True)
    for nombre, funcion in (
        ("1 Propuesta de reforma.docx", propuesta),
        ("2 Informe tachado.pdf", informe),
        ("3 Casa en venta.jpg", foto),
        ("4 Presupuesto.xlsx", presupuesto),
        ("5 Presentación.pptx", presentacion),
    ):
        (destino / T(nombre)).write_bytes(funcion())
        print(idioma, T(nombre))

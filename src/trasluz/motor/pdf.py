"""Documentos PDF."""

from __future__ import annotations

import ctypes
import io
import re
import warnings
from collections.abc import Iterable
from dataclasses import dataclass

import pikepdf
import pypdfium2 as pdfium
from pikepdf import Array, Dictionary, Name, Stream
from PIL import Image

from ..idioma import pendiente, tr
from . import imagenes, sensibles
from .modelo import (
    Analisis,
    Arreglo,
    Gravedad,
    Hallazgo,
    Marca,
    NoSePuedeRevisar,
    Vista,
    Zonas,
)
from .textos import buscar as buscar_frases

MAX_PAGINAS = 400
SIN_TEXTO = pendiente(
    "Hay páginas sin texto seleccionable, quizá escaneadas. No se lee lo que aparece en ellas."
)
MAX_PIXELES_PAGINA = 12_000_000
ESCALA_ANALISIS = 2.0  # 144 puntos por pulgada
ESCALA_COPIA = 200 / 72

_NOTAS = {
    "/Text", "/FreeText", "/Highlight", "/Underline", "/StrikeOut", "/Squiggly", "/Caret",
    "/Ink", "/Stamp", "/Square", "/Circle", "/Line", "/Polygon", "/PolyLine", "/Popup",
}  # fmt: skip


@dataclass(frozen=True)
class _TextoTapado:
    pagina: int  # desde 0
    texto: str
    oscuro: bool  # bajo un tachón; si no, invisible sobre el fondo
    cajas: tuple[tuple[float, float, float, float], ...] = ()  # coordenadas del PDF


# ---------------------------------------------------------------- apertura


def _abrir(datos: bytes) -> pikepdf.Pdf:
    try:
        return pikepdf.open(io.BytesIO(datos))
    except pikepdf.PasswordError as error:
        raise NoSePuedeRevisar(
            tr("El PDF está protegido con contraseña. Guárdalo sin ella y vuelve a intentarlo.")
        ) from error
    except Exception as error:
        raise NoSePuedeRevisar(tr("El PDF está dañado y no se puede leer.")) from error


def _abrir_visor(datos: bytes) -> pdfium.PdfDocument:
    try:
        documento = pdfium.PdfDocument(datos)
        documento.init_forms()
        return documento
    except Exception as error:
        raise NoSePuedeRevisar(tr("El PDF está dañado y no se puede mostrar.")) from error


# ---------------------------------------------------------------- texto tapado


def _pintar(pagina, escala: float) -> Image.Image:
    ancho, alto = pagina.get_size()
    if ancho <= 0 or alto <= 0:
        raise NoSePuedeRevisar(tr("El PDF tiene una página con un tamaño no válido."))
    maxima = (MAX_PIXELES_PAGINA / (ancho * alto)) ** 0.5
    escala = min(escala, maxima)
    return pagina.render(scale=escala).to_pil().convert("RGB")


def _liso(imagen: Image.Image, caja: tuple[float, float, float, float]) -> float | None:
    """Brillo de la zona si es de un solo color; None si en ella se distingue algo."""
    x0, y0, x1, y1 = (int(v) for v in caja)
    zona = imagen.crop((x0, y0, max(x1, x0 + 1), max(y1, y0 + 1)))
    extremos = zona.getextrema()
    if max(alto - bajo for bajo, alto in extremos) > 16:
        return None
    return sum(bajo + alto for bajo, alto in extremos) / 6


def _letras(texto) -> list[tuple[str, tuple | None]]:
    """Cada carácter con su caja en coordenadas del PDF, o None si no ocupa sitio."""
    letras = []
    for i in range(max(0, texto.count_chars())):
        codigo = pdfium.raw.FPDFText_GetUnicode(texto, i)
        caracter = chr(codigo) if 0 < codigo < 0x110000 else "\ufffd"
        generado = pdfium.raw.FPDFText_IsGenerated(texto, i) == 1
        if caracter in "\r\n":
            letras.append(("\n", None))
        elif caracter.isspace() or generado or not caracter.isprintable():
            letras.append((" ", None))
        else:
            letras.append((caracter, texto.get_charbox(i)))
    return letras


def _tapados_en_pagina(pagina, numero: int) -> tuple[list[_TextoTapado], str]:
    texto = pagina.get_textpage()
    propias = _letras(texto)
    if not propias:
        return [], ""
    completo = texto.get_text_range()
    imagen = _pintar(pagina, ESCALA_ANALISIS)
    convertir = _conversor(pagina, imagen)
    originales = [caja for _, caja in propias]
    letras = [(c, convertir(caja) if caja else None) for c, caja in propias]

    ocultas: dict[int, bool] = {}
    con_caja = [i for i, (_, caja) in enumerate(letras) if caja]
    for a, b, c in zip(con_caja, con_caja[1:], con_caja[2:], strict=False):
        cajas = [letras[i][1] for i in (a, b, c)]
        if sum(letras[i][0].isalnum() for i in (a, b, c)) < 2:
            continue
        horizontal = _misma_linea(cajas)
        if not horizontal and not _misma_linea([(y0, x0, y1, x1) for x0, y0, x1, y1 in cajas]):
            continue
        x0, x1 = min(k[0] for k in cajas), max(k[2] for k in cajas)
        y0, y1 = min(k[1] for k in cajas), max(k[3] for k in cajas)
        if x1 <= 0 or y1 <= 0 or x0 >= imagen.width or y0 >= imagen.height:
            ocultas.update(dict.fromkeys((a, b, c), False))
            continue
        # Se mira la franja central de la línea, sin los bordes del tachón.
        mx = 0 if horizontal else (x1 - x0) * 0.15
        my = (y1 - y0) * 0.15 if horizontal else 0
        brillo = _liso(
            imagen,
            (
                max(x0 + mx, 0),
                max(y0 + my, 0),
                min(x1 - mx, imagen.width),
                min(y1 - my, imagen.height),
            ),
        )
        if brillo is not None:
            for i in (a, b, c):
                ocultas[i] = ocultas.get(i, False) or brillo < 235
    # Letra a letra, para tachones de una o dos letras y texto en diagonal. La caja se amplía:
    # así una letra que se ve siempre contrasta con su fondo.
    for i, (caracter, caja) in enumerate(letras):
        if caja is None or i in ocultas or not caracter.isalnum():
            continue
        x0, y0, x1, y1 = caja
        margen = max(1.5, (y1 - y0) * 0.08)
        x0, y0, x1, y1 = x0 - margen, y0 - margen, x1 + margen, y1 + margen
        if x0 < 0 or y0 < 0 or x1 > imagen.width or y1 > imagen.height:
            continue
        brillo = _liso(imagen, (x0, y0, x1, y1))
        if brillo is not None and brillo < 235:
            ocultas[i] = True
    return _agrupar(letras, originales, ocultas, numero), completo


def _misma_linea(cajas) -> bool:
    alto = max(c[3] - c[1] for c in cajas) or 1
    centros = [(c[1] + c[3]) / 2 for c in cajas]
    if max(centros) - min(centros) > alto * 0.8:
        return False
    saltos = [b[0] - a[2] for a, b in zip(cajas, cajas[1:], strict=False)]
    if all(-alto * 0.5 < s < alto * 2.5 for s in saltos):
        return True
    # Lo mismo de derecha a izquierda: páginas giradas y escrituras como el árabe.
    saltos = [a[0] - b[2] for a, b in zip(cajas, cajas[1:], strict=False)]
    return all(-alto * 0.5 < s < alto * 2.5 for s in saltos)


def _agrupar(letras, originales, ocultas: dict[int, bool], numero: int) -> list[_TextoTapado]:
    tramos, actual, cajas, oscuro = [], [], [], False

    def cerrar():
        frase = " ".join("".join(actual).split())
        if sum(c.isalnum() for c in frase) >= (1 if oscuro else 2):
            tramos.append(_TextoTapado(numero, frase, oscuro, tuple(cajas)))

    for i, (caracter, caja) in enumerate(letras):
        if i in ocultas and (not actual or ocultas[i] == oscuro):
            oscuro = ocultas[i]
            actual.append(caracter)
            cajas.append(originales[i])
        elif caja is None and actual and caracter != "\n":
            actual.append(" ")
        else:
            cerrar()
            actual = [caracter] if i in ocultas else []
            cajas = [originales[i]] if i in ocultas else []
            oscuro = ocultas.get(i, False)
    cerrar()
    return tramos


def _conversor(pagina, imagen: Image.Image):
    """Pasa de coordenadas del PDF a píxeles con el cálculo del propio visor."""
    fino = 64  # PDFium devuelve enteros: se pide en una rejilla más fina
    ancho, alto = imagen.width * fino, imagen.height * fino
    x, y = ctypes.c_int(), ctypes.c_int()

    def convertir(caja):
        puntos = []
        for px, py in (caja[:2], caja[2:]):
            pdfium.raw.FPDF_PageToDevice(pagina, 0, 0, ancho, alto, 0, px, py, x, y)
            puntos.append((x.value / fino, y.value / fino))
        (ax, ay), (bx, by) = puntos
        return min(ax, bx), min(ay, by), max(ax, bx), max(ay, by)

    return convertir


def _leer_paginas(datos: bytes) -> tuple[list[_TextoTapado], list[str], bool, int]:
    documento = _abrir_visor(datos)
    try:
        total = len(documento)
        tapados, textos = [], []
        for n in range(min(total, MAX_PAGINAS)):
            pagina = documento[n]
            encontrados, texto = _tapados_en_pagina(pagina, n)
            tapados += encontrados
            textos.append(texto)
            pagina.close()
        return tapados, textos, total > MAX_PAGINAS, total
    except NoSePuedeRevisar:
        raise
    except Exception as error:
        raise NoSePuedeRevisar(
            tr("El PDF tiene una página dañada que no se puede leer.")
        ) from error
    finally:
        documento.close()


# ---------------------------------------------------------------- análisis


def _cadena(valor) -> str:
    try:
        return str(valor)
    except Exception:
        return ""


def _fecha(valor: str) -> str:
    m = re.match(r"D:(\d{4})(\d{2})?(\d{2})?(?:(\d{2})(\d{2}))?", valor)
    if not m:
        return valor
    ano, mes, dia, hora, minuto = m.groups()
    if hora:
        return tr("{0}/{1}/{2} {3}", dia, mes, ano, f"{hora}:{minuto}")
    return tr("{0}/{1}/{2}", dia, mes, ano) if dia else "/".join(filter(None, (mes, ano)))


def _anotaciones(pagina):
    lista = pagina.obj.get("/Annots")
    if isinstance(lista, Array):
        for nota in lista:
            if isinstance(nota, Dictionary):
                yield nota


def _subtipo(nota) -> str:
    return _cadena(nota.get("/Subtype", ""))


def _adjuntos(pdf: pikepdf.Pdf) -> list[str]:
    nombres = []
    try:
        nombres += [_cadena(n) for n in pdf.attachments]
    except Exception:
        nombres.append(tr("Archivo adjunto"))
    for pagina in pdf.pages:
        for nota in _anotaciones(pagina):
            if _subtipo(nota) == "/FileAttachment":
                fs = nota.get("/FS")
                nombre = fs.get("/UF", fs.get("/F", "")) if isinstance(fs, Dictionary) else ""
                nombres.append(_cadena(nombre) or tr("Archivo adjunto"))
    if not nombres and ("/AF" in pdf.Root or any("/AF" in p.obj for p in pdf.pages)):
        nombres.append(tr("Archivo adjunto"))
    return nombres


def _flujos_imagen(pdf: pikepdf.Pdf):
    for objeto in pdf.objects:
        if isinstance(objeto, Stream) and objeto.get("/Subtype") == Name.Image:
            filtro = objeto.get("/Filter")
            if isinstance(filtro, Array) and len(filtro) == 1:
                filtro = filtro[0]
            if filtro == Name.DCTDecode:
                yield objeto


def _rastros(pdf: pikepdf.Pdf) -> list[str]:
    encontrados = set()
    for objeto in pdf.objects:
        if not isinstance(objeto, (Dictionary, Stream)):
            continue
        if "/PieceInfo" in objeto:
            encontrados.add(tr("Datos privados del programa de diseño"))
        if "/Metadata" in objeto and objeto.objgen != pdf.Root.objgen:
            encontrados.add(tr("Fichas de las imágenes o páginas"))
        if "/Thumb" in objeto and objeto.get("/Type") == Name.Page:
            encontrados.add(tr("Miniaturas de las páginas"))
    return sorted(encontrados)


def _versiones_anteriores(datos: bytes, pdf: pikepdf.Pdf) -> int:
    finales = len(re.findall(rb"startxref\s+\d+\s+%%EOF", datos))
    # Un PDF «optimizado para web» tiene dos finales sin haber sido editado.
    return max(0, finales - (2 if pdf.is_linearized else 1))


def _firmado(pdf: pikepdf.Pdf) -> bool:
    return any(
        isinstance(o, Dictionary) and o.get("/Type") == Name.Sig and "/ByteRange" in o
        for o in pdf.objects
    )


def _capas_ocultas(pdf: pikepdf.Pdf) -> list[str]:
    try:
        apagadas = pdf.Root.OCProperties.D.get("/OFF", Array())
        return [_cadena(capa.get("/Name", tr("Capa"))) for capa in apagadas]
    except Exception:
        return []


def _paginas(lista) -> str:
    numeros = sorted({t.pagina + 1 for t in lista})
    return ", ".join(map(str, numeros[:12])) + ("…" if len(numeros) > 12 else "")


def analizar(datos: bytes) -> Analisis:
    hallazgos: list[Hallazgo] = []
    sin_revisar: list[str] = []
    advertencias: list[str] = []
    _abrir(datos).close()  # avisa antes que nada si pide contraseña
    tapados, textos, cortado, total = _leer_paginas(datos)

    bajo_tachon = [t for t in tapados if t.oscuro]
    if bajo_tachon:
        hallazgos.append(
            Hallazgo.crear(
                "pdf.tachado",
                tr("Texto tachado que se puede leer"),
                tr(
                    "Está debajo del tachón: basta con seleccionarlo y copiarlo. Para borrarlo de "
                    "verdad, esas páginas pasan a ser una imagen. Se ven igual, pero su texto ya no "
                    "se podrá seleccionar."
                ),
                Gravedad.ALTA,
                Arreglo.DECIDIR,
                [tr("Página {0}: {1}", t.pagina + 1, t.texto) for t in bajo_tachon],
                accion=tr("Convertir en imagen (páginas: {0})", _paginas(bajo_tachon)),
                marcado=True,
            )
        )
    invisibles = [t for t in tapados if not t.oscuro]
    if invisibles:
        hallazgos.append(
            Hallazgo.crear(
                "pdf.invisible",
                tr("Texto que no se ve en la página"),
                tr(
                    "Es del color del fondo, está tapado en blanco o queda fuera del borde. Se puede "
                    "copiar igualmente. Para borrarlo, esas páginas pasan a ser una imagen."
                ),
                Gravedad.MEDIA,
                Arreglo.DECIDIR,
                [tr("Página {0}: {1}", t.pagina + 1, t.texto) for t in invisibles],
                accion=tr("Convertir en imagen (páginas: {0})", _paginas(invisibles)),
            )
        )
    if cortado:
        sin_revisar.append(
            tr(
                "Solo se ha revisado el texto de las primeras {0} páginas de {1}.",
                MAX_PAGINAS,
                total,
            )
        )
    if any(not t.strip() for t in textos):
        sin_revisar.append(tr(SIN_TEXTO))

    with _abrir(datos) as pdf:
        limpiable = not pdf.is_encrypted
        if not limpiable:
            advertencias.append(
                tr("El PDF tiene restricciones puestas por su autor, así que no se crea una copia.")
            )

        notas, pendientes, con_notas = [], 0, set()
        for n, pagina in enumerate(pdf.pages, 1):
            for nota in _anotaciones(pagina):
                tipo = _subtipo(nota)
                if tipo == "/Redact":
                    pendientes += 1
                    con_notas.add(n - 1)
                elif tipo in _NOTAS and tipo != "/Popup":
                    con_notas.add(n - 1)
                    texto = _cadena(nota.get("/Contents", "")).strip()
                    autor = _cadena(nota.get("/T", "")).strip()
                    detalle = ": ".join(filter(None, (autor, texto))) or tr("Marca sin texto")
                    notas.append(tr("Página {0}. {1}", n, detalle))
        if pendientes:
            hallazgos.append(
                Hallazgo.crear(
                    "pdf.pendiente",
                    tr("Tachado sin terminar"),
                    tr(
                        "Se marcaron zonas para censurar, pero no se llegó a aplicar. El contenido sigue "
                        "ahí. Termina el proceso en el programa con el que las marcaste."
                    ),
                    Gravedad.ALTA,
                    Arreglo.AVISO,
                    [tr("Zonas marcadas: {0}", pendientes)],
                )
            )
        if notas:
            hallazgos.append(
                Hallazgo.crear(
                    "pdf.notas",
                    tr("Notas y marcas de revisión"),
                    tr(
                        "Incluye notas, subrayados, dibujos y sellos, con el nombre de quien los puso. "
                        "Si son parte del documento, déjalos."
                    ),
                    Gravedad.MEDIA,
                    Arreglo.DECIDIR,
                    notas,
                    accion=tr("Quitar notas y marcas"),
                )
            )
        adjuntos = _adjuntos(pdf)
        if adjuntos:
            hallazgos.append(
                Hallazgo.crear(
                    "pdf.adjuntos",
                    tr("Archivos adjuntos dentro del PDF"),
                    tr(
                        "Quien lo abra podrá guardarlos. Una factura electrónica puede necesitar el suyo."
                    ),
                    Gravedad.ALTA,
                    Arreglo.DECIDIR,
                    adjuntos,
                    accion=tr("Quitar los adjuntos"),
                )
            )
            sin_revisar.append(tr("No se ha mirado dentro de los archivos adjuntos."))

        ficha = {
            "/Author": tr("Autor"),
            "/Title": tr("Título interno"),
            "/Subject": tr("Asunto"),
            "/Keywords": tr("Palabras clave"),
        }
        tecnica = {
            "/Creator": tr("Creado con"),
            "/Producer": tr("Convertido con"),
            "/CreationDate": tr("Creado"),
            "/ModDate": tr("Modificado"),
        }
        personales, tecnicos = [], []
        info = pdf.trailer.get("/Info")
        if isinstance(info, Dictionary):
            for clave, valor in info.items():
                texto = _cadena(valor).strip()
                if not texto:
                    continue
                if clave in tecnica:
                    tecnicos.append(tr("{0}: {1}", tecnica[clave], _fecha(texto)))
                elif clave != "/Trapped":
                    nombre = ficha.get(clave, clave.lstrip("/"))
                    personales.append(tr("{0}: {1}", nombre, texto))
        if personales:
            hallazgos.append(
                Hallazgo.crear(
                    "pdf.autor",
                    tr("Tu nombre y otros datos de la ficha"),
                    tr("Se ven en las propiedades del archivo."),
                    Gravedad.MEDIA,
                    Arreglo.AUTOMATICO,
                    personales,
                )
            )
        if "/Metadata" in pdf.Root:
            tecnicos.append(tr("Ficha ampliada (XMP)"))
        if tecnicos:
            hallazgos.append(
                Hallazgo.crear(
                    "pdf.tecnico",
                    tr("Fechas y programas usados"),
                    tr("Indican cuándo y con qué se hizo."),
                    Gravedad.BAJA,
                    Arreglo.AUTOMATICO,
                    tecnicos,
                )
            )
        anteriores = _versiones_anteriores(datos, pdf)
        if anteriores:
            hallazgos.append(
                Hallazgo.crear(
                    "pdf.versiones",
                    tr("Versiones anteriores del documento"),
                    tr(
                        "El archivo conserva lo que había antes de los últimos cambios y se puede "
                        "recuperar."
                    ),
                    Gravedad.MEDIA,
                    Arreglo.AUTOMATICO,
                    [tr("Versiones guardadas dentro: {0}", anteriores)],
                )
            )
        rastros = _rastros(pdf)
        if rastros:
            hallazgos.append(
                Hallazgo.crear(
                    "pdf.rastros",
                    tr("Rastros técnicos"),
                    tr("No hacen falta para ver el documento."),
                    Gravedad.BAJA,
                    Arreglo.AUTOMATICO,
                    rastros,
                )
            )

        gps, con_datos, ilegibles = [], 0, 0
        for flujo in _flujos_imagen(pdf):
            try:
                _, encontrados = imagenes.analizar_bytes(flujo.read_raw_bytes())
            except NoSePuedeRevisar:
                ilegibles += 1
                continue
            con_datos += bool(encontrados)
            gps += [p for h in encontrados if h.clave == "imagen.gps" for p in h.pruebas]
        if con_datos:
            hallazgos.append(
                Hallazgo.crear(
                    "pdf.imagenes",
                    tr("Imágenes del PDF con ubicación") if gps else tr("Datos en las imágenes"),
                    tr("Las fotos conservan sus datos ocultos dentro del PDF."),
                    Gravedad.ALTA if gps else Gravedad.BAJA,
                    Arreglo.AUTOMATICO,
                    gps or [tr("Imágenes afectadas: {0}", con_datos)],
                )
            )
        if ilegibles:
            sin_revisar.append(tr("Alguna imagen del PDF no se ha podido revisar por dentro."))

        capas = _capas_ocultas(pdf)
        if capas:
            hallazgos.append(
                Hallazgo.crear(
                    "pdf.capas",
                    tr("Capas ocultas"),
                    tr(
                        "Cualquiera puede activarlas en su lector de PDF. Quítalas en el programa con el "
                        "que lo creaste."
                    ),
                    Gravedad.MEDIA,
                    Arreglo.AVISO,
                    capas,
                )
            )
        if _firmado(pdf):
            advertencias.append(tr("El PDF está firmado. La copia limpia perderá la firma."))
        formulario = pdf.Root.get("/AcroForm")
        if isinstance(formulario, Dictionary) and "/XFA" in formulario:
            sin_revisar.append(tr("El formulario usa un formato antiguo (XFA) que no se revisa."))

    por_lugar = [(tr("Página {0}", n), texto) for n, texto in enumerate(textos, 1)]
    por_lugar += [(tr("Nota"), nota) for nota in notas] + [(tr("Adjunto"), a) for a in adjuntos]
    return Analisis(
        tr("Documento PDF"),
        hallazgos,
        sin_revisar,
        advertencias,
        sorted({t.pagina for t in tapados} | con_notas),
        por_lugar,
        se_puede_limpiar=limpiable,
        se_puede_tachar=limpiable,
    )


# ---------------------------------------------------------------- limpieza


def _quitar_campos(pdf: pikepdf.Pdf, borrados: set[tuple[int, int]]) -> None:
    """Quita de los formularios los campos cuyas casillas han desaparecido."""
    formulario = pdf.Root.get("/AcroForm")
    if not isinstance(formulario, Dictionary) or not isinstance(formulario.get("/Fields"), Array):
        return

    def filtrar(lista: Array, nivel: int = 0) -> Array:
        quedan = Array()
        for campo in lista:
            if not isinstance(campo, Dictionary) or campo.objgen in borrados or nivel > 50:
                continue
            if isinstance(campo.get("/Kids"), Array):
                hijos = filtrar(campo.Kids, nivel + 1)
                if not len(hijos):
                    continue
                campo.Kids = hijos
            quedan.append(campo)
        return quedan

    pdf.Root.AcroForm.Fields = filtrar(pdf.Root.AcroForm.Fields)
    for clave in ("/XFA", "/CO"):
        if clave in pdf.Root.AcroForm:
            del pdf.Root.AcroForm[clave]
    if not len(pdf.Root.AcroForm.Fields):
        del pdf.Root["/AcroForm"]


def _convertir_en_imagen(
    pdf: pikepdf.Pdf, datos: bytes, tapados: list[_TextoTapado], zonas: Zonas
) -> None:
    documento = _abrir_visor(datos)
    borrados: set[tuple[int, int]] = set()
    try:
        for n in sorted({t.pagina for t in tapados} | zonas.keys()):
            pagina = documento[n]
            ancho, alto = pagina.get_size()
            imagen = _pintar(pagina, ESCALA_COPIA)
            imagenes.pintar_zonas(imagen, zonas.get(n, []))
            pagina.close()
            salida = io.BytesIO()
            imagen.save(salida, "JPEG", quality=92, subsampling=0)
            dibujo = Stream(pdf, salida.getvalue())
            dibujo.Type, dibujo.Subtype = Name.XObject, Name.Image
            dibujo.Width, dibujo.Height = imagen.size
            dibujo.ColorSpace, dibujo.BitsPerComponent = Name.DeviceRGB, 8
            dibujo.Filter = Name.DCTDecode

            objeto = pdf.pages[n].obj
            borrados |= {nota.objgen for nota in _anotaciones(pdf.pages[n]) if nota.is_indirect}
            for clave in list(objeto.keys()):
                if clave not in ("/Type", "/Parent"):
                    del objeto[clave]
            objeto.MediaBox = Array([0, 0, ancho, alto])
            objeto.CropBox = Array([0, 0, ancho, alto])
            objeto.Rotate = 0
            objeto.Resources = Dictionary(XObject=Dictionary(Pagina=pdf.make_indirect(dibujo)))
            objeto.Contents = pdf.make_stream(
                f"q {ancho:f} 0 0 {alto:f} 0 0 cm /Pagina Do Q".encode()
            )
    finally:
        documento.close()
    _quitar_campos(pdf, borrados)
    # El árbol de accesibilidad y los marcadores pueden repetir el texto borrado.
    for clave in ("/StructTreeRoot", "/MarkInfo"):
        if clave in pdf.Root:
            del pdf.Root[clave]
    borrado = [t.texto for t in tapados] + [t for _, t in texto_en(datos, zonas)]
    if "/Outlines" in pdf.Root and _marcadores_con(pdf, borrado):
        del pdf.Root["/Outlines"]


def _marcadores_con(pdf: pikepdf.Pdf, frases: list[str]) -> bool:
    palabras = {p.casefold() for f in frases for p in re.findall(r"\w{4,}", f)}
    raiz = pdf.Root.Outlines
    pendientes, vistos = [raiz.get("/First")] if isinstance(raiz, Dictionary) else [], set()
    while pendientes:
        nodo = pendientes.pop()
        if not isinstance(nodo, Dictionary) or nodo.objgen in vistos:
            continue
        vistos.add(nodo.objgen)
        titulo = _cadena(nodo.get("/Title", "")).casefold()
        if palabras & set(re.findall(r"\w{4,}", titulo)):
            return True
        pendientes += [nodo.get("/First"), nodo.get("/Next")]
    return False


def _tapa_texto(nota, tapados: list[_TextoTapado]) -> bool:
    try:
        ax, ay, bx, by = (float(v) for v in nota.Rect)
    except Exception:
        return False
    ax, bx, ay, by = min(ax, bx), max(ax, bx), min(ay, by), max(ay, by)
    return any(
        x0 < bx and x1 > ax and y0 < by and y1 > ay for t in tapados for x0, y0, x1, y1 in t.cajas
    )


def _quitar_anotaciones(
    pdf: pikepdf.Pdf, tipos: set[str], tapados: list[_TextoTapado] = ()
) -> list[int]:
    """Quita anotaciones, salvo las que tapan texto: quitarlas lo dejaría a la vista."""
    conservadas = []
    for n, pagina in enumerate(pdf.pages):
        if not isinstance(pagina.obj.get("/Annots"), Array):
            continue
        en_pagina = [t for t in tapados if t.pagina == n]
        quedan = []
        for nota in pagina.obj.Annots:
            if isinstance(nota, Dictionary) and _subtipo(nota) in tipos:
                if not _tapa_texto(nota, en_pagina):
                    continue
                conservadas.append(n)
            quedan.append(nota)
        if quedan:
            pagina.obj.Annots = Array(quedan)
        else:
            del pagina.obj["/Annots"]
    return conservadas


def _quitar_adjuntos(pdf: pikepdf.Pdf) -> None:
    if isinstance(pdf.Root.get("/Names"), Dictionary) and "/EmbeddedFiles" in pdf.Root.Names:
        del pdf.Root.Names["/EmbeddedFiles"]
    if "/Collection" in pdf.Root:
        del pdf.Root["/Collection"]
    for objeto in list(pdf.objects):
        if isinstance(objeto, (Dictionary, Stream)) and "/AF" in objeto:
            del objeto["/AF"]
    _quitar_anotaciones(pdf, {"/FileAttachment"})


def limpiar_bytes(datos: bytes, claves: set[str], zonas: Zonas | None = None) -> bytes:
    zonas = zonas or {}
    with _abrir(datos) as pdf:
        if pdf.is_encrypted:
            raise NoSePuedeRevisar(
                tr("El PDF tiene restricciones de su autor: no se crea una copia.")
            )
        quitar_oscuro, quitar_claro = "pdf.tachado" in claves, "pdf.invisible" in claves
        tapados, elegidos = [], []
        if quitar_oscuro or quitar_claro or "pdf.notas" in claves:
            tapados, *_ = _leer_paginas(datos)
            elegidos = [t for t in tapados if (quitar_oscuro if t.oscuro else quitar_claro)]
        if "pdf.notas" in claves:
            conservadas = _quitar_anotaciones(pdf, _NOTAS, tapados)
            if set(conservadas) - {t.pagina for t in elegidos} - zonas.keys():
                raise NoSePuedeRevisar(
                    tr(
                        "Alguna marca de revisión está tapando texto y quitarla lo dejaría a la vista. "
                        "Elige también «Convertir en imagen» o deja las notas."
                    )
                )
        if "pdf.adjuntos" in claves:
            _quitar_adjuntos(pdf)
        if any(n >= len(pdf.pages) for n in zonas):
            raise NoSePuedeRevisar(tr("Hay un tachón en una página que no existe."))
        if elegidos or zonas:
            # Se dibuja el documento ya sin las notas elegidas, no el original.
            intermedio = io.BytesIO()
            pdf.save(intermedio)
            try:
                _convertir_en_imagen(pdf, intermedio.getvalue(), elegidos, zonas)
            except pdfium.PdfiumError as error:
                raise NoSePuedeRevisar(tr("El PDF tiene una página dañada.")) from error

        for flujo in list(_flujos_imagen(pdf)):
            bruto = flujo.read_raw_bytes()
            try:
                limpio = imagenes.limpiar_bytes(bruto, comprobar=False)
            except NoSePuedeRevisar:
                continue
            if limpio != bruto:
                parametros = flujo.get("/DecodeParms")
                flujo.write(limpio, filter=Name.DCTDecode, decode_parms=parametros)
        for objeto in list(pdf.objects):
            if isinstance(objeto, (Dictionary, Stream)):
                for clave in ("/PieceInfo", "/Metadata", "/LastModified"):
                    if clave in objeto:
                        del objeto[clave]
                if objeto.get("/Type") == Name.Page and "/Thumb" in objeto:
                    del objeto["/Thumb"]
        for clave in ("/Info", "/ID"):
            if clave in pdf.trailer:
                del pdf.trailer[clave]
        salida = io.BytesIO()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")  # avisos sobre formularios que ya venían así
            pdf.save(
                salida,
                object_stream_mode=pikepdf.ObjectStreamMode.preserve,
                fix_metadata_version=False,
            )
        return salida.getvalue()


def resumen(datos: bytes) -> list[str]:
    """Texto de cada página, para comprobar que la limpieza no lo altera."""
    documento = _abrir_visor(datos)
    try:
        textos = []
        for n in range(len(documento)):
            pagina = documento[n]
            textos.append(pagina.get_textpage().get_text_range())
            pagina.close()
        return textos
    finally:
        documento.close()


def texto_en(datos: bytes, zonas: Zonas) -> list[tuple[int, str]]:
    """Texto que hay debajo de cada zona."""
    documento = _abrir_visor(datos)
    encontrado = []
    try:
        for n, lista in zonas.items():
            pagina = documento[n]
            rejilla = Image.new("1", (1000, 1000))  # solo aporta la escala: 0 a 1000
            convertir = _conversor(pagina, rejilla)
            letras = [
                (c, convertir(caja) if caja else None) for c, caja in _letras(pagina.get_textpage())
            ]
            for x, y, ancho, alto in lista:
                dentro, hueco = [], False
                for caracter, caja in letras:
                    if caja is None:
                        hueco = True
                        continue
                    cx, cy = (caja[0] + caja[2]) / 2000, (caja[1] + caja[3]) / 2000
                    if x <= cx <= x + ancho and y <= cy <= y + alto:
                        dentro += [" ", caracter] if hueco else [caracter]
                    hueco = False
                if texto := " ".join("".join(dentro).split()):
                    encontrado.append((n, texto))
            pagina.close()
    finally:
        documento.close()
    return encontrado


def comprobar_paginas(antes: bytes, despues: bytes, zonas: Zonas, convertidas: set[int]) -> bool:
    """Las páginas convertidas se ven igual, salvo los tachones, y no conservan texto."""
    original, copia = _abrir_visor(antes), _abrir_visor(despues)
    try:
        for n in convertidas:
            pagina = copia[n]
            if pagina.get_textpage().count_chars() > 0:
                return False
            esperada = _pintar(original[n], 1.5)
            obtenida = _pintar(pagina, 1.5)
            if max(abs(a - b) for a, b in zip(esperada.size, obtenida.size, strict=True)) > 1:
                return False
            esperada = esperada.resize(obtenida.size)
            imagenes.pintar_zonas(esperada, zonas.get(n, []))
            if not imagenes.bien_tachada(obtenida, esperada, zonas.get(n, [])):
                return False
        return True
    finally:
        original.close()
        copia.close()


def _unir(tramos: Iterable[tuple[int, int]]) -> list[tuple[int, int]]:
    """Junta los tramos que se pisan, como un nombre dentro de un correo."""
    unidos: list[tuple[int, int]] = []
    for a, b in sorted(tramos):
        if unidos and a < unidos[-1][1]:
            unidos[-1] = unidos[-1][0], max(b, unidos[-1][1])
        else:
            unidos.append((a, b))
    return unidos


def localizar(datos: bytes, frases: list[str], personales: bool) -> tuple[Zonas, int]:
    """Zonas que tapan las frases y, si se pide, los datos personales. Y cuántos hay."""
    documento = _abrir_visor(datos)
    zonas: Zonas = {}
    total = 0
    try:
        for n in range(min(len(documento), MAX_PAGINAS)):
            pagina = documento[n]
            letras = _letras(pagina.get_textpage())
            texto = "".join(c for c, _ in letras)
            tramos = set(buscar_frases(frases, texto))
            if personales:
                tramos |= set(sensibles.localizar(texto))
            if tramos:
                rejilla = Image.new("1", (1000, 1000))
                convertir = _conversor(pagina, rejilla)
                for a, b in _unir(tramos):
                    total += 1
                    for renglon in _renglones(caja for _, caja in letras[a:b] if caja):
                        x0, y0, x1, y1 = convertir(renglon)
                        # Un pequeño margen cubre los bordes difuminados de las letras.
                        ancho, alto = pagina.get_size()
                        mx, my = 1200 / ancho, 1200 / alto
                        x0, y0 = max(0, x0 - mx) / 1000, max(0, y0 - my) / 1000
                        x1, y1 = min(1000, x1 + mx) / 1000, min(1000, y1 + my) / 1000
                        if x1 > x0 and y1 > y0:
                            zonas.setdefault(n, []).append((x0, y0, x1 - x0, y1 - y0))
            pagina.close()
        return zonas, total
    except pdfium.PdfiumError as error:
        raise NoSePuedeRevisar(tr("El PDF tiene una página dañada.")) from error
    finally:
        documento.close()


ALTO_VISTA = 1500  # píxeles


def _renglones(cajas):
    """Une las cajas de las letras de una misma línea."""
    actual = None
    for caja in cajas:
        if actual and min(actual[3], caja[3]) > max(actual[1], caja[1]):
            actual = (
                min(actual[0], caja[0]),
                min(actual[1], caja[1]),
                max(actual[2], caja[2]),
                max(actual[3], caja[3]),
            )
        else:
            if actual:
                yield actual
            actual = caja
    if actual:
        yield actual


def vista(datos: bytes, pagina: int = 0) -> Vista:
    """Dibuja una página y sitúa en ella el texto tapado y las notas."""
    documento = _abrir_visor(datos)
    try:
        total = len(documento)
        pagina = max(0, min(pagina, total - 1))
        hoja = documento[pagina]
        dibujo = _pintar(hoja, ALTO_VISTA / max(hoja.get_size()))
        convertir = _conversor(hoja, dibujo)
        marcas = []

        def marcar(clase: str, caja) -> None:
            x0, y0, x1, y1 = convertir(caja)
            x0, y0 = max(0.0, x0 / dibujo.width), max(0.0, y0 / dibujo.height)
            x1, y1 = min(1.0, x1 / dibujo.width), min(1.0, y1 / dibujo.height)
            if x1 > x0 and y1 > y0:
                marcas.append(Marca(clase, x0, y0, x1 - x0, y1 - y0))

        palabras, actual, cajas = [], "", []
        for caracter, caja in [*_letras(hoja.get_textpage()), (" ", None)]:
            if caja:
                actual += caracter
                cajas.append(caja)
            elif actual:
                for renglon in _renglones(cajas):
                    x0, y0, x1, y1 = convertir(renglon)
                    x, y = x0 / dibujo.width, y0 / dibujo.height
                    palabras.append(
                        (actual, x, y, (x1 - x0) / dibujo.width, (y1 - y0) / dibujo.height)
                    )
                actual, cajas = "", []
        for tapado in _tapados_en_pagina(hoja, pagina)[0]:
            for caja in _renglones(tapado.cajas):
                marcar("tapado" if tapado.oscuro else "invisible", caja)
        with _abrir(datos) as pdf:
            for nota in _anotaciones(pdf.pages[pagina]):
                if _subtipo(nota) in _NOTAS - {"/Popup"} | {"/Redact"}:
                    try:
                        ax, ay, bx, by = (float(v) for v in nota.Rect)
                    except (AttributeError, KeyError, TypeError, ValueError):  # sin posición válida
                        continue
                    marcar("nota", (min(ax, bx), min(ay, by), max(ax, bx), max(ay, by)))
        hoja.close()
        salida = io.BytesIO()
        dibujo.save(salida, "PNG")
        return Vista(salida.getvalue(), marcas, pagina, total, palabras=palabras)
    except NoSePuedeRevisar:
        raise
    except Exception as error:
        raise NoSePuedeRevisar(tr("No se puede mostrar esta página.")) from error
    finally:
        documento.close()

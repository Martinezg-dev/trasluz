"""Lo que comparten Word, Excel y PowerPoint: el paquete, la ficha, las imágenes y los enlaces."""

from __future__ import annotations

import io
import posixpath
import re
import zipfile
from dataclasses import dataclass, field

from lxml import etree

from ..idioma import pendiente, tr
from . import imagenes
from .modelo import Arreglo, Gravedad, Hallazgo, NoSePuedeRevisar

MAX_ENTRADAS = 5_000
MAX_DESCOMPRIMIDO = 400 * 1024 * 1024
MAX_XML = 80 * 1024 * 1024

REL = "http://schemas.openxmlformats.org/package/2006/relationships"
TIPOS = "http://schemas.openxmlformats.org/package/2006/content-types"
CP = "http://schemas.openxmlformats.org/package/2006/metadata/core-properties"
EP = "http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
DIBUJO = "http://schemas.openxmlformats.org/drawingml/2006/main"

PRINCIPALES = {
    "word": ("wordprocessingml.document.main+xml", "document.macroEnabled.main+xml"),
    "excel": ("spreadsheetml.sheet.main+xml", "sheet.macroEnabled.main+xml"),
    "powerpoint": (
        "presentationml.presentation.main+xml",
        "presentationml.slideshow.main+xml",
        "presentation.macroEnabled.main+xml",
    ),
}
PROGRAMAS = {"word": "Word", "excel": "Excel", "powerpoint": "PowerPoint"}
_INCRUSTADO = re.compile(
    r"(?:word|xl|ppt)/(?:embeddings|activeX|afchunk)[^/]*/?.*|(?:word|xl|ppt)/vbaProject\.bin", re.I
)
_RUTA_LOCAL = re.compile(r"^(?:file:|[A-Za-z]:[\\/]|\\\\)", re.I)
_MEDIOS = re.compile(r"(?:word|xl|ppt)/media/")
_VIDEO = (".mp4", ".mov", ".m4v", ".avi", ".wmv", ".mp3", ".m4a", ".wav", ".wma")


# ---------------------------------------------------------------- lectura segura


def leer_xml(datos: bytes) -> etree._Element:
    if len(datos) > MAX_XML:
        raise NoSePuedeRevisar(tr("El documento contiene una parte demasiado grande."))
    analizador = etree.XMLParser(
        resolve_entities=False, load_dtd=False, no_network=True, huge_tree=False
    )
    try:
        raiz = etree.fromstring(datos, analizador)
    except (etree.XMLSyntaxError, ValueError) as error:
        raise NoSePuedeRevisar(tr("El documento está dañado y no se puede leer.")) from error
    if raiz.getroottree().docinfo.doctype:
        raise NoSePuedeRevisar(
            tr("El documento contiene definiciones XML que Office no usa. No lo abras.")
        )
    return raiz


def escribir_xml(raiz: etree._Element) -> bytes:
    return etree.tostring(raiz, xml_declaration=True, encoding="UTF-8", standalone=True)


def _destino(rel: etree._Element, carpeta: str) -> str:
    destino = rel.get("Target", "")
    ruta = destino if destino.startswith("/") else f"{carpeta}/{destino}"
    return posixpath.normpath(ruta.lstrip("/"))


@dataclass
class Paquete:
    partes: dict[str, bytes]
    arboles: dict[str, etree._Element] = field(default_factory=dict)
    _tipos: tuple[dict, dict] | None = None

    @classmethod
    def abrir(cls, datos: bytes) -> Paquete:
        if datos.startswith(b"\xd0\xcf\x11\xe0"):
            raise NoSePuedeRevisar(
                tr(
                    "Es un documento antiguo (.doc, .xls o .ppt) o está protegido con contraseña. "
                    "Guárdalo desde Office como .docx, .xlsx o .pptx, sin contraseña, y vuelve a "
                    "intentarlo."
                )
            )
        partes: dict[str, bytes] = {}
        total, vistos = 0, set()
        try:
            with zipfile.ZipFile(io.BytesIO(datos)) as archivo:
                entradas = archivo.infolist()
                if len(entradas) > MAX_ENTRADAS:
                    raise NoSePuedeRevisar(tr("El documento contiene demasiadas partes."))
                for entrada in entradas:
                    if entrada.is_dir():
                        continue
                    if entrada.flag_bits & 1:
                        raise NoSePuedeRevisar(tr("El documento está cifrado."))
                    nombre = entrada.filename
                    if nombre.lower() in vistos or ".." in nombre.split("/"):
                        raise NoSePuedeRevisar(tr("El documento tiene una estructura sospechosa."))
                    vistos.add(nombre.lower())
                    # Se mide lo que sale de verdad, no lo que declara el archivo.
                    with archivo.open(entrada) as flujo:
                        contenido = flujo.read(MAX_DESCOMPRIMIDO - total + 1)
                    total += len(contenido)
                    if total > MAX_DESCOMPRIMIDO:
                        raise NoSePuedeRevisar(
                            tr("El documento ocupa demasiado al descomprimirlo.")
                        )
                    partes[nombre] = contenido
        except NoSePuedeRevisar:
            raise
        except Exception as error:
            raise NoSePuedeRevisar(tr("El documento está dañado y no se puede leer.")) from error
        paquete = cls(partes)
        if "[Content_Types].xml" not in partes:
            raise NoSePuedeRevisar(tr("Este archivo comprimido no es un documento de Office."))
        return paquete

    def arbol(self, nombre: str) -> etree._Element:
        if nombre not in self.partes:
            raise NoSePuedeRevisar(tr("El documento está dañado: le falta una parte."))
        if nombre not in self.arboles:
            self.arboles[nombre] = leer_xml(self.partes[nombre])
        return self.arboles[nombre]

    def tipo(self, nombre: str) -> str:
        """Tipo declarado. Las partes se buscan así y no por su nombre, que puede variar."""
        if self._tipos is None:
            propios, extensiones = {}, {}
            for nodo in self.arbol("[Content_Types].xml"):
                if isinstance(nodo.tag, str):
                    valor = nodo.get("ContentType", "")
                    if parte := nodo.get("PartName"):
                        propios.setdefault(parte.lstrip("/").lower(), valor)
                    elif extension := nodo.get("Extension"):
                        extensiones[extension.lower()] = valor
            self._tipos = propios, extensiones
        propios, extensiones = self._tipos
        nombre = nombre.lower()
        return propios.get(nombre) or extensiones.get(nombre.rpartition(".")[2], "")

    def con_tipo(self, *finales: str) -> list[str]:
        return [n for n in sorted(self.partes) if self.tipo(n).endswith(finales)]

    def relaciones(self, nombre: str) -> dict[str, tuple[str, str]]:
        """Relaciones internas de una parte: identificador -> (tipo, parte de destino)."""
        carpeta, base = posixpath.split(nombre)
        rels = f"{carpeta}/_rels/{base}.rels".lstrip("/")
        if rels not in self.partes:
            return {}
        return {
            rel.get("Id", ""): (rel.get("Type", "").rpartition("/")[2], _destino(rel, carpeta))
            for rel in self.arbol(rels).iter(f"{{{REL}}}Relationship")
            if rel.get("TargetMode") != "External"
        }

    def podar(self) -> None:
        """Elimina las partes a las que ya no llega ninguna relación."""
        vivas, pendientes = {"[Content_Types].xml"}, [""]
        while pendientes:
            nombre = pendientes.pop()
            carpeta, base = posixpath.split(nombre)
            vivas.add(f"{carpeta}/_rels/{base}.rels".lstrip("/"))
            for _, destino in self.relaciones(nombre).values():
                if destino in self.partes and destino not in vivas:
                    vivas.add(destino)
                    pendientes.append(destino)
        for nombre in [n for n in self.partes if n not in vivas]:
            self.quitar_parte(nombre)

    def quitar_parte(self, nombre: str) -> None:
        """Elimina una parte y todas las referencias a ella."""
        self.partes.pop(nombre, None)
        self.arboles.pop(nombre, None)
        carpeta, base = posixpath.split(nombre)
        propias = f"{carpeta}/_rels/{base}.rels".lstrip("/")
        self.partes.pop(propias, None)
        self.arboles.pop(propias, None)
        for rels in [n for n in self.partes if n.endswith(".rels")]:
            raiz = self.arbol(rels)
            origen = posixpath.dirname(posixpath.dirname(rels))
            for rel in list(raiz):
                if not isinstance(rel.tag, str) or rel.get("TargetMode") == "External":
                    continue
                if _destino(rel, origen) == nombre:
                    raiz.remove(rel)
        tipos = self.arbol("[Content_Types].xml")
        for tipo in tipos.findall(f"{{{TIPOS}}}Override"):
            if tipo.get("PartName", "").lstrip("/") == nombre:
                tipos.remove(tipo)
        self._tipos = None

    def guardar(self) -> bytes:
        for nombre, raiz in self.arboles.items():
            self.partes[nombre] = escribir_xml(raiz)
        salida = io.BytesIO()
        orden = sorted(self.partes, key=lambda n: (n != "[Content_Types].xml", n != "_rels/.rels"))
        with zipfile.ZipFile(salida, "w", zipfile.ZIP_DEFLATED) as archivo:
            for nombre in orden:
                # Fecha fija: las del original también dicen cuándo se trabajó en él.
                entrada = zipfile.ZipInfo(nombre, (1980, 1, 1, 0, 0, 0))
                entrada.compress_type = zipfile.ZIP_DEFLATED
                archivo.writestr(entrada, self.partes[nombre])
        return salida.getvalue()


def familia(paquete: Paquete) -> str | None:
    for nombre, tipos in PRINCIPALES.items():
        if len(paquete.con_tipo(*tipos)) == 1:
            return nombre
    return None


def principal(paquete: Paquete, programa: str) -> str:
    """Nombre de la parte principal, tras comprobar que el formato es el esperado."""
    partes = paquete.con_tipo(*PRINCIPALES[programa])
    nombre = PROGRAMAS[programa]
    if len(partes) != 1:
        raise NoSePuedeRevisar(tr("No es un documento de {0} compatible.", nombre))
    espacio = etree.QName(paquete.arbol(partes[0])).namespace or ""
    if espacio.startswith("http://purl.oclc.org/ooxml/"):
        raise NoSePuedeRevisar(
            tr(
                "El documento usa el formato Open XML estricto. Guárdalo en {0} con el formato "
                "normal y vuelve a intentarlo.",
                nombre,
            )
        )
    if not espacio.startswith("http://schemas.openxmlformats.org/"):
        raise NoSePuedeRevisar(tr("No es un documento de {0} compatible.", nombre))
    return partes[0]


def eliminar(nodo: etree._Element) -> None:
    padre = nodo.getparent()
    if padre is not None:
        padre.remove(nodo)


# ---------------------------------------------------------------- análisis común


_PROPIEDADES = {
    "creator": pendiente("Autor"),
    "lastModifiedBy": pendiente("Última persona que lo guardó"),
    "title": pendiente("Título interno"),
    "subject": pendiente("Asunto"),
    "description": pendiente("Comentarios de la ficha"),
    "keywords": pendiente("Palabras clave"),
    "category": pendiente("Categoría"),
    "contentStatus": pendiente("Estado"),
    "Company": pendiente("Empresa"),
    "Manager": pendiente("Responsable"),
    "HyperlinkBase": pendiente("Ruta base"),
}
_ACTIVIDAD = {
    "created": pendiente("Creado"),
    "modified": pendiente("Modificado"),
    "lastPrinted": pendiente("Impreso"),
    "revision": pendiente("Veces guardado"),
    "TotalTime": pendiente("Minutos de edición"),
    "Template": pendiente("Plantilla"),
}


def _valores(paquete: Paquete, nombres: dict[str, str]) -> list[str]:
    salida = []
    for parte in paquete.con_tipo("core-properties+xml", "extended-properties+xml"):
        for nodo in paquete.arbol(parte):
            if not isinstance(nodo.tag, str):
                continue
            etiqueta = nombres.get(etree.QName(nodo).localname)
            valor = (nodo.text or "").strip()
            if fecha := re.fullmatch(r"(\d{4})-(\d\d)-(\d\d)T(\d\d:\d\d).*", valor):
                ano, mes, dia, hora = fecha.groups()
                valor = tr("{0}/{1}/{2} {3}", dia, mes, ano, hora)
            if etiqueta and valor and valor not in ("0", "Normal.dotm", "Normal"):
                salida.append(tr("{0}: {1}", tr(etiqueta), valor))
    return salida


def _imagenes_con_datos(paquete: Paquete):
    for nombre in sorted(paquete.partes):
        if _MEDIOS.match(nombre) and imagenes.detectar(paquete.partes[nombre]):
            try:
                _, hallazgos = imagenes.analizar_bytes(paquete.partes[nombre])
            except NoSePuedeRevisar:
                yield nombre, None
                continue
            if hallazgos:
                yield nombre, hallazgos


def _rutas_locales(paquete: Paquete):
    """Relaciones externas que apuntan a carpetas del ordenador o de la red interna."""
    for rels in sorted(n for n in paquete.partes if n.endswith(".rels")):
        if "/externalLinks/" in rels:
            continue  # Excel los trata aparte
        for rel in paquete.arbol(rels).iter(f"{{{REL}}}Relationship"):
            if rel.get("TargetMode") == "External" and _RUTA_LOCAL.match(rel.get("Target", "")):
                yield rels, rel, rel.get("Type", "").endswith("/attachedTemplate")


def _recortadas(paquete: Paquete) -> int:
    """Imágenes recortadas en más de un 2 % por algún lado."""
    total = 0
    for nombre, datos in paquete.partes.items():
        if nombre.endswith(".xml") and b"srcRect" in datos:
            for recorte in paquete.arbol(nombre).iter(f"{{{DIBUJO}}}srcRect"):
                lados = [recorte.get(lado, "0") for lado in "ltrb"]
                total += any(v.isdigit() and int(v) > 2000 for v in lados)
    return total


def analizar_comun(paquete: Paquete, programa: str):
    """Devuelve hallazgos, lo que queda sin revisar y advertencias."""
    hallazgos: list[Hallazgo] = []
    sin_revisar: list[str] = []
    advertencias: list[str] = []
    nombre = PROGRAMAS[programa]

    def anotar(clave, titulo, explicacion, gravedad, arreglo, pruebas):
        hallazgos.append(
            Hallazgo.crear(f"{programa}.{clave}", titulo, explicacion, gravedad, arreglo, pruebas)
        )

    personas = _valores(paquete, _PROPIEDADES)
    for parte in paquete.con_tipo("custom-properties+xml"):
        for propiedad in paquete.arbol(parte):
            if isinstance(propiedad.tag, str):
                valor = "".join(propiedad.itertext()).strip()
                titulo = propiedad.get("name") or tr("Propiedad")
                personas.append(tr("{0}: {1}", titulo, valor))
    if personas:
        anotar(
            "autor",
            tr("Tu nombre y otros datos de la ficha"),
            tr("{0} los guarda solo. Se ven en las propiedades del archivo.", nombre),
            Gravedad.MEDIA,
            Arreglo.AUTOMATICO,
            personas,
        )
    actividad = _valores(paquete, _ACTIVIDAD)
    if actividad:
        anotar(
            "actividad",
            tr("Fechas y tiempo de trabajo"),
            tr("Cuándo se creó, cuántas veces se guardó y cuánto se tardó."),
            Gravedad.BAJA,
            Arreglo.AUTOMATICO,
            actividad,
        )

    con_datos, con_gps, ilegibles = 0, [], 0
    for _, encontrados in _imagenes_con_datos(paquete):
        if encontrados is None:
            ilegibles += 1
            continue
        con_datos += 1
        con_gps += [p for h in encontrados if h.clave == "imagen.gps" for p in h.pruebas]
    if con_datos:
        anotar(
            "imagenes",
            tr("Imágenes del documento con ubicación") if con_gps else tr("Datos en las imágenes"),
            tr("Las imágenes pegadas conservan sus datos ocultos dentro del documento."),
            Gravedad.ALTA if con_gps else Gravedad.BAJA,
            Arreglo.AUTOMATICO,
            con_gps or [tr("Imágenes afectadas: {0}", con_datos)],
        )
    recortadas = _recortadas(paquete)
    if recortadas:
        anotar(
            "recortes",
            tr("Imágenes recortadas que se pueden recuperar"),
            tr(
                "Lo que recortaste sigue dentro del archivo: basta con restablecer la imagen. En "
                "{0}: Formato de imagen, Comprimir imágenes, Eliminar áreas recortadas.",
                nombre,
            ),
            Gravedad.MEDIA,
            Arreglo.AVISO,
            [tr("Imágenes recortadas: {0}", recortadas)],
        )
    if ilegibles:
        sin_revisar.append(tr("Alguna imagen del documento está dañada y no se ha podido revisar."))
    medios = [n for n in paquete.partes if _MEDIOS.match(n)]
    if any(n.lower().endswith(_VIDEO) for n in medios):
        sin_revisar.append(tr("Los vídeos y audios no se revisan por dentro."))
    if any(
        not n.lower().endswith(_VIDEO) and not imagenes.detectar(paquete.partes[n]) for n in medios
    ):
        sin_revisar.append(
            tr("Hay imágenes en un formato que no se revisa por dentro (por ejemplo, EMF o GIF).")
        )

    rutas = list(_rutas_locales(paquete))
    plantillas = [rel.get("Target") for _, rel, plantilla in rutas if plantilla]
    if plantillas:
        anotar(
            "plantilla",
            tr("Carpeta de tu ordenador"),
            tr("Apunta a la plantilla que usaste y puede incluir tu nombre de usuario."),
            Gravedad.BAJA,
            Arreglo.AUTOMATICO,
            plantillas,
        )
    enlaces = [rel.get("Target") for _, rel, plantilla in rutas if not plantilla]
    if enlaces:
        anotar(
            "enlaces",
            tr("Enlaces a carpetas de tu ordenador o tu red"),
            tr(
                "No le funcionarán a quien lo reciba y muestran cómo se llaman tus carpetas. "
                "Quítalos en {0}.",
                nombre,
            ),
            Gravedad.MEDIA,
            Arreglo.AVISO,
            enlaces,
        )
    incrustados = [n.split("/")[-1] for n in sorted(paquete.partes) if _INCRUSTADO.fullmatch(n)]
    if incrustados:
        anotar(
            "incrustados",
            tr("Archivos dentro del documento"),
            tr(
                "Un gráfico o una tabla pegados pueden llevar dentro la hoja de Excel completa. "
                "En {0}, sustitúyelos por una imagen si no quieres enviarla.",
                nombre,
            ),
            Gravedad.MEDIA,
            Arreglo.AVISO,
            incrustados,
        )
        sin_revisar.append(tr("No se ha mirado dentro de los archivos incrustados."))
    if any("/diagrams/" in n or "/charts/" in n for n in paquete.partes):
        sin_revisar.append(tr("No se busca texto dentro de los gráficos y esquemas."))
    propios = [
        n
        for n in sorted(paquete.partes)
        if re.fullmatch(r"customXml/item\d+\.xml", n)
        and b"schemas.openxmlformats.org/officeDocument/2006/bibliography" not in paquete.partes[n]
    ]
    if propios:
        anotar(
            "datosxml",
            tr("Datos añadidos por otro programa"),
            tr(
                "Suelen venir de plantillas de empresa o gestores de documentos. En {0}: "
                "Archivo, Información, Inspeccionar documento.",
                nombre,
            ),
            Gravedad.BAJA,
            Arreglo.AVISO,
            [
                " ".join(paquete.arbol(n).itertext()).strip()
                or etree.QName(paquete.arbol(n)).localname
                for n in propios
            ],
        )
    if any(n.startswith("_xmlsignatures/") for n in paquete.partes):
        advertencias.append(tr("El documento está firmado. La copia limpia perderá la firma."))
    return hallazgos, sin_revisar, advertencias


def impresoras(paquete: Paquete) -> list[str]:
    return [n for n in sorted(paquete.partes) if "/printerSettings/" in n and n.endswith(".bin")]


# ---------------------------------------------------------------- limpieza común


def limpiar_comun(paquete: Paquete) -> None:
    for nombre in paquete.con_tipo("core-properties+xml"):
        paquete.arboles[nombre] = etree.Element(f"{{{CP}}}coreProperties", nsmap={"cp": CP})
    for nombre in paquete.con_tipo("extended-properties+xml"):
        paquete.arboles[nombre] = etree.Element(f"{{{EP}}}Properties", nsmap={None: EP})
    miniaturas = [n for n in paquete.partes if n.startswith("docProps/thumbnail")]
    for nombre in paquete.con_tipo("custom-properties+xml") + miniaturas:
        paquete.quitar_parte(nombre)
    for nombre, encontrados in _imagenes_con_datos(paquete):
        if encontrados:
            paquete.partes[nombre] = imagenes.limpiar_bytes(paquete.partes[nombre])
    for nombre in [n for n in paquete.partes if n.startswith("_xmlsignatures/")]:
        paquete.quitar_parte(nombre)
    for nombre in impresoras(paquete):
        paquete.quitar_parte(nombre)
        # La hoja se refería a la impresora por su identificador.
        for hoja in paquete.con_tipo("worksheet+xml", "chartsheet+xml"):
            validos = paquete.relaciones(hoja)
            for ajuste in paquete.arbol(hoja).iter("{*}pageSetup"):
                if ajuste.get(f"{{{R}}}id") and ajuste.get(f"{{{R}}}id") not in validos:
                    del ajuste.attrib[f"{{{R}}}id"]


def quitar_plantilla(paquete: Paquete) -> bool:
    plantillas = [rel for _, rel, plantilla in _rutas_locales(paquete) if plantilla]
    for rel in plantillas:
        eliminar(rel)
    return bool(plantillas)

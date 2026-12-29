"""Documentos de Word (.docx)."""

from __future__ import annotations

import re

from lxml import etree

from ..idioma import tr
from .modelo import Analisis, Arreglo, Gravedad, Hallazgo, Vista
from .ooxml import (
    PRINCIPALES,
    Paquete,
    analizar_comun,
    eliminar,
    limpiar_comun,
    principal,
    quitar_plantilla,
)

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W14 = "http://schemas.microsoft.com/office/word/2010/wordml"
W15 = "http://schemas.microsoft.com/office/word/2012/wordml"

_CONTENIDO = (*PRINCIPALES["word"], "header+xml", "footer+xml", "footnotes+xml", "endnotes+xml")
_COMENTARIOS = re.compile(r"comments(?:Extended|Ids|Extensible)?\+xml$")


def w(nombre: str) -> str:
    return f"{{{W}}}{nombre}"


_QUITAR_CON_CONTENIDO = {w(n) for n in ("del", "moveFrom")}
_DESENVOLVER = {w(n) for n in ("ins", "moveTo")}
_CAMBIO_FORMATO = {
    w(n)
    for n in (
        "rPrChange", "pPrChange", "sectPrChange", "tblPrChange", "tblGridChange", "trPrChange",
        "tcPrChange", "tblPrExChange", "numberingChange",
    )
}  # fmt: skip
_MARCAS_RANGO = {
    w(n)
    for n in (
        "moveFromRangeStart", "moveFromRangeEnd", "moveToRangeStart", "moveToRangeEnd",
        "customXmlInsRangeStart", "customXmlInsRangeEnd", "customXmlDelRangeStart",
        "customXmlDelRangeEnd", "customXmlMoveFromRangeStart", "customXmlMoveFromRangeEnd",
        "customXmlMoveToRangeStart", "customXmlMoveToRangeEnd",
    )
}  # fmt: skip
_CELDA = {w(n) for n in ("cellIns", "cellDel", "cellMerge")}
_CAMBIOS = _QUITAR_CON_CONTENIDO | _DESENVOLVER | _CAMBIO_FORMATO | _CELDA
_ANCLAS = {w(n) for n in ("commentRangeStart", "commentRangeEnd", "commentReference")}


def _abrir(datos: bytes) -> Paquete:
    paquete = Paquete.abrir(datos)
    principal(paquete, "word")
    return paquete


def _contenidos(paquete: Paquete) -> list[tuple[str, etree._Element]]:
    return [(n, paquete.arbol(n)) for n in paquete.con_tipo(*_CONTENIDO)]


# ---------------------------------------------------------------- utilidades XML


def _texto_de(nodo: etree._Element, borrado: bool = False) -> str:
    trozos = []
    for hijo in nodo.iter(w("t"), w("tab"), w("br"), w("p"), *([w("delText")] if borrado else [])):
        if hijo.tag in (w("t"), w("delText")):
            trozos.append(hijo.text or "")
        else:
            trozos.append(" ")
    return "".join(trozos).strip()


def _texto_visible(raiz: etree._Element) -> str:
    return "\n".join(
        "".join(
            (t.text or "") if t.tag == w("t") else " " for t in p.iter(w("t"), w("tab"), w("br"))
        )
        for p in raiz.iter(w("p"))
    )


def _activo(elemento: etree._Element | None) -> bool | None:
    if elemento is None:
        return None
    return elemento.get(w("val"), "true").lower() not in ("0", "false", "off", "none")


def _desenvolver(nodo: etree._Element) -> None:
    padre = nodo.getparent()
    if padre is None:
        return
    posicion = padre.index(nodo)
    for hijo in list(nodo):
        padre.insert(posicion, hijo)
        posicion += 1
    padre.remove(nodo)


# ---------------------------------------------------------------- texto oculto


def _estilos_ocultos(paquete: Paquete) -> dict[str, bool]:
    propios, bases = {}, {}
    hojas = [paquete.arbol(n) for n in paquete.con_tipo("wordprocessingml.styles+xml")]
    for estilo in (e for hoja in hojas for e in hoja.iter(w("style"))):
        clave = estilo.get(w("styleId"), "")
        propios[clave] = _activo(estilo.find(f"{w('rPr')}/{w('vanish')}"))
        base = estilo.find(w("basedOn"))
        bases[clave] = base.get(w("val"), "") if base is not None else ""
    resultado = {}
    for clave in propios:
        actual, vistos = clave, set()
        while actual in propios and actual not in vistos:
            vistos.add(actual)
            if propios[actual] is not None:
                resultado[clave] = bool(propios[actual])
                break
            actual = bases[actual]
    return resultado


def _tramos_ocultos(raiz: etree._Element, estilos: dict[str, bool]):
    for tramo in raiz.iter(w("r")):
        if tramo.find(w("t")) is None:
            continue
        propio = _activo(tramo.find(f"{w('rPr')}/{w('vanish')}"))
        if propio is None:
            estilo = tramo.find(f"{w('rPr')}/{w('rStyle')}")
            if estilo is not None:
                propio = estilos.get(estilo.get(w("val"), ""))
        if propio is None:
            parrafo = next(tramo.iterancestors(w("p")), None)
            if parrafo is not None:
                estilo = parrafo.find(f"{w('pPr')}/{w('pStyle')}")
                if estilo is not None:
                    propio = estilos.get(estilo.get(w("val"), ""))
        if propio:
            yield tramo


# ---------------------------------------------------------------- análisis


def _marcas_de_edicion(paquete: Paquete) -> bool:
    for nombre, raiz in _partes_word(paquete):
        for nodo in raiz.iter():
            if isinstance(nodo.tag, str) and any(a.startswith(f"{{{W}}}rsid") for a in nodo.attrib):
                return True
        if paquete.tipo(nombre).endswith("settings+xml") and any(
            raiz.find(e) is not None for e in (w("rsids"), f"{{{W14}}}docId", f"{{{W15}}}docId")
        ):
            return True
    return False


def _partes_word(paquete: Paquete):
    for nombre in sorted(paquete.partes):
        if re.fullmatch(r"word/[^/]+\.xml", nombre):
            yield nombre, paquete.arbol(nombre)


def analizar(datos: bytes) -> Analisis:
    paquete = _abrir(datos)
    hallazgos, sin_revisar, advertencias = analizar_comun(paquete, "word")

    comentarios = []
    for parte in paquete.con_tipo("comments+xml"):
        for c in paquete.arbol(parte).iter(w("comment")):
            autor = c.get(w("author")) or tr("Alguien")
            comentarios.append(tr("{0}: {1}", autor, _texto_de(c) or tr("(vacío)")))
    if comentarios:
        hallazgos.append(
            Hallazgo.crear(
                "word.comentarios",
                tr("Comentarios internos") if len(comentarios) > 1 else tr("Un comentario interno"),
                tr(
                    "Quien reciba el documento podrá leerlo todo, también el nombre de quien lo "
                    "escribió."
                ),
                Gravedad.ALTA,
                Arreglo.DECIDIR,
                comentarios,
                accion=tr("Quitar los comentarios"),
            )
        )

    borrado, insertado, formato = [], [], 0
    for _, raiz in _contenidos(paquete):
        for nodo in raiz.iter(*_CAMBIOS):
            if nodo.tag in _QUITAR_CON_CONTENIDO:
                if texto := _texto_de(nodo, borrado=True):
                    borrado.append(tr("Borrado: {0}", texto))
                else:
                    formato += 1
            elif nodo.tag in _DESENVOLVER:
                if texto := _texto_de(nodo):
                    insertado.append(tr("Añadido: {0}", texto))
                else:
                    formato += 1
            else:
                formato += 1
    if borrado or insertado or formato:
        hallazgos.append(
            Hallazgo.crear(
                "word.cambios",
                tr("Cambios que aún se pueden ver"),
                tr(
                    "El documento guarda lo que se borró y se añadió, y quién lo hizo. Si los "
                    "aceptas, la copia queda con el texto definitivo."
                )
                if borrado
                else tr(
                    "El documento guarda qué se añadió o se cambió de formato, y quién lo hizo."
                ),
                Gravedad.ALTA if borrado else Gravedad.MEDIA,
                Arreglo.DECIDIR,
                borrado + insertado or [tr("Cambios de formato")],
                accion=tr("Aceptar todos los cambios"),
            )
        )

    estilos = _estilos_ocultos(paquete)
    ocultos = [
        _texto_de(tramo)
        for _, raiz in _contenidos(paquete)
        for tramo in _tramos_ocultos(raiz, estilos)
    ]
    ocultos = [t for t in ocultos if t]
    if ocultos:
        hallazgos.append(
            Hallazgo.crear(
                "word.oculto",
                tr("Texto oculto"),
                tr("No se ve al leer el documento, pero basta un botón de Word para mostrarlo."),
                Gravedad.ALTA,
                Arreglo.DECIDIR,
                ocultos,
                accion=tr("Quitar el texto oculto"),
            )
        )

    tecnico = []
    if any(n.startswith("docProps/thumbnail") for n in paquete.partes):
        tecnico.append(tr("Miniatura de la primera página"))
    if paquete.con_tipo("people+xml"):
        tecnico.append(tr("Lista de personas que lo editaron"))
    if _marcas_de_edicion(paquete):
        tecnico.append(tr("Marcas que permiten relacionar versiones del documento"))
    if tecnico:
        hallazgos.append(
            Hallazgo.crear(
                "word.tecnico",
                tr("Rastros técnicos de edición"),
                tr("No hacen falta para leer el documento."),
                Gravedad.BAJA,
                Arreglo.AUTOMATICO,
                tecnico,
            )
        )

    textos = [(_lugar(paquete.tipo(n)), _texto_visible(raiz)) for n, raiz in _contenidos(paquete)]
    textos += [(tr("Comentario"), c) for c in comentarios]
    return Analisis(tr("Documento de Word"), hallazgos, sin_revisar, advertencias, textos=textos)


def _lugar(tipo: str) -> str:
    nombres = {"header": tr("Cabecera"), "footer": tr("Pie"), "footnotes": tr("Nota al pie")}
    nombres["endnotes"] = tr("Nota al final")
    return next((n for clave, n in nombres.items() if f".{clave}+" in tipo), "")


# ---------------------------------------------------------------- limpieza


def _aceptar_cambios(raiz: etree._Element) -> None:
    for fila in list(raiz.iter(w("tr"))):
        if fila.find(f"{w('trPr')}/{w('del')}") is not None:
            eliminar(fila)
    for celda in list(raiz.iter(w("tc"))):
        if celda.find(f"{w('tcPr')}/{w('cellDel')}") is not None:
            eliminar(celda)
    unidos = []
    for parrafo in raiz.iter(w("p")):
        marca = parrafo.find(f"{w('pPr')}/{w('rPr')}")
        if marca is not None and any(marca.find(e) is not None for e in _QUITAR_CON_CONTENIDO):
            unidos.append(parrafo)
    # Dentro de rPr y trPr, w:del y w:ins son marcas vacías: se quitan igual que las demás.
    for nodo in list(raiz.iter(*_QUITAR_CON_CONTENIDO)):
        eliminar(nodo)
    for nodo in list(raiz.iter(*_DESENVOLVER)):
        _desenvolver(nodo)
    for nodo in list(raiz.iter(*(_CAMBIO_FORMATO | _MARCAS_RANGO | _CELDA))):
        eliminar(nodo)
    # Un salto de párrafo borrado une su contenido con el párrafo siguiente.
    for parrafo in reversed(unidos):
        siguiente = parrafo.getnext()
        contenido = [h for h in parrafo if h.tag != w("pPr")]
        if siguiente is not None and siguiente.tag == w("p"):
            posicion = 1 if siguiente.find(w("pPr")) is not None else 0
            for hijo in reversed(contenido):
                siguiente.insert(posicion, hijo)
            eliminar(parrafo)
        elif not contenido and siguiente is not None and siguiente.tag == w("tbl"):
            eliminar(parrafo)
    for tabla in list(raiz.iter(w("tbl"))):
        if tabla.find(w("tr")) is None and not list(tabla.iter(w("tr"))):
            eliminar(tabla)
    # Word exige que cada celda acabe en un párrafo.
    for celda in raiz.iter(w("tc")):
        hijos = [h for h in celda if h.tag != w("tcPr")]
        if not hijos or hijos[-1].tag == w("tbl"):
            etree.SubElement(celda, w("p"))


def _quitar_comentarios(paquete: Paquete) -> None:
    for _, raiz in _contenidos(paquete):
        for nodo in list(raiz.iter(*_ANCLAS)):
            tramo = nodo.getparent()
            eliminar(nodo)
            if tramo is not None and tramo.tag == w("r") and all(h.tag == w("rPr") for h in tramo):
                eliminar(tramo)
    for nombre in [n for n in paquete.partes if _COMENTARIOS.search(paquete.tipo(n))]:
        paquete.quitar_parte(nombre)


def _quitar_rastros(paquete: Paquete) -> None:
    for nombre in paquete.con_tipo("people+xml"):
        paquete.quitar_parte(nombre)
    for nombre, raiz in _partes_word(paquete):
        for nodo in raiz.iter():
            if isinstance(nodo.tag, str):
                for atributo in list(nodo.attrib):
                    if atributo.startswith(f"{{{W}}}rsid"):
                        del nodo.attrib[atributo]
        if paquete.tipo(nombre).endswith("settings+xml"):
            for etiqueta in (w("rsids"), f"{{{W14}}}docId", f"{{{W15}}}docId"):
                for nodo in raiz.findall(etiqueta):
                    raiz.remove(nodo)


def limpiar_bytes(datos: bytes, claves: set[str]) -> bytes:
    paquete = _abrir(datos)
    limpiar_comun(paquete)
    _quitar_rastros(paquete)
    if quitar_plantilla(paquete):
        for ajustes in paquete.con_tipo("wordprocessingml.settings+xml"):
            for nodo in paquete.arbol(ajustes).findall(w("attachedTemplate")):
                eliminar(nodo)
    if "word.cambios" in claves:
        for _, raiz in _contenidos(paquete):
            _aceptar_cambios(raiz)
    if "word.comentarios" in claves:
        _quitar_comentarios(paquete)
    if "word.oculto" in claves:
        estilos = _estilos_ocultos(paquete)
        for _, raiz in _contenidos(paquete):
            for tramo in list(_tramos_ocultos(raiz, estilos)):
                for texto in list(tramo.iter(w("t"), w("delText"))):
                    eliminar(texto)
    return paquete.guardar()


def contenido(datos: bytes, claves: set[str]) -> str:
    """Texto que se lee en el documento. Sirve para comprobar que la limpieza no lo altera."""
    if claves & {"word.cambios", "word.oculto"}:
        return ""  # se ha pedido cambiar el texto: no tiene por qué coincidir
    return "\n".join(_texto_visible(raiz) for _, raiz in _contenidos(_abrir(datos)))


MAX_LETRAS_VISTA = 30_000
_MC_REPUESTO = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"
_TITULO = re.compile(r"(?:heading|t[ií]tulo|ttulo|title|subtitle)", re.I)


def vista(datos: bytes, _pagina: int = 0) -> Vista:
    """Texto del documento con lo borrado, añadido, oculto y comentado en su sitio."""
    paquete = _abrir(datos)
    raiz = paquete.arbol(principal(paquete, "word"))
    ocultos = set(_tramos_ocultos(raiz, _estilos_ocultos(paquete)))
    comentados: set[str] = set()
    parrafos, letras, cortado = [], 0, False
    etiquetas = [
        w(n)
        for n in ("t", "delText", "tab", "br", "drawing", "commentRangeStart", "commentRangeEnd")
    ]
    for parrafo in raiz.iter(w("p")):
        if next(parrafo.iterancestors(_MC_REPUESTO), None) is not None:
            continue
        segmentos: list[tuple[str, str]] = []
        for nodo in parrafo.iter(*etiquetas):
            if nodo.tag == w("commentRangeStart"):
                comentados.add(nodo.get(w("id"), ""))
                continue
            if nodo.tag == w("commentRangeEnd"):
                comentados.discard(nodo.get(w("id"), ""))
                continue
            antepasados = list(nodo.iterancestors())
            if next(a for a in antepasados if a.tag == w("p")) is not parrafo:
                continue  # texto de un cuadro: sale en su propio párrafo
            tipos = {a.tag for a in antepasados[: antepasados.index(parrafo)]}
            if nodo.tag == w("tab") and w("r") not in tipos:
                continue  # definición de tabulador, no contenido
            if nodo.tag == w("drawing"):
                texto = tr("[Imagen]")
            elif nodo.tag in (w("t"), w("delText")):
                texto = nodo.text or ""
            else:
                texto = " "
            if tipos & _QUITAR_CON_CONTENIDO:
                clase = "borrado"
            elif tipos & _DESENVOLVER:
                clase = "anadido"
            elif any(a in ocultos for a in antepasados):
                clase = "oculto"
            elif nodo.tag == w("drawing"):
                clase = "imagen"
            else:
                clase = "comentado" if comentados else ""
            texto = "".join(c if c.isprintable() else " " for c in texto)
            if segmentos and segmentos[-1][1] == clase:
                segmentos[-1] = (segmentos[-1][0] + texto, clase)
            elif texto:
                segmentos.append((texto, clase))
            letras += len(texto)
        if segmentos:
            estilo = parrafo.find(f"{w('pPr')}/{w('pStyle')}")
            titulo = estilo is not None and bool(_TITULO.match(estilo.get(w("val"), "")))
            parrafos.append((titulo, segmentos))
        if letras > MAX_LETRAS_VISTA:
            cortado = True
            break
    return Vista(parrafos=parrafos, cortado=cortado)

"""Presentaciones de PowerPoint (.pptx)."""

from __future__ import annotations

from dataclasses import dataclass

from lxml import etree

from ..idioma import tr
from .modelo import Analisis, Arreglo, Gravedad, Hallazgo, NoSePuedeRevisar, Vista
from .ooxml import (
    DIBUJO,
    Paquete,
    R,
    analizar_comun,
    eliminar,
    impresoras,
    limpiar_comun,
    principal,
    quitar_plantilla,
)

P = "http://schemas.openxmlformats.org/presentationml/2006/main"
_COMENTARIOS = (
    "presentationml.comments+xml",
    "presentationml.commentAuthors+xml",
    "ms-powerpoint.comments+xml",
    "ms-powerpoint.authors+xml",
)


def p(nombre: str) -> str:
    return f"{{{P}}}{nombre}"


def a(nombre: str) -> str:
    return f"{{{DIBUJO}}}{nombre}"


@dataclass(frozen=True)
class Diapositiva:
    parte: str
    oculta: bool
    nodo: etree._Element


# ---------------------------------------------------------------- lectura


def _abrir(datos: bytes) -> tuple[Paquete, str]:
    paquete = Paquete.abrir(datos)
    return paquete, principal(paquete, "powerpoint")


def _diapositivas(paquete: Paquete, presentacion: str) -> list[Diapositiva]:
    relaciones = paquete.relaciones(presentacion)
    lista = []
    for nodo in paquete.arbol(presentacion).iterfind(f"{p('sldIdLst')}/{p('sldId')}"):
        _, parte = relaciones.get(nodo.get(f"{{{R}}}id", ""), ("", ""))
        if parte not in paquete.partes:
            raise NoSePuedeRevisar(tr("La presentación está dañada: falta una diapositiva."))
        oculta = paquete.arbol(parte).get("show", "1").lower() in ("0", "false")
        lista.append(Diapositiva(parte, oculta, nodo))
    return lista


def _parrafos(raiz: etree._Element) -> list[str]:
    textos = []
    for parrafo in raiz.iter(a("p")):
        texto = "".join(
            (n.text or "") if n.tag == a("t") else " " for n in parrafo.iter(a("t"), a("br"))
        )
        if texto.strip():
            textos.append(texto.strip())
    return textos


def _tipo_marcador(forma: etree._Element) -> str:
    marcador = next(forma.iter(p("ph")), None)
    return marcador.get("type", "obj") if marcador is not None else ""


def _notas(paquete: Paquete, parte: str) -> list[str]:
    textos = []
    for tipo, destino in paquete.relaciones(parte).values():
        if tipo == "notesSlide" and destino in paquete.partes:
            for forma in paquete.arbol(destino).iter(p("sp")):
                if _tipo_marcador(forma) not in ("sldNum", "dt", "ftr", "hdr", "sldImg"):
                    textos += _parrafos(forma)
    return textos


def _autores(paquete: Paquete) -> dict[str, str]:
    return {
        n.get("id", ""): n.get("name", "")
        for parte in paquete.con_tipo("commentAuthors+xml", "ms-powerpoint.authors+xml")
        for n in paquete.arbol(parte)
        if isinstance(n.tag, str)
    }


def _comentarios(paquete: Paquete, parte: str, autores: dict[str, str]) -> list[str]:
    encontrados = []
    for _, destino in paquete.relaciones(parte).values():
        if destino not in paquete.partes:
            continue
        tipo = paquete.tipo(destino)
        if tipo.endswith("presentationml.comments+xml"):
            for c in paquete.arbol(destino).iter(p("cm")):
                autor = autores.get(c.get("authorId", "")) or tr("Alguien")
                texto = c.findtext(p("text")) or tr("(vacío)")
                encontrados.append(tr("{0}: {1}", autor, texto))
        elif tipo.endswith("ms-powerpoint.comments+xml"):
            for c in paquete.arbol(destino).iter("{*}cm", "{*}reply"):
                autor = autores.get(c.get("authorId", "")) or tr("Alguien")
                cuerpo = c.find("{*}txBody")
                texto = " ".join(_parrafos(cuerpo)) if cuerpo is not None else ""
                encontrados.append(tr("{0}: {1}", autor, texto or tr("(vacío)")))
    return encontrados


def _fuera_del_borde(paquete: Paquete, presentacion: str, parte: str) -> list[etree._Element]:
    tamano = paquete.arbol(presentacion).find(p("sldSz"))
    if tamano is None:
        return []
    ancho, alto = int(tamano.get("cx", "0")), int(tamano.get("cy", "0"))
    encontrados = []
    for forma in paquete.arbol(parte).iterfind(f"{p('cSld')}/{p('spTree')}/*"):
        origen, medida = next(forma.iter(a("off")), None), next(forma.iter(a("ext")), None)
        if origen is None or medida is None or not medida.get("cx"):
            continue
        x, y = int(origen.get("x", "0")), int(origen.get("y", "0"))
        cx, cy = int(medida.get("cx", "0")), int(medida.get("cy", "0"))
        if x >= ancho or y >= alto or x + cx <= 0 or y + cy <= 0:
            encontrados.append(forma)
    return encontrados


# ---------------------------------------------------------------- análisis


def analizar(datos: bytes) -> Analisis:
    paquete, presentacion = _abrir(datos)
    hallazgos, sin_revisar, advertencias = analizar_comun(paquete, "powerpoint")
    autores = _autores(paquete)
    paginas: set[int] = set()
    notas, ocultas, comentarios, fuera, textos = [], [], [], [], []
    for n, diapositiva in enumerate(_diapositivas(paquete, presentacion)):
        parrafos = _parrafos(paquete.arbol(diapositiva.parte))
        propias = _notas(paquete, diapositiva.parte)
        textos.append((tr("Diapositiva {0}", n + 1), "\n".join(parrafos)))
        textos.append((tr("Notas de la diapositiva {0}", n + 1), "\n".join(propias)))
        grupos = (
            (notas, [" ".join(propias)] if propias else []),
            (ocultas, [" ".join(parrafos) or tr("sin texto")] if diapositiva.oculta else []),
            (comentarios, _comentarios(paquete, diapositiva.parte, autores)),
            (
                fuera,
                [
                    " ".join(_parrafos(forma)) or tr("Imagen u objeto")
                    for forma in _fuera_del_borde(paquete, presentacion, diapositiva.parte)
                ],
            ),
        )
        for lista, encontrados in grupos:
            lista += [tr("Diapositiva {0}. {1}", n + 1, texto) for texto in encontrados]
            if encontrados:
                paginas.add(n)

    for clave, lista, titulo, explicacion, gravedad, arreglo, accion in (
        (
            "notas",
            notas,
            tr("Notas del orador"),
            tr("No salen al proyectar, pero quien reciba el archivo puede leerlas."),
            Gravedad.ALTA,
            Arreglo.DECIDIR,
            tr("Quitar las notas del orador"),
        ),
        (
            "ocultas",
            ocultas,
            tr("Diapositivas ocultas") if len(ocultas) > 1 else tr("Una diapositiva oculta"),
            tr("No aparece al proyectar, pero sigue en el archivo y se ve al abrirlo."),
            Gravedad.ALTA,
            Arreglo.DECIDIR,
            tr("Quitar las diapositivas ocultas"),
        ),
        (
            "comentarios",
            comentarios,
            tr("Comentarios internos") if len(comentarios) > 1 else tr("Un comentario interno"),
            tr("Quien reciba la presentación podrá leerlo todo, también quién lo escribió."),
            Gravedad.ALTA,
            Arreglo.DECIDIR,
            tr("Quitar los comentarios"),
        ),
        (
            "fuera",
            fuera,
            tr("Objetos fuera de la diapositiva"),
            tr(
                "Están aparcados junto al borde. No se proyectan, pero se ven al editar. "
                "Bórralos en PowerPoint si no deben salir."
            ),
            Gravedad.MEDIA,
            Arreglo.AVISO,
            "",
        ),
    ):
        if lista:
            hallazgos.append(
                Hallazgo.crear(
                    f"powerpoint.{clave}", titulo, explicacion, gravedad, arreglo, lista, accion
                )
            )
    tecnico = []
    if any(n.startswith("docProps/thumbnail") for n in paquete.partes):
        tecnico.append(tr("Miniatura de la primera diapositiva"))
    if impresoras(paquete):
        tecnico.append(tr("Nombre y ajustes de tu impresora"))
    if tecnico:
        hallazgos.append(
            Hallazgo.crear(
                "powerpoint.tecnico",
                tr("Rastros técnicos de edición"),
                tr("No hacen falta para ver la presentación."),
                Gravedad.BAJA,
                Arreglo.AUTOMATICO,
                tecnico,
            )
        )
    textos += [(tr("Comentario"), c) for c in comentarios]
    return Analisis(
        tr("Presentación de PowerPoint"),
        hallazgos,
        sin_revisar,
        advertencias,
        sorted(paginas),
        textos,
    )


# ---------------------------------------------------------------- limpieza


def _quitar_ocultas(paquete: Paquete, presentacion: str) -> None:
    lista = _diapositivas(paquete, presentacion)
    fuera = [d for d in lista if d.oculta]
    if len(fuera) == len(lista):
        raise NoSePuedeRevisar(
            tr("Todas las diapositivas están ocultas, así que no se pueden quitar.")
        )
    raiz = paquete.arbol(presentacion)
    identificadores = {d.nodo.get("id") for d in fuera}
    relaciones = {d.nodo.get(f"{{{R}}}id") for d in fuera}
    for diapositiva in fuera:
        eliminar(diapositiva.nodo)
    # Las secciones y las presentaciones personalizadas también las nombran.
    for nodo in list(raiz.iter("{*}sldId", p("sld"))):
        if nodo.get(f"{{{R}}}id") in relaciones or (
            nodo.tag != p("sldId") and nodo.get("id") in identificadores
        ):
            eliminar(nodo)
    for diapositiva in fuera:
        paquete.quitar_parte(diapositiva.parte)
    # Un botón que saltaba a una diapositiva quitada se queda sin acción.
    for parte in paquete.con_tipo("presentationml.slide+xml", "slideLayout+xml", "slideMaster+xml"):
        validas = paquete.relaciones(parte)
        for nodo in list(paquete.arbol(parte).iter(a("hlinkClick"), a("hlinkHover"))):
            if "hlinksldjump" in nodo.get("action", "") and (nodo.get(f"{{{R}}}id") not in validas):
                eliminar(nodo)
    paquete.podar()


def limpiar_bytes(datos: bytes, claves: set[str]) -> bytes:
    paquete, presentacion = _abrir(datos)
    limpiar_comun(paquete)
    quitar_plantilla(paquete)
    if "powerpoint.notas" in claves:
        for parte in paquete.con_tipo("presentationml.notesSlide+xml"):
            paquete.quitar_parte(parte)
    if "powerpoint.comentarios" in claves:
        for parte in paquete.con_tipo(*_COMENTARIOS):
            paquete.quitar_parte(parte)
    if "powerpoint.ocultas" in claves:
        _quitar_ocultas(paquete, presentacion)
    return paquete.guardar()


def contenido(datos: bytes, _claves: set[str]) -> list:
    """Texto de las diapositivas visibles, para comprobar que la limpieza no lo altera."""
    paquete, presentacion = _abrir(datos)
    return [
        _parrafos(paquete.arbol(d.parte))
        for d in _diapositivas(paquete, presentacion)
        if not d.oculta
    ]


# ---------------------------------------------------------------- vista previa


def vista(datos: bytes, pagina: int = 0) -> Vista:
    paquete, presentacion = _abrir(datos)
    lista = _diapositivas(paquete, presentacion)
    if not lista:
        return Vista()
    pagina = max(0, min(pagina, len(lista) - 1))
    diapositiva = lista[pagina]
    fuera = set(_fuera_del_borde(paquete, presentacion, diapositiva.parte))
    parrafos: list[tuple[bool, list[tuple[str, str]]]] = []
    for forma in paquete.arbol(diapositiva.parte).iterfind(f"{p('cSld')}/{p('spTree')}/*"):
        clase = "oculto" if diapositiva.oculta else "fuera" if forma in fuera else ""
        if forma.tag == p("pic"):
            parrafos.append((False, [(tr("[Imagen]"), "imagen")]))
        titulo = forma.tag == p("sp") and _tipo_marcador(forma) in ("title", "ctrTitle")
        parrafos += [(titulo, [(texto, clase)]) for texto in _parrafos(forma)]
    parrafos += [(False, [(texto, "nota")]) for texto in _notas(paquete, diapositiva.parte)]
    parrafos += [
        (False, [(texto, "comentado")])
        for texto in _comentarios(paquete, diapositiva.parte, _autores(paquete))
    ]
    nombre = tr("Diapositiva {0}", pagina + 1) + (" (oculta)" if diapositiva.oculta else "")
    return Vista(
        parrafos=parrafos or [(False, [(tr("Sin texto"), "imagen")])],
        nombre=nombre,
        pagina=pagina,
        total=len(lista),
    )

"""Libros de Excel (.xlsx)."""

from __future__ import annotations

import datetime
import re
from collections.abc import Iterator
from dataclasses import dataclass

from lxml import etree

from ..idioma import actual, enumerar, pendiente, tr
from .modelo import Analisis, Arreglo, Gravedad, Hallazgo, NoSePuedeRevisar, Vista
from .ooxml import (
    Paquete,
    R,
    analizar_comun,
    eliminar,
    impresoras,
    limpiar_comun,
    principal,
    quitar_plantilla,
)

S = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
AC = "http://schemas.microsoft.com/office/spreadsheetml/2010/11/ac"
MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"
FILAS_VISTA, COLUMNAS_VISTA = 60, 12
MAX_CELDAS = 3_000_000

_TIPOS_COMENTARIO = ("spreadsheetml.comments+xml", "threadedcomments+xml", "person+xml")
_CLAVE_CONEXION = re.compile(r"(?i)\b(password|pwd)\s*=\s*[^;\"]+")


def s(nombre: str) -> str:
    return f"{{{S}}}{nombre}"


@dataclass(frozen=True)
class Hoja:
    nombre: str
    parte: str
    oculta: bool
    nodo: etree._Element


# ---------------------------------------------------------------- lectura


def _abrir(datos: bytes) -> tuple[Paquete, str]:
    paquete = Paquete.abrir(datos)
    return paquete, principal(paquete, "excel")


def _hojas(paquete: Paquete, libro: str) -> list[Hoja]:
    relaciones = paquete.relaciones(libro)
    hojas = []
    for nodo in paquete.arbol(libro).iter(s("sheet")):
        _, parte = relaciones.get(nodo.get(f"{{{R}}}id", ""), ("", ""))
        if parte not in paquete.partes:
            raise NoSePuedeRevisar(tr("El libro está dañado: falta una de sus hojas."))
        oculta = nodo.get("state", "visible") != "visible"
        hojas.append(Hoja(nodo.get("name", ""), parte, oculta, nodo))
    return hojas


def _texto_si(nodo: etree._Element) -> str:
    """Texto de una cadena, sin la guía fonética del japonés."""
    return "".join(t.text or "" for t in nodo.iter(s("t")) if t.getparent().tag != s("rPh"))


def _cadenas(paquete: Paquete) -> list[str]:
    return [
        _texto_si(si)
        for parte in paquete.con_tipo("sharedStrings+xml")
        for si in paquete.arbol(parte).findall(s("si"))
    ]


def _columna(referencia: str) -> int:
    numero = 0
    for letra in referencia:
        if not letra.isalpha():
            break
        numero = numero * 26 + ord(letra.upper()) - 64
    return numero


def _letra(numero: int) -> str:
    texto = ""
    while numero:
        numero, resto = divmod(numero - 1, 26)
        texto = chr(65 + resto) + texto
    return texto


def _valor(celda: etree._Element, cadenas: list[str]) -> str:
    tipo = celda.get("t", "n")
    if tipo == "inlineStr":
        nodo = celda.find(s("is"))
        return _texto_si(nodo) if nodo is not None else ""
    bruto = celda.findtext(s("v")) or ""
    if tipo == "s":
        return cadenas[int(bruto)] if bruto.isdigit() and int(bruto) < len(cadenas) else ""
    if tipo == "b":
        return tr("VERDADERO") if bruto == "1" else tr("FALSO")
    return bruto


def _celdas(raiz: etree._Element) -> Iterator[tuple[int, int, etree._Element, etree._Element]]:
    """Fila, columna, nodo de fila y nodo de celda, con las posiciones ya resueltas."""
    fila = 0
    for nodo_fila in raiz.iterfind(f"{s('sheetData')}/{s('row')}"):
        declarada = nodo_fila.get("r", "")
        fila = int(declarada) if declarada.isdigit() else fila + 1
        columna = 0
        for celda in nodo_fila.iterfind(s("c")):
            columna = _columna(celda.get("r", "")) or columna + 1
            yield fila, columna, nodo_fila, celda


def _si(valor: str | None) -> bool:
    return (valor or "0").lower() in ("1", "true")


def _columnas_ocultas(raiz: etree._Element) -> list[tuple[int, int]]:
    tramos = []
    for col in raiz.iterfind(f"{s('cols')}/{s('col')}"):
        if _si(col.get("hidden")) and col.get("min", "").isdigit() and col.get("max", "").isdigit():
            tramos.append((int(col.get("min")), int(col.get("max"))))
    return tramos


def _comentarios(paquete: Paquete, parte: str) -> list[tuple[str, str, str]]:
    """Celda, autor y texto de los comentarios de una hoja."""
    encontrados, con_hilo = [], set()
    personas = {
        p.get("id"): p.get("displayName", "")
        for nombre in paquete.con_tipo("person+xml")
        for p in paquete.arbol(nombre)
        if isinstance(p.tag, str)
    }
    partes = [d for _, d in paquete.relaciones(parte).values() if d in paquete.partes]
    for nombre in (n for n in partes if paquete.tipo(n).endswith("threadedcomments+xml")):
        for c in paquete.arbol(nombre).iterfind("{*}threadedComment"):
            texto = c.findtext("{*}text") or ""
            encontrados.append((c.get("ref", ""), personas.get(c.get("personId"), ""), texto))
            con_hilo.add(c.get("ref", ""))
    for nombre in (n for n in partes if paquete.tipo(n).endswith("spreadsheetml.comments+xml")):
        raiz = paquete.arbol(nombre)
        autores = [a.text or "" for a in raiz.iterfind(f"{s('authors')}/{s('author')}")]
        for c in raiz.iter(s("comment")):
            if c.get("ref", "") in con_hilo:
                continue  # Excel repite los hilos en el formato antiguo
            numero = c.get("authorId", "")
            autor = autores[int(numero)] if numero.isdigit() and int(numero) < len(autores) else ""
            encontrados.append((c.get("ref", ""), autor, _texto_si(c)))
    return encontrados


def _rangos(numeros: list[int], nombre) -> str:
    """[4, 5, 6, 9] -> «4 a 6, 9»."""
    tramos: list[list[int]] = []
    for n in sorted(set(numeros)):
        if tramos and n == tramos[-1][1] + 1:
            tramos[-1][1] = n
        else:
            tramos.append([n, n])
    return enumerar(
        nombre(a) if a == b else tr("{0} a {1}", nombre(a), nombre(b)) for a, b in tramos[:8]
    )


def _ruta_absoluta(paquete: Paquete, libro: str) -> list[etree._Element]:
    return list(paquete.arbol(libro).iter(f"{{{AC}}}absPath"))


# ---------------------------------------------------------------- análisis


def analizar(datos: bytes) -> Analisis:
    paquete, libro = _abrir(datos)
    hallazgos, sin_revisar, advertencias = analizar_comun(paquete, "excel")
    hojas, cadenas = _hojas(paquete, libro), _cadenas(paquete)
    paginas: set[int] = set()
    ocultas, escondidas, comentarios, textos, cifras, vistas = [], [], [], [], [], 0

    for n, hoja in enumerate(hojas):
        muestra, total, filas, columnas = [], 0, [], []
        raiz = paquete.arbol(hoja.parte)
        tramos = _columnas_ocultas(raiz)
        for fila, columna, nodo_fila, celda in _celdas(raiz):
            vistas += 1
            if vistas > MAX_CELDAS:
                raise NoSePuedeRevisar(tr("El libro tiene demasiadas celdas para revisarlo."))
            valor = _valor(celda, cadenas).strip()
            if not valor:
                continue
            total += 1
            es_texto = celda.get("t") in ("s", "str", "inlineStr")
            (textos if es_texto else cifras).append(
                (f"{hoja.nombre}, {_letra(columna)}{fila}", valor)
            )
            if len(muestra) < 5:
                muestra.append(valor[:40])
            if not hoja.oculta:
                if _si(nodo_fila.get("hidden")):
                    filas.append(fila)
                if any(a <= columna <= b for a, b in tramos):
                    columnas.append(columna)
        if hoja.oculta:
            paginas.add(n)
            detalle = ", ".join(muestra) if muestra else tr("sin datos")
            if total > len(muestra):
                detalle += "…"
            ocultas.append(tr("{0}: {1}", hoja.nombre, detalle))
        for una, varias, numeros, nombrar in (
            (pendiente("{0}: columna {1}"), pendiente("{0}: columnas {1}"), columnas, _letra),
            (pendiente("{0}: fila {1}"), pendiente("{0}: filas {1}"), filas, str),
        ):
            if numeros:
                paginas.add(n)
                frase = varias if len(set(numeros)) > 1 else una
                escondidas.append(tr(frase, hoja.nombre, _rangos(numeros, nombrar)))
        for celda, autor, texto in _comentarios(paquete, hoja.parte):
            paginas.add(n)
            quien = autor or tr("Alguien")
            comentarios.append(tr("{0}, {1}. {2}: {3}", hoja.nombre, celda, quien, texto))

    if ocultas:
        hallazgos.append(
            Hallazgo.crear(
                "excel.hojas",
                tr("Hojas ocultas") if len(ocultas) > 1 else tr("Una hoja oculta"),
                tr(
                    "Basta un clic derecho en Excel para mostrar lo que hay. Al quitarlo, las "
                    "fórmulas que lo usaban quedan con su último resultado."
                ),
                Gravedad.ALTA,
                Arreglo.DECIDIR,
                ocultas,
                accion=tr("Quitar las hojas ocultas"),
            )
        )
    if comentarios:
        hallazgos.append(
            Hallazgo.crear(
                "excel.comentarios",
                tr("Comentarios y notas en las celdas"),
                tr("Quien reciba el libro podrá leerlos, con el nombre de quien los escribió."),
                Gravedad.ALTA,
                Arreglo.DECIDIR,
                comentarios,
                accion=tr("Quitar comentarios y notas"),
            )
        )
    if escondidas:
        hallazgos.append(
            Hallazgo.crear(
                "excel.filas",
                tr("Filas o columnas ocultas con datos"),
                tr(
                    "Se pueden mostrar al seleccionar la hoja entera. Si no deben salir, bórralas en "
                    "Excel."
                ),
                Gravedad.MEDIA,
                Arreglo.AVISO,
                escondidas,
            )
        )

    externos = []
    for parte in paquete.con_tipo("externalLink+xml"):
        carpeta, _, base = parte.rpartition("/")
        rels = f"{carpeta}/_rels/{base}.rels"
        if rels in paquete.partes:
            externos += [rel.get("Target", "") for rel in paquete.arbol(rels)]
    if externos:
        hallazgos.append(
            Hallazgo.crear(
                "excel.externos",
                tr("Datos copiados de otros libros"),
                tr(
                    "Las fórmulas que apuntan a otro archivo guardan su nombre, su carpeta y una "
                    "copia de sus datos. En Excel: Datos, Editar vínculos, Romper vínculo."
                ),
                Gravedad.MEDIA,
                Arreglo.AVISO,
                externos,
            )
        )
    if paquete.con_tipo("pivotCacheRecords+xml"):
        hallazgos.append(
            Hallazgo.crear(
                "excel.dinamicas",
                tr("Tablas dinámicas con todos sus datos"),
                tr(
                    "Guardan una copia completa de los datos de origen, aunque la hoja solo enseñe "
                    "el resumen. Pégala como valores si no quieres enviarlos."
                ),
                Gravedad.MEDIA,
                Arreglo.AVISO,
                [tr("Copias de datos: {0}", len(paquete.con_tipo("pivotCacheRecords+xml")))],
            )
        )
    conexiones, con_clave = [], False
    for parte in paquete.con_tipo("connections+xml"):
        for conexion in paquete.arbol(parte).iter(s("connection")):
            detalle = " ".join(
                n.get("connection", "") or n.get("url", "") for n in conexion.iter() if n.attrib
            )
            con_clave |= bool(_CLAVE_CONEXION.search(detalle))
            detalle = _CLAVE_CONEXION.sub(r"\1=••••••", detalle).strip()
            nombre = conexion.get("name") or tr("Conexión")
            conexiones.append(tr("{0}: {1}", nombre, detalle) if detalle else nombre)
    if conexiones:
        hallazgos.append(
            Hallazgo.crear(
                "excel.conexiones",
                tr("Conexiones a bases de datos con contraseña")
                if con_clave
                else tr("Conexiones a bases de datos o servidores"),
                tr(
                    "Muestran de dónde salen los datos. Quítalas en Excel: Datos, Consultas y "
                    "conexiones."
                ),
                Gravedad.ALTA if con_clave else Gravedad.MEDIA,
                Arreglo.AVISO,
                conexiones,
            )
        )

    rutas = [n.get("url", "") for n in _ruta_absoluta(paquete, libro)]
    if rutas:
        hallazgos.append(
            Hallazgo.crear(
                "excel.ruta",
                tr("Carpeta donde guardas el libro"),
                tr("Excel la apunta dentro del archivo y suele incluir tu nombre de usuario."),
                Gravedad.MEDIA,
                Arreglo.AUTOMATICO,
                rutas,
            )
        )
    tecnico = []
    if any(n.startswith("docProps/thumbnail") for n in paquete.partes):
        tecnico.append(tr("Miniatura del libro"))
    if impresoras(paquete):
        tecnico.append(tr("Nombre y ajustes de tu impresora"))
    if any(n.get("userName") for n in paquete.arbol(libro).iter(s("fileSharing"))):
        tecnico.append(tr("Nombre de quien reservó el libro"))
    if tecnico:
        hallazgos.append(
            Hallazgo.crear(
                "excel.tecnico",
                tr("Rastros técnicos de edición"),
                tr("No hacen falta para usar el libro."),
                Gravedad.BAJA,
                Arreglo.AUTOMATICO,
                tecnico,
            )
        )
    if any(n.startswith("xl/revisions/") for n in paquete.partes):
        sin_revisar.append(tr("El historial de cambios del libro compartido no se revisa."))
    if "xl/model/item.data" in paquete.partes:
        sin_revisar.append(tr("El modelo de datos de Power Pivot no se revisa."))
    if any("/drawings/" in n and n.endswith(".xml") for n in paquete.partes):
        sin_revisar.append(tr("No se busca texto dentro de los dibujos y formas."))
    textos += [(tr("Comentario"), c) for c in comentarios]
    return Analisis(
        tr("Libro de Excel"),
        hallazgos,
        sin_revisar,
        advertencias,
        sorted(paginas),
        textos,
        cifras,
    )


# ---------------------------------------------------------------- limpieza


class _Menciones:
    """Reconoce las fórmulas que dependen de lo que se va a quitar."""

    def __init__(self, hojas: list[str]):
        partes = []
        for nombre in hojas:
            partes.append(rf"(?<![\w.'\]]){re.escape(nombre)}!")
            entre_comillas = re.escape(nombre.replace("'", "''"))
            partes.append(rf"'{entre_comillas}'!")
        # Referencias a varias hojas a la vez y referencias calculadas: no se puede saber
        # con seguridad qué usan, así que se tratan como si dependieran.
        partes += [r"[\w.]+:[\w.]+!", r"'[^']*:[^']*'!", r"\bINDIRECT\s*\("]
        self.hojas = re.compile("|".join(partes), re.I)
        self.nombres: set[str] = set()
        self._patron: re.Pattern | None = None

    def anadir(self, nombre: str) -> None:
        self.nombres.add(nombre)
        alternativas = "|".join(re.escape(n) for n in sorted(self.nombres, key=len, reverse=True))
        self._patron = re.compile(rf"(?<![\w.\\])(?:{alternativas})(?![\w.(])", re.I)

    def en(self, formula: str) -> bool:
        return bool(self.hojas.search(formula) or (self._patron and self._patron.search(formula)))


def _quitar_hojas(paquete: Paquete, libro: str) -> None:
    hojas = _hojas(paquete, libro)
    fuera = [h for h in hojas if h.oculta]
    quedan = [h for h in hojas if not h.oculta]
    if not quedan:
        raise NoSePuedeRevisar(tr("Todas las hojas están ocultas, así que no se pueden quitar."))
    menciones = _Menciones([h.nombre for h in fuera])
    raiz = paquete.arbol(libro)

    # Tablas de las hojas que se van.
    for hoja in fuera:
        for tipo, destino in paquete.relaciones(hoja.parte).values():
            if tipo == "table" and destino in paquete.partes:
                menciones.anadir(paquete.arbol(destino).get("displayName", ""))
    # Nombres definidos: los que dependen de esas hojas, y los que dependen de esos nombres.
    definidos = list(raiz.iter(s("definedName")))
    posiciones = {str(n): h for n, h in enumerate(hojas)}
    condenados: list[etree._Element] = []
    cambio = True
    while cambio:
        cambio = False
        for nodo in definidos:
            hoja = posiciones.get(nodo.get("localSheetId", ""))
            if nodo in condenados:
                continue
            if (hoja and hoja.oculta) or menciones.en(nodo.text or ""):
                condenados.append(nodo)
                if not nodo.get("name", "").startswith("_xlnm.") and not (hoja and hoja.oculta):
                    menciones.anadir(nodo.get("name", ""))
                cambio = True
    for nodo in condenados:
        eliminar(nodo)
    nuevas = {str(hojas.index(h)): str(n) for n, h in enumerate(quedan)}
    for nodo in raiz.iter(s("definedName")):
        if nodo.get("localSheetId") in nuevas:
            nodo.set("localSheetId", nuevas[nodo.get("localSheetId")])
    for nodo in list(raiz.iter(s("definedNames"))):
        if not len(nodo):
            eliminar(nodo)

    for hoja in quedan:
        _congelar_formulas(paquete.arbol(hoja.parte), menciones)

    for hoja in fuera:
        eliminar(hoja.nodo)
        paquete.quitar_parte(hoja.parte)
    for vista_libro in raiz.iter(s("workbookView")):
        for atributo in ("activeTab", "firstSheet"):
            vista_libro.attrib.pop(atributo, None)
    # Excel lo vuelve a crear; el antiguo nombra celdas que ya no existen.
    for parte in paquete.con_tipo("calcChain+xml"):
        paquete.quitar_parte(parte)
    paquete.podar()
    _comprobar_dependencias(paquete, menciones, {h.nombre.casefold() for h in fuera})


def _congelar_formulas(raiz: etree._Element, menciones: _Menciones) -> None:
    """Cambia por su último resultado las fórmulas que dependen de lo que se quita."""
    compartidas = {
        f.get("si")
        for f in raiz.iter(s("f"))
        if f.get("t") == "shared" and f.text and menciones.en(f.text)
    }
    for celda in raiz.iter(s("c")):
        formula = celda.find(s("f"))
        if formula is None:
            continue
        compartida = formula.get("t") == "shared" and formula.get("si") in compartidas
        if not compartida and not menciones.en(formula.text or ""):
            continue
        if celda.find(s("v")) is None:
            raise NoSePuedeRevisar(
                tr(
                    "Hay fórmulas que usan una hoja oculta y su resultado no está guardado. Abre el "
                    "libro en Excel, guárdalo y vuelve a intentarlo."
                )
            )
        celda.remove(formula)
        celda.attrib.pop("cm", None)


def _comprobar_dependencias(paquete: Paquete, menciones: _Menciones, nombres: set[str]) -> None:
    formulas = {"f", "formula", "formula1", "formula2"}
    for parte in sorted(paquete.partes):
        if not (parte.startswith("xl/") and parte.endswith(".xml")):
            continue
        for nodo in paquete.arbol(parte).iter():
            if not isinstance(nodo.tag, str):
                continue
            usa = etree.QName(nodo).localname in formulas and menciones.en(nodo.text or "")
            for atributo in ("location", "textlink", "ref"):
                valor = nodo.get(atributo, "")
                usa = usa or ("!" in valor and menciones.en(valor))
            usa = usa or nodo.get("sheet", "").casefold() in nombres
            if usa:
                raise NoSePuedeRevisar(
                    tr(
                        "Un gráfico, un desplegable o un formato usa una hoja oculta. Quítala desde "
                        "Excel, donde puedes ver qué depende de ella."
                    )
                )


def _quitar_comentarios(paquete: Paquete, hojas: list[Hoja]) -> None:
    for hoja in hojas:
        raiz = paquete.arbol(hoja.parte)
        relaciones = paquete.relaciones(hoja.parte)
        for nodo in list(raiz.iter(s("legacyDrawing"))):
            _, dibujo = relaciones.get(nodo.get(f"{{{R}}}id", ""), ("", ""))
            if dibujo not in paquete.partes:
                continue
            formas = [
                f
                for f in paquete.arbol(dibujo).iter("{urn:schemas-microsoft-com:vml}shape")
                if any(
                    d.get("ObjectType") == "Note"
                    for d in f.iter("{urn:schemas-microsoft-com:office:excel}ClientData")
                )
            ]
            for forma in formas:
                eliminar(forma)
            if (
                next(paquete.arbol(dibujo).iter("{urn:schemas-microsoft-com:vml}shape"), None)
                is None
            ):
                eliminar(nodo)
                paquete.quitar_parte(dibujo)
    for parte in paquete.con_tipo(*_TIPOS_COMENTARIO):
        paquete.quitar_parte(parte)


def _vaciar_cadenas_sin_uso(paquete: Paquete, hojas: list[Hoja]) -> None:
    """Una celda borrada puede dejar su texto en la lista común de cadenas."""
    usadas = set()
    for hoja in hojas:
        for *_, celda in _celdas(paquete.arbol(hoja.parte)):
            if celda.get("t") == "s":
                usadas.add(celda.findtext(s("v")))
    for parte in paquete.con_tipo("sharedStrings+xml"):
        for n, cadena in enumerate(paquete.arbol(parte).findall(s("si"))):
            if str(n) not in usadas:
                for hijo in list(cadena):
                    cadena.remove(hijo)
                etree.SubElement(cadena, s("t"))


def limpiar_bytes(datos: bytes, claves: set[str]) -> bytes:
    paquete, libro = _abrir(datos)
    limpiar_comun(paquete)
    quitar_plantilla(paquete)
    for nodo in _ruta_absoluta(paquete, libro):
        alternativa = next(nodo.iterancestors(f"{{{MC}}}AlternateContent"), None)
        eliminar(nodo if alternativa is None else alternativa)
    for nodo in paquete.arbol(libro).iter(s("fileSharing")):
        nodo.attrib.pop("userName", None)
    if "excel.comentarios" in claves:
        _quitar_comentarios(paquete, _hojas(paquete, libro))
    if "excel.hojas" in claves:
        _quitar_hojas(paquete, libro)
    _vaciar_cadenas_sin_uso(paquete, _hojas(paquete, libro))
    return paquete.guardar()


def contenido(datos: bytes, _claves: set[str]) -> dict:
    """Lo que se ve en cada hoja visible, para comprobar que la limpieza no lo altera."""
    paquete, libro = _abrir(datos)
    cadenas = _cadenas(paquete)
    return {
        hoja.nombre: {
            (fila, columna): (valor, celda.get("s"))
            for fila, columna, _, celda in _celdas(paquete.arbol(hoja.parte))
            if (valor := _valor(celda, cadenas))
        }
        for hoja in _hojas(paquete, libro)
        if not hoja.oculta
    }


# ---------------------------------------------------------------- vista previa


def _formatos(paquete: Paquete) -> list[str]:
    """Clase de número de cada estilo: fecha, porcentaje o nada."""
    clases = []
    for parte in paquete.con_tipo("spreadsheetml.styles+xml"):
        raiz = paquete.arbol(parte)
        propios = {n.get("numFmtId"): n.get("formatCode", "") for n in raiz.iter(s("numFmt"))}
        for xf in raiz.iterfind(f"{s('cellXfs')}/{s('xf')}"):
            numero = xf.get("numFmtId", "0")
            codigo = re.sub(r'"[^"]*"|\[[^\]]*\]|\\.', "", propios.get(numero, ""))
            if numero in {str(n) for n in (*range(14, 18), 22)} or re.search("[dyDY]", codigo):
                clases.append("fecha")
            elif numero in ("9", "10") or "%" in codigo:
                clases.append("porcentaje")
            else:
                clases.append("")
    return clases


def _decimal(cifra: str) -> str:
    return cifra.replace(".", ",") if actual() == "es" else cifra


def _mostrar(celda: etree._Element, valor: str, formatos: list[str], base_1904: bool) -> str:
    if celda.get("t", "n") != "n" or not valor:
        return " ".join(valor.split())
    try:
        numero = float(valor)
        estilo = celda.get("s", "0")
        formato = formatos[int(estilo)] if estilo.isdigit() and int(estilo) < len(formatos) else ""
        if formato == "fecha" and 1 <= numero < 2_900_000:
            origen = datetime.date(1904, 1, 1) if base_1904 else datetime.date(1899, 12, 30)
            return (origen + datetime.timedelta(days=int(numero))).strftime(tr("%d/%m/%Y"))
        if formato == "porcentaje":
            return _decimal(f"{numero * 100:.10g}") + (" %" if actual() == "es" else "%")
        return _decimal(f"{numero:.12g}")
    except (ValueError, OverflowError):
        return valor


def vista(datos: bytes, pagina: int = 0) -> Vista:
    paquete, libro = _abrir(datos)
    hojas, cadenas, formatos = _hojas(paquete, libro), _cadenas(paquete), _formatos(paquete)
    pagina = max(0, min(pagina, len(hojas) - 1))
    hoja = hojas[pagina]
    raiz = paquete.arbol(hoja.parte)
    ajustes = next(paquete.arbol(libro).iter(s("workbookPr")), None)
    base_1904 = ajustes is not None and _si(ajustes.get("date1904"))
    tramos = _columnas_ocultas(raiz)
    comentadas = {c for c, _, _ in _comentarios(paquete, hoja.parte)}
    celdas: dict[tuple[int, int], tuple[str, str]] = {}
    cortado = False
    for fila, columna, nodo_fila, celda in _celdas(raiz):
        comentada = f"{_letra(columna)}{fila}" in comentadas
        texto = _mostrar(celda, _valor(celda, cadenas), formatos, base_1904)
        if not texto and not comentada:
            continue
        if fila > FILAS_VISTA or columna > COLUMNAS_VISTA:
            cortado = True
            if fila > FILAS_VISTA:
                break
            continue
        escondida = (
            hoja.oculta or _si(nodo_fila.get("hidden")) or any(a <= columna <= b for a, b in tramos)
        )
        clase = "oculto" if escondida else "comentado" if comentada else ""
        celdas[fila, columna] = (texto[:120], clase)
    alto = max((f for f, _ in celdas), default=0)
    ancho = max((c for _, c in celdas), default=0)
    tabla = [
        [celdas.get((f, c), ("", "")) for c in range(1, ancho + 1)] for f in range(1, alto + 1)
    ]
    nombre = f"{hoja.nombre} (oculta)" if hoja.oculta else hoja.nombre
    return Vista(tabla=tabla, nombre=nombre, pagina=pagina, total=len(hojas), cortado=cortado)

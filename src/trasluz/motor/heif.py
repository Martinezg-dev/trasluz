"""Fotos HEIC y HEIF, el formato de los iPhone.

La limpieza no recomprime ni mueve nada: escribe encima de los datos ocultos, en su mismo sitio.
Así la imagen queda intacta y no hay que rehacer las tablas de posiciones del archivo.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

from ..idioma import tr
from .modelo import NoSePuedeRevisar

MARCAS = {b"heic", b"heix", b"heim", b"heis", b"hevc", b"hevx", b"mif1", b"msf1"}
_IMAGENES = {
    b"hvc1", b"hev1", b"lhv1", b"av01", b"avc1", b"jpeg", b"grid", b"iden", b"iovl", b"tmap",
    b"hvt1", b"unci", b"j2k1", b"mski",
}  # fmt: skip
_CAJAS = {b"ftyp", b"meta", b"mdat", b"moov", b"moof", b"mfra", b"styp", b"sidx"}
_XMP_VACIO = b'<x:xmpmeta xmlns:x="adobe:ns:meta/"/>'
MAX_ELEMENTOS = 20_000

Tramo = tuple[int, int]


def _danada() -> NoSePuedeRevisar:
    return NoSePuedeRevisar(tr("La foto está dañada o incompleta."))


@dataclass
class _Elemento:
    tipo: bytes
    contenido: bytes = b""  # tipo MIME
    tramos: list[Tramo] = field(default_factory=list)


@dataclass
class Partes:
    limpio: bytes
    sobra: list[tuple[str, bytes]]
    exif: bytes  # TIFF, o vacío
    con_video: bool


def _cajas(datos: bytes, inicio: int, fin: int):
    """Tipo, principio del contenido y final de cada caja."""
    while inicio + 8 <= fin:
        largo, tipo = struct.unpack(">I4s", datos[inicio : inicio + 8])
        cabecera = 8
        if largo == 1:
            if inicio + 16 > fin:
                raise _danada()
            largo = struct.unpack(">Q", datos[inicio + 8 : inicio + 16])[0]
            cabecera = 16
        elif largo == 0:
            largo = fin - inicio
        if largo < cabecera or inicio + largo > fin:
            raise _danada()
        yield tipo, inicio + cabecera, inicio + largo
        inicio += largo


class _Lector:
    def __init__(self, datos: bytes, inicio: int, fin: int):
        self.datos, self.i, self.fin = datos, inicio, fin

    def numero(self, bytes_: int) -> int:
        if self.i + bytes_ > self.fin:
            raise _danada()
        valor = int.from_bytes(self.datos[self.i : self.i + bytes_], "big")
        self.i += bytes_
        return valor

    def texto(self) -> bytes:
        final = self.datos.find(b"\0", self.i, self.fin)
        final = self.fin if final < 0 else final
        valor = self.datos[self.i : final]
        self.i = final + 1
        return valor


def _elementos(datos: bytes, inicio: int, fin: int) -> dict[int, _Elemento]:
    lector = _Lector(datos, inicio, fin)
    version = lector.numero(1)
    lector.numero(3)
    lector.numero(2 if version == 0 else 4)
    encontrados = {}
    for tipo, a, b in _cajas(datos, lector.i, fin):
        if tipo != b"infe":
            continue
        ficha = _Lector(datos, a, b)
        version = ficha.numero(1)
        ficha.numero(3)
        numero = ficha.numero(4 if version == 3 else 2)
        ficha.numero(2)
        clase = ficha.numero(4).to_bytes(4, "big") if version >= 2 else b"mime"
        ficha.texto()  # nombre
        contenido = ficha.texto() if clase == b"mime" else b""
        encontrados[numero] = _Elemento(clase, contenido)
        if len(encontrados) > MAX_ELEMENTOS:
            raise _danada()
    return encontrados


def _situar(datos: bytes, caja: Tramo, idat: Tramo | None, elementos: dict[int, _Elemento]) -> None:
    lector = _Lector(datos, *caja)
    version = lector.numero(1)
    lector.numero(3)
    medidas = lector.numero(2)
    m_posicion, m_largo, m_base, m_indice = (medidas >> n & 15 for n in (12, 8, 4, 0))
    ancho = 4 if version == 2 else 2
    for _ in range(lector.numero(ancho)):
        elemento = elementos.get(lector.numero(ancho))
        metodo = lector.numero(2) & 15 if version in (1, 2) else 0
        referencia = lector.numero(2)
        base = lector.numero(m_base)
        for _ in range(lector.numero(2)):
            if version in (1, 2):
                lector.numero(m_indice)
            a = base + lector.numero(m_posicion)
            largo = lector.numero(m_largo)
            if elemento is None:
                continue
            if metodo == 1 and idat:
                a += idat[0]
                limite = idat[1]
            elif metodo == 0 and referencia == 0:
                limite = len(datos)
            else:
                raise NoSePuedeRevisar(
                    tr("La foto guarda sus datos de una forma que no se admite.")
                )
            largo = largo or limite - a
            if a < 0 or largo < 0 or a + largo > limite:
                raise _danada()
            elemento.tramos.append((a, a + largo))


def _vacio(clase: str, largo: int) -> bytes:
    if clase == "exif":
        relleno = b"\0\0\0\0II*\0\x08\0\0\0\0\0\0\0\0\0"
    elif clase == "xmp":
        relleno = _XMP_VACIO if largo >= len(_XMP_VACIO) else b""
        return relleno + b" " * (largo - len(relleno))
    else:
        relleno = b""
    return (relleno + b"\0" * largo)[:largo]


def detectar(datos: bytes) -> bool:
    return datos[4:8] == b"ftyp" and datos[8:12] in MARCAS


def separar(datos: bytes) -> Partes:
    limpio, sobra = bytearray(datos), []
    exif = b""
    cajas = list(_cajas(datos, 0, len(datos)))
    final = cajas[-1][2] if cajas else 0

    def borrar(clase: str, tramos: list[Tramo]) -> bytes:
        cuerpo = b"".join(datos[a:b] for a, b in tramos)
        nuevo, i = _vacio(clase, len(cuerpo)), 0
        if cuerpo != nuevo:
            sobra.append((clase, cuerpo))
            for a, b in tramos:
                limpio[a:b] = nuevo[i : i + b - a]
                i += b - a
        return cuerpo

    metas = [(a, b) for tipo, a, b in cajas if tipo == b"meta"]
    if len(metas) != 1:
        raise _danada()
    dentro = {t: (a, b) for t, a, b in _cajas(datos, metas[0][0] + 4, metas[0][1])}
    if b"iinf" not in dentro or b"iloc" not in dentro:
        raise _danada()
    elementos = _elementos(datos, *dentro[b"iinf"])
    _situar(datos, dentro[b"iloc"], dentro.get(b"idat"), elementos)
    usados = []
    for elemento in elementos.values():
        usados += elemento.tramos
        if elemento.tipo in _IMAGENES:
            continue
        if elemento.tipo == b"Exif":
            cuerpo = borrar("exif", elemento.tramos)
            if len(cuerpo) > 4 and not exif:
                exif = cuerpo[4 + int.from_bytes(cuerpo[:4], "big") :]
                exif = exif.removeprefix(b"Exif\0\0")
        elif elemento.tipo == b"mime" and b"xml" in elemento.contenido:
            borrar("xmp", elemento.tramos)
        else:
            borrar("otros", elemento.tramos)

    # Nombre y descripción que algunos programas guardan como propiedad de la imagen.
    for tipo, a, b in _cajas(datos, *dentro.get(b"iprp", (0, 0))):
        if tipo == b"ipco":
            for propiedad, c, d in _cajas(datos, a, b):
                if propiedad == b"udes" and d - c > 4:
                    borrar("comentario", [(c + 4, d)])

    con_video = any(tipo in (b"moov", b"moof") for tipo, *_ in cajas)
    for tipo, a, b in cajas:
        if tipo not in _CAJAS and datos[a:b].strip(b"\0"):
            borrar("otros", [(a, b)])
        elif tipo == b"mdat" and not con_video:
            # Restos que ningún elemento usa, como los de una edición anterior.
            i = a
            for c, d in [*sorted(t for t in usados if a <= t[0] < b), (b, b)]:
                if c > i and datos[i:c].strip(b"\0"):
                    borrar("otros" if c - i > 64 else "relleno", [(i, c)])
                i = max(i, d)
    if datos[final:].strip(b"\0"):
        sobra.append(("cola", datos[final:]))
    del limpio[final:]
    sobra = [(clase, cuerpo) for clase, cuerpo in sobra if clase != "relleno"]
    return Partes(bytes(limpio), sobra, exif, con_video)

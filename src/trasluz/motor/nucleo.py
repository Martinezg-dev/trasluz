"""Punto de entrada del motor: lee, reconoce el tipo, limpia, comprueba y guarda."""

from __future__ import annotations

import hashlib
import os
import re
import stat
from collections.abc import Iterable
from pathlib import Path

from ..idioma import enumerar, tr
from . import excel, imagenes, ooxml, pdf, powerpoint, privadas, sensibles, textos, word
from .modelo import Arreglo, Informe, NoSePuedeRevisar, Resultado, Vista, Zonas, texto_seguro

MAX_ARCHIVO = 150 * 1024 * 1024
EXTENSIONES = {
    "imagen": {
        "JPEG": (".jpg", ".jpeg", ".jpe", ".jfif"),
        "PNG": (".png",),
        "WEBP": (".webp",),
        "HEIF": (".heic", ".heif", ".hif"),
    },
    "word": (".docx", ".docm"),
    "excel": (".xlsx", ".xlsm"),
    "powerpoint": (".pptx", ".ppsx", ".pptm"),
    "pdf": (".pdf",),
}
OFFICE = {"word": word, "excel": excel, "powerpoint": powerpoint}
TODAS = (
    *(e for grupo in EXTENSIONES["imagen"].values() for e in grupo),
    *(e for f in ("word", "excel", "powerpoint", "pdf") for e in EXTENSIONES[f]),
)


def leer(ruta: Path) -> bytes:
    try:
        # Antes de abrir: leer una tubería dejaría el programa esperando.
        if not ruta.is_dir() and not stat.S_ISREG(ruta.stat().st_mode):
            raise NoSePuedeRevisar(tr("No es un archivo normal."))
        with open(ruta, "rb") as archivo:
            datos = os.fstat(archivo.fileno())
            if not stat.S_ISREG(datos.st_mode):
                raise NoSePuedeRevisar(tr("No es un archivo normal."))
            if datos.st_size > MAX_ARCHIVO:
                raise NoSePuedeRevisar(
                    tr("El archivo pesa más de 150 MB, el máximo que se revisa.")
                )
            if datos.st_size == 0:
                raise NoSePuedeRevisar(tr("El archivo está vacío."))
            return archivo.read(MAX_ARCHIVO + 1)
    except FileNotFoundError as error:
        raise NoSePuedeRevisar(tr("El archivo ya no está donde estaba.")) from error
    except IsADirectoryError as error:
        raise NoSePuedeRevisar(tr("Es una carpeta. Elige los archivos que hay dentro.")) from error
    except PermissionError as error:
        if ruta.is_dir():
            raise NoSePuedeRevisar(
                tr("Es una carpeta. Elige los archivos que hay dentro.")
            ) from error
        raise NoSePuedeRevisar(tr("No tienes permiso para leer este archivo.")) from error
    except OSError as error:
        raise NoSePuedeRevisar(tr("No se ha podido leer el archivo.")) from error


def _familia(datos: bytes) -> str:
    """Decide por el contenido. La extensión puede mentir."""
    if imagenes.detectar(datos):
        return "imagen"
    if b"%PDF-" in datos[:1024]:
        return "pdf"
    if datos.startswith((b"PK\x03\x04", b"\xd0\xcf\x11\xe0")) and (
        programa := ooxml.familia(ooxml.Paquete.abrir(datos))
    ):
        return programa
    raise NoSePuedeRevisar(
        tr(
            "Este tipo de archivo todavía no se revisa. Admite fotos JPEG, PNG, WebP y HEIC, "
            "documentos de Word, Excel y PowerPoint, y PDF."
        )
    )


MODULOS = {"imagen": imagenes, "pdf": pdf, **OFFICE}


def _analizar(ruta: Path, datos: bytes, palabras: Iterable[str] = ()) -> Informe:
    familia = _familia(datos)
    analisis = MODULOS[familia].analizar(datos)
    corpus = textos.Textos(analisis.textos)
    analisis.hallazgos += sensibles.buscar(corpus)
    if palabras := list(palabras):
        nombre = (tr("Nombre del archivo"), re.sub(r"[_\-.]+", " ", ruta.stem))
        ampliado = textos.Textos([nombre, *analisis.textos, *analisis.numeros])
        analisis.hallazgos += privadas.hallazgos(ampliado, palabras)
    informe = Informe(
        ruta,
        analisis.tipo,
        hashlib.sha256(datos).hexdigest(),
        analisis.hallazgos,
        analisis.sin_revisar,
        analisis.advertencias,
        analisis.se_puede_limpiar,
        analisis.se_puede_tachar,
        analisis.paginas,
        familia,
    )
    esperadas = EXTENSIONES[familia]
    if familia == "imagen":
        esperadas = esperadas[imagenes.detectar(datos)]
    if ruta.suffix.lower() not in esperadas:
        informe.advertencias.append(
            tr(
                "El nombre acaba en «{0}», pero por dentro es: {1}.",
                texto_seguro(ruta.suffix, 20),
                informe.tipo,
            )
            if ruta.suffix
            else tr("El nombre no tiene extensión, pero por dentro es: {0}.", informe.tipo)
        )
    informe.ordenar()
    return informe


def analizar(ruta: str | Path, palabras: Iterable[str] = ()) -> Informe:
    """Revisa un archivo. No escribe nada en el disco."""
    ruta = Path(ruta)
    datos = leer(ruta)
    return _analizar(ruta, datos, palabras)


def ver(ruta: str | Path, pagina: int = 0) -> Vista:
    """Prepara la vista previa de un archivo."""
    datos = leer(Path(ruta))
    return MODULOS[_familia(datos)].vista(datos, pagina)


def localizar(
    ruta: str | Path, frases: Iterable[str] = (), personales: bool = False
) -> tuple[Zonas, int]:
    """Zonas de un PDF que habría que tachar para tapar esas frases o los datos personales."""
    datos = leer(Path(ruta))
    if _familia(datos) != "pdf":
        raise NoSePuedeRevisar(tr("Solo se puede buscar texto para tacharlo en los PDF."))
    return pdf.localizar(datos, list(frases), personales)


def _comprobar_contenido(
    familia: str, antes: bytes, despues: bytes, claves: set[str], zonas: Zonas
) -> bool:
    if familia in OFFICE:
        programa = OFFICE[familia]
        return programa.contenido(antes, claves) == programa.contenido(despues, claves)
    if familia == "imagen":
        return True  # ya se ha comparado píxel a píxel
    original, copia = pdf.resumen(antes), pdf.resumen(despues)
    if len(original) != len(copia):
        return False
    distintas = {n for n, (a, b) in enumerate(zip(original, copia, strict=True)) if a != b}
    convertidas = distintas | zonas.keys()
    if convertidas - zonas.keys() and not claves & {"pdf.tachado", "pdf.invisible"}:
        return False
    # Quitar las notas cambia el dibujo de la página a propósito: ahí solo se mira el texto.
    if "pdf.notas" in claves:
        return all(not copia[n].strip() for n in convertidas)
    return pdf.comprobar_paginas(antes, despues, zonas, convertidas)


def _comprobar_zonas(zonas: Zonas | None) -> Zonas:
    limpias: Zonas = {}
    for pagina, lista in (zonas or {}).items():
        for x, y, ancho, alto in lista:
            if not (0 <= x <= 1 and 0 <= y <= 1 and 0 < ancho <= 1 and 0 < alto <= 1):
                raise NoSePuedeRevisar(tr("Hay un tachón fuera de la página."))
            limpias.setdefault(int(pagina), []).append((x, y, ancho, alto))
    return limpias


def _repetidos(datos: bytes, zonas: Zonas, copia: bytes) -> list[str]:
    """Lo tachado en un sitio que sigue escrito en otro."""
    avisos = []
    restantes = textos.Textos(pdf.analizar(copia).textos)
    for pagina, texto in pdf.texto_en(datos, zonas):
        if sum(c.isalnum() for c in texto) < 4:
            continue
        sitios = {restantes.sitio(a) for a, _ in textos.buscar([texto], restantes.todo)}
        if sitios:
            avisos.append(
                tr(
                    "Has tachado «{0}» en la página {1}, pero sigue escrito en: {2}.",
                    texto_seguro(texto, 60),
                    pagina + 1,
                    enumerar(sorted(sitios)[:8]),
                )
            )
    return list(dict.fromkeys(avisos))


def _misma_carpeta(una: Path, otra: Path) -> bool:
    try:
        return una.samefile(otra)
    except OSError:
        return una.absolute() == otra.absolute()


def _nombre_libre(carpeta: Path, ruta: Path, extension: str):
    # En otra carpeta puede llamarse igual: así quien lo recibe no ve que es una copia limpia.
    if not _misma_carpeta(carpeta, ruta.parent):
        yield carpeta / f"{ruta.stem}{extension}"
    for n in range(1, 1000):
        final = tr("_limpio") if n == 1 else f"{tr('_limpio')}_{n}"
        yield carpeta / f"{ruta.stem}{final}{extension}"


def _guardar(ruta: Path, carpeta: Path, datos: bytes, extension: str) -> Path:
    """Crea un archivo nuevo. Nunca escribe sobre uno que ya exista."""
    permisos = stat.S_IMODE(ruta.stat().st_mode) & 0o666
    for destino in _nombre_libre(carpeta, ruta, extension):
        modo = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
        try:
            descriptor = os.open(destino, modo, permisos | stat.S_IWUSR)
        except FileExistsError:
            continue
        except OSError as error:
            raise NoSePuedeRevisar(
                tr("No se puede escribir en esa carpeta. Elige otra.")
            ) from error
        try:
            with os.fdopen(descriptor, "wb") as archivo:
                archivo.write(datos)
                archivo.flush()
                os.fsync(archivo.fileno())
        except OSError as error:
            destino.unlink(missing_ok=True)
            raise NoSePuedeRevisar(tr("No se ha podido guardar la copia. ¿Hay espacio?")) from error
        return destino
    raise NoSePuedeRevisar(tr("Ya hay demasiadas copias de este archivo en la carpeta."))


def limpiar(
    ruta: str | Path,
    elegidos: set[str] | frozenset[str] = frozenset(),
    carpeta: str | Path | None = None,
    huella: str | None = None,
    zonas: Zonas | None = None,
    palabras: Iterable[str] = (),
) -> Resultado:
    """Crea una copia limpia. El original se abre solo para leer.

    Los datos técnicos se quitan siempre. De lo que hay que decidir, solo se quita lo que esté
    en ``elegidos`` y lo que quede debajo de ``zonas``. Antes de guardar, la copia se vuelve a analizar: si queda algo que debía
    desaparecer, no se guarda nada.
    """
    ruta = Path(ruta)
    datos = leer(ruta)
    palabras = list(palabras)
    zonas = _comprobar_zonas(zonas)
    antes = _analizar(ruta, datos, palabras)
    if huella and huella != antes.huella:
        raise NoSePuedeRevisar(
            tr("El archivo ha cambiado desde que se revisó. Vuelve a revisarlo.")
        )
    if not antes.se_puede_limpiar:
        raise NoSePuedeRevisar(antes.advertencias[0])

    decidibles = {h.clave for h in antes.de(Arreglo.DECIDIR)}
    if desconocidos := set(elegidos) - decidibles:
        raise NoSePuedeRevisar(tr("Este archivo no tiene: {0}.", ", ".join(sorted(desconocidos))))
    claves = set(elegidos)
    objetivo = [h for h in antes.hallazgos if h.arreglo is Arreglo.AUTOMATICO or h.clave in claves]
    if zonas and not antes.se_puede_tachar:
        raise NoSePuedeRevisar(tr("Este archivo no se puede tachar aquí. Expórtalo a PDF primero."))
    if not objetivo and not zonas:
        raise NoSePuedeRevisar(tr("No hay nada que quitar, así que no hace falta una copia."))

    familia = _familia(datos)
    extension, avisos, repetidos = ruta.suffix, [], []
    if familia == "imagen":
        copia = datos
        if zonas:
            copia, nueva = imagenes.tachar(datos, zonas.get(0, []))
            extension = nueva or extension
        copia = imagenes.limpiar_bytes(copia)
        if extension != ruta.suffix:
            avisos.append(
                tr("La copia es JPEG, porque una foto HEIC no se puede volver a crear aquí.")
            )
    elif familia == "pdf":
        copia = pdf.limpiar_bytes(datos, claves, zonas)
        repetidos = _repetidos(datos, zonas, copia) if zonas else []
    else:
        copia = OFFICE[familia].limpiar_bytes(datos, claves)

    despues = _analizar(ruta.with_suffix(extension), copia, palabras)
    sin_texto = tr(pdf.SIN_TEXTO)
    if sin_texto not in antes.sin_revisar:
        # Esas páginas no están escaneadas: las acaba de convertir en imagen el programa.
        despues.sin_revisar = [t for t in despues.sin_revisar if t != sin_texto]
    restos = {h.clave for h in despues.hallazgos} & {h.clave for h in objetivo}
    if restos:
        titulos = enumerar(h.titulo for h in objetivo if h.clave in restos)
        raise NoSePuedeRevisar(
            tr("No se ha podido quitar del todo: {0}. No se guarda la copia.", titulos)
        )
    if not _comprobar_contenido(familia, datos, copia, claves, zonas):
        raise NoSePuedeRevisar(tr("La copia no conserva bien el contenido, así que se descarta."))

    destino = _guardar(ruta, Path(carpeta) if carpeta else ruta.parent, copia, extension)
    despues.ruta = destino
    quitado = [h.titulo for h in objetivo]
    if zonas:
        total = sum(map(len, zonas.values()))
        quitado.insert(0, tr("1 zona tachada") if total == 1 else tr("{0} zonas tachadas", total))
    return Resultado(destino, quitado, despues, avisos, repetidos)

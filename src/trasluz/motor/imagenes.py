"""Fotos JPEG, PNG y WebP.

La limpieza no recomprime: copia los bloques que forman la imagen y descarta el resto.
Solo se conserva lo que figura en una lista de bloques permitidos, así que un tipo de dato
oculto que no conozcamos también desaparece.
"""

from __future__ import annotations

import contextlib
import io
import math
import struct
import warnings
import zlib
from dataclasses import dataclass, field

import pi_heif
from PIL import Image, ImageChops, ImageDraw, ImageStat

from ..idioma import pendiente, tr
from . import heif
from .modelo import Analisis, Arreglo, Gravedad, Hallazgo, NoSePuedeRevisar, Vista, Zona

# Solo hacen falta los píxeles de la imagen principal: cuanto menos lea, mejor.
pi_heif.register_heif_opener(thumbnails=False, depth_images=False, aux_images=False)

MAX_PIXELES = 100_000_000
FORMATOS = {
    "JPEG": pendiente("Foto JPEG"),
    "PNG": pendiente("Imagen PNG"),
    "WEBP": pendiente("Imagen WebP"),
    "HEIF": pendiente("Foto HEIC"),
}

PNG_FIRMA = b"\x89PNG\r\n\x1a\n"
PNG_PERMITIDOS = {
    b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS", b"cHRM", b"gAMA", b"iCCP", b"sRGB", b"sBIT",
    b"bKGD", b"pHYs", b"cICP", b"mDCV", b"cLLI", b"acTL", b"fcTL", b"fdAT",
}  # fmt: skip
WEBP_PERMITIDOS = {b"VP8 ", b"VP8L", b"VP8X", b"ALPH", b"ANIM", b"ANMF", b"ICCP"}


@dataclass
class _Partes:
    """Archivo separado en lo que se conserva y lo que sobra."""

    formato: str
    limpio: bytes
    sobra: list[tuple[str, bytes]] = field(default_factory=list)
    con_video: bool = False


# ---------------------------------------------------------------- lectura por bloques


def detectar(datos: bytes) -> str | None:
    if datos.startswith(b"\xff\xd8\xff"):
        return "JPEG"
    if datos.startswith(PNG_FIRMA):
        return "PNG"
    if datos[:4] == b"RIFF" and datos[8:12] == b"WEBP":
        return "WEBP"
    return "HEIF" if heif.detectar(datos) else None


def _exif_orientacion(orientacion: int) -> bytes:
    """EXIF mínimo que solo dice cómo girar la foto (formato TIFF)."""
    return b"II*\0" + struct.pack("<IHHHIHHI", 8, 1, 0x0112, 3, 1, orientacion, 0, 0)


def _es_exif_minimo(tiff: bytes) -> bool:
    return any(tiff == _exif_orientacion(n) for n in range(1, 9))


def _separar_jpeg(datos: bytes, orientacion: int) -> _Partes:
    salida, sobra = bytearray(b"\xff\xd8"), []
    if orientacion != 1:
        cuerpo = b"Exif\0\0" + _exif_orientacion(orientacion)
        salida += b"\xff\xe1" + struct.pack(">H", len(cuerpo) + 2) + cuerpo
    i, fin = 2, len(datos)
    while True:
        if i >= fin or datos[i] != 0xFF:
            raise NoSePuedeRevisar(tr("La foto está dañada o incompleta."))
        while i < fin and datos[i] == 0xFF:
            i += 1
        if i >= fin:
            raise NoSePuedeRevisar(tr("La foto está dañada o incompleta."))
        marca = datos[i]
        i += 1
        if marca == 0xD9:
            salida += b"\xff\xd9"
            break
        if marca == 0x01 or 0xD0 <= marca <= 0xD7:
            salida += bytes((0xFF, marca))
            continue
        if i + 2 > fin:
            raise NoSePuedeRevisar(tr("La foto está dañada o incompleta."))
        largo = struct.unpack(">H", datos[i : i + 2])[0]
        if largo < 2 or i + largo > fin:
            raise NoSePuedeRevisar(tr("La foto está dañada o incompleta."))
        cuerpo = datos[i + 2 : i + largo]
        i += largo
        if marca == 0xE0 and cuerpo.startswith(b"JFIF\0") and len(cuerpo) >= 14:
            if len(cuerpo) > 14:
                sobra.append(("miniatura", cuerpo[14:]))
            cuerpo = cuerpo[:12] + b"\0\0"
        elif marca == 0xEE and cuerpo.startswith(b"Adobe"):
            cuerpo = cuerpo[:12]
        elif marca == 0xE2 and cuerpo.startswith(b"ICC_PROFILE\0"):
            pass
        elif marca == 0xFE or 0xE0 <= marca <= 0xEF:
            nombre = {0xFE: "comentario", 0xED: "iptc", 0xEB: "c2pa"}.get(marca, "otros")
            if marca == 0xE1:
                nombre = "exif" if cuerpo.startswith(b"Exif\0") else "xmp"
                if nombre == "exif" and _es_exif_minimo(cuerpo[6:]):
                    continue
            elif marca == 0xE0:
                nombre = "miniatura"
            sobra.append((nombre, cuerpo))
            continue
        salida += bytes((0xFF, marca)) + struct.pack(">H", len(cuerpo) + 2) + cuerpo
        if marca == 0xDA:
            inicio = i
            while True:
                i = datos.find(b"\xff", i)
                if i < 0 or i + 1 >= fin:
                    raise NoSePuedeRevisar(tr("La foto está dañada o incompleta."))
                siguiente = datos[i + 1]
                if siguiente == 0 or 0xD0 <= siguiente <= 0xD7:
                    i += 2
                elif siguiente == 0xFF:
                    i += 1
                else:
                    break
            salida += datos[inicio:i]
    if datos[i:].strip(b"\0"):
        sobra.append(("cola", datos[i:]))
    return _Partes("JPEG", bytes(salida), sobra)


def _separar_png(datos: bytes, orientacion: int) -> _Partes:
    salida, sobra = bytearray(PNG_FIRMA), []
    i, visto_fin = 8, False
    while i + 12 <= len(datos):
        largo = struct.unpack(">I", datos[i : i + 4])[0]
        tipo = datos[i + 4 : i + 8]
        if i + 12 + largo > len(datos):
            break
        cuerpo = datos[i + 8 : i + 8 + largo]
        if tipo in PNG_PERMITIDOS:
            salida += datos[i : i + 12 + largo]
        elif tipo == b"eXIf":
            if not _es_exif_minimo(cuerpo):
                sobra.append(("exif", cuerpo))
        elif tipo in (b"tEXt", b"zTXt", b"iTXt"):
            sobra.append(("xmp" if cuerpo.startswith(b"XML:com.adobe.xmp") else "texto", cuerpo))
        else:
            sobra.append(("c2pa" if tipo == b"caBX" else "otros", cuerpo))
        i += 12 + largo
        if tipo == b"IHDR" and orientacion != 1:
            exif = b"eXIf" + _exif_orientacion(orientacion)
            salida += struct.pack(">I", len(exif) - 4) + exif + struct.pack(">I", zlib.crc32(exif))
        if tipo == b"IEND":
            visto_fin = True
            break
    if not visto_fin:
        raise NoSePuedeRevisar(tr("La imagen está dañada o incompleta."))
    if datos[i:].strip(b"\0"):
        sobra.append(("cola", datos[i:]))
    return _Partes("PNG", bytes(salida), sobra)


def _separar_webp(datos: bytes, orientacion: int) -> _Partes:
    declarado = struct.unpack("<I", datos[4:8])[0] + 8
    if declarado > len(datos) + 1:
        raise NoSePuedeRevisar(tr("La imagen está dañada o incompleta."))
    trozos, sobra, i = [], [], 12
    while i + 8 <= min(declarado, len(datos)):
        tipo = datos[i : i + 4]
        largo = struct.unpack("<I", datos[i + 4 : i + 8])[0]
        cuerpo = datos[i + 8 : i + 8 + largo]
        if len(cuerpo) != largo:
            raise NoSePuedeRevisar(tr("La imagen está dañada o incompleta."))
        i += 8 + largo + (largo & 1)
        if tipo in WEBP_PERMITIDOS:
            trozos.append([tipo, cuerpo])
        elif tipo == b"EXIF":
            tiff = cuerpo[6:] if cuerpo.startswith(b"Exif\0\0") else cuerpo
            if not _es_exif_minimo(tiff):
                sobra.append(("exif", cuerpo))
        else:
            sobra.append(({b"XMP ": "xmp", b"C2PA": "c2pa"}.get(tipo, "otros"), cuerpo))
    if datos[declarado:].strip(b"\0"):
        sobra.append(("cola", datos[declarado:]))
    extendido = trozos and trozos[0][0] == b"VP8X" and len(trozos[0][1]) >= 10
    if extendido:
        marcas = trozos[0][1][0] & ~0x0C  # sin EXIF ni XMP
        if orientacion != 1:
            marcas |= 0x08
            trozos.append([b"EXIF", _exif_orientacion(orientacion)])
        trozos[0][1] = bytes((marcas,)) + trozos[0][1][1:]
    cuerpo = b"WEBP"
    for tipo, dato in trozos:
        cuerpo += tipo + struct.pack("<I", len(dato)) + dato + (b"\0" if len(dato) & 1 else b"")
    return _Partes("WEBP", b"RIFF" + struct.pack("<I", len(cuerpo)) + cuerpo, sobra)


# ---------------------------------------------------------------- interpretación


def _abrir(datos: bytes, formato: str) -> Image.Image:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            imagen = Image.open(io.BytesIO(datos), formats=[formato])
            if imagen.width * imagen.height > MAX_PIXELES:
                raise NoSePuedeRevisar(
                    tr("La imagen es demasiado grande para revisarla con seguridad.")
                )
            return imagen
    except NoSePuedeRevisar:
        raise
    except Exception as error:
        raise NoSePuedeRevisar(tr("La imagen está dañada o no es válida.")) from error


def _leer_exif(datos: bytes, formato: str):
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            if formato == "HEIF":
                exif = Image.Exif()
                if tiff := heif.separar(datos).exif:
                    exif.load(b"Exif\0\0" + tiff)
            else:
                exif = _abrir(datos, formato).getexif()
            return exif, dict(exif.get_ifd(0x8769)), dict(exif.get_ifd(0x8825))
    except NoSePuedeRevisar:
        raise
    except Exception:  # EXIF corrupto: se quitará igualmente, aunque no sepamos leerlo
        return Image.Exif(), {}, {}


def _orientacion(exif) -> int:
    valor = exif.get(0x0112, 1)
    return valor if isinstance(valor, int) and 1 <= valor <= 8 else 1


def separar(datos: bytes) -> _Partes:
    formato = detectar(datos)
    if formato is None:
        raise NoSePuedeRevisar(tr("No es una imagen JPEG, PNG o WebP."))
    if formato == "HEIF":
        # Primero se comprueba la estructura aquí: el lector externo confía demasiado en ella.
        partes = heif.separar(datos)
        _abrir(datos, formato).close()
        return _Partes("HEIF", partes.limpio, partes.sobra, partes.con_video)
    _abrir(datos, formato)
    orientacion = _orientacion(_leer_exif(datos, formato)[0])
    funcion = {"JPEG": _separar_jpeg, "PNG": _separar_png, "WEBP": _separar_webp}[formato]
    return funcion(datos, orientacion)


def _coordenadas(gps: dict) -> str | None:
    try:
        valores = []
        for ref, dato in ((1, 2), (3, 4)):
            g, m, s = (float(v) for v in gps[dato])
            grados = g + m / 60 + s / 3600
            valores.append(-grados if str(gps.get(ref, "")).strip("\0 ") in ("S", "W") else grados)
        if not (abs(valores[0]) <= 90 and abs(valores[1]) <= 180):
            return None
        return f"{valores[0]:.5f}, {valores[1]:.5f}"
    except Exception:
        return None


def _texto(valor) -> str:
    if isinstance(valor, bytes):
        # Los campos XP* de Windows van en UTF-16.
        codigo = "utf-16-le" if valor[1:2] == b"\0" else "utf-8"
        valor = valor.decode(codigo, "replace")
    elif isinstance(valor, str):
        # Muchos móviles guardan UTF-8 donde el formato solo prevé ASCII.
        with contextlib.suppress(UnicodeError):
            valor = valor.encode("latin-1").decode("utf-8")
    return str(valor).strip("\0 ")


def _textos_png(cuerpo: bytes) -> str:
    clave, _, resto = cuerpo.partition(b"\0")
    nombre = clave.decode("latin-1", "replace")
    if resto[:1] in (b"\0", b"\1") or not resto.isascii():
        return nombre
    return f"{nombre}: {resto.decode('latin-1')[:200]}"


def analizar_bytes(datos: bytes) -> tuple[str, list[Hallazgo]]:
    partes = separar(datos)
    exif, detalle, gps = _leer_exif(datos, partes.formato)
    grupos: dict[str, list[bytes]] = {}
    for nombre, cuerpo in partes.sobra:
        grupos.setdefault(nombre, []).append(cuerpo)
    hallazgos = []

    def anotar(clave, titulo, explicacion, gravedad, pruebas=()):
        hallazgos.append(
            Hallazgo.crear(clave, titulo, explicacion, gravedad, Arreglo.AUTOMATICO, pruebas)
        )

    explicado = False
    gps_en_xmp = any(b"GPSLatitude" in c for c in grupos.get("xmp", ()))
    if gps.get(2) or gps.get(4) or gps_en_xmp:
        explicado = explicado or "exif" in grupos and bool(gps)
        lugar = _coordenadas(gps)
        anotar(
            "imagen.gps",
            tr("Ubicación exacta de la foto"),
            tr("Cualquiera puede ver en un mapa dónde se hizo."),
            Gravedad.ALTA,
            [tr("Coordenadas: {0}", lugar)] if lugar else [tr("Coordenadas GPS")],
        )
    autor = {
        tr("Autor"): exif.get(0x013B),
        tr("Autor (Windows)"): exif.get(0x9C9D),
        tr("Copyright"): exif.get(0x8298),
        tr("Propietario de la cámara"): detalle.get(0xA430),
        tr("Título"): exif.get(0x9C9B),
        tr("Comentario"): exif.get(0x9C9C),
        tr("Descripción"): exif.get(0x010E),
    }
    pruebas = [tr("{0}: {1}", k, _texto(v)) for k, v in autor.items() if v and _texto(v)]
    if pruebas:
        explicado = True
        anotar(
            "imagen.autor",
            tr("Nombres y comentarios guardados en la foto"),
            tr("No se ven al abrirla, pero viajan dentro del archivo."),
            Gravedad.MEDIA,
            pruebas,
        )
    equipo = {
        tr("Dispositivo"): " ".join(
            filter(None, (_texto(exif.get(t) or "") for t in (0x010F, 0x0110)))
        ),
        tr("Número de serie"): _texto(detalle.get(0xA431) or ""),
        tr("Fecha"): _texto(detalle.get(0x9003) or exif.get(0x0132) or ""),
        tr("Programa"): _texto(exif.get(0x0131) or ""),
    }
    pruebas = [tr("{0}: {1}", k, v) for k, v in equipo.items() if v]
    if pruebas:
        explicado = True
        anotar(
            "imagen.equipo",
            tr("Fecha y dispositivo"),
            tr("Indica cuándo se creó la imagen y con qué."),
            Gravedad.BAJA,
            pruebas,
        )
    if "texto" in grupos:
        anotar(
            "imagen.texto",
            tr("Texto oculto en la imagen"),
            tr(
                "Algunos programas guardan aquí notas, rutas o las instrucciones usadas para "
                "crear la imagen."
            ),
            Gravedad.MEDIA,
            [_textos_png(c) for c in grupos["texto"]],
        )
    if "cola" in grupos:
        total = sum(map(len, grupos["cola"]))
        anotar(
            "imagen.cola",
            tr("Datos añadidos detrás de la imagen"),
            tr("Puede ser el vídeo de una foto en movimiento u otra imagen completa."),
            Gravedad.MEDIA,
            [tr("{0:.1f} KB escondidos al final", total / 1024)],
        )
    if "c2pa" in grupos:
        anotar(
            "imagen.origen",
            tr("Credenciales de origen"),
            tr(
                "Acreditan cómo se creó o editó la imagen. Se pierden en la copia, así que "
                "conserva el original si las necesitas."
            ),
            Gravedad.BAJA,
        )
    resto = {
        "exif": tr("Datos de cámara (EXIF)"),
        "xmp": tr("Historial de edición (XMP)"),
        "iptc": tr("Ficha de fotografía (IPTC)"),
        "comentario": tr("Comentario interno"),
        "miniatura": tr("Miniatura incrustada"),
        "otros": tr("Datos del programa"),
    }
    nombres = [v for k, v in resto.items() if k in grupos and not (k == "exif" and explicado)]
    if nombres:
        anotar(
            "imagen.otros",
            tr("Otros datos técnicos"),
            tr(
                "No hacen falta para ver la imagen y pueden incluir nombres o versiones anteriores."
            ),
            # Si los datos de la cámara no se dejan leer, no se puede decir que sean menores.
            Gravedad.MEDIA if "exif" in grupos and not len(exif) else Gravedad.BAJA,
            nombres,
        )
    return tr(FORMATOS[partes.formato]), hallazgos


def _mismos_pixeles(a: bytes, b: bytes, formato: str) -> bool:
    with _abrir(a, formato) as uno, _abrir(b, formato) as dos:
        if (uno.size, uno.mode, getattr(uno, "n_frames", 1)) != (
            dos.size,
            dos.mode,
            getattr(dos, "n_frames", 1),
        ):
            return False
        # En HEIC el giro es una propiedad de la imagen, no un dato EXIF.
        if formato != "HEIF" and _orientacion(_leer_exif(a, formato)[0]) != _orientacion(
            _leer_exif(b, formato)[0]
        ):
            # Solo WebP sin cabecera extendida, que no puede llevar EXIF y siempre vale 1.
            return False
        for n in range(min(getattr(uno, "n_frames", 1), 300)):
            if n:
                uno.seek(n)
                dos.seek(n)
            try:
                uno.load()
                dos.load()
            except Exception as error:
                raise NoSePuedeRevisar(tr("La imagen está dañada o incompleta.")) from error
            if uno.getpalette() != dos.getpalette() or uno.tobytes() != dos.tobytes():
                return False
    return True


def limpiar_bytes(datos: bytes, comprobar: bool = True) -> bytes:
    partes = separar(datos)
    if comprobar and not _mismos_pixeles(datos, partes.limpio, partes.formato):
        raise NoSePuedeRevisar(
            tr("La copia no quedó idéntica a la imagen original, así que se descarta.")
        )
    return partes.limpio


def analizar(datos: bytes) -> Analisis:
    tipo, hallazgos = analizar_bytes(datos)
    partes = separar(datos)
    analisis = Analisis(tipo, hallazgos, se_puede_tachar=not _animada(datos, partes.formato))
    if partes.con_video:
        analisis.sin_revisar.append(tr("La foto lleva una secuencia de vídeo que no se revisa."))
    return analisis


def _animada(datos: bytes, formato: str) -> bool:
    if formato == "HEIF":
        return False  # si hay varias imágenes, se tacha y se guarda solo la principal
    with _abrir(datos, formato) as imagen:
        return getattr(imagen, "n_frames", 1) > 1


_GIROS = {
    2: Image.Transpose.FLIP_LEFT_RIGHT,
    3: Image.Transpose.ROTATE_180,
    4: Image.Transpose.FLIP_TOP_BOTTOM,
    5: Image.Transpose.TRANSPOSE,
    6: Image.Transpose.ROTATE_270,
    7: Image.Transpose.TRANSVERSE,
    8: Image.Transpose.ROTATE_90,
}


def _giro(datos: bytes, formato: str):
    return None if formato == "HEIF" else _GIROS.get(_orientacion(_leer_exif(datos, formato)[0]))


def _transparente(imagen: Image.Image) -> bool:
    return "transparency" in imagen.info or imagen.mode in ("RGBA", "LA", "PA")


def vista(datos: bytes, _pagina: int = 0, lado: int = 1500) -> Vista:
    """Miniatura nueva, ya girada, para enseñarla en la ventana."""
    formato = detectar(datos)
    if formato is None:
        raise NoSePuedeRevisar(tr("No es una foto que se pueda mostrar."))
    with _abrir(datos, formato) as imagen:
        try:
            if formato == "JPEG":
                imagen.draft("RGB", (lado, lado))
            modo = "RGBA" if _transparente(imagen) else "RGB"
            mini = imagen.convert(modo)
            mini.thumbnail((lado, lado), Image.Resampling.LANCZOS)
            giro = _giro(datos, formato)
            if giro is not None:
                mini = mini.transpose(giro)
            salida = io.BytesIO()
            mini.save(salida, "PNG")
        except Exception as error:
            raise NoSePuedeRevisar(tr("La imagen está dañada o incompleta.")) from error
    return Vista(salida.getvalue())


# ---------------------------------------------------------------- tachar


def en_pixeles(zona: Zona, ancho: int, alto: int) -> tuple[int, int, int, int]:
    """Zona en píxeles, redondeada hacia fuera para no dejar un borde sin tapar."""
    x, y, an, al = zona
    x0, y0 = max(0, math.floor(x * ancho)), max(0, math.floor(y * alto))
    x1, y1 = min(ancho, math.ceil((x + an) * ancho)), min(alto, math.ceil((y + al) * alto))
    return x0, y0, max(x1, x0 + 1), max(y1, y0 + 1)


def pintar_zonas(imagen: Image.Image, zonas: list[Zona]) -> None:
    negro = {"CMYK": (0, 0, 0, 255), "RGBA": (0, 0, 0, 255), "LA": (0, 255)}.get(
        imagen.mode, 0 if len(imagen.getbands()) == 1 else (0, 0, 0)
    )
    lapiz = ImageDraw.Draw(imagen)
    for zona in zonas:
        x0, y0, x1, y1 = en_pixeles(zona, *imagen.size)
        lapiz.rectangle((x0, y0, x1 - 1, y1 - 1), fill=negro)


def bien_tachada(final: Image.Image, pintada: Image.Image, zonas: list[Zona]) -> bool:
    """La copia es negra en cada zona e igual que la original en el resto."""
    if final.size != pintada.size:
        return False
    final, pintada = final.convert("RGB"), pintada.convert("RGB")
    for zona in zonas:
        x0, y0, x1, y1 = en_pixeles(zona, *final.size)
        lado = min(x1 - x0, y1 - y0)
        borde = 2 if lado > 6 else 1 if lado > 3 else 0
        dentro = final.crop((x0 + borde, y0 + borde, x1 - borde, y1 - borde))
        if max(alto for _, alto in dentro.getextrema()) > (32 if borde else 150):
            return False
    return max(ImageStat.Stat(ImageChops.difference(final, pintada)).mean) < 6


def tachar(datos: bytes, zonas: list[Zona]) -> tuple[bytes, str | None]:
    """Imagen nueva con las zonas en negro, y su extensión si cambia de formato."""
    formato = detectar(datos)
    if _animada(datos, formato):
        raise NoSePuedeRevisar(tr("No se puede tachar una imagen animada."))
    try:
        with _abrir(datos, formato) as original:
            perfil = original.info.get("icc_profile")
            modo = original.mode
            if modo not in ("RGB", "L", "CMYK", "RGBA", "LA"):
                modo = "RGBA" if _transparente(original) else "RGB"
            imagen = original.convert(modo)
        giro = _giro(datos, formato)
        if giro is not None:
            imagen = imagen.transpose(giro)
        if formato == "HEIF" and imagen.mode not in ("RGB", "L"):
            imagen = imagen.convert("RGB")
        imagen.info = {}  # nada de lo que traía el original pasa a la copia
        pintar_zonas(imagen, zonas)
        salida = io.BytesIO()
        extra = {"icc_profile": perfil} if perfil else {}
        if formato == "PNG":
            imagen.save(salida, "PNG", **extra)
        elif formato == "WEBP":
            sin_perdida = b"VP8L" in datos[12:64]
            imagen.save(salida, "WEBP", quality=95, method=4, lossless=sin_perdida, **extra)
        else:
            imagen.save(salida, "JPEG", quality=95, subsampling=0, **extra)
        copia = salida.getvalue()
        with Image.open(io.BytesIO(copia), formats=["PNG", "WEBP", "JPEG"]) as final:
            final.load()
            if not bien_tachada(final, imagen, zonas):
                raise NoSePuedeRevisar(
                    tr("El tachón no ha quedado bien, así que no se guarda nada.")
                )
    except NoSePuedeRevisar:
        raise
    except Exception as error:
        raise NoSePuedeRevisar(tr("La imagen está dañada o incompleta.")) from error
    return copia, ".jpg" if formato == "HEIF" else None

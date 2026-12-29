"""Tipos de datos que comparten el motor, la terminal y la ventana."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum, IntEnum
from pathlib import Path

from ..idioma import Mensaje, tr

MAX_PRUEBAS = 6
MAX_LARGO_PRUEBA = 160


class NoSePuedeRevisar(Exception):
    """El archivo no se puede revisar o limpiar. El mensaje es para el usuario."""


class Gravedad(IntEnum):
    BAJA = 1
    MEDIA = 2
    ALTA = 3


class Arreglo(str, Enum):
    AUTOMATICO = "automatico"  # dato técnico: se quita siempre en la copia
    DECIDIR = "decidir"  # forma parte del contenido: decide la persona
    AVISO = "aviso"  # la herramienta no lo cambia


class Veredicto(str, Enum):
    PARAR = "parar"
    REVISAR = "revisar"
    INCOMPLETO = "incompleto"
    NADA = "nada"


@dataclass(frozen=True)
class Hallazgo:
    clave: str
    titulo: str
    explicacion: str
    gravedad: Gravedad
    arreglo: Arreglo
    pruebas: tuple[str, ...] = ()
    accion: str = ""
    marcado: bool = False

    @staticmethod
    def crear(clave, titulo, explicacion, gravedad, arreglo, pruebas=(), accion="", marcado=False):
        """Crea un hallazgo con las pruebas saneadas, sin repetir y acortadas."""
        limpias: list[str] = []
        for prueba in pruebas:
            texto = _sanear(prueba)
            if texto and texto not in limpias:
                limpias.append(texto)
        extra = len(limpias) - MAX_PRUEBAS
        if extra > 0:
            limpias = [*limpias[:MAX_PRUEBAS], tr("y {0} más", extra)]
        return Hallazgo(
            clave, titulo, explicacion, gravedad, arreglo, tuple(limpias), accion, marcado
        )


@dataclass
class Analisis:
    """Lo que devuelve cada formato. El núcleo lo completa con las búsquedas en el texto."""

    tipo: str
    hallazgos: list[Hallazgo]
    sin_revisar: list[str] = field(default_factory=list)
    advertencias: list[str] = field(default_factory=list)
    paginas: list[int] = field(default_factory=list)
    textos: list[tuple[str, str]] = field(default_factory=list)  # (lugar, texto)
    # Números sueltos: solo se comparan con las palabras privadas, porque una cifra cualquiera
    # de una hoja de cálculo puede parecer un teléfono.
    numeros: list[tuple[str, str]] = field(default_factory=list)
    se_puede_limpiar: bool = True
    se_puede_tachar: bool = False


@dataclass
class Informe:
    ruta: Path
    tipo: str
    huella: str
    hallazgos: list[Hallazgo] = field(default_factory=list)
    sin_revisar: list[str] = field(default_factory=list)
    advertencias: list[str] = field(default_factory=list)
    se_puede_limpiar: bool = True
    se_puede_tachar: bool = False
    paginas: list[int] = field(default_factory=list)  # con algo que señalar, desde 0
    familia: str = ""  # imagen, pdf, word, excel o powerpoint

    @property
    def veredicto(self) -> Veredicto:
        if any(h.gravedad is Gravedad.ALTA for h in self.hallazgos):
            return Veredicto.PARAR
        if self.hallazgos:
            return Veredicto.REVISAR
        # Nunca se da por bueno un archivo que no se ha revisado entero.
        return Veredicto.INCOMPLETO if self.sin_revisar else Veredicto.NADA

    def de(self, arreglo: Arreglo) -> list[Hallazgo]:
        return [h for h in self.hallazgos if h.arreglo is arreglo]

    def ordenar(self) -> None:
        self.hallazgos.sort(key=lambda h: -h.gravedad)

    def a_dict(self) -> dict:
        datos = asdict(self)
        datos["ruta"] = str(self.ruta)
        datos["veredicto"] = self.veredicto.value
        for hallazgo in datos["hallazgos"]:
            hallazgo["gravedad"] = Gravedad(hallazgo["gravedad"]).name.lower()
            hallazgo["arreglo"] = Arreglo(hallazgo["arreglo"]).value
        return datos


@dataclass
class Marca:
    """Zona señalada en la vista previa, en proporción al tamaño de la página."""

    clase: str  # tapado, invisible, nota o tachon
    x: float
    y: float
    ancho: float
    alto: float


@dataclass
class Vista:
    """Lo necesario para enseñar un archivo sin volver a abrirlo en la ventana."""

    imagen: bytes = b""  # PNG creado por el motor, nunca el archivo original
    marcas: list[Marca] = field(default_factory=list)
    pagina: int = 0
    total: int = 1
    # Texto de Word: (es título, [(texto, clase)]).
    parrafos: list[tuple[bool, list[tuple[str, str]]]] = field(default_factory=list)
    # Celdas de Excel: filas de (texto, clase).
    tabla: list[list[tuple[str, str]]] = field(default_factory=list)
    nombre: str = ""  # hoja o diapositiva
    cortado: bool = False
    # Palabras de un PDF con su caja, para tacharlas con un doble clic.
    palabras: list[tuple[str, float, float, float, float]] = field(default_factory=list)


# Zonas que tachar: página -> [(x, y, ancho, alto)], en proporción al tamaño de la página.
Zona = tuple[float, float, float, float]
Zonas = dict[int, list[Zona]]


@dataclass
class Resultado:
    copia: Path
    quitado: list[str]
    informe: Informe  # análisis de la copia, no del original
    avisos: list[str] = field(default_factory=list)
    repetidos: list[str] = field(default_factory=list)  # lo tachado que sigue en otro sitio


def _sanear(prueba: str) -> str:
    """Limpia una prueba. Si está traducida, solo sus datos, para poder cambiarla de idioma."""
    if not isinstance(prueba, Mensaje):
        return texto_seguro(str(prueba))
    datos = tuple(_sanear(d) if isinstance(d, str) else d for d in prueba.datos)
    limpia = Mensaje(prueba.clave, datos)
    if len(limpia) > MAX_LARGO_PRUEBA and datos and isinstance(datos[-1], str):
        cabe = max(20, len(datos[-1]) - (len(limpia) - MAX_LARGO_PRUEBA))
        limpia = Mensaje(prueba.clave, (*datos[:-1], texto_seguro(str(datos[-1]), cabe)))
    return limpia


def texto_seguro(texto: str, largo: int = MAX_LARGO_PRUEBA) -> str:
    """Quita controles y marcas invisibles que podrían engañar en pantalla o terminal."""
    visible = "".join(c if c.isprintable() else " " for c in texto)
    visible = " ".join(visible.split())
    return visible if len(visible) <= largo else visible[: largo - 1].rstrip() + "…"

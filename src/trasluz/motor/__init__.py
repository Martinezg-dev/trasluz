"""Motor de análisis y limpieza. No depende de la interfaz ni usa la red."""

from .modelo import Arreglo, Gravedad, Hallazgo, Informe, NoSePuedeRevisar, Resultado, Veredicto
from .nucleo import analizar, limpiar

__all__ = [
    "Arreglo",
    "Gravedad",
    "Hallazgo",
    "Informe",
    "NoSePuedeRevisar",
    "Resultado",
    "Veredicto",
    "analizar",
    "limpiar",
]

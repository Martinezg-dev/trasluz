"""Ejecuta el motor en procesos aparte, con tiempo y memoria limitados.

Un archivo preparado para atacar o bloquear el programa solo afecta a ese proceso. Los procesos
se reutilizan unas cuantas veces, porque arrancar uno cuesta más que revisar un archivo normal.
"""

from __future__ import annotations

import atexit
import multiprocessing
import sys
import threading

from .. import idioma
from ..idioma import tr
from .modelo import NoSePuedeRevisar
from .nucleo import analizar, limpiar, localizar, ver

ESPERA = 180  # segundos
MEMORIA = 4 * 1024**3
USOS = 25  # trabajos antes de renovar un proceso

_ACCIONES = {"analizar": analizar, "limpiar": limpiar, "ver": ver, "localizar": localizar}


def _responder(accion: str, argumentos: tuple) -> tuple[str, object]:
    try:
        return "bien", _ACCIONES[accion](*argumentos)
    except NoSePuedeRevisar as error:
        return "aviso", error.args[0]
    except (MemoryError, RecursionError):
        return "aviso", tr("El archivo necesita demasiada memoria para revisarlo.")
    except Exception as error:
        # El tipo ayuda a informar del fallo; el mensaje podría llevar datos del archivo.
        return "aviso", tr("Fallo inesperado al leer el archivo ({0}).", type(error).__name__)


def _bucle(tubo) -> None:
    if sys.platform.startswith("linux"):
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (MEMORIA, MEMORIA))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    try:
        while True:
            codigo, accion, argumentos = tubo.recv()
            idioma.poner(codigo)
            tubo.send(_responder(accion, argumentos))
    except (EOFError, OSError, KeyboardInterrupt):
        return  # el programa principal ha terminado


class _Obrero:
    def __init__(self):
        contexto = multiprocessing.get_context("spawn")
        self.tubo, otro = contexto.Pipe()
        self.proceso = contexto.Process(target=_bucle, args=(otro,), daemon=True)
        self.proceso.start()
        otro.close()
        self.usos = 0

    def pedir(self, accion: str, argumentos: tuple, espera: float):
        self.usos += 1
        try:
            self.tubo.send((idioma.actual(), accion, argumentos))
            if not self.tubo.poll(espera):
                raise NoSePuedeRevisar(
                    tr("El archivo tarda demasiado en revisarse, así que se ha parado.")
                )
            return self.tubo.recv()
        except (EOFError, OSError) as error:
            raise NoSePuedeRevisar(
                tr("El archivo ha hecho fallar al lector. Trátalo con cuidado.")
            ) from error

    def cerrar(self) -> None:
        self.tubo.close()
        if self.proceso.is_alive():
            self.proceso.kill()
        self.proceso.join(5)


_libres: list[_Obrero] = []
_cerrojo = threading.Lock()


def ejecutar(accion: str, *argumentos, espera: float = ESPERA):
    with _cerrojo:
        obrero = _libres.pop() if _libres else None
    if obrero is None or not obrero.proceso.is_alive():
        if obrero:
            obrero.cerrar()
        obrero = _Obrero()
    try:
        estado, valor = obrero.pedir(accion, argumentos, espera)
    except BaseException:
        obrero.cerrar()  # colgado o roto: no se reutiliza
        raise
    if obrero.usos >= USOS:
        obrero.cerrar()
    else:
        with _cerrojo:
            _libres.append(obrero)
    if estado == "bien":
        return valor
    raise NoSePuedeRevisar(valor)


@atexit.register
def cerrar() -> None:
    with _cerrojo:
        while _libres:
            _libres.pop().cerrar()

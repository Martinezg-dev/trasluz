"""Uso desde la terminal."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from . import __version__, constancia, idioma, integracion, preferencias
from .idioma import pendiente, tr
from .motor import Arreglo, Gravedad, Informe, NoSePuedeRevisar, Veredicto
from .motor.aislado import ejecutar
from .motor.lotes import buscar
from .motor.modelo import texto_seguro

FRASES = {
    Veredicto.PARAR: ("31", pendiente("No lo envíes así")),
    Veredicto.REVISAR: ("33", pendiente("Revísalo antes de enviarlo")),
    Veredicto.INCOMPLETO: ("33", pendiente("Revisado solo en parte")),
    Veredicto.NADA: ("32", pendiente("No se ha encontrado nada")),
}
GRUPOS = {
    Arreglo.DECIDIR: pendiente("Tú decides"),
    Arreglo.AUTOMATICO: pendiente("Se quita siempre en la copia"),
    Arreglo.AVISO: pendiente("Solo aviso: cámbialo tú"),
}
CLAVES = {
    "word.comentarios",
    "word.cambios",
    "word.oculto",
    "excel.hojas",
    "excel.comentarios",
    "powerpoint.notas",
    "powerpoint.ocultas",
    "powerpoint.comentarios",
    "pdf.tachado",
    "pdf.invisible",
    "pdf.notas",
    "pdf.adjuntos",
}
MARCAS = {Gravedad.ALTA: "!!", Gravedad.MEDIA: " !", Gravedad.BAJA: " ·"}

SALIDA_NADA, SALIDA_HALLAZGOS, SALIDA_ERROR = 0, 1, 2


def _color(codigo: str, texto: str) -> str:
    if not sys.stdout.isatty() or os.environ.get("NO_COLOR"):
        return texto
    return f"\033[{codigo}m{texto}\033[0m"


def _mostrar(informe: Informe) -> None:
    codigo, frase = FRASES[informe.veredicto]
    print(f"{_color('1', texto_seguro(informe.ruta.name))}  ({informe.tipo})")
    print(f"  {_color(codigo + ';1', tr(frase))}")
    for arreglo, titulo in GRUPOS.items():
        grupo = informe.de(arreglo)
        if not grupo:
            continue
        print(f"\n  {tr(titulo)}")
        for h in grupo:
            clave = f"  [{h.clave}]" if arreglo is Arreglo.DECIDIR else ""
            print(f"  {MARCAS[h.gravedad]} {h.titulo}{_color('2', clave)}")
            for prueba in h.pruebas:
                print(f"       {prueba}")
    for aviso in informe.advertencias:
        print("\n  " + tr("Atención: {0}", texto_seguro(aviso, 400)))
    for limite in informe.sin_revisar:
        print("\n  " + tr("Sin revisar: {0}", texto_seguro(limite, 400)))
    print()


def _argumentos() -> argparse.ArgumentParser:
    analizador = argparse.ArgumentParser(
        prog="trasluz",
        description=tr(
            "Revisa qué datos ocultos lleva un archivo antes de compartirlo. Sin argumentos, "
            "abre la ventana."
        ),
    )
    analizador.add_argument("--version", action="version", version=__version__)
    analizador.add_argument(
        "--idioma", "--lang", choices=tuple(idioma.IDIOMAS), help=tr("idioma: es o en")
    )

    def nombres(espanol: str, ingles: str) -> tuple[str, str]:
        """Las dos formas valen siempre. Delante, la del idioma de ahora."""
        return (espanol, ingles) if idioma.actual() == "es" else (ingles, espanol)

    def orden_nueva(espanol: str, ingles: str, ayuda: str):
        nombre, alias = nombres(espanol, ingles)
        nueva = ordenes.add_parser(nombre, aliases=[alias], help=ayuda)
        nueva.set_defaults(accion=espanol)
        return nueva

    ordenes = analizador.add_subparsers(dest="orden", required=True, metavar=tr("ORDEN"))

    revisar = orden_nueva("revisar", "check", tr("enseña lo que revela, sin cambiar nada"))
    revisar.add_argument(
        "archivos", nargs="+", type=Path, metavar=tr("ARCHIVO"), help=tr("archivos o carpetas")
    )
    revisar.add_argument(
        *nombres("--informe", "--report"),
        dest="informe",
        type=Path,
        metavar="HTML",
        help=tr("guarda un informe"),
    )
    revisar.add_argument("--json", action="store_true", help=tr("resultado para otros programas"))

    limpiar = orden_nueva("limpiar", "clean", tr("crea una copia limpia junto al original"))
    limpiar.add_argument(
        "archivos", nargs="+", type=Path, metavar=tr("ARCHIVO"), help=tr("archivos o carpetas")
    )
    limpiar.add_argument(
        *nombres("--quitar", "--remove"),
        dest="quitar",
        default="",
        metavar=tr("CLAVES"),
        help=tr(
            "lo que quieres quitar además de los datos técnicos, separado por comas; las "
            "claves salen entre corchetes en «revisar»"
        ),
    )
    limpiar.add_argument(
        *nombres("--quitar-todo", "--remove-all"),
        dest="quitar_todo",
        action="store_true",
        help=tr("quita todo lo que se puede"),
    )
    limpiar.add_argument(
        *nombres("--tachar", "--redact"),
        dest="tachar",
        action="append",
        default=[],
        metavar=tr("TEXTO"),
        help=tr("tacha ese texto en los PDF; se puede repetir"),
    )
    limpiar.add_argument(
        *nombres("--tachar-datos", "--redact-personal"),
        dest="tachar_datos",
        action="store_true",
        help=tr("tacha en los PDF los datos personales, las contraseñas y tus palabras privadas"),
    )
    limpiar.add_argument(
        *nombres("--salida", "--output"),
        dest="salida",
        type=Path,
        metavar=tr("CARPETA"),
        help=tr("dónde guardar la copia"),
    )

    for orden in (revisar, limpiar):
        orden.add_argument(
            *nombres("--palabras", "--words"),
            dest="palabras",
            type=Path,
            metavar=tr("ARCHIVO"),
            help=tr("palabras privadas, una por línea; si no, usa las que guardaste en la ventana"),
        )

    integrar = orden_nueva(
        "integrar", "integrate", tr("añade «{0}» al clic derecho", tr(integracion.TITULO))
    )
    integrar.add_argument(
        *nombres("--quitar", "--remove"),
        dest="quitar",
        action="store_true",
        help=tr("deshace el cambio"),
    )
    return analizador


def _archivos(rutas: list[Path]) -> list[Path]:
    encontrados, cortado = buscar(rutas, maximo=10_000)
    if cortado:
        print(tr("Hay demasiados archivos: solo se revisa una parte."), file=sys.stderr)
    if not encontrados:
        print(tr("No hay archivos que se puedan revisar."), file=sys.stderr)
    return encontrados


def _palabras(opciones) -> list[str]:
    try:
        return preferencias.leer_palabras(opciones.palabras)
    except (OSError, UnicodeError):
        raise SystemExit(tr("No se puede leer la lista {0}", opciones.palabras)) from None


def _integrar(opciones) -> int:
    if not integracion.disponible():
        print(tr("Solo está disponible en Windows y Linux."), file=sys.stderr)
        return SALIDA_ERROR
    try:
        (integracion.quitar if opciones.quitar else integracion.instalar)()
    except OSError as error:
        print(tr("No se ha podido cambiar el menú: {0}", error), file=sys.stderr)
        return SALIDA_ERROR
    print(tr("Quitado del clic derecho.") if opciones.quitar else tr("Añadido al clic derecho."))
    return SALIDA_NADA


def _revisar(opciones) -> int:
    informes, revisados, codigo = [], [], SALIDA_NADA
    palabras = _palabras(opciones)
    for ruta in _archivos(opciones.archivos):
        try:
            informe = ejecutar("analizar", ruta, palabras)
        except NoSePuedeRevisar as error:
            codigo = SALIDA_ERROR
            revisados.append(constancia.Revisado(ruta, error=error.args[0]))
            if opciones.json:
                informes.append({"ruta": str(ruta), "veredicto": "error", "error": str(error)})
            else:
                print(f"{texto_seguro(ruta.name)}: {error}\n", file=sys.stderr)
            continue
        revisados.append(constancia.Revisado(ruta, informe))
        if informe.veredicto is Veredicto.INCOMPLETO:
            codigo = SALIDA_ERROR
        elif informe.hallazgos:
            codigo = max(codigo, SALIDA_HALLAZGOS)
        if opciones.json:
            informes.append(informe.a_dict())
        else:
            _mostrar(informe)
    if opciones.json:
        print(json.dumps(informes, ensure_ascii=False, indent=2))
    if opciones.informe:
        try:
            opciones.informe.write_text(constancia.crear(revisados), encoding="utf-8")
        except OSError as error:
            print(tr("No se ha podido guardar el informe: {0}", error), file=sys.stderr)
            return SALIDA_ERROR
        print(
            tr("Informe guardado: {0}", texto_seguro(str(opciones.informe), 1000)), file=sys.stderr
        )
    return codigo


def _limpiar(opciones) -> int:
    codigo = SALIDA_NADA
    palabras = _palabras(opciones)
    pedidas = {c.strip() for c in opciones.quitar.split(",") if c.strip()}
    if desconocidas := pedidas - CLAVES:
        print(tr("Claves desconocidas: {0}", ", ".join(sorted(desconocidas))), file=sys.stderr)
        print(tr("Puedes usar: {0}", ", ".join(sorted(CLAVES))), file=sys.stderr)
        return SALIDA_ERROR
    if opciones.salida and not opciones.salida.is_dir():
        print(tr("No existe la carpeta {0}", opciones.salida), file=sys.stderr)
        return SALIDA_ERROR
    for ruta in _archivos(opciones.archivos):
        try:
            informe = ejecutar("analizar", ruta, palabras)
            decidibles = {h.clave for h in informe.de(Arreglo.DECIDIR)}
            claves = decidibles if opciones.quitar_todo else pedidas & decidibles
            zonas = {}
            if informe.familia == "pdf" and (opciones.tachar or opciones.tachar_datos):
                frases = opciones.tachar + (palabras if opciones.tachar_datos else [])
                zonas, total = ejecutar("localizar", ruta, frases, opciones.tachar_datos)
                print(tr("{0}: {1} coincidencias para tachar.", texto_seguro(ruta.name), total))
            if not claves and not zonas and not informe.de(Arreglo.AUTOMATICO):
                print(tr("{0}: no hay nada que quitar.", texto_seguro(ruta.name)))
                if informe.hallazgos:
                    codigo = max(codigo, SALIDA_HALLAZGOS)
                continue
            resultado = ejecutar(
                "limpiar", ruta, claves, opciones.salida, informe.huella, zonas, palabras
            )
        except NoSePuedeRevisar as error:
            print(f"{texto_seguro(ruta.name)}: {error}", file=sys.stderr)
            codigo = SALIDA_ERROR
            continue
        print(tr("Copia creada: {0}", texto_seguro(str(resultado.copia), 1000)))
        for aviso in resultado.repetidos + resultado.avisos:
            print("  " + tr("Atención: {0}", texto_seguro(aviso, 400)))
        for h in resultado.informe.hallazgos:
            print("  " + tr("Sigue ahí: {0}", h.titulo.lower()))
        if resultado.informe.hallazgos:
            codigo = max(codigo, SALIDA_HALLAZGOS)
    return codigo


def main(argumentos: list[str] | None = None) -> int:
    for flujo in (sys.stdout, sys.stderr):
        if hasattr(flujo, "reconfigure"):
            flujo.reconfigure(encoding="utf-8", errors="replace")
    # El idioma se elige antes de leer las opciones, para que la ayuda también salga en él.
    previo = argparse.ArgumentParser(add_help=False)
    previo.add_argument("--idioma", "--lang", choices=tuple(idioma.IDIOMAS))
    idioma.poner(previo.parse_known_args(argumentos)[0].idioma or preferencias.leer_idioma())
    opciones = _argumentos().parse_args(argumentos)
    ordenes = {"revisar": _revisar, "limpiar": _limpiar, "integrar": _integrar}
    return ordenes[opciones.accion](opciones)


if __name__ == "__main__":
    sys.exit(main())

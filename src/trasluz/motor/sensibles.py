"""Busca datos personales y contraseñas en texto. Las pruebas salen siempre tapadas."""

from __future__ import annotations

import re

from ..idioma import pendiente, tr
from .modelo import Arreglo, Gravedad, Hallazgo
from .textos import Textos

LETRAS_DNI = "TRWAGMYFPDXBNJZSQVHLCKE"

_DNI = re.compile(r"(?<![\w-])([XYZ]?)[ -]?(\d{7,8})[ -]?([A-Z])(?![\w])", re.I)
_IBAN = re.compile(r"(?<!\w)([A-Z]{2}\d{2}(?:[ -]?[A-Z0-9]{4}){2,7}(?:[ -]?[A-Z0-9]{1,3})?)(?!\w)")
_TARJETA = re.compile(r"(?<![\w.,-])(\d(?:[ -]?\d){12,18})(?![\w-]|[.,]\d)")
_CORREO = re.compile(r"(?<![\w.+-])([\w.+-]{1,64}@(?:[\w-]{1,63}\.){1,8}[A-Za-z]{2,24})(?![\w-])")
_TELEFONO = re.compile(
    r"(?<![\w+.,/-])((?:(?:\+|00)34[ .-]?)?[6789]\d{2}(?:[ .-]?\d{3}[ .-]?\d{3}|(?:[ .-]?\d{2}){3}))"
    r"(?![\w/-]|[.,]\d)"
)
# Con el prefijo del país: sin él, cualquier cifra larga parecería un teléfono extranjero.
_INTERNACIONAL = re.compile(
    r"(?<![\w+.,/-])(\+(?!34)[1-9]\d{0,2}[ .-]?(?:\(\d{1,4}\)[ .-]?)?\d{1,5}(?:[ .-]?\d{2,5}){1,4})"
    r"(?![\w/-]|[.,]\d)"
)
# Estos rangos no se asignan nunca, así que no son números reales.
_SSN = re.compile(r"(?<![\w.-])(?!000|666|9)\d{3}-(?!00)\d{2}-(?!0000)\d{4}(?![\w-]|[.,]\d)")
_ESCRITA = pendiente("Contraseña escrita")
_SECRETOS = (
    (pendiente("Clave privada"), re.compile(r"-----BEGIN (?:[A-Z]+ ){0,3}PRIVATE KEY-----")),
    (
        pendiente("Clave de AWS"),
        re.compile(r"(?<![A-Z0-9])((?:AKIA|ASIA)[A-Z0-9]{16})(?![A-Z0-9])"),
    ),
    (
        pendiente("Token de GitHub"),
        re.compile(r"\b(gh[pousr]_[A-Za-z0-9]{36,255}|github_pat_\w{40,255})\b"),
    ),
    (pendiente("Token de Slack"), re.compile(r"\b(xox[abprs]-[A-Za-z0-9-]{10,200})")),
    (pendiente("Clave de Google"), re.compile(r"\b(AIza[\w-]{35})(?![\w-])")),
    (pendiente("Clave de Stripe"), re.compile(r"\b((?:sk|rk)_live_[A-Za-z0-9]{16,200})\b")),
    (
        _ESCRITA,
        re.compile(
            r"(?i)\b(?:contraseña|password|passwd|passphrase|clave de acceso|api[ _-]?key)"
            r"\s?[:=]\s?(\S{6,80})"
        ),
    ),
)


def dni_valido(prefijo: str, numero: str, letra: str) -> bool:
    prefijo = prefijo.upper()
    if len(numero) != (7 if prefijo else 8):
        return False
    completo = {"": "", "X": "0", "Y": "1", "Z": "2"}[prefijo] + numero
    return LETRAS_DNI[int(completo) % 23] == letra.upper()


def iban_valido(texto: str) -> bool:
    iban = re.sub(r"[ -]", "", texto).upper()
    if not 15 <= len(iban) <= 34 or (iban.startswith("ES") and len(iban) != 24):
        return False
    return int("".join(str(int(c, 36)) for c in iban[4:] + iban[:4])) % 97 == 1


def tarjeta_valida(texto: str) -> bool:
    numero = re.sub(r"\D", "", texto)
    if not 13 <= len(numero) <= 19 or len(set(numero)) < 2:
        return False
    if not re.match(r"4|5[1-5]|2[2-7]|3[47]|6(?:011|5)", numero):
        return False
    suma = 0
    for i, cifra in enumerate(reversed(numero)):
        valor = int(cifra) * (2 if i % 2 else 1)
        suma += valor - 9 if valor > 9 else valor
    return suma % 10 == 0


def tapar(texto: str, inicio: int = 2, final: int = 2) -> str:
    compacto = re.sub(r"\s", "", texto)
    if len(compacto) <= inicio + final + 2:
        return "•" * len(compacto)
    return compacto[:inicio] + "•" * 6 + (compacto[-final:] if final else "")


def _tapar_correo(correo: str) -> str:
    usuario, dominio = correo.rsplit("@", 1)
    return f"{usuario[0]}•••@{dominio}"


def _identidad(texto: str):
    """Posición, etiqueta y versión tapada de cada documento, cuenta o tarjeta."""
    ibanes = [(m.start(1), m.end(1)) for m in _IBAN.finditer(texto) if iban_valido(m.group(1))]
    for a, b in ibanes:
        yield a, b, tr("Cuenta bancaria: {0}", tapar(texto[a:b], 4, 4))
    for m in _DNI.finditer(texto):
        if dni_valido(*m.groups()):
            yield m.start(), m.end(), tr("DNI o NIE: {0}", tapar("".join(m.groups())))
    for m in _SSN.finditer(texto):
        yield m.start(), m.end(), tr("Seguridad Social de EE. UU.: {0}", tapar(m.group(), 0, 4))
    for m in _TARJETA.finditer(texto):
        # Un IBAN tiene cifras de sobra para parecer una tarjeta.
        dentro = any(a <= m.start(1) < b for a, b in ibanes)
        if not dentro and tarjeta_valida(m.group(1)):
            yield m.start(1), m.end(1), tr("Tarjeta: {0}", tapar(m.group(1), 0, 4))


def _contacto(texto: str):
    ibanes = [m.span(1) for m in _IBAN.finditer(texto) if iban_valido(m.group(1))]
    for m in _CORREO.finditer(texto):
        yield m.start(1), m.end(1), _tapar_correo(m.group(1))
    for m in _TELEFONO.finditer(texto):
        if not any(a <= m.start(1) < b for a, b in ibanes):
            yield m.start(1), m.end(1), tapar(m.group(1), 3, 2)
    for m in _INTERNACIONAL.finditer(texto):
        if 8 <= sum(c.isdigit() for c in m.group(1)) <= 15:
            yield m.start(1), m.end(1), tapar(m.group(1), 3, 2)


def _claves(texto: str):
    for nombre, patron in _SECRETOS:
        for m in patron.finditer(texto):
            if not m.groups():
                yield m.start(), m.end(), tr(nombre)
            elif nombre == _ESCRITA:
                yield m.start(1), m.end(1), tr("{0}: {1}", tr(nombre), "••••••")
            else:
                yield m.start(1), m.end(1), tr("{0}: {1}", tr(nombre), tapar(m.group(1), 4, 0))


def localizar(texto: str) -> list[tuple[int, int]]:
    """Dónde está cada dato personal o contraseña, para poder tacharlo."""
    encontrados = {(a, b) for f in (_identidad, _contacto, _claves) for a, b, _ in f(texto)}
    return sorted(encontrados)


def buscar(textos: Textos | str) -> list[Hallazgo]:
    """Devuelve avisos sobre datos sensibles que se leen en el propio texto."""
    if isinstance(textos, str):
        textos = Textos([("", textos)])

    def pruebas(funcion) -> list[str]:
        return [textos.situar(a, detalle) for a, _, detalle in sorted(funcion(textos.todo))]

    hallazgos = []
    if claves := pruebas(_claves):
        hallazgos.append(
            Hallazgo.crear(
                "texto.secretos",
                tr("Contraseñas o claves en el texto"),
                tr(
                    "Quien reciba el archivo podría usarlas. Bórralas del original y, si ya las has "
                    "compartido alguna vez, cámbialas."
                ),
                Gravedad.ALTA,
                Arreglo.AVISO,
                claves,
            )
        )
    if personales := pruebas(_identidad):
        hallazgos.append(
            Hallazgo.crear(
                "texto.identidad",
                tr("Documentos de identidad o datos bancarios"),
                tr("Comprueba que la persona que lo recibe los necesita de verdad."),
                Gravedad.MEDIA,
                Arreglo.AVISO,
                personales,
            )
        )
    if contacto := pruebas(_contacto):
        hallazgos.append(
            Hallazgo.crear(
                "texto.contacto",
                tr("Correos o teléfonos en el texto"),
                tr(
                    "Es normal en un currículum o una firma. Revisa que no haya datos de otras "
                    "personas."
                ),
                Gravedad.BAJA,
                Arreglo.AVISO,
                contacto,
            )
        )
    return hallazgos

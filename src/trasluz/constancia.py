"""Informe en HTML de lo que se ha revisado. Es un único archivo, sin nada externo."""

from __future__ import annotations

import datetime
import html
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from . import __version__
from .idioma import actual, pendiente, tr
from .motor import Arreglo, Gravedad, Informe, Resultado, Veredicto
from .motor.modelo import texto_seguro

FRASES = {
    Veredicto.PARAR: (pendiente("No enviar así"), "rojo"),
    Veredicto.REVISAR: (pendiente("Conviene revisarlo"), "ambar"),
    Veredicto.INCOMPLETO: (pendiente("Revisado en parte"), "ambar"),
    Veredicto.NADA: (pendiente("Nada encontrado"), "verde"),
}
NIVELES = {
    Gravedad.ALTA: pendiente("Importante"),
    Gravedad.MEDIA: pendiente("Conviene revisarlo"),
    Gravedad.BAJA: pendiente("Menor"),
}
ACCIONES = {
    Arreglo.AUTOMATICO: pendiente("Se quita en la copia"),
    Arreglo.DECIDIR: pendiente("A elección de quien envía"),
    Arreglo.AVISO: pendiente("Solo aviso"),
}

_ESTILO = """
:root{--papel:#fff;--tinta:#16243a;--suave:#4e5c70;--linea:#d9e0e9;--mesa:#eff3f8;--rojo:#b3202c;
--ambar:#855000;--verde:#17663f}
@media (prefers-color-scheme:dark){:root{--papel:#1a2436;--tinta:#edf1f6;--suave:#a9b5c5;
--linea:#303d54;--mesa:#243047;--rojo:#ff8f96;--ambar:#f0b95b;--verde:#76cfa0}}
*{box-sizing:border-box}body{margin:0;background:var(--papel);color:var(--tinta);
font:16px/1.5 system-ui,"Segoe UI",sans-serif}
.franja{height:10px;background:repeating-linear-gradient(120deg,#ce2f3b 0 20px,transparent 20px 40px,
#1d4f9c 40px 60px,transparent 60px 80px)}
main{max-width:860px;margin:0 auto;padding:36px 24px 60px}h1{font-size:32px;margin:0 0 4px}
h2{font-size:21px;margin:0;overflow-wrap:anywhere}p{margin:4px 0}.suave{color:var(--suave)}
.rojo{color:var(--rojo)}.ambar{color:var(--ambar)}.verde{color:var(--verde)}
table{border-collapse:collapse;width:100%;margin:24px 0}th,td{text-align:left;padding:9px 12px 9px 0;
border-bottom:1px solid var(--linea);vertical-align:top;overflow-wrap:anywhere}
section{margin-top:40px;padding-top:24px;border-top:2px solid var(--tinta)}
h3{font-size:16px;margin:20px 0 0}ul{margin:8px 0;padding:10px 14px 10px 32px;background:var(--mesa);
border-radius:4px;overflow-wrap:anywhere}code{font-size:13px;overflow-wrap:anywhere}
@media print{section{break-inside:avoid-page}}
"""


@dataclass
class Revisado:
    ruta: Path
    informe: Informe | None = None
    resultado: Resultado | None = None
    error: str = ""


def _e(texto: object) -> str:
    return html.escape(texto_seguro(str(texto), 1000))


def _ficha(r: Revisado) -> str:
    partes = [f"<section><h2>{_e(r.ruta.name)}</h2>"]
    if r.informe is None:
        return "".join(
            [*partes, f"<p>{_e(tr('No se ha podido revisar. {0}', r.error))}</p></section>"]
        )
    frase, tono = FRASES[r.informe.veredicto]
    partes.append(f'<p class="{tono}"><strong>{_e(tr(frase))}</strong></p>')
    partes.append(f'<p class="suave">{_e(r.informe.tipo)}</p>')
    partes.append(f'<p class="suave">SHA-256: <code>{_e(r.informe.huella)}</code></p>')
    for h in r.informe.hallazgos:
        partes.append(f"<h3>{_e(h.titulo)}</h3>")
        partes.append(
            f'<p class="suave">{_e(tr(NIVELES[h.gravedad]))}. {_e(tr(ACCIONES[h.arreglo]))}.</p>'
        )
        if h.pruebas:
            partes.append("<ul>" + "".join(f"<li>{_e(p)}</li>" for p in h.pruebas) + "</ul>")
    for titulo, textos in (
        (tr("Ten en cuenta"), r.informe.advertencias),
        (tr("Lo que no se ha revisado"), r.informe.sin_revisar),
    ):
        if textos:
            partes.append(f"<h3>{_e(titulo)}</h3>" + "".join(f"<p>{_e(t)}</p>" for t in textos))
    if r.resultado:
        partes.append(f"<h3>{_e(tr('Copia creada: {0}', r.resultado.copia.name))}</h3>")
        partes.append(
            f'<p class="suave">SHA-256: <code>{_e(r.resultado.informe.huella)}</code></p>'
        )
        partes.append(f"<p>{_e(tr('Se ha quitado:'))}</p><ul>")
        partes += [f"<li>{_e(t)}</li>" for t in r.resultado.quitado]
        partes.append("</ul>")
        partes += [
            f"<p><strong>{_e(a)}</strong></p>" for a in r.resultado.repetidos + r.resultado.avisos
        ]
        if r.resultado.informe.hallazgos:
            partes.append(f"<p>{_e(tr('Sigue en la copia:'))}</p><ul>")
            partes += [f"<li>{_e(h.titulo)}</li>" for h in r.resultado.informe.hallazgos]
            partes.append("</ul>")
    return "".join([*partes, "</section>"])


def _fila(r: Revisado) -> str:
    if r.informe is None:
        frase, tono = tr("No se puede revisar"), "suave"
    else:
        frase, tono = FRASES[r.informe.veredicto]
    copia = _e(r.resultado.copia.name) if r.resultado else tr("No")
    return f'<tr><td>{_e(r.ruta.name)}</td><td class="{tono}">{_e(tr(frase))}</td><td>{copia}</td></tr>'


def crear(revisados: Iterable[Revisado]) -> str:
    revisados = list(revisados)
    ahora = datetime.datetime.now().strftime(tr("%d/%m/%Y a las %H:%M"))
    cuantos = tr("1 archivo") if len(revisados) == 1 else tr("{0} archivos", len(revisados))
    creado = tr("{0}. Creado el {1} con Trasluz {2}.", cuantos, ahora, __version__)
    aviso = tr(
        "Este informe copia lo que se ha encontrado en los archivos. Es para ti: no lo envíes con "
        "ellos."
    )
    limite = tr(
        "Ninguna herramienta puede asegurar que un archivo no revela nada. No se analiza lo que se "
        "ve en las imágenes ni en las páginas escaneadas."
    )
    cabeceras = "".join(
        f"<th>{_e(t)}</th>" for t in (tr("Archivo"), tr("Resultado"), tr("Copia limpia"))
    )
    return (
        f'<!doctype html><html lang="{actual()}"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        # Aunque un dato del archivo llegara a colarse como código, el navegador no lo ejecutaría.
        '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
        "style-src 'unsafe-inline'\">"
        f"<title>{_e(tr('Informe de Trasluz'))}</title><style>{_ESTILO}</style></head><body>"
        f'<div class="franja"></div><main><h1>{_e(tr("Informe de revisión"))}</h1>'
        f'<p class="suave">{_e(creado)}</p>'
        f"<p>{_e(aviso)}</p><table><thead><tr>{cabeceras}</tr></thead>"
        f"<tbody>{''.join(map(_fila, revisados))}</tbody></table>"
        f"{''.join(map(_ficha, revisados))}"
        f'<section><p class="suave">{_e(limite)}</p>'
        "</section></main></body></html>"
    )

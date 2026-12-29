import io
import re
import zipfile

import crear
import pytest
from docx import Document

from trasluz.motor import NoSePuedeRevisar, Veredicto, analizar, limpiar

TODO = {"word.comentarios", "word.cambios", "word.oculto"}


def pruebas(informe, clave):
    return next(h for h in informe.hallazgos if h.clave == clave).pruebas


def test_detecta(guardar):
    informe = analizar(guardar("a.docx", crear.docx()))
    assert informe.veredicto is Veredicto.PARAR
    assert pruebas(informe, "word.comentarios") == ("Lucía Prueba: exagerar un poco esto",)
    assert "Borrado: dos semanas" in pruebas(informe, "word.cambios")
    assert "Añadido: un mes" in pruebas(informe, "word.cambios")
    assert pruebas(informe, "word.oculto") == ("margen real del 60 %",)
    assert "Autor: Lucía Prueba" in pruebas(informe, "word.autor")
    assert "Coordenadas" in pruebas(informe, "word.imagenes")[0]
    # Los datos sensibles se avisan sin mostrarlos enteros.
    identidad = " ".join(pruebas(informe, "texto.identidad"))
    assert "DNI" in identidad and "12345678" not in identidad and "2100" not in identidad


def test_limpia_todo(guardar):
    original = crear.docx()
    ruta = guardar("a.docx", original)
    resultado = limpiar(ruta, TODO)
    assert ruta.read_bytes() == original
    assert not {h.clave for h in resultado.informe.hallazgos} - {
        "texto.identidad",
        "texto.contacto",
    }
    with zipfile.ZipFile(resultado.copia) as z:
        entero = b"".join(z.read(n) for n in z.namelist())
        assert not any("comments" in n for n in z.namelist())
        assert {i.date_time for i in z.infolist()} == {(1980, 1, 1, 0, 0, 0)}
    for rastro in (
        "Lucía",
        "Jefe",
        "exagerar",
        "dos semanas",
        "margen real",
        "Borrador v7",
        "comments",
        "GPS",
    ):
        assert rastro.encode() not in entero
    textos = [p.text for p in Document(str(resultado.copia)).paragraphs]
    assert "Plazo: un mes." in textos
    assert "Primera parte y segunda parte." in textos
    assert "El precio es de 900 euros." in textos


def test_por_defecto_respeta_el_contenido(guardar):
    resultado = limpiar(guardar("a.docx", crear.docx()))
    quedan = {h.clave for h in resultado.informe.hallazgos}
    assert quedan >= TODO
    assert "word.autor" not in quedan


def test_filas_y_celdas_borradas():
    from trasluz.motor.ooxml import leer_xml as _leer_xml
    from trasluz.motor.word import _aceptar_cambios, w

    raiz = _leer_xml(
        f'<w:document xmlns:w="{w("x")[1:-2]}"><w:body><w:tbl>'
        '<w:tr><w:trPr><w:del w:id="1"/></w:trPr><w:tc><w:p><w:r><w:t>fuera</w:t></w:r></w:p></w:tc></w:tr>'
        '<w:tr><w:trPr><w:ins w:id="2"/></w:trPr><w:tc><w:p><w:r><w:t>dentro</w:t></w:r></w:p></w:tc>'
        '<w:tc><w:tcPr><w:cellDel w:id="3"/></w:tcPr><w:p><w:r><w:t>celda</w:t></w:r></w:p></w:tc></w:tr>'
        "</w:tbl><w:p/></w:body></w:document>".encode()
    )
    _aceptar_cambios(raiz)
    assert "".join(t.text for t in raiz.iter(w("t"))) == "dentro"
    assert not list(raiz.iter(w("ins"), w("del"), w("cellDel")))


def test_documento_principal_con_otro_nombre(guardar):
    datos = crear.docx()
    with zipfile.ZipFile(io.BytesIO(datos)) as z:
        partes = {n: z.read(n) for n in z.namelist()}
    nuevas = {}
    for nombre, contenido in partes.items():
        if nombre in ("[Content_Types].xml", "_rels/.rels"):
            contenido = contenido.replace(b"word/document.xml", b"word/document2.xml")
        nuevas[
            nombre.replace("word/document.xml", "word/document2.xml").replace(
                "document.xml.rels", "document2.xml.rels"
            )
        ] = contenido
    vacio = io.BytesIO()
    zipfile.ZipFile(vacio, "w").close()
    ruta = guardar("a.docx", crear.cambiar_zip(vacio.getvalue(), nuevas))
    assert not {h.clave for h in limpiar(ruta, TODO).informe.hallazgos} & TODO


def test_plantilla_y_rutas_locales(guardar):
    rels = (
        b'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        b'<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/attachedTemplate"'
        b' Target="file:///C:\\Users\\lucia\\plantilla.dotm" TargetMode="External"/></Relationships>'
    )
    with zipfile.ZipFile(io.BytesIO(crear.docx_limpio())) as z:
        ajustes = z.read("word/settings.xml")
    ajustes = re.sub(
        rb"(<w:settings[^>]*>)",
        rb'\1<w:attachedTemplate xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" r:id="rId1"/>',
        ajustes,
    )
    ruta = guardar(
        "a.docx",
        crear.cambiar_zip(
            crear.docx_limpio(),
            {"word/_rels/settings.xml.rels": rels, "word/settings.xml": ajustes},
        ),
    )
    assert "lucia" in pruebas(analizar(ruta), "word.plantilla")[0]
    with zipfile.ZipFile(limpiar(ruta).copia) as z:
        assert b"attachedTemplate" not in z.read("word/settings.xml")
        assert b"lucia" not in z.read("word/_rels/settings.xml.rels")


def test_xml_malicioso(guardar):
    bomba = (
        b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa"><!ENTITY f SYSTEM "file:///etc/passwd">]>'
        b'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>&f;&a;</w:body></w:document>'
    )
    ruta = guardar("a.docx", crear.cambiar_zip(crear.docx_limpio(), {"word/document.xml": bomba}))
    with pytest.raises(NoSePuedeRevisar, match="definiciones XML"):
        analizar(ruta)


def test_bomba_zip(guardar, monkeypatch):
    monkeypatch.setattr("trasluz.motor.ooxml.MAX_DESCOMPRIMIDO", 1_000_000)
    ruta = guardar(
        "a.docx", crear.cambiar_zip(crear.docx_limpio(), {"word/x.bin": b"\0" * 5_000_000})
    )
    with pytest.raises(NoSePuedeRevisar, match="ocupa demasiado"):
        analizar(ruta)


@pytest.mark.filterwarnings("ignore:Duplicate name")
def test_partes_repetidas_o_con_ruta(guardar):
    for datos in (
        crear.cambiar_zip(crear.docx_limpio(), {}, repetir="word/document.xml"),
        crear.cambiar_zip(crear.docx_limpio(), {"../../fuera.xml": b"x"}),
    ):
        with pytest.raises(NoSePuedeRevisar, match="sospechosa"):
            analizar(guardar("a.docx", datos))


def test_doc_antiguo(guardar):
    with pytest.raises(NoSePuedeRevisar, match="antiguo"):
        analizar(guardar("a.doc", b"\xd0\xcf\x11\xe0" + b"\0" * 600))

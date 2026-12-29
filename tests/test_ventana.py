import os
import time

import crear
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets", exc_type=ImportError)

from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QDropEvent
from PySide6.QtWidgets import QLabel, QMessageBox, QPushButton

from trasluz.gui.app import crear as crear_ventana
from trasluz.gui.piezas import Tarjeta


@pytest.fixture
def ventana():
    app, v = crear_ventana(["prueba"], modo="claro")
    v.show()
    v.app = app
    yield v
    esperar(v)
    v.close()


def esperar(v, segundos=60):
    limite = time.monotonic() + segundos
    while v.tareas:
        assert time.monotonic() < limite, "la ventana no terminó"
        v.app.processEvents()
        time.sleep(0.01)
    v.app.processEvents()


def textos(v):
    return " | ".join(e.text() for e in v.zona.widget().findChildren(QLabel))


def soltar(v, *rutas):
    datos = QMimeData()
    datos.setUrls([QUrl.fromLocalFile(str(r)) for r in rutas])
    v.dropEvent(
        QDropEvent(
            QPointF(5, 5),
            Qt.DropAction.CopyAction,
            datos,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
    )


def test_recorrido_completo(ventana, guardar):
    ruta = guardar("propuesta.docx", crear.docx())
    soltar(ventana, ruta)
    assert "Revisando" in textos(ventana)
    esperar(ventana)
    assert "No lo envíes así" in textos(ventana)
    assert len(ventana.filas) == 3
    assert not any(f.interruptor.isChecked() for f in ventana.filas)
    assert (ventana.resumen.text(), ventana.resto.text()) == (
        "Se quitan 4 cosas",
        "Quedan 4, 3 importantes",
    )
    ventana.elegir_todo()
    assert (ventana.resumen.text(), ventana.resto.text()) == ("Se quitan 7 cosas", "Queda 1")
    ventana.principal.click()
    assert not ventana.principal.isEnabled()
    ventana.principal.click()  # una segunda pulsación no crea otra copia
    esperar(ventana)
    assert "Copia creada |" in textos(ventana)
    assert ruta.with_name("propuesta_limpio.docx").exists()
    assert not ruta.with_name("propuesta_limpio_2.docx").exists()


def test_vista_previa_y_comparacion(ventana, guardar):
    ventana.anadir([guardar("a.pdf", crear.pdf_tachado()), guardar("b.docx", crear.docx())])
    esperar(ventana)
    assert ventana.en_resumen and ventana.panel.isHidden()
    ventana.lista.setCurrentRow(0)
    esperar(ventana)
    panel = ventana.panel
    assert {m.clase for m in panel.visor.lienzo.marcas} == {"tapado", "invisible"}
    assert panel.visor.numero.text() == "Página 1 de 2" and not panel.visor.antes.isEnabled()
    panel.visor.despues.click()
    esperar(ventana)
    assert panel.visor.numero.text() == "Página 2 de 2" and panel.visor.lienzo.marcas == []
    panel.visor.antes.click()
    ventana.principal.click()
    esperar(ventana)
    assert panel.copia.isChecked() and panel.visor.lienzo.marcas == []
    panel.original.click()
    esperar(ventana)
    assert "tapado" in {m.clase for m in panel.visor.lienzo.marcas}
    ventana.lista.setCurrentRow(1)
    esperar(ventana)
    assert "dos semanas" in panel.visor.texto.toPlainText() and not panel.tramos.isVisible()


def test_ejemplos(ventana):
    ventana.boton_ejemplos.click()
    esperar(ventana)
    assert [d.informe.veredicto.value for d in ventana.documentos] == ["parar"] * 5
    from trasluz.gui.ventana import EJEMPLOS

    assert all(EJEMPLOS not in d.ruta.parents for d in ventana.documentos)


def test_cambiar_de_tema_y_quitar_de_la_lista(ventana, guardar):
    ventana.anadir([guardar("a.jpg", crear.jpeg()), guardar("b.jpg", crear.jpeg(gps=False))])
    esperar(ventana)
    ventana.grab()
    ventana._cambiar_tema("oscuro")
    ventana.grab()
    ventana.lista.setCurrentRow(0)
    quitar = next(
        b
        for b in ventana.zona.widget().findChildren(QPushButton)
        if b.accessibleName() == "Quitar de la lista"
    )
    quitar.click()
    esperar(ventana)
    assert [d.ruta.name for d in ventana.documentos] == ["b.jpg"]
    assert "Revísalo" in textos(ventana)
    ventana._cambiar_tema("claro")
    ventana.grab()
    ventana.quitar_de_lista()
    assert ventana.paginas.currentIndex() == 0


def test_si_queda_algo_grave_no_dice_que_lo_envies(ventana, guardar):
    ventana.anadir([guardar("a.docx", crear.docx())])
    esperar(ventana)
    ventana.principal.click()
    esperar(ventana)
    assert "Copia creada, pero revísala" in textos(ventana)
    assert "debes enviar" not in textos(ventana)


def test_error_y_varios(ventana, guardar):
    ventana.anadir([guardar("a.txt", b"hola"), guardar("b.jpg", crear.jpeg())])
    ventana.anadir([ventana.documentos[1].ruta])  # repetido: no se duplica
    assert len(ventana.documentos) == 2
    esperar(ventana)
    ventana.lista.setCurrentRow(0)
    assert "No se puede revisar" in textos(ventana) and ventana.barra.isHidden()


def test_vaciar_mientras_revisa(ventana, guardar):
    ventana.anadir([guardar("b.jpg", crear.jpeg())])
    ventana.vaciar()
    esperar(ventana)
    assert ventana.paginas.currentIndex() == 0


def test_el_contenido_no_se_interpreta_como_html(ventana, guardar):
    from docx import Document

    ruta = guardar("a.docx", b"")
    documento = Document()
    documento.core_properties.author = '<img src="file:///etc/hosts"><b>x</b>'
    documento.save(str(ruta))
    ventana.anadir([ruta])
    esperar(ventana)
    assert "<b>x</b>" in textos(ventana)
    assert "<img" not in ventana.panel.visor.texto.toPlainText()
    ventana.anadir([ruta.with_name("<img src=x>.docx")])
    esperar(ventana)
    assert "<img" not in ventana.lista.item(1).toolTip()
    assert all(e.textFormat() == Qt.TextFormat.PlainText for e in ventana.findChildren(QLabel))


def test_resumen_y_limpieza_en_lote(ventana, guardar, tmp_path, monkeypatch):
    abiertos = []
    monkeypatch.setattr("trasluz.gui.ventana.QDesktopServices.openUrl", abiertos.append)
    guardar("a.docx", crear.docx())
    guardar("b.xlsx", crear.xlsx())
    guardar("c.pptx", crear.pptx())
    guardar("d.jpg", crear.jpeg())
    guardar("e.pdf", b"%PDF-1.4 roto")
    ventana.anadir([tmp_path])
    assert "Revisando" in textos(ventana) and not ventana.principal.isEnabled()
    esperar(ventana)
    ventana._repintar_resumen()
    assert "4 de 5 archivos llevan algo importante." in textos(ventana)
    assert ventana.resumen.text() == "Se crearán 4 copias limpias"
    ventana._elegir_lote(True)
    ventana.principal.click()
    esperar(ventana)
    ventana._repintar_resumen()
    assert "Todo revisado" in textos(ventana)
    assert ventana.resumen.text() == "4 copias creadas"
    assert ventana.principal.text() == "Abrir la carpeta"
    assert len(list(tmp_path.glob("*_limpio.*"))) == 4
    informe = tmp_path / "informe.html"
    ventana._escribir_informe(informe)
    assert "e.pdf" in informe.read_text(encoding="utf-8")
    ventana.nota.boton.click()
    assert len(abiertos) == 1
    # La carpeta otra vez: ni repite los archivos ni recoge las copias.
    ventana.anadir([tmp_path])
    assert len(ventana.documentos) == 5
    tarjeta = ventana.zona.widget().findChildren(Tarjeta)[0]
    tarjeta.abierta.emit()
    assert not ventana.en_resumen and ventana._actual() is not None


def test_vista_de_excel_y_ampliada(ventana, guardar, monkeypatch):
    ventana.anadir([guardar("b.xlsx", crear.xlsx())])
    esperar(ventana)
    panel = ventana.panel
    assert "Costes (oculta)" in panel.visor.numero.text()
    assert "Maderas Ficticias" in panel.visor.texto.toPlainText()

    def cerrar(dialogo):
        assert "Maderas Ficticias" in panel.visor_grande.texto.toPlainText()
        panel.visor_grande.despues.click()
        esperar(ventana)
        assert "Ventas" in panel.visor_grande.numero.text()

    monkeypatch.setattr("trasluz.gui.vista.QDialog.exec", cerrar)
    panel.ampliar.click()
    assert panel.grande is None and "Ventas" in panel.visor.numero.text()


def test_carpeta_sin_nada(ventana, tmp_path):
    ventana.anadir([tmp_path])
    assert ventana.paginas.currentIndex() == 0 and not ventana.documentos
    for cuadro in ventana.findChildren(QMessageBox):
        cuadro.close()

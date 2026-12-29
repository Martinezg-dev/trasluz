import crear
import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QPushButton
from test_ventana import esperar, textos, ventana  # noqa: F401

from trasluz import preferencias
from trasluz.gui.editor import Editor, contar


@pytest.fixture
def editor(ventana, guardar, monkeypatch):  # noqa: F811
    """Abre el editor de verdad y deja que la prueba lo maneje antes de cerrarlo."""

    def abrir(ruta, manejar, aceptar=True):
        def ejecutar(dialogo):
            dialogo.show()
            esperar(ventana)
            manejar(dialogo)
            esperar(ventana)
            dialogo.done(int(aceptar))
            return int(aceptar)

        monkeypatch.setattr(Editor, "exec", ejecutar)
        ventana.anadir([ruta])
        esperar(ventana)
        boton = next(
            b for b in ventana.zona.widget().findChildren(QPushButton) if b.text() == "Tachar zonas"
        )
        boton.click()
        esperar(ventana)
        return ventana._actual()

    return abrir


def en(mesa, x, y) -> QPoint:
    return mesa.mapFromScene(QPointF(x * mesa.pagina.width(), y * mesa.pagina.height()))


def arrastrar(mesa, desde, hasta):
    vista = mesa.viewport()
    QTest.mousePress(vista, Qt.MouseButton.LeftButton, pos=en(mesa, *desde))
    QTest.mouseMove(vista, en(mesa, (desde[0] + hasta[0]) / 2, (desde[1] + hasta[1]) / 2))
    QTest.mouseMove(vista, en(mesa, *hasta))
    QTest.mouseRelease(vista, Qt.MouseButton.LeftButton, pos=en(mesa, *hasta))


def test_dibujar_mover_estirar_y_deshacer(ventana, guardar, editor):  # noqa: F811
    def manejar(e):
        arrastrar(e.mesa, (0.2, 0.2), (0.4, 0.3))
        assert e.zonas[0][0] == pytest.approx((0.2, 0.2, 0.2, 0.1), abs=0.01)
        arrastrar(e.mesa, (0.3, 0.25), (0.5, 0.45))  # mover
        assert e.zonas[0][0] == pytest.approx((0.4, 0.4, 0.2, 0.1), abs=0.01)
        arrastrar(e.mesa, (0.6, 0.5), (0.8, 0.7))  # estirar desde la esquina
        assert e.zonas[0][0] == pytest.approx((0.4, 0.4, 0.4, 0.3), abs=0.01)
        arrastrar(e.mesa, (0.6, 0.6), (1.5, 1.5))  # no se sale de la página
        x, y, ancho, alto = e.zonas[0][0]
        assert x + ancho == pytest.approx(1, abs=0.001) and y + alto == pytest.approx(1, abs=0.001)
        for _ in range(3):
            e.deshacer()
        assert e.zonas[0][0] == pytest.approx((0.2, 0.2, 0.2, 0.1), abs=0.01)
        e.rehacer()
        assert e.zonas[0][0][0] == pytest.approx(0.4, abs=0.01)
        QTest.mouseClick(e.mesa.viewport(), Qt.MouseButton.LeftButton, pos=en(e.mesa, 0.1, 0.9))
        assert contar(e.zonas) == "1 tachón"  # un clic suelto no crea nada
        QTest.mouseClick(e.mesa.viewport(), Qt.MouseButton.LeftButton, pos=en(e.mesa, 0.5, 0.45))
        QTest.keyClick(e.mesa, Qt.Key.Key_Delete)
        assert e.zonas == {} and e.cuenta.text() == "Sin tachones"
        e.deshacer()

    documento = editor(guardar("a.jpg", crear.jpeg()), manejar)
    assert len(documento.zonas[0]) == 1
    assert "Tus tachones" in textos(ventana) and "1 tachón" in ventana.resumen.text()
    assert "tachon" in {m.clase for m in ventana.panel.visor.lienzo.marcas}


def test_doble_clic_buscar_y_crear_la_copia(ventana, guardar, editor):  # noqa: F811
    ruta = guardar("a.pdf", crear.pdf_simple("Marta debe 300 euros, marta@example.com"))
    ventana.palabras = ["euros"]

    def manejar(e):
        palabra = next(p for p in e.mesa.palabras if p[0] == "300")
        centro = palabra[1] + palabra[3] / 2, palabra[2] + palabra[4] / 2
        for _ in range(2):  # la segunda vez ya está tapada
            QTest.mouseDClick(e.mesa.viewport(), Qt.MouseButton.LeftButton, pos=en(e.mesa, *centro))
        assert contar(e.zonas) == "1 tachón"
        e.campo.setText("debe")
        QTest.keyClick(e.campo, Qt.Key.Key_Return)
        assert not e.listo.isEnabled()
        esperar(ventana)
        assert (
            "1 coincidencia en la página 1." in e.ayuda.text() and contar(e.zonas) == "2 tachones"
        )
        e.buscar.click()
        esperar(ventana)
        assert "ya tachadas" in e.ayuda.text() and contar(e.zonas) == "2 tachones"
        e.datos.click()
        esperar(ventana)
        assert contar(e.zonas) == "4 tachones"  # el correo y la palabra privada
        e.campo.setText("no está")
        e.buscar.click()
        esperar(ventana)
        assert "No aparece" in e.ayuda.text()

    editor(ruta, manejar)
    ventana.principal.click()
    esperar(ventana)
    assert "4 zonas tachadas" in textos(ventana)
    assert ruta.with_name("a_limpio.pdf").exists()


def test_cancelar_no_cambia_nada(guardar, editor):
    documento = editor(
        guardar("a.jpg", crear.jpeg()),
        lambda e: arrastrar(e.mesa, (0.2, 0.2), (0.5, 0.5)),
        aceptar=False,
    )
    assert documento.zonas == {}


def test_varias_paginas(guardar, editor):
    def manejar(e):
        assert e.numero.text() == "Página 1 de 2"
        arrastrar(e.mesa, (0.1, 0.1), (0.2, 0.2))
        e.despues.click()
        esperar_editor(e)
        assert e.mesa.tachones() == []
        arrastrar(e.mesa, (0.3, 0.3), (0.4, 0.4))
        e.antes.click()
        assert len(e.mesa.tachones()) == 1 and e.cuenta.text() == "2 tachones en 2 páginas"

    def esperar_editor(e):
        esperar(e.parent())

    documento = editor(guardar("a.pdf", crear.pdf_tachado()), manejar)
    assert set(documento.zonas) == {0, 1}


def test_word_no_ofrece_tachar(ventana, guardar):  # noqa: F811
    ventana.anadir([guardar("a.docx", crear.docx())])
    esperar(ventana)
    assert "Tachar zonas" not in [b.text() for b in ventana.zona.widget().findChildren(QPushButton)]


def test_palabras_privadas(ventana, guardar, monkeypatch):  # noqa: F811
    from trasluz.gui.palabras import DialogoPalabras

    ventana.anadir([guardar("a.docx", crear.docx())])
    esperar(ventana)
    ventana.elegir_todo()

    def escribir(dialogo):
        dialogo.texto.setPlainText("propuesta\n\nx\nPropuesta")
        assert dialogo.cuenta.text().startswith("2 palabras o frases. 1 no valen")
        return 1

    monkeypatch.setattr(DialogoPalabras, "exec", escribir)
    ventana.editar_palabras()
    esperar(ventana)
    assert preferencias.leer_palabras() == ["propuesta", "Propuesta"]
    assert "Palabras de tu lista privada" in textos(ventana)
    assert all(f.interruptor.isChecked() for f in ventana.filas)  # conserva lo elegido

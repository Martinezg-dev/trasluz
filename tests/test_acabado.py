"""Animaciones, avisos breves, deshacer y portapapeles."""

import time
from pathlib import Path

import crear
import pytest
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QGuiApplication, QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel

from trasluz.gui import movimiento
from trasluz.gui.app import crear as crear_ventana
from trasluz.gui.piezas import Texto


@pytest.fixture(params=[False, True], ids=["animado", "reducido"])
def ventana(request):
    app, v = crear_ventana(["prueba"], modo="claro")
    movimiento.ajustar(request.param)
    v.show()
    v.app = app
    yield v
    esperar(v)
    v.close()
    movimiento.ajustar(False)
    # Sin pantalla, Qt suelta el portapapeles después de que Python termine y se cae al salir.
    QGuiApplication.clipboard().clear()


def esperar(v, extra=0.0):
    limite, minimo = time.monotonic() + 60, time.monotonic() + extra
    while v.tareas or time.monotonic() < minimo:
        assert time.monotonic() < limite, "la ventana no terminó"
        v.app.processEvents()
        time.sleep(0.005)
    v.app.processEvents()
    v.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_quitar_y_deshacer(ventana, guardar):
    rutas = [guardar("a.docx", crear.docx()), guardar("b.jpg", crear.jpeg())]
    ventana.anadir(rutas)
    esperar(ventana)
    ventana._ir_a_archivo(0)
    ventana.filas[0].interruptor.setChecked(True)
    elegidos = set(ventana.documentos[0].elegidos)
    ventana.quitar_de_lista()
    assert [d.ruta for d in ventana.documentos] == rutas[1:]
    assert ventana.nota.isVisible()
    # Lo que se añade entre medias no se pierde al deshacer.
    otra = guardar("c.png", crear.png())
    ventana.anadir([otra])
    ventana.nota.boton.click()
    esperar(ventana, 0.3)
    assert [d.ruta for d in ventana.documentos] == [*rutas, otra]
    assert ventana.documentos[0].elegidos == elegidos and not ventana.nota.isVisible()
    ventana.vaciar()
    assert ventana.paginas.currentIndex() == 0 and not ventana.documentos
    ventana.nota.boton.click()
    esperar(ventana)
    assert len(ventana.documentos) == ventana.lista.count() == 3 and ventana.en_resumen


def test_quitar_mientras_se_revisa(ventana, guardar):
    ventana.anadir([guardar("a.docx", crear.docx()), guardar("b.pdf", crear.pdf_tachado())])
    ventana.vaciar()
    ventana.nota.boton.click()
    esperar(ventana, 0.3)
    assert all(d.informe for d in ventana.documentos)
    assert ventana.lista.count() == 2


def test_copiar_archivo(ventana, guardar, tmp_path):
    ventana.anadir([guardar("a.jpg", crear.jpeg()), guardar("b.docx", crear.docx())])
    esperar(ventana)
    ventana.limpiar_todos()
    esperar(ventana)
    ventana._repintar_resumen()
    assert ventana.copiar.isVisible() and ventana.copiar.text() == "Copiar archivos"
    ventana.copiar.click()
    copias = {Path(u.toLocalFile()) for u in QGuiApplication.clipboard().mimeData().urls()}
    assert copias == {tmp_path / "a_limpio.jpg", tmp_path / "b_limpio.docx"}
    ventana._ir_a_archivo(0)
    (tmp_path / "a_limpio.jpg").unlink()
    ventana.copiar.click()
    assert ventana.nota.texto.text() == "La copia ya no está donde se guardó"


def test_desplegar_a_toda_prisa(ventana, guardar):
    """Pulsar muchas veces seguidas no deja una fila a medias."""
    ventana.anadir([guardar("a.docx", crear.docx())])
    esperar(ventana)
    fila = ventana.filas[-1]
    antes = fila.abierta
    for _ in range(5):
        fila.flecha.click()
        esperar(ventana, 0.03)
    esperar(ventana, 0.4)
    assert fila.abierta is not antes
    assert fila.detalle.isHidden() is not fila.abierta
    assert fila.detalle.maximumHeight() == 16777215
    # Cambiar de archivo o cerrar a media animación no debe fallar.
    fila.flecha.click()
    ventana.vaciar()
    esperar(ventana, 0.4)


def test_cambios_a_media_animacion(ventana, guardar):
    ventana.anadir([guardar("a.docx", crear.docx()), guardar("b.pdf", crear.pdf_tachado())])
    esperar(ventana)
    for n in range(12):
        ventana._ir_a_archivo(n % 2)
        ventana.cambiar_idioma("en" if n % 4 < 2 else "es")
        ventana.soltar.marcar(bool(n % 2))
        ventana.app.processEvents()
        if n % 3 == 0:
            ventana.ir_a_resumen()
    esperar(ventana, 0.4)
    assert ventana.lista.count() == 2


def test_arrastrar_sobre_el_informe(ventana, guardar):
    ventana._encima(True)
    assert ventana.sobre.encima and not ventana.soltar.isVisible()
    ventana._encima(False)
    ventana.anadir([guardar("a.jpg", crear.jpeg())])
    esperar(ventana)
    ventana._encima(True)
    esperar(ventana, 0.2)
    assert ventana.soltar.isVisible() and ventana.soltar.fuerza == 1
    ventana._encima(False)
    esperar(ventana, 0.2)
    assert not ventana.soltar.isVisible()


def test_la_luz_sigue_al_raton(ventana):
    esperar(ventana, 0.1)
    if not movimiento.activo():
        assert ventana.sobre.brillo == 1  # quieta, pero se ve
        return
    ventana.sobre._encender(True)
    # Con el ratón en marcha todo el rato: la luz no espera a que pare.
    for n in range(80):
        QTest.mouseMove(ventana.sobre, QPoint(220 + n, 120))
        esperar(ventana, 0.008)
    assert ventana.sobre.luz.x() > 260
    esperar(ventana, 0.8)
    assert (ventana.sobre.luz - ventana.sobre.meta).manhattanLength() < 2


def test_foco_solo_con_teclado(ventana):
    from trasluz.gui.capas import Foco

    foco = next(h for h in ventana.app.children() if isinstance(h, Foco))
    ventana.activateWindow()
    ventana.sobre.boton.setFocus()
    foco.con_teclado = False
    foco._seguir()
    assert foco.anillo is None or not foco.anillo.isVisible()
    QTest.keyClick(ventana, Qt.Key.Key_Tab)
    esperar(ventana, 0.1)
    assert foco.con_teclado
    if ventana.app.focusWidget():
        assert foco.anillo.isVisible()
    QTest.mousePress(ventana, Qt.MouseButton.LeftButton, pos=QPoint(3, 3))
    assert not foco.con_teclado


def test_texto_no_interpreta_ni_corta(ventana):
    pieza = Texto("<b>hola</b> " + "palabra " * 30)
    pieza.setWordWrap(True)
    assert pieza.heightForWidth(200) > pieza.heightForWidth(600) > 0
    pieza.resize(200, pieza.heightForWidth(200))
    foto = QPixmap(pieza.size())
    pieza.render(foto)
    assert not foto.isNull() and isinstance(pieza, QLabel)
    assert pieza.textFormat() == Qt.TextFormat.PlainText

"""Ventana para editar las palabras privadas."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..idioma import tr
from ..motor.privadas import limpiar_lista
from .piezas import etiqueta


class DialogoPalabras(QDialog):
    def __init__(self, padre: QWidget, palabras: list[str]):
        super().__init__(padre)
        self.setWindowTitle(tr("Palabras privadas"))
        self.resize(520, 520)
        caja = QVBoxLayout(self)
        caja.setContentsMargins(28, 24, 28, 22)
        caja.setSpacing(8)
        caja.addWidget(etiqueta(tr("Avísame si aparece alguna de estas palabras"), "grupo"))
        caja.addWidget(
            etiqueta(
                tr(
                    "Nombres de clientes, proyectos, precios… Una por línea. No importan las tildes "
                    "ni las mayúsculas. Con un asterisco al final vale cualquier terminación: "
                    "reform* encuentra «reforma» y «reformas»."
                ),
                "suave",
            )
        )
        caja.addSpacing(6)
        self.texto = QPlainTextEdit("\n".join(palabras))
        self.texto.setAccessibleName(tr("Palabras privadas, una por línea"))
        self.texto.setTabChangesFocus(True)
        self.texto.textChanged.connect(self._contar)
        caja.addWidget(self.texto, 1)
        self.cuenta = etiqueta("", "pequeno")
        caja.addWidget(self.cuenta)
        caja.addWidget(
            etiqueta(tr("La lista se guarda en este equipo, solo para tu cuenta."), "pequeno")
        )
        caja.addSpacing(8)
        fila = QHBoxLayout()
        fila.addStretch(1)
        cancelar, guardar = QPushButton(tr("Cancelar")), QPushButton(tr("Guardar"))
        guardar.setObjectName("principal")
        cancelar.setAutoDefault(False)
        cancelar.clicked.connect(self.reject)
        guardar.clicked.connect(self.accept)
        fila.addWidget(cancelar)
        fila.addWidget(guardar)
        caja.addLayout(fila)
        self._contar()

    def palabras(self) -> list[str]:
        return limpiar_lista(self.texto.toPlainText().splitlines())

    def _contar(self) -> None:
        validas = len(self.palabras())
        escritas = len({" ".join(x.split()) for x in self.texto.toPlainText().splitlines()} - {""})
        texto = tr("1 palabra o frase") if validas == 1 else tr("{0} palabras o frases", validas)
        if escritas > validas:
            texto = tr(
                "{0}. {1} no valen: son demasiado cortas o largas", texto, escritas - validas
            )
        self.cuenta.setText(texto + ".")

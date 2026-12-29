# Crea una carpeta con la ventana y la orden de terminal.
# Uso: pyinstaller packaging/trasluz.spec
from pathlib import Path

raiz = Path(SPECPATH).parent
paquete = raiz / "src" / "trasluz"
icono = str(raiz / "packaging" / "icono.ico")

analisis = Analysis(
    [str(paquete / "__main__.py")],
    pathex=[str(raiz / "src")],
    datas=[
        (str(paquete / "gui" / "fuentes"), "trasluz/gui/fuentes"),
        (str(paquete / "idiomas"), "trasluz/idiomas"),
        (str(paquete / "gui" / "icono.png"), "trasluz/gui"),
        (str(paquete / "gui" / "ejemplos"), "trasluz/gui/ejemplos"),
        (str(raiz / "LICENSE"), "."),
        (str(raiz / "TERCEROS.md"), "."),
    ],
    excludes=["tkinter", "PySide6.QtNetwork", "PySide6.QtQml", "PySide6.QtQuick"],
)
codigo = PYZ(analisis.pure)
ventana = EXE(
    codigo, analisis.scripts, exclude_binaries=True, name="Trasluz", console=False,
    icon=icono, upx=False,
)
terminal = EXE(
    codigo, analisis.scripts, exclude_binaries=True, name="trasluz-cli", console=True,
    icon=icono, upx=False,
)
COLLECT(ventana, terminal, analisis.binaries, analisis.datas, name="Trasluz", upx=False)

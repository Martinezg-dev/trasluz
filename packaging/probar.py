"""Comprueba que el programa empaquetado abre, revisa y limpia un archivo de cada tipo."""

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

raiz = Path(__file__).parent.parent
sys.path.insert(0, str(raiz / "tests"))
import crear  # noqa: E402

os.environ["TRASLUZ_IDIOMA"] = "es"
final = ".exe" if sys.platform == "win32" else ""
carpeta = raiz / "dist" / "Trasluz"
terminal = carpeta / f"trasluz-cli{final}"

with tempfile.TemporaryDirectory() as temporal:
    for nombre, datos in (
        ("a.jpg", crear.jpeg()),
        ("a.heic", crear.heic()),
        ("a.docx", crear.docx()),
        ("a.xlsx", crear.xlsx()),
        ("a.pptx", crear.pptx()),
        ("a.pdf", crear.pdf_tachado()),
    ):
        ruta = Path(temporal, nombre)
        ruta.write_bytes(datos)
        orden = [str(terminal), "limpiar", "--quitar-todo", "--tachar-datos", str(ruta)]
        salida = subprocess.run(orden, capture_output=True, encoding="utf-8", timeout=120)
        print(nombre, salida.returncode, salida.stdout, salida.stderr)
        if not ruta.with_name(f"a_limpio{ruta.suffix}").exists():
            sys.exit(f"No se ha creado la copia de {nombre}")

    ingles = [str(terminal), "--lang", "en", "check", str(Path(temporal, "a.jpg"))]
    salida = subprocess.run(ingles, capture_output=True, encoding="utf-8", timeout=120)
    if "Don't send it like this" not in salida.stdout:
        sys.exit("El inglés no funciona")

ventana = subprocess.Popen([str(carpeta / f"Trasluz{final}")])
time.sleep(8)
if ventana.poll() is not None:
    sys.exit(f"La ventana se ha cerrado sola: {ventana.returncode}")
ventana.terminate()
print("Todo funciona")

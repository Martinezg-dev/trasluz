"""Con una orden funciona en la terminal; sin nada o con archivos, abre la ventana."""

import multiprocessing
import sys

ORDENES = ("revisar", "limpiar", "integrar", "check", "clean", "integrate")


def main() -> int:
    multiprocessing.freeze_support()  # necesario en el ejecutable de Windows
    if len(sys.argv) > 1 and (sys.argv[1] in ORDENES or sys.argv[1].startswith("-")):
        from trasluz.terminal import main as terminal

        return terminal()
    from trasluz.gui.app import main as ventana

    return ventana()


if __name__ == "__main__":
    sys.exit(main())

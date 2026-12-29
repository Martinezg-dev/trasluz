import json

import crear

from trasluz.terminal import main


def test_revisar(guardar, capsys):
    ruta = guardar("foto.jpg", crear.jpeg())
    assert main(["revisar", str(ruta)]) == 1
    assert "Ubicación exacta" in capsys.readouterr().out
    assert main(["revisar", "--json", str(ruta), str(ruta.with_name("no.pdf"))]) == 2
    datos = json.loads(capsys.readouterr().out)
    assert datos[0]["veredicto"] == "parar" and datos[1]["veredicto"] == "error"


def test_limpiar(guardar, tmp_path, capsys):
    ruta = guardar("a.docx", crear.docx())
    carpeta = tmp_path / "salida"
    carpeta.mkdir()
    assert (
        main(["limpiar", "--quitar", "word.comentarios", "--salida", str(carpeta), str(ruta)]) == 1
    )
    salida = capsys.readouterr().out
    assert "Sigue ahí: texto oculto" in salida and "comentario" not in salida
    assert (carpeta / "a.docx").exists()
    assert main(["limpiar", "--quitar", "inventada", str(ruta)]) == 2
    foto = guardar("foto.jpg", crear.jpeg())
    assert main(["limpiar", "--quitar-todo", str(foto)]) == 0
    assert main(["limpiar", str(tmp_path / "foto_limpio.jpg")]) == 0
    assert "no hay nada que quitar" in capsys.readouterr().out


def test_nombre_con_controles(guardar, capsys):
    import sys

    if sys.platform == "win32":
        return
    main(["revisar", str(guardar("a\x1b[2Jb.jpg", crear.jpeg()))])
    assert "\x1b" not in capsys.readouterr().out

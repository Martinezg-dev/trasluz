# Trasluz

[English](README.md) · **Español**

**Mira tus archivos al trasluz antes de enviarlos.** Trasluz encuentra la ubicación de tus fotos, los comentarios que olvidaste en Word, las hojas ocultas de Excel, las notas de PowerPoint y el texto que sigue debajo de un tachón en un PDF. Después crea una copia limpia, y si quieres tacha lo que elijas para que desaparezca de verdad.

Funciona en Windows y Linux, en español e inglés. Es gratis y no usa internet.

![La portada ilumina lo que esconde un sobre, después revisa cinco archivos y crea una copia limpia](docs/es/trasluz.gif)

![Informe de un documento de Word, con lo borrado, añadido, oculto y comentado señalado en la vista previa](docs/es/informe.png)

| Tachar de verdad | Hojas ocultas de Excel | Todos los archivos a la vez |
|---|---|---|
| ![Editor con los datos personales de un PDF tapados](docs/es/editor.png) | ![Libro de Excel con una hoja oculta](docs/es/excel.png) | ![Resumen de varios archivos en tema oscuro](docs/es/resumen.png) |

## Qué encuentra

| Archivo | Busca | En la copia |
|---|---|---|
| **Fotos** JPEG, PNG, WebP, HEIC | Ubicación GPS, autor, fecha, dispositivo, número de serie, textos ocultos, datos pegados al final | Se quita todo sin recomprimir: los píxeles quedan idénticos |
| **Word** .docx | Nombre y empresa, fechas, plantilla, datos de las imágenes, rastros de edición | Se quita siempre |
| | Comentarios, cambios sin aceptar, texto oculto | Tú decides |
| | Archivos incrustados, enlaces a tus carpetas | Solo avisa |
| **Excel** .xlsx | Nombre y empresa, fechas, carpeta del libro, impresora, datos de las imágenes | Se quita siempre |
| | Hojas ocultas, comentarios y notas | Tú decides |
| | Filas y columnas ocultas, conexiones, datos de otros libros, tablas dinámicas | Solo avisa |
| **PowerPoint** .pptx | Nombre y empresa, fechas, miniatura, datos de las imágenes | Se quita siempre |
| | Notas del orador, diapositivas ocultas, comentarios | Tú decides |
| | Objetos fuera de la diapositiva | Solo avisa |
| **PDF** | Autor, fechas, programas, versiones anteriores, datos de las imágenes | Se quita siempre |
| | Texto bajo un tachón, texto invisible, notas, archivos adjuntos | Tú decides |
| | Capas ocultas, tachados sin aplicar | Solo avisa |

Al quitar una hoja oculta de Excel, las fórmulas que la usaban quedan con su último resultado. Si depende de ella un gráfico o un desplegable, el programa no crea la copia y te lo explica.

En Office también avisa de las imágenes recortadas cuya parte recortada se puede recuperar. En Office y PDF, además, avisa si el texto contiene un DNI, un número de la Seguridad Social de EE. UU., una cuenta bancaria, una tarjeta, un correo, un teléfono o una contraseña. Los muestra tapados y no los cambia.

## Tachar

Funciona en PDF y fotos. Pulsa **Tachar zonas** y elige cómo:

- **Arrastra** para tapar una zona. Después puedes moverla, estirarla o borrarla.
- **Doble clic** en una palabra de un PDF para taparla entera.
- **Tachar en todo el PDF** busca un nombre o un importe en todas las páginas.
- **Tachar datos personales** tapa documentos de identidad, cuentas, tarjetas, correos, teléfonos, contraseñas y tus palabras privadas.

Las páginas tachadas de un PDF pasan a ser una imagen nueva, así que su texto ya no se puede seleccionar. El programa comprueba que cada zona ha quedado negra, que no queda texto debajo y que el resto de la página se ve igual. Si lo tachado sigue escrito en otro sitio, te dice dónde.

Una foto HEIC tachada se guarda como JPEG.

## Palabras privadas

En Ajustes, **Palabras privadas** guarda tu lista: clientes, proyectos, precios. El programa avisa si aparecen en el texto, en los comentarios, en las hojas ocultas o en el nombre del archivo. No importan las tildes ni las mayúsculas, y `reform*` vale para cualquier terminación. La lista se queda en tu cuenta de usuario.

## Precisión

En pruebas con 3.327 páginas creadas al azar (tipos de letra, tamaños, colores, fondos y giros distintos):

| Medida | Resultado |
|---|---|
| Tachones mal hechos detectados | 17.217 de 17.222 |
| Textos visibles marcados por error | 2 de 39.813 |
| Tachones propios colocados en el texto correcto | 2.209 de 2.209 |
| Copias con texto recuperable | 0 de 1.108 |

Son páginas sintéticas: en documentos reales puede haber casos distintos. `tests/test_precision.py` repite una muestra en cada cambio.

## Instalación

### Descargar el programa

En la sección **Releases** del repositorio:

- **Windows:** descarga el `.zip`, descomprímelo y abre `Trasluz.exe`. No está firmado, así que Windows puede mostrar un aviso la primera vez.
- **Linux:** descarga el `.tar.gz`, descomprímelo y ejecuta `./Trasluz`.

Cada versión incluye un archivo `SHA256SUMS` para comprobar la descarga.

### Desde el código

Necesitas Python 3.11 o posterior.

```bash
git clone https://github.com/Martinezg-dev/trasluz.git
cd trasluz
python -m venv .venv
source .venv/bin/activate        # En Windows: .venv\Scripts\activate
pip install .
trasluz-gui
```

En Linux, la ventana puede necesitar un paquete del sistema: `sudo apt install libegl1 libxcb-cursor0`.

## Uso

**Ventana:** suelta archivos o carpetas, lee el informe, elige qué se quita y pulsa **Crear copia limpia**. Si no tienes ninguno a mano, pulsa **Probar con unos ejemplos**. Se guarda junto al original con `_limpio` en el nombre. Con varios archivos, el **Resumen** los muestra todos y **Limpiar todos** crea las copias de una vez.

**Clic derecho:** en Ajustes, activa **Añadir al clic derecho**. En Windows 11 aparece en «Mostrar más opciones»; en GNOME, en «Scripts». Solo cambia tu cuenta de usuario y se quita igual.

**Copiar archivo** deja la copia en el portapapeles para pegarla en un correo o un chat.

**Idioma:** el botón de arriba y el menú de Ajustes cambian entre español e inglés al momento, también en los informes abiertos. La primera vez se usa el del sistema.

Atajos: `Ctrl+O` añade archivos, `Ctrl+Intro` crea la copia y `Supr` quita un archivo de la lista. Hay más en Ajustes. Desde ahí también se pueden reducir las animaciones; si tu sistema ya lo pide, el programa lo respeta.

**Terminal:**

```bash
trasluz revisar contrato.docx foto.jpg
trasluz revisar --json *.pdf
trasluz revisar --informe informe.html ./carpeta
trasluz limpiar foto.jpg
trasluz limpiar --quitar word.comentarios,word.cambios contrato.docx
trasluz limpiar --quitar-todo --salida ./para-enviar ./carpeta
trasluz limpiar --tachar "Marta Ejemplo" --tachar-datos informe.pdf
trasluz revisar --palabras clientes.txt ./carpeta
trasluz integrar            # clic derecho; con --quitar se deshace
```

Las órdenes también existen en inglés (`check`, `clean`, `integrate`) y `--idioma en` cambia los textos.

| Código de salida | Significado |
|---|---|
| `0` | No se ha encontrado nada |
| `1` | Hay hallazgos, o quedan en la copia |
| `2` | Error, o el archivo solo se ha revisado en parte |

## Cómo protege tus archivos

- **El original nunca se modifica.** Se abre solo para leer, y la copia nunca escribe sobre un archivo existente.
- **La copia se vuelve a analizar antes de guardarla.** Si queda algo que debía desaparecer, o si cambia el contenido que debía conservarse, no se guarda.
- **Los archivos se abren en procesos aparte** con un límite de tiempo. En Linux, también de memoria.
- **Los tachones se eliminan de verdad.** La página pasa a ser una imagen nueva y el texto que había debajo desaparece del archivo.
- **No hay conexiones, cuentas ni estadísticas.** Las pruebas del motor fallan si algo intenta conectarse.

El modelo de amenazas está en [SECURITY.md](SECURITY.md).

## Lo que no hace

Ninguna herramienta puede asegurar que un archivo no revela nada. Esta tiene límites concretos:

- No mira lo que **se ve** en una foto o en un PDF escaneado, como caras, matrículas o documentos.
- La vista previa de Office enseña el contenido, no el diseño exacto.
- El programa no admite `.doc`, `.xls`, `.ppt` ni documentos con contraseña.
- No revisa por dentro los archivos adjuntos o incrustados, ni el texto de los gráficos, esquemas y dibujos de Office.
- Puede no detectar texto tapado si el tachón es semitransparente o deja ver parte de las letras.
- La búsqueda para tachar solo encuentra texto seleccionable. En una página escaneada, dibuja tú los tachones.
- El **nombre del archivo** se conserva. Revísalo tú.
- Limpiar un documento firmado invalida su firma. El programa avisa antes.
- No es un antivirus.

Si algo no se ha podido revisar, el informe lo dice y no da el archivo por bueno.

## Desarrollo

```bash
pip install -e ".[dev]"
pytest
ruff check . && ruff format --check .
```

```text
src/trasluz/
  motor/       análisis y limpieza, sin interfaz ni red
    imagenes.py  pdf.py  word.py  excel.py  powerpoint.py
    ooxml.py       lo que comparten los tres formatos de Office
    sensibles.py   DNI, cuentas, tarjetas y contraseñas
    privadas.py    tu lista de palabras
    textos.py      búsqueda que recuerda el lugar
    heif.py        fotos de iPhone
    nucleo.py      lee, limpia, comprueba y guarda
    aislado.py     lanza el motor en procesos aparte
    lotes.py       busca archivos en carpetas
  idiomas/       un archivo por traducción
  idioma.py      textos en el idioma elegido
  constancia.py  informe en HTML
  integracion.py clic derecho
  gui/         ventana (PySide6)
  terminal.py  órdenes de terminal
tests/         las pruebas crean sus propios archivos trampa, con datos inventados
```

Para publicar una versión, cambia el número en `src/trasluz/__init__.py` y crea una versión con una etiqueta como `v0.5.0`. GitHub prepara los programas de Windows y Linux.

**Otro idioma:** copia `src/trasluz/idiomas/en.json`, traduce la parte derecha de cada línea y añade el idioma en `src/trasluz/idioma.py`. Las pruebas avisan si falta una frase.

**Siguientes pasos:** leer el texto de las imágenes, archivos ZIP y vídeos.

## Licencia

[MIT](LICENSE). Las bibliotecas y la tipografía incluidas tienen sus propias licencias: [TERCEROS.md](TERCEROS.md).

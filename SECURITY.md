# Security

**English** · [Español](#seguridad)

**Reporting a flaw:** use **Security → Report a vulnerability** in the GitHub repository. Don't open a public issue or attach files with real data: a made-up example that reproduces the problem is enough. The most valuable reports are data the program says it removed but is still in the copy, files marked as checked when they weren't, and files that manage to run code, write outside their folder or change the original.

**What it protects against:** sharing hidden data by accident in the supported formats, and damaged files or files built to hang the program. Archives are measured while unpacking, XML entities and DTDs are rejected, huge images are refused, and files are read in a separate process with a time limit (and a memory limit on Linux).

**What it doesn't protect against:** the separate process contains crashes and hangs, but **it is not a sandbox**. A serious flaw in a library could act with your user's permissions, so keep the program up to date. It doesn't delete originals or copies you have already sent, and it can't help if the computer is already compromised.

Only the latest release is supported.

# Seguridad

## Avisar de un fallo

Usa **Security → Report a vulnerability** en el repositorio de GitHub. No abras una incidencia pública ni adjuntes archivos con datos reales: basta con un ejemplo inventado que reproduzca el problema.

Interesan sobre todo estos casos:

- Un dato que el programa dice haber quitado y sigue en la copia.
- Un archivo que se da por revisado sin estarlo.
- Un archivo que consigue ejecutar código, escribir fuera de su carpeta o modificar el original.

## Modelo de amenazas

**De qué protege:** de compartir sin querer datos ocultos en los formatos admitidos, y de archivos dañados o preparados para bloquear el programa.

| Riesgo | Medida |
|---|---|
| Archivos comprimidos trampa | Se mide lo que se descomprime de verdad y se para al llegar al límite |
| XML malicioso (XXE, expansión de entidades) | Sin entidades, sin DTD y sin red; un documento con DTD se rechaza |
| Rutas trampa dentro de un documento de Office | Nunca se extrae nada al disco y se rechazan los nombres sospechosos |
| Imágenes gigantes | Límite de píxeles antes de descomprimir |
| Fallo en una biblioteca de lectura | Proceso aparte con límite de tiempo y, en Linux, de memoria |
| Texto que imita la interfaz o controla la terminal | Se quitan los caracteres de control; ni la ventana ni el informe interpretan HTML del archivo |
| Fotos HEIC dañadas, que pueden cerrar la biblioteca de lectura | Se comprueba antes la estructura y se leen en el proceso aparte |
| Sobrescribir archivos | La copia se crea en modo exclusivo |

**De qué no protege:**

- Los procesos de lectura se reutilizan hasta 25 veces para ir más rápido. Si uno falla o se bloquea, se descarta.
- El proceso aparte limita bloqueos y cierres, pero **no es un entorno aislado del sistema**. Un fallo grave en una biblioteca podría actuar con los permisos del usuario. Mantén el programa actualizado.
- No borra el original ni las copias que ya hayas enviado.
- No protege si el equipo ya está comprometido.

## Versiones con soporte

Solo la última publicada.

import io
import re
import zipfile

import crear
import pytest
from openpyxl import load_workbook
from pptx import Presentation

from trasluz.motor import NoSePuedeRevisar, Veredicto, analizar, limpiar
from trasluz.motor.nucleo import ver


def pruebas(informe, clave):
    return next(h for h in informe.hallazgos if h.clave == clave).pruebas


def claves(informe):
    return {h.clave for h in informe.hallazgos}


def entero(ruta) -> bytes:
    with zipfile.ZipFile(ruta) as z:
        return b"\n".join(n.encode() + b"\n" + z.read(n) for n in z.namelist())


def test_excel_detecta(guardar):
    informe = analizar(guardar("a.xlsx", crear.xlsx()))
    assert informe.veredicto is Veredicto.PARAR
    assert pruebas(informe, "excel.hojas") == ("Costes: Proveedor, Coste, Maderas Ficticias, 55",)
    assert pruebas(informe, "excel.comentarios") == ("Ventas, B2. Jefe Prueba: bajar si insisten",)
    assert pruebas(informe, "excel.filas") == ("Ventas: columna D", "Ventas: fila 5")
    assert "Coordenadas" in pruebas(informe, "excel.imagenes")[0]
    assert "Autor: Lucía Prueba" in pruebas(informe, "excel.autor")
    assert informe.paginas == [0, 1]


def test_excel_limpia(guardar):
    ruta = guardar("a.xlsx", crear.xlsx())
    resultado = limpiar(ruta, {"excel.hojas", "excel.comentarios"})
    assert claves(resultado.informe) == {"excel.filas"}
    todo = entero(resultado.copia)
    for rastro in (
        "Maderas",
        "Proveedor",
        "Jefe",
        "insisten",
        "Lucía",
        "comments",
        "tasa",
        "calcChain",
        "SERIE",
    ):
        assert rastro.encode() not in todo, rastro
    libro = load_workbook(resultado.copia)
    assert libro.sheetnames == ["Ventas", "Lista de precios"]
    ventas = libro["Ventas"]
    assert ventas["C2"].value == 0.55  # dependía de la hoja: queda su resultado
    assert ventas["C4"].value == 110  # dependía de un nombre que apuntaba a ella
    assert ventas["C3"].value == "=B3*2" and ventas["B4"].value == "=SUM(B2:B3)"
    assert ventas["C6"].value == "='Lista de precios'!A1"
    assert list(libro.defined_names) == ["bueno"]
    assert ventas.print_area == "'Ventas'!$A$1:$C$4"


def test_excel_sin_elegir_no_toca_las_hojas(guardar):
    resultado = limpiar(guardar("a.xlsx", crear.xlsx()))
    assert {"excel.hojas", "excel.comentarios"} <= claves(resultado.informe)
    assert load_workbook(resultado.copia)["Ventas"]["C2"].value == "=Costes!B2/B2"


def test_excel_sin_resultado_guardado(guardar):
    datos = crear.xlsx()
    with zipfile.ZipFile(io.BytesIO(datos)) as z:
        nombre = next(n for n in z.namelist() if b"SUM(B2:B3)" in z.read(n))
        hoja = z.read(nombre)
    hoja = re.sub(rb"<v>0.55</v>", b"", hoja)
    with pytest.raises(NoSePuedeRevisar, match="no está guardado"):
        limpiar(guardar("a.xlsx", crear.cambiar_zip(datos, {nombre: hoja})), {"excel.hojas"})


def test_excel_desplegable_que_usa_la_hoja(guardar):
    from openpyxl import Workbook
    from openpyxl.worksheet.datavalidation import DataValidation

    libro = Workbook()
    libro.active["A1"] = "x"
    oculta = libro.create_sheet("Mis datos")
    oculta["A1"], oculta.sheet_state = "opción", "hidden"
    lista = DataValidation(type="list", formula1="'Mis datos'!$A$1:$A$3")
    lista.add("B1")
    libro.active.add_data_validation(lista)
    ruta = guardar("a.xlsx", b"")
    libro.save(ruta)
    with pytest.raises(NoSePuedeRevisar, match="desplegable"):
        limpiar(ruta, {"excel.hojas"})


@pytest.mark.parametrize(
    "formula,usa",
    [
        ("Costes!A1", True),
        ("SUM('Costes'!A:A)", True),
        ("costes!A1", True),
        ("MisCostes!A1", False),
        ("[1]Costes!A1", False),
        ("'O''Neil'!A1", True),
        ("SUM(Enero:Marzo!A1)", True),
        ('INDIRECT("Cos"&"tes!A1")', True),
        ("tasa*2", True),
        ("tasa2*2", False),
        ("Costes2!A1", False),
        ("SUM(A1:B2)", False),
    ],
)
def test_menciones(formula, usa):
    from trasluz.motor.excel import _Menciones

    menciones = _Menciones(["Costes", "O'Neil"])
    menciones.anadir("tasa")
    assert menciones.en(formula) is usa


def test_excel_ruta_conexion_e_impresora(guardar):
    datos = crear.xlsx()
    with zipfile.ZipFile(io.BytesIO(datos)) as z:
        libro, tipos = z.read("xl/workbook.xml"), z.read("[Content_Types].xml")
        rels = z.read("xl/_rels/workbook.xml.rels")
    ruta_abs = (
        b'<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006">'
        b'<mc:Choice Requires="x15"><x15ac:absPath url="C:\\Users\\lucia\\Mis cuentas\\" '
        b'xmlns:x15ac="http://schemas.microsoft.com/office/spreadsheetml/2010/11/ac"/></mc:Choice></mc:AlternateContent>'
    )
    conexion = (
        b'<connections xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><connection id="1" name="ERP">'
        b'<dbPr connection="Server=db1;User=ana;Password=hunter2;"/></connection></connections>'
    )
    base = b"application/vnd.openxmlformats-officedocument.spreadsheetml."
    datos = crear.cambiar_zip(
        datos,
        {
            "xl/workbook.xml": re.sub(
                rb"(<workbook [^>]*>)", rb"\1" + ruta_abs.replace(b"\\", b"\\\\"), libro
            ),
            "xl/connections.xml": conexion,
            "[Content_Types].xml": tipos.replace(
                b"</Types>",
                b'<Override PartName="/xl/connections.xml" ContentType="'
                + base
                + b'connections+xml"/></Types>',
            ),
            "xl/_rels/workbook.xml.rels": rels.replace(
                b"</Relationships>",
                b'<Relationship Id="rIdC" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/connections" Target="connections.xml"/></Relationships>',
            ),
        },
    )
    ruta = guardar("a.xlsx", datos)
    informe = analizar(ruta)
    assert "lucia" in pruebas(informe, "excel.ruta")[0]
    assert "db1" in pruebas(informe, "excel.conexiones")[0]
    assert "hunter2" not in str(informe.hallazgos)
    copia = limpiar(ruta).copia
    assert b"Mis cuentas" not in entero(copia)
    load_workbook(copia)


def test_powerpoint_detecta(guardar):
    informe = analizar(guardar("a.pptx", crear.pptx()))
    assert pruebas(informe, "powerpoint.notas") == ("Diapositiva 1. no mencionar la deuda",)
    assert pruebas(informe, "powerpoint.ocultas") == (
        "Diapositiva 2. Diapositiva guardada despidos en marzo",
    )
    assert pruebas(informe, "powerpoint.comentarios") == (
        "Diapositiva 1. Jefe Prueba: exagera la cifra",
    )
    assert pruebas(informe, "powerpoint.fuera") == ("Diapositiva 1. aparcado fuera",)
    assert pruebas(informe, "powerpoint.recortes") == ("Imágenes recortadas: 1",)
    assert informe.paginas == [0, 1]


def test_powerpoint_limpia(guardar):
    ruta = guardar("a.pptx", crear.pptx())
    resultado = limpiar(ruta, {"powerpoint.notas", "powerpoint.ocultas", "powerpoint.comentarios"})
    assert claves(resultado.informe) == {"powerpoint.fuera", "powerpoint.recortes"}
    todo = entero(resultado.copia)
    for rastro in (
        "deuda",
        "despidos",
        "exagera",
        "Jefe",
        "Lucía",
        "slide2.xml",
        "notesSlide1",
        "SERIE",
    ):
        assert rastro.encode() not in todo, rastro
    copia = Presentation(str(resultado.copia))
    assert [d.shapes.title.text for d in copia.slides] == ["Plan 2027", "Gracias"]
    assert b"hlinksldjump" not in todo


def test_vistas(guardar):
    ruta = guardar("a.xlsx", crear.xlsx())
    oculta, ventas = ver(ruta, 0), ver(ruta, 1)
    assert oculta.nombre == "Costes (oculta)" and oculta.total == 3
    assert oculta.tabla[1] == [("Maderas Ficticias", "oculto"), ("55", "oculto")]
    assert ventas.tabla[1][1] == ("100", "comentado")
    assert ventas.tabla[1][3] == ("col oculta", "oculto") and ventas.tabla[4][0][1] == "oculto"
    diapositiva = ver(guardar("a.pptx", crear.pptx()), 0)
    assert diapositiva.parrafos[0] == (True, [("Plan 2027", "")])
    assert (False, [("no mencionar la deuda", "nota")]) in diapositiva.parrafos


def test_zip_cualquiera(guardar):
    salida = io.BytesIO()
    with zipfile.ZipFile(salida, "w") as z:
        z.writestr("a.txt", "hola")
    with pytest.raises(NoSePuedeRevisar, match="comprimido"):
        analizar(guardar("a.zip", salida.getvalue()))

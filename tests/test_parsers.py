import io
import zipfile
from datetime import date

from app.parsers import parse_file
from app.parsers.pdf_text import parse_text

from .fixtures import make_pdf, make_xml


def test_xml_ubl():
    d = parse_file("f.xml", make_xml(numero=45, subtotal=1000))
    assert d["serie"] == "F001" and d["numero"] == "45"
    assert d["fecha_emision"] == date(2026, 11, 3)
    assert d["fecha_vencimiento"] == date(2026, 12, 3)
    assert d["emisor_ruc"] == "20123456789"
    assert d["cliente_ruc"] == "20601234567"
    assert d["cliente_nombre"] == "CLIENTE EJEMPLO S.A."
    assert d["total"] == 1180.0 and d["igv"] == 180.0 and d["subtotal"] == 1000.0
    assert d["moneda"] == "PEN" and d["tipo"] == "factura"


def test_zip_con_xml():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("R-20123456789-01-F001-7.xml", make_xml(numero=7))
    d = parse_file("f.zip", buf.getvalue())
    assert d["numero"] == "7" and d["total"] == 1180.0


def test_pdf():
    d = parse_file("f.pdf", make_pdf(numero=9, moneda="USD", subtotal=2500), mi_ruc="20123456789")
    assert (d["serie"], d["numero"]) == ("F001", "9")
    assert d["emisor_ruc"] == "20123456789" and d["cliente_ruc"] == "20601234567"
    assert d["fecha_emision"] == date(2026, 11, 3)
    assert d["fecha_vencimiento"] == date(2026, 12, 3)
    assert d["moneda"] == "USD"
    assert d["total"] == 2950.0 and d["igv"] == 450.0
    assert d["cliente_nombre"] == "CLIENTE EJEMPLO S.A."


def test_texto_variantes():
    texto = """ACME SAC
    R.U.C. N° 20999999999
    FACTURA ELECTRONICA E001 - 0000154
    Fecha de vencimiento: 30/12/2026
    Fecha de emisión: 01 de diciembre de 2026
    Cliente: BETA SRL  RUC 20555555555
    TOTAL A PAGAR S/ 12,345.60"""
    d = parse_text(texto)
    assert (d["serie"], d["numero"]) == ("E001", "154")
    assert d["fecha_emision"] == date(2026, 12, 1)
    assert d["fecha_vencimiento"] == date(2026, 12, 30)
    assert d["total"] == 12345.6
    assert d["cliente_nombre"] == "BETA SRL"


def test_sunat_see_sol_pdf():
    from .fixtures import make_pdf_sunat

    d = parse_file("PDF-DOC-E001-570520111111111.pdf", make_pdf_sunat(), mi_ruc="20111111111")
    assert (d["serie"], d["numero"]) == ("E001", "5705")
    assert d["emisor_ruc"] == "20111111111" and d["emisor_nombre"] == "EMPRESA DEMO S.A.C."
    assert d["cliente_ruc"] == "20222222222" and d["cliente_nombre"] == "CLIENTE DEMO S.A.C."
    assert d["fecha_emision"] == date(2026, 11, 17)
    assert d["fecha_vencimiento"] == date(2026, 12, 17)  # tomada de la tabla de cuotas
    assert (d["subtotal"], d["igv"], d["total"]) == (256.29, 46.13, 302.42)
    assert d["moneda"] == "PEN"


def test_sunat_see_sol_dolares():
    from .fixtures import make_pdf_sunat

    d = parse_file("x.pdf", make_pdf_sunat(dolares=True, subtotal=1000))
    assert d["moneda"] == "USD" and d["total"] == 1180.0


def test_sunat_texto_plano_varios_rucs_propios():
    from .fixtures import TEXTO_SUNAT_PLANO

    # Ambas empresas son "mías": el emisor es la que aparece primero (la de la cabecera)
    d = parse_text(TEXTO_SUNAT_PLANO, mi_ruc="20333333333, 20111111111")
    assert d["emisor_ruc"] == "20111111111" and d["cliente_ruc"] == "20333333333"
    assert d["emisor_nombre"] == "EMPRESA DEMO S.A.C."
    assert d["cliente_nombre"] == "CLIENTE DEMO SELVA S.A.C."
    assert (d["subtotal"], d["igv"], d["total"]) == (19813.77, 3566.48, 23380.25)
    assert d["fecha_vencimiento"] == date(2026, 12, 25)


def test_datos_desde_nombre_archivo():
    from app.parsers.pdf_text import datos_desde_nombre

    assert datos_desde_nombre("PDF-DOC-E001-570520111111111.pdf") == {
        "serie": "E001", "numero": "5705", "emisor_ruc": "20111111111"}
    assert datos_desde_nombre("20111111111-01-F001-00000012.pdf")["numero"] == "12"


def test_sunat_pdf_con_detraccion_y_oc():
    from .fixtures import make_pdf_sunat

    d = parse_file("x.pdf", make_pdf_sunat(subtotal=2067.42, detraccion=293.0, orden_compra="4500006563"))
    assert d["total"] == 2439.56 and d["detraccion"] == 293.0 and d["monto_neto"] == 2146.56
    assert d["orden_compra"] == "4500006563"
    assert d["fecha_vencimiento"] == date(2026, 12, 17)


def test_sunat_pdf_sin_detraccion():
    from .fixtures import make_pdf_sunat

    d = parse_file("x.pdf", make_pdf_sunat())
    assert d["detraccion"] is None and d["monto_neto"] == 302.42 and d["orden_compra"] is None


def test_xml_detraccion_y_oc():
    d = parse_file("f.xml", make_xml(subtotal=2000, detraccion=283.0, orden_compra="OC-77"))
    assert d["total"] == 2360.0 and d["detraccion"] == 283.0 and d["monto_neto"] == 2077.0
    assert d["orden_compra"] == "OC-77"

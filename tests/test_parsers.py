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

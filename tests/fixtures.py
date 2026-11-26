"""Generadores de comprobantes de prueba (XML UBL y PDF)."""
from __future__ import annotations

import io
from datetime import date

UBL = """<?xml version="1.0" encoding="UTF-8"?>
<Invoice xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
  xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
  xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
  <cbc:UBLVersionID>2.1</cbc:UBLVersionID>
  <cbc:ID>{serie}-{numero:08d}</cbc:ID>
  <cbc:IssueDate>{emision}</cbc:IssueDate>
  <cbc:DueDate>{vence}</cbc:DueDate>
  <cbc:InvoiceTypeCode listID="0101">01</cbc:InvoiceTypeCode>
  <cbc:DocumentCurrencyCode>{moneda}</cbc:DocumentCurrencyCode>
  <cac:AccountingSupplierParty><cac:Party>
    <cac:PartyIdentification><cbc:ID schemeID="6">{emisor_ruc}</cbc:ID></cac:PartyIdentification>
    <cac:PartyLegalEntity><cbc:RegistrationName><![CDATA[{emisor}]]></cbc:RegistrationName></cac:PartyLegalEntity>
  </cac:Party></cac:AccountingSupplierParty>
  <cac:AccountingCustomerParty><cac:Party>
    <cac:PartyIdentification><cbc:ID schemeID="6">{cliente_ruc}</cbc:ID></cac:PartyIdentification>
    <cac:PartyLegalEntity><cbc:RegistrationName><![CDATA[{cliente}]]></cbc:RegistrationName></cac:PartyLegalEntity>
  </cac:Party></cac:AccountingCustomerParty>
{extra}
  <cac:TaxTotal><cbc:TaxAmount currencyID="{moneda}">{igv:.2f}</cbc:TaxAmount></cac:TaxTotal>
  <cac:LegalMonetaryTotal>
    <cbc:LineExtensionAmount currencyID="{moneda}">{subtotal:.2f}</cbc:LineExtensionAmount>
    <cbc:PayableAmount currencyID="{moneda}">{total:.2f}</cbc:PayableAmount>
  </cac:LegalMonetaryTotal>
</Invoice>
"""


def make_xml(serie="F001", numero=123, emision=date(2026, 11, 3), vence=date(2026, 12, 3), moneda="PEN",
             emisor_ruc="20123456789", emisor="MI EMPRESA S.A.C.", cliente_ruc="20601234567",
             cliente="CLIENTE EJEMPLO S.A.", subtotal=1000.0, detraccion=None, orden_compra=None) -> bytes:
    igv = round(subtotal * 0.18, 2)
    extra = ""
    if orden_compra:
        extra += f"<cac:OrderReference><cbc:ID>{orden_compra}</cbc:ID></cac:OrderReference>"
    if detraccion:
        neto = round(subtotal + igv - detraccion, 2)
        extra += (f'<cac:PaymentTerms><cbc:ID>Detraccion</cbc:ID><cbc:PaymentMeansID>022</cbc:PaymentMeansID>'
                  f'<cbc:PaymentPercent>12.00</cbc:PaymentPercent><cbc:Amount currencyID="PEN">{detraccion:.2f}</cbc:Amount></cac:PaymentTerms>'
                  f'<cac:PaymentTerms><cbc:ID>FormaPago</cbc:ID><cbc:PaymentMeansID>Credito</cbc:PaymentMeansID>'
                  f'<cbc:Amount currencyID="PEN">{neto:.2f}</cbc:Amount></cac:PaymentTerms>')
    return UBL.format(extra=extra, serie=serie, numero=numero, emision=emision, vence=vence, moneda=moneda,
                      emisor_ruc=emisor_ruc, emisor=emisor, cliente_ruc=cliente_ruc, cliente=cliente,
                      igv=igv, subtotal=subtotal, total=subtotal + igv).encode()


def make_pdf(serie="F001", numero=123, emision=date(2026, 11, 3), vence=date(2026, 12, 3), moneda="PEN",
             emisor_ruc="20123456789", emisor="MI EMPRESA S.A.C.", cliente_ruc="20601234567",
             cliente="CLIENTE EJEMPLO S.A.", subtotal=1000.0) -> bytes:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    igv = round(subtotal * 0.18, 2)
    sim = "US$" if moneda == "USD" else "S/"
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    lines = [
        emisor,
        "Av. Siempre Viva 123 - Lima",
        f"FACTURA ELECTRÓNICA   RUC: {emisor_ruc}",
        f"{serie}-{numero:08d}",
        f"Fecha de Emisión: {emision:%d/%m/%Y}",
        f"Fecha de Vencimiento: {vence:%d/%m/%Y}",
        f"Señor(es): {cliente}",
        f"RUC: {cliente_ruc}",
        "Moneda: " + ("DÓLARES AMERICANOS" if moneda == "USD" else "SOLES"),
        "Descripción   Cant.   P.Unit   Importe",
        f"Servicio de consultoría   1   {subtotal:,.2f}   {subtotal:,.2f}",
        f"Op. Gravada: {sim} {subtotal:,.2f}",
        f"IGV 18%: {sim} {igv:,.2f}",
        f"Importe Total: {sim} {subtotal + igv:,.2f}",
    ]
    y = 800
    for line in lines:
        c.drawString(50, y, line)
        y -= 22
    c.save()
    return buf.getvalue()


def make_pdf_sunat(serie="E001", numero=5705, emision=date(2026, 11, 17), vence=date(2026, 12, 17),
                   emisor_ruc="20111111111", emisor="EMPRESA DEMO S.A.C.", cliente_ruc="20222222222",
                   cliente="CLIENTE DEMO S.A.C.", subtotal=256.29, dolares=False, detraccion=None,
                   orden_compra=None) -> bytes:
    """Imita la representación impresa del Sistema de Emisión de SUNAT (SEE-SOL),
    con columnas y varias etiquetas en una misma línea."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    igv = round(subtotal * 0.18, 2)
    total = round(subtotal + igv, 2)
    neto = round(total - (detraccion or 0), 2)
    sim = "US$" if dolares else "S/"
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.setFont("Helvetica", 8)
    c.drawString(40, 810, "MARCA UNO, MARCA DOS")
    c.drawString(40, 798, emisor)
    c.drawString(40, 786, "AV. DEMO 123 - LIMA - LIMA")
    c.drawString(400, 810, "FACTURA ELECTRONICA")
    c.drawString(400, 798, f"RUC: {emisor_ruc}")
    c.drawString(400, 786, f"{serie}-{numero}")
    rows = [
        ("Fecha de Emisión", f"{emision:%d/%m/%Y}"),
        ("Señor(es)", cliente),
        ("RUC", cliente_ruc),
        ("Dirección del Cliente", "AV. CLIENTE 456 LIMA-LIMA-SAN ISIDRO"),
        ("Tipo de Moneda", "DOLARES AMERICANOS" if dolares else "SOLES"),
        ("Observación", orden_compra or ""),
    ]
    y = 760
    for k, v in rows:
        c.drawString(40, y, k)
        c.drawString(160, y, f":   {v}")
        y -= 12
    c.drawString(40, y, "Forma de pago: Crédito"); y -= 18
    c.drawString(40, y, "Cantidad   Unidad Medida   Descripción   Valor Unitario   ICBPER"); y -= 12
    c.drawString(40, y, f"1.00   UNIDAD   COMISION MARKETPLACE   {subtotal:.2f}   0.00"); y -= 18
    c.drawString(40, y, f"Valor de Venta de Operaciones Gratuitas : {sim} 0.00"); y -= 18
    c.drawString(40, y, "SON: CANTIDAD EN LETRAS Y 00/100 SOLES")
    tot = [("Sub Total Ventas", subtotal), ("Anticipos", 0), ("Descuentos", 0), ("Valor Venta", subtotal),
           ("ISC", 0), ("IGV", igv), ("ICBPER", 0), ("Otros Cargos", 0), ("Importe Total", total)]
    ty = y
    for k, v in tot:
        c.drawString(380, ty, f"{k} :"); c.drawString(480, ty, f"{sim} {v:,.2f}"); ty -= 12
    y = ty - 12
    if detraccion:
        c.drawString(40, y, "Información de la detracción"); y -= 12
        c.drawString(40, y, "Bien o Servicio:   022 Otros servicios empresariales   Porcentaje de detracción:   12.00"); y -= 12
        c.drawString(40, y, f"Monto detracción:   {sim} {detraccion:,.2f}"); y -= 12
    c.drawString(40, y, f"Información del crédito   : Monto neto pendiente de pago   :   {sim} {neto:,.2f}"); y -= 12
    c.drawString(40, y, "Total de Cuotas   :   1"); y -= 12
    c.drawString(40, y, "Nº Cuota   Fec. Venc.   Monto     Nº Cuota   Fec. Venc.   Monto"); y -= 12
    c.drawString(40, y, f"1   {vence:%d/%m/%Y}   {neto:,.2f}"); y -= 18
    c.drawString(40, y, "Esta es una representación impresa de la factura electrónica, generada en el Sistema de SUNAT.")
    c.save()
    return buf.getvalue()


# Texto tal como lo devuelve un lector que une todas las líneas (datos ficticios, formato SUNAT real)
TEXTO_SUNAT_PLANO = (
    "MARCA UNO, MARCA DOS  EMPRESA DEMO S.A.C.  AV. DEMO 250 SANTIAGO DE SURCO - LIMA - LIMA  "
    "FACTURA ELECTRONICA RUC: 20111111111 E001-5768  Fecha de Emisión   :   25/11/2026  "
    "Señor(es)   :   CLIENTE DEMO SELVA S.A.C.  RUC   :   20333333333  "
    "Dirección del Receptor de la factura :   JR. DEMO 326 LORETO MAYNAS IQUITOS  "
    "Tipo de Moneda   :   SOLES  Observación   :  Forma de pago: Crédito  "
    "Cantidad   Unidad Medida   Descripción   Valor Unitario   ICBPER  220.00   UNIDAD   PRODUCTO A 79.398305   0.00  "
    "Valor de Venta de Operaciones Gratuitas : S/ 0.00  SON: VEINTITRES MIL Y 25/100 SOLES  "
    "Orden de Compra : 0013248  Sub Total Ventas :   S/ 19,813.77 Anticipos :   S/ 0.00 Descuentos :   S/ 0.00 "
    "Valor Venta :   S/ 19,813.77 ISC :   S/ 0.00 IGV :   S/ 3,566.48 ICBPER :   S/ 0.00  Otros Cargos :   S/ 0.00 "
    "Importe Total :   S/ 23,380.25  Información del crédito   : Monto neto pendiente de pago   :   S/ 23,380.25 "
    "Total de Cuotas   :   1  Nº Cuota Fec. Venc.   Monto  1   25/12/2026   23,380.25  "
    "Esta es una representación impresa de la factura electrónica, generada en el Sistema de SUNAT."
)

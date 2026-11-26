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
  <cac:TaxTotal><cbc:TaxAmount currencyID="{moneda}">{igv:.2f}</cbc:TaxAmount></cac:TaxTotal>
  <cac:LegalMonetaryTotal>
    <cbc:LineExtensionAmount currencyID="{moneda}">{subtotal:.2f}</cbc:LineExtensionAmount>
    <cbc:PayableAmount currencyID="{moneda}">{total:.2f}</cbc:PayableAmount>
  </cac:LegalMonetaryTotal>
</Invoice>
"""


def make_xml(serie="F001", numero=123, emision=date(2026, 11, 3), vence=date(2026, 12, 3), moneda="PEN",
             emisor_ruc="20123456789", emisor="MI EMPRESA S.A.C.", cliente_ruc="20601234567",
             cliente="CLIENTE EJEMPLO S.A.", subtotal=1000.0) -> bytes:
    igv = round(subtotal * 0.18, 2)
    return UBL.format(serie=serie, numero=numero, emision=emision, vence=vence, moneda=moneda,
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

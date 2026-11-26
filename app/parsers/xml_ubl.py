"""Lectura de comprobantes electrónicos XML en formato UBL 2.1 (SUNAT Perú)."""
from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import date

TIPOS_RAIZ = {
    "Invoice": "factura",
    "CreditNote": "nota de crédito",
    "DebitNote": "nota de débito",
}
# Catálogo 01 SUNAT
TIPOS_CODIGO = {"01": "factura", "03": "boleta", "07": "nota de crédito", "08": "nota de débito"}


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _find(el: ET.Element | None, path: str) -> ET.Element | None:
    """Busca ignorando namespaces. `path` usa nombres locales separados por '/'."""
    if el is None:
        return None
    return el.find("/".join(f"{{*}}{p}" for p in path.split("/")))


def _text(el: ET.Element | None, path: str) -> str | None:
    node = _find(el, path)
    if node is None or node.text is None:
        return None
    return node.text.strip() or None


def _amount(el: ET.Element | None, path: str) -> float | None:
    t = _text(el, path)
    try:
        return round(float(t), 2) if t is not None else None
    except ValueError:
        return None


def _date(t: str | None) -> date | None:
    try:
        return date.fromisoformat(t[:10]) if t else None
    except ValueError:
        return None


def _party(root: ET.Element, role: str) -> tuple[str | None, str | None]:
    party = _find(root, f"{role}/Party")
    ruc = _text(party, "PartyIdentification/ID") or _text(root, f"{role}/CustomerAssignedAccountID")
    nombre = (
        _text(party, "PartyLegalEntity/RegistrationName")
        or _text(party, "PartyName/Name")
        or _text(root, f"{role}/Party/PartyLegalEntity/RegistrationName")
    )
    return ruc, nombre


def parse_xml(content: bytes) -> dict:
    root = ET.fromstring(content)
    raiz = _local(root.tag)
    if raiz not in TIPOS_RAIZ:
        raise ValueError(f"El XML no es un comprobante UBL (raíz: {raiz})")

    tipo = TIPOS_RAIZ[raiz]
    codigo = _text(root, "InvoiceTypeCode")
    if codigo in TIPOS_CODIGO:
        tipo = TIPOS_CODIGO[codigo]

    serie = numero = None
    doc_id = _text(root, "ID")
    if doc_id and "-" in doc_id:
        serie, numero = (p.strip() for p in doc_id.split("-", 1))
        numero = numero.lstrip("0") or "0"

    emisor_ruc, emisor_nombre = _party(root, "AccountingSupplierParty")
    cliente_ruc, cliente_nombre = _party(root, "AccountingCustomerParty")

    totales = _find(root, "LegalMonetaryTotal")
    if totales is None:
        totales = _find(root, "RequestedMonetaryTotal")
    vencimiento = _text(root, "DueDate") or _text(root, "PaymentTerms/PaymentDueDate")

    detraccion = monto_neto = None
    for pt in root.findall("{*}PaymentTerms"):
        pid = (_text(pt, "ID") or "").lower()
        if pid.startswith("detrac"):
            detraccion = _amount(pt, "Amount")
        elif pid == "formapago" and (_text(pt, "PaymentMeansID") or "").lower() == "credito":
            monto_neto = _amount(pt, "Amount")

    return {
        "detraccion": detraccion,
        "monto_neto": monto_neto,
        "orden_compra": _text(root, "OrderReference/ID"),
        "tipo": tipo,
        "serie": serie,
        "numero": numero,
        "fecha_emision": _date(_text(root, "IssueDate")),
        "fecha_vencimiento": _date(vencimiento),
        "emisor_ruc": emisor_ruc,
        "emisor_nombre": emisor_nombre,
        "cliente_ruc": cliente_ruc,
        "cliente_nombre": cliente_nombre,
        "moneda": _text(root, "DocumentCurrencyCode") or "PEN",
        "subtotal": _amount(totales, "LineExtensionAmount"),
        "igv": _amount(root, "TaxTotal/TaxAmount"),
        "total": _amount(totales, "PayableAmount"),
    }

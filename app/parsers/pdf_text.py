"""Lectura "best effort" de facturas en PDF a partir de su texto.

Los PDF no tienen una estructura estándar, así que se usan patrones típicos
de las representaciones impresas de comprobantes electrónicos peruanos.
Lo que no se pueda leer queda vacío y la factura se marca para revisión.
"""
from __future__ import annotations

import io
import re
from datetime import date

MESES = {
    "ene": 1, "feb": 2, "mar": 3, "abr": 4, "may": 5, "jun": 6,
    "jul": 7, "ago": 8, "set": 9, "sep": 9, "oct": 10, "nov": 11, "dic": 12,
}

RE_SERIE = re.compile(r"\b([FBE][A-Z0-9]{3})\s*[-–]\s*0*(\d{1,8})\b")
RE_RUC_ETIQUETA = re.compile(r"R\.?\s*U\.?\s*C\.?\s*(?:N[°º.o]*)?\s*[:.]?\s*(\d{11})\b", re.I)
RE_RUC = re.compile(r"\b((?:10|15|16|17|20)\d{9})\b")
RE_FECHA_NUM = r"(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})|(\d{4})-(\d{2})-(\d{2})"
RE_FECHA_TXT = r"(\d{1,2})\s+de\s+([a-záéíóú]+)\s+(?:de|del)\s+(\d{4})"
RE_MONTO = r"(?:S/\.?|US\$|\$|USD|PEN)?\s*([0-9]{1,3}(?:[,\s][0-9]{3})*(?:\.[0-9]{2})|[0-9]+\.[0-9]{2})"


def extract_text(content: bytes) -> str:
    import pdfplumber

    with pdfplumber.open(io.BytesIO(content)) as pdf:
        return "\n".join((page.extract_text() or "") for page in pdf.pages)


def _to_date(m: re.Match) -> date | None:
    g = m.groups()
    try:
        if g[0]:
            return date(int(g[2]), int(g[1]), int(g[0]))
        return date(int(g[3]), int(g[4]), int(g[5]))
    except (ValueError, TypeError):
        return None


def _find_date(text: str, *labels: str) -> date | None:
    """Prueba las etiquetas en orden de prioridad."""
    for label in labels:
        found = _find_date_label(text, label)
        if found:
            return found
    return None


def _find_date_label(text: str, labels: str) -> date | None:
    m = re.search(rf"(?:{labels})[^\n\d]{{0,25}}(?:{RE_FECHA_NUM})", text, re.I)
    if m:
        # reconstruir el match solo de la fecha
        fm = re.search(RE_FECHA_NUM, m.group(0))
        if fm:
            return _to_date(fm)
    m = re.search(rf"(?:{labels})[^\n\d]{{0,25}}{RE_FECHA_TXT}", text, re.I)
    if m:
        mes = MESES.get(m.group(2)[:3].lower())
        if mes:
            try:
                return date(int(m.group(3)), mes, int(m.group(1)))
            except ValueError:
                return None
    return None


def _to_amount(s: str) -> float | None:
    try:
        return round(float(s.replace(",", "").replace(" ", "")), 2)
    except ValueError:
        return None


def _find_amount(text: str, labels: str) -> float | None:
    """Toma el último monto que aparece en la línea de la etiqueta."""
    for line in text.splitlines():
        if re.search(labels, line, re.I):
            montos = re.findall(RE_MONTO, line)
            if montos:
                return _to_amount(montos[-1])
    return None


def _name_after(text: str, labels: str) -> str | None:
    m = re.search(rf"(?:{labels})\s*[:.]?\s*([^\n]+)", text, re.I)
    if not m:
        return None
    nombre = re.split(r"\s{2,}|\bR\.?U\.?C\b|\bDNI\b|\bDirecci|\bFecha\b", m.group(1), flags=re.I)[0]
    nombre = nombre.strip(" :-")
    return nombre or None


def parse_text(text: str, mi_ruc: str = "") -> dict:
    data: dict = {"tipo": "factura", "moneda": "PEN"}
    upper = text.upper()

    if "NOTA DE CR" in upper:
        data["tipo"] = "nota de crédito"
    elif "NOTA DE D" in upper:
        data["tipo"] = "nota de débito"
    elif "BOLETA" in upper:
        data["tipo"] = "boleta"

    if re.search(r"US\$|D[ÓO]LAR|USD", upper):
        data["moneda"] = "USD"

    m = RE_SERIE.search(text)
    if m:
        data["serie"], data["numero"] = m.group(1), m.group(2)

    # RUCs: primero los que tienen etiqueta "RUC", luego cualquiera de 11 dígitos
    rucs: list[str] = []
    for r in RE_RUC_ETIQUETA.findall(text) + RE_RUC.findall(text):
        if r not in rucs:
            rucs.append(r)
    if mi_ruc and mi_ruc in rucs:
        # Son facturas emitidas: yo soy el emisor
        data["emisor_ruc"] = mi_ruc
        otros = [r for r in rucs if r != mi_ruc]
        data["cliente_ruc"] = otros[0] if otros else None
    else:
        data["emisor_ruc"] = rucs[0] if rucs else None
        data["cliente_ruc"] = rucs[1] if len(rucs) > 1 else None

    data["fecha_emision"] = _find_date(
        text, r"fecha\s+de\s+emisi[oó]n|f\.?\s*emisi[oó]n|emitido", r"fecha(?!\s+de\s+venc)"
    )
    data["fecha_vencimiento"] = _find_date(text, r"fecha\s+de\s+vencimiento|vencimiento|f\.?\s*venc")

    data["total"] = _find_amount(
        text, r"importe\s+total|total\s+a\s+pagar|total\s+venta|monto\s+total|^\s*total\b"
    )
    data["igv"] = _find_amount(text, r"\bI\.?G\.?V\.?\b")
    data["subtotal"] = _find_amount(
        text, r"op\.?\s*gravada|operaci[oó]n\s+gravada|valor\s+de\s+venta|sub\s*-?\s*total"
    )
    if data["total"] is None and data["subtotal"] is not None and data["igv"] is not None:
        data["total"] = round(data["subtotal"] + data["igv"], 2)

    data["cliente_nombre"] = _name_after(
        text, r"se[ñn]or(?:\(es\)|es)?|cliente|raz[oó]n\s+social\s+del\s+cliente|adquiriente|adquirente"
    )
    # El nombre del emisor suele ser la primera línea con texto del documento
    for line in text.splitlines():
        line = line.strip()
        if len(line) > 3 and not re.search(r"factura|boleta|r\.?u\.?c|electr[oó]nica", line, re.I):
            data["emisor_nombre"] = line[:250]
            break

    return data


def parse_pdf(content: bytes, mi_ruc: str = "") -> dict:
    return parse_text(extract_text(content), mi_ruc=mi_ruc)

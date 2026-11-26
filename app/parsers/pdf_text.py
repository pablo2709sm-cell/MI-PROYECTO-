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


def _find_amount(text: str, *labels: str) -> float | None:
    """Monto que aparece justo después de la etiqueta (p. ej. "IGV :   S/ 46.13").

    Las etiquetas se prueban en orden de prioridad. Funciona tanto si el PDF
    trae cada dato en su línea como si varias etiquetas comparten línea.
    """
    for label in labels:
        m = re.search(rf"(?:{label})\s*(?:\d{{1,2}}\s*%)?\s*[:.]?\s*{RE_MONTO}", text, re.I)
        if m:
            return _to_amount(m.group(1))
    return None


def _cuotas_vencimiento(text: str) -> date | None:
    """Representación SUNAT: tabla "Nº Cuota  Fec. Venc.  Monto" -> última cuota."""
    i = re.search(r"informaci[oó]n\s+del\s+cr[eé]dito|fec\.?\s*venc", text, re.I)
    if not i:
        return None
    fechas = []
    for m in re.finditer(r"\b\d{1,3}\s+(\d{2})/(\d{2})/(\d{4})\s+[\d,]+\.\d{2}", text[i.start():]):
        try:
            fechas.append(date(int(m.group(3)), int(m.group(2)), int(m.group(1))))
        except ValueError:
            pass
    return max(fechas) if fechas else None


RE_SOCIEDAD = re.compile(
    r"\b(?:S\.?A\.?C\.?|S\.?A\.?A\.?|S\.?R\.?L\.?|E\.?I\.?R\.?L\.?|S\.?A\.?)(?=\s|$)", re.I
)


def _emisor_nombre(text: str) -> str | None:
    """Razón social del emisor, buscada en el encabezado (antes de los datos del cliente)."""
    fin = re.search(r"fecha\s+de\s+emisi|se[ñn]or|cliente|adquir", text, re.I)
    cabecera = text[: fin.start()] if fin else text[:400]
    partes = []
    for p in re.split(r"\n|\s{2,}", cabecera):
        # quitar lo que pertenece al recuadro del comprobante (pdfplumber lo pone en la misma línea)
        p = re.split(r"factura|boleta|nota\s+de|\bR\.?\s*U\.?\s*C\b", p, flags=re.I)[0].strip(" ,:-")
        if len(p) > 3:
            partes.append(p)
    for parte in partes:  # preferir el texto con forma de razón social (S.A.C., E.I.R.L., ...)
        if RE_SOCIEDAD.search(parte):
            return parte[:250]
    return partes[0][:250] if partes else None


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

    m = re.search(r"tipo\s+de\s+moneda\s*:?\s*([A-ZÁÉÍÓÚ]+)", text, re.I)
    if m:
        data["moneda"] = "USD" if m.group(1).upper().startswith("D") else "EUR" if m.group(1).upper().startswith("EURO") else "PEN"
    elif re.search(r"US\$|D[ÓO]LAR|\bUSD\b", upper):
        data["moneda"] = "USD"

    m = RE_SERIE.search(text)
    if m:
        data["serie"], data["numero"] = m.group(1), m.group(2)

    # RUCs: primero los que tienen etiqueta "RUC", luego cualquiera de 11 dígitos
    rucs: list[str] = []
    for r in RE_RUC_ETIQUETA.findall(text) + RE_RUC.findall(text):
        if r not in rucs:
            rucs.append(r)
    mis_rucs = [r.strip() for r in mi_ruc.split(",") if r.strip()]
    propio = next((r for r in rucs if r in mis_rucs), None)
    if propio:
        # Son facturas emitidas: uno de mis RUC es el emisor (el primero que aparece)
        data["emisor_ruc"] = propio
        otros = [r for r in rucs if r != propio]
        data["cliente_ruc"] = otros[0] if otros else None
    else:
        data["emisor_ruc"] = rucs[0] if rucs else None
        data["cliente_ruc"] = rucs[1] if len(rucs) > 1 else None

    data["fecha_emision"] = _find_date(
        text, r"fecha\s+de\s+emisi[oó]n|f\.?\s*emisi[oó]n|emitido", r"fecha(?!\s+de\s+venc)"
    )
    data["fecha_vencimiento"] = _find_date(
        text, r"fecha\s+de\s+vencimiento|f\.?\s*de\s*venc|vencimiento"
    ) or _cuotas_vencimiento(text)

    data["total"] = _find_amount(
        text, r"importe\s+total", r"total\s+a\s+pagar", r"monto\s+total", r"total\s+venta",
        r"(?<![a-z]\s)(?<!sub\s)\btotal\b(?!\s+de\s+cuotas)",
    )
    data["igv"] = _find_amount(text, r"\bI\.?G\.?V\.?")
    data["subtotal"] = _find_amount(
        text, r"op\.?\s*gravadas?", r"operaci[oó]n(?:es)?\s+gravadas?", r"valor\s+(?:de\s+)?venta(?!\s+de\s+operaciones)",
        r"sub\s*-?\s*total(?:\s+ventas)?",
    )
    if data["total"] is None and data["subtotal"] is not None and data["igv"] is not None:
        data["total"] = round(data["subtotal"] + data["igv"], 2)

    data["cliente_nombre"] = _name_after(
        text, r"se[ñn]or(?:\(es\)|es)?|cliente|raz[oó]n\s+social\s+del\s+cliente|adquiriente|adquirente"
    )
    data["emisor_nombre"] = _emisor_nombre(text)

    # Detracción y monto neto (facturas al crédito con SPOT)
    data["detraccion"] = _find_amount(text, r"monto\s+(?:de\s+(?:la\s+)?)?detracci[oó]n")
    data["monto_neto"] = _find_amount(text, r"monto\s+neto\s+pendiente\s+de\s+pago")
    m = re.search(r"orden\s+de\s+compra\s*:?\s*([A-Z0-9][A-Z0-9\-/]{2,30})", text, re.I) or re.search(
        r"observaci[oó]n\s*:?\s*(\d{6,15})\b", text, re.I
    )
    data["orden_compra"] = m.group(1) if m else None

    return data


# Nombre típico de SUNAT / OSE: "PDF-DOC-E001-5705<RUC>.pdf" o "<RUC>-01-F001-00000123.pdf"
RE_NOMBRE_SUNAT = re.compile(r"([FBE][A-Z0-9]{3})-0*(\d{1,8}?)((?:10|15|16|17|20)\d{9})\.pdf$", re.I)
RE_NOMBRE_OSE = re.compile(r"((?:10|15|16|17|20)\d{9})-\d{2}-([FBE][A-Z0-9]{3})-0*(\d{1,8})", re.I)


def datos_desde_nombre(nombre: str) -> dict:
    m = RE_NOMBRE_SUNAT.search(nombre)
    if m:
        return {"serie": m.group(1).upper(), "numero": m.group(2), "emisor_ruc": m.group(3)}
    m = RE_NOMBRE_OSE.search(nombre)
    if m:
        return {"serie": m.group(2).upper(), "numero": m.group(3), "emisor_ruc": m.group(1)}
    return {}


def parse_pdf(content: bytes, mi_ruc: str = "", nombre: str = "") -> dict:
    data = parse_text(extract_text(content), mi_ruc=mi_ruc)
    for k, v in datos_desde_nombre(nombre).items():
        if not data.get(k):  # el nombre del archivo solo completa lo que falte
            data[k] = v
    return data

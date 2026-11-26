"""Lectores que convierten un archivo de factura en un diccionario de datos.

Todos devuelven un dict con (algunas de) estas claves:
    tipo, serie, numero, fecha_emision, fecha_vencimiento,
    emisor_ruc, emisor_nombre, cliente_ruc, cliente_nombre,
    moneda, subtotal, igv, total, detraccion, monto_neto, orden_compra
"""
from __future__ import annotations

import io
import zipfile

from .pdf_text import parse_pdf
from .xml_ubl import parse_xml

CAMPOS = (
    "tipo", "serie", "numero", "fecha_emision", "fecha_vencimiento",
    "emisor_ruc", "emisor_nombre", "cliente_ruc", "cliente_nombre",
    "moneda", "subtotal", "igv", "total", "detraccion", "monto_neto", "orden_compra",
)


def file_kind(name: str) -> str | None:
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    return ext if ext in ("pdf", "xml", "zip") else None


def parse_file(name: str, content: bytes, mi_ruc: str = "") -> dict:
    kind = file_kind(name)
    if kind == "xml":
        return parse_xml(content)
    if kind == "pdf":
        return parse_pdf(content, mi_ruc=mi_ruc, nombre=name)
    if kind == "zip":
        return parse_zip(content, mi_ruc=mi_ruc)
    raise ValueError(f"Tipo de archivo no soportado: {name}")


def parse_zip(content: bytes, mi_ruc: str = "") -> dict:
    """SUNAT y muchos OSE envían un ZIP con el XML (y a veces el PDF)."""
    data: dict = {}
    with zipfile.ZipFile(io.BytesIO(content)) as zf:
        names = sorted(zf.namelist(), key=lambda n: 0 if n.lower().endswith(".xml") else 1)
        for n in names:
            kind = file_kind(n)
            if kind not in ("xml", "pdf"):
                continue
            try:
                parsed = parse_file(n, zf.read(n), mi_ruc=mi_ruc)
            except Exception:
                continue
            for k, v in parsed.items():
                if v not in (None, "") and data.get(k) in (None, ""):
                    data[k] = v
    return data

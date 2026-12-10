"""Importa la base de trabajadores (Excel de RRHH) y la consulta por DNI."""
from __future__ import annotations

import io
import re
import unicodedata
from datetime import date, datetime

from openpyxl import load_workbook
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .models import Empleado, Empresa

# encabezado normalizado -> campo
COLUMNAS = {
    "dni": ("dni", "d n i", "documento", "nro documento", "numero documento"),
    "nombres": ("apellidos y nombres", "nombres y apellidos", "trabajador", "nombre"),
    "tipo_planilla": ("tipo planilla", "tipo de planilla"),
    "empresa": ("emp actual", "empresa", "razon social"),
    "ceco": ("codigo ceco", "ceco", "cod ceco", "centro de costo codigo"),
    "ceco_desc": ("descripcion centro de costo", "descripcion ceco", "centro de costo"),
    "cargo": ("cargo en ir", "cargo", "puesto"),
    "sede": ("sede",),
    "fecha_cese": ("fecha cese", "fecha de cese"),
}


class ArchivoInvalido(ValueError):
    pass


def _norm(v) -> str:
    s = unicodedata.normalize("NFKD", str(v or "")).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())


def normalizar_dni(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    s = re.sub(r"\s+", "", str(v)).upper()
    if s.isdigit() and len(s) < 8:
        s = s.zfill(8)
    return s


def _texto(v) -> str:
    return " ".join(str(v).split()) if v is not None else ""


def _ceco(v) -> str:
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return _texto(v)


def _fecha(v) -> date | None:
    """Fecha de cese: cualquier valor no vacío indica que el trabajador está cesado."""
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    txt = _texto(v)
    if not txt or txt in {"-", "0"}:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y"):
        try:
            return datetime.strptime(txt, fmt).date()
        except ValueError:
            pass
    return date(1900, 1, 1)


def _buscar_encabezado(ws):
    for fila in ws.iter_rows(min_row=1, max_row=15):
        nombres = {_norm(c.value): c.column - 1 for c in fila if c.value is not None}
        if not any(n in nombres for n in COLUMNAS["dni"]):
            continue
        mapa = {}
        for campo, alias in COLUMNAS.items():
            for a in alias:  # el primer alias que coincide gana (más específico primero)
                if a in nombres and nombres[a] not in mapa.values():
                    mapa[campo] = nombres[a]
                    break
        return fila[0].row, mapa
    return None, None


def leer_excel(data: bytes) -> list[dict]:
    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception:
        raise ArchivoInvalido("No se pudo leer el archivo. Debe ser un Excel .xlsx.") from None
    for ws in wb.worksheets:
        fila_enc, mapa = _buscar_encabezado(ws)
        if fila_enc is None:
            continue
        if "nombres" not in mapa:
            raise ArchivoInvalido("No se encontró la columna 'APELLIDOS Y NOMBRES'.")
        registros = {}
        for fila in ws.iter_rows(min_row=fila_enc + 1, values_only=True):
            val = lambda campo: fila[mapa[campo]] if campo in mapa and mapa[campo] < len(fila) else None  # noqa: E731
            dni = normalizar_dni(val("dni"))
            if not dni or not _texto(val("nombres")):
                continue
            cese = val("fecha_cese")
            reg = {
                "dni": dni, "nombres": _texto(val("nombres")).upper(),
                "tipo_planilla": _texto(val("tipo_planilla")).upper()[:5], "empresa": _texto(val("empresa")).upper(),
                "ceco": _ceco(val("ceco")), "ceco_desc": _texto(val("ceco_desc")).upper(),
                "cargo": _texto(val("cargo")).upper(), "sede": _texto(val("sede")).upper(),
                "fecha_cese": _fecha(cese),
            }
            previo = registros.get(dni)
            # Si el DNI se repite, se queda el registro vigente (sin cese)
            if previo is None or (previo["fecha_cese"] and not reg["fecha_cese"]):
                registros[dni] = reg
        if not registros:
            raise ArchivoInvalido("El archivo no tiene trabajadores con DNI y nombres.")
        return list(registros.values())
    raise ArchivoInvalido("No se encontró la fila de encabezados con la columna 'D.N.I.'.")


def importar(db: Session, data: bytes) -> dict:
    registros = leer_excel(data)
    db.execute(delete(Empleado))
    db.add_all(Empleado(**r) for r in registros)
    db.commit()
    return {"importados": len(registros), "cesados": sum(1 for r in registros if r["fecha_cese"])}


def _clave_empresa(nombre: str) -> str:
    n = _norm(nombre)
    n = re.sub(r"\b(s a c|sac|s a|sa|s r l|srl|e i r l|eirl)\b", "", n)
    return " ".join(n.split())


def empresa_para(db: Session, nombre: str) -> Empresa | None:
    clave = _clave_empresa(nombre)
    if not clave:
        return None
    for e in db.scalars(select(Empresa)):
        if _clave_empresa(e.razon_social) == clave:
            return e
    return None


def buscar(db: Session, dni: str) -> dict | None:
    e = db.get(Empleado, normalizar_dni(dni))
    if not e:
        return None
    emp = empresa_para(db, e.empresa)
    return {
        "dni": e.dni, "nombres": e.nombres, "tipo_planilla": e.tipo_planilla, "empresa": e.empresa,
        "empresa_id": emp.id if emp else None, "ceco": e.ceco, "ceco_desc": e.ceco_desc, "cargo": e.cargo,
        "sede": e.sede, "cesado": e.fecha_cese is not None,
        "fecha_cese": e.fecha_cese.isoformat() if e.fecha_cese else None,
    }

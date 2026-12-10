"""Totales por día y validaciones de la planilla (criterios de la hoja "INCORRECTO")."""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from itertools import groupby

MOTIVOS_GENERICOS = {
    "movilidad", "taxi", "pasaje", "pasajes", "viaje", "viajes", "traslado", "traslados", "varios",
    "gestiones", "gestion", "diligencia", "diligencias", "trabajo", "oficina", "reunion", "visita", "-",
}


@dataclass
class LineaDatos:
    fecha: date
    motivo: str
    origen: str
    destino: str
    monto: Decimal
    orden: int = 0


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    return " ".join(s.lower().replace(".", " ").split())


def motivo_generico(motivo: str) -> bool:
    m = _norm(motivo)
    return len(m) < 8 or m in MOTIVOS_GENERICOS


def ordenar(lineas):
    return sorted(lineas, key=lambda l: (l.fecha, l.orden))


def con_total_dia(lineas) -> list[tuple[object, Decimal | None]]:
    """Ordena por fecha y devuelve (línea, total del día) con el total solo en la última fila de cada fecha."""
    out = []
    for _, grupo in groupby(ordenar(lineas), key=lambda l: l.fecha):
        grupo = list(grupo)
        total = sum((Decimal(l.monto) for l in grupo), Decimal("0"))
        for i, l in enumerate(grupo):
            out.append((l, total if i == len(grupo) - 1 else None))
    return out


def totales_por_dia(lineas) -> dict[date, Decimal]:
    res: dict[date, Decimal] = {}
    for l in lineas:
        res[l.fecha] = res.get(l.fecha, Decimal("0")) + Decimal(l.monto)
    return res


def errores_bloqueantes(lineas) -> list[str]:
    errs = []
    if not lineas:
        errs.append("Agrega al menos un desplazamiento.")
    for i, l in enumerate(lineas, 1):
        faltan = [n for n, v in (("motivo", l.motivo), ("origen", l.origen), ("destino", l.destino)) if not (v or "").strip()]
        if faltan:
            errs.append(f"Fila {i}: falta {', '.join(faltan)} (indica desplazamientos y direcciones).")
        if l.monto is None or Decimal(l.monto) <= 0:
            errs.append(f"Fila {i}: indica el importe del viaje.")
    return errs


def advertencias(lineas, tope: Decimal, tiene_firma: bool) -> list[str]:
    avisos = []
    for i, l in enumerate(lineas, 1):
        if (l.motivo or "").strip() and motivo_generico(l.motivo):
            avisos.append(f"Fila {i}: el motivo \"{l.motivo.strip()}\" es muy genérico; detalla la tarea realizada.")
    for dia, total in sorted(totales_por_dia(lineas).items()):
        if total > tope:
            avisos.append(
                f"{dia:%d-%m-%Y}: total del día S/ {total:,.2f} supera el tope diario de S/ {tope:,.2f}."
            )
    if not tiene_firma:
        avisos.append("No tienes firma registrada: súbela en \"Mi perfil\" para poder descargar la planilla.")
    return avisos

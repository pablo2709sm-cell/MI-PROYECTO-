"""N° de planilla: DNI - número de 6 dígitos (42014716-000001).

El número es una secuencia propia de cada DNI, nunca se reutiliza (aunque se elimine una planilla).
"""
from __future__ import annotations

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from .models import Contador, Planilla

_GLOBAL = 0  # la tabla de contadores admite un año; la secuencia actual es única por DNI


def formato(dni: str, numero: int) -> str:
    return f"{dni}-{numero:06d}"


def ultimo(db: Session, dni: str) -> int:
    c = db.get(Contador, (dni, _GLOBAL))
    return max(c.ultimo if c else 0, max_usado(db, dni))


def max_usado(db: Session, dni: str) -> int:
    return db.scalar(select(func.coalesce(func.max(Planilla.correlativo), 0)).where(Planilla.dni == dni))


def _insert_si_no_existe(db: Session, dni: str, valor: int):
    if db.bind.dialect.name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    else:
        from sqlalchemy.dialects.sqlite import insert
    db.execute(insert(Contador).values(dni=dni, anio=_GLOBAL, ultimo=valor).on_conflict_do_nothing())


def reservar(db: Session, dni: str) -> int:
    """Reserva el siguiente número. El UPDATE bloquea el contador hasta el commit, así dos
    planillas guardadas a la vez nunca reciben el mismo número."""
    _insert_si_no_existe(db, dni, max_usado(db, dni))
    db.execute(update(Contador).where(Contador.dni == dni, Contador.anio == _GLOBAL)
               .values(ultimo=Contador.ultimo + 1))
    return db.scalar(select(Contador.ultimo).where(Contador.dni == dni, Contador.anio == _GLOBAL))


def fijar_siguiente(db: Session, dni: str, siguiente: int, puede_bajar: bool) -> None:
    usado = max_usado(db, dni)
    c = db.get(Contador, (dni, _GLOBAL))
    actual = c.ultimo if c else 0
    nuevo = siguiente - 1
    if nuevo < usado:
        raise ValueError(f"El siguiente número debe ser mayor a {usado:06d} (ya usado).")
    if not puede_bajar and nuevo < actual:
        raise ValueError("Solo puedes aumentar el correlativo.")
    if c:
        c.ultimo = nuevo
    else:
        db.add(Contador(dni=dni, anio=_GLOBAL, ultimo=nuevo))

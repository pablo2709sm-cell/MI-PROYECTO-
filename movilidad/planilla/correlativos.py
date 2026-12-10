"""Código de planilla: TIPO PLANILLA + DNI - últimos 2 dígitos del año - número (ADM42014716-26-0001).

El número es una secuencia propia de cada DNI dentro de cada año, nunca se reutiliza
(aunque se elimine una planilla) y se reinicia en 0001 cada año.
"""
from __future__ import annotations

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from .models import Contador, Planilla


def formato(tipo: str, dni: str, anio: int, numero: int) -> str:
    return f"{tipo.upper()}{dni}-{anio % 100:02d}-{numero:04d}"


def ultimo(db: Session, dni: str, anio: int) -> int:
    c = db.get(Contador, (dni, anio))
    return c.ultimo if c else 0


def max_usado(db: Session, dni: str, anio: int) -> int:
    return db.scalar(select(func.coalesce(func.max(Planilla.correlativo), 0))
                     .where(Planilla.dni == dni, Planilla.anio == anio))


def _insert_si_no_existe(db: Session, dni: str, anio: int, valor: int):
    if db.bind.dialect.name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    else:
        from sqlalchemy.dialects.sqlite import insert
    db.execute(insert(Contador).values(dni=dni, anio=anio, ultimo=valor).on_conflict_do_nothing())


def reservar(db: Session, dni: str, anio: int) -> int:
    """Reserva el siguiente número. El UPDATE bloquea el contador hasta el commit, así dos
    planillas guardadas a la vez nunca reciben el mismo número."""
    _insert_si_no_existe(db, dni, anio, max_usado(db, dni, anio))
    db.execute(update(Contador).where(Contador.dni == dni, Contador.anio == anio)
               .values(ultimo=Contador.ultimo + 1))
    return db.scalar(select(Contador.ultimo).where(Contador.dni == dni, Contador.anio == anio))


def fijar_siguiente(db: Session, dni: str, anio: int, siguiente: int, puede_bajar: bool) -> None:
    usado = max_usado(db, dni, anio)
    actual = ultimo(db, dni, anio)
    nuevo = siguiente - 1
    if nuevo < usado:
        raise ValueError(f"El siguiente número debe ser mayor a {usado:04d} (ya usado en {anio}).")
    if not puede_bajar and nuevo < actual:
        raise ValueError("Solo puedes aumentar el correlativo; para bajarlo pide ayuda a RRHH.")
    c = db.get(Contador, (dni, anio))
    if c:
        c.ultimo = nuevo
    else:
        db.add(Contador(dni=dni, anio=anio, ultimo=nuevo))

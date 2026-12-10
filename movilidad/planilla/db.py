from __future__ import annotations

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import settings


class Base(DeclarativeBase):
    pass


_es_sqlite = settings.database_url.startswith("sqlite")
engine = create_engine(
    settings.database_url,
    connect_args={"check_same_thread": False, "timeout": 30} if _es_sqlite else {},
)

if _es_sqlite:
    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(conn, _):
        cur = conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.close()

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    from . import models  # noqa: F401  (registra los modelos)

    _verificar_version()
    Base.metadata.create_all(engine)
    models.sembrar_datos_iniciales()


class BaseDeDatosAntigua(RuntimeError):
    pass


def _verificar_version() -> None:
    """La versión 1 (correlativo 0001 por usuario) usa otra estructura de planillas."""
    from sqlalchemy import inspect

    insp = inspect(engine)
    if insp.has_table("planillas") and "codigo" not in {c["name"] for c in insp.get_columns("planillas")}:
        raise BaseDeDatosAntigua(
            "La base de datos es de la versión anterior (correlativo 0001). Mueve o renombra el archivo "
            f"{settings.data_dir / 'movilidad.db'} y vuelve a iniciar: se creará una base nueva."
        )

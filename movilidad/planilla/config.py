"""Configuración leída desde variables de entorno / archivo .env."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


def _si(name: str, default: str) -> bool:
    return (os.getenv(name) or default).strip().lower() in {"si", "sí", "s", "true", "1", "yes"}


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name) or default)
    except ValueError:
        return default


@dataclass
class Settings:
    data_dir: Path
    database_url: str
    registro_abierto: bool
    sesion_horas: int
    cookie_segura: bool
    # Modo individual: una sola persona usa el programa en su PC, sin inicio de sesión.
    modo_individual: bool


def load_settings() -> Settings:
    data_dir = Path(os.getenv("DATA_DIR") or "./data").expanduser().resolve()
    data_dir.mkdir(parents=True, exist_ok=True)
    return Settings(
        data_dir=data_dir,
        database_url=os.getenv("DATABASE_URL") or f"sqlite:///{data_dir / 'movilidad.db'}",
        registro_abierto=_si("REGISTRO_ABIERTO", "si"),
        sesion_horas=max(1, _int("SESION_HORAS", 12)),
        cookie_segura=_si("COOKIE_SEGURA", "no"),
        modo_individual=(os.getenv("MODO") or "multiusuario").strip().lower() == "individual",
    )


settings = load_settings()

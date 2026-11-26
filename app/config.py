"""Configuración leída desde variables de entorno / archivo .env."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


@dataclass
class Settings:
    source_mode: str
    local_folder: Path
    onedrive_folder: str
    ms_client_id: str
    ms_tenant: str
    mi_ruc: str
    sync_interval_minutes: int
    dias_credito_defecto: int
    data_dir: Path
    database_url: str

    @property
    def files_dir(self) -> Path:
        return self.data_dir / "archivos"

    @property
    def token_cache_path(self) -> Path:
        return self.data_dir / "msal_token_cache.json"


def load_settings() -> Settings:
    data_dir = Path(os.getenv("DATA_DIR") or "./data").expanduser().resolve()
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "archivos").mkdir(exist_ok=True)
    db_url = os.getenv("DATABASE_URL") or f"sqlite:///{data_dir / 'facturas.db'}"
    return Settings(
        source_mode=(os.getenv("SOURCE_MODE") or "local").strip().lower(),
        local_folder=Path(os.getenv("LOCAL_FOLDER") or "./data/ejemplo_facturas").expanduser(),
        onedrive_folder=(os.getenv("ONEDRIVE_FOLDER") or "Facturas Repositorio").strip("/"),
        ms_client_id=os.getenv("MS_CLIENT_ID") or "",
        ms_tenant=os.getenv("MS_TENANT") or "common",
        mi_ruc=(os.getenv("MI_RUC") or "").strip(),
        sync_interval_minutes=_int("SYNC_INTERVAL_MINUTES", 15),
        dias_credito_defecto=_int("DIAS_CREDITO_DEFECTO", 30),
        data_dir=data_dir,
        database_url=db_url,
    )


settings = load_settings()

import os
import sys
import tempfile
from pathlib import Path

# Configuración aislada antes de importar la app
_tmp = tempfile.mkdtemp(prefix="facturas-test-")
os.environ.update({
    "DATA_DIR": _tmp,
    "DATABASE_URL": "",
    "SOURCE_MODE": "local",
    "LOCAL_FOLDER": str(Path(_tmp) / "onedrive"),
    "SYNC_INTERVAL_MINUTES": "0",
    "MI_RUC": "20123456789",
})
(Path(_tmp) / "onedrive").mkdir()
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402


@pytest.fixture()
def folder():
    from app.config import settings
    from app.db import Base, engine

    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    for p in sorted(settings.local_folder.rglob("*"), reverse=True):
        p.unlink() if p.is_file() else p.rmdir()
    return settings.local_folder


@pytest.fixture()
def client(folder):
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        yield c

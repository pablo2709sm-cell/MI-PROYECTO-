import os
import sys
import tempfile
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix="movilidad-test-")
os.environ.update({"DATA_DIR": _tmp, "DATABASE_URL": "", "REGISTRO_ABIERTO": "si", "COOKIE_SEGURA": "no"})
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402


@pytest.fixture()
def app_limpia():
    from planilla.db import Base, engine, init_db
    from planilla.seguridad import _fallos

    Base.metadata.drop_all(engine)
    init_db()
    _fallos.clear()
    from planilla.main import app
    return app


def _cliente(app):
    from fastapi.testclient import TestClient

    c = TestClient(app)
    c.headers.update({"X-Mov": "1"})
    return c


@pytest.fixture()
def nuevo_cliente(app_limpia):
    clientes = []

    def fabrica():
        c = _cliente(app_limpia)
        c.__enter__()
        clientes.append(c)
        return c

    yield fabrica
    for c in clientes:
        c.__exit__(None, None, None)


@pytest.fixture()
def firma_png():
    import io

    from PIL import Image, ImageDraw

    img = Image.new("RGB", (400, 150), "white")
    d = ImageDraw.Draw(img)
    d.line([(20, 120), (120, 20), (200, 110), (300, 30), (380, 100)], fill="black", width=6)
    buf = io.BytesIO()
    img.save(buf, "JPEG")
    return buf.getvalue()

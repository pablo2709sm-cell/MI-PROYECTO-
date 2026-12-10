"""Contraseñas (scrypt), sesiones por cookie y control de intentos de ingreso."""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time
from datetime import datetime, timedelta

from fastapi import Depends, HTTPException, Request
from sqlalchemy import delete
from sqlalchemy.orm import Session

from .config import settings
from .db import get_db
from .models import Sesion, Usuario

COOKIE = "mov_sesion"
_N, _R, _P = 2**14, 8, 1


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return "scrypt${}${}${}${}${}".format(
        _N, _R, _P, base64.b64encode(salt).decode(), base64.b64encode(dk).decode()
    )


def verificar_password(password: str, guardado: str) -> bool:
    try:
        _, n, r, p, salt, dk = guardado.split("$")
        calc = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt),
                              n=int(n), r=int(r), p=int(p), dklen=32)
        return hmac.compare_digest(calc, base64.b64decode(dk))
    except (ValueError, TypeError):
        return False


def _h(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def crear_sesion(db: Session, usuario: Usuario) -> str:
    token = secrets.token_urlsafe(32)
    db.execute(delete(Sesion).where(Sesion.expira < datetime.now()))
    db.add(Sesion(token_hash=_h(token), usuario_id=usuario.id,
                  expira=datetime.now() + timedelta(hours=settings.sesion_horas)))
    db.commit()
    return token


def cerrar_sesion(db: Session, token: str | None) -> None:
    if token:
        db.execute(delete(Sesion).where(Sesion.token_hash == _h(token)))
        db.commit()


def cerrar_sesiones_usuario(db: Session, usuario_id: int) -> None:
    db.execute(delete(Sesion).where(Sesion.usuario_id == usuario_id))


USUARIO_LOCAL = "local"


def usuario_local(db: Session) -> Usuario:
    """En modo individual existe un único usuario, sin contraseña de acceso."""
    from sqlalchemy import select

    u = db.scalar(select(Usuario).where(Usuario.usuario == USUARIO_LOCAL))
    if not u:
        u = Usuario(usuario=USUARIO_LOCAL, password_hash=hash_password(secrets.token_urlsafe(24)),
                    nombres="", es_admin=True)
        db.add(u)
        db.commit()
    return u


def usuario_actual(request: Request, db: Session = Depends(get_db)) -> Usuario:
    if settings.modo_individual:
        return usuario_local(db)
    token = request.cookies.get(COOKIE)
    if token:
        s = db.get(Sesion, _h(token))
        if s and s.expira > datetime.now():
            u = db.get(Usuario, s.usuario_id)
            if u and u.activo:
                return u
    raise HTTPException(401, "Debes iniciar sesión")


def solo_admin(u: Usuario = Depends(usuario_actual)) -> Usuario:
    if not u.es_admin:
        raise HTTPException(403, "Solo para administradores (RRHH)")
    return u


# --- Bloqueo simple tras varios intentos fallidos (en memoria) ---
_fallos: dict[str, list[float]] = {}
MAX_FALLOS, VENTANA = 5, 300


def bloqueado(usuario: str) -> bool:
    ahora = time.time()
    lista = [t for t in _fallos.get(usuario, []) if ahora - t < VENTANA]
    _fallos[usuario] = lista
    return len(lista) >= MAX_FALLOS


def registrar_fallo(usuario: str) -> None:
    _fallos.setdefault(usuario, []).append(time.time())


def limpiar_fallos(usuario: str) -> None:
    _fallos.pop(usuario, None)

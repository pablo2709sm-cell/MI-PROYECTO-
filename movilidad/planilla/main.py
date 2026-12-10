"""API y servidor de la interfaz de la plataforma de planillas de movilidad."""
from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from fastapi import Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from . import calculos, correlativos, empleados, exportar, imagenes
from .config import settings
from .db import get_db, init_db
from .models import Empleado, Empresa, Linea, Planilla, Usuario, guardar_ajuste, leer_ajuste
from .seguridad import (
    COOKIE, bloqueado, cerrar_sesion, cerrar_sesiones_usuario, crear_sesion, hash_password,
    limpiar_fallos, registrar_fallo, solo_admin, usuario_actual, verificar_password,
)

STATIC = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(_app):
    init_db()
    yield


app = FastAPI(title="Planillas de Movilidad", lifespan=lifespan)


@app.middleware("http")
async def proteccion_csrf(request: Request, call_next):
    """Las peticiones que modifican datos deben venir de la propia interfaz (cabecera X-Mov)."""
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.url.path.startswith("/api/"):
        if request.headers.get("x-mov") != "1":
            return JSONResponse({"detail": "Petición no permitida"}, status_code=403)
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    if request.url.path.startswith("/static/"):
        resp.headers["Cache-Control"] = "no-cache"
    return resp


# ------------------------------------------------------------------ utilidades
def _tope(db: Session) -> Decimal:
    try:
        return Decimal(leer_ajuste(db, "tope_diario", "45.00"))
    except InvalidOperation:
        return Decimal("45.00")


def _png(data: bytes, nombre: str = "imagen.png") -> Response:
    return Response(data, media_type="image/png", headers={"Cache-Control": "no-store"})


def _descarga(data: bytes, nombre: str, media: str) -> Response:
    return Response(data, media_type=media, headers={"Content-Disposition": f'attachment; filename="{nombre}"'})


def _usuario_dict(u: Usuario, db: Session) -> dict:
    anio = date.today().year
    sig = correlativos.ultimo(db, u.dni, anio) + 1 if u.dni else 1
    return {
        "id": u.id, "usuario": u.usuario, "nombres": u.nombres, "dni": u.dni, "ceco": u.ceco,
        "ceco_desc": u.ceco_desc, "tipo_planilla": u.tipo_planilla, "cargo": u.cargo,
        "empresa_id": u.empresa_id, "es_admin": u.es_admin, "activo": u.activo,
        "tiene_firma": u.firma is not None, "anio": anio, "siguiente_correlativo": sig,
        "siguiente_codigo": correlativos.formato(u.tipo_planilla, u.dni, anio, sig)
        if u.dni and u.tipo_planilla else None,
    }


def _empresa_dict(e: Empresa) -> dict:
    return {"id": e.id, "razon_social": e.razon_social, "ruc": e.ruc, "activa": e.activa, "tiene_logo": e.logo is not None}


def _planilla_resumen(p: Planilla) -> dict:
    fechas = [l.fecha for l in p.lineas]
    return {
        "id": p.id, "codigo": p.codigo, "correlativo": p.correlativo, "anio": p.anio,
        "usuario_id": p.usuario_id, "usuario": p.usuario.usuario, "nombres": p.nombres, "dni": p.dni,
        "tipo_planilla": p.tipo_planilla, "cargo": p.cargo,
        "empresa_id": p.empresa_id, "empresa": p.empresa.razon_social, "ceco": p.ceco, "ceco_desc": p.ceco_desc,
        "fecha_emision": p.fecha_emision.isoformat(), "total": float(p.total),
        "desde": min(fechas).isoformat() if fechas else None, "hasta": max(fechas).isoformat() if fechas else None,
        "lineas_count": len(p.lineas), "tiene_firma": p.usuario.firma is not None,
    }


def _planilla_dict(p: Planilla, db: Session) -> dict:
    d = _planilla_resumen(p)
    d["tope_diario"] = float(p.tope_diario)
    d["lineas"] = [
        {"fecha": l.fecha.isoformat(), "motivo": l.motivo, "origen": l.origen, "destino": l.destino,
         "monto": float(l.monto), "total_dia": None if t is None else float(t)}
        for l, t in calculos.con_total_dia(p.lineas)
    ]
    d["advertencias"] = calculos.advertencias(p.lineas, Decimal(p.tope_diario), p.usuario.firma is not None)
    return d


def _cargar_planilla(db: Session, pid: int, u: Usuario, editar: bool = False) -> Planilla:
    p = db.scalar(select(Planilla).where(Planilla.id == pid)
                  .options(selectinload(Planilla.lineas), selectinload(Planilla.usuario), selectinload(Planilla.empresa)))
    if not p or (p.usuario_id != u.id and (editar or not u.es_admin)):
        raise HTTPException(404, "Planilla no encontrada")
    return p


# ------------------------------------------------------------------ autenticación
class Credenciales(BaseModel):
    usuario: str = Field(min_length=1, max_length=60)
    password: str = Field(min_length=1, max_length=200)


class Registro(Credenciales):
    dni: str = Field(min_length=1, max_length=15)
    nombres: str = Field(default="", max_length=200)


def _validar_password(pw: str) -> None:
    if len(pw) < 8:
        raise HTTPException(400, "La contraseña debe tener al menos 8 caracteres.")


def _normalizar_usuario(u: str) -> str:
    u = u.strip().lower()
    if not u or any(c.isspace() for c in u):
        raise HTTPException(400, "El usuario no puede tener espacios.")
    return u


def _validar_dni(dni: str) -> str:
    dni = empleados.normalizar_dni(dni)
    if not (dni.isalnum() and 8 <= len(dni) <= 12):
        raise HTTPException(400, "El DNI debe tener 8 dígitos (carné de extranjería: hasta 12 caracteres).")
    return dni


def _validar_tipo(tipo: str) -> str:
    tipo = (tipo or "").strip().upper()
    if not (tipo.isalpha() and 2 <= len(tipo) <= 5):
        raise HTTPException(400, "El tipo de planilla debe tener de 2 a 5 letras (ej. ADM, VEN).")
    return tipo


def _set_cookie(resp: Response, token: str) -> None:
    resp.set_cookie(COOKIE, token, httponly=True, samesite="lax", secure=settings.cookie_segura,
                    max_age=settings.sesion_horas * 3600, path="/")


def _autocompletar(db: Session, u: Usuario) -> None:
    """Completa los datos del usuario desde la base de trabajadores (solo campos vacíos)."""
    datos = empleados.buscar(db, u.dni) if u.dni else None
    if not datos:
        return
    for campo in ("nombres", "tipo_planilla", "ceco", "ceco_desc", "cargo"):
        if not getattr(u, campo):
            setattr(u, campo, datos[campo])
    if datos["empresa_id"]:
        u.empresa_id = datos["empresa_id"]


@app.get("/api/estado")
def estado(db: Session = Depends(get_db)):
    hay = db.scalar(select(func.count()).select_from(Usuario)) > 0
    return {"hay_usuarios": hay, "registro_abierto": settings.registro_abierto or not hay}


@app.post("/api/registro")
def registro(datos: Registro, response: Response, db: Session = Depends(get_db)):
    hay = db.scalar(select(func.count()).select_from(Usuario)) > 0
    if hay and not settings.registro_abierto:
        raise HTTPException(403, "El registro está cerrado. Pide tu cuenta al administrador (RRHH).")
    nombre = _normalizar_usuario(datos.usuario)
    _validar_password(datos.password)
    dni = _validar_dni(datos.dni)
    if db.scalar(select(Usuario).where(Usuario.usuario == nombre)):
        raise HTTPException(409, "Ese usuario ya existe.")
    empresa = db.scalar(select(Empresa).where(Empresa.activa).order_by(Empresa.id))
    u = Usuario(usuario=nombre, password_hash=hash_password(datos.password), nombres=datos.nombres.strip().upper(),
                dni=dni, es_admin=not hay, empresa_id=empresa.id if empresa else None)
    _autocompletar(db, u)
    if len(u.nombres) < 3:
        raise HTTPException(400, "Tu DNI no está en la base de trabajadores: ingresa tus apellidos y nombres.")
    db.add(u)
    db.commit()
    _set_cookie(response, crear_sesion(db, u))
    return _usuario_dict(u, db)


@app.post("/api/login")
def login(datos: Credenciales, response: Response, db: Session = Depends(get_db)):
    nombre = datos.usuario.strip().lower()
    if bloqueado(nombre):
        raise HTTPException(429, "Demasiados intentos. Espera 5 minutos e inténtalo de nuevo.")
    u = db.scalar(select(Usuario).where(Usuario.usuario == nombre))
    if not u or not verificar_password(datos.password, u.password_hash):
        registrar_fallo(nombre)
        raise HTTPException(401, "Usuario o contraseña incorrectos.")
    if not u.activo:
        raise HTTPException(403, "Tu cuenta está desactivada. Consulta con RRHH.")
    limpiar_fallos(nombre)
    _set_cookie(response, crear_sesion(db, u))
    return _usuario_dict(u, db)


@app.post("/api/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    cerrar_sesion(db, request.cookies.get(COOKIE))
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


# ------------------------------------------------------------------ perfil
class PerfilIn(BaseModel):
    nombres: str | None = Field(default=None, max_length=200)
    dni: str | None = Field(default=None, max_length=15)
    tipo_planilla: str | None = Field(default=None, max_length=5)
    cargo: str | None = Field(default=None, max_length=200)
    ceco: str | None = Field(default=None, max_length=30)
    ceco_desc: str | None = Field(default=None, max_length=200)
    empresa_id: int | None = None
    siguiente_correlativo: int | None = Field(default=None, ge=1, le=9999)


class CambioPassword(BaseModel):
    actual: str
    nueva: str


def _aplicar_perfil(db: Session, u: Usuario, datos: PerfilIn, por_admin: bool) -> None:
    if datos.nombres is not None:
        if len(datos.nombres.strip()) < 3:
            raise HTTPException(400, "Ingresa los apellidos y nombres.")
        u.nombres = " ".join(datos.nombres.split()).upper()
    cambio_dni = datos.dni is not None and empleados.normalizar_dni(datos.dni) != u.dni
    if cambio_dni:
        u.dni = _validar_dni(datos.dni)
    if datos.tipo_planilla is not None:
        u.tipo_planilla = _validar_tipo(datos.tipo_planilla) if datos.tipo_planilla.strip() else ""
    for campo in ("cargo", "ceco", "ceco_desc"):
        v = getattr(datos, campo)
        if v is not None:
            setattr(u, campo, " ".join(v.split()).upper())
    if datos.empresa_id is not None:
        if not db.get(Empresa, datos.empresa_id):
            raise HTTPException(400, "Empresa no válida.")
        u.empresa_id = datos.empresa_id
    if datos.siguiente_correlativo is not None and u.dni and not cambio_dni:
        anio = date.today().year
        if datos.siguiente_correlativo != correlativos.ultimo(db, u.dni, anio) + 1:
            try:
                correlativos.fijar_siguiente(db, u.dni, anio, datos.siguiente_correlativo, puede_bajar=por_admin)
            except ValueError as e:
                raise HTTPException(400, str(e)) from None


@app.get("/api/yo")
def yo(u: Usuario = Depends(usuario_actual), db: Session = Depends(get_db)):
    return _usuario_dict(u, db)


@app.patch("/api/yo")
def editar_yo(datos: PerfilIn, u: Usuario = Depends(usuario_actual), db: Session = Depends(get_db)):
    _aplicar_perfil(db, u, datos, por_admin=u.es_admin)
    db.commit()
    return _usuario_dict(u, db)


@app.post("/api/yo/password")
def cambiar_password(datos: CambioPassword, u: Usuario = Depends(usuario_actual), db: Session = Depends(get_db)):
    if not verificar_password(datos.actual, u.password_hash):
        raise HTTPException(400, "La contraseña actual no es correcta.")
    _validar_password(datos.nueva)
    u.password_hash = hash_password(datos.nueva)
    db.commit()
    return {"ok": True}


@app.put("/api/yo/firma")
async def subir_firma(archivo: UploadFile = File(...), quitar_fondo: bool = True,
                      u: Usuario = Depends(usuario_actual), db: Session = Depends(get_db)):
    try:
        u.firma = imagenes.procesar_firma(await archivo.read(), quitar_fondo)
    except imagenes.ImagenInvalida as e:
        raise HTTPException(400, str(e)) from None
    db.commit()
    return _usuario_dict(u, db)


@app.delete("/api/yo/firma")
def borrar_firma(u: Usuario = Depends(usuario_actual), db: Session = Depends(get_db)):
    u.firma = None
    db.commit()
    return _usuario_dict(u, db)


@app.get("/api/yo/firma")
def ver_firma(u: Usuario = Depends(usuario_actual)):
    if not u.firma:
        raise HTTPException(404, "Sin firma")
    return _png(u.firma)


# ------------------------------------------------------------------ consultas
@app.get("/api/empleados/{dni}")
def buscar_empleado(dni: str, _u: Usuario = Depends(usuario_actual), db: Session = Depends(get_db)):
    """Datos del trabajador según la base de RRHH, para autocompletar."""
    datos = empleados.buscar(db, dni)
    if not datos:
        raise HTTPException(404, "El DNI no está en la base de trabajadores. Ingresa los datos manualmente.")
    return datos


@app.get("/api/correlativo")
def siguiente_codigo(dni: str, tipo: str = "", anio: int | None = None,
                     _u: Usuario = Depends(usuario_actual), db: Session = Depends(get_db)):
    dni = empleados.normalizar_dni(dni)
    anio = anio or date.today().year
    n = correlativos.ultimo(db, dni, anio) + 1
    n = max(n, correlativos.max_usado(db, dni, anio) + 1)
    return {"numero": n, "codigo": correlativos.formato(tipo.strip().upper(), dni, anio, n) if dni and tipo.strip() else None}


@app.get("/api/empresas")
def listar_empresas(u: Usuario = Depends(usuario_actual), db: Session = Depends(get_db)):
    q = select(Empresa).order_by(Empresa.razon_social)
    if not u.es_admin:
        q = q.where(Empresa.activa)
    return [_empresa_dict(e) for e in db.scalars(q)]


@app.get("/api/empresas/{eid}/logo")
def logo_empresa(eid: int, _u: Usuario = Depends(usuario_actual), db: Session = Depends(get_db)):
    e = db.get(Empresa, eid)
    if not e or not e.logo:
        raise HTTPException(404, "Sin logo")
    return _png(e.logo)


@app.get("/api/ajustes")
def ver_ajustes(_u: Usuario = Depends(usuario_actual), db: Session = Depends(get_db)):
    return {"tope_diario": float(_tope(db))}


# ------------------------------------------------------------------ planillas
class LineaIn(BaseModel):
    fecha: date
    motivo: str = Field(default="", max_length=500)
    origen: str = Field(default="", max_length=500)
    destino: str = Field(default="", max_length=500)
    monto: Decimal = Field(default=Decimal("0"), ge=0, le=Decimal("99999"), decimal_places=2)


class PlanillaIn(BaseModel):
    dni: str = Field(max_length=15)
    nombres: str = Field(default="", max_length=200)
    tipo_planilla: str = Field(default="", max_length=5)
    cargo: str = Field(default="", max_length=200)
    empresa_id: int
    ceco: str = Field(default="", max_length=30)
    ceco_desc: str = Field(default="", max_length=200)
    fecha_emision: date
    lineas: list[LineaIn] = Field(max_length=500)


def _validar_entrada(db: Session, u: Usuario, datos: PlanillaIn) -> list[calculos.LineaDatos]:
    errs = []
    try:
        datos.dni = _validar_dni(datos.dni)
    except HTTPException as e:
        errs.append(e.detail)
    try:
        datos.tipo_planilla = _validar_tipo(datos.tipo_planilla)
    except HTTPException as e:
        errs.append(e.detail)
    datos.nombres = " ".join(datos.nombres.split()).upper()
    if len(datos.nombres) < 3:
        errs.append("Ingresa los apellidos y nombres del trabajador.")
    e = db.get(Empresa, datos.empresa_id)
    if not e or (not e.activa and not u.es_admin):
        errs.append("Selecciona una empresa válida.")
    if not datos.ceco.strip():
        errs.append("Indica el CECO (centro de costo).")
    lineas = [calculos.LineaDatos(fecha=l.fecha, motivo=" ".join(l.motivo.split()), origen=" ".join(l.origen.split()),
                                  destino=" ".join(l.destino.split()), monto=l.monto, orden=i)
              for i, l in enumerate(datos.lineas)]
    errs += calculos.errores_bloqueantes(lineas)
    if errs:
        raise HTTPException(400, " ".join(errs))
    return lineas


def _llenar(p: Planilla, datos: PlanillaIn, lineas: list[calculos.LineaDatos]) -> None:
    p.empresa_id = datos.empresa_id
    p.ceco = datos.ceco.strip().upper()
    p.ceco_desc = " ".join(datos.ceco_desc.split()).upper()
    p.cargo = " ".join(datos.cargo.split()).upper()
    p.nombres = datos.nombres
    p.fecha_emision = datos.fecha_emision
    p.lineas = [Linea(fecha=l.fecha, motivo=l.motivo, origen=l.origen, destino=l.destino, monto=l.monto, orden=l.orden)
                for l in lineas]
    p.total = sum((l.monto for l in lineas), Decimal("0"))


@app.get("/api/planillas")
def mis_planillas(u: Usuario = Depends(usuario_actual), db: Session = Depends(get_db)):
    q = (select(Planilla).where(Planilla.usuario_id == u.id)
         .order_by(Planilla.fecha_emision.desc(), Planilla.id.desc())
         .options(selectinload(Planilla.lineas), selectinload(Planilla.usuario), selectinload(Planilla.empresa)))
    return [_planilla_resumen(p) for p in db.scalars(q)]


@app.post("/api/planillas", status_code=201)
def crear_planilla(datos: PlanillaIn, u: Usuario = Depends(usuario_actual), db: Session = Depends(get_db)):
    lineas = _validar_entrada(db, u, datos)
    anio = datos.fecha_emision.year
    numero = correlativos.reservar(db, datos.dni, anio)
    p = Planilla(usuario_id=u.id, dni=datos.dni, anio=anio, correlativo=numero, tipo_planilla=datos.tipo_planilla,
                 codigo=correlativos.formato(datos.tipo_planilla, datos.dni, anio, numero), tope_diario=_tope(db))
    _llenar(p, datos, lineas)
    db.add(p)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "No se pudo asignar el correlativo, inténtalo de nuevo.") from None
    return _planilla_dict(_cargar_planilla(db, p.id, u), db)


@app.get("/api/planillas/{pid}")
def ver_planilla(pid: int, u: Usuario = Depends(usuario_actual), db: Session = Depends(get_db)):
    return _planilla_dict(_cargar_planilla(db, pid, u), db)


@app.put("/api/planillas/{pid}")
def editar_planilla(pid: int, datos: PlanillaIn, u: Usuario = Depends(usuario_actual), db: Session = Depends(get_db)):
    p = _cargar_planilla(db, pid, u, editar=True)
    lineas = _validar_entrada(db, u, datos)
    if datos.dni != p.dni or datos.tipo_planilla != p.tipo_planilla or datos.fecha_emision.year != p.anio:
        raise HTTPException(400, f"El DNI, el tipo de planilla y el año de emisión forman el código {p.codigo} "
                                 "y no se pueden cambiar. Si son incorrectos, elimina la planilla y crea una nueva.")
    _llenar(p, datos, lineas)
    db.commit()
    db.expire_all()
    return _planilla_dict(_cargar_planilla(db, pid, u), db)


@app.delete("/api/planillas/{pid}")
def borrar_planilla(pid: int, u: Usuario = Depends(usuario_actual), db: Session = Depends(get_db)):
    p = _cargar_planilla(db, pid, u, editar=True)
    codigo = p.codigo
    db.delete(p)
    db.commit()
    return {"ok": True, "nota": f"El código {codigo} no se volverá a usar."}


def _firma_para(p: Planilla) -> bytes:
    if not p.usuario.firma:
        raise HTTPException(400, "La planilla no se puede descargar sin firma: sube la firma en «Mi perfil».")
    return p.usuario.firma


@app.get("/api/planillas/{pid}/pdf")
def descargar_pdf(pid: int, u: Usuario = Depends(usuario_actual), db: Session = Depends(get_db)):
    p = _cargar_planilla(db, pid, u)
    return _descarga(exportar.generar_pdf(p, _firma_para(p)), exportar.nombre_archivo(p, "pdf"), "application/pdf")


@app.get("/api/planillas/{pid}/excel")
def descargar_excel(pid: int, u: Usuario = Depends(usuario_actual), db: Session = Depends(get_db)):
    p = _cargar_planilla(db, pid, u)
    return _descarga(exportar.generar_excel(p, _firma_para(p)), exportar.nombre_archivo(p, "xlsx"),
                     "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# ------------------------------------------------------------------ administración (RRHH)
def _filtro_admin(usuario_id: int | None, empresa_id: int | None, ceco: str | None, tipo: str | None,
                  desde: date | None, hasta: date | None, q: str | None):
    stmt = (select(Planilla).join(Usuario, Planilla.usuario_id == Usuario.id)
            .options(selectinload(Planilla.lineas), selectinload(Planilla.usuario), selectinload(Planilla.empresa))
            .order_by(Planilla.fecha_emision.desc(), Planilla.id.desc()))
    if usuario_id:
        stmt = stmt.where(Planilla.usuario_id == usuario_id)
    if empresa_id:
        stmt = stmt.where(Planilla.empresa_id == empresa_id)
    if ceco:
        stmt = stmt.where(Planilla.ceco == ceco.strip())
    if tipo:
        stmt = stmt.where(Planilla.tipo_planilla == tipo.strip().upper())
    if desde:
        stmt = stmt.where(Planilla.fecha_emision >= desde)
    if hasta:
        stmt = stmt.where(Planilla.fecha_emision <= hasta)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(Planilla.nombres.ilike(like) | Planilla.dni.ilike(like) | Usuario.usuario.ilike(like)
                          | Planilla.codigo.ilike(like))
    return stmt


@app.get("/api/admin/planillas")
def admin_planillas(usuario_id: int | None = None, empresa_id: int | None = None, ceco: str | None = None,
                    tipo: str | None = None, desde: date | None = None, hasta: date | None = None,
                    q: str | None = None, _a: Usuario = Depends(solo_admin), db: Session = Depends(get_db)):
    lista = list(db.scalars(_filtro_admin(usuario_id, empresa_id, ceco, tipo, desde, hasta, q)))
    return {"planillas": [_planilla_resumen(p) for p in lista],
            "total": float(sum((Decimal(p.total) for p in lista), Decimal("0")))}


@app.get("/api/admin/consolidado.xlsx")
def admin_consolidado(usuario_id: int | None = None, empresa_id: int | None = None, ceco: str | None = None,
                      tipo: str | None = None, desde: date | None = None, hasta: date | None = None,
                      q: str | None = None, _a: Usuario = Depends(solo_admin), db: Session = Depends(get_db)):
    lista = list(db.scalars(_filtro_admin(usuario_id, empresa_id, ceco, tipo, desde, hasta, q)))
    return _descarga(exportar.generar_consolidado(lista), f"CONSOLIDADO_MOVILIDAD_{date.today():%Y%m%d}.xlsx",
                     "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# --- base de trabajadores
@app.get("/api/admin/empleados")
def admin_empleados(q: str = "", _a: Usuario = Depends(solo_admin), db: Session = Depends(get_db)):
    total = db.scalar(select(func.count()).select_from(Empleado))
    cesados = db.scalar(select(func.count()).select_from(Empleado).where(Empleado.fecha_cese.is_not(None)))
    res = []
    if q.strip():
        like = f"%{q.strip()}%"
        for e in db.scalars(select(Empleado).where(Empleado.dni.ilike(like) | Empleado.nombres.ilike(like))
                            .order_by(Empleado.nombres).limit(50)):
            res.append({"dni": e.dni, "nombres": e.nombres, "tipo_planilla": e.tipo_planilla, "empresa": e.empresa,
                        "ceco": e.ceco, "ceco_desc": e.ceco_desc, "cargo": e.cargo, "sede": e.sede,
                        "cesado": e.fecha_cese is not None})
    return {"total": total, "cesados": cesados, "actualizado": leer_ajuste(db, "empleados_actualizado"),
            "archivo": leer_ajuste(db, "empleados_archivo"), "resultados": res}


@app.post("/api/admin/empleados")
async def admin_importar_empleados(archivo: UploadFile = File(...), _a: Usuario = Depends(solo_admin),
                                   db: Session = Depends(get_db)):
    data = await archivo.read()
    if len(data) > 20 * 1024 * 1024:
        raise HTTPException(400, "El archivo supera 20 MB.")
    try:
        res = empleados.importar(db, data)
    except empleados.ArchivoInvalido as e:
        raise HTTPException(400, str(e)) from None
    guardar_ajuste(db, "empleados_actualizado", date.today().isoformat())
    guardar_ajuste(db, "empleados_archivo", (archivo.filename or "")[:200])
    db.commit()
    return res


# --- usuarios
class UsuarioAdminIn(PerfilIn):
    usuario: str | None = Field(default=None, max_length=60)
    password: str | None = Field(default=None, max_length=200)
    es_admin: bool | None = None
    activo: bool | None = None


@app.get("/api/admin/usuarios")
def admin_usuarios(_a: Usuario = Depends(solo_admin), db: Session = Depends(get_db)):
    conteo = dict(db.execute(select(Planilla.usuario_id, func.count()).group_by(Planilla.usuario_id)).all())
    res = []
    for u in db.scalars(select(Usuario).order_by(Usuario.nombres)):
        d = _usuario_dict(u, db)
        d["planillas"] = conteo.get(u.id, 0)
        res.append(d)
    return res


@app.post("/api/admin/usuarios", status_code=201)
def admin_crear_usuario(datos: UsuarioAdminIn, _a: Usuario = Depends(solo_admin), db: Session = Depends(get_db)):
    if not datos.usuario or not datos.password or not datos.dni:
        raise HTTPException(400, "Usuario, contraseña y DNI son obligatorios.")
    nombre = _normalizar_usuario(datos.usuario)
    _validar_password(datos.password)
    if db.scalar(select(Usuario).where(Usuario.usuario == nombre)):
        raise HTTPException(409, "Ese usuario ya existe.")
    u = Usuario(usuario=nombre, password_hash=hash_password(datos.password), es_admin=bool(datos.es_admin),
                dni=_validar_dni(datos.dni), nombres="")
    _autocompletar(db, u)
    if datos.nombres is not None and not datos.nombres.strip():
        datos.nombres = None
    db.add(u)
    db.flush()
    _aplicar_perfil(db, u, datos, por_admin=True)
    if len(u.nombres) < 3:
        raise HTTPException(400, "El DNI no está en la base: ingresa los apellidos y nombres.")
    if u.empresa_id is None:
        e = db.scalar(select(Empresa).where(Empresa.activa).order_by(Empresa.id))
        u.empresa_id = e.id if e else None
    db.commit()
    return _usuario_dict(u, db)


@app.patch("/api/admin/usuarios/{uid}")
def admin_editar_usuario(uid: int, datos: UsuarioAdminIn, a: Usuario = Depends(solo_admin),
                         db: Session = Depends(get_db)):
    u = db.get(Usuario, uid)
    if not u:
        raise HTTPException(404, "Usuario no encontrado")
    if uid == a.id and (datos.es_admin is False or datos.activo is False):
        raise HTTPException(400, "No puedes quitarte el rol de administrador ni desactivarte a ti mismo.")
    _aplicar_perfil(db, u, datos, por_admin=True)
    if datos.es_admin is not None:
        u.es_admin = datos.es_admin
    if datos.activo is not None:
        u.activo = datos.activo
        if not datos.activo:
            cerrar_sesiones_usuario(db, u.id)
    if datos.password:
        _validar_password(datos.password)
        u.password_hash = hash_password(datos.password)
        cerrar_sesiones_usuario(db, u.id)
    db.commit()
    return _usuario_dict(u, db)


class EmpresaIn(BaseModel):
    razon_social: str | None = Field(default=None, max_length=200)
    ruc: str | None = Field(default=None, max_length=11)
    activa: bool | None = None


def _aplicar_empresa(db: Session, e: Empresa, datos: EmpresaIn) -> None:
    if datos.razon_social is not None:
        if len(datos.razon_social.strip()) < 3:
            raise HTTPException(400, "Ingresa la razón social.")
        e.razon_social = datos.razon_social.strip().upper()
    if datos.ruc is not None:
        ruc = datos.ruc.strip()
        if not (ruc.isdigit() and len(ruc) == 11):
            raise HTTPException(400, "El RUC debe tener 11 dígitos.")
        otra = db.scalar(select(Empresa).where(Empresa.ruc == ruc))
        if otra and otra.id != e.id:
            raise HTTPException(409, "Ya existe una empresa con ese RUC.")
        e.ruc = ruc
    if datos.activa is not None:
        e.activa = datos.activa


@app.post("/api/admin/empresas", status_code=201)
def admin_crear_empresa(datos: EmpresaIn, _a: Usuario = Depends(solo_admin), db: Session = Depends(get_db)):
    if not datos.razon_social or not datos.ruc:
        raise HTTPException(400, "Razón social y RUC son obligatorios.")
    e = Empresa(razon_social="", ruc="", activa=True)
    _aplicar_empresa(db, e, datos)
    db.add(e)
    db.commit()
    return _empresa_dict(e)


@app.patch("/api/admin/empresas/{eid}")
def admin_editar_empresa(eid: int, datos: EmpresaIn, _a: Usuario = Depends(solo_admin), db: Session = Depends(get_db)):
    e = db.get(Empresa, eid)
    if not e:
        raise HTTPException(404, "Empresa no encontrada")
    _aplicar_empresa(db, e, datos)
    db.commit()
    return _empresa_dict(e)


@app.put("/api/admin/empresas/{eid}/logo")
async def admin_logo(eid: int, archivo: UploadFile = File(...), _a: Usuario = Depends(solo_admin),
                     db: Session = Depends(get_db)):
    e = db.get(Empresa, eid)
    if not e:
        raise HTTPException(404, "Empresa no encontrada")
    try:
        e.logo = imagenes.procesar_logo(await archivo.read())
    except imagenes.ImagenInvalida as ex:
        raise HTTPException(400, str(ex)) from None
    db.commit()
    return _empresa_dict(e)


@app.delete("/api/admin/empresas/{eid}/logo")
def admin_borrar_logo(eid: int, _a: Usuario = Depends(solo_admin), db: Session = Depends(get_db)):
    e = db.get(Empresa, eid)
    if not e:
        raise HTTPException(404, "Empresa no encontrada")
    e.logo = None
    db.commit()
    return _empresa_dict(e)


class AjustesIn(BaseModel):
    tope_diario: Decimal = Field(gt=0, le=Decimal("10000"), decimal_places=2)


@app.put("/api/admin/ajustes")
def admin_ajustes(datos: AjustesIn, _a: Usuario = Depends(solo_admin), db: Session = Depends(get_db)):
    guardar_ajuste(db, "tope_diario", f"{datos.tope_diario:.2f}")
    db.commit()
    return {"tope_diario": float(datos.tope_diario)}


# ------------------------------------------------------------------ interfaz
app.mount("/static", StaticFiles(directory=STATIC), name="static")


def _version_estaticos() -> str:
    """Cambia cada vez que se actualizan app.js o styles.css: obliga al navegador a usar la versión nueva."""
    return str(int(max((STATIC / f).stat().st_mtime for f in ("app.js", "styles.css"))))


@app.get("/", include_in_schema=False)
def index():
    v = _version_estaticos()
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    html = html.replace("/static/app.js", f"/static/app.js?v={v}").replace("/static/styles.css", f"/static/styles.css?v={v}")
    return Response(html, media_type="text/html", headers={"Cache-Control": "no-cache, no-store"})

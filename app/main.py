"""API y servidor web de la plataforma de facturas."""
from __future__ import annotations

import csv
import io
import logging
from collections import defaultdict
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from .config import settings
from .db import get_session, init_db
from .models import ESTADOS, Invoice, SourceFile, SyncRun
from .parsers import file_kind
from .sources import RemoteFile
from .sync import SyncScheduler, ingest, run_sync

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
STATIC = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    scheduler = SyncScheduler(settings.sync_interval_minutes)
    scheduler.start()
    yield
    scheduler.stop()


app = FastAPI(title="Gestión de Facturas", lifespan=lifespan)


# ------------------------------------------------------------------ esquemas
class FacturaUpdate(BaseModel):
    tipo: str | None = None
    serie: str | None = None
    numero: str | None = None
    fecha_emision: date | None = None
    fecha_vencimiento: date | None = None
    emisor_ruc: str | None = None
    emisor_nombre: str | None = None
    cliente_ruc: str | None = None
    cliente_nombre: str | None = None
    moneda: str | None = None
    subtotal: float | None = None
    igv: float | None = None
    total: float | None = None
    detraccion: float | None = None
    monto_neto: float | None = None
    orden_compra: str | None = None
    estado: str | None = None
    fecha_pago: date | None = None
    notas: str | None = None


CAMPOS_GESTION = {"estado", "fecha_pago", "notas"}  # no vienen del archivo


def serialize(inv: Invoice, detalle: bool = False) -> dict:
    d = {
        "id": inv.id,
        "tipo": inv.tipo,
        "serie": inv.serie,
        "numero": inv.numero,
        "numero_completo": inv.numero_completo,
        "fecha_emision": inv.fecha_emision,
        "fecha_vencimiento": inv.fecha_vencimiento,
        "emisor_ruc": inv.emisor_ruc,
        "emisor_nombre": inv.emisor_nombre,
        "cliente_ruc": inv.cliente_ruc,
        "cliente_nombre": inv.cliente_nombre,
        "moneda": inv.moneda,
        "subtotal": inv.subtotal,
        "igv": inv.igv,
        "total": inv.total,
        "detraccion": inv.detraccion,
        "monto_neto": inv.monto_neto,
        "a_cobrar": inv.a_cobrar,
        "orden_compra": inv.orden_compra,
        "estado": inv.estado,
        "estado_efectivo": inv.estado_efectivo,
        "fecha_pago": inv.fecha_pago,
        "notas": inv.notas,
        "estado_lectura": inv.estado_lectura,
        "campos_editados": inv.campos_editados or [],
        "actualizado": inv.actualizado,
        "archivos": [
            {"id": a.id, "nombre": a.nombre, "tipo": a.tipo, "origen": a.origen, "error": a.error}
            for a in inv.archivos
        ],
    }
    return d


def _get_invoice(db: Session, factura_id: int) -> Invoice:
    inv = db.get(Invoice, factura_id)
    if not inv:
        raise HTTPException(404, "Factura no encontrada")
    return inv


def _query(db: Session, q, estado, desde, hasta, moneda):
    stmt = select(Invoice).options(selectinload(Invoice.archivos))
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                Invoice.cliente_nombre.ilike(like),
                Invoice.cliente_ruc.ilike(like),
                Invoice.serie.ilike(like),
                Invoice.numero.ilike(like),
                Invoice.notas.ilike(like),
                Invoice.orden_compra.ilike(like),
                (Invoice.serie + "-" + Invoice.numero).ilike(like),
            )
        )
    if desde:
        stmt = stmt.where(Invoice.fecha_emision >= desde)
    if hasta:
        stmt = stmt.where(Invoice.fecha_emision <= hasta)
    if moneda:
        stmt = stmt.where(Invoice.moneda == moneda)
    stmt = stmt.order_by(Invoice.fecha_emision.desc().nulls_first(), Invoice.id.desc())
    facturas = db.scalars(stmt).all()
    if estado == "revisar":
        facturas = [f for f in facturas if f.estado_lectura == "revisar"]
    elif estado:
        facturas = [f for f in facturas if f.estado_efectivo == estado]
    return facturas


# ------------------------------------------------------------------ facturas
@app.get("/api/facturas")
def listar(
    q: str | None = None,
    estado: str | None = None,
    desde: date | None = None,
    hasta: date | None = None,
    moneda: str | None = None,
    db: Session = Depends(get_session),
):
    return [serialize(f) for f in _query(db, q, estado, desde, hasta, moneda)]


@app.get("/api/facturas/{factura_id}")
def obtener(factura_id: int, db: Session = Depends(get_session)):
    return serialize(_get_invoice(db, factura_id), detalle=True)


@app.post("/api/facturas", status_code=201)
def crear(body: FacturaUpdate, db: Session = Depends(get_session)):
    datos = body.model_dump(exclude_unset=True)
    inv = Invoice(campos_editados=[k for k in datos if k not in CAMPOS_GESTION], **datos)
    inv.estado = datos.get("estado") or "pendiente"
    if inv.fecha_emision and not inv.fecha_vencimiento:
        inv.fecha_vencimiento = inv.fecha_emision + timedelta(days=settings.dias_credito_defecto)
    inv.estado_lectura = "ok" if all([inv.serie, inv.numero, inv.fecha_emision, inv.total]) else "revisar"
    db.add(inv)
    db.commit()
    return serialize(inv)


@app.patch("/api/facturas/{factura_id}")
def actualizar(factura_id: int, body: FacturaUpdate, db: Session = Depends(get_session)):
    inv = _get_invoice(db, factura_id)
    cambios = body.model_dump(exclude_unset=True)
    if "estado" in cambios and cambios["estado"] not in ESTADOS:
        raise HTTPException(422, f"Estado inválido. Usa: {', '.join(ESTADOS)}")
    editados = set(inv.campos_editados or [])
    for campo, valor in cambios.items():
        if getattr(inv, campo) != valor:
            setattr(inv, campo, valor)
            if campo not in CAMPOS_GESTION:
                editados.add(campo)
    if cambios.get("estado") == "pagada" and not inv.fecha_pago:
        inv.fecha_pago = date.today()
    if cambios.get("estado") in ("pendiente", "anulada") and "fecha_pago" not in cambios:
        inv.fecha_pago = None
    inv.campos_editados = sorted(editados)
    inv.estado_lectura = "ok" if all([inv.serie, inv.numero, inv.fecha_emision, inv.total]) else "revisar"
    db.commit()
    return serialize(inv)


@app.delete("/api/facturas/{factura_id}", status_code=204)
def eliminar(factura_id: int, db: Session = Depends(get_session)):
    inv = _get_invoice(db, factura_id)
    for a in inv.archivos:
        a.factura_id = None
        a.error = "Factura eliminada por el usuario"  # se reprocesará si el archivo cambia
    db.delete(inv)
    db.commit()


@app.get("/api/archivos/{archivo_id}")
def descargar_archivo(archivo_id: int, db: Session = Depends(get_session)):
    sf = db.get(SourceFile, archivo_id)
    if not sf or not sf.ruta_local or not Path(sf.ruta_local).exists():
        raise HTTPException(404, "Archivo no disponible")
    media = {"pdf": "application/pdf", "xml": "application/xml", "zip": "application/zip"}.get(sf.tipo)
    return FileResponse(sf.ruta_local, media_type=media, filename=sf.nombre, content_disposition_type="inline")


@app.post("/api/subir")
async def subir(archivos: list[UploadFile], db: Session = Depends(get_session)):
    resultados = []
    for up in archivos:
        if not file_kind(up.filename or ""):
            resultados.append({"nombre": up.filename, "error": "Solo se aceptan PDF, XML o ZIP"})
            continue
        content = await up.read()
        rf = RemoteFile(clave=f"manual:{datetime.now():%Y%m%d%H%M%S%f}:{up.filename}", nombre=up.filename, modificado="")
        sf, nueva = ingest(db, "manual", rf, content, settings)
        db.commit()
        resultados.append({"nombre": up.filename, "factura_id": sf.factura_id, "nueva": nueva, "error": sf.error})
    return resultados


# ------------------------------------------------------------------ resumen
@app.get("/api/resumen")
def resumen(desde: date | None = None, hasta: date | None = None, db: Session = Depends(get_session)):
    facturas = _query(db, None, None, desde, hasta, None)
    totales: dict = defaultdict(lambda: defaultdict(float))
    conteo: dict = defaultdict(int)
    por_mes: dict = defaultdict(lambda: defaultdict(float))
    clientes: dict = defaultdict(lambda: {"nombre": None, "total": 0.0, "pendiente": 0.0, "cantidad": 0})
    for f in facturas:
        estado = f.estado_efectivo
        conteo[estado] += 1
        if f.estado_lectura == "revisar":
            conteo["revisar"] += 1
        if estado == "anulada" or f.total is None:
            continue
        signo = -1 if f.tipo == "nota de crédito" else 1
        monto = signo * f.total
        neto = signo * f.a_cobrar  # lo que paga el cliente (sin detracción)
        totales[f.moneda]["facturado"] += monto
        totales[f.moneda]["detraccion"] += signo * (f.detraccion or 0)
        if estado == "pagada":
            totales[f.moneda]["cobrado"] += neto
        else:
            totales[f.moneda]["por_cobrar"] += neto
            if estado == "vencida":
                totales[f.moneda]["vencido"] += neto
        if f.fecha_emision:
            por_mes[f.fecha_emision.strftime("%Y-%m")][f.moneda] += monto
        if f.moneda == "PEN":
            c = clientes[f.cliente_ruc or f.cliente_nombre or "(sin cliente)"]
            c["nombre"] = f.cliente_nombre or c["nombre"] or f.cliente_ruc
            c["total"] += monto
            c["cantidad"] += 1
            if estado != "pagada":
                c["pendiente"] += neto
    redondear = lambda d: {k: round(v, 2) for k, v in d.items()}  # noqa: E731
    return {
        "cantidad": len(facturas),
        "conteo": dict(conteo),
        "totales": {m: redondear(v) for m, v in totales.items()},
        "por_mes": [{"mes": m, **redondear(v)} for m, v in sorted(por_mes.items())][-12:],
        "top_clientes": sorted(
            ({"clave": k, **v, "total": round(v["total"], 2), "pendiente": round(v["pendiente"], 2)} for k, v in clientes.items()),
            key=lambda c: c["total"],
            reverse=True,
        )[:5],
    }


@app.get("/api/exportar.csv")
def exportar(
    q: str | None = None,
    estado: str | None = None,
    desde: date | None = None,
    hasta: date | None = None,
    moneda: str | None = None,
    db: Session = Depends(get_session),
):
    cols = [
        "tipo", "numero_completo", "fecha_emision", "fecha_vencimiento", "cliente_ruc", "cliente_nombre",
        "moneda", "subtotal", "igv", "total", "detraccion", "a_cobrar", "orden_compra",
        "estado_efectivo", "fecha_pago", "notas",
    ]
    buf = io.StringIO()
    buf.write("﻿")  # BOM para que Excel respete tildes
    w = csv.writer(buf, delimiter=";")
    w.writerow(cols)
    for f in _query(db, q, estado, desde, hasta, moneda):
        d = serialize(f)
        w.writerow(["" if d[c] is None else str(d[c]).replace(".", ",") if isinstance(d[c], float) else d[c] for c in cols])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="facturas_{date.today()}.csv"'},
    )


# ------------------------------------------------------------------ sincronización
def _run_dict(r: SyncRun | None) -> dict | None:
    if not r:
        return None
    return {
        "inicio": r.inicio, "fin": r.fin, "origen": r.origen, "revisados": r.revisados,
        "nuevos": r.nuevos, "actualizados": r.actualizados, "errores": r.errores, "mensaje": r.mensaje,
    }


@app.post("/api/sync")
def sincronizar():
    try:
        return _run_dict(run_sync())
    except RuntimeError as exc:
        raise HTTPException(409, str(exc))


@app.get("/api/sync/estado")
def estado_sync(db: Session = Depends(get_session)):
    ultima = db.scalar(select(SyncRun).order_by(SyncRun.id.desc()).limit(1))
    errores = db.scalars(select(SourceFile).where(SourceFile.error.is_not(None)).limit(50)).all()
    return {
        "origen": settings.source_mode,
        "carpeta": str(settings.local_folder) if settings.source_mode == "local" else settings.onedrive_folder,
        "intervalo_minutos": settings.sync_interval_minutes,
        "ultima": _run_dict(ultima),
        "archivos_con_error": [{"id": e.id, "nombre": e.nombre, "error": e.error} for e in errores],
    }


# ------------------------------------------------------------------ OneDrive
def _auth():
    from .sources.onedrive import OneDriveAuth

    try:
        return OneDriveAuth.get(settings)
    except RuntimeError as exc:
        raise HTTPException(400, str(exc))


@app.get("/api/onedrive/estado")
def onedrive_estado():
    if settings.source_mode != "onedrive":
        return {"habilitado": False}
    return {"habilitado": True, **_auth().status()}


@app.post("/api/onedrive/conectar")
def onedrive_conectar():
    return _auth().start_device_login()


@app.post("/api/onedrive/desconectar")
def onedrive_desconectar():
    _auth().logout()
    return {"ok": True}


# ------------------------------------------------------------------ front-end
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")

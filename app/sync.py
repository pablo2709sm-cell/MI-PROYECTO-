"""Sincroniza la carpeta de facturas con la base de datos."""
from __future__ import annotations

import hashlib
import logging
import threading
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import Settings, settings as default_settings
from .db import SessionLocal
from .models import Invoice, SourceFile, SyncRun
from .parsers import CAMPOS, file_kind, parse_file
from .sources import RemoteFile, get_source

log = logging.getLogger("facturas.sync")
_lock = threading.Lock()

# Prioridad de la información: el XML es la fuente oficial, luego ZIP, luego PDF
PRIORIDAD = {"xml": 3, "zip": 2, "pdf": 1, None: 0}
CLAVES_OBLIGATORIAS = ("serie", "numero", "fecha_emision", "total")


def _store_copy(cfg: Settings, content: bytes, digest: str, nombre: str) -> str:
    ext = file_kind(nombre) or "bin"
    path = cfg.files_dir / f"{digest}.{ext}"
    if not path.exists():
        path.write_bytes(content)
    return str(path)


def _find_invoice(db: Session, data: dict) -> Invoice | None:
    if not (data.get("serie") and data.get("numero")):
        return None
    q = select(Invoice).where(Invoice.serie == data["serie"], Invoice.numero == data["numero"])
    candidatos = db.scalars(q).all()
    if data.get("emisor_ruc"):
        exactos = [c for c in candidatos if c.emisor_ruc in (None, data["emisor_ruc"])]
        return exactos[0] if exactos else None
    return candidatos[0] if candidatos else None


def _best_kind(inv: Invoice, excluir: int | None = None) -> str | None:
    kinds = [a.tipo for a in inv.archivos if a.id != excluir and a.error is None]
    return max(kinds, key=lambda k: PRIORIDAD.get(k, 0)) if kinds else None


def apply_data(inv: Invoice, data: dict, kind: str | None, cfg: Settings, overwrite: bool) -> None:
    """Copia los datos leídos a la factura sin pisar lo editado a mano."""
    editados = set(inv.campos_editados or [])
    for campo in CAMPOS:
        valor = data.get(campo)
        if valor in (None, "") or campo in editados:
            continue
        if overwrite or getattr(inv, campo) in (None, ""):
            setattr(inv, campo, valor)
    if inv.fecha_vencimiento is None and inv.fecha_emision and "fecha_vencimiento" not in editados:
        inv.fecha_vencimiento = inv.fecha_emision + timedelta(days=cfg.dias_credito_defecto)
    inv.estado_lectura = "ok" if all(getattr(inv, c) for c in CLAVES_OBLIGATORIAS) else "revisar"


def ingest(db: Session, origen: str, rf: RemoteFile, content: bytes, cfg: Settings) -> tuple[SourceFile, bool]:
    """Procesa un archivo. Devuelve (registro del archivo, es_factura_nueva)."""
    kind = file_kind(rf.nombre)
    digest = hashlib.sha256(content).hexdigest()
    sf = db.scalar(select(SourceFile).where(SourceFile.clave == rf.clave))
    if sf is None:
        sf = SourceFile(origen=origen, clave=rf.clave, nombre=rf.nombre, tipo=kind or "")
        db.add(sf)
    sf.nombre, sf.modificado, sf.hash = rf.nombre, rf.modificado, digest
    sf.ruta_local = _store_copy(cfg, content, digest, rf.nombre)
    sf.procesado = datetime.now()
    sf.error = None

    try:
        data = parse_file(rf.nombre, content, mi_ruc=cfg.mi_ruc)
    except Exception as exc:  # archivo dañado, XML que no es factura, etc.
        sf.error = f"No se pudo leer: {exc}"
        db.flush()
        return sf, False

    nueva = False
    inv = sf.factura or _find_invoice(db, data)
    if inv is None:
        inv = Invoice(campos_editados=[])
        db.add(inv)
        nueva = True
    overwrite = PRIORIDAD.get(kind, 0) >= PRIORIDAD.get(_best_kind(inv, excluir=sf.id), 0)
    apply_data(inv, data, kind, cfg, overwrite=overwrite)
    sf.factura = inv
    db.flush()
    return sf, nueva


def run_sync(cfg: Settings | None = None) -> SyncRun:
    cfg = cfg or default_settings
    if not _lock.acquire(blocking=False):
        raise RuntimeError("Ya hay una sincronización en curso")
    db = SessionLocal()
    try:
        run = SyncRun(origen=cfg.source_mode)
        db.add(run)
        db.commit()
        try:
            source = get_source(cfg)
            conocidos = {sf.clave: sf for sf in db.scalars(select(SourceFile))}
            for rf in source.list_files():
                run.revisados += 1
                previo = conocidos.get(rf.clave)
                if previo and previo.modificado == rf.modificado and previo.error is None:
                    continue
                try:
                    content = source.read(rf)
                    if previo and previo.hash == hashlib.sha256(content).hexdigest() and previo.error is None:
                        previo.modificado = rf.modificado
                        db.commit()
                        continue
                    sf, nueva = ingest(db, source.nombre, rf, content, cfg)
                    if sf.error:
                        run.errores += 1
                    elif nueva:
                        run.nuevos += 1
                    else:
                        run.actualizados += 1
                    db.commit()
                except Exception as exc:
                    db.rollback()
                    run.errores += 1
                    log.exception("Error procesando %s", rf.nombre)
                    run.mensaje = f"{rf.nombre}: {exc}"
            if not run.mensaje:
                run.mensaje = "OK"
        except Exception as exc:
            db.rollback()
            run.mensaje = str(exc)
            run.errores += 1
        run.fin = datetime.now()
        db.add(run)
        db.commit()
        return run
    finally:
        db.close()
        _lock.release()


class SyncScheduler:
    """Ejecuta la sincronización cada N minutos en segundo plano."""

    def __init__(self, minutes: int):
        self.minutes = minutes
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self.minutes <= 0:
            return
        self._thread = threading.Thread(target=self._loop, daemon=True, name="sync-scheduler")
        self._thread.start()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                run_sync()
            except RuntimeError:
                pass  # ya hay una en curso
            except Exception:
                log.exception("Fallo en sincronización programada")
            self._stop.wait(self.minutes * 60)

    def stop(self) -> None:
        self._stop.set()

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import JSON, Date, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base

ESTADOS = ("pendiente", "pagada", "anulada")


class Invoice(Base):
    """Una factura (o boleta / nota) emitida."""

    __tablename__ = "facturas"
    __table_args__ = (UniqueConstraint("emisor_ruc", "serie", "numero", name="uq_factura"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    tipo: Mapped[str] = mapped_column(String(30), default="factura")
    serie: Mapped[str | None] = mapped_column(String(10), index=True)
    numero: Mapped[str | None] = mapped_column(String(12), index=True)
    fecha_emision: Mapped[date | None] = mapped_column(Date, index=True)
    fecha_vencimiento: Mapped[date | None] = mapped_column(Date)
    emisor_ruc: Mapped[str | None] = mapped_column(String(15))
    emisor_nombre: Mapped[str | None] = mapped_column(String(250))
    cliente_ruc: Mapped[str | None] = mapped_column(String(15), index=True)
    cliente_nombre: Mapped[str | None] = mapped_column(String(250))
    moneda: Mapped[str] = mapped_column(String(3), default="PEN")
    subtotal: Mapped[float | None] = mapped_column(Float)
    igv: Mapped[float | None] = mapped_column(Float)
    total: Mapped[float | None] = mapped_column(Float)
    # Detracción (SPOT): parte del total que el cliente deposita en tu cuenta del Banco de la Nación
    detraccion: Mapped[float | None] = mapped_column(Float)
    # Monto neto pendiente de pago: lo que el cliente te paga directamente (total - detracción - retención)
    monto_neto: Mapped[float | None] = mapped_column(Float)
    orden_compra: Mapped[str | None] = mapped_column(String(60))
    estado: Mapped[str] = mapped_column(String(15), default="pendiente", index=True)
    fecha_pago: Mapped[date | None] = mapped_column(Date)
    notas: Mapped[str | None] = mapped_column(Text)
    # "ok" cuando se leyeron los datos clave; "revisar" si faltan datos
    estado_lectura: Mapped[str] = mapped_column(String(10), default="revisar")
    # Campos editados a mano: la sincronización no los sobrescribe
    campos_editados: Mapped[list] = mapped_column(JSON, default=list)
    creado: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    actualizado: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, onupdate=datetime.now)

    archivos: Mapped[list["SourceFile"]] = relationship(back_populates="factura")

    @property
    def numero_completo(self) -> str | None:
        if self.serie and self.numero:
            return f"{self.serie}-{self.numero}"
        return None

    @property
    def a_cobrar(self) -> float | None:
        """Lo que el cliente debe pagarte directamente."""
        return self.monto_neto if self.monto_neto is not None else self.total

    @property
    def estado_efectivo(self) -> str:
        """Igual que `estado`, pero marca como 'vencida' la pendiente cuyo plazo ya pasó."""
        if self.estado == "pendiente" and self.fecha_vencimiento and self.fecha_vencimiento < date.today():
            return "vencida"
        return self.estado


class SourceFile(Base):
    """Un archivo (PDF / XML / ZIP) visto en la carpeta de origen."""

    __tablename__ = "archivos"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    origen: Mapped[str] = mapped_column(String(15))  # local | onedrive | manual
    clave: Mapped[str] = mapped_column(String(500), unique=True)  # ruta relativa o id de OneDrive
    nombre: Mapped[str] = mapped_column(String(300))
    tipo: Mapped[str] = mapped_column(String(5))  # pdf | xml | zip
    modificado: Mapped[str | None] = mapped_column(String(40))
    hash: Mapped[str | None] = mapped_column(String(64), index=True)
    ruta_local: Mapped[str | None] = mapped_column(String(500))
    procesado: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    error: Mapped[str | None] = mapped_column(Text)
    factura_id: Mapped[int | None] = mapped_column(ForeignKey("facturas.id", ondelete="SET NULL"))

    factura: Mapped[Invoice | None] = relationship(back_populates="archivos")


class SyncRun(Base):
    __tablename__ = "sincronizaciones"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    inicio: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    fin: Mapped[datetime | None] = mapped_column(DateTime)
    origen: Mapped[str] = mapped_column(String(15))
    revisados: Mapped[int] = mapped_column(Integer, default=0)
    nuevos: Mapped[int] = mapped_column(Integer, default=0)
    actualizados: Mapped[int] = mapped_column(Integer, default=0)
    errores: Mapped[int] = mapped_column(Integer, default=0)
    mensaje: Mapped[str | None] = mapped_column(Text)

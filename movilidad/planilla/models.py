from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean, Date, DateTime, ForeignKey, Integer, LargeBinary, Numeric, String, Text,
    UniqueConstraint, func, select,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base, SessionLocal

TOPE_DIARIO_DEFECTO = "45.00"  # 4% de la RMV (S/ 1,130 en 2025)


class Empresa(Base):
    __tablename__ = "empresas"

    id: Mapped[int] = mapped_column(primary_key=True)
    razon_social: Mapped[str] = mapped_column(String(200))
    ruc: Mapped[str] = mapped_column(String(11), unique=True)
    logo: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    activa: Mapped[bool] = mapped_column(Boolean, default=True)


class Usuario(Base):
    __tablename__ = "usuarios"

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario: Mapped[str] = mapped_column(String(60), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(300))
    nombres: Mapped[str] = mapped_column(String(200), default="")
    dni: Mapped[str] = mapped_column(String(15), default="")
    ceco: Mapped[str] = mapped_column(String(30), default="")
    empresa_id: Mapped[int | None] = mapped_column(ForeignKey("empresas.id"), nullable=True)
    es_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    activo: Mapped[bool] = mapped_column(Boolean, default=True)
    firma: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)  # PNG
    # Último correlativo usado. El siguiente será ultimo_correlativo + 1; nunca se reutiliza.
    ultimo_correlativo: Mapped[int] = mapped_column(Integer, default=0)
    creado: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    empresa: Mapped[Empresa | None] = relationship()


class Sesion(Base):
    __tablename__ = "sesiones"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id", ondelete="CASCADE"), index=True)
    expira: Mapped[datetime] = mapped_column(DateTime)


class Planilla(Base):
    __tablename__ = "planillas"
    __table_args__ = (UniqueConstraint("usuario_id", "correlativo", name="uq_planilla_usuario_correlativo"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int] = mapped_column(ForeignKey("usuarios.id"), index=True)
    correlativo: Mapped[int] = mapped_column(Integer)
    empresa_id: Mapped[int] = mapped_column(ForeignKey("empresas.id"))
    ceco: Mapped[str] = mapped_column(String(30))
    # Datos del trabajador tal como estaban al emitir (no cambian si luego edita su perfil)
    nombres: Mapped[str] = mapped_column(String(200))
    dni: Mapped[str] = mapped_column(String(15))
    fecha_emision: Mapped[date] = mapped_column(Date)
    tope_diario: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    total: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0)
    creado: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    actualizado: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())

    usuario: Mapped[Usuario] = relationship()
    empresa: Mapped[Empresa] = relationship()
    lineas: Mapped[list["Linea"]] = relationship(
        back_populates="planilla", cascade="all, delete-orphan", order_by="[Linea.fecha, Linea.orden]"
    )


class Linea(Base):
    __tablename__ = "planilla_lineas"

    id: Mapped[int] = mapped_column(primary_key=True)
    planilla_id: Mapped[int] = mapped_column(ForeignKey("planillas.id", ondelete="CASCADE"), index=True)
    orden: Mapped[int] = mapped_column(Integer)
    fecha: Mapped[date] = mapped_column(Date)
    motivo: Mapped[str] = mapped_column(Text)
    origen: Mapped[str] = mapped_column(Text)
    destino: Mapped[str] = mapped_column(Text)
    monto: Mapped[Decimal] = mapped_column(Numeric(10, 2))

    planilla: Mapped[Planilla] = relationship(back_populates="lineas")


class Ajuste(Base):
    __tablename__ = "ajustes"

    clave: Mapped[str] = mapped_column(String(50), primary_key=True)
    valor: Mapped[str] = mapped_column(Text)


def leer_ajuste(db, clave: str, defecto: str = "") -> str:
    a = db.get(Ajuste, clave)
    return a.valor if a else defecto


def guardar_ajuste(db, clave: str, valor: str) -> None:
    a = db.get(Ajuste, clave)
    if a:
        a.valor = valor
    else:
        db.add(Ajuste(clave=clave, valor=valor))


def sembrar_datos_iniciales() -> None:
    with SessionLocal() as db:
        if db.scalar(select(func.count()).select_from(Empresa)) == 0:
            db.add_all([
                Empresa(razon_social="INTEGRA RETAIL S.A.C.", ruc="20605475273"),
                Empresa(razon_social="INTEGRA RETAIL SELVA S.A.C.", ruc="20605849823"),
            ])
        if db.get(Ajuste, "tope_diario") is None:
            db.add(Ajuste(clave="tope_diario", valor=TOPE_DIARIO_DEFECTO))
        db.commit()

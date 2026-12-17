"""Nhóm 2 — Không gian, Bàn & Đặt bàn (areas, dining_tables, reservations, reservation_tables, deposit_payments)."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, SmallInteger, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.domain.enums import DepositMethod, DepositStatus, DiningTableStatus, ReservationStatus
from app.domain.models.base import NOW, PK_TYPE, Base, enum_col


class Area(Base):
    __tablename__ = "areas"
    area_id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    area_name: Mapped[str] = mapped_column(String(50), unique=True)
    floor: Mapped[str | None] = mapped_column(String(30))
    display_order: Mapped[int] = mapped_column(SmallInteger, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    tables: Mapped[list[DiningTable]] = relationship(back_populates="area", order_by="DiningTable.table_number")


class DiningTable(Base):
    __tablename__ = "dining_tables"
    table_id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    table_number: Mapped[str] = mapped_column(String(10), unique=True)
    area_id: Mapped[int] = mapped_column(ForeignKey("areas.area_id"))
    capacity: Mapped[int] = mapped_column(SmallInteger)
    status: Mapped[DiningTableStatus] = mapped_column(enum_col(DiningTableStatus), default=DiningTableStatus.TRONG)
    merged_group_id: Mapped[str | None] = mapped_column(String(36))
    pos_x: Mapped[int | None] = mapped_column(SmallInteger)
    pos_y: Mapped[int | None] = mapped_column(SmallInteger)
    version: Mapped[int] = mapped_column(Integer, default=1)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    area: Mapped[Area] = relationship(back_populates="tables")


class Reservation(Base):
    """Lịch đặt bàn BM-01."""
    __tablename__ = "reservations"
    reservation_id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    reservation_code: Mapped[str] = mapped_column(String(20), unique=True)
    customer_name: Mapped[str] = mapped_column(String(100))
    customer_phone: Mapped[str] = mapped_column(String(10))
    arrival_time: Mapped[datetime] = mapped_column(DateTime)
    expected_end_time: Mapped[datetime | None] = mapped_column(DateTime)
    party_size: Mapped[int] = mapped_column(SmallInteger)
    guest_notes: Mapped[str | None] = mapped_column(String(500))
    pre_order_note: Mapped[str | None] = mapped_column(String(500))
    requested_deposit: Mapped[Decimal] = mapped_column(Numeric(12, 0), default=0)
    status: Mapped[ReservationStatus] = mapped_column(enum_col(ReservationStatus))
    cancel_reason: Mapped[str | None] = mapped_column(String(255))
    created_by: Mapped[int] = mapped_column(ForeignKey("employees.employee_id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=NOW)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=NOW)
    checked_in_at: Mapped[datetime | None] = mapped_column(DateTime)

    tables: Mapped[list[DiningTable]] = relationship(secondary="reservation_tables")
    deposit: Mapped[DepositPayment | None] = relationship(back_populates="reservation", uselist=False)


class ReservationTable(Base):
    __tablename__ = "reservation_tables"
    reservation_id: Mapped[int] = mapped_column(
        ForeignKey("reservations.reservation_id", ondelete="CASCADE"), primary_key=True)
    table_id: Mapped[int] = mapped_column(ForeignKey("dining_tables.table_id"), primary_key=True)


class DepositPayment(Base):
    __tablename__ = "deposit_payments"
    deposit_id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    reservation_id: Mapped[int] = mapped_column(ForeignKey("reservations.reservation_id"), unique=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 0))
    method: Mapped[DepositMethod] = mapped_column(enum_col(DepositMethod))
    status: Mapped[DepositStatus] = mapped_column(enum_col(DepositStatus), default=DepositStatus.HELD)
    shift_id: Mapped[int] = mapped_column(ForeignKey("shifts.shift_id"))
    confirmed_by: Mapped[int] = mapped_column(ForeignKey("employees.employee_id"))
    paid_at: Mapped[datetime] = mapped_column(DateTime)
    applied_order_id: Mapped[int | None] = mapped_column(ForeignKey("table_orders.order_id"), unique=True)
    applied_at: Mapped[datetime | None] = mapped_column(DateTime)
    refunded_at: Mapped[datetime | None] = mapped_column(DateTime)
    refund_note: Mapped[str | None] = mapped_column(String(255))

    reservation: Mapped[Reservation] = relationship(back_populates="deposit")

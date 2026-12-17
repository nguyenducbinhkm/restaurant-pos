"""Nhóm 1 — Nhân sự, Phân quyền & Ca làm việc (7 bảng)."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Computed, Date, DateTime, ForeignKey, Numeric, SmallInteger, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.domain.enums import EmployeeStatus, HandoverStatus, PrintStatus, ShiftStatus
from app.domain.models.base import NOW, PK_TYPE, Base, enum_col


class Role(Base):
    __tablename__ = "roles"
    role_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    role_name: Mapped[str] = mapped_column(String(50))
    default_screen: Mapped[str] = mapped_column(String(100))


class Employee(Base):
    __tablename__ = "employees"
    employee_id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(50), unique=True)
    password_hash: Mapped[str] = mapped_column(String(100))
    full_name: Mapped[str] = mapped_column(String(100))
    phone: Mapped[str | None] = mapped_column(String(10))
    role_id: Mapped[str] = mapped_column(ForeignKey("roles.role_id"))
    status: Mapped[EmployeeStatus] = mapped_column(enum_col(EmployeeStatus), default=EmployeeStatus.ACTIVE)
    failed_attempts: Mapped[int] = mapped_column(SmallInteger, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=NOW)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=NOW)

    role: Mapped[Role] = relationship(lazy="joined")


class Shift(Base):
    __tablename__ = "shifts"
    shift_id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    shift_date: Mapped[date] = mapped_column(Date)
    shift_name: Mapped[str] = mapped_column(String(30))
    start_time: Mapped[datetime] = mapped_column(DateTime)
    end_time: Mapped[datetime] = mapped_column(DateTime)
    status: Mapped[ShiftStatus] = mapped_column(enum_col(ShiftStatus), default=ShiftStatus.OPEN)
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("employees.employee_id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime)
    reject_reason: Mapped[str | None] = mapped_column(String(255))


class UserSession(Base):
    __tablename__ = "user_sessions"
    session_id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.employee_id"))
    token_jti: Mapped[str] = mapped_column(String(36), unique=True)
    device_id: Mapped[str] = mapped_column(String(64))
    shift_id: Mapped[int | None] = mapped_column(ForeignKey("shifts.shift_id"))
    login_time: Mapped[datetime] = mapped_column(DateTime)
    last_activity_at: Mapped[datetime] = mapped_column(DateTime)
    logout_time: Mapped[datetime | None] = mapped_column(DateTime)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    revoked_reason: Mapped[str | None] = mapped_column(String(50))


class ShiftAssignment(Base):
    __tablename__ = "shift_assignments"
    assignment_id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    shift_id: Mapped[int] = mapped_column(ForeignKey("shifts.shift_id", ondelete="CASCADE"))
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.employee_id"))
    area_id: Mapped[int] = mapped_column(ForeignKey("areas.area_id"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    notification_routing_active: Mapped[bool] = mapped_column(Boolean, default=False)
    handover_status: Mapped[HandoverStatus] = mapped_column(enum_col(HandoverStatus), default=HandoverStatus.ASSIGNED)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_by: Mapped[int] = mapped_column(ForeignKey("employees.employee_id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=NOW)


class HandoverNote(Base):
    __tablename__ = "handover_notes"
    handover_id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    shift_id: Mapped[int] = mapped_column(ForeignKey("shifts.shift_id"))
    area_id: Mapped[int] = mapped_column(ForeignKey("areas.area_id"))
    from_employee_id: Mapped[int] = mapped_column(ForeignKey("employees.employee_id"))
    to_employee_id: Mapped[int | None] = mapped_column(ForeignKey("employees.employee_id"))
    pending_items_summary: Mapped[str | None] = mapped_column(Text)
    special_notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=NOW)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime)


class ShiftClosingReport(Base):
    """Biên bản kết ca BM-06."""
    __tablename__ = "shift_closing_reports"
    report_id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    shift_id: Mapped[int] = mapped_column(ForeignKey("shifts.shift_id"), unique=True)
    cashier_id: Mapped[int] = mapped_column(ForeignKey("employees.employee_id"))
    opened_at: Mapped[datetime] = mapped_column(DateTime)
    opening_cash: Mapped[Decimal] = mapped_column(Numeric(12, 0), default=0)
    cash_revenue: Mapped[Decimal] = mapped_column(Numeric(12, 0), default=0)
    vietqr_revenue: Mapped[Decimal] = mapped_column(Numeric(12, 0), default=0)
    card_revenue: Mapped[Decimal] = mapped_column(Numeric(12, 0), default=0)
    deposit_applied_total: Mapped[Decimal] = mapped_column(Numeric(12, 0), default=0)
    deposit_cash_net: Mapped[Decimal] = mapped_column(Numeric(12, 0), default=0)
    actual_cash_counted: Mapped[Decimal] = mapped_column(Numeric(12, 0))
    cash_variance: Mapped[Decimal] = mapped_column(
        Numeric(13, 0),
        Computed("actual_cash_counted - (opening_cash + cash_revenue + deposit_cash_net)", persisted=True),
    )
    variance_reason: Mapped[str | None] = mapped_column(String(500))
    unpaid_table_summary: Mapped[str | None] = mapped_column(String(500))
    print_status: Mapped[PrintStatus] = mapped_column(enum_col(PrintStatus), default=PrintStatus.NOT_PRINTED)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=NOW)


__all__ = ["Role", "Employee", "Shift", "UserSession", "ShiftAssignment", "HandoverNote", "ShiftClosingReport"]

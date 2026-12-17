"""Nhóm 5 — Kiểm soát & Cấu hình (audit_logs append-only, system_configs 1 dòng)."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Numeric, SmallInteger, String, text
from sqlalchemy.dialects.mysql import DATETIME
from sqlalchemy.orm import Mapped, mapped_column

from app.domain.enums import AuditAction
from app.domain.models.base import NOW, PK_TYPE, Base, enum_col


class AuditLog(Base):
    """Nhật ký kiểm toán bất biến — chỉ INSERT/SELECT (trigger chặn UPDATE/DELETE)."""
    __tablename__ = "audit_logs"
    log_id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    action_type: Mapped[AuditAction] = mapped_column(enum_col(AuditAction))
    target_entity: Mapped[str] = mapped_column(String(50))
    target_id: Mapped[str] = mapped_column(String(50))
    before_value: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    after_value: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    reason: Mapped[str | None] = mapped_column(String(500))
    actor_id: Mapped[int] = mapped_column(ForeignKey("employees.employee_id"))
    approver_id: Mapped[int | None] = mapped_column(ForeignKey("employees.employee_id"))
    timestamp: Mapped[datetime] = mapped_column(DATETIME(fsp=3), server_default=text("CURRENT_TIMESTAMP(3)"))


class SystemConfig(Base):
    __tablename__ = "system_configs"
    config_id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, default=1)
    vat_rate: Mapped[Decimal] = mapped_column(Numeric(4, 2))
    lock_before_minutes: Mapped[int] = mapped_column(SmallInteger)
    no_show_grace_min: Mapped[int] = mapped_column(SmallInteger)
    kds_warn_yellow_min: Mapped[int] = mapped_column(SmallInteger)
    kds_warn_red_min: Mapped[int] = mapped_column(SmallInteger)
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("employees.employee_id"))
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=NOW)

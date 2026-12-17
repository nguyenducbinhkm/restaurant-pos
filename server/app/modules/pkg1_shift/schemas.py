"""DTO (Pydantic v2) của PKG-1 — Hệ thống & Ca làm việc."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.domain.enums import RoleId


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=50, examples=["letan_hoa"])
    password: str = Field(min_length=1, max_length=128)
    device_id: str = Field(min_length=1, max_length=64, examples=["POS-RECEPTION-01"])


class EmployeeBrief(BaseModel):
    employee_id: int
    full_name: str
    role_id: RoleId
    default_screen: str


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    employee: EmployeeBrief


class ShiftBrief(BaseModel):
    shift_id: int
    shift_name: str
    start_time: str
    end_time: str
    status: str


class AssignmentBrief(BaseModel):
    assignment_id: int
    area_id: int
    area_name: str
    handover_status: str
    notification_routing_active: bool


class MeResponse(BaseModel):
    employee: EmployeeBrief
    username: str
    session_id: int
    device_id: str
    current_shift: ShiftBrief | None
    assignments: list[AssignmentBrief]


# ================================================================ Giai đoạn 10 — UC-03 Giao ca / đóng ca / duyệt ca
class HandoverIn(BaseModel):
    area_id: int
    pending_items_summary: str | None = Field(default=None, max_length=2000)
    special_notes: str | None = Field(default=None, max_length=2000)


class CloseShiftIn(BaseModel):
    opening_cash: int = Field(ge=0, le=1_000_000_000)
    actual_cash_counted: int = Field(ge=0, le=1_000_000_000)
    variance_reason: str | None = Field(default=None, max_length=500)


class ShiftDecisionIn(BaseModel):
    decision: Literal["APPROVE", "REJECT"]
    reason: str | None = Field(default=None, max_length=255)

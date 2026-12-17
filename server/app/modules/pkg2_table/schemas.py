"""PKG-2 · Quản lý Bàn & Đặt bàn — DTO (Giai đoạn 5: UC-05, UC-06; UC-04/UC-07 bổ sung ở GĐ7–8)."""
from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class TableAction(StrEnum):
    ASSIGN_WALKIN = "ASSIGN_WALKIN"   # xếp khách vãng lai vào 1 bàn trống
    MERGE = "MERGE"                   # ghép nhiều bàn (mới hoặc thêm bàn vào cụm đang ăn)
    MOVE = "MOVE"                     # chuyển cả phiên phục vụ sang bàn trống khác
    SPLIT = "SPLIT"                   # tách 1 bàn khỏi cụm ghép


class TableActionRequest(BaseModel):
    action: TableAction
    source_table_ids: list[int] = Field(min_length=1, max_length=12)
    target_table_id: int | None = None
    primary_table_id: int | None = None
    guest_count: int | None = Field(default=None, ge=1, le=200)
    old_table_next_status: Literal["TRONG", "CHO_DON"] = "CHO_DON"
    expected_versions: dict[int, int] = Field(description="Bản đồ {table_id: version} cho khóa lạc quan (NFR-REL-03)")

    @model_validator(mode="after")
    def _check(self) -> TableActionRequest:
        a, src = self.action, self.source_table_ids
        if len(set(src)) != len(src):
            raise ValueError("Danh sách bàn bị trùng")
        if a == TableAction.ASSIGN_WALKIN and (len(src) != 1 or not self.guest_count):
            raise ValueError("Xếp khách cần đúng 1 bàn và số khách")
        if a == TableAction.MERGE and len(src) < 2:
            raise ValueError("Ghép bàn cần ít nhất 2 bàn")
        if a == TableAction.MOVE and (len(src) != 1 or not self.target_table_id):
            raise ValueError("Chuyển bàn cần 1 bàn nguồn và 1 bàn đích")
        if a == TableAction.SPLIT and len(src) != 1:
            raise ValueError("Tách bàn cần đúng 1 bàn")
        needed = set(src) | ({self.target_table_id} if self.target_table_id else set())
        missing = needed - set(self.expected_versions)
        if missing:
            raise ValueError(f"Thiếu version của bàn {sorted(missing)}")
        return self


class TableActionResult(BaseModel):
    action: TableAction
    order_id: int | None
    order_code: str | None
    tables: list[dict]
    notice: str | None = None


# ================================================================ UC-04 — Đặt bàn & tiền cọc (Giai đoạn 8)
PHONE = r"^0[0-9]{9}$"


class ReservationCreateIn(BaseModel):
    customer_name: str = Field(min_length=2, max_length=100)
    customer_phone: str = Field(pattern=PHONE)
    arrival_time: datetime
    party_size: int = Field(ge=1, le=200)
    table_ids: list[int] = Field(default_factory=list, max_length=12)
    expected_end_time: datetime | None = None
    guest_notes: str | None = Field(default=None, max_length=500)
    pre_order_note: str | None = Field(default=None, max_length=500)
    requested_deposit: int = Field(default=0, ge=0, le=100_000_000)


class ReservationUpdateIn(BaseModel):
    customer_name: str | None = Field(default=None, min_length=2, max_length=100)
    customer_phone: str | None = Field(default=None, pattern=PHONE)
    arrival_time: datetime | None = None
    party_size: int | None = Field(default=None, ge=1, le=200)
    table_ids: list[int] | None = Field(default=None, max_length=12)
    expected_end_time: datetime | None = None
    guest_notes: str | None = Field(default=None, max_length=500)
    pre_order_note: str | None = Field(default=None, max_length=500)
    requested_deposit: int | None = Field(default=None, ge=0, le=100_000_000)


class DepositConfirmIn(BaseModel):
    amount: int = Field(gt=0, le=100_000_000)
    method: Literal["CASH", "VIETQR", "CARD"] = "CASH"


class CheckInIn(BaseModel):
    guest_count: int | None = Field(default=None, ge=1, le=200)


class CancelOrNoShowIn(BaseModel):
    action: Literal["CANCEL", "NO_SHOW"]
    reason: str | None = Field(default=None, max_length=255)
    refund_deposit: bool = Field(default=False, description="Hủy sớm theo chính sách ⇒ hoàn cọc (REFUNDED)")

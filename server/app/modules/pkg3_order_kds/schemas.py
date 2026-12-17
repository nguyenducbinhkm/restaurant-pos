"""PKG-3 · Gọi món, KDS & Sự cố — DTO (Giai đoạn 6: UC-08, UC-09, UC-10, UC-13; UC-11/12 ở GĐ9)."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class TicketItemIn(BaseModel):
    menu_item_id: int
    quantity: int = Field(ge=1, le=99)
    special_note: str | None = Field(default=None, max_length=255)


class TicketCreateIn(BaseModel):
    ticket_type: Literal["INITIAL", "ADDITIONAL"] | None = Field(
        default=None, description="Bỏ trống: server tự chọn INITIAL (lượt đầu) / ADDITIONAL (gọi thêm)")
    items: list[TicketItemIn] = Field(min_length=1, max_length=50)


class ItemModifyIn(BaseModel):
    quantity: int | None = Field(default=None, ge=1, le=99)
    special_note: str | None = Field(default=None, max_length=255)
    reason: str | None = Field(default=None, max_length=255)


class ItemIdsIn(BaseModel):
    order_item_ids: list[int] = Field(min_length=1, max_length=100)


class KdsStatusIn(BaseModel):
    target_status: Literal["DANG_CHUAN_BI", "SAN_SANG"]


class KdsBatchStatusIn(ItemIdsIn):
    target_status: Literal["DANG_CHUAN_BI", "SAN_SANG"]


# ================================================================ Giai đoạn 9 — UC-11 Sự cố · UC-12 Báo hết món
class AvailabilityIn(BaseModel):
    availability_status: Literal["OUT_OF_STOCK", "AVAILABLE"]


class IncidentCreateIn(BaseModel):
    order_id: int
    order_item_id: int | None = Field(default=None, description="Món gặp sự cố (bắt buộc với mức nhẹ — làm lại món)")
    incident_type: Literal["WRONG_ITEM", "MISSING_QTY", "DELAYED", "POOR_QUALITY", "OTHER"]
    severity: Literal["MINOR", "SERIOUS"]
    quantity: int | None = Field(default=None, ge=1, le=99, description="Số phần làm lại (mặc định = số đã gọi)")
    description: str | None = Field(default=None, max_length=500)


class IncidentDecisionIn(BaseModel):
    decision: Literal["APPROVE", "REJECT"] = "APPROVE"
    resolution_type: Literal["DISCOUNT", "VOID_ITEM", "COMPLIMENTARY", "REMAKE_0VND"] | None = None
    discount_percent: int | None = Field(default=None, ge=1, le=100)
    note: str | None = Field(default=None, max_length=255)

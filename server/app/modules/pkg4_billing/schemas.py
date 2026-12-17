"""PKG-4 · Thanh toán & Hóa đơn — DTO Pydantic v2 (Giai đoạn 7: UC-14, UC-15, UC-07; UC-16 ở GĐ9)."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator


class ReturnLineIn(BaseModel):
    order_item_id: int
    quantity: int = Field(ge=1, le=99, description="Số chai/lon nguyên nắp khách trả lại")


class RequestPaymentIn(BaseModel):
    returns: list[ReturnLineIn] = Field(default_factory=list, max_length=50)
    cancel_item_ids: list[int] = Field(default_factory=list, max_length=50,
                                       description="Món chưa ra (còn CHO_CHE_BIEN) khách không lấy nữa")


class PromotionIn(BaseModel):
    promotion_id: int | None = Field(default=None, description="null = gỡ khuyến mãi")


class PayIn(BaseModel):
    method: Literal["CASH", "VIETQR", "CARD"]
    received_amount: int | None = Field(default=None, ge=0, le=1_000_000_000,
                                        description="Bắt buộc khi CASH, phải ≥ số khách cần trả")


class ManualVerifyIn(BaseModel):
    bank_ref: str = Field(min_length=4, max_length=100, description="Mã giao dịch trên sao kê / app ngân hàng")


class ReleaseIn(BaseModel):
    has_lost_items: bool = False
    lost_note: str | None = Field(default=None, max_length=200)


# ================================================================ UC-16 — Gộp / tách hóa đơn (Giai đoạn 9)
class SplitLineIn(BaseModel):
    order_item_id: int
    quantity: int = Field(ge=1, le=999)


class MergeSplitIn(BaseModel):
    mode: Literal["MERGE", "SPLIT", "UNDO"]
    order_ids: list[int] = Field(default_factory=list, max_length=20)
    groups: list[list[SplitLineIn]] = Field(default_factory=list, max_length=4,
                                            description="SPLIT: 2–4 hóa đơn con, tổng số lượng mỗi món phải đúng bằng món gốc")
    deposit_group: int | None = Field(default=None, description="SPLIT: hóa đơn con nhận khấu trừ cọc (mặc định con đầu)")
    invoice_id: int | None = Field(default=None, description="UNDO: hóa đơn gộp hoặc 1 hóa đơn con")

    @model_validator(mode="after")
    def _check(self) -> MergeSplitIn:
        if self.mode == "MERGE" and len(self.order_ids) < 2:
            raise ValueError("Gộp cần ít nhất 2 bàn")
        if self.mode == "SPLIT" and (len(self.order_ids) != 1 or not 2 <= len(self.groups) <= 4 or any(not g for g in self.groups)):
            raise ValueError("Tách cần 1 bàn và 2–4 hóa đơn con, mỗi hóa đơn có ít nhất 1 món")
        if self.mode == "UNDO" and not self.invoice_id:
            raise ValueError("Hoàn tác cần invoice_id")
        return self

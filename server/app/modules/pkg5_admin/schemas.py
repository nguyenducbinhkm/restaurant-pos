"""PKG-5 · Quản trị & Thống kê — DTO Pydantic v2 (UC-17, UC-18, UC-19; UC-20 bổ sung ở Giai đoạn 10)."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.domain.enums import DiscountType, EmployeeStatus, RoleId, StationId

Money = int  # tiền VND số nguyên trong JSON


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ============================================================ UC-17 — Thực đơn
class CategoryIn(BaseModel):
    category_name: str = Field(min_length=1, max_length=50)
    display_order: int = Field(default=0, ge=0, le=999)
    is_active: bool = True


class CategoryOut(_Out):
    category_id: int
    category_name: str
    display_order: int
    is_active: bool
    active_item_count: int = 0


class MenuItemIn(BaseModel):
    item_code: str = Field(min_length=1, max_length=20, pattern=r"^[A-Za-z0-9\-_.]+$")
    name: str = Field(min_length=1, max_length=100)
    category_id: int
    station_id: StationId
    current_price: Money = Field(ge=0, le=99_999_999)
    unit: str = Field(default="phần", min_length=1, max_length=20)
    prep_time_minutes: int = Field(default=10, ge=0, le=240)
    is_special: bool = False
    is_sealed_packaged: bool = False
    is_quick_pick: bool = False
    image_url: str | None = Field(default=None, max_length=500)

    @field_validator("name", "item_code", "unit")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Không được để trống")
        return v


class MenuItemPatch(BaseModel):
    """Cập nhật một phần (PATCH). Trường không gửi = giữ nguyên."""
    item_code: str | None = Field(default=None, min_length=1, max_length=20, pattern=r"^[A-Za-z0-9\-_.]+$")
    name: str | None = Field(default=None, min_length=1, max_length=100)
    category_id: int | None = None
    station_id: StationId | None = None
    current_price: Money | None = Field(default=None, ge=0, le=99_999_999)
    unit: str | None = Field(default=None, min_length=1, max_length=20)
    prep_time_minutes: int | None = Field(default=None, ge=0, le=240)
    is_special: bool | None = None
    is_sealed_packaged: bool | None = None
    is_quick_pick: bool | None = None
    is_active: bool | None = None
    image_url: str | None = Field(default=None, max_length=500)


class MenuItemOut(_Out):
    menu_item_id: int
    item_code: str
    name: str
    category_id: int
    category_name: str
    station_id: str
    current_price: Money
    unit: str
    prep_time_minutes: int
    is_special: bool
    is_sealed_packaged: bool
    is_quick_pick: bool
    availability_status: str
    is_active: bool
    image_url: str | None


class MenuDisableResult(BaseModel):
    menu_item_id: int
    action: Literal["SOFT_DISABLED", "DELETED"]


class PromotionIn(BaseModel):
    promo_code: str = Field(min_length=2, max_length=20, pattern=r"^[A-Za-z0-9\-_]+$")
    name: str = Field(min_length=1, max_length=100)
    discount_type: DiscountType
    discount_value: Decimal = Field(gt=0)
    valid_from: datetime
    valid_to: datetime
    is_active: bool = True

    @model_validator(mode="after")
    def _check(self) -> PromotionIn:
        if self.valid_to < self.valid_from:
            raise ValueError("Ngày kết thúc phải sau ngày bắt đầu")
        if self.discount_type == DiscountType.PERCENT and self.discount_value > 100:
            raise ValueError("Phần trăm giảm tối đa 100")
        return self


class PromotionPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    discount_value: Decimal | None = Field(default=None, gt=0)
    valid_from: datetime | None = None
    valid_to: datetime | None = None
    is_active: bool | None = None


class PromotionOut(_Out):
    promotion_id: int
    promo_code: str
    name: str
    discount_type: str
    discount_value: float
    valid_from: str
    valid_to: str
    is_active: bool
    is_running: bool


# ============================================================ UC-18 — Khu vực, bàn, ca, phân công, cấu hình
class AreaIn(BaseModel):
    area_name: str = Field(min_length=1, max_length=50)
    floor: str | None = Field(default=None, max_length=30)
    display_order: int = Field(default=0, ge=0, le=999)


class AreaPatch(BaseModel):
    area_name: str | None = Field(default=None, min_length=1, max_length=50)
    floor: str | None = Field(default=None, max_length=30)
    display_order: int | None = Field(default=None, ge=0, le=999)
    is_active: bool | None = None


class TableIn(BaseModel):
    table_number: str = Field(min_length=1, max_length=10, pattern=r"^[A-Za-z0-9\-]+$")
    area_id: int
    capacity: int = Field(ge=1, le=50)
    pos_x: int | None = Field(default=None, ge=0, le=50)
    pos_y: int | None = Field(default=None, ge=0, le=50)


class TablePatch(BaseModel):
    table_number: str | None = Field(default=None, min_length=1, max_length=10, pattern=r"^[A-Za-z0-9\-]+$")
    area_id: int | None = None
    capacity: int | None = Field(default=None, ge=1, le=50)
    is_active: bool | None = None


class TablePosition(BaseModel):
    table_id: int
    pos_x: int | None = Field(default=None, ge=0, le=50)
    pos_y: int | None = Field(default=None, ge=0, le=50)


class FloorLayoutIn(BaseModel):
    positions: list[TablePosition] = Field(min_length=1)


class TableOut(_Out):
    table_id: int
    table_number: str
    area_id: int
    capacity: int
    status: str
    pos_x: int | None
    pos_y: int | None
    is_active: bool
    version: int


class AreaOut(_Out):
    area_id: int
    area_name: str
    floor: str | None
    display_order: int
    is_active: bool
    tables: list[TableOut]


class ShiftIn(BaseModel):
    shift_date: date
    shift_name: str = Field(min_length=1, max_length=30)
    start: str = Field(pattern=r"^\d{2}:\d{2}$", examples=["17:00"])
    end: str = Field(pattern=r"^\d{2}:\d{2}$", examples=["23:00"])


class ShiftOut(BaseModel):
    shift_id: int
    shift_date: str
    shift_name: str
    start_time: str
    end_time: str
    status: str


class AssignmentIn(BaseModel):
    employee_id: int
    area_id: int


class ShiftAssignmentsIn(BaseModel):
    shift_id: int
    assignments: list[AssignmentIn]


class AssignmentOut(BaseModel):
    assignment_id: int
    employee_id: int
    full_name: str
    area_id: int
    area_name: str
    handover_status: str
    notification_routing_active: bool


class ShiftAssignmentsOut(BaseModel):
    shift: ShiftOut
    assignments: list[AssignmentOut]
    unassigned_areas: list[str] = Field(description="Khu có bàn hoạt động nhưng chưa có ai phụ trách (E2)")
    waiters: list[dict] = Field(description="Chạy bàn đang hoạt động để kéo thả phân công")


class SystemConfigOut(_Out):
    vat_rate: float
    lock_before_minutes: int
    no_show_grace_min: int
    kds_warn_yellow_min: int
    kds_warn_red_min: int
    updated_at: str | None = None


class SystemConfigPatch(BaseModel):
    vat_rate: Literal[0, 8, 10] | None = None
    lock_before_minutes: int | None = Field(default=None, ge=15, le=240)
    no_show_grace_min: int | None = Field(default=None, ge=15, le=30)
    kds_warn_yellow_min: int | None = Field(default=None, ge=1, le=120)
    kds_warn_red_min: int | None = Field(default=None, ge=2, le=240)


# ============================================================ UC-19 — Tài khoản & phân quyền
class EmployeeCreate(BaseModel):
    username: str = Field(min_length=3, max_length=50, pattern=r"^[a-z0-9_.]+$")
    full_name: str = Field(min_length=1, max_length=100)
    phone: str | None = Field(default=None, pattern=r"^0\d{9}$")
    role_id: RoleId
    password: str = Field(min_length=8, max_length=128)


class EmployeePatch(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=100)
    phone: str | None = Field(default=None, pattern=r"^0\d{9}$")
    role_id: RoleId | None = None
    reason: str | None = Field(default=None, max_length=255)


class EmployeeStatusIn(BaseModel):
    status: Literal[EmployeeStatus.ACTIVE, EmployeeStatus.LOCKED]
    reason: str = Field(min_length=3, max_length=255)


class PasswordResetIn(BaseModel):
    new_password: str = Field(min_length=8, max_length=128)
    reason: str | None = Field(default=None, max_length=255)


class EmployeeOut(BaseModel):
    employee_id: int
    username: str
    full_name: str
    phone: str | None
    role_id: str
    role_name: str
    status: str
    last_login_at: str | None
    created_at: str | None


class RoleOut(_Out):
    role_id: str
    role_name: str
    default_screen: str

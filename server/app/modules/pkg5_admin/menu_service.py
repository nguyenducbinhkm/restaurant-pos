"""UC-17 — Quản lý thực đơn & khuyến mãi (MenuManagementController).

Luật chính:
  * Snapshot Price (NFR-FUNC-03): đổi `current_price` KHÔNG đụng tới `order_items.locked_unit_price`
    của các đơn đang mở; chỉ món gọi sau mới dùng giá mới. Ghi `AuditLog.MENU_PRICE_UPDATE`.
  * Ngừng bán: món đã từng phát sinh đơn ⇒ ẩn mềm (`is_active = false`, `AuditLog.MENU_DISABLE`);
    chưa từng bán ⇒ xóa hẳn.
  * Mọi thay đổi đẩy `menu.updated` tới toàn bộ thiết bị (≤ 3 giây).
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import delete

from app.db import UnitOfWork
from app.domain.enums import AuditAction
from app.domain.models import MenuCategory, MenuItem, Promotion
from app.domain.repositories import MenuCategoryRepository, MenuItemRepository, PromotionRepository
from app.infra.audit import AuditLogService
from app.infra.clock import clock, iso
from app.infra.errors import ConflictError
from app.infra.security import CurrentUser
from app.infra.subsystems.realtime.events import ROOM_ALL, Ev, RealtimeEvent
from app.modules.pkg5_admin.schemas import (
    CategoryIn,
    MenuItemIn,
    MenuItemPatch,
    PromotionIn,
    PromotionPatch,
)


def menu_item_dict(m: MenuItem) -> dict[str, Any]:
    return {
        "menu_item_id": m.menu_item_id, "item_code": m.item_code, "name": m.name,
        "category_id": m.category_id, "category_name": m.category.category_name, "station_id": m.station_id,
        "current_price": int(m.current_price), "unit": m.unit, "prep_time_minutes": m.prep_time_minutes,
        "is_special": m.is_special, "is_sealed_packaged": m.is_sealed_packaged, "is_quick_pick": m.is_quick_pick,
        "availability_status": m.availability_status.value, "is_active": m.is_active, "image_url": m.image_url,
    }


def promotion_dict(p: Promotion) -> dict[str, Any]:
    now = clock.now()
    return {
        "promotion_id": p.promotion_id, "promo_code": p.promo_code, "name": p.name,
        "discount_type": p.discount_type.value, "discount_value": float(p.discount_value),
        "valid_from": iso(p.valid_from), "valid_to": iso(p.valid_to), "is_active": p.is_active,
        "is_running": p.is_active and p.valid_from <= now <= p.valid_to,
    }


def _menu_event(m: MenuItem) -> RealtimeEvent:
    return RealtimeEvent(Ev.MENU_UPDATED, (ROOM_ALL,), {
        "menu_item_id": m.menu_item_id, "current_price": int(m.current_price), "image_url": m.image_url,
        "is_active": m.is_active, "availability_status": m.availability_status.value})


class MenuService:
    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow
        self.s = uow.session
        self.categories = MenuCategoryRepository(self.s)
        self.items = MenuItemRepository(self.s)
        self.promos = PromotionRepository(self.s)

    # ------------------------------------------------------------ Danh mục (UC-17 A1)
    def list_categories(self) -> list[dict]:
        return [{"category_id": c.category_id, "category_name": c.category_name, "display_order": c.display_order,
                 "is_active": c.is_active, "active_item_count": self.categories.count_active_items(c.category_id)}
                for c in self.categories.all_ordered()]

    def save_category(self, data: CategoryIn, category_id: int | None = None) -> dict:
        name = data.category_name.strip()
        dup = self.categories.find_by_name(name)
        if dup and dup.category_id != category_id:
            raise ConflictError("Tên danh mục đã tồn tại.", code="ERR_DUPLICATE_NAME")
        if category_id is None:
            cat = MenuCategory(category_name=name, display_order=data.display_order, is_active=data.is_active)
            self.categories.add(cat)
        else:
            cat = self.categories.get_or_404(category_id)
            if not data.is_active and cat.is_active and self.categories.count_active_items(category_id) > 0:
                raise ConflictError("Danh mục còn món đang bán. Hãy chuyển món sang danh mục khác hoặc ngừng bán trước.",
                                    code="ERR_CATEGORY_NOT_EMPTY")
            cat.category_name, cat.display_order, cat.is_active = name, data.display_order, data.is_active
        self.s.flush()
        self.uow.publish(RealtimeEvent(Ev.MENU_UPDATED, (ROOM_ALL,), {"category_id": cat.category_id}))
        self.uow.commit()
        return next(c for c in self.list_categories() if c["category_id"] == cat.category_id)

    # ------------------------------------------------------------ Món
    def list_items(self, **filters: Any) -> list[dict]:
        return [menu_item_dict(m) for m in self.items.search(**filters)]

    def _validate(self, *, code: str, name: str, category_id: int, exclude_id: int | None = None) -> None:
        self.categories.get_or_404(category_id)
        if self.items.code_exists(code, exclude_id):
            raise ConflictError(f"Mã món {code} đã tồn tại.", code="ERR_DUPLICATE_CODE", details={"field": "item_code"})
        if self.items.name_exists_in_category(name, category_id, exclude_id):
            raise ConflictError("Tên món đã có trong danh mục này.", code="ERR_DUPLICATE_NAME", details={"field": "name"})

    def create_item(self, data: MenuItemIn) -> dict:
        self._validate(code=data.item_code, name=data.name, category_id=data.category_id)
        m = MenuItem(**data.model_dump())
        self.items.add(m)
        self.s.refresh(m)
        self.uow.publish(_menu_event(m))
        self.uow.commit()
        return menu_item_dict(m)

    def update_item(self, menu_item_id: int, data: MenuItemPatch, user: CurrentUser) -> dict:
        m = self.items.get_or_404(menu_item_id, for_update=True)
        changes = data.model_dump(exclude_unset=True)
        self._validate(code=changes.get("item_code", m.item_code), name=changes.get("name", m.name),
                       category_id=changes.get("category_id", m.category_id), exclude_id=m.menu_item_id)
        old_price, old_active = int(m.current_price), m.is_active
        for k, v in changes.items():
            setattr(m, k, v)
        self.s.flush()
        if "current_price" in changes and int(changes["current_price"]) != old_price:
            AuditLogService.write_immutable(
                self.s, AuditAction.MENU_PRICE_UPDATE, target_entity="menu_items", target_id=m.menu_item_id,
                actor_id=user.employee_id, before={"current_price": old_price},
                after={"current_price": int(m.current_price)},
                reason=f"Đổi giá {m.name} — chỉ áp dụng cho món gọi sau thời điểm này")
        if old_active and changes.get("is_active") is False:
            AuditLogService.write_immutable(
                self.s, AuditAction.MENU_DISABLE, target_entity="menu_items", target_id=m.menu_item_id,
                actor_id=user.employee_id, before={"is_active": True}, after={"is_active": False},
                reason=f"Ngừng bán {m.name}")
        self.s.refresh(m)
        self.uow.publish(_menu_event(m))
        self.uow.commit()
        return menu_item_dict(m)

    def disable_or_delete_item(self, menu_item_id: int, user: CurrentUser) -> dict:
        """UC-17 A2: đã từng bán ⇒ ẩn mềm; chưa từng bán ⇒ xóa hẳn."""
        m = self.items.get_or_404(menu_item_id, for_update=True)
        if self.items.used_in_orders(menu_item_id):
            if m.is_active:
                m.is_active = False
                AuditLogService.write_immutable(
                    self.s, AuditAction.MENU_DISABLE, target_entity="menu_items", target_id=m.menu_item_id,
                    actor_id=user.employee_id, before={"is_active": True}, after={"is_active": False},
                    reason=f"Ngừng bán {m.name} (đã có lịch sử đơn — ẩn mềm)")
            self.s.flush()
            self.uow.publish(_menu_event(m))
            self.uow.commit()
            return {"menu_item_id": menu_item_id, "action": "SOFT_DISABLED"}
        self.s.execute(delete(MenuItem).where(MenuItem.menu_item_id == menu_item_id))
        self.uow.publish(RealtimeEvent(Ev.MENU_UPDATED, (ROOM_ALL,), {"menu_item_id": menu_item_id, "deleted": True}))
        self.uow.commit()
        return {"menu_item_id": menu_item_id, "action": "DELETED"}

    # ------------------------------------------------------------ Khuyến mãi (luồng phụ UC-17)
    def list_promotions(self) -> list[dict]:
        return [promotion_dict(p) for p in self.promos.list(order_by=Promotion.valid_from.desc())]

    def create_promotion(self, data: PromotionIn, user: CurrentUser) -> dict:
        if self.promos.code_exists(data.promo_code):
            raise ConflictError("Mã khuyến mãi đã tồn tại.", code="ERR_DUPLICATE_CODE")
        p = Promotion(**{**data.model_dump(), "valid_from": data.valid_from.replace(tzinfo=None),
                         "valid_to": data.valid_to.replace(tzinfo=None)}, created_by=user.employee_id)
        self.promos.add(p)
        self.uow.commit()
        return promotion_dict(p)

    def update_promotion(self, promotion_id: int, data: PromotionPatch) -> dict:
        p = self.promos.get_or_404(promotion_id)
        changes = data.model_dump(exclude_unset=True)
        for k in ("valid_from", "valid_to"):
            if changes.get(k):
                changes[k] = changes[k].replace(tzinfo=None)
        for k, v in changes.items():
            setattr(p, k, v)
        if p.valid_to < p.valid_from:
            raise ConflictError("Ngày kết thúc phải sau ngày bắt đầu.", code="ERR_INVALID_PERIOD")
        if p.discount_type.value == "PERCENT" and p.discount_value > 100:
            raise ConflictError("Phần trăm giảm tối đa 100.", code="ERR_INVALID_DISCOUNT")
        self.s.flush()
        self.uow.commit()
        return promotion_dict(p)

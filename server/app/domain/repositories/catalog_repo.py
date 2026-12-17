"""Repository nhóm danh mục quản trị (PKG-5): thực đơn, khuyến mãi, khu vực, bàn."""
from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import and_, exists, func, or_, select

from app.domain.enums import DiningTableStatus, MenuAvailability, ReservationStatus
from app.domain.models import (
    Area,
    DiningTable,
    MenuCategory,
    MenuItem,
    OrderItem,
    Promotion,
    Reservation,
    ReservationTable,
)
from app.domain.repositories.base import BaseRepository


class MenuCategoryRepository(BaseRepository[MenuCategory]):
    model = MenuCategory
    not_found_message = "Không tìm thấy danh mục món."

    def all_ordered(self, *, active_only: bool = False) -> Sequence[MenuCategory]:
        conds = [MenuCategory.is_active.is_(True)] if active_only else []
        return self.list(*conds, order_by=MenuCategory.display_order)

    def find_by_name(self, name: str) -> MenuCategory | None:
        return self.session.scalar(select(MenuCategory).where(MenuCategory.category_name == name))

    def count_active_items(self, category_id: int) -> int:
        return self.session.scalar(select(func.count()).select_from(MenuItem).where(
            MenuItem.category_id == category_id, MenuItem.is_active.is_(True))) or 0


class MenuItemRepository(BaseRepository[MenuItem]):
    model = MenuItem
    not_found_message = "Không tìm thấy món."

    def search(self, *, q: str | None = None, category_id: int | None = None, station_id: str | None = None,
               status: str | None = None) -> Sequence[MenuItem]:
        conds = []
        if q:
            like = f"%{q.strip()}%"
            conds.append(or_(MenuItem.name.like(like), MenuItem.item_code.like(like)))
        if category_id:
            conds.append(MenuItem.category_id == category_id)
        if station_id:
            conds.append(MenuItem.station_id == station_id)
        if status == "SELLING":
            conds += [MenuItem.is_active.is_(True), MenuItem.availability_status == MenuAvailability.AVAILABLE]
        elif status == "OUT_OF_STOCK":
            conds += [MenuItem.is_active.is_(True), MenuItem.availability_status == MenuAvailability.OUT_OF_STOCK]
        elif status == "DISABLED":
            conds.append(MenuItem.is_active.is_(False))
        stmt = (select(MenuItem).join(MenuCategory).where(*conds)
                .order_by(MenuCategory.display_order, MenuItem.item_code))
        return self.session.scalars(stmt).all()

    def code_exists(self, code: str, exclude_id: int | None = None) -> bool:
        conds = [MenuItem.item_code == code]
        if exclude_id:
            conds.append(MenuItem.menu_item_id != exclude_id)
        return bool(self.session.scalar(select(exists().where(*conds))))

    def name_exists_in_category(self, name: str, category_id: int, exclude_id: int | None = None) -> bool:
        conds = [MenuItem.name == name, MenuItem.category_id == category_id]
        if exclude_id:
            conds.append(MenuItem.menu_item_id != exclude_id)
        return bool(self.session.scalar(select(exists().where(*conds))))

    def used_in_orders(self, menu_item_id: int) -> bool:
        """checkUsedInOrderItems() — đã từng phát sinh đơn thì chỉ được ẩn mềm."""
        return bool(self.session.scalar(select(exists().where(OrderItem.menu_item_id == menu_item_id))))


class PromotionRepository(BaseRepository[Promotion]):
    model = Promotion
    not_found_message = "Không tìm thấy chương trình khuyến mãi."

    def code_exists(self, code: str, exclude_id: int | None = None) -> bool:
        conds = [Promotion.promo_code == code]
        if exclude_id:
            conds.append(Promotion.promotion_id != exclude_id)
        return bool(self.session.scalar(select(exists().where(*conds))))

    def active_at(self, at: datetime) -> Sequence[Promotion]:
        return self.list(Promotion.is_active.is_(True), Promotion.valid_from <= at, Promotion.valid_to >= at,
                         order_by=Promotion.promo_code)


class AreaRepository(BaseRepository[Area]):
    model = Area
    not_found_message = "Không tìm thấy khu vực."

    def all_ordered(self, *, active_only: bool = False) -> Sequence[Area]:
        conds = [Area.is_active.is_(True)] if active_only else []
        return self.list(*conds, order_by=Area.display_order)

    def find_by_name(self, name: str) -> Area | None:
        return self.session.scalar(select(Area).where(Area.area_name == name))


BUSY_TABLE_STATUSES = (DiningTableStatus.DA_DAT, DiningTableStatus.CO_KHACH,
                       DiningTableStatus.CHO_THANH_TOAN, DiningTableStatus.CHO_DON)


class DiningTableRepository(BaseRepository[DiningTable]):
    model = DiningTable
    not_found_message = "Không tìm thấy bàn."

    def by_area(self, area_id: int | None = None, *, active_only: bool = False) -> Sequence[DiningTable]:
        conds = []
        if area_id:
            conds.append(DiningTable.area_id == area_id)
        if active_only:
            conds.append(DiningTable.is_active.is_(True))
        return self.list(*conds, order_by=DiningTable.table_number)

    def number_exists(self, number: str, exclude_id: int | None = None) -> bool:
        conds = [DiningTable.table_number == number]
        if exclude_id:
            conds.append(DiningTable.table_id != exclude_id)
        return bool(self.session.scalar(select(exists().where(*conds))))

    def has_upcoming_reservation(self, table_id: int, now: datetime) -> bool:
        return bool(self.session.scalar(select(exists().where(and_(
            ReservationTable.table_id == table_id,
            ReservationTable.reservation_id == Reservation.reservation_id,
            Reservation.status.in_([ReservationStatus.BOOKED, ReservationStatus.WAITING_ASSIGN]),
            Reservation.arrival_time >= now,
        )))))

    def busy_count_in_area(self, area_id: int) -> int:
        return self.count(DiningTable.area_id == area_id, DiningTable.is_active.is_(True),
                          DiningTable.status.in_(BUSY_TABLE_STATUSES))

"""Repository phiên phục vụ & sơ đồ bàn thời gian thực (PKG-2/PKG-3)."""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import datetime

from sqlalchemy import bindparam, func, select, text

from app.domain.enums import DiningTableStatus, OrderItemStatus, ReservationStatus, TableOrderStatus
from app.domain.models import (
    DiningTable,
    OrderItem,
    OrderTicket,
    Reservation,
    ReservationTable,
    TableOrder,
    TableOrderTable,
)
from app.domain.repositories.base import BaseRepository

ACTIVE_ORDER = (TableOrderStatus.OPEN, TableOrderStatus.WAITING_PAYMENT)


class TableOrderRepository(BaseRepository[TableOrder]):
    model = TableOrder
    not_found_message = "Không tìm thấy phiên phục vụ."

    def active_by_table(self, table_id: int) -> TableOrder | None:
        """Đơn đang mở / chờ thanh toán của 1 bàn (mỗi bàn tối đa 1 đơn hoạt động)."""
        return self.session.scalar(
            select(TableOrder).join(TableOrderTable)
            .where(TableOrderTable.table_id == table_id, TableOrder.status.in_(ACTIVE_ORDER))
        )

    def active_orders_by_tables(self, table_ids: Iterable[int]) -> dict[int, TableOrder]:
        ids = list(table_ids)
        if not ids:
            return {}
        rows = self.session.execute(
            select(TableOrderTable.table_id, TableOrder).join(TableOrder)
            .where(TableOrderTable.table_id.in_(ids), TableOrder.status.in_(ACTIVE_ORDER))
        ).all()
        out = {tid: o for tid, o in rows}
        # Bàn đã thanh toán nhưng chưa giải phóng (CHO_THANH_TOAN) vẫn hiện phiên PAID gần nhất (việc "Giải phóng bàn")
        paid = self.session.execute(
            select(TableOrderTable.table_id, TableOrder).join(TableOrder)
            .join(DiningTable, DiningTable.table_id == TableOrderTable.table_id)
            .where(TableOrderTable.table_id.in_(ids), TableOrder.status == TableOrderStatus.PAID,
                   DiningTable.status == DiningTableStatus.CHO_THANH_TOAN)
            .order_by(TableOrder.order_id)
        ).all()
        latest_paid = {tid: o for tid, o in paid}          # sắp tăng dần ⇒ phiên mới nhất ghi đè
        for tid, o in latest_paid.items():
            out.setdefault(tid, o)
        return out

    def table_ids_of(self, order_id: int) -> list[int]:
        return list(self.session.scalars(
            select(TableOrderTable.table_id).where(TableOrderTable.order_id == order_id)
            .order_by(TableOrderTable.is_primary.desc(), TableOrderTable.table_id)))

    def primary_table_id(self, order_id: int) -> int | None:
        return self.session.scalar(select(TableOrderTable.table_id).where(
            TableOrderTable.order_id == order_id, TableOrderTable.is_primary.is_(True)))

    def totals(self, order_ids: Iterable[int]) -> dict[int, dict]:
        """Tạm tính & số dòng chưa xong từ view v_table_order_totals (thuộc tính dẫn xuất — 3NF)."""
        ids = list(order_ids)
        if not ids:
            return {}
        stmt = text("SELECT order_id, items_total, pending_item_lines, deposit_amount FROM v_table_order_totals "
                    "WHERE order_id IN :ids").bindparams(bindparam("ids", expanding=True))
        rows = self.session.execute(stmt, {"ids": ids}).all()
        return {r.order_id: {"items_total": int(r.items_total or 0), "pending_item_lines": int(r.pending_item_lines or 0),
                             "deposit_amount": int(r.deposit_amount) if r.deposit_amount is not None else None}
                for r in rows}

    def kitchen_signals(self, order_ids: Iterable[int], *, wait_threshold: datetime) -> dict[int, dict]:
        """Theo đơn: có món xong chờ bưng? có món chờ quá ngưỡng? đã có phiếu gọi chưa? (3 mức ưu tiên NV12)."""
        ids = list(order_ids)
        if not ids:
            return {}
        rows = self.session.execute(
            select(
                OrderTicket.order_id,
                func.count(func.distinct(OrderTicket.ticket_id)).label("tickets"),
                func.sum(func.if_(OrderItem.item_status == OrderItemStatus.SAN_SANG, 1, 0)).label("ready"),
                func.sum(func.if_(
                    (OrderItem.item_status.in_([OrderItemStatus.CHO_CHE_BIEN, OrderItemStatus.DANG_CHUAN_BI]))
                    & (OrderTicket.sent_at < wait_threshold), 1, 0)).label("late"),
                func.min(func.if_(OrderItem.item_status.in_([OrderItemStatus.CHO_CHE_BIEN, OrderItemStatus.DANG_CHUAN_BI]),
                                  OrderTicket.sent_at, None)).label("oldest_pending"),
            )
            .select_from(OrderTicket).outerjoin(OrderItem, OrderItem.ticket_id == OrderTicket.ticket_id)
            .where(OrderTicket.order_id.in_(ids)).group_by(OrderTicket.order_id)
        ).all()
        return {r.order_id: {"tickets": int(r.tickets or 0), "ready": int(r.ready or 0), "late": int(r.late or 0),
                             "oldest_pending": r.oldest_pending} for r in rows}

    def tickets_count(self, order_id: int) -> int:
        return self.session.scalar(select(func.count()).select_from(OrderTicket).where(OrderTicket.order_id == order_id)) or 0


class ReservationLookupRepository(BaseRepository[Reservation]):
    """Truy vấn lịch đặt phục vụ sơ đồ bàn (nhãn "Đặt HH:MM", khóa 60 phút). CRUD đầy đủ ở Giai đoạn 8."""
    model = Reservation

    def upcoming_by_tables(self, table_ids: Iterable[int], start: datetime, end: datetime) -> dict[int, Reservation]:
        """Lịch đặt BOOKED gần nhất của từng bàn trong khoảng [start, end)."""
        ids = list(table_ids)
        if not ids:
            return {}
        rows = self.session.execute(
            select(ReservationTable.table_id, Reservation).join(Reservation)
            .where(ReservationTable.table_id.in_(ids), Reservation.status == ReservationStatus.BOOKED,
                   Reservation.arrival_time >= start, Reservation.arrival_time < end)
            .order_by(Reservation.arrival_time)
        ).all()
        out: dict[int, Reservation] = {}
        for tid, res in rows:
            out.setdefault(tid, res)
        return out

    def tables_in_lock_window(self, table_ids: Sequence[int], now: datetime, lock_before_min: int,
                              grace_min: int) -> dict[int, Reservation]:
        """Bàn có lịch đặt đã vào cửa sổ khóa giữ bàn (arrival − lock ≤ now ≤ arrival + grace)."""
        from datetime import timedelta
        res = self.upcoming_by_tables(table_ids, now - timedelta(minutes=grace_min), now + timedelta(minutes=lock_before_min))
        return res


__all__ = ["TableOrderRepository", "ReservationLookupRepository", "DiningTable"]

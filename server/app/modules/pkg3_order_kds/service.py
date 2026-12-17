"""PKG-3 Service — Giai đoạn 6.

UC-08 Ghi order & gửi Bếp / Quầy bia (OrderPlacementController)
UC-09 Nhận & xác nhận phục vụ món (ServingController)
UC-10 Sửa / hủy món chờ chế biến (OrderModificationController)
UC-13 Tiếp nhận & cập nhật chế biến KDS (KDSProcessingController)

Luật chính: Snapshot Price (`locked_unit_price`, `station_id` chốt lúc gọi — NFR-FUNC-03); chống gửi trùng bằng
X-Idempotency-Key (NFR-REL-02); hủy chỉ khi còn CHO_CHE_BIEN bằng UPDATE có điều kiện nguyên tử ⇒ 409 khi bếp
đã bắt đầu (NFR-REL-03); món xong định tuyến đúng Chạy bàn đã nhận ca của khu (NFR-FUNC-04); KDS mất kết nối ⇒
tự in phiếu bếp dự phòng BM-03 (NFR-REL-05).
"""
from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from typing import Any

import structlog
from sqlalchemy import select, update

from app import db as dbmod
from app.db import UnitOfWork
from app.domain import state_guards as sg
from app.domain.enums import (
    AdjustmentAction,
    DiningTableStatus,
    MenuAvailability,
    NotificationType,
    OrderItemStatus,
    PriorityLevel,
    TableOrderStatus,
    TicketPrintStatus,
    TicketType,
)
from app.domain.models import (
    DiningTable,
    Employee,
    MenuItem,
    Notification,
    OrderAdjustmentLog,
    OrderItem,
    OrderTicket,
    TableOrder,
    TableOrderTable,
)
from app.domain.repositories import ShiftAssignmentRepository, ShiftRepository, TableOrderRepository
from app.infra.clock import clock, iso
from app.infra.errors import ConflictError, NotFoundError
from app.infra.idempotency import IdempotencyGuard
from app.infra.security import CurrentUser
from app.infra.subsystems import registry
from app.infra.subsystems.printing.interface import KitchenTicketDTO
from app.infra.subsystems.realtime.events import (
    ROOM_MANAGER,
    ROOM_TABLE_MAP,
    Ev,
    RealtimeEvent,
    room_area,
    room_kds,
)
from app.modules.pkg2_table.service import table_event
from app.modules.pkg3_order_kds.schemas import ItemModifyIn, TicketCreateIn

log = structlog.get_logger("order")
OI = OrderItemStatus
PENDING = (OI.CHO_CHE_BIEN, OI.DANG_CHUAN_BI)
STATION_VI = {"KITCHEN": "Bếp", "BEER_BAR": "Quầy bia"}


# ================================================================ truy vấn dùng chung
def order_tables(s, order_ids) -> dict[int, list[dict]]:
    """order_id → danh sách bàn (bàn đại diện đứng đầu)."""
    ids = list(order_ids)
    out: dict[int, list[dict]] = defaultdict(list)
    if not ids:
        return out
    rows = s.execute(
        select(TableOrderTable.order_id, TableOrderTable.is_primary, DiningTable.table_id, DiningTable.table_number,
               DiningTable.area_id, DiningTable.status)
        .join(DiningTable, DiningTable.table_id == TableOrderTable.table_id)
        .where(TableOrderTable.order_id.in_(ids))
        .order_by(TableOrderTable.is_primary.desc(), DiningTable.table_number)
    ).all()
    for r in rows:
        out[r.order_id].append({"table_id": r.table_id, "table_number": r.table_number, "area_id": r.area_id,
                                "status": r.status.value, "is_primary": r.is_primary})
    return out


def tables_label(tables: list[dict]) -> str:
    return " + ".join(t["table_number"] for t in tables) or "?"


def item_dict(i: OrderItem, name: str) -> dict[str, Any]:
    billable = 0 if i.item_status in (OI.DA_HUY, OI.TAM_HET) or i.is_complimentary else \
        (i.quantity - i.returned_sealed_qty) * int(i.locked_unit_price) - int(i.item_discount)
    return {"order_item_id": i.order_item_id, "ticket_id": i.ticket_id, "menu_item_id": i.menu_item_id, "name": name,
            "station_id": i.station_id, "quantity": i.quantity, "locked_unit_price": int(i.locked_unit_price),
            "special_note": i.special_note, "item_status": i.item_status.value,
            "returned_sealed_qty": i.returned_sealed_qty, "is_complimentary": i.is_complimentary,
            "item_discount": int(i.item_discount), "line_total": billable,
            "started_at": iso(i.started_at), "ready_at": iso(i.ready_at), "served_at": iso(i.served_at)}


class OrderService:
    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow
        self.s = uow.session
        self.orders = TableOrderRepository(self.s)

    # ------------------------------------------------------------ xem phiên phục vụ (GET /orders/{id})
    def get_order(self, order_id: int) -> dict[str, Any]:
        o = self.orders.get_or_404(order_id)
        tables = order_tables(self.s, [order_id])[order_id]
        tickets = self.s.scalars(select(OrderTicket).where(OrderTicket.order_id == order_id)
                                 .order_by(OrderTicket.ticket_id)).all()
        names = dict(self.s.execute(select(Employee.employee_id, Employee.full_name).where(
            Employee.employee_id.in_({t.created_by for t in tickets} or {0}))).all())
        rows = self.s.execute(
            select(OrderItem, MenuItem.name).join(MenuItem, MenuItem.menu_item_id == OrderItem.menu_item_id)
            .join(OrderTicket).where(OrderTicket.order_id == order_id).order_by(OrderItem.order_item_id)).all()
        by_ticket: dict[int, list] = defaultdict(list)
        for i, name in rows:
            by_ticket[i.ticket_id].append(item_dict(i, name))
        tot = self.orders.totals([order_id]).get(order_id, {})
        return {
            "order_id": o.order_id, "order_code": o.order_code, "status": o.status.value, "guest_count": o.guest_count,
            "opened_at": iso(o.opened_at), "shift_id": o.shift_id, "tables": tables,
            "items_total": tot.get("items_total", 0), "pending_item_lines": tot.get("pending_item_lines", 0),
            "deposit_amount": tot.get("deposit_amount"),
            "tickets": [{"ticket_id": t.ticket_id, "ticket_number": t.ticket_number, "ticket_type": t.ticket_type.value,
                         "priority_level": t.priority_level.value, "sent_at": iso(t.sent_at),
                         "created_by": names.get(t.created_by), "print_status": t.print_status.value,
                         "items": by_ticket.get(t.ticket_id, [])} for t in tickets],
        }

    # ------------------------------------------------------------ UC-08: gửi bếp
    def create_ticket(self, order_id: int, data: TicketCreateIn, key: str, user: CurrentUser) -> tuple[dict, bool]:
        existing = IdempotencyGuard.find_existing(self.s, OrderTicket, key)
        if existing:
            if existing.order_id != order_id:
                raise ConflictError("Mã chống trùng đã dùng cho bàn khác.", code="ERR_IDEMPOTENCY_KEY_REUSED")
            return self._ticket_result(existing), False

        order = self.s.scalar(select(TableOrder).where(TableOrder.order_id == order_id).with_for_update())
        if order is None:
            raise NotFoundError("Không tìm thấy phiên phục vụ.")
        if order.status == TableOrderStatus.PAID:
            raise ConflictError("Bàn đã thanh toán xong, không gọi thêm được.", code="ERR_ORDER_CLOSED")

        menu = {m.menu_item_id: m for m in self.s.scalars(select(MenuItem).where(
            MenuItem.menu_item_id.in_({i.menu_item_id for i in data.items})))}
        unavailable = [i.menu_item_id for i in data.items if i.menu_item_id not in menu or not menu[i.menu_item_id].is_active]
        if unavailable:
            raise ConflictError("Có món đã ngừng bán.", code="ERR_MENU_ITEM_UNAVAILABLE", details={"menu_item_ids": unavailable})
        out = [m for m in menu.values() if m.availability_status == MenuAvailability.OUT_OF_STOCK]
        if out:
            raise ConflictError(f"{', '.join(m.name for m in out)} vừa hết. Mời khách chọn món khác.",
                                code="ERR_MENU_OUT_OF_STOCK",
                                details={"menu_item_ids": [m.menu_item_id for m in out], "names": [m.name for m in out]})

        if order.status == TableOrderStatus.WAITING_PAYMENT:     # khách gọi thêm khi đang chờ tính tiền ⇒ mở lại đơn
            sg.guarded_update(self.s, TableOrder, order.order_id, sg.TABLE_ORDER, [TableOrderStatus.WAITING_PAYMENT],
                              TableOrderStatus.OPEN, values={"waiting_payment_at": None})
            for tid in self.orders.table_ids_of(order.order_id):
                t = self.s.get(DiningTable, tid)
                if t.status == DiningTableStatus.CHO_THANH_TOAN:
                    sg.guarded_update(self.s, DiningTable, tid, sg.DINING_TABLE, [t.status], DiningTableStatus.CO_KHACH)
                    self.s.refresh(t)
                    self.uow.publish(table_event(t, DiningTableStatus.CHO_THANH_TOAN))
            self.s.add(OrderAdjustmentLog(order_id=order.order_id, action_type=AdjustmentAction.REOPEN_ORDER,
                                          performed_by=user.employee_id, reason="Khách gọi thêm khi đang chờ thanh toán"))

        n = self.orders.tickets_count(order.order_id)
        now = clock.now()

        def create() -> OrderTicket:
            t = OrderTicket(order_id=order.order_id, ticket_number=f"T{n + 1:03d}",
                            ticket_type=TicketType(data.ticket_type or ("ADDITIONAL" if n else "INITIAL")),
                            priority_level=PriorityLevel.NORMAL, created_by=user.employee_id, sent_at=now,
                            idempotency_key=key, print_status=TicketPrintStatus.NOT_REQUIRED)
            self.s.add(t)
            self.s.flush()
            for it in data.items:
                m = menu[it.menu_item_id]
                self.s.add(OrderItem(ticket_id=t.ticket_id, menu_item_id=m.menu_item_id, station_id=m.station_id,
                                     quantity=it.quantity, locked_unit_price=m.current_price,
                                     special_note=(it.special_note or "").strip() or None))
            return t

        ticket, created = IdempotencyGuard.run(self.s, OrderTicket, key, create)
        if not created:
            return self._ticket_result(ticket), False
        self.s.flush()
        result = self._ticket_result(ticket)
        tables = order_tables(self.s, [order.order_id])[order.order_id]
        for station, items in result["by_station"].items():
            self.uow.publish(RealtimeEvent(Ev.KDS_TICKET_NEW, (room_kds(station),), {
                "ticket_id": ticket.ticket_id, "ticket_number": ticket.ticket_number, "order_id": order.order_id,
                "table_number": tables_label(tables), "priority_level": ticket.priority_level.value,
                "sent_at": iso(ticket.sent_at), "items": items}))
        if tables:
            self.uow.publish(RealtimeEvent(Ev.TABLE_STATUS_CHANGED, (ROOM_TABLE_MAP, room_area(tables[0]["area_id"])), {
                "table_id": tables[0]["table_id"], "table_number": tables[0]["table_number"], "order_changed": True}))
        waiter = user.full_name
        self.uow.after_commit(lambda: print_fallback_if_kds_offline(ticket.ticket_id, tables_label(tables), waiter))
        self.uow.commit()
        return result, True

    def _ticket_result(self, t: OrderTicket) -> dict[str, Any]:
        rows = self.s.execute(select(OrderItem, MenuItem.name).join(MenuItem, MenuItem.menu_item_id == OrderItem.menu_item_id)
                              .where(OrderItem.ticket_id == t.ticket_id).order_by(OrderItem.order_item_id)).all()
        items = [item_dict(i, name) for i, name in rows]
        by_station: dict[str, list] = defaultdict(list)
        for it in items:
            by_station[it["station_id"]].append({"order_item_id": it["order_item_id"], "name": it["name"],
                                                 "quantity": it["quantity"], "special_note": it["special_note"]})
        return {"ticket_id": t.ticket_id, "ticket_number": t.ticket_number, "ticket_type": t.ticket_type.value,
                "order_id": t.order_id, "sent_at": iso(t.sent_at), "routed_stations": sorted(by_station),
                "items": items, "by_station": dict(by_station)}

    # ------------------------------------------------------------ UC-09: đã bưng ra bàn
    def serve(self, ids: list[int], user: CurrentUser) -> dict[str, Any]:
        now = clock.now()
        orders = set()
        for oid in ids:
            item = self.s.get(OrderItem, oid)
            if item is None:
                raise NotFoundError("Không tìm thấy món.", details={"order_item_id": oid})
            sg.guarded_update(self.s, OrderItem, oid, sg.ORDER_ITEM, [OI.SAN_SANG], OI.DA_PHUC_VU,
                              values={"served_at": now}, code="ERR_ITEM_NOT_READY",
                              message="Món chưa xong hoặc đã được bưng ra.")
            orders.add(self.s.get(OrderTicket, item.ticket_id).order_id)
        for tables in order_tables(self.s, orders).values():
            if tables:
                self.uow.publish(RealtimeEvent(Ev.TABLE_STATUS_CHANGED, (ROOM_TABLE_MAP, room_area(tables[0]["area_id"])), {
                    "table_id": tables[0]["table_id"], "table_number": tables[0]["table_number"], "order_changed": True}))
        self.uow.commit()
        return {"served": ids}

    # ------------------------------------------------------------ UC-10: hủy / sửa món chờ chế biến
    def _load_item(self, order_item_id: int) -> tuple[OrderItem, OrderTicket, str]:
        row = self.s.execute(select(OrderItem, OrderTicket, MenuItem.name).join(OrderTicket)
                             .join(MenuItem, MenuItem.menu_item_id == OrderItem.menu_item_id)
                             .where(OrderItem.order_item_id == order_item_id)).first()
        if row is None:
            raise NotFoundError("Không tìm thấy món.")
        order = self.s.get(TableOrder, row[1].order_id)
        if order.status == TableOrderStatus.PAID:
            raise ConflictError("Bàn đã thanh toán xong.", code="ERR_ORDER_CLOSED")
        return row[0], row[1], row[2]

    def _kds_notice(self, item: OrderItem, ticket: OrderTicket, name: str, action: str) -> None:
        tables = order_tables(self.s, [ticket.order_id])[ticket.order_id]
        self.uow.publish(RealtimeEvent(Ev.KDS_ITEM_UPDATED, (room_kds(item.station_id),), {
            "order_item_id": item.order_item_id, "ticket_id": ticket.ticket_id, "ticket_number": ticket.ticket_number,
            "table_number": tables_label(tables), "name": name, "quantity": item.quantity, "action": action}))
        if tables:
            self.uow.publish(RealtimeEvent(Ev.TABLE_STATUS_CHANGED, (ROOM_TABLE_MAP, room_area(tables[0]["area_id"])), {
                "table_id": tables[0]["table_id"], "table_number": tables[0]["table_number"], "order_changed": True}))

    def cancel_item(self, order_item_id: int, user: CurrentUser, reason: str | None = None) -> dict[str, Any]:
        item, ticket, name = self._load_item(order_item_id)
        sg.guarded_update(self.s, OrderItem, order_item_id, sg.ORDER_ITEM, [OI.CHO_CHE_BIEN], OI.DA_HUY,
                          values={"cancelled_at": clock.now()}, code="ERR_ITEM_ALREADY_PREPARING",
                          message="Bếp đã bắt đầu làm món này nên không hủy được. Nếu khách phàn nàn, hãy dùng Báo sự cố.")
        self.s.add(OrderAdjustmentLog(order_id=ticket.order_id, order_item_id=order_item_id,
                                      action_type=AdjustmentAction.CANCEL_ITEM, quantity=item.quantity,
                                      performed_by=user.employee_id, reason=reason or "Khách đổi ý"))
        self.s.refresh(item)
        self._kds_notice(item, ticket, name, "CANCELLED")
        self.uow.commit()
        return item_dict(item, name)

    def modify_item(self, order_item_id: int, data: ItemModifyIn, user: CurrentUser) -> dict[str, Any]:
        item, ticket, name = self._load_item(order_item_id)
        values = data.model_dump(exclude_unset=True, exclude={"reason"})
        if not values:
            return item_dict(item, name)
        res = self.s.execute(update(OrderItem).where(OrderItem.order_item_id == order_item_id,
                                                     OrderItem.item_status == OI.CHO_CHE_BIEN)
                             .values(version=OrderItem.version + 1, **values))
        if res.rowcount == 0:
            raise ConflictError("Bếp đã bắt đầu làm món này nên không sửa được.", code="ERR_ITEM_ALREADY_PREPARING",
                                details={"current_status": item.item_status.value})
        self.s.add(OrderAdjustmentLog(order_id=ticket.order_id, order_item_id=order_item_id,
                                      action_type=AdjustmentAction.MODIFY_ITEM, quantity=values.get("quantity"),
                                      performed_by=user.employee_id, reason=data.reason or "Sửa theo yêu cầu khách"))
        self.s.refresh(item)
        self._kds_notice(item, ticket, name, "MODIFIED")
        self.uow.commit()
        return item_dict(item, name)


# ================================================================ in phiếu bếp dự phòng khi KDS mất kết nối
def print_fallback_if_kds_offline(ticket_id: int, table_label: str, waiter_name: str) -> None:
    """Chạy sau commit: trạm nào không có màn hình KDS đang kết nối ⇒ in BM-03 cho phần món của trạm đó."""
    from app.infra.subsystems.realtime.manager import manager

    session = dbmod.SessionLocal()
    try:
        ticket = session.get(OrderTicket, ticket_id)
        rows = session.execute(select(OrderItem, MenuItem.name).join(MenuItem, MenuItem.menu_item_id == OrderItem.menu_item_id)
                               .where(OrderItem.ticket_id == ticket_id)).all()
        by_station: dict[str, list] = defaultdict(list)
        for i, name in rows:
            by_station[i.station_id].append((i.quantity, name, i.special_note))
        statuses = []
        for station, items in by_station.items():
            if manager.room_members(room_kds(station)):
                continue
            res = registry.get_printer().print_kitchen_ticket(KitchenTicketDTO(
                ticket.ticket_number, table_label, station, ticket.sent_at, items,
                is_remake=ticket.ticket_type == TicketType.REMAKE_0VND, waiter_name=waiter_name))
            statuses.append(res.success)
            log.info("kds_offline_fallback_print", ticket_id=ticket_id, station=station, success=res.success)
        if statuses:
            ticket.print_status = TicketPrintStatus.PRINTED if all(statuses) else TicketPrintStatus.PRINT_FAILED
            session.commit()
    finally:
        session.close()


# ================================================================ UC-13: KDS
class KdsService:
    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow
        self.s = uow.session

    def queue(self, station: str, view: str = "ticket") -> dict[str, Any]:
        now = clock.now()
        recent = now - timedelta(minutes=10)
        rows = self.s.execute(
            select(OrderItem, OrderTicket, MenuItem.name)
            .join(OrderTicket, OrderTicket.ticket_id == OrderItem.ticket_id)
            .join(MenuItem, MenuItem.menu_item_id == OrderItem.menu_item_id)
            .where(OrderItem.station_id == station,
                   (OrderItem.item_status.in_(PENDING))
                   | ((OrderItem.item_status == OI.DA_HUY) & (OrderItem.cancelled_at >= recent)
                      & (OrderItem.started_at.is_(None))))
            .order_by(OrderTicket.priority_level.desc(), OrderTicket.sent_at, OrderItem.order_item_id)
        ).all()
        tables = order_tables(self.s, {t.order_id for _, t, _ in rows})
        all_day: dict[str, int] = defaultdict(int)
        for i, _, name in rows:
            if i.item_status in PENDING:
                all_day[name] += i.quantity
        base = {"station_id": station, "station_name": STATION_VI.get(station, station), "server_time": iso(now),
                "all_day_totals": [{"name": k, "quantity": v} for k, v in sorted(all_day.items(), key=lambda x: -x[1])]}

        if view == "aggregate":
            groups: dict[int, dict] = {}
            notes = []
            for i, t, name in rows:
                if i.item_status not in PENDING:
                    continue
                g = groups.setdefault(i.menu_item_id, {"menu_item_id": i.menu_item_id, "name": name, "total": 0, "tables": {}})
                g["total"] += i.quantity
                label = tables_label(tables[t.order_id])
                e = g["tables"].setdefault((t.order_id, label), {"order_id": t.order_id, "table_number": label,
                                                                  "quantity": 0, "order_item_ids": [], "sent_at": t.sent_at})
                e["quantity"] += i.quantity
                e["order_item_ids"].append(i.order_item_id)
                e["sent_at"] = min(e["sent_at"], t.sent_at)
                if i.special_note:
                    notes.append({"table_number": label, "name": name, "note": i.special_note})
            out = []
            for g in sorted(groups.values(), key=lambda g: min(e["sent_at"] for e in g["tables"].values())):
                entries = sorted(g["tables"].values(), key=lambda e: e["sent_at"])
                out.append({**{k: g[k] for k in ("menu_item_id", "name", "total")},
                            "tables": [{**e, "sent_at": iso(e["sent_at"]),
                                        "waited_minutes": int((now - e["sent_at"]).total_seconds() // 60)} for e in entries]})
            return {**base, "view": "aggregate", "drinks": out, "notes": notes}

        tickets: dict[int, dict] = {}
        for i, t, name in rows:
            tk = tickets.setdefault(t.ticket_id, {
                "ticket_id": t.ticket_id, "ticket_number": t.ticket_number, "order_id": t.order_id,
                "ticket_type": t.ticket_type.value, "priority_level": t.priority_level.value,
                "table_number": tables_label(tables[t.order_id]), "sent_at": iso(t.sent_at),
                "waited_minutes": int((now - t.sent_at).total_seconds() // 60), "items": []})
            tk["items"].append({"order_item_id": i.order_item_id, "name": name, "quantity": i.quantity,
                                "special_note": i.special_note, "item_status": i.item_status.value})
        return {**base, "view": "ticket", "tickets": list(tickets.values())}

    def update_status(self, ids: list[int], target: str, user: CurrentUser) -> dict[str, Any]:
        now = clock.now()
        target_s = OI(target)
        ready: list[OrderItem] = []
        for oid in dict.fromkeys(ids):
            item = self.s.get(OrderItem, oid)
            if item is None:
                raise NotFoundError("Không tìm thấy món.", details={"order_item_id": oid})
            self.s.refresh(item)
            if item.item_status == target_s:
                continue                                    # bấm lại: bỏ qua (idempotent)
            if target_s == OI.SAN_SANG and item.item_status == OI.CHO_CHE_BIEN:   # quầy bia: 1 chạm "đã rót"
                sg.guarded_update(self.s, OrderItem, oid, sg.ORDER_ITEM, [OI.CHO_CHE_BIEN], OI.DANG_CHUAN_BI,
                                  values={"started_at": now})
                self.s.refresh(item)
            src = OI.CHO_CHE_BIEN if target_s == OI.DANG_CHUAN_BI else OI.DANG_CHUAN_BI
            values = {"started_at": now} if target_s == OI.DANG_CHUAN_BI else {"ready_at": now}
            sg.guarded_update(self.s, OrderItem, oid, sg.ORDER_ITEM, [src], target_s, values=values,
                              code="ERR_INVALID_STATE_TRANSITION",
                              message="Món đã bị hủy hoặc đổi trạng thái trên thiết bị khác.")
            self.s.refresh(item)
            if target_s == OI.SAN_SANG:
                ready.append(item)
        if ready:
            self._route_ready(ready)
        self.uow.commit()
        return {"updated": ids, "target_status": target}

    def _route_ready(self, items: list[OrderItem]) -> None:
        """NFR-FUNC-04: báo món xong tới Chạy bàn ĐÃ NHẬN CA của khu chứa bàn; không có ai ⇒ báo Quản lý."""
        shift = ShiftRepository(self.s).current(clock.now())
        by_order: dict[int, list[OrderItem]] = defaultdict(list)
        for i in items:
            by_order[self.s.get(OrderTicket, i.ticket_id).order_id].append(i)
        tables = order_tables(self.s, by_order)
        names = dict(self.s.execute(select(MenuItem.menu_item_id, MenuItem.name).where(
            MenuItem.menu_item_id.in_({i.menu_item_id for i in items}))).all())
        for order_id, its in by_order.items():
            ts = tables[order_id]
            if not ts:
                continue
            primary = ts[0]
            label = tables_label(ts)
            payload = {"order_id": order_id, "table_id": primary["table_id"], "table_number": label,
                       "items": [{"order_item_id": i.order_item_id, "name": names[i.menu_item_id], "quantity": i.quantity}
                                 for i in its]}
            waiters = ShiftAssignmentRepository(self.s).routing_waiters_for_area(primary["area_id"], shift.shift_id) if shift else []
            text = f"Bàn {label}: " + ", ".join(f"{i.quantity} {names[i.menu_item_id]}" for i in its) + " đã xong"
            for w in waiters:
                self.s.add(Notification(recipient_employee_id=w, type=NotificationType.ITEM_READY,
                                        table_id=primary["table_id"], message=text[:255]))
            rooms = (room_area(primary["area_id"]), ROOM_TABLE_MAP) + (() if waiters else (ROOM_MANAGER,))
            self.uow.publish(RealtimeEvent(Ev.ITEM_READY_ALERT, rooms, {**payload, "message": text,
                                                                         "no_waiter_on_duty": not waiters}))

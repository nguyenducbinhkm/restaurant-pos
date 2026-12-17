"""PKG-3 — Ngoại lệ phục vụ (Giai đoạn 9).

UC-12 Báo hết món (MenuAvailabilityController): KDS/Quản lý đánh dấu TẠM HẾT ⇒ khóa gọi món toàn hệ thống (≤ 3 giây),
       các dòng món còn "Chờ chế biến" của món đó chuyển TAM_HET (không tính tiền) và báo Chạy bàn khu liên quan.
UC-11 Sự cố phục vụ (IncidentController): mức nhẹ ⇒ phát ngay phiếu làm lại 0đ ưu tiên; mức nghiêm trọng ⇒ chờ Quản lý
       duyệt giảm giá / hủy món đã ra / tặng món — mọi quyết định tiền đều ghi nhật ký kiểm toán bất biến.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any

from sqlalchemy import select

from app.db import UnitOfWork
from app.domain import state_guards as sg
from app.domain.enums import (
    AuditAction,
    IncidentSeverity,
    IncidentStatus,
    IncidentType,
    MenuAvailability,
    NotificationType,
    OrderItemStatus,
    PriorityLevel,
    ResolutionType,
    TableOrderStatus,
    TicketPrintStatus,
    TicketType,
)
from app.domain.models import (
    Employee,
    MenuItem,
    Notification,
    OrderItem,
    OrderTicket,
    ServiceIncident,
    TableOrder,
)
from app.domain.repositories import ShiftAssignmentRepository, ShiftRepository, TableOrderRepository
from app.infra.audit import AuditLogService
from app.infra.clock import clock, iso
from app.infra.errors import BadRequestError, ConflictError, NotFoundError
from app.infra.security import CurrentUser
from app.infra.subsystems.realtime.events import (
    ROOM_ALL,
    ROOM_CASHIER,
    ROOM_MANAGER,
    ROOM_TABLE_MAP,
    Ev,
    RealtimeEvent,
    room_area,
    room_kds,
)
from app.modules.pkg3_order_kds.schemas import IncidentCreateIn, IncidentDecisionIn
from app.modules.pkg3_order_kds.service import order_tables, tables_label

OI = OrderItemStatus
TYPE_VI = {"WRONG_ITEM": "Sai món", "MISSING_QTY": "Thiếu món", "DELAYED": "Ra chậm", "POOR_QUALITY": "Chất lượng kém",
           "OTHER": "Khác"}
BILLED_OUT = (OI.DA_HUY, OI.TAM_HET)


class ExceptionService:
    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow
        self.s = uow.session

    # ================================================================ UC-12: báo hết / mở bán lại
    def set_availability(self, menu_item_id: int, status: str, user: CurrentUser) -> dict[str, Any]:
        m = self.s.get(MenuItem, menu_item_id)
        if m is None or not m.is_active:
            raise NotFoundError("Không tìm thấy món đang kinh doanh.")
        target = MenuAvailability(status)
        affected: list[dict] = []
        if m.availability_status != target:
            m.availability_status = target
            m.updated_at = clock.now()
        if target == MenuAvailability.OUT_OF_STOCK:
            rows = self.s.execute(select(OrderItem, OrderTicket.order_id).join(OrderTicket)
                                  .where(OrderItem.menu_item_id == menu_item_id, OrderItem.item_status == OI.CHO_CHE_BIEN)).all()
            by_order: dict[int, int] = defaultdict(int)
            for item, order_id in rows:
                sg.guarded_update(self.s, OrderItem, item.order_item_id, sg.ORDER_ITEM, [OI.CHO_CHE_BIEN], OI.TAM_HET,
                                  code="ERR_ITEM_ALREADY_PREPARING", message="Món vừa được bếp nhận làm.")
                by_order[order_id] += item.quantity
            tables = order_tables(self.s, by_order)
            shift = ShiftRepository(self.s).current(clock.now())
            for order_id, qty in by_order.items():
                ts = tables[order_id]
                if not ts:
                    continue
                label = tables_label(ts)
                affected.append({"order_id": order_id, "table_id": ts[0]["table_id"], "table_number": label, "quantity": qty})
                msg = f"Bàn {label}: {m.name} vừa hết — mời khách đổi món"
                waiters = ShiftAssignmentRepository(self.s).routing_waiters_for_area(ts[0]["area_id"], shift.shift_id) if shift else []
                for w in waiters:
                    self.s.add(Notification(recipient_employee_id=w, type=NotificationType.ITEM_OUT_OF_STOCK,
                                            table_id=ts[0]["table_id"], message=msg[:255]))
                self.uow.publish(RealtimeEvent(Ev.TABLE_STATUS_CHANGED, (ROOM_TABLE_MAP, room_area(ts[0]["area_id"])), {
                    "table_id": ts[0]["table_id"], "table_number": ts[0]["table_number"], "order_changed": True}))
        self.uow.publish(RealtimeEvent(Ev.MENU_OUT_OF_STOCK, (ROOM_ALL,), {
            "menu_item_id": m.menu_item_id, "name": m.name, "availability_status": target.value,
            "reported_by": user.full_name, "affected": affected}))
        self.uow.commit()
        return {"menu_item_id": m.menu_item_id, "name": m.name, "availability_status": target.value, "affected": affected}

    # ================================================================ UC-11: báo sự cố
    def report(self, data: IncidentCreateIn, user: CurrentUser) -> dict[str, Any]:
        o = TableOrderRepository(self.s).get_or_404(data.order_id)
        if o.status == TableOrderStatus.PAID:
            raise ConflictError("Bàn đã thanh toán xong.", code="ERR_ORDER_CLOSED")
        item = None
        if data.order_item_id is not None:
            item = self.s.get(OrderItem, data.order_item_id)
            if item is None or self.s.get(OrderTicket, item.ticket_id).order_id != o.order_id:
                raise NotFoundError("Món không thuộc bàn này.")
        inc = ServiceIncident(order_id=o.order_id, order_item_id=data.order_item_id,
                              incident_type=IncidentType(data.incident_type), severity=IncidentSeverity(data.severity),
                              description=data.description, reported_by=user.employee_id, status=IncidentStatus.OPEN)
        self.s.add(inc)
        self.s.flush()
        tables = order_tables(self.s, [o.order_id])[o.order_id]
        label = tables_label(tables)
        if inc.severity == IncidentSeverity.MINOR:
            if item is None:
                raise BadRequestError("Chọn món cần làm lại.", code="ERR_VALIDATION")
            ticket = self._remake(o, item, data.quantity or item.quantity, data.incident_type, user, label)
            inc.resolution_type = ResolutionType.REMAKE_0VND
            inc.remake_ticket_id = ticket.ticket_id
            inc.status = IncidentStatus.RESOLVED
            inc.resolved_at = clock.now()
        else:
            self.uow.publish(RealtimeEvent(Ev.INCIDENT_PENDING_APPROVAL, (ROOM_MANAGER,), {
                "incident_id": inc.incident_id, "order_id": o.order_id, "table_number": label,
                "incident_type": inc.incident_type.value, "type_label": TYPE_VI[inc.incident_type.value],
                "item_name": self._item_name(item), "description": inc.description, "reported_by": user.full_name,
                "message": f"Bàn {label}: {TYPE_VI[inc.incident_type.value]}{' — ' + self._item_name(item) if item else ''} — mời Quản lý xử lý"}))
        self.uow.commit()
        return self._dto(inc)

    def _item_name(self, item: OrderItem | None) -> str | None:
        return None if item is None else self.s.scalar(select(MenuItem.name).where(MenuItem.menu_item_id == item.menu_item_id))

    def _remake(self, o: TableOrder, item: OrderItem, qty: int, itype: str, user: CurrentUser, label: str) -> OrderTicket:
        """Phiếu làm lại 0đ, ưu tiên cao — bếp thấy nhãn LÀM LẠI – ƯU TIÊN."""
        if o.status != TableOrderStatus.OPEN:
            raise ConflictError("Bàn đang chờ thanh toán — mở lại đơn (gọi thêm) trước khi làm lại món.",
                                code="ERR_ORDER_NOT_OPEN")
        now = clock.now()
        n = TableOrderRepository(self.s).tickets_count(o.order_id)
        t = OrderTicket(order_id=o.order_id, ticket_number=f"T{n + 1:03d}", ticket_type=TicketType.REMAKE_0VND,
                        priority_level=PriorityLevel.URGENT, created_by=user.employee_id, sent_at=now,
                        print_status=TicketPrintStatus.NOT_REQUIRED)
        self.s.add(t)
        self.s.flush()
        name = self._item_name(item)
        new = OrderItem(ticket_id=t.ticket_id, menu_item_id=item.menu_item_id, station_id=item.station_id, quantity=qty,
                        locked_unit_price=0, special_note=f"LÀM LẠI — {TYPE_VI[itype]}")
        self.s.add(new)
        self.s.flush()
        self.uow.publish(RealtimeEvent(Ev.KDS_TICKET_NEW, (room_kds(item.station_id),), {
            "ticket_id": t.ticket_id, "ticket_number": t.ticket_number, "order_id": o.order_id, "table_number": label,
            "priority_level": PriorityLevel.URGENT.value, "ticket_type": TicketType.REMAKE_0VND.value, "sent_at": iso(now),
            "items": [{"order_item_id": new.order_item_id, "name": name, "quantity": qty, "special_note": new.special_note}]}))
        return t

    # ================================================================ Quản lý xem & duyệt
    def list(self, status: str = "OPEN") -> list[dict]:
        rows = self.s.scalars(select(ServiceIncident).where(ServiceIncident.status == IncidentStatus(status))
                              .order_by(ServiceIncident.created_at.desc()).limit(100)).all()
        return [self._dto(i) for i in rows]

    def decide(self, incident_id: int, data: IncidentDecisionIn, user: CurrentUser) -> dict[str, Any]:
        inc = self.s.scalar(select(ServiceIncident).where(ServiceIncident.incident_id == incident_id).with_for_update())
        if inc is None:
            raise NotFoundError("Không tìm thấy sự cố.")
        if inc.status != IncidentStatus.OPEN:
            raise ConflictError("Sự cố đã được xử lý.", code="ERR_INCIDENT_RESOLVED")
        o = self.s.get(TableOrder, inc.order_id)
        if o.status == TableOrderStatus.PAID:
            raise ConflictError("Bàn đã thanh toán — không điều chỉnh được nữa.", code="ERR_ORDER_CLOSED")
        now = clock.now()
        inc.approved_by = user.employee_id
        inc.status = IncidentStatus.RESOLVED
        inc.resolved_at = now
        if data.decision == "REJECT":
            inc.description = ((inc.description or "") + f" | Quản lý từ chối: {data.note or ''}")[:500]
            self.uow.commit()
            return self._dto(inc)
        if data.resolution_type is None:
            raise BadRequestError("Chọn cách xử lý.", code="ERR_VALIDATION")
        rtype = ResolutionType(data.resolution_type)
        item = self.s.get(OrderItem, inc.order_item_id) if inc.order_item_id else None
        if rtype in (ResolutionType.VOID_ITEM, ResolutionType.COMPLIMENTARY, ResolutionType.REMAKE_0VND) and item is None:
            raise BadRequestError("Cách xử lý này cần sự cố gắn với 1 món.", code="ERR_VALIDATION")
        reason = data.note or f"{TYPE_VI[inc.incident_type.value]} — sự cố #{inc.incident_id}"
        value = 0
        if rtype == ResolutionType.DISCOUNT:
            if not data.discount_percent:
                raise BadRequestError("Nhập phần trăm giảm.", code="ERR_VALIDATION")
            targets = [item] if item else [i for i in self._order_items(o.order_id)]
            before = {}
            for it in targets:
                if it.item_status in BILLED_OUT or it.is_complimentary:
                    continue
                gross = (it.quantity - it.returned_sealed_qty) * int(it.locked_unit_price)
                add = min(gross - int(it.item_discount), round(gross * data.discount_percent / 100))
                before[it.order_item_id] = int(it.item_discount)
                it.item_discount = int(it.item_discount) + max(0, add)
                it.version += 1
                value += max(0, add)
            AuditLogService.write_immutable(self.s, AuditAction.APPROVE_DISCOUNT, target_entity="service_incidents",
                                            target_id=inc.incident_id, actor_id=inc.reported_by, approver_id=user.employee_id,
                                            before={"item_discount": before},
                                            after={"percent": data.discount_percent, "amount": value}, reason=reason)
        elif rtype == ResolutionType.VOID_ITEM:
            gross = (item.quantity - item.returned_sealed_qty) * int(item.locked_unit_price)
            value = gross - int(item.item_discount)
            AuditLogService.write_immutable(self.s, AuditAction.VOID_SERVED_ITEM, target_entity="order_items",
                                            target_id=item.order_item_id, actor_id=inc.reported_by, approver_id=user.employee_id,
                                            before={"item_discount": int(item.item_discount)}, after={"item_discount": gross},
                                            reason=reason)
            item.item_discount = gross
            item.version += 1
        elif rtype == ResolutionType.COMPLIMENTARY:
            value = (item.quantity - item.returned_sealed_qty) * int(item.locked_unit_price) - int(item.item_discount)
            AuditLogService.write_immutable(self.s, AuditAction.COMP_ITEM, target_entity="order_items",
                                            target_id=item.order_item_id, actor_id=inc.reported_by, approver_id=user.employee_id,
                                            before={"is_complimentary": False}, after={"is_complimentary": True}, reason=reason)
            item.is_complimentary = True
            item.version += 1
        else:
            label = tables_label(order_tables(self.s, [o.order_id])[o.order_id])
            inc.remake_ticket_id = self._remake(o, item, item.quantity, inc.incident_type.value, user, label).ticket_id
        inc.resolution_type = rtype
        inc.adjustment_value = max(0, value)
        tables = order_tables(self.s, [o.order_id])[o.order_id]
        if tables:
            self.uow.publish(RealtimeEvent(Ev.TABLE_STATUS_CHANGED, (ROOM_TABLE_MAP, ROOM_CASHIER, room_area(tables[0]["area_id"])), {
                "table_id": tables[0]["table_id"], "table_number": tables[0]["table_number"], "order_changed": True}))
        self.uow.commit()
        return self._dto(inc)

    def _order_items(self, order_id: int) -> list[OrderItem]:
        return list(self.s.scalars(select(OrderItem).join(OrderTicket).where(OrderTicket.order_id == order_id)))

    def _dto(self, i: ServiceIncident) -> dict[str, Any]:
        self.s.refresh(i)
        item = self.s.get(OrderItem, i.order_item_id) if i.order_item_id else None
        names = dict(self.s.execute(select(Employee.employee_id, Employee.full_name).where(
            Employee.employee_id.in_([x for x in (i.reported_by, i.approved_by) if x]))).all())
        o = self.s.get(TableOrder, i.order_id)
        tot = TableOrderRepository(self.s).totals([i.order_id]).get(i.order_id, {})
        return {
            "incident_id": i.incident_id, "order_id": i.order_id, "order_status": o.status.value,
            "table_number": tables_label(order_tables(self.s, [i.order_id])[i.order_id]),
            "order_item_id": i.order_item_id, "item_name": self._item_name(item),
            "item_quantity": item.quantity if item else None,
            "item_amount": (item.quantity - item.returned_sealed_qty) * int(item.locked_unit_price) if item else None,
            "order_total": tot.get("items_total", 0),
            "incident_type": i.incident_type.value, "type_label": TYPE_VI[i.incident_type.value],
            "severity": i.severity.value, "status": i.status.value,
            "resolution_type": i.resolution_type.value if i.resolution_type else None,
            "adjustment_value": int(i.adjustment_value or 0), "description": i.description,
            "reported_by": names.get(i.reported_by), "approved_by": names.get(i.approved_by) if i.approved_by else None,
            "remake_ticket_id": i.remake_ticket_id, "created_at": iso(i.created_at), "resolved_at": iso(i.resolved_at),
        }

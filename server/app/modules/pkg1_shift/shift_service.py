"""PKG-1 — UC-02 Nhận ca & nhận khu vực phụ trách (ShiftReceiveController).

Nhận ca ⇒ `shift_assignments.notification_routing_active = 1`, `handover_status = ACTIVE`; từ thời điểm này
thông báo "món đã xong" của khu được định tuyến tới đúng nhân viên (NFR-FUNC-04) và thiết bị vào phòng `area:{id}`.
Ghi chú bàn giao gần nhất của ca trước được đánh dấu đã nhận.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import select

from app.db import UnitOfWork
from app.domain.enums import DiningTableStatus, HandoverStatus, ShiftStatus
from app.domain.models import Area, DiningTable, Employee, HandoverNote, ShiftAssignment, UserSession
from app.domain.repositories import ShiftRepository, TableOrderRepository
from app.infra.clock import clock, iso
from app.infra.errors import ConflictError, NotFoundError
from app.infra.security import CurrentUser


class ShiftReceiveService:
    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow
        self.s = uow.session

    def _assignments(self, employee_id: int, shift_id: int) -> list[tuple[ShiftAssignment, Area]]:
        return list(self.s.execute(
            select(ShiftAssignment, Area).join(Area, Area.area_id == ShiftAssignment.area_id)
            .where(ShiftAssignment.employee_id == employee_id, ShiftAssignment.shift_id == shift_id,
                   ShiftAssignment.is_active.is_(True))
            .order_by(Area.display_order)).tuples())

    def receive_info(self, user: CurrentUser) -> dict[str, Any]:
        now = clock.now()
        shift = ShiftRepository(self.s).current(now)
        if shift is None:
            return {"shift": None, "received": False, "areas": []}
        rows = self._assignments(user.employee_id, shift.shift_id)
        orders_repo = TableOrderRepository(self.s)
        areas = []
        for a, area in rows:
            tables = self.s.scalars(select(DiningTable).where(
                DiningTable.area_id == area.area_id, DiningTable.is_active.is_(True)).order_by(DiningTable.table_number)).all()
            busy = [t for t in tables if t.status in (DiningTableStatus.CO_KHACH, DiningTableStatus.CHO_THANH_TOAN,
                                                      DiningTableStatus.CHO_DON)]
            orders = orders_repo.active_orders_by_tables([t.table_id for t in busy])
            note = self.s.execute(
                select(HandoverNote, Employee.full_name).join(Employee, Employee.employee_id == HandoverNote.from_employee_id)
                .where(HandoverNote.area_id == area.area_id, HandoverNote.shift_id != shift.shift_id)
                .order_by(HandoverNote.created_at.desc()).limit(1)).first()
            areas.append({
                "area_id": area.area_id, "area_name": area.area_name, "table_count": len(tables),
                "handover_status": a.handover_status.value,
                "busy_tables": [{"table_id": t.table_id, "table_number": t.table_number, "status": t.status.value,
                                 "guest_count": orders[t.table_id].guest_count if t.table_id in orders else None,
                                 "opened_at": iso(orders[t.table_id].opened_at) if t.table_id in orders else None}
                                for t in busy],
                "handover_note": None if not note else {
                    "from": note[1], "created_at": iso(note[0].created_at),
                    "pending_items_summary": note[0].pending_items_summary, "special_notes": note[0].special_notes},
            })
        return {
            "shift": {"shift_id": shift.shift_id, "shift_name": shift.shift_name, "start_time": iso(shift.start_time),
                      "end_time": iso(shift.end_time), "status": shift.status.value},
            "received": bool(rows) and all(a.notification_routing_active for a, _ in rows),
            "areas": areas,
        }

    def receive(self, shift_id: int, user: CurrentUser) -> dict[str, Any]:
        shift = ShiftRepository(self.s).get_or_404(shift_id)
        if shift.status != ShiftStatus.OPEN:
            raise ConflictError("Ca này không còn mở.", code="ERR_SHIFT_NOT_OPEN")
        now = clock.now()
        if not (shift.start_time - timedelta(minutes=60) <= now < shift.end_time):
            raise ConflictError("Chưa tới giờ nhận ca (được nhận trước tối đa 60 phút).", code="ERR_SHIFT_NOT_STARTED")
        rows = self._assignments(user.employee_id, shift_id)
        if not rows:
            raise NotFoundError("Bạn chưa được phân khu trong ca này. Liên hệ Quản lý.", code="ERR_NO_ASSIGNMENT")
        area_ids = []
        for a, area in rows:
            area_ids.append(area.area_id)
            if not a.notification_routing_active:
                a.notification_routing_active = True
                a.handover_status = HandoverStatus.ACTIVE
                a.accepted_at = now
        # Gắn phiên đăng nhập hiện tại vào ca (để thu hồi khi chốt ca — UC-03)
        us = self.s.get(UserSession, user.session_id)
        if us and us.shift_id != shift_id:
            us.shift_id = shift_id
        # Đánh dấu đã nhận ghi chú bàn giao gần nhất của các khu
        for note in self.s.scalars(select(HandoverNote).where(
                HandoverNote.area_id.in_(area_ids), HandoverNote.shift_id != shift_id,
                HandoverNote.acknowledged_at.is_(None))):
            note.acknowledged_at, note.to_employee_id = now, user.employee_id
        self.s.flush()

        def _refresh() -> None:
            from app.infra.subsystems.realtime.router import refresh_employee_rooms
            refresh_employee_rooms(user.employee_id)

        self.uow.after_commit(_refresh)
        self.uow.commit()
        return self.receive_info(user)


__all__ = ["ShiftReceiveService"]

"""PKG-2 Service — Giai đoạn 5: UC-05 Sơ đồ & theo dõi nhiều bàn (TableMapController),
UC-06 Bố trí, ghép, chuyển, tách bàn (TableAssignmentController).

Kiểm soát tranh chấp (NFR-REL-03): mọi thay đổi trạng thái bàn dùng `guarded_update` với `version` khách gửi lên
⇒ 2 nhân viên cùng thao tác 1 bàn thì chỉ 1 người thành công, người còn lại nhận 409 ERR_TABLE_VERSION_MISMATCH.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import select, update

from app.db import UnitOfWork
from app.domain import state_guards as sg
from app.domain.enums import DiningTableStatus, RoleId, TableOrderStatus
from app.domain.models import DiningTable, Shift, ShiftAssignment, TableOrder, TableOrderTable
from app.domain.repositories import (
    AreaRepository,
    DiningTableRepository,
    ReservationLookupRepository,
    ShiftRepository,
    SystemConfigRepository,
    TableOrderRepository,
)
from app.infra.clock import clock, iso
from app.infra.errors import BadRequestError, ConflictError, NotFoundError
from app.infra.security import CurrentUser
from app.infra.subsystems.realtime.events import ROOM_TABLE_MAP, Ev, RealtimeEvent, room_area, room_kds
from app.modules.pkg2_table.schemas import TableAction, TableActionRequest

T = DiningTableStatus
OCCUPIED = (T.CO_KHACH, T.CHO_THANH_TOAN)


def table_event(t: DiningTable, from_status: T) -> RealtimeEvent:
    return RealtimeEvent(Ev.TABLE_STATUS_CHANGED, (ROOM_TABLE_MAP, room_area(t.area_id)), {
        "table_id": t.table_id, "table_number": t.table_number, "area_id": t.area_id,
        "from": from_status.value, "to": t.status.value, "version": t.version})


class TableMapService:
    """UC-05 — sơ đồ bàn thời gian thực kèm 3 mức ưu tiên (NV12) và nhãn lịch đặt."""

    def __init__(self, uow: UnitOfWork) -> None:
        self.s = uow.session

    def table_map(self, user: CurrentUser, area_id: int | None = None) -> dict[str, Any]:
        now = clock.now()
        cfg = SystemConfigRepository(self.s).active()
        shift = ShiftRepository(self.s).current(now)
        areas = AreaRepository(self.s).all_ordered(active_only=True)
        tables = [t for t in DiningTableRepository(self.s).by_area(area_id, active_only=True)
                  if t.area_id in {a.area_id for a in areas}]
        table_ids = [t.table_id for t in tables]

        orders_repo = TableOrderRepository(self.s)
        orders = orders_repo.active_orders_by_tables(table_ids)
        order_ids = {o.order_id for o in orders.values()}
        totals = orders_repo.totals(order_ids)
        signals = orders_repo.kitchen_signals(order_ids, wait_threshold=now - timedelta(minutes=cfg.kds_warn_yellow_min))
        primary = {r.order_id: r.table_id for r in self.s.execute(
            select(TableOrderTable.order_id, TableOrderTable.table_id)
            .where(TableOrderTable.order_id.in_(order_ids or [0]), TableOrderTable.is_primary.is_(True)))}

        day_end = now.replace(hour=23, minute=59, second=59)
        res_repo = ReservationLookupRepository(self.s)
        upcoming = res_repo.upcoming_by_tables(table_ids, now - timedelta(minutes=cfg.no_show_grace_min), day_end)

        my_area_ids: list[int] | None = None
        routing_on = False
        if user.role == RoleId.WAITER and shift:
            rows = self.s.execute(select(ShiftAssignment.area_id, ShiftAssignment.notification_routing_active).where(
                ShiftAssignment.employee_id == user.employee_id, ShiftAssignment.shift_id == shift.shift_id,
                ShiftAssignment.is_active.is_(True))).all()
            my_area_ids = [r.area_id for r in rows]
            routing_on = any(r.notification_routing_active for r in rows)

        out_tables = []
        for t in tables:
            o = orders.get(t.table_id)
            order_info = None
            priority, reason = None, None
            if o:
                tot = totals.get(o.order_id, {})
                sig = signals.get(o.order_id, {"tickets": 0, "ready": 0, "late": 0, "oldest_pending": None})
                order_info = {
                    "order_id": o.order_id, "order_code": o.order_code, "status": o.status.value,
                    "guest_count": o.guest_count, "opened_at": iso(o.opened_at),
                    "minutes_seated": int((now - o.opened_at).total_seconds() // 60),
                    "items_total": tot.get("items_total", 0), "pending_item_lines": tot.get("pending_item_lines", 0),
                    "has_deposit": tot.get("deposit_amount") is not None, "ready_items": sig["ready"],
                    "is_primary": primary.get(o.order_id) == t.table_id, "ticket_count": sig["tickets"],
                }
                if o.status == TableOrderStatus.PAID:
                    priority, reason = "RED", "Đã thanh toán — giải phóng bàn"
                elif sig["ready"]:
                    priority, reason = "RED", "Có món xong chờ bưng"
                elif t.status == T.CO_KHACH and sig["tickets"] == 0:
                    priority, reason = "YELLOW", "Khách mới ngồi — cần ghi món"
                elif sig["late"]:
                    mins = int((now - sig["oldest_pending"]).total_seconds() // 60) if sig["oldest_pending"] else 0
                    priority, reason = "GREEN", f"Món chờ bếp {mins} phút — nhắc bếp"
            elif t.status == T.CHO_THANH_TOAN:
                priority, reason = "RED", "Đã thanh toán — giải phóng bàn"
            elif t.status == T.CHO_DON:
                priority, reason = "YELLOW", "Khách đã về — dọn bàn"

            res = upcoming.get(t.table_id)
            res_info = None
            if res:
                lock_at = res.arrival_time - timedelta(minutes=cfg.lock_before_minutes)
                res_info = {"reservation_id": res.reservation_id, "customer_name": res.customer_name,
                            "party_size": res.party_size, "arrival_time": iso(res.arrival_time),
                            "in_lock_window": now >= lock_at,
                            "conflict": now >= lock_at and t.status in OCCUPIED}
            out_tables.append({
                "table_id": t.table_id, "table_number": t.table_number, "area_id": t.area_id, "capacity": t.capacity,
                "status": t.status.value, "version": t.version, "merged_group_id": t.merged_group_id,
                "pos_x": t.pos_x, "pos_y": t.pos_y, "order": order_info, "reservation": res_info,
                "priority": priority, "priority_reason": reason,
            })

        loads = {}
        for t in tables:
            loads.setdefault(t.area_id, [0, 0])
            loads[t.area_id][1] += 1
            loads[t.area_id][0] += t.status in OCCUPIED
        return {
            "generated_at": iso(now),
            "shift": None if not shift else {"shift_id": shift.shift_id, "shift_name": shift.shift_name,
                                             "start_time": iso(shift.start_time), "end_time": iso(shift.end_time)},
            "my_area_ids": my_area_ids, "shift_received": routing_on,
            "config": {"lock_before_minutes": cfg.lock_before_minutes, "kds_warn_yellow_min": cfg.kds_warn_yellow_min,
                       "kds_warn_red_min": cfg.kds_warn_red_min, "no_show_grace_min": cfg.no_show_grace_min},
            "areas": [{"area_id": a.area_id, "area_name": a.area_name, "floor": a.floor,
                       "occupied": loads.get(a.area_id, [0, 0])[0], "total": loads.get(a.area_id, [0, 0])[1]}
                      for a in areas if area_id is None or a.area_id == area_id],
            "tables": out_tables,
        }


class TableAssignmentService:
    """UC-06 — xếp khách vãng lai, ghép bàn, chuyển bàn (giữ nguyên order & giá đã chốt), tách bàn."""

    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow
        self.s = uow.session
        self.tables = DiningTableRepository(self.s)
        self.orders = TableOrderRepository(self.s)
        self._events: list[RealtimeEvent] = []

    # ------------------------------------------------------------ helpers
    def _load(self, ids: list[int]) -> dict[int, DiningTable]:
        found = {t.table_id: t for t in self.s.scalars(
            select(DiningTable).where(DiningTable.table_id.in_(ids)).with_for_update())}
        missing = set(ids) - set(found)
        if missing:
            raise NotFoundError("Không tìm thấy bàn.", details={"table_ids": sorted(missing)})
        for t in found.values():
            if not t.is_active:
                raise ConflictError(f"Bàn {t.table_number} đã ngừng sử dụng.", code="ERR_TABLE_INACTIVE")
        return found

    def _check_version(self, t: DiningTable, req: TableActionRequest) -> None:
        if req.expected_versions.get(t.table_id) != t.version:
            raise ConflictError("Bàn vừa được người khác cập nhật. Sơ đồ đã làm mới, vui lòng chọn lại.",
                                code="ERR_TABLE_VERSION_MISMATCH",
                                details={"table_id": t.table_id, "table_number": t.table_number,
                                         "current_version": t.version, "current_status": t.status.value})

    def _transition(self, t: DiningTable, to: T, *, expected_version: int | None = None, **values: Any) -> None:
        old = t.status
        sg.guarded_update(self.s, DiningTable, t.table_id, sg.DINING_TABLE, [old], to,
                          expected_version=expected_version, values=values,
                          code="ERR_TABLE_VERSION_MISMATCH",
                          message="Bàn vừa được người khác cập nhật. Sơ đồ đã làm mới, vui lòng chọn lại.")
        self.s.refresh(t)
        self._events.append(table_event(t, old))

    def _touch(self, t: DiningTable, **values: Any) -> None:
        """Đổi thuộc tính không đổi trạng thái (vd gán mã cụm ghép) — vẫn tăng version."""
        self.s.execute(update(DiningTable).where(DiningTable.table_id == t.table_id)
                       .values(version=DiningTable.version + 1, **values))
        self.s.refresh(t)
        self._events.append(table_event(t, t.status))

    def _require_free(self, t: DiningTable, cfg, now) -> str | None:
        """Bàn phải TRỐNG và chưa vào cửa sổ khóa giữ bàn của lịch đặt (E3). Trả về câu nhắc nếu có lịch xa."""
        if t.status != T.TRONG:
            raise ConflictError(f"Bàn {t.table_number} không trống ({t.status.value}).", code="ERR_TABLE_NOT_AVAILABLE",
                                details={"table_id": t.table_id, "current_status": t.status.value})
        res = ReservationLookupRepository(self.s).upcoming_by_tables(
            [t.table_id], now - timedelta(minutes=cfg.no_show_grace_min), now + timedelta(days=1))
        r = res.get(t.table_id)
        if r and r.arrival_time - timedelta(minutes=cfg.lock_before_minutes) <= now:
            raise ConflictError(f"Bàn {t.table_number} đang giữ cho khách đặt lúc {r.arrival_time:%H:%M}.",
                                code="ERR_TABLE_RESERVED", details={"reservation_id": r.reservation_id})
        if r and r.arrival_time.date() == now.date():
            return f"Bàn {t.table_number} có khách đặt lúc {r.arrival_time:%H:%M} — lưu ý thời gian dùng bữa."
        return None

    def _new_order(self, shift: Shift, user: CurrentUser, guest_count: int, table_ids: list[int], primary: int) -> TableOrder:
        now = clock.now()
        o = TableOrder(order_code=f"TMP-{now:%H%M%S%f}", shift_id=shift.shift_id, opened_by=user.employee_id,
                       guest_count=guest_count, opened_at=now, status=TableOrderStatus.OPEN)
        self.s.add(o)
        self.s.flush()
        o.order_code = f"ORD-{now:%Y%m%d}-{o.order_id:05d}"
        for tid in table_ids:
            self.s.add(TableOrderTable(order_id=o.order_id, table_id=tid, is_primary=tid == primary))
        self.s.flush()
        return o

    def _active_open_order(self, t: DiningTable) -> TableOrder:
        o = self.orders.active_by_table(t.table_id)
        if o is None:
            raise ConflictError(f"Bàn {t.table_number} chưa có khách.", code="ERR_TABLE_NO_ORDER")
        if o.status != TableOrderStatus.OPEN:
            raise ConflictError(f"Bàn {t.table_number} đang chờ thanh toán, không thể thao tác.",
                                code="ERR_ORDER_NOT_OPEN")
        return o

    # ------------------------------------------------------------ điểm vào
    def execute(self, req: TableActionRequest, user: CurrentUser) -> dict[str, Any]:
        now = clock.now()
        shift = ShiftRepository(self.s).current(now)
        if shift is None:
            raise ConflictError("Chưa có ca làm việc đang mở. Vui lòng báo Quản lý tạo ca.", code="ERR_NO_OPEN_SHIFT")
        cfg = SystemConfigRepository(self.s).active()
        ids = list(dict.fromkeys(req.source_table_ids + ([req.target_table_id] if req.target_table_id else [])))
        tables = self._load(ids)
        for t in tables.values():
            self._check_version(t, req)

        handler = {TableAction.ASSIGN_WALKIN: self._assign, TableAction.MERGE: self._merge,
                   TableAction.MOVE: self._move, TableAction.SPLIT: self._split}[req.action]
        order, notice, kds_change = handler(req, tables, shift, cfg, now, user)

        for ev in self._events:
            self.uow.publish(ev)
        if kds_change:
            self.uow.publish(RealtimeEvent(Ev.KDS_TABLE_CHANGED, (room_kds("KITCHEN"), room_kds("BEER_BAR")), kds_change))
        self.uow.commit()

        changed = {e.payload["table_id"] for e in self._events}
        result_tables = [{"table_id": t.table_id, "table_number": t.table_number, "status": t.status.value,
                          "version": t.version, "merged_group_id": t.merged_group_id}
                         for t in self.s.scalars(select(DiningTable).where(DiningTable.table_id.in_(changed)))]
        return {"action": req.action, "order_id": order.order_id if order else None,
                "order_code": order.order_code if order else None, "tables": result_tables, "notice": notice}

    # ------------------------------------------------------------ 4 thao tác
    def _assign(self, req, tables, shift, cfg, now, user):
        t = tables[req.source_table_ids[0]]
        notice = self._require_free(t, cfg, now)
        if req.guest_count and req.guest_count > t.capacity:
            notice = (notice + " " if notice else "") + f"Số khách vượt sức chứa {t.capacity} chỗ — cân nhắc ghép bàn."
        order = self._new_order(shift, user, req.guest_count, [t.table_id], t.table_id)
        self._transition(t, T.CO_KHACH, expected_version=t.version)
        return order, notice, None

    def _merge(self, req, tables, shift, cfg, now, user):
        busy = [tables[i] for i in req.source_table_ids if tables[i].status != T.TRONG]
        free = [tables[i] for i in req.source_table_ids if tables[i].status == T.TRONG]
        notices = [n for n in (self._require_free(t, cfg, now) for t in free) if n]
        orders = {self._active_open_order(t).order_id: self._active_open_order(t) for t in busy}
        if len(orders) > 1:
            raise ConflictError("Chỉ ghép được bàn trống vào 1 cụm đang có khách.", code="ERR_MERGE_MULTIPLE_ORDERS")
        if not free:
            raise ConflictError("Cần ít nhất 1 bàn trống để ghép.", code="ERR_TABLE_NOT_AVAILABLE")
        if orders:   # ghép thêm bàn trống vào cụm đang ăn (A1.4)
            order = next(iter(orders.values()))
            group = busy[0].merged_group_id or f"G{order.order_id}"
            for t in free:
                self.s.add(TableOrderTable(order_id=order.order_id, table_id=t.table_id, is_primary=False))
            self.s.flush()
            if req.guest_count:
                order.guest_count = req.guest_count
            for tid in self.orders.table_ids_of(order.order_id):
                t = tables.get(tid) or self.tables.get(tid)
                if t.status == T.TRONG:
                    self._transition(t, T.CO_KHACH, expected_version=t.version, merged_group_id=group)
                elif t.merged_group_id != group:
                    self._touch(t, merged_group_id=group)
        else:        # ghép bàn mới cho đoàn đông (A1)
            if not req.guest_count:
                raise BadRequestError("Nhập số khách khi ghép bàn mới.")
            primary = req.primary_table_id if req.primary_table_id in req.source_table_ids else req.source_table_ids[0]
            order = self._new_order(shift, user, req.guest_count, req.source_table_ids, primary)
            group = f"G{order.order_id}"
            for t in free:
                self._transition(t, T.CO_KHACH, expected_version=t.version, merged_group_id=group)
        return order, " ".join(notices) or None, None

    def _move(self, req, tables, shift, cfg, now, user):
        src = tables[req.source_table_ids[0]]
        target = tables[req.target_table_id]
        if src.table_id == target.table_id:
            raise BadRequestError("Bàn đích phải khác bàn hiện tại.")
        order = self._active_open_order(src)
        notice = self._require_free(target, cfg, now)
        old_ids = self.orders.table_ids_of(order.order_id)
        old_numbers = []
        nxt = T(req.old_table_next_status)
        for tid in old_ids:
            t = tables.get(tid) or self.tables.get(tid)
            old_numbers.append(t.table_number)
            self._transition(t, nxt, merged_group_id=None)
        self.s.execute(TableOrderTable.__table__.delete().where(TableOrderTable.order_id == order.order_id))
        self.s.add(TableOrderTable(order_id=order.order_id, table_id=target.table_id, is_primary=True))
        self.s.flush()
        self._transition(target, T.CO_KHACH, expected_version=target.version)
        kds = {"order_id": order.order_id, "from_tables": old_numbers, "to_table": target.table_number}
        return order, notice, kds

    def _split(self, req, tables, shift, cfg, now, user):
        t = tables[req.source_table_ids[0]]
        order = self._active_open_order(t)
        ids = self.orders.table_ids_of(order.order_id)
        if len(ids) < 2:
            raise ConflictError("Bàn này không thuộc cụm ghép.", code="ERR_NOT_MERGED")
        was_primary = self.orders.primary_table_id(order.order_id) == t.table_id
        self.s.execute(TableOrderTable.__table__.delete().where(
            TableOrderTable.order_id == order.order_id, TableOrderTable.table_id == t.table_id))
        remaining = [i for i in ids if i != t.table_id]
        if was_primary:
            self.s.execute(update(TableOrderTable).where(TableOrderTable.order_id == order.order_id,
                                                         TableOrderTable.table_id == remaining[0]).values(is_primary=True))
        self._transition(t, T(req.old_table_next_status), expected_version=t.version, merged_group_id=None)
        if len(remaining) == 1:
            rest = self.tables.get(remaining[0])
            self._touch(rest, merged_group_id=None)
        return order, None, None


__all__ = ["TableMapService", "TableAssignmentService"]

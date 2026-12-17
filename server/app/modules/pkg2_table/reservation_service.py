"""UC-04 — Đặt bàn trước & tiền cọc (ReservationController) — Giai đoạn 8.

Luật chính:
* Kiểm trùng lịch theo bàn: 2 lịch cùng bàn không được chồng khung [giờ đến − khóa giữ bàn, giờ kết thúc dự kiến).
* Tách nhiệm vụ (NFR-SEC): Lễ tân lập lịch; chỉ Thu ngân xác nhận đã nhận tiền cọc (DepositPayment HELD) & in BM-01.
* Tới mốc `giờ đến − lock_before_minutes` bàn TRONG tự chuyển DA_DAT (tác vụ nền mỗi phút); nếu bàn còn khách ⇒
  cảnh báo E4 để Lễ tân đổi bàn giữ dự phòng.
* Check-in là 1 giao dịch ACID: lịch CHECKED_IN, bàn → CO_KHACH, mở phiên phục vụ gắn lịch (cọc tự trừ khi thanh toán).
* Hủy / không đến: trả bàn đang giữ về TRONG; tiền cọc hoàn (REFUNDED) hoặc giữ lại — luôn ghi nhật ký kiểm toán.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import delete, func, or_, select

from app.db import UnitOfWork
from app.domain import state_guards as sg
from app.domain.enums import (
    AuditAction,
    DepositMethod,
    DepositStatus,
    DiningTableStatus,
    ReservationStatus,
    TableOrderStatus,
)
from app.domain.models import (
    DepositPayment,
    DiningTable,
    Reservation,
    ReservationTable,
    TableOrder,
    TableOrderTable,
)
from app.domain.repositories import ShiftRepository, SystemConfigRepository
from app.infra.audit import AuditLogService
from app.infra.clock import VN_TZ, clock, iso
from app.infra.errors import BadRequestError, ConflictError, NotFoundError
from app.infra.security import CurrentUser
from app.infra.subsystems import registry
from app.infra.subsystems.printing.interface import DepositReceiptDTO
from app.infra.subsystems.realtime.events import (
    ROOM_CASHIER,
    ROOM_MANAGER,
    ROOM_TABLE_MAP,
    Ev,
    RealtimeEvent,
)
from app.modules.pkg2_table.schemas import CancelOrNoShowIn, ReservationCreateIn, ReservationUpdateIn
from app.modules.pkg2_table.service import table_event

log = structlog.get_logger("reservation")
RS = ReservationStatus
T = DiningTableStatus
DEFAULT_DURATION = timedelta(minutes=150)
ACTIVE = (RS.WAITING_ASSIGN, RS.BOOKED)
METHOD_VI = {"CASH": "Tiền mặt", "VIETQR": "VietQR", "CARD": "Thẻ"}


def local_naive(dt: datetime) -> datetime:
    """Giờ gửi từ trình duyệt có thể kèm múi giờ ⇒ đổi về giờ Việt Nam, bỏ tzinfo, làm tròn phút."""
    if dt.tzinfo is not None:
        dt = dt.astimezone(VN_TZ).replace(tzinfo=None)
    return dt.replace(second=0, microsecond=0)


def res_end(r: Reservation) -> datetime:
    return r.expected_end_time or r.arrival_time + DEFAULT_DURATION


class ReservationService:
    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow
        self.s = uow.session

    # ------------------------------------------------------------ đọc
    def _tables_of(self, ids: list[int]) -> dict[int, list[DiningTable]]:
        out: dict[int, list[DiningTable]] = {i: [] for i in ids}
        for rid, t in self.s.execute(select(ReservationTable.reservation_id, DiningTable).join(DiningTable)
                                     .where(ReservationTable.reservation_id.in_(ids or [0]))
                                     .order_by(DiningTable.table_number)):
            out[rid].append(t)
        return out

    def _dto(self, r: Reservation, tables: list[DiningTable], deposit: DepositPayment | None,
             order_id: int | None = None) -> dict[str, Any]:
        cfg = SystemConfigRepository(self.s).active()
        now = clock.now()
        return {
            "reservation_id": r.reservation_id, "reservation_code": r.reservation_code,
            "customer_name": r.customer_name, "customer_phone": r.customer_phone,
            "arrival_time": iso(r.arrival_time), "expected_end_time": iso(r.expected_end_time),
            "party_size": r.party_size, "guest_notes": r.guest_notes, "pre_order_note": r.pre_order_note,
            "requested_deposit": int(r.requested_deposit or 0), "status": r.status.value,
            "cancel_reason": r.cancel_reason, "checked_in_at": iso(r.checked_in_at),
            "tables": [{"table_id": t.table_id, "table_number": t.table_number, "status": t.status.value,
                        "capacity": t.capacity, "area_id": t.area_id} for t in tables],
            "capacity": sum(t.capacity for t in tables),
            "deposit": None if not deposit else {
                "deposit_id": deposit.deposit_id, "amount": int(deposit.amount), "method": deposit.method.value,
                "status": deposit.status.value, "paid_at": iso(deposit.paid_at)},
            "deposit_pending": int(r.requested_deposit or 0) > 0 and deposit is None and r.status in ACTIVE,
            "in_lock_window": r.status == RS.BOOKED and r.arrival_time - timedelta(minutes=cfg.lock_before_minutes) <= now,
            "late_minutes": max(0, int((now - r.arrival_time).total_seconds() // 60)) if r.status == RS.BOOKED else 0,
            "no_show_due": r.status == RS.BOOKED and now >= r.arrival_time + timedelta(minutes=cfg.no_show_grace_min),
            "order_id": order_id,
        }

    def list(self, q: str | None, status: str | None, date: str | None, deposit_pending: bool = False) -> list[dict]:
        stmt = select(Reservation)
        if date:
            day = datetime.fromisoformat(date)
            stmt = stmt.where(Reservation.arrival_time >= day, Reservation.arrival_time < day + timedelta(days=1))
        if status:
            stmt = stmt.where(Reservation.status == RS(status))
        if q and q.strip():
            term = q.strip()
            digits = "".join(ch for ch in term if ch.isdigit())
            conds = [Reservation.customer_name.like(f"%{term}%"), Reservation.reservation_code.like(f"%{term}%")]
            if len(digits) >= 3:
                conds.append(Reservation.customer_phone.like(f"%{digits}"))
                conds.append(Reservation.customer_phone.like(f"%{digits}%"))
            stmt = stmt.where(or_(*conds))
        if not (q or date or status):
            stmt = stmt.where(Reservation.arrival_time >= clock.now() - timedelta(days=1))
        rows = self.s.scalars(stmt.order_by(Reservation.arrival_time).limit(200)).all()
        ids = [r.reservation_id for r in rows]
        tables = self._tables_of(ids)
        deposits = {d.reservation_id: d for d in self.s.scalars(
            select(DepositPayment).where(DepositPayment.reservation_id.in_(ids or [0])))}
        orders = dict(self.s.execute(select(TableOrder.reservation_id, TableOrder.order_id)
                                     .where(TableOrder.reservation_id.in_(ids or [0]))).all())
        out = [self._dto(r, tables[r.reservation_id], deposits.get(r.reservation_id), orders.get(r.reservation_id))
               for r in rows]
        if deposit_pending:
            out = [x for x in out if x["deposit_pending"]]
        return out

    def get(self, rid: int) -> dict[str, Any]:
        r = self._load(rid)
        dep = self.s.scalar(select(DepositPayment).where(DepositPayment.reservation_id == rid))
        oid = self.s.scalar(select(TableOrder.order_id).where(TableOrder.reservation_id == rid))
        return self._dto(r, self._tables_of([rid])[rid], dep, oid)

    def _load(self, rid: int, *, for_update: bool = False) -> Reservation:
        stmt = select(Reservation).where(Reservation.reservation_id == rid)
        r = self.s.scalar(stmt.with_for_update() if for_update else stmt)
        if r is None:
            raise NotFoundError("Không tìm thấy lịch đặt.")
        return r

    # ------------------------------------------------------------ kiểm trùng lịch
    def _check_tables(self, table_ids: list[int], arrival: datetime, end: datetime, exclude_id: int | None) -> list[DiningTable]:
        if not table_ids:
            return []
        tables = list(self.s.scalars(select(DiningTable).where(DiningTable.table_id.in_(table_ids))))
        if len(tables) != len(set(table_ids)) or any(not t.is_active for t in tables):
            raise BadRequestError("Có bàn không tồn tại hoặc đã ngừng sử dụng.", code="ERR_TABLE_INACTIVE")
        cfg = SystemConfigRepository(self.s).active()
        lock = timedelta(minutes=cfg.lock_before_minutes)
        others = self.s.execute(
            select(ReservationTable.table_id, Reservation).join(Reservation)
            .where(ReservationTable.table_id.in_(table_ids), Reservation.status.in_(ACTIVE),
                   Reservation.arrival_time < end + lock, Reservation.arrival_time > arrival - timedelta(hours=12),
                   *( [Reservation.reservation_id != exclude_id] if exclude_id else []))).all()
        for tid, o in others:
            if o.arrival_time - lock < end and arrival - lock < res_end(o):
                num = next(t.table_number for t in tables if t.table_id == tid)
                raise ConflictError(
                    f"Bàn {num} đã có khách {o.customer_name} đặt lúc {o.arrival_time:%H:%M} — chọn bàn khác hoặc đổi giờ.",
                    code="ERR_RESERVATION_CONFLICT",
                    details={"table_id": tid, "reservation_id": o.reservation_id, "arrival_time": iso(o.arrival_time)})
        return tables

    def _next_code(self, arrival: datetime) -> str:
        prefix = f"DB-{arrival:%Y%m%d}-"
        n = self.s.scalar(select(func.count()).select_from(Reservation)
                          .where(Reservation.reservation_code.like(prefix + "%"))) or 0
        return f"{prefix}{n + 1:03d}"

    def _publish(self, r: Reservation, action: str) -> None:
        self.uow.publish(RealtimeEvent(Ev.RESERVATION_CHANGED, (ROOM_TABLE_MAP, ROOM_CASHIER), {
            "reservation_id": r.reservation_id, "reservation_code": r.reservation_code, "status": r.status.value,
            "customer_name": r.customer_name, "arrival_time": iso(r.arrival_time), "action": action}))

    # ------------------------------------------------------------ tạo / sửa
    def create(self, data: ReservationCreateIn, user: CurrentUser) -> dict[str, Any]:
        now = clock.now()
        arrival = local_naive(data.arrival_time)
        end = local_naive(data.expected_end_time) if data.expected_end_time else arrival + DEFAULT_DURATION
        if arrival < now - timedelta(minutes=5):
            raise BadRequestError("Giờ đến đã qua.", code="ERR_ARRIVAL_IN_PAST")
        if end <= arrival:
            raise BadRequestError("Giờ kết thúc phải sau giờ đến.", code="ERR_VALIDATION")
        ids = list(dict.fromkeys(data.table_ids))
        self._check_tables(ids, arrival, end, None)
        r = Reservation(reservation_code=self._next_code(arrival), customer_name=data.customer_name.strip(),
                        customer_phone=data.customer_phone, arrival_time=arrival,
                        expected_end_time=local_naive(data.expected_end_time) if data.expected_end_time else None,
                        party_size=data.party_size, guest_notes=data.guest_notes, pre_order_note=data.pre_order_note,
                        requested_deposit=data.requested_deposit, status=RS.BOOKED if ids else RS.WAITING_ASSIGN,
                        created_by=user.employee_id)
        sg.assert_initial(sg.RESERVATION, r.status)
        self.s.add(r)
        self.s.flush()
        for tid in ids:
            self.s.add(ReservationTable(reservation_id=r.reservation_id, table_id=tid))
        self.s.flush()
        self._lock_if_due(r)
        self._publish(r, "CREATED")
        self.uow.commit()
        return self.get(r.reservation_id)

    def update(self, rid: int, data: ReservationUpdateIn, user: CurrentUser) -> dict[str, Any]:
        r = self._load(rid, for_update=True)
        if r.status not in ACTIVE:
            raise ConflictError("Lịch đặt đã check-in / hủy — không sửa được.", code="ERR_INVALID_STATE_TRANSITION")
        values = data.model_dump(exclude_unset=True)
        arrival = local_naive(values["arrival_time"]) if values.get("arrival_time") else r.arrival_time
        end_in = values.get("expected_end_time", r.expected_end_time)
        end = local_naive(end_in) if end_in else arrival + DEFAULT_DURATION
        old_ids = [t.table_id for t in self._tables_of([rid])[rid]]
        new_ids = list(dict.fromkeys(values["table_ids"])) if "table_ids" in values and values["table_ids"] is not None else old_ids
        self._check_tables(new_ids, arrival, end, rid)
        for k in ("customer_name", "customer_phone", "party_size", "guest_notes", "pre_order_note", "requested_deposit"):
            if k in values and values[k] is not None:
                setattr(r, k, values[k])
        r.arrival_time = arrival
        r.expected_end_time = local_naive(end_in) if end_in else None
        r.updated_at = clock.now()
        if set(new_ids) != set(old_ids):
            self._release_held(r, [t for t in old_ids if t not in new_ids])
            self.s.execute(delete(ReservationTable).where(ReservationTable.reservation_id == rid,
                                                          ReservationTable.table_id.not_in(new_ids or [0])))
            for tid in new_ids:
                if tid not in old_ids:
                    self.s.add(ReservationTable(reservation_id=rid, table_id=tid))
        if not new_ids and r.status == RS.BOOKED:
            raise BadRequestError("Lịch đã gán bàn không được bỏ trống bàn — hãy chọn bàn khác.", code="ERR_VALIDATION")
        if new_ids and r.status == RS.WAITING_ASSIGN:
            sg.assert_transition(sg.RESERVATION, r.status, RS.BOOKED)
            r.status = RS.BOOKED
        self.s.flush()
        # Đổi giờ ra khỏi cửa sổ khóa ⇒ nhả bàn đang giữ; vào cửa sổ ⇒ khóa ngay
        cfg = SystemConfigRepository(self.s).active()
        if r.arrival_time - timedelta(minutes=cfg.lock_before_minutes) > clock.now():
            self._release_held(r, new_ids)
        self._lock_if_due(r)
        self._publish(r, "UPDATED")
        self.uow.commit()
        return self.get(rid)

    # ------------------------------------------------------------ khóa / nhả bàn giữ chỗ
    def _lock_if_due(self, r: Reservation) -> list[dict]:
        """Đã vào cửa sổ khóa ⇒ bàn TRONG chuyển DA_DAT; bàn còn khách ⇒ trả về danh sách xung đột (E4)."""
        if r.status != RS.BOOKED:
            return []
        cfg = SystemConfigRepository(self.s).active()
        now = clock.now()
        if not (r.arrival_time - timedelta(minutes=cfg.lock_before_minutes) <= now
                < r.arrival_time + timedelta(minutes=cfg.no_show_grace_min)):
            return []
        conflicts = []
        for t in self._tables_of([r.reservation_id])[r.reservation_id]:
            if t.status == T.TRONG:
                sg.guarded_update(self.s, DiningTable, t.table_id, sg.DINING_TABLE, [T.TRONG], T.DA_DAT)
                self.s.refresh(t)
                self.uow.publish(table_event(t, T.TRONG))
            elif t.status in (T.CO_KHACH, T.CHO_THANH_TOAN, T.CHO_DON):
                conflicts.append({"table_id": t.table_id, "table_number": t.table_number, "status": t.status.value})
        return conflicts

    def _release_held(self, r: Reservation, table_ids: list[int]) -> None:
        for t in self.s.scalars(select(DiningTable).where(DiningTable.table_id.in_(table_ids or [0]))):
            if t.status == T.DA_DAT:
                sg.guarded_update(self.s, DiningTable, t.table_id, sg.DINING_TABLE, [T.DA_DAT], T.TRONG)
                self.s.refresh(t)
                self.uow.publish(table_event(t, T.DA_DAT))

    # ------------------------------------------------------------ tiền cọc (chỉ Thu ngân)
    def confirm_deposit(self, rid: int, amount: int, method: str, user: CurrentUser) -> dict[str, Any]:
        r = self._load(rid, for_update=True)
        if r.status not in ACTIVE:
            raise ConflictError("Lịch đặt không còn hiệu lực.", code="ERR_INVALID_STATE_TRANSITION")
        if self.s.scalar(select(DepositPayment).where(DepositPayment.reservation_id == rid)):
            raise ConflictError("Lịch này đã nhận cọc.", code="ERR_DEPOSIT_ALREADY_CONFIRMED")
        now = clock.now()
        shift = ShiftRepository(self.s).current(now)
        if shift is None:
            raise ConflictError("Chưa có ca làm việc đang mở.", code="ERR_NO_OPEN_SHIFT")
        dep = DepositPayment(reservation_id=rid, amount=amount, method=DepositMethod(method), status=DepositStatus.HELD,
                             shift_id=shift.shift_id, confirmed_by=user.employee_id, paid_at=now)
        self.s.add(dep)
        self.s.flush()
        self._publish(r, "DEPOSIT_CONFIRMED")
        tables = [t.table_number for t in self._tables_of([rid])[rid]]
        receipt = DepositReceiptDTO(reservation_code=r.reservation_code, customer_name=r.customer_name,
                                    customer_phone=r.customer_phone, arrival_time=r.arrival_time, party_size=r.party_size,
                                    table_numbers=tables, deposit_amount=dep.amount, method=METHOD_VI[method],
                                    cashier_name=user.full_name, printed_at=now, guest_notes=r.guest_notes)
        self.uow.after_commit(lambda: registry.get_printer().print_deposit_receipt(receipt))
        self.uow.commit()
        return self.get(rid)

    # ------------------------------------------------------------ check-in
    def check_in(self, rid: int, guest_count: int | None, user: CurrentUser) -> dict[str, Any]:
        r = self._load(rid, for_update=True)
        if r.status != RS.BOOKED:
            raise ConflictError("Chỉ check-in được lịch đã xác nhận và đã gán bàn.", code="ERR_INVALID_STATE_TRANSITION",
                                details={"status": r.status.value})
        now = clock.now()
        shift = ShiftRepository(self.s).current(now)
        if shift is None:
            raise ConflictError("Chưa có ca làm việc đang mở.", code="ERR_NO_OPEN_SHIFT")
        tables = list(self.s.scalars(select(DiningTable).join(ReservationTable)
                                     .where(ReservationTable.reservation_id == rid).with_for_update()))
        busy = [t.table_number for t in tables if t.status not in (T.TRONG, T.DA_DAT)]
        if busy:
            raise ConflictError(f"Bàn {', '.join(busy)} vẫn còn khách — đổi bàn giữ cho đoàn trước khi check-in.",
                                code="ERR_TABLE_NOT_AVAILABLE", details={"tables": busy})
        group = str(uuid.uuid4()) if len(tables) > 1 else None
        for t in tables:
            old = t.status
            sg.guarded_update(self.s, DiningTable, t.table_id, sg.DINING_TABLE, [old], T.CO_KHACH,
                              values={"merged_group_id": group})
            self.s.refresh(t)
            self.uow.publish(table_event(t, old))
        sg.guarded_update(self.s, Reservation, rid, sg.RESERVATION, [RS.BOOKED], RS.CHECKED_IN,
                          values={"checked_in_at": now, "updated_at": now})
        o = TableOrder(order_code=f"TMP-{now:%H%M%S%f}", shift_id=shift.shift_id, reservation_id=rid,
                       opened_by=user.employee_id, guest_count=guest_count or r.party_size, opened_at=now,
                       status=TableOrderStatus.OPEN)
        self.s.add(o)
        self.s.flush()
        o.order_code = f"ORD-{now:%Y%m%d}-{o.order_id:05d}"
        primary = max(tables, key=lambda t: t.capacity).table_id
        for t in tables:
            self.s.add(TableOrderTable(order_id=o.order_id, table_id=t.table_id, is_primary=t.table_id == primary))
        self.s.flush()
        self.s.refresh(r)
        self._publish(r, "CHECKED_IN")
        self.uow.commit()
        return self.get(rid)

    # ------------------------------------------------------------ hủy / không đến
    def cancel_or_noshow(self, rid: int, data: CancelOrNoShowIn, user: CurrentUser) -> dict[str, Any]:
        r = self._load(rid, for_update=True)
        now = clock.now()
        cfg = SystemConfigRepository(self.s).active()
        target = RS.CANCELLED if data.action == "CANCEL" else RS.NO_SHOW
        if target == RS.NO_SHOW and now < r.arrival_time + timedelta(minutes=cfg.no_show_grace_min):
            raise ConflictError(f"Chưa quá {cfg.no_show_grace_min} phút sau giờ hẹn — chưa thể đánh dấu không đến.",
                                code="ERR_TOO_EARLY_FOR_NO_SHOW")
        sg.guarded_update(self.s, Reservation, rid, sg.RESERVATION, [r.status], target,
                          values={"cancel_reason": data.reason or ("Khách không đến" if target == RS.NO_SHOW else "Khách hủy"),
                                  "updated_at": now},
                          message="Lịch đặt đã check-in hoặc đã hủy.")
        self._release_held(r, [t.table_id for t in self._tables_of([rid])[rid]])
        dep = self.s.scalar(select(DepositPayment).where(DepositPayment.reservation_id == rid))
        if dep is not None and dep.status == DepositStatus.HELD:
            refund = data.refund_deposit and target == RS.CANCELLED
            if refund:
                sg.guarded_update(self.s, DepositPayment, dep.deposit_id, sg.DEPOSIT, [DepositStatus.HELD],
                                  DepositStatus.REFUNDED, values={"refunded_at": now, "refund_note": data.reason})
                self.s.refresh(dep)
            AuditLogService.write_immutable(
                self.s, AuditAction.NO_SHOW_DEPOSIT if target == RS.NO_SHOW else AuditAction.DEPOSIT_CANCEL,
                target_entity="deposit_payments", target_id=dep.deposit_id, actor_id=user.employee_id,
                before={"status": "HELD", "amount": int(dep.amount)},
                after={"status": "REFUNDED" if refund else "HELD (giữ lại — không hoàn)", "reservation": r.reservation_code},
                reason=data.reason or ("Khách không đến" if target == RS.NO_SHOW else "Khách hủy lịch"))
        self.s.refresh(r)
        self._publish(r, target.value)
        self.uow.commit()
        return self.get(rid)


def scheduler_tick() -> dict[str, int]:
    """Chạy mỗi phút (APScheduler): khóa bàn tới mốc 60p, cảnh báo bàn giữ còn khách (E4) & khách trễ quá hạn."""
    from app import db as dbmod

    session = dbmod.SessionLocal()
    stats = {"locked": 0, "conflicts": 0, "no_show": 0}
    try:
        uow = UnitOfWork(session)
        svc = ReservationService(uow)
        cfg = SystemConfigRepository(session).active()
        now = clock.now()
        due = session.scalars(select(Reservation).where(
            Reservation.status == RS.BOOKED,
            Reservation.arrival_time <= now + timedelta(minutes=cfg.lock_before_minutes),
            Reservation.arrival_time > now - timedelta(minutes=cfg.no_show_grace_min + 120))).all()
        for r in due:
            before = {t.table_id: t.status for t in svc._tables_of([r.reservation_id])[r.reservation_id]}
            conflicts = svc._lock_if_due(r)
            stats["locked"] += sum(1 for tid, st in before.items() if st == T.TRONG
                                   and session.get(DiningTable, tid).status == T.DA_DAT)
            key = (r.reservation_id, "lock")
            if conflicts and key not in _ALERTED:
                _ALERTED.add(key)
                stats["conflicts"] += 1
                uow.publish(RealtimeEvent(Ev.TABLE_LOCK_60M_ALERT, (ROOM_TABLE_MAP, ROOM_MANAGER), {
                    "kind": "LOCK_CONFLICT", "reservation_id": r.reservation_id, "customer_name": r.customer_name,
                    "arrival_time": iso(r.arrival_time), "tables": conflicts,
                    "message": f"Khách {r.customer_name} đặt {r.arrival_time:%H:%M} nhưng bàn "
                               f"{', '.join(c['table_number'] for c in conflicts)} vẫn còn khách — đổi bàn giữ."}))
            key = (r.reservation_id, "noshow")
            if now >= r.arrival_time + timedelta(minutes=cfg.no_show_grace_min) and key not in _ALERTED:
                _ALERTED.add(key)
                stats["no_show"] += 1
                uow.publish(RealtimeEvent(Ev.TABLE_LOCK_60M_ALERT, (ROOM_TABLE_MAP,), {
                    "kind": "NO_SHOW", "reservation_id": r.reservation_id, "customer_name": r.customer_name,
                    "arrival_time": iso(r.arrival_time),
                    "message": f"Khách {r.customer_name} ({r.arrival_time:%H:%M}) trễ quá {cfg.no_show_grace_min} phút — "
                               "gọi xác nhận hoặc đánh dấu không đến."}))
        uow.commit()
    except Exception:  # noqa: BLE001 — tác vụ nền không được làm sập máy chủ
        log.exception("reservation_tick_failed")
        session.rollback()
    finally:
        session.close()
    return stats


_ALERTED: set[tuple[int, str]] = set()     # chống cảnh báo lặp mỗi phút (bộ nhớ tiến trình)


__all__ = ["ReservationService", "scheduler_tick"]

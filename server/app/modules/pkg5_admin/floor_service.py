"""UC-18 — Khu vực, sơ đồ bàn, ca làm việc, phân công khu vực & cấu hình động (AreaShiftController).

Luật chính:
  * Bàn mới khởi tạo `TRONG`, version = 1. Không được ẩn bàn / đổi khu / giảm sức chứa khi bàn đang bận
    hoặc có lịch đặt sắp tới (E1 — verifyTableIdle). Kéo thả vị trí (pos_x/pos_y) thì luôn được.
  * Phân công ca: chỉ gán nhân viên vai trò Chạy bàn đang hoạt động; trả cảnh báo khu chưa có người (E2);
    chỉnh giữa ca không ảnh hưởng đơn đang phục vụ (A2) — phân công cũ chỉ bị tắt `is_active`.
  * Cấu hình động có hiệu lực ngay, ghi `AuditLog.CONFIG_CHANGED`, đẩy `config.reloaded` (NFR-SUPP-03).
"""
from __future__ import annotations

from datetime import datetime, time, timedelta
from typing import Any

from sqlalchemy import select

from app.db import UnitOfWork
from app.domain.enums import AuditAction, DiningTableStatus, EmployeeStatus, HandoverStatus, RoleId
from app.domain.models import Area, DiningTable, Employee, Shift, ShiftAssignment
from app.domain.repositories import (
    BUSY_TABLE_STATUSES,
    AreaRepository,
    DiningTableRepository,
    ShiftRepository,
    SystemConfigRepository,
)
from app.infra.audit import AuditLogService
from app.infra.clock import clock, iso
from app.infra.errors import BadRequestError, ConflictError
from app.infra.security import CurrentUser
from app.infra.subsystems.realtime.events import ROOM_ALL, ROOM_TABLE_MAP, Ev, RealtimeEvent, room_employee
from app.modules.pkg5_admin.schemas import (
    AreaIn,
    AreaPatch,
    FloorLayoutIn,
    ShiftAssignmentsIn,
    ShiftIn,
    SystemConfigPatch,
    TableIn,
    TablePatch,
)

STATUS_VI = {
    DiningTableStatus.DA_DAT: "đã có khách đặt", DiningTableStatus.CO_KHACH: "đang có khách",
    DiningTableStatus.CHO_THANH_TOAN: "đang chờ thanh toán", DiningTableStatus.CHO_DON: "đang chờ dọn",
}


def table_dict(t: DiningTable) -> dict[str, Any]:
    return {"table_id": t.table_id, "table_number": t.table_number, "area_id": t.area_id, "capacity": t.capacity,
            "status": t.status.value, "pos_x": t.pos_x, "pos_y": t.pos_y, "is_active": t.is_active,
            "version": t.version}


def shift_dict(s: Shift) -> dict[str, Any]:
    return {"shift_id": s.shift_id, "shift_date": s.shift_date.isoformat(), "shift_name": s.shift_name,
            "start_time": iso(s.start_time), "end_time": iso(s.end_time), "status": s.status.value}


def config_dict(c) -> dict[str, Any]:
    return {"vat_rate": float(c.vat_rate), "lock_before_minutes": c.lock_before_minutes,
            "no_show_grace_min": c.no_show_grace_min, "kds_warn_yellow_min": c.kds_warn_yellow_min,
            "kds_warn_red_min": c.kds_warn_red_min, "updated_at": iso(c.updated_at)}


def _floor_event(**payload: Any) -> RealtimeEvent:
    return RealtimeEvent(Ev.FLOOR_MAP_UPDATED, (ROOM_TABLE_MAP, ROOM_ALL), payload)


class FloorService:
    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow
        self.s = uow.session
        self.areas = AreaRepository(self.s)
        self.tables = DiningTableRepository(self.s)

    # ------------------------------------------------------------ Sơ đồ khu vực & bàn
    def floor_map(self, *, include_inactive: bool = True) -> list[dict]:
        tables = self.tables.by_area(active_only=not include_inactive)
        by_area: dict[int, list[dict]] = {}
        for t in tables:
            by_area.setdefault(t.area_id, []).append(table_dict(t))
        return [{"area_id": a.area_id, "area_name": a.area_name, "floor": a.floor, "display_order": a.display_order,
                 "is_active": a.is_active, "tables": by_area.get(a.area_id, [])}
                for a in self.areas.all_ordered(active_only=not include_inactive)]

    def create_area(self, data: AreaIn) -> dict:
        if self.areas.find_by_name(data.area_name.strip()):
            raise ConflictError("Tên khu vực đã tồn tại.", code="ERR_DUPLICATE_NAME")
        a = Area(area_name=data.area_name.strip(), floor=data.floor, display_order=data.display_order)
        self.areas.add(a)
        self.uow.publish(_floor_event(area_id=a.area_id))
        self.uow.commit()
        return {**self._area(a)}

    def update_area(self, area_id: int, data: AreaPatch) -> dict:
        a = self.areas.get_or_404(area_id)
        ch = data.model_dump(exclude_unset=True)
        if "area_name" in ch:
            dup = self.areas.find_by_name(ch["area_name"].strip())
            if dup and dup.area_id != area_id:
                raise ConflictError("Tên khu vực đã tồn tại.", code="ERR_DUPLICATE_NAME")
            ch["area_name"] = ch["area_name"].strip()
        if ch.get("is_active") is False and self.tables.busy_count_in_area(area_id):
            raise ConflictError("Khu vực còn bàn đang phục vụ, chưa thể ngừng sử dụng.", code="ERR_AREA_BUSY")
        for k, v in ch.items():
            setattr(a, k, v)
        self.s.flush()
        self.uow.publish(_floor_event(area_id=area_id))
        self.uow.commit()
        return self._area(a)

    def _area(self, a: Area) -> dict:
        return {"area_id": a.area_id, "area_name": a.area_name, "floor": a.floor, "display_order": a.display_order,
                "is_active": a.is_active, "tables": [table_dict(t) for t in self.tables.by_area(a.area_id)]}

    def create_table(self, data: TableIn) -> dict:
        self.areas.get_or_404(data.area_id)
        number = data.table_number.strip().upper()
        if self.tables.number_exists(number):
            raise ConflictError(f"Số bàn {number} đã tồn tại.", code="ERR_DUPLICATE_CODE")
        t = DiningTable(table_number=number, area_id=data.area_id, capacity=data.capacity,
                        status=DiningTableStatus.TRONG, version=1, pos_x=data.pos_x, pos_y=data.pos_y)
        self.tables.add(t)
        self.uow.publish(_floor_event(area_id=t.area_id, table_id=t.table_id))
        self.uow.commit()
        return table_dict(t)

    def update_table(self, table_id: int, data: TablePatch) -> dict:
        t = self.tables.get_or_404(table_id, for_update=True)
        ch = data.model_dump(exclude_unset=True)
        if "table_number" in ch:
            ch["table_number"] = ch["table_number"].strip().upper()
            if self.tables.number_exists(ch["table_number"], exclude_id=table_id):
                raise ConflictError(f"Số bàn {ch['table_number']} đã tồn tại.", code="ERR_DUPLICATE_CODE")
        structural = (ch.get("is_active") is False or ("area_id" in ch and ch["area_id"] != t.area_id)
                      or ("capacity" in ch and ch["capacity"] < t.capacity))
        if structural:
            self._verify_table_idle(t)
        if "area_id" in ch:
            self.areas.get_or_404(ch["area_id"])
        for k, v in ch.items():
            setattr(t, k, v)
        t.version += 1
        self.s.flush()
        self.uow.publish(_floor_event(area_id=t.area_id, table_id=t.table_id))
        self.uow.commit()
        return table_dict(t)

    def _verify_table_idle(self, t: DiningTable) -> None:
        if t.status in BUSY_TABLE_STATUSES:
            raise ConflictError(f"Bàn {t.table_number} {STATUS_VI[t.status]}, chưa thể thay đổi.",
                                code="ERR_TABLE_BUSY", details={"current_status": t.status.value})
        if self.tables.has_upcoming_reservation(t.table_id, clock.now()):
            raise ConflictError(f"Bàn {t.table_number} có lịch đặt sắp tới. Hãy đổi bàn giữ trước.",
                                code="ERR_TABLE_HAS_RESERVATION")

    def save_layout(self, data: FloorLayoutIn) -> dict:
        """Lưu vị trí kéo thả trên sơ đồ thật (giao diện v2)."""
        ids = [p.table_id for p in data.positions]
        found = {t.table_id: t for t in self.s.scalars(select(DiningTable).where(DiningTable.table_id.in_(ids)))}
        missing = set(ids) - set(found)
        if missing:
            raise BadRequestError("Có bàn không tồn tại.", details={"table_ids": sorted(missing)})
        for p in data.positions:
            found[p.table_id].pos_x, found[p.table_id].pos_y = p.pos_x, p.pos_y
        self.s.flush()
        self.uow.publish(_floor_event(layout=True))
        self.uow.commit()
        return {"updated": len(ids)}

    # ------------------------------------------------------------ Ca làm việc
    def list_shifts(self, day) -> list[dict]:
        rows = ShiftRepository(self.s).list(Shift.shift_date == day, order_by=Shift.start_time)
        return [shift_dict(s) for s in rows]

    def create_shift(self, data: ShiftIn) -> dict:
        start = datetime.combine(data.shift_date, time.fromisoformat(data.start))
        end = datetime.combine(data.shift_date, time.fromisoformat(data.end))
        if end <= start:          # ca qua nửa đêm (vd 17:00 → 01:00)
            end += timedelta(days=1)
        if (end - start) > timedelta(hours=16):
            raise BadRequestError("Ca làm việc không quá 16 giờ.")
        exists = self.s.scalar(select(Shift).where(Shift.shift_date == data.shift_date,
                                                   Shift.shift_name == data.shift_name.strip()))
        if exists:
            raise ConflictError("Ngày này đã có ca cùng tên.", code="ERR_DUPLICATE_NAME")
        overlap = self.s.scalar(select(Shift).where(Shift.start_time < end, Shift.end_time > start))
        if overlap:
            raise ConflictError(f"Trùng giờ với {overlap.shift_name} ({overlap.shift_date:%d/%m}).",
                                code="ERR_SHIFT_OVERLAP")
        sh = Shift(shift_date=data.shift_date, shift_name=data.shift_name.strip(), start_time=start, end_time=end)
        self.s.add(sh)
        self.s.flush()
        self.uow.commit()
        return shift_dict(sh)

    # ------------------------------------------------------------ Phân công khu vực theo ca
    def get_assignments(self, shift_id: int) -> dict:
        shift = ShiftRepository(self.s).get_or_404(shift_id)
        rows = self.s.execute(
            select(ShiftAssignment, Employee.full_name, Area.area_name)
            .join(Employee, Employee.employee_id == ShiftAssignment.employee_id)
            .join(Area, Area.area_id == ShiftAssignment.area_id)
            .where(ShiftAssignment.shift_id == shift_id, ShiftAssignment.is_active.is_(True))
            .order_by(Area.display_order, Employee.full_name)
        ).all()
        assigned_areas = {a.area_id for a, _, _ in rows}
        unassigned = [a.area_name for a in self.areas.all_ordered(active_only=True)
                      if a.area_id not in assigned_areas and self.tables.count(
                          DiningTable.area_id == a.area_id, DiningTable.is_active.is_(True))]
        waiters = self.s.scalars(select(Employee).where(Employee.role_id == RoleId.WAITER,
                                                        Employee.status == EmployeeStatus.ACTIVE)
                                 .order_by(Employee.full_name)).all()
        return {
            "shift": shift_dict(shift),
            "assignments": [{"assignment_id": a.assignment_id, "employee_id": a.employee_id, "full_name": name,
                             "area_id": a.area_id, "area_name": area, "handover_status": a.handover_status.value,
                             "notification_routing_active": a.notification_routing_active}
                            for a, name, area in rows],
            "unassigned_areas": unassigned,
            "waiters": [{"employee_id": w.employee_id, "full_name": w.full_name} for w in waiters],
        }

    def save_assignments(self, data: ShiftAssignmentsIn, user: CurrentUser) -> dict:
        shift = ShiftRepository(self.s).get_or_404(data.shift_id)
        if shift.status.value == "CLOSED":
            raise ConflictError("Ca đã chốt, không thể đổi phân công.", code="ERR_SHIFT_CLOSED")
        wanted = {(a.employee_id, a.area_id) for a in data.assignments}
        emp_ids = {e for e, _ in wanted}
        area_ids = {a for _, a in wanted}
        if emp_ids:
            emps = {e.employee_id: e for e in self.s.scalars(select(Employee).where(Employee.employee_id.in_(emp_ids)))}
            bad = [i for i in emp_ids if i not in emps or emps[i].role_id != RoleId.WAITER
                   or emps[i].status != EmployeeStatus.ACTIVE]
            if bad:
                raise BadRequestError("Chỉ được phân công nhân viên Chạy bàn đang hoạt động.",
                                      code="ERR_INVALID_ASSIGNEE", details={"employee_ids": sorted(bad)})
        if area_ids:
            ok_areas = set(self.s.scalars(select(Area.area_id).where(Area.area_id.in_(area_ids), Area.is_active.is_(True))))
            if area_ids - ok_areas:
                raise BadRequestError("Có khu vực không tồn tại hoặc đã ngừng sử dụng.",
                                      details={"area_ids": sorted(area_ids - ok_areas)})

        existing = self.s.scalars(select(ShiftAssignment).where(ShiftAssignment.shift_id == shift.shift_id)).all()
        by_key = {(a.employee_id, a.area_id): a for a in existing}
        affected: set[int] = set()
        for key, a in by_key.items():
            if key not in wanted and a.is_active:          # gỡ phân công: tắt, không xóa (giữ lịch sử, đơn đang phục vụ)
                a.is_active, a.notification_routing_active = False, False
                affected.add(a.employee_id)
        for emp_id, area_id in wanted:
            a = by_key.get((emp_id, area_id))
            if a is None:
                # Nếu nhân viên đã nhận ca ở khu khác thì khu mới cũng nhận thông báo ngay
                routing = any(x.employee_id == emp_id and x.is_active and x.notification_routing_active
                              for x in existing)
                self.s.add(ShiftAssignment(shift_id=shift.shift_id, employee_id=emp_id, area_id=area_id,
                                           created_by=user.employee_id, notification_routing_active=routing,
                                           handover_status=HandoverStatus.ACTIVE if routing else HandoverStatus.ASSIGNED))
                affected.add(emp_id)
            elif not a.is_active:
                a.is_active = True
                affected.add(emp_id)
        self.s.flush()
        self.uow.publish(_floor_event(shift_id=shift.shift_id, assignments=True))
        for emp_id in affected:
            self.uow.publish(RealtimeEvent(Ev.FLOOR_MAP_UPDATED, (room_employee(emp_id),),
                                           {"shift_id": shift.shift_id, "assignment_changed": True}))

        def _refresh_rooms() -> None:
            from app.infra.subsystems.realtime.router import refresh_employee_rooms
            for emp_id in affected:
                refresh_employee_rooms(emp_id)

        self.uow.after_commit(_refresh_rooms)
        self.uow.commit()
        return self.get_assignments(shift.shift_id)

    # ------------------------------------------------------------ Cấu hình động
    def get_config(self) -> dict:
        return config_dict(SystemConfigRepository(self.s).active())

    def update_config(self, data: SystemConfigPatch, user: CurrentUser) -> dict:
        cfg = SystemConfigRepository(self.s).active()
        ch = data.model_dump(exclude_unset=True, exclude_none=True)
        before = {k: (float(getattr(cfg, k)) if k == "vat_rate" else getattr(cfg, k)) for k in ch}
        for k, v in ch.items():
            setattr(cfg, k, v)
        if cfg.kds_warn_red_min <= cfg.kds_warn_yellow_min:
            raise BadRequestError("Ngưỡng đỏ của bếp phải lớn hơn ngưỡng vàng.", code="ERR_INVALID_THRESHOLD")
        if not ch:
            return config_dict(cfg)
        cfg.updated_by = user.employee_id
        self.s.flush()
        AuditLogService.write_immutable(self.s, AuditAction.CONFIG_CHANGED, target_entity="system_configs",
                                        target_id=1, actor_id=user.employee_id, before=before, after=ch,
                                        reason="Cập nhật cấu hình vận hành")
        self.s.refresh(cfg)
        out = config_dict(cfg)
        self.uow.publish(RealtimeEvent(Ev.CONFIG_RELOADED, (ROOM_ALL,), {k: out[k] for k in (
            "vat_rate", "lock_before_minutes", "no_show_grace_min", "kds_warn_yellow_min", "kds_warn_red_min")}))
        self.uow.commit()
        return out

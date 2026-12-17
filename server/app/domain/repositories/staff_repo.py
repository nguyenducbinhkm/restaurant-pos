"""Repository nhóm Nhân sự & Ca: Employee, UserSession, Shift, ShiftAssignment, SystemConfig."""
from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import select, update

from app.domain.enums import EmployeeStatus, RoleId, ShiftStatus
from app.domain.models import Employee, Shift, ShiftAssignment, SystemConfig, UserSession
from app.domain.repositories.base import BaseRepository


class EmployeeRepository(BaseRepository[Employee]):
    model = Employee
    not_found_message = "Không tìm thấy nhân viên."

    def find_by_username(self, username: str, *, for_update: bool = False) -> Employee | None:
        stmt = select(Employee).where(Employee.username == username)
        if for_update:
            stmt = stmt.with_for_update()
        return self.session.scalar(stmt)

    def count_active_managers(self) -> int:
        return self.count(Employee.role_id == RoleId.MANAGER, Employee.status == EmployeeStatus.ACTIVE)


class UserSessionRepository(BaseRepository[UserSession]):
    model = UserSession

    def find_by_jti(self, jti: str) -> UserSession | None:
        return self.session.scalar(select(UserSession).where(UserSession.token_jti == jti))

    def revoke_all_by_employee(self, employee_id: int, reason: str, at: datetime) -> int:
        result = self.session.execute(
            update(UserSession)
            .where(UserSession.employee_id == employee_id, UserSession.is_active.is_(True))
            .values(is_active=False, logout_time=at, revoked_reason=reason)
        )
        return result.rowcount

    def revoke_all_by_shift(self, shift_id: int, reason: str, at: datetime, *, except_employee_id: int | None = None) -> int:
        conds = [UserSession.shift_id == shift_id, UserSession.is_active.is_(True)]
        if except_employee_id is not None:          # không đăng xuất chính Quản lý đang duyệt chốt ca
            conds.append(UserSession.employee_id != except_employee_id)
        result = self.session.execute(
            update(UserSession)
            .where(*conds)
            .values(is_active=False, logout_time=at, revoked_reason=reason)
        )
        return result.rowcount


class ShiftRepository(BaseRepository[Shift]):
    model = Shift
    not_found_message = "Không tìm thấy ca làm việc."

    def current(self, at: datetime) -> Shift | None:
        """Ca đang diễn ra (OPEN hoặc chờ duyệt kết ca) chứa thời điểm `at`."""
        return self.session.scalar(
            select(Shift)
            .where(Shift.start_time <= at, Shift.end_time > at,
                   Shift.status.in_([ShiftStatus.OPEN, ShiftStatus.PENDING_APPROVAL]))
            .order_by(Shift.start_time.desc())
        )


class ShiftAssignmentRepository(BaseRepository[ShiftAssignment]):
    model = ShiftAssignment

    def active_for_employee(self, employee_id: int, shift_id: int) -> Sequence[ShiftAssignment]:
        return self.list(
            ShiftAssignment.employee_id == employee_id,
            ShiftAssignment.shift_id == shift_id,
            ShiftAssignment.is_active.is_(True),
        )

    def routing_waiters_for_area(self, area_id: int, shift_id: int) -> Sequence[int]:
        """Chạy bàn đang nhận thông báo của khu (đã nhận ca) — định tuyến NFR-FUNC-04."""
        return self.session.scalars(
            select(ShiftAssignment.employee_id).where(
                ShiftAssignment.area_id == area_id,
                ShiftAssignment.shift_id == shift_id,
                ShiftAssignment.is_active.is_(True),
                ShiftAssignment.notification_routing_active.is_(True),
            )
        ).all()


class SystemConfigRepository(BaseRepository[SystemConfig]):
    model = SystemConfig

    def active(self) -> SystemConfig:
        return self.get_or_404(1)

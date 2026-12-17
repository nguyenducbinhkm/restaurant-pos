"""PKG-1 Service — UC-01 Đăng nhập / Đăng xuất (AuthController).

Các nghiệp vụ nhận ca (UC-02) và kết ca BM-06 (UC-03) được cài đặt ở Giai đoạn 5 và 10.
"""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select

from app.config import get_settings
from app.db import UnitOfWork
from app.domain.enums import EmployeeStatus
from app.domain.models import Area, Employee, ShiftAssignment, UserSession
from app.domain.repositories import EmployeeRepository, ShiftAssignmentRepository, ShiftRepository
from app.infra.clock import clock, iso
from app.infra.errors import ForbiddenError, LockedError, UnauthorizedError
from app.infra.security import CurrentUser, burn_password_check, create_access_token, new_jti, verify_password

INVALID_CREDENTIALS = "Sai tên đăng nhập hoặc mật khẩu."


class AuthService:
    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow
        self.s = uow.session
        self.employees = EmployeeRepository(self.s)

    # ------------------------------------------------------------ UC-01: Đăng nhập
    def login(self, username: str, password: str, device_id: str) -> dict:
        cfg = get_settings()
        now = clock.now()
        emp = self.employees.find_by_username(username, for_update=True)
        if emp is None:
            burn_password_check(password)
            raise UnauthorizedError(INVALID_CREDENTIALS, code="ERR_INVALID_CREDENTIALS")

        if emp.locked_until and emp.locked_until > now:
            self._raise_locked(emp, now)

        if not verify_password(password, emp.password_hash):
            emp.failed_attempts += 1
            just_locked = emp.failed_attempts >= cfg.max_failed_logins
            if just_locked:
                emp.locked_until = now + timedelta(minutes=cfg.login_lock_minutes)
                emp.failed_attempts = 0
            self.uow.commit()   # ghi nhận lần sai trước khi báo lỗi
            if just_locked:
                self._raise_locked(emp, now)
            raise UnauthorizedError(INVALID_CREDENTIALS, code="ERR_INVALID_CREDENTIALS",
                                    details={"remaining_attempts": cfg.max_failed_logins - emp.failed_attempts})

        if emp.status != EmployeeStatus.ACTIVE:
            raise ForbiddenError("Tài khoản đã bị khóa. Vui lòng liên hệ Quản lý.", code="ERR_ACCOUNT_DISABLED")

        emp.failed_attempts, emp.locked_until, emp.last_login_at = 0, None, now
        shift = ShiftRepository(self.s).current(now)
        jti = new_jti()
        us = UserSession(employee_id=emp.employee_id, token_jti=jti, device_id=device_id,
                         shift_id=shift.shift_id if shift else None, login_time=now, last_activity_at=now,
                         is_active=True)
        self.s.add(us)
        self.s.flush()
        token, expires_in = create_access_token(employee_id=emp.employee_id, role=emp.role_id,
                                                session_id=us.session_id, jti=jti, shift_id=us.shift_id)
        self.uow.commit()
        return {"access_token": token, "token_type": "bearer", "expires_in": expires_in,
                "employee": self._brief(emp)}

    @staticmethod
    def _raise_locked(emp: Employee, now) -> None:
        remaining = int((emp.locked_until - now).total_seconds())
        raise LockedError("Nhập sai quá 5 lần. Tài khoản tạm khóa 5 phút.",
                          details={"retry_after_seconds": max(remaining, 1)})

    # ------------------------------------------------------------ UC-01: Đăng xuất
    def logout(self, user: CurrentUser) -> None:
        us = self.s.get(UserSession, user.session_id)
        if us and us.is_active:
            us.is_active, us.logout_time, us.revoked_reason = False, clock.now(), "LOGOUT"
        self.uow.commit()

    # ------------------------------------------------------------ Hồ sơ phiên hiện tại
    def me(self, user: CurrentUser) -> dict:
        emp = self.employees.get_or_404(user.employee_id)
        shift = ShiftRepository(self.s).current(clock.now())
        assignments = []
        if shift:
            rows = self.s.execute(
                select(ShiftAssignment, Area.area_name)
                .join(Area, Area.area_id == ShiftAssignment.area_id)
                .where(ShiftAssignment.employee_id == emp.employee_id, ShiftAssignment.shift_id == shift.shift_id,
                       ShiftAssignment.is_active.is_(True))
                .order_by(Area.display_order)
            ).all()
            assignments = [
                {"assignment_id": a.assignment_id, "area_id": a.area_id, "area_name": name,
                 "handover_status": a.handover_status.value,
                 "notification_routing_active": a.notification_routing_active}
                for a, name in rows
            ]
        return {
            "employee": self._brief(emp), "username": emp.username,
            "session_id": user.session_id, "device_id": user.device_id,
            "current_shift": None if shift is None else {
                "shift_id": shift.shift_id, "shift_name": shift.shift_name, "start_time": iso(shift.start_time),
                "end_time": iso(shift.end_time), "status": shift.status.value},
            "assignments": assignments,
        }

    @staticmethod
    def _brief(emp: Employee) -> dict:
        return {"employee_id": emp.employee_id, "full_name": emp.full_name, "role_id": emp.role_id,
                "default_screen": emp.role.default_screen}


__all__ = ["AuthService", "ShiftAssignmentRepository"]

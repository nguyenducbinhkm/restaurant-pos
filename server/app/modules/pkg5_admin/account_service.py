"""UC-19 — Quản lý tài khoản & phân quyền RBAC (EmployeeAccountController).

Luật chính:
  * Mật khẩu ≥ 8 ký tự có chữ & số, băm bcrypt; không bao giờ trả `password_hash`.
  * Không xóa cứng nhân viên — chỉ khóa (`LOCKED`) để giữ lịch sử giao dịch.
  * Khóa / đổi vai trò / đặt lại mật khẩu ⇒ thu hồi NGAY mọi phiên + đẩy `session.revoked`.
  * Không được tự khóa chính mình, không được khóa / hạ quyền Quản lý hoạt động cuối cùng (E2).
  * Mọi thao tác ghi `AuditLog` (EMPLOYEE_CREATED, ROLE_OR_LOCK_CHANGED, PASSWORD_RESET).
"""
from __future__ import annotations

from typing import Any

from sqlalchemy import or_, select

from app.db import UnitOfWork
from app.domain.enums import AuditAction, EmployeeStatus, RoleId
from app.domain.models import Employee, Role
from app.domain.repositories import EmployeeRepository, UserSessionRepository
from app.infra.audit import AuditLogService
from app.infra.clock import clock, iso
from app.infra.errors import ConflictError
from app.infra.security import CurrentUser, hash_password, validate_password_strength
from app.infra.subsystems.realtime.events import Ev, RealtimeEvent, room_employee
from app.modules.pkg5_admin.schemas import EmployeeCreate, EmployeePatch, EmployeeStatusIn, PasswordResetIn


def employee_dict(e: Employee) -> dict[str, Any]:
    return {"employee_id": e.employee_id, "username": e.username, "full_name": e.full_name, "phone": e.phone,
            "role_id": e.role_id, "role_name": e.role.role_name, "status": e.status.value,
            "last_login_at": iso(e.last_login_at), "created_at": iso(e.created_at)}


class AccountService:
    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow
        self.s = uow.session
        self.employees = EmployeeRepository(self.s)

    def list_roles(self) -> list[dict]:
        order = [r.value for r in RoleId]
        roles = sorted(self.s.scalars(select(Role)).all(), key=lambda r: order.index(r.role_id))
        return [{"role_id": r.role_id, "role_name": r.role_name, "default_screen": r.default_screen} for r in roles]

    def list_employees(self, *, q: str | None = None, role_id: str | None = None, status: str | None = None) -> list[dict]:
        conds = []
        if q:
            like = f"%{q.strip()}%"
            conds.append(or_(Employee.full_name.like(like), Employee.username.like(like), Employee.phone.like(like)))
        if role_id:
            conds.append(Employee.role_id == role_id)
        if status:
            conds.append(Employee.status == status)
        rows = self.employees.list(*conds, order_by=Employee.full_name)
        return [employee_dict(e) for e in rows]

    def create(self, data: EmployeeCreate, user: CurrentUser) -> dict:
        validate_password_strength(data.password)
        if self.employees.find_by_username(data.username):
            raise ConflictError("Tên đăng nhập đã tồn tại.", code="ERR_DUPLICATE_USERNAME", details={"field": "username"})
        e = Employee(username=data.username, full_name=data.full_name.strip(), phone=data.phone,
                     role_id=data.role_id.value, password_hash=hash_password(data.password),
                     status=EmployeeStatus.ACTIVE)
        self.employees.add(e)
        self.s.refresh(e)
        AuditLogService.write_immutable(self.s, AuditAction.EMPLOYEE_CREATED, target_entity="employees",
                                        target_id=e.employee_id, actor_id=user.employee_id,
                                        after={"username": e.username, "full_name": e.full_name, "role_id": e.role_id})
        self.uow.commit()
        return employee_dict(e)

    # ------------------------------------------------------------ bảo vệ & thu hồi phiên
    def _guard_last_manager(self, target: Employee, *, losing_manager: bool) -> None:
        if (losing_manager and target.role_id == RoleId.MANAGER and target.status == EmployeeStatus.ACTIVE
                and self.employees.count_active_managers() <= 1):
            raise ConflictError("Hệ thống phải duy trì tối thiểu 01 tài khoản Quản lý hoạt động.",
                                code="ERR_LAST_MANAGER")

    def _revoke(self, employee_id: int, reason: str) -> int:
        n = UserSessionRepository(self.s).revoke_all_by_employee(employee_id, reason, clock.now())
        self.uow.publish(RealtimeEvent(Ev.SESSION_REVOKED, (room_employee(employee_id),),
                                       {"employee_id": employee_id, "reason": reason}))
        return n

    # ------------------------------------------------------------ đổi thông tin / vai trò (A1)
    def update(self, employee_id: int, data: EmployeePatch, user: CurrentUser) -> dict:
        e = self.employees.get_or_404(employee_id, for_update=True)
        ch = data.model_dump(exclude_unset=True, exclude={"reason"})
        new_role = ch.get("role_id")
        role_changed = new_role is not None and new_role.value != e.role_id
        if role_changed:
            if e.employee_id == user.employee_id:
                raise ConflictError("Không thể tự đổi vai trò của chính mình.", code="ERR_CANNOT_CHANGE_SELF")
            self._guard_last_manager(e, losing_manager=new_role != RoleId.MANAGER)
        before = {"role_id": e.role_id}
        if "full_name" in ch:
            e.full_name = ch["full_name"].strip()
        if "phone" in ch:
            e.phone = ch["phone"]
        if role_changed:
            e.role_id = new_role.value
            self.s.flush()
            self.s.expire(e, ["role"])
            AuditLogService.write_immutable(self.s, AuditAction.ROLE_OR_LOCK_CHANGED, target_entity="employees",
                                            target_id=e.employee_id, actor_id=user.employee_id, before=before,
                                            after={"role_id": e.role_id}, reason=data.reason or "Đổi vai trò")
            self._revoke(e.employee_id, "ROLE_CHANGED")
        self.s.flush()
        self.uow.commit()
        return employee_dict(e)

    # ------------------------------------------------------------ khóa / mở khóa (A2)
    def set_status(self, employee_id: int, data: EmployeeStatusIn, user: CurrentUser) -> dict:
        e = self.employees.get_or_404(employee_id, for_update=True)
        target = EmployeeStatus(data.status)
        if target == e.status:
            return employee_dict(e)
        if target == EmployeeStatus.LOCKED:
            if e.employee_id == user.employee_id:
                raise ConflictError("Không thể tự khóa tài khoản của chính mình.", code="ERR_CANNOT_LOCK_SELF")
            self._guard_last_manager(e, losing_manager=True)
        before = {"status": e.status.value}
        e.status = target
        if target == EmployeeStatus.ACTIVE:
            e.failed_attempts, e.locked_until = 0, None
        self.s.flush()
        AuditLogService.write_immutable(self.s, AuditAction.ROLE_OR_LOCK_CHANGED, target_entity="employees",
                                        target_id=e.employee_id, actor_id=user.employee_id, before=before,
                                        after={"status": e.status.value}, reason=data.reason)
        if target == EmployeeStatus.LOCKED:
            self._revoke(e.employee_id, "ACCOUNT_LOCKED")
        self.uow.commit()
        return employee_dict(e)

    # ------------------------------------------------------------ đặt lại mật khẩu (A1)
    def reset_password(self, employee_id: int, data: PasswordResetIn, user: CurrentUser) -> dict:
        validate_password_strength(data.new_password)
        e = self.employees.get_or_404(employee_id, for_update=True)
        e.password_hash = hash_password(data.new_password)
        e.failed_attempts, e.locked_until = 0, None
        self.s.flush()
        AuditLogService.write_immutable(self.s, AuditAction.PASSWORD_RESET, target_entity="employees",
                                        target_id=e.employee_id, actor_id=user.employee_id,
                                        reason=data.reason or "Đặt lại mật khẩu")
        if e.employee_id != user.employee_id:
            self._revoke(e.employee_id, "PASSWORD_RESET")
        self.uow.commit()
        return employee_dict(e)

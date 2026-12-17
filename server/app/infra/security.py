"""Bảo mật (NFR-FUNC-01, NFR-CONS-01): băm mật khẩu bcrypt, JWT, phiên, RBAC `require_roles`.

Quy tắc phiên:
  * JWT mang `sub` (employee_id), `role`, `sid` (session_id), `jti`, `shift_id`, `exp`.
  * Mọi request kiểm tra phiên trong `user_sessions` còn hoạt động ⇒ thu hồi tức thì khi
    khóa tài khoản / đổi quyền (UC-19) hoặc chốt ca (UC-03).
  * Vai trò dùng POS/Web (Lễ tân, Thu ngân, Quản lý): tự khóa sau 30 phút không thao tác.
    Thiết bị Chạy bàn / KDS: giữ phiên suốt ca, hết hạn khi chốt ca.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import bcrypt
import jwt
from fastapi import Depends, Header
from sqlalchemy.orm import Session

from app import db
from app.config import get_settings
from app.domain.enums import EmployeeStatus, RoleId
from app.domain.models import Employee, UserSession
from app.infra.clock import clock
from app.infra.errors import BadRequestError, ForbiddenError, UnauthorizedError
from app.infra.request_context import set_user_id

IDLE_TIMEOUT_ROLES = {RoleId.RECEPTIONIST, RoleId.CASHIER, RoleId.MANAGER}
_ACTIVITY_WRITE_INTERVAL = timedelta(seconds=60)
_PASSWORD_RE = re.compile(r"^(?=.*[A-Za-zÀ-ỹ])(?=.*\d).{8,128}$")
# Băm giả để so sánh khi không có tài khoản — tránh lộ "tài khoản tồn tại" qua thời gian phản hồi
_DUMMY_HASH = bcrypt.hashpw(b"dummy-password-1", bcrypt.gensalt(4))


# ---------------------------------------------------------------- Mật khẩu
def validate_password_strength(raw: str) -> None:
    if not _PASSWORD_RE.match(raw or ""):
        raise BadRequestError(
            "Mật khẩu phải có ít nhất 8 ký tự, gồm cả chữ và số.", code="ERR_WEAK_PASSWORD")


def hash_password(raw: str) -> str:
    return bcrypt.hashpw(raw.encode("utf-8"), bcrypt.gensalt(get_settings().bcrypt_cost)).decode("ascii")


def verify_password(raw: str, password_hash: str | None) -> bool:
    try:
        return bcrypt.checkpw(raw.encode("utf-8"), (password_hash or "").encode("ascii") or _DUMMY_HASH)
    except ValueError:
        return False


def burn_password_check(raw: str) -> None:
    bcrypt.checkpw(raw.encode("utf-8"), _DUMMY_HASH)


# ---------------------------------------------------------------- JWT
def new_jti() -> str:
    return str(uuid.uuid4())


def create_access_token(*, employee_id: int, role: str, session_id: int, jti: str,
                        shift_id: int | None) -> tuple[str, int]:
    s = get_settings()
    ttl = timedelta(minutes=s.access_token_ttl_minutes)
    issued = datetime.now(UTC)   # exp theo đồng hồ thật (PyJWT so với UTC); `clock` chỉ cho nghiệp vụ
    payload = {
        "sub": str(employee_id), "role": role, "sid": session_id, "jti": jti, "shift_id": shift_id,
        "iat": issued, "exp": issued + ttl,
    }
    return jwt.encode(payload, s.jwt_secret, algorithm=s.jwt_algorithm), int(ttl.total_seconds())


def decode_token(token: str) -> dict[str, Any]:
    s = get_settings()
    try:
        return jwt.decode(token, s.jwt_secret, algorithms=[s.jwt_algorithm], options={"require": ["exp", "sub", "jti"]})
    except jwt.ExpiredSignatureError as exc:
        raise UnauthorizedError("Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.", code="ERR_TOKEN_EXPIRED") from exc
    except jwt.PyJWTError as exc:
        raise UnauthorizedError() from exc


# ---------------------------------------------------------------- Người dùng hiện tại
@dataclass(frozen=True)
class CurrentUser:
    employee_id: int
    role: RoleId
    session_id: int
    shift_id: int | None
    full_name: str
    device_id: str


def authenticate_token(token: str, session: Session, *, touch: bool = True) -> CurrentUser:
    """Xác thực JWT + phiên CSDL. Dùng chung cho REST và WebSocket."""
    claims = decode_token(token)
    us = session.get(UserSession, claims.get("sid"))
    if us is None or us.token_jti != claims["jti"] or not us.is_active:
        raise UnauthorizedError("Phiên đăng nhập đã bị thu hồi. Vui lòng đăng nhập lại.", code="ERR_SESSION_REVOKED")
    emp = session.get(Employee, us.employee_id)
    if emp is None or emp.status != EmployeeStatus.ACTIVE:
        raise UnauthorizedError("Tài khoản không còn hoạt động.", code="ERR_SESSION_REVOKED")

    role = RoleId(emp.role_id)
    now = clock.now()
    idle = timedelta(minutes=get_settings().idle_timeout_minutes)
    if role in IDLE_TIMEOUT_ROLES and now - us.last_activity_at > idle:
        us.is_active, us.logout_time, us.revoked_reason = False, now, "IDLE_TIMEOUT"
        session.commit()
        raise UnauthorizedError("Phiên đã tự khóa sau 30 phút không thao tác.", code="ERR_SESSION_IDLE_TIMEOUT")
    if touch and now - us.last_activity_at >= _ACTIVITY_WRITE_INTERVAL:
        us.last_activity_at = now
        session.commit()

    return CurrentUser(emp.employee_id, role, us.session_id, us.shift_id, emp.full_name, us.device_id)


def _bearer(authorization: str | None) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise UnauthorizedError()
    return authorization.split(" ", 1)[1].strip()


def get_current_user(authorization: str | None = Header(default=None)) -> CurrentUser:
    session = db.SessionLocal()
    try:
        user = authenticate_token(_bearer(authorization), session)
    finally:
        session.close()
    set_user_id(user.employee_id)
    return user


def require_roles(*roles: RoleId):
    """Dependency RBAC phía Server: `Depends(require_roles(RoleId.WAITER))` — trái quyền ⇒ 403."""
    allowed = frozenset(roles)

    def _dep(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if allowed and user.role not in allowed:
            raise ForbiddenError(details={"role": user.role.value, "allowed": sorted(r.value for r in allowed)})
        return user

    _dep.allowed_roles = allowed  # type: ignore[attr-defined]  — dùng cho test phủ RBAC
    return _dep


ALL_ROLES = tuple(RoleId)

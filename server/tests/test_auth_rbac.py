"""UC-01 Đăng nhập / Đăng xuất · khóa 5 phút · hết phiên 30 phút · RBAC phía Server (NFR-FUNC-01, NFR-CONS-01)."""
from __future__ import annotations

from datetime import timedelta

from fastapi import Depends, FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app.domain.enums import EmployeeStatus, RoleId
from app.infra.clock import clock
from app.infra.errors import install_exception_handlers
from app.infra.security import get_current_user, require_roles

PUBLIC_ENDPOINTS = {("POST", "/api/v1/auth/login"), ("POST", "/api/v1/payments/vietqr/webhook")}


def test_login_success_returns_token_and_default_screen(login, make_employee):
    emp = make_employee(RoleId.WAITER)
    r = login(emp.username)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["meta"]["request_id"].startswith("req_")
    data = body["data"]
    assert data["token_type"] == "bearer" and data["access_token"]
    assert data["employee"]["role_id"] == "WAITER"
    assert data["employee"]["default_screen"] == "/waiter/tables"


def test_wrong_password_then_lock_after_5_attempts(login, make_employee):
    emp = make_employee(RoleId.CASHIER)
    for i in range(4):
        r = login(emp.username, "Sai@12345")
        assert r.status_code == 401
        assert r.json()["error"]["code"] == "ERR_INVALID_CREDENTIALS"
        assert r.json()["error"]["details"]["remaining_attempts"] == 4 - i
    r = login(emp.username, "Sai@12345")
    assert r.status_code == 423 and r.json()["error"]["code"] == "ERR_ACCOUNT_TEMPORARILY_LOCKED"
    # Đúng mật khẩu vẫn bị khóa trong 5 phút
    assert login(emp.username).status_code == 423
    clock.advance(timedelta(minutes=5, seconds=1))
    assert login(emp.username).status_code == 200


def test_unknown_user_gets_generic_error(login):
    r = login("khong_ton_tai", "Abc@12345")
    assert r.status_code == 401 and r.json()["error"]["message"] == "Sai tên đăng nhập hoặc mật khẩu."


def test_disabled_account_cannot_login(login, make_employee):
    emp = make_employee(RoleId.WAITER, status=EmployeeStatus.LOCKED)
    r = login(emp.username)
    assert r.status_code == 403 and r.json()["error"]["code"] == "ERR_ACCOUNT_DISABLED"


def test_me_and_logout_revokes_session(client, auth_header, make_employee):
    emp = make_employee(RoleId.RECEPTIONIST)
    h = auth_header(emp)
    me = client.get("/api/v1/auth/me", headers=h)
    assert me.status_code == 200 and me.json()["data"]["employee"]["employee_id"] == emp.employee_id
    assert client.post("/api/v1/auth/logout", headers=h).status_code == 200
    r = client.get("/api/v1/auth/me", headers=h)
    assert r.status_code == 401 and r.json()["error"]["code"] == "ERR_SESSION_REVOKED"


def test_missing_or_bad_token(client):
    assert client.get("/api/v1/auth/me").status_code == 401
    r = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer abc.def.ghi"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "ERR_UNAUTHORIZED"


def test_idle_timeout_applies_to_pos_roles_only(client, auth_header, make_employee):
    cashier, waiter = make_employee(RoleId.CASHIER), make_employee(RoleId.WAITER)
    hc, hw = auth_header(cashier), auth_header(waiter)
    clock.advance(timedelta(minutes=31))
    r = client.get("/api/v1/auth/me", headers=hc)
    assert r.status_code == 401 and r.json()["error"]["code"] == "ERR_SESSION_IDLE_TIMEOUT"
    assert client.get("/api/v1/auth/me", headers=hw).status_code == 200   # thiết bị chạy bàn giữ phiên suốt ca


def test_require_roles_returns_403(session_factory, make_employee, auth_header):
    """Endpoint chỉ dành cho MANAGER: vai trò khác ⇒ 403 ERR_FORBIDDEN_ROLE."""
    mini = FastAPI()
    install_exception_handlers(mini)

    @mini.get("/only-manager")
    def only_manager(user=Depends(require_roles(RoleId.MANAGER))):
        return {"ok": user.employee_id}

    mgr, waiter = make_employee(RoleId.MANAGER), make_employee(RoleId.WAITER)
    hm, hw = auth_header(mgr), auth_header(waiter)
    with TestClient(mini) as c:
        assert c.get("/only-manager", headers=hm).status_code == 200
        r = c.get("/only-manager", headers=hw)
    assert r.status_code == 403 and r.json()["error"]["code"] == "ERR_FORBIDDEN_ROLE"


def _requires_auth(dependant) -> bool:
    for d in dependant.dependencies:
        if d.call is get_current_user or getattr(d.call, "allowed_roles", None) is not None or _requires_auth(d):
            return True
    return False


def _iter_api_routes(routes, nested: bool = False):
    """Duyệt router con gắn dưới /api/v1 (FastAPI mới bọc router con trong _IncludedRouter); bỏ /health."""
    for r in routes:
        if isinstance(r, APIRoute) and nested:
            yield r
        elif hasattr(r, "original_router"):
            yield from _iter_api_routes(r.original_router.routes, nested=True)


def test_every_api_endpoint_is_protected():
    """NFR-FUNC-01: 100% endpoint /api/v1 (trừ đăng nhập & webhook ngân hàng) phải qua RBAC."""
    from app.main import app

    public_suffixes = {(m, p.removeprefix("/api/v1")) for m, p in PUBLIC_ENDPOINTS}
    checked, unprotected = 0, []
    for route in _iter_api_routes(app.routes):
        for method in route.methods:
            checked += 1
            if (method, route.path) not in public_suffixes and not _requires_auth(route.dependant):
                unprotected.append(f"{method} {route.path}")
    api_ops = sum(len(v) for p, v in app.openapi()["paths"].items() if p.startswith("/api/v1"))
    assert checked == api_ops, "phải kiểm tra đủ mọi thao tác API"
    assert unprotected == []

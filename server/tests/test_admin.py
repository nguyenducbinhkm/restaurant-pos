"""Giai đoạn 4 — UC-17 Thực đơn & KM · UC-18 Khu/bàn/ca/phân công/cấu hình · UC-19 Tài khoản & RBAC."""
from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.domain.enums import AuditAction, DiningTableStatus, RoleId, TicketType
from app.domain.models import AuditLog, DiningTable, MenuItem, OrderItem, OrderTicket, TableOrder
from app.infra.clock import clock
from app.infra.subsystems.realtime.events import Ev

API = "/api/v1/admin"


@pytest.fixture()
def mgr(make_employee, auth_header):
    emp = make_employee(RoleId.MANAGER)
    return emp, auth_header(emp)


def _audits(session, action: AuditAction, target_id) -> list[AuditLog]:
    return list(session.scalars(select(AuditLog).where(AuditLog.action_type == action,
                                                       AuditLog.target_id == str(target_id))))


# ================================================================ UC-17
def _new_item(client, h, **kw):
    body = {"item_code": f"T-{uuid.uuid4().hex[:6]}", "name": f"Món thử {uuid.uuid4().hex[:4]}", "category_id": 2,
            "station_id": "KITCHEN", "current_price": 50000, **kw}
    return client.post(f"{API}/menu-items", json=body, headers=h)


def test_menu_crud_and_rbac(client, mgr, make_employee, auth_header, recorder):
    _, h = mgr
    r = _new_item(client, h, name="Bê tái chanh")
    assert r.status_code == 201, r.text
    item = r.json()["data"]
    assert item["category_name"] == "Khai vị" and item["is_active"] is True
    assert any(e.event == Ev.MENU_UPDATED for e in recorder.sent)
    # trùng mã ⇒ 409
    dup = _new_item(client, h, item_code=item["item_code"])
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "ERR_DUPLICATE_CODE"
    # chạy bàn chỉ xem được, không thêm được (403)
    hw = auth_header(make_employee(RoleId.WAITER))
    assert client.get(f"{API}/menu-items", headers=hw).status_code == 200
    assert _new_item(client, hw).status_code == 403
    # giá âm ⇒ 422
    assert _new_item(client, h, current_price=-1).status_code == 422


def test_price_change_keeps_snapshot_and_is_audited(client, mgr, session, make_employee):
    """NFR-FUNC-03: đổi giá không làm đổi giá đã chốt của món đã gọi."""
    _, h = mgr
    waiter = make_employee(RoleId.WAITER)
    item = session.scalar(select(MenuItem).where(MenuItem.item_code == "MN-020"))   # Nộm sứa 85.000
    order = TableOrder(order_code=f"ORD-{uuid.uuid4().hex[:8]}", shift_id=2, opened_by=waiter.employee_id,
                       guest_count=2, opened_at=clock.now())
    session.add(order)
    session.flush()
    ticket = OrderTicket(order_id=order.order_id, ticket_number="T001", ticket_type=TicketType.INITIAL,
                         created_by=waiter.employee_id, sent_at=clock.now())
    session.add(ticket)
    session.flush()
    oi = OrderItem(ticket_id=ticket.ticket_id, menu_item_id=item.menu_item_id, station_id="KITCHEN", quantity=2,
                   locked_unit_price=item.current_price)
    session.add(oi)
    session.commit()

    r = client.patch(f"{API}/menu-items/{item.menu_item_id}", json={"current_price": 95000}, headers=h)
    assert r.status_code == 200 and r.json()["data"]["current_price"] == 95000
    session.expire_all()
    assert int(session.get(OrderItem, oi.order_item_id).locked_unit_price) == 85000
    log = _audits(session, AuditAction.MENU_PRICE_UPDATE, item.menu_item_id)
    assert log and log[0].before_value == {"current_price": 85000} and log[0].after_value == {"current_price": 95000}

    # Món đã từng bán ⇒ "xóa" chỉ ẩn mềm
    r = client.delete(f"{API}/menu-items/{item.menu_item_id}", headers=h)
    assert r.json()["data"]["action"] == "SOFT_DISABLED"
    assert _audits(session, AuditAction.MENU_DISABLE, item.menu_item_id)


def test_unused_item_is_deleted(client, mgr):
    _, h = mgr
    item = _new_item(client, h).json()["data"]
    r = client.delete(f"{API}/menu-items/{item['menu_item_id']}", headers=h)
    assert r.json()["data"]["action"] == "DELETED"


def test_category_with_active_items_cannot_be_disabled(client, mgr):
    _, h = mgr
    r = client.put(f"{API}/menu-categories/1", json={"category_name": "Bia & Đồ uống", "display_order": 1,
                                                       "is_active": False}, headers=h)
    assert r.status_code == 409 and r.json()["error"]["code"] == "ERR_CATEGORY_NOT_EMPTY"


def test_promotion_validation(client, mgr, make_employee, auth_header):
    _, h = mgr
    now = clock.now()
    body = {"promo_code": "KM-TEST", "name": "Thử", "discount_type": "PERCENT", "discount_value": 120,
            "valid_from": now.isoformat(), "valid_to": (now + timedelta(days=1)).isoformat()}
    assert client.post(f"{API}/promotions", json=body, headers=h).status_code == 422   # > 100%
    body["discount_value"] = 10
    r = client.post(f"{API}/promotions", json=body, headers=h)
    assert r.status_code == 201 and r.json()["data"]["is_running"] is True
    hc = auth_header(make_employee(RoleId.CASHIER))
    assert client.get(f"{API}/promotions", headers=hc).status_code == 200       # Thu ngân được xem để áp mã
    assert client.post(f"{API}/promotions", json=body, headers=hc).status_code == 403


# ================================================================ UC-18
def test_table_create_and_busy_table_cannot_be_hidden(client, mgr, session):
    _, h = mgr
    r = client.post(f"{API}/tables", json={"table_number": "a13", "area_id": 1, "capacity": 4}, headers=h)
    assert r.status_code == 201
    t = r.json()["data"]
    assert t["table_number"] == "A13" and t["status"] == "TRONG" and t["version"] == 1
    assert client.post(f"{API}/tables", json={"table_number": "A13", "area_id": 1, "capacity": 4},
                       headers=h).status_code == 409
    busy = session.scalar(select(DiningTable).where(DiningTable.table_number == "A05"))
    busy.status = DiningTableStatus.CO_KHACH
    session.commit()
    r = client.patch(f"{API}/tables/{busy.table_id}", json={"is_active": False}, headers=h)
    assert r.status_code == 409 and r.json()["error"]["code"] == "ERR_TABLE_BUSY"
    # đổi vị trí trên sơ đồ thì luôn được
    r = client.put(f"{API}/floor-layout", json={"positions": [{"table_id": busy.table_id, "pos_x": 5, "pos_y": 3}]},
                   headers=h)
    assert r.status_code == 200


def test_table_with_upcoming_reservation_cannot_be_hidden(evening_shift, client, mgr, session):
    _, h = mgr                                                  # 18:00 — trước giờ hẹn 19:00 của lịch đặt mẫu
    a03 = session.scalar(select(DiningTable).where(DiningTable.table_number == "A03"))
    r = client.patch(f"{API}/tables/{a03.table_id}", json={"is_active": False}, headers=h)
    assert r.status_code == 409 and r.json()["error"]["code"] == "ERR_TABLE_HAS_RESERVATION"


def test_shift_assignment_rules(client, mgr, make_employee, recorder):
    _, h = mgr
    day = (clock.now() + timedelta(days=30)).date().isoformat()
    r = client.post(f"{API}/shifts", json={"shift_date": day, "shift_name": "Ca tối", "start": "17:00", "end": "23:00"},
                    headers=h)
    assert r.status_code == 201, r.text
    shift_id = r.json()["data"]["shift_id"]
    overlap = client.post(f"{API}/shifts", json={"shift_date": day, "shift_name": "Ca muộn", "start": "22:00",
                                                 "end": "02:00"}, headers=h)
    assert overlap.status_code == 409 and overlap.json()["error"]["code"] == "ERR_SHIFT_OVERLAP"

    waiter = make_employee(RoleId.WAITER)
    cashier = make_employee(RoleId.CASHIER)
    bad = client.put(f"{API}/shift-assignments", json={"shift_id": shift_id, "assignments": [
        {"employee_id": cashier.employee_id, "area_id": 1}]}, headers=h)
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "ERR_INVALID_ASSIGNEE"

    ok = client.put(f"{API}/shift-assignments", json={"shift_id": shift_id, "assignments": [
        {"employee_id": waiter.employee_id, "area_id": 1}]}, headers=h)
    data = ok.json()["data"]
    assert ok.status_code == 200 and len(data["assignments"]) == 1
    assert set(data["unassigned_areas"]) == {"Ngoài trời", "Phòng VIP"}          # cảnh báo khu bỏ trống (E2)
    assert any(e.event == Ev.FLOOR_MAP_UPDATED for e in recorder.sent)
    # gỡ phân công ⇒ danh sách rỗng
    empty = client.put(f"{API}/shift-assignments", json={"shift_id": shift_id, "assignments": []}, headers=h)
    assert empty.json()["data"]["assignments"] == []


def test_system_config_change_is_audited_and_broadcast(client, mgr, session, recorder, make_employee, auth_header):
    emp, h = mgr
    r = client.patch(f"{API}/system-configs", json={"vat_rate": 10, "lock_before_minutes": 45}, headers=h)
    assert r.status_code == 200 and r.json()["data"]["vat_rate"] == 10
    assert any(e.event == Ev.CONFIG_RELOADED and e.payload["lock_before_minutes"] == 45 for e in recorder.sent)
    assert _audits(session, AuditAction.CONFIG_CHANGED, 1)
    assert client.patch(f"{API}/system-configs", json={"vat_rate": 5}, headers=h).status_code == 422
    bad = client.patch(f"{API}/system-configs", json={"kds_warn_yellow_min": 30, "kds_warn_red_min": 20}, headers=h)
    assert bad.status_code == 400
    # mọi vai trò đọc được cấu hình (KDS cần ngưỡng màu)
    hk = auth_header(make_employee(RoleId.KITCHEN_BAR))
    assert client.get(f"{API}/system-configs", headers=hk).status_code == 200


# ================================================================ UC-19
def test_create_employee_and_login(client, mgr, login, session):
    _, h = mgr
    weak = client.post(f"{API}/employees", json={"username": "nv_moi", "full_name": "NV Mới", "role_id": "WAITER",
                                                 "password": "abcdefgh"}, headers=h)
    assert weak.status_code == 400 and weak.json()["error"]["code"] == "ERR_WEAK_PASSWORD"
    r = client.post(f"{API}/employees", json={"username": "nv_moi", "full_name": "NV Mới", "role_id": "WAITER",
                                              "password": "Moi@12345"}, headers=h)
    assert r.status_code == 201 and "password_hash" not in r.json()["data"]
    assert _audits(session, AuditAction.EMPLOYEE_CREATED, r.json()["data"]["employee_id"])
    assert login("nv_moi", "Moi@12345").status_code == 200
    dup = client.post(f"{API}/employees", json={"username": "nv_moi", "full_name": "X", "role_id": "WAITER",
                                                "password": "Moi@12345"}, headers=h)
    assert dup.status_code == 409


def test_lock_employee_revokes_session_immediately(client, mgr, make_employee, auth_header, recorder):
    _, h = mgr
    waiter = make_employee(RoleId.WAITER)
    hw = auth_header(waiter)
    assert client.get("/api/v1/auth/me", headers=hw).status_code == 200
    r = client.patch(f"{API}/employees/{waiter.employee_id}/status", json={"status": "LOCKED", "reason": "Nghỉ việc"},
                     headers=h)
    assert r.status_code == 200 and r.json()["data"]["status"] == "LOCKED"
    assert any(e.event == Ev.SESSION_REVOKED and e.payload["employee_id"] == waiter.employee_id for e in recorder.sent)
    me = client.get("/api/v1/auth/me", headers=hw)
    assert me.status_code == 401 and me.json()["error"]["code"] == "ERR_SESSION_REVOKED"


def test_cannot_lock_or_demote_self(client, mgr):
    emp, h = mgr
    r = client.patch(f"{API}/employees/{emp.employee_id}/status", json={"status": "LOCKED", "reason": "thử"}, headers=h)
    assert r.status_code == 409 and r.json()["error"]["code"] == "ERR_CANNOT_LOCK_SELF"
    r = client.patch(f"{API}/employees/{emp.employee_id}", json={"role_id": "CASHIER"}, headers=h)
    assert r.status_code == 409 and r.json()["error"]["code"] == "ERR_CANNOT_CHANGE_SELF"


def test_last_active_manager_guard(uow, session, make_employee):
    """E2: không được khóa / hạ quyền Quản lý hoạt động cuối cùng (kiểm tra ở tầng Service)."""
    from app.domain.enums import EmployeeStatus
    from app.domain.models import Employee
    from app.infra.errors import ConflictError
    from app.modules.pkg5_admin.account_service import AccountService

    last = make_employee(RoleId.MANAGER)
    for e in session.scalars(select(Employee).where(Employee.role_id == "MANAGER",
                                                    Employee.employee_id != last.employee_id)):
        e.status = EmployeeStatus.LOCKED
    session.commit()
    with pytest.raises(ConflictError) as exc:
        AccountService(uow)._guard_last_manager(last, losing_manager=True)
    assert exc.value.code == "ERR_LAST_MANAGER"
    AccountService(uow)._guard_last_manager(last, losing_manager=False)     # giữ vai trò Quản lý thì không chặn

"""Giai đoạn 5 — UC-02 Nhận ca · UC-05 Sơ đồ bàn · UC-06 Xếp / ghép / chuyển / tách bàn."""
from __future__ import annotations

import pytest
from sqlalchemy import select

from app.domain.enums import RoleId, TicketType
from app.domain.models import DiningTable, OrderItem, OrderTicket, ShiftAssignment, TableOrder
from app.infra.clock import clock
from app.infra.subsystems.realtime.events import Ev

MAP = "/api/v1/tables/map"
ACT = "/api/v1/tables/assign-or-move"


@pytest.fixture(autouse=True)
def evening(evening_shift):
    """Ca tối hôm nay, đồng hồ 18:00 (xem conftest.evening_shift)."""
    return evening_shift


@pytest.fixture()
def rec_h(make_employee, auth_header):
    return auth_header(make_employee(RoleId.RECEPTIONIST))


def tables_by_number(client, h) -> dict[str, dict]:
    r = client.get(MAP, headers=h)
    assert r.status_code == 200, r.text
    return {t["table_number"]: t for t in r.json()["data"]["tables"]}


def act(client, h, action, numbers, tmap, **kw):
    ids = [tmap[n]["table_id"] for n in numbers]
    target = kw.pop("target", None)
    body = {"action": action, "source_table_ids": ids,
            "expected_versions": {str(tmap[n]["table_id"]): tmap[n]["version"] for n in numbers + ([target] if target else [])},
            **kw}
    if target:
        body["target_table_id"] = tmap[target]["table_id"]
    return client.post(ACT, json=body, headers=h)


# ------------------------------------------------------------------ UC-05
def test_map_shows_status_load_and_reservation_lock(client, rec_h):
    r = client.get(MAP, headers=rec_h).json()["data"]
    assert len(r["tables"]) == 24 and r["shift"]["shift_name"] == "Ca tối"
    assert {a["area_name"]: a["total"] for a in r["areas"]} == {"Trong nhà": 12, "Ngoài trời": 8, "Phòng VIP": 4}
    t = {x["table_number"]: x for x in r["tables"]}
    assert t["A03"]["reservation"]["in_lock_window"] is True           # 19:00 − 60p = 18:00
    assert t["A07"]["reservation"]["in_lock_window"] is False          # 20:30 còn xa


def test_map_rbac(client, make_employee, auth_header):
    assert client.get(MAP, headers=auth_header(make_employee(RoleId.KITCHEN_BAR))).status_code == 403


# ------------------------------------------------------------------ UC-06 xếp khách
def test_assign_walkin_creates_order_and_broadcasts(client, rec_h, recorder, make_employee, auth_header):
    tm = tables_by_number(client, rec_h)
    r = act(client, rec_h, "ASSIGN_WALKIN", ["A01"], tm, guest_count=4)
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["order_code"].startswith("ORD-") and d["tables"][0]["status"] == "CO_KHACH"
    assert d["tables"][0]["version"] == tm["A01"]["version"] + 1
    ev = [e for e in recorder.sent if e.event == Ev.TABLE_STATUS_CHANGED]
    assert ev and "area:1" in ev[-1].rooms and ev[-1].payload["to"] == "CO_KHACH"
    # Chạy bàn khu Trong nhà thấy bàn ở mức ưu tiên Vàng (khách mới ngồi, chưa ghi món)
    a01 = tables_by_number(client, rec_h)["A01"]
    assert a01["priority"] == "YELLOW" and a01["order"]["guest_count"] == 4


def test_cannot_assign_reserved_table_but_far_reservation_only_warns(client, rec_h):
    tm = tables_by_number(client, rec_h)
    r = act(client, rec_h, "ASSIGN_WALKIN", ["A03"], tm, guest_count=2)
    assert r.status_code == 409 and r.json()["error"]["code"] == "ERR_TABLE_RESERVED"
    r = act(client, rec_h, "ASSIGN_WALKIN", ["A07"], tm, guest_count=2)
    assert r.status_code == 200 and "20:30" in r.json()["data"]["notice"]


def test_two_staff_same_table_only_one_wins(client, rec_h, make_employee, auth_header):
    """NFR-REL-03: Lễ tân và Chạy bàn cùng xếp khách vào A02 với cùng version ⇒ người sau nhận 409."""
    waiter_h = auth_header(make_employee(RoleId.WAITER))
    tm = tables_by_number(client, rec_h)
    first = act(client, rec_h, "ASSIGN_WALKIN", ["A02"], tm, guest_count=2)
    second = act(client, waiter_h, "ASSIGN_WALKIN", ["A02"], tm, guest_count=3)
    assert first.status_code == 200
    assert second.status_code == 409 and second.json()["error"]["code"] == "ERR_TABLE_VERSION_MISMATCH"
    assert tables_by_number(client, rec_h)["A02"]["order"]["guest_count"] == 2


# ------------------------------------------------------------------ ghép / chuyển / tách
def test_merge_new_group_then_add_table(client, rec_h):
    tm = tables_by_number(client, rec_h)
    r = act(client, rec_h, "MERGE", ["A08", "A09"], tm, guest_count=10, primary_table_id=tm["A08"]["table_id"])
    assert r.status_code == 200, r.text
    order_id = r.json()["data"]["order_id"]
    tm = tables_by_number(client, rec_h)
    group = tm["A08"]["merged_group_id"]
    assert group and tm["A09"]["merged_group_id"] == group and tm["A09"]["status"] == "CO_KHACH"
    r = act(client, rec_h, "MERGE", ["A08", "A10"], tm, guest_count=14)      # thêm A10 vào cụm đang ăn
    assert r.status_code == 200 and r.json()["data"]["order_id"] == order_id
    tm = tables_by_number(client, rec_h)
    assert {tm[n]["merged_group_id"] for n in ("A08", "A09", "A10")} == {group}
    assert tm["A10"]["order"]["guest_count"] == 14


def test_move_keeps_order_items_and_notifies_kds(client, rec_h, session, recorder):
    tm = tables_by_number(client, rec_h)
    order_id = act(client, rec_h, "ASSIGN_WALKIN", ["A05"], tm, guest_count=3).json()["data"]["order_id"]
    order = session.get(TableOrder, order_id)
    t = OrderTicket(order_id=order_id, ticket_number="T001", ticket_type=TicketType.INITIAL,
                    created_by=order.opened_by, sent_at=clock.now())
    session.add(t)
    session.flush()
    session.add(OrderItem(ticket_id=t.ticket_id, menu_item_id=1, station_id="BEER_BAR", quantity=4, locked_unit_price=15000))
    session.commit()

    tm = tables_by_number(client, rec_h)
    r = act(client, rec_h, "MOVE", ["A05"], tm, target="A06", old_table_next_status="CHO_DON")
    assert r.status_code == 200, r.text
    assert r.json()["data"]["order_id"] == order_id                       # cùng phiên phục vụ
    tm = tables_by_number(client, rec_h)
    assert tm["A05"]["status"] == "CHO_DON" and tm["A06"]["status"] == "CO_KHACH"
    assert tm["A06"]["order"]["order_id"] == order_id and tm["A06"]["order"]["items_total"] == 60000
    kds = [e for e in recorder.sent if e.event == Ev.KDS_TABLE_CHANGED]
    assert kds and kds[-1].payload["to_table"] == "A06" and "kds:KITCHEN" in kds[-1].rooms


def test_split_table_from_group(client, rec_h):
    tm = tables_by_number(client, rec_h)
    act(client, rec_h, "MERGE", ["A11", "A12"], tm, guest_count=8)
    tm = tables_by_number(client, rec_h)
    r = act(client, rec_h, "SPLIT", ["A12"], tm, old_table_next_status="TRONG")
    assert r.status_code == 200, r.text
    tm = tables_by_number(client, rec_h)
    assert tm["A12"]["status"] == "TRONG" and tm["A12"]["order"] is None
    assert tm["A11"]["merged_group_id"] is None and tm["A11"]["order"] is not None


def test_cannot_act_outside_open_shift(client, rec_h):
    tm = tables_by_number(client, rec_h)
    clock.freeze(clock.now().replace(hour=3))
    r = act(client, rec_h, "ASSIGN_WALKIN", ["A01"], tm, guest_count=2)
    assert r.status_code == 409 and r.json()["error"]["code"] == "ERR_NO_OPEN_SHIFT"


def test_cashier_cannot_assign(client, make_employee, auth_header, rec_h):
    tm = tables_by_number(client, rec_h)
    hc = auth_header(make_employee(RoleId.CASHIER))
    assert act(client, hc, "ASSIGN_WALKIN", ["A01"], tm, guest_count=2).status_code == 403


# ------------------------------------------------------------------ UC-02 nhận ca
def test_receive_shift_enables_area_routing(client, login, make_employee, session, evening_shift):
    waiter = make_employee(RoleId.WAITER)
    session.add(ShiftAssignment(shift_id=evening_shift, employee_id=waiter.employee_id, area_id=2, created_by=1))
    session.commit()
    token = login(waiter.username).json()["data"]["access_token"]
    h = {"Authorization": f"Bearer {token}"}
    info = client.get("/api/v1/shifts/current/receive-info", headers=h).json()["data"]
    assert info["received"] is False and [a["area_name"] for a in info["areas"]] == ["Ngoài trời"]
    m = client.get(MAP, headers=h).json()["data"]
    assert m["my_area_ids"] == [2] and m["shift_received"] is False

    r = client.post(f"/api/v1/shifts/{evening_shift}/receive", headers=h)
    assert r.status_code == 200 and r.json()["data"]["received"] is True
    a = session.scalar(select(ShiftAssignment).where(ShiftAssignment.employee_id == waiter.employee_id))
    session.refresh(a)
    assert a.notification_routing_active is True and a.handover_status.value == "ACTIVE"
    with client.websocket_connect(f"/ws/v1/connect?token={token}&device_id=PHONE") as ws:
        assert "area:2" in ws.receive_json()["payload"]["rooms"]        # nhận thông báo đúng khu


def test_receive_without_assignment_or_too_early(client, make_employee, auth_header, evening_shift):
    h = auth_header(make_employee(RoleId.WAITER))
    r = client.post(f"/api/v1/shifts/{evening_shift}/receive", headers=h)
    assert r.status_code == 404 and r.json()["error"]["code"] == "ERR_NO_ASSIGNMENT"
    clock.freeze(clock.now().replace(hour=12))
    r = client.post(f"/api/v1/shifts/{evening_shift}/receive", headers=h)
    assert r.json()["error"]["code"] == "ERR_SHIFT_NOT_STARTED"


def test_seed_tables_untouched(session):
    """Mọi thay đổi trong test đều rollback — bàn mẫu vẫn TRONG."""
    assert {t.status.value for t in session.scalars(select(DiningTable))} == {"TRONG"}

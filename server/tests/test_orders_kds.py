"""Giai đoạn 6 — UC-08 Gửi món · UC-09 Bưng ra bàn · UC-10 Hủy/sửa món chờ · UC-13 KDS & báo món xong đúng khu."""
from __future__ import annotations

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.domain.enums import MenuAvailability, RoleId
from app.domain.models import MenuItem, Notification, OrderTicket, ShiftAssignment
from app.infra.clock import clock
from app.infra.subsystems.realtime.events import Ev


@pytest.fixture(autouse=True)
def evening(evening_shift):
    """Ca tối hôm nay, đồng hồ 18:00 (xem conftest.evening_shift)."""
    return evening_shift


@pytest.fixture()
def staff(make_employee, auth_header, session, evening_shift):
    rec, waiter, cook = make_employee(RoleId.RECEPTIONIST), make_employee(RoleId.WAITER), make_employee(RoleId.KITCHEN_BAR)
    session.add(ShiftAssignment(shift_id=evening_shift, employee_id=waiter.employee_id, area_id=1, created_by=1,
                                notification_routing_active=True))
    session.commit()
    return {"rec": auth_header(rec), "waiter": auth_header(waiter), "cook": auth_header(cook), "waiter_id": waiter.employee_id}


def open_table(client, h, number="A01", guests=4) -> int:
    tm = {t["table_number"]: t for t in client.get("/api/v1/tables/map", headers=h).json()["data"]["tables"]}
    t = tm[number]
    r = client.post("/api/v1/tables/assign-or-move", headers=h, json={
        "action": "ASSIGN_WALKIN", "source_table_ids": [t["table_id"]], "guest_count": guests,
        "expected_versions": {str(t["table_id"]): t["version"]}})
    assert r.status_code == 200, r.text
    return r.json()["data"]["order_id"]


def send(client, h, order_id, items, key=None):
    return client.post(f"/api/v1/orders/{order_id}/tickets", headers={**h, "X-Idempotency-Key": key or str(uuid.uuid4())},
                       json={"items": items})


BEER = {"menu_item_id": 1, "quantity": 4, "special_note": "Ít đá"}       # Bia hơi 15.000 — Quầy bia
TOFU = {"menu_item_id": 16, "quantity": 1}                             # Đậu phụ tẩm hành 45.000 — Bếp


def test_send_ticket_splits_stations_and_locks_price(client, staff, recorder, session):
    oid = open_table(client, staff["rec"])
    r = send(client, staff["waiter"], oid, [BEER, TOFU])
    assert r.status_code == 201, r.text
    d = r.json()["data"]
    assert d["ticket_number"] == "T001" and d["ticket_type"] == "INITIAL"
    assert d["routed_stations"] == ["BEER_BAR", "KITCHEN"]
    assert {i["name"]: i["locked_unit_price"] for i in d["items"]} == {"Bia hơi Hà Nội (cốc 500ml)": 15000, "Đậu phụ tẩm hành": 45000}
    rooms = {e.rooms[0] for e in recorder.sent if e.event == Ev.KDS_TICKET_NEW}
    assert rooms == {"kds:BEER_BAR", "kds:KITCHEN"}
    # đổi giá sau khi gọi không ảnh hưởng món đã gọi
    session.get(MenuItem, 1).current_price = 20000
    session.commit()
    order = client.get(f"/api/v1/orders/{oid}", headers=staff["waiter"]).json()["data"]
    assert order["items_total"] == 4 * 15000 + 45000
    # lượt 2 là gọi thêm
    assert send(client, staff["waiter"], oid, [TOFU]).json()["data"]["ticket_type"] == "ADDITIONAL"


def test_idempotency_key_prevents_duplicate_ticket(client, staff, session):
    oid = open_table(client, staff["rec"])
    key = str(uuid.uuid4())
    codes = [send(client, staff["waiter"], oid, [BEER], key=key).status_code for _ in range(5)]
    assert codes == [201, 200, 200, 200, 200]
    assert len(session.scalars(select(OrderTicket).where(OrderTicket.order_id == oid)).all()) == 1


def test_out_of_stock_item_rejected(client, staff, session):
    oid = open_table(client, staff["rec"])
    session.get(MenuItem, 16).availability_status = MenuAvailability.OUT_OF_STOCK
    session.commit()
    r = send(client, staff["waiter"], oid, [BEER, TOFU])
    assert r.status_code == 409 and r.json()["error"]["code"] == "ERR_MENU_OUT_OF_STOCK"
    assert r.json()["error"]["details"]["names"] == ["Đậu phụ tẩm hành"]


def test_kds_flow_routes_ready_to_area_waiter_then_serve(client, staff, recorder, session):
    oid = open_table(client, staff["rec"])
    items = send(client, staff["waiter"], oid, [TOFU]).json()["data"]["items"]
    iid = items[0]["order_item_id"]
    q = client.get("/api/v1/kds/stations/KITCHEN/queue", headers=staff["cook"]).json()["data"]
    tk = next(t for t in q["tickets"] if t["order_id"] == oid)
    assert tk["table_number"] == "A01" and q["all_day_totals"][0]["name"]
    assert client.patch(f"/api/v1/kds/items/{iid}/status", headers=staff["cook"],
                        json={"target_status": "DANG_CHUAN_BI"}).status_code == 200
    r = client.patch(f"/api/v1/kds/items/{iid}/status", headers=staff["cook"], json={"target_status": "SAN_SANG"})
    assert r.status_code == 200
    ready = [e for e in recorder.sent if e.event == Ev.ITEM_READY_ALERT][-1]
    assert "area:1" in ready.rooms and ready.payload["no_waiter_on_duty"] is False
    assert session.scalars(select(Notification).where(Notification.recipient_employee_id == staff["waiter_id"])).first()
    m = {t["table_number"]: t for t in client.get("/api/v1/tables/map", headers=staff["waiter"]).json()["data"]["tables"]}
    assert m["A01"]["priority"] == "RED" and m["A01"]["order"]["ready_items"] == 1
    assert client.patch("/api/v1/order-items/serve", headers=staff["waiter"], json={"order_item_ids": [iid]}).status_code == 200
    again = client.patch(f"/api/v1/order-items/{iid}/serve", headers=staff["waiter"])
    assert again.status_code == 409 and again.json()["error"]["code"] == "ERR_ITEM_NOT_READY"


def test_cancel_only_while_waiting(client, staff, recorder):
    """NFR-REL-03 / UC-10: bếp đã bắt đầu ⇒ hủy bị từ chối 409; còn chờ ⇒ hủy được & báo KDS."""
    oid = open_table(client, staff["rec"])
    items = send(client, staff["waiter"], oid, [BEER, TOFU]).json()["data"]["items"]
    beer = next(i for i in items if i["station_id"] == "BEER_BAR")["order_item_id"]
    tofu = next(i for i in items if i["station_id"] == "KITCHEN")["order_item_id"]
    client.patch(f"/api/v1/kds/items/{tofu}/status", headers=staff["cook"], json={"target_status": "DANG_CHUAN_BI"})
    r = client.patch(f"/api/v1/order-items/{tofu}/cancel", headers=staff["waiter"])
    assert r.status_code == 409 and r.json()["error"]["code"] == "ERR_ITEM_ALREADY_PREPARING"
    r = client.patch(f"/api/v1/order-items/{beer}/cancel", headers=staff["waiter"])
    assert r.status_code == 200 and r.json()["data"]["item_status"] == "DA_HUY"
    note = [e for e in recorder.sent if e.event == Ev.KDS_ITEM_UPDATED][-1]
    assert note.rooms == ("kds:BEER_BAR",) and note.payload["action"] == "CANCELLED"
    # KDS không thể làm món đã hủy
    r = client.patch(f"/api/v1/kds/items/{beer}/status", headers=staff["cook"], json={"target_status": "DANG_CHUAN_BI"})
    assert r.status_code == 409
    # tạm tính chỉ còn món chưa hủy
    assert client.get(f"/api/v1/orders/{oid}", headers=staff["waiter"]).json()["data"]["items_total"] == 45000


def test_modify_quantity_while_waiting(client, staff):
    oid = open_table(client, staff["rec"])
    iid = send(client, staff["waiter"], oid, [BEER]).json()["data"]["items"][0]["order_item_id"]
    r = client.patch(f"/api/v1/order-items/{iid}", headers=staff["waiter"], json={"quantity": 6})
    assert r.status_code == 200 and r.json()["data"]["quantity"] == 6


def test_bar_one_tap_and_aggregate_view(client, staff):
    oid = open_table(client, staff["rec"])
    oid2 = open_table(client, staff["rec"], "A02", 2)
    send(client, staff["waiter"], oid, [BEER])
    send(client, staff["waiter"], oid2, [{"menu_item_id": 1, "quantity": 2}])
    q = client.get("/api/v1/kds/stations/BEER_BAR/queue?view=aggregate", headers=staff["cook"]).json()["data"]
    beer = next(d for d in q["drinks"] if d["menu_item_id"] == 1)
    assert beer["total"] >= 6 and [t["table_number"] for t in beer["tables"]][:2] == ["A01", "A02"]
    ids = beer["tables"][0]["order_item_ids"]
    r = client.patch("/api/v1/kds/items/status", headers=staff["cook"], json={"order_item_ids": ids, "target_status": "SAN_SANG"})
    assert r.status_code == 200              # CHO_CHE_BIEN → DANG_CHUAN_BI → SAN_SANG trong 1 giao dịch
    q = client.get("/api/v1/kds/stations/BEER_BAR/queue?view=aggregate", headers=staff["cook"]).json()["data"]
    assert [t["table_number"] for t in next(d for d in q["drinks"] if d["menu_item_id"] == 1)["tables"]] == ["A02"]


def test_fallback_print_when_kds_offline(client, staff, printer, session):
    """NFR-REL-05: không có màn hình KDS kết nối ⇒ phiếu BM-03 được in dự phòng."""
    oid = open_table(client, staff["rec"])
    tid = send(client, staff["waiter"], oid, [TOFU]).json()["data"]["ticket_id"]
    files = list(printer.out_dir.glob("*BM-03*"))
    assert files and "Đậu phụ tẩm hành" in files[0].read_text(encoding="utf-8")
    session.expire_all()
    assert session.get(OrderTicket, tid).print_status.value == "PRINTED"


def test_rbac_order_endpoints(client, staff):
    oid = open_table(client, staff["rec"])
    assert send(client, staff["cook"], oid, [BEER]).status_code == 403
    assert client.get("/api/v1/kds/stations/KITCHEN/queue", headers=staff["waiter"]).status_code == 403


def test_waiting_time_shown_on_kds(client, staff):
    oid = open_table(client, staff["rec"])
    send(client, staff["waiter"], oid, [TOFU])
    clock.advance(timedelta(minutes=21))
    q = client.get("/api/v1/kds/stations/KITCHEN/queue", headers=staff["cook"]).json()["data"]
    assert next(t for t in q["tickets"] if t["order_id"] == oid)["waited_minutes"] == 21

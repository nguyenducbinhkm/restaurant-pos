"""Giai đoạn 9 — UC-12 Báo hết món · UC-11 Sự cố phục vụ & Quản lý duyệt · UC-16 Gộp / tách hóa đơn."""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.domain.enums import RoleId
from app.domain.models import AuditLog, MenuItem, OrderTicket, ShiftAssignment, TableOrder
from app.infra.subsystems.realtime.events import Ev
from tests.test_billing import invoice, pay, request_payment, served_order
from tests.test_orders_kds import open_table, send

BEER, TOWER, TOFU, NEM = 1, 2, 16, 17


@pytest.fixture(autouse=True)
def evening(evening_shift):
    return evening_shift


@pytest.fixture()
def staff(make_employee, auth_header, session, evening_shift):
    emps = {r: make_employee(getattr(RoleId, r)) for r in ("RECEPTIONIST", "WAITER", "KITCHEN_BAR", "CASHIER", "MANAGER")}
    session.add(ShiftAssignment(shift_id=evening_shift, employee_id=emps["WAITER"].employee_id, area_id=1, created_by=1,
                                notification_routing_active=True))
    session.commit()
    h = {r: auth_header(e) for r, e in emps.items()}
    return {"rec": h["RECEPTIONIST"], "waiter": h["WAITER"], "cook": h["KITCHEN_BAR"], "cashier": h["CASHIER"], "mgr": h["MANAGER"]}


def test_out_of_stock_marks_waiting_items_and_blocks_new_orders(client, staff, session, recorder):
    oid = open_table(client, staff["rec"], "A01")
    items = send(client, staff["waiter"], oid, [{"menu_item_id": TOFU, "quantity": 2}, {"menu_item_id": BEER, "quantity": 2}]).json()["data"]["items"]
    r = client.patch(f"/api/v1/menu-items/{TOFU}/availability", headers=staff["cook"], json={"availability_status": "OUT_OF_STOCK"})
    assert r.status_code == 200, r.text
    assert r.json()["data"]["affected"][0]["table_number"] == "A01"
    ev = [e for e in recorder.sent if e.event == Ev.MENU_OUT_OF_STOCK][-1]
    assert ev.rooms == ("all",)
    d = client.get(f"/api/v1/orders/{oid}", headers=staff["waiter"]).json()["data"]
    tofu = next(i for i in d["tickets"][0]["items"] if i["menu_item_id"] == TOFU)
    assert tofu["item_status"] == "TAM_HET" and tofu["line_total"] == 0
    blocked = send(client, staff["waiter"], oid, [{"menu_item_id": TOFU, "quantity": 1}])
    assert blocked.status_code == 409 and blocked.json()["error"]["code"] == "ERR_MENU_OUT_OF_STOCK"
    assert client.patch(f"/api/v1/menu-items/{TOFU}/availability", headers=staff["waiter"],
                        json={"availability_status": "AVAILABLE"}).status_code == 403
    client.patch(f"/api/v1/menu-items/{TOFU}/availability", headers=staff["cook"], json={"availability_status": "AVAILABLE"})
    session.expire_all()
    assert session.get(MenuItem, TOFU).availability_status.value == "AVAILABLE"
    assert items  # món bia vẫn bình thường


def test_minor_incident_creates_priority_remake_ticket(client, staff, session, recorder):
    oid = served_order(client, staff, [(TOFU, 1)])
    item_id = client.get(f"/api/v1/orders/{oid}", headers=staff["waiter"]).json()["data"]["tickets"][0]["items"][0]["order_item_id"]
    r = client.post("/api/v1/incidents", headers=staff["waiter"], json={
        "order_id": oid, "order_item_id": item_id, "incident_type": "POOR_QUALITY", "severity": "MINOR"})
    assert r.status_code == 201, r.text
    d = r.json()["data"]
    assert d["status"] == "RESOLVED" and d["resolution_type"] == "REMAKE_0VND"
    t = session.get(OrderTicket, d["remake_ticket_id"])
    assert t.ticket_type.value == "REMAKE_0VND" and t.priority_level.value == "URGENT"
    q = client.get("/api/v1/kds/stations/KITCHEN/queue", headers=staff["cook"]).json()["data"]["tickets"]
    assert q[0]["ticket_type"] == "REMAKE_0VND"                                   # ưu tiên lên đầu hàng đợi
    assert client.get(f"/api/v1/orders/{oid}", headers=staff["waiter"]).json()["data"]["items_total"] == 45_000   # làm lại 0đ


def test_serious_incident_manager_discount_10_percent(client, staff, session, recorder):
    oid = served_order(client, staff, [(TOWER, 1), (NEM, 1)])        # 120k + 70k
    r = client.post("/api/v1/incidents", headers=staff["waiter"], json={
        "order_id": oid, "incident_type": "DELAYED", "severity": "SERIOUS", "description": "Món ra chậm 25 phút"})
    inc = r.json()["data"]
    assert inc["status"] == "OPEN" and any(e.event == Ev.INCIDENT_PENDING_APPROVAL for e in recorder.sent)
    assert client.get("/api/v1/incidents", headers=staff["waiter"]).status_code == 403
    assert [x["incident_id"] for x in client.get("/api/v1/incidents", headers=staff["mgr"]).json()["data"]] == [inc["incident_id"]]
    assert client.patch(f"/api/v1/incidents/{inc['incident_id']}/approve", headers=staff["waiter"],
                        json={"resolution_type": "DISCOUNT", "discount_percent": 10}).status_code == 403
    r = client.patch(f"/api/v1/incidents/{inc['incident_id']}/approve", headers=staff["mgr"],
                     json={"resolution_type": "DISCOUNT", "discount_percent": 10, "note": "Xin lỗi khách"})
    assert r.status_code == 200 and r.json()["data"]["adjustment_value"] == 19_000
    again = client.patch(f"/api/v1/incidents/{inc['incident_id']}/approve", headers=staff["mgr"], json={"decision": "REJECT"})
    assert again.status_code == 409
    request_payment(client, staff, oid)
    assert invoice(client, staff, oid)["subtotal"] == 171_000
    logs = session.scalars(select(AuditLog).where(AuditLog.action_type == "APPROVE_DISCOUNT")).all()
    assert logs and logs[-1].approver_id is not None


def test_comp_item_and_void(client, staff, session):
    oid = served_order(client, staff, [(TOWER, 1), (NEM, 1)])
    d = client.get(f"/api/v1/orders/{oid}", headers=staff["waiter"]).json()["data"]["tickets"][0]["items"]
    tower = next(i for i in d if i["menu_item_id"] == TOWER)["order_item_id"]
    nem = next(i for i in d if i["menu_item_id"] == NEM)["order_item_id"]
    for item, res in ((tower, "COMPLIMENTARY"), (nem, "VOID_ITEM")):
        inc = client.post("/api/v1/incidents", headers=staff["waiter"], json={
            "order_id": oid, "order_item_id": item, "incident_type": "WRONG_ITEM", "severity": "SERIOUS"}).json()["data"]
        r = client.patch(f"/api/v1/incidents/{inc['incident_id']}/approve", headers=staff["mgr"], json={"resolution_type": res})
        assert r.status_code == 200, r.text
    request_payment(client, staff, oid)
    assert invoice(client, staff, oid)["subtotal"] == 0
    actions = {a.action_type.value for a in session.scalars(select(AuditLog))}
    assert {"COMP_ITEM", "VOID_SERVED_ITEM"} <= actions


def test_merge_three_tables_one_invoice(client, staff, session):
    oids = [served_order(client, staff, [(BEER, 2)], table=t) for t in ("A05", "A06", "A08")]
    for o in oids:
        request_payment(client, staff, o)
    invoice(client, staff, oids[0])                                         # đã có hóa đơn lẻ ⇒ gộp sẽ hủy nó
    r = client.post("/api/v1/invoices/merge-or-split", headers=staff["cashier"], json={"mode": "MERGE", "order_ids": oids})
    assert r.status_code == 201, r.text
    d = r.json()["data"]
    assert d["invoice_type"] == "MERGED" and d["subtotal"] == 90_000 and len(d["lines"]) == 3
    assert invoice(client, staff, oids[2])["invoice_id"] == d["invoice_id"]
    assert pay(client, staff, d["invoice_id"], method="CASH", received_amount=100_000).status_code == 200
    session.expire_all()
    assert all(session.get(TableOrder, o).status.value == "PAID" for o in oids)
    assert session.scalars(select(AuditLog).where(AuditLog.action_type == "BILL_MERGED_SPLIT")).first()


def test_split_into_three_and_pay_each(client, staff, session):
    oid = served_order(client, staff, [(BEER, 3), (NEM, 1)])                # 45k + 70k
    request_payment(client, staff, oid)
    inv = invoice(client, staff, oid)
    beer = next(ln for ln in inv["lines"] if ln["unit_price"] == 15_000)["order_item_id"]
    nem = next(ln for ln in inv["lines"] if ln["unit_price"] == 70_000)["order_item_id"]
    bad = client.post("/api/v1/invoices/merge-or-split", headers=staff["cashier"], json={
        "mode": "SPLIT", "order_ids": [oid], "groups": [[{"order_item_id": beer, "quantity": 1}], [{"order_item_id": nem, "quantity": 1}]]})
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "ERR_SPLIT_INCOMPLETE"
    groups = [[{"order_item_id": beer, "quantity": 1}], [{"order_item_id": beer, "quantity": 2}],
              [{"order_item_id": nem, "quantity": 1}]]
    r = client.post("/api/v1/invoices/merge-or-split", headers=staff["cashier"], json={"mode": "SPLIT", "order_ids": [oid], "groups": groups})
    assert r.status_code == 201, r.text
    first = r.json()["data"]
    kids = first["siblings"]
    assert len(kids) == 3 and [k["amount_due"] for k in kids] == [16_200, 32_400, 75_600]
    for k in kids[:2]:
        assert pay(client, staff, k["invoice_id"], method="CASH", received_amount=k["amount_due"]).status_code == 200
        session.expire_all()
        assert session.get(TableOrder, oid).status.value == "WAITING_PAYMENT"   # còn hóa đơn con chưa trả
    undo = client.post("/api/v1/invoices/merge-or-split", headers=staff["cashier"], json={"mode": "UNDO", "invoice_id": kids[2]["invoice_id"]})
    assert undo.status_code == 409 and undo.json()["error"]["code"] == "ERR_SPLIT_PARTIALLY_PAID"
    assert pay(client, staff, kids[2]["invoice_id"], method="CARD").status_code == 200
    session.expire_all()
    assert session.get(TableOrder, oid).status.value == "PAID"


def test_split_undo_before_any_payment(client, staff):
    oid = served_order(client, staff, [(BEER, 2)])
    request_payment(client, staff, oid)
    inv = invoice(client, staff, oid)
    line = inv["lines"][0]["order_item_id"]
    r = client.post("/api/v1/invoices/merge-or-split", headers=staff["cashier"], json={
        "mode": "SPLIT", "order_ids": [oid], "groups": [[{"order_item_id": line, "quantity": 1}], [{"order_item_id": line, "quantity": 1}]]})
    child = r.json()["data"]
    r = client.post("/api/v1/invoices/merge-or-split", headers=staff["cashier"], json={"mode": "UNDO", "invoice_id": child["invoice_id"]})
    assert r.status_code == 201 and r.json()["data"]["invoice_type"] == "SINGLE" and r.json()["data"]["amount_due"] == 32_400
    key = str(uuid.uuid4())
    assert pay(client, staff, r.json()["data"]["invoice_id"], key, method="CASH", received_amount=50_000).status_code == 200

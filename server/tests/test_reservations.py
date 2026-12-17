"""Giai đoạn 8 — UC-04 Đặt bàn trước & tiền cọc: kiểm trùng lịch, tách nhiệm vụ cọc, khóa bàn 60 phút (tác vụ nền),
check-in mở phiên gắn cọc, hủy / không đến (hoàn hoặc giữ cọc + nhật ký kiểm toán), trừ cọc đúng 1 lần khi thanh toán."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from app.domain.enums import RoleId
from app.domain.models import AuditLog, DiningTable, TableOrder
from app.infra.clock import clock
from app.infra.subsystems.realtime.events import Ev
from app.modules.pkg2_table.reservation_service import _ALERTED, scheduler_tick


@pytest.fixture(autouse=True)
def evening(evening_shift):
    _ALERTED.clear()
    return evening_shift


@pytest.fixture()
def staff(make_employee, auth_header):
    return {r: auth_header(make_employee(getattr(RoleId, r)))
            for r in ("RECEPTIONIST", "CASHIER", "WAITER", "KITCHEN_BAR", "MANAGER")}


def tid(session, number: str) -> int:
    return session.scalar(select(DiningTable.table_id).where(DiningTable.table_number == number))


def status(session, number: str) -> str:
    t = session.scalar(select(DiningTable).where(DiningTable.table_number == number))
    session.refresh(t)
    return t.status.value


def at(hh: int, mm: int = 0, days: int = 0) -> str:
    return (datetime.combine(clock.now().date(), datetime.min.time()) + timedelta(days=days, hours=hh, minutes=mm)).isoformat()


def create(client, staff, tables: list[int], arrival: str, **kw):
    body = {"customer_name": "Trần Văn Test", "customer_phone": "0901234567", "arrival_time": arrival,
            "party_size": 6, "table_ids": tables, **kw}
    return client.post("/api/v1/reservations", headers=staff["RECEPTIONIST"], json=body)


def test_create_conflict_and_waiting_assign(client, staff, session):
    nt1 = tid(session, "NT01")
    r = create(client, staff, [nt1], at(22))
    assert r.status_code == 201, r.text
    d = r.json()["data"]
    assert d["status"] == "BOOKED" and d["reservation_code"].startswith("DB-") and status(session, "NT01") == "TRONG"
    clash = create(client, staff, [nt1], at(23, 30))
    assert clash.status_code == 409 and clash.json()["error"]["code"] == "ERR_RESERVATION_CONFLICT"
    assert create(client, staff, [nt1], at(12, days=1)).status_code == 201      # hôm sau: không trùng

    w = create(client, staff, [], at(21))
    assert w.json()["data"]["status"] == "WAITING_ASSIGN"
    rid = w.json()["data"]["reservation_id"]
    r = client.patch(f"/api/v1/reservations/{rid}", headers=staff["RECEPTIONIST"], json={"table_ids": [tid(session, "NT02")]})
    assert r.status_code == 200 and r.json()["data"]["status"] == "BOOKED"

    found = client.get("/api/v1/reservations", headers=staff["RECEPTIONIST"], params={"q": "4567"}).json()["data"]
    assert {x["reservation_id"] for x in found} >= {d["reservation_id"], rid}


def test_deposit_only_cashier_and_once(client, staff, session, printer):
    rid = create(client, staff, [tid(session, "NT03")], at(22), requested_deposit=300_000).json()["data"]["reservation_id"]
    body = {"amount": 300_000, "method": "CASH"}
    assert client.post(f"/api/v1/reservations/{rid}/deposit-confirm", headers=staff["RECEPTIONIST"], json=body).status_code == 403
    pend = client.get("/api/v1/reservations", headers=staff["CASHIER"], params={"deposit_pending": True}).json()["data"]
    assert rid in [x["reservation_id"] for x in pend]
    r = client.post(f"/api/v1/reservations/{rid}/deposit-confirm", headers=staff["CASHIER"], json=body)
    assert r.status_code == 201, r.text
    assert r.json()["data"]["deposit"]["status"] == "HELD" and r.json()["data"]["deposit_pending"] is False
    assert any("BM-01" in p.name for p in printer.out_dir.iterdir())
    again = client.post(f"/api/v1/reservations/{rid}/deposit-confirm", headers=staff["CASHIER"], json=body)
    assert again.status_code == 409 and again.json()["error"]["code"] == "ERR_DEPOSIT_ALREADY_CONFIRMED"


def test_lock_window_and_scheduler(client, staff, session, recorder):
    # Đặt sớm > 60 phút ⇒ bàn vẫn trống; tới mốc 60 phút tác vụ nền tự chuyển DA_DAT
    create(client, staff, [tid(session, "NT04")], at(19, 20))
    assert status(session, "NT04") == "TRONG"
    clock.freeze(datetime.fromisoformat(at(18, 19)))
    scheduler_tick()
    assert status(session, "NT04") == "TRONG"
    clock.freeze(datetime.fromisoformat(at(18, 20)))
    scheduler_tick()
    assert status(session, "NT04") == "DA_DAT"
    # Đặt trong cửa sổ khóa ⇒ khóa ngay khi tạo
    create(client, staff, [tid(session, "NT05")], at(19))
    assert status(session, "NT05") == "DA_DAT"


def test_e4_alert_when_held_table_still_busy(client, staff, session, recorder):
    t = session.scalar(select(DiningTable).where(DiningTable.table_number == "NT06"))
    client.post("/api/v1/tables/assign-or-move", headers=staff["RECEPTIONIST"], json={
        "action": "ASSIGN_WALKIN", "source_table_ids": [t.table_id], "guest_count": 2,
        "expected_versions": {str(t.table_id): t.version}})
    create(client, staff, [t.table_id], at(18, 50))
    scheduler_tick()
    alerts = [e for e in recorder.sent if e.event == Ev.TABLE_LOCK_60M_ALERT and e.payload["kind"] == "LOCK_CONFLICT"]
    assert len(alerts) == 1 and alerts[0].payload["tables"][0]["table_number"] == "NT06"
    scheduler_tick()                                                    # không cảnh báo lặp mỗi phút
    assert len([e for e in recorder.sent if e.event == Ev.TABLE_LOCK_60M_ALERT and e.payload["kind"] == "LOCK_CONFLICT"]) == 1
    r = client.post(f"/api/v1/reservations/{alerts[0].payload['reservation_id']}/check-in", headers=staff["RECEPTIONIST"])
    assert r.status_code == 409 and r.json()["error"]["code"] == "ERR_TABLE_NOT_AVAILABLE"


def test_check_in_opens_order_and_deposit_deducted_once(client, staff, session):
    v1, v2 = tid(session, "V01"), tid(session, "V02")
    rid = create(client, staff, [v1, v2], at(18, 30), party_size=10).json()["data"]["reservation_id"]
    client.post(f"/api/v1/reservations/{rid}/deposit-confirm", headers=staff["CASHIER"], json={"amount": 500_000})
    assert status(session, "V01") == "DA_DAT"
    r = client.post(f"/api/v1/reservations/{rid}/check-in", headers=staff["RECEPTIONIST"])
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["status"] == "CHECKED_IN" and d["order_id"]
    assert status(session, "V01") == "CO_KHACH" and status(session, "V02") == "CO_KHACH"
    o = session.get(TableOrder, d["order_id"])
    assert o.reservation_id == rid and o.guest_count == 10

    # gọi 1 tháp bia (120k) ⇒ hóa đơn 129.600 < cọc 500k ⇒ cọc trả đủ, ghi đúng 1 lần
    items = client.post(f"/api/v1/orders/{o.order_id}/tickets", json={"items": [{"menu_item_id": 2, "quantity": 1}]},
                        headers={**staff["WAITER"], "X-Idempotency-Key": str(uuid.uuid4())}).json()["data"]["items"]
    ids = [i["order_item_id"] for i in items]
    client.patch("/api/v1/kds/items/status", headers=staff["KITCHEN_BAR"], json={"order_item_ids": ids, "target_status": "SAN_SANG"})
    inv = client.post(f"/api/v1/orders/{o.order_id}/invoice", headers=staff["CASHIER"]).json()["data"]
    assert inv["deposit_deducted"] == 500_000 and inv["deposit_code"] == d["reservation_code"] and inv["amount_due"] == 0
    r = client.post(f"/api/v1/invoices/{inv['invoice_id']}/pay", json={"method": "CASH", "received_amount": 0},
                    headers={**staff["CASHIER"], "X-Idempotency-Key": str(uuid.uuid4())})
    assert r.status_code == 200, r.text
    again = client.get(f"/api/v1/reservations/{rid}", headers=staff["RECEPTIONIST"]).json()["data"]
    assert again["deposit"]["status"] == "APPLIED"


def test_cancel_refund_and_no_show(client, staff, session):
    nt7 = tid(session, "NT07")
    rid = create(client, staff, [nt7], at(18)).json()["data"]["reservation_id"]
    client.post(f"/api/v1/reservations/{rid}/deposit-confirm", headers=staff["CASHIER"], json={"amount": 200_000})
    assert status(session, "NT07") == "DA_DAT"
    early = client.post(f"/api/v1/reservations/{rid}/cancel-or-noshow", headers=staff["RECEPTIONIST"], json={"action": "NO_SHOW"})
    assert early.status_code == 409 and early.json()["error"]["code"] == "ERR_TOO_EARLY_FOR_NO_SHOW"
    clock.freeze(datetime.fromisoformat(at(18, 16)))
    r = client.post(f"/api/v1/reservations/{rid}/cancel-or-noshow", headers=staff["RECEPTIONIST"],
                    json={"action": "NO_SHOW", "reason": "Gọi không nghe máy"})
    assert r.status_code == 200 and r.json()["data"]["status"] == "NO_SHOW"
    assert r.json()["data"]["deposit"]["status"] == "HELD"                     # giữ cọc (không hoàn)
    assert status(session, "NT07") == "TRONG"

    nt8 = tid(session, "NT08")
    rid2 = create(client, staff, [nt8], at(22)).json()["data"]["reservation_id"]
    client.post(f"/api/v1/reservations/{rid2}/deposit-confirm", headers=staff["CASHIER"], json={"amount": 200_000})
    r = client.post(f"/api/v1/reservations/{rid2}/cancel-or-noshow", headers=staff["RECEPTIONIST"],
                    json={"action": "CANCEL", "reason": "Khách báo hủy sớm", "refund_deposit": True})
    assert r.json()["data"]["deposit"]["status"] == "REFUNDED"
    actions = {a.action_type.value for a in session.scalars(select(AuditLog).where(AuditLog.target_entity == "deposit_payments"))}
    assert {"NO_SHOW_DEPOSIT", "DEPOSIT_CANCEL"} <= actions
    again = client.post(f"/api/v1/reservations/{rid2}/check-in", headers=staff["RECEPTIONIST"])
    assert again.status_code == 409

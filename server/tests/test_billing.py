"""Giai đoạn 7 — UC-14 Kiểm đồ & yêu cầu thanh toán · UC-15 Thanh toán (Tiền mặt / VietQR / Thẻ) · UC-07 Giải phóng bàn."""
from __future__ import annotations

import json
import uuid

import pytest
from sqlalchemy import select

from app.domain.enums import DepositMethod, DepositStatus, RoleId
from app.domain.models import DepositPayment, DiningTable, Invoice, PaymentTransaction, ShiftAssignment, TableOrder
from app.infra.clock import clock
from app.infra.subsystems import registry
from app.infra.subsystems.realtime.events import Ev
from tests.test_orders_kds import open_table, send

BEER, BEER_TOWER, TOFU, BOTTLE = 1, 2, 16, 3       # bia hơi 15k (quầy) · tháp 120k · đậu 45k (bếp) · bia chai 20k (nguyên nắp)


@pytest.fixture(autouse=True)
def evening(evening_shift):
    return evening_shift


@pytest.fixture()
def staff(make_employee, auth_header, session, evening_shift):
    rec, waiter, cook, cashier = (make_employee(r) for r in
                                  (RoleId.RECEPTIONIST, RoleId.WAITER, RoleId.KITCHEN_BAR, RoleId.CASHIER))
    session.add(ShiftAssignment(shift_id=evening_shift, employee_id=waiter.employee_id, area_id=1, created_by=1,
                                notification_routing_active=True))
    session.commit()
    return {"rec": auth_header(rec), "waiter": auth_header(waiter), "cook": auth_header(cook),
            "cashier": auth_header(cashier)}


def served_order(client, staff, items, table="A01") -> int:
    """Mở bàn, gọi món, bếp làm xong, chạy bàn bưng ra hết."""
    oid = open_table(client, staff["rec"], table)
    r = send(client, staff["waiter"], oid, [{"menu_item_id": m, "quantity": q} for m, q in items])
    ids = [i["order_item_id"] for i in r.json()["data"]["items"]]
    assert client.patch("/api/v1/kds/items/status", headers=staff["cook"],
                        json={"order_item_ids": ids, "target_status": "SAN_SANG"}).status_code == 200
    assert client.patch("/api/v1/order-items/serve", headers=staff["waiter"], json={"order_item_ids": ids}).status_code == 200
    return oid


def request_payment(client, staff, oid, **body):
    return client.post(f"/api/v1/orders/{oid}/request-payment", headers=staff["waiter"], json=body)


def invoice(client, staff, oid) -> dict:
    r = client.post(f"/api/v1/orders/{oid}/invoice", headers=staff["cashier"])
    assert r.status_code == 200, r.text
    return r.json()["data"]


def pay(client, staff, inv_id, key=None, **body):
    return client.post(f"/api/v1/invoices/{inv_id}/pay", json=body,
                       headers={**staff["cashier"], "X-Idempotency-Key": key or str(uuid.uuid4())})


def table(session, number) -> DiningTable:
    t = session.scalar(select(DiningTable).where(DiningTable.table_number == number))
    session.refresh(t)
    return t


def test_full_cycle_cash_then_release_and_ready(client, staff, session, recorder, printer):
    oid = served_order(client, staff, [(BEER, 2), (TOFU, 1)])
    r = request_payment(client, staff, oid)
    assert r.status_code == 200, r.text
    assert table(session, "A01").status.value == "CHO_THANH_TOAN"
    assert any(e.event == Ev.TABLE_WAITING_PAYMENT for e in recorder.sent)

    q = client.get("/api/v1/cashier/queue", headers=staff["cashier"]).json()["data"]
    assert [w["order_id"] for w in q["waiting"]] == [oid]

    inv = invoice(client, staff, oid)
    assert inv["subtotal"] == 75_000 and inv["vat_amount"] == 6_000 and inv["amount_due"] == 81_000
    assert len(inv["lines"]) == 2

    r = pay(client, staff, inv["invoice_id"], method="CASH", received_amount=100_000)
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["transaction"]["status"] == "SUCCESS" and d["transaction"]["change_amount"] == 19_000
    assert d["invoice"]["status"] == "PAID"
    assert session.get(TableOrder, oid).status.value == "PAID"
    assert {e.event for e in recorder.sent} >= {Ev.TABLE_READY_FOR_RELEASE, Ev.PAYMENT_VIETQR_CONFIRMED}
    assert any("BM-05" in p.name for p in printer.out_dir.iterdir())

    # Sơ đồ bàn vẫn thấy phiên đã trả để Chạy bàn giải phóng
    tm = client.get("/api/v1/tables/map", headers=staff["waiter"]).json()["data"]["tables"]
    a01 = next(t for t in tm if t["table_number"] == "A01")
    assert a01["order"]["status"] == "PAID" and a01["priority"] == "RED"

    tid = a01["table_id"]
    r = client.post(f"/api/v1/tables/{tid}/release", headers=staff["waiter"], json={"has_lost_items": True, "lost_note": "Ví da"})
    assert r.status_code == 200, r.text
    assert table(session, "A01").status.value == "CHO_DON"
    assert any(e.event == Ev.TABLE_LOST_ITEM for e in recorder.sent)
    assert client.post(f"/api/v1/tables/{tid}/ready", headers=staff["waiter"]).status_code == 200
    assert table(session, "A01").status.value == "TRONG"
    assert any(e.event == Ev.TABLE_AVAILABLE for e in recorder.sent)


def test_pay_five_times_same_key_creates_one_transaction(client, staff, session):
    oid = served_order(client, staff, [(BEER, 2)])
    request_payment(client, staff, oid)
    inv = invoice(client, staff, oid)
    key = str(uuid.uuid4())
    codes = [pay(client, staff, inv["invoice_id"], key, method="CASH", received_amount=50_000).status_code for _ in range(5)]
    assert codes == [200] * 5
    n = session.scalars(select(PaymentTransaction).where(PaymentTransaction.invoice_id == inv["invoice_id"])).all()
    assert len(n) == 1
    r = pay(client, staff, inv["invoice_id"], method="CASH", received_amount=50_000)
    assert r.status_code == 409 and r.json()["error"]["code"] == "ERR_INVOICE_ALREADY_PAID"


def test_release_unpaid_table_blocked(client, staff, session):
    oid = served_order(client, staff, [(BEER, 1)])
    request_payment(client, staff, oid)
    r = client.post(f"/api/v1/tables/{table(session, 'A01').table_id}/release", headers=staff["waiter"])
    assert r.status_code == 409 and r.json()["error"]["code"] == "ERR_INVOICE_NOT_PAID"


def test_request_payment_with_pending_kitchen_items(client, staff, session):
    oid = open_table(client, staff["rec"], "A02")
    items = send(client, staff["waiter"], oid, [{"menu_item_id": TOFU, "quantity": 1}]).json()["data"]["items"]
    r = request_payment(client, staff, oid)
    assert r.status_code == 409 and r.json()["error"]["code"] == "ERR_ORDER_HAS_PENDING_ITEMS"
    assert table(session, "A02").status.value == "CO_KHACH"          # không đổi gì khi lỗi
    r = request_payment(client, staff, oid, cancel_item_ids=[items[0]["order_item_id"]])
    assert r.status_code == 200 and r.json()["data"]["items_total"] == 0


def test_return_sealed_bottles_reduces_bill(client, staff):
    oid = served_order(client, staff, [(BOTTLE, 6)])
    item_id = client.get(f"/api/v1/orders/{oid}", headers=staff["waiter"]).json()["data"]["tickets"][0]["items"][0]["order_item_id"]
    r = request_payment(client, staff, oid, returns=[{"order_item_id": item_id, "quantity": 7}])
    assert r.status_code == 400 and r.json()["error"]["code"] == "ERR_RETURN_QTY_INVALID"
    r = request_payment(client, staff, oid, returns=[{"order_item_id": item_id, "quantity": 2}])
    assert r.status_code == 200
    inv = invoice(client, staff, oid)
    assert inv["lines"][0]["quantity"] == 4 and inv["subtotal"] == 80_000


def test_insufficient_cash_and_rbac(client, staff):
    oid = served_order(client, staff, [(BEER, 2)])
    request_payment(client, staff, oid)
    inv = invoice(client, staff, oid)
    r = pay(client, staff, inv["invoice_id"], method="CASH", received_amount=10_000)
    assert r.status_code == 400 and r.json()["error"]["code"] == "ERR_INSUFFICIENT_CASH"
    r = client.post(f"/api/v1/invoices/{inv['invoice_id']}/pay", json={"method": "CASH", "received_amount": 50_000},
                    headers={**staff["waiter"], "X-Idempotency-Key": str(uuid.uuid4())})
    assert r.status_code == 403


def test_vietqr_webhook_signature_and_confirm(client, staff, session, recorder):
    oid = served_order(client, staff, [(BEER_TOWER, 1)])
    request_payment(client, staff, oid)
    inv = invoice(client, staff, oid)
    r = pay(client, staff, inv["invoice_id"], method="VIETQR")
    assert r.status_code == 202, r.text
    txn = r.json()["data"]["transaction"]
    assert txn["status"] == "PENDING" and txn["qr_payload"].startswith("000201")
    # chọn lại VietQR ⇒ dùng lại đúng mã đang chờ
    again = pay(client, staff, inv["invoice_id"], method="VIETQR").json()["data"]["transaction"]
    assert again["gateway_txn_ref"] == txn["gateway_txn_ref"]

    gw = registry.get_payment_gateway()
    body, sig = gw.simulate_customer_paid(txn["gateway_txn_ref"])
    bad = client.post("/api/v1/payments/vietqr/webhook", content=body, headers={"X-VietQR-Signature": "00" * 32})
    assert bad.status_code == 401
    assert session.get(Invoice, inv["invoice_id"]).status.value == "PROFORMA"

    ok = client.post("/api/v1/payments/vietqr/webhook", content=body, headers={"X-VietQR-Signature": sig})
    assert ok.status_code == 200, ok.text
    session.expire_all()
    assert session.get(Invoice, inv["invoice_id"]).status.value == "PAID"
    assert any(e.event == Ev.PAYMENT_VIETQR_CONFIRMED for e in recorder.sent)
    dup = client.post("/api/v1/payments/vietqr/webhook", content=body, headers={"X-VietQR-Signature": sig})
    assert dup.status_code == 200 and dup.json()["data"]["duplicate"] is True


def test_requery_gateway_down_then_manual_verify(client, staff, session):
    oid = served_order(client, staff, [(BEER, 2)])
    request_payment(client, staff, oid)
    inv = invoice(client, staff, oid)
    ref = pay(client, staff, inv["invoice_id"], method="VIETQR").json()["data"]["transaction"]["gateway_txn_ref"]
    gw = registry.get_payment_gateway()
    gw.gateway_down = True
    try:
        r = client.get(f"/api/v1/payments/{ref}/requery", headers=staff["cashier"])
        assert r.status_code == 503 and r.json()["error"]["code"] == "ERR_GATEWAY_UNAVAILABLE"
    finally:
        gw.gateway_down = False
    r = client.get(f"/api/v1/payments/{ref}/requery", headers=staff["cashier"])
    assert r.json()["data"]["transaction"]["status"] == "PENDING"
    r = client.post(f"/api/v1/payments/{ref}/manual-verify", headers=staff["cashier"], json={"bank_ref": "FT2612170001"})
    assert r.status_code == 200, r.text
    t = r.json()["data"]["transaction"]
    assert t["status"] == "SUCCESS" and t["is_manual_verified"] is True


def test_printer_failure_does_not_cancel_payment(client, staff, session, printer):
    oid = served_order(client, staff, [(BEER, 2)])
    request_payment(client, staff, oid)
    inv = invoice(client, staff, oid)
    printer.offline = True
    r = pay(client, staff, inv["invoice_id"], method="CARD")
    assert r.status_code == 200 and r.json()["data"]["invoice"]["status"] == "PAID"
    session.expire_all()
    assert session.get(Invoice, inv["invoice_id"]).print_status.value == "PRINT_FAILED"
    r = client.post(f"/api/v1/invoices/{inv['invoice_id']}/print", headers=staff["cashier"])
    assert r.status_code == 503 and r.json()["error"]["code"] == "ERR_PRINTER_UNAVAILABLE"
    printer.offline = False
    r = client.post(f"/api/v1/invoices/{inv['invoice_id']}/print", headers=staff["cashier"])
    assert r.status_code == 200 and r.json()["data"]["document"] == "BM-05"


def test_deposit_applied_exactly_once(client, staff, session, evening_shift):
    oid = served_order(client, staff, [(BEER, 10)])           # 150k + VAT = 162k < cọc 500k
    o = session.get(TableOrder, oid)
    o.reservation_id = 2
    session.add(DepositPayment(reservation_id=2, amount=500_000, method=DepositMethod.CASH, shift_id=evening_shift,
                               confirmed_by=1, paid_at=clock.now()))
    session.commit()
    request_payment(client, staff, oid)
    inv = invoice(client, staff, oid)
    assert inv["deposit_deducted"] == 500_000 and inv["amount_due"] == 0 and inv["deposit_excess"] == 338_000
    key = str(uuid.uuid4())
    for _ in range(3):
        r = pay(client, staff, inv["invoice_id"], key, method="CASH", received_amount=0)
        assert r.status_code == 200, r.text
    assert r.json()["data"]["transaction"]["method"] == "DEPOSIT"
    session.expire_all()
    dep = session.scalar(select(DepositPayment).where(DepositPayment.reservation_id == 2))
    assert dep.status == DepositStatus.APPLIED and dep.applied_order_id == oid


def test_cashier_can_pay_open_table_directly(client, staff, session):
    oid = served_order(client, staff, [(BEER, 2)], table="A05")
    inv = invoice(client, staff, oid)
    r = pay(client, staff, inv["invoice_id"], method="CASH", received_amount=32_400)
    assert r.status_code == 200, r.text
    assert table(session, "A05").status.value == "CHO_THANH_TOAN"
    assert session.get(TableOrder, oid).status.value == "PAID"


def test_webhook_amount_mismatch_rejected(client, staff):
    oid = served_order(client, staff, [(BEER, 2)])
    request_payment(client, staff, oid)
    inv = invoice(client, staff, oid)
    ref = pay(client, staff, inv["invoice_id"], method="VIETQR").json()["data"]["transaction"]["gateway_txn_ref"]
    gw = registry.get_payment_gateway()
    body = json.dumps({"gateway_txn_ref": ref, "status": "SUCCESS", "amount": 1}).encode()
    from app.infra.subsystems.payment_gateway.interface import hmac_sha256_hex
    r = client.post("/api/v1/payments/vietqr/webhook", content=body, headers={"X-VietQR-Signature": hmac_sha256_hex(gw.secret, body)})
    assert r.status_code == 400 and r.json()["error"]["code"] == "ERR_AMOUNT_MISMATCH"

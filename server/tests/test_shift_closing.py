"""Giai đoạn 10 — UC-03 Giao ca · Đóng ca BM-06 · Quản lý duyệt chốt ca · UC-20 Báo cáo doanh thu & nhật ký kiểm toán."""
from __future__ import annotations

import pytest
from sqlalchemy import select

from app.domain.enums import RoleId
from app.domain.models import AuditLog, Shift, ShiftAssignment, TableOrder
from app.infra.clock import clock
from tests.test_billing import invoice, pay, request_payment, served_order

BEER = 1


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


def morning_shift(session, evening_id: int) -> int:
    ev = session.get(Shift, evening_id)
    sh = session.scalar(select(Shift).where(Shift.shift_date == ev.shift_date, Shift.shift_id != evening_id))
    if sh is None:
        sh = Shift(shift_date=ev.shift_date, shift_name="Ca sáng", start_time=ev.start_time.replace(hour=9),
                   end_time=ev.start_time)
        session.add(sh)
        session.commit()
    return sh.shift_id


def preview(client, staff, shift_id):
    return client.get(f"/api/v1/shifts/{shift_id}/closing-preview", headers=staff["cashier"]).json()["data"]


def test_cross_shift_table_counted_once_in_paying_shift(client, staff, session, evening_shift):
    oid = served_order(client, staff, [(BEER, 2)])                  # 30k + VAT = 32.400
    am = morning_shift(session, evening_shift)
    o = session.get(TableOrder, oid)
    o.shift_id = am                                                  # bàn mở từ ca sáng
    session.commit()
    request_payment(client, staff, oid)
    inv = invoice(client, staff, oid)
    assert pay(client, staff, inv["invoice_id"], method="CASH", received_amount=50_000).status_code == 200
    assert preview(client, staff, am)["cash_revenue"] == 0
    pm = preview(client, staff, evening_shift)
    assert pm["cash_revenue"] == 32_400 and pm["invoice_count"] == 1
    cur = client.get("/api/v1/shifts/current/closing-preview", headers=staff["cashier"]).json()["data"]
    assert cur["shift"]["shift_id"] == evening_shift
    day = clock.now().date().isoformat()
    rep = client.get("/api/v1/admin/reports/revenue", headers=staff["mgr"], params={"from": day, "to": day}).json()["data"]
    assert rep["totals"]["revenue"] >= 32_400
    assert any(m["method"] == "CASH" for m in rep["by_method"])
    assert rep["top_items"] and rep["kds_speed"]


def test_close_requires_reason_then_reject_then_approve(client, staff, session, evening_shift, printer):
    oid = served_order(client, staff, [(BEER, 2)])
    request_payment(client, staff, oid)
    inv = invoice(client, staff, oid)
    pay(client, staff, inv["invoice_id"], method="CASH", received_amount=32_400)
    url = f"/api/v1/shifts/{evening_shift}/close-bm06"
    r = client.post(url, headers=staff["cashier"], json={"opening_cash": 1_000_000, "actual_cash_counted": 1_030_000})
    assert r.status_code == 409 and r.json()["error"]["code"] == "ERR_VARIANCE_REASON_REQUIRED"
    assert r.json()["error"]["details"]["cash_variance"] == -2_400
    assert client.post(url, headers=staff["waiter"], json={"opening_cash": 0, "actual_cash_counted": 0}).status_code == 403
    r = client.post(url, headers=staff["cashier"], json={"opening_cash": 1_000_000, "actual_cash_counted": 1_030_000,
                                                         "variance_reason": "Thối nhầm cho bàn A01"})
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["shift"]["status"] == "PENDING_APPROVAL" and d["report"]["cash_variance"] == -2_400
    assert any("BM-06" in p.name for p in printer.out_dir.iterdir())
    assert client.post(url, headers=staff["cashier"], json={"opening_cash": 0, "actual_cash_counted": 0}).status_code == 409

    pend = client.get("/api/v1/shifts/pending-approval", headers=staff["mgr"]).json()["data"]
    assert [p["shift"]["shift_id"] for p in pend] == [evening_shift]
    r = client.patch(f"/api/v1/shifts/{evening_shift}/approve", headers=staff["mgr"],
                     json={"decision": "REJECT", "reason": "Đếm lại két"})
    assert r.json()["data"]["shift"]["status"] == "OPEN" and r.json()["data"]["shift"]["reject_reason"] == "Đếm lại két"
    r = client.post(url, headers=staff["cashier"], json={"opening_cash": 1_000_000, "actual_cash_counted": 1_032_400})
    assert r.status_code == 200 and r.json()["data"]["report"]["cash_variance"] == 0      # đóng lại: cập nhật biên bản
    r = client.patch(f"/api/v1/shifts/{evening_shift}/approve", headers=staff["mgr"], json={"decision": "APPROVE"})
    assert r.status_code == 200 and r.json()["data"]["shift"]["status"] == "CLOSED"
    assert session.scalar(select(AuditLog).where(AuditLog.action_type == "SHIFT_CLOSED", AuditLog.target_id == str(evening_shift)))
    # phiên đăng nhập của ca bị thu hồi ngay
    assert client.get("/api/v1/auth/me", headers=staff["cashier"]).status_code == 401


def test_handover_note(client, staff, session, evening_shift):
    url = f"/api/v1/shifts/{evening_shift}/handover-notes"
    r = client.post(url, headers=staff["waiter"], json={"area_id": 1, "pending_items_summary": "A03 còn 1 lẩu chưa ra",
                                                        "special_notes": "Khách A05 quen, ưu tiên"})
    assert r.status_code == 201 and r.json()["data"]["handover_status"] == "HANDED_OVER"
    assert client.post(url, headers=staff["waiter"], json={"area_id": 3}).status_code == 409
    a = session.scalar(select(ShiftAssignment).where(ShiftAssignment.shift_id == evening_shift, ShiftAssignment.area_id == 1,
                                                     ShiftAssignment.notification_routing_active.is_(False)))
    assert a is not None


def test_report_exports_and_audit_logs(client, staff):
    day = clock.now().date().isoformat()
    for fmt, ctype in (("pdf", "application/pdf"), ("xlsx", "spreadsheetml")):
        r = client.get("/api/v1/admin/reports/revenue", headers=staff["mgr"], params={"from": day, "to": day, "format": fmt})
        assert r.status_code == 200 and ctype in r.headers["content-type"] and len(r.content) > 500
    assert client.get("/api/v1/admin/reports/revenue", headers=staff["cashier"], params={"from": day, "to": day}).status_code == 403
    r = client.get("/api/v1/admin/reports/revenue", headers=staff["mgr"], params={"from": "2025-01-01", "to": "2026-12-31"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "ERR_RANGE_TOO_LARGE"
    logs = client.get("/api/v1/admin/audit-logs", headers=staff["mgr"], params={"size": 5}).json()["data"]
    assert {"total", "items", "page"} <= set(logs)
    assert client.get("/api/v1/admin/audit-logs", headers=staff["cashier"]).status_code == 403

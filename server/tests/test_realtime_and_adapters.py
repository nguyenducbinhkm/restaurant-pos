"""Realtime phát sau commit · WebSocket bắt tay & chia phòng · Adapter máy in / VietQR / xuất báo cáo · /health."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

import pytest
from starlette.websockets import WebSocketDisconnect

from app.domain.enums import RoleId
from app.infra.subsystems.payment_gateway.interface import TxnStatus
from app.infra.subsystems.payment_gateway.mock_adapter import MockVietQRAdapter
from app.infra.subsystems.payment_gateway.vietqr import build_vietqr_payload, crc16_ccitt, parse_tlv
from app.infra.subsystems.printing.adapters import MockPrinterAdapter
from app.infra.subsystems.printing.interface import BillDTO, KitchenTicketDTO
from app.infra.subsystems.realtime.events import ROOM_TABLE_MAP, Ev, RealtimeEvent
from app.infra.subsystems.report_export.exporter import ReportDTO, ReportExporter


# ------------------------------------------------------------------ Phát sự kiện sau commit
def test_events_published_only_after_commit(uow, recorder):
    ev = RealtimeEvent(Ev.TABLE_STATUS_CHANGED, (ROOM_TABLE_MAP,), {"table_id": 1})
    uow.publish(ev)
    uow.rollback()
    assert recorder.sent == []           # rollback ⇒ không phát
    uow.publish(ev)
    uow.commit()
    assert recorder.sent == [ev]         # commit ⇒ phát đúng 1 lần


# ------------------------------------------------------------------ WebSocket
def test_websocket_rejects_invalid_token(client):
    with pytest.raises(WebSocketDisconnect) as exc:
        with client.websocket_connect("/ws/v1/connect?token=sai&device_id=x") as ws:
            ws.receive_json()
    assert exc.value.code == 4401


def test_websocket_joins_role_rooms_and_heartbeat(client, login, make_employee):
    cashier = make_employee(RoleId.CASHIER)
    token = login(cashier.username).json()["data"]["access_token"]
    with client.websocket_connect(f"/ws/v1/connect?token={token}&device_id=POS-1") as ws:
        hello = ws.receive_json()
        assert hello["event"] == "connected"
        assert {"cashier:pos", "table_map:all", "all", f"employee:{cashier.employee_id}"} <= set(hello["payload"]["rooms"])
        ws.send_json({"event": "ping"})
        assert ws.receive_json()["event"] == "pong"


def test_kds_device_joins_station_room(client, login, make_employee):
    cook = make_employee(RoleId.KITCHEN_BAR)
    token = login(cook.username).json()["data"]["access_token"]
    with client.websocket_connect(f"/ws/v1/connect?token={token}&device_id=KDS-BAR&station=BEER_BAR") as ws:
        rooms = set(ws.receive_json()["payload"]["rooms"])
    assert "kds:BEER_BAR" in rooms and "table_map:all" not in rooms


# ------------------------------------------------------------------ VietQR (EMVCo)
def test_vietqr_payload_is_valid_emvco():
    payload = build_vietqr_payload(bank_bin="970436", account_no="0011000000000", amount=1649470,
                                   description="RTSMS HĐ014")
    assert payload[-4:] == crc16_ccitt(payload[:-4])          # CRC16 đúng
    tlv = parse_tlv(payload)
    assert tlv["00"] == "01" and tlv["01"] == "12" and tlv["53"] == "704" and tlv["54"] == "1649470"
    assert "A000000727" in tlv["38"] and "970436" in tlv["38"]
    assert "RTSMS HD014" in tlv["62"]                          # nội dung không dấu


def test_mock_gateway_webhook_signature_and_requery():
    gw = MockVietQRAdapter(bank_bin="970436", account_no="001", webhook_secret="s3cret")
    qr = gw.create_dynamic_qr(14, Decimal("1649470"), "RTSMS-HD014-91")
    assert gw.query_transaction_status(qr.txn_ref).status == TxnStatus.PENDING
    body, sig = gw.simulate_customer_paid(qr.txn_ref)
    assert gw.verify_webhook_signature(body, sig)
    assert not gw.verify_webhook_signature(body, "0" * 64)    # chữ ký giả ⇒ từ chối
    assert gw.query_transaction_status(qr.txn_ref).status == TxnStatus.SUCCESS


# ------------------------------------------------------------------ Máy in (giả lập)
def test_mock_printer_writes_k80_and_reports_offline(tmp_path):
    printer = MockPrinterAdapter(tmp_path)
    ticket = KitchenTicketDTO("T015", "B01", "KITCHEN", datetime(2026, 12, 16, 18, 10),
                              [(1, "Đậu phụ tẩm hành", "Rán giòn, không hành")])
    res = printer.print_kitchen_ticket(ticket)
    assert res.success and "Đậu phụ tẩm hành" in open(res.path, encoding="utf-8").read()
    bill = BillDTO("HD-014", ["A05", "A06"], "Tuấn", [("Bia hơi Hà Nội", 16, Decimal(15000), Decimal(240000))],
                   Decimal(2095000), Decimal(104750), Decimal(8), Decimal(159220), Decimal(500000), Decimal(1649470),
                   datetime(2026, 12, 16, 18, 30), "KM-DOAN10", "VietQR")
    text = open(printer.print_official_invoice(bill).path, encoding="utf-8").read()
    assert "1.649.470" in text and "Trừ tiền đặt cọc" in text
    assert all(len(line) <= 48 for line in text.splitlines())
    printer.offline = True
    res = printer.print_official_invoice(bill)
    assert res.success is False and not printer.check_printer_health()   # lỗi máy in không ném ngoại lệ


# ------------------------------------------------------------------ Xuất báo cáo
def test_report_exporter_pdf_and_excel():
    rep = ReportDTO("Doanh thu ngày", ["Giờ", "Doanh thu"], [["18h", 4680000], ["19h", 6840000]],
                    summary={"Tổng": 11520000})
    exp = ReportExporter(r"C:\Windows\Fonts\arial.ttf")
    assert exp.export_pdf(rep).startswith(b"%PDF")
    assert exp.export_excel(rep)[:2] == b"PK"


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json()["data"]["database"] is True

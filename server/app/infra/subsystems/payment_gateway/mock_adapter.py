"""MockVietQRAdapter — giả lập cổng Napas VietQR & máy cà thẻ cho môi trường dev/demo.

* Sinh chuỗi VietQR EMVCo thật (quét được bằng app ngân hàng — nhưng KHÔNG có tiền thật chảy về hệ thống).
* `simulate_customer_paid(ref)` = "khách đã chuyển khoản": đổi trạng thái & trả về (body, chữ ký HMAC)
  để gọi webhook `POST /payments/vietqr/webhook` giống ngân hàng thật (Giai đoạn 7).
* Máy cà thẻ giả lập: duyệt ngay.
"""
from __future__ import annotations

import json
from datetime import timedelta
from decimal import Decimal

from app.infra.clock import clock
from app.infra.subsystems.payment_gateway.interface import (
    IPaymentGateway,
    QrPayload,
    TerminalResult,
    TxnQueryResult,
    TxnStatus,
    hmac_sha256_hex,
    verify_hmac,
)
from app.infra.subsystems.payment_gateway.vietqr import build_vietqr_payload

QR_TTL = timedelta(minutes=15)


class MockVietQRAdapter(IPaymentGateway):
    def __init__(self, *, bank_bin: str, account_no: str, webhook_secret: str) -> None:
        self.bank_bin, self.account_no, self.secret = bank_bin, account_no, webhook_secret
        self._txns: dict[str, dict] = {}
        self.gateway_down = False     # giả lập cổng mất kết nối (để thử Re-query / đối soát thủ công)

    def create_dynamic_qr(self, invoice_id: int, amount: Decimal, txn_ref: str) -> QrPayload:
        amt = int(amount)
        payload = build_vietqr_payload(bank_bin=self.bank_bin, account_no=self.account_no, amount=amt,
                                       description=txn_ref)
        expires = clock.now() + QR_TTL
        self._txns[txn_ref] = {"invoice_id": invoice_id, "amount": amt, "status": TxnStatus.PENDING,
                               "expires_at": expires}
        return QrPayload(txn_ref, payload, amt, expires)

    def send_to_card_terminal(self, invoice_id: int, amount: Decimal, txn_ref: str) -> TerminalResult:
        self._txns[txn_ref] = {"invoice_id": invoice_id, "amount": int(amount), "status": TxnStatus.SUCCESS,
                               "expires_at": clock.now() + QR_TTL}
        return TerminalResult(txn_ref, TxnStatus.SUCCESS, card_last4="4242")

    def verify_webhook_signature(self, raw_body: bytes, signature: str) -> bool:
        return verify_hmac(self.secret, raw_body, signature)

    def query_transaction_status(self, gateway_txn_ref: str) -> TxnQueryResult:
        if self.gateway_down:
            raise ConnectionError("Cổng VietQR không phản hồi (giả lập)")
        txn = self._txns.get(gateway_txn_ref)
        if txn is None:
            return TxnQueryResult(gateway_txn_ref, TxnStatus.FAILED)
        if txn["status"] == TxnStatus.PENDING and clock.now() > txn["expires_at"]:
            txn["status"] = TxnStatus.EXPIRED
        return TxnQueryResult(gateway_txn_ref, txn["status"], txn["amount"], txn.get("bank_txn_id"))

    # ------------------------------------------------------------ chỉ dùng dev/demo
    def simulate_customer_paid(self, txn_ref: str) -> tuple[bytes, str]:
        txn = self._txns[txn_ref]
        txn["status"] = TxnStatus.SUCCESS
        txn["bank_txn_id"] = f"FT{clock.now():%y%m%d%H%M%S}"
        body = json.dumps({"gateway_txn_ref": txn_ref, "status": "SUCCESS", "amount": txn["amount"],
                           "bank_txn_id": txn["bank_txn_id"]}).encode("utf-8")
        return body, hmac_sha256_hex(self.secret, body)

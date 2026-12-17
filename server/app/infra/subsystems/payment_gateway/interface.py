"""IPaymentGateway — cổng thanh toán Napas VietQR / máy cà thẻ (Lesson10 Mục 2.1 & 5.1 — Adapter)."""
from __future__ import annotations

import hashlib
import hmac
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum


class TxnStatus(StrEnum):
    PENDING = "PENDING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    EXPIRED = "EXPIRED"


@dataclass
class QrPayload:
    txn_ref: str
    emvco_payload: str
    amount: int
    expires_at: datetime


@dataclass
class TerminalResult:
    txn_ref: str
    status: TxnStatus
    card_last4: str | None = None


@dataclass
class TxnQueryResult:
    txn_ref: str
    status: TxnStatus
    amount: int | None = None
    bank_txn_id: str | None = None


class IPaymentGateway(ABC):
    @abstractmethod
    def create_dynamic_qr(self, invoice_id: int, amount: Decimal, txn_ref: str) -> QrPayload: ...

    @abstractmethod
    def send_to_card_terminal(self, invoice_id: int, amount: Decimal, txn_ref: str) -> TerminalResult: ...

    @abstractmethod
    def verify_webhook_signature(self, raw_body: bytes, signature: str) -> bool: ...

    @abstractmethod
    def query_transaction_status(self, gateway_txn_ref: str) -> TxnQueryResult: ...


def hmac_sha256_hex(secret: str, raw_body: bytes) -> str:
    return hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()


def verify_hmac(secret: str, raw_body: bytes, signature: str) -> bool:
    return hmac.compare_digest(hmac_sha256_hex(secret, raw_body), (signature or "").strip().lower())

"""IPrinterService — hệ thống con in nhiệt ESC/POS K80 (Lesson10 Mục 2.1, NFR-CONS-03, NFR-REL-05).

Service nghiệp vụ chuẩn bị DTO; adapter chỉ lo dàn trang & gửi máy in (không truy cập CSDL).
Lỗi máy in KHÔNG ném ngoại lệ ra nghiệp vụ: trả `PrintResult(success=False)` để lưu PRINT_FAILED và cho in lại.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

K80_WIDTH = 48   # số ký tự / dòng (font A) của giấy 80mm


def vnd(amount: Decimal | int | float | None) -> str:
    """Định dạng tiền Việt: 1649470 → '1.649.470'."""
    return f"{int(amount or 0):,}".replace(",", ".")


@dataclass
class PrintResult:
    success: bool
    document: str
    message: str = ""
    path: str | None = None


@dataclass
class KitchenTicketDTO:                     # BM-03
    ticket_number: str
    table_number: str
    station_id: str
    sent_at: datetime
    items: list[tuple[int, str, str | None]]   # (số lượng, tên món, ghi chú)
    is_remake: bool = False
    waiter_name: str = ""


@dataclass
class BillDTO:                              # Tạm tính / BM-05
    invoice_number: str
    table_numbers: list[str]
    cashier_name: str
    lines: list[tuple[str, int, Decimal, Decimal]]   # (tên, SL, đơn giá, thành tiền)
    subtotal: Decimal
    discount_amount: Decimal
    vat_rate: Decimal
    vat_amount: Decimal
    deposit_deducted: Decimal
    amount_due: Decimal
    printed_at: datetime
    promotion_name: str | None = None
    payment_method: str | None = None
    received_amount: Decimal | None = None
    change_amount: Decimal | None = None
    restaurant_name: str = "NHÀ HÀNG BIA HẢI HƯNG"


@dataclass
class DepositReceiptDTO:                    # BM-01 — Phiếu đặt bàn & biên nhận tiền cọc
    reservation_code: str
    customer_name: str
    customer_phone: str
    arrival_time: datetime
    party_size: int
    table_numbers: list[str]
    deposit_amount: Decimal
    method: str
    cashier_name: str
    printed_at: datetime
    guest_notes: str | None = None
    restaurant_name: str = "NHÀ HÀNG BIA HẢI HƯNG"


@dataclass
class ClosingReportDTO:                     # BM-06
    shift_name: str
    shift_date: str
    cashier_name: str
    invoice_count: int
    opening_cash: Decimal
    cash_revenue: Decimal
    vietqr_revenue: Decimal
    card_revenue: Decimal
    deposit_applied_total: Decimal
    deposit_cash_net: Decimal
    actual_cash_counted: Decimal
    cash_variance: Decimal
    printed_at: datetime
    variance_reason: str | None = None
    unpaid_tables: list[str] = field(default_factory=list)


class IPrinterService(ABC):
    @abstractmethod
    def print_kitchen_ticket(self, ticket: KitchenTicketDTO) -> PrintResult: ...

    @abstractmethod
    def print_proforma_bill(self, bill: BillDTO) -> PrintResult: ...

    @abstractmethod
    def print_official_invoice(self, bill: BillDTO) -> PrintResult: ...

    def print_deposit_receipt(self, receipt: DepositReceiptDTO) -> PrintResult:   # BM-01 (GĐ8)
        raise NotImplementedError

    @abstractmethod
    def print_closing_report(self, report: ClosingReportDTO) -> PrintResult: ...

    @abstractmethod
    def check_printer_health(self) -> bool: ...

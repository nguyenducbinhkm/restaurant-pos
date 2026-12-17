"""Adapter máy in: MockPrinterAdapter (ghi tệp .txt — môi trường dev) & EscPosPrinterAdapter (máy in thật)."""
from __future__ import annotations

import unicodedata
from pathlib import Path

import structlog

from app.infra.clock import clock
from app.infra.subsystems.printing import layout
from app.infra.subsystems.printing.interface import (
    BillDTO,
    ClosingReportDTO,
    DepositReceiptDTO,
    IPrinterService,
    KitchenTicketDTO,
    PrintResult,
)

log = structlog.get_logger("printer")


class _LayoutPrinter(IPrinterService):
    """Lớp nền: dàn trang chung, lớp con chỉ hiện thực `_send`."""

    def _send(self, form: str, lines: list[str]) -> PrintResult:  # pragma: no cover - lớp con hiện thực
        raise NotImplementedError

    def _safe_send(self, form: str, lines: list[str]) -> PrintResult:
        try:
            return self._send(form, lines)
        except Exception as exc:   # NFR-REL-05: báo lỗi, không làm hỏng nghiệp vụ
            log.warning("print_failed", form=form, error=str(exc))
            return PrintResult(False, form, f"Máy in chưa sẵn sàng: {exc}")

    def print_kitchen_ticket(self, ticket: KitchenTicketDTO) -> PrintResult:
        return self._safe_send("BM-03", layout.kitchen_ticket(ticket))

    def print_proforma_bill(self, bill: BillDTO) -> PrintResult:
        return self._safe_send("TAM-TINH", layout.bill(bill, official=False))

    def print_official_invoice(self, bill: BillDTO) -> PrintResult:
        return self._safe_send("BM-05", layout.bill(bill, official=True))

    def print_closing_report(self, report: ClosingReportDTO) -> PrintResult:
        return self._safe_send("BM-06", layout.closing_report(report))

    def print_deposit_receipt(self, receipt: DepositReceiptDTO) -> PrintResult:
        return self._safe_send("BM-01", layout.deposit_receipt(receipt))


class MockPrinterAdapter(_LayoutPrinter):
    """Ghi chứng từ ra `printouts/` thay cho máy in. Đặt `offline = True` để giả lập hết giấy / mất kết nối."""

    def __init__(self, out_dir: Path) -> None:
        self.out_dir = Path(out_dir)
        self.offline = False

    def _send(self, form: str, lines: list[str]) -> PrintResult:
        if self.offline:
            raise ConnectionError("máy in K80 mất kết nối (giả lập)")
        self.out_dir.mkdir(parents=True, exist_ok=True)
        path = self.out_dir / f"{clock.now():%Y%m%d_%H%M%S}_{form}_{id(lines) % 10000:04d}.txt"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        log.info("printed_mock", form=form, path=str(path))
        return PrintResult(True, form, "Đã in (giả lập)", str(path))

    def check_printer_health(self) -> bool:
        return not self.offline


class EscPosPrinterAdapter(_LayoutPrinter):
    """Máy in nhiệt ESC/POS qua mạng LAN (TCP 9100). Cần `pip install .[printer]`.

    Ghi chú: nhiều máy in K80 phổ thông không có bảng mã tiếng Việt; adapter thử in UTF-8,
    nếu máy in báo lỗi bảng mã có thể bật `ascii_fallback` để in không dấu.
    """

    def __init__(self, host: str, port: int = 9100, ascii_fallback: bool = False) -> None:
        self.host, self.port, self.ascii_fallback = host, port, ascii_fallback

    def _printer(self):
        from escpos.printer import Network  # import trễ: chỉ cần khi dùng máy in thật

        return Network(self.host, port=self.port, timeout=5)

    def _send(self, form: str, lines: list[str]) -> PrintResult:
        p = self._printer()
        try:
            text = "\n".join(lines) + "\n"
            if self.ascii_fallback:
                text = text.replace("đ", "d").replace("Đ", "D")
                text = unicodedata.normalize("NFD", text).encode("ascii", "ignore").decode()
            p.text(text)
            p.cut()
        finally:
            p.close()
        return PrintResult(True, form, "Đã in")

    def check_printer_health(self) -> bool:
        try:
            p = self._printer()
            p.close()
            return True
        except Exception:
            return False

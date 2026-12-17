"""Nơi chọn & cung cấp hiện thực cho 4 hệ thống con (subsystem proxy — Lesson10 Mục 2).

Đổi máy in / ngân hàng chỉ cần đổi cấu hình `PRINTER_ADAPTER`, `PAYMENT_ADAPTER` trong .env —
tầng nghiệp vụ chỉ biết tới interface (NFR-SUPP-01).
"""
from __future__ import annotations

from functools import lru_cache

from app.config import get_settings
from app.infra.subsystems.payment_gateway.interface import IPaymentGateway
from app.infra.subsystems.printing.interface import IPrinterService
from app.infra.subsystems.realtime.broadcaster import IRealtimeBroadcaster, WebSocketBroadcaster
from app.infra.subsystems.realtime.manager import manager
from app.infra.subsystems.report_export.exporter import IReportExporter, ReportExporter

_broadcaster: IRealtimeBroadcaster = WebSocketBroadcaster(manager)


def get_broadcaster() -> IRealtimeBroadcaster:
    return _broadcaster


def set_broadcaster(b: IRealtimeBroadcaster) -> IRealtimeBroadcaster:
    """Thay broadcaster (dùng trong test). Trả về broadcaster cũ để khôi phục."""
    global _broadcaster
    old, _broadcaster = _broadcaster, b
    return old


@lru_cache
def get_printer() -> IPrinterService:
    s = get_settings()
    if s.printer_adapter == "escpos":
        from app.infra.subsystems.printing.adapters import EscPosPrinterAdapter

        return EscPosPrinterAdapter(s.printer_host, s.printer_port)
    from app.infra.subsystems.printing.adapters import MockPrinterAdapter

    return MockPrinterAdapter(s.printout_dir)


@lru_cache
def get_payment_gateway() -> IPaymentGateway:
    s = get_settings()
    if s.payment_adapter != "mock":
        raise NotImplementedError("Chưa tích hợp cổng Napas thật — dùng PAYMENT_ADAPTER=mock")
    from app.infra.subsystems.payment_gateway.mock_adapter import MockVietQRAdapter

    return MockVietQRAdapter(bank_bin=s.vietqr_bank_bin, account_no=s.vietqr_account_no,
                             webhook_secret=s.vietqr_webhook_secret)


@lru_cache
def get_report_exporter() -> IReportExporter:
    return ReportExporter(get_settings().report_font_path)


_storage = None


def get_image_storage():
    """Kho ảnh món (Supabase Storage). Ném StorageUnavailable nếu chưa cấu hình."""
    global _storage
    if _storage is None:
        from app.infra.subsystems.storage.supabase_storage import SupabaseStorage

        s = get_settings()
        _storage = SupabaseStorage(s.supabase_url, s.supabase_key, s.supabase_bucket)
    return _storage


def set_image_storage(st):
    """Thay kho ảnh (dùng trong test). Trả về kho cũ."""
    global _storage
    old, _storage = _storage, st
    return old

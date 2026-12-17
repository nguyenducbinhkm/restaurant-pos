"""PKG-4 · Thanh toán & Hóa đơn — Router.

Giai đoạn 7: UC-14 (kiểm đồ & yêu cầu thanh toán), UC-15 (thanh toán Tiền mặt / VietQR / Thẻ), UC-07 (giải phóng bàn).
UC-16 (gộp / tách hóa đơn) ở Giai đoạn 9.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import JSONResponse

from app.db import UnitOfWork, get_uow
from app.domain.enums import RoleId
from app.infra.idempotency import require_idempotency_key
from app.infra.responses import Envelope, ok
from app.infra.security import CurrentUser, require_roles
from app.modules.pkg4_billing.schemas import (
    ManualVerifyIn,
    MergeSplitIn,
    PayIn,
    PromotionIn,
    ReleaseIn,
    RequestPaymentIn,
)
from app.modules.pkg4_billing.service import BillingService

router = APIRouter(tags=["PKG-4 · Thanh toán & Hóa đơn"])
R = RoleId
CASHIER = require_roles(R.CASHIER, R.MANAGER)
FLOOR = require_roles(R.WAITER, R.MANAGER)


@router.post("/orders/{order_id}/request-payment", response_model=Envelope[dict],
             summary="UC-14 · Kiểm đồ (trả nguyên nắp, hủy món chưa ra) & gửi yêu cầu thanh toán")
def request_payment(order_id: int, body: RequestPaymentIn, user: CurrentUser = Depends(FLOOR),
                    uow: UnitOfWork = Depends(get_uow)):
    return ok(BillingService(uow).request_payment(order_id, body, user))


@router.get("/cashier/queue", response_model=Envelope[dict], summary="UC-15 · Hàng đợi Thu ngân: chờ thanh toán / đang ăn / đã trả")
def cashier_queue(_: CurrentUser = Depends(CASHIER), uow: UnitOfWork = Depends(get_uow)):
    return ok(BillingService(uow).cashier_queue())


@router.post("/orders/{order_id}/invoice", response_model=Envelope[dict],
             summary="UC-14/15 · Mở (hoặc tạo) hóa đơn tạm tính của phiên, tính lại theo món hiện tại")
def open_invoice(order_id: int, user: CurrentUser = Depends(CASHIER), uow: UnitOfWork = Depends(get_uow)):
    return ok(BillingService(uow).open_invoice(order_id, user))


@router.get("/invoices/{invoice_id}", response_model=Envelope[dict], summary="UC-15 · Chi tiết hóa đơn")
def get_invoice(invoice_id: int, _: CurrentUser = Depends(CASHIER), uow: UnitOfWork = Depends(get_uow)):
    return ok(BillingService(uow).invoice_detail(invoice_id))


@router.patch("/invoices/{invoice_id}/promotion", response_model=Envelope[dict],
              summary="UC-15 · Áp / gỡ khuyến mãi, tính lại VAT & số khách cần trả")
def set_promotion(invoice_id: int, body: PromotionIn, _: CurrentUser = Depends(CASHIER),
                  uow: UnitOfWork = Depends(get_uow)):
    return ok(BillingService(uow).set_promotion(invoice_id, body.promotion_id))


@router.post("/invoices/{invoice_id}/print", response_model=Envelope[dict],
             summary="UC-14/15 · In tạm tính (chưa trả) hoặc in lại hóa đơn BM-05 (đã trả) — không tính trùng tiền")
def print_invoice(invoice_id: int, user: CurrentUser = Depends(CASHIER), uow: UnitOfWork = Depends(get_uow)):
    return ok(BillingService(uow).print_invoice(invoice_id, user))


@router.post("/invoices/{invoice_id}/pay", response_model=Envelope[dict], status_code=200,
             summary="UC-15 · Thu tiền (Tiền mặt / Thẻ: 200 chốt ngay; VietQR: 202 trả mã QR chờ ngân hàng báo)")
def pay_invoice(invoice_id: int, body: PayIn, key: str = Depends(require_idempotency_key),
                user: CurrentUser = Depends(CASHIER), uow: UnitOfWork = Depends(get_uow)):
    data, status = BillingService(uow).pay(invoice_id, body, key, user)
    return JSONResponse(ok(data), status_code=status)


@router.post("/invoices/merge-or-split", response_model=Envelope[dict], status_code=201,
             summary="UC-16 · Gộp nhiều bàn vào 1 hóa đơn / tách 2–4 hóa đơn con / hoàn tác — ghi nhật ký BILL_MERGED_SPLIT")
def merge_or_split(body: MergeSplitIn, user: CurrentUser = Depends(CASHIER), uow: UnitOfWork = Depends(get_uow)):
    return ok(BillingService(uow).merge_or_split(body, user))


@router.post("/invoices/{invoice_id}/cancel-pending", response_model=Envelope[dict],
             summary="UC-15 · Hủy mã QR / lệnh cà thẻ đang chờ (khách đổi cách trả)")
def cancel_pending(invoice_id: int, _: CurrentUser = Depends(CASHIER), uow: UnitOfWork = Depends(get_uow)):
    return ok(BillingService(uow).cancel_pending(invoice_id))


@router.post("/payments/vietqr/webhook", response_model=Envelope[dict],
             summary="UC-15 · Ngân hàng báo đã nhận tiền (xác thực chữ ký HMAC X-VietQR-Signature)")
async def vietqr_webhook(request: Request, x_vietqr_signature: str | None = Header(None, alias="X-VietQR-Signature"),
                         uow: UnitOfWork = Depends(get_uow)):
    raw = await request.body()
    return ok(BillingService(uow).webhook(raw, x_vietqr_signature))


@router.get("/payments/{gateway_txn_ref}/requery", response_model=Envelope[dict],
            summary="UC-15 · Kiểm tra lại giao dịch VietQR khi quá 30 giây chưa có tin ngân hàng")
def requery(gateway_txn_ref: str, _: CurrentUser = Depends(CASHIER), uow: UnitOfWork = Depends(get_uow)):
    return ok(BillingService(uow).requery(gateway_txn_ref))


@router.post("/payments/{gateway_txn_ref}/manual-verify", response_model=Envelope[dict],
             summary="UC-15 · Đối soát thủ công khi cổng ngân hàng lỗi (bắt buộc mã giao dịch ngân hàng)")
def manual_verify(gateway_txn_ref: str, body: ManualVerifyIn, user: CurrentUser = Depends(CASHIER),
                  uow: UnitOfWork = Depends(get_uow)):
    return ok(BillingService(uow).manual_verify(gateway_txn_ref, body.bank_ref, user))


@router.post("/payments/{gateway_txn_ref}/simulate-paid", response_model=Envelope[dict],
             summary="Chạy thử · Giả lập khách đã chuyển khoản (chỉ có khi dùng cổng VietQR giả lập)")
def simulate_paid(gateway_txn_ref: str, _: CurrentUser = Depends(CASHIER), uow: UnitOfWork = Depends(get_uow)):
    return ok(BillingService(uow).simulate_paid(gateway_txn_ref))


@router.post("/tables/{table_id}/release", response_model=Envelope[dict],
             summary="UC-07 · Giải phóng bàn đã thanh toán (CHO_THANH_TOAN → CHO_DON), báo đồ khách để quên")
def release_table(table_id: int, body: ReleaseIn | None = None, user: CurrentUser = Depends(FLOOR),
                  uow: UnitOfWork = Depends(get_uow)):
    b = body or ReleaseIn()
    return ok(BillingService(uow).release_table(table_id, b.has_lost_items, b.lost_note, user))


@router.post("/tables/{table_id}/ready", response_model=Envelope[dict],
             summary="UC-07 · Dọn xong — bàn trống (CHO_DON → TRONG), báo Lễ tân")
def mark_ready(table_id: int, _: CurrentUser = Depends(FLOOR), uow: UnitOfWork = Depends(get_uow)):
    return ok(BillingService(uow).mark_ready(table_id))

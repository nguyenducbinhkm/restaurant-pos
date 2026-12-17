"""PKG-3 · Gọi món, KDS & Sự cố — Router.

Giai đoạn 6: UC-08 (gửi món), UC-09 (bưng ra bàn), UC-10 (hủy / sửa món chờ), UC-13 (KDS).
UC-11 (sự cố) và UC-12 (báo hết món) ở Giai đoạn 9.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse

from app.db import UnitOfWork, get_uow
from app.domain.enums import RoleId, StationId
from app.infra.idempotency import require_idempotency_key
from app.infra.responses import Envelope, ok
from app.infra.security import CurrentUser, require_roles
from app.modules.pkg3_order_kds.exception_service import ExceptionService
from app.modules.pkg3_order_kds.schemas import (
    AvailabilityIn,
    IncidentCreateIn,
    IncidentDecisionIn,
    ItemIdsIn,
    ItemModifyIn,
    KdsBatchStatusIn,
    KdsStatusIn,
    TicketCreateIn,
)
from app.modules.pkg3_order_kds.service import KdsService, OrderService

router = APIRouter(tags=["PKG-3 · Gọi món, KDS & Sự cố"])
R = RoleId
WAITER = require_roles(R.WAITER)
KDS = require_roles(R.KITCHEN_BAR)


@router.get("/orders/{order_id}", response_model=Envelope[dict], summary="UC-08/10/14 · Phiên phục vụ kèm các lượt gọi & dòng món")
def get_order(order_id: int, _: CurrentUser = Depends(require_roles(R.WAITER, R.CASHIER, R.MANAGER, R.RECEPTIONIST)),
              uow: UnitOfWork = Depends(get_uow)):
    return ok(OrderService(uow).get_order(order_id))


@router.post("/orders/{order_id}/tickets", response_model=Envelope[dict], status_code=201,
             summary="UC-08 · Gửi món (X-Idempotency-Key), chốt giá & tách trạm Bếp / Quầy bia")
def create_ticket(order_id: int, body: TicketCreateIn, key: str = Depends(require_idempotency_key),
                  user: CurrentUser = Depends(WAITER), uow: UnitOfWork = Depends(get_uow)):
    result, created = OrderService(uow).create_ticket(order_id, body, key, user)
    return JSONResponse(ok(result), status_code=201 if created else 200)


@router.patch("/order-items/serve", response_model=Envelope[dict], summary="UC-09 · Đã bưng nhiều món ra bàn")
def serve_items(body: ItemIdsIn, user: CurrentUser = Depends(WAITER), uow: UnitOfWork = Depends(get_uow)):
    return ok(OrderService(uow).serve(body.order_item_ids, user))


@router.patch("/order-items/{order_item_id}/serve", response_model=Envelope[dict], summary="UC-09 · Đã bưng món ra bàn")
def serve_item(order_item_id: int, user: CurrentUser = Depends(WAITER), uow: UnitOfWork = Depends(get_uow)):
    return ok(OrderService(uow).serve([order_item_id], user))


@router.patch("/order-items/{order_item_id}/cancel", response_model=Envelope[dict],
              summary="UC-10 · Hủy món còn Chờ chế biến (409 nếu bếp đã bắt đầu)")
def cancel_item(order_item_id: int, reason: str | None = Query(None, max_length=255),
                user: CurrentUser = Depends(WAITER), uow: UnitOfWork = Depends(get_uow)):
    return ok(OrderService(uow).cancel_item(order_item_id, user, reason))


@router.patch("/order-items/{order_item_id}", response_model=Envelope[dict],
              summary="UC-10 · Sửa số lượng / ghi chú món còn Chờ chế biến")
def modify_item(order_item_id: int, body: ItemModifyIn, user: CurrentUser = Depends(WAITER),
                uow: UnitOfWork = Depends(get_uow)):
    return ok(OrderService(uow).modify_item(order_item_id, body, user))


@router.get("/kds/stations/{station_id}/queue", response_model=Envelope[dict],
            summary="UC-13 · Hàng đợi trạm (view=ticket: theo phiếu; aggregate: gộp theo đồ uống)")
def kds_queue(station_id: StationId, view: str = Query("ticket", pattern="^(ticket|aggregate)$"),
              _: CurrentUser = Depends(require_roles(R.KITCHEN_BAR, R.MANAGER)), uow: UnitOfWork = Depends(get_uow)):
    return ok(KdsService(uow).queue(station_id.value, view))


@router.patch("/kds/items/status", response_model=Envelope[dict], summary="UC-13 · Cập nhật hàng loạt (xong cả phiếu / gạch cả bàn)")
def kds_batch_status(body: KdsBatchStatusIn, user: CurrentUser = Depends(KDS), uow: UnitOfWork = Depends(get_uow)):
    return ok(KdsService(uow).update_status(body.order_item_ids, body.target_status, user))


@router.patch("/kds/items/{order_item_id}/status", response_model=Envelope[dict], summary="UC-13 · Cập nhật 1 món (1 chạm)")
def kds_item_status(order_item_id: int, body: KdsStatusIn, user: CurrentUser = Depends(KDS),
                    uow: UnitOfWork = Depends(get_uow)):
    return ok(KdsService(uow).update_status([order_item_id], body.target_status, user))


# ================================================================ Giai đoạn 9 — UC-12 Báo hết món · UC-11 Sự cố
@router.patch("/menu-items/{menu_item_id}/availability", response_model=Envelope[dict],
              summary="UC-12 · Báo TẠM HẾT / mở bán lại: khóa gọi món toàn hệ thống, món đang chờ → TAM_HET, báo Chạy bàn")
def set_availability(menu_item_id: int, body: AvailabilityIn,
                     user: CurrentUser = Depends(require_roles(R.KITCHEN_BAR, R.MANAGER)), uow: UnitOfWork = Depends(get_uow)):
    return ok(ExceptionService(uow).set_availability(menu_item_id, body.availability_status, user))


@router.post("/incidents", response_model=Envelope[dict], status_code=201,
             summary="UC-11 · Báo sự cố: nhẹ ⇒ phiếu làm lại 0đ ưu tiên; nghiêm trọng ⇒ chờ Quản lý duyệt")
def report_incident(body: IncidentCreateIn, user: CurrentUser = Depends(require_roles(R.WAITER, R.MANAGER)),
                    uow: UnitOfWork = Depends(get_uow)):
    return ok(ExceptionService(uow).report(body, user))


@router.get("/incidents", response_model=Envelope[list[dict]], summary="UC-11 · Sự cố chờ duyệt / đã xử lý")
def list_incidents(status: str = Query("OPEN", pattern="^(OPEN|RESOLVED)$"),
                   _: CurrentUser = Depends(require_roles(R.MANAGER)), uow: UnitOfWork = Depends(get_uow)):
    return ok(ExceptionService(uow).list(status))


@router.patch("/incidents/{incident_id}/approve", response_model=Envelope[dict],
              summary="UC-11 · Quản lý duyệt (giảm giá / hủy món đã ra / tặng / làm lại) hoặc từ chối — ghi nhật ký kiểm toán")
def decide_incident(incident_id: int, body: IncidentDecisionIn, user: CurrentUser = Depends(require_roles(R.MANAGER)),
                    uow: UnitOfWork = Depends(get_uow)):
    return ok(ExceptionService(uow).decide(incident_id, body, user))

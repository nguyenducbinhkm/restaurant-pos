"""PKG-2 · Quản lý Bàn & Đặt bàn — Router.

Giai đoạn 5: UC-05 (sơ đồ bàn), UC-06 (xếp / ghép / chuyển / tách bàn).
UC-07 (giải phóng & bàn sẵn sàng) ở Giai đoạn 7; UC-04 (đặt bàn & tiền cọc) ở Giai đoạn 8.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from app.db import UnitOfWork, get_uow
from app.domain.enums import ReservationStatus, RoleId
from app.infra.responses import Envelope, ok
from app.infra.security import CurrentUser, require_roles
from app.modules.pkg2_table.reservation_service import ReservationService
from app.modules.pkg2_table.schemas import (
    CancelOrNoShowIn,
    CheckInIn,
    DepositConfirmIn,
    ReservationCreateIn,
    ReservationUpdateIn,
    TableActionRequest,
    TableActionResult,
)
from app.modules.pkg2_table.service import TableAssignmentService, TableMapService

router = APIRouter(tags=["PKG-2 · Quản lý Bàn & Đặt bàn"])
R = RoleId


@router.get("/tables/map", response_model=Envelope[dict],
            summary="UC-05 · Sơ đồ bàn thời gian thực: 5 trạng thái, version, nhãn lịch đặt, 3 mức ưu tiên")
def table_map(area_id: int | None = None,
              user: CurrentUser = Depends(require_roles(R.RECEPTIONIST, R.WAITER, R.CASHIER, R.MANAGER)),
              uow: UnitOfWork = Depends(get_uow)):
    return ok(TableMapService(uow).table_map(user, area_id))


@router.post("/tables/assign-or-move", response_model=Envelope[TableActionResult],
             summary="UC-06 · Xếp khách vãng lai, ghép, chuyển, tách bàn (khóa lạc quan — 409 nếu xung đột)")
def assign_or_move(body: TableActionRequest, user: CurrentUser = Depends(require_roles(R.RECEPTIONIST, R.WAITER)),
                   uow: UnitOfWork = Depends(get_uow)):
    return ok(TableAssignmentService(uow).execute(body, user))


# ================================================================ UC-04 — Đặt bàn & tiền cọc (Giai đoạn 8)
FRONT = require_roles(R.RECEPTIONIST, R.MANAGER)


@router.get("/reservations", response_model=Envelope[list[dict]],
            summary="UC-04 · Tra cứu lịch đặt (tên / 4 số cuối SĐT / mã), lọc theo ngày & trạng thái")
def list_reservations(q: str | None = Query(None, max_length=50), status: ReservationStatus | None = None,
                      date: str | None = Query(None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
                      deposit_pending: bool = False,
                      _: CurrentUser = Depends(require_roles(R.RECEPTIONIST, R.CASHIER, R.MANAGER)),
                      uow: UnitOfWork = Depends(get_uow)):
    return ok(ReservationService(uow).list(q, status.value if status else None, date, deposit_pending))


@router.get("/reservations/{reservation_id}", response_model=Envelope[dict], summary="UC-04 · Chi tiết lịch đặt")
def get_reservation(reservation_id: int, _: CurrentUser = Depends(require_roles(R.RECEPTIONIST, R.CASHIER, R.MANAGER)),
                    uow: UnitOfWork = Depends(get_uow)):
    return ok(ReservationService(uow).get(reservation_id))


@router.post("/reservations", response_model=Envelope[dict], status_code=201,
             summary="UC-04 · Lập phiếu đặt bàn BM-01 (có bàn ⇒ BOOKED, chưa bàn ⇒ WAITING_ASSIGN); 409 nếu trùng lịch")
def create_reservation(body: ReservationCreateIn, user: CurrentUser = Depends(FRONT), uow: UnitOfWork = Depends(get_uow)):
    return ok(ReservationService(uow).create(body, user))


@router.patch("/reservations/{reservation_id}", response_model=Envelope[dict],
              summary="UC-04 · Sửa giờ / số khách / đổi bàn giữ dự phòng (E4)")
def update_reservation(reservation_id: int, body: ReservationUpdateIn, user: CurrentUser = Depends(FRONT),
                       uow: UnitOfWork = Depends(get_uow)):
    return ok(ReservationService(uow).update(reservation_id, body, user))


@router.post("/reservations/{reservation_id}/deposit-confirm", response_model=Envelope[dict], status_code=201,
             summary="UC-04 · Thu ngân xác nhận đã nhận tiền cọc (HELD) & in BM-01 — tách nhiệm vụ: chỉ CASHIER")
def confirm_deposit(reservation_id: int, body: DepositConfirmIn, user: CurrentUser = Depends(require_roles(R.CASHIER)),
                    uow: UnitOfWork = Depends(get_uow)):
    return ok(ReservationService(uow).confirm_deposit(reservation_id, body.amount, body.method, user))


@router.post("/reservations/{reservation_id}/check-in", response_model=Envelope[dict],
             summary="UC-04 · Check-in đoàn: lịch CHECKED_IN, bàn → CO_KHACH, mở phiên phục vụ gắn tiền cọc (ACID)")
def check_in(reservation_id: int, body: CheckInIn | None = None, user: CurrentUser = Depends(FRONT),
             uow: UnitOfWork = Depends(get_uow)):
    return ok(ReservationService(uow).check_in(reservation_id, body.guest_count if body else None, user))


@router.post("/reservations/{reservation_id}/cancel-or-noshow", response_model=Envelope[dict],
             summary="UC-04 · Hủy lịch / đánh dấu không đến: nhả bàn giữ, hoàn hoặc giữ cọc, ghi nhật ký kiểm toán")
def cancel_or_noshow(reservation_id: int, body: CancelOrNoShowIn, user: CurrentUser = Depends(FRONT),
                     uow: UnitOfWork = Depends(get_uow)):
    return ok(ReservationService(uow).cancel_or_noshow(reservation_id, body, user))

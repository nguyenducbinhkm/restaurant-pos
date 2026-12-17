"""PKG-1 Router — Hệ thống & Ca làm việc (UC-01 → UC-03).

Giai đoạn 2: UC-01 (đăng nhập / đăng xuất / hồ sơ); Giai đoạn 5: UC-02 (nhận ca); UC-03 ở Giai đoạn 10.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends

from app.db import UnitOfWork, get_uow
from app.domain.enums import RoleId
from app.infra.responses import Envelope, ok
from app.infra.security import ALL_ROLES, CurrentUser, require_roles
from app.modules.pkg1_shift.closing_service import ShiftClosingService
from app.modules.pkg1_shift.schemas import (
    CloseShiftIn,
    HandoverIn,
    LoginRequest,
    LoginResponse,
    MeResponse,
    ShiftDecisionIn,
)
from app.modules.pkg1_shift.service import AuthService
from app.modules.pkg1_shift.shift_service import ShiftReceiveService

router = APIRouter(tags=["PKG-1 · Hệ thống & Ca làm việc"])


@router.post("/auth/login", response_model=Envelope[LoginResponse], summary="UC-01 · Đăng nhập và cấp JWT")
def login(body: LoginRequest, uow: UnitOfWork = Depends(get_uow)):
    return ok(AuthService(uow).login(body.username, body.password, body.device_id))


@router.post("/auth/logout", response_model=Envelope[dict], summary="UC-01 · Đăng xuất, đóng phiên hiện tại")
def logout(user: CurrentUser = Depends(require_roles(*ALL_ROLES)), uow: UnitOfWork = Depends(get_uow)):
    AuthService(uow).logout(user)
    return ok({"logged_out": True})


@router.get("/auth/me", response_model=Envelope[MeResponse], summary="UC-01 · Hồ sơ, vai trò & khu vực ca hiện tại")
def me(user: CurrentUser = Depends(require_roles(*ALL_ROLES)), uow: UnitOfWork = Depends(get_uow)):
    return ok(AuthService(uow).me(user))


@router.get("/shifts/current/receive-info", response_model=Envelope[dict],
            summary="UC-02 · Khu được phân, bàn đang có khách & ghi chú bàn giao của ca trước")
def receive_info(user: CurrentUser = Depends(require_roles(RoleId.WAITER)), uow: UnitOfWork = Depends(get_uow)):
    return ok(ShiftReceiveService(uow).receive_info(user))


@router.post("/shifts/{shift_id}/receive", response_model=Envelope[dict],
             summary="UC-02 · Chạy bàn xác nhận nhận ca & bật định tuyến thông báo khu vực")
def receive_shift(shift_id: int, user: CurrentUser = Depends(require_roles(RoleId.WAITER)),
                  uow: UnitOfWork = Depends(get_uow)):
    return ok(ShiftReceiveService(uow).receive(shift_id, user))


# ================================================================ Giai đoạn 10 — UC-03 Giao ca · đóng ca BM-06 · duyệt ca
@router.post("/shifts/{shift_id}/handover-notes", response_model=Envelope[dict], status_code=201,
             summary="UC-03 · Chạy bàn giao ca khu vực (món chờ, ghi chú) — tắt định tuyến thông báo khu")
def handover(shift_id: int, body: HandoverIn, user: CurrentUser = Depends(require_roles(RoleId.WAITER)),
             uow: UnitOfWork = Depends(get_uow)):
    return ok(ShiftClosingService(uow).handover(shift_id, body.area_id, body.pending_items_summary, body.special_notes, user))


@router.get("/shifts/current/closing-preview", response_model=Envelope[dict],
            summary="UC-03 · Số liệu ca hiện tại cho màn hình Đóng ca (doanh thu theo phương thức, cọc, bàn chưa trả)")
def closing_current(user: CurrentUser = Depends(require_roles(RoleId.CASHIER, RoleId.MANAGER)), uow: UnitOfWork = Depends(get_uow)):
    from app.domain.repositories import ShiftRepository
    from app.infra.clock import clock

    sh = ShiftRepository(uow.session).current(clock.now())
    return ok({"shift": None} if sh is None else ShiftClosingService(uow).preview(sh.shift_id))


@router.get("/shifts/{shift_id}/closing-preview", response_model=Envelope[dict], summary="UC-03 · Số liệu đóng ca của 1 ca")
def closing_preview(shift_id: int, _: CurrentUser = Depends(require_roles(RoleId.CASHIER, RoleId.MANAGER)),
                    uow: UnitOfWork = Depends(get_uow)):
    return ok(ShiftClosingService(uow).preview(shift_id))


@router.post("/shifts/{shift_id}/close-bm06", response_model=Envelope[dict],
             summary="UC-03 · Thu ngân đóng ca: đếm két, lệch phải ghi lý do ≥ 10 ký tự, in BM-06, ca → chờ duyệt")
def close_shift(shift_id: int, body: CloseShiftIn, user: CurrentUser = Depends(require_roles(RoleId.CASHIER)),
                uow: UnitOfWork = Depends(get_uow)):
    return ok(ShiftClosingService(uow).close(shift_id, body.opening_cash, body.actual_cash_counted, body.variance_reason, user))


@router.get("/shifts/pending-approval", response_model=Envelope[list[dict]], summary="UC-03 · Ca chờ Quản lý duyệt chốt")
def pending_shifts(_: CurrentUser = Depends(require_roles(RoleId.MANAGER)), uow: UnitOfWork = Depends(get_uow)):
    return ok(ShiftClosingService(uow).pending())


@router.patch("/shifts/{shift_id}/approve", response_model=Envelope[dict],
              summary="UC-03 · Quản lý duyệt chốt ca (CLOSED, nhật ký SHIFT_CLOSED, thu hồi phiên) hoặc trả lại (OPEN)")
def decide_shift(shift_id: int, body: ShiftDecisionIn, user: CurrentUser = Depends(require_roles(RoleId.MANAGER)),
                 uow: UnitOfWork = Depends(get_uow)):
    return ok(ShiftClosingService(uow).decide(shift_id, body.decision == "APPROVE", body.reason, user))

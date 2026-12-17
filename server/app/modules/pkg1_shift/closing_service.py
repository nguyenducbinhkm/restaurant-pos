"""UC-03 — Giao ca khu vực, đóng ca Thu ngân (BM-06) & Quản lý duyệt chốt ca (Giai đoạn 10).

Luật chính:
* Doanh thu ca = giao dịch thanh toán SUCCESS gắn `shift_id` của ca (ca nào thu tiền thì ca đó ghi nhận — bàn mở ở ca 1
  trả ở ca 2 chỉ tính 1 lần ở ca 2).
* Tiền mặt lý thuyết = quỹ đầu ca + tiền mặt thu + cọc tiền mặt (ròng: nhận − hoàn) trong ca; lệch két khác 0 bắt buộc
  lý do ≥ 10 ký tự (CHECK trong CSDL + kiểm tra ở service ⇒ 409).
* Đóng ca ⇒ ca chờ duyệt (PENDING_APPROVAL); Quản lý duyệt ⇒ CLOSED, ghi nhật ký `SHIFT_CLOSED`, thu hồi mọi phiên
  đăng nhập của ca, phát `shift.closed`; trả lại ⇒ ca mở lại để Thu ngân kiểm & đóng lại.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import func, select

from app.db import UnitOfWork
from app.domain import state_guards as sg
from app.domain.enums import (
    AuditAction,
    DepositMethod,
    DepositStatus,
    HandoverStatus,
    InvoiceStatus,
    PaymentMethod,
    PaymentStatus,
    PrintStatus,
    ShiftStatus,
    TableOrderStatus,
)
from app.domain.models import (
    DepositPayment,
    Employee,
    HandoverNote,
    Invoice,
    PaymentTransaction,
    Shift,
    ShiftAssignment,
    ShiftClosingReport,
    TableOrder,
)
from app.domain.repositories import UserSessionRepository
from app.infra.audit import AuditLogService
from app.infra.clock import clock, iso
from app.infra.errors import BadRequestError, ConflictError, NotFoundError
from app.infra.security import CurrentUser
from app.infra.subsystems import registry
from app.infra.subsystems.printing.interface import ClosingReportDTO
from app.infra.subsystems.realtime.events import ROOM_ALL, ROOM_MANAGER, Ev, RealtimeEvent
from app.modules.pkg3_order_kds.service import order_tables, tables_label

SS = ShiftStatus


def _m(v: Any) -> int:
    return int(v or 0)


def _vnd(v: int) -> str:
    return f"{v:+,}".replace(",", ".")


class ShiftClosingService:
    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow
        self.s = uow.session

    def _shift(self, shift_id: int, *, lock: bool = False) -> Shift:
        stmt = select(Shift).where(Shift.shift_id == shift_id)
        sh = self.s.scalar(stmt.with_for_update() if lock else stmt)
        if sh is None:
            raise NotFoundError("Không tìm thấy ca làm việc.")
        return sh

    # ================================================================ giao ca khu vực (Chạy bàn)
    def handover(self, shift_id: int, area_id: int, pending: str | None, notes: str | None, user: CurrentUser) -> dict[str, Any]:
        self._shift(shift_id)
        a = self.s.scalar(select(ShiftAssignment).where(
            ShiftAssignment.shift_id == shift_id, ShiftAssignment.area_id == area_id,
            ShiftAssignment.employee_id == user.employee_id, ShiftAssignment.is_active.is_(True)))
        if a is None:
            raise ConflictError("Bạn không được phân khu này trong ca.", code="ERR_NO_ASSIGNMENT")
        n = HandoverNote(shift_id=shift_id, area_id=area_id, from_employee_id=user.employee_id,
                         pending_items_summary=(pending or "").strip() or None, special_notes=(notes or "").strip() or None)
        self.s.add(n)
        a.handover_status = HandoverStatus.HANDED_OVER
        a.notification_routing_active = False
        self.s.flush()
        self.s.refresh(n)
        self.uow.commit()
        return {"handover_id": n.handover_id, "area_id": area_id, "created_at": iso(n.created_at),
                "handover_status": HandoverStatus.HANDED_OVER.value}

    # ================================================================ tổng hợp ca (Thu ngân)
    def preview(self, shift_id: int) -> dict[str, Any]:
        sh = self._shift(shift_id)
        self.s.refresh(sh)                   # trạng thái vừa đổi bằng UPDATE có điều kiện
        ok_txn = (PaymentTransaction.shift_id == shift_id, PaymentTransaction.status == PaymentStatus.SUCCESS)
        by_method = dict(self.s.execute(
            select(PaymentTransaction.method, func.coalesce(func.sum(PaymentTransaction.amount), 0))
            .where(*ok_txn).group_by(PaymentTransaction.method)).all())
        invoice_count = self.s.scalar(select(func.count(func.distinct(PaymentTransaction.invoice_id))).where(*ok_txn)) or 0
        deposit_applied = self.s.scalar(
            select(func.coalesce(func.sum(Invoice.deposit_deducted), 0))
            .where(Invoice.status == InvoiceStatus.PAID, Invoice.invoice_id.in_(
                select(PaymentTransaction.invoice_id).where(*ok_txn)))) or 0
        cash_in = self.s.scalar(select(func.coalesce(func.sum(DepositPayment.amount), 0)).where(
            DepositPayment.shift_id == shift_id, DepositPayment.method == DepositMethod.CASH)) or 0
        cash_refund = self.s.scalar(select(func.coalesce(func.sum(DepositPayment.amount), 0)).where(
            DepositPayment.status == DepositStatus.REFUNDED, DepositPayment.method == DepositMethod.CASH,
            DepositPayment.refunded_at >= sh.start_time, DepositPayment.refunded_at < sh.end_time)) or 0
        open_orders = list(self.s.scalars(select(TableOrder).where(
            TableOrder.status.in_([TableOrderStatus.OPEN, TableOrderStatus.WAITING_PAYMENT]))))
        tables = order_tables(self.s, [o.order_id for o in open_orders])
        report = self.s.scalar(select(ShiftClosingReport).where(ShiftClosingReport.shift_id == shift_id))
        return {
            "shift": {"shift_id": sh.shift_id, "shift_name": sh.shift_name, "shift_date": sh.shift_date.isoformat(),
                      "start_time": iso(sh.start_time), "end_time": iso(sh.end_time), "status": sh.status.value,
                      "reject_reason": sh.reject_reason},
            "invoice_count": int(invoice_count),
            "cash_revenue": _m(by_method.get(PaymentMethod.CASH)), "vietqr_revenue": _m(by_method.get(PaymentMethod.VIETQR)),
            "card_revenue": _m(by_method.get(PaymentMethod.CARD)),
            "deposit_paid_revenue": _m(by_method.get(PaymentMethod.DEPOSIT)),
            "deposit_applied_total": _m(deposit_applied), "deposit_cash_net": _m(cash_in) - _m(cash_refund),
            "unpaid_tables": [tables_label(tables[o.order_id]) for o in open_orders],
            "report": None if not report else self._report_dict(report),
        }

    def _report_dict(self, r: ShiftClosingReport) -> dict[str, Any]:
        self.s.refresh(r)
        name = self.s.scalar(select(Employee.full_name).where(Employee.employee_id == r.cashier_id))
        expected = _m(r.opening_cash) + _m(r.cash_revenue) + _m(r.deposit_cash_net)
        return {"report_id": r.report_id, "cashier": name, "opening_cash": _m(r.opening_cash),
                "cash_revenue": _m(r.cash_revenue), "vietqr_revenue": _m(r.vietqr_revenue), "card_revenue": _m(r.card_revenue),
                "deposit_applied_total": _m(r.deposit_applied_total), "deposit_cash_net": _m(r.deposit_cash_net),
                "expected_cash": expected, "actual_cash_counted": _m(r.actual_cash_counted),
                "cash_variance": int(r.cash_variance or 0), "variance_reason": r.variance_reason,
                "unpaid_table_summary": r.unpaid_table_summary, "print_status": r.print_status.value,
                "created_at": iso(r.created_at)}

    def close(self, shift_id: int, opening_cash: int, counted: int, reason: str | None, user: CurrentUser) -> dict[str, Any]:
        sh = self._shift(shift_id, lock=True)
        if sh.status != SS.OPEN:
            raise ConflictError("Ca đã đóng hoặc đang chờ Quản lý duyệt.", code="ERR_SHIFT_NOT_OPEN")
        p = self.preview(shift_id)
        expected = opening_cash + p["cash_revenue"] + p["deposit_cash_net"]
        variance = counted - expected
        reason = (reason or "").strip() or None
        if variance != 0 and len(reason or "") < 10:
            raise ConflictError(f"Két lệch {_vnd(variance)}đ — cần ghi lý do (ít nhất 10 ký tự).",
                                code="ERR_VARIANCE_REASON_REQUIRED",
                                details={"cash_variance": variance, "expected_cash": expected})
        values = dict(cashier_id=user.employee_id, opened_at=sh.start_time, opening_cash=opening_cash,
                      cash_revenue=p["cash_revenue"], vietqr_revenue=p["vietqr_revenue"], card_revenue=p["card_revenue"],
                      deposit_applied_total=p["deposit_applied_total"], deposit_cash_net=p["deposit_cash_net"],
                      actual_cash_counted=counted, variance_reason=reason,
                      unpaid_table_summary=", ".join(p["unpaid_tables"])[:500] or None,
                      print_status=PrintStatus.NOT_PRINTED)
        r = self.s.scalar(select(ShiftClosingReport).where(ShiftClosingReport.shift_id == shift_id))
        if r is None:                       # lần đóng đầu — hoặc đóng lại sau khi Quản lý trả lại (cập nhật biên bản)
            r = ShiftClosingReport(shift_id=shift_id, **values)
            self.s.add(r)
        else:
            for k, v in values.items():
                setattr(r, k, v)
        self.s.flush()
        sg.guarded_update(self.s, Shift, shift_id, sg.SHIFT, [SS.OPEN], SS.PENDING_APPROVAL, values={"reject_reason": None})
        self.uow.publish(RealtimeEvent(Ev.SHIFT_CLOSED, (ROOM_MANAGER,), {
            "shift_id": shift_id, "shift_name": sh.shift_name, "status": SS.PENDING_APPROVAL.value,
            "cash_variance": variance, "cashier": user.full_name,
            "message": f"{user.full_name} đã đóng {sh.shift_name} — chờ duyệt (lệch két {_vnd(variance)}đ)"}))
        dto = ClosingReportDTO(
            shift_name=sh.shift_name, shift_date=sh.shift_date.strftime("%d/%m/%Y"), cashier_name=user.full_name,
            invoice_count=p["invoice_count"], opening_cash=Decimal(opening_cash), cash_revenue=Decimal(p["cash_revenue"]),
            vietqr_revenue=Decimal(p["vietqr_revenue"]), card_revenue=Decimal(p["card_revenue"]),
            deposit_applied_total=Decimal(p["deposit_applied_total"]), deposit_cash_net=Decimal(p["deposit_cash_net"]),
            actual_cash_counted=Decimal(counted), cash_variance=Decimal(variance), printed_at=clock.now(),
            variance_reason=reason, unpaid_tables=p["unpaid_tables"])
        report_id = r.report_id
        self.uow.after_commit(lambda: _print_bm06(report_id, dto))
        self.uow.commit()
        return self.preview(shift_id)

    # ================================================================ duyệt ca (Quản lý)
    def pending(self) -> list[dict[str, Any]]:
        rows = self.s.scalars(select(Shift).where(Shift.status == SS.PENDING_APPROVAL).order_by(Shift.start_time)).all()
        return [self.preview(sh.shift_id) for sh in rows]

    def decide(self, shift_id: int, approve: bool, reason: str | None, user: CurrentUser) -> dict[str, Any]:
        sh = self._shift(shift_id, lock=True)
        if sh.status != SS.PENDING_APPROVAL:
            raise ConflictError("Ca không ở trạng thái chờ duyệt.", code="ERR_SHIFT_NOT_PENDING")
        now = clock.now()
        if not approve:
            if len((reason or "").strip()) < 5:
                raise BadRequestError("Ghi lý do trả lại để Thu ngân kiểm lại.", code="ERR_VALIDATION")
            sg.guarded_update(self.s, Shift, shift_id, sg.SHIFT, [SS.PENDING_APPROVAL], SS.OPEN,
                              values={"reject_reason": reason.strip()[:255]})
            self.uow.commit()
            return self.preview(shift_id)
        report = self.s.scalar(select(ShiftClosingReport).where(ShiftClosingReport.shift_id == shift_id))
        sg.guarded_update(self.s, Shift, shift_id, sg.SHIFT, [SS.PENDING_APPROVAL], SS.CLOSED,
                          values={"approved_by": user.employee_id, "approved_at": now})
        AuditLogService.write_immutable(
            self.s, AuditAction.SHIFT_CLOSED, target_entity="shifts", target_id=shift_id,
            actor_id=report.cashier_id if report else user.employee_id, approver_id=user.employee_id,
            before={"status": "PENDING_APPROVAL"},
            after={"status": "CLOSED", **({"cash_variance": int(report.cash_variance or 0)} if report else {})},
            reason=reason or (report.variance_reason if report else None))
        revoked = UserSessionRepository(self.s).revoke_all_by_shift(shift_id, "Ca đã chốt", now, except_employee_id=user.employee_id)
        self.uow.publish(RealtimeEvent(Ev.SHIFT_CLOSED, (ROOM_ALL,), {
            "shift_id": shift_id, "shift_name": sh.shift_name, "status": SS.CLOSED.value, "revoked_sessions": revoked}))
        self.uow.commit()
        return self.preview(shift_id)


def _print_bm06(report_id: int, dto: ClosingReportDTO) -> None:
    """Chạy sau commit: in BM-06; lỗi máy in chỉ đánh dấu PRINT_FAILED."""
    from app import db as dbmod

    res = registry.get_printer().print_closing_report(dto)
    session = dbmod.SessionLocal()
    try:
        r = session.get(ShiftClosingReport, report_id)
        if r is not None:
            r.print_status = PrintStatus.PRINTED if res.success else PrintStatus.PRINT_FAILED
            session.commit()
    except Exception:  # noqa: BLE001 — không để lỗi in làm hỏng luồng đóng ca
        session.rollback()
    finally:
        session.close()

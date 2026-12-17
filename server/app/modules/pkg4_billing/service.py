"""PKG-4 Service — Giai đoạn 7.

UC-14 Kiểm đồ & yêu cầu thanh toán (PaymentRequestController)
UC-15 Thanh toán hóa đơn (PaymentController — Strategy Tiền mặt / VietQR / Thẻ)
UC-07 Giải phóng & nghiệm thu bàn (TableReleaseController)

Luật chính: hóa đơn tính theo giá đã chốt lúc gọi món (Snapshot Price); VAT lấy từ `system_configs`; chốt tiền là
1 giao dịch ACID (giao dịch SUCCESS + hóa đơn PAID + phiên PAID + trừ cọc đúng 1 lần) — chống trùng bằng
X-Idempotency-Key (NFR-REL-02) và UPDATE có điều kiện + version; in hóa đơn & phát sự kiện chỉ chạy SAU commit, lỗi
máy in không làm hủy giao dịch tiền (NFR-REL-05). Bàn chỉ được giải phóng khi phiên đã PAID (409 ERR_INVOICE_NOT_PAID).
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from decimal import Decimal
from typing import Any

import structlog
from sqlalchemy import delete, func, select

from app import db as dbmod
from app.config import get_settings
from app.db import UnitOfWork
from app.domain import state_guards as sg
from app.domain.enums import (
    AdjustmentAction,
    AuditAction,
    DepositStatus,
    DiningTableStatus,
    DiscountType,
    InvoiceStatus,
    InvoiceType,
    NotificationType,
    OrderItemStatus,
    PaymentMethod,
    PaymentStatus,
    PrintStatus,
    TableOrderStatus,
)
from app.domain.models import (
    DepositPayment,
    DiningTable,
    Employee,
    Invoice,
    InvoiceLine,
    InvoiceOrder,
    MenuItem,
    Notification,
    OrderAdjustmentLog,
    OrderItem,
    OrderTicket,
    PaymentTransaction,
    Promotion,
    TableOrder,
    TableOrderTable,
)
from app.domain.repositories import (
    ShiftAssignmentRepository,
    ShiftRepository,
    SystemConfigRepository,
    TableOrderRepository,
)
from app.infra.audit import AuditLogService
from app.infra.clock import clock, iso
from app.infra.errors import BadRequestError, ConflictError, NotFoundError, ServiceUnavailableError, UnauthorizedError
from app.infra.idempotency import IdempotencyGuard
from app.infra.security import CurrentUser
from app.infra.subsystems import registry
from app.infra.subsystems.payment_gateway.interface import TxnStatus
from app.infra.subsystems.payment_gateway.vietqr import build_vietqr_payload
from app.infra.subsystems.printing.interface import BillDTO
from app.infra.subsystems.realtime.events import (
    ROOM_CASHIER,
    ROOM_MANAGER,
    ROOM_TABLE_MAP,
    Ev,
    RealtimeEvent,
    room_area,
)
from app.modules.pkg2_table.service import table_event
from app.modules.pkg3_order_kds.service import order_tables, tables_label
from app.modules.pkg4_billing.schemas import MergeSplitIn, PayIn, RequestPaymentIn, SplitLineIn

log = structlog.get_logger("billing")
OI = OrderItemStatus
T = DiningTableStatus
TO = TableOrderStatus
NOT_BILLED = (OI.DA_HUY, OI.TAM_HET)
KITCHEN_PENDING = (OI.CHO_CHE_BIEN, OI.DANG_CHUAN_BI)
METHOD_VI = {"CASH": "Tiền mặt", "VIETQR": "VietQR", "CARD": "Thẻ", "DEPOSIT": "Tiền cọc"}


def _money(v: Decimal | int | None) -> int:
    return int(v or 0)


class BillingService:
    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow
        self.s = uow.session
        self.orders = TableOrderRepository(self.s)

    # ================================================================ UC-14: kiểm đồ & yêu cầu thanh toán
    def request_payment(self, order_id: int, data: RequestPaymentIn, user: CurrentUser) -> dict[str, Any]:
        o = self.orders.get_or_404(order_id)
        if o.status != TO.OPEN:
            raise ConflictError("Bàn này đã gửi yêu cầu thanh toán hoặc đã thanh toán.", code="ERR_ORDER_NOT_OPEN",
                                details={"status": o.status.value})
        now = clock.now()
        items = self._order_items(order_id)
        by_id = {i.order_item_id: (i, name, sealed) for i, name, sealed in items}

        for oid in dict.fromkeys(data.cancel_item_ids):
            if oid not in by_id:
                raise NotFoundError("Món không thuộc bàn này.", details={"order_item_id": oid})
            i, _, _ = by_id[oid]
            sg.guarded_update(self.s, OrderItem, oid, sg.ORDER_ITEM, [OI.CHO_CHE_BIEN], OI.DA_HUY,
                              values={"cancelled_at": now}, code="ERR_ITEM_ALREADY_PREPARING",
                              message="Có món bếp đã bắt đầu làm nên không hủy được.")
            self.s.add(OrderAdjustmentLog(order_id=order_id, order_item_id=oid, action_type=AdjustmentAction.CANCEL_ITEM,
                                          quantity=i.quantity, performed_by=user.employee_id,
                                          reason="Khách không lấy nữa khi tính tiền"))
            self.s.refresh(i)

        for r in data.returns:
            if r.order_item_id not in by_id:
                raise NotFoundError("Món không thuộc bàn này.", details={"order_item_id": r.order_item_id})
            i, name, sealed = by_id[r.order_item_id]
            if not sealed:
                raise BadRequestError(f"{name} không phải đồ đóng chai/lon nên không trả lại được.",
                                      code="ERR_ITEM_NOT_RETURNABLE")
            if i.item_status != OI.DA_PHUC_VU or i.returned_sealed_qty + r.quantity > i.quantity:
                raise BadRequestError(f"Số lượng trả lại của {name} vượt quá số đã mang ra.",
                                      code="ERR_RETURN_QTY_INVALID",
                                      details={"order_item_id": i.order_item_id, "max": i.quantity - i.returned_sealed_qty})
            i.returned_sealed_qty += r.quantity
            i.version += 1
            self.s.add(OrderAdjustmentLog(order_id=order_id, order_item_id=i.order_item_id,
                                          action_type=AdjustmentAction.RETURN_SEALED, quantity=r.quantity,
                                          performed_by=user.employee_id, reason="Trả lại nguyên nắp khi kiểm đồ"))

        self.s.flush()
        pending = [{"order_item_id": i.order_item_id, "name": name, "item_status": i.item_status.value}
                   for i, name, _ in items if i.item_status in KITCHEN_PENDING]
        if pending:
            raise ConflictError("Còn món bếp chưa làm xong — hủy món chưa ra hoặc chờ bếp làm xong.",
                                code="ERR_ORDER_HAS_PENDING_ITEMS", details={"items": pending})
        self._to_waiting_payment(o, now)
        self.uow.commit()
        return {"order_id": order_id, "status": TO.WAITING_PAYMENT.value, "items_total": self._items_total(order_id)}

    def _to_waiting_payment(self, o: TableOrder, now) -> None:
        sg.guarded_update(self.s, TableOrder, o.order_id, sg.TABLE_ORDER, [TO.OPEN], TO.WAITING_PAYMENT,
                          values={"waiting_payment_at": now}, code="ERR_ORDER_NOT_OPEN",
                          message="Bàn này vừa được người khác cập nhật.")
        tables = order_tables(self.s, [o.order_id])[o.order_id]
        for t in tables:
            dt = self.s.get(DiningTable, t["table_id"])
            if dt.status == T.CO_KHACH:
                sg.guarded_update(self.s, DiningTable, dt.table_id, sg.DINING_TABLE, [T.CO_KHACH], T.CHO_THANH_TOAN)
                self.s.refresh(dt)
                self.uow.publish(table_event(dt, T.CO_KHACH))
        label = tables_label(tables)
        self.uow.publish(RealtimeEvent(Ev.TABLE_WAITING_PAYMENT, (ROOM_CASHIER, ROOM_MANAGER), {
            "order_id": o.order_id, "table_number": label, "items_total": self._items_total(o.order_id)}))

    # ================================================================ hàng đợi Thu ngân (S04a cột trái)
    def cashier_queue(self) -> dict[str, Any]:
        now = clock.now()
        active = self.s.scalars(select(TableOrder).where(TableOrder.status.in_([TO.OPEN, TO.WAITING_PAYMENT]))).all()
        recent_paid = self.s.scalars(select(TableOrder).where(
            TableOrder.status == TO.PAID, TableOrder.paid_at >= now.replace(hour=0, minute=0, second=0))
            .order_by(TableOrder.paid_at.desc()).limit(20)).all()
        ids = [o.order_id for o in [*active, *recent_paid]]
        tables = order_tables(self.s, ids)
        totals = self.orders.totals(ids)
        invoices = dict(self.s.execute(
            select(InvoiceOrder.order_id, Invoice.invoice_id).join(Invoice)
            .where(InvoiceOrder.order_id.in_(ids or [0]), Invoice.status != InvoiceStatus.CANCELLED)).all())

        def row(o: TableOrder) -> dict[str, Any]:
            tot = totals.get(o.order_id, {})
            return {"order_id": o.order_id, "order_code": o.order_code, "status": o.status.value,
                    "table_number": tables_label(tables[o.order_id]), "tables": tables[o.order_id],
                    "guest_count": o.guest_count, "opened_at": iso(o.opened_at),
                    "waiting_since": iso(o.waiting_payment_at), "paid_at": iso(o.paid_at),
                    "items_total": tot.get("items_total", 0), "pending_item_lines": tot.get("pending_item_lines", 0),
                    "has_deposit": tot.get("deposit_amount") is not None, "invoice_id": invoices.get(o.order_id)}

        waiting = sorted((o for o in active if o.status == TO.WAITING_PAYMENT), key=lambda o: o.waiting_payment_at or now)
        dining = sorted((o for o in active if o.status == TO.OPEN), key=lambda o: o.opened_at)
        return {"waiting": [row(o) for o in waiting], "dining": [row(o) for o in dining],
                "paid": [row(o) for o in recent_paid], "server_time": iso(now)}

    # ================================================================ hóa đơn tạm tính
    def open_invoice(self, order_id: int, user: CurrentUser) -> dict[str, Any]:
        """Lấy (hoặc tạo) hóa đơn PROFORMA của phiên và tính lại theo món hiện tại.
        Phiên đã tách hóa đơn ⇒ trả hóa đơn con đầu tiên chưa trả (kèm danh sách hóa đơn con)."""
        o = self.orders.get_or_404(order_id)
        active = list(self.s.scalars(select(Invoice).join(InvoiceOrder).where(
            InvoiceOrder.order_id == order_id, Invoice.status != InvoiceStatus.CANCELLED).order_by(Invoice.invoice_id)))
        inv = next((i for i in active if i.status == InvoiceStatus.PROFORMA), active[0] if active else None)
        if inv is None:
            if o.status == TO.PAID:
                raise ConflictError("Phiên đã thanh toán.", code="ERR_INVOICE_ALREADY_PAID")
            inv = self._new_invoice([order_id], user, InvoiceType.SINGLE, o.shift_id)
        if inv.status == InvoiceStatus.PROFORMA and not self._pending_txn(inv.invoice_id):
            self._recalc(inv)
        self.uow.commit()
        return self.invoice_detail(inv.invoice_id)

    def _new_invoice(self, order_ids: list[int], user: CurrentUser, itype: InvoiceType, fallback_shift: int,
                     parent_id: int | None = None) -> Invoice:
        now = clock.now()
        shift = ShiftRepository(self.s).current(now)
        cfg = SystemConfigRepository(self.s).active()
        inv = Invoice(invoice_number=self._next_number(now), shift_id=shift.shift_id if shift else fallback_shift,
                      cashier_id=user.employee_id, vat_rate=cfg.vat_rate, subtotal=0, discount_amount=0,
                      deposit_deducted=0, invoice_type=itype, parent_invoice_id=parent_id)
        self.s.add(inv)
        self.s.flush()
        for oid in order_ids:
            self.s.add(InvoiceOrder(invoice_id=inv.invoice_id, order_id=oid))
        self.s.flush()
        return inv

    def _recalc(self, inv: Invoice) -> None:
        """Hóa đơn con (đã tách) giữ nguyên dòng đã chia — chỉ tính lại khuyến mãi & VAT; hóa đơn khác dựng lại từ món."""
        if inv.invoice_type != InvoiceType.SPLIT_CHILD:
            self._rebuild(inv)
            return
        subtotal = sum(ln.quantity * _money(ln.unit_price) - _money(ln.line_discount) for ln in inv.lines)
        inv.subtotal = subtotal
        inv.discount_amount = self._discount(inv.promotion_id, subtotal)
        inv.version += 1
        self.s.flush()
        self.s.refresh(inv)

    def _next_number(self, now) -> str:
        prefix = f"HD{now:%y%m%d}-"
        n = self.s.scalar(select(func.count()).select_from(Invoice).where(Invoice.invoice_number.like(prefix + "%"))) or 0
        return f"{prefix}{n + 1:04d}"

    def _order_ids(self, invoice_id: int) -> list[int]:
        return list(self.s.scalars(select(InvoiceOrder.order_id).where(InvoiceOrder.invoice_id == invoice_id)))

    def _order_items(self, order_id: int):
        return self.s.execute(
            select(OrderItem, MenuItem.name, MenuItem.is_sealed_packaged)
            .join(MenuItem, MenuItem.menu_item_id == OrderItem.menu_item_id)
            .join(OrderTicket, OrderTicket.ticket_id == OrderItem.ticket_id)
            .where(OrderTicket.order_id == order_id).order_by(OrderItem.order_item_id)).all()

    def _items_total(self, order_id: int) -> int:
        return self.orders.totals([order_id]).get(order_id, {}).get("items_total", 0)

    def _deposit_for(self, order_ids: Iterable[int]) -> DepositPayment | None:
        res_ids = [r for r in self.s.scalars(select(TableOrder.reservation_id).where(
            TableOrder.order_id.in_(list(order_ids)))) if r]
        if not res_ids:
            return None
        return self.s.scalar(select(DepositPayment).where(DepositPayment.reservation_id.in_(res_ids),
                                                          DepositPayment.status == DepositStatus.HELD))

    def _rebuild(self, inv: Invoice) -> None:
        order_ids = self._order_ids(inv.invoice_id)
        tables = order_tables(self.s, order_ids)
        self.s.execute(delete(InvoiceLine).where(InvoiceLine.invoice_id == inv.invoice_id))
        subtotal = 0
        for oid in order_ids:
            label = tables_label(tables[oid])[:10]
            for i, name, _ in self._order_items(oid):
                qty = i.quantity - i.returned_sealed_qty
                if i.item_status in NOT_BILLED or qty <= 0:
                    continue
                price = 0 if i.is_complimentary else _money(i.locked_unit_price)
                disc = min(_money(i.item_discount), qty * price)
                self.s.add(InvoiceLine(invoice_id=inv.invoice_id, order_item_id=i.order_item_id, table_number=label,
                                       item_name=name[:100], quantity=qty, unit_price=price, line_discount=disc))
                subtotal += qty * price - disc
        inv.subtotal = subtotal
        inv.discount_amount = self._discount(inv.promotion_id, subtotal)
        inv.vat_rate = SystemConfigRepository(self.s).active().vat_rate
        dep = self._deposit_for(order_ids)
        inv.deposit_deducted = _money(dep.amount) if dep else 0
        inv.version += 1
        self.s.flush()
        self.s.refresh(inv)

    def _discount(self, promotion_id: int | None, subtotal: int) -> int:
        if not promotion_id:
            return 0
        p = self.s.get(Promotion, promotion_id)
        if p is None:
            return 0
        if p.discount_type == DiscountType.PERCENT:
            return min(subtotal, round(subtotal * float(p.discount_value) / 100))
        return min(subtotal, _money(p.discount_value))

    def set_promotion(self, invoice_id: int, promotion_id: int | None) -> dict[str, Any]:
        inv = self._proforma(invoice_id)
        if promotion_id is not None:
            p = self.s.get(Promotion, promotion_id)
            now = clock.now()
            if p is None or not p.is_active or not (p.valid_from <= now <= p.valid_to):
                raise BadRequestError("Khuyến mãi không tồn tại hoặc đã hết hạn.", code="ERR_PROMOTION_INVALID")
        inv.promotion_id = promotion_id
        self._recalc(inv)
        self.uow.commit()
        return self.invoice_detail(invoice_id)

    def _proforma(self, invoice_id: int) -> Invoice:
        inv = self.s.get(Invoice, invoice_id)
        if inv is None:
            raise NotFoundError("Không tìm thấy hóa đơn.")
        if inv.status == InvoiceStatus.PAID:
            raise ConflictError("Hóa đơn đã thanh toán.", code="ERR_INVOICE_ALREADY_PAID")
        if inv.status != InvoiceStatus.PROFORMA:
            raise ConflictError("Hóa đơn đã bị hủy.", code="ERR_INVOICE_CANCELLED")
        if self._pending_txn(invoice_id):
            raise ConflictError("Đang chờ khách chuyển khoản — hủy mã QR trước khi sửa hóa đơn.",
                                code="ERR_PAYMENT_IN_PROGRESS")
        return inv

    def _pending_txn(self, invoice_id: int) -> PaymentTransaction | None:
        return self.s.scalar(select(PaymentTransaction).where(PaymentTransaction.invoice_id == invoice_id,
                                                              PaymentTransaction.status == PaymentStatus.PENDING))

    def invoice_detail(self, invoice_id: int) -> dict[str, Any]:
        inv = self.s.get(Invoice, invoice_id)
        if inv is None:
            raise NotFoundError("Không tìm thấy hóa đơn.")
        self.s.refresh(inv)
        order_ids = self._order_ids(invoice_id)
        tables = order_tables(self.s, order_ids)
        orders = {o.order_id: o for o in self.s.scalars(select(TableOrder).where(TableOrder.order_id.in_(order_ids or [0])))}
        promo = self.s.get(Promotion, inv.promotion_id) if inv.promotion_id else None
        dep = self._deposit_for(order_ids) if inv.status == InvoiceStatus.PROFORMA else None
        pending = self._pending_txn(invoice_id)
        paid = self.s.scalar(select(PaymentTransaction).where(PaymentTransaction.invoice_id == invoice_id,
                                                              PaymentTransaction.status == PaymentStatus.SUCCESS))
        pending_items = sum(1 for oid in order_ids for i, _, _ in self._order_items(oid) if i.item_status in KITCHEN_PENDING)
        return {
            "invoice_id": inv.invoice_id, "invoice_number": inv.invoice_number, "status": inv.status.value,
            "invoice_type": inv.invoice_type.value, "order_ids": order_ids, "parent_invoice_id": inv.parent_invoice_id,
            "siblings": self._siblings(inv),
            "order_status": orders[order_ids[0]].status.value if order_ids else None,
            "table_number": " + ".join(tables_label(tables[o]) for o in order_ids),
            "guest_count": sum(o.guest_count for o in orders.values()),
            "lines": [{"line_id": ln.line_id, "order_item_id": ln.order_item_id, "table_number": ln.table_number,
                       "item_name": ln.item_name, "quantity": ln.quantity, "unit_price": _money(ln.unit_price),
                       "line_discount": _money(ln.line_discount), "line_total": _money(ln.line_total)}
                      for ln in inv.lines],
            "subtotal": _money(inv.subtotal), "promotion": None if not promo else {
                "promotion_id": promo.promotion_id, "promo_code": promo.promo_code, "name": promo.name},
            "discount_amount": _money(inv.discount_amount), "vat_rate": float(inv.vat_rate),
            "vat_amount": _money(inv.vat_amount), "deposit_deducted": _money(inv.deposit_deducted),
            "deposit_code": dep.reservation.reservation_code if dep else None,
            "amount_due": _money(inv.amount_due), "deposit_excess": _money(inv.deposit_excess),
            "pending_item_lines": pending_items,
            "print_status": inv.print_status.value, "print_count": inv.print_count, "paid_at": iso(inv.paid_at),
            "pending_payment": self._txn_dict(pending, self._qr_for(pending)) if pending else None,
            "payment": self._txn_dict(paid) if paid else None,
        }

    def _siblings(self, inv: Invoice) -> list[dict[str, Any]]:
        if inv.invoice_type != InvoiceType.SPLIT_CHILD:
            return []
        rows = self.s.scalars(select(Invoice).where(Invoice.parent_invoice_id == inv.parent_invoice_id,
                                                    Invoice.status != InvoiceStatus.CANCELLED).order_by(Invoice.invoice_id))
        return [{"invoice_id": r.invoice_id, "invoice_number": r.invoice_number, "status": r.status.value,
                 "amount_due": _money(r.amount_due)} for r in rows]

    def _txn_dict(self, t: PaymentTransaction, qr: str | None = None) -> dict[str, Any]:
        return {"transaction_id": t.transaction_id, "method": t.method.value, "status": t.status.value,
                "amount": _money(t.amount), "received_amount": _money(t.received_amount) if t.received_amount is not None else None,
                "change_amount": _money(t.change_amount) if t.change_amount is not None else None,
                "gateway_txn_ref": t.gateway_txn_ref, "card_last4": t.card_last4,
                "is_manual_verified": t.is_manual_verified, "created_at": iso(t.created_at), "paid_at": iso(t.paid_at),
                **({"qr_payload": qr} if qr else {})}

    # ================================================================ in tạm tính / in lại hóa đơn
    def print_invoice(self, invoice_id: int, user: CurrentUser) -> dict[str, Any]:
        inv = self.s.get(Invoice, invoice_id)
        if inv is None:
            raise NotFoundError("Không tìm thấy hóa đơn.")
        official = inv.status == InvoiceStatus.PAID
        if official and inv.print_count > 0:
            for oid in self._order_ids(invoice_id):
                self.s.add(OrderAdjustmentLog(order_id=oid, action_type=AdjustmentAction.REPRINT_INVOICE,
                                              performed_by=user.employee_id, reason=f"In lại {inv.invoice_number}"))
        if not official:
            for o in self.s.scalars(select(TableOrder).join(InvoiceOrder).where(InvoiceOrder.invoice_id == invoice_id)):
                o.is_temp_bill_printed = True
        dto = self._bill_dto(inv, user.full_name)
        printer = registry.get_printer()
        res = printer.print_official_invoice(dto) if official else printer.print_proforma_bill(dto)
        inv.print_status = PrintStatus.PRINTED if res.success else PrintStatus.PRINT_FAILED
        if res.success:
            inv.print_count += 1
        self.uow.commit()
        if not res.success:
            raise ServiceUnavailableError("Máy in chưa sẵn sàng (hết giấy / mất kết nối). Kiểm tra máy in rồi bấm In lại.",
                                          code="ERR_PRINTER_UNAVAILABLE")
        return {"invoice_id": invoice_id, "print_status": inv.print_status.value, "print_count": inv.print_count,
                "document": "BM-05" if official else "TAM-TINH"}

    def _bill_dto(self, inv: Invoice, cashier_name: str) -> BillDTO:
        self.s.refresh(inv)
        d = self.invoice_detail(inv.invoice_id)
        pay = d["payment"]
        return BillDTO(
            invoice_number=inv.invoice_number, table_numbers=[d["table_number"]], cashier_name=cashier_name,
            lines=[(ln["item_name"], ln["quantity"], Decimal(ln["unit_price"]), Decimal(ln["line_total"])) for ln in d["lines"]],
            subtotal=inv.subtotal, discount_amount=inv.discount_amount, vat_rate=inv.vat_rate, vat_amount=inv.vat_amount,
            deposit_deducted=inv.deposit_deducted, amount_due=inv.amount_due, printed_at=clock.now(),
            promotion_name=d["promotion"]["promo_code"] if d["promotion"] else None,
            payment_method=METHOD_VI.get(pay["method"]) if pay else None,
            received_amount=Decimal(pay["received_amount"]) if pay and pay["received_amount"] is not None else None,
            change_amount=Decimal(pay["change_amount"]) if pay and pay["change_amount"] is not None else None)

    # ================================================================ UC-15: thu tiền
    def pay(self, invoice_id: int, data: PayIn, key: str, user: CurrentUser) -> tuple[dict[str, Any], int]:
        existing = IdempotencyGuard.find_existing(self.s, PaymentTransaction, key)
        if existing is not None:                       # bấm lại / gửi lại ⇒ trả đúng kết quả cũ, không thu 2 lần
            return self._pay_result(existing), 200 if existing.status == PaymentStatus.SUCCESS else 202
        inv = self.s.get(Invoice, invoice_id)
        if inv is None:
            raise NotFoundError("Không tìm thấy hóa đơn.")
        if inv.status == InvoiceStatus.PAID:
            raise ConflictError("Hóa đơn này đã thanh toán.", code="ERR_INVOICE_ALREADY_PAID")
        pend = self._pending_txn(invoice_id)
        if pend is not None:
            if data.method == "VIETQR" and pend.method == PaymentMethod.VIETQR:
                return self._pay_result(pend), 202     # mã QR đang chờ ⇒ dùng lại
            self._expire(pend)
        order_ids = self._order_ids(invoice_id)
        self._recalc(inv)
        if any(i.item_status in KITCHEN_PENDING for oid in order_ids for i, _, _ in self._order_items(oid)):
            raise ConflictError("Còn món bếp chưa làm xong — Chạy bàn cần kiểm đồ trước khi thanh toán.",
                                code="ERR_ORDER_HAS_PENDING_ITEMS")
        now = clock.now()
        shift = ShiftRepository(self.s).current(now)
        due = _money(inv.amount_due)
        method = PaymentMethod(data.method) if due > 0 else PaymentMethod.DEPOSIT
        deposit = self._deposit_for(order_ids) if method == PaymentMethod.DEPOSIT else None
        if method == PaymentMethod.DEPOSIT:            # cọc trả đủ ⇒ ghi 1 giao dịch "Tiền cọc" bằng tổng hóa đơn
            due = _money(inv.subtotal) - _money(inv.discount_amount) + _money(inv.vat_amount)
            if deposit is None or due <= 0:
                raise BadRequestError("Hóa đơn không có số tiền cần thu.", code="ERR_NOTHING_TO_PAY")
        if method == PaymentMethod.CASH and (data.received_amount is None or data.received_amount < due):
            raise BadRequestError("Tiền khách đưa chưa đủ.", code="ERR_INSUFFICIENT_CASH",
                                  details={"amount_due": due, "received_amount": data.received_amount})
        txn = PaymentTransaction(invoice_id=invoice_id, shift_id=shift.shift_id if shift else inv.shift_id,
                                 cashier_id=user.employee_id, method=method, amount=due, idempotency_key=key,
                                 deposit_id=deposit.deposit_id if deposit else None,
                                 received_amount=data.received_amount if method == PaymentMethod.CASH else None,
                                 status=PaymentStatus.PENDING)
        txn, created = IdempotencyGuard.run(self.s, PaymentTransaction, key, lambda: self._add(txn))
        if not created:
            return self._pay_result(txn), 200 if txn.status == PaymentStatus.SUCCESS else 202
        gw = registry.get_payment_gateway()
        txn.gateway_txn_ref = f"RT{inv.invoice_id}T{txn.transaction_id}"
        if method == PaymentMethod.VIETQR:
            qr = gw.create_dynamic_qr(invoice_id, Decimal(due), txn.gateway_txn_ref)
            self.uow.commit()
            return self._pay_result(txn, qr.emvco_payload, iso(qr.expires_at)), 202
        if method == PaymentMethod.CARD:
            res = gw.send_to_card_terminal(invoice_id, Decimal(due), txn.gateway_txn_ref)
            if res.status != TxnStatus.SUCCESS:
                txn.status = PaymentStatus.FAILED
                self.uow.commit()
                raise ConflictError("Máy cà thẻ từ chối giao dịch.", code="ERR_CARD_DECLINED")
            txn.card_last4 = res.card_last4
        self._finalize(txn, user.full_name)
        self.uow.commit()
        return self._pay_result(txn), 200

    def _add(self, obj):
        self.s.add(obj)
        return obj

    def _expire(self, txn: PaymentTransaction) -> None:
        sg.guarded_update(self.s, PaymentTransaction, txn.transaction_id, sg.PAYMENT, [PaymentStatus.PENDING],
                          PaymentStatus.EXPIRED)
        self.s.refresh(txn)

    @staticmethod
    def _qr_for(txn: PaymentTransaction) -> str | None:
        """Chuỗi VietQR của giao dịch đang chờ (dựng lại từ số tiền + mã tham chiếu — QR động là tất định)."""
        if txn.method != PaymentMethod.VIETQR or txn.status != PaymentStatus.PENDING or not txn.gateway_txn_ref:
            return None
        s = get_settings()
        return build_vietqr_payload(bank_bin=s.vietqr_bank_bin, account_no=s.vietqr_account_no,
                                    amount=_money(txn.amount), description=txn.gateway_txn_ref)

    def _pay_result(self, txn: PaymentTransaction, qr: str | None = None, expires_at: str | None = None) -> dict[str, Any]:
        self.s.refresh(txn)
        qr = qr or self._qr_for(txn)
        return {"invoice_id": txn.invoice_id, "transaction": self._txn_dict(txn, qr), "qr_expires_at": expires_at,
                "invoice": self.invoice_detail(txn.invoice_id)}

    def _finalize(self, txn: PaymentTransaction, cashier_name: str, *, manual_ref: str | None = None) -> None:
        """1 giao dịch ACID: giao dịch SUCCESS, hóa đơn PAID, phiên PAID, trừ cọc đúng 1 lần, báo Chạy bàn giải phóng bàn."""
        now = clock.now()
        sg.guarded_update(self.s, PaymentTransaction, txn.transaction_id, sg.PAYMENT, [PaymentStatus.PENDING],
                          PaymentStatus.SUCCESS, values={"paid_at": now, **(
                              {"is_manual_verified": True, "manual_verify_ref": manual_ref} if manual_ref else {})},
                          code="ERR_PAYMENT_ALREADY_PROCESSED", message="Giao dịch đã được xử lý.")
        inv = self.s.get(Invoice, txn.invoice_id)
        sg.guarded_update(self.s, Invoice, inv.invoice_id, sg.INVOICE, [InvoiceStatus.PROFORMA], InvoiceStatus.PAID,
                          values={"paid_at": now}, code="ERR_INVOICE_ALREADY_PAID", message="Hóa đơn này đã thanh toán.")
        order_ids = self._order_ids(inv.invoice_id)
        closed: list[int] = []
        for o in self.s.scalars(select(TableOrder).where(TableOrder.order_id.in_(order_ids))):
            if o.status == TO.OPEN:            # thu ngân thu thẳng bàn chưa gửi yêu cầu ⇒ đi qua WAITING_PAYMENT
                self._to_waiting_payment(o, now)
            unpaid = self.s.scalar(select(func.count()).select_from(Invoice).join(InvoiceOrder).where(
                InvoiceOrder.order_id == o.order_id, Invoice.status == InvoiceStatus.PROFORMA)) or 0
            if unpaid:                         # hóa đơn đã tách: còn hóa đơn con chưa trả ⇒ bàn chưa xong
                continue
            sg.guarded_update(self.s, TableOrder, o.order_id, sg.TABLE_ORDER, [TO.WAITING_PAYMENT], TO.PAID,
                              values={"paid_at": now}, code="ERR_ORDER_NOT_WAITING_PAYMENT",
                              message="Bàn vừa gọi thêm món — mở lại hóa đơn để tính tiền món mới.")
            closed.append(o.order_id)
        if inv.deposit_deducted:
            dep = self._deposit_for(order_ids)
            if dep is not None:
                sg.guarded_update(self.s, DepositPayment, dep.deposit_id, sg.DEPOSIT, [DepositStatus.HELD],
                                  DepositStatus.APPLIED, values={"applied_order_id": order_ids[0], "applied_at": now})
                self.s.refresh(dep)
        self.s.refresh(txn)
        self.s.refresh(inv)
        tables = order_tables(self.s, closed)
        shift = ShiftRepository(self.s).current(now)
        for oid in closed:
            ts = tables[oid]
            if not ts:
                continue
            label = tables_label(ts)
            waiters = ShiftAssignmentRepository(self.s).routing_waiters_for_area(ts[0]["area_id"], shift.shift_id) if shift else []
            for w in waiters:
                self.s.add(Notification(recipient_employee_id=w, type=NotificationType.TABLE_READY_FOR_RELEASE,
                                        table_id=ts[0]["table_id"], message=f"Bàn {label} đã thanh toán — giải phóng bàn"))
            self.uow.publish(RealtimeEvent(Ev.TABLE_READY_FOR_RELEASE, (room_area(ts[0]["area_id"]), ROOM_TABLE_MAP), {
                "order_id": oid, "table_id": ts[0]["table_id"], "table_number": label}))
        self.uow.publish(RealtimeEvent(Ev.PAYMENT_VIETQR_CONFIRMED, (ROOM_CASHIER,), {
            "invoice_id": inv.invoice_id, "invoice_number": inv.invoice_number, "method": txn.method.value,
            "amount": _money(txn.amount), "gateway_txn_ref": txn.gateway_txn_ref}))
        inv_id = inv.invoice_id
        self.uow.after_commit(lambda: print_official_after_commit(inv_id, cashier_name))
        log.info("payment_success", invoice=inv.invoice_number, method=txn.method.value, amount=_money(txn.amount))

    # ------------------------------------------------------------ VietQR: webhook / kiểm tra lại / đối soát tay
    def _txn_by_ref(self, ref: str) -> PaymentTransaction:
        txn = self.s.scalar(select(PaymentTransaction).where(PaymentTransaction.gateway_txn_ref == ref))
        if txn is None:
            raise NotFoundError("Không tìm thấy giao dịch.", code="ERR_TXN_NOT_FOUND")
        return txn

    def _cashier_name(self, txn: PaymentTransaction) -> str:
        return self.s.scalar(select(Employee.full_name).where(Employee.employee_id == txn.cashier_id)) or ""

    def webhook(self, raw: bytes, signature: str | None) -> dict[str, Any]:
        import json
        gw = registry.get_payment_gateway()
        if not signature or not gw.verify_webhook_signature(raw, signature):
            raise UnauthorizedError("Chữ ký không hợp lệ.", code="ERR_INVALID_SIGNATURE")
        body = json.loads(raw)
        txn = self._txn_by_ref(str(body.get("gateway_txn_ref")))
        if txn.status == PaymentStatus.SUCCESS:
            return {"gateway_txn_ref": txn.gateway_txn_ref, "status": "SUCCESS", "duplicate": True}
        if body.get("status") != "SUCCESS":
            return {"gateway_txn_ref": txn.gateway_txn_ref, "status": txn.status.value}
        if int(body.get("amount", -1)) != _money(txn.amount):
            raise BadRequestError("Số tiền ngân hàng báo không khớp hóa đơn.", code="ERR_AMOUNT_MISMATCH")
        self._finalize(txn, self._cashier_name(txn))
        self.uow.commit()
        return {"gateway_txn_ref": txn.gateway_txn_ref, "status": "SUCCESS"}

    def requery(self, ref: str) -> dict[str, Any]:
        txn = self._txn_by_ref(ref)
        if txn.status == PaymentStatus.PENDING:
            try:
                res = registry.get_payment_gateway().query_transaction_status(ref)
            except ConnectionError as exc:
                raise ServiceUnavailableError("Chưa kết nối được ngân hàng — thử lại hoặc đối soát thủ công.",
                                              code="ERR_GATEWAY_UNAVAILABLE") from exc
            if res.status == TxnStatus.SUCCESS:
                self._finalize(txn, self._cashier_name(txn))
            elif res.status in (TxnStatus.EXPIRED, TxnStatus.FAILED):
                sg.guarded_update(self.s, PaymentTransaction, txn.transaction_id, sg.PAYMENT, [PaymentStatus.PENDING],
                                  PaymentStatus(res.status.value))
            self.uow.commit()
        return self._pay_result(txn)

    def manual_verify(self, ref: str, bank_ref: str, user: CurrentUser) -> dict[str, Any]:
        txn = self._txn_by_ref(ref)
        if txn.status != PaymentStatus.PENDING:
            raise ConflictError("Giao dịch không còn chờ xác nhận.", code="ERR_PAYMENT_ALREADY_PROCESSED")
        self._finalize(txn, user.full_name, manual_ref=bank_ref)
        self.uow.commit()
        return self._pay_result(txn)

    def cancel_pending(self, invoice_id: int) -> dict[str, Any]:
        pend = self._pending_txn(invoice_id)
        if pend:
            self._expire(pend)
            self.uow.commit()
        return self.invoice_detail(invoice_id)

    def simulate_paid(self, ref: str) -> dict[str, Any]:
        """Chỉ dùng khi chạy thử (cổng giả lập): khách 'đã chuyển khoản' ⇒ gọi đúng luồng webhook có chữ ký."""
        gw = registry.get_payment_gateway()
        if not hasattr(gw, "simulate_customer_paid"):
            raise NotFoundError("Chức năng chỉ có ở môi trường chạy thử.")
        txn = self._txn_by_ref(ref)
        if ref not in gw._txns:                              # máy chủ khởi động lại ⇒ cổng giả lập quên mã cũ
            gw.create_dynamic_qr(txn.invoice_id, txn.amount, ref)
        body, sig = gw.simulate_customer_paid(ref)
        return self.webhook(body, sig)

    # ================================================================ UC-16: gộp / tách hóa đơn
    def merge_or_split(self, data: MergeSplitIn, user: CurrentUser) -> dict[str, Any]:
        if data.mode == "MERGE":
            return self._merge(data.order_ids, user)
        if data.mode == "SPLIT":
            return self._split(data.order_ids[0], data.groups, data.deposit_group, user)
        return self._undo(data.invoice_id, user)

    def _active_invoices(self, order_ids: list[int]) -> list[Invoice]:
        return list(self.s.scalars(select(Invoice).join(InvoiceOrder).where(
            InvoiceOrder.order_id.in_(order_ids), Invoice.status != InvoiceStatus.CANCELLED).distinct()))

    def _cancel(self, invs: list[Invoice]) -> None:
        for i in invs:
            if i.status == InvoiceStatus.PAID:
                raise ConflictError(f"Hóa đơn {i.invoice_number} đã thanh toán — không gộp / tách được nữa.",
                                    code="ERR_SPLIT_PARTIALLY_PAID")
            if self._pending_txn(i.invoice_id):
                raise ConflictError("Đang chờ khách chuyển khoản — hủy mã QR trước.", code="ERR_PAYMENT_IN_PROGRESS")
            sg.guarded_update(self.s, Invoice, i.invoice_id, sg.INVOICE, [InvoiceStatus.PROFORMA], InvoiceStatus.CANCELLED)

    def _merge(self, order_ids: list[int], user: CurrentUser) -> dict[str, Any]:
        ids = list(dict.fromkeys(order_ids))
        if len(ids) < 2:
            raise BadRequestError("Chọn ít nhất 2 bàn để gộp.", code="ERR_VALIDATION")
        orders = list(self.s.scalars(select(TableOrder).where(TableOrder.order_id.in_(ids)).with_for_update()))
        if len(orders) != len(ids) or any(o.status == TO.PAID for o in orders):
            raise ConflictError("Có bàn đã thanh toán hoặc không tồn tại.", code="ERR_ORDER_CLOSED")
        before = [i.invoice_number for i in self._active_invoices(ids)]
        self._cancel(self._active_invoices(ids))
        inv = self._new_invoice(ids, user, InvoiceType.MERGED, orders[0].shift_id)
        self._rebuild(inv)
        tables = order_tables(self.s, ids)
        AuditLogService.write_immutable(self.s, AuditAction.BILL_MERGED_SPLIT, target_entity="invoices",
                                        target_id=inv.invoice_id, actor_id=user.employee_id,
                                        before={"invoices": before}, after={"mode": "MERGE", "invoice": inv.invoice_number,
                                        "tables": [tables_label(tables[o]) for o in ids]}, reason="Gộp hóa đơn đoàn")
        self.uow.commit()
        return self.invoice_detail(inv.invoice_id)

    def _split(self, order_id: int, groups: list[list[SplitLineIn]], deposit_group: int | None, user: CurrentUser) -> dict[str, Any]:
        o = self.orders.get_or_404(order_id)
        if o.status == TO.PAID:
            raise ConflictError("Phiên đã thanh toán.", code="ERR_ORDER_CLOSED")
        active = self._active_invoices([order_id])
        if len(active) != 1 or active[0].invoice_type == InvoiceType.SPLIT_CHILD:
            raise ConflictError("Hóa đơn đã được tách / gộp — hoàn tác trước khi tách lại.", code="ERR_ALREADY_SPLIT")
        base = active[0]
        if self._pending_txn(base.invoice_id):
            raise ConflictError("Đang chờ khách chuyển khoản — hủy mã QR trước.", code="ERR_PAYMENT_IN_PROGRESS")
        self._rebuild(base)
        lines = {ln.order_item_id: ln for ln in base.lines}
        alloc: dict[int, int] = defaultdict(int)
        for g in groups:
            for x in g:
                if x.order_item_id not in lines:
                    raise BadRequestError("Có món không thuộc hóa đơn.", code="ERR_SPLIT_INVALID",
                                          details={"order_item_id": x.order_item_id})
                alloc[x.order_item_id] += x.quantity
        wrong = [{"order_item_id": k, "item_name": ln.item_name, "quantity": ln.quantity, "allocated": alloc.get(k, 0)}
                 for k, ln in lines.items() if alloc.get(k, 0) != ln.quantity]
        if wrong:
            raise BadRequestError("Chưa chia hết (hoặc chia dư) món cho các hóa đơn con.", code="ERR_SPLIT_INCOMPLETE",
                                  details={"lines": wrong})
        if deposit_group is not None and not (0 <= deposit_group < len(groups)):
            raise BadRequestError("Hóa đơn nhận cọc không hợp lệ.", code="ERR_VALIDATION")
        self._cancel([base])
        used_disc: dict[int, int] = defaultdict(int)
        used_qty: dict[int, int] = defaultdict(int)
        children = []
        for gi, g in enumerate(groups):
            child = self._new_invoice([order_id], user, InvoiceType.SPLIT_CHILD, o.shift_id, parent_id=base.invoice_id)
            for x in g:
                ln = lines[x.order_item_id]
                used_qty[ln.order_item_id] += x.quantity
                last = used_qty[ln.order_item_id] == ln.quantity
                disc = _money(ln.line_discount) - used_disc[ln.order_item_id] if last else \
                    round(_money(ln.line_discount) * x.quantity / ln.quantity)
                used_disc[ln.order_item_id] += disc
                self.s.add(InvoiceLine(invoice_id=child.invoice_id, order_item_id=ln.order_item_id, table_number=ln.table_number,
                                       item_name=ln.item_name, quantity=x.quantity, unit_price=ln.unit_price, line_discount=disc))
            self.s.flush()
            self.s.refresh(child)
            child.deposit_deducted = _money(base.deposit_deducted) if gi == (deposit_group or 0) else 0
            self._recalc(child)
            children.append(child)
        AuditLogService.write_immutable(self.s, AuditAction.BILL_MERGED_SPLIT, target_entity="invoices",
                                        target_id=base.invoice_id, actor_id=user.employee_id,
                                        before={"invoice": base.invoice_number, "amount": _money(base.amount_due)},
                                        after={"mode": "SPLIT", "children": [c.invoice_number for c in children]},
                                        reason=f"Tách {len(children)} hóa đơn")
        self.uow.commit()
        return self.invoice_detail(children[0].invoice_id)

    def _undo(self, invoice_id: int | None, user: CurrentUser) -> dict[str, Any]:
        inv = self.s.get(Invoice, invoice_id) if invoice_id else None
        if inv is None:
            raise NotFoundError("Không tìm thấy hóa đơn.")
        if inv.invoice_type == InvoiceType.SPLIT_CHILD:
            group = list(self.s.scalars(select(Invoice).where(Invoice.parent_invoice_id == inv.parent_invoice_id,
                                                              Invoice.status != InvoiceStatus.CANCELLED)))
        elif inv.invoice_type == InvoiceType.MERGED:
            group = [inv]
        else:
            raise BadRequestError("Hóa đơn này chưa gộp / tách.", code="ERR_VALIDATION")
        order_ids = self._order_ids(inv.invoice_id)
        self._cancel(group)
        AuditLogService.write_immutable(self.s, AuditAction.BILL_MERGED_SPLIT, target_entity="invoices",
                                        target_id=inv.invoice_id, actor_id=user.employee_id,
                                        before={"invoices": [g.invoice_number for g in group]}, after={"mode": "UNDO"},
                                        reason="Hoàn tác gộp / tách hóa đơn")
        self.uow.commit()
        return self.open_invoice(order_ids[0], user)

    # ================================================================ UC-07: giải phóng & nghiệm thu bàn
    def release_table(self, table_id: int, has_lost_items: bool, lost_note: str | None, user: CurrentUser) -> dict[str, Any]:
        t = self.s.get(DiningTable, table_id)
        if t is None:
            raise NotFoundError("Không tìm thấy bàn.")
        o = self.s.scalar(select(TableOrder).join(TableOrderTable).where(TableOrderTable.table_id == table_id)
                          .order_by(TableOrder.order_id.desc()).limit(1))
        if t.status != T.CHO_THANH_TOAN or o is None:
            raise ConflictError("Bàn không ở trạng thái chờ giải phóng.", code="ERR_INVALID_STATE_TRANSITION")
        if o.status != TO.PAID:
            raise ConflictError("Bàn chưa thanh toán xong — không được giải phóng.", code="ERR_INVOICE_NOT_PAID")
        tables = order_tables(self.s, [o.order_id])[o.order_id]
        released = []
        for ti in tables:
            dt = self.s.get(DiningTable, ti["table_id"])
            if dt.status != T.CHO_THANH_TOAN:
                continue
            sg.guarded_update(self.s, DiningTable, dt.table_id, sg.DINING_TABLE, [T.CHO_THANH_TOAN], T.CHO_DON,
                              values={"merged_group_id": None})
            self.s.refresh(dt)
            self.uow.publish(table_event(dt, T.CHO_THANH_TOAN))
            released.append(dt.table_number)
        label = tables_label(tables)
        if has_lost_items:
            self.uow.publish(RealtimeEvent(Ev.TABLE_LOST_ITEM, (ROOM_CASHIER, ROOM_MANAGER), {
                "table_number": label, "note": lost_note or "", "reported_by": user.full_name}))
        self.uow.commit()
        return {"order_id": o.order_id, "released_tables": released, "status": T.CHO_DON.value}

    def mark_ready(self, table_id: int) -> dict[str, Any]:
        t = self.s.get(DiningTable, table_id)
        if t is None:
            raise NotFoundError("Không tìm thấy bàn.")
        sg.guarded_update(self.s, DiningTable, table_id, sg.DINING_TABLE, [T.CHO_DON], T.TRONG,
                          message="Bàn không ở trạng thái chờ dọn.")
        self.s.refresh(t)
        self.uow.publish(table_event(t, T.CHO_DON))
        self.uow.publish(RealtimeEvent(Ev.TABLE_AVAILABLE, (ROOM_TABLE_MAP, room_area(t.area_id)), {
            "table_id": t.table_id, "table_number": t.table_number, "area_id": t.area_id, "capacity": t.capacity}))
        self.uow.commit()
        return {"table_id": table_id, "table_number": t.table_number, "status": T.TRONG.value}


def print_official_after_commit(invoice_id: int, cashier_name: str) -> None:
    """Chạy sau commit: in BM-05; lỗi máy in chỉ đánh dấu PRINT_FAILED để Thu ngân bấm In lại."""
    session = dbmod.SessionLocal()
    try:
        uow = UnitOfWork(session)
        svc = BillingService(uow)
        inv = session.get(Invoice, invoice_id)
        res = registry.get_printer().print_official_invoice(svc._bill_dto(inv, cashier_name))
        inv.print_status = PrintStatus.PRINTED if res.success else PrintStatus.PRINT_FAILED
        inv.print_count += 1 if res.success else 0
        session.commit()
    except Exception:  # noqa: BLE001 — không bao giờ để lỗi in làm hỏng luồng tiền
        log.exception("print_invoice_failed", invoice_id=invoice_id)
        session.rollback()
    finally:
        session.close()

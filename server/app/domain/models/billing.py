"""Nhóm 4 — Thanh toán & Hóa đơn."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, Computed, DateTime, ForeignKey, Integer, Numeric, SmallInteger, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.domain.enums import (
    AdjustmentAction,
    DiscountType,
    InvoiceStatus,
    InvoiceType,
    PaymentMethod,
    PaymentStatus,
    PrintStatus,
)
from app.domain.models.base import NOW, PK_TYPE, Base, enum_col


class Promotion(Base):
    __tablename__ = "promotions"
    promotion_id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    promo_code: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    discount_type: Mapped[DiscountType] = mapped_column(enum_col(DiscountType))
    discount_value: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    valid_from: Mapped[datetime] = mapped_column(DateTime)
    valid_to: Mapped[datetime] = mapped_column(DateTime)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[int] = mapped_column(ForeignKey("employees.employee_id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=NOW)


class Invoice(Base):
    """Hóa đơn BM-05 — vat_amount / amount_due / deposit_excess do MySQL tự tính (cột sinh)."""
    __tablename__ = "invoices"
    invoice_id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    invoice_number: Mapped[str] = mapped_column(String(25), unique=True)
    shift_id: Mapped[int] = mapped_column(ForeignKey("shifts.shift_id"))
    cashier_id: Mapped[int] = mapped_column(ForeignKey("employees.employee_id"))
    parent_invoice_id: Mapped[int | None] = mapped_column(ForeignKey("invoices.invoice_id"))
    promotion_id: Mapped[int | None] = mapped_column(ForeignKey("promotions.promotion_id"))
    invoice_type: Mapped[InvoiceType] = mapped_column(enum_col(InvoiceType), default=InvoiceType.SINGLE)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(12, 0), default=0)
    discount_amount: Mapped[Decimal] = mapped_column(Numeric(12, 0), default=0)
    vat_rate: Mapped[Decimal] = mapped_column(Numeric(4, 2))
    vat_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 0), Computed("ROUND((subtotal - discount_amount) * vat_rate / 100, 0)", persisted=True))
    deposit_deducted: Mapped[Decimal] = mapped_column(Numeric(12, 0), default=0)
    amount_due: Mapped[Decimal] = mapped_column(
        Numeric(12, 0),
        Computed("GREATEST(subtotal - discount_amount + vat_amount - deposit_deducted, 0)", persisted=True))
    deposit_excess: Mapped[Decimal] = mapped_column(
        Numeric(12, 0),
        Computed("GREATEST(deposit_deducted - (subtotal - discount_amount + vat_amount), 0)", persisted=True))
    status: Mapped[InvoiceStatus] = mapped_column(enum_col(InvoiceStatus), default=InvoiceStatus.PROFORMA)
    print_status: Mapped[PrintStatus] = mapped_column(enum_col(PrintStatus), default=PrintStatus.NOT_PRINTED)
    print_count: Mapped[int] = mapped_column(SmallInteger, default=0)
    version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=NOW)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime)

    lines: Mapped[list[InvoiceLine]] = relationship(back_populates="invoice", order_by="InvoiceLine.line_id")


class InvoiceOrder(Base):
    __tablename__ = "invoice_orders"
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoices.invoice_id", ondelete="CASCADE"), primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("table_orders.order_id"), primary_key=True)


class InvoiceLine(Base):
    __tablename__ = "invoice_lines"
    line_id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoices.invoice_id", ondelete="CASCADE"))
    order_item_id: Mapped[int] = mapped_column(ForeignKey("order_items.order_item_id"))
    table_number: Mapped[str] = mapped_column(String(10))
    item_name: Mapped[str] = mapped_column(String(100))
    quantity: Mapped[int] = mapped_column(SmallInteger)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 0))
    line_discount: Mapped[Decimal] = mapped_column(Numeric(12, 0), default=0)
    line_total: Mapped[Decimal] = mapped_column(
        Numeric(12, 0), Computed("quantity * unit_price - line_discount", persisted=True))

    invoice: Mapped[Invoice] = relationship(back_populates="lines")


class PaymentTransaction(Base):
    __tablename__ = "payment_transactions"
    transaction_id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoices.invoice_id"))
    shift_id: Mapped[int] = mapped_column(ForeignKey("shifts.shift_id"))
    cashier_id: Mapped[int] = mapped_column(ForeignKey("employees.employee_id"))
    method: Mapped[PaymentMethod] = mapped_column(enum_col(PaymentMethod))
    deposit_id: Mapped[int | None] = mapped_column(ForeignKey("deposit_payments.deposit_id"))
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 0))
    received_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 0))
    change_amount: Mapped[Decimal | None] = mapped_column(
        Numeric(12, 0),
        Computed("CASE WHEN received_amount IS NULL THEN NULL ELSE received_amount - amount END", persisted=True))
    gateway_txn_ref: Mapped[str | None] = mapped_column(String(50), unique=True)
    card_last4: Mapped[str | None] = mapped_column(String(4))
    status: Mapped[PaymentStatus] = mapped_column(enum_col(PaymentStatus))
    is_manual_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    manual_verify_ref: Mapped[str | None] = mapped_column(String(100))
    idempotency_key: Mapped[str | None] = mapped_column(String(36), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=NOW)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime)


class OrderAdjustmentLog(Base):
    __tablename__ = "order_adjustment_logs"
    log_id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("table_orders.order_id"))
    order_item_id: Mapped[int | None] = mapped_column(ForeignKey("order_items.order_item_id"))
    action_type: Mapped[AdjustmentAction] = mapped_column(enum_col(AdjustmentAction))
    quantity: Mapped[int | None] = mapped_column(SmallInteger)
    reason: Mapped[str | None] = mapped_column(String(255))
    performed_by: Mapped[int] = mapped_column(ForeignKey("employees.employee_id"))
    performed_at: Mapped[datetime] = mapped_column(DateTime, server_default=NOW)

"""Guarded State Pattern — 8 bảng chuyển trạng thái hợp lệ (StateDiagrams_ToanHeThong, Lesson10 Mục 5.3).

Hai lớp bảo vệ:
  1. `assert_transition(...)`  — kiểm tra luật ở tầng ứng dụng trước khi ghi.
  2. `guarded_update(...)`     — câu lệnh UPDATE có điều kiện nguyên tử
       UPDATE t SET status = :to, version = version + 1
        WHERE pk = :id AND status IN (:from...) [AND version = :expected]
     rowcount = 0 ⇒ trạng thái/phiên bản đã bị người khác đổi ⇒ 409 (NFR-REL-03).
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.domain.enums import (
    DepositStatus,
    DiningTableStatus,
    InvoiceStatus,
    OrderItemStatus,
    PaymentStatus,
    ReservationStatus,
    ShiftStatus,
    TableOrderStatus,
)
from app.infra.errors import ConflictError


@dataclass(frozen=True)
class StateMachine:
    name: str
    status_attr: str
    initial: frozenset[StrEnum]
    transitions: frozenset[tuple[StrEnum, StrEnum]]

    def allows(self, src: StrEnum, dst: StrEnum) -> bool:
        return (src, dst) in self.transitions


def _sm(name: str, attr: str, initial: Iterable[StrEnum], pairs: Iterable[tuple[StrEnum, StrEnum]]) -> StateMachine:
    return StateMachine(name, attr, frozenset(initial), frozenset(pairs))


T, OI, R, TO = DiningTableStatus, OrderItemStatus, ReservationStatus, TableOrderStatus

# STATE_01 — Bàn ăn
DINING_TABLE = _sm("DiningTable", "status", [T.TRONG], [
    (T.TRONG, T.DA_DAT),            # tới mốc khóa 60p trước giờ hẹn (UC-04)
    (T.DA_DAT, T.TRONG),            # hủy lịch / No-show (UC-04)
    (T.DA_DAT, T.CO_KHACH),         # check-in (UC-04/06)
    (T.TRONG, T.CO_KHACH),          # xếp / ghép bàn khách vãng lai, check-in sớm (UC-06)
    (T.CO_KHACH, T.TRONG),          # chuyển / tách bàn khi khách chưa dùng gì (UC-06 A2/A3)
    (T.CO_KHACH, T.CHO_DON),        # chuyển / tách bàn khi đã bày đồ (UC-06 A2/A3)
    (T.CO_KHACH, T.CHO_THANH_TOAN), # yêu cầu thanh toán (UC-14)
    (T.CHO_THANH_TOAN, T.CO_KHACH), # khách gọi thêm, mở lại đơn (UC-14/15)
    (T.CHO_THANH_TOAN, T.CHO_DON),  # giải phóng bàn [Invoice = PAID] (UC-07)
    (T.CHO_DON, T.TRONG),           # nghiệm thu dọn xong (UC-07)
])

# STATE_02 — Dòng món
ORDER_ITEM = _sm("OrderItem", "item_status", [OI.CHO_CHE_BIEN], [
    (OI.CHO_CHE_BIEN, OI.DANG_CHUAN_BI),  # bếp bắt đầu làm (UC-13)
    (OI.CHO_CHE_BIEN, OI.DA_HUY),         # hủy món chờ (UC-10, UC-14)
    (OI.CHO_CHE_BIEN, OI.TAM_HET),        # báo hết món (UC-12)
    (OI.DANG_CHUAN_BI, OI.SAN_SANG),      # xong món (UC-13)
    (OI.SAN_SANG, OI.DA_PHUC_VU),         # bưng ra bàn (UC-09)
])

# STATE_03 — Lịch đặt bàn
RESERVATION = _sm("Reservation", "status", [R.WAITING_ASSIGN, R.BOOKED], [
    (R.WAITING_ASSIGN, R.BOOKED),
    (R.WAITING_ASSIGN, R.CANCELLED),
    (R.BOOKED, R.BOOKED),           # sửa giờ / số khách / đổi bàn giữ
    (R.BOOKED, R.CHECKED_IN),
    (R.BOOKED, R.CANCELLED),
    (R.BOOKED, R.NO_SHOW),
])

# STATE_04 — Phiên phục vụ
TABLE_ORDER = _sm("TableOrder", "status", [TO.OPEN], [
    (TO.OPEN, TO.OPEN),
    (TO.OPEN, TO.WAITING_PAYMENT),
    (TO.WAITING_PAYMENT, TO.OPEN),
    (TO.WAITING_PAYMENT, TO.PAID),
])

# STATE_05 — Hóa đơn
INVOICE = _sm("Invoice", "status", [InvoiceStatus.PROFORMA], [
    (InvoiceStatus.PROFORMA, InvoiceStatus.PROFORMA),
    (InvoiceStatus.PROFORMA, InvoiceStatus.PAID),
    (InvoiceStatus.PROFORMA, InvoiceStatus.CANCELLED),
])

# STATE_06 — Tiền cọc
DEPOSIT = _sm("DepositPayment", "status", [DepositStatus.HELD], [
    (DepositStatus.HELD, DepositStatus.APPLIED),
    (DepositStatus.HELD, DepositStatus.REFUNDED),
])

# STATE_07 — Giao dịch thanh toán
PAYMENT = _sm("PaymentTransaction", "status", [PaymentStatus.PENDING, PaymentStatus.SUCCESS], [
    (PaymentStatus.PENDING, PaymentStatus.SUCCESS),
    (PaymentStatus.PENDING, PaymentStatus.FAILED),
    (PaymentStatus.PENDING, PaymentStatus.EXPIRED),
])

# STATE_08 — Ca làm việc
SHIFT = _sm("Shift", "status", [ShiftStatus.OPEN], [
    (ShiftStatus.OPEN, ShiftStatus.PENDING_APPROVAL),
    (ShiftStatus.PENDING_APPROVAL, ShiftStatus.OPEN),
    (ShiftStatus.PENDING_APPROVAL, ShiftStatus.CLOSED),
])

ALL_MACHINES: tuple[StateMachine, ...] = (
    DINING_TABLE, ORDER_ITEM, RESERVATION, TABLE_ORDER, INVOICE, DEPOSIT, PAYMENT, SHIFT,
)


def assert_initial(machine: StateMachine, state: StrEnum) -> None:
    if state not in machine.initial:
        raise ConflictError(
            code="ERR_INVALID_STATE_TRANSITION",
            message=f"Trạng thái khởi tạo không hợp lệ cho {machine.name}.",
            details={"entity": machine.name, "to": str(state)},
        )


def assert_transition(machine: StateMachine, src: StrEnum, dst: StrEnum, *,
                      code: str = "ERR_INVALID_STATE_TRANSITION", message: str | None = None) -> None:
    if not machine.allows(src, dst):
        raise ConflictError(
            code=code,
            message=message or f"Không thể chuyển {machine.name} từ {src} sang {dst}.",
            details={"entity": machine.name, "current_status": str(src), "to": str(dst)},
        )


def guarded_update(
    session: Session,
    model: type[Any],
    pk_value: Any,
    machine: StateMachine,
    from_states: Iterable[StrEnum],
    to_state: StrEnum,
    *,
    expected_version: int | None = None,
    values: dict[str, Any] | None = None,
    code: str = "ERR_INVALID_STATE_TRANSITION",
    message: str | None = None,
) -> None:
    """Cập nhật trạng thái nguyên tử; ném ConflictError(409) nếu không có dòng nào thỏa điều kiện."""
    from_states = list(from_states)
    for src in from_states:
        assert_transition(machine, src, to_state, code=code, message=message)

    pk_col = list(model.__table__.primary_key.columns)[0]
    status_col = getattr(model, machine.status_attr)
    stmt = update(model).where(pk_col == pk_value, status_col.in_([s.value for s in from_states]))
    new_values: dict[str, Any] = {machine.status_attr: to_state, **(values or {})}
    if hasattr(model, "version"):
        if expected_version is not None:
            stmt = stmt.where(model.version == expected_version)
        new_values["version"] = model.version + 1
    result = session.execute(stmt.values(**new_values).execution_options(synchronize_session=False))
    if result.rowcount == 0:
        raise ConflictError(
            code=code,
            message=message or f"{machine.name} vừa được người khác cập nhật hoặc không còn ở trạng thái phù hợp.",
            details={"entity": machine.name, "id": pk_value, "expected": [str(s) for s in from_states],
                     **({"expected_version": expected_version} if expected_version is not None else {})},
        )

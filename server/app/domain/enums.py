"""Toàn bộ kiểu liệt kê của RTSMS — khớp 100% ENUM trong database/schema.sql.

8 enum đầu là 8 máy trạng thái (32 giá trị) của StateDiagrams_ToanHeThong.
"""
from __future__ import annotations

from enum import StrEnum


# ---------- 8 máy trạng thái (32 giá trị) ----------
class DiningTableStatus(StrEnum):          # STATE_01 (5)
    TRONG = "TRONG"
    DA_DAT = "DA_DAT"
    CO_KHACH = "CO_KHACH"
    CHO_THANH_TOAN = "CHO_THANH_TOAN"
    CHO_DON = "CHO_DON"


class OrderItemStatus(StrEnum):            # STATE_02 (6)
    CHO_CHE_BIEN = "CHO_CHE_BIEN"
    DANG_CHUAN_BI = "DANG_CHUAN_BI"
    SAN_SANG = "SAN_SANG"
    DA_PHUC_VU = "DA_PHUC_VU"
    DA_HUY = "DA_HUY"
    TAM_HET = "TAM_HET"


class ReservationStatus(StrEnum):          # STATE_03 (5)
    WAITING_ASSIGN = "WAITING_ASSIGN"
    BOOKED = "BOOKED"
    CHECKED_IN = "CHECKED_IN"
    CANCELLED = "CANCELLED"
    NO_SHOW = "NO_SHOW"


class TableOrderStatus(StrEnum):           # STATE_04 (3)
    OPEN = "OPEN"
    WAITING_PAYMENT = "WAITING_PAYMENT"
    PAID = "PAID"


class InvoiceStatus(StrEnum):              # STATE_05 (3)
    PROFORMA = "PROFORMA"
    PAID = "PAID"
    CANCELLED = "CANCELLED"


class DepositStatus(StrEnum):              # STATE_06 (3)
    HELD = "HELD"
    APPLIED = "APPLIED"
    REFUNDED = "REFUNDED"


class PaymentStatus(StrEnum):              # STATE_07 (4)
    PENDING = "PENDING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"
    EXPIRED = "EXPIRED"


class ShiftStatus(StrEnum):                # STATE_08 (3)
    OPEN = "OPEN"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    CLOSED = "CLOSED"


# ---------- Enum phụ ----------
class RoleId(StrEnum):
    RECEPTIONIST = "RECEPTIONIST"
    WAITER = "WAITER"
    KITCHEN_BAR = "KITCHEN_BAR"
    CASHIER = "CASHIER"
    MANAGER = "MANAGER"


class StationId(StrEnum):
    KITCHEN = "KITCHEN"
    BEER_BAR = "BEER_BAR"


class EmployeeStatus(StrEnum):
    ACTIVE = "ACTIVE"
    LOCKED = "LOCKED"
    INACTIVE = "INACTIVE"


class HandoverStatus(StrEnum):
    ASSIGNED = "ASSIGNED"
    ACTIVE = "ACTIVE"
    REVIEWED = "REVIEWED"
    HANDED_OVER = "HANDED_OVER"


class MenuAvailability(StrEnum):
    AVAILABLE = "AVAILABLE"
    OUT_OF_STOCK = "OUT_OF_STOCK"


class TicketType(StrEnum):
    INITIAL = "INITIAL"
    ADDITIONAL = "ADDITIONAL"
    REMAKE_0VND = "REMAKE_0VND"
    ADJUSTMENT = "ADJUSTMENT"


class PriorityLevel(StrEnum):
    NORMAL = "NORMAL"
    URGENT = "URGENT"


class TicketPrintStatus(StrEnum):
    NOT_REQUIRED = "NOT_REQUIRED"
    PRINTED = "PRINTED"
    PRINT_FAILED = "PRINT_FAILED"


class PrintStatus(StrEnum):
    NOT_PRINTED = "NOT_PRINTED"
    PRINTED = "PRINTED"
    PRINT_FAILED = "PRINT_FAILED"


class IncidentType(StrEnum):
    WRONG_ITEM = "WRONG_ITEM"
    MISSING_QTY = "MISSING_QTY"
    DELAYED = "DELAYED"
    POOR_QUALITY = "POOR_QUALITY"
    OTHER = "OTHER"


class IncidentSeverity(StrEnum):
    MINOR = "MINOR"
    SERIOUS = "SERIOUS"


class ResolutionType(StrEnum):
    REMAKE_0VND = "REMAKE_0VND"
    DISCOUNT = "DISCOUNT"
    VOID_ITEM = "VOID_ITEM"
    COMPLIMENTARY = "COMPLIMENTARY"


class IncidentStatus(StrEnum):
    OPEN = "OPEN"
    RESOLVED = "RESOLVED"


class NotificationType(StrEnum):
    ITEM_READY = "ITEM_READY"
    ITEM_OUT_OF_STOCK = "ITEM_OUT_OF_STOCK"
    INCIDENT_APPROVAL = "INCIDENT_APPROVAL"
    PASS_REMAKE = "PASS_REMAKE"
    TABLE_WAITING_PAYMENT = "TABLE_WAITING_PAYMENT"
    TABLE_READY_FOR_RELEASE = "TABLE_READY_FOR_RELEASE"
    LOST_ITEM_HANDOVER = "LOST_ITEM_HANDOVER"


class DiscountType(StrEnum):
    PERCENT = "PERCENT"
    AMOUNT = "AMOUNT"


class InvoiceType(StrEnum):
    SINGLE = "SINGLE"
    MERGED = "MERGED"
    SPLIT_CHILD = "SPLIT_CHILD"


class PaymentMethod(StrEnum):
    CASH = "CASH"
    VIETQR = "VIETQR"
    CARD = "CARD"
    DEPOSIT = "DEPOSIT"


class DepositMethod(StrEnum):
    CASH = "CASH"
    VIETQR = "VIETQR"
    CARD = "CARD"


class AdjustmentAction(StrEnum):
    CANCEL_ITEM = "CANCEL_ITEM"
    MODIFY_ITEM = "MODIFY_ITEM"
    RETURN_SEALED = "RETURN_SEALED"
    REPRINT_INVOICE = "REPRINT_INVOICE"
    REOPEN_ORDER = "REOPEN_ORDER"


class AuditAction(StrEnum):                # 14 sự kiện nhạy cảm (NFR-FUNC-02)
    APPROVE_DISCOUNT = "APPROVE_DISCOUNT"
    VOID_SERVED_ITEM = "VOID_SERVED_ITEM"
    COMP_ITEM = "COMP_ITEM"
    DEPOSIT_EDIT = "DEPOSIT_EDIT"
    DEPOSIT_CANCEL = "DEPOSIT_CANCEL"
    NO_SHOW_DEPOSIT = "NO_SHOW_DEPOSIT"
    SHIFT_CLOSED = "SHIFT_CLOSED"
    BILL_MERGED_SPLIT = "BILL_MERGED_SPLIT"
    MENU_PRICE_UPDATE = "MENU_PRICE_UPDATE"
    MENU_DISABLE = "MENU_DISABLE"
    CONFIG_CHANGED = "CONFIG_CHANGED"
    EMPLOYEE_CREATED = "EMPLOYEE_CREATED"
    ROLE_OR_LOCK_CHANGED = "ROLE_OR_LOCK_CHANGED"
    PASSWORD_RESET = "PASSWORD_RESET"

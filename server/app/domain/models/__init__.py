"""29 ORM model ánh xạ 1-1 với database/schema.sql (26 thực thể v2 + 3 bảng nối)."""
from app.domain.models.base import Base
from app.domain.models.billing import (
    Invoice,
    InvoiceLine,
    InvoiceOrder,
    OrderAdjustmentLog,
    PaymentTransaction,
    Promotion,
)
from app.domain.models.control import AuditLog, SystemConfig
from app.domain.models.orders import (
    MenuCategory,
    MenuItem,
    Notification,
    OrderItem,
    OrderTicket,
    PreparationStation,
    ServiceIncident,
    TableOrder,
    TableOrderTable,
)
from app.domain.models.staff import (
    Employee,
    HandoverNote,
    Role,
    Shift,
    ShiftAssignment,
    ShiftClosingReport,
    UserSession,
)
from app.domain.models.tables import Area, DepositPayment, DiningTable, Reservation, ReservationTable

__all__ = [
    "Base",
    # Nhân sự & ca
    "Role", "Employee", "UserSession", "Shift", "ShiftAssignment", "HandoverNote", "ShiftClosingReport",
    # Bàn & đặt bàn
    "Area", "DiningTable", "Reservation", "ReservationTable", "DepositPayment",
    # Thực đơn, gọi món & KDS
    "MenuCategory", "PreparationStation", "MenuItem", "TableOrder", "TableOrderTable", "OrderTicket",
    "OrderItem", "ServiceIncident", "Notification",
    # Thanh toán
    "Promotion", "Invoice", "InvoiceOrder", "InvoiceLine", "PaymentTransaction", "OrderAdjustmentLog",
    # Kiểm soát
    "AuditLog", "SystemConfig",
]

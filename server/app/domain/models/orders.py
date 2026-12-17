"""Nhóm 3 — Thực đơn, Gọi món & Chế biến KDS."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, SmallInteger, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.domain.enums import (
    IncidentSeverity,
    IncidentStatus,
    IncidentType,
    MenuAvailability,
    NotificationType,
    OrderItemStatus,
    PriorityLevel,
    ResolutionType,
    TableOrderStatus,
    TicketPrintStatus,
    TicketType,
)
from app.domain.models.base import NOW, PK_TYPE, Base, enum_col


class MenuCategory(Base):
    __tablename__ = "menu_categories"
    category_id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    category_name: Mapped[str] = mapped_column(String(50), unique=True)
    display_order: Mapped[int] = mapped_column(SmallInteger, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class PreparationStation(Base):
    __tablename__ = "preparation_stations"
    station_id: Mapped[str] = mapped_column(String(20), primary_key=True)
    station_name: Mapped[str] = mapped_column(String(50))


class MenuItem(Base):
    __tablename__ = "menu_items"
    menu_item_id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    item_code: Mapped[str] = mapped_column(String(20), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    category_id: Mapped[int] = mapped_column(ForeignKey("menu_categories.category_id"))
    station_id: Mapped[str] = mapped_column(ForeignKey("preparation_stations.station_id"))
    current_price: Mapped[Decimal] = mapped_column(Numeric(12, 0))
    unit: Mapped[str] = mapped_column(String(20), default="phần")
    prep_time_minutes: Mapped[int] = mapped_column(SmallInteger, default=10)
    is_special: Mapped[bool] = mapped_column(Boolean, default=False)
    is_sealed_packaged: Mapped[bool] = mapped_column(Boolean, default=False)
    is_quick_pick: Mapped[bool] = mapped_column(Boolean, default=False)
    availability_status: Mapped[MenuAvailability] = mapped_column(
        enum_col(MenuAvailability), default=MenuAvailability.AVAILABLE)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    image_url: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=NOW)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=NOW)

    category: Mapped[MenuCategory] = relationship()


class TableOrder(Base):
    """Phiên phục vụ bàn — tổng tiền là dẫn xuất (view v_table_order_totals)."""
    __tablename__ = "table_orders"
    order_id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    order_code: Mapped[str] = mapped_column(String(25), unique=True)
    shift_id: Mapped[int] = mapped_column(ForeignKey("shifts.shift_id"))
    reservation_id: Mapped[int | None] = mapped_column(ForeignKey("reservations.reservation_id"), unique=True)
    opened_by: Mapped[int] = mapped_column(ForeignKey("employees.employee_id"))
    guest_count: Mapped[int] = mapped_column(SmallInteger)
    status: Mapped[TableOrderStatus] = mapped_column(enum_col(TableOrderStatus), default=TableOrderStatus.OPEN)
    is_temp_bill_printed: Mapped[bool] = mapped_column(Boolean, default=False)
    locked_by_cashier_id: Mapped[int | None] = mapped_column(ForeignKey("employees.employee_id"))
    opened_at: Mapped[datetime] = mapped_column(DateTime)
    waiting_payment_at: Mapped[datetime | None] = mapped_column(DateTime)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime)
    version: Mapped[int] = mapped_column(Integer, default=1)

    tickets: Mapped[list[OrderTicket]] = relationship(back_populates="order", order_by="OrderTicket.ticket_id")
    table_links: Mapped[list[TableOrderTable]] = relationship(cascade="all, delete-orphan")


class TableOrderTable(Base):
    __tablename__ = "table_order_tables"
    order_id: Mapped[int] = mapped_column(ForeignKey("table_orders.order_id", ondelete="CASCADE"), primary_key=True)
    table_id: Mapped[int] = mapped_column(ForeignKey("dining_tables.table_id"), primary_key=True)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)
    attached_at: Mapped[datetime] = mapped_column(DateTime, server_default=NOW)


class OrderTicket(Base):
    __tablename__ = "order_tickets"
    ticket_id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("table_orders.order_id"))
    ticket_number: Mapped[str] = mapped_column(String(10))
    ticket_type: Mapped[TicketType] = mapped_column(enum_col(TicketType))
    priority_level: Mapped[PriorityLevel] = mapped_column(enum_col(PriorityLevel), default=PriorityLevel.NORMAL)
    created_by: Mapped[int] = mapped_column(ForeignKey("employees.employee_id"))
    sent_at: Mapped[datetime] = mapped_column(DateTime)
    print_status: Mapped[TicketPrintStatus] = mapped_column(
        enum_col(TicketPrintStatus), default=TicketPrintStatus.NOT_REQUIRED)
    idempotency_key: Mapped[str | None] = mapped_column(String(36), unique=True)

    order: Mapped[TableOrder] = relationship(back_populates="tickets")
    items: Mapped[list[OrderItem]] = relationship(back_populates="ticket", order_by="OrderItem.order_item_id")


class OrderItem(Base):
    __tablename__ = "order_items"
    order_item_id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey("order_tickets.ticket_id"))
    menu_item_id: Mapped[int] = mapped_column(ForeignKey("menu_items.menu_item_id"))
    station_id: Mapped[str] = mapped_column(ForeignKey("preparation_stations.station_id"))
    quantity: Mapped[int] = mapped_column(SmallInteger)
    locked_unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 0))
    special_note: Mapped[str | None] = mapped_column(String(255))
    item_status: Mapped[OrderItemStatus] = mapped_column(
        enum_col(OrderItemStatus), default=OrderItemStatus.CHO_CHE_BIEN)
    returned_sealed_qty: Mapped[int] = mapped_column(SmallInteger, default=0)
    is_complimentary: Mapped[bool] = mapped_column(Boolean, default=False)
    item_discount: Mapped[Decimal] = mapped_column(Numeric(12, 0), default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime)
    ready_at: Mapped[datetime | None] = mapped_column(DateTime)
    served_at: Mapped[datetime | None] = mapped_column(DateTime)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime)
    version: Mapped[int] = mapped_column(Integer, default=1)

    ticket: Mapped[OrderTicket] = relationship(back_populates="items")
    menu_item: Mapped[MenuItem] = relationship()


class ServiceIncident(Base):
    __tablename__ = "service_incidents"
    incident_id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("table_orders.order_id"))
    order_item_id: Mapped[int | None] = mapped_column(ForeignKey("order_items.order_item_id"))
    incident_type: Mapped[IncidentType] = mapped_column(enum_col(IncidentType))
    severity: Mapped[IncidentSeverity] = mapped_column(enum_col(IncidentSeverity))
    resolution_type: Mapped[ResolutionType | None] = mapped_column(enum_col(ResolutionType))
    adjustment_value: Mapped[Decimal] = mapped_column(Numeric(12, 0), default=0)
    description: Mapped[str | None] = mapped_column(String(500))
    reported_by: Mapped[int] = mapped_column(ForeignKey("employees.employee_id"))
    approved_by: Mapped[int | None] = mapped_column(ForeignKey("employees.employee_id"))
    remake_ticket_id: Mapped[int | None] = mapped_column(ForeignKey("order_tickets.ticket_id"))
    status: Mapped[IncidentStatus] = mapped_column(enum_col(IncidentStatus), default=IncidentStatus.OPEN)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=NOW)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime)


class Notification(Base):
    __tablename__ = "notifications"
    notification_id: Mapped[int] = mapped_column(PK_TYPE, primary_key=True, autoincrement=True)
    recipient_employee_id: Mapped[int] = mapped_column(ForeignKey("employees.employee_id"))
    type: Mapped[NotificationType] = mapped_column(enum_col(NotificationType))
    table_id: Mapped[int | None] = mapped_column(ForeignKey("dining_tables.table_id"))
    message: Mapped[str] = mapped_column(String(255))
    is_read: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=NOW)
    read_at: Mapped[datetime | None] = mapped_column(DateTime)

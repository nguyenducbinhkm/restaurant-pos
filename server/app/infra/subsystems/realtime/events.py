"""Sự kiện đẩy thời gian thực & quy ước phòng (Design_API_WebSocket Mục 3).

Phòng (room):
  all                 — mọi kết nối POS (menu.*, config.reloaded)
  table_map:all       — Lễ tân, Thu ngân, Quản lý (sơ đồ toàn quán)
  area:{area_id}      — Chạy bàn đã nhận ca khu đó (notification_routing_active)
  kds:{station_id}    — màn hình KDS KITCHEN / BEER_BAR
  cashier:pos         — POS Thu ngân
  manager:alerts      — Quản lý (sự cố chờ duyệt…)
  employee:{id}       — riêng 1 nhân viên (session.revoked…)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

ROOM_ALL = "all"
ROOM_TABLE_MAP = "table_map:all"
ROOM_CASHIER = "cashier:pos"
ROOM_MANAGER = "manager:alerts"


def room_area(area_id: int) -> str:
    return f"area:{area_id}"


def room_kds(station_id: str) -> str:
    return f"kds:{station_id}"


def room_employee(employee_id: int) -> str:
    return f"employee:{employee_id}"


# 15 sự kiện chuẩn (khớp Design_API_WebSocket Mục 3.2)
class Ev:
    SESSION_REVOKED = "session.revoked"
    SHIFT_CLOSED = "shift.closed"
    TABLE_STATUS_CHANGED = "table.status_changed"
    TABLE_LOCK_60M_ALERT = "table.lock_60m_alert"
    TABLE_AVAILABLE = "table.available"
    KDS_TICKET_NEW = "kds.ticket_new"
    ITEM_READY_ALERT = "item.ready_alert"
    MENU_OUT_OF_STOCK = "menu.out_of_stock"
    INCIDENT_PENDING_APPROVAL = "incident.pending_approval"
    TABLE_WAITING_PAYMENT = "table.waiting_payment"
    TABLE_READY_FOR_RELEASE = "table.ready_for_release"
    PAYMENT_VIETQR_CONFIRMED = "payment.vietqr_confirmed"
    CONFIG_RELOADED = "config.reloaded"
    MENU_UPDATED = "menu.updated"
    FLOOR_MAP_UPDATED = "floor_map.updated"
    # Bổ sung khi cài đặt (GĐ5): báo KDS đổi số bàn khi chuyển bàn (KDSStationUI.pushTableNumberChanged)
    KDS_TABLE_CHANGED = "kds.table_changed"
    # (GĐ6) báo KDS món bị hủy / sửa số lượng khi còn "Chờ chế biến" (KDSStationUI.pushCancelOrModifyNotice)
    KDS_ITEM_UPDATED = "kds.item_updated"
    # (GĐ7) Chạy bàn báo khách để quên đồ khi giải phóng bàn ⇒ Thu ngân & Quản lý giữ hộ (UC-07 A1)
    TABLE_LOST_ITEM = "table.lost_item"
    # (GĐ8) lịch đặt / tiền cọc thay đổi ⇒ Lễ tân & Thu ngân làm mới danh sách
    RESERVATION_CHANGED = "reservation.changed"


ALL_EVENTS = {v for k, v in vars(Ev).items() if not k.startswith("_")}


@dataclass(frozen=True)
class RealtimeEvent:
    event: str
    rooms: tuple[str, ...]
    payload: dict[str, Any] = field(default_factory=dict)

    def message(self) -> dict[str, Any]:
        return {"event": self.event, "payload": self.payload}

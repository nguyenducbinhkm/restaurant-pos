"""IRealtimeBroadcaster (Lesson10 Mục 2.1) & hiện thực WebSocket (RealtimeSyncSubsystem).

Các Service KHÔNG gọi trực tiếp broadcaster: chúng tạo `RealtimeEvent` và đưa vào `uow.publish(...)`;
UnitOfWork chỉ chuyển sự kiện tới broadcaster sau khi commit thành công.
"""
from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from collections.abc import Iterable
from typing import Any

from app.infra.subsystems.realtime.events import (
    ROOM_ALL,
    ROOM_CASHIER,
    ROOM_TABLE_MAP,
    Ev,
    RealtimeEvent,
    room_area,
    room_employee,
)
from app.infra.subsystems.realtime.manager import ConnectionManager


class IRealtimeBroadcaster(ABC):
    """Giao diện hệ thống con thời gian thực."""

    @abstractmethod
    def publish_many(self, events: Iterable[RealtimeEvent]) -> None: ...

    # --- Các thao tác chuẩn trong Lesson10 (tạo sự kiện rồi phát) ---
    def broadcast_table_status(self, area_id: int, table_id: int, table_number: str, from_status: str,
                               to_status: str, version: int) -> None:
        self.publish_many([RealtimeEvent(Ev.TABLE_STATUS_CHANGED, (ROOM_TABLE_MAP, room_area(area_id)), {
            "table_id": table_id, "table_number": table_number, "from": from_status, "to": to_status,
            "version": version})])

    def push_item_ready(self, area_id: int, payload: dict[str, Any]) -> None:
        self.publish_many([RealtimeEvent(Ev.ITEM_READY_ALERT, (room_area(area_id),), payload)])

    def push_out_of_stock(self, menu_item_id: int) -> None:
        self.publish_many([RealtimeEvent(Ev.MENU_OUT_OF_STOCK, (ROOM_ALL,), {
            "menu_item_id": menu_item_id, "availability_status": "OUT_OF_STOCK"})])

    def push_table_waiting_payment(self, payload: dict[str, Any]) -> None:
        self.publish_many([RealtimeEvent(Ev.TABLE_WAITING_PAYMENT, (ROOM_CASHIER, ROOM_TABLE_MAP), payload)])

    def push_table_ready_for_release(self, area_id: int, payload: dict[str, Any]) -> None:
        self.publish_many([RealtimeEvent(Ev.TABLE_READY_FOR_RELEASE, (room_area(area_id),), payload)])

    def revoke_employee_sessions(self, employee_id: int, reason: str) -> None:
        self.publish_many([RealtimeEvent(Ev.SESSION_REVOKED, (room_employee(employee_id),), {
            "employee_id": employee_id, "reason": reason})])


class WebSocketBroadcaster(IRealtimeBroadcaster):
    def __init__(self, manager: ConnectionManager) -> None:
        self.manager = manager
        self.sent: list[RealtimeEvent] = []   # lưu vết gần nhất phục vụ kiểm thử

    def publish_many(self, events: Iterable[RealtimeEvent]) -> None:
        for ev in events:
            self.sent.append(ev)
            del self.sent[:-200]
            self.manager.publish_threadsafe(ev)
            if ev.event == Ev.SESSION_REVOKED:
                emp_id = ev.payload.get("employee_id")
                if emp_id is not None and self.manager.loop:
                    asyncio.run_coroutine_threadsafe(
                        self._close_after_notice(int(emp_id)), self.manager.loop)

    async def _close_after_notice(self, employee_id: int) -> None:
        await asyncio.sleep(0.2)   # cho client nhận sự kiện session.revoked trước khi đóng
        await self.manager.close_employee(employee_id, 4401, "session revoked")


class RecordingBroadcaster(IRealtimeBroadcaster):
    """Dùng trong test: chỉ ghi lại sự kiện, không gửi qua mạng."""

    def __init__(self) -> None:
        self.sent: list[RealtimeEvent] = []

    def publish_many(self, events: Iterable[RealtimeEvent]) -> None:
        self.sent.extend(events)

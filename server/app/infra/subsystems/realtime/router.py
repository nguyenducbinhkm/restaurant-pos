"""Endpoint WebSocket `WSS /ws/v1/connect?token=<jwt>&device_id=<id>[&station=KITCHEN|BEER_BAR]`.

* Bắt tay bằng JWT; sai/thu hồi ⇒ đóng mã 4401.
* Tự đăng ký phòng theo vai trò (và theo khu vực đã nhận ca với Chạy bàn).
* Heartbeat: client gửi {"event":"ping"} mỗi 15 giây, server trả {"event":"pong"}.
"""
from __future__ import annotations

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import db
from app.domain.enums import RoleId, StationId
from app.domain.models import ShiftAssignment
from app.domain.repositories import ShiftRepository
from app.infra.clock import clock, iso
from app.infra.errors import AppError
from app.infra.security import CurrentUser, authenticate_token
from app.infra.subsystems.realtime.events import (
    ROOM_ALL,
    ROOM_CASHIER,
    ROOM_MANAGER,
    ROOM_TABLE_MAP,
    room_area,
    room_employee,
    room_kds,
)
from app.infra.subsystems.realtime.manager import manager

router = APIRouter()


def compute_rooms(user: CurrentUser, session: Session, station: str | None) -> set[str]:
    rooms = {ROOM_ALL, room_employee(user.employee_id)}
    if user.role in (RoleId.RECEPTIONIST, RoleId.CASHIER, RoleId.MANAGER):
        rooms.add(ROOM_TABLE_MAP)
    if user.role == RoleId.CASHIER:
        rooms.add(ROOM_CASHIER)
    if user.role == RoleId.MANAGER:
        rooms.add(ROOM_MANAGER)
    if user.role == RoleId.KITCHEN_BAR:
        st = station if station in {s.value for s in StationId} else StationId.KITCHEN.value
        rooms.add(room_kds(st))
    if user.role == RoleId.WAITER:
        shift = ShiftRepository(session).current(clock.now())
        if shift:
            area_ids = session.scalars(select(ShiftAssignment.area_id).where(
                ShiftAssignment.employee_id == user.employee_id, ShiftAssignment.shift_id == shift.shift_id,
                ShiftAssignment.is_active.is_(True), ShiftAssignment.notification_routing_active.is_(True))).all()
            rooms.update(room_area(a) for a in area_ids)
    return rooms


def refresh_employee_rooms(employee_id: int, station: str | None = None) -> None:
    """Tính lại phòng cho mọi kết nối của 1 nhân viên (gọi sau khi nhận ca / đổi phân công)."""
    session = db.SessionLocal()
    try:
        for conn in manager.connections_of(employee_id):
            user = CurrentUser(employee_id, RoleId(conn.role), 0, None, "", "")
            manager.set_rooms(conn, compute_rooms(user, session, station))
    finally:
        session.close()


@router.websocket("/ws/v1/connect")
async def ws_connect(websocket: WebSocket, token: str = "", device_id: str = "", station: str | None = None):
    session = db.SessionLocal()
    try:
        user = authenticate_token(token, session, touch=False)
        rooms = compute_rooms(user, session, station)
    except AppError:
        await websocket.close(code=4401)
        return
    finally:
        session.close()

    await websocket.accept()
    conn = manager.register(websocket, user.employee_id, user.role.value, rooms)
    await websocket.send_json({"event": "connected", "payload": {
        "employee_id": user.employee_id, "role": user.role.value, "rooms": sorted(rooms),
        "server_time": iso(clock.now())}})
    try:
        while True:
            msg = await websocket.receive_json()
            if isinstance(msg, dict) and msg.get("event") == "ping":
                await websocket.send_json({"event": "pong", "payload": {"server_time": iso(clock.now())}})
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        manager.unregister(conn)

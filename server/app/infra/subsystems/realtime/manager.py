"""ConnectionManager — quản lý kết nối WebSocket chia phòng (Message routing, NFR-FUNC-04 / NFR-PERF-01).

An toàn luồng: các endpoint REST đồng bộ chạy trong threadpool; `publish_threadsafe` đẩy việc gửi
về event loop chính bằng `asyncio.run_coroutine_threadsafe`.
"""
from __future__ import annotations

import asyncio
import itertools
from collections import defaultdict
from dataclasses import dataclass, field

import structlog
from fastapi import WebSocket

from app.infra.subsystems.realtime.events import RealtimeEvent

log = structlog.get_logger("realtime")


@dataclass(eq=False)
class Connection:
    conn_id: int
    websocket: WebSocket
    employee_id: int
    role: str
    rooms: set[str] = field(default_factory=set)


class ConnectionManager:
    def __init__(self) -> None:
        self._ids = itertools.count(1)
        self._conns: dict[int, Connection] = {}
        self._rooms: dict[str, set[int]] = defaultdict(set)
        self.loop: asyncio.AbstractEventLoop | None = None

    # ------------------------------------------------------------ vòng đời kết nối
    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop

    def register(self, websocket: WebSocket, employee_id: int, role: str, rooms: set[str]) -> Connection:
        conn = Connection(next(self._ids), websocket, employee_id, role)
        self._conns[conn.conn_id] = conn
        self.set_rooms(conn, rooms)
        log.info("ws_connected", conn_id=conn.conn_id, employee_id=employee_id, rooms=sorted(rooms))
        return conn

    def unregister(self, conn: Connection) -> None:
        for room in conn.rooms:
            self._rooms[room].discard(conn.conn_id)
        self._conns.pop(conn.conn_id, None)
        log.info("ws_disconnected", conn_id=conn.conn_id, employee_id=conn.employee_id)

    def set_rooms(self, conn: Connection, rooms: set[str]) -> None:
        for room in conn.rooms - rooms:
            self._rooms[room].discard(conn.conn_id)
        for room in rooms - conn.rooms:
            self._rooms[room].add(conn.conn_id)
        conn.rooms = set(rooms)

    def connections_of(self, employee_id: int) -> list[Connection]:
        return [c for c in self._conns.values() if c.employee_id == employee_id]

    def room_members(self, room: str) -> list[Connection]:
        return [self._conns[i] for i in self._rooms.get(room, ()) if i in self._conns]

    @property
    def connection_count(self) -> int:
        return len(self._conns)

    # ------------------------------------------------------------ gửi
    async def publish(self, event: RealtimeEvent) -> int:
        targets: dict[int, Connection] = {}
        for room in event.rooms:
            for c in self.room_members(room):
                targets[c.conn_id] = c
        msg = event.message()
        dead = []
        for c in targets.values():
            try:
                await c.websocket.send_json(msg)
            except Exception:  # kết nối đã rớt
                dead.append(c)
        for c in dead:
            self.unregister(c)
        return len(targets) - len(dead)

    def publish_threadsafe(self, event: RealtimeEvent) -> None:
        if self.loop is None or self.loop.is_closed():
            log.warning("ws_no_loop", ev=event.event)
            return
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is self.loop:
            self.loop.create_task(self.publish(event))
        else:
            asyncio.run_coroutine_threadsafe(self.publish(event), self.loop)

    async def close_employee(self, employee_id: int, code: int = 4401, reason: str = "session revoked") -> None:
        for c in self.connections_of(employee_id):
            try:
                await c.websocket.close(code=code, reason=reason)
            except Exception:
                pass
            self.unregister(c)


manager = ConnectionManager()

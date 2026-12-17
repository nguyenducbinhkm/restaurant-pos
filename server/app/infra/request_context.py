"""Ngữ cảnh theo request (request_id, user_id) dùng cho log có cấu trúc và JSON Envelope."""
from __future__ import annotations

from contextvars import ContextVar

_request_id: ContextVar[str] = ContextVar("request_id", default="-")
_user_id: ContextVar[int | None] = ContextVar("user_id", default=None)


def get_request_id() -> str:
    return _request_id.get()


def set_request_id(value: str) -> None:
    _request_id.set(value)


def get_user_id() -> int | None:
    return _user_id.get()


def set_user_id(value: int | None) -> None:
    _user_id.set(value)

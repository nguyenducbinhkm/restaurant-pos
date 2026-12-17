"""Chống ghi trùng bằng X-Idempotency-Key (NFR-REL-02) — dùng cho UC-08 (gửi món) & UC-15 (thanh toán).

Cơ chế: khóa UUID v4 được lưu vào cột UNIQUE (`order_tickets.idempotency_key`,
`payment_transactions.idempotency_key`).
  * Lần gửi lại với cùng khóa → trả lại bản ghi cũ (HTTP 200) thay vì tạo mới.
  * Hai yêu cầu cùng khóa chạy song song → chỉ 1 INSERT thành công; yêu cầu còn lại bắt
    IntegrityError, rollback rồi đọc lại bản ghi đã có.
"""
from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Any, TypeVar

from fastapi import Header
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.infra.errors import BadRequestError

M = TypeVar("M")


def require_idempotency_key(
    x_idempotency_key: str = Header(..., alias="X-Idempotency-Key", description="UUID v4 duy nhất cho mỗi lần bấm"),
) -> str:
    try:
        return str(uuid.UUID(x_idempotency_key))
    except ValueError as exc:
        raise BadRequestError("X-Idempotency-Key phải là UUID hợp lệ.", code="ERR_INVALID_IDEMPOTENCY_KEY") from exc


class IdempotencyGuard:
    @staticmethod
    def find_existing(session: Session, model: type[M], key: str) -> M | None:
        return session.scalar(select(model).where(model.idempotency_key == key))  # type: ignore[attr-defined]

    @staticmethod
    def run(session: Session, model: type[M], key: str, create: Callable[[], M]) -> tuple[M, bool]:
        """Trả (bản_ghi, created). `create` chỉ được gọi khi khóa chưa tồn tại.

        `create` phải flush bản ghi có idempotency_key = key; nếu trùng khóa do chạy song song
        thì giao dịch hiện tại bị rollback và bản ghi đã có được trả về (created = False).
        """
        existing = IdempotencyGuard.find_existing(session, model, key)
        if existing is not None:
            return existing, False
        try:
            obj = create()
            session.flush()
            return obj, True
        except IntegrityError as exc:
            if "idempotency" not in str(exc.orig).lower():
                raise
            session.rollback()
            existing = IdempotencyGuard.find_existing(session, model, key)
            if existing is None:
                raise
            return existing, False


def is_duplicate_key_error(exc: Any, key_name: str) -> bool:
    return isinstance(exc, IntegrityError) and key_name in str(exc.orig)

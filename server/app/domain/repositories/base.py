"""BaseRepository[T] — CRUD + phân trang dùng chung (Lesson10 Mục 2.2, tách truy vấn khỏi Entity)."""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Generic, TypeVar

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.infra.errors import NotFoundError

T = TypeVar("T")


class BaseRepository(Generic[T]):
    model: type[T]
    not_found_message = "Không tìm thấy dữ liệu yêu cầu."

    def __init__(self, session: Session) -> None:
        self.session = session

    def get(self, pk: Any, *, for_update: bool = False) -> T | None:
        if for_update:
            pk_col = list(self.model.__table__.primary_key.columns)[0]  # type: ignore[attr-defined]
            return self.session.scalar(select(self.model).where(pk_col == pk).with_for_update())
        return self.session.get(self.model, pk)

    def get_or_404(self, pk: Any, *, for_update: bool = False) -> T:
        obj = self.get(pk, for_update=for_update)
        if obj is None:
            raise NotFoundError(self.not_found_message, details={"id": pk})
        return obj

    def list(self, *conditions: Any, order_by: Any = None, limit: int | None = None, offset: int = 0) -> Sequence[T]:
        stmt = select(self.model).where(*conditions)
        if order_by is not None:
            stmt = stmt.order_by(order_by)
        if limit is not None:
            stmt = stmt.limit(limit).offset(offset)
        return self.session.scalars(stmt).all()

    def count(self, *conditions: Any) -> int:
        return self.session.scalar(select(func.count()).select_from(self.model).where(*conditions)) or 0

    def add(self, obj: T) -> T:
        self.session.add(obj)
        self.session.flush()
        return obj

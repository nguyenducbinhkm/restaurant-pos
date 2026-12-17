"""Kết nối MySQL (SQLAlchemy 2.0 + PyMySQL) và Unit of Work.

Quy ước giao dịch (NFR-REL-02, Lesson10 Mục 6 — Transaction management):
  * Mỗi request nghiệp vụ dùng đúng 1 `UnitOfWork` = 1 giao dịch InnoDB (READ COMMITTED).
  * Service ghi sự kiện realtime vào `uow.publish(...)`; sự kiện CHỈ được phát sau khi commit
    thành công — rollback thì bỏ toàn bộ sự kiện (không báo "đã xong" khi dữ liệu chưa lưu).
"""
from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import TYPE_CHECKING, Any

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings

if TYPE_CHECKING:
    from app.infra.subsystems.realtime.events import RealtimeEvent


def build_engine(url: str | None = None) -> Engine:
    settings = get_settings()
    engine = create_engine(
        url or settings.database_url,
        pool_size=10,
        max_overflow=20,
        pool_pre_ping=True,
        pool_recycle=3600,
        isolation_level="READ COMMITTED",
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _set_session_tz(dbapi_conn, _record):  # mọi kết nối dùng giờ Việt Nam
        with dbapi_conn.cursor() as cur:
            cur.execute(f"SET time_zone = '{settings.app_timezone}'")

    return engine


engine = build_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class UnitOfWork:
    """Một giao dịch nghiệp vụ + hàng đợi sự kiện phát sau commit."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self._events: list[RealtimeEvent] = []
        self._after_commit: list[Callable[[], Any]] = []

    def publish(self, event: RealtimeEvent) -> None:
        self._events.append(event)

    def after_commit(self, fn: Callable[[], Any]) -> None:
        """Việc phụ chạy sau commit (vd: in hóa đơn — lỗi máy in không làm hủy giao dịch tiền)."""
        self._after_commit.append(fn)

    def commit(self) -> None:
        self.session.commit()
        events, self._events = self._events, []
        hooks, self._after_commit = self._after_commit, []
        if events:
            from app.infra.subsystems.registry import get_broadcaster

            get_broadcaster().publish_many(events)
        for fn in hooks:
            fn()

    def rollback(self) -> None:
        self.session.rollback()
        self._events.clear()
        self._after_commit.clear()


def get_session() -> Iterator[Session]:
    """Dependency FastAPI cho thao tác chỉ đọc."""
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def get_uow() -> Iterator[UnitOfWork]:
    """Dependency FastAPI cho thao tác ghi.

    Service PHẢI gọi `uow.commit()` tường minh khi kết thúc nghiệp vụ (trước khi trả response).
    Phần chưa commit (do lỗi hoặc quên commit) luôn bị rollback khi đóng phiên.
    """
    session = SessionLocal()
    uow = UnitOfWork(session)
    try:
        yield uow
    finally:
        if session.in_transaction():
            uow.rollback()
        session.close()


def ping_database() -> bool:
    with engine.connect() as conn:
        return conn.execute(text("SELECT 1")).scalar() == 1

"""Đồng hồ hệ thống có thể thay thế (giờ Việt Nam, naive datetime khớp cột DATETIME).

Mọi nghiệp vụ phụ thuộc thời gian (khóa bàn 60 phút, No-show, khóa đăng nhập 5 phút, đồng hồ KDS)
phải gọi `clock.now()` thay vì `datetime.now()` để test có thể "tua" thời gian.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

VN_TZ = timezone(timedelta(hours=7))


class Clock:
    def __init__(self) -> None:
        self._offset = timedelta(0)
        self._frozen: datetime | None = None

    def now(self) -> datetime:
        """Giờ Việt Nam hiện tại, bỏ tzinfo (CSDL lưu DATETIME theo +07:00), làm tròn giây."""
        base = self._frozen or datetime.now(VN_TZ).replace(tzinfo=None)
        return (base + self._offset).replace(microsecond=0)

    # --- chỉ dùng cho test / môi trường dev ---
    def freeze(self, at: datetime) -> None:
        self._frozen, self._offset = at, timedelta(0)

    def advance(self, delta: timedelta) -> None:
        self._offset += delta

    def reset(self) -> None:
        self._frozen, self._offset = None, timedelta(0)


clock = Clock()


def iso(dt: datetime | None) -> str | None:
    """Định dạng ISO-8601 kèm múi giờ +07:00 cho JSON (NFR-CONS-02)."""
    return None if dt is None else dt.replace(tzinfo=VN_TZ).isoformat()

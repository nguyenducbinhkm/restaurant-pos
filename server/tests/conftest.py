"""Hạ tầng kiểm thử: chạy trên CSDL MySQL dev, mỗi test nằm trong 1 giao dịch bị ROLLBACK khi kết thúc.

* Mọi `commit()` của ứng dụng trong test chỉ là giải phóng SAVEPOINT ⇒ không để lại dữ liệu.
* Broadcaster thật được thay bằng `RecordingBroadcaster` để kiểm tra sự kiện phát sau commit.
* bcrypt cost giảm xuống 4 để test chạy nhanh (môi trường thật dùng 12).
"""
from __future__ import annotations

import os
from collections.abc import Iterator

import pytest

os.environ.setdefault("SCHEDULER_ENABLED", "false")   # không chạy tác vụ nền thật trên CSDL dev khi test
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app import db
from app.config import get_settings
from app.domain.enums import RoleId
from app.domain.models import Employee
from app.infra.clock import clock
from app.infra.security import hash_password
from app.infra.subsystems import registry
from app.infra.subsystems.realtime.broadcaster import RecordingBroadcaster

TEST_PASSWORD = "Test@1234"


@pytest.fixture(scope="session", autouse=True)
def _fast_bcrypt():
    s = get_settings()
    old = s.bcrypt_cost
    s.bcrypt_cost = 4
    yield
    s.bcrypt_cost = old


@pytest.fixture()
def connection():
    conn = db.engine.connect()
    trans = conn.begin()
    try:
        yield conn
    finally:
        trans.rollback()
        conn.close()


@pytest.fixture()
def session_factory(connection, monkeypatch):
    factory = sessionmaker(bind=connection, autoflush=False, expire_on_commit=False,
                           join_transaction_mode="create_savepoint")
    monkeypatch.setattr(db, "SessionLocal", factory)
    return factory


@pytest.fixture()
def session(session_factory) -> Iterator[Session]:
    s = session_factory()
    try:
        yield s
    finally:
        s.close()


@pytest.fixture()
def uow(session) -> db.UnitOfWork:
    return db.UnitOfWork(session)


@pytest.fixture(autouse=True)
def recorder() -> Iterator[RecordingBroadcaster]:
    rec = RecordingBroadcaster()
    old = registry.set_broadcaster(rec)
    yield rec
    registry.set_broadcaster(old)


@pytest.fixture(autouse=True)
def _reset_clock():
    clock.reset()
    yield
    clock.reset()


@pytest.fixture()
def client(session_factory) -> Iterator[TestClient]:
    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture()
def make_employee(session):
    """Tạo nhân viên thử nghiệm (mật khẩu TEST_PASSWORD) — bị rollback sau test."""
    counter = {"n": 0}

    def _make(role: RoleId, **kw) -> Employee:
        counter["n"] += 1
        emp = Employee(username=kw.pop("username", f"t_{role.value.lower()}_{counter['n']}"),
                       password_hash=hash_password(TEST_PASSWORD), full_name=kw.pop("full_name", f"Test {role.value}"),
                       role_id=role.value, **kw)
        session.add(emp)
        session.commit()
        return emp

    return _make


@pytest.fixture()
def login(client):
    def _login(username: str, password: str = TEST_PASSWORD, device_id: str = "TEST-DEVICE"):
        return client.post("/api/v1/auth/login", json={"username": username, "password": password,
                                                        "device_id": device_id})

    return _login


@pytest.fixture()
def auth_header(login):
    def _hdr(emp: Employee) -> dict[str, str]:
        r = login(emp.username)
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['data']['access_token']}"}

    return _hdr


@pytest.fixture(autouse=True)
def printer(tmp_path, monkeypatch):
    """Máy in giả lập ghi vào thư mục tạm của test (không làm bẩn printouts/)."""
    from app.infra.subsystems.printing.adapters import MockPrinterAdapter

    p = MockPrinterAdapter(tmp_path / "printouts")
    monkeypatch.setattr(registry, "get_printer", lambda: p)
    return p


@pytest.fixture()
def evening_shift(session) -> int:
    """Đóng băng đồng hồ 18:00 hôm nay và bảo đảm có 'Ca tối' 17:00–23:00 (tạo trong giao dịch test nếu thiếu).
    Lịch đặt mẫu được dời sang hôm nay: A03+A04 lúc 19:00 (đã vào cửa sổ khóa 60p), A07 lúc 20:30."""
    from datetime import datetime, timedelta

    from sqlalchemy import select

    from app.domain.models import Reservation, Shift

    today = datetime.now().date()
    clock.freeze(datetime.combine(today, datetime.min.time()).replace(hour=18))
    shift = session.scalar(select(Shift).where(Shift.shift_date == today, Shift.shift_name == "Ca tối"))
    if shift is None:
        start = datetime.combine(today, datetime.min.time()).replace(hour=17)
        shift = Shift(shift_date=today, shift_name="Ca tối", start_time=start, end_time=start + timedelta(hours=6))
        session.add(shift)
    for r in session.scalars(select(Reservation)):
        r.arrival_time = datetime.combine(today, r.arrival_time.time())
        if r.expected_end_time:
            r.expected_end_time = datetime.combine(today, r.expected_end_time.time())
    session.commit()
    return shift.shift_id

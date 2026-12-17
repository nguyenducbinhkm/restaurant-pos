"""ORM khớp CSDL · State guard (STATE_01..08) · Trigger nhật ký bất biến · Idempotency."""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import OperationalError

from app.domain import state_guards as sg
from app.domain.enums import (
    AuditAction,
    DiningTableStatus,
    OrderItemStatus,
    RoleId,
    TableOrderStatus,
    TicketType,
)
from app.domain.models import Base, DiningTable, OrderTicket, TableOrder
from app.infra.audit import AuditLogService
from app.infra.clock import clock
from app.infra.errors import ConflictError
from app.infra.idempotency import IdempotencyGuard


def test_orm_matches_database(connection):
    insp = inspect(connection)
    db_tables = set(insp.get_table_names()) - {"alembic_version"}
    assert db_tables == set(Base.metadata.tables), "ORM và schema.sql phải có đúng 29 bảng giống nhau"
    assert len(db_tables) == 29
    for name in db_tables:
        db_cols = {c["name"] for c in insp.get_columns(name)}
        assert db_cols == set(Base.metadata.tables[name].c.keys()), name


# ------------------------------------------------------------------ State guard (thuần logic)
@pytest.mark.parametrize("machine,src,dst,ok", [
    (sg.ORDER_ITEM, OrderItemStatus.CHO_CHE_BIEN, OrderItemStatus.DA_HUY, True),
    (sg.ORDER_ITEM, OrderItemStatus.DANG_CHUAN_BI, OrderItemStatus.DA_HUY, False),   # UC-10: đã làm thì khóa hủy
    (sg.ORDER_ITEM, OrderItemStatus.CHO_CHE_BIEN, OrderItemStatus.SAN_SANG, False),  # phải qua Đang chuẩn bị
    (sg.DINING_TABLE, DiningTableStatus.CHO_THANH_TOAN, DiningTableStatus.CHO_DON, True),
    (sg.DINING_TABLE, DiningTableStatus.CO_KHACH, DiningTableStatus.CHO_DON, True),   # chuyển bàn đã bày đồ
    (sg.DINING_TABLE, DiningTableStatus.CHO_DON, DiningTableStatus.CO_KHACH, False),  # phải dọn xong (Trống) trước
    (sg.TABLE_ORDER, TableOrderStatus.PAID, TableOrderStatus.OPEN, False),
])
def test_transition_rules(machine, src, dst, ok):
    assert machine.allows(src, dst) is ok
    if not ok:
        with pytest.raises(ConflictError):
            sg.assert_transition(machine, src, dst)


def test_all_machines_cover_32_states():
    states = set()
    for m in sg.ALL_MACHINES:
        for a, b in m.transitions:
            states.update({(m.name, a), (m.name, b)})
        states.update((m.name, s) for s in m.initial)
    assert len(states) == 32


def test_guarded_update_optimistic_lock(session):
    table = session.scalar(select(DiningTable).where(DiningTable.table_number == "A01"))
    assert table.status == DiningTableStatus.TRONG
    v = table.version
    sg.guarded_update(session, DiningTable, table.table_id, sg.DINING_TABLE, [DiningTableStatus.TRONG],
                      DiningTableStatus.CO_KHACH, expected_version=v)
    session.refresh(table)
    assert (table.status, table.version) == (DiningTableStatus.CO_KHACH, v + 1)
    # Người thứ hai thao tác với version cũ ⇒ 409 (NFR-REL-03)
    with pytest.raises(ConflictError) as exc:
        sg.guarded_update(session, DiningTable, table.table_id, sg.DINING_TABLE, [DiningTableStatus.TRONG],
                          DiningTableStatus.CO_KHACH, expected_version=v, code="ERR_TABLE_VERSION_MISMATCH")
    assert exc.value.code == "ERR_TABLE_VERSION_MISMATCH"


# ------------------------------------------------------------------ Nhật ký kiểm toán bất biến
def test_audit_log_is_append_only(session, make_employee):
    mgr = make_employee(RoleId.MANAGER)
    entry = AuditLogService.write_immutable(session, AuditAction.CONFIG_CHANGED, target_entity="system_configs",
                                            target_id=1, actor_id=mgr.employee_id,
                                            before={"vat_rate": 8}, after={"vat_rate": 10}, reason="Thử nghiệm")
    rows, total = AuditLogService.query(session, action=AuditAction.CONFIG_CHANGED, actor_id=mgr.employee_id)
    assert total == 1 and rows[0].after_value == {"vat_rate": 10}
    # Tài khoản ứng dụng bị chặn ngay ở lớp quyền (grants.sql); trigger là lớp bảo vệ thứ hai cho tài khoản khác
    with pytest.raises(OperationalError, match="command denied|bat bien"):
        session.execute(text("UPDATE audit_logs SET reason='x' WHERE log_id=:i"), {"i": entry.log_id})


# ------------------------------------------------------------------ Idempotency
def _open_order(session, waiter_id: int) -> TableOrder:
    order = TableOrder(order_code=f"ORD-T-{uuid.uuid4().hex[:8]}", shift_id=2, opened_by=waiter_id,
                       guest_count=2, opened_at=clock.now())
    session.add(order)
    session.flush()
    return order


def test_idempotency_returns_existing_record(session, make_employee):
    waiter = make_employee(RoleId.WAITER)
    order = _open_order(session, waiter.employee_id)
    key = str(uuid.uuid4())
    calls = {"n": 0}

    def create():
        calls["n"] += 1
        t = OrderTicket(order_id=order.order_id, ticket_number=f"T{calls['n']:03d}", ticket_type=TicketType.INITIAL,
                        created_by=waiter.employee_id, sent_at=clock.now(), idempotency_key=key)
        session.add(t)
        return t

    first, created1 = IdempotencyGuard.run(session, OrderTicket, key, create)
    second, created2 = IdempotencyGuard.run(session, OrderTicket, key, create)
    assert created1 is True and created2 is False
    assert first.ticket_id == second.ticket_id and calls["n"] == 1

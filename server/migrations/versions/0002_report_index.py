"""Chỉ mục báo cáo doanh thu theo khoảng ngày (UC-20, GĐ11 — NFR-PERF-04).

Revision ID: 0002_report_index
Revises: 0001_baseline
Create Date: 2026-12-17

CSDL tạo mới bằng scripts/init_db.ps1 đã có sẵn chỉ mục (schema.sql) ⇒ migration kiểm tra tồn tại trước khi tạo.
"""
import sqlalchemy as sa
from alembic import op

revision = "0002_report_index"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None

NAME = "ix_pay_status_paid"


def _exists() -> bool:
    bind = op.get_bind()
    return bool(bind.execute(sa.text(
        "SELECT COUNT(*) FROM information_schema.statistics WHERE table_schema = DATABASE() "
        "AND table_name = 'payment_transactions' AND index_name = :n"), {"n": NAME}).scalar())


def upgrade() -> None:
    if not _exists():
        op.create_index(NAME, "payment_transactions", ["status", "paid_at"])


def downgrade() -> None:
    if _exists():
        op.drop_index(NAME, table_name="payment_transactions")

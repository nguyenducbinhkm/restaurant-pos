"""Lược đồ gốc 29 bảng — tạo bởi database/schema.sql + triggers.sql (Giai đoạn 1).

Revision ID: 0001_baseline
Revises:
Create Date: 2026-12-16
"""
revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Lược đồ gốc được dựng bằng scripts/init_db.ps1; migration này chỉ dùng để `alembic stamp`.
    pass


def downgrade() -> None:
    pass

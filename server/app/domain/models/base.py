"""Lớp nền ORM và kiểu cột dùng chung."""
from __future__ import annotations

from decimal import Decimal
from enum import Enum
from typing import Annotated

from sqlalchemy import BigInteger, Numeric, text
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.mysql import BIGINT
from sqlalchemy.orm import DeclarativeBase, mapped_column

# Khóa chính / khóa ngoại BIGINT UNSIGNED
PK_TYPE = BIGINT(unsigned=True).with_variant(BigInteger(), "sqlite")
NOW = text("CURRENT_TIMESTAMP")                          # giá trị mặc định do MySQL sinh
Money = Annotated[Decimal, mapped_column(Numeric(12, 0))]   # tiền VND số nguyên


def enum_col(enum_cls: type[Enum]) -> SAEnum:
    """Cột ENUM MySQL lưu đúng giá trị chuỗi của StrEnum."""
    return SAEnum(
        enum_cls,
        values_callable=lambda e: [m.value for m in e],
        native_enum=True,
        validate_strings=True,
        create_constraint=False,
    )


class Base(DeclarativeBase):
    pass

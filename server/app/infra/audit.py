"""AuditLogService — nhật ký kiểm toán bất biến (NFR-FUNC-02).

Chỉ có 2 hành vi: GHI (`write_immutable`) và ĐỌC (`query`). Không tồn tại hàm sửa/xóa;
CSDL còn chặn thêm bằng trigger và quyền INSERT/SELECT của tài khoản ứng dụng.
Ghi trong cùng giao dịch với thao tác nghiệp vụ ⇒ thao tác rollback thì nhật ký cũng không được ghi.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from decimal import Decimal
from enum import Enum
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.enums import AuditAction
from app.domain.models import AuditLog


def _jsonable(value: Any) -> Any:
    """Chuyển Decimal/datetime/Enum về kiểu JSON để lưu ảnh chụp trước/sau."""
    return json.loads(json.dumps(value, default=lambda o: (
        int(o) if isinstance(o, Decimal) and o == o.to_integral_value() else
        float(o) if isinstance(o, Decimal) else
        o.isoformat() if isinstance(o, (datetime, date)) else
        o.value if isinstance(o, Enum) else str(o)
    ), ensure_ascii=False))


class AuditLogService:
    @staticmethod
    def write_immutable(
        session: Session,
        action: AuditAction,
        *,
        target_entity: str,
        target_id: Any,
        actor_id: int,
        approver_id: int | None = None,
        before: dict[str, Any] | None = None,
        after: dict[str, Any] | None = None,
        reason: str | None = None,
    ) -> AuditLog:
        entry = AuditLog(
            action_type=action,
            target_entity=target_entity,
            target_id=str(target_id),
            actor_id=actor_id,
            approver_id=approver_id,
            before_value=_jsonable(before) if before is not None else None,
            after_value=_jsonable(after) if after is not None else None,
            reason=reason,
        )
        session.add(entry)
        session.flush()
        return entry

    @staticmethod
    def query(
        session: Session,
        *,
        action: AuditAction | None = None,
        actor_id: int | None = None,
        from_date: date | None = None,
        to_date: date | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[AuditLog], int]:
        conds = []
        if action:
            conds.append(AuditLog.action_type == action)
        if actor_id:
            conds.append(AuditLog.actor_id == actor_id)
        if from_date:
            conds.append(AuditLog.timestamp >= datetime.combine(from_date, datetime.min.time()))
        if to_date:
            conds.append(AuditLog.timestamp < datetime.combine(to_date + timedelta(days=1), datetime.min.time()))
        total = session.scalar(select(func.count()).select_from(AuditLog).where(*conds)) or 0
        rows = session.scalars(
            select(AuditLog).where(*conds).order_by(AuditLog.log_id.desc()).limit(limit).offset(offset)
        ).all()
        return list(rows), total

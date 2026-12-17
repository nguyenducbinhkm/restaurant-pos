"""Tầng Repository / QueryService — tách mọi truy vấn find…/aggregate… khỏi ORM Entity (Lesson10 Mục 5.2).

Giai đoạn 2 cài đặt BaseRepository và các repository nền (nhân sự, phiên, ca, phân công, cấu hình);
các repository nghiệp vụ còn lại (bàn, đặt bàn, gọi món, KDS, hóa đơn, thanh toán, báo cáo) được bổ sung
trong lát cắt tương ứng của Giai đoạn 4–10.
"""
from app.domain.repositories.base import BaseRepository
from app.domain.repositories.catalog_repo import (
    BUSY_TABLE_STATUSES,
    AreaRepository,
    DiningTableRepository,
    MenuCategoryRepository,
    MenuItemRepository,
    PromotionRepository,
)
from app.domain.repositories.order_repo import ReservationLookupRepository, TableOrderRepository
from app.domain.repositories.staff_repo import (
    EmployeeRepository,
    ShiftAssignmentRepository,
    ShiftRepository,
    SystemConfigRepository,
    UserSessionRepository,
)

__all__ = [
    "BaseRepository", "EmployeeRepository", "UserSessionRepository", "ShiftRepository",
    "ShiftAssignmentRepository", "SystemConfigRepository", "MenuCategoryRepository", "MenuItemRepository",
    "PromotionRepository", "AreaRepository", "DiningTableRepository", "BUSY_TABLE_STATUSES",
    "TableOrderRepository", "ReservationLookupRepository",
]

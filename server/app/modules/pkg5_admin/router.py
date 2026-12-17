"""PKG-5 · Quản trị & Thống kê — Router (UC-17, UC-18, UC-19; UC-20 ở Giai đoạn 10).

Phân quyền theo Design_KiemSoat_PhanQuyen_RBAC Mục 1.2–1.3: chỉ Quản lý được ghi; các vai trò khác
chỉ đọc phần cần cho công việc (thực đơn, sơ đồ khu/bàn, cấu hình, khuyến mãi cho Thu ngân).
"""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, File, Query, Response, UploadFile
from fastapi.concurrency import run_in_threadpool

from app.db import UnitOfWork, get_uow
from app.domain.enums import EmployeeStatus, RoleId, StationId
from app.infra.clock import clock
from app.infra.responses import Envelope, ok
from app.infra.security import ALL_ROLES, CurrentUser, require_roles
from app.infra.subsystems.registry import get_report_exporter
from app.modules.pkg5_admin.account_service import AccountService
from app.modules.pkg5_admin.floor_service import FloorService
from app.modules.pkg5_admin.menu_image_service import MenuImageService
from app.modules.pkg5_admin.menu_service import MenuService
from app.modules.pkg5_admin.report_service import ReportService
from app.modules.pkg5_admin.schemas import (
    AreaIn,
    AreaOut,
    AreaPatch,
    CategoryIn,
    CategoryOut,
    EmployeeCreate,
    EmployeeOut,
    EmployeePatch,
    EmployeeStatusIn,
    FloorLayoutIn,
    MenuDisableResult,
    MenuItemIn,
    MenuItemOut,
    MenuItemPatch,
    PasswordResetIn,
    PromotionIn,
    PromotionOut,
    PromotionPatch,
    RoleOut,
    ShiftAssignmentsIn,
    ShiftAssignmentsOut,
    ShiftIn,
    ShiftOut,
    SystemConfigOut,
    SystemConfigPatch,
    TableIn,
    TableOut,
    TablePatch,
)

router = APIRouter(prefix="/admin", tags=["PKG-5 · Quản trị & Thống kê"])

R = RoleId
MANAGER = require_roles(R.MANAGER)
STAFF_FLOOR = require_roles(R.RECEPTIONIST, R.WAITER, R.CASHIER, R.MANAGER)
ANY = require_roles(*ALL_ROLES)


# ================================================================ UC-17 — Thực đơn & khuyến mãi
@router.get("/menu-categories", response_model=Envelope[list[CategoryOut]], summary="UC-17 · Danh mục món")
def list_categories(_: CurrentUser = Depends(ANY), uow: UnitOfWork = Depends(get_uow)):
    return ok(MenuService(uow).list_categories())


@router.post("/menu-categories", response_model=Envelope[CategoryOut], status_code=201, summary="UC-17 A1 · Thêm danh mục")
def create_category(body: CategoryIn, _: CurrentUser = Depends(MANAGER), uow: UnitOfWork = Depends(get_uow)):
    return ok(MenuService(uow).save_category(body))


@router.put("/menu-categories/{category_id}", response_model=Envelope[CategoryOut], summary="UC-17 A1 · Sửa danh mục")
def update_category(category_id: int, body: CategoryIn, _: CurrentUser = Depends(MANAGER),
                    uow: UnitOfWork = Depends(get_uow)):
    return ok(MenuService(uow).save_category(body, category_id))


@router.get("/menu-items", response_model=Envelope[list[MenuItemOut]], summary="UC-17 · Tra cứu thực đơn")
def list_menu_items(
    q: str | None = None,
    category_id: int | None = None,
    station_id: StationId | None = None,
    status: str | None = Query(None, pattern="^(SELLING|OUT_OF_STOCK|DISABLED)$"),
    _: CurrentUser = Depends(ANY),
    uow: UnitOfWork = Depends(get_uow),
):
    return ok(MenuService(uow).list_items(q=q, category_id=category_id,
                                          station_id=station_id.value if station_id else None, status=status))


@router.post("/menu-items", response_model=Envelope[MenuItemOut], status_code=201, summary="UC-17 · Thêm món")
def create_menu_item(body: MenuItemIn, _: CurrentUser = Depends(MANAGER), uow: UnitOfWork = Depends(get_uow)):
    return ok(MenuService(uow).create_item(body))


@router.patch("/menu-items/{menu_item_id}", response_model=Envelope[MenuItemOut],
              summary="UC-17 · Sửa món / đổi giá (giữ giá đã chốt của bàn đang mở)")
def update_menu_item(menu_item_id: int, body: MenuItemPatch, user: CurrentUser = Depends(MANAGER),
                     uow: UnitOfWork = Depends(get_uow)):
    return ok(MenuService(uow).update_item(menu_item_id, body, user))


@router.delete("/menu-items/{menu_item_id}", response_model=Envelope[MenuDisableResult],
               summary="UC-17 A2 · Ngừng bán (ẩn mềm nếu đã từng bán, xóa nếu chưa)")
def disable_menu_item(menu_item_id: int, user: CurrentUser = Depends(MANAGER), uow: UnitOfWork = Depends(get_uow)):
    return ok(MenuService(uow).disable_or_delete_item(menu_item_id, user))


@router.get("/promotions", response_model=Envelope[list[PromotionOut]], summary="UC-17 · Danh sách khuyến mãi")
def list_promotions(_: CurrentUser = Depends(require_roles(R.MANAGER, R.CASHIER)), uow: UnitOfWork = Depends(get_uow)):
    return ok(MenuService(uow).list_promotions())


@router.post("/promotions", response_model=Envelope[PromotionOut], status_code=201, summary="UC-17 · Tạo khuyến mãi")
def create_promotion(body: PromotionIn, user: CurrentUser = Depends(MANAGER), uow: UnitOfWork = Depends(get_uow)):
    return ok(MenuService(uow).create_promotion(body, user))


@router.patch("/promotions/{promotion_id}", response_model=Envelope[PromotionOut], summary="UC-17 · Sửa / bật tắt khuyến mãi")
def update_promotion(promotion_id: int, body: PromotionPatch, _: CurrentUser = Depends(MANAGER),
                     uow: UnitOfWork = Depends(get_uow)):
    return ok(MenuService(uow).update_promotion(promotion_id, body))


# ================================================================ UC-18 — Khu vực, bàn, ca, phân công, cấu hình
@router.get("/floor-map", response_model=Envelope[list[AreaOut]], summary="UC-18 · Khu vực & bàn (cấu trúc sơ đồ)")
def floor_map(include_inactive: bool = False, user: CurrentUser = Depends(STAFF_FLOOR),
              uow: UnitOfWork = Depends(get_uow)):
    return ok(FloorService(uow).floor_map(include_inactive=include_inactive and user.role == R.MANAGER))


@router.post("/areas", response_model=Envelope[AreaOut], status_code=201, summary="UC-18 A1 · Thêm khu vực")
def create_area(body: AreaIn, _: CurrentUser = Depends(MANAGER), uow: UnitOfWork = Depends(get_uow)):
    return ok(FloorService(uow).create_area(body))


@router.patch("/areas/{area_id}", response_model=Envelope[AreaOut], summary="UC-18 A1 · Sửa / ngừng dùng khu vực")
def update_area(area_id: int, body: AreaPatch, _: CurrentUser = Depends(MANAGER), uow: UnitOfWork = Depends(get_uow)):
    return ok(FloorService(uow).update_area(area_id, body))


@router.post("/tables", response_model=Envelope[TableOut], status_code=201, summary="UC-18 A1 · Thêm bàn")
def create_table(body: TableIn, _: CurrentUser = Depends(MANAGER), uow: UnitOfWork = Depends(get_uow)):
    return ok(FloorService(uow).create_table(body))


@router.patch("/tables/{table_id}", response_model=Envelope[TableOut],
              summary="UC-18 A1 · Sửa / ẩn bàn (chặn khi bàn đang bận — E1)")
def update_table(table_id: int, body: TablePatch, _: CurrentUser = Depends(MANAGER), uow: UnitOfWork = Depends(get_uow)):
    return ok(FloorService(uow).update_table(table_id, body))


@router.put("/floor-layout", response_model=Envelope[dict], summary="UC-18 · Lưu vị trí bàn trên sơ đồ (kéo thả)")
def save_floor_layout(body: FloorLayoutIn, _: CurrentUser = Depends(MANAGER), uow: UnitOfWork = Depends(get_uow)):
    return ok(FloorService(uow).save_layout(body))


@router.get("/shifts", response_model=Envelope[list[ShiftOut]], summary="UC-18 · Danh sách ca theo ngày")
def list_shifts(day: date | None = Query(None, alias="date"), _: CurrentUser = Depends(STAFF_FLOOR),
                uow: UnitOfWork = Depends(get_uow)):
    return ok(FloorService(uow).list_shifts(day or clock.now().date()))


@router.post("/shifts", response_model=Envelope[ShiftOut], status_code=201, summary="UC-18 · Tạo ca làm việc")
def create_shift(body: ShiftIn, _: CurrentUser = Depends(MANAGER), uow: UnitOfWork = Depends(get_uow)):
    return ok(FloorService(uow).create_shift(body))


@router.get("/shift-assignments", response_model=Envelope[ShiftAssignmentsOut], summary="UC-18 · Phân công khu vực của ca")
def get_shift_assignments(shift_id: int, _: CurrentUser = Depends(MANAGER), uow: UnitOfWork = Depends(get_uow)):
    return ok(FloorService(uow).get_assignments(shift_id))


@router.put("/shift-assignments", response_model=Envelope[ShiftAssignmentsOut],
            summary="UC-18 · Lưu phân công Chạy bàn ↔ khu vực theo ca")
def save_shift_assignments(body: ShiftAssignmentsIn, user: CurrentUser = Depends(MANAGER),
                           uow: UnitOfWork = Depends(get_uow)):
    return ok(FloorService(uow).save_assignments(body, user))


@router.get("/system-configs", response_model=Envelope[SystemConfigOut], summary="UC-18 · Tham số cấu hình hiện hành")
def get_system_config(_: CurrentUser = Depends(ANY), uow: UnitOfWork = Depends(get_uow)):
    return ok(FloorService(uow).get_config())


@router.patch("/system-configs", response_model=Envelope[SystemConfigOut],
              summary="UC-18 A3 · Sửa VAT, khóa bàn 60p, No-show, ngưỡng KDS (không cần khởi động lại)")
def update_system_config(body: SystemConfigPatch, user: CurrentUser = Depends(MANAGER),
                         uow: UnitOfWork = Depends(get_uow)):
    return ok(FloorService(uow).update_config(body, user))


# ================================================================ UC-19 — Tài khoản & phân quyền
@router.get("/roles", response_model=Envelope[list[RoleOut]], summary="UC-19 · 5 vai trò RBAC")
def list_roles(_: CurrentUser = Depends(MANAGER), uow: UnitOfWork = Depends(get_uow)):
    return ok(AccountService(uow).list_roles())


@router.get("/employees", response_model=Envelope[list[EmployeeOut]], summary="UC-19 · Danh sách nhân viên")
def list_employees(q: str | None = None, role_id: RoleId | None = None, status: EmployeeStatus | None = None,
                   _: CurrentUser = Depends(MANAGER), uow: UnitOfWork = Depends(get_uow)):
    return ok(AccountService(uow).list_employees(q=q, role_id=role_id.value if role_id else None,
                                                 status=status.value if status else None))


@router.post("/employees", response_model=Envelope[EmployeeOut], status_code=201, summary="UC-19 · Tạo tài khoản")
def create_employee(body: EmployeeCreate, user: CurrentUser = Depends(MANAGER), uow: UnitOfWork = Depends(get_uow)):
    return ok(AccountService(uow).create(body, user))


@router.patch("/employees/{employee_id}", response_model=Envelope[EmployeeOut], summary="UC-19 A1 · Sửa thông tin / đổi vai trò")
def update_employee(employee_id: int, body: EmployeePatch, user: CurrentUser = Depends(MANAGER),
                    uow: UnitOfWork = Depends(get_uow)):
    return ok(AccountService(uow).update(employee_id, body, user))


@router.patch("/employees/{employee_id}/status", response_model=Envelope[EmployeeOut],
              summary="UC-19 A2 · Khóa / mở khóa (thu hồi phiên tức thì)")
def set_employee_status(employee_id: int, body: EmployeeStatusIn, user: CurrentUser = Depends(MANAGER),
                        uow: UnitOfWork = Depends(get_uow)):
    return ok(AccountService(uow).set_status(employee_id, body, user))


@router.post("/employees/{employee_id}/reset-password", response_model=Envelope[EmployeeOut],
             summary="UC-19 A1 · Đặt lại mật khẩu")
def reset_employee_password(employee_id: int, body: PasswordResetIn, user: CurrentUser = Depends(MANAGER),
                            uow: UnitOfWork = Depends(get_uow)):
    return ok(AccountService(uow).reset_password(employee_id, body, user))


# ================================================================ Giai đoạn 10 — UC-20 Báo cáo & nhật ký kiểm toán
@router.get("/reports/revenue", summary="UC-20 · Báo cáo doanh thu (theo ngày / giờ / phương thức, món bán chạy, tốc độ KDS) — json | pdf | xlsx")
def revenue_report(date_from: date = Query(..., alias="from"), date_to: date = Query(..., alias="to"),
                   format: str = Query("json", pattern="^(json|pdf|xlsx)$"),
                   user: CurrentUser = Depends(require_roles(R.MANAGER)), uow: UnitOfWork = Depends(get_uow)):
    svc = ReportService(uow.session)
    data = svc.revenue(date_from, date_to)
    if format == "json":
        return ok(data)
    exporter = get_report_exporter()
    dto = ReportService.to_export(data, user.full_name)
    name = f"bao-cao-doanh-thu_{date_from:%Y%m%d}-{date_to:%Y%m%d}"
    if format == "pdf":
        return Response(exporter.export_pdf(dto), media_type="application/pdf",
                        headers={"Content-Disposition": f'attachment; filename="{name}.pdf"'})
    return Response(exporter.export_excel(dto), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{name}.xlsx"'})


@router.get("/audit-logs", response_model=Envelope[dict], summary="UC-20 · Nhật ký kiểm toán (chỉ đọc, lọc & phân trang)")
def audit_logs(action: str | None = Query(None, max_length=30), date_from: date | None = Query(None, alias="from"),
               date_to: date | None = Query(None, alias="to"), page: int = Query(1, ge=1), size: int = Query(50, ge=1, le=200),
               _: CurrentUser = Depends(require_roles(R.MANAGER)), uow: UnitOfWork = Depends(get_uow)):
    return ok(ReportService(uow.session).audit_logs(action, date_from, date_to, page, size))


# ================================================================ UC-17 — Ảnh món từ Supabase Storage
@router.post("/menu-items/images/sync", response_model=Envelope[dict],
             summary="UC-17 · Đồng bộ ảnh món từ Supabase Storage (ghép theo mã món / tên món trong tên tệp)")
def sync_menu_images(overwrite: bool = False, _: CurrentUser = Depends(require_roles(R.MANAGER)),
                     uow: UnitOfWork = Depends(get_uow)):
    return ok(MenuImageService(uow).sync(overwrite))


@router.post("/menu-items/{menu_item_id}/image", response_model=Envelope[dict],
             summary="UC-17 · Tải ảnh món lên Supabase Storage (JPG/PNG/WEBP ≤ 3 MB) và gắn vào món")
async def upload_menu_image(menu_item_id: int, file: UploadFile = File(...),
                            _: CurrentUser = Depends(require_roles(R.MANAGER)), uow: UnitOfWork = Depends(get_uow)):
    data = await file.read()
    return ok(await run_in_threadpool(MenuImageService(uow).upload, menu_item_id, data, file.content_type or ""))

"""Điểm khởi động FastAPI — RTSMS Backend.

Chạy dev:  .venv\\Scripts\\uvicorn app.main:app --reload --port 8000
Tài liệu API: http://127.0.0.1:8000/docs
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.db import ping_database
from app.infra.clock import VN_TZ, clock, iso
from app.infra.errors import install_exception_handlers
from app.infra.logging import RequestContextMiddleware, configure_logging
from app.infra.responses import ok
from app.infra.subsystems.realtime.manager import manager
from app.infra.subsystems.realtime.router import router as ws_router
from app.infra.subsystems.registry import get_printer
from app.modules.pkg1_shift.router import router as pkg1_router
from app.modules.pkg2_table.router import router as pkg2_router
from app.modules.pkg3_order_kds.router import router as pkg3_router
from app.modules.pkg4_billing.router import router as pkg4_router
from app.modules.pkg5_admin.router import router as pkg5_router

API_PREFIX = "/api/v1"


@asynccontextmanager
async def lifespan(_: FastAPI):
    manager.bind_loop(asyncio.get_running_loop())
    scheduler = None
    if get_settings().scheduler_enabled:
        # Tác vụ nền UC-04: mỗi phút khóa bàn tới mốc giữ chỗ, cảnh báo bàn giữ còn khách / khách trễ hẹn
        from apscheduler.schedulers.background import BackgroundScheduler

        from app.modules.pkg2_table.reservation_service import scheduler_tick

        scheduler = BackgroundScheduler(timezone="Asia/Ho_Chi_Minh")
        scheduler.add_job(scheduler_tick, "interval", minutes=1, id="reservation_tick", max_instances=1,
                          coalesce=True, next_run_time=None)
        scheduler.start()
        scheduler.modify_job("reservation_tick", next_run_time=datetime.now(VN_TZ))
    yield
    if scheduler:
        scheduler.shutdown(wait=False)


def create_app() -> FastAPI:
    configure_logging()
    settings = get_settings()
    app = FastAPI(
        title="RTSMS — Hệ thống Phục vụ Bàn Nhà hàng Bia hơi",
        version="0.2.0",
        description="REST API & WebSocket theo openapi.yaml (Design_API_WebSocket_Lesson6a).",
        lifespan=lifespan,
    )
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Request-Id"],
    )
    install_exception_handlers(app)

    for r in (pkg1_router, pkg2_router, pkg3_router, pkg4_router, pkg5_router):
        app.include_router(r, prefix=API_PREFIX)
    app.include_router(ws_router)

    @app.get("/health", tags=["Hệ thống"], summary="Kiểm tra sức khỏe dịch vụ (NFR-REL-01)")
    def health():
        try:
            db_ok = ping_database()
        except Exception:
            db_ok = False
        return ok({
            "status": "ok" if db_ok else "degraded",
            "database": db_ok,
            "printer": get_printer().check_printer_health(),
            "websocket_connections": manager.connection_count,
            "server_time": iso(clock.now()),
        })

    @app.get("/media/menu-items/{menu_item_id}", tags=["Hệ thống"], include_in_schema=False)
    def menu_image(menu_item_id: int):
        """Ảnh món (công khai, không chứa dữ liệu nhạy cảm): chuyển hướng tới URL Supabase — khóa bí mật ở lại máy chủ."""
        from fastapi.responses import RedirectResponse

        from app.db import SessionLocal
        from app.domain.models import MenuItem
        from app.infra.errors import NotFoundError
        from app.modules.pkg5_admin.menu_image_service import MenuImageService

        s = SessionLocal()
        try:
            m = s.get(MenuItem, menu_item_id)
            url = MenuImageService.resolve(m.image_url if m else None)
        finally:
            s.close()
        if not url:
            raise NotFoundError("Món chưa có ảnh.")
        return RedirectResponse(url, status_code=302, headers={"Cache-Control": "private, max-age=300"})

    _mount_spa(app)
    return app


def _mount_spa(app: FastAPI) -> None:
    """Chế độ chạy thật (GĐ13.1): phục vụ giao diện đã build (`client/dist`) cùng cổng với API & WebSocket.
    Đường dẫn không phải tệp tĩnh (vd /waiter/tables) trả `index.html` để React Router xử lý."""
    from pathlib import Path

    from fastapi.responses import FileResponse
    from fastapi.staticfiles import StaticFiles

    dist = Path(get_settings().client_dist_dir)
    index = dist / "index.html"
    if not index.is_file():
        return                                     # dev: giao diện chạy riêng bằng Vite
    app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith(("api/", "ws/")):
            from app.infra.errors import NotFoundError
            raise NotFoundError("Không tìm thấy đường dẫn.")
        f = (dist / path).resolve()
        if path and f.is_file() and dist.resolve() in f.parents:
            # Service worker & manifest không được lưu đệm lâu để PWA cập nhật ngay khi có bản mới
            headers = {"Cache-Control": "no-cache"} if f.name in ("sw.js", "manifest.webmanifest") else None
            return FileResponse(f, headers=headers)
        return FileResponse(index, headers={"Cache-Control": "no-cache"})


app = create_app()

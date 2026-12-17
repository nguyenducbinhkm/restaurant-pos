"""Bộ lỗi nghiệp vụ chuẩn hóa & trình xử lý ngoại lệ toàn cục (Design_API Mục 1.3).

Mọi lỗi trả về dạng:
    {"error": {"code": "...", "message": "...", "details": {...}, "request_id": "..."}}
"""
from __future__ import annotations

from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.infra.request_context import get_request_id

log = structlog.get_logger("errors")


class AppError(Exception):
    """Lỗi nghiệp vụ có mã chuẩn. Tầng Service ném, tầng API chuyển thành JSON."""

    status_code = 400
    code = "ERR_BAD_REQUEST"
    message = "Yêu cầu không hợp lệ."

    def __init__(self, message: str | None = None, *, code: str | None = None,
                 details: dict[str, Any] | None = None, status_code: int | None = None) -> None:
        self.message = message or self.message
        self.code = code or self.code
        self.details = details or {}
        if status_code:
            self.status_code = status_code
        super().__init__(self.message)


class BadRequestError(AppError):
    status_code, code, message = 400, "ERR_INVALID_PAYLOAD", "Dữ liệu gửi lên không hợp lệ."


class UnauthorizedError(AppError):
    status_code, code, message = 401, "ERR_UNAUTHORIZED", "Phiên đăng nhập không hợp lệ hoặc đã hết hạn."


class ForbiddenError(AppError):
    status_code, code, message = 403, "ERR_FORBIDDEN_ROLE", "Bạn không có quyền thực hiện thao tác này."


class NotFoundError(AppError):
    status_code, code, message = 404, "ERR_RESOURCE_NOT_FOUND", "Không tìm thấy dữ liệu yêu cầu."


class ConflictError(AppError):
    """409 — xung đột trạng thái (State Guard), sai version (Optimistic Lock), trùng lịch..."""
    status_code, code, message = 409, "ERR_CONFLICT", "Dữ liệu vừa thay đổi hoặc trạng thái không cho phép thao tác."


class LockedError(AppError):
    status_code, code, message = 423, "ERR_ACCOUNT_TEMPORARILY_LOCKED", "Tài khoản đang bị khóa tạm thời."


class ServiceUnavailableError(AppError):
    status_code, code, message = 503, "ERR_SERVICE_UNAVAILABLE", "Thiết bị hoặc dịch vụ bên ngoài chưa sẵn sàng."


def error_body(code: str, message: str, details: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"error": {"code": code, "message": message, "details": details or {}, "request_id": get_request_id()}}


def install_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError) -> JSONResponse:
        log.info("app_error", error_code=exc.code, status=exc.status_code)
        return JSONResponse(status_code=exc.status_code, content=error_body(exc.code, exc.message, exc.details))

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        fields = [
            {"field": ".".join(str(p) for p in e["loc"] if p != "body"), "message": e["msg"], "type": e["type"]}
            for e in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content=error_body("ERR_VALIDATION_FAILED", "Dữ liệu nhập chưa đúng.", {"fields": fields}),
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = {404: "ERR_RESOURCE_NOT_FOUND", 405: "ERR_METHOD_NOT_ALLOWED"}.get(exc.status_code, "ERR_HTTP")
        return JSONResponse(status_code=exc.status_code, content=error_body(code, str(exc.detail)))

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled_error", error_code="ERR_INTERNAL")
        return JSONResponse(status_code=500, content=error_body("ERR_INTERNAL", "Lỗi hệ thống. Vui lòng thử lại."))

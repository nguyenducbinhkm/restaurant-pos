"""Log có cấu trúc JSON (NFR-SUPP-03): requestId, timestamp, level, userId, errorCode.

Kèm middleware gán `request_id` cho mỗi request (trả lại qua header `X-Request-Id`).
"""
from __future__ import annotations

import logging
import sys
import time
import uuid

import structlog
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

from app.infra.request_context import get_request_id, get_user_id, set_request_id, set_user_id


def _add_context(_, __, event_dict: dict) -> dict:
    event_dict.setdefault("request_id", get_request_id())
    uid = get_user_id()
    if uid is not None:
        event_dict.setdefault("user_id", uid)
    return event_dict


def configure_logging(level: str = "INFO") -> None:
    logging.basicConfig(format="%(message)s", stream=sys.stdout, level=level)
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            _add_context,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=False),
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(ensure_ascii=False),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(logging.getLevelName(level)),
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )


class RequestContextMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        rid = request.headers.get("X-Request-Id") or f"req_{uuid.uuid4().hex[:12]}"
        set_request_id(rid)
        set_user_id(None)
        start = time.perf_counter()
        response = await call_next(request)
        response.headers["X-Request-Id"] = rid
        structlog.get_logger("http").info(
            "request",
            method=request.method,
            path=request.url.path,
            status=response.status_code,
            duration_ms=round((time.perf_counter() - start) * 1000, 1),
        )
        return response

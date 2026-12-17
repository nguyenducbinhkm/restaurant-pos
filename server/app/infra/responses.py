"""JSON Envelope thành công chuẩn (Design_API Mục 1.1): {"data": ..., "meta": {request_id, timestamp}}."""
from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel

from app.infra.clock import clock, iso
from app.infra.request_context import get_request_id

T = TypeVar("T")


class Meta(BaseModel):
    request_id: str
    timestamp: str


class Envelope(BaseModel, Generic[T]):
    data: T
    meta: Meta


def ok(data: Any) -> dict[str, Any]:
    """Bọc dữ liệu trả về. Router khai báo response_model=Envelope[Schema] để có tài liệu OpenAPI."""
    return {"data": data, "meta": {"request_id": get_request_id(), "timestamp": iso(clock.now())}}

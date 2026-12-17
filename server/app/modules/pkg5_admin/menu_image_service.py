"""UC-17 — Ảnh món ăn từ Supabase Storage.

* Đồng bộ: liệt kê ảnh trong bucket, ghép với món theo tên tệp (không phân biệt hoa thường / dấu / khoảng trắng):
  `MN-001.jpg`, `mn001.png`, `menu/bia-hoi-ha-noi-coc-500ml.webp`, `Bia hơi Hà Nội (cốc 500ml).jpg` … đều khớp.
* Tải lên: Quản lý chọn ảnh ⇒ lưu `menu/<mã món>.<đuôi>` trong bucket (ghi đè) và gắn vào món.
* `menu_items.image_url` lưu `supabase:<đường dẫn>` (ảnh trong bucket) hoặc URL http(s) ngoài; trình duyệt luôn tải ảnh
  qua `/media/menu-items/{id}` ⇒ khóa Supabase không bao giờ rời máy chủ.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any

from sqlalchemy import select

from app.db import UnitOfWork
from app.domain.models import MenuItem
from app.infra.clock import clock
from app.infra.errors import BadRequestError, NotFoundError, ServiceUnavailableError
from app.infra.subsystems import registry
from app.infra.subsystems.storage.supabase_storage import StorageUnavailable

PREFIX = "supabase:"
ALLOWED = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}
MAX_BYTES = 3 * 1024 * 1024


def slug(text: str) -> str:
    text = text.replace("đ", "d").replace("Đ", "D")
    text = unicodedata.normalize("NFD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "", text)


def _stem(path: str) -> str:
    name = path.rsplit("/", 1)[-1]
    return slug(name.rsplit(".", 1)[0])


def _storage():
    try:
        return registry.get_image_storage()
    except StorageUnavailable as exc:
        raise ServiceUnavailableError(str(exc), code="ERR_STORAGE_UNAVAILABLE") from exc


class MenuImageService:
    def __init__(self, uow: UnitOfWork) -> None:
        self.uow = uow
        self.s = uow.session

    def sync(self, overwrite: bool = False) -> dict[str, Any]:
        st = _storage()
        try:
            images = st.list_images()
        except StorageUnavailable as exc:
            raise ServiceUnavailableError(str(exc), code="ERR_STORAGE_UNAVAILABLE") from exc
        by_stem: dict[str, str] = {}
        for img in sorted(images, key=lambda i: (i.path.count("/"), i.path)):   # ưu tiên ảnh ở thư mục nông
            by_stem.setdefault(_stem(img.path), img.path)
        matched, skipped, unmatched = [], [], []
        used = set()
        for m in self.s.scalars(select(MenuItem).where(MenuItem.is_active.is_(True)).order_by(MenuItem.item_code)):
            path = by_stem.get(slug(m.item_code)) or by_stem.get(slug(m.name))
            if not path:
                unmatched.append({"menu_item_id": m.menu_item_id, "item_code": m.item_code, "name": m.name})
                continue
            used.add(path)
            if m.image_url and not overwrite and m.image_url != PREFIX + path:
                skipped.append({"item_code": m.item_code, "name": m.name, "path": path})
                continue
            m.image_url = PREFIX + path
            m.updated_at = clock.now()
            matched.append({"item_code": m.item_code, "name": m.name, "path": path})
        self.uow.commit()
        return {"total_images": len(images), "matched": matched, "skipped_existing": skipped, "unmatched_items": unmatched,
                "unused_images": sorted(p for p in by_stem.values() if p not in used)}

    def upload(self, menu_item_id: int, data: bytes, content_type: str) -> dict[str, Any]:
        m = self.s.get(MenuItem, menu_item_id)
        if m is None:
            raise NotFoundError("Không tìm thấy món.")
        ext = ALLOWED.get((content_type or "").lower())
        if not ext:
            raise BadRequestError("Chỉ nhận ảnh JPG, PNG hoặc WEBP.", code="ERR_IMAGE_TYPE")
        if not data or len(data) > MAX_BYTES:
            raise BadRequestError("Ảnh phải nhỏ hơn 3 MB.", code="ERR_IMAGE_TOO_LARGE")
        path = f"menu/{m.item_code}.{ext}"
        try:
            _storage().upload(path, data, content_type)
        except StorageUnavailable as exc:
            raise ServiceUnavailableError(str(exc), code="ERR_STORAGE_UNAVAILABLE") from exc
        m.image_url = PREFIX + path
        m.updated_at = clock.now()
        self.uow.commit()
        return {"menu_item_id": m.menu_item_id, "image_url": m.image_url, "path": path}

    @staticmethod
    def resolve(image_url: str | None) -> str | None:
        """URL thật để trình duyệt tải ảnh (công khai hoặc ký có hạn)."""
        if not image_url:
            return None
        if image_url.startswith(("http://", "https://")):
            return image_url
        if image_url.startswith(PREFIX):
            try:
                return registry.get_image_storage().url_for(image_url[len(PREFIX):])
            except StorageUnavailable:
                return None
        return None

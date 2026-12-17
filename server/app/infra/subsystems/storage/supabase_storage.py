"""IImageStorage — kho ảnh món ăn trên Supabase Storage (Lesson10 — hệ thống con tách qua interface, NFR-SUPP-01).

Khóa `SUPABASE_KEY` (secret / service role) CHỈ nằm ở máy chủ. Trình duyệt không bao giờ thấy khóa: ảnh được lấy qua
`/media/menu-items/{id}` — máy chủ chuyển hướng (302) tới URL công khai (bucket public) hoặc URL ký có hạn (bucket private).
API dùng: Storage REST v1 (`/storage/v1/bucket`, `/object/list`, `/object/sign`, `/object/{bucket}/{path}`).
"""
from __future__ import annotations

import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from urllib.parse import quote

import httpx
import structlog

log = structlog.get_logger("storage")
IMAGE_EXT = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".avif")


class StorageUnavailable(Exception):
    """Không kết nối / không xác thực được kho ảnh."""


@dataclass
class StoredImage:
    path: str            # đường dẫn trong bucket, vd "menu/MN-001.jpg"
    size: int | None = None
    mimetype: str | None = None


class IImageStorage(ABC):
    @abstractmethod
    def list_images(self) -> list[StoredImage]: ...

    @abstractmethod
    def url_for(self, path: str) -> str: ...

    @abstractmethod
    def upload(self, path: str, data: bytes, content_type: str) -> str: ...


class SupabaseStorage(IImageStorage):
    def __init__(self, url: str, key: str, bucket: str, *, transport: httpx.BaseTransport | None = None) -> None:
        if not url or not key:
            raise StorageUnavailable("Chưa cấu hình SUPABASE_URL / SUPABASE_KEY trong .env")
        self.base = url.rstrip("/") + "/storage/v1"
        self.bucket = bucket
        self.http = httpx.Client(timeout=15, transport=transport,
                                 headers={"apikey": key, "Authorization": f"Bearer {key}"})
        self._public: bool | None = None
        self._signed: dict[str, tuple[str, float]] = {}     # path → (url, hết hạn) — tránh ký lại mỗi lượt tải ảnh

    def _req(self, method: str, url: str, **kw) -> httpx.Response:
        try:
            r = self.http.request(method, url, **kw)
        except httpx.HTTPError as exc:
            raise StorageUnavailable(f"Không kết nối được Supabase: {exc.__class__.__name__}") from exc
        if r.status_code in (401, 403):
            raise StorageUnavailable("Supabase từ chối khóa truy cập (kiểm tra SUPABASE_KEY)")
        if r.status_code >= 400:
            raise StorageUnavailable(f"Supabase trả lỗi {r.status_code}: {r.text[:200]}")
        return r

    @property
    def is_public(self) -> bool:
        if self._public is None:
            self._public = bool(self._req("GET", f"{self.base}/bucket/{self.bucket}").json().get("public"))
        return self._public

    def list_images(self) -> list[StoredImage]:
        """Liệt kê đệ quy mọi ảnh trong bucket (thư mục con trả về id = null)."""
        out: list[StoredImage] = []
        stack = [""]
        while stack:
            prefix = stack.pop()
            offset = 0
            while True:
                rows = self._req("POST", f"{self.base}/object/list/{self.bucket}", json={
                    "prefix": prefix, "limit": 1000, "offset": offset, "sortBy": {"column": "name", "order": "asc"}}).json()
                for it in rows:
                    path = f"{prefix}{it['name']}"
                    if it.get("id") is None:
                        stack.append(path + "/")
                    elif path.lower().endswith(IMAGE_EXT):
                        meta = it.get("metadata") or {}
                        out.append(StoredImage(path, meta.get("size"), meta.get("mimetype")))
                if len(rows) < 1000:
                    break
                offset += 1000
        return out

    def url_for(self, path: str) -> str:
        if self.is_public:
            return f"{self.base}/object/public/{self.bucket}/{quote(path)}"
        cached = self._signed.get(path)
        if cached and cached[1] > time.time() + 60:
            return cached[0]
        r = self._req("POST", f"{self.base}/object/sign/{self.bucket}/{quote(path)}", json={"expiresIn": 3600})
        signed = r.json().get("signedURL") or r.json().get("signedUrl")
        url = signed if signed.startswith("http") else f"{self.base}{signed}"
        self._signed[path] = (url, time.time() + 3600)
        return url

    def upload(self, path: str, data: bytes, content_type: str) -> str:
        self._req("POST", f"{self.base}/object/{self.bucket}/{quote(path)}", content=data,
                  headers={"Content-Type": content_type, "x-upsert": "true", "cache-control": "3600"})
        self._signed.pop(path, None)
        log.info("image_uploaded", path=path, size=len(data))
        return path

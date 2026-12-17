"""Ảnh món từ Supabase Storage — đồng bộ theo tên tệp, tải ảnh lên, /media chuyển hướng (khóa không lộ ra trình duyệt)."""
from __future__ import annotations

import json

import httpx
import pytest
from sqlalchemy import select

from app.domain.enums import RoleId
from app.domain.models import MenuItem
from app.infra.subsystems import registry
from app.infra.subsystems.storage.supabase_storage import SupabaseStorage

SECRET = "sb_secret_TEST_ONLY"


class FakeSupabase:
    """Giả lập Storage REST v1 bằng httpx.MockTransport (không gọi mạng)."""

    def __init__(self, public: bool) -> None:
        self.public = public
        self.objects = {"MN-001.jpg": b"x", "menu/dau-phu-tam-hanh.PNG": b"x", "khac/khong-lien-quan.webp": b"x",
                        "readme.txt": b"x"}
        self.seen_keys: set[str] = set()

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.seen_keys.add(req.headers.get("apikey", ""))
        path = req.url.path
        if path.endswith("/bucket/images"):
            return httpx.Response(200, json={"name": "images", "public": self.public})
        if path.endswith("/object/list/images"):
            prefix = json.loads(req.content)["prefix"]
            names, folders = [], set()
            for k in self.objects:
                if not k.startswith(prefix):
                    continue
                rest = k[len(prefix):]
                if "/" in rest:
                    folders.add(rest.split("/")[0])
                else:
                    names.append({"name": rest, "id": "1", "metadata": {"size": 1, "mimetype": "image/jpeg"}})
            return httpx.Response(200, json=names + [{"name": f, "id": None} for f in sorted(folders)])
        if "/object/sign/images/" in path:
            return httpx.Response(200, json={"signedURL": f"/object/sign/images/{path.split('/object/sign/images/')[1]}?token=t"})
        if req.method == "POST" and "/object/images/" in path:
            self.objects[path.split("/object/images/")[1]] = req.content
            return httpx.Response(200, json={"Key": path})
        return httpx.Response(404, json={"error": "not found"})


@pytest.fixture()
def fake(monkeypatch):
    def make(public: bool):
        f = FakeSupabase(public)
        st = SupabaseStorage("https://demo.supabase.co", SECRET, "images", transport=httpx.MockTransport(f))
        old = registry.set_image_storage(st)
        return f, old
    created = []

    def _make(public=True):
        f, old = make(public)
        created.append(old)
        return f
    yield _make
    if created:
        registry.set_image_storage(created[0])


@pytest.fixture()
def mgr(make_employee, auth_header):
    return auth_header(make_employee(RoleId.MANAGER))


def test_sync_matches_by_code_and_name_and_media_redirects(client, mgr, session, fake):
    f = fake(public=True)
    r = client.post("/api/v1/admin/menu-items/images/sync", headers=mgr, params={"overwrite": True})
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["total_images"] == 3                                  # bỏ qua readme.txt
    codes = {m["item_code"]: m["path"] for m in d["matched"]}
    assert codes["MN-001"] == "MN-001.jpg"
    tofu = session.scalar(select(MenuItem).where(MenuItem.name == "Đậu phụ tẩm hành"))
    assert codes[tofu.item_code] == "menu/dau-phu-tam-hanh.PNG"   # khớp theo tên không dấu
    assert "khac/khong-lien-quan.webp" in d["unused_images"]
    session.expire_all()
    assert session.get(MenuItem, 1).image_url == "supabase:MN-001.jpg"
    # /media chuyển hướng tới URL công khai; khóa bí mật không xuất hiện trong phản hồi
    m = client.get("/media/menu-items/1", follow_redirects=False)
    assert m.status_code == 302 and m.headers["location"].endswith("/object/public/images/MN-001.jpg")
    assert SECRET not in m.headers["location"] and SECRET not in m.text
    assert f.seen_keys == {SECRET}
    assert client.get("/media/menu-items/40", follow_redirects=False).status_code in (302, 404)


def test_private_bucket_uses_signed_url(client, mgr, fake):
    fake(public=False)
    client.post("/api/v1/admin/menu-items/images/sync", headers=mgr, params={"overwrite": True})
    m = client.get("/media/menu-items/1", follow_redirects=False)
    assert m.status_code == 302 and "/object/sign/images/MN-001.jpg?token=" in m.headers["location"]


def test_upload_image_and_validation(client, mgr, session, fake, make_employee, auth_header):
    f = fake()
    files = {"file": ("anh.png", b"\x89PNG fake", "image/png")}
    r = client.post("/api/v1/admin/menu-items/2/image", headers=mgr, files=files)
    assert r.status_code == 200, r.text
    code = session.get(MenuItem, 2).item_code
    assert r.json()["data"]["path"] == f"menu/{code}.png" and f"menu/{code}.png" in f.objects
    bad = client.post("/api/v1/admin/menu-items/2/image", headers=mgr, files={"file": ("a.gif", b"GIF", "image/gif")})
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "ERR_IMAGE_TYPE"
    waiter = auth_header(make_employee(RoleId.WAITER))
    assert client.post("/api/v1/admin/menu-items/2/image", headers=waiter, files=files).status_code == 403


def test_storage_not_configured_returns_503(client, mgr, monkeypatch):
    from app.infra.subsystems.storage.supabase_storage import StorageUnavailable

    def boom():
        raise StorageUnavailable("Chưa cấu hình SUPABASE_URL / SUPABASE_KEY trong .env")
    monkeypatch.setattr(registry, "get_image_storage", boom)
    r = client.post("/api/v1/admin/menu-items/images/sync", headers=mgr)
    assert r.status_code == 503 and r.json()["error"]["code"] == "ERR_STORAGE_UNAVAILABLE"

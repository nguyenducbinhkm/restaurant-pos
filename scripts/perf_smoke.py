"""Đo nhanh hiệu năng & độ trễ realtime (GĐ12 — NFR-PERF-01/02/03) trên máy dev.

Chạy (API đang chạy ở :8000, CSDL mẫu đã nạp, đang trong giờ ca):
    server\\.venv\\Scripts\\python.exe scripts\\perf_smoke.py --seconds 60 --workers 25

Đo:
  1. Tải đọc: N luồng song song gọi các API màn hình chính (sơ đồ bàn, hàng đợi KDS, hàng đợi Thu ngân, thực đơn)
     ⇒ số yêu cầu/giây, P50/P95/P99, tỷ lệ lỗi 5xx.
  2. Realtime: 25 kết nối WebSocket mở sẵn; Chạy bàn gửi 20 phiếu món ⇒ thời gian từ lúc bấm gửi tới lúc màn hình Bếp
     nhận `kds.ticket_new` (P95 yêu cầu ≤ 3 giây).
  3. Báo cáo doanh thu 30 ngày (yêu cầu ≤ 5 giây).
Script TẠO dữ liệu thử (mở bàn, gửi món) ⇒ chạy lại `scripts/init_db.ps1 -WithDemo` + `alembic stamp head` sau khi đo.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import statistics
import sys
import time
import uuid
from datetime import date, timedelta
from pathlib import Path

import httpx
import websockets

ROOT = Path(__file__).resolve().parents[1]
API = "http://127.0.0.1:8000/api/v1"   # đổi bằng --base
WS = "ws://127.0.0.1:8000/ws/v1/connect"


def pct(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    return s[min(len(s) - 1, int(round(p / 100 * (len(s) - 1))))]


async def login(c: httpx.AsyncClient, user: str, pw: str) -> tuple[dict, str]:
    dev = f"perf-{user}-{uuid.uuid4().hex[:6]}"
    r = await c.post("/auth/login", json={"username": user, "password": pw, "device_id": dev})
    r.raise_for_status()
    return {"Authorization": "Bearer " + r.json()["data"]["access_token"]}, r.json()["data"]["access_token"]


async def load_phase(c: httpx.AsyncClient, users: dict, pw: str, seconds: int, workers: int, think: float = 0.0) -> dict:
    """Mỗi luồng = 1 thiết bị có phiên đăng nhập riêng (như thực tế), không dùng chung token."""
    targets = [("RECEPTIONIST", "/tables/map"), ("KITCHEN_BAR", "/kds/stations/KITCHEN/queue"),
               ("CASHIER", "/cashier/queue"), ("WAITER", "/admin/menu-items")]
    own = [(await login(c, users[targets[i % len(targets)][0]], pw))[0] for i in range(workers)]
    lat: list[float] = []
    errors = 0
    end = time.perf_counter() + seconds

    async def worker(i: int) -> None:
        nonlocal errors
        role, path = targets[i % len(targets)]
        while time.perf_counter() < end:
            t0 = time.perf_counter()
            try:
                r = await c.get(path, headers=own[i])
                if r.status_code >= 500:
                    errors += 1
            except httpx.HTTPError:
                errors += 1
            lat.append(time.perf_counter() - t0)
            if think:
                await asyncio.sleep(think)          # thời gian người dùng thao tác giữa 2 lần gọi

    await asyncio.gather(*(worker(i) for i in range(workers)))
    return {"requests": len(lat), "rps": round(len(lat) / seconds, 1), "p50_ms": round(pct(lat, 50) * 1000),
            "p95_ms": round(pct(lat, 95) * 1000), "p99_ms": round(pct(lat, 99) * 1000), "errors_5xx": errors,
            "error_rate": round(errors / max(1, len(lat)), 5)}


async def realtime_phase(c: httpx.AsyncClient, heads: dict, tokens: dict, n_ws: int, n_tickets: int) -> dict:
    tm = (await c.get("/tables/map", headers=heads["RECEPTIONIST"])).json()["data"]["tables"]
    free = next(t for t in tm if t["status"] == "TRONG" and not (t.get("reservation") or {}).get("in_lock_window"))
    r = await c.post("/tables/assign-or-move", headers=heads["RECEPTIONIST"], json={
        "action": "ASSIGN_WALKIN", "source_table_ids": [free["table_id"]], "guest_count": 4,
        "expected_versions": {str(free["table_id"]): free["version"]}})
    r.raise_for_status()
    order_id = r.json()["data"]["order_id"]

    received: dict[str, float] = {}
    ready = asyncio.Event()

    async def listener(idx: int) -> None:
        role = ["KITCHEN_BAR", "RECEPTIONIST", "CASHIER", "MANAGER"][idx % 4]
        url = f"{WS}?token={tokens[role]}&device_id=perf-ws-{idx}" + ("&station=KITCHEN" if role == "KITCHEN_BAR" else "")
        async with websockets.connect(url) as ws:
            await ws.recv()                       # "connected"
            ready.set() if idx == 0 else None
            try:
                while True:
                    msg = json.loads(await asyncio.wait_for(ws.recv(), timeout=n_tickets * 2 + 10))
                    if role == "KITCHEN_BAR" and msg.get("event") == "kds.ticket_new":
                        key = str(msg["payload"].get("ticket_id"))
                        received.setdefault(key, time.perf_counter())
            except (TimeoutError, websockets.ConnectionClosed):
                return

    tasks = [asyncio.create_task(listener(i)) for i in range(n_ws)]
    await ready.wait()
    await asyncio.sleep(1)
    sent: dict[str, float] = {}
    for _ in range(n_tickets):
        t0 = time.perf_counter()
        r = await c.post(f"/orders/{order_id}/tickets", headers={**heads["WAITER"], "X-Idempotency-Key": str(uuid.uuid4())},
                         json={"items": [{"menu_item_id": 16, "quantity": 1}]})
        if r.status_code in (200, 201):
            sent[str(r.json()["data"]["ticket_id"])] = t0
        await asyncio.sleep(0.3)
    await asyncio.sleep(3)
    for t in tasks:
        t.cancel()
    delays = [received[k] - v for k, v in sent.items() if k in received]
    return {"ws_connections": n_ws, "tickets_sent": len(sent), "events_received": len(delays),
            "p50_ms": round(pct(delays, 50) * 1000), "p95_ms": round(pct(delays, 95) * 1000),
            "max_ms": round(max(delays) * 1000) if delays else None}


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=int, default=60)
    ap.add_argument("--workers", type=int, default=25)
    ap.add_argument("--tickets", type=int, default=20)
    ap.add_argument("--think", type=float, default=0.0, help="giây nghỉ giữa 2 lần gọi của mỗi thiết bị")
    ap.add_argument("--base", default="127.0.0.1:8000", help="host:port của API (vd chạy 2 worker ở :8001)")
    a = ap.parse_args()
    global API, WS
    API, WS = f"http://{a.base}/api/v1", f"ws://{a.base}/ws/v1/connect"
    sys.stdout.reconfigure(encoding="utf-8")
    pw = re.search(r"mật khẩu \*\*`([^`]+)`", (ROOT / "database" / "README.md").read_text(encoding="utf-8")).group(1)
    users = {"RECEPTIONIST": "letan_hoa", "WAITER": "chaybantn_lan", "KITCHEN_BAR": "bep_long", "CASHIER": "thungan_tuan",
             "MANAGER": "quanly_nam"}
    async with httpx.AsyncClient(base_url=API, timeout=30, limits=httpx.Limits(max_connections=200)) as c:
        heads, tokens = {}, {}
        for role, u in users.items():
            heads[role], tokens[role] = await login(c, u, pw)
        info = (await c.get("/shifts/current/receive-info", headers=heads["WAITER"])).json()["data"]
        if info.get("shift"):
            await c.post(f"/shifts/{info['shift']['shift_id']}/receive", headers=heads["WAITER"])
        result = {"load": await load_phase(c, users, pw, a.seconds, a.workers, a.think)}
        print(json.dumps({"load": result["load"]}, ensure_ascii=False), flush=True)   # in ngay — không mất nếu pha sau lỗi
        for role, u in users.items():                 # phiên ban đầu có thể đã tự khóa sau 30 phút (NFR-CONS-01)
            heads[role], tokens[role] = await login(c, u, pw)
        result["realtime"] = await realtime_phase(c, heads, tokens, 25, a.tickets)
        t0 = time.perf_counter()
        r = await c.get("/admin/reports/revenue", headers=heads["MANAGER"],
                        params={"from": (date.today() - timedelta(days=30)).isoformat(), "to": date.today().isoformat()})
        result["report_30d"] = {"status": r.status_code, "ms": round((time.perf_counter() - t0) * 1000)}
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())

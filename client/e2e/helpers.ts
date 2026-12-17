/** Tiện ích E2E: đăng nhập qua giao diện, gọi API để dựng dữ liệu. Mật khẩu demo đọc từ database/README.md. */
import { expect, type APIRequestContext, type Browser, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const readme = readFileSync(fileURLToPath(new URL("../../database/README.md", import.meta.url)), "utf8");
export const DEMO_PASSWORD = /mật khẩu \*\*`([^`]+)`/.exec(readme)![1];
export const API = process.env.E2E_API_URL ?? "http://127.0.0.1:8000/api/v1";

export const USERS = {
  manager: "quanly_nam", receptionist: "letan_hoa", cashier: "thungan_tuan", kitchen: "bep_long",
  bar: "quaybia_dung", waiter: "chaybantn_lan",
} as const;

/** Mỗi vai trò một BrowserContext riêng ⇒ phiên đăng nhập (localStorage) tách biệt như thiết bị thật. */
export async function loginPage(browser: Browser, user: string, viewport = { width: 1280, height: 800 }): Promise<Page> {
  const ctx = await browser.newContext({ viewport });
  const page = await ctx.newPage();
  await page.goto("/login");
  await page.getByLabel("Tên đăng nhập").fill(user);
  await page.getByLabel("Mật khẩu", { exact: true }).fill(DEMO_PASSWORD);
  await page.getByRole("button", { name: "Đăng nhập" }).click();
  await expect(page).not.toHaveURL(/\/login/, { timeout: 45_000 });
  return page;
}

export async function apiLogin(request: APIRequestContext, user: string): Promise<Record<string, string>> {
  const r = await request.post(`${API}/auth/login`, { data: { username: user, password: DEMO_PASSWORD, device_id: `e2e-${user}` } });
  expect(r.ok()).toBeTruthy();
  return { Authorization: `Bearer ${(await r.json()).data.access_token}` };
}

interface MapTable { table_id: number; table_number: string; area_id: number; status: string; version: number; reservation: { in_lock_window: boolean } | null }

/** Lễ tân xếp 2 khách vào 1 bàn trống của khu "Trong nhà" (khu của Chạy bàn demo) — trả bàn & phiên. */
export async function seatWalkIn(request: APIRequestContext): Promise<{ table: MapTable; orderId: number }> {
  const rec = await apiLogin(request, USERS.receptionist);
  const waiter = await apiLogin(request, USERS.waiter);
  const info = (await (await request.get(`${API}/shifts/current/receive-info`, { headers: waiter })).json()).data;
  expect(info.shift, "Cần có ca đang mở đúng giờ chạy E2E").toBeTruthy();
  await request.post(`${API}/shifts/${info.shift.shift_id}/receive`, { headers: waiter });
  const map = (await (await request.get(`${API}/tables/map`, { headers: rec })).json()).data;
  const table = (map.tables as MapTable[]).find((t) => t.area_id === 1 && t.status === "TRONG" && !t.reservation?.in_lock_window);
  expect(table, "Cần 1 bàn trống ở khu Trong nhà").toBeTruthy();
  const r = await request.post(`${API}/tables/assign-or-move`, {
    headers: rec,
    data: { action: "ASSIGN_WALKIN", source_table_ids: [table!.table_id], guest_count: 2, expected_versions: { [table!.table_id]: table!.version } },
  });
  expect(r.ok()).toBeTruthy();
  return { table: table!, orderId: (await r.json()).data.order_id };
}

/** E1 — Đăng nhập 5 vai trò vào đúng màn hình mặc định; chặn URL của vai trò khác; báo sai mật khẩu (UC-01, NFR-FUNC-01). */
import { expect, test } from "@playwright/test";
import { loginPage, USERS } from "./helpers";

const HOME: [string, RegExp][] = [
  [USERS.manager, /\/manager\/live/],
  [USERS.receptionist, /\/receptionist\/tables/],
  [USERS.cashier, /\/cashier\/pos/],
  [USERS.kitchen, /\/kds\/kitchen/],
  [USERS.waiter, /\/waiter\/tables/],
];

for (const [user, home] of HOME) {
  test(`${user} vào đúng màn hình`, async ({ browser }) => {
    const page = await loginPage(browser, user);
    await expect(page).toHaveURL(home, { timeout: 15_000 });
    await page.context().close();
  });
}

test("Chạy bàn mở URL Quản lý bị chặn", async ({ browser }) => {
  const page = await loginPage(browser, USERS.waiter, { width: 375, height: 812 });
  await page.goto("/manager/reports");
  await expect(page).not.toHaveURL(/\/manager\/reports/);
  await page.context().close();
});

test("Sai mật khẩu hiện thông báo tiếng Việt", async ({ page }) => {
  await page.goto("/login");
  await page.getByLabel("Tên đăng nhập").fill(USERS.cashier);
  await page.getByLabel("Mật khẩu", { exact: true }).fill("SaiMatKhau1");
  await page.getByRole("button", { name: "Đăng nhập" }).click();
  await expect(page.getByText(/không đúng|sai/i).first()).toBeVisible();
  await expect(page).toHaveURL(/\/login/);
});

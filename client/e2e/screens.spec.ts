/** GĐ13.5 — Chụp ảnh màn hình thật của giao diện v2 cho hồ sơ thiết kế (thay ảnh mô phỏng UI_01–UI_10).
 * Chạy riêng: `npx playwright test e2e/screens.spec.ts` (cần dữ liệu mẫu; script tự xếp 1 bàn & gửi món để ảnh có nội dung). */
import { expect, test, type Page } from "@playwright/test";
import { fileURLToPath } from "node:url";
import { API, apiLogin, loginPage, seatWalkIn, USERS } from "./helpers";

const OUT = fileURLToPath(new URL("../../../3. Thiết Kế/05_ThietKe_HeThong/03_ThietKe_GiaoDien/diagrams/png/v2/", import.meta.url));
const DESK = { width: 1366, height: 820 };
const PHONE = { width: 390, height: 844 };

async function shot(page: Page, name: string, path: string, ready?: string) {
  await page.goto(path);
  if (ready) await expect(page.getByText(ready).first()).toBeVisible({ timeout: 20_000 });
  await page.waitForTimeout(800);
  await page.screenshot({ path: `${OUT}${name}.png`, fullPage: false });
}

test("chụp ảnh màn hình v2", async ({ browser, request }) => {
  test.setTimeout(240_000);
  const { table, orderId } = await seatWalkIn(request);
  const waiterH = await apiLogin(request, USERS.waiter);
  await request.post(`${API}/orders/${orderId}/tickets`, {
    headers: { ...waiterH, "X-Idempotency-Key": crypto.randomUUID() },
    data: { items: [{ menu_item_id: 16, quantity: 1, special_note: "Ít cay" }, { menu_item_id: 17, quantity: 2 }, { menu_item_id: 1, quantity: 4 }] },
  });

  const anon = await browser.newPage({ viewport: DESK });
  await shot(anon, "UI_v2_00_S00_DangNhap", "/login", "Tên đăng nhập");
  await anon.close();

  const rec = await loginPage(browser, USERS.receptionist, DESK);
  await shot(rec, "UI_v2_01_S01_LeTan_SoDoBan", "/receptionist/tables", "Khách đặt hôm nay");
  await shot(rec, "UI_v2_02_S01_SoDatBan", "/receptionist/reservations", "Sổ đặt bàn");

  const waiter = await loginPage(browser, USERS.waiter, PHONE);
  await shot(waiter, "UI_v2_03_S02_ChayBan_BanCuaToi", "/waiter/tables");
  await shot(waiter, "UI_v2_04_S02_ChayBan_GhiMon", `/waiter/table/${table.table_id}/order`, "Gọi nhiều");
  await shot(waiter, "UI_v2_05_S02_ChayBan_ChiTietBan", `/waiter/table/${table.table_id}`, "Tạm tính");

  const kitchen = await loginPage(browser, USERS.kitchen, DESK);
  await shot(kitchen, "UI_v2_06_S03_KDS_Bep", "/kds/kitchen", "Tổng cần làm");
  const bar = await loginPage(browser, USERS.bar, DESK);
  await shot(bar, "UI_v2_07_S03_KDS_QuayBia", "/kds/bar", "Tổng cần làm");

  const cashier = await loginPage(browser, USERS.cashier, DESK);
  await cashier.goto("/cashier/pos");
  await cashier.getByRole("button", { name: new RegExp(`^${table.table_number}\\b`) }).first().click();
  await expect(cashier.getByText("KHÁCH CẦN TRẢ")).toBeVisible({ timeout: 20_000 });
  await cashier.waitForTimeout(800);   // bàn còn món bếp chưa xong ⇒ nút thu tiền bị khóa — đúng nghiệp vụ
  await cashier.screenshot({ path: `${OUT}UI_v2_08_S04_ThuNgan_POS.png` });
  await shot(cashier, "UI_v2_09_S04_ThuNgan_DongCa", "/cashier/closing", "Tiền mặt thu");

  const mgr = await loginPage(browser, USERS.manager, DESK);
  await shot(mgr, "UI_v2_10_S05_QuanLy_QuanLucNay", "/manager/live", "Quán lúc này");
  await shot(mgr, "UI_v2_11_S05_QuanLy_BaoCao", "/manager/reports", "Doanh thu thực thu");
  await shot(mgr, "UI_v2_12_S05_QuanLy_NhatKy", "/manager/audit", "Nhật ký kiểm toán");
  await shot(mgr, "UI_v2_13_S06_QuanLy_ThucDon", "/manager/menu", "Thực đơn");
  await shot(mgr, "UI_v2_14_DesignSystem_UiKit", "/dev/ui");

  for (const p of [rec, waiter, kitchen, bar, cashier, mgr]) await p.context().close();
});

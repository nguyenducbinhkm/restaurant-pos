/** E4–E5 — Vòng đời 1 bàn qua 4 thiết bị (4 phiên riêng):
 *  Lễ tân xếp bàn → Chạy bàn (điện thoại) ghi món → Quầy bia rót → Chạy bàn bưng & kiểm đồ → Thu ngân thu tiền mặt
 *  → Chạy bàn giải phóng & dọn bàn → bàn trống lại (UC-05/06/08/09/13/14/15/07). */
import { expect, test } from "@playwright/test";
import { loginPage, seatWalkIn, USERS } from "./helpers";

const BEER = "Bia hơi Hà Nội (cốc 500ml)";
const PHONE = { width: 390, height: 844 };

test("vòng đời đầy đủ 1 bàn", async ({ browser, request }) => {
  test.setTimeout(180_000);
  const { table } = await seatWalkIn(request);
  const t = table.table_number;

  // Chạy bàn ghi 2 cốc bia (hàng "Gọi nhiều"), mở giỏ, gửi
  const waiter = await loginPage(browser, USERS.waiter, PHONE);
  await waiter.goto(`/waiter/table/${table.table_id}/order`);
  const add = waiter.getByRole("button", { name: `Thêm ${BEER}` });
  await add.click();
  await add.click();
  await waiter.getByRole("button", { name: /Giỏ: 2 phần/ }).click();
  await waiter.getByRole("button", { name: "Gửi bếp" }).click();
  await expect(waiter.getByText(/Đã gửi T00\d/)).toBeVisible({ timeout: 15_000 });

  // Quầy bia gạch đúng chip của bàn
  const bar = await loginPage(browser, USERS.bar);
  await bar.goto("/kds/bar");
  const chip = bar.getByRole("button", { name: `Đã rót 2 ${BEER} cho bàn ${t}` });
  await expect(chip).toBeVisible({ timeout: 15_000 });
  await chip.click();
  await expect(chip).toHaveCount(0, { timeout: 15_000 });

  // Chạy bàn nhận món xong (realtime) → bưng → kiểm đồ & gửi thu ngân
  await waiter.goto(`/waiter/table/${table.table_id}`);
  await waiter.getByRole("button", { name: /Đã bưng \d+ món xong ra bàn/ }).click({ timeout: 15_000 });
  await waiter.getByRole("button", { name: "Kiểm đồ & tính tiền" }).click();
  await waiter.getByRole("button", { name: "Gửi yêu cầu thanh toán" }).click();
  await expect(waiter.getByText("Đang chờ Thu ngân tính tiền")).toBeVisible({ timeout: 15_000 });

  // Thu ngân: chọn bàn trong hàng đợi, tiền mặt 100.000 ⇒ tiền thừa, đã nhận tiền
  const cashier = await loginPage(browser, USERS.cashier, { width: 1366, height: 900 });
  await cashier.getByRole("button", { name: new RegExp(`^${t}\\b`) }).first().click();
  await cashier.getByRole("radio", { name: "Tiền mặt" }).click();
  for (const k of ["1", "0", "0", "000"]) await cashier.getByRole("button", { name: k, exact: true }).click();
  await cashier.getByRole("button", { name: "ĐÃ THU TIỀN & IN HÓA ĐƠN" }).click();
  await expect(cashier.getByText("Đã nhận tiền")).toBeVisible({ timeout: 15_000 });
  await expect(cashier.getByText("Trả lại khách")).toBeVisible();

  // Chạy bàn giải phóng (báo để quên đồ) → dọn xong ⇒ bàn trống
  await waiter.reload();
  await waiter.getByRole("button", { name: "Giải phóng bàn" }).first().click({ timeout: 15_000 });
  await waiter.getByRole("dialog").getByRole("button", { name: "Giải phóng bàn" }).click();
  await waiter.getByRole("button", { name: "Đã dọn xong — bàn trống" }).click({ timeout: 15_000 });
  await expect(waiter.getByText(/Trống · \d+ chỗ/)).toBeVisible({ timeout: 15_000 });

  for (const p of [waiter, bar, cashier]) await p.context().close();
});

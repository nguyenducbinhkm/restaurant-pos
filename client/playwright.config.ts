/** E2E (GĐ12) — chạy trên Microsoft Edge có sẵn của máy (không tải trình duyệt riêng).
 * Cần: API :8000 + Vite :5173 đang chạy, CSDL mẫu, đang trong giờ ca. Chạy: `npm run e2e` */
import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  fullyParallel: false,
  workers: 1,
  reporter: [["list"], ["html", { open: "never", outputFolder: "e2e-report" }]],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:5173",
    channel: "msedge",
    locale: "vi-VN",
    timezoneId: "Asia/Ho_Chi_Minh",
    screenshot: "only-on-failure",
    trace: "retain-on-failure",
  },
});

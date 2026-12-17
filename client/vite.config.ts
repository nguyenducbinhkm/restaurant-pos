/// <reference types="vitest/config" />
import { fileURLToPath, URL } from "node:url";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { defineConfig } from "vite";
import { VitePWA } from "vite-plugin-pwa";

// Dev: proxy /api và /ws sang FastAPI (cùng origin ⇒ không cần CORS, cookie/WS đơn giản)
export default defineConfig({
  plugins: [
    react(),
    tailwindcss(),
    // PWA (NFR-SUPP-02): cài lên điện thoại Chạy bàn / tablet KDS, mở toàn màn hình. API & WebSocket luôn đi mạng
    // (không lưu đệm dữ liệu nghiệp vụ) — chỉ lưu đệm vỏ ứng dụng để mở nhanh và hiện băng "Mất kết nối".
    VitePWA({
      registerType: "autoUpdate",
      includeAssets: ["favicon.png", "apple-touch-icon.png", "brand/logo.png", "brand/logo-160.png"],
      manifest: {
        name: "Nhà hàng Bia Hải Hưng — Phục vụ bàn",
        short_name: "Bia Hải Hưng",
        description: "Phục vụ bàn quán bia hơi: sơ đồ bàn, gọi món, bếp, thu ngân",
        lang: "vi",
        start_url: "/",
        display: "standalone",
        orientation: "any",
        background_color: "#FFFBEB",
        theme_color: "#D97706",
        icons: [
          { src: "/pwa-192.png", sizes: "192x192", type: "image/png" },
          { src: "/pwa-512.png", sizes: "512x512", type: "image/png" },
          { src: "/pwa-maskable-512.png", sizes: "512x512", type: "image/png", purpose: "maskable" },
        ],
      },
      workbox: {
        navigateFallback: "/index.html",
        navigateFallbackDenylist: [/^\/api\//, /^\/ws\//, /^\/health/, /^\/media\//],
        globPatterns: ["**/*.{js,css,html,svg,png,woff2}"],
      },
    }),
  ],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  server: {
    port: 5173,
    host: true,
    proxy: {
      "/api": { target: "http://127.0.0.1:8000", changeOrigin: true },
      "/health": { target: "http://127.0.0.1:8000", changeOrigin: true },
      "/media": { target: "http://127.0.0.1:8000", changeOrigin: true },
      "/ws": { target: "ws://127.0.0.1:8000", ws: true },
    },
  },
  test: {
    environment: "jsdom",
    include: ["src/**/*.test.{ts,tsx}"],   // e2e/ chạy bằng Playwright
    setupFiles: ["./src/test/setup.ts"],
    css: false,
  },
});

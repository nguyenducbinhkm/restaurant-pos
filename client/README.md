# RTSMS Client — React + TypeScript (Vite)

Giao diện v2 theo `3. Thiết Kế/.../Design_GiaoDien_KiemSoat_Lesson6a.md`.

## Chạy

```powershell
cd E:\PTTKHT\rtsms\client
npm install
```

```powershell
npm run dev
```

Mở http://localhost:5173 — Vite chuyển tiếp `/api`, `/ws`, `/health` sang FastAPI ở cổng 8000 (phải bật backend và MySQL trước). Tài khoản demo: `database/README.md`.

| Lệnh | Việc |
| :--- | :--- |
| `npm run dev` | Chạy dev (có trang xem bộ thành phần `/dev/ui`) |
| `npm run build` | Kiểm tra kiểu + build sản phẩm vào `dist/` |
| `npm test` | Chạy test (Vitest + Testing Library) |
| `npm run gen:api` | Sinh lại `src/shared/apiTypes.ts` từ `openapi.yaml` |

> Dùng TypeScript 5.x: TypeScript 7 chưa hỗ trợ API mà `openapi-typescript` cần.

## Cấu trúc

| Thư mục | Nội dung |
| :--- | :--- |
| `src/index.css` | Design Tokens v2 (Tailwind v4 `@theme`): màu nền, thương hiệu, 5 màu trạng thái bàn, chế độ tối KDS, font Be Vietnam Pro |
| `src/shared/apiClient.ts` | axios: gắn JWT + `X-Device-Id`, bóc `{data, meta}`, chuẩn hóa lỗi, 401 ⇒ đăng xuất; `postIdempotent` cho lệnh chống gửi trùng |
| `src/shared/apiTypes.ts` | Kiểu TypeScript sinh từ `openapi.yaml` |
| `src/shared/labels.ts` | Nhãn tiếng Việt cho mọi enum, 14 loại nhật ký, mã lỗi (quy tắc ngôn ngữ giao diện) |
| `src/shared/wsClient.ts` | WebSocket: ping 15s, nối lại 1→2→4→5s, đồng bộ bù, trạng thái kết nối, xử lý `session.revoked` |
| `src/shared/auth/` | Phiên đăng nhập (Zustand), mã thiết bị, `RequireRole`, tự khóa 30 phút |
| `src/shared/ui/` | Thành phần dùng chung: `Button`, `Input`, `Dialog`, `ConfirmDialog`, `TableTile`, `AreaTabs`, `MoneyText`, `ConnectionDot`, `NumericKeypad` |
| `src/shared/layouts/` | 5 khung theo vai trò: Lễ tân, Chạy bàn (3 tab dưới), KDS (tối, toàn màn hình), Thu ngân, Quản lý (menu trái) |
| `src/modules/<vai trò>/` | Màn hình từng phân hệ (cài dần từ Giai đoạn 4) |
| `src/pages/` | Đăng nhập (S00), 404, trang xem bộ thành phần |

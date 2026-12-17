# RTSMS — Hệ thống Phục vụ Bàn Nhà hàng Bia hơi

Mã nguồn cài đặt theo hồ sơ phân tích – thiết kế trong `E:\PTTKHT` (kế hoạch: `4. Cài Đặt/00_KeHoach_CaiDat.md`).

| Thư mục | Nội dung | Trạng thái |
| :--- | :--- | :--- |
| `database/` | Lược đồ MySQL 8 (29 bảng, 3NF), trigger, phân quyền, dữ liệu nền & quán mẫu | ✅ Giai đoạn 1 |
| `server/` | Backend FastAPI (Python 3.12) — xem `server/README.md` | ✅ Giai đoạn 2 (nền móng + UC-01) |
| `client/` | Frontend React + TypeScript — xem `client/README.md` | ✅ Giai đoạn 3 (nền móng + đăng nhập S00 + 5 khung vai trò) |
| `scripts/` | `mysql_dev.ps1` (bật/tắt MySQL dev), `init_db.ps1` (khởi tạo CSDL), `verify_db.py` (kiểm tra CSDL) | ✅ |

## Môi trường phát triển (Giai đoạn 0)

- Python 3.12 (`py -3.12`) — bản 3.15 trên máy vẫn giữ nguyên.
- MySQL 8.4 LTS bản ZIP tại `E:\PTTKHT\tools\mysql`, dữ liệu tại `E:\PTTKHT\tools\mysql-data`, cấu hình `E:\PTTKHT\tools\my.ini` (cổng 3306, chỉ nghe 127.0.0.1, múi giờ +07:00, utf8mb4).
- Node.js (đã có).
- Mật khẩu CSDL & khóa JWT nằm trong `.env` (không commit; mẫu ở `.env.example`).

## Lệnh thường dùng (PowerShell, tại thư mục `rtsms`)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\mysql_dev.ps1 start
```

```powershell
powershell -ExecutionPolicy Bypass -File scripts\init_db.ps1 -WithDemo
```

```powershell
py -3.12 scripts\verify_db.py
```

```powershell
powershell -ExecutionPolicy Bypass -File scripts\mysql_dev.ps1 stop
```

Tài khoản demo: xem `database/README.md`.

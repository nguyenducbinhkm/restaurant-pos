# RTSMS — Hệ thống phục vụ bàn · Nhà hàng Bia Hải Hưng

Phần mềm phục vụ bàn cho quán bia: Lễ tân xếp bàn & đặt bàn, Chạy bàn gọi món trên điện thoại, màn hình Bếp / Quầy bia,
Thu ngân (tiền mặt · VietQR · thẻ, gộp / tách hóa đơn, đóng ca), Quản lý (thực đơn, sơ đồ bàn, phân ca, báo cáo, nhật ký).

| Thư mục | Nội dung |
| :--- | :--- |
| `server/` | Backend **FastAPI** (Python 3.12) — API REST `/api/v1` + WebSocket `/ws/v1/connect` |
| `client/` | Frontend **React 19 + Vite** (PWA) |
| `database/` | Lược đồ MySQL 8 (29 bảng), trigger, phân quyền, dữ liệu nền & **quán mẫu** · [tài khoản demo](database/README.md) |
| `scripts/` | Khởi tạo / kiểm tra CSDL, sao lưu, chứng chỉ HTTPS, đo hiệu năng, sinh dữ liệu lớn, tạo `.docx` |

---

## 1. Cần cài trước

| Phần mềm | Phiên bản | Ghi chú |
| :--- | :--- | :--- |
| **Python** | 3.12 | Windows: cài từ python.org, kiểm tra `py -3.12 --version` |
| **Node.js** | ≥ 20 | kiểm tra `node -v` |
| **MySQL** | 8.4 (hoặc 8.0+) | Bản cài đặt thường (MySQL Installer, chạy dạng dịch vụ) là dễ nhất. Ghi nhớ mật khẩu `root`. |
| Git | bất kỳ | |

Các lệnh dưới đây chạy bằng **PowerShell** tại thư mục `rtsms` (thư mục chứa file này).

## 2. Cấu hình `.env`

```powershell
copy .env.example .env
notepad .env
```

Điền tối thiểu:

| Biến | Điền gì |
| :--- | :--- |
| `DB_ADMIN_USER`, `DB_ADMIN_PASSWORD` | `root` và mật khẩu root MySQL của bạn (chỉ dùng để tạo CSDL) |
| `DB_PASSWORD` | Tự đặt mật khẩu cho tài khoản ứng dụng `rtsms_app` — script sẽ tự tạo tài khoản này |
| `JWT_SECRET` | Chuỗi ngẫu nhiên ≥ 32 ký tự, vd chạy `py -3.12 -c "import secrets; print(secrets.token_urlsafe(48))"` |
| `SUPABASE_*` | *(Không bắt buộc)* Kho ảnh món — bỏ trống thì món hiện chữ cái đầu thay ảnh |

> `.env` chứa mật khẩu nên **không bao giờ commit** (đã có trong `.gitignore`).

## 3. Tạo cơ sở dữ liệu (kèm quán mẫu)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\init_db.ps1 -WithDemo
```

Script tự tìm `mysql.exe` (PATH hoặc `C:\Program Files\MySQL`; nếu không thấy, thêm `-MysqlExe "đường\dẫn\mysql.exe"`), tạo CSDL `rtsms`,
29 bảng, trigger, tài khoản `rtsms_app`, dữ liệu nền và quán mẫu (9 tài khoản, 24 bàn, 40 món, ca làm việc **hôm nay**, 2 lịch đặt).
Bỏ `-WithDemo` nếu muốn CSDL trống để nhập dữ liệu thật.

> Đang dùng MySQL bản ZIP (không cài dịch vụ)? Đặt `MYSQL_TOOLS_DIR` trong `.env` rồi bật bằng `scripts\mysql_dev.ps1 start`.

## 4. Cài thư viện

```powershell
cd server
py -3.12 -m venv .venv
.\.venv\Scripts\pip install -e .[dev]
.\.venv\Scripts\alembic.exe stamp head
cd ..\client
npm ci
cd ..
```

Kiểm tra CSDL (phải ra **18/18 đạt**):

```powershell
server\.venv\Scripts\python.exe scripts\verify_db.py
```

## 5. Chạy chương trình

**Cách 1 — phát triển** (2 cửa sổ PowerShell):

```powershell
server\.venv\Scripts\uvicorn.exe --app-dir server app.main:app --port 8000 --reload
```

```powershell
npm --prefix client run dev
```

Mở **http://localhost:5173** (điện thoại cùng Wi-Fi: `http://<IP-máy-tính>:5173`).

**Cách 2 — chạy thật, 1 cổng duy nhất** (giao diện đã build được máy chủ phục vụ luôn):

```powershell
npm --prefix client run build
server\.venv\Scripts\uvicorn.exe --app-dir server app.main:app --host 0.0.0.0 --port 8000
```

Mở **http://<IP-máy-chủ>:8000**.

### Đăng nhập thử

Tài khoản & mật khẩu demo: [database/README.md](database/README.md). Đăng nhập xong hệ thống tự mở đúng màn hình theo vai trò:

| Vai trò | Tài khoản | Màn hình |
| :--- | :--- | :--- |
| Quản lý | `quanly_nam` | `/manager/live` |
| Lễ tân | `letan_hoa` | `/receptionist/tables` |
| Thu ngân | `thungan_tuan` | `/cashier/pos` |
| Bếp / Quầy bia | `bep_long` / `quaybia_dung` | `/kds/kitchen` / `/kds/bar` |
| Chạy bàn | `chaybantn_lan` | `/waiter/tables` (nên mở trên điện thoại) |

> Quán mẫu có ca **09:00–17:00** và **17:00–23:00** của ngày chạy `init_db`. Ngoài các giờ đó (hoặc sang ngày hôm sau) sẽ báo
> "chưa có ca làm việc đang mở" ⇒ đăng nhập Quản lý → **Sơ đồ bàn & Phân ca** → tạo ca cho giờ hiện tại và phân khu cho Chạy bàn,
> hoặc chạy lại `init_db.ps1 -WithDemo`.

## 6. Kiểm thử

**Dừng máy chủ API trước** khi chạy pytest (test dùng chung CSDL và tác vụ nền của API ghi thật vào CSDL).

```powershell
cd server; .\.venv\Scripts\python.exe -m pytest -q; cd ..                    # 99 test backend
npm --prefix client run test                                                     # 10 test giao diện
npm --prefix client run e2e                                                      # 9 test E2E (cần API + Vite đang chạy, Microsoft Edge)
```

## 7. Công cụ khác (`scripts/`)

| Lệnh | Việc |
| :--- | :--- |
| `powershell -File scripts\backup.ps1` | Sao lưu CSDL → `backups\` (`-Register`: tự chạy 23:30 hằng ngày; `-Restore <tệp>`: khôi phục) |
| `server\.venv\Scripts\python.exe scripts\make_cert.py <IP>` | Tạo chứng chỉ HTTPS nội bộ (để điện thoại cài được PWA) → `certs\` |
| `server\.venv\Scripts\python.exe scripts\perf_smoke.py` | Đo hiệu năng & độ trễ realtime (tạo dữ liệu thử — khởi tạo lại CSDL sau đó) |
| `server\.venv\Scripts\python.exe scripts\gen_bulk_invoices.py` | Sinh 15.000 hóa đơn giả lập để đo báo cáo |

## 8. Lỗi thường gặp

| Hiện tượng | Cách xử lý |
| :--- | :--- |
| `init_db.ps1` báo không tìm thấy `mysql.exe` | Thêm `-MysqlExe "C:\Program Files\MySQL\MySQL Server 8.4\bin\mysql.exe"` |
| `Access denied for user 'root'` | Sai `DB_ADMIN_PASSWORD` trong `.env` |
| PowerShell chặn chạy script | Dùng đúng cú pháp `powershell -ExecutionPolicy Bypass -File ...` |
| Đăng nhập xong báo "chưa có ca làm việc" | Xem ghi chú mục 5 |
| Trang trắng ở `localhost:5173` | Kiểm tra cửa sổ `uvicorn` còn chạy ở cổng 8000 |
| Món không có ảnh | Chưa cấu hình `SUPABASE_*` — không ảnh hưởng chức năng khác |

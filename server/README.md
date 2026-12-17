# RTSMS Server — FastAPI (Python 3.12)

## Cài đặt & chạy

```powershell
cd E:\PTTKHT\rtsms\server
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
```

```powershell
.venv\Scripts\uvicorn app.main:app --reload --port 8000
```

- Tài liệu API tương tác: http://127.0.0.1:8000/docs
- Kiểm tra sức khỏe: http://127.0.0.1:8000/health
- WebSocket: `ws://127.0.0.1:8000/ws/v1/connect?token=<jwt>&device_id=<id>[&station=KITCHEN|BEER_BAR]`
- Cấu hình đọc từ `rtsms/.env` (xem `app/config.py`). MySQL dev phải đang chạy (`scripts\mysql_dev.ps1 start`).

## Kiểm thử & chất lượng mã

```powershell
.venv\Scripts\python -m pytest
```

```powershell
.venv\Scripts\ruff check app tests
```

Test chạy trên CSDL dev, mỗi test bọc trong giao dịch và bị ROLLBACK — không để lại dữ liệu.

## Cấu trúc (Lesson10 Mục 3.1)

| Thư mục | Nội dung |
| :--- | :--- |
| `app/config.py`, `app/db.py` | Cấu hình; engine MySQL; `UnitOfWork` (1 giao dịch / nghiệp vụ, phát sự kiện realtime **sau commit**) |
| `app/domain/enums.py` | Toàn bộ enum (8 máy trạng thái = 32 giá trị + enum phụ) |
| `app/domain/models/` | 29 ORM model khớp `database/schema.sql` (có test đối chiếu) |
| `app/domain/repositories/` | `BaseRepository[T]` + repository nhân sự/phiên/ca/phân công/cấu hình |
| `app/domain/state_guards.py` | 8 bảng chuyển trạng thái + `guarded_update` (UPDATE có điều kiện, sai ⇒ 409) |
| `app/infra/errors.py` | Lỗi nghiệp vụ chuẩn & JSON Envelope lỗi |
| `app/infra/security.py` | bcrypt, JWT, phiên CSDL, hết phiên 30 phút, `require_roles(...)` |
| `app/infra/audit.py` | `AuditLogService.write_immutable()` / `query()` |
| `app/infra/idempotency.py` | `X-Idempotency-Key` + `IdempotencyGuard` |
| `app/infra/clock.py` | Đồng hồ có thể tua (test khóa bàn 60p, No-show, khóa đăng nhập) |
| `app/infra/subsystems/` | 4 hệ thống con: `realtime` (WebSocket), `printing` (K80, giả lập), `payment_gateway` (VietQR EMVCo, giả lập), `report_export` (PDF/Excel); chọn hiện thực tại `registry.py` |
| `app/modules/pkg1..pkg5/` | Router · Service · Schemas theo 5 phân mục (GĐ2: UC-01; còn lại cài ở GĐ4–10) |
| `migrations/` | Alembic (baseline `0001_baseline` = `schema.sql`) |

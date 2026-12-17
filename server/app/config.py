"""Cấu hình ứng dụng — đọc từ tệp .env ở thư mục gốc rtsms (pydantic-settings)."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]  # .../rtsms


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", env_file_encoding="utf-8", extra="ignore")

    # --- CSDL ---
    db_host: str = "127.0.0.1"
    db_port: int = 3306
    db_name: str = "rtsms"
    db_user: str = "rtsms_app"
    db_password: str = ""
    db_admin_user: str = "root"          # chỉ dùng cho migration (Alembic) — cần quyền DDL
    db_admin_password: str = ""

    # --- Bảo mật (NFR-CONS-01) ---
    jwt_secret: str
    jwt_algorithm: str = "HS256"
    access_token_ttl_minutes: int = 12 * 60       # tối đa 1 ca; phiên còn bị thu hồi khi chốt ca
    idle_timeout_minutes: int = 30                # khóa phiên POS/Web sau 30 phút không thao tác
    max_failed_logins: int = 5
    login_lock_minutes: int = 5
    bcrypt_cost: int = 12

    # --- Múi giờ ---
    app_timezone: str = "+07:00"

    # --- Thiết bị & cổng thanh toán (adapter: mock | escpos | napas) ---
    printer_adapter: str = "mock"
    scheduler_enabled: bool = True          # tác vụ nền khóa bàn 60p / cảnh báo không đến (tắt trong pytest)
    printer_host: str = "192.168.1.100"
    printer_port: int = 9100
    printout_dir: Path = REPO_ROOT / "printouts"
    payment_adapter: str = "mock"
    vietqr_bank_bin: str = "970436"               # BIN ngân hàng (ví dụ Vietcombank)
    vietqr_account_no: str = "0011000000000"
    vietqr_account_name: str = "QUAN BIA HOI RTSMS"
    vietqr_webhook_secret: str = "dev-webhook-secret"
    report_font_path: str = r"C:\Windows\Fonts\arial.ttf"
    # Supabase Storage — ảnh món ăn (khóa bí mật chỉ dùng phía máy chủ; trình duyệt lấy ảnh qua /media/...)
    supabase_url: str = ""
    supabase_key: str = ""
    supabase_bucket: str = "images"
    client_dist_dir: str = str(REPO_ROOT / "client" / "dist")   # giao diện đã build (GĐ13.1); không có thì bỏ qua

    # --- Khác ---
    env: str = "dev"                              # dev | test | prod
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    @property
    def database_url(self) -> str:
        return (
            f"mysql+pymysql://{self.db_user}:{self.db_password}@{self.db_host}:{self.db_port}/"
            f"{self.db_name}?charset=utf8mb4"
        )

    @property
    def admin_database_url(self) -> str:
        return (
            f"mysql+pymysql://{self.db_admin_user}:{self.db_admin_password}@{self.db_host}:{self.db_port}/"
            f"{self.db_name}?charset=utf8mb4"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()

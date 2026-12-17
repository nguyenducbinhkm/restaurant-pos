"""Kiểm tra nhanh CSDL RTSMS sau khi khởi tạo (Giai đoạn 1).

Chạy: py -3.12 scripts/verify_db.py   (cần MySQL đang chạy, .env đã có)
Không cần thư viện ngoài — gọi mysql.exe qua subprocess.
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys

sys.stdout.reconfigure(encoding="utf-8")  # in tiếng Việt đúng trên console Windows
ROOT = pathlib.Path(__file__).resolve().parents[1]
MYSQL = os.environ.get("MYSQL_EXE", r"E:\PTTKHT\tools\mysql\bin\mysql.exe")


def load_env() -> dict[str, str]:
    cfg = {}
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            cfg[k.strip()] = v.strip()
    return cfg


CFG = load_env()


def run(sql: str, admin: bool = True) -> tuple[int, str, str]:
    user = CFG["DB_ADMIN_USER"] if admin else CFG["DB_USER"]
    pwd = CFG["DB_ADMIN_PASSWORD"] if admin else CFG["DB_PASSWORD"]
    env = dict(os.environ, MYSQL_PWD=pwd)
    p = subprocess.run(
        [MYSQL, "--protocol=TCP", f"-h{CFG['DB_HOST']}", f"-P{CFG['DB_PORT']}", f"-u{user}",
         "--default-character-set=utf8mb4", "-N", "-B", "rtsms"],
        input=sql, capture_output=True, text=True, encoding="utf-8", env=env,
    )
    return p.returncode, p.stdout.strip(), p.stderr.strip()


results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok, detail))


def scalar(sql: str, admin: bool = True) -> str:
    rc, out, err = run(sql, admin)
    if rc != 0:
        raise RuntimeError(err)
    return out


# 1. Cấu trúc
n_tables = scalar("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='rtsms' AND table_type='BASE TABLE' AND table_name <> 'alembic_version';")
check("Có đúng 29 bảng", n_tables == "29", n_tables)
n_views = scalar("SELECT COUNT(*) FROM information_schema.views WHERE table_schema='rtsms';")
check("Có view v_table_order_totals", n_views == "1", n_views)
n_trg = scalar("SELECT COUNT(*) FROM information_schema.triggers WHERE trigger_schema='rtsms';")
check("Có 5 trigger", n_trg == "5", n_trg)
n_fk = scalar("SELECT COUNT(*) FROM information_schema.referential_constraints WHERE constraint_schema='rtsms';")
check("Có khóa ngoại", int(n_fk) >= 50, f"{n_fk} khóa ngoại")

# 2. Dữ liệu nền & quán mẫu
counts = scalar(
    "SELECT CONCAT_WS(',', (SELECT COUNT(*) FROM roles),(SELECT COUNT(*) FROM preparation_stations),"
    "(SELECT COUNT(*) FROM employees),(SELECT COUNT(*) FROM areas),(SELECT COUNT(*) FROM dining_tables),"
    "(SELECT COUNT(*) FROM menu_items),(SELECT COUNT(*) FROM shifts),(SELECT COUNT(*) FROM shift_assignments),"
    "(SELECT COUNT(*) FROM promotions),(SELECT COUNT(*) FROM reservations));"
)
check("Số lượng dữ liệu mẫu (5,2,9,3,24,40,2,7,2,2)", counts == "5,2,9,3,24,40,2,7,2,2", counts)
name = scalar("SELECT name FROM menu_items WHERE item_code='MN-034';")
check("Tiếng Việt lưu đúng (utf8mb4)", name == "Lẩu riêu cua bắp bò", name)
tz = scalar("SELECT @@global.time_zone;")
check("Múi giờ máy chủ +07:00", tz == "+07:00", tz)

# 3. Trigger nhật ký bất biến (kể cả tài khoản quản trị)
# Chèn bản ghi thử trong transaction chưa commit → client thoát khi lỗi nên tự ROLLBACK, không để lại rác
probe = ("START TRANSACTION; INSERT INTO audit_logs (action_type,target_entity,target_id,reason,actor_id)"
         " VALUES ('CONFIG_CHANGED','system_configs','1','verify',1); ")
rc, _, err = run(probe + "UPDATE audit_logs SET reason='sua' WHERE reason='verify';")
check("Trigger chặn UPDATE audit_logs", rc != 0 and "bat bien" in err, err[:80])
rc, _, err = run(probe + "DELETE FROM audit_logs WHERE reason='verify';")
check("Trigger chặn DELETE audit_logs", rc != 0 and "bat bien" in err, err[:80])

# 4. Quyền tài khoản ứng dụng
rc, _, err = run("UPDATE audit_logs SET reason='x' WHERE log_id=0;", admin=False)
check("rtsms_app không có quyền UPDATE audit_logs", rc != 0 and "denied" in err.lower(), err[:80])
rc, out, _ = run("SELECT COUNT(*) FROM menu_items;", admin=False)
check("rtsms_app đọc được dữ liệu", rc == 0 and out == "40", out)

# 5. Ràng buộc CHECK
rc, _, err = run("INSERT INTO reservations (reservation_code,customer_name,customer_phone,arrival_time,party_size,status,created_by)"
                 " VALUES ('T-X','A','12345',NOW()+INTERVAL 1 DAY,2,'BOOKED',2);")
check("CHECK chặn SĐT sai định dạng", rc != 0 and "ck_res_phone" in err, err[:80])
rc, _, err = run("UPDATE system_configs SET vat_rate=5 WHERE config_id=1;")
check("CHECK chặn VAT ngoài {0,8,10}", rc != 0 and "ck_config_vat" in err, err[:80])

# 6. Luồng giao dịch mẫu trong 1 transaction rồi ROLLBACK (cột sinh, view, trigger hóa đơn PAID)
flow = """
START TRANSACTION;
INSERT INTO table_orders (order_code,shift_id,opened_by,guest_count) VALUES ('ORD-VERIFY',2,6,4);
SET @o = LAST_INSERT_ID();
INSERT INTO table_order_tables (order_id,table_id,is_primary) VALUES (@o,1,TRUE);
INSERT INTO order_tickets (order_id,ticket_number,ticket_type,created_by,idempotency_key)
  VALUES (@o,'T001','INITIAL',6,'00000000-0000-4000-8000-000000000001');
SET @t = LAST_INSERT_ID();
INSERT INTO order_items (ticket_id,menu_item_id,station_id,quantity,locked_unit_price)
  SELECT @t, menu_item_id, station_id, 4, current_price FROM menu_items WHERE item_code='MN-001';
INSERT INTO order_items (ticket_id,menu_item_id,station_id,quantity,locked_unit_price)
  SELECT @t, menu_item_id, station_id, 1, current_price FROM menu_items WHERE item_code='MN-034';
SELECT CONCAT('total=', items_total) FROM v_table_order_totals WHERE order_id=@o;
INSERT INTO invoices (invoice_number,shift_id,cashier_id,subtotal,discount_amount,vat_rate,deposit_deducted)
  VALUES ('HD-VERIFY',2,3,2095000,104750,8,500000);
SET @i = LAST_INSERT_ID();
SELECT CONCAT('vat=',vat_amount,';due=',amount_due) FROM invoices WHERE invoice_id=@i;
UPDATE invoices SET status='PAID', paid_at=NOW() WHERE invoice_id=@i;
UPDATE invoices SET print_count=print_count+1, print_status='PRINTED' WHERE invoice_id=@i;
SELECT 'reprint_ok';
UPDATE invoices SET subtotal=1 WHERE invoice_id=@i;
"""
rc, out, err = run(flow)
lines = out.splitlines()
check("View tính tổng đơn (4×15.000 + 380.000 = 440.000)", "total=440000" in lines, out.replace("\n", " | "))
check("Cột sinh VAT & phải trả (159.220 / 1.649.470 như ví dụ thiết kế)", "vat=159220;due=1649470" in lines, "")
check("Hóa đơn PAID vẫn in lại được", "reprint_ok" in lines, "")
check("Trigger chặn sửa số liệu hóa đơn PAID", rc != 0 and "PAID bi khoa" in err, err[:80])
run("ROLLBACK;")  # phiên trên đã kết thúc khi lỗi; chạy lại cho chắc
left = scalar("SELECT COUNT(*) FROM table_orders WHERE order_code='ORD-VERIFY';")
check("Giao dịch kiểm thử không để lại dữ liệu", left == "0", left)

# Kết quả
width = max(len(n) for n, _, _ in results)
fails = 0
for n, ok, d in results:
    fails += not ok
    print(f"[{'ĐẠT ' if ok else 'LỖI '}] {n.ljust(width)}  {d}")
print(f"\n{len(results) - fails}/{len(results)} kiểm tra đạt")
sys.exit(1 if fails else 0)

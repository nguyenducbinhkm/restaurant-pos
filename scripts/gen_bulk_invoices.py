"""Sinh dữ liệu khối lượng lớn để đo báo cáo (GĐ12 — NFR-PERF-04): N hóa đơn đã thanh toán rải đều D ngày trước hôm nay.

    server\\.venv\\Scripts\\python.exe scripts\\gen_bulk_invoices.py --invoices 15000 --days 30

Mỗi hóa đơn = 1 phiên bàn (PAID) · 1 phiếu · 3 món đã phục vụ (giá chốt) · 1 hóa đơn PAID · 1 giao dịch SUCCESS
(tiền mặt / VietQR / thẻ). Mỗi ngày tạo 2 ca CLOSED riêng ("Ca sáng BULK", "Ca tối BULK"). Chèn hàng loạt bằng
executemany trong 1 giao dịch. CHỈ dùng trên CSDL thử — khởi tạo lại bằng scripts\\init_db.ps1 -WithDemo sau khi đo.
"""
from __future__ import annotations

import argparse
import random
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
from sqlalchemy import text  # noqa: E402

from app.db import SessionLocal  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--invoices", type=int, default=15000)
    ap.add_argument("--days", type=int, default=30)
    a = ap.parse_args()
    rnd = random.Random(20261217)
    s = SessionLocal()
    t0 = time.perf_counter()
    menu = s.execute(text("SELECT menu_item_id, name, station_id, current_price FROM menu_items WHERE is_active = 1")).all()
    tables = [r[0] for r in s.execute(text("SELECT table_id FROM dining_tables WHERE is_active = 1"))]
    cashier = s.execute(text("SELECT employee_id FROM employees WHERE role_id = 'CASHIER' LIMIT 1")).scalar()
    waiter = s.execute(text("SELECT employee_id FROM employees WHERE role_id = 'WAITER' LIMIT 1")).scalar()
    vat = float(s.execute(text("SELECT vat_rate FROM system_configs LIMIT 1")).scalar())
    oid, tid, iid, inv_id, sid = (int(s.execute(text(f"SELECT COALESCE(MAX({c}), 0) FROM {t}")).scalar()) for t, c in (
        ("table_orders", "order_id"), ("order_tickets", "ticket_id"), ("order_items", "order_item_id"),
        ("invoices", "invoice_id"), ("shifts", "shift_id")))

    shifts, shift_rows = {}, []
    today = date.today()
    for d in range(a.days, 0, -1):
        day = today - timedelta(days=d)
        for name, h0, h1 in (("Ca sáng BULK", 9, 17), ("Ca tối BULK", 17, 23)):
            sid += 1
            shifts[(day, h0)] = sid
            shift_rows.append({"id": sid, "d": day, "n": name, "st": datetime.combine(day, datetime.min.time()) + timedelta(hours=h0),
                               "en": datetime.combine(day, datetime.min.time()) + timedelta(hours=h1)})
    s.execute(text("INSERT INTO shifts (shift_id, shift_date, shift_name, start_time, end_time, status) "
                   "VALUES (:id, :d, :n, :st, :en, 'CLOSED')"), shift_rows)

    orders, tickets, items, invoices, links, lines, txns = [], [], [], [], [], [], []
    methods = ["CASH"] * 5 + ["VIETQR"] * 4 + ["CARD"]
    for k in range(a.invoices):
        day = today - timedelta(days=1 + k % a.days)
        hour = rnd.choice([11, 12, 13, 17, 18, 18, 19, 19, 19, 20, 20, 21, 22])
        opened = datetime.combine(day, datetime.min.time()) + timedelta(hours=hour, minutes=rnd.randint(0, 50))
        paid = opened + timedelta(minutes=rnd.randint(40, 120))
        sh = shifts[(day, 9 if paid.hour < 17 else 17)]
        oid += 1
        tid += 1
        inv_id += 1
        orders.append({"id": oid, "code": f"BULK-{oid:07d}", "sh": sh, "by": waiter, "g": rnd.randint(2, 8), "o": opened,
                       "w": paid - timedelta(minutes=5), "p": paid})
        tickets.append({"id": tid, "o": oid, "by": waiter, "at": opened + timedelta(minutes=2)})
        subtotal = 0
        for m in rnd.sample(menu, 3):
            iid += 1
            q = rnd.randint(1, 6)
            price = int(m[3])
            subtotal += q * price
            items.append({"id": iid, "t": tid, "m": m[0], "st": m[2], "q": q, "p": price,
                          "s": opened + timedelta(minutes=3), "r": opened + timedelta(minutes=rnd.randint(5, 25)),
                          "v": opened + timedelta(minutes=rnd.randint(26, 35))})
            lines.append({"inv": inv_id, "oi": iid, "tn": "BULK", "name": m[1][:100], "q": q, "p": price})
        invoices.append({"id": inv_id, "num": f"HDB{inv_id:08d}", "sh": sh, "c": cashier, "sub": subtotal, "vat": vat,
                         "c_at": paid - timedelta(minutes=3), "p": paid})
        links.append({"inv": inv_id, "o": oid})
        due = subtotal + round(subtotal * vat / 100)
        method = rnd.choice(methods)
        txns.append({"inv": inv_id, "sh": sh, "c": cashier, "m": method, "a": due,
                     "r": due if method == "CASH" else None, "c_at": paid, "p": paid})

    s.execute(text("INSERT INTO table_orders (order_id, order_code, shift_id, opened_by, guest_count, status, opened_at, "
                   "waiting_payment_at, paid_at) VALUES (:id, :code, :sh, :by, :g, 'PAID', :o, :w, :p)"), orders)
    s.execute(text("INSERT INTO table_order_tables (order_id, table_id, is_primary) VALUES (:o, :t, 1)"),
              [{"o": o["id"], "t": rnd.choice(tables)} for o in orders])
    s.execute(text("INSERT INTO order_tickets (ticket_id, order_id, ticket_number, ticket_type, priority_level, created_by, "
                   "sent_at, print_status) VALUES (:id, :o, 'T001', 'INITIAL', 'NORMAL', :by, :at, 'NOT_REQUIRED')"), tickets)
    s.execute(text("INSERT INTO order_items (order_item_id, ticket_id, menu_item_id, station_id, quantity, locked_unit_price, "
                   "item_status, started_at, ready_at, served_at) VALUES (:id, :t, :m, :st, :q, :p, 'DA_PHUC_VU', :s, :r, :v)"), items)
    s.execute(text("INSERT INTO invoices (invoice_id, invoice_number, shift_id, cashier_id, invoice_type, subtotal, "
                   "discount_amount, vat_rate, deposit_deducted, status, print_status, print_count, created_at, paid_at) "
                   "VALUES (:id, :num, :sh, :c, 'SINGLE', :sub, 0, :vat, 0, 'PAID', 'PRINTED', 1, :c_at, :p)"), invoices)
    s.execute(text("INSERT INTO invoice_orders (invoice_id, order_id) VALUES (:inv, :o)"), links)
    s.execute(text("INSERT INTO invoice_lines (invoice_id, order_item_id, table_number, item_name, quantity, unit_price, "
                   "line_discount) VALUES (:inv, :oi, :tn, :name, :q, :p, 0)"), lines)
    s.execute(text("INSERT INTO payment_transactions (invoice_id, shift_id, cashier_id, method, amount, received_amount, "
                   "status, created_at, paid_at) VALUES (:inv, :sh, :c, :m, :a, :r, 'SUCCESS', :c_at, :p)"), txns)
    s.commit()
    print(f"Đã tạo {len(invoices)} hóa đơn, {len(items)} dòng món, {len(shift_rows)} ca trong {time.perf_counter() - t0:.1f} giây")


if __name__ == "__main__":
    main()

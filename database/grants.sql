-- =====================================================================================
-- RTSMS — Phân quyền tài khoản CSDL cho ứng dụng (chạy bằng tài khoản quản trị MySQL)
-- Tài khoản 'rtsms_app'@'localhost' được tạo bởi scripts/init_db.ps1 (mật khẩu lấy từ .env).
-- Nguyên tắc: ứng dụng chỉ được INSERT/SELECT trên audit_logs (lớp bảo vệ thứ 2 bên cạnh trigger).
-- =====================================================================================
USE rtsms;

GRANT SELECT, INSERT, UPDATE, DELETE ON rtsms.roles                 TO 'rtsms_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON rtsms.employees             TO 'rtsms_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON rtsms.shifts                TO 'rtsms_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON rtsms.user_sessions         TO 'rtsms_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON rtsms.areas                 TO 'rtsms_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON rtsms.shift_assignments     TO 'rtsms_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON rtsms.dining_tables         TO 'rtsms_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON rtsms.reservations          TO 'rtsms_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON rtsms.reservation_tables    TO 'rtsms_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON rtsms.menu_categories       TO 'rtsms_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON rtsms.preparation_stations  TO 'rtsms_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON rtsms.menu_items            TO 'rtsms_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON rtsms.table_orders          TO 'rtsms_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON rtsms.table_order_tables    TO 'rtsms_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON rtsms.deposit_payments      TO 'rtsms_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON rtsms.order_tickets         TO 'rtsms_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON rtsms.order_items           TO 'rtsms_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON rtsms.service_incidents     TO 'rtsms_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON rtsms.notifications         TO 'rtsms_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON rtsms.promotions            TO 'rtsms_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON rtsms.invoices              TO 'rtsms_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON rtsms.invoice_orders        TO 'rtsms_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON rtsms.invoice_lines         TO 'rtsms_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON rtsms.payment_transactions  TO 'rtsms_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON rtsms.order_adjustment_logs TO 'rtsms_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON rtsms.handover_notes        TO 'rtsms_app'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON rtsms.shift_closing_reports TO 'rtsms_app'@'localhost';
GRANT SELECT, INSERT, UPDATE         ON rtsms.system_configs        TO 'rtsms_app'@'localhost';
GRANT SELECT, INSERT                 ON rtsms.audit_logs            TO 'rtsms_app'@'localhost';
GRANT SELECT                         ON rtsms.v_table_order_totals  TO 'rtsms_app'@'localhost';

FLUSH PRIVILEGES;

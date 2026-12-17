-- =====================================================================================
-- RTSMS — Dữ liệu nền bắt buộc (chạy sau schema.sql & triggers.sql)
--   * 5 vai trò RBAC (default_screen theo giao diện v2)
--   * 2 trạm chế biến KDS
--   * 1 dòng cấu hình hệ thống mặc định
-- Tài khoản Quản lý đầu tiên: tạo bằng seed_demo.sql (môi trường dev)
-- hoặc script tạo quản trị viên khi cài đặt thật.
-- =====================================================================================
USE rtsms;
SET NAMES utf8mb4;

INSERT INTO roles (role_id, role_name, default_screen) VALUES
  ('RECEPTIONIST', 'Lễ tân',          '/receptionist/tables'),
  ('WAITER',       'Nhân viên chạy bàn', '/waiter/tables'),
  ('KITCHEN_BAR',  'Bếp / Quầy bia',  '/kds/kitchen'),
  ('CASHIER',      'Thu ngân',        '/cashier/pos'),
  ('MANAGER',      'Quản lý',         '/manager/live');

INSERT INTO preparation_stations (station_id, station_name) VALUES
  ('KITCHEN',  'Bếp món ăn'),
  ('BEER_BAR', 'Quầy bia & Đồ uống');

INSERT INTO system_configs (config_id, vat_rate, lock_before_minutes, no_show_grace_min, kds_warn_yellow_min, kds_warn_red_min)
VALUES (1, 8.00, 60, 15, 10, 20);

-- =====================================================================================
-- RTSMS — Dữ liệu QUÁN MẪU cho môi trường phát triển / demo (KHÔNG dùng khi triển khai thật)
-- Chạy sau seed_data.sql. Tài khoản & mật khẩu demo: xem database/README.md
--   * 9 nhân viên (đủ 5 vai trò) — mật khẩu đã băm bcrypt cost 12
--   * 3 khu vực, 24 bàn (có vị trí sơ đồ pos_x/pos_y)
--   * 6 danh mục, 40 món (đúng trạm Bếp / Quầy bia)
--   * 2 ca trong ngày hiện tại + phân công khu vực
--   * 2 khuyến mãi, 2 lịch đặt bàn tối nay
-- =====================================================================================
USE rtsms;
SET NAMES utf8mb4;
SET time_zone = '+07:00';

-- ---------- Nhân viên ----------
INSERT INTO employees (employee_id, username, password_hash, full_name, phone, role_id) VALUES
  (1, 'quanly_nam',     '$2b$12$ctr5wvL4/rZ9CJ24Pg.yGObANgnz/JyMBhvMylNMHWG2QmRM8EBeu',     'Nguyễn Văn Nam',   '0901000001', 'MANAGER'),
  (2, 'letan_hoa',      '$2b$12$Y1y36FCHU2JSDpePxB1zeOPHdSx8mZafHwkcY7Zfp3lYxYeBQQ8VS',      'Trần Thị Hoa',     '0901000002', 'RECEPTIONIST'),
  (3, 'thungan_tuan',   '$2b$12$sN7I674Pilb3yP2s9gQCqe0ir0UbkvFYodYNQa4yiA0mbVeJ6dSZS',   'Lê Minh Tuấn',     '0901000003', 'CASHIER'),
  (4, 'bep_long',       '$2b$12$O7vwP2hQd7gQeKWTcHji0e91YLcqWZQ6SqLBiH6FwdK.kRrXzrSTK',       'Phạm Văn Long',    '0901000004', 'KITCHEN_BAR'),
  (5, 'quaybia_dung',   '$2b$12$TWN2BfELBCgxXacojZnHTeHnFIs3scG.W1j1GMzebQ1sbLFRV7JOW',   'Hoàng Văn Dũng',   '0901000005', 'KITCHEN_BAR'),
  (6, 'chaybantn_lan',  '$2b$12$Y6ZOWGNIVUWsOdF/GSykUuifwIev.kO1Bfi7OOiVr2/KVjmuqxU5K',  'Đỗ Thị Lan',       '0901000006', 'WAITER'),
  (7, 'chaybantn_minh', '$2b$12$MZdcfrN/9xUnxzlCyVjfh.1vz.VRVK7i7s3Q2MLuMtB/Lvck7l4wm', 'Vũ Đức Minh',      '0901000007', 'WAITER'),
  (8, 'chaybannt_hung', '$2b$12$GisVSLrJIpJyMdtH7yz.UOP/c8bBnCv..UNzT8glYLEMqegNPeP0C', 'Bùi Quang Hùng',   '0901000008', 'WAITER'),
  (9, 'chaybannt_nam',  '$2b$12$ePnjlAQdTzMmWBgXJ2K83.kyiho4IDw6VQJ768KvL.C2aLERoxd4O',  'Trần Văn Nam',     '0901000009', 'WAITER');

UPDATE system_configs SET updated_by = 1 WHERE config_id = 1;

-- ---------- Khu vực & bàn ----------
INSERT INTO areas (area_id, area_name, floor, display_order) VALUES
  (1, 'Trong nhà',  'Tầng 1', 1),
  (2, 'Ngoài trời', 'Sân',    2),
  (3, 'Phòng VIP',  'Tầng 2', 3);

INSERT INTO dining_tables (table_number, area_id, capacity, pos_x, pos_y) VALUES
  ('A01',1,4,0,0),('A02',1,4,1,0),('A03',1,6,2,0),('A04',1,6,3,0),('A05',1,6,4,0),('A06',1,6,5,0),
  ('A07',1,8,0,1),('A08',1,6,1,1),('A09',1,4,2,1),('A10',1,4,3,1),('A11',1,4,4,1),('A12',1,4,5,1),
  ('NT01',2,6,0,0),('NT02',2,6,1,0),('NT03',2,4,2,0),('NT04',2,8,3,0),
  ('NT05',2,6,0,1),('NT06',2,6,1,1),('NT07',2,8,2,1),('NT08',2,4,3,1),
  ('V01',3,10,0,0),('V02',3,10,1,0),('V03',3,12,0,1),('V04',3,12,1,1);

-- ---------- Thực đơn ----------
INSERT INTO menu_categories (category_id, category_name, display_order) VALUES
  (1, 'Bia & Đồ uống', 1),
  (2, 'Khai vị',       2),
  (3, 'Món nhậu',      3),
  (4, 'Nướng',         4),
  (5, 'Lẩu',           5),
  (6, 'Cơm & Món no',  6);

INSERT INTO menu_items (item_code, name, category_id, station_id, current_price, unit, prep_time_minutes, is_sealed_packaged, is_quick_pick, is_special) VALUES
  -- Bia & Đồ uống (Quầy bia)
  ('MN-001','Bia hơi Hà Nội (cốc 500ml)',1,'BEER_BAR', 15000,'cốc', 1,FALSE,TRUE ,TRUE ),
  ('MN-002','Bia hơi tháp 3 lít',        1,'BEER_BAR',120000,'tháp',3,FALSE,FALSE,FALSE),
  ('MN-003','Bia Hà Nội chai',           1,'BEER_BAR', 20000,'chai',1,TRUE ,FALSE,FALSE),
  ('MN-004','Bia Sài Gòn chai',          1,'BEER_BAR', 18000,'chai',1,TRUE ,FALSE,FALSE),
  ('MN-005','Bia Tiger lon',             1,'BEER_BAR', 25000,'lon', 1,TRUE ,FALSE,FALSE),
  ('MN-006','Bia Heineken lon',          1,'BEER_BAR', 30000,'lon', 1,TRUE ,FALSE,FALSE),
  ('MN-007','Trà đá',                    1,'BEER_BAR',  3000,'cốc', 1,FALSE,TRUE ,FALSE),
  ('MN-008','Coca-Cola lon',             1,'BEER_BAR', 15000,'lon', 1,TRUE ,FALSE,FALSE),
  ('MN-009','Nước suối',                 1,'BEER_BAR', 10000,'chai',1,TRUE ,FALSE,FALSE),
  ('MN-010','Nước chanh tươi',           1,'BEER_BAR', 20000,'cốc', 3,FALSE,FALSE,FALSE),
  ('MN-011','Rượu nếp cái hoa vàng',     1,'BEER_BAR', 60000,'chai',1,TRUE ,FALSE,FALSE),
  ('MN-012','Khăn lạnh',                 1,'BEER_BAR',  2000,'cái', 1,TRUE ,FALSE,FALSE),
  -- Khai vị (Bếp)
  ('MN-013','Lạc rang húng lìu',         2,'KITCHEN', 25000,'đĩa', 3,FALSE,TRUE ,FALSE),
  ('MN-014','Lạc luộc',                  2,'KITCHEN', 25000,'đĩa', 3,FALSE,FALSE,FALSE),
  ('MN-015','Dưa chuột chẻ',             2,'KITCHEN', 20000,'đĩa', 3,FALSE,FALSE,FALSE),
  ('MN-016','Đậu phụ tẩm hành',          2,'KITCHEN', 45000,'đĩa', 8,FALSE,TRUE ,FALSE),
  ('MN-017','Nem chua rán Hà Nội',       2,'KITCHEN', 70000,'đĩa', 8,FALSE,TRUE ,FALSE),
  ('MN-018','Khoai tây chiên bơ',        2,'KITCHEN', 45000,'đĩa', 8,FALSE,FALSE,FALSE),
  ('MN-019','Ngô chiên bơ',              2,'KITCHEN', 45000,'đĩa', 8,FALSE,FALSE,FALSE),
  ('MN-020','Nộm sứa',                   2,'KITCHEN', 85000,'đĩa', 5,FALSE,FALSE,FALSE),
  -- Món nhậu (Bếp)
  ('MN-021','Chân gà sả tắc',            3,'KITCHEN', 80000,'đĩa', 5,FALSE,FALSE,FALSE),
  ('MN-022','Ếch xào măng trúc',         3,'KITCHEN',120000,'đĩa',15,FALSE,FALSE,FALSE),
  ('MN-023','Bò lúc lắc khoai tây',      3,'KITCHEN',165000,'đĩa',15,FALSE,FALSE,FALSE),
  ('MN-024','Cá chép om dưa',            3,'KITCHEN',220000,'nồi',20,FALSE,FALSE,TRUE ),
  ('MN-025','Ba chỉ rang cháy cạnh',     3,'KITCHEN', 95000,'đĩa',12,FALSE,FALSE,FALSE),
  ('MN-026','Rau muống xào tỏi',         3,'KITCHEN', 45000,'đĩa', 7,FALSE,FALSE,FALSE),
  ('MN-027','Tôm rang muối',             3,'KITCHEN',150000,'đĩa',15,FALSE,FALSE,FALSE),
  -- Nướng (Bếp)
  ('MN-028','Ba chỉ nướng riềng mẹ',     4,'KITCHEN',165000,'đĩa',15,FALSE,FALSE,TRUE ),
  ('MN-029','Mực nướng muối ớt',         4,'KITCHEN',150000,'đĩa',15,FALSE,FALSE,FALSE),
  ('MN-030','Chân gà nướng',             4,'KITCHEN', 90000,'đĩa',15,FALSE,FALSE,FALSE),
  ('MN-031','Nem lụi nướng',             4,'KITCHEN', 80000,'đĩa',12,FALSE,FALSE,FALSE),
  ('MN-032','Cá trứng nướng',            4,'KITCHEN', 70000,'đĩa',10,FALSE,FALSE,FALSE),
  ('MN-033','Sườn nướng mật ong',        4,'KITCHEN',140000,'đĩa',18,FALSE,FALSE,FALSE),
  -- Lẩu (Bếp)
  ('MN-034','Lẩu riêu cua bắp bò',       5,'KITCHEN',380000,'nồi',15,FALSE,FALSE,TRUE ),
  ('MN-035','Lẩu gà lá é',               5,'KITCHEN',350000,'nồi',15,FALSE,FALSE,FALSE),
  ('MN-036','Lẩu cá kèo',                5,'KITCHEN',320000,'nồi',15,FALSE,FALSE,FALSE),
  ('MN-037','Lẩu Thái hải sản',          5,'KITCHEN',400000,'nồi',15,FALSE,FALSE,FALSE),
  -- Cơm & Món no (Bếp)
  ('MN-038','Cơm rang dưa bò',           6,'KITCHEN', 70000,'đĩa',10,FALSE,FALSE,FALSE),
  ('MN-039','Mì xào bò',                 6,'KITCHEN', 70000,'đĩa',10,FALSE,FALSE,FALSE),
  ('MN-040','Cháo trai',                 6,'KITCHEN', 40000,'bát',10,FALSE,FALSE,FALSE);

-- ---------- Ca trong ngày & phân công khu vực ----------
INSERT INTO shifts (shift_id, shift_date, shift_name, start_time, end_time, status) VALUES
  (1, CURDATE(), 'Ca sáng', TIMESTAMP(CURDATE(),'09:00:00'), TIMESTAMP(CURDATE(),'17:00:00'), 'OPEN'),
  (2, CURDATE(), 'Ca tối',  TIMESTAMP(CURDATE(),'17:00:00'), TIMESTAMP(CURDATE(),'23:00:00'), 'OPEN');

INSERT INTO shift_assignments (shift_id, employee_id, area_id, created_by) VALUES
  (1, 6, 1, 1), (1, 8, 2, 1), (1, 7, 3, 1),
  (2, 6, 1, 1), (2, 7, 3, 1), (2, 8, 2, 1), (2, 9, 2, 1);

-- ---------- Khuyến mãi ----------
INSERT INTO promotions (promo_code, name, discount_type, discount_value, valid_from, valid_to, created_by) VALUES
  ('KM-DOAN10', 'Giảm 5% cho đoàn từ 10 khách', 'PERCENT', 5,     TIMESTAMP(MAKEDATE(YEAR(CURDATE()),1)), TIMESTAMP(MAKEDATE(YEAR(CURDATE())+1,1)), 1),
  ('KM-50K',    'Giảm 50.000đ hóa đơn',        'AMOUNT',  50000, TIMESTAMP(MAKEDATE(YEAR(CURDATE()),1)), TIMESTAMP(MAKEDATE(YEAR(CURDATE())+1,1)), 1);

-- ---------- Lịch đặt bàn tối nay ----------
INSERT INTO reservations (reservation_id, reservation_code, customer_name, customer_phone, arrival_time, expected_end_time,
                          party_size, guest_notes, pre_order_note, requested_deposit, status, created_by) VALUES
  (1, CONCAT('DB-', DATE_FORMAT(CURDATE(),'%Y%m%d'), '-001'), 'Nguyễn Minh Hùng', '0987654321',
      TIMESTAMP(CURDATE(),'19:00:00'), TIMESTAMP(CURDATE(),'21:30:00'), 8,
      'Liên hoan công ty', '2 tháp bia, 1 lẩu riêu cua', 500000, 'BOOKED', 2),
  (2, CONCAT('DB-', DATE_FORMAT(CURDATE(),'%Y%m%d'), '-002'), 'Phạm Thị Lan', '0912345678',
      TIMESTAMP(CURDATE(),'20:30:00'), NULL, 6,
      'Sinh nhật, cần ghế trẻ em', NULL, 0, 'BOOKED', 2);

INSERT INTO reservation_tables (reservation_id, table_id)
SELECT 1, table_id FROM dining_tables WHERE table_number IN ('A03','A04')
UNION ALL
SELECT 2, table_id FROM dining_tables WHERE table_number = 'A07';


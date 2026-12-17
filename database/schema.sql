-- =====================================================================================
-- RTSMS — Hệ thống Phục vụ Bàn Nhà hàng Bia hơi
-- Lược đồ CSDL MySQL 8.x (InnoDB, utf8mb4, chuẩn 3NF) — 29 bảng
-- Căn cứ: Analysis_HopNhat_ToanHeThong_v2 (26 thực thể) + 3 bảng nối N:M
--         StateDiagrams_ToanHeThong (8 máy trạng thái, 32 giá trị enum)
--         Design_PhanTu_KienTruc_Lesson10 Mục 7.2 (trường bổ sung giao diện v2)
-- Thiết kế chi tiết: 4. Cài Đặt/01_ThietKe_CSDL_MySQL_3NF.md
--
-- Quy ước:
--   * Khóa chính BIGINT UNSIGNED AUTO_INCREMENT (trừ 3 bảng danh mục mã cố định:
--     roles, preparation_stations, system_configs).
--   * Tiền VND: DECIMAL(12,0) (số nguyên đồng, không dùng số thực).
--   * Thời gian: DATETIME theo giờ Việt Nam (phiên kết nối đặt time_zone = '+07:00').
--   * Cột "snapshot" (giá chốt, tên món trên hóa đơn...) là dữ liệu lịch sử có chủ đích,
--     không phải dư thừa — xem giải thích 3NF trong tài liệu thiết kế CSDL.
-- =====================================================================================

SET NAMES utf8mb4;
SET time_zone = '+07:00';

CREATE DATABASE IF NOT EXISTS rtsms
  DEFAULT CHARACTER SET utf8mb4
  DEFAULT COLLATE utf8mb4_0900_ai_ci;
USE rtsms;

-- Xóa theo thứ tự phụ thuộc ngược để chạy lại script trên CSDL dev
SET FOREIGN_KEY_CHECKS = 0;
DROP VIEW  IF EXISTS v_table_order_totals;
DROP TABLE IF EXISTS
  audit_logs, system_configs,
  order_adjustment_logs, payment_transactions, invoice_lines, invoice_orders, invoices, promotions,
  notifications, service_incidents, order_items, order_tickets, table_order_tables, table_orders,
  menu_items, preparation_stations, menu_categories,
  deposit_payments, reservation_tables, reservations, dining_tables, areas,
  shift_closing_reports, handover_notes, shift_assignments, shifts, user_sessions, employees, roles;
SET FOREIGN_KEY_CHECKS = 1;

-- =====================================================================================
-- NHÓM 1 — NHÂN SỰ, PHÂN QUYỀN & CA LÀM VIỆC (7 bảng)
-- =====================================================================================

-- 1. Vai trò RBAC (5 vai trò cố định). Ma trận quyền chi tiết hiện thực trong code
--    (require_roles) nên không lưu danh sách quyền dạng mảng (tránh vi phạm 1NF).
CREATE TABLE roles (
  role_id         VARCHAR(20)  NOT NULL,
  role_name       VARCHAR(50)  NOT NULL,
  default_screen  VARCHAR(100) NOT NULL,
  PRIMARY KEY (role_id),
  CONSTRAINT ck_roles_id CHECK (role_id IN ('RECEPTIONIST','WAITER','KITCHEN_BAR','CASHIER','MANAGER'))
) ENGINE=InnoDB COMMENT='Vai trò RBAC (Role)';

-- 2. Nhân viên (Employee)
CREATE TABLE employees (
  employee_id      BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  username         VARCHAR(50)  NOT NULL,
  password_hash    VARCHAR(100) NOT NULL COMMENT 'bcrypt cost 12 — không bao giờ trả qua API',
  full_name        VARCHAR(100) NOT NULL,
  phone            CHAR(10)     NULL,
  role_id          VARCHAR(20)  NOT NULL,
  status           ENUM('ACTIVE','LOCKED','INACTIVE') NOT NULL DEFAULT 'ACTIVE' COMMENT 'LOCKED = Quản lý khóa (UC-19)',
  failed_attempts  TINYINT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Đếm lần nhập sai liên tiếp',
  locked_until     DATETIME     NULL COMMENT 'Khóa tạm 5 phút sau 5 lần sai (NFR-CONS-01)',
  last_login_at    DATETIME     NULL,
  created_at       DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at       DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (employee_id),
  UNIQUE KEY uq_employees_username (username),
  KEY ix_employees_role_status (role_id, status),
  CONSTRAINT fk_employees_role FOREIGN KEY (role_id) REFERENCES roles (role_id),
  CONSTRAINT ck_employees_phone CHECK (phone IS NULL OR phone REGEXP '^0[0-9]{9}$')
) ENGINE=InnoDB COMMENT='Nhân viên (Employee)';

-- 3. Ca làm việc toàn quán (Shift) — STATE_08: OPEN → PENDING_APPROVAL → CLOSED
CREATE TABLE shifts (
  shift_id       BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  shift_date     DATE         NOT NULL,
  shift_name     VARCHAR(30)  NOT NULL COMMENT 'Ca sáng / Ca chiều / Ca tối',
  start_time     DATETIME     NOT NULL,
  end_time       DATETIME     NOT NULL,
  status         ENUM('OPEN','PENDING_APPROVAL','CLOSED') NOT NULL DEFAULT 'OPEN',
  approved_by    BIGINT UNSIGNED NULL,
  approved_at    DATETIME     NULL,
  reject_reason  VARCHAR(255) NULL COMMENT 'Lý do Quản lý trả lại kiểm lại',
  PRIMARY KEY (shift_id),
  UNIQUE KEY uq_shifts_date_name (shift_date, shift_name),
  KEY ix_shifts_status (status),
  CONSTRAINT fk_shifts_approver FOREIGN KEY (approved_by) REFERENCES employees (employee_id),
  CONSTRAINT ck_shifts_time CHECK (end_time > start_time)
) ENGINE=InnoDB COMMENT='Ca làm việc (Shift)';

-- 4. Phiên đăng nhập (UserSession) — thu hồi tức thì khi khóa tài khoản / chốt ca
CREATE TABLE user_sessions (
  session_id        BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  employee_id       BIGINT UNSIGNED NOT NULL,
  token_jti         CHAR(36)     NOT NULL COMMENT 'Mã định danh JWT (jti)',
  device_id         VARCHAR(64)  NOT NULL,
  shift_id          BIGINT UNSIGNED NULL,
  login_time        DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  last_activity_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  logout_time       DATETIME     NULL,
  is_active         BOOLEAN      NOT NULL DEFAULT TRUE,
  revoked_reason    VARCHAR(50)  NULL COMMENT 'LOGOUT / ACCOUNT_LOCKED / ROLE_CHANGED / SHIFT_CLOSED / IDLE_TIMEOUT',
  PRIMARY KEY (session_id),
  UNIQUE KEY uq_sessions_jti (token_jti),
  KEY ix_sessions_employee_active (employee_id, is_active),
  CONSTRAINT fk_sessions_employee FOREIGN KEY (employee_id) REFERENCES employees (employee_id),
  CONSTRAINT fk_sessions_shift    FOREIGN KEY (shift_id)    REFERENCES shifts (shift_id)
) ENGINE=InnoDB COMMENT='Phiên đăng nhập (UserSession)';

-- =====================================================================================
-- NHÓM 2 — KHÔNG GIAN, BÀN & ĐẶT BÀN (5 bảng + 1 bảng nối ở nhóm 3)
-- =====================================================================================

-- 5. Khu vực (Area)
CREATE TABLE areas (
  area_id        BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  area_name      VARCHAR(50)  NOT NULL,
  floor          VARCHAR(30)  NULL,
  display_order  SMALLINT     NOT NULL DEFAULT 0,
  is_active      BOOLEAN      NOT NULL DEFAULT TRUE,
  PRIMARY KEY (area_id),
  UNIQUE KEY uq_areas_name (area_name)
) ENGINE=InnoDB COMMENT='Khu vực (Area)';

-- 6. Phân công khu vực theo ca (ShiftAssignment) — cơ sở định tuyến thông báo
CREATE TABLE shift_assignments (
  assignment_id                BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  shift_id                     BIGINT UNSIGNED NOT NULL,
  employee_id                  BIGINT UNSIGNED NOT NULL COMMENT 'Nhân viên vai trò WAITER',
  area_id                      BIGINT UNSIGNED NOT NULL,
  is_active                    BOOLEAN  NOT NULL DEFAULT TRUE,
  notification_routing_active  BOOLEAN  NOT NULL DEFAULT FALSE COMMENT 'Bật khi nhận ca (UC-02)',
  handover_status              ENUM('ASSIGNED','ACTIVE','REVIEWED','HANDED_OVER') NOT NULL DEFAULT 'ASSIGNED',
  accepted_at                  DATETIME NULL,
  created_by                   BIGINT UNSIGNED NOT NULL,
  created_at                   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (assignment_id),
  UNIQUE KEY uq_assign_shift_emp_area (shift_id, employee_id, area_id),
  KEY ix_assign_area_routing (area_id, is_active, notification_routing_active),
  KEY ix_assign_employee (employee_id, is_active),
  CONSTRAINT fk_assign_shift    FOREIGN KEY (shift_id)    REFERENCES shifts (shift_id) ON DELETE CASCADE,
  CONSTRAINT fk_assign_employee FOREIGN KEY (employee_id) REFERENCES employees (employee_id),
  CONSTRAINT fk_assign_area     FOREIGN KEY (area_id)     REFERENCES areas (area_id),
  CONSTRAINT fk_assign_creator  FOREIGN KEY (created_by)  REFERENCES employees (employee_id)
) ENGINE=InnoDB COMMENT='Phân công khu vực theo ca (ShiftAssignment)';

-- 7. Bàn ăn (DiningTable) — STATE_01: TRONG → DA_DAT → CO_KHACH → CHO_THANH_TOAN → CHO_DON → TRONG
CREATE TABLE dining_tables (
  table_id         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  table_number     VARCHAR(10)  NOT NULL COMMENT 'Số bàn / thẻ số bàn (A01, NT03, V02)',
  area_id          BIGINT UNSIGNED NOT NULL,
  capacity         TINYINT UNSIGNED NOT NULL,
  status           ENUM('TRONG','DA_DAT','CO_KHACH','CHO_THANH_TOAN','CHO_DON') NOT NULL DEFAULT 'TRONG',
  merged_group_id  VARCHAR(36)  NULL COMMENT 'Mã cụm bàn ghép chỗ ngồi (UC-06)',
  pos_x            SMALLINT     NULL COMMENT 'Vị trí cột trên sơ đồ thật (giao diện v2); NULL = xếp tự động',
  pos_y            SMALLINT     NULL,
  version          INT UNSIGNED NOT NULL DEFAULT 1 COMMENT 'Khóa lạc quan (NFR-REL-03)',
  is_active        BOOLEAN      NOT NULL DEFAULT TRUE,
  PRIMARY KEY (table_id),
  UNIQUE KEY uq_tables_number (table_number),
  KEY ix_tables_area_status (area_id, status),
  KEY ix_tables_group (merged_group_id),
  CONSTRAINT fk_tables_area FOREIGN KEY (area_id) REFERENCES areas (area_id),
  CONSTRAINT ck_tables_capacity CHECK (capacity BETWEEN 1 AND 50)
) ENGINE=InnoDB COMMENT='Bàn ăn (DiningTable)';

-- 8. Lịch đặt bàn BM-01 (Reservation) — STATE_03
CREATE TABLE reservations (
  reservation_id     BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  reservation_code   VARCHAR(20)  NOT NULL COMMENT 'DB-YYYYMMDD-NNN',
  customer_name      VARCHAR(100) NOT NULL,
  customer_phone     CHAR(10)     NOT NULL,
  arrival_time       DATETIME     NOT NULL,
  expected_end_time  DATETIME     NULL,
  party_size         SMALLINT UNSIGNED NOT NULL,
  guest_notes        VARCHAR(500) NULL COMMENT 'Dị ứng, sinh nhật, ghế trẻ em...',
  pre_order_note     VARCHAR(500) NULL COMMENT 'Món đặt trước (ghi dạng văn bản trên BM-01)',
  requested_deposit  DECIMAL(12,0) NOT NULL DEFAULT 0 COMMENT 'Số tiền cọc yêu cầu; được thu khi Thu ngân xác nhận',
  status             ENUM('WAITING_ASSIGN','BOOKED','CHECKED_IN','CANCELLED','NO_SHOW') NOT NULL,
  cancel_reason      VARCHAR(255) NULL,
  created_by         BIGINT UNSIGNED NOT NULL,
  created_at         DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at         DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  checked_in_at      DATETIME     NULL,
  PRIMARY KEY (reservation_id),
  UNIQUE KEY uq_res_code (reservation_code),
  KEY ix_res_phone (customer_phone),
  KEY ix_res_arrival_status (arrival_time, status),
  CONSTRAINT fk_res_creator FOREIGN KEY (created_by) REFERENCES employees (employee_id),
  CONSTRAINT ck_res_phone   CHECK (customer_phone REGEXP '^0[0-9]{9}$'),
  CONSTRAINT ck_res_party   CHECK (party_size >= 1),
  CONSTRAINT ck_res_deposit CHECK (requested_deposit >= 0),
  CONSTRAINT ck_res_end     CHECK (expected_end_time IS NULL OR expected_end_time > arrival_time)
) ENGINE=InnoDB COMMENT='Lịch đặt bàn BM-01 (Reservation)';

-- 9. Bảng nối: bàn giữ cho lịch đặt (Reservation 0..* — 0..* DiningTable)
CREATE TABLE reservation_tables (
  reservation_id  BIGINT UNSIGNED NOT NULL,
  table_id        BIGINT UNSIGNED NOT NULL,
  PRIMARY KEY (reservation_id, table_id),
  KEY ix_restab_table (table_id),
  CONSTRAINT fk_restab_res   FOREIGN KEY (reservation_id) REFERENCES reservations (reservation_id) ON DELETE CASCADE,
  CONSTRAINT fk_restab_table FOREIGN KEY (table_id)       REFERENCES dining_tables (table_id)
) ENGINE=InnoDB COMMENT='Bàn giữ của lịch đặt (N:M)';

-- =====================================================================================
-- NHÓM 3 — THỰC ĐƠN, GỌI MÓN & CHẾ BIẾN KDS
-- =====================================================================================

-- 10. Danh mục món (MenuCategory)
CREATE TABLE menu_categories (
  category_id    BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  category_name  VARCHAR(50) NOT NULL,
  display_order  SMALLINT    NOT NULL DEFAULT 0,
  is_active      BOOLEAN     NOT NULL DEFAULT TRUE,
  PRIMARY KEY (category_id),
  UNIQUE KEY uq_categories_name (category_name)
) ENGINE=InnoDB COMMENT='Danh mục món (MenuCategory)';

-- 11. Trạm chế biến (PreparationStation) — mã cố định KITCHEN / BEER_BAR
CREATE TABLE preparation_stations (
  station_id    VARCHAR(20) NOT NULL,
  station_name  VARCHAR(50) NOT NULL,
  PRIMARY KEY (station_id)
) ENGINE=InnoDB COMMENT='Trạm chế biến (PreparationStation)';

-- 12. Món ăn / đồ uống (MenuItem)
CREATE TABLE menu_items (
  menu_item_id         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  item_code            VARCHAR(20)  NOT NULL,
  name                 VARCHAR(100) NOT NULL,
  category_id          BIGINT UNSIGNED NOT NULL,
  station_id           VARCHAR(20)  NOT NULL,
  current_price        DECIMAL(12,0) NOT NULL COMMENT 'Giá hiện hành; giá chốt nằm ở order_items.locked_unit_price',
  unit                 VARCHAR(20)  NOT NULL DEFAULT 'phần' COMMENT 'cốc, đĩa, nồi, tháp...',
  prep_time_minutes    SMALLINT UNSIGNED NOT NULL DEFAULT 10,
  is_special           BOOLEAN      NOT NULL DEFAULT FALSE,
  is_sealed_packaged   BOOLEAN      NOT NULL DEFAULT FALSE COMMENT 'Đồ đóng chai/lon — được trả lại khi còn nguyên nắp',
  is_quick_pick        BOOLEAN      NOT NULL DEFAULT FALSE COMMENT 'Ghim hàng "Gọi nhiều" (giao diện v2)',
  availability_status  ENUM('AVAILABLE','OUT_OF_STOCK') NOT NULL DEFAULT 'AVAILABLE',
  is_active            BOOLEAN      NOT NULL DEFAULT TRUE COMMENT 'FALSE = ngừng bán (ẩn mềm)',
  image_url            VARCHAR(500) NULL,
  created_at           DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at           DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (menu_item_id),
  UNIQUE KEY uq_menu_code (item_code),
  UNIQUE KEY uq_menu_category_name (category_id, name),
  KEY ix_menu_station (station_id),
  KEY ix_menu_active_avail (is_active, availability_status),
  CONSTRAINT fk_menu_category FOREIGN KEY (category_id) REFERENCES menu_categories (category_id),
  CONSTRAINT fk_menu_station  FOREIGN KEY (station_id)  REFERENCES preparation_stations (station_id),
  CONSTRAINT ck_menu_price    CHECK (current_price >= 0)
) ENGINE=InnoDB COMMENT='Món ăn / đồ uống (MenuItem)';

-- 13. Phiên phục vụ bàn (TableOrder) — STATE_04: OPEN → WAITING_PAYMENT → PAID
--     Tổng tiền / tiền cọc là thuộc tính dẫn xuất → tính qua view v_table_order_totals.
CREATE TABLE table_orders (
  order_id             BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  order_code           VARCHAR(25)  NOT NULL COMMENT 'ORD-YYYYMMDD-NNN',
  shift_id             BIGINT UNSIGNED NOT NULL COMMENT 'Ca mở đơn (bàn giao ca); doanh thu tính theo payment_transactions.shift_id',
  reservation_id       BIGINT UNSIGNED NULL COMMENT 'Có khi mở từ check-in đặt bàn',
  opened_by            BIGINT UNSIGNED NOT NULL,
  guest_count          SMALLINT UNSIGNED NOT NULL,
  status               ENUM('OPEN','WAITING_PAYMENT','PAID') NOT NULL DEFAULT 'OPEN',
  is_temp_bill_printed BOOLEAN      NOT NULL DEFAULT FALSE,
  locked_by_cashier_id BIGINT UNSIGNED NULL COMMENT 'Thu ngân đang xử lý đơn',
  opened_at            DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  waiting_payment_at   DATETIME     NULL,
  paid_at              DATETIME     NULL,
  version              INT UNSIGNED NOT NULL DEFAULT 1,
  PRIMARY KEY (order_id),
  UNIQUE KEY uq_orders_code (order_code),
  UNIQUE KEY uq_orders_reservation (reservation_id),
  KEY ix_orders_status_opened (status, opened_at),
  KEY ix_orders_shift (shift_id),
  CONSTRAINT fk_orders_shift       FOREIGN KEY (shift_id)             REFERENCES shifts (shift_id),
  CONSTRAINT fk_orders_reservation FOREIGN KEY (reservation_id)       REFERENCES reservations (reservation_id),
  CONSTRAINT fk_orders_opener      FOREIGN KEY (opened_by)            REFERENCES employees (employee_id),
  CONSTRAINT fk_orders_cashier     FOREIGN KEY (locked_by_cashier_id) REFERENCES employees (employee_id),
  CONSTRAINT ck_orders_guest       CHECK (guest_count >= 1)
) ENGINE=InnoDB COMMENT='Phiên phục vụ bàn (TableOrder)';

-- 14. Bảng nối: bàn thuộc phiên phục vụ (cụm bàn ghép) — DiningTable 1..* — 0..* TableOrder
CREATE TABLE table_order_tables (
  order_id     BIGINT UNSIGNED NOT NULL,
  table_id     BIGINT UNSIGNED NOT NULL,
  is_primary   BOOLEAN  NOT NULL DEFAULT FALSE COMMENT 'Bàn đại diện của cụm',
  attached_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (order_id, table_id),
  KEY ix_ordtab_table (table_id),
  CONSTRAINT fk_ordtab_order FOREIGN KEY (order_id) REFERENCES table_orders (order_id) ON DELETE CASCADE,
  CONSTRAINT fk_ordtab_table FOREIGN KEY (table_id) REFERENCES dining_tables (table_id)
) ENGINE=InnoDB COMMENT='Bàn của phiên phục vụ (N:M)';

-- 15. Tiền đặt cọc (DepositPayment) — STATE_06: HELD → APPLIED / REFUNDED
CREATE TABLE deposit_payments (
  deposit_id        BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  reservation_id    BIGINT UNSIGNED NOT NULL,
  amount            DECIMAL(12,0) NOT NULL,
  method            ENUM('CASH','VIETQR','CARD') NOT NULL,
  status            ENUM('HELD','APPLIED','REFUNDED') NOT NULL DEFAULT 'HELD',
  shift_id          BIGINT UNSIGNED NOT NULL COMMENT 'Ca nhận tiền cọc (đối soát két BM-06)',
  confirmed_by      BIGINT UNSIGNED NOT NULL COMMENT 'Thu ngân xác nhận (tách biệt nhiệm vụ với Lễ tân)',
  paid_at           DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  applied_order_id  BIGINT UNSIGNED NULL COMMENT 'Đơn được gắn cọc khi check-in',
  applied_at        DATETIME      NULL,
  refunded_at       DATETIME      NULL,
  refund_note       VARCHAR(255)  NULL COMMENT 'Hoàn cọc hoặc mất cọc (No-show)',
  PRIMARY KEY (deposit_id),
  UNIQUE KEY uq_deposit_reservation (reservation_id),
  UNIQUE KEY uq_deposit_order (applied_order_id),
  KEY ix_deposit_shift (shift_id, method),
  CONSTRAINT fk_deposit_res     FOREIGN KEY (reservation_id)   REFERENCES reservations (reservation_id),
  CONSTRAINT fk_deposit_shift   FOREIGN KEY (shift_id)         REFERENCES shifts (shift_id),
  CONSTRAINT fk_deposit_cashier FOREIGN KEY (confirmed_by)     REFERENCES employees (employee_id),
  CONSTRAINT fk_deposit_order   FOREIGN KEY (applied_order_id) REFERENCES table_orders (order_id),
  CONSTRAINT ck_deposit_amount  CHECK (amount > 0)
) ENGINE=InnoDB COMMENT='Tiền đặt cọc (DepositPayment)';

-- 16. Đợt gọi món / phiếu bếp (OrderTicket)
CREATE TABLE order_tickets (
  ticket_id        BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  order_id         BIGINT UNSIGNED NOT NULL,
  ticket_number    VARCHAR(10)  NOT NULL COMMENT 'T001... theo đơn',
  ticket_type      ENUM('INITIAL','ADDITIONAL','REMAKE_0VND','ADJUSTMENT') NOT NULL,
  priority_level   ENUM('NORMAL','URGENT') NOT NULL DEFAULT 'NORMAL',
  created_by       BIGINT UNSIGNED NOT NULL,
  sent_at          DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  print_status     ENUM('NOT_REQUIRED','PRINTED','PRINT_FAILED') NOT NULL DEFAULT 'NOT_REQUIRED',
  idempotency_key  CHAR(36)     NULL COMMENT 'X-Idempotency-Key chống gửi trùng (NFR-REL-02)',
  PRIMARY KEY (ticket_id),
  UNIQUE KEY uq_tickets_order_number (order_id, ticket_number),
  UNIQUE KEY uq_tickets_idempotency (idempotency_key),
  KEY ix_tickets_sent (sent_at),
  CONSTRAINT fk_tickets_order   FOREIGN KEY (order_id)   REFERENCES table_orders (order_id),
  CONSTRAINT fk_tickets_creator FOREIGN KEY (created_by) REFERENCES employees (employee_id)
) ENGINE=InnoDB COMMENT='Đợt gọi món (OrderTicket)';

-- 17. Dòng món (OrderItem) — STATE_02:
--     CHO_CHE_BIEN → DANG_CHUAN_BI → SAN_SANG → DA_PHUC_VU ; CHO_CHE_BIEN → DA_HUY | TAM_HET
CREATE TABLE order_items (
  order_item_id        BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  ticket_id            BIGINT UNSIGNED NOT NULL,
  menu_item_id         BIGINT UNSIGNED NOT NULL,
  station_id           VARCHAR(20)   NOT NULL COMMENT 'Snapshot trạm tại lúc gọi (định tuyến KDS)',
  quantity             SMALLINT UNSIGNED NOT NULL,
  locked_unit_price    DECIMAL(12,0) NOT NULL COMMENT 'Snapshot Price — giá chốt lúc gọi (NFR-FUNC-03)',
  special_note         VARCHAR(255)  NULL,
  item_status          ENUM('CHO_CHE_BIEN','DANG_CHUAN_BI','SAN_SANG','DA_PHUC_VU','DA_HUY','TAM_HET') NOT NULL DEFAULT 'CHO_CHE_BIEN',
  returned_sealed_qty  SMALLINT UNSIGNED NOT NULL DEFAULT 0 COMMENT 'Số lượng đồ nguyên nắp trả lại (UC-14)',
  is_complimentary     BOOLEAN       NOT NULL DEFAULT FALSE COMMENT 'Tặng món do Quản lý duyệt (UC-11)',
  item_discount        DECIMAL(12,0) NOT NULL DEFAULT 0 COMMENT 'Giảm giá sự cố đã duyệt (UC-11)',
  started_at           DATETIME      NULL,
  ready_at             DATETIME      NULL,
  served_at            DATETIME      NULL,
  cancelled_at         DATETIME      NULL,
  version              INT UNSIGNED  NOT NULL DEFAULT 1,
  PRIMARY KEY (order_item_id),
  KEY ix_items_ticket (ticket_id),
  KEY ix_items_station_status (station_id, item_status),
  KEY ix_items_menu (menu_item_id),
  CONSTRAINT fk_items_ticket  FOREIGN KEY (ticket_id)    REFERENCES order_tickets (ticket_id),
  CONSTRAINT fk_items_menu    FOREIGN KEY (menu_item_id) REFERENCES menu_items (menu_item_id),
  CONSTRAINT fk_items_station FOREIGN KEY (station_id)   REFERENCES preparation_stations (station_id),
  CONSTRAINT ck_items_qty      CHECK (quantity BETWEEN 1 AND 99),
  CONSTRAINT ck_items_price    CHECK (locked_unit_price >= 0),
  CONSTRAINT ck_items_returned CHECK (returned_sealed_qty <= quantity),
  CONSTRAINT ck_items_discount CHECK (item_discount >= 0)
) ENGINE=InnoDB COMMENT='Dòng món (OrderItem)';

-- 18. Sự cố phục vụ (ServiceIncident)
CREATE TABLE service_incidents (
  incident_id       BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  order_id          BIGINT UNSIGNED NOT NULL COMMENT 'Bắt buộc vì sự cố có thể ở mức cả đơn',
  order_item_id     BIGINT UNSIGNED NULL,
  incident_type     ENUM('WRONG_ITEM','MISSING_QTY','DELAYED','POOR_QUALITY','OTHER') NOT NULL,
  severity          ENUM('MINOR','SERIOUS') NOT NULL,
  resolution_type   ENUM('REMAKE_0VND','DISCOUNT','VOID_ITEM','COMPLIMENTARY') NULL,
  adjustment_value  DECIMAL(12,0) NOT NULL DEFAULT 0,
  description       VARCHAR(500)  NULL,
  reported_by       BIGINT UNSIGNED NOT NULL,
  approved_by       BIGINT UNSIGNED NULL COMMENT 'Quản lý duyệt (SERIOUS)',
  remake_ticket_id  BIGINT UNSIGNED NULL COMMENT 'Phiếu làm lại 0đ (MINOR)',
  status            ENUM('OPEN','RESOLVED') NOT NULL DEFAULT 'OPEN',
  created_at        DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  resolved_at       DATETIME NULL,
  PRIMARY KEY (incident_id),
  KEY ix_incidents_status (status, severity),
  KEY ix_incidents_order (order_id),
  CONSTRAINT fk_inc_order    FOREIGN KEY (order_id)         REFERENCES table_orders (order_id),
  CONSTRAINT fk_inc_item     FOREIGN KEY (order_item_id)    REFERENCES order_items (order_item_id),
  CONSTRAINT fk_inc_reporter FOREIGN KEY (reported_by)      REFERENCES employees (employee_id),
  CONSTRAINT fk_inc_approver FOREIGN KEY (approved_by)      REFERENCES employees (employee_id),
  CONSTRAINT fk_inc_ticket   FOREIGN KEY (remake_ticket_id) REFERENCES order_tickets (ticket_id),
  CONSTRAINT ck_inc_value    CHECK (adjustment_value >= 0)
) ENGINE=InnoDB COMMENT='Sự cố phục vụ (ServiceIncident)';

-- 19. Thông báo cần theo dõi trạng thái đọc (Notification)
CREATE TABLE notifications (
  notification_id        BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  recipient_employee_id  BIGINT UNSIGNED NOT NULL,
  type                   ENUM('ITEM_READY','ITEM_OUT_OF_STOCK','INCIDENT_APPROVAL','PASS_REMAKE',
                              'TABLE_WAITING_PAYMENT','TABLE_READY_FOR_RELEASE','LOST_ITEM_HANDOVER') NOT NULL,
  table_id               BIGINT UNSIGNED NULL,
  message                VARCHAR(255) NOT NULL,
  is_read                BOOLEAN  NOT NULL DEFAULT FALSE,
  created_at             DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  read_at                DATETIME NULL,
  PRIMARY KEY (notification_id),
  KEY ix_notif_recipient_unread (recipient_employee_id, is_read, created_at),
  CONSTRAINT fk_notif_recipient FOREIGN KEY (recipient_employee_id) REFERENCES employees (employee_id),
  CONSTRAINT fk_notif_table     FOREIGN KEY (table_id)              REFERENCES dining_tables (table_id)
) ENGINE=InnoDB COMMENT='Thông báo (Notification)';

-- =====================================================================================
-- NHÓM 4 — THANH TOÁN & HÓA ĐƠN (5 bảng + 1 bảng nối)
-- =====================================================================================

-- 20. Khuyến mãi (Promotion) — quản trị ở UC-17
CREATE TABLE promotions (
  promotion_id    BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  promo_code      VARCHAR(20)  NOT NULL,
  name            VARCHAR(100) NOT NULL,
  discount_type   ENUM('PERCENT','AMOUNT') NOT NULL,
  discount_value  DECIMAL(12,2) NOT NULL,
  valid_from      DATETIME     NOT NULL,
  valid_to        DATETIME     NOT NULL,
  is_active       BOOLEAN      NOT NULL DEFAULT TRUE,
  created_by      BIGINT UNSIGNED NOT NULL,
  created_at      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (promotion_id),
  UNIQUE KEY uq_promo_code (promo_code),
  CONSTRAINT fk_promo_creator FOREIGN KEY (created_by) REFERENCES employees (employee_id),
  CONSTRAINT ck_promo_period CHECK (valid_to >= valid_from),
  CONSTRAINT ck_promo_value  CHECK (discount_value > 0 AND (discount_type = 'AMOUNT' OR discount_value <= 100))
) ENGINE=InnoDB COMMENT='Khuyến mãi (Promotion)';

-- 21. Hóa đơn BM-05 (Invoice) — STATE_05: PROFORMA → PAID / CANCELLED
--     vat_amount, amount_due, deposit_excess là cột sinh (GENERATED) từ chính dòng này
--     → không có dị thường cập nhật; hóa đơn PAID bị trigger khóa số liệu.
CREATE TABLE invoices (
  invoice_id         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  invoice_number     VARCHAR(25)   NOT NULL COMMENT 'HD-YYYYMMDD-NNN',
  shift_id           BIGINT UNSIGNED NOT NULL,
  cashier_id         BIGINT UNSIGNED NOT NULL,
  parent_invoice_id  BIGINT UNSIGNED NULL COMMENT 'Hóa đơn cha khi tách (SPLIT_CHILD)',
  promotion_id       BIGINT UNSIGNED NULL,
  invoice_type       ENUM('SINGLE','MERGED','SPLIT_CHILD') NOT NULL DEFAULT 'SINGLE',
  subtotal           DECIMAL(12,0) NOT NULL DEFAULT 0 COMMENT 'Tổng dòng hóa đơn',
  discount_amount    DECIMAL(12,0) NOT NULL DEFAULT 0 COMMENT 'Giảm giá khuyến mãi',
  vat_rate           DECIMAL(4,2)  NOT NULL COMMENT 'Chốt từ system_configs lúc lập',
  vat_amount         DECIMAL(12,0) AS (ROUND((subtotal - discount_amount) * vat_rate / 100, 0)) STORED,
  deposit_deducted   DECIMAL(12,0) NOT NULL DEFAULT 0 COMMENT 'Tiền cọc khấu trừ',
  amount_due         DECIMAL(12,0) AS (GREATEST(subtotal - discount_amount + vat_amount - deposit_deducted, 0)) STORED,
  deposit_excess     DECIMAL(12,0) AS (GREATEST(deposit_deducted - (subtotal - discount_amount + vat_amount), 0)) STORED,
  status             ENUM('PROFORMA','PAID','CANCELLED') NOT NULL DEFAULT 'PROFORMA',
  print_status       ENUM('NOT_PRINTED','PRINTED','PRINT_FAILED') NOT NULL DEFAULT 'NOT_PRINTED',
  print_count        SMALLINT UNSIGNED NOT NULL DEFAULT 0,
  version            INT UNSIGNED  NOT NULL DEFAULT 1,
  created_at         DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  paid_at            DATETIME      NULL,
  PRIMARY KEY (invoice_id),
  UNIQUE KEY uq_invoice_number (invoice_number),
  KEY ix_invoice_shift_paid (shift_id, paid_at),
  KEY ix_invoice_status_paid (status, paid_at),
  KEY ix_invoice_parent (parent_invoice_id),
  CONSTRAINT fk_inv_shift   FOREIGN KEY (shift_id)          REFERENCES shifts (shift_id),
  CONSTRAINT fk_inv_cashier FOREIGN KEY (cashier_id)        REFERENCES employees (employee_id),
  CONSTRAINT fk_inv_parent  FOREIGN KEY (parent_invoice_id) REFERENCES invoices (invoice_id),
  CONSTRAINT fk_inv_promo   FOREIGN KEY (promotion_id)      REFERENCES promotions (promotion_id),
  CONSTRAINT ck_inv_amounts CHECK (subtotal >= 0 AND discount_amount >= 0 AND discount_amount <= subtotal AND deposit_deducted >= 0),
  CONSTRAINT ck_inv_vat     CHECK (vat_rate IN (0, 8, 10)),
  CONSTRAINT ck_inv_parent  CHECK ((invoice_type = 'SPLIT_CHILD') = (parent_invoice_id IS NOT NULL))
) ENGINE=InnoDB COMMENT='Hóa đơn BM-05 (Invoice)';

-- 22. Bảng nối: đơn thuộc hóa đơn (TableOrder 1..* — 0..* Invoice) — gộp nhiều bàn
CREATE TABLE invoice_orders (
  invoice_id  BIGINT UNSIGNED NOT NULL,
  order_id    BIGINT UNSIGNED NOT NULL,
  PRIMARY KEY (invoice_id, order_id),
  KEY ix_invord_order (order_id),
  CONSTRAINT fk_invord_invoice FOREIGN KEY (invoice_id) REFERENCES invoices (invoice_id) ON DELETE CASCADE,
  CONSTRAINT fk_invord_order   FOREIGN KEY (order_id)   REFERENCES table_orders (order_id)
) ENGINE=InnoDB COMMENT='Đơn của hóa đơn (N:M)';

-- 23. Dòng hóa đơn (InvoiceLine) — tên món, số bàn, đơn giá là snapshot chứng từ
CREATE TABLE invoice_lines (
  line_id        BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  invoice_id     BIGINT UNSIGNED NOT NULL,
  order_item_id  BIGINT UNSIGNED NOT NULL,
  table_number   VARCHAR(10)   NOT NULL,
  item_name      VARCHAR(100)  NOT NULL,
  quantity       SMALLINT UNSIGNED NOT NULL,
  unit_price     DECIMAL(12,0) NOT NULL,
  line_discount  DECIMAL(12,0) NOT NULL DEFAULT 0 COMMENT 'Giảm giá / tặng món theo sự cố',
  line_total     DECIMAL(12,0) AS (quantity * unit_price - line_discount) STORED,
  PRIMARY KEY (line_id),
  KEY ix_lines_invoice (invoice_id),
  KEY ix_lines_item (order_item_id),
  CONSTRAINT fk_lines_invoice FOREIGN KEY (invoice_id)    REFERENCES invoices (invoice_id) ON DELETE CASCADE,
  CONSTRAINT fk_lines_item    FOREIGN KEY (order_item_id) REFERENCES order_items (order_item_id),
  CONSTRAINT ck_lines_qty      CHECK (quantity >= 1),
  CONSTRAINT ck_lines_discount CHECK (line_discount >= 0 AND line_discount <= quantity * unit_price)
) ENGINE=InnoDB COMMENT='Dòng hóa đơn (InvoiceLine)';

-- 24. Giao dịch thanh toán (PaymentTransaction) — STATE_07: PENDING → SUCCESS / FAILED / EXPIRED
--     Đối soát thủ công (Re-query thất bại) = SUCCESS + is_manual_verified = TRUE (+ AuditLog).
CREATE TABLE payment_transactions (
  transaction_id      BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  invoice_id          BIGINT UNSIGNED NOT NULL,
  shift_id            BIGINT UNSIGNED NOT NULL COMMENT 'Ca thu tiền — căn cứ doanh thu BM-06',
  cashier_id          BIGINT UNSIGNED NOT NULL,
  method              ENUM('CASH','VIETQR','CARD','DEPOSIT') NOT NULL,
  deposit_id          BIGINT UNSIGNED NULL COMMENT 'Khi method = DEPOSIT',
  amount              DECIMAL(12,0) NOT NULL,
  received_amount     DECIMAL(12,0) NULL COMMENT 'Tiền khách đưa (CASH)',
  change_amount       DECIMAL(12,0) AS (CASE WHEN received_amount IS NULL THEN NULL ELSE received_amount - amount END) STORED,
  gateway_txn_ref     VARCHAR(50)  NULL,
  card_last4          CHAR(4)      NULL,
  status              ENUM('PENDING','SUCCESS','FAILED','EXPIRED') NOT NULL,
  is_manual_verified  BOOLEAN      NOT NULL DEFAULT FALSE,
  manual_verify_ref   VARCHAR(100) NULL COMMENT 'Mã giao dịch ngân hàng khi đối soát thủ công',
  idempotency_key     CHAR(36)     NULL COMMENT 'X-Idempotency-Key (NFR-REL-02)',
  created_at          DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  paid_at             DATETIME     NULL,
  PRIMARY KEY (transaction_id),
  UNIQUE KEY uq_pay_gateway_ref (gateway_txn_ref),
  UNIQUE KEY uq_pay_idempotency (idempotency_key),
  KEY ix_pay_shift_status (shift_id, status, paid_at),
  KEY ix_pay_status_paid (status, paid_at)            COMMENT 'Báo cáo doanh thu theo khoảng ngày (UC-20, GĐ11)',
  KEY ix_pay_invoice (invoice_id),
  CONSTRAINT fk_pay_invoice FOREIGN KEY (invoice_id) REFERENCES invoices (invoice_id),
  CONSTRAINT fk_pay_shift   FOREIGN KEY (shift_id)   REFERENCES shifts (shift_id),
  CONSTRAINT fk_pay_cashier FOREIGN KEY (cashier_id) REFERENCES employees (employee_id),
  CONSTRAINT fk_pay_deposit FOREIGN KEY (deposit_id) REFERENCES deposit_payments (deposit_id),
  CONSTRAINT ck_pay_amount   CHECK (amount > 0),
  CONSTRAINT ck_pay_cash     CHECK (method <> 'CASH' OR received_amount IS NULL OR received_amount >= amount),
  CONSTRAINT ck_pay_deposit  CHECK ((method = 'DEPOSIT') = (deposit_id IS NOT NULL)),
  CONSTRAINT ck_pay_manual   CHECK (is_manual_verified = FALSE OR manual_verify_ref IS NOT NULL)
) ENGINE=InnoDB COMMENT='Giao dịch thanh toán (PaymentTransaction)';

-- 25. Nhật ký điều chỉnh đơn thường nhật (OrderAdjustmentLog) — khác AuditLog (không cần duyệt)
CREATE TABLE order_adjustment_logs (
  log_id         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  order_id       BIGINT UNSIGNED NOT NULL,
  order_item_id  BIGINT UNSIGNED NULL,
  action_type    ENUM('CANCEL_ITEM','MODIFY_ITEM','RETURN_SEALED','REPRINT_INVOICE','REOPEN_ORDER') NOT NULL,
  quantity       SMALLINT     NULL,
  reason         VARCHAR(255) NULL,
  performed_by   BIGINT UNSIGNED NOT NULL,
  performed_at   DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (log_id),
  KEY ix_adjlog_order (order_id),
  CONSTRAINT fk_adjlog_order FOREIGN KEY (order_id)      REFERENCES table_orders (order_id),
  CONSTRAINT fk_adjlog_item  FOREIGN KEY (order_item_id) REFERENCES order_items (order_item_id),
  CONSTRAINT fk_adjlog_actor FOREIGN KEY (performed_by)  REFERENCES employees (employee_id)
) ENGINE=InnoDB COMMENT='Nhật ký điều chỉnh đơn (OrderAdjustmentLog)';

-- =====================================================================================
-- NHÓM 1 (tiếp) — Bảng phụ thuộc khu vực / ca được tạo sau areas
-- =====================================================================================

-- 26. Ghi chú bàn giao khu vực (HandoverNote) — nhánh Chạy bàn của UC-03
CREATE TABLE handover_notes (
  handover_id            BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  shift_id               BIGINT UNSIGNED NOT NULL,
  area_id                BIGINT UNSIGNED NOT NULL,
  from_employee_id       BIGINT UNSIGNED NOT NULL,
  to_employee_id         BIGINT UNSIGNED NULL,
  pending_items_summary  TEXT     NULL COMMENT 'Bàn/đơn dở dang lúc bàn giao (ảnh chụp văn bản)',
  special_notes          TEXT     NULL,
  created_at             DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  acknowledged_at        DATETIME NULL,
  PRIMARY KEY (handover_id),
  KEY ix_handover_area (area_id, created_at),
  KEY ix_handover_shift (shift_id),
  CONSTRAINT fk_handover_shift FOREIGN KEY (shift_id)         REFERENCES shifts (shift_id),
  CONSTRAINT fk_handover_area  FOREIGN KEY (area_id)          REFERENCES areas (area_id),
  CONSTRAINT fk_handover_from  FOREIGN KEY (from_employee_id) REFERENCES employees (employee_id),
  CONSTRAINT fk_handover_to    FOREIGN KEY (to_employee_id)   REFERENCES employees (employee_id)
) ENGINE=InnoDB COMMENT='Ghi chú bàn giao khu vực (HandoverNote)';

-- 27. Biên bản kết ca Thu ngân BM-06 (ShiftClosingReport) — tối đa 1 biên bản / ca
--     Số liệu doanh thu là ảnh chụp tại lúc lập chứng từ; cash_variance là cột sinh.
CREATE TABLE shift_closing_reports (
  report_id              BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  shift_id               BIGINT UNSIGNED NOT NULL,
  cashier_id             BIGINT UNSIGNED NOT NULL,
  opened_at              DATETIME      NOT NULL COMMENT 'Thời điểm mở két đầu ca',
  opening_cash           DECIMAL(12,0) NOT NULL DEFAULT 0 COMMENT 'Tiền quỹ đầu ca',
  cash_revenue           DECIMAL(12,0) NOT NULL DEFAULT 0 COMMENT 'Σ CASH SUCCESS theo payment_transactions.shift_id',
  vietqr_revenue         DECIMAL(12,0) NOT NULL DEFAULT 0,
  card_revenue           DECIMAL(12,0) NOT NULL DEFAULT 0,
  deposit_applied_total  DECIMAL(12,0) NOT NULL DEFAULT 0 COMMENT 'Tiền cọc đã khấu trừ vào hóa đơn trong ca',
  deposit_cash_net       DECIMAL(12,0) NOT NULL DEFAULT 0 COMMENT 'Tiền cọc mặt nhận vào két − hoàn ra trong ca',
  actual_cash_counted    DECIMAL(12,0) NOT NULL COMMENT 'Tiền mặt đếm thực tế',
  cash_variance          DECIMAL(13,0) AS (actual_cash_counted - (opening_cash + cash_revenue + deposit_cash_net)) STORED,
  variance_reason        VARCHAR(500)  NULL,
  unpaid_table_summary   VARCHAR(500)  NULL COMMENT 'Danh sách bàn chưa thanh toán chuyển ca sau',
  print_status           ENUM('NOT_PRINTED','PRINTED','PRINT_FAILED') NOT NULL DEFAULT 'NOT_PRINTED',
  created_at             DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (report_id),
  UNIQUE KEY uq_closing_shift (shift_id),
  CONSTRAINT fk_closing_shift   FOREIGN KEY (shift_id)   REFERENCES shifts (shift_id),
  CONSTRAINT fk_closing_cashier FOREIGN KEY (cashier_id) REFERENCES employees (employee_id),
  CONSTRAINT ck_closing_cash    CHECK (actual_cash_counted >= 0 AND opening_cash >= 0),
  CONSTRAINT ck_closing_reason  CHECK (cash_variance = 0 OR COALESCE(CHAR_LENGTH(variance_reason), 0) >= 10)
) ENGINE=InnoDB COMMENT='Biên bản kết ca BM-06 (ShiftClosingReport)';

-- =====================================================================================
-- NHÓM 5 — KIỂM SOÁT & CẤU HÌNH (2 bảng)
-- =====================================================================================

-- 28. Nhật ký kiểm toán bất biến (AuditLog) — chỉ INSERT/SELECT; trigger chặn UPDATE/DELETE
CREATE TABLE audit_logs (
  log_id         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  action_type    ENUM('APPROVE_DISCOUNT','VOID_SERVED_ITEM','COMP_ITEM','DEPOSIT_EDIT','DEPOSIT_CANCEL',
                      'NO_SHOW_DEPOSIT','SHIFT_CLOSED','BILL_MERGED_SPLIT','MENU_PRICE_UPDATE','MENU_DISABLE',
                      'CONFIG_CHANGED','EMPLOYEE_CREATED','ROLE_OR_LOCK_CHANGED','PASSWORD_RESET') NOT NULL,
  target_entity  VARCHAR(50)  NOT NULL COMMENT 'Tên bảng / thực thể bị tác động',
  target_id      VARCHAR(50)  NOT NULL,
  before_value   JSON         NULL,
  after_value    JSON         NULL,
  reason         VARCHAR(500) NULL,
  actor_id       BIGINT UNSIGNED NOT NULL,
  approver_id    BIGINT UNSIGNED NULL,
  `timestamp`    DATETIME(3)  NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
  PRIMARY KEY (log_id),
  KEY ix_audit_type_time (action_type, `timestamp`),
  KEY ix_audit_actor (actor_id, `timestamp`),
  KEY ix_audit_target (target_entity, target_id),
  CONSTRAINT fk_audit_actor    FOREIGN KEY (actor_id)    REFERENCES employees (employee_id),
  CONSTRAINT fk_audit_approver FOREIGN KEY (approver_id) REFERENCES employees (employee_id)
) ENGINE=InnoDB COMMENT='Nhật ký kiểm toán bất biến (AuditLog)';

-- 29. Tham số cấu hình động (SystemConfig) — đúng 1 dòng (config_id = 1)
CREATE TABLE system_configs (
  config_id            TINYINT UNSIGNED NOT NULL DEFAULT 1,
  vat_rate             DECIMAL(4,2)     NOT NULL DEFAULT 8.00,
  lock_before_minutes  SMALLINT UNSIGNED NOT NULL DEFAULT 60,
  no_show_grace_min    SMALLINT UNSIGNED NOT NULL DEFAULT 15,
  kds_warn_yellow_min  SMALLINT UNSIGNED NOT NULL DEFAULT 10,
  kds_warn_red_min     SMALLINT UNSIGNED NOT NULL DEFAULT 20,
  updated_by           BIGINT UNSIGNED  NULL,
  updated_at           DATETIME         NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (config_id),
  CONSTRAINT fk_config_updater FOREIGN KEY (updated_by) REFERENCES employees (employee_id),
  CONSTRAINT ck_config_single  CHECK (config_id = 1),
  CONSTRAINT ck_config_vat     CHECK (vat_rate IN (0, 8, 10)),
  CONSTRAINT ck_config_lock    CHECK (lock_before_minutes BETWEEN 15 AND 240),
  CONSTRAINT ck_config_noshow  CHECK (no_show_grace_min BETWEEN 15 AND 30),
  CONSTRAINT ck_config_kds     CHECK (kds_warn_yellow_min >= 1 AND kds_warn_red_min > kds_warn_yellow_min)
) ENGINE=InnoDB COMMENT='Tham số cấu hình động (SystemConfig)';

-- =====================================================================================
-- VIEW — thuộc tính dẫn xuất của TableOrder (không lưu để đảm bảo 3NF)
-- =====================================================================================
-- items_total     : Σ (quantity − returned_sealed_qty) × locked_unit_price − item_discount
--                   của các dòng không bị hủy/hết, không phải món tặng.
-- deposit_amount  : tiền cọc HELD/APPLIED gắn vào đơn (/depositAmount trong bản phân tích).
CREATE VIEW v_table_order_totals AS
SELECT
  o.order_id,
  o.status,
  COALESCE(SUM(CASE
      WHEN i.item_status IN ('DA_HUY','TAM_HET') OR i.is_complimentary THEN 0
      ELSE (i.quantity - i.returned_sealed_qty) * i.locked_unit_price - i.item_discount
  END), 0) AS items_total,
  COALESCE(SUM(CASE WHEN i.item_status IN ('CHO_CHE_BIEN','DANG_CHUAN_BI','SAN_SANG') THEN 1 ELSE 0 END), 0) AS pending_item_lines,
  (SELECT d.amount FROM deposit_payments d
    WHERE d.applied_order_id = o.order_id AND d.status IN ('HELD','APPLIED')) AS deposit_amount
FROM table_orders o
LEFT JOIN order_tickets t ON t.order_id = o.order_id
LEFT JOIN order_items  i ON i.ticket_id = t.ticket_id
GROUP BY o.order_id, o.status;

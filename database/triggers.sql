-- =====================================================================================
-- RTSMS — Trigger bảo vệ toàn vẹn dữ liệu (chạy sau schema.sql)
--   1. trg_audit_logs_no_update / trg_audit_logs_no_delete : nhật ký kiểm toán bất biến (NFR-FUNC-02)
--   2. trg_invoices_paid_immutable / trg_invoices_no_delete_paid : hóa đơn đã PAID khóa số liệu
--   3. trg_payments_success_immutable : giao dịch đã SUCCESS không được sửa số tiền / phương thức
-- =====================================================================================
USE rtsms;

DROP TRIGGER IF EXISTS trg_audit_logs_no_update;
DROP TRIGGER IF EXISTS trg_audit_logs_no_delete;
DROP TRIGGER IF EXISTS trg_invoices_paid_immutable;
DROP TRIGGER IF EXISTS trg_invoices_no_delete_paid;
DROP TRIGGER IF EXISTS trg_payments_success_immutable;

DELIMITER $$

CREATE TRIGGER trg_audit_logs_no_update
BEFORE UPDATE ON audit_logs
FOR EACH ROW
BEGIN
  SIGNAL SQLSTATE '45000'
    SET MESSAGE_TEXT = 'audit_logs la nhat ky bat bien: khong duoc UPDATE (NFR-FUNC-02)';
END$$

CREATE TRIGGER trg_audit_logs_no_delete
BEFORE DELETE ON audit_logs
FOR EACH ROW
BEGIN
  SIGNAL SQLSTATE '45000'
    SET MESSAGE_TEXT = 'audit_logs la nhat ky bat bien: khong duoc DELETE (NFR-FUNC-02)';
END$$

-- Hóa đơn đã PAID: chỉ cho phép cập nhật trạng thái in (in lại), không đổi số liệu/trạng thái.
CREATE TRIGGER trg_invoices_paid_immutable
BEFORE UPDATE ON invoices
FOR EACH ROW
BEGIN
  IF OLD.status = 'PAID' AND (
       NEW.status            <> OLD.status
    OR NEW.invoice_number    <> OLD.invoice_number
    OR NEW.shift_id          <> OLD.shift_id
    OR NEW.cashier_id        <> OLD.cashier_id
    OR NEW.invoice_type      <> OLD.invoice_type
    OR NEW.subtotal          <> OLD.subtotal
    OR NEW.discount_amount   <> OLD.discount_amount
    OR NEW.vat_rate          <> OLD.vat_rate
    OR NEW.deposit_deducted  <> OLD.deposit_deducted
    OR NOT (NEW.promotion_id      <=> OLD.promotion_id)
    OR NOT (NEW.parent_invoice_id <=> OLD.parent_invoice_id)
    OR NOT (NEW.paid_at           <=> OLD.paid_at)
  ) THEN
    SIGNAL SQLSTATE '45000'
      SET MESSAGE_TEXT = 'Hoa don da PAID bi khoa: chi duoc cap nhat trang thai in';
  END IF;
END$$

CREATE TRIGGER trg_invoices_no_delete_paid
BEFORE DELETE ON invoices
FOR EACH ROW
BEGIN
  IF OLD.status = 'PAID' THEN
    SIGNAL SQLSTATE '45000'
      SET MESSAGE_TEXT = 'Hoa don da PAID khong duoc xoa';
  END IF;
END$$

CREATE TRIGGER trg_payments_success_immutable
BEFORE UPDATE ON payment_transactions
FOR EACH ROW
BEGIN
  IF OLD.status = 'SUCCESS' AND (
       NEW.status     <> OLD.status
    OR NEW.amount     <> OLD.amount
    OR NEW.method     <> OLD.method
    OR NEW.shift_id   <> OLD.shift_id
    OR NEW.invoice_id <> OLD.invoice_id
  ) THEN
    SIGNAL SQLSTATE '45000'
      SET MESSAGE_TEXT = 'Giao dich da SUCCESS bi khoa';
  END IF;
END$$

DELIMITER ;

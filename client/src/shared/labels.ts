/**
 * Quy tắc ngôn ngữ giao diện (Design_GiaoDien v2 — Mục 1.4):
 * KHÔNG hiển thị mã UC/NFR, tên bảng, mã enum thô hay thuật ngữ kỹ thuật cho người dùng cuối.
 * Mọi enum & mã lỗi từ API đều đi qua bảng nhãn ở đây.
 */
import type { components } from "./apiTypes";

type S = components["schemas"];
export type RoleId = S["RoleId"];
export type DiningTableStatus = S["DiningTableStatus"];
export type OrderItemStatus = S["OrderItemStatus"];
export type ReservationStatus = S["ReservationStatus"];
export type InvoiceStatus = S["InvoiceStatus"];
export type PaymentMethod = S["PaymentMethod"] | "DEPOSIT";
export type StationId = S["StationId"];

export const ROLE_LABEL: Record<RoleId, string> = {
  RECEPTIONIST: "Lễ tân",
  WAITER: "Chạy bàn",
  KITCHEN_BAR: "Bếp / Quầy bia",
  CASHIER: "Thu ngân",
  MANAGER: "Quản lý",
};

export const TABLE_STATUS_LABEL: Record<DiningTableStatus, string> = {
  TRONG: "Trống",
  DA_DAT: "Đã đặt",
  CO_KHACH: "Có khách",
  CHO_THANH_TOAN: "Chờ thanh toán",
  CHO_DON: "Chờ dọn",
};

/** Nhãn trạng thái món cho Chạy bàn / Thu ngân. */
export const ITEM_STATUS_LABEL: Record<OrderItemStatus, string> = {
  CHO_CHE_BIEN: "Chờ làm",
  DANG_CHUAN_BI: "Đang làm",
  SAN_SANG: "Xong – chờ bưng",
  DA_PHUC_VU: "Đã ra",
  DA_HUY: "Đã hủy",
  TAM_HET: "Hết món",
};

/** Nhãn trạng thái món trên màn hình KDS (null = không hiển thị). */
export const KDS_ITEM_STATUS_LABEL: Record<OrderItemStatus, string | null> = {
  CHO_CHE_BIEN: "Mới",
  DANG_CHUAN_BI: "Đang làm",
  SAN_SANG: "Đã xong",
  DA_PHUC_VU: null,
  DA_HUY: "Hủy món",
  TAM_HET: "Hết món",
};

export const RESERVATION_STATUS_LABEL: Record<ReservationStatus, string> = {
  WAITING_ASSIGN: "Chưa gán bàn",
  BOOKED: "Đã xác nhận",
  CHECKED_IN: "Đã nhận bàn",
  CANCELLED: "Đã hủy",
  NO_SHOW: "Không đến",
};

export const INVOICE_STATUS_LABEL: Record<InvoiceStatus, string> = {
  PROFORMA: "Tạm tính",
  PAID: "Đã thanh toán",
  CANCELLED: "Đã hủy",
};

export const PAYMENT_METHOD_LABEL: Record<PaymentMethod, string> = {
  CASH: "Tiền mặt",
  VIETQR: "VietQR",
  CARD: "Thẻ",
  DEPOSIT: "Tiền cọc",
};

export const STATION_LABEL: Record<StationId, string> = {
  KITCHEN: "Bếp",
  BEER_BAR: "Quầy bia",
};

/** 14 loại nhật ký kiểm toán. */
export const AUDIT_ACTION_LABEL = {
  APPROVE_DISCOUNT: "Duyệt giảm giá sự cố",
  VOID_SERVED_ITEM: "Duyệt hủy món đã ra",
  COMP_ITEM: "Duyệt tặng món",
  DEPOSIT_EDIT: "Sửa tiền cọc",
  DEPOSIT_CANCEL: "Hủy / hoàn tiền cọc",
  NO_SHOW_DEPOSIT: "Khách không đến – xử lý cọc",
  SHIFT_CLOSED: "Chốt ca",
  BILL_MERGED_SPLIT: "Gộp / tách hóa đơn",
  MENU_PRICE_UPDATE: "Đổi giá món",
  MENU_DISABLE: "Ngừng bán món",
  CONFIG_CHANGED: "Đổi cấu hình hệ thống",
  EMPLOYEE_CREATED: "Tạo tài khoản",
  ROLE_OR_LOCK_CHANGED: "Đổi quyền / khóa tài khoản",
  PASSWORD_RESET: "Đặt lại mật khẩu",
} as const;
export type AuditAction = keyof typeof AUDIT_ACTION_LABEL;

/** Mã lỗi API → câu thông báo cho người dùng (có thể chèn {biến} từ error.details). */
export const ERROR_MESSAGE: Record<string, string> = {
  ERR_ITEM_ALREADY_PREPARING:
    "Bếp đã bắt đầu làm món này nên không hủy được. Nếu khách phàn nàn, hãy dùng Báo sự cố.",
  ERR_TABLE_VERSION_MISMATCH: "Bàn vừa được người khác cập nhật. Sơ đồ đã làm mới, vui lòng chọn lại.",
  ERR_INVOICE_NOT_PAID: "Bàn chưa thanh toán xong. Vui lòng báo Thu ngân.",
  ERR_MENU_OUT_OF_STOCK: "Món vừa hết. Đã bỏ khỏi giỏ, mời khách chọn món khác.",
  ERR_RESERVATION_CONFLICT: "Bàn đã có khách đặt trùng giờ. Vui lòng chọn bàn khác.",
  ERR_SHIFT_VARIANCE_REASON_REQUIRED: "Tiền đếm bị lệch. Vui lòng ghi lý do (ít nhất 10 ký tự).",
  ERR_INSUFFICIENT_CASH: "Tiền khách đưa chưa đủ.",
  ERR_ACCOUNT_TEMPORARILY_LOCKED: "Nhập sai quá 5 lần. Vui lòng thử lại sau ít phút.",
  ERR_ACCOUNT_DISABLED: "Tài khoản đã bị khóa. Vui lòng liên hệ Quản lý.",
  ERR_INVALID_CREDENTIALS: "Sai tên đăng nhập hoặc mật khẩu.",
  ERR_PRINTER_OFFLINE: "Máy in chưa sẵn sàng (hết giấy hoặc mất kết nối). Đã lưu để in lại.",
  ERR_FORBIDDEN_ROLE: "Bạn không có quyền thực hiện thao tác này.",
  ERR_UNAUTHORIZED: "Phiên đăng nhập không hợp lệ. Vui lòng đăng nhập lại.",
  ERR_TOKEN_EXPIRED: "Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.",
  ERR_SESSION_REVOKED: "Phiên đăng nhập đã kết thúc. Vui lòng đăng nhập lại.",
  ERR_SESSION_IDLE_TIMEOUT: "Màn hình đã tự khóa sau 30 phút không thao tác. Vui lòng đăng nhập lại.",
  ERR_VALIDATION_FAILED: "Dữ liệu nhập chưa đúng, vui lòng kiểm tra lại.",
  ERR_RESOURCE_NOT_FOUND: "Không tìm thấy dữ liệu.",
  ERR_INVALID_STATE_TRANSITION: "Dữ liệu vừa thay đổi, vui lòng tải lại và thử lại.",
  ERR_NETWORK: "Mất kết nối tới máy chủ. Vui lòng kiểm tra Wi-Fi.",
  ERR_INTERNAL: "Lỗi hệ thống. Vui lòng thử lại.",
};

export function errorMessage(code: string | undefined, fallback?: string): string {
  return (code && ERROR_MESSAGE[code]) || fallback || ERROR_MESSAGE.ERR_INTERNAL;
}

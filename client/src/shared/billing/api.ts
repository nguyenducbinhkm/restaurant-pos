/** Thanh toán & giải phóng bàn (UC-14, UC-15, UC-07) — dùng chung cho Chạy bàn và Thu ngân. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { toast } from "sonner";
import { api, ApiError } from "../apiClient";
import { TABLE_MAP_KEY } from "../tables/api";
import { wsClient } from "../wsClient";

export interface QueueRow {
  order_id: number; order_code: string; status: "OPEN" | "WAITING_PAYMENT" | "PAID"; table_number: string;
  guest_count: number; opened_at: string; waiting_since: string | null; paid_at: string | null;
  items_total: number; pending_item_lines: number; has_deposit: boolean; invoice_id: number | null;
}
export interface CashierQueue { waiting: QueueRow[]; dining: QueueRow[]; paid: QueueRow[]; server_time: string }

export interface Txn {
  transaction_id: number; method: "CASH" | "VIETQR" | "CARD" | "DEPOSIT"; status: "PENDING" | "SUCCESS" | "FAILED" | "EXPIRED";
  amount: number; received_amount: number | null; change_amount: number | null; gateway_txn_ref: string | null;
  card_last4: string | null; is_manual_verified: boolean; created_at: string; paid_at: string | null; qr_payload?: string;
}
export interface InvoiceDetail {
  invoice_id: number; invoice_number: string; status: "PROFORMA" | "PAID" | "CANCELLED"; order_ids: number[];
  invoice_type: "SINGLE" | "MERGED" | "SPLIT_CHILD"; parent_invoice_id: number | null;
  siblings: { invoice_id: number; invoice_number: string; status: string; amount_due: number }[];
  order_status: string | null; table_number: string; guest_count: number;
  lines: { line_id: number; order_item_id: number; table_number: string; item_name: string; quantity: number;
    unit_price: number; line_discount: number; line_total: number }[];
  subtotal: number; promotion: { promotion_id: number; promo_code: string; name: string } | null;
  discount_amount: number; vat_rate: number; vat_amount: number; deposit_deducted: number; deposit_code: string | null;
  amount_due: number; deposit_excess: number; pending_item_lines: number; print_status: string; print_count: number;
  paid_at: string | null; pending_payment: Txn | null; payment: Txn | null;
}
export interface PayResult { invoice_id: number; transaction: Txn; qr_expires_at: string | null; invoice: InvoiceDetail }

export const QUEUE_KEY = ["cashier", "queue"] as const;
export const invoiceKey = (orderId: number) => ["cashier", "invoice", orderId] as const;

const QUEUE_EVENTS = ["table.waiting_payment", "table.status_changed", "payment.vietqr_confirmed", "kds.ticket_new", "item.ready_alert"];
export function useCashierQueue() {
  const qc = useQueryClient();
  useEffect(() => {
    const run = () => void qc.invalidateQueries({ queryKey: QUEUE_KEY });
    const offs = QUEUE_EVENTS.map((e) => wsClient.on(e, run));
    return () => offs.forEach((o) => o());
  }, [qc]);
  return useQuery({ queryKey: QUEUE_KEY, queryFn: () => api.get<CashierQueue>("/cashier/queue"), refetchInterval: 60_000 });
}

/** Mở hóa đơn tạm tính của phiên (server tính lại theo món mới nhất). */
export function useInvoice(orderId: number | null) {
  return useQuery({
    queryKey: invoiceKey(orderId ?? 0),
    queryFn: () => api.post<InvoiceDetail>(`/orders/${orderId}/invoice`),
    enabled: Boolean(orderId),
  });
}

// ------------------------------------------------------------------ Chạy bàn
export interface RequestPaymentBody { returns: { order_item_id: number; quantity: number }[]; cancel_item_ids: number[] }

function useFloorMutation<V>(fn: (v: V) => Promise<unknown>, msg: (v: V) => string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: (_, v) => toast.success(msg(v)),
    onError: (e) => toast.error((e as ApiError).message),
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: TABLE_MAP_KEY });
      void qc.invalidateQueries({ queryKey: ["orders"] });
    },
  });
}

export const useRequestPayment = () =>
  useFloorMutation((v: { orderId: number; body: RequestPaymentBody; label: string }) =>
    api.post(`/orders/${v.orderId}/request-payment`, v.body), (v) => `Đã gửi Thu ngân tính tiền bàn ${v.label}`);
export const useReleaseTable = () =>
  useFloorMutation((v: { tableId: number; label: string; has_lost_items: boolean; lost_note?: string }) =>
    api.post(`/tables/${v.tableId}/release`, { has_lost_items: v.has_lost_items, lost_note: v.lost_note || null }),
  (v) => `Đã giải phóng bàn ${v.label} — chờ dọn`);
export const useTableReady = () =>
  useFloorMutation((v: { tableId: number; label: string }) => api.post(`/tables/${v.tableId}/ready`),
    (v) => `Bàn ${v.label} đã sẵn sàng đón khách`);

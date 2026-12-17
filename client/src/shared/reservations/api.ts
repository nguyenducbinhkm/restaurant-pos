/** Lịch đặt bàn & tiền cọc (UC-04) — dùng chung cho Lễ tân, Thu ngân, Quản lý. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { toast } from "sonner";
import { api, ApiError } from "../apiClient";
import type { ReservationStatus } from "../labels";
import { TABLE_MAP_KEY } from "../tables/api";
import { wsClient } from "../wsClient";

export interface Reservation {
  reservation_id: number; reservation_code: string; customer_name: string; customer_phone: string;
  arrival_time: string; expected_end_time: string | null; party_size: number; guest_notes: string | null;
  pre_order_note: string | null; requested_deposit: number; status: ReservationStatus; cancel_reason: string | null;
  checked_in_at: string | null;
  tables: { table_id: number; table_number: string; status: string; capacity: number; area_id: number }[];
  capacity: number;
  deposit: { deposit_id: number; amount: number; method: string; status: "HELD" | "APPLIED" | "REFUNDED"; paid_at: string } | null;
  deposit_pending: boolean; in_lock_window: boolean; late_minutes: number; no_show_due: boolean; order_id: number | null;
}
export interface ReservationInput {
  customer_name: string; customer_phone: string; arrival_time: string; party_size: number; table_ids: number[];
  guest_notes?: string | null; pre_order_note?: string | null; requested_deposit?: number;
}
export interface ReservationQuery { q?: string; status?: string; date?: string; deposit_pending?: boolean }

const KEY = ["reservations"] as const;
const EVENTS = ["reservation.changed", "table.status_changed", "table.lock_60m_alert"];

export function useReservations(params: ReservationQuery, enabled = true) {
  const qc = useQueryClient();
  useEffect(() => {
    const run = () => void qc.invalidateQueries({ queryKey: KEY });
    const offs = EVENTS.map((e) => wsClient.on(e, run));
    return () => offs.forEach((o) => o());
  }, [qc]);
  const clean = Object.fromEntries(Object.entries(params).filter(([, v]) => v !== "" && v !== undefined && v !== false));
  return useQuery({
    queryKey: [...KEY, clean],
    queryFn: () => api.get<Reservation[]>("/reservations", clean as Record<string, string>),
    refetchInterval: 60_000,
    enabled,
  });
}

/** Ngày hôm nay dạng YYYY-MM-DD theo giờ máy. */
export const todayIso = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
};

function useResMutation<V>(fn: (v: V) => Promise<Reservation>, msg: (r: Reservation) => string) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: (r) => toast.success(msg(r)),
    onError: (e) => toast.error((e as ApiError).message),
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: KEY });
      void qc.invalidateQueries({ queryKey: TABLE_MAP_KEY });
    },
  });
}

export const useCreateReservation = () =>
  useResMutation((v: ReservationInput) => api.post<Reservation>("/reservations", v),
    (r) => `Đã đặt ${r.reservation_code} — ${r.customer_name}${r.tables.length ? ` (${r.tables.map((t) => t.table_number).join(" + ")})` : " — chưa gán bàn"}`);
export const useUpdateReservation = () =>
  useResMutation((v: { id: number; body: Partial<ReservationInput> }) => api.patch<Reservation>(`/reservations/${v.id}`, v.body),
    (r) => `Đã cập nhật lịch ${r.reservation_code}`);
export const useCheckIn = () =>
  useResMutation((v: { id: number; guest_count?: number }) => api.post<Reservation>(`/reservations/${v.id}/check-in`, { guest_count: v.guest_count }),
    (r) => `Đã nhận bàn cho ${r.customer_name} — ${r.tables.map((t) => t.table_number).join(" + ")}`);
export const useCancelReservation = () =>
  useResMutation((v: { id: number; action: "CANCEL" | "NO_SHOW"; reason?: string; refund_deposit?: boolean }) =>
    api.post<Reservation>(`/reservations/${v.id}/cancel-or-noshow`, { action: v.action, reason: v.reason || null, refund_deposit: v.refund_deposit ?? false }),
  (r) => (r.status === "NO_SHOW" ? `Đã ghi nhận khách ${r.customer_name} không đến` : `Đã hủy lịch ${r.reservation_code}`));
export const useConfirmDeposit = () =>
  useResMutation((v: { id: number; amount: number; method: "CASH" | "VIETQR" | "CARD" }) =>
    api.post<Reservation>(`/reservations/${v.id}/deposit-confirm`, { amount: v.amount, method: v.method }),
  (r) => `Đã nhận cọc ${r.reservation_code} — đang in phiếu BM-01`);

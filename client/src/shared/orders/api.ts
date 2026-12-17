/** Đơn bàn, thực đơn & giỏ món (UC-08/09/10) — dùng chung cho Chạy bàn (và Thu ngân ở GĐ7). */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect } from "react";
import { toast } from "sonner";
import { create } from "zustand";
import { api, ApiError } from "../apiClient";
import { safeGet, safeSet } from "../auth/deviceId";
import type { OrderItemStatus, StationId } from "../labels";
import { TABLE_MAP_KEY } from "../tables/api";
import { wsClient } from "../wsClient";

export interface OrderItemRow {
  order_item_id: number; ticket_id: number; menu_item_id: number; name: string; station_id: StationId;
  quantity: number; locked_unit_price: number; special_note: string | null; item_status: OrderItemStatus;
  returned_sealed_qty: number; is_complimentary: boolean; item_discount: number; line_total: number;
  ready_at: string | null; served_at: string | null;
}
export interface OrderTicketRow {
  ticket_id: number; ticket_number: string; ticket_type: string; priority_level: string; sent_at: string;
  created_by: string | null; print_status: string; items: OrderItemRow[];
}
export interface OrderDetail {
  order_id: number; order_code: string; status: "OPEN" | "WAITING_PAYMENT" | "PAID"; guest_count: number;
  opened_at: string; tables: { table_id: number; table_number: string; area_id: number; is_primary: boolean }[];
  items_total: number; pending_item_lines: number; deposit_amount: number | null; tickets: OrderTicketRow[];
}
export interface MenuRow {
  menu_item_id: number; item_code: string; name: string; category_id: number; category_name: string;
  station_id: StationId; current_price: number; unit: string; is_quick_pick: boolean; is_sealed_packaged: boolean;
  availability_status: "AVAILABLE" | "OUT_OF_STOCK"; is_active: boolean; image_url: string | null;
}

export const orderKey = (id: number) => ["orders", id] as const;
export const MENU_KEY = ["menu", "selling"] as const;

function useInvalidate(events: string[], keys: readonly (readonly unknown[])[]) {
  const qc = useQueryClient();
  const run = useCallback(() => keys.forEach((k) => void qc.invalidateQueries({ queryKey: k })),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [qc, JSON.stringify(keys)]);
  useEffect(() => {
    const offs = events.map((e) => wsClient.on(e, run));
    return () => offs.forEach((o) => o());
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [run, events.join()]);
}

export function useOrder(orderId: number | null | undefined) {
  useInvalidate(["table.status_changed", "item.ready_alert", "kds.item_updated"], orderId ? [orderKey(orderId)] : []);
  return useQuery({ queryKey: orderKey(orderId ?? 0), queryFn: () => api.get<OrderDetail>(`/orders/${orderId}`), enabled: Boolean(orderId) });
}

/** Thực đơn đang kinh doanh (kể cả món tạm hết để tô xám). */
export function useMenu() {
  useInvalidate(["menu.updated", "menu.out_of_stock"], [MENU_KEY]);
  return useQuery({
    queryKey: MENU_KEY,
    queryFn: async () => (await api.get<MenuRow[]>("/admin/menu-items")).filter((m) => m.is_active),
    staleTime: 5 * 60_000,
  });
}

function useOrderMutation<V, R>(fn: (v: V) => Promise<R>, success?: (r: R, v: V) => string | null) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: (r, v) => {
      const msg = success?.(r, v);
      if (msg) toast.success(msg);
    },
    onError: (e) => toast.error((e as ApiError).message),
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: ["orders"] });
      void qc.invalidateQueries({ queryKey: TABLE_MAP_KEY });
    },
  });
}

export const useServe = () =>
  useOrderMutation((ids: number[]) => api.patch("/order-items/serve", { order_item_ids: ids }), (_, ids) => `Đã bưng ${ids.length} món ra bàn`);
export const useCancelItem = () =>
  useOrderMutation((id: number) => api.patch<OrderItemRow>(`/order-items/${id}/cancel`), (r) => `Đã hủy ${r.name} — bếp đã được báo`);
export const useModifyItem = () =>
  useOrderMutation((v: { id: number; quantity: number }) => api.patch<OrderItemRow>(`/order-items/${v.id}`, { quantity: v.quantity }),
    (r) => `Đã sửa ${r.name} thành ${r.quantity}`);

// ================================================================ Giỏ món (lưu trên máy, chống mất khi rớt Wi-Fi)
export interface CartLine { menu_item_id: number; name: string; price: number; station_id: StationId; quantity: number; note: string }
interface Cart { lines: CartLine[]; key: string; pending: boolean }
interface CartState {
  carts: Record<number, Cart>;
  get: (orderId: number) => Cart;
  add: (orderId: number, m: Pick<MenuRow, "menu_item_id" | "name" | "current_price" | "station_id">, qty?: number, note?: string) => void;
  setQty: (orderId: number, idx: number, qty: number) => void;
  setNote: (orderId: number, idx: number, note: string) => void;
  setPending: (orderId: number, pending: boolean) => void;
  clear: (orderId: number) => void;
}
const CART_KEY = "rtsms.carts";
const emptyCart = (): Cart => ({ lines: [], key: crypto.randomUUID(), pending: false });

export const useCart = create<CartState>((set, get) => {
  let initial: Record<number, Cart> = {};
  try { initial = JSON.parse(safeGet(CART_KEY) ?? "{}"); } catch { /* bỏ qua */ }
  const save = (carts: Record<number, Cart>) => { safeSet(CART_KEY, JSON.stringify(carts)); return { carts }; };
  const update = (orderId: number, fn: (c: Cart) => Cart) => set((s) => save({ ...s.carts, [orderId]: fn(s.carts[orderId] ?? emptyCart()) }));
  return {
    carts: initial,
    get: (orderId) => get().carts[orderId] ?? emptyCart(),
    add: (orderId, m, qty = 1, note = "") => update(orderId, (c) => {
      const idx = c.lines.findIndex((l) => l.menu_item_id === m.menu_item_id && l.note === note);
      const lines = [...c.lines];
      if (idx >= 0) lines[idx] = { ...lines[idx], quantity: Math.min(99, lines[idx].quantity + qty) };
      else lines.push({ menu_item_id: m.menu_item_id, name: m.name, price: m.current_price, station_id: m.station_id, quantity: qty, note });
      return { ...c, lines };
    }),
    setQty: (orderId, idx, qty) => update(orderId, (c) => ({
      ...c, lines: qty <= 0 ? c.lines.filter((_, i) => i !== idx) : c.lines.map((l, i) => (i === idx ? { ...l, quantity: Math.min(99, qty) } : l)),
    })),
    setNote: (orderId, idx, note) => update(orderId, (c) => ({ ...c, lines: c.lines.map((l, i) => (i === idx ? { ...l, note } : l)) })),
    setPending: (orderId, pending) => update(orderId, (c) => ({ ...c, pending })),
    clear: (orderId) => set((s) => { const next = { ...s.carts }; delete next[orderId]; return save(next); }),
  };
});

export interface TicketResult { ticket_id: number; ticket_number: string; routed_stations: string[]; items: OrderItemRow[] }

/** Gửi giỏ món với khóa chống trùng cố định của giỏ (bấm đúp / gửi lại sau rớt mạng không tạo phiếu trùng). */
export async function sendCart(orderId: number): Promise<TicketResult> {
  const cart = useCart.getState().get(orderId);
  return api.postIdempotent<TicketResult>(`/orders/${orderId}/tickets`, {
    items: cart.lines.map((l) => ({ menu_item_id: l.menu_item_id, quantity: l.quantity, special_note: l.note || null })),
  }, cart.key);
}

// ================================================================ Thông báo món xong (bộ nhớ phiên)
export interface ReadyAlert { at: number; table_number: string; table_id: number; order_id: number; message: string }
export const useAlerts = create<{ alerts: ReadyAlert[]; unread: number; push: (a: ReadyAlert) => void; markRead: () => void }>((set) => ({
  alerts: [],
  unread: 0,
  push: (a) => set((s) => ({ alerts: [a, ...s.alerts].slice(0, 50), unread: s.unread + 1 })),
  markRead: () => set({ unread: 0 }),
}));

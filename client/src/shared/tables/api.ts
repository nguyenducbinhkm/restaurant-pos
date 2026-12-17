/** Sơ đồ bàn thời gian thực (UC-05) & thao tác xếp/ghép/chuyển/tách bàn (UC-06) — dùng chung Lễ tân, Chạy bàn, Quản lý. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect } from "react";
import { toast } from "sonner";
import { api, ApiError } from "../apiClient";
import type { DiningTableStatus } from "../labels";
import { formatDuration, formatTime, formatVndShort } from "../format";
import { wsClient } from "../wsClient";

export type Priority = "RED" | "YELLOW" | "GREEN";

export interface MapTable {
  table_id: number;
  table_number: string;
  area_id: number;
  capacity: number;
  status: DiningTableStatus;
  version: number;
  merged_group_id: string | null;
  pos_x: number | null;
  pos_y: number | null;
  order: {
    order_id: number; order_code: string; status: string; guest_count: number; opened_at: string;
    minutes_seated: number; items_total: number; pending_item_lines: number; has_deposit: boolean;
    ready_items: number; is_primary: boolean; ticket_count: number;
  } | null;
  reservation: {
    reservation_id: number; customer_name: string; party_size: number; arrival_time: string;
    in_lock_window: boolean; conflict: boolean;
  } | null;
  priority: Priority | null;
  priority_reason: string | null;
}

export interface MapArea { area_id: number; area_name: string; floor: string | null; occupied: number; total: number }

export interface TableMap {
  generated_at: string;
  shift: { shift_id: number; shift_name: string; start_time: string; end_time: string } | null;
  my_area_ids: number[] | null;
  shift_received: boolean;
  config: { lock_before_minutes: number; kds_warn_yellow_min: number; kds_warn_red_min: number; no_show_grace_min: number };
  areas: MapArea[];
  tables: MapTable[];
}

export const TABLE_MAP_KEY = ["tables", "map"] as const;

const LIVE_EVENTS = [
  "table.status_changed", "floor_map.updated", "item.ready_alert", "kds.ticket_new",
  "table.waiting_payment", "table.ready_for_release", "table.available", "table.lock_60m_alert",
];

/** Sơ đồ bàn + tự làm mới khi có sự kiện thời gian thực (≤ 3 giây — NFR-PERF-01). */
export function useTableMap() {
  const qc = useQueryClient();
  const refresh = useCallback(() => void qc.invalidateQueries({ queryKey: TABLE_MAP_KEY }), [qc]);
  useEffect(() => {
    const offs = LIVE_EVENTS.map((ev) => wsClient.on(ev, refresh));
    return () => offs.forEach((off) => off());
  }, [refresh]);
  return useQuery({
    queryKey: TABLE_MAP_KEY,
    queryFn: () => api.get<TableMap>("/tables/map"),
    refetchInterval: 60_000, // dự phòng: cập nhật số phút ngồi / ưu tiên kể cả khi không có sự kiện
  });
}

export type TableActionKind = "ASSIGN_WALKIN" | "MERGE" | "MOVE" | "SPLIT";
export interface TableActionInput {
  action: TableActionKind;
  tables: MapTable[];
  target?: MapTable;
  primary_table_id?: number;
  guest_count?: number;
  old_table_next_status?: "TRONG" | "CHO_DON";
}
export interface TableActionResult {
  action: TableActionKind;
  order_id: number | null;
  order_code: string | null;
  tables: { table_id: number; table_number: string; status: string; version: number }[];
  notice: string | null;
}

const SUCCESS: Record<TableActionKind, string> = {
  ASSIGN_WALKIN: "Đã mở bàn",
  MERGE: "Đã ghép bàn",
  MOVE: "Đã chuyển bàn — bếp và quầy bia đã được báo số bàn mới",
  SPLIT: "Đã tách bàn khỏi cụm",
};

export function useTableAction() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: TableActionInput) => {
      const all = [...v.tables, ...(v.target ? [v.target] : [])];
      return api.post<TableActionResult>("/tables/assign-or-move", {
        action: v.action,
        source_table_ids: v.tables.map((t) => t.table_id),
        target_table_id: v.target?.table_id,
        primary_table_id: v.primary_table_id,
        guest_count: v.guest_count,
        old_table_next_status: v.old_table_next_status,
        expected_versions: Object.fromEntries(all.map((t) => [t.table_id, t.version])),
      });
    },
    onSuccess: (res) => {
      const nums = res.tables.filter((t) => t.status === "CO_KHACH").map((t) => t.table_number).join(" + ");
      toast.success(`${SUCCESS[res.action]}${nums ? ` ${nums}` : ""}`);
      if (res.notice) toast.warning(res.notice, { duration: 8000 });
    },
    onError: (e) => {
      const err = e as ApiError;
      toast.error(err.message);
    },
    onSettled: () => void qc.invalidateQueries({ queryKey: TABLE_MAP_KEY }),
  });
}

/** Dòng phụ trên ô bàn theo trạng thái (Design_GiaoDien v2 — Mục 1.3). */
export function tableDetail(t: MapTable): string {
  switch (t.status) {
    case "CO_KHACH":
      return t.order ? `${t.order.guest_count}kh · ${formatDuration(t.order.minutes_seated)}` : "Có khách";
    case "CHO_THANH_TOAN":
      return t.order ? formatVndShort(t.order.items_total) : "Đã thanh toán";
    case "DA_DAT":
      return t.reservation ? `${formatTime(t.reservation.arrival_time)} · ${t.reservation.customer_name}` : "Đã đặt";
    case "CHO_DON":
      return "Cần dọn";
    default:
      return t.reservation ? `Đặt ${formatTime(t.reservation.arrival_time)}` : `${t.capacity} chỗ`;
  }
}

/** Bàn chọn được để xếp khách / làm đích chuyển: trống và chưa vào cửa sổ giữ bàn. */
export const isFree = (t: MapTable) => t.status === "TRONG" && !t.reservation?.in_lock_window;

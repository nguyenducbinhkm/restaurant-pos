/** Sự cố phục vụ (UC-11) & báo hết món (UC-12). */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { toast } from "sonner";
import { api, ApiError } from "../apiClient";
import { MENU_KEY } from "../orders/api";
import { TABLE_MAP_KEY } from "../tables/api";
import { wsClient } from "../wsClient";

export type IncidentType = "WRONG_ITEM" | "MISSING_QTY" | "DELAYED" | "POOR_QUALITY" | "OTHER";
export const INCIDENT_TYPE_LABEL: Record<IncidentType, string> = {
  WRONG_ITEM: "Sai món", MISSING_QTY: "Thiếu món", DELAYED: "Ra chậm", POOR_QUALITY: "Chất lượng kém", OTHER: "Khác",
};
export const RESOLUTION_LABEL: Record<string, string> = {
  DISCOUNT: "Giảm giá", VOID_ITEM: "Không tính tiền món", COMPLIMENTARY: "Tặng món", REMAKE_0VND: "Làm lại 0đ",
};

export interface Incident {
  incident_id: number; order_id: number; order_status: string; table_number: string; order_item_id: number | null;
  item_name: string | null; item_quantity: number | null; item_amount: number | null; order_total: number;
  incident_type: IncidentType; type_label: string; severity: "MINOR" | "SERIOUS"; status: "OPEN" | "RESOLVED";
  resolution_type: string | null; adjustment_value: number; description: string | null; reported_by: string | null;
  approved_by: string | null; remake_ticket_id: number | null; created_at: string; resolved_at: string | null;
}

const KEY = ["incidents"] as const;

export function useIncidents(status: "OPEN" | "RESOLVED") {
  const qc = useQueryClient();
  useEffect(() => wsClient.on("incident.pending_approval", () => void qc.invalidateQueries({ queryKey: KEY })), [qc]);
  return useQuery({ queryKey: [...KEY, status], queryFn: () => api.get<Incident[]>("/incidents", { status }), refetchInterval: 60_000 });
}

export function useReportIncident() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { order_id: number; order_item_id?: number | null; incident_type: IncidentType; severity: "MINOR" | "SERIOUS"; description?: string }) =>
      api.post<Incident>("/incidents", v),
    onSuccess: (r) => toast.success(r.severity === "MINOR" ? `Đã gửi bếp làm lại ${r.item_name ?? "món"} (ưu tiên)` : "Đã báo Quản lý — chờ duyệt"),
    onError: (e) => toast.error((e as ApiError).message),
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: ["orders"] });
      void qc.invalidateQueries({ queryKey: TABLE_MAP_KEY });
    },
  });
}

export function useDecideIncident() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { id: number; decision: "APPROVE" | "REJECT"; resolution_type?: string; discount_percent?: number; note?: string }) =>
      api.patch<Incident>(`/incidents/${v.id}/approve`, { decision: v.decision, resolution_type: v.resolution_type, discount_percent: v.discount_percent, note: v.note || null }),
    onSuccess: (r) => toast.success(r.resolution_type ? `Đã duyệt: ${RESOLUTION_LABEL[r.resolution_type]} bàn ${r.table_number}` : `Đã từ chối sự cố bàn ${r.table_number}`),
    onError: (e) => toast.error((e as ApiError).message),
    onSettled: () => void qc.invalidateQueries({ queryKey: KEY }),
  });
}

export function useSetAvailability() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { id: number; name: string; status: "OUT_OF_STOCK" | "AVAILABLE" }) =>
      api.patch(`/menu-items/${v.id}/availability`, { availability_status: v.status }),
    onSuccess: (_, v) => toast.success(v.status === "OUT_OF_STOCK" ? `Đã báo hết ${v.name} — các máy gọi món đã khóa` : `Đã mở bán lại ${v.name}`),
    onError: (e) => toast.error((e as ApiError).message),
    onSettled: () => {
      void qc.invalidateQueries({ queryKey: MENU_KEY });
      void qc.invalidateQueries({ queryKey: ["kds"] });
    },
  });
}

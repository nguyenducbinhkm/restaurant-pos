/** API & hook dữ liệu cho Web quản trị (PKG-5: UC-17, UC-18, UC-19). */
import { useMutation, useQuery, useQueryClient, type QueryKey } from "@tanstack/react-query";
import { useCallback } from "react";
import { toast } from "sonner";
import { api, ApiError } from "@/shared/apiClient";
import type { RoleId, StationId } from "@/shared/labels";
import { useWsEvent } from "@/shared/useRealtime";

// ------------------------------------------------------------------ Kiểu dữ liệu
export interface Category { category_id: number; category_name: string; display_order: number; is_active: boolean; active_item_count: number }
export interface MenuItem {
  menu_item_id: number; item_code: string; name: string; category_id: number; category_name: string;
  station_id: StationId; current_price: number; unit: string; prep_time_minutes: number; is_special: boolean;
  is_sealed_packaged: boolean; is_quick_pick: boolean; availability_status: "AVAILABLE" | "OUT_OF_STOCK";
  is_active: boolean; image_url: string | null;
}
export type MenuItemInput = Omit<MenuItem, "menu_item_id" | "category_name" | "availability_status" | "is_active">;
export interface Promotion {
  promotion_id: number; promo_code: string; name: string; discount_type: "PERCENT" | "AMOUNT"; discount_value: number;
  valid_from: string; valid_to: string; is_active: boolean; is_running: boolean;
}
export interface TableRow { table_id: number; table_number: string; area_id: number; capacity: number; status: string; pos_x: number | null; pos_y: number | null; is_active: boolean; version: number }
export interface AreaRow { area_id: number; area_name: string; floor: string | null; display_order: number; is_active: boolean; tables: TableRow[] }
export interface Shift { shift_id: number; shift_date: string; shift_name: string; start_time: string; end_time: string; status: string }
export interface Assignment { assignment_id: number; employee_id: number; full_name: string; area_id: number; area_name: string; handover_status: string; notification_routing_active: boolean }
export interface ShiftAssignments { shift: Shift; assignments: Assignment[]; unassigned_areas: string[]; waiters: { employee_id: number; full_name: string }[] }
export interface SystemConfig { vat_rate: number; lock_before_minutes: number; no_show_grace_min: number; kds_warn_yellow_min: number; kds_warn_red_min: number; updated_at: string | null }
export interface Employee { employee_id: number; username: string; full_name: string; phone: string | null; role_id: RoleId; role_name: string; status: "ACTIVE" | "LOCKED" | "INACTIVE"; last_login_at: string | null; created_at: string | null }
export interface Role { role_id: RoleId; role_name: string; default_screen: string }

const A = "/admin";

// ------------------------------------------------------------------ Khóa truy vấn
export const qk = {
  categories: ["admin", "categories"] as const,
  menu: (f: Record<string, unknown> = {}) => ["admin", "menu", f] as const,
  promotions: ["admin", "promotions"] as const,
  floor: ["admin", "floor"] as const,
  shifts: (date: string) => ["admin", "shifts", date] as const,
  assignments: (shiftId: number) => ["admin", "assignments", shiftId] as const,
  config: ["admin", "config"] as const,
  employees: (f: Record<string, unknown> = {}) => ["admin", "employees", f] as const,
  roles: ["admin", "roles"] as const,
};

// ------------------------------------------------------------------ Truy vấn
export const useCategories = () => useQuery({ queryKey: qk.categories, queryFn: () => api.get<Category[]>(`${A}/menu-categories`) });
export const useMenuItems = (f: { q?: string; category_id?: number; station_id?: string; status?: string }) =>
  useQuery({ queryKey: qk.menu(f), queryFn: () => api.get<MenuItem[]>(`${A}/menu-items`, f) });
export const usePromotions = () => useQuery({ queryKey: qk.promotions, queryFn: () => api.get<Promotion[]>(`${A}/promotions`) });
export const useFloor = () =>
  useQuery({ queryKey: qk.floor, queryFn: () => api.get<AreaRow[]>(`${A}/floor-map`, { include_inactive: true }) });
export const useShifts = (date: string) => useQuery({ queryKey: qk.shifts(date), queryFn: () => api.get<Shift[]>(`${A}/shifts`, { date }) });
export const useAssignments = (shiftId: number | null) =>
  useQuery({
    queryKey: qk.assignments(shiftId ?? 0),
    queryFn: () => api.get<ShiftAssignments>(`${A}/shift-assignments`, { shift_id: shiftId }),
    enabled: Boolean(shiftId),
  });
export const useConfig = () => useQuery({ queryKey: qk.config, queryFn: () => api.get<SystemConfig>(`${A}/system-configs`) });
export const useEmployees = (f: { q?: string; role_id?: string; status?: string }) =>
  useQuery({ queryKey: qk.employees(f), queryFn: () => api.get<Employee[]>(`${A}/employees`, f) });
export const useRoles = () => useQuery({ queryKey: qk.roles, queryFn: () => api.get<Role[]>(`${A}/roles`), staleTime: Infinity });

/** Làm mới dữ liệu khi thiết bị khác thay đổi (sự kiện WebSocket). */
export function useInvalidateOn(event: string, keys: QueryKey[]) {
  const qc = useQueryClient();
  const handler = useCallback(() => keys.forEach((k) => void qc.invalidateQueries({ queryKey: k })),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [qc, JSON.stringify(keys)]);
  useWsEvent(event, handler);
}

// ------------------------------------------------------------------ Ghi (mutation) — tự báo lỗi tiếng Việt & làm mới
export function useAdminMutation<TVars, TRes = unknown>(
  fn: (v: TVars) => Promise<TRes>,
  opts: { invalidate: QueryKey[]; success?: string | ((r: TRes) => string) },
) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: (res) => {
      opts.invalidate.forEach((k) => void qc.invalidateQueries({ queryKey: k }));
      const msg = typeof opts.success === "function" ? opts.success(res) : opts.success;
      if (msg) toast.success(msg);
    },
    onError: (e) => toast.error((e as ApiError).message),
  });
}

export const adminApi = {
  saveCategory: (v: { id?: number; category_name: string; display_order: number; is_active: boolean }) =>
    v.id ? api.put<Category>(`${A}/menu-categories/${v.id}`, v) : api.post<Category>(`${A}/menu-categories`, v),
  createItem: (v: MenuItemInput) => api.post<MenuItem>(`${A}/menu-items`, v),
  updateItem: ({ id, ...v }: Partial<MenuItemInput> & { id: number; is_active?: boolean }) => api.patch<MenuItem>(`${A}/menu-items/${id}`, v),
  disableItem: (id: number) => api.del<{ menu_item_id: number; action: "SOFT_DISABLED" | "DELETED" }>(`${A}/menu-items/${id}`),
  createPromotion: (v: Omit<Promotion, "promotion_id" | "is_running">) => api.post<Promotion>(`${A}/promotions`, v),
  updatePromotion: ({ id, ...v }: Partial<Promotion> & { id: number }) => api.patch<Promotion>(`${A}/promotions/${id}`, v),
  createArea: (v: { area_name: string; floor?: string | null; display_order: number }) => api.post<AreaRow>(`${A}/areas`, v),
  updateArea: ({ id, ...v }: { id: number; area_name?: string; floor?: string | null; is_active?: boolean }) => api.patch<AreaRow>(`${A}/areas/${id}`, v),
  createTable: (v: { table_number: string; area_id: number; capacity: number; pos_x?: number | null; pos_y?: number | null }) =>
    api.post<TableRow>(`${A}/tables`, v),
  updateTable: ({ id, ...v }: { id: number; table_number?: string; area_id?: number; capacity?: number; is_active?: boolean }) =>
    api.patch<TableRow>(`${A}/tables/${id}`, v),
  saveLayout: (positions: { table_id: number; pos_x: number | null; pos_y: number | null }[]) =>
    api.put<{ updated: number }>(`${A}/floor-layout`, { positions }),
  createShift: (v: { shift_date: string; shift_name: string; start: string; end: string }) => api.post<Shift>(`${A}/shifts`, v),
  saveAssignments: (v: { shift_id: number; assignments: { employee_id: number; area_id: number }[] }) =>
    api.put<ShiftAssignments>(`${A}/shift-assignments`, v),
  updateConfig: (v: Partial<SystemConfig>) => api.patch<SystemConfig>(`${A}/system-configs`, v),
  createEmployee: (v: { username: string; full_name: string; phone?: string | null; role_id: RoleId; password: string }) =>
    api.post<Employee>(`${A}/employees`, v),
  updateEmployee: ({ id, ...v }: { id: number; full_name?: string; phone?: string | null; role_id?: RoleId; reason?: string }) =>
    api.patch<Employee>(`${A}/employees/${id}`, v),
  setEmployeeStatus: ({ id, ...v }: { id: number; status: "ACTIVE" | "LOCKED"; reason: string }) =>
    api.patch<Employee>(`${A}/employees/${id}/status`, v),
  resetPassword: ({ id, ...v }: { id: number; new_password: string; reason?: string }) =>
    api.post<Employee>(`${A}/employees/${id}/reset-password`, v),
};

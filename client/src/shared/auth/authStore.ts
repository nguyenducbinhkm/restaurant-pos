/** Trạng thái đăng nhập (Zustand) — lưu token trên máy để tải lại trang không phải đăng nhập lại. */
import { create } from "zustand";
import type { RoleId } from "../labels";
import { safeGet, safeSet } from "./deviceId";

export interface SessionEmployee {
  employee_id: number;
  full_name: string;
  role_id: RoleId;
  default_screen: string;
}

interface AuthState {
  token: string | null;
  employee: SessionEmployee | null;
  /** Lý do đăng xuất gần nhất (hiện trên màn hình đăng nhập). */
  logoutReason: string | null;
  setSession: (token: string, employee: SessionEmployee) => void;
  clear: (reason?: string | null) => void;
}

const KEY = "rtsms.session";

function load(): Pick<AuthState, "token" | "employee"> {
  try {
    const raw = safeGet(KEY);
    if (raw) return JSON.parse(raw);
  } catch {
    /* dữ liệu hỏng ⇒ bỏ qua */
  }
  return { token: null, employee: null };
}

export const useAuth = create<AuthState>((set) => ({
  ...load(),
  logoutReason: null,
  setSession: (token, employee) => {
    safeSet(KEY, JSON.stringify({ token, employee }));
    set({ token, employee, logoutReason: null });
  },
  clear: (reason = null) => {
    try {
      localStorage.removeItem(KEY);
    } catch {
      /* bỏ qua */
    }
    set({ token: null, employee: null, logoutReason: reason });
  },
}));

/** Vai trò tự khóa màn hình sau 30 phút không thao tác (NFR-CONS-01). */
export const IDLE_LOCK_ROLES: RoleId[] = ["RECEPTIONIST", "CASHIER", "MANAGER"];
export const IDLE_LOCK_MS = 30 * 60 * 1000;

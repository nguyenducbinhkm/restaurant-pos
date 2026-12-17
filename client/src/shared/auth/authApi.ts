/** API phiên đăng nhập (UC-01): /auth/login, /auth/logout, /auth/me. */
import { api } from "../apiClient";
import { wsClient } from "../wsClient";
import { useAuth, type SessionEmployee } from "./authStore";
import { getDeviceId } from "./deviceId";

export interface LoginResult {
  access_token: string;
  token_type: string;
  expires_in: number;
  employee: SessionEmployee;
}

export interface MeResult {
  employee: SessionEmployee;
  username: string;
  session_id: number;
  device_id: string;
  current_shift: { shift_id: number; shift_name: string; start_time: string; end_time: string; status: string } | null;
  assignments: { assignment_id: number; area_id: number; area_name: string; handover_status: string; notification_routing_active: boolean }[];
}

export async function login(username: string, password: string): Promise<SessionEmployee> {
  const res = await api.post<LoginResult>("/auth/login", { username, password, device_id: getDeviceId() });
  useAuth.getState().setSession(res.access_token, res.employee);
  return res.employee;
}

/** Đăng xuất: báo server đóng phiên (nếu còn mạng) rồi xóa phiên trên máy. */
export async function logout(reason: string | null = null): Promise<void> {
  try {
    if (useAuth.getState().token) await api.post("/auth/logout");
  } catch {
    /* mất mạng / phiên đã hết: vẫn xóa phiên cục bộ */
  } finally {
    wsClient.disconnect();
    useAuth.getState().clear(reason);
  }
}

export const fetchMe = () => api.get<MeResult>("/auth/me");

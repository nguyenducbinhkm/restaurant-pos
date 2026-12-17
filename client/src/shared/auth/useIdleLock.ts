import { useEffect } from "react";
import { IDLE_LOCK_MS, IDLE_LOCK_ROLES, useAuth } from "./authStore";
import { logout } from "./authApi";

const EVENTS = ["pointerdown", "keydown", "wheel", "touchstart"] as const;

/** Tự khóa màn hình POS/Web sau 30 phút không thao tác (Lễ tân, Thu ngân, Quản lý — NFR-CONS-01). */
export function useIdleLock(): void {
  const role = useAuth((s) => s.employee?.role_id);
  useEffect(() => {
    if (!role || !IDLE_LOCK_ROLES.includes(role)) return;
    let timer: ReturnType<typeof setTimeout>;
    const reset = () => {
      clearTimeout(timer);
      timer = setTimeout(
        () => void logout("Màn hình đã tự khóa sau 30 phút không thao tác. Vui lòng đăng nhập lại."),
        IDLE_LOCK_MS,
      );
    };
    reset();
    EVENTS.forEach((e) => window.addEventListener(e, reset, { passive: true }));
    return () => {
      clearTimeout(timer);
      EVENTS.forEach((e) => window.removeEventListener(e, reset));
    };
  }, [role]);
}

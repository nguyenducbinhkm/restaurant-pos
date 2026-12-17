import { useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { useAuth } from "./auth/authStore";
import { wsClient } from "./wsClient";

/**
 * Mở kênh WebSocket khi đã đăng nhập; khi nối lại sau mất mạng ⇒ làm mới mọi dữ liệu đang hiển thị
 * (đồng bộ bù — Design_API Mục 3.1). Mỗi màn hình tự đăng ký sự kiện cần nghe bằng `useWsEvent`.
 */
export function useRealtime(options: { station?: string } = {}): void {
  const token = useAuth((s) => s.token);
  const qc = useQueryClient();
  useEffect(() => {
    if (!token) return;
    wsClient.connect({ station: options.station });
    const off = wsClient.onReconnect(() => void qc.invalidateQueries());
    return () => {
      off();
      wsClient.disconnect();
    };
  }, [token, options.station, qc]);
}

/** Nghe 1 sự kiện WebSocket trong vòng đời component. */
export function useWsEvent(event: string, handler: (payload: Record<string, unknown>) => void): void {
  useEffect(() => wsClient.on(event, handler), [event, handler]);
}

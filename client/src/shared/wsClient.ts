/**
 * wsClient — kênh thời gian thực tới `/ws/v1/connect` (Design_API_WebSocket Mục 3.1).
 *  - Tự kết nối lại theo 1s → 2s → 4s → 5s (tối đa), gọi đồng bộ bù khi nối lại.
 *  - Gửi ping mỗi 15s; quá 5s không có pong ⇒ coi như mất kết nối và nối lại.
 *  - Trạng thái kết nối (online / connecting / offline) để hiển thị ConnectionDot (≤ 3 giây).
 *  - Nhận `session.revoked` ⇒ đăng xuất ngay.
 */
import ReconnectingWebSocket from "reconnecting-websocket";
import { create } from "zustand";
import { useAuth } from "./auth/authStore";
import { getDeviceId } from "./auth/deviceId";

export type ConnectionStatus = "online" | "connecting" | "offline";
export interface WsMessage<P = Record<string, unknown>> {
  event: string;
  payload: P;
}
type Handler = (payload: Record<string, unknown>, event: string) => void;

export const useConnection = create<{ status: ConnectionStatus; browserOnline: boolean }>(() => ({
  status: "offline",
  browserOnline: typeof navigator === "undefined" ? true : navigator.onLine,
}));

const PING_MS = 15_000;
const PONG_TIMEOUT_MS = 5_000;

class WsClient {
  private socket: ReconnectingWebSocket | null = null;
  private handlers = new Map<string, Set<Handler>>();
  private reconnectHandlers = new Set<() => void>();
  private pingTimer: ReturnType<typeof setInterval> | undefined;
  private pongTimer: ReturnType<typeof setTimeout> | undefined;
  private everConnected = false;
  private station: string | null = null;

  connect(options: { station?: string } = {}): void {
    this.station = options.station ?? null;
    if (this.socket) this.disconnect();
    useConnection.setState({ status: "connecting" });
    const urlProvider = () => {
      const token = useAuth.getState().token ?? "";
      const proto = location.protocol === "https:" ? "wss" : "ws";
      const q = new URLSearchParams({ token, device_id: getDeviceId() });
      if (this.station) q.set("station", this.station);
      return `${proto}://${location.host}/ws/v1/connect?${q}`;
    };
    const ws = new ReconnectingWebSocket(urlProvider, [], {
      minReconnectionDelay: 1000,
      maxReconnectionDelay: 5000,
      reconnectionDelayGrowFactor: 2,
      connectionTimeout: 4000,
    });
    ws.addEventListener("open", () => {
      useConnection.setState({ status: "online" });
      if (this.everConnected) this.reconnectHandlers.forEach((fn) => fn());
      this.everConnected = true;
      this.startPing();
    });
    ws.addEventListener("close", (ev) => {
      useConnection.setState({ status: "offline" });
      this.stopPing();
      if (ev.code === 4401) {
        // Token sai / phiên bị thu hồi: dừng nối lại và đăng xuất
        this.disconnect();
        useAuth.getState().clear("Phiên đăng nhập đã kết thúc. Vui lòng đăng nhập lại.");
      }
    });
    ws.addEventListener("message", (ev) => this.onMessage(ev.data));
    this.socket = ws;
  }

  disconnect(): void {
    this.stopPing();
    this.socket?.close();
    this.socket = null;
    this.everConnected = false;
    useConnection.setState({ status: "offline" });
  }

  /** Đăng ký nghe 1 sự kiện (vd "table.status_changed"); trả về hàm hủy đăng ký. "*" = mọi sự kiện. */
  on(event: string, handler: Handler): () => void {
    if (!this.handlers.has(event)) this.handlers.set(event, new Set());
    this.handlers.get(event)!.add(handler);
    return () => this.handlers.get(event)?.delete(handler);
  }

  /** Gọi lại khi kết nối được khôi phục (đồng bộ bù dữ liệu). */
  onReconnect(handler: () => void): () => void {
    this.reconnectHandlers.add(handler);
    return () => this.reconnectHandlers.delete(handler);
  }

  private onMessage(raw: unknown): void {
    let msg: WsMessage;
    try {
      msg = JSON.parse(String(raw));
    } catch {
      return;
    }
    if (msg.event === "pong") {
      clearTimeout(this.pongTimer);
      return;
    }
    if (msg.event === "session.revoked") {
      this.disconnect();
      useAuth.getState().clear("Tài khoản đã bị khóa hoặc đổi quyền. Vui lòng đăng nhập lại.");
    }
    this.handlers.get(msg.event)?.forEach((h) => h(msg.payload ?? {}, msg.event));
    this.handlers.get("*")?.forEach((h) => h(msg.payload ?? {}, msg.event));
  }

  private startPing(): void {
    this.stopPing();
    this.pingTimer = setInterval(() => {
      if (this.socket?.readyState !== WebSocket.OPEN) return;
      this.socket.send(JSON.stringify({ event: "ping" }));
      this.pongTimer = setTimeout(() => {
        useConnection.setState({ status: "offline" });
        this.socket?.reconnect();
      }, PONG_TIMEOUT_MS);
    }, PING_MS);
  }

  private stopPing(): void {
    clearInterval(this.pingTimer);
    clearTimeout(this.pongTimer);
  }
}

export const wsClient = new WsClient();

// Trình duyệt báo mất mạng (Wi-Fi rớt) ⇒ đổi chỉ báo ngay, không chờ ping
if (typeof window !== "undefined") {
  window.addEventListener("offline", () => useConnection.setState({ browserOnline: false, status: "offline" }));
  window.addEventListener("online", () => useConnection.setState({ browserOnline: true }));
}

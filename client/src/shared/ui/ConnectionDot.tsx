import { useConnection } from "../wsClient";
import { cn } from "./cn";

const STYLE = {
  online: { dot: "bg-success", label: "Đã kết nối" },
  connecting: { dot: "bg-warning animate-pulse", label: "Đang kết nối lại…" },
  offline: { dot: "bg-danger", label: "Mất kết nối" },
} as const;

/** Chấm trạng thái kết nối thời gian thực (NFR-USAB-02, NFR-REL-04). */
export function ConnectionDot({ showLabel = false, className }: { showLabel?: boolean; className?: string }) {
  const status = useConnection((s) => (s.browserOnline ? s.status : "offline"));
  const st = STYLE[status];
  return (
    <span className={cn("inline-flex items-center gap-1.5 text-sm text-muted", className)} title={st.label}>
      <span className={cn("size-2.5 rounded-full", st.dot)} aria-hidden />
      {showLabel ? <span>{st.label}</span> : <span className="sr-only">{st.label}</span>}
    </span>
  );
}

/** Băng cảnh báo khi mất kết nối — hiện trong ≤ 3 giây sau khi rớt mạng. */
export function OfflineBanner({ message = "Mất kết nối — đang thử kết nối lại. Dữ liệu đang nhập vẫn được giữ." }) {
  const status = useConnection((s) => (s.browserOnline ? s.status : "offline"));
  if (status === "online") return null;
  return (
    <div role="status" className="bg-amber-100 px-4 py-2 text-center text-sm font-medium text-amber-900">
      {message}
    </div>
  );
}

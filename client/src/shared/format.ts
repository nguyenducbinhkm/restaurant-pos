/** Định dạng hiển thị chuẩn Việt Nam (tiền VND, giờ UTC+7). */

const VN_TZ = "Asia/Ho_Chi_Minh";

/** 1649470 → "1.649.470 ₫" (số nguyên, không phần thập phân). */
export function formatVnd(amount: number | string | null | undefined, withSymbol = true): string {
  const n = Math.round(Number(amount ?? 0));
  const s = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 0 }).format(n);
  return withSymbol ? `${s} ₫` : s;
}

/** Rút gọn cho ô bàn: 1649470 → "1,65tr"; 245000 → "245k". */
export function formatVndShort(amount: number | null | undefined): string {
  const n = Number(amount ?? 0);
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(2).replace(/\.?0+$/, "").replace(".", ",")}tr`;
  if (n >= 1_000) return `${Math.round(n / 1_000)}k`;
  return String(n);
}

/** "2026-12-16T19:00:00+07:00" → "19:00". */
export function formatTime(iso: string | null | undefined): string {
  if (!iso) return "";
  return new Intl.DateTimeFormat("vi-VN", { hour: "2-digit", minute: "2-digit", hour12: false, timeZone: VN_TZ }).format(
    new Date(iso),
  );
}

/** "2026-12-16T19:00:00+07:00" → "16/12/2026 19:00". */
export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "";
  return new Intl.DateTimeFormat("vi-VN", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
    timeZone: VN_TZ,
  }).format(new Date(iso));
}

/** Số phút đã trôi qua kể từ mốc ISO (đồng hồ KDS, thời gian bàn ngồi). */
export function minutesSince(iso: string | null | undefined, now: Date = new Date()): number {
  if (!iso) return 0;
  return Math.max(0, Math.floor((now.getTime() - new Date(iso).getTime()) / 60_000));
}

/** 75 phút → "1g15"; 9 → "9p". */
export function formatDuration(minutes: number): string {
  if (minutes < 60) return `${minutes}p`;
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return m ? `${h}g${String(m).padStart(2, "0")}` : `${h}g`;
}

/** Bỏ dấu tiếng Việt để tìm kiếm không dấu ("dau phu" khớp "Đậu phụ"). */
export function normalizeVi(text: string): string {
  return text
    .replace(/đ/g, "d")
    .replace(/Đ/g, "D")
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase()
    .trim();
}

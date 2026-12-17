/**
 * S04c — Màn hình phụ hướng về khách. Không cần đăng nhập: chỉ nhận dữ liệu từ cửa sổ POS Thu ngân
 * trên cùng máy qua BroadcastChannel (không có nút bấm): danh sách món, tổng tiền, mã QR 320px, lời cảm ơn.
 */
import { CheckCircle2 } from "lucide-react";
import { QRCodeSVG } from "qrcode.react";
import { useEffect, useState } from "react";
import { formatVnd } from "@/shared/format";
import { MoneyText } from "@/shared/ui/MoneyText";

export const CUSTOMER_CHANNEL = "rtsms-customer-display";

export interface DisplayState {
  title?: string;
  amountDue?: number;
  lines?: { name: string; qty: number; total: number }[];
  qrPayload?: string;
  paid?: boolean;
}

export function CustomerDisplayPage() {
  const [state, setState] = useState<DisplayState>({});
  useEffect(() => {
    if (typeof BroadcastChannel === "undefined") return;
    const ch = new BroadcastChannel(CUSTOMER_CHANNEL);
    ch.onmessage = (e) => setState(e.data as DisplayState);
    return () => ch.close();
  }, []);

  if (state.paid) {
    return (
      <main className="flex min-h-full flex-col items-center justify-center gap-6 bg-emerald-50 p-10 text-center">
        <CheckCircle2 className="size-24 text-success" aria-hidden />
        <p className="text-5xl font-bold">Cảm ơn quý khách!</p>
        <p className="text-2xl text-muted">Hẹn gặp lại{state.title ? ` · ${state.title}` : ""}</p>
      </main>
    );
  }
  if (state.amountDue === undefined) {
    return (
      <main className="flex min-h-full flex-col items-center justify-center gap-6 bg-brand-tint p-10 text-center">
        <img src="/brand/logo.png" alt="Nhà hàng Bia Hải Hưng" className="size-72 object-contain" />
        <p className="text-4xl font-bold">Chào mừng quý khách!</p>
      </main>
    );
  }
  return (
    <main className="grid min-h-full grid-cols-1 gap-8 bg-page p-8 md:grid-cols-2">
      <section className="flex min-h-0 flex-col rounded-2xl bg-surface p-6">
        <h1 className="mb-4 text-2xl font-bold">{state.title}</h1>
        <ul className="flex-1 space-y-2 overflow-y-auto text-xl">
          {(state.lines ?? []).map((l, i) => (
            <li key={i} className="flex justify-between gap-4 border-b border-line pb-2">
              <span>{l.qty} × {l.name}</span><span className="tabular">{formatVnd(l.total, false)}</span>
            </li>
          ))}
        </ul>
      </section>
      <section className="flex flex-col items-center justify-center gap-6 text-center">
        <p className="text-2xl">Số tiền cần thanh toán</p>
        <MoneyText value={state.amountDue} className="text-6xl font-extrabold text-brand-hover" />
        {state.qrPayload && (
          <div className="rounded-2xl bg-white p-4 shadow">
            <QRCodeSVG value={state.qrPayload} size={320} level="M" aria-label="Mã VietQR" />
            <p className="mt-2 text-lg text-muted">Quét bằng app ngân hàng để thanh toán</p>
          </div>
        )}
      </section>
    </main>
  );
}

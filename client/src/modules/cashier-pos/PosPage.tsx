/** S04a — Thanh toán (UC-14, UC-15): hàng đợi · hóa đơn theo giá đã chốt · chọn cách trả rồi thu. */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Banknote, CheckCircle2, Combine, CreditCard, Printer, QrCode, RefreshCw, ShieldCheck, Split, TicketPercent, Undo2 } from "lucide-react";
import { QRCodeSVG } from "qrcode.react";
import { useCallback, useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { api, ApiError } from "@/shared/apiClient";
import { invoiceKey, QUEUE_KEY, useCashierQueue, useInvoice, type InvoiceDetail, type PayResult, type QueueRow } from "@/shared/billing/api";
import { formatDuration, formatTime, formatVnd, minutesSince } from "@/shared/format";
import { Button } from "@/shared/ui/button";
import { cn } from "@/shared/ui/cn";
import { Dialog, DialogContent } from "@/shared/ui/dialog";
import { Select } from "@/shared/ui/form";
import { Input } from "@/shared/ui/input";
import { MoneyText } from "@/shared/ui/MoneyText";
import { NumericKeypad, suggestCashAmounts } from "@/shared/ui/NumericKeypad";
import { wsClient } from "@/shared/wsClient";
import { CUSTOMER_CHANNEL, type DisplayState } from "../customer-display/CustomerDisplayPage";
import { MergeDialog, SplitDialog } from "./MergeSplitDialog";

type Method = "CASH" | "VIETQR" | "CARD";

/** Gửi trạng thái sang màn hình hướng về khách (S04c) trên cùng máy. */
function useCustomerDisplay() {
  const ch = useRef<BroadcastChannel | null>(null);
  useEffect(() => {
    if (typeof BroadcastChannel === "undefined") return;
    const c = new BroadcastChannel(CUSTOMER_CHANNEL);
    ch.current = c;
    return () => { c.close(); if (ch.current === c) ch.current = null; };
  }, []);
  return useCallback((s: DisplayState) => { try { ch.current?.postMessage(s); } catch { /* cửa sổ khách đã đóng */ } }, []);
}

export function CashierPosPage() {
  const queue = useCashierQueue();
  const [selected, setSelected] = useState<number | null>(null);
  const qc = useQueryClient();
  const show = useCustomerDisplay();

  // Bàn mới chờ thanh toán ⇒ chuông nhẹ + tự chọn nếu đang rảnh
  useEffect(() => wsClient.on("table.waiting_payment", (p) => {
    toast.info(`Bàn ${p.table_number} yêu cầu thanh toán`);
    setSelected((cur) => cur ?? Number(p.order_id));
  }), []);
  useEffect(() => wsClient.on("table.lost_item", (p) => {
    toast.warning(`Bàn ${p.table_number}: khách để quên ${p.note || "đồ"} — giữ hộ khách`, { duration: 15000 });
  }), []);
  useEffect(() => { if (!selected) show({}); }, [selected]); // eslint-disable-line react-hooks/exhaustive-deps

  const d = queue.data;
  return (
    <div className="grid h-[calc(100dvh-4rem)] grid-cols-1 gap-0 lg:grid-cols-[18rem_1fr_24rem]">
      <aside className="overflow-y-auto border-r border-line bg-surface p-3" aria-label="Hàng đợi">
        <QueueSection title="Chờ thanh toán" rows={d?.waiting ?? []} selected={selected} onSelect={setSelected} highlight />
        <QueueSection title="Đang ăn" rows={d?.dining ?? []} selected={selected} onSelect={setSelected} />
        <QueueSection title="Đã trả hôm nay" rows={d?.paid ?? []} selected={selected} onSelect={setSelected} muted />
      </aside>
      {selected ? (
        <InvoicePane key={selected} orderId={selected} show={show} candidates={[...(d?.waiting ?? []), ...(d?.dining ?? [])]}
          onDone={() => { void qc.invalidateQueries({ queryKey: QUEUE_KEY }); }} onClose={() => setSelected(null)} />
      ) : (
        <section className="col-span-2 flex items-center justify-center p-10 text-center text-muted">
          {queue.isLoading ? "Đang tải…" : "Chọn 1 bàn bên trái để tính tiền."}
        </section>
      )}
    </div>
  );
}

function QueueSection({ title, rows, selected, onSelect, highlight, muted }: {
  title: string; rows: QueueRow[]; selected: number | null; onSelect: (id: number) => void; highlight?: boolean; muted?: boolean;
}) {
  return (
    <section className="mb-4">
      <h2 className="mb-1 flex justify-between text-xs font-bold uppercase tracking-wide text-muted">
        <span>{title}</span><span>{rows.length}</span>
      </h2>
      {rows.length === 0 && <p className="px-2 py-1 text-sm text-muted">—</p>}
      <ul className="space-y-1">
        {rows.map((r) => (
          <li key={r.order_id}>
            <button type="button" onClick={() => onSelect(r.order_id)}
              className={cn("flex w-full items-center gap-2 rounded-lg border px-3 py-2 text-left",
                selected === r.order_id ? "border-brand bg-brand-tint" : highlight ? "border-amber-300 bg-amber-50" : "border-transparent hover:bg-page",
                muted && "opacity-70")}>
              <span className="min-w-0 flex-1">
                <span className="block truncate font-bold">{r.table_number}</span>
                <span className="text-xs text-muted">
                  {r.status === "PAID" ? `Trả lúc ${formatTime(r.paid_at)}` : r.waiting_since ? `Chờ ${formatDuration(minutesSince(r.waiting_since))}` : `${r.guest_count} khách · ${formatDuration(minutesSince(r.opened_at))}`}
                </span>
              </span>
              <MoneyText value={r.items_total} className="text-sm font-semibold" />
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

function InvoicePane({ orderId, show, onDone, onClose, candidates }: {
  orderId: number; show: (s: DisplayState) => void; onDone: () => void; onClose: () => void; candidates: QueueRow[];
}) {
  const qc = useQueryClient();
  const [dlg, setDlg] = useState<null | "merge" | "split">(null);
  const inv = useInvoice(orderId);
  const d = inv.data;
  const refresh = () => void qc.invalidateQueries({ queryKey: invoiceKey(orderId) });
  const setInvoice = (v: InvoiceDetail) => qc.setQueryData(invoiceKey(orderId), v);

  // Ngân hàng báo đã nhận tiền / bàn gọi thêm ⇒ tải lại hóa đơn
  useEffect(() => {
    const offs = [
      wsClient.on("payment.vietqr_confirmed", (p) => { if (Number(p.invoice_id) === d?.invoice_id) { refresh(); onDone(); } }),
      wsClient.on("kds.ticket_new", refresh),
      wsClient.on("table.status_changed", (p) => { if (p.order_changed && d?.status === "PROFORMA") refresh(); }),
    ];
    return () => offs.forEach((o) => o());
  }, [d?.invoice_id]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!d) return;
    if (d.status === "PAID") show({ paid: true, title: d.table_number });
    else show({ title: `Bàn ${d.table_number}`, amountDue: d.amount_due, lines: d.lines.map((l) => ({ name: l.item_name, qty: l.quantity, total: l.line_total })),
      qrPayload: d.pending_payment?.method === "VIETQR" ? d.pending_payment.qr_payload : undefined });
  }, [d]); // eslint-disable-line react-hooks/exhaustive-deps

  const viewInvoice = async (id: number) => {
    try { setInvoice(await api.get<InvoiceDetail>(`/invoices/${id}`)); } catch (e) { toast.error((e as ApiError).message); }
  };
  const undo = async () => {
    try {
      setInvoice(await api.post<InvoiceDetail>("/invoices/merge-or-split", { mode: "UNDO", invoice_id: d!.invoice_id }));
      toast.success("Đã hoàn tác"); onDone();
    } catch (e) { toast.error((e as ApiError).message); }
  };
  const print = async () => {
    try {
      const r = await api.post<{ document: string }>(`/invoices/${d!.invoice_id}/print`);
      toast.success(r.document === "BM-05" ? "Đã in lại hóa đơn" : "Đã in phiếu tạm tính");
    } catch (e) {
      toast.error((e as ApiError).message);
    } finally { refresh(); }
  };

  if (!d) return <section className="col-span-2 p-10 text-center text-muted">{inv.isError ? (inv.error as ApiError).message : "Đang mở hóa đơn…"}</section>;
  return (
    <>
      <section className="flex min-h-0 flex-col border-r border-line">
        <header className="flex flex-wrap items-center gap-2 border-b border-line bg-surface px-4 py-3">
          <div className="mr-auto">
            <h1 className="text-xl font-bold">{d.table_number} <span className="text-base font-normal text-muted">· {d.guest_count} khách</span></h1>
            <p className="text-xs text-muted">{d.invoice_number}{d.status === "PAID" ? " · Đã thanh toán" : d.order_status === "OPEN" ? " · Khách đang ăn" : ""}</p>
          </div>
          {d.status === "PROFORMA" && <PromotionPicker inv={d} onChange={setInvoice} />}
          {d.status === "PROFORMA" && d.invoice_type !== "SPLIT_CHILD" && !d.pending_payment && (
            <>
              <Button variant="secondary" onClick={() => setDlg("merge")}><Combine /> Gộp bàn</Button>
              {d.invoice_type === "SINGLE" && d.lines.length > 0 && <Button variant="secondary" onClick={() => setDlg("split")}><Split /> Tách HĐ</Button>}
            </>
          )}
          {(d.invoice_type === "MERGED" || d.invoice_type === "SPLIT_CHILD") && d.status === "PROFORMA" && !d.siblings.some((x) => x.status === "PAID") && (
            <Button variant="ghost" onClick={undo}><Undo2 /> Hoàn tác {d.invoice_type === "MERGED" ? "gộp" : "tách"}</Button>
          )}
          <Button variant="secondary" onClick={print}><Printer /> {d.status === "PAID" ? "In lại" : "In tạm tính"}</Button>
          <Button variant="ghost" onClick={onClose}>Đóng</Button>
        </header>
        {d.siblings.length > 0 && (
          <nav className="flex gap-1 overflow-x-auto border-b border-line bg-surface px-4 py-2" aria-label="Hóa đơn con">
            {d.siblings.map((x, k) => (
              <button key={x.invoice_id} type="button" onClick={() => void viewInvoice(x.invoice_id)}
                className={cn("shrink-0 rounded-lg border px-3 py-1 text-sm", x.invoice_id === d.invoice_id ? "border-brand bg-brand-tint font-bold" : "border-line",
                  x.status === "PAID" && "text-success")}>
                HĐ {k + 1} · {x.status === "PAID" ? "Đã trả" : formatVnd(x.amount_due)}
              </button>
            ))}
          </nav>
        )}
        <div className="min-h-0 flex-1 overflow-y-auto px-4 py-2">
          {d.pending_item_lines > 0 && d.status === "PROFORMA" && (
            <p className="mb-2 rounded-lg bg-amber-50 p-2 text-sm text-amber-900">Còn {d.pending_item_lines} món bếp chưa làm xong — chưa thu tiền được.</p>
          )}
          <table className="w-full text-sm">
            <tbody>
              {d.lines.map((l) => (
                <tr key={l.line_id} className="border-b border-line">
                  <td className="py-2">{l.item_name}<span className="block text-xs text-muted">{l.quantity} × {formatVnd(l.unit_price, false)}</span></td>
                  <td className="tabular py-2 text-right font-medium">{formatVnd(l.line_total, false)}</td>
                </tr>
              ))}
              {d.lines.length === 0 && <tr><td className="py-6 text-center text-muted">Chưa có món tính tiền.</td></tr>}
            </tbody>
          </table>
        </div>
        <dl className="space-y-1 border-t border-line bg-surface px-4 py-3 text-sm">
          <Row label="Tạm tính" value={d.subtotal} />
          {d.discount_amount > 0 && <Row label={`Khuyến mãi ${d.promotion?.promo_code ?? ""}`} value={-d.discount_amount} />}
          <Row label={`VAT ${d.vat_rate}%`} value={d.vat_amount} />
          {d.deposit_deducted > 0 && (
            <Row label={`Trừ tiền cọc ${d.deposit_code ?? ""}`} value={-d.deposit_deducted} className="rounded bg-emerald-50 px-1 font-semibold text-emerald-800" />
          )}
          {d.deposit_excess > 0 && <p className="text-xs text-emerald-800">Cọc dư {formatVnd(d.deposit_excess)} — hoàn lại khách.</p>}
          <div className="flex items-baseline justify-between pt-2">
            <dt className="font-bold">KHÁCH CẦN TRẢ</dt>
            <dd><MoneyText value={d.amount_due} className="text-[32px] font-extrabold text-brand-hover" /></dd>
          </div>
        </dl>
      </section>
      <section className="overflow-y-auto bg-surface p-4" aria-label="Cách trả">
        {d.status === "PAID" ? <PaidPanel d={d} onReprint={print} next={d.siblings.find((x) => x.status === "PROFORMA")} onNext={(id) => void viewInvoice(id)} />
          : <PaymentPanel key={d.invoice_id} d={d} onPaid={(r) => { setInvoice(r.invoice); onDone(); }} onUpdate={setInvoice} />}
      </section>
      {dlg === "merge" && <MergeDialog d={d} candidates={candidates} onDone={(v) => { setInvoice(v); onDone(); }} onClose={() => setDlg(null)} />}
      {dlg === "split" && <SplitDialog d={d} onDone={(v) => { setInvoice(v); onDone(); }} onClose={() => setDlg(null)} />}
    </>
  );
}

function Row({ label, value, className }: { label: string; value: number; className?: string }) {
  return <div className={cn("flex justify-between", className)}><dt>{label}</dt><dd className="tabular">{value < 0 ? "−" : ""}{formatVnd(Math.abs(value), false)}</dd></div>;
}

function PromotionPicker({ inv, onChange }: { inv: InvoiceDetail; onChange: (v: InvoiceDetail) => void }) {
  const promos = useQuery({
    queryKey: ["cashier", "promotions"],
    queryFn: () => api.get<{ promotion_id: number; promo_code: string; name: string; is_running: boolean }[]>("/admin/promotions"),
    staleTime: 5 * 60_000,
  });
  const running = (promos.data ?? []).filter((p) => p.is_running);
  if (!running.length && !inv.promotion) return null;
  return (
    <label className="flex items-center gap-1 text-sm">
      <TicketPercent className="size-4 text-muted" aria-hidden />
      <Select aria-label="Khuyến mãi" className="h-11 w-52" value={inv.promotion?.promotion_id ?? ""}
        onChange={async (e) => {
          try {
            onChange(await api.patch<InvoiceDetail>(`/invoices/${inv.invoice_id}/promotion`, { promotion_id: e.target.value ? Number(e.target.value) : null }));
          } catch (err) { toast.error((err as ApiError).message); }
        }}>
        <option value="">Không khuyến mãi</option>
        {running.map((p) => <option key={p.promotion_id} value={p.promotion_id}>{p.promo_code} — {p.name}</option>)}
      </Select>
    </label>
  );
}

const METHODS: { id: Method; label: string; icon: typeof Banknote }[] = [
  { id: "CASH", label: "Tiền mặt", icon: Banknote },
  { id: "VIETQR", label: "VietQR", icon: QrCode },
  { id: "CARD", label: "Thẻ", icon: CreditCard },
];

function PaymentPanel({ d, onPaid, onUpdate }: { d: InvoiceDetail; onPaid: (r: PayResult) => void; onUpdate: (v: InvoiceDetail) => void }) {
  const pend = d.pending_payment;
  const [method, setMethod] = useState<Method | null>(pend ? (pend.method as Method) : null);
  const [cash, setCash] = useState("");
  const [busy, setBusy] = useState(false);
  const keys = useRef<Record<string, string>>({});
  const blocked = d.pending_item_lines > 0;
  const due = d.amount_due;
  const received = Number(cash || 0);

  const pay = async (m: Method, body: Record<string, unknown> = {}) => {
    const slot = `${d.invoice_id}:${m}`;
    keys.current[slot] ??= crypto.randomUUID();                 // cùng 1 lần thu ⇒ cùng khóa (bấm đúp không thu 2 lần)
    setBusy(true);
    try {
      const r = await api.postIdempotent<PayResult>(`/invoices/${d.invoice_id}/pay`, { method: m, ...body }, keys.current[slot]);
      if (r.transaction.status === "SUCCESS") {
        delete keys.current[slot];
        toast.success(`Đã thu ${formatVnd(r.transaction.amount)} — đang in hóa đơn`);
        onPaid(r);
      } else onUpdate(r.invoice);
    } catch (e) {
      const err = e as ApiError;
      if (err.code !== "ERR_NETWORK") delete keys.current[slot];
      toast.error(err.message);
    } finally { setBusy(false); }
  };

  const choose = async (m: Method) => {
    if (pend && pend.method !== m) {
      try { onUpdate(await api.post<InvoiceDetail>(`/invoices/${d.invoice_id}/cancel-pending`)); } catch (e) { toast.error((e as ApiError).message); return; }
    }
    setMethod(m);
    if (m === "VIETQR" && due > 0 && !(pend && pend.method === "VIETQR")) void pay("VIETQR");
  };

  if (due === 0) {
    return (
      <div className="space-y-3">
        <p className="rounded-xl bg-emerald-50 p-4 text-emerald-900">Tiền cọc đã trả đủ hóa đơn — không cần thu thêm.</p>
        <Button block size="xl" disabled={busy || blocked} onClick={() => pay("CASH", { received_amount: 0 })}><CheckCircle2 /> Chốt hóa đơn & in</Button>
      </div>
    );
  }
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-3 gap-2" role="radiogroup" aria-label="Cách trả">
        {METHODS.map((m) => (
          <button key={m.id} type="button" role="radio" aria-checked={method === m.id} disabled={blocked || busy} onClick={() => void choose(m.id)}
            className={cn("flex h-16 flex-col items-center justify-center gap-1 rounded-xl border-2 text-sm font-bold disabled:opacity-40",
              method === m.id ? "border-brand bg-brand-tint text-brand-hover" : "border-line")}>
            <m.icon className="size-5" />{m.label}
          </button>
        ))}
      </div>
      {!method && <p className="text-center text-sm text-muted">Hỏi khách trả bằng gì rồi chọn ở trên.</p>}

      {method === "CASH" && (
        <div className="space-y-3">
          <div className="rounded-xl bg-page p-3">
            <p className="flex justify-between text-sm"><span>Khách đưa</span><MoneyText value={received} className="text-xl font-bold" /></p>
            <p className="flex justify-between text-sm"><span>Tiền thừa</span>
              <MoneyText value={Math.max(0, received - due)} className={cn("text-3xl font-extrabold", received >= due ? "text-success" : "text-muted")} /></p>
          </div>
          <NumericKeypad value={cash} onChange={setCash} quickAmounts={suggestCashAmounts(due)} />
          <Button block size="xl" disabled={busy || blocked || received < due} onClick={() => pay("CASH", { received_amount: received })}>
            <Banknote /> ĐÃ THU TIỀN & IN HÓA ĐƠN
          </Button>
        </div>
      )}
      {method === "VIETQR" && <VietQrBox d={d} busy={busy} onRetry={() => pay("VIETQR")} onPaid={onPaid} />}
      {method === "CARD" && (
        <div className="space-y-3 text-center">
          <p className="text-sm text-muted">Gửi số tiền sang máy cà thẻ, khách quẹt / chạm thẻ.</p>
          <MoneyText value={due} className="block text-3xl font-extrabold" />
          <Button block size="xl" disabled={busy || blocked} onClick={() => pay("CARD")}><CreditCard /> {busy ? "Đang chờ máy cà thẻ…" : "Gửi sang máy cà thẻ"}</Button>
        </div>
      )}
    </div>
  );
}

function VietQrBox({ d, busy, onRetry, onPaid }: { d: InvoiceDetail; busy: boolean; onRetry: () => void; onPaid: (r: PayResult) => void }) {
  const t = d.pending_payment;
  const [elapsed, setElapsed] = useState(0);
  const [manual, setManual] = useState(false);
  const [bankRef, setBankRef] = useState("");
  useEffect(() => {
    setElapsed(0);
    const id = setInterval(() => setElapsed((s) => s + 1), 1000);
    return () => clearInterval(id);
  }, [t?.gateway_txn_ref]);
  if (!t || t.method !== "VIETQR") {
    return <Button block size="lg" disabled={busy} onClick={onRetry}><QrCode /> {busy ? "Đang tạo mã…" : "Tạo mã QR"}</Button>;
  }
  const requery = async () => {
    try {
      const r = await api.get<PayResult>(`/payments/${t.gateway_txn_ref}/requery`);
      if (r.transaction.status === "SUCCESS") { toast.success("Ngân hàng đã báo nhận tiền"); onPaid(r); }
      else if (r.transaction.status === "PENDING") toast.info("Ngân hàng chưa báo — chờ thêm hoặc đối soát thủ công");
      else { toast.warning("Mã QR đã hết hạn — tạo mã mới"); onRetry(); }
    } catch (e) { toast.error((e as ApiError).message); setManual(true); }
  };
  const verify = async () => {
    try { onPaid(await api.post<PayResult>(`/payments/${t.gateway_txn_ref}/manual-verify`, { bank_ref: bankRef.trim() })); setManual(false); }
    catch (e) { toast.error((e as ApiError).message); }
  };
  const simulate = async () => {
    try { await api.post(`/payments/${t.gateway_txn_ref}/simulate-paid`); } catch (e) { toast.error((e as ApiError).message); }
  };
  const mm = String(Math.floor(elapsed / 60)).padStart(1, "0");
  const ss = String(elapsed % 60).padStart(2, "0");
  return (
    <div className="space-y-3 text-center">
      <div className="mx-auto w-fit rounded-xl border border-line bg-white p-3">
        {t.qr_payload ? <QRCodeSVG value={t.qr_payload} size={240} level="M" aria-label="Mã VietQR" /> : null}
      </div>
      <MoneyText value={t.amount} className="block text-3xl font-extrabold" />
      <p className="text-sm text-muted">Nội dung: <b className="text-ink">{t.gateway_txn_ref}</b></p>
      <p className="flex items-center justify-center gap-2 text-sm"><RefreshCw className="size-4 animate-spin" /> Chờ khách chuyển khoản… {mm}:{ss}</p>
      {elapsed >= 30 && (
        <div className="grid grid-cols-2 gap-2">
          <Button variant="secondary" onClick={requery}><RefreshCw /> Kiểm tra lại</Button>
          <Button variant="secondary" onClick={() => setManual(true)}><ShieldCheck /> Đối soát thủ công</Button>
        </div>
      )}
      {import.meta.env.DEV && (
        <Button variant="ghost" size="sm" onClick={simulate}>Chạy thử: giả lập khách đã chuyển</Button>
      )}
      <Dialog open={manual} onOpenChange={setManual}>
        <DialogContent title="Đối soát thủ công" description="Chỉ dùng khi đã thấy tiền vào tài khoản trên app ngân hàng. Nhập mã giao dịch để lưu vết.">
          <Input value={bankRef} onChange={(e) => setBankRef(e.target.value)} placeholder="Mã giao dịch ngân hàng (vd FT26…)" aria-label="Mã giao dịch ngân hàng" />
          <Button className="mt-4" block size="lg" disabled={bankRef.trim().length < 4} onClick={verify}>Xác nhận đã nhận tiền</Button>
        </DialogContent>
      </Dialog>
    </div>
  );
}

function PaidPanel({ d, onReprint, next, onNext }: {
  d: InvoiceDetail; onReprint: () => void; next?: { invoice_id: number; amount_due: number }; onNext: (id: number) => void;
}) {
  const p = d.payment;
  const METHOD_VI: Record<string, string> = { CASH: "Tiền mặt", VIETQR: "VietQR", CARD: "Thẻ", DEPOSIT: "Tiền cọc" };
  return (
    <div className="space-y-4 text-center">
      <CheckCircle2 className="mx-auto size-16 text-success" />
      <p className="text-2xl font-bold">Đã nhận tiền</p>
      {p && <p className="text-muted">{METHOD_VI[p.method]}{p.is_manual_verified ? " (đối soát thủ công)" : ""} · {formatTime(p.paid_at)}</p>}
      {p?.change_amount != null && p.change_amount > 0 && (
        <p className="rounded-xl bg-emerald-50 p-4"><span className="block text-sm">Trả lại khách</span>
          <MoneyText value={p.change_amount} className="text-4xl font-extrabold text-success" /></p>
      )}
      {d.print_status === "PRINT_FAILED" && (
        <div className="rounded-xl bg-amber-50 p-3 text-sm text-amber-900">
          Máy in chưa in được hóa đơn — kiểm tra giấy / kết nối.
          <Button className="mt-2" block onClick={onReprint}><Printer /> In lại</Button>
        </div>
      )}
      {next ? (
        <Button block size="lg" onClick={() => onNext(next.invoice_id)}>Thu hóa đơn con tiếp theo ({formatVnd(next.amount_due)})</Button>
      ) : <p className="text-sm text-muted">Chạy bàn khu này đã được báo giải phóng bàn.</p>}
    </div>
  );
}

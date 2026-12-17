/** S04d — Đóng ca Thu ngân (UC-03, BM-06): số liệu ca, đếm két bằng bàn phím số, lệch két bắt lý do, gửi Quản lý duyệt.
 * Chỉ thực hiện khi có mạng (không có chế độ ngoại tuyến cho thao tác tiền). */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Hourglass, Lock } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { api, ApiError } from "@/shared/apiClient";
import { formatTime, formatVnd } from "@/shared/format";
import { Button } from "@/shared/ui/button";
import { cn } from "@/shared/ui/cn";
import { PageHeader } from "@/shared/ui/form";
import { Input } from "@/shared/ui/input";
import { MoneyText } from "@/shared/ui/MoneyText";
import { NumericKeypad } from "@/shared/ui/NumericKeypad";
import { useConnection } from "@/shared/wsClient";

export interface ClosingReport {
  report_id: number; cashier: string | null; opening_cash: number; cash_revenue: number; vietqr_revenue: number; card_revenue: number;
  deposit_applied_total: number; deposit_cash_net: number; expected_cash: number; actual_cash_counted: number;
  cash_variance: number; variance_reason: string | null; unpaid_table_summary: string | null; print_status: string; created_at: string;
}
export interface ShiftClosing {
  shift: { shift_id: number; shift_name: string; shift_date: string; start_time: string; end_time: string; status: string; reject_reason: string | null } | null;
  invoice_count: number; cash_revenue: number; vietqr_revenue: number; card_revenue: number; deposit_paid_revenue: number;
  deposit_applied_total: number; deposit_cash_net: number; unpaid_tables: string[]; report: ClosingReport | null;
}

const KEY = ["shift", "closing"] as const;

export function CashierClosingPage() {
  const qc = useQueryClient();
  const online = useConnection((s) => s.browserOnline && s.status === "online");
  const q = useQuery({ queryKey: KEY, queryFn: () => api.get<ShiftClosing>("/shifts/current/closing-preview"), refetchInterval: 30_000 });
  const [opening, setOpening] = useState("");
  const [counted, setCounted] = useState("");
  const [field, setField] = useState<"opening" | "counted">("counted");
  const [reason, setReason] = useState("");
  const close = useMutation({
    mutationFn: () => api.post<ShiftClosing>(`/shifts/${q.data!.shift!.shift_id}/close-bm06`, {
      opening_cash: Number(opening || 0), actual_cash_counted: Number(counted || 0), variance_reason: reason || null }),
    onSuccess: (d) => { qc.setQueryData(KEY, d); toast.success("Đã đóng ca — đang in biên bản BM-06, chờ Quản lý duyệt"); },
    onError: (e) => toast.error((e as ApiError).message),
  });
  const d = q.data;
  if (q.isLoading) return <p className="p-6 text-muted">Đang tải…</p>;
  if (!d?.shift) return <p className="m-6 rounded-xl bg-page p-6 text-center text-muted">Hiện không có ca làm việc nào đang mở.</p>;
  const expected = Number(opening || 0) + d.cash_revenue + d.deposit_cash_net;
  const variance = Number(counted || 0) - expected;
  const needReason = counted !== "" && variance !== 0;
  const valid = counted !== "" && (!needReason || reason.trim().length >= 10) && online;

  return (
    <div className="grid gap-4 p-4 lg:grid-cols-[1fr_24rem]">
      <section className="space-y-4">
        <PageHeader title={`Đóng ca — ${d.shift.shift_name}`} subtitle={`${new Date(d.shift.start_time).toLocaleDateString("vi-VN")} · ${formatTime(d.shift.start_time)}–${formatTime(d.shift.end_time)}`} />
        {d.shift.reject_reason && d.shift.status === "OPEN" && (
          <p className="rounded-lg bg-amber-50 p-3 text-sm text-amber-900">Quản lý trả lại: “{d.shift.reject_reason}” — kiểm lại két rồi đóng ca lần nữa.</p>
        )}
        <div className="grid gap-3 sm:grid-cols-3">
          <Stat label="Tiền mặt thu" value={d.cash_revenue} />
          <Stat label="VietQR" value={d.vietqr_revenue} />
          <Stat label="Thẻ" value={d.card_revenue} />
          <Stat label="Số hóa đơn" value={d.invoice_count} plain />
          <Stat label="Cọc đã trừ vào hóa đơn" value={d.deposit_applied_total} />
          <Stat label="Cọc tiền mặt (nhận − hoàn)" value={d.deposit_cash_net} />
        </div>
        {d.unpaid_tables.length > 0 && (
          <p className="rounded-lg bg-blue-50 p-3 text-sm text-blue-900">Bàn chưa thanh toán chuyển sang ca sau: <b>{d.unpaid_tables.join(", ")}</b></p>
        )}
        {d.report && <ReportBox r={d.report} status={d.shift.status} />}
      </section>

      {d.shift.status === "OPEN" ? (
        <section className="space-y-3 rounded-2xl bg-surface p-4" aria-label="Đếm két">
          <div className="grid grid-cols-2 gap-2">
            {([["opening", "Quỹ đầu ca", opening], ["counted", "Tiền mặt đếm được", counted]] as const).map(([k, label, v]) => (
              <button key={k} type="button" onClick={() => setField(k)}
                className={cn("rounded-xl border-2 p-2 text-left", field === k ? "border-brand bg-brand-tint" : "border-line")}>
                <span className="block text-xs text-muted">{label}</span><MoneyText value={Number(v || 0)} className="text-lg font-bold" />
              </button>
            ))}
          </div>
          <NumericKeypad value={field === "opening" ? opening : counted} onChange={field === "opening" ? setOpening : setCounted} />
          <div className="rounded-xl bg-page p-3 text-sm">
            <p className="flex justify-between"><span>Tiền mặt lý thuyết</span><MoneyText value={expected} /></p>
            <p className="flex justify-between font-bold"><span>Chênh lệch</span>
              <span className={cn("tabular text-xl", variance === 0 ? "text-success" : "text-danger")}>{counted === "" ? "—" : `${variance > 0 ? "+" : variance < 0 ? "−" : ""}${formatVnd(Math.abs(variance))}`}</span></p>
          </div>
          {needReason && (
            <Input value={reason} onChange={(e) => setReason(e.target.value)} maxLength={500} invalid={reason.trim().length < 10}
              placeholder="Lý do lệch két (ít nhất 10 ký tự)" aria-label="Lý do lệch két" />
          )}
          {!online && <p className="text-sm text-danger">Mất kết nối — chưa thể đóng ca.</p>}
          <Button block size="xl" disabled={!valid || close.isPending} onClick={() => close.mutate()}><Lock /> Đóng ca & in BM-06</Button>
        </section>
      ) : (
        <section className="flex flex-col items-center justify-center gap-3 rounded-2xl bg-surface p-6 text-center">
          {d.shift.status === "CLOSED" ? <CheckCircle2 className="size-12 text-success" /> : <Hourglass className="size-12 text-amber-600" />}
          <p className="text-xl font-bold">{d.shift.status === "CLOSED" ? "Ca đã được chốt" : "Đã đóng ca — chờ Quản lý duyệt"}</p>
        </section>
      )}
    </div>
  );
}

function Stat({ label, value, plain }: { label: string; value: number; plain?: boolean }) {
  return (
    <div className="rounded-xl border border-line bg-surface p-3">
      <p className="text-xs text-muted">{label}</p>
      {plain ? <p className="tabular text-2xl font-bold">{value}</p> : <MoneyText value={value} className="text-2xl font-bold" />}
    </div>
  );
}

export function ReportBox({ r, status }: { r: ClosingReport; status: string }) {
  return (
    <div className="rounded-xl border border-line bg-surface p-3 text-sm">
      <p className="mb-2 font-semibold">Biên bản BM-06 {status === "PENDING_APPROVAL" ? "· chờ duyệt" : status === "CLOSED" ? "· đã chốt" : "· bị trả lại"}{r.print_status === "PRINT_FAILED" ? " · máy in lỗi" : ""}</p>
      <dl className="grid grid-cols-2 gap-x-4 gap-y-1">
        <dt>Thu ngân</dt><dd className="text-right">{r.cashier}</dd>
        <dt>Quỹ đầu ca</dt><dd className="tabular text-right">{formatVnd(r.opening_cash)}</dd>
        <dt>Tiền mặt lý thuyết</dt><dd className="tabular text-right">{formatVnd(r.expected_cash)}</dd>
        <dt>Tiền mặt đếm</dt><dd className="tabular text-right">{formatVnd(r.actual_cash_counted)}</dd>
        <dt className="font-bold">Chênh lệch</dt><dd className={cn("tabular text-right font-bold", r.cash_variance ? "text-danger" : "text-success")}>{formatVnd(r.cash_variance)}</dd>
      </dl>
      {r.variance_reason && <p className="mt-2 text-muted">Lý do: {r.variance_reason}</p>}
    </div>
  );
}

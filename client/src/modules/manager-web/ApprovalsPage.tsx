/** S05c — Duyệt sự cố nghiêm trọng (UC-11): giảm giá %, không tính món, tặng món, làm lại 0đ hoặc từ chối.
 * Mọi quyết định có ảnh hưởng tiền đều ghi nhật ký kiểm toán bất biến. Duyệt kết ca ở Giai đoạn 10. */
import { CheckCircle2, ShieldAlert } from "lucide-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { toast } from "sonner";
import { api, ApiError } from "@/shared/apiClient";
import { wsClient } from "@/shared/wsClient";
import { ReportBox, type ShiftClosing } from "../cashier-pos/ClosingPage";
import { formatTime, formatVnd } from "@/shared/format";
import { RESOLUTION_LABEL, useDecideIncident, useIncidents, type Incident } from "@/shared/incidents/api";
import { Button } from "@/shared/ui/button";
import { cn } from "@/shared/ui/cn";
import { Badge, PageHeader, Tabs } from "@/shared/ui/form";
import { Input } from "@/shared/ui/input";

const PERCENTS = [5, 10, 15, 20, 30, 50];

export function ManagerApprovalsPage() {
  const [tab, setTab] = useState<"OPEN" | "RESOLVED" | "SHIFTS">("OPEN");
  const list = useIncidents(tab === "SHIFTS" ? "OPEN" : tab);
  const rows = list.data ?? [];
  return (
    <div className="space-y-4 p-4">
      <PageHeader title="Duyệt sự cố" subtitle="Sự cố nghiêm trọng Chạy bàn báo lên — mọi quyết định đều được ghi nhật ký" />
      <Tabs value={tab} onChange={setTab} items={[{ value: "OPEN" as const, label: "Sự cố chờ duyệt" }, { value: "RESOLVED" as const, label: "Sự cố đã xử lý" },
        { value: "SHIFTS" as const, label: "Chốt ca" }]} />
      {tab === "SHIFTS" && <ShiftApprovals />}
      {tab !== "SHIFTS" && list.isLoading && <p className="text-muted">Đang tải…</p>}
      {tab !== "SHIFTS" && !list.isLoading && rows.length === 0 && (
        <p className="flex flex-col items-center gap-2 rounded-xl bg-surface p-8 text-center text-muted">
          <CheckCircle2 className="size-10 text-success" /> {tab === "OPEN" ? "Không có sự cố nào chờ duyệt." : "Chưa có sự cố đã xử lý."}
        </p>
      )}
      <div className="grid gap-3 xl:grid-cols-2">
        {tab !== "SHIFTS" && rows.map((i) => (tab === "OPEN" ? <DecisionCard key={i.incident_id} i={i} /> : <ResolvedCard key={i.incident_id} i={i} />))}
      </div>
    </div>
  );
}

function Head({ i }: { i: Incident }) {
  return (
    <div className="mb-3">
      <p className="flex items-center gap-2 text-lg font-bold"><ShieldAlert className="size-5 text-danger" /> Bàn {i.table_number} · {i.type_label}</p>
      <p className="text-sm text-muted">
        {formatTime(i.created_at)} · {i.reported_by ?? "—"} báo{i.item_name ? ` · Món: ${i.item_quantity} × ${i.item_name} (${formatVnd(i.item_amount)})` : ""} · Tạm tính bàn {formatVnd(i.order_total)}
      </p>
      {i.description && <p className="mt-1 rounded bg-page p-2 text-sm">“{i.description}”</p>}
    </div>
  );
}

function DecisionCard({ i }: { i: Incident }) {
  const decide = useDecideIncident();
  const [res, setRes] = useState<string>("DISCOUNT");
  const [pct, setPct] = useState(10);
  const [note, setNote] = useState("");
  const needsItem = res !== "DISCOUNT";
  const closed = i.order_status === "PAID";
  const base = i.item_amount ?? i.order_total;
  return (
    <article className="rounded-2xl border border-line bg-surface p-4">
      <Head i={i} />
      {closed ? <p className="text-sm text-amber-800">Bàn đã thanh toán — chỉ có thể từ chối / đóng sự cố.</p> : (
        <>
          <div className="mb-2 flex flex-wrap gap-1.5" role="radiogroup" aria-label="Cách xử lý">
            {Object.entries(RESOLUTION_LABEL).map(([k, v]) => {
              const disabled = k !== "DISCOUNT" && !i.order_item_id;
              return (
                <button key={k} type="button" role="radio" aria-checked={res === k} disabled={disabled} onClick={() => setRes(k)}
                  className={cn("h-10 rounded-full border px-3 text-sm font-semibold disabled:opacity-40", res === k ? "border-brand bg-brand-tint text-brand-hover" : "border-line")}>{v}</button>
              );
            })}
          </div>
          {res === "DISCOUNT" && (
            <div className="mb-2 flex flex-wrap items-center gap-1.5">
              {PERCENTS.map((p) => (
                <button key={p} type="button" onClick={() => setPct(p)}
                  className={cn("h-10 w-14 rounded-lg border text-sm font-bold", pct === p ? "border-brand bg-brand text-white" : "border-line")}>{p}%</button>
              ))}
              <span className="text-sm text-muted">≈ giảm {formatVnd(Math.round((base * pct) / 100))} {i.item_name ? "trên món" : "trên cả bàn"}</span>
            </div>
          )}
          {needsItem && !i.order_item_id && <p className="text-sm text-muted">Sự cố không gắn món cụ thể.</p>}
        </>
      )}
      <Input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Ghi chú (vd: đã xin lỗi khách)" aria-label="Ghi chú duyệt" maxLength={255} />
      <div className="mt-3 grid grid-cols-2 gap-2">
        <Button variant="secondary" disabled={decide.isPending} onClick={() => decide.mutate({ id: i.incident_id, decision: "REJECT", note })}>Từ chối</Button>
        <Button disabled={closed || decide.isPending} onClick={() => decide.mutate({ id: i.incident_id, decision: "APPROVE", resolution_type: res, discount_percent: res === "DISCOUNT" ? pct : undefined, note })}>
          Duyệt {RESOLUTION_LABEL[res].toLowerCase()}
        </Button>
      </div>
    </article>
  );
}

function ResolvedCard({ i }: { i: Incident }) {
  return (
    <article className="rounded-2xl border border-line bg-surface p-4">
      <Head i={i} />
      <p className="flex flex-wrap items-center gap-2 text-sm">
        <Badge tone={i.resolution_type ? "success" : "neutral"}>{i.resolution_type ? RESOLUTION_LABEL[i.resolution_type] : "Từ chối"}</Badge>
        {i.adjustment_value > 0 && <span>Giảm {formatVnd(i.adjustment_value)}</span>}
        <span className="text-muted">{i.severity === "MINOR" ? "Chạy bàn xử lý (mức nhẹ)" : `Duyệt bởi ${i.approved_by ?? "—"}`} · {formatTime(i.resolved_at)}</span>
      </p>
    </article>
  );
}


/** S05c — Duyệt chốt ca Thu ngân (UC-03): xem biên bản BM-06, duyệt (chốt & thu hồi phiên) hoặc trả lại kèm lý do. */
function ShiftApprovals() {
  const qc = useQueryClient();
  const list = useQuery({ queryKey: ["shifts", "pending"], queryFn: () => api.get<ShiftClosing[]>("/shifts/pending-approval"), refetchInterval: 30_000 });
  useEffect(() => wsClient.on("shift.closed", () => void qc.invalidateQueries({ queryKey: ["shifts", "pending"] })), [qc]);
  const [reason, setReason] = useState<Record<number, string>>({});
  const decide = useMutation({
    mutationFn: (v: { id: number; decision: "APPROVE" | "REJECT" }) => api.patch(`/shifts/${v.id}/approve`, { decision: v.decision, reason: reason[v.id] || null }),
    onSuccess: (_, v) => toast.success(v.decision === "APPROVE" ? "Đã chốt ca — phiên đăng nhập của ca đã được đóng" : "Đã trả lại cho Thu ngân kiểm lại"),
    onError: (e) => toast.error((e as ApiError).message),
    onSettled: () => void qc.invalidateQueries({ queryKey: ["shifts", "pending"] }),
  });
  const rows = list.data ?? [];
  if (list.isLoading) return <p className="text-muted">Đang tải…</p>;
  if (!rows.length) return <p className="rounded-xl bg-surface p-8 text-center text-muted">Không có ca nào chờ duyệt.</p>;
  return (
    <div className="grid gap-3 xl:grid-cols-2">
      {rows.map((d) => d.shift && (
        <article key={d.shift.shift_id} className="rounded-2xl border border-line bg-surface p-4">
          <p className="text-lg font-bold">{d.shift.shift_name} · {new Date(d.shift.start_time).toLocaleDateString("vi-VN")}</p>
          <p className="mb-2 text-sm text-muted">{d.invoice_count} hóa đơn · Tiền mặt {formatVnd(d.cash_revenue)} · VietQR {formatVnd(d.vietqr_revenue)} · Thẻ {formatVnd(d.card_revenue)}</p>
          {d.report && <ReportBox r={d.report} status={d.shift.status} />}
          <Input className="mt-3" value={reason[d.shift.shift_id] ?? ""} onChange={(e) => setReason((r) => ({ ...r, [d.shift!.shift_id]: e.target.value }))}
            placeholder="Ghi chú / lý do trả lại" aria-label="Lý do" maxLength={255} />
          <div className="mt-3 grid grid-cols-2 gap-2">
            <Button variant="secondary" disabled={decide.isPending || (reason[d.shift.shift_id] ?? "").trim().length < 5}
              onClick={() => decide.mutate({ id: d.shift!.shift_id, decision: "REJECT" })}>Trả lại kiểm két</Button>
            <Button disabled={decide.isPending} onClick={() => decide.mutate({ id: d.shift!.shift_id, decision: "APPROVE" })}>Duyệt chốt ca</Button>
          </div>
        </article>
      ))}
    </div>
  );
}

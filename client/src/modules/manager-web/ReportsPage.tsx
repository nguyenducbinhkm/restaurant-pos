/** S05b — Báo cáo doanh thu (UC-20): thẻ số liệu, doanh thu theo ngày / giờ / phương thức, món bán chạy, tốc độ KDS,
 * xuất PDF / Excel. Trang Nhật ký kiểm toán (chỉ đọc, nhãn tiếng Việt, mở rộng trước / sau). */
import { useQuery } from "@tanstack/react-query";
import { ChevronDown, ChevronRight, FileDown, FileSpreadsheet } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { api, ApiError, http } from "@/shared/apiClient";
import { formatDateTime, formatVnd } from "@/shared/format";
import { AUDIT_ACTION_LABEL, type AuditAction } from "@/shared/labels";
import { Button } from "@/shared/ui/button";
import { DataTable, PageHeader, Select, Td, Th } from "@/shared/ui/form";
import { Input } from "@/shared/ui/input";
import { MoneyText } from "@/shared/ui/MoneyText";

interface Revenue {
  from: string; to: string;
  totals: { revenue: number; invoice_count: number; subtotal: number; discount: number; vat: number; deposit_applied: number; avg_invoice: number };
  by_method: { method: string; label: string; amount: number }[];
  by_hour: { hour: number; amount: number }[];
  by_day: { date: string; revenue: number; invoices: number }[];
  top_items: { name: string; quantity: number; amount: number }[];
  kds_speed: { station_id: string; station: string; items: number; avg_minutes: number; max_minutes: number }[];
}

const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const PRESETS = [
  { label: "Hôm nay", days: 0 }, { label: "7 ngày", days: 6 }, { label: "30 ngày", days: 29 },
];

export function ManagerReportsPage() {
  const today = new Date();
  const [from, setFrom] = useState(iso(today));
  const [to, setTo] = useState(iso(today));
  const q = useQuery({ queryKey: ["report", from, to], queryFn: () => api.get<Revenue>("/admin/reports/revenue", { from, to }) });
  const d = q.data;
  const download = async (format: "pdf" | "xlsx") => {
    try {
      const res = await http.get("/admin/reports/revenue", { params: { from, to, format }, responseType: "blob" });
      const url = URL.createObjectURL(res.data as Blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `bao-cao-doanh-thu_${from}_${to}.${format}`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (e) { toast.error((e as ApiError).message ?? "Không xuất được tệp"); }
  };
  const maxDay = Math.max(1, ...(d?.by_day.map((x) => x.revenue) ?? [0]));
  const maxHour = Math.max(1, ...(d?.by_hour.map((x) => x.amount) ?? [0]));
  const total = d?.totals.revenue || 1;
  return (
    <div className="space-y-4 p-4">
      <PageHeader title="Báo cáo doanh thu" subtitle="Tính theo tiền thực thu (ca nào thu tiền thì ca đó ghi nhận)"
        actions={<>
          <Button variant="secondary" onClick={() => void download("pdf")}><FileDown /> PDF</Button>
          <Button variant="secondary" onClick={() => void download("xlsx")}><FileSpreadsheet /> Excel</Button>
        </>} />
      <div className="flex flex-wrap items-center gap-2">
        {PRESETS.map((p) => (
          <Button key={p.label} size="sm" variant="ghost" onClick={() => { const f = new Date(); f.setDate(f.getDate() - p.days); setFrom(iso(f)); setTo(iso(new Date())); }}>{p.label}</Button>
        ))}
        <Input type="date" value={from} onChange={(e) => setFrom(e.target.value)} className="w-44" aria-label="Từ ngày" />
        <span>→</span>
        <Input type="date" value={to} onChange={(e) => setTo(e.target.value)} className="w-44" aria-label="Đến ngày" />
      </div>
      {q.isError && <p className="rounded-lg bg-red-50 p-3 text-sm text-red-800">{(q.error as ApiError).message}</p>}
      {q.isLoading && <p className="text-muted">Đang tính…</p>}
      {d && (
        <>
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <Card label="Doanh thu thực thu" value={<MoneyText value={d.totals.revenue} />} />
            <Card label="Số hóa đơn" value={d.totals.invoice_count} sub={`TB ${formatVnd(d.totals.avg_invoice)} / hóa đơn`} />
            <Card label="Giảm giá & khuyến mãi" value={<MoneyText value={d.totals.discount} />} />
            <Card label="Tiền cọc đã trừ" value={<MoneyText value={d.totals.deposit_applied} />} sub={`VAT ${formatVnd(d.totals.vat)}`} />
          </div>
          <div className="grid gap-4 xl:grid-cols-2">
            <Panel title="Theo ngày">
              {d.by_day.length === 0 && <Empty />}
              {d.by_day.map((x) => <Bar key={x.date} label={new Date(x.date).toLocaleDateString("vi-VN")} value={x.revenue} ratio={x.revenue / maxDay} note={`${x.invoices} HĐ`} />)}
            </Panel>
            <Panel title="Theo giờ (giờ cao điểm)">
              <div className="flex h-40 items-end gap-1" role="img" aria-label="Doanh thu theo giờ">
                {d.by_hour.map((x) => (
                  <div key={x.hour} className="flex flex-1 flex-col items-center gap-1" title={`${x.hour}h: ${formatVnd(x.amount)}`}>
                    <div className="w-full rounded-t bg-brand" style={{ height: `${Math.max(2, (x.amount / maxHour) * 130)}px`, opacity: x.amount ? 1 : 0.2 }} />
                    <span className="text-[10px] text-muted">{x.hour}</span>
                  </div>
                ))}
              </div>
            </Panel>
            <Panel title="Theo phương thức">
              {d.by_method.length === 0 && <Empty />}
              {d.by_method.map((m) => <Bar key={m.method} label={m.label} value={m.amount} ratio={m.amount / total} note={`${Math.round((m.amount / total) * 100)}%`} />)}
            </Panel>
            <Panel title="Tốc độ ra món (từ lúc gửi tới lúc xong)">
              {d.kds_speed.length === 0 && <Empty />}
              {d.kds_speed.map((k) => (
                <p key={k.station_id} className="flex justify-between border-b border-line py-2 text-sm">
                  <span className="font-semibold">{k.station}</span><span>TB {k.avg_minutes} phút · lâu nhất {k.max_minutes} phút · {k.items} món</span>
                </p>
              ))}
            </Panel>
          </div>
          <Panel title="Top món bán chạy">
            <DataTable empty="Chưa có món nào." head={<><Th>#</Th><Th>Món</Th><Th className="text-right">Số lượng</Th><Th className="text-right">Doanh thu</Th></>}>
              {d.top_items.map((t, i) => (
                <tr key={t.name}><Td>{i + 1}</Td><Td>{t.name}</Td><Td className="tabular text-right">{t.quantity}</Td><Td className="tabular text-right">{formatVnd(t.amount)}</Td></tr>
              ))}
            </DataTable>
          </Panel>
        </>
      )}
    </div>
  );
}

const Empty = () => <p className="text-sm text-muted">Chưa có dữ liệu trong khoảng này.</p>;
function Card({ label, value, sub }: { label: string; value: React.ReactNode; sub?: string }) {
  return (
    <div className="rounded-xl border border-line bg-surface p-4">
      <p className="text-sm text-muted">{label}</p><p className="tabular text-2xl font-bold">{value}</p>{sub && <p className="text-xs text-muted">{sub}</p>}
    </div>
  );
}
function Panel({ title, children }: { title: string; children: React.ReactNode }) {
  return <section className="rounded-xl border border-line bg-surface p-4"><h2 className="mb-3 font-semibold">{title}</h2>{children}</section>;
}
function Bar({ label, value, ratio, note }: { label: string; value: number; ratio: number; note?: string }) {
  return (
    <div className="mb-2">
      <p className="flex justify-between text-sm"><span>{label}</span><span className="tabular font-semibold">{formatVnd(value)}{note ? ` · ${note}` : ""}</span></p>
      <div className="h-2 rounded bg-page"><div className="h-2 rounded bg-brand" style={{ width: `${Math.max(1, ratio * 100)}%` }} /></div>
    </div>
  );
}

// ================================================================ Nhật ký kiểm toán
interface AuditRow {
  log_id: number; action_type: AuditAction; target_entity: string; target_id: string; before_value: unknown; after_value: unknown;
  reason: string | null; actor: string | null; approver: string | null; timestamp: string;
}

export function ManagerAuditPage() {
  const [action, setAction] = useState("");
  const [page, setPage] = useState(1);
  const [open, setOpen] = useState<number | null>(null);
  const q = useQuery({
    queryKey: ["audit", action, page],
    queryFn: () => api.get<{ total: number; items: AuditRow[] }>("/admin/audit-logs", { page, size: 30, ...(action ? { action } : {}) }),
  });
  const pages = Math.max(1, Math.ceil((q.data?.total ?? 0) / 30));
  return (
    <div className="space-y-3 p-4">
      <PageHeader title="Nhật ký kiểm toán" subtitle="Ghi lại mọi thao tác nhạy cảm — chỉ xem, không ai sửa / xóa được" />
      <Select value={action} onChange={(e) => { setAction(e.target.value); setPage(1); }} className="w-72" aria-label="Loại thao tác">
        <option value="">Mọi thao tác</option>
        {Object.entries(AUDIT_ACTION_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
      </Select>
      <DataTable empty={q.isLoading ? "Đang tải…" : "Chưa có nhật ký."} head={<><Th /><Th>Thời điểm</Th><Th>Thao tác</Th><Th>Người làm</Th><Th>Người duyệt</Th><Th>Lý do</Th></>}>
        {(q.data?.items ?? []).flatMap((r) => [
          <tr key={r.log_id} className="cursor-pointer hover:bg-page" onClick={() => setOpen(open === r.log_id ? null : r.log_id)}>
            <Td>{open === r.log_id ? <ChevronDown className="size-4" /> : <ChevronRight className="size-4" />}</Td>
            <Td className="whitespace-nowrap">{formatDateTime(r.timestamp)}</Td>
            <Td className="font-medium">{AUDIT_ACTION_LABEL[r.action_type] ?? r.action_type}</Td>
            <Td>{r.actor ?? "—"}</Td><Td>{r.approver ?? "—"}</Td><Td className="max-w-xs truncate">{r.reason ?? ""}</Td>
          </tr>,
          open === r.log_id && (
            <tr key={`${r.log_id}-d`}><Td /><td colSpan={5} className="px-3 pb-3">
              <div className="grid gap-2 text-xs md:grid-cols-2">
                <pre className="overflow-x-auto rounded bg-page p-2"><b>Trước:</b> {JSON.stringify(r.before_value, null, 1)}</pre>
                <pre className="overflow-x-auto rounded bg-page p-2"><b>Sau:</b> {JSON.stringify(r.after_value, null, 1)}</pre>
              </div>
            </td></tr>
          ),
        ])}
      </DataTable>
      <div className="flex items-center gap-2">
        <Button size="sm" variant="ghost" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>Trang trước</Button>
        <span className="text-sm text-muted">Trang {page} / {pages}</span>
        <Button size="sm" variant="ghost" disabled={page >= pages} onClick={() => setPage((p) => p + 1)}>Trang sau</Button>
      </div>
    </div>
  );
}

/** Phân hệ Chạy bàn (điện thoại) — S02a Bàn của tôi, S02b Việc cần làm, S02d Chi tiết bàn, S02e Nhận ca (UC-02, UC-05, UC-06).
 * Ghi món S02c ở Giai đoạn 6; giao ca ở Giai đoạn 10. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, BellRing, BrushCleaning, CheckCircle2, ChefHat, ClipboardCheck, LogIn, UtensilsCrossed } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { toast } from "sonner";
import { api, ApiError } from "@/shared/apiClient";
import { formatDuration, formatTime } from "@/shared/format";
import { TABLE_STATUS_LABEL } from "@/shared/labels";
import { TABLE_MAP_KEY, useTableMap, type MapTable, type Priority } from "@/shared/tables/api";
import { FloorView } from "@/shared/tables/FloorView";
import { TablePanel } from "@/shared/tables/TableActions";
import { Button } from "@/shared/ui/button";
import { cn } from "@/shared/ui/cn";
import { safeGet, safeSet } from "@/shared/auth/deviceId";
import { useAlerts, type OrderDetail } from "@/shared/orders/api";
import { useTableReady } from "@/shared/billing/api";
import { OrderItemsList } from "./OrderItems";
import { PaymentActions } from "./PaymentActions";

/** Bàn thuộc khu được phân của tôi (hoặc toàn quán). */
function useMyTables(all = false) {
  const map = useTableMap();
  const mine = map.data?.my_area_ids ?? [];
  const tables = (map.data?.tables ?? []).filter((t) => all || mine.includes(t.area_id));
  const areaNames = (map.data?.areas ?? []).filter((a) => mine.includes(a.area_id)).map((a) => a.area_name);
  return { map, tables, mine, areaNames };
}

function NotReceivedBanner() {
  return (
    <Link to="/waiter/shift" className="mx-3 mt-3 flex items-center gap-3 rounded-xl bg-amber-50 p-3 text-sm text-amber-900">
      <LogIn className="size-5 shrink-0" /> <span className="flex-1">Bạn chưa nhận ca — chưa nhận được thông báo món xong của khu.</span>
      <span className="font-semibold underline">Nhận ca</span>
    </Link>
  );
}

// ================================================================ S02a — Bàn của tôi
export function WaiterTablesPage() {
  const [all, setAll] = useState(false);
  const navigate = useNavigate();
  const { map, tables, mine, areaNames } = useMyTables(all);
  const urgent = tables.filter((t) => t.priority === "RED").length;
  if (map.isLoading) return <p className="p-4 text-muted">Đang tải…</p>;
  const noArea = mine.length === 0;
  return (
    <div>
      {!noArea && !map.data?.shift_received && <NotReceivedBanner />}
      <div className="flex items-center justify-between px-3 pb-2 pt-3">
        <div>
          <h1 className="text-lg font-bold">{all ? "Toàn quán" : areaNames.join(" · ") || "Bàn của tôi"}</h1>
          <p className="text-sm text-muted">{map.data?.shift?.shift_name ?? "Ngoài ca"} · {tables.length} bàn{urgent ? ` · ${urgent} việc gấp` : ""}</p>
        </div>
        <Button variant="secondary" size="sm" onClick={() => setAll((v) => !v)}>{all ? "Khu của tôi" : "Xem toàn quán"}</Button>
      </div>
      {noArea && !all ? (
        <p className="m-3 rounded-xl bg-page p-4 text-center text-sm text-muted">
          Bạn chưa được phân khu trong ca này. Liên hệ Quản lý.
        </p>
      ) : (
        <div className="px-3">
          <FloorView tables={tables} size="M" onSelect={(t) => navigate(`/waiter/table/${t.table_id}`)} />
        </div>
      )}
    </div>
  );
}

// ================================================================ S02b — Việc cần làm (3 mức ưu tiên NV12)
const PRIORITY_UI: Record<Priority, { label: string; tone: string; dot: string }> = {
  RED: { label: "GẤP", tone: "border-red-200 bg-red-50", dot: "bg-danger" },
  YELLOW: { label: "CẦN GHI MÓN", tone: "border-amber-200 bg-amber-50", dot: "bg-warning" },
  GREEN: { label: "NHẮC BẾP", tone: "border-emerald-200 bg-emerald-50", dot: "bg-success" },
};
const SNOOZE_KEY = "rtsms.snoozed_reminders";
const ORDER: Priority[] = ["RED", "YELLOW", "GREEN"];

export function WaiterTasksPage() {
  const { map, tables } = useMyTables();
  const [snoozed, setSnoozed] = useState<Record<number, number>>(() => {
    try { return JSON.parse(safeGet(SNOOZE_KEY) ?? "{}"); } catch { return {}; }
  });
  const now = Date.now();
  const tasks = tables
    .filter((t) => t.priority && !(t.priority === "GREEN" && (snoozed[t.table_id] ?? 0) > now))
    .sort((a, b) => ORDER.indexOf(a.priority!) - ORDER.indexOf(b.priority!));
  const qc = useQueryClient();
  const ready = useTableReady();
  const serveAllReady = async (t: MapTable) => {
    try {
      const o = await api.get<OrderDetail>(`/orders/${t.order!.order_id}`);
      const ids = o.tickets.flatMap((x) => x.items).filter((i) => i.item_status === "SAN_SANG").map((i) => i.order_item_id);
      if (ids.length) await api.patch("/order-items/serve", { order_item_ids: ids });
      toast.success(`Bàn ${t.table_number}: đã bưng ${ids.length} món`);
    } catch (e) {
      toast.error((e as ApiError).message);
    } finally {
      void qc.invalidateQueries({ queryKey: TABLE_MAP_KEY });
    }
  };
  const snooze = (t: MapTable) => {
    const next = { ...snoozed, [t.table_id]: now + 10 * 60_000 };
    setSnoozed(next);
    safeSet(SNOOZE_KEY, JSON.stringify(next));
    toast.success(`Đã ghi nhận nhắc bếp cho bàn ${t.table_number}`);
  };
  return (
    <div className="space-y-3 p-3">
      {!map.data?.shift_received && (map.data?.my_area_ids?.length ?? 0) > 0 && <NotReceivedBanner />}
      <h1 className="text-lg font-bold">Việc cần làm</h1>
      {tasks.length === 0 && (
        <p className="flex flex-col items-center gap-2 rounded-xl bg-surface p-8 text-center text-muted">
          <CheckCircle2 className="size-10 text-success" /> Khu của bạn đang ổn — chưa có việc cần xử lý.
        </p>
      )}
      {ORDER.map((p) => {
        const group = tasks.filter((t) => t.priority === p);
        if (!group.length) return null;
        return (
          <section key={p} className="space-y-2">
            <h2 className="flex items-center gap-2 text-sm font-bold"><span className={cn("size-3 rounded-full", PRIORITY_UI[p].dot)} />{PRIORITY_UI[p].label}</h2>
            {group.map((t) => (
              <article key={t.table_id} className={cn("rounded-xl border p-3", PRIORITY_UI[p].tone)}>
                <p className="font-bold">{t.table_number} <span className="font-normal text-muted">· {t.order ? `${t.order.guest_count} khách · ${formatDuration(t.order.minutes_seated)}` : TABLE_STATUS_LABEL[t.status]}</span></p>
                <p className="mb-3 text-sm">{t.priority_reason}</p>
                {p === "YELLOW" && t.status === "CHO_DON" && (
                  <Button block size="lg" variant="success" disabled={ready.isPending}
                    onClick={() => ready.mutate({ tableId: t.table_id, label: t.table_number })}><BrushCleaning /> Đã dọn xong — bàn trống</Button>
                )}
                {p === "YELLOW" && t.status !== "CHO_DON" && <Button block size="lg" asChild><Link to={`/waiter/table/${t.table_id}/order`}><UtensilsCrossed /> Ghi món</Link></Button>}
                {p === "GREEN" && <Button block size="lg" variant="secondary" onClick={() => snooze(t)}><ChefHat /> Đã nhắc bếp & báo khách</Button>}
                {p === "RED" && t.order && t.order.ready_items > 0 && (
                  <Button block size="lg" variant="danger" onClick={() => void serveAllReady(t)}><CheckCircle2 /> Đã bưng ra bàn</Button>
                )}
                {p === "RED" && !(t.order && t.order.ready_items > 0) && (
                  <Button block size="lg" variant="danger" asChild><Link to={`/waiter/table/${t.table_id}`}><BellRing /> Xử lý ngay</Link></Button>
                )}
              </article>
            ))}
          </section>
        );
      })}
    </div>
  );
}

export function WaiterNotificationsPage() {
  const { alerts, markRead } = useAlerts();
  useEffect(() => markRead(), [alerts.length, markRead]);
  return (
    <div className="space-y-2 p-3">
      <h1 className="text-lg font-bold">Thông báo</h1>
      {alerts.length === 0 && <p className="rounded-xl bg-surface p-6 text-center text-muted">Chưa có thông báo nào trong phiên này.</p>}
      {alerts.map((a) => (
        <Link key={a.at} to={`/waiter/table/${a.table_id}`} className="block rounded-xl border border-line bg-surface p-3">
          <p className="font-semibold">{a.message}</p>
          <p className="text-xs text-muted">{new Date(a.at).toLocaleTimeString("vi-VN", { hour12: false })}</p>
        </Link>
      ))}
    </div>
  );
}

// ================================================================ S02d — Chi tiết bàn
export function WaiterTableDetailPage() {
  const { tableId } = useParams();
  const map = useTableMap();
  const tables = map.data?.tables ?? [];
  const table = tables.find((t) => t.table_id === Number(tableId));
  return (
    <div className="p-3">
      <Button variant="ghost" size="sm" asChild className="mb-2"><Link to="/waiter/tables"><ArrowLeft /> Bàn của tôi</Link></Button>
      {!table ? <p className="text-muted">{map.isLoading ? "Đang tải…" : "Không tìm thấy bàn."}</p> : (
        <div className="rounded-2xl bg-surface p-4">
          <TablePanel table={table} tables={tables} orderLink={`/waiter/table/${table.table_id}/order`}
            extra={<PaymentActions table={table} groupLabel={tables.filter((t) => table.order && t.order?.order_id === table.order.order_id)
              .map((t) => t.table_number).join(" + ") || table.table_number} />} />
          {table.order && <div className="mt-5"><OrderItemsList orderId={table.order.order_id} tableId={table.table_id} /></div>}
        </div>
      )}
    </div>
  );
}

export { WaiterOrderPage } from "./OrderPage";

// ================================================================ S02e — Nhận ca / Giao ca
interface ReceiveInfo {
  shift: { shift_id: number; shift_name: string; start_time: string; end_time: string; status: string } | null;
  received: boolean;
  areas: {
    area_id: number; area_name: string; table_count: number; handover_status: string;
    busy_tables: { table_id: number; table_number: string; status: string; guest_count: number | null; opened_at: string | null }[];
    handover_note: { from: string; created_at: string; pending_items_summary: string | null; special_notes: string | null } | null;
  }[];
}

export function WaiterShiftPage() {
  const [params] = useSearchParams();
  const qc = useQueryClient();
  const info = useQuery({ queryKey: ["shift", "receive-info"], queryFn: () => api.get<ReceiveInfo>("/shifts/current/receive-info") });
  const receive = useMutation({
    mutationFn: (shiftId: number) => api.post<ReceiveInfo>(`/shifts/${shiftId}/receive`),
    onSuccess: (data) => {
      qc.setQueryData(["shift", "receive-info"], data);
      void qc.invalidateQueries({ queryKey: TABLE_MAP_KEY });
      toast.success("Đã nhận ca — bạn sẽ nhận thông báo món xong của khu mình");
    },
    onError: (e) => toast.error((e as ApiError).message),
  });
  const d = info.data;
  const busy = useMemo(() => d?.areas.reduce((s, a) => s + a.busy_tables.length, 0) ?? 0, [d]);
  if (params.get("tab") === "handover") return <HandoverView info={d} loading={info.isLoading} />;
  if (info.isLoading) return <p className="p-4 text-muted">Đang tải…</p>;
  if (!d?.shift) return <p className="m-3 rounded-xl bg-page p-4 text-center text-muted">Hiện không có ca làm việc nào đang mở.</p>;
  return (
    <div className="space-y-3 p-3">
      <h1 className="text-lg font-bold">Nhận ca</h1>
      <p className="text-sm text-muted">{d.shift.shift_name} · {formatTime(d.shift.start_time)}–{formatTime(d.shift.end_time)}</p>
      {d.areas.length === 0 ? (
        <p className="rounded-xl bg-page p-4 text-center text-sm text-muted">Bạn chưa được phân khu trong ca này. Liên hệ Quản lý.</p>
      ) : d.areas.map((a) => (
        <section key={a.area_id} className="rounded-xl border border-line bg-surface p-3">
          <p className="font-bold">{a.area_name} <span className="font-normal text-muted">· {a.table_count} bàn</span></p>
          {a.busy_tables.length > 0 ? (
            <ul className="mt-2 space-y-1 text-sm">
              {a.busy_tables.map((t) => (
                <li key={t.table_id} className="flex justify-between">
                  <span className="font-semibold">{t.table_number}</span>
                  <span className="text-muted">{TABLE_STATUS_LABEL[t.status as keyof typeof TABLE_STATUS_LABEL]}{t.guest_count ? ` · ${t.guest_count} khách` : ""}</span>
                </li>
              ))}
            </ul>
          ) : <p className="mt-1 text-sm text-muted">Chưa có bàn nào có khách.</p>}
          {a.handover_note && (
            <div className="mt-3 rounded-lg bg-amber-50 p-2 text-sm text-amber-900">
              <p className="font-semibold"><ClipboardCheck className="mr-1 inline size-4" />Bàn giao từ {a.handover_note.from}</p>
              {a.handover_note.pending_items_summary && <p>{a.handover_note.pending_items_summary}</p>}
              {a.handover_note.special_notes && <p className="italic">{a.handover_note.special_notes}</p>}
            </div>
          )}
        </section>
      ))}
      {d.areas.length > 0 && (
        d.received ? (
          <p className="flex items-center justify-center gap-2 rounded-xl bg-emerald-50 p-4 font-semibold text-success"><CheckCircle2 /> Đã nhận ca</p>
        ) : (
          <Button block size="xl" disabled={receive.isPending} onClick={() => receive.mutate(d.shift!.shift_id)}>
            <LogIn /> Nhận ca{busy ? ` (${busy} bàn đang phục vụ)` : ""}
          </Button>
        )
      )}
    </div>
  );
}


/** S02e — Giao ca khu vực (UC-03): liệt kê bàn còn mở, ghi chú món chờ & lưu ý cho ca sau. */
function HandoverView({ info, loading }: { info?: ReceiveInfo; loading: boolean }) {
  const qc = useQueryClient();
  const [pending, setPending] = useState<Record<number, string>>({});
  const [notes, setNotes] = useState<Record<number, string>>({});
  const send = useMutation({
    mutationFn: (v: { shiftId: number; areaId: number }) => api.post(`/shifts/${v.shiftId}/handover-notes`,
      { area_id: v.areaId, pending_items_summary: pending[v.areaId] || null, special_notes: notes[v.areaId] || null }),
    onSuccess: () => { toast.success("Đã gửi bàn giao — ca sau sẽ thấy khi nhận ca"); void qc.invalidateQueries({ queryKey: ["shift", "receive-info"] }); },
    onError: (e) => toast.error((e as ApiError).message),
  });
  if (loading) return <p className="p-4 text-muted">Đang tải…</p>;
  if (!info?.shift || info.areas.length === 0) return <p className="m-3 rounded-xl bg-page p-4 text-center text-muted">Bạn không có khu nào cần giao ca.</p>;
  return (
    <div className="space-y-3 p-3">
      <h1 className="text-lg font-bold">Giao ca</h1>
      {info.areas.map((a) => (
        <section key={a.area_id} className="space-y-2 rounded-xl border border-line bg-surface p-3">
          <p className="font-bold">{a.area_name}</p>
          <p className="text-sm text-muted">{a.busy_tables.length ? `Bàn còn mở: ${a.busy_tables.map((t) => t.table_number).join(", ")}` : "Không còn bàn nào mở."}</p>
          {a.handover_status === "HANDED_OVER" ? (
            <p className="flex items-center gap-2 font-semibold text-success"><CheckCircle2 className="size-5" /> Đã giao ca</p>
          ) : (
            <>
              <textarea value={pending[a.area_id] ?? ""} onChange={(e) => setPending((p) => ({ ...p, [a.area_id]: e.target.value }))} rows={2} maxLength={2000}
                placeholder="Món còn chờ / việc dở (vd: A03 còn 1 lẩu chưa ra)" aria-label={`Món còn chờ khu ${a.area_name}`}
                className="w-full rounded-lg border border-line p-2 text-base" />
              <textarea value={notes[a.area_id] ?? ""} onChange={(e) => setNotes((p) => ({ ...p, [a.area_id]: e.target.value }))} rows={2} maxLength={2000}
                placeholder="Lưu ý cho ca sau (khách quen, yêu cầu đặc biệt…)" aria-label={`Lưu ý khu ${a.area_name}`}
                className="w-full rounded-lg border border-line p-2 text-base" />
              <Button block size="lg" disabled={send.isPending} onClick={() => send.mutate({ shiftId: info.shift!.shift_id, areaId: a.area_id })}>
                <ClipboardCheck /> Gửi bàn giao
              </Button>
            </>
          )}
        </section>
      ))}
    </div>
  );
}

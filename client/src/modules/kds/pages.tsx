/** Phân hệ KDS (UC-13): S03a Bếp — phiếu theo bàn, chạm từng món; S03b Quầy bia — gộp theo đồ uống, gạch theo bàn. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Flame, StickyNote } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { api, ApiError } from "@/shared/apiClient";
import { normalizeVi } from "@/shared/format";
import { useSetAvailability } from "@/shared/incidents/api";
import { useMenu } from "@/shared/orders/api";
import { KDS_ITEM_STATUS_LABEL, type OrderItemStatus } from "@/shared/labels";
import { cn } from "@/shared/ui/cn";
import { wsClient } from "@/shared/wsClient";

type Station = "KITCHEN" | "BEER_BAR";
interface KdsItem { order_item_id: number; name: string; quantity: number; special_note: string | null; item_status: OrderItemStatus }
interface KdsTicket {
  ticket_id: number; ticket_number: string; order_id: number; ticket_type: string; priority_level: string;
  table_number: string; sent_at: string; waited_minutes: number; items: KdsItem[];
}
interface DrinkTable { order_id: number; table_number: string; quantity: number; order_item_ids: number[]; sent_at: string; waited_minutes: number }
interface QueueBase { station_id: Station; server_time: string; all_day_totals: { name: string; quantity: number }[] }
interface TicketQueue extends QueueBase { view: "ticket"; tickets: KdsTicket[] }
interface AggregateQueue extends QueueBase {
  view: "aggregate";
  drinks: { menu_item_id: number; name: string; total: number; tables: DrinkTable[] }[];
  notes: { table_number: string; name: string; note: string }[];
}
interface Thresholds { kds_warn_yellow_min: number; kds_warn_red_min: number }

const queueKey = (s: Station) => ["kds", s] as const;
const REFRESH_EVENTS = ["kds.ticket_new", "kds.item_updated", "kds.table_changed", "item.ready_alert", "menu.out_of_stock"];

function useQueue<T>(station: Station, view: "ticket" | "aggregate") {
  const qc = useQueryClient();
  useEffect(() => {
    const refresh = () => void qc.invalidateQueries({ queryKey: queueKey(station) });
    const offs = REFRESH_EVENTS.map((e) => wsClient.on(e, refresh));
    return () => offs.forEach((o) => o());
  }, [qc, station]);
  return useQuery({
    queryKey: queueKey(station),
    queryFn: () => api.get<T>(`/kds/stations/${station}/queue?view=${view}`),
    refetchInterval: 30_000, // dự phòng khi lỡ sự kiện
  });
}

function useThresholds(): Thresholds {
  const q = useQuery({ queryKey: ["config", "kds"], queryFn: () => api.get<Thresholds>("/admin/system-configs"), staleTime: 10 * 60_000 });
  return q.data ?? { kds_warn_yellow_min: 10, kds_warn_red_min: 20 };
}

/** Số phút chờ tính theo giờ máy chủ (bù lệch đồng hồ thiết bị), tự cập nhật mỗi 15 giây. */
function useWaited(serverTime: string | undefined) {
  const [now, setNow] = useState(() => Date.now());
  const offset = useRef(0);
  useEffect(() => {
    if (serverTime) offset.current = new Date(serverTime).getTime() - Date.now();
  }, [serverTime]);
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 15_000);
    return () => clearInterval(t);
  }, []);
  return (sentAt: string) => Math.max(0, Math.floor((now + offset.current - new Date(sentAt).getTime()) / 60_000));
}

const waitTone = (min: number, t: Thresholds) =>
  min >= t.kds_warn_red_min ? "bg-kds-late text-white" : min >= t.kds_warn_yellow_min ? "bg-kds-warn text-slate-900" : "bg-white/10 text-kds-ink";

/** Tiếng "bíp" ngắn khi có phiếu mới / món bị hủy (Web Audio — không cần tệp âm thanh). */
function beep(times = 1) {
  try {
    const Ctx = window.AudioContext ?? (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    const ctx = new Ctx();
    for (let k = 0; k < times; k++) {
      const o = ctx.createOscillator();
      const g = ctx.createGain();
      o.frequency.value = 880;
      g.gain.value = 0.15;
      o.connect(g).connect(ctx.destination);
      o.start(ctx.currentTime + k * 0.25);
      o.stop(ctx.currentTime + k * 0.25 + 0.15);
    }
    setTimeout(() => void ctx.close(), 1000);
  } catch { /* trình duyệt chặn âm thanh khi chưa chạm màn hình */ }
}

function useSetStatus(station: Station) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (v: { ids: number[]; target: "DANG_CHUAN_BI" | "SAN_SANG" }) =>
      v.ids.length === 1
        ? api.patch(`/kds/items/${v.ids[0]}/status`, { target_status: v.target })
        : api.patch("/kds/items/status", { order_item_ids: v.ids, target_status: v.target }),
    onError: (e) => toast.error((e as ApiError).message),
    onSettled: () => void qc.invalidateQueries({ queryKey: queueKey(station) }),
  });
}

/** UC-12 — Báo hết / mở bán lại món của trạm (khóa gọi món trên mọi máy Chạy bàn). */
function StockPanel({ station }: { station: Station }) {
  const menu = useMenu();
  const set = useSetAvailability();
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [confirm, setConfirm] = useState<{ id: number; name: string } | null>(null);
  const mine = (menu.data ?? []).filter((m) => m.station_id === station);
  const out = mine.filter((m) => m.availability_status === "OUT_OF_STOCK");
  const shown = mine.filter((m) => !q || normalizeVi(m.name).includes(normalizeVi(q)));
  return (
    <div className="mt-4 border-t border-white/10 pt-3">
      <h2 className="mb-2 text-sm font-semibold uppercase tracking-wide text-slate-400">Món tạm hết</h2>
      {out.length === 0 && <p className="text-sm text-slate-400">Không có.</p>}
      <ul className="mb-2 space-y-1">
        {out.map((m) => (
          <li key={m.menu_item_id} className="flex items-center justify-between gap-2">
            <span className="truncate text-kds-late">{m.name}</span>
            <button type="button" onClick={() => set.mutate({ id: m.menu_item_id, name: m.name, status: "AVAILABLE" })}
              className="h-11 rounded-lg bg-white/10 px-3 text-sm font-semibold">Có lại</button>
          </li>
        ))}
      </ul>
      <button type="button" onClick={() => setOpen(true)} className="h-12 w-full rounded-lg border border-white/20 font-semibold">Báo hết món…</button>
      {open && (
        <div className="fixed inset-0 z-40 flex items-center justify-center bg-black/60 p-4" role="dialog" aria-label="Báo hết món">
          <div className="flex max-h-[85dvh] w-full max-w-lg flex-col rounded-2xl bg-kds-card p-4">
            <div className="mb-3 flex items-center gap-2">
              <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Tìm món…" aria-label="Tìm món"
                className="h-12 flex-1 rounded-lg bg-white/10 px-3 text-lg outline-none" />
              <button type="button" onClick={() => setOpen(false)} className="h-12 rounded-lg px-4 font-semibold hover:bg-white/10">Đóng</button>
            </div>
            <ul className="flex-1 space-y-1 overflow-y-auto">
              {shown.map((m) => {
                const isOut = m.availability_status === "OUT_OF_STOCK";
                return (
                  <li key={m.menu_item_id}>
                    <button type="button" onClick={() => (isOut ? set.mutate({ id: m.menu_item_id, name: m.name, status: "AVAILABLE" }) : setConfirm({ id: m.menu_item_id, name: m.name }))}
                      className={cn("flex min-h-12 w-full items-center justify-between rounded-lg px-3 text-left text-lg", isOut ? "bg-kds-late/20 text-kds-late" : "hover:bg-white/10")}>
                      <span>{m.name}</span><span className="text-sm font-semibold">{isOut ? "Đang hết — chạm để mở bán" : "Báo hết"}</span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </div>
        </div>
      )}
      {confirm && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4" role="alertdialog" aria-label="Xác nhận báo hết">
          <div className="w-full max-w-sm rounded-2xl bg-kds-card p-5 text-center">
            <p className="mb-1 text-xl font-bold">Báo hết {confirm.name}?</p>
            <p className="mb-4 text-sm text-slate-300">Các phiếu đang chờ món này sẽ bị gạch, Chạy bàn được báo để mời khách đổi món.</p>
            <div className="grid grid-cols-2 gap-2">
              <button type="button" onClick={() => setConfirm(null)} className="h-14 rounded-lg bg-white/10 font-semibold">Quay lại</button>
              <button type="button" onClick={() => { set.mutate({ id: confirm.id, name: confirm.name, status: "OUT_OF_STOCK" }); setConfirm(null); }}
                className="h-14 rounded-lg bg-kds-late font-bold text-white">Báo hết</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function AllDay({ totals, station }: { totals: { name: string; quantity: number }[]; station: Station }) {
  return (
    <aside className="w-full shrink-0 rounded-xl bg-kds-card p-4 lg:w-64">
      <h2 className="mb-2 text-sm font-semibold uppercase tracking-wide text-slate-400">Tổng cần làm</h2>
      {totals.length === 0 && <p className="text-slate-400">Không còn món chờ.</p>}
      <ul className="space-y-1">
        {totals.map((t) => (
          <li key={t.name} className="flex justify-between gap-2 text-lg">
            <span className="truncate">{t.name}</span><span className="tabular font-bold">{t.quantity}</span>
          </li>
        ))}
      </ul>
      <StockPanel station={station} />
    </aside>
  );
}

function useNewTicketBeep() {
  useEffect(() => {
    const a = wsClient.on("kds.ticket_new", () => beep(1));
    const b = wsClient.on("kds.item_updated", (p: Record<string, unknown>) => {
      if (p.action === "CANCELLED") {
        beep(3);
        toast.warning(`Bàn ${p.table_number}: HỦY ${p.name}`);
      } else if (p.action === "MODIFIED") {
        beep(2);
        toast.info(`Bàn ${p.table_number}: ${p.name} đổi thành ${p.quantity}`);
      }
    });
    return () => { a(); b(); };
  }, []);
}

// ================================================================ S03a — Bếp
const ITEM_TONE: Partial<Record<OrderItemStatus, string>> = {
  CHO_CHE_BIEN: "border-white/20 bg-transparent",
  DANG_CHUAN_BI: "border-kds-warn bg-kds-warn/15",
  DA_HUY: "border-kds-late bg-kds-late/20 line-through",
};

export function KdsKitchenPage() {
  const q = useQueue<TicketQueue>("KITCHEN", "ticket");
  const th = useThresholds();
  const waited = useWaited(q.data?.server_time);
  const set = useSetStatus("KITCHEN");
  const [seen, setSeen] = useState<Set<number>>(new Set());
  useNewTicketBeep();

  const tickets = (q.data?.tickets ?? [])
    .map((t) => ({ ...t, items: t.items.filter((i) => !(i.item_status === "DA_HUY" && seen.has(i.order_item_id))) }))
    .filter((t) => t.items.length > 0);

  const tapItem = (i: KdsItem) => {
    if (i.item_status === "DA_HUY") return setSeen((s) => new Set(s).add(i.order_item_id));
    set.mutate({ ids: [i.order_item_id], target: i.item_status === "CHO_CHE_BIEN" ? "DANG_CHUAN_BI" : "SAN_SANG" });
  };

  if (q.isLoading) return <p className="p-10 text-center text-xl text-slate-400">Đang tải phiếu…</p>;
  return (
    <div className="flex flex-col gap-4 p-4 lg:flex-row">
      <section className="grid flex-1 auto-rows-min gap-4 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4" aria-label="Phiếu đang chờ">
        {tickets.length === 0 && <p className="col-span-full p-10 text-center text-2xl text-slate-400">Chưa có phiếu nào — bếp đang rảnh.</p>}
        {tickets.map((t) => {
          const min = waited(t.sent_at);
          const live = t.items.filter((i) => i.item_status !== "DA_HUY");
          const waiting = live.filter((i) => i.item_status === "CHO_CHE_BIEN");
          return (
            <article key={t.ticket_id} className="flex flex-col overflow-hidden rounded-xl bg-kds-card">
              <header className={cn("flex items-center gap-2 px-4 py-2", waitTone(min, th))}>
                <span className="text-2xl font-extrabold">{t.table_number}</span>
                {t.ticket_type === "REMAKE_0VND" && <span className="rounded bg-white/20 px-1.5 text-xs font-bold">LÀM LẠI – ƯU TIÊN</span>}
                {t.priority_level !== "NORMAL" && <Flame className="size-5" aria-label="Ưu tiên" />}
                <span className="ml-auto text-sm opacity-80">{t.ticket_number}</span>
                <span className="tabular text-lg font-bold">{min}′</span>
              </header>
              <ul className="flex-1 space-y-2 p-3">
                {t.items.map((i) => (
                  <li key={i.order_item_id}>
                    <button type="button" onClick={() => tapItem(i)} disabled={set.isPending}
                      className={cn("flex w-full items-start gap-3 rounded-lg border-2 px-3 py-2 text-left", ITEM_TONE[i.item_status])}>
                      <span className="tabular text-2xl font-extrabold">{i.quantity}</span>
                      <span className="min-w-0 flex-1">
                        <span className="block text-xl font-semibold">{i.name}</span>
                        {i.special_note && <span className="block text-base font-semibold text-amber-300">{i.special_note}</span>}
                      </span>
                      <span className="shrink-0 text-sm font-semibold text-slate-300">
                        {i.item_status === "DA_HUY" ? "Đã thấy" : KDS_ITEM_STATUS_LABEL[i.item_status]}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
              {live.length > 0 && (
                <footer className="grid grid-cols-2 gap-2 p-3 pt-0">
                  <button type="button" disabled={!waiting.length || set.isPending}
                    onClick={() => set.mutate({ ids: waiting.map((i) => i.order_item_id), target: "DANG_CHUAN_BI" })}
                    className="h-14 rounded-lg bg-kds-warn text-lg font-bold text-slate-900 disabled:opacity-30">LÀM</button>
                  <button type="button" disabled={set.isPending}
                    onClick={() => set.mutate({ ids: live.map((i) => i.order_item_id), target: "SAN_SANG" })}
                    className="flex h-14 items-center justify-center gap-1 rounded-lg bg-kds-ok text-lg font-bold text-white disabled:opacity-30">
                    <Check className="size-5" /> XONG
                  </button>
                </footer>
              )}
            </article>
          );
        })}
      </section>
      <AllDay totals={q.data?.all_day_totals ?? []} station="KITCHEN" />
    </div>
  );
}

// ================================================================ S03b — Quầy bia
export function KdsBarPage() {
  const q = useQueue<AggregateQueue>("BEER_BAR", "aggregate");
  const th = useThresholds();
  const waited = useWaited(q.data?.server_time);
  const set = useSetStatus("BEER_BAR");
  useNewTicketBeep();
  const drinks = q.data?.drinks ?? [];

  if (q.isLoading) return <p className="p-10 text-center text-xl text-slate-400">Đang tải đồ uống…</p>;
  return (
    <div className="flex flex-col gap-4 p-4 lg:flex-row">
      <section className="flex-1 space-y-3" aria-label="Đồ uống cần rót">
        {drinks.length === 0 && <p className="p-10 text-center text-2xl text-slate-400">Không còn đồ uống nào chờ rót.</p>}
        {drinks.map((d) => (
          <article key={d.menu_item_id} className="flex flex-wrap items-center gap-3 rounded-xl bg-kds-card p-3">
            <div className="w-48 shrink-0">
              <p className="text-xl font-bold">{d.name}</p>
              <p className="text-slate-400">Tổng <span className="tabular text-2xl font-extrabold text-kds-ink">{d.total}</span></p>
            </div>
            <div className="flex flex-1 flex-wrap gap-2">
              {d.tables.map((t) => {
                const min = waited(t.sent_at);
                return (
                  <button key={t.order_id} type="button" disabled={set.isPending}
                    onClick={() => set.mutate({ ids: t.order_item_ids, target: "SAN_SANG" })}
                    aria-label={`Đã rót ${t.quantity} ${d.name} cho bàn ${t.table_number}`}
                    className={cn("flex h-16 min-w-28 flex-col items-center justify-center rounded-lg px-3 font-bold", waitTone(min, th))}>
                    <span className="text-lg">{t.table_number} × {t.quantity}</span>
                    <span className="tabular text-xs opacity-80">{min} phút</span>
                  </button>
                );
              })}
            </div>
            <button type="button" disabled={set.isPending}
              onClick={() => set.mutate({ ids: d.tables.flatMap((t) => t.order_item_ids), target: "SAN_SANG" })}
              className="flex h-16 items-center gap-1 rounded-lg bg-kds-ok px-4 text-lg font-bold text-white">
              <Check className="size-5" /> Rót hết
            </button>
          </article>
        ))}
        {(q.data?.notes.length ?? 0) > 0 && (
          <section className="rounded-xl border border-amber-400/40 p-3">
            <h2 className="mb-1 flex items-center gap-2 font-semibold text-amber-300"><StickyNote className="size-4" /> Ghi chú</h2>
            <ul className="space-y-1">
              {q.data!.notes.map((n, k) => <li key={k}><b>{n.table_number}</b> · {n.name}: <span className="text-amber-300">{n.note}</span></li>)}
            </ul>
          </section>
        )}
      </section>
      <AllDay totals={q.data?.all_day_totals ?? []} station="BEER_BAR" />
    </div>
  );
}

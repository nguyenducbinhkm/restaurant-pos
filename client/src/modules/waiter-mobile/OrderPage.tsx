/** S02c — Ghi món nhanh (UC-08): tìm không dấu, hàng "Gọi nhiều", "Thêm như lượt trước", giỏ trượt từ dưới lên,
 * ghi chú nhanh, gửi kèm khóa chống trùng; giỏ lưu trên máy và tự gửi lại khi có mạng (NFR-REL-02/04). */
import { ArrowLeft, ChevronDown, ChevronUp, Minus, Plus, RotateCcw, Search, Send } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { toast } from "sonner";
import { ApiError } from "@/shared/apiClient";
import { formatVnd, normalizeVi } from "@/shared/format";
import { sendCart, useCart, useMenu, useOrder, type MenuRow } from "@/shared/orders/api";
import { useTableMap } from "@/shared/tables/api";
import { Button } from "@/shared/ui/button";
import { cn } from "@/shared/ui/cn";
import { Input } from "@/shared/ui/input";
import { MenuThumb } from "@/shared/ui/MenuThumb";
import { MoneyText } from "@/shared/ui/MoneyText";
import { useConnection } from "@/shared/wsClient";
import { useQueryClient } from "@tanstack/react-query";

const QUICK_NOTES = ["Ít cay", "Không hành", "Thêm đá", "Ít đá", "Lên trước", "Mang ra sau"];

export function WaiterOrderPage() {
  const { tableId } = useParams();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const map = useTableMap();
  const table = map.data?.tables.find((t) => t.table_id === Number(tableId));
  const orderId = table?.order?.order_id ?? 0;
  const order = useOrder(orderId || null);
  const menu = useMenu();
  const cart = useCart((s) => s.carts[orderId]);
  const { add, setQty, setNote, setPending, clear } = useCart.getState();
  const [q, setQ] = useState("");
  const [cat, setCat] = useState<number | "quick">("quick");
  const [open, setOpen] = useState(false);
  const [sending, setSending] = useState(false);
  const online = useConnection((s) => s.browserOnline && s.status === "online");
  const retried = useRef(false);

  const items = menu.data ?? [];
  const cats = useMemo(() => [...new Map(items.map((m) => [m.category_id, m.category_name])).entries()], [items]);
  const quick = items.filter((m) => m.is_quick_pick);
  const shown = q.trim()
    ? items.filter((m) => normalizeVi(m.name).includes(normalizeVi(q)) || m.item_code.toLowerCase().includes(q.toLowerCase()))
    : cat === "quick" ? quick : items.filter((m) => m.category_id === cat);
  const lines = cart?.lines ?? [];
  const count = lines.reduce((s, l) => s + l.quantity, 0);
  const total = lines.reduce((s, l) => s + l.quantity * l.price, 0);
  const lastTicket = order.data?.tickets.filter((t) => t.ticket_type !== "REMAKE_0VND").at(-1);
  const round = (order.data?.tickets.length ?? 0) + 1;

  const doSend = async () => {
    if (!orderId || !lines.length) return;
    setSending(true);
    try {
      const res = await sendCart(orderId);
      const kitchen = res.items.filter((i) => i.station_id === "KITCHEN").length;
      const bar = res.items.length - kitchen;
      clear(orderId);
      toast.success(`Đã gửi ${res.ticket_number}: ${kitchen ? `${kitchen} món bếp` : ""}${kitchen && bar ? ", " : ""}${bar ? `${bar} đồ uống quầy bia` : ""}`);
      void qc.invalidateQueries({ queryKey: ["orders"] });
      navigate(`/waiter/table/${tableId}`);
    } catch (e) {
      const err = e as ApiError;
      if (err.code === "ERR_NETWORK") {
        setPending(orderId, true);
        toast.warning("Mất kết nối — giỏ đã lưu, sẽ tự gửi khi có mạng.");
      } else if (err.code === "ERR_MENU_OUT_OF_STOCK") {
        const ids = (err.details.menu_item_ids as number[]) ?? [];
        lines.forEach((l, i) => ids.includes(l.menu_item_id) && setQty(orderId, i, 0));
        toast.error(err.message);
      } else toast.error(err.message);
    } finally {
      setSending(false);
    }
  };

  // Có mạng trở lại ⇒ tự gửi lại đúng 1 lần với cùng khóa chống trùng
  useEffect(() => {
    if (online && cart?.pending && !sending && !retried.current) {
      retried.current = true;
      setPending(orderId, false);
      void doSend();
    }
    if (!cart?.pending) retried.current = false;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [online, cart?.pending]);

  if (!table) return <p className="p-4 text-muted">{map.isLoading ? "Đang tải…" : "Không tìm thấy bàn."}</p>;
  if (!table.order) return <p className="p-4 text-muted">Bàn {table.table_number} chưa có khách — hãy xếp khách trước.</p>;

  const addItem = (m: MenuRow) => {
    if (m.availability_status === "OUT_OF_STOCK") return toast.error(`${m.name} đang hết`);
    add(orderId, m);
  };
  const repeatLast = () => {
    if (!lastTicket) return;
    const avail = new Map(items.map((m) => [m.menu_item_id, m]));
    let n = 0;
    for (const it of lastTicket.items) {
      const m = avail.get(it.menu_item_id);
      if (it.item_status === "DA_HUY" || !m || m.availability_status === "OUT_OF_STOCK") continue;
      add(orderId, m, it.quantity, it.special_note ?? "");
      n++;
    }
    toast.success(n ? `Đã thêm ${n} món của ${lastTicket.ticket_number} vào giỏ` : "Không có món nào còn bán");
    setOpen(true);
  };

  return (
    <div className="pb-24">
      <div className="sticky top-14 z-10 space-y-2 border-b border-line bg-page px-3 pb-2 pt-2">
        <div className="flex items-center gap-2">
          <Button variant="ghost" size="icon" asChild><Link to={`/waiter/table/${tableId}`} aria-label="Quay lại"><ArrowLeft /></Link></Button>
          <h1 className="flex-1 text-lg font-bold">{table.table_number} · Lượt {round}</h1>
          {cart?.pending && <span className="rounded bg-amber-100 px-2 py-1 text-xs font-semibold text-amber-900">Chờ gửi lại</span>}
        </div>
        <div className="relative">
          <Search className="pointer-events-none absolute left-3 top-3 size-5 text-muted" />
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Tìm món (gõ không dấu)…" className="pl-10" aria-label="Tìm món" />
        </div>
        {!q && (
          <div className="flex gap-2 overflow-x-auto pb-1">
            {[{ id: "quick" as const, name: "Gọi nhiều" }, ...cats.map(([id, name]) => ({ id, name }))].map((c) => (
              <button key={c.id} type="button" onClick={() => setCat(c.id)}
                className={cn("touch-target shrink-0 rounded-full border px-4 text-sm font-semibold",
                  cat === c.id ? "border-brand bg-brand text-white" : "border-line bg-surface")}>{c.name}</button>
            ))}
          </div>
        )}
      </div>

      {lastTicket && !q && cat === "quick" && (
        <div className="px-3 pt-3">
          <Button variant="secondary" block onClick={repeatLast}><RotateCcw /> Thêm như lượt trước ({lastTicket.ticket_number})</Button>
        </div>
      )}
      <ul className="divide-y divide-line px-3">
        {shown.map((m) => {
          const inCart = lines.filter((l) => l.menu_item_id === m.menu_item_id).reduce((s, l) => s + l.quantity, 0);
          const out = m.availability_status === "OUT_OF_STOCK";
          return (
            <li key={m.menu_item_id} className={cn("flex items-center gap-3 py-2", out && "opacity-50")}>
              <MenuThumb id={m.menu_item_id} imageUrl={m.image_url} name={m.name} />
              <button type="button" className="min-h-12 flex-1 text-left" onClick={() => addItem(m)} disabled={out}>
                <span className="block font-semibold">{m.name}</span>
                <span className="text-sm text-muted">{out ? "Hết món" : `${formatVnd(m.current_price)} / ${m.unit}`}</span>
              </button>
              {inCart > 0 && <span className="tabular rounded-full bg-brand-tint px-2 py-0.5 text-sm font-bold text-brand-hover">{inCart}</span>}
              <Button size="icon" onClick={() => addItem(m)} disabled={out} aria-label={`Thêm ${m.name}`}><Plus /></Button>
            </li>
          );
        })}
        {shown.length === 0 && <li className="py-8 text-center text-muted">Không tìm thấy món.</li>}
      </ul>

      {/* Giỏ món trượt từ dưới lên */}
      <div className="safe-bottom fixed bottom-16 left-1/2 z-20 w-full max-w-md -translate-x-1/2 border-t border-line bg-surface shadow-[0_-4px_16px_rgba(0,0,0,0.08)]">
        <button type="button" onClick={() => setOpen((v) => !v)} className="flex h-12 w-full items-center gap-2 px-4 text-left font-semibold" aria-expanded={open}>
          {open ? <ChevronDown className="size-5" /> : <ChevronUp className="size-5" />}
          Giỏ: {count} phần · <MoneyText value={total} />
        </button>
        {open && (
          <div className="max-h-[55vh] space-y-3 overflow-y-auto px-4 pb-3">
            {lines.length === 0 && <p className="py-4 text-center text-sm text-muted">Chưa chọn món nào.</p>}
            {lines.map((l, i) => (
              <div key={`${l.menu_item_id}-${i}`} className="rounded-xl border border-line p-2">
                <div className="flex items-center gap-2">
                  <span className="flex-1 font-semibold">{l.name}</span>
                  <Button variant="secondary" size="icon" onClick={() => setQty(orderId, i, l.quantity - 1)} aria-label="Bớt"><Minus /></Button>
                  <span className="tabular w-8 text-center text-lg font-bold">{l.quantity}</span>
                  <Button variant="secondary" size="icon" onClick={() => setQty(orderId, i, l.quantity + 1)} aria-label="Thêm"><Plus /></Button>
                </div>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {QUICK_NOTES.map((n) => {
                    const on = l.note.split(", ").includes(n);
                    return (
                      <button key={n} type="button" onClick={() => setNote(orderId, i, (on ? l.note.split(", ").filter((x) => x !== n) : [...l.note.split(", ").filter(Boolean), n]).join(", "))}
                        className={cn("h-9 rounded-full border px-3 text-xs font-semibold", on ? "border-brand bg-brand-tint text-brand-hover" : "border-line")}>{n}</button>
                    );
                  })}
                </div>
              </div>
            ))}
          </div>
        )}
        <div className="px-4 pb-3">
          <Button block size="xl" disabled={!lines.length || sending} onClick={doSend}>
            <Send /> {sending ? "Đang gửi…" : online ? "Gửi bếp" : "Gửi khi có mạng"}
          </Button>
        </div>
      </div>
    </div>
  );
}

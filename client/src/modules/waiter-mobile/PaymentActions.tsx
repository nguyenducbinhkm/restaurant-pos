/** S02d — Nút theo trạng thái bàn: Kiểm đồ & tính tiền (UC-14), Giải phóng bàn / Dọn xong (UC-07). */
import { BrushCleaning, DoorOpen, Hourglass, Minus, Plus, ReceiptText, TriangleAlert, UtensilsCrossed } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { useReleaseTable, useRequestPayment, useTableReady } from "@/shared/billing/api";
import { INCIDENT_TYPE_LABEL, useReportIncident, type IncidentType } from "@/shared/incidents/api";
import { ITEM_STATUS_LABEL } from "@/shared/labels";
import { useMenu, useOrder } from "@/shared/orders/api";
import type { MapTable } from "@/shared/tables/api";
import { Button } from "@/shared/ui/button";
import { cn } from "@/shared/ui/cn";
import { Dialog, DialogContent } from "@/shared/ui/dialog";
import { Checkbox } from "@/shared/ui/form";
import { Input } from "@/shared/ui/input";
import { MoneyText } from "@/shared/ui/MoneyText";

export function PaymentActions({ table, groupLabel }: { table: MapTable; groupLabel: string }) {
  const o = table.order;
  const [checkout, setCheckout] = useState(false);
  const [releasing, setReleasing] = useState(false);
  const [incident, setIncident] = useState(false);
  const ready = useTableReady();

  if (table.status === "CHO_DON") {
    return (
      <Button size="lg" variant="success" disabled={ready.isPending}
        onClick={() => ready.mutate({ tableId: table.table_id, label: table.table_number })}>
        <BrushCleaning /> Đã dọn xong — bàn trống
      </Button>
    );
  }
  if (!o) return null;
  if (o.status === "PAID") {
    return (
      <>
        <Button size="lg" variant="danger" onClick={() => setReleasing(true)}><DoorOpen /> Giải phóng bàn</Button>
        {releasing && <ReleaseDialog table={table} label={groupLabel} onClose={() => setReleasing(false)} />}
      </>
    );
  }
  if (o.status === "WAITING_PAYMENT") {
    return (
      <>
        <p className="flex items-center gap-2 rounded-lg bg-amber-50 p-3 text-sm font-semibold text-amber-900">
          <Hourglass className="size-4" /> Đang chờ Thu ngân tính tiền
        </p>
        <Button size="lg" variant="secondary" asChild>
          <Link to={`/waiter/table/${table.table_id}/order`}><UtensilsCrossed /> Khách gọi thêm</Link>
        </Button>
      </>
    );
  }
  return (
    <>
      <Button size="lg" variant="secondary" onClick={() => setCheckout(true)}><ReceiptText /> Kiểm đồ & tính tiền</Button>
      <Button size="lg" variant="ghost" className="text-danger" onClick={() => setIncident(true)}><TriangleAlert /> Báo sự cố</Button>
      {checkout && <CheckoutDialog orderId={o.order_id} label={groupLabel} onClose={() => setCheckout(false)} />}
      {incident && <IncidentDialog orderId={o.order_id} label={groupLabel} onClose={() => setIncident(false)} />}
    </>
  );
}

const TYPES = Object.entries(INCIDENT_TYPE_LABEL) as [IncidentType, string][];

/** UC-11 — Báo sự cố: nhẹ ⇒ bếp làm lại ngay (0đ, ưu tiên); nghiêm trọng ⇒ mời Quản lý. */
function IncidentDialog({ orderId, label, onClose }: { orderId: number; label: string; onClose: () => void }) {
  const order = useOrder(orderId);
  const report = useReportIncident();
  const [itemId, setItemId] = useState<number | null>(null);
  const [type, setType] = useState<IncidentType>("POOR_QUALITY");
  const [severity, setSeverity] = useState<"MINOR" | "SERIOUS">("MINOR");
  const [note, setNote] = useState("");
  const items = (order.data?.tickets ?? []).flatMap((t) => t.items).filter((i) => i.item_status === "DA_PHUC_VU" || i.item_status === "SAN_SANG");
  const ok = severity === "SERIOUS" || itemId !== null;
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogContent title={`Báo sự cố bàn ${label}`}>
        <div className="space-y-3">
          <div>
            <p className="mb-1 text-sm font-semibold">Loại sự cố</p>
            <div className="flex flex-wrap gap-1.5">
              {TYPES.map(([k, v]) => (
                <button key={k} type="button" onClick={() => setType(k)}
                  className={cn("h-10 rounded-full border px-3 text-sm font-semibold", type === k ? "border-brand bg-brand-tint text-brand-hover" : "border-line")}>{v}</button>
              ))}
            </div>
          </div>
          <div>
            <p className="mb-1 text-sm font-semibold">Món gặp sự cố {severity === "SERIOUS" && <span className="font-normal text-muted">(không bắt buộc)</span>}</p>
            <div className="max-h-48 space-y-1 overflow-y-auto">
              {items.length === 0 && <p className="text-sm text-muted">Chưa có món nào đã ra.</p>}
              {items.map((i) => (
                <button key={i.order_item_id} type="button" onClick={() => setItemId(itemId === i.order_item_id ? null : i.order_item_id)}
                  className={cn("flex min-h-11 w-full items-center justify-between rounded-lg border px-3 text-left text-sm",
                    itemId === i.order_item_id ? "border-brand bg-brand-tint" : "border-line")}>
                  <span>{i.quantity} × {i.name}</span>
                </button>
              ))}
            </div>
          </div>
          <div className="grid grid-cols-2 gap-2" role="radiogroup" aria-label="Mức độ">
            {([["MINOR", "Nhẹ — làm lại món", "Bếp làm lại ngay, không tính tiền"], ["SERIOUS", "Nghiêm trọng", "Mời Quản lý xử lý"]] as const).map(([k, t, d]) => (
              <button key={k} type="button" role="radio" aria-checked={severity === k} onClick={() => setSeverity(k)}
                className={cn("rounded-xl border-2 p-2 text-left", severity === k ? (k === "SERIOUS" ? "border-danger bg-red-50" : "border-brand bg-brand-tint") : "border-line")}>
                <span className="block text-sm font-bold">{t}</span><span className="text-xs text-muted">{d}</span>
              </button>
            ))}
          </div>
          <Input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Mô tả thêm (không bắt buộc)" aria-label="Mô tả sự cố" maxLength={500} />
        </div>
        <Button className="mt-4" block size="lg" variant={severity === "SERIOUS" ? "danger" : "primary"} disabled={!ok || report.isPending}
          onClick={() => report.mutate({ order_id: orderId, order_item_id: itemId, incident_type: type, severity, description: note || undefined }, { onSuccess: onClose })}>
          {severity === "MINOR" ? "Gửi bếp làm lại" : "Mời Quản lý xử lý"}
        </Button>
      </DialogContent>
    </Dialog>
  );
}

function CheckoutDialog({ orderId, label, onClose }: { orderId: number; label: string; onClose: () => void }) {
  const order = useOrder(orderId);
  const menu = useMenu();
  const req = useRequestPayment();
  const [returns, setReturns] = useState<Record<number, number>>({});
  const [cancel, setCancel] = useState<Set<number>>(new Set());
  const sealed = new Set((menu.data ?? []).filter((m) => m.is_sealed_packaged).map((m) => m.menu_item_id));
  const items = order.data?.tickets.flatMap((t) => t.items) ?? [];
  const bottles = items.filter((i) => i.item_status === "DA_PHUC_VU" && sealed.has(i.menu_item_id) && i.quantity > i.returned_sealed_qty);
  const waiting = items.filter((i) => i.item_status === "CHO_CHE_BIEN");
  const cooking = items.filter((i) => i.item_status === "DANG_CHUAN_BI");
  const total = items.reduce((s, i) => s + i.line_total, 0)
    - bottles.reduce((s, i) => s + (returns[i.order_item_id] ?? 0) * i.locked_unit_price, 0)
    - waiting.filter((i) => cancel.has(i.order_item_id)).reduce((s, i) => s + i.line_total, 0);
  const blocked = cooking.length > 0 || waiting.some((i) => !cancel.has(i.order_item_id));

  const submit = () => req.mutate({
    orderId, label,
    body: { returns: Object.entries(returns).filter(([, q]) => q > 0).map(([id, q]) => ({ order_item_id: Number(id), quantity: q })),
      cancel_item_ids: [...cancel] },
  }, { onSuccess: onClose });

  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogContent title={`Kiểm đồ bàn ${label}`} description="Đếm chai/lon khách chưa mở để trả lại, bỏ món chưa ra rồi gửi Thu ngân.">
        <div className="max-h-[60vh] space-y-4 overflow-y-auto">
          {bottles.length > 0 && (
            <section>
              <h3 className="mb-1 text-sm font-semibold">Trả lại nguyên nắp</h3>
              <ul className="divide-y divide-line rounded-xl border border-line">
                {bottles.map((i) => {
                  const max = i.quantity - i.returned_sealed_qty;
                  const q = returns[i.order_item_id] ?? 0;
                  const set = (n: number) => setReturns((r) => ({ ...r, [i.order_item_id]: Math.max(0, Math.min(max, n)) }));
                  return (
                    <li key={i.order_item_id} className="flex items-center gap-2 px-3 py-2">
                      <span className="flex-1 text-sm">{i.name} <span className="text-muted">(đã mang {max})</span></span>
                      <Button size="icon" variant="secondary" aria-label="Bớt" onClick={() => set(q - 1)}><Minus /></Button>
                      <span className="tabular w-6 text-center font-bold">{q}</span>
                      <Button size="icon" variant="secondary" aria-label="Thêm" onClick={() => set(q + 1)}><Plus /></Button>
                    </li>
                  );
                })}
              </ul>
            </section>
          )}
          {waiting.length > 0 && (
            <section>
              <h3 className="mb-1 text-sm font-semibold">Món chưa ra — khách không lấy nữa?</h3>
              <div className="space-y-1 rounded-xl border border-line p-3">
                {waiting.map((i) => (
                  <Checkbox key={i.order_item_id} label={`${i.quantity} × ${i.name}`} checked={cancel.has(i.order_item_id)}
                    onChange={(e) => setCancel((s) => { const n = new Set(s); if (e.target.checked) n.add(i.order_item_id); else n.delete(i.order_item_id); return n; })} />
                ))}
              </div>
            </section>
          )}
          {cooking.length > 0 && (
            <p className="rounded-lg bg-amber-50 p-3 text-sm text-amber-900">
              Bếp đang làm: {cooking.map((i) => `${i.quantity} ${i.name}`).join(", ")} — chờ món xong rồi mới tính tiền ({ITEM_STATUS_LABEL.DANG_CHUAN_BI.toLowerCase()}).
            </p>
          )}
          <p className="flex justify-between rounded-xl bg-page p-3 font-semibold"><span>Tạm tính (chưa VAT)</span><MoneyText value={total} /></p>
        </div>
        <Button className="mt-4" block size="lg" disabled={blocked || req.isPending || !order.data} onClick={submit}>
          <ReceiptText /> Gửi yêu cầu thanh toán
        </Button>
        {blocked && waiting.length > 0 && cooking.length === 0 && (
          <p className="mt-2 text-center text-xs text-muted">Đánh dấu bỏ các món chưa ra, hoặc chờ bếp làm xong.</p>
        )}
      </DialogContent>
    </Dialog>
  );
}

function ReleaseDialog({ table, label, onClose }: { table: MapTable; label: string; onClose: () => void }) {
  const release = useReleaseTable();
  const [lost, setLost] = useState(false);
  const [note, setNote] = useState("");
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogContent title={`Giải phóng bàn ${label}?`} description="Khách đã thanh toán và rời bàn. Bàn chuyển sang chờ dọn.">
        <Checkbox label="Khách để quên đồ" hint="Thu ngân sẽ được báo để giữ hộ" checked={lost} onChange={(e) => setLost(e.target.checked)} />
        {lost && <Input className="mt-2" value={note} onChange={(e) => setNote(e.target.value)} placeholder="Đồ gì? (vd: ví da, ô)" aria-label="Đồ để quên" maxLength={200} />}
        <Button className="mt-4" block size="lg" variant="danger" disabled={release.isPending}
          onClick={() => release.mutate({ tableId: table.table_id, label, has_lost_items: lost, lost_note: note }, { onSuccess: onClose })}>
          Giải phóng bàn
        </Button>
      </DialogContent>
    </Dialog>
  );
}

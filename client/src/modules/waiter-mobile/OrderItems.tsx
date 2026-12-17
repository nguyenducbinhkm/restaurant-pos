/** S02d — Danh sách món của bàn theo lượt gọi: hủy / sửa món còn chờ (UC-10), xác nhận đã bưng (UC-09). */
import { Ban, CheckCheck, Pencil } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { formatTime } from "@/shared/format";
import { ITEM_STATUS_LABEL } from "@/shared/labels";
import { useCancelItem, useModifyItem, useOrder, useServe, type OrderItemRow } from "@/shared/orders/api";
import { GuestCountPicker } from "@/shared/tables/TableActions";
import { Button } from "@/shared/ui/button";
import { cn } from "@/shared/ui/cn";
import { ConfirmDialog } from "@/shared/ui/ConfirmDialog";
import { Dialog, DialogContent } from "@/shared/ui/dialog";
import { MoneyText } from "@/shared/ui/MoneyText";

const TONE: Record<string, string> = {
  CHO_CHE_BIEN: "bg-slate-100 text-slate-700",
  DANG_CHUAN_BI: "bg-amber-100 text-amber-800",
  SAN_SANG: "bg-red-100 text-red-700",
  DA_PHUC_VU: "bg-emerald-50 text-emerald-700",
  DA_HUY: "bg-slate-100 text-slate-400 line-through",
  TAM_HET: "bg-red-100 text-red-700",
};

export function OrderItemsList({ orderId, tableId }: { orderId: number; tableId?: number }) {
  const order = useOrder(orderId);
  const serve = useServe();
  const cancel = useCancelItem();
  const modify = useModifyItem();
  const [cancelling, setCancelling] = useState<OrderItemRow | null>(null);
  const [editing, setEditing] = useState<OrderItemRow | null>(null);
  const [qty, setQty] = useState(1);
  const d = order.data;
  if (!d) return <p className="text-sm text-muted">{order.isLoading ? "Đang tải món…" : ""}</p>;
  const ready = d.tickets.flatMap((t) => t.items).filter((i) => i.item_status === "SAN_SANG");
  if (d.tickets.length === 0) return <p className="rounded-xl bg-page p-4 text-center text-sm text-muted">Chưa gọi món nào.</p>;
  return (
    <div className="space-y-3">
      {ready.length > 0 && (
        <Button block size="lg" variant="danger" disabled={serve.isPending} onClick={() => serve.mutate(ready.map((i) => i.order_item_id))}>
          <CheckCheck /> Đã bưng {ready.length} món xong ra bàn
        </Button>
      )}
      {d.tickets.map((t) => (
        <section key={t.ticket_id} className="rounded-xl border border-line">
          <p className="flex justify-between border-b border-line px-3 py-2 text-sm text-muted">
            <span className="font-semibold text-ink">{t.ticket_number}{t.ticket_type === "REMAKE_0VND" ? " · Làm lại" : ""}</span>
            <span>{formatTime(t.sent_at)}{t.created_by ? ` · ${t.created_by}` : ""}</span>
          </p>
          <ul className="divide-y divide-line">
            {t.items.map((i) => (
              <li key={i.order_item_id} className="flex items-center gap-2 px-3 py-2">
                <div className="min-w-0 flex-1">
                  <p className={cn("font-medium", i.item_status === "DA_HUY" && "text-muted line-through")}>{i.quantity} × {i.name}</p>
                  {i.returned_sealed_qty > 0 && <p className="text-xs text-muted">Khách trả lại {i.returned_sealed_qty} (nguyên nắp)</p>}
                  {i.special_note && <p className="text-xs text-amber-700">{i.special_note}</p>}
                  <span className={cn("mt-1 inline-block rounded px-1.5 py-0.5 text-xs font-semibold", TONE[i.item_status])}>{ITEM_STATUS_LABEL[i.item_status]}</span>
                </div>
                <MoneyText value={i.line_total} className="text-sm" />
                {i.item_status === "CHO_CHE_BIEN" && (
                  <>
                    <Button variant="ghost" size="icon" aria-label={`Sửa số lượng ${i.name}`} onClick={() => { setEditing(i); setQty(i.quantity); }}><Pencil /></Button>
                    <Button variant="ghost" size="icon" className="text-danger" aria-label={`Hủy ${i.name}`} onClick={() => setCancelling(i)}><Ban /></Button>
                  </>
                )}
                {i.item_status === "TAM_HET" && (
                  <Button size="sm" variant="secondary" asChild><Link to={`/waiter/table/${tableId}/order`}>Đổi món</Link></Button>
                )}
                {i.item_status === "SAN_SANG" && (
                  <Button size="sm" variant="success" onClick={() => serve.mutate([i.order_item_id])}>Đã bưng</Button>
                )}
              </li>
            ))}
          </ul>
        </section>
      ))}
      <p className="flex justify-between px-1 font-semibold"><span>Tạm tính</span><MoneyText value={d.items_total} /></p>

      <ConfirmDialog open={Boolean(cancelling)} onOpenChange={(o) => !o && setCancelling(null)} tone="danger"
        title={`Hủy ${cancelling?.quantity} × ${cancelling?.name}?`} description="Chỉ hủy được khi bếp chưa bắt đầu làm."
        confirmLabel="Hủy món" onConfirm={async () => { await cancel.mutateAsync(cancelling!.order_item_id).catch(() => undefined); }} />
      <Dialog open={Boolean(editing)} onOpenChange={(o) => !o && setEditing(null)}>
        {editing && (
          <DialogContent title={`Sửa số lượng: ${editing.name}`}>
            <GuestCountPicker value={qty} onChange={setQty} />
            <Button className="mt-4" block size="lg" disabled={qty === editing.quantity || modify.isPending}
              onClick={() => modify.mutate({ id: editing.order_item_id, quantity: qty }, { onSettled: () => setEditing(null) })}>Lưu</Button>
          </DialogContent>
        )}
      </Dialog>
    </div>
  );
}

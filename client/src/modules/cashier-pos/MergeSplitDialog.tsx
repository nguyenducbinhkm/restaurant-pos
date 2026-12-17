/** S04b — Gộp nhiều bàn vào 1 hóa đơn / tách 2–4 hóa đơn con (UC-16). Nút xác nhận chỉ bật khi đã chia hết món. */
import { Minus, Plus } from "lucide-react";
import { useMemo, useState } from "react";
import { toast } from "sonner";
import { api, ApiError } from "@/shared/apiClient";
import type { InvoiceDetail, QueueRow } from "@/shared/billing/api";
import { formatVnd } from "@/shared/format";
import { Button } from "@/shared/ui/button";
import { cn } from "@/shared/ui/cn";
import { Dialog, DialogContent } from "@/shared/ui/dialog";
import { Checkbox } from "@/shared/ui/form";
import { MoneyText } from "@/shared/ui/MoneyText";

export function MergeDialog({ d, candidates, onDone, onClose }: {
  d: InvoiceDetail; candidates: QueueRow[]; onDone: (v: InvoiceDetail) => void; onClose: () => void;
}) {
  const [picked, setPicked] = useState<number[]>([]);
  const [busy, setBusy] = useState(false);
  const others = candidates.filter((c) => !d.order_ids.includes(c.order_id));
  const total = others.filter((c) => picked.includes(c.order_id)).reduce((s, c) => s + c.items_total, d.subtotal);
  const submit = async () => {
    setBusy(true);
    try {
      const r = await api.post<InvoiceDetail>("/invoices/merge-or-split", { mode: "MERGE", order_ids: [...d.order_ids, ...picked] });
      toast.success(`Đã gộp ${r.table_number} vào 1 hóa đơn`);
      onDone(r);
      onClose();
    } catch (e) { toast.error((e as ApiError).message); } finally { setBusy(false); }
  };
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogContent title={`Gộp thêm bàn vào ${d.table_number}`} description="Chọn các bàn cùng đoàn để thanh toán chung 1 hóa đơn.">
        {others.length === 0 && <p className="text-sm text-muted">Không có bàn nào khác đang ăn / chờ thanh toán.</p>}
        <div className="space-y-1">
          {others.map((c) => (
            <Checkbox key={c.order_id} label={`${c.table_number} — ${formatVnd(c.items_total)}`} hint={c.status === "WAITING_PAYMENT" ? "Chờ thanh toán" : "Đang ăn"}
              checked={picked.includes(c.order_id)} onChange={(e) => setPicked((p) => (e.target.checked ? [...p, c.order_id] : p.filter((x) => x !== c.order_id)))} />
          ))}
        </div>
        <p className="mt-3 flex justify-between rounded-lg bg-page p-3 font-semibold"><span>Tạm tính gộp (chưa VAT)</span><MoneyText value={total} /></p>
        <Button className="mt-3" block size="lg" disabled={!picked.length || busy} onClick={submit}>Gộp {picked.length + 1} bàn</Button>
      </DialogContent>
    </Dialog>
  );
}

export function SplitDialog({ d, onDone, onClose }: { d: InvoiceDetail; onDone: (v: InvoiceDetail) => void; onClose: () => void }) {
  const [n, setN] = useState(2);
  const [busy, setBusy] = useState(false);
  const [depositTo, setDepositTo] = useState(0);
  // alloc[lineIndex][childIndex] = số lượng
  const [alloc, setAlloc] = useState<number[][]>(() => d.lines.map((l) => [l.quantity, 0, 0, 0]));
  const set = (li: number, ci: number, v: number) =>
    setAlloc((a) => a.map((row, i) => (i === li ? row.map((x, j) => (j === ci ? Math.max(0, v) : x)) : row)));
  const moveOne = (li: number, ci: number, delta: number) => {
    const row = alloc[li];
    if (delta > 0) {
      const from = row.findIndex((x, j) => j !== ci && j < n && x > 0);   // lấy 1 phần từ hóa đơn khác
      if (from < 0) return;
      setAlloc((a) => a.map((r, i) => (i === li ? r.map((x, j) => (j === ci ? x + 1 : j === from ? x - 1 : x)) : r)));
    } else if (row[ci] > 0) {
      const to = ci === 0 ? 1 : 0;
      setAlloc((a) => a.map((r, i) => (i === li ? r.map((x, j) => (j === ci ? x - 1 : j === to ? x + 1 : x)) : r)));
    }
  };
  const even = () => setAlloc(d.lines.map((l) => Array.from({ length: 4 }, (_, j) => (j < n ? Math.floor(l.quantity / n) + (j < l.quantity % n ? 1 : 0) : 0))));
  const changeN = (k: number) => {
    setN(k);
    setAlloc((a) => a.map((row) => { const keep = row.slice(0, k); keep[0] += row.slice(k).reduce((s, x) => s + x, 0); return [...keep, ...Array(4 - k).fill(0)]; }));
    if (depositTo >= k) setDepositTo(0);
  };
  const totals = useMemo(() => Array.from({ length: n }, (_, j) =>
    d.lines.reduce((s, l, i) => s + Math.round((l.line_total * alloc[i][j]) / Math.max(1, l.quantity)), 0)), [alloc, n, d.lines]);
  const complete = d.lines.every((l, i) => alloc[i].slice(0, n).reduce((s, x) => s + x, 0) === l.quantity);
  const nonEmpty = Array.from({ length: n }, (_, j) => alloc.some((row) => row[j] > 0)).every(Boolean);

  const submit = async () => {
    setBusy(true);
    try {
      const groups = Array.from({ length: n }, (_, j) => d.lines.map((l, i) => ({ order_item_id: l.order_item_id, quantity: alloc[i][j] })).filter((x) => x.quantity > 0));
      const r = await api.post<InvoiceDetail>("/invoices/merge-or-split", { mode: "SPLIT", order_ids: d.order_ids, groups, deposit_group: d.deposit_deducted ? depositTo : null });
      toast.success(`Đã tách ${n} hóa đơn con`);
      onDone(r);
      onClose();
    } catch (e) { toast.error((e as ApiError).message); } finally { setBusy(false); }
  };
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogContent title={`Tách hóa đơn ${d.table_number}`} description="Chia từng món cho các hóa đơn con. Món nhiều phần dùng nút − / + để chuyển từng phần." className="max-w-4xl">
        <div className="mb-3 flex flex-wrap items-center gap-2">
          <span className="text-sm font-semibold">Số hóa đơn con:</span>
          {[2, 3, 4].map((k) => (
            <button key={k} type="button" onClick={() => changeN(k)} className={cn("h-10 w-12 rounded-lg border font-bold", n === k ? "border-brand bg-brand text-white" : "border-line")}>{k}</button>
          ))}
          <Button variant="secondary" size="sm" onClick={even}>Chia đều {n} phần</Button>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead><tr className="border-b border-line text-left"><th className="py-2">Món</th>
              {Array.from({ length: n }, (_, j) => <th key={j} className="px-2 py-2 text-center">HĐ {j + 1}</th>)}</tr></thead>
            <tbody>
              {d.lines.map((l, i) => {
                const sum = alloc[i].slice(0, n).reduce((s, x) => s + x, 0);
                return (
                  <tr key={l.line_id} className={cn("border-b border-line", sum !== l.quantity && "bg-red-50")}>
                    <td className="py-2">{l.item_name}<span className="block text-xs text-muted">{l.quantity} × {formatVnd(l.unit_price, false)}{sum !== l.quantity ? ` · đã chia ${sum}/${l.quantity}` : ""}</span></td>
                    {Array.from({ length: n }, (_, j) => (
                      <td key={j} className="px-1 py-1">
                        <div className="flex items-center justify-center gap-1">
                          <button type="button" aria-label={`Bớt ${l.item_name} ở hóa đơn ${j + 1}`} onClick={() => moveOne(i, j, -1)} className="flex size-9 items-center justify-center rounded-lg border border-line"><Minus className="size-4" /></button>
                          <input value={alloc[i][j]} inputMode="numeric" aria-label={`${l.item_name} — hóa đơn ${j + 1}`}
                            onChange={(e) => set(i, j, Number(e.target.value.replace(/\D/g, "") || 0))}
                            className="tabular h-9 w-10 rounded-lg border border-line text-center font-bold" />
                          <button type="button" aria-label={`Thêm ${l.item_name} vào hóa đơn ${j + 1}`} onClick={() => moveOne(i, j, 1)} className="flex size-9 items-center justify-center rounded-lg border border-line"><Plus className="size-4" /></button>
                        </div>
                      </td>
                    ))}
                  </tr>
                );
              })}
              <tr className="font-semibold"><td className="py-2">Tạm tính (chưa VAT)</td>
                {totals.map((t, j) => <td key={j} className="tabular px-2 text-center">{formatVnd(t, false)}</td>)}</tr>
              {d.deposit_deducted > 0 && (
                <tr><td className="py-2 text-emerald-800">Nhận trừ cọc {formatVnd(d.deposit_deducted)}</td>
                  {Array.from({ length: n }, (_, j) => (
                    <td key={j} className="text-center"><input type="radio" name="dep" aria-label={`Trừ cọc vào hóa đơn ${j + 1}`} checked={depositTo === j} onChange={() => setDepositTo(j)} className="size-5 accent-brand" /></td>
                  ))}</tr>
              )}
            </tbody>
          </table>
        </div>
        {!complete && <p className="mt-2 text-sm text-danger">Còn món chưa chia hết (dòng tô đỏ).</p>}
        {complete && !nonEmpty && <p className="mt-2 text-sm text-danger">Mỗi hóa đơn con cần ít nhất 1 món.</p>}
        <Button className="mt-3" block size="lg" disabled={!complete || !nonEmpty || busy} onClick={submit}>Tách {n} hóa đơn</Button>
      </DialogContent>
    </Dialog>
  );
}

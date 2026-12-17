/** S04d — Xác nhận tiền cọc (UC-04, tách nhiệm vụ: chỉ Thu ngân ghi nhận đã nhận tiền) & in phiếu BM-01. */
import { HandCoins, Search } from "lucide-react";
import { useState } from "react";
import { formatTime, formatVnd } from "@/shared/format";
import { useConfirmDeposit, useReservations, type Reservation } from "@/shared/reservations/api";
import { Button } from "@/shared/ui/button";
import { cn } from "@/shared/ui/cn";
import { Dialog, DialogContent } from "@/shared/ui/dialog";
import { DataTable, PageHeader, Td, Th } from "@/shared/ui/form";
import { Input } from "@/shared/ui/input";
import { MoneyText } from "@/shared/ui/MoneyText";
import { NumericKeypad } from "@/shared/ui/NumericKeypad";

export function CashierDepositsPage() {
  const [q, setQ] = useState("");
  const pending = useReservations({ deposit_pending: true });
  const search = useReservations({ q: q.trim() }, q.trim().length >= 3);
  const [picked, setPicked] = useState<Reservation | null>(null);
  const rows = q.trim().length >= 3 ? (search.data ?? []).filter((r) => r.status === "BOOKED" || r.status === "WAITING_ASSIGN") : pending.data ?? [];
  return (
    <div className="space-y-3 p-4">
      <PageHeader title="Xác nhận tiền cọc" subtitle="Chỉ bấm xác nhận khi đã cầm tiền mặt hoặc thấy tiền vào tài khoản" />
      <div className="relative w-80">
        <Search className="pointer-events-none absolute left-3 top-3 size-5 text-muted" />
        <Input value={q} onChange={(e) => setQ(e.target.value)} className="pl-10" placeholder="Tìm theo SĐT, tên, mã lịch…" aria-label="Tìm lịch đặt" />
      </div>
      <DataTable empty={pending.isLoading ? "Đang tải…" : "Không có lịch nào chờ nhận cọc."}
        head={<><Th>Giờ đến</Th><Th>Khách</Th><Th>Bàn</Th><Th>Cọc yêu cầu</Th><Th>Trạng thái cọc</Th><Th /></>}>
        {rows.map((r) => (
          <tr key={r.reservation_id}>
            <Td className="tabular font-semibold">{formatTime(r.arrival_time)}<span className="block text-xs font-normal text-muted">{new Date(r.arrival_time).toLocaleDateString("vi-VN")}</span></Td>
            <Td>{r.customer_name}<span className="block text-xs text-muted">{r.reservation_code} · {r.customer_phone}</span></Td>
            <Td>{r.tables.map((t) => t.table_number).join(" + ") || "Chưa gán"}</Td>
            <Td className="tabular">{r.requested_deposit ? formatVnd(r.requested_deposit) : "—"}</Td>
            <Td>{r.deposit ? <span className="text-success">Đã nhận {formatVnd(r.deposit.amount)}</span> : <span className="text-amber-800">Chưa nhận</span>}</Td>
            <Td>{!r.deposit && <Button size="sm" onClick={() => setPicked(r)}><HandCoins /> Nhận cọc</Button>}</Td>
          </tr>
        ))}
      </DataTable>
      {picked && <ConfirmDepositDialog r={picked} onClose={() => setPicked(null)} />}
    </div>
  );
}

function ConfirmDepositDialog({ r, onClose }: { r: Reservation; onClose: () => void }) {
  const confirm = useConfirmDeposit();
  const [amount, setAmount] = useState(String(r.requested_deposit || ""));
  const [method, setMethod] = useState<"CASH" | "VIETQR" | "CARD">("CASH");
  const n = Number(amount || 0);
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogContent title={`Nhận cọc — ${r.customer_name}`} description={`${r.reservation_code} · ${formatTime(r.arrival_time)} ${new Date(r.arrival_time).toLocaleDateString("vi-VN")} · ${r.party_size} khách`}>
        <div className="mb-3 grid grid-cols-3 gap-2" role="radiogroup" aria-label="Hình thức">
          {([["CASH", "Tiền mặt"], ["VIETQR", "Chuyển khoản"], ["CARD", "Thẻ"]] as const).map(([id, label]) => (
            <button key={id} type="button" role="radio" aria-checked={method === id} onClick={() => setMethod(id)}
              className={cn("h-12 rounded-lg border-2 text-sm font-bold", method === id ? "border-brand bg-brand-tint text-brand-hover" : "border-line")}>{label}</button>
          ))}
        </div>
        <p className="mb-2 flex justify-between rounded-lg bg-page p-3"><span>Số tiền cọc</span><MoneyText value={n} className="text-2xl font-extrabold" /></p>
        <NumericKeypad value={amount} onChange={setAmount}
          quickAmounts={[200_000, 300_000, 500_000, 1_000_000].map((a) => ({ label: `${a / 1000}k`, amount: a }))} />
        <Button className="mt-3" block size="xl" disabled={n <= 0 || confirm.isPending}
          onClick={() => confirm.mutate({ id: r.reservation_id, amount: n, method }, { onSuccess: onClose })}>
          <HandCoins /> Đã nhận {formatVnd(n)} — in phiếu BM-01
        </Button>
      </DialogContent>
    </Dialog>
  );
}

/** Trang xem trước bộ thành phần dùng chung (chỉ có ở môi trường dev: /dev/ui). */
import { useState } from "react";
import { toast } from "sonner";
import type { DiningTableStatus } from "@/shared/labels";
import { AreaTabs } from "@/shared/ui/AreaTabs";
import { Button } from "@/shared/ui/button";
import { ConfirmDialog } from "@/shared/ui/ConfirmDialog";
import { ConnectionDot } from "@/shared/ui/ConnectionDot";
import { MoneyText } from "@/shared/ui/MoneyText";
import { NumericKeypad, suggestCashAmounts } from "@/shared/ui/NumericKeypad";
import { TableTile } from "@/shared/ui/TableTile";

const SAMPLE: { n: string; s: DiningTableStatus; d: string; ready?: boolean; merged?: boolean; deposit?: boolean }[] = [
  { n: "A01", s: "TRONG", d: "4 chỗ" },
  { n: "A02", s: "TRONG", d: "Đặt 20:30" },
  { n: "A03", s: "CO_KHACH", d: "6kh · 1g05", ready: true, merged: true },
  { n: "A04", s: "DA_DAT", d: "19:00 · A.Hùng", deposit: true },
  { n: "A05", s: "CHO_THANH_TOAN", d: "2,18tr" },
  { n: "A06", s: "CHO_DON", d: "4p" },
];

export function UiKitPage() {
  const [area, setArea] = useState<number | "all">("all");
  const [cash, setCash] = useState("");
  const [open, setOpen] = useState(false);
  const due = 1_649_470;
  return (
    <main className="mx-auto max-w-5xl space-y-8 p-6">
      <h1 className="text-2xl font-bold">Bộ thành phần RTSMS v2</h1>
      <section className="space-y-3">
        <h2 className="font-semibold">Khu vực & ô bàn (5 trạng thái)</h2>
        <AreaTabs
          value={area}
          onChange={setArea}
          tabs={[
            { id: "all", name: "Tất cả" },
            { id: 1, name: "Trong nhà", occupied: 10, total: 12 },
            { id: 2, name: "Ngoài trời", occupied: 3, total: 8 },
            { id: 3, name: "VIP", occupied: 1, total: 4 },
          ]}
        />
        <div className="flex flex-wrap gap-3">
          {SAMPLE.map((t) => (
            <TableTile key={t.n} tableNumber={t.n} status={t.s} detail={t.d} hasReadyItems={t.ready} merged={t.merged} hasDeposit={t.deposit} />
          ))}
          <TableTile tableNumber="B01" status="TRONG" detail="Đang bận" disabled />
          <TableTile tableNumber="B02" status="TRONG" detail="Đã chọn" selected />
        </div>
      </section>
      <section className="space-y-3">
        <h2 className="font-semibold">Nút & thông báo</h2>
        <div className="flex flex-wrap items-center gap-3">
          <Button>Gửi bếp</Button>
          <Button variant="secondary">Gọi thêm</Button>
          <Button variant="success">Đã bưng ra bàn</Button>
          <Button variant="danger" onClick={() => setOpen(true)}>Hủy món</Button>
          <Button variant="ghost" onClick={() => toast.success("Đã gửi: 5 món bếp, 2 đồ uống quầy bia")}>Toast</Button>
          <ConnectionDot showLabel />
        </div>
        <ConfirmDialog
          open={open}
          onOpenChange={setOpen}
          title="Hủy món này?"
          description="Chỉ hủy được khi bếp chưa bắt đầu làm."
          confirmLabel="Hủy món"
          tone="danger"
          onConfirm={() => new Promise((r) => setTimeout(r, 600))}
        />
      </section>
      <section className="grid gap-6 md:grid-cols-2">
        <div className="space-y-2">
          <h2 className="font-semibold">Bàn phím số Thu ngân</h2>
          <p>
            Cần trả: <MoneyText value={due} className="font-bold" /> · Khách đưa:{" "}
            <MoneyText value={Number(cash || 0)} className="font-bold" /> · Tiền thừa:{" "}
            <MoneyText value={Math.max(0, Number(cash || 0) - due)} className="font-bold text-success" />
          </p>
          <NumericKeypad value={cash} onChange={setCash} quickAmounts={suggestCashAmounts(due)} />
        </div>
        <div className="space-y-2 rounded-2xl bg-kds-bg p-4 text-kds-ink">
          <h2 className="font-semibold">Màu KDS</h2>
          <div className="flex gap-2">
            <span className="rounded bg-kds-ok px-3 py-1 font-bold text-kds-bg">04:12</span>
            <span className="rounded bg-kds-warn px-3 py-1 font-bold text-kds-bg">14:30</span>
            <span className="rounded bg-kds-late px-3 py-1 font-bold">22:05</span>
          </div>
          <p className="text-2xl font-bold">2 × Chân gà sả tắc</p>
          <p className="font-semibold text-amber-300">Ghi chú: KHÔNG HÀNH</p>
        </div>
      </section>
    </main>
  );
}

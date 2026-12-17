/** S01c — Hộp thoại xếp khách, ghép bàn, chuyển bàn, tách bàn (UC-06) + bảng chi tiết bàn dùng chung. */
import { ArrowRightLeft, Combine, Minus, Plus, Split, UserPlus, Users, UtensilsCrossed } from "lucide-react";
import { useMemo, useState, type ReactNode } from "react";
import { Link } from "react-router";
import { formatDuration, formatTime } from "../format";
import { TABLE_STATUS_LABEL } from "../labels";
import { Button } from "../ui/button";
import { cn } from "../ui/cn";
import { ConfirmDialog } from "../ui/ConfirmDialog";
import { Dialog, DialogContent } from "../ui/dialog";
import { MoneyText } from "../ui/MoneyText";
import { isFree, useTableAction, type MapTable } from "./api";
import { FloorView } from "./FloorView";

// ------------------------------------------------------------------ chọn số khách
export function GuestCountPicker({ value, onChange }: { value: number; onChange: (n: number) => void }) {
  return (
    <div className="space-y-3">
      <div className="flex items-center justify-center gap-4">
        <Button variant="secondary" size="icon" onClick={() => onChange(Math.max(1, value - 1))} aria-label="Bớt 1 khách"><Minus /></Button>
        <span className="tabular w-16 text-center text-4xl font-bold" aria-live="polite">{value}</span>
        <Button variant="secondary" size="icon" onClick={() => onChange(Math.min(200, value + 1))} aria-label="Thêm 1 khách"><Plus /></Button>
      </div>
      <div className="grid grid-cols-6 gap-2">
        {[2, 4, 6, 8, 10, 12].map((n) => (
          <button key={n} type="button" onClick={() => onChange(n)}
            className={cn("h-11 rounded-lg border text-sm font-semibold", value === n ? "border-brand bg-brand-tint text-brand-hover" : "border-line")}>
            {n}
          </button>
        ))}
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ xếp khách vãng lai
export function AssignDialog({ table, onClose }: { table: MapTable; onClose: () => void }) {
  const [guests, setGuests] = useState(Math.min(table.capacity, 4));
  const action = useTableAction();
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent title={`Mở bàn ${table.table_number}`} description={`${table.capacity} chỗ`}>
        {table.reservation && (
          <p className="mb-3 rounded-lg bg-blue-50 p-3 text-sm text-blue-900">
            Bàn có khách đặt lúc {formatTime(table.reservation.arrival_time)} — lưu ý thời gian dùng bữa.
          </p>
        )}
        <p className="mb-2 text-sm font-medium">Số khách</p>
        <GuestCountPicker value={guests} onChange={setGuests} />
        {guests > table.capacity && <p className="mt-2 text-sm text-warning">Vượt sức chứa — nên ghép thêm bàn.</p>}
        <Button className="mt-5" block size="lg" disabled={action.isPending}
          onClick={() => action.mutate({ action: "ASSIGN_WALKIN", tables: [table], guest_count: guests }, { onSuccess: onClose })}>
          <UserPlus /> Mở bàn
        </Button>
      </DialogContent>
    </Dialog>
  );
}

// ------------------------------------------------------------------ ghép bàn
export function MergeDialog({ start, tables, onClose }: { start: MapTable; tables: MapTable[]; onClose: () => void }) {
  const orderId = start.order?.order_id ?? null;
  const groupTables = orderId ? tables.filter((t) => t.order?.order_id === orderId) : [];
  const [picked, setPicked] = useState<number[]>(orderId ? [] : [start.table_id]);
  const [guests, setGuests] = useState(start.order?.guest_count ?? 8);
  const action = useTableAction();
  const area = tables.filter((t) => t.area_id === start.area_id);
  const chosen = area.filter((t) => picked.includes(t.table_id));
  const capacity = [...groupTables, ...chosen].reduce((s, t) => s + t.capacity, 0);
  const toggle = (t: MapTable) => setPicked((p) => (p.includes(t.table_id) ? p.filter((i) => i !== t.table_id) : [...p, t.table_id]));
  const enough = orderId ? chosen.length >= 1 : chosen.length >= 2;
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-2xl" title={orderId ? `Ghép thêm bàn vào ${start.table_number}` : "Ghép bàn cho đoàn đông"}
        description="Chạm chọn các bàn trống liền kề cùng khu.">
        <FloorView tables={area} selectedIds={[...picked, ...groupTables.map((t) => t.table_id)]}
          isDisabled={(t) => !isFree(t) && !groupTables.some((g) => g.table_id === t.table_id)}
          onSelect={(t) => isFree(t) && toggle(t)} />
        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          <div>
            <p className="mb-2 text-sm font-medium">Tổng số khách</p>
            <GuestCountPicker value={guests} onChange={setGuests} />
          </div>
          <div className="rounded-lg bg-page p-3 text-sm">
            <p>Bàn: <b>{[...groupTables, ...chosen].map((t) => t.table_number).join(" + ") || "—"}</b></p>
            <p>Tổng sức chứa: <b className={capacity < guests ? "text-danger" : ""}>{capacity} chỗ</b></p>
            {!orderId && chosen[0] && <p className="text-muted">Bàn đại diện: {chosen[0].table_number}</p>}
          </div>
        </div>
        <Button className="mt-5" block size="lg" disabled={!enough || action.isPending}
          onClick={() => action.mutate({
            action: "MERGE", tables: orderId ? [start, ...chosen] : chosen, guest_count: guests,
            primary_table_id: orderId ? undefined : chosen[0]?.table_id,
          }, { onSuccess: onClose })}>
          <Combine /> {orderId ? "Ghép thêm" : "Ghép & mở bàn"}
        </Button>
      </DialogContent>
    </Dialog>
  );
}

// ------------------------------------------------------------------ chuyển bàn
export function MoveDialog({ table, tables, onClose }: { table: MapTable; tables: MapTable[]; onClose: () => void }) {
  const [target, setTarget] = useState<MapTable | null>(null);
  const [next, setNext] = useState<"TRONG" | "CHO_DON">("CHO_DON");
  const action = useTableAction();
  const free = useMemo(() => tables.filter(isFree), [tables]);
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-2xl" title={`Chuyển bàn ${table.table_number}`}
        description="Toàn bộ món đã gọi (kể cả món đang làm) và tiền cọc đi theo sang bàn mới.">
        <p className="mb-2 text-sm font-medium">Chọn bàn trống</p>
        <div className="max-h-72 overflow-y-auto">
          <FloorView tables={free} selectedIds={target ? [target.table_id] : []} onSelect={setTarget} />
        </div>
        <p className="mb-2 mt-4 text-sm font-medium">Bàn cũ sau khi chuyển</p>
        <div className="grid grid-cols-2 gap-2" role="radiogroup">
          {([["TRONG", "Trống (khách chưa dùng gì)"], ["CHO_DON", "Chờ dọn (đã bày đồ)"]] as const).map(([v, l]) => (
            <button key={v} type="button" role="radio" aria-checked={next === v} onClick={() => setNext(v)}
              className={cn("min-h-11 rounded-lg border px-3 text-sm font-semibold", next === v ? "border-brand bg-brand-tint text-brand-hover" : "border-line")}>
              {l}
            </button>
          ))}
        </div>
        <Button className="mt-5" block size="lg" disabled={!target || action.isPending}
          onClick={() => action.mutate({ action: "MOVE", tables: [table], target: target!, old_table_next_status: next }, { onSuccess: onClose })}>
          <ArrowRightLeft /> Chuyển sang {target?.table_number ?? "…"}
        </Button>
      </DialogContent>
    </Dialog>
  );
}

// ------------------------------------------------------------------ bảng chi tiết & nút thao tác hợp lệ theo trạng thái
type Dialogs = "assign" | "merge" | "move" | "split" | null;

export function TablePanel({
  table,
  tables,
  orderLink,
  extra,
}: {
  table: MapTable;
  tables: MapTable[];
  /** Đường dẫn ghi món (chỉ Chạy bàn). */
  orderLink?: string;
  extra?: ReactNode;
}) {
  const [dlg, setDlg] = useState<Dialogs>(null);
  const action = useTableAction();
  const o = table.order;
  const groupNumbers = o ? tables.filter((t) => t.order?.order_id === o.order_id).map((t) => t.table_number) : [];
  const canAssign = isFree(table);
  return (
    <div className="space-y-4">
      <div>
        <p className="text-3xl font-bold">{table.table_number}</p>
        <p className="text-sm text-muted">{TABLE_STATUS_LABEL[table.status]} · {table.capacity} chỗ{groupNumbers.length > 1 ? ` · Cụm ${groupNumbers.join(" + ")}` : ""}</p>
      </div>
      {o && (
        <dl className="grid grid-cols-2 gap-3 rounded-xl bg-page p-3 text-sm">
          <div><dt className="text-muted">Số khách</dt><dd className="font-semibold"><Users className="mr-1 inline size-4" />{o.guest_count}</dd></div>
          <div><dt className="text-muted">Đã ngồi</dt><dd className="font-semibold">{formatDuration(o.minutes_seated)}</dd></div>
          <div><dt className="text-muted">Tạm tính</dt><dd><MoneyText value={o.items_total} className="font-semibold" /></dd></div>
          <div><dt className="text-muted">Món chưa ra</dt><dd className="font-semibold">{o.pending_item_lines}</dd></div>
          {o.has_deposit && <div className="col-span-2 text-success">Có tiền đặt cọc — tự trừ khi thanh toán</div>}
        </dl>
      )}
      {table.reservation && (
        <p className={cn("rounded-lg p-3 text-sm", table.reservation.conflict ? "bg-red-50 text-red-800" : "bg-blue-50 text-blue-900")}>
          {table.reservation.conflict ? "⚠ " : ""}Khách đặt: <b>{table.reservation.customer_name}</b> · {table.reservation.party_size} khách · {formatTime(table.reservation.arrival_time)}
          {table.reservation.conflict && <><br />Bàn vẫn có khách — cần đổi bàn giữ dự phòng.</>}
        </p>
      )}
      {table.priority_reason && <p className="text-sm font-medium text-brand-hover">{table.priority_reason}</p>}

      <div className="grid gap-2">
        {orderLink && o && o.status === "OPEN" && (
          <Button asChild size="lg"><Link to={orderLink}><UtensilsCrossed /> {o.ticket_count ? "Gọi thêm" : "Ghi món"}</Link></Button>
        )}
        {canAssign && <Button size="lg" onClick={() => setDlg("assign")}><UserPlus /> Xếp khách</Button>}
        {(canAssign || (o && o.status === "OPEN")) && (
          <Button size="lg" variant="secondary" onClick={() => setDlg("merge")}><Combine /> {o ? "Ghép thêm bàn" : "Ghép bàn"}</Button>
        )}
        {o && o.status === "OPEN" && <Button size="lg" variant="secondary" onClick={() => setDlg("move")}><ArrowRightLeft /> Chuyển bàn</Button>}
        {o && o.status === "OPEN" && groupNumbers.length > 1 && (
          <Button size="lg" variant="secondary" onClick={() => setDlg("split")}><Split /> Tách khỏi cụm</Button>
        )}
        {extra}
      </div>

      {dlg === "assign" && <AssignDialog table={table} onClose={() => setDlg(null)} />}
      {dlg === "merge" && <MergeDialog start={table} tables={tables} onClose={() => setDlg(null)} />}
      {dlg === "move" && <MoveDialog table={table} tables={tables} onClose={() => setDlg(null)} />}
      <ConfirmDialog open={dlg === "split"} onOpenChange={(v) => !v && setDlg(null)} title={`Tách bàn ${table.table_number} khỏi cụm?`}
        description="Bàn được trả về trống; món đã gọi vẫn thuộc cụm còn lại." confirmLabel="Tách bàn"
        onConfirm={async () => { await action.mutateAsync({ action: "SPLIT", tables: [table], old_table_next_status: "TRONG" }); }} />
    </div>
  );
}

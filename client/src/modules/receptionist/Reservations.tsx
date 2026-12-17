/** S01a cột phải (dòng thời gian lịch đặt) & S01b phiếu đặt bàn: tạo, sửa / đổi bàn giữ, check-in, hủy, không đến (UC-04). */
import { AlertTriangle, CalendarPlus, LogIn, Pencil, Phone, Search, UserX, X } from "lucide-react";
import { useMemo, useState } from "react";
import { formatTime, formatVnd } from "@/shared/format";
import { RESERVATION_STATUS_LABEL } from "@/shared/labels";
import {
  todayIso, useCancelReservation, useCheckIn, useCreateReservation, useReservations, useUpdateReservation,
  type Reservation, type ReservationInput,
} from "@/shared/reservations/api";
import type { MapTable } from "@/shared/tables/api";
import { GuestCountPicker } from "@/shared/tables/TableActions";
import { Button } from "@/shared/ui/button";
import { cn } from "@/shared/ui/cn";
import { ConfirmDialog } from "@/shared/ui/ConfirmDialog";
import { Dialog, DialogContent } from "@/shared/ui/dialog";
import { Badge, Checkbox } from "@/shared/ui/form";
import { Input } from "@/shared/ui/input";

const STATUS_TONE: Record<string, "neutral" | "info" | "success" | "warning" | "danger"> = {
  WAITING_ASSIGN: "warning", BOOKED: "info", CHECKED_IN: "success", CANCELLED: "neutral", NO_SHOW: "danger",
};

/** Dòng thời gian lịch đặt hôm nay + tìm nhanh theo 4 số cuối SĐT. */
export function TodayTimeline({ tables, onPickTable }: { tables: MapTable[]; onPickTable: (tableId: number) => void }) {
  const [q, setQ] = useState("");
  const [open, setOpen] = useState<Reservation | null>(null);
  const [creating, setCreating] = useState(false);
  const list = useReservations(q.trim() ? { q: q.trim() } : { date: todayIso() });
  const rows = (list.data ?? []).filter((r) => q.trim() || r.status === "BOOKED" || r.status === "WAITING_ASSIGN" || r.status === "CHECKED_IN");
  const conflicts = (list.data ?? []).filter((r) => r.status === "BOOKED" && r.in_lock_window && r.tables.some((t) => t.status !== "DA_DAT" && t.status !== "TRONG"));
  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between gap-2">
        <h2 className="font-bold">{q.trim() ? "Kết quả tìm" : "Khách đặt hôm nay"}</h2>
        <Button size="sm" onClick={() => setCreating(true)}><CalendarPlus /> Đặt bàn</Button>
      </div>
      <div className="relative">
        <Search className="pointer-events-none absolute left-3 top-3 size-5 text-muted" />
        <Input value={q} onChange={(e) => setQ(e.target.value)} className="pl-10" placeholder="4 số cuối SĐT, tên hoặc mã…" aria-label="Tìm lịch đặt" />
      </div>
      {conflicts.map((r) => (
        <button key={r.reservation_id} type="button" onClick={() => setOpen(r)}
          className="flex w-full gap-2 rounded-lg bg-red-50 p-3 text-left text-sm text-red-800">
          <AlertTriangle className="size-5 shrink-0" />
          <span>{r.tables.map((t) => t.table_number).join(" + ")}: khách {r.customer_name} {formatTime(r.arrival_time)} sắp đến nhưng bàn vẫn có khách — bấm để đổi bàn giữ.</span>
        </button>
      ))}
      {list.isLoading && <p className="text-sm text-muted">Đang tải…</p>}
      {!list.isLoading && rows.length === 0 && <p className="text-sm text-muted">{q.trim() ? "Không tìm thấy lịch đặt." : "Không còn lịch đặt nào hôm nay."}</p>}
      <ol className="space-y-2">
        {rows.map((r) => (
          <li key={r.reservation_id}>
            <button type="button" onClick={() => setOpen(r)}
              className={cn("w-full rounded-xl border p-3 text-left hover:bg-page",
                r.no_show_due ? "border-red-300 bg-red-50" : r.in_lock_window ? "border-tbl-dadat-fg/30 bg-tbl-dadat-bg/40" : "border-line",
                r.status === "CHECKED_IN" && "opacity-60")}>
              <span className="flex items-baseline justify-between gap-2">
                <span className="tabular text-lg font-bold">{formatTime(r.arrival_time)}</span>
                <span className="text-sm font-semibold">{r.tables.map((t) => t.table_number).join(" + ") || "Chưa gán bàn"}</span>
              </span>
              <span className="block font-medium">{r.customer_name} · {r.party_size} khách</span>
              <span className="mt-1 flex flex-wrap gap-1">
                <Badge tone={STATUS_TONE[r.status]}>{RESERVATION_STATUS_LABEL[r.status]}</Badge>
                {r.deposit_pending && <Badge tone="warning">Chờ nhận cọc {formatVnd(r.requested_deposit)}</Badge>}
                {r.deposit?.status === "HELD" && <Badge tone="success">Đã cọc {formatVnd(r.deposit.amount)}</Badge>}
                {r.no_show_due && <Badge tone="danger">Trễ {r.late_minutes} phút</Badge>}
                {!r.no_show_due && r.in_lock_window && <Badge tone="info">Đang giữ bàn</Badge>}
              </span>
            </button>
          </li>
        ))}
      </ol>
      {open && <ReservationSheet r={(list.data ?? []).find((x) => x.reservation_id === open.reservation_id) ?? open} tables={tables}
        onClose={() => setOpen(null)} onPickTable={onPickTable} />}
      {creating && <ReservationForm tables={tables} onClose={() => setCreating(false)} />}
    </div>
  );
}

/** S01b — chi tiết phiếu đặt & thao tác. */
export function ReservationSheet({ r, tables, onClose, onPickTable }: {
  r: Reservation; tables: MapTable[]; onClose: () => void; onPickTable?: (tableId: number) => void;
}) {
  const checkIn = useCheckIn();
  const cancel = useCancelReservation();
  const [editing, setEditing] = useState(false);
  const [dlg, setDlg] = useState<null | "cancel" | "noshow">(null);
  const [reason, setReason] = useState("");
  const [refund, setRefund] = useState(true);
  const active = r.status === "BOOKED" || r.status === "WAITING_ASSIGN";
  const busy = r.tables.filter((t) => t.status !== "TRONG" && t.status !== "DA_DAT");
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogContent title={`${r.customer_name} · ${r.party_size} khách`} description={`${r.reservation_code} · ${RESERVATION_STATUS_LABEL[r.status]}`}>
        <dl className="grid grid-cols-2 gap-3 rounded-xl bg-page p-3 text-sm">
          <div><dt className="text-muted">Giờ đến</dt><dd className="text-lg font-bold">{formatTime(r.arrival_time)} <span className="text-sm font-normal">{new Date(r.arrival_time).toLocaleDateString("vi-VN")}</span></dd></div>
          <div><dt className="text-muted">Điện thoại</dt><dd className="font-semibold"><a href={`tel:${r.customer_phone}`} className="inline-flex items-center gap-1"><Phone className="size-4" />{r.customer_phone}</a></dd></div>
          <div className="col-span-2"><dt className="text-muted">Bàn giữ</dt>
            <dd className="flex flex-wrap gap-1">{r.tables.length ? r.tables.map((t) => (
              <button key={t.table_id} type="button" onClick={() => { onPickTable?.(t.table_id); onClose(); }}
                className={cn("rounded-lg border px-2 py-1 font-semibold", busy.includes(t) ? "border-red-300 bg-red-50 text-red-800" : "border-line")}>
                {t.table_number} <span className="text-xs font-normal">({t.capacity} chỗ)</span></button>
            )) : <span className="text-amber-800">Chưa gán bàn</span>}</dd></div>
          <div><dt className="text-muted">Tiền cọc</dt><dd className="font-semibold">
            {r.deposit ? `${formatVnd(r.deposit.amount)} (${r.deposit.status === "HELD" ? "đang giữ" : r.deposit.status === "APPLIED" ? "đã trừ" : "đã hoàn"})`
              : r.requested_deposit ? <span className="text-amber-800">Chờ Thu ngân nhận {formatVnd(r.requested_deposit)}</span> : "Không cọc"}</dd></div>
          {r.guest_notes && <div className="col-span-2"><dt className="text-muted">Ghi chú</dt><dd>{r.guest_notes}</dd></div>}
          {r.pre_order_note && <div className="col-span-2"><dt className="text-muted">Đặt món trước</dt><dd>{r.pre_order_note}</dd></div>}
          {r.cancel_reason && <div className="col-span-2"><dt className="text-muted">Lý do</dt><dd>{r.cancel_reason}</dd></div>}
        </dl>
        {busy.length > 0 && active && (
          <p className="mt-3 rounded-lg bg-red-50 p-3 text-sm text-red-800">Bàn {busy.map((t) => t.table_number).join(", ")} vẫn còn khách — bấm <b>Sửa / đổi bàn</b> để chọn bàn trống khác.</p>
        )}
        {active && (
          <div className="mt-4 grid gap-2">
            {r.status === "BOOKED" && (
              <Button size="lg" disabled={busy.length > 0 || checkIn.isPending}
                onClick={() => checkIn.mutate({ id: r.reservation_id }, { onSuccess: onClose })}><LogIn /> Khách đã đến — nhận bàn</Button>
            )}
            <Button size="lg" variant="secondary" onClick={() => setEditing(true)}><Pencil /> Sửa / đổi bàn</Button>
            <div className="grid grid-cols-2 gap-2">
              <Button variant="ghost" className="text-danger" onClick={() => setDlg("cancel")}><X /> Hủy lịch</Button>
              <Button variant="ghost" className="text-danger" disabled={!r.no_show_due} onClick={() => setDlg("noshow")}
                title={r.no_show_due ? undefined : "Chỉ đánh dấu được khi khách trễ quá thời gian chờ"}><UserX /> Không đến</Button>
            </div>
          </div>
        )}
        {editing && <ReservationForm tables={tables} initial={r} onClose={() => setEditing(false)} />}
        <ConfirmDialog open={dlg !== null} onOpenChange={(v) => !v && setDlg(null)} tone="danger"
          title={dlg === "noshow" ? `Ghi nhận ${r.customer_name} không đến?` : `Hủy lịch của ${r.customer_name}?`}
          description={r.deposit?.status === "HELD" ? (dlg === "noshow" ? "Tiền cọc được giữ lại theo chính sách và ghi nhật ký." : undefined) : "Bàn đang giữ sẽ được nhả ngay."}
          confirmLabel={dlg === "noshow" ? "Khách không đến" : "Hủy lịch"}
          onConfirm={async () => { await cancel.mutateAsync({ id: r.reservation_id, action: dlg === "noshow" ? "NO_SHOW" : "CANCEL", reason, refund_deposit: refund }).then(onClose).catch(() => undefined); }}>
          <Input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Lý do (không bắt buộc)" aria-label="Lý do" maxLength={255} />
          {dlg === "cancel" && r.deposit?.status === "HELD" && (
            <Checkbox className="mt-2" label={`Hoàn cọc ${formatVnd(r.deposit.amount)} cho khách`} hint="Bỏ chọn nếu hủy muộn — cọc được giữ lại" checked={refund} onChange={(e) => setRefund(e.target.checked)} />
          )}
        </ConfirmDialog>
      </DialogContent>
    </Dialog>
  );
}

const pad = (n: number) => String(n).padStart(2, "0");
function splitLocal(iso?: string) {
  const d = iso ? new Date(iso) : new Date(Date.now() + 2 * 3600_000);
  if (!iso) d.setMinutes(d.getMinutes() < 30 ? 30 : 60, 0, 0);
  return { date: `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`, time: `${pad(d.getHours())}:${pad(d.getMinutes())}` };
}

/** S01b — tạo / sửa phiếu đặt bàn: chọn bàn dạng chip (tô xám bàn ngừng dùng), gợi ý đủ chỗ. */
export function ReservationForm({ tables, initial, onClose }: { tables: MapTable[]; initial?: Reservation; onClose: () => void }) {
  const create = useCreateReservation();
  const update = useUpdateReservation();
  const start = splitLocal(initial?.arrival_time);
  const [name, setName] = useState(initial?.customer_name ?? "");
  const [phone, setPhone] = useState(initial?.customer_phone ?? "");
  const [date, setDate] = useState(start.date);
  const [time, setTime] = useState(start.time);
  const [party, setParty] = useState(initial?.party_size ?? 4);
  const [picked, setPicked] = useState<number[]>(initial?.tables.map((t) => t.table_id) ?? []);
  const [deposit, setDeposit] = useState(String(initial?.requested_deposit ?? 0));
  const [notes, setNotes] = useState(initial?.guest_notes ?? "");
  const [preOrder, setPreOrder] = useState(initial?.pre_order_note ?? "");
  const cap = tables.filter((t) => picked.includes(t.table_id)).reduce((s, t) => s + t.capacity, 0);
  const phoneOk = /^0\d{9}$/.test(phone);
  const valid = name.trim().length >= 2 && phoneOk && date && time && party >= 1;
  const byArea = useMemo(() => {
    const m = new Map<number, MapTable[]>();
    for (const t of tables) m.set(t.area_id, [...(m.get(t.area_id) ?? []), t]);
    return [...m.values()];
  }, [tables]);
  const submit = () => {
    const body: ReservationInput = {
      customer_name: name.trim(), customer_phone: phone, arrival_time: `${date}T${time}:00`, party_size: party,
      table_ids: picked, guest_notes: notes || null, pre_order_note: preOrder || null, requested_deposit: Number(deposit || 0),
    };
    if (initial) update.mutate({ id: initial.reservation_id, body }, { onSuccess: onClose });
    else create.mutate(body, { onSuccess: onClose });
  };
  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogContent title={initial ? `Sửa lịch ${initial.reservation_code}` : "Đặt bàn trước"} className="max-w-2xl">
        <div className="max-h-[70vh] space-y-3 overflow-y-auto pr-1">
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="text-sm font-medium">Tên khách<Input aria-label="Tên khách" value={name} onChange={(e) => setName(e.target.value)} maxLength={100} /></label>
            <label className="text-sm font-medium">Số điện thoại
              <Input aria-label="Số điện thoại" value={phone} inputMode="numeric" onChange={(e) => setPhone(e.target.value.replace(/\D/g, "").slice(0, 10))} invalid={phone.length > 0 && !phoneOk} />
              {phone.length > 0 && !phoneOk && <span className="text-xs text-danger">10 số, bắt đầu bằng 0</span>}
            </label>
            <label className="text-sm font-medium">Ngày<Input aria-label="Ngày đến" type="date" value={date} onChange={(e) => setDate(e.target.value)} /></label>
            <label className="text-sm font-medium">Giờ đến<Input aria-label="Giờ đến" type="time" step={900} value={time} onChange={(e) => setTime(e.target.value)} /></label>
          </div>
          <div>
            <p className="mb-1 text-sm font-medium">Số khách</p>
            <GuestCountPicker value={party} onChange={setParty} />
          </div>
          <div>
            <p className="mb-1 flex justify-between text-sm font-medium">
              <span>Bàn giữ (có thể để trống, gán sau)</span>
              {picked.length > 0 && <span className={cn(cap < party ? "text-danger" : "text-success")}>{cap} chỗ / {party} khách</span>}
            </p>
            <div className="space-y-2">
              {byArea.map((group) => (
                <div key={group[0].area_id} className="flex flex-wrap gap-1.5">
                  {group.map((t) => {
                    const on = picked.includes(t.table_id);
                    return (
                      <button key={t.table_id} type="button" onClick={() => setPicked((p) => (on ? p.filter((x) => x !== t.table_id) : [...p, t.table_id]))}
                        className={cn("h-11 min-w-16 rounded-lg border px-2 text-sm font-semibold", on ? "border-brand bg-brand text-white" : "border-line bg-surface")}>
                        {t.table_number}<span className="ml-1 text-xs font-normal opacity-80">{t.capacity}</span>
                      </button>
                    );
                  })}
                </div>
              ))}
            </div>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="text-sm font-medium">Tiền cọc yêu cầu (đ)
              <Input aria-label="Tiền cọc yêu cầu" value={deposit} inputMode="numeric" onChange={(e) => setDeposit(e.target.value.replace(/\D/g, "").slice(0, 9))} />
              <span className="text-xs text-muted">Thu ngân xác nhận khi khách chuyển / nộp cọc</span>
            </label>
            <label className="text-sm font-medium">Ghi chú<Input aria-label="Ghi chú" value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={500} placeholder="Sinh nhật, liên hoan…" /></label>
          </div>
          <label className="block text-sm font-medium">Đặt món trước<Input aria-label="Đặt món trước" value={preOrder} onChange={(e) => setPreOrder(e.target.value)} maxLength={500} placeholder="vd: 2 tháp bia, 1 lẩu" /></label>
        </div>
        <Button className="mt-4" block size="lg" disabled={!valid || create.isPending || update.isPending} onClick={submit}>
          {initial ? "Lưu thay đổi" : "Lưu phiếu đặt bàn"}
        </Button>
      </DialogContent>
    </Dialog>
  );
}

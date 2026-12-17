/** Phân hệ Lễ tân — S01a Sơ đồ bàn & Lịch đặt hôm nay, S01c Xếp/Ghép/Chuyển bàn (UC-05, UC-06).
 * S01b phiếu đặt bàn & Sổ đặt bàn (UC-04, Giai đoạn 8). */
import { CalendarPlus, LayoutGrid, Map as MapIcon, X } from "lucide-react";
import { useState } from "react";
import { formatTime, formatVnd } from "@/shared/format";
import { RESERVATION_STATUS_LABEL } from "@/shared/labels";
import { todayIso, useReservations, type Reservation } from "@/shared/reservations/api";
import { useTableMap } from "@/shared/tables/api";
import { FloorView } from "@/shared/tables/FloorView";
import { TablePanel } from "@/shared/tables/TableActions";
import { AreaTabs } from "@/shared/ui/AreaTabs";
import { Button } from "@/shared/ui/button";
import { DataTable, PageHeader, Select, Td, Th } from "@/shared/ui/form";
import { Input } from "@/shared/ui/input";
import { ReservationForm, ReservationSheet, TodayTimeline } from "./Reservations";

type StatusFilter = "" | "TRONG" | "DA_DAT" | "CO_KHACH" | "CHO_THANH_TOAN" | "CHO_DON";

export function ReceptionTablesPage() {
  const map = useTableMap();
  const [area, setArea] = useState<number | "all">("all");
  const [status, setStatus] = useState<StatusFilter>("");
  const [layout, setLayout] = useState<"grid" | "plan">("grid");
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const tables = map.data?.tables ?? [];
  const shown = tables.filter((t) => (area === "all" || t.area_id === area) && (!status || t.status === status));
  const selected = tables.find((t) => t.table_id === selectedId) ?? null;
  const totals = map.data?.areas.reduce((s, a) => [s[0] + a.occupied, s[1] + a.total], [0, 0]) ?? [0, 0];

  return (
    <div className="flex h-[calc(100vh-4rem)] flex-col lg:flex-row">
      <section className="flex min-w-0 flex-1 flex-col gap-3 overflow-y-auto p-4">
        <div className="flex flex-wrap items-center gap-2">
          <AreaTabs
            className="flex-1"
            value={area}
            onChange={setArea}
            tabs={[{ id: "all", name: "Tất cả", occupied: totals[0], total: totals[1] },
              ...(map.data?.areas ?? []).map((a) => ({ id: a.area_id, name: a.area_name, occupied: a.occupied, total: a.total }))]}
          />
          <Select value={status} onChange={(e) => setStatus(e.target.value as StatusFilter)} className="w-44" aria-label="Lọc trạng thái">
            <option value="">Mọi trạng thái</option>
            <option value="TRONG">Trống</option><option value="DA_DAT">Đã đặt</option><option value="CO_KHACH">Có khách</option>
            <option value="CHO_THANH_TOAN">Chờ thanh toán</option><option value="CHO_DON">Chờ dọn</option>
          </Select>
          {area !== "all" && (
            <div className="flex rounded-lg border border-line bg-surface p-1" role="group" aria-label="Kiểu hiển thị">
              <Button size="sm" variant={layout === "grid" ? "primary" : "ghost"} onClick={() => setLayout("grid")}><LayoutGrid /> Lưới</Button>
              <Button size="sm" variant={layout === "plan" ? "primary" : "ghost"} onClick={() => setLayout("plan")}><MapIcon /> Sơ đồ</Button>
            </div>
          )}
        </div>
        {map.isLoading ? <p className="text-muted">Đang tải sơ đồ…</p> : !map.data?.shift ? (
          <p className="rounded-lg bg-amber-50 p-3 text-sm text-amber-900">Chưa có ca làm việc đang mở — chưa thể xếp khách. Vui lòng báo Quản lý.</p>
        ) : null}
        <FloorView tables={shown} layout={area === "all" ? "grid" : layout} selectedIds={selectedId ? [selectedId] : []}
          onSelect={(t) => setSelectedId(t.table_id === selectedId ? null : t.table_id)} />
      </section>

      <aside className="w-full shrink-0 overflow-y-auto border-l border-line bg-surface p-4 lg:w-96">
        {selected ? (
          <>
            <div className="mb-2 flex justify-end">
              <Button variant="ghost" size="sm" onClick={() => setSelectedId(null)}><X /> Đóng</Button>
            </div>
            <TablePanel table={selected} tables={tables} />
          </>
        ) : (
          <TodayTimeline tables={tables} onPickTable={(id) => setSelectedId(id)} />
        )}
      </aside>
    </div>
  );
}

/** Sổ đặt bàn — tra cứu theo ngày / trạng thái / SĐT, mở phiếu S01b. */
export function ReservationsPage() {
  const map = useTableMap();
  const [date, setDate] = useState(todayIso());
  const [status, setStatus] = useState("");
  const [q, setQ] = useState("");
  const [open, setOpen] = useState<Reservation | null>(null);
  const [creating, setCreating] = useState(false);
  const list = useReservations(q.trim() ? { q: q.trim(), status } : { date, status });
  const rows = list.data ?? [];
  return (
    <div className="space-y-3 p-4">
      <PageHeader title="Sổ đặt bàn" subtitle="Tra theo ngày, trạng thái hoặc 4 số cuối điện thoại"
        actions={<Button onClick={() => setCreating(true)}><CalendarPlus /> Đặt bàn</Button>} />
      <div className="flex flex-wrap gap-2">
        <Input type="date" value={date} onChange={(e) => setDate(e.target.value)} className="w-44" aria-label="Ngày" disabled={Boolean(q.trim())} />
        <Select value={status} onChange={(e) => setStatus(e.target.value)} className="w-44" aria-label="Trạng thái">
          <option value="">Mọi trạng thái</option>
          {Object.entries(RESERVATION_STATUS_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </Select>
        <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="SĐT, tên hoặc mã…" className="w-64" aria-label="Tìm" />
      </div>
      <DataTable empty={list.isLoading ? "Đang tải…" : "Không có lịch đặt."} head={<><Th>Giờ</Th><Th>Khách</Th><Th>Bàn</Th><Th>Cọc</Th><Th>Trạng thái</Th></>}>
        {rows.map((r) => (
          <tr key={r.reservation_id} className="cursor-pointer hover:bg-page" onClick={() => setOpen(r)}>
            <Td className="tabular font-semibold">{formatTime(r.arrival_time)}<span className="block text-xs font-normal text-muted">{new Date(r.arrival_time).toLocaleDateString("vi-VN")}</span></Td>
            <Td>{r.customer_name}<span className="block text-xs text-muted">{r.customer_phone} · {r.party_size} khách</span></Td>
            <Td>{r.tables.map((t) => t.table_number).join(" + ") || <span className="text-amber-800">Chưa gán</span>}</Td>
            <Td>{r.deposit ? formatVnd(r.deposit.amount) : r.requested_deposit ? <span className="text-amber-800">Chờ {formatVnd(r.requested_deposit)}</span> : "—"}</Td>
            <Td>{RESERVATION_STATUS_LABEL[r.status]}</Td>
          </tr>
        ))}
      </DataTable>
      {open && <ReservationSheet r={rows.find((x) => x.reservation_id === open.reservation_id) ?? open} tables={map.data?.tables ?? []} onClose={() => setOpen(null)} />}
      {creating && <ReservationForm tables={map.data?.tables ?? []} onClose={() => setCreating(false)} />}
    </div>
  );
}

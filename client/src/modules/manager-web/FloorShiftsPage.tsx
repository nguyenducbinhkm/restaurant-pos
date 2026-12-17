/** S06b — Quản lý: Sơ đồ bàn (kéo thả vị trí thật) & Phân ca Chạy bàn ↔ khu vực (UC-18). */
import { DndContext, PointerSensor, useDraggable, useDroppable, useSensor, useSensors, type DragEndEvent } from "@dnd-kit/core";
import { AlertTriangle, CalendarPlus, GripVertical, Plus, Save, Undo2, UserRound, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { formatTime } from "@/shared/format";
import { TABLE_STATUS_LABEL, type DiningTableStatus } from "@/shared/labels";
import { AreaTabs } from "@/shared/ui/AreaTabs";
import { Button } from "@/shared/ui/button";
import { cn } from "@/shared/ui/cn";
import { Dialog, DialogContent } from "@/shared/ui/dialog";
import { Badge, Checkbox, PageHeader, Select, Tabs } from "@/shared/ui/form";
import { Field, Input } from "@/shared/ui/input";
import { TABLE_TONE } from "@/shared/ui/TableTile";
import {
  adminApi,
  qk,
  useAdminMutation,
  useAssignments,
  useFloor,
  useInvalidateOn,
  useShifts,
  type AreaRow,
  type TableRow,
} from "./api";

type Tab = "floor" | "shifts";

export function ManagerFloorShiftsPage() {
  const [tab, setTab] = useState<Tab>("floor");
  useInvalidateOn("floor_map.updated", [qk.floor, ["admin", "assignments"]]);
  return (
    <div className="pb-10">
      <PageHeader title="Sơ đồ bàn & Phân ca" subtitle="Thay đổi được đồng bộ tới mọi thiết bị trong vài giây." />
      <div className="px-4 sm:px-6">
        <Tabs<Tab> value={tab} onChange={setTab} items={[{ value: "floor", label: "Sơ đồ khu vực & bàn" }, { value: "shifts", label: "Phân ca" }]} />
        <div className="pt-5">{tab === "floor" ? <FloorEditor /> : <ShiftBoard />}</div>
      </div>
    </div>
  );
}

// ================================================================ Sơ đồ bàn
const COLS = 8;
const ROWS = 5;
type Pos = { pos_x: number | null; pos_y: number | null };

function FloorEditor() {
  const floor = useFloor();
  const areas = floor.data ?? [];
  const [areaId, setAreaId] = useState<number | null>(null);
  const [draft, setDraft] = useState<Record<number, Pos>>({});
  const [editTable, setEditTable] = useState<TableRow | "new" | null>(null);
  const [areaDialog, setAreaDialog] = useState<AreaRow | "new" | null>(null);
  const area = areas.find((a) => a.area_id === areaId) ?? areas[0];
  useEffect(() => { if (!areaId && areas[0]) setAreaId(areas[0].area_id); }, [areas, areaId]);

  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 5 } }));
  const saveLayout = useAdminMutation(adminApi.saveLayout, { invalidate: [qk.floor], success: "Đã lưu sơ đồ" });

  const posOf = (t: TableRow): Pos => draft[t.table_id] ?? { pos_x: t.pos_x, pos_y: t.pos_y };
  const tables = area?.tables ?? [];
  const placed = new Map<string, TableRow>();
  const unplaced: TableRow[] = [];
  for (const t of tables) {
    const p = posOf(t);
    if (p.pos_x === null || p.pos_y === null || placed.has(`${p.pos_x}-${p.pos_y}`)) unplaced.push(t);
    else placed.set(`${p.pos_x}-${p.pos_y}`, t);
  }
  const dirty = Object.keys(draft).length > 0;

  const onDragEnd = (e: DragEndEvent) => {
    const id = Number(e.active.id);
    const over = e.over?.id as string | undefined;
    if (!over) return;
    if (over === "tray") return setDraft((d) => ({ ...d, [id]: { pos_x: null, pos_y: null } }));
    const [x, y] = over.split("-").map(Number);
    const occupant = placed.get(over);
    setDraft((d) => {
      const next = { ...d, [id]: { pos_x: x, pos_y: y } };
      const src = tables.find((t) => t.table_id === id);
      if (occupant && occupant.table_id !== id && src) next[occupant.table_id] = posOf(src); // đổi chỗ 2 bàn
      return next;
    });
  };

  if (floor.isLoading) return <p className="text-muted">Đang tải…</p>;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <AreaTabs
          tabs={areas.map((a) => ({ id: a.area_id, name: a.is_active ? a.area_name : `${a.area_name} (ẩn)`, total: a.tables.filter((t) => t.is_active).length }))}
          value={area?.area_id ?? "all"}
          onChange={(id) => setAreaId(Number(id))}
          className="flex-1"
        />
        <Button variant="secondary" onClick={() => setAreaDialog("new")}><Plus /> Khu vực</Button>
        {area && <Button variant="secondary" onClick={() => setAreaDialog(area)}>Sửa khu</Button>}
        <Button variant="secondary" onClick={() => setEditTable("new")} disabled={!area}><Plus /> Bàn</Button>
      </div>

      <DndContext sensors={sensors} onDragEnd={onDragEnd}>
        <div className="grid gap-4 lg:grid-cols-[1fr_220px]">
          <div className="overflow-x-auto rounded-xl border border-line bg-surface p-3">
            <div className="grid gap-2" style={{ gridTemplateColumns: `repeat(${COLS}, minmax(96px, 1fr))` }}>
              {Array.from({ length: ROWS * COLS }, (_, i) => {
                const key = `${i % COLS}-${Math.floor(i / COLS)}`;
                const t = placed.get(key);
                return (
                  <Cell key={key} id={key}>
                    {t && <DraggableTable table={t} onEdit={() => setEditTable(t)} />}
                  </Cell>
                );
              })}
            </div>
          </div>
          <Tray>
            {unplaced.length === 0 ? <p className="text-xs text-muted">Mọi bàn đã có vị trí.</p> :
              unplaced.map((t) => <DraggableTable key={t.table_id} table={t} onEdit={() => setEditTable(t)} />)}
          </Tray>
        </div>
      </DndContext>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-muted">Kéo ô bàn để sắp giống vị trí thật trong quán. Chạm vào bàn để sửa số bàn, sức chứa hoặc ẩn bàn.</p>
        <div className="flex gap-2">
          <Button variant="ghost" disabled={!dirty} onClick={() => setDraft({})}><Undo2 /> Hoàn tác</Button>
          <Button disabled={!dirty || saveLayout.isPending}
            onClick={() => saveLayout.mutate(Object.entries(draft).map(([id, p]) => ({ table_id: Number(id), ...p })), { onSuccess: () => setDraft({}) })}>
            <Save /> Lưu sơ đồ
          </Button>
        </div>
      </div>

      {editTable && area && <TableDialog table={editTable === "new" ? null : editTable} areas={areas} defaultArea={area.area_id} onClose={() => setEditTable(null)} />}
      {areaDialog && <AreaDialog area={areaDialog === "new" ? null : areaDialog} onClose={() => setAreaDialog(null)} />}
    </div>
  );
}

function Cell({ id, children }: { id: string; children?: React.ReactNode }) {
  const { setNodeRef, isOver } = useDroppable({ id });
  return (
    <div ref={setNodeRef} className={cn("flex h-24 items-center justify-center rounded-lg border border-dashed", isOver ? "border-brand bg-brand-tint" : "border-line/70")}>
      {children}
    </div>
  );
}

function Tray({ children }: { children: React.ReactNode }) {
  const { setNodeRef, isOver } = useDroppable({ id: "tray" });
  return (
    <div ref={setNodeRef} className={cn("rounded-xl border border-dashed p-3", isOver ? "border-brand bg-brand-tint" : "border-line bg-surface")}>
      <p className="mb-2 text-sm font-semibold">Chưa xếp vị trí</p>
      <div className="flex flex-wrap gap-2">{children}</div>
    </div>
  );
}

function DraggableTable({ table, onEdit }: { table: TableRow; onEdit: () => void }) {
  const { attributes, listeners, setNodeRef, transform, isDragging } = useDraggable({ id: table.table_id });
  const style = transform ? { transform: `translate(${transform.x}px, ${transform.y}px)` } : undefined;
  return (
    <div
      ref={setNodeRef}
      style={style}
      className={cn("relative flex h-20 w-24 flex-col justify-between rounded-tile border p-2 text-left shadow-sm",
        TABLE_TONE[table.status as DiningTableStatus], !table.is_active && "opacity-40", isDragging && "z-10 shadow-lg")}
    >
      <button type="button" onClick={onEdit} className="text-left" aria-label={`Sửa bàn ${table.table_number}`}>
        <span className="block text-lg font-bold leading-none">{table.table_number}</span>
        <span className="block text-xs">{table.capacity} chỗ{table.is_active ? "" : " · ẩn"}</span>
        <span className="block truncate text-[11px] opacity-80">{TABLE_STATUS_LABEL[table.status as DiningTableStatus]}</span>
      </button>
      <span {...listeners} {...attributes} className="absolute right-1 top-1 cursor-grab touch-none rounded p-0.5 hover:bg-black/5" aria-label={`Kéo bàn ${table.table_number}`}>
        <GripVertical className="size-4" />
      </span>
    </div>
  );
}

function TableDialog({ table, areas, defaultArea, onClose }: { table: TableRow | null; areas: AreaRow[]; defaultArea: number; onClose: () => void }) {
  const [number, setNumber] = useState(table?.table_number ?? "");
  const [capacity, setCapacity] = useState(table?.capacity ?? 4);
  const [areaId, setAreaId] = useState(table?.area_id ?? defaultArea);
  const [active, setActive] = useState(table?.is_active ?? true);
  const create = useAdminMutation(adminApi.createTable, { invalidate: [qk.floor], success: (t) => `Đã thêm bàn ${t.table_number}` });
  const update = useAdminMutation(adminApi.updateTable, { invalidate: [qk.floor], success: (t) => `Đã lưu bàn ${t.table_number}` });
  const save = () => {
    if (!table) create.mutate({ table_number: number, area_id: areaId, capacity }, { onSuccess: onClose });
    else update.mutate({ id: table.table_id, table_number: number, area_id: areaId, capacity, is_active: active }, { onSuccess: onClose });
  };
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent title={table ? `Sửa bàn ${table.table_number}` : "Thêm bàn"}
        description={table && table.status !== "TRONG" ? "Bàn đang phục vụ: chỉ đổi được số bàn; không ẩn, đổi khu hay giảm sức chứa." : undefined}>
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3">
            <Field label="Số bàn" htmlFor="t-num"><Input id="t-num" value={number} onChange={(e) => setNumber(e.target.value.toUpperCase())} placeholder="A13" /></Field>
            <Field label="Sức chứa" htmlFor="t-cap"><Input id="t-cap" type="number" min={1} max={50} value={capacity} onChange={(e) => setCapacity(Number(e.target.value))} /></Field>
          </div>
          <Field label="Khu vực" htmlFor="t-area">
            <Select id="t-area" value={areaId} onChange={(e) => setAreaId(Number(e.target.value))}>
              {areas.filter((a) => a.is_active).map((a) => <option key={a.area_id} value={a.area_id}>{a.area_name}</option>)}
            </Select>
          </Field>
          {table && <Checkbox label="Bàn đang được sử dụng" hint="Bỏ chọn để ẩn bàn khỏi sơ đồ" checked={active} onChange={(e) => setActive(e.target.checked)} />}
          <Button block size="lg" disabled={!number.trim() || capacity < 1 || create.isPending || update.isPending} onClick={save}>Lưu</Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}

function AreaDialog({ area, onClose }: { area: AreaRow | null; onClose: () => void }) {
  const [name, setName] = useState(area?.area_name ?? "");
  const [floorName, setFloorName] = useState(area?.floor ?? "");
  const [active, setActive] = useState(area?.is_active ?? true);
  const create = useAdminMutation(adminApi.createArea, { invalidate: [qk.floor], success: "Đã thêm khu vực" });
  const update = useAdminMutation(adminApi.updateArea, { invalidate: [qk.floor], success: "Đã lưu khu vực" });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent title={area ? `Sửa khu ${area.area_name}` : "Thêm khu vực"}>
        <div className="space-y-4">
          <Field label="Tên khu vực" htmlFor="a-name"><Input id="a-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="Sân thượng" /></Field>
          <Field label="Tầng / vị trí" htmlFor="a-floor"><Input id="a-floor" value={floorName} onChange={(e) => setFloorName(e.target.value)} placeholder="Tầng 3" /></Field>
          {area && <Checkbox label="Khu vực đang sử dụng" checked={active} onChange={(e) => setActive(e.target.checked)} />}
          <Button block size="lg" disabled={!name.trim()} onClick={() =>
            area ? update.mutate({ id: area.area_id, area_name: name, floor: floorName || null, is_active: active }, { onSuccess: onClose })
                 : create.mutate({ area_name: name, floor: floorName || null, display_order: 99 }, { onSuccess: onClose })}>Lưu</Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}

// ================================================================ Phân ca (kéo thả)
const todayIso = () => new Date(Date.now() + 7 * 3600_000).toISOString().slice(0, 10);

function ShiftBoard() {
  const [date, setDate] = useState(todayIso);
  const shifts = useShifts(date);
  const [shiftId, setShiftId] = useState<number | null>(null);
  const [creating, setCreating] = useState(false);
  useEffect(() => {
    const list = shifts.data ?? [];
    if (!list.some((s) => s.shift_id === shiftId)) setShiftId(list[0]?.shift_id ?? null);
  }, [shifts.data, shiftId]);
  const floor = useFloor();
  const data = useAssignments(shiftId);
  const [draft, setDraft] = useState<{ employee_id: number; area_id: number }[] | null>(null);
  useEffect(() => setDraft(null), [shiftId]);
  const save = useAdminMutation(adminApi.saveAssignments, { invalidate: [["admin", "assignments"]], success: "Đã lưu phân công — Chạy bàn nhận ngay trên điện thoại" });
  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 5 } }));

  const current = draft ?? (data.data?.assignments.map((a) => ({ employee_id: a.employee_id, area_id: a.area_id })) ?? []);
  const nameOf = useMemo(() => Object.fromEntries((data.data?.waiters ?? []).map((w) => [w.employee_id, w.full_name])), [data.data]);
  const activeAreas = (floor.data ?? []).filter((a) => a.is_active && a.tables.some((t) => t.is_active));
  const emptyAreas = activeAreas.filter((a) => !current.some((c) => c.area_id === a.area_id));
  const shift = shifts.data?.find((s) => s.shift_id === shiftId);
  const closed = shift?.status === "CLOSED";

  const onDragEnd = (e: DragEndEvent) => {
    if (!e.over || closed) return;
    const employee_id = Number(String(e.active.id).split(":")[1]);
    const area_id = Number(String(e.over.id).replace("area:", ""));
    if (current.some((c) => c.employee_id === employee_id && c.area_id === area_id)) return;
    setDraft([...current, { employee_id, area_id }]);
  };
  const remove = (employee_id: number, area_id: number) =>
    setDraft(current.filter((c) => !(c.employee_id === employee_id && c.area_id === area_id)));

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Ngày" htmlFor="s-date"><Input id="s-date" type="date" value={date} onChange={(e) => setDate(e.target.value)} className="w-44" /></Field>
        <Field label="Ca" htmlFor="s-shift">
          <Select id="s-shift" value={shiftId ?? ""} onChange={(e) => setShiftId(Number(e.target.value))} className="w-64" disabled={!shifts.data?.length}>
            {!shifts.data?.length && <option>Chưa có ca</option>}
            {shifts.data?.map((s) => <option key={s.shift_id} value={s.shift_id}>{s.shift_name} ({formatTime(s.start_time)}–{formatTime(s.end_time)})</option>)}
          </Select>
        </Field>
        <Button variant="secondary" onClick={() => setCreating(true)}><CalendarPlus /> Tạo ca</Button>
        {shift && <Badge tone={closed ? "neutral" : "success"}>{closed ? "Đã chốt ca" : shift.status === "OPEN" ? "Đang mở" : "Chờ duyệt kết ca"}</Badge>}
      </div>

      {shiftId && (
        <DndContext sensors={sensors} onDragEnd={onDragEnd}>
          <div className="grid gap-4 lg:grid-cols-[240px_1fr] [&>*]:min-w-0">
            <div className="rounded-xl border border-line bg-surface p-3">
              <p className="mb-2 text-sm font-semibold">Chạy bàn đang làm việc</p>
              <p className="mb-3 text-xs text-muted">Kéo tên thả vào khu vực. Một người có thể phụ trách nhiều khu.</p>
              <div className="flex flex-col gap-2">
                {data.data?.waiters.map((w) => <WaiterChip key={w.employee_id} id={`w:${w.employee_id}`} name={w.full_name}
                  count={current.filter((c) => c.employee_id === w.employee_id).length} disabled={closed} />)}
              </div>
            </div>
            <div className="space-y-3">
              {emptyAreas.length > 0 && (
                <p className="flex items-center gap-2 rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900">
                  <AlertTriangle className="size-4" /> Khu chưa có người phụ trách: {emptyAreas.map((a) => a.area_name).join(", ")}
                </p>
              )}
              <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
                {activeAreas.map((a) => (
                  <AreaDrop key={a.area_id} area={a} empty={!current.some((c) => c.area_id === a.area_id)}>
                    {current.filter((c) => c.area_id === a.area_id).map((c) => (
                      <span key={c.employee_id} className="inline-flex h-9 items-center gap-1.5 rounded-full bg-brand-tint pl-3 pr-1 text-sm font-semibold text-brand-hover">
                        {nameOf[c.employee_id] ?? `#${c.employee_id}`}
                        {!closed && <button type="button" onClick={() => remove(c.employee_id, a.area_id)} className="rounded-full p-1 hover:bg-brand/10" aria-label="Gỡ phân công"><X className="size-4" /></button>}
                      </span>
                    ))}
                  </AreaDrop>
                ))}
              </div>
              <div className="flex justify-end gap-2">
                <Button variant="ghost" disabled={!draft} onClick={() => setDraft(null)}><Undo2 /> Hoàn tác</Button>
                <Button disabled={!draft || closed || save.isPending} onClick={() => save.mutate({ shift_id: shiftId, assignments: current }, { onSuccess: () => setDraft(null) })}>
                  <Save /> Lưu phân công
                </Button>
              </div>
            </div>
          </div>
        </DndContext>
      )}
      {creating && <ShiftDialog date={date} onClose={() => setCreating(false)} />}
    </div>
  );
}

function WaiterChip({ id, name, count, disabled }: { id: string; name: string; count: number; disabled?: boolean }) {
  const { attributes, listeners, setNodeRef, transform, isDragging } = useDraggable({ id, disabled });
  const style = transform ? { transform: `translate(${transform.x}px, ${transform.y}px)` } : undefined;
  return (
    <div ref={setNodeRef} style={style} {...listeners} {...attributes}
      className={cn("flex h-11 cursor-grab touch-none items-center gap-2 rounded-lg border border-line bg-surface px-3 text-sm font-medium",
        isDragging && "z-10 shadow-lg", disabled && "cursor-not-allowed opacity-50")}>
      <UserRound className="size-4 text-muted" /> <span className="flex-1">{name}</span>
      {count > 0 && <Badge tone="brand">{count} khu</Badge>}
    </div>
  );
}

function AreaDrop({ area, empty, children }: { area: AreaRow; empty: boolean; children: React.ReactNode }) {
  const { setNodeRef, isOver } = useDroppable({ id: `area:${area.area_id}` });
  const n = area.tables.filter((t) => t.is_active).length;
  return (
    <div ref={setNodeRef} className={cn("min-h-32 rounded-xl border-2 bg-surface p-3 transition",
      isOver ? "border-brand bg-brand-tint" : empty ? "border-dashed border-danger/60" : "border-line")}>
      <p className="font-semibold">{area.area_name}</p>
      <p className="mb-3 text-xs text-muted">{area.floor ? `${area.floor} · ` : ""}{n} bàn</p>
      <div className="flex flex-wrap gap-2">{children}</div>
    </div>
  );
}

function ShiftDialog({ date, onClose }: { date: string; onClose: () => void }) {
  const [name, setName] = useState("Ca tối");
  const [start, setStart] = useState("17:00");
  const [end, setEnd] = useState("23:00");
  const create = useAdminMutation(adminApi.createShift, { invalidate: [["admin", "shifts"]], success: "Đã tạo ca" });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent title="Tạo ca làm việc" description={`Ngày ${date.split("-").reverse().join("/")}`}>
        <div className="space-y-4">
          <Field label="Tên ca" htmlFor="sh-name">
            <Select id="sh-name" value={name} onChange={(e) => setName(e.target.value)}>
              <option>Ca sáng</option><option>Ca chiều</option><option>Ca tối</option>
            </Select>
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Bắt đầu" htmlFor="sh-start"><Input id="sh-start" type="time" value={start} onChange={(e) => setStart(e.target.value)} /></Field>
            <Field label="Kết thúc" htmlFor="sh-end"><Input id="sh-end" type="time" value={end} onChange={(e) => setEnd(e.target.value)} /></Field>
          </div>
          <Button block size="lg" disabled={create.isPending} onClick={() => create.mutate({ shift_date: date, shift_name: name, start, end }, { onSuccess: onClose })}>Tạo ca</Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}

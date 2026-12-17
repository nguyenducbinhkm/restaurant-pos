/** Hiển thị sơ đồ bàn dạng lưới (gọn) hoặc theo vị trí thật (pos_x/pos_y do Quản lý sắp ở S06b). */
import { cn } from "../ui/cn";
import { TableTile } from "../ui/TableTile";
import { tableDetail, type MapTable } from "./api";

export function FloorView({
  tables,
  layout = "grid",
  size = "S",
  selectedIds = [],
  isDisabled,
  onSelect,
  columns,
}: {
  tables: MapTable[];
  layout?: "grid" | "plan";
  size?: "S" | "M";
  selectedIds?: number[];
  isDisabled?: (t: MapTable) => boolean;
  onSelect?: (t: MapTable) => void;
  columns?: number;
}) {
  const tile = (t: MapTable) => (
    <TableTile
      key={t.table_id}
      tableNumber={t.table_number}
      status={t.status}
      detail={tableDetail(t)}
      size={size}
      hasReadyItems={(t.order?.ready_items ?? 0) > 0}
      merged={Boolean(t.merged_group_id)}
      hasDeposit={t.order?.has_deposit}
      selected={selectedIds.includes(t.table_id)}
      disabled={isDisabled?.(t)}
      onClick={onSelect ? () => onSelect(t) : undefined}
    />
  );

  if (tables.length === 0) return <p className="p-6 text-center text-muted">Khu này chưa có bàn.</p>;

  if (layout === "plan") {
    const placed = tables.filter((t) => t.pos_x !== null && t.pos_y !== null);
    const rest = tables.filter((t) => t.pos_x === null || t.pos_y === null);
    const cols = Math.max(...placed.map((t) => t.pos_x! + 1), 1);
    const rows = Math.max(...placed.map((t) => t.pos_y! + 1), 1);
    return (
      <div className="space-y-3">
        <div className="grid w-fit gap-2" style={{ gridTemplateColumns: `repeat(${cols}, auto)`, gridTemplateRows: `repeat(${rows}, auto)` }}>
          {placed.map((t) => (
            <div key={t.table_id} style={{ gridColumn: t.pos_x! + 1, gridRow: t.pos_y! + 1 }}>{tile(t)}</div>
          ))}
        </div>
        {rest.length > 0 && <div className="flex flex-wrap gap-2 border-t border-dashed border-line pt-3">{rest.map(tile)}</div>}
      </div>
    );
  }
  return (
    <div
      className={cn("grid gap-2", size === "M" ? "grid-cols-3" : "")}
      style={size === "S" ? { gridTemplateColumns: `repeat(${columns ?? "auto-fill"}, minmax(112px, 1fr))` } : undefined}
    >
      {tables.map(tile)}
    </div>
  );
}

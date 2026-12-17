import { Link2 } from "lucide-react";
import type { DiningTableStatus } from "../labels";
import { TABLE_STATUS_LABEL } from "../labels";
import { cn } from "./cn";

/** Màu ô bàn nền đặc theo 5 trạng thái (Design_GiaoDien v2 — Mục 1.3). */
export const TABLE_TONE: Record<DiningTableStatus, string> = {
  TRONG: "bg-tbl-trong-bg text-tbl-trong-fg border-tbl-trong-line",
  DA_DAT: "bg-tbl-dadat-bg text-tbl-dadat-fg border-transparent",
  CO_KHACH: "bg-tbl-cokhach-bg text-tbl-cokhach-fg border-transparent",
  CHO_THANH_TOAN: "bg-tbl-ctt-bg text-tbl-ctt-fg border-transparent",
  CHO_DON: "bg-tbl-chodon-bg text-tbl-chodon-fg border-transparent",
};

const SIZE = {
  S: "h-20 w-28 p-2 text-sm",
  M: "h-24 w-full p-2.5 text-sm",
  L: "h-28 w-32 p-3 text-base",
} as const;

export interface TableTileProps {
  tableNumber: string;
  status: DiningTableStatus;
  /** Dòng phụ: sức chứa / "Đặt 20:30" / "4kh · 45p" / tạm tính. */
  detail?: string;
  size?: keyof typeof SIZE;
  /** Chấm đỏ: có món xong chờ bưng. */
  hasReadyItems?: boolean;
  merged?: boolean;
  hasDeposit?: boolean;
  selected?: boolean;
  disabled?: boolean;
  onClick?: () => void;
}

/** Ô bàn vuông — dùng ở sơ đồ Lễ tân, Chạy bàn, Thu ngân, Quản lý. Luôn có nhãn chữ kèm màu. */
export function TableTile({
  tableNumber,
  status,
  detail,
  size = "S",
  hasReadyItems,
  merged,
  hasDeposit,
  selected,
  disabled,
  onClick,
}: TableTileProps) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      aria-pressed={selected}
      aria-label={`Bàn ${tableNumber} — ${TABLE_STATUS_LABEL[status]}${detail ? ` — ${detail}` : ""}`}
      className={cn(
        "relative flex flex-col items-start justify-between rounded-tile border text-left transition",
        "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand",
        TABLE_TONE[status],
        SIZE[size],
        selected && "ring-3 ring-brand ring-offset-2",
        disabled ? "cursor-not-allowed opacity-40" : "hover:brightness-95 active:scale-[0.98]",
      )}
    >
      <span className="flex w-full items-start justify-between gap-1">
        <span className="text-lg font-bold leading-none">{tableNumber}</span>
        <span className="flex items-center gap-1">
          {merged && <Link2 className="size-4" aria-label="Bàn ghép" />}
          {hasDeposit && <span className="text-xs font-bold" aria-label="Có tiền cọc">₫</span>}
          {hasReadyItems && <span className="size-3 rounded-full bg-danger ring-2 ring-white" aria-label="Có món chờ bưng" />}
        </span>
      </span>
      <span className="w-full">
        <span className="block truncate text-xs font-semibold opacity-80">
          {TABLE_STATUS_LABEL[status]}
        </span>
        {detail && <span className="tabular block truncate text-xs">{detail}</span>}
      </span>
    </button>
  );
}

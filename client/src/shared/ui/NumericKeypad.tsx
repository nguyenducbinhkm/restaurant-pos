import { Delete } from "lucide-react";
import { formatVnd } from "../format";
import { cn } from "./cn";

const KEYS = ["7", "8", "9", "4", "5", "6", "1", "2", "3", "000", "0", "DEL"] as const;
const MAX_DIGITS = 10; // tối đa 9.999.999.999 ₫

/**
 * Bàn phím số cảm ứng cho Thu ngân (tiền khách đưa, tiền đếm cuối ca) — phím 64×64px.
 * Giá trị là chuỗi chữ số; `quickAmounts` là các nút mệnh giá gợi ý.
 */
export function NumericKeypad({
  value,
  onChange,
  quickAmounts = [],
  className,
}: {
  value: string;
  onChange: (next: string) => void;
  quickAmounts?: { label: string; amount: number }[];
  className?: string;
}) {
  const press = (key: (typeof KEYS)[number]) => {
    if (key === "DEL") return onChange(value.slice(0, -1));
    const next = (value === "0" ? "" : value) + key;
    const trimmed = next.replace(/^0+(?=\d)/, "");
    if (trimmed.length <= MAX_DIGITS) onChange(trimmed);
  };
  return (
    <div className={cn("space-y-2", className)}>
      {quickAmounts.length > 0 && (
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
          {quickAmounts.map((q) => (
            <button
              key={q.label}
              type="button"
              onClick={() => onChange(String(q.amount))}
              className="h-12 rounded-lg border border-line bg-surface text-sm font-semibold hover:bg-brand-tint"
              title={formatVnd(q.amount)}
            >
              {q.label}
            </button>
          ))}
        </div>
      )}
      <div className="grid grid-cols-3 gap-2">
        {KEYS.map((k) => (
          <button
            key={k}
            type="button"
            onClick={() => press(k)}
            aria-label={k === "DEL" ? "Xóa 1 số" : k}
            className="tabular flex h-16 items-center justify-center rounded-lg border border-line bg-surface text-2xl font-semibold hover:bg-page active:bg-brand-tint"
          >
            {k === "DEL" ? <Delete className="size-6" aria-hidden /> : k}
          </button>
        ))}
      </div>
      <button
        type="button"
        onClick={() => onChange("")}
        className="h-11 w-full rounded-lg text-sm font-medium text-muted hover:bg-page"
      >
        Xóa hết
      </button>
    </div>
  );
}

/** Gợi ý mệnh giá tiền mặt từ số tiền cần trả: Đủ tiền, làm tròn 10k/50k/100k, 500k (NFR-USAB-04). */
export function suggestCashAmounts(due: number): { label: string; amount: number }[] {
  const roundUp = (step: number) => Math.ceil(due / step) * step;
  const amounts = [due, roundUp(10_000), roundUp(50_000), roundUp(100_000), roundUp(500_000)];
  const unique = [...new Set(amounts)].filter((a) => a >= due).slice(0, 4);
  return unique.map((a, i) => ({
    label: i === 0 ? "Đủ tiền" : `${new Intl.NumberFormat("vi-VN").format(a / 1000)}k`,
    amount: a,
  }));
}

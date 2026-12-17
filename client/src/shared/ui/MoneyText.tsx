import { formatVnd } from "../format";
import { cn } from "./cn";

/** Số tiền VND chuẩn "1.649.470 ₫", chữ số thẳng cột. */
export function MoneyText({
  value,
  className,
  negative,
  symbol = true,
}: {
  value: number | string | null | undefined;
  className?: string;
  /** Hiển thị dạng khấu trừ "−500.000 ₫". */
  negative?: boolean;
  symbol?: boolean;
}) {
  return (
    <span className={cn("tabular whitespace-nowrap", className)}>
      {negative ? "−" : ""}
      {formatVnd(value, symbol)}
    </span>
  );
}

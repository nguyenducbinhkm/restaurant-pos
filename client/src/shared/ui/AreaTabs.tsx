import { cn } from "./cn";

export interface AreaTab {
  id: number | "all";
  name: string;
  /** Số bàn đang có khách / tổng số bàn — chỉ số cân bằng tải khu vực. */
  occupied?: number;
  total?: number;
}

/** Tab khu vực kèm tải "Trong nhà · 10/12" (cân bằng tải khu vực — NV02). */
export function AreaTabs({
  tabs,
  value,
  onChange,
  className,
}: {
  tabs: AreaTab[];
  value: AreaTab["id"];
  onChange: (id: AreaTab["id"]) => void;
  className?: string;
}) {
  return (
    <div role="tablist" className={cn("flex gap-2 overflow-x-auto pb-1", className)}>
      {tabs.map((t) => {
        const active = t.id === value;
        const load = t.total ? (t.occupied ?? 0) / t.total : 0;
        return (
          <button
            key={t.id}
            role="tab"
            type="button"
            aria-selected={active}
            onClick={() => onChange(t.id)}
            className={cn(
              "touch-target shrink-0 rounded-full border px-4 text-sm font-semibold transition",
              active ? "border-brand bg-brand text-white" : "border-line bg-surface text-ink hover:bg-page",
            )}
          >
            {t.name}
            {t.total !== undefined && (
              <span
                className={cn(
                  "tabular ml-1.5 font-medium",
                  active ? "text-white/90" : load >= 0.85 ? "text-danger" : "text-muted",
                )}
              >
                {t.occupied === undefined ? `${t.total} bàn` : `${t.occupied}/${t.total}`}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
}

/** S05a — Quản lý: Quán lúc này (sơ đồ toàn quán chỉ xem + việc cần xử lý). Số liệu doanh thu ở Giai đoạn 10. */
import { AlertTriangle, Clock, Users } from "lucide-react";
import { useState } from "react";
import { useTableMap } from "@/shared/tables/api";
import { FloorView } from "@/shared/tables/FloorView";
import { AreaTabs } from "@/shared/ui/AreaTabs";
import { PageHeader } from "@/shared/ui/form";

export function ManagerLivePage() {
  const map = useTableMap();
  const [area, setArea] = useState<number | "all">("all");
  const d = map.data;
  const tables = d?.tables ?? [];
  const occupied = tables.filter((t) => t.status === "CO_KHACH" || t.status === "CHO_THANH_TOAN").length;
  const guests = tables.reduce((s, t) => s + (t.order?.is_primary ? t.order.guest_count : 0), 0);
  const late = tables.filter((t) => t.priority === "GREEN");
  const conflicts = tables.filter((t) => t.reservation?.conflict);
  return (
    <div className="pb-10">
      <PageHeader title="Quán lúc này" subtitle={d?.shift ? `${d.shift.shift_name} đang mở` : "Chưa có ca đang mở"} />
      <div className="space-y-4 px-4 sm:px-6">
        <div className="grid gap-3 sm:grid-cols-3">
          <Kpi icon={<Users />} label="Bàn có khách" value={`${occupied}/${tables.length}`} />
          <Kpi icon={<Users />} label="Khách đang ngồi" value={String(guests)} />
          <Kpi icon={<Clock />} label="Bàn có món chờ lâu" value={String(late.length)} tone={late.length ? "warn" : undefined} />
        </div>
        <div className="grid gap-4 xl:grid-cols-[1fr_320px]">
          <div className="min-w-0 space-y-3 rounded-xl border border-line bg-surface p-4">
            <AreaTabs value={area} onChange={setArea}
              tabs={[{ id: "all", name: "Toàn quán", occupied, total: tables.length },
                ...(d?.areas ?? []).map((a) => ({ id: a.area_id, name: a.area_name, occupied: a.occupied, total: a.total }))]} />
            <FloorView tables={tables.filter((t) => area === "all" || t.area_id === area)} layout={area === "all" ? "grid" : "plan"} />
          </div>
          <div className="space-y-2 rounded-xl border border-line bg-surface p-4">
            <h2 className="font-semibold">Cần xử lý</h2>
            {late.length + conflicts.length === 0 && <p className="text-sm text-muted">Không có việc gấp.</p>}
            {conflicts.map((t) => (
              <p key={`c${t.table_id}`} className="flex gap-2 rounded-lg bg-red-50 p-2 text-sm text-red-800">
                <AlertTriangle className="size-4 shrink-0" /> {t.table_number}: khách đặt sắp đến nhưng bàn vẫn có khách
              </p>
            ))}
            {late.map((t) => (
              <p key={`l${t.table_id}`} className="flex gap-2 rounded-lg bg-amber-50 p-2 text-sm text-amber-900">
                <Clock className="size-4 shrink-0" /> {t.table_number}: {t.priority_reason}
              </p>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

function Kpi({ icon, label, value, tone }: { icon: React.ReactNode; label: string; value: string; tone?: "warn" }) {
  return (
    <div className="flex items-center gap-3 rounded-xl border border-line bg-surface p-4">
      <span className={`flex size-10 items-center justify-center rounded-lg [&_svg]:size-5 ${tone ? "bg-amber-50 text-warning" : "bg-brand-tint text-brand"}`}>{icon}</span>
      <span>
        <span className="block text-sm text-muted">{label}</span>
        <span className="tabular block text-2xl font-bold">{value}</span>
      </span>
    </div>
  );
}

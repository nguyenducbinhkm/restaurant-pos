/** Quản lý: Cấu hình hệ thống động — VAT, khóa bàn đặt trước, No-show, ngưỡng màu KDS (UC-18 A3). */
import { useEffect, useState } from "react";
import { formatDateTime } from "@/shared/format";
import { Button } from "@/shared/ui/button";
import { ConfirmDialog } from "@/shared/ui/ConfirmDialog";
import { PageHeader } from "@/shared/ui/form";
import { Field, Input } from "@/shared/ui/input";
import { cn } from "@/shared/ui/cn";
import { adminApi, qk, useAdminMutation, useConfig, useInvalidateOn, type SystemConfig } from "./api";

export function ManagerSettingsPage() {
  const cfg = useConfig();
  useInvalidateOn("config.reloaded", [qk.config]);
  const [form, setForm] = useState<SystemConfig | null>(null);
  const [confirm, setConfirm] = useState(false);
  useEffect(() => { if (cfg.data) setForm(cfg.data); }, [cfg.data]);
  const save = useAdminMutation(adminApi.updateConfig, { invalidate: [qk.config], success: "Đã áp dụng cấu hình mới cho toàn quán" });
  if (!form || !cfg.data) return <p className="p-6 text-muted">Đang tải…</p>;

  const set = (k: keyof SystemConfig, v: number) => setForm({ ...form, [k]: v });
  const changes = (Object.keys(form) as (keyof SystemConfig)[]).filter((k) => k !== "updated_at" && form[k] !== cfg.data![k]);
  const invalid = form.kds_warn_red_min <= form.kds_warn_yellow_min || form.no_show_grace_min < 15 || form.no_show_grace_min > 30;

  return (
    <div className="max-w-2xl pb-10">
      <PageHeader title="Cấu hình hệ thống" subtitle={`Có hiệu lực ngay, không cần khởi động lại. Cập nhật lần cuối: ${formatDateTime(cfg.data.updated_at)}`} />
      <div className="space-y-6 px-6">
        <section className="rounded-xl border border-line bg-surface p-5">
          <h2 className="mb-3 font-semibold">Thuế VAT trên hóa đơn</h2>
          <div className="grid grid-cols-3 gap-2" role="radiogroup" aria-label="Thuế VAT">
            {[0, 8, 10].map((v) => (
              <button key={v} type="button" role="radio" aria-checked={form.vat_rate === v} onClick={() => set("vat_rate", v)}
                className={cn("h-12 rounded-lg border text-lg font-bold", form.vat_rate === v ? "border-brand bg-brand-tint text-brand-hover" : "border-line")}>
                {v}%
              </button>
            ))}
          </div>
        </section>
        <section className="grid gap-4 rounded-xl border border-line bg-surface p-5 sm:grid-cols-2">
          <h2 className="font-semibold sm:col-span-2">Đặt bàn trước</h2>
          <Field label="Khóa bàn trước giờ hẹn (phút)" htmlFor="lock">
            <Input id="lock" type="number" min={15} max={240} value={form.lock_before_minutes} onChange={(e) => set("lock_before_minutes", Number(e.target.value))} />
          </Field>
          <Field label="Giữ bàn chờ khách đến muộn (15–30 phút)" htmlFor="noshow">
            <Input id="noshow" type="number" min={15} max={30} value={form.no_show_grace_min} onChange={(e) => set("no_show_grace_min", Number(e.target.value))} />
          </Field>
        </section>
        <section className="grid gap-4 rounded-xl border border-line bg-surface p-5 sm:grid-cols-2">
          <h2 className="font-semibold sm:col-span-2">Màu cảnh báo thời gian chờ ở Bếp / Quầy bia</h2>
          <Field label="Chuyển vàng sau (phút)" htmlFor="yellow">
            <Input id="yellow" type="number" min={1} value={form.kds_warn_yellow_min} onChange={(e) => set("kds_warn_yellow_min", Number(e.target.value))} />
          </Field>
          <Field label="Chuyển đỏ sau (phút)" htmlFor="red" error={form.kds_warn_red_min <= form.kds_warn_yellow_min ? "Phải lớn hơn mốc vàng" : undefined}>
            <Input id="red" type="number" min={2} value={form.kds_warn_red_min} onChange={(e) => set("kds_warn_red_min", Number(e.target.value))} />
          </Field>
        </section>
        <div className="flex justify-end gap-2">
          <Button variant="ghost" disabled={!changes.length} onClick={() => setForm(cfg.data!)}>Hoàn tác</Button>
          <Button disabled={!changes.length || invalid} onClick={() => setConfirm(true)}>Lưu cấu hình</Button>
        </div>
      </div>
      <ConfirmDialog open={confirm} onOpenChange={setConfirm} title="Áp dụng cấu hình mới?" confirmLabel="Áp dụng"
        description="Thay đổi có hiệu lực ngay cho mọi thiết bị và được ghi vào nhật ký."
        onConfirm={async () => { await save.mutateAsync(Object.fromEntries(changes.map((k) => [k, form[k]]))); }} />
    </div>
  );
}

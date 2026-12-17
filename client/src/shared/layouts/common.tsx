import { LogOut, MoreVertical, type LucideIcon } from "lucide-react";
import { useState, type ReactNode } from "react";
import { NavLink } from "react-router";
import { logout } from "../auth/authApi";
import { useAuth } from "../auth/authStore";
import { ROLE_LABEL } from "../labels";
import { cn } from "../ui/cn";
import { Dialog, DialogContent } from "../ui/dialog";

export interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  badge?: number;
}

/** Tên & vai trò người đang đăng nhập. */
export function WhoAmI({ dark = false }: { dark?: boolean }) {
  const emp = useAuth((s) => s.employee);
  if (!emp) return null;
  return (
    <span className={cn("text-sm", dark ? "text-slate-300" : "text-muted")}>
      <span className={cn("font-semibold", dark ? "text-kds-ink" : "text-ink")}>{emp.full_name}</span> ·{" "}
      {ROLE_LABEL[emp.role_id]}
    </span>
  );
}

/** Menu phụ "⋯" chứa thao tác hiếm dùng (giao ca, cấu hình, đăng xuất…). */
export function MoreMenu({
  items = [],
  dark = false,
}: {
  items?: { label: string; icon: LucideIcon; onSelect: () => void }[];
  dark?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const all = [...items, { label: "Đăng xuất", icon: LogOut, onSelect: () => void logout() }];
  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        className={cn(
          "touch-target flex items-center justify-center rounded-lg",
          dark ? "text-kds-ink hover:bg-kds-card" : "text-ink hover:bg-page",
        )}
        aria-label="Thêm thao tác"
      >
        <MoreVertical className="size-6" />
      </button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent title="Thao tác khác" className="max-w-xs">
          <div className="space-y-1">
            <div className="mb-3">
              <WhoAmI />
            </div>
            {all.map((it) => (
              <button
                key={it.label}
                type="button"
                onClick={() => {
                  setOpen(false);
                  it.onSelect();
                }}
                className="flex h-12 w-full items-center gap-3 rounded-lg px-3 text-left font-medium hover:bg-page"
              >
                <it.icon className="size-5 text-muted" aria-hidden />
                {it.label}
              </button>
            ))}
          </div>
        </DialogContent>
      </Dialog>
    </>
  );
}

/** Thanh tab ngang (Lễ tân, Thu ngân). */
export function TopNav({ items }: { items: NavItem[] }) {
  return (
    <nav className="flex min-w-0 gap-1">
      {items.map((it) => (
        <NavLink
          key={it.to}
          to={it.to}
          title={it.label}
          aria-label={it.label}
          className={({ isActive }) =>
            cn(
              "flex h-11 shrink-0 items-center gap-2 rounded-lg px-3 text-sm font-semibold md:px-4",
              isActive ? "bg-brand-tint text-brand-hover" : "text-muted hover:bg-page hover:text-ink",
            )
          }
        >
          <it.icon className="size-5" aria-hidden />
          <span className="hidden md:inline">{it.label}</span>
          {it.badge ? <CountBadge n={it.badge} /> : null}
        </NavLink>
      ))}
    </nav>
  );
}

export function CountBadge({ n }: { n: number }) {
  return (
    <span className="tabular min-w-5 rounded-full bg-danger px-1.5 text-center text-xs font-bold leading-5 text-white">
      {n > 99 ? "99+" : n}
    </span>
  );
}

/** Nội dung tạm cho màn hình sẽ cài đặt ở các giai đoạn sau. */
export function ComingSoon({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <section className="mx-auto max-w-2xl px-4 py-12 text-center">
      <h1 className="text-xl font-bold">{title}</h1>
      <p className="mt-2 text-muted">Màn hình đang được xây dựng.</p>
      {children}
    </section>
  );
}

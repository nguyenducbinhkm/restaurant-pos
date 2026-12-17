/**
 * 5 khung giao diện theo vai trò (Design_GiaoDien v2 — Mục 2):
 *  Lễ tân (tablet/PC 2 cột) · Chạy bàn (điện thoại, 3 tab dưới) · KDS (toàn màn hình tối)
 *  · Thu ngân (POS) · Quản lý (web, menu trái).
 */
import { useQueryClient } from "@tanstack/react-query";
import {
  BarChart3,
  Bell,
  BookOpen,
  CalendarClock,
  CheckSquare,
  ClipboardCheck,
  ClipboardList,
  CookingPot,
  Expand,
  FileLock2,
  HandCoins,
  LayoutGrid,
  ListChecks,
  LogIn,
  LogOut as LogOutIcon,
  Map,
  Monitor,
  Receipt,
  Settings,
  UserCog,
  Utensils,
  Wallet,
  Wine,
} from "lucide-react";
import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router";
import { useIdleLock } from "../auth/useIdleLock";
import { useRealtime } from "../useRealtime";
import { cn } from "../ui/cn";
import { ConnectionDot, OfflineBanner } from "../ui/ConnectionDot";
import { CountBadge, MoreMenu, TopNav, WhoAmI, type NavItem } from "./common";
import { logout } from "../auth/authApi";
import { TABLE_MAP_KEY, useTableMap, type TableMap } from "../tables/api";
import { useAlerts } from "../orders/api";
import { wsClient } from "../wsClient";
import { toast } from "sonner";

function Brand({ dark = false, rail = false }: { dark?: boolean; rail?: boolean }) {
  return (
    <span className={cn("flex items-center gap-2 font-bold", dark ? "text-kds-ink" : "text-ink", rail && "justify-center lg:justify-start")}>
      <img src="/brand/logo-160.png" alt="" width={36} height={36} className={cn("size-9 shrink-0 object-contain", dark && "rounded-full bg-[#FFFBEB] p-0.5")} />
      <span className={cn("leading-tight", rail && "hidden lg:inline")}>Bia Hải Hưng</span>
    </span>
  );
}

// ------------------------------------------------------------------ Lễ tân
export function ReceptionLayout() {
  useRealtime();
  useIdleLock();
  // Cảnh báo E4 (bàn giữ còn khách) & khách đặt trễ hẹn — từ tác vụ nền mỗi phút
  useEffect(() => wsClient.on("table.lock_60m_alert", (p) => {
    const msg = String(p.message ?? "Có lịch đặt cần xử lý");
    if (p.kind === "LOCK_CONFLICT") toast.error(msg, { duration: 20000 });
    else toast.warning(msg, { duration: 15000 });
  }), []);
  const nav: NavItem[] = [
    { to: "/receptionist/tables", label: "Sơ đồ bàn", icon: LayoutGrid },
    { to: "/receptionist/reservations", label: "Sổ đặt bàn", icon: CalendarClock },
  ];
  return (
    <div className="flex min-h-full flex-col">
      <header className="flex h-16 items-center gap-2 border-b border-line bg-surface px-3 sm:gap-4 sm:px-4">
        <Brand rail />
        <TopNav items={nav} />
        <div className="ml-auto flex items-center gap-2 sm:gap-3">
          <ConnectionDot showLabel className="hidden sm:flex" />
          <ConnectionDot className="sm:hidden" />
          <span className="hidden md:block"><WhoAmI /></span>
          <MoreMenu />
        </div>
      </header>
      <OfflineBanner />
      <main className="flex-1">
        <Outlet />
      </main>
    </div>
  );
}

// ------------------------------------------------------------------ Chạy bàn (điện thoại)
export function WaiterLayout() {
  useRealtime();
  const navigate = useNavigate();
  const map = useTableMap();
  const qc = useQueryClient();
  const mine = map.data?.my_area_ids ?? [];
  const urgent = (map.data?.tables ?? []).filter((t) => mine.includes(t.area_id) && t.priority).length;
  const unread = useAlerts((s) => s.unread);
  useEffect(() => wsClient.on("item.ready_alert", (p) => {
    useAlerts.getState().push({ at: Date.now(), table_number: String(p.table_number), table_id: Number(p.table_id),
      order_id: Number(p.order_id), message: String(p.message ?? `Bàn ${p.table_number}: món đã xong`) });
    navigator.vibrate?.([200, 100, 200]);
    toast.info(String(p.message ?? "Có món đã xong"), { duration: 6000 });
  }), []);
  useEffect(() => wsClient.on("table.ready_for_release", (p) => {
    const data = qc.getQueryData<TableMap>(TABLE_MAP_KEY);
    const t = data?.tables.find((x) => x.table_id === Number(p.table_id));
    if (t && !(data?.my_area_ids ?? []).includes(t.area_id)) return;   // bàn khu khác ⇒ không làm phiền
    const message = `Bàn ${p.table_number} đã thanh toán — giải phóng bàn`;
    useAlerts.getState().push({ at: Date.now(), table_number: String(p.table_number), table_id: Number(p.table_id),
      order_id: Number(p.order_id), message });
    navigator.vibrate?.([200, 100, 200]);
    toast.info(message, { duration: 6000 });
  }), [qc]);
  const tabs: NavItem[] = [
    { to: "/waiter/tables", label: "Bàn của tôi", icon: LayoutGrid },
    { to: "/waiter/tasks", label: "Việc cần làm", icon: ListChecks, badge: urgent },
    { to: "/waiter/notifications", label: "Thông báo", icon: Bell, badge: unread },
  ];
  return (
    <div className="mx-auto flex min-h-full max-w-md flex-col bg-page">
      <header className="sticky top-0 z-20 flex h-14 items-center gap-2 border-b border-line bg-surface px-3">
        <div className="min-w-0 flex-1">
          <WhoAmI />
        </div>
        <ConnectionDot />
        <MoreMenu
          items={[
            { label: "Nhận ca", icon: LogIn, onSelect: () => navigate("/waiter/shift?tab=receive") },
            { label: "Giao ca", icon: ClipboardCheck, onSelect: () => navigate("/waiter/shift?tab=handover") },
          ]}
        />
      </header>
      <OfflineBanner message="Mất kết nối — đang lưu tạm, sẽ tự gửi khi có mạng." />
      <main className="flex-1 pb-20">
        <Outlet />
      </main>
      <nav className="safe-bottom fixed bottom-0 left-1/2 z-20 grid w-full max-w-md -translate-x-1/2 grid-cols-3 border-t border-line bg-surface">
        {tabs.map((t) => (
          <NavLink
            key={t.to}
            to={t.to}
            className={({ isActive }) =>
              cn(
                "flex h-16 flex-col items-center justify-center gap-1 text-xs font-semibold",
                isActive ? "text-brand" : "text-muted",
              )
            }
          >
            <span className="relative">
              <t.icon className="size-6" aria-hidden />
              {t.badge ? (
                <span className="absolute -right-3 -top-2">
                  <CountBadge n={t.badge} />
                </span>
              ) : null}
            </span>
            {t.label}
          </NavLink>
        ))}
      </nav>
    </div>
  );
}

// ------------------------------------------------------------------ KDS
const KDS_STATION_KEY = "rtsms.kds_station";

export function KdsLayout() {
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const station = pathname.startsWith("/kds/bar") ? "BEER_BAR" : "KITCHEN";
  useRealtime({ station });
  const [clock, setClock] = useState(() => new Date());

  // Thiết bị Quầy bia nhớ trạm: lần sau mở /kds/kitchen sẽ tự chuyển sang /kds/bar
  useEffect(() => {
    try {
      const saved = localStorage.getItem(KDS_STATION_KEY);
      if (saved === "BEER_BAR" && pathname === "/kds/kitchen") navigate("/kds/bar", { replace: true });
      else localStorage.setItem(KDS_STATION_KEY, station);
    } catch {
      /* bỏ qua */
    }
  }, [pathname, station, navigate]);

  useEffect(() => {
    const t = setInterval(() => setClock(new Date()), 1000);
    return () => clearInterval(t);
  }, []);

  // Giữ màn hình luôn sáng (Screen Wake Lock) khi trình duyệt hỗ trợ
  useEffect(() => {
    let lock: { release: () => Promise<void> } | null = null;
    const nav = navigator as Navigator & { wakeLock?: { request: (t: "screen") => Promise<typeof lock> } };
    nav.wakeLock?.request("screen").then((l) => (lock = l)).catch(() => undefined);
    return () => void lock?.release();
  }, []);

  const switchStation = () => {
    const next = station === "KITCHEN" ? "BEER_BAR" : "KITCHEN";
    try {
      localStorage.setItem(KDS_STATION_KEY, next);
    } catch {
      /* bỏ qua */
    }
    navigate(next === "KITCHEN" ? "/kds/kitchen" : "/kds/bar");
  };

  return (
    <div className="flex min-h-full flex-col bg-kds-bg text-kds-ink">
      <header className="flex h-16 items-center gap-4 border-b border-white/10 px-5">
        <Brand dark />
        <span className="flex items-center gap-2 rounded-lg bg-kds-card px-3 py-1.5 text-lg font-bold">
          {station === "KITCHEN" ? <CookingPot className="size-5" /> : <Wine className="size-5" />}
          {station === "KITCHEN" ? "BẾP" : "QUẦY BIA"}
        </span>
        <div className="ml-auto flex items-center gap-4">
          <ConnectionDot className="text-slate-300" showLabel />
          <span className="tabular text-2xl font-bold">
            {clock.toLocaleTimeString("vi-VN", { hour12: false })}
          </span>
          <button
            type="button"
            className="touch-target flex items-center justify-center rounded-lg hover:bg-kds-card"
            onClick={() => void document.documentElement.requestFullscreen?.().catch(() => undefined)}
            aria-label="Toàn màn hình"
          >
            <Expand className="size-6" />
          </button>
          <MoreMenu
            dark
            items={[{ label: station === "KITCHEN" ? "Chuyển sang Quầy bia" : "Chuyển sang Bếp", icon: Utensils, onSelect: switchStation }]}
          />
        </div>
      </header>
      <OfflineBanner message="Mất kết nối — phiếu mới sẽ được in ra máy in bếp." />
      <main className="flex-1">
        <Outlet />
      </main>
    </div>
  );
}

// ------------------------------------------------------------------ Thu ngân
export function CashierLayout() {
  useRealtime();
  useIdleLock();
  const nav: NavItem[] = [
    { to: "/cashier/pos", label: "Thanh toán", icon: Receipt },
    { to: "/cashier/deposits", label: "Xác nhận cọc", icon: HandCoins },
    { to: "/cashier/closing", label: "Đóng ca", icon: Wallet },
  ];
  return (
    <div className="flex min-h-full flex-col">
      <header className="flex h-16 items-center gap-2 border-b border-line bg-surface px-3 sm:gap-4 sm:px-4">
        <Brand rail />
        <TopNav items={nav} />
        <div className="ml-auto flex items-center gap-2 sm:gap-3">
          <ConnectionDot showLabel className="hidden sm:flex" />
          <ConnectionDot className="sm:hidden" />
          <span className="hidden md:block"><WhoAmI /></span>
          <MoreMenu
            items={[
              {
                label: "Mở màn hình khách",
                icon: Monitor,
                onSelect: () => window.open("/customer-display", "rtsms-customer", "popup,width=1024,height=768"),
              },
            ]}
          />
        </div>
      </header>
      <OfflineBanner message="Mất kết nối máy chủ — chưa thể thu tiền hoặc đóng ca." />
      <main className="flex-1">
        <Outlet />
      </main>
    </div>
  );
}

// ------------------------------------------------------------------ Quản lý
export function ManagerLayout() {
  useRealtime();
  useIdleLock();
  const navigate = useNavigate();
  useEffect(() => {
    const a = wsClient.on("incident.pending_approval", (p) => {
      toast.error(String(p.message ?? "Có sự cố cần duyệt"), { duration: 20000, action: { label: "Xem", onClick: () => navigate("/manager/approvals") } });
    });
    const b = wsClient.on("table.lost_item", (p) => toast.warning(`Bàn ${p.table_number}: khách để quên ${p.note || "đồ"}`));
    const c = wsClient.on("shift.closed", (p) => {
      if (p.status === "PENDING_APPROVAL") toast.info(String(p.message), { duration: 20000, action: { label: "Duyệt", onClick: () => navigate("/manager/approvals") } });
    });
    return () => { a(); b(); c(); };
  }, [navigate]);
  const nav: NavItem[] = [
    { to: "/manager/live", label: "Quán lúc này", icon: Map },
    { to: "/manager/reports", label: "Báo cáo", icon: BarChart3 },
    { to: "/manager/approvals", label: "Duyệt", icon: CheckSquare },
    { to: "/manager/menu", label: "Thực đơn & KM", icon: BookOpen },
    { to: "/manager/floor-shifts", label: "Sơ đồ bàn & Phân ca", icon: ClipboardList },
    { to: "/manager/accounts", label: "Tài khoản", icon: UserCog },
    { to: "/manager/audit", label: "Nhật ký", icon: FileLock2 },
  ];
  return (
    <div className="flex min-h-full">
      {/* Màn hẹp (< 1024px): thu gọn thành thanh biểu tượng — tránh tràn ngang trên tablet / điện thoại */}
      <aside className="sticky top-0 flex h-dvh w-16 shrink-0 flex-col overflow-y-auto border-r border-line bg-surface p-2 lg:w-60 lg:p-3">
        <div className="px-1 py-3 lg:px-2">
          <Brand rail />
        </div>
        <nav className="mt-2 flex flex-1 flex-col gap-1">
          {nav.map((it) => (
            <NavLink
              key={it.to}
              to={it.to}
              title={it.label}
              aria-label={it.label}
              className={({ isActive }) =>
                cn(
                  "flex h-11 items-center justify-center gap-3 rounded-lg px-3 text-sm font-semibold lg:justify-start",
                  isActive ? "bg-brand-tint text-brand-hover" : "text-muted hover:bg-page hover:text-ink",
                )
              }
            >
              <it.icon className="size-5 shrink-0" aria-hidden />
              <span className="hidden lg:inline">{it.label}</span>
            </NavLink>
          ))}
        </nav>
        <div className="space-y-1 border-t border-line pt-3">
          <NavLink
            to="/manager/settings"
            title="Cấu hình hệ thống"
            aria-label="Cấu hình hệ thống"
            className="flex h-11 items-center justify-center gap-3 rounded-lg px-3 text-sm font-semibold text-muted hover:bg-page lg:justify-start"
          >
            <Settings className="size-5 shrink-0" aria-hidden /> <span className="hidden lg:inline">Cấu hình hệ thống</span>
          </NavLink>
          <div className="hidden px-3 py-2 lg:block">
            <WhoAmI />
          </div>
          <button
            type="button"
            onClick={() => void logout()}
            title="Đăng xuất"
            aria-label="Đăng xuất"
            className="flex h-11 w-full items-center justify-center gap-3 rounded-lg px-3 text-sm font-semibold text-muted hover:bg-page lg:justify-start"
          >
            <LogOutIcon className="size-5 shrink-0" aria-hidden /> <span className="hidden lg:inline">Đăng xuất</span>
          </button>
        </div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-12 items-center justify-end border-b border-line bg-surface px-4">
          <ConnectionDot showLabel />
        </header>
        <OfflineBanner />
        <main className="flex-1">
          <Outlet />
        </main>
      </div>
    </div>
  );
}

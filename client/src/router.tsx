/** Bản đồ điều hướng theo vai trò (Design_GiaoDien v2 — Mục 2). */
import { createBrowserRouter, Navigate } from "react-router";
import { CashierClosingPage, CashierDepositsPage, CashierPosPage } from "@/modules/cashier-pos/pages";
import { CustomerDisplayPage } from "@/modules/customer-display/CustomerDisplayPage";
import { KdsBarPage, KdsKitchenPage } from "@/modules/kds/pages";
import {
  ManagerAccountsPage,
  ManagerApprovalsPage,
  ManagerAuditPage,
  ManagerFloorShiftsPage,
  ManagerLivePage,
  ManagerMenuPage,
  ManagerReportsPage,
  ManagerSettingsPage,
} from "@/modules/manager-web/pages";
import { ReceptionTablesPage, ReservationsPage } from "@/modules/receptionist/pages";
import {
  WaiterNotificationsPage,
  WaiterOrderPage,
  WaiterShiftPage,
  WaiterTableDetailPage,
  WaiterTablesPage,
  WaiterTasksPage,
} from "@/modules/waiter-mobile/pages";
import { LoginPage } from "@/pages/LoginPage";
import { NotFoundPage } from "@/pages/NotFoundPage";
import { UiKitPage } from "@/pages/UiKitPage";
import { HomeRedirect, RequireRole } from "@/shared/auth/RequireRole";
import {
  CashierLayout,
  KdsLayout,
  ManagerLayout,
  ReceptionLayout,
  WaiterLayout,
} from "@/shared/layouts/RoleLayouts";

export const routes = [
  { path: "/", element: <HomeRedirect /> },
  { path: "/login", element: <LoginPage /> },
  {
    path: "/receptionist",
    element: (
      <RequireRole roles={["RECEPTIONIST"]}>
        <ReceptionLayout />
      </RequireRole>
    ),
    children: [
      { index: true, element: <Navigate to="tables" replace /> },
      { path: "tables", element: <ReceptionTablesPage /> },
      { path: "reservations", element: <ReservationsPage /> },
    ],
  },
  {
    path: "/waiter",
    element: (
      <RequireRole roles={["WAITER"]}>
        <WaiterLayout />
      </RequireRole>
    ),
    children: [
      { index: true, element: <Navigate to="tables" replace /> },
      { path: "tables", element: <WaiterTablesPage /> },
      { path: "tasks", element: <WaiterTasksPage /> },
      { path: "notifications", element: <WaiterNotificationsPage /> },
      { path: "table/:tableId", element: <WaiterTableDetailPage /> },
      { path: "table/:tableId/order", element: <WaiterOrderPage /> },
      { path: "shift", element: <WaiterShiftPage /> },
    ],
  },
  {
    path: "/kds",
    element: (
      <RequireRole roles={["KITCHEN_BAR"]}>
        <KdsLayout />
      </RequireRole>
    ),
    children: [
      { index: true, element: <Navigate to="kitchen" replace /> },
      { path: "kitchen", element: <KdsKitchenPage /> },
      { path: "bar", element: <KdsBarPage /> },
    ],
  },
  {
    path: "/cashier",
    element: (
      <RequireRole roles={["CASHIER"]}>
        <CashierLayout />
      </RequireRole>
    ),
    children: [
      { index: true, element: <Navigate to="pos" replace /> },
      { path: "pos", element: <CashierPosPage /> },
      { path: "deposits", element: <CashierDepositsPage /> },
      { path: "closing", element: <CashierClosingPage /> },
    ],
  },
  { path: "/customer-display", element: <CustomerDisplayPage /> },
  {
    path: "/manager",
    element: (
      <RequireRole roles={["MANAGER"]}>
        <ManagerLayout />
      </RequireRole>
    ),
    children: [
      { index: true, element: <Navigate to="live" replace /> },
      { path: "live", element: <ManagerLivePage /> },
      { path: "reports", element: <ManagerReportsPage /> },
      { path: "approvals", element: <ManagerApprovalsPage /> },
      { path: "menu", element: <ManagerMenuPage /> },
      { path: "floor-shifts", element: <ManagerFloorShiftsPage /> },
      { path: "accounts", element: <ManagerAccountsPage /> },
      { path: "audit", element: <ManagerAuditPage /> },
      { path: "settings", element: <ManagerSettingsPage /> },
    ],
  },
  ...(import.meta.env.DEV ? [{ path: "/dev/ui", element: <UiKitPage /> }] : []),
  { path: "*", element: <NotFoundPage /> },
];

export const router = createBrowserRouter(routes);

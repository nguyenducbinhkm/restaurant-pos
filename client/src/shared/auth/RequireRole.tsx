import { useEffect, type ReactNode } from "react";
import { Navigate, useLocation } from "react-router";
import { toast } from "sonner";
import type { RoleId } from "../labels";
import { useAuth } from "./authStore";

/**
 * Chặn tuyến theo vai trò ở phía giao diện (lớp 1). Lớp 2 là `require_roles` ở FastAPI (403).
 *  - Chưa đăng nhập ⇒ về /login (nhớ trang định mở).
 *  - Sai vai trò ⇒ về màn hình mặc định của chính mình + thông báo.
 */
export function RequireRole({ roles, children }: { roles: RoleId[]; children: ReactNode }) {
  const { token, employee } = useAuth();
  const location = useLocation();
  const forbidden = Boolean(token && employee && !roles.includes(employee.role_id));

  useEffect(() => {
    if (forbidden) toast.error("Bạn không có quyền mở màn hình đó.");
  }, [forbidden]);

  if (!token || !employee) {
    const next = encodeURIComponent(location.pathname + location.search);
    return <Navigate to={`/login?next=${next}`} replace />;
  }
  if (forbidden) return <Navigate to={employee.default_screen} replace />;
  return <>{children}</>;
}

/** Trang gốc "/": về màn hình mặc định của vai trò hoặc màn hình đăng nhập. */
export function HomeRedirect() {
  const employee = useAuth((s) => s.employee);
  return <Navigate to={employee ? employee.default_screen : "/login"} replace />;
}

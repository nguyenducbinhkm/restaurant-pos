/** S00 — Đăng nhập (UC-01). Một cổng duy nhất cho 5 vai trò; sau đăng nhập mở đúng màn hình mặc định. */
import { zodResolver } from "@hookform/resolvers/zod";
import { Eye, EyeOff, Lock } from "lucide-react";
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { Navigate, useNavigate, useSearchParams } from "react-router";
import { z } from "zod";
import { ApiError } from "@/shared/apiClient";
import { login } from "@/shared/auth/authApi";
import { useAuth } from "@/shared/auth/authStore";
import { Button } from "@/shared/ui/button";
import { Field, Input } from "@/shared/ui/input";

const schema = z.object({
  username: z.string().trim().min(1, "Vui lòng nhập tên đăng nhập"),
  password: z.string().min(1, "Vui lòng nhập mật khẩu"),
});
type FormValues = z.infer<typeof schema>;

/** Tuyến `next` chỉ được dùng nếu thuộc phân hệ của vai trò vừa đăng nhập. */
function safeNext(next: string | null, defaultScreen: string): string {
  if (!next || !next.startsWith("/") || next.startsWith("//")) return defaultScreen;
  const area = defaultScreen.split("/")[1];
  return next.split("/")[1] === area ? next : defaultScreen;
}

export function LoginPage() {
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const { employee, logoutReason } = useAuth();
  const [showPw, setShowPw] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [lockSeconds, setLockSeconds] = useState(0);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<FormValues>({ resolver: zodResolver(schema), defaultValues: { username: "", password: "" } });

  useEffect(() => {
    if (lockSeconds <= 0) return;
    const t = setInterval(() => setLockSeconds((s) => s - 1), 1000);
    return () => clearInterval(t);
  }, [lockSeconds]);

  if (employee) return <Navigate to={employee.default_screen} replace />;

  const onSubmit = handleSubmit(async ({ username, password }) => {
    setError(null);
    try {
      const emp = await login(username, password);
      navigate(safeNext(params.get("next"), emp.default_screen), { replace: true });
    } catch (e) {
      const err = e as ApiError;
      if (err.code === "ERR_ACCOUNT_TEMPORARILY_LOCKED") {
        setLockSeconds(Number(err.details.retry_after_seconds ?? 300));
        setError(null);
        return;
      }
      const remaining = err.details?.remaining_attempts as number | undefined;
      setError(remaining !== undefined && remaining <= 2 ? `${err.message} Còn ${remaining} lần thử.` : err.message);
    }
  });

  const mm = String(Math.floor(lockSeconds / 60)).padStart(2, "0");
  const ss = String(lockSeconds % 60).padStart(2, "0");
  const now = new Date();

  return (
    <main className="flex min-h-full items-center justify-center px-4 py-10">
      <div className="w-full max-w-sm">
        <div className="mb-8 text-center">
          <img src="/brand/logo.png" alt="" width={144} height={144} className="mx-auto mb-2 size-36 object-contain" />
          <h1 className="text-2xl font-bold">Nhà hàng Bia Hải Hưng</h1>
          <p className="text-sm text-muted">
            Phục vụ bàn ·{" "}
            {now.toLocaleDateString("vi-VN", { weekday: "long", day: "2-digit", month: "2-digit", year: "numeric" })}
          </p>
        </div>

        {logoutReason && (
          <div role="status" className="mb-4 rounded-lg bg-amber-50 px-4 py-3 text-sm text-amber-900">
            {logoutReason}
          </div>
        )}

        <form onSubmit={onSubmit} noValidate className="space-y-4 rounded-2xl border border-line bg-surface p-6 shadow-sm">
          <Field label="Tên đăng nhập" htmlFor="username" error={errors.username?.message}>
            <Input
              id="username"
              autoComplete="username"
              autoCapitalize="none"
              autoFocus
              invalid={Boolean(errors.username)}
              {...register("username")}
            />
          </Field>
          <Field label="Mật khẩu" htmlFor="password" error={errors.password?.message}>
            <div className="relative">
              <Input
                id="password"
                type={showPw ? "text" : "password"}
                autoComplete="current-password"
                className="pr-12"
                invalid={Boolean(errors.password)}
                {...register("password")}
              />
              <button
                type="button"
                onClick={() => setShowPw((v) => !v)}
                className="touch-target absolute right-0 top-0 flex items-center justify-center text-muted"
                aria-label={showPw ? "Ẩn mật khẩu" : "Hiện mật khẩu"}
              >
                {showPw ? <EyeOff className="size-5" /> : <Eye className="size-5" />}
              </button>
            </div>
          </Field>

          {error && (
            <p role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-sm text-danger">
              {error}
            </p>
          )}
          {lockSeconds > 0 && (
            <p role="alert" className="flex items-center gap-2 rounded-lg bg-red-50 px-3 py-2 text-sm text-danger">
              <Lock className="size-4" aria-hidden /> Nhập sai quá 5 lần. Thử lại sau{" "}
              <span className="tabular font-bold">
                {mm}:{ss}
              </span>
            </p>
          )}

          <Button type="submit" size="lg" block disabled={isSubmitting || lockSeconds > 0}>
            {isSubmitting ? "Đang đăng nhập…" : "Đăng nhập"}
          </Button>
          <p className="text-center text-xs text-muted">Nhập sai 5 lần liên tiếp tài khoản sẽ bị khóa 5 phút.</p>
        </form>
      </div>
    </main>
  );
}

/**
 * apiClient — axios dùng chung cho 5 phân hệ.
 *  - Gắn `Authorization: Bearer <jwt>` và `X-Device-Id`.
 *  - Bóc JSON Envelope `{data, meta}` → trả thẳng `data`.
 *  - Chuẩn hóa lỗi `{error: {code, message, details}}` → ApiError (thông báo tiếng Việt theo labels.ts).
 *  - 401 ⇒ xóa phiên & quay về màn hình đăng nhập.
 */
import axios, { AxiosError, type AxiosRequestConfig } from "axios";
import { useAuth } from "./auth/authStore";
import { getDeviceId } from "./auth/deviceId";
import { errorMessage } from "./labels";

export class ApiError extends Error {
  constructor(
    public code: string,
    message: string,
    public status: number,
    public details: Record<string, unknown> = {},
  ) {
    super(message);
    this.name = "ApiError";
  }
}

interface ErrorBody {
  error?: { code?: string; message?: string; details?: Record<string, unknown> };
}

const http = axios.create({ baseURL: "/api/v1", timeout: 15_000 });

http.interceptors.request.use((config) => {
  const token = useAuth.getState().token;
  config.headers.set("X-Device-Id", getDeviceId());
  if (token) config.headers.set("Authorization", `Bearer ${token}`);
  return config;
});

const SESSION_END_CODES = new Set([
  "ERR_UNAUTHORIZED",
  "ERR_TOKEN_EXPIRED",
  "ERR_SESSION_REVOKED",
  "ERR_SESSION_IDLE_TIMEOUT",
]);

export function toApiError(err: unknown): ApiError {
  if (err instanceof ApiError) return err;
  if (axios.isAxiosError(err)) {
    const e = err as AxiosError<ErrorBody>;
    if (!e.response) return new ApiError("ERR_NETWORK", errorMessage("ERR_NETWORK"), 0);
    const body = e.response.data?.error;
    const code = body?.code ?? `HTTP_${e.response.status}`;
    // Ưu tiên câu thông báo đã chuẩn hóa ở client; nếu không có thì dùng câu server trả về.
    return new ApiError(code, errorMessage(code, body?.message), e.response.status, body?.details ?? {});
  }
  return new ApiError("ERR_INTERNAL", errorMessage("ERR_INTERNAL"), 0);
}

http.interceptors.response.use(
  (res) => res,
  (err) => {
    const apiErr = toApiError(err);
    const hadSession = Boolean(useAuth.getState().token);
    const isLogin = (err as AxiosError).config?.url?.includes("/auth/login");
    if (apiErr.status === 401 && hadSession && !isLogin && SESSION_END_CODES.has(apiErr.code)) {
      useAuth.getState().clear(apiErr.message);
    }
    return Promise.reject(apiErr);
  },
);

async function call<T>(config: AxiosRequestConfig): Promise<T> {
  const res = await http.request<{ data: T }>(config);
  return res.data.data;
}

export const api = {
  get: <T>(url: string, params?: Record<string, unknown>) => call<T>({ method: "GET", url, params }),
  post: <T>(url: string, body?: unknown, config?: AxiosRequestConfig) =>
    call<T>({ method: "POST", url, data: body, ...config }),
  patch: <T>(url: string, body?: unknown) => call<T>({ method: "PATCH", url, data: body }),
  put: <T>(url: string, body?: unknown) => call<T>({ method: "PUT", url, data: body }),
  del: <T>(url: string) => call<T>({ method: "DELETE", url }),
  /** Lệnh cần chống gửi trùng (gửi bếp, thanh toán): truyền khóa UUID cố định cho 1 lần bấm. */
  postIdempotent: <T>(url: string, body: unknown, idempotencyKey: string) =>
    call<T>({ method: "POST", url, data: body, headers: { "X-Idempotency-Key": idempotencyKey } }),
};

export { http };

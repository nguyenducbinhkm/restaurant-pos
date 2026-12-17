/** Mã thiết bị (X-Device-Id) — tự sinh 1 lần và lưu trên máy, người dùng không phải nhập. */
const KEY = "rtsms.device_id";

function safeGet(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function safeSet(key: string, value: string): void {
  try {
    localStorage.setItem(key, value);
  } catch {
    /* chế độ riêng tư: bỏ qua, mỗi lần tải lại sẽ sinh mã mới */
  }
}

let memo: string | null = null;

export function getDeviceId(): string {
  if (memo) return memo;
  let id = safeGet(KEY);
  if (!id) {
    const kind = /Mobi|Android|iPhone/i.test(navigator.userAgent) ? "PHONE" : "WEB";
    id = `${kind}-${crypto.randomUUID().slice(0, 8).toUpperCase()}`;
    safeSet(KEY, id);
  }
  memo = id;
  return id;
}

export { safeGet, safeSet };

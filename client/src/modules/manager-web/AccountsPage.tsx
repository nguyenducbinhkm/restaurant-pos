/** S06c — Quản lý: Tài khoản nhân viên & phân quyền RBAC (UC-19). */
import { zodResolver } from "@hookform/resolvers/zod";
import { KeyRound, Lock, Plus, Search, ShieldCheck, Unlock, UserCog } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { useAuth } from "@/shared/auth/authStore";
import { formatDateTime } from "@/shared/format";
import { ROLE_LABEL, type RoleId } from "@/shared/labels";
import { Button } from "@/shared/ui/button";
import { Dialog, DialogContent } from "@/shared/ui/dialog";
import { Badge, DataTable, PageHeader, Select, Td, Th } from "@/shared/ui/form";
import { Field, Input } from "@/shared/ui/input";
import { adminApi, qk, useAdminMutation, useEmployees, type Employee } from "./api";

const ROLES = Object.keys(ROLE_LABEL) as RoleId[];
const passwordRule = z.string().min(8, "Ít nhất 8 ký tự").max(128)
  .regex(/[A-Za-zÀ-ỹ]/, "Phải có chữ").regex(/\d/, "Phải có số");

/** Đồng hồ độ mạnh mật khẩu: 0–4. */
export function passwordScore(pw: string): number {
  let s = 0;
  if (pw.length >= 8) s++;
  if (/[A-Za-z]/.test(pw) && /\d/.test(pw)) s++;
  if (/[A-Z]/.test(pw) && /[a-z]/.test(pw)) s++;
  if (/[^A-Za-z0-9]/.test(pw) || pw.length >= 12) s++;
  return s;
}

function StrengthMeter({ value }: { value: string }) {
  const score = passwordScore(value);
  const label = ["Rất yếu", "Yếu", "Tạm được", "Khá", "Mạnh"][score];
  const color = ["bg-red-500", "bg-red-500", "bg-amber-500", "bg-emerald-500", "bg-emerald-600"][score];
  return (
    <div aria-live="polite" className="space-y-1">
      <div className="flex gap-1">{[0, 1, 2, 3].map((i) => <span key={i} className={`h-1.5 flex-1 rounded ${i < score ? color : "bg-slate-200"}`} />)}</div>
      <p className="text-xs text-muted">Độ mạnh: {label}</p>
    </div>
  );
}

type Action = { kind: "create" } | { kind: "role" | "password" | "lock"; emp: Employee };

export function ManagerAccountsPage() {
  const me = useAuth((s) => s.employee);
  const [q, setQ] = useState("");
  const [role, setRole] = useState("");
  const [status, setStatus] = useState("");
  const [action, setAction] = useState<Action | null>(null);
  const list = useEmployees({ q: q || undefined, role_id: role || undefined, status: status || undefined });
  return (
    <div className="pb-10">
      <PageHeader title="Tài khoản nhân viên" subtitle="Khóa tài khoản sẽ đăng xuất nhân viên đó ngay trên mọi thiết bị."
        actions={<Button onClick={() => setAction({ kind: "create" })}><Plus /> Thêm nhân viên</Button>} />
      <div className="space-y-4 px-6">
        <div className="flex flex-wrap gap-3">
          <div className="relative min-w-64 flex-1">
            <Search className="pointer-events-none absolute left-3 top-3 size-5 text-muted" aria-hidden />
            <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Tìm theo tên, tên đăng nhập, SĐT…" className="pl-10" aria-label="Tìm nhân viên" />
          </div>
          <Select value={role} onChange={(e) => setRole(e.target.value)} className="w-44" aria-label="Lọc vai trò">
            <option value="">Mọi vai trò</option>
            {ROLES.map((r) => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}
          </Select>
          <Select value={status} onChange={(e) => setStatus(e.target.value)} className="w-40" aria-label="Lọc trạng thái">
            <option value="">Mọi trạng thái</option><option value="ACTIVE">Đang hoạt động</option><option value="LOCKED">Đã khóa</option>
          </Select>
        </div>
        <DataTable head={<><Th>Họ tên</Th><Th>Tên đăng nhập</Th><Th>Vai trò</Th><Th>Trạng thái</Th><Th>Đăng nhập gần nhất</Th><Th /></>}
          empty={list.isLoading ? "Đang tải…" : "Không có nhân viên nào."}>
          {list.data?.map((e) => {
            const self = e.employee_id === me?.employee_id;
            return (
              <tr key={e.employee_id}>
                <Td className="whitespace-nowrap"><span className="font-semibold">{e.full_name}</span>{self && <Badge tone="info" className="ml-2">Bạn</Badge>}{e.phone && <span className="block text-xs text-muted">{e.phone}</span>}</Td>
                <Td className="tabular">{e.username}</Td>
                <Td className="whitespace-nowrap">{ROLE_LABEL[e.role_id]}</Td>
                <Td className="whitespace-nowrap">{e.status === "ACTIVE" ? <Badge tone="success">Đang hoạt động</Badge> : <Badge tone="danger">Đã khóa</Badge>}</Td>
                <Td className="tabular whitespace-nowrap text-xs">{formatDateTime(e.last_login_at) || "—"}</Td>
                <Td className="whitespace-nowrap text-right">
                  <Button variant="ghost" size="sm" disabled={self} onClick={() => setAction({ kind: "role", emp: e })}><UserCog /> Vai trò</Button>
                  <Button variant="ghost" size="sm" onClick={() => setAction({ kind: "password", emp: e })}><KeyRound /> Mật khẩu</Button>
                  <Button variant="ghost" size="sm" disabled={self} className={e.status === "ACTIVE" ? "text-danger" : ""} onClick={() => setAction({ kind: "lock", emp: e })}>
                    {e.status === "ACTIVE" ? <><Lock /> Khóa</> : <><Unlock /> Mở khóa</>}
                  </Button>
                </Td>
              </tr>
            );
          })}
        </DataTable>
      </div>
      {action?.kind === "create" && <CreateDialog onClose={() => setAction(null)} />}
      {action?.kind === "role" && <RoleDialog emp={action.emp} onClose={() => setAction(null)} />}
      {action?.kind === "password" && <PasswordDialog emp={action.emp} onClose={() => setAction(null)} />}
      {action?.kind === "lock" && <LockDialog emp={action.emp} onClose={() => setAction(null)} />}
    </div>
  );
}

const createSchema = z.object({
  full_name: z.string().trim().min(1, "Nhập họ tên").max(100),
  username: z.string().trim().min(3, "Ít nhất 3 ký tự").max(50).regex(/^[a-z0-9_.]+$/, "Chỉ dùng chữ thường không dấu, số, _ ."),
  phone: z.string().trim().regex(/^(0\d{9})?$/, "SĐT gồm 10 số, bắt đầu bằng 0").optional(),
  role_id: z.enum(ROLES as [RoleId, ...RoleId[]]),
  password: passwordRule,
});
type CreateValues = z.infer<typeof createSchema>;

function CreateDialog({ onClose }: { onClose: () => void }) {
  const { register, handleSubmit, watch, formState: { errors } } = useForm<CreateValues>({
    resolver: zodResolver(createSchema), defaultValues: { full_name: "", username: "", phone: "", role_id: "WAITER", password: "" },
  });
  const create = useAdminMutation(adminApi.createEmployee, { invalidate: [["admin", "employees"]], success: (e) => `Đã tạo tài khoản ${e.username}` });
  const submit = handleSubmit((v) => create.mutate({ ...v, phone: v.phone || null }, { onSuccess: onClose }));
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent title="Thêm nhân viên" description="Giao tên đăng nhập và mật khẩu ban đầu cho nhân viên sau khi tạo.">
        <form onSubmit={submit} className="space-y-4" noValidate>
          <Field label="Họ tên" htmlFor="c-name" error={errors.full_name?.message}><Input id="c-name" {...register("full_name")} /></Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Tên đăng nhập" htmlFor="c-user" error={errors.username?.message}><Input id="c-user" autoCapitalize="none" {...register("username")} /></Field>
            <Field label="Số điện thoại" htmlFor="c-phone" error={errors.phone?.message}><Input id="c-phone" inputMode="tel" {...register("phone")} /></Field>
          </div>
          <Field label="Vai trò" htmlFor="c-role">
            <Select id="c-role" {...register("role_id")}>{ROLES.map((r) => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}</Select>
          </Field>
          <Field label="Mật khẩu ban đầu" htmlFor="c-pw" error={errors.password?.message}>
            <Input id="c-pw" type="text" autoComplete="new-password" {...register("password")} />
          </Field>
          <StrengthMeter value={watch("password")} />
          <Button type="submit" block size="lg" disabled={create.isPending}>Tạo tài khoản</Button>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function RoleDialog({ emp, onClose }: { emp: Employee; onClose: () => void }) {
  const [role, setRole] = useState<RoleId>(emp.role_id);
  const [reason, setReason] = useState("");
  const save = useAdminMutation(adminApi.updateEmployee, { invalidate: [["admin", "employees"]], success: "Đã đổi vai trò — nhân viên cần đăng nhập lại" });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent title={`Đổi vai trò: ${emp.full_name}`} description="Nhân viên sẽ bị đăng xuất để nhận quyền mới.">
        <div className="space-y-4">
          <Field label="Vai trò mới" htmlFor="r-role">
            <Select id="r-role" value={role} onChange={(e) => setRole(e.target.value as RoleId)}>{ROLES.map((r) => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}</Select>
          </Field>
          <Field label="Lý do" htmlFor="r-reason"><Input id="r-reason" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Chuyển sang làm Thu ngân" /></Field>
          <Button block size="lg" disabled={role === emp.role_id || save.isPending}
            onClick={() => save.mutate({ id: emp.employee_id, role_id: role, reason: reason || undefined }, { onSuccess: onClose })}>
            <ShieldCheck /> Lưu vai trò
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}

function PasswordDialog({ emp, onClose }: { emp: Employee; onClose: () => void }) {
  const [pw, setPw] = useState("");
  const parsed = passwordRule.safeParse(pw);
  const save = useAdminMutation(adminApi.resetPassword, { invalidate: [qk.employees()], success: "Đã đặt lại mật khẩu" });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent title={`Đặt lại mật khẩu: ${emp.full_name}`} description="Nhân viên sẽ phải đăng nhập lại bằng mật khẩu mới.">
        <div className="space-y-4">
          <Field label="Mật khẩu mới" htmlFor="pw-new" error={pw && !parsed.success ? parsed.error.issues[0]?.message : undefined}>
            <Input id="pw-new" type="text" autoComplete="new-password" value={pw} onChange={(e) => setPw(e.target.value)} />
          </Field>
          <StrengthMeter value={pw} />
          <Button block size="lg" disabled={!parsed.success || save.isPending}
            onClick={() => save.mutate({ id: emp.employee_id, new_password: pw }, { onSuccess: onClose })}>Đặt lại mật khẩu</Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}

function LockDialog({ emp, onClose }: { emp: Employee; onClose: () => void }) {
  const locking = emp.status === "ACTIVE";
  const [reason, setReason] = useState("");
  const save = useAdminMutation(adminApi.setEmployeeStatus, { invalidate: [["admin", "employees"]], success: locking ? "Đã khóa tài khoản và đăng xuất trên mọi thiết bị" : "Đã mở khóa tài khoản" });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent title={`${locking ? "Khóa" : "Mở khóa"} tài khoản ${emp.full_name}?`}
        description={locking ? "Nhân viên bị đăng xuất ngay. Lịch sử bán hàng của nhân viên được giữ nguyên." : undefined}>
        <div className="space-y-4">
          <Field label="Lý do (bắt buộc)" htmlFor="l-reason"><Input id="l-reason" value={reason} onChange={(e) => setReason(e.target.value)} placeholder={locking ? "Nghỉ việc" : "Đi làm lại"} /></Field>
          <Button block size="lg" variant={locking ? "danger" : "primary"} disabled={reason.trim().length < 3 || save.isPending}
            onClick={() => save.mutate({ id: emp.employee_id, status: locking ? "LOCKED" : "ACTIVE", reason }, { onSuccess: onClose })}>
            {locking ? "Khóa tài khoản" : "Mở khóa"}
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}

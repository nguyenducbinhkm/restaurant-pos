/** S06a — Quản lý: Thực đơn, Danh mục & Khuyến mãi (UC-17). */
import { zodResolver } from "@hookform/resolvers/zod";
import { ImageDown, ImageUp, Pencil, Plus, Search } from "lucide-react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useMemo, useRef, useState } from "react";
import { toast } from "sonner";
import { api, ApiError } from "@/shared/apiClient";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { formatDateTime, formatVnd } from "@/shared/format";
import { STATION_LABEL } from "@/shared/labels";
import { Button } from "@/shared/ui/button";
import { ConfirmDialog } from "@/shared/ui/ConfirmDialog";
import { Dialog, DialogContent } from "@/shared/ui/dialog";
import { Badge, Checkbox, DataTable, PageHeader, Select, Sheet, Tabs, Td, Th } from "@/shared/ui/form";
import { Field, Input } from "@/shared/ui/input";
import { MenuThumb } from "@/shared/ui/MenuThumb";
import { MoneyText } from "@/shared/ui/MoneyText";
import {
  adminApi,
  qk,
  useAdminMutation,
  useCategories,
  useInvalidateOn,
  useMenuItems,
  usePromotions,
  type Category,
  type MenuItem,
  type Promotion,
} from "./api";

type Tab = "items" | "categories" | "promotions";

export function ManagerMenuPage() {
  const [tab, setTab] = useState<Tab>("items");
  useInvalidateOn("menu.updated", [["admin", "menu"], qk.categories]);
  useInvalidateOn("menu.out_of_stock", [["admin", "menu"]]);
  return (
    <div className="pb-10">
      <PageHeader title="Thực đơn & Khuyến mãi" subtitle="Món mới và giá mới chỉ áp dụng cho lượt gọi từ bây giờ." />
      <div className="px-4 sm:px-6">
        <Tabs<Tab>
          value={tab}
          onChange={setTab}
          items={[
            { value: "items", label: "Món ăn & đồ uống" },
            { value: "categories", label: "Danh mục" },
            { value: "promotions", label: "Khuyến mãi" },
          ]}
        />
        <div className="pt-5">
          {tab === "items" && <ItemsTab />}
          {tab === "categories" && <CategoriesTab />}
          {tab === "promotions" && <PromotionsTab />}
        </div>
      </div>
    </div>
  );
}

// ================================================================ Món
function ItemsTab() {
  const [q, setQ] = useState("");
  const [category, setCategory] = useState("");
  const [station, setStation] = useState("");
  const [status, setStatus] = useState("");
  const [editing, setEditing] = useState<MenuItem | "new" | null>(null);
  const cats = useCategories();
  const filters = useMemo(
    () => ({
      q: q || undefined,
      category_id: category ? Number(category) : undefined,
      station_id: station || undefined,
      status: status || undefined,
    }),
    [q, category, station, status],
  );
  const items = useMenuItems(filters);
  const qc = useQueryClient();
  const sync = useMutation({
    mutationFn: () => api.post<{ total_images: number; matched: unknown[]; skipped_existing: unknown[]; unmatched_items: unknown[] }>(
      "/admin/menu-items/images/sync"),
    onSuccess: (r) => {
      toast.success(`Tìm thấy ${r.total_images} ảnh · gắn ${r.matched.length} món` +
        (r.skipped_existing.length ? ` · giữ nguyên ${r.skipped_existing.length} món đã có ảnh` : "") +
        (r.unmatched_items.length ? ` · ${r.unmatched_items.length} món chưa có ảnh trùng tên` : ""), { duration: 8000 });
      void qc.invalidateQueries({ queryKey: ["admin"] });
      void qc.invalidateQueries({ queryKey: ["menu"] });
    },
    onError: (e) => toast.error((e as ApiError).message, { duration: 10000 }),
  });

  return (
    <>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div className="relative min-w-64 flex-1">
          <Search className="pointer-events-none absolute left-3 top-3 size-5 text-muted" aria-hidden />
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Tìm theo tên hoặc mã món…" className="pl-10" aria-label="Tìm món" />
        </div>
        <Select value={category} onChange={(e) => setCategory(e.target.value)} className="w-48" aria-label="Lọc danh mục">
          <option value="">Tất cả danh mục</option>
          {cats.data?.map((c) => <option key={c.category_id} value={c.category_id}>{c.category_name}</option>)}
        </Select>
        <Select value={station} onChange={(e) => setStation(e.target.value)} className="w-40" aria-label="Lọc trạm">
          <option value="">Mọi trạm</option>
          <option value="KITCHEN">Bếp</option>
          <option value="BEER_BAR">Quầy bia</option>
        </Select>
        <Select value={status} onChange={(e) => setStatus(e.target.value)} className="w-40" aria-label="Lọc trạng thái">
          <option value="">Mọi trạng thái</option>
          <option value="SELLING">Đang bán</option>
          <option value="OUT_OF_STOCK">Hết món</option>
          <option value="DISABLED">Ngừng bán</option>
        </Select>
        <Button variant="secondary" disabled={sync.isPending} onClick={() => sync.mutate()}><ImageDown /> {sync.isPending ? "Đang lấy ảnh…" : "Lấy ảnh từ Supabase"}</Button>
        <Button onClick={() => setEditing("new")}><Plus /> Thêm món</Button>
      </div>
      <DataTable
        empty={items.isLoading ? "Đang tải…" : "Không có món nào khớp bộ lọc."}
        head={<><Th>Mã</Th><Th>Tên món</Th><Th>Danh mục</Th><Th>Trạm</Th><Th className="text-right">Giá</Th><Th>Trạng thái</Th><Th /></>}
      >
        {items.data?.map((m) => (
          <tr key={m.menu_item_id} className={m.is_active ? "" : "opacity-60"}>
            <Td className="tabular whitespace-nowrap text-muted">{m.item_code}</Td>
            <Td>
              <span className="flex items-center gap-3">
              <MenuThumb id={m.menu_item_id} imageUrl={m.image_url} name={m.name} className="size-10" />
              <span>
              <span className="font-semibold">{m.name}</span>
              <span className="ml-2 inline-flex flex-wrap gap-1 whitespace-nowrap">
                {m.is_quick_pick && <Badge tone="brand">Gọi nhiều</Badge>}
                {m.is_special && <Badge tone="info">Đặc biệt</Badge>}
                {m.is_sealed_packaged && <Badge>Đóng chai/lon</Badge>}
              </span>
              </span>
              </span>
            </Td>
            <Td className="whitespace-nowrap">{m.category_name}</Td>
            <Td className="whitespace-nowrap">{STATION_LABEL[m.station_id]}</Td>
            <Td className="whitespace-nowrap text-right"><MoneyText value={m.current_price} className="font-semibold" /> <span className="text-xs text-muted">/{m.unit}</span></Td>
            <Td className="whitespace-nowrap">
              {!m.is_active ? <Badge>Ngừng bán</Badge> : m.availability_status === "OUT_OF_STOCK" ? <Badge tone="danger">Hết món</Badge> : <Badge tone="success">Đang bán</Badge>}
            </Td>
            <Td className="text-right">
              <Button variant="ghost" size="sm" onClick={() => setEditing(m)}><Pencil /> Sửa</Button>
            </Td>
          </tr>
        ))}
      </DataTable>
      {editing && <MenuItemSheet item={editing === "new" ? null : editing} categories={cats.data ?? []} onClose={() => setEditing(null)} />}
    </>
  );
}

const itemSchema = z.object({
  item_code: z.string().trim().min(1, "Nhập mã món").max(20).regex(/^[A-Za-z0-9\-_.]+$/, "Chỉ dùng chữ, số, - _ ."),
  name: z.string().trim().min(1, "Nhập tên món").max(100),
  category_id: z.coerce.number().int().positive("Chọn danh mục"),
  station_id: z.enum(["KITCHEN", "BEER_BAR"], { message: "Chọn trạm chế biến" }),
  current_price: z.coerce.number().int("Giá là số nguyên đồng").min(0, "Giá không được âm").max(99_999_999),
  unit: z.string().trim().min(1, "Nhập đơn vị").max(20),
  prep_time_minutes: z.coerce.number().int().min(0).max(240),
  is_special: z.boolean(),
  is_sealed_packaged: z.boolean(),
  is_quick_pick: z.boolean(),
  image_url: z.string().trim().max(500).optional(),
});
type ItemForm = z.input<typeof itemSchema>;
type ItemValues = z.output<typeof itemSchema>;

function MenuItemSheet({ item, categories, onClose }: { item: MenuItem | null; categories: Category[]; onClose: () => void }) {
  const isNew = !item;
  const { register, handleSubmit, formState: { errors }, watch, setValue } = useForm<ItemForm, unknown, ItemValues>({
    resolver: zodResolver(itemSchema),
    defaultValues: item
      ? { ...item, image_url: item.image_url ?? "" }
      : { item_code: "", name: "", category_id: categories[0]?.category_id ?? 0, station_id: "KITCHEN", current_price: 0, unit: "phần",
          prep_time_minutes: 10, is_special: false, is_sealed_packaged: false, is_quick_pick: false, image_url: "" },
  });
  const [pending, setPending] = useState<ItemValues | null>(null);
  const [confirmDisable, setConfirmDisable] = useState(false);
  const invalidate = [["admin", "menu"], qk.categories];
  const create = useAdminMutation(adminApi.createItem, { invalidate, success: (m) => `Đã thêm món ${m.name}` });
  const update = useAdminMutation(adminApi.updateItem, { invalidate, success: (m) => `Đã lưu ${m.name}` });
  const disable = useAdminMutation(adminApi.disableItem, {
    invalidate,
    success: (r) => (r.action === "DELETED" ? "Đã xóa món (chưa từng bán)" : "Đã ngừng bán món — lịch sử hóa đơn được giữ nguyên"),
  });

  const persist = async (v: ItemValues) => {
    const body = { ...v, image_url: v.image_url || null };
    if (isNew) await create.mutateAsync(body);
    else await update.mutateAsync({ id: item.menu_item_id, ...body });
    onClose();
  };
  const onSubmit = handleSubmit((v) => {
    if (!isNew && v.current_price !== item.current_price) setPending(v); // xác nhận đổi giá (Snapshot Price)
    else void persist(v).catch(() => undefined);
  });
  const station = watch("station_id");

  return (
    <Sheet
      open
      onOpenChange={(o) => !o && onClose()}
      title={isNew ? "Thêm món mới" : `Sửa: ${item.name}`}
      description={isNew ? undefined : `Mã ${item.item_code}`}
      footer={
        <div className="flex gap-3">
          {!isNew && (item.is_active ? (
            <Button variant="secondary" className="text-danger" onClick={() => setConfirmDisable(true)}>Ngừng bán</Button>
          ) : (
            <Button variant="secondary" onClick={() => update.mutate({ id: item.menu_item_id, is_active: true }, { onSuccess: onClose })}>Bán lại</Button>
          ))}
          <Button className="flex-1" onClick={onSubmit} disabled={create.isPending || update.isPending}>Lưu</Button>
        </div>
      }
    >
      <form onSubmit={onSubmit} className="space-y-4" noValidate>
        <div className="grid grid-cols-3 gap-3">
          <Field label="Mã món" htmlFor="item_code" error={errors.item_code?.message}>
            <Input id="item_code" {...register("item_code")} invalid={!!errors.item_code} />
          </Field>
          <div className="col-span-2">
            <Field label="Tên món" htmlFor="name" error={errors.name?.message}>
              <Input id="name" {...register("name")} invalid={!!errors.name} />
            </Field>
          </div>
        </div>
        <Field label="Danh mục" htmlFor="category_id" error={errors.category_id?.message}>
          <Select id="category_id" {...register("category_id")}>
            {categories.map((c) => <option key={c.category_id} value={c.category_id}>{c.category_name}</option>)}
          </Select>
        </Field>
        <Field label="Trạm chế biến (bắt buộc)" htmlFor="station" error={errors.station_id?.message}>
          <div id="station" className="grid grid-cols-2 gap-2" role="radiogroup">
            {(["KITCHEN", "BEER_BAR"] as const).map((s) => (
              <button key={s} type="button" role="radio" aria-checked={station === s} onClick={() => setValue("station_id", s)}
                className={`h-11 rounded-lg border text-sm font-semibold ${station === s ? "border-brand bg-brand-tint text-brand-hover" : "border-line"}`}>
                {s === "KITCHEN" ? "Bếp món ăn" : "Quầy bia & đồ uống"}
              </button>
            ))}
          </div>
        </Field>
        <div className="grid grid-cols-3 gap-3">
          <div className="col-span-2">
            <Field label="Giá bán (đồng)" htmlFor="current_price" error={errors.current_price?.message}>
              <Input id="current_price" type="number" inputMode="numeric" step={1000} {...register("current_price")} invalid={!!errors.current_price} />
            </Field>
          </div>
          <Field label="Đơn vị" htmlFor="unit" error={errors.unit?.message}>
            <Input id="unit" {...register("unit")} />
          </Field>
        </div>
        <Field label="Thời gian chế biến dự kiến (phút)" htmlFor="prep" error={errors.prep_time_minutes?.message}>
          <Input id="prep" type="number" inputMode="numeric" {...register("prep_time_minutes")} />
        </Field>
        <div className="rounded-lg border border-line px-3">
          <Checkbox label="Ghim vào hàng “Gọi nhiều”" hint="Hiện nút 1 chạm trên màn hình ghi món của Chạy bàn" {...register("is_quick_pick")} />
          <Checkbox label="Đồ đóng chai / lon" hint="Được trả lại khi còn nguyên nắp lúc kiểm đồ" {...register("is_sealed_packaged")} />
          <Checkbox label="Món đặc biệt của quán" {...register("is_special")} />
        </div>
        {!isNew && <ImageUploader item={item} />}
        <Field label="Ảnh món — đường dẫn (tự điền khi tải ảnh / đồng bộ Supabase)" htmlFor="image_url" error={errors.image_url?.message}>
          <Input id="image_url" placeholder="https://…" {...register("image_url")} />
        </Field>
      </form>

      <ConfirmDialog
        open={Boolean(pending)}
        onOpenChange={(o) => !o && setPending(null)}
        title="Đổi giá món?"
        description={pending && item ? `${formatVnd(item.current_price)} → ${formatVnd(pending.current_price)}` : undefined}
        confirmLabel="Đổi giá"
        onConfirm={() => persist(pending!)}
      >
        <p className="rounded-lg bg-amber-50 p-3 text-sm text-amber-900">
          Giá mới chỉ áp dụng cho món gọi từ bây giờ. Các bàn đang ngồi giữ nguyên giá cũ. Thao tác được ghi vào nhật ký.
        </p>
      </ConfirmDialog>
      {!isNew && (
        <ConfirmDialog
          open={confirmDisable}
          onOpenChange={setConfirmDisable}
          title={`Ngừng bán ${item.name}?`}
          description="Món sẽ ẩn khỏi màn hình gọi món. Nếu món chưa từng được bán, món sẽ bị xóa hẳn."
          confirmLabel="Ngừng bán"
          tone="danger"
          onConfirm={async () => { await disable.mutateAsync(item.menu_item_id); onClose(); }}
        />
      )}
    </Sheet>
  );
}

// ================================================================ Danh mục
function CategoriesTab() {
  const cats = useCategories();
  const [editing, setEditing] = useState<Category | "new" | null>(null);
  const save = useAdminMutation(adminApi.saveCategory, { invalidate: [qk.categories, ["admin", "menu"]], success: "Đã lưu danh mục" });
  const [name, setName] = useState("");
  const [order, setOrder] = useState(0);
  const open = (c: Category | "new") => {
    setEditing(c);
    setName(c === "new" ? "" : c.category_name);
    setOrder(c === "new" ? (cats.data?.length ?? 0) + 1 : c.display_order);
  };
  return (
    <>
      <div className="mb-4 flex justify-end"><Button onClick={() => open("new")}><Plus /> Thêm danh mục</Button></div>
      <DataTable head={<><Th>Thứ tự</Th><Th>Danh mục</Th><Th>Số món đang bán</Th><Th>Trạng thái</Th><Th /></>}>
        {cats.data?.map((c) => (
          <tr key={c.category_id}>
            <Td className="tabular">{c.display_order}</Td>
            <Td className="font-semibold">{c.category_name}</Td>
            <Td className="tabular">{c.active_item_count}</Td>
            <Td>{c.is_active ? <Badge tone="success">Đang dùng</Badge> : <Badge>Ẩn</Badge>}</Td>
            <Td className="space-x-1 text-right">
              <Button variant="ghost" size="sm" onClick={() => open(c)}><Pencil /> Sửa</Button>
              <Button variant="ghost" size="sm" onClick={() => save.mutate({ id: c.category_id, category_name: c.category_name, display_order: c.display_order, is_active: !c.is_active })}>
                {c.is_active ? "Ẩn" : "Hiện"}
              </Button>
            </Td>
          </tr>
        ))}
      </DataTable>
      <Dialog open={Boolean(editing)} onOpenChange={(o) => !o && setEditing(null)}>
        {editing && (
          <DialogContent title={editing === "new" ? "Thêm danh mục" : "Sửa danh mục"}>
            <div className="space-y-4">
              <Field label="Tên danh mục" htmlFor="cat-name"><Input id="cat-name" value={name} onChange={(e) => setName(e.target.value)} /></Field>
              <Field label="Thứ tự hiển thị" htmlFor="cat-order"><Input id="cat-order" type="number" value={order} onChange={(e) => setOrder(Number(e.target.value))} /></Field>
              <Button block size="lg" disabled={!name.trim() || save.isPending} onClick={() =>
                save.mutate(
                  { id: editing === "new" ? undefined : editing.category_id, category_name: name, display_order: order, is_active: editing === "new" ? true : editing.is_active },
                  { onSuccess: () => setEditing(null) },
                )}>Lưu</Button>
            </div>
          </DialogContent>
        )}
      </Dialog>
    </>
  );
}

// ================================================================ Khuyến mãi
const promoSchema = z
  .object({
    promo_code: z.string().trim().min(2, "Mã tối thiểu 2 ký tự").max(20).regex(/^[A-Za-z0-9\-_]+$/, "Chỉ dùng chữ, số, - _"),
    name: z.string().trim().min(1, "Nhập tên chương trình").max(100),
    discount_type: z.enum(["PERCENT", "AMOUNT"]),
    discount_value: z.coerce.number().positive("Mức giảm phải lớn hơn 0"),
    valid_from: z.string().min(1, "Chọn ngày bắt đầu"),
    valid_to: z.string().min(1, "Chọn ngày kết thúc"),
  })
  .refine((v) => v.valid_to >= v.valid_from, { path: ["valid_to"], message: "Ngày kết thúc phải sau ngày bắt đầu" })
  .refine((v) => v.discount_type === "AMOUNT" || v.discount_value <= 100, { path: ["discount_value"], message: "Tối đa 100%" });
type PromoForm = z.input<typeof promoSchema>;
type PromoValues = z.output<typeof promoSchema>;

function PromotionsTab() {
  const promos = usePromotions();
  const [creating, setCreating] = useState(false);
  const toggle = useAdminMutation(adminApi.updatePromotion, { invalidate: [qk.promotions], success: "Đã cập nhật khuyến mãi" });
  return (
    <>
      <div className="mb-4 flex justify-end"><Button onClick={() => setCreating(true)}><Plus /> Thêm khuyến mãi</Button></div>
      <DataTable head={<><Th>Mã</Th><Th>Tên chương trình</Th><Th>Mức giảm</Th><Th>Hiệu lực</Th><Th>Trạng thái</Th><Th /></>}>
        {promos.data?.map((p: Promotion) => (
          <tr key={p.promotion_id}>
            <Td className="tabular font-semibold">{p.promo_code}</Td>
            <Td>{p.name}</Td>
            <Td className="tabular">{p.discount_type === "PERCENT" ? `${p.discount_value}%` : formatVnd(p.discount_value)}</Td>
            <Td className="tabular text-xs">{formatDateTime(p.valid_from)} → {formatDateTime(p.valid_to)}</Td>
            <Td>{p.is_running ? <Badge tone="success">Đang áp dụng</Badge> : p.is_active ? <Badge tone="warning">Ngoài thời gian</Badge> : <Badge>Đã tắt</Badge>}</Td>
            <Td className="text-right">
              <Button variant="ghost" size="sm" onClick={() => toggle.mutate({ id: p.promotion_id, is_active: !p.is_active })}>
                {p.is_active ? "Tắt" : "Bật"}
              </Button>
            </Td>
          </tr>
        ))}
      </DataTable>
      {creating && <PromotionDialog onClose={() => setCreating(false)} />}
    </>
  );
}

function PromotionDialog({ onClose }: { onClose: () => void }) {
  const today = new Date().toISOString().slice(0, 10);
  const { register, handleSubmit, formState: { errors } } = useForm<PromoForm, unknown, PromoValues>({
    resolver: zodResolver(promoSchema),
    defaultValues: { promo_code: "", name: "", discount_type: "PERCENT", discount_value: 5, valid_from: today, valid_to: today },
  });
  const create = useAdminMutation(adminApi.createPromotion, { invalidate: [qk.promotions], success: "Đã tạo khuyến mãi" });
  const submit = handleSubmit((v) =>
    create.mutate(
      { ...v, valid_from: `${v.valid_from}T00:00:00+07:00`, valid_to: `${v.valid_to}T23:59:59+07:00`, is_active: true },
      { onSuccess: onClose },
    ),
  );
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent title="Thêm khuyến mãi">
        <form onSubmit={submit} className="space-y-4" noValidate>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Mã" htmlFor="p-code" error={errors.promo_code?.message}><Input id="p-code" {...register("promo_code")} /></Field>
            <Field label="Loại giảm" htmlFor="p-type">
              <Select id="p-type" {...register("discount_type")}><option value="PERCENT">Theo %</option><option value="AMOUNT">Số tiền</option></Select>
            </Field>
          </div>
          <Field label="Tên chương trình" htmlFor="p-name" error={errors.name?.message}><Input id="p-name" {...register("name")} /></Field>
          <Field label="Mức giảm" htmlFor="p-val" error={errors.discount_value?.message}><Input id="p-val" type="number" {...register("discount_value")} /></Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Từ ngày" htmlFor="p-from" error={errors.valid_from?.message}><Input id="p-from" type="date" {...register("valid_from")} /></Field>
            <Field label="Đến ngày" htmlFor="p-to" error={errors.valid_to?.message}><Input id="p-to" type="date" {...register("valid_to")} /></Field>
          </div>
          <Button type="submit" block size="lg" disabled={create.isPending}>Tạo khuyến mãi</Button>
        </form>
      </DialogContent>
    </Dialog>
  );
}


/** Tải ảnh món lên Supabase Storage (qua máy chủ — trình duyệt không giữ khóa). */
function ImageUploader({ item }: { item: MenuItem }) {
  const qc = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const [url, setUrl] = useState(item.image_url);
  const up = useMutation({
    mutationFn: (f: File) => {
      const fd = new FormData();
      fd.append("file", f);
      return api.post<{ image_url: string }>(`/admin/menu-items/${item.menu_item_id}/image`, fd);
    },
    onSuccess: (r) => {
      setUrl(r.image_url);
      toast.success("Đã tải ảnh lên Supabase");
      void qc.invalidateQueries({ queryKey: ["admin"] });
      void qc.invalidateQueries({ queryKey: ["menu"] });
    },
    onError: (e) => toast.error((e as ApiError).message),
  });
  return (
    <div className="flex items-center gap-4 rounded-xl border border-line p-3">
      <MenuThumb id={item.menu_item_id} imageUrl={url} name={item.name} className="size-20" />
      <div className="flex-1 text-sm text-muted">JPG / PNG / WEBP, tối đa 3 MB. Ảnh lưu ở Supabase Storage, thư mục <code>menu/</code>.</div>
      <input ref={input} type="file" accept="image/jpeg,image/png,image/webp" hidden
        onChange={(e) => { const f = e.target.files?.[0]; if (f) up.mutate(f); e.target.value = ""; }} />
      <Button type="button" variant="secondary" disabled={up.isPending} onClick={() => input.current?.click()}>
        <ImageUp /> {up.isPending ? "Đang tải…" : url ? "Đổi ảnh" : "Tải ảnh"}
      </Button>
    </div>
  );
}

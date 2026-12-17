/** Ảnh món (Supabase Storage qua /media — trình duyệt không cần khóa). Chưa có ảnh / ảnh lỗi ⇒ ô chữ cái đầu. */
import { useState } from "react";
import { cn } from "./cn";

export const menuImageSrc = (id: number, imageUrl: string | null | undefined) =>
  imageUrl ? `/media/menu-items/${id}?v=${encodeURIComponent(imageUrl)}` : null;

export function MenuThumb({ id, imageUrl, name, className }: { id: number; imageUrl?: string | null; name: string; className?: string }) {
  const [broken, setBroken] = useState(false);
  const src = menuImageSrc(id, imageUrl);
  if (!src || broken) {
    return (
      <span aria-hidden className={cn("flex size-12 shrink-0 items-center justify-center rounded-lg bg-brand-tint text-sm font-bold text-brand-hover", className)}>
        {name.trim().charAt(0).toUpperCase()}
      </span>
    );
  }
  return <img src={src} alt="" loading="lazy" onError={() => setBroken(true)} className={cn("size-12 shrink-0 rounded-lg object-cover", className)} />;
}

import { useState, type ReactNode } from "react";
import { Button } from "./button";
import { Dialog, DialogContent } from "./dialog";

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: string;
  confirmLabel?: string;
  cancelLabel?: string;
  tone?: "primary" | "danger" | "success";
  /** Có thể trả Promise: nút xác nhận bị khóa trong lúc chờ để chống bấm đúp. */
  onConfirm: () => void | Promise<void>;
  children?: ReactNode;
}

/** Hộp xác nhận cho thao tác không hoàn tác được (hủy món, giải phóng bàn, thu tiền, chốt ca…). */
export function ConfirmDialog({
  open,
  onOpenChange,
  title,
  description,
  confirmLabel = "Xác nhận",
  cancelLabel = "Quay lại",
  tone = "primary",
  onConfirm,
  children,
}: Props) {
  const [busy, setBusy] = useState(false);
  const handle = async () => {
    setBusy(true);
    try {
      await onConfirm();
      onOpenChange(false);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog open={open} onOpenChange={(o) => !busy && onOpenChange(o)}>
      <DialogContent title={title} description={description}>
        {children}
        <div className="mt-5 grid grid-cols-2 gap-3">
          <Button variant="secondary" size="lg" onClick={() => onOpenChange(false)} disabled={busy}>
            {cancelLabel}
          </Button>
          <Button variant={tone} size="lg" onClick={handle} disabled={busy}>
            {busy ? "Đang xử lý…" : confirmLabel}
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}

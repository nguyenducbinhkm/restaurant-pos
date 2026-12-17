"""UC-20 — Báo cáo doanh thu (BC-20) & tra cứu nhật ký kiểm toán (Giai đoạn 10).

Doanh thu tính theo giao dịch thanh toán SUCCESS (thời điểm `paid_at`) — không theo thời điểm mở bàn, nên bàn vắt ca
chỉ được tính 1 lần. Món bán chạy tính từ dòng hóa đơn PAID (giá đã chốt). Tốc độ KDS: phút từ lúc gửi phiếu tới lúc
món xong theo trạm. Giới hạn khoảng ≤ 366 ngày.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, text

from app.domain.enums import AuditAction, InvoiceStatus, OrderItemStatus, PaymentStatus
from app.domain.models import AuditLog, Employee, Invoice, InvoiceLine, OrderItem, OrderTicket, PaymentTransaction
from app.infra.audit import AuditLogService
from app.infra.clock import iso
from app.infra.errors import BadRequestError
from app.infra.subsystems.report_export.exporter import ReportDTO

METHOD_VI = {"CASH": "Tiền mặt", "VIETQR": "VietQR", "CARD": "Thẻ", "DEPOSIT": "Tiền cọc"}
STATION_VI = {"KITCHEN": "Bếp", "BEER_BAR": "Quầy bia"}


class ReportService:
    def __init__(self, session) -> None:
        self.s = session

    def revenue(self, d_from: date, d_to: date) -> dict[str, Any]:
        if d_to < d_from:
            raise BadRequestError("Ngày kết thúc phải sau ngày bắt đầu.", code="ERR_VALIDATION")
        if (d_to - d_from).days > 366:
            raise BadRequestError("Chỉ xem tối đa 366 ngày mỗi lần.", code="ERR_RANGE_TOO_LARGE")
        start = datetime.combine(d_from, datetime.min.time())
        end = datetime.combine(d_to + timedelta(days=1), datetime.min.time())
        ok = (PaymentTransaction.status == PaymentStatus.SUCCESS, PaymentTransaction.paid_at >= start,
              PaymentTransaction.paid_at < end)
        # Gom nhóm ngay trong MySQL (chỉ mục ix_pay_status_paid) — không kéo từng giao dịch về Python
        by_method = {m.value: int(a) for m, a in self.s.execute(
            select(PaymentTransaction.method, func.sum(PaymentTransaction.amount)).where(*ok)
            .group_by(PaymentTransaction.method)).all()}
        hour_col = func.hour(PaymentTransaction.paid_at)
        by_hour = {int(h): int(a) for h, a in self.s.execute(
            select(hour_col, func.sum(PaymentTransaction.amount)).where(*ok).group_by(hour_col)).all()}
        day_col = func.date(PaymentTransaction.paid_at)
        by_day = {str(d): {"revenue": int(a), "invoices": int(n)} for d, a, n in self.s.execute(
            select(day_col, func.sum(PaymentTransaction.amount), func.count(func.distinct(PaymentTransaction.invoice_id)))
            .where(*ok).group_by(day_col)).all()}
        paid_ids = select(PaymentTransaction.invoice_id).where(*ok).scalar_subquery()
        invoice_count = self.s.scalar(select(func.count(func.distinct(PaymentTransaction.invoice_id))).where(*ok)) or 0
        agg = self.s.execute(select(func.coalesce(func.sum(Invoice.subtotal), 0), func.coalesce(func.sum(Invoice.discount_amount), 0),
                                    func.coalesce(func.sum(Invoice.vat_amount), 0), func.coalesce(func.sum(Invoice.deposit_deducted), 0))
                             .where(Invoice.invoice_id.in_(paid_ids), Invoice.status == InvoiceStatus.PAID)).one()
        top = self.s.execute(
            select(InvoiceLine.item_name, func.sum(InvoiceLine.quantity).label("qty"), func.sum(InvoiceLine.line_total).label("total"))
            .join(Invoice).where(Invoice.invoice_id.in_(paid_ids), Invoice.status == InvoiceStatus.PAID)
            .group_by(InvoiceLine.item_name).order_by(func.sum(InvoiceLine.line_total).desc()).limit(10)).all()
        secs = func.timestampdiff(text("SECOND"), OrderTicket.sent_at, OrderItem.ready_at)
        speed = self.s.execute(
            select(OrderItem.station_id, func.count(), func.avg(secs), func.max(secs))
            .join(OrderTicket, OrderTicket.ticket_id == OrderItem.ticket_id)
            .where(OrderItem.ready_at.is_not(None), OrderTicket.sent_at >= start, OrderTicket.sent_at < end,
                   OrderItem.item_status.in_([OrderItemStatus.SAN_SANG, OrderItemStatus.DA_PHUC_VU]))
            .group_by(OrderItem.station_id)).all()
        total = sum(by_method.values())
        return {
            "from": d_from.isoformat(), "to": d_to.isoformat(),
            "totals": {"revenue": total, "invoice_count": int(invoice_count), "subtotal": int(agg[0]), "discount": int(agg[1]),
                       "vat": int(agg[2]), "deposit_applied": int(agg[3]),
                       "avg_invoice": round(total / invoice_count) if invoice_count else 0},
            "by_method": [{"method": k, "label": METHOD_VI[k], "amount": v} for k, v in sorted(by_method.items(), key=lambda x: -x[1])],
            "by_hour": [{"hour": h, "amount": by_hour.get(h, 0)} for h in range(24) if by_hour.get(h, 0) or 9 <= h <= 23],
            "by_day": [{"date": k, **v} for k, v in sorted(by_day.items())],
            "top_items": [{"name": n, "quantity": int(q), "amount": int(t)} for n, q, t in top],
            "kds_speed": [{"station_id": k, "station": STATION_VI.get(k, k), "items": int(n),
                           "avg_minutes": round(float(avg or 0) / 60, 1), "max_minutes": round(float(mx or 0) / 60, 1)}
                          for k, n, avg, mx in speed],
        }

    @staticmethod
    def to_export(data: dict[str, Any], exported_by: str) -> ReportDTO:
        t = data["totals"]
        rows: list[list[Any]] = [[d["date"], d["invoices"], d["revenue"]] for d in data["by_day"]]
        rows.append(["TỔNG", t["invoice_count"], t["revenue"]])
        summary = {"Doanh thu thực thu": t["revenue"], "Số hóa đơn": t["invoice_count"], "Giảm giá / khuyến mãi": t["discount"],
                   "VAT": t["vat"], "Tiền cọc đã trừ": t["deposit_applied"]}
        for m in data["by_method"]:
            summary[f"Thu {m['label']}"] = m["amount"]
        if data["top_items"]:
            summary["Món bán chạy nhất"] = f"{data['top_items'][0]['name']} ({data['top_items'][0]['quantity']})"
        return ReportDTO(title="BÁO CÁO DOANH THU", subtitle=f"Từ {data['from']} đến {data['to']}",
                         columns=["Ngày", "Số hóa đơn", "Doanh thu (đ)"], rows=rows, summary=summary, exported_by=exported_by)

    # ------------------------------------------------------------ nhật ký kiểm toán (chỉ đọc)
    def audit_logs(self, action: str | None, d_from: date | None, d_to: date | None, page: int, size: int) -> dict[str, Any]:
        rows, total = AuditLogService.query(self.s, action=AuditAction(action) if action else None, from_date=d_from,
                                            to_date=d_to, limit=size, offset=(page - 1) * size)
        ids = {x for r in rows for x in (r.actor_id, r.approver_id) if x}
        names = dict(self.s.execute(select(Employee.employee_id, Employee.full_name).where(Employee.employee_id.in_(ids or {0}))).all())
        return {"total": total, "page": page, "size": size, "items": [{
            "log_id": r.log_id, "action_type": r.action_type.value, "target_entity": r.target_entity, "target_id": r.target_id,
            "before_value": r.before_value, "after_value": r.after_value, "reason": r.reason,
            "actor": names.get(r.actor_id), "approver": names.get(r.approver_id) if r.approver_id else None,
            "timestamp": iso(r.timestamp.replace(microsecond=0)) if r.timestamp else None} for r in rows]}


__all__ = ["ReportService", "AuditLog"]

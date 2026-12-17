"""Dàn trang chứng từ khổ K80 (48 ký tự/dòng) — dùng chung cho mọi adapter máy in."""
from __future__ import annotations

from app.infra.subsystems.printing.interface import (
    K80_WIDTH,
    BillDTO,
    ClosingReportDTO,
    DepositReceiptDTO,
    KitchenTicketDTO,
    vnd,
)

W = K80_WIDTH


def center(text: str) -> str:
    return text[:W].center(W).rstrip()


def lr(left: str, right: str) -> str:
    space = W - len(right)
    return (left[: max(space - 1, 0)]).ljust(space) + right


def rule(ch: str = "-") -> str:
    return ch * W


def kitchen_ticket(t: KitchenTicketDTO) -> list[str]:
    station = "BẾP" if t.station_id == "KITCHEN" else "QUẦY BIA"
    lines = [center(f"PHIẾU {station} - BM-03"), rule("=")]
    if t.is_remake:
        lines.append(center("*** LÀM LẠI - ƯU TIÊN ***"))
    lines += [lr(f"BÀN: {t.table_number}", f"Phiếu {t.ticket_number}"),
              lr(t.sent_at.strftime("%d/%m/%Y %H:%M"), t.waiter_name), rule()]
    for qty, name, note in t.items:
        lines.append(f"{qty:>2} x {name}"[:W])
        if note:
            lines.append(f"     GHI CHÚ: {note}"[:W])
    lines.append(rule("="))
    return lines


def bill(b: BillDTO, official: bool) -> list[str]:
    title = "HÓA ĐƠN THANH TOÁN - BM-05" if official else "PHIẾU TẠM TÍNH"
    lines = [center(b.restaurant_name), center(title), rule("="),
             lr(f"Số: {b.invoice_number}", b.printed_at.strftime("%d/%m/%Y %H:%M")),
             lr(f"Bàn: {' + '.join(b.table_numbers)}", f"TN: {b.cashier_name}"), rule()]
    for name, qty, price, total in b.lines:
        lines.append(name[:W])
        lines.append(lr(f"   {qty} x {vnd(price)}", vnd(total)))
    lines.append(rule())
    lines.append(lr("Tạm tính", vnd(b.subtotal)))
    if b.discount_amount:
        lines.append(lr(f"Khuyến mãi {b.promotion_name or ''}".strip(), "-" + vnd(b.discount_amount)))
    lines.append(lr(f"VAT {b.vat_rate:g}%", vnd(b.vat_amount)))
    if b.deposit_deducted:
        lines.append(lr("Trừ tiền đặt cọc", "-" + vnd(b.deposit_deducted)))
    lines += [rule("="), lr("KHÁCH CẦN TRẢ", vnd(b.amount_due) + " đ")]
    if official and b.payment_method:
        lines.append(lr("Thanh toán", b.payment_method))
        if b.received_amount is not None:
            lines.append(lr("Tiền khách đưa", vnd(b.received_amount)))
            lines.append(lr("Tiền thừa", vnd(b.change_amount)))
    lines += [rule("="), center("Cảm ơn quý khách - Hẹn gặp lại!" if official else "Vui lòng kiểm tra trước khi thanh toán")]
    return lines


def closing_report(r: ClosingReportDTO) -> list[str]:
    expected = r.opening_cash + r.cash_revenue + r.deposit_cash_net
    lines = [center("BIÊN BẢN KẾT CA THU NGÂN - BM-06"), rule("="),
             lr(f"{r.shift_name} {r.shift_date}", r.printed_at.strftime("%H:%M")),
             f"Thu ngân: {r.cashier_name}"[:W], lr("Số hóa đơn đã thanh toán", str(r.invoice_count)), rule(),
             lr("Tiền mặt thu trong ca", vnd(r.cash_revenue)), lr("VietQR", vnd(r.vietqr_revenue)),
             lr("Thẻ", vnd(r.card_revenue)), lr("Tiền cọc đã khấu trừ", vnd(r.deposit_applied_total)), rule(),
             lr("Quỹ đầu ca", vnd(r.opening_cash)), lr("Cọc tiền mặt (ròng)", vnd(r.deposit_cash_net)),
             lr("Tiền mặt lý thuyết", vnd(expected)), lr("Tiền mặt thực đếm", vnd(r.actual_cash_counted)),
             lr("CHÊNH LỆCH", vnd(r.cash_variance) if r.cash_variance >= 0 else "-" + vnd(-r.cash_variance))]
    if r.variance_reason:
        lines.append(f"Lý do: {r.variance_reason}"[:W])
    if r.unpaid_tables:
        lines.append(f"Bàn chuyển ca sau: {', '.join(r.unpaid_tables)}"[:W])
    lines += [rule("="), lr("Thu ngân ký", "Quản lý ký"), "", ""]
    return lines


def deposit_receipt(r: DepositReceiptDTO) -> list[str]:
    phone = "*" * (len(r.customer_phone) - 4) + r.customer_phone[-4:]
    lines = [center(r.restaurant_name), center("PHIẾU ĐẶT BÀN & BIÊN NHẬN CỌC - BM-01"), rule("="),
             lr(f"Mã: {r.reservation_code}", r.printed_at.strftime("%d/%m/%Y %H:%M")),
             f"Khách: {r.customer_name}"[:W], lr(f"SĐT: {phone}", f"{r.party_size} khách"),
             lr("Giờ đến", r.arrival_time.strftime("%H:%M %d/%m/%Y")),
             lr("Bàn giữ", " + ".join(r.table_numbers) or "Chưa gán"), rule(),
             lr("TIỀN CỌC ĐÃ NHẬN", vnd(r.deposit_amount) + " đ"), lr("Hình thức", r.method),
             f"Thu ngân: {r.cashier_name}"[:W]]
    if r.guest_notes:
        lines.append(f"Ghi chú: {r.guest_notes}"[:W])
    lines += [rule("="), center("Tiền cọc được trừ vào hóa đơn khi dùng bữa"),
              center("Đến trễ quá 15 phút bàn có thể được nhả"), "", ""]
    return lines

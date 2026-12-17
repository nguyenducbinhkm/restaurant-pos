"""Sinh chuỗi Napas VietQR động theo chuẩn EMVCo QR (NFR-CONS-03).

Cấu trúc TLV (ID 2 chữ số + độ dài 2 chữ số + giá trị):
  00 Payload Format Indicator = "01"
  01 Point of Initiation      = "12" (QR động, dùng 1 lần)
  38 Merchant Account (VietQR):
       00 GUID = "A000000727"
       01 Beneficiary: 00 = BIN ngân hàng, 01 = số tài khoản
       02 Service code = "QRIBFTTA" (chuyển nhanh đến tài khoản)
  53 Tiền tệ = "704" (VND) · 54 Số tiền · 58 Quốc gia = "VN"
  62 Thông tin bổ sung: 08 = nội dung chuyển khoản (mã tham chiếu)
  63 CRC16-CCITT (FALSE, đa thức 0x1021, khởi tạo 0xFFFF)
"""
from __future__ import annotations

import re
import unicodedata


def _tlv(tag: str, value: str) -> str:
    if len(value) > 99:
        raise ValueError(f"Trường {tag} quá dài")
    return f"{tag}{len(value):02d}{value}"


def crc16_ccitt(data: str) -> str:
    crc = 0xFFFF
    for byte in data.encode("utf-8"):
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) if crc & 0x8000 else (crc << 1)
            crc &= 0xFFFF
    return f"{crc:04X}"


def _ascii(text: str) -> str:
    """Nội dung chuyển khoản: không dấu, chỉ chữ/số/khoảng trắng."""
    text = text.replace("đ", "d").replace("Đ", "D")
    text = unicodedata.normalize("NFD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9 ]", "", text)[:50]


def build_vietqr_payload(*, bank_bin: str, account_no: str, amount: int, description: str) -> str:
    if amount <= 0:
        raise ValueError("Số tiền phải lớn hơn 0")
    beneficiary = _tlv("00", bank_bin) + _tlv("01", account_no)
    merchant = _tlv("00", "A000000727") + _tlv("01", beneficiary) + _tlv("02", "QRIBFTTA")
    body = (
        _tlv("00", "01")
        + _tlv("01", "12")
        + _tlv("38", merchant)
        + _tlv("53", "704")
        + _tlv("54", str(int(amount)))
        + _tlv("58", "VN")
        + _tlv("62", _tlv("08", _ascii(description)))
        + "6304"
    )
    return body + crc16_ccitt(body)


def parse_tlv(payload: str) -> dict[str, str]:
    """Tách cấp 1 của chuỗi EMVCo (phục vụ kiểm thử)."""
    out, i = {}, 0
    while i < len(payload):
        tag, length = payload[i:i + 2], int(payload[i + 2:i + 4])
        out[tag] = payload[i + 4:i + 4 + length]
        i += 4 + length
    return out

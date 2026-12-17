"""Tạo chứng chỉ HTTPS nội bộ cho quán (GĐ13.2 — thay mkcert, không cần tải công cụ ngoài).

    server\\.venv\\Scripts\\python.exe scripts\\make_cert.py 192.168.1.10        # IP LAN của máy chủ (có thể nhiều IP / tên)

Sinh trong thư mục certs/ (đã gitignore):
  * rtsms-ca.crt / rtsms-ca.key   — CA nội bộ (10 năm). Cài rtsms-ca.crt vào "Chứng chỉ gốc tin cậy" của từng thiết bị
    (Android: Cài đặt › Bảo mật › Cài chứng chỉ CA; iPhone: mở tệp → Cài hồ sơ → Giới thiệu › Cài đặt tin cậy chứng chỉ).
  * server.crt / server.key       — chứng chỉ máy chủ (825 ngày) cho localhost + các IP/tên truyền vào.
Chạy máy chủ: uvicorn ... --ssl-certfile certs\\server.crt --ssl-keyfile certs\\server.key
"""
from __future__ import annotations

import ipaddress
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

OUT = Path(__file__).resolve().parents[1] / "certs"


def _write(path: Path, data: bytes) -> None:
    path.write_bytes(data)
    print("  ", path)


def main(hosts: list[str]) -> None:
    OUT.mkdir(exist_ok=True)
    now = datetime.now(UTC)
    ca_key_p, ca_crt_p = OUT / "rtsms-ca.key", OUT / "rtsms-ca.crt"
    if ca_key_p.exists() and ca_crt_p.exists():          # giữ CA cũ ⇒ thiết bị đã cài không phải cài lại
        ca_key = serialization.load_pem_private_key(ca_key_p.read_bytes(), None)
        ca = x509.load_pem_x509_certificate(ca_crt_p.read_bytes())
    else:
        ca_key = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(NameOID.ORGANIZATION_NAME, "RTSMS Quan Bia Hoi"),
                          x509.NameAttribute(NameOID.COMMON_NAME, "RTSMS Local CA")])
        ca = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(ca_key.public_key())
              .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(days=1))
              .not_valid_after(now + timedelta(days=3650))
              .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
              .add_extension(x509.KeyUsage(digital_signature=True, key_cert_sign=True, crl_sign=True, content_commitment=False,
                                           key_encipherment=False, data_encipherment=False, key_agreement=False,
                                           encipher_only=False, decipher_only=False), critical=True)
              .sign(ca_key, hashes.SHA256()))
        _write(ca_key_p, ca_key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                              serialization.NoEncryption()))
        _write(ca_crt_p, ca.public_bytes(serialization.Encoding.PEM))

    sans: list[x509.GeneralName] = [x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
    for h in hosts:
        try:
            sans.append(x509.IPAddress(ipaddress.ip_address(h)))
        except ValueError:
            sans.append(x509.DNSName(h))
    key = ec.generate_private_key(ec.SECP256R1())
    crt = (x509.CertificateBuilder()
           .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, hosts[0] if hosts else "localhost")]))
           .issuer_name(ca.subject).public_key(key.public_key()).serial_number(x509.random_serial_number())
           .not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=825))   # giới hạn của iOS
           .add_extension(x509.SubjectAlternativeName(sans), critical=False)
           .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
           .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
           .sign(ca_key, hashes.SHA256()))
    _write(OUT / "server.key", key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                 serialization.NoEncryption()))
    _write(OUT / "server.crt", crt.public_bytes(serialization.Encoding.PEM))
    print("Xong. Cài certs\\rtsms-ca.crt lên các thiết bị, rồi chạy uvicorn kèm --ssl-certfile / --ssl-keyfile.")


if __name__ == "__main__":
    main(sys.argv[1:])

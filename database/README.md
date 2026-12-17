# Cơ sở dữ liệu RTSMS (MySQL 8)

Thiết kế chi tiết: [`4. Cài Đặt/01_ThietKe_CSDL_MySQL_3NF.md`](../../4.%20Cài%20Đặt/01_ThietKe_CSDL_MySQL_3NF.md)

| Tệp | Nội dung | Môi trường |
| :--- | :--- | :--- |
| `schema.sql` | Tạo CSDL `rtsms`, 29 bảng, view `v_table_order_totals` (xóa & tạo lại nếu đã có) | Mọi môi trường |
| `triggers.sql` | 5 trigger bảo vệ `audit_logs`, hóa đơn PAID, giao dịch SUCCESS | Mọi môi trường |
| `grants.sql` | Quyền của tài khoản ứng dụng `rtsms_app` | Mọi môi trường |
| `seed_data.sql` | 5 vai trò, 2 trạm chế biến, cấu hình mặc định | Mọi môi trường |
| `seed_demo.sql` | Quán mẫu: 9 nhân viên, 3 khu, 24 bàn, 40 món, ca hôm nay, khuyến mãi, lịch đặt | **Chỉ dev / demo** |

## Khởi tạo nhanh

```powershell
# Từ thư mục rtsms, sau khi đã tạo .env từ .env.example
powershell -ExecutionPolicy Bypass -File scripts\init_db.ps1 -WithDemo
```

## Tài khoản demo (chỉ dùng cho môi trường phát triển)

Tất cả tài khoản demo dùng chung mật khẩu **`Rtsms@2026`**. Đổi mật khẩu / không nạp `seed_demo.sql` khi triển khai thật.

| Tên đăng nhập | Họ tên | Vai trò | Khu phụ trách (ca hôm nay) |
| :--- | :--- | :--- | :--- |
| `quanly_nam` | Nguyễn Văn Nam | Quản lý | — |
| `letan_hoa` | Trần Thị Hoa | Lễ tân | — |
| `thungan_tuan` | Lê Minh Tuấn | Thu ngân | — |
| `bep_long` | Phạm Văn Long | Bếp / Quầy bia (thiết bị Bếp) | — |
| `quaybia_dung` | Hoàng Văn Dũng | Bếp / Quầy bia (thiết bị Quầy bia) | — |
| `chaybantn_lan` | Đỗ Thị Lan | Chạy bàn | Trong nhà |
| `chaybantn_minh` | Vũ Đức Minh | Chạy bàn | Phòng VIP |
| `chaybannt_hung` | Bùi Quang Hùng | Chạy bàn | Ngoài trời |
| `chaybannt_nam` | Trần Văn Nam | Chạy bàn | Ngoài trời (ca tối) |

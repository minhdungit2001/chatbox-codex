# Nhật ký cập nhật ChatBox

## Đồng bộ phiên và SSE

- Thêm chế độ kho chung theo cấu hình để localhost và tên miền web đọc và ghi cùng phiên, tệp mà không cần liên kết trình duyệt.
- Dùng một luồng SSE cho lịch sử, trạng thái Codex và phiên đang xem. Backend gửi bản chụp khi có thay đổi và giữ kết nối bằng heartbeat.
- Thêm liên kết một lần từ localhost để một trình duyệt web dùng chung phiên và tệp local. Khách tiếp tục dùng lịch sử riêng và trình duyệt đã liên kết có thể ngắt quyền.

## Giao diện, phiên khách và tên tệp

- Làm lại toàn bộ giao diện Tailwind cho desktop và iPhone 15 Pro. Tách CSS theo theme, chat và tệp. Ngăn lịch sử di động hỗ trợ bàn phím và ảnh kết quả vẫn hiển thị ngay trong chat.
- Mở chat ngay qua tên miền HTTPS. Phiên và tệp của khách tách theo cookie trình duyệt. Sandbox khách chỉ thấy đầu ra và ảnh đính kèm thuộc phiên đang chạy.
- Chuẩn hóa tên tệp mới, xử lý trùng tên và giữ link trả lời trỏ tới tệp đã lưu. [Cơ sở thiết kế và tên tệp](../development/ui-research.md)

## 2026-12-03

### Giao diện chat

- Ảnh kết quả hiển thị ngay trong câu trả lời. Bấm ảnh để xem chi tiết và chọn **Tải xuống** khi cần. Các liên kết ảnh cũ đã được chuyển vào thư mục kết quả cũng có thể hiện ảnh trong chat.
- Tích hợp Tailwind CSS qua Vite để định dạng lịch sử, tin nhắn, ô soạn và thẻ ảnh. Bố cục thu gọn trên điện thoại, gồm khung nhìn iPhone 15 Pro.
- Đổi thao tác xóa phiên và xóa tệp sang biểu tượng thùng rác. Mỗi nút có nhãn cho trình đọc màn hình và vẫn yêu cầu xác nhận trước khi xóa.

### Phiên và tệp

- Thêm xóa phiên từ Lịch sử, bao gồm lượt chat, tệp thuộc phiên và lịch sử Codex cục bộ.
- Thêm trang **Tệp** để xem trước, tải xuống và xóa riêng từng tệp đầu vào hoặc đầu ra.
- Lưu tệp tải lên trong `runtime-data/input/<session_id>/` và kết quả trong `runtime-data/output/<session_id>/<turn_id>/`. ChatBox tự đính kèm tệp đã ghi vào câu trả lời.

### Triển khai

- Cổng Windows mặc định là `8081`. Launcher tự đọc cổng Docker đã publish.
- `www.minhdungit.click/` chuyển hướng tới `/chat/`. ChatBox yêu cầu đăng nhập HTTPS cho giao diện và API qua tên miền. Xem [hướng dẫn Docker và Cloudflare Tunnel](../operations/local-docker.md#truy-cập-qua-cloudflare-tunnel).

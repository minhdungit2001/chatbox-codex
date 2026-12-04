# Kiến trúc và dữ liệu

React gọi FastAPI cùng origin. FastAPI chạy một worker và quản lý một tiến trình Codex App Server nội bộ qua JSON-RPC trên stdin/stdout. HTTP chỉ cung cấp thao tác cho phép như tạo phiên, gửi, dừng, xem ảnh và đọc sự kiện. [Giao thức Codex App Server](https://learn.chatgpt.com/docs/app-server#getting-started)

## Vòng đời của phiên

Danh sách tệp, lịch sử phiên và tin nhắn trả mặc định 20 mục mỗi trang. API trả con trỏ `next` để lấy trang tiếp theo. Luồng SSE cập nhật trang mới nhất và trình duyệt dùng API phân trang khi cuộn đến lịch sử cũ hơn.

Danh sách tệp và tin nhắn tải ảnh raster qua `/api/files/compact`. Backend lấy khung đầu, thu cạnh dài nhất về tối đa 480 px bằng Lanczos, hiệu chỉnh hướng EXIF và mã hóa WebP chất lượng 75. Bản thu nhỏ lưu theo phiên trong `runtime-data/compact` và được tạo lại khi tệp nguồn đổi. SVG có biểu tượng trong danh sách. Khi người dùng mở chi tiết, trình duyệt mới tải nội dung ảnh gốc.

Bộ chọn Agent áp dụng cho từng lượt. Backend đọc hướng dẫn từ `backend/chatbox/agents/` của project và lưu câu hỏi gốc vào lịch sử. Interview dùng tiêu chí năng lực và các mức điểm có mô tả hành vi. Editor yêu cầu dùng mặt nạ cục bộ, ghép vùng chỉnh sửa lên ảnh gốc rồi kiểm tra bản xuất. [Hướng dẫn chấm điểm phỏng vấn của OPM](https://www.opm.gov/frequently-asked-questions/assessment-policy-faq/structured-interviews/how-do-i-score-a-structured-interview-how-do-i-assign-points-to-the-content-areas-and-rating-scale/), [chỉnh sửa cục bộ trong Adobe Camera Raw](https://helpx.adobe.com/camera-raw/desktop/edit-and-enhance-images/masking-and-local-adjustments/masking.html).

1. SQLite tạo ID phiên của ứng dụng. Tới lượt đầu tiên, backend gọi `thread/start` và lưu ID Codex tương ứng.
2. Backend lưu tệp gốc vào `runtime-data/input` và tạo bản sao cho Codex đọc trong lượt. Ảnh một khung được hỗ trợ có thể đi qua `localImage`. Codex thực hiện chỉnh sửa và lưu kết quả vào `runtime-data/output` của lượt. ChatBox liệt kê kết quả để người dùng xem và tải.
3. Backend ghi phản hồi từng phần và trạng thái thao tác vào SQLite. Một kết nối `GET /api/events` gửi trạng thái Codex, lịch sử và nội dung phiên đang chọn. Khi dữ liệu thay đổi, backend báo cho luồng SSE. Trình duyệt kết nối lại sẽ nhận bản chụp hiện tại. Luồng gửi heartbeat khi rảnh.
   Các sự kiện bắt đầu và kết thúc công cụ dùng cùng định danh. ChatBox hiển thị tên, trạng thái và mô tả thao tác nếu có trong sự kiện Codex.
4. Nút **Dừng** gọi `turn/interrupt` cho lượt đang chạy. Lượt dang dở lúc backend dừng được hiển thị là đã gián đoạn.
5. Sau khi khởi động lại, backend dùng ID đã lưu để gọi `thread/resume`. Nếu Codex không tìm thấy thread, lượt hiển thị lỗi và giữ lịch sử trong SQLite. [Threads và turns](https://learn.chatgpt.com/docs/app-server#threads)
6. Khi xóa phiên, backend đánh dấu phiên đang xóa, đóng SSE, gọi `thread/delete` cho lịch sử gốc của Codex, rồi dọn thư mục của phiên và các hàng SQLite. Nếu quá trình gián đoạn, mục **Xóa lại** trong Lịch sử cho phép tiếp tục.

## Lưu trữ

| Nơi lưu | Dữ liệu |
|---|---|
| `chat-data` | SQLite, thông tin tệp đính kèm và tiến độ |
| `codex-data` | Xác thực và lịch sử gốc của thread |
| `runtime-data/input/<session_id>/` | Tệp gốc đã nhận qua request chat |
| `runtime-data/output/<session_id>/<turn_id>/` | Tệp Codex tạo trong mỗi lượt |

SQLite và Codex dùng hai lớp dữ liệu vì trình duyệt cần đọc lịch sử ngay cả khi Codex chưa sẵn sàng. Sao lưu cả hai volume khi cần khôi phục chức năng resume.

## Ranh giới thực thi

- Container chạy với người dùng không phải root, bỏ các Linux capabilities và bật `no-new-privileges`. Cấu hình Compose dùng `seccomp:unconfined` ở lớp container để cho phép Codex tạo namespace. Kiểm tra khởi động xác minh quyền của sandbox bên trong trước khi cho gửi lượt. [Codex trong container](https://learn.chatgpt.com/docs/agent-approvals-security#run-codex-in-dev-containers)
- Lệnh Codex chỉ ghi trong cây `runtime-data/output`. Backend đặt thư mục làm việc vào thư mục kết quả của lượt. Trong mỗi lượt, backend cung cấp bản sao chỉ đọc của tệp đính kèm thuộc phiên đang chạy và dọn bản sao sau khi lượt kết thúc. Lệnh Codex bị chặn truy cập `runtime-data/input`, vùng trạng thái và mạng. [Profile quyền](https://learn.chatgpt.com/docs/permissions#file-access-limited-to-workspace)
- Trang **Tệp** gọi API để liệt kê, xem trước, tải và xóa tệp trong `input` và `output`. API xử lý tệp theo đường dẫn tương đối và từ chối symlink. Sau mỗi lượt thành công, backend liệt kê tệp kết quả trong phản hồi.
- Bản xem trước HTML và SVG dùng endpoint riêng, áp dụng cùng kiểm tra phạm vi tệp. HTML mở trong iframe sandbox với CSP chặn script, biểu mẫu và tài nguyên mạng. SVG hiển thị bằng thẻ ảnh. Tệp tải xuống vẫn được phục vụ dưới dạng đính kèm.
- FastAPI chấp nhận hostname local. Hostname Cloudflare đã khai báo chuyển `/` tới `/chat/` qua HTTPS. Khách được gán cookie trình duyệt `HttpOnly` ngẫu nhiên và chỉ truy cập được phiên, sự kiện và tệp của mình. Chủ máy tạo được liên kết local dùng một lần để cấp quyền cho trình duyệt web dùng chung kho phiên local. Yêu cầu API từ origin khác bị từ chối.
- Khi bật `CHATBOX_SHARED_HISTORY=1`, cả hai địa chỉ truy cập trực tiếp kho local. Mọi khách trên hostname công khai có quyền với phiên và tệp trong kho này. Sandbox cho lệnh Codex từ web vẫn giới hạn theo phiên. Dữ liệu khách từ chế độ riêng được giữ theo phạm vi gốc.
- Codex mở lượt của khách bằng profile riêng, cấp quyền ghi vào thư mục đầu ra của chính phiên đó và chỉ đọc tệp đính kèm đã đưa vào vùng tạm. Nội dung Codex được hiển thị dưới dạng văn bản và ảnh kết quả tải từ API cùng origin. Tên tệp mới được chuẩn hóa trước khi hiển thị kết quả.

# Kiến trúc và dữ liệu

React gọi FastAPI cùng origin. FastAPI chạy một worker và quản lý một tiến trình Codex App Server nội bộ qua JSON-RPC trên stdin/stdout. HTTP chỉ cung cấp thao tác cho phép như tạo phiên, gửi, dừng, xem ảnh và đọc sự kiện. [Giao thức Codex App Server](https://learn.chatgpt.com/docs/app-server#getting-started)

## Vòng đời của phiên

Danh sách tệp, lịch sử phiên và tin nhắn trả mặc định 20 mục mỗi trang. API trả con trỏ `next` để lấy trang tiếp theo. Luồng SSE cập nhật trang mới nhất và trình duyệt dùng API phân trang khi cuộn đến lịch sử cũ hơn.

Danh sách tệp và tin nhắn tải ảnh xem trước qua `/api/files/compact`. Backend lấy khung đầu, thu cạnh dài nhất về tối đa 480 px bằng Lanczos, hiệu chỉnh hướng EXIF và mã hóa WebP chất lượng 75. Bản thu nhỏ lưu theo phiên trong `runtime-data/compact` và được tạo lại khi tệp nguồn đổi. Ô soạn xem trước ảnh được chọn hoặc dán ngay từ tệp trên trình duyệt. Nút × bỏ ảnh khỏi tin nhắn đang soạn. Trang chi tiết đọc hoặc tải xuống ảnh raw qua `/api/files/detail/content`.

Bộ chọn Agent áp dụng cho từng lượt. Interview và English Teacher gửi tham chiếu skill trong `turn/start`. Editor có thread Codex riêng trong cùng phiên ChatBox. Backend đọc `skills/editor/SKILL.md` và truyền nội dung rule qua `developerInstructions` khi mở thread. SQLite lưu cả hai ID thread và lịch sử hiển thị chung. [Giao thức Codex App Server 0.173.0](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/app-server-protocol/src/protocol/v2/thread.rs)

Editor chọn raw, đưa các rule liên quan vào prompt và gọi GPT Image một lần. Backend lưu nguyên byte tệp công cụ trả về, ghi nguồn và prompt đã khai báo. ChatBox hiển thị lưu ý bên dưới ảnh nếu kích thước hoặc ảnh nguồn lệch yêu cầu. [Rule Editor](../../skills/editor/SKILL.md) · [Nghiên cứu kỹ thuật](../development/editor-research.md)

1. SQLite tạo ID phiên của ứng dụng. Tới lượt đầu tiên, backend gọi `thread/start` và lưu ID Codex tương ứng.
2. Backend lưu một bản raw vào `runtime-data/input`. Với PNG một khung, backend thử nén lossless dữ liệu ở kích thước gốc, giữ nguyên dữ liệu pixel và metadata, rồi dùng bản nén nếu an toàn và nhỏ hơn. Codex nhận bản sao nguyên byte của tệp raw trong thư mục tạm của lượt. Ảnh một khung được hỗ trợ có thể đi qua `localImage`. Codex lưu kết quả raw vào `runtime-data/output` của lượt.
3. Backend ghi phản hồi từng phần và trạng thái thao tác vào SQLite. Một kết nối `GET /api/events` gửi trạng thái Codex, lịch sử và nội dung phiên đang chọn. Khi dữ liệu thay đổi, backend báo cho luồng SSE. Trình duyệt kết nối lại sẽ nhận bản chụp hiện tại. Luồng gửi heartbeat khi rảnh.
   Các sự kiện bắt đầu và kết thúc công cụ dùng cùng định danh. ChatBox hiển thị tên, trạng thái và mô tả thao tác nếu có trong sự kiện Codex.
4. Nút **Dừng** gọi `turn/interrupt` cho lượt đang chạy. Lượt dang dở lúc backend dừng được hiển thị là đã gián đoạn.
5. Sau khi khởi động lại, backend dùng ID đã lưu để gọi `thread/resume`. Nếu Codex không tìm thấy thread, lượt hiển thị lỗi và giữ lịch sử trong SQLite. [Threads và turns](https://learn.chatgpt.com/docs/app-server#threads)
6. Khi xóa phiên, backend đánh dấu phiên đang xóa, đóng SSE, gọi `thread/delete` cho các thread của phiên, rồi dọn thư mục và các hàng SQLite. Nếu quá trình gián đoạn, mục **Xóa lại** trong Lịch sử cho phép tiếp tục.

[Sequence ChatBox](sequence.md).

## Lưu trữ

| Nơi lưu | Dữ liệu |
|---|---|
| `chat-data` | SQLite, thông tin tệp đính kèm và tiến độ |
| `codex-data` | Xác thực và lịch sử gốc của thread |
| `runtime-data/input/<session_id>/` | Tệp đính kèm raw 1:1 |
| `runtime-data/output/<session_id>/<turn_id>/` | Tệp kết quả raw của lượt |
| `runtime-data/compact/<session_id>/` | Cache WebP tạo khi giao diện lấy ảnh xem trước |

SQLite và Codex dùng hai lớp dữ liệu vì trình duyệt cần đọc lịch sử ngay cả khi Codex chưa sẵn sàng. Sao lưu cả hai volume khi cần khôi phục chức năng resume.

## Ranh giới thực thi

- Container chạy với người dùng không phải root, bỏ các Linux capabilities và bật `no-new-privileges`. Cấu hình Compose dùng `seccomp:unconfined` ở lớp container để cho phép Codex tạo namespace. Kiểm tra khởi động xác minh quyền của sandbox bên trong trước khi cho gửi lượt. [Codex trong container](https://learn.chatgpt.com/docs/agent-approvals-security#run-codex-in-dev-containers)
- Chat thường ghi trong `runtime-data/output`. Editor dùng tiến trình Codex riêng với quyền ghi chỉ ở thư mục tạm của lượt. Backend cấp bản sao raw chỉ đọc rồi dọn thư mục tạm khi lượt kết thúc. Lệnh Codex bị chặn truy cập trực tiếp kho `input`, cache `compact`, dữ liệu `ai-input` cũ, vùng trạng thái và mạng. [Profile quyền](https://learn.chatgpt.com/docs/permissions#file-access-limited-to-workspace)
- Trang **Tệp** gọi API để liệt kê, xem trước, tải và xóa tệp trong `input` và `output`. API xử lý tệp theo đường dẫn tương đối và từ chối symlink. Sau mỗi lượt thành công, backend liệt kê tệp kết quả trong phản hồi.
- HTML dùng route render và mở trong iframe sandbox. SVG dùng route nội dung chi tiết và hiển thị bằng thẻ ảnh. Cả hai áp dụng kiểm tra phạm vi và CSP chặn script, biểu mẫu và tài nguyên mạng.
- FastAPI chấp nhận hostname local. Hostname Cloudflare đã khai báo chuyển `/` tới `/chat/` qua HTTPS. Khách được gán cookie trình duyệt `HttpOnly` ngẫu nhiên và chỉ truy cập được phiên, sự kiện và tệp của mình. Chủ máy tạo được liên kết local dùng một lần để cấp quyền cho trình duyệt web dùng chung kho phiên local. Yêu cầu API từ origin khác bị từ chối.
- Khi bật `CHATBOX_SHARED_HISTORY=1`, cả hai địa chỉ truy cập trực tiếp kho local. Mọi khách trên hostname công khai có quyền với phiên và tệp trong kho này. Sandbox cho lệnh Codex từ web vẫn giới hạn theo phiên. Dữ liệu khách từ chế độ riêng được giữ theo phạm vi gốc.
- Codex mở lượt chat thường của khách bằng profile riêng, cấp quyền ghi vào thư mục đầu ra của chính phiên đó và đọc tệp đính kèm trong vùng tạm. Lượt Editor dùng profile này với quyền ghi riêng vào vùng làm việc của lượt. Nội dung Codex hiển thị dạng văn bản và ảnh kết quả tải từ API cùng origin.

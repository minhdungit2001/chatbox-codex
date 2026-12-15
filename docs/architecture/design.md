# Kiến trúc và dữ liệu

React gọi FastAPI cùng origin. FastAPI chạy một worker và quản lý một tiến trình Codex App Server nội bộ qua JSON-RPC trên stdin/stdout. HTTP chỉ cung cấp thao tác cho phép như tạo phiên, gửi, dừng, xem ảnh và đọc sự kiện. [Giao thức Codex App Server](https://learn.chatgpt.com/docs/app-server#getting-started)

## Vòng đời của phiên

Danh sách tệp, lịch sử phiên và tin nhắn trả mặc định 20 mục mỗi trang. API trả con trỏ `next` để lấy trang tiếp theo. Luồng SSE cập nhật trang mới nhất và trình duyệt dùng API phân trang khi cuộn đến lịch sử cũ hơn.

Danh sách tệp tải thumbnail qua `/api/files/compact`, thu cạnh dài nhất về tối đa 480 px và mã hóa WebP trong bộ nhớ. Ảnh trong tin nhắn và trang chi tiết tải trực tiếp từ `/api/files/detail/content`. Ô soạn xem trước ảnh được chọn hoặc dán ngay từ tệp trên trình duyệt. Nút × bỏ ảnh khỏi tin nhắn đang soạn. Nút **Quay lại** trở về phiên chat hoặc danh sách tệp đã mở ảnh.

Bộ chọn Agent áp dụng cho từng lượt. Interview và English Teacher gửi tham chiếu skill trong `turn/start`. Editor có thread Codex riêng trong cùng phiên ChatBox. Backend đọc `skills/editor/SKILL.md` và truyền nội dung rule qua `developerInstructions` khi mở thread. Các lượt tạo, đánh giá và sửa pixel cùng dùng thread Editor với model `gpt-6.1-terra` và effort `high`. SQLite lưu cả hai ID thread và lịch sử hiển thị chung. [Giao thức Codex App Server 0.173.0](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/app-server-protocol/src/protocol/v2/thread.rs)

Editor chọn raw và đưa các rule liên quan vào prompt. Backend kiểm tra tệp, nguồn và kích thước. Terra kiểm tra ảnh theo yêu cầu gốc. **Tô vùng** và **Mở rộng ảnh** chỉ gọi GPT Image một lần mỗi lượt. Các yêu cầu Editor khác vẫn có thể tạo tối đa hai lần tùy cấu hình. ChatBox chỉ đánh dấu đạt cho ảnh vượt kiểm tra. Khi hết lượt, ChatBox báo lỗi và hiển thị các ảnh chưa đạt được lưu, kèm lý do. Lượt này giữ trạng thái thất bại và ảnh chưa đạt không làm nguồn tự động cho lượt sau. [Rule Editor](../../skills/editor/SKILL.md) · [Nghiên cứu kỹ thuật](../development/editor-research.md)

Khi người dùng tô vùng sửa, frontend gửi mặt nạ PNG ở kích thước hiển thị gốc của ảnh. Backend tiếp tục nhận mặt nạ 1280 px của các lượt đã lưu trước đây. Ảnh chỉ dẫn mới giữ kích thước nguồn và yêu cầu Codex gửi toàn ảnh raw làm tham chiếu đầu tiên. Ảnh chỉ dẫn mở rộng gửi model cũng giữ kích thước khung cộng phần dự phòng. Backend đưa ứng viên về khung nguồn khi tỷ lệ gần khớp và bù lệch màu nhỏ khi các mẫu xung quanh vùng tô nhất quán. Bản ghép làm mềm biên bên trong vùng và được kiểm pixel ngoài vùng trên PNG đã xuất. Codex đánh giá ảnh đã ghép. [Xử lý vùng ảnh](../../backend/chatbox/editor.py)

Tham khảo Crop and Stitch ở việc giữ ảnh nguồn, mặt nạ, tọa độ và tỷ lệ khi đưa kết quả về khung gốc. Với vùng tô, backend tìm các đường biên liên thông trên mặt nạ, lấy mẫu luân phiên giữa các vùng và tạo tối đa 12 ảnh cận cảnh chưa thu nhỏ. Tệp chỉ dẫn trong workspace lưu tọa độ từng ảnh cắt, kích thước khung và tỷ lệ từ mặt nạ sang khung gốc. Terra có thể dùng tệp này khi kiểm tra hoặc sửa chi tiết. Với mở rộng, tệp chỉ dẫn lưu khung nguồn và khung bảo vệ. [ComfyUI Crop and Stitch](https://github.com/comfyorg/comfyui-crop-and-stitch)

Editor có thể ghép nhiều ảnh thành một kết quả. Khi có ảnh nền được chọn, vùng tô trên đó giới hạn phần được sửa. Mỗi vùng tô trên ảnh đính kèm khác đi kèm ảnh raw tương ứng để chỉ nội dung cần lấy. Backend đối chiếu các ảnh tham chiếu và chỉ dẫn trong kết quả gọi công cụ. Lượt kiểm tra xem ứng viên cùng các ảnh tham chiếu và chỉ dẫn trước khi công bố. Lịch sử lưu một bản xem trước chứa tất cả chỉ dẫn đã gửi.

Chế độ **Mở rộng ảnh** mặc định dùng khung **9:16** và có thêm **1:1**, **3:4**. Người dùng kéo ảnh trên lưới và chỉnh cỡ ảnh trong khung. Codex nhận ảnh raw trước, khung chỉ dẫn thứ hai và trả về toàn cảnh có phần chồng lấn. Backend dùng SIFT để căn theo ảnh gốc và kiểm độ phủ. Khi căn được, mỗi cạnh có thể thiếu tối đa 1% chiều tương ứng của khung, với ngưỡng từ 2 đến 12 pixel. Khi thiếu điểm để căn, backend chấp nhận tỷ lệ lệch tối đa 8% nếu phần chồng lấn khớp với ảnh gốc. Backend xuất ảnh theo khung đã chọn, cân màu và làm mềm đường nối trong dải đánh dấu ở các cạnh đang mở rộng. Các pixel gốc bên ngoài dải này được giữ nguyên. Codex kiểm tra các đường nét, người, vật và bóng đổ qua mép.

Khi mở rộng, chỉ dẫn cho Codex có thêm khoảng dư 5% mỗi mép để căn ảnh và cắt về khung đã chọn. Backend ghép một ứng viên với ảnh gốc rồi đưa bản ghép cho Terra đánh giá. Bản ghép đã căn được nhưng thiếu độ phủ cũng đi qua bước đánh giá. Terra viết và chạy script Python trong workspace của lượt, lưu ảnh PNG đã sửa. Backend đối chiếu kích thước và pixel ngoài phạm vi được phép trước khi nhận ảnh. Mỗi lần chỉnh có ảnh mới sẽ được đánh giá lại, tối đa ba lần chỉnh pixel. Ảnh từng lần và trạng thái backend, Terra được hiển thị trong chat. Kết quả vẫn cần vượt kiểm tra độ phủ và chất lượng để được công bố là đạt.

Mỗi lượt mở rộng không đạt vẫn lưu ảnh AI nguyên bản và bản ghép trong chat. Nếu đã căn được nhưng ảnh AI thiếu độ phủ, bản ghép xem thử để phần thiếu trong suốt. Nếu chưa tìm được điểm căn, bản ghép xem thử đặt ảnh AI theo khung đã chọn. Những tệp này mang nhãn **Chưa đạt** và được loại khỏi danh sách ảnh kết quả dùng tự động cho lượt sau.

Khi nhận lượt chỉnh vùng hoặc mở rộng, backend lưu loại thao tác, thumbnail, khung mở rộng và các mặt nạ đã gửi. Snapshot và SSE chứa metadata. Trình duyệt tải thumbnail từ endpoint của lượt sau khi kiểm tra quyền phiên. Lượt thất bại hoặc gián đoạn có thể thử lại bằng cùng ảnh raw, vùng tô, khung và mô tả. Xóa ảnh nguồn xóa thumbnail và thiết lập thử lại liên quan trong lịch sử. Lượt tạo trước khi lưu thiết lập mới vẫn xem được thumbnail.

1. SQLite tạo ID phiên của ứng dụng. Tới lượt đầu tiên, backend gọi `thread/start` và lưu ID Codex tương ứng.
2. Backend lưu nguyên byte tệp tải lên vào `runtime-data/input`. Codex nhận bản sao nguyên byte của tệp raw trong thư mục tạm của lượt. Với PNG, JPEG và WebP một khung, ChatBox gửi `localImage` với `detail: "original"`. Codex vẫn áp dụng giới hạn riêng của chế độ này khi chuẩn bị ảnh cho model. Codex lưu kết quả raw vào `runtime-data/output` của lượt. [Schema Codex](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/app-server-protocol/schema/json/v2/TurnStartParams.json) · [Chuẩn bị ảnh trong Codex](https://github.com/openai/codex/blob/rust-v0.173.0/codex-rs/core/src/image_preparation.rs#L479-L507)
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

SQLite và Codex dùng hai lớp dữ liệu vì trình duyệt cần đọc lịch sử ngay cả khi Codex chưa sẵn sàng. Sao lưu cả hai volume khi cần khôi phục chức năng resume.

## Ranh giới thực thi

- Container chạy với người dùng không phải root, bỏ các Linux capabilities và bật `no-new-privileges`. Cấu hình Compose dùng `seccomp:unconfined` ở lớp container để cho phép Codex tạo namespace. Kiểm tra khởi động xác minh quyền của sandbox bên trong trước khi cho gửi lượt. [Codex trong container](https://learn.chatgpt.com/docs/agent-approvals-security#run-codex-in-dev-containers)
- Chat thường ghi trong `runtime-data/output`. Editor dùng tiến trình Codex riêng với quyền ghi chỉ ở thư mục tạm của lượt. Backend cấp bản sao raw chỉ đọc rồi dọn thư mục tạm khi lượt kết thúc. Lệnh Codex bị chặn truy cập trực tiếp kho `input`, dữ liệu `ai-input` cũ, vùng trạng thái và mạng. [Profile quyền](https://learn.chatgpt.com/docs/permissions#file-access-limited-to-workspace)
- Trang **Tệp** gọi API để liệt kê, xem trước, tải và xóa tệp trong `input` và `output`. API xử lý tệp theo đường dẫn tương đối và từ chối symlink. Sau mỗi lượt thành công, backend liệt kê tệp kết quả trong phản hồi.
- HTML dùng route render và mở trong iframe sandbox. SVG dùng route nội dung chi tiết và hiển thị bằng thẻ ảnh. Cả hai áp dụng kiểm tra phạm vi và CSP chặn script, biểu mẫu và tài nguyên mạng.
- FastAPI chấp nhận hostname local. Hostname Cloudflare đã khai báo chuyển `/` tới `/chat/` qua HTTPS. Khách được gán cookie trình duyệt `HttpOnly` ngẫu nhiên và chỉ truy cập được phiên, sự kiện và tệp của mình. Chủ máy tạo được liên kết local dùng một lần để cấp quyền cho trình duyệt web dùng chung kho phiên local. Yêu cầu API từ origin khác bị từ chối.
- Khi bật `CHATBOX_SHARED_HISTORY=1`, cả hai địa chỉ truy cập trực tiếp kho local. Mọi khách trên hostname công khai có quyền với phiên và tệp trong kho này. Sandbox cho lệnh Codex từ web vẫn giới hạn theo phiên. Dữ liệu khách từ chế độ riêng được giữ theo phạm vi gốc.
- Codex mở lượt chat thường của khách bằng profile riêng, cấp quyền ghi vào thư mục đầu ra của chính phiên đó và đọc tệp đính kèm trong vùng tạm. Lượt Editor dùng profile này với quyền ghi riêng vào vùng làm việc của lượt. Nội dung Codex hiển thị dạng văn bản và ảnh kết quả tải từ API cùng origin.

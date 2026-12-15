# Chạy chatbot ChatBox trên Windows

## Mở bằng một cú nhấp đúp

Nhấp đúp [Start-ChatBox.cmd](../../Start-ChatBox.cmd) trong thư mục dự án. Script chờ Docker Desktop, dựng image nếu thiếu và dùng phiên đăng nhập Codex CLI trên máy nếu ChatBox cần xác thực. Khi Codex báo `ready`, script mở ChatBox trong trình duyệt mặc định. Nếu có lỗi, cửa sổ lệnh giữ thông báo để bạn xem.

## Khởi động lần đầu

Mở Docker Desktop ở chế độ Linux containers và đợi Docker Engine sẵn sàng. Chuẩn bị tệp `auth.json` từ phiên Codex CLI đã đăng nhập trên máy. Chạy các lệnh sau trong PowerShell.

```powershell
Set-Location 'C:\Users\ADMIN\Documents\ChatBox'
docker info --format '{{.ServerVersion}} {{.OSType}}'
docker compose config --quiet
docker compose build
.\scripts\import-codex-auth.ps1
docker compose up -d
```

Lệnh `docker info` phải in phiên bản Docker Engine và `linux`. Script mặc định đọc `auth.json` trong thư mục `CODEX_HOME` hoặc `%USERPROFILE%\.codex`. Nếu tệp nằm ở nơi khác, dùng `.\scripts\import-codex-auth.ps1 -AuthPath 'C:\duong-dan\auth.json'`. Script chuyển tệp qua stdin vào volume riêng của Codex.

## Chạy hằng ngày

Sau khi mở Docker Desktop, chạy trong PowerShell.

```powershell
Set-Location 'C:\Users\ADMIN\Documents\ChatBox'
docker compose up -d
docker compose ps
Invoke-RestMethod 'http://127.0.0.1:8081/api/status'
```

Khi `/api/status` trả `codex: "ready"`, mở [ChatBox](http://127.0.0.1:8081), chọn **Model** cạnh nút **Đính kèm tệp** rồi gửi tin. Codex có thể đọc tệp đã đính kèm trong cùng phiên. Mở link tệp từ câu trả lời để xem trước hoặc vào [Tệp](http://127.0.0.1:8081/files) để quản lý. Trong **Lịch sử**, chọn **Xóa** để xóa phiên và các tệp thuộc thư mục của phiên.

Cổng trên Windows mặc định là `8081`. Đặt `CHATBOX_PORT` trong `.env` nếu cần cổng khác và cập nhật cùng cổng đó ở Service URL của Cloudflare Tunnel. Cổng trong container là `8000`.

**Tô vùng** và **Mở rộng ảnh** tạo ảnh một lần mỗi lượt. Terra đánh giá bản ghép và có thể viết script để backend chỉnh pixel. ChatBox đánh giá lại sau mỗi lần thực sự hiệu chỉnh, tối đa ba lần. Trạng thái và ảnh thử xuất hiện trong chat. Với các yêu cầu Editor khác, `CHATBOX_EDITOR_MAX_RETRIES` trong `.env` mặc định cho phép một lần tạo lại. Đặt `0` để chỉ tạo một lần. Cấu hình cũ `2` hoặc `3` được giới hạn về `1`. Chạy `docker compose up -d` sau khi đổi cấu hình.

Để chỉnh một phần ảnh, chọn **Editor** và đính kèm ảnh PNG, JPEG hoặc WebP một khung hình, hoặc bấm nút chỉnh ảnh trong chat. Bấm **Tô vùng sửa**, tô phần được phép thay đổi, bấm **Xác nhận** rồi gửi mô tả. Nếu yêu cầu ảnh hưởng tới bóng hoặc phản chiếu, tô luôn các phần đó. Trên điện thoại, hộp tô vùng cố định theo màn hình với thanh công cụ và nút xác nhận ở trên và dưới ảnh. Kết quả của lượt chỉnh vùng là PNG ở kích thước ảnh nguồn. Xem ảnh ở trang chi tiết để kiểm đường ghép và độ nét.

Để ghép ảnh, đính kèm tối đa bốn tệp và mô tả phần cần lấy ở từng ảnh. Nếu muốn giữ một ảnh làm nền, bấm biểu tượng **Chọn làm ảnh nền** trên ảnh đó. Tô trên ảnh nền để giới hạn phần được sửa và tô trên ảnh tham chiếu để chỉ phần cần lấy. Nếu chưa chọn nền, ảnh được tô đầu tiên sẽ làm nền. Để tạo bố cục mới từ nhiều ảnh, gửi các ảnh cùng mô tả mà không chọn ảnh nền hay vùng tô.

Khi tô trên điện thoại, chụm hoặc tách hai ngón để thay đổi độ phóng đại. Kéo hai ngón cùng hướng để di chuyển ảnh đã phóng. Nhấc tay rồi dùng một ngón để tô hoặc tẩy.

Kéo thả tệp vào ô soạn để đính kèm. Để nới khung, chọn **Editor** rồi bấm **Mở rộng ảnh** trên ảnh nguồn. Khung mặc định là **9:16**, có thể đổi sang **1:1** hoặc **3:4**. Kéo ảnh trên lưới, chụm hoặc tách hai ngón trên điện thoại để đổi **Cỡ ảnh**, rồi bấm **Xác nhận**. Bạn có thể mô tả cảnh cần tiếp nối khi gửi.

Dải hồng sát mép luôn có thể thay đổi để nối người, vật thể hoặc cảnh với phần mở rộng. ChatBox giữ nguyên từng pixel gốc bên ngoài dải này. Ảnh do Codex tạo có thể lệch tỷ lệ khung nếu vẫn căn và ghép được. Với chi tiết khuất cần tái hiện chính xác, đính kèm ảnh tham chiếu cùng góc nếu có.

Nếu lượt thử mở rộng có ảnh nhưng không đạt, trong chat sẽ có ảnh AI nguyên bản và bản ghép **Chưa đạt** để xem lại. Nếu ảnh AI thiếu phần khung đã chọn, phần thiếu trên bản ghép xem thử có thể trong suốt.

Với các lượt chỉnh ảnh có lưu thiết lập, có thể nhắn **Thử lại đi nhé** trong Editor để dùng lại ảnh gốc, khung hoặc vùng tô và mô tả của lượt mới nhất. Có thể chọn nút chỉnh sửa trên bản ghép chưa đạt để tiếp tục chỉnh bản đó.

ChatBox lưu tệp gửi lên trong `runtime-data/input/<session_id>/` và kết quả công bố trong `runtime-data/output/<session_id>/<turn_id>/`. Editor dùng thư mục làm việc tạm trong container. Khi sao lưu hoặc chuyển máy, lưu thêm cả hai thư mục `input` và `output` cùng các volume Docker.

## Dựng lại, xem log và dừng

Nhấp đúp **Build-Backend.cmd** sau khi sửa backend hoặc **Build-Frontend.cmd** sau khi sửa frontend. Cả hai dựng lại và chạy image chung của ứng dụng, tận dụng Docker cache, rồi kiểm tra trạng thái Codex. Cửa sổ giữ thông báo nếu có lỗi.

Chạy từng lệnh khi cần từ thư mục dự án.

| Việc cần làm | Lệnh PowerShell |
|---|---|
| Dựng và triển khai lại sau khi sửa mã hoặc cấu hình | `docker compose up -d --build` |
| Khởi động lại container hiện có | `docker compose restart app` |
| Xem 80 dòng log gần nhất | `docker compose logs --tail 80 app` |
| Dừng ChatBox | `docker compose down` |

Xác thực và lịch sử được giữ trong các volume Docker sau khi dừng. Chỉ cần nhập lại xác thực khi volume mới hoặc thông tin đăng nhập cũ hết hiệu lực. Giữ cả `chat-data` và `codex-data` khi sao lưu hoặc chuyển máy. Volume `codex-data` chứa thông tin xác thực.

## Truy cập qua Cloudflare Tunnel

### Quy tắc tệp đính kèm

- Mỗi tin nhắn nhận tối đa 4 tệp, mỗi tệp tối đa 1 GB (1.073.741.824 byte). Yêu cầu tải lên cần có `Content-Length` hợp lệ và nằm trong tổng giới hạn cộng phần bao multipart. Proxy nằm trước ChatBox có thể áp dụng giới hạn thấp hơn.
- Ảnh JPEG, MPO, PNG, WebP, GIF và TIFF được kiểm tra bằng bộ giải mã. Kích thước ảnh tối đa 50 megapixel. Tệp HEIC/HEIF cần chuyển định dạng trước khi gửi. Tệp ảnh không đọc được sẽ bị từ chối.
- PNG, JPEG và WebP một khung hình được gửi trực tiếp cho Codex. Với ảnh nhiều khung và video, Codex nhận tệp gốc và có thể dùng Pillow, FFmpeg hoặc FFprobe để đọc khung hình, thông tin luồng và trích âm thanh. Chất lượng phân tích phụ thuộc vào codec và các khung được chọn.
- Ô soạn hiện ảnh nhỏ ngay sau khi chọn hoặc dán. Nút × bỏ ảnh trước khi gửi. ChatBox lưu nguyên byte tệp tải lên trong `runtime-data/input`. AI đọc bản sao nguyên byte từ kho raw. Trang danh sách và chat lấy WebP được mã hóa theo request trong bộ nhớ. Trang chi tiết lấy raw từ `/api/files/detail/content`. [Sequence ChatBox](../architecture/sequence.md)
- Tệp khác vẫn có thể đính kèm để Codex đọc bằng công cụ. Các tệp do Codex tạo được lưu trong thư mục kết quả của lượt.

Tunnel trên máy trỏ `www.minhdungit.click` tới `http://127.0.0.1:8081`. Giữ giá trị Host mặc định để ChatBox nhận đúng hostname. Trang gốc `https://www.minhdungit.click/` chuyển tới `/chat/`.

Mở tên miền qua HTTPS để chat trực tiếp. ChatBox gắn cookie an toàn riêng cho trình duyệt để giữ lịch sử và tệp của khách tách khỏi khách khác và phiên local. Máy chủ Codex vẫn dùng phiên CLI đã nhập vào Docker.

```powershell
docker compose up -d
curl.exe -I 'https://www.minhdungit.click/'
curl.exe -i 'https://www.minhdungit.click/chat/api/status'
```

Kiểm tra `/` trả chuyển hướng, trang chat tải được và `/chat/api/status` trả `ready`. Kiểm tra bằng hai cửa sổ có cookie khác nhau để xác minh chúng có lịch sử riêng.

Để dùng chung lịch sử trên hai địa chỉ, mở ChatBox local và chọn **Dùng lịch sử trên web** trong thanh bên. Mở liên kết một lần trên trình duyệt được chọn trong vòng 5 phút. Sau khi liên kết, phiên và tệp local thay đổi ở một địa chỉ sẽ xuất hiện ở địa chỉ kia. **Ngắt liên kết local** đưa trình duyệt web về lịch sử khách trước đó.

`CHATBOX_SHARED_HISTORY=1` trong `.env` cho phép cả hai địa chỉ dùng cùng kho phiên và tệp ngay khi mở. Khi bật, khách truy cập tên miền công khai có thể xem, tải, thêm và xóa dữ liệu local. Dùng `docker compose up -d` sau khi đổi giá trị. Giá trị `0` bật lại phạm vi khách và liên kết trình duyệt.

Trong DevTools, kiểm tra trang chat giữ một request `/api/events` với `Content-Type: text/event-stream`. Khi tạo phiên ở một cửa sổ, cửa sổ liên kết nhận lịch sử cập nhật qua kết nối đang mở. Tải lại trang để kiểm tra luồng kết nối lại.

Tệp mới dùng tên chữ thường ASCII, phân tách bằng dấu gạch ngang, có phần mở rộng phù hợp. Tệp đính kèm có hậu tố định danh để tránh trùng. Tên tệp gốc vẫn thấy trong thông tin tệp gửi lên. Tệp kết quả trùng tên sau chuẩn hóa cũng nhận hậu tố riêng. ChatBox cập nhật link trong phản hồi nếu tên kết quả đổi.

## Trạng thái kết nối

| Trạng thái | Ý nghĩa |
|---|---|
| `ready` | Kiểm tra quyền đã qua và Codex có thông tin tài khoản |
| `auth` | Codex thiếu xác thực CLI dùng được. Kiểm tra phiên CLI và nhập lại tệp hợp lệ vào volume khi cần |
| `sandbox` | Kiểm tra quyền không qua. Kiểm tra Docker Linux, quyền ghi vào `runtime-data` và hỗ trợ namespace |
| `offline` | Backend không khởi chạy hoặc không bắt tay được với Codex |

Nếu Docker báo thiếu `dockerDesktopLinuxEngine` hoặc trình duyệt không kết nối được cổng `8081`, mở Docker Desktop, đợi `docker info` thành công rồi chạy lại các lệnh ở phần **Chạy hằng ngày**. Nếu API trả `auth`, nhập lại tệp xác thực rồi chạy `docker compose restart app`. Nếu API trả `sandbox` hoặc `offline`, xem log của `app` để xác định lỗi.

## Kiểm tra luồng đầy đủ

Để kiểm tra phân trang và ảnh, mở **Tệp** với thư mục có hơn 20 mục. Trong DevTools, kiểm tra request đầu tiên trả tối đa 20 mục và cuộn đến cuối để tải trang tiếp theo. Kiểm tra `/api/files/compact` trả WebP với `Cache-Control: no-store` và không tạo tệp preview. Khi chọn ảnh, kiểm tra metadata ở `/api/files/detail` và đối chiếu mã băm của ảnh tải từ `/api/files/detail/content` với tệp vừa gửi. Với phiên có hơn 20 lượt, cuộn lên đầu khung chat để tải lượt cũ hơn. Sau khi nâng cấp, có thể xóa thư mục cache cũ `runtime-data/compact`.

1. Tạo một phiên và gửi `Hãy nhớ mã thử nghiệm 4821.` Mở phiên khác và kiểm tra phiên thứ nhất vẫn còn trong lịch sử.
2. Chọn một ảnh PNG hoặc JPEG, dán thêm một ảnh từ clipboard và hỏi Codex mô tả cả hai. Kiểm tra hình và phản hồi được lưu. Gửi tiếp một lượt yêu cầu đọc kích thước ảnh gốc bằng lệnh để kiểm tra ảnh đính kèm của lượt trước vẫn đọc được.
3. Yêu cầu Codex tạo tệp thử. Kiểm tra tệp xuất hiện trong thư mục của lượt dưới `runtime-data/output`, tải được từ câu trả lời và có thể xem hoặc xóa trên trang **Tệp**.
4. Gửi một yêu cầu dài rồi bấm **Dừng**. Đợi trạng thái thay đổi rồi thử gửi thêm một lượt.
5. Chạy `docker compose up -d --force-recreate`. Mở lại phiên đầu và hỏi mã thử nghiệm. Kiểm tra Codex trả lời đúng từ cùng thread và ảnh của lượt trước vẫn hiển thị.
6. Mở trang bằng hostname local và kiểm tra một yêu cầu mang Origin khác bị từ chối với HTTP 403.
7. Chọn **Editor**, mở một ảnh trong chat và dùng **Chỉnh tiếp ảnh này**. Kiểm tra đúng nguồn raw, ảnh đã qua kiểm tra xuất hiện ở trang chi tiết và WebP hiện trong chat. Thử yêu cầu kích thước mà tool trả khác và kiểm tra lượt thử lại dùng ảnh raw ban đầu. Khi hết lượt sửa, kiểm tra ChatBox báo lỗi và hiển thị các ảnh chưa đạt đã lưu kèm lý do. Với mở rộng ảnh, kiểm tra cả ảnh AI và bản ghép của mỗi lần thử không đạt.


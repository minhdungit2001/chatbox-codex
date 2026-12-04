# Kế hoạch triển khai ChatBox

## Phạm vi đã chốt

Một người dùng mở ChatBox trên trình duyệt local. Giao diện React và Python/FastAPI chạy bằng Docker Compose. SQLite lưu bản hiển thị của phiên và tệp ảnh được lưu trên đĩa. Ứng dụng dùng thông tin xác thực sẵn có của Codex CLI. Mọi tác vụ sử dụng cùng `runtime-data` và chạy tối đa một lượt tại một thời điểm.

## 1. Dựng ứng dụng Docker

- Dựng frontend bằng Vite. Đóng gói bản build cùng FastAPI để trang web và API dùng chung origin.
- Cài CLI Linux trong image, mở cổng HTTP qua `127.0.0.1` và lưu SQLite/ảnh, Codex home vào các volume riêng.
- Dùng script PowerShell truyền tệp xác thực từ Codex CLI qua stdin vào volume Codex.
- Hoàn thành khi trang web mở qua loopback và báo đúng trạng thái của Codex khi có hoặc thiếu xác thực.

## 2. Áp dụng quyền thực thi

- Cấu hình Codex nhận `runtime-data` làm thư mục làm việc và kiểm tra quyền bằng profile được cấu hình trong image.
- Khóa mạng cho công cụ, vô hiệu web search, hạ quyền container và để Codex chỉ yêu cầu những thao tác ứng dụng hỗ trợ.
- Chạy kiểm tra bằng tệp mẫu và cổng thử. Nếu sandbox không thực thi được ranh giới, giữ các thao tác đọc lịch sử nhưng chặn gửi yêu cầu mới.
- Hoàn thành khi kiểm tra trong Docker cho thấy ghi/đọc trong `runtime-data` được phép, vùng dữ liệu riêng không truy cập được và tiến trình thử không kết nối được listener bên ngoài sandbox.

## 3. Tạo, gửi và khôi phục phiên

- Tạo phiên ứng dụng trong SQLite. Khi gửi lượt đầu, backend tạo thread Codex và lưu mã thread. Sau khi kết nối lại, backend mở lại đúng thread trước khi gửi lượt tiếp theo.
- Ghi tin nhắn và danh sách ảnh trước khi chạy tác vụ. Ghi phản hồi, thao tác với lệnh/tệp và kết quả khi nhận sự kiện.
- Khôi phục lượt dang dở thành trạng thái đã dừng nếu backend khởi động lại giữa chừng.
- Hoàn thành khi có thể tạo hai phiên riêng, mở lịch sử và tiếp tục đúng ngữ cảnh sau khi tạo lại container bằng hai volume cũ.

## 4. Hoàn thiện thao tác chat

- Hiển thị lịch sử ở thanh bên. Gửi bằng nút hoặc Enter, xuống dòng bằng Shift+Enter, chọn nhiều tệp hoặc dán ảnh vào ô soạn.
- Truyền ảnh bằng dữ liệu đầu vào của Codex, hiển thị lại ngay trong lượt đã lưu.
- Dùng Server-Sent Events để cập nhật phiên đang mở. Nút **Dừng** yêu cầu Codex ngắt lượt hiện tại.
- Hoàn thành khi trình duyệt nhận văn bản khi đang sinh, hiển thị tiến độ, chặn lượt song song và xem lại được ảnh sau khi tải lại trang.

## 5. Nghiệm thu trên máy đích

Thực hiện các bước trong [hướng dẫn Docker](../operations/local-docker.md). Kiểm tra cấu hình Compose, bản build frontend, lưu trữ SQLite, xác thực, Sandbox Linux, một lượt chat có ảnh và resume sau khi tạo lại container. Khi Docker Engine hoặc registry không dùng được, ghi rõ những bước đã kiểm tra và những bước còn thiếu.

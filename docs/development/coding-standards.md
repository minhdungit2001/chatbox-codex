# Quy tắc coding

## React và JavaScript

- Đặt tên component theo PascalCase và biến, hàm theo camelCase. Giữ component thuần khi render, đưa xử lý do người dùng kích hoạt vào event handler.
- Dùng effect cho tài nguyên bên ngoài React như SSE và timer. Dọn tài nguyên trong cleanup, giữ ID từ API làm key ổn định.
- Hiển thị lỗi và trạng thái đang chạy trong giao diện. Dùng nút và trường nhập thật để có hành vi bàn phím sẵn có. Render nội dung từ Codex như văn bản.

## Python và FastAPI

- Dùng bốn dấu cách, snake_case cho hàm và biến, PascalCase cho lớp. Dùng type hint cho các biên quan trọng và xuống dòng ở biểu thức dài.
- Dùng lifespan để tạo và đóng SQLite và Codex. API xác thực đầu vào, lớp dịch vụ điều phối lượt, lớp lưu trữ phụ trách câu lệnh SQL.
- Gọi tiến trình bằng danh sách đối số. Máy chủ tự tạo định danh và đường dẫn cho dữ liệu tải lên.

## SQLite, Codex và Docker

- Dùng SQL có tham số và transaction cho nhóm thay đổi liên quan. Duy trì ID nội bộ và ID thread Codex qua restart. Sửa schema của DB đã tồn tại bằng migration rõ ràng.
- Giữ một lượt hoạt động mỗi lần trên workspace dùng chung. Khi sửa tích hợp, kiểm tra RPC theo phiên bản CLI đóng gói và chỉ gửi yêu cầu trong phạm vi API của ứng dụng.
- Giữ các volume dữ liệu ngoài workspace của tác vụ. Giữ cổng HTTP trên loopback, cấu hình sandbox có quyền hẹp và nhập xác thực qua stdin.
- Kiểm tra các entry point chịu ảnh hưởng trước khi hoàn thành. Khi sửa resume, quyền hoặc luồng SSE, chạy cả kiểm tra trong Docker ghi trong hướng dẫn vận hành.

[Nguồn của quy tắc coding](coding-research.md)

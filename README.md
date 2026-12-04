# ChatBox

Ứng dụng chat Codex cho một người trên máy local. React hiển thị phiên chat và hoạt động của Codex. FastAPI lưu lịch sử trong SQLite và kết nối với Codex CLI chạy ngầm trong Docker.

## Chạy lần đầu

Mở Docker Desktop ở chế độ Linux containers. Từ thư mục dự án, chạy trong PowerShell.

```powershell
docker compose build
.\scripts\import-codex-auth.ps1
docker compose up -d
```

Mở [ChatBox](http://127.0.0.1:8081). Lệnh nhập xác thực dùng tệp đăng nhập Codex CLI có sẵn và chỉ cần chạy khi chuẩn bị volume mới hoặc thay xác thực đã hết hiệu lực.

- [Tài liệu dự án](docs/README.md)
- [Hướng dẫn Docker và kiểm tra](docs/operations/local-docker.md)
- [Kế hoạch triển khai](docs/planning/implementation-plan.md)

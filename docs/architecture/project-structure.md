# Cấu trúc dự án

```text
ChatBox/
├── AGENTS.md
├── README.md
├── Dockerfile
├── compose.yaml
├── Start-ChatBox.cmd        # Mở ChatBox bằng nhấp đúp trên Windows
├── Build-Backend.cmd        # Dựng lại sau khi sửa backend
├── Build-Frontend.cmd       # Dựng lại sau khi sửa frontend
├── backend/
│   ├── requirements.txt
│   └── chatbox/
│       ├── __init__.py
│       ├── main.py          # HTTP, ảnh, SSE và vòng đời FastAPI
│       ├── service.py       # Một lượt đang chạy, dừng và lưu tiến độ
│       ├── codex.py         # JSON-RPC qua stdio
│       ├── events.py        # Thông báo thay đổi và luồng SSE
│       ├── files.py         # Truy cập an toàn vào input và output
│       ├── sandbox.py       # Kiểm tra quyền trước khi mở chat
│       └── store.py         # SQLite và metadata ảnh
├── frontend/
│   ├── index.html
│   ├── package.json
│   ├── vite.config.js       # Vite và Tailwind CSS
│   └── src/
│       ├── api.js
│       ├── files.jsx        # Trang xem, tải và xóa tệp
│       ├── icons.jsx        # Biểu tượng dùng trong giao diện
│       ├── main.jsx         # Lịch sử, nội dung chat và ô soạn
│       ├── paging.jsx       # Tải trang tiếp theo khi cuộn
│       ├── dialog.jsx       # Hộp xác nhận xóa dùng chung
│       ├── styles.css       # Nhập các module CSS và Tailwind
│       ├── theme.css        # Màu sắc, nút, focus và hộp thoại
│       ├── chat.css         # Lịch sử, cuộc trò chuyện, ô soạn
│       └── files.css        # Danh sách và trình xem tệp
├── docker/
│   ├── codex.toml
│   ├── start.sh
│   └── import_auth.py
├── scripts/
│   ├── build-chatbox.ps1
│   ├── import-codex-auth.ps1
│   └── start-chatbox.ps1
├── skills/                   # Codex skill được gọi từ bộ chọn Agent
│   ├── editor/
│   ├── interview/
│   └── teacher/
├── runtime-data/
│   ├── input/              # Được tạo khi backend khởi động
│   ├── output/             # Thư mục kết quả theo phiên và lượt
│   └── compact/            # Bộ nhớ đệm ảnh xem trước, tạo khi cần
└── docs/
    ├── README.md
    ├── architecture/
    │   ├── design.md
    │   ├── image-flow-preview.png
    │   ├── project-structure.md
    │   └── sequence.md
    ├── changelog/
    │   └── README.md
    ├── development/
    │   ├── coding-research.md
    │   ├── coding-standards.md
    │   └── ui-research.md
    ├── operations/
    │   └── local-docker.md
    └── planning/
        └── implementation-plan.md
```

`runtime-data/` chứa tệp người dùng gửi lên hoặc Codex tạo khi làm việc. Docker lưu SQLite và metadata tệp trong `chat-data`, còn xác thực và thread Codex nằm trong `codex-data`.

# Sequence ChatBox

## Phiên và lượt chat

```mermaid
sequenceDiagram
    actor U as Người dùng
    participant UI as ChatBox
    participant API as Backend
    participant DB as SQLite
    participant C as Codex App Server

    opt Chưa có phiên
        UI->>API: POST /api/sessions
        API->>DB: Tạo phiên
        API-->>UI: sessionId
    end
    U->>UI: Gửi tin với agent đã chọn
    UI->>API: POST /api/sessions/{id}/turns
    API->>DB: Lưu lượt và đọc threadId theo agent
    alt Lượt đầu
        API->>C: thread/start, inject developerInstructions cho Editor
        C-->>API: threadId
        API->>DB: Gắn threadId vào phiên
    else Thread chưa nạp
        API->>C: thread/resume với ID của agent
    else Thread đã nạp
        Note over API,C: Dùng threadId hiện tại
    end
    alt Chat thường
        API->>C: turn/start, model đã chọn và skill nếu có
    else Editor
        API->>C: turn/start, model điều phối và nguồn raw
    end
    loop Trong lượt
        C-->>API: Sự kiện nội dung và công cụ
        API->>DB: Cập nhật lượt
        API-->>UI: SSE qua GET /api/events
    end
    C-->>API: turn/completed
    API-->>UI: SSE trạng thái cuối và kết quả đã công bố
```

## Ảnh vào và kết quả GPT Image

```mermaid
sequenceDiagram
    actor UI as ChatBox
    participant API as Backend
    participant R as Kho raw input và output
    participant E as Codex Editor
    participant G as GPT Image

    alt Tải ảnh mới
        Note over UI: Preview cục bộ trong ô soạn, nút × để bỏ ảnh
        UI->>API: Gửi ảnh cùng lượt chat
        API->>API: Xác thực, thử nén lossless PNG một khung
        API->>R: Lưu raw 1:1
    else Chỉnh tiếp ảnh đã lưu
        UI->>API: Gửi reference_path
        API->>R: Xác định đúng raw của phiên
    end
    API->>E: Mở thread Editor với developerInstructions và cấp bản sao raw
    E->>E: Hiểu yêu cầu, chọn rule rồi ghi image-request.json
    E->>G: Một lần gọi với prompt đã bổ sung rule và raw tham chiếu
    G-->>API: Ảnh hoàn chỉnh của đúng lượt
    alt GPT Image có trả tệp
        API->>R: Lưu nguyên byte vào raw output
        API->>API: Đọc kích thước và ghi lưu ý nếu có sai khác
        API-->>UI: Hiển thị ảnh và lưu ý của lượt
    else Công cụ không trả tệp
        API-->>UI: Báo lý do chưa có ảnh mới
    end
```

Ảnh raw giữ nguyên byte của tệp GPT Image trả về. ChatBox tạo WebP compact riêng cho giao diện.

## Hiển thị compact và tải raw

```mermaid
sequenceDiagram
    actor UI as ChatBox
    participant API as Backend
    participant R as Kho raw input và output
    participant P as Cache compact

    alt Ảnh trong chat hoặc danh sách
        UI->>API: GET /api/files/compact
        API->>R: Đọc phiên bản tệp raw
        API->>P: Tìm compact của phiên bản này
        opt Thiếu cache hoặc raw đã đổi
            API->>R: Đọc khung đầu
            API->>API: EXIF, giữ tỷ lệ, tối đa 480 px, ICC sang sRGB khi khả dụng
            API->>P: Lưu WebP compact
        end
        API-->>UI: WebP compact
    else Xem chi tiết hoặc tải ảnh gốc
        UI->>API: GET /api/files/detail/content
        API->>R: Mở raw đã lưu
        API-->>UI: Trả nguyên byte raw
        Note over UI: TIFF xem bằng compact, nút tải lấy raw
    end
```

[API upload và truy xuất](../../backend/chatbox/main.py) · [Điều phối Editor](../../backend/chatbox/service.py) · [Rule Editor](../../skills/editor/SKILL.md) · [Kiểm tra raw](../../backend/chatbox/editor.py) · [Tạo compact](../../backend/chatbox/files.py)

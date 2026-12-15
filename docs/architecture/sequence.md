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
        API->>API: Xác thực tệp
        API->>R: Lưu nguyên byte input
    else Chỉnh tiếp ảnh đã lưu
        UI->>API: Gửi reference_path
        API->>R: Xác định đúng raw của phiên
    end
    API->>E: Mở thread Editor với developerInstructions và cấp bản sao raw
    loop Lần đầu và tối đa CHATBOX_EDITOR_MAX_RETRIES lần sửa
        E->>E: Ghi image-request.json cho lần thử
        E->>G: Prompt và ảnh nguồn raw
        G-->>API: Ảnh ứng viên raw
        API->>API: Kiểm tra tệp, nguồn và kích thước
        alt Tệp đạt kiểm tra kỹ thuật
            API->>E: Kiểm tra ảnh ứng viên với nguồn và yêu cầu gốc
            E-->>API: Kết quả kiểm tra hoặc prompt sửa
        else Có lỗi kỹ thuật
            API->>API: Tạo yêu cầu sửa theo lỗi
        end
        break Ảnh đạt chuẩn
            API->>R: Lưu nguyên byte ảnh đạt chuẩn
            API-->>UI: Hiển thị ảnh
        end
    end
    opt Hết lượt sửa mà chưa đạt
        API->>R: Lưu tối đa 3 ảnh chưa đạt gần nhất có thể xem
        API-->>UI: Báo lỗi và hiển thị từng ảnh với lý do
    end
```

Ảnh raw giữ nguyên byte của tệp GPT Image trả về. ChatBox tạo WebP trong bộ nhớ khi giao diện yêu cầu preview.

## Hiển thị compact và tải raw

```mermaid
sequenceDiagram
    actor UI as ChatBox
    participant API as Backend
    participant R as Kho raw input và output

    alt Ảnh trong chat hoặc danh sách
        UI->>API: GET /api/files/compact
        API->>R: Đọc khung đầu của raw
        API->>API: EXIF, tối đa 480 px, mã hóa WebP trong RAM
        API-->>UI: WebP, Cache-Control no-store
    else Xem chi tiết hoặc tải ảnh gốc
        UI->>API: GET /api/files/detail/content
        API->>R: Mở raw đã lưu
        API-->>UI: Trả nguyên byte raw
        Note over UI: TIFF xem bằng compact, nút tải lấy raw
    end
```

[API upload và truy xuất](../../backend/chatbox/main.py) · [Điều phối Editor](../../backend/chatbox/service.py) · [Rule Editor](../../skills/editor/SKILL.md) · [Kiểm tra raw](../../backend/chatbox/editor.py) · [Tạo compact](../../backend/chatbox/files.py)

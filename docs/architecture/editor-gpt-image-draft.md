# Draft sequence · GPT Image xuất ảnh hoàn chỉnh

Luồng triển khai dùng thread Editor riêng trong cùng phiên ChatBox. Xem [sequence hiện tại](sequence.md).

```mermaid
sequenceDiagram
    actor U as Người dùng
    participant API as ChatBox backend
    participant R as Kho raw
    participant C as Codex điều phối
    participant G as GPT Image

    U->>API: Gửi yêu cầu tạo, chỉnh hoặc chỉnh tiếp ảnh
    opt Có ảnh nguồn
        API->>R: Mở raw đã tải lên hoặc raw đã chọn của phiên
    end
    API->>C: Mở thread Editor, inject developerInstructions và cấp đường dẫn raw
    C->>C: Chọn rule liên quan từ hướng dẫn đã nạp
    C->>C: Soạn prompt gồm cần sửa gì, giữ gì và kích thước đích
    C->>G: Gọi GPT Image với prompt đã bổ sung rule và raw tham chiếu nếu có
    G-->>API: Trả ảnh hoàn chỉnh của đúng lần gọi
    alt Có tệp từ GPT Image
        API->>R: Lưu nguyên byte thành raw output
        API-->>U: Hiện compact trong chat, raw ở chi tiết và lưu ý nếu có
    else Công cụ không trả tệp
        API-->>U: Báo lý do chưa có ảnh mới
    end
```

## Ví dụ rule đưa vào prompt Story

- **Chỉnh** mặt trời tròn tự nhiên, bỏ trụ đá giữa để giữ khoảng hở dài, nâng sáng da nhẹ.
- **Giữ** đúng ba người, đặc điểm từng mặt, biểu cảm, kính và tư thế. Giữ tông da nhất quán giữa mặt và cổ.
- **Xuất** trọn khung Story ở 1080 × 1920. Raw đã chọn là ảnh nền. Chỉ gửi thêm ảnh chụp ban đầu khi cần tham chiếu nét mặt.

GPT Image quyết định nội dung ảnh. ChatBox chỉ ghi lưu ý nếu kết quả lệch kích thước hoặc khác nguồn dự kiến. Giữ chi tiết ngoài vùng sửa là yêu cầu trong prompt, nên vẫn có thể có sai khác. [Tài liệu OpenAI về chỉnh ảnh](https://developers.openai.com/api/docs/guides/image-generation#edit-an-image-using-a-mask)

**Đề xuất thêm.** Lưu ID ảnh nguồn và prompt thực gửi cùng lượt để dễ kiểm tra GPT Image nhận rule và ảnh nào khi người dùng muốn chỉnh tiếp.

[Sequence đang dùng](sequence.md) · [Editor SKILL.md](../../skills/editor/SKILL.md)

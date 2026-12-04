# Cơ sở cho quy tắc lập trình

Các quy tắc dưới đây áp dụng cho ứng dụng chat Codex chạy cục bộ bằng Docker, với giao diện React, API FastAPI và SQLite lưu dữ liệu ứng dụng.

## React và TypeScript

- Giữ render thuần và coi props, state là bất biến. Tính dữ liệu dẫn xuất khi render. Gửi tin nhắn và dừng lượt trong event handler. Dùng Effect để đồng bộ với hệ thống bên ngoài, chẳng hạn đăng ký luồng sự kiện. Cleanup phải đóng đăng ký hoặc bỏ qua kết quả cũ khi đổi cuộc trò chuyện hay unmount. [React về render thuần](https://react.dev/reference/rules/components-and-hooks-must-be-pure), [React về Effect](https://react.dev/learn/you-might-not-need-an-effect).
- Gọi Hooks ở cấp cao nhất của function component hoặc custom Hook. Giữ giao tiếp HTTP và xử lý sự kiện luồng trong lớp client hoặc custom Hook để component tập trung vào hiển thị và tương tác. [Rules of Hooks](https://react.dev/reference/rules/rules-of-hooks).
- Bật `strict`. Đọc JSON bên ngoài dưới dạng `unknown`, kiểm tra cấu trúc ở lớp nhận dữ liệu rồi mới chuyển thành kiểu nội bộ. Dùng discriminated union cho các sự kiện và trạng thái lượt để kiểm tra được từng nhánh. [TSConfig strict](https://www.typescriptlang.org/tsconfig/strict.html), [TypeScript Narrowing](https://www.typescriptlang.org/docs/handbook/2/narrowing.html).

## Python và FastAPI

- Theo PEP 8 về thụt lề bốn dấu cách, nhóm import, tên hàm và biến dạng `snake_case`, tên lớp dạng `CapWords`. Giữ khai báo kiểu cho hợp đồng request và response. Dùng model FastAPI để xác thực đầu vào và giới hạn trường trả về API. [PEP 8](https://peps.python.org/pep-0008/), [FastAPI Request Body](https://fastapi.tiangolo.com/tutorial/body/), [FastAPI Response Model](https://fastapi.tiangolo.com/tutorial/response-model/).
- Khởi tạo tiến trình Codex và các tài nguyên dùng chung qua `lifespan`. Đóng tiến trình, luồng đọc và tài nguyên khi shutdown. Dùng `async def` cho I/O có thể `await`. Đưa thao tác `sqlite3` đồng bộ vào luồng phù hợp. FastAPI đưa endpoint và dependency `def` vào thread pool, còn hàm tiện ích gọi trực tiếp từ `async def` chạy trực tiếp. [FastAPI Lifespan](https://fastapi.tiangolo.com/advanced/events/), [FastAPI async và await](https://fastapi.tiangolo.com/async/).

## SQLite

- Ràng buộc tham số cho mọi giá trị đến từ người dùng. Bật `PRAGMA foreign_keys = ON` trên mỗi kết nối trước khi mở giao dịch. Dùng ràng buộc duy nhất cho những định danh dùng để chống ghi trùng khi gửi lại. [Python sqlite3](https://docs.python.org/3/library/sqlite3.html#how-to-use-placeholders-to-bind-values-in-sql-queries), [SQLite Foreign Keys](https://sqlite.org/foreignkeys.html#fk_enable), [SQLite CREATE TABLE](https://sqlite.org/lang_createtable.html#uniqueconst).
- Gói các lần ghi phụ thuộc nhau trong một giao dịch ngắn và rollback khi lỗi. Hoàn tất giao dịch trước khi chờ Codex, chờ phê duyệt hoặc gửi sự kiện cho UI. SQLite chỉ cho phép một writer tại một thời điểm, kể cả với WAL. Nếu dùng WAL, giữ cả thư mục dữ liệu trên volume cục bộ và xử lý `SQLITE_BUSY` với thời gian chờ hữu hạn. [SQLite Transactions](https://sqlite.org/lang_transaction.html), [Write-Ahead Logging](https://sqlite.org/wal.html), [SQLite Busy Timeout](https://sqlite.org/c3ref/busy_timeout.html).
- Đánh phiên bản migration và kiểm tra nâng cấp từ dữ liệu đã có. Khi sao lưu cơ sở dữ liệu đang mở, dùng API backup để có một bản chụp nhất quán. [SQLite PRAGMA user_version](https://sqlite.org/pragma.html#pragma_user_version), [SQLite Online Backup](https://sqlite.org/backup.html).

## Codex App Server

- Ghim phiên bản CLI theo bản API đã xác minh. Kiểm tra schema sinh bởi đúng phiên bản đó khi nâng cấp. Đặt lớp giao tiếp JSONL qua `stdio` trong backend, ghép response theo `id` và phân biệt response, notification và yêu cầu do server gửi. Mỗi lần kết nối, đợi `initialize` thành công rồi gửi `initialized` trước khi bắt đầu công việc. [Codex App Server](https://learn.chatgpt.com/docs/app-server#protocol).
- Lưu `thread.id` do server trả về để dùng `thread/resume`. Gom delta theo `threadId`, `turnId` và `itemId`. Dùng `turn/completed` cùng `turn.status` để xác định kết quả cuối, gồm `completed`, `interrupted` và `failed`. Khi người dùng bấm dừng, gửi `turn/interrupt` và cập nhật trạng thái cuối theo sự kiện từ server. [Codex App Server về vòng đời thread và turn](https://learn.chatgpt.com/docs/app-server#core-primitives).
- Hiển thị các lựa chọn phê duyệt mà giao thức cung cấp và chuyển quyết định của người dùng bằng đúng request ID. Dọn yêu cầu đang chờ khi nhận `serverRequest/resolved`. Khi tiến trình mất kết nối, kết thúc lời gọi đang chờ với lỗi có thể hiển thị. Sau khi kết nối lại, khôi phục thread và đối chiếu trạng thái trước khi gửi lại lượt có thể đã được nhận. [Codex App Server về phê duyệt](https://learn.chatgpt.com/docs/app-server#approvals), [Codex App Server về khôi phục thread](https://learn.chatgpt.com/docs/app-server#start-or-resume-a-thread).

## Docker và dữ liệu cục bộ

- Publish cổng mà trình duyệt cần lên loopback của host, chẳng hạn `127.0.0.1:8080:8080`. Dùng mạng Compose và tên dịch vụ để giao tiếp giữa các container. Giữ kênh `stdio` của tiến trình Codex trong backend. [Docker Port Publishing](https://docs.docker.com/engine/network/port-publishing/), [Networking in Compose](https://docs.docker.com/compose/how-tos/networking/), [Codex App Server](https://learn.chatgpt.com/docs/app-server#protocol).
- Gắn volume riêng cho thư mục SQLite. Nếu cần khôi phục thread Codex sau khi tạo lại container, lưu cả vùng dữ liệu Codex chứa lịch sử cần thiết để `thread/resume` tìm được thread. Giữ thông tin xác thực ở runtime và giới hạn quyền đọc vào dịch vụ cần dùng. Giữ token ngoài frontend, log và image. [Docker Volumes](https://docs.docker.com/engine/storage/volumes/), [Docker Compose Secrets](https://docs.docker.com/compose/how-tos/use-secrets/), [Codex App Server về lưu thread](https://learn.chatgpt.com/docs/app-server#start-or-resume-a-thread).

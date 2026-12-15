# Tham khảo Picsart và Xingtu cho ChatBox Editor

Ngày 15/12/2026. Ghi chú nghiên cứu và đề xuất cho Editor. Các tính năng của Picsart và Xingtu được đối chiếu qua tài liệu công khai. Chất lượng ảnh đầu ra, thời gian và chi phí vẫn cần đo trên cùng bộ ảnh.

## Picsart

| Tính năng công bố | Cách áp dụng vào ChatBox |
| --- | --- |
| **AI Replace** cho người dùng tô lên vật thể hoặc vùng ảnh, sau đó nhập mô tả nội dung thay thế. Hướng dẫn của Picsart cũng mô tả cách chọn kết quả và tiếp tục chỉnh hoặc tải xuống. [Hướng dẫn AI Replace](https://support.picsart.com/hc/en-us/articles/9813819557021-How-to-use-AI-Replace-in-Picsart) · [Luồng xem và chọn kết quả](https://picsart.com/blog/introducing-ai-replace-and-ai-background-tools-to-customize-scenes-and-objects-in-images/) | Tận dụng **Tô vùng sửa**, cho xem lớp phủ vùng chọn trước khi gửi. Dùng GPT Image khi cần tạo nội dung mới như tóc xoăn hoặc áo khoác. Cho mở ảnh AI và bản ghép từ cùng lượt khi cả hai đã được lưu. |
| **Remove Object** và **Remove Background** có mục đích riêng. **AI Background** tạo nền mới sau khi xác định chủ thể. [Các công cụ AI của Picsart](https://support.picsart.com/hc/en-us/articles/39757921110301-Picsart-AI-tools-AI-Expand-Remove-Object-AI-Enhance-and-more) | Với xóa dây điện, vết nhỏ hoặc người trên nền đơn giản, thử LaMa qua IOPaint trên mask hiện có. Khi đổi nền, thử tách chủ thể và cho người dùng sửa viền mask, nhất là tóc tơ hoặc vùng bán trong suốt. [IOPaint](https://github.com/Sanster/IOPaint) |
| **AI Expand** sinh nội dung cho phần khung mới. **AI Enhance** là thao tác riêng để tăng nét và giảm mờ. [Các công cụ AI của Picsart](https://support.picsart.com/hc/en-us/articles/39757921110301-Picsart-AI-tools-AI-Expand-Remove-Object-AI-Enhance-and-more) | Giữ thao tác **Mở rộng ảnh** trên khung người dùng chọn. Kiểm tra vùng sinh có lấp đủ khung và nối tiếp nền. Khi cần tăng nét, thử trên vùng sinh trước rồi xem lại ở kích thước thật, đặc biệt với chữ, da và tóc. |

## Xingtu (醒图)

| Tính năng công bố | Cách áp dụng vào ChatBox |
| --- | --- |
| Công cụ chỉnh chân dung gồm bảo vệ nền, làm đều da và tăng độ dày tóc. [Mô tả Xingtu trên App Store](https://apps.apple.com/cn/app/id1500526240?platform=mac) | Áp dụng ý tưởng khoanh vùng ảnh hưởng. Với chỉnh tóc, mask bao gồm tóc cũ, chỗ tóc mới có thể xuất hiện và phần nền được phép thay đổi. Mắt, mặt hoặc kính có thể được bảo vệ bằng cọ xóa vùng chọn hoặc mask bảo vệ nếu thử nghiệm cho thấy cần thao tác riêng. |
| Các công cụ chỉnh màu gồm thanh trượt, bộ lọc và chức năng tham chiếu tông màu từ ảnh khác được nêu trong lịch sử phiên bản. [Mô tả và lịch sử phiên bản Xingtu](https://apps.apple.com/cn/app/id1500526240?platform=mac) | Thử **Đổi màu** trên vùng tô bằng Pillow. Điều chỉnh màu trên pixel gốc để giữ biến thiên sáng tối và kết cấu. Cho xem trước màu và cường độ. Thử trên tóc sáng, tóc tối và vùng tóc sát da trước khi chọn cách xử lý mặc định. |
| Lịch sử phiên bản giới thiệu chỉnh ảnh bằng hội thoại và tải ảnh lên trong chế độ dùng Seedream 5.5. [Lịch sử phiên bản Xingtu](https://apps.apple.com/cn/app/id1500526240?platform=mac) | Seedream là ứng viên để so sánh với GPT Image trên cùng ảnh, mask và yêu cầu. ComfyUI có mã tích hợp Seedream qua API để tham khảo cách truyền ảnh nguồn và ảnh tham chiếu. So sánh mức bám ảnh gốc, chi tiết vùng sinh, độ trễ và chi phí. [Node Seedream của ComfyUI](https://github.com/Comfy-Org/ComfyUI/blob/master/comfy_api_nodes/nodes_bytedance.py) |

Tài liệu công khai mô tả tính năng và thao tác của hai ứng dụng. Khi áp dụng vào ChatBox, cách dựng mask, phối màu, ghép biên và lưu phiên bản là quyết định kỹ thuật của dự án. Cần thử trực tiếp để so sánh chất lượng giữa các ứng dụng.

## Thứ tự đề xuất cho ChatBox

1. **Lưu ảnh AI hợp lệ trước bước ghép.** Editor đã có luồng lưu ảnh AI và bản ghép trong một số trường hợp mở rộng ảnh chưa đạt. Tận dụng cách lưu đó cho **Tô vùng sửa** khi ảnh ứng viên đã hợp lệ nhưng kiểm tra nguồn, ghép vùng hoặc đánh giá kết quả thất bại. Gắn ảnh với lượt tạo và lý do ở bước lỗi, cho tải lại từ **Tệp kết quả**. Giữ nhãn phân biệt ảnh AI, bản ghép và ảnh đã qua kiểm tra. [Xử lý và lưu bản chưa đạt](../../backend/chatbox/service.py#L563) · [Vị trí lưu tệp](../operations/local-docker.md)
2. **Thêm Đổi màu vào vùng tô hiện có.** Người dùng chọn màu và cường độ, xem trước phần thay đổi rồi xuất PNG theo kích thước ảnh nguồn. Dùng mask đã xác nhận để giới hạn ảnh hưởng của bước đổi màu và làm mềm mép ghép ở phía trong vùng được phép. Thử ảnh có nền gần màu tóc để phát hiện màu lan vào nền. [Ghép vùng và kiểm tra pixel](../../backend/chatbox/editor.py#L832)
3. **Thử cắt vùng có lề khi thay hoặc thêm nội dung.** Với vùng chiếm diện tích nhỏ, cắt từ ảnh nguồn và chừa ngữ cảnh đủ để thấy ánh sáng, hình dáng và vật thể lân cận. Đưa vùng AI tạo về đúng vị trí trên ảnh gốc, rồi kiểm tra phần ngoài mask. So sánh trực tiếp với gửi toàn ảnh vì một vùng cắt quá sát có thể thiếu ngữ cảnh về bố cục. [ComfyUI Inpaint Crop and Stitch](https://github.com/lquesada/ComfyUI-Inpaint-CropAndStitch)

Chọn vùng tự động, xóa bằng LaMa và chạy thêm Seedream là các thử nghiệm tiếp theo. Chọn vùng tự động có giá trị khi thao tác tô tóc hoặc vật thể chiếm nhiều thời gian. LaMa đáng thử khi có nhiều yêu cầu xóa vật thể đơn giản. Seedream đáng thử khi kết quả thay hoặc thêm nội dung vẫn thiếu chi tiết sau khi vùng chọn và đường ghép đã ổn định.

## Tiêu chí kiểm tra

| Tình huống | Kết quả cần kiểm tra |
| --- | --- |
| Đổi màu tóc trên ảnh có kính, tóc tơ và nền gần màu tóc | Kết cấu tóc và độ sáng tự nhiên ở mức zoom 100%. Pixel RGBA ngoài mask trùng với ảnh nguồn sau khi chuẩn hóa hướng ảnh. Kích thước ảnh xuất đúng kích thước nguồn. |
| Đổi kiểu tóc, thử cả toàn ảnh và vùng cắt có lề | So sánh kiểu tóc, đường tiếp giáp, màu da và chi tiết vùng sinh trên cùng ảnh và mô tả. Ghi lại thời gian và số lần tạo cần để có kết quả dùng được. |
| Xóa vật thể có bóng hoặc phản chiếu | Mask bao gồm các phần cần xóa. Nền được lấp liền mạch ở đường biên và vùng xung quanh giữ chi tiết. |
| Mở rộng ảnh chân dung sang khung 9:16 | Khung xuất đúng kích thước đích, phần mới được lấp đủ và nền nối tự nhiên. Kiểm tra pixel ở vùng bảo vệ theo vị trí của ảnh nguồn trên khung mới. |
| GPT Image đã trả ảnh hợp lệ nhưng bước ghép lỗi | Ảnh ứng viên và lý do lỗi hiển thị đúng lượt sau khi tải lại trang. Người dùng mở và tải được ảnh ứng viên từ **Tệp kết quả**. |

## Ca thực tế: mặt trời và vệt sáng bị gãy khi ghép

Phiên `73ec5516437f48dfb0f44ebbf2930220`, lượt `1ff669cd9b534b1e88b25ec359b4805a`. Yêu cầu là “Làm cho mặt trời tròn hơn; đường line mềm mại hơn”. Lượt này dùng **Tô vùng sửa** trên bản ghép của một lượt **Mở rộng ảnh** trước đó. Khi tái hiện, lấy đúng ảnh nền của lượt chỉnh vùng để phân biệt lỗi mới với các vấn đề có sẵn trong bản mở rộng. [Phiên local](http://localhost:8081/?session_id=73ec5516437f48dfb0f44ebbf2930220) · [Ảnh nền của lượt chỉnh](http://localhost:8081/files?path=output%2F73ec5516437f48dfb0f44ebbf2930220%2Feea3455e607c4c4fb9c78754d37ba975%2Fanh-ghep-lan-1.png) · [Bản ghép mới](http://localhost:8081/files?path=output%2F73ec5516437f48dfb0f44ebbf2930220%2F1ff669cd9b534b1e88b25ec359b4805a%2Fanh-ghep-lan-1.png)

- **Quan sát trên ảnh.** Ảnh nền có vệt sáng cong chạy từ mặt trời sang phải và nhạt dần trên nền trời. Bản ghép mới có một mảng xanh gấp khúc phía dưới bên phải mặt trời. Vệt sáng đổi đột ngột ở nơi đi qua mép vùng sửa.
- **Quan sát trong nhật ký.** Bước tạo ảnh và bước ghép đều hoàn tất. Terra nhận diện đường ghép rõ và vệt sáng bị đứt. Lần sửa pixel đầu tiên kết thúc với thông báo “Terra chưa tạo được ảnh sửa hợp lệ”. Lượt chỉnh thất bại và bản ghép được giữ để xem lại. Dữ liệu đã kiểm tra cho thấy các lệnh shell ở bước sửa báo lỗi, nhưng chưa xác định được nguyên nhân cụ thể từ nhật ký lượt này.
- **Giới hạn chẩn đoán.** Thư mục kết quả của lượt chỉnh vùng có bản ghép nhưng thiếu tệp ảnh ứng viên do GPT Image trả về. Có thể xác nhận vệt mới xuất hiện trên bản ghép khi so với ảnh nền. Cần có ảnh ứng viên để xác định chính xác phần nào do màu hoặc hình dạng AI tạo, phần nào xuất hiện khi căn và trộn hai ảnh.

### Điểm can thiệp trong luồng hiện tại

| Điểm trong ChatBox | Hành vi hiện tại và tác động | Cải thiện đề xuất |
| --- | --- | --- |
| **Cọ chọn vùng** | Hộp thoại có cọ tô và cọ xóa, xuất mask PNG. Backend ngưỡng hóa alpha thành vùng được sửa, nên nét cọ đồng thời quyết định ranh giới cứng của ảnh ghép. [Hộp thoại chọn vùng](../../frontend/src/dialog.jsx#L86) · [Đọc mask](../../backend/chatbox/editor.py#L262) | Thêm tùy chọn **Vùng chuyển tiếp** trong hộp thoại hiện có. Cho xem lớp phủ phần tô chính và phần đề xuất thêm trước khi xác nhận. Người dùng có thể xóa vùng sát chủ thể hoặc kéo dài vùng theo vệt sáng, bóng và phản chiếu. |
| **Căn ảnh ứng viên** | `aligned_candidate` kiểm tra tỷ lệ rồi đưa ứng viên về kích thước ảnh nền. Cùng kích thước vẫn có thể lệch vị trí của quầng, vệt sáng hoặc đường viền bên trong ảnh. [Căn kích thước ứng viên](../../backend/chatbox/editor.py#L476) | Kiểm tra độ liên tục của đường nét đi qua biên trước khi ghép. Nếu có dịch chuyển đáng kể, giữ ảnh ứng viên để đối chiếu và thử căn trong vùng ngữ cảnh hoặc sinh lại vùng cần sửa. |
| **Cân màu và hòa mép** | Backend lấy mẫu vành quanh mask để tính hiệu chỉnh màu. Sau đó trộn bằng alpha giới hạn phía trong vùng tô. Cách này giữ pixel ngoài mask nhưng có thể lộ mảng trên bầu trời có chuyển sắc. Cân màu cũng chưa thể nối một đường sáng có hai đầu lệch nhau. [Cân màu tại biên](../../backend/chatbox/editor.py#L398) · [Ghép và kiểm tra PNG](../../backend/chatbox/editor.py#L832) | Cho phần chuyển tiếp đã xác nhận tham gia vào phép ghép. Thử hiệu chỉnh độ sáng và màu theo từng đoạn biên, lấy mẫu ở vùng trời sạch và tránh tâm mặt trời hoặc vệt sáng. Trộn bằng trọng số giảm dần về mép ngoài. |
| **Sửa pixel sau đánh giá** | Terra nhận bản ghép, mask cho phép sửa và thông tin vùng chi tiết, rồi chạy script để tạo PNG. Backend kiểm tra kích thước và pixel ngoài vùng được phép. Khi Terra không tạo được ảnh hợp lệ, lượt dừng ở bản ghép đang có. [Luồng sửa pixel](../../backend/chatbox/service.py#L694) · [Kiểm tra ảnh sửa](../../backend/chatbox/editor.py#L712) | Đưa các phép cân màu và hòa mép có thể kiểm chứng vào backend để dùng lại. Dùng Terra để mô tả lỗi còn thấy sau khi ghép. Ghi lý do riêng cho lệnh sửa thất bại, tệp đầu ra thiếu và ảnh sửa bị kiểm tra pixel từ chối. |
| **Lưu kết quả theo từng bước** | Bản ghép có thể được lưu để xem lại. Luồng mở rộng đã có cách giữ ảnh AI và bản ghép ở một số nhánh lỗi. Ở ca chỉnh vùng này, thiếu ảnh AI để phân tích nguyên nhân. [Lưu bản xem thử](../../backend/chatbox/service.py#L789) · [Lưu ảnh AI của lượt mở rộng](../../backend/chatbox/service.py#L810) | Sau khi đọc và xác thực ảnh AI, lưu vào thư mục của lượt trước khi căn hoặc ghép. Hiển thị vai trò từng tệp và lý do lỗi. Giữ ảnh ứng viên, bản ghép, bản sửa biên nếu có và kết quả đạt dưới các tên khác nhau để thử lại không ghi đè. |

### Thiết kế và thứ tự thực hiện

1. **Giữ ảnh trung gian và lý do lỗi trước.** Lưu ảnh nền tham chiếu, ảnh AI hợp lệ và bản ghép theo đúng lần thử. Khi tải lại trang, người dùng phải mở được cả ảnh ứng viên và bản ghép còn lưu. Đối chiếu hai ảnh này giúp chọn đúng giữa sửa mask, căn hình, cân màu và sinh lại. Các lượt cũ chỉ có bản ghép vẫn mở được như hiện nay. [Luồng công bố ảnh](../../backend/chatbox/service.py#L841) · [Vị trí lưu ảnh](../operations/local-docker.md)
2. **Bổ sung vùng chuyển tiếp có xác nhận.** Dùng ba dữ liệu trong lúc xử lý. Vùng tô chính xác định nơi cần chỉnh rõ, vùng chuyển tiếp cho phép hòa mép, và vùng ngữ cảnh cung cấp hình ảnh cho mô hình. Hợp của vùng tô chính và vùng chuyển tiếp là phạm vi được phép thay đổi. Vùng ngữ cảnh có thể rộng hơn phạm vi này. Backend áp dụng cùng phạm vi đã xác nhận khi ghép, khi Terra sửa và khi kiểm tra PNG. Lưu vùng chuyển tiếp cùng thiết lập thử lại. Với lượt cũ hoặc lượt chỉ gửi một mask, dùng vùng tô đã lưu và cách hòa mép hiện có. [Vùng tô gửi từ giao diện](../../frontend/src/main.jsx#L839) · [Lưu thiết lập thử lại](../../backend/chatbox/main.py#L489)
3. **Xử lý riêng hình mặt trời và cường độ vệt sáng.** Thử làm tròn mặt trời trong vùng nhỏ bằng ảnh AI. Giữ đường cong sẵn có của vệt sáng và giảm dần độ sáng hoặc độ tương phản cục bộ trên pixel ảnh nền. Vùng chuyển tiếp nên chạy theo vệt sáng đến chỗ nó đã nhạt, tránh cắt ngang ở đoạn còn rõ. Nếu cần AI vẽ lại cả vệt, dùng crop chứa toàn bộ đoạn cần nối, thêm phần trời làm ngữ cảnh và ghi tọa độ để ghép về đúng kích thước. [Crop and Stitch](https://github.com/lquesada/ComfyUI-Inpaint-CropAndStitch)
4. **Đánh giá đường ghép theo loại chi tiết.** Với nền trời, so độ sáng và sắc độ ở hai phía biên để phát hiện dải màu gấp khúc. Với đường sáng, so vị trí, hướng và độ rộng của đường khi nó đi qua biên. Nếu hai đầu lệch vị trí, xử lý căn hoặc vùng chọn trước khi tăng độ rộng hòa mép. Kiểm tra trên crop độ phân giải gốc và xem lại toàn ảnh để phát hiện mảng màu lớn. [Crop kiểm tra chi tiết hiện có](../../backend/chatbox/editor.py#L618)

Hướng dẫn AI Replace của **Picsart** khuyên chọn đủ các phần của vật thể và xem lại viền, bóng và ánh sáng trước khi lưu. ChatBox có thể áp dụng điều này cho cả chi tiết kéo dài ra khỏi vật thể như vệt sáng và phản chiếu. **Xingtu** công bố các thao tác chỉnh cục bộ và bảo vệ nền, phù hợp với việc thử một phép chỉnh cường độ riêng cho vệt sáng. Các cơ chế mask và hòa mép ở trên là thiết kế đề xuất cho ChatBox. [Hướng dẫn Picsart](https://picsart.com/tutorials/replace-objects-in-photos-with-ai-generated-content/) · [Mô tả Xingtu trên App Store](https://apps.apple.com/cn/app/%E9%86%92%E5%9B%BE-%E5%85%A8%E8%83%BD%E4%BF%AE%E5%9B%BE%E7%A5%9E%E5%99%A8/id1500526240?platform=mac)

### Nghiệm thu cải thiện đường ghép

| Ca kiểm tra | Điều kiện đạt |
| --- | --- |
| **Mặt trời trong phiên đã ghi** | Dùng đúng ảnh nền và mô tả của lượt gốc. So bản hiện có, bản thêm vùng chuyển tiếp và bản chỉnh cường độ trên ảnh nền. Ở mức zoom 100%, vệt sáng liền mạch qua biên, bầu trời không xuất hiện mảng xanh gấp khúc và mặt trời tròn hơn theo yêu cầu. |
| **Phạm vi được phép sửa** | PNG giữ kích thước ảnh nền. Số pixel RGBA thay đổi ngoài phạm vi đã xác nhận bằng 0 sau khi chuẩn hóa hướng ảnh. Cờ, người và núi trong ca này nằm ngoài phạm vi sửa. |
| **Tóc tơ, bóng và phản chiếu** | Thử thêm tóc sát da, tóc trước nền trời và vật thể có bóng. Lớp phủ cho thấy rõ phần được phép chỉnh trước khi gửi. Sau khi ghép, mép không có quầng sáng mới hoặc bóng bị cắt cụt. |
| **Tải lại, thử lại và lỗi nửa chừng** | Tệp ứng viên hợp lệ còn mở được khi ghép hoặc sửa pixel lỗi. Lượt thử lại dùng đúng ảnh nền và vùng đã xác nhận. Lượt cũ vẫn tải được bằng thiết lập đã lưu. |
| **Chi phí thực hiện** | Ghi số lần gọi mô hình và thời gian từng bước. Đánh giá lợi ích của phép chỉnh cường độ cục bộ bằng ca mặt trời trước khi mở rộng sang các hiệu ứng khác hoặc thử thêm model. |

Với lỗi vệt màu của ca này, vùng chuyển tiếp và chỉnh cường độ trực tiếp là hai thử nghiệm ưu tiên. Seedream và LaMa vẫn là ứng viên cho các bài toán đã nêu ở trên. Hiện ghi chú đã có đối chiếu ảnh đầu vào của lượt, bản ghép và nhật ký. Chất lượng các bản thử mới còn cần đo sau khi triển khai.

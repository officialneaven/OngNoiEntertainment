# ON-02 · Danh sách chương trong trình đọc

Yêu cầu 15/12/2026 tại #doc-sach, kế thừa ON-01. Vai trò Architect, FE và BE cùng làm việc trên bản địa, không có Git. Không sửa nội dung Drive, tệp sách, số trang hoặc giá trị dấu đọc cũ khi chuyển phiên bản.

| Ai | Cái gì | Dữ liệu | Luật | Xong khi | Không làm |
|---|---|---|---|---|---|
| Ông | Chọn chương như playlist, tìm tên, chuyển mục liền kề | Cấu trúc EPUB, mục lục thật và dòng tiêu đề | GET /api/drive/file/{id}/chapters trả mảng title, page từ 0, start tính theo Unicode, label nếu có | Mở đúng mục, làm nổi dòng hiện tại, mở lại dấu cũ, dùng được trên màn hình hẹp | Không tự chia đều thành chương giả, không sửa Drive |

Chủ sở hữu tích hợp main.py, reader.py, chapters.py, static, layout.css và test_chapters.py. Giữ quyền kiểm tra thư mục như khi đọc. Đọc trang phải dùng được ngay cả khi lập mục lục chậm hoặc lỗi. Hủy kết quả cũ khi đổi sách. Kiểm tra bằng npm run build, npm run check, python -m unittest discover, Chromium trên cổng thử 8010 với dấu đọc tạm. Không chạy cùng cách sai quá hai lần. Chỉ khởi động lại máy chủ đã xác minh ở loopback.
## Bổ sung ON-02 · Thẻ đọc và xem tiếp

| Ai | Cái gì | Dữ liệu | Luật | Xong khi | Không làm |
|---|---|---|---|---|---|
| Ông | Hàng thẻ gần đây trong hai danh mục | Dấu đọc hiện có, watching.json, localStorage | Tiến độ video từ player YouTube hoặc Drive, sắp mới nhất, bỏ khi kết thúc | Chạm thẻ mở đúng tệp hoặc playlist tại vị trí đã dừng sau khi tải lại | Không thu lịch sử ngoài ứng dụng |

GET/POST /api/watching xử lý giây xem, độ dài, nguồn và ID. Bảo vệ bằng cùng xác thực như dấu đọc. Tải tệp vẫn qua bộ kiểm tra quyền. Dùng dữ liệu thử biệt lập.
## Tìm chung và cài đặt

| Ai | Cái gì | Dữ liệu | Luật | Xong khi | Không làm |
|---|---|---|---|---|---|
| Ông | Tìm từ thanh trên | Chỉ mục Drive, YouTube, dấu xem đọc | GET /api/search?q trả files với source, trạng thái partial và indexing | Có biểu tượng, gợi ý theo chữ, bấm tiếp tục hay mở từ đầu | Không tìm ngoài thư viện |
| Ông | Cài đặt và lỗi video | Cửa sổ cài đặt, lỗi IFrame API | Đưa nút mở nguồn vào cửa sổ riêng | Thấy được lý do theo mã nếu có, chọn nguồn từ cài đặt | Không đổi quyền YouTube |

Luồng tìm chung bắt đầu từ thanh trên, qua truy vấn rồi mở thẻ tương ứng. Khi lỗi vẫn chuyển được nguồn trong Cài đặt. Giữ bản dự phòng của từng thư mục.

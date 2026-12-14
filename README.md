# Góc của Ông

Ứng dụng xem video và đọc sách bằng tiếng Việt cho người lớn tuổi. Thanh tìm kiếm chung gợi ý cả video lẫn sách. Thẻ **Tiếp tục xem** và **Tiếp tục đọc** đưa người dùng về vị trí đã lưu.

## Chạy trên máy cá nhân

Mã nguồn nằm trong [webapp](webapp). Bản công khai chỉ chứa cấu hình mẫu. Các mã minh họa không phát video hoặc mở được Drive.

1. Cài Python 3.14. Trong thư mục `webapp`, chạy `python -m pip install -r requirements.txt`.
2. Sao chép `sources.example.json` thành `sources.json`. Điền ID thư mục Drive của tủ cá nhân (`mine`), kho chung (`library`) và kho video dự phòng (`media`).
3. Sao chép `playlists.example.json` thành `playlists.json`. Mỗi danh sách cần ID YouTube, tên, ID thư mục Drive dự phòng và danh sách bài. Mỗi bài có ID video và tiêu đề. Trường tùy chọn `backup` là ID tệp video tương ứng trong kho Drive. Có thể dùng lại hai tệp cấu hình từ bản cài riêng.
4. Đặt `token.json` ở thư mục gốc, cùng cấp với thư mục `webapp`. Dùng thông tin OAuth của tài khoản được phép đọc Drive, gồm `client_id`, `client_secret`, `refresh_token`. Nếu cập nhật danh sách bằng `python refresh_playlists.py`, tài khoản cần quyền đọc YouTube và YouTube Data API. Giữ các tệp này trên máy chủ.
5. Trong `webapp`, chạy `python -m uvicorn main:app --host 127.0.0.1 --port 8000` và mở [Góc của Ông](http://127.0.0.1:8000/). Trên Windows có thể chạy `run.bat`.

[Cách sử dụng và truy cập qua Wi-Fi](webapp/README.md) · [Kiểm tra chức năng](webapp/docs/round02.md)

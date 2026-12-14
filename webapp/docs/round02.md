# ON-03 · Cuộn liên tục qua truyện

Trình đọc tải trước các trang lân cận và đánh dấu trang ở đầu vùng đọc. Khi cuộn qua cuối truyện, trang đầu mục kế tiếp liền kề. Cuộn ngược trở lại trang trước, mục lục theo trang đang đọc. Bộ đệm giới hạn các trang ngoài vùng nhìn.

- Lưu dấu theo ID sách, số trang và phần cuộn trong trang hiện tại, để đọc tiếp sau khi đóng hoặc tải lại.
- Thử nghiệm Chromium bằng Liêu Trai EPUB trên thư mục My Book. Mục lục đọc đúng thứ tự truyện 1 ở trang 31, truyện 2 ở trang 33. Thử cuộn lên, lưu, đóng, mở lại và cuộn xuống.
- Chạy `python smoke.py`, `npm run build`, `npm run check`, `python -m unittest discover -v`.

## ON-04 · Cột phát video

Màn hình lớn dùng lề hẹp hơn, cột trái xếp tối đa ba video đang xem dở ở trên và cho danh sách phát cuộn trong phần chiều cao còn lại. Trình phát sử dụng phần rộng bên phải. Điện thoại vẫn hiển thị danh sách gập và nội dung một cột.

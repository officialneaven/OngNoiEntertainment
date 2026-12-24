# Góc của Ông

## Mở ứng dụng

- Trên máy này, chạy **run.bat** và mở [Góc của Ông](http://127.0.0.1:8000). Nếu máy chủ đang chạy, chỉ mở liên kết.
- Trên điện thoại, máy tính bảng hoặc máy khác, cho thiết bị vào cùng Wi-Fi gia đình. Chạy **run-lan.bat** trên máy chứa ứng dụng. Mở địa chỉ cổng 8012 hiện trong cửa sổ trên thiết bị đó (không cần đăng nhập). Để máy chủ chạy khi sử dụng. Nhấn Ctrl+C để dừng.
- Chỉ dùng chế độ mạng trên Wi-Fi riêng đáng tin. Kết nối HTTP nội bộ chưa mã hóa. Không mở cổng ra Internet. Nếu Windows hỏi về tường lửa, chỉ chọn mạng riêng. Mật khẩu đổi sau mỗi lần chạy lại. Người đăng nhập dùng chung một tủ và một lịch sử đọc.
- Cần kết nối mạng để tải sách từ Drive và phát video. Máy chủ sử dụng thông tin OAuth ở thư mục cha, thiết bị xem không cần nhận token Google.

## Cách dùng

Chọn **Xem video** rồi chọn danh sách bên trái hoặc mở **Danh sách phát** trên điện thoại. Hàng **Tiếp tục xem** nằm trên cả danh sách và trình phát khi có bài xem dở. Nhấn thẻ để xem tiếp. Trong **Cài đặt** có thể bật tự chuyển sang bản dự phòng khi YouTube báo lỗi, chọn **Mở YouTube** hoặc **Xem từ Drive**. Chỉ tự chuyển được khi bài có tệp dự phòng tương ứng.

Ô tìm kiếm trên thanh đầu trang tra tên sách, video và danh sách phát, hỗ trợ tiếng Việt không dấu. Biểu tượng cho biết loại kết quả. Chọn một mục để mở tại vị trí đã lưu hoặc từ đầu. Khi mới chạy máy chủ, kết quả có thể xuất hiện dần trong vài phút.

Chọn **Đọc sách** rồi chọn **Sách của tôi** hoặc một mục trong **Kho sách**. **Thêm vào tủ** lưu tham chiếu tới sách trên máy chủ. Bỏ khỏi tủ vẫn giữ dấu đọc. Các thao tác này không sửa, sao chép hoặc xóa tệp gốc trên Drive. Hàng **Tiếp tục đọc** mở lại các sách đọc dở từ cả hai nguồn.

Nếu sách có mục lục hoặc tiêu đề có thể nhận diện, chọn chương, hồi hoặc truyện trong danh sách bên cạnh trang đọc. Trên màn hình nhỏ, mở mục lục để tìm và chuyển chương. Nếu chưa nhận diện được chương, dùng số trang.

Khi đọc, thay đổi cỡ chữ bằng **A− / A+**, chuyển trang bằng nút hoặc phím trái, phải. Nhập số trang rồi nhấn **Đi**. Ứng dụng nhớ trang và tỷ lệ cuộn, cho phép bấm **Đánh dấu** để lưu ngay. **Đọc tiếp** tự mở lại vị trí đó. Mỗi tệp có một vị trí gần nhất. Màn hình có kích thước khác nhau có thể hiển thị lệch vài dòng.

- Đọc văn bản từ EPUB, MOBI, PRC, AZW, AZW3 không khóa tương thích, PDF có chữ, TXT, MD, HTML, FB2, DOCX, ODT và Google Docs. Cách chia trang của ứng dụng có thể khác số trang bản in.
- Xem bản gốc hoặc phóng to trang ảnh với PDF quét, XPS, CBZ và các ảnh JPEG, PNG, GIF, TIFF, BMP. Không nhận dạng chữ trong ảnh.
- Tệp mã hóa, định dạng chưa hỗ trợ hoặc trang web ngoài có nút mở nguồn và ô ghi vị trí thủ công. Nếu bản PRC Liêu Trai bị khóa, chọn **Đọc bản EPUB**. Giới hạn tệp sách 96 MiB, văn bản và XML 16 MiB. Tệp lớn hơn có thể mở trực tiếp trên Drive.

## Bảo trì

Xem [cài đặt](../README.md) khi chuyển máy. Sao lưu riêng `sources.json`, `playlists.json`, `progress.json`, `watching.json` và `shelf.json` nếu có. Chỉ các thư mục đã cấu hình trong sources.json và tệp con được phục vụ. Dữ liệu thư mục và quyền được lưu đệm ngắn hạn.

Trình phát nhận playlist thật của YouTube. Tiêu đề, thứ tự bài và ảnh trong giao diện lấy từ `playlists.json`. Khi danh sách thay đổi, chạy `python refresh_playlists.py` rồi khởi động lại ứng dụng. Lệnh này đọc các playlist đã cấu hình, không ghi lên YouTube.

Nguồn thiết kế ở `tokens.json`. Bố cục nằm trong `layout.css` và `static/xiangqi.css`. Quy tắc cỡ chữ tập trung ở `typography.css`. Giao diện đã dựng sẵn và có phông chữ cục bộ Google Sans, biểu tượng SVG Lucide. Khi chỉnh sửa, chạy `npm ci`, `npm run build`, `npm run check`. Build tạo `static/style.css`, `static/tokens.css` và `static/fonts.css`. Biến giao diện (chỉ nền sáng) có trong `tokens.manifest.json`. Tranh gốc ở art, biểu tượng SVG và phông chữ kèm giấy phép trong static.

Giao diện dùng năm cấp chữ, từ lớn đến nhỏ gồm `font-title`, `font-section`, `font-subheading`, `font-copy` và `font-timing`. Nút A−/A+ đổi tỷ lệ chung. Trình đọc có mức thu phóng riêng cho nội dung sách. Khi màn hình hẹp, đổi bố cục và giữ nguyên cấp chữ.

Mỗi khai báo padding và bo góc dùng một biến trong `tokens.json`. Dùng `--gap-surface` bên trong panel và `--grid-gap` giữa các panel. Build kiểm tra các quy tắc về cỡ chữ, padding, bo góc và chặn kích thước pixel cố định.

Chạy `python -m unittest discover -v` để kiểm tra ngoại tuyến. Chạy `python smoke.py` với Playwright và Chromium đã cài để đọc thử nguồn thật tại cổng 8010. Dấu đọc thử được lưu trong thư mục tạm.

[Báo cáo kiểm tra](docs/round02.md) · [Luồng sử dụng và dữ liệu](docs/plan/BAData/flows.drawio)

## Khám phá, bóng đá, xoá video và đồng bộ real-time

- **Khám phá** (tab đầu tiên) gom thời tiết Nha Trang, tin mới từ VnExpress, Thanh Niên, Dân Trí, tỷ giá USD, từ tiếng Anh mỗi ngày, lối tắt và hàng **Tiếp tục xem**. Trang tĩnh trên Vercel cũng tải được các mục này.
- **Bóng đá** xem kết quả, lịch thi đấu, bảng xếp hạng Ngoại hạng Anh, đội hình và thống kê trận đấu của Manchester United. Dữ liệu lấy từ ESPN công khai, cùng nguồn mà thư viện EasySoccerData dùng.
- **Xoá video**: trong tab **Xem video**, bấm nút thùng rác cạnh một bài để bỏ bài đó khỏi danh sách phát trên YouTube. Cần tài khoản có quyền ghi YouTube (`token.json`) và máy chủ chạy cục bộ; bản tĩnh không có nút này.
- **Tự đồng bộ**: khi chạy `run.bat` hoặc `router.py`, máy chủ đặt `ONG_YOUTUBE_WATCH=1`, đọc lại danh sách phát YouTube mỗi 60 giây và đẩy thay đổi tới mọi trình duyệt đang mở qua `/api/events` (Server-Sent Events). Có thể bấm **Đồng bộ ngay** bằng `POST /api/playlists/refresh`.
- **Tự cập nhật bản production**: GitHub Action `.github/workflows/youtube-refresh.yml` chạy `refresh_youtube.py` mỗi 3 giờ (và khi bấm Run workflow). Script ưu tiên đọc YouTube Data API v3 bằng secret `GOOGLE_TOKEN` trong GitHub (nội dung file `token.json`); nếu thiếu hoặc token OAuth hết hạn/thu hồi, script tự chuyển sang đọc trực tiếp các playlist công khai từ YouTube không cần OAuth và ghi rõ lý do lỗi OAuth trong log. Khi cập nhật, script ghi `static/youtube.json`, ghi một dòng vào `docs/youtube-refresh.log`, rồi Action commit và push để Vercel deploy lại. Playlist trả lỗi 404 (bị xoá hoặc để riêng tư khi đang dùng OAuth) được giữ dữ liệu cũ và ghi số lần vào log; đến lần 404 thứ 3 liên tiếp thì script tự bỏ playlist đó khỏi app; số lần đếm nằm trong `playlist-misses.json`. Một lần đọc thành công sẽ xoá số lần đếm.
- **Ẩn playlist**: thêm `"hidden": true` vào mục của playlist trong `playlists.json` và `static/youtube.json`. App giữ dữ liệu, vẫn cập nhật từ YouTube, nhưng không hiện playlist đó trong tab **Xem video** và không gợi ý video của nó ở **Tiếp tục xem**. Cách nhanh: `python toggle_hidden.py "<tên hoặc ID>"` để ẩn, thêm `--show` để hiện lại; sau đó chạy `node build-vercel.mjs` rồi commit và push. Muốn bỏ một playlist khỏi app: xoá mục của nó trong `playlists.json` và `static/youtube.json`, rồi chạy `node build-vercel.mjs`.
- **Xem từ xa trên 5G**: chạy `python router.py` (cần `cloudflared` trong PATH). Script mở máy chủ dev ở cổng 8010 và đường hầm Cloudflare, in địa chỉ `https://...trycloudflare.com`. Máy chủ chỉ chấp nhận đường hầm khi tên miền đúng dạng `*.trycloudflare.com` và có đủ header `cf-ray` và `cf-connecting-ip`. Bản production: https://webappongnoi.vercel.app/
- **Chạy trên Altare (miễn phí)**: một sandbox chạy chung app và dịch vụ giọng đọc bằng `run-altare.sh`; xem [docs/altare.md](docs/altare.md).
- **Giao diện**: các khoảng đệm dùng chung token trong `tokens.json` (`--pad-bar`, `--pad-head`, `--pad-surface`, `--pad-item`, `--gap-surface`), áp dụng cho thanh đầu trang, sidebar, thẻ, hộp thoại và các trang mới.

Sau khi sửa giao diện, chạy `npm ci`, `npm run build`, `npm run check`. Kiểm tra Python: `python -m unittest discover -v`.

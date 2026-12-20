# Kế hoạch: engine TTS đọc truyện

Ngày lập: 20/12/2026. Trạng thái: mới lập kế hoạch, chưa viết mã.

## 1. Mục tiêu

1. Nút "Nghe" trong trình đọc. Bấm một lần là máy đọc thành tiếng.
2. Đọc đúng vị trí: mở sách mới, đọc tiếp, sang chương, hết truyện đều có câu chào riêng.
3. Bôi vàng câu đang đọc. Trang tự cuộn theo.
4. Ghi nhớ chỗ đã đọc. Mở lại thì đọc tiếp đúng câu đó.
5. Cho phép chọn chỗ bắt đầu: bấm "Đọc từ đây" tại chỗ đang xem, hoặc bôi đen một đoạn rồi "Đọc đoạn này". Nhờ vậy bỏ qua trang bìa, trang tên sách và mục lục.

## 2. Chọn engine

| Lựa chọn | Chi phí | Chất giọng tiếng Việt | Kết luận |
| --- | --- | --- | --- |
| Web Speech API (`speechSynthesis`) trong trình duyệt | 0 đồng, không cần khoá | Phụ thuộc máy: tốt trên Windows/Android, kém hơn trên Linux | **Dùng ở bước 1** |
| Google Cloud TTS, FPT.AI, ElevenLabs (trả theo ký tự) | Theo ký tự, cần khoá API | Tốt, giọng đều | Để dành bước 2 nếu giọng máy chưa đạt |

Bước 1 dùng giọng sẵn có của trình duyệt. Không thêm dịch vụ, không thêm khoá, không thêm phí. Mã viết theo một lớp mỏng `speak(text)` để sau này thay bằng âm thanh từ máy chủ mà không phải sửa phần giao diện.

Giới hạn cần biết:

- Chrome cắt mỗi câu nói ở khoảng 200–300 ký tự. Vì vậy phải chia văn bản thành câu ngắn trước khi đọc.
- Danh sách giọng lấy bất đồng bộ (`voiceschanged`). Nếu máy không có giọng `vi`, hiện thông báo và cho chọn giọng khác.
- Trên iOS, âm thanh chỉ chạy sau một thao tác chạm của người dùng. Nút "Nghe" đã đáp ứng điều này.

## 3. Kiến trúc

### Máy chủ

1. `reader.py`: thêm `speech_text(raw, name, rows, index)`.
   - Mở sách một lần (`_open`).
   - Lấy trang bắt đầu từ `rows[index]["page"]`.
   - Nối văn bản từ trang đó đến trước trang của chương kế tiếp.
   - Cắt phần đầu trang theo `rows[index]["start"]`.
   - Chuẩn hoá: gộp khoảng trắng, bỏ dòng trống, bỏ số trang lẻ.
   - Trả `{"text", "page", "start", "pages"}`.
2. `main.py`: thêm `GET /api/drive/file/{file_id}/speech?chapter=N`.
   - Gọi `chapters(raw, name)` để lấy mục lục (đã có cache `chapter_cache`).
   - Gọi `speech_text` và cache kết quả trong `speech_cache` (OrderedDict, giới hạn như `chapter_cache`).
   - Trả `{chapter, label, title, number, text, page, next}`. `next` là chỉ số chương sau, `null` nếu là chương cuối.
   - Sách không nhận diện được mục lục: trả `text` của cả trang hiện tại và `chapter: null`.
3. `main.py`: mở rộng `Progress` (dòng 317) thêm trường tuỳ chọn:

   ```python
   speechChapter: int | None = Field(default=None, ge=0, le=100_000)
   speechSentence: int = Field(default=0, ge=0, le=1_000_000)
   ```

   Bản ghi cũ vẫn hợp lệ. `test_main.py` phải thêm một ca: gửi bản ghi có hai trường mới, đọc lại thấy đúng.

### Trình duyệt

1. `static/tts.js` (mới, khoảng 250 dòng) làm toàn bộ việc đọc:
   - `split(text)` chia câu theo `. ! ? … :` và xuống dòng; gộp câu quá ngắn; cắt câu dài hơn 240 ký tự tại dấu phẩy.
   - `start(options)`, `pause()`, `resume()`, `stop()`, `rate`, `voice`.
   - Hàng đợi: nói xong một câu thì báo `onSentence(index)`; gọi `onEnd()` khi hết chương.
   - Khi hết chương: tự lấy chương sau, đọc câu "sang chương" rồi đọc tiếp. Hết chương cuối: đọc câu kết thúc.
2. `static/reader.js`:
   - Thêm nút `#listen` vào thanh công cụ (sau nút cỡ chữ).
   - Thêm `#listen-bar` (Tạm dừng, Tiếp tục, Dừng, tốc độ 0.8–1.6, chọn giọng).
   - Hàm `highlight(page, from, to)`: dùng `TreeWalker` trên các nút chữ của `article`, bọc đoạn bằng `<mark class="tts-now">`. Gỡ bôi vàng câu trước trước khi bôi câu mới.
   - Câu nằm ở trang khác: gọi `loadPage(page, 0)` rồi bôi vàng sau khi trang vẽ xong.
   - Cuộn: đưa `<mark>` vào giữa khung đọc bằng `scrollIntoView({block: 'center'})`.
   - Lưu vị trí: ghi `speechChapter`, `speechSentence`, `page`, `offset` vào bản ghi `progress` hiện có, mỗi câu một lần, chờ 1 giây (debounce).
3. `static/index.html`: thêm nút và thanh điều khiển trong `#reader`.
4. `static/style.css`: kiểu `mark.tts-now` (nền vàng nhạt theo `--accent`), kiểu thanh `#listen-bar`, và bản compact cho màn hình nhỏ.

## 4. Câu chào

| Tình huống | Câu đọc trước nội dung |
| --- | --- |
| Mở sách lần đầu | Xin được giới thiệu đến quý vị thính giả tác phẩm mang tên "TÊN". |
| Đọc tiếp từ chỗ đã lưu | Xin được tiếp tục gửi đến quý vị tác phẩm "TÊN", chương số N. |
| Sang chương mới trong lúc đọc | Chương số N: TÊN CHƯƠNG. |
| Hết chương cuối | Tác phẩm mang tên "TÊN" cũng đã đến hồi kết, xin chào và hẹn gặp lại quý vị thính giả. |

Câu "sang chương" do tôi đề xuất, vì yêu cầu chưa ghi rõ nội dung. Ông sửa lại câu chữ nếu cần.

Quy tắc chọn câu:

- Chưa có bản ghi `progress` cho sách: đọc câu mở đầu, bắt đầu ở chương 1 (hoặc chương đầu tiên trong mục lục). Bỏ qua trang bìa và trang mục lục.
- Có `speechChapter` và `speechSentence`: đọc câu "đọc tiếp", mở đúng chương, đúng câu.
- Chỉ có `page`/`offset` (bản ghi cũ): đọc câu "đọc tiếp", bắt đầu từ câu đầu của trang đã lưu.
- Sách không có mục lục: đọc từ trang đang mở, bỏ câu chào chương.

## 5. Chọn vị trí tuỳ biến

1. Nút "Đọc từ đây" trong thanh điều khiển: lấy trang đang hiện, tìm đoạn văn gần mép trên khung đọc, đọc từ đoạn đó.
2. Bôi đen đoạn văn rồi bấm "Đọc đoạn này" (nút hiện khi có vùng chọn trong `#paper`).
3. Trong mục lục: mỗi chương có nút nghe riêng (biểu tượng loa) để đọc đúng chương đó.
4. Khi người dùng chọn vị trí, ghi luôn vào `progress` để lần sau đọc tiếp từ đó.

## 6. Các bước làm

| Bước | Việc | Kết quả kiểm tra |
| --- | --- | --- |
| 1 | `split()` và câu chào trong `tts.js`; hàm thuần, không phụ thuộc DOM | `test_tts.py` không chạy được JS, nên kiểm tra bằng `node --test static/tts.test.mjs` hoặc một trang thử. Đơn giản hơn: đặt phần chia câu vào `static/tts.js` và kiểm tra bằng một script node nhỏ. |
| 2 | Endpoint `/speech` + `speech_text` + cache | `test_catalog.py`: mục lục giả, kiểm tra văn bản chương cắt đúng `start` và dừng trước chương sau; sách không mục lục trả trang hiện tại |
| 3 | Nút Nghe, thanh điều khiển, đọc một chương | Chạy `python main.py`, bấm Nghe, nghe hết một chương ngắn |
| 4 | Bôi vàng câu đang đọc + tự cuộn | Xem bằng mắt trên Chrome và trên khổ 390×844 |
| 5 | Lưu và đọc tiếp; câu chào theo bảng | Đọc 20 giây, đóng sách, mở lại: đúng câu, đúng chương |
| 6 | Sang chương tự động, hết truyện | Đọc đến cuối chương ngắn, nghe câu chuyển; sách một chương, nghe câu kết |
| 7 | Chọn vị trí: "Đọc từ đây", "Đọc đoạn này", loa trong mục lục | Bỏ qua trang bìa và mục lục đúng |
| 8 | Kiểu dáng, bàn phím, màn hình nhỏ; cập nhật README | `node --check static/*.js`, `python -m py_compile *.py`, ảnh chụp màn hình |

Mỗi bước là một commit nhỏ. Không gộp bước 3–7 vào một commit.

## 7. Kiểm thử

1. `test_catalog.py`: `speech_text` với sách giả 3 chương; chương giữa; chương cuối; `start` lớn hơn độ dài trang.
2. `test_main.py`: endpoint trả 200 và đúng khoá; sách không tồn tại trả 404; `Progress` nhận trường mới, từ chối số âm.
3. `smoke.py`: headless Chromium không có giọng đọc. Trong `smoke.py`, thay `window.speechSynthesis` bằng đối tượng giả ghi lại câu đã nói, rồi kiểm tra: bấm Nghe thì có câu chào; bôi vàng xuất hiện; đóng rồi mở lại thì câu đầu là câu "đọc tiếp".
4. Thử tay trên Chrome Windows: chọn giọng `vi-VN`, tốc độ 1.0 và 1.4, tai nghe.

## 8. Rủi ro

| Rủi ro | Cách xử lý |
| --- | --- |
| Máy không có giọng tiếng Việt | Hiện thông báo, gợi ý cài gói giọng trong Windows/Android; vẫn cho đọc bằng giọng mặc định |
| Giọng máy đọc sai tên riêng, số chương | Đọc số chương bằng chữ ("chương mười hai" thay vì "chương 12") ở phần câu chào |
| Chia câu sai ở từ viết tắt | Danh sách ngoại lệ ngắn: `TP.`, `PGS.`, `TS.`, `Q.`, `tr.`; không cắt sau các từ này |
| Bôi vàng làm hỏng cấu trúc `article` đã có tiêu đề chương | Bọc bằng `mark`, không thay nút chữ; gỡ `mark` trước khi `locate` chạy lại |
| Trình duyệt tạm dừng khi chuyển tab | Giữ nguyên hàng đợi; khi quay lại, đọc tiếp câu đang dở |
| Tốn pin và dữ liệu trên điện thoại | Giọng trình duyệt chạy tại máy; không tải âm thanh từ mạng ở bước 1 |

## 9. Việc không làm trong kế hoạch này

- Không tạo tệp MP3, không lưu âm thanh trên máy chủ.
- Không thêm dịch vụ TTS trả phí, không thêm khoá API.
- Không đọc sách PDF dạng ảnh (không có chữ để đọc).
- Không đọc song song nhiều sách.

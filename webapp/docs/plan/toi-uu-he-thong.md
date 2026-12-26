# Phương án tối ưu hệ thống Góc của Ông

Ngày lập: 26/12/2026. Trạng thái: **kế hoạch, chưa sửa mã**.

Năm việc, xếp theo thứ tự nên làm:

| # | Việc | Ước lượng | Vì sao làm trước/sau |
| --- | --- | --- | --- |
| 1 | Tải sách lên Drive + sửa quyền ghi | ~1 ngày | Cần đăng nhập Google lại một lần; làm chung với việc 2 |
| 2 | Token Google hết hạn | ~0,5 ngày | Cùng đợt đổi quyền, tránh phải cấp lại token hai lần |
| 3 | Đọc sách (TTS) liền mạch hơn | ~1 ngày | Người dùng thấy rõ nhất; không cần đổi quyền |
| 4 | YouTube: CRUD đầy đủ, sửa quota | ~1,5–2 ngày | Phụ thuộc việc 1–2 ít; cần chốt nguồn dữ liệu playlist |
| 5 | Engine cờ thường trú, tự chuyển WASM | ~1 ngày | Độc lập, làm sau cùng |

Tổng khoảng 5–5,5 ngày. Mỗi việc là một commit riêng, mỗi việc có kiểm tra riêng.

---

## 1. Thêm sách vào thì sách phải nằm trên Drive (thư mục của ông)

### Hiện trạng

- App chỉ **đọc** hai thư mục Drive trong `catalog.py`: `MYBOOK_FOLDER` ("Sách của tôi") và `LIB_FOLDER` ("Kho sách"). Chưa có chức năng tải tệp lên.
- Nút **Thêm** trong tủ gọi `PUT /api/shelf/{id}` → `catalog.copy_to_mine()` (`files.copy` của Drive). Nhưng token hiện có quyền `youtube` + `drive.readonly` (`yt_playlist.py`, biến `SCOPE`). Drive không cho sao chép khi chỉ có quyền đọc, nên lệnh trả 403. `main.py` bắt mọi lỗi rồi lưu bản tham chiếu vào `shelf.json`; vì vậy **hiện không có tệp nào được sao chép sang thư mục của ông**. Test hiện tại chỉ dùng dữ liệu giả nên không lộ lỗi này.
- Cũng vì vậy, thao tác sửa/xóa tệp trong "Sách của tôi" chưa làm được.

### Phương án

1. **Đổi quyền Google một lần**
   - Đổi scope thành `https://www.googleapis.com/auth/drive` (đọc + ghi) và giữ `https://www.googleapis.com/auth/youtube`.
   - Không dùng `drive.file`: quyền này chỉ thấy tệp do chính app tạo, không thấy thư mục "Sách của tôi" và "Kho sách" hiện có.
   - Chạy lại `yt_playlist.py auth` trên máy có trình duyệt (app đã ở **In production** nên refresh token không còn hạn 7 ngày), tạo lại `ONG_LIBRARY`, cập nhật `config/altare.env` trên sandbox và secret `GOOGLE_TOKEN` của GitHub Action.
   - Chưa cần làm ngay, nhưng nhớ: mỗi lần `auth` thêm một refresh token mới; Google giới hạn 100 token cho mỗi người dùng + client, token cũ nhất bị mất khi vượt.

2. **API sách (CRUD)**
   - `POST /api/books?name=<tên>`: nhận thân tệp (raw body; không cần thêm thư viện multipart). Ghi tạm vào `DATA/tmp/`, giới hạn 96 MB và đuôi tệp thuộc `reader._FORMATS`. Sau đó tải lên Drive bằng **resumable upload** (`/upload/drive/v3/files?uploadType=resumable`, từng khối 8 MB) với `parents: [MYBOOK_FOLDER]`. Xong thì xóa tệp tạm và trả `{id, name, mimeType, size}`.
   - `PATCH /api/books/{id}`: đổi tên tệp trong "Sách của tôi".
   - `DELETE /api/books/{id}`: xóa tệp trong "Sách của tôi" (và xóa cache, xóa khỏi tủ).
   - Chỉ cho ghi/xóa trong `MYBOOK_FOLDER`; tệp trong "Kho sách" vẫn chỉ đọc, muốn sửa thì sao chép trước.
   - Chống trùng: so tên + kích thước trong "Sách của tôi"; nếu trùng thì báo hoặc tự thêm ` (2)` (chờ ông chọn, xem mục Câu hỏi).
   - Sau khi tải lên: xóa cache thư mục (`catalog._cache.pop(...)`), xóa cache sách, thêm vào `shelf.json` để sách hiện ngay trong "Sách của tôi".
   - `copy_to_mine()`: bỏ việc nuốt lỗi 403. Nếu sao chép lỗi thì báo bằng tiếng Việt, không âm thầm lưu bản tham chiếu.

3. **Giao diện**
   - Nút **Tải sách lên** trong "Sách của tôi" (`static/books.js`), chọn nhiều tệp được.
   - Dùng `XMLHttpRequest` để có thanh tiến trình (`fetch` không báo tiến trình tải lên), hiện tên tệp, phần trăm, lỗi.
   - Nhận đuôi: EPUB, PDF, TXT, MD, HTML, DOCX, ODT, MOBI, FB2 (đúng danh sách trong `reader.py`).

### Kiểm tra

- Unit test (mock httpx): tải lên nhiều khối, 401 giữa chừng thì refresh và tải tiếp, tệp > 96 MB trả 413, trùng tên trả 409, xóa cache sau khi tải lên.
- Thử thật trên sandbox: tải một EPUB nhỏ, mở trang Drive của "Sách của tôi" thấy tệp, mở đọc trong app được, xóa trong app thì tệp mất trên Drive.
- Kiểm tra nút **Thêm** từ "Kho sách": bản sao xuất hiện trong "Sách của tôi" trên Drive.

### Rủi ro

- Token mới phải cấp lại quyền; nếu quên cập nhật `ONG_LIBRARY` thì app báo 503.
- Drive có thể báo mất kết nối giữa chừng khi tải tệp lớn; resumable upload cho tải tiếp, nhưng tệp tạm phải được dọn khi lỗi.

---

## 2. Token Google hết hạn?

### Hiện trạng

- `catalog._token()` đọc `access_token` trong `ONG_LIBRARY` trước, **bỏ qua** trường `expires_at` (đã có sẵn trong token). Vì vậy sau khoảng 1 giờ, request đầu tiên luôn bị 401 rồi mới refresh.
- Access token mới chỉ giữ trong RAM (`_access`), không ghi ra đĩa. Khởi động lại app là lại dùng token cũ trong env.
- Mọi lỗi refresh (mất mạng, `invalid_grant`, thiếu tệp) đều trả cùng một câu 503 "Cần kết nối lại tài khoản Google Drive." Người dùng không biết là chờ được hay phải đăng nhập lại.
- Refresh token hiện không còn hạn 7 ngày vì app đã **In production** (22/12/2026). Nó vẫn có thể bị thu hồi nếu đổi mật khẩu, bấm xóa quyền truy cập, hoặc vượt giới hạn 100 refresh token.
- GitHub Action dùng secret `GOOGLE_TOKEN` riêng, có thể lệch với token trên sandbox sau khi cấp lại.

### Phương án

1. **Refresh chủ động**: nếu `expires_at - 60 > time.time()` thì dùng luôn `access_token`; nếu không thì refresh trước khi gọi Drive. Vẫn giữ một lần thử lại khi gặp 401 (token bị thu hồi giữa chừng).
2. **Lưu token mới**: mỗi lần refresh, ghi atomic ra `DATA/google-token.json` (quyền 600); khi khởi động đọc tệp này trước, không có mới dùng `ONG_LIBRARY`. Như vậy access token và refresh token mới (nếu Google trả) được giữ qua lần chạy lại app.
3. **Tách lỗi**:
   - `invalid_grant` / thiếu refresh token → 401 "Phiên Google đã hết. Cần đăng nhập lại Google." và bật đèn đỏ trong Cài đặt.
   - Lỗi mạng, 5xx, 429 → 503 tạm thời, tự thử lại, không bắt đăng nhập lại.
   - Ghi log một dòng mỗi lần refresh (thời điểm, kết quả), **không bao giờ ghi token**.
4. **Theo dõi**: thêm `GET /api/google/status` trả `{ok, expiresIn, canWrite}` (không lộ token). Thêm dòng "Google Drive" vào mục Trạng thái dịch vụ (`#watchdog`) và cảnh báo trên trang sách khi token chết.
5. **Cấp lại nhanh**: thêm script nhỏ `tools/make-library-env.py` để tạo chuỗi `ONG_LIBRARY` từ `sources.json` + `token.json` (khỏi dán lệnh dài), và ghi 4 bước cấp lại vào `docs/altare.md`.
6. `api/sync.py` (đồng bộ appdata giữa máy) có cách refresh riêng trong cookie; khi sửa xong phần trên, kiểm tra lại thông báo 401 của nó để thống nhất câu chữ.

### Kiểm tra

- Unit test với đồng hồ giả: token còn hạn thì không gọi endpoint refresh; token hết hạn thì refresh đúng 1 lần; `invalid_grant` trả 401; lỗi mạng trả 503.
- Trên sandbox: đặt `access_token` rỗng/giả trong env, gọi `/api/playlists` và `/api/drive/list` vẫn trả 200 sau một lần refresh; kiểm tra `DATA/google-token.json` được tạo và giữ sau khi khởi động lại tmux.
- Kiểm tra `/api/google/status` và đèn watchdog.

### Rủi ro

- Ghi tệp token lên đĩa sandbox: bảo vệ bằng quyền 600 và không đưa vào git.
- Nếu refresh token thật sự bị thu hồi thì chỉ đăng nhập lại mới giải quyết được; app phải báo rõ thay vì lặp 503.

---

## 3. YouTube: fetch playlist và CRUD toàn bộ

### Hiện trạng

- **Đã có**: đọc danh sách (`GET /api/playlists`), đồng bộ lại từ YouTube (`POST /api/playlists/refresh`), xóa một video khỏi playlist (`DELETE /api/playlists/{id}/items/{videoId}`), đồng bộ nền 60 giây khi `ONG_YOUTUBE_WATCH=1` (`run-altare.sh` đặt mặc định 1), thông báo thay đổi qua SSE `/api/events`. Token có scope ghi `youtube`.
- **Chưa có**: tạo playlist, đổi tên/mô tả/quyền riêng tư, xóa playlist, thêm video, đổi thứ tự video, tìm video YouTube để thêm. Ảnh bìa (`cover`) và ẩn/hiện (`hidden`) chỉ lưu trong file local.
- **Lỗi quota lớn**: đồng bộ nền chạy mỗi 60 giây và đọc lại **toàn bộ** 18 playlist. Mỗi lượt `playlistItems.list` tốn 1 unit; 18 playlist × 1.440 lượt/ngày ≈ **26.000 unit/ngày**, trong khi quota mặc định là **10.000 unit/ngày** (reset 0:00 giờ Thái Bình Dương). Sau khoảng 9 giờ là hết quota. Lỗi 403 hiện bị `except: pass` trong `watch_youtube()` che mất, và các thao tác ghi (50 unit/lần) cũng bị chặn tới hết ngày.
- `sync()` chỉ đọc các playlist có trong `playlists.json`; playlist tạo tay trên YouTube không xuất hiện, playlist bị xóa trên YouTube làm `sync()` ném lỗi.
- **Hai nguồn dữ liệu**: `webapp/playlists.json` (không nằm git, server đọc/ghi) và `webapp/static/youtube.json` (nằm git). GitHub Action `refresh_youtube.yml` chạy mỗi 3 giờ, đọc `static/youtube.json`, ghi đè rồi push. CRUD trên server sẽ không tới bản Vercel/static, và Action có thể ghi đè mất phần static của server.
- Hiện `playlists.json` có 18 playlist / 136 video; `static/youtube.json` có 18 / 135 (lệch 1 video đã xóa).

### Phương án

1. **Chốt một nguồn dữ liệu**
   - Khuyến nghị: app Altare là nơi duy nhất sửa playlist; `playlists.json` nằm trong `ONG_DATA_DIR` (mặc định `webapp/`), `static/youtube.json` chỉ là bản sinh ra từ đó.
   - Tắt GitHub Action `refresh_youtube.yml` nếu không còn dùng bản Vercel tĩnh. Nếu vẫn cần Vercel, Action phải đọc đúng file nguồn công khai đã commit (không có `backup`), thay vì tự coi `static/youtube.json` là danh sách gốc. Không để hai nơi cùng ghi.
2. **API CRUD** (thêm vào `youtube_sync.py` và `main.py`)
   - `POST /api/playlists` `{name, description?, privacy?}` → `playlists.insert`, cập nhật file, trả về playlist mới.
   - `PATCH /api/playlists/{id}` `{name?, description?, privacy?}` → `playlists.update`.
   - `DELETE /api/playlists/{id}` → `playlists.delete`; thêm `?keep=1` nếu chỉ muốn bỏ khỏi app.
   - `POST /api/playlists/{id}/items` `{video}`: nhận link YouTube hoặc mã 11 ký tự; kiểm tra video tồn tại và cho nhúng (`videos.list`, 1 unit); `playlistItems.insert`; chặn trùng trong playlist; chặn playlist đầy 5.000 video.
   - `PATCH /api/playlists/{id}/items/{videoId}` `{position}` → `playlistItems.update` để đổi thứ tự.
   - `DELETE /api/playlists/{id}/items/{videoId}`: giữ, xóa thêm khỏi file và `_deleted` chống YouTube liệt kê lại vài giây.
   - Mọi lệnh ghi đi qua một khóa tuần tự; xử lý 401 refresh một lần; 403 quota trả **429** kèm thông báo "YouTube đã hết lượt hôm nay, thử lại sau 0:00 giờ PT", không thử lại liên tục.
3. **Sửa đồng bộ**
   - `watch_youtube`: đổi từ 60 giây sang 15–30 phút, hoặc chỉ đồng bộ khi người dùng mở tab/bấm làm mới. Một lượt 18 playlist = ~18–21 unit; mỗi giờ một lần ≈ 500 unit/ngày, còn dư cho ghi.
   - `sync()`: bắt 404 → đánh dấu/xóa playlist đã mất bên YouTube (hoặc giữ lại và báo), không làm hỏng cả lượt.
   - Khi 429/quota: dừng nền tới mốc reset (tính theo giờ PT), trả trạng thái cho UI.
   - Có tùy chọn `syncNew`: gọi `playlists.list mine=true` (1 unit/50 playlist) để nhận playlist tạo tay trên YouTube.
   - Thêm `GET /api/playlists/status` `{ok, quotaLikely, lastSync, syncing}` cho UI.
4. **Giao diện** (`static/app.js`, `static/index.html`)
   - Nút **Danh sách mới**, menu từng playlist (**Đổi tên**, **Xóa**), nút **Thêm video** (dán link), nút đổi thứ tự lên/xuống, nút **Xóa** video (đã có), ảnh bìa và ẩn/hiện giữ local.
   - Xóa playlist hoặc xóa video phải hỏi xác nhận; hiện lỗi rõ và tự tải lại danh sách sau khi thành công.
5. **Quota**: mỗi lệnh ghi là 50 unit → khoảng 200 lệnh ghi/ngày. Đủ cho sửa tay; muốn nhiều hơn phải xin tăng quota qua Google (cần audit).

### Kiểm tra

- Unit test (mock httpx): mỗi lệnh CRUD, 401 refresh đúng 1 lần, 403 quota → 429, 404 playlist, video sai mã/không nhúng, trùng video, đổi thứ tự.
- Thử thật: tạo một playlist `private` tên "Thử", thêm 1 video, đổi tên, đổi thứ tự, xóa video, xóa playlist; kiểm tra trên YouTube và trong app.
- Đo: ghi log số unit ước tính mỗi lượt sync; chạy 1 ngày trên sandbox xem không bị 403.

### Rủi ro

- Quota là giới hạn thật; sửa nhiều trong ngày sẽ chạm trần.
- Video riêng tư/bị chặn không thêm được — báo lý do cụ thể.
- Nếu vẫn giữ GitHub Action, nó có thể ghi đè `static/youtube.json`; phải chốt cách trước khi viết UI.

---

## 4. Engine cờ (Pikafish)

### Hiện trạng

- `POST /api/xiangqi/move` (`main.py`) **mở tiến trình Pikafish mới cho mỗi nước đi**: nạp lại chương trình và `pikafish.nnue` (49 MB) rồi mới `go movetime`. Trên sandbox 1,25 nhân, thời gian khởi động này cộng vào mọi nước đi.
- Mỗi lần tải trang, `splash.js` gọi thử `/api/xiangqi/move` (`movetime: 100`) → mở thêm một tiến trình Pikafish nữa.
- Không giới hạn request đồng thời: nhiều tab mở nhiều Pikafish cùng tranh 1,25 CPU.
- Frontend (`xiangqi.js`, `engineTurn`) chỉ dùng engine WASM khi `backendOk === false` (server chết hẳn). Nếu server trả 503/504/409 thì báo lỗi luôn, không tự chuyển sang WASM.
- WASM đã có sẵn trong `static/engine/` (JS 184 KB, wasm 508 KB, dữ liệu 4 MB) và chạy trong trình duyệt, không tốn CPU server.
- Ba mức: Dễ 300 ms, Vừa 900 ms, Khó 2000 ms. Máy cờ trên sandbox đã có `engine/pikafish` (Linux) và `pikafish.nnue`.

### Phương án

1. **Một tiến trình Pikafish thường trú** (module mới `engine_service.py` hoặc trong `main.py`)
   - Khởi động một lần, gửi `uci`, `setoption name Threads value 1`, `setoption name Hash value 32`, `isready`.
   - Một khóa cho mỗi lượt tìm kiếm: gửi `position fen ...`, `go movetime N`, chờ `bestmove`; timeout = movetime + 5 giây; nếu tiến trình chết thì tự khởi động lại.
   - Hủy sớm: kiểm tra kết nối client; nếu người dùng đổi thế/đi lại thì gửi `stop` để lượt cũ nhả CPU ngay.
   - Cache nước đi theo `(fen, movetime)` (LRU 64 mục) để lùi/tiến lại nước cũ không phải tính lại.
2. **Giảm việc thừa**
   - Thay lời gọi engine trong `splash.js` bằng `GET /api/xiangqi/ready` (kiểm tra tiến trình sống, không tìm kiếm), hoặc bỏ khỏi splash, chỉ kiểm tra khi mở bàn cờ.
   - Thêm giới hạn 1 lượt tìm kiếm đồng thời; request đến sau xếp hàng hoặc trả 429.
3. **Tự chuyển WASM khi server lỗi**
   - Trong `engineTurn`, nếu gọi server lỗi (mạng, 503, 504, 429) thì thử khởi tạo WASM và đi bằng WASM một lần; nếu vẫn lỗi mới báo. Hiện thông báo cho biết đang dùng máy chủ hay máy trong trình duyệt.
4. **Độ khó**
   - Giữ 3 mức, hiệu chỉnh lại movetime sau khi đo thực tế trên sandbox (ví dụ Dễ 150–200 ms, Vừa 600–800 ms, Khó 1500–2000 ms). Kiểm tra `uci` trên server xem có tùy chọn giảm lực chơi (Skill Level) không trước khi dùng.

### Kiểm tra

- Unit test với tiến trình giả (bơm/rút UCI): nước bình thường, timeout, tiến trình chết rồi tự lên lại, hai request đồng thời chỉ chạy một lượt tìm.
- Đo trước/sau bằng script gọi 10 FEN cho mỗi mức: thời gian p50/p95 mỗi nước; mục tiêu giảm ít nhất 0,5–1 giây ở mức Vừa và Khó.
- Trên sandbox: chơi 10 nước liên tiếp, xem RAM tiến trình ổn định; tắt engine server giữa ván và xem WASM tiếp quản.

### Rủi ro

- Tiến trình thường trú chiếm RAM thêm (Hash 32 MB + NNUE); sandbox chỉ có 4 GB, nhưng mô hình TTS đang dùng nhiều nhất — cần đo lại sau khi bật.
- Nếu Pikafish treo, phải có timeout và khởi động lại, không để khóa hàng đợi mãi.

---

## 5. Tối ưu engine đọc sách (TTS)

### Hiện trạng

- VieNeu-TTS int8, 48 kHz, chạy 1 worker trên sandbox 1,25 nhân. Trình duyệt chia câu (`tts.js split`, câu tối đa 240 ký tự) rồi gửi **từng câu** lên `/api/tts/speak`.
- `playServer` chỉ xin câu kế **sau khi câu hiện tại phát xong** (`await` nguồn cuối → `index++` → gọi lại). Vì vậy mỗi câu có một khoảng chờ khoảng 0,8 giây (tải + chờ token đầu tiên): nghe bị ngắt quãng.
- Server còn tự thêm khoảng nghỉ giữa câu: `V3_GAP_SILENCE`: câu 1,0 giây, đoạn 2,0 giây, ngắt nhỏ 0,75 giây. Cộng với khoảng chờ của trình duyệt, khoảng hở giữa các câu khá dài.
- Chưa có cache: câu chào, câu lặp, đọc lại/đổi tốc độ đều phải tổng hợp lại. `main.py` tạo `httpx.AsyncClient` mới cho mỗi request.
- Khi đọc, trình duyệt tải cả chương (`/speech`), rồi `mapChapter` tải lại từng trang để bôi vàng — thêm request trước khi đọc câu đầu. Sang chương phải chờ tải chương mới + câu chào.
- Đã đo trước đây: câu 3,12 giây tiếng tổng hợp trong 2,87 giây (int8, sandbox); HTTPS trả âm thanh đầu sau ~2,4–3,0 giây.

### Phương án

1. **Prefetch câu kế trong `tts.js`** (việc chính, giảm khoảng hở)
   - Khi bắt đầu phát câu `i`, mở ngay request cho câu `i + 1` (và `i + 2` nếu còn chỗ) bằng `fetch` + `AbortController`; nhận PCM, đưa vào hàng đợi 2 chỗ.
   - Khi câu `i` phát xong, câu `i + 1` đã có sẵn để phát ngay. Hủy mọi prefetch khi dừng, đổi giọng, đổi tốc độ, chuyển chương; không để request mồ côi.
   - Server vẫn 1 worker: prefetch câu sau nằm chờ sau câu hiện tại, tổng hợp trong lúc câu hiện tại đang phát.
   - Chỉ prefetch khi dùng giọng máy chủ; giọng trình duyệt không cần.
2. **Cache câu phía server** (`tts_service.py`)
   - LRU theo khóa `sha1(voice + "\n" + text)`, giới hạn khoảng 32 MB PCM (~5 phút tiếng), lưu câu đã tổng hợp xong. Câu chào, câu lặp, câu vừa đọc lại gần như tức thì.
   - Cần cẩn thận khi client ngắt giữa câu: chỉ lưu khi câu đã tổng hợp đủ, hoặc lưu phần đã có kèm cờ; đơn giản nhất là chỉ lưu câu hoàn chỉnh.
3. **Giảm chi phí mỗi request**
   - `main.py` `tts_speak` dùng chung một `httpx.AsyncClient` (keep-alive) thay vì tạo mới mỗi câu.
   - Hàng đợi TTS giới hạn ngắn (1 câu đang làm + 1 câu chờ); job bị client hủy thì bỏ ngay (đã có `job.cancelled`).
4. **Tùy chọn, làm sau khi đo**
   - Giảm `V3_GAP_SILENCE` (ví dụ câu 0,5 giây, đoạn 1,0 giây, nhỏ 0,35 giây) để sách đọc liền hơn; nghe thử rồi chọn.
   - Gộp 2–3 câu ngắn (≤ 180 ký tự) thành một request để giảm số lần gọi; giữ bảng ánh xạ để bôi vàng vẫn đúng. Chỉ làm nếu đo thấy tiết kiệm rõ.
   - Tải trước chương kế khi còn khoảng 3 câu cuối chương, và tải trước câu chào để chuyển chương không hở.
   - Cân nhắc bỏ tải lại từng trang trong `mapChapter`: đọc kèm vị trí câu với trang, hoặc tải song song; đo thời gian từ lúc bấm Nghe tới tiếng đầu tiên.

### Kiểm tra

- Test JS (`node --test` hoặc trang thử): prefetch đúng thứ tự, dừng giữa chừng không phát câu cũ, đổi giọng không lẫn tiếng, đổi tốc độ vẫn đúng câu.
- Test server: cache trả lại đúng byte, cùng text khác giọng không trúng cache, giới hạn bộ nhớ.
- Đo trên trình duyệt thật qua HTTPS (không chỉ localhost), mạng điện thoại: khoảng hở trung bình giữa các câu trước/sau; mục tiêu **< 0,2 giây** (hiện ~0,8 giây), câu chào lặp lại **< 0,3 giây**, thời gian tới tiếng đầu không tăng.
- Kiểm tra nhiệt/tải CPU sandbox: không chậm hơn khi prefetch 2 câu (vì 1,25 nhân).

### Rủi ro

- Prefetch quá nhiều làm hàng đợi server dài, câu hiện tại bị chậm; giới hạn 1–2 câu phía trước.
- Cache tốn RAM (32 MB); sandbox 4 GB, chấp nhận được nhưng phải có giới hạn cứng.
- iOS/Safari: âm thanh chỉ mở sau thao tác chạm; prefetch chỉ nên bắt đầu sau khi `AudioContext` đã chạy.

---

## Câu hỏi cần ông chốt trước khi viết mã

1. **Vercel/GitHub Action**: còn dùng bản web tĩnh trên Vercel không? Nếu không, tắt Action `refresh_youtube.yml` để app Altare là nơi duy nhất quản lý playlist. Nếu còn, cần thống nhất một file nguồn công khai.
2. **Tải sách trùng tên**: báo lỗi bắt đổi tên, hay tự thêm ` (2)`?
3. **Nghỉ giữa câu TTS**: giữ 1,0 giây như hiện tại, hay giảm xuống 0,5 giây cho liền mạch hơn?
4. **Xóa playlist YouTube**: xóa hẳn trên YouTube, hay chỉ ẩn/bỏ khỏi app?

## Thứ tự thực hiện đề xuất

1. Đổi scope Google (Drive đọc+ghi) → cập nhật `ONG_LIBRARY` + secret → làm việc 2 (token) và việc 1 (tải sách lên Drive, sao chép, xóa).
2. Việc 5 (TTS prefetch + cache câu) — ít rủi ro, hiệu quả nghe rõ.
3. Việc 3 (YouTube CRUD + quota) sau khi chốt nguồn dữ liệu.
4. Việc 4 (engine cờ thường trú + fallback WASM).

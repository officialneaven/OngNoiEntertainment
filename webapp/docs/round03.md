# Round 03 — Hub cá nhân, bóng đá, đồng bộ real-time

Ngày 16/12/2026. Đọc instruction tại `E:\WorkHold\.instruction` (AGENTS.md, README.md, CLAUDE.md) và triển khai theo yêu cầu "Biến Góc Của Ông thành Hubs của riêng ông". Chế độ yolo: tự quyết và tự kiểm chứng.

## Đã làm

1. **Trang Khám phá (hub)**: tab đầu tiên, làm mới mặc định. Gồm lời chào + ngày, hàng "Tiếp tục xem", lối tắt (YouTube, Facebook, Zalo, Gmail, GitHub, VTV Go, Wikipedia, Google), thẻ thời tiết + AQI Nha Trang (Open-Meteo), tin mới VnExpress / Thanh Niên / Dân Trí (máy chủ đọc RSS, dự phòng rss2json khi chạy tĩnh), tỷ giá USD/VND (open.er-api.com), mỗi ngày một từ (dictionaryapi.dev), thẻ Manchester United.
2. **Trang Bóng đá**: kết quả gần đây, lịch sắp tới, bảng xếp hạng Ngoại hạng Anh (làm nổi Manchester United), bấm trận đấu mở hộp thoại thống kê + đội hình hai đội. Dữ liệu ESPN công khai — cùng nguồn thư viện EasySoccerData dùng (Sofascore bị chặn 403 khi gọi trực tiếp).
3. **Xoá video khỏi danh sách phát**: nút thùng rác cạnh từng bài trong "Trong danh sách"; gọi `DELETE /api/playlists/{playlist_id}/items/{video_id}` → YouTube `playlistItems.delete`, rồi ghi lại `playlists.json` và `static/youtube.json`. Ẩn ở bản tĩnh.
4. **Đồng bộ real-time**: `youtube_sync.py` đọc lại mọi playlist (dùng `refresh_playlists.tracks`), `main.py` có `POST /api/playlists/refresh`, `GET /api/events` (Server-Sent Events). Khi `ONG_YOUTUBE_WATCH=1` (run.bat, lan.py, router.py) luồng nền đọc lại mỗi 60 giây và đẩy sự kiện `playlists`; trình duyệt nhận và tự tải lại danh sách. Trạng thái xem dở/đọc dở/bàn cờ vẫn đồng bộ qua Google Drive appdata (`api/sync.py`, `sync.js`).
5. **Giao diện thống nhất**: thêm token `--pad-bar`, `--pad-head`, `--pad-surface`, `--pad-item`, `--gap-surface`, `--hub-tile` trong `tokens.json`; áp dụng cho thanh đầu trang, tiêu đề sidebar, thân sidebar, mục danh sách, hộp thoại, thẻ mới. Mọi giá trị đều qua `var()`; `npm run check` không báo drift.
6. **Tham chiếu prj-tv-samsung**: thời tiết + AQI, tin tức nhiều báo, tỷ giá, từ tiếng Anh mỗi ngày (nguồn Open-Meteo, RSS, open.er-api, dictionaryapi.dev).
7. **Dev router + production**: `router.py` mở uvicorn cổng 8010 kèm `cloudflared tunnel --url` để xem trên điện thoại 5G; middleware cho phép host của đường hầm khi `ONG_TRUST_TUNNEL=1`, vẫn bắt buộc Basic Auth mật khẩu in ở cửa sổ. Production: https://webappongnoi.vercel.app/ (Vercel tự dựng bằng `node build-vercel.mjs`).

## Kiểm chứng

- `python -m unittest discover -v`: 33 tests OK.
- `node build.mjs && node build.mjs --check`: OK.
- `py_compile`: main.py, hub.py, youtube_sync.py, events.py, router.py OK; `node --check`: app.js, hub.js, football.js OK.
- Chạy uvicorn cổng 8011: `/`, `/api/playlists`, `/api/hub/news` (24 tin), `/api/events` (text/event-stream) trả 200; DELETE mã sai trả 400.
- Chromium (Playwright): hub hiện 8 lối tắt, 16 tin, thời tiết 29° + AQI 49, tỷ giá 26.037 VND, từ "bridge", bóng đá "2 – 1 / tại Arsenal 20-12"; tab Bóng đá có 10 kết quả, lịch Arsenal 20/12, bảng 20 đội làm nổi Man Utd hạng 19; hộp thoại trận có thống kê, 2 đội hình, 40 cầu thủ; tab Xem video có 6 dòng và 6 nút xoá.

## Chưa kiểm

- Xoá video thật trên YouTube (cần quyền ghi của token; mới kiểm mã lỗi 400).
- Vòng lặp watcher gọi YouTube thật (tránh tốn quota khi kiểm).
- browseros-neo MCP không kết nối được (cổng 9010); dùng Playwright dự phòng.

# Giọng đọc VieNeu-TTS (máy chủ)

App có hai nguồn giọng đọc trong ô **Giọng** của thanh Nghe:

- **Giọng VieNeu (máy chủ)**: 8 giọng nam miền Bắc trầm, phong cách kể chuyện/đọc truyện của VieNeu-TTS v3 Turbo (`Đức Trí`, `Thiện Minh`, `Thiền Tâm Đức`, `Thanh Bình`, `Hải Đăng`, `Phạm Tuyên`, `Xuân Vĩnh`, `Quốc Tuấn`), 48 kHz, chạy tại máy bằng CPU (ONNX, không cần PyTorch). Các giọng nữ, tin tức, miền Nam và miền Trung bị ẩn trong `KEEP_VOICES` ở `tts_service.py`.
- **Giọng trình duyệt**: Web Speech API, chỉ hiện khi dịch vụ VieNeu chưa bật.

## Cài đặt (một lần)

Cần Python 3.11 và `uv` (hoặc `pip`). Ở thư mục gốc repo:

```powershell
uv venv --python 3.11 .venv-tts
uv pip install --python .venv-tts/Scripts/python.exe vieneu==3.8.8 "tokenizers<1"
```

Lần chạy đầu tiên, VieNeu tự tải mô hình (~390 MB) về `%USERPROFILE%\.cache\huggingface`.

## Chạy

Nhấp đúp `webapp\run-tts.bat` (hoặc):

```powershell
.venv-tts\Scripts\python.exe -m uvicorn tts_service:app --host 127.0.0.1 --port 8013
```

Đợi khoảng 10 giây cho mô hình nạp xong. Sau đó chạy app như bình thường (`run.bat` hoặc `python -m uvicorn main:app --host 127.0.0.1 --port 8000`). Mở sách, bấm **Nghe**: ô **Giọng** sẽ có nhóm "Giọng VieNeu (máy chủ)".

Dịch vụ tắt thì app tự quay về giọng trình duyệt; không cần sửa gì.

## Cấu hình

- `ONG_TTS_URL`: địa chỉ dịch vụ (mặc định `http://127.0.0.1:8013`).
- `VIENEU_VOICE`: giọng mặc định (mặc định `Đức Trí`, nam, Nam, phong cách đọc truyện).
- `VIENEU_PRECISION`: `fp32` (mặc định, chất lượng cao nhất) hoặc `int8` (nhanh hơn khoảng 1,6 lần, cần CPU có VNNI).

Trên bản Vercel (máy chủ không có dịch vụ này) chỉ có giọng trình duyệt.

## Tốc độ trên máy này

Ryzen 7 8745H, CPU fp32: nạp mô hình 8 giây; câu 170 ký tự cho 8,3 giây âm thanh, tạo xong trong 4,3 giây; tiếng đầu tiên sau 0,28 giây. Mỗi câu được phát ngay khi âm thanh tới, nên gần như không bị khựng giữa câu.

## Thẻ cảm xúc

VieNeu hiểu các thẻ `[cười]`, `[thở dài]`, `[hắng giọng]` đặt trong chữ. App chưa tự thêm thẻ này; chỉ đọc đúng chữ trong sách.

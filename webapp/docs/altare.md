# Chạy trên Altare (một máy, miễn phí)

Altare cho một **sandbox Linux** miễn phí (4 GB RAM, 125% CPU, 15 GB đĩa, 1 cổng mở ra ngoài). Không có systemd hay Docker, nên `run-altare.sh` chạy chung app (cổng `APP_PORT`) và dịch vụ giọng đọc VieNeu (cổng nội bộ `8013`).

Toàn bộ cấu hình nằm trong một tệp duy nhất: `webapp/config/altare.env`. Tệp này không nằm trong git, nên khi chép mã nguồn bằng `tar` là mang theo luôn.

## 1. Tạo sandbox

1. Vào `console.altare.gg`, tạo tài khoản (cần xác minh điện thoại và Discord).
2. **New app → Software → Sandboxes → Ubuntu 24.04**, chọn region Singapore, chọn SSH key hoặc mật khẩu.
3. Trong sandbox, mở **Network**, thêm một cổng (ví dụ `25571`), thêm tên HTTPS cho cổng đó. Ghi lại cổng SSH và cổng vừa thêm.
4. Tắt **Settings → General → Pause when idle** nếu đang bật.

## 2. Đưa mã nguồn lên

Từ máy này (Git Bash), ở thư mục gốc repo:

```sh
tar --exclude=webapp/node_modules --exclude=webapp/.pytest_cache --exclude=webapp/__pycache__ \
    --exclude=webapp/logs --exclude=webapp/docs/evidence -czf ong-webapp.tgz webapp
scp -P <cổng-SSH> ong-webapp.tgz root@<tên>.go.altare.global:/root/
```

Trên sandbox:

```sh
mkdir -p /root/OngNoiEntertainment
tar -xzf /root/ong-webapp.tgz -C /root/OngNoiEntertainment
```

Gói `tar` có `webapp/config/altare.env` và `webapp/models` (582 MB).

Cách khác: `git clone` repo rồi `git lfs pull` để lấy `webapp/models`. Khi đó phải chép thêm `webapp/playlists.json` và `webapp/config/altare.env` từ máy này (hai tệp không nằm trong git). Thư mục `engine` chỉ có bản Windows; tính năng cờ vua cần bản Linux của Pikafish.

## 3. Cài Python và thư viện

Trên sandbox (Ubuntu 24.04):

```sh
apt-get update && apt-get install -y curl ca-certificates git tmux
curl -LsSf https://astral.sh/uv/install.sh | sh
export PATH="$HOME/.local/bin:$PATH"
cd /root/OngNoiEntertainment
uv venv --python 3.11 .venv-tts
uv pip install --python .venv-tts/bin/python -r webapp/requirements.txt -r webapp/requirements-tts.txt
```

`run-altare.sh` tự tìm `.venv-tts/bin/python` nên chỉ cần một môi trường cho cả hai tiến trình. Có thể đặt `PYTHON`/`TTS_PYTHON` riêng nếu muốn.

Máy cờ tướng trên Linux cần tệp `webapp/engine/pikafish` (bản Windows `pikafish.exe` không chạy được). Tải bản Linux từ GitHub Pikafish (cùng bản trong `Dockerfile`), giải nén và đặt cạnh `pikafish.nnue`:

```sh
apt-get install -y p7zip-full curl
cd /tmp && mkdir -p pk && cd pk
curl -L -o pikafish.7z https://github.com/official-pikafish/Pikafish/releases/download/Pikafish-2026-09-06/Pikafish.2026-09-06.7z
7z x pikafish.7z Pikafish-Linux-x86-64-universal pikafish.nnue
cp Pikafish-Linux-x86-64-universal /root/OngNoiEntertainment/webapp/engine/pikafish
chmod +x /root/OngNoiEntertainment/webapp/engine/pikafish
```

### Mô hình giọng đọc int8 (nhanh hơn trên CPU yếu)

Thư mục `models/vieneu/onnx_int8` (~165 MB) là bản int8 của mô hình giọng đọc. Đặt `VIENEU_PRECISION=int8` trong `config/altare.env` để dùng nó (nhanh hơn fp32 khoảng 20-25% trên sandbox). CPU cần AVX512-VNNI để tiếng không bị méo. Tải trên sandbox:

```sh
cd /root/OngNoiEntertainment/webapp/models/vieneu
mkdir -p onnx_int8 && cd onnx_int8
for f in config.json tokenizer.json vieneu_acoustic_cached.onnx vieneu_backbone_shared.data vieneu_decode_step.onnx vieneu_prefill.onnx vieneu_v3_heads.npz; do
  curl -fL -o "$f" "https://huggingface.co/pnnbao-ump/VieNeu-TTS-v3-Turbo/resolve/main/onnx_int8/$f"
done
```

Thiếu tệp trong `onnx_int8` thì dịch vụ tự quay về `onnx_update` (fp32).

`run-altare.sh` ép `OPENBLAS_NUM_THREADS=1` (và `OMP_NUM_THREADS`, `MKL_NUM_THREADS`). Lý do: OpenBLAS trong numpy mở tối đa 64 luồng theo số nhân nhìn thấy của máy chủ (32), tranh nhau trong hạn mức 1,25 nhân của sandbox, làm mỗi phép nhân nhỏ chậm ~17 lần và giọng đọc gần như đứng yên.

## 4. Cấu hình: `webapp/config/altare.env`

Tệp này đã có sẵn trên máy này và được chép kèm ở bước 2. Nội dung:

- `APP_PORT`: cổng đã thêm ở mục Network.
- `ONG_LIBRARY`: chuỗi base64 gồm `sources.json` và `token.json` gộp lại. Token cần quyền `youtube` và `https://www.googleapis.com/auth/drive` (đọc + ghi) để tải sách lên thư mục "Sách của tôi" và sao chép/xóa sách. App tự làm mới token trước khi hết hạn; token mới được lưu vào `webapp/google-token.json` (không nằm trong git, quyền 600) và được dùng trước `ONG_LIBRARY` khi khởi động lại. Nếu Google từ chối làm mới, app báo "Phiên Google đã hết. Cần đăng nhập lại Google Drive." thay vì lỗi chung chung.
- `ONG_TRUST_ALTARE=1`: cho phép tên miền `*.go.altare.global`.
- `VIENEU_VOICE`, `VIENEU_PRECISION=int8`: xem phần mô hình giọng đọc ở mục 3.

Không có đăng nhập: mở địa chỉ là vào thẳng.

Nếu chưa có tệp (ví dụ dùng `git clone`):

```sh
cd /root/OngNoiEntertainment/webapp
mkdir -p config
cp config/altare.env.example config/altare.env
chmod 600 config/altare.env
nano config/altare.env
```

Rồi tạo `ONG_LIBRARY` trên máy này, ở thư mục gốc repo:

```sh
python -c "import base64,json; print(base64.b64encode(json.dumps({**json.load(open('webapp/sources.json', encoding='utf-8-sig')), **json.load(open('token.json', encoding='utf-8-sig'))}).encode()).decode())"
```

Dán kết quả vào `ONG_LIBRARY=...` trong `config/altare.env`.

Cách khác không dùng `ONG_LIBRARY`: chép `token.json` lên `/root/OngNoiEntertainment/token.json` và để `webapp/sources.json` cạnh mã nguồn, rồi để trống `ONG_LIBRARY`.

### Cấp lại quyền Google (khi đổi quyền hoặc token bị thu hồi)

1. Trên máy này, chạy `python yt_playlist.py auth`, chọn tài khoản và bấm **Cho phép** (scope hiện tại: YouTube + toàn bộ Drive đọc/ghi).
2. Tạo lại chuỗi `ONG_LIBRARY` bằng lệnh Python ở trên và cập nhật dòng `ONG_LIBRARY=` trong `webapp/config/altare.env` (giữ kiểu xuống dòng LF).
3. Chép `config/altare.env` lên sandbox, xóa `webapp/google-token.json` cũ nếu có, rồi khởi động lại tmux `ong`.
4. Cập nhật secret `GOOGLE_TOKEN` trên GitHub bằng nội dung `token.json` mới (cho GitHub Action refresh playlist).
5. Mở Cài đặt → Trạng thái dịch vụ: dòng **Google Drive** phải xanh; `GET /api/google/status` trả `{"ok": true, "canWrite": true}`.

## 5. Chạy

```sh
cd /root/OngNoiEntertainment/webapp
APP_PORT=26825 sh run-altare.sh
```

Hoặc chạy nền trong tmux (cách đang dùng trên sandbox `goc-cua-ong`):

```sh
tmux new-session -d -s ong "cd /root/OngNoiEntertainment/webapp && APP_PORT=26825 sh run-altare.sh > logs/run.log 2>&1"
```

`APP_PORT=...` ghi đè cổng trong tệp mà không cần sửa tệp; bỏ phần đó nếu cổng đã đúng. Script nạp mô hình giọng đọc trước, đợi đến khi sẵn sàng, rồi mở app. Log ở `webapp/logs/app.log`, `logs/tts.log` và `logs/run.log`. Thoát tmux: `Ctrl+B` rồi `D`. Quay lại: `tmux attach -t ong`. Dừng: `Ctrl+C` trong tmux.

Địa chỉ web thật: `https://goc-cua-ong-web.go.altare.global` (Network → Domains, kiểu HTTPS, trỏ vào cổng 26825). Sau khi thêm allocation mới, phải khởi động lại sandbox (Power → Restart) để Altare mở cổng, rồi chạy lại lệnh tmux trên vì sandbox không tự chạy lại app.

Sandbox không tự chạy lại app sau khi khởi động lại máy. Mở tmux và chạy lại lệnh trên. Nếu dịch vụ giọng đọc lỗi, app vẫn chạy với giọng trình duyệt.

## family_only cho tên miền Altare

Trong `main.py`:

- `ALTARE_HOST` khớp tên miền dạng `*.go.altare.global` (app, sandbox và tên HTTPS của cổng đều nằm dưới tên này).
- Proxy HTTPS của Altare gửi `Host` là địa chỉ node kèm cổng (vd `sg-sgp11.altare.global:26825`) và đặt tên miền công khai trong `X-Forwarded-Host` (vd `goc-cua-ong-web.go.altare.global`). App chấp nhận tên trong `X-Forwarded-Host` khi nó khớp `ALTARE_HOST`.
- Tên miền Altare chỉ được chấp nhận khi **`ONG_TRUST_ALTARE=1`**. Nếu thiếu, app trả 403.
- Không có đăng nhập (không dùng tài khoản hay mật khẩu). Tên miền giả như `altare.global.evil.com` bị chặn.
- Với POST, `Origin` phải là `https://<tên miền Altare>` (proxy Altare kết thúc HTTPS) hoặc địa chỉ gốc của app.

`run-altare.sh` đặt sẵn `ONG_TRUST_ALTARE=1`. Khi chạy tay, cần `export ONG_TRUST_ALTARE=1` và cần `--proxy-headers --forwarded-allow-ips='*'` cho uvicorn.

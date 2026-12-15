FROM python:3.12-slim

WORKDIR /app

RUN apt-get update \
 && apt-get install -y --no-install-recommends p7zip-full curl ca-certificates \
 && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Tải Pikafish (bản Linux) vào engine/
RUN curl -L -o /tmp/pikafish.7z \
      https://github.com/official-pikafish/Pikafish/releases/download/Pikafish-2026-09-06/Pikafish.2026-09-06.7z \
 && 7z x /tmp/pikafish.7z -o/tmp/pikafish Pikafish-Linux-x86-64-universal pikafish.nnue \
 && mkdir -p /app/engine \
 && cp /tmp/pikafish/Pikafish-Linux-x86-64-universal /app/engine/pikafish \
 && chmod +x /app/engine/pikafish \
 && cp /tmp/pikafish/pikafish.nnue /app/engine/pikafish.nnue \
 && rm -rf /tmp/pikafish /tmp/pikafish.7z

COPY . .

ENV ONG_DATA_DIR=/data
RUN mkdir -p /data
VOLUME ["/data"]

EXPOSE 8000

# Đặt ONG_LAN_PASSWORD khi chạy công khai (vd. -e ONG_LAN_PASSWORD=matkhau)
CMD ["python", "-m", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]

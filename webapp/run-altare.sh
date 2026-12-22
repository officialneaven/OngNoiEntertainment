#!/bin/sh
# Chạy chung app Góc của Ông (APP_PORT) và dịch vụ giọng đọc VieNeu (TTS_PORT)
# trên một server Altare (sandbox Linux). Xem docs/altare.md.
#
# Trên sandbox:
#   cd /root/OngNoiEntertainment/webapp
#   sh run-altare.sh
# Toàn bộ cấu hình nằm trong một tệp: webapp/config/altare.env (không nằm trong git).
set -eu

DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
ROOT=$(dirname "$DIR")
cd "$DIR"

# Cho phép ghi đè cổng từ dòng lệnh: APP_PORT=25571 sh run-altare.sh
CLI_APP_PORT=${APP_PORT:-}

CONFIG="$DIR/config/altare.env"
if [ -f "$CONFIG" ]; then
  set -a
  . "$CONFIG"
  set +a
fi

APP_PORT=${CLI_APP_PORT:-${APP_PORT:-8000}}
APP_HOST=${APP_HOST:-0.0.0.0}
TTS_PORT=${TTS_PORT:-8013}
LOG_DIR=${ONG_LOG_DIR:-$DIR/logs}
TTS_WAIT=${TTS_WAIT:-180}

if [ -z "${PYTHON:-}" ]; then
  if [ -x "$DIR/.venv/bin/python" ]; then
    PYTHON="$DIR/.venv/bin/python"
  elif [ -x "$ROOT/.venv-tts/bin/python" ]; then
    PYTHON="$ROOT/.venv-tts/bin/python"
  else
    PYTHON=python3
  fi
fi
if [ -z "${TTS_PYTHON:-}" ]; then
  if [ -x "$ROOT/.venv-tts/bin/python" ]; then
    TTS_PYTHON="$ROOT/.venv-tts/bin/python"
  else
    TTS_PYTHON="$PYTHON"
  fi
fi

export ONG_TRUST_ALTARE=${ONG_TRUST_ALTARE:-1}
export ONG_TTS_URL=${ONG_TTS_URL:-http://127.0.0.1:$TTS_PORT}
export ONG_YOUTUBE_WATCH=${ONG_YOUTUBE_WATCH:-1}
# numpy dùng OpenBLAS: mặc định nó mở tối đa 64 luồng theo số nhân nhìn thấy của máy
# chủ. Trong sandbox chỉ có 1,25 nhân (cgroup), các luồng tranh nhau làm mỗi phép
# nhân nhỏ chậm gấp ~17 lần. Ép 1 luồng cho BLAS.
export OPENBLAS_NUM_THREADS=${OPENBLAS_NUM_THREADS:-1}
export OMP_NUM_THREADS=${OMP_NUM_THREADS:-1}
export MKL_NUM_THREADS=${MKL_NUM_THREADS:-1}

mkdir -p "$LOG_DIR"

TTS_PID=
APP_PID=
stop() {
  if [ -n "$APP_PID" ]; then kill "$APP_PID" 2>/dev/null || true; fi
  if [ -n "$TTS_PID" ]; then kill "$TTS_PID" 2>/dev/null || true; fi
  wait 2>/dev/null || true
}
trap 'stop; exit 130' INT TERM

echo "Dịch vụ giọng đọc: 127.0.0.1:$TTS_PORT (log $LOG_DIR/tts.log)"
"$TTS_PYTHON" -m uvicorn tts_service:app --host 127.0.0.1 --port "$TTS_PORT" >>"$LOG_DIR/tts.log" 2>&1 &
TTS_PID=$!

printf 'Đang nạp mô hình giọng đọc'
waited=0
ready=0
while [ "$waited" -lt "$TTS_WAIT" ]; do
  if ! kill -0 "$TTS_PID" 2>/dev/null; then
    echo
    echo "Dịch vụ giọng đọc dừng ngay khi khởi động. Xem $LOG_DIR/tts.log." >&2
    TTS_PID=
    break
  fi
  if "$PYTHON" - "$TTS_PORT" <<'PY'
import sys, urllib.error, urllib.request
try:
    urllib.request.urlopen("http://127.0.0.1:%s/voices" % sys.argv[1], timeout=60).read()
except urllib.error.HTTPError:
    raise SystemExit(2)
except Exception:
    raise SystemExit(1)
PY
  then
    ready=1
    break
  else
    status=$?
  fi
  if [ "$status" = 2 ]; then
    echo
    echo "Dịch vụ giọng đọc báo lỗi khi nạp mô hình. Xem $LOG_DIR/tts.log." >&2
    break
  fi
  printf '.'
  sleep 2
  waited=$((waited + 2))
done
echo
if [ "$ready" = 1 ]; then
  echo "Giọng đọc đã sẵn sàng."
elif [ -n "$TTS_PID" ]; then
  echo "Giọng đọc chưa sẵn sàng sau ${TTS_WAIT}s. App vẫn chạy với giọng trình duyệt. Xem $LOG_DIR/tts.log." >&2
fi

echo "App: $APP_HOST:$APP_PORT (log $LOG_DIR/app.log)"
# --proxy-headers: sau proxy Altare, base_url phải là https để kiểm tra Origin đúng.
"$PYTHON" -m uvicorn main:app --host "$APP_HOST" --port "$APP_PORT" \
  --proxy-headers --forwarded-allow-ips='*' >>"$LOG_DIR/app.log" 2>&1 &
APP_PID=$!

while kill -0 "$APP_PID" 2>/dev/null; do
  if [ -n "$TTS_PID" ] && ! kill -0 "$TTS_PID" 2>/dev/null; then
    echo "Dịch vụ giọng đọc đã dừng. App tiếp tục với giọng trình duyệt. Xem $LOG_DIR/tts.log." >&2
    TTS_PID=
  fi
  sleep 3
done

code=0
wait "$APP_PID" || code=$?
APP_PID=
stop
echo "App đã dừng (mã $code). Xem $LOG_DIR/app.log."
exit "$code"

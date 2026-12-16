"""Dev router: local server + public Cloudflare quick tunnel for viewing on a phone over 5G."""
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
PORT = int(os.getenv("ONG_ROUTER_PORT", "8010"))


def main():
    env = os.environ.copy()
    password = os.getenv("ONG_LAN_PASSWORD") or secrets.token_urlsafe(12)
    env["ONG_LAN_PASSWORD"] = password
    # Only Cloudflare quick-tunnel hosts with Cloudflare headers and this password pass.
    env["ONG_TRUST_TUNNEL"] = "1"
    env["ONG_YOUTUBE_WATCH"] = os.getenv("ONG_YOUTUBE_WATCH", "1")
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(PORT)],
        cwd=str(BASE_DIR),
        env=env,
    )
    tunnel = None
    cloudflared = shutil.which("cloudflared")
    print("May chu dev: http://127.0.0.1:%d" % PORT)
    print("Tai khoan: ong | Mat khau: %s" % password)
    if cloudflared:
        tunnel = subprocess.Popen(
            [cloudflared, "tunnel", "--url", "http://127.0.0.1:%d" % PORT, "--no-autoupdate"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            errors="replace",
            bufsize=1,
        )

        def read_tunnel():
            shown = False
            for line in tunnel.stderr:
                match = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com", line)
                if match and not shown:
                    shown = True
                    print("\nMo tren dien thoai 5G: %s" % match.group(0))
                    print("Dang nhap: ong / %s\n" % password, flush=True)

        threading.Thread(target=read_tunnel, daemon=True).start()
    else:
        print("Khong tim thay cloudflared trong PATH. Chi xem duoc tren may nay.")
    print("Nhan Ctrl+C de dung.")
    try:
        server.wait()
    except KeyboardInterrupt:
        pass
    finally:
        for process in (tunnel, server):
            if process and process.poll() is None:
                process.terminate()


if __name__ == "__main__":
    main()

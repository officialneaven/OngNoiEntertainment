"""One-time local setup for syncing the family's devices. Run outside Vercel."""
import base64
import hashlib
import hmac
import json
import secrets
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
from cryptography.fernet import Fernet

ROOT = Path(__file__).resolve().parent.parent
SCOPE = "https://www.googleapis.com/auth/drive.appdata"
SITE = "https://webappongnoi.vercel.app/"


def cipher(config):
    key = hmac.digest(config["refresh_token"].encode(), b"ong-drive-appdata-v1", "sha256")
    return Fernet(base64.urlsafe_b64encode(key))


def setup():
    config = json.loads((ROOT / "token.json").read_text(encoding="utf-8-sig"))
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    done = False

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            nonlocal done
            url = urlsplit(self.path)
            params = parse_qs(url.query)
            if self.headers.get("Host") != host:
                return self.send_error(400)
            if url.path == "/start":
                self.send_response(302)
                self.send_header("Location", "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode({
                    "client_id": config["client_id"], "redirect_uri": redirect, "response_type": "code",
                    "scope": SCOPE, "access_type": "offline", "prompt": "consent", "state": state,
                    "code_challenge": challenge, "code_challenge_method": "S256",
                }))
                self.end_headers()
                return
            if url.path != "/callback" or params.get("state") != [state]:
                return self.send_error(404)
            success = False
            if "code" in params:
                try:
                    result = httpx.post("https://oauth2.googleapis.com/token", timeout=20, data={
                        "client_id": config["client_id"], "client_secret": config["client_secret"],
                        "code": params["code"][0], "code_verifier": verifier, "redirect_uri": redirect,
                        "grant_type": "authorization_code",
                    }).json()
                    if SCOPE in result.get("scope", "").split() and result.get("refresh_token"):
                        sealed = cipher(config).encrypt(result["refresh_token"].encode()).decode()
                        (ROOT / "Ghep-thiet-bi.txt").write_text(SITE + "#pair=" + sealed, encoding="ascii")
                        done = success = True
                except (httpx.HTTPError, ValueError):
                    pass
            msg = ("Đã kết nối Google Drive. Ông có thể đóng trang này." if success else
                   "Chưa kết nối được. Hãy mở lại trang cấp quyền nếu muốn thử lại.")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(f"<title>Góc của Ông</title><h2>{msg}</h2>".encode())

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        host = f"127.0.0.1:{server.server_port}"
        redirect = f"http://{host}/callback"
        print(f"http://{host}/start", flush=True)
        server.timeout = 5
        deadline = time.monotonic() + 1800
        while not done and time.monotonic() < deadline:
            server.handle_request()
        print("Paired" if done else "Expired")


if __name__ == "__main__":
    setup()

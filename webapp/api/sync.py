"""One private appDataFolder snapshot per device. Merge the newest record per key."""
import json
import re
import time
from threading import Lock

import httpx
from cryptography.fernet import InvalidToken
from fastapi import FastAPI, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool

import catalog
from pair_drive import cipher

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
COOKIE = "__Host-ong-sync"
PREFIX = "ong-sync-v1-"
DRIVE = "https://www.googleapis.com/drive/v3/files"
UPLOAD = "https://www.googleapis.com/upload/drive/v3/files/"
LIMIT = 2_000_000
client = httpx.Client(timeout=15)
lock = Lock()
access = None


def token(sealed):
    global access
    if not catalog.cloud:
        raise HTTPException(503, "Chưa cấu hình đồng bộ.")
    if not sealed or len(sealed) > 2000:
        raise HTTPException(401, "Cần ghép thiết bị.")
    with lock:
        if access and access[0] == sealed and access[1] > time.monotonic():
            return access[2]
        try:
            refresh = cipher(catalog.cloud).decrypt(sealed.encode()).decode()
        except (InvalidToken, UnicodeError):
            raise HTTPException(401, "Liên kết ghép không hợp lệ.") from None
        try:
            client_id = catalog.cloud["client_id"]
            client_secret = catalog.cloud["client_secret"]
        except KeyError:
            raise HTTPException(503, "Cần cấu hình lại kết nối Google Drive trên máy chủ.") from None
        result = client.post("https://oauth2.googleapis.com/token", data={
            "client_id": client_id, "client_secret": client_secret,
            "refresh_token": refresh, "grant_type": "refresh_token",
        })
        if result.status_code == 400:
            detail = ""
            try:
                body = result.json()
                if isinstance(body, dict) and body.get("error"):
                    detail = ": " + str(body["error"])[:80]
            except ValueError:
                pass
            raise HTTPException(401, f"Cần kết nối lại Google Drive{detail}.")
        data = result.raise_for_status().json()
        access = sealed, time.monotonic() + data["expires_in"] - 90, data["access_token"]
        return access[2]


def records(data):
    if not isinstance(data, dict) or len(data) > 10000:
        raise HTTPException(400)
    for key, item in data.items():
        if (not re.fullmatch(r"(watching|progress|xq-games|shelf)/[\w-]{1,180}", key)
                or not isinstance(item, dict) or not isinstance(item.get("updated"), (int, float))
                or not 0 < item["updated"] < 1e11):
            raise HTTPException(400)
    return data


def exchange(sealed, device=None, changes=None):
    headers = {"Authorization": "Bearer " + token(sealed)}
    listing = client.get(DRIVE, headers=headers, params={
        "spaces": "appDataFolder", "q": f"trashed=false and name contains '{PREFIX}'",
        "fields": "files(id,name)", "pageSize": 1000,
    }).raise_for_status().json()
    merged = {}
    own = None
    for file in listing["files"]:
        if not re.fullmatch(PREFIX + r"[a-f0-9-]{36}\.json", file["name"]):
            continue
        if device and file["name"] == PREFIX + device + ".json":
            own = file["id"]
        if device and file["id"] != own:
            continue
        raw = client.get(DRIVE + "/" + file["id"], headers=headers, params={"alt": "media"}).raise_for_status()
        if not raw.content:
            continue
        for key, value in records(raw.json()).items():
            if key not in merged or merged[key]["updated"] < value["updated"]:
                merged[key] = value
    if device:
        for key, value in changes.items():
            if key not in merged or merged[key]["updated"] < value["updated"]:
                merged[key] = value
        body = json.dumps(merged, ensure_ascii=False, allow_nan=False).encode()
        if len(body) > LIMIT:
            raise HTTPException(413)
        if not own:
            own = client.post(DRIVE, headers=headers, json={
                "name": PREFIX + device + ".json", "parents": ["appDataFolder"],
            }).raise_for_status().json()["id"]
        client.patch(UPLOAD + own, headers={**headers, "Content-Type": "application/json"},
                     params={"uploadType": "media"}, content=body).raise_for_status()
        return {"saved": True}
    return merged


@app.middleware("http")
async def no_cache(request: Request, call_next):
    try:
        response = await call_next(request)
    except (httpx.HTTPError, KeyError, ValueError):
        response = Response(status_code=503)
    response.headers["Cache-Control"] = "private, no-store"
    return response


@app.get("/api/sync")
def read(request: Request):
    return exchange(request.cookies.get(COOKIE))


@app.post("/api/sync")
async def save(request: Request, response: Response):
    if request.headers.get("origin") != "https://" + request.headers.get("host", ""):
        raise HTTPException(403)
    if len(await request.body()) > LIMIT:
        raise HTTPException(413)
    data = await request.json()
    if not isinstance(data, dict):
        raise HTTPException(400)
    if data.get("disconnect"):
        response.delete_cookie(COOKIE, secure=True, httponly=True, samesite="strict")
        return {"paired": False}
    if isinstance(data.get("pair"), str):
        await run_in_threadpool(token, data["pair"])
        response.set_cookie(COOKIE, data["pair"], max_age=31536000, secure=True,
                            httponly=True, samesite="strict")
        return {"paired": True}
    device = data.get("device")
    if not isinstance(device, str) or not re.fullmatch(r"[a-f0-9-]{36}", device):
        raise HTTPException(400)
    return await run_in_threadpool(exchange, request.cookies.get(COOKIE), device, records(data.get("changes")))

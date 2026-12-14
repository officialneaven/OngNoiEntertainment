"""Ứng dụng gia đình, một người đọc, một tiến trình Uvicorn."""
import base64
import hmac
import ipaddress
import json
import os
import re
import time
from functools import lru_cache
from pathlib import Path
from threading import Lock
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from filelock import FileLock

import catalog
from chapters import chapters
from reader import read_page

ROOT = Path(__file__).resolve().parent
DATA = ROOT
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

download_lock = Lock()
lan_password = os.getenv("ONG_LAN_PASSWORD")


@app.middleware("http")
async def family_only(request: Request, call_next):
    host = request.url.hostname
    local = host in ("127.0.0.1", "localhost", "::1", "testserver")
    if not local:
        try:
            allowed = ipaddress.ip_address(host).is_private
        except ValueError:
            allowed = False
        if not allowed or not lan_password:
            return Response(status_code=403)
    if lan_password:
        expected = b"Basic " + base64.b64encode(("ong:" + lan_password).encode())
        if not hmac.compare_digest(request.headers.get("authorization", "").encode(), expected):
            return Response(status_code=401, headers={"WWW-Authenticate": 'Basic realm="Gia dinh"'})
    if request.method not in {"GET", "HEAD"}:
        if request.headers.get("origin", str(request.base_url).rstrip("/")) != str(request.base_url).rstrip("/"):
            return Response(status_code=403)
        if request.headers.get("sec-fetch-site") == "cross-site":
            return Response(status_code=403)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Cache-Control"] = "private, no-cache" if request.url.path.startswith("/static") else "no-store"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self' https://www.youtube.com; "
        "img-src 'self' data: https://i.ytimg.com; frame-src https://www.youtube.com https://drive.google.com; "
        "object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
    )
    return response


@app.get("/")
def home():
    return FileResponse(ROOT / "static/index.html")


@app.get("/api/playlists")
def playlists():
    return catalog.playlists()


@app.get("/api/sources")
def sources():
    return {"mine": catalog.MYBOOK_FOLDER, "library": catalog.LIB_FOLDER, "media": catalog.ROOT_DRIVE_FOLDER}


@app.get("/api/drive/list")
def files(folder_id: str):
    return catalog.list_folder(folder_id)


@app.get("/api/search")
def suggest(q: str = Query(min_length=1, max_length=150)):
    data = catalog.search_all(q)
    pinned = load("shelf")
    for file in data["files"]:
        if file["source"] == "book" and file["id"] in pinned:
            file["personal"] = True
    return data


@app.get("/api/drive/search")
def search(q: str = Query(min_length=1, max_length=150)):
    return {"files": catalog.search_books(q.strip()), **catalog.search_status()}


@app.get("/api/drive/file/{file_id}")
def metadata(file_id: str):
    return catalog.get_file(file_id)


@lru_cache(maxsize=2)
def cached_bytes(file_id, revision):
    return catalog.download(file_id)


def shortcut(raw):
    encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    match = re.search(r"^URL=(.+)$", raw.decode(encoding, errors="replace"), re.M | re.I)
    if match:
        link = match[1].strip()
        if link.startswith("https://") and urlsplit(link).hostname:
            return link
    return None


def book_source(file_id: str):
    meta = catalog.get_file(file_id)
    name = meta["name"]
    if meta["isFolder"] or meta.get("mimeType", "").startswith(("audio/", "video/")):
        raise HTTPException(400, "Hãy chọn một tệp sách.")
    if meta["mimeType"] == "application/vnd.google-apps.document":
        name += ".txt"
    with download_lock:
        raw = cached_bytes(file_id, meta.get("modifiedTime") or meta.get("size"))
    return raw, name


@app.get("/api/drive/file/{file_id}/chapters")
def chapter_list(file_id: str):
    raw, name = book_source(file_id)
    return chapters(raw, name)


@app.get("/api/drive/file/{file_id}/read")
def read(file_id: str, page: int = Query(0, ge=0), original: bool = False):
    raw, name = book_source(file_id)
    if name.lower().endswith(".url"):
        return {"type": "fallback", "url": shortcut(raw), "reason": "link"}
    return read_page(raw, name, page, original)


def load(table):
    path = DATA / (table + ".json")
    if not path.exists():
        return {}
    try:
        result = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(result, dict):
            return result
    except (ValueError, OSError):
        pass
    raise HTTPException(500, "Không đọc được dữ liệu đã lưu. Bản cũ vẫn được giữ.")


def update(table, key, value):
    with FileLock(str(DATA / (table + ".lock"))):
        entries = load(table)
        if value is None:
            entries.pop(key, None)
        else:
            entries[key] = value
        path = DATA / (table + ".json")
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(path)
        return {"ok": True, "value": value}


class Progress(BaseModel):
    key: str = Field(pattern=r"^book_[\w-]{1,160}$")
    name: str = Field(max_length=1024)
    position: str = Field(max_length=500)
    note: str = Field(default="", max_length=500)
    page: int = Field(default=0, ge=0, le=10_000_000)
    offset: float = Field(default=0, ge=0, le=1)
    continuous: bool = False
    original: bool = False


@app.get("/api/progress")
def progress():
    return load("progress")


@app.post("/api/progress")
def save(body: Progress):
    value = body.model_dump(exclude={"key"})
    value["updated"] = time.time()
    return update("progress", body.key, value)


@app.delete("/api/progress/{key}")
def remove_progress(key: str):
    return update("progress", key, None)


@app.get("/api/shelf")
def shelf():
    return list(load("shelf").values())


@app.put("/api/shelf/{file_id}")
def pin(file_id: str):
    file = catalog.get_file(file_id)
    if file["isFolder"]:
        raise HTTPException(400, "Chỉ thêm từng sách vào tủ.")
    return update("shelf", file_id, {k: file.get(k) for k in ("id", "name", "mimeType", "size", "isFolder")})


@app.delete("/api/shelf/{file_id}")
def unpin(file_id: str):
    return update("shelf", file_id, None)

@app.get("/api/drive/file/{file_id}/media")
def media(file_id: str, request: Request):
    return catalog.stream_media(file_id, request.headers.get("range"))




class Watch(BaseModel):
    source: str = Field(pattern=r"^(youtube|drive)$")
    id: str = Field(pattern=r"^[a-zA-Z0-9_-]{10,128}$")
    playlist: str = Field(pattern=r"^([a-zA-Z0-9_-]{10,128})?$")
    name: str = Field(max_length=1024)
    seconds: float = Field(ge=0, le=10_000_000)
    duration: float = Field(gt=0, le=10_000_000)


@app.get("/api/watching")
def watching():
    return load("watching")


@app.post("/api/watching")
def save_video(body: Watch):
    playlist = next((p for p in catalog.playlists() if p["id"] == body.playlist), None)
    if (not playlist and body.source == "youtube") or body.seconds > body.duration:
        raise HTTPException(400, "Vị trí phát không hợp lệ.")
    if body.source == "youtube":
        item = next((v for v in playlist["items"] if v["id"] == body.id), None)
        if not item:
            raise HTTPException(400, "Video không thuộc danh sách này.")
        body.name = item["title"]
    else:
        meta = catalog.get_file(body.id)
        if not meta["mimeType"].startswith(("video/", "audio/")):
            raise HTTPException(400, "Chọn phim hoặc nhạc.")
        body.name = meta["name"]
    return update("watching", body.source + "_" + body.id, {**body.model_dump(), "updated":time.time()})

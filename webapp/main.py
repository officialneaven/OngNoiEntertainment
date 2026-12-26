"""Ứng dụng gia đình, một người đọc, một tiến trình Uvicorn."""
import ipaddress
import json
import os
import re
import subprocess
import tempfile
import time
from collections import OrderedDict
from pathlib import Path
from queue import Empty, Queue
from threading import Lock, RLock, Thread
from urllib.parse import urlsplit

import httpx
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from filelock import FileLock
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

import catalog
import events
import hub
import youtube_sync
from chapters import chapters
from reader import forget_book, read_page, speech_page, speech_text

ROOT = Path(__file__).resolve().parent
DATA = Path(os.getenv("ONG_DATA_DIR", str(ROOT)))
DATA.mkdir(parents=True, exist_ok=True)
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

download_lock = Lock()
cache_lock = RLock()
raw_cache = OrderedDict()
page_cache = OrderedDict()
chapter_cache = OrderedDict()
speech_cache = OrderedDict()
RAW_CACHE_LIMIT = 2
PAGE_CACHE_LIMIT = 24
CHAPTER_CACHE_LIMIT = 24
SPEECH_CACHE_LIMIT = 12
TTS_URL = os.getenv("ONG_TTS_URL", "http://127.0.0.1:8013").rstrip("/")
VOICE_CACHE_SECONDS = 600
voice_cache = {}
TUNNEL_HOST = re.compile(r"^[a-z0-9-]+\.trycloudflare\.com$")
# Mọi địa chỉ của Altare (app, sandbox, tên HTTPS của cổng) đều nằm dưới *.go.altare.global.
ALTARE_HOST = re.compile(r"^(?:[a-z0-9-]+\.)+go\.altare\.global$")


@app.middleware("http")
async def family_only(request: Request, call_next):
    host = request.url.hostname
    # Proxy HTTPS của Altare gửi Host là địa chỉ node (vd sg-sgp11.altare.global:26825)
    # và đặt tên miền công khai trong X-Forwarded-Host.
    altare_host = host if host and ALTARE_HOST.fullmatch(host) else None
    if not altare_host:
        forwarded = request.headers.get("x-forwarded-host", "").split(",", 1)[0].strip().lower()
        candidate = forwarded.split(":", 1)[0]
        if ALTARE_HOST.fullmatch(candidate):
            altare_host = candidate
    local = host in ("127.0.0.1", "localhost", "::1", "testserver")
    if (
        not local
        and host
        and os.getenv("ONG_TRUST_TUNNEL") == "1"
        and TUNNEL_HOST.fullmatch(host)
        and request.headers.get("cf-ray")
        and request.headers.get("cf-connecting-ip")
    ):
        local = True
    # Altare đứng sau proxy HTTPS của họ; chỉ cho phép khi bật ONG_TRUST_ALTARE=1.
    if not local and altare_host and os.getenv("ONG_TRUST_ALTARE") == "1":
        local = True
    if not local:
        try:
            allowed = ipaddress.ip_address(host).is_private
        except ValueError:
            allowed = False
        if not allowed:
            return Response(status_code=403)
    if request.method not in {"GET", "HEAD"}:
        origins = {str(request.base_url).rstrip("/")}
        if altare_host:
            # Proxy của Altare kết thúc HTTPS, nên Origin là https dù base_url có thể là http.
            origins.add("https://" + altare_host)
        origin = request.headers.get("origin")
        if origin is not None and origin not in origins:
            return Response(status_code=403)
        if request.headers.get("sec-fetch-site") == "cross-site":
            return Response(status_code=403)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Strict-Transport-Security"] = "max-age=31536000"
    response.headers["Cache-Control"] = "private, no-cache" if request.url.path.startswith("/static") else "no-store"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self' https://www.youtube.com; "
        "style-src 'self'; "
        "img-src 'self' data: https:; "
        "connect-src 'self' https://api.open-meteo.com https://air-quality-api.open-meteo.com "
        "https://site.api.espn.com https://sports.core.api.espn.com https://en.wikipedia.org https://open.er-api.com https://api.dictionaryapi.dev; "
        "frame-src https://www.youtube.com https://drive.google.com; "
        "object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
    )
    return response


@app.get("/")
def home():
    return FileResponse(ROOT / "static/index.html")


@app.get("/privacy")
def privacy():
    return FileResponse(ROOT / "static/privacy.html")


@app.get("/api/playlists")
def playlists():
    return catalog.playlists()


@app.get("/api/sources")
def sources():
    return {"mine": catalog.MYBOOK_FOLDER, "library": catalog.LIB_FOLDER, "media": catalog.ROOT_DRIVE_FOLDER}


@app.get("/api/google/status")
def google_status():
    return catalog.google_status()


@app.post("/api/books")
async def upload_book(request: Request, name: str = Query(min_length=1, max_length=255)):
    """Nhận tệp sách từ trình duyệt rồi tải lên thư mục Sách của tôi trên Drive."""
    name = catalog.validate_book_name(name)
    limit = catalog._LIMIT
    length = request.headers.get("content-length", "")
    if length.isdigit() and int(length) > limit:
        raise HTTPException(413, "Tệp lớn hơn 96 MB. Hãy mở trên Google Drive.")
    temp_dir = DATA / "tmp"
    temp_dir.mkdir(parents=True, exist_ok=True)
    handle, temp_name = tempfile.mkstemp(dir=temp_dir, prefix="book-", suffix=".part")
    os.close(handle)
    temp = Path(temp_name)
    written = 0
    try:
        with temp.open("wb") as out:
            async for chunk in request.stream():
                written += len(chunk)
                if written > limit:
                    raise HTTPException(413, "Tệp lớn hơn 96 MB. Hãy mở trên Google Drive.")
                out.write(chunk)
        if not written:
            raise HTTPException(400, "Tệp rỗng.")
        meta = await run_in_threadpool(catalog.upload_to_mine, temp, name)
    finally:
        temp.unlink(missing_ok=True)
    data = {k: meta.get(k) for k in ("id", "name", "mimeType", "size", "isFolder")}
    data["isFolder"] = False
    update("shelf", meta["id"], data)
    return data


class BookName(BaseModel):
    name: str = Field(min_length=1, max_length=255)


@app.patch("/api/books/{file_id}")
def rename_book(file_id: str, body: BookName):
    meta = catalog.rename_in_mine(file_id, body.name)
    clear_file_cache(file_id)
    data = {k: meta.get(k) for k in ("id", "name", "mimeType", "size", "isFolder")}
    data["isFolder"] = False
    shelf = load("shelf")
    if file_id in shelf:
        update("shelf", file_id, {**shelf[file_id], **data})
    return data


@app.delete("/api/books/{file_id}")
def delete_book(file_id: str):
    catalog.delete_from_mine(file_id)
    clear_file_cache(file_id)
    update("shelf", file_id, None)
    return {"ok": True}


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


def revision_of(meta):
    return str(meta.get("modifiedTime") or meta.get("size") or "")


def book_name(meta):
    name = meta["name"]
    if meta["mimeType"] == "application/vnd.google-apps.document":
        name += ".txt"
    if meta["isFolder"] or meta.get("mimeType", "").startswith(("audio/", "video/")):
        raise HTTPException(400, "Hãy chọn một tệp sách.")
    return name


def sync_cache_revision(file_id, revision):
    stale_raw = None
    with cache_lock:
        cached = raw_cache.get(file_id)
        if cached and cached[0] != revision:
            stale_raw = raw_cache.pop(file_id)[1]
        for cache in (page_cache, chapter_cache, speech_cache):
            for key in list(cache):
                if key[0] == file_id and key[1] != revision:
                    cache.pop(key, None)
    if stale_raw is not None:
        forget_book(stale_raw)


def book_source(file_id: str, meta=None):
    meta = meta or catalog.get_file(file_id)
    name = book_name(meta)
    revision = revision_of(meta)
    sync_cache_revision(file_id, revision)
    with cache_lock:
        cached = raw_cache.get(file_id)
        if cached and cached[0] == revision:
            raw_cache.move_to_end(file_id)
            return cached[1], cached[2], revision
    evicted = []
    with download_lock:
        with cache_lock:
            cached = raw_cache.get(file_id)
            if cached and cached[0] == revision:
                raw_cache.move_to_end(file_id)
                return cached[1], cached[2], revision
        raw = catalog.download(file_id)
        with cache_lock:
            raw_cache[file_id] = (revision, raw, name)
            raw_cache.move_to_end(file_id)
            while len(raw_cache) > RAW_CACHE_LIMIT:
                _, old = raw_cache.popitem(last=False)
                evicted.append(old[1])
    for old_raw in evicted:
        forget_book(old_raw)
    return raw, name, revision


def cache_result(cache, key, name, value, limit):
    with cache_lock:
        cache[key] = (name, value)
        cache.move_to_end(key)
        while len(cache) > limit:
            cache.popitem(last=False)


def cached_file_list():
    items = {}

    def ensure(file_id, revision, name):
        key = (file_id, revision)
        if key not in items:
            items[key] = {"id": file_id, "name": name, "pages": set(), "hasContents": False}
        return items[key]

    with cache_lock:
        for file_id, (revision, _, name) in raw_cache.items():
            ensure(file_id, revision, name)
        for (file_id, revision, page, _), (name, _) in page_cache.items():
            ensure(file_id, revision, name)["pages"].add(page)
        for (file_id, revision), (name, _) in chapter_cache.items():
            ensure(file_id, revision, name)["hasContents"] = True
    result = [dict(item, pages=len(item["pages"])) for item in items.values()]
    return sorted(result, key=lambda item: item["name"].casefold())


def clear_file_cache(file_id):
    raw = None
    with cache_lock:
        entry = raw_cache.pop(file_id, None)
        if entry:
            raw = entry[1]
        for cache in (page_cache, chapter_cache, speech_cache):
            for key in list(cache):
                if key[0] == file_id:
                    cache.pop(key, None)
    if raw is not None:
        forget_book(raw)


@app.get("/api/cache")
def list_book_cache():
    return cached_file_list()


@app.delete("/api/cache/{file_id}")
def delete_book_cache(file_id: str):
    clear_file_cache(file_id)
    return {"ok": True}


def shortcut(raw):
    encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    match = re.search(r"^URL=(.+)$", raw.decode(encoding, errors="replace"), re.M | re.I)
    if match:
        link = match[1].strip()
        if link.startswith("https://") and urlsplit(link).hostname:
            return link
    return None


def chapter_rows(file_id: str, meta=None):
    meta = meta or catalog.get_file(file_id)
    revision = revision_of(meta)
    sync_cache_revision(file_id, revision)
    key = (file_id, revision)
    with cache_lock:
        cached = chapter_cache.get(key)
        if cached:
            chapter_cache.move_to_end(key)
            return cached[1]
    raw, name, revision = book_source(file_id, meta)
    result = chapters(raw, name)
    cache_result(chapter_cache, key, name, result, CHAPTER_CACHE_LIMIT)
    return result


@app.get("/api/drive/file/{file_id}/chapters")
def chapter_list(file_id: str):
    return chapter_rows(file_id)


@app.get("/api/drive/file/{file_id}/read")
def read(file_id: str, page: int = Query(0, ge=0), original: bool = False):
    meta = catalog.get_file(file_id)
    revision = revision_of(meta)
    sync_cache_revision(file_id, revision)
    key = (file_id, revision, page, original)
    with cache_lock:
        cached = page_cache.get(key)
        if cached:
            page_cache.move_to_end(key)
            return cached[1]
    raw, name, revision = book_source(file_id, meta)
    if name.lower().endswith(".url"):
        result = {"type": "fallback", "url": shortcut(raw), "reason": "link"}
    else:
        result = read_page(raw, name, page, original)
    cache_result(page_cache, key, name, result, PAGE_CACHE_LIMIT)
    return result


@app.get("/api/drive/file/{file_id}/speech")
def speech(file_id: str, chapter: int = Query(0, ge=0), page: int = Query(0, ge=0)):
    meta = catalog.get_file(file_id)
    revision = revision_of(meta)
    sync_cache_revision(file_id, revision)
    key = (file_id, revision, chapter, page)
    with cache_lock:
        cached = speech_cache.get(key)
        if cached:
            speech_cache.move_to_end(key)
            return cached[1]
    raw, name, revision = book_source(file_id, meta)
    rows = chapter_rows(file_id, meta)
    if rows:
        if chapter >= len(rows):
            raise HTTPException(404, "Không tìm thấy chương.")
        row = rows[chapter]
        cut = speech_text(raw, name, rows, chapter)
        result = {"chapter": chapter, "label": row.get("label", ""), "title": row.get("title", ""),
                  "number": row.get("number"), "text": cut.get("text", ""),
                  "page": cut.get("page", row["page"]), "pages": cut.get("pages"),
                  "next": chapter + 1 if chapter + 1 < len(rows) else None}
        if cut.get("type") != "text":
            result["reason"] = cut.get("reason", "invalid")
    else:
        sheet = speech_page(raw, name, page)
        result = {"chapter": None, "label": "", "title": "", "number": None,
                  "text": sheet.get("text", ""), "page": sheet.get("page", page),
                  "pages": sheet.get("pages"), "next": None}
        if sheet.get("type") != "text":
            result["reason"] = sheet.get("reason", "invalid")
    cache_result(speech_cache, key, name, result, SPEECH_CACHE_LIMIT)
    return result


@app.get("/api/tts/voices")
async def tts_voices(probe: bool = False):
    """Giọng VieNeu do dịch vụ cục bộ cung cấp. Danh sách rỗng khi dịch vụ chưa bật."""
    if not probe:
        with cache_lock:
            cached = voice_cache.get("value")
            if cached and time.time() - voice_cache.get("at", 0) < VOICE_CACHE_SECONDS:
                return cached
    try:
        timeout = httpx.Timeout(90, connect=1.5) if not probe else httpx.Timeout(8, connect=1.5)
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.get(TTS_URL + "/voices")
            response.raise_for_status()
            result = response.json()
        if not isinstance(result, dict) or not isinstance(result.get("voices"), list):
            raise ValueError
    except Exception:
        return {"default": "", "voices": []}
    with cache_lock:
        voice_cache["value"] = result
        voice_cache["at"] = time.time()
    return result


class Speech(BaseModel):
    text: str = Field(min_length=1, max_length=600)
    voice: str = Field(default="", max_length=80)


@app.post("/api/tts/speak")
async def tts_speak(body: Speech):
    """Chuyển tiếp âm thanh PCM 16-bit 48 kHz từ dịch vụ VieNeu về trình duyệt."""
    client = httpx.AsyncClient(timeout=httpx.Timeout(180, connect=2.0))
    try:
        request = client.build_request("POST", TTS_URL + "/stream", json=body.model_dump())
        upstream = await client.send(request, stream=True)
    except Exception:
        await client.aclose()
        raise HTTPException(503, "Dịch vụ giọng đọc VieNeu chưa bật.")
    if upstream.status_code != 200:
        await upstream.aclose()
        await client.aclose()
        raise HTTPException(502, "Dịch vụ giọng đọc báo lỗi.")

    closed = False

    async def close_upstream():
        nonlocal closed
        if closed:
            return
        closed = True
        try:
            await upstream.aclose()
        finally:
            await client.aclose()

    async def relay():
        try:
            async for chunk in upstream.aiter_raw():
                yield chunk
        finally:
            await close_upstream()

    return StreamingResponse(
        relay(),
        media_type="application/octet-stream",
        headers={"X-Sample-Rate": "48000"},
        background=BackgroundTask(close_upstream),
    )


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
    speechChapter: int | None = Field(default=None, ge=0, le=100_000)
    speechSentence: int = Field(default=0, ge=0, le=1_000_000)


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
    # Copy the book into the user's own Drive folder so it can be edited or deleted there.
    copied = catalog.copy_to_mine(file_id)
    data = {k: copied.get(k) for k in ("id", "name", "mimeType", "size", "isFolder")}
    data["originalId"] = file_id
    return update("shelf", copied["id"], data)


@app.delete("/api/shelf/{file_id}")
def unpin(file_id: str):
    return update("shelf", file_id, None)

@app.get("/api/drive/file/{file_id}/media")
def media(file_id: str, request: Request):
    return catalog.stream_media(file_id, request.headers.get("range"))


ENGINE = ROOT / "engine" / ("pikafish.exe" if os.name == "nt" else "pikafish")


class XiangqiMove(BaseModel):
    fen: str = Field(max_length=120, pattern=r"^[rnbakcpRNBAKCP1-9/]+ [wb] - - 0 1$")
    movetime: int = Field(default=900, ge=100, le=5000)


@app.post("/api/xiangqi/move")
def xiangqi_move(body: XiangqiMove):
    if not ENGINE.exists():
        raise HTTPException(503, "Chưa có máy chơi cờ.")
    flags = 0x08000000 if os.name == "nt" else 0
    output = Queue()
    try:
        process = subprocess.Popen(
            [str(ENGINE)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            bufsize=1,
            creationflags=flags,
        )
        def collect():
            for line in process.stdout:
                output.put(line.strip())
            output.put(None)

        Thread(target=collect, daemon=True).start()

        def send(command):
            process.stdin.write(command + "\n")
            process.stdin.flush()

        def wait_for(prefix, timeout):
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                try:
                    line = output.get(timeout=max(0.01, deadline - time.monotonic()))
                except Empty:
                    break
                if line is None:
                    break
                if line.startswith(prefix):
                    return line
            return None

        send("uci")
        if not wait_for("uciok", 5):
            raise subprocess.TimeoutExpired("uci", 5)
        send("isready")
        if not wait_for("readyok", 5):
            raise subprocess.TimeoutExpired("isready", 5)
        send("position fen " + body.fen)
        send("go movetime " + str(body.movetime))
        bestmove = wait_for("bestmove ", body.movetime / 1000 + 10)
        if not bestmove:
            raise subprocess.TimeoutExpired("bestmove", body.movetime / 1000 + 10)
    except (OSError, subprocess.TimeoutExpired, BrokenPipeError):
        raise HTTPException(504, "Máy chưa kịp đi.")
    finally:
        if "process" in locals():
            try:
                process.stdin.write("quit\n")
                process.stdin.flush()
                process.wait(timeout=2)
            except (OSError, subprocess.TimeoutExpired):
                process.kill()
                process.wait()
    match = re.match(r"^bestmove\s+(\S+)", bestmove)
    if not match:
        raise HTTPException(502, "Máy không trả lời.")
    if match.group(1) in {"(none)", "0000"}:
        raise HTTPException(409, "Ván cờ đã kết thúc.")
    return {"move": match.group(1)}


class Game(BaseModel):
    id: str = Field(pattern=r"^[\w-]{8,64}$")
    name: str = Field(max_length=120)
    kind: str = Field(default="game", pattern=r"^(game|puzzle)$")
    puzzle: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    fen: str = Field(max_length=120, pattern=r"^[rnbakcpRNBAKCP1-9/]+ [wb] - - 0 1$")
    moves: list[list[int]] = Field(default_factory=list, max_length=600)
    cursor: int = Field(default=0, ge=0, le=600)
    reply: bool = False


@app.get("/api/games")
def games():
    return sorted(load("games").values(), key=lambda game: game.get("updated", 0), reverse=True)


@app.post("/api/games")
def save_game(body: Game):
    if body.cursor > len(body.moves):
        raise HTTPException(400, "Vị trí biên bản không hợp lệ.")
    if body.kind == "puzzle" and not body.puzzle:
        raise HTTPException(400, "Thiếu mã cờ thế.")
    for move in body.moves:
        if len(move) != 2 or not all(0 <= square < 90 for square in move):
            raise HTTPException(400, "Nước đi không hợp lệ.")
    value = body.model_dump()
    value["updated"] = time.time()
    return update("games", body.id, value)


@app.delete("/api/games/{game_id}")
def delete_game(game_id: str):
    return update("games", game_id, None)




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


@app.get("/api/hub/news")
def hub_news():
    return hub.news()


@app.post("/api/playlists/refresh")
def refresh_playlists_now():
    try:
        changed = youtube_sync.sync()
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(502, "Chưa đồng bộ được với YouTube. Hãy thử lại.") from None
    if changed:
        events.publish("playlists", {"changed": True, "at": time.time()})
    return {"changed": changed}


@app.delete("/api/playlists/{playlist_id}/items/{video_id}")
def remove_playlist_item(playlist_id: str, video_id: str):
    lists = youtube_sync.delete_video(playlist_id, video_id)
    events.publish("playlists", {"changed": True, "at": time.time()})
    return {"playlists": lists}


@app.get("/api/events")
def event_stream():
    """Server-Sent Events: playlist changes push to every open browser."""
    queue = events.subscribe()
    return StreamingResponse(
        events.stream(queue),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


def watch_youtube():
    while True:
        time.sleep(60)
        try:
            if youtube_sync.sync():
                events.publish("playlists", {"changed": True, "at": time.time()})
        except Exception:
            pass


if os.getenv("ONG_YOUTUBE_WATCH") == "1":
    Thread(target=watch_youtube, daemon=True).start()

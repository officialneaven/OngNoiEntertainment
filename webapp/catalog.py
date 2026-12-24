"""Read-only catalogue for the family library and its Drive video backup."""
import base64
import json
import os
import re
import threading
import time
import unicodedata
from functools import lru_cache
from pathlib import Path
from queue import Queue

import httpx
from fastapi import HTTPException

BASE = Path(__file__).resolve().parent
def _config(name: str):
    path = BASE / f"{name}.json"
    if not path.exists():
        path = BASE / f"{name}.example.json"
    return json.loads(path.read_text(encoding="utf-8-sig"))


cloud = json.loads(base64.b64decode(os.environ["ONG_LIBRARY"])) if os.getenv("ONG_LIBRARY") else None
_sources = cloud or _config("sources")
MYBOOK_FOLDER = _sources["mine"]
LIB_FOLDER = _sources["library"]
ROOT_DRIVE_FOLDER = _sources.get("media")
_ROOTS = {MYBOOK_FOLDER, LIB_FOLDER}
if not cloud:
    _ROOTS.add(ROOT_DRIVE_FOLDER)
_FOLDER = "application/vnd.google-apps.folder"
_FILES = "https://www.googleapis.com/drive/v3/files"
_LIMIT = 96 * 1024 * 1024
_TTL = 1800
_client = httpx.Client(timeout=httpx.Timeout(30, connect=8))
_auth_lock = threading.Lock()
_access = None
_token_error: str | None = None


@lru_cache(maxsize=1)
def playlists() -> list[dict]:
    """Local track order, titles and Drive folder IDs. Playback uses YouTube itself."""
    return _config("playlists")


def _describe_token_error(error: Exception) -> str:
    """Return a safe Vietnamese description of why Google OAuth failed (never leaks secrets)."""
    if isinstance(error, HTTPException):
        return str(error.detail)
    if isinstance(error, FileNotFoundError):
        return "thiếu tệp token.json hoặc biến GOOGLE_TOKEN / ONG_LIBRARY"
    if isinstance(error, (json.JSONDecodeError, UnicodeDecodeError)):
        return "token.json / GOOGLE_TOKEN / ONG_LIBRARY rỗng hoặc không phải JSON hợp lệ"
    if isinstance(error, KeyError):
        return f"thiếu trường bắt buộc {error} trong cấu hình token Google"
    if isinstance(error, httpx.HTTPStatusError):
        status = error.response.status_code
        code = ""
        desc = ""
        try:
            body = error.response.json()
            if isinstance(body, dict):
                code = str(body.get("error") or "").strip()
                desc = str(body.get("error_description") or "").strip()
        except ValueError:
            pass
        detail = ": ".join(part for part in (code, desc) if part)[:160]
        if detail:
            return f"Google OAuth từ chối làm mới token (HTTP {status}: {detail})"
        return f"Google OAuth từ chối làm mới token (HTTP {status})"
    if isinstance(error, httpx.RequestError):
        return f"không kết nối được tới Google OAuth ({type(error).__name__})"
    if isinstance(error, (OSError, TypeError, ValueError)):
        return f"lỗi đọc cấu hình token Google ({type(error).__name__})"
    return type(error).__name__


def _token(rejected: str | None = None) -> str:
    """Refresh once on 401, without overwriting the shared CLI's credentials."""
    global _access, _token_error
    with _auth_lock:
        if _access and _access != rejected:
            return _access
        try:
            if cloud is not None:
                saved = cloud
            else:
                raw = (BASE.parent / "token.json").read_text(encoding="utf-8")
                if not raw.strip():
                    raise ValueError("empty token.json")
                saved = json.loads(raw)
            if not isinstance(saved, dict):
                raise ValueError("token config is not an object")
            if saved.get("access_token") and rejected is None:
                _access = saved["access_token"]
            else:
                missing = [key for key in ("client_id", "client_secret", "refresh_token") if not saved.get(key)]
                if missing:
                    raise KeyError(", ".join(missing))
                data = {key: saved[key] for key in ("client_id", "client_secret", "refresh_token")}
                response = _client.post("https://oauth2.googleapis.com/token",
                                        data={**data, "grant_type": "refresh_token"})
                response.raise_for_status()
                _access = response.json()["access_token"]
            _token_error = None
            return _access
        except (httpx.HTTPError, OSError, ValueError, TypeError, KeyError) as error:
            reason = _describe_token_error(error)
            _token_error = reason
            raise HTTPException(503, f"Cần kết nối lại tài khoản Google Drive ({reason}).") from None


def check_token() -> tuple[bool, str | None]:
    """Verify Google OAuth token is usable. Returns (ok, error_reason)."""
    try:
        token = _token()
        if not token:
            return False, _token_error or "không nhận được access_token từ Google"
        return True, None
    except HTTPException as error:
        return False, _token_error or str(error.detail)


def _request(path: str, params: dict, *, binary: bool = False):
    token = _token()
    for attempt in range(2):
        try:
            with _client.stream("GET", _FILES + path, params=params,
                                headers={"Authorization": "Bearer " + token}) as response:
                status = response.status_code
                if status == 401 and not attempt:
                    token = _token(token)
                    continue
                if status in (403, 404):
                    raise HTTPException(404, "Không tìm thấy mục này hoặc chưa được chia sẻ.")
                if status in (429, 500, 502, 503, 504) and not attempt:
                    time.sleep(0.6)
                    continue
                response.raise_for_status()
                if not binary:
                    response.read()
                    return response.json()
                buf = bytearray()
                for chunk in response.iter_bytes(65536):
                    if len(buf) + len(chunk) > _LIMIT:
                        raise HTTPException(413, "Tệp lớn hơn 96 MB. Hãy mở trên Google Drive.")
                    buf.extend(chunk)
                return bytes(buf)
        except (httpx.HTTPError, ValueError):
            raise HTTPException(502, "Chưa tải được từ Google Drive. Vui lòng thử lại.") from None


def _item(meta: dict) -> dict:
    return {"id": meta["id"], "name": meta["name"], "mimeType": meta["mimeType"],
            "size": meta.get("size"), "isFolder": meta["mimeType"] == _FOLDER}


def _id(value: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]{10,128}", value):
        raise HTTPException(400, "Mã tệp không hợp lệ.")
    return value


_metadata = {}
_meta_lock = threading.Lock()


def get_file(file_id: str) -> dict:
    """Reuse only previously authorized results while turning pages."""
    now = time.monotonic()
    with _meta_lock:
        cached = _metadata.get(file_id)
        if cached and cached[0] > now:
            return cached[1].copy()
    result = _authorized_metadata(file_id)
    with _meta_lock:
        if len(_metadata) >= 2048:
            _metadata.pop(next(iter(_metadata)))
        _metadata[file_id] = (now + 180, result)
    return result.copy()


def _authorized_metadata(file_id: str) -> dict:
    """Follow parent links to an approved root, including after a server restart.

    Do not trust a search result, a pinned ID or a stale directory listing to
    authorize access. Never dereference Drive shortcuts to unrelated files.
    """
    node = _id(file_id)
    seen = set()
    result = None
    while node not in seen and len(seen) < 64:
        seen.add(node)
        fields = "id,parents,trashed" if result else "id,parents,trashed,name,mimeType,size,modifiedTime"
        meta = _request("/" + node, {"fields": fields})
        if meta.get("trashed") or meta.get("id") != node:
            break
        if result is None:
            result = {**_item(meta), "modifiedTime": meta.get("modifiedTime")}
        if node in _ROOTS or _ROOTS.intersection(meta.get("parents", [])):
            return result
        if not meta.get("parents"):
            break
        node = _id(meta["parents"][0])
    raise HTTPException(404, "Mục này không có trong thư viện.")


def download(file_id: str) -> bytes:
    info = get_file(file_id)
    if info["isFolder"]:
        raise HTTPException(400, "Hãy chọn một tệp.")
    if int(info["size"] or 0) > _LIMIT:
        raise HTTPException(413, "Tệp lớn hơn 96 MB. Hãy mở trên Google Drive.")
    if info["mimeType"] == "application/vnd.google-apps.document":
        return _request("/" + file_id + "/export", {"mimeType": "text/plain"}, binary=True)
    return _request("/" + file_id, {"alt": "media"}, binary=True)


def _name(text: str) -> str:
    text = unicodedata.normalize("NFD", text.casefold().replace("đ", "d"))
    plain = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(re.split(r"[\W_]+", plain)).strip()


_cache = {}
_lock = threading.Lock()
# Serialize only overlapping directory loads (e.g. browsing while indexing).
_load_locks = [threading.Lock() for _ in range(64)]


def _children(folder_id: str) -> list[dict]:
    with _load_locks[hash(folder_id) % len(_load_locks)]:
        cached = _cache.get(folder_id)
        if cached and cached[0] > time.monotonic():
            return cached[1]
        params = {"q": f"'{_id(folder_id)}' in parents and trashed=false",
                  "fields": "nextPageToken,incompleteSearch,files(id,name,mimeType,size)",
                  "pageSize": 1000, "orderBy": "name_natural"}
        files = {}
        tokens = set()
        while True:
            data = _request("", params)
            for item in data.get("files", []):
                files[item["id"]] = _item(item)
            token = data.get("nextPageToken")
            if data.get("incompleteSearch") or token in tokens:
                raise HTTPException(502, "Chưa đọc hết thư mục. Vui lòng thử lại.")
            if not token:
                break
            tokens.add(token)
            params["pageToken"] = token
        items = list(files.values())
        ttl = 60 if folder_id in _ROOTS else _TTL
        _cache[folder_id] = (time.monotonic() + ttl, items)
        return items


def list_folder(folder_id: str) -> list[dict]:
    if folder_id not in _ROOTS and not get_file(folder_id)["isFolder"]:
        raise HTTPException(400, "Hãy chọn một thư mục.")
    items = _children(folder_id)
    if folder_id == LIB_FOLDER:
        _start_index(items)
    return items


# Shared folders cannot reliably be searched recursively with a single Drive
# query. Index only reachable names, never book contents. Publish one directory
# at a time so the reader can already open results as the rest arrive.
_index = {}
_running = False
_incomplete = False
_next_refresh = 0
_family = {}
_family_running = False
_family_partial = False
_family_refresh = 0


def _index_library(root: list[dict] | None, family=False):
    global _running, _incomplete, _next_refresh
    global _family_running, _family_partial, _family_refresh
    queue = Queue()
    visited = set(_ROOTS)
    failed = threading.Event()
    by_folder = {p["folderId"]: p for p in playlists()} if family else {}
    target = _family if family else _index

    def collect(items, source="book", playlist=None):
        chunk = {}
        for item in items:
            if item["isFolder"]:
                continue
            title = item["name"]
            if source == "drive":
                if not item["mimeType"].startswith(("video/", "audio/")):
                    continue
                title += " " + (playlist or {}).get("name", "")
                item = {**item, "playlist": (playlist or {}).get("id", "")}
            chunk[item["id"]] = (_name(title), item)
        with _lock:
            target.update(chunk)
            for item in items:
                if item["isFolder"] and item["id"] not in visited:
                    visited.add(item["id"])
                    queue.put((item["id"], source, by_folder.get(item["id"], playlist)))

    def worker():
        while True:
            job = queue.get()
            try:
                if job is None:
                    return
                folder_id, source, playlist = job
                collect(_children(folder_id), source, playlist)
            except (HTTPException, KeyError, ValueError, TypeError):
                failed.set()
            finally:
                queue.task_done()

    # No disk writes. A server shutdown can discard the in-memory index
    # immediately, without waiting for large Drive listings to finish.
    if family:
        queue.put((MYBOOK_FOLDER, "book", None))
        queue.put((ROOT_DRIVE_FOLDER, "drive", None))
    elif root is None:
        queue.put((LIB_FOLDER, "book", None))
    else:
        collect(root)
    workers = [threading.Thread(target=worker, daemon=True) for _ in range(2 if family else 4)]
    for thread in workers:
        thread.start()
    queue.join()
    for thread in workers:
        queue.put(None)
    with _lock:
        refresh = time.monotonic() + (60 if failed.is_set() else _TTL)
        if family:
            _family_refresh = refresh
            _family_partial = failed.is_set()
            _family_running = False
        else:
            _next_refresh = refresh
            _incomplete = failed.is_set()
            _running = False


def _start_index(root):
    global _running, _incomplete
    with _lock:
        if _running or _next_refresh > time.monotonic():
            return
        _running = True
        _incomplete = False
        _index.clear()
        threading.Thread(target=_index_library, args=(root,), daemon=True).start()


def search_status() -> dict:
    with _lock:
        return {"indexing": _running, "partial": _incomplete or _running}


def search_books(query: str) -> list[dict]:
    words = _name(query).split()
    if not words:
        return []
    with _lock:
        refresh = not _running and _next_refresh <= time.monotonic()
    if refresh:
        list_folder(LIB_FOLDER)
    with _lock:
        entries = list(_index.values())
    matches = [(key, item) for key, item in entries if all(word in key for word in words)]
    return [item for _, item in sorted(matches, key=lambda entry: entry[0])]


def search_all(query: str) -> dict:
    """Search the local playlist snapshot immediately; Drive crawls independently."""
    global _family_running, _family_partial
    words = _name(query).split()
    if not words:
        return {"files": [], "indexing": False, "partial": False}
    _start_index(None)
    with _lock:
        if not _family_running and _family_refresh <= time.monotonic():
            _family_running = True
            _family_partial = False
            _family.clear()
            threading.Thread(target=_index_library, args=(None, True), daemon=True).start()
        entries = list({**_index, **_family}.values())
        family_ids = set(_family)
        running = _running or _family_running
        partial = running or _incomplete or _family_partial

    def matches(key):
        return all(word in key for word in words)

    files = []
    for playlist in playlists():
        for video in playlist["items"]:
            if matches(_name(video["title"] + " " + playlist["name"])):
                files.append({"source": "youtube", "id": video["id"], "name": video["title"],
                              "playlist": playlist["id"]})
    for _, item in sorted(((k, v) for k, v in entries if matches(k)), key=lambda pair: pair[0]):
        result = {"id": item["id"], "name": item["name"]}
        if "playlist" in item:
            files.append({**result, "source": "drive", "playlist": item["playlist"]})
        elif not item["mimeType"].startswith(("audio/", "video/", "image/")) and not re.search(
                r"\.(exe|msi|apk|dll|bat|cmd|ico|dmg|lnk)$", item["name"], re.I):
            files.append({**result, "source": "book", "personal":item["id"] in family_ids})
    return {"files": files, "indexing": running, "partial": partial}


def stream_media(file_id: str, byte_range: str | None):
    """Forward one bounded syntax Range, including Safari's initial bytes=0-1."""
    from fastapi.responses import StreamingResponse
    from starlette.background import BackgroundTask

    meta = get_file(file_id)
    mime = meta["mimeType"]
    if not mime.startswith(("video/", "audio/")):
        raise HTTPException(415, "Tệp không phải phim hoặc nhạc.")
    headers = {"Accept-Encoding": "identity"}
    if byte_range:
        if not re.fullmatch(r"bytes=(?:[0-9]{1,18}-[0-9]{0,18}|-[0-9]{1,18})", byte_range):
            raise HTTPException(416, "Khoảng dữ liệu không hợp lệ.")
        headers["Range"] = byte_range
    token = _token()
    for attempt in range(2):
        headers["Authorization"] = "Bearer " + token
        try:
            req = _client.build_request("GET", _FILES + "/" + file_id, params={"alt": "media"}, headers=headers)
            response = _client.send(req, stream=True)
        except httpx.HTTPError:
            raise HTTPException(502, "Chưa tải được video từ Drive.") from None
        if response.status_code in (200, 206):
            out = {k: response.headers[k] for k in ("content-length", "content-range") if k in response.headers}
            out["accept-ranges"] = "bytes"
            closed = False

            def close_upstream():
                nonlocal closed
                if closed:
                    return
                closed = True
                response.close()

            def body():
                try:
                    yield from response.iter_bytes(65536)
                finally:
                    close_upstream()

            return StreamingResponse(body(), media_type=mime, status_code=response.status_code,
                                     headers=out, background=BackgroundTask(close_upstream))
        response.close()
        if response.status_code == 401 and not attempt:
            token = _token(token)
        else:
            raise HTTPException(416 if response.status_code == 416 else 502, "Drive chưa phát được tệp này.")


def copy_to_mine(file_id: str) -> dict:
    """Copy a Drive file into the user's own 'sách của tôi' folder (full CRUD)."""
    info = get_file(file_id)
    if info["isFolder"]:
        raise HTTPException(400, "Chỉ sao chép từng sách.")
    token = _token()
    for attempt in range(2):
        try:
            response = _client.post(
                _FILES + "/" + _id(file_id) + "/copy",
                json={"name": info["name"], "parents": [MYBOOK_FOLDER]},
                headers={"Authorization": "Bearer " + token},
            )
            status = response.status_code
            if status == 401 and not attempt:
                token = _token(token)
                continue
            if status in (403, 404):
                raise HTTPException(404, "Không tìm thấy mục này hoặc chưa được chia sẻ.")
            if status in (429, 500, 502, 503, 504) and not attempt:
                time.sleep(0.6)
                continue
            response.raise_for_status()
            meta = response.json()
            break
        except httpx.HTTPError:
            raise HTTPException(502, "Chưa sao chép được. Vui lòng thử lại.") from None
    return {"id": meta["id"], "name": meta.get("name", info["name"]),
            "mimeType": meta.get("mimeType", info["mimeType"]),
            "size": meta.get("size", info["size"]), "isFolder": False}

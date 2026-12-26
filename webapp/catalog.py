"""Read-only catalogue for the family library and its Drive video backup."""
import base64
import json
import logging
import mimetypes
import os
import re
import threading
import time
import unicodedata
from functools import lru_cache
from pathlib import Path
from queue import Queue
from urllib.parse import urlsplit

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
_UPLOAD = "https://www.googleapis.com/upload/drive/v3/files"
_UPLOAD_CHUNK = 8 * 1024 * 1024
_LIMIT = 96 * 1024 * 1024
_TTL = 1800
TOKEN_URI = "https://oauth2.googleapis.com/token"
DATA = Path(os.getenv("ONG_DATA_DIR") or BASE)
TOKEN_FILE = DATA / "google-token.json"
AUTH_DEAD = "Phiên Google đã hết. Cần đăng nhập lại Google Drive."
DRIVE_SCOPE = "https://www.googleapis.com/auth/drive"
BOOK_EXTENSIONS = {
    "pdf", "epub", "mobi", "cbz", "xps", "png", "jpeg", "gif", "tiff", "bmp",
    "txt", "md", "html", "docx", "odt", "fb2",
    "prc", "azw", "azw3", "jpg", "tif", "htm", "xhtml",
}
LOGGER = logging.getLogger("ong.google")
_client = httpx.Client(timeout=httpx.Timeout(30, connect=8))
_auth_lock = threading.RLock()
_access = None
_expires = 0.0
_saved = None
_dead = None


@lru_cache(maxsize=1)
def playlists() -> list[dict]:
    """Local track order, titles and Drive folder IDs. Playback uses YouTube itself."""
    return _config("playlists")


def _read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


def _base_token() -> dict:
    if cloud:
        return dict(cloud)
    data = _read_json(BASE.parent / "token.json")
    if not isinstance(data, dict) or not data.get("client_id"):
        raise HTTPException(503, "Chưa cấu hình tài khoản Google. Cần chạy lại đăng nhập Google.")
    return data


def _load_saved() -> dict:
    global _saved
    with _auth_lock:
        if _saved is None:
            data = _base_token()
            runtime = _read_json(TOKEN_FILE)
            if isinstance(runtime, dict):
                for key in ("access_token", "refresh_token", "expires_at", "scope"):
                    if runtime.get(key):
                        data[key] = runtime[key]
            _saved = data
        return _saved


def _persist(data: dict) -> None:
    small = {key: data.get(key) for key in ("access_token", "refresh_token", "expires_at", "scope")
             if data.get(key) is not None}
    try:
        path = Path(TOKEN_FILE)
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps(small, ensure_ascii=False, indent=1), encoding="utf-8")
        try:
            os.chmod(temp, 0o600)
        except OSError:
            pass
        temp.replace(path)
    except OSError:
        LOGGER.warning("Không ghi được tệp token Google; token mới chỉ giữ trong bộ nhớ.")


def _refresh(data: dict) -> str:
    global _access, _expires, _dead
    fields = {key: data.get(key) for key in ("client_id", "client_secret", "refresh_token")}
    if not all(fields.values()):
        missing = ", ".join(key for key, value in fields.items() if not value)
        _dead = f"Chưa có đủ thông tin đăng nhập Google (thiếu {missing}). Cần đăng nhập lại Google Drive."
        raise HTTPException(401, _dead)
    try:
        response = _client.post(TOKEN_URI, data={**fields, "grant_type": "refresh_token"}, timeout=30)
    except httpx.HTTPError:
        LOGGER.warning("Không kết nối được Google để làm mới token.")
        raise HTTPException(503, "Chưa kết nối được Google. Vui lòng thử lại.") from None
    if response.status_code in (400, 401):
        error = ""
        try:
            error = str(response.json().get("error") or "")
        except (ValueError, AttributeError):
            pass
        _dead = f"{AUTH_DEAD} ({error})" if error else AUTH_DEAD
        LOGGER.warning("Google không chấp nhận refresh token (%s).", error or response.status_code)
        raise HTTPException(401, _dead) from None
    if response.status_code in (429, 500, 502, 503, 504):
        LOGGER.warning("Google tạm thời lỗi khi làm mới token (%s).", response.status_code)
        raise HTTPException(503, "Google đang bận. Vui lòng thử lại.")
    if response.status_code != 200:
        LOGGER.warning("Không làm mới được token Google (%s).", response.status_code)
        raise HTTPException(503, "Chưa làm mới được quyền Google. Vui lòng thử lại.")
    try:
        payload = response.json()
        token = str(payload["access_token"])
        expires_in = int(payload.get("expires_in", 3600))
    except (ValueError, KeyError, TypeError):
        LOGGER.warning("Google trả về dữ liệu làm mới token không hợp lệ.")
        raise HTTPException(503, "Google trả về dữ liệu không hợp lệ. Vui lòng thử lại.") from None
    data["access_token"] = token
    data["expires_at"] = time.time() + max(0, expires_in)
    if payload.get("refresh_token"):
        data["refresh_token"] = payload["refresh_token"]
    if payload.get("scope"):
        data["scope"] = payload["scope"]
    _access, _expires, _dead = token, data["expires_at"], None
    _persist(data)
    LOGGER.info("Đã làm mới token Google (còn %s giây).", expires_in)
    return token


def _token(rejected: str | None = None) -> str:
    """Refresh before expiry, and once more on 401. Persist the new token locally."""
    global _access, _expires
    with _auth_lock:
        data = _load_saved()
        if _dead:
            raise HTTPException(401, _dead)
        now = time.time()
        if _access and _access != rejected and _expires - 60 > now:
            return _access
        stored = data.get("access_token")
        try:
            expires = float(data.get("expires_at") or 0)
        except (TypeError, ValueError):
            expires = 0
        if stored and stored != rejected and expires - 60 > now:
            _access, _expires = stored, expires
            return stored
        return _refresh(data)


def check_token() -> tuple[bool, str | None]:
    """Verify the Google token is usable. Returns (ok, reason)."""
    try:
        token = _token()
        if not token:
            return False, "Không nhận được access_token từ Google."
        return True, None
    except HTTPException as error:
        return False, str(error.detail)


def _scope_can_write(scope) -> bool | None:
    if not scope:
        return None
    return DRIVE_SCOPE in str(scope).split()


def google_status() -> dict:
    try:
        _token()
    except HTTPException as error:
        data = _saved or {}
        return {"ok": False, "error": error.detail, "expiresIn": 0,
                "canWrite": _scope_can_write(data.get("scope"))}
    data = _saved or {}
    try:
        expires = float(data.get("expires_at") or 0)
    except (TypeError, ValueError):
        expires = 0
    return {"ok": True, "expiresIn": max(0, int(expires - time.time())) if expires else None,
            "canWrite": _scope_can_write(data.get("scope"))}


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


def _upload_error(response, fallback: str) -> None:
    status = response.status_code
    if status == 401:
        raise HTTPException(401, AUTH_DEAD)
    if status == 403:
        body = response.text[:2000]
        if "quotaExceeded" in body or "rateLimitExceeded" in body:
            raise HTTPException(429, "Google Drive đã hết lượt hôm nay. Vui lòng thử lại sau.")
        if any(key in body for key in ("insufficientPermissions", "insufficientFilePermissions",
                                       "accessNotConfigured")):
            raise HTTPException(403, "Tài khoản Google chưa có quyền ghi vào Drive. Cần cấp lại quyền đọc và ghi.")
        raise HTTPException(403, "Google Drive không cho phép thao tác này.")
    if status == 404:
        raise HTTPException(404, "Không tìm thấy mục này trên Google Drive.")
    if status in (429, 500, 502, 503, 504):
        raise HTTPException(502, "Google Drive đang bận. Vui lòng thử lại.")
    raise HTTPException(502, fallback)


def validate_book_name(name: str) -> str:
    name = re.sub(r"[\x00-\x1f\x7f]", "", str(name or "").replace("\\", "/").rsplit("/", 1)[-1]).strip()
    if not name:
        raise HTTPException(400, "Thiếu tên tệp.")
    stem, dot, ext = name.rpartition(".")
    if not dot or not stem.strip() or ext.lower() not in BOOK_EXTENSIONS:
        raise HTTPException(400, "Định dạng tệp này chưa đọc được trong app.")
    if len(name) > 240:
        name = stem[:240 - len(ext) - 1] + "." + ext
    return name


def _unique_name(name: str, items: list[dict]) -> str:
    taken = {item["name"].casefold() for item in items if not item.get("isFolder")}
    if name.casefold() not in taken:
        return name
    stem, ext = name.rsplit(".", 1) if "." in name else (name, "")
    for count in range(2, 1000):
        candidate = "%s (%d)%s" % (stem, count, "." + ext if ext else "")
        if candidate.casefold() not in taken:
            return candidate
    raise HTTPException(409, "Có quá nhiều tệp trùng tên trong Sách của tôi.")


def _upload_location(value: str) -> str:
    parts = urlsplit(value or "")
    if parts.scheme != "https" or not (parts.hostname or "").endswith("googleapis.com"):
        raise HTTPException(502, "Google Drive trả về địa chỉ tải lên không hợp lệ.")
    return value


def _inside_mine(file_id: str) -> bool:
    node = _id(file_id)
    seen = set()
    while node not in seen and len(seen) < 64:
        seen.add(node)
        meta = _request("/" + node, {"fields": "id,parents,trashed"})
        if meta.get("trashed"):
            return False
        parents = meta.get("parents") or []
        if MYBOOK_FOLDER in parents:
            return True
        if not parents:
            return False
        node = _id(parents[0])
    return False


def upload_to_mine(path: Path, name: str) -> dict:
    """Upload one book file into 'Sách của tôi' with a resumable Drive upload."""
    name = validate_book_name(name)
    size = Path(path).stat().st_size
    if not size:
        raise HTTPException(400, "Tệp rỗng.")
    if size > _LIMIT:
        raise HTTPException(413, "Tệp lớn hơn 96 MB. Hãy mở trên Google Drive.")
    _cache.pop(MYBOOK_FOLDER, None)
    name = _unique_name(name, _children(MYBOOK_FOLDER))
    mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
    token = _token()
    session = None
    for attempt in range(2):
        try:
            session = _client.post(
                _UPLOAD,
                params={"uploadType": "resumable", "fields": "id,name,mimeType,size"},
                headers={
                    "Authorization": "Bearer " + token,
                    "X-Upload-Content-Type": mime,
                    "X-Upload-Content-Length": str(size),
                },
                json={"name": name, "parents": [MYBOOK_FOLDER]},
                timeout=60,
            )
        except httpx.HTTPError:
            raise HTTPException(502, "Chưa kết nối được Google Drive. Vui lòng thử lại.") from None
        if session.status_code == 401 and not attempt:
            token = _token(token)
            continue
        break
    if session.status_code != 200:
        _upload_error(session, "Chưa bắt đầu được phiên tải lên Drive.")
    location = _upload_location(session.headers.get("location", ""))
    offset = 0
    meta = None
    with Path(path).open("rb") as stream:
        while offset < size:
            stream.seek(offset)
            chunk = stream.read(_UPLOAD_CHUNK)
            if not chunk:
                break
            end = offset + len(chunk) - 1
            response = None
            for attempt in range(4):
                try:
                    response = _client.put(
                        location,
                        content=chunk,
                        headers={
                            "Authorization": "Bearer " + token,
                            "Content-Type": mime,
                            "Content-Length": str(len(chunk)),
                            "Content-Range": "bytes %d-%d/%d" % (offset, end, size),
                        },
                        timeout=300,
                    )
                except httpx.HTTPError:
                    if attempt == 3:
                        raise HTTPException(502, "Mất kết nối khi tải sách lên Drive. Vui lòng thử lại.") from None
                    time.sleep(1.5 * (attempt + 1))
                    continue
                if response.status_code == 401 and attempt < 3:
                    token = _token(token)
                    continue
                if response.status_code in (429, 500, 502, 503, 504) and attempt < 3:
                    time.sleep(1.5 * (attempt + 1))
                    continue
                break
            if response.status_code == 308:
                found = re.search(r"bytes=0-(\d+)", response.headers.get("range", ""))
                offset = int(found.group(1)) + 1 if found else end + 1
                continue
            if response.status_code in (200, 201):
                meta = response.json()
                break
            _upload_error(response, "Chưa tải được sách lên Drive.")
    if not meta or not meta.get("id"):
        raise HTTPException(502, "Chưa tải xong sách lên Drive. Vui lòng thử lại.")
    _cache.pop(MYBOOK_FOLDER, None)
    result = {"id": meta["id"], "name": meta.get("name", name),
              "mimeType": meta.get("mimeType", mime), "size": meta.get("size", str(size)),
              "isFolder": False}
    LOGGER.info("Đã tải sách %r lên Sách của tôi (%s).", result["name"], result["id"])
    return result


def rename_in_mine(file_id: str, name: str) -> dict:
    file_id = _id(file_id)
    name = validate_book_name(name)
    info = get_file(file_id)
    if info["isFolder"]:
        raise HTTPException(400, "Chỉ đổi tên tệp sách.")
    if not _inside_mine(file_id):
        raise HTTPException(403, "Chỉ đổi tên được sách trong thư mục Sách của tôi.")
    token = _token()
    response = None
    for attempt in range(2):
        try:
            response = _client.patch(
                _FILES + "/" + file_id,
                params={"fields": "id,name,mimeType,size"},
                json={"name": name},
                headers={"Authorization": "Bearer " + token},
                timeout=30,
            )
        except httpx.HTTPError:
            raise HTTPException(502, "Chưa kết nối được Google Drive. Vui lòng thử lại.") from None
        if response.status_code == 401 and not attempt:
            token = _token(token)
            continue
        break
    if response.status_code != 200:
        _upload_error(response, "Chưa đổi tên được sách trên Drive.")
    meta = response.json()
    _cache.pop(MYBOOK_FOLDER, None)
    with _meta_lock:
        _metadata.pop(file_id, None)
    return {"id": file_id, "name": meta.get("name", name),
            "mimeType": meta.get("mimeType", info["mimeType"]),
            "size": meta.get("size", info.get("size")), "isFolder": False}


def delete_from_mine(file_id: str) -> None:
    file_id = _id(file_id)
    info = get_file(file_id)
    if info["isFolder"]:
        raise HTTPException(400, "Chỉ xóa từng tệp sách.")
    if not _inside_mine(file_id):
        raise HTTPException(403, "Chỉ xóa được sách trong thư mục Sách của tôi.")
    token = _token()
    response = None
    for attempt in range(2):
        try:
            response = _client.delete(
                _FILES + "/" + file_id,
                headers={"Authorization": "Bearer " + token},
                timeout=30,
            )
        except httpx.HTTPError:
            raise HTTPException(502, "Chưa kết nối được Google Drive. Vui lòng thử lại.") from None
        if response.status_code == 401 and not attempt:
            token = _token(token)
            continue
        break
    if response.status_code not in (200, 204):
        _upload_error(response, "Chưa xóa được sách trên Drive.")
    _cache.pop(MYBOOK_FOLDER, None)
    with _meta_lock:
        _metadata.pop(file_id, None)


def copy_to_mine(file_id: str) -> dict:
    """Copy a Drive file into the user's own 'sách của tôi' folder (full CRUD)."""
    info = get_file(file_id)
    if info["isFolder"]:
        raise HTTPException(400, "Chỉ sao chép từng sách.")
    file_id = _id(file_id)
    _cache.pop(MYBOOK_FOLDER, None)
    try:
        existing = _children(MYBOOK_FOLDER)
    except HTTPException:
        existing = []
    for item in existing:
        if item["name"] == info["name"] and (not info.get("size") or item.get("size") == info.get("size")):
            return item
    name = _unique_name(info["name"], existing)
    token = _token()
    meta = None
    for attempt in range(2):
        try:
            response = _client.post(
                _FILES + "/" + file_id + "/copy",
                params={"fields": "id,name,mimeType,size"},
                json={"name": name, "parents": [MYBOOK_FOLDER]},
                headers={"Authorization": "Bearer " + token},
                timeout=60,
            )
        except httpx.HTTPError:
            raise HTTPException(502, "Chưa sao chép được. Vui lòng thử lại.") from None
        if response.status_code == 401 and not attempt:
            token = _token(token)
            continue
        break
    if response.status_code != 200:
        _upload_error(response, "Chưa sao chép được sách vào Sách của tôi.")
    meta = response.json()
    _cache.pop(MYBOOK_FOLDER, None)
    return {"id": meta["id"], "name": meta.get("name", name),
            "mimeType": meta.get("mimeType", info["mimeType"]),
            "size": meta.get("size", info.get("size")), "isFolder": False}

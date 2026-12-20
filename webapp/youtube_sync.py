"""Đồng bộ danh sách phát với YouTube và xoá video khỏi danh sách phát."""
import json
import re
import time
from pathlib import Path
from threading import Lock

import httpx
from fastapi import HTTPException

import catalog
import refresh_playlists

BASE = Path(__file__).resolve().parent
LISTS = BASE / "playlists.json"
STATIC = BASE / "static" / "youtube.json"
API = "https://www.googleapis.com/youtube/v3"
_lock = Lock()
_deleted: dict[tuple[str, str], float] = {}
DELETE_GRACE = 120


def _still_deleted(playlist_id: str, video_id: str) -> bool:
    """YouTube may list a deleted item for a few seconds; ignore it meanwhile."""
    when = _deleted.get((playlist_id, video_id))
    if when is None:
        return False
    if time.time() - when < DELETE_GRACE:
        return True
    _deleted.pop((playlist_id, video_id), None)
    return False


def _public(lists: list[dict]) -> list[dict]:
    """Bản công khai cho trang tĩnh: bỏ thư mục Drive và bản dự phòng."""
    result = []
    for playlist in lists:
        items = []
        for item in playlist.get("items", []):
            entry = {"id": item["id"], "title": item["title"]}
            if "poster" in item:
                entry["poster"] = item["poster"]
            items.append(entry)
        entry = {"name": playlist["name"], "id": playlist["id"], "items": items}
        for key in ("cover", "hidden"):
            if key in playlist:
                entry[key] = playlist[key]
        result.append(entry)
    return result


def write_lists(lists: list[dict]) -> None:
    text = json.dumps(lists, ensure_ascii=False, indent=2)
    temp = LISTS.with_suffix(".tmp")
    temp.write_text(text, encoding="utf-8")
    temp.replace(LISTS)
    public = json.dumps(_public(lists), ensure_ascii=False, indent=2)
    temp = STATIC.with_suffix(".tmp")
    temp.write_text(public, encoding="utf-8")
    temp.replace(STATIC)
    catalog.playlists.cache_clear()


def _call(client, method, path, token, **kwargs):
    response = client.request(method, API + path, headers={"Authorization": "Bearer " + token}, **kwargs)
    if response.status_code == 401:
        token = catalog._token(token)
        response = client.request(method, API + path, headers={"Authorization": "Bearer " + token}, **kwargs)
    if response.status_code == 403:
        raise HTTPException(403, "Tài khoản YouTube chưa cho phép thao tác này. Hãy chạy lại yt_playlist.py auth.")
    return response


def sync() -> bool:
    """Đọc lại mọi danh sách phát từ YouTube. Trả về True nếu dữ liệu đổi."""
    with _lock:
        current = json.loads(LISTS.read_text(encoding="utf-8"))
        updated = json.loads(json.dumps(current))
        with httpx.Client(timeout=30) as client:
            now = time.time()
            for key, when in list(_deleted.items()):
                if now - when >= DELETE_GRACE:
                    _deleted.pop(key, None)
            for playlist in updated:
                tracks = refresh_playlists.tracks(playlist, client)
                if tracks:
                    playlist["items"] = [
                        item for item in tracks
                        if not _still_deleted(playlist["id"], item["id"])
                    ]
        refresh_playlists.attach_backups(updated)
        if updated == current:
            return False
        write_lists(updated)
        return True


def _playlist_item_id(client, playlist_id: str, video_id: str) -> str:
    token = catalog._token()
    params = {
        "part": "id,snippet",
        "playlistId": playlist_id,
        "maxResults": 50,
        "fields": "nextPageToken,items(id,snippet(resourceId/videoId))",
    }
    while True:
        response = _call(client, "GET", "/playlistItems", token, params=params)
        if response.status_code == 404:
            raise HTTPException(404, "Không tìm thấy danh sách phát trên YouTube.")
        response.raise_for_status()
        data = response.json()
        for entry in data.get("items", []):
            if entry.get("snippet", {}).get("resourceId", {}).get("videoId") == video_id:
                return entry["id"]
        if not data.get("nextPageToken"):
            raise HTTPException(404, "Video không còn trong danh sách phát này.")
        params["pageToken"] = data["nextPageToken"]


def delete_video(playlist_id: str, video_id: str) -> list[dict]:
    """Xoá một video khỏi danh sách phát trên YouTube và trong dữ liệu máy chủ."""
    if not re.fullmatch(r"[\w-]{10,128}", playlist_id) or not re.fullmatch(r"[\w-]{11}", video_id):
        raise HTTPException(400, "Mã danh sách hoặc mã video không hợp lệ.")
    with _lock:
        lists = json.loads(LISTS.read_text(encoding="utf-8"))
        playlist = next((p for p in lists if p["id"] == playlist_id), None)
        if not playlist:
            raise HTTPException(404, "Không tìm thấy danh sách phát.")
        if not any(item["id"] == video_id for item in playlist["items"]):
            raise HTTPException(404, "Video không còn trong danh sách phát này.")
        try:
            with httpx.Client(timeout=30) as client:
                item_id = _playlist_item_id(client, playlist_id, video_id)
                response = _call(client, "DELETE", "/playlistItems", catalog._token(), params={"id": item_id})
        except httpx.HTTPError:
            raise HTTPException(502, "YouTube chưa phản hồi. Hãy thử lại.") from None
        if response.status_code not in (200, 204):
            raise HTTPException(502, "YouTube chưa xoá được video. Hãy thử lại.")
        playlist["items"] = [item for item in playlist["items"] if item["id"] != video_id]
        _deleted[(playlist_id, video_id)] = time.time()
        write_lists(lists)
        return lists

"""Refresh titles and ordering for configured playlists without writing to YouTube."""
import json
import re
import sys
import unicodedata
from collections import defaultdict

import httpx
from fastapi import HTTPException

import catalog
import youtube_public

_DELETED_API_TITLES = {
    "deleted video",
    "private video",
    "video đã bị xóa",
    "video riêng tư",
}


def _oauth_http_error_message(error: httpx.HTTPStatusError) -> str:
    status = error.response.status_code
    api_message = ""
    try:
        body = error.response.json()
        if isinstance(body, dict):
            err = body.get("error")
            if isinstance(err, dict) and err.get("message"):
                api_message = str(err["message"]).strip()[:160]
            elif isinstance(err, str):
                api_message = err.strip()[:160]
    except ValueError:
        pass
    if api_message:
        return f"YouTube API từ chối xác thực OAuth (HTTP {status}: {api_message})"
    return f"YouTube API từ chối xác thực OAuth (HTTP {status})"


def tracks_oauth(playlist, client):
    """Đọc danh sách phát qua YouTube Data API v3 bằng token OAuth."""
    url = "https://www.googleapis.com/youtube/v3/playlistItems"
    params = {"part": "snippet", "playlistId": playlist["id"], "maxResults": 50,
              "fields": "nextPageToken,items(snippet(title,resourceId/videoId))"}
    art = {
        item["id"]: {k: item[k] for k in ("poster", "backup") if k in item}
        for item in playlist.get("items", [])
        if isinstance(item, dict) and item.get("id")
    }
    result = []
    token = catalog._token()
    while True:
        response = client.get(url, params=params, headers={"Authorization": "Bearer " + token})
        if response.status_code == 401:
            token = catalog._token(token)
            response = client.get(url, params=params, headers={"Authorization": "Bearer " + token})
        response.raise_for_status()
        data = response.json()
        for entry in data.get("items", []):
            snippet = entry["snippet"]
            video_id = snippet["resourceId"]["videoId"]
            title = str(snippet.get("title") or "").replace("\u00a0", " ").strip()
            if (not re.fullmatch(r"[\w-]{11}", video_id)
                    or title.casefold() in _DELETED_API_TITLES):
                continue
            item = {"id": video_id, "title": title}
            if video_id in art:
                item.update(art[video_id])
            result.append(item)
        if not data.get("nextPageToken"):
            return result
        params["pageToken"] = data["nextPageToken"]


def tracks_with_mode(playlist, client, *, allow_public_fallback: bool = True,
                     oauth_disabled_reason: str | None = None) -> tuple[list[dict], str, str | None]:
    """Đọc playlist, ưu tiên OAuth và tự chuyển sang đọc công khai nếu OAuth lỗi.

    Trả về (tracks, mode, oauth_error) với mode là "oauth" hoặc "public".
    """
    oauth_error = oauth_disabled_reason
    if oauth_error is None:
        try:
            return tracks_oauth(playlist, client), "oauth", None
        except HTTPException as error:
            oauth_error = catalog._token_error or str(error.detail)
        except httpx.HTTPStatusError as error:
            if error.response.status_code not in (401, 403):
                raise
            oauth_error = _oauth_http_error_message(error)
        if not allow_public_fallback:
            raise HTTPException(503, f"Cần kết nối lại tài khoản Google Drive ({oauth_error}).")

    try:
        items = youtube_public.fetch_playlist(playlist, client)
        return items, "public", oauth_error
    except httpx.HTTPStatusError as error:
        if error.response.status_code == 404:
            raise
        if oauth_error:
            raise RuntimeError(
                f"OAuth lỗi ({oauth_error}); đọc công khai YouTube cũng thất bại ({error})"
            ) from None
        raise
    except youtube_public.PrivatePlaylistError:
        raise
    except Exception as public_error:
        if oauth_error:
            raise RuntimeError(
                f"OAuth lỗi ({oauth_error}); đọc công khai YouTube cũng thất bại ({public_error})"
            ) from None
        raise


def tracks(playlist, client, *, allow_public_fallback: bool = True):
    """Đọc bài trong playlist (tự chuyển sang đọc công khai nếu token OAuth hết hạn)."""
    items, _, _ = tracks_with_mode(playlist, client, allow_public_fallback=allow_public_fallback)
    return items


def attach_backups(lists):
    """Pair only unambiguous, exact normalized titles with local Drive inventory."""
    path = catalog.BASE.parent / "drive_map.json"
    if not path.exists():
        return

    def normalized(title):
        return re.sub(r"[\W_]", "", unicodedata.normalize("NFD", title.casefold()))

    candidates = defaultdict(set)
    for path, item in json.loads(path.read_text(encoding="utf-8")).items():
        name = path.split("|")[-1]
        title = re.sub(r"(?:\s*- YouTube|\s*\(\d+\))?\.(mp4|mp3|avi|m4a|mkv|webm)$", "", name, flags=re.I)
        if title != name and re.fullmatch(r"[A-Za-z0-9_-]{10,128}", item.get("id", "")):
            candidates[normalized(title)].add(item["id"])
    for playlist in lists:
        for video in playlist["items"]:
            key = normalized(video["title"])
            if len(key) >= 12 and len(candidates[key]) == 1:
                video.setdefault("backup", next(iter(candidates[key])))


if __name__ == "__main__":
    path = catalog.BASE / "playlists.json"
    lists = json.loads(path.read_text(encoding="utf-8"))
    oauth_disabled_reason = None
    warned = False
    with httpx.Client(timeout=30) as client:
        for playlist in lists:
            updated, mode, oauth_error = tracks_with_mode(
                playlist,
                client,
                allow_public_fallback=True,
                oauth_disabled_reason=oauth_disabled_reason,
            )
            if oauth_error and not warned:
                print(f"CẢNH BÁO OAuth: {oauth_error}. Đã chuyển sang đọc playlist công khai trực tiếp từ YouTube.",
                      file=sys.stderr)
                warned = True
                oauth_disabled_reason = oauth_error
            if not updated:
                raise SystemExit("Empty playlist. Old data kept.")
            playlist["items"] = updated
    attach_backups(lists)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(lists, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)
    mode_label = "công khai YouTube" if oauth_disabled_reason else "OAuth"
    print(len(lists), "playlists,", sum(len(p["items"]) for p in lists), "videos", f"({mode_label})")

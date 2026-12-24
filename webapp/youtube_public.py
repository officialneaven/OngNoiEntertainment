"""Đọc danh sách phát YouTube công khai trực tiếp mà không cần OAuth hay API key."""
import json
import re
import time
import unicodedata

import httpx

PLAYLIST_URL = "https://www.youtube.com/playlist"
BROWSE_URL = "https://www.youtube.com/youtubei/v1/browse"
OEMBED_URL = "https://www.youtube.com/oembed"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9,vi;q=0.8",
    "Cookie": "SOCS=CAI; CONSENT=YES+cb.20210328-17-p0.en+FX+419",
}

_DATA_MARKERS = (
    "var ytInitialData = ",
    'window["ytInitialData"] = ',
    "ytInitialData = ",
)

_DELETED_TITLES = {
    "deleted video",
    "[deleted video]",
    "private video",
    "[private video]",
    "video đã bị xóa",
    "[video đã bị xóa]",
    "video riêng tư",
    "[video riêng tư]",
}

_NOT_EXIST_MARKERS = (
    "this playlist does not exist",
    "the playlist does not exist",
    "playlist does not exist",
    "this playlist has been deleted",
    "danh sách phát này không tồn tại",
    "danh sách phát không tồn tại",
    "danh sách phát này đã bị xóa",
    "danh sách phát này không còn tồn tại",
)

_PRIVATE_MARKERS = (
    "this playlist is private",
    "playlist is private",
    "danh sách phát này ở chế độ riêng tư",
    "danh sách phát ở chế độ riêng tư",
    "danh sách phát này là riêng tư",
)

_UNAVAILABLE_HIDDEN_MARKERS = (
    "unavailable video",
    "unavailable videos",
    "is hidden",
    "are hidden",
    "không khả dụng",
    "không có sẵn",
    "bị ẩn",
    "video không phát được",
)

_CONSENT_MARKERS = (
    "before you continue to youtube",
    "trước khi tiếp tục với youtube",
    "consent.youtube.com",
    "not a bot",
)

_GEO_BLOCKED_MARKERS = (
    "not made this video available in your country",
    "không khả dụng ở quốc gia",
    "không có sẵn ở quốc gia",
    "chặn ở quốc gia",
)


class PrivatePlaylistError(RuntimeError):
    """Playlist để riêng tư trên YouTube (không phải đã xoá, cần OAuth để đọc)."""


def _normalize(text: str) -> str:
    folded = unicodedata.normalize("NFC", str(text or "")).casefold()
    return " ".join(folded.split())


def _text(node) -> str:
    if isinstance(node, str):
        return node.replace("\u00a0", " ").strip()
    if not isinstance(node, dict):
        return ""
    if "simpleText" in node and isinstance(node["simpleText"], str):
        return node["simpleText"].replace("\u00a0", " ").strip()
    if "content" in node and isinstance(node["content"], str):
        return node["content"].replace("\u00a0", " ").strip()
    runs = node.get("runs")
    if isinstance(runs, list):
        parts = [str(run.get("text") or "") for run in runs if isinstance(run, dict)]
        return "".join(parts).replace("\u00a0", " ").strip()
    return ""


def extract_yt_initial_data(html: str) -> dict | None:
    """Trích JSON ytInitialData từ trang HTML của YouTube."""
    decoder = json.JSONDecoder()
    for marker in _DATA_MARKERS:
        start = 0
        while True:
            idx = html.find(marker, start)
            if idx == -1:
                break
            pos = idx + len(marker)
            while pos < len(html) and html[pos] in " \t\r\n":
                pos += 1
            if pos < len(html) and html[pos] == "{":
                try:
                    data, _ = decoder.raw_decode(html, pos)
                    if isinstance(data, dict):
                        return data
                except ValueError:
                    pass
            start = idx + len(marker)
    return None


def extract_innertube_config(html: str) -> dict:
    """Lấy INNERTUBE_API_KEY và clientVersion từ HTML để phân trang nếu cần."""
    key_match = re.search(r'"INNERTUBE_API_KEY"\s*:\s*"([^"]+)"', html)
    ver_match = re.search(r'"INNERTUBE_CLIENT_VERSION"\s*:\s*"([^"]+)"', html)
    visitor_match = re.search(r'"VISITOR_DATA"\s*:\s*"([^"]+)"', html)
    return {
        "api_key": key_match.group(1) if key_match else "",
        "client_version": ver_match.group(1) if ver_match else "2.20241201.00.00",
        "visitor_data": visitor_match.group(1) if visitor_match else "",
    }


def _html_title(html: str) -> str:
    match = re.search(r"<title[^>]*>(.*?)</title>", html, flags=re.I | re.S)
    return match.group(1).strip() if match else ""


def _collect_alert_texts(node, out: list[str]) -> None:
    """Gom nội dung các thông báo (alerts / alertRenderer / messageRenderer) trong ytInitialData."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key in ("alertRenderer", "alertWithButtonRenderer", "messageRenderer", "backgroundPromoRenderer") and isinstance(value, dict):
                for subkey in ("text", "title", "subtitle", "reason"):
                    text = _text(value.get(subkey))
                    if text:
                        out.append(text)
                if isinstance(value.get("body"), dict):
                    text = _text(value["body"].get("text"))
                    if text:
                        out.append(text)
            elif key == "alerts" and isinstance(value, list):
                for item in value:
                    _collect_alert_texts(item, out)
            elif key in ("contents", "header", "metadata", "sidebar") and isinstance(value, (dict, list)):
                _collect_alert_texts(value, out)
    elif isinstance(node, list):
        for item in node:
            _collect_alert_texts(item, out)


def _parse_video_count(text: str) -> int | None:
    match = re.search(r"(\d[\d.,]*)\s*(?:videos?|bài)", text or "", flags=re.I)
    if not match:
        return None
    digits = re.sub(r"[^\d]", "", match.group(1))
    return int(digits) if digits else None


def _extract_reported_count(data: dict) -> int | None:
    """Đọc tổng số video YouTube hiển thị trên trang playlist (nếu có)."""
    candidates: list[str] = []

    def scan(node):
        if isinstance(node, dict):
            for key, value in node.items():
                if key in ("numVideosText", "videoCountText"):
                    text = _text(value)
                    if text:
                        candidates.append(text)
                elif key in ("contentMetadataViewModel", "metadataRows", "metadataParts",
                             "playlistSidebarRenderer", "stats", "byline"):
                    if isinstance(value, list):
                        for part in value:
                            if isinstance(part, dict) and "text" in part:
                                t = _text(part["text"])
                                if t:
                                    candidates.append(t)
                            else:
                                scan(part)
                    else:
                        scan(value)
                elif key in ("playlistHeaderRenderer", "pageHeaderRenderer", "pageHeaderViewModel", "header", "sidebar"):
                    scan(value)
        elif isinstance(node, list):
            for item in node:
                scan(item)

    scan(data.get("header"))
    scan(data.get("sidebar"))
    for text in candidates:
        count = _parse_video_count(text)
        if count is not None:
            return count
    return None


def _parse_video_renderer(renderer: dict) -> dict | None:
    video_id = str(renderer.get("videoId") or "").strip()
    if not re.fullmatch(r"[\w-]{11}", video_id):
        return None
    title = _text(renderer.get("title"))
    if not title or _normalize(title) in _DELETED_TITLES:
        return None
    return {"id": video_id, "title": title}


def _parse_lockup_view_model(model: dict) -> dict | None:
    """Định dạng playlist mới của YouTube (2025–2026): lockupViewModel."""
    content_type = str(model.get("contentType") or "").strip()
    if content_type and content_type != "LOCKUP_CONTENT_TYPE_VIDEO":
        return None
    video_id = str(model.get("contentId") or "").strip()
    if not re.fullmatch(r"[\w-]{11}", video_id):
        watch_ep = (
            model.get("rendererContext", {})
            .get("commandContext", {})
            .get("onTap", {})
            .get("innertubeCommand", {})
            .get("watchEndpoint", {})
        )
        if isinstance(watch_ep, dict):
            video_id = str(watch_ep.get("videoId") or "").strip()
    if not re.fullmatch(r"[\w-]{11}", video_id):
        return None
    meta_title = model.get("metadata", {}).get("lockupMetadataViewModel", {}).get("title")
    if isinstance(meta_title, dict) and isinstance(meta_title.get("runs"), list) and meta_title["runs"]:
        parts = [str(run.get("text") or "") for run in meta_title["runs"] if isinstance(run, dict)]
        title = "".join(parts).replace("\u00a0", " ").strip()
    else:
        title = _text(meta_title)
    if not title or _normalize(title) in _DELETED_TITLES:
        return None
    return {"id": video_id, "title": title}


def _consume_items(items: list, videos: list[dict], continuations: list[str]) -> bool:
    found = False
    for entry in items:
        if not isinstance(entry, dict):
            continue
        video_node = entry.get("playlistVideoRenderer")
        if isinstance(video_node, dict):
            found = True
            parsed = _parse_video_renderer(video_node)
            if parsed:
                videos.append(parsed)
        lockup_node = entry.get("lockupViewModel")
        if isinstance(lockup_node, dict):
            found = True
            parsed = _parse_lockup_view_model(lockup_node)
            if parsed:
                videos.append(parsed)
        cont_node = entry.get("continuationItemRenderer")
        if isinstance(cont_node, dict):
            token = (
                cont_node.get("continuationEndpoint", {})
                .get("continuationCommand", {})
                .get("token")
            )
            if isinstance(token, str) and token:
                continuations.append(token)
    return found


def _extract_playlist_list(data: dict) -> tuple[list[dict], list[str], bool]:
    """Đọc danh sách video từ nội dung chính của playlist YouTube (hỗ trợ cả playlistVideoRenderer và lockupViewModel)."""
    videos: list[dict] = []
    continuations: list[str] = []
    found = False

    def consume_container(container: dict) -> None:
        nonlocal found
        contents = container.get("contents")
        if isinstance(contents, list):
            if _consume_items(contents, videos, continuations):
                found = True

    def walk_main(node) -> None:
        nonlocal found
        if isinstance(node, dict):
            if "playlistVideoListRenderer" in node and isinstance(node["playlistVideoListRenderer"], dict):
                consume_container(node["playlistVideoListRenderer"])
                return
            if "itemSectionRenderer" in node and isinstance(node["itemSectionRenderer"], dict):
                before = len(videos)
                consume_container(node["itemSectionRenderer"])
                if len(videos) == before:
                    walk_main(node["itemSectionRenderer"].get("contents"))
                return
            if "sectionListRenderer" in node and isinstance(node["sectionListRenderer"], dict):
                sec_contents = node["sectionListRenderer"].get("contents")
                if isinstance(sec_contents, list):
                    if _consume_items(sec_contents, videos, continuations):
                        found = True
                    for item in sec_contents:
                        walk_main(item)
                return
            for key in ("contents", "tabs", "tabRenderer", "content",
                        "twoColumnBrowseResultsRenderer", "singleColumnBrowseResultsRenderer",
                        "continuationItems"):
                if key in node:
                    walk_main(node[key])
        elif isinstance(node, list):
            for item in node:
                walk_main(item)

    walk_main(data.get("contents"))
    for action in data.get("onResponseReceivedActions") or []:
        if isinstance(action, dict):
            appended = action.get("appendContinuationItemsAction")
            if isinstance(appended, dict):
                items = appended.get("continuationItems")
                if isinstance(items, list):
                    if _consume_items(items, videos, continuations):
                        found = True
    return videos, continuations, found


def _fetch_continuation(client: httpx.Client, token: str, cfg: dict, seen: set[str]) -> tuple[list[dict], str | None]:
    """Tải trang tiếp theo của playlist dài qua youtubei/v1/browse."""
    api_key = cfg.get("api_key")
    if not api_key or not token or token in seen:
        return [], None
    seen.add(token)
    context = {
        "client": {
            "clientName": "WEB",
            "clientVersion": cfg.get("client_version") or "2.20241201.00.00",
            "hl": "vi",
            "gl": "VN",
        }
    }
    if cfg.get("visitor_data"):
        context["client"]["visitorData"] = cfg["visitor_data"]
    headers = {**HEADERS, "Content-Type": "application/json"}
    if cfg.get("visitor_data"):
        headers["X-Goog-Visitor-Id"] = cfg["visitor_data"]
    response = client.post(
        BROWSE_URL,
        params={"key": api_key},
        json={"context": context, "continuation": token},
        headers=headers,
    )
    response.raise_for_status()
    data = response.json()
    videos, continuations, _ = _extract_playlist_list(data)
    return videos, (continuations[0] if continuations else None)


def _playlist_not_found(playlist_id: str, detail: str) -> httpx.HTTPStatusError:
    request = httpx.Request("GET", PLAYLIST_URL, params={"list": playlist_id})
    response = httpx.Response(404, request=request, text=detail)
    return httpx.HTTPStatusError(
        f"Playlist YouTube không tồn tại ({playlist_id}): {detail}",
        request=request,
        response=response,
    )


def _video_still_exists(video_id: str, client: httpx.Client) -> bool:
    """Kiểm tra nhanh qua oEmbed xem video có còn tồn tại trên YouTube hay chỉ bị chặn vùng."""
    params = {"url": f"https://www.youtube.com/watch?v={video_id}", "format": "json"}
    try:
        response = client.get(OEMBED_URL, params=params, headers=HEADERS)
        if response.status_code in (403, 429):
            response = client.get(OEMBED_URL, params=params, headers={"Cookie": HEADERS["Cookie"]})
    except httpx.HTTPError:
        return True
    if response.status_code in (403, 429) or response.status_code >= 500:
        # Bị giới hạn tạm thời trên runner — giữ video cũ an toàn, không xoá nhầm.
        return True
    if response.status_code == 200:
        try:
            body = response.json()
            if isinstance(body, dict) and body.get("title"):
                return True
        except ValueError:
            return False
        return False
    if response.status_code == 401:
        text = response.text or ""
        if any(marker in _normalize(text) for marker in _GEO_BLOCKED_MARKERS):
            return True
        try:
            body = response.json()
            if isinstance(body, dict) and body.get("title"):
                return True
        except ValueError:
            pass
    return False


def _restore_region_hidden_items(old_items: list[dict], new_items: list[dict], client: httpx.Client) -> list[dict]:
    """Giữ lại video cũ bị YouTube ẩn trên IP chạy script (chặn vùng), vẫn đặt đúng vị trí."""
    restored = list(new_items)
    new_ids = {item["id"] for item in restored}
    missing = [
        (idx, item)
        for idx, item in enumerate(old_items)
        if isinstance(item, dict) and item.get("id") and item["id"] not in new_ids
    ]
    for orig_idx, old_item in missing:
        if not _video_still_exists(old_item["id"], client):
            continue
        insert_at = None
        for next_item in old_items[orig_idx + 1:]:
            next_id = next_item.get("id") if isinstance(next_item, dict) else None
            if next_id:
                for pos, cur in enumerate(restored):
                    if cur["id"] == next_id:
                        insert_at = pos
                        break
                if insert_at is not None:
                    break
        if insert_at is None:
            restored.append(dict(old_item))
        else:
            restored.insert(insert_at, dict(old_item))
    return restored


def _get_playlist_page(playlist_id: str, client: httpx.Client) -> tuple[httpx.Response, str, str, str, dict | None]:
    last = None
    for attempt in range(2):
        if attempt:
            time.sleep(1.0)
        response = client.get(
            PLAYLIST_URL,
            params={"list": playlist_id, "hl": "en", "gl": "VN"},
            headers=HEADERS,
            follow_redirects=True,
        )
        response.raise_for_status()
        html = response.text or ""
        title = _html_title(html)
        final_url = str(response.url)
        data = extract_yt_initial_data(html)
        last = (response, html, title, final_url, data)
        if isinstance(data, dict) or "consent.youtube.com" in final_url:
            return last
    return last


def fetch_playlist_details(playlist: dict, client: httpx.Client) -> dict:
    """Đọc playlist công khai từ YouTube.

    Trả về dict: {items, has_hidden_unavailable, reported_count}.
    """
    playlist_id = playlist["id"]
    response, html, title, final_url, data = _get_playlist_page(playlist_id, client)

    if "consent.youtube.com" in final_url or any(m in _normalize(title) for m in _CONSENT_MARKERS):
        raise RuntimeError(f"YouTube trả trang xác nhận consent/bot thay vì playlist ({playlist_id}, title={title!r}).")

    alerts: list[str] = []
    if isinstance(data, dict):
        _collect_alert_texts(data, alerts)

    combined = _normalize(" | ".join([title, *alerts]))

    if any(marker in combined for marker in _NOT_EXIST_MARKERS):
        raise _playlist_not_found(playlist_id, " | ".join(alerts) or title)

    if any(marker in combined for marker in _PRIVATE_MARKERS):
        raise PrivatePlaylistError("playlist ở chế độ riêng tư, giữ dữ liệu cũ")

    if not isinstance(data, dict):
        if any(m in _normalize(html[:4000]) for m in _CONSENT_MARKERS):
            raise RuntimeError(f"YouTube chặn truy cập tự động khi đọc playlist ({playlist_id}, title={title!r}).")
        raise RuntimeError(
            f"Không tìm thấy ytInitialData của playlist YouTube ({playlist_id}, status={response.status_code}, title={title!r}, len={len(html)})."
        )

    videos, continuations, found_list = _extract_playlist_list(data)
    reported_count = _extract_reported_count(data)
    has_hidden_unavailable = any(marker in combined for marker in _UNAVAILABLE_HIDDEN_MARKERS)
    if reported_count is not None and reported_count > len(videos):
        has_hidden_unavailable = True

    if continuations:
        cfg = extract_innertube_config(html)
        seen_tokens: set[str] = set()
        token = continuations[0]
        pages = 0
        while token and pages < 25:
            pages += 1
            more, next_token = _fetch_continuation(client, token, cfg, seen_tokens)
            if not more:
                break
            videos.extend(more)
            token = next_token

    has_playlist_meta = bool(
        (data.get("header") and isinstance(data.get("header"), dict))
        or (isinstance(data.get("metadata"), dict) and data["metadata"].get("playlistMetadataRenderer"))
    )
    if not found_list and not has_playlist_meta and not videos:
        raise RuntimeError(f"Không đọc được cấu trúc playlist YouTube ({playlist_id}).")

    return {
        "items": videos,
        "has_hidden_unavailable": has_hidden_unavailable,
        "reported_count": reported_count,
    }


def fetch_playlist(playlist: dict, client: httpx.Client) -> list[dict]:
    """Đọc danh sách bài của một playlist công khai YouTube, giữ poster/backup và video bị chặn vùng."""
    details = fetch_playlist_details(playlist, client)
    items = list(details["items"])
    old_items = playlist.get("items", [])

    art = {
        item["id"]: {k: item[k] for k in ("poster", "backup") if k in item}
        for item in old_items
        if isinstance(item, dict) and item.get("id")
    }
    for item in items:
        if item["id"] in art:
            item.update(art[item["id"]])

    if items and old_items:
        scraped_ids = {item["id"] for item in items}
        has_missing_old = any(
            isinstance(item, dict) and item.get("id") and item["id"] not in scraped_ids
            for item in old_items
        )
        if has_missing_old and details["has_hidden_unavailable"]:
            items = _restore_region_hidden_items(old_items, items, client)

    return items

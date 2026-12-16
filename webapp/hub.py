"""Tin mới cho trang Khám phá. Đọc RSS công khai, gom và làm sạch tiêu đề."""
import re
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from email.utils import parsedate_to_datetime
from html import unescape

import httpx
from fastapi import HTTPException

SOURCES = (
    ("Thời sự", "https://vnexpress.net/rss/thoi-su.rss"),
    ("Kinh doanh", "https://vnexpress.net/rss/kinh-doanh.rss"),
    ("Giải trí", "https://vnexpress.net/rss/giai-tri.rss"),
    ("Thể thao", "https://vnexpress.net/rss/the-thao.rss"),
    ("Sức khỏe", "https://vnexpress.net/rss/suc-khoe.rss"),
    ("Đời sống", "https://vnexpress.net/rss/doi-song.rss"),
)
_client = httpx.Client(timeout=httpx.Timeout(8, connect=4), headers={"User-Agent": "GocCuaOng/1.0"})
_cache = {}
_TTL = 600


def _text(value: str) -> str:
    return unescape(re.sub(r"<[^>]+>", " ", value or "")).strip()


def _image(description: str) -> str:
    match = re.search(r'<img[^>]+src="([^"]+)"', description or "")
    return match.group(1) if match else ""


def _feed(source: tuple[str, str]) -> list[dict]:
    name, url = source
    try:
        response = _client.get(url)
        response.raise_for_status()
        root = ET.fromstring(response.content)
    except (httpx.HTTPError, ET.ParseError, ValueError):
        return []
    items = []
    for node in root.iter("item"):
        title = _text(node.findtext("title"))
        link = (node.findtext("link") or "").strip()
        if not title or not link.startswith(("http://", "https://")):
            continue
        description = node.findtext("description") or ""
        try:
            date = parsedate_to_datetime(node.findtext("pubDate") or "").timestamp()
        except (TypeError, ValueError):
            date = 0
        items.append({
            "title": title,
            "link": link,
            "source": "VnExpress",
            "category": name,
            "time": date,
            "image": _image(description),
        })
        if len(items) >= 4:
            break
    return items


def news() -> list[dict]:
    now = time.time()
    hit = _cache.get("news")
    if hit and hit[0] > now:
        return hit[1]
    with ThreadPoolExecutor(max_workers=len(SOURCES)) as pool:
        groups = list(pool.map(_feed, SOURCES))
    result = [item for group in groups for item in group]
    if not result:
        raise HTTPException(502, "Chưa tải được tin mới.")
    _cache["news"] = (now + _TTL, result)
    return result

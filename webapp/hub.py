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
    ("VnExpress", "https://vnexpress.net/rss/tin-moi-nhat.rss"),
    ("Thanh Niên", "https://thanhnien.vn/rss/home.rss"),
    ("Dân Trí", "https://dantri.com.vn/rss/home.rss"),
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
            "source": name,
            "time": date,
            "image": _image(description),
        })
        if len(items) >= 8:
            break
    return items


def news() -> list[dict]:
    now = time.time()
    hit = _cache.get("news")
    if hit and hit[0] > now:
        return hit[1]
    with ThreadPoolExecutor(max_workers=len(SOURCES)) as pool:
        items = [item for group in pool.map(_feed, SOURCES) for item in group]
    if not items:
        raise HTTPException(502, "Chưa tải được tin mới.")
    items.sort(key=lambda item: item["time"], reverse=True)
    result = items[:24]
    _cache["news"] = (now + _TTL, result)
    return result

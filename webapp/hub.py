"""Tin mới cho trang Khám phá. Đọc RSS công khai, gom và làm sạch tiêu đề."""
import re
import time
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html import unescape

import httpx
from fastapi import HTTPException

TOPICS = (
    ("Thời sự", "thoi-su"), ("Kinh doanh", "kinh-doanh"),
    ("Giải trí", "giai-tri"), ("Thể thao", "the-thao"),
    ("Sức khỏe", "suc-khoe"), ("Đời sống", "doi-song"),
)
SOURCES = [
    (paper, category, f"https://{host}/rss/{slug}.rss")
    for paper, host in (("VnExpress", "vnexpress.net"), ("Dân trí", "dantri.com.vn"))
    for category, slug in TOPICS
] + [("Quân đội nhân dân", "Quốc phòng", "https://www.qdnd.vn/rss/cate/quoc-phong-an-ninh-3424.rss")]
VIETNAM = timezone(timedelta(hours=7))
_client = httpx.Client(timeout=httpx.Timeout(8, connect=4), headers={"User-Agent": "GocCuaOng/1.0"},
                       follow_redirects=True, max_redirects=3)
_cache = {}
_TTL = 600


def _text(value: str) -> str:
    return unescape(re.sub(r"<[^>]+>", " ", value or "")).strip()


def _image(description: str) -> str:
    match = re.search(r'<img[^>]+src="([^"]+)"', description or "")
    return match.group(1) if match else ""


def _feed(source: tuple[str, str, str]) -> list[dict]:
    paper, name, url = source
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
            published = parsedate_to_datetime(node.findtext("pubDate") or "")
            if published.tzinfo is None:
                published = published.replace(tzinfo=VIETNAM)
            date = published.timestamp()
        except (TypeError, ValueError, OverflowError, OSError):
            continue
        items.append({
            "title": title,
            "link": link,
            "source": paper,
            "category": name,
            "time": date,
            "image": _image(description),
        })
    return items


def news() -> list[dict]:
    now = time.time()
    today = datetime.fromtimestamp(now, VIETNAM).replace(hour=0, minute=0, second=0, microsecond=0)
    start = (today - timedelta(days=1)).timestamp()
    expires, cached = _cache.get("news", (0, []))
    # Keep yesterday's items when the publisher rotates a busy feed.
    items = {item["link"]: item for item in cached if item["time"] >= start}
    if expires > now and items:
        return list(items.values())
    with ThreadPoolExecutor(max_workers=len(SOURCES)) as pool:
        for group in pool.map(_feed, SOURCES):
            for item in group:
                if start <= item["time"] <= now:
                    items[item["link"]] = item
    result = sorted(items.values(), key=lambda item: item["time"], reverse=True)
    if not result:
        raise HTTPException(502, "Chưa tải được tin mới.")
    _cache["news"] = (now + _TTL, result)
    return result

"""Chapter positions use the existing reader's page numbers and plain-text offsets."""
from functools import lru_cache
import re
import unicodedata

from reader import _open, _page_text, _LOCK, _TEXT_FORMATS, _ALIASES, _MAX_BOOK

_WORDS = "nhất một hai ba tư bốn năm nhăm lăm sáu bảy tám chín mười mươi mốt trăm lẻ linh nghìn ngàn"
_NUMBER = rf"(?:{_WORDS.replace(' ', '|')})"
_HEADING = re.compile(
    rf"^[ \t]*(?:#{{1,6}}[ \t]+)?(?P<name>chương|hồi|phần|quyển|chapter|part)[ \t]+"
    rf"(?:thứ[ \t]+)?(?P<num>\d{{1,5}}|[ivxlcdm]{{1,12}}|{_NUMBER}(?:[ \t]+{_NUMBER}){{0,8}})"
    rf"(?P<suffix>[ \t]*(?:[.:\-–—)][ \t]*.{{0,150}})?)$",
    re.I | re.M,
)
_STORY = re.compile(r"^(\d{1,4})[.)]\s+(.+)")
_LIMIT = 3000


def _tidy(title):
    return " ".join(unicodedata.normalize("NFC", title).split())[:180]


def _roman(n):
    if not 0 < n < 4000:
        return str(n)
    digits = ""
    for amount, symbol in [(1000,"M"),(900,"CM"),(500,"D"),(400,"CD"),(100,"C"),(90,"XC"),
                           (50,"L"),(40,"XL"),(10,"X"),(9,"IX"),(5,"V"),(4,"IV"),(1,"I")]:
        count, n = divmod(n, amount)
        digits += symbol * count
    return digits


def _ordinal(num):
    if num.isdecimal():
        return int(num)
    units = dict(zip("một hai ba bốn năm sáu bảy tám chín".split(), range(1,10)))
    units.update(nhất=1, mốt=1, tư=4, nhăm=5, lăm=5)
    value = digit = 0
    for word in num.lower().split():
        if word in units:
            digit = units[word]
        elif word in ("trăm", "mươi", "mười", "nghìn", "ngàn"):
            value += (digit or 1) * {"trăm":100, "nghìn":1000, "ngàn":1000}.get(word,10)
            digit = 0
        elif word not in ("lẻ","linh"):
            return None
    return value + digit


def _heading(match, text):
    """Use a short line following a heading as its caption when available."""
    name = match["name"].capitalize()
    num = match["num"]
    number = _ordinal(num)
    label = name + " " + (_roman(number) if number else num.upper())
    title = match["suffix"].strip(" \t.:)—–-")
    if not title:
        tail = text[match.end():match.end()+180].lstrip()
        first = tail.partition("\n")[0].strip()
        if 3 < len(first) <= 95 and not _HEADING.fullmatch(first):
            title = first.rstrip(",")
    return {"label":label, "title":_tidy(title), "start":match.start(), "number":number}


def _toc(book, count):
    try:
        with _LOCK:
            outline = book.get_toc()
    except Exception:
        return []
    return [{"title":_tidy(title), "page":number-1, "start":0}
            for _,title,number in outline[:_LIMIT] if 1 <= number <= count and title.strip()]


def _spine(book, outline, size):
    """Some EPUB tables of contents stop early. Inspect the start of every spine item."""
    entries = {entry["page"]:entry for entry in outline}
    for section in range(min(size, _LIMIT)):
        with _LOCK:
            page = book.page_number_from_location((section, 0))
            if page < 0 or page in entries:
                continue
            sheet = book[page]
            text = _page_text(sheet)
        line = _tidy(text.partition("\n")[0])
        if line and len(line) <= 140 and not line.startswith("["):
            entries[page] = {"title":line, "page":page, "start":0}
    for item in entries.values():
        story = _STORY.fullmatch(item["title"])
        if story:
            item.update(label="Truyện " + str(int(story[1])), title=story[2])
    return list(entries.values())


def _scan(book, kind, count):
    # Lock only a single page at a time so turning pages remains responsive.
    found = []
    for page in range(min(count, 3500)):
        if kind in _TEXT_FORMATS:
            text = book[page]
        else:
            with _LOCK:
                text = _page_text(book[page])
        for match in _HEADING.finditer(text):
            row = _heading(match, text)
            found.append(dict(row, page=page))
            if len(found) >= _LIMIT:
                break
        if len(found) >= _LIMIT:
            break

    # Exclude duplicate chapter numbers from the printed contents at the front.
    if len(found) >= 4:
        seen = {x["label"] for x in found[len(found)//2:]}
        cut = 0
        while cut < len(found)//2 and found[cut]["label"] in seen:
            cut += 1
        if cut >= 2 and found[cut-1]["page"] < found[cut]["page"]:
            found = found[cut:]
    return found


@lru_cache(maxsize=2)
def _index(raw, kind):
    with _LOCK:
        book = _open(raw,kind)
        count = len(book)
        sections = book.chapter_count if kind == "epub" else 0
    items = [] if kind in _TEXT_FORMATS else _toc(book,count)
    if sections > len(items) + 1:
        items = _spine(book,items,sections)
    if len(items)<2:
        items = _scan(book,kind,count) or items
    items.sort(key=lambda item:(item["page"],item["start"]))
    return items[:_LIMIT]


def chapters(raw: bytes, name: str) -> list[dict]:
    ext = name.rpartition(".")[2].lower()
    kind = _ALIASES.get(ext,ext)
    if len(raw)>_MAX_BOOK or kind not in _TEXT_FORMATS | {"epub","mobi","pdf","xps"}:
        return []
    try:
        return _index(raw,kind)
    except (PermissionError, ValueError, RuntimeError, IndexError):
        return []


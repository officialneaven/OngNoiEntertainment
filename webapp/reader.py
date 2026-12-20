"""Read a single page in memory. No book markup, scripts or external URLs reach the DOM."""

import base64
from collections import OrderedDict
import re
from html.parser import HTMLParser
from io import BytesIO
import struct
from threading import Lock
import unicodedata
from xml.etree import ElementTree
from zipfile import ZipFile

import pymupdf


_MIB = 1024 * 1024
_MAX_BOOK = 96 * _MIB
_MAX_TEXT = 16 * _MIB
_PAGE_CHARS = 2200
_MAX_EDGE = 2048
_FORMATS = {
    "pdf", "epub", "mobi", "cbz", "xps", "png", "jpeg", "gif", "tiff", "bmp",
    "txt", "md", "html", "docx", "odt", "fb2",
}
_ALIASES = {
    "prc": "mobi", "azw": "mobi", "azw3": "mobi", "jpg": "jpeg",
    "tif": "tiff", "htm": "html", "xhtml": "html",
}
_ZIP_FORMATS = {"epub", "cbz", "xps", "docx", "odt"}
_TEXT_FORMATS = {"txt", "md", "html", "docx", "odt", "fb2"}
_LOCK = Lock()
_OPEN_BOOKS = OrderedDict()
_OPEN_BOOK_LIMIT = 2


class _TooLarge(ValueError):
    pass


class _HtmlText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"head", "script", "style", "template"}:
            self.hidden += 1
        elif tag in {"p", "br", "div", "li", "h1", "h2", "h3", "tr", "section"}:
            self.handle_data("\n")

    def handle_endtag(self, tag):
        if tag in {"head", "script", "style", "template"} and self.hidden:
            self.hidden -= 1

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


class _Paragraphs:
    """Streaming XML target for DOCX, ODT and FB2. Skip attachments and DTDs."""

    def __init__(self):
        self.parts = []
        self.depth = 0

    def doctype(self, name, pubid, system):
        raise ValueError("DTD unsupported")

    def start(self, tag, attrs):
        tag = tag.rsplit("}", 1)[-1]
        if tag in {"p", "h"}:
            self.depth += 1
        elif tag in {"br", "line-break", "tab", "s"}:
            self.data("\n" if tag in {"br", "line-break"} else " ")

    def data(self, text):
        if self.depth:
            self.parts.append(text)

    def end(self, tag):
        if tag.rsplit("}", 1)[-1] in {"p", "h"}:
            self.depth -= 1
            self.parts.append("\n")

    def close(self):
        return "".join(self.parts)


def _extract_text(raw: bytes, kind: str) -> str:
    if kind in {"docx", "odt"}:
        filename = "word/document.xml" if kind == "docx" else "content.xml"
        with ZipFile(BytesIO(raw)) as archive:
            if archive.getinfo(filename).file_size > _MAX_TEXT:
                raise _TooLarge
            raw = archive.read(filename)
    if len(raw) > _MAX_TEXT:
        raise _TooLarge
    if kind in {"docx", "odt", "fb2"}:
        parser = ElementTree.XMLParser(target=_Paragraphs())
        parser.feed(raw)
        return parser.close()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = raw.decode("utf-16")
    else:
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("cp1258")
    if "\0" in text:
        raise ValueError("Not plain text")
    if kind == "html":
        parser = _HtmlText()
        parser.feed(text)
        parser.close()
        text = "".join(parser.parts)
    return text


def _paginate(text: str) -> list[str]:
    text = unicodedata.normalize("NFC", text).replace("\r\n", "\n").strip()
    pages = []
    start = 0
    while start < len(text):
        stop = start + _PAGE_CHARS
        if stop < len(text):
            for sep in ("\n", ". ", " "):
                index = text.rfind(sep, start + _PAGE_CHARS // 2, stop)
                if index >= 0:
                    stop = index + len(sep)
                    break
        pages.append(text[start:stop])
        start = stop
    return pages


def _open(raw: bytes, kind: str):
    key = (raw, kind)
    cached = _OPEN_BOOKS.get(key)
    if cached is not None:
        _OPEN_BOOKS.move_to_end(key)
        return cached
    # Cache by bytes so replacing a file can't return a previous edition.
    if kind in _ZIP_FORMATS:
        with ZipFile(BytesIO(raw)) as archive:
            entries = archive.infolist()
            if len(entries) > 10000 or sum(f.file_size for f in entries) > 256 * _MIB:
                raise _TooLarge
            if any(f.flag_bits & 1 for f in entries):
                raise PermissionError
    if kind == "mobi" and raw[60:68] == b"BOOKMOBI":
        header = struct.unpack_from(">I", raw, 78)[0]
        if struct.unpack_from(">H", raw, header + 12)[0]:
            raise PermissionError
    if kind in _TEXT_FORMATS:
        book = _paginate(_extract_text(raw, kind))
    else:
        book = pymupdf.open(stream=raw, filetype=kind)
        if book.needs_pass:
            book.close()
            raise PermissionError
    _OPEN_BOOKS[key] = book
    while len(_OPEN_BOOKS) > _OPEN_BOOK_LIMIT:
        _, old = _OPEN_BOOKS.popitem(last=False)
        close = getattr(old, "close", None)
        if close:
            close()
    return book


def forget_book(raw: bytes):
    """Drop only the parsed document associated with one book's cached bytes."""
    with _LOCK:
        for key in list(_OPEN_BOOKS):
            if key[0] == raw:
                book = _OPEN_BOOKS.pop(key)
                close = getattr(book, "close", None)
                if close:
                    close()


def _page_text(sheet) -> str:
    paragraphs = []
    for block in sheet.get_text("blocks", flags=pymupdf.TEXTFLAGS_BLOCKS):
        if block[6] != 0:
            continue
        lines = block[4].strip().splitlines()
        # Preserve short lines (verse, index) while reflowing long prose.
        if lines:
            sep = " " if len(block[4]) / len(lines) >= 48 else "\n"
            paragraphs.append(sep.join(line.strip() for line in lines))
    return unicodedata.normalize("NFC", "\n\n".join(paragraphs)).strip()


def _page_image(sheet) -> str:
    rect = sheet.rect
    scale = min(3, _MAX_EDGE / max(rect.width, rect.height))
    pixmap = sheet.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
    encoded = base64.b64encode(pixmap.tobytes("jpeg", jpg_quality=88))
    return "data:image/jpeg;base64," + encoded.decode("ascii")


def read_page(raw: bytes, name: str, page: int, original: bool = False) -> dict:
    """Return one zero-based, clamped page. Never change the caller's bookmark."""
    extension = name.rpartition(".")[2].lower()
    kind = _ALIASES.get(extension, extension)
    if kind not in _FORMATS:
        return {"type": "fallback", "reason": "unsupported"}
    if len(raw) > _MAX_BOOK:
        return {"type": "fallback", "reason": "too_large"}
    # MuPDF must not service simultaneous requests on FastAPI's worker threads.
    with _LOCK:
        try:
            book = _open(raw, kind)
            count = len(book)
            if not count:
                raise ValueError("Empty book")
            page = max(0, min(page, count - 1))
            result = {"page": page, "pages": count, "canOriginal": False}
            if kind in _TEXT_FORMATS:
                return dict(result, type="text", text=book[page])
            sheet = book[page]
            text = _page_text(sheet)
            result["canOriginal"] = bool(text)
            if not text or original:
                return dict(result, type="image", image=_page_image(sheet))
            return dict(result, type="text", text=text)
        except PermissionError:
            return {"type": "fallback", "reason": "encrypted"}
        except _TooLarge:
            return {"type": "fallback", "reason": "too_large"}
        except Exception:
            # Corrupt or unsupported documents have many native exception types.
            # Expose no parser details, names or paths to the browser.
            return {"type": "fallback", "reason": "invalid"}


_PAGE_NUMBER = re.compile(r"(?:trang\s*)?\d{1,4}", re.I)


def _speech_clean(text: str) -> str:
    lines = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = " ".join(line.split())
        if line and not _PAGE_NUMBER.fullmatch(line):
            lines.append(line)
    return "\n".join(lines)


def speech_text(raw: bytes, name: str, rows: list[dict], index: int) -> dict:
    """Return the speech text from one chapter heading up to the next heading."""
    extension = name.rpartition(".")[2].lower()
    kind = _ALIASES.get(extension, extension)
    if kind not in _FORMATS:
        return {"type": "fallback", "reason": "unsupported"}
    if len(raw) > _MAX_BOOK:
        return {"type": "fallback", "reason": "too_large"}
    with _LOCK:
        try:
            book = _open(raw, kind)
            count = len(book)
            if not count:
                raise ValueError("Empty book")
            row = rows[index]
            following = rows[index + 1] if index + 1 < len(rows) else None
            first = max(0, min(row["page"], count - 1))
            start = max(0, row.get("start", 0))
            if following and following["page"] == row["page"]:
                pages = [first]
                stop = max(start, following.get("start", 0))
            else:
                pages = list(range(first, min(following["page"], count) if following else count))
                stop = None
            parts = []
            for offset, page in enumerate(pages):
                text = book[page] if kind in _TEXT_FORMATS else _page_text(book[page])
                if offset == 0:
                    text = text[start:stop] if stop is not None else text[start:]
                cleaned = _speech_clean(text)
                if cleaned:
                    parts.append(cleaned)
            return {"type": "text", "text": "\n".join(parts), "page": first,
                    "start": start, "pages": count}
        except PermissionError:
            return {"type": "fallback", "reason": "encrypted"}
        except _TooLarge:
            return {"type": "fallback", "reason": "too_large"}
        except Exception:
            return {"type": "fallback", "reason": "invalid"}


def speech_page(raw: bytes, name: str, page: int) -> dict:
    """Return one page of speech text for a book without a chapter list."""
    result = read_page(raw, name, page)
    if result.get("type") != "text":
        return {"type": result.get("type", "fallback"), "text": "",
                "page": result.get("page", 0), "pages": result.get("pages", 0),
                "reason": result.get("reason", "invalid")}
    return {"type": "text", "text": _speech_clean(result["text"]),
            "page": result["page"], "pages": result["pages"]}

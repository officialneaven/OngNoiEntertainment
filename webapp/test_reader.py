import io
import struct
import unittest
import zipfile
from concurrent.futures import ThreadPoolExecutor

import pymupdf

from reader import read_page


def archive(entries):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as output:
        for path, text in entries.items():
            output.writestr(path, text)
    return stream.getvalue()


def sample_pdf():
    with pymupdf.open() as doc:
        doc.new_page().insert_text((45, 55), "First page")
        doc.new_page().draw_rect((45, 55, 100, 120))
        return doc.tobytes()


class ReaderTests(unittest.TestCase):
    def test_vietnamese_text_survives_pagination(self):
        text = ("Ông đọc truyện. " * 651) + "Hết."
        for encoding in ("utf-8-sig", "utf-16", "utf-8"):
            raw = text.encode(encoding)
            first = read_page(raw, "file.TXT", -1)
            self.assertEqual(first["page"], 0)
            pages = first["pages"]
            self.assertGreater(pages, 2)
            self.assertEqual(read_page(raw, "file.TXT", pages)["page"], pages - 1)
            self.assertEqual("".join(
                read_page(raw, "file.TXT", page)["text"] for page in range(pages)
            ), text)

    def test_cached_edition_changes(self):
        self.assertEqual(read_page(b"one", "test.md", 0)["text"], "one")
        self.assertEqual(read_page(b"two", "test.md", 0)["text"], "two")

    def test_no_html_in_response(self):
        raw = b'<head><title>skip</title></head><p onclick="skip()">Hello</p>' \
              b'<script>skip()</script><img src="https://example.org/image">'
        page = read_page(raw, "test.htm", 0)
        self.assertEqual(page["type"], "text")
        self.assertEqual(page["text"], "Hello")
        self.assertNotIn("html", page)

    def test_docx_and_fb2(self):
        xml = '<w:document xmlns:w="urn:test"><w:p><w:r><w:t>Đọc</w:t></w:r>' \
              '<w:r><w:t> sách</w:t></w:r></w:p></w:document>'
        raw = archive({"word/document.xml": xml})
        self.assertEqual(read_page(raw, "one.docx", 0)["text"], "Đọc sách")
        self.assertEqual(read_page(xml.encode(), "one.fb2", 0)["text"], "Đọc sách")
        odt = archive({"content.xml": xml})
        self.assertEqual(read_page(odt, "one.odt", 0)["text"], "Đọc sách")

    def test_epub_uses_spine_order(self):
        raw = archive({
            "mimetype": "application/epub+zip",
            "META-INF/container.xml": (
                '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                '<rootfiles><rootfile full-path="book.opf" '
                'media-type="application/oebps-package+xml"/></rootfiles></container>'
            ),
            "book.opf": (
                '<package xmlns="http://www.idpf.org/2007/opf" version="2.0">'
                '<metadata/><manifest>'
                '<item id="a" href="a.xhtml" media-type="application/xhtml+xml"/>'
                '<item id="b" href="b.xhtml" media-type="application/xhtml+xml"/>'
                '</manifest><spine><itemref idref="b"/><itemref idref="a"/></spine></package>'
            ),
            "a.xhtml": "<html><body><p>Hồi hai</p></body></html>",
            "b.xhtml": "<html><body><p>Hồi một</p></body></html>",
        })
        self.assertEqual(read_page(raw, "story.epub", 0)["text"], "Hồi một")
        self.assertEqual(read_page(raw, "story.epub", 1)["text"], "Hồi hai")

    def test_original_and_scan(self):
        raw = sample_pdf()
        text = read_page(raw, "one.pdf", 0)
        self.assertEqual(text["text"], "First page")
        self.assertTrue(text["canOriginal"])
        for page in (0, 1):
            result = read_page(raw, "one.pdf", page, original=page == 0)
            self.assertEqual(result["type"], "image")
            self.assertEqual(result["pages"], 2)
            self.assertTrue(result["image"].startswith("data:image/jpeg;base64,/9j/"))
            self.assertEqual(result["canOriginal"], page == 0)

    def test_threaded_reader(self):
        raw = sample_pdf()
        with ThreadPoolExecutor(max_workers=4) as pool:
            reads = list(pool.map(lambda _: read_page(raw, "one.pdf", 0), range(20)))
            self.assertEqual([r["text"] for r in reads], ["First page"] * 20)

    def test_unsupported_and_corrupt(self):
        self.assertEqual(read_page(b"", "test.rar", 0)["reason"], "unsupported")
        self.assertEqual(read_page(b"broken", "test.epub", 0)["reason"], "invalid")
        self.assertEqual(read_page(b"", "empty.txt", 0)["reason"], "invalid")
        xml = b'<!DOCTYPE x [<!ENTITY e SYSTEM "file:///abc">]><p>&e;</p>'
        self.assertEqual(read_page(xml, "bad.fb2", 0)["reason"], "invalid")

    def test_encrypted_prc(self):
        raw = bytearray(128)
        raw[60:68] = b"BOOKMOBI"
        struct.pack_into(">I", raw, 78, 90)
        struct.pack_into(">H", raw, 102, 2)
        self.assertEqual(read_page(bytes(raw), "test.prc", 0)["reason"], "encrypted")


if __name__ == "__main__":
    unittest.main()

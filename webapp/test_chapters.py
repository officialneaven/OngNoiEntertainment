import unittest

import pymupdf

from chapters import chapters


class ChapterTest(unittest.TestCase):
    def test_vietnamese_numbers_and_offsets(self):
        content = "Lời tựa\nHỒI THỨ NHẤT\nĐầu tiên\nHỒI THỨ HAI MƯƠI NHĂM\nHỒI THỨ MỘT TRĂM HAI MƯƠI"
        result = chapters(content.encode(), "novel.txt")
        self.assertEqual([row["label"] for row in result], ["Hồi I", "Hồi XXV", "Hồi CXX"])
        self.assertEqual(result[1]["start"], content.index("HỒI THỨ HAI"))

    def test_chapter_and_missing_headings(self):
        result = chapters("Chương III — Mùa xuân".encode(), "novel.txt")
        self.assertEqual((result[0]["label"], result[0]["title"]), ("Chương III", "Mùa xuân"))
        self.assertEqual(chapters("Sách chưa có mục lục".encode(), "test.txt"), [])

    def test_pdf_outline(self):
        with pymupdf.open() as pdf:
            pdf.new_page()
            pdf.new_page()
            pdf.set_toc([[1, "Mở đầu", 1], [1, "Kết", 2]])
            result = chapters(pdf.tobytes(), "book.pdf")
        self.assertEqual([(row["title"], row["page"]) for row in result], [("Mở đầu", 0), ("Kết", 1)])

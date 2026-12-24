"""Offline contract tests for Drive restrictions, paging and the playlist snapshot."""
import json
import unittest
from unittest.mock import patch

import httpx
from fastapi import HTTPException

import catalog as c


BOOK = "book0000000"
FOLDER = "folder00000"


def book(**overrides):
    return dict({"id": BOOK, "name": "Đất rừng phương Nam.epub", "size": "1024",
                 "mimeType": "application/epub+zip", "parents": [FOLDER]}, **overrides)


class CatalogTest(unittest.TestCase):
    def setUp(self):
        sample = [p for p in json.loads((c.BASE / "playlists.example.json").read_text(encoding="utf8"))
                  if not p.get("hidden")]
        self.enterContext(patch.object(c, "playlists", return_value=sample))
        for name, value in {"_metadata": {}, "_index": {}, "_cache": {}, "_access": None, "_token_error": None,
                            "_family": {}, "_family_running": False, "_family_partial": False, "_family_refresh": 0,
                            "_next_refresh": 0, "_running": False, "_incomplete": False}.items():
            stub = patch.object(c, name, value)
            stub.start()
            self.addCleanup(stub.stop)

    def test_playlist_snapshot(self):
        lists = c.playlists()
        self.assertEqual(lists[0]["name"], "Nhạc Việt Nam")
        self.assertEqual(len({p["folderId"] for p in lists}), len(lists))
        self.assertEqual(len({p["id"] for p in lists}), len(lists))
        for p in lists:
            self.assertTrue(p["items"])
            for item in p["items"]:
                self.assertRegex(item["id"], r"^[\w-]{11}$")
                self.assertTrue(item["title"])

    @patch("catalog._request")
    def test_nested_book_cache_and_parent_change(self, request):
        request.side_effect = [book(modifiedTime="rev1"), {"id": FOLDER, "parents": [c.LIB_FOLDER]},
                               b"epub", book(parents=[])]
        with patch("catalog.time.monotonic", return_value=10):
            self.assertEqual(c.get_file(BOOK)["modifiedTime"], "rev1")
            self.assertEqual(c.download(BOOK), b"epub")
            self.assertEqual(request.call_count, 3)
        with patch("catalog.time.monotonic", return_value=191):
            with self.assertRaises(HTTPException) as error:
                c.download(BOOK)
            self.assertEqual(error.exception.status_code, 404)

    @patch("catalog._request")
    def test_invalid_ids_never_reach_drive(self, request):
        for value in ("../token.json", "' in parents", "", "abc?key=xyz"):
            with self.assertRaises(HTTPException):
                c.list_folder(value)
        request.assert_not_called()

    @patch("catalog._request")
    def test_reject_cycles_trash_and_oversized_files(self, request):
        for item in (book(parents=[BOOK]), book(trashed=True, parents=[c.LIB_FOLDER]),
                     book(size=str(c._LIMIT + 1), parents=[c.MYBOOK_FOLDER])):
            request.return_value = item
            with self.assertRaises(HTTPException):
                c.download(BOOK)
        self.assertEqual(request.call_count, 3)

    @patch("catalog._request")
    def test_drive_pagination_handles_empty_pages(self, request):
        request.side_effect = [{"files": [], "nextPageToken": "next"}, {"files": [book()]}]
        entries = c.list_folder(c.MYBOOK_FOLDER)
        self.assertEqual(len(entries), 1)
        self.assertFalse(entries[0]["isFolder"])
        self.assertNotIn("parents", entries[0])
        self.assertEqual(request.call_args.args[1]["pageToken"], "next")

    @patch("catalog._request")
    def test_missing_page_does_not_poison_cache(self, request):
        request.return_value = {"nextPageToken": "loop", "files": [book()]}
        with self.assertRaises(HTTPException):
            c.list_folder(c.MYBOOK_FOLDER)
        self.assertFalse(c._cache)

    @patch("catalog._request")
    def test_search_descendants_accent_insensitive_partial(self, request):
        root = [c._item(book(id=FOLDER, mimeType=c._FOLDER))]
        subfolder = book(id="subfolder000", mimeType=c._FOLDER)
        request.side_effect = [{"files": [subfolder, book()]}, HTTPException(404)]
        c._index_library(root)
        with patch("catalog.list_folder", return_value=root) as listing:
            self.assertEqual([b["id"] for b in c.search_books("  dat   RUNG nam ")], [BOOK])
            self.assertEqual(c.search_books("thuỷ"), [])
            listing.assert_not_called()
        self.assertEqual(c.search_status(), {"indexing": False, "partial": True})

    @patch("catalog._children")
    def test_index_visits_each_folder_once(self, children):
        top = c._item(book(id=FOLDER, mimeType=c._FOLDER))
        other = c._item(book(id="other000000", mimeType=c._FOLDER))
        # The same subfolder is reachable twice. A cycle should not deadlock
        # the background workers and should not duplicate the search results.
        children.side_effect = lambda folder: [top, other, c._item(book())]
        c._index_library([top, other])
        self.assertEqual(children.call_count, 2)
        self.assertEqual(c.search_status(), {"indexing": False, "partial": False})
        self.assertEqual([x["id"] for x in c.search_books("đất")], [BOOK])

    @patch("catalog._children")
    def test_combined_search_nested_folders_and_playlist_names(self, children):
        album = c.playlists()[0]

        def item(id_, mime, name="Nhạc - Việt Nam"):
            return c._item(book(id=id_, mimeType=mime, name=name))

        tree = {
            c.ROOT_DRIVE_FOLDER: [item(c.MYBOOK_FOLDER, c._FOLDER), item(album["folderId"], c._FOLDER),
                                  item("root", "video/mp4"), item("image", "image/jpeg")],
            album["folderId"]: [item("nested", c._FOLDER)],
            "nested": [item("song", "audio/mpeg", "Hà Nội.mp3")],
            c.MYBOOK_FOLDER: [item("sub", c._FOLDER)],
            "sub": [item("mine", "application/epub+zip")],
            c.LIB_FOLDER: [item("theirs", "application/pdf"), item("app", "application/octet-stream", "nhac.exe")],
        }
        children.side_effect = tree.__getitem__
        c._index_library(None)
        c._index_library(None, family=True)
        self.assertEqual(children.call_count, len(tree))
        result = c.search_all(" NHAC-viet_Nam! ")
        self.assertFalse(result["partial"])
        self.assertFalse(result["indexing"])
        files = {f["id"]: f for f in result["files"]}
        self.assertEqual(files["mine"]["source"], "book")
        self.assertEqual(files["theirs"]["source"], "book")
        self.assertEqual(files["song"]["source"], "drive")
        self.assertEqual(files["song"]["playlist"], album["id"])
        self.assertEqual(files["root"]["playlist"], "")
        self.assertNotIn("image", files)
        self.assertEqual(files[album["items"][0]["id"]]["source"], "youtube")
        self.assertEqual([f["id"] for f in c.search_books("nhac viet nam")], ["theirs"])
        self.assertNotIn("app", [f["id"] for f in c.search_all("nhac")["files"]])
        self.assertFalse(c.search_all("...")["files"])

    @patch("catalog._children", side_effect=HTTPException(503))
    def test_no_drive_still_returns_local_video_titles(self, _):
        c._index_library(None)
        c._index_library(None, family=True)
        result = c.search_all("BAI HAT MAU")
        self.assertTrue(result["partial"])
        self.assertFalse(result["indexing"])
        self.assertTrue(result["files"])
        self.assertEqual(result["files"][0]["source"], "youtube")

    def test_token_refresh_uses_one_retry_without_file_writes(self):
        saved = {"client_id": "test", "client_secret": "secret", "access_token": "expired",
                 "refresh_token": "refresh"}
        def mock(request):
            if request.url.path == "/token":
                return httpx.Response(200, json={"access_token": "fresh"})
            if request.headers["Authorization"] == "Bearer expired":
                return httpx.Response(401)
            self.assertEqual(request.headers["Authorization"], "Bearer fresh")
            return httpx.Response(200, json={"files": []})

        with httpx.Client(transport=httpx.MockTransport(mock)) as client, \
             patch("catalog._client", client), patch("catalog.Path.read_text", return_value=json.dumps(saved)):
            self.assertEqual(c.list_folder(c.MYBOOK_FOLDER), [])
            self.assertEqual(c._token("expired"), "fresh")

    @patch("catalog._token", return_value="test")
    def test_download_limit_even_without_content_length(self, _):
        def mock(request):
            return httpx.Response(200, content=b"four")

        with httpx.Client(transport=httpx.MockTransport(mock)) as client, \
             patch("catalog._client", client), patch("catalog._LIMIT", 3):
            with self.assertRaises(HTTPException) as error:
                c._request("/file", {"alt": "media"}, binary=True)
            self.assertEqual(error.exception.status_code, 413)

    def test_token_error_reports_reason_without_leaking_secrets(self):
        saved = {"client_id": "cid", "client_secret": "top-secret-val", "refresh_token": "refresh-secret-val"}
        def reject(request):
            return httpx.Response(400, json={"error": "invalid_grant", "error_description": "Token has been expired or revoked."})

        with patch.object(c, "cloud", saved), \
             patch.object(c, "_client", httpx.Client(transport=httpx.MockTransport(reject))):
            ok, reason = c.check_token()
            self.assertFalse(ok)
            self.assertIn("invalid_grant", reason)
            self.assertNotIn("top-secret-val", reason)
            self.assertNotIn("refresh-secret-val", reason)

    def test_token_error_when_missing_config_fields(self):
        with patch.object(c, "cloud", {"client_id": "cid"}):
            ok, reason = c.check_token()
            self.assertFalse(ok)
            self.assertIn("client_secret", reason)
            self.assertIn("refresh_token", reason)


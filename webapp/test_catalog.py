"""Offline contract tests for Drive restrictions, paging and the playlist snapshot."""
import json
import tempfile
import unittest
from pathlib import Path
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
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.token_file = self.tmp / "google-token.json"
        for name, value in {"_metadata": {}, "_index": {}, "_cache": {}, "_access": None,
                            "_expires": 0.0, "_saved": None, "_dead": None, "TOKEN_FILE": self.token_file,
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

    def test_token_refresh_proactive_and_persisted(self):
        saved = {"client_id": "test", "client_secret": "secret", "access_token": "old",
                 "refresh_token": "refresh", "expires_at": 1}
        calls = []

        def mock(request):
            calls.append((request.url.path, request.headers.get("Authorization")))
            if request.url.path == "/token":
                self.assertIn("grant_type=refresh_token", request.content.decode())
                return httpx.Response(200, json={
                    "access_token": "fresh", "expires_in": 3600,
                    "scope": c.DRIVE_SCOPE + " https://www.googleapis.com/auth/youtube"})
            self.assertEqual(request.headers["Authorization"], "Bearer fresh")
            return httpx.Response(200, json={"files": []})

        with httpx.Client(transport=httpx.MockTransport(mock)) as client, \
             patch("catalog._client", client), patch("catalog.Path.read_text", return_value=json.dumps(saved)):
            self.assertEqual(c.list_folder(c.MYBOOK_FOLDER), [])
            self.assertEqual(c.list_folder(c.MYBOOK_FOLDER), [])
        self.assertEqual([path for path, _ in calls].count("/token"), 1)
        runtime = json.loads(self.token_file.read_text(encoding="utf-8"))
        self.assertEqual(runtime["access_token"], "fresh")
        self.assertNotIn("client_secret", runtime)
        status = c.google_status()
        self.assertEqual((status["ok"], status["canWrite"]), (True, True))

    def test_token_401_refreshes_once(self):
        saved = {"client_id": "test", "client_secret": "secret", "access_token": "old",
                 "refresh_token": "refresh", "expires_at": 9999999999}
        refreshes = 0

        def mock(request):
            nonlocal refreshes
            if request.url.path == "/token":
                refreshes += 1
                return httpx.Response(200, json={"access_token": "fresh", "expires_in": 3600})
            if request.headers.get("Authorization") == "Bearer old":
                return httpx.Response(401)
            self.assertEqual(request.headers["Authorization"], "Bearer fresh")
            return httpx.Response(200, json={"files": []})

        with httpx.Client(transport=httpx.MockTransport(mock)) as client, \
             patch("catalog._client", client), patch("catalog.Path.read_text", return_value=json.dumps(saved)):
            self.assertEqual(c.list_folder(c.MYBOOK_FOLDER), [])
            self.assertEqual(c._token(), "fresh")
        self.assertEqual(refreshes, 1)

    def test_token_invalid_grant_reports_login(self):
        saved = {"client_id": "test", "client_secret": "secret", "access_token": "old",
                 "refresh_token": "refresh", "expires_at": 1}

        def mock(request):
            return httpx.Response(400, json={"error": "invalid_grant"})

        with httpx.Client(transport=httpx.MockTransport(mock)) as client, \
             patch("catalog._client", client), patch("catalog.Path.read_text", return_value=json.dumps(saved)):
            with self.assertRaises(HTTPException) as error:
                c.list_folder(c.MYBOOK_FOLDER)
            status = c.google_status()
        self.assertEqual(error.exception.status_code, 401)
        self.assertIn("đăng nhập lại", error.exception.detail)
        self.assertFalse(status["ok"])
        self.assertIn("đăng nhập lại", status["error"])

    def test_token_network_error_is_temporary(self):
        saved = {"client_id": "test", "client_secret": "secret", "access_token": "old",
                 "refresh_token": "refresh", "expires_at": 1}

        def mock(request):
            raise httpx.ConnectError("offline")

        with httpx.Client(transport=httpx.MockTransport(mock)) as client, \
             patch("catalog._client", client), patch("catalog.Path.read_text", return_value=json.dumps(saved)):
            with self.assertRaises(HTTPException) as error:
                c.list_folder(c.MYBOOK_FOLDER)
            self.assertIsNone(c._dead)
        self.assertEqual(error.exception.status_code, 503)
        self.assertIn("thử lại", error.exception.detail)

    def test_google_status_scope_canwrite(self):
        saved = {"client_id": "t", "client_secret": "s", "access_token": "ok", "refresh_token": "r",
                 "expires_at": 9999999999, "scope": "https://www.googleapis.com/auth/drive.readonly"}
        with patch("catalog.Path.read_text", return_value=json.dumps(saved)):
            self.assertIs(c.google_status()["canWrite"], False)
        c._saved = None
        c._access = None
        saved["scope"] = c.DRIVE_SCOPE + " https://www.googleapis.com/auth/youtube"
        with patch("catalog.Path.read_text", return_value=json.dumps(saved)):
            self.assertIs(c.google_status()["canWrite"], True)

    @patch("catalog._token", return_value="test")
    def test_download_limit_even_without_content_length(self, _):
        def mock(request):
            return httpx.Response(200, content=b"four")

        with httpx.Client(transport=httpx.MockTransport(mock)) as client, \
             patch("catalog._client", client), patch("catalog._LIMIT", 3):
            with self.assertRaises(HTTPException) as error:
                c._request("/file", {"alt": "media"}, binary=True)
            self.assertEqual(error.exception.status_code, 413)

    def test_upload_to_mine_resumable(self):
        path = self.tmp / "Truyện.txt"
        path.write_bytes(b"abcdefgh")
        puts = []

        def mock(request):
            if request.method == "GET":
                return httpx.Response(200, json={"files": []})
            if request.method == "POST" and request.url.path.endswith("/files"):
                self.assertEqual(request.url.params["uploadType"], "resumable")
                self.assertEqual(json.loads(request.content), {"name": "Truyện.txt", "parents": [c.MYBOOK_FOLDER]})
                return httpx.Response(200, headers={
                    "location": "https://www.googleapis.com/upload/drive/v3/files?uploadType=resumable&upload_id=x"})
            if request.method == "PUT":
                puts.append(request.headers["content-range"])
                if len(puts) == 1:
                    return httpx.Response(308, headers={"range": "bytes=0-3"})
                return httpx.Response(200, json={
                    "id": "newbook1234", "name": "Truyện.txt", "mimeType": "text/plain", "size": "8"})
            return httpx.Response(500)

        with httpx.Client(transport=httpx.MockTransport(mock)) as client, \
             patch("catalog._client", client), patch("catalog._token", return_value="test"), \
             patch("catalog._UPLOAD_CHUNK", 4):
            result = c.upload_to_mine(path, "Truyện.txt")
        self.assertEqual(result["id"], "newbook1234")
        self.assertEqual(puts, ["bytes 0-3/8", "bytes 4-7/8"])

    def test_upload_unique_name_and_validation(self):
        self.assertEqual(c.validate_book_name("  Truyện.TXT "), "Truyện.TXT")
        self.assertEqual(c.validate_book_name("C:\\sách\\Truyện.epub"), "Truyện.epub")
        self.assertEqual(c._unique_name("Truyện.txt", [{"name": "Truyện.txt", "isFolder": False}]), "Truyện (2).txt")
        for bad in ("Truyện.exe", "../", ".txt", ""):
            with self.assertRaises(HTTPException):
                c.validate_book_name(bad)

    def test_upload_permission_error(self):
        path = self.tmp / "Sách.txt"
        path.write_bytes(b"x")

        def mock(request):
            if request.method == "GET":
                return httpx.Response(200, json={"files": []})
            return httpx.Response(403, json={"error": {"errors": [{"reason": "insufficientPermissions"}]}})

        with httpx.Client(transport=httpx.MockTransport(mock)) as client, \
             patch("catalog._client", client), patch("catalog._token", return_value="test"):
            with self.assertRaises(HTTPException) as error:
                c.upload_to_mine(path, "Sách.txt")
        self.assertEqual(error.exception.status_code, 403)
        self.assertIn("quyền ghi", error.exception.detail)

    def test_rename_and_delete_require_mine(self):
        info = {"id": BOOK, "name": "Sách.txt", "mimeType": "text/plain", "size": "3", "isFolder": False}
        parents = {"/" + BOOK: [c.MYBOOK_FOLDER]}

        def fake_request(path, params):
            return {"id": path.strip("/"), "parents": parents.get(path, []), "trashed": False}

        def mock(request):
            if request.method == "PATCH":
                self.assertEqual(json.loads(request.content), {"name": "Mới.txt"})
                return httpx.Response(200, json={"id": BOOK, "name": "Mới.txt", "mimeType": "text/plain", "size": "3"})
            if request.method == "DELETE":
                return httpx.Response(204)
            return httpx.Response(500)

        with patch("catalog.get_file", return_value=info), patch("catalog._request", side_effect=fake_request), \
             patch("catalog._token", return_value="test"), \
             httpx.Client(transport=httpx.MockTransport(mock)) as client, patch("catalog._client", client):
            self.assertEqual(c.rename_in_mine(BOOK, "Mới.txt")["name"], "Mới.txt")
            c.delete_from_mine(BOOK)
        parents["/" + BOOK] = [c.LIB_FOLDER]
        with patch("catalog.get_file", return_value=info), patch("catalog._request", side_effect=fake_request):
            with self.assertRaises(HTTPException) as error:
                c.delete_from_mine(BOOK)
            self.assertEqual(error.exception.status_code, 403)

    def test_check_token_reports_reason_without_leaking_secrets(self):
        saved = {"client_id": "cid", "client_secret": "top-secret-val", "refresh_token": "refresh-secret-val"}

        def reject(request):
            return httpx.Response(400, json={"error": "invalid_grant", "error_description": "Token has been expired or revoked."})

        with patch.object(c, "cloud", saved),              patch.object(c, "_client", httpx.Client(transport=httpx.MockTransport(reject))):
            ok, reason = c.check_token()
            self.assertFalse(ok)
            self.assertIn("invalid_grant", reason)
            self.assertNotIn("top-secret-val", reason)
            self.assertNotIn("refresh-secret-val", reason)

    def test_check_token_reports_missing_config_fields(self):
        with patch.object(c, "cloud", {"client_id": "cid"}):
            ok, reason = c.check_token()
            self.assertFalse(ok)
            self.assertIn("client_secret", reason)
            self.assertIn("refresh_token", reason)

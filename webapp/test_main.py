import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import httpx
from fastapi.testclient import TestClient

import main


class ApplicationTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.enterContext(patch.object(main, "DATA", self.folder))
        self.client = self.enterContext(TestClient(main.app))
        self.book = dict(id='example_book', name='Mùa thu.txt', size=5, isFolder=False, mimeType='text/plain')
        self.mark = dict(key='book_example_book', name='Mùa thu', page=4, offset=.75, position='Trang 5 / 7')

    def test_resume_survives_unpin(self):
        with patch('catalog.get_file', return_value=self.book), patch('catalog.copy_to_mine', return_value=self.book):
            self.client.put('/api/shelf/example_book').raise_for_status()
        self.client.post('/api/progress', json=self.mark).raise_for_status()
        self.assertEqual(self.client.get('/api/shelf').json(), [{**self.book, 'originalId': 'example_book'}])
        self.client.delete('/api/shelf/example_book').raise_for_status()
        self.assertEqual(self.client.get('/api/shelf').json(), [])
        stored = self.client.get('/api/progress').json()[self.mark['key']]
        self.assertEqual((stored['page'],stored['offset']), (4,.75))

    def test_existing_state_is_preserved(self):
        path = self.folder / 'progress.json'
        path.write_text(json.dumps({'book_old': {'position':'Trang 45'}}))
        self.client.post('/api/progress',json=self.mark).raise_for_status()
        self.assertIn('book_old',json.loads(path.read_text(encoding='utf8')))
        path.write_text('{')
        self.assertEqual(self.client.post('/api/progress',json=self.mark).status_code,500)
        self.assertEqual(path.read_text(),'{')

    def test_limits(self):
        for invalid in [dict(page=-1),dict(offset=1.1),dict(key='unknown')]:
            self.assertEqual(self.client.post('/api/progress',json={**self.mark,**invalid}).status_code,422)
        self.assertEqual(self.client.post('/api/progress',json=self.mark,headers={'Origin':'https://example.org'}).status_code,403)
        self.assertEqual(self.client.get('/',headers={'Host':'example.org'}).status_code,403)
        self.assertEqual(self.client.get('/token.json').status_code,404)

    def test_speech_chapter_text(self):
        raw = "Chương 1\nMở đầu.\nChương 2\nGiữa bài.\nChương 3\nKết thúc.".encode("utf-8")
        book = dict(self.book, id="speech_mid", name="Truyện.txt")
        with patch("catalog.get_file", return_value=book), patch("catalog.download", return_value=raw):
            rows = self.client.get("/api/drive/file/speech_mid/chapters").json()
            self.assertEqual([row["label"] for row in rows], ["Chương I", "Chương II", "Chương III"])
            middle = self.client.get("/api/drive/file/speech_mid/speech", params={"chapter": 1}).json()
            last = self.client.get("/api/drive/file/speech_mid/speech", params={"chapter": 2}).json()
            self.assertEqual(self.client.get("/api/drive/file/speech_mid/speech", params={"chapter": 3}).status_code, 404)
        self.assertEqual((middle["chapter"], middle["label"], middle["next"]), (1, "Chương II", 2))
        self.assertEqual(middle["text"], "Chương 2\nGiữa bài.")
        self.assertEqual(last["text"], "Chương 3\nKết thúc.")
        self.assertIsNone(last["next"])

    def test_speech_stops_before_next_chapter(self):
        raw = ("Chương 1\n" + "Một hai ba bốn. " * 600 + "\nChương 2\nNội dung sau.\n").encode("utf-8")
        book = dict(self.book, id="speech_long", name="Dài.txt")
        with patch("catalog.get_file", return_value=book), patch("catalog.download", return_value=raw):
            self.assertGreater(self.client.get("/api/drive/file/speech_long/read").json()["pages"], 1)
            first = self.client.get("/api/drive/file/speech_long/speech", params={"chapter": 0}).json()
            second = self.client.get("/api/drive/file/speech_long/speech", params={"chapter": 1}).json()
        self.assertIn("Một hai ba bốn.", first["text"])
        self.assertNotIn("Chương 2", first["text"])
        self.assertEqual(first["next"], 1)
        self.assertTrue(second["text"].startswith("Chương 2"))
        self.assertNotIn("Một hai ba bốn.", second["text"])

    def test_speech_without_chapter_list(self):
        raw = "Sách chưa có mục lục. Đây là trang thứ nhất.".encode("utf-8")
        book = dict(self.book, id="speech_plain", name="Ngắn.txt")
        with patch("catalog.get_file", return_value=book), patch("catalog.download", return_value=raw):
            self.assertEqual(self.client.get("/api/drive/file/speech_plain/chapters").json(), [])
            page = self.client.get("/api/drive/file/speech_plain/speech").json()
        self.assertIsNone(page["chapter"])
        self.assertIsNone(page["next"])
        self.assertEqual(page["text"], raw.decode("utf-8"))
        self.assertEqual(page["page"], 0)

    def test_speech_position_is_saved(self):
        mark = dict(self.mark, speechChapter=3, speechSentence=12)
        self.client.post('/api/progress', json=mark).raise_for_status()
        stored = self.client.get('/api/progress').json()[mark['key']]
        self.assertEqual((stored['speechChapter'], stored['speechSentence']), (3, 12))
        old = dict(self.mark, key='book_old_book')
        self.client.post('/api/progress', json=old).raise_for_status()
        stored = self.client.get('/api/progress').json()[old['key']]
        self.assertEqual((stored['speechChapter'], stored['speechSentence']), (None, 0))
        for invalid in [dict(speechChapter=-1), dict(speechSentence=-1)]:
            self.assertEqual(self.client.post('/api/progress', json={**mark, **invalid}).status_code, 422)

    def test_local_network_open(self):
        self.client.get('/api/sources').raise_for_status()

    def test_tunnel_needs_cloudflare_host_and_headers(self):
        cf = {'host': 'demo.trycloudflare.com', 'cf-ray': '1', 'cf-connecting-ip': '1.2.3.4'}
        with patch.dict('os.environ', {'ONG_TRUST_TUNNEL': '1'}):
            self.assertEqual(self.client.get('/api/sources', headers={'host': cf['host']}).status_code, 403)
            self.assertEqual(self.client.get('/api/sources', headers={'host': cf['host'], 'cf-ray': '1'}).status_code, 403)
            self.client.get('/api/sources', headers=cf).raise_for_status()
            self.assertEqual(self.client.get('/api/sources', headers={**cf, 'host': 'evil.example.com'}).status_code, 403)
        self.assertEqual(self.client.get('/api/sources', headers=cf).status_code, 403)

    def test_altare_host_is_trusted_only_when_enabled(self):
        host = "goc-cua-ong.go.altare.global"
        with patch.dict('os.environ', {'ONG_TRUST_ALTARE': '1'}):
            self.client.get('/api/sources', headers={'host': host}).raise_for_status()
            for bad in ('evil-altare.global', 'goc.altare.global.evil.com', 'altare.global', 'x.go.altare.global.evil.com'):
                self.assertEqual(self.client.get('/api/sources', headers={'host': bad}).status_code, 403)
            post = {'host': host, 'origin': 'https://' + host}
            self.client.post('/api/progress', json=self.mark, headers=post).raise_for_status()
            bad_origin = {**post, 'origin': 'https://evil.example'}
            self.assertEqual(self.client.post('/api/progress', json=self.mark, headers=bad_origin).status_code, 403)
        self.assertEqual(self.client.get('/api/sources', headers={'host': host}).status_code, 403)

    def test_altare_proxy_forwards_public_host(self):
        host = "goc-cua-ong-web.go.altare.global"
        proxy = {"host": "sg-sgp11.altare.global:26825", "x-forwarded-host": host}
        with patch.dict('os.environ', {'ONG_TRUST_ALTARE': '1'}):
            self.client.get('/api/sources', headers=proxy).raise_for_status()
            ok = {**proxy, 'origin': 'https://' + host}
            self.client.post('/api/progress', json=self.mark, headers=ok).raise_for_status()
            bad = {**proxy, 'origin': 'https://evil.example'}
            self.assertEqual(self.client.post('/api/progress', json=self.mark, headers=bad).status_code, 403)
            spoof = {'host': 'sg-sgp11.altare.global:26825', 'x-forwarded-host': 'evil.example'}
            self.assertEqual(self.client.get('/api/sources', headers=spoof).status_code, 403)
        self.assertEqual(self.client.get('/api/sources', headers=proxy).status_code, 403)

    def test_upload_book_streams_to_drive_and_adds_shelf(self):
        meta = dict(id='uploaded_book', name='Mới.txt', size=5, mimeType='text/plain', isFolder=False)
        seen = {}

        def fake_upload(path, name):
            seen['name'] = name
            seen['data'] = Path(path).read_bytes()
            return meta

        with patch('catalog.upload_to_mine', side_effect=fake_upload):
            response = self.client.post('/api/books', params={'name': 'Mới.txt'}, content=b'hello')
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()['id'], 'uploaded_book')
        self.assertEqual(seen, {'name': 'Mới.txt', 'data': b'hello'})
        self.assertEqual([f['id'] for f in self.client.get('/api/shelf').json()], ['uploaded_book'])
        self.assertFalse(any((self.folder / 'tmp').glob('*')))

    def test_upload_book_rejects_limits(self):
        with patch('catalog._LIMIT', 4):
            too_big = self.client.post('/api/books', params={'name': 'Lớn.txt'}, content=b'12345')
            self.assertEqual(too_big.status_code, 413)
        self.assertEqual(self.client.post('/api/books', params={'name': 'Rỗng.txt'}, content=b'').status_code, 400)
        self.assertEqual(self.client.post('/api/books', params={'name': 'Tệp.exe'}, content=b'x').status_code, 400)
        self.assertEqual(self.client.post('/api/books', content=b'x').status_code, 422)

    def test_rename_and_delete_book(self):
        meta = dict(id='uploaded_book', name='Đổi tên.txt', size=5, mimeType='text/plain', isFolder=False)
        with patch('catalog.rename_in_mine', return_value=meta) as rename:
            response = self.client.patch('/api/books/uploaded_book', json={'name': 'Đổi tên.txt'})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()['name'], 'Đổi tên.txt')
            rename.assert_called_once_with('uploaded_book', 'Đổi tên.txt')
        with patch('catalog.delete_from_mine') as delete:
            self.assertEqual(self.client.delete('/api/books/uploaded_book').status_code, 200)
            delete.assert_called_once_with('uploaded_book')

    def test_google_status_endpoint(self):
        with patch('catalog.google_status', return_value={'ok': True, 'expiresIn': 60, 'canWrite': True}):
            self.assertTrue(self.client.get('/api/google/status').json()['canWrite'])

    def test_web_links(self):
        self.assertIsNone(main.shortcut(b'URL=javascript:alert(1)'))
        self.assertEqual(main.shortcut(b'[InternetShortcut]\nURL=https://example.org/\r\n'),'https://example.org/')

    def test_watch_position(self):
        item = dict(id="VIDEO_ID_01", title="Bài hát")
        record = dict(id=item["id"], playlist="PLAYLIST_ID", name="", source="youtube",
                      seconds=37.5, duration=120)
        with patch("catalog.playlists", return_value=[dict(id=record["playlist"], items=[item])]):
            self.client.post("/api/watching", json=record).raise_for_status()
            for invalid in [dict(seconds=130), dict(id="VIDEO_ID_02"), dict(playlist="")]:
                self.assertEqual(self.client.post("/api/watching", json={**record, **invalid}).status_code, 400)
        saved = self.client.get("/api/watching").json()["youtube_VIDEO_ID_01"]
        self.assertEqual((saved["name"], saved["seconds"]), (item["title"], 37.5))

    def test_video_seek(self):
        def respond(req):
            self.assertEqual(req.headers['range'],'bytes=0-1')
            return httpx.Response(206,headers={'Content-Range':'bytes 0-1/40'},content=b'ab')

        url='/api/drive/file/example_video/media'
        with patch('catalog.get_file',return_value={'mimeType':'video/mp4'}), \
             patch('catalog._token',return_value='test'), \
             httpx.Client(transport=httpx.MockTransport(respond)) as client, patch('catalog._client',client):
            response=self.client.get(url,headers={'Range':'bytes=0-1'})
            self.assertEqual(response.status_code,206)
            self.assertEqual(response.headers['content-range'],'bytes 0-1/40')
            self.assertEqual(response.content,b'ab')
            self.assertEqual(self.client.get(url,headers={'Range':'bad'}).status_code,416)

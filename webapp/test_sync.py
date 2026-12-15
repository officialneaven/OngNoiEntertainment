"""Local regression tests. No real account, network or Drive files needed."""
import json
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

from api import sync
from pair_drive import cipher


class DeviceSync(unittest.TestCase):
    def setUp(self):
        self.files = {}
        self.config = dict(refresh_token="local-key", client_id="test", client_secret="test")
        self.sealed = cipher(self.config).encrypt(b"app-data-only").decode()
        self.enterContext(patch.object(sync.catalog, "cloud", self.config))
        self.enterContext(patch.object(sync, "access", None))
        fake = self.enterContext(httpx.Client(transport=httpx.MockTransport(self.google)))
        self.enterContext(patch.object(sync, "client", fake))
        self.a, self.b = self.browser(), self.browser()

    def browser(self):
        return self.enterContext(TestClient(sync.app, base_url="https://example.test",
                                            headers={"origin": "https://example.test"}))

    def google(self, request):
        if request.url.host == "oauth2.googleapis.com":
            self.assertIn(b"refresh_token=app-data-only", request.content)
            return httpx.Response(200, json={"access_token": "private", "expires_in": 3600})
        self.assertEqual(request.headers["Authorization"], "Bearer private")
        if request.method == "POST":
            meta = json.loads(request.content)
            self.assertEqual(meta["parents"], ["appDataFolder"])
            key = str(len(self.files))
            self.files[key] = [meta["name"], {}]
            return httpx.Response(200, json={"id": key})
        key = request.url.path.split("/")[-1]
        if key == "files":
            self.assertEqual(request.url.params["spaces"], "appDataFolder")
            return httpx.Response(200, json={"files": [{"id": i, "name": v[0]} for i, v in self.files.items()]})
        if request.method == "PATCH":
            self.files[key][1] = json.loads(request.content)
        return httpx.Response(200, json=self.files[key][1])

    def test_pairing(self):
        self.assertEqual(self.a.get("/api/sync").status_code, 401)
        self.assertEqual(self.a.post("/api/sync", json={"pair": "invalid"}).status_code, 401)
        self.assertEqual(self.a.post("/api/sync", json={"pair": self.sealed},
                                     headers={"origin": "https://other.test"}).status_code, 403)
        self.assertTrue(self.a.post("/api/sync", json={"pair": self.sealed}).json()["paired"])
        self.assertEqual(self.a.get("/api/sync").json(), {})
        self.a.post("/api/sync", json={"disconnect": True})
        self.assertEqual(self.a.get("/api/sync").status_code, 401)

    def test_newest_wins_per_item(self):
        a, b = str(uuid4()), str(uuid4())
        for browser in (self.a, self.b):
            browser.post("/api/sync", json={"pair": self.sealed}).raise_for_status()

        def send(browser, device, changes):
            browser.post("/api/sync", json=dict(device=device, changes=changes)).raise_for_status()

        send(self.a, a, {"progress/book_1": {"updated": 3, "page": 18},
                         "watching/youtube_1": {"updated": 2, "seconds": 75},
                         "shelf/book2": {"updated": 1, "id": "book2"}})
        send(self.b, b, {"progress/book_1": {"updated": 2, "page": 4},
                         "xq-games/game1": {"updated": 6, "moves": [[54, 45]]},
                         "shelf/book2": {"updated": 5, "deleted": True}})
        send(self.a, a, {"watching/youtube_1": {"updated": 1, "seconds": 5}})
        for browser in (self.a, self.b):
            merged = browser.get("/api/sync").json()
            self.assertEqual(merged["progress/book_1"]["page"], 18)
            self.assertEqual(merged["watching/youtube_1"]["seconds"], 75)
            self.assertTrue(merged["shelf/book2"]["deleted"])
            self.assertEqual(merged["xq-games/game1"]["moves"], [[54, 45]])

import unittest
from datetime import datetime
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

import hub
from api.news import app


class NewsTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(hub, "_cache", {}))

    def test_full_feed_and_missing_dates(self):
        items = "".join(
            f"<item><title>Title {i}</title><link>https://example.org/{i}</link>"
            "<pubDate>Wed, 16 Dec 2026 20:00:00 +0700</pubDate>"
            '<description>'
            '&lt;img src="https://example.org/image.jpg"&gt;</description></item>'
            for i in range(12)
        )
        rss = f"<rss><channel>{items}<item><title>No date</title><link>https://example.org/old</link></item></channel></rss>"
        with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, text=rss))) as client:
            with patch.object(hub, "_client", client):
                result = hub._feed(hub.SOURCES[-1])
        self.assertEqual(len(result), 12)
        self.assertEqual(result[0]["source"], "Quân đội nhân dân")
        self.assertEqual(result[0]["category"], "Quốc phòng")
        self.assertEqual(result[0]["image"], "https://example.org/image.jpg")

    def test_vietnam_day_boundaries_and_rolling_feed(self):
        midnight = datetime(2026, 12, 17, tzinfo=hub.VIETNAM).timestamp()
        articles = [{"link": str(offset), "time": midnight + offset}
                    for offset in (-86401, -86400, -1, 0, 0, 3600)]
        with patch.object(hub, "SOURCES", [hub.SOURCES[0]]), patch.object(hub, "_feed", return_value=articles) as feed:
            with patch.object(hub.time, "time", return_value=midnight + 1):
                response = TestClient(app).get("/api/news")
                self.assertEqual(response.status_code, 200)
                self.assertIn("s-maxage", response.headers["cache-control"])
                self.assertEqual([item["link"] for item in response.json()], ["0", "-1", "-86400"])
                self.assertEqual(hub.news(), response.json())
                feed.assert_called_once()
            with patch.object(hub.time, "time", return_value=midnight + 86400):
                feed.return_value = [{"link": "new", "time": midnight + 86400}]
                self.assertEqual([item["link"] for item in hub.news()], ["new", "0"])

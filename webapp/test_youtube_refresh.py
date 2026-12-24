"""Offline tests for public YouTube playlist fallback, OAuth diagnostics and refresh workflow."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi import HTTPException
from fastapi.testclient import TestClient

import catalog
import refresh_playlists
import refresh_youtube
import youtube_public
from api import library as library_api


def _yt_html(data: dict, *, script_prefix: str = "var ytInitialData = ",
             title: str = "Nhạc - YouTube", extra_html: str = "") -> str:
    return (
        f"<!doctype html><html><head><title>{title}</title></head><body>"
        f"{extra_html}"
        f"<script>{script_prefix}{json.dumps(data, ensure_ascii=False)};</script>"
        "</body></html>"
    )


def _playlist_data(video_renderers: list[dict], *, alerts: list[str] | None = None,
                   continuation_token: str | None = None, reported_text: str | None = None,
                   include_related: bool = False) -> dict:
    contents = [{"playlistVideoRenderer": r} for r in video_renderers]
    if continuation_token:
        contents.append({
            "continuationItemRenderer": {
                "continuationEndpoint": {
                    "continuationCommand": {"token": continuation_token}
                }
            }
        })
    data: dict = {
        "contents": {
            "twoColumnBrowseResultsRenderer": {
                "tabs": [{
                    "tabRenderer": {
                        "content": {
                            "sectionListRenderer": {
                                "contents": [{
                                    "itemSectionRenderer": {
                                        "contents": [{
                                            "playlistVideoListRenderer": {"contents": contents}
                                        }]
                                    }
                                }]
                            }
                        }
                    }
                }]
            }
        }
    }
    if alerts:
        data["alerts"] = [{"alertRenderer": {"text": {"simpleText": text}}} for text in alerts]
    if reported_text:
        data["header"] = {"playlistHeaderRenderer": {"numVideosText": {"runs": [{"text": reported_text}]}}}
    if include_related:
        data["contents"]["twoColumnBrowseResultsRenderer"]["secondaryResults"] = {
            "secondaryResults": {
                "results": [{
                    "compactVideoRenderer": {
                        "videoId": "RELATED_VID1",
                        "title": {"simpleText": "Không được lấy video gợi ý"},
                    }
                }]
            }
        }
    return data


def _video(vid: str, title: str) -> dict:
    return {"videoId": vid, "title": {"runs": [{"text": title}]}, "isPlayable": True}


class YouTubePublicTest(unittest.TestCase):
    def test_extract_yt_initial_data_variants(self):
        sample = {"hello": "world; }; still inside"}
        self.assertEqual(
            youtube_public.extract_yt_initial_data(f"<script>var ytInitialData = {json.dumps(sample)};</script>"),
            sample,
        )
        self.assertEqual(
            youtube_public.extract_yt_initial_data(f'<script>window["ytInitialData"] = {json.dumps(sample)};</script>'),
            sample,
        )

    def test_fetch_public_playlist_order_art_and_skip_deleted(self):
        data = _playlist_data(
            [
                _video("VIDEO_ID_01", "Bài 1"),
                _video("VIDEO_ID_02", "Deleted video"),
                _video("VIDEO_ID_03", "Video riêng tư"),
                _video("VIDEO_ID_04", "Bài 2"),
            ],
            reported_text="2 bài hát",
            include_related=True,
        )
        playlist = {
            "id": "PL_TEST_PUBLIC",
            "name": "Nhạc test",
            "items": [
                {"id": "VIDEO_ID_01", "title": "Bài 1", "poster": "/static/p.jpg", "backup": "drv123"},
                {"id": "VIDEO_ID_04", "title": "Bài 2"},
            ],
        }

        def handler(request: httpx.Request) -> httpx.Response:
            self.assertEqual(request.url.host, "www.youtube.com")
            self.assertEqual(request.url.params["list"], "PL_TEST_PUBLIC")
            return httpx.Response(200, text=_yt_html(data))

        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            result = youtube_public.fetch_playlist(playlist, client)

        self.assertEqual(
            result,
            [
                {"id": "VIDEO_ID_01", "title": "Bài 1", "poster": "/static/p.jpg", "backup": "drv123"},
                {"id": "VIDEO_ID_04", "title": "Bài 2"},
            ],
        )

    def test_fetch_public_playlist_lockup_view_model_layout(self):
        def lockup(vid: str, title: str, content_type: str = "LOCKUP_CONTENT_TYPE_VIDEO") -> dict:
            return {
                "lockupViewModel": {
                    "contentId": vid,
                    "contentType": content_type,
                    "metadata": {
                        "lockupMetadataViewModel": {
                            "title": {"content": title}
                        }
                    },
                }
            }

        data = {
            "contents": {
                "twoColumnBrowseResultsRenderer": {
                    "tabs": [{
                        "tabRenderer": {
                            "selected": True,
                            "content": {
                                "sectionListRenderer": {
                                    "contents": [{
                                        "itemSectionRenderer": {
                                            "contents": [
                                                lockup("a5G8QotQkO4", "Em ơi Hà Nội phố (Hồng Nhung)"),
                                                lockup("PL_NOT_A_VID", "Playlist khác", "LOCKUP_CONTENT_TYPE_PLAYLIST"),
                                                lockup("KHFA6WHXJu0", "Video đã bị xóa"),
                                                lockup("7v9ABoXp0oo", "Một Ngày Mùa Đông - Mỹ Tâm"),
                                            ]
                                        }
                                    }]
                                }
                            }
                        }
                    }]
                }
            },
            "header": {
                "pageHeaderRenderer": {
                    "pageTitle": "nhac viet nam",
                    "content": {
                        "pageHeaderViewModel": {
                            "metadata": {
                                "contentMetadataViewModel": {
                                    "metadataRows": [
                                        {"metadataParts": [{"text": {"content": "nhac viet nam"}}]},
                                        {"metadataParts": [{"text": {"content": "2 bài hát"}}]},
                                    ]
                                }
                            }
                        }
                    },
                }
            },
        }
        playlist = {
            "id": "PLAI8qjtG_Upg",
            "name": "Nhạc Việt Nam",
            "items": [{"id": "a5G8QotQkO4", "title": "Em ơi Hà Nội phố (Hồng Nhung)", "poster": "/static/vn.jpg"}],
        }
        with httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, text=_yt_html(data)))) as client:
            result = youtube_public.fetch_playlist(playlist, client)
        self.assertEqual(
            result,
            [
                {"id": "a5G8QotQkO4", "title": "Em ơi Hà Nội phố (Hồng Nhung)", "poster": "/static/vn.jpg"},
                {"id": "7v9ABoXp0oo", "title": "Một Ngày Mùa Đông - Mỹ Tâm"},
            ],
        )

    def test_fetch_public_playlist_pagination(self):
        extra_cfg = '<script>ytcfg.set({"INNERTUBE_API_KEY":"TEST_KEY","INNERTUBE_CLIENT_VERSION":"2.20261201.00.00"});</script>'
        page1 = _playlist_data([_video("VIDEO_ID_01", "Bài 1")], continuation_token="NEXT_TOK")
        page2 = {
            "onResponseReceivedActions": [{
                "appendContinuationItemsAction": {
                    "continuationItems": [{"playlistVideoRenderer": _video("VIDEO_ID_02", "Bài 2")}]
                }
            }]
        }
        playlist = {"id": "PL_LONG_123", "name": "Dài", "items": []}

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/playlist":
                return httpx.Response(200, text=_yt_html(page1, extra_html=extra_cfg))
            if request.url.path == "/youtubei/v1/browse":
                body = json.loads(request.content)
                self.assertEqual(body["continuation"], "NEXT_TOK")
                self.assertEqual(request.url.params["key"], "TEST_KEY")
                return httpx.Response(200, json=page2)
            raise AssertionError(f"Unexpected request: {request.url}")

        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            result = youtube_public.fetch_playlist(playlist, client)
        self.assertEqual([(x["id"], x["title"]) for x in result], [("VIDEO_ID_01", "Bài 1"), ("VIDEO_ID_02", "Bài 2")])

    def test_not_exists_and_private_and_consent(self):
        for alert in ("This playlist does not exist.", "Danh sách phát này không tồn tại."):
            data = _playlist_data([], alerts=[alert], include_related=True)
            # Remove playlistVideoListRenderer to mimic real YouTube 404 page
            data["contents"]["twoColumnBrowseResultsRenderer"]["tabs"] = []
            with httpx.Client(transport=httpx.MockTransport(lambda req, d=data: httpx.Response(200, text=_yt_html(d)))) as client:
                with self.assertRaises(httpx.HTTPStatusError) as ctx:
                    youtube_public.fetch_playlist({"id": "PL_MISSING", "items": []}, client)
                self.assertEqual(ctx.exception.response.status_code, 404)

        for alert in ("This playlist is private.", "Danh sách phát này ở chế độ riêng tư."):
            data = _playlist_data([], alerts=[alert])
            with httpx.Client(transport=httpx.MockTransport(lambda req, d=data: httpx.Response(200, text=_yt_html(d)))) as client:
                with self.assertRaises(youtube_public.PrivatePlaylistError):
                    youtube_public.fetch_playlist({"id": "PL_PRIVATE", "items": [{"id": "VIDEO_ID_01", "title": "Bài 1"}]}, client)

        with httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, text="<html><title>Before you continue to YouTube</title></html>"))) as client:
            with self.assertRaises(RuntimeError):
                youtube_public.fetch_playlist({"id": "PL_CONSENT", "items": []}, client)

    def test_restores_geo_blocked_video_in_original_position(self):
        data = _playlist_data(
            [_video("VIDEO_ID_01", "Bài 1"), _video("VIDEO_ID_03", "Bài 3")],
            alerts=["1 unavailable video is hidden"],
            reported_text="3 videos",
        )
        playlist = {
            "id": "PL_GEO_TEST",
            "name": "Nhạc thính phòng",
            "items": [
                {"id": "VIDEO_ID_01", "title": "Bài 1"},
                {"id": "VIDEO_ID_02", "title": "Lila Downs - Naila (En Vivo)"},
                {"id": "VIDEO_ID_03", "title": "Bài 3"},
            ],
        }

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/playlist":
                return httpx.Response(200, text=_yt_html(data))
            if request.url.path == "/oembed":
                vid = httpx.URL(str(request.url)).params["url"].split("v=")[-1]
                if vid == "VIDEO_ID_02":
                    return httpx.Response(200, json={"title": "Lila Downs - Naila (En Vivo)"})
                return httpx.Response(404)
            raise AssertionError(f"Unexpected request {request.url}")

        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            result = youtube_public.fetch_playlist(playlist, client)
        self.assertEqual([x["id"] for x in result], ["VIDEO_ID_01", "VIDEO_ID_02", "VIDEO_ID_03"])

    def test_does_not_restore_genuinely_deleted_video(self):
        data = _playlist_data(
            [_video("VIDEO_ID_01", "Bài 1"), _video("VIDEO_ID_03", "Bài 3")],
            alerts=["1 unavailable video is hidden"],
        )
        playlist = {
            "id": "PL_DEL_TEST",
            "name": "Nhạc test",
            "items": [
                {"id": "VIDEO_ID_01", "title": "Bài 1"},
                {"id": "VIDEO_ID_02", "title": "Đã xóa thật"},
                {"id": "VIDEO_ID_03", "title": "Bài 3"},
            ],
        }

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/playlist":
                return httpx.Response(200, text=_yt_html(data))
            if request.url.path == "/oembed":
                return httpx.Response(404, text="Not Found")
            raise AssertionError(f"Unexpected request {request.url}")

        with httpx.Client(transport=httpx.MockTransport(handler)) as client:
            result = youtube_public.fetch_playlist(playlist, client)
        self.assertEqual([x["id"] for x in result], ["VIDEO_ID_01", "VIDEO_ID_03"])


class RefreshFallbackTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(catalog, "_access", None))
        self.enterContext(patch.object(catalog, "_token_error", None))

    def test_oauth_invalid_grant_falls_back_to_public_playlist(self):
        playlist = {"id": "PL_PUB_OK", "name": "Nhạc Việt", "items": [{"id": "VIDEO_ID_01", "title": "Bài cũ"}]}
        yt_data = _playlist_data([_video("VIDEO_ID_01", "Bài mới"), _video("VIDEO_ID_02", "Bài thêm")])

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.host == "oauth2.googleapis.com":
                return httpx.Response(400, json={
                    "error": "invalid_grant",
                    "error_description": "Token has been expired or revoked.",
                })
            if request.url.host == "www.youtube.com" and request.url.path == "/playlist":
                return httpx.Response(200, text=_yt_html(yt_data))
            raise AssertionError(f"Unexpected request {request.url}")

        saved_token = {"client_id": "cid", "client_secret": "super-secret-value", "refresh_token": "rt-secret"}
        mock_client = httpx.Client(transport=httpx.MockTransport(handler))
        with patch.object(catalog, "cloud", saved_token), \
             patch.object(catalog, "_client", mock_client):
            tracks, mode, oauth_error = refresh_playlists.tracks_with_mode(playlist, mock_client)

        self.assertEqual(mode, "public")
        self.assertIn("invalid_grant", oauth_error)
        self.assertNotIn("super-secret-value", oauth_error)
        self.assertNotIn("rt-secret", oauth_error)
        self.assertEqual([(x["id"], x["title"]) for x in tracks], [("VIDEO_ID_01", "Bài mới"), ("VIDEO_ID_02", "Bài thêm")])

    def test_oauth_success_uses_data_api(self):
        playlist = {"id": "PL_OAUTH_OK", "name": "Nhạc OAuth", "items": []}
        calls = []

        def handler(request: httpx.Request) -> httpx.Response:
            calls.append(request.url.host)
            if request.url.host == "oauth2.googleapis.com":
                return httpx.Response(200, json={"access_token": "fresh-token"})
            if request.url.host == "www.googleapis.com":
                self.assertEqual(request.headers["Authorization"], "Bearer fresh-token")
                return httpx.Response(200, json={
                    "items": [{"snippet": {"title": "Bài API", "resourceId": {"videoId": "VIDEO_ID_01"}}}]
                })
            raise AssertionError(f"Unexpected request {request.url}")

        mock_client = httpx.Client(transport=httpx.MockTransport(handler))
        with patch.object(catalog, "cloud", {"client_id": "a", "client_secret": "b", "refresh_token": "c"}), \
             patch.object(catalog, "_client", mock_client):
            tracks, mode, oauth_error = refresh_playlists.tracks_with_mode(playlist, mock_client)

        self.assertEqual(mode, "oauth")
        self.assertIsNone(oauth_error)
        self.assertEqual(calls, ["oauth2.googleapis.com", "www.googleapis.com"])
        self.assertEqual(tracks, [{"id": "VIDEO_ID_01", "title": "Bài API"}])

    def test_oauth_403_falls_back_to_public_playlist(self):
        playlist = {"id": "PL_403_TEST", "name": "Nhạc 403", "items": []}
        yt_data = _playlist_data([_video("VIDEO_ID_01", "Bài công khai")])

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.host == "oauth2.googleapis.com":
                return httpx.Response(200, json={"access_token": "tok-no-yt-scope"})
            if request.url.host == "www.googleapis.com":
                return httpx.Response(403, json={"error": {"message": "Request had insufficient authentication scopes."}})
            if request.url.host == "www.youtube.com":
                return httpx.Response(200, text=_yt_html(yt_data))
            raise AssertionError(f"Unexpected request {request.url}")

        mock_client = httpx.Client(transport=httpx.MockTransport(handler))
        with patch.object(catalog, "cloud", {"client_id": "a", "client_secret": "b", "refresh_token": "c"}), \
             patch.object(catalog, "_client", mock_client):
            tracks, mode, oauth_error = refresh_playlists.tracks_with_mode(playlist, mock_client)

        self.assertEqual(mode, "public")
        self.assertIn("403", oauth_error)
        self.assertIn("insufficient", oauth_error)
        self.assertEqual(tracks, [{"id": "VIDEO_ID_01", "title": "Bài công khai"}])

    def test_missing_token_json_falls_back_to_public_and_empty_public_fails_safe(self):
        playlist = {"id": "PL_NO_TOK", "name": "Nhạc không token", "items": [{"id": "VIDEO_ID_01", "title": "Bài cũ"}]}
        yt_data = _playlist_data([_video("VIDEO_ID_01", "Bài mới")])

        with tempfile.TemporaryDirectory() as tmp:
            base_dir = Path(tmp) / "webapp"
            base_dir.mkdir()
            mock_client = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, text=_yt_html(yt_data))))
            with patch.object(catalog, "cloud", None), \
                 patch.object(catalog, "BASE", base_dir), \
                 patch.object(catalog, "_client", mock_client):
                tracks, mode, oauth_error = refresh_playlists.tracks_with_mode(playlist, mock_client)
            self.assertEqual(mode, "public")
            self.assertIn("token.json", oauth_error)
            self.assertEqual(tracks, [{"id": "VIDEO_ID_01", "title": "Bài mới"}])

            # Empty public playlist must NOT wipe static/youtube.json and must exit 1.
            static = base_dir / "static" / "youtube.json"
            log_file = base_dir / "docs" / "youtube-refresh.log"
            misses_file = base_dir / "playlist-misses.json"
            static.parent.mkdir(parents=True)
            static.write_text(json.dumps([playlist], ensure_ascii=False, indent=2), encoding="utf-8")
            empty_data = _playlist_data([], reported_text="0 videos")
            empty_client = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, text=_yt_html(empty_data))))
            with patch.object(refresh_youtube, "STATIC", static), \
                 patch.object(refresh_youtube, "LOG", log_file), \
                 patch.object(refresh_youtube, "MISSES", misses_file), \
                 patch.object(catalog, "cloud", None), \
                 patch.object(catalog, "BASE", base_dir), \
                 patch.object(catalog, "_client", empty_client), \
                 patch.object(refresh_youtube.httpx, "Client", lambda *a, **kw: empty_client):
                code = refresh_youtube.main()
            self.assertEqual(code, 1)
            self.assertEqual(json.loads(static.read_text(encoding="utf-8")), [playlist])
            self.assertIn("Danh sách phát rỗng", log_file.read_text(encoding="utf-8"))

    def test_refresh_youtube_main_succeeds_with_public_fallback_and_protects_private_playlist(self):
        initial_playlists = [
            {
                "name": "Nhạc công khai",
                "id": "PL_PUBLIC_01",
                "cover": 1,
                "items": [{"id": "VIDEO_ID_01", "title": "Bài 1", "poster": "/static/p1.jpg"}],
            },
            {
                "name": "Nhạc riêng tư",
                "id": "PL_PRIVATE_02",
                "cover": 2,
                "items": [{"id": "VIDEO_ID_09", "title": "Bài giữ lại"}],
            },
        ]
        pub_data = _playlist_data([
            _video("VIDEO_ID_01", "Bài 1"),
            _video("VIDEO_ID_02", "Bài 2 mới"),
        ])
        priv_data = _playlist_data([], alerts=["This playlist is private."])

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.host == "oauth2.googleapis.com":
                return httpx.Response(400, json={
                    "error": "invalid_grant",
                    "error_description": "Token has been expired or revoked.",
                })
            if request.url.host == "www.youtube.com" and request.url.path == "/playlist":
                lid = request.url.params["list"]
                if lid == "PL_PUBLIC_01":
                    return httpx.Response(200, text=_yt_html(pub_data))
                if lid == "PL_PRIVATE_02":
                    return httpx.Response(200, text=_yt_html(priv_data))
            raise AssertionError(f"Unexpected request {request.url}")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            static = root / "static" / "youtube.json"
            log_file = root / "docs" / "youtube-refresh.log"
            misses_file = root / "playlist-misses.json"
            static.parent.mkdir(parents=True)
            static.write_text(json.dumps(initial_playlists, ensure_ascii=False, indent=2), encoding="utf-8")

            mock_client = httpx.Client(transport=httpx.MockTransport(handler))
            with patch.object(refresh_youtube, "STATIC", static), \
                 patch.object(refresh_youtube, "LOG", log_file), \
                 patch.object(refresh_youtube, "MISSES", misses_file), \
                 patch.object(catalog, "cloud", {"client_id": "a", "client_secret": "b", "refresh_token": "c"}), \
                 patch.object(catalog, "_client", mock_client), \
                 patch.object(refresh_youtube.httpx, "Client", lambda *a, **kw: mock_client):
                code = refresh_youtube.main()

            self.assertEqual(code, 0)
            saved = json.loads(static.read_text(encoding="utf-8"))
            self.assertEqual(len(saved), 2)
            self.assertEqual(saved[0]["items"], [
                {"id": "VIDEO_ID_01", "title": "Bài 1", "poster": "/static/p1.jpg"},
                {"id": "VIDEO_ID_02", "title": "Bài 2 mới"},
            ])
            # Private playlist MUST NOT be dropped or lose its items!
            self.assertEqual(saved[1]["items"], [{"id": "VIDEO_ID_09", "title": "Bài giữ lại"}])
            # Misses file has no false strike for private playlist!
            misses = json.loads(misses_file.read_text(encoding="utf-8"))
            self.assertEqual(misses, {})
            log_text = log_file.read_text(encoding="utf-8")
            self.assertIn("OK (công khai, OAuth lỗi:", log_text)
            self.assertIn("invalid_grant", log_text)
            self.assertIn("Nhạc riêng tư", log_text)

    def test_refresh_youtube_counts_404_on_nonexistent_public_playlist(self):
        initial_playlists = [
            {"name": "Playlist đã xoá", "id": "PL_DELETED_01", "items": [{"id": "VIDEO_ID_01", "title": "Bài 1"}]},
        ]
        missing_data = _playlist_data([], alerts=["This playlist does not exist."])
        missing_data["contents"]["twoColumnBrowseResultsRenderer"]["tabs"] = []

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.host == "oauth2.googleapis.com":
                return httpx.Response(400, json={"error": "invalid_grant"})
            if request.url.host == "www.youtube.com":
                return httpx.Response(200, text=_yt_html(missing_data))
            raise AssertionError(f"Unexpected request {request.url}")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            static = root / "static" / "youtube.json"
            log_file = root / "docs" / "youtube-refresh.log"
            misses_file = root / "playlist-misses.json"
            static.parent.mkdir(parents=True)
            static.write_text(json.dumps(initial_playlists, ensure_ascii=False, indent=2), encoding="utf-8")

            real_client = httpx.Client
            def make_mock_client(*args, **kwargs):
                return real_client(transport=httpx.MockTransport(handler))
            with patch.object(refresh_youtube, "STATIC", static), \
                 patch.object(refresh_youtube, "LOG", log_file), \
                 patch.object(refresh_youtube, "MISSES", misses_file), \
                 patch.object(catalog, "cloud", {"client_id": "a", "client_secret": "b", "refresh_token": "c"}), \
                 patch.object(catalog, "_client", make_mock_client()), \
                 patch.object(refresh_youtube.httpx, "Client", make_mock_client):
                self.assertEqual(refresh_youtube.main(), 0)
                self.assertEqual(json.loads(misses_file.read_text(encoding="utf-8")), {"PL_DELETED_01": 1})
                self.assertEqual(refresh_youtube.main(), 0)
                self.assertEqual(json.loads(misses_file.read_text(encoding="utf-8")), {"PL_DELETED_01": 2})
                self.assertEqual(refresh_youtube.main(), 0)
                saved = json.loads(static.read_text(encoding="utf-8"))
                self.assertEqual(saved, [])
                self.assertEqual(json.loads(misses_file.read_text(encoding="utf-8")), {})


class LibraryApiDiagnosticsTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(catalog, "_access", None))
        self.enterContext(patch.object(catalog, "_token_error", None))
        self.enterContext(patch.object(catalog, "cloud", {
            "mine": "1t-zE8mvUsw8w_uHzOj2Z4JtjYsLNGnjx",
            "library": "14LwbFQk2--Dq_tYAa-fxr8ZsBAE6bl7h",
            "client_id": "cid",
            "client_secret": "my-secret-xyz",
            "refresh_token": "my-refresh-xyz",
        }))
        self.client = self.enterContext(TestClient(library_api.app))

    def test_status_and_search_when_oauth_revoked(self):
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.host == "oauth2.googleapis.com":
                return httpx.Response(400, json={
                    "error": "invalid_grant",
                    "error_description": "Token has been expired or revoked.",
                })
            raise AssertionError(f"Unexpected request {request.url}")

        with patch.object(catalog, "_client", httpx.Client(transport=httpx.MockTransport(handler))):
            status_resp = self.client.get("/api/library", params={"path": "status"})
            self.assertEqual(status_resp.status_code, 200)
            body = status_resp.json()
            self.assertFalse(body["tokenOk"])
            self.assertIn("invalid_grant", body["error"])
            self.assertNotIn("my-secret-xyz", json.dumps(body))
            self.assertNotIn("my-refresh-xyz", json.dumps(body))

            search_resp = self.client.get("/api/library", params={"path": "drive/search", "q": "nhac"})
            self.assertEqual(search_resp.status_code, 200)
            search_body = search_resp.json()
            self.assertEqual(search_body["files"], [])
            self.assertTrue(search_body["partial"])
            self.assertIn("Google Drive", search_body["driveError"])

    def test_status_when_oauth_valid(self):
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"access_token": "valid-tok"})

        with patch.object(catalog, "_client", httpx.Client(transport=httpx.MockTransport(handler))):
            resp = self.client.get("/api/library", params={"path": "status"})
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.json()["tokenOk"], True)
            self.assertIsNone(resp.json()["error"])

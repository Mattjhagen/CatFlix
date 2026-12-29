"""Milestone 6 tests: official YouTube URL handler, optional app, OAuth and privacy.

All API responses, OAuth exchanges and media data are synthetic.  No real
Google/YouTube network request, Google password, browser cookie or token is
used or exposed.
"""

from __future__ import annotations

import curses
import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from urllib.parse import parse_qs, urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import catflix
import news
import playback
import youtube_app
import youtube_official
import youtube_service
from engine import Frame, HeadlessRenderer, SELECT_BAR, style_background
from tests.test_cli import FakeScreen
from tests.test_home_midnight import make_app


class OfficialUrlHandlerTests(unittest.TestCase):
    def test_official_urls_are_normalized_to_viewing_pages(self) -> None:
        cases = [
            ("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=42", "video", "https://www.youtube.com/watch?v=dQw4w9WgXcQ"),
            ("https://youtu.be/dQw4w9WgXcQ", "video", "https://www.youtube.com/watch?v=dQw4w9WgXcQ"),
            ("http://youtube.com/watch?v=dQw4w9WgXcQ", "video", "https://www.youtube.com/watch?v=dQw4w9WgXcQ"),
            ("https://www.youtube.com/shorts/dQw4w9WgXcQ", "shorts", "https://www.youtube.com/shorts/dQw4w9WgXcQ"),
            ("https://www.youtube.com/embed/dQw4w9WgXcQ", "embed", "https://www.youtube.com/watch?v=dQw4w9WgXcQ"),
            ("https://www.youtube.com/live/dQw4w9WgXcQ", "live", "https://www.youtube.com/watch?v=dQw4w9WgXcQ"),
            ("https://www.youtube.com/playlist?list=PL1234567890", "playlist", "https://www.youtube.com/playlist?list=PL1234567890"),
            ("https://www.youtube.com/@NASA", "channel", "https://www.youtube.com/@NASA"),
            ("https://www.youtube.com/@Flightradar24DotCom/streams", "channel", "https://www.youtube.com/@Flightradar24DotCom/streams"),
            ("https://www.youtube.com/channel/UC1234567890abcdef", "channel", "https://www.youtube.com/channel/UC1234567890abcdef"),
            ("https://www.youtube.com/results?search_query=night+train", "search", "https://www.youtube.com/results?search_query=night%20train"),
            ("https://www.youtube.com/feed/subscriptions", "feed", "https://www.youtube.com/feed/subscriptions"),
            ("https://www.youtube.com/", "home", "https://www.youtube.com/"),
        ]
        for url, kind, expected in cases:
            with self.subTest(url=url):
                target = youtube_official.parse_youtube_target(url)
                self.assertIsNotNone(target)
                self.assertEqual(target.kind, kind)
                self.assertEqual(target.url, expected)
                if target.video_id:
                    self.assertTrue(target.embed_url.startswith("https://www.youtube.com/embed/"))
        live = youtube_official.parse_youtube_target("https://www.youtube.com/live/dQw4w9WgXcQ")
        self.assertTrue(live.is_live)
        playlist = youtube_official.parse_youtube_target("https://www.youtube.com/playlist?list=PL1234567890")
        self.assertIn("videoseries?list=PL1234567890", playlist.embed_url)

    def test_unofficial_lookalike_and_malicious_urls_are_rejected(self) -> None:
        rejected = [
            "", "javascript:alert(1)", "file:///etc/passwd", "data:text/html,x",
            "https://example.com/watch?v=dQw4w9WgXcQ",
            "https://youtube.com.evil.example/watch?v=dQw4w9WgXcQ",
            "https://notyoutube.com/watch?v=dQw4w9WgXcQ",
            "https://www.youtube.com@evil.example/watch?v=dQw4w9WgXcQ",
            "https://www.youtube.com/watch?v=bad!id",
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=bad!list",
            "https://www.youtube.com/channel/notachannelid",
            "https://www.youtube.com/@NASA/not-a-page",
            "https://www.youtube.com/redirect?q=https://example.com",
            "https://invidious.example/watch?v=dQw4w9WgXcQ",
            "https://piped.example/watch?v=dQw4w9WgXcQ",
            "https://www.youtube.com/watch?v=abc\nhttps://evil.example",
            "https://www.youtube-nocookie.com/embed/not-valid-embed-path/x/y",
        ]
        for url in rejected:
            with self.subTest(url=url):
                self.assertIsNone(youtube_official.parse_youtube_target(url))
        # A valid official nocookie embed is still normalized.
        nocookie = youtube_official.parse_youtube_target("https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ")
        self.assertIsNotNone(nocookie)
        self.assertEqual(nocookie.url, "https://www.youtube.com/watch?v=dQw4w9WgXcQ")

    def test_provider_links_and_news_extraction_use_only_official_pages(self) -> None:
        providers = youtube_official.provider_links()
        self.assertGreaterEqual(len(providers), 4)
        for entry in providers:
            target = youtube_official.parse_youtube_target(entry["url"])
            self.assertIsNotNone(target)
            self.assertRegex(target.url, r"^https://www\.youtube\.com/")
            self.assertNotIn("embed", target.url)
        aviation = youtube_official.provider_links("aviation")
        self.assertTrue(any("Flightradar24" in item["title"] for item in aviation))
        snapshot = {"items": [{
            "title": "Sample bulletin",
            "summary": "Watch https://youtu.be/dQw4w9WgXcQ and https://example.com/evil. Also https://www.youtube.com/@NASA",
            "link": "https://example.com/story",
        }]}
        targets = news.youtube_links(snapshot)
        self.assertEqual([t.url for t in targets], [
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "https://www.youtube.com/@NASA",
        ])


class FakeYouTubeAPI:
    def __init__(self) -> None:
        self.calls = []

    def __call__(self, url, headers, timeout):
        self.calls.append((url, dict(headers)))
        parsed = urlparse(url)
        path = parsed.path.rsplit("/", 1)[-1]
        q = parse_qs(parsed.query)
        if path == "search":
            if q.get("type", [""])[0] == "channel":
                return {"items": [{
                    "id": {"kind": "youtube#channel", "channelId": "UC1234567890abcdef"},
                    "snippet": {"title": "Fixture Channel", "description": "Synthetic channel", "publishedAt": "2026-01-01T00:00:00Z"},
                }]}
            live = q.get("eventType", [""])[0] == "live"
            return {"items": [
                {"id": {"kind": "youtube#video", "videoId": "YTAPI000001"},
                 "snippet": {"title": "Fixture Live" if live else "Fixture Video", "channelTitle": "Fixture Channel",
                             "description": "Synthetic API description", "publishedAt": "2026-01-01T00:00:00Z",
                             "liveBroadcastContent": "live" if live else "none"}},
                {"id": {"kind": "youtube#video", "videoId": "YTAPI000002"},
                 "snippet": {"title": "Second Fixture", "channelTitle": "Fixture Channel",
                             "description": "Second synthetic item", "publishedAt": "2026-01-02T00:00:00Z"}},
            ]}
        if path == "subscriptions":
            return {"items": [{
                "snippet": {"title": "Fixture Subscription", "description": "Synthetic subscription",
                            "resourceId": {"channelId": "UC1234567890abcdef"}},
            }]}
        if path == "playlists":
            return {"items": [{
                "id": "PLFIXTURELIST123", "snippet": {"title": "Fixture Playlist", "description": "Synthetic playlist", "channelTitle": "Fixture Channel"},
            }]}
        if path == "playlistItems":
            return {"items": [{
                "snippet": {"title": "Watch Later Fixture", "description": "Synthetic watch later",
                            "videoOwnerChannelTitle": "Fixture Channel", "resourceId": {"videoId": "YTAPI000001"}},
                "contentDetails": {"videoId": "YTAPI000001", "videoPublishedAt": "2026-01-01T00:00:00Z"},
            }]}
        if path == "videos":
            wanted = [part for part in q.get("id", [""])[0].split(",") if part]
            pool = {
                "YTAPI000001": {
                    "id": "YTAPI000001",
                    "snippet": {"title": "Fixture Video", "channelTitle": "Fixture Channel",
                                "description": "Full synthetic detail description",
                                "publishedAt": "2026-01-01T00:00:00Z", "liveBroadcastContent": "none"},
                    "contentDetails": {"duration": "PT12M30S"},
                    "statistics": {"viewCount": "1234"},
                },
                "YTAPI000002": {
                    "id": "YTAPI000002",
                    "snippet": {"title": "Second Fixture", "channelTitle": "Fixture Channel",
                                "description": "Second synthetic item",
                                "publishedAt": "2026-01-02T00:00:00Z", "liveBroadcastContent": "none"},
                    "contentDetails": {"duration": "PT1H2M3S"},
                    "statistics": {"viewCount": "5678"},
                },
            }
            return {"items": [pool[vid] for vid in wanted if vid in pool]}
        return {"items": []}


class FakeTokenTransport:
    def __init__(self) -> None:
        self.forms = []
        self.headers = []

    def __call__(self, url, headers, body, timeout):
        self.forms.append((url, parse_qs(body.decode("ascii"))))
        self.headers.append(dict(headers))
        return {
            "access_token": "oauth-access-secret", "refresh_token": "oauth-refresh-secret",
            "expires_in": 3600, "scope": youtube_service.YOUTUBE_READONLY_SCOPE, "token_type": "Bearer",
        }


def make_service(td: str, **kwargs) -> youtube_service.YouTubeService:
    base = dict(
        state_dir=os.path.join(td, "youtube"), config_dir=os.path.join(td, "config"),
        env={}, config_path=os.path.join(td, "missing-youtube.json"),
        timeout=2.0, fixture=False,
    )
    base.update(kwargs)
    return youtube_service.YouTubeService(**base)


class YouTubeServiceTests(unittest.TestCase):
    def test_guest_mode_is_offline_and_bookmarks_are_private(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            transport = mock.Mock(side_effect=AssertionError("no network in guest mode"))
            service = make_service(td, transport=transport)
            self.assertFalse(service.api_available)
            self.assertFalse(service.signed_in)
            self.assertEqual(service.account_label, "GUEST MODE")
            result = service.search_videos("fixture search")
            self.assertEqual(result.status, "guest")
            self.assertIn("youtube.com/results", result.browse_url)
            self.assertEqual(service.live_videos().status, "guest")
            self.assertEqual(service.subscriptions().status, "signin")
            self.assertEqual(service.watch_later().status, "signin")
            self.assertEqual(service.bookmarks().status, "empty")
            transport.assert_not_called()
            item = youtube_service.YouTubeItem(kind="video", title="Fixture Bookmark", url="https://youtu.be/dQw4w9WgXcQ")
            self.assertTrue(service.toggle_bookmark(item))
            self.assertTrue(service.is_bookmarked(item.url))
            self.assertFalse(service.toggle_bookmark(item))
            self.assertFalse(service.is_bookmarked(item.url))
            service.toggle_bookmark(item)
            self.assertEqual(stat.S_IMODE(os.stat(service.bookmarks_path).st_mode) & 0o077, 0)
            saved = json.loads(Path(service.bookmarks_path).read_text())
            self.assertEqual(saved[0]["url"], "https://www.youtube.com/watch?v=dQw4w9WgXcQ")
            # Unsafe URLs never enter private bookmarks.
            self.assertFalse(service.toggle_bookmark(youtube_service.YouTubeItem(kind="video", title="Bad", url="javascript:alert(1)")))
            # New service reads local bookmark offline.
            again = make_service(td, transport=transport)
            self.assertEqual(again.bookmarks().items[0].title, "Fixture Bookmark")

    def test_api_public_calls_use_official_endpoint_and_fake_results(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            transport = FakeYouTubeAPI()
            service = make_service(td, env={"CATFLIX_YOUTUBE_API_KEY": "fixture-api-key"}, transport=transport)
            self.assertTrue(service.api_available)
            result = service.search_videos("fixture query")
            self.assertEqual(result.status, "ok")
            self.assertEqual([item.video_id for item in result.items], ["YTAPI000001", "YTAPI000002"])
            self.assertTrue(any("/youtube/v3/search" in call[0] and "key=fixture-api-key" in call[0] for call in transport.calls))
            self.assertTrue(any("/youtube/v3/videos" in call[0] and "key=fixture-api-key" in call[0] for call in transport.calls))
            self.assertEqual(result.items[0].duration, "12:30")
            self.assertEqual(result.items[1].duration, "1:02:03")
            self.assertEqual(result.items[0].published, "2026-01-01T00:00:00Z")
            self.assertEqual(result.items[0].views, "1,234 views")
            self.assertNotIn("fixture-api-key", str(service.config))
            self.assertNotIn("fixture-api-key", repr(service.config))
            self.assertEqual(service.live_videos().items[0].kind, "live")
            channels = service.search_channels("")
            self.assertTrue(channels.items)
            self.assertTrue(all(item.kind == "channel" for item in channels.items))
            self.assertTrue(any(item.provider for item in channels.items))
            self.assertEqual(service.search_channels("fixture").items[0].title, "Fixture Channel")
            # Signed-out account features reject without calling the API.
            before = len(transport.calls)
            self.assertEqual(service.subscriptions().status, "signin")
            self.assertEqual(service.watch_later().status, "signin")
            self.assertEqual(len(transport.calls), before)
            details = service.video_details("YTAPI000001")
            self.assertEqual(details.title, "Fixture Video")
            self.assertEqual(details.views, "1234")
            self.assertIsNotNone(service.video_details("YTAPI000001"))
            self.assertIsNone(service.video_details("../bad"))

    def test_official_oauth_flow_exchange_privacy_and_account_features(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            transport = FakeYouTubeAPI()
            tokens = FakeTokenTransport()
            service = make_service(
                td, transport=transport, token_transport=tokens,
                env={"CATFLIX_YOUTUBE_CLIENT_ID": "fixture-client-id"},
                config_path=os.path.join(td, "missing.json"),
            )
            self.assertTrue(service.config.oauth_ready)
            self.assertNotIn("fixture-client-id", str(service.config))
            # Browser-based PKCE auth URL uses only official Google endpoints.
            flow = youtube_service.LocalOAuthFlow(open_browser=lambda _url: True)
            auth_url = flow.build_auth_url(service.config, "http://127.0.0.1:12345/oauth2/callback")
            parsed = urlparse(auth_url)
            self.assertEqual(parsed.netloc, "accounts.google.com")
            self.assertEqual(parsed.path, "/o/oauth2/v2/auth")
            q = parse_qs(parsed.query)
            self.assertEqual(q["code_challenge_method"], ["S256"])
            self.assertEqual(q["scope"], [youtube_service.YOUTUBE_READONLY_SCOPE])
            self.assertEqual(q["redirect_uri"], ["http://127.0.0.1:12345/oauth2/callback"])
            self.assertNotIn("password", auth_url.lower())
            # Exchange a synthetic code with the official token endpoint.
            token = service.exchange_code("fixture-code", "http://127.0.0.1:12345/oauth2/callback", flow.verifier)
            self.assertTrue(service.signed_in)
            self.assertEqual(token.scope, youtube_service.YOUTUBE_READONLY_SCOPE)
            self.assertEqual(tokens.forms[0][0], "https://oauth2.googleapis.com/token")
            self.assertEqual(tokens.forms[0][1]["grant_type"], ["authorization_code"])
            self.assertNotIn("password", str(tokens.forms[0][1]))
            self.assertNotIn("oauth-access-secret", repr(token))
            self.assertNotIn("oauth-refresh-secret", repr(token))
            self.assertEqual(stat.S_IMODE(os.stat(service.token_path).st_mode) & 0o077, 0)
            self.assertEqual(stat.S_IMODE(os.stat(os.path.dirname(service.token_path)).st_mode) & 0o077, 0)
            # Signed-in account features use the Authorization bearer header.
            subs = service.subscriptions()
            self.assertEqual(subs.status, "ok")
            self.assertEqual(subs.items[0].title, "Fixture Subscription")
            playlists = service.account_playlists()
            self.assertEqual(playlists.items[0].playlist_id, "PLFIXTURELIST123")
            later = service.watch_later()
            self.assertEqual(later.items[0].video_id, "YTAPI000001")
            self.assertEqual(transport.calls[-1][1].get("Authorization"), "Bearer oauth-access-secret")
            self.assertNotIn("oauth-access-secret", transport.calls[-1][0])
            # Public search still works without an API key while signed in.
            self.assertTrue(service.search_videos("fixture").status == "ok")
            # Sign out removes only MattFlix's local token.
            self.assertTrue(service.sign_out())
            self.assertFalse(service.signed_in)
            self.assertFalse(os.path.exists(service.token_path))

    def test_begin_browser_sign_in_uses_loopback_and_never_logs_callback(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = make_service(td, env={"CATFLIX_YOUTUBE_CLIENT_ID": "fixture-client-id"})
            opened = []
            flow = youtube_service.LocalOAuthFlow(open_browser=lambda url: opened.append(url), timeout=10.0)
            service._oauth_flow = flow
            with mock.patch.object(service, "_oauth_flow_factory", return_value=flow):
                ok, message = service.begin_sign_in()
                self.assertTrue(ok)
                self.assertIn("GOOGLE SIGN-IN", message)
                self.assertEqual(opened[0], flow.auth_url)
                self.assertEqual(urlparse(opened[0]).netloc, "accounts.google.com")
                self.assertEqual(urlparse(opened[0]).query.count("state="), 1)
                status, _msg = service.poll_sign_in()
                self.assertEqual(status, "waiting")
                service.cancel_sign_in()
                self.assertEqual(flow.status, "cancelled")

    def test_credentials_from_private_config_are_redacted(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg = os.path.join(td, "youtube.json")
            Path(cfg).write_text(json.dumps({
                "api_key": "file-api-secret", "client_id": "file-client-secret",
                "client_secret": "file-oauth-secret",
            }), encoding="utf-8")
            config = youtube_service.load_youtube_config({}, cfg)
            self.assertTrue(config.api_configured)
            rendered = repr(config) + str(config)
            for secret in ("file-api-secret", "file-client-secret", "file-oauth-secret"):
                self.assertNotIn(secret, rendered)
            env_config = youtube_service.load_youtube_config(
                {"CATFLIX_YOUTUBE_API_KEY": "env-api-secret", "CATFLIX_YOUTUBE_CLIENT_ID": "env-client-secret"}, cfg,
            )
            self.assertNotIn("env-api-secret", repr(env_config))
            self.assertNotIn("env-client-secret", str(env_config))


class YouTubeAppTests(unittest.TestCase):
    def _service(self, td: str) -> youtube_service.YouTubeService:
        return make_service(td, fixture=True)

    def test_fixture_render_is_midnight_and_covers_layout_sizes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            app = youtube_app.YouTubeApp(self._service(td))
            app.open()
            for w, h in ((80, 30), (120, 40), (60, 18), (30, 10)):
                for ascii_only in (False, True):
                    frame = Frame(w, h, ascii_only)
                    app.render(frame)
                    text = frame.to_text()
                    self.assertGreater(frame.nonblank(), 0)
                    if w >= 80 and h >= 30:
                        self.assertIn("MATTFLIX YOUTUBE", text)
                        self.assertIn("GUEST MODE", text)
                        self.assertIn("SEARCH", text)
                        self.assertIn("MIDNIGHT TEST PATTERN", text)
                        self.assertIn("ENTER PLAY", text)
                        self.assertIn(SELECT_BAR, frame.styles)
                        for style in frame.styles:
                            self.assertNotEqual(style_background(style), curses.COLOR_BLUE)
                    if ascii_only:
                        self.assertTrue(all(ord(ch) < 128 for ch in frame.chars))

    def test_guest_search_query_modes_bookmarks_details_and_actions(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = make_service(td, env={}, transport=mock.Mock(side_effect=AssertionError("offline")))
            app = youtube_app.YouTubeApp(service)
            app.open()
            self.assertEqual(app.items, [])
            # Query mode via '/'.
            app.handle_key(ord("/"))
            self.assertEqual(app.mode, "query")
            for ch in "fixture cats":
                app.handle_key(ord(ch))
            frame = Frame(80, 30)
            app.render(frame)
            self.assertIn("SEARCH: fixture cats", frame.to_text())
            app.handle_key(10)
            self.assertEqual(app.mode, "browse")
            self.assertEqual(len(app.items), 1)
            self.assertEqual(app.items[0].url, "https://www.youtube.com/results?search_query=fixture%20cats")
            action = app.handle_key(10)
            self.assertEqual(action["action"], "open")
            self.assertEqual(action["url"], app.items[0].url)
            # Figure tabs and guest sign-in requirement.
            app.handle_key(ord("4"))
            self.assertEqual(youtube_app.TABS[app.tab_index][0], "subscriptions")
            self.assertIn("SIGN IN", app.message)
            app.handle_key(ord("3"))
            self.assertEqual(app.items[0].source, "provider")
            # Bookmark a provider channel locally, then view details and remove.
            app.handle_key(ord("b"))
            self.assertTrue(service.is_bookmarked(app.items[0].url))
            app.handle_key(ord("d"))
            self.assertEqual(app.mode, "details")
            frame = Frame(80, 30)
            app.render(frame)
            self.assertIn("BOOKMARKED", frame.to_text())
            app.handle_key(ord("b"))
            app.handle_key(27)
            self.assertEqual(app.mode, "browse")
            app.handle_key(ord("7"))
            self.assertEqual(youtube_app.TABS[app.tab_index][0], "bookmarks")
            self.assertEqual(app.items, [])
            # Spotlight navigation and close action.
            app.handle_key(ord("1"))
            self.assertEqual(app.handle_spotlight("pointer_double"), {"action": "close"})
            self.assertEqual(app.handle_key(27), {"action": "close"})
            app.close()
            self.assertFalse(app.is_open)

    def test_fixture_tabs_and_fictional_sign_in(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            app = youtube_app.YouTubeApp(self._service(td))
            app.open()
            self.assertTrue(app.items)
            seen = {}
            for idx in range(7):
                app.handle_key(ord(str(idx + 1)))
                seen[youtube_app.TABS[app.tab_index][0]] = len(app.items)
            self.assertEqual(set(seen), {"search", "live", "channels", "subscriptions", "playlists", "watchlater", "bookmarks"})
            self.assertGreaterEqual(seen["search"], 1)
            self.assertGreaterEqual(seen["live"], 1)
            self.assertGreaterEqual(seen["subscriptions"], 1)
            self.assertGreaterEqual(seen["playlists"], 1)
            self.assertGreaterEqual(seen["watchlater"], 1)
            self.assertFalse(app.service.signed_in)
            app.handle_key(ord("a"))
            self.assertTrue(app.service.signed_in)
            self.assertIn("SAMPLE ACCOUNT", app.message)
            app.handle_key(ord("o"))
            self.assertFalse(app.service.signed_in)
            self.assertIn("BROWSER COOKIES UNTOUCHED", app.message)

    def test_playback_command_is_isolated_fullscreen_chromium_for_official_url(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            target = youtube_official.parse_youtube_target("https://youtu.be/dQw4w9WgXcQ")
            media = playback.PlaybackMedia(
                kind="youtube", title="Fixture", source=target.url, browser_source=target.url,
                source_label="OFFICIAL YOUTUBE VIEWING PAGE",
            )
            env = {
                "CATFLIX_CHROMIUM_BIN": "/usr/bin/chromium", "DISPLAY": ":0",
                "CATFLIX_CHROMIUM_PROFILE_DIR": os.path.join(td, "private-profile"),
                "PATH": "/usr/bin:/bin",
            }
            availability = playback.PlayerAvailability(
                mode="chromium", available=True, executable="/usr/bin/chromium",
                display=":0", reason="",
            )
            cmd = playback.build_command(media, "chromium", availability, env=env)
            self.assertIn("--kiosk", cmd)
            self.assertIn("--start-fullscreen", cmd)
            self.assertIn("--app=https://www.youtube.com/watch?v=dQw4w9WgXcQ", cmd)
            self.assertIn(f"--user-data-dir={os.path.join(td, 'private-profile')}", cmd)
            self.assertIn("--password-store=basic", cmd)
            self.assertNotIn("--incognito", cmd)
            self.assertFalse(any("invidious" in part or "piped" in part for part in cmd))

    def test_catflix_home_opens_app_and_no_display_is_honest(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = make_service(td, fixture=True)
            app, _ctrl, renderer, _screen = make_app(start="mice", youtube_service=service)
            app.open_home()
            app.home_selected = next(i for i, item in enumerate(catflix.HOME_APPS) if item["key"] == "youtube")
            app.handle_key(10)
            self.assertIsNotNone(app.youtube_app)
            self.assertIsNotNone(app.youtube_app)
            frame = renderer.frame
            frame.clear()
            app.render(frame)
            self.assertIn("MATTFLIX YOUTUBE", frame.to_text())
            # Enter hands off to the shared Chromium path; with no display the
            # app stays open and reports the real reason without crashing.
            unavailable = playback.PlayerAvailability(mode="chromium", available=False, reason="NO DISPLAY")
            with mock.patch("catflix.detect_player", return_value=unavailable):
                action = app.youtube_app.handle_key(10)
                app._handle_youtube_action(action)
            self.assertIsNotNone(app.youtube_app)
            message = app.youtube_app.message
            self.assertIn("YOUTUBE UNAVAILABLE - NO DISPLAY", message)
            self.assertIn("https://www.youtube.com/watch?v=YTFIXTURE01", message)
            # Esc returns to MattFlix and resumes the channel.
            app.handle_key(27)
            self.assertIsNone(app.youtube_app)
            self.assertFalse(app.home_open)
            self.assertIsNotNone(app.controller.current)
            # Q closes only the YouTube app, not MattFlix itself.
            app.open_youtube_app()
            app.handle_key(ord("q"))
            self.assertIsNone(app.youtube_app)
            self.assertTrue(app.running)

    def test_catflix_official_handler_canonicalizes_trailers_and_rejects_other_hosts(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            app, _ctrl, _renderer, _screen = make_app(start="mice", youtube_service=make_service(td, fixture=True))
            unavailable = playback.PlayerAvailability(mode="chromium", available=False, reason="NO DISPLAY")
            with mock.patch("catflix.detect_player", return_value=unavailable):
                self.assertFalse(app._open_official_youtube_url("https://youtu.be/dQw4w9WgXcQ", "Fixture"))
            self.assertIn("https://www.youtube.com/watch?v=dQw4w9WgXcQ", app.toast_text)
            self.assertFalse(app._open_official_youtube_url("https://example.com/video", "Fixture"))
            self.assertEqual(app.toast_text, "NO OFFICIAL YOUTUBE LINK AVAILABLE")
            self.assertFalse(app._open_trailer_url("https://example.com/trailer", "Fixture"))
            self.assertEqual(app.toast_text, "NO OFFICIAL YOUTUBE TRAILER LINK AVAILABLE")
            self.assertTrue(youtube_official.parse_youtube_target("https://youtu.be/dQw4w9WgXcQ").url.startswith("https://www.youtube.com/watch"))

    def test_aviation_and_news_integrations_reuse_official_handler(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            app, _ctrl, _renderer, _screen = make_app(start="aviation_live")
            unavailable = playback.PlayerAvailability(mode="chromium", available=False, reason="NO DISPLAY")
            with mock.patch("catflix.detect_player", return_value=unavailable):
                app.handle_key(ord("y"))
            self.assertIn("AVIATION YOUTUBE UNAVAILABLE", app.toast_text)
            self.assertIn("https://www.youtube.com/@Flightradar24DotCom/streams", app.toast_text)
            # News uses an official YouTube link from a snapshot when present.
            news_app, _ctrl2, _r2, _s2 = make_app(start="news")
            snap = {"items": [{"title": "Sample", "summary": "https://youtu.be/dQw4w9WgXcQ", "link": "https://example.com"}], "status": "live"}
            news_app.news.snapshot = lambda *_a, **_k: snap
            with mock.patch("catflix.detect_player", return_value=unavailable):
                news_app.handle_key(ord("y"))
            self.assertIn("NEWS VIDEO UNAVAILABLE", news_app.toast_text)
            self.assertIn("https://www.youtube.com/watch?v=dQw4w9WgXcQ", news_app.toast_text)


class YouTubeNavigationAndMetadataTests(unittest.TestCase):
    def test_keyboard_tab_navigation_arrows_tab_shift_tab_and_home(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            app = youtube_app.YouTubeApp(make_service(td, fixture=True))
            app.open()
            self.assertEqual(youtube_app.TABS[app.tab_index][0], "search")
            # Right arrow moves to the next tab, Left returns, and wraps.
            app.handle_key(curses.KEY_RIGHT)
            self.assertEqual(youtube_app.TABS[app.tab_index][0], "live")
            app.handle_key(curses.KEY_LEFT)
            self.assertEqual(youtube_app.TABS[app.tab_index][0], "search")
            app.handle_key(curses.KEY_LEFT)
            self.assertEqual(youtube_app.TABS[app.tab_index][0], "bookmarks")
            # Tab and Shift+Tab move tabs in both directions.
            app.handle_key(9)
            self.assertEqual(youtube_app.TABS[app.tab_index][0], "search")
            app.handle_key(curses.KEY_BTAB)
            self.assertEqual(youtube_app.TABS[app.tab_index][0], "bookmarks")
            app.handle_key(9)
            self.assertEqual(youtube_app.TABS[app.tab_index][0], "search")
            # Raw xterm Shift+Tab ESC[Z is normalized to KEY_BTAB.
            self.assertEqual(catflix.normalize_key_event(b"\x1b[Z"), curses.KEY_BTAB)
            app.handle_key(catflix.normalize_key_event(b"\x1b[Z"))
            self.assertEqual(youtube_app.TABS[app.tab_index][0], "bookmarks")
            # Up/Down select items and wrap circularly.
            app._load_tab(0)
            count = len(app.items)
            self.assertGreaterEqual(count, 2)
            app.handle_key(curses.KEY_DOWN)
            self.assertEqual(app.selected, 1)
            app.handle_key(curses.KEY_UP)
            self.assertEqual(app.selected, 0)
            app.handle_key(curses.KEY_UP)
            self.assertEqual(app.selected, count - 1)
            app.handle_key(curses.KEY_DOWN)
            self.assertEqual(app.selected, 0)
            # Enter opens the selected item through the official action.
            action = app.handle_key(10)
            self.assertEqual(action["action"], "open")
            self.assertEqual(action["url"], app.items[0].url)
            # Escape returns from details to browse, then closes MattFlix app.
            app.handle_key(ord("d"))
            self.assertEqual(app.mode, "details")
            app.handle_key(27)
            self.assertEqual(app.mode, "browse")
            action = app.handle_key(27)
            self.assertEqual(action, {"action": "close"})
            # Home key returns to MattFlix Home from browse, details and query.
            app.open()
            self.assertEqual(app.handle_key(curses.KEY_HOME), {"action": "home"})
            self.assertEqual(app.handle_key(ord("G")), {"action": "home"})
            app.handle_key(ord("d"))
            self.assertEqual(app.mode, "details")
            self.assertEqual(app.handle_key(curses.KEY_HOME), {"action": "home"})
            app.mode = "browse"
            app.handle_key(ord("/"))
            self.assertEqual(app.mode, "query")
            app.handle_key(ord("g"))
            self.assertEqual(app.query, "g")  # G is typed in search query mode
            self.assertEqual(app.handle_key(curses.KEY_HOME), {"action": "home"})

    def test_spotlight_middle_bottom_top_and_double_top(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            app = youtube_app.YouTubeApp(make_service(td, fixture=True))
            app.open()
            self.assertGreaterEqual(len(app.items), 2)
            # Spotlight Middle = previous item, Bottom = next item (with wrap).
            app.handle_spotlight("middle")
            self.assertEqual(app.selected, len(app.items) - 1)
            app.handle_spotlight("bottom")
            self.assertEqual(app.selected, 0)
            app.handle_spotlight("back")
            self.assertEqual(app.selected, len(app.items) - 1)
            app.handle_spotlight("next")
            self.assertEqual(app.selected, 0)
            # Spotlight Top single selects/opens the selected item.
            action = app.handle_spotlight("top")
            self.assertEqual(action["action"], "open")
            self.assertEqual(action["url"], app.items[0].url)
            action = app.handle_spotlight("pointer_single")
            self.assertEqual(action["action"], "open")
            # Double Top always returns to MattFlix.
            self.assertEqual(app.handle_spotlight("double_top"), {"action": "close"})
            self.assertEqual(app.handle_spotlight("pointer_double"), {"action": "close"})
            app.handle_key(ord("d"))
            self.assertEqual(app.mode, "details")
            self.assertEqual(app.handle_spotlight("pointer_double"), {"action": "close"})
            app.mode = "browse"
            app.handle_key(ord("/"))
            self.assertEqual(app.mode, "query")
            self.assertEqual(app.handle_spotlight("pointer_double"), {"action": "close"})

    def test_result_metadata_rendering_at_80x30_includes_all_fields_and_footer(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            app = youtube_app.YouTubeApp(make_service(td, fixture=True))
            app.open()
            frame = Frame(80, 30)
            app.render(frame)
            text = frame.to_text()
            plain = " ".join(text.upper().split())
            self.assertIn("MATTFLIX YOUTUBE", text)
            self.assertIn("MIDNIGHT TEST PATTERN", plain)
            self.assertIn("CHANNEL · MATTFLIX SAMPLE CHANNEL", plain)
            self.assertIn("STATUS · ON DEMAND", plain)
            self.assertIn("PUBLISHED · 2026-12-28", plain)
            self.assertIn("DURATION · 12:30", plain)
            self.assertIn("FICTIONAL SAMPLE VIDEO METADATA", plain)
            self.assertIn("VIDEO", plain)
            self.assertIn("PLAY · 12:30", plain)
            # Full footer hint is not clipped at the physical 80x30 size.
            hint = app._footer_hint(False, 80)
            self.assertIn(hint, frame.row_text(29))
            self.assertLessEqual(len(hint), 80 - 2)
            for style in frame.styles:
                self.assertNotEqual(style_background(style), curses.COLOR_BLUE)
            # Live results show live status in list, preview and artwork.
            app.handle_key(ord("2"))
            frame = Frame(80, 30)
            app.render(frame)
            text = frame.to_text()
            plain = " ".join(text.upper().split())
            self.assertIn("LIVE BROADCAST", plain)
            self.assertIn("STATUS · LIVE NOW", plain)
            self.assertIn("LIVE NOW", plain)
            self.assertIn("PLAY · LIVE NOW", plain)
            # Every tab renders cleanly at 80x30 with no blue backgrounds.
            for idx in range(7):
                app.handle_key(ord(str(idx + 1)))
                frame = Frame(80, 30)
                app.render(frame)
                self.assertGreater(frame.nonblank(), 0)
                self.assertIn("MATTFLIX YOUTUBE", frame.to_text())
                self.assertIn(app._footer_hint(False, 80), frame.row_text(29))
                for style in frame.styles:
                    self.assertNotEqual(style_background(style), curses.COLOR_BLUE)

    def test_duration_formatting_and_api_search_enrichment(self) -> None:
        self.assertEqual(youtube_service.format_duration("PT12M30S"), "12:30")
        self.assertEqual(youtube_service.format_duration("PT1H2M3S"), "1:02:03")
        self.assertEqual(youtube_service.format_duration("PT45S"), "0:45")
        self.assertEqual(youtube_service.format_duration("P0D"), "")
        self.assertEqual(youtube_service.format_published("2026-12-28T12:00:00Z"), "2026-12-28")
        self.assertEqual(youtube_service.format_views("1234567"), "1,234,567 views")
        with tempfile.TemporaryDirectory() as td:
            service = make_service(td, env={"CATFLIX_YOUTUBE_API_KEY": "fixture-api-key"}, transport=FakeYouTubeAPI())
            result = service.search_videos("fixture query")
            self.assertEqual(result.status, "ok")
            first = result.items[0]
            self.assertEqual(first.duration, "12:30")
            self.assertEqual(first.published, "2026-01-01T00:00:00Z")
            self.assertEqual(first.views, "1,234 views")
            self.assertEqual(first.channel, "Fixture Channel")
            live = service.live_videos()
            self.assertEqual(live.status, "ok")
            self.assertTrue(live.items[0].live)
            self.assertEqual(live.items[0].kind, "live")

    def test_youtube_context_owns_digits_and_does_not_tune_channels(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            app, ctrl, _renderer, _screen = make_app(
                start="mice", youtube_service=make_service(td, fixture=True),
            )
            app.open_youtube_app()
            self.assertIsNotNone(app.youtube_app)
            self.assertEqual(ctrl.channel_key, "mice")
            for digit in range(1, 8):
                app.handle_key(ord(str(digit)))
                self.assertEqual(app.youtube_app.tab_index, digit - 1)
                self.assertIsNone(app._digit_buffer)
                self.assertEqual(ctrl.channel_key, "mice")
            # Remote digit actions route to YouTube tabs in this context.
            app._handle_remote_action("digit_2")
            self.assertEqual(app.youtube_app.tab_index, 1)
            self.assertEqual(ctrl.channel_key, "mice")
            # In query mode, digits type text instead of changing tabs.
            app.youtube_app.handle_key(ord("/"))
            app.handle_key(ord("4"))
            app.handle_key(ord("7"))
            self.assertEqual(app.youtube_app.mode, "query")
            self.assertIn("47", app.youtube_app.query)
            self.assertEqual(app.youtube_app.tab_index, 1)
            self.assertIsNone(app._digit_buffer)
            # After leaving YouTube, numeric tuning collects digits normally.
            app.handle_key(27)  # cancel query
            app.handle_key(27)  # close YouTube
            self.assertIsNone(app.youtube_app)
            app.handle_key(ord("4"))
            self.assertEqual(app._digit_buffer, "4")
            app._cancel_channel_entry()
            ctrl.close()

    def test_home_key_in_youtube_opens_mattflix_home_and_double_top_returns(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            app, ctrl, _renderer, _screen = make_app(
                start="mice", youtube_service=make_service(td, fixture=True),
            )
            app.open_youtube_app()
            app.handle_key(curses.KEY_HOME)
            self.assertIsNone(app.youtube_app)
            self.assertTrue(app.home_open)
            # Open again and use Spotlight Double Top to return to MattFlix.
            app.open_youtube_app()
            app._handle_spotlight_action(SimpleNamespace(kind="pointer_double"))
            self.assertIsNone(app.youtube_app)
            self.assertFalse(app.home_open)
            self.assertFalse(ctrl.suspended if hasattr(ctrl, "suspended") else False)
            ctrl.close()


class YouTubeAccountSettingsTests(unittest.TestCase):
    def _open_account_page(self, service, start="mice"):
        app, ctrl, renderer, screen = make_app(start=start, youtube_service=service)
        app.open_home()
        app.home_selected = next(i for i, item in enumerate(catflix.HOME_APPS) if item["key"] == "settings")
        app.handle_key(10)
        app.home_settings_page = 1
        app.home_settings_selected = next(
            i for i, row in enumerate(catflix.SETTING_ROWS) if row[0] == "_youtube_account_nav"
        )
        return app, ctrl, renderer, screen

    def test_settings_youtube_account_screen_guest_mode_and_layout(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = make_service(td, env={}, transport=mock.Mock(side_effect=AssertionError("offline")))
            app, ctrl, renderer, _screen = self._open_account_page(service)
            frame = renderer.frame
            frame.clear()
            app.render(frame)
            self.assertIn("YOUTUBE ACCOUNT - GUEST, API & SIGN-IN", frame.to_text())
            app.handle_key(10)
            self.assertEqual(app.home_settings_page, 4)
            frame = renderer.frame
            frame.clear()
            app.render(frame)
            text = frame.to_text()
            self.assertIn("SETTINGS · YOUTUBE ACCOUNT", text)
            self.assertIn("ACCOUNT MODE: GUEST MODE - NO GOOGLE LOGIN REQUIRED", text)
            self.assertIn("GOOGLE SIGN-IN (OFFICIAL OAUTH)", text)
            self.assertIn("YOUTUBE DATA API KEY", text)
            self.assertIn("GOOGLE OAUTH CLIENT ID", text)
            self.assertIn("GOOGLE OAUTH CLIENT SECRET", text)
            self.assertIn("SUBSCRIPTIONS", text)
            self.assertIn("PLAYLISTS", text)
            self.assertIn("WATCH LATER", text)
            self.assertIn("PRIVATE LOCAL BOOKMARKS", text)
            self.assertIn("PRIVACY", text)
            self.assertIn("NEVER IN GIT OR LOGS", text)
            for style in frame.styles:
                self.assertNotEqual(style_background(style), curses.COLOR_BLUE)
            self.assertFalse(service.signed_in)
            # Guest mode is still fully usable without credentials.
            app._set_settings_page(1)
            app.home_settings_selected = next(
                i for i, row in enumerate(catflix.SETTING_ROWS) if row[0] == "_youtube_account_nav"
            )
            app.handle_key(10)
            app.home_settings_selected = 10  # OPEN YOUTUBE APP
            app.handle_key(10)
            self.assertIsNotNone(app.youtube_app)
            app.handle_key(ord("/"))
            for ch in "cats":
                app.handle_key(ord(ch))
            app.handle_key(10)
            self.assertEqual(app.youtube_app.items[0].source, "official-link")
            self.assertIn("youtube.com/results", app.youtube_app.items[0].url)
            ctrl.close()

    def test_api_key_input_is_masked_private_and_redacted(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = make_service(td, env={}, transport=mock.Mock(side_effect=AssertionError("offline")))
            app, ctrl, renderer, _screen = self._open_account_page(service)
            app._set_settings_page(4)
            app.home_settings_selected = 2
            app.handle_key(10)
            self.assertIsNotNone(app._youtube_config_input)
            secret = "private-api-key-123"
            for ch in secret:
                app.handle_key(ord(ch))
            frame = renderer.frame
            frame.clear()
            app.render(frame)
            text = frame.to_text()
            self.assertIn("YOUTUBE DATA API KEY", text)
            self.assertIn("*" * len(secret), text)
            self.assertNotIn(secret, text)
            app.handle_key(10)  # Enter saves
            self.assertIsNone(app._youtube_config_input)
            self.assertTrue(os.path.exists(service.config_path))
            self.assertEqual(stat.S_IMODE(os.stat(service.config_path).st_mode) & 0o077, 0)
            saved = json.loads(Path(service.config_path).read_text())
            self.assertEqual(saved["api_key"], secret)
            self.assertEqual(service.config.api_key, secret)
            self.assertTrue(service.api_key_configured)
            self.assertNotIn(secret, str(service.config))
            self.assertNotIn(secret, app.toast_text or "")
            frame = renderer.frame
            frame.clear()
            app.render(frame)
            self.assertNotIn(secret, frame.to_text())
            self.assertIn("CONFIGURED - ENTER TO CHANGE", frame.to_text())
            # Blank Enter cancels without clearing the saved key.
            app.home_settings_selected = 2
            app.handle_key(10)
            app.handle_key(10)
            self.assertEqual(service.config.api_key, secret)
            # Escape cancels without saving typed text.
            app.home_settings_selected = 3
            app.handle_key(10)
            for ch in "client-id-typed":
                app.handle_key(ord(ch))
            app.handle_key(27)
            self.assertIsNone(app._youtube_config_input)
            self.assertFalse(service.oauth_configured)
            ctrl.close()

    def test_oauth_sign_in_sign_out_and_account_rows(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = make_service(td, fixture=True)
            app, ctrl, renderer, _screen = self._open_account_page(service)
            app._set_settings_page(4)
            app.home_settings_selected = 1
            app.handle_key(10)
            self.assertTrue(service.signed_in)
            self.assertIn("SAMPLE ACCOUNT", app.toast_text or "")
            frame = renderer.frame
            frame.clear()
            app.render(frame)
            text = frame.to_text()
            self.assertIn("SIGNED IN WITH GOOGLE (READ-ONLY)", text)
            self.assertIn("PRESS ENTER TO SIGN OUT", text)
            # Authorized rows open the matching YouTube tab.
            app.home_settings_selected = 5
            app.handle_key(10)
            self.assertIsNotNone(app.youtube_app)
            self.assertEqual(youtube_app.TABS[app.youtube_app.tab_index][0], "subscriptions")
            app.close_youtube_app()
            # Reopen settings page and sign out.
            app.open_home()
            app.home_settings_open = True
            app._set_settings_page(4)
            app.home_settings_selected = 1
            app.handle_key(10)
            self.assertFalse(service.signed_in)
            self.assertIn("BROWSER COOKIES UNTOUCHED", app.toast_text or "")
            ctrl.close()

    def test_real_oauth_poll_is_ticked_from_settings(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = make_service(td, env={"CATFLIX_YOUTUBE_CLIENT_ID": "fixture-client-id"})
            app, ctrl, _renderer, _screen = self._open_account_page(service)
            app._set_settings_page(4)
            app.home_settings_selected = 1
            with mock.patch.object(service, "begin_sign_in", return_value=(True, "OPENED GOOGLE SIGN-IN IN YOUR BROWSER")):
                app.handle_key(10)
            self.assertTrue(app._youtube_signin_active)
            with mock.patch.object(service, "poll_sign_in", return_value=("signed_in", "OFFICIAL GOOGLE SIGN-IN COMPLETE")):
                app._tick_youtube_account()
            self.assertFalse(app._youtube_signin_active)
            self.assertIn("OFFICIAL GOOGLE SIGN-IN COMPLETE", app.toast_text or "")
            # No client ID opens the client ID input rather than a password prompt.
            with tempfile.TemporaryDirectory() as td2:
                empty = make_service(td2, env={})
                app2, ctrl2, _r2, _s2 = self._open_account_page(empty)
                app2._set_settings_page(4)
                app2.home_settings_selected = 1
                app2.handle_key(10)
                self.assertIsNotNone(app2._youtube_config_input)
                self.assertEqual(app2._youtube_config_input["field"], "client_id")
                self.assertIn("OAUTH CLIENT ID", app2.toast_text or "")
                self.assertNotIn("password", (app2.toast_text or "").lower())
                ctrl2.close()
            ctrl.close()

    def test_bookmark_row_opens_bookmarks_tab_with_saved_count(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = make_service(td, env={}, transport=mock.Mock(side_effect=AssertionError("offline")))
            item = youtube_service.YouTubeItem(
                kind="video", title="Private Saved Item", url="https://youtu.be/dQw4w9WgXcQ",
            )
            self.assertTrue(service.toggle_bookmark(item))
            app, ctrl, renderer, _screen = self._open_account_page(service)
            app._set_settings_page(4)
            frame = renderer.frame
            frame.clear()
            app.render(frame)
            self.assertIn("1 SAVED - ENTER TO OPEN", frame.to_text())
            app.home_settings_selected = 8
            app.handle_key(10)
            self.assertIsNotNone(app.youtube_app)
            self.assertEqual(youtube_app.TABS[app.youtube_app.tab_index][0], "bookmarks")
            self.assertEqual(app.youtube_app.items[0].title, "Private Saved Item")
            ctrl.close()


class YouTubeBrowserHandoffTests(unittest.TestCase):
    def test_official_playback_return_preserves_search_and_selection(self) -> None:
        from tests.test_playback import FakeSession, FakeSpotlight

        with tempfile.TemporaryDirectory() as td:
            sock_dir = os.path.join(td, "x11")
            os.makedirs(sock_dir, exist_ok=True)
            Path(os.path.join(sock_dir, "X7")).write_text("", encoding="utf-8")
            env = {
                "CATFLIX_CHROMIUM_BIN": "/bin/sh",
                "DISPLAY": ":7",
                "CATFLIX_CHROMIUM_PROFILE_DIR": os.path.join(td, "profile"),
            }
            FakeSession.instances = []
            FakeSession.exit_code = None
            FakeSession.completed = False
            spotlight = FakeSpotlight([[SimpleNamespace(kind="pointer_double")]])
            app, ctrl, renderer, _screen = make_app(
                start="mice", youtube_service=make_service(td, fixture=True),
                playback_mode="chromium", playback_session_factory=FakeSession,
                player_env=env, player_socket_dir=sock_dir, spotlight=spotlight,
            )
            app._playback_poll_interval = 0.001
            app.open_youtube_app()
            youtube = app.youtube_app
            self.assertIsNotNone(youtube)
            youtube.handle_key(ord("/"))
            for ch in "night train":
                youtube.handle_key(ord(ch))
            youtube.handle_key(10)
            self.assertEqual(youtube.last_query, "night train")
            youtube.selected = 1
            selected_url = youtube.items[1].url
            expected_title = youtube.items[1].title
            app.handle_key(10)  # Enter opens selected video in Chromium
            self.assertEqual(len(FakeSession.instances), 1)
            session = FakeSession.instances[0]
            self.assertEqual(session.mode, "chromium")
            self.assertEqual(session.media.kind, "youtube")
            self.assertEqual(session.media.source, selected_url)
            self.assertEqual(session.media.browser_source, selected_url)
            self.assertTrue(session.stopped)
            self.assertTrue(session.closed)
            # Returning from Chromium keeps the same search, tab and selection.
            self.assertIs(app.youtube_app, youtube)
            self.assertTrue(youtube.is_open)
            self.assertEqual(youtube.last_query, "night train")
            self.assertEqual(youtube.tab_index, 0)
            self.assertEqual(youtube.selected, 1)
            self.assertEqual(youtube.items[1].title, expected_title)
            self.assertEqual(youtube.items[1].url, selected_url)
            self.assertIn("RETURNED TO MATTFLIX", youtube.message)
            # The persistent private Chromium profile is reused (not incognito).
            media = playback.PlaybackMedia(
                kind="youtube", title=expected_title, source=selected_url,
                browser_source=selected_url, source_label="OFFICIAL YOUTUBE VIEWING PAGE",
            )
            avail = playback.PlayerAvailability("chromium", True, executable="/usr/bin/chromium", display=":0")
            cmd = playback.build_command(media, "chromium", avail, env=env)
            self.assertIn("--kiosk", cmd)
            self.assertIn(f"--app={selected_url}", cmd)
            self.assertIn(f"--user-data-dir={os.path.join(td, 'profile')}", cmd)
            self.assertNotIn("--incognito", cmd)
            # Returning to MattFlix keeps the previous search and selection as well.
            app.handle_key(27)
            self.assertIsNone(app.youtube_app)
            ctrl.close()

    def test_browser_key_forwarding_and_remote_mapping(self) -> None:
        media = playback.PlaybackMedia(
            kind="youtube", title="Fixture",
            source="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            browser_source="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        )
        avail = playback.PlayerAvailability("chromium", True, executable="/usr/bin/chromium", display=":0")
        session = playback.PlaybackSession(
            media, "chromium", availability=avail,
            env={"DISPLAY": ":0", "PATH": "/usr/bin:/bin"},
        )
        with mock.patch.object(playback.shutil, "which", return_value="/usr/bin/xdotool") as which, mock.patch.object(
            playback.subprocess, "run", return_value=SimpleNamespace(returncode=0)
        ) as run:
            self.assertTrue(session.browser_key("space"))
            which.assert_called_once()
            args, kwargs = run.call_args
            self.assertEqual(args[0], ["/usr/bin/xdotool", "key", "--clearmodifiers", "space"])
            self.assertEqual(kwargs["env"]["DISPLAY"], ":0")
        with mock.patch.object(playback.shutil, "which", return_value=None):
            self.assertFalse(session.browser_key("space"))
        # Spotlight/remote controls forward browser keys instead of tuning away.
        with tempfile.TemporaryDirectory() as td:
            app, ctrl, _renderer, _screen = make_app(start="mice")
            calls = []

            class FakeBrowserSession:
                mode = "chromium"

                def browser_key(self, key):
                    calls.append(key)
                    return True

                def poll(self):
                    return None

            state = {"start_over": False}
            digits = {"buffer": None, "deadline": 0.0}
            control = FakeBrowserSession()
            self.assertIsNone(app._native_action("play_pause", control, "mice", state, digits))
            self.assertIsNone(app._native_action("channel_up", control, "mice", state, digits))
            self.assertIsNone(app._native_action("channel_down", control, "mice", state, digits))
            self.assertEqual(calls, ["space", "Left", "Right"])
            ctrl.close()


if __name__ == "__main__":
    unittest.main()

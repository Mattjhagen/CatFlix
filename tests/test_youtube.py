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
            return {"items": [{
                "id": "YTAPI000001",
                "snippet": {"title": "Fixture Video", "channelTitle": "Fixture Channel",
                            "description": "Full synthetic detail description", "publishedAt": "2026-01-01T00:00:00Z"},
                "contentDetails": {"duration": "PT12M30S"},
                "statistics": {"viewCount": "1234"},
            }]}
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
            self.assertIn("/youtube/v3/search", transport.calls[-1][0])
            self.assertIn("key=fixture-api-key", transport.calls[-1][0])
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


if __name__ == "__main__":
    unittest.main()

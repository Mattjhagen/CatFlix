"""Cast / multi-device, Play On, Settings and optional Jellyfin tests."""

from __future__ import annotations

import curses
import json
import os
import stat
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import catflix
import home
from app_settings import AppSettingsStore
from cast_screen import CastScreen
from casting import CastManager, CastRegistry, ssdp_discover
from cinema import CinemaState
from engine import Frame, HeadlessRenderer, style_background
from jellyfin import JELLYFIN_FIT_ASSESSMENT, JellyfinClient, JellyfinConfig
from tests.test_cli import FakeScreen


def avail(mode):
    return SimpleNamespace(available=mode in ("mpv", "ascii", "vlc", "chromium"), reason="not found")


def movie(mid="m1", title="Action One"):
    return SimpleNamespace(movie_id=mid, title=title, media_kind="movie", series="", season=0, episode=0,
                           effective_duration=100.0, duration=100.0, source="local", genres=())


class CastModelTests(unittest.TestCase):
    def test_registry_ignores_unverified_and_precedence_available(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "cast.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump({"paired_devices": [
                    {"device_id": "roku-den", "name": "Den Roku", "kind": "roku", "verified": True},
                    {"device_id": "unverified", "name": "Guess", "kind": "google_cast", "verified": False},
                    {"device_id": "dlna-roku", "name": "DLNA Roku", "kind": "dlna", "verified": True},
                ], "dlna_server": "http://192.168.1.10:8200"}, handle)
            registry = CastRegistry(path)
            manager = CastManager(registry, playback_availability=avail)
            rows = manager.available_devices()
            ids = [r["device_id"] for r in rows]
            self.assertIn("local_mpv", ids)
            self.assertIn("local_ascii", ids)
            self.assertIn("local_vlc", ids)
            self.assertIn("local_chromium", ids)
            self.assertNotIn("unverified", ids)
            self.assertNotIn("local_missing", ids)
            by_id = {r["device_id"]: r for r in rows}
            self.assertEqual(by_id["roku-den"]["capability"], "companion_playback")
            self.assertEqual(by_id["local_ascii"]["capability"], "local_playback")
            self.assertEqual(by_id["dlna_server"]["capability"], "dlna_browsing")
            # Registry saves private state 0600 and forget removes paired device.
            self.assertTrue(registry.save())
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
            self.assertTrue(registry.forget("roku-den"))
            self.assertNotIn("roku-den", [r["device_id"] for r in manager.available_devices()])
            # Unavailable local players are not listed.
            strict = CastManager(CastRegistry(path), playback_availability=lambda mode: SimpleNamespace(available=False, reason="x"))
            self.assertEqual([r["device_id"] for r in strict.local_devices()], ["local_ascii"])

    def test_discovery_only_reports_actual_replies_and_distinguishes_capabilities(self) -> None:
        roku_reply = b"HTTP/1.1 200 OK\r\nSERVER: Roku/DVP-12.0\r\nUSN: uuid:roku-1::urn:dial\r\nLOCATION: http://192.168.1.30:8060/\r\nX-ADDR: 192.168.1.30\r\n\r\n"
        cast_reply = b"HTTP/1.1 200 OK\r\nSERVER: Chromecast/1.56\r\nUSN: uuid:cast-1::urn:dial\r\nX-ADDR: 192.168.1.31\r\n\r\n"
        found = ssdp_discover(0.1, transport=lambda request, timeout: [roku_reply, cast_reply])
        kinds = {item["device_id"]: item["kind"] for item in found}
        self.assertEqual(kinds.get("uuid:roku-1"), "roku")
        self.assertEqual(kinds.get("uuid:cast-1"), "google_cast")
        self.assertEqual(ssdp_discover(0.1, transport=lambda request, timeout: [b"not a device"]), [])
        with tempfile.TemporaryDirectory() as tmp:
            registry = CastRegistry(os.path.join(tmp, "cast.json"))
            manager = CastManager(registry, playback_availability=avail, discoverer=lambda timeout: found)
            added = manager.discover()
            self.assertEqual(len(added), 2)
            by_id = {r["device_id"]: r for r in manager.available_devices()}
            self.assertEqual(by_id["uuid:roku-1"]["capability"], "companion_playback")
            self.assertEqual(by_id["uuid:cast-1"]["capability"], "native_casting")

    def test_play_on_local_remote_dlna_and_unavailable_are_honest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            registry = CastRegistry(os.path.join(tmp, "cast.json"))
            registry.paired = [
                {"device_id": "living-roku", "name": "Living Roku", "kind": "roku", "verified": True},
                {"device_id": "cast-den", "name": "Den Chromecast", "kind": "google_cast", "verified": True},
            ]
            registry.dlna_server = "verified"
            touched = []
            manager = CastManager(
                registry, playback_availability=avail,
                transport=lambda device, item, **kw: touched.append((device["device_id"], item.movie_id)) or True,
            )
            item = movie()
            self.assertEqual(manager.play_on(item, "local_ascii")["action"], "local_play")
            self.assertEqual(manager.play_on(item, "local_vlc")["mode"], "vlc")
            self.assertEqual(manager.play_on(item, "mattflix_browser")["mode"], "chromium")
            self.assertEqual(manager.play_on(item, "not-a-device")["action"], "unavailable")
            self.assertEqual(manager.play_on(item, "dlna_server")["action"], "dlna_browse")
            self.assertEqual(touched, [])
            remote = manager.play_on(item, "cast-den")
            self.assertEqual(remote["action"], "remote_play")
            self.assertEqual(remote["capability"], "native_casting")
            self.assertEqual(touched, [("cast-den", "m1")])
            self.assertTrue(manager.disconnect())
            self.assertIsNone(manager.active_session)
            no_adapter = CastManager(CastRegistry(os.path.join(tmp, "c2.json")), playback_availability=avail)
            no_adapter.registry.paired = [{"device_id": "roku", "name": "Roku", "kind": "roku", "verified": True}]
            result = no_adapter.play_on(item, "roku")
            self.assertEqual(result["action"], "unavailable")
            self.assertIn("ADAPTER UNAVAILABLE", result["reason"])

    def test_cast_screen_rendering_and_spotlight(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            registry = CastRegistry(os.path.join(tmp, "cast.json"))
            registry.paired = [{"device_id": "living-roku", "name": "Living Roku", "kind": "roku", "verified": True}]
            manager = CastManager(registry, playback_availability=avail)
            screen = CastScreen(manager, "m1", "Action One")
            frame = Frame(80, 30, False)
            screen.render(frame)
            text = frame.to_text()
            self.assertIn("PLAY ON", text)
            self.assertIn("Local ASCII Theater", text)
            self.assertIn("Living Roku", text)
            self.assertIn("COMPANION APP", text)
            for style in frame.styles:
                self.assertNotEqual(style_background(style), curses.COLOR_BLUE)
            self.assertIsNone(screen.handle_spotlight("next"))
            self.assertEqual(screen.selected, 1)
            self.assertEqual(screen.handle_spotlight("pointer_double")["action"], "close")
            self.assertEqual(screen.handle_key(10)["action"], "play_on")


class CastSettingsIntegrationTests(unittest.TestCase):
    def make_app(self, tmp, manager=None):
        from tests.test_discover_acquisition import FakeService
        screen = FakeScreen(80, 30)
        renderer = HeadlessRenderer(80, 30)
        store = AppSettingsStore(os.path.join(tmp, "settings.json"))
        app = catflix.MattFlixApp(
            renderer, screen, cat_mode=False, mode="single", start_channel="mice",
            duration_seconds=None, fps=12, seed=2, settings_store=store, cast_manager=manager,
        )
        return app, renderer, store

    def test_play_on_from_detail_and_settings_pages(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "cast.json")
            registry = CastRegistry(path)
            registry.paired = [{"device_id": "living-roku", "name": "Living Roku", "kind": "roku", "verified": True}]
            registry.save()
            manager = CastManager(
                registry, playback_availability=avail,
                discoverer=lambda timeout: [{"device_id": "new-cast", "name": "New Cast", "kind": "google_cast", "address": "192.168.1.9"}],
                transport=lambda device, item, **kw: True,
            )
            app, renderer, store = self.make_app(tmp, manager)
            from tests.test_discover_acquisition import FakeService
            app.cinema_service = FakeService([movie()], CinemaState(tmp))
            app._handle_media_detail_action({"action": "play_on", "movie_id": "m1", "title": "Action One"})
            self.assertIsNotNone(app.play_on_screen)
            frame = app.renderer.frame
            frame.clear()
            app.render(renderer.frame)
            self.assertIn("PLAY ON", renderer.frame.to_text())
            app._handle_cast_action({"action": "close"})
            self.assertIsNone(app.play_on_screen)

            app.open_home()
            app.home_selected = next(i for i, item in enumerate(home.HOME_APPS) if item["key"] == "settings")
            app.handle_key(10)
            # Page 0 -> page 1 (autoplay) -> page 2 (cast/quality).
            app._set_settings_page(0)
            app.home_settings_selected = len(home.STARTUP_OPTIONS) + len(catflix.PLAYBACK_MODES)
            app.handle_key(10)
            self.assertEqual(app.home_settings_page, 1)
            app.home_settings_selected = len(catflix.SETTING_ROWS)  # CAST & DEVICE SETTINGS nav row
            app.handle_key(10)
            self.assertEqual(app.home_settings_page, 2)
            frame = renderer.frame
            frame.clear()
            app.render(frame)
            text = frame.to_text()
            self.assertIn("CAST & PLAYBACK QUALITY", text)
            self.assertIn("DEFAULT DESTINATION", text)
            self.assertIn("DIRECT PLAY PREFERENCE", text)
            self.assertIn("TRANSCODING LIMIT", text)
            app.home_settings_selected = 0
            app.handle_key(10)
            self.assertEqual(store.load().default_destination, "local_mpv")
            app.home_settings_selected = 1
            app.handle_key(10)
            self.assertEqual(store.load().preferred_quality, "original")
            app.home_settings_selected = 2
            app.handle_key(10)
            self.assertFalse(store.load().direct_play)
            app.home_settings_selected = 3
            app.handle_key(10)
            self.assertEqual(store.load().max_transcodes, 2)
            app.home_settings_selected = 4
            app.handle_key(10)
            self.assertIn("new-cast", [d["device_id"] for d in manager.available_devices()])
            app.home_settings_selected = 4
            app.handle_key(10)
            self.assertIsNone(manager.active_session)  # disconnect row is on the next page only
            app._set_settings_page(3)
            frame = renderer.frame
            frame.clear()
            app.render(frame)
            text = frame.to_text()
            self.assertIn("FORGET LIVING ROKU", text)
            self.assertIn("DISCONNECT PLAYBACK", text)
            self.assertIn("CLEAR WATCH HISTORY", text)
            app.home_settings_selected = 0
            app.handle_key(10)
            self.assertEqual(manager.registry.paired, [])
            # Return/back navigation works with Left and Escape.
            app.handle_key(curses.KEY_LEFT)
            self.assertEqual(app.home_settings_page, 2)
            app.handle_key(27)
            self.assertEqual(app.home_settings_page, 1)
            app.handle_key(27)
            self.assertEqual(app.home_settings_page, 0)
            app.handle_key(27)
            self.assertFalse(app.home_settings_open)

    def test_playback_destination_routing_and_preserved_auto_advance(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            registry = CastRegistry(os.path.join(tmp, "cast.json"))
            registry.paired = [{"device_id": "living-roku", "name": "Living Roku", "kind": "roku", "verified": True}]
            manager = CastManager(registry, playback_availability=avail, transport=lambda *a, **k: True)
            app, _renderer, _store = self.make_app(tmp, manager)
            from tests.test_discover_acquisition import FakeService
            app.cinema_service = FakeService([movie()], CinemaState(tmp))
            app.cast_manager = manager
            app.app_settings.default_destination = "local_ascii"
            with mock.patch.object(app, "_play_cinema_movie_ascii", return_value=True) as ascii_play:
                self.assertTrue(app._play_cinema_movie("m1", from_beginning=True))
                ascii_play.assert_called_once_with("m1", from_beginning=True)
            with mock.patch.object(app, "_play_cinema_movie_ascii", return_value=True) as ascii_play:
                with mock.patch.object(app, "_play_movie_external", return_value=True) as external:
                    app.app_settings.default_destination = "local_vlc"
                    # Play On local VLC selects VLC mode without changing the user's saved playback mode.
                    manager.registry.paired = []
                    self.assertTrue(app._play_cinema_movie("m1", from_beginning=True, destination="local_vlc"))
                    external.assert_called_once()
                    self.assertEqual(external.call_args.kwargs["mode_override"], "vlc")


class JellyfinTests(unittest.TestCase):
    def test_config_privacy_and_unconfigured_honesty(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "jellyfin.json")
            cfg = JellyfinConfig(base_url="http://127.0.0.1:8096", api_key="secret-token-value", user_id="user-1")
            self.assertTrue(cfg.save(path))
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
            public = cfg.public_dict()
            self.assertNotIn("secret-token-value", json.dumps(public))
            self.assertNotIn("user-1", json.dumps(public))
            loaded = JellyfinConfig.load(path)
            self.assertTrue(loaded.configured)
            self.assertEqual(loaded.api_key, "secret-token-value")
            unconfigured = JellyfinClient(JellyfinConfig(), transport=lambda *a: self.fail("must not call transport"))
            self.assertFalse(unconfigured.configured)
            self.assertFalse(unconfigured.health()["available"])
            self.assertEqual(unconfigured.catalog(), [])
            self.assertEqual(unconfigured.seasons("x"), [])
            self.assertEqual(unconfigured.episodes("x"), [])
            self.assertEqual(unconfigured.resume_items(), [])
            self.assertEqual(unconfigured.recently_added(), [])
            self.assertEqual(unconfigured.sessions(), [])
            self.assertEqual(unconfigured.direct_play_stream_url("x"), "")

    def test_read_only_catalog_readers_and_direct_play_url(self) -> None:
        calls = []

        def transport(method, url, headers, data):
            calls.append((method, url, headers))
            if "/System/Info/Public" in url:
                return {"ServerName": "R510 Jellyfin", "Version": "10.9"}
            if "/Library/MediaFolders" in url:
                return {"Items": [{"Id": "lib1", "Name": "Movies", "CollectionType": "movies"}]}
            if "/Items" in url:
                return {"Items": [
                    {"Id": "m1", "Name": "Film", "Type": "Movie", "Overview": "Desc", "Genres": ["Action"],
                     "ProductionYear": 2020, "RunTimeTicks": 6000000000, "ProviderIds": {"Tmdb": "42"},
                     "Path": "/media/film.mkv", "MediaSources": [{"Id": "src1"}]},
                ]}
            if "/Seasons" in url:
                return {"Items": [{"Id": "s1", "Name": "Season 1", "Type": "Season", "IndexNumber": 1}]}
            if "/Episodes" in url:
                return {"Items": [
                    {"Id": "e2", "Name": "Two", "Type": "Episode", "IndexNumber": 2, "ParentIndexNumber": 1},
                    {"Id": "e1", "Name": "One", "Type": "Episode", "IndexNumber": 1, "ParentIndexNumber": 1},
                ]}
            if "/Items/Resume" in url:
                return {"Items": [{"Id": "m1", "Name": "Film", "Type": "Movie"}]}
            if "/Items/Latest" in url:
                return [{"Id": "m1", "Name": "Film", "Type": "Movie"}]
            if "/Sessions" in url:
                return [{"Id": "sess", "DeviceName": "TV", "Client": "Jellyfin", "UserName": "matt",
                         "NowPlayingItem": {"Name": "Film"}, "PlayState": {"PositionTicks": 1000}}]
            return {}

        config = JellyfinConfig(base_url="http://127.0.0.1:8096", api_key="token-xyz", user_id="user-abc")
        client = JellyfinClient(config, transport=transport)
        self.assertTrue(client.health()["available"])
        self.assertEqual(client.libraries()[0]["name"], "Movies")
        cat = client.catalog()
        self.assertEqual(cat[0]["tmdb_id"], "42")
        self.assertEqual(cat[0]["runtime_seconds"], 600)
        self.assertEqual([e["id"] for e in client.episodes("tv1")], ["e1", "e2"])
        self.assertEqual(len(client.resume_items()), 1)
        self.assertEqual(len(client.recently_added()), 1)
        self.assertEqual(client.sessions()[0]["device_name"], "TV")
        self.assertIn("/Items/m1/Images/Primary", client.artwork_url("m1"))
        stream = client.direct_play_stream_url("m1", media_source_id="src1")
        self.assertIn("static=true", stream)
        self.assertNotIn("transcode", stream.lower())
        for method, url, headers in calls:
            self.assertEqual(method, "GET")
            self.assertEqual(headers.get("X-Emby-Token"), "token-xyz")
        with self.assertRaises(ValueError):
            client.request("/Items", method="POST")
        self.assertIn("NOT INSTALLED", JELLYFIN_FIT_ASSESSMENT["install_status"])
        self.assertTrue(JELLYFIN_FIT_ASSESSMENT["proposed_limits"]["read_only_media_mount"])


if __name__ == "__main__":
    unittest.main()

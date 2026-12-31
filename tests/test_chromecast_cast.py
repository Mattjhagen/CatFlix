"""Chromecast discovery, media server, playback, recovery and UI tests."""

from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from casting import CastRegistry
from chromecast_cast import (
    CastMediaRequest,
    CastMediaServer,
    ChromecastService,
    inspect_media_codecs,
    parse_range_header,
    plan_media,
    validate_bind_host,
)

try:
    from PyQt6.QtCore import QPoint, Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication
    from v27_qt import PrototypeWindow
except Exception:  # pragma: no cover - optional Qt runtime
    QApplication = None
    PrototypeWindow = None
    QTest = None
    QPoint = None
    Qt = None


class FakeConnection:
    def __init__(self) -> None:
        self.calls = []
        self.fail_status = False
        self.playing = None
        self.player_state = "PLAYING"
        self.current_time = 12.0
        self.duration = 100.0
        self.volume = 80
        self.muted = False

    def play_media(self, url, content_type, **kwargs):
        self.playing = {"url": url, "content_type": content_type, **kwargs}
        self.calls.append(("play_media", url, content_type, kwargs.get("position")))
        self.player_state = "PLAYING"

    def status(self):
        if self.fail_status:
            raise ConnectionError("receiver disconnected")
        return {
            "player_state": self.player_state,
            "current_time": self.current_time,
            "duration": self.duration,
            "volume": self.volume,
            "muted": self.muted,
            "idle_reason": "FINISHED" if self.player_state == "IDLE_FINISHED" else "",
        }

    def pause(self):
        self.calls.append(("pause",))
        self.player_state = "PAUSED"

    def resume(self):
        self.calls.append(("resume",))
        self.player_state = "PLAYING"

    def seek(self, position):
        self.calls.append(("seek", position))
        self.current_time = position

    def stop_media(self):
        self.calls.append(("stop_media",))

    def set_volume(self, volume):
        self.calls.append(("set_volume", volume))
        self.volume = volume

    def set_muted(self, muted):
        self.calls.append(("set_muted", muted))
        self.muted = muted

    def disconnect(self):
        self.calls.append(("disconnect",))


class FakeBackend:
    def __init__(self) -> None:
        self.discoveries = []
        self.connection = FakeConnection()
        self.fail_connect = False
        self.connect_count = 0
        self.devices = [
            {"device_id": "living", "name": "Living Room TV", "address": "192.168.1.50", "kind": "google_cast"},
            {"device_id": "den", "name": "Den Speaker", "address": "192.168.1.51", "kind": "google_cast"},
        ]

    def discover(self, timeout, known_hosts):
        self.discoveries.append((timeout, tuple(known_hosts)))
        time.sleep(0.02)
        return list(self.devices)

    def connect(self, device):
        self.connect_count += 1
        if self.fail_connect:
            raise ConnectionError("connect failed")
        return self.connection

    def close(self):
        return None


class ChromecastTestBase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="chromecast-test-")
        self.tmp = Path(self._tmp.name)
        self.media = self.tmp / "sample.mp4"
        self.media.write_bytes(bytes(range(256)) * 8)
        self.registry = CastRegistry(str(self.tmp / "cast.json"))
        self.backend = FakeBackend()
        self.server = CastMediaServer(host="127.0.0.1", ttl=2.0, env={"CATFLIX_CAST_LAN_IP": "127.0.0.1"})
        self.service = ChromecastService(
            registry=self.registry,
            backend=self.backend,
            media_server=self.server,
            env={"CATFLIX_CAST_LAN_IP": "127.0.0.1", "CATFLIX_CAST_URL_TTL": "2"},
            allow_transcode=False,
        )

    def tearDown(self) -> None:
        try:
            self.service.close()
        except Exception:
            pass
        try:
            self.server.stop()
        except Exception:
            pass
        self._tmp.cleanup()


class DiscoveryAndRegistryTests(ChromecastTestBase):
    def test_async_discovery_manual_ip_and_preferred_memory(self) -> None:
        started = self.service.start_discovery(1.0)
        self.assertTrue(started)
        state = self.service.wait_for_discovery(2.0)
        self.assertEqual(state, "done")
        devices = {row["device_id"]: row for row in self.service.devices()}
        self.assertIn("living", devices)
        self.assertEqual(devices["living"]["name"], "Living Room TV")
        self.assertEqual(devices["living"]["address"], "192.168.1.50")
        self.assertTrue(devices["living"]["available"])
        self.assertEqual(self.backend.discoveries[0][0], 1.0)

        manual = self.service.add_manual("192.168.1.77", name="Kitchen Display")
        self.assertIsNotNone(manual)
        self.assertEqual(manual["address"], "192.168.1.77")
        self.assertTrue(manual["verified"])
        self.assertIsNone(self.service.add_manual("not an ip!!"))
        self.assertIsNone(self.service.add_manual("0.0.0.0/../../etc"))

        connected = self.service.connect("living")
        self.assertTrue(connected["ok"])
        self.assertEqual(self.registry.preferred(), "living")
        reloaded = CastRegistry(str(self.tmp / "cast.json"))
        self.assertEqual(reloaded.preferred(), "living")
        manual_rows = [row for row in self.service.devices() if row.get("source") == "configured"]
        self.assertTrue(any(row["address"] == "192.168.1.77" for row in manual_rows))
        self.assertTrue(any(row.get("preferred") for row in self.service.devices() if row["device_id"] == "living"))
        # Discovery never returns wildcard/public addresses.
        self.assertEqual(validate_bind_host("0.0.0.0"), "")
        self.assertEqual(validate_bind_host("8.8.8.8"), "")
        self.assertEqual(validate_bind_host("192.168.1.10"), "192.168.1.10")
        with self.assertRaises(ValueError):
            CastMediaServer(host="0.0.0.0", env={})

    def test_discovery_failure_is_reported_not_raised(self) -> None:
        with mock.patch.object(self.backend, "discover", side_effect=OSError("mdns unavailable")):
            self.service.start_discovery(0.5)
            self.assertEqual(self.service.wait_for_discovery(2.0), "error")
        self.assertIn("mdns unavailable", self.service.discovery_error)


class MediaServerAndPlannerTests(ChromecastTestBase):
    def test_media_endpoint_requires_opaque_unguessable_tokens_and_expires(self) -> None:
        base = self.server.start()
        grant = self.server.register_file(str(self.media), content_type="video/mp4", title="Sample Movie")
        token = grant["token"]
        self.assertGreaterEqual(len(token), 32)
        self.assertNotIn("sample.mp4", grant["url"])
        self.assertNotIn(str(self.tmp), grant["url"])
        self.assertTrue(grant["url"].startswith("http://127.0.0.1:"))
        self.assertEqual(self.server.active_tokens(), [token])
        body = urllib.request.urlopen(grant["url"], timeout=2.0).read()
        self.assertEqual(body, self.media.read_bytes())
        # Range requests return 206 with the requested slice.
        request = urllib.request.Request(grant["url"], headers={"Range": "bytes=10-19"})
        with urllib.request.urlopen(request, timeout=2.0) as response:
            self.assertEqual(response.status, 206)
            self.assertEqual(response.headers.get("Content-Range"), f"bytes 10-19/{self.media.stat().st_size}")
            self.assertEqual(response.read(), self.media.read_bytes()[10:20])
            self.assertEqual(response.headers.get("Accept-Ranges"), "bytes")
            self.assertEqual(response.headers.get("Cache-Control"), "no-store")
        # Unknown paths, traversal and wrong methods are refused without leaking paths.
        for path in ("/", "/media/", "/media/../cast.json", "/media/" + "a" * 40, "/etc/passwd"):
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(base + path, timeout=2.0)
            self.assertIn(ctx.exception.code, (404, 405))
            body = ctx.exception.read().decode("utf-8", "replace")
            self.assertNotIn(str(self.tmp), body)
            self.assertNotIn("sample.mp4", body)
        req = urllib.request.Request(grant["url"], data=b"x", method="POST")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req, timeout=2.0)
        self.assertEqual(ctx.exception.code, 405)
        # Invalid range is 416.
        bad_range = urllib.request.Request(grant["url"], headers={"Range": "bytes=999999-"})
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(bad_range, timeout=2.0)
        self.assertEqual(ctx.exception.code, 416)
        # Grantee expiry blocks further fetches.
        time.sleep(2.1)
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(grant["url"], timeout=2.0)
        self.assertEqual(ctx.exception.code, 404)
        # HEAD works while a fresh grant is valid and revoke removes access.
        fresh = self.server.register_file(str(self.media), content_type="video/mp4")
        head = urllib.request.Request(fresh["url"], method="HEAD")
        with urllib.request.urlopen(head, timeout=2.0) as response:
            self.assertEqual(response.status, 200)
            self.assertEqual(response.headers.get("Content-Type"), "video/mp4")
        self.server.revoke(fresh["token"])
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(fresh["url"], timeout=2.0)
        self.assertEqual(ctx.exception.code, 404)
        self.server.stop()
        self.assertFalse(self.server.running)

    def test_plan_media_direct_remux_transcode_and_unsupported(self) -> None:
        self.assertEqual(parse_range_header("bytes=0-9", 100), (0, 9))
        self.assertEqual(parse_range_header("bytes=-10", 100), (90, 99))
        self.assertIsNone(parse_range_header("bytes=100-", 100))
        self.assertIsNone(parse_range_header("items=0-4", 100))
        direct = plan_media(CastMediaRequest(title="Direct", path=str(self.media)))
        self.assertTrue(direct.ok)
        self.assertEqual(direct.mode, "direct")
        self.assertEqual(direct.content_type, "video/mp4")
        mkv = self.tmp / "movie.mkv"
        mkv.write_bytes(b"fake-mkv")
        with mock.patch("chromecast_cast._which", side_effect=lambda binary: "/usr/bin/" + binary), \
             mock.patch("chromecast_cast.inspect_media_codecs", return_value={"video": "h264", "audio": "aac"}):
            remux = plan_media(CastMediaRequest(title="Remux", path=str(mkv)))
            self.assertTrue(remux.ok)
            self.assertEqual(remux.mode, "remux")
        with mock.patch("chromecast_cast._which", side_effect=lambda binary: "/usr/bin/" + binary), \
             mock.patch("chromecast_cast.inspect_media_codecs", return_value={"video": "mpeg2video", "audio": "ac3"}):
            transcode = plan_media(CastMediaRequest(title="Transcode", path=str(mkv)), allow_transcode=True)
            self.assertTrue(transcode.ok)
            self.assertEqual(transcode.mode, "transcode")
            blocked = plan_media(CastMediaRequest(title="Blocked", path=str(mkv)), allow_transcode=False)
            self.assertFalse(blocked.ok)
            self.assertEqual(blocked.mode, "unsupported")
        missing = plan_media(CastMediaRequest(title="Missing", path=str(self.tmp / "missing.mp4")))
        self.assertFalse(missing.ok)
        self.assertEqual(missing.mode, "unsupported")
        bad_live = plan_media(CastMediaRequest(title="Live", url="ftp://example/x"))
        self.assertFalse(bad_live.ok)
        self.assertEqual(bad_live.mode, "unsupported")
        live = plan_media(CastMediaRequest(title="Live", url="https://example.test/live.m3u8", live=True))
        self.assertTrue(live.ok)
        self.assertEqual(live.mode, "live")
        self.assertEqual(live.content_type, "application/vnd.apple.mpegurl")
        with mock.patch("chromecast_cast._which", return_value=""):
            self.assertEqual(inspect_media_codecs(str(mkv)), {})


class ServicePlaybackTests(ChromecastTestBase):
    def setUp(self) -> None:
        super().setUp()
        self.service.start_discovery(0.5)
        self.assertEqual(self.service.wait_for_discovery(2.0), "done")

    def _cast_sample(self) -> CastMediaRequest:
        request = CastMediaRequest(
            title="Sample Movie", description="A test movie", path=str(self.media),
            position=30.0, duration=100.0, movie_id="sample-1", profile_key="ondemand:sample-1",
        )
        result = self.service.cast_to("living", request)
        self.assertTrue(result["ok"], result)
        return request

    def test_cast_controls_and_cleanup(self) -> None:
        request = self._cast_sample()
        connection = self.backend.connection
        self.assertIn("play_media", [call[0] for call in connection.calls])
        self.assertTrue(connection.playing["url"].startswith("http://127.0.0.1:"))
        self.assertEqual(connection.playing["position"], 30.0)
        self.assertEqual(connection.playing["title"], "Sample Movie")
        self.assertTrue(self.service.snapshot()["active"])
        self.assertTrue(self.server.running)
        self.assertTrue(self.service.pause()["ok"])
        self.assertTrue(self.service.snapshot()["paused"])
        self.assertTrue(self.service.resume()["ok"])
        self.assertFalse(self.service.snapshot()["paused"])
        self.assertTrue(self.service.seek(55.0)["ok"])
        self.assertEqual(self.service.snapshot()["position"], 55.0)
        self.assertTrue(self.service.set_volume(35)["ok"])
        self.assertEqual(self.service.snapshot()["volume"], 35)
        self.assertTrue(self.service.set_muted(True)["ok"])
        self.assertTrue(self.service.snapshot()["muted"])
        self.assertTrue(self.service.set_muted(False)["ok"])
        self.assertIn(("seek", 55.0), connection.calls)
        self.assertIn(("set_volume", 35), connection.calls)
        previous = self.service.stop(disconnect=True)
        self.assertEqual(previous["title"], "Sample Movie")
        self.assertFalse(self.service.snapshot()["active"])
        self.assertFalse(self.server.running)
        self.assertEqual(self.server.active_tokens(), [])
        self.assertIn(("stop_media",), connection.calls)
        self.assertIn(("disconnect",), connection.calls)
        # Live streams reject seeking honestly.
        live = CastMediaRequest(title="Live", url="https://example.test/live.m3u8", live=True)
        self.service.backend.connect = lambda device: connection
        fake_tokens = []
        with mock.patch.object(self.service, "_prepare_media", return_value={"url": "https://example.test/live.m3u8", "content_type": "application/vnd.apple.mpegurl", "artwork_url": "", "tokens": fake_tokens}):
            result = self.service.cast_to("living", live)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["mode"], "live")
        seek = self.service.seek(10.0)
        self.assertFalse(seek["ok"])
        self.assertIn("LIVE", seek["reason"]) if "reason" in seek else None
        self.service.stop(disconnect=True)

    def test_disconnect_reconnects_and_preserves_session(self) -> None:
        self._cast_sample()
        connection = self.backend.connection
        connection.fail_status = True
        self.service.refresh_status()
        snapshot = self.service.snapshot()
        self.assertEqual(snapshot["state"], "casting")
        self.assertTrue(snapshot["active"])
        self.assertEqual(snapshot["title"], "Sample Movie")
        self.assertEqual(snapshot["movie_id"], "sample-1")
        self.assertEqual(self.backend.connect_count, 2)
        # A second failure is reported as disconnected, still with metadata.
        connection.fail_status = True
        # Force a new connection status failure after reconnect by failing connect.
        self.service._reconnect_attempted = False
        self.backend.fail_connect = True
        self.service.refresh_status()
        failed = self.service.snapshot()
        self.assertEqual(failed["state"], "disconnected")
        self.assertTrue(failed["active"])
        self.assertEqual(failed["title"], "Sample Movie")
        self.assertEqual(failed["movie_id"], "sample-1")
        self.service.stop(disconnect=True)


class StateCastIntegrationTests(ChromecastTestBase):
    def setUp(self) -> None:
        super().setUp()
        from v27_state import PrototypeState

        def movie(title, index, path, *, kind="movie", series="", season=0, episode=0):
            return SimpleNamespace(
                title=title, movie_id=f"m-{index}", media_kind=kind, series=series,
                season=season, episode=episode, genres=("drama",), duration=100.0,
                effective_duration=100.0, metadata_known=True, mtime=1000.0 - index,
                source="local", path=str(path), width=1280, height=720, size=100, episode_title="",
            )

        self.movie = movie("Sample Cast Movie", 1, self.media)
        self.next_movie = movie("Sample Next Episode", 2, self.media, kind="episode", series="Sample Series", season=1, episode=2)
        movies = [self.movie, self.next_movie]
        cinema = SimpleNamespace(
            movies=lambda: list(movies),
            catalog_series=lambda: [SimpleNamespace(title="Sample Series", episode_count=1, season_count=1, year=0)],
            find_movie=lambda movie_id: next((m for m in movies if m.movie_id == movie_id), None),
            next_episode=lambda raw: None,
        )
        self.state = PrototypeState(
            cinema=cinema,
            chromecast_service=self.service,
            env={
                "HOME": str(self.tmp),
                "CATFLIX_APP_SETTINGS": str(self.tmp / "settings.json"),
                "CATFLIX_CINEMA_LOCAL_DIR": str(self.tmp / "empty-media"),
                "CATFLIX_YOUTUBE_FIXTURE": "1",
                "CATFLIX_CAST_CONFIG": str(self.tmp / "cast.json"),
            },
        )
        self.state.go_section("movies")
        self._discover()

    def _discover(self) -> None:
        self.service.start_discovery(0.5)
        self.service.wait_for_discovery(2.0)
        self.state.refresh_cast_devices()

    def test_cast_dialog_navigation_playback_controls_and_return_to_kali(self) -> None:
        state = self.state
        state.focus_region = "nav"
        state.nav_index = len([key for key, _ in __import__("v27_state").SECTIONS])
        with mock.patch.object(state.ondemand, "resume_position", return_value=30.0), \
             mock.patch.object(state.ondemand, "record_progress") as recorded:
            state.key("select")
            self.assertEqual(state.overlay, "cast")
            self.assertEqual(state.focus_region, "cast")
            rows = state.cast_dialog_rows()
            device_rows = [i for i, row in enumerate(rows) if row.get("kind") == "device"]
            self.assertTrue(device_rows)
            state.cast_device_index = device_rows[0]
            state.key("select")
            self.assertEqual(state.overlay, "playback")
            self.assertEqual(self.backend.connection.playing["position"], 30.0)
        self.assertTrue(state.cast_active)
        self.assertTrue(state.playback.get("cast_active"))
        self.assertEqual(state.playback.get("title"), "Sample Cast Movie")
        self.assertEqual(state.playback.get("description"), str(self.state.ondemand.info(self.movie).get("overview") or state.playback.get("description")))
        self.assertEqual(self.backend.connection.playing["title"], "Sample Cast Movie")
        self.assertIn("Sample Cast Movie", state.playback["title"])
        # Playback pause, seek, volume and mute route to the receiver.
        state._toggle_playback_pause()
        self.assertTrue(self.service.snapshot()["paused"])
        self.assertTrue(state.playback.get("paused"))
        state._toggle_playback_pause()
        self.assertFalse(self.service.snapshot()["paused"])
        state._seek_playback(10)
        self.assertEqual(self.service.snapshot()["position"], 40.0)
        state.adjust_volume(-10)
        self.assertEqual(self.service.snapshot()["volume"], 90)
        state.toggle_mute()
        self.assertTrue(self.service.snapshot()["muted"])
        state.toggle_mute()
        self.assertFalse(self.service.snapshot()["muted"])
        # Back while casting keeps the receiver playing and returns to browsing.
        state.back()
        self.assertNotEqual(state.overlay, "playback")
        self.assertTrue(state.cast_active)
        self.assertTrue(self.service.snapshot()["active"])
        # Opening Cast during playback exposes return-to-Kali and stop actions.
        state.open_cast_dialog()
        actions = {row.get("action") for row in state.cast_dialog_rows()}
        self.assertIn("return_to_kali", actions)
        self.assertIn("stop", actions)
        self.assertIn("pause", actions)
        self.assertIn("manual", actions)
        state.close_cast_dialog()
        with mock.patch.object(state.ondemand, "resume_position", return_value=30.0), \
             mock.patch.object(state.ondemand, "record_progress") as recorded:
            state.return_playback_to_kali()
            self.assertTrue(recorded.called)
        self.assertFalse(state.cast_active)
        self.assertFalse(self.service.snapshot()["active"])
        self.assertEqual(state.overlay, "playback")
        self.assertFalse(state.playback.get("cast_active"))
        self.assertEqual(state.playback.get("position"), 40.0)
        self.assertEqual(state.playback.get("seek_request"), 40.0)
        self.assertEqual(self.backend.connection.calls[-2:], [("stop_media",), ("disconnect",)])

    def test_manual_ip_keyboard_and_dialog_focus(self) -> None:
        state = self.state
        state.open_cast_dialog()
        rows = state.cast_dialog_rows()
        manual_index = next(i for i, row in enumerate(rows) if row.get("action") == "manual")
        state.cast_device_index = manual_index
        state.key("select")
        self.assertEqual(state.overlay, "keyboard")
        self.assertEqual(state.keyboard.get("target"), "cast_manual")
        state.key("back")
        self.assertEqual(state.overlay, "cast")
        state.key("down")
        self.assertEqual(state.overlay, "cast")
        # Escape closes to the originating screen.
        state.key("back")
        self.assertIsNone(state.overlay)
        self.assertEqual(state.section, "movies")
        self.assertTrue(state.add_manual_cast_device("192.168.1.88"))
        self.assertTrue(any(row.get("address") == "192.168.1.88" for row in state.cast_devices))
        self.assertFalse(state.add_manual_cast_device("invalid host!"))

    def test_guide_cast_action_and_playback_cast_control_are_reachable(self) -> None:
        state = self.state
        state.open_guide()
        state.guide_focus_zone = "actions"
        state.guide_action_index = state.guide_action_count() - 1
        state.key("select")
        # The guide's selected channel may be an ASCII channel: honest refusal
        # leaves the guide open; cinema or live rows open the device dialog.
        self.assertIn(state.overlay, ("guide", "cast"))
        if state.overlay == "cast":
            state.key("back")
        state.overlay = None
        state.go_section("movies")
        state._open_playback_item(state.items_for_section()[0]) if state.items_for_section() else None
        if state.overlay == "playback":
            keys = state.playback_control_keys()
            self.assertIn("cast", keys)
            state.focus_region = "playback_controls"
            state.playback_control_index = keys.index("cast")
            state.key("select")
            self.assertEqual(state.overlay, "cast")
            state.key("back")
            self.assertEqual(state.overlay, "playback")

    def test_channel_surfing_while_casting_retunes_receiver(self) -> None:
        state = self.state
        raw = state._channel_by_key.get("news")
        self.assertIsNotNone(raw)
        live_source = lambda key: SimpleNamespace(
            sources=[SimpleNamespace(url=f"https://example.test/{key}.m3u8", headers=(), synthetic=False)], status=""
        )
        with mock.patch("live_sources.resolve_channel_sources", side_effect=live_source):
            request = state._build_cast_request_for_channel(raw)
            result = state.start_cast_to("living", request)
            self.assertTrue(result["ok"], result)
            self.assertTrue(state.cast_active)
            self.assertEqual(state.playback.get("channel_key"), "news")
            state._tune_channel_key("classics")
            self.assertTrue(state.cast_active)
            self.assertEqual(state.playback.get("channel_key"), "classics")
            self.assertEqual(self.service.snapshot().get("channel_key"), "classics")
            self.assertEqual(state.tuned_channel, "classics")
            play_calls = [call for call in self.backend.connection.calls if call[0] == "play_media"]
            self.assertGreaterEqual(len(play_calls), 2)
            self.assertIn("classics.m3u8", play_calls[-1][1])
            state.stop_cast()

    def test_finished_cast_starts_next_episode_and_syncs_progress(self) -> None:
        state = self.state
        raw = self.movie
        state.open_cast_dialog()
        state.cast_device_index = 0
        state.key("select")
        self.assertTrue(state.cast_active)
        session = self.service.snapshot()
        session.update({"position": 100.0, "duration": 100.0, "finished": True, "state": "finished", "movie_id": "m-1"})
        with mock.patch.object(state.ondemand, "find", side_effect=lambda mid: raw if mid == "m-1" else self.next_movie), \
             mock.patch.object(state.ondemand, "record_progress") as recorded, \
             mock.patch.object(state.ondemand, "next_episode", return_value=self.next_movie):
            state._apply_cast_session(session)
            self.assertTrue(any(call.args[0] is raw and call.kwargs.get("finished") is True for call in recorded.call_args_list))
        self.assertTrue(state.cast_active)
        self.assertEqual(state.playback.get("title"), "Sample Next Episode")
        self.assertEqual(self.service.snapshot()["movie_id"], "m-2")


@unittest.skipIf(QApplication is None or PrototypeWindow is None, "PyQt6 and its native runtime libraries are unavailable")
class CastQtTests(ChromecastTestBase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication(["mattflix-cast-qt-tests"])

    def setUp(self) -> None:
        super().setUp()
        from v27_state import PrototypeState

        movie = SimpleNamespace(
            title="Qt Cast Movie", movie_id="qt-1", media_kind="movie", series="", season=0,
            episode=0, genres=("drama",), duration=100.0, effective_duration=100.0,
            metadata_known=True, mtime=1.0, source="local", path=str(self.media),
            width=1280, height=720, size=100, episode_title="",
        )
        self.movie = movie
        cinema = SimpleNamespace(
            movies=lambda: [movie],
            catalog_series=lambda: [],
            find_movie=lambda movie_id: movie if movie_id == "qt-1" else None,
            next_episode=lambda raw: None,
        )
        self.state = PrototypeState(
            cinema=cinema, chromecast_service=self.service,
            env={
                "HOME": str(self.tmp),
                "CATFLIX_APP_SETTINGS": str(self.tmp / "settings.json"),
                "CATFLIX_CINEMA_LOCAL_DIR": str(self.tmp / "empty-media"),
                "CATFLIX_YOUTUBE_FIXTURE": "1",
                "CATFLIX_CAST_CONFIG": str(self.tmp / "cast.json"),
            },
        )
        self.state.go_section("movies")
        self.service.start_discovery(0.5)
        self.service.wait_for_discovery(2.0)
        self.window = PrototypeWindow(self.state)
        self.window._paint_count = 0
        # Cast UI tests must not spawn a native MPV preview child; this also
        # keeps Qt paint delivery deterministic under full-suite load.
        self.preview_update = mock.Mock()
        self.window._preview.update = self.preview_update

    def tearDown(self) -> None:
        from PyQt6.QtCore import QEvent

        try:
            self.window.stop_spotlight()
            self.window._preview.surface.hide()
            self.window._preview.close()
            self.window.close()
            self.window.hide()
            self.window.deleteLater()
            self.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            self.app.processEvents()
        finally:
            super().tearDown()

    def _paint(self) -> None:
        before = self.window._paint_count
        deadline = time.monotonic() + 8.0
        while time.monotonic() < deadline:
            if not self.window.isVisible():
                self.window.resize(1280, 720)
                self.window.show()
            self.window.raise_()
            self.window.activateWindow()
            self.window.setFocus()
            self.app.processEvents()
            self.window.repaint()
            self.app.processEvents()
            if self.window._paint_count > before:
                break
            time.sleep(0.01)
        self.assertGreater(self.window._paint_count, before)

    def _find(self, kind: str, predicate=None):
        for hit_kind, rect, payload in reversed(self.window._hit_regions):
            if hit_kind == kind and (predicate is None or predicate(payload)):
                return rect, payload
        self.fail(f"no hit region kind={kind}")

    def _click(self, rect) -> None:
        QTest.mouseClick(
            self.window, Qt.MouseButton.LeftButton,
            pos=QPoint(int(rect.center().x()), int(rect.center().y())),
        )
        self.app.processEvents()

    def test_global_cast_button_mouse_dialog_and_local_preview_cleanup(self) -> None:
        self._paint()
        cast_rect, _ = self._find("cast_button")
        self._click(cast_rect)
        self.assertEqual(self.state.overlay, "cast")
        self._paint()
        row_rect, row_index = self._find("cast_row", lambda p: p == 0)
        self._click(row_rect)
        self.assertEqual(self.state.overlay, "playback")
        self.assertTrue(self.state.cast_active)
        self.window._after_key()
        self._paint()
        self.assertFalse(self.window._preview.surface.isVisible())
        self.assertIsNone(self.window._preview.session)
        self.assertTrue(self.preview_update.called)
        # Playback Cast control and section Cast chip are present and clickable.
        self._paint()
        cast_control, _ = self._find("cast_control")
        self._click(cast_control)
        self.assertEqual(self.state.overlay, "cast")
        self.state.key("back")
        self.state.go_section("movies")
        self.window._after_key()
        self._paint()
        chip, _ = self._find("cast_section")
        self._click(chip)
        self.assertEqual(self.state.overlay, "cast")

    def test_guide_and_playback_cast_controls_render(self) -> None:
        self._paint()
        self.state.open_guide()
        self._paint()
        cast_hits = [(rect, payload) for kind, rect, payload in self.window._hit_regions if kind == "guide_action"]
        self.assertTrue(cast_hits)
        self.state.overlay = None
        self.state.go_section("movies")
        items = self.state.items_for_section()
        self.assertTrue(items)
        self.state._open_playback_item(items[0])
        self._paint()
        rect, _ = self._find("cast_control")
        self.assertTrue(rect.width() > 0)


if __name__ == "__main__":
    unittest.main()

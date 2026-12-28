"""Phase 3 Virtual Linear TV tests (synthetic/local only, no network/R510)."""

from __future__ import annotations

import curses
import json
import os
import stat
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import catflix
import cinema
import virtual_tv
from channels import (
    CINEMA_PRE_AVIATION,
    CINEMA_POST_AVIATION,
    TUNABLE_CHANNELS,
    create_channel,
    guide_items,
    manual_channel_keys,
    normalize_channel,
)
from channels.cinema import CinemaChannel
from casting import CastManager, CastRegistry
from engine import Frame, HeadlessRenderer
from metadata import MetadataService
from tests.test_cli import FakeScreen
from virtual_tv import WEEK_SECONDS


def wait_until(predicate, timeout: float = 3.0, interval: float = 0.01):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = predicate()
        if result:
            return result
        time.sleep(interval)
    return predicate()


def temp_service(base: str) -> cinema.CinemaService:
    lib = cinema.CinemaLibrary(
        env={}, state_dir=base, cache_dir=os.path.join(base, "cache"), synthetic=True,
    )
    return cinema.CinemaService(lib)


def make_app(
    start: str,
    service: cinema.CinemaService,
    *,
    cast_manager=None,
    w: int = 80,
    h: int = 30,
):
    screen = FakeScreen(w, h)
    renderer = HeadlessRenderer(w, h)
    app = catflix.MattFlixApp(
        renderer, screen, cat_mode=False, mode="single", start_channel=start,
        duration_seconds=None, fps=12, seed=2, cinema_service=service,
        cast_manager=cast_manager,
    )
    return app, app.controller, renderer, screen


class VirtualRegistryTests(unittest.TestCase):
    def test_virtual_channels_available_and_ch47_preserved(self) -> None:
        self.assertEqual(normalize_channel("47"), "aviation_live")
        self.assertEqual(normalize_channel("39"), None)
        expected = [
            ("40", "cinema_comedy"), ("41", "cinema_scifi"), ("42", "cinema_classics"),
            ("43", "cinema_documentary"), ("44", "cinema_late_night"), ("45", "cinema_series"),
            ("46", "cinema_shorts"), ("48", "cinema_action_live"), ("49", "cinema_drama"),
            ("50", "cinema_thriller"), ("51", "cinema_family"), ("52", "cinema_animation"),
        ]
        for number, key in expected:
            self.assertEqual(normalize_channel(number), key)
            self.assertEqual(create_channel(number, 80, 30).id, key)
        numbers = [item["number"] for item in TUNABLE_CHANNELS]
        self.assertIn("47", numbers)
        self.assertNotIn("39", numbers)
        self.assertEqual(
            [item["key"] for item in CINEMA_PRE_AVIATION],
            ["cinema", "cinema_comedy", "cinema_scifi", "cinema_classics",
             "cinema_documentary", "cinema_late_night", "cinema_series", "cinema_shorts"],
        )
        self.assertEqual(
            [item["key"] for item in CINEMA_POST_AVIATION],
            ["cinema_action_live", "cinema_drama", "cinema_thriller", "cinema_family", "cinema_animation"],
        )
        keys = manual_channel_keys()
        aviation = keys.index("aviation_live")
        self.assertEqual(keys[aviation - 1], "cinema_shorts")
        self.assertEqual(keys[aviation + 1], "cinema_action_live")
        self.assertLess(keys.index("cinema_animation"), keys.index("dailybrief"))
        # Every existing earlier channel remains present.
        for old_key in ("mice", "news", "fireplace247", "bible", "classics", "omaha_live", "cinema"):
            self.assertIn(old_key, keys)
        self.assertIn("47", [item["number"] for item in guide_items(False)])


class VirtualScheduleTests(unittest.TestCase):
    def test_persistent_private_seven_day_schedule_and_restart(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = temp_service(td)
            now = cinema.CINEMA_EPOCH + 123.0
            slot = service.slot_at(now, "cinema_scifi")
            self.assertIsNotNone(slot)
            self.assertEqual(slot.movie.movie_id, "synthetic-signal")
            self.assertTrue(service.virtual_channel_available("cinema_scifi", now))
            path = os.path.join(td, "virtual_tv_schedule.json")
            self.assertTrue(os.path.isfile(path))
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
            with open(path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
            self.assertEqual(data["version"], 1)
            self.assertAlmostEqual(float(data["block_end"]) - float(data["block_start"]), WEEK_SECONDS, places=3)
            for key in ("cinema_scifi", "cinema_late_night", "cinema_shorts"):
                entries = data["channels"][key]
                self.assertTrue(entries, key)
                self.assertGreaterEqual(entries[0]["start_ts"], data["block_start"] - 1e-6)
                self.assertGreaterEqual(entries[-1]["end_ts"], data["block_end"] - 1e-6)
                self.assertLess(entries[-1]["start_ts"], data["block_end"])
            before = Path(path).read_bytes()
            # A new service instance reads the same persisted schedule.
            service2 = temp_service(td)
            again = service2.slot_at(now, "cinema_scifi")
            self.assertIsNotNone(again)
            self.assertEqual(again.movie.movie_id, slot.movie.movie_id)
            self.assertAlmostEqual(again.start_ts, slot.start_ts, places=6)
            self.assertAlmostEqual(again.end_ts, slot.end_ts, places=6)
            self.assertAlmostEqual(again.offset, slot.offset, places=6)
            self.assertEqual(Path(path).read_bytes(), before)

    def test_no_invented_genres_and_no_missing_files_scheduled(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = temp_service(td)
            good_comedy = os.path.join(td, "verified_comedy.mkv")
            missing_comedy = os.path.join(td, "missing_comedy.mkv")
            unclassified = os.path.join(td, "filename_only.mkv")
            empty_comedy = os.path.join(td, "empty_comedy.mkv")
            for path in (good_comedy, unclassified, empty_comedy):
                with open(path, "wb") as handle:
                    handle.write(b"x" if path != empty_comedy else b"")
            movies = [
                cinema.MovieEntry(
                    movie_id="good-comedy", title="Good Comedy", path=good_comedy, source="local",
                    duration=120.0, metadata_known=True, media_kind="movie",
                    genres=("cinema", "movie", "comedy"),
                ),
                cinema.MovieEntry(
                    movie_id="missing-comedy", title="Missing Comedy", path=missing_comedy, source="local",
                    duration=120.0, metadata_known=True, media_kind="movie",
                    genres=("cinema", "movie", "comedy"),
                ),
                cinema.MovieEntry(
                    movie_id="unclassified", title="Filename Comedy Guess", path=unclassified, source="local",
                    duration=120.0, metadata_known=True, media_kind="movie",
                    genres=("cinema", "movie"),
                ),
                cinema.MovieEntry(
                    movie_id="empty-comedy", title="Empty Comedy", path=empty_comedy, source="local",
                    duration=120.0, metadata_known=True, media_kind="movie",
                    genres=("cinema", "movie", "comedy"),
                ),
                cinema.MovieEntry(
                    movie_id="ep-one", title="Episode One", path="synthetic://ep-one", source="synthetic",
                    duration=90.0, metadata_known=True, media_kind="episode", series="Test Show",
                    season=1, episode=1, genres=("cinema", "series"),
                ),
            ]
            service._movies = movies
            now = cinema.CINEMA_EPOCH + 100.0
            comedy = service.slot_at(now, "cinema_comedy")
            self.assertIsNotNone(comedy)
            self.assertEqual(comedy.movie.movie_id, "good-comedy")
            entries = service.virtual_store.entries_for("cinema_comedy", now, movies, service._virtual_specs(), service.is_movie_available)
            ids = {entry["movie_id"] for entry in entries}
            self.assertEqual(ids, {"good-comedy"})
            self.assertNotIn("missing-comedy", ids)
            self.assertNotIn("unclassified", ids)
            self.assertNotIn("empty-comedy", ids)
            # No verified classics titles -> honest unavailable, not placeholder "actual".
            self.assertIsNone(service.slot_at(now, "cinema_classics"))
            self.assertIn("NO VERIFIED CLASSICS", service.virtual_channel_status("cinema_classics", now))
            provider = cinema.CinemaScheduleProvider(service)
            items = [item for item in guide_items(False) if item["key"] in ("cinema_comedy", "cinema_classics")]
            rows = provider.programs_for(items, [now], now)
            self.assertFalse(rows["cinema_classics"][0].actual)
            self.assertIn("NO VERIFIED CLASSICS", rows["cinema_classics"][0].description)
            self.assertTrue(rows["cinema_comedy"][0].actual)
            # Series channel includes only the verified episode.
            series = service.slot_at(now, "cinema_series")
            self.assertIsNotNone(series)
            self.assertEqual(series.movie.movie_id, "ep-one")

    def test_guide_start_end_times_upcoming_and_episode_transitions(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = temp_service(td)
            now = cinema.CINEMA_EPOCH + 20.0
            provider = cinema.CinemaScheduleProvider(service)
            items = [item for item in guide_items(False) if item["key"] in ("cinema_scifi", "cinema_classics")]
            rows = provider.programs_for(items, [now, now + 1800.0], now)
            row = rows["cinema_scifi"][0]
            slot = service.slot_at(now + 1.0, "cinema_scifi")
            self.assertTrue(row.actual)
            self.assertEqual(row.source, "virtual-schedule")
            self.assertEqual(row.title, slot.movie.title)
            self.assertIn("Airing", row.description)
            self.assertIn("Upcoming:", row.description)
            self.assertEqual(row.status, f"{cinema._clock(slot.start_ts)}-{cinema._clock(slot.feature_end_ts)}")
            self.assertGreater(row.duration_minutes, 0)
            self.assertFalse(rows["cinema_classics"][0].actual)
            self.assertEqual(rows["cinema_classics"][0].source, "virtual-unavailable")

            # Verified series episode transitions follow wall-clock boundaries.
            episodes = [
                cinema.MovieEntry(
                    movie_id="ep-a", title="A Episode", path="synthetic://ep-a", source="synthetic",
                    duration=60.0, metadata_known=True, media_kind="episode", series="Show",
                    season=1, episode=1, genres=("cinema", "series"),
                ),
                cinema.MovieEntry(
                    movie_id="ep-b", title="B Episode", path="synthetic://ep-b", source="synthetic",
                    duration=45.0, metadata_known=True, media_kind="episode", series="Show",
                    season=1, episode=2, genres=("cinema", "series"),
                ),
            ]
            service._movies = episodes
            service._virtual_store = None
            base = cinema.CINEMA_EPOCH + WEEK_SECONDS * 200 + 10.0
            first = service.slot_at(base, "cinema_series")
            self.assertIsNotNone(first)
            after = service.slot_at(first.end_ts + 3.0, "cinema_series")
            self.assertIsNotNone(after)
            self.assertNotEqual(after.movie.movie_id, first.movie.movie_id)
            self.assertAlmostEqual(after.offset, 3.0, places=3)
            upcoming = service.upcoming(base, 2, "cinema_series")
            self.assertEqual(len(upcoming), 2)
            self.assertAlmostEqual(upcoming[0].start_ts, first.end_ts, places=6)


class VirtualChannelSessionTests(unittest.TestCase):
    def test_start_over_is_independent_and_go_live_returns_to_wall_clock(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = temp_service(td)
            now = cinema.CINEMA_EPOCH + 640.0
            path = os.path.join(td, "virtual_tv_schedule.json")
            service.slot_at(now, "cinema_scifi")
            before = Path(path).read_bytes()
            channel = CinemaChannel("cinema_scifi", 80, 30, service=service)
            frame = Frame(80, 30)
            with mock.patch("channels.cinema.time.time", return_value=now):
                channel.draw(frame)
                self.assertFalse(channel.start_over_active)
                live_offset = float(channel._base_position)
                self.assertAlmostEqual(live_offset, 640.0, places=3)
                self.assertTrue(channel.start_over())
                frame.clear()
                channel.draw(frame)
                self.assertTrue(channel.start_over_active)
                self.assertEqual(channel.current_movie.movie_id, "synthetic-signal")
                self.assertEqual(float(channel._base_position), 0.0)
                # Persisted schedule and live clock are unchanged by Start Over.
                self.assertEqual(Path(path).read_bytes(), before)
                live_now = service.slot_at(now, "cinema_scifi")
                self.assertAlmostEqual(live_now.offset, 640.0, places=3)
                self.assertTrue(channel.go_live())
                frame.clear()
                channel.draw(frame)
                self.assertFalse(channel.start_over_active)
                self.assertAlmostEqual(float(channel._base_position), 640.0, places=3)
                self.assertEqual(Path(path).read_bytes(), before)
                channel.close()

    def test_channel_keys_start_over_go_live_watch_later_and_menu(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = temp_service(td)
            now = cinema.CINEMA_EPOCH + 300.0
            channel = CinemaChannel("cinema_scifi", 80, 30, service=service)
            frame = Frame(80, 30)
            with mock.patch("channels.cinema.time.time", return_value=now):
                channel.draw(frame)
                self.assertTrue(channel.handle_key(ord("r")))
                self.assertEqual(channel.consume_notice(), "START OVER")
                self.assertTrue(channel.start_over_active)
                self.assertTrue(channel.handle_key(ord("v")))
                self.assertEqual(channel.consume_notice(), "GO LIVE")
                self.assertFalse(channel.start_over_active)
                self.assertTrue(channel.handle_key(ord("w")))
                self.assertEqual(channel.consume_notice(), "ADDED TO WATCH LATER")
                self.assertTrue(channel.watch_later_active())
                # Watch Later is stored in private watch state and reloads.
                self.assertTrue(cinema.CinemaState(td).is_watchlisted("synthetic-signal"))
                self.assertTrue(channel.handle_key(ord("w")))
                self.assertEqual(channel.consume_notice(), "REMOVED FROM WATCH LATER")
                self.assertFalse(channel.watch_later_active())
                channel.handle_key(ord("o"))
                self.assertTrue(channel.overlay_open)
                frame.clear()
                channel.draw(frame)
                menu_text = frame.to_text()
                self.assertIn("VIRTUAL LINEAR TV", menu_text)
                self.assertIn("START OVER", menu_text)
                self.assertIn("WATCH LATER", menu_text)
                self.assertIn("CAST CURRENT PROGRAM", menu_text)
                self.assertTrue(channel.consume_action() is None)
                channel.close()

    def test_watch_later_persists_across_service_restart(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = temp_service(td)
            channel = CinemaChannel("cinema_scifi", 80, 30, service=service)
            frame = Frame(80, 30)
            with mock.patch("channels.cinema.time.time", return_value=cinema.CINEMA_EPOCH + 50.0):
                channel.draw(frame)
                self.assertTrue(channel.toggle_watch_later())
                channel.close()
            reloaded = cinema.CinemaState(td)
            self.assertTrue(reloaded.is_watchlisted("synthetic-signal"))

    def test_broadcast_boundary_auto_transition_and_ended_start_over(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = temp_service(td)
            base = cinema.CINEMA_EPOCH + 100.0
            first = service.slot_at(base, "cinema_scifi")
            channel = CinemaChannel("cinema_scifi", 80, 30, service=service)
            frame = Frame(80, 30)
            with mock.patch("channels.cinema.time.time", return_value=base):
                channel.draw(frame)
                first_start = channel._slot.start_ts
                self.assertTrue(channel.start_over())
                frame.clear()
                channel.draw(frame)
                channel._ended_start_over = True
                frame.clear()
                channel.draw(frame)
                self.assertIn("START OVER ENDED", frame.to_text())
                channel.go_live()
            next_ts = first.end_ts + 5.0
            with mock.patch("channels.cinema.time.time", return_value=next_ts):
                frame.clear()
                channel.draw(frame)
                self.assertIsNotNone(channel._slot)
                self.assertGreater(channel._slot.start_ts, first_start)
                self.assertAlmostEqual(float(channel._base_position), 5.0, places=3)
                channel.update(0.05)
            channel.close()

    def test_program_info_description_and_poster_and_honest_unavailable(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = temp_service(td)
            service.metadata_service = MetadataService(
                state_dir=td, cache_dir=os.path.join(td, "metadata"), env={},
            )
            now = cinema.CINEMA_EPOCH + 80.0
            channel = CinemaChannel("cinema_scifi", 80, 30, service=service)
            with mock.patch("channels.cinema.time.time", return_value=now):
                self.assertTrue(channel.open_program_info())
                self.assertTrue(wait_until(lambda: not channel._info_loading, 2.0))
                info = channel.program_info()
                self.assertEqual(info["title"], "Synthetic Movie: Signal Beyond")
                self.assertIn("fictional crew", info["description"])
                self.assertTrue(info["poster"])
                self.assertTrue(os.path.isfile(info["poster"]))
                self.assertEqual(info["metadata_source"], "synthetic")
                self.assertGreater(info["start_ts"], 0)
                self.assertGreater(info["end_ts"], info["start_ts"])
                frame = Frame(80, 30)
                channel.draw(frame)
                text = frame.to_text()
                self.assertIn("PROGRAM INFO", text)
                self.assertIn("SIGNAL BEYOND", text)
                self.assertIn("GENRES", text)
                channel.close()

            # No verified metadata -> honest message and no invented poster.
            service2 = temp_service(td + "_2")
            service2.metadata_service = SimpleNamespace(
                lookup=lambda movie: SimpleNamespace(record=None, message="TMDB KEY NOT SET"),
                artwork_path=lambda record, kind="poster": "",
            )
            channel2 = CinemaChannel("cinema_scifi", 80, 30, service=service2)
            with mock.patch("channels.cinema.time.time", return_value=now):
                channel2.open_program_info()
                self.assertTrue(wait_until(lambda: not channel2._info_loading, 2.0))
                info2 = channel2.program_info()
                self.assertIn("TMDB KEY NOT SET", info2["description"])
                self.assertEqual(info2["poster"], "")
                frame = Frame(80, 30)
                channel2.draw(frame)
                self.assertIn("NO VERIFIED POSTER", frame.to_text())
                channel2.close()

    def test_virtual_menu_cast_opens_only_verified_destinations(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = temp_service(td)
            registry = CastRegistry(os.path.join(td, "cast.json"))
            registry.paired = [
                {"device_id": "verified-roku", "name": "Verified Roku", "kind": "roku", "verified": True},
                {"device_id": "unverified-guess", "name": "Unverified Guess", "kind": "google_cast", "verified": False},
            ]
            manager = CastManager(
                registry,
                playback_availability=lambda mode: SimpleNamespace(available=mode in ("ascii", "vlc", "chromium"), reason="x"),
                transport=lambda device, item, **kw: True,
            )
            app, ctrl, renderer, _ = make_app("cinema_scifi", service, cast_manager=manager)
            frame = renderer.frame
            frame.clear()
            app.render(frame)
            channel = ctrl.current
            with mock.patch("channels.cinema.time.time", return_value=cinema.CINEMA_EPOCH + 120.0):
                channel.handle_key(ord("o"))
                # Select CAST CURRENT PROGRAM (menu item index 4) and confirm.
                for _ in range(4):
                    app.handle_key(curses.KEY_DOWN)
                app.handle_key(10)
                self.assertIsNotNone(app.play_on_screen)
                self.assertTrue(channel._suspended)
                device_ids = [row["device_id"] for row in app.play_on_screen.devices]
                self.assertIn("verified-roku", device_ids)
                self.assertNotIn("unverified-guess", device_ids)
                self.assertIn("local_ascii", device_ids)
                # Closing the cast modal resumes the virtual channel lazily.
                app.handle_key(27)
                self.assertIsNone(app.play_on_screen)
                self.assertTrue(channel._suspended is False)
                channel.close()
                ctrl.close()

    def test_construction_and_guide_scheduling_do_not_decode_and_switching_closes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = temp_service(td)
            with mock.patch("live_video.LiveVideoPlayer.__init__", side_effect=AssertionError("no decoder")):
                for key in cinema.VIRTUAL_ACTIVE_KEYS:
                    channel = CinemaChannel(key, 80, 30, service=service)
                    channel.update(1.0)
                    channel.close()
                provider = cinema.CinemaScheduleProvider(service)
                items = [item for item in guide_items(False) if item["key"] in cinema.VIRTUAL_ACTIVE_KEYS]
                provider.programs_for(items, [cinema.CINEMA_EPOCH + 1.0], cinema.CINEMA_EPOCH + 1.0)
                app, ctrl, renderer, _ = make_app("cinema_comedy", service)
                # CH40 has no verified synthetic titles: it must show an honest slate,
                # not construct a decoder for a placeholder program.
                frame = renderer.frame
                frame.clear()
                app.render(frame)
                self.assertIsNone(getattr(ctrl.current, "_player", None))
                self.assertIn("VIRTUAL CHANNEL UNAVAILABLE", frame.to_text())
            # Tune from a playing virtual channel to another; old decoder closes.
            app2, ctrl2, renderer2, _ = make_app("cinema_scifi", service)
            frame = renderer2.frame
            with mock.patch("channels.cinema.time.time", return_value=cinema.CINEMA_EPOCH + 100.0):
                frame.clear()
                app2.render(frame)
                first_channel = ctrl2.current
                self.assertIsNotNone(first_channel._player)
                app2._tune("cinema_late_night")
                ctrl2.update(0.7)
                self.assertTrue(first_channel._closed)
                self.assertNotEqual(ctrl2.current.id, first_channel.id)
                ctrl2.close()

    def test_missing_scheduled_file_is_not_replaced_silently(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = temp_service(td)
            path = os.path.join(td, "comedy.mkv")
            with open(path, "wb") as handle:
                handle.write(b"x")
            movie = cinema.MovieEntry(
                movie_id="gone-comedy", title="Gone Comedy", path=path, source="local",
                duration=120.0, metadata_known=True, media_kind="movie",
                genres=("cinema", "movie", "comedy"),
            )
            service._movies = [movie]
            now = cinema.CINEMA_EPOCH + 60.0
            self.assertIsNotNone(service.slot_at(now, "cinema_comedy"))
            os.unlink(path)
            # Existing persisted entry is retained but never replaced by another title.
            self.assertIsNone(service.slot_at(now, "cinema_comedy"))
            self.assertIn("UNAVAILABLE", service.virtual_channel_status("cinema_comedy", now))
            self.assertIn("NOT REPLACED", service.virtual_channel_status("cinema_comedy", now))
            frame = Frame(80, 30)
            channel = CinemaChannel("cinema_comedy", 80, 30, service=service)
            with mock.patch("channels.cinema.time.time", return_value=now):
                channel.draw(frame)
                self.assertIn("VIRTUAL CHANNEL UNAVAILABLE", frame.to_text())
                channel.close()


if __name__ == "__main__":
    unittest.main()

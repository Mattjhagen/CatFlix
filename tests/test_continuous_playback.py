"""Continuous playback, Up Next, autoplay settings and verified skip markers."""

from __future__ import annotations

import curses
import json
import os
import stat
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import catflix
import home
from app_settings import (
    AppSettings,
    AppSettingsStore,
    cycle_setting,
    format_setting,
    verified_skip_markers,
)
from engine import Frame, HeadlessRenderer, style_background
from playback import PlaybackMedia, PlaybackResult
from tests.test_cli import FakeScreen
from up_next import UpNextController


def make_app(tmp, **kwargs):
    screen = FakeScreen(80, 30)
    renderer = HeadlessRenderer(80, 30)
    store = AppSettingsStore(os.path.join(tmp, "app_settings.json"))
    app = catflix.MattFlixApp(
        renderer, screen, cat_mode=False, mode="single", start_channel="mice",
        duration_seconds=None, fps=12, seed=2, settings_store=store, **kwargs,
    )
    return app, renderer, store


def movie(mid, title, *, kind="episode", series="Show", season=1, episode=1, duration=100.0):
    return SimpleNamespace(
        movie_id=mid, title=title, media_kind=kind, series=series, season=season,
        episode=episode, effective_duration=duration, duration=duration, source="local",
        metadata_known=True, genres=("Drama",),
    )


class AppSettingsTests(unittest.TestCase):
    def test_defaults_validation_cycle_and_private_save(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "app_settings.json")
            store = AppSettingsStore(path)
            settings = store.load()
            self.assertTrue(settings.autoplay_next)
            self.assertEqual(settings.autoplay_countdown, 10)
            self.assertEqual(settings.still_watching_hours, 0)
            self.assertEqual(settings.sleep_timer_minutes, 0)
            self.assertTrue(settings.skip_intro)
            self.assertTrue(settings.skip_credits)

            cycle_setting(settings, "autoplay_next")
            self.assertFalse(settings.autoplay_next)
            cycle_setting(settings, "autoplay_countdown")
            self.assertEqual(settings.autoplay_countdown, 15)
            cycle_setting(settings, "still_watching_hours")
            self.assertEqual(settings.still_watching_hours, 2)
            cycle_setting(settings, "sleep_timer_minutes")
            self.assertEqual(settings.sleep_timer_minutes, 30)
            self.assertEqual(format_setting(settings, "autoplay_next"), "OFF")
            self.assertEqual(format_setting(settings, "still_watching_hours"), "2 HOURS")
            self.assertTrue(store.save(settings))
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)

            loaded = AppSettingsStore(path).load()
            self.assertFalse(loaded.autoplay_next)
            self.assertEqual(loaded.autoplay_countdown, 15)
            self.assertEqual(loaded.still_watching_hours, 2)
            self.assertEqual(loaded.sleep_timer_minutes, 30)

    def test_invalid_values_fall_back_and_unknown_fields_ignored(self) -> None:
        settings = AppSettings.from_dict({
            "autoplay_countdown": 7,
            "still_watching_hours": "bogus",
            "sleep_timer_minutes": 999,
            "skip_intro": "false",
            "default_destination": "roku-living-room",
            "preferred_quality": "potato",
            "max_transcodes": 99,
        })
        self.assertEqual(settings.autoplay_countdown, 10)
        self.assertEqual(settings.still_watching_hours, 0)
        self.assertEqual(settings.sleep_timer_minutes, 0)
        self.assertFalse(settings.skip_intro)
        self.assertEqual(settings.default_destination, "roku-living-room")
        self.assertEqual(settings.preferred_quality, "auto")
        self.assertEqual(settings.max_transcodes, 8)


class VerifiedMarkerTests(unittest.TestCase):
    def test_only_verified_in_bounds_markers_are_returned(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "markers.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump({
                    "good": {"verified": True, "source": "owner checked",
                             "intro_start": 0, "intro_end": 55,
                             "credits_start": 3510, "credits_end": 3600},
                    "unverified": {"verified": False, "source": "guess",
                                   "intro_start": 0, "intro_end": 30},
                    "no-source": {"verified": True, "intro_start": 0, "intro_end": 30},
                    "out-of-range": {"verified": True, "source": "owner checked",
                                     "intro_start": 0, "intro_end": 5000},
                    "reversed": {"verified": True, "source": "owner checked",
                                 "credits_start": 3000, "credits_end": 2000},
                }, handle)
            good = verified_skip_markers("good", 3600.0, path=path)
            self.assertEqual(good["intro_start"], 0.0)
            self.assertEqual(good["intro_end"], 55.0)
            self.assertEqual(good["credits_start"], 3510.0)
            self.assertEqual(verified_skip_markers("unverified", 3600.0, path=path), {})
            self.assertEqual(verified_skip_markers("no-source", 3600.0, path=path), {})
            self.assertEqual(verified_skip_markers("out-of-range", 3600.0, path=path), {})
            bad = verified_skip_markers("reversed", 3600.0, path=path)
            self.assertNotIn("credits_start", {k: v for k, v in bad.items() if k != "credits_start"})
            self.assertNotIn("credits_end", bad)
            self.assertEqual(verified_skip_markers("missing", 3600.0, path=path), {})


class UpNextOverlayTests(unittest.TestCase):
    def test_countdown_keys_spotlight_and_render(self) -> None:
        ctrl = UpNextController()
        nxt = movie("ep2", "Second", season=1, episode=2)
        ctrl.show_episode(nxt, title="Show - S01E02 Second", description="Next part.", countdown=10)
        self.assertTrue(ctrl.visible)
        self.assertIsNone(ctrl.tick(4.0))
        self.assertEqual(ctrl.remaining, 6.0)
        self.assertEqual(ctrl.handle_key(ord("l")), None)
        self.assertEqual(ctrl.selected, 1)
        self.assertEqual(ctrl.handle_key(10), "cancel")
        self.assertEqual(ctrl.handle_spotlight("pointer_double"), "cancel")
        self.assertEqual(ctrl.selected, 1)
        self.assertEqual(ctrl.handle_spotlight("pointer_single"), "cancel")
        self.assertEqual(ctrl.handle_spotlight("next"), None)
        self.assertEqual(ctrl.selected, 0)
        self.assertEqual(ctrl.handle_spotlight("pointer_single"), "play")
        self.assertEqual(ctrl.tick(7.0), "play")

        frame = Frame(80, 30, False)
        ctrl.show_episode(nxt, title="Show - S01E02 Second", description="Next part.", countdown=10)
        ctrl.render(frame)
        text = frame.to_text()
        self.assertIn("UP NEXT", text)
        self.assertIn("SHOW - S01E02 SECOND", text)
        self.assertIn("Next part.", text)
        self.assertIn("PLAY NOW", text)
        self.assertIn("CANCEL", text)
        self.assertIn("DESTINATION: LOCAL_ASCII", text)
        for style in frame.styles:
            self.assertNotEqual(style_background(style), curses.COLOR_BLUE)

    def test_still_watching_does_not_auto_advance(self) -> None:
        ctrl = UpNextController()
        ctrl.show_still_watching(hours=2, pending_next_id="ep3")
        self.assertIsNone(ctrl.tick(999.0))
        self.assertEqual(ctrl.pending_next_id, "ep3")
        self.assertEqual(ctrl.handle_spotlight("pointer_single"), "continue")
        ctrl.selected = 1
        self.assertEqual(ctrl.handle_key(27), "cancel")


class ContinuousPlaybackIntegrationTests(unittest.TestCase):
    def test_settings_page_cycles_and_persists(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app, renderer, store = make_app(tmp)
            app.open_home()
            app.home_selected = next(i for i, item in enumerate(home.HOME_APPS) if item["key"] == "settings")
            app.handle_key(10)
            app.handle_key(9)  # Tab to autoplay page
            self.assertEqual(app.home_settings_page, 1)
            frame = renderer.frame
            frame.clear()
            app.render(frame)
            text = frame.to_text()
            self.assertIn("AUTOPLAY & SLEEP", text)
            self.assertIn("AUTOPLAY NEXT EPISODE: ON", text)
            self.assertIn("SLEEP TIMER: OFF", text)
            app.handle_key(10)
            self.assertFalse(app.app_settings.autoplay_next)
            self.assertFalse(store.load().autoplay_next)
            app.handle_key(curses.KEY_DOWN)
            app.handle_key(10)
            self.assertEqual(store.load().autoplay_countdown, 15)
            # Cycle sleep timer to 30 minutes through the remaining rows.
            for _ in range(2):
                app.handle_key(curses.KEY_DOWN)
            app.handle_key(10)
            self.assertEqual(store.load().sleep_timer_minutes, 30)
            self.assertIsNotNone(app.sleep_timer_deadline)

    def test_completed_episode_shows_up_next_then_plays_and_cleans_up(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app, _renderer, _store = make_app(tmp)
            ep1 = movie("ep1", "First", season=1, episode=1)
            ep2 = movie("ep2", "Second", season=1, episode=2)
            service = SimpleNamespace(
                find_movie=lambda mid: {"ep1": ep1, "ep2": ep2}.get(mid),
                next_episode=lambda m: ep2 if m is ep1 else None,
                materialize_movie=lambda m: os.path.join(tmp, "fake.mp4"),
                record_progress=lambda *a, **k: None,
            )
            app.cinema_service = service
            app.playback_mode = "vlc"
            app.metadata_service = None
            frame_media = []
            with mock.patch.object(catflix, "detect_player", return_value=SimpleNamespace(available=True)):
                with mock.patch.object(app, "_run_graphical_playback",
                                       side_effect=lambda media, mode: PlaybackResult("completed", mode, position=media.duration, finished=True)):
                    self.assertTrue(app._play_movie_external(ep1, from_beginning=True))
                    self.assertTrue(app.up_next.visible)
                    self.assertEqual(app.up_next.kind, "next")
                    self.assertEqual(app.up_next.next_movie_id, "ep2")
                    self.assertEqual(app.up_next.destination, "local_vlc")
                    self.assertEqual(app.up_next.remaining, app.app_settings.autoplay_countdown)
                    # Cancel via Spotlight returns to series detail and cleans the overlay.
                    with mock.patch.object(app, "open_media_detail") as opened:
                        app._handle_spotlight_action(SimpleNamespace(kind="pointer_double"))
                        opened.assert_called_once_with("ep1")
                    self.assertFalse(app.up_next.visible)
                    self.assertEqual(app._up_next_source_movie_id, "ep1")

                    # Autoplay countdown expiry launches the next episode.
                    self.assertTrue(app._play_movie_external(ep1, from_beginning=True))
                    with mock.patch.object(app, "_play_cinema_movie", return_value=True) as play:
                        app._tick_continuous(float(app.app_settings.autoplay_countdown))
                        play.assert_called_once_with("ep2", from_beginning=True)
                    self.assertFalse(app.up_next.visible)

    def test_final_episode_returns_to_detail_and_missing_next_is_graceful(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app, _renderer, _store = make_app(tmp)
            ep1 = movie("ep1", "First", season=1, episode=1)
            ep2 = movie("ep2", "Second", season=1, episode=2)
            app.app_settings.autoplay_next = True
            app._start_up_next(ep1, ep2, destination="local_vlc")
            self.assertTrue(app.up_next.visible)
            with mock.patch.object(app, "_play_cinema_movie", return_value=False):
                with mock.patch.object(app, "open_media_detail") as opened:
                    app._handle_up_next_action("play")
                    opened.assert_called_once_with("ep1")
            self.assertFalse(app.up_next.visible)

            service = SimpleNamespace(
                find_movie=lambda mid: ep1 if mid == "ep1" else None,
                next_episode=lambda m: None,
                materialize_movie=lambda m: os.path.join(tmp, "fake.mp4"),
                record_progress=lambda *a, **k: None,
            )
            app.cinema_service = service
            app.playback_mode = "vlc"
            with mock.patch.object(catflix, "detect_player", return_value=SimpleNamespace(available=True)):
                with mock.patch.object(app, "_run_graphical_playback",
                                       return_value=PlaybackResult("completed", "vlc", position=100.0, finished=True)):
                    with mock.patch.object(app, "open_media_detail") as opened:
                        self.assertTrue(app._play_movie_external(ep1, from_beginning=True))
                        opened.assert_called_once_with("ep1")

    def test_still_watching_and_sleep_timer(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app, _renderer, _store = make_app(tmp)
            app.app_settings.still_watching_hours = 2
            app.continuous_watch_seconds = 7200.0
            ep1 = movie("ep1", "First", season=1, episode=1)
            ep2 = movie("ep2", "Second", season=1, episode=2)
            app._start_up_next(ep1, ep2, destination="local_vlc")
            self.assertEqual(app.up_next.kind, "still_watching")
            self.assertEqual(app.up_next.pending_next_id, "ep2")
            self.assertIsNone(app.up_next.tick(999.0))
            app.handle_key(10)  # Continue
            self.assertEqual(app.up_next.kind, "next")
            self.assertEqual(app.up_next.next_movie_id, "ep2")

            app.app_settings.sleep_timer_minutes = 30
            app._reset_sleep_timer()
            app.sleep_timer_deadline = time.monotonic() - 1.0
            app._tick_continuous(0.1)
            self.assertTrue(app.paused)
            self.assertIsNone(app.sleep_timer_deadline)
            self.assertIn("SLEEP TIMER", str(app.toast_text or ""))

    def test_verified_skip_markers_adjust_intro_and_credits_session(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            markers = os.path.join(tmp, "markers.json")
            with open(markers, "w", encoding="utf-8") as handle:
                json.dump({"ep1": {"verified": True, "source": "owner checked",
                                   "intro_start": 0, "intro_end": 45,
                                   "credits_start": 80, "credits_end": 100}}, handle)
            app, _renderer, _store = make_app(tmp)
            ep = movie("ep1", "First", duration=100.0)
            app.cinema_service = SimpleNamespace(
                state=SimpleNamespace(position=lambda mid: 0.0, is_finished=lambda mid: False),
            )
            with mock.patch.dict(os.environ, {"CATFLIX_SKIP_MARKERS": markers}):
                self.assertEqual(app._movie_resume_start(ep, from_beginning=True), 45.0)
                app.app_settings.skip_intro = False
                self.assertEqual(app._movie_resume_start(ep, from_beginning=True), 0.0)

            class FakeSession:
                mode = "vlc"
                def __init__(self):
                    self.stopped = False
                def poll(self):
                    return 0 if self.stopped else None
                def position(self):
                    return 81.0
                def stop(self):
                    self.stopped = True
                def result(self, stopped_by_user=False):
                    return PlaybackResult("stopped", "vlc", position=81.0)
            session = FakeSession()
            app.stdscr = SimpleNamespace(getch=lambda: -1)
            media = PlaybackMedia(kind="movie", title="First", source="x", movie_id="ep1",
                                  start_position=0.0, duration=100.0, skip_credits_at=80.0)
            result = app._monitor_playback_session(session, media)
            self.assertEqual(result.status, "completed")
            self.assertTrue(result.finished)
            self.assertTrue(session.stopped)


if __name__ == "__main__":
    unittest.main()

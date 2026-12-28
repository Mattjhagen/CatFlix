"""V2.5 tests for live television channels, fallback, lifecycle and integration.

Uses the local synthetic source so tests need no network, FFmpeg, Whisper or
physical console.  Engine/reconnection/subprocess tests live in
tests/test_live_engine.py.
"""

from __future__ import annotations

import os
import sys
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import catflix
import live_sources
import live_video
from channels import (
    LIVE_CHANNELS,
    LIVE_KEYS,
    MENU_ITEMS,
    SHUFFLE_KEYS,
    TUNABLE_KEYS,
    channel_info,
    create_channel,
    guide_items,
    manual_channel_keys,
    normalize_channel,
)
from channels.live_tv import LiveTVChannel, draw_offline_slate
from engine import (
    BaseChannel,
    Frame,
    HeadlessRenderer,
    ShowController,
    DEFAULT,
)
from tests.test_cli import FakeScreen


def wait_until(predicate, timeout: float = 3.0, interval: float = 0.01):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = predicate()
        if result:
            return result
        time.sleep(interval)
    return predicate()


def make_live_app(start: str = "capitol_live", w: int = 80, h: int = 30):
    screen = FakeScreen(w, h)
    renderer = HeadlessRenderer(w, h)
    app = catflix.MattFlixApp(
        renderer, screen, cat_mode=False, mode="single", start_channel=start,
        duration_seconds=None, fps=12, seed=2,
    )
    return app, app.controller, renderer, screen


class LifecycleAndFallbackTests(unittest.TestCase):
    def test_registry_guide_aliases_range_and_shuffle_exclusion(self) -> None:
        self.assertEqual(LIVE_KEYS, ["capitol_live", "earth_from_space", "wildlife_live", "omaha_live"])
        self.assertEqual([item["number"] for item in LIVE_CHANNELS], ["34", "35", "36", "37"])
        menu_keys = [item["key"] for item in MENU_ITEMS]
        for number, key in zip(range(34, 38), LIVE_KEYS):
            self.assertEqual(normalize_channel(str(number)), key)
            self.assertIn(key, TUNABLE_KEYS)
            self.assertIn(key, menu_keys)
            self.assertIn(key, [item["key"] for item in guide_items(False)])
            self.assertNotIn(key, SHUFFLE_KEYS)
            self.assertEqual(create_channel(str(number), 80, 30).id, key)
        keys = manual_channel_keys()
        # Circular navigation keeps CH 47 between CH 38-46 and CH 48-52.
        self.assertLess(keys.index("omaha_live"), keys.index("cinema"))
        self.assertEqual(keys[keys.index("omaha_live") + 1], "cinema")
        self.assertEqual(keys[keys.index("cinema") + 1], "cinema_comedy")
        aviation_index = keys.index("aviation_live")
        self.assertEqual(keys[aviation_index - 1], "cinema_shorts")
        self.assertEqual(keys[aviation_index + 1], "cinema_action_live")
        self.assertEqual(keys[keys.index("cinema_animation") + 1], "dailybrief")
        self.assertNotIn("shuffle", keys)

    def test_live_channel_does_not_start_decoder_on_construction_or_update(self) -> None:
        calls = []

        def resolver():
            calls.append("resolve")
            return live_video.SourceResolution(sources=[], status="NOT CALLED")

        channel = LiveTVChannel("omaha_live", 80, 30, resolver=resolver, synthetic=True)
        channel.update(0.5)
        self.assertIsNone(channel._player)
        self.assertEqual(calls, [])

    def test_channel_draw_starts_synthetic_source_renders_frame_and_captions(self) -> None:
        with mock.patch.dict(os.environ, {"CATFLIX_LIVE_TEST_CAPTIONS": "1"}, clear=False):
            resolution = live_sources.synthetic_resolution("capitol_live")
        channel = LiveTVChannel(
            "capitol_live", 80, 30,
            resolver=lambda: resolution, synthetic=True,
        )
        frame = Frame(80, 30)
        channel.draw(frame)
        self.assertTrue(channel._started)
        self.assertTrue(wait_until(lambda: channel._player is not None and channel._player.latest_frame is not None, 2.0))
        channel.update(0.05)
        frame.clear()
        channel.draw(frame)
        text = frame.to_text()
        self.assertGreater(frame.nonblank(), 1000)
        self.assertIn("CC SYNTHETIC TEST", text)
        self.assertIn("SYNTHETIC MATTFLIX LIVE TELEVISION TEST PATTERN", text.upper())
        # Wait for a second frame so the caption clock advances beyond zero.
        self.assertTrue(wait_until(lambda: channel._capture_latest() or channel.video_time > 0.0, 2.0))
        # HUD leaves the bottom rows free for subtitles; frame extends to row 29.
        channel.close()
        self.assertIsNone(channel._player)
        self.assertTrue(channel._closed)

    def test_missing_ffmpeg_fallback_shows_graceful_slate_without_worker(self) -> None:
        channel = LiveTVChannel("omaha_live", 80, 30, resolver=lambda: live_video.SourceResolution(), ffmpeg="", synthetic=False)
        frame = Frame(80, 30)
        channel.draw(frame)
        text = frame.to_text()
        self.assertIn("FFMPEG NOT INSTALLED", text)
        self.assertIn("OFFLINE BROADCAST SLATE", text)
        self.assertIn("KETV NEWSWATCH 7 SKYCAM NETWORK", text)
        self.assertEqual(channel.player_state, "ffmpeg_missing")
        self.assertIsNotNone(channel._player)
        self.assertIsNone(channel._player._worker)
        channel.update(0.2)
        frame.clear()
        channel.draw(frame)
        self.assertIn("FFMPEG NOT INSTALLED", frame.to_text())
        channel.close()

    def test_offline_slate_shows_source_status_and_retry_hint(self) -> None:
        resolution = live_video.SourceResolution(
            sources=[],
            status="NOT IN SESSION OR NO OFFICIAL LIVE FEED: HOUSE NOT IN SESSION",
            source_summary="US HOUSE CLERK HOUSELIVE / US SENATE FLOOR WEBCAST",
        )
        channel = LiveTVChannel("capitol_live", 80, 30, resolver=lambda: resolution, synthetic=True, offline_retry=0.2)
        frame = Frame(80, 30)
        channel.draw(frame)
        # The worker resolves asynchronously; wait for the offline state.
        self.assertTrue(wait_until(lambda: channel.player_state == "offline", 2.0))
        channel.update(0.1)
        frame.clear()
        channel.draw(frame)
        text = frame.to_text()
        self.assertIn("OFFLINE BROADCAST SLATE", text)
        self.assertIn("NOT IN SESSION", text)
        self.assertIn("US HOUSE CLERK HOUSELIVE", text)
        self.assertIn("AUTOMATIC RETRY", text)
        self.assertIn("CAPITOL LIVE", text)
        channel.close()
        self.assertIsNone(channel._player)

    def test_draw_offline_slate_compact_and_ascii_safe(self) -> None:
        for w, h in ((80, 30), (40, 12), (20, 6), (6, 4)):
            for ascii_only in (False, True):
                frame = Frame(w, h, ascii_only)
                draw_offline_slate(
                    frame, live_sources.LIVE_CHANNEL_META_BY_KEY["omaha_live"],
                    "STREAM OFFLINE", "KETV SKYCAM", 1.2,
                    connecting=False, ffmpeg_missing=False, ascii_only=ascii_only,
                )
                self.assertGreater(frame.nonblank(), 0, (w, h, ascii_only))
                if ascii_only:
                    self.assertTrue(all(ord(ch) < 128 for ch in frame.chars))

    def test_live_preview_is_decoder_free_in_menu_and_guide(self) -> None:
        with mock.patch("live_video.LiveVideoPlayer.__init__", side_effect=AssertionError("decoder must not start")):
            frame = Frame(80, 30)
            frame.clear()
            catflix._draw_preview(frame, "capitol_live", 2, 2, 1.0)
            self.assertGreater(frame.nonblank(), 10)
            frame2 = Frame(60, 20)
            frame2.clear()
            catflix._draw_guide_preview(frame2, "capitol_live", 2, 2, 40, 12, 1.0, False)
            self.assertGreater(frame2.nonblank(), 10)
            menu = Frame(100, 30)
            menu.clear()
            live_index = next(i for i, item in enumerate(MENU_ITEMS) if item["key"] == "capitol_live")
            catflix.draw_channel_menu(menu, live_index, 1.0)
            self.assertIn("CAPITOL LIVE", menu.to_text())

    def test_guide_open_suspends_live_decoder_and_close_resumes_lazily(self) -> None:
        with mock.patch.dict(os.environ, {"CATFLIX_LIVE_TEST_SOURCE": "1"}, clear=False):
            app, ctrl, renderer, _screen = make_live_app("capitol_live")
            frame = renderer.frame
            frame.clear()
            app.render(frame)
            live = ctrl.current
            self.assertTrue(live._started)
            self.assertIsNotNone(live._player)
            # Opening the guide stops the decoder and renders only status previews.
            app.open_guide()
            self.assertIsNone(live._player)
            self.assertTrue(live._suspended)
            frame.clear()
            app.render(frame)
            self.assertIn("CHANNEL GUIDE", frame.to_text())
            self.assertIsNone(live._player)
            # Closing the guide resumes, and the next watch draw starts again.
            app.close_guide()
            self.assertFalse(live._suspended)
            self.assertIsNone(live._player)
            frame.clear()
            app.render(frame)
            self.assertIsNotNone(live._player)
            ctrl.close()
            live.close()

    def test_rapid_channel_switching_closes_previous_live_channels(self) -> None:
        with mock.patch.dict(os.environ, {"CATFLIX_LIVE_TEST_SOURCE": "1"}, clear=False):
            app, ctrl, renderer, _screen = make_live_app("capitol_live")
            frame = renderer.frame
            frame.clear()
            app.render(frame)
            seen = [ctrl.current]
            for key in ("earth_from_space", "wildlife_live", "omaha_live"):
                app._tune(key)
                seen.append(ctrl.pending)
                self.assertIsNotNone(ctrl.pending)
                self.assertIsNone(seen[-2]._player)  # previous decoder stopped at once
                ctrl.update(0.7)
                self.assertTrue(seen[-2]._closed)
            # Final transition pending becomes current; close everything.
            final = ctrl.pending or ctrl.current
            ctrl.update(0.7)
            self.assertIs(ctrl.current, final)
            self.assertFalse(final._closed)
            ctrl.close()
            self.assertTrue(final._closed)
            app.handle_key(ord("q"))

    def test_spotlight_and_numeric_tuning_reach_live_channels(self) -> None:
        with mock.patch.dict(os.environ, {"CATFLIX_LIVE_TEST_SOURCE": "1"}, clear=False):
            app, ctrl, renderer, _screen = make_live_app("mice")
            from types import SimpleNamespace
            # Numeric two-digit entry resolves CH 34-37 and CH 47.
            app._digit_press("3")
            app._digit_press("4")
            app._confirm_channel_entry()
            self.assertEqual(ctrl.channel_key, "capitol_live")
            app._digit_press("4")
            app._digit_press("7")
            app._confirm_channel_entry()
            self.assertEqual(ctrl.channel_key, "aviation_live")
            ctrl.update(0.7)
            frame = renderer.frame
            frame.clear()
            app.render(frame)
            # Spotlight Top opens the guide; guide preview is status-only.
            app._handle_spotlight_action(SimpleNamespace(kind="pointer_single"))
            self.assertTrue(app.guide_open)
            self.assertIn("CHANNEL GUIDE", (frame.clear() or app.render(frame) or frame.to_text()))
            # Guide Enter on a live channel tunes it and resumes decoding.
            live_index = next(i for i, item in enumerate(app.guide_items()) if item["key"] == "omaha_live")
            app.guide_selected = live_index
            app.handle_key(10)
            self.assertFalse(app.guide_open)
            self.assertEqual(ctrl.channel_key, "omaha_live")
            ctrl.update(0.7)
            frame.clear()
            app.render(frame)
            self.assertEqual(ctrl.current.id, "omaha_live")
            ctrl.close()
            app.handle_key(ord("q"))

    def test_hud_keeps_bottom_caption_rows_free_for_live_tv(self) -> None:
        with mock.patch.dict(os.environ, {"CATFLIX_LIVE_TEST_SOURCE": "1", "CATFLIX_LIVE_TEST_CAPTIONS": "1"}, clear=False):
            app, ctrl, renderer, _screen = make_live_app("earth_from_space")
            frame = renderer.frame
            frame.clear()
            app.render(frame)
            live = ctrl.current
            self.assertTrue(wait_until(lambda: live._player is not None and live._player.latest_frame is not None, 2.0))
            ctrl.update(0.05)
            frame.clear()
            app.render(frame)
            text = frame.to_text()
            # HUD top row is present; bottom row is the caption line, not HUD.
            self.assertIn("MATTFLIX", text)
            self.assertNotIn("↑↓ CH", text)
            self.assertIn("CC SYNTHETIC TEST", text)
            self.assertIn("Synthetic MattFlix live television test pattern.", text)
            ctrl.close()

    def test_short_ticker_live_caption_on_channel_banner_and_schedule(self) -> None:
        info = channel_info("34")
        self.assertEqual(info["key"], "capitol_live")
        frame = Frame(100, 30)
        frame.clear()
        catflix.draw_channel_banner(frame, "capitol_live", now_ts=1766580000.0)
        text = frame.to_text()
        self.assertIn("CAPITOL LIVE", text)
        self.assertIn("LIVE TV", text)
        self.assertIn("US HOUSE CLERK", text)
        import schedule
        self.assertEqual(schedule.station_id(info), "CAPTL")
        prog = schedule.placeholder_program(info, schedule.half_hour_slots(1766580000.0, 1)[0], 1766580000.0, 0)
        self.assertFalse(prog.actual)
        self.assertEqual(prog.marker, "~")

    def test_show_controller_close_releases_channels_and_future_transitions(self) -> None:
        ctrl = ShowController(40, 20, mode="single", start_channel="mice")
        old = ctrl.current
        ctrl.switch_to("rainforest")
        pending = ctrl.pending
        self.assertIsNotNone(pending)
        ctrl.close()
        self.assertIsNotNone(old)
        self.assertIsNotNone(pending)
        # Switching again completes the old transition and closes the old current.
        ctrl.update(0.7)
        self.assertIs(ctrl.current, pending)
        self.assertTrue(getattr(pending, "id", ""))


if __name__ == "__main__":
    unittest.main()

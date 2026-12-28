"""Tests for CH 47 Aviation Live: registry, config, decoder, attribution and offline behavior."""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import aviation
import catflix
import live_sources
from channels import (
    AVIATION_CHANNELS,
    AVIATION_KEYS,
    MENU_ITEMS,
    SHUFFLE_KEYS,
    TUNABLE_KEYS,
    create_channel,
    guide_items,
    manual_channel_keys,
    normalize_channel,
)
from channels.aviation import AviationChannel
from engine import Frame, HeadlessRenderer
from live_video import SourceResolution
from tests.test_cli import FakeScreen


def wait_until(predicate, timeout: float = 3.0, interval: float = 0.01):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = predicate()
        if result:
            return result
        time.sleep(interval)
    return predicate()


def _jpeg(width: int, height: int, color: tuple[int, int, int] = (240, 120, 40)) -> bytes:
    from PIL import Image
    image = Image.new("RGB", (width, height), color)
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG")
    return buffer.getvalue()


class AviationRegistryTests(unittest.TestCase):
    def setUp(self) -> None:
        with aviation._FEED_ERRORS_LOCK:
            aviation._FEED_ERRORS.clear()

    def test_ch47_registry_alias_guide_schedule_and_shuffle_exclusion(self) -> None:
        self.assertEqual(AVIATION_KEYS, ["aviation_live"])
        self.assertEqual([item["number"] for item in AVIATION_CHANNELS], ["47"])
        self.assertEqual(normalize_channel("47"), "aviation_live")
        self.assertEqual(normalize_channel("aviation"), "aviation_live")
        self.assertEqual(normalize_channel("airport camera"), "aviation_live")
        self.assertIn("aviation_live", TUNABLE_KEYS)
        self.assertIn("aviation_live", [item["key"] for item in MENU_ITEMS])
        keys = [item["key"] for item in guide_items(False)]
        self.assertEqual(keys.index("aviation_live"), keys.index("cinema_shorts") + 1)
        self.assertEqual(keys[keys.index("aviation_live") + 1], "cinema_action_live")
        self.assertNotIn("aviation_live", SHUFFLE_KEYS)
        keys = manual_channel_keys()
        self.assertEqual(keys[keys.index("aviation_live")], "aviation_live")
        self.assertEqual(keys[keys.index("aviation_live") - 1], "cinema_shorts")
        self.assertEqual(keys[keys.index("aviation_live") + 1], "cinema_action_live")
        self.assertEqual(keys[keys.index("cinema_animation") + 1], "dailybrief")
        channel = create_channel("47", 80, 30)
        self.assertIsInstance(channel, AviationChannel)
        self.assertEqual(channel.id, "aviation_live")
        self.assertEqual(channel.number, 47)
        channel.close()

        import schedule
        self.assertEqual(schedule.station_id({"key": "aviation_live"}), "AVIA")
        prog = schedule.placeholder_program(
            {"key": "aviation_live", "name": "Aviation Live", "number": "47"},
            schedule.half_hour_slots(1766580000.0, 1)[0], 1766580000.0, 0,
        )
        self.assertFalse(prog.actual)
        self.assertEqual(prog.marker, "~")

    def test_ch47_previews_are_decoder_free(self) -> None:
        with mock.patch("live_video.LiveVideoPlayer.__init__", side_effect=AssertionError("decoder must not start")):
            frame = Frame(80, 30)
            catflix._draw_preview(frame, "aviation_live", 2, 2, 1.0)
            self.assertGreater(frame.nonblank(), 10)
            frame2 = Frame(60, 20)
            catflix._draw_guide_preview(frame2, "aviation_live", 2, 2, 40, 12, 1.0, False)
            self.assertGreater(frame2.nonblank(), 10)
        self.assertIn("CH 47", catflix.list_channels_text())

    def test_ch47_guide_and_spotlight_navigation_in_synthetic_mode(self) -> None:
        with mock.patch.dict(os.environ, {"CATFLIX_LIVE_TEST_SOURCE": "1"}, clear=False):
            screen = FakeScreen(80, 30)
            renderer = HeadlessRenderer(80, 30)
            app = catflix.MattFlixApp(
                renderer, screen, cat_mode=False, mode="single", start_channel="mice",
                duration_seconds=None, fps=12, seed=2,
            )
            app._digit_press("4")
            app._digit_press("7")
            app._confirm_channel_entry()
            self.assertEqual(app.controller.channel_key, "aviation_live")
            app.controller.update(0.7)
            frame = renderer.frame
            frame.clear()
            app.render(frame)
            self.assertEqual(app.controller.current.id, "aviation_live")
            self.assertTrue(wait_until(lambda: app.controller.current._player is not None and app.controller.current._player.latest_frame is not None, 2.0))
            app.controller.update(0.05)
            frame.clear()
            app.render(frame)
            text = frame.to_text()
            self.assertIn("SILENT CAMERA", text)
            self.assertNotIn("CAPTIONS UNAVAILABLE", text)
            app.controller.close()
            app.controller.current.close()


class AviationConfigAndResolverTests(unittest.TestCase):
    def setUp(self) -> None:
        with aviation._FEED_ERRORS_LOCK:
            aviation._FEED_ERRORS.clear()
        aviation._CONFIG_CACHE.update({"key": None, "feeds": None})

    def test_configurable_feed_env_and_file_validation(self) -> None:
        with mock.patch.dict(os.environ, {"CATFLIX_AVIATION_FEED_URL": "ftp://example.org/cam.jpg"}, clear=False):
            feeds, error = aviation.load_feeds()
            self.assertEqual(feeds, [])
            self.assertIn("INVALID AVIATION FEED URL", error)

        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "feeds.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump({"feeds": [
                    {"url": "https://example.org/cam-a.jpg", "label": "Example A", "attribution": "Example attribution A"},
                    {"url": "https://example.org/cam-b.jpg", "label": "Example B", "enabled": False},
                ]}, handle)
            env = {
                "CATFLIX_AVIATION_FEED_URL": "",
                "CATFLIX_AVIATION_FEEDS_FILE": path,
            }
            with mock.patch.dict(os.environ, env, clear=False):
                feeds, error = aviation.load_feeds()
                self.assertEqual(error, "")
                self.assertEqual(len(feeds), 1)
                self.assertEqual(feeds[0]["label"], "Example A")
                self.assertEqual(aviation.attribution_for_url("https://example.org/cam-a.jpg"), "Example attribution A")
                resolution = live_sources.resolve_channel_sources("aviation_live")
                self.assertEqual(len(resolution.sources), 1)
                self.assertEqual(resolution.sources[0].url, "https://example.org/cam-a.jpg")
                self.assertEqual(resolution.sources[0].label, "EXAMPLE A")

    def test_resolver_rejects_stale_metadata_and_recent_fetch_failure(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "feeds.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump({"feeds": [{**aviation.DEFAULT_FEED, "max_age_seconds": 60}]}, handle)
            env = {"CATFLIX_AVIATION_FEED_URL": "", "CATFLIX_AVIATION_FEEDS_FILE": path}
            with mock.patch.dict(os.environ, env, clear=False):
                with mock.patch("aviation._metadata_captured_at", return_value=time.time() - 600):
                    resolution = live_sources.resolve_channel_sources("aviation_live")
                self.assertEqual(resolution.sources, [])
                self.assertIn("STALE", resolution.status)

                with mock.patch("aviation._metadata_captured_at", return_value=time.time()):
                    ok = live_sources.resolve_channel_sources("aviation_live")
                self.assertEqual(len(ok.sources), 1)
                aviation.record_feed_error(aviation.DEFAULT_FEED["url"], "HTTP 503")
                failed = live_sources.resolve_channel_sources("aviation_live")
                self.assertEqual(failed.sources, [])
                self.assertIn("AVIATION CAMERA OFFLINE", failed.status)
                self.assertIn("HTTP 503", failed.status)

    def test_offline_slate_on_unavailable_feed(self) -> None:
        resolution = SourceResolution(
            sources=[], status="AVIATION CAMERA OFFLINE: TEST UNAVAILABLE",
            source_summary="AVIATIONWX.ORG PUBLIC AIRPORT CAMERA / SCAPPOOSE (KSPB)",
        )
        channel = AviationChannel(
            "aviation_live", 80, 30, resolver=lambda: resolution,
            offline_retry=0.2, synthetic=True,
        )
        frame = Frame(80, 30)
        channel.draw(frame)
        self.assertTrue(wait_until(lambda: channel.player_state == "offline", 2.0))
        channel.update(0.1)
        frame.clear()
        channel.draw(frame)
        text = frame.to_text()
        self.assertIn("OFFLINE BROADCAST SLATE", text)
        self.assertIn("AVIATION CAMERA OFFLINE", text)
        self.assertIn("AVIATIONWX.ORG", text)
        self.assertIn("AUTOMATIC RETRY", text)
        channel.close()


class CameraImageDecoderTests(unittest.TestCase):
    def setUp(self) -> None:
        with aviation._FEED_ERRORS_LOCK:
            aviation._FEED_ERRORS.clear()

    def test_fetch_fit_preserves_aspect_ratio_with_black_letterbox(self) -> None:
        if not aviation.pil_available():
            self.skipTest("Pillow is not installed")
        raw = _jpeg(200, 100, (240, 120, 40))
        decoder = aviation.CameraImageDecoder(
            "https://example.org/cam.jpg", 80, 52, refresh_seconds=0.05,
            allow_short_refresh=True,
        )
        with mock.patch.object(decoder, "_fetch", return_value=raw):
            decoder.start()
            self.assertTrue(wait_until(lambda: decoder.ever_produced, 2.0))
            frame = decoder.take_latest()
            self.assertIsNotNone(frame)
            assert frame is not None
            self.assertEqual((frame.width, frame.height), (80, 52))
            self.assertEqual(len(frame.rgb), 80 * 52 * 3)
            # A 2:1 image fits 80x40 inside 80x52: top/bottom bars stay true black.
            top = frame.rgb[: 80 * 5 * 3]
            bottom = frame.rgb[(52 - 5) * 80 * 3:]
            centre = frame.rgb[(26 * 80 + 40) * 3:(26 * 80 + 40 + 1) * 3]
            self.assertEqual(max(top), 0)
            self.assertEqual(max(bottom), 0)
            self.assertGreater(max(centre), 100)
            self.assertIsNone(decoder.take_latest())
            self.assertFalse(decoder.ended)
        decoder.stop()
        self.assertTrue(decoder.ended)

    def test_fetch_failure_ends_decoder_and_marks_feed_offline(self) -> None:
        decoder = aviation.CameraImageDecoder("https://example.org/broken.jpg", 80, 48, allow_short_refresh=True)
        with mock.patch.object(decoder, "_fetch", side_effect=OSError("network down")):
            decoder.start()
            self.assertTrue(wait_until(lambda: decoder.ended, 2.0))
        self.assertFalse(decoder.ever_produced)
        self.assertIn("network down", decoder.error)
        with mock.patch.dict(os.environ, {"CATFLIX_AVIATION_FEED_URL": "https://example.org/broken.jpg"}, clear=False):
            resolution = live_sources.resolve_channel_sources("aviation_live")
        self.assertEqual(resolution.sources, [])
        self.assertIn("AVIATION CAMERA OFFLINE", resolution.status)


if __name__ == "__main__":
    unittest.main()

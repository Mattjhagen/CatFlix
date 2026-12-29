"""Guide preview debounce, scheduled safety and decoder lifecycle tests."""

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
import schedule
from app_settings import AppSettings, cycle_setting, format_setting
from engine import HeadlessRenderer
from tests.test_cli import FakeScreen


def make_app(**kwargs):
    return catflix.MattFlixApp(
        HeadlessRenderer(80, 30), FakeScreen(80, 30),
        cat_mode=False, mode="single", start_channel="mice",
        duration_seconds=None, fps=12, **kwargs,
    )


class FakePreviewChannel:
    def __init__(self, key: str, width: int, height: int) -> None:
        self.key = key
        self.width = width
        self.height = height
        self.updates = 0
        self.closed = False

    def update(self, dt: float) -> None:
        self.updates += 1

    def draw(self, frame) -> None:
        frame.text_center(frame.h // 2, self.key, 1)

    def close(self) -> None:
        self.closed = True


class GuidePreviewLifecycleTests(unittest.TestCase):
    def test_preview_modes_default_muted_and_cycle_persistable_values(self) -> None:
        settings = AppSettings()
        self.assertEqual(settings.guide_preview_mode, "live_muted")
        self.assertEqual(format_setting(settings, "guide_preview_mode"), "LIVE PREVIEW (MUTED)")
        cycle_setting(settings, "guide_preview_mode")
        self.assertEqual(settings.guide_preview_mode, "live_audio")
        self.assertEqual(format_setting(settings, "guide_preview_mode"), "LIVE PREVIEW WITH AUDIO")
        cycle_setting(settings, "guide_preview_mode")
        self.assertEqual(settings.guide_preview_mode, "off")
        self.assertEqual(AppSettings.from_dict(settings.to_dict()).guide_preview_mode, "off")

    def test_waits_800ms_and_owns_only_one_selected_channel(self) -> None:
        app = make_app()
        app.app_settings = AppSettings()
        app.open_guide()
        created = []

        def factory(key, width, height, **_kwargs):
            channel = FakePreviewChannel(key, width, height)
            created.append(channel)
            return channel

        try:
            with mock.patch.object(catflix, "create_channel", side_effect=factory):
                app._tick_guide_preview(0.0)  # begin the dwell timer
                app._tick_guide_preview(0.25)
                app._tick_guide_preview(0.25)
                self.assertEqual(created, [])
                app._tick_guide_preview(0.25)
                self.assertEqual(created, [])
                app._tick_guide_preview(0.25)
                self.assertEqual(len(created), 1)
                self.assertEqual(created[0].key, "mice")
                self.assertGreater(created[0].updates, 0)

                app.guide_selected = 2
                app._tick_guide_preview(0.0)
                self.assertTrue(created[0].closed)
                self.assertEqual(len(created), 1)
                for _ in range(4):
                    app._tick_guide_preview(0.25)
                self.assertEqual(len(created), 2)
                self.assertEqual(created[1].key, "aquarium")

                app.app_settings.guide_preview_mode = "off"
                app._tick_guide_preview(0.01)
                self.assertTrue(created[1].closed)
                self.assertEqual(app.guide_preview_state, "off")
        finally:
            app.close_guide()
            app.controller.close()

    def test_future_scheduled_program_is_not_started_early(self) -> None:
        class FutureProvider(schedule.ScheduleProvider):
            def __init__(self, actual: bool) -> None:
                self.actual = actual

            def programs_for(self, items, slot_starts, now_ts):
                start = float(slot_starts[0]) + 1800.0
                return {"cinema": [schedule.Program(
                    channel_key="cinema", title="Future Feature", description="Scheduled feature.",
                    duration_minutes=90, actual=self.actual, source="test", start_ts=start,
                    end_ts=start + 5400.0,
                ) for _slot in slot_starts]}

        for actual in (True, False):
            with self.subTest(actual=actual):
                app = make_app(schedule_provider=FutureProvider(actual))
                app.app_settings = AppSettings()
                app.open_guide()
                items = app.guide_items()
                app.guide_selected = next(i for i, item in enumerate(items) if item["key"] == "cinema")
                created = []
                try:
                    with mock.patch.object(catflix, "create_channel", side_effect=lambda *a, **_k: created.append(a) or FakePreviewChannel("cinema", a[1], a[2])):
                        app._tick_guide_preview(0.0)
                        for _ in range(4):
                            app._tick_guide_preview(0.25)
                        self.assertEqual(created, [])
                        self.assertEqual(app.guide_preview_state, "up_next")
                        self.assertEqual(app.guide_preview_title, "Future Feature")
                finally:
                    app.close_guide()
                    app.controller.close()

    def test_synthetic_live_preview_decodes_one_real_channel_frame_then_stops(self) -> None:
        app = make_app()
        app.app_settings = AppSettings()
        app.open_guide()
        items = app.guide_items()
        app.guide_selected = next(i for i, item in enumerate(items) if item["key"] == "capitol_live")
        try:
            with mock.patch.dict(os.environ, {"CATFLIX_LIVE_TEST_SOURCE": "1"}):
                app._tick_guide_preview(0.0)
                for _ in range(4):
                    app._tick_guide_preview(0.25)
                frame = app.renderer.frame
                deadline = time.monotonic() + 2.0
                while time.monotonic() < deadline:
                    frame.clear()
                    app.render(frame)
                    channel = app.guide_preview_channel
                    if channel is not None and getattr(channel, "_latest", None) is not None:
                        break
                    time.sleep(0.05)
                self.assertEqual(app.guide_preview_state, "preview")
                self.assertIsNotNone(channel)
                self.assertIsNotNone(getattr(channel, "_latest", None))
                self.assertEqual(getattr(channel._player, "state", ""), "live")
                player = channel._player
                app.close_guide()
                self.assertEqual(player.state, "closed")
        finally:
            app.close_guide()
            app.controller.close()


if __name__ == "__main__":
    unittest.main()

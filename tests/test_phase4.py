"""Phase 4 validation: utility channels, guide previews, numeric tuning and offline use."""

from __future__ import annotations

import curses
import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import catflix
from channels import create_channel, guide_items
from engine import Frame, HeadlessRenderer
from tests.test_briefing import appointment, weather
from tests.test_cli import FakeScreen

NOW = datetime(2027, 1, 5, 14, 0, tzinfo=timezone.utc)


def sample_doc():
    return {
        "date": "Tuesday, January 5, 2027",
        "generated_at": "2027-01-05T07:48:00-06:00",
        "tasks": [
            {"id": "t1", "title": "First fictional task", "detail": "Sample detail", "due": "9 AM",
             "priority": "high", "done": False},
            {"id": "t2", "title": "Second fictional task", "done": True},
        ],
        "tomorrow": [{"title": "Tomorrow thing"}],
        "news": [
            {"id": "n1", "headline": "Fictional sample headline", "detail": "Factual sample",
             "source": "Example Wire", "priority": "high", "ts": "2027-01-05T07:00:00-06:00",
             "url": "https://example.invalid/news/1",
             "published_at": "2027-01-05T07:00:00-06:00", "expires": "2027-01-06"},
        ],
        "appointments": [appointment()],
    }


class Phase4Fixture(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.tasks_path = Path(self.tmp.name) / "tasks.json"
        self.weather_path = Path(self.tmp.name) / "weather.json"
        self.tasks_path.write_text(json.dumps(sample_doc()), encoding="utf-8")
        self.weather_path.write_text(json.dumps(weather()), encoding="utf-8")
        self.env = {
            "CATFLIX_TASKS_FILE": str(self.tasks_path),
            "CATFLIX_TASKS_NO_GIT": "1",
            "CATFLIX_WEATHER_FILE": str(self.weather_path),
            "CATFLIX_INSIGHTS_DIR": str(Path(self.tmp.name) / "no-insights"),
            "CATFLIX_INSIGHTS_DISABLED": "0",
        }
        patcher = mock.patch.dict(os.environ, self.env, clear=False)
        patcher.start()
        self.addCleanup(patcher.stop)
        for key in ("CATFLIX_PRIVACY", "CATFLIX_REMINDER_BELL", "CATFLIX_NEWS_OFFLINE"):
            os.environ.pop(key, None)

    def make_app(self, w=80, h=30):
        screen = FakeScreen(w, h)
        renderer = HeadlessRenderer(w, h)
        app = catflix.MattFlixApp(
            renderer, screen, cat_mode=False, mode="single", start_channel="mice",
            duration_seconds=None, fps=12, seed=2,
        )
        return app, app.controller, renderer


class GuidePreviewValidationTests(Phase4Fixture):
    def test_every_channel_preview_nonblank_at_physical_and_ssh_sizes(self) -> None:
        keys = [item["key"] for item in guide_items(True)] + ["shuffle"]
        for w, h in ((80, 30), (120, 40)):
            for ascii_only in (False, True):
                for key in keys:
                    with self.subTest(size=(w, h), ascii=ascii_only, key=key):
                        frame = Frame(w, h, ascii_only)
                        catflix._draw_guide_preview(
                            frame, key, 2, 2, min(40, w - 4), min(14, h - 4), 1.25,
                            ascii_only, vulnwatch_status="ONLINE", news_snapshot={},
                        )
                        self.assertGreater(frame.nonblank(), 0)
                        if ascii_only:
                            self.assertTrue(all(ord(ch) < 128 for ch in frame.chars))

    def test_utility_guide_previews_and_selected_rows(self) -> None:
        for key, needle in (
            ("dailybrief", "CH 97 DAILY BRIEFING"),
            ("tasks", "[x] DONE"),
            ("customerinfo", "CH 99 CUSTOMER INFO"),
        ):
            frame = Frame(80, 30)
            catflix._draw_guide_preview(frame, key, 2, 2, 34, 12, 1.0, False)
            self.assertGreater(frame.nonblank(), 0)
        items = guide_items(False)
        for key, word in (("dailybrief", "BRIEFING"), ("tasks", "DASHBOARD"), ("customerinfo", "INFORMATION")):
            idx = [i["key"] for i in items].index(key)
            for w, h in ((80, 30), (120, 40)):
                frame = Frame(w, h)
                catflix.draw_guide(frame, idx, "mice", 1.0, profile_label="ECO 12FPS", now=1766580000.0)
                text = frame.to_text()
                self.assertIn(word, text)
                self.assertIn("ECO 12FPS", text)


class NumericAndOfflineValidationTests(Phase4Fixture):
    def test_numeric_selection_97_98_99_and_guide_shortcut(self) -> None:
        app, ctrl, _renderer = self.make_app()
        for digits, key in ((("9", "7"), "dailybrief"), (("9", "8"), "tasks"), (("9", "9"), "customerinfo")):
            for digit in digits:
                app.handle_key(ord(digit))
            app.handle_key(10)
            ctrl.update(0.7)
            self.assertEqual(ctrl.channel_key, key)
        app.open_guide()
        app.handle_key(ord("9"))
        app.handle_key(ord("8"))
        app.handle_key(10)
        self.assertEqual(app.guide_items()[app.guide_selected]["key"], "tasks")

    def test_utility_channels_render_offline_without_network(self) -> None:
        os.environ["CATFLIX_NEWS_OFFLINE"] = "1"
        with mock.patch("socket.socket", side_effect=AssertionError("network used during offline playback")):
            for key in ("dailybrief", "tasks", "customerinfo"):
                for w, h in ((80, 30), (120, 40)):
                    ch = create_channel(key, w, h, ascii_only=True)
                    if hasattr(ch, "now_override"):
                        ch.now_override = NOW
                        ch._reload()
                    for t in (1.0, 14.0, 27.0):
                        ch.time = t
                        frame = Frame(w, h, ascii_only=True)
                        ch.draw(frame)
                        self.assertGreater(frame.nonblank(), 0, (key, w, h, t))
                        self.assertTrue(all(ord(c) < 128 for c in frame.chars))

    def test_missing_and_malformed_private_data_render_safely(self) -> None:
        self.tasks_path.write_text("{not json", encoding="utf-8")
        self.weather_path.write_text("{broken", encoding="utf-8")
        insights_dir = Path(self.tmp.name) / "bad-insights"
        (insights_dir / "editorial").mkdir(parents=True)
        (insights_dir / "sources").mkdir(parents=True)
        (insights_dir / "editorial" / "preferences.json").write_text('{"schema_version": 1}', encoding="utf-8")
        (insights_dir / "sources" / "chatgpt.json").write_text("junk", encoding="utf-8")
        (insights_dir / "sources" / "muse.json").write_text("{}", encoding="utf-8")
        with mock.patch.dict(os.environ, {"CATFLIX_INSIGHTS_DIR": str(insights_dir)}, clear=False):
            ch97 = create_channel("dailybrief", 80, 30, ascii_only=True)
            ch97.now_override = NOW
            ch97._reload()
            ch97.time = 25.0
            frame = Frame(80, 30, ascii_only=True)
            ch97.draw(frame)
            text = frame.to_text()
            self.assertIn("WEATHER UNAVAILABLE", text)
            ch97.time = 37.0
            frame = Frame(80, 30, ascii_only=True)
            ch97.draw(frame)
            self.assertIn("NO FRESH HEADLINES", frame.to_text())
            self.assertFalse(ch97.insights.enabled)
            ch98 = create_channel("tasks", 80, 30, ascii_only=True)
            ch98.now_override = NOW
            ch98._reload()
            ch98.time = 1.0
            frame2 = Frame(80, 30, ascii_only=True)
            ch98.draw(frame2)
            text2 = frame2.to_text()
            self.assertIn("OH NO - THE TASK LIST NEEDS A FIX", text2)
            self.assertIn("WEATHER UNAVAILABLE", text2)
            self.assertFalse(ch98.insights.enabled)
            self.tasks_path.unlink()
            ch98._reload()
            frame3 = Frame(80, 30, ascii_only=True)
            ch98.draw(frame3)
            self.assertIn("NO TASK LIST YET", frame3.to_text())

    def test_eco_profile_and_headless_frame_size_stability(self) -> None:
        app, ctrl, renderer = self.make_app()
        self.assertEqual((app.profile, app.fps), ("eco", 12))
        for key in ("dailybrief", "tasks", "customerinfo"):
            app._tune(key)
            ctrl.update(0.7)
            for _ in range(6):
                ctrl.update(1 / 12)
                renderer.frame.clear()
                app.render(renderer.frame)
                self.assertEqual(len(renderer.frame.chars), 80 * 30)
                self.assertGreater(renderer.frame.nonblank(), 0)


if __name__ == "__main__":
    unittest.main()

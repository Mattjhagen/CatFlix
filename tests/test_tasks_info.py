"""Tests for CH 98 Daily Tasks and CH 99 Customer Information."""

from __future__ import annotations

import curses
import json
import os
import random
import tempfile
import unittest
from unittest import mock

import catflix
from channels import (
    ALL_KEYS,
    SCRIPTED_KEYS,
    UTILITY_KEYS,
    channel_info,
    create_channel,
    guide_items,
    normalize_channel,
)
import channels.info as legacy_info
from channels.info import SEGMENTS, TOTAL_DURATION, segment_at
from channels.tasks import (
    active_news,
    apply_state,
    load_state,
    load_tasks,
    resolve_tasks_path,
    save_state,
    state_path_for,
)
from engine import Frame, HeadlessRenderer, ShowController
from spotlight import SpotlightAction
from tests.test_cli import FakeScreen

SAMPLE = {
    "date": "Thursday, December 25, 2026",
    "generated_at": "2026-12-25T07:00:00-06:00",
    "tasks": [
        {"id": "a", "title": "First task", "detail": "with detail", "due": "9 AM",
         "priority": "high", "done": False},
        {"id": "b", "title": "Second task", "done": True},
        {"id": "c", "title": "Third task", "done": False},
    ],
    "tomorrow": [{"title": "Tomorrow thing"}],
}


class TasksEnvMixin:
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.tasks_path = os.path.join(self.tmp.name, "tasks.json")
        env = {"CATFLIX_TASKS_FILE": self.tasks_path, "CATFLIX_TASKS_NO_GIT": "1"}
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)

    def write_tasks(self, data=SAMPLE) -> None:
        with open(self.tasks_path, "w", encoding="utf-8") as fh:
            json.dump(data, fh)


class RegistryTests(unittest.TestCase):
    def test_utility_channels_registered_but_never_shuffled(self) -> None:
        self.assertEqual(UTILITY_KEYS, ["dailybrief", "tasks", "customerinfo"])
        self.assertNotIn("dailybrief", SCRIPTED_KEYS)
        self.assertNotIn("tasks", SCRIPTED_KEYS)
        self.assertNotIn("customerinfo", SCRIPTED_KEYS)
        self.assertIn("dailybrief", ALL_KEYS)
        self.assertEqual(channel_info("dailybrief")["number"], "97")
        self.assertEqual(channel_info("tasks")["number"], "98")
        self.assertEqual(channel_info("customerinfo")["number"], "99")
        guide_keys = [item["key"] for item in guide_items(False)]
        self.assertEqual(guide_keys[-3:], ["dailybrief", "tasks", "customerinfo"])
        for seed in range(10):
            ctrl = ShowController(80, 30, rng=random.Random(seed), mode="shuffle")
            for _ in range(40):
                self.assertIn(ctrl._next_shuffle_key(), SCRIPTED_KEYS)

    def test_aliases_and_cli(self) -> None:
        self.assertEqual(normalize_channel("97"), "dailybrief")
        self.assertEqual(normalize_channel("briefing"), "dailybrief")
        self.assertEqual(normalize_channel("98"), "tasks")
        self.assertEqual(normalize_channel("99"), "customerinfo")
        self.assertEqual(normalize_channel("tasks"), "tasks")
        self.assertEqual(normalize_channel("customer-info"), "customerinfo")
        self.assertEqual(normalize_channel("info"), "customerinfo")
        self.assertEqual(catflix.parse_args(["--channel", "97"]).channel_key, "dailybrief")
        self.assertEqual(catflix.parse_args(["--channel", "98"]).channel_key, "tasks")
        self.assertEqual(catflix.parse_args(["--channel", "info"]).channel_key, "customerinfo")
        text = catflix.list_channels_text()
        self.assertIn("Daily Briefing", text)
        self.assertIn("Interactive Daily Dashboard", text)
        self.assertIn("Customer Information", text)

    def test_switch_to_utility_and_back(self) -> None:
        ctrl = ShowController(80, 30, rng=random.Random(1), mode="single", start_channel="tasks")
        self.assertEqual(ctrl.channel_key, "tasks")
        self.assertTrue(ctrl.switch_to("99"))
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "customerinfo")
        self.assertTrue(ctrl.switch_to("mice"))
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "mice")


class DigitTests(unittest.TestCase):
    def make_app(self):
        renderer = HeadlessRenderer(80, 30)

        class Screen:
            w, h = 80, 30

            def getmaxyx(self):
                return (self.h, self.w)

            def timeout(self, _ms):
                pass

            def keypad(self, _on):
                pass

        app = catflix.MattFlixApp(
            renderer, Screen(), cat_mode=False, mode="single",
            start_channel="mice", duration_seconds=None, fps=30, seed=2,
        )
        return app, app.controller

    def test_two_digit_98_99_and_9_timeout(self) -> None:
        with mock.patch.dict(os.environ, {"CATFLIX_TASKS_NO_GIT": "1",
                                          "CATFLIX_TASKS_FILE": "/nonexistent/tasks.json"}):
            app, ctrl = self.make_app()
            app.handle_key(ord("9"))
            self.assertEqual(app._digit_buffer, "9")
            app.handle_key(ord("8"))
            app.handle_key(10)
            ctrl.update(0.7)
            self.assertEqual(ctrl.channel_key, "tasks")
            app.handle_key(ord("9"))
            app.handle_key(ord("9"))
            app.handle_key(10)
            ctrl.update(0.7)
            self.assertEqual(ctrl.channel_key, "customerinfo")
            app.handle_key(ord("9"))
            app.handle_key(ord("7"))
            app.handle_key(10)
            ctrl.update(0.7)
            self.assertEqual(ctrl.channel_key, "dailybrief")
            # 9 alone resolves to CH 09 Cat City after the timeout.
            app.handle_key(ord("9"))
            self.assertIsNone(app.resolve_pending_digit())
            self.assertEqual(app.resolve_pending_digit(force=True), "9")
            ctrl.update(0.7)
            self.assertEqual(ctrl.channel_key, "city")
            # Guide digit jump to 98 highlights Daily Tasks.
            app.handle_key(curses.KEY_RIGHT)
            app.handle_key(ord("9"))
            app.handle_key(ord("8"))
            app.handle_key(10)
            self.assertTrue(app.guide_open)
            self.assertEqual(app.guide_items()[app.guide_selected]["key"], "tasks")


class TaskDataTests(TasksEnvMixin, unittest.TestCase):
    def test_load_valid_missing_malformed_empty(self) -> None:
        self.assertEqual(load_tasks(self.tasks_path)["status"], "missing")
        self.write_tasks()
        data = load_tasks(self.tasks_path)
        self.assertEqual(data["status"], "ok")
        self.assertEqual([t["id"] for t in data["tasks"]], ["a", "b", "c"])
        self.assertEqual(data["tomorrow"], ["Tomorrow thing"])
        with open(self.tasks_path, "w", encoding="utf-8") as fh:
            fh.write("{not json")
        self.assertEqual(load_tasks(self.tasks_path)["status"], "malformed")
        self.write_tasks({"tasks": []})
        self.assertEqual(load_tasks(self.tasks_path)["status"], "empty")

    def test_resolve_path_precedence(self) -> None:
        env = {"CATFLIX_TASKS_FILE": "/tmp/x/tasks.json"}
        self.assertEqual(resolve_tasks_path(env), "/tmp/x/tasks.json")
        env = {"CATFLIX_TASKS_REPO": self.tmp.name}
        self.assertEqual(resolve_tasks_path(env), os.path.join(self.tmp.name, "tasks.json"))

    def test_state_round_trip_and_apply(self) -> None:
        state_path = state_path_for(self.tasks_path)
        state = {"checked": {"a": "2026-12-25T12:00:00+00:00"},
                 "unchecked": {"b": "2026-12-25T12:01:00+00:00"}}
        self.assertTrue(save_state(state_path, state))
        self.assertEqual(load_state(state_path), state)
        tasks = [dict(t) for t in SAMPLE["tasks"]]
        for t in tasks:
            t.setdefault("detail", "")
        apply_state(tasks, state)
        self.assertTrue(tasks[0]["done"])   # checked wins over file
        self.assertFalse(tasks[1]["done"])  # unchecked wins over file


class TasksChannelTests(TasksEnvMixin, unittest.TestCase):
    def test_toggle_writes_state(self) -> None:
        self.write_tasks()
        ch = create_channel("tasks", 80, 30)
        self.assertEqual(ch.done_count(), 1)
        self.assertTrue(ch.handle_key(curses.KEY_DOWN))
        self.assertEqual(ch.selected, 1)
        self.assertTrue(ch.handle_key(ord("k")))
        self.assertEqual(ch.selected, 0)
        self.assertTrue(ch.handle_key(10))  # Enter checks off "a"
        self.assertEqual(ch.done_count(), 2)
        state = load_state(state_path_for(self.tasks_path))
        self.assertIn("a", state["checked"])
        self.assertTrue(ch.handle_key(ord(" ")))  # Space unchecks
        self.assertEqual(ch.done_count(), 1)
        state = load_state(state_path_for(self.tasks_path))
        self.assertIn("a", state["unchecked"])
        self.assertNotIn("a", state["checked"])

    def test_spotlight_middle_bottom_navigate_task_highlight(self) -> None:
        self.write_tasks()
        screen = FakeScreen(80, 30)
        renderer = HeadlessRenderer(80, 30)
        app = catflix.MattFlixApp(
            renderer, screen, cat_mode=False, mode="single", start_channel="tasks",
            duration_seconds=None, fps=30, seed=2,
        )
        channel = app.controller.current
        self.assertEqual(app.controller.channel_key, "tasks")
        self.assertEqual(channel.selected, 0)
        # Middle (back) moves the highlight up and wraps.
        app._handle_spotlight_action(SpotlightAction("back", 0))
        self.assertEqual(channel.selected, 2)
        self.assertEqual(app.controller.channel_key, "tasks")
        # Bottom (next) moves the highlight down and wraps.
        app._handle_spotlight_action(SpotlightAction("next", 0))
        self.assertEqual(channel.selected, 0)
        app._handle_spotlight_action(SpotlightAction("next", 0))
        self.assertEqual(channel.selected, 1)
        self.assertEqual(app.controller.channel_key, "tasks")
        # Top single click keeps its existing playback behavior (open guide).
        app._handle_spotlight_action(SpotlightAction("pointer_single", 0))
        self.assertTrue(app.guide_open)

    def test_render_80x30_and_ascii_and_missing(self) -> None:
        self.write_tasks()
        for ascii_only in (False, True):
            ch = create_channel("tasks", 80, 30, ascii_only=ascii_only)
            ch.time = 1.0
            frame = Frame(80, 30, ascii_only=ascii_only)
            ch.draw(frame)
            text = frame.to_text()
            self.assertIn("DAILY DASHBOARD", text)
            self.assertIn("First task", text)
            self.assertIn("MR. WHISKERS", text)
            if ascii_only:
                self.assertTrue(all(ord(c) < 128 for c in text))
        os.unlink(self.tasks_path)
        ch = create_channel("tasks", 80, 30)
        frame = Frame(80, 30)
        ch.draw(frame)
        self.assertIn("NO TASK LIST YET", frame.to_text())


class InfoChannelTests(TasksEnvMixin, unittest.TestCase):
    def test_segment_rotation(self) -> None:
        self.assertGreaterEqual(TOTAL_DURATION, 240.0)
        self.assertLessEqual(TOTAL_DURATION, 360.0)
        seg, into = segment_at(0.0)
        self.assertEqual(seg["id"], "welcome")
        self.assertEqual(into, 0.0)
        seg2, _ = segment_at(TOTAL_DURATION + 1.0)
        self.assertEqual(seg2["id"], "welcome")  # loops
        ids = [s["id"] for s in SEGMENTS]
        for expected in ("welcome", "remote", "guide", "changing", "modes",
                         "tasks", "troubleshooting", "previews", "coming-soon"):
            self.assertIn(expected, ids)

    def test_unimplemented_features_only_in_coming_soon(self) -> None:
        for seg in SEGMENTS:
            blob = " ".join(seg["lines"]).lower()
            if seg["id"] != "coming-soon":
                self.assertNotIn("bluetooth", blob)
                self.assertNotIn("quicklaunch", blob)
                self.assertNotIn("battery", blob)
        coming = [s for s in SEGMENTS if s["id"] == "coming-soon"][0]
        self.assertIn("not available yet", " ".join(coming["lines"]).lower())

    def test_render_80x30_title_card_and_segments(self) -> None:
        self.write_tasks()
        ch = legacy_info.create(80, 30)
        for t, needle in ((1.0, "WELCOME TO MATTFLIX"), (40.0, "SPOTLIGHT"),
                          (200.0, "TODAY'S TASKS")):
            ch.time = t
            frame = Frame(80, 30)
            ch.draw(frame)
            self.assertIn(needle, frame.to_text())
            self.assertGreater(frame.nonblank(), 100)
        ch_ascii = legacy_info.create(80, 30, ascii_only=True)
        ch_ascii.time = 40.0
        frame = Frame(80, 30, ascii_only=True)
        ch_ascii.draw(frame)
        self.assertTrue(all(ord(c) < 128 for c in frame.to_text()))


NEWS_SAMPLE = dict(SAMPLE, news=[
    {"id": "n-old", "headline": "Old normal headline", "priority": "normal",
     "ts": "2026-12-20T07:00:00-06:00"},
    {"id": "n-high", "headline": "County outage update", "detail": "Tax payments resumed",
     "source": "Omaha outage watch", "priority": "high",
     "ts": "2026-12-24T15:00:00-06:00", "expires": "2999-01-01"},
    {"id": "n-expired", "headline": "Expired headline", "priority": "high",
     "ts": "2026-12-24T16:00:00-06:00", "expires": "2020-01-01"},
    {"headline": ""},
    "not-an-object",
    {"id": "n-badprio", "headline": "Odd priority headline", "priority": "banana"},
])


class NewsTests(TasksEnvMixin, unittest.TestCase):
    def test_news_parsing_sort_expiry_malformed(self) -> None:
        self.write_tasks(NEWS_SAMPLE)
        news = load_tasks(self.tasks_path)["news"]
        ids = [n["id"] for n in news]
        self.assertEqual(ids[0], "n-high")            # high first
        self.assertNotIn("n-expired", ids)            # expired hidden
        self.assertEqual(len(news), 3)                # malformed skipped
        bad = [n for n in news if n["id"] == "n-badprio"][0]
        self.assertEqual(bad["priority"], "normal")   # unknown -> normal
        # Absent news = backward compatible empty list.
        self.write_tasks(SAMPLE)
        self.assertEqual(load_tasks(self.tasks_path)["news"], [])
        self.write_tasks(dict(SAMPLE, news="junk"))
        self.assertEqual(load_tasks(self.tasks_path)["news"], [])

    def test_active_news_expiry_semantics(self) -> None:
        from datetime import datetime, timezone
        now = datetime(2026, 12, 24, 23, 0, tzinfo=timezone.utc)
        items = [
            {"id": "a", "headline": "A", "priority": "normal", "ts": "", "expires": "2026-12-24"},
            {"id": "b", "headline": "B", "priority": "normal", "ts": "", "expires": "2026-12-23"},
            {"id": "c", "headline": "C", "priority": "normal", "ts": "",
             "expires": "2026-12-24T22:00:00+00:00"},
            {"id": "d", "headline": "D", "priority": "normal", "ts": "", "expires": "garbage"},
        ]
        self.assertEqual([n["id"] for n in active_news(items, now)], ["a", "d"])

    def test_ticker_and_render_80x30_with_news(self) -> None:
        self.write_tasks(NEWS_SAMPLE)
        ch = create_channel("tasks", 80, 30)
        ticker = ch._ticker_text()
        self.assertIn("NEWS: County outage update", ticker)
        self.assertIn("News: Old normal headline", ticker)
        self.assertLess(ticker.index("County outage"), ticker.index("Old normal"))
        self.assertNotIn("Expired headline", ticker)
        ch.time = 1.0
        frame = Frame(80, 30)
        ch.draw(frame)
        text = frame.to_text()
        self.assertIn("MATTFLIX NEWS", text)           # panel at 80x30
        self.assertIn("County outage update", text)
        self.assertIn("MR. WHISKERS:", text)          # high-priority lower-third
        self.assertIn("3 NEWS", text)                 # header count
        # Short screen: ticker-only, no panel, still renders.
        ch_small = create_channel("tasks", 80, 18)
        ch_small.time = 1.0
        frame = Frame(80, 18)
        ch_small.draw(frame)
        self.assertNotIn("MATTFLIX NEWS", frame.to_text())
        # ASCII fallback stays pure ASCII with news present.
        ch_ascii = create_channel("tasks", 80, 30, ascii_only=True)
        ch_ascii.time = 1.0
        frame = Frame(80, 30, ascii_only=True)
        ch_ascii.draw(frame)
        self.assertTrue(all(ord(c) < 128 for c in frame.to_text()))

    def test_info_news_segment(self) -> None:
        self.assertIn("news", [s["id"] for s in SEGMENTS])
        self.write_tasks(NEWS_SAMPLE)
        ch = legacy_info.create(80, 30)
        summary = "\n".join(ch._news_summary())
        self.assertIn("County outage update", summary)
        self.assertIn("Omaha outage watch", summary)
        self.assertNotIn("Expired headline", summary)
        # Empty news segment copy.
        self.write_tasks(SAMPLE)
        self.assertIn("No news is good news", "\n".join(ch._news_summary()))
        # Segment renders at its loop position (after tasks segment).
        self.write_tasks(NEWS_SAMPLE)
        news_seg = [s for s in SEGMENTS if s["id"] == "news"][0]
        start = sum(float(s["duration"]) for s in SEGMENTS[:SEGMENTS.index(news_seg)])
        ch.time = start + 5.0  # past title card
        frame = Frame(80, 30)
        ch.draw(frame)
        self.assertIn("MATTFLIX NEWS", frame.to_text())
        self.assertIn("County outage update", frame.to_text())


if __name__ == "__main__":
    unittest.main()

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
from channels.info import SEGMENTS, TOTAL_DURATION, segment_at
from channels.tasks import (
    apply_state,
    load_state,
    load_tasks,
    resolve_tasks_path,
    save_state,
    state_path_for,
)
from engine import Frame, HeadlessRenderer, ShowController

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
        self.assertEqual(UTILITY_KEYS, ["tasks", "info"])
        self.assertNotIn("tasks", SCRIPTED_KEYS)
        self.assertNotIn("info", SCRIPTED_KEYS)
        self.assertIn("tasks", ALL_KEYS)
        self.assertEqual(channel_info("tasks")["number"], "98")
        self.assertEqual(channel_info("info")["number"], "99")
        guide_keys = [item["key"] for item in guide_items(False)]
        self.assertEqual(guide_keys[-2:], ["tasks", "info"])
        for seed in range(10):
            ctrl = ShowController(80, 30, rng=random.Random(seed), mode="shuffle")
            for _ in range(40):
                self.assertIn(ctrl._next_shuffle_key(), SCRIPTED_KEYS)

    def test_aliases_and_cli(self) -> None:
        self.assertEqual(normalize_channel("98"), "tasks")
        self.assertEqual(normalize_channel("99"), "info")
        self.assertEqual(normalize_channel("tasks"), "tasks")
        self.assertEqual(normalize_channel("customer-info"), "info")
        self.assertEqual(catflix.parse_args(["--channel", "98"]).channel_key, "tasks")
        self.assertEqual(catflix.parse_args(["--channel", "info"]).channel_key, "info")
        text = catflix.list_channels_text()
        self.assertIn("Daily Tasks", text)
        self.assertIn("Customer Information", text)

    def test_switch_to_utility_and_back(self) -> None:
        ctrl = ShowController(80, 30, rng=random.Random(1), mode="single", start_channel="tasks")
        self.assertEqual(ctrl.channel_key, "tasks")
        self.assertTrue(ctrl.switch_to("99"))
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "info")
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

        app = catflix.CatFlixApp(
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
            ctrl.update(0.7)
            self.assertEqual(ctrl.channel_key, "tasks")
            app.handle_key(ord("9"))
            app.handle_key(ord("9"))
            ctrl.update(0.7)
            self.assertEqual(ctrl.channel_key, "info")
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

    def test_render_80x30_and_ascii_and_missing(self) -> None:
        self.write_tasks()
        for ascii_only in (False, True):
            ch = create_channel("tasks", 80, 30, ascii_only=ascii_only)
            ch.time = 1.0
            frame = Frame(80, 30, ascii_only=ascii_only)
            ch.draw(frame)
            text = frame.to_text()
            self.assertIn("DAILY TASKS", text)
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
        ch = create_channel("info", 80, 30)
        for t, needle in ((1.0, "WELCOME TO CATFLIX"), (40.0, "SPOTLIGHT"),
                          (200.0, "TODAY'S TASKS")):
            ch.time = t
            frame = Frame(80, 30)
            ch.draw(frame)
            self.assertIn(needle, frame.to_text())
            self.assertGreater(frame.nonblank(), 100)
        ch_ascii = create_channel("info", 80, 30, ascii_only=True)
        ch_ascii.time = 40.0
        frame = Frame(80, 30, ascii_only=True)
        ch_ascii.draw(frame)
        self.assertTrue(all(ord(c) < 128 for c in frame.to_text()))


if __name__ == "__main__":
    unittest.main()

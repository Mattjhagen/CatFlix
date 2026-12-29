"""Milestone 2 tests: Midnight Home launcher, startup choice and guide upgrade."""

from __future__ import annotations

import curses
import os
import random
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
from channels import (
    AMBIENT_ALL_KEYS,
    CINEMA_KEYS,
    LIVE_KEYS,
    STORY_KEYS,
    TUNABLE_KEYS,
    UTILITY_KEYS,
    guide_items,
)
from engine import (
    Frame,
    HeadlessRenderer,
    SELECT_BAR,
    STYLE_SPECS,
    ShowController,
    style_background,
)
from tests.test_battery import _snap
from tests.test_cli import FakeScreen

FIXED_NOW = 1766580000.0


def make_app(start: str = "mice", w: int = 80, h: int = 30, **kwargs):
    screen = FakeScreen(w, h)
    renderer = HeadlessRenderer(w, h)
    app = catflix.MattFlixApp(
        renderer, screen, cat_mode=False, mode="single", start_channel=start,
        duration_seconds=None, fps=12, seed=2, **kwargs,
    )
    return app, app.controller, renderer, screen


def render(renderer, app):
    frame = renderer.frame
    frame.clear()
    app.render(frame)
    return frame


class HomeModelTests(unittest.TestCase):
    def test_home_sections_match_required_launcher_and_are_honest(self) -> None:
        titles = [item["title"] for item in home.HOME_APPS]
        self.assertEqual(titles, [
            "Watch TV", "Live TV", "Movies", "TV Series", "YouTube",
            "Aviation", "Ambient", "Bible & Classics", "My Day", "Discover", "Settings",
        ])
        by_key = {item["key"]: item for item in home.HOME_APPS}
        for key in ("watch_tv", "live_tv", "movies", "youtube", "aviation", "ambient", "bible_classics", "my_day", "discover"):
            self.assertEqual(by_key[key]["status"], "ready", key)
            self.assertTrue(by_key[key]["preview"] or key in ("watch_tv", "youtube"))
        for key in ("tv_series",):
            self.assertEqual(by_key[key]["status"], "planned", key)
            self.assertEqual(by_key[key]["badge"], "SOON")
            self.assertIn("Not available in this build", by_key[key]["description"])
            self.assertEqual(by_key[key]["preview"], "")
        self.assertEqual(by_key["settings"]["status"], "limited")
        self.assertEqual(by_key["settings"]["badge"], "STARTUP")


class HomeRenderingTests(unittest.TestCase):
    def test_home_renders_at_80x30_and_larger_without_blue_or_clipping(self) -> None:
        app, _ctrl, renderer, _screen = make_app(start="mice")
        app.open_home()
        for w, h in ((80, 30), (120, 40), (40, 12), (20, 7)):
            for ascii_only in (False, True):
                with self.subTest(size=(w, h), ascii=ascii_only):
                    frame = Frame(w, h, ascii_only)
                    ctx = app.home_context(FIXED_NOW)
                    catflix.draw_home(frame, 0, 1.0, ctx)
                    self.assertEqual(len(frame.chars), w * h)
                    self.assertGreater(frame.nonblank(), 0)
                    for style in frame.styles:
                        self.assertNotEqual(style_background(style), curses.COLOR_BLUE)
                    if ascii_only:
                        self.assertTrue(all(ord(ch) < 128 for ch in frame.chars))
                    if w >= 80 and h >= 30:
                        text = frame.to_text()
                        for item in home.HOME_APPS:
                            self.assertIn(item["title"], text)
                        self.assertIn("MIDNIGHT EDITION", text)
                        self.assertIn("CONTINUE WATCHING", text)
                        self.assertIn("RECENTLY WATCHED", text)
                        self.assertIn("FAVORITES", text)
                        self.assertIn("WHAT'S ON NOW", text)
                        self.assertIn("Q QUIT", text)
                        self.assertIn(SELECT_BAR, frame.styles)

    def test_unavailable_apps_are_shown_as_coming_soon_and_do_not_tune(self) -> None:
        app, ctrl, renderer, _screen = make_app(start="mice")
        app.open_home()
        idx = next(i for i, item in enumerate(home.HOME_APPS) if item["key"] == "tv_series")
        app.home_selected = idx
        frame = render(renderer, app)
        text = frame.to_text()
        self.assertIn("TV Series", text)
        self.assertIn("NOT AVAILABLE YET", text)
        self.assertIn("PLANNED - NOT IN THIS BUILD", text)
        before = ctrl.channel_key
        app.handle_key(10)
        self.assertTrue(app.home_open)
        self.assertEqual(ctrl.channel_key, before)
        self.assertIn("not available yet", (app.toast_text or "").lower())
        # The preview slate is animated but never pretends to be a channel.
        frame_a = Frame(80, 30)
        frame_b = Frame(80, 30)
        ctx = app.home_context(FIXED_NOW)
        catflix.draw_home(frame_a, idx, 0.0, ctx)
        catflix.draw_home(frame_b, idx, 0.6, ctx)
        self.assertNotEqual(frame_a.chars, frame_b.chars)

    def test_home_navigation_wraps_and_spotlight_mappings_work(self) -> None:
        app, ctrl, renderer, _screen = make_app(start="mice")
        app.open_home()
        app.handle_key(curses.KEY_UP)
        self.assertEqual(app.home_selected, len(home.HOME_APPS) - 1)
        app.handle_key(curses.KEY_DOWN)
        self.assertEqual(app.home_selected, 0)
        app._handle_spotlight_action(SimpleNamespace(kind="next"))
        self.assertEqual(app.home_selected, 1)
        app._handle_spotlight_action(SimpleNamespace(kind="back"))
        self.assertEqual(app.home_selected, 0)
        app.handle_key(curses.KEY_END)
        self.assertEqual(app.home_selected, len(home.HOME_APPS) - 1)
        app.handle_key(curses.KEY_HOME)
        self.assertEqual(app.home_selected, 0)
        # Spotlight Top (pointer_single) activates Watch TV and opens the guide.
        app._handle_spotlight_action(SimpleNamespace(kind="pointer_single"))
        self.assertTrue(app.guide_open)
        self.assertEqual(len(app.guide_items()), len(TUNABLE_KEYS))
        self.assertFalse(app.home_open)

    def test_home_activates_each_operational_app_honestly(self) -> None:
        cases = [
            ("watch_tv", "guide", None),
            ("live_tv", "guide", LIVE_KEYS),
            ("ambient", "guide", AMBIENT_ALL_KEYS),
            ("bible_classics", "guide", STORY_KEYS),
            ("movies", "tune", "cinema"),
            ("youtube", "youtube", None),
            ("aviation", "tune", "aviation_live"),
            ("my_day", "tune", "dailybrief"),
        ]
        for key, mode, expected in cases:
            with self.subTest(app=key):
                app, ctrl, renderer, _screen = make_app(start="mice")
                app.open_home()
                app.home_selected = next(i for i, item in enumerate(home.HOME_APPS) if item["key"] == key)
                app.handle_key(10)
                if mode == "guide":
                    self.assertTrue(app.guide_open)
                    self.assertFalse(app.home_open)
                    keys = [item["key"] for item in app.guide_items()]
                    if expected is None:
                        self.assertEqual(len(keys), len(TUNABLE_KEYS))
                    else:
                        self.assertEqual(keys, list(expected))
                elif mode == "youtube":
                    self.assertIsNotNone(app.youtube_app)
                    self.assertFalse(app.home_open)
                    self.assertFalse(app.guide_open)
                else:
                    ctrl.update(0.7)
                    self.assertFalse(app.home_open)
                    self.assertFalse(app.guide_open)
                    self.assertEqual(ctrl.channel_key, expected)
                app.handle_key(ord("q"))

    def test_home_reports_library_shelves_and_now_program_honestly(self) -> None:
        state = SimpleNamespace(
            progress={
                "movie-a": {"position": 400.0, "duration": 1000.0, "finished": False},
                "movie-b": {"position": 1000.0, "duration": 1000.0, "finished": True},
            },
            recent=["movie-a", "movie-z"],
            favorites=["movie-a"],
        )
        service = SimpleNamespace(state=state)
        app, _ctrl, renderer, _screen = make_app(start="mice", cinema_service=service)
        app.open_home()
        ctx = app.home_context(FIXED_NOW)
        self.assertEqual(ctx["shelves"]["continue"], "1 MOVIE IN PROGRESS")
        self.assertEqual(ctx["shelves"]["recent"], "2 RECENT MOVIES")
        self.assertEqual(ctx["shelves"]["favorites"], "1 FAVORITE")
        self.assertIn("MOUSE HUNT", ctx["program_text"])
        self.assertIn("CH 01", ctx["channel_label"])
        self.assertIn("BAT", ctx["battery_text"])
        self.assertIn("NETWORK", ctx["network_text"])
        frame = Frame(80, 30)
        catflix.draw_home(frame, 0, 1.0, ctx)
        text = frame.to_text()
        self.assertIn("1 MOVIE IN PROGRESS", text)
        self.assertIn("2 RECENT MOVIES", text)
        self.assertIn("1 FAVORITE", text)
        self.assertIn("WHAT'S ON NOW", text)
        # Empty state is explicit, not fake data.
        empty_app, _c, _r, _s = make_app(start="mice", cinema_service=SimpleNamespace(state=SimpleNamespace(progress={}, recent=[], favorites=[])))
        empty_app.open_home()
        empty = empty_app.home_context(FIXED_NOW)["shelves"]
        self.assertEqual(empty, {"continue": "NOTHING IN PROGRESS", "recent": "NO RECENT WATCHES", "favorites": "NO FAVORITES YET"})

    def test_g_and_key_home_open_and_escape_returns_to_playback(self) -> None:
        app, ctrl, renderer, _screen = make_app(start="mice")
        app.handle_key(ord("g"))
        self.assertTrue(app.home_open)
        self.assertIn("HOME", render(renderer, app).to_text())
        app.handle_key(27)
        self.assertFalse(app.home_open)
        self.assertFalse(app.guide_open)
        self.running = app.running
        self.assertTrue(app.running)
        # KEY_HOME also opens Home from playback.
        app.handle_key(curses.KEY_HOME)
        self.assertTrue(app.home_open)
        # G in the guide closes the guide and opens Home.
        app.handle_key(27)
        app.open_guide()
        self.assertTrue(app.guide_open)
        app.handle_key(ord("g"))
        self.assertTrue(app.home_open)
        self.assertFalse(app.guide_open)


class HomeSettingsStartupTests(unittest.TestCase):
    def test_settings_overlay_changes_startup_and_persists(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "state.json")
            app, _ctrl, renderer, _screen = make_app(start="mice", state_path=path)
            app.open_home()
            app.home_selected = next(i for i, item in enumerate(home.HOME_APPS) if item["key"] == "settings")
            app.handle_key(10)
            self.assertTrue(app.home_settings_open)
            frame = render(renderer, app)
            text = frame.to_text()
            self.assertIn("STARTUP SCREEN", text)
            self.assertIn("HOME SCREEN", text.upper())
            self.assertIn("PROGRAM GUIDE", text.upper())
            self.assertIn("LAST CHANNEL", text.upper())
            self.assertIn("NATIVE PLAYBACK NEVER FALLS BACK TO ASCII", text.upper())
            # Move to "Program guide" and apply.
            app.handle_key(curses.KEY_DOWN)
            app.handle_key(10)
            self.assertEqual(app.startup_screen, "guide")
            saved = catflix.load_ui_state() if False else None
            self.assertIsNone(saved)
            with mock.patch.object(catflix, "state_file", return_value=path):
                loaded = catflix.load_ui_state()
            self.assertEqual(loaded.get("startup_screen"), "guide")
            # Apply "Last channel" via Spotlight Top.
            app.handle_key(curses.KEY_DOWN)
            app._handle_spotlight_action(SimpleNamespace(kind="pointer_single"))
            self.assertEqual(app.startup_screen, "last")
            with mock.patch.object(catflix, "state_file", return_value=path):
                self.assertEqual(catflix.load_ui_state().get("startup_screen"), "last")
            # Esc closes settings back to Home; G closes Home to playback.
            app.handle_key(27)
            self.assertFalse(app.home_settings_open)
            self.assertTrue(app.home_open)
            app.handle_key(27)
            self.assertFalse(app.home_open)
            # Invalid startup values are rejected and never overwrite state.
            self.assertFalse(app._set_startup_screen("menu"))
            self.assertEqual(app.startup_screen, "last")

    def test_startup_state_load_save_and_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "state.json")
            with mock.patch.object(catflix, "state_file", return_value=path):
                catflix.save_ui_state({"last_channel": "mice", "startup_screen": "guide"}, path)
                self.assertEqual(catflix.load_ui_state(), {"last_channel": "mice", "startup_screen": "guide"})
                catflix.save_ui_state({"last_channel": "mice", "startup_screen": "bogus"}, path)
                self.assertEqual(catflix.load_ui_state(), {"last_channel": "mice"})

    def test_cli_option_env_and_resolution_precedence(self) -> None:
        self.assertIsNone(catflix.parse_args([]).startup)
        self.assertEqual(catflix.parse_args(["--startup", "guide"]).startup, "guide")
        with mock.patch.dict(os.environ, {"CATFLIX_STARTUP": "last"}, clear=False):
            self.assertEqual(catflix.parse_args([]).startup, "last")
        with self.assertRaises(SystemExit):
            with mock.patch("sys.stderr"):
                catflix.parse_args(["--startup", "bogus"])
        args = catflix.parse_args([])
        self.assertEqual(catflix.resolve_startup_screen(args, {}), "home")
        self.assertEqual(catflix.resolve_startup_screen(args, {"startup_screen": "guide"}), "guide")
        explicit = catflix.parse_args(["--startup", "last"])
        self.assertEqual(catflix.resolve_startup_screen(explicit, {"startup_screen": "guide"}), "last")
        self.assertEqual(catflix.resolve_startup_screen(catflix.parse_args(["--open-guide"]), {"startup_screen": "home"}), "guide")
        self.assertEqual(catflix.resolve_startup_screen(catflix.parse_args(["--resume-last"]), {"startup_screen": "home"}), "last")


class GuideMidnightUpgradeTests(unittest.TestCase):
    def test_guide_categories_filter_registry_and_titles(self) -> None:
        expected = {
            "live": LIVE_KEYS,
            "movies": CINEMA_KEYS,
            "story": STORY_KEYS,
            "utility": UTILITY_KEYS,
            "ambient": AMBIENT_ALL_KEYS,
        }
        for category, keys in expected.items():
            with self.subTest(category=category):
                items = guide_items(False, category=category)
                self.assertEqual([item["key"] for item in items], list(keys))
                frame = Frame(80, 30)
                catflix.draw_guide(frame, 0, "mice", 1.0, now=FIXED_NOW, category_label=category)
                text = frame.to_text()
                self.assertIn(catflix.GUIDE_CATEGORY_TITLES[category], text)
                for style in frame.styles:
                    self.assertNotEqual(style_background(style), curses.COLOR_BLUE)
        # Unknown categories fail safely to an empty list rather than inventing rows.
        self.assertEqual(guide_items(False, category="nope"), [])

    def test_guide_category_cycle_key_and_ambient_toggle_preserved(self) -> None:
        app, _ctrl, renderer, _screen = make_app(start="mice")
        app.open_guide()
        seen = [app.guide_category]
        for _ in range(len(catflix.GUIDE_CATEGORY_ORDER)):
            app.handle_key(ord("c"))
            seen.append(app.guide_category)
        self.assertEqual(seen[0], None)
        self.assertEqual(seen[1:], ["live", "movies", "story", "utility", "ambient", None])
        # Existing A toggle remains ambient/all.
        app.handle_key(ord("A"))
        self.assertEqual(app.guide_category, "ambient")
        app.handle_key(ord("A"))
        self.assertIsNone(app.guide_category)
        # Category change keeps a valid selection and re-renders.
        app.handle_key(ord("c"))
        self.assertEqual(app.guide_category, "live")
        keys = [item["key"] for item in app.guide_items()]
        self.assertGreater(len(keys), 0)
        self.assertLess(app.guide_selected, len(keys))
        frame = render(renderer, app)
        self.assertIn("LIVE TV GUIDE", frame.to_text())

    def test_guide_progress_indicator_tracks_current_slot(self) -> None:
        items = guide_items(False)
        mouse_index = [item["key"] for item in items].index("mice")
        slot = catflix.schedule.slot_start(FIXED_NOW) if hasattr(catflix, "schedule") else None
        from schedule import slot_start

        base = slot_start(FIXED_NOW)
        frame_start = Frame(80, 30)
        frame_mid = Frame(80, 30)
        catflix.draw_guide(frame_start, mouse_index, "mice", 1.0, now=base + 10.0)
        catflix.draw_guide(frame_mid, mouse_index, "mice", 1.0, now=base + 900.0)
        text_start = frame_start.to_text()
        text_mid = frame_mid.to_text()
        self.assertIn("NOW [", text_start)
        self.assertIn("NOW [", text_mid)
        self.assertNotEqual(
            [line for line in text_start.splitlines() if "NOW [" in line],
            [line for line in text_mid.splitlines() if "NOW [" in line],
        )
        self.assertIn(" 50%", " ".join(text_mid.split()))
        # Upcoming slots show an explicit UPCOMING progress line, not a fake percentage.
        frame_up = Frame(80, 30)
        catflix.draw_guide(frame_up, mouse_index, "mice", 1.0, now=base + 900.0, selected_slot=1)
        self.assertIn("UPCOMING [", frame_up.to_text())

    def test_guide_responsive_80x30_and_larger_keep_obsidian_and_amber(self) -> None:
        for w, h in ((80, 30), (120, 40), (40, 12)):
            with self.subTest(size=(w, h)):
                frame = Frame(w, h)
                catflix.draw_guide(
                    frame, 0, "mice", 1.0, now=FIXED_NOW, profile_label="ECO 12FPS",
                    battery_snapshot=_snap(100), selected_slot=0,
                )
                self.assertGreater(frame.nonblank(), 0)
                self.assertTrue(all(STYLE_SPECS[s] for s in frame.styles))
                self.assertNotEqual(style_background(frame.bg_style), curses.COLOR_BLUE)
                self.assertIn(SELECT_BAR, frame.styles)


if __name__ == "__main__":
    unittest.main()

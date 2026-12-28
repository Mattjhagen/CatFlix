"""V2.4 regression tests for circular manual channel navigation."""

from __future__ import annotations

import curses
import os
import unittest
from types import SimpleNamespace
from unittest import mock

import catflix
from channels import guide_items, manual_channel_items, manual_channel_keys
from engine import HeadlessRenderer
from tests.test_cli import FakeScreen


def make_app(start: str = "mice", w: int = 120, h: int = 40, **kwargs):
    screen = FakeScreen(w, h)
    renderer = HeadlessRenderer(w, h)
    app = catflix.MattFlixApp(
        renderer, screen, cat_mode=False, mode="single", start_channel=start,
        duration_seconds=None, fps=12, seed=2, **kwargs,
    )
    return app, app.controller, renderer, screen


class CircularNavigationTests(unittest.TestCase):
    def test_keyboard_and_spotlight_wrap_both_directions(self) -> None:
        app, ctrl, _renderer, _screen = make_app(start="mice")
        keys = manual_channel_keys()
        self.assertEqual(keys[0], "vulnwatch")
        last = keys[-1]
        # Spotlight Back from CH 01 wraps to CH 00; Next wraps through CH 01.
        app._handle_spotlight_action(SimpleNamespace(kind="back"))
        self.assertEqual(ctrl.channel_key, "vulnwatch")
        self.assertIsNotNone(ctrl.transition)
        ctrl.update(0.7)
        self.assertEqual(ctrl.current.id, "vulnwatch")
        app._handle_spotlight_action(SimpleNamespace(kind="next"))
        self.assertEqual(ctrl.channel_key, "mice")
        self.assertIsNotNone(ctrl.transition)
        ctrl.update(0.7)
        # Last channel wraps to first (CH 00) and back again.
        app2, ctrl2, _r2, _s2 = make_app(start=last)
        app2._handle_spotlight_action(SimpleNamespace(kind="next"))
        self.assertEqual(ctrl2.channel_key, "vulnwatch")
        ctrl2.update(0.7)
        app2.handle_key(curses.KEY_UP)
        self.assertEqual(ctrl2.channel_key, last)
        ctrl2.update(0.7)
        app2.handle_key(ord("q"))
        app.handle_key(ord("q"))

    def test_sparse_channel_numbers_follow_registered_order(self) -> None:
        keys = manual_channel_keys()
        # Gaps such as CH 20-24, 27-96 and 00 are skipped naturally.
        self.assertEqual(keys[keys.index("news") + 1], "fireplace247")
        self.assertIn("dailybrief", keys)
        self.assertIn("vulnwatch", keys)
        self.assertNotIn("shuffle", keys)
        app, ctrl, _renderer, _screen = make_app(start="news")
        app.handle_key(curses.KEY_DOWN)
        self.assertEqual(ctrl.channel_key, "fireplace247")
        ctrl.update(0.7)
        app.handle_key(curses.KEY_DOWN)
        self.assertEqual(ctrl.channel_key, "bible")
        ctrl.update(0.7)
        app.handle_key(ord("q"))

    def test_disabled_channels_are_skipped_everywhere(self) -> None:
        with mock.patch.dict(os.environ, {"CATFLIX_DISABLED_CHANNELS": "19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,40,41,42,43,44,45,46,47,48,49,50,51,52,99"}, clear=False):
            keys = manual_channel_keys()
            self.assertNotIn("fireplace247", keys)
            self.assertNotIn("bible", keys)
            self.assertNotIn("classics", keys)
            self.assertNotIn("customerinfo", keys)
            items = guide_items(False)
            self.assertNotIn("fireplace247", [i["key"] for i in items])
            self.assertNotIn("bible", [i["key"] for i in items])
            self.assertNotIn("classics", [i["key"] for i in items])
            self.assertNotIn("customerinfo", [i["key"] for i in items])
            app, ctrl, _renderer, _screen = make_app(start="news")
            app.handle_key(curses.KEY_DOWN)
            self.assertEqual(ctrl.channel_key, "dailybrief")
            ctrl.update(0.7)
            app.handle_key(curses.KEY_DOWN)
            self.assertEqual(ctrl.channel_key, "tasks")
            ctrl.update(0.7)
            # Guide wrap skips disabled channels too.
            app.handle_key(curses.KEY_LEFT)
            app.handle_key(curses.KEY_END)
            self.assertEqual(app.guide_items()[app.guide_selected]["key"], "tasks")
            app.handle_key(curses.KEY_DOWN)
            self.assertEqual(app.guide_selected, 0)
            self.assertEqual(app.guide_items()[0]["key"], "vulnwatch")
            app.handle_key(ord("q"))

    def test_disabled_item_flag_is_skipped(self) -> None:
        fake_items = [
            {"key": "mice", "number": "1", "name": "Mouse Hunt", "station": "MICE", "tagline": "x"},
            {"key": "aquarium", "number": "2", "name": "Fish Tank", "station": "FISH", "tagline": "x", "disabled": "1"},
            {"key": "birds", "number": "3", "name": "Bird Watch", "station": "BIRD", "tagline": "x"},
        ]
        with mock.patch("catflix.guide_items", return_value=fake_items):
            app, ctrl, _renderer, _screen = make_app(start="mice")
            self.assertEqual([i["key"] for i in app._manual_navigation_items()], ["mice", "birds"])
            app.handle_key(curses.KEY_DOWN)
            self.assertEqual(ctrl.channel_key, "birds")
            app.handle_key(ord("q"))

    def test_unregistered_channels_are_skipped(self) -> None:
        fake_items = [
            {"key": "mice", "number": "1", "name": "Mouse Hunt", "station": "MICE", "tagline": "x"},
            {"key": "ghost", "number": "20", "name": "Ghost", "station": "GHST", "tagline": "x"},
            {"key": "birds", "number": "3", "name": "Bird Watch", "station": "BIRD", "tagline": "x"},
        ]
        with mock.patch("catflix.guide_items", side_effect=lambda vulnwatch=False: fake_items):
            app, ctrl, _renderer, _screen = make_app(start="mice")
            app.handle_key(curses.KEY_DOWN)
            self.assertEqual(ctrl.channel_key, "birds")
            ctrl.update(0.7)
            app.handle_key(curses.KEY_DOWN)
            self.assertEqual(ctrl.channel_key, "mice")
            ctrl.update(0.7)
            app.handle_key(curses.KEY_LEFT)
            app.guide_selected = 0
            app.handle_key(curses.KEY_DOWN)
            self.assertEqual(app.guide_selected, 2)
            app.handle_key(curses.KEY_DOWN)
            self.assertEqual(app.guide_selected, 0)
            app.handle_key(ord("q"))

    def test_guide_wrap_moves_preview_without_tuning_until_confirm(self) -> None:
        app, ctrl, renderer, _screen = make_app(start="mice")
        app.handle_key(curses.KEY_LEFT)
        self.assertTrue(app.guide_open)
        app.guide_selected = 0
        app.handle_key(curses.KEY_UP)
        self.assertEqual(app.guide_selected, len(app.guide_items()) - 1)
        expected_key = app.guide_items()[-1]["key"]
        # Navigation only moves the highlight; it never tunes or transitions.
        self.assertEqual(ctrl.channel_key, "mice")
        self.assertIsNone(ctrl.transition)
        frame = renderer.frame
        frame.clear()
        app.render(frame)
        self.assertIn(catflix.channel_info(expected_key)["name"].upper(), frame.to_text())
        # Spotlight Next wraps back to the first row without tuning.
        app._handle_spotlight_action(SimpleNamespace(kind="next"))
        self.assertEqual(app.guide_selected, 0)
        self.assertEqual(ctrl.channel_key, "mice")
        self.assertIsNone(ctrl.transition)
        # Enter confirms the selection and only then tunes.
        app.handle_key(10)
        self.assertFalse(app.guide_open)
        self.assertEqual(ctrl.channel_key, "mice")
        app.handle_key(ord("q"))

    def test_single_channel_and_empty_lists_are_safe(self) -> None:
        single = [{"key": "mice", "number": "1", "name": "Mouse Hunt", "station": "MICE", "tagline": "x"}]
        with mock.patch("catflix.guide_items", return_value=single):
            app, ctrl, _renderer, _screen = make_app(start="mice")
            app._step_channel(1)
            self.assertEqual(ctrl.channel_key, "mice")
            self.assertIsNone(ctrl.transition)
            app._handle_spotlight_action(SimpleNamespace(kind="next"))
            app._handle_spotlight_action(SimpleNamespace(kind="back"))
            self.assertEqual(ctrl.channel_key, "mice")
            self.assertIsNone(ctrl.transition)
            app.handle_key(curses.KEY_LEFT)
            app.handle_key(curses.KEY_DOWN)
            app.handle_key(curses.KEY_UP)
            self.assertEqual(app.guide_selected, 0)
            app.handle_key(10)
            self.assertFalse(app.guide_open)
            self.assertIsNone(ctrl.transition)
            app.handle_key(ord("q"))
        with mock.patch("catflix.guide_items", return_value=[]):
            app, ctrl, _renderer, _screen = make_app(start="mice")
            app._step_channel(1)
            app._step_channel(-1)
            self.assertEqual(ctrl.channel_key, "mice")
            app.handle_key(curses.KEY_LEFT)
            app.handle_key(curses.KEY_DOWN)
            app.handle_key(curses.KEY_UP)
            app.handle_key(10)
            app._handle_spotlight_action(SimpleNamespace(kind="next"))
            app._handle_spotlight_action(SimpleNamespace(kind="back"))
            app._handle_spotlight_action(SimpleNamespace(kind="pointer_single"))
            self.assertEqual(ctrl.channel_key, "mice")
            app.handle_key(ord("q"))

    def test_every_registered_channel_tunes_by_number_and_in_guide(self) -> None:
        from channels import TUNABLE_CHANNELS
        for item in TUNABLE_CHANNELS:
            with self.subTest(number=item["number"], key=item["key"]):
                app, ctrl, _renderer, _screen = make_app(start="mice")
                for digit in item["number"]:
                    app.handle_key(ord(digit))
                if app._digit_buffer is not None:
                    app.resolve_pending_digit(force=True)
                ctrl.update(0.7)
                self.assertEqual(ctrl.channel_key, item["key"])
                app.handle_key(ord("q"))
        # Digits in the guide highlight the matching row without tuning.
        for number, key in (("20", "rainy_night"), ("24", "late_night_cafe"),
                            ("27", "lighthouse"), ("33", "ocean_sunset")):
            app, ctrl, _renderer, _screen = make_app(start="mice")
            app.handle_key(curses.KEY_LEFT)
            for digit in number:
                app.handle_key(ord(digit))
            if app._digit_buffer is not None:
                app.resolve_pending_digit(force=True)
            self.assertEqual(app.guide_items()[app.guide_selected]["key"], key)
            self.assertEqual(ctrl.channel_key, "mice")
            app.handle_key(ord("q"))

    def test_every_guide_preview_renders_and_animates(self) -> None:
        from channels import TUNABLE_CHANNELS
        from engine import Frame
        from news import NewsService
        snapshot = NewsService(network_enabled=False).snapshot()
        for item in TUNABLE_CHANNELS:
            with self.subTest(key=item["key"]):
                images = []
                for t in (0.0, 2.5):
                    frame = Frame(80, 30, True)
                    catflix._draw_guide_preview(
                        frame, item["key"], 0, 0, 36, 12, t, True,
                        vulnwatch_status="R510 OFFLINE", news_snapshot=snapshot,
                        vulnwatch_snapshot=None,
                    )
                    self.assertGreater(frame.nonblank(), 0)
                    images.append("".join(frame.chars))
                self.assertNotEqual(images[0], images[1], f"{item['key']} preview is static")

    def test_canonical_channel_keys_are_valid_cli_names(self) -> None:
        from channels import TUNABLE_CHANNELS
        for item in TUNABLE_CHANNELS:
            with self.subTest(key=item["key"]):
                args = catflix.parse_args(["--channel", item["key"]])
                self.assertEqual(args.channel_key, item["key"])

    def test_start_menu_numeric_selection_covers_two_digit_channels(self) -> None:
        for number, key in (("1", "mice"), ("10", "rainforest"),
                            ("19", "fireplace247"), ("20", "rainy_night"),
                            ("24", "late_night_cafe"), ("25", "bible"),
                            ("27", "lighthouse"), ("30", "orbital_observatory"),
                            ("33", "ocean_sunset"), ("97", "dailybrief"),
                            ("99", "customerinfo")):
            with self.subTest(number=number):
                screen = FakeScreen(80, 30)
                screen.keys = [ord(ch) for ch in number]
                got = catflix.channel_select_screen(
                    screen, HeadlessRenderer(80, 30), fps=60,
                )
                self.assertEqual(got, key)

    def test_ch00_vulnwatch_rules_preserved(self) -> None:
        self.assertIn("vulnwatch", manual_channel_keys())
        app, ctrl, _renderer, _screen = make_app(start="mice", vulnwatch=True)
        items = app.guide_items()
        self.assertEqual(items[0]["key"], "vulnwatch")
        # Guide navigation includes CH 00 and wraps last -> first.
        app.handle_key(curses.KEY_LEFT)
        app.guide_selected = len(items) - 1
        app.handle_key(curses.KEY_DOWN)
        self.assertEqual(app.guide_selected, 0)
        self.assertEqual(items[0]["key"], "vulnwatch")
        # Playback navigation reaches CH 00 as a read-only channel.
        app.handle_key(27)
        ctrl.update(0.7)
        app._handle_spotlight_action(SimpleNamespace(kind="back"))
        self.assertEqual(ctrl.channel_key, "vulnwatch")
        ctrl.update(0.7)
        self.assertFalse(app.return_to_vulnwatch)
        # Enter on CH 00 still requests interactive VulnWatch.
        app.handle_key(curses.KEY_LEFT)
        app.guide_selected = 0
        app.handle_key(10)
        self.assertTrue(app.return_to_vulnwatch)

    def test_same_channel_never_starts_transition(self) -> None:
        app, ctrl, _renderer, _screen = make_app(start="mice")
        ctrl.update(0.7)
        self.assertFalse(ctrl.switch_to("mice"))
        self.assertIsNone(ctrl.transition)
        app._tune("mice")
        self.assertIsNone(ctrl.transition)
        # Confirming the current channel in the guide changes no channel.
        app.handle_key(curses.KEY_LEFT)
        app.guide_selected = [i["key"] for i in app.guide_items()].index("mice")
        app.handle_key(10)
        self.assertFalse(app.guide_open)
        self.assertIsNone(ctrl.transition)
        app.handle_key(ord("q"))

    def test_spotlight_pointer_double_click_pause_preserved(self) -> None:
        app, ctrl, _renderer, _screen = make_app(start="mice")
        app._handle_spotlight_action(SimpleNamespace(kind="pointer_double"))
        self.assertTrue(app.paused)
        app._handle_spotlight_action(SimpleNamespace(kind="pointer_double"))
        self.assertFalse(app.paused)
        app._handle_spotlight_action(SimpleNamespace(kind="pointer_single"))
        self.assertTrue(app.guide_open)
        app.handle_key(ord("q"))


if __name__ == "__main__":
    unittest.main()

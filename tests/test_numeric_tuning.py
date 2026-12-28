import curses
import json
import os
import tempfile
import time
import unittest
from types import SimpleNamespace

import catflix
from channel_entry import (
    channel_entry_timeout,
    channel_name_for,
    decode_keypad_sequence,
    normalize_key_event,
    resolve_channel_number,
)
from engine import Frame, HeadlessRenderer
from tests.test_cli import FakeScreen


def make_app(start="mice", width=80, height=30, state=None):
    screen = FakeScreen(width, height)
    renderer = HeadlessRenderer(width, height)
    app = catflix.MattFlixApp(
        renderer, screen, cat_mode=False, mode="single", start_channel=start,
        duration_seconds=None, fps=12, seed=2, state=state,
    )
    return app, app.controller, renderer, screen


class NumericEntryCoreTests(unittest.TestCase):
    def test_leading_zeros_range_and_availability(self):
        self.assertEqual(resolve_channel_number("00"), "vulnwatch")
        self.assertEqual(resolve_channel_number("000"), "vulnwatch")
        self.assertEqual(resolve_channel_number("01"), "mice")
        self.assertEqual(resolve_channel_number("038"), "cinema")
        self.assertEqual(resolve_channel_number("47"), "aviation_live")
        self.assertEqual(resolve_channel_number("999"), None)
        self.assertEqual(resolve_channel_number("100"), None)
        self.assertIsNone(resolve_channel_number(""))
        self.assertIn("VulnWatch", channel_name_for("00"))

    def test_timeout_configuration_and_precedence(self):
        self.assertEqual(catflix.channel_entry_timeout({"CATFLIX_CHANNEL_ENTRY_TIMEOUT": "0.5"}), 0.5)
        self.assertEqual(catflix.channel_entry_timeout({"MATTFLIX_CHANNEL_ENTRY_TIMEOUT": "2.0"}), 2.0)
        self.assertEqual(
            catflix.channel_entry_timeout({
                "CATFLIX_CHANNEL_ENTRY_TIMEOUT": "0.5",
                "MATTFLIX_CHANNEL_ENTRY_TIMEOUT": "2.0",
            }),
            2.0,
        )
        self.assertEqual(catflix.channel_entry_timeout({}), 1.2)
        self.assertEqual(catflix.channel_entry_timeout({"CATFLIX_CHANNEL_ENTRY_TIMEOUT": "bad"}), 1.2)

    def test_keypad_sequences_and_enter(self):
        self.assertEqual(decode_keypad_sequence(b"\x1bOq"), ord("1"))
        self.assertEqual(decode_keypad_sequence(b"\x1bOy"), ord("9"))
        self.assertEqual(decode_keypad_sequence(b"\x1bOM"), 10)
        self.assertEqual(normalize_key_event(curses.KEY_ENTER), 10)
        self.assertEqual(normalize_key_event(127), curses.KEY_BACKSPACE)
        self.assertEqual(normalize_key_event(b"\x1bOr"), ord("2"))


class NumericEntryAppTests(unittest.TestCase):
    def test_collect_digits_without_intermediate_tuning_and_timeout(self):
        app, ctrl, renderer, _screen = make_app()
        app.channel_entry_timeout = 1.2
        app.handle_key(ord("1"))
        self.assertEqual(app._digit_buffer, "1")
        self.assertEqual(ctrl.channel_key, "mice")
        app.handle_key(ord("0"))
        self.assertEqual(app._digit_buffer, "10")
        self.assertEqual(ctrl.channel_key, "mice")  # no switch to CH 01 while typing
        self.assertIsNone(app.resolve_pending_digit())
        app._digit_deadline = time.monotonic() - 0.01
        self.assertEqual(app.resolve_pending_digit(), "10")
        ctrl.update(0.2)
        self.assertEqual(ctrl.channel_key, "rainforest")
        self.assertIsNone(app._digit_buffer)

    def test_enter_confirm_backspace_and_escape(self):
        app, ctrl, _renderer, _screen = make_app()
        app.handle_key(ord("0"))
        app.handle_key(ord("4"))
        app.handle_key(ord("7"))
        self.assertEqual(app._digit_buffer, "047")
        app.handle_key(Backspace := curses.KEY_BACKSPACE)
        self.assertEqual(app._digit_buffer, "04")
        app.handle_key(10)
        self.assertIsNone(app._digit_buffer)
        ctrl.update(0.2)
        self.assertEqual(ctrl.channel_key, "bugs")
        # Escape cancels entry and leaves the current channel alone.
        app.handle_key(ord("9"))
        app.handle_key(ord("9"))
        app.handle_key(27)
        self.assertIsNone(app._digit_buffer)
        self.assertEqual(ctrl.channel_key, "bugs")
        # Keypad Enter confirms immediately.
        app.handle_key(b"\x1bOq")
        app.handle_key(b"\x1bOr")
        app.handle_key(b"\x1bOM")
        ctrl.update(0.2)
        self.assertEqual(ctrl.channel_key, "farm")

    def test_invalid_number_stays_and_shows_unavailable_overlay(self):
        app, ctrl, renderer, _screen = make_app()
        app.handle_key(ord("9"))
        app.handle_key(ord("9"))
        app.handle_key(ord("9"))
        frame = renderer.frame
        frame.clear()
        app.render(frame)
        text = frame.to_text()
        self.assertIn("CH 999", text)
        self.assertIn("Channel unavailable", text)
        app.handle_key(10)
        ctrl.update(0.2)
        self.assertEqual(ctrl.channel_key, "mice")
        self.assertEqual(app.toast_text, "Channel unavailable")
        # Valid prefix shows the channel name in the upper-right overlay.
        app.handle_key(ord("0"))
        app.handle_key(ord("0"))
        frame.clear()
        app.render(frame)
        text = frame.to_text()
        self.assertIn("CH 00", text)
        self.assertIn("VULNWATCH", text.upper())
        app.handle_key(27)

    def test_direct_ch00_is_read_only_but_guide_selection_is_interactive(self):
        app, ctrl, _renderer, _screen = make_app()
        app.handle_key(ord("0"))
        app.handle_key(ord("0"))
        app.handle_key(10)
        ctrl.update(0.2)
        self.assertEqual(ctrl.channel_key, "vulnwatch")
        self.assertFalse(app.return_to_vulnwatch)
        self.assertTrue(app.running)
        # Explicit guide selection of CH 00 enters interactive VulnWatch.
        app2, ctrl2, _r, _s = make_app()
        app2.open_guide()
        idx = next(i for i, item in enumerate(app2.guide_items()) if item["key"] == "vulnwatch")
        app2.guide_selected = idx
        app2.handle_key(10)
        self.assertTrue(app2.return_to_vulnwatch)
        self.assertFalse(app2.guide_open)

    def test_guide_number_entry_moves_selection_only(self):
        app, ctrl, _renderer, _screen = make_app()
        ctrl.update(0.2)
        before = ctrl.channel_key
        app.open_guide()
        app.handle_key(ord("9"))
        app.handle_key(ord("8"))
        self.assertNotEqual(app.guide_items()[app.guide_selected]["key"], "tasks")
        app.handle_key(10)
        self.assertTrue(app.guide_open)
        self.assertEqual(app.guide_items()[app.guide_selected]["key"], "tasks")
        self.assertEqual(ctrl.channel_key, before)

    def test_last_channel_toggles_two_most_recent(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = os.path.join(tmp, "state.json")
            app, ctrl, _renderer, _screen = make_app("mice")
            app.state_path = state
            app.handle_key(ord("1"))
            app.handle_key(ord("0"))
            app.handle_key(10)
            ctrl.update(0.2)
            self.assertEqual(ctrl.channel_key, "rainforest")
            app.handle_key(ord("z"))
            ctrl.update(0.2)
            self.assertEqual(ctrl.channel_key, "mice")
            app.handle_key(ord("z"))
            ctrl.update(0.2)
            self.assertEqual(ctrl.channel_key, "rainforest")
            with open(state, "r", encoding="utf-8") as handle:
                saved = json.load(handle)
            self.assertEqual(saved.get("last_channel"), "rainforest")
            self.assertEqual(saved.get("previous_channel"), "mice")
            app2, ctrl2, _r2, _s2 = make_app("mice", state=saved)
            app2.state_path = state
            app2.handle_key(ord("z"))
            self.assertEqual(ctrl2.channel_key, "mice")

    def test_numeric_keys_not_intercepted_in_settings_or_search(self):
        app, ctrl, _renderer, _screen = make_app()
        before = ctrl.channel_key
        app.home_open = True
        app.handle_key(ord("g"))  # open Home? ensure state
        # Open settings via Home app selection directly.
        app.home_open = True
        app.home_settings_open = True
        app.home_settings_selected = 0
        page = app.home_settings_page
        app.handle_key(ord("9"))
        self.assertIsNone(app._digit_buffer)
        self.assertEqual(ctrl.channel_key, before)
        self.assertEqual(app.home_settings_page, page)
        app.home_settings_open = False
        seen = []
        app.media_detail = SimpleNamespace(
            handle_key=lambda key: (seen.append(key), None)[1],
            tick=lambda dt: None,
            render=lambda frame: None,
            close=lambda: None,
        )
        app.handle_key(ord("7"))
        self.assertEqual(seen, [ord("7")])
        self.assertIsNone(app._digit_buffer)
        self.assertEqual(ctrl.channel_key, before)


if __name__ == "__main__":
    unittest.main()

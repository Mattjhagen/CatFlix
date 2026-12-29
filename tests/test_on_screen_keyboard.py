"""Remote-first search keyboard behavior for Cinema and the shared component."""

from __future__ import annotations

import curses
import dataclasses
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from cinema import synthetic_movies
from cinema_browser import CinemaBrowser
from engine import Frame, HeadlessRenderer
from on_screen_keyboard import OnScreenKeyboard
from tests.test_cinema import make_app, temp_service
from tests.test_cli import FakeScreen


class OnScreenKeyboardTests(unittest.TestCase):
    def _move_to_action(self, keyboard: OnScreenKeyboard, action_index: int = 0) -> None:
        while keyboard.focus_row < len(keyboard._rows_with_actions()) - 1:
            keyboard.handle_key(curses.KEY_DOWN)
        while keyboard.focus_col > action_index:
            keyboard.handle_key(curses.KEY_LEFT)
        while keyboard.focus_col < action_index:
            keyboard.handle_key(curses.KEY_RIGHT)

    def test_ok_selects_focused_key_and_search_requires_search_action(self) -> None:
        keyboard = OnScreenKeyboard("ON DEMAND SEARCH")
        keyboard.open()
        self.assertEqual(keyboard.handle_key(10), "char")
        self.assertEqual(keyboard.capture(), "q")
        self.assertTrue(keyboard.active)
        self._move_to_action(keyboard)
        self.assertEqual(keyboard._focus_key(), "SUBMIT")
        self.assertEqual(keyboard.handle_key(10), "submit")
        self.assertFalse(keyboard.active)

    def test_remote_caps_numbers_symbols_and_rendered_controls(self) -> None:
        keyboard = OnScreenKeyboard("MOVIE SEARCH")
        keyboard.open()
        # Move to CAPS, toggle uppercase, then select Q.
        for _ in range(3):
            keyboard.handle_key(curses.KEY_DOWN)
        keyboard.handle_key(curses.KEY_RIGHT)
        self.assertEqual(keyboard._focus_key(), "CAPS")
        keyboard.handle_key(10)
        self.assertTrue(keyboard.shift)
        keyboard.handle_key(10)
        self.assertEqual(keyboard.capture(), "Q")
        # The same remote path toggles back to lowercase.
        for _ in range(3):
            keyboard.handle_key(curses.KEY_DOWN)
        keyboard.handle_key(curses.KEY_RIGHT)
        keyboard.handle_key(10)
        keyboard.handle_key(10)
        self.assertEqual(keyboard.capture(), "Qq")

        # SYMBOLS opens digits and the complete printable punctuation rows.
        for _ in range(3):
            keyboard.handle_key(curses.KEY_DOWN)
        keyboard.handle_key(curses.KEY_LEFT)
        keyboard.handle_key(10)
        self.assertEqual(keyboard.layout, "numbers")
        keyboard.handle_key(10)  # 1
        keyboard.handle_key(curses.KEY_DOWN)
        keyboard.handle_key(10)  # !
        self.assertTrue(keyboard.capture().endswith("1!"))

        frame = Frame(80, 30)
        keyboard.render(frame)
        text = frame.to_text()
        self.assertIn("123", text)
        self.assertIn("CAPS", text)
        self.assertIn("CLEAR", text)
        self.assertIn("SEARCH", text)
        self.assertIn("CANCEL", text)

    def test_backspace_edits_and_escape_cancels(self) -> None:
        keyboard = OnScreenKeyboard()
        keyboard.open("abc")
        keyboard.handle_key(curses.KEY_BACKSPACE)
        self.assertEqual(keyboard.capture(), "ab")
        self.assertEqual(keyboard.handle_key(27), "cancel")

    def test_remote_space_backspace_and_clear_actions(self) -> None:
        keyboard = OnScreenKeyboard()
        keyboard.open("cat")
        for _ in range(3):
            keyboard.handle_key(curses.KEY_DOWN)
        keyboard.handle_key(curses.KEY_RIGHT)
        keyboard.handle_key(curses.KEY_RIGHT)
        self.assertEqual(keyboard._focus_key(), "SPACE")
        keyboard.handle_key(10)
        self.assertEqual(keyboard.capture(), "cat ")
        keyboard.handle_key(curses.KEY_RIGHT)
        self.assertEqual(keyboard._focus_key(), "BACK")
        keyboard.handle_key(10)
        self.assertEqual(keyboard.capture(), "cat")
        keyboard.handle_key(curses.KEY_RIGHT)
        self.assertEqual(keyboard._focus_key(), "CLEAR")
        keyboard.handle_key(10)
        self.assertEqual(keyboard.capture(), "")


class CinemaSearchKeyboardIntegrationTests(unittest.TestCase):
    @staticmethod
    def _submit_search(browser: CinemaBrowser) -> None:
        assert browser.on_screen_keyboard is not None
        for _ in range(len(browser.on_screen_keyboard._rows_with_actions()) - 1):
            browser.handle_key(curses.KEY_DOWN)
        browser.handle_key(10)

    def test_on_demand_movie_search_uses_keyboard_and_search_action(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = temp_service(td)
            browser = CinemaBrowser(service)
            browser.open()
            browser.selected = 2
            browser.handle_key(ord("/"))
            self.assertTrue(browser.search_editing)
            self.assertEqual(browser.on_screen_keyboard.title, "ON DEMAND SEARCH")
            for ch in "tram":
                browser.handle_key(ord(ch))
            browser.handle_key(curses.KEY_DOWN)
            browser.handle_key(10)
            self.assertTrue(browser.search_editing)
            self.assertEqual(browser.query, "trama")
            # Search selection is an explicit keyboard action, not any Enter.
            browser.handle_key(curses.KEY_BACKSPACE)
            self.assertEqual(browser.query, "tram")
            self._submit_search(browser)
            self.assertFalse(browser.search_editing)
            self.assertEqual(browser.section, "search")
            self.assertEqual([item.movie_id for item in browser.items()], ["synthetic-tram"])

    def test_series_search_is_scoped_and_cancel_restores_selection(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = temp_service(td)
            film = synthetic_movies()[0]
            episode = dataclasses.replace(
                film, movie_id="episode-moon", title="Glass Horizon",
                media_kind="episode", series="Moon Files", season=2, episode=3,
            )
            service._movies = [film, episode]
            browser = CinemaBrowser(service)
            browser.open()
            browser._set_section("series")
            browser.selected = 0
            browser.scroll = 0
            browser.handle_key(ord("/"))
            self.assertEqual(browser.on_screen_keyboard.title, "TV SERIES SEARCH")
            for ch in "moon":
                browser.handle_key(ord(ch))
            self._submit_search(browser)
            self.assertEqual([item.movie_id for item in browser.items()], ["episode-moon"])

            browser._set_section("all")
            browser.selected = 1
            browser.scroll = 1
            browser.handle_key(ord("/"))
            for ch in "unused":
                browser.handle_key(ord(ch))
            browser.handle_key(27)
            self.assertEqual(browser.section, "all")
            self.assertEqual(browser.selected, 1)
            self.assertEqual(browser.scroll, 1)
            self.assertFalse(browser.search_editing)

    def test_app_search_suppresses_numeric_channel_tuning(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = temp_service(td)
            app = make_app(start="mice", service=service)[0]
            app.open_cinema_browser()
            app.handle_key(ord("/"))
            app.handle_key(ord("3"))
            self.assertEqual(app.cinema_browser.query, "3")
            self.assertIsNone(app._digit_buffer)
            self.assertEqual(app.controller.channel_key, "mice")
            app.handle_key(27)
            app.close_cinema_browser()
            app.controller.close()

    def test_cinema_search_owns_q_and_browser_closes_before_app_quit(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = temp_service(td)
            app = make_app(start="mice", service=service)[0]
            app.open_cinema_browser()
            app.handle_key(ord("/"))
            app.handle_key(ord("q"))
            self.assertTrue(app.running)
            self.assertTrue(app.cinema_browser.search_editing)
            self.assertEqual(app.cinema_browser.query, "q")
            app.handle_key(27)
            self.assertFalse(app.cinema_browser.search_editing)
            app.handle_key(ord("q"))
            self.assertIsNone(app.cinema_browser)
            self.assertTrue(app.running)
            app.controller.close()

    def test_spotlight_one_axis_can_reach_caps_symbols_and_search(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            browser = CinemaBrowser(temp_service(td))
            browser.open()
            browser.handle_key(ord("/"))
            keyboard = browser.on_screen_keyboard
            self.assertIsNotNone(keyboard)
            # Spotlight Middle/Bottom provide one-axis back/next.  Traversing
            # the flattened keyboard keeps every action remotely reachable.
            for _ in range(200):
                if keyboard._focus_key() == "CAPS":
                    break
                browser.handle_spotlight("next")
            self.assertEqual(keyboard._focus_key(), "CAPS")
            browser.handle_spotlight("pointer_single")
            self.assertTrue(keyboard.shift)
            for _ in range(200):
                if keyboard._focus_key() == "SYMBOLS":
                    break
                browser.handle_spotlight("next")
            self.assertEqual(keyboard._focus_key(), "SYMBOLS")
            browser.handle_spotlight("pointer_single")
            self.assertEqual(keyboard.layout, "numbers")
            for _ in range(200):
                if keyboard._focus_key() == "SUBMIT":
                    break
                browser.handle_spotlight("next")
            self.assertEqual(keyboard._focus_key(), "SUBMIT")
            browser.handle_spotlight("pointer_single")
            self.assertFalse(browser.search_editing)


if __name__ == "__main__":
    unittest.main()

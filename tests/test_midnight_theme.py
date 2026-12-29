"""Tests for the centralized Midnight design system and palette contract."""

from __future__ import annotations

import curses
from unittest import mock
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import theme
from engine import (
    CursesRenderer,
    DEFAULT,
    GUIDE,
    GUIDE_CYAN,
    GUIDE_DIM,
    GUIDE_GOLD,
    GUIDE_RED,
    INFO_BG,
    INFO_DIM,
    INFO_GOLD,
    INFO_HIGHLIGHT,
    INFO_WHITE,
    NAVY,
    NAVY_CYAN,
    NAVY_DIM,
    NAVY_GOLD,
    NAVY_RED,
    SELECT_BAR,
    STYLE_SPECS,
    style_background,
)
from sprites import STYLE_COUNT


class MidnightTokenTests(unittest.TestCase):
    def test_named_palette_hex_values_and_rgb(self) -> None:
        self.assertEqual(theme.OBSIDIAN, "#0D0D0F")
        self.assertEqual(theme.GRAPHITE, "#19191C")
        self.assertEqual(theme.PROGRAM_TILE, "#28282B")
        self.assertEqual(theme.IVORY, "#F4F4F5")
        self.assertEqual(theme.SECONDARY, "#A3A3A7")
        self.assertEqual(theme.AMBER, "#E4B35B")
        self.assertEqual(theme.GLACIER, "#83B5DE")
        self.assertEqual(theme.SAGE, "#83C9A0")
        self.assertEqual(theme.hex_to_rgb(theme.OBSIDIAN), (13, 13, 15))
        self.assertEqual(theme.hex_to_rgb(theme.AMBER), (228, 179, 91))
        self.assertEqual(theme.hex_to_rgb(theme.GLACIER), (131, 181, 222))
        self.assertEqual(theme.hex_to_rgb("zz"), (0, 0, 0))

    def test_ansi_fallbacks_never_map_blue_or_graphite_to_blue(self) -> None:
        self.assertEqual(theme.ANSI_FALLBACK["obsidian"], curses.COLOR_BLACK)
        self.assertEqual(theme.ANSI_FALLBACK["graphite"], curses.COLOR_BLACK)
        self.assertEqual(theme.ANSI_FALLBACK["ivory"], curses.COLOR_WHITE)
        self.assertEqual(theme.ANSI_FALLBACK["amber"], curses.COLOR_YELLOW)
        self.assertEqual(theme.ANSI_FALLBACK["glacier"], curses.COLOR_CYAN)
        self.assertEqual(theme.ANSI_FALLBACK["sage"], curses.COLOR_GREEN)
        for token in theme.ANSI_FALLBACK:
            self.assertNotEqual(theme.ansi_color(token), curses.COLOR_BLUE)
            self.assertNotEqual(theme.ansi_color(token, bright=True, colors=16), curses.COLOR_BLUE)
        self.assertEqual(theme.ansi_color("glacier", bright=True, colors=16), curses.COLOR_CYAN + 8)
        self.assertEqual(theme.ansi_color("amber", bright=False, colors=8), curses.COLOR_YELLOW)

    def test_all_styles_use_centralized_midnight_specs(self) -> None:
        self.assertEqual(STYLE_COUNT, len(STYLE_SPECS))
        self.assertEqual(set(STYLE_SPECS), set(range(STYLE_COUNT)))
        for style, spec in STYLE_SPECS.items():
            with self.subTest(style=style):
                self.assertEqual(len(spec), 5)
                self.assertNotEqual(style_background(style), curses.COLOR_BLUE)
                self.assertIn(style_background(style), (curses.COLOR_BLACK, curses.COLOR_YELLOW))
                token = theme.style_token(style)
                self.assertIn(token, theme.TOKENS)
                self.assertTrue(theme.style_hex(style).startswith("#"))
                self.assertIn(theme.style_background_token(style), ("obsidian", "amber"))
        # Only the two selection/highlight bars use an Amber background.
        amber_bars = {style for style in STYLE_SPECS if style_background(style) == curses.COLOR_YELLOW}
        self.assertEqual(amber_bars, {SELECT_BAR, INFO_HIGHLIGHT})
        self.assertEqual(theme.style_background_token(INFO_HIGHLIGHT), "amber")
        self.assertEqual(theme.style_background_token(GUIDE), "obsidian")
        self.assertEqual(theme.style_background_token(DEFAULT), "obsidian")

    def test_legacy_palette_names_now_use_midnight_tokens(self) -> None:
        for style in (NAVY, NAVY_GOLD, NAVY_CYAN, NAVY_DIM, NAVY_RED,
                      INFO_BG, INFO_GOLD, INFO_WHITE, INFO_DIM, INFO_HIGHLIGHT,
                      GUIDE, GUIDE_GOLD, GUIDE_CYAN, GUIDE_DIM, GUIDE_RED,
                      SELECT_BAR):
            with self.subTest(style=style):
                token = theme.style_token(style)
                self.assertIn(token, ("ivory", "amber", "secondary", "glacier", "sage", "alert"))
                if style not in (SELECT_BAR, INFO_HIGHLIGHT):
                    self.assertEqual(style_background(style), curses.COLOR_BLACK)
        self.assertEqual(theme.style_token(GUIDE), "ivory")
        self.assertEqual(theme.style_token(GUIDE_GOLD), "amber")
        self.assertEqual(theme.style_token(GUIDE_CYAN), "ivory")
        self.assertEqual(theme.style_token(GUIDE_DIM), "secondary")
        self.assertEqual(theme.style_token(SELECT_BAR), "amber")

    def test_amber_bars_emit_obsidian_text_on_amber(self) -> None:
        # Regression: amber token used as foreground produced invisible
        # amber-on-amber selected rows in the real terminal.
        self.assertEqual(theme.style_foreground_token(SELECT_BAR), "obsidian")
        self.assertEqual(theme.style_foreground_token(INFO_HIGHLIGHT), "obsidian")
        self.assertEqual(theme.style_foreground_token(DEFAULT), "ivory")
        self.assertEqual(theme.style_hex(SELECT_BAR), theme.OBSIDIAN)
        renderer = CursesRenderer.__new__(CursesRenderer)
        renderer.attrs = {i: 0 for i in range(theme.STYLE_COUNT)}
        with mock.patch.object(curses, "has_colors", return_value=True), \
             mock.patch.object(curses, "start_color"), \
             mock.patch.object(curses, "COLORS", 8, create=True), \
             mock.patch.object(curses, "init_pair") as init_pair:
            renderer._init_colors(True)
        pairs = {call.args[0]: call.args[1:] for call in init_pair.call_args_list}
        for style in (SELECT_BAR, INFO_HIGHLIGHT):
            self.assertEqual(pairs[style + 1], (curses.COLOR_BLACK, curses.COLOR_YELLOW))
        self.assertEqual(pairs[DEFAULT + 1], (curses.COLOR_WHITE, curses.COLOR_BLACK))


if __name__ == "__main__":
    unittest.main()

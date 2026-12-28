"""Regression tests for the true-black playback background standard."""

from __future__ import annotations

import curses
import os
import random
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import catflix
import story
from channels import AMBIENT_ALL_KEYS, manual_channel_keys
from engine import (
    DEFAULT,
    DIM,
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
    Frame,
    ShowController,
)
from tests.test_battery import _snap

PLAYBACK_STYLES = (
    DEFAULT, NAVY, NAVY_GOLD, NAVY_CYAN, NAVY_DIM, NAVY_RED,
    INFO_BG, INFO_GOLD, INFO_WHITE, INFO_DIM, INFO_HIGHLIGHT,
)
GUIDE_STYLES = (GUIDE, GUIDE_GOLD, GUIDE_CYAN, GUIDE_DIM, GUIDE_RED, SELECT_BAR)


def _bg(style: int):
    spec = STYLE_SPECS[style]
    return spec[4] if len(spec) > 4 else None


def _fg(style: int):
    return STYLE_SPECS[style][0]


class BlackBackgroundStyleTests(unittest.TestCase):
    def test_playback_palette_uses_black_background_and_bright_foreground(self) -> None:
        for style in PLAYBACK_STYLES:
            if style == INFO_HIGHLIGHT:
                continue  # small gold highlight bar, not a background field
            with self.subTest(style=style):
                self.assertIn(_bg(style), (None, curses.COLOR_BLACK))
                self.assertNotEqual(_fg(style), curses.COLOR_BLACK)
        # Dark blue foreground on black is not used by the playback palette.
        for style in (NAVY, NAVY_GOLD, NAVY_CYAN, NAVY_DIM, NAVY_RED,
                      INFO_BG, INFO_GOLD, INFO_WHITE, INFO_DIM, INFO_HIGHLIGHT, DIM):
            with self.subTest(foreground_style=style):
                self.assertNotEqual(_fg(style), curses.COLOR_BLUE)
        self.assertEqual(_bg(INFO_HIGHLIGHT), curses.COLOR_YELLOW)
        self.assertEqual(_fg(INFO_HIGHLIGHT), curses.COLOR_BLACK)

    def test_guide_keeps_blue_and_gold_background_palette(self) -> None:
        for style in (GUIDE, GUIDE_GOLD, GUIDE_CYAN, GUIDE_DIM, GUIDE_RED):
            with self.subTest(style=style):
                self.assertEqual(_bg(style), curses.COLOR_BLUE)
        self.assertEqual(_bg(SELECT_BAR), curses.COLOR_YELLOW)
        frame = Frame(80, 30)
        catflix.draw_guide(
            frame, 0, "mice", 1.0, now=1766580000.0,
            battery_snapshot=_snap(100),
        )
        self.assertIn(GUIDE, frame.styles)
        self.assertIn(GUIDE_GOLD, frame.styles)
        blue_cells = sum(
            1 for idx, style in enumerate(frame.styles)
            if _bg(style) == curses.COLOR_BLUE
        )
        self.assertGreater(blue_cells, 500, "guide must retain its blue background")


class PlaybackChannelBlackBackgroundTests(unittest.TestCase):
    def _assert_frame_black(self, key: str, frame: Frame) -> None:
        for style in set(frame.styles):
            with self.subTest(key=key, style=style):
                self.assertIn(style, STYLE_SPECS)
                self.assertNotEqual(_bg(style), curses.COLOR_BLUE,
                                    f"{key} still paints a blue background")
                if _bg(style) in (None, curses.COLOR_BLACK):
                    spec = STYLE_SPECS[style]
                    base, bright, bold, _dim = spec[:4]
                    self.assertFalse(
                        base == curses.COLOR_BLUE and not (bright or bold),
                        f"{key} uses dark blue foreground on black",
                    )

    def test_all_channels_use_black_background_at_80x30(self) -> None:
        keys = manual_channel_keys()
        self.assertIn("bible", keys)
        self.assertIn("classics", keys)
        self.assertIn("news", keys)
        self.assertIn("dailybrief", keys)
        self.assertIn("tasks", keys)
        self.assertIn("customerinfo", keys)
        for ambient_key in AMBIENT_ALL_KEYS:
            self.assertIn(ambient_key, keys)
        for key in keys:
            with self.subTest(key=key):
                ctrl = ShowController(
                    80, 30, ascii_only=True, rng=random.Random(7),
                    start_channel=key,
                )
                frame = Frame(80, 30, True)
                for dt in (0.2, 0.6, 1.4):
                    ctrl.update(dt)
                    ctrl.render(frame)
                    self.assertGreater(frame.nonblank(), 0)
                    self._assert_frame_black(key, frame)

    def test_story_bubbles_use_high_contrast_text_and_highlight_headers(self) -> None:
        self.assertEqual(story.bubble_header_style("scripture"), SELECT_BAR)
        self.assertEqual(story.bubble_header_style("narration"), SELECT_BAR)
        self.assertEqual(story.bubble_border_style("scripture"), story.NAVY_CYAN)
        placement = story.layout_bubble(
            "Blessed are the peacemakers.",
            kind="scripture",
            speaker_label="JESUS",
            bounds=(0, 0, 60, 12),
        )
        self.assertEqual(placement.text_style, NAVY)
        self.assertEqual(_bg(placement.text_style), None)
        self.assertEqual(_fg(placement.text_style), curses.COLOR_WHITE)
        self.assertEqual(placement.header_style, SELECT_BAR)
        for key in ("bible", "classics"):
            ch = None
            from channels import create_channel

            ch = create_channel(key, 80, 30, ascii_only=True, rng=random.Random(3))
            frame = Frame(80, 30, True)
            rendered = False
            for _ in range(40):
                ch.update(0.5)
                frame.clear()
                ch.draw(frame)
                if NAVY in frame.styles or NAVY_CYAN in frame.styles or NAVY_GOLD in frame.styles:
                    rendered = True
                    self._assert_frame_black(key, frame)
            self.assertTrue(rendered, f"{key} never rendered its story palette")


if __name__ == "__main__":
    unittest.main()

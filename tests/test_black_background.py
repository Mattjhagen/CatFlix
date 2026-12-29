"""Regression tests for the true-black playback background standard."""

from __future__ import annotations

import curses
import os
import random
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import catflix
import story
from channels import AMBIENT_ALL_KEYS, manual_channel_keys
from channels import create_channel
from engine import (
    BLUE,
    BROWN,
    CYAN,
    DEFAULT,
    DIM,
    GREEN,
    MAGENTA,
    ORANGE,
    PINK,
    RED,
    SKY,
    WHITE,
    YELLOW,
    GUIDE,
    GUIDE_BACKGROUND_STYLES,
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
    PLAYBACK_STYLE_FALLBACK,
    SELECT_BAR,
    STYLE_SPECS,
    CursesRenderer,
    Frame,
    ShowController,
    style_background,
)
from tests.test_battery import _snap

PLAYBACK_STYLES = (
    DEFAULT, NAVY, NAVY_GOLD, NAVY_CYAN, NAVY_DIM, NAVY_RED,
    INFO_BG, INFO_GOLD, INFO_WHITE, INFO_DIM, INFO_HIGHLIGHT,
)
GUIDE_STYLES = (GUIDE, GUIDE_GOLD, GUIDE_CYAN, GUIDE_DIM, GUIDE_RED, SELECT_BAR)
AMBIENT_OR_UTILITY = (
    BLUE, CYAN, YELLOW, WHITE, RED, GREEN, MAGENTA, ORANGE, DIM, PINK, SKY, BROWN,
)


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

    def test_every_style_declares_obsidian_background_except_amber_bars(self) -> None:
        for style in STYLE_SPECS:
            if style in (SELECT_BAR, INFO_HIGHLIGHT):
                continue
            with self.subTest(style=style):
                spec = STYLE_SPECS[style]
                self.assertEqual(len(spec), 5, f"style {style} must declare an explicit background")
                self.assertEqual(style_background(style), curses.COLOR_BLACK)
                self.assertNotEqual(style_background(style), curses.COLOR_BLUE)
        for style in (GUIDE, GUIDE_GOLD, GUIDE_CYAN, GUIDE_DIM, GUIDE_RED):
            self.assertEqual(style_background(style), curses.COLOR_BLACK)
        self.assertEqual(style_background(SELECT_BAR), curses.COLOR_YELLOW)
        self.assertEqual(style_background(INFO_HIGHLIGHT), curses.COLOR_YELLOW)
        for style in AMBIENT_OR_UTILITY:
            self.assertEqual(style_background(style), curses.COLOR_BLACK)

    def test_guide_uses_obsidian_and_midnight_accent_palette(self) -> None:
        for style in (GUIDE, GUIDE_GOLD, GUIDE_CYAN, GUIDE_DIM, GUIDE_RED):
            with self.subTest(style=style):
                self.assertEqual(_bg(style), curses.COLOR_BLACK)
        self.assertEqual(_bg(SELECT_BAR), curses.COLOR_YELLOW)
        self.assertEqual(GUIDE_BACKGROUND_STYLES, frozenset({GUIDE, GUIDE_GOLD, GUIDE_CYAN, GUIDE_DIM, GUIDE_RED}))
        self.assertEqual(PLAYBACK_STYLE_FALLBACK[GUIDE], DEFAULT)
        for guide_style, safe_style in PLAYBACK_STYLE_FALLBACK.items():
            self.assertNotEqual(style_background(safe_style), curses.COLOR_BLUE)
        frame = Frame(80, 30)
        catflix.draw_guide(
            frame, 0, "mice", 1.0, now=1766580000.0,
            battery_snapshot=_snap(100),
        )
        self.assertEqual(frame.bg_style, GUIDE)
        self.assertIn(GUIDE, frame.styles)
        self.assertIn(GUIDE_GOLD, frame.styles)
        blue_cells = sum(
            1 for style in frame.styles
            if _bg(style) == curses.COLOR_BLUE
        )
        self.assertEqual(blue_cells, 0, "guide must not paint a blue background")
        amber_cells = sum(
            1 for style in frame.styles
            if _bg(style) == curses.COLOR_YELLOW
        )
        self.assertGreater(amber_cells, 20, "guide must keep amber selection indicators")
        frame.clear()
        self.assertIsNone(frame.bg_style)
        self.assertNotIn(GUIDE, frame.styles)

    def test_renderer_never_maps_guide_blue_onto_playback(self) -> None:
        renderer = CursesRenderer.__new__(CursesRenderer)
        renderer.attrs = {style: 1000 + style for style in STYLE_SPECS}
        for style in GUIDE_BACKGROUND_STYLES:
            fallback = PLAYBACK_STYLE_FALLBACK[style]
            self.assertEqual(
                renderer._attr_for_style(style, allow_guide_background=False),
                renderer.attrs[fallback],
            )
            self.assertEqual(
                renderer._attr_for_style(style, allow_guide_background=True),
                renderer.attrs[style],
            )
            self.assertEqual(
                renderer._background_attr(style, allow_guide_background=False),
                renderer.attrs[fallback],
            )
        self.assertEqual(
            renderer._background_attr(None, allow_guide_background=False),
            renderer.attrs[DEFAULT],
        )
        self.assertEqual(
            renderer._background_attr(GUIDE, allow_guide_background=True),
            renderer.attrs[GUIDE],
        )
        # Gold selection/highlight bars remain intact in both modes.
        self.assertEqual(
            renderer._attr_for_style(SELECT_BAR, allow_guide_background=False),
            renderer.attrs[SELECT_BAR],
        )
        self.assertEqual(
            renderer._background_attr(INFO_HIGHLIGHT, allow_guide_background=False),
            renderer.attrs[INFO_HIGHLIGHT],
        )


class PlaybackChannelBlackBackgroundTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.mkdtemp(prefix="catflix-bg-tests-")
        cls._env_patch = mock.patch.dict(os.environ, {
            "CATFLIX_CINEMA_TEST_SOURCE": "1",
            "CATFLIX_CINEMA_CONFIG": os.path.join(cls._tmp, "no-cinema-config.json"),
            "CATFLIX_CINEMA_STATE_DIR": os.path.join(cls._tmp, "cinema"),
            "CATFLIX_CINEMA_CACHE_DIR": os.path.join(cls._tmp, "cache"),
            "CATFLIX_STATE_FILE": os.path.join(cls._tmp, "state.json"),
            "CATFLIX_LIVE_TEST_SOURCE": "1",
            "CATFLIX_NEWS_OFFLINE": "1",
            "CATFLIX_AVIATION_OFFLINE": "1",
            "CATFLIX_DISABLE_SPOTLIGHT": "1",
            "CATFLIX_DISABLE_BATTERY": "1",
        })
        cls._env_patch.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls._env_patch.stop()
        shutil.rmtree(cls._tmp, ignore_errors=True)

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
                try:
                    frame = Frame(80, 30, True)
                    for dt in (0.2, 0.6, 1.4):
                        ctrl.update(dt)
                        ctrl.render(frame)
                        self.assertGreater(frame.nonblank(), 0)
                        self._assert_frame_black(key, frame)
                finally:
                    ctrl.close()

    def test_all_channels_resize_ascii_and_unicode_frames(self) -> None:
        for key in manual_channel_keys():
            for w, h in ((40, 12), (80, 30), (100, 32)):
                for ascii_only in (False, True):
                    with self.subTest(key=key, size=(w, h), ascii_only=ascii_only):
                        ctrl = ShowController(
                            w, h, ascii_only=ascii_only, rng=random.Random(11),
                            start_channel=key,
                        )
                        try:
                            frame = Frame(w, h, ascii_only)
                            for dt in (0.2, 0.9):
                                ctrl.update(dt)
                                ctrl.render(frame)
                            if frame.bg_style is not None:
                                self.assertNotEqual(style_background(frame.bg_style), curses.COLOR_BLUE)
                            self._assert_frame_black(key, frame)
                        finally:
                            ctrl.close()

    def test_dailybrief_all_segments_use_explicit_black_field(self) -> None:
        channel = create_channel("dailybrief", 80, 30, ascii_only=False)
        frame = Frame(80, 30, False)
        seen = set()
        for t in (0.5, 12.5, 24.5, 36.5):
            frame.clear()
            channel.time = t
            channel.draw(frame)
            expected = channel.time % 48.0 // 12.0
            seen.add(int(expected))
            self.assertEqual(frame.bg_style, INFO_BG)
            self.assertGreater(frame.nonblank(), 100)
            self._assert_frame_black("dailybrief", frame)
        self.assertEqual(seen, {0, 1, 2, 3})

    def test_transition_sanitizes_guide_styles_and_resets_background(self) -> None:
        ctrl = ShowController(80, 30, ascii_only=True, rng=random.Random(5), start_channel="mice")
        old = Frame(80, 30, True)
        old.fill(0, 0, 80, 30, "#", GUIDE)
        old.bg_style = GUIDE
        old.put(0, 0, "X", GUIDE_GOLD)
        new = Frame(80, 30, True)
        new.fill(0, 0, 80, 30, ".", NAVY)
        new.bg_style = INFO_BG
        for progress in (0.0, 0.25, 0.5, 0.75, 1.0):
            dst = Frame(80, 30, True)
            ctrl.transition = {"elapsed": progress * 0.4}
            ctrl._blend(old, new, progress, dst)
            self.assertIsNone(dst.bg_style)
            self.assertFalse(
                any(style in GUIDE_BACKGROUND_STYLES for style in dst.styles),
                f"guide style leaked into transition at {progress}",
            )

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
        self.assertIn(_bg(placement.text_style), (None, curses.COLOR_BLACK))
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

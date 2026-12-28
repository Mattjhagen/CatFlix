"""Tests for the MattFlix frame buffer, controller, shuffle, and overlays."""

from __future__ import annotations

import math
import os
import random
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from channels import SCRIPTED_KEYS
from engine import (
    Frame,
    HeadlessRenderer,
    JOKES,
    LASER_COLORS,
    ShowController,
    DEFAULT,
    RED,
    YELLOW,
    WHITE,
)


def advance(controller: ShowController, seconds: float, frame: Frame | None = None, dt: float = 1 / 30) -> None:
    steps = max(1, int(math.ceil(seconds / dt)))
    for _ in range(steps):
        controller.update(dt)
        if frame is not None:
            controller.render(frame)


class FrameTests(unittest.TestCase):
    def test_put_text_clipping_and_copy(self) -> None:
        frame = Frame(12, 3)
        frame.put(-1, 0, "x", RED)
        frame.put(99, 0, "x", RED)
        frame.put(0, 0, "A", YELLOW)
        self.assertEqual(frame.row_text(0)[0], "A")
        end = frame.text(10, 1, "abcdef", WHITE, max_width=5)
        self.assertEqual(end, 12)
        self.assertEqual(frame.row_text(1)[10:12], "ab")
        frame.text_center(2, "hello")
        self.assertEqual(frame.row_text(2).strip(), "hello")

        copy = frame.copy()
        copy.put(0, 0, "Z", WHITE)
        self.assertEqual(frame.row_text(0)[0], "A")
        self.assertEqual(copy.row_text(0)[0], "Z")
        frame.clear()
        self.assertEqual(frame.nonblank(), 0)

    def test_box_and_fill(self) -> None:
        frame = Frame(10, 5)
        frame.box(1, 1, 6, 4, YELLOW, double=False)
        self.assertEqual(frame.chars[1 * 10 + 1], "┌")
        self.assertEqual(frame.chars[1 * 10 + 6], "┐")
        self.assertEqual(frame.chars[4 * 10 + 1], "└")
        self.assertEqual(frame.chars[4 * 10 + 6], "┘")
        frame.fill(0, 0, 2, 2, "x", WHITE)
        self.assertEqual(frame.row_text(0)[:2], "xx")

    def test_ascii_only_frame_maps_unicode(self) -> None:
        frame = Frame(30, 4, ascii_only=True)
        frame.text(0, 0, "★ ● → ╔═╗ ❄ ♥ ≈ ██")
        frame.put(0, 1, "●", YELLOW)
        frame.put(1, 1, "A", YELLOW)
        for ch in frame.chars:
            self.assertLess(ord(ch), 128, repr(ch))
        self.assertIn("█".translate(str.maketrans({"█": "#"})), frame.row_text(0))
        self.assertEqual(frame.row_text(0)[:3], "* O")
        self.assertEqual(frame.row_text(1)[:2], "OA")


class ControllerTests(unittest.TestCase):
    def make(self, key: str = "mice", seed: int = 3, **kwargs) -> ShowController:
        return ShowController(100, 30, rng=random.Random(seed), mode="single", start_channel=key, **kwargs)

    def test_manual_switch_uses_live_wipe_and_completes(self) -> None:
        ctrl = self.make("mice")
        frame = Frame(100, 30)
        advance(ctrl, 0.2, frame)
        self.assertTrue(ctrl.switch_to("birds"))
        self.assertEqual(ctrl.channel_key, "birds")
        self.assertIsNotNone(ctrl.transition)
        ctrl.update(0.2)
        ctrl.render(frame)
        self.assertGreater(frame.nonblank(), 0)
        ctrl.update(0.6)
        self.assertIsNone(ctrl.transition)
        self.assertEqual(ctrl.current.id, "birds")
        self.assertEqual(ctrl.channel_key, "birds")
        self.assertEqual(ctrl.mode, "single")
        ctrl.render(frame)
        self.assertGreater(frame.nonblank(), 0)
        self.assertFalse(ctrl.switch_to("not-a-channel"))

    def test_shuffle_interval_no_repeat_and_random_order(self) -> None:
        ctrl = ShowController(100, 30, rng=random.Random(42), mode="shuffle")
        self.assertGreaterEqual(ctrl.shuffle_interval, 30.0)
        self.assertLessEqual(ctrl.shuffle_interval, 90.0)
        self.assertEqual(ctrl.mode, "shuffle")
        sequence = [ctrl.channel_key]
        for _ in range(24):
            current = ctrl.channel_key
            ctrl.shuffle_interval = 0.05
            ctrl.shuffle_elapsed = 0.0
            ctrl.update(0.06)
            self.assertIsNotNone(ctrl.transition)
            nxt = ctrl.channel_key
            self.assertNotEqual(nxt, current)
            ctrl.update(0.7)
            self.assertIsNone(ctrl.transition)
            self.assertEqual(ctrl.mode, "shuffle")
            self.assertEqual(ctrl.channel_key, nxt)
            self.assertGreaterEqual(ctrl.shuffle_interval, 30.0)
            self.assertLessEqual(ctrl.shuffle_interval, 90.0)
            sequence.append(nxt)
        self.assertTrue(all(a != b for a, b in zip(sequence, sequence[1:])))
        self.assertGreaterEqual(len(set(sequence)), 5)
        self.assertNotEqual(sequence, (SCRIPTED_KEYS * 4)[: len(sequence)])

    def test_shuffle_rotation_includes_christmas_fireplace(self) -> None:
        self.assertIn("fireplace", SCRIPTED_KEYS)
        ctrl = self.make("mice", seed=4)
        ctrl.enable_shuffle()
        ctrl.update(0.7)
        seen = {ctrl.channel_key}
        for _ in range(80):
            ctrl.shuffle_interval = 0.05
            ctrl.shuffle_elapsed = 0.0
            ctrl.update(0.06)
            ctrl.update(0.7)
            seen.add(ctrl.channel_key)
        self.assertIn("fireplace", seen)
        self.assertTrue(seen.issubset(set(SCRIPTED_KEYS)))

    def test_previously_banner_respects_jokes_ui_and_cat_mode(self) -> None:
        ctrl = ShowController(100, 30, rng=random.Random(5), mode="single", start_channel="mice", jokes=True, ui_visible=True)
        ctrl.mode = "shuffle"
        ctrl.shuffle_interval = 0.05
        ctrl.shuffle_elapsed = 0.0
        ctrl.update(0.06)
        ctrl.update(0.7)
        self.assertIn(ctrl.joke_text, JOKES)
        self.assertGreater(ctrl.joke_timer, 0)

        ctrl.set_ui_visible(False)
        ctrl.shuffle_interval = 0.05
        ctrl.shuffle_elapsed = 0.0
        ctrl.update(0.06)
        ctrl.update(0.7)
        self.assertIsNone(ctrl.joke_text)

        quiet = ShowController(100, 30, rng=random.Random(5), mode="shuffle", jokes=False, ui_visible=True)
        quiet.shuffle_interval = 0.05
        quiet.shuffle_elapsed = 0.0
        quiet.update(0.06)
        quiet.update(0.7)
        self.assertIsNone(quiet.joke_text)

    def test_switch_during_transition_and_resize(self) -> None:
        ctrl = self.make("mice")
        frame = Frame(100, 30)
        advance(ctrl, 0.15, frame)
        ctrl.switch_to("aquarium")
        ctrl.update(0.1)
        ctrl.switch_to("laser")
        self.assertEqual(ctrl.channel_key, "laser")
        ctrl.resize(64, 20)
        self.assertEqual(ctrl.frame.w, 64)
        frame = Frame(64, 20)
        ctrl.render(frame)
        self.assertEqual((frame.w, frame.h), (64, 20))
        self.assertGreater(frame.nonblank(), 0)
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "laser")
        self.assertEqual(ctrl.current.w, 64)
        ctrl.resize(6, 3)
        tiny = Frame(6, 3)
        advance(ctrl, 0.2, tiny)
        self.assertEqual((tiny.w, tiny.h), (6, 3))

    def test_spawn_controls_reach_limits_without_errors(self) -> None:
        # Birds has no native mice/bugs/fish list, so every visitor uses ExtraLayer.
        ctrl = self.make("birds", seed=8)
        channel = ctrl.current
        assert channel is not None
        frame = Frame(100, 30)
        self.assertEqual(ctrl.add_bugs(4), 4)
        self.assertEqual(ctrl.add_mice(5), 5)
        self.assertEqual(ctrl.add_fish(4), 4)
        self.assertEqual(channel.extras.count("bug"), 4)
        self.assertEqual(channel.extras.count("mouse"), 5)
        self.assertEqual(channel.extras.count("fish"), 4)
        ctrl.add_bugs(60)
        ctrl.add_mice(80)
        ctrl.add_fish(60)
        self.assertEqual(channel.extras.count("bug"), channel.extras.LIMITS["bug"])
        self.assertEqual(channel.extras.count("mouse"), channel.extras.LIMITS["mouse"])
        self.assertEqual(channel.extras.count("fish"), channel.extras.LIMITS["fish"])
        self.assertLessEqual(channel.extras.count(), channel.extras.MAX_TOTAL)
        advance(ctrl, 1.0, frame)
        self.assertGreater(frame.nonblank(), 0)

    def test_laser_toggle_colours_and_channel_handover(self) -> None:
        ctrl = self.make("mice")
        frame = Frame(100, 30)
        advance(ctrl, 0.1, frame)
        self.assertFalse(ctrl.laser_active)
        self.assertTrue(ctrl.toggle_laser())
        self.assertTrue(ctrl.laser_active)
        advance(ctrl, 0.5, frame)
        self.assertGreater(frame.nonblank(), 0)
        seen = []
        for _ in range(len(LASER_COLORS)):
            seen.append(ctrl.cycle_laser_color())
        self.assertEqual(set(seen), set(LASER_COLORS))
        self.assertEqual(ctrl.set_laser_color("red"), "red")
        self.assertEqual(ctrl.set_laser_color("nonsense"), "red")
        ctrl.switch_to("laser")
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "laser")
        self.assertEqual(ctrl.current.laser_color, "red")
        self.assertTrue(ctrl.laser_active)
        self.assertFalse(ctrl.toggle_laser())
        self.assertFalse(ctrl.laser_active)
        self.assertFalse(ctrl.current.laser_enabled)
        ctrl.set_laser_color("white")
        self.assertEqual(ctrl.current.laser_color, "white")
        self.assertTrue(ctrl.toggle_laser())
        self.assertTrue(ctrl.laser_active)

    def test_easter_eggs_all_three_and_ascii(self) -> None:
        ctrl = self.make("mice", seed=12)
        frame = Frame(100, 30)
        advance(ctrl, 0.1, frame)
        for kind in ("nyan", "ufo", "duck"):
            self.assertEqual(ctrl.trigger_easter_egg(kind), kind)
            self.assertIsNotNone(ctrl.easter.active)
            for _ in range(12):
                ctrl.update(1 / 30)
                ctrl.render(frame)
                self.assertGreater(frame.nonblank(), 0)
            self.assertGreater(frame.nonblank(), 0)
            ctrl.update(ctrl.easter.DURATIONS[kind] + 0.5)
            self.assertIsNone(ctrl.easter.active)

        # Automatic triggers stay disabled by default.
        ctrl.easter.cooldown = 0.01
        ctrl.update(0.02)
        self.assertIsNone(ctrl.easter.active)

        ascii_ctrl = ShowController(80, 24, ascii_only=True, rng=random.Random(3), start_channel="mice")
        ascii_frame = Frame(80, 24, ascii_only=True)
        for kind in ("nyan", "ufo", "duck"):
            ascii_ctrl.trigger_easter_egg(kind)
            for _ in range(15):
                ascii_ctrl.update(1 / 30)
                ascii_ctrl.render(ascii_frame)
                self.assertTrue(all(ord(ch) < 128 for ch in ascii_frame.chars), kind)

    def test_unknown_start_channel_falls_back_and_headless_renderer(self) -> None:
        ctrl = ShowController(60, 20, rng=random.Random(1), start_channel="nope")
        self.assertEqual(ctrl.channel_key, "mice")
        renderer = HeadlessRenderer(60, 20)
        ctrl.render(renderer.frame)
        renderer.present(renderer.frame)
        self.assertEqual(renderer.frames, 1)
        self.assertGreater(renderer.frame.nonblank(), 0)
        renderer.resize(80, 24)
        self.assertEqual((renderer.frame.w, renderer.frame.h), (80, 24))


if __name__ == "__main__":
    unittest.main()

"""Regression tests for global Easter egg isolation."""

from __future__ import annotations

import os
import random
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import catflix
from channels import AMBIENT_ALL_KEYS
from engine import (
    EASTER_EGG_CHANNEL_KEYS,
    Frame,
    HeadlessRenderer,
    ShowController,
)
from tests.test_cli import FakeScreen

NEVER_CHANNEL_KEYS = tuple(dict.fromkeys((
    list(AMBIENT_ALL_KEYS)
    + ["bible", "classics", "news", "vulnwatch", "dailybrief", "tasks", "customerinfo", "space"]
)))


def _controller(key: str, seed: int = 5) -> ShowController:
    return ShowController(
        80, 30, ascii_only=True, rng=random.Random(seed), start_channel=key,
    )


def _render(ctrl: ShowController, frame: Frame, dt: float = 0.2) -> None:
    ctrl.update(dt)
    ctrl.render(frame)


def _make_app(start: str):
    screen = FakeScreen(80, 30)
    renderer = HeadlessRenderer(80, 30)
    app = catflix.MattFlixApp(
        renderer, screen, cat_mode=False, mode="single", start_channel=start,
        duration_seconds=None, fps=12, seed=2,
    )
    return app, app.controller


class EasterEggIsolationTests(unittest.TestCase):
    def test_automatic_easter_eggs_are_disabled_by_default(self) -> None:
        self.assertFalse(_controller("mice").easter.automatic)
        ctrl = _controller("mice")
        ctrl.easter.cooldown = 0.001
        frame = Frame(80, 30, True)
        for _ in range(240):  # four minutes of continuous playback
            _render(ctrl, frame, 1.0)
        self.assertIsNone(ctrl.easter.active)

    def test_manual_eggs_allowed_on_entertainment_and_arcade_only(self) -> None:
        for key in sorted(EASTER_EGG_CHANNEL_KEYS):
            with self.subTest(key=key):
                self.assertNotIn(key, NEVER_CHANNEL_KEYS)
                ctrl = _controller(key)
                frame = Frame(80, 30, True)
                for kind in ("nyan", "ufo", "duck"):
                    self.assertEqual(ctrl.trigger_easter_egg(kind), kind)
                    self.assertIsNotNone(ctrl.easter.active)
                    for _ in range(8):
                        _render(ctrl, frame, 0.1)
                        self.assertGreater(frame.nonblank(), 0)
                    ctrl.easter.cancel()
                    self.assertIsNone(ctrl.easter.active)

    def test_manual_eggs_rejected_on_protected_channels(self) -> None:
        for key in NEVER_CHANNEL_KEYS:
            with self.subTest(key=key):
                ctrl = _controller(key)
                frame = Frame(80, 30, True)
                for kind in ("nyan", "ufo", "duck"):
                    self.assertIsNone(ctrl.trigger_easter_egg(kind))
                    self.assertIsNone(ctrl.easter.active)
                    _render(ctrl, frame, 0.2)
                    self.assertIsNone(ctrl.easter.active)
                # Even explicit automatic mode cannot spawn on protected channels.
                ctrl.easter.automatic = True
                ctrl.easter.cooldown = 0.001
                for _ in range(120):  # three minutes at 1.5 s steps
                    _render(ctrl, frame, 1.5)
                self.assertIsNone(ctrl.easter.active)

    def test_channel_switch_clears_active_sprites_and_pending_timers(self) -> None:
        ctrl = _controller("mice")
        ctrl.easter.automatic = True
        ctrl.easter.cooldown = 0.001
        self.assertEqual(ctrl.trigger_easter_egg("ufo"), "ufo")
        self.assertIsNotNone(ctrl.easter.active)
        self.assertTrue(ctrl.start_transition("bible"))
        self.assertIsNone(ctrl.easter.active)
        self.assertGreaterEqual(ctrl.easter.cooldown, 35.0)
        frame = Frame(80, 30, True)
        for _ in range(60):
            _render(ctrl, frame, 0.25)
            self.assertIsNone(ctrl.easter.active)
        self.assertEqual(ctrl.channel_key, "bible")

        # Switching from one allowed channel to another also clears the overlay.
        ctrl = _controller("mice")
        self.assertEqual(ctrl.trigger_easter_egg("duck"), "duck")
        self.assertIsNotNone(ctrl.easter.active)
        self.assertTrue(ctrl.start_transition("arcade"))
        self.assertIsNone(ctrl.easter.active)
        ctrl.update(0.8)
        self.assertEqual(ctrl.channel_key, "arcade")
        self.assertIsNone(ctrl.easter.active)

        # Switching from an allowed channel to an ambient channel clears it too.
        self.assertEqual(ctrl.trigger_easter_egg("nyan"), "nyan")
        self.assertTrue(ctrl.start_transition("rainy_night"))
        self.assertIsNone(ctrl.easter.active)

    def test_unwanted_overlays_do_not_reappear_over_extended_playback(self) -> None:
        frame = Frame(80, 30, True)
        for key in ("mice", "arcade", "fireplace", "rainy_night", "bible", "classics",
                    "news", "vulnwatch", "dailybrief", "tasks", "customerinfo"):
            with self.subTest(key=key):
                ctrl = _controller(key)
                ctrl.easter.cooldown = 0.001
                for step in range(240):  # ten minutes at 2.5 s steps
                    ctrl.update(2.5)
                    self.assertIsNone(ctrl.easter.active)
                    if step % 60 == 0:
                        ctrl.render(frame)
                        self.assertGreater(frame.nonblank(), 0)

    def test_lowercase_e_key_respects_channel_isolation(self) -> None:
        app, ctrl = _make_app("bible")
        app.handle_key(ord("e"))
        self.assertIsNone(ctrl.easter.active)
        self.assertIn("not available", (app.toast_text or "").lower())

        app, ctrl = _make_app("rainy_night")
        app.handle_key(ord("e"))
        self.assertIsNone(ctrl.easter.active)

        app, ctrl = _make_app("arcade")
        app.handle_key(ord("e"))
        self.assertIsNotNone(ctrl.easter.active)
        self.assertIn("Easter egg", app.toast_text or "")


if __name__ == "__main__":
    unittest.main()

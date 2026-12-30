"""CLI, screens, controls, and real pseudo-terminal tests for MattFlix."""

from __future__ import annotations

import contextlib
import curses
import io
import os
import pty
import random
import re
import select
import struct
import subprocess
import sys
import termios
import time
import unittest
import fcntl
from typing import List, Optional, Sequence, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import catflix
from channels import CHANNELS, MENU_ITEMS, SCRIPTED_KEYS
from engine import (
    Frame,
    HeadlessRenderer,
    ShowController,
    YELLOW,
)

CATFLIX_PY = os.path.join(ROOT, "catflix.py")


class FakeScreen:
    def __init__(self, w: int = 100, h: int = 30) -> None:
        self.w, self.h = w, h
        self.keys: List[int] = []

    def getmaxyx(self) -> Tuple[int, int]:
        return self.h, self.w

    def getch(self) -> int:
        return self.keys.pop(0) if self.keys else -1

    def timeout(self, _ms: int) -> None:
        pass

    def keypad(self, _flag: bool) -> None:
        pass


def _parse_bad(argv: Sequence[str]) -> int:
    with contextlib.redirect_stderr(io.StringIO()):
        try:
            catflix.parse_args(list(argv))
        except SystemExit as exc:
            return int(exc.code or 0)
    return 0


class ParserTests(unittest.TestCase):
    def test_defaults_and_channel_aliases(self) -> None:
        args = catflix.parse_args([])
        self.assertIsNone(args.channel_key)
        self.assertFalse(args.cat_mode)
        self.assertFalse(args.ascii)
        self.assertIsNone(args.duration)
        self.assertIsNone(args.fps)
        self.assertEqual(catflix.resolve_performance(args), ("eco", 12))
        self.assertEqual(args.laser_color, "blue")
        self.assertEqual(catflix.parse_args(["--channel", "mouse"]).channel_key, "mice")
        self.assertEqual(catflix.parse_args(["--channel", "snow"]).channel_key, "winter")
        self.assertEqual(catflix.parse_args(["--channel", "fish"]).channel_key, "aquarium")
        self.assertEqual(catflix.parse_args(["--channel", "fish tank"]).channel_key, "aquarium")
        self.assertEqual(catflix.parse_args(["--channel", "2"]).channel_key, "aquarium")
        self.assertEqual(catflix.parse_args(["--channel", "3"]).channel_key, "birds")
        self.assertEqual(catflix.parse_args(["--channel", "5"]).channel_key, "space")
        self.assertEqual(catflix.parse_args(["--channel", "space cats"]).channel_key, "space")
        self.assertEqual(catflix.parse_args(["--channel", "fireplace"]).channel_key, "fireplace")
        self.assertEqual(catflix.parse_args(["--channel", "fire"]).channel_key, "fireplace")
        self.assertEqual(catflix.parse_args(["--channel", "6"]).channel_key, "fireplace")
        self.assertEqual(catflix.parse_args(["--channel", "7"]).channel_key, "laser")
        self.assertEqual(catflix.parse_args(["--channel", "8"]).channel_key, "winter")
        self.assertEqual(catflix.parse_args(["--channel", "9"]).channel_key, "city")
        self.assertEqual(catflix.parse_args(["--channel", "10"]).channel_key, "rainforest")
        self.assertEqual(catflix.parse_args(["--channel", "11"]).channel_key, "deepsea")
        self.assertEqual(catflix.parse_args(["--channel", "12"]).channel_key, "farm")
        self.assertEqual(catflix.parse_args(["--channel", "13"]).channel_key, "maze")
        self.assertEqual(catflix.parse_args(["--channel", "14"]).channel_key, "haunted")
        self.assertEqual(catflix.parse_args(["--channel", "15"]).channel_key, "dinosaur")
        self.assertEqual(catflix.parse_args(["--channel", "16"]).channel_key, "duckpond")
        self.assertEqual(catflix.parse_args(["--channel", "17"]).channel_key, "arcade")
        self.assertEqual(catflix.parse_args(["--channel", "18"]).channel_key, "news")
        self.assertEqual(catflix.parse_args(["--channel", "news"]).channel_key, "news")
        self.assertEqual(catflix.parse_args(["--channel", "rainforest"]).channel_key, "rainforest")
        self.assertEqual(catflix.parse_args(["--channel", "deep sea"]).channel_key, "deepsea")
        self.assertEqual(catflix.parse_args(["--channel", "farm life"]).channel_key, "farm")
        self.assertEqual(catflix.parse_args(["--channel", "mouse maze"]).channel_key, "maze")
        self.assertEqual(catflix.parse_args(["--channel", "haunted house"]).channel_key, "haunted")
        self.assertEqual(catflix.parse_args(["--channel", "dinosaur world"]).channel_key, "dinosaur")
        self.assertEqual(catflix.parse_args(["--channel", "duck pond"]).channel_key, "duckpond")
        self.assertEqual(catflix.parse_args(["--channel", "catflix arcade"]).channel_key, "arcade")
        self.assertEqual(catflix.parse_args(["--channel", "shuffle"]).channel_key, "shuffle")
        self.assertEqual(catflix.parse_args(["-c", "laser", "--fps", "24", "--ascii"]).fps, 24)
        self.assertEqual(catflix.parse_args(["--laser-color", "red"]).laser_color, "red")

    def test_performance_profiles_and_fps_precedence(self) -> None:
        self.assertEqual(catflix.resolve_performance(catflix.parse_args([])), ("eco", 12))
        self.assertEqual(catflix.resolve_performance(catflix.parse_args(["--eco"])), ("eco", 12))
        self.assertEqual(catflix.resolve_performance(catflix.parse_args(["--mode", "eco"])), ("eco", 12))
        self.assertEqual(catflix.resolve_performance(catflix.parse_args(["--mode", "balanced"])), ("balanced", 20))
        self.assertEqual(catflix.resolve_performance(catflix.parse_args(["--mode", "smooth"])), ("smooth", 30))
        self.assertEqual(catflix.resolve_performance(catflix.parse_args(["--mode", "smooth", "--fps", "12"])), ("custom", 12))
        self.assertEqual(catflix.resolve_performance(catflix.parse_args(["--mode", "eco", "--fps", "30"])), ("custom", 30))
        self.assertEqual(catflix.resolve_performance(catflix.parse_args(["--eco", "--fps", "25"])), ("custom", 25))
        self.assertEqual(catflix.next_performance("eco"), ("balanced", 20))
        self.assertEqual(catflix.next_performance("balanced"), ("smooth", 30))
        self.assertEqual(catflix.next_performance("smooth"), ("eco", 12))
        self.assertEqual(catflix.next_performance("custom"), ("eco", 12))
        self.assertEqual(_parse_bad(["--mode", "turbo"]), 2)

    def test_invalid_arguments_are_rejected(self) -> None:
        for argv in (
            ["--channel", "nope"],
            ["--fps", "0"],
            ["--fps", "61"],
            ["--fps", "abc"],
            ["--duration", "-1"],
            ["--duration", "nan"],
            ["--duration", "inf"],
            ["--laser-color", "green"],
        ):
            with self.subTest(argv=argv):
                self.assertNotEqual(_parse_bad(argv), 0)

    def test_resolve_session_durations_and_modes(self) -> None:
        self.assertEqual(catflix.resolve_session(catflix.parse_args(["--cat-mode"])), ("shuffle", None, 900.0))
        self.assertEqual(
            catflix.resolve_session(catflix.parse_args(["--cat-mode", "--channel", "aquarium"])),
            ("shuffle", "aquarium", 900.0),
        )
        self.assertEqual(
            catflix.resolve_session(catflix.parse_args(["--cat-mode", "--duration", "30"])),
            ("shuffle", None, 1800.0),
        )
        self.assertEqual(
            catflix.resolve_session(catflix.parse_args(["--cat-mode", "--duration", "0"])),
            ("shuffle", None, None),
        )
        self.assertEqual(catflix.resolve_session(catflix.parse_args([])), ("single", None, None))
        self.assertEqual(
            catflix.resolve_session(catflix.parse_args(["--duration", "2.5"])),
            ("single", None, 150.0),
        )
        self.assertEqual(
            catflix.resolve_session(catflix.parse_args(["--channel", "shuffle"])),
            ("shuffle", None, None),
        )
        self.assertEqual(
            catflix.resolve_session(catflix.parse_args(["--channel", "laser", "--duration", "0"])),
            ("single", "laser", None),
        )
        self.assertEqual(
            catflix.resolve_session(catflix.parse_args(["--channel", "5"])),
            ("single", "space", None),
        )

    def test_list_channels_and_version(self) -> None:
        text = catflix.list_channels_text()
        for item in CHANNELS:
            self.assertIn(item["name"], text)
            self.assertIn(item["key"], text)
        proc = subprocess.run(
            [sys.executable, CATFLIX_PY, "--list-channels"], cwd=ROOT, capture_output=True, text=True, timeout=20
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("Mouse Hunt", proc.stdout)
        self.assertIn("Cozy Fireplace", proc.stdout)
        self.assertIn("MattFlix Shuffle", proc.stdout)
        self.assertIn("MattFlix News Network", proc.stdout)
        version = subprocess.run(
            [sys.executable, CATFLIX_PY, "--version"], cwd=ROOT, capture_output=True, text=True, timeout=20
        )
        self.assertEqual(version.returncode, 0)
        self.assertIn("MattFlix", version.stdout)

    def test_non_tty_refuses_cleanly(self) -> None:
        proc = subprocess.run(
            [sys.executable, CATFLIX_PY, "--channel", "mice", "--no-logo"],
            cwd=ROOT, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20,
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("interactive terminal", proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)


class ScreenDrawingTests(unittest.TestCase):
    def test_logo_draws_at_all_sizes_and_animates(self) -> None:
        for ascii_only in (False, True):
            for w, h in ((120, 40), (100, 30), (80, 24), (40, 12), (20, 7), (8, 3)):
                early = Frame(w, h, ascii_only)
                late = Frame(w, h, ascii_only)
                catflix.draw_logo(early, 0.1, 2.6, ascii_only)
                catflix.draw_logo(late, 2.5, 2.6, ascii_only)
                self.assertGreater(early.nonblank(), 0)
                self.assertGreater(late.nonblank(), 0)
                self.assertNotEqual(early.to_text(), late.to_text())
                if ascii_only:
                    self.assertTrue(all(ord(ch) < 128 for ch in late.chars))
        full = Frame(110, 36)
        catflix.draw_logo(full, 2.5, 2.6)
        text = full.to_text()
        self.assertIn("TERMINAL ENTERTAINMENT", text)
        self.assertIn("press any key to skip", text)

    def test_retro_tv_menu_lists_every_channel_and_marks_selection(self) -> None:
        for selected, item in enumerate(CHANNELS):
            frame = Frame(100, 30)
            catflix.draw_channel_menu(frame, selected, 1.7)
            text = frame.to_text()
            self.assertIn("CHANNELS", text)
            self.assertIn("Q QUIT", text)
            # The list scrolls, so the selected channel is always visible.
            self.assertIn("► " + item["number"].rjust(2) + " " + item["name"].upper(), text)
        # Shuffle is a non-numbered row at the end of the menu.
        frame = Frame(100, 30)
        catflix.draw_channel_menu(frame, len(MENU_ITEMS) - 1, 1.7)
        text = frame.to_text()
        self.assertIn("MATTFLIX SHUFFLE", text)
        self.assertIn("S MATTFLIX SHUFFLE", text)
        ascii_frame = Frame(100, 30, ascii_only=True)
        catflix.draw_channel_menu(ascii_frame, 7, 2.3, ascii_only=True)
        self.assertTrue(all(ord(ch) < 128 for ch in ascii_frame.chars))

    def test_menu_compact_and_tiny_layouts(self) -> None:
        for w, h in ((70, 21), (50, 16), (40, 12), (30, 9), (20, 7), (12, 4), (6, 2)):
            for selected in (0, 3, 5, 7, 9):
                frame = Frame(w, h)
                catflix.draw_channel_menu(frame, selected, 0.8)
                self.assertGreater(frame.nonblank(), 0, (w, h, selected))
                if w >= 40 and h >= 12:
                    self.assertIn(CHANNELS[selected]["name"].upper(), frame.to_text())

    def test_hud_banner_toast_and_pause(self) -> None:
        ctrl = ShowController(100, 30, rng=random.Random(1), mode="single", start_channel="mice")
        frame = Frame(100, 30)
        ctrl.update(0.1)
        ctrl.render(frame)
        catflix.draw_hud(frame, ctrl, False, 1.25, 754.0)
        text = frame.to_text()
        for expected in (
            "MATTFLIX", "CH 01 · Mouse Hunt", "● LIVE · Mouse Hunt", "PURR MODE ENABLED",
            "SPEED 1.25x", "LEFT 12:34", "LASER OFF", "Q QUIT",
        ):
            self.assertIn(expected, text)
        # The channel title is in the upper-right corner and live/mode captions
        # sit on the bottom row.
        self.assertIn("CH 01 · Mouse Hunt", frame.row_text(0))
        self.assertIn("LIVE · Mouse Hunt", frame.row_text(29))
        self.assertIn("PURR MODE ENABLED", frame.row_text(29))

        ctrl.joke_text = "the red dot got away. Again."
        ctrl.joke_timer = 2.0
        catflix.draw_hud(frame, ctrl, False, 1.25, 754.0)
        text = frame.to_text()
        self.assertIn("Previously on MattFlix...", text)
        self.assertIn("the red dot got away.", text)

        ctrl.joke_timer = 0.0
        catflix.draw_hud(frame, ctrl, True, 1.25, 754.0)
        self.assertIn("PAUSED", frame.to_text())
        catflix.draw_toast(frame, "+4 fish!")
        self.assertIn("+4 fish!", frame.to_text())

        ascii_frame = Frame(80, 24, ascii_only=True)
        ctrl.render(ascii_frame)
        catflix.draw_hud(ascii_frame, ctrl, True, 1.0, None)
        self.assertTrue(all(ord(ch) < 128 for ch in ascii_frame.chars))

    def test_christmas_fireplace_hud_shows_special_branding(self) -> None:
        ctrl = ShowController(100, 30, rng=random.Random(4), mode="single", start_channel="fireplace")
        ctrl.update(0.7)
        frame = Frame(100, 30)
        ctrl.render(frame)
        catflix.draw_hud(frame, ctrl, False, 1.0, 900.0)
        text = frame.to_text()
        for expected in (
            "MATTFLIX",
            "CH 06 · Cozy Fireplace",
            "LIVE · Cozy Fireplace",
            "COZY MODE ENABLED",
        ):
            self.assertIn(expected, text)
        self.assertIn("CH 06 · Cozy Fireplace", frame.row_text(0))
        self.assertIn("LIVE · Cozy Fireplace", frame.row_text(29))
        self.assertIn("COZY MODE ENABLED", frame.row_text(29))
        # Narrower terminals keep the channel caption and drop the rest cleanly.
        narrow = ShowController(64, 22, rng=random.Random(4), mode="single", start_channel="fireplace")
        narrow.update(0.7)
        narrow_frame = Frame(64, 22)
        narrow.render(narrow_frame)
        catflix.draw_hud(narrow_frame, narrow, False, 1.0, None)
        narrow_text = narrow_frame.to_text()
        self.assertIn("CH 06 · Cozy Fireplace", narrow_text)
        self.assertIn("LIVE · Cozy Fireplace", narrow_text)
        self.assertIn("COZY MODE ENABLED", narrow_text)


class AppControlTests(unittest.TestCase):
    def test_key_controls_in_normal_mode(self) -> None:
        screen = FakeScreen(100, 30)
        renderer = HeadlessRenderer(100, 30)
        app = catflix.MattFlixApp(
            renderer, screen, cat_mode=False, mode="single", start_channel="mice",
            duration_seconds=None, fps=30, seed=2,
        )
        ctrl = app.controller
        frame = renderer.frame
        ctrl.update(0.1)
        frame.clear()
        app.render(frame)
        self.assertIn("MATTFLIX", frame.to_text())

        app.handle_key(ord("+"))
        self.assertAlmostEqual(app.speed, 1.25)
        app.handle_key(ord("+"))
        self.assertAlmostEqual(app.speed, 1.5)
        app.handle_key(ord("-"))
        self.assertAlmostEqual(app.speed, 1.25)
        for _ in range(20):
            app.handle_key(ord("-"))
        self.assertAlmostEqual(app.speed, 0.25)
        for _ in range(30):
            app.handle_key(ord("="))
        self.assertAlmostEqual(app.speed, 4.0)

        app.handle_key(ord(" "))
        self.assertTrue(app.paused)
        app.handle_key(ord(" "))
        self.assertFalse(app.paused)

        channel = ctrl.current
        assert channel is not None
        app.handle_key(ord("b"))
        self.assertEqual(channel.extras.count("bug"), 4)
        mice_before = len(channel.mice)
        app.handle_key(ord("m"))
        self.assertGreaterEqual(len(channel.mice), mice_before + 5)
        app.handle_key(ord("f"))
        self.assertEqual(channel.extras.count("fish"), 4)
        frame.clear()
        app.render(frame)
        self.assertIn("+4 fish!", frame.to_text())

        app.handle_key(ord("l"))
        self.assertTrue(ctrl.laser_active)
        app.handle_key(ord("c"))
        self.assertEqual(ctrl.laser_color, "yellow")
        app.handle_key(ord("l"))
        self.assertFalse(ctrl.laser_active)

        app.handle_key(ord("h"))
        self.assertFalse(app.ui_visible)
        self.assertFalse(ctrl.ui_visible)
        frame.clear()
        app.render(frame)
        self.assertNotIn("MATTFLIX", frame.to_text())
        app.handle_key(ord("h"))
        self.assertTrue(app.ui_visible)
        self.assertTrue(ctrl.ui_visible)

        app.handle_key(ord("e"))
        self.assertIsNotNone(ctrl.easter.active)

        app.handle_key(ord("6"))
        app.handle_key(10)
        self.assertEqual(app.toast_text, "Tuned to Cozy Fireplace")
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "fireplace")
        self.assertEqual(ctrl.current.id, "fireplace")
        frame.clear()
        app.render(frame)
        self.assertIn("CH 06 · Cozy Fireplace", frame.to_text())

        app.handle_key(ord("s"))
        self.assertTrue(ctrl.in_shuffle)
        self.assertNotEqual(ctrl.channel_key, "mice")
        app.handle_key(ord("1"))
        app.resolve_pending_digit(force=True)
        self.assertFalse(ctrl.in_shuffle)
        self.assertEqual(ctrl.channel_key, "mice")
        ctrl.update(0.7)
        self.assertEqual(ctrl.current.id, "mice")

        screen.w, screen.h = 76, 22
        self.assertTrue(app.handle_resize())
        self.assertFalse(app.handle_resize())
        self.assertEqual((renderer.w, renderer.h), (76, 22))
        self.assertEqual((ctrl.w, ctrl.h), (76, 22))
        frame = renderer.frame
        frame.clear()
        app.render(frame)
        self.assertGreater(frame.nonblank(), 0)

        app.handle_key(ord("q"))
        self.assertFalse(app.running)

    def test_arrow_keys_cycle_channels(self) -> None:
        screen = FakeScreen(100, 30)
        renderer = HeadlessRenderer(100, 30)
        app = catflix.MattFlixApp(
            renderer, screen, cat_mode=False, mode="single", start_channel="mice",
            duration_seconds=None, fps=30, seed=2,
        )
        ctrl = app.controller
        # Up/Down switch channels during playback.
        app.handle_key(curses.KEY_DOWN)
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "aquarium")
        self.assertEqual(ctrl.current.name, "Fish Tank")
        self.assertEqual(app.toast_text, "Tuned to Fish Tank")
        app.handle_key(curses.KEY_DOWN)
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "birds")
        app.handle_key(curses.KEY_UP)
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "aquarium")
        app.handle_key(curses.KEY_UP)
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "mice")
        app.handle_key(curses.KEY_UP)
        ctrl.update(0.7)
        # CH 00 precedes CH 01 in manual surfing; CH 99 wraps back to CH 00.
        self.assertEqual(ctrl.channel_key, "vulnwatch")
        # Left/Right open the guide instead of switching channels.
        app.handle_key(curses.KEY_LEFT)
        self.assertTrue(app.guide_open)
        frame = renderer.frame
        frame.clear()
        app.render(frame)
        self.assertIn("CHANNEL GUIDE", frame.to_text())
        app.handle_key(27)
        self.assertFalse(app.guide_open)
        self.assertTrue(app.running)
        self.assertEqual(ctrl.channel_key, "vulnwatch")
        app.handle_key(curses.KEY_RIGHT)
        self.assertTrue(app.guide_open)
        app.handle_key(27)
        app.handle_key(ord("q"))

    def test_space_tunes_all_six_required_channels(self) -> None:
        screen = FakeScreen(100, 30)
        renderer = HeadlessRenderer(100, 30)
        app = catflix.MattFlixApp(
            renderer, screen, cat_mode=False, mode="single", start_channel="mice",
            duration_seconds=None, fps=30, seed=2,
        )
        ctrl = app.controller
        expected = [
            ("1", "mice", "Mouse Hunt"),
            ("2", "aquarium", "Fish Tank"),
            ("3", "birds", "Bird Watch"),
            ("4", "bugs", "Bug Invasion"),
            ("5", "space", "Space Cats"),
            ("6", "fireplace", "Cozy Fireplace"),
        ]
        for key, channel_key, name in expected:
            app.handle_key(ord(key))
            app.resolve_pending_digit(force=True)
            ctrl.update(0.7)
            self.assertEqual(ctrl.channel_key, channel_key)
            self.assertEqual(ctrl.current.name, name)
            self.assertEqual(app.toast_text, "Tuned to " + name)
        app.handle_key(ord("q"))

    def test_escape_and_ctrl_c_quit(self) -> None:
        for key in (27, 3):
            app = catflix.MattFlixApp(
                HeadlessRenderer(80, 24), FakeScreen(80, 24), cat_mode=False, mode="single",
                start_channel="bugs", duration_seconds=None, fps=30, seed=1,
            )
            app.handle_key(key)
            self.assertFalse(app.running)

    def test_cat_mode_has_no_text_and_ignores_h(self) -> None:
        screen = FakeScreen(100, 30)
        renderer = HeadlessRenderer(100, 30)
        app = catflix.MattFlixApp(
            renderer, screen, cat_mode=True, mode="shuffle", start_channel="city",
            duration_seconds=60.0, fps=30, seed=4,
        )
        self.assertFalse(app.ui_visible)
        ctrl = app.controller
        self.assertEqual(ctrl.current.id, "city")
        self.assertTrue(ctrl.in_shuffle)
        app.handle_key(ord("h"))
        self.assertFalse(app.ui_visible)
        self.assertFalse(ctrl.ui_visible)
        app.handle_key(ord(" "))
        self.assertTrue(app.paused)
        channel = ctrl.current
        assert channel is not None
        channel.encounter = None
        self.assertTrue(channel.trigger_encounter())
        ctrl.update(0.1)
        frame = renderer.frame
        frame.clear()
        app.render(frame)
        text = frame.to_text()
        for forbidden in ("MATTFLIX", "SPEED", "PAUSED", "CH 7", "WINTER", "SHUFFLE"):
            self.assertNotIn(forbidden, text)
        self.assertNotIn(channel.encounter["caption"], text)

        app.handle_key(ord("b"))
        self.assertEqual(channel.extras.count("bug"), 4)
        app.handle_key(ord("c"))
        self.assertEqual(ctrl.laser_color, "yellow")
        app.handle_key(ord("6"))
        app.handle_key(10)
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "fireplace")
        app.handle_key(ord("s"))
        self.assertTrue(ctrl.in_shuffle)
        app.handle_key(27)
        self.assertFalse(app.running)


def _restored(output: bytes) -> bool:
    return b"\x1b[?25h" in output or b"\x1b[?1049l" in output or b"\x1b[?12l" in output


def _run_pty(
    args: Sequence[str], sends: Sequence[Tuple[float, bytes]], timeout: float = 12.0, rows: int = 30, cols: int = 100,
    term: Optional[str] = None,
) -> Tuple[int, bytes, bool]:
    """Run the real CLI on a pseudo-terminal, send keys on a schedule, and read ANSI output."""
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
    env = dict(os.environ)
    env.update({
        "TERM": term or "xterm-256color", "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8",
        "CATFLIX_DISABLE_SPOTLIGHT": "1",
        "CATFLIX_DISABLE_BATTERY": "1",
    })

    def _attach_terminal() -> None:
        # Make the child the session leader with this pty as its controlling
        # terminal, so a typed Ctrl+C reaches it just like in a real shell.
        os.setsid()
        fcntl.ioctl(0, termios.TIOCSCTTY, 0)

    proc = subprocess.Popen(
        [sys.executable, CATFLIX_PY, *args], cwd=ROOT, env=env,
        stdin=slave, stdout=slave, stderr=slave, close_fds=True, preexec_fn=_attach_terminal,
    )
    os.close(slave)
    output = bytearray()
    queue = list(sends)
    started = time.monotonic()
    ready_at: Optional[float] = None
    timed_out = False
    next_send_at: Optional[float] = None
    try:
        while True:
            now = time.monotonic()
            if proc.poll() is None and now - started > timeout:
                timed_out = True
                proc.kill()
            if queue and proc.poll() is None and ready_at is not None and now >= (next_send_at or now):
                _, payload = queue.pop(0)
                try:
                    os.write(master, payload)
                except OSError:
                    pass
                next_send_at = ready_at + queue[0][0] if queue else None
            ready, _, _ = select.select([master], [], [], 0.04)
            if ready:
                try:
                    chunk = os.read(master, 65536)
                except OSError:
                    chunk = b""
                if chunk:
                    output.extend(chunk)
                    if ready_at is None:
                        # Start the key schedule only after the child emits its
                        # first output, so slow imports under host load do not
                        # swallow keys (or deliver them before curses starts).
                        ready_at = time.monotonic()
                        next_send_at = ready_at + queue[0][0] if queue else None
            if proc.poll() is not None:
                # Drain any final output after the child exits.
                for _ in range(20):
                    ready, _, _ = select.select([master], [], [], 0.03)
                    if not ready:
                        break
                    try:
                        chunk = os.read(master, 65536)
                    except OSError:
                        break
                    if not chunk:
                        break
                    output.extend(chunk)
                break
    finally:
        try:
            os.close(master)
        except OSError:
            pass
        try:
            proc.wait(timeout=3)
        except Exception:
            proc.kill()
            proc.wait(timeout=3)
    rc = proc.returncode if proc.returncode is not None else -1
    return rc, bytes(output), timed_out


def _can_pty() -> bool:
    if not hasattr(os, "openpty") or not hasattr(pty, "openpty") or not sys.platform.startswith(("linux", "darwin")):
        return False
    try:
        master, slave = pty.openpty()
        os.close(master)
        os.close(slave)
        return True
    except OSError:
        return False


@unittest.skipUnless(_can_pty(), "needs a POSIX pseudo-terminal")
class PtyIntegrationTests(unittest.TestCase):
    def test_channel_keys_and_graceful_quit(self) -> None:
        rc, out, timed_out = _run_pty(
            ["--channel", "mice", "--no-logo", "--fps", "30", "--seed", "1"],
            [(0.8, b"bmflc+-  hhs" + b"6"), (1.8, b"q")],
        )
        self.assertFalse(timed_out, "MattFlix did not exit")
        self.assertEqual(rc, 0)
        self.assertNotIn(b"Traceback", out)
        self.assertGreater(len(out), 500)
        self.assertTrue(_restored(out), "cursor/alternate screen was not restored")

    def test_ctrl_c_restores_the_terminal(self) -> None:
        rc, out, timed_out = _run_pty(
            ["--channel", "aquarium", "--no-logo", "--fps", "30", "--seed", "2"],
            [(0.8, b"\x03")],
        )
        self.assertFalse(timed_out)
        self.assertIn(rc, (0, 130, -2))
        self.assertNotIn(b"Traceback", out)
        self.assertTrue(_restored(out), "cursor/alternate screen was not restored after Ctrl+C")

    def test_cat_mode_auto_exits_silently_without_ui_text(self) -> None:
        rc, out, timed_out = _run_pty(
            ["--cat-mode", "--duration", "0.02", "--fps", "20", "--seed", "3"], []
        )
        self.assertFalse(timed_out)
        self.assertEqual(rc, 0, out[-500:])
        self.assertNotIn(b"Traceback", out)
        self.assertGreater(len(out), 200)
        for forbidden in (b"MATTFLIX", b"Mouse Hunt", b"PAUSED", b"SPEED", b"Q QUIT"):
            self.assertNotIn(forbidden, out)
        self.assertTrue(_restored(out), "cursor/alternate screen was not restored")

    def test_default_logo_then_home_guide_then_escape(self) -> None:
        # Enter skips the logo, Enter opens Watch TV (full guide), Esc closes the
        # guide to playback, and Q exits cleanly.
        rc, out, timed_out = _run_pty(
            ["--fps", "30"],
            [(0.6, b"\r"), (1.2, b"\r"), (2.2, b"\x1b"), (2.8, b"q")],
            timeout=12.0,
        )
        self.assertFalse(timed_out)
        self.assertEqual(rc, 0, out[-500:])
        self.assertNotIn(b"Traceback", out)
        self.assertIn(b"MATTFLIX", out)
        self.assertIn(b"HOME", out)
        self.assertIn(b"WATCH TV", out)
        self.assertIn(b"CHANNEL GUIDE", out)
        self.assertTrue(_restored(out))

    def test_ascii_laser_mode_runs(self) -> None:
        rc, out, timed_out = _run_pty(
            ["--channel", "laser", "--no-logo", "--ascii", "--fps", "20", "--laser-color", "red"],
            [(0.7, b"llc"), (1.2, b"q")],
        )
        self.assertFalse(timed_out)
        self.assertEqual(rc, 0, out[-500:])
        self.assertNotIn(b"Traceback", out)
        self.assertTrue(_restored(out))

    def test_christmas_fireplace_option_and_key_six(self) -> None:
        rc, out, timed_out = _run_pty(
            ["--channel", "fireplace", "--no-logo", "--fps", "20", "--seed", "4"],
            [(1.0, b"q")],
        )
        self.assertFalse(timed_out)
        self.assertEqual(rc, 0, out[-500:])
        self.assertNotIn(b"Traceback", out)
        clean = re.sub(rb"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\([A-Z0-9]|\x1b[=>]", b"", out)
        self.assertIn(b"Cozy Fireplace", clean)
        self.assertIn(b"COZY MODE ENABLED", clean)
        self.assertTrue(_restored(out))

        # Pressing 6 then Enter from another channel tunes to the fireplace.
        rc2, out2, timed_out2 = _run_pty(
            ["--channel", "mice", "--no-logo", "--fps", "20", "--seed", "4"],
            [(0.7, b"6"), (0.9, b"\r"), (2.1, b"q")],
        )
        self.assertFalse(timed_out2)
        self.assertEqual(rc2, 0, out2[-500:])
        self.assertNotIn(b"Traceback", out2)
        clean2 = re.sub(rb"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\([A-Z0-9]|\x1b[=>]", b"", out2)
        # The curses diff renderer only rewrites changed cells, so the full
        # mode caption need not appear as one contiguous byte run; the new
        # words and the Christmas live caption do.
        self.assertIn(b"COZY", clean2)
        self.assertIn(b"LIVE", clean2)
        self.assertIn(b"Cozy Fireplace", clean2)
        self.assertTrue(_restored(out2))


if __name__ == "__main__":
    unittest.main()

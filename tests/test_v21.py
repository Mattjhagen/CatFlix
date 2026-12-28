"""MattFlix v2.1 tests: performance modes, viewport, integration and diagnostics."""

from __future__ import annotations

import curses
import json
import os
import random
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import catflix
from channels import CHANNELS, SCRIPTED_KEYS, create_channel, guide_items
from channels.fireplace import FireplaceChannel
from channels.maze import MazeChannel
from engine import Frame, FramePacer, HeadlessRenderer, ShowController
from tests.test_cli import FakeScreen, _restored, _run_pty

ALL_SIZES = (
    (40, 12), (80, 24), (100, 30), (120, 40),
    (160, 50), (200, 60), (240, 67), (320, 90),
)


def make_app(w: int = 120, h: int = 40, start: str = "mice", **kwargs):
    screen = FakeScreen(w, h)
    renderer = HeadlessRenderer(w, h)
    app = catflix.MattFlixApp(
        renderer, screen, cat_mode=False, mode="single", start_channel=start,
        duration_seconds=None, fps=kwargs.pop("fps", 12), seed=2, **kwargs,
    )
    return app, app.controller, renderer, screen


class PerformanceModeTests(unittest.TestCase):
    def test_e_cycles_profiles_and_lowercase_e_keeps_easter_egg(self) -> None:
        app, _ctrl, renderer, _screen = make_app(120, 40)
        self.assertEqual((app.profile, app.fps), ("eco", 12))
        frame = renderer.frame
        frame.clear()
        app.render(frame)
        self.assertIn("ECO", frame.to_text())
        self.assertIn("12FPS", frame.to_text().replace(" ", ""))

        app.handle_key(ord("E"))
        self.assertEqual((app.profile, app.fps), ("balanced", 20))
        self.assertEqual(app._pacer.fps, 20.0)
        frame.clear()
        app.render(frame)
        self.assertIn("BALANCED", frame.to_text())

        app.handle_key(ord("E"))
        self.assertEqual((app.profile, app.fps), ("smooth", 30))
        self.assertEqual(app._pacer.fps, 30.0)
        frame.clear()
        app.render(frame)
        self.assertIn("SMOOTH", frame.to_text())
        self.assertIsNone(app.controller.easter.active)

        app.handle_key(ord("e"))
        self.assertIsNotNone(app.controller.easter.active)
        self.assertEqual((app.profile, app.fps), ("smooth", 30))
        self.assertNotIn("Performance", app.toast_text or "")

        app.handle_key(ord("E"))
        self.assertEqual((app.profile, app.fps), ("eco", 12))

    def test_hud_diagnostics_shows_measured_fps_and_cpu(self) -> None:
        app, _ctrl, renderer, _screen = make_app(120, 40, hud_diagnostics=True)
        app._measured_fps = 11.8
        app._cpu_percent = 14.0
        frame = renderer.frame
        frame.clear()
        app.render(frame)
        text = frame.to_text()
        self.assertIn("11.8FPS", text)
        self.assertIn("CPU 14%", text)
        app._cpu_percent = 1.0
        app.hud_diagnostics = False
        frame.clear()
        app.render(frame)
        self.assertNotIn("CPU 1%", frame.to_text())

    def test_pacer_sleeps_without_busy_wait_and_counts_drops(self) -> None:
        now = [0.0]
        sleeps = []
        pacer = FramePacer(20.0, time_fn=lambda: now[0], sleep_fn=lambda s: (sleeps.append(s), now.__setitem__(0, now[0] + s)))

        def frame() -> None:
            pacer.wait()

        for _ in range(6):
            now[0] += 0.002  # render work
            frame()
        self.assertEqual(pacer.frames, 6)
        self.assertEqual(pacer.dropped, 0)
        self.assertEqual(len(sleeps), 6)
        self.assertTrue(all(0 < s <= 0.05 for s in sleeps), sleeps)
        self.assertAlmostEqual(pacer.actual_fps, 20.0, delta=0.5)

        # A late frame produces a bounded skip/drop instead of a busy loop.
        pacer2 = FramePacer(10.0, time_fn=lambda: now[0], sleep_fn=lambda s: sleeps.append(s))
        now[0] = 0.0
        pacer2.wait()  # schedules first period
        now[0] += 1.0  # way behind
        pacer2.wait()
        self.assertGreaterEqual(pacer2.dropped, 5)
        pacer2.set_fps(30.0)
        self.assertEqual(pacer2.fps, 30.0)

    def test_animation_is_time_based_not_frame_count_based(self) -> None:
        a = FireplaceChannel(100, 30, rng=random.Random(3))
        b = FireplaceChannel(100, 30, rng=random.Random(3))
        for _ in range(20):
            a.update(0.05)
        for _ in range(50):
            b.update(0.02)
        self.assertAlmostEqual(a.time, 1.0, places=6)
        self.assertAlmostEqual(b.time, 1.0, places=6)
        self.assertEqual(a._ornament_style(a.ornaments[0]), b._ornament_style(b.ornaments[0]))


class ViewportTests(unittest.TestCase):
    def test_logo_menu_guide_render_at_all_sizes(self) -> None:
        for w, h in ALL_SIZES:
            for ascii_only in (False, True):
                with self.subTest(size=(w, h), ascii=ascii_only):
                    frame = Frame(w, h, ascii_only)
                    catflix.draw_logo(frame, 1.0, 2.6, ascii_only)
                    self.assertGreater(frame.nonblank(), 0)
                    frame = Frame(w, h, ascii_only)
                    catflix.draw_channel_menu(frame, 2, 1.2, ascii_only)
                    self.assertGreater(frame.nonblank(), 0)
                    frame = Frame(w, h, ascii_only)
                    catflix.draw_guide(
                        frame, 0, "mice", 1.0, ascii_only=ascii_only,
                        vulnwatch=True, vulnwatch_status="ONLINE", profile_label="ECO 12FPS",
                    )
                    text = frame.to_text()
                    self.assertGreater(frame.nonblank(), 0)
                    self.assertIn("VULNWATCH", text)
                    if ascii_only:
                        self.assertTrue(all(ord(ch) < 128 for ch in frame.chars))

    def test_all_channels_render_inside_viewport_at_all_sizes(self) -> None:
        for key in SCRIPTED_KEYS:
            for w, h in ALL_SIZES:
                with self.subTest(key=key, size=(w, h)):
                    channel = create_channel(key, w, h, rng=random.Random(7))
                    frame = Frame(w, h)
                    for i in range(4):
                        channel.update(0.08)
                        frame.clear()
                        channel.draw(frame)
                    self.assertGreater(frame.nonblank(), 0)
                    self.assertEqual(len(frame.chars), w * h)

    def test_maze_scales_centers_and_stays_in_play_area(self) -> None:
        for w, h in ALL_SIZES:
            with self.subTest(size=(w, h)):
                maze = MazeChannel(w, h, rng=random.Random(11))
                assert isinstance(maze, MazeChannel)
                ox, oy = maze._maze_origin()
                gw = len(maze.grid[0])
                gh = len(maze.grid)
                pixel_w = gw * 2
                left, top, avail_w, avail_h = maze._play_area()
                self.assertGreaterEqual(ox, 0)
                self.assertGreaterEqual(oy, 0)
                self.assertLessEqual(ox + pixel_w, w)
                self.assertLessEqual(oy + gh, h)
                self.assertGreaterEqual(ox, left)
                self.assertGreaterEqual(oy, top)
                self.assertLessEqual(ox + pixel_w, left + avail_w)
                self.assertLessEqual(oy + gh, top + avail_h)
                # Centering within the play area (at most 1 cell rounding).
                self.assertLessEqual(abs((ox - left) - (left + avail_w - (ox + pixel_w))), 2)
                self.assertLessEqual(abs((oy - top) - (top + avail_h - (oy + gh))), 2)
                if (w, h) == (320, 90):
                    self.assertGreaterEqual(pixel_w, int(w * 0.85))
                    self.assertGreaterEqual(gh, int(h * 0.75))
                if (w, h) == (40, 12):
                    self.assertGreaterEqual(oy, 2, "maze must not overlap HUD/label")
                frame = Frame(w, h)
                maze.update(0.1)
                maze.draw(frame)
                self.assertGreater(frame.nonblank(), 0)

    def test_fireplace_layout_contained_and_scaled(self) -> None:
        for w, h in ALL_SIZES:
            with self.subTest(size=(w, h)):
                ch = FireplaceChannel(w, h, rng=random.Random(5))
                assert isinstance(ch, FireplaceChannel)
                frame = Frame(w, h)
                for _ in range(3):
                    ch.update(0.1)
                    frame.clear()
                    ch.draw(frame)
                self.assertGreater(frame.nonblank(), 0)
                if ch.tiny:
                    continue
                fp = ch.fireplace
                self.assertGreaterEqual(fp["x"], 0)
                self.assertLessEqual(fp["x"] + fp["w"], w)
                self.assertGreaterEqual(fp["y"], 0)
                self.assertLessEqual(fp["open_y1"], ch.floor_y)
                self.assertGreaterEqual(fp["open_y0"], fp["y"])
                self.assertGreaterEqual(fp["open_x0"], fp["x"])
                self.assertLessEqual(fp["open_x1"], fp["x"] + fp["w"] - 1)
                if ch.window:
                    win = ch.window
                    self.assertGreaterEqual(win["x"], 0)
                    self.assertLessEqual(win["x"] + win["w"], w)
                    self.assertGreaterEqual(win["y"], 0)
                    self.assertLessEqual(win["y"] + win["h"], h)
                self.assertIsNotNone(ch.tree)
                tree = ch.tree
                self.assertGreaterEqual(tree["cx"] - tree["half"], 0)
                self.assertLessEqual(tree["cx"] + tree["half"], w - 1)
                for present in ch.presents:
                    self.assertGreaterEqual(present["x"], 0)
                    self.assertLessEqual(present["x"] + present["w"], w)
                    self.assertGreaterEqual(present["y"], 0)
                    self.assertLessEqual(present["y"] + present["h"], ch.floor_y)
                if w >= 80 and h >= 24:
                    self.assertIsNotNone(ch.cat)
                    self.assertIsNotNone(ch.presents)
        # Large terminals use more of the room instead of shrinking the scene.
        small = FireplaceChannel(120, 40, rng=random.Random(5))
        large = FireplaceChannel(320, 90, rng=random.Random(5))
        self.assertGreater(large.fireplace["w"], small.fireplace["w"])
        self.assertGreater(large.tree["half"], small.tree["half"])

    def test_hud_rows_and_live_resize_watching_and_guide(self) -> None:
        app, ctrl, renderer, screen = make_app(120, 40, start="fireplace")
        frame = renderer.frame
        frame.clear()
        app.render(frame)
        lines = frame.to_text().splitlines()
        self.assertIn("MATTFLIX", lines[0])
        self.assertIn("LIVE", lines[-1])
        for w, h in ((160, 50), (40, 12), (80, 24), (200, 60)):
            screen.w, screen.h = w, h
            self.assertTrue(app.handle_resize())
            self.assertEqual((renderer.w, renderer.h), (w, h))
            self.assertEqual((ctrl.w, ctrl.h), (w, h))
            self.assertEqual((ctrl.current.w, ctrl.current.h), (w, h))
            frame = renderer.frame
            frame.clear()
            app.render(frame)
            self.assertEqual((frame.w, frame.h), (w, h))
            self.assertIn("LIVE", frame.to_text())
            if not app.guide_open:
                app.open_guide()
            frame.clear()
            app.render(frame)
            self.assertIn("MATTFLIX", frame.to_text())
            screen.w, screen.h = max(30, w - 20), max(10, h - 4)
            self.assertTrue(app.handle_resize())
            frame = renderer.frame
            frame.clear()
            app.render(frame)
            self.assertIn("MATTFLIX", frame.to_text())
            app.close_guide()
            screen.w, screen.h = w, h
            app.handle_resize()

    def test_diagnostics_report_fields_and_no_secret_leak(self) -> None:
        args = catflix.parse_args(["--diagnostics", "--mode", "smooth", "--ascii"])
        env = {
            "TERM": "xterm-256color",
            "COLUMNS": "111",
            "LINES": "33",
            "SSH_CONNECTION": "203.0.113.9 55555 100.66.125.34 22",
            "TMUX": "/tmp/tmux-1000/default,10,0",
            "LANG": "en_US.UTF-8",
        }
        with mock.patch.dict(os.environ, env, clear=False):
            report = catflix._diagnostics_report(args)
        self.assertIn("display diagnostics", report)
        self.assertIn("terminal type (TERM): xterm-256color", report)
        self.assertIn("actual rows/columns:", report)
        self.assertIn("kernel TTY dimensions (TIOCGWINSZ):", report)
        self.assertIn("curses rows/columns:", report)
        self.assertIn("renderer viewport:", report)
        self.assertIn("COLUMNS override: 111", report)
        self.assertIn("LINES override: 33", report)
        self.assertIn("rendering mode: ASCII", report)
        self.assertIn("performance profile: smooth (target 30 FPS", report)
        self.assertIn("SSH session", report)
        self.assertIn("tmux", report)
        self.assertNotIn("203.0.113.9", report)
        self.assertNotIn("/tmp/tmux-1000", report)

        proc = subprocess.run(
            [sys.executable, os.path.join(ROOT, "catflix.py"), "--diagnostics"],
            cwd=ROOT, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("MattFlix", proc.stdout)
        self.assertIn("performance profile: eco (target 12 FPS", proc.stdout)


class VulnWatchAppIntegrationTests(unittest.TestCase):
    def _state_path(self, tmp: str) -> str:
        return os.path.join(tmp, "state.json")

    def test_open_guide_integration_esc_quits_cleanly_and_saves_state(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = self._state_path(tmp)
            state = {"last_channel": "bugs", "last_guide_key": "fireplace"}
            app, ctrl, _renderer, _screen = make_app(
                vulnwatch=True, open_guide=True, start="bugs", state=state, state_path=path,
            )
            self.assertTrue(app.guide_open)
            self.assertEqual(ctrl.channel_key, "bugs")
            self.assertEqual(app.guide_items()[app.guide_selected]["key"], "fireplace")
            # Esc in the guide never requests interactive VulnWatch; it quits.
            app.handle_key(27)
            self.assertFalse(app.return_to_vulnwatch)
            self.assertFalse(app.running)
            self.assertFalse(app.guide_open)

            # Entering from the guide plays a channel; Esc in playback quits cleanly.
            app2, ctrl2, _r2, _s2 = make_app(
                vulnwatch=True, open_guide=True, state={"last_guide_key": "fireplace"}, state_path=path,
            )
            app2.handle_key(10)
            ctrl2.update(0.7)
            self.assertEqual(ctrl2.channel_key, "fireplace")
            self.assertFalse(app2.guide_open)
            app2.handle_key(27)
            self.assertFalse(app2.return_to_vulnwatch)
            self.assertFalse(app2.running)

            # Re-entry preserves guide selection and last watched channel.
            with mock.patch.dict(os.environ, {"CATFLIX_STATE_FILE": path}, clear=False):
                saved = catflix.load_ui_state()
            self.assertEqual(saved.get("last_channel"), "fireplace")
            self.assertEqual(saved.get("last_guide_key"), "fireplace")
            app3, ctrl3, _r3, _s3 = make_app(
                vulnwatch=True, open_guide=True, start=saved["last_channel"],
                state=saved, state_path=path,
            )
            self.assertEqual(ctrl3.channel_key, "fireplace")
            self.assertEqual(app3.guide_items()[app3.guide_selected]["key"], "fireplace")

    def test_escape_in_guide_opened_while_watching_returns_to_channel(self) -> None:
        app, ctrl, _renderer, _screen = make_app(vulnwatch=True, start="bugs")
        app.handle_key(curses.KEY_LEFT)
        self.assertTrue(app.guide_open)
        app.handle_key(curses.KEY_DOWN)
        app.handle_key(27)
        self.assertFalse(app.guide_open)
        self.assertTrue(app.running)
        self.assertFalse(app.return_to_vulnwatch)
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "bugs")

    def test_zero_tunes_readonly_ch00_and_highlights_ch00_in_guide(self) -> None:
        app, ctrl, _renderer, _screen = make_app(vulnwatch=True, start="arcade")
        app.handle_key(ord("0"))
        app.handle_key(10)
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "vulnwatch")
        self.assertFalse(app.return_to_vulnwatch)
        self.assertTrue(app.running)
        app.handle_key(ord("q"))
        app2, _c2, _r2, _s2 = make_app(vulnwatch=True, start="arcade")
        app2.handle_key(curses.KEY_LEFT)
        app2.handle_key(ord("0"))
        app2.handle_key(10)
        self.assertTrue(app2.guide_open)
        self.assertEqual(app2.guide_items()[app2.guide_selected]["key"], "vulnwatch")
        app2.handle_key(10)
        self.assertTrue(app2.return_to_vulnwatch)

    def test_corrupt_state_file_is_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = self._state_path(tmp)
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("{not json")
            with mock.patch.dict(os.environ, {"CATFLIX_STATE_FILE": path}, clear=False):
                self.assertEqual(catflix.load_ui_state(), {})
            catflix.save_ui_state({"last_channel": "bogus", "last_guide_key": "x"}, path)
            with mock.patch.dict(os.environ, {"CATFLIX_STATE_FILE": path}, clear=False):
                self.assertEqual(catflix.load_ui_state(), {})

    def test_resume_last_restores_saved_channel_or_opens_guide(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state_path = os.path.join(tmp, "state.json")
            stats_path = os.path.join(tmp, "stats.json")
            env = {
                "CATFLIX_STATE_FILE": state_path,
                "CATFLIX_STATS_FILE": stats_path,
            }
            # With no saved channel, local startup opens the guide on CH 00.
            with mock.patch.dict(os.environ, env, clear=False):
                rc, out, timed_out = _run_pty(
                    ["--vulnwatch", "--resume-last", "--no-logo", "--mode", "eco"],
                    [(1.2, b"\r")], timeout=10.0,
                )
            self.assertFalse(timed_out)
            self.assertEqual(rc, catflix.INTERACTIVE_REQUEST_EXIT_CODE)
            self.assertIn(b"VulnWatch", out)
            self.assertTrue(_restored(out))
            # With a saved channel, local startup restores it without SSH.
            catflix.save_ui_state({"last_channel": "arcade"}, state_path)
            with mock.patch.dict(os.environ, env, clear=False):
                rc, out, timed_out = _run_pty(
                    ["--vulnwatch", "--resume-last", "--no-logo", "--mode", "eco"],
                    [(1.2, b"q")], timeout=10.0,
                )
            self.assertFalse(timed_out)
            self.assertEqual(rc, 0)
            self.assertNotIn(b"Returning to VulnWatch", out)
            self.assertTrue(_restored(out))
            with open(stats_path, "r", encoding="utf-8") as handle:
                stats = json.load(handle)
            self.assertEqual(stats["last_channel"], "arcade")
            self.assertFalse(stats["return_to_vulnwatch"])

    def test_pty_vulnwatch_esc_quits_and_only_guide_enter_requests_interactive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env = {"CATFLIX_STATE_FILE": os.path.join(tmp, "state.json")}
            with mock.patch.dict(os.environ, env, clear=False):
                rc, out, timed_out = _run_pty(
                    ["--vulnwatch", "--open-guide", "--channel", "bugs", "--no-logo", "--mode", "eco"],
                    [(1.2, b"\x1b")], timeout=10.0,
                )
                self.assertFalse(timed_out)
                self.assertEqual(rc, 0)
                self.assertIn(b"VulnWatch", out)
                self.assertNotIn(b"Returning to VulnWatch", out)
                self.assertTrue(_restored(out))
                rc, out, timed_out = _run_pty(
                    ["--vulnwatch", "--channel", "bugs", "--no-logo", "--mode", "eco"],
                    [(1.2, b"0\r"), (1.8, b"\x1b")], timeout=10.0,
                )
                self.assertFalse(timed_out)
                self.assertEqual(rc, 0)
                self.assertNotIn(b"Returning to VulnWatch", out)
                self.assertTrue(_restored(out))
                # Explicit guide Enter on CH 00 returns the interactive request status.
                rc, out, timed_out = _run_pty(
                    ["--vulnwatch", "--open-guide", "--channel", "bugs", "--no-logo", "--mode", "eco"],
                    [(1.2, b"\r")], timeout=10.0,
                )
                self.assertFalse(timed_out)
                self.assertEqual(rc, catflix.INTERACTIVE_REQUEST_EXIT_CODE)
                self.assertIn(b"Returning to VulnWatch", out)
                self.assertTrue(_restored(out))

    def test_standalone_escape_still_quits_and_zero_tunes_readonly_ch00(self) -> None:
        app, ctrl, _renderer, _screen = make_app(start="bugs")
        app.handle_key(ord("0"))
        app.handle_key(10)
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "vulnwatch")
        self.assertTrue(app.running)
        self.assertFalse(app.return_to_vulnwatch)
        app.handle_key(27)
        self.assertFalse(app.running)
        self.assertFalse(app.return_to_vulnwatch)


if __name__ == "__main__":
    unittest.main()

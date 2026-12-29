"""Regression tests for automatic console display calibration."""

from __future__ import annotations

import curses
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import app_settings
import catflix
import display_geometry as dg
from app_settings import AppSettings, AppSettingsStore, cycle_setting, format_setting
from engine import CursesRenderer, Frame, HeadlessRenderer
from tests.test_cli import FakeScreen


def geometry(cols=128, rows=48, **kwargs):
    return dg.DisplayGeometry(cols=cols, rows=rows, **kwargs)


class DisplayDetectionTests(unittest.TestCase):
    def _patches(self, *, winsize=(80, 30), console=True, fb=(1024, 768),
                 font=(8, 16), resize_ok=True):
        stack = [
            mock.patch.object(dg, "choose_tty_fd", return_value=4),
            mock.patch.object(dg, "tty_name", return_value="/dev/tty4"),
            mock.patch.object(dg, "query_tty_winsize", return_value=winsize),
            mock.patch.object(dg, "is_physical_console", return_value=console),
            mock.patch.object(dg, "read_framebuffer_size", return_value=fb),
            mock.patch.object(dg, "query_font_cell", return_value=font),
            mock.patch.object(dg, "set_tty_winsize", return_value=resize_ok),
        ]
        return stack

    def test_auto_uses_framebuffer_and_font_over_stale_80x30(self) -> None:
        patches = self._patches()
        with patches[0] as choose, patches[1], patches[2], patches[3], patches[4], patches[5], patches[6] as set_size:
            geo = dg.detect_geometry(env={})
        self.assertEqual((geo.cols, geo.rows), (128, 48))
        self.assertEqual(geo.source, "framebuffer")
        self.assertTrue(geo.console)
        self.assertTrue(geo.resized_tty)
        self.assertEqual(geo.framebuffer, (1024, 768))
        self.assertEqual(geo.font_cell, (8, 16))
        set_size.assert_called_once_with(4, 128, 48)
        choose.assert_called()

    def test_refused_tty_resize_keeps_kernel_size_so_output_is_not_corrupted(self) -> None:
        patches = self._patches(resize_ok=False)
        with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6]:
            geo = dg.detect_geometry(env={})
        self.assertEqual((geo.cols, geo.rows), (80, 30))
        self.assertEqual(geo.source, "winsize")
        self.assertFalse(geo.resized_tty)
        self.assertIn("refused", geo.note)

    def test_remote_xrdp_session_keeps_its_own_terminal_size(self) -> None:
        patches = self._patches(winsize=(120, 40), console=False)
        with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6] as set_size:
            geo = dg.detect_geometry(env={"XRDP_SESSION": "1"})
        self.assertEqual((geo.cols, geo.rows), (120, 40))
        self.assertEqual(geo.source, "winsize")
        self.assertFalse(geo.console)
        set_size.assert_not_called()

    def test_80x30_is_explicit_compatibility_not_default(self) -> None:
        patches = self._patches()
        with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6] as set_size:
            default = dg.detect_geometry(env={}, mode="auto")
        self.assertEqual((default.cols, default.rows), (128, 48))
        set_size.assert_called_once_with(4, 128, 48)
        patches = self._patches(winsize=(128, 48))
        with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6] as set_size:
            explicit = dg.detect_geometry(env={}, mode="80x30")
        self.assertEqual((explicit.cols, explicit.rows), (80, 30))
        self.assertEqual(explicit.source, "80x30-compatible")
        set_size.assert_called_once_with(4, 80, 30)

    def test_cell_size_override_and_framebuffer_parsing(self) -> None:
        self.assertEqual(dg.parse_cell_size("8x16"), (8, 16))
        self.assertIsNone(dg.parse_cell_size("auto"))
        self.assertIsNone(dg.parse_cell_size("bad"))
        self.assertEqual(dg.normalize_geometry_mode("80x30"), "80x30")
        self.assertEqual(dg.normalize_geometry_mode("weird"), "auto")
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "virtual_size")
            with open(path, "w", encoding="ascii") as handle:
                handle.write("1024,768\n")
            self.assertEqual(dg.read_framebuffer_size(path), (1024, 768))
            patches = self._patches(font=(8, 16))
            with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6]:
                geo = dg.detect_geometry(env={}, cell_size="10x20", framebuffer_path=path)
        self.assertEqual((geo.cols, geo.rows), (102, 38))
        self.assertEqual(geo.font_cell, (10, 20))

    def test_missing_font_falls_back_to_winsize_and_report_is_secret_free(self) -> None:
        patches = self._patches(winsize=(100, 30), font=None)
        with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6]:
            geo = dg.detect_geometry(env={})
        self.assertEqual((geo.cols, geo.rows), (100, 30))
        self.assertEqual(geo.source, "winsize")
        report = dg.geometry_report(geo, mode="auto")
        self.assertIn("detected geometry: 100x30 (winsize)", report)
        self.assertIn("display geometry mode: auto", report)
        self.assertIn("tty resized automatically: no", report)
        self.assertNotIn("password", report.lower())


class RendererRedrawTests(unittest.TestCase):
    def test_renderer_resize_and_force_redraw_clear_cached_cells(self) -> None:
        class FakeStd:
            def __init__(self) -> None:
                self.cleared = []

            def getmaxyx(self):
                return (30, 80)

            def nodelay(self, _value):
                pass

            def keypad(self, _value):
                pass

            def bkgd(self, *_args):
                pass

            def clear(self):
                pass

            def addnstr(self, *_args):
                pass

            def noutrefresh(self):
                pass

            def clearok(self, value):
                self.cleared.append(value)

        screen = FakeStd()
        with mock.patch.object(curses, "has_colors", return_value=False), \
             mock.patch.object(curses, "curs_set", return_value=None):
            renderer = CursesRenderer(screen, ascii_only=False, color=False)
        self.assertEqual((renderer.w, renderer.h), (80, 30))
        renderer._prev_chars = ["x"]
        renderer._prev_styles = [0]
        renderer._need_clear = False
        renderer.force_redraw()
        self.assertIsNone(renderer._prev_chars)
        self.assertIsNone(renderer._prev_styles)
        self.assertTrue(renderer._need_clear)
        self.assertIn(True, screen.cleared)
        renderer.resize(128, 48)
        self.assertEqual((renderer.w, renderer.h), (128, 48))
        self.assertEqual((renderer.viewport.width, renderer.viewport.height), (128, 48))
        self.assertTrue(renderer._need_clear)

    def test_headless_redraw_counter(self) -> None:
        renderer = HeadlessRenderer(80, 30)
        renderer.force_redraw()
        renderer.force_redraw()
        self.assertEqual(renderer.force_redraw_count, 2)


class AppCalibrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.settings_path = os.path.join(self.tmp.name, "settings.json")
        self.state_path = os.path.join(self.tmp.name, "state.json")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _make_app(self, probe, w=80, h=30):
        screen = FakeScreen(w, h)
        renderer = HeadlessRenderer(w, h)
        store = AppSettingsStore(self.settings_path)
        app = catflix.MattFlixApp(
            renderer, screen, cat_mode=False, mode="single", start_channel="mice",
            duration_seconds=None, fps=12, seed=2, state_path=self.state_path,
            settings_store=store, display_probe=probe, spotlight_enabled=False,
            battery_enabled=False,
        )
        return app, renderer, screen, store

    def test_startup_calibration_sets_viewport_and_renders_at_detected_size(self) -> None:
        calls = []

        def probe(*, mode="auto", cell_size="auto"):
            calls.append((mode, cell_size))
            return geometry(128, 48, source="framebuffer", framebuffer=(1024, 768), font_cell=(8, 16))

        app, renderer, _screen, _store = self._make_app(probe)
        self.assertEqual(calls[0], ("auto", "auto"))
        self.assertEqual((renderer.w, renderer.h), (128, 48))
        self.assertEqual((app.controller.w, app.controller.h), (128, 48))
        self.assertIsNotNone(app.display_geometry)
        self.assertGreaterEqual(renderer.force_redraw_count, 1)
        frame = Frame(128, 48)
        frame.clear()
        app.render(frame)
        self.assertIn("MATTFLIX", frame.to_text())

    def test_monitor_change_recalibrates_viewport_and_forces_clean_redraw(self) -> None:
        current = {
            "geo": geometry(128, 48, source="framebuffer", framebuffer=(1024, 768), font_cell=(8, 16))
        }

        def probe(*, mode="auto", cell_size="auto"):
            return current["geo"]

        app, renderer, _screen, _store = self._make_app(probe)
        self.assertEqual((renderer.w, renderer.h), (128, 48))
        before = renderer.force_redraw_count
        # Same geometry: no repaint churn.
        self.assertFalse(app.check_display_calibration(force=True))
        self.assertEqual(renderer.force_redraw_count, before)
        # Monitor changed: 1920x1200 with the same 8x16 console font.
        current["geo"] = geometry(
            240, 75, source="framebuffer", framebuffer=(1920, 1200), font_cell=(8, 16)
        )
        self.assertTrue(app.check_display_calibration(force=True))
        self.assertEqual((renderer.w, renderer.h), (240, 75))
        self.assertEqual((app.controller.w, app.controller.h), (240, 75))
        self.assertGreater(renderer.force_redraw_count, before)
        self.assertEqual((app.display_geometry.cols, app.display_geometry.rows), (240, 75))
        self.assertEqual(app.display_geometry.framebuffer, (1920, 1200))


class DisplaySettingsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.settings_path = os.path.join(self.tmp.name, "settings.json")
        self.state_path = os.path.join(self.tmp.name, "state.json")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _make_app(self):
        calls = []

        def probe(*, mode="auto", cell_size="auto"):
            calls.append((mode, cell_size))
            if mode == "80x30":
                return geometry(80, 30, source="80x30-compatible")
            if cell_size == "8x16":
                return geometry(102, 38, source="framebuffer", framebuffer=(1024, 768), font_cell=(10, 20))
            return geometry(128, 48, source="framebuffer", framebuffer=(1024, 768), font_cell=(8, 16))

        screen = FakeScreen(80, 30)
        renderer = HeadlessRenderer(80, 30)
        store = AppSettingsStore(self.settings_path)
        app = catflix.MattFlixApp(
            renderer, screen, cat_mode=False, mode="single", start_channel="mice",
            duration_seconds=None, fps=12, seed=2, state_path=self.state_path,
            settings_store=store, display_probe=probe, spotlight_enabled=False,
            battery_enabled=False,
        )
        return app, renderer, store, calls

    def test_page_is_reachable_and_shows_detected_geometry(self) -> None:
        app, renderer, _store, _calls = self._make_app()
        self.assertEqual((renderer.w, renderer.h), (128, 48))
        app.open_home()
        app.home_selected = next(i for i, item in enumerate(catflix.HOME_APPS) if item["key"] == "settings")
        app.handle_key(10)
        self.assertTrue(app.home_settings_open)
        app._set_settings_page(1)
        app.home_settings_selected = len(catflix.SETTING_ROWS) + 3
        app.handle_key(10)
        self.assertEqual(app.home_settings_page, 5)
        frame = Frame(128, 48)
        frame.clear()
        app.render(frame)
        text = frame.to_text()
        self.assertIn("DISPLAY & CONSOLE", text)
        self.assertIn("CONSOLE GEOMETRY MODE", text)
        self.assertIn("AUTO (DETECTED)", text)
        self.assertIn("1024x768 FRAMEBUFFER", text)
        self.assertIn("8x16 CELL", text)
        self.assertIn("128x48", text)
        self.assertIn("RECALIBRATE DISPLAY NOW", text)
        # Remote/Spotlight navigation works on the display page too.
        app._handle_spotlight_action(type("E", (), {"kind": "next"})())
        self.assertEqual(app.home_settings_selected, 1)
        app._handle_spotlight_action(type("E", (), {"kind": "back"})())
        self.assertEqual(app.home_settings_selected, 0)
        # Escape returns to the Display nav row on page 1.
        app.home_settings_selected = 0
        app.handle_key(27)
        self.assertEqual(app.home_settings_page, 1)
        self.assertEqual(app.home_settings_selected, len(catflix.SETTING_ROWS) + 3)

    def test_mode_and_cell_size_changes_persist_and_recalibrate(self) -> None:
        app, renderer, store, calls = self._make_app()
        app.home_settings_open = True
        app._set_settings_page(5)
        app.home_settings_selected = 0
        app.handle_key(10)
        self.assertEqual(app.app_settings.display_geometry_mode, "80x30")
        self.assertEqual((renderer.w, renderer.h), (80, 30))
        self.assertEqual(calls[-1][0], "80x30")
        self.assertIn("80X30 COMPATIBLE", app.toast_text)
        self.assertEqual(AppSettingsStore(self.settings_path).load().display_geometry_mode, "80x30")
        # Back to automatic detection.
        app.home_settings_selected = 0
        app.handle_key(10)
        self.assertEqual(app.app_settings.display_geometry_mode, "auto")
        self.assertEqual((renderer.w, renderer.h), (128, 48))
        # Cell size override cycles from auto to 8x16 and is passed to the probe.
        app.home_settings_selected = 1
        app.handle_key(10)
        self.assertEqual(app.app_settings.display_cell_size, "8x16")
        self.assertEqual(calls[-1][1], "8x16")
        self.assertEqual((renderer.w, renderer.h), (102, 38))
        self.assertEqual(AppSettingsStore(self.settings_path).load().display_cell_size, "8x16")
        # Recalibrate now forces a clean redraw even when the size is unchanged.
        before = renderer.force_redraw_count
        app.home_settings_selected = 6
        app.handle_key(10)
        self.assertGreater(renderer.force_redraw_count, before)
        self.assertIn("DISPLAY", app.toast_text)

    def test_page1_total_and_tab_cycle_include_display_page(self) -> None:
        app, _renderer, _store, _calls = self._make_app()
        app.home_settings_open = True
        app._set_settings_page(1)
        self.assertEqual(app._home_settings_total(), len(catflix.SETTING_ROWS) + 4)
        app._set_settings_page(5)
        app._handle_home_settings_key(9)
        self.assertEqual(app.home_settings_page, 0)
        # Back nav from page 5 to page 1 is stable.
        app._set_settings_page(5)
        app._apply_display_setting(7)
        self.assertEqual(app.home_settings_page, 1)


class AppSettingsCalibrationTests(unittest.TestCase):
    def test_settings_round_trip_cycle_and_format(self) -> None:
        store = AppSettingsStore()
        raw = {
            "display_geometry_mode": "80x30",
            "display_cell_size": "8x16",
        }
        loaded = AppSettings.from_dict(raw)
        self.assertEqual(loaded.display_geometry_mode, "80x30")
        self.assertEqual(loaded.display_cell_size, "8x16")
        self.assertEqual(format_setting(loaded, "display_geometry_mode"), "80X30 COMPATIBLE")
        self.assertEqual(format_setting(loaded, "display_cell_size"), "8X16")
        cycle_setting(loaded, "display_geometry_mode")
        self.assertEqual(loaded.display_geometry_mode, "auto")
        cycle_setting(loaded, "display_cell_size")
        self.assertEqual(loaded.display_cell_size, "9x16")
        # Invalid saved values fall back to safe automatic defaults.
        bad = AppSettings.from_dict({"display_geometry_mode": "bogus", "display_cell_size": "99x99"})
        self.assertEqual(bad.display_geometry_mode, "auto")
        self.assertEqual(bad.display_cell_size, "auto")
        del store


class DisplayCliTests(unittest.TestCase):
    def test_display_cli_flags_and_env(self) -> None:
        args = catflix.parse_args([
            "--display-mode", "80x30",
            "--display-cell-size", "8x16",
            "--recalibrate-display",
        ])
        self.assertEqual(args.display_mode, "80x30")
        self.assertEqual(args.display_cell_size, "8x16")
        self.assertTrue(args.recalibrate_display)
        with mock.patch.dict(os.environ, {"CATFLIX_DISPLAY_MODE": "80x30",
                                          "CATFLIX_DISPLAY_CELL_SIZE": "9x16"}, clear=False):
            env_args = catflix.parse_args([])
        self.assertEqual(env_args.display_mode, "80x30")
        self.assertEqual(env_args.display_cell_size, "9x16")

    def test_recalibrate_command_and_diagnostics_include_geometry(self) -> None:
        proc = subprocess.run(
            [sys.executable, os.path.join(ROOT, "catflix.py"), "--recalibrate-display"],
            cwd=ROOT, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("display recalibration", proc.stdout)
        self.assertIn("display geometry mode: auto", proc.stdout)
        self.assertIn("detected geometry:", proc.stdout)
        args = catflix.parse_args(["--diagnostics"])
        report = catflix._diagnostics_report(args)
        self.assertIn("display calibration:", report)
        self.assertIn("framebuffer virtual size:", report)
        self.assertIn("console font cell:", report)


if __name__ == "__main__":
    unittest.main()

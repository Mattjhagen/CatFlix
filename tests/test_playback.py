"""Milestone 3 tests: shared playback modes, graphical handoff and cleanup."""

from __future__ import annotations

import curses
import io
import json
import os
import stat
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import catflix
import cinema
import playback
from engine import Frame, HeadlessRenderer, SELECT_BAR, style_background
from live_video import ResolvedSource
from tests.test_cli import FakeScreen


def write_exe(path: str, body: str) -> str:
    target = Path(path)
    target.write_text(body, encoding="utf-8")
    target.chmod(target.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(target)


def local_service(base: str, *, duration: float = 120.0):
    os.makedirs(os.path.join(base, "state"), exist_ok=True)
    path = os.path.join(base, "Test.Reel.2025.mp4")
    Path(path).write_bytes(b"synthetic test media bytes")
    lib = cinema.CinemaLibrary(
        env={}, state_dir=os.path.join(base, "state"),
        cache_dir=os.path.join(base, "cache"),
    )
    service = cinema.CinemaService(lib)
    movie = cinema.MovieEntry(
        movie_id="local-reel", title="Synthetic Test Reel", path=path,
        source="local", extension=".mp4", duration=duration, metadata_known=True,
    )
    service._movies = [movie]
    return service, movie


class FakeSession:
    instances = []
    start_ok = True
    exit_code = None
    position_after = None
    completed = False

    def __init__(self, media, mode, *, availability=None, env=None):
        self.media = media
        self.mode = mode
        self.availability = availability
        self.error = ""
        self.started = False
        self.stopped = False
        self.closed = False
        self.toggle_calls = 0
        self.seek_calls = []
        self.polls = 0
        type(self).instances.append(self)

    def start(self) -> bool:
        if not type(self).start_ok:
            self.error = "FAKE START FAILED"
            return False
        self.started = True
        return True

    def poll(self):
        if not self.started:
            return None
        self.polls += 1
        return type(self).exit_code

    def stop(self, timeout: float = 3.0) -> None:
        self.stopped = True
        if type(self).exit_code is None:
            type(self).exit_code = 0

    def close(self) -> None:
        self.closed = True

    def toggle_pause(self) -> bool:
        self.toggle_calls += 1
        return True

    def seek_relative(self, delta: float) -> float:
        self.seek_calls.append(float(delta))
        return float(self.media.start_position) + float(delta)

    def result(self, *, stopped_by_user=None):
        pos = type(self).position_after
        if pos is None:
            pos = self.media.start_position
        stopped = bool(self.stopped if stopped_by_user is None else stopped_by_user)
        code = type(self).exit_code
        if stopped:
            status = "stopped"
            error = ""
        elif code is not None and code != 0:
            status = "failed"
            error = f"PLAYER EXIT CODE {code}"
        elif code == 0:
            status = "completed" if type(self).completed else "exited"
            error = ""
        else:
            status = "failed"
            error = "PLAYER STILL RUNNING"
        return playback.PlaybackResult(
            status=status, mode=self.mode, position=pos,
            finished=bool(type(self).completed), error=error,
        )


class FakeSpotlight:
    def __init__(self, batches):
        self._batches = list(batches)

    def drain_actions(self):
        if self._batches:
            return list(self._batches.pop(0))
        return []


class FakeLiveChannel:
    def __init__(self, source):
        self.id = "capitol_live"
        self.name = "Capitol Live"
        self.width = 80
        self.height = 30
        self._player = SimpleNamespace(active_source=lambda: source)
        self.suspend_calls = 0
        self.resume_calls = 0

    def suspend(self):
        self.suspend_calls += 1

    def resume(self):
        self.resume_calls += 1

    def handle_key(self, _key):
        return False


def make_app(start="mice", *, service=None, playback_mode=None, env=None,
             socket_dir=None, factory=FakeSession, state_path=None,
             spotlight=None):
    screen = FakeScreen(80, 30)
    renderer = HeadlessRenderer(80, 30)
    app = catflix.MattFlixApp(
        renderer, screen, cat_mode=False, mode="single", start_channel=start,
        duration_seconds=None, fps=12, seed=2, cinema_service=service,
        playback_mode=playback_mode, playback_session_factory=factory,
        player_env=env, player_socket_dir=socket_dir,
        state_path=state_path, spotlight=spotlight,
    )
    app._playback_poll_interval = 0.001
    return app, app.controller, renderer, screen


class AvailabilityTests(unittest.TestCase):
    def test_ascii_is_always_available_without_display(self) -> None:
        avail = playback.detect_player("ascii", env={})
        self.assertTrue(avail.available)
        self.assertEqual(avail.status_label, "READY")

    def test_missing_executable_and_display_are_reported_honestly(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            env = {"PATH": td, "DISPLAY": ":1"}
            vlc = playback.detect_player("vlc", env=env, socket_dir=td)
            self.assertFalse(vlc.available)
            self.assertIn("VLC NOT FOUND", vlc.reason)
            self.assertEqual(vlc.short_reason, "NOT FOUND")
            fake = write_exe(os.path.join(td, "fakevlc"), "#!/bin/sh\nexit 0\n")
            env["CATFLIX_VLC_BIN"] = fake
            # No X socket for DISPLAY=:1 yet.
            no_socket = playback.detect_player("vlc", env=env, socket_dir=td)
            self.assertFalse(no_socket.available)
            self.assertIn("X SOCKET NOT FOUND", no_socket.reason)
            self.assertEqual(no_socket.short_reason, "NO DISPLAY")
            Path(os.path.join(td, "X1")).write_text("", encoding="utf-8")
            ready = playback.detect_player("vlc", env=env, socket_dir=td)
            self.assertTrue(ready.available)
            self.assertEqual(ready.executable, fake)
            self.assertEqual(ready.display, ":1")
            missing_display = playback.detect_player("vlc", env={"CATFLIX_VLC_BIN": fake}, socket_dir=td)
            self.assertFalse(missing_display.available)
            self.assertIn("NO GRAPHICAL SESSION", missing_display.reason)

    def test_root_launch_is_blocked_and_wayland_socket_is_checked(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            fake = write_exe(os.path.join(td, "fakechromium"), "#!/bin/sh\nexit 0\n")
            env = {"CATFLIX_CHROMIUM_BIN": fake, "DISPLAY": ":0"}
            blocked = playback.detect_player("chromium", env=env, socket_dir=td, uid=0)
            self.assertFalse(blocked.available)
            self.assertEqual(blocked.reason, "ROOT LAUNCH BLOCKED")
            Path(os.path.join(td, "X0")).write_text("", encoding="utf-8")
            env = {"CATFLIX_CHROMIUM_BIN": fake, "WAYLAND_DISPLAY": "wayland-1",
                   "XDG_RUNTIME_DIR": td}
            self.assertFalse(playback.detect_player("chromium", env=env, uid=1000).available)
            Path(os.path.join(td, "wayland-1")).write_text("", encoding="utf-8")
            avail = playback.detect_player("chromium", env=env, uid=1000)
            self.assertTrue(avail.available)
            self.assertEqual(avail.display, "wayland:wayland-1")


class CommandTests(unittest.TestCase):
    def test_embedded_mpv_session_uses_widget_and_mutes_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            script = write_exe(os.path.join(td, "fake-mpv"), "#!/bin/sh\nexec sleep 30\n")
            media = playback.PlaybackMedia(
                kind="live", title="Preview", source="https://example.test/live.m3u8",
                is_live=True, channel_key="wildlife_live",
            )
            avail = playback.PlayerAvailability("mpv", True, executable=script, display=":0")
            session = playback.PlaybackSession(
                media, "mpv", availability=avail,
                env={"CATFLIX_PLAYER_TEST_NO_IPC": "1"},
                embed_window_id=4242, muted=True,
            )
            try:
                self.assertTrue(session.start())
                self.assertIn("--wid=4242", session.command)
                self.assertIn("--no-fullscreen", session.command)
                self.assertIn("--mute=yes", session.command)
                self.assertLess(session.command.index("--mute=yes"), session.command.index("--"))
            finally:
                session.stop()
                session.close()

    def test_embedded_session_set_paused_uses_ipc_and_updates_state(self) -> None:
        class FakeIpc:
            def __init__(self) -> None:
                self.commands = []
                self.properties = {}

            def command(self, *args):
                self.commands.append(args)
                return True

            def close(self):
                pass

        media = playback.PlaybackMedia(
            kind="movie", title="Preview", source="/tmp/test.mp4",
            duration=30.0, start_position=8.0,
        )
        avail = playback.PlayerAvailability("mpv", True, executable="/usr/bin/mpv", display=":0")
        session = playback.PlaybackSession(
            media, "mpv", availability=avail,
            env={"CATFLIX_PLAYER_TEST_NO_IPC": "1"}, embed_window_id=4242,
        )
        fake_ipc = FakeIpc()
        session.ipc = fake_ipc
        try:
            self.assertTrue(session.set_paused(True))
            self.assertEqual(fake_ipc.commands[-1], ("set_property", "pause", True))
            self.assertTrue(fake_ipc.properties["pause"])
            self.assertTrue(session.paused())
            self.assertTrue(session.set_paused(False))
            self.assertEqual(fake_ipc.commands[-1], ("set_property", "pause", False))
            self.assertFalse(fake_ipc.properties["pause"])
            self.assertFalse(session.paused())
        finally:
            session.close()

    def test_connect_ipc_retry_returns_false_for_missing_socket(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            media = playback.PlaybackMedia(kind="movie", title="Preview", source="/tmp/test.mp4")
            avail = playback.PlayerAvailability("mpv", True, executable="/usr/bin/mpv", display=":0")
            session = playback.PlaybackSession(
                media, "mpv", availability=avail,
                env={"CATFLIX_PLAYER_TEST_NO_IPC": "1"}, embed_window_id=4242,
            )
            session.ipc_path = os.path.join(td, "missing.sock")
            try:
                self.assertFalse(session.connect_ipc(0.05))
                self.assertIsNone(session.ipc)
            finally:
                session.close()

    def test_stop_removes_ipc_socket_even_without_a_running_process(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            media = playback.PlaybackMedia(kind="movie", title="Preview", source="/tmp/test.mp4")
            avail = playback.PlayerAvailability("mpv", True, executable="/usr/bin/mpv", display=":0")
            session = playback.PlaybackSession(media, "mpv", availability=avail, env={})
            sock = os.path.join(td, "stale.sock")
            Path(sock).write_text("", encoding="utf-8")
            session.ipc_path = sock
            session.proc = None
            session.stop()
            self.assertFalse(Path(sock).exists())

    def test_vlc_command_uses_fullscreen_resume_and_rc_without_shell(self) -> None:
        media = playback.PlaybackMedia(
            kind="movie", title="Reel", source="/tmp/My Reel.mp4",
            start_position=42.6, duration=120.0, movie_id="m",
        )
        avail = playback.PlayerAvailability("vlc", True, executable="/usr/bin/vlc", display=":0")
        cmd = playback.build_command(media, "vlc", avail, env={})
        self.assertEqual(cmd[0], "/usr/bin/vlc")
        self.assertIn("--fullscreen", cmd)
        self.assertIn("--play-and-exit", cmd)
        self.assertIn("--extraintf=rc", cmd)
        self.assertIn("--start-time=43", cmd)
        self.assertEqual(cmd[-1], "/tmp/My Reel.mp4")
        # A live URL is passed directly and has no resume timestamp.
        live = playback.PlaybackMedia(
            kind="live", title="Live", source="https://example.test/live.m3u8",
            browser_source="https://example.test/page", is_live=True,
        )
        live_cmd = playback.build_command(live, "vlc", avail, env={})
        self.assertIn("--network-caching=1000", live_cmd)
        self.assertFalse(any(arg.startswith("--start-time") for arg in live_cmd))
        self.assertEqual(live_cmd[-1], "https://example.test/live.m3u8")

    def test_chromium_command_is_private_kiosk_without_sandbox_escape(self) -> None:
        media = playback.PlaybackMedia(
            kind="movie", title="Reel", source="/tmp/My Reel.mp4",
            browser_source="/tmp/My Reel.mp4", start_position=30.4,
            duration=120.0, movie_id="m",
        )
        avail = playback.PlayerAvailability("chromium", True, executable="/usr/bin/chromium", display=":0")
        with tempfile.TemporaryDirectory() as td:
            env = {"CATFLIX_CHROMIUM_PROFILE_DIR": os.path.join(td, "profile")}
            cmd = playback.build_command(media, "chromium", avail, env=env)
        self.assertEqual(cmd[0], "/usr/bin/chromium")
        self.assertIn("--kiosk", cmd)
        self.assertIn("--start-fullscreen", cmd)
        self.assertNotIn("--no-sandbox", cmd)
        self.assertTrue(any(arg.startswith("--user-data-dir=") and td in arg for arg in cmd))
        app_arg = next(arg for arg in cmd if arg.startswith("--app="))
        self.assertTrue(app_arg.startswith("--app=file://"))
        self.assertTrue(app_arg.endswith("#t=30"))
        live = playback.PlaybackMedia(
            kind="live", title="Live", source="https://example.test/live.m3u8",
            browser_source="https://example.test/live", is_live=True,
        )
        live_cmd = playback.build_command(live, "chromium", avail, env={"CATFLIX_CHROMIUM_PROFILE_DIR": "/tmp/p"})
        self.assertIn("--app=https://example.test/live", live_cmd)


class SessionProcessTests(unittest.TestCase):
    def tearDown(self) -> None:
        pass

    def test_real_fake_process_launch_resume_stop_and_no_orphan(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            args_file = os.path.join(td, "args.txt")
            script = write_exe(
                os.path.join(td, "fake-vlc"),
                "#!/bin/sh\nfor arg in \"$@\"; do printf '%s\\n' \"$arg\"; done > \"$CAPTURE\"\nexec sleep 30\n",
            )
            media = playback.PlaybackMedia(
                kind="movie", title="Reel", source="/tmp/Reel.mp4",
                start_position=10.0, duration=90.0, movie_id="m",
            )
            avail = playback.PlayerAvailability("vlc", True, executable=script, display=":0")
            session = playback.PlaybackSession(
                media, "vlc", availability=avail, env={"CAPTURE": args_file, "PATH": os.environ.get("PATH", "")},
            )
            try:
                self.assertTrue(session.start())
                proc = session.proc
                self.assertIsNotNone(proc)
                self.assertIsNone(session.poll())
                deadline = time.monotonic() + 2.0
                while not os.path.exists(args_file) and time.monotonic() < deadline:
                    time.sleep(0.01)
                lines = Path(args_file).read_text(encoding="utf-8").splitlines()
                self.assertIn("--fullscreen", lines)
                self.assertIn("--start-time=10", lines)
                self.assertIn("/tmp/Reel.mp4", lines)
                time.sleep(0.08)
                self.assertGreater(session.position(), 10.0)
                self.assertLessEqual(session.position(), 90.0)
                # Pause/resume and seek go through the VLC rc stdin.
                self.assertTrue(session.toggle_pause())
                paused_at = session.position()
                time.sleep(0.05)
                self.assertAlmostEqual(session.position(), paused_at, places=2)
                self.assertTrue(session.toggle_pause())
                moved = session.seek_relative(10.0)
                self.assertGreater(moved, paused_at + 9.0)
                session.stop()
                self.assertIsNotNone(proc.poll())
                self.assertIsNotNone(session.poll())
                result = session.result()
                self.assertEqual(result.status, "stopped")
                with self.assertRaises(ProcessLookupError):
                    os.kill(proc.pid, 0)
            finally:
                session.stop()
                session.close()

    def test_nonzero_exit_is_failed_and_start_error_is_clean(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            script = write_exe(os.path.join(td, "fail"), "#!/bin/sh\nexit 7\n")
            media = playback.PlaybackMedia(kind="live", title="Live", source="https://example.test/live", is_live=True)
            avail = playback.PlayerAvailability("vlc", True, executable=script, display=":0")
            session = playback.PlaybackSession(media, "vlc", availability=avail, env={})
            self.assertTrue(session.start())
            deadline = time.monotonic() + 2.0
            while session.poll() is None and time.monotonic() < deadline:
                time.sleep(0.01)
            result = session.result(stopped_by_user=False)
            self.assertEqual(result.status, "failed")
            self.assertIn("EXIT CODE 7", result.error)
            session.close()
            bad = playback.PlaybackSession(
                media, "vlc", availability=avail, env={}, popen=lambda *a, **k: (_ for _ in ()).throw(OSError("boom")),
            )
            self.assertFalse(bad.start())
            self.assertIn("boom", bad.error)
            self.assertEqual(bad.result().status, "failed")
            # Unavailable mode never launches.
            blocked = playback.PlaybackSession(
                media, "vlc", availability=playback.PlayerAvailability("vlc", False, reason="NO GRAPHICAL SESSION"),
            )
            self.assertFalse(blocked.start())
            self.assertIn("NO GRAPHICAL SESSION", blocked.error)
            with mock.patch.object(playback.os, "geteuid", return_value=0):
                as_root = playback.PlaybackSession(media, "vlc", availability=avail, env={})
                self.assertFalse(as_root.start())
                self.assertEqual(as_root.error, "ROOT LAUNCH BLOCKED")


class MovieBrowserIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        FakeSession.instances = []
        FakeSession.start_ok = True
        FakeSession.exit_code = None
        FakeSession.position_after = None
        FakeSession.completed = False

    def _env_and_socket(self, td: str):
        sock_dir = os.path.join(td, "x11")
        os.makedirs(sock_dir, exist_ok=True)
        Path(os.path.join(sock_dir, "X7")).write_text("", encoding="utf-8")
        return {"CATFLIX_VLC_BIN": "/bin/sh", "CATFLIX_CHROMIUM_BIN": "/bin/sh", "DISPLAY": ":7"}, sock_dir

    def test_choose_mode_in_browser_and_play_with_resume_and_restore(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service, movie = local_service(td)
            service.record_progress(movie, 20.0, finished=False, persist=True)
            env, sock_dir = self._env_and_socket(td)
            state_path = os.path.join(td, "ui-state.json")
            spotlight = FakeSpotlight([
                [],  # browser navigation not used
                [],
                [SimpleNamespace(kind="pointer_double")],
            ])
            app, ctrl, renderer, _screen = make_app(
                "mice", service=service, playback_mode="ascii", env=env,
                socket_dir=sock_dir, state_path=state_path, spotlight=spotlight,
            )
            app.open_cinema_browser()
            browser = app.cinema_browser
            browser._set_section("all")
            browser.selected = 0
            browser.selected_movie()
            # P opens the chooser above the browser, retaining its selection.
            app.handle_key(ord("p"))
            self.assertTrue(app.playback_chooser_open)
            frame = Frame(80, 30)
            frame.clear()
            app.render(frame)
            text = frame.to_text()
            self.assertIn("PLAYBACK MODE", text)
            self.assertIn("Native mpv", text)
            self.assertIn("Fullscreen VLC", text)
            self.assertIn("Fullscreen Chromium", text)
            self.assertIn("ASCII Video (Experimental)", text)
            self.assertIn("CURRENT: ASCII Video (Experimental)", text)
            self.assertIn(SELECT_BAR, frame.styles)
            for style in frame.styles:
                self.assertNotEqual(style_background(style), curses.COLOR_BLUE)
            # Up twice to Fullscreen VLC, apply; browser stays open at same selection.
            app.handle_key(curses.KEY_UP)
            app.handle_key(curses.KEY_UP)
            app.handle_key(10)
            self.assertFalse(app.playback_chooser_open)
            self.assertEqual(app.playback_mode, "vlc")
            self.assertEqual(browser.playback_mode, "vlc")
            with mock.patch.object(catflix, "state_file", return_value=state_path):
                self.assertEqual(catflix.load_ui_state().get("playback_mode"), "vlc")
            self.assertIs(app.cinema_browser, browser)
            self.assertEqual(browser.section, "all")
            self.assertEqual(browser.selected, 0)

            # Enter plays through the preferred graphical mode.  Fake session
            # gets the saved resume position and Spotlight double-Top returns.
            FakeSession.position_after = 47.5
            app.handle_key(10)
            self.assertEqual(len(FakeSession.instances), 1)
            session = FakeSession.instances[0]
            self.assertEqual(session.mode, "vlc")
            self.assertEqual(session.media.kind, "movie")
            self.assertEqual(session.media.movie_id, "local-reel")
            self.assertEqual(session.media.start_position, 20.0)
            self.assertTrue(session.closed)
            self.assertTrue(session.stopped)
            # Terminal restored, browser/menu preserved, progress saved.
            self.assertEqual(renderer.terminal_suspend_count, 1)
            self.assertEqual(renderer.terminal_restore_count, 1)
            self.assertFalse(renderer.terminal_suspended)
            self.assertIs(app.cinema_browser, browser)
            self.assertEqual(browser.selected, 0)
            self.assertIn("RETURNED TO MATTFLIX", app.toast_text or "")
            self.assertAlmostEqual(service.state.position(movie.movie_id), 47.5, places=2)
            # Re-render the previous menu after return.
            frame = renderer.frame
            frame.clear()
            app.render(frame)
            self.assertIn("ON-DEMAND MOVIE BROWSER", frame.to_text())
            self.assertIn("PLAYBACK: FULLSCREEN VLC", frame.to_text())
            # Pressing Enter again resumes at the saved 47.5 seconds.
            FakeSession.instances = []
            FakeSession.exit_code = None
            FakeSession.position_after = 48.0
            app.spotlight = FakeSpotlight([[SimpleNamespace(kind="pointer_double")]])
            app.handle_key(10)
            self.assertEqual(len(FakeSession.instances), 1)
            self.assertEqual(FakeSession.instances[0].media.start_position, 47.5)
            app.handle_key(27)  # close browser
            ctrl.close()

    def test_failed_player_reports_error_without_ascii_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service, movie = local_service(td)
            env, sock_dir = self._env_and_socket(td)
            FakeSession.start_ok = False
            app, ctrl, renderer, _screen = make_app(
                "mice", service=service, playback_mode="vlc", env=env, socket_dir=sock_dir,
            )
            app.open_cinema_browser()
            browser = app.cinema_browser
            browser.selected = 0
            app.handle_key(10)
            self.assertEqual(len(FakeSession.instances), 1)
            self.assertIs(app.cinema_browser, browser)
            self.assertEqual(ctrl.channel_key, "mice")
            self.assertEqual(renderer.terminal_restore_count, 1)
            self.assertFalse(renderer.terminal_suspended)
            self.assertIn("FAKE START FAILED", app.toast_text or "")
            self.assertIn("SELECT ASCII VIDEO (EXPERIMENTAL)", app.toast_text or "")
            ctrl.close()

    def test_missing_graphical_session_does_not_fall_back_to_ascii(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service, _movie = local_service(td)
            app, ctrl, renderer, _screen = make_app(
                "mice", service=service, playback_mode="vlc",
                env={"CATFLIX_VLC_BIN": "/bin/sh", "DISPLAY": ""}, socket_dir=os.path.join(td, "none"),
            )
            app.open_cinema_browser()
            browser = app.cinema_browser
            browser.selected = 0
            app.handle_key(10)
            self.assertEqual(FakeSession.instances, [])
            self.assertIs(app.cinema_browser, browser)
            self.assertEqual(ctrl.channel_key, "mice")
            self.assertIn("UNAVAILABLE", app.toast_text or "")
            self.assertIn("SELECT ASCII VIDEO (EXPERIMENTAL)", app.toast_text or "")
            self.assertEqual(renderer.terminal_suspend_count, 0)
            ctrl.close()

    def test_synthetic_movie_is_not_silently_converted_to_ascii(self) -> None:
        from tests.test_cinema import temp_service

        with tempfile.TemporaryDirectory() as td:
            service = temp_service(td)
            env, sock_dir = self._env_and_socket(td)
            app, ctrl, _renderer, _screen = make_app(
                "mice", service=service, playback_mode="vlc", env=env, socket_dir=sock_dir,
            )
            app.open_cinema_browser()
            browser = app.cinema_browser
            browser._set_section("all")
            target = next((i for i, m in enumerate(browser.items()) if m.movie_id == "synthetic-signal"), 0)
            browser.selected = target
            app.handle_key(10)
            self.assertEqual(FakeSession.instances, [])
            self.assertIs(app.cinema_browser, browser)
            self.assertEqual(ctrl.channel_key, "mice")
            self.assertIn("SYNTHETIC TEST FOOTAGE", (app.toast_text or "").upper())
            self.assertIn("SELECT ASCII VIDEO (EXPERIMENTAL)", app.toast_text or "")
            ctrl.close()


class LivePlaybackIntegrationTests(unittest.TestCase):
    def setUp(self) -> None:
        FakeSession.instances = []
        FakeSession.start_ok = True
        FakeSession.exit_code = None
        FakeSession.position_after = None
        FakeSession.completed = False

    def _env_and_socket(self, td: str):
        sock_dir = os.path.join(td, "x11")
        os.makedirs(sock_dir, exist_ok=True)
        Path(os.path.join(sock_dir, "X7")).write_text("", encoding="utf-8")
        return {"CATFLIX_VLC_BIN": "/bin/sh", "CATFLIX_CHROMIUM_BIN": "/bin/sh", "DISPLAY": ":7"}, sock_dir

    def test_live_media_selection_and_ch47_aviation_unchanged(self) -> None:
        source = ResolvedSource(
            url="https://example.test/live.m3u8", label="Test House Feed",
            source_page="https://example.test/watch",
        )
        channel = SimpleNamespace(id="capitol_live", name="Capitol Live", _player=SimpleNamespace(active_source=lambda: source))
        media, err = playback.live_media_for_channel(channel, "chromium")
        self.assertEqual(err, "")
        self.assertEqual(media.kind, "live")
        self.assertTrue(media.is_live)
        self.assertEqual(media.source, "https://example.test/live.m3u8")
        self.assertEqual(media.browser_source, "https://example.test/watch")
        synthetic_channel = SimpleNamespace(
            id="capitol_live", name="Capitol Live",
            _player=SimpleNamespace(active_source=lambda: ResolvedSource(url="synthetic://capitol_live", synthetic=True)),
        )
        media2, err2 = playback.live_media_for_channel(synthetic_channel, "vlc")
        self.assertIsNone(media2)
        self.assertIn("SYNTHETIC", err2)
        avia, avia_err = playback.live_media_for_channel(SimpleNamespace(id="aviation_live", name="Aviation Live"), "vlc")
        self.assertIsNone(avia)
        self.assertIn("CH 47", avia_err)
        self.assertEqual(catflix.channel_info("aviation_live")["number"], "47")

    def test_p_chooser_launches_authorized_live_and_double_top_returns(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            env, sock_dir = self._env_and_socket(td)
            source = ResolvedSource(
                url="https://example.test/live.m3u8", label="Test House Feed",
                source_page="https://example.test/watch",
            )
            fake_channel = FakeLiveChannel(source)
            app, ctrl, renderer, _screen = make_app(
                "mice", playback_mode="vlc", env=env, socket_dir=sock_dir,
                spotlight=FakeSpotlight([
                    [SimpleNamespace(kind="pointer_single")],  # chooser select
                    [SimpleNamespace(kind="pointer_double")],  # return to MattFlix
                ]),
            )
            old = ctrl.current
            ctrl.current = fake_channel
            try:
                app.handle_key(ord("p"))
                self.assertTrue(app.playback_chooser_open)
                self.assertEqual(app.playback_chooser_context, "live")
                self.assertEqual(app.playback_chooser_selected, 1)  # VLC
                # Spotlight Top selects VLC and starts the live URL.
                app._handle_spotlight_action(SimpleNamespace(kind="pointer_single"))
                self.assertEqual(len(FakeSession.instances), 1)
                session = FakeSession.instances[0]
                self.assertEqual(session.mode, "vlc")
                self.assertEqual(session.media.kind, "live")
                self.assertEqual(session.media.source, "https://example.test/live.m3u8")
                self.assertEqual(session.media.title, "Capitol Live - Test House Feed")
                self.assertTrue(session.closed)
                self.assertGreaterEqual(fake_channel.suspend_calls, 1)
                self.assertGreaterEqual(fake_channel.resume_calls, 1)
                self.assertEqual(ctrl.channel_key, "capitol_live")
                self.assertEqual(renderer.terminal_restore_count, 1)
                self.assertIn("RETURNED TO MATTFLIX", app.toast_text or "")
            finally:
                ctrl.current = old
                ctrl.close()

    def test_unavailable_live_source_stays_ascii(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            env, sock_dir = self._env_and_socket(td)
            fake_channel = FakeLiveChannel(ResolvedSource(url="synthetic://capitol_live", synthetic=True))
            app, ctrl, _renderer, _screen = make_app(
                "mice", playback_mode="vlc", env=env, socket_dir=sock_dir,
            )
            old = ctrl.current
            ctrl.current = fake_channel
            try:
                app.handle_key(ord("p"))
                app.handle_key(10)
                self.assertEqual(FakeSession.instances, [])
                self.assertEqual(ctrl.channel_key, "capitol_live")
                self.assertIn("SYNTHETIC LIVE TEST SOURCE", (app.toast_text or "").upper())
                self.assertIn("SELECT ASCII VIDEO (EXPERIMENTAL)", app.toast_text or "")
            finally:
                ctrl.current = old
                ctrl.close()


class ModePreferenceAndRendererTests(unittest.TestCase):
    def test_home_settings_selects_and_persists_playback_mode(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            state_path = os.path.join(td, "ui-state.json")
            service, _movie = local_service(td)
            app, _ctrl, renderer, _screen = make_app(
                "mice", service=service, state_path=state_path, playback_mode="ascii",
            )
            app.open_home()
            app.home_selected = next(i for i, item in enumerate(catflix.HOME_APPS) if item["key"] == "settings")
            app.handle_key(10)
            self.assertTrue(app.home_settings_open)
            frame = renderer.frame
            frame.clear()
            app.render(frame)
            text = frame.to_text()
            self.assertIn("STARTUP SCREEN", text)
            self.assertIn("PLAYBACK MODE", text)
            self.assertIn("CURRENT PLAYBACK: ASCII Video (Experimental)", text)
            self.assertIn("Native mpv", text)
            self.assertIn("Fullscreen VLC", text)
            self.assertIn("Fullscreen Chromium", text)
            # Home settings rows: 3 startup + 3 playback. Move to VLC (index 4).
            for _ in range(4):
                app.handle_key(curses.KEY_DOWN)
            app.handle_key(10)
            self.assertEqual(app.playback_mode, "vlc")
            with mock.patch.object(catflix, "state_file", return_value=state_path):
                self.assertEqual(catflix.load_ui_state().get("playback_mode"), "vlc")
            # Spotlight Next to Chromium and select.
            app._handle_spotlight_action(SimpleNamespace(kind="next"))
            app._handle_spotlight_action(SimpleNamespace(kind="pointer_single"))
            self.assertEqual(app.playback_mode, "chromium")
            with mock.patch.object(catflix, "state_file", return_value=state_path):
                self.assertEqual(catflix.load_ui_state().get("playback_mode"), "chromium")
            self.assertFalse(app._set_playback_mode("bogus"))
            self.assertEqual(app.playback_mode, "chromium")

    def test_cli_env_state_resolution_for_playback_mode(self) -> None:
        self.assertIsNone(catflix.parse_args([]).playback_mode)
        self.assertEqual(catflix.parse_args(["--playback-mode", "vlc"]).playback_mode, "vlc")
        with mock.patch.dict(os.environ, {"CATFLIX_PLAYBACK_MODE": "chromium"}, clear=False):
            self.assertEqual(catflix.parse_args([]).playback_mode, "chromium")
        args = catflix.parse_args([])
        self.assertEqual(catflix.resolve_playback_mode(args, {}), "mpv")
        self.assertEqual(catflix.resolve_playback_mode(args, {"playback_mode": "vlc"}), "vlc")
        explicit = catflix.parse_args(["--playback-mode", "chromium"])
        self.assertEqual(catflix.resolve_playback_mode(explicit, {"playback_mode": "vlc"}), "chromium")
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "state.json")
            catflix.save_ui_state({"last_channel": "mice", "playback_mode": "vlc"}, path)
            with mock.patch.object(catflix, "state_file", return_value=path):
                self.assertEqual(catflix.load_ui_state().get("playback_mode"), "vlc")
            catflix.save_ui_state({"last_channel": "mice", "playback_mode": "bogus"}, path)
            with mock.patch.object(catflix, "state_file", return_value=path):
                self.assertNotIn("playback_mode", catflix.load_ui_state())

    def test_curses_renderer_suspend_and_restore_calls(self) -> None:
        renderer = catflix.CursesRenderer.__new__(catflix.CursesRenderer)
        renderer._terminal_suspended = False
        renderer._need_clear = False
        renderer._prev_chars = ["x"]
        renderer._prev_styles = [1]
        renderer._bg_style = "old"
        screen = SimpleNamespace(
            keypad=lambda flag: None, nodelay=lambda flag: None,
            clearok=lambda flag: None, refresh=lambda: None,
        )
        renderer.stdscr = screen
        with mock.patch.object(curses, "def_prog_mode") as def_mode, \
             mock.patch.object(curses, "endwin") as endwin, \
             mock.patch.object(curses, "reset_prog_mode") as reset_mode:
            renderer.suspend_terminal()
            self.assertTrue(renderer._terminal_suspended)
            def_mode.assert_called_once()
            endwin.assert_called_once()
            # Second suspend is a no-op.
            renderer.suspend_terminal()
            self.assertEqual(endwin.call_count, 1)
            renderer.restore_terminal()
            self.assertFalse(renderer._terminal_suspended)
            reset_mode.assert_called_once()
            self.assertTrue(renderer._need_clear)
            self.assertIsNone(renderer._prev_chars)
            self.assertIsNone(renderer._prev_styles)
            # Restore without suspend does nothing.
            reset_mode.reset_mock()
            renderer.restore_terminal()
            reset_mode.assert_not_called()


if __name__ == "__main__":
    unittest.main()

"""CH 00 VulnWatch dual-mode tests (V2.4).

Covers the read-only broadcast, interactive guide selection, local
double-Top detach, repeated re-entry, circular wrapping, outage handling,
terminal restoration and no duplicate interactive sessions.
"""

from __future__ import annotations

import curses
import io
import json
import os
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest import mock

import catflix
from channels import create_channel, guide_items, manual_channel_keys
from engine import Frame, HeadlessRenderer
from tests.test_cli import FakeScreen, _can_pty, _restored, _run_pty
from vulnwatch import (
    ReadOnlyVulnWatchFeed,
    build_remote_capture_command,
    clean_lines,
    clean_text,
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONTROLLER = os.path.join(ROOT, "scripts", "vulnwatch-catflix")
from importlib.machinery import SourceFileLoader

controller = SourceFileLoader("vulnwatch_catflix_dual_controller", CONTROLLER).load_module()


def make_app(start="mice", w=80, h=30, **kwargs):
    screen = FakeScreen(w, h)
    renderer = HeadlessRenderer(w, h)
    app = catflix.MattFlixApp(
        renderer, screen, cat_mode=False, mode="single", start_channel=start,
        duration_seconds=None, fps=12, seed=2, **kwargs,
    )
    return app, app.controller, renderer, screen


class FeedTests(unittest.TestCase):
    def test_capture_command_is_noninteractive_and_validated(self) -> None:
        cmd = build_remote_capture_command("r510", "vulnwatch", "/usr/bin/ssh")
        self.assertEqual(
            cmd,
            [
                "/usr/bin/ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=4",
                "r510", "tmux", "capture-pane", "-p", "-t", "vulnwatch",
            ],
        )
        self.assertNotIn("attach-session", cmd)
        self.assertNotIn("env", cmd)
        for host in ("", "-oProxyCommand=x", "r510; rm -rf /"):
            with self.assertRaises(ValueError):
                build_remote_capture_command(host=host)
        for session in ("", "-t", "s; id", "$(id)"):
            with self.assertRaises(ValueError):
                build_remote_capture_command(tmux_session=session)

    def test_readonly_capture_success_sanitization_and_freshness(self) -> None:
        clock = [1000.0]
        calls = []

        def runner(cmd):
            calls.append(list(cmd))
            return 0, "\x1b[32mWATCHER ACTIVE\x07\n2 monitors online\n", ""

        feed = ReadOnlyVulnWatchFeed(
            tmux_session="vulnwatch", runner=runner, clock=lambda: clock[0],
            probe_interval=0.5, stale_after=30.0,
        )
        snap = feed.refresh_once()
        self.assertEqual(calls[0][1], "-T")
        self.assertEqual(snap.state, "connected")
        self.assertTrue(snap.connected and snap.fresh)
        self.assertEqual(snap.lines, ("WATCHER ACTIVE", "2 monitors online"))
        self.assertNotIn("\x1b", snap.summary)
        self.assertIn("R510 r510 CONNECTED", snap.connection_text)
        self.assertIn("FRESH", snap.freshness_text)
        clock[0] = 1040.0
        stale = feed.snapshot()
        self.assertEqual(stale.state, "stale")
        self.assertFalse(stale.connected)
        self.assertIn("STALE", stale.freshness_text)
        self.assertEqual(stale.lines, ("WATCHER ACTIVE", "2 monitors online"))

    def test_outage_retains_last_known_screen_and_never_invents_results(self) -> None:
        results = [(0, "MONITORING RUNNING\n", ""), (255, "", "ssh: connect refused")]

        def runner(cmd):
            return results.pop(0)

        feed = ReadOnlyVulnWatchFeed(tmux_session="vulnwatch", runner=runner, clock=lambda: 100.0)
        self.assertEqual(feed.refresh_once().state, "connected")
        snap = feed.refresh_once()
        self.assertEqual(snap.state, "stale")
        self.assertFalse(snap.connected)
        self.assertEqual(snap.lines, ("MONITORING RUNNING",))
        self.assertIn("connect refused", snap.error)
        # Failure with no prior capture is honestly offline with no fake lines.
        empty = ReadOnlyVulnWatchFeed(tmux_session="vulnwatch", runner=lambda cmd: (255, "", "down"))
        offline = empty.refresh_once()
        self.assertEqual(offline.state, "offline")
        self.assertEqual(offline.lines, ())
        self.assertIn("OFFLINE", offline.connection_text)
        self.assertIn("unavailable", offline.summary.lower())

    def test_empty_or_timed_out_capture_is_not_displayed_as_success(self) -> None:
        empty = ReadOnlyVulnWatchFeed(tmux_session="vulnwatch", runner=lambda cmd: (0, "   \n", ""))
        snap = empty.refresh_once()
        self.assertEqual(snap.state, "offline")
        self.assertEqual(snap.lines, ())

        def timeout(cmd):
            raise TimeoutError("remote timeout")

        timed = ReadOnlyVulnWatchFeed(tmux_session="vulnwatch", runner=timeout)
        snap = timed.refresh_once()
        self.assertEqual(snap.state, "offline")
        self.assertIn("timeout", snap.error.lower())

    def test_status_file_json_and_stale_handling(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "status.json")
            clock = [1000.0]
            with open(path, "w", encoding="utf-8") as handle:
                json.dump({
                    "state": "connected", "connected": True, "updated_at": 995.0,
                    "summary": "2 checks open", "lines": ["SCAN COMPLETE", "2 checks open"],
                }, handle)
            feed = ReadOnlyVulnWatchFeed(capture_enabled=False, status_file=path,
                                         clock=lambda: clock[0], stale_after=20.0)
            snap = feed.snapshot()
            self.assertEqual(snap.state, "connected")
            self.assertTrue(snap.fresh)
            self.assertIn("2 checks open", snap.lines)
            clock[0] = 1030.0
            self.assertEqual(feed.snapshot().state, "stale")

    def test_background_thread_refreshes_and_stops_without_leaks(self) -> None:
        calls = []

        def runner(cmd):
            calls.append(1)
            return 0, "LIVE WATCH", ""

        feed = ReadOnlyVulnWatchFeed(tmux_session="vulnwatch", runner=runner, probe_interval=0.25)
        feed.start()
        deadline = __import__("time").monotonic() + 2.0
        while not calls and __import__("time").monotonic() < deadline:
            __import__("time").sleep(0.01)
        self.assertGreaterEqual(len(calls), 1)
        feed.stop()
        self.assertFalse(any(t.name == "catflix-vulnwatch-ro" and t.is_alive() for t in threading.enumerate()))
        self.assertEqual(feed.snapshot().state, "connected")

    def test_clean_text_and_lines_strip_controls_and_bound_output(self) -> None:
        self.assertEqual(clean_text("\x1b[31mred\x07 <ok>"), "red <ok>")
        lines = clean_lines("\x1b[1mone\x07\n\n two \n" + "x" * 500, max_lines=2, max_width=10)
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[0], "one")
        self.assertLessEqual(len(lines[1]), 10)


class ChannelAndAppTests(unittest.TestCase):
    def test_channel_readonly_80x30_ascii_and_never_forwards_input(self) -> None:
        feed = ReadOnlyVulnWatchFeed(
            capture_enabled=False,
            status_text="R510 r510 CONNECTED - 2 checks open",
        )
        channel = create_channel("vulnwatch", 80, 30, ascii_only=True, vulnwatch_feed=feed)
        frame = Frame(80, 30, ascii_only=True)
        for _ in range(8):
            channel.update(0.2)
            frame.clear()
            channel.draw(frame)
        text = frame.to_text()
        self.assertTrue(text)
        self.assertTrue(all(ord(ch) < 128 for ch in frame.chars))
        self.assertIn("CH 00 VULNWATCH", text)
        self.assertIn("READ-ONLY", text)
        self.assertIn("2 checks open", text)
        self.assertIn("INPUT NOT FORWARDED", text)
        self.assertEqual(frame.w, 80)
        self.assertEqual(frame.h, 30)
        self.assertFalse(channel.handle_key(ord("x")))
        self.assertFalse(channel.handle_key(curses.KEY_ENTER))

    def test_offline_channel_stays_responsive_and_honest(self) -> None:
        feed = ReadOnlyVulnWatchFeed(capture_enabled=False, status_text="R510 r510 OFFLINE - local entertainment only")
        channel = create_channel("vulnwatch", 80, 30, ascii_only=True, vulnwatch_feed=feed)
        frame = Frame(80, 30, ascii_only=True)
        channel.update(0.5)
        channel.draw(frame)
        text = frame.to_text()
        self.assertIn("OFFLINE", text)
        self.assertIn("NO MONITORING DATA", text)
        self.assertNotIn("Traceback", text)

    def test_live_zero_is_readonly_and_guide_enter_or_spotlight_is_interactive(self) -> None:
        feed = ReadOnlyVulnWatchFeed(capture_enabled=False, status_text="ONLINE")
        app, ctrl, _renderer, _screen = make_app(start="mice", vulnwatch_feed=feed)
        app.handle_key(ord("0"))
        app.handle_key(10)
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "vulnwatch")
        self.assertFalse(app.return_to_vulnwatch)
        self.assertTrue(app.running)
        app._handle_spotlight_action(SimpleNamespace(kind="next"))
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "mice")
        # Explicit guide Enter selects interactive CH 00.
        app.handle_key(curses.KEY_LEFT)
        app.handle_key(curses.KEY_HOME)
        self.assertEqual(app.guide_items()[app.guide_selected]["key"], "vulnwatch")
        app.handle_key(10)
        self.assertTrue(app.return_to_vulnwatch)
        self.assertFalse(app.running)
        # Spotlight select in the guide does the same, not a live tune.
        app2, _c2, _r2, _s2 = make_app(start="mice", vulnwatch_feed=feed)
        app2.handle_key(curses.KEY_LEFT)
        app2.handle_key(curses.KEY_HOME)
        app2._handle_spotlight_action(SimpleNamespace(kind="pointer_single"))
        self.assertTrue(app2.return_to_vulnwatch)
        self.assertFalse(app2.running)

    def test_wrapping_includes_ch00_and_shuffle_never_picks_it(self) -> None:
        keys = manual_channel_keys()
        self.assertEqual(keys[0], "vulnwatch")
        self.assertEqual(keys[-1], "customerinfo")
        app, ctrl, _renderer, _screen = make_app(start=keys[-1])
        app._handle_spotlight_action(SimpleNamespace(kind="next"))
        self.assertEqual(ctrl.channel_key, "vulnwatch")
        ctrl.update(0.7)
        app.handle_key(curses.KEY_UP)
        self.assertEqual(ctrl.channel_key, keys[-1])
        ctrl.update(0.7)
        from engine import ShowController
        import random
        for seed in range(10):
            ctrl2 = ShowController(80, 30, rng=random.Random(seed), mode="shuffle")
            for _ in range(40):
                self.assertNotEqual(ctrl2._next_shuffle_key(), "vulnwatch")
        app.handle_key(ord("q"))

    def test_feed_activates_only_when_ch00_is_playing_or_previewed(self) -> None:
        class SpyFeed:
            def __init__(self):
                self.active = False
                self.calls = []

            def set_active(self, active):
                self.active = bool(active)
                self.calls.append(self.active)

            def snapshot(self):
                return ReadOnlyVulnWatchFeed(capture_enabled=False, status_text="ONLINE").snapshot()

        feed = SpyFeed()
        app, ctrl, _renderer, _screen = make_app(start="mice", vulnwatch_feed=feed)
        app._update_vulnwatch_feed()
        self.assertFalse(feed.active)
        app.handle_key(curses.KEY_LEFT)
        app.handle_key(curses.KEY_HOME)
        app._update_vulnwatch_feed()
        self.assertTrue(feed.active)
        app.handle_key(27)
        app._tune("vulnwatch")
        app._update_vulnwatch_feed()
        self.assertTrue(feed.active)
        app._tune("mice")
        app._update_vulnwatch_feed()
        self.assertFalse(feed.active)
        app.handle_key(ord("q"))

    def test_detach_guide_highlights_ch00_and_allows_other_channel_or_reentry(self) -> None:
        app, ctrl, renderer, _screen = make_app(
            start="mice", open_guide=True, guide_channel="vulnwatch", interactive_notice=3.0,
            vulnwatch_feed=ReadOnlyVulnWatchFeed(capture_enabled=False, status_text="ONLINE"),
        )
        self.assertTrue(app.guide_open)
        self.assertEqual(app.guide_items()[app.guide_selected]["key"], "vulnwatch")
        frame = renderer.frame
        frame.clear()
        app.render(frame)
        self.assertIn("VULNWATCH INTERACTIVE MODE", frame.to_text())
        # Select another channel from the guide.
        app.handle_key(curses.KEY_DOWN)
        app.handle_key(10)
        ctrl.update(0.7)
        self.assertEqual(ctrl.channel_key, "mice")
        self.assertFalse(app.return_to_vulnwatch)
        # Reenter interactive CH 00 from the guide.
        app.handle_key(curses.KEY_LEFT)
        app.handle_key(curses.KEY_HOME)
        app.handle_key(10)
        self.assertTrue(app.return_to_vulnwatch)
        self.assertFalse(app.running)

    def test_button_single_is_not_dispatched_before_double_window(self) -> None:
        from spotlight import BTN_LEFT, ClickDecoder
        decoder = ClickDecoder(0.35)
        self.assertEqual(decoder.press(0.0), [])
        self.assertEqual(decoder.poll(0.1), [])
        actions = decoder.press(0.2)
        self.assertEqual([a.kind for a in actions], ["pointer_double"])
        decoder2 = ClickDecoder(0.35)
        self.assertEqual(decoder2.press(0.0), [])
        self.assertEqual([a.kind for a in decoder2.poll(0.4)], ["pointer_single"])


class ControllerDualModeTests(unittest.TestCase):
    def test_attach_and_detach_commands_are_safe_and_readonly_ready(self) -> None:
        self.assertEqual(
            controller.build_ssh_command(host="r510", ssh_bin="/usr/bin/ssh"),
            ["/usr/bin/ssh", "-t", "r510", "tmux", "attach-session", "-t", "vulnwatch-tui"],
        )
        self.assertEqual(
            controller.build_capture_command(host="r510", tmux_session="vulnwatch", ssh_bin="/usr/bin/ssh"),
            [
                "/usr/bin/ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=4",
                "r510", "tmux", "capture-pane", "-p", "-t", "vulnwatch",
            ],
        )
        for bad in ("-x", "s; id", "$(id)"):
            with self.assertRaises(ValueError):
                controller.build_ssh_command(tmux_session=bad)
        live = controller.catflix_command("/x/catflix.py", host="r510", python="python3")
        self.assertIn("--vulnwatch-tmux-session", live)
        self.assertIn("vulnwatch-tui", live)
        self.assertIn("--vulnwatch-host", live)
        offline = controller.catflix_command("/x/catflix.py", host="r510", offline=True, python="python3")
        self.assertIn("OFFLINE - local entertainment only", " ".join(offline))
        self.assertNotIn("--vulnwatch-tmux-session", offline)
        guide = controller.catflix_command(
            "/x/catflix.py", host="r510", python="python3",
            guide_channel="vulnwatch", interactive_notice=3.0, open_guide=True,
        )
        self.assertIn("--vulnwatch-guide-channel", guide)
        self.assertIn("vulnwatch", guide)
        self.assertIn("--vulnwatch-interactive-notice", guide)

    def test_local_first_startup_uses_configured_session_without_ssh(self) -> None:
        calls = []

        def runner(cmd):
            calls.append(list(cmd))
            return 0

        with tempfile.NamedTemporaryFile() as fake_catflix, mock.patch.object(
            controller.shutil, "which", return_value="/usr/bin/ssh"
        ):
            out = io.StringIO()
            rc = controller.run_controller(
                host="matt@r510", ssh_bin="ssh", remote_bin="vulnwatch",
                tmux_session="custom-vw-session", catflix_script=fake_catflix.name,
                runner=runner, out=out,
            )
        self.assertEqual(rc, 0)
        self.assertEqual(len(calls), 1)
        local = calls[0]
        self.assertEqual(local[0], __import__("sys").executable)
        self.assertIn("--resume-last", local)
        self.assertNotIn("--open-guide", local)
        self.assertIn("--vulnwatch-tmux-session", local)
        self.assertIn("custom-vw-session", local)
        self.assertNotIn("--vulnwatch-status", local)
        self.assertEqual([c for c in calls if c and c[0] == "ssh"], [])
        self.assertIn("Starting local MattFlix", out.getvalue())

    def test_invalid_tmux_session_fails_closed_without_processes(self) -> None:
        calls = []
        with tempfile.NamedTemporaryFile() as fake_catflix:
            out = io.StringIO()
            rc = controller.run_controller(
                host="r510", tmux_session="bad;id",
                catflix_script=fake_catflix.name,
                runner=lambda cmd: calls.append(cmd) or 0, out=out,
            )
        self.assertEqual(rc, 2)
        self.assertEqual(calls, [])
        self.assertIn("tmux", out.getvalue())

    def test_stop_process_sends_sigterm_only_not_sigint(self) -> None:
        import signal

        class Proc:
            def __init__(self):
                self.signals = []
                self.terminated = 0
                self.killed = 0

            def poll(self):
                return None

            def send_signal(self, sig):
                self.signals.append(sig)

            def wait(self, timeout=None):
                return 0

            def terminate(self):
                self.terminated += 1

            def kill(self):
                self.killed += 1

        proc = Proc()
        controller._stop_process(proc)
        self.assertEqual(proc.signals, [signal.SIGTERM])
        self.assertEqual(proc.terminated, 0)
        self.assertEqual(proc.killed, 0)

    def test_double_top_detaches_local_ssh_and_single_top_is_dropped(self) -> None:
        from collections import deque
        import signal
        from spotlight import SpotlightAction

        class FakeProc:
            def __init__(self):
                self.signals = []
                self.polls = 0

            def poll(self):
                self.polls += 1
                if self.signals:
                    return -signal.SIGTERM
                return 0 if self.polls > 30 else None

            def send_signal(self, sig):
                self.signals.append(sig)
                self.polls += 100

            def wait(self, timeout=None):
                return -signal.SIGTERM

            def terminate(self):
                self.signals.append("terminate")

            def kill(self):
                self.signals.append("kill")

        class FakeSpot:
            def __init__(self, actions):
                self.actions = deque(actions)

            def safety_error(self):
                return None

            def clear_actions(self):
                pass

            def pop_action(self, timeout=0.0):
                if self.actions:
                    return self.actions.popleft()
                return None

        single = FakeSpot([SpotlightAction("pointer_single", 0)])
        proc_single = FakeProc()
        status = controller._run_ssh_with_spotlight(
            ["ssh", "-t", "r510", "tmux", "attach-session", "-t", "vulnwatch"],
            single, io.StringIO(), popen=lambda cmd: proc_single, poll_interval=0.001,
        )
        # Single click is consumed (never forwarded) and does not hand off.
        self.assertNotEqual(status, controller.HANDOFF_EXIT_CODE)
        self.assertNotIn(controller.signal.SIGINT, proc_single.signals)

        double = FakeSpot([SpotlightAction("next", 0), SpotlightAction("pointer_double", 1)])
        proc_double = FakeProc()
        out = io.StringIO()
        status = controller._run_ssh_with_spotlight(
            ["ssh", "-t", "r510", "tmux", "attach-session", "-t", "vulnwatch"],
            double, out, popen=lambda cmd: proc_double, poll_interval=0.001,
        )
        self.assertEqual(status, controller.HANDOFF_EXIT_CODE)
        self.assertEqual(proc_double.signals[0], signal.SIGTERM)
        self.assertIn("preserved", out.getvalue())
        self.assertNotIn(controller.signal.SIGINT, proc_double.signals)

    def test_repeated_reentry_uses_one_ssh_at_a_time_and_returns_to_guide(self) -> None:
        calls = []
        statuses = iter([
            controller.INTERACTIVE_REQUEST_EXIT_CODE, controller.HANDOFF_EXIT_CODE,
            controller.INTERACTIVE_REQUEST_EXIT_CODE, controller.HANDOFF_EXIT_CODE,
            controller.INTERACTIVE_REQUEST_EXIT_CODE, controller.HANDOFF_EXIT_CODE,
            0,
        ])

        def runner(cmd):
            calls.append(list(cmd))
            value = next(statuses)
            if isinstance(value, BaseException):
                raise value
            return value

        with tempfile.NamedTemporaryFile() as fake_catflix, mock.patch.object(
            controller.shutil, "which", return_value="/usr/bin/ssh"
        ):
            out = io.StringIO()
            rc = controller.run_controller(
                host="r510", ssh_bin="ssh", remote_bin="vulnwatch",
                catflix_script=fake_catflix.name, runner=runner, out=out,
            )
        self.assertEqual(rc, 0)
        ssh_calls = [c for c in calls if c and c[0] == "ssh"]
        local_calls = [c for c in calls if c and c[0] == "python3" or c and c[0] == __import__("sys").executable]
        self.assertEqual(len(ssh_calls), 3)
        self.assertEqual(len(local_calls), 4)
        self.assertEqual(sum(1 for c in calls if c[0] == "ssh"), 3)
        for cmd in ssh_calls:
            self.assertIn("attach-session", cmd)
            self.assertNotIn("new-session", cmd)
        for cmd in local_calls[1:]:
            self.assertIn("--vulnwatch-guide-channel", cmd)
            self.assertIn("vulnwatch", cmd)
            self.assertIn("--open-guide", cmd)
        self.assertNotIn("VULNWATCH_CATFLIX_HANDOFF", " ".join(c for call in calls for c in call))

    def test_disconnect_recovery_opens_local_catflix_once(self) -> None:
        calls = []
        statuses = iter([
            controller.INTERACTIVE_REQUEST_EXIT_CODE, 255, 0,
        ])

        def runner(cmd):
            calls.append(list(cmd))
            return next(statuses)

        with tempfile.NamedTemporaryFile() as fake_catflix, mock.patch.object(
            controller.shutil, "which", return_value="/usr/bin/ssh"
        ):
            out = io.StringIO()
            rc = controller.run_controller(
                host="r510", ssh_bin="ssh", remote_bin="vulnwatch",
                catflix_script=fake_catflix.name, runner=runner, out=out,
            )
        self.assertEqual(rc, 1)
        self.assertEqual(len(calls), 3)
        self.assertEqual(sum(1 for c in calls if "--open-guide" in c and "--vulnwatch-status" in c), 1)
        self.assertIn("OFFLINE", " ".join(calls[2]))
        self.assertIn("unavailable", out.getvalue())


@unittest.skipUnless(_can_pty(), "pty integration test")
class PtyDualModeTests(unittest.TestCase):
    def test_readonly_ch00_ascii_80x30_terminal_restore_and_exit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env = {"CATFLIX_STATE_FILE": os.path.join(tmp, "state.json")}
            with mock.patch.dict(os.environ, env, clear=False):
                rc, out, timed_out = _run_pty(
                    [
                        "--channel", "0", "--vulnwatch-status",
                        "R510 r510 OFFLINE - local entertainment only",
                        "--ascii", "--no-logo", "--mode", "eco",
                    ],
                    [(1.2, b"q")], timeout=10.0,
                )
        self.assertFalse(timed_out)
        self.assertEqual(rc, 0)
        self.assertIn(b"VulnWatch", out)
        self.assertIn(b"READ-ONLY", out)
        self.assertNotIn(b"Traceback", out)
        self.assertTrue(_restored(out))


if __name__ == "__main__":
    unittest.main()

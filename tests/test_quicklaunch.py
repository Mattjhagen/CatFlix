"""Tests for MattFlix QuickLaunch: gestures, safety, handoff and zsh integration."""

from __future__ import annotations

import fcntl
import io
import os
import pty
import re
import select
import signal
import subprocess
import sys
import tempfile
import termios
import threading
import time
import unittest
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import quicklaunch
import spotlight
from tests.test_spotlight import FakeSpec, _event

QUICKLAUNCH_SCRIPT = os.path.join(ROOT, "scripts", "catflix-quicklaunch")
QUICKLAUNCH_ZSH = os.path.join(ROOT, "scripts", "catflix-quicklaunch.zsh")


def _clean_env(tmp: str, **extra: str) -> dict:
    env = {
        "HOME": tmp,
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "TERM": "xterm-256color",
        "LANG": "C.UTF-8",
    }
    env.update(extra)
    return env


def _wait_until(predicate, timeout: float = 3.0, interval: float = 0.01, message: str = "condition") -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(interval)
    raise AssertionError(f"timed out waiting for {message}")


class TripleClickGestureTests(unittest.TestCase):
    def test_verified_physical_triple_click_timings_launch(self) -> None:
        for timings in ((0.0, 0.260, 0.520), (0.0, 0.300, 0.632)):
            gesture = quicklaunch.TripleClickGesture()
            results = [gesture.press(t) for t in timings]
            self.assertEqual(results, [False, False, True], timings)
            # Gesture resets after launch, so the next press starts a new one.
            self.assertFalse(gesture.press(timings[2] + 0.05))

    def test_single_double_slow_and_incomplete_clicks_do_not_launch(self) -> None:
        single = quicklaunch.TripleClickGesture()
        self.assertFalse(single.press(10.0))
        self.assertEqual(len(single.presses), 1)

        double = quicklaunch.TripleClickGesture()
        self.assertEqual([double.press(10.0), double.press(10.2)], [False, False])

        slow = quicklaunch.TripleClickGesture()
        # Third click is 1200 ms after the first: too slow.
        self.assertEqual([slow.press(10.0), slow.press(10.6), slow.press(11.2)], [False, False, False])
        # The slow third click becomes the start of a new gesture.
        self.assertEqual([slow.press(11.4), slow.press(11.6)], [False, True])

        late = quicklaunch.TripleClickGesture()
        self.assertEqual([late.press(0.0), late.press(0.2), late.press(1.05)], [False, False, False])

    def test_duplicate_press_events_are_ignored(self) -> None:
        gesture = quicklaunch.TripleClickGesture()
        self.assertFalse(gesture.press(0.0))
        self.assertFalse(gesture.press(0.005))  # duplicate within 25 ms
        self.assertEqual(len(gesture.presses), 1)
        self.assertFalse(gesture.press(0.2))
        self.assertTrue(gesture.press(0.4))

    def test_listener_ignores_unrelated_roles_codes_and_movement(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            listener = quicklaunch.QuickLaunchListener(
                tty_path="/dev/tty4",
                owner_pid=123,
                state_file=os.path.join(tmp, "state"),
                lock_file=os.path.join(tmp, "lock"),
                env=_clean_env(tmp, CATFLIX_QUICKLAUNCH_TTY="/dev/tty4"),
                proc_root=tmp,
            )
            listener._on_press("buttons", spotlight.BTN_LEFT, 1.0)
            listener._on_press("pointer", 273, 1.1)
            self.assertEqual(len(listener.gesture.presses), 0)
            listener._on_press("pointer", spotlight.BTN_LEFT, 1.2)
            self.assertEqual(len(listener.gesture.presses), 1)
            self.assertTrue(listener._queue.empty())


class DummyInput:
    def __init__(self, observer):
        self.observer = observer
        self.started = False
        self.grabbed = False
        self.starts = 0
        self.stops = 0

    def start(self):
        self.started = True
        self.grabbed = True
        self.starts += 1
        return True

    def stop(self):
        self.started = False
        self.grabbed = False
        self.stops += 1

    def active_handles(self):
        return [(SimpleNamespace(role="pointer"), self.grabbed)] if self.grabbed else []


class EnvironmentAndIdleTests(unittest.TestCase):
    def test_environment_and_tty_checks(self) -> None:
        env = _clean_env("/tmp")
        self.assertIsNone(quicklaunch.environment_block_reason(env))
        for key in quicklaunch.FORBIDDEN_ENV_VARS:
            blocked = dict(env)
            blocked[key] = "1"
            self.assertIn(key, quicklaunch.environment_block_reason(blocked) or "")
        self.assertTrue(quicklaunch.tty_matches("/dev/tty4", env=env))
        self.assertFalse(quicklaunch.tty_matches("/dev/tty1", env=env))
        override = dict(env, CATFLIX_QUICKLAUNCH_TTY="/dev/tty2")
        self.assertTrue(quicklaunch.tty_matches("/dev/tty2", env=override))
        self.assertFalse(quicklaunch.tty_matches("/dev/tty4", env=override))

    def test_shell_is_idle_real_pty_and_busy_command(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            shell = PtyShell(_clean_env(tmp))
            try:
                shell.send("PROMPT=$'\\x40\\x40\\x40 '\n")
                shell.wait_for_prompt()
                ok, reason = quicklaunch.shell_is_idle(shell.tty_name, shell.proc.pid)
                self.assertTrue(ok, reason)
                self.assertIn("idle", reason)

                shell.clear()
                shell.send("sleep 5\n")
                _wait_until(
                    lambda: not quicklaunch.shell_is_idle(shell.tty_name, shell.proc.pid)[0],
                    timeout=2.0,
                    message="busy terminal detection",
                )
                ok, reason = quicklaunch.shell_is_idle(shell.tty_name, shell.proc.pid)
                self.assertFalse(ok)
                self.assertIn("busy", reason)
                shell.send("\x03")
                shell.wait_for_prompt()

                ok, reason = quicklaunch.shell_is_idle(shell.tty_name, shell.proc.pid)
                self.assertTrue(ok, reason)
                self.assertFalse(quicklaunch.shell_is_idle(shell.tty_name, 99999999)[0])
            finally:
                shell.close()


class SpotlightListenerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.cleanups = []

    def tearDown(self) -> None:
        for cleanup in reversed(self.cleanups):
            try:
                cleanup()
            except Exception:
                pass

    def _listener(
        self,
        tmp: str,
        factory,
        *,
        proc_root: str,
        tty_path: str = "/dev/tty4",
        lock_name: str = "lock",
        state_name: str = "state",
    ) -> quicklaunch.QuickLaunchListener:
        state = os.path.join(tmp, state_name)
        quicklaunch.enable_quicklaunch(state)
        return quicklaunch.QuickLaunchListener(
            tty_path=tty_path,
            owner_pid=os.getpid(),
            state_file=state,
            lock_file=os.path.join(tmp, lock_name),
            env=_clean_env(tmp, CATFLIX_QUICKLAUNCH_TTY="/dev/tty4"),
            proc_root=proc_root,
            input_factory=factory,
        )

    def test_real_spotlight_handoff_duplicate_press_and_reconnect(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            empty_proc = os.path.join(tmp, "proc")
            os.makedirs(empty_proc)
            spec = FakeSpec()
            self.cleanups.append(spec.cleanup)
            pointer = "/dev/input/event77"
            buttons = "/dev/input/event76"
            spec.paths = [(buttons, "buttons"), (pointer, "pointer")]
            spec.transport_by_path[buttons] = "bluetooth"
            spec.bus_by_path[buttons] = "0005"
            spec.transport_by_path[pointer] = "bluetooth"
            spec.bus_by_path[pointer] = "0005"
            spec.identity_by_path[pointer] = "bluetooth:046d:b503:fake"
            events = []

            def grabber(fd: int, enable: bool) -> bool:
                events.append(("grab", enable))
                return spec.grabber(fd, enable)

            lock_path = os.path.join(tmp, "spotlight.lock")

            def factory(observer):
                return spotlight.SpotlightInput(
                    double_click_ms=120,
                    rescan_seconds=0.03,
                    discovery=spec.discovery,
                    opener=spec.opener,
                    grabber=grabber,
                    stat_fn=spec.stat,
                    roles=("pointer",),
                    emit_actions=False,
                    press_observer=observer,
                    lock_file=lock_path,
                )

            listener = self._listener(tmp, factory, proc_root=empty_proc)
            self.cleanups.append(lambda: listener._stop_input())

            class TrackingOutput(io.StringIO):
                def write(self, text: str) -> int:
                    if "LAUNCH" in text:
                        events.append(("launch", True))
                    return super().write(text)

            output = TrackingOutput()
            result = {}

            with mock.patch.object(quicklaunch, "shell_is_idle", return_value=(True, "idle")):
                thread = threading.Thread(target=lambda: result.setdefault("rc", listener.run(output)), daemon=True)
                thread.start()
                _wait_until(
                    lambda: spec.open_count.get(pointer, 0) >= 1 and ("grab", True) in events,
                    message="initial pointer grab",
                )
                self.assertTrue(listener._pointer_grabbed())
                # QuickLaunch must never open the Spotlight keyboard/buttons role.
                self.assertNotIn(buttons, spec.open_count)

                # Simulate Bluetooth sleep/disconnect, then reconnect with a new node.
                spec.paths = []
                spec.close_writer(pointer)
                _wait_until(
                    lambda: listener._input is not None
                    and listener._input.connection_state() in ("disconnected", "reconnecting", "no_devices"),
                    message="disconnect state",
                )
                self.assertFalse(listener._pointer_grabbed())
                spec.paths = [(buttons, "buttons"), (pointer, "pointer")]
                _wait_until(
                    lambda: spec.open_count.get(pointer, 0) >= 2
                    and listener._input.connection_state() == "connected"
                    and listener._input.reconnect_count() >= 1,
                    message="Bluetooth reconnect",
                )
                self.assertTrue(listener._pointer_grabbed())
                self.assertNotIn(buttons, spec.open_count)

                # Movement and an unrelated key must not count as Top presses.
                spec.write(
                    pointer,
                    _event(spotlight.EV_REL, 0, 5)
                    + _event(spotlight.EV_KEY, 273, 1)
                    + _event(spotlight.EV_KEY, spotlight.BTN_LEFT, 0),
                )
                time.sleep(0.08)
                self.assertTrue(thread.is_alive())
                self.assertEqual(output.getvalue(), "")

                # A double-click is incomplete and must not launch.
                spec.write(pointer, _event(spotlight.EV_KEY, spotlight.BTN_LEFT, 1) + _event(spotlight.EV_KEY, spotlight.BTN_LEFT, 0))
                time.sleep(0.12)
                spec.write(pointer, _event(spotlight.EV_KEY, spotlight.BTN_LEFT, 1) + _event(spotlight.EV_KEY, spotlight.BTN_LEFT, 0))
                time.sleep(0.12)
                self.assertTrue(thread.is_alive())
                self.assertEqual(output.getvalue(), "")
                # A third click within 1 second completes the triple-click, and a
                # duplicate press in the same burst must not create a fourth press.
                spec.write(pointer, _event(spotlight.EV_KEY, spotlight.BTN_LEFT, 1) + _event(spotlight.EV_KEY, spotlight.BTN_LEFT, 1))

                def launch_written() -> bool:
                    return "LAUNCH" in output.getvalue()

                _wait_until(launch_written, message="LAUNCH notification")
                thread.join(2.0)
                self.assertFalse(thread.is_alive())
                self.assertEqual(result.get("rc"), 0)
                self.assertEqual(output.getvalue(), "LAUNCH\n")
                # Device ownership must be released before the shell is notified.
                launch_indices = [i for i, item in enumerate(events) if item == ("launch", True)]
                self.assertEqual(len(launch_indices), 1, events)
                launch_index = launch_indices[0]
                grab_true = [i for i, item in enumerate(events) if item == ("grab", True)]
                self.assertTrue(grab_true, events)
                self.assertIn(("grab", False), events[grab_true[-1] + 1 : launch_index], events)
                self.assertFalse(listener._pointer_grabbed())

    def test_duplicate_listener_lock_and_existing_instance_blocking(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proc_root = os.path.join(tmp, "proc")
            os.makedirs(proc_root)
            inputs = []

            def factory(observer):
                item = DummyInput(observer)
                inputs.append(item)
                return item

            with mock.patch.object(quicklaunch, "shell_is_idle", return_value=(True, "idle")):
                first = self._listener(tmp, factory, proc_root=proc_root, lock_name="shared.lock")
                second = self._listener(tmp, factory, proc_root=proc_root, lock_name="shared.lock")
                self.assertTrue(first.start())
                self.assertFalse(second.start())
                self.assertEqual(second.run(io.StringIO()), 3)
                self.assertTrue(inputs[0].grabbed)
                first.request_stop()
                self.assertEqual(first.run(io.StringIO()), 0)
                self.assertEqual(inputs[0].stops, 1)
                # After the first releases its lock, a listener can start again.
                self.assertTrue(second.start())
                second.request_stop()
                self.assertEqual(second.run(io.StringIO()), 0)

            # Existing MattFlix process: three clicks are ignored; after it exits,
            # a fresh triple-click launches normally.
            fake_pid = 424242
            fake_dir = os.path.join(proc_root, str(fake_pid))
            os.makedirs(fake_dir)
            with open(os.path.join(fake_dir, "cmdline"), "wb") as handle:
                handle.write(b"python3\x00/home/matt/CatFlix/catflix.py\x00--eco\x00")
            inputs.clear()
            listener = self._listener(tmp, factory, proc_root=proc_root, lock_name="lock2")
            debug_stream = io.StringIO()
            listener.debug = True
            listener.debug_stream = debug_stream
            output = io.StringIO()
            result = {}
            with mock.patch.object(quicklaunch, "shell_is_idle", return_value=(True, "idle")):
                thread = threading.Thread(target=lambda: result.setdefault("rc", listener.run(output)), daemon=True)
                thread.start()
                _wait_until(lambda: listener._started and inputs and inputs[-1].started, message="listener start")
                observer = inputs[-1].observer
                for t in (10.0, 10.2, 10.5):
                    observer("pointer", spotlight.BTN_LEFT, t)
                _wait_until(lambda: "launch ignored" in debug_stream.getvalue(), message="blocked triple-click handled")
                self.assertTrue(thread.is_alive())
                self.assertEqual(output.getvalue(), "")

                os.unlink(os.path.join(fake_dir, "cmdline"))
                os.rmdir(fake_dir)
                for t in (20.0, 20.2, 20.5):
                    observer("pointer", spotlight.BTN_LEFT, t)
                _wait_until(lambda: "LAUNCH" in output.getvalue(), message="launch after old instance exits")
                thread.join(2.0)
                self.assertEqual(result.get("rc"), 0)
                self.assertEqual(output.getvalue(), "LAUNCH\n")

    def test_disabled_and_blocked_environments_do_not_start(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proc_root = os.path.join(tmp, "proc")
            os.makedirs(proc_root)
            state = os.path.join(tmp, "state")
            listener = quicklaunch.QuickLaunchListener(
                tty_path="/dev/tty4",
                owner_pid=os.getpid(),
                state_file=state,
                lock_file=os.path.join(tmp, "lock"),
                env=_clean_env(tmp, CATFLIX_QUICKLAUNCH_TTY="/dev/tty4"),
                proc_root=proc_root,
                input_factory=lambda observer: DummyInput(observer),
            )
            with mock.patch.object(quicklaunch, "shell_is_idle", return_value=(True, "idle")):
                self.assertFalse(listener.start())
                self.assertEqual(listener.run(io.StringIO()), 3)
            quicklaunch.enable_quicklaunch(state)
            blocked = quicklaunch.QuickLaunchListener(
                tty_path="/dev/tty4",
                owner_pid=os.getpid(),
                state_file=state,
                lock_file=os.path.join(tmp, "lock"),
                env=_clean_env(tmp, CATFLIX_QUICKLAUNCH_TTY="/dev/tty4", TMUX="fake"),
                proc_root=proc_root,
                input_factory=lambda observer: DummyInput(observer),
            )
            with mock.patch.object(quicklaunch, "shell_is_idle", return_value=(True, "idle")):
                self.assertFalse(blocked.start())


class QuickLaunchCliTests(unittest.TestCase):
    def test_enable_disable_status_and_diagnostics(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env = _clean_env(
                tmp,
                XDG_CONFIG_HOME=os.path.join(tmp, "config"),
                XDG_RUNTIME_DIR=os.path.join(tmp, "run"),
                CATFLIX_QUICKLAUNCH_TTY="/dev/tty4",
            )
            zshrc = os.path.join(tmp, ".zshrc")
            with open(zshrc, "w", encoding="utf-8") as handle:
                handle.write("setopt AUTO_CD\n")

            def run_cli(*args: str) -> subprocess.CompletedProcess:
                return subprocess.run(
                    [QUICKLAUNCH_SCRIPT, *args],
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=10,
                )

            enabled = run_cli("enable")
            self.assertEqual(enabled.returncode, 0, enabled.stderr)
            state = quicklaunch.default_state_file(env)
            self.assertTrue(os.path.isfile(state))
            status = run_cli("status")
            self.assertIn("QuickLaunch: enabled", status.stdout)
            self.assertIn("Shell integration in ~/.zshrc: not installed", status.stdout)

            diag = run_cli("diagnostics", "--no-spotlight", "--zshrc", zshrc)
            self.assertEqual(diag.returncode, 0, diag.stderr)
            self.assertIn("enabled=yes", diag.stdout)
            self.assertIn("target_tty=/dev/tty4", diag.stdout)
            self.assertIn("shell_integration_installed=no", diag.stdout)
            self.assertIn("window_ms=1000", diag.stdout)
            self.assertIn("device_role=pointer", diag.stdout)

            with open(zshrc, "a", encoding="utf-8") as handle:
                handle.write(f"source {QUICKLAUNCH_ZSH}\n")
            diag2 = run_cli("diagnostics", "--no-spotlight", "--zshrc", zshrc)
            self.assertIn("shell_integration_installed=yes", diag2.stdout)

            disabled = run_cli("disable")
            self.assertEqual(disabled.returncode, 0, disabled.stderr)
            self.assertFalse(os.path.exists(state))
            self.assertIn("QuickLaunch: disabled", run_cli("status").stdout)

    def test_disable_stops_active_listener(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env = _clean_env(
                tmp,
                XDG_CONFIG_HOME=os.path.join(tmp, "config"),
                XDG_RUNTIME_DIR=os.path.join(tmp, "run"),
            )
            state = quicklaunch.default_state_file(env)
            lock = quicklaunch.default_lock_file(env)
            quicklaunch.enable_quicklaunch(state)
            code = (
                f"import sys,time; sys.path.insert(0, {ROOT!r}); import quicklaunch; "
                f"lock=quicklaunch.InstanceLock({lock!r}); assert lock.acquire(); time.sleep(30)"
            )
            proc = subprocess.Popen(
                [sys.executable, "-c", code, "catflix-quicklaunch", "listen"],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            try:
                _wait_until(lambda: quicklaunch.listener_status(lock).get("held"), message="lock hold")
                result = subprocess.run(
                    [QUICKLAUNCH_SCRIPT, "disable"],
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=10,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(f"Stopped active listener pid {proc.pid}", result.stdout)
                proc.wait(timeout=3)
                self.assertNotEqual(proc.returncode, None)
                self.assertFalse(quicklaunch.listener_status(lock).get("held"))
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=3)


class PtyShell:
    def __init__(self, env: dict) -> None:
        self.master, slave = pty.openpty()
        self.tty_name = os.ttyname(slave)
        test_case = self

        def preexec() -> None:
            os.setsid()
            fcntl.ioctl(0, termios.TIOCSCTTY, 0)

        self.proc = subprocess.Popen(
            ["zsh", "-f", "-i"],
            stdin=slave,
            stdout=slave,
            stderr=slave,
            env=env,
            preexec_fn=preexec,
            close_fds=True,
        )
        os.close(slave)
        self.buffer = ""
        self.prompt = "@@@ "
        self._ansi = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")

    def read_some(self, timeout: float = 0.05) -> None:
        try:
            ready, _, _ = select.select([self.master], [], [], timeout)
        except (OSError, ValueError):
            return
        if not ready:
            return
        try:
            data = os.read(self.master, 4096)
        except OSError:
            return
        if data:
            self.buffer += data.decode("utf-8", "replace")

    def send(self, text: str) -> None:
        os.write(self.master, text.encode("utf-8"))

    def clear(self) -> None:
        self.buffer = ""

    def wait_for_prompt(self, timeout: float = 5.0) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.read_some(0.05)
            if self._ansi.sub("", self.buffer).endswith(self.prompt):
                return
        raise AssertionError(f"timed out waiting for prompt; buffer={self.buffer!r}")

    def wait_for(self, predicate, timeout: float = 5.0, message: str = "PTY output") -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.read_some(0.05)
            if predicate():
                return
        raise AssertionError(f"timed out waiting for {message}; buffer={self.buffer!r}")

    def close(self) -> None:
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=2)
        try:
            os.close(self.master)
        except OSError:
            pass


def _make_integration_helpers(tmp: str) -> dict:
    """Create a fake listener CLI and stub MattFlix command for zsh PTY tests."""
    fake_cli = os.path.join(tmp, "fake-quicklaunch")
    with open(fake_cli, "w", encoding="utf-8") as handle:
        handle.write(
            "#!/usr/bin/env python3\n"
            "import os, signal, sys, time\n"
            "pidfile = None\n"
            "trigger = os.environ['FAKE_QL_TRIGGER']\n"
            "for i, arg in enumerate(sys.argv):\n"
            "    if arg == '--pid-file' and i + 1 < len(sys.argv):\n"
            "        pidfile = sys.argv[i + 1]\n"
            "stop = False\n"
            "def _term(_signum, _frame):\n"
            "    global stop\n"
            "    stop = True\n"
            "signal.signal(signal.SIGTERM, _term)\n"
            "if pidfile:\n"
            "    with open(pidfile, 'w', encoding='utf-8') as f:\n"
            "        f.write(str(os.getpid()) + '\\n')\n"
            "try:\n"
            "    while not stop:\n"
            "        if os.path.exists(trigger):\n"
            "            try:\n"
            "                os.unlink(trigger)\n"
            "            except OSError:\n"
            "                pass\n"
            "            print('LAUNCH', flush=True)\n"
            "            break\n"
            "        time.sleep(0.02)\n"
            "finally:\n"
            "    if pidfile:\n"
            "        try:\n"
            "            with open(pidfile, 'r', encoding='utf-8') as f:\n"
            "                current = f.read().strip()\n"
            "            if current == str(os.getpid()):\n"
            "                os.unlink(pidfile)\n"
            "        except OSError:\n"
            "            pass\n"
        )
    os.chmod(fake_cli, 0o755)

    stub = os.path.join(tmp, "stub-catflix")
    with open(stub, "w", encoding="utf-8") as handle:
        handle.write(
            "#!/usr/bin/env python3\n"
            "import os, sys, time\n"
            "marker = os.environ['FAKE_QL_STUB_MARKER']\n"
            "release = os.environ['FAKE_QL_STUB_RELEASE']\n"
            "with open(marker, 'w', encoding='utf-8') as f:\n"
            "    f.write(' '.join(sys.argv[1:]) + '\\n')\n"
            "deadline = time.monotonic() + 5\n"
            "while not os.path.exists(release) and time.monotonic() < deadline:\n"
            "    time.sleep(0.02)\n"
            "sys.exit(0)\n"
        )
    os.chmod(stub, 0o755)
    return {
        "cli": fake_cli,
        "stub": stub,
        "trigger": os.path.join(tmp, "trigger"),
        "marker": os.path.join(tmp, "stub-marker"),
        "release": os.path.join(tmp, "stub-release"),
    }


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _wait_listener_pid(pidfile: str, old_pid: int | None = None, timeout: float = 4.0) -> int:
    state = {"pid": None}

    def ready() -> bool:
        if not os.path.exists(pidfile):
            return False
        try:
            with open(pidfile, "r", encoding="utf-8") as handle:
                text = handle.read().strip()
            pid = int(text)
        except (OSError, ValueError):
            return False
        if old_pid is not None and pid == old_pid:
            return False
        if not _pid_alive(pid):
            return False
        state["pid"] = pid
        return True

    _wait_until(ready, timeout=timeout, message="QuickLaunch listener pid file")
    return int(state["pid"])


class ZshIntegrationTests(unittest.TestCase):
    def _spawn_shell(self, tmp: str, helpers: dict, extra_env: dict | None = None):
        state = os.path.join(tmp, "quicklaunch.enabled")
        quicklaunch.enable_quicklaunch(state)
        env = _clean_env(
            tmp,
            TMPDIR=tmp,
            CATFLIX_QUICKLAUNCH_STATE_FILE=state,
            CATFLIX_QUICKLAUNCH_LOCK_FILE=os.path.join(tmp, "lock"),
            CATFLIX_QUICKLAUNCH_CLI=helpers["cli"],
            CATFLIX_QUICKLAUNCH_BIN=helpers["stub"],
            FAKE_QL_TRIGGER=helpers["trigger"],
            FAKE_QL_STUB_MARKER=helpers["marker"],
            FAKE_QL_STUB_RELEASE=helpers["release"],
        )
        if extra_env:
            env.update(extra_env)
        shell = PtyShell(env)
        try:
            shell.send("PROMPT=$'\\x40\\x40\\x40 '\n")
            shell.wait_for_prompt()
            shell.send(f"export CATFLIX_QUICKLAUNCH_TTY={shell.tty_name}\n")
            shell.wait_for_prompt()
        except Exception:
            shell.close()
            raise
        return shell, state

    def test_shell_lifecycle_handoff_restart_and_partial_buffer(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            helpers = _make_integration_helpers(tmp)
            shell, _state = self._spawn_shell(tmp, helpers)
            pidfile = os.path.join(tmp, f"catflix-quicklaunch-{os.getuid()}-{shell.proc.pid}.pid")
            try:
                shell.send(f"source {QUICKLAUNCH_ZSH}\n")
                shell.wait_for_prompt()
                pid1 = _wait_listener_pid(pidfile)
                self.assertTrue(_pid_alive(pid1))

                # preexec must stop and release the listener before a command runs.
                shell.clear()
                shell.send("sleep 0.35\n")
                _wait_until(lambda: not _pid_alive(pid1), message="preexec listener stop")
                self.assertFalse(os.path.exists(pidfile))
                shell.wait_for_prompt()
                pid2 = _wait_listener_pid(pidfile, old_pid=pid1)
                self.assertNotEqual(pid1, pid2)

                # A LAUNCH notification runs MattFlix directly in the foreground
                # with --eco; the listener is stopped while MattFlix runs.
                shell.clear()
                open(helpers["trigger"], "w", encoding="utf-8").close()
                _wait_until(lambda: os.path.exists(helpers["marker"]), message="stub MattFlix start")
                with open(helpers["marker"], "r", encoding="utf-8") as handle:
                    self.assertEqual(handle.read().strip(), "--eco")
                _wait_until(lambda: not _pid_alive(pid2), message="listener stopped before MattFlix")
                self.assertFalse(os.path.exists(pidfile))
                open(helpers["release"], "w", encoding="utf-8").close()
                shell.wait_for_prompt()
                pid3 = _wait_listener_pid(pidfile, old_pid=pid2)
                self.assertTrue(_pid_alive(pid3))

                # If the user has typed a partial line, LAUNCH must not replace
                # it or run MattFlix; the listener restarts and the buffer stays.
                os.unlink(helpers["marker"])
                shell.clear()
                shell.send("abc")
                time.sleep(0.08)
                open(helpers["trigger"], "w", encoding="utf-8").close()
                pid4 = _wait_listener_pid(pidfile, old_pid=pid3)
                self.assertNotEqual(pid3, pid4)
                time.sleep(0.15)
                self.assertFalse(os.path.exists(helpers["marker"]))
                shell.clear()
                shell.send("\n")
                shell.wait_for_prompt()
                self.assertIn("command not found", shell.buffer)
                self.assertIn("abc", shell.buffer)
                _wait_listener_pid(pidfile, old_pid=pid4)

                # Unload removes hooks and stops the listener cleanly.
                current_pid = _wait_listener_pid(pidfile, old_pid=pid4)
                shell.clear()
                shell.send("catflix-quicklaunch-unload\n")
                shell.wait_for_prompt()
                _wait_until(lambda: not _pid_alive(current_pid), message="unload listener stop")
            finally:
                shell.close()
                try:
                    if os.path.exists(pidfile):
                        with open(pidfile, "r", encoding="utf-8") as handle:
                            stale = int(handle.read().strip())
                        if _pid_alive(stale):
                            os.kill(stale, signal.SIGKILL)
                except (OSError, ValueError):
                    pass

    def test_tmux_environment_blocks_shell_listener(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            helpers = _make_integration_helpers(tmp)
            shell, _state = self._spawn_shell(tmp, helpers, extra_env={"TMUX": "fake"})
            pidfile = os.path.join(tmp, f"catflix-quicklaunch-{os.getuid()}-{shell.proc.pid}.pid")
            try:
                shell.send(f"source {QUICKLAUNCH_ZSH}\n")
                shell.wait_for_prompt()
                time.sleep(0.25)
                self.assertFalse(os.path.exists(pidfile))
            finally:
                shell.close()


if __name__ == "__main__":
    unittest.main()

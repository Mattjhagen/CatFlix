"""Regression tests for Spotlight ownership, test isolation and cleanup."""

from __future__ import annotations

import io
import os
import tempfile
import time
import unittest
from importlib.machinery import SourceFileLoader
from types import SimpleNamespace
from unittest import mock

import catflix
import spotlight
from tests.test_spotlight import FakeSpec, _event

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONTROLLER = os.path.join(ROOT, "scripts", "vulnwatch-catflix")
controller = SourceFileLoader("vulnwatch_catflix_ownership_tests", CONTROLLER).load_module()


def _wait_until(predicate, timeout: float = 2.5, message: str = "condition") -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.02)
    raise AssertionError(f"timed out waiting for {message}")


class SpotlightOwnershipTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.lock = os.path.join(self.tmp.name, "spotlight.lock")
        self.cleanups = []

    def tearDown(self) -> None:
        for cleanup in reversed(self.cleanups):
            try:
                cleanup()
            except Exception:
                pass

    def _input(self, spec: FakeSpec, lock_file: str | None = None) -> spotlight.SpotlightInput:
        instance = spotlight.SpotlightInput(
            double_click_ms=120,
            rescan_seconds=0.03,
            discovery=spec.discovery,
            opener=spec.opener,
            grabber=spec.grabber,
            stat_fn=spec.stat,
            lock_file=lock_file or self.lock,
            ownership_label="test",
        )
        self.cleanups.append(instance.stop)
        return instance

    def test_second_instance_does_not_open_or_read_and_reports_owner(self) -> None:
        spec = FakeSpec()
        self.cleanups.append(spec.cleanup)
        buttons = "/dev/input/event9"
        pointer = "/dev/input/event10"
        spec.paths = [(buttons, "buttons"), (pointer, "pointer")]
        for path in (buttons, pointer):
            spec.transport_by_path[path] = "bluetooth"
            spec.identity_by_path[path] = "bluetooth:046d:b503:test-mac"

        first = self._input(spec)
        first.start()
        _wait_until(lambda: len(first.active_handles()) == 2, message="first owns devices")
        self.assertEqual(first.connection_state(), "connected")
        self.assertEqual(spec.open_count.get(buttons), 1)
        self.assertEqual(spec.open_count.get(pointer), 1)

        second = self._input(spec)
        second.start()
        _wait_until(
            lambda: second.connection_state() == "owned_by_other",
            message="second sees ownership conflict",
        )
        self.assertEqual(second.active_handles(), [])
        # The competing instance must not keep the same devices open.
        self.assertEqual(spec.open_count.get(buttons), 1)
        self.assertEqual(spec.open_count.get(pointer), 1)
        error = second.safety_error() or ""
        self.assertIn("owned by another", error)
        self.assertIn(str(os.getpid()), error)
        runtime = "\n".join(second.diagnostics_lines())
        self.assertIn("connection_state=owned_by_other", runtime)
        self.assertIn("ownership_error=", runtime)
        self.assertIn("ownership_owner_pid=", runtime)

        # Events go only to the owning instance, never the competing one.
        spec.write(buttons, _event(spotlight.EV_KEY, spotlight.KEY_RIGHT, 1))
        self.assertEqual(first.pop_action(timeout=1.0).kind, "back")
        self.assertIsNone(second.pop_action(timeout=0.1))

        # Diagnostics runs in a separate process; here patch env to the same lock.
        with mock.patch.dict(os.environ, {"CATFLIX_SPOTLIGHT_LOCK_FILE": self.lock}, clear=False):
            report = "\n".join(
                spotlight.spotlight_diagnostics_lines(dev_root="/dev/input")
            )
        self.assertIn("spotlight_ownership=owned_by_this_process", report)

        # When the owner exits, the waiting instance can take over safely.
        first.stop()
        _wait_until(lambda: second.connection_state() == "connected", message="ownership takeover")
        self.assertEqual(len(second.active_handles()), 2)
        self.assertEqual(spec.open_count.get(buttons), 2)
        spec.write(buttons, _event(spotlight.EV_KEY, spotlight.KEY_LEFT, 1))
        self.assertEqual(second.pop_action(timeout=1.0).kind, "next")

    def test_ownership_lock_works_for_bluetooth_and_usb_fallback(self) -> None:
        spec = FakeSpec()
        self.cleanups.append(spec.cleanup)
        bt_buttons = "/dev/input/event71"
        bt_pointer = "/dev/input/event72"
        spec.paths = [(bt_buttons, "buttons"), (bt_pointer, "pointer")]
        for path in (bt_buttons, bt_pointer):
            spec.transport_by_path[path] = "bluetooth"
            spec.identity_by_path[path] = "bluetooth:046d:b503:test-mac"
        instance = self._input(spec)
        instance.start()
        self.assertEqual(instance.selected_transport(), "bluetooth")
        self.assertEqual(
            {info.path for info, _grabbed in instance.active_handles()},
            {bt_buttons, bt_pointer},
        )

        # Without Bluetooth, the USB fallback still works under the same lock.
        instance.stop()
        usb_spec = FakeSpec()
        self.cleanups.append(usb_spec.cleanup)
        usb_path = "/dev/input/event55"
        usb_spec.paths = [(usb_path, "buttons")]
        usb_spec.transport_by_path[usb_path] = "usb"
        usb = self._input(usb_spec)
        usb.start()
        self.assertEqual(usb.selected_transport(), "usb")
        self.assertEqual(usb.connection_state(), "connected")
        self.assertEqual(len(usb.active_handles()), 1)

    def test_controller_fails_closed_with_clear_owner_message(self) -> None:
        class OwnedElsewhereSpot:
            def start(self):
                return True

            def stop(self):
                pass

            def safety_error(self):
                return (
                    "Spotlight input devices are owned by another MattFlix/controller instance "
                    "(pid 1234: python3 catflix.py); only one instance can control the remote"
                )

        out = io.StringIO()
        with tempfile.NamedTemporaryFile() as fake_catflix, mock.patch.object(
            controller.shutil, "which", return_value="/usr/bin/ssh"
        ):
            # The local first run returns the explicit interactive request so the
            # controller then tries to start its own Spotlight ownership.
            calls = []

            def runner(cmd):
                calls.append(list(cmd))
                return controller.INTERACTIVE_REQUEST_EXIT_CODE

            rc = controller.run_controller(
                host="r510",
                ssh_bin="ssh",
                remote_bin="vulnwatch",
                tmux_session="vulnwatch",
                catflix_script=fake_catflix.name,
                runner=runner,
                out=out,
                enable_spotlight=True,
                spotlight=OwnedElsewhereSpot(),
            )
        self.assertEqual(rc, 2)
        self.assertEqual(len(calls), 1)
        self.assertIn("owned by another", out.getvalue())
        self.assertIn("Refusing to forward Spotlight events", out.getvalue())


class RecordingIsolationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        try:
            cls.rg = SourceFileLoader(
                "catflix_record_gifs_tests",
                os.path.join(ROOT, "scripts", "record_gifs.py"),
            ).load_module()
        except SystemExit as exc:  # Pillow missing
            raise unittest.SkipTest(f"record_gifs unavailable: {exc}")
        cls.bm = SourceFileLoader(
            "catflix_benchmark_profiles_tests",
            os.path.join(ROOT, "scripts", "benchmark_profiles.py"),
        ).load_module()

    def test_record_gifs_disables_spotlight_and_battery(self) -> None:
        argv = self.rg.app_argv("--channel", "6")
        self.assertIn("--no-spotlight", argv)
        env = self.rg.record_env()
        self.assertEqual(env.get("CATFLIX_DISABLE_SPOTLIGHT"), "1")
        self.assertEqual(env.get("CATFLIX_DISABLE_BATTERY"), "1")

        with mock.patch.object(
            self.rg, "_tmux", return_value=SimpleNamespace(returncode=0, stderr="")
        ) as tmux:
            session = self.rg.start_app_session("unit", argv, 80, 30)
            new_session_call = tmux.call_args_list[-1][0]
            command = new_session_call[-1]
            self.assertIn("CATFLIX_DISABLE_SPOTLIGHT=1", command)
            self.assertIn("CATFLIX_DISABLE_BATTERY=1", command)
            self.assertIn("--no-spotlight", command)
            self.assertIn(session, self.rg._ACTIVE_SESSIONS)
            self.rg.cleanup_sessions()
            self.assertNotIn(session, self.rg._ACTIVE_SESSIONS)
            names = [call[0][0] for call in tmux.call_args_list]
            self.assertIn("kill-session", names)
            self.assertEqual(names[-1], "kill-server")

    def test_benchmark_subprocess_disables_spotlight_and_battery(self) -> None:
        env = self.bm.benchmark_env("/tmp/stats.json", "/tmp/state.json")
        self.assertEqual(env.get("CATFLIX_DISABLE_SPOTLIGHT"), "1")
        self.assertEqual(env.get("CATFLIX_DISABLE_BATTERY"), "1")
        cmd = self.bm.benchmark_command("eco", "6")
        self.assertIn("--no-spotlight", cmd)

    def test_battery_disable_env_and_no_spotlight(self) -> None:
        args = catflix.parse_args([])
        with mock.patch.dict(os.environ, {"CATFLIX_DISABLE_BATTERY": "1"}, clear=False):
            self.assertFalse(catflix._battery_enabled_for_args(args))
        off = catflix.parse_args(["--no-spotlight"])
        self.assertFalse(catflix._battery_enabled_for_args(off))
        with mock.patch.dict(
            os.environ,
            {"CATFLIX_DISABLE_SPOTLIGHT": "", "CATFLIX_DISABLE_BATTERY": "",
             "SSH_CONNECTION": "", "SSH_TTY": "", "SSH_CLIENT": "",
             "CATFLIX_SPOTLIGHT_ALLOW_SSH": ""},
            clear=False,
        ):
            self.assertTrue(catflix._battery_enabled_for_args(catflix.parse_args([])))

    def test_ssh_preview_disables_spotlight_and_battery_by_default(self) -> None:
        env = {
            "SSH_CONNECTION": "203.0.113.9 55555 100.66.125.34 22",
            "SSH_TTY": "", "SSH_CLIENT": "",
            "CATFLIX_DISABLE_SPOTLIGHT": "", "CATFLIX_DISABLE_BATTERY": "",
            "CATFLIX_SPOTLIGHT_ALLOW_SSH": "",
        }
        with mock.patch.dict(os.environ, env, clear=False):
            args = catflix.parse_args([])
            self.assertFalse(catflix._spotlight_enabled_for_args(args))
            self.assertFalse(catflix._battery_enabled_for_args(args))
            report = catflix._diagnostics_report(args)
            self.assertIn("SSH Spotlight guard: active", report)
            self.assertIn("Spotlight input: enabled=no", report)
        with mock.patch.dict(os.environ, {**env, "CATFLIX_SPOTLIGHT_ALLOW_SSH": "1"}, clear=False):
            args = catflix.parse_args([])
            self.assertTrue(catflix._spotlight_enabled_for_args(args))
            self.assertTrue(catflix._battery_enabled_for_args(args))

    def test_controller_no_spotlight_and_ssh_guard(self) -> None:
        local = {"SSH_CONNECTION": "", "SSH_TTY": "", "SSH_CLIENT": "",
                 "CATFLIX_DISABLE_SPOTLIGHT": "", "CATFLIX_SPOTLIGHT_ALLOW_SSH": ""}
        self.assertTrue(controller.spotlight_enabled_for_environment(False, local))
        self.assertFalse(controller.spotlight_enabled_for_environment(True, local))
        ssh = {**local, "SSH_CONNECTION": "203.0.113.9 55555 100.66.125.34 22"}
        self.assertFalse(controller.spotlight_enabled_for_environment(False, ssh))
        self.assertTrue(controller.spotlight_enabled_for_environment(
            False, {**ssh, "CATFLIX_SPOTLIGHT_ALLOW_SSH": "1"}
        ))
        self.assertFalse(controller.spotlight_enabled_for_environment(
            False, {**local, "CATFLIX_DISABLE_SPOTLIGHT": "1"}
        ))
        cmd = controller.catflix_command("/x/catflix.py", host="r510", python="python3", no_spotlight=True)
        self.assertIn("--no-spotlight", cmd)
        self.assertNotIn("--no-spotlight", controller.catflix_command("/x/catflix.py", python="python3"))


if __name__ == "__main__":
    unittest.main()

"""Tests for the Kali-owned VulnWatch/MattFlix terminal controller."""

from __future__ import annotations

import io
import os
import sys
import tempfile
import unittest
from importlib.machinery import SourceFileLoader
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "vulnwatch-catflix")
controller = SourceFileLoader("vulnwatch_catflix_controller", SCRIPT).load_module()


class ControllerCommandTests(unittest.TestCase):
    def test_validate_host_and_remote_bin_reject_injection(self) -> None:
        for host in ("r510", "matt@100.66.125.34", "r510.example.net"):
            self.assertIsNone(controller.validate_host(host), host)
        for host in ("", "   ", "-oProxyCommand=evil", "r510; rm -rf /", "r510 --foo", "host\nnext"):
            self.assertIsNotNone(controller.validate_host(host), host)
        for remote in ("vulnwatch", "/opt/vulnwatch/bin/vulnwatch"):
            self.assertIsNone(controller.validate_remote_bin(remote), remote)
        for remote in ("", "-x", "vulnwatch; id", "vulnwatch tui", "$(id)"):
            self.assertIsNotNone(controller.validate_remote_bin(remote), remote)

    def test_ssh_command_is_fixed_scoped_tty_with_host_key_checks(self) -> None:
        cmd = controller.build_ssh_command(host="r510", remote_bin="vulnwatch", ssh_bin="/usr/bin/ssh")
        self.assertEqual(
            cmd,
                        [
                "/usr/bin/ssh", "-t", "r510", "tmux", "attach-session", "-t", "vulnwatch-tui",
            ],
        )
        legacy = controller.build_ssh_command(
            host="r510", remote_bin="vulnwatch", ssh_bin="/usr/bin/ssh", tmux_session=""
        )
        self.assertEqual(
            legacy,
            [
                "/usr/bin/ssh", "-t", "r510", "env",
                "VULNWATCH_CATFLIX_HANDOFF=signal", "vulnwatch", "tui",
            ],
        )
        joined = " ".join(cmd)
        self.assertNotIn("StrictHostKeyChecking", joined)
        self.assertNotIn("UserKnownHostsFile", joined)
        self.assertNotIn("PasswordAuthentication", joined)
        self.assertNotIn("sshpass", joined)
        with self.assertRaises(ValueError):
            controller.build_ssh_command(host="-oProxyCommand=bad")
        with self.assertRaises(ValueError):
            controller.build_ssh_command(remote_bin="vulnwatch; id")

    def test_local_catflix_command_starts_locally_and_offline_is_explicit(self) -> None:
        live = controller.catflix_command("/home/matt/CatFlix/catflix.py", host="r510", offline=False, python="python3")
        self.assertEqual(
            live,
            [
                "python3", "/home/matt/CatFlix/catflix.py", "--no-logo", "--vulnwatch",
                "--mode", "eco", "--vulnwatch-host", "r510", "--resume-last",
                "--vulnwatch-tmux-session", "vulnwatch-tui",
            ],
        )
        self.assertNotIn("--open-guide", live)
        self.assertNotIn("--vulnwatch-status", live)
        offline = controller.catflix_command(
            "/home/matt/CatFlix/catflix.py", host="r510", offline=True, python="python3", open_guide=True,
        )
        self.assertIn("R510 r510 OFFLINE - local entertainment only", offline)
        self.assertIn("--open-guide", offline)
        self.assertIn("--vulnwatch", offline)
        self.assertNotIn("--vulnwatch-tmux-session", offline)

    def test_invalid_configuration_fails_cleanly_without_runner(self) -> None:
        called = []

        def runner(cmd):
            called.append(cmd)
            return 0

        with tempfile.NamedTemporaryFile() as fake_catflix:
            for bad_host in ("-oProxyCommand=x", "r510;id", ""):
                out = io.StringIO()
                rc = controller.run_controller(
                    host=bad_host, runner=runner, out=out, catflix_script=fake_catflix.name,
                )
                self.assertEqual(rc, 2)
                self.assertIn("controller:", out.getvalue())
            out = io.StringIO()
            rc = controller.run_controller(
                host="r510", remote_bin="bad;id", runner=runner, out=out, catflix_script=fake_catflix.name,
            )
            self.assertEqual(rc, 2)
            with mock.patch.object(controller.shutil, "which", return_value=None):
                out = io.StringIO()
                rc = controller.run_controller(host="r510", runner=runner, out=out, catflix_script=fake_catflix.name)
                self.assertEqual(rc, 2)
                self.assertIn("SSH client", out.getvalue())
            out = io.StringIO()
            rc = controller.run_controller(
                host="r510", runner=runner, out=out, catflix_script=os.path.join(ROOT, "missing-catflix.py"),
            )
            self.assertEqual(rc, 2)
            self.assertIn("MattFlix was not found", out.getvalue())
        self.assertEqual(called, [])


class ControllerLoopTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.NamedTemporaryFile(delete=False)
        self.temp.close()
        patcher = mock.patch.object(controller.shutil, "which", return_value="/usr/bin/ssh")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(lambda: os.unlink(self.temp.name))

    def _run(self, statuses):
        calls = []
        statuses = list(statuses)

        def runner(cmd):
            calls.append(list(cmd))
            value = statuses.pop(0)
            if isinstance(value, BaseException):
                raise value
            return value

        out = io.StringIO()
        rc = controller.run_controller(
            host="r510", ssh_bin="ssh", remote_bin="vulnwatch",
            catflix_script=self.temp.name, runner=runner, out=out,
        )
        return rc, calls, out.getvalue()

    def test_local_first_startup_and_clean_quit_without_ssh(self) -> None:
        rc, calls, output = self._run([0])
        self.assertEqual(rc, 0)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0], sys.executable)
        self.assertIn("--resume-last", calls[0])
        self.assertNotIn("--open-guide", calls[0])
        self.assertNotIn("--vulnwatch-status", calls[0])
        self.assertEqual(sum(1 for c in calls if c[0] == "ssh"), 0)
        self.assertIn("Starting local MattFlix", output)
        self.assertIn("Controller exiting", output)

    def test_explicit_guide_selection_attaches_then_quit_exits_controller(self) -> None:
        rc, calls, output = self._run([
            controller.INTERACTIVE_REQUEST_EXIT_CODE,
            controller.HANDOFF_EXIT_CODE,
            0,
        ])
        self.assertEqual(rc, 0)
        self.assertEqual([c[0] for c in calls], [sys.executable, "ssh", sys.executable])
        self.assertIn("--resume-last", calls[0])
        ssh = calls[1]
        self.assertIn("tmux", ssh)
        self.assertIn("attach-session", ssh)
        self.assertNotIn("new-session", ssh)
        self.assertIn("--open-guide", calls[2])
        self.assertIn("--vulnwatch-guide-channel", calls[2])
        self.assertIn("vulnwatch", calls[2])
        self.assertIn("Opening local MattFlix guide", output)
        # Quitting the guide does not reconnect to interactive VulnWatch.
        self.assertEqual(sum(1 for c in calls if c[0] == "ssh"), 1)
        self.assertEqual(sum(1 for c in calls if "--resume-last" in c), 1)

    def test_repeated_explicit_selection_and_detach_does_not_duplicate(self) -> None:
        rc, calls, _output = self._run([
            controller.INTERACTIVE_REQUEST_EXIT_CODE,
            controller.HANDOFF_EXIT_CODE,
            controller.INTERACTIVE_REQUEST_EXIT_CODE,
            controller.HANDOFF_EXIT_CODE,
            0,
        ])
        self.assertEqual(rc, 0)
        self.assertEqual([c[0] for c in calls], [sys.executable, "ssh", sys.executable, "ssh", sys.executable])
        ssh_calls = [c for c in calls if c[0] == "ssh"]
        self.assertEqual(len(ssh_calls), 2)
        for cmd in ssh_calls:
            self.assertIn("attach-session", cmd)
            self.assertNotIn("new-session", cmd)

    def test_interactive_ssh_failure_opens_offline_once_and_exits(self) -> None:
        rc, calls, output = self._run([
            controller.INTERACTIVE_REQUEST_EXIT_CODE, 255, 0,
        ])
        self.assertEqual(rc, 1)
        self.assertEqual([c[0] for c in calls], [sys.executable, "ssh", sys.executable])
        self.assertIn("OFFLINE - local entertainment only", " ".join(calls[2]))
        self.assertIn("--open-guide", calls[2])
        self.assertIn("unavailable", output)
        self.assertIn("R510", output)
        self.assertEqual(sum(1 for c in calls if c[0] == "ssh"), 1)

    def test_initial_local_nonzero_exit_is_reported_without_ssh(self) -> None:
        rc, calls, output = self._run([3])
        self.assertEqual(rc, 3)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0], sys.executable)
        self.assertIn("MattFlix exited with status 3", output)
        self.assertEqual(sum(1 for c in calls if c[0] == "ssh"), 0)

    def test_ctrl_c_during_initial_local_catflix_returns_130(self) -> None:
        rc, calls, _output = self._run([KeyboardInterrupt()])
        self.assertEqual(rc, 130)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0], sys.executable)

    def test_ctrl_c_during_ssh_returns_130(self) -> None:
        rc, calls, _output = self._run([controller.INTERACTIVE_REQUEST_EXIT_CODE, KeyboardInterrupt()])
        self.assertEqual(rc, 130)
        self.assertEqual(len(calls), 2)

    def test_remote_normal_exit_returns_zero_without_reconnect(self) -> None:
        rc, calls, _output = self._run([controller.INTERACTIVE_REQUEST_EXIT_CODE, 0])
        self.assertEqual(rc, 0)
        self.assertEqual([c[0] for c in calls], [sys.executable, "ssh"])
        self.assertEqual(sum(1 for c in calls if c[0] == "ssh"), 1)


if __name__ == "__main__":
    unittest.main()

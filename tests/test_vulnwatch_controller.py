"""Tests for the Kali-owned VulnWatch/CatFlix terminal controller."""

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
                "/usr/bin/ssh", "-t", "r510",
                "tmux", "attach-session", "-t", "vulnwatch",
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

    def test_local_catflix_command_uses_outer_cli_and_offline_status(self) -> None:
        live = controller.catflix_command("/home/matt/CatFlix/catflix.py", host="r510", offline=False, python="python3")
        self.assertEqual(
            live,
            [
                "python3", "/home/matt/CatFlix/catflix.py", "--no-logo", "--vulnwatch",
                "--open-guide", "--mode", "eco", "--vulnwatch-status",
                "R510 r510 CONNECTED - read-only CH 00", "--vulnwatch-host", "r510",
                "--vulnwatch-tmux-session", "vulnwatch",
            ],
        )
        offline = controller.catflix_command("/home/matt/CatFlix/catflix.py", host="r510", offline=True, python="python3")
        self.assertIn("R510 r510 OFFLINE - local entertainment only", offline)
        self.assertIn("--open-guide", offline)
        self.assertIn("--vulnwatch", offline)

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
            self.assertIn("CatFlix was not found", out.getvalue())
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

    def test_c_signal_opens_local_guide_then_reconnects(self) -> None:
        rc, calls, output = self._run([42, 0, 0])
        self.assertEqual(rc, 0)
        self.assertEqual(len(calls), 3)
        self.assertEqual(calls[0][0], "ssh")
        self.assertIn("tmux", calls[0])
        self.assertIn("attach-session", calls[0])
        self.assertEqual(calls[1][0], sys.executable)
        self.assertIn("--open-guide", calls[1])
        self.assertIn("CONNECTED", " ".join(calls[1]))
        self.assertEqual(calls[2][0], "ssh")
        self.assertIn("Opening local CatFlix guide", output)
        # One SSH process at a time; no background/duplicate launches.
        self.assertEqual(sum(1 for c in calls if c[0] == "ssh"), 2)
        self.assertEqual(sum(1 for c in calls if "--open-guide" in c), 1)

    def test_offline_r510_opens_local_catflix_once_with_status(self) -> None:
        rc, calls, output = self._run([255, 0])
        self.assertEqual(rc, 1)
        self.assertEqual(len(calls), 2)
        self.assertIn("OFFLINE - local entertainment only", " ".join(calls[1]))
        self.assertIn("unavailable", output)
        self.assertIn("R510", output)

    def test_offline_after_handoff_does_not_loop_or_duplicate(self) -> None:
        rc, calls, output = self._run([42, 0, 255, 0])
        self.assertEqual(rc, 1)
        self.assertEqual([c[0] for c in calls], ["ssh", sys.executable, "ssh", sys.executable])
        self.assertIn("CONNECTED", " ".join(calls[1]))
        self.assertIn("OFFLINE", " ".join(calls[3]))

    def test_catflix_nonzero_exit_is_reported(self) -> None:
        rc, calls, output = self._run([42, 3])
        self.assertEqual(rc, 3)
        self.assertEqual(len(calls), 2)
        self.assertIn("CatFlix exited with status 3", output)

    def test_ctrl_c_during_ssh_returns_130_without_launching_catflix(self) -> None:
        rc, calls, _output = self._run([KeyboardInterrupt()])
        self.assertEqual(rc, 130)
        self.assertEqual(len(calls), 1)

    def test_ctrl_c_during_catflix_returns_130(self) -> None:
        rc, calls, _output = self._run([42, KeyboardInterrupt()])
        self.assertEqual(rc, 130)
        self.assertEqual(len(calls), 2)

    def test_remote_normal_exit_returns_zero_without_extra_processes(self) -> None:
        rc, calls, _output = self._run([0])
        self.assertEqual(rc, 0)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0], "ssh")


if __name__ == "__main__":
    unittest.main()

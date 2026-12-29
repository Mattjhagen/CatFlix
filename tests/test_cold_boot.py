"""Tests for dedicated tty4 session preparation, single-instance lock and helpers."""

from __future__ import annotations

import contextlib
import fcntl
import getpass
import io
import json
import os
import pty
import select
import signal
import stat
import subprocess
import sys
import tempfile
import termios
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import catflix  # noqa: E402
import quicklaunch  # noqa: E402

INSTALLER = ROOT / "scripts" / "install-coldboot-recovery.sh"
SESSION = ROOT / "scripts" / "catflix-tty4-session"
RECONNECT = ROOT / "scripts" / "catflix-spotlight-reconnect"
REBOOT_CHECK = ROOT / "scripts" / "verify-reboot-acceptance.sh"

LEGACY_MARK = "# >>> MattFlix cold-boot recovery (V2.5 tty4 only) >>>"
LEGACY_END = "# <<< MattFlix cold-boot recovery (V2.5 tty4 only) <<<"


class SingleInstanceTests(unittest.TestCase):
    def test_lock_blocks_second_instance_and_releases(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            lock = os.path.join(tmp, "instance.lock")
            first = catflix.acquire_instance_lock(lock)
            self.assertIsNotNone(first)
            self.assertIsNone(catflix.acquire_instance_lock(lock))
            catflix.release_instance_lock(first)
            second = catflix.acquire_instance_lock(lock)
            self.assertIsNotNone(second)
            catflix.release_instance_lock(second)

    def test_lock_path_override(self) -> None:
        with mock.patch.dict(os.environ, {"CATFLIX_INSTANCE_LOCK_FILE": "~/tmp/custom.lock"}, clear=False):
            self.assertEqual(
                catflix.instance_lock_path(),
                os.path.abspath(os.path.expanduser("~/tmp/custom.lock")),
            )

    def test_main_refuses_root(self) -> None:
        stderr = io.StringIO()
        with mock.patch.object(catflix.os, "geteuid", return_value=0), contextlib.redirect_stderr(stderr):
            rc = catflix.main(["--channel", "mice"])
        self.assertEqual(rc, 1)
        self.assertIn("not root", stderr.getvalue())


class ColdBootInstallerTests(unittest.TestCase):
    def _make_env(self, base: Path):
        home = base / "home"
        home.mkdir()
        systemd_dir = base / "systemd"
        systemd_dir.mkdir()
        zshrc = home / ".zshrc"
        zshrc.write_text("export KEEP=1\n# existing line\n", encoding="utf-8")
        log = base / "systemctl.log"
        systemctl = base / "fake-systemctl"
        systemctl.write_text(
            "#!/usr/bin/env bash\nprintf '%s\\n' \"$*\" >> \"$CATFLIX_SYSTEMCTL_LOG\"\n",
            encoding="utf-8",
        )
        systemctl.chmod(0o755)
        env = os.environ.copy()
        env.update({
            "HOME": str(home),
            "CATFLIX_SYSTEMD_DIR": str(systemd_dir),
            "CATFLIX_SYSTEMCTL": str(systemctl),
            "CATFLIX_SYSTEMCTL_LOG": str(log),
            "CATFLIX_BACKUP_ROOT": str(base / "backups"),
            "CATFLIX_ZSHRC": str(zshrc),
            "CATFLIX_USER_HELPER_DIR": str(home / ".local/libexec/catflix-boot"),
            "CATFLIX_USER_UNIT_DIR": str(home / ".config/systemd/user"),
            "CATFLIX_CONFIG_DIR": str(home / ".config/catflix"),
        })
        return env, home, systemd_dir, zshrc, log

    def _run(self, env, *args):
        return subprocess.run(
            ["bash", str(INSTALLER), *args],
            env=env, capture_output=True, text=True, timeout=30,
        )

    def test_dry_run_changes_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env, home, systemd_dir, zshrc, log = self._make_env(Path(tmp))
            original = zshrc.read_text(encoding="utf-8")
            proc = self._run(env, "--dry-run")
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertIn("mattflix-tty4.service", proc.stdout)
            self.assertIn("mattflix-console-vt.service", proc.stdout)
            self.assertNotIn("getty@tty4.service.d/10-mattflix-autologin.conf: install", proc.stdout)
            self.assertEqual(zshrc.read_text(encoding="utf-8"), original)
            self.assertFalse((systemd_dir / "mattflix-tty4.service").exists())
            self.assertFalse((systemd_dir / "mattflix-console-vt.service").exists())
            self.assertFalse((home / ".config/catflix/coldboot.enabled").exists())
            self.assertFalse(log.exists())

    def test_apply_installs_dedicated_session_no_autologin_and_rollback_is_clean(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            env, home, systemd_dir, zshrc, log = self._make_env(base)
            # Simulate leftovers from the earlier autologin meeting plan.
            legacy_getty = systemd_dir / "getty@tty4.service.d/10-mattflix-autologin.conf"
            legacy_getty.parent.mkdir()
            legacy_getty.write_text("ExecStart=-/usr/sbin/agetty --autologin matt - ${TERM}\n", encoding="utf-8")
            with zshrc.open("a", encoding="utf-8") as handle:
                handle.write(f"\n{LEGACY_MARK}\nlegacy helper\n{LEGACY_END}\n")
            user = getpass.getuser()
            proc = self._run(env, "--apply")
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

            unit = systemd_dir / "mattflix-tty4.service"
            vt_unit = systemd_dir / "mattflix-console-vt.service"
            self.assertTrue(unit.is_file())
            self.assertTrue(vt_unit.is_file())
            unit_text = unit.read_text(encoding="utf-8")
            self.assertIn(f"User={user}", unit_text)
            self.assertIn("PAMName=login", unit_text)
            self.assertIn("TTYPath=/dev/tty4", unit_text)
            self.assertIn("StandardInput=tty", unit_text)
            self.assertNotIn("TTYRows=30", unit_text)
            self.assertNotIn("TTYColumns=80", unit_text)
            self.assertIn("calibrates the console", unit_text)
            self.assertNotIn("--autologin", unit_text)
            self.assertNotIn("ExecStart=-/usr/sbin/agetty", unit_text)
            self.assertFalse(legacy_getty.exists())
            vt_text = vt_unit.read_text(encoding="utf-8")
            self.assertIn("Wants=mattflix-tty4.service", vt_text)
            self.assertNotIn("Wants=getty@tty4.service", vt_text)

            helper = home / ".local/libexec/catflix-boot/catflix-tty4-session"
            reconnect = home / ".local/libexec/catflix-boot/catflix-spotlight-reconnect"
            self.assertTrue(helper.is_file() and os.access(helper, os.X_OK))
            self.assertTrue(reconnect.is_file() and os.access(reconnect, os.X_OK))
            self.assertTrue((home / ".config/systemd/user/mattflix-spotlight-reconnect.service").is_file())
            self.assertTrue((home / ".config/systemd/user/mattflix-spotlight-reconnect.timer").is_file())
            state = home / ".config/catflix/coldboot.enabled"
            self.assertEqual(state.read_text(encoding="utf-8").strip(), "enabled")
            self.assertEqual(stat.S_IMODE(state.stat().st_mode), 0o600)
            text = zshrc.read_text(encoding="utf-8")
            self.assertIn("export KEEP=1", text)
            self.assertNotIn(LEGACY_MARK, text)
            self.assertNotIn("legacy helper", text)
            syntax = subprocess.run(["zsh", "-n", str(zshrc)], capture_output=True, text=True, timeout=10)
            self.assertEqual(syntax.returncode, 0, syntax.stderr)
            log_text = log.read_text(encoding="utf-8")
            self.assertIn("daemon-reload", log_text)
            self.assertIn("disable getty@tty4.service", log_text)
            self.assertIn("enable mattflix-tty4.service mattflix-console-vt.service", log_text)
            self.assertIn("--user enable --now mattflix-spotlight-reconnect.timer", log_text)
            self.assertNotIn("enable getty@tty4.service", log_text)
            backup_dir = (base / "backups/coldboot-latest").read_text().strip()
            self.assertTrue((Path(backup_dir) / "zshrc.before").is_file())

            # Idempotent second apply, then rollback preserves unrelated zsh content.
            proc = self._run(env, "--apply")
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            with zshrc.open("a", encoding="utf-8") as handle:
                handle.write("export AFTER_ROLLBACK=1\n")
            proc = self._run(env, "--rollback")
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertFalse(legacy_getty.exists())
            self.assertFalse(unit.exists())
            self.assertFalse(vt_unit.exists())
            self.assertFalse(helper.exists())
            self.assertFalse(reconnect.exists())
            self.assertFalse(state.exists())
            self.assertFalse((home / ".config/systemd/user/mattflix-spotlight-reconnect.timer").exists())
            self.assertFalse((home / ".config/systemd/user/mattflix-spotlight-reconnect.service").exists())
            text = zshrc.read_text(encoding="utf-8")
            self.assertIn("export KEEP=1", text)
            self.assertIn("export AFTER_ROLLBACK=1", text)
            self.assertNotIn(LEGACY_MARK, text)
            log_text = log.read_text(encoding="utf-8")
            self.assertIn("disable --now mattflix-tty4.service mattflix-console-vt.service", log_text)
            self.assertIn("--user disable --now mattflix-spotlight-reconnect.timer", log_text)



class Tty4SessionTests(unittest.TestCase):
    def _fake_launcher(self, path: Path) -> None:
        path.write_text(
            "#!/usr/bin/env python3\n"
            "import json, os, sys, time\n"
            "with open(os.environ['FAKE_SESSION_LOG'], 'a', encoding='utf-8') as h:\n"
            "    h.write(json.dumps(sys.argv[1:]) + '\\n')\n"
            "print('FAKE_APP_START ' + ' '.join(sys.argv[1:]), flush=True)\n"
            "time.sleep(float(os.environ.get('FAKE_APP_SLEEP', '0.05')))\n",
            encoding="utf-8",
        )
        path.chmod(0o755)

    def _fake_quicklaunch(self, path: Path) -> None:
        path.write_text(
            "#!/usr/bin/env python3\n"
            "import os, sys, time\n"
            "marker = os.environ['FAKE_QL_MARKER']\n"
            "if not os.path.exists(marker):\n"
            "    open(marker, 'w', encoding='utf-8').write('1')\n"
            "    time.sleep(float(os.environ.get('FAKE_QL_DELAY', '0.1')))\n"
            "    print('LAUNCH', flush=True)\n"
            "    time.sleep(0.5)\n"
            "else:\n"
            "    time.sleep(30)\n",
            encoding="utf-8",
        )
        path.chmod(0o755)

    def _pty_run(self, env: dict, *, send_enter: bool = False, timeout: float = 8.0):
        master, slave = pty.openpty()
        fcntl.ioctl(slave, termios.TIOCSWINSZ, b"\x1e\x00\x50\x00\x00\x00\x00\x00")
        tty_name = os.ttyname(slave)
        env = dict(env)
        env["CATFLIX_SESSION_TTY"] = tty_name

        def preexec() -> None:
            os.setsid()
            fcntl.ioctl(0, termios.TIOCSCTTY, 0)

        proc = subprocess.Popen(
            [sys.executable, str(SESSION)],
            stdin=slave, stdout=slave, stderr=slave,
            env=env, preexec_fn=preexec, close_fds=True,
        )
        os.close(slave)
        output = ""
        entered = 0
        deadline = time.monotonic() + timeout
        try:
            while time.monotonic() < deadline:
                ready, _, _ = select.select([master], [], [], 0.05)
                if ready:
                    try:
                        chunk = os.read(master, 65536)
                    except OSError:
                        chunk = b""
                    if chunk:
                        output += chunk.decode("utf-8", "replace")
                if send_enter and output.count("MattFlix is closed.") > entered:
                    entered = output.count("MattFlix is closed.")
                    if entered == 1:
                        os.write(master, b"\r")
                if proc.poll() is not None:
                    break
                if send_enter and entered >= 2:
                    # Second idle screen reached; stop the service cleanly.
                    proc.send_signal(signal.SIGTERM)
                    send_enter = False
            if proc.poll() is None:
                proc.send_signal(signal.SIGTERM)
            try:
                rc = proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                rc = proc.wait(timeout=2)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=2)
            try:
                os.close(master)
            except OSError:
                pass
        return rc, output, tty_name

    def test_allowed_reason_blocks_root_missing_state_and_forbidden_env(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env = {"HOME": tmp, "PATH": os.environ.get("PATH", ""), "CATFLIX_COLDBOOT_STATE_FILE": str(Path(tmp) / "missing")}
            import importlib.machinery
            import importlib.util

            loader = importlib.machinery.SourceFileLoader("catflix_tty4_session", str(SESSION))
            spec = importlib.util.spec_from_loader(loader.name, loader)
            assert spec is not None
            module = importlib.util.module_from_spec(spec)
            loader.exec_module(module)
            self.assertIn("missing", module.allowed_reason("/dev/tty4", env))
            state = Path(tmp) / "enabled"
            state.write_text("enabled\n", encoding="utf-8")
            env["CATFLIX_COLDBOOT_STATE_FILE"] = str(state)
            self.assertIn("SSH_CONNECTION", module.allowed_reason("/dev/tty4", {**env, "SSH_CONNECTION": "x"}))
            self.assertEqual(module.allowed_reason("/dev/tty4", env), "")
            with mock.patch.object(os, "geteuid", return_value=0):
                self.assertIn("root", module.allowed_reason("/dev/tty4", env))

    def test_pty_starts_app_once_then_idle_enter_restarts_without_shell(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            launcher = base / "mattflix"
            self._fake_launcher(launcher)
            log = base / "launches.jsonl"
            state = base / "coldboot.enabled"
            state.write_text("enabled\n", encoding="utf-8")
            env = {
                "HOME": tmp,
                "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                "TERM": "linux",
                "LANG": "C.UTF-8",
                "CATFLIX_COLDBOOT_STATE_FILE": str(state),
                "CATFLIX_SESSION_LAUNCHER": str(launcher),
                "CATFLIX_SESSION_QUICKLAUNCH_CLI": str(base / "no-quicklaunch"),
                "FAKE_SESSION_LOG": str(log),
                "XDG_RUNTIME_DIR": tmp,
            }
            rc, output, tty_name = self._pty_run(env, send_enter=True)
            self.assertEqual(rc, 0, output)
            lines = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(lines, [[], []])
            self.assertGreaterEqual(output.count("MattFlix is closed."), 2)
            self.assertIn("authenticated login console", output)
            self.assertIn("FAKE_APP_START", output)
            self.assertNotIn("zsh", output.lower())

    def test_quicklaunch_launch_uses_eco_and_wrapper_is_idle_owner(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            launcher = base / "mattflix"
            self._fake_launcher(launcher)
            ql = base / "catflix-quicklaunch"
            self._fake_quicklaunch(ql)
            log = base / "launches.jsonl"
            state = base / "coldboot.enabled"
            state.write_text("enabled\n", encoding="utf-8")
            env = {
                "HOME": tmp,
                "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                "TERM": "linux",
                "LANG": "C.UTF-8",
                "CATFLIX_COLDBOOT_STATE_FILE": str(state),
                "CATFLIX_SESSION_LAUNCHER": str(launcher),
                "CATFLIX_SESSION_QUICKLAUNCH_CLI": str(ql),
                "FAKE_SESSION_LOG": str(log),
                "FAKE_QL_MARKER": str(base / "ql.marker"),
                "FAKE_QL_DELAY": "0.1",
                "XDG_RUNTIME_DIR": tmp,
            }
            # Start manually to inspect the wrapper as QuickLaunch owner while idle.
            master, slave = pty.openpty()
            tty_name = os.ttyname(slave)
            env["CATFLIX_SESSION_TTY"] = tty_name

            def preexec() -> None:
                os.setsid()
                fcntl.ioctl(0, termios.TIOCSCTTY, 0)

            proc = subprocess.Popen(
                [sys.executable, str(SESSION)], stdin=slave, stdout=slave, stderr=slave,
                env=env, preexec_fn=preexec, close_fds=True,
            )
            os.close(slave)
            output = ""
            deadline = time.monotonic() + 8
            try:
                while time.monotonic() < deadline and output.count("MattFlix is closed.") < 1:
                    ready, _, _ = select.select([master], [], [], 0.05)
                    if ready:
                        try:
                            output += os.read(master, 65536).decode("utf-8", "replace")
                        except OSError:
                            pass
                # While idle the wrapper itself satisfies QuickLaunch's owner check.
                idle, reason = quicklaunch.shell_is_idle(tty_name, proc.pid)
                self.assertTrue(idle, reason)
                while time.monotonic() < deadline:
                    ready, _, _ = select.select([master], [], [], 0.05)
                    if ready:
                        try:
                            output += os.read(master, 65536).decode("utf-8", "replace")
                        except OSError:
                            pass
                    if log.exists() and len(log.read_text(encoding="utf-8").splitlines()) >= 2:
                        break
                proc.send_signal(signal.SIGTERM)
                rc = proc.wait(timeout=4)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=2)
                try:
                    os.close(master)
                except OSError:
                    pass
            self.assertEqual(rc, 0, output)
            lines = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(lines, [[], ["--eco"]])


class SpotlightReconnectTests(unittest.TestCase):
    def _fake_bluetoothctl(self, base: Path, show: str, devices: str, infos: dict[str, str]) -> tuple[dict, Path]:
        bindir = base / "bin"
        bindir.mkdir()
        log = base / "bt.log"
        script = bindir / "bluetoothctl"
        script.write_text(
            "#!/usr/bin/env bash\n"
            "printf '%s\\n' \"$*\" >> \"$FAKE_BT_LOG\"\n"
            "cmd=$1; shift || true\n"
            "case $cmd in\n"
            "  show) if grep -q '^power on$' \"$FAKE_BT_LOG\" 2>/dev/null; then echo 'Powered: yes'; else cat \"$FAKE_BT_SHOW\"; fi ;;\n"
            "  devices) cat \"$FAKE_BT_DEVICES\" ;;\n"
            "  info) cat \"$FAKE_BT_INFO_DIR/info_${1//:/_}\" 2>/dev/null || exit 1 ;;\n"
            "  power) exit 0 ;;\n"
            "  connect) exit \"${FAKE_BT_CONNECT_RC:-0}\" ;;\n"
            "  *) exit 1 ;;\n"
            "esac\n",
            encoding="utf-8",
        )
        script.chmod(0o755)
        show_file = base / "show.txt"
        show_file.write_text(show, encoding="utf-8")
        devices_file = base / "devices.txt"
        devices_file.write_text(devices, encoding="utf-8")
        info_dir = base / "info"
        info_dir.mkdir()
        for addr, text in infos.items():
            (info_dir / ("info_" + addr.replace(":", "_"))).write_text(text, encoding="utf-8")
        env = os.environ.copy()
        env["PATH"] = f"{bindir}:{os.environ.get('PATH', '')}"
        env.update({
            "FAKE_BT_LOG": str(log),
            "FAKE_BT_SHOW": str(show_file),
            "FAKE_BT_DEVICES": str(devices_file),
            "FAKE_BT_INFO_DIR": str(info_dir),
        })
        env.pop("CATFLIX_BLUETOOTHCTL", None)
        return env, log

    def _run(self, env):
        return subprocess.run(["bash", str(RECONNECT)], env=env, capture_output=True, text=True, timeout=30)

    def test_connected_trusted_spotlight_needs_no_connect(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env, log = self._fake_bluetoothctl(
                Path(tmp), "Powered: yes\n", "Device AA:BB:CC:DD:EE:01 SPOTLIGHT\n",
                {"AA:BB:CC:DD:EE:01": "Paired: yes\nTrusted: yes\nConnected: yes\n"},
            )
            proc = self._run(env)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            text = log.read_text(encoding="utf-8")
            self.assertNotIn("connect ", text)
            self.assertIn("info AA:BB:CC:DD:EE:01", text)

    def test_disconnected_trusted_spotlight_reconnects(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env, log = self._fake_bluetoothctl(
                Path(tmp), "Powered: no\n", "Device AA:BB:CC:DD:EE:01 SPOTLIGHT\n",
                {"AA:BB:CC:DD:EE:01": "Paired: yes\nTrusted: yes\nConnected: no\n"},
            )
            proc = self._run(env)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            text = log.read_text(encoding="utf-8")
            self.assertIn("power on", text)
            self.assertIn("connect AA:BB:CC:DD:EE:01", text)

    def test_untrusted_or_other_devices_are_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env, log = self._fake_bluetoothctl(
                Path(tmp),
                "Powered: yes\n",
                "Device AA:BB:CC:DD:EE:01 SPOTLIGHT\nDevice AA:BB:CC:DD:EE:02 OtherMouse\n",
                {
                    "AA:BB:CC:DD:EE:01": "Paired: yes\nTrusted: no\nConnected: no\n",
                    "AA:BB:CC:DD:EE:02": "Paired: yes\nTrusted: yes\nConnected: no\n",
                },
            )
            proc = self._run(env)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            text = log.read_text(encoding="utf-8")
            self.assertNotIn("connect ", text)
            self.assertNotIn("AA:BB:CC:DD:EE:02", text)

    def test_missing_bluetooth_is_graceful(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env = os.environ.copy()
            env["CATFLIX_BLUETOOTHCTL"] = str(Path(tmp) / "missing-bluetoothctl")
            env["CATFLIX_TIMEOUT_BIN"] = "timeout"
            proc = self._run(env)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(proc.stdout, "")


class ScriptSyntaxTests(unittest.TestCase):
    def test_shell_scripts_syntax(self) -> None:
        rc = subprocess.run(
            ["bash", "-n", str(INSTALLER), str(RECONNECT), str(REBOOT_CHECK)],
            capture_output=True, text=True,
        )
        self.assertEqual(rc.returncode, 0, rc.stderr)
        rc = subprocess.run(
            [sys.executable, "-m", "py_compile", str(SESSION)],
            capture_output=True, text=True,
        )
        self.assertEqual(rc.returncode, 0, rc.stderr)


if __name__ == "__main__":
    unittest.main()

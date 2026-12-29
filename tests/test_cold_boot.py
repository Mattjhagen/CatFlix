"""Tests for cold-boot recovery preparation, single-instance lock and helpers."""

from __future__ import annotations

import contextlib
import getpass
import io
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import catflix  # noqa: E402

INSTALLER = ROOT / "scripts" / "install-coldboot-recovery.sh"
COLD_BOOT_ZSH = ROOT / "scripts" / "catflix-coldboot.zsh"
RECONNECT = ROOT / "scripts" / "catflix-spotlight-reconnect"
REBOOT_CHECK = ROOT / "scripts" / "verify-reboot-acceptance.sh"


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
            self.assertIn("getty@tty4.service.d/10-mattflix-autologin.conf", proc.stdout)
            self.assertIn("mattflix-console-vt.service", proc.stdout)
            self.assertEqual(zshrc.read_text(encoding="utf-8"), original)
            self.assertFalse((systemd_dir / "mattflix-console-vt.service").exists())
            self.assertFalse((home / ".config/catflix/coldboot.enabled").exists())
            self.assertFalse(log.exists())

    def test_apply_is_idempotent_and_rollback_only_removes_our_changes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            env, home, systemd_dir, zshrc, log = self._make_env(base)
            user = getpass.getuser()
            proc = self._run(env, "--apply")
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            getty = systemd_dir / "getty@tty4.service.d/10-mattflix-autologin.conf"
            self.assertTrue(getty.is_file())
            getty_text = getty.read_text(encoding="utf-8")
            self.assertIn(f"--autologin {user}", getty_text)
            self.assertNotIn("--autologin root", getty_text)
            self.assertTrue((systemd_dir / "mattflix-console-vt.service").is_file())
            helper = home / ".local/libexec/catflix-boot/catflix-coldboot.zsh"
            reconnect = home / ".local/libexec/catflix-boot/catflix-spotlight-reconnect"
            self.assertTrue(helper.is_file())
            self.assertTrue(reconnect.is_file() and os.access(reconnect, os.X_OK))
            self.assertTrue((home / ".config/systemd/user/mattflix-spotlight-reconnect.service").is_file())
            self.assertTrue((home / ".config/systemd/user/mattflix-spotlight-reconnect.timer").is_file())
            state = home / ".config/catflix/coldboot.enabled"
            self.assertEqual(state.read_text(encoding="utf-8").strip(), "enabled")
            self.assertEqual(stat.S_IMODE(state.stat().st_mode), 0o600)
            text = zshrc.read_text(encoding="utf-8")
            self.assertIn("export KEEP=1", text)
            self.assertEqual(text.count(">>> MattFlix cold-boot recovery"), 1)
            self.assertEqual(text.count("<<< MattFlix cold-boot recovery"), 1)
            syntax = subprocess.run(["zsh", "-n", str(zshrc)], capture_output=True, text=True, timeout=10)
            self.assertEqual(syntax.returncode, 0, syntax.stderr)
            syntax = subprocess.run(["zsh", "-n", str(COLD_BOOT_ZSH)], capture_output=True, text=True, timeout=10)
            self.assertEqual(syntax.returncode, 0, syntax.stderr)
            log_text = log.read_text(encoding="utf-8")
            self.assertIn("daemon-reload", log_text)
            self.assertIn("enable getty@tty4.service mattflix-console-vt.service", log_text)
            self.assertIn("--user enable --now mattflix-spotlight-reconnect.timer", log_text)
            backup_dir = (base / "backups/coldboot-latest").read_text().strip()
            self.assertTrue((Path(backup_dir) / "zshrc.before").is_file())

            proc = self._run(env, "--apply")
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertEqual(zshrc.read_text(encoding="utf-8").count(">>> MattFlix cold-boot recovery"), 1)

            with zshrc.open("a", encoding="utf-8") as handle:
                handle.write("export AFTER_ROLLBACK=1\n")
            proc = self._run(env, "--rollback")
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertFalse(getty.exists())
            self.assertFalse((systemd_dir / "mattflix-console-vt.service").exists())
            self.assertFalse(helper.exists())
            self.assertFalse(reconnect.exists())
            self.assertFalse(state.exists())
            self.assertFalse((home / ".config/systemd/user/mattflix-spotlight-reconnect.timer").exists())
            self.assertFalse((home / ".config/systemd/user/mattflix-spotlight-reconnect.service").exists())
            text = zshrc.read_text(encoding="utf-8")
            self.assertIn("export KEEP=1", text)
            self.assertIn("export AFTER_ROLLBACK=1", text)
            self.assertNotIn(">>> MattFlix cold-boot recovery", text)
            self.assertNotIn("<<< MattFlix cold-boot recovery", text)
            log_text = log.read_text(encoding="utf-8")
            self.assertIn("disable mattflix-console-vt.service getty@tty4.service", log_text)
            self.assertIn("--user disable --now mattflix-spotlight-reconnect.timer", log_text)
            self.assertTrue((Path(backup_dir) / "zshrc.before").is_file())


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
        rc = subprocess.run(["zsh", "-n", str(COLD_BOOT_ZSH)], capture_output=True, text=True)
        self.assertEqual(rc.returncode, 0, rc.stderr)


if __name__ == "__main__":
    unittest.main()

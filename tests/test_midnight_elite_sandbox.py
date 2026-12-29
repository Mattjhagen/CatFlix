from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LAUNCHER = ROOT / "scripts" / "midnight-elite-sandbox"


def run_launcher(args, *, env=None, timeout=60):
    command = [sys.executable, str(LAUNCHER), *args]
    return subprocess.run(
        command,
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=timeout,
        check=False,
    )


class MidnightEliteSandboxTests(unittest.TestCase):
    def test_launcher_is_executable(self):
        self.assertTrue(LAUNCHER.is_file())
        mode = LAUNCHER.stat().st_mode
        self.assertTrue(mode & stat.S_IXUSR)

    def test_check_reports_all_requested_components(self):
        result = run_launcher(["--check", "--json"])
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        names = [item["name"] for item in payload["checks"]]
        for expected in (
            "Python virtual environments",
            "PyQt6",
            "Qt multimedia support",
            "Native mpv",
            "libmpv",
            "FFmpeg",
            "Xvfb",
            "Physical Xorg display :0",
        ):
            self.assertIn(expected, names)
        missing = {item["name"] for item in payload["checks"] if not item["ok"] and item.get("required", True)}
        optional_missing = {item["name"] for item in payload["checks"] if not item["ok"] and not item.get("required", True)}
        self.assertEqual(set(payload["missing"]), missing)
        self.assertEqual(set(payload["optional_missing"]), optional_missing)
        commands = payload["install_commands"]
        if missing:
            self.assertIn("sudo apt-get update", commands)
            install = "\n".join(commands)
            for name, package in {
                "PyQt6": "python3-pyqt6",
                "Native mpv": "mpv",
                "FFmpeg": "ffmpeg",
                "Xvfb": "xvfb",
            }.items():
                if name in missing:
                    self.assertIn(package, install)
        self.assertNotIn("python3-pyqt6.qtmultimedia", "\n".join(commands))
        self.assertNotIn("libmpv2", "\n".join(commands))

    def test_print_env_isolates_state_and_runtime_locks(self):
        with tempfile.TemporaryDirectory(prefix="midnight-sandbox-test-") as tmp:
            sandbox = Path(tmp) / "sandbox"
            env = dict(os.environ)
            env.update({
                "CATFLIX_INSTANCE_LOCK_FILE": "/run/user/1000/catflix-mattflix-1000.lock",
                "CATFLIX_STATE_FILE": "/home/matt/.config/catflix/state.json",
                "MATTFLIX_REMOTES_CONFIG": "/home/matt/.config/catflix/remotes.json",
            })
            result = run_launcher(["--print-env", "--json", "--sandbox-dir", str(sandbox)], env=env)
            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            isolated = payload["env"]
            self.assertEqual(isolated["HOME"], str(sandbox / "home"))
            self.assertTrue(isolated["CATFLIX_STATE_FILE"].startswith(str(sandbox / "state")))
            self.assertTrue(isolated["CATFLIX_INSTANCE_LOCK_FILE"].startswith(str(sandbox / "runtime")))
            self.assertTrue(isolated["CATFLIX_SPOTLIGHT_LOCK_FILE"].startswith(str(sandbox / "runtime")))
            self.assertTrue(isolated["CATFLIX_QUICKLAUNCH_LOCK_FILE"].startswith(str(sandbox / "runtime")))
            self.assertNotIn("/run/user/1000/catflix", json.dumps(payload))
            self.assertNotIn("/home/matt/.config/catflix", json.dumps(payload))
            self.assertEqual(isolated["CATFLIX_DISABLE_SPOTLIGHT"], "1")
            self.assertEqual(isolated["CATFLIX_CINEMA_TEST_SOURCE"], "1")
            self.assertEqual(isolated["CATFLIX_NEWS_OFFLINE"], "1")
            self.assertEqual(payload["display_mode"], "xvfb")
            self.assertTrue((sandbox / "runtime" / "launcher.lock").is_file())
            self.assertTrue((sandbox / ".midnight-elite-sandbox").is_file())

    def test_screenshot_uses_private_xvfb_and_isolated_state(self):
        try:
            import PyQt6  # noqa: F401
        except Exception as exc:
            self.skipTest(f"PyQt6 unavailable: {exc}")
        if not (Path("/usr/bin/Xvfb").exists() or os.environ.get("PATH", "").find("Xvfb") >= 0):
            self.skipTest("Xvfb unavailable")
        with tempfile.TemporaryDirectory(prefix="midnight-sandbox-shot-") as tmp:
            target = Path(tmp) / "live.png"
            sandbox = Path(tmp) / "sandbox"
            env = dict(os.environ)
            env["CATFLIX_INSTANCE_LOCK_FILE"] = str(Path(tmp) / "production.lock")
            result = run_launcher(
                [
                    "--screenshot", str(target),
                    "--section", "live",
                    "--sandbox-dir", str(sandbox),
                    "--width", "1024",
                    "--height", "640",
                ],
                env=env,
            )
            if result.returncode != 0 and "No module named 'PyQt6'" in result.stderr:
                self.skipTest(result.stderr.strip())
            self.assertEqual(result.returncode, 0, result.stdout + "\n" + result.stderr)
            self.assertTrue(target.is_file())
            data = target.read_bytes()
            self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
            self.assertGreater(len(data), 10000)
            self.assertIn("screenshot:", result.stdout)
            self.assertFalse((Path(tmp) / "production.lock").exists())
            self.assertTrue((sandbox / "state").is_dir())
            self.assertTrue((sandbox / "runtime" / "instance.lock").parent.is_dir())


if __name__ == "__main__":
    unittest.main()

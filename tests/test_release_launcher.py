"""Tests for the stable production launcher and install/rollback helpers."""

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
WRAPPER = ROOT / "scripts" / "catflix-production-launcher"
INSTALL = ROOT / "scripts" / "install-production-launcher.sh"
ROLLBACK = ROOT / "scripts" / "rollback-production-launcher.sh"


class ProductionLauncherTests(unittest.TestCase):
    def _run_wrapper(self, args, *, release_root: Path, capture: Path, extra_env=None):
        env = os.environ.copy()
        env["CATFLIX_RELEASE_ROOT"] = str(release_root)
        env["CAPTURE"] = str(capture)
        env.pop("VULNWATCH_TMUX_SESSION", None)
        if extra_env:
            env.update(extra_env)
        proc = subprocess.run(
            ["bash", str(WRAPPER), *args],
            env=env, capture_output=True, text=True, timeout=20,
        )
        return proc

    def _fake_release(self, root: Path) -> None:
        (root / "scripts").mkdir(parents=True)
        (root / "catflix.py").write_text(
            "import json, os, sys\n"
            "open(os.environ['CAPTURE'], 'w').write(json.dumps({'kind': 'catflix', 'argv': sys.argv[1:]}))\n",
            encoding="utf-8",
        )
        (root / "scripts" / "vulnwatch-catflix").write_text(
            "import json, os, sys\n"
            "open(os.environ['CAPTURE'], 'w').write(json.dumps({"
            "'kind': 'controller', 'argv': sys.argv[1:], "
            "'session': os.environ.get('VULNWATCH_TMUX_SESSION')}))\n",
            encoding="utf-8",
        )

    def test_default_command_uses_controller_and_verified_session(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "release"
            capture = Path(tmp) / "capture.json"
            self._fake_release(root)
            proc = self._run_wrapper([], release_root=root, capture=capture)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            data = json.loads(capture.read_text())
            self.assertEqual(data["kind"], "controller")
            self.assertEqual(data["session"], "vulnwatch-tui")
            self.assertIn("--catflix-script", data["argv"])
            self.assertEqual(data["argv"][-1], str(root / "catflix.py"))

    def test_explicit_cli_arguments_go_to_catflix_directly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "release"
            capture = Path(tmp) / "capture.json"
            self._fake_release(root)
            args = ["--channel", "25", "--eco", "--ascii", "--no-spotlight"]
            proc = self._run_wrapper(args, release_root=root, capture=capture)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            data = json.loads(capture.read_text())
            self.assertEqual(data, {"kind": "catflix", "argv": args})

    def test_wrapper_targets_physical_display_and_vt_player_helpers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "release"
            capture = Path(tmp) / "capture.json"
            (root / "scripts").mkdir(parents=True)
            (root / "catflix.py").write_text(
                "import json, os\n"
                "open(os.environ['CAPTURE'], 'w').write(json.dumps({k: os.environ.get(k) for k in ("
                "'CATFLIX_PLAYER_DISPLAY', 'XAUTHORITY', 'DISPLAY', 'CATFLIX_MPV_BIN', 'CATFLIX_VLC_BIN', 'CATFLIX_CHROMIUM_BIN')}))\n",
                encoding="utf-8",
            )
            vt_dir = Path(tmp) / "vt-bin"
            vt_dir.mkdir()
            for role in ("mpv", "vlc", "chromium"):
                helper = vt_dir / role
                helper.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
                helper.chmod(0o755)
            env = os.environ.copy()
            env.update({
                "CATFLIX_RELEASE_ROOT": str(root), "CAPTURE": str(capture),
                "CATFLIX_PLAYER_VT_DIR": str(vt_dir),
            })
            for key in ("DISPLAY", "CATFLIX_PLAYER_DISPLAY", "XAUTHORITY", "CATFLIX_MPV_BIN", "CATFLIX_VLC_BIN", "CATFLIX_CHROMIUM_BIN"):
                env.pop(key, None)
            proc = subprocess.run(
                ["bash", str(WRAPPER), "--version"], env=env,
                capture_output=True, text=True, timeout=20,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            data = json.loads(capture.read_text())
            self.assertEqual(data["CATFLIX_PLAYER_DISPLAY"], ":0")
            self.assertEqual(data["XAUTHORITY"], "/home/matt/.Xauthority")
            self.assertIsNone(data["DISPLAY"])
            self.assertEqual(data["CATFLIX_MPV_BIN"], str(vt_dir / "mpv"))
            self.assertEqual(data["CATFLIX_VLC_BIN"], str(vt_dir / "vlc"))
            self.assertEqual(data["CATFLIX_CHROMIUM_BIN"], str(vt_dir / "chromium"))

    def test_installer_backs_up_launchers_and_rollback_restores_them(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            source = base / "source"
            source.mkdir()
            (source / "catflix.py").write_text("print('release')\n", encoding="utf-8")
            (source / "scripts").mkdir()
            (source / "scripts" / "vulnwatch-catflix").write_text("print('controller')\n", encoding="utf-8")
            git_env = os.environ.copy()
            git_env.update({
                "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.com",
                "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.com",
            })
            subprocess.run(["git", "init", "-q"], cwd=source, check=True, env=git_env)
            subprocess.run(["git", "add", "."], cwd=source, check=True, env=git_env)
            subprocess.run(["git", "commit", "-q", "-m", "fixture"], cwd=source, check=True, env=git_env)
            ref = subprocess.run(
                ["git", "symbolic-ref", "--short", "HEAD"], cwd=source,
                check=True, capture_output=True, text=True,
            ).stdout.strip()

            home = base / "home"
            bin_dir = home / ".local" / "bin"
            bin_dir.mkdir(parents=True)
            old_target = base / "old-catflix.py"
            old_target.write_text("#!/usr/bin/env python3\n", encoding="utf-8")
            old_link = bin_dir / "CatFlix"
            os.symlink(old_target, old_link)
            old_file = bin_dir / "mattflix"
            old_file.write_text("#!/bin/sh\necho old\n", encoding="utf-8")
            old_file.chmod(0o755)
            for absent in ("catflix", "MattFlix"):
                self.assertFalse((bin_dir / absent).exists())
            release_root = base / "CatFlix-release"
            backup_root = base / "backups"
            env = os.environ.copy()
            env["HOME"] = str(home)
            env["CATFLIX_BIN_DIR"] = str(bin_dir)
            env["CATFLIX_BACKUP_ROOT"] = str(backup_root)

            proc = subprocess.run(
                ["bash", str(INSTALL), "--release-root", str(release_root),
                 "--ref", ref, "--source", str(source), "--bin-dir", str(bin_dir),
                 "--backup-root", str(backup_root)],
                env=env, capture_output=True, text=True, timeout=60,
            )
            # Installer must record absent targets so rollback removes new names.
            self.assertIn("Backup:", proc.stdout)
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            for name in ("catflix", "MattFlix", "mattflix", "CatFlix"):
                path = bin_dir / name
                self.assertTrue(path.is_file() and not path.is_symlink())
                self.assertTrue(os.access(path, os.X_OK))
                self.assertIn(str(release_root), path.read_text(encoding="utf-8"))
                self.assertTrue((base / "home" / "bin" / name).exists() is False)
            self.assertEqual(
                subprocess.run(
                    ["git", "rev-parse", "HEAD"], cwd=release_root,
                    check=True, capture_output=True, text=True,
                ).stdout.strip(),
                subprocess.run(
                    ["git", "rev-parse", "HEAD"], cwd=source,
                    check=True, capture_output=True, text=True,
                ).stdout.strip(),
            )
            backup_dir = (backup_root / "latest").read_text().strip()
            manifest = Path(backup_dir) / "manifest.tsv"
            manifest_text = manifest.read_text(encoding="utf-8")
            self.assertIn(str(old_link), manifest_text)
            self.assertIn(str(old_file), manifest_text)
            self.assertIn(str(bin_dir / "catflix"), manifest_text)

            proc = subprocess.run(
                ["bash", str(ROLLBACK), backup_dir],
                env=env, capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            self.assertTrue(old_link.is_symlink())
            self.assertEqual(os.readlink(old_link), str(old_target))
            self.assertTrue(old_file.is_file() and not old_file.is_symlink())
            self.assertEqual(old_file.read_text(encoding="utf-8"), "#!/bin/sh\necho old\n")
            for name in ("catflix", "MattFlix"):
                self.assertFalse((bin_dir / name).exists())


if __name__ == "__main__":
    unittest.main()

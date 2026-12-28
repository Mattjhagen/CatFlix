"""MattFlix rebranding, legacy compatibility and launcher tests."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import brand_compat
import catflix
import home
from app_settings import default_settings_path
from engine import Frame, HeadlessRenderer
from tests.test_cli import FakeScreen


class RebrandTests(unittest.TestCase):
    def test_visible_brand_and_legacy_aliases(self) -> None:
        self.assertIs(catflix.CatFlixApp, catflix.MattFlixApp)
        self.assertTrue(catflix.VERSION.startswith("2.6"))
        app = catflix.MattFlixApp(
            HeadlessRenderer(80, 30), FakeScreen(80, 30), cat_mode=False, mode="single",
            start_channel="mice", duration_seconds=None, fps=12, seed=2,
        )
        app.open_home()
        frame = app.renderer.frame
        frame.clear()
        app.render(frame)
        text = frame.to_text()
        self.assertIn("MATTFLIX", text)
        self.assertIn("MATTFLIX MIDNIGHT EDITION", text)
        self.assertIn("YOUR TELEVISION. YOUR WORLD.", text)
        self.assertIn("HOME", text)

        by_key = {item["key"]: item for item in home.HOME_APPS}
        self.assertIn("CatFlix Collection", by_key["watch_tv"]["description"])

    def test_cli_version_help_and_launchers(self) -> None:
        result = subprocess.run([sys.executable, os.path.join(ROOT, "catflix.py"), "--version"],
                                cwd=ROOT, capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("MattFlix 2.6", result.stdout)
        help_result = subprocess.run([sys.executable, os.path.join(ROOT, "catflix.py"), "--help"],
                                     cwd=ROOT, capture_output=True, text=True, timeout=20)
        self.assertEqual(help_result.returncode, 0, help_result.stderr)
        self.assertIn("MattFlix", help_result.stdout)
        for name in ("mattflix", "MattFlix"):
            path = os.path.join(ROOT, name)
            self.assertTrue(os.path.isfile(path) and os.access(path, os.X_OK), name)
            out = subprocess.run([path, "--version"], cwd=ROOT, capture_output=True, text=True, timeout=20)
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertIn("MattFlix", out.stdout)
        # Legacy production launcher scripts remain present and unrenamed.
        for legacy in ("scripts/catflix-production-launcher", "scripts/catflix-quicklaunch", "run.sh"):
            self.assertTrue(os.path.isfile(os.path.join(ROOT, legacy)), legacy)

    def test_env_precedence_new_wins_and_legacy_preserved(self) -> None:
        env = {
            "CATFLIX_STARTUP": "guide",
            "MATTFLIX_STARTUP": "home",
            "CATFLIX_NEWS_OFFLINE": "0",
            "MATTFLIX_ONLY_SETTING": "yes",
        }
        applied = brand_compat.apply_env_compat(env)
        self.assertEqual(env["CATFLIX_STARTUP"], "home")
        self.assertEqual(env["CATFLIX_NEWS_OFFLINE"], "0")
        self.assertEqual(env["CATFLIX_ONLY_SETTING"], "yes")
        self.assertIn(("CATFLIX_STARTUP", "MATTFLIX_STARTUP"), applied)
        self.assertEqual(brand_compat.env_value("CATFLIX_STARTUP", environ=env), "home")
        self.assertEqual(brand_compat.env_value("MATTFLIX_STARTUP", environ=env), "home")
        legacy_only = {"CATFLIX_STARTUP": "last"}
        self.assertEqual(brand_compat.env_value("MATTFLIX_STARTUP", environ=legacy_only), "last")
        report = brand_compat.env_precedence_report(env)
        self.assertEqual(report["CATFLIX_STARTUP"], "MATTFLIX_* (wins)")
        self.assertEqual(report["CATFLIX_NEWS_OFFLINE"], "CATFLIX_* (legacy)")

    def test_config_and_state_paths_unchanged(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertTrue(default_settings_path().endswith(os.path.join(".config", "catflix", "app_settings.json")))
        # New MATTFLIX_* name overrides the private settings path without migration.
        with tempfile.TemporaryDirectory() as tmp:
            target = os.path.join(tmp, "legacy-compatible.json")
            self.assertEqual(brand_compat.env_value("CATFLIX_APP_SETTINGS", environ={"MATTFLIX_APP_SETTINGS": target}), target)

    def test_home_guide_and_docs_use_midnight_brand(self) -> None:
        for rel in ("home.py", "catflix.py", "README.md"):
            text = open(os.path.join(ROOT, rel), encoding="utf-8").read()
            self.assertIn("MattFlix", text, rel)
        readme = open(os.path.join(ROOT, "README.md"), encoding="utf-8").read()
        self.assertIn("Your television. Your world.", readme)
        self.assertIn("CatFlix Collection", readme)
        self.assertIn("MATTFLIX_*", readme)
        self.assertIn("CATFLIX_*", readme)


if __name__ == "__main__":
    unittest.main()

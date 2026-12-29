#!/usr/bin/env python3
"""Capture live Midnight YouTube app screenshots using fictional fixture data.

Starts the real ``catflix.py`` with ``CATFLIX_YOUTUBE_TEST_FIXTURE=1`` and the
Home launcher, opens YouTube, and captures 80x30 / 120x40 previews of the
navigation, search results, live tab, details, query and account settings.
No real Google account, network response, private bookmark or YouTube data is
used.
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for extra in (ROOT, ROOT / "scripts"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

import record_gifs as rg
from capture_midnight_screens import capture_png

DEFAULT_PNG = ROOT / "assets" / "midnight"
HOME_ARGS = ["--no-logo", "--mode", "eco", "--startup", "home", "--news-offline", "--seed", "14"]
OPEN_YOUTUBE_KEYS = ("Down", "Down", "Down", "Down", "Enter")
OPEN_ACCOUNT_KEYS = (
    ("Up", "Enter", "Tab") + tuple("Down" for _ in range(9)) + ("Enter",)
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Capture live fictional YouTube app screenshots.")
    parser.add_argument("--out", default=str(DEFAULT_PNG))
    args = parser.parse_args(argv)
    out_dir = Path(args.out)
    rg.install_signal_handlers()
    rg._require_tmux()
    captured = []
    with tempfile.TemporaryDirectory(prefix="catflix-youtube-preview-") as td:
        env = {
            "CATFLIX_YOUTUBE_TEST_FIXTURE": "1",
            "CATFLIX_YOUTUBE_STATE_DIR": os.path.join(td, "youtube"),
            "CATFLIX_YOUTUBE_CONFIG_DIR": os.path.join(td, "config"),
            "CATFLIX_INSTANCE_LOCK_FILE": os.path.join(td, "instance.lock"),
            "CATFLIX_QUICKLAUNCH_LOCK_FILE": os.path.join(td, "quicklaunch.lock"),
            "CATFLIX_SPOTLIGHT_LOCK_FILE": os.path.join(td, "spotlight.lock"),
        }
        try:
            for cols, rows in ((80, 30), (120, 40)):
                captured.append(
                    capture_png(
                        "youtube", HOME_ARGS, cols, rows, out_dir,
                        keys=OPEN_YOUTUBE_KEYS, key_delay=0.22, wait=0.9, extra_env=env,
                    )
                )
            captured.append(
                capture_png(
                    "youtube-live", HOME_ARGS, 80, 30, out_dir,
                    keys=OPEN_YOUTUBE_KEYS + ("2",), key_delay=0.22, wait=0.8, extra_env=env,
                )
            )
            captured.append(
                capture_png(
                    "youtube-channels", HOME_ARGS, 80, 30, out_dir,
                    keys=OPEN_YOUTUBE_KEYS + ("3",), key_delay=0.22, wait=0.8, extra_env=env,
                )
            )
            captured.append(
                capture_png(
                    "youtube-subscriptions", HOME_ARGS, 80, 30, out_dir,
                    keys=OPEN_YOUTUBE_KEYS + ("4",), key_delay=0.22, wait=0.8, extra_env=env,
                )
            )
            captured.append(
                capture_png(
                    "youtube-details", HOME_ARGS, 80, 30, out_dir,
                    keys=OPEN_YOUTUBE_KEYS + ("d",), key_delay=0.22, wait=0.8, extra_env=env,
                )
            )
            captured.append(
                capture_png(
                    "youtube-query", HOME_ARGS, 80, 30, out_dir,
                    keys=OPEN_YOUTUBE_KEYS + ("/", "n", "i", "g", "h", "t"),
                    key_delay=0.18, wait=0.8, extra_env=env,
                )
            )
            captured.append(
                capture_png(
                    "youtube-account", HOME_ARGS, 80, 30, out_dir,
                    keys=OPEN_ACCOUNT_KEYS, key_delay=0.16, wait=0.9, extra_env=env,
                )
            )
        except KeyboardInterrupt:
            print("Interrupted.", file=sys.stderr)
            return 130
        finally:
            rg.cleanup_sessions()
    for path in captured:
        print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

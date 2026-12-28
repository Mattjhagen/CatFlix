#!/usr/bin/env python3
"""Capture live Midnight media-detail screenshots using fictional synthetic media.

Starts the real ``catflix.py`` with the built-in synthetic Cinema test library
(``CATFLIX_CINEMA_TEST_SOURCE=1``) and the generated fictional sample poster.
No real movie data, poster or frame is used.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for extra in (ROOT, ROOT / "scripts"):
    if str(extra) not in sys.path:
        sys.path.insert(0, str(extra))

import record_gifs as rg
from capture_midnight_screens import capture_png

DEFAULT_PNG = ROOT / "assets" / "midnight"
DETAIL_ARGS = [
    "--no-logo", "--mode", "eco", "--channel", "cinema",
    "--news-offline", "--seed", "14",
]
SYNTHETIC_ENV = {"CATFLIX_CINEMA_TEST_SOURCE": "1"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Capture live fictional media-detail screenshots.")
    parser.add_argument("--out", default=str(DEFAULT_PNG))
    args = parser.parse_args(argv)
    out_dir = Path(args.out)
    rg.install_signal_handlers()
    rg._require_tmux()
    captured = []
    try:
        for cols, rows in ((80, 30), (120, 40)):
            captured.append(
                capture_png(
                    "media-detail", DETAIL_ARGS, cols, rows, out_dir,
                    keys=("o", "d"), key_delay=0.55, wait=0.9,
                    extra_env=SYNTHETIC_ENV,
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

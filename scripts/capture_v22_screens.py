#!/usr/bin/env python3
"""Capture real v2.2 live-app PNG screenshots for the README.

Uses the same private tmux session helpers and terminal renderer as
``record_gifs.py``.  Nothing is simplified: each PNG is a live capture of the
actual ``catflix.py`` process at the requested terminal size.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import record_gifs as rg

DEFAULT_OUT = ROOT / "assets" / "v22"


def capture(
    name: str, argv: list[str], cols: int, rows: int, out_dir: Path, *,
    open_guide: bool = False, wait: float = 0.0, keys: tuple[str, ...] = (),
    pause_news: bool = True, key_delay: float = 0.4,
) -> Path:
    renderer = rg.TerminalRenderer(cols, rows, font_size=15, pad=10)
    session = rg.start_app_session(name, rg.app_argv(*argv), cols, rows)
    try:
        time.sleep(0.75)
        if open_guide:
            rg._tmux("send-keys", "-t", session, "Right")
            time.sleep(0.5)
        elif pause_news and "--channel" in argv:
            # Let the first real news fetch complete if network is available.
            time.sleep(1.6)
        for key in keys:
            rg._tmux("send-keys", "-t", session, key)
            time.sleep(key_delay)
        if wait:
            time.sleep(wait)
        screen = rg.capture_screen(session, cols, rows)
        image = renderer.render(screen)
        out = out_dir / f"{name}-{cols}x{rows}.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        image.save(out)
        return out
    finally:
        rg.stop_app_session(session)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Capture live MattFlix v2.2 screenshots.")
    parser.add_argument("--out", default=str(DEFAULT_OUT))
    args = parser.parse_args(argv)
    out_dir = Path(args.out)
    rg.install_signal_handlers()
    rg._require_tmux()
    captured = []
    exit_code = 0
    try:
        for cols, rows in ((80, 30), (120, 40)):
            captured.append(
                capture(
                    "guide", ["--no-logo", "--mode", "eco", "--seed", "14", "--channel", "6"],
                    cols, rows, out_dir, open_guide=True,
                )
            )
            captured.append(
                capture(
                    "news", ["--no-logo", "--mode", "eco", "--seed", "5", "--channel", "18"],
                    cols, rows, out_dir,
                )
            )
        captured.append(
            capture(
                "guide-news", ["--no-logo", "--mode", "eco", "--seed", "5", "--channel", "18"],
                80, 30, out_dir, open_guide=True, wait=2.2,
            )
        )
        captured.append(
            capture(
                "customer-info", ["--no-logo", "--mode", "eco", "--seed", "7", "--channel", "99"],
                80, 30, out_dir, wait=3.0, pause_news=False,
            )
        )
        captured.append(
            capture(
                "guide-ch99", ["--no-logo", "--mode", "eco", "--seed", "7", "--channel", "99"],
                80, 30, out_dir, open_guide=True, keys=("9", "9"), wait=0.7, pause_news=False,
            )
        )
        captured.append(
            capture(
                "banner", ["--no-logo", "--mode", "eco", "--seed", "14", "--channel", "1"],
                80, 30, out_dir, keys=("Down",), wait=0.25, pause_news=False,
            )
        )
    except KeyboardInterrupt:
        print("Interrupted.", file=sys.stderr)
        exit_code = 130
    finally:
        rg.cleanup_sessions()
    if exit_code:
        return exit_code
    for path in captured:
        print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

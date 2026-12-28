#!/usr/bin/env python3
"""Capture live Midnight (v2.5) Home, Guide and Settings PNG/GIF previews.

Uses the real ``catflix.py`` process inside a private tmux session and the
same terminal renderer as ``record_gifs.py``; nothing is mocked or redrawn.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import record_gifs as rg

DEFAULT_PNG = ROOT / "assets" / "midnight"
DEFAULT_GIF = ROOT / "assets" / "gifs"

HOME_ARGS = ["--no-logo", "--mode", "eco", "--startup", "home", "--news-offline", "--seed", "14"]
GUIDE_ARGS = ["--no-logo", "--mode", "eco", "--channel", "6", "--news-offline", "--seed", "14"]
CINEMA_ARGS = ["--no-logo", "--mode", "eco", "--channel", "cinema", "--news-offline", "--seed", "14"]


def _press(session: str, key: str) -> None:
    if len(key) == 1:
        rg.send_key(session, key)
    else:
        rg._tmux("send-keys", "-t", session, key)


def capture_png(
    name: str,
    argv: list[str],
    cols: int,
    rows: int,
    out_dir: Path,
    *,
    keys: tuple[str, ...] = (),
    wait: float = 0.8,
    key_delay: float = 0.35,
    extra_env: dict[str, str] | None = None,
) -> Path:
    renderer = rg.TerminalRenderer(cols, rows, font_size=15, pad=10)
    session = rg.start_app_session(name, rg.app_argv(*argv), cols, rows, extra_env=extra_env)
    try:
        time.sleep(0.8)
        for key in keys:
            _press(session, key)
            time.sleep(key_delay)
        time.sleep(wait)
        screen = rg.capture_screen(session, cols, rows)
        image = renderer.render(screen)
        out = out_dir / f"{name}-{cols}x{rows}.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        image.save(out)
        return out
    finally:
        rg.stop_app_session(session)


def capture_gif(
    name: str,
    argv: list[str],
    cols: int,
    rows: int,
    out_dir: Path,
    *,
    duration: float,
    events: tuple[tuple[float, str], ...],
    fps: int = 8,
) -> Path:
    renderer = rg.TerminalRenderer(cols, rows, font_size=15, pad=10)
    session = rg.start_app_session(name, rg.app_argv(*argv), cols, rows)
    try:
        time.sleep(0.75)
        frames = rg.capture_frames(
            session, duration, fps, cols, rows, renderer,
            events=[{"at": at, "key": key} for at, key in events],
        )
        out = out_dir / f"{name}.gif"
        rg.save_gif(frames, out, fps)
        return out
    finally:
        rg.stop_app_session(session)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Capture live MattFlix Midnight screenshots and GIFs.")
    parser.add_argument("--png-out", default=str(DEFAULT_PNG))
    parser.add_argument("--gif-out", default=str(DEFAULT_GIF))
    args = parser.parse_args(argv)
    png_out = Path(args.png_out)
    gif_out = Path(args.gif_out)
    rg.install_signal_handlers()
    rg._require_tmux()
    captured: list[Path] = []
    try:
        for cols, rows in ((80, 30), (120, 40)):
            captured.append(capture_png("home-midnight", HOME_ARGS, cols, rows, png_out))
            captured.append(capture_png("guide-midnight", GUIDE_ARGS, cols, rows, png_out, keys=("Right",)))
        captured.append(
            capture_png("home-unavailable", HOME_ARGS, 80, 30, png_out, keys=("Down", "Down", "Down"))
        )
        captured.append(
            capture_png(
                "home-settings", HOME_ARGS, 80, 30, png_out,
                keys=("Down",) * 10 + ("Enter",), key_delay=0.12,
            )
        )
        captured.append(
            capture_png("guide-live", GUIDE_ARGS, 80, 30, png_out, keys=("Right", "c"))
        )
        captured.append(
            capture_png(
                "playback-chooser", CINEMA_ARGS, 80, 30, png_out,
                keys=("o", "p"), key_delay=0.45,
            )
        )
        captured.append(capture_gif(
            "home-midnight", HOME_ARGS, 80, 30, gif_out,
            duration=6.2,
            events=((0.8, "Down"), (1.6, "Down"), (2.4, "Up"), (3.2, "Up"),
                    *((4.0 + i * 0.12, "Down") for i in range(10)), (5.3, "Enter")),
        ))
        captured.append(capture_gif(
            "guide-midnight", GUIDE_ARGS, 80, 30, gif_out,
            duration=5.4,
            events=((0.7, "Right"), (2.0, "Down"), (2.8, "Down"), (3.6, "c"), (4.4, "Up")),
        ))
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

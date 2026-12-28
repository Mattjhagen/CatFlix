#!/usr/bin/env python3
"""Render deterministic v2.1 MattFlix screens to PNG for visual comparisons."""

from __future__ import annotations

import argparse
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
if os.path.join(ROOT, "scripts") not in sys.path:
    sys.path.insert(0, os.path.join(ROOT, "scripts"))

import catflix
from channels import CHANNELS, create_channel
from engine import (
    BLUE, BROWN, CYAN, DEFAULT, DIM, Frame, GREEN, MAGENTA, ORANGE, PINK,
    RED, SKY, WHITE, YELLOW,
)
from record_gifs import TerminalRenderer

SIZES = ((40, 12), (80, 24), (120, 40), (160, 50), (320, 90))
STYLE_RGB = {
    DEFAULT: (225, 225, 225),
    BLUE: (90, 130, 255),
    CYAN: (80, 230, 230),
    YELLOW: (255, 220, 60),
    WHITE: (245, 245, 245),
    RED: (255, 80, 80),
    GREEN: (80, 220, 100),
    MAGENTA: (235, 90, 235),
    ORANGE: (255, 150, 40),
    DIM: (70, 75, 120),
    PINK: (255, 140, 190),
    SKY: (120, 200, 255),
    BROWN: (170, 110, 60),
}


def render_frame(frame: Frame, renderer: TerminalRenderer):
    cells = []
    for y in range(frame.h):
        row = []
        for x in range(frame.w):
            idx = y * frame.w + x
            glyph = frame.chars[idx]
            style = frame.styles[idx]
            row.append((glyph, STYLE_RGB.get(style, (220, 220, 220)), style in (YELLOW, WHITE, RED, BLUE), style == DIM))
        cells.append(row)
    return renderer.render(cells)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="/tmp/catflix-v21-shots")
    parser.add_argument("--sizes", default=",".join(f"{w}x{h}" for w, h in SIZES))
    parser.add_argument("--channels", action="store_true", help="also render every channel at 120x40")
    args = parser.parse_args(argv)
    os.makedirs(args.out, exist_ok=True)
    sizes = []
    for item in args.sizes.split(","):
        w, h = item.lower().split("x")
        sizes.append((int(w), int(h)))
    renderers = {(w, h): TerminalRenderer(w, h, font_size=15, pad=10) for w, h in sizes}
    for w, h in sizes:
        renderer = renderers[(w, h)]
        tag = f"{w}x{h}"
        frame = Frame(w, h)
        catflix.draw_logo(frame, 1.0, 2.6)
        render_frame(frame, renderer).save(os.path.join(args.out, f"logo-{tag}.png"))
        frame = Frame(w, h)
        catflix.draw_channel_menu(frame, 5, 1.0)
        render_frame(frame, renderer).save(os.path.join(args.out, f"menu-{tag}.png"))
        frame = Frame(w, h)
        catflix.draw_guide(frame, 0, "mice", 1.0, vulnwatch=True, vulnwatch_status="ONLINE - 2 OPEN - 1 CRIT", profile_label="ECO 12FPS")
        render_frame(frame, renderer).save(os.path.join(args.out, f"guide-{tag}.png"))
        for key in ("fireplace", "maze"):
            channel = create_channel(key, w, h, rng=random.Random(14 if key == "fireplace" else 21))
            channel.ui_visible = True
            frame = Frame(w, h)
            for _ in range(20):
                channel.update(0.05)
            channel.draw(frame)
            # Draw the HUD in the same place the app does.
            controller = catflix.ShowController(w, h, rng=random.Random(2), start_channel=key)
            catflix.draw_hud(frame, controller, False, 1.0, None, profile="eco", fps=12)
            render_frame(frame, renderer).save(os.path.join(args.out, f"{key}-{tag}.png"))
    if args.channels:
        w, h = 120, 40
        renderer = renderers.get((w, h)) or TerminalRenderer(w, h, font_size=15, pad=10)
        for item in CHANNELS:
            key = item["key"]
            channel = create_channel(key, w, h, rng=random.Random(5))
            frame = Frame(w, h)
            for _ in range(20):
                channel.update(0.05)
            channel.draw(frame)
            controller = catflix.ShowController(w, h, rng=random.Random(2), start_channel=key)
            catflix.draw_hud(frame, controller, False, 1.0, None, profile="eco", fps=12)
            render_frame(frame, renderer).save(os.path.join(args.out, f"channel-{int(item['number']):02d}-{key}-{w}x{h}.png"))
    print(f"Wrote screenshots to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""CatFlix: terminal entertainment for cats.

Run ``python3 catflix.py`` for the animated logo and retro TV channel menu, or
``python3 catflix.py --cat-mode`` for an unattended, text-free show.
"""

from __future__ import annotations

import argparse
import curses
import locale
import math
import os
import random
import sys
import textwrap
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

# Make imports work when this file is started through a symlink on PATH.
_ROOT = os.path.dirname(os.path.realpath(__file__))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from channels import (
    ALL_KEYS,
    CHANNELS,
    MENU_ITEMS,
    SCRIPTED_KEYS,
    SHUFFLE_INFO,
    UTILITY_CHANNELS,
    UTILITY_KEYS,
    VULNWATCH_INFO,
    channel_info,
    guide_items,
    normalize_channel,
)
from engine import (
    BaseChannel,
    CursesRenderer,
    Frame,
    HeadlessRenderer,
    LASER_COLORS,
    ShowController,
    BLUE,
    BROWN,
    CYAN,
    DEFAULT,
    DIM,
    GREEN,
    MAGENTA,
    ORANGE,
    PINK,
    RED,
    SKY,
    WHITE,
    YELLOW,
)
from sprites import (
    draw_beetle,
    draw_bird,
    draw_butterfly,
    draw_cat,
    draw_fish,
    draw_mouse,
    draw_spider,
)

VERSION = "2.0.0"
DEFAULT_CAT_MODE_MINUTES = 15.0
SPEED_MIN = 0.25
SPEED_MAX = 4.0
SPEED_STEP = 0.25
DIGIT_TIMEOUT = 0.75  # seconds to wait for the second digit of CH 10-17 / 98 / 99
# Numbered channels (1-17) are followed by the non-numbered shuffle mode.
MENU_KEYS = [c["key"] for c in MENU_ITEMS]
SHUFFLE_INDEX = MENU_KEYS.index("shuffle")
MODE_LABELS: Dict[str, str] = {
    "mice": "PURR MODE ENABLED",
    "aquarium": "ZEN MODE ENABLED",
    "birds": "TWEET MODE ENABLED",
    "bugs": "BUZZ MODE ENABLED",
    "space": "COSMIC MODE ENABLED",
    "fireplace": "COZY MODE ENABLED",
    "laser": "LASER MODE ENABLED",
    "winter": "FROSTY MODE ENABLED",
    "city": "CITY MODE ENABLED",
    "rainforest": "JUNGLE MODE ENABLED",
    "deepsea": "ABYSS MODE ENABLED",
    "farm": "HARVEST MODE ENABLED",
    "maze": "CHEESE MODE ENABLED",
    "haunted": "SPOOKY MODE ENABLED",
    "dinosaur": "ROAR MODE ENABLED",
    "duckpond": "POND MODE ENABLED",
    "arcade": "ARCADE MODE ENABLED",
    "tasks": "TASK MODE ENABLED",
    "info": "INFO MODE ENABLED",
    "shuffle": "SHUFFLE MODE ENABLED",
}
LIVE_LABELS: Dict[str, str] = {"fireplace": "Christmas Special"}

LOGO_LINES: Tuple[str, ...] = (
    " ██████╗ █████╗ ████████╗███████╗██╗     ██╗██╗  ██╗",
    "██╔════╝██╔══██╗╚══██╔══╝██╔════╝██║     ██║╚██╗██╔╝",
    "██║     ███████║   ██║   █████╗  ██║     ██║ ╚███╔╝ ",
    "██║     ██╔══██║   ██║   ██╔══╝  ██║     ██║ ██╔██╗ ",
    "╚██████╗██║  ██║   ██║   ██║     ███████╗██║██╔╝ ██╗",
    " ╚═════╝╚═╝  ╚═╝   ╚═╝   ╚═╝     ╚══════╝╚═╝╚═╝  ╚═╝",
)
LOGO_WIDTH = max(len(line) for line in LOGO_LINES)
LOGO_SPLIT = 27


# ---------------------------------------------------------------------------
# Small drawing helpers
# ---------------------------------------------------------------------------


def _inner_text(frame: Frame, x_left: int, width: int, y: int, text: str, style: int) -> None:
    if width <= 0:
        return
    clean = str(text)[:width]
    x = x_left + max(0, (width - len(clean)) // 2)
    frame.text(x, y, clean, style, max_width=width - (x - x_left))


def _draw_title(frame: Frame, x_left: int, width: int, y: int, reveal: float = 1.0) -> None:
    parts = (("C A T", BLUE), ("  ", DEFAULT), ("F L I X", YELLOW))
    total = sum(len(t) for t, _ in parts)
    x = x_left + max(0, (width - total) // 2)
    remaining = int(round(len("C A T  F L I X") * max(0.0, min(1.0, reveal))))
    for text, style in parts:
        if remaining <= 0:
            break
        shown = text[:remaining]
        x = frame.text(x, y, shown, style, max_width=max(0, x_left + width - x))
        remaining -= len(text)
        x = x + max(0, len(text) - len(shown)) if len(shown) < len(text) else x


def _format_speed(speed: float) -> str:
    text = f"{speed:.2f}".rstrip("0")
    if text.endswith("."):
        text += "0"
    return text + "x"


def _format_clock(seconds: float) -> str:
    seconds = max(0, int(round(seconds)))
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


def _sync_size(stdscr: Any, renderer: CursesRenderer) -> bool:
    try:
        h, w = stdscr.getmaxyx()
    except curses.error:
        return False
    w, h = max(1, int(w)), max(1, int(h))
    if (w, h) != (renderer.w, renderer.h):
        renderer.resize(w, h)
        return True
    return False


def _pace(next_tick: float, fps: float) -> float:
    period = 1.0 / max(1.0, float(fps))
    next_tick += period
    now = time.monotonic()
    wait = next_tick - now
    if wait > 0:
        time.sleep(wait)
        return next_tick
    return now


# ---------------------------------------------------------------------------
# Animated startup logo
# ---------------------------------------------------------------------------


def _draw_mascot(frame: Frame, cx: int, y: int, t: float) -> None:
    """A wide-eyed CatFlix mascot that blinks and looks around."""
    if y < 0 or y + 3 >= frame.h:
        return
    blink = (t % 2.5) > 2.36
    look_phase = math.sin(t * 2.4)
    look = 1 if look_phase > 0.4 else (-1 if look_phase < -0.4 else 0)
    eye = "-" if blink else "o"
    gap = 3 + look
    rows = (
        " /\\_____/\\ ",
        "(  " + eye + " " * gap + eye + "  )",
        " \\   ^   / ",
        "  \\_____/  ",
    )
    for i, line in enumerate(rows):
        x0 = cx - len(line) // 2
        frame.text(x0, y + i, line, WHITE if i == 2 else BLUE, max_width=frame.w)
    ex1 = cx - len(rows[1]) // 2 + 3
    ex2 = ex1 + 1 + gap
    frame.put(ex1, y + 1, eye, YELLOW if not blink else SKY)
    frame.put(ex2, y + 1, eye, YELLOW if not blink else SKY)


def draw_logo(frame: Frame, t: float, total: float = 2.6, ascii_only: bool = False) -> None:
    """Draw one frame of the animated CatFlix startup logo."""
    frame.clear()
    w, h = frame.w, frame.h
    rng_t = t

    # Sparse twinkling stars.
    bg_count = max(8, min(52, (w * h) // 70))
    for i in range(bg_count):
        x = (i * 41 + 7) % w
        y = (i * 23 + 5) % h
        if math.sin(rng_t * 1.7 + i * 1.31) > -0.35:
            frame.put(x, y, "·" if i % 5 else "✦", SKY if i % 3 else BLUE)

    prompt = "press any key to skip"
    if w >= LOGO_WIDTH + 2 and h >= 13:
        show_mascot = h >= 24 and w >= 60
        stack_h = (4 + 1 if show_mascot else 0) + len(LOGO_LINES)
        top_y = max(1, (h - stack_h) // 2)
        logo_y = top_y + 5 if show_mascot else top_y
        lx = (w - LOGO_WIDTH) // 2

        if show_mascot:
            _draw_mascot(frame, w // 2, top_y, t)

        reveal_cols = int((LOGO_WIDTH + 2) * min(1.0, t / 0.75))
        for r, line in enumerate(LOGO_LINES):
            for c, ch in enumerate(line):
                if ch == " " or c >= reveal_cols:
                    continue
                if ascii_only:
                    style = BLUE if c < LOGO_SPLIT else YELLOW
                else:
                    if c < LOGO_SPLIT:
                        style = BLUE
                    elif c < LOGO_SPLIT + 7:
                        style = CYAN
                    else:
                        style = YELLOW
                frame.put(lx + c, logo_y + r, ch, style)

        tagline = "TERMINAL ENTERTAINMENT FOR CATS"
        tag_y = logo_y + len(LOGO_LINES) + 1
        if tag_y < h - 1:
            shown = int(max(0.0, min(1.0, (t - 0.35) / 0.65)) * len(tagline))
            if shown > 0:
                _inner_text(frame, 0, w, tag_y, tagline[:shown], CYAN)

        marquee_y = tag_y + 1
        if marquee_y < h - 2 and w >= 44:
            left = max(2, (w - 44) // 2)
            for mx in range(left, min(w - 2, left + 44), 2):
                frame.put(mx, marquee_y, "·", DIM)
            star_x = 4 + int((t * 17) % max(1, w - 8))
            frame.put(min(w - 2, star_x), marquee_y, "✦", YELLOW)

        if h >= 20 and t > 0.3:
            mouse_y = h - 5
            span = w + 32
            mouse_x = int(round(-15 + ((t - 0.3) / max(0.3, total - 0.3)) * span))
            if -12 <= mouse_x <= w + 2:
                draw_mouse(frame, mouse_x, mouse_y, 1, YELLOW, phase=t * 12.0, twitch=False)

        if h >= 13:
            frame.text_center(h - 2, prompt if w >= 26 else "any key: skip", SKY)
    elif w >= 16 and h >= 5:
        title = "C A T F L I X" if w >= 18 else "CATFLIX"
        shown = max(1, int(min(1.0, t / 0.65) * len(title)))
        frame.text_center(h // 2 - 1, title[:shown], YELLOW)
        if h >= 7:
            sub = "for curious cats"
            frame.text_center(h // 2, sub[: max(1, int(min(1.0, t / 0.7) * len(sub)))], CYAN)
        if h >= 9:
            tag = "terminal fun for cats"
            frame.text_center(h // 2 + 2, tag[: max(1, int(min(1.0, t / 0.7) * len(tag)))], WHITE)
        if h >= 10:
            frame.text_center(h - 2, prompt[: max(0, w - 2)], SKY)
    else:
        title = "CATFLIX"[: max(1, min(w, 7))]
        shown = max(1, int(min(1.0, t / 0.5) * len(title)))
        frame.text(max(0, (w - len(title)) // 2), max(0, h // 2), title[:shown], YELLOW, max_width=w)


def show_startup(stdscr: Any, renderer: CursesRenderer, fps: float = 30.0, duration: float = 2.6) -> None:
    """Play the animated logo.  Any key skips it."""
    start = time.monotonic()
    next_tick = start
    fps = max(5.0, min(30.0, float(fps)))
    while True:
        now = time.monotonic()
        elapsed = now - start
        if elapsed >= duration:
            break
        _sync_size(stdscr, renderer)
        key = stdscr.getch()
        if key != -1:
            if key == curses.KEY_RESIZE:
                _sync_size(stdscr, renderer)
            elif key == 3:
                raise KeyboardInterrupt
            else:
                break
        frame = renderer.frame
        frame.clear()
        draw_logo(frame, elapsed, duration, frame.ascii_only)
        renderer.present(frame)
        next_tick = _pace(next_tick, fps)


# ---------------------------------------------------------------------------
# Retro TV channel menu
# ---------------------------------------------------------------------------


def _draw_preview(frame: Frame, key: str, px: int, py: int, t: float) -> None:
    """A small animated scene preview for the selected channel."""
    if key == "mice":
        facing = 1 if int(t * 0.65) % 2 == 0 else -1
        draw_mouse(frame, px + 2 + int(round(2 * math.sin(t * 1.8))), py + 1, facing, YELLOW, t * 12.0)
        frame.text(px + 19, py + 1, " __ ", YELLOW)
        frame.text(px + 18, py + 2, "/o \\", YELLOW)
        frame.text(px + 18, py + 3, "\\__/", ORANGE)
        frame.put(px + 26, py, "·", SKY)
    elif key == "birds":
        draw_bird(frame, px + 3, py, 1, CYAN, t * 10.0, perched=False)
        frame.put(px + 20, py + 2, "~", WHITE)
        frame.put(px + 21, py + 3, "~", SKY)
        frame.put(px + 18, py + 4, "~", WHITE)
        frame.text(px + 24, py + 4, "--", BROWN)
        frame.put(px + 1, py + 1, "·", SKY)
    elif key == "aquarium":
        facing = 1 if int(t * 0.45) % 2 == 0 else -1
        fx = px + (3 if facing > 0 else 15) + int(round(3 * math.sin(t * 1.3)))
        draw_fish(frame, fx, py + 1, facing, YELLOW, t * 8.0)
        for k in range(3):
            by = py + 4 - int((t * 3.2 + k * 1.7) % 5)
            frame.put(px + 23 + k * 2, by, "o" if k % 2 else "°", CYAN if k % 2 else SKY)
        frame.put(px + 1, py + 4, "(", GREEN)
        frame.put(px + 1, py + 3, ")", GREEN)
        frame.put(px + 2, py + 2, "·", GREEN)
    elif key == "bugs":
        draw_butterfly(frame, px + 1 + int(round(3 * math.sin(t * 2.1))), py, PINK, t * 12.0)
        draw_beetle(frame, px + 14, py + 3, YELLOW, t * 9.0, 1)
        fly_x = px + 25 + int(round(2 * math.sin(t * 3.1)))
        fly_y = py + 1 + int(round(1.5 * math.sin(t * 2.3)))
        frame.put(fly_x, fly_y, "•", WHITE)
        frame.put(fly_x - 2, fly_y + 1, "·", SKY)
    elif key == "laser":
        lx = px + 4 + int(round((0.5 + 0.5 * math.sin(t * 1.25)) * 15))
        ly = py + 2 + int(round(math.sin(t * 1.9)))
        for k in range(1, 5):
            frame.put(lx - k * 2, py + 2, "·", DIM if k > 2 else SKY)
        for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
            frame.put(lx + dx, ly + dy, "·", YELLOW)
        frame.put(lx, ly, "●", YELLOW)
    elif key == "winter":
        frame.put(px + 1, py + 1, "❄", WHITE)
        frame.put(px + 24, py, "*", SKY)
        frame.put(px + 20, py + 4, "+", WHITE)
        frame.put(px + 5, py + 4, "*", SKY)
        draw_mouse(frame, px + 8, py + 2, 1, WHITE, t * 10.0, twitch=(int(t * 1.5) % 4 == 0), santa=True)
        frame.text(px + 21, py + 2, "/\\", GREEN)
        frame.text(px + 20, py + 3, "/  \\", GREEN)
        frame.text(px + 19, py + 4, "/____\\", GREEN)
        frame.put(px + 22, py + 1, "*", WHITE)
    elif key == "fireplace":
        frame.text(px + 2, py, "  ▄▄▄▄  ", BROWN)
        frame.text(px + 2, py + 1, " ▒▒▒▒▒▒ ", BROWN)
        frame.text(px + 2, py + 2, " ▒████▒ ", RED)
        frame.text(px + 2, py + 3, " ▒█▲▲█▒ ", ORANGE)
        frame.put(px + 5, py + 4, "▲" if math.sin(t * 2.0) > 0 else "█", YELLOW)
        frame.text(px + 14, py, "   /\\   ", GREEN)
        frame.text(px + 13, py + 1, "  /  \\  ", GREEN)
        frame.text(px + 12, py + 2, " /    \\ ", GREEN)
        frame.text(px + 11, py + 3, "/______\\", GREEN)
        frame.put(px + 14, py + 1, "●", YELLOW)
        frame.put(px + 17, py + 2, "●", RED)
        frame.put(px + 14, py + 3, "●", BLUE)
        frame.put(px + 24, py, "❄", WHITE)
        frame.put(px + 22, py + 2, "·", SKY)
    elif key == "city":
        draw_cat(frame, px + 9, py + 4, 1, YELLOW, "walk", int(t * 7.0) % 2)
        draw_mouse(frame, px + 17, py + 2, -1, WHITE, t * 12.0)
        frame.put(px + 1, py + 4, "·", DIM)
        frame.put(px + 26, py + 1, "·", SKY)
    elif key == "rainforest":
        frame.text(px + 1, py, "  /\\  /\\  ", GREEN)
        frame.text(px + 1, py + 1, " /  \\/  \\ ", GREEN)
        frame.text(px + 2, py + 2, " |~|~|~| ", DIM)
        px2 = px + 12 + int(round(3 * math.sin(t * 1.7)))
        frame.put(px2, py + 1, "o", YELLOW)
        frame.put(px2 + 2, py + 1, ">", RED)
        for k in range(3):
            frame.put(px + 20 + k * 2, py + int((t * 9 + k * 1.7) % 5), "/", SKY)
        frame.put(px + 2 + int(round(3 * math.sin(t * 1.3))), py + 4, "o", PINK)
        frame.text(px + 9, py + 4, "(___) ", GREEN)
    elif key == "deepsea":
        jx = px + 4 + int(round(2 * math.sin(t * 0.9)))
        frame.text(jx, py, " ___ ", CYAN)
        frame.text(jx, py + 1, "(o o)", MAGENTA)
        frame.text(jx, py + 2, "\\___/", MAGENTA)
        for k in range(3):
            frame.put(jx + 1 + k * 2, py + 3 + (int(t * 4 + k) % 2), "|", SKY)
        frame.text(px + 16, py + 1, "<>< ", YELLOW)
        for k in range(3):
            frame.put(px + 24, py + 4 - int((t * 4 + k * 1.5) % 5), "o", WHITE)
    elif key == "farm":
        frame.text(px + 1, py + 1, " /\\ ", WHITE)
        frame.text(px + 1, py + 2, "/__\\", RED)
        frame.text(px + 1, py + 3, "|[]|", RED)
        frame.text(px + 9 + int(round(3 * math.sin(t * 2))), py + 3, ">(o)", WHITE)
        tx = px + 17 + int(round(4 * math.sin(t * 1.2)))
        frame.text(tx, py + 2, "___ ", GREEN)
        frame.text(tx - 1, py + 3, "/_\\ ", GREEN)
        frame.put(px + 24, py + 4, "O", YELLOW)
        frame.put(px + 25, py + 4, "O", YELLOW)
    elif key == "maze":
        for r in range(4):
            line = "".join("#" if ((r * 5 + c * 3 + int(t * 0.8)) % 7 in (0, 1, 3)) else " " for c in range(9))
            frame.text(px + 3, py + r, line, BLUE if r % 2 else DIM)
        frame.text(px + 3 + int(round(2 + 2 * math.sin(t * 1.6))), py + 1, "o>", WHITE)
        frame.text(px + 11, py + 2, "◆", YELLOW)
        frame.put(px + 17, py + 1, "~", SKY)
    elif key == "haunted":
        frame.put(px + 22, py, "(", WHITE)
        frame.put(px + 23, py + 1, ")", WHITE)
        frame.text(px + 12, py + 1, " /\\/\\ ", PINK)
        frame.text(px + 12, py + 2, " (o o)", WHITE)
        frame.text(px + 13, py + 3, " ~~~ ", SKY)
        frame.text(px + 2, py + 2, "  /\\  ", BLUE)
        frame.text(px + 1, py + 3, " /  \\ ", BLUE)
        frame.text(px + 1, py + 4, "/____\\", DIM)
        frame.text(px + 18, py + 4, "~~~", DIM)
    elif key == "dinosaur":
        frame.text(px + 1, py, "  /\\  ", DIM)
        frame.text(px + 1, py + 1, " /  \\ ", BROWN)
        frame.text(px + 1, py + 2, "/__▲_\\", BROWN)
        frame.put(px + 3, py + 1, "▲", RED)
        frame.put(px + 2, py + 3, "·", ORANGE)
        dx = int(round(3 * math.sin(t * 1.0)))
        frame.text(px + 11 + dx, py + 1, " ____", GREEN)
        frame.text(px + 10 + dx, py + 2, "/ o  \\_", GREEN)
        frame.text(px + 10 + dx, py + 3, "|__|__|", GREEN)
        frame.put(px + 23, py + 1, "v", CYAN)
    elif key == "duckpond":
        dx = px + 3 + int(round(3 * math.sin(t * 1.1)))
        frame.text(dx, py + 1, " _/o\\_ ", YELLOW)
        frame.text(dx, py + 2, "(___  >", YELLOW)
        frame.text(dx - 2, py + 3, " ~ ~ ~ ", SKY)
        frame.text(px + 16, py + 3, "(___) ", GREEN)
        frame.put(px + 24 + int(round(2 * math.sin(t * 2))), py + 1, "o", CYAN)
        frame.put(px + 26 + int(round(2 * math.sin(t * 2))), py + 1, "~", CYAN)
        frame.put(px + 18, py, "*", PINK)
    elif key == "arcade":
        hx = px + 8 + int(round(5 * math.sin(t * 1.8)))
        frame.text(hx, py + 2, "/\\_/\\", YELLOW)
        frame.text(hx, py + 3, "(o.o)", YELLOW)
        frame.put(px + 4 + int((t * 7) % 18), py + int((t * 11) % 3), "★", CYAN)
        frame.put(px + 2 + int((t * 5) % 16), py + 1, "◆", PINK)
        frame.put(px + 20, py + 1, "·", SKY)
        frame.put(px + 22, py + 3, "+", MAGENTA)
    elif key in ("tasks", "info"):
        frame.text(px + 1, py, " /\\_/\\", YELLOW)
        frame.text(px + 1, py + 1, "( o.o )" if int(t * 2) % 4 else "( -.- )", WHITE)
        frame.text(px + 1, py + 2, " > ^ <", YELLOW)
        if key == "tasks":
            frame.text(px + 11, py, "[x] DONE", GREEN)
            frame.text(px + 11, py + 1, "[ ] NEXT", WHITE)
            frame.text(px + 11, py + 2, "[ ] LATER", SKY)
        else:
            frame.text(px + 11, py, "CH 99", YELLOW)
            frame.text(px + 11, py + 1, "HELP + INFO", WHITE)
            frame.text(px + 11, py + 2, "MR. WHISKERS", SKY)
        frame.put(px + 24, py + 4, "·", SKY)


def _draw_knob(frame: Frame, x: int, y: int, marker: str, style: int = YELLOW) -> None:
    frame.text(x, y, " .-. ", CYAN)
    frame.text(x, y + 1, "( " + marker + " )", style)
    frame.text(x, y + 2, " `-' ", CYAN)


def _draw_tv_menu(frame: Frame, selected: int, t: float) -> None:
    w, h = frame.w, frame.h
    antenna = h >= 24
    th = min(25, (h - 4) if antenna else (h - 2))
    tw = min(90, w - 4)
    x = (w - tw) // 2
    y = (h - th) // 2 + (1 if antenna else 0)
    if y < 0:
        y = 0

    # Rabbit-ear antenna and its little red light.
    if antenna and y >= 2:
        cx = x + tw // 2
        frame.text(cx - 9, y - 2, "\\       /", CYAN)
        frame.text(cx - 5, y - 1, "\\     /", SKY)
        frame.put(cx, y - 1, "●", RED)
        if y >= 3:
            frame.put(cx - 11, y - 3, "·", SKY)
            frame.put(cx + 11, y - 3, "·", SKY)

    # Cabinet, screen bezel, and feet.  Clear the inside so backdrop stars
    # do not show through the controls or channel names.
    frame.box(x, y, tw, th, BLUE, double=True)
    frame.fill(x + 1, y + 1, tw - 2, th - 2, " ", DEFAULT)
    sx, sy = x + 2, y + 2
    sw, sh = tw - 11, th - 4
    frame.box(sx, sy, sw, sh, CYAN, double=False)
    frame.fill(sx + 1, sy + 1, sw - 2, sh - 2, " ", DEFAULT)
    if y + th < h:
        for fx in (x + 4, x + tw - 8):
            frame.text(fx, y + th, "▄▄▄", BLUE)

    ix, iy = sx + 1, sy + 1
    iw, ih = sw - 2, sh - 2
    if iw < 30 or ih < 10:
        _draw_compact_menu(frame, selected, t)
        return
    split = max(20, int(iw * 0.56))
    lw = split - 2
    rx = ix + split + 2
    rw = iw - split - 2
    info = MENU_ITEMS[selected]
    preview_key = SCRIPTED_KEYS[int(t / 1.6) % len(SCRIPTED_KEYS)] if info["key"] == "shuffle" else info["key"]

    # Screen header and moving marquee.
    _draw_title(frame, ix, iw, iy)
    for mx in range(ix + 2, ix + iw - 2):
        frame.put(mx, iy + 1, "·", DIM)
    star_x = ix + 3 + int((t * 11) % max(1, iw - 6))
    frame.put(star_x, iy + 1, "✦", YELLOW)
    frame.put(ix + iw - 3 - ((star_x - ix) % max(1, iw - 6)), iy + 1, "✦", WHITE)
    frame.vline(ix + split + 1, iy + 2, iy + ih - 2, "│", SKY)

    # Left side: current channel information.
    frame.text(ix + 2, iy + 2, "CHANNEL" if info["key"] != "shuffle" else "SHUFFLE MODE", SKY, max_width=lw)
    label_x = ix + 2
    badge = "[" + (info["number"] if info["number"] else "S") + "]"
    label_x = frame.text(label_x, iy + 3, badge, YELLOW)
    label_x = frame.text(label_x + 1, iy + 3, info["name"].upper(), WHITE, max_width=max(0, ix + split - 1 - label_x))
    tag_lines = textwrap.wrap(info["tagline"], width=max(10, lw))[:2]
    for i, line in enumerate(tag_lines):
        frame.text(ix + 2, iy + 4 + i, line, SKY, max_width=lw)
    prev_top = iy + max(7, ih - 6)
    _draw_preview(frame, preview_key, ix + 3, prev_top, t)

    # Right side: every channel choice.
    frame.text(rx, iy + 2, "CHANNELS", SKY, max_width=rw)
    list_top = iy + 3
    list_rows = max(1, (iy + ih - 1) - list_top)
    total = len(MENU_ITEMS)
    start = 0 if total <= list_rows else max(0, min(total - list_rows, selected - list_rows // 2))
    for row_i in range(list_rows):
        idx = start + row_i
        if idx >= total:
            break
        item = MENU_ITEMS[idx]
        row = list_top + row_i
        is_selected = idx == selected
        marker = "►" if is_selected else " "
        name_style = YELLOW if is_selected else WHITE
        num_style = YELLOW if is_selected else CYAN
        frame.text(rx, row, marker, YELLOW)
        num_text = item["number"] if item["number"] else "S"
        frame.text(rx + 2, row, num_text.rjust(2), num_style, max_width=2)
        name_x = rx + 5
        frame.text(name_x, row, item["name"].upper(), name_style, max_width=max(0, rx + rw - name_x))
    if start > 0:
        frame.put(rx + rw - 1, list_top, "▲", YELLOW)
    if start + list_rows < total:
        frame.put(rx + rw - 1, list_top + list_rows - 1, "▼", YELLOW)

    hint = "↑↓ BROWSE  1-17/98/99 CH  S SHUF  ENTER WATCH  Q QUIT"
    _inner_text(frame, ix, iw, iy + ih - 1, hint, SKY)

    # Right control panel: knobs, VU meter, and power light.
    panel_x = sx + sw + 2
    knob_col = panel_x + 1
    frame.text(panel_x + 2, y + 2, "TV", CYAN)
    frame.text(panel_x + 2, y + 3, "CH", SKY)
    knob_markers = ("/", "-", "\\", "-")
    _draw_knob(frame, knob_col, y + 4, knob_markers[selected % 4], YELLOW)
    frame.text(panel_x + 2, y + 8, "VU", SKY)
    for bar in range(4):
        level = 0.25 + 0.75 * abs(math.sin(t * 3.1 + bar * 0.9 + selected * 0.6))
        cells = 1 + int(level * 3.0)
        for row in range(4):
            lit = (4 - row) <= cells
            for col in range(4):
                if lit and col < 3 + (1 if level > 0.82 else 0) - (1 if col == 3 and bar % 2 else 0):
                    style = YELLOW if row == 0 else (WHITE if col >= 2 else CYAN)
                    frame.put(panel_x + 1 + col, y + 9 + row, "█", style)
                else:
                    frame.put(panel_x + 1 + col, y + 9 + row, "·", DIM)
    power_y = y + th - 4
    if power_y > y + 12:
        pulse = math.sin(t * 2.0) > -0.4
        frame.put(panel_x + 3, power_y, "●" if pulse else "○", RED if pulse else DIM)


def _draw_compact_menu(frame: Frame, selected: int, t: float) -> None:
    w, h = frame.w, frame.h
    if w >= 26 and h >= 8:
        frame.box(0, 0, w, h, BLUE, double=True)
        frame.fill(1, 1, w - 2, h - 2, " ", DEFAULT)
        _draw_title(frame, 2, w - 4, 1)
        list_top = 3 if h >= 10 else 2
        bottom_reserved = 3 if h >= 10 else 1
        total = len(MENU_ITEMS)
        visible = max(1, min(total, h - list_top - bottom_reserved))
        start = 0 if visible >= total else max(0, min(total - visible, selected - visible // 2))
        for row_i in range(visible):
            idx = start + row_i
            row_y = list_top + row_i
            if row_y >= h - 1:
                break
            info = MENU_ITEMS[idx]
            is_sel = idx == selected
            marker = "►" if is_sel else " "
            num_text = info["number"] if info["number"] else "S"
            text = f"{marker} {num_text.rjust(2)} {info['name'].upper()}"
            frame.text(2, row_y, text, YELLOW if is_sel else (WHITE if idx % 2 == 0 else SKY), max_width=w - 4)
        if h >= 10:
            desc = MENU_ITEMS[selected]["tagline"]
            frame.text(2, h - 3, desc, SKY, max_width=w - 4)
            _inner_text(frame, 1, w - 2, h - 2, "1-17/98/99  S SHUF  ↑↓ BROWSE  ENTER  Q QUIT", CYAN)
        return

    # Very small terminal: keep the menu usable with just the essentials.
    title = "CATFLIX"[: max(1, w)]
    if h >= 1:
        frame.text(max(0, (w - len(title)) // 2), 0, title, YELLOW, max_width=w)
    visible = max(1, h - 1)
    total = len(MENU_ITEMS)
    start = max(0, min(max(0, total - visible), selected - visible // 2))
    for row_i in range(visible):
        idx = start + row_i
        if idx >= total:
            break
        info = MENU_ITEMS[idx]
        marker = ">" if idx == selected else " "
        num_text = info["number"] if info["number"] else "S"
        text = f"{marker}{num_text.rjust(2)} {info['name']}"
        frame.text(0, 1 + row_i, text, YELLOW if idx == selected else WHITE, max_width=w)


def draw_channel_menu(frame: Frame, selected: int, t: float, ascii_only: bool = False) -> None:
    """Draw the retro TV channel selection screen."""
    frame.clear()
    w, h = frame.w, frame.h
    selected = max(0, min(len(MENU_ITEMS) - 1, int(selected)))

    # Backdrop sparkle field.
    count = max(6, min(54, (w * h) // 65))
    for i in range(count):
        x = (i * 53 + 7) % w
        y = (i * 29 + 3) % h
        if math.sin(t * 1.5 + i * 1.9) > -0.25:
            frame.put(x, y, "·" if i % 4 else "✦", SKY if i % 3 else DIM)

    if w >= 76 and h >= 22:
        _draw_tv_menu(frame, selected, t)
    else:
        _draw_compact_menu(frame, selected, t)


def channel_select_screen(
    stdscr: Any, renderer: CursesRenderer, fps: float = 24.0, initial: int = 0
) -> Optional[str]:
    """Run the channel menu.  Returns a channel key, or None to quit."""
    selected = max(0, min(len(MENU_ITEMS) - 1, int(initial)))
    start = time.monotonic()
    next_tick = start
    fps = max(8.0, min(30.0, float(fps)))
    pending: Optional[str] = None
    deadline = 0.0

    def choose(number: str) -> Optional[str]:
        key = normalize_channel(number)
        if key is None or key == "shuffle":
            return None
        return key

    while True:
        now = time.monotonic()
        if pending is not None and now >= deadline:
            chosen = choose(pending)
            pending = None
            if chosen is not None:
                return chosen
        while True:
            key = stdscr.getch()
            if key == -1:
                break
            if key == curses.KEY_RESIZE:
                _sync_size(stdscr, renderer)
                continue
            if key in (ord("q"), ord("Q"), 27, 3):
                return None
            if key in (curses.KEY_UP, ord("k"), ord("K"), curses.KEY_LEFT, ord("h")):
                pending = None
                selected = (selected - 1) % len(MENU_ITEMS)
            elif key in (curses.KEY_DOWN, ord("j"), ord("J"), curses.KEY_RIGHT, ord("l")):
                pending = None
                selected = (selected + 1) % len(MENU_ITEMS)
            elif key in (10, 13, curses.KEY_ENTER, ord(" ")):
                pending = None
                return MENU_KEYS[selected]
            elif ord("0") <= key <= ord("9"):
                digit = chr(key)
                if pending == "1" and digit in "01234567":
                    pending = None
                    chosen = choose("1" + digit)
                    if chosen is not None:
                        return chosen
                elif pending == "9" and digit in "89":
                    pending = None
                    chosen = choose("9" + digit)
                    if chosen is not None:
                        return chosen
                elif digit in "19":
                    # 1 may become 10-17; 9 may become 98/99.  Both wait
                    # briefly, then resolve to CH 01 / CH 09 on timeout.
                    if pending is not None:
                        chosen = choose(pending)
                        if chosen is not None:
                            return chosen
                    pending = digit
                    deadline = time.monotonic() + DIGIT_TIMEOUT
                elif digit != "0":
                    if pending is not None:
                        chosen = choose(pending)
                        pending = None
                        if chosen is not None:
                            return chosen
                    chosen = choose(digit)
                    if chosen is not None:
                        return chosen
                # "0" alone is reserved for CH 00 and ignored in standalone.
            elif key in (ord("s"), ord("S")):
                return "shuffle"
        _sync_size(stdscr, renderer)
        frame = renderer.frame
        frame.clear()
        draw_channel_menu(frame, selected, time.monotonic() - start, frame.ascii_only)
        renderer.present(frame)
        next_tick = _pace(next_tick, fps)


# ---------------------------------------------------------------------------
# Scrollable channel guide with animated previews
# ---------------------------------------------------------------------------


def _guide_number(item: Dict[str, str]) -> str:
    if item["key"] == "vulnwatch":
        return "00"
    if item["number"]:
        return f"{int(item['number']):02d}"
    return "S"


def draw_guide(
    frame: Frame,
    selected: int,
    current_key: str,
    t: float,
    ascii_only: bool = False,
    vulnwatch: bool = False,
    vulnwatch_status: str = "",
) -> None:
    """Draw the scrollable, animated channel guide."""
    frame.clear()
    w, h = frame.w, frame.h
    items = guide_items(vulnwatch)
    if not items:
        return
    selected = max(0, min(len(items) - 1, int(selected)))

    # Backdrop sparkles.
    count = max(6, min(54, (w * h) // 65))
    for i in range(count):
        x = (i * 53 + 7) % max(1, w)
        y = (i * 29 + 3) % max(1, h)
        if math.sin(t * 1.5 + i * 1.9) > -0.25:
            frame.put(x, y, "·" if i % 4 else "✦", SKY if i % 3 else DIM)

    item = items[selected]
    num = _guide_number(item)
    title_style = GREEN if item["key"] == "vulnwatch" else YELLOW

    # Small terminals: a compact scrolling list keeps every name readable.
    # The split list + animated preview layout needs about 52 columns.
    if w < 52 or h < 10:
        if w >= 30 and h >= 8:
            frame.box(0, 0, w, h, BLUE, double=True)
            frame.text(2, 1, "▶ CATFLIX", YELLOW, max_width=12)
            list_top = 3
            footer_h = 3
        else:
            title = "▶ CATFLIX GUIDE" if w >= 18 else "GUIDE"
            frame.text(0, 0, title[:w], YELLOW, max_width=w)
            list_top = 1
            footer_h = 1 if h >= 5 else 0
        visible = max(1, h - list_top - footer_h)
        total = len(items)
        start = 0 if total <= visible else max(0, min(total - visible, selected - visible // 2))
        for i in range(visible):
            idx = start + i
            if idx >= total:
                break
            entry = items[idx]
            is_sel = idx == selected
            marker = ">" if frame.ascii_only else ("►" if is_sel else " ")
            entry_num = _guide_number(entry)
            playing = " ●" if entry["key"] == current_key and entry["key"] != "vulnwatch" else ""
            text = f"{marker} {entry_num} {entry['name'].upper()}{playing}"
            style = GREEN if entry["key"] == "vulnwatch" else (YELLOW if is_sel else WHITE)
            frame.text(0 if list_top == 1 else 1, list_top + i, text, style, max_width=w - (0 if list_top == 1 else 2))
        if start > 0 and list_top > 1:
            frame.put(w - 2, list_top, "▲", YELLOW)
        if start + visible < total and list_top > 1:
            frame.put(w - 2, list_top + visible - 1, "▼", YELLOW)
        if footer_h:
            item = items[selected]
            title = f"CH {num} · {item['name']}"
            if footer_h >= 3 and w >= len(title) + 4:
                frame.text(2, h - 3, title, title_style, max_width=w - 4)
            hint = "↑↓ ENTER WATCH  ESC BACK  S SHUF  Q QUIT" if w >= 46 else ("ENTER WATCH  ESC BACK" if w >= 24 else "ENTER ESC")
            hint_y = (h - 1) if list_top == 1 else ((h - 2) if footer_h >= 3 else (h - 1))
            frame.text(2 if list_top > 1 else 0, hint_y, hint[: max(1, w - (4 if list_top > 1 else 0))], SKY, max_width=w - (4 if list_top > 1 else 0))
        return

    # Full guide frame with golden brand, channel title, list and preview.
    frame.box(0, 0, w, h, BLUE, double=True)
    frame.text(2, 1, "▶ CATFLIX", YELLOW, max_width=12)
    if w >= 62:
        frame.text(max(12, (w - 13) // 2), 1, "CHANNEL GUIDE", SKY, max_width=13)
    title = f"CH {num} · {item['name']}"
    if w >= len(title) + 20:
        frame.text(w - len(title) - 2, 1, title, title_style, max_width=len(title))
    frame.hline(2, 1, w - 2, "─", DIM)

    left_x = 2
    list_top = 3
    list_bottom = h - 3
    visible = max(1, list_bottom - list_top + 1)
    left_w = max(14, min(28, int(w * 0.40)))
    total = len(items)
    start = 0 if total <= visible else max(0, min(total - visible, selected - visible // 2))
    for i in range(visible):
        idx = start + i
        if idx >= total:
            break
        entry = items[idx]
        is_sel = idx == selected
        y = list_top + i
        marker = "►" if is_sel else " "
        frame.text(left_x, y, marker, YELLOW if is_sel else DIM, max_width=1)
        entry_num = _guide_number(entry)
        num_style = GREEN if entry["key"] == "vulnwatch" else (YELLOW if is_sel else CYAN)
        nx = frame.text(left_x + 2, y, entry_num, num_style, max_width=2)
        playing = " ●" if entry["key"] == current_key and entry["key"] != "vulnwatch" else ""
        name_style = GREEN if entry["key"] == "vulnwatch" else (YELLOW if is_sel else WHITE)
        frame.text(nx + 1, y, entry["name"].upper() + playing, name_style, max_width=max(0, left_x + left_w - (nx + 1)))
    if start > 0:
        frame.put(left_x + left_w, list_top, "▲", YELLOW)
    if start + visible < total:
        frame.put(left_x + left_w, list_bottom, "▼", YELLOW)
    frame.vline(left_x + left_w + 1, 3, h - 4, "│", SKY)

    # Right side: selected channel information and an animated preview.
    rx = left_x + left_w + 3
    rw = w - rx - 2
    if rw >= 10:
        frame.text(rx, 3, item["name"], title_style, max_width=rw)
        tag_lines = textwrap.wrap(item["tagline"], width=max(8, rw))[:2]
        for i, line in enumerate(tag_lines):
            frame.text(rx, 4 + i, line, SKY, max_width=rw)
        py = 4 + len(tag_lines) + 1
        if item["key"] == "vulnwatch":
            frame.text(rx, py, "VULNWATCH", GREEN, max_width=rw)
            frame.text(rx, py + 1, "/##\\", GREEN, max_width=rw)
            frame.text(rx, py + 2, "\\##/", GREEN, max_width=rw)
            status = vulnwatch_status.strip() or "REMOTE DASHBOARD · CH 00"
            frame.text(rx, py + 4, status, WHITE if vulnwatch_status.strip() else SKY, max_width=rw)
        else:
            _draw_preview(frame, item["key"], rx + 2, py, t)
        if current_key in SCRIPTED_KEYS + UTILITY_KEYS and h >= 10:
            now = channel_info(current_key)["name"]
            frame.text(rx, h - 3, "● NOW PLAYING · " + now, SKY, max_width=rw)

    long_hint = "↑↓ SELECT  ENTER WATCH  1-17/98/99 JUMP  ESC BACK  S SHUF  SPACE PAUSE  H HUD  Q QUIT"
    short_hint = "↑↓ ENTER  ESC BACK  S SHUF  Q QUIT"
    hint = long_hint if len(long_hint) <= w - 4 else (short_hint if len(short_hint) <= w - 4 else "ESC BACK")
    frame.text(max(2, (w - len(hint)) // 2), h - 2, hint, SKY, max_width=max(0, w - 4))


# ---------------------------------------------------------------------------
# HUD, joke banner, toast, and pause overlay
# ---------------------------------------------------------------------------


def _blit_black(frame: Frame, x: int, y: int, width: int, height: int) -> None:
    x0 = max(0, int(x))
    y0 = max(0, int(y))
    x1 = min(frame.w, int(x + width))
    y1 = min(frame.h, int(y + height))
    if x0 < x1 and y0 < y1:
        frame.fill(x0, y0, x1 - x0, y1 - y0, " ", DEFAULT)


def draw_hud(
    frame: Frame,
    controller: ShowController,
    paused: bool,
    speed: float,
    remaining: Optional[float],
) -> None:
    """Draw the golden television chrome.

    Top-left: the golden CatFlix brand.  Top-right: channel number and title.
    Bottom-left: live status.  Bottom-right: mode indicator.  A compact
    telemetry strip and a control hint sit between them when space allows.
    """
    w, h = frame.w, frame.h
    if w < 12 or h < 1:
        return
    info = channel_info(controller.channel_key)
    channel_key = info["key"]
    shuffle = controller.in_shuffle
    remaining_shuffle = max(0, int(round(controller.shuffle_interval - controller.shuffle_elapsed)))
    title = f"CH {int(info['number']):02d} · {info['name']}"
    mode_text = MODE_LABELS.get(channel_key, "TV MODE ENABLED")
    live_name = LIVE_LABELS.get(channel_key, info["name"])
    if shuffle:
        live_name = f"{live_name} · NEXT {remaining_shuffle}s"
        mode_text = "SHUFFLE MODE ENABLED"

    # ---- Top row: golden brand (left), telemetry (middle), channel (right).
    frame.hline(0, 0, w - 1, " ", DEFAULT)
    brand = "▶ CATFLIX"
    x = 1 if w >= 4 else 0
    if w >= len(brand) + 2:
        x = frame.text(x, 0, brand, YELLOW, max_width=w)
        brand_right = x
    else:
        brand_right = frame.text(0, 0, brand, YELLOW, max_width=w)

    laser_on = controller.laser_active
    tele_parts: List[Tuple[str, int]] = [("SPEED ", SKY), (_format_speed(speed), CYAN)]
    if remaining is not None:
        tele_parts.extend([("  LEFT ", SKY), (_format_clock(remaining), WHITE)])
    else:
        tele_parts.extend([("  ", DEFAULT), ("LIVE", WHITE)])
    tele_parts.extend([("  LASER ", SKY), ("ON" if laser_on else "OFF", YELLOW if laser_on else DIM)])
    if paused:
        tele_parts.extend([("  ", DEFAULT), ("PAUSED", RED)])
    telemetry = "".join(text for text, _ in tele_parts)

    title_style = YELLOW
    title_right = w - 1
    if w >= len(title) + 2:
        title_x = w - len(title) - 1
        # Golden channel number, pale title, all in the upper-right corner.
        frame.text(title_x, 0, title, YELLOW, max_width=len(title))
        title_right = title_x - 1
        # Mark the channel number itself in bright gold and the title in white.
        frame.text(title_x, 0, title[:5], YELLOW, max_width=5)
        frame.text(title_x + 5, 0, title[5:], WHITE, max_width=w - title_x - 5)
    else:
        # Very narrow: show as much of the channel title as fits.
        title_x = max(0, w - len(title))
        frame.text(title_x, 0, title[: w - title_x], YELLOW, max_width=w - title_x)
        title_right = title_x - 1

    # Fit the telemetry between the brand and the channel title when possible.
    tele_x = title_right - len(telemetry) - 1
    if tele_x > brand_right + 1:
        tx = tele_x
        for text, style in tele_parts:
            tx = frame.text(tx, 0, text, style, max_width=title_right)
    else:
        short_parts = [("SPEED ", SKY), (_format_speed(speed), CYAN)]
        if remaining is not None:
            short_parts.extend([("  LEFT ", SKY), (_format_clock(remaining), WHITE)])
        short_telemetry = "".join(text for text, _ in short_parts)
        sx = title_right - len(short_telemetry) - 1
        if sx > brand_right + 1:
            tx = sx
            for text, style in short_parts:
                tx = frame.text(tx, 0, text, style, max_width=title_right)

    # ---- Bottom row: live status (left), hint (middle), mode (right).
    if h >= 2:
        frame.hline(h - 1, 0, w - 1, " ", DEFAULT)
        bottom = h - 1
        # Live status.
        live_parts: List[Tuple[str, int]] = [
            ("● ", RED), ("LIVE", WHITE), (" · ", SKY), (live_name, WHITE),
        ]
        live_text = "".join(text for text, _ in live_parts)
        live_x = 1
        lx = live_x
        for text, style in live_parts:
            lx = frame.text(lx, bottom, text, style, max_width=w)
        live_end = live_x + len(live_text)

        # Mode indicator, right aligned.
        mode_x = w - len(mode_text) - 1
        if mode_x >= live_end + 1:
            frame.text(mode_x, bottom, mode_text, YELLOW, max_width=w)
            mode_start = mode_x
        else:
            mode_start = w

        # Optional control hint, only when it fits cleanly between the captions.
        available = mode_start - live_end - 4
        medium_hint = "↑↓ CH  ←→ GUIDE  S SHUF  SPACE  H HUD  Q QUIT"
        short_hint = "S SHUF  H HUD  Q QUIT"
        hint = medium_hint if len(medium_hint) <= available else (short_hint if len(short_hint) <= available else "")
        if hint:
            hint_x = live_end + 2 + max(0, (available - len(hint)) // 2)
            frame.text(hint_x, bottom, hint, SKY, max_width=max(0, mode_start - hint_x - 2))

    # "Previously on CatFlix..." banner during shuffle transitions.
    if controller.joke_text and controller.joke_timer > 0 and w >= 22 and h >= 7:
        header = "Previously on CatFlix..."
        max_text = max(12, min(62, w - 8))
        joke_lines = textwrap.wrap(controller.joke_text, width=max_text)[:2]
        inner = max([len(header)] + [len(line) for line in joke_lines])
        bw = min(w - 2, inner + 4)
        bh = 2 + len(joke_lines)
        bx = max(1, (w - bw) // 2)
        by = max(2, h - 2 - bh)
        _blit_black(frame, bx, by, bw, bh)
        frame.box(bx, by, bw, bh, YELLOW, double=False)
        _inner_text(frame, bx + 2, bw - 4, by + 1, header[: bw - 4], YELLOW)
        for i, line in enumerate(joke_lines):
            _inner_text(frame, bx + 2, bw - 4, by + 2 + i, line[: bw - 4], WHITE)
    elif controller.joke_timer <= 0:
        controller.joke_text = None

    # Pause overlay.
    if paused and w >= 16 and h >= 7:
        label = "PAUSED  -  SPACE TO RESUME" if w >= 34 else "PAUSED"
        bw = min(w - 2, len(label) + 6)
        bh = 3
        bx = max(0, (w - bw) // 2)
        by = max(1, (h - bh) // 2)
        _blit_black(frame, bx, by, bw, bh)
        frame.box(bx, by, bw, bh, YELLOW, double=False)
        _inner_text(frame, bx + 2, bw - 4, by + 1, label[: bw - 4], YELLOW)


def draw_toast(frame: Frame, text: str) -> None:
    w, h = frame.w, frame.h
    if not text or w < len(text) + 4 or h < 3:
        return
    clean = text[: w - 4]
    x = (w - len(clean)) // 2
    y = h - 2
    _blit_black(frame, x - 1, y, len(clean) + 2, 1)
    frame.text(x, y, clean, YELLOW)


# ---------------------------------------------------------------------------
# Interactive application
# ---------------------------------------------------------------------------


class CatFlixApp:
    """The main animation loop and key handling."""

    def __init__(
        self,
        renderer: Any,
        stdscr: Any,
        *,
        cat_mode: bool,
        mode: str,
        start_channel: Optional[str],
        duration_seconds: Optional[float],
        fps: int,
        speed: float = 1.0,
        jokes: bool = True,
        laser_color: str = "blue",
        vulnwatch: bool = False,
        vulnwatch_status: str = "",
        seed: Optional[int] = None,
    ) -> None:
        self.renderer = renderer
        self.stdscr = stdscr
        self.cat_mode = bool(cat_mode)
        self.fps = max(1, int(fps))
        self.duration_sec = duration_seconds
        self.session_elapsed = 0.0
        self.speed = max(SPEED_MIN, min(SPEED_MAX, float(speed)))
        self.paused = False
        self.running = True
        self.ui_visible = not self.cat_mode
        self.toast_text: Optional[str] = None
        self.toast_timer = 0.0
        self.rng = random.Random(seed) if seed is not None else random.Random()
        self.controller = ShowController(
            renderer.w,
            renderer.h,
            ascii_only=getattr(renderer, "ascii_only", False),
            rng=self.rng,
            mode=mode,
            start_channel=start_channel,
            ui_visible=self.ui_visible,
            jokes=bool(jokes and not self.cat_mode),
            laser_color=laser_color,
        )
        self.vulnwatch = bool(vulnwatch)
        self.vulnwatch_status = str(vulnwatch_status or "")
        self.guide_open = False
        self.guide_selected = 0
        self.guide_from_key: Optional[str] = None
        self.return_to_vulnwatch = False
        self._digit_buffer: Optional[str] = None
        self._digit_deadline = 0.0
        self.seed = seed

    # -- feedback ------------------------------------------------------------

    def notify(self, text: str, seconds: float = 1.6) -> None:
        if self.cat_mode or not self.ui_visible:
            return
        self.toast_text = text
        self.toast_timer = float(seconds)

    def _remaining(self) -> Optional[float]:
        if self.duration_sec is None:
            return None
        return max(0.0, self.duration_sec - self.session_elapsed)

    # -- input ---------------------------------------------------------------

    # -- guide, digits, and channel selection --------------------------------

    def guide_items(self) -> List[Dict[str, str]]:
        return guide_items(self.vulnwatch)

    def open_guide(self) -> None:
        if self.cat_mode or self.guide_open:
            return
        items = self.guide_items()
        key = self.controller.channel_key
        idx = next((i for i, item in enumerate(items) if item["key"] == key), 0)
        self.guide_selected = max(0, min(len(items) - 1, idx))
        self.guide_from_key = key
        self.guide_open = True
        self._digit_buffer = None

    def close_guide(self) -> bool:
        if not self.guide_open:
            return False
        self.guide_open = False
        self._digit_buffer = None
        return True

    def _tune(self, key: str) -> None:
        if key == "shuffle":
            self.controller.enable_shuffle()
            self.notify("Shuffle mode ON")
        else:
            self.controller.switch_to(key)
            self.notify("Tuned to " + channel_info(key)["name"])

    def _toggle_shuffle(self) -> None:
        if self.controller.in_shuffle:
            self.controller.disable_shuffle()
            self.notify("Shuffle mode OFF")
        else:
            self.controller.enable_shuffle()
            self.notify("Shuffle mode ON")

    def _step_channel(self, step: int) -> None:
        keys = SCRIPTED_KEYS + UTILITY_KEYS
        current = self.controller.channel_key
        idx = keys.index(current) if current in keys else 0
        self._tune(keys[(idx + step) % len(keys)])

    def _resolve_number(self, number: str) -> None:
        key = normalize_channel(number)
        if key is None or key == "shuffle":
            return
        if self.guide_open:
            for idx, item in enumerate(self.guide_items()):
                if item["key"] == key:
                    self.guide_selected = idx
                    break
        else:
            self._tune(key)

    def _digit_press(self, digit: str) -> None:
        if self._digit_buffer == "1" and digit in "01234567":
            number = "1" + digit
            self._digit_buffer = None
            self._resolve_number(number)
            return
        if self._digit_buffer == "9" and digit in "89":
            number = "9" + digit  # CH 98 Daily Tasks / CH 99 Customer Info
            self._digit_buffer = None
            self._resolve_number(number)
            return
        if digit == "0":
            # CH 00 is reserved for VulnWatch.  It never selects shuffle.
            if self._digit_buffer is not None:
                previous = self._digit_buffer
                self._digit_buffer = None
                self._resolve_number(previous)
                return
            if self.vulnwatch and not self.guide_open:
                self._return_to_vulnwatch()
            return
        if digit in "19":
            # 1 may become 10-17; 9 may become 98/99.  Wait briefly, then
            # resolve to CH 01 / CH 09 if no second digit arrives.
            if self._digit_buffer is not None:
                self._resolve_number(self._digit_buffer)
            self._digit_buffer = digit
            self._digit_deadline = time.monotonic() + DIGIT_TIMEOUT
            return
        if self._digit_buffer is not None:
            previous = self._digit_buffer
            self._digit_buffer = None
            self._resolve_number(previous)
        self._resolve_number(digit)

    def resolve_pending_digit(self, force: bool = False) -> Optional[str]:
        """Resolve a pending single digit (for example 1 -> CH 01)."""
        if self._digit_buffer is None:
            return None
        if not force and time.monotonic() < self._digit_deadline:
            return None
        number = self._digit_buffer
        self._digit_buffer = None
        self._resolve_number(number)
        return number

    def _return_to_vulnwatch(self) -> None:
        self.return_to_vulnwatch = True
        self.guide_open = False
        self.running = False

    def _handle_live_key(self, key: int) -> None:
        if ord("0") <= key <= ord("9"):
            self._digit_press(chr(key))
            return
        # CH 98 uses arrows/Enter/Space/R for its task list; other channels
        # decline and fall through to the global bindings below.
        channel = self.controller.pending or self.controller.current
        if channel is not None and channel.handle_key(key):
            return
        if key in (curses.KEY_UP, ord("k"), ord("K")):
            self._step_channel(-1)
            return
        if key in (curses.KEY_DOWN, ord("j"), ord("J")):
            self._step_channel(1)
            return
        if key in (curses.KEY_LEFT, curses.KEY_RIGHT):
            self.open_guide()
            return
        if key == ord(" "):
            self.paused = not self.paused
            self.notify("Paused" if self.paused else "Resumed")
            return
        if key in (ord("+"), ord("=")):
            self.speed = min(SPEED_MAX, round(self.speed + SPEED_STEP, 2))
            self.notify("Speed " + _format_speed(self.speed))
            return
        if key in (ord("-"), ord("_")):
            self.speed = max(SPEED_MIN, round(self.speed - SPEED_STEP, 2))
            self.notify("Speed " + _format_speed(self.speed))
            return
        if key in (ord("b"), ord("B")):
            count = self.controller.add_bugs(4)
            self.notify(f"+{count} bugs!")
            return
        if key in (ord("m"), ord("M")):
            count = self.controller.add_mice(5)
            self.notify(f"+{count} mice!")
            return
        if key in (ord("f"), ord("F")):
            count = self.controller.add_fish(4)
            self.notify(f"+{count} fish!")
            return
        if key in (ord("l"), ord("L")):
            active = self.controller.toggle_laser()
            self.notify("Laser ON" if active else "Laser OFF")
            return
        if key in (ord("c"), ord("C")):
            color = self.controller.cycle_laser_color()
            self.notify("Laser colour: " + color.upper())
            return
        if key in (ord("h"), ord("H")):
            if self.cat_mode:
                return
            self.ui_visible = not self.ui_visible
            self.controller.set_ui_visible(self.ui_visible)
            if self.ui_visible:
                self.notify("Interface shown")
            return
        if key in (ord("s"), ord("S")):
            self._toggle_shuffle()
            return
        if key in (ord("e"), ord("E")):
            kind = self.controller.trigger_easter_egg()
            label = {"nyan": "Nyan Cat", "ufo": "UFO abduction", "duck": "Rubber duck"}.get(kind, kind)
            self.notify("Easter egg: " + label + "!", seconds=2.2)
            return

    def _handle_guide_key(self, key: int) -> None:
        items = self.guide_items()
        if ord("0") <= key <= ord("9"):
            self._digit_press(chr(key))
            return
        if key in (curses.KEY_UP, ord("k"), ord("K")):
            self.guide_selected = max(0, self.guide_selected - 1)
            return
        if key in (curses.KEY_DOWN, ord("j"), ord("J")):
            self.guide_selected = min(len(items) - 1, self.guide_selected + 1)
            return
        if key == curses.KEY_PPAGE:
            self.guide_selected = max(0, self.guide_selected - 8)
            return
        if key == curses.KEY_NPAGE:
            self.guide_selected = min(len(items) - 1, self.guide_selected + 8)
            return
        if key == curses.KEY_HOME:
            self.guide_selected = 0
            return
        if key == curses.KEY_END:
            self.guide_selected = len(items) - 1
            return
        if key in (10, 13, curses.KEY_ENTER):
            item = items[self.guide_selected]
            if item["key"] == "vulnwatch":
                self._return_to_vulnwatch()
                return
            self.guide_open = False
            self._tune(item["key"])
            return
        if key == ord(" "):
            self.paused = not self.paused
            self.notify("Paused" if self.paused else "Resumed")
            return
        if key in (ord("s"), ord("S")):
            self.guide_open = False
            self._toggle_shuffle()
            return
        if key in (ord("h"), ord("H")):
            if self.cat_mode:
                return
            self.ui_visible = not self.ui_visible
            self.controller.set_ui_visible(self.ui_visible)
            if self.ui_visible:
                self.notify("Interface shown")
            return

    def handle_key(self, key: int) -> None:
        if key in (ord("q"), ord("Q"), 3):
            self.running = False
            return
        if key in (-1, curses.KEY_RESIZE):
            return
        if not (ord("0") <= key <= ord("9")):
            self._digit_buffer = None
        if key == 27:
            if self.guide_open:
                self.close_guide()
            else:
                self.running = False
            return
        if self.guide_open:
            self._handle_guide_key(key)
            return
        self._handle_live_key(key)

    def handle_resize(self) -> bool:
        try:
            h, w = self.stdscr.getmaxyx()
        except curses.error:
            return False
        w, h = max(1, int(w)), max(1, int(h))
        if (w, h) != (self.renderer.w, self.renderer.h):
            self.renderer.resize(w, h)
            self.controller.resize(w, h)
            return True
        return False

    # -- rendering -----------------------------------------------------------

    def render(self, frame: Frame) -> None:
        if self.guide_open and self.ui_visible and not self.cat_mode:
            draw_guide(
                frame, self.guide_selected, self.controller.channel_key, time.monotonic(),
                ascii_only=getattr(self.renderer, "ascii_only", False),
                vulnwatch=self.vulnwatch, vulnwatch_status=self.vulnwatch_status,
            )
            return
        self.controller.render(frame)
        if self.ui_visible and not self.cat_mode:
            draw_hud(frame, self.controller, self.paused, self.speed, self._remaining())
            if self.toast_text and self.toast_timer > 0 and not (self.controller.joke_text and self.controller.joke_timer > 0):
                draw_toast(frame, self.toast_text)

    # -- main loop -----------------------------------------------------------

    def run(self) -> None:
        self.stdscr.timeout(0)
        self.stdscr.keypad(True)
        try:
            curses.curs_set(0)
        except curses.error:
            pass
        period = 1.0 / self.fps
        last = time.monotonic()
        next_tick = last
        while self.running:
            now = time.monotonic()
            real_dt = max(0.0, min(0.25, now - last))
            last = now

            # Drain all pending keys without blocking the animation.
            while True:
                key = self.stdscr.getch()
                if key == -1:
                    break
                if key == curses.KEY_RESIZE:
                    self.handle_resize()
                    continue
                self.handle_key(key)
                if not self.running:
                    break

            if self._digit_buffer is not None and time.monotonic() >= self._digit_deadline:
                self.resolve_pending_digit(force=True)
            if self.handle_resize():
                pass
            if not self.running:
                break

            self.session_elapsed += real_dt
            if self.duration_sec is not None and self.session_elapsed >= self.duration_sec:
                self.session_elapsed = self.duration_sec
                frame = self.renderer.frame
                frame.clear()
                self.render(frame)
                self.renderer.present(frame)
                break

            if not self.paused:
                self.controller.update(real_dt * self.speed)

            if self.toast_timer > 0:
                self.toast_timer = max(0.0, self.toast_timer - real_dt)
                if self.toast_timer <= 0:
                    self.toast_text = None
            if self.controller.joke_timer > 0:
                # Keep the banner readable at high animation speeds.
                pass

            frame = self.renderer.frame
            frame.clear()
            self.render(frame)
            self.renderer.present(frame)

            now2 = time.monotonic()
            next_tick += period
            wait = next_tick - now2
            if wait > 0:
                time.sleep(min(wait, period))
            else:
                next_tick = now2


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------


def _fps_type(value: str) -> int:
    try:
        fps = int(value)
    except (TypeError, ValueError):
        raise argparse.ArgumentTypeError("FPS must be a whole number between 1 and 60.")
    if fps < 1 or fps > 60:
        raise argparse.ArgumentTypeError("FPS must be between 1 and 60.")
    return fps


def _duration_type(value: str) -> float:
    try:
        minutes = float(value)
    except (TypeError, ValueError):
        raise argparse.ArgumentTypeError("Duration must be a number of minutes (0 means continuous).")
    if not math.isfinite(minutes) or minutes < 0:
        raise argparse.ArgumentTypeError("Duration must be zero or more minutes.")
    return minutes


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="CatFlix",
        description="CatFlix: terminal entertainment for cats. Bright moving objects, seventeen entertainment scenes, CH 98 Daily Tasks, CH 99 Customer Information, plus shuffle.",
        epilog="Examples: CatFlix | CatFlix --channel mice | CatFlix --channel 10 | CatFlix --channel rainforest | CatFlix --cat-mode --duration 30 | CatFlix --cat-mode --duration 0",
    )
    parser.add_argument("-c", "--channel", metavar="NAME", help="Start channel: mice, fish, birds, bugs, space, fireplace, laser, winter, city, rainforest, deepsea, farm, maze, haunted, dinosaur, duckpond, arcade, tasks, info, or shuffle (or 1-17, 98, 99). S selects shuffle; CH 00 is reserved for VulnWatch.")
    parser.add_argument("--cat-mode", action="store_true", help="Unattended mode: no menus or text, automatic scene rotation, 15 minutes by default.")
    parser.add_argument("--duration", type=_duration_type, default=None, metavar="MINUTES", help="Session length in minutes. 0 means continuous (cat mode default: 15).")
    parser.add_argument("--fps", type=_fps_type, default=30, metavar="N", help="Target frames per second, 1-60 (default: 30).")
    parser.add_argument("--ascii", action="store_true", help="ASCII-only graphics for basic Linux consoles.")
    parser.add_argument("--laser-color", choices=LASER_COLORS, default="blue", help="Laser dot colour (default: blue).")
    parser.add_argument("--no-logo", action="store_true", help="Skip the animated startup logo.")
    parser.add_argument("--no-jokes", action="store_true", help="Do not show the 'Previously on CatFlix...' banner.")
    parser.add_argument("--seed", type=int, default=None, help="Random seed for repeatable scenes.")
    parser.add_argument("--vulnwatch", action="store_true", help="Integration mode: show the reserved CH 00 VulnWatch gateway row in the guide. Does not connect to R510.")
    parser.add_argument("--vulnwatch-status", default="", metavar="TEXT", help="Status text shown on the CH 00 guide row when --vulnwatch is set.")
    parser.add_argument("--list-channels", action="store_true", help="List channels and exit.")
    parser.add_argument("--version", action="version", version=f"CatFlix {VERSION}")
    return parser


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = build_parser()
    args = parser.parse_args(argv)
    key: Optional[str] = None
    if args.channel is not None:
        key = normalize_channel(args.channel)
        if key is None:
            if str(args.channel).strip() == "0":
                parser.error("CH 00 is reserved for the remote VulnWatch dashboard. Use S or --channel shuffle for shuffle.")
            parser.error("unknown channel %r. Choose from: %s." % (args.channel, ", ".join(ALL_KEYS)))
    args.channel_key = key
    return args


def list_channels_text() -> str:
    lines = ["CatFlix channels:", "", "   #  NAME                 KEY        TAGLINE"]
    for item in CHANNELS + UTILITY_CHANNELS:
        lines.append(f"  {int(item['number']):02d}  {item['name']:<20} {item['key']:<10} {item['tagline']}")
    lines.append(f"   S  {SHUFFLE_INFO['name']:<20} {'shuffle':<10} {SHUFFLE_INFO['tagline']}")
    lines.append("")
    lines.append("  CH 00 is reserved for the remote VulnWatch dashboard (not part of shuffle or standalone).")
    lines.append("  Shuffle is a mode, not a numbered channel: automatic shuffle rotates CH 01-CH 17 only.")
    lines.append("  CH 98 reads tasks.json from the private catflix-tasks repo (~/.local/share/catflix-tasks).")
    return "\n".join(lines)


def resolve_session(args: argparse.Namespace) -> Tuple[str, Optional[str], Optional[float]]:
    """Return (start_mode, start_channel, duration_seconds) for the app."""
    key = getattr(args, "channel_key", None)
    if args.cat_mode:
        minutes = DEFAULT_CAT_MODE_MINUTES if args.duration is None else float(args.duration)
        duration = None if minutes == 0 else minutes * 60.0
        start_channel = key if key in SCRIPTED_KEYS else None
        return "shuffle", start_channel, duration
    minutes = 0.0 if args.duration is None else float(args.duration)
    duration = None if minutes == 0 else minutes * 60.0
    if key == "shuffle":
        return "shuffle", None, duration
    return "single", key, duration


def _run_curses(stdscr: Any, args: argparse.Namespace, key: Optional[str]) -> None:
    renderer = CursesRenderer(stdscr, ascii_only=bool(args.ascii))
    if args.cat_mode:
        start_mode, start_channel, duration = resolve_session(args)
        app = CatFlixApp(
            renderer, stdscr, cat_mode=True, mode=start_mode, start_channel=start_channel,
            duration_seconds=duration, fps=args.fps, jokes=False,
            laser_color=args.laser_color, seed=args.seed,
        )
        app.run()
        setattr(args, "return_to_vulnwatch", False)
        return

    if not args.no_logo:
        show_startup(stdscr, renderer, fps=args.fps, duration=2.6)

    selected_key = key
    if selected_key is None:
        selected_key = channel_select_screen(stdscr, renderer, fps=max(12, min(30, args.fps)))
        if selected_key is None:
            return

    if selected_key == "shuffle":
        start_mode, start_channel = "shuffle", None
    else:
        start_mode, start_channel = "single", selected_key
    minutes = 0.0 if args.duration is None else float(args.duration)
    duration = None if minutes == 0 else minutes * 60.0
    app = CatFlixApp(
        renderer, stdscr, cat_mode=False, mode=start_mode, start_channel=start_channel,
        duration_seconds=duration, fps=args.fps, jokes=not args.no_jokes,
        laser_color=args.laser_color, seed=args.seed,
        vulnwatch=bool(getattr(args, "vulnwatch", False)),
        vulnwatch_status=str(getattr(args, "vulnwatch_status", "") or ""),
    )
    app.run()
    setattr(args, "return_to_vulnwatch", bool(app.return_to_vulnwatch))


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    if args.list_channels:
        print(list_channels_text())
        return 0
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print("CatFlix needs an interactive terminal. Run it directly in a terminal window.", file=sys.stderr)
        return 2
    try:
        locale.setlocale(locale.LC_ALL, "")
    except locale.Error:
        pass
    os.environ.setdefault("ESCDELAY", "25")
    try:
        curses.wrapper(_run_curses, args, args.channel_key)
    except KeyboardInterrupt:
        pass
    except curses.error as exc:
        print(f"Curses could not start: {exc}. Check that TERM is set (for example TERM=xterm-256color).", file=sys.stderr)
        return 1
    if getattr(args, "return_to_vulnwatch", False):
        print("Returning to VulnWatch (CH 00).")
    elif not args.cat_mode:
        print("CatFlix signed off. Meow.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

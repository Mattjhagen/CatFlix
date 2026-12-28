"""Shared deterministic ambient scene engine for MattFlix.

Scene motion is a pure function of elapsed time and a fixed per-channel seed,
so tests and recordings are deterministic.  No sockets, files or external
state are used.  All scenes draw inside the full viewport using ASCII glyphs
and the existing MattFlix colour styles.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Tuple

from engine import (
    BaseChannel,
    Frame,
    NAVY,
    NAVY_CYAN,
    NAVY_DIM,
    NAVY_GOLD,
    NAVY_RED,
    SELECT_BAR,
    BLUE,
    BROWN,
    CYAN,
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

AMBIENT_KEYS: Tuple[str, ...] = (
    "fireplace", "fireplace247", "rainy_night", "old_library",
    "midnight_express", "mountain_retreat", "late_night_cafe", "lighthouse",
    "zen_garden", "northern_lights", "orbital_observatory", "back_to_2002",
    "quiet_sanctuary", "ocean_sunset",
)


def _hash(seed: str, i: int) -> float:
    """Stable pseudo-random fraction in [0, 1) from a key and index."""
    value = 2166136261
    for ch in f"{seed}:{i}":
        value = ((value ^ ord(ch)) * 16777619) & 0xFFFFFFFF
    return ((value >> 8) & 0xFFFFFF) / float(0x1000000)


def _clip(frame: Frame, x: int, y: int, ch: str, style: int) -> None:
    if 0 <= x < frame.w and 0 <= y < frame.h:
        frame.put(x, y, ch, style)


def flicker(t: float, seed: str = "lamp", speed: float = 1.7) -> float:
    """Smooth bounded light flicker in [0, 1] -- never a rapid strobe."""
    a = 0.5 + 0.5 * math.sin(t * speed + _hash(seed, 1) * 6.28)
    b = 0.5 + 0.5 * math.sin(t * speed * 0.37 + _hash(seed, 2) * 6.28)
    c = 0.5 + 0.5 * math.sin(t * speed * 1.13 + _hash(seed, 3) * 6.28)
    return max(0.0, min(1.0, 0.55 * a + 0.25 * b + 0.20 * c))


def draw_stars(frame: Frame, x: int, y: int, w: int, h: int, t: float,
               seed: str = "stars", count: int = 28, ascii_only: bool = False) -> None:
    if w <= 1 or h <= 1:
        return
    span = max(1, int(h * 0.62))
    for i in range(count):
        sx = x + int(_hash(seed, i * 3) * w)
        sy = y + int(_hash(seed, i * 3 + 1) * span)
        phase = _hash(seed, i * 3 + 2) * 6.28
        tw = 0.5 + 0.5 * math.sin(t * (0.35 + 0.3 * _hash(seed, i + 40)) + phase)
        ch = "*" if tw > 0.78 else ("+" if tw > 0.45 else ".")
        style = WHITE if tw > 0.78 else (SKY if tw > 0.45 else DIM)
        _clip(frame, sx, sy, ch, style)


def draw_clouds(frame: Frame, x: int, y: int, w: int, h: int, t: float,
                seed: str = "cloud", count: int = 4, style: int = NAVY_DIM,
                speed: float = 1.2) -> None:
    if w < 8 or h < 4:
        return
    for i in range(count):
        cw = 8 + int(_hash(seed, i) * 8)
        span = w + cw * 2
        cx = x + int((_hash(seed, i + 10) * span + t * speed * (0.6 + 0.4 * _hash(seed, i + 20))) % span) - cw
        cy = y + 1 + int(_hash(seed, i + 30) * max(1, h * 0.28))
        top = " " + "." + "-" * max(1, cw - 4) + "."
        bot = "(" + "_" * max(2, cw - 2) + ")"
        frame.text(cx, cy, top, style, max_width=cw + 2)
        frame.text(cx, cy + 1, bot, style, max_width=cw + 2)


def draw_rain(frame: Frame, x: int, y: int, w: int, h: int, t: float,
              seed: str = "rain", count: int = 36, style: int = SKY) -> None:
    if w <= 2 or h <= 2:
        return
    for i in range(count):
        speed = 12.0 + 9.0 * _hash(seed, i + 1)
        rx = x + int((_hash(seed, i) * w + t * 1.5) % w)
        ry = y + int((_hash(seed, i + 2) * h + t * speed) % max(1, h - 1))
        ch = "/" if i % 3 else "|"
        if ry + 1 < y + h:
            _clip(frame, rx, ry + 1, ".", DIM)
        _clip(frame, rx, ry, ch, style if i % 4 else WHITE)


def draw_snow(frame: Frame, x: int, y: int, w: int, h: int, t: float,
              seed: str = "snow", count: int = 30) -> None:
    if w <= 2 or h <= 2:
        return
    for i in range(count):
        speed = 2.2 + 2.0 * _hash(seed, i + 1)
        sx = x + int((_hash(seed, i) * w + math.sin(t * 0.45 + i) * 2 + t * 0.35) % w)
        sy = y + int((_hash(seed, i + 2) * h + t * speed) % max(1, h - 1))
        _clip(frame, sx, sy, "*" if i % 4 == 0 else ".", WHITE if i % 3 else SKY)


def draw_fireflies(frame: Frame, x: int, y: int, w: int, h: int, t: float,
                   seed: str = "fly", count: int = 10) -> None:
    for i in range(count):
        fx = x + int((_hash(seed, i) * w + math.sin(t * 0.5 + i * 1.7) * 4) % max(1, w))
        fy = y + int(h * 0.45 + _hash(seed, i + 9) * h * 0.45 + math.sin(t * 0.7 + i) * 2)
        glow = 0.5 + 0.5 * math.sin(t * 0.9 + i * 2.1)
        _clip(frame, fx, fy, "*" if glow > 0.55 else ".", YELLOW if glow > 0.7 else NAVY_GOLD)


def draw_leaves(frame: Frame, x: int, y: int, w: int, h: int, t: float,
                seed: str = "leaf", count: int = 8, style: int = ORANGE) -> None:
    for i in range(count):
        lx = x + int((_hash(seed, i) * w + t * (1.2 + 0.7 * _hash(seed, i + 1)) + math.sin(t * 0.6 + i) * 3) % max(1, w))
        ly = y + int((_hash(seed, i + 2) * h + t * (2.0 + _hash(seed, i + 3))) % max(1, h - 1))
        _clip(frame, lx, ly, "*" if i % 2 else "~", style if i % 3 else NAVY_GOLD)


def draw_hills(frame: Frame, x: int, base: int, w: int, t: float,
               seed: str = "hill", amp: int = 4, style: int = NAVY_DIM,
               speed: float = 0.03) -> None:
    for col in range(w):
        wave = int(round(amp * math.sin((col + int(t * 0.5)) * 0.08 + _hash(seed, 1) * 6.28)))
        wave += int(round(amp * 0.4 * math.sin(col * 0.21 + _hash(seed, 2) * 6.28)))
        yy = base - wave
        _clip(frame, x + col, yy, "^" if col % 11 == 0 else "~", style)
        _clip(frame, x + col, yy + 1, ".", NAVY_DIM)


def draw_water(frame: Frame, x: int, y: int, w: int, h: int, t: float,
               seed: str = "water", base_style: int = NAVY_CYAN,
               ripple_count: int = 6, reflection_x: int = -1) -> None:
    if w <= 2 or h <= 2:
        return
    for row in range(h):
        yy = y + row
        for col in range(0, w):
            phase = col * 0.19 + row * 0.8 + t * (0.9 + row * 0.12) + _hash(seed, row)
            if math.sin(phase) > 0.72:
                ch = "~" if (col + int(t * 2)) % 3 else "-"
                _clip(frame, x + col, yy, ch, base_style if row < h // 2 else NAVY_DIM)
    cx0 = (reflection_x if reflection_x >= 0 else x + w // 2)
    for i in range(ripple_count):
        age = (t * 0.22 + _hash(seed, i + 5)) % 1.0
        rw = max(2, int(age * w * 0.22) + 2)
        rx = cx0 - rw // 2 + int(math.sin(t * 0.3 + i) * 3)
        ry = y + h // 3 + (i % max(1, h // 2))
        for dx in (-1, 1):
            _clip(frame, rx + (rw // 2) * dx, ry, "(", base_style if age < 0.6 else NAVY_DIM)


def draw_pines(frame: Frame, x: int, base: int, w: int, seed: str = "pine",
               style: int = GREEN, density: int = 7, snow: bool = False) -> None:
    for col in range(0, w, max(3, density)):
        if _hash(seed, col) < 0.25:
            continue
        h = 3 + int(_hash(seed, col + 1) * 4)
        tx = x + col
        for row in range(h):
            half = row // 2
            _clip(frame, tx - half, base - h + row, "/" if half == 0 else "/", style)
            _clip(frame, tx + half + 1, base - h + row, "\\", style)
        _clip(frame, tx, base - 1, "|", BROWN)
        if snow:
            _clip(frame, tx, base - h, "*", WHITE)


def draw_ground(frame: Frame, x: int, y: int, w: int, style: int = NAVY_DIM) -> None:
    if 0 <= y < frame.h:
        frame.text(x, y, "_" * w, style, max_width=w)


def draw_window(frame: Frame, x: int, y: int, w: int, h: int, t: float,
                seed: str = "win", rain: bool = True, snow: bool = False,
                ascii_only: bool = False, night: bool = True) -> None:
    if w < 6 or h < 3:
        return
    frame.text(x, y, "." + "-" * (w - 2) + ".", BROWN, max_width=w)
    for row in range(1, h - 1):
        frame.text(x, y + row, "|" + " " * (w - 2) + "|", BROWN, max_width=w)
    frame.text(x, y + h - 1, "'" + "-" * (w - 2) + "'", BROWN, max_width=w)
    frame.put(x + w // 2, y, "+", BROWN)
    for row in range(1, h - 1):
        frame.put(x + w // 2, y + row, "|", BROWN)
    ix, iy, iw, ih = x + 1, y + 1, w - 2, h - 2
    for row in range(iy, iy + ih):
        for col in range(ix, ix + iw):
            if col == ix + iw // 2:
                continue
            glow = math.sin(col * 0.5 + t * 0.3 + row) > 0.68
            _clip(frame, col, row, "." if glow else " ", NAVY_DIM if glow else NAVY)
    if night:
        draw_stars(frame, ix, iy, iw, ih, t, seed, count=max(2, (iw * ih) // 40), ascii_only=ascii_only)
    if rain:
        for i in range(max(4, iw // 2)):
            rx = ix + int((_hash(seed, i) * iw + t * 2) % max(1, iw))
            ry = iy + int((_hash(seed, i + 9) * ih + t * (5 + i % 3)) % max(1, ih))
            if rx != ix + iw // 2:
                _clip(frame, rx, ry, "/" if i % 2 else ".", SKY)
    if snow:
        for i in range(max(4, iw // 2)):
            sx = ix + int((_hash(seed, i + 4) * iw + math.sin(t * 0.5 + i)) % max(1, iw))
            sy = iy + int((_hash(seed, i + 7) * ih + t * 1.3) % max(1, ih))
            if sx != ix + iw // 2:
                _clip(frame, sx, sy, "*" if i % 3 == 0 else ".", WHITE)


def draw_lamp(frame: Frame, x: int, y: int, t: float, seed: str = "lamp",
              style: int = NAVY_GOLD, radius: int = 4) -> None:
    f = flicker(t, seed)
    _clip(frame, x, y, "|", NAVY_DIM)
    _clip(frame, x - 1, y + 1, "(", BROWN)
    _clip(frame, x, y + 1, "*" if f > 0.45 else "o", style if f > 0.3 else NAVY_DIM)
    _clip(frame, x + 1, y + 1, ")", BROWN)
    _clip(frame, x - 1, y + 2, "\\", BROWN)
    _clip(frame, x, y + 2, "_", BROWN)
    _clip(frame, x + 1, y + 2, "/", BROWN)
    # Soft warm halo dots on a slow flicker.
    for k in range(1, max(2, radius)):
        if f > 0.25 + k * 0.08:
            for dx, dy in ((0, -k), (-k, 0), (k, 0)):
                _clip(frame, x + dx, y + 1 + dy, ".", DIM if k > 2 else style)


def draw_bookshelf(frame: Frame, x: int, y: int, w: int, h: int, seed: str = "books") -> None:
    if w < 4 or h < 2:
        return
    for row in range(h):
        yy = y + row
        if row % 2 == 0:
            frame.text(x, yy, "|" + "=" + "=" * max(1, w - 3) + "|", BROWN, max_width=w)
        else:
            line = []
            for col in range(1, w - 1):
                k = _hash(seed, row * 31 + col)
                if k < 0.68:
                    line.append("|" if col % 2 else "I")
                else:
                    line.append(" ")
            frame.text(x, yy, "|" + "".join(line) + "|", BROWN if row % 4 else NAVY_DIM, max_width=w)


def draw_tower(frame: Frame, cx: int, base: int, t: float, style: int = WHITE,
               height: int = 11) -> None:
    for row in range(height):
        yy = base - height + row
        half = 2 if row > 3 else 1
        txt = ("/" if row == 0 else "|") + " " * (half * 2 - 1) + ("\\" if row == 0 else "|")
        frame.text(cx - half, yy, txt, style, max_width=half * 2 + 1)
    frame.text(cx - 1, base - height - 1, " /\\ ", NAVY_RED, max_width=4)
    # Rotating soft beam from the lantern room.
    beam = int((math.sin(t * 0.32) * 0.5 + 0.5) * 28) - 14
    by = base - height + 4
    for step in range(1, 15):
        bx = cx + (beam * step) // 14
        _clip(frame, bx, by + (step // 7), "." if step < 10 else " ", YELLOW if abs(beam) < 12 else NAVY_DIM)


def draw_aurora(frame: Frame, x: int, y: int, w: int, h: int, t: float,
                seed: str = "aurora") -> None:
    if w < 4 or h < 4:
        return
    for band in range(max(4, min(14, h // 2))):
        yy = y + band
        for col in range(w):
            wx = col * 0.09
            wave = math.sin(wx * 2.1 + t * 0.22 + band * 0.55) + 0.5 * math.sin(wx * 4.7 - t * 0.17 + band)
            if wave > 0.55:
                ch = "|" if (wave > 1.15) else ("~" if band % 2 else ":")
                style = (GREEN if band < 4 else CYAN) if (col + band) % 7 else MAGENTA
                _clip(frame, x + col, yy + int(1.5 * math.sin(col * 0.11 + t * 0.2)), ch, style)


def draw_planet(frame: Frame, cx: int, cy: int, t: float, radius: int = 5) -> None:
    for dy in range(-radius, radius + 1):
        span = int(math.sqrt(max(0, radius * radius - dy * dy)))
        if span <= 0:
            continue
        for dx in range(-span, span + 1):
            if dx in (-span, span) or dy in (-radius, radius):
                _clip(frame, cx + dx, cy + dy, "o" if dx < 0 else "*", CYAN if dy < 0 else BLUE)
            else:
                _clip(frame, cx + dx, cy + dy, "." if (dx + dy) % 3 else ":", NAVY_DIM)
    for dx in range(-radius - 4, radius + 5):
        yy = cy + int(math.sin(dx * 0.32 + t * 0.12) * 2) + radius // 2
        if abs(dx) > radius - 2:
            _clip(frame, cx + dx, yy, "-" if dx % 2 else "=", NAVY_GOLD)


def draw_steam(frame: Frame, x: int, y: int, t: float, seed: str = "steam") -> None:
    for i in range(3):
        age = (t * 0.25 + i * 0.33) % 1.0
        sx = x + int(math.sin(t * 0.7 + i * 2.1) * 1.5)
        sy = y - int(age * 5)
        _clip(frame, sx, sy, "~" if i % 2 else "|", DIM)


def draw_fish_pool(frame: Frame, x: int, y: int, w: int, h: int, t: float) -> None:
    draw_water(frame, x, y, w, h, t, "koi", NAVY_CYAN, ripple_count=3)
    for i in range(2):
        fx = x + int((t * (1.5 + i * 0.4) + i * w / 2) % max(1, w))
        fy = y + 1 + i * max(1, h // 3) % max(1, h)
        _clip(frame, fx, fy, ">" if i == 0 else "<", ORANGE if i == 0 else WHITE)


# ---------------------------------------------------------------------------
# Scene compositions
# ---------------------------------------------------------------------------

def draw_rainy_night(frame: Frame, t: float, seed: str, ascii_only: bool = False) -> None:
    w, h = frame.w, frame.h
    frame.fill(0, 0, w, h, " ", NAVY)
    draw_stars(frame, 0, 0, w, h, t, seed + "s", count=10, ascii_only=ascii_only)
    draw_clouds(frame, 0, 0, w, h, t, seed + "c", count=4, style=NAVY_DIM, speed=1.0)
    draw_rain(frame, 0, 0, w, h, t, seed + "r", count=max(24, w // 2))
    # Rooftops and a warm window in the distance (parallax skyline).
    base = max(8, h - 8)
    bx = 0
    i = 0
    while bx < w:
        bw = 7 + int(_hash(seed + "b", i) * 7)
        bh = 3 + int(_hash(seed + "b", i + 20) * 5)
        for row in range(bh):
            frame.text(bx, base - bh + row, "|" + " " * (bw - 2) + "|", NAVY_DIM, max_width=bw)
        frame.text(bx, base - bh, "/" + "-" * (bw - 2) + "\\", DIM, max_width=bw)
        for k in range(1, bw - 2, 3):
            if _hash(seed + "w", i * 10 + k) > 0.35:
                _clip(frame, bx + k, base - bh + 1 + (k % max(1, bh - 1)), "*", NAVY_GOLD)
        bx += bw + 2
        i += 1
    # Wet street, puddles, reflections and a warm streetlamp.
    frame.text(0, base, "_" * w, NAVY_DIM, max_width=w)
    draw_water(frame, 0, base + 1, w, max(2, h - base - 1), t, seed + "p", NAVY_CYAN, ripple_count=5)
    lx = max(4, w // 5)
    ly = max(3, base - 8)
    frame.text(lx - 1, base - 1, "|", NAVY_DIM, max_width=1)
    frame.text(lx - 1, base - 8, ".-.", BROWN, max_width=3)
    draw_lamp(frame, lx, ly - 2, t, seed + "l", NAVY_GOLD, radius=5)
    for k in range(1, min(6, w - lx)):
        _clip(frame, lx + k, base + 1 + k % max(1, h - base - 2), ".", NAVY_GOLD if flicker(t, seed + "l") > 0.4 else DIM)


def draw_old_library(frame: Frame, t: float, seed: str, ascii_only: bool = False) -> None:
    w, h = frame.w, frame.h
    frame.fill(0, 0, w, h, " ", NAVY)
    floor = max(8, h - 5)
    # Tall shelves left and right with a central window.
    shelf_w = max(8, w // 4)
    draw_bookshelf(frame, 1, 1, shelf_w, max(4, floor - 2), seed + "shelfL")
    draw_bookshelf(frame, w - shelf_w - 1, 1, shelf_w, max(4, floor - 2), seed + "shelfR")
    wx = shelf_w + 4
    ww = max(8, w - shelf_w * 2 - 8)
    wh = max(5, floor - 5)
    draw_window(frame, wx, 1, ww, wh, t, seed + "win", rain=True, ascii_only=ascii_only, night=True)
    # Warm reading lamp, table and armchair.
    draw_lamp(frame, min(w - 6, wx + ww - 4), max(3, floor - 7), t, seed + "lamp", NAVY_GOLD, radius=4)
    tx = max(2, w // 2 - 6)
    frame.text(tx, floor - 2, "/----------\\", BROWN, max_width=12)
    frame.text(tx + 1, floor - 1, "|== open ==|", NAVY_GOLD, max_width=12)
    frame.text(tx + 3, floor, "|__|  |__|", BROWN, max_width=10)
    # Armchair silhouette.
    ax = max(2, w // 6)
    frame.text(ax, floor - 3, " .---. ", BROWN, max_width=7)
    frame.text(ax, floor - 2, "|     |", BROWN, max_width=7)
    frame.text(ax, floor - 1, "|_____|", BROWN, max_width=7)
    frame.put(ax + 1, floor, "|", NAVY_DIM)
    frame.put(ax + 5, floor, "|", NAVY_DIM)
    draw_ground(frame, 0, floor + 1, w)
    # Dust motes drifting slowly in the lamplight.
    for i in range(max(4, w // 14)):
        dx = int((_hash(seed + "dust", i) * w + math.sin(t * 0.18 + i) * 5) % max(1, w))
        dy = int(2 + (_hash(seed + "dust", i + 9) * max(1, floor - 3) + t * 0.3) % max(1, floor - 3))
        _clip(frame, dx, dy, "." if i % 3 else "+", NAVY_GOLD if i % 4 == 0 else DIM)


def draw_midnight_express(frame: Frame, t: float, seed: str, ascii_only: bool = False) -> None:
    w, h = frame.w, frame.h
    frame.fill(0, 0, w, h, " ", NAVY)
    # Carriage interior with large side window.
    wx, wy, ww, wh = 3, 2, max(14, w - 6), max(6, h - 8)
    draw_window(frame, wx, wy, ww, wh, t, seed + "win", rain=False, ascii_only=ascii_only, night=True)
    # Passing parallel lights / distant town silhouettes outside the window.
    for i in range(max(4, w // 6)):
        span = ww + 20
        px = wx + int((_hash(seed, i) * span + t * (6 + i % 3 * 2)) % span) - 10
        if wx < px < wx + ww - 1:
            _clip(frame, px, wy + 2 + (i % max(1, wh - 3)), "*" if i % 2 else "-", NAVY_GOLD if i % 3 else SKY)
    # Warm carriage lamps and seats.
    draw_lamp(frame, max(4, w // 5), wy + 1, t, seed + "l1", NAVY_GOLD, radius=3)
    draw_lamp(frame, min(w - 6, w * 4 // 5), wy + 1, t, seed + "l2", NAVY_GOLD, radius=3)
    ty = wy + wh + 1
    frame.text(1, ty, "=" * max(2, w - 2), BROWN, max_width=w - 2)
    for i in range(max(2, w // 14)):
        sx = 2 + i * 13
        if sx + 8 >= w:
            break
        frame.text(sx, ty + 1, ".------.", BROWN, max_width=8)
        frame.text(sx, ty + 2, "| seat |", NAVY_DIM, max_width=8)
    draw_rain(frame, wx + 1, wy + 1, ww - 2, wh - 2, t, seed + "r", count=14, style=NAVY_DIM)
    draw_ground(frame, 0, min(h - 1, ty + 3), w)


def draw_mountain_retreat(frame: Frame, t: float, seed: str, ascii_only: bool = False) -> None:
    w, h = frame.w, frame.h
    frame.fill(0, 0, w, h, " ", NAVY)
    cycle = 0.5 + 0.5 * math.sin(t * 0.015 + _hash(seed, 1) * 6.28)
    draw_stars(frame, 0, 0, w, max(2, h // 2), t, seed + "st", count=20, ascii_only=ascii_only)
    sun_y = max(1, int((1.0 - cycle) * max(1, h // 2 - 2)))
    _clip(frame, max(2, w - 9), sun_y, "*", NAVY_GOLD if cycle > 0.3 else NAVY_RED)
    draw_clouds(frame, 0, 0, w, max(2, h // 2), t, seed + "cl", count=4, style=NAVY_DIM)
    # Three parallax mountain ridges.
    base = max(8, h - 10)
    draw_hills(frame, 0, base - 4, w, t, seed + "m1", amp=5, style=DIM)
    draw_hills(frame, 0, base - 2, w, t, seed + "m2", amp=4, style=NAVY_DIM)
    draw_pines(frame, 0, base, w, seed + "pines", GREEN, density=7, snow=True)
    frame.text(1, base, "_" * max(2, w - 2), NAVY_DIM, max_width=w - 2)
    draw_water(frame, 1, base + 1, max(2, w - 2), max(2, h - base - 2), t, seed + "lake", NAVY_CYAN, ripple_count=5)
    # Distant cabin with a glowing window on the shore.
    cx = max(4, w // 6)
    cy = base - 3
    frame.text(cx, cy, " /\\ ", BROWN, max_width=4)
    frame.text(cx, cy + 1, "/--\\", BROWN, max_width=4)
    _clip(frame, cx + 2, cy + 1, "*" if flicker(t, seed + "cabin") > 0.35 else "o", NAVY_GOLD)
    frame.text(cx, cy + 2, "|__|", BROWN, max_width=4)


def draw_late_night_cafe(frame: Frame, t: float, seed: str, ascii_only: bool = False) -> None:
    w, h = frame.w, frame.h
    frame.fill(0, 0, w, h, " ", NAVY)
    floor = max(8, h - 5)
    # Big rainy window and counter.
    wx, wy, ww, wh = max(2, w // 3), 1, max(12, w * 2 // 3 - 4), max(6, floor - 4)
    draw_window(frame, wx, wy, ww, wh, t, seed + "win", rain=True, ascii_only=ascii_only, night=True)
    # Pendant lamps with warm slow flicker.
    for i in range(max(2, w // 18)):
        lx = max(3, min(w - 4, 4 + i * max(8, w // 4)))
        frame.put(lx, 0, "|", NAVY_DIM)
        draw_lamp(frame, lx, 1, t, seed + f"lamp{i}", NAVY_GOLD, radius=3)
    # Counter and chairs.
    frame.text(0, floor - 1, "/" + "-" * max(2, w - 2) + "\\", BROWN, max_width=w)
    for i in range(max(2, w // 12)):
        sx = 3 + i * 11
        if sx + 6 >= w:
            break
        frame.text(sx, floor, "|__|", BROWN, max_width=4)
    draw_ground(frame, 0, floor + 1, w)
    # Coffee cup with steam on the counter.
    cup_x = max(4, w // 4)
    frame.text(cup_x, floor - 2, "[=]", WHITE, max_width=3)
    draw_steam(frame, cup_x + 1, floor - 3, t, seed + "steam")
    draw_steam(frame, cup_x + 1, floor - 3, t + 1.3, seed + "steam2")


def draw_lighthouse(frame: Frame, t: float, seed: str, ascii_only: bool = False) -> None:
    w, h = frame.w, frame.h
    frame.fill(0, 0, w, h, " ", NAVY)
    draw_stars(frame, 0, 0, w, max(2, h // 2), t, seed + "st", count=22, ascii_only=ascii_only)
    draw_clouds(frame, 0, 0, w, max(2, h // 3), t, seed + "cl", count=3, style=NAVY_DIM, speed=0.8)
    horizon = max(8, h - 8)
    cx = max(6, w // 2)
    draw_hills(frame, 0, horizon - 1, cx - 5, t, seed + "rock", amp=2, style=NAVY_DIM)
    draw_tower(frame, cx, horizon, t, WHITE, height=max(7, min(13, h // 2)))
    draw_water(frame, 0, horizon, w, max(2, h - horizon), t, seed + "sea", NAVY_CYAN, ripple_count=7)
    # Gentle beam reflection on water.
    for k in range(4):
        _clip(frame, cx - 2 + k, horizon + 1 + (k % max(1, h - horizon - 1)), "~", NAVY_GOLD if flicker(t, seed + "beam") > 0.3 else DIM)
    # Stars reflected in the water.
    for i in range(6):
        rx = int((_hash(seed + "ref", i) * w + math.sin(t * 0.25 + i) * 3) % max(1, w))
        ry = horizon + 1 + (i % max(1, h - horizon - 1))
        _clip(frame, rx, ry, ".", SKY)


def draw_zen_garden(frame: Frame, t: float, seed: str, ascii_only: bool = False) -> None:
    w, h = frame.w, frame.h
    frame.fill(0, 0, w, h, " ", NAVY)
    floor = max(8, h - 7)
    # Bamboo and lantern on the left, raked sand across the floor.
    for i in range(max(3, w // 14)):
        bx = 3 + i * 4
        for row in range(0, floor - 2):
            if row % 3 == 2:
                frame.put(bx, row, "-", GREEN)
            else:
                sway = 1 if math.sin(t * 0.25 + i) > 0.45 else 0
                _clip(frame, bx + (sway if row < 3 else 0), row, "|", GREEN)
    draw_lamp(frame, max(4, w // 6), max(3, floor - 8), t, seed + "lantern", NAVY_GOLD, radius=4)
    for row in range(max(1, h - floor - 1)):
        yy = floor + row
        for x in range(1, w - 1):
            wave = math.sin(x * 0.45 + row * 1.4 + t * 0.08)
            if wave > 0.25:
                _clip(frame, x, yy, "~" if row % 2 else "-", NAVY_DIM)
    # Koi pond and stones.
    pond_w = max(12, w // 3)
    px = max(2, w - pond_w - 3)
    py = max(2, floor - 5)
    frame.text(px, py, "." + "-" * (pond_w - 2) + ".", NAVY_CYAN, max_width=pond_w)
    for row in range(1, 4):
        frame.text(px, py + row, "|" + " " * (pond_w - 2) + "|", NAVY_CYAN, max_width=pond_w)
    frame.text(px, py + 4, "'" + "-" * (pond_w - 2) + "'", NAVY_CYAN, max_width=pond_w)
    draw_fish_pool(frame, px + 1, py + 1, pond_w - 2, 2, t)
    # Rocks and drifting leaves.
    for i in range(3):
        _clip(frame, px - 3 - i * 2, floor + 1, "o", NAVY_DIM)
    draw_leaves(frame, 0, 0, w, max(4, floor), t, seed + "leaf", count=5, style=GREEN if True else ORANGE)
    draw_ground(frame, 0, h - 2, w)


def draw_northern_lights(frame: Frame, t: float, seed: str, ascii_only: bool = False) -> None:
    w, h = frame.w, frame.h
    frame.fill(0, 0, w, h, " ", NAVY)
    draw_stars(frame, 0, 0, w, max(4, h * 3 // 4), t, seed + "st", count=34, ascii_only=ascii_only)
    draw_aurora(frame, 0, 0, w, max(6, h // 2), t, seed + "aurora")
    horizon = max(8, h - 9)
    draw_hills(frame, 0, horizon, w, t, seed + "hill", amp=3, style=NAVY_DIM)
    draw_pines(frame, 0, horizon + 1, w, seed + "pine", GREEN, density=8, snow=True)
    frame.text(0, horizon + 1, "_" * w, NAVY_DIM, max_width=w)
    draw_water(frame, 0, horizon + 2, w, max(2, h - horizon - 2), t, seed + "ice", NAVY_CYAN, ripple_count=4)
    draw_snow(frame, 0, 0, w, horizon, t, seed + "snow", count=max(18, w // 3))


def draw_orbital_observatory(frame: Frame, t: float, seed: str, ascii_only: bool = False) -> None:
    w, h = frame.w, frame.h
    frame.fill(0, 0, w, h, " ", NAVY)
    draw_stars(frame, 0, 0, w, h, t, seed + "st", count=max(30, w // 3), ascii_only=ascii_only)
    # Distant planet and slow orbital arcs.
    pcy = max(4, h // 4)
    draw_planet(frame, max(8, w * 3 // 4), pcy, t, radius=max(3, min(6, h // 8)))
    for k in range(2):
        cy = int(h * 0.55 + k * 3)
        for col in range(w):
            yy = cy + int(math.sin(col * 0.12 + t * 0.08 + k) * 2)
            if col % 3 != 0:
                _clip(frame, col, yy, "." if col % 2 else "-", NAVY_DIM if k else SKY)
    # Observatory dome silhouette with slit and telescope.
    base = h - 1
    dome_x = max(3, w // 6)
    dome_w = max(12, min(24, w // 3))
    frame.text(dome_x, base - 1, "/" + "_" * (dome_w - 2) + "\\", CYAN, max_width=dome_w)
    for row in range(1, 5):
        frame.text(dome_x - 1, base - 1 - row, "|" + " " * (dome_w - 2) + "|", NAVY_DIM, max_width=dome_w)
    frame.text(dome_x + dome_w // 2 - 2, base - 6, " /|\\ ", WHITE, max_width=5)
    frame.text(dome_x + dome_w // 2 - 3, base - 7, "_/ | \\_", CYAN, max_width=7)
    # Slow satellite crossing.
    sx = int((t * 2.5 + _hash(seed, 1) * w) % (w + 12)) - 6
    sy = 2 + int(_hash(seed, 2) * max(1, h // 4))
    frame.text(max(0, sx), sy, "[=o=]", NAVY_GOLD, max_width=5)


def draw_back_to_2002(frame: Frame, t: float, seed: str, ascii_only: bool = False) -> None:
    w, h = frame.w, frame.h
    frame.fill(0, 0, w, h, " ", NAVY)
    floor = max(8, h - 5)
    # Bedroom desk with CRT monitor, tower, keyboard and a spinning CD.
    mx = max(3, w // 5)
    my = max(2, h // 5)
    mw = max(18, min(34, w // 2))
    mh = max(10, min(15, h - 8))
    frame.text(mx, my, "." + "-" * (mw - 2) + ".", BROWN, max_width=mw)
    for row in range(1, mh - 1):
        frame.text(mx, my + row, "|" + " " * (mw - 2) + "|", BROWN, max_width=mw)
    frame.text(mx, my + mh - 1, "'" + "-" * (mw - 2) + "'", BROWN, max_width=mw)
    # Glowing screen with simple desktop windows.
    sx, sy, sw, sh = mx + 2, my + 2, mw - 4, mh - 5
    frame.fill(sx, sy, sw, sh, " ", NAVY)
    frame.text(sx, sy, "+" + "-" * max(2, sw - 2) + "+", CYAN, max_width=sw)
    frame.text(sx + 1, sy + 1, "MATTFLIX 2002", WHITE, max_width=max(2, sw - 2))
    for i in range(3):
        _clip(frame, sx + 2 + i * 4, sy + 3, "*", NAVY_GOLD if i % 2 else CYAN)
        _clip(frame, sx + 2 + i * 4, sy + 4, ".", NAVY_DIM)
    # Blinking cursor and scan-line flicker (slow).
    cursor_on = int(t * 1.4) % 2 == 0
    _clip(frame, sx + sw - 3, sy + sh - 2, "_" if cursor_on else " ", WHITE)
    glow = flicker(t, seed + "crt", 1.1)
    for row in range(sy + 1, sy + sh):
        for col in range(sx + 2, sx + sw - 2, 5):
            if _hash(seed + "scan", row * 7 + col) > 0.82:
                _clip(frame, col, row, ".", SKY if glow > 0.5 else DIM)
    # PC tower and spinning CD.
    tx = mx + mw + 2
    if tx + 10 < w:
        frame.text(tx, my + 2, ".--------.", BROWN, max_width=10)
        frame.text(tx, my + 3, "| [====] |", NAVY_DIM, max_width=10)
        frame.text(tx, my + 4, "|  (o)   |", WHITE, max_width=10)
        frame.text(tx, my + 5, "|________|", BROWN, max_width=10)
        spin = int(t * 1.2) % 4
        frame.text(tx + 2, my + 6, "/-\\|"[spin] if spin < 4 else "o", NAVY_CYAN, max_width=1)
    # Keyboard and mouse on the desk.
    frame.text(mx + 2, my + mh + 1, "/" + "=" * max(4, mw - 6) + "\\", BROWN, max_width=mw - 2)
    frame.text(mx + mw, my + mh + 1, "(o)", WHITE, max_width=3)
    draw_ground(frame, 0, floor + 2, w)
    # Window with city lights on the right.
    if w > mx + mw + 18:
        draw_window(frame, w - 18, 2, 16, max(6, floor - 5), t, seed + "win", rain=False, ascii_only=ascii_only, night=True)
        for i in range(5):
            _clip(frame, w - 15 + i * 3, 6 + (i % 3), "*", NAVY_GOLD)
    # Floor lamp with slow glow.
    draw_lamp(frame, max(3, w // 10), max(3, floor - 9), t, seed + "lamp", NAVY_GOLD, radius=4)


def draw_quiet_sanctuary(frame: Frame, t: float, seed: str, ascii_only: bool = False) -> None:
    w, h = frame.w, frame.h
    frame.fill(0, 0, w, h, " ", NAVY)
    base = max(8, h - 6)
    # Stone arches and a stained-glass window with slow light beams.
    cx = w // 2
    for i in range(max(2, w // 18)):
        ax = 2 + i * max(10, w // 4)
        if ax + 8 > w:
            break
        for row in range(0, base - 1):
            _clip(frame, ax, row, "|", NAVY_DIM)
            _clip(frame, ax + 7, row, "|", NAVY_DIM)
        frame.text(ax, 0, ".------.", NAVY_DIM, max_width=8)
    wx, wy, ww, wh = max(4, cx - 7), 2, 14, max(6, base - 7)
    frame.text(wx, wy, " .--------. ", NAVY_GOLD, max_width=12)
    for row in range(1, wh - 1):
        chars = []
        for col in range(ww):
            k = (row * 3 + col * 5 + int(t * 0.1)) % 11
            chars.append("*" if k < 3 else ("+" if k < 6 else "."))
        frame.text(wx, wy + row, "|" + "".join(chars[:ww - 2]) + "|", CYAN if row % 2 else MAGENTA, max_width=ww)
    frame.text(wx, wy + wh - 1, " '--------' ", NAVY_GOLD, max_width=12)
    for k in range(max(2, ww // 2)):
        beam_x = wx + (ww // 2) + (k - ww // 4) * 2
        for row in range(wy + wh, base):
            _clip(frame, beam_x + (row - wy - wh) // 3, row, "." if k % 2 else ":", NAVY_GOLD if flicker(t, seed + "beam") > 0.2 else DIM)
    # Rows of simple pews and candle stands.
    for i in range(max(2, h - base - 1)):
        y = base + i
        frame.text(2, y, ("=" * max(2, w - 4))[:w - 4], BROWN if i % 2 else NAVY_DIM, max_width=w - 4)
    for i in range(max(2, w // 10)):
        lx = 4 + i * 9
        if lx + 2 >= w:
            break
        draw_lamp(frame, lx, max(3, base - 4), t, seed + f"candle{i}", NAVY_GOLD, radius=2)
    draw_ground(frame, 0, h - 1, w)


def draw_ocean_sunset(frame: Frame, t: float, seed: str, ascii_only: bool = False) -> None:
    w, h = frame.w, frame.h
    frame.fill(0, 0, w, h, " ", NAVY)
    horizon = max(8, h // 2 + 2)
    # Slow sunrise/sunset arc.
    cycle = 0.5 + 0.5 * math.sin(t * 0.02 + _hash(seed, 1) * 6.28)
    sun_y = max(1, int(horizon - 1 - cycle * max(2, horizon - 5)))
    sun_x = w // 2
    for dy in range(-2, 3):
        for dx in range(-2, 3):
            if abs(dx) + abs(dy) <= 3:
                _clip(frame, sun_x + dx, sun_y + dy, "o" if abs(dx) + abs(dy) < 2 else "*", NAVY_GOLD if cycle > 0.35 else NAVY_RED)
    draw_clouds(frame, 0, 1, w, max(2, horizon // 2), t, seed + "cl", count=4, style=NAVY_DIM, speed=0.9)
    # Distant birds.
    for i in range(3):
        bx = int((_hash(seed + "bird", i) * w + t * 1.1) % max(1, w))
        by = 2 + i * 2
        frame.text(bx, by, "v" if i % 2 else "~", SKY, max_width=1)
    draw_hills(frame, 0, horizon, w, t, seed + "island", amp=1, style=NAVY_DIM)
    # Layered ocean with sun reflection and ripples.
    draw_water(frame, 0, horizon, w, max(2, h - horizon), t, seed + "sea", NAVY_CYAN, ripple_count=8, reflection_x=sun_x)
    for row in range(horizon, h):
        span = max(1, 4 + (row - horizon))
        for col in range(max(0, sun_x - span), min(w, sun_x + span)):
            if (col + row + int(t * 2)) % 3 == 0:
                _clip(frame, col, row, "~", NAVY_GOLD if cycle > 0.3 else NAVY_RED)
    # Foreground sail silhouette.
    sx = max(4, w // 6)
    frame.text(sx, horizon - 2, "  |\\\\", WHITE, max_width=5)
    frame.text(sx, horizon - 1, "__|_\\\\_", WHITE, max_width=6)
    _clip(frame, sx + 1, horizon, "~", NAVY_CYAN)


SCENE_DRAWERS: Dict[str, Any] = {
    "rainy_night": draw_rainy_night,
    "old_library": draw_old_library,
    "midnight_express": draw_midnight_express,
    "mountain_retreat": draw_mountain_retreat,
    "late_night_cafe": draw_late_night_cafe,
    "lighthouse": draw_lighthouse,
    "zen_garden": draw_zen_garden,
    "northern_lights": draw_northern_lights,
    "orbital_observatory": draw_orbital_observatory,
    "back_to_2002": draw_back_to_2002,
    "quiet_sanctuary": draw_quiet_sanctuary,
    "ocean_sunset": draw_ocean_sunset,
}


def draw_ambient_scene(frame: Frame, scene_key: str, t: float, seed: str = "",
                       ascii_only: bool = False) -> None:
    drawer = SCENE_DRAWERS.get(scene_key)
    if drawer is None:
        frame.fill(0, 0, frame.w, frame.h, " ", NAVY)
        draw_stars(frame, 0, 0, frame.w, frame.h, t, seed or scene_key, ascii_only=ascii_only)
        return
    drawer(frame, float(t), seed or scene_key, ascii_only)


def draw_ambient_preview(frame: Frame, scene_key: str, x: int, y: int, width: int,
                         height: int, t: float, *, ascii_only: bool = False,
                         title: str = "") -> None:
    """Draw a clipped animated preview for the menu/guide viewport."""
    x = max(0, int(x))
    y = max(0, int(y))
    width = max(0, min(int(width), frame.w - x))
    height = max(0, min(int(height), frame.h - y))
    if width <= 0 or height <= 0:
        return
    inner = Frame(width, height, ascii_only)
    draw_ambient_scene(inner, scene_key, t, scene_key, ascii_only)
    # Blit clipped cells.
    for yy in range(height):
        for xx in range(width):
            idx = yy * width + xx
            ch = inner.chars[idx]
            if ch != " ":
                frame.put(x + xx, y + yy, ch, inner.styles[idx])


class AmbientChannel(BaseChannel):
    """Base class for Ambient Collection channels."""

    id = ""
    number = 0
    name = "Ambient Channel"
    tagline = ""
    station = "AMB"
    scene_key = ""
    category = "ambient"
    ambient = True

    def __init__(self, width: int, height: int, ascii_only: bool = False, rng=None,
                 ui_visible: bool = True, season: str = "") -> None:
        self.season = season or ""
        super().__init__(width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible)

    def _draw_scene(self, frame: Frame) -> None:
        draw_ambient_scene(frame, self.scene_key, self.time, self.scene_key, self.ascii_only)

    def handle_key(self, key: int) -> bool:
        return False

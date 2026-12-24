"""Channel 5: Space Cats.

A deep-space scene with a twinkling starfield, nebula dust, planets (including
a Saturn-like ringed world), a curved planetary horizon, a drifting space
station, astronaut cats, rockets, comets, shooting stars, alien visitors, and
a UFO that beams up a floating mouse.  All motion is driven by slow sine waves
and periodic cycles so the scene stays smooth and never strobes.
"""

from __future__ import annotations

import math
import random
from typing import Any, Dict, List, Optional, Sequence, Tuple

from engine import (
    BaseChannel,
    Frame,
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
from sprites import draw_mouse

NAME = "Space Cats"
NUMBER = 5
TAGLINE = "Astronaut cats, ringed planets, rockets, UFOs, and shooting stars."

RINGED_PLANET = (
    "      ______      ",
    "    .'      '.    ",
    "   /   o      \\   ",
    "  |       o     |  ",
    "   \\           /  ",
    "    '.______.'    ",
)
SMALL_PLANET = (
    "  .--.  ",
    " / o  \\ ",
    "|   o  |",
    " \\    / ",
    "  '--'  ",
)
SPACE_STATION = (
    " [##]--[==]--[##] ",
    "   |     ||    |  ",
    "   '-----''-----'  ",
)
ASTRO_CAT = (
    "  .-----.  ",
    " /  /\\   \\ ",
    "|  (o o)  |",
    " \\  >^<  / ",
    "  '-----'  ",
    "  /|   |\\  ",
    "  |/   \\|  ",
)
ROCKET_ART = (
    "   /\\   ",
    "  /  \\  ",
    "  |==|  ",
    "  |  |  ",
    " /|  |\\ ",
    "/_|__|_\\",
)
UFO_ART = (
    "   _____   ",
    " .' o o '. ",
    "(=========)",
    " '-------' ",
)
ALIEN_ART = (
    "  *   *  ",
    "   _ _   ",
    "  (o o)  ",
    " /  ^  \\ ",
    " \\_____/ ",
    "  '---'  ",
)
ASTRO_STYLES = {
    ".": WHITE, "-": CYAN, "/": WHITE, "\\": WHITE, "'": CYAN, "|": WHITE,
    "(": WHITE, ")": WHITE, "o": YELLOW, ">": PINK, "<": PINK, "^": PINK,
}
STATION_STYLES = {
    "[": WHITE, "]": WHITE, "#": CYAN, "-": SKY, "=": YELLOW, "|": SKY, "'": SKY,
}
ROCKET_STYLES = {" ": DEFAULT, "/": WHITE, "\\": WHITE, "|": WHITE, "=": RED, "_": CYAN}
UFO_STYLES = {
    "_": WHITE, ".": CYAN, "'": CYAN, "(": WHITE, ")": WHITE,
    "o": YELLOW, "=": CYAN, "-": SKY,
}
PLANET_STYLES = {
    "_": ORANGE, ".": ORANGE, "'": ORANGE, "/": YELLOW, "\\": YELLOW,
    "|": ORANGE, "o": BROWN,
}
SMALL_PLANET_STYLES = {
    "_": PINK, ".": PINK, "'": PINK, "/": MAGENTA, "\\": MAGENTA,
    "|": MAGENTA, "o": RED,
}


def _draw_art_map(
    frame: Frame,
    art: Sequence[str],
    x: int,
    y: int,
    styles: Dict[str, int],
    default_style: int,
) -> Tuple[int, int]:
    """Draw ASCII art with one style per glyph.  Spaces are skipped."""
    width = 0
    for dy, line in enumerate(art):
        width = max(width, len(line))
        for dx, ch in enumerate(line):
            if ch == " ":
                continue
            frame.put(x + dx, y + dy, ch, styles.get(ch, default_style))
    return width, len(art)


class SpaceChannel(BaseChannel):
    id = "space"
    number = NUMBER
    name = NAME
    tagline = TAGLINE

    def _init_scene(self) -> None:
        self.stars: List[Dict[str, Any]] = []
        self.nebula: List[Dict[str, Any]] = []
        self.planet: Dict[str, int] = {}
        self.small_planet: Dict[str, int] = {}
        self.station: Dict[str, int] = {}
        self.cat_spots: List[Tuple[float, float, float]] = []
        self.meteors: List[Dict[str, Any]] = []
        self.alien_spots: List[Tuple[float, float, float]] = []
        self.floating_mice: List[Dict[str, Any]] = []
        self.horizon_base = 1
        self.sky_bottom = 1
        self._rebuild_layout()

    def _rebuild_layout(self) -> None:
        w, h = self.w, self.h
        rng = self.rng
        self.top = 1 if h > 8 else 0
        self.horizon_base = max(self.top + 5, h - 5) if h >= 14 else max(self.top + 2, h - 3)
        self.sky_bottom = max(self.top + 2, self.horizon_base - 2)

        # Dense starfield.  Each star has its own gentle twinkle.
        count = max(40, min(420, (w * h) // 10))
        self.stars = []
        for _ in range(count):
            self.stars.append(
                {
                    "x": rng.randrange(0, max(1, w)),
                    "y": rng.randrange(self.top, max(self.top + 1, self.sky_bottom)),
                    "phase": rng.uniform(0.0, 6.28),
                    "speed": rng.uniform(0.5, 1.4),
                    "style": rng.choice((WHITE, WHITE, SKY, BLUE, CYAN, YELLOW, DIM)),
                    "glyph": rng.choice(("·", "·", "·", "✦", "*")),
                }
            )

        # A soft, curved nebula band across the middle of the sky.
        self.nebula = []
        nebula_count = max(30, min(220, (w * h) // 30))
        for _ in range(nebula_count):
            nx = rng.randrange(0, max(1, w))
            base = self.top + (self.sky_bottom - self.top) * 0.48
            nx_y = int(base + math.sin(nx * 0.055 + 0.8) * (self.sky_bottom - self.top) * 0.14)
            nx_y += rng.randint(-max(1, (self.sky_bottom - self.top) // 8), max(1, (self.sky_bottom - self.top) // 8))
            if self.top <= nx_y < self.sky_bottom:
                self.nebula.append(
                    {
                        "x": nx,
                        "y": nx_y,
                        "style": rng.choice((DIM, BLUE, MAGENTA, PINK, SKY)),
                        "glyph": rng.choice(("·", "·", "░", " ")),
                    }
                )

        # Large ringed planet and a small planet.
        pw = len(RINGED_PLANET[0])
        px = max(2, min(w - pw - 2, int(w * 0.60))) if w >= 40 else max(0, w - pw)
        py = max(self.top + 1, int(h * 0.13)) if h >= 20 else self.top
        self.planet = {"x": px, "y": py, "w": pw, "h": len(RINGED_PLANET)}
        sw = len(SMALL_PLANET[0])
        sx = max(1, min(w - sw - 2, int(w * 0.10))) if w >= 30 else max(0, int(w * 0.04))
        sy = max(self.top + 1, int(h * 0.28)) if h >= 16 else self.top
        self.small_planet = {"x": sx, "y": sy, "w": sw, "h": len(SMALL_PLANET)}

        # Space station near the top-left.
        stw = len(SPACE_STATION[0])
        stx = max(2, int(w * 0.15)) if w >= 60 else 1
        stx = min(stx, max(1, w - stw - 1))
        sty = max(self.top + 1, int(h * 0.10)) if h >= 20 else self.top
        self.station = {"x": stx, "y": sty, "w": stw, "h": len(SPACE_STATION)}

        # Floating astronaut cats.
        self.cat_spots = []
        fracs = ((0.30, 0.43, 0.0), (0.78, 0.34, 2.1), (0.53, 0.68, 4.1))
        for fx, fy, phase in fracs:
            self.cat_spots.append((fx, fy, phase))

        # Drifting alien pods.
        self.alien_spots = [(0.17, 0.72, 0.7), (0.87, 0.58, 3.4)]

        # Shooting stars.
        self.meteors = [
            {"fx": 0.08, "fy": 0.16, "phase": rng.uniform(0.0, 12.0), "period": rng.uniform(8.0, 14.0)},
            {"fx": 0.35, "fy": 0.10, "phase": rng.uniform(0.0, 12.0), "period": rng.uniform(10.0, 17.0)},
            {"fx": 0.60, "fy": 0.22, "phase": rng.uniform(0.0, 12.0), "period": rng.uniform(9.0, 15.0)},
            {"fx": 0.80, "fy": 0.12, "phase": rng.uniform(0.0, 12.0), "period": rng.uniform(11.0, 18.0)},
        ]

        # Floating space mice.
        self.floating_mice = []
        mouse_count = 3 if w >= 90 else 2
        for i in range(mouse_count):
            self.floating_mice.append(
                {
                    "offset": rng.uniform(0.0, 1.0),
                    "speed": rng.uniform(0.018, 0.035) * rng.choice((-1, 1)),
                    "fy": (0.34, 0.56, 0.47)[i % 3],
                    "phase": rng.uniform(0.0, 6.28),
                    "style": (YELLOW, WHITE, SKY)[i % 3],
                }
            )

    def _resize_scene(self) -> None:
        self._rebuild_layout()

    # -- layout helpers ------------------------------------------------------

    def _horizon_curve(self, x: int) -> int:
        w = max(1, self.w)
        k = math.sin(math.pi * x / max(1, w - 1))
        return self.horizon_base - int(round(3.2 * max(0.0, k)))

    def _edge_margin(self) -> int:
        return 1 if self.h > 10 else 0

    # -- drawing -------------------------------------------------------------

    def _draw_background(self, frame: Frame) -> None:
        w, h = frame.w, frame.h
        for dust in self.nebula:
            if dust["glyph"] != " ":
                frame.put(dust["x"], dust["y"], dust["glyph"], dust["style"])
        # Twinkling stars.
        for star in self.stars:
            tw = math.sin(self.time * (0.7 + star["speed"]) + star["phase"])
            if tw < -0.45:
                continue
            if tw > 0.78 and star["glyph"] != "·":
                frame.put(star["x"], star["y"], "✦" if star["style"] != YELLOW else "★", YELLOW if star["style"] == YELLOW else WHITE)
            elif tw > 0.2:
                frame.put(star["x"], star["y"], star["glyph"], star["style"])
            else:
                frame.put(star["x"], star["y"], "·", DIM)

        # A crescent moon in the upper-left when there is room.
        if w >= 40 and h >= 16:
            mx = max(2, int(w * 0.05))
            my = max(self.top + 2, int(h * 0.06))
            frame.text(mx, my, " _ ", SKY)
            frame.text(mx, my + 1, "(_ ", WHITE)
            frame.text(mx, my + 2, " / ", SKY)

        # Planetary horizon and its shaded surface.
        hb = self.horizon_base
        for x in range(w):
            yc = self._horizon_curve(x)
            frame.put(x, yc, "─", BLUE if x % 3 else CYAN)
            for yy in range(yc + 1, min(h - 1, hb + 5)):
                if yy >= h - 1:
                    break
                if (x + yy * 3) % 5 == 0:
                    frame.put(x, yy, "░", BLUE)
                elif (x * 2 + yy) % 7 == 0:
                    frame.put(x, yy, "·", DIM)

    def _draw_planets(self, frame: Frame) -> None:
        # Ringed planet: back half of the ring, then the planet, then the front.
        p = self.planet
        px, py, pw, ph = p["x"], p["y"], p["w"], p["h"]
        ring_y = py + ph // 2
        for x in range(max(0, px - 4), min(frame.w, px + pw + 4)):
            dist = abs(x - (px + pw / 2.0))
            if dist <= pw * 0.92:
                frame.put(x, ring_y, "~" if int(dist) % 2 == 0 else "─", ORANGE if int(dist) % 3 else YELLOW)
        _draw_art_map(frame, RINGED_PLANET, px, py, PLANET_STYLES, ORANGE)
        for x in range(px + 2, px + pw + 4):
            if x < frame.w and (x - px) % 2 == 0:
                frame.put(x, ring_y + 1, "─", ORANGE if x % 3 else YELLOW)
        # Tiny orbiting moon.
        orb = math.sin(self.time * 0.55) * 3.0
        mx = int(round(px + pw + 3 + orb))
        my = py + 1
        if 0 <= mx < frame.w:
            frame.put(mx, my, "o", WHITE)

        # Small pink planet.
        sp = self.small_planet
        _draw_art_map(frame, SMALL_PLANET, sp["x"], sp["y"], SMALL_PLANET_STYLES, PINK)
        if sp["x"] + sp["w"] + 2 < frame.w:
            frame.put(sp["x"] + sp["w"] + 2, sp["y"] + 2, "·", SKY)

    def _draw_station(self, frame: Frame) -> None:
        st = self.station
        stx = st["x"] + int(round(math.sin(self.time * 0.22) * 3.0))
        sty = st["y"] + int(round(math.sin(self.time * 0.55) * 1.0))
        stx = max(1, min(max(1, frame.w - st["w"] - 1), stx))
        sty = max(self.top + 1, min(max(self.top + 1, self.horizon_base - 5), sty))
        _draw_art_map(frame, SPACE_STATION, stx, sty, STATION_STYLES, WHITE)
        blink = int(self.time * 1.4) % 2 == 0
        frame.put(stx + 7, sty, "●" if blink else "○", RED if blink else YELLOW)
        frame.put(stx + st["w"] - 1, sty + 1, "·", SKY)

    def _draw_cats(self, frame: Frame) -> None:
        w, h = frame.w, frame.h
        if w < 30 or h < 16:
            return
        for i, (fx, fy, phase) in enumerate(self.cat_spots):
            ax = int(w * fx + math.sin(self.time * 0.33 + phase) * w * 0.055) - 5
            ay = int(h * fy + math.sin(self.time * 0.62 + phase * 1.7) * h * 0.05) - 3
            ax = max(1, min(max(1, w - 12), ax))
            ay = max(self.top + 1, min(max(self.top + 1, self.horizon_base - 8), ay))
            _draw_art_map(frame, ASTRO_CAT, ax, ay, ASTRO_STYLES, WHITE)
            # Helmet glint and little jetpack sparkle.
            if int(self.time * 1.5 + i) % 2 == 0:
                frame.put(ax + 10, ay + 4, "✦", CYAN)
                frame.put(ax + 11, ay + 5, "·", SKY)
            else:
                frame.put(ax + 10, ay + 4, "·", SKY)
            if i % 2 == 0:
                frame.put(ax, ay + 5, "·", DIM)
                frame.put(ax - 1, ay + 6, "·", DIM)

    def _draw_rockets(self, frame: Frame) -> None:
        w, h = frame.w, frame.h
        if w < 40 or h < 18:
            return
        rockets = ((0.42, 3.0, 17.0), (0.88, 9.5, 21.0))
        for i, (fx, phase, period) in enumerate(rockets):
            cyc = (self.time + phase) % period
            flight = period * 0.62
            if cyc > flight:
                continue
            k = cyc / flight
            rx = int(w * fx + math.sin(cyc * 1.4 + i) * 2.5)
            ry = int(self.horizon_base - 2 - k * (self.horizon_base + 10))
            rx = max(1, min(max(1, w - 9), rx))
            _draw_art_map(frame, ROCKET_ART, rx, ry, ROCKET_STYLES, WHITE)
            # Exhaust plume under the rocket, fading upward as it climbs.
            base_y = ry + len(ROCKET_ART)
            for j in range(5):
                ey = base_y + j
                if ey < self.top + 1 or ey >= self.horizon_base + 1:
                    continue
                half = 1 + j // 2
                for dx in range(-half, half + 1):
                    hx = rx + 3 + dx
                    if hx < 0 or hx >= w:
                        continue
                    if j == 0 and abs(dx) <= 1:
                        ch, style = "▲", YELLOW
                    elif j <= 2:
                        ch, style = ("o" if (dx + int(self.time * 6)) % 2 == 0 else "~"), (ORANGE if j == 1 else RED)
                    else:
                        ch, style = "·", (ORANGE if j == 3 else DIM)
                    frame.put(hx, ey, ch, style)
            # Sparkling nose.
            if int(self.time * 3 + i) % 2 == 0:
                frame.put(rx + 3, ry - 1, "✦", WHITE)

    def _draw_ufo(self, frame: Frame) -> None:
        w, h = frame.w, frame.h
        if w < 44 or h < 20:
            return
        cyc = (self.time + 2.0) % 26.0
        if cyc >= 12.0:
            return
        k = cyc / 12.0
        span = w + 32
        ux = int(-16 + k * span)
        uy = int(self.top + max(2, h * 0.16) + math.sin(self.time * 1.2) * 1.5)
        uy = max(self.top + 1, min(max(self.top + 1, self.horizon_base - 10), uy))
        beam_top = uy + len(UFO_ART) - 1
        beam_bottom = self.horizon_base
        if beam_top < beam_bottom:
            cx = ux + 5
            rows = beam_bottom - beam_top
            for r in range(rows):
                yy = beam_top + r
                frac = r / max(1, rows - 1)
                half = int(round(0.5 + frac * 5.0))
                left, right = cx - half, cx + half
                if 0 <= left < w:
                    frame.put(left, yy, "\\", CYAN if r % 3 else SKY)
                if 0 <= right < w:
                    frame.put(right, yy, "/", CYAN if r % 3 else SKY)
                if r % 2 == 0 and 0 <= cx < w:
                    frame.put(cx, yy, "·", YELLOW if r % 4 == 0 else DIM)
                for dx in range(-half + 2, half - 1, 2):
                    px = cx + dx
                    if 0 <= px < w and (px + yy + r) % 5 == 0:
                        frame.put(px, yy, "·", SKY)
        _draw_art_map(frame, UFO_ART, ux, uy, UFO_STYLES, CYAN)
        for j in range(3):
            lx = ux + 3 + j * 2
            if 0 <= lx < w:
                frame.put(lx, uy + 4, "✦" if int(self.time * 1.8 + j) % 2 == 0 else "·", YELLOW if j == 1 else CYAN)
        # The mouse floats up the beam on the second half of the pass.
        if k > 0.32:
            mk = (k - 0.32) / 0.68
            my = int(round(beam_bottom - 2 - mk * max(1.0, beam_bottom - beam_top - 3)))
            mx = ux + 3 + int(round(math.sin(self.time * 2.0) * 1.5))
            if my >= self.top + 1 and my < self.horizon_base:
                draw_mouse(frame, max(0, min(w - 11, mx)), int(my), 1 if mx <= ux + 5 else -1, WHITE, self.time * 7.0, twitch=False)

    def _draw_aliens(self, frame: Frame) -> None:
        w, h = frame.w, frame.h
        for i, (fx, fy, phase) in enumerate(self.alien_spots):
            if w < 50 or h < 20:
                continue
            ax = int(w * fx + math.sin(self.time * 0.4 + phase) * 3.0) - 4
            ay = int(h * fy + math.sin(self.time * 0.8 + phase * 1.3) * 2.0) - 3
            ax = max(1, min(max(1, w - 10), ax))
            ay = max(self.top + 1, min(max(self.top + 1, self.horizon_base - 9), ay))
            _draw_art_map(frame, ALIEN_ART, ax, ay, {"*": YELLOW, "o": WHITE, "^": GREEN}, GREEN)
            # Tiny hovering saucer glow under the alien.
            if int(self.time * 1.2 + i) % 2 == 0:
                frame.put(ax + 4, ay + 6, "~", CYAN)
                frame.put(ax + 3, ay + 6, "─", SKY)
            else:
                frame.put(ax + 5, ay + 6, "─", SKY)
            frame.put(ax + 2, ay + 7, "·", DIM)

    def _draw_mice(self, frame: Frame) -> None:
        w, h = frame.w, frame.h
        if self.tiny_space():
            return
        for i, m in enumerate(self.floating_mice):
            span = w + 22
            x = int((((self.time * m["speed"] + m["offset"]) % 1.0) * span) - 12)
            base_y = self.top + (self.sky_bottom - self.top) * m["fy"]
            y = int(round(base_y + math.sin(self.time * 0.7 + m["phase"]) * 2.2))
            y = max(self.top + 1, min(max(self.top + 1, self.horizon_base - 5), y))
            facing = 1 if m["speed"] >= 0 else -1
            if -11 <= x < w + 2:
                draw_mouse(frame, x, y, facing, m["style"], self.time * 5.0 + i, twitch=False)
                # Tiny bubble helmet glint.
                if 0 <= x + 3 < w:
                    frame.put(x + 3, max(0, y - 1), "·", CYAN)
                trail_x = x - facing * 2
                if 0 <= trail_x < w:
                    frame.put(trail_x, y + 1, "·", SKY)

    def _draw_meteors(self, frame: Frame) -> None:
        w, h = frame.w, frame.h
        # Slow comet with a long tail.
        if w >= 60 and h >= 18:
            ck = ((self.time * 0.045) + 0.15) % 1.35 - 0.2
            cx = int(ck * w)
            cy = int(self.top + max(2, h * 0.22) + math.sin(self.time * 0.5) * 2.0)
            for j in range(10):
                px = cx - j * 2
                if px < 0 or px >= w:
                    continue
                py = cy - j // 4
                if py < self.top:
                    continue
                if j == 0:
                    frame.put(px, py, "✦", WHITE)
                elif j < 4:
                    frame.put(px, py, "~", CYAN)
                else:
                    frame.put(px, py, "·", SKY if j < 7 else DIM)
        # Fast shooting stars, one every few seconds.
        for i, meteor in enumerate(self.meteors):
            period = meteor["period"]
            cyc = (self.time + meteor["phase"]) % period
            dur = 1.1
            if cyc > dur:
                continue
            k = cyc / dur
            sx = int((meteor["fx"] + k * 0.22) * w)
            sy = int((meteor["fy"] + k * 0.20) * h)
            for j in range(7):
                px = sx - j
                py = sy - j // 2
                if px < 0 or px >= w or py < self.top or py >= self.horizon_base:
                    continue
                if j == 0:
                    frame.put(px, py, "✦", WHITE)
                elif j < 3:
                    frame.put(px, py, "\\", CYAN)
                else:
                    frame.put(px, py, "·", SKY if j < 5 else DIM)

    def tiny_space(self) -> bool:
        return self.w < 44 or self.h < 20

    def _draw_scene(self, frame: Frame) -> None:
        w, h = frame.w, frame.h
        self._draw_background(frame)
        self._draw_planets(frame)
        if not self.tiny_space():
            self._draw_station(frame)
            self._draw_rockets(frame)
            self._draw_cats(frame)
            self._draw_aliens(frame)
            self._draw_ufo(frame)
            self._draw_mice(frame)
        self._draw_meteors(frame)


def create(
    width: int,
    height: int,
    ascii_only: bool = False,
    rng: Optional[random.Random] = None,
    ui_visible: bool = True,
) -> SpaceChannel:
    return SpaceChannel(width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible)

"""Channel 10: Rainforest.

Layered jungle scenery with distant trees and vines, a waterfall and pool,
falling rain, flying parrots and butterflies, and frogs that hop between
perches.  Everything is animated natively by drawing into the terminal frame.
"""

from __future__ import annotations

import math
import random
from typing import Any, Dict, List, Optional

from engine import (
    BaseChannel,
    Frame,
    BLUE,
    BROWN,
    CYAN,
    DEFAULT,
    DIM,
    GREEN,
    PINK,
    RED,
    SKY,
    WHITE,
    YELLOW,
)
from sprites import draw_art, draw_butterfly

NAME = "Rainforest"
NUMBER = 10
TAGLINE = "Layers of jungle, parrots, butterflies, frogs, rain, and a waterfall."

PARROT_UP = (
    "  __   ",
    " (o )_ ",
    "/|   |\\",
    " ^   ^ ",
)
PARROT_DOWN = (
    "  __   ",
    " (o )_ ",
    " |   | ",
    "  v v  ",
)
FROG_SIT = (
    " (o.o) ",
    " /   \\ ",
    " \\___/ ",
)
FROG_HOP = (
    " (o.o) ",
    " /   \\ ",
    "  ^ ^  ",
)
RAIN_GLYPHS = ("/", "|", "/", "'", "·")


class RainDrop:
    __slots__ = ("x", "y", "speed", "wind", "glyph", "style")

    def __init__(self, ch: "RainforestChannel", random_y: bool = True) -> None:
        rng = ch.rng
        self.x = rng.uniform(-2.0, float(max(1, ch.w + 2)))
        self.y = rng.uniform(0.0, float(max(1, ch.h))) if random_y else rng.uniform(-4.0, -0.5)
        self.speed = rng.uniform(26.0, 46.0)
        self.wind = rng.uniform(-7.0, -2.0)
        self.glyph = rng.choice(RAIN_GLYPHS)
        self.style = rng.choice((SKY, CYAN, WHITE, BLUE))

    def update(self, ch: "RainforestChannel", dt: float) -> None:
        self.y += self.speed * dt
        self.x += self.wind * dt
        if self.y > ch.h + 1 or self.x < -3:
            fresh = RainDrop(ch, random_y=False)
            fresh.x = ch.rng.uniform(-2.0, float(max(1, ch.w + 2)))
            fresh.y = -1.0
            self.x, self.y = fresh.x, fresh.y
            self.speed = fresh.speed
            self.wind = fresh.wind
            self.glyph = fresh.glyph
            self.style = fresh.style


class Parrot:
    def __init__(self, ch: "RainforestChannel") -> None:
        rng = ch.rng
        self.ch = ch
        self.facing = rng.choice((-1, 1))
        self.x = rng.uniform(0.0, max(1.0, ch.w - 8.0)) if rng.random() < 0.65 else (-8.0 if self.facing > 0 else ch.w + 1.0)
        lo = float(ch.top + 1)
        hi = float(max(lo + 1.0, ch.ground_y - 7.0))
        self.base_y = rng.uniform(lo, hi)
        self.y = self.base_y
        self.amp = rng.uniform(1.0, 2.4)
        self.freq = rng.uniform(0.8, 1.6)
        self.vx = self.facing * rng.uniform(7.0, 12.0)
        self.style = rng.choice((RED, YELLOW, GREEN, CYAN, BLUE, PINK))
        self.phase = rng.uniform(0.0, 6.28)
        self.age = 0.0

    def _wrap(self) -> None:
        rng = self.ch.rng
        self.facing = rng.choice((-1, 1))
        self.x = -8.0 if self.facing > 0 else float(self.ch.w + 1)
        lo = float(self.ch.top + 1)
        hi = float(max(lo + 1.0, self.ch.ground_y - 7.0))
        self.base_y = rng.uniform(lo, hi)
        self.y = self.base_y
        self.vx = self.facing * rng.uniform(7.0, 13.0)

    def update(self, dt: float) -> None:
        self.age += dt
        self.x += self.vx * dt
        self.y = self.base_y + math.sin(self.age * self.freq + self.phase) * self.amp
        self.y = max(float(self.ch.top), min(float(max(self.ch.top, self.ch.ground_y - 4)), self.y))
        if self.vx > 0 and self.x > self.ch.w + 2:
            self._wrap()
        elif self.vx < 0 and self.x + 8 < -2:
            self._wrap()

    def draw(self, frame: Frame) -> None:
        art = PARROT_UP if int(self.age * 9.0 + self.phase) % 2 == 0 else PARROT_DOWN
        draw_art(frame, art, int(round(self.x)), int(round(self.y)), self.style, self.facing)


class RainButterfly:
    def __init__(self, ch: "RainforestChannel") -> None:
        rng = ch.rng
        self.ch = ch
        self.x = rng.uniform(0.0, max(1.0, float(ch.w - 6)))
        lo = float(ch.top + 2)
        hi = float(max(lo + 1.0, ch.ground_y - 6.0))
        self.base_y = rng.uniform(lo, hi)
        self.y = self.base_y
        self.amp = rng.uniform(1.0, 2.5)
        self.freq = rng.uniform(1.0, 2.2)
        self.vx = rng.choice((-1, 1)) * rng.uniform(3.0, 7.5)
        self.phase = rng.uniform(0.0, 6.28)
        self.age = 0.0
        self.style = rng.choice((PINK, YELLOW, CYAN, WHITE, BLUE))

    def update(self, dt: float) -> None:
        self.age += dt
        self.x += self.vx * dt
        if self.x < -3:
            self.x = float(self.ch.w + 2)
        elif self.x > self.ch.w + 3:
            self.x = -3.0
        self.y = self.base_y + math.sin(self.age * self.freq + self.phase) * self.amp
        self.y = max(float(self.ch.top), min(float(max(self.ch.top, self.ch.ground_y - 3)), self.y))

    def draw(self, frame: Frame) -> None:
        draw_butterfly(frame, int(round(self.x)), int(round(self.y)), self.style, self.age * 13.0 + self.phase)


class Frog:
    def __init__(self, ch: "RainforestChannel", x: float) -> None:
        rng = ch.rng
        self.ch = ch
        self.x = float(x)
        self.to_x = self.x
        self.style = rng.choice((GREEN, YELLOW, GREEN, CYAN))
        self.state = "sit"
        self.timer = rng.uniform(1.2, 5.0)
        self.hop_t = 0.0
        self.hop_duration = 0.55
        self.hop_height = rng.uniform(2.0, 3.6)
        self.phase = rng.uniform(0.0, 6.28)

    def _base_top(self) -> float:
        return float(max(0, self.ch.ground_y - 2))

    def start_hop(self, direction: Optional[int] = None) -> None:
        rng = self.ch.rng
        if direction is None:
            direction = rng.choice((-1, 1))
        lo = 4.0
        hi = float(max(lo, self.ch.w - 9))
        span = rng.uniform(4.0, max(5.0, min(14.0, self.ch.w * 0.22)))
        self.x = max(lo, min(hi, self.x))
        self.to_x = max(lo, min(hi, self.x + direction * span))
        self.state = "hop"
        self.hop_t = 0.0
        self.hop_duration = rng.uniform(0.45, 0.75)
        self.hop_height = rng.uniform(2.0, 3.6)

    def update(self, dt: float) -> None:
        self.phase += dt
        if self.state == "hop":
            self.hop_t += dt / max(0.1, self.hop_duration)
            if self.hop_t >= 1.0:
                self.x = self.to_x
                self.state = "sit"
                self.timer = self.ch.rng.uniform(2.0, 6.0)
            return
        self.timer -= dt
        if self.timer <= 0:
            self.start_hop()

    def y(self) -> float:
        base = self._base_top()
        if self.state == "hop":
            t = max(0.0, min(1.0, self.hop_t))
            progress = t * t * (3.0 - 2.0 * t)
            x = self.x + (self.to_x - self.x) * progress
            return base - math.sin(math.pi * t) * self.hop_height
        return base

    def x_pos(self) -> float:
        if self.state != "hop":
            return self.x
        t = max(0.0, min(1.0, self.hop_t))
        progress = t * t * (3.0 - 2.0 * t)
        return self.x + (self.to_x - self.x) * progress

    def draw(self, frame: Frame) -> None:
        art = FROG_HOP if self.state == "hop" else FROG_SIT
        x = int(round(self.x_pos())) - 3
        y = int(round(self.y()))
        draw_art(frame, art, x, y, self.style, 1)
        if self.state == "sit" and int(self.phase * 1.3) % 5 == 0:
            frame.put(x + 7, y - 1, "♪", CYAN)


class RainforestChannel(BaseChannel):
    id = "rainforest"
    number = NUMBER
    name = NAME
    tagline = TAGLINE

    def _init_scene(self) -> None:
        self.trees: List[Dict[str, Any]] = []
        self.vines: List[Dict[str, Any]] = []
        self.rain: List[RainDrop] = []
        self.parrots: List[Parrot] = []
        self.butterflies: List[RainButterfly] = []
        self.frogs: List[Frog] = []
        self._rebuild_layout()
        drop_count = max(24, min(110, (self.w * self.h) // 45))
        for _ in range(drop_count):
            self.rain.append(RainDrop(self, random_y=True))
        for _ in range(max(2, min(5, self.w // 28 + 1))):
            self.parrots.append(Parrot(self))
        for _ in range(max(3, min(7, self.w // 22 + 1))):
            self.butterflies.append(RainButterfly(self))
        for i in range(max(2, min(4, self.w // 34 + 1))):
            self.frogs.append(Frog(self, 8 + i * max(10, self.w // 5)))

    def _rebuild_layout(self) -> None:
        w, h = self.w, self.h
        rng = self.rng
        self.top = 2 if h >= 10 else 0
        self.ground_y = max(self.top + 1, min(h - 1, h - 3 if h >= 8 else h - 1))
        # Waterfall and splash pool on the right side.
        if w >= 30 and h >= 10:
            self.wf_w = max(3, min(7, w // 16))
            self.wf_x = max(2, min(w - self.wf_w - 2, int(w * 0.74)))
        else:
            self.wf_w = 0
            self.wf_x = 0
        # Distant trees with canopies.
        self.trees = []
        if w >= 24 and h >= 12:
            count = max(2, min(5, w // 24 + 1))
            slot = w / count
            for i in range(count):
                tx = int((i + 0.5) * slot + rng.uniform(-slot * 0.18, slot * 0.18))
                tx = max(2, min(w - 3, tx))
                height = rng.randint(max(4, min(7, self.ground_y - self.top)), max(5, min(16, self.ground_y - self.top)))
                self.trees.append(
                    {
                        "x": tx,
                        "height": height,
                        "phase": rng.uniform(0.0, 6.28),
                        "style": rng.choice((DIM, GREEN, CYAN)),
                    }
                )
        # Hanging vines from the canopy.
        self.vines = []
        for i in range(max(2, min(7, w // 18))):
            vx = rng.randint(2, max(2, w - 3))
            max_len = max(2, self.ground_y - self.top - 6)
            self.vines.append(
                {
                    "x": vx,
                    "length": rng.randint(2, min(max_len, max(3, self.ground_y // 2))),
                    "phase": rng.uniform(0.0, 6.28),
                    "style": rng.choice((GREEN, CYAN, DIM)),
                }
            )

    def _resize_scene(self) -> None:
        w, h = self.w, self.h
        self._rebuild_layout()
        for drop in self.rain:
            drop.x = drop.x % max(1.0, float(w + 4)) - 2.0
            drop.y = drop.y % max(1.0, float(h + 2))
        for parrot in self.parrots:
            parrot.base_y = max(float(self.top + 1), min(float(max(self.top + 2, self.ground_y - 7)), parrot.base_y))
            parrot.y = max(0.0, min(float(h - 1), parrot.y))
            parrot.x = max(-8.0, min(float(w + 1), parrot.x))
        for butterfly in self.butterflies:
            butterfly.base_y = max(float(self.top + 1), min(float(max(self.top + 2, self.ground_y - 5)), butterfly.base_y))
            butterfly.x = max(-3.0, min(float(w + 2), butterfly.x))
        for frog in self.frogs:
            frog.x = max(2.0, min(float(max(2, w - 8)), frog.x))
            frog.to_x = max(2.0, min(float(max(2, w - 8)), frog.to_x))

    def _update_scene(self, dt: float) -> None:
        for drop in self.rain:
            drop.update(self, dt)
        for parrot in self.parrots:
            parrot.update(dt)
        for butterfly in self.butterflies:
            butterfly.update(dt)
        for frog in self.frogs:
            frog.update(dt)

    def _draw_background(self, frame: Frame) -> None:
        w, h = frame.w, frame.h
        rng_style = (DIM, GREEN)
        # Soft light shafts slanting through the canopy.
        for i in range(max(2, w // 26)):
            sx = (i * 37 + 9) % max(1, w)
            for k in range(0, max(1, self.ground_y - self.top - 2), 2):
                px = (sx + k) % max(1, w)
                if math.sin(self.time * 0.4 + i * 1.7 + k * 0.2) > -0.35:
                    frame.put(px, self.top + k, "·", DIM if (k + i) % 2 else SKY)
        # Distant leaf canopy along the top.
        for x in range(w):
            wave = int(round(1.2 * math.sin(x * 0.33 + self.time * 0.5)))
            for k in range(max(1, 1 + (x // 7) % 2)):
                yy = self.top + k + max(0, wave // 2)
                glyph = "▓" if (x + k) % 3 else "▒"
                frame.put(x, yy, glyph, rng_style[(x // 5 + k) % 2])
        # Distant tree trunks and canopies.
        for tree in self.trees:
            tx = tree["x"]
            height = tree["height"]
            base = self.ground_y - 1
            top_y = max(self.top + 1, base - height)
            for yy in range(top_y, base):
                frame.put(tx, yy, "║", BROWN if (yy % 3) else DIM)
                if (yy + tx) % 5 == 0:
                    side = -1 if (yy // 5) % 2 else 1
                    frame.put(tx + side, yy, "/" if side < 0 else "\\", DIM)
            canopy_w = max(4, min(11, w // 10))
            for dy in range(max(2, height // 4)):
                yy = top_y - dy + 2
                if yy < 0:
                    continue
                half = max(1, canopy_w // 2 - dy)
                for dx in range(-half, half + 1):
                    if (dx + dy + tx) % 3 == 0 and abs(dx) == half:
                        continue
                    glyph = "▒" if (dx + dy) % 2 else "░"
                    frame.put(tx + dx, yy, glyph, DIM if tree["style"] == DIM else GREEN)

    def _draw_waterfall(self, frame: Frame) -> None:
        if self.wf_w <= 0:
            return
        wf_x, wf_w = self.wf_x, self.wf_w
        top = max(0, self.top - 1)
        bottom = min(frame.h - 1, self.ground_y)
        for y in range(top, bottom):
            for dx in range(wf_w):
                phase = self.time * 10.0 - y * 0.55 + dx * 1.9
                n = int(phase * 1.4)
                if n % 5 == 0:
                    glyph = "/" if int(phase) % 2 else "\\"
                else:
                    glyph = "|"
                style = WHITE if n % 9 == 0 else (CYAN if (y + dx) % 3 else SKY)
                frame.put(wf_x + dx, y, glyph, style)
        # Splash pool at the bottom.
        pool_y = min(frame.h - 1, self.ground_y)
        for y in range(max(0, pool_y - 1), min(frame.h, pool_y + 2)):
            for dx in range(-2, wf_w + 3):
                x = wf_x + dx
                if 0 <= x < frame.w:
                    ripple = int(round(math.sin(self.time * 3.0 + dx * 1.2 + y * 0.9) * 1.5))
                    glyph = "~" if (dx + y + ripple) % 2 else "."
                    frame.put(x, y, glyph, SKY if (dx + ripple) % 3 else WHITE)
        for k in range(5):
            sx = wf_x + int((self.time * 13.0 + k * 3.7) % max(1, wf_w + 4))
            sy = pool_y - 1 - (k % 2)
            frame.put(sx, sy, "o" if k % 2 else "·", WHITE if k % 2 else CYAN)
        frame.fill(wf_x, max(0, pool_y + 2), wf_w, max(0, frame.h - pool_y - 2), "░", DIM)

    def _draw_vines(self, frame: Frame) -> None:
        for vine in self.vines:
            vx = vine["x"]
            length = vine["length"]
            for k in range(length):
                y = self.top + 1 + k
                sway = int(round(math.sin(self.time * 0.9 + vine["phase"] + k * 0.32) * (k / max(1, length)) * 2.2))
                x = vx + sway
                frame.put(x, y, "|" if k % 2 == 0 else "(", vine["style"])
                if k % 3 == 1:
                    frame.put(x + 1, y, ")", GREEN)
                    frame.put(x - 1, y, "(", GREEN)

    def _draw_ground(self, frame: Frame) -> None:
        w, h = frame.w, frame.h
        gy = self.ground_y
        for x in range(w):
            wave = int(round(1.0 * math.sin(x * 0.21 + self.time * 0.7)))
            frame.put(x, gy, "▓" if (x + wave) % 3 else "▒", GREEN if x % 4 else DIM)
            frame.put(x, gy - 1 if (x + wave) % 5 == 0 and gy - 1 > 0 else gy, "·" if (x + wave) % 5 == 0 else ("▓" if x % 2 else "▒"), DIM)
            for yy in range(gy + 1, h):
                frame.put(x, yy, "░" if (x * 3 + yy) % 4 else "·", DIM)
        # Foreground ferns along the lower edge.
        for i in range(0, w, 5):
            sway = int(round(math.sin(self.time * 0.9 + i * 0.41)))
            fh = 2 + (i // 5) % 3
            for k in range(fh):
                yy = min(h - 1, gy + fh - 1 - k)
                frame.put(i + sway, yy, "/" if k < fh - 1 else "(", GREEN)
                frame.put(i + sway + 1, yy, "\\" if k < fh - 1 else ")", GREEN)

    def _draw_scene(self, frame: Frame) -> None:
        self._draw_background(frame)
        self._draw_waterfall(frame)
        self._draw_vines(frame)
        self._draw_ground(frame)
        for frog in self.frogs:
            frog.draw(frame)
        for butterfly in self.butterflies:
            butterfly.draw(frame)
        for parrot in self.parrots:
            parrot.draw(frame)
        # Rain in front of everything.
        for drop in self.rain:
            x = int(round(drop.x))
            y = int(round(drop.y))
            frame.put(x, y, drop.glyph, drop.style)
            frame.put(x + 1, y - 1, "·", DIM)
        # Extra flowers on the jungle floor.
        if frame.w >= 20 and self.ground_y + 1 < frame.h:
            for k in range(max(2, frame.w // 18)):
                fx = 6 + (k * 23) % max(1, frame.w - 8)
                fy = min(frame.h - 2, self.ground_y + 1 + (k % 2))
                frame.put(fx, fy, "*", PINK if k % 2 else YELLOW)
                frame.put(fx, fy - 1, "|", GREEN)


def create(
    width: int,
    height: int,
    ascii_only: bool = False,
    rng: Optional[random.Random] = None,
    ui_visible: bool = True,
) -> RainforestChannel:
    return RainforestChannel(width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible)

"""Channel 11: Deep Sea.

A dark bioluminescent ocean with glowing jellyfish, jetting squid, an
anglerfish with a bobbing lure, rising bubbles, drifting current particles,
swaying kelp, glowing vents and rocks on the seabed.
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
    MAGENTA,
    PINK,
    RED,
    SKY,
    WHITE,
    YELLOW,
)
from sprites import draw_art

NAME = "Deep Sea"
NUMBER = 11
TAGLINE = "Bioluminescent jellyfish, squid, anglerfish, bubbles, and deep currents."

JELLY_BELL = (
    "  ___  ",
    " /   \\ ",
    "( . . )",
    " \\___/ ",
)
SQUID_ART = (
    "   __   ",
    "  /  \\  ",
    " ( oo ) ",
    "  \\__/  ",
    " /|  |\\ ",
    "  ^  ^  ",
)
ANGLER_ART = (
    "       ____     ",
    "   ___/    \\___ ",
    "  /  o         \\",
    " |      /\\/\\    |",
    "  \\____/    \\__/",
)


class Jellyfish:
    def __init__(self, ch: "DeepSeaChannel") -> None:
        rng = ch.rng
        self.ch = ch
        lo = float(ch.top + 1)
        hi = float(max(lo + 2.0, ch.seabed_y - 8.0))
        self.base_y = rng.uniform(lo, hi)
        self.y = self.base_y
        self.x = rng.uniform(2.0, max(3.0, ch.w - 8.0))
        self.amp = rng.uniform(1.2, 2.8)
        self.freq = rng.uniform(0.5, 1.1)
        self.phase = rng.uniform(0.0, 6.28)
        self.vx = rng.uniform(-2.8, 2.8)
        if abs(self.vx) < 0.6:
            self.vx = 1.4 if self.vx >= 0 else -1.4
        self.style = rng.choice((CYAN, MAGENTA, PINK, BLUE, WHITE))
        self.tentacles = rng.randint(3, 5)
        self.age = 0.0

    def update(self, dt: float) -> None:
        self.age += dt
        self.x += self.vx * dt
        width = 8.0
        if self.x < -width:
            self.x = float(self.ch.w + 1)
            self.base_y = self.ch.rng.uniform(float(self.ch.top + 1), float(max(self.ch.top + 3, self.ch.seabed_y - 8)))
        elif self.x > self.ch.w + 1:
            self.x = -width
            self.base_y = self.ch.rng.uniform(float(self.ch.top + 1), float(max(self.ch.top + 3, self.ch.seabed_y - 8)))
        self.base_y = max(float(self.ch.top + 1), min(float(max(self.ch.top + 3, self.ch.seabed_y - 8)), self.base_y))
        self.y = self.base_y + math.sin(self.age * self.freq + self.phase) * self.amp
        self.y = max(float(self.ch.top), min(float(max(self.ch.top, self.ch.seabed_y - 8)), self.y))

    def draw(self, frame: Frame) -> None:
        ix, iy = int(round(self.x)), int(round(self.y))
        # Soft bioluminescent halo, pulsing slowly.
        glow = math.sin(self.age * 1.3 + self.phase)
        halo = ((0, -1, "·"), (-5, 2, "·"), (5, 2, "·"), (-6, 4, "."), (6, 4, "."), (0, 5, "·"))
        for dx, dy, glyph in halo:
            if glow > -0.55:
                frame.put(ix + dx, iy + dy, glyph, SKY if dx == 0 else DIM)
        draw_art(frame, JELLY_BELL, ix - 3, iy, self.style, 1)
        color = WHITE if self.style == WHITE else self.style
        for k in range(self.tentacles):
            off = int(round(math.sin(self.age * 2.1 + self.phase + k * 0.8) * 1.6))
            for row in range(4):
                yy = iy + 4 + row
                xx = ix - 2 + k * 2 + off + int(round(math.sin(self.age * 2.6 + row * 0.7 + k) * 0.6))
                glyph = "|" if row % 2 == 0 else ("/" if (k + row) % 2 else "\\")
                frame.put(xx, yy, glyph, color if row < 2 else SKY)
            frame.put(ix - 2 + k * 2 + off, iy + 8, "·", self.style)


class Squid:
    def __init__(self, ch: "DeepSeaChannel") -> None:
        rng = ch.rng
        self.ch = ch
        self.dir = rng.choice((-1, 1))
        self.facing = self.dir
        self.x = rng.uniform(0.0, max(1.0, ch.w - 10.0))
        lo = float(ch.top + 1)
        hi = float(max(lo + 2.0, ch.seabed_y - 10.0))
        self.base_y = rng.uniform(lo, hi)
        self.y = self.base_y
        self.base_speed = rng.uniform(7.0, 13.0)
        self.phase = rng.uniform(0.0, 6.28)
        self.style = rng.choice((MAGENTA, PINK, CYAN, WHITE, YELLOW))
        self.age = 0.0

    def update(self, dt: float) -> None:
        self.age += dt
        pulse = max(0.0, math.sin(self.age * 2.4 + self.phase))
        speed = self.base_speed * (0.35 + 1.25 * pulse)
        self.x += self.dir * speed * dt
        self.y = self.base_y + math.sin(self.age * 1.1 + self.phase) * 1.4
        self.y = max(float(self.ch.top), min(float(max(self.ch.top, self.ch.seabed_y - 8)), self.y))
        if self.dir > 0 and self.x > self.ch.w + 2:
            self.dir = -1
            self.facing = -1
            self.base_y = self.ch.rng.uniform(float(self.ch.top + 1), float(max(self.ch.top + 3, self.ch.seabed_y - 10)))
        elif self.dir < 0 and self.x + 8 < -2:
            self.dir = 1
            self.facing = 1
            self.base_y = self.ch.rng.uniform(float(self.ch.top + 1), float(max(self.ch.top + 3, self.ch.seabed_y - 10)))

    def draw(self, frame: Frame) -> None:
        ix, iy = int(round(self.x)), int(round(self.y))
        draw_art(frame, SQUID_ART, ix, iy, self.style, self.facing)
        # Trailing tentacle wisps behind the body.
        behind = ix - 2 if self.facing > 0 else ix + 8
        for k in range(3):
            wiggle = int(round(math.sin(self.age * 5.0 + self.phase + k) * 1.2))
            frame.put(behind + (-k if self.facing > 0 else k), iy + 2 + wiggle, "~", SKY if k else self.style)
            frame.put(behind + (-k * 2 if self.facing > 0 else k * 2), iy + 3 - wiggle, ".", DIM)
        # A gentle glowing eye.
        eye_x = ix + (5 if self.facing > 0 else 2)
        frame.put(eye_x, iy + 2, "o", WHITE)


class Anglerfish:
    def __init__(self, ch: "DeepSeaChannel") -> None:
        rng = ch.rng
        self.ch = ch
        self.dir = rng.choice((-1, 1))
        self.facing = self.dir
        self.x = rng.uniform(6.0, max(8.0, ch.w - 22.0))
        lo = float(ch.top + 2)
        hi = float(max(lo + 2.0, ch.seabed_y - 9.0))
        self.base_y = rng.uniform(lo, hi)
        self.y = self.base_y
        self.speed = rng.uniform(2.6, 4.2)
        self.phase = rng.uniform(0.0, 6.28)
        self.age = 0.0
        self.lure_x = self.x
        self.lure_y = self.y
        self.body_style = rng.choice((SKY, BLUE, DIM, CYAN))

    def _update_lure(self) -> None:
        ix, iy = int(round(self.x)), int(round(self.y))
        sway = int(round(math.sin(self.age * 1.9 + self.phase) * 1.4))
        self.lure_x = float(ix + (14 if self.dir > 0 else 1))
        self.lure_y = float(iy - 2 + sway)

    def update(self, dt: float) -> None:
        self.age += dt
        self.x += self.dir * self.speed * dt
        if self.x < 3:
            self.dir = 1
            self.facing = 1
        elif self.x > max(4.0, self.ch.w - 19):
            self.dir = -1
            self.facing = -1
        self.y = self.base_y + math.sin(self.age * 0.8 + self.phase) * 1.2
        self._update_lure()

    def draw(self, frame: Frame) -> None:
        ix, iy = int(round(self.x)), int(round(self.y))
        # Stalk and glowing lure first, so the fish body sits in front.
        lx, ly = int(round(self.lure_x)), int(round(self.lure_y))
        start_x = ix + (11 if self.dir > 0 else 4)
        for k in range(1, 4):
            sx = start_x + (self.dir * k)
            sy = iy - 1 - (k // 2)
            frame.put(sx, sy, "·", DIM if k < 3 else SKY)
            frame.put(sx, sy - 1 if k == 2 else sy, "|" if k == 2 else "·", DIM)
        draw_art(frame, ANGLER_ART, ix, iy, self.body_style, self.facing)
        # Teeth and eye.
        frame.put(ix + (8 if self.dir > 0 else 7), iy + 3, "v" if self.dir > 0 else "v", WHITE)
        frame.put(ix + (5 if self.dir > 0 else 10), iy + 2, "o", WHITE)
        pulse = math.sin(self.age * 2.6 + self.phase)
        frame.put(lx, ly, "●" if pulse > -0.2 else "◉", YELLOW if pulse > -0.6 else WHITE)
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            if pulse > -0.35:
                frame.put(lx + dx, ly + dy, "·", YELLOW if (dx + dy) % 2 else SKY)


class Bubble:
    __slots__ = ("x", "y", "vy", "drift", "phase", "glyph", "style", "size")

    def __init__(self, ch: "DeepSeaChannel", x: Optional[float] = None, y: Optional[float] = None) -> None:
        rng = ch.rng
        self.x = x if x is not None else rng.uniform(1.0, max(2.0, float(ch.w - 2)))
        self.y = y if y is not None else rng.uniform(float(ch.top), float(ch.seabed_y))
        self.vy = rng.uniform(5.0, 13.0)
        self.drift = rng.uniform(-1.8, 1.8)
        self.phase = rng.uniform(0.0, 6.28)
        self.glyph = rng.choice(("o", "O", "°", "•", "o"))
        self.style = rng.choice((WHITE, CYAN, SKY, BLUE))
        self.size = 1

    def update(self, ch: "DeepSeaChannel", dt: float) -> None:
        self.y -= self.vy * dt
        self.x += (self.drift + math.sin(ch.time * 2.0 + self.phase) * 1.4) * dt
        if self.x < 0:
            self.x = float(max(0, ch.w - 1))
        elif self.x > ch.w:
            self.x = 0.0
        if self.y < ch.top - 1:
            self.x = ch.rng.uniform(1.0, max(2.0, float(ch.w - 2)))
            self.y = float(ch.seabed_y - 1)
            self.vy = ch.rng.uniform(5.0, 13.0)


class CurrentParticle:
    __slots__ = ("x", "y", "vx", "glyph", "style", "phase")

    def __init__(self, ch: "DeepSeaChannel") -> None:
        rng = ch.rng
        self.x = rng.uniform(0.0, max(1.0, float(ch.w)))
        lo = float(ch.top + 1)
        hi = float(max(lo + 1.0, ch.seabed_y - 1))
        self.y = rng.uniform(lo, hi)
        self.vx = rng.choice((-1, 1)) * rng.uniform(4.0, 11.0)
        self.glyph = rng.choice(("·", "~", "-", "·", "•"))
        self.style = rng.choice((DIM, SKY, BLUE, CYAN))
        self.phase = rng.uniform(0.0, 6.28)

    def update(self, ch: "DeepSeaChannel", dt: float) -> None:
        self.x += self.vx * dt
        if self.x < -1:
            self.x = float(ch.w + 1)
        elif self.x > ch.w + 1:
            self.x = -1.0


class DeepSeaChannel(BaseChannel):
    id = "deepsea"
    number = NUMBER
    name = NAME
    tagline = TAGLINE

    def _init_scene(self) -> None:
        self.jellyfish: List[Jellyfish] = []
        self.squids: List[Squid] = []
        self.anglerfish: List[Anglerfish] = []
        self.bubbles: List[Bubble] = []
        self.currents: List[CurrentParticle] = []
        self.kelp: List[Dict[str, Any]] = []
        self.rocks: List[Dict[str, Any]] = []
        self.vents: List[Dict[str, Any]] = []
        self.plankton: List[Dict[str, Any]] = []
        self._rebuild_layout()
        for _ in range(max(3, min(7, self.w // 20 + 1))):
            self.jellyfish.append(Jellyfish(self))
        for _ in range(max(2, min(4, self.w // 40 + 1))):
            self.squids.append(Squid(self))
        for i in range(max(1, min(2, self.w // 70 + 1))):
            self.anglerfish.append(Anglerfish(self))
        for _ in range(max(14, min(60, self.w // 2))):
            self.bubbles.append(Bubble(self))
        for _ in range(max(16, min(70, self.w // 2))):
            self.currents.append(CurrentParticle(self))
        self._bubble_timer = 0.0

    def _rebuild_layout(self) -> None:
        w, h = self.w, self.h
        rng = self.rng
        self.top = 2 if h >= 10 else 0
        self.seabed_y = max(self.top + 2, min(h - 1, h - 4 if h >= 8 else h - 2))
        self.kelp = []
        for i in range(max(2, min(7, w // 20))):
            kx = rng.randint(1, max(1, w - 2))
            max_h = max(2, self.seabed_y - self.top - 2)
            self.kelp.append(
                {
                    "x": kx,
                    "height": rng.randint(min(3, max_h), max(3, min(max_h, 11))),
                    "phase": rng.uniform(0.0, 6.28),
                    "style": rng.choice((GREEN, CYAN, DIM)),
                }
            )
        self.rocks = []
        rock_count = max(1, min(5, w // 28))
        for i in range(rock_count):
            rw = rng.randint(4, max(4, min(12, w // 8)))
            rx = rng.randint(0, max(0, w - rw))
            rh = rng.randint(1, max(1, min(4, self.seabed_y - self.top - 2)))
            self.rocks.append({"x": rx, "w": rw, "h": rh, "style": rng.choice((DIM, BLUE, SKY))})
        self.vents = []
        vent_count = max(1, min(4, w // 34))
        for i in range(vent_count):
            vx = rng.randint(2, max(2, w - 3))
            self.vents.append(
                {
                    "x": vx,
                    "h": rng.randint(2, max(2, min(4, self.seabed_y - self.top - 3))),
                    "phase": rng.uniform(0.0, 6.28),
                    "emit": rng.uniform(0.2, 1.2),
                }
            )
        self.plankton = []
        for _ in range(max(10, min(45, (w * max(1, self.seabed_y - self.top)) // 90))):
            self.plankton.append(
                {
                    "x": rng.randrange(0, max(1, w)),
                    "y": rng.randrange(self.top, max(self.top + 1, self.seabed_y)),
                    "phase": rng.uniform(0.0, 6.28),
                    "style": rng.choice((CYAN, SKY, GREEN, WHITE)),
                }
            )

    def _resize_scene(self) -> None:
        w, h = self.w, self.h
        self._rebuild_layout()
        for jelly in self.jellyfish:
            jelly.base_y = max(float(self.top + 1), min(float(max(self.top + 3, self.seabed_y - 8)), jelly.base_y))
            jelly.x = max(-8.0, min(float(w + 1), jelly.x))
        for squid in self.squids:
            squid.base_y = max(float(self.top + 1), min(float(max(self.top + 3, self.seabed_y - 10)), squid.base_y))
            squid.x = max(-8.0, min(float(w + 1), squid.x))
        for fish in self.anglerfish:
            fish.base_y = max(float(self.top + 2), min(float(max(self.top + 4, self.seabed_y - 9)), fish.base_y))
            fish.x = max(3.0, min(float(max(4, w - 19)), fish.x))
            fish._update_lure()
        for bubble in self.bubbles:
            bubble.x = max(0.0, min(float(max(0, w - 1)), bubble.x))
            bubble.y = max(float(self.top), min(float(self.seabed_y), bubble.y))
        for particle in self.currents:
            particle.x = max(0.0, min(float(w), particle.x))
            particle.y = max(float(self.top), min(float(max(self.top + 1, self.seabed_y - 1)), particle.y))

    def _update_scene(self, dt: float) -> None:
        for jelly in self.jellyfish:
            jelly.update(dt)
        for squid in self.squids:
            squid.update(dt)
        for fish in self.anglerfish:
            fish.update(dt)
        for bubble in self.bubbles:
            bubble.update(self, dt)
        for particle in self.currents:
            particle.update(self, dt)
        # Vents release extra bubbles at a gentle pace.
        self._bubble_timer -= dt
        if self._bubble_timer <= 0 and self.vents:
            self._bubble_timer = self.rng.uniform(0.5, 1.4)
            vent = self.rng.choice(self.vents)
            if len(self.bubbles) < max(20, min(90, self.w)):
                self.bubbles.append(
                    Bubble(self, x=float(vent["x"]) + self.rng.uniform(-1.0, 1.0), y=float(self.seabed_y - vent["h"]))
                )

    def _draw_background(self, frame: Frame) -> None:
        w, h = frame.w, frame.h
        # Faint surface light rays.
        for i in range(max(2, w // 24)):
            sx = (i * 41 + 11) % max(1, w)
            for k in range(0, max(1, self.seabed_y - self.top - 2), 2):
                px = (sx - k) % max(1, w)
                if math.sin(self.time * 0.35 + i * 1.4 + k * 0.18) > -0.2:
                    frame.put(px, self.top + k, "·", DIM if k % 4 else SKY)
        # Bioluminescent plankton twinkles slowly.
        for p in self.plankton:
            if math.sin(self.time * 1.2 + p["phase"]) > 0.35:
                frame.put(p["x"], p["y"], "·" if p["style"] != WHITE else "•", p["style"])
        # Sparse water texture.
        for y in range(self.top, self.seabed_y):
            if (y - self.top) % 4 == 0:
                for x in range((y * 3) % 11, w, 13):
                    frame.put(x, y, ".", DIM)

    def _draw_seabed(self, frame: Frame) -> None:
        w, h = frame.w, frame.h
        sy = self.seabed_y
        for x in range(w):
            wave = int(round(1.0 * math.sin(x * 0.17 + self.time * 0.25)))
            gy = min(h - 1, sy + max(0, wave // 2))
            frame.put(x, gy, "▁" if (x // 3) % 2 else "_", SKY if (x + gy) % 4 else DIM)
            for yy in range(gy + 1, h):
                ch = "░" if (x * 5 + yy) % 4 else "."
                frame.put(x, yy, ch, DIM if (x + yy) % 3 else SKY)
            for k in range(max(1, (x // 9) % 2 + 1)):
                if gy - k > self.top:
                    frame.put(x, gy - k, "▒" if k == 1 else "░", DIM)
        # Rocks half buried in the sand.
        for rock in self.rocks:
            rx, rw, rh, style = rock["x"], rock["w"], rock["h"], rock["style"]
            for dy in range(rh):
                yy = sy - rh + 1 + dy
                inset = max(0, (rh - dy - 1) // 2)
                for dx in range(inset, max(inset + 1, rw - inset)):
                    glyph = "█" if dy == rh - 1 else ("▓" if (dx + dy) % 3 else "▒")
                    frame.put(rx + dx, yy, glyph, style if (dx + dy) % 2 else DIM)
        # Hydrothermal vents with warm glowing mouths.
        for vent in self.vents:
            vx, vh = vent["x"], vent["h"]
            for k in range(vh):
                yy = sy - k
                frame.put(vx, yy, "█" if k % 2 else "▓", BROWN if k % 2 else DIM)
                frame.put(vx + 1, yy, "▒" if k < vh - 1 else "▓", DIM)
            glow = math.sin(self.time * 1.8 + vent["phase"])
            frame.put(vx, sy - vh, "●" if glow > 0 else "○", YELLOW if glow > 0 else BROWN)
        # Swaying kelp.
        for kelp in self.kelp:
            kx, height, phase, style = kelp["x"], kelp["height"], kelp["phase"], kelp["style"]
            for k in range(height):
                yy = sy - k
                sway = int(round(math.sin(self.time * 0.9 + phase + k * 0.35) * (k / max(1, height)) * 2.0))
                xx = kx + sway
                glyph = "|" if k % 2 == 0 else ("/" if int(self.time * 0.9 + phase + k * 0.35) % 2 else "\\")
                frame.put(xx, yy, glyph, style)
                if k % 3 == 1:
                    frame.put(xx + 1, yy, "(", GREEN)
                    frame.put(xx - 1, yy, ")", DIM)

    def _draw_scene(self, frame: Frame) -> None:
        self._draw_background(frame)
        self._draw_seabed(frame)
        # Current particles and bubbles behind the animals.
        for particle in self.currents:
            frame.put(int(round(particle.x)), int(round(particle.y)), particle.glyph, particle.style)
        for fish in self.anglerfish:
            fish.draw(frame)
        for squid in self.squids:
            squid.draw(frame)
        for jelly in self.jellyfish:
            jelly.draw(frame)
        for bubble in self.bubbles:
            frame.put(int(round(bubble.x)), int(round(bubble.y)), bubble.glyph, bubble.style)
        # Extra drifting bubbles from the vents make the scene feel alive.
        for vent in self.vents:
            vx = vent["x"]
            for k in range(2):
                phase = (self.time * 0.7 + vent["phase"] + k * 0.5) % 1.0
                by = self.seabed_y - vent["h"] - int(phase * max(3, self.seabed_y - self.top - 4))
                bx = vx + int(round(math.sin(self.time * 2.0 + k * 2.1 + vent["phase"]) * 1.5))
                frame.put(bx, by, "o", SKY if k else WHITE)


def create(
    width: int,
    height: int,
    ascii_only: bool = False,
    rng: Optional[random.Random] = None,
    ui_visible: bool = True,
) -> DeepSeaChannel:
    return DeepSeaChannel(width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible)

"""Channel 16: Duck Pond.

A quiet pond with paddling ducks and trailing ducklings, frogs on lily pads,
darting dragonflies, fish below the surface, swaying reeds, and expanding
ripples on the water.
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
    ORANGE,
    PINK,
    SKY,
    WHITE,
    YELLOW,
)
from sprites import draw_art

NAME = "Duck Pond"
NUMBER = 16
TAGLINE = "Ducks, ducklings, frogs, lily pads, dragonflies, fish, and water ripples."

DUCK_ART = (
    "    __     ",
    "  _/ o\\__  ",
    " /       \\_",
    "(___      >",
    "    \\___/  ",
)
DUCKLING_ART = (
    "  __   ",
    " (o )_ ",
    "  ~~~  ",
)
FROG_ART = (
    " (o.o) ",
    " /   \\ ",
    " \\___/ ",
)


class Duck:
    def __init__(self, ch: "DuckPondChannel", index: int = 0) -> None:
        rng = ch.rng
        self.ch = ch
        self.dir = rng.choice((-1, 1))
        self.facing = self.dir
        self.x = rng.uniform(4.0, max(5.0, ch.w - 16.0))
        self.base_y = float(rng.randint(ch.water_top, max(ch.water_top, ch.water_bottom - 4)))
        self.y = self.base_y
        self.speed = rng.uniform(4.0, 7.5)
        self.style = rng.choice((WHITE, BROWN, YELLOW, WHITE))
        self.head_style = rng.choice((GREEN, CYAN, BLUE, WHITE))
        self.phase = rng.uniform(0.0, 6.28)
        self.age = 0.0
        self.wake_timer = rng.uniform(0.3, 1.2)
        self.ducklings: List[Duckling] = []
        for k in range(rng.randint(2, 4)):
            self.ducklings.append(Duckling(ch, self, k))

    def wrap(self) -> None:
        if self.dir > 0 and self.x > self.ch.w + 2:
            self.x = -12.0
        elif self.dir < 0 and self.x < -13:
            self.x = float(self.ch.w + 1)

    def update(self, dt: float) -> None:
        self.age += dt
        self.x += self.dir * self.speed * dt
        self.y = self.base_y + math.sin(self.age * 1.8 + self.phase) * 0.9
        self.y = max(float(self.ch.water_top), min(float(max(self.ch.water_top, self.ch.water_bottom - 3)), self.y))
        self.wrap()
        self.wake_timer -= dt
        if self.wake_timer <= 0:
            self.wake_timer = self.ch.rng.uniform(0.8, 2.0)
            self.ch.add_ripple(self.x + (4 if self.dir > 0 else 6), self.y + 3, radius=3, life=1.6, style=SKY)
        for duckling in self.ducklings:
            duckling.update(dt)

    def draw(self, frame: Frame) -> None:
        ix, iy = int(round(self.x)), int(round(self.y))
        draw_art(frame, DUCK_ART, ix, iy, self.style, self.facing)
        # Mallard head colour, eye and bill.
        hx = ix + (6 if self.facing > 0 else 4)
        frame.put(hx, iy + 1, "o", self.head_style)
        frame.put(hx, iy + 1, "●" if not frame.ascii_only else "o", self.head_style)
        frame.put(hx + (1 if self.facing > 0 else -1), iy + 2, ">", ORANGE)
        frame.put(ix + (3 if self.facing > 0 else 7), iy + 2, "·", WHITE)
        # Trailing wake.
        for k in range(3):
            wx = ix - (k * 3 + 2) if self.facing > 0 else ix + 11 + k * 3
            frame.put(wx, iy + 4, "~", SKY if k % 2 else DIM)


class Duckling:
    def __init__(self, ch: "DuckPondChannel", mother: Duck, index: int) -> None:
        self.ch = ch
        self.mother = mother
        self.index = index
        self.x = mother.x - mother.dir * (10.0 + index * 6.0)
        self.base_y = mother.base_y + (index % 2) * 1.0
        self.y = self.base_y
        self.facing = mother.dir
        self.style = YELLOW if index % 2 == 0 else WHITE
        self.phase = ch.rng.uniform(0.0, 6.28)
        self.age = 0.0

    def update(self, dt: float) -> None:
        self.age += dt
        self.facing = self.mother.dir
        target_x = self.mother.x - self.mother.dir * (9.0 + self.index * 5.0)
        target_y = self.mother.base_y + (self.index % 2) * 1.0
        follow = min(1.0, dt * 5.5)
        self.x += (target_x - self.x) * follow
        self.base_y += (target_y - self.base_y) * follow
        self.y = self.base_y + math.sin(self.age * 2.1 + self.phase) * 0.8

    def draw(self, frame: Frame) -> None:
        ix, iy = int(round(self.x)), int(round(self.y))
        draw_art(frame, DUCKLING_ART, ix, iy, self.style, self.facing)


class PondFrog:
    def __init__(self, ch: "DuckPondChannel", x: float, y: float) -> None:
        rng = ch.rng
        self.ch = ch
        self.x = float(x)
        self.y = float(y)
        self.from_x = self.x
        self.from_y = self.y
        self.to_x = self.x
        self.to_y = self.y
        self.state = "sit"
        self.timer = rng.uniform(2.0, 6.0)
        self.hop_t = 0.0
        self.duration = 0.5
        self.style = rng.choice((GREEN, YELLOW, GREEN, CYAN))
        self.phase = rng.uniform(0.0, 6.28)
        self.age = 0.0

    def start_hop(self) -> None:
        pads = self.ch.lily_pads
        if pads and self.ch.rng.random() < 0.75:
            pad = self.ch.rng.choice(pads)
            self.to_x = float(pad["x"])
            self.to_y = float(pad["y"])
        else:
            self.to_x = max(2.0, min(float(max(2, self.ch.w - 9)), self.x + self.ch.rng.uniform(-10.0, 10.0)))
            self.to_y = float(self.ch.rng.randint(self.ch.water_top, max(self.ch.water_top, self.ch.water_bottom - 3)))
        self.from_x, self.from_y = self.x, self.y
        self.state = "hop"
        self.hop_t = 0.0
        self.duration = self.ch.rng.uniform(0.45, 0.75)

    def update(self, dt: float) -> None:
        self.age += dt
        self.phase += dt
        if self.state == "hop":
            self.hop_t += dt / max(0.1, self.duration)
            if self.hop_t >= 1.0:
                self.x, self.y = self.to_x, self.to_y
                self.state = "sit"
                self.timer = self.ch.rng.uniform(2.0, 6.0)
                self.ch.add_ripple(self.x + 3, self.y + 2, radius=2, life=1.2, style=SKY)
            return
        self.timer -= dt
        if self.timer <= 0:
            self.start_hop()

    def draw(self, frame: Frame) -> None:
        if self.state == "hop":
            t = max(0.0, min(1.0, self.hop_t))
            progress = t * t * (3.0 - 2.0 * t)
            x = self.from_x + (self.to_x - self.from_x) * progress
            y = self.from_y + (self.to_y - self.from_y) * progress - math.sin(math.pi * t) * 2.5
        else:
            x, y = self.x, self.y
        draw_art(frame, FROG_ART, int(round(x)), int(round(y)), self.style, 1)
        if self.state == "sit" and int(self.age * 1.2) % 6 == 0:
            frame.put(int(round(x)) + 7, int(round(y)), "♪", CYAN)


class Dragonfly:
    def __init__(self, ch: "DuckPondChannel") -> None:
        rng = ch.rng
        self.ch = ch
        self.base_x = rng.uniform(4.0, max(5.0, ch.w - 10.0))
        self.base_y = rng.uniform(float(ch.top + 1), float(max(ch.top + 2, ch.water_top - 1)))
        self.x = self.base_x
        self.y = self.base_y
        self.target_x = self.x
        self.target_y = self.y
        self.timer = rng.uniform(0.0, 1.0)
        self.style = rng.choice((CYAN, BLUE, YELLOW, WHITE, PINK))
        self.phase = rng.uniform(0.0, 6.28)
        self.age = 0.0

    def _pick_target(self) -> None:
        rng = self.ch.rng
        self.target_x = max(2.0, min(float(max(2, self.ch.w - 5)), self.base_x + rng.uniform(-14.0, 14.0)))
        self.target_y = max(float(self.ch.top + 1), min(float(max(self.ch.top + 2, self.ch.water_top - 1)), self.base_y + rng.uniform(-3.0, 3.0)))
        self.timer = rng.uniform(0.35, 1.1)

    def update(self, dt: float) -> None:
        self.age += dt
        self.timer -= dt
        if self.timer <= 0:
            self._pick_target()
        dx = self.target_x - self.x
        dy = self.target_y - self.y
        follow = min(1.0, dt * 7.0)
        self.x += dx * follow
        self.y += dy * follow

    def draw(self, frame: Frame) -> None:
        ix, iy = int(round(self.x)), int(round(self.y))
        flap = int(self.age * 16.0 + self.phase) % 2 == 0
        frame.put(ix, iy, "o", self.style)
        frame.put(ix + 1, iy, "-", self.style)
        frame.put(ix + 2, iy, "-", self.style)
        frame.put(ix + 3, iy, "·", self.style)
        if flap:
            frame.put(ix + 1, iy - 1, "/", SKY)
            frame.put(ix + 2, iy - 1, "\\", SKY)
        else:
            frame.put(ix + 1, iy + 1, "\\", SKY)
            frame.put(ix + 2, iy + 1, "/", SKY)
        frame.put(ix - 1, iy, "·", DIM)


class PondFish:
    def __init__(self, ch: "DuckPondChannel") -> None:
        rng = ch.rng
        self.ch = ch
        self.dir = rng.choice((-1, 1))
        self.facing = self.dir
        self.x = rng.uniform(0.0, max(1.0, ch.w - 6.0))
        self.base_y = float(rng.randint(min(ch.water_bottom - 1, ch.water_top + 3), max(ch.water_top + 3, ch.water_bottom - 1)))
        self.y = self.base_y
        self.speed = rng.uniform(5.0, 9.0)
        self.style = rng.choice((DIM, SKY, CYAN, ORANGE, WHITE))
        self.phase = rng.uniform(0.0, 6.28)
        self.age = 0.0
        self.surface_timer = rng.uniform(3.0, 9.0)

    def update(self, dt: float) -> None:
        self.age += dt
        self.x += self.dir * self.speed * dt
        self.y = self.base_y + math.sin(self.age * 1.4 + self.phase) * 0.8
        if self.dir > 0 and self.x > self.ch.w + 2:
            self.x = -4.0
        elif self.dir < 0 and self.x < -5:
            self.x = float(self.ch.w + 1)
        self.surface_timer -= dt
        if self.surface_timer <= 0:
            self.surface_timer = self.ch.rng.uniform(3.0, 8.0)
            self.ch.add_ripple(self.x + 1, float(self.ch.water_top + 1), radius=2, life=1.1, style=CYAN)

    def draw(self, frame: Frame) -> None:
        ix, iy = int(round(self.x)), int(round(self.y))
        if self.facing > 0:
            frame.text(ix, iy, "><>", self.style)
            frame.put(ix, iy, ">", self.style)
        else:
            frame.text(ix, iy, "<><", self.style)
        frame.put(ix + 1, iy - 1, "·", self.style)


class DuckPondChannel(BaseChannel):
    id = "duckpond"
    number = NUMBER
    name = NAME
    tagline = TAGLINE

    def _init_scene(self) -> None:
        self.ducks: List[Duck] = []
        self.ducklings: List[Duckling] = []
        self.frogs: List[PondFrog] = []
        self.dragonflies: List[Dragonfly] = []
        self.fish: List[PondFish] = []
        self.lily_pads: List[Dict[str, Any]] = []
        self.ripples: List[Dict[str, Any]] = []
        self.reeds: List[Dict[str, Any]] = []
        self.clouds: List[Dict[str, Any]] = []
        self._rebuild_layout()
        for i in range(max(2, min(4, self.w // 42 + 1))):
            duck = Duck(self, i)
            self.ducks.append(duck)
            self.ducklings.extend(duck.ducklings)
        for _ in range(max(2, min(4, self.w // 40 + 1))):
            self.dragonflies.append(Dragonfly(self))
        for _ in range(max(3, min(7, self.w // 24 + 1))):
            self.fish.append(PondFish(self))
        self._ripple_timer = self.rng.uniform(0.5, 1.8)

    def _rebuild_layout(self) -> None:
        w, h = self.w, self.h
        rng = self.rng
        self.top = 2 if h >= 10 else 0
        self.ground_y = max(self.top + 3, min(h - 1, h - 2 if h >= 8 else h - 1))
        self.water_top = max(self.top + 2, min(self.ground_y - 3, int(h * 0.34))) if h >= 10 else max(self.top, self.ground_y - 2)
        self.water_bottom = max(self.water_top + 2, self.ground_y - 2)
        self.water_bottom = min(self.water_bottom, max(self.water_top + 1, self.ground_y))
        # Lily pads scattered through the pond.
        self.lily_pads = []
        if w >= 18 and self.water_bottom > self.water_top:
            for i in range(max(2, min(6, w // 24 + 1))):
                px = rng.randint(2, max(2, w - 8))
                py = rng.randint(self.water_top + 1, max(self.water_top + 1, self.water_bottom - 2))
                self.lily_pads.append(
                    {
                        "x": px,
                        "y": py,
                        "phase": rng.uniform(0.0, 6.28),
                        "flower": rng.random() < 0.55,
                        "style": rng.choice((GREEN, CYAN, GREEN)),
                    }
                )
        # Reeds along the banks.
        self.reeds = []
        for i in range(max(2, min(8, w // 16))):
            side = i % 2
            rx = rng.randint(0, max(0, min(6, w // 6))) if side == 0 else rng.randint(max(0, w - min(7, w // 6)), max(0, w - 1))
            base = self.ground_y if side else self.water_top + 3
            self.reeds.append(
                {
                    "x": rx,
                    "base": min(max(self.top, base), self.ground_y),
                    "height": rng.randint(3, max(3, min(8, self.ground_y - self.top))),
                    "phase": rng.uniform(0.0, 6.28),
                    "style": rng.choice((GREEN, BROWN, CYAN)),
                }
            )
        self.clouds = []
        for _ in range(max(2, min(4, w // 40 + 1))):
            self.clouds.append(
                {
                    "x": rng.uniform(0.0, max(1.0, float(w))),
                    "y": rng.uniform(float(self.top), float(max(self.top + 1, self.water_top - 2))),
                    "w": rng.randint(4, 8),
                    "speed": rng.uniform(1.0, 2.4),
                }
            )
        # Frogs sit on lily pads when available.
        self.frogs = []
        if self.lily_pads:
            for pad in self.lily_pads[: max(1, min(3, len(self.lily_pads)))]:
                self.frogs.append(PondFrog(self, pad["x"], pad["y"]))

    def _resize_scene(self) -> None:
        w, h = self.w, self.h
        self._rebuild_layout()
        for duck in self.ducks:
            duck.base_y = max(float(self.water_top), min(float(max(self.water_top, self.water_bottom - 3)), duck.base_y))
            duck.x = max(-13.0, min(float(w + 2), duck.x))
            for duckling in duck.ducklings:
                duckling.base_y = max(float(self.water_top), min(float(max(self.water_top, self.water_bottom - 2)), duckling.base_y))
        for fish in self.fish:
            fish.base_y = max(float(self.water_top + 2), min(float(max(self.water_top + 3, self.water_bottom - 1)), fish.base_y))
            fish.x = max(-5.0, min(float(w + 1), fish.x))
        for fly in self.dragonflies:
            fly.base_x = max(3.0, min(float(max(3, w - 8)), fly.base_x))
            fly.base_y = max(float(self.top + 1), min(float(max(self.top + 2, self.water_top - 1)), fly.base_y))
            fly.x = max(2.0, min(float(w - 5), fly.x))
            fly.y = max(float(self.top + 1), min(float(max(self.top + 2, self.water_top - 1)), fly.y))
        for frog in self.frogs:
            frog.x = max(2.0, min(float(max(2, w - 9)), frog.x))
            frog.y = max(float(self.water_top), min(float(self.water_bottom), frog.y))
        for ripple in self.ripples:
            ripple["max_radius"] = max(1, min(ripple["max_radius"], max(1, w // 4)))
        for cloud in self.clouds:
            cloud["x"] = cloud["x"] % max(1.0, float(w + 9))

    def add_ripple(self, x: float, y: float, radius: int = 3, life: float = 1.5, style: int = SKY) -> None:
        if len(self.ripples) >= 28:
            self.ripples.pop(0)
        self.ripples.append(
            {
                "x": float(x),
                "y": float(y),
                "age": 0.0,
                "life": max(0.2, float(life)),
                "max_radius": max(1, int(radius)),
                "radius": 0.0,
                "style": style,
            }
        )

    def _update_scene(self, dt: float) -> None:
        for duck in self.ducks:
            duck.update(dt)
        for frog in self.frogs:
            frog.update(dt)
        for fly in self.dragonflies:
            fly.update(dt)
        for fish in self.fish:
            fish.update(dt)
        self._ripple_timer -= dt
        if self._ripple_timer <= 0:
            self._ripple_timer = self.rng.uniform(0.8, 2.4)
            self.add_ripple(
                self.rng.uniform(2.0, max(3.0, float(self.w - 4))),
                float(self.rng.randint(self.water_top + 1, max(self.water_top + 1, self.water_bottom - 1))),
                radius=self.rng.randint(2, 4),
                life=self.rng.uniform(1.0, 2.0),
                style=self.rng.choice((SKY, CYAN, WHITE)),
            )
        for ripple in self.ripples:
            ripple["age"] += dt
            ripple["radius"] = (ripple["age"] / ripple["life"]) * ripple["max_radius"]
        self.ripples = [r for r in self.ripples if r["age"] < r["life"]]
        for cloud in self.clouds:
            cloud["x"] += cloud["speed"] * dt
            if cloud["x"] > self.w + 9:
                cloud["x"] = -float(cloud["w"])
                cloud["y"] = self.rng.uniform(float(self.top), float(max(self.top + 1, self.water_top - 2)))

    def _draw_sky(self, frame: Frame) -> None:
        w, h = frame.w, frame.h
        if w >= 28 and self.water_top - self.top >= 3:
            frame.put(w - 7, self.top + 1, "☼" if not frame.ascii_only else "*", YELLOW)
            for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
                frame.put(w - 7 + dx * 2, self.top + 1 + dy, "·", YELLOW)
        for cloud in self.clouds:
            cx, cy, cw = int(round(cloud["x"])), int(round(cloud["y"])), cloud["w"]
            frame.text(cx, cy, "( " + "·" * max(1, cw - 4) + " )", WHITE if cw % 2 else SKY)
            frame.text(cx + 1, cy + 1, "`" + "-" * max(1, cw - 4) + "'", SKY if cw % 2 else WHITE)
        # Distant green bank and willow fronds.
        bank_y = max(self.top, self.water_top - 1)
        for x in range(w):
            hill = int(round(1.2 * math.sin(x * 0.09 + 0.8)))
            yy = max(self.top, bank_y - 1 - max(0, hill))
            frame.put(x, yy, "▓" if (x // 3) % 2 else "▒", GREEN if x % 4 else DIM)
            if x % 17 == 0:
                for k in range(2):
                    sway = int(round(math.sin(self.time * 0.8 + x) * 1.2))
                    frame.put(x + sway, yy - 1 - k, "|", GREEN)
                    frame.put(x + sway + 1, yy - 1 - k, "(", DIM)

    def _draw_water(self, frame: Frame) -> None:
        w, h = frame.w, frame.h
        top, bottom = self.water_top, self.water_bottom
        for y in range(top, min(h, bottom + 1)):
            depth = y - top
            for x in range(w):
                phase = self.time * 1.3 + x * 0.31 + y * 0.7
                if y == top:
                    glyph = "~" if int(phase * 1.2) % 3 else "-"
                    style = SKY if (x // 2) % 2 else CYAN
                elif (x + int(phase) + depth * 3) % 7 == 0:
                    glyph, style = "~", DIM if depth % 2 else SKY
                elif (x * 3 + y * 2 + int(self.time * 2)) % 11 == 0:
                    glyph, style = "-", DIM
                else:
                    glyph, style = " ", DEFAULT
                if glyph != " ":
                    frame.put(x, y, glyph, style)
        # Lily pads bob gently on the water.
        for pad in self.lily_pads:
            px = pad["x"]
            bob = int(round(math.sin(self.time * 1.2 + pad["phase"]) * 0.8))
            py = min(h - 1, pad["y"] + bob)
            frame.text(px, py, "(___)", pad["style"])
            frame.text(px - 1, py + 1, "~", SKY)
            frame.text(px + 4, py + 1, "~", SKY)
            if pad["flower"]:
                frame.put(px + 2, py - 1, "*", PINK if int(self.time + px) % 2 else WHITE)
                frame.put(px + 2, py - 2 if py - 2 > top else py - 1, "o", YELLOW)
        # Reeds at the edges.
        for reed in self.reeds:
            rx, base, height, phase, style = reed["x"], reed["base"], reed["height"], reed["phase"], reed["style"]
            for k in range(height):
                yy = base - k
                if yy < 0:
                    continue
                sway = int(round(math.sin(self.time * 1.0 + phase + k * 0.35) * (k / max(1, height)) * 1.8))
                frame.put(rx + sway, yy, "|" if k % 2 == 0 else "/", style)
                if k == height - 1:
                    frame.put(rx + sway, yy - 1 if yy - 1 >= 0 else yy, "#", BROWN)
        # Expanding ripples.
        for ripple in self.ripples:
            radius = ripple["radius"]
            style = ripple["style"] if ripple["age"] < ripple["life"] * 0.65 else DIM
            rx, ry = int(round(ripple["x"])), int(round(ripple["y"]))
            r = int(round(radius))
            if r < 1:
                frame.put(rx, ry, "·", style)
                continue
            for dx, dy, glyph in ((-r, 0, "("), (r, 0, ")"), (-r + 1, -1, "·"), (r - 1, -1, "·"), (-r + 1, 1, "·"), (r - 1, 1, "·")):
                frame.put(rx + dx, ry + dy, glyph, style)
        # Reeds in the foreground after the water.
        for y in range(max(top, bottom + 1), h):
            for x in range(w):
                if (x + y * 2) % 5 == 0:
                    frame.put(x, y, "·" if y % 2 else "░", DIM)
        # Bottom grassy bank.
        bank = min(h - 1, max(bottom + 1, self.ground_y - 1))
        if bank > top:
            for x in range(w):
                wave = int(round(0.8 * math.sin(x * 0.35 + self.time * 1.1)))
                frame.put(x, bank, "▓" if (x + wave) % 3 else "▒", GREEN if x % 4 else DIM)
                for y in range(bank + 1, h):
                    frame.put(x, y, "░" if (x * 3 + y) % 4 else "·", DIM if (x + y) % 2 else GREEN)
            if w >= 20:
                for i in range(0, w, 13):
                    sway = int(round(math.sin(self.time * 0.9 + i * 0.4)))
                    frame.put(i + sway, bank - 1, "(", GREEN)
                    frame.put(i + sway + 1, bank - 1, ")", GREEN)
                    frame.put(i + sway, bank - 2 if bank - 2 > top else bank - 1, "*", PINK if i % 2 else YELLOW)

    def _draw_scene(self, frame: Frame) -> None:
        self._draw_sky(frame)
        self._draw_water(frame)
        for fish in self.fish:
            fish.draw(frame)
        for frog in self.frogs:
            frog.draw(frame)
        for duck in self.ducks:
            duck.draw(frame)
            for duckling in duck.ducklings:
                duckling.draw(frame)
        for fly in self.dragonflies:
            fly.draw(frame)


def create(
    width: int,
    height: int,
    ascii_only: bool = False,
    rng: Optional[random.Random] = None,
    ui_visible: bool = True,
) -> DuckPondChannel:
    return DuckPondChannel(width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible)

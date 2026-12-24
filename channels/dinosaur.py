"""Channel 15: Dinosaur World.

A prehistoric valley with walking long-necked dinosaurs, stegosaurus, T-rex,
triceratops and raptors, gliding pterosaurs, prehistoric ferns and cycads,
drifting clouds, and volcanoes with lava flows, embers and gentle eruptions.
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
    RED,
    SKY,
    WHITE,
    YELLOW,
)
from sprites import draw_art

NAME = "Dinosaur World"
NUMBER = 15
TAGLINE = "Prehistoric plants, walking dinosaurs, flying reptiles, and live volcanoes."

DINO_ART: Dict[str, List[str]] = {
    "longneck": [
        "            ____        ",
        "           /    \\       ",
        "          | o    \\      ",
        "  ________|       \\____ ",
        " /                     \\",
        "|_______________________|",
        "   |  |    |  |         ",
    ],
    "stego": [
        "     _   _   _       ",
        " ___| |_| |_| |___   ",
        "/                  \\ ",
        "| o    ________     |",
        " \\____/        \\____/ ",
        "   | |          | |  ",
    ],
    "trex": [
        "      ______      ",
        "     /      \\__   ",
        "    | o         \\ ",
        "    |    /\\/\\   / ",
        " ___/   \\     /   ",
        "/  |  |  \\___/    ",
        "   |  |           ",
    ],
    "trike": [
        "       ____       ",
        "     /      \\__   ",
        "  __| o  o     \\  ",
        " /  \\    /\\/\\  / ",
        "|    \\__/    \\/   ",
        " \\____/  | |      ",
        "     | |          ",
    ],
    "raptor": [
        "    __      ",
        "   /  \\__   ",
        "  | o     \\ ",
        "   \\  /\\  / ",
        "  __\\/  \\/  ",
        " /   /  |   ",
        "|___/   |   ",
    ],
}
DINO_STYLES: Dict[str, List[int]] = {
    "longneck": [GREEN, CYAN, SKY],
    "stego": [BLUE, GREEN, CYAN],
    "trex": [ORANGE, RED, YELLOW],
    "trike": [BROWN, ORANGE, GREEN],
    "raptor": [PINK, YELLOW, GREEN],
}
DINO_SPEEDS: Dict[str, tuple] = {
    "longneck": (3.0, 5.2),
    "stego": (2.4, 4.0),
    "trex": (7.0, 10.5),
    "trike": (4.0, 6.0),
    "raptor": (9.0, 13.0),
}
PTERO_UP = (
    "\\       /",
    " \\     / ",
    "  \\   /  ",
    "   \\_/   ",
    "   (o)   ",
    "    v    ",
)
PTERO_DOWN = (
    "    v    ",
    "   (o)   ",
    "   /_\\   ",
    "  /   \\  ",
    " /     \\ ",
    "/       \\",
)


class Dinosaur:
    def __init__(self, ch: "DinosaurChannel", species: str) -> None:
        rng = ch.rng
        self.ch = ch
        self.species = species
        self.art = DINO_ART[species]
        self.height = len(self.art)
        self.width = max(len(line) for line in self.art)
        self.dir = rng.choice((-1, 1))
        self.facing = self.dir
        self.x = rng.uniform(0.0, max(1.0, ch.w - self.width)) if rng.random() < 0.6 else (-self.width if self.dir > 0 else ch.w + 1.0)
        lo, hi = DINO_SPEEDS[species]
        self.speed = rng.uniform(lo, hi)
        self.style = rng.choice(DINO_STYLES[species])
        self.phase = rng.uniform(0.0, 6.28)
        self.age = 0.0
        self.base_y = ch.ground_y - self.height + 1

    def update(self, dt: float) -> None:
        self.age += dt
        self.x += self.dir * self.speed * dt
        if self.dir > 0 and self.x > self.ch.w + 2:
            self.x = -float(self.width)
            self.base_y = self.ch.ground_y - self.height + 1
        elif self.dir < 0 and self.x + self.width < -2:
            self.x = float(self.ch.w + 1)
            self.base_y = self.ch.ground_y - self.height + 1
        self.base_y = max(float(self.ch.top), min(float(max(self.ch.top, self.ch.ground_y - self.height + 1)), self.base_y))

    def draw(self, frame: Frame) -> None:
        ix = int(round(self.x))
        bob = 1 if math.sin(self.age * 7.0 + self.phase) > 0.55 else 0
        iy = int(round(self.base_y)) - bob
        draw_art(frame, self.art, ix, iy, self.style, self.facing)
        # Dust puffs at the feet.
        foot_x = ix + (self.width // 3 if self.facing > 0 else self.width * 2 // 3)
        for k in range(2):
            age = (self.age * 1.2 + k * 0.4 + self.phase) % 1.0
            frame.put(foot_x - int(self.dir * age * 4), self.ch.ground_y - int(age * 2), "·", DIM if age > 0.5 else SKY)


class Pterosaur:
    def __init__(self, ch: "DinosaurChannel") -> None:
        rng = ch.rng
        self.ch = ch
        self.dir = rng.choice((-1, 1))
        self.facing = self.dir
        self.x = rng.uniform(0.0, max(1.0, ch.w - 10.0)) if rng.random() < 0.5 else (-10.0 if self.dir > 0 else ch.w + 1.0)
        lo = float(ch.top + 1)
        hi = float(max(lo + 2.0, ch.ground_y - 12.0))
        self.base_y = rng.uniform(lo, hi)
        self.y = self.base_y
        self.amp = rng.uniform(1.0, 2.4)
        self.vx = self.dir * rng.uniform(9.0, 15.0)
        self.style = rng.choice((CYAN, WHITE, SKY, PINK, YELLOW))
        self.phase = rng.uniform(0.0, 6.28)
        self.age = 0.0

    def _wrap(self) -> None:
        rng = self.ch.rng
        self.dir = rng.choice((-1, 1))
        self.facing = self.dir
        self.x = -10.0 if self.dir > 0 else float(self.ch.w + 1)
        lo = float(self.ch.top + 1)
        hi = float(max(lo + 2.0, self.ch.ground_y - 12.0))
        self.base_y = rng.uniform(lo, hi)
        self.y = self.base_y
        self.vx = self.dir * rng.uniform(9.0, 16.0)

    def update(self, dt: float) -> None:
        self.age += dt
        self.x += self.vx * dt
        self.y = self.base_y + math.sin(self.age * 1.3 + self.phase) * self.amp
        self.y = max(float(self.ch.top), min(float(max(self.ch.top, self.ch.ground_y - 8)), self.y))
        if self.dir > 0 and self.x > self.ch.w + 2:
            self._wrap()
        elif self.dir < 0 and self.x + 8 < -2:
            self._wrap()

    def draw(self, frame: Frame) -> None:
        art = PTERO_UP if int(self.age * 8.0 + self.phase) % 2 == 0 else PTERO_DOWN
        draw_art(frame, art, int(round(self.x)), int(round(self.y)), self.style, self.facing)


class DinosaurChannel(BaseChannel):
    id = "dinosaur"
    number = NUMBER
    name = NAME
    tagline = TAGLINE

    def _init_scene(self) -> None:
        self.dinosaurs: List[Dinosaur] = []
        self.pterosaurs: List[Pterosaur] = []
        self.volcanoes: List[Dict[str, Any]] = []
        self.plants: List[Dict[str, Any]] = []
        self.ash: List[Dict[str, Any]] = []
        self.clouds: List[Dict[str, Any]] = []
        self.mountains: List[Dict[str, Any]] = []
        self._rebuild_layout()
        species_cycle = ["longneck", "stego", "trex", "trike", "raptor"]
        count = max(3, min(7, self.w // 24 + 1))
        for i in range(count):
            self.dinosaurs.append(Dinosaur(self, species_cycle[i % len(species_cycle)]))
        for _ in range(max(2, min(5, self.w // 32 + 1))):
            self.pterosaurs.append(Pterosaur(self))

    def _rebuild_layout(self) -> None:
        w, h = self.w, self.h
        rng = self.rng
        self.top = 2 if h >= 10 else 0
        self.ground_y = max(self.top + 2, min(h - 1, h - 3 if h >= 8 else h - 1))
        # Volcanoes in the background.
        self.volcanoes = []
        if w >= 28 and h >= 12:
            count = 2 if w >= 70 else 1
            for i in range(count):
                vw = rng.randint(12, max(12, min(24, w // 5)))
                vx = rng.randint(2, max(2, w - vw - 2))
                peak_y = rng.randint(self.top + 2, max(self.top + 2, self.ground_y - 10))
                self.volcanoes.append(
                    {
                        "x": vx,
                        "w": vw,
                        "peak_y": peak_y,
                        "phase": rng.uniform(0.0, 6.28),
                        "eruption": rng.uniform(9.0, 18.0),
                        "eruption_timer": rng.uniform(6.0, 14.0),
                        "eruptions": 0,
                    }
                )
        self.mountains = []
        for i in range(max(2, min(6, w // 26))):
            self.mountains.append(
                {
                    "x": rng.randrange(0, max(1, w)),
                    "peak": rng.randint(self.top + 1, max(self.top + 2, self.ground_y - 12)),
                    "width": rng.randint(6, 12),
                    "style": rng.choice((DIM, BLUE, SKY)),
                }
            )
        self.plants = []
        if w >= 18:
            for _ in range(max(1, min(8, w // 16))):
                px = rng.randint(1, max(1, w - 2))
                max_h = max(2, self.ground_y - self.top - 2)
                self.plants.append(
                    {
                        "x": px,
                        "height": rng.randint(min(2, max_h), max(2, min(max_h, 8))),
                        "phase": rng.uniform(0.0, 6.28),
                        "style": rng.choice((GREEN, CYAN, DIM)),
                        "kind": rng.choice(("fern", "cycad", "fern")),
                    }
                )
        self.clouds = []
        for _ in range(max(2, min(5, w // 38 + 1))):
            self.clouds.append(
                {
                    "x": rng.uniform(0.0, max(1.0, float(w))),
                    "y": rng.uniform(float(self.top), float(max(self.top + 1, self.ground_y - 14))),
                    "w": rng.randint(4, 8),
                    "speed": rng.uniform(1.0, 2.6),
                }
            )
        self.ash = []

    def _resize_scene(self) -> None:
        w, h = self.w, self.h
        self._rebuild_layout()
        for dino in self.dinosaurs:
            dino.base_y = max(float(self.top), min(float(max(self.top, self.ground_y - dino.height + 1)), dino.base_y))
            dino.x = max(-float(dino.width), min(float(w + 1), dino.x))
        for ptero in self.pterosaurs:
            ptero.base_y = max(float(self.top + 1), min(float(max(self.top + 3, self.ground_y - 12)), ptero.base_y))
            ptero.x = max(-10.0, min(float(w + 1), ptero.x))
        for cloud in self.clouds:
            cloud["x"] = cloud["x"] % max(1.0, float(w + 10))
        for particle in self.ash:
            particle["x"] = max(0.0, min(float(w), particle["x"]))
            particle["y"] = max(float(self.top), min(float(h), particle["y"]))

    def _spawn_ash(self, x: float, y: float, count: int, burst: bool = False) -> None:
        rng = self.rng
        for _ in range(count):
            if len(self.ash) >= 90:
                return
            self.ash.append(
                {
                    "x": x + rng.uniform(-2.0, 2.0),
                    "y": y + rng.uniform(-1.0, 1.0),
                    "vx": rng.uniform(-3.5, 3.5),
                    "vy": -rng.uniform(3.0, 9.0) if burst else -rng.uniform(1.0, 3.5),
                    "age": 0.0,
                    "life": rng.uniform(1.5, 4.0),
                    "glyph": rng.choice(("·", "o", "•", "'", "·")),
                    "style": rng.choice((RED, ORANGE, YELLOW, WHITE, DIM, BROWN)),
                }
            )

    def _update_scene(self, dt: float) -> None:
        for dino in self.dinosaurs:
            dino.update(dt)
        for ptero in self.pterosaurs:
            ptero.update(dt)
        for cloud in self.clouds:
            cloud["x"] += cloud["speed"] * dt
            if cloud["x"] > self.w + 9:
                cloud["x"] = -float(cloud["w"])
        for volcano in self.volcanoes:
            volcano["eruption_timer"] -= dt
            if volcano["eruption_timer"] <= 0:
                volcano["eruption_timer"] = volcano["eruption"] + self.rng.uniform(-3.0, 4.0)
                volcano["eruption_timer"] = max(6.0, volcano["eruption_timer"])
                volcano["eruptions"] += 1
                cx = volcano["x"] + volcano["w"] // 2
                self._spawn_ash(float(cx), float(volcano["peak_y"]), 16, burst=True)
            if math.sin(self.time * 1.1 + volcano["phase"]) > 0.55 and self.rng.random() < dt * 3.0:
                cx = volcano["x"] + volcano["w"] // 2 + self.rng.uniform(-2.0, 2.0)
                self._spawn_ash(float(cx), float(volcano["peak_y"]), 1, burst=False)
        for particle in self.ash:
            particle["age"] += dt
            particle["x"] += particle["vx"] * dt
            particle["y"] += particle["vy"] * dt
            particle["vy"] += 0.8 * dt
        self.ash = [p for p in self.ash if p["age"] < p["life"] and p["y"] > self.top - 2]

    def _draw_sky(self, frame: Frame) -> None:
        w, h = frame.w, frame.h
        if w >= 34 and self.ground_y - self.top > 8:
            sx, sy = 5, self.top + 1
            frame.put(sx, sy, "☼" if not frame.ascii_only else "*", YELLOW)
            for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0), (-2, -1), (2, -1), (-2, 1), (2, 1)):
                if math.sin(self.time * 0.6 + dx + dy) > -0.75:
                    frame.put(sx + dx, sy + dy, "·", ORANGE if (dx + dy) % 2 else YELLOW)
        # Distant mountains.
        for mountain in self.mountains:
            mx = mountain["x"]
            peak = mountain["peak"]
            mw = mountain["width"]
            base = min(self.ground_y - 1, max(peak + 2, self.ground_y - 4))
            style = mountain["style"]
            for i in range(base - peak + 1):
                yy = peak + i
                half = int(round(i * (mw / 2.0) / max(1, base - peak)))
                left, right = mx - half, mx + half
                for xx in range(left, right + 1):
                    if (mx + xx + yy) % 3 == 0 and yy > peak:
                        frame.put(xx, yy, "░", DIM)
                    elif yy == peak:
                        frame.put(xx, yy, "▲", WHITE)
                    elif xx in (left, right):
                        frame.put(xx, yy, "/" if xx == left else "\\", style)
                    elif i < 2:
                        frame.put(xx, yy, "▒", WHITE if yy == peak + 1 else SKY)
        # Drifting clouds.
        for cloud in self.clouds:
            cx = int(round(cloud["x"]))
            cy = int(round(cloud["y"]))
            cw = cloud["w"]
            frame.text(cx, cy, "( " + "·" * max(1, cw - 4) + " )", WHITE if cw % 2 else SKY)
            frame.text(cx + 1, cy + 1, "`" + "-" * max(1, cw - 4) + "'", SKY if cw % 2 else WHITE)

    def _draw_volcano(self, frame: Frame, volcano: Dict[str, Any]) -> None:
        vx, vw, peak_y = volcano["x"], volcano["w"], volcano["peak_y"]
        base_y = min(frame.h - 1, self.ground_y - 1)
        if peak_y >= base_y or vw < 5:
            return
        height = base_y - peak_y
        cx = vx + vw // 2
        for i in range(height + 1):
            yy = peak_y + i
            half = int(round(i * (vw / 2.0) / max(1, height)))
            left, right = cx - half, cx + half
            for xx in range(left, right + 1):
                if yy == peak_y and abs(xx - cx) <= 1:
                    glyph, style = "▲", RED
                elif xx in (left, right):
                    glyph, style = ("/" if xx == left else "\\"), BROWN
                else:
                    glyph = "▓" if (xx + yy) % 3 else "▒"
                    style = BROWN if (xx + yy) % 2 else DIM
                frame.put(xx, yy, glyph, style)
        # Glowing crater lava, pulsing slowly.
        glow = 0.5 + 0.5 * math.sin(self.time * 1.6 + volcano["phase"])
        frame.put(cx, peak_y, "▲", RED if glow > 0.35 else ORANGE)
        frame.put(cx - 1, peak_y, "·", ORANGE if glow > 0.2 else RED)
        frame.put(cx + 1, peak_y, "·", ORANGE if glow > 0.2 else RED)
        # Lava streams running down both flanks.
        for k in range(max(2, height // 2)):
            yy = peak_y + k + 1
            if yy > base_y:
                break
            half = int(round((k + 1) * (vw / 2.0) / max(1, height)))
            for side in (-1, 1):
                lx = cx + side * max(1, half - 1)
                flow = int((self.time * 2.2 + k * 0.6 + volcano["phase"]) % 3)
                if flow == 0:
                    frame.put(lx, yy, "▓", YELLOW)
                elif flow == 1:
                    frame.put(lx, yy, "▒", ORANGE)
                else:
                    frame.put(lx, yy, "░", RED)
                if (k + side) % 4 == 0:
                    frame.put(lx + side, yy, "·", ORANGE)
        # Smoke plume rising from the crater.
        for k in range(6):
            age = (self.time * 0.45 + k * 0.17 + volcano["phase"]) % 1.0
            sx = cx + int(round(math.sin(age * 4.0 + k) * 3.0 + age * 5.0))
            sy = peak_y - 1 - int(age * 8.0)
            if sy >= 0:
                frame.put(sx, sy, "o" if age < 0.4 else ("·" if age < 0.75 else "'"), DIM if age > 0.5 else SKY)

    def _draw_plants(self, frame: Frame) -> None:
        for plant in self.plants:
            px = plant["x"]
            height = plant["height"]
            phase = plant["phase"]
            style = plant["style"]
            base = self.ground_y - 1
            kind = plant["kind"]
            for k in range(height):
                yy = base - k
                sway = int(round(math.sin(self.time * 0.9 + phase + k * 0.3) * (k / max(1, height)) * 2.0))
                xx = px + sway
                frame.put(xx, yy, "|" if k % 2 == 0 else "/", style)
                if kind == "cycad":
                    if k % 2 == 0:
                        frame.put(xx - 1, yy, "\\", GREEN)
                        frame.put(xx + 1, yy, "/", GREEN)
                        frame.put(xx - 2, yy + 1, "/", GREEN)
                        frame.put(xx + 2, yy + 1, "\\", GREEN)
                else:
                    if k % 2 == 1:
                        frame.put(xx - 1, yy, "(", GREEN)
                        frame.put(xx + 1, yy, ")", DIM)
            top_y = max(0, base - height)
            frame.put(px + int(round(math.sin(self.time * 0.9 + phase) * 2.0)), top_y, "*", YELLOW if kind == "cycad" else GREEN)

    def _draw_ground(self, frame: Frame) -> None:
        w, h = frame.w, frame.h
        gy = self.ground_y
        for x in range(w):
            wave = int(round(1.0 * math.sin(x * 0.18 + self.time * 0.35)))
            frame.put(x, gy, "▓" if (x + wave) % 3 else "▒", GREEN if x % 4 else DIM)
            frame.put(x, gy - 1 if (x + wave) % 7 == 0 and gy - 1 > self.top else gy, "·" if (x + wave) % 7 == 0 else ("▓" if x % 2 else "▒"), DIM if (x + wave) % 7 == 0 else (GREEN if x % 3 else DIM))
            for yy in range(gy + 1, h):
                frame.put(x, yy, "░" if (x * 3 + yy) % 4 else "·", DIM)
        # Small ground ferns and rocks.
        for i in range(0, w, 11):
            sway = int(round(math.sin(self.time * 0.8 + i * 0.3)))
            frame.put(i + sway, gy - 1, "(", GREEN)
            frame.put(i + sway + 1, gy - 1, ")", GREEN)
            frame.put(i + sway, gy - 2, "|", GREEN)
        if w >= 24:
            for k in range(2):
                rx = (w // 5 + k * (w * 2 // 3)) % max(1, w - 4)
                frame.text(rx, min(h - 1, gy + 1), "▄██▄", DIM if k % 2 else SKY)

    def _draw_scene(self, frame: Frame) -> None:
        self._draw_sky(frame)
        for volcano in self.volcanoes:
            self._draw_volcano(frame, volcano)
        self._draw_ground(frame)
        self._draw_plants(frame)
        for dino in self.dinosaurs:
            dino.draw(frame)
        for ptero in self.pterosaurs:
            ptero.draw(frame)
        for particle in self.ash:
            frame.put(int(round(particle["x"])), int(round(particle["y"])), particle["glyph"], particle["style"])


def create(
    width: int,
    height: int,
    ascii_only: bool = False,
    rng: Optional[random.Random] = None,
    ui_visible: bool = True,
) -> DinosaurChannel:
    return DinosaurChannel(width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible)

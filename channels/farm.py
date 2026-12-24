"""Channel 12: Farm Life.

A sunny farm with a red barn, drifting clouds, fence, swaying crops, walking
and pecking chickens, hopping rabbits, butterflies, and tractors driving
across the field with little exhaust puffs.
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
from sprites import draw_art, draw_butterfly

NAME = "Farm Life"
NUMBER = 12
TAGLINE = "A barn, chickens, rabbits, butterflies, swaying crops, and moving tractors."

CHICKEN_WALK = (
    "   __  ",
    "  (o )>",
    " /(___)",
    "  ^ ^  ",
)
CHICKEN_PECK = (
    "       ",
    "   __  ",
    "  (o )>",
    " /(___)",
    "  ^ ^  ",
)
RABBIT_SIT = (
    "  /\\ /\\ ",
    " ( o.o )",
    " (  >  )",
    " (_____)",
)
RABBIT_HOP = (
    "  /\\ /\\ ",
    " ( o.o )",
    "  \\ > / ",
    " (____) ",
)
TRACTOR_A = (
    "   ______       ",
    "  /      \\___   ",
    " |   o      _\\  ",
    " |_________/  | ",
    " (O)       (O)  ",
)
TRACTOR_B = (
    "   ______    |  ",
    "  /      \\___|  ",
    " |   o      _\\  ",
    " |_________/  | ",
    " (o)       (o)  ",
)


class Chicken:
    def __init__(self, ch: "FarmChannel") -> None:
        rng = ch.rng
        self.ch = ch
        self.dir = rng.choice((-1, 1))
        self.facing = self.dir
        self.x = rng.uniform(2.0, max(3.0, ch.w - 10.0))
        self.speed = rng.uniform(4.0, 9.0)
        self.style = rng.choice((WHITE, YELLOW, BROWN, WHITE))
        self.state = "walk"
        self.timer = rng.uniform(0.8, 2.6)
        self.phase = rng.uniform(0.0, 6.28)
        self.age = 0.0

    def update(self, dt: float) -> None:
        self.age += dt
        self.timer -= dt
        if self.state == "peck":
            if self.timer <= 0:
                self.state = "walk"
                self.timer = self.ch.rng.uniform(0.8, 2.4)
                if self.ch.rng.random() < 0.5:
                    self.dir = -self.dir
                    self.facing = self.dir
            return
        self.x += self.dir * self.speed * dt
        if self.x < -6:
            self.x = float(self.ch.w + 1)
            self.dir = -1
            self.facing = -1
        elif self.x > self.ch.w + 1:
            self.x = -6.0
            self.dir = 1
            self.facing = 1
        if self.timer <= 0:
            self.state = "peck"
            self.timer = self.ch.rng.uniform(0.5, 1.4)

    def draw(self, frame: Frame) -> None:
        art = CHICKEN_PECK if self.state == "peck" else CHICKEN_WALK
        ix = int(round(self.x))
        iy = self.ch.ground_y - len(art) + 1
        if self.state == "peck":
            iy += 1 if int(self.age * 6.0) % 2 else 0
        draw_art(frame, art, ix, iy, self.style, self.facing)
        # Red comb.
        hx = ix + (2 if self.facing > 0 else 4)
        frame.put(hx, iy + (1 if self.state == "peck" else 0), "*", RED)


class Rabbit:
    def __init__(self, ch: "FarmChannel") -> None:
        rng = ch.rng
        self.ch = ch
        self.dir = rng.choice((-1, 1))
        self.facing = self.dir
        self.x = rng.uniform(2.0, max(3.0, ch.w - 10.0))
        self.to_x = self.x
        self.y = float(max(0, ch.ground_y - 3))
        self.style = rng.choice((WHITE, BROWN, SKY, WHITE))
        self.state = "sit"
        self.timer = rng.uniform(1.0, 4.0)
        self.hop_t = 0.0
        self.hop_duration = 0.5
        self.phase = rng.uniform(0.0, 6.28)
        self.age = 0.0

    def start_hop(self, direction: Optional[int] = None) -> None:
        rng = self.ch.rng
        if direction is None:
            direction = rng.choice((-1, 1))
        self.dir = direction
        self.facing = direction
        self.to_x = self.x + direction * rng.uniform(4.0, 9.0)
        if self.to_x < 2:
            self.to_x = 2.0
            self.dir = 1
            self.facing = 1
        if self.to_x > self.ch.w - 8:
            self.to_x = float(max(2, self.ch.w - 8))
            self.dir = -1
            self.facing = -1
        self.state = "hop"
        self.hop_t = 0.0
        self.hop_duration = rng.uniform(0.42, 0.68)

    def update(self, dt: float) -> None:
        self.age += dt
        self.phase += dt
        if self.state == "hop":
            self.hop_t += dt / max(0.1, self.hop_duration)
            if self.hop_t >= 1.0:
                self.x = self.to_x
                self.state = "sit"
                self.timer = self.ch.rng.uniform(1.2, 4.4)
            return
        self.timer -= dt
        if self.timer <= 0:
            self.start_hop()

    def x_pos(self) -> float:
        if self.state != "hop":
            return self.x
        t = max(0.0, min(1.0, self.hop_t))
        progress = t * t * (3.0 - 2.0 * t)
        return self.x + (self.to_x - self.x) * progress

    def draw(self, frame: Frame) -> None:
        base = self.ch.ground_y - 3
        y = float(base)
        if self.state == "hop":
            t = max(0.0, min(1.0, self.hop_t))
            y -= math.sin(math.pi * t) * 2.6
        ix = int(round(self.x_pos()))
        iy = int(round(y))
        art = RABBIT_HOP if self.state == "hop" else RABBIT_SIT
        draw_art(frame, art, ix, iy, self.style, self.facing)
        # Twitching ears sit above the head.
        ear_twitch = 1 if int(self.age * 3.0 + self.phase) % 9 == 0 else 0
        if self.facing > 0:
            frame.put(ix + 3, iy - 1 + ear_twitch, "/", self.style)
            frame.put(ix + 5, iy - 1, "\\", self.style)
        else:
            frame.put(ix + 5, iy - 1 + ear_twitch, "\\", self.style)
            frame.put(ix + 3, iy - 1, "/", self.style)
        if self.facing > 0:
            frame.put(ix + 5, iy + 2, "o", PINK)
        else:
            frame.put(ix + 1, iy + 2, "o", PINK)


class FarmButterfly:
    def __init__(self, ch: "FarmChannel") -> None:
        rng = ch.rng
        self.ch = ch
        self.x = rng.uniform(0.0, max(1.0, float(ch.w - 6)))
        lo = float(ch.top + 1)
        hi = float(max(lo + 1.0, ch.ground_y - 9.0))
        self.base_y = rng.uniform(lo, hi)
        self.y = self.base_y
        self.amp = rng.uniform(1.0, 2.4)
        self.freq = rng.uniform(1.0, 1.9)
        self.vx = rng.choice((-1, 1)) * rng.uniform(3.0, 7.0)
        self.phase = rng.uniform(0.0, 6.28)
        self.age = 0.0
        self.style = rng.choice((PINK, YELLOW, CYAN, ORANGE, WHITE))

    def update(self, dt: float) -> None:
        self.age += dt
        self.x += self.vx * dt
        if self.x < -3:
            self.x = float(self.ch.w + 2)
        elif self.x > self.ch.w + 3:
            self.x = -3.0
        self.y = self.base_y + math.sin(self.age * self.freq + self.phase) * self.amp
        self.y = max(float(self.ch.top), min(float(max(self.ch.top, self.ch.ground_y - 2)), self.y))

    def draw(self, frame: Frame) -> None:
        draw_butterfly(frame, int(round(self.x)), int(round(self.y)), self.style, self.age * 13.0 + self.phase)


class Tractor:
    def __init__(self, ch: "FarmChannel") -> None:
        rng = ch.rng
        self.ch = ch
        self.dir = rng.choice((-1, 1))
        self.facing = self.dir
        self.x = rng.uniform(-10.0, max(1.0, ch.w - 18.0))
        self.base_speed = rng.uniform(7.0, 12.0)
        self.style = rng.choice((RED, GREEN, BLUE, ORANGE, RED))
        self.phase = rng.uniform(0.0, 6.28)
        self.age = 0.0

    def update(self, dt: float) -> None:
        self.age += dt
        self.x += self.dir * self.base_speed * dt
        if self.dir > 0 and self.x > self.ch.w + 2:
            self.x = -17.0
            self.dir = -1
            self.facing = -1
        elif self.dir < 0 and self.x < -19:
            self.x = float(self.ch.w + 1)
            self.dir = 1
            self.facing = 1

    def top_y(self) -> int:
        return max(self.ch.top, self.ch.lane_y - 4)

    def draw(self, frame: Frame) -> None:
        ix = int(round(self.x))
        iy = self.top_y()
        art = TRACTOR_A if int(self.age * 9.0) % 2 == 0 else TRACTOR_B
        draw_art(frame, art, ix, iy, self.style, self.facing)
        # Warm headlight.
        hx = ix + (14 if self.facing > 0 else 1)
        frame.put(hx, iy + 2, "●", YELLOW)
        # Exhaust pipe and smoke puffs.
        pipe_x = ix + (12 if self.facing > 0 else 4)
        frame.put(pipe_x, iy - 1, "|", WHITE)
        for k in range(4):
            age = (self.age * 1.4 + k * 0.25) % 1.0
            sx = pipe_x - int(self.dir * age * 8.0)
            sy = iy - 2 - int(age * 5.0)
            frame.put(sx, sy, "o" if age < 0.35 else "·", WHITE if age < 0.3 else SKY)


class FarmChannel(BaseChannel):
    id = "farm"
    number = NUMBER
    name = NAME
    tagline = TAGLINE

    def _init_scene(self) -> None:
        self.barn: Dict[str, Any] = {}
        self.chickens: List[Chicken] = []
        self.rabbits: List[Rabbit] = []
        self.butterflies: List[FarmButterfly] = []
        self.tractors: List[Tractor] = []
        self.clouds: List[Dict[str, Any]] = []
        self.crops: List[Dict[str, Any]] = []
        self.flowers: List[Dict[str, Any]] = []
        self._rebuild_layout()
        for _ in range(max(3, min(7, self.w // 26 + 2))):
            self.chickens.append(Chicken(self))
        for _ in range(max(2, min(5, self.w // 34 + 1))):
            self.rabbits.append(Rabbit(self))
        for _ in range(max(3, min(7, self.w // 24 + 1))):
            self.butterflies.append(FarmButterfly(self))
        for _ in range(max(1, min(3, self.w // 70 + 1))):
            self.tractors.append(Tractor(self))

    def _rebuild_layout(self) -> None:
        w, h = self.w, self.h
        rng = self.rng
        self.top = 2 if h >= 10 else 0
        self.ground_y = max(self.top + 1, min(h - 1, h - 3 if h >= 8 else h - 1))
        self.horizon_y = max(self.top + 1, self.ground_y - max(2, min(8, h // 3)))
        self.lane_y = max(self.top + 5, (self.horizon_y + self.ground_y) // 2 + 1)
        self.lane_y = min(self.lane_y, max(self.top + 1, self.ground_y - 3))

        # Barn sits on the left side of the foreground field.
        if w >= 26 and h >= 12:
            bw = max(10, min(16, w // 7))
            bh = max(5, min(8, self.ground_y - self.top - 2))
            bx = 1
            by = self.ground_y - bh
            self.barn = {"x": bx, "y": by, "w": bw, "h": bh}
        else:
            self.barn = {"x": 0, "y": max(0, self.ground_y - 3), "w": min(7, w), "h": max(2, min(3, self.ground_y - self.top))}

        self.clouds = []
        for i in range(max(2, min(5, w // 34 + 1))):
            self.clouds.append(
                {
                    "x": rng.uniform(0.0, max(1.0, float(w))),
                    "y": rng.uniform(float(self.top), float(max(self.top + 1, self.horizon_y - 3))),
                    "w": rng.randint(4, 9),
                    "speed": rng.uniform(1.2, 3.0),
                }
            )
        self.crops = []
        if self.horizon_y + 1 < self.ground_y:
            crop_base = min(self.ground_y - 1, self.horizon_y + 1)
            for x in range(4, w - 2, max(3, w // 32)):
                self.crops.append(
                    {
                        "x": x,
                        "base": crop_base,
                        "height": rng.randint(2, max(2, min(5, crop_base - self.top))),
                        "phase": rng.uniform(0.0, 6.28),
                        "style": rng.choice((GREEN, YELLOW, GREEN)),
                    }
                )
        self.flowers = []
        for _ in range(max(2, min(12, w // 12))):
            self.flowers.append(
                {
                    "x": rng.randint(2, max(2, w - 3)),
                    "y": rng.randint(self.top + 1, max(self.top + 1, self.ground_y - 1)),
                    "style": rng.choice((PINK, YELLOW, WHITE, CYAN, ORANGE)),
                }
            )

    def _resize_scene(self) -> None:
        w, h = self.w, self.h
        self._rebuild_layout()
        for chicken in self.chickens:
            chicken.x = max(-6.0, min(float(w + 1), chicken.x))
        for rabbit in self.rabbits:
            rabbit.x = max(2.0, min(float(max(2, w - 8)), rabbit.x))
            rabbit.to_x = max(2.0, min(float(max(2, w - 8)), rabbit.to_x))
        for butterfly in self.butterflies:
            butterfly.base_y = max(float(self.top + 1), min(float(max(self.top + 2, self.ground_y - 9)), butterfly.base_y))
            butterfly.x = max(-3.0, min(float(w + 2), butterfly.x))
        for tractor in self.tractors:
            tractor.x = max(-19.0, min(float(w + 2), tractor.x))
        for cloud in self.clouds:
            cloud["x"] = cloud["x"] % max(1.0, float(w + 12))

    def _update_scene(self, dt: float) -> None:
        for chicken in self.chickens:
            chicken.update(dt)
        for rabbit in self.rabbits:
            rabbit.update(dt)
        for butterfly in self.butterflies:
            butterfly.update(dt)
        for tractor in self.tractors:
            tractor.update(dt)
        for cloud in self.clouds:
            cloud["x"] += cloud["speed"] * dt
            if cloud["x"] > self.w + 10:
                cloud["x"] = -float(cloud["w"])
                cloud["y"] = self.rng.uniform(float(self.top), float(max(self.top + 1, self.horizon_y - 3)))

    def _draw_sky(self, frame: Frame) -> None:
        w, h = frame.w, frame.h
        # Sun with very gentle rays.
        if w >= 30 and self.horizon_y >= self.top + 3:
            sx, sy = w - 8, self.top + 2
            frame.put(sx, sy, "☼" if not frame.ascii_only else "*", YELLOW)
            for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0), (-1, -1), (1, -1), (-1, 1), (1, 1)):
                if math.sin(self.time * 0.8 + dx + dy) > -0.7:
                    frame.put(sx + dx * 2, sy + dy, "·", YELLOW if (dx + dy) % 2 else ORANGE)
        # Clouds drift slowly.
        for cloud in self.clouds:
            cx = int(round(cloud["x"]))
            cy = int(round(cloud["y"]))
            cw = cloud["w"]
            frame.text(cx, cy, "( " + "·" * max(1, cw - 4) + " )", WHITE if cw % 2 else SKY)
            frame.text(cx + 1, cy + 1, "`" + "-" * max(1, cw - 4) + "'", SKY if cw % 2 else WHITE)
        # Distant rolling hills.
        if self.horizon_y > self.top:
            for x in range(w):
                hill = int(round(1.6 * math.sin(x * 0.07 + 0.5) + 0.9 * math.sin(x * 0.13 + 2.0)))
                yy = max(self.top + 1, min(self.ground_y - 1, self.horizon_y - 1 - hill))
                frame.put(x, yy, "▁" if (x // 3) % 2 else "_", GREEN if x % 5 else DIM)
                for k in range(1, 3):
                    if yy - k > self.top:
                        frame.put(x, yy - k, "░" if (x + k) % 3 else ".", DIM)

    def _draw_barn(self, frame: Frame) -> None:
        b = self.barn
        bx, by, bw, bh = b["x"], b["y"], b["w"], b["h"]
        if bw < 3 or bh < 2:
            return
        # Roof: white triangle over a red plank body.
        roof_h = max(1, min(3, bh // 3))
        for i in range(roof_h):
            yy = by - roof_h + 1 + i
            half = max(1, int(round((i + 1) * (bw / 2) / roof_h)))
            left = bx + bw // 2 - half
            right = bx + bw // 2 + half
            for xx in range(left, right + 1):
                if xx < 0 or xx >= frame.w:
                    continue
                frame.put(xx, yy, "▒" if (xx + yy) % 2 else "▓", WHITE if i == roof_h - 1 else SKY)
            frame.put(left, yy, "/", WHITE)
            frame.put(right, yy, "\\", WHITE)
        for yy in range(by, min(frame.h, by + bh)):
            for xx in range(bx, min(frame.w, bx + bw)):
                if yy == by:
                    frame.put(xx, yy, "─", WHITE)
                elif xx == bx or xx == bx + bw - 1:
                    frame.put(xx, yy, "│", WHITE)
                else:
                    frame.put(xx, yy, "▓" if (xx + yy) % 3 else "▒", RED)
        # White door with X brace, hayloft window and weather vane.
        door_w = 5 if bw >= 10 else 3
        door_h = max(2, bh - 1)
        dx = bx + (bw - door_w) // 2
        dy = by + bh - door_h
        frame.box(dx, dy, door_w, door_h, WHITE, double=False)
        for k in range(1, min(door_w, door_h)):
            frame.put(dx + k, dy + k, "\\", WHITE)
            frame.put(dx + door_w - 1 - k, dy + k, "/", WHITE)
        frame.put(dx + door_w // 2, dy + door_h // 2, "o", YELLOW)
        wx = bx + bw // 2
        frame.put(wx, by + 1, "▣" if not frame.ascii_only else "#", YELLOW)
        if by - roof_h - 2 >= 0:
            frame.put(wx, by - roof_h - 1, "|", WHITE)
            frame.put(wx - 1, by - roof_h - 1, "v" if int(self.time * 2) % 4 else ">", RED)
            frame.put(wx + 1, by - roof_h - 1, "~" if int(self.time * 2) % 4 else "v", RED)
        # A little hay bale beside the barn.
        if bx + bw + 4 < frame.w:
            hx = bx + bw + 1
            hy = by + bh - 2
            frame.text(hx, hy, "_" * 3, YELLOW)
            frame.text(hx, hy + 1, "|" + "=" * 2 + "|" if False else "|=|", YELLOW)

    def _draw_crops(self, frame: Frame) -> None:
        for crop in self.crops:
            x = crop["x"]
            base = crop["base"]
            height = crop["height"]
            phase = crop["phase"]
            style = crop["style"]
            for k in range(height):
                yy = base - k
                sway = int(round(math.sin(self.time * 1.1 + phase + k * 0.3) * (k / max(1, height)) * 1.8))
                xx = x + sway
                if k == height - 1:
                    frame.put(xx, yy, "*", YELLOW)
                else:
                    frame.put(xx, yy, "|", style)
                if k % 2 == 1:
                    frame.put(xx - 1, yy, "/", GREEN)
                    frame.put(xx + 1, yy, "\\", GREEN)
        for flower in self.flowers:
            fx, fy = flower["x"], flower["y"]
            sway = 1 if math.sin(self.time * 1.4 + fx * 0.4) > 0.4 else 0
            frame.put(fx + sway, fy, "*", flower["style"])
            frame.put(fx, fy + 1 if fy + 1 < frame.h else fy, "|", GREEN)

    def _draw_ground(self, frame: Frame) -> None:
        w, h = frame.w, frame.h
        gy = self.ground_y
        # Field rows between the horizon and the foreground.
        for y in range(self.horizon_y + 1, gy):
            for x in range(w):
                if (x + y * 3) % 5 == 0:
                    frame.put(x, y, "·" if (x // 2 + y) % 2 else ",", DIM if y % 2 else GREEN)
        # Fence behind the animals.
        if w >= 16 and gy - 1 > self.top:
            fy = gy - 1
            for x in range(w):
                frame.put(x, fy, "─" if x % 4 else "|", BROWN if x % 8 else WHITE)
                if x % 8 == 0 and fy - 1 > self.top:
                    frame.put(x, fy - 1, "|", BROWN)
        # Grass foreground.
        for x in range(w):
            wave = int(round(0.8 * math.sin(x * 0.4 + self.time * 1.2)))
            frame.put(x, gy, "▓" if (x + wave) % 3 else "▒", GREEN)
            for yy in range(gy + 1, h):
                frame.put(x, yy, "░" if (x * 3 + yy) % 4 else "·", DIM if (x + yy) % 2 else GREEN)

    def _draw_scene(self, frame: Frame) -> None:
        self._draw_sky(frame)
        self._draw_ground(frame)
        self._draw_crops(frame)
        self._draw_barn(frame)
        for tractor in self.tractors:
            tractor.draw(frame)
        for rabbit in self.rabbits:
            rabbit.draw(frame)
        for chicken in self.chickens:
            chicken.draw(frame)
        for butterfly in self.butterflies:
            butterfly.draw(frame)


def create(
    width: int,
    height: int,
    ascii_only: bool = False,
    rng: Optional[random.Random] = None,
    ui_visible: bool = True,
) -> FarmChannel:
    return FarmChannel(width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible)

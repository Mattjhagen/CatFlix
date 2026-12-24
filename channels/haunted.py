"""Channel 14: Haunted House.

A moonlit haunted mansion with slowly glowing windows, friendly drifting
ghosts, flapping bats, dangling and crawling spiders, spiderwebs, drifting
layers of fog, crooked trees, gravestones and pumpkins.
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
    ORANGE,
    PINK,
    RED,
    SKY,
    WHITE,
    YELLOW,
)
from sprites import draw_art, draw_spider

NAME = "Haunted House"
NUMBER = 14
TAGLINE = "A haunted mansion, bats, friendly ghosts, spiders, drifting fog, and moonlight."

BAT_UP = (
    "\\     /",
    " \\ ^ / ",
    "  (o)  ",
)
BAT_DOWN = (
    "  \\ /  ",
    "-- o --",
    "  / \\  ",
)
GHOST_ART = (
    "  ___  ",
    " /   \\ ",
    "( o o )",
    "|  ~  |",
    " \\___/ ",
)
GHOST_WAVE = (
    "  ___  ",
    " /   \\ ",
    "( o o )",
    "|  v  |",
    " \\___/ ",
)
PUMPKIN_ART = (
    "  _  ",
    " / \\ ",
    "(_o_)",
    "|___|",
)
GRAVE_ART = (
    "  _  ",
    " / \\ ",
    "|   |",
    "| R |",
    "|___|",
)


class Bat:
    def __init__(self, ch: "HauntedChannel") -> None:
        rng = ch.rng
        self.ch = ch
        self.dir = rng.choice((-1, 1))
        self.facing = self.dir
        self.x = rng.uniform(0.0, max(1.0, ch.w - 8.0)) if rng.random() < 0.6 else (-8.0 if self.dir > 0 else ch.w + 1.0)
        lo = float(ch.top + 1)
        hi = float(max(lo + 2.0, ch.ground_y - 12.0))
        self.base_y = rng.uniform(lo, hi)
        self.y = self.base_y
        self.amp = rng.uniform(1.0, 2.6)
        self.freq = rng.uniform(1.2, 2.4)
        self.vx = self.dir * rng.uniform(8.0, 14.0)
        self.style = rng.choice((PINK, MAGENTA, WHITE, SKY, DIM))
        self.phase = rng.uniform(0.0, 6.28)
        self.age = 0.0

    def _wrap(self) -> None:
        rng = self.ch.rng
        self.dir = rng.choice((-1, 1))
        self.facing = self.dir
        self.x = -8.0 if self.dir > 0 else float(self.ch.w + 1)
        lo = float(self.ch.top + 1)
        hi = float(max(lo + 2.0, self.ch.ground_y - 12.0))
        self.base_y = rng.uniform(lo, hi)
        self.y = self.base_y
        self.vx = self.dir * rng.uniform(8.0, 15.0)

    def update(self, dt: float) -> None:
        self.age += dt
        self.x += self.vx * dt
        self.y = self.base_y + math.sin(self.age * self.freq + self.phase) * self.amp + math.sin(self.age * 2.7 + self.phase) * 0.7
        self.y = max(float(self.ch.top), min(float(max(self.ch.top, self.ch.ground_y - 6)), self.y))
        if self.dir > 0 and self.x > self.ch.w + 2:
            self._wrap()
        elif self.dir < 0 and self.x + 7 < -2:
            self._wrap()

    def draw(self, frame: Frame) -> None:
        art = BAT_UP if int(self.age * 11.0 + self.phase) % 2 == 0 else BAT_DOWN
        draw_art(frame, art, int(round(self.x)), int(round(self.y)), self.style, self.facing)


class Ghost:
    def __init__(self, ch: "HauntedChannel") -> None:
        rng = ch.rng
        self.ch = ch
        self.dir = rng.choice((-1, 1))
        self.x = rng.uniform(2.0, max(3.0, ch.w - 10.0))
        lo = float(ch.top + 2)
        hi = float(max(lo + 2.0, ch.ground_y - 10.0))
        self.base_y = rng.uniform(lo, hi)
        self.y = self.base_y
        self.amp = rng.uniform(1.0, 2.4)
        self.freq = rng.uniform(0.7, 1.4)
        self.vx = self.dir * rng.uniform(3.0, 6.5)
        self.style = rng.choice((WHITE, CYAN, SKY, PINK, MAGENTA))
        self.phase = rng.uniform(0.0, 6.28)
        self.age = 0.0
        self.wave = 0.0

    def update(self, dt: float) -> None:
        self.age += dt
        self.wave += dt
        self.x += self.vx * dt
        width = 9.0
        if self.x < -width:
            self.x = float(self.ch.w + 1)
            self.dir = -1
        elif self.x > self.ch.w + 1:
            self.x = -width
            self.dir = 1
        self.y = self.base_y + math.sin(self.age * self.freq + self.phase) * self.amp
        self.y = max(float(self.ch.top), min(float(max(self.ch.top, self.ch.ground_y - 8)), self.y))

    def draw(self, frame: Frame) -> None:
        ix, iy = int(round(self.x)), int(round(self.y))
        art = GHOST_WAVE if math.sin(self.wave * 2.1 + self.phase) > 0.4 else GHOST_ART
        # Soft aura.
        for dx, dy in ((-4, 2), (5, 2), (-3, 0), (4, 0)):
            frame.put(ix + dx, iy + dy, "·", SKY if dx < 0 else DIM)
        draw_art(frame, art, ix, iy, self.style, self.dir)
        # Friendly eyes and little trailing wisps.
        eye_x = ix + (2 if self.dir > 0 else 4)
        frame.put(eye_x, iy + 2, "o", WHITE)
        frame.put(eye_x + 2, iy + 2, "o", WHITE)
        tail_x = ix + 3 + int(round(math.sin(self.age * 2.0 + self.phase) * 1.5))
        frame.put(tail_x, iy + 5, "~", self.style)
        frame.put(tail_x - 2, iy + 6, ".", DIM)
        frame.put(tail_x + 2, iy + 7, ".", DIM)


class HauntedSpider:
    def __init__(self, ch: "HauntedChannel", mode: str, x: float, anchor_y: float) -> None:
        rng = ch.rng
        self.ch = ch
        self.mode = mode
        self.x = float(x)
        self.anchor_y = float(anchor_y)
        self.y = anchor_y + 6.0
        self.dir = rng.choice((-1, 1))
        self.speed = rng.uniform(3.0, 6.0)
        self.amp = rng.uniform(2.0, 4.0)
        self.freq = rng.uniform(0.8, 1.6)
        self.phase = rng.uniform(0.0, 6.28)
        self.style = rng.choice((WHITE, SKY, PINK, CYAN))
        self.age = 0.0

    def update(self, dt: float) -> None:
        self.age += dt
        if self.mode == "dangle":
            self.y = self.anchor_y + 5.0 + math.sin(self.age * self.freq + self.phase) * self.amp
            self.y = max(self.anchor_y + 2.0, min(float(max(self.anchor_y + 3.0, self.ch.ground_y - 7)), self.y))
        else:
            self.x += self.dir * self.speed * dt
            lo, hi = 1.0, float(max(2, self.ch.w - 9))
            if self.x < lo:
                self.x = lo
                self.dir = 1
            elif self.x > hi:
                self.x = hi
                self.dir = -1
            self.y = self.anchor_y

    def draw(self, frame: Frame) -> None:
        ix, iy = int(round(self.x)), int(round(self.y))
        if self.mode == "dangle":
            top = int(round(self.anchor_y))
            for yy in range(max(0, top), min(frame.h, iy)):
                frame.put(ix + 4, yy, "|", WHITE if (yy % 4) else SKY)
        draw_spider(frame, ix, max(0, iy - 2), self.style, self.age * 8.0 + self.phase)


class HauntedChannel(BaseChannel):
    id = "haunted"
    number = NUMBER
    name = NAME
    tagline = TAGLINE

    def _init_scene(self) -> None:
        self.bats: List[Bat] = []
        self.ghosts: List[Ghost] = []
        self.spiders: List[HauntedSpider] = []
        self.fog: List[Dict[str, Any]] = []
        self.windows: List[Dict[str, Any]] = []
        self.stars: List[Dict[str, Any]] = []
        self.trees: List[Dict[str, Any]] = []
        self.gravestones: List[Dict[str, Any]] = []
        self.pumpkins: List[Dict[str, Any]] = []
        self.mansion: Dict[str, Any] = {}
        self.moon: Dict[str, Any] = {}
        self._rebuild_layout()
        for _ in range(max(3, min(7, self.w // 26 + 1))):
            self.bats.append(Bat(self))
        for _ in range(max(2, min(4, self.w // 45 + 1))):
            self.ghosts.append(Ghost(self))
        for i in range(max(2, min(4, self.w // 44 + 1))):
            self.spiders.append(
                HauntedSpider(self, "dangle", self.w * (0.35 + 0.12 * i), float(self.top + 2))
            )
        for i in range(max(1, min(2, self.w // 80 + 1))):
            self.spiders.append(
                HauntedSpider(self, "crawl", float(self.w - 14 - i * 12), float(self.ground_y - 7))
            )

    def _rebuild_layout(self) -> None:
        w, h = self.w, self.h
        rng = self.rng
        self.top = 2 if h >= 10 else 0
        self.ground_y = max(self.top + 2, min(h - 1, h - 3 if h >= 8 else h - 1))
        # Moon in the upper-right sky.
        self.moon = {"x": max(2, w - 12), "y": self.top + 2, "phase": rng.uniform(0.0, 6.28)}
        # Mansion in the middle.
        mw = max(8, min(32, w // 2)) if w >= 26 else max(4, min(10, w - 6))
        mh = max(4, min(10, self.ground_y - self.top - 3))
        mx = max(0, (w - mw) // 2 - (2 if w >= 46 else 0))
        my = min(self.ground_y - mh, max(self.top + 2, self.ground_y - mh))
        self.mansion = {"x": mx, "y": my, "w": mw, "h": mh}
        self.windows = []
        if w >= 20 and h >= 10:
            win_rows = [my + 2] if mh < 7 else [my + 2, my + 5]
            for wy in win_rows:
                if wy >= my + mh - 1:
                    continue
                for fx, wx in ((0.18, mx + int(mw * 0.18)), (0.5, mx + mw // 2 - 1), (0.78, mx + int(mw * 0.78))):
                    if 1 <= wx < w - 2:
                        self.windows.append(
                            {"x": wx, "y": wy, "phase": rng.uniform(0.0, 6.28), "lit": True, "style": YELLOW}
                        )
        self.stars = []
        for _ in range(max(12, min(50, w // 5))):
            self.stars.append(
                {
                    "x": rng.randrange(0, max(1, w)),
                    "y": rng.randrange(self.top, max(self.top + 1, int(self.ground_y * 0.55))),
                    "phase": rng.uniform(0.0, 6.28),
                    "style": rng.choice((WHITE, SKY, DIM)),
                }
            )
        # Fog banks drift across the lower half.
        self.fog = []
        for i in range(max(3, min(7, h // 5))):
            self.fog.append(
                {
                    "x": rng.uniform(-10.0, float(max(1, w))),
                    "y": rng.randint(max(self.top + 1, self.ground_y - 9), max(self.top + 2, self.ground_y - 1)),
                    "length": rng.randint(8, max(9, min(30, w // 3))),
                    "speed": rng.uniform(2.0, 5.5) * rng.choice((-1, 1)),
                    "style": rng.choice((DIM, SKY, BLUE)),
                    "phase": rng.uniform(0.0, 6.28),
                }
            )
        # Crooked dead trees at the sides.
        self.trees = []
        if w >= 30 and h >= 12:
            for tx in (rng.randint(3, max(4, w // 5)), rng.randint(max(4, w - w // 5), max(5, w - 4))):
                height = rng.randint(5, max(5, min(12, self.ground_y - self.top - 2)))
                self.trees.append({"x": tx, "height": height, "phase": rng.uniform(0.0, 6.28)})
        self.gravestones = []
        for i in range(max(1, min(4, w // 34))):
            gx = rng.randint(2, max(2, w - 7))
            self.gravestones.append({"x": gx, "style": rng.choice((DIM, SKY, WHITE)), "phase": rng.uniform(0.0, 6.28)})
        self.pumpkins = []
        for i in range(max(1, min(4, w // 36))):
            px = rng.randint(2, max(2, w - 5))
            self.pumpkins.append({"x": px, "style": ORANGE, "phase": rng.uniform(0.0, 6.28)})

    def _resize_scene(self) -> None:
        w, h = self.w, self.h
        self._rebuild_layout()
        for bat in self.bats:
            bat.base_y = max(float(self.top + 1), min(float(max(self.top + 3, self.ground_y - 12)), bat.base_y))
            bat.x = max(-8.0, min(float(w + 1), bat.x))
        for ghost in self.ghosts:
            ghost.base_y = max(float(self.top + 2), min(float(max(self.top + 4, self.ground_y - 10)), ghost.base_y))
            ghost.x = max(-9.0, min(float(w + 1), ghost.x))
        for spider in self.spiders:
            if spider.mode == "dangle":
                spider.x = max(1.0, min(float(max(2, w - 10)), spider.x))
                spider.anchor_y = max(float(self.top), min(float(max(self.top + 1, self.ground_y - 9)), spider.anchor_y))
            else:
                spider.x = max(1.0, min(float(max(2, w - 9)), spider.x))
                spider.anchor_y = float(max(self.top, min(h - 8, self.ground_y - 7)))
                spider.y = spider.anchor_y

    def _update_scene(self, dt: float) -> None:
        for bat in self.bats:
            bat.update(dt)
        for ghost in self.ghosts:
            ghost.update(dt)
        for spider in self.spiders:
            spider.update(dt)
        for bank in self.fog:
            bank["x"] += bank["speed"] * dt
            if bank["speed"] > 0 and bank["x"] > self.w + 4:
                bank["x"] = -float(bank["length"]) - 2
            elif bank["speed"] < 0 and bank["x"] + bank["length"] < -4:
                bank["x"] = float(self.w + 2)
        # Windows glow slowly; never a rapid flicker.
        for win in self.windows:
            light = math.sin(self.time * 0.55 + win["phase"])
            win["lit"] = light > -0.15
            win["style"] = YELLOW if win["lit"] else DIM

    def _draw_sky(self, frame: Frame) -> None:
        w, h = frame.w, frame.h
        for star in self.stars:
            if math.sin(self.time * 1.1 + star["phase"]) > -0.35:
                frame.put(star["x"], star["y"], "·" if star["style"] == DIM else "✦", star["style"])
        # Moon with a soft halo.
        mx, my = self.moon["x"], self.moon["y"]
        if w >= 22 and self.top + 5 < self.ground_y:
            moon_art = (
                "  ____  ",
                " /    \\ ",
                "|      |",
                " \\____/ ",
            )
            if self.ascii_only:
                frame.text(mx, my, " (  ) ", WHITE)
                frame.text(mx, my + 1, "  ()  ", WHITE)
            else:
                frame.text(mx, my, "  _--_  ", WHITE)
                frame.text(mx, my + 1, " /    \\ ", WHITE)
                frame.text(mx, my + 2, "| (    |", YELLOW)
                frame.text(mx, my + 3, " \\____/ ", WHITE)
            pulse = math.sin(self.time * 0.7 + self.moon["phase"])
            for dx, dy in ((-1, 1), (8, 1), (-1, 3), (8, 3), (3, -1), (4, 5)):
                if pulse > -0.4:
                    frame.put(mx + dx, my + dy, "·", SKY if (dx + dy) % 2 else DIM)

    def _draw_mansion(self, frame: Frame) -> None:
        m = self.mansion
        mx, my, mw, mh = m["x"], m["y"], m["w"], m["h"]
        if mw < 3 or mh < 2:
            return
        # Back roof peak and tower.
        roof_h = max(1, min(4, mh // 2))
        for i in range(roof_h):
            yy = my - roof_h + i
            if yy < 0:
                continue
            half = max(1, int(round((i + 1) * (mw / 2.0 + 1) / roof_h)))
            cx = mx + mw // 2
            left, right = cx - half, cx + half
            for xx in range(left, right + 1):
                if 0 <= xx < frame.w:
                    frame.put(xx, yy, "▒" if (xx + yy) % 2 else "▓", BLUE if i < roof_h - 1 else WHITE)
            frame.put(left, yy, "/", WHITE)
            frame.put(right, yy, "\\", WHITE)
        # Tower on the left third.
        tw = max(3, min(6, mw // 4))
        th = max(3, min(mh + 2, self.ground_y - self.top - 1))
        tx = mx + max(1, mw // 5)
        ty = min(self.ground_y - th, my - th + 2)
        ty = max(self.top, ty)
        frame.box(tx, ty, tw, min(th, self.ground_y - ty), WHITE, double=False)
        for yy in range(ty + 1, min(frame.h, ty + th - 1)):
            for xx in range(tx + 1, min(frame.w, tx + tw - 1)):
                frame.put(xx, yy, "▓" if (xx + yy) % 2 else "▒", BLUE)
        # Tower pointed roof.
        for i in range(2):
            yy = ty - 2 + i
            if yy < 0:
                continue
            frame.put(tx + i, yy, "/", WHITE)
            frame.put(tx + tw - 1 - i, yy, "\\", WHITE)
            for xx in range(tx + i, tx + tw - i):
                frame.put(xx, yy, "▒", DIM)
        # Main body.
        for yy in range(my, min(frame.h, my + mh)):
            for xx in range(mx, min(frame.w, mx + mw)):
                edge = yy == my or xx == mx or xx == mx + mw - 1 or yy == my + mh - 1
                if edge:
                    frame.put(xx, yy, "─" if yy in (my, my + mh - 1) else "│", WHITE if yy == my else DIM)
                else:
                    glyph = "▓" if (xx + yy) % 3 else "▒"
                    frame.put(xx, yy, glyph, BLUE if (xx + yy) % 2 else DIM)
        # Battlements along the roofline.
        for xx in range(mx, min(frame.w, mx + mw), 2):
            if my - 1 >= 0:
                frame.put(xx, my - 1, "▄", WHITE if (xx - mx) % 4 == 0 else DIM)
        # Door arch.
        dx = mx + mw // 2 - 1
        dy = my + mh - 3
        if dy > my and mw >= 8:
            frame.put(dx, dy, "▄", BROWN)
            frame.put(dx + 1, dy, "▄", BROWN)
            frame.put(dx, dy + 1, "█", BROWN)
            frame.put(dx + 1, dy + 1, "█", BROWN)
            frame.put(dx, dy + 2 if dy + 2 < my + mh else dy + 1, "█", BROWN)
            frame.put(dx + 1, dy + 2 if dy + 2 < my + mh else dy + 1, "█", BROWN)
            frame.put(dx + 1, dy + 1, "o", YELLOW)
        # Slowly glowing windows.
        for win in self.windows:
            wx, wy = win["x"], win["y"]
            if wy <= my or wy >= my + mh - 1:
                continue
            style = win["style"]
            frame.put(wx, wy, "▣" if win["lit"] and not frame.ascii_only else "█", style)
            frame.put(wx + 1, wy, "█", style)
            frame.put(wx, wy + 1, "█", DIM if not win["lit"] else style)
            frame.put(wx + 1, wy + 1, "█", DIM if not win["lit"] else style)
            if win["lit"]:
                frame.put(wx, wy - 1, "·", YELLOW)
        # Chimney with slow smoke puffs.
        if mw >= 14:
            cx = mx + mw - max(3, mw // 5)
            cy = my - roof_h - 1
            if cy >= 0:
                frame.put(cx, cy, "█", BROWN)
                frame.put(cx + 1, cy, "▓", BROWN)
                for k in range(4):
                    age = (self.time * 0.35 + k * 0.25) % 1.0
                    sx = cx + int(age * 5 * math.sin(k * 1.7 + self.time * 0.3))
                    sy = cy - 1 - int(age * 4)
                    if age < 0.8:
                        frame.put(sx, sy, "o" if age < 0.3 else "·", SKY if k % 2 else DIM)

    def _draw_tree(self, frame: Frame, tree: Dict[str, Any]) -> None:
        tx, height, phase = tree["x"], tree["height"], tree["phase"]
        base = self.ground_y - 1
        sway = int(round(math.sin(self.time * 0.7 + phase) * 1.2))
        for k in range(height):
            yy = base - k
            if yy < 0:
                break
            xx = tx + int(round(sway * (k / height) * 1.2))
            frame.put(xx, yy, "║" if k % 3 else "|", BROWN if k % 2 else DIM)
            if k > 1 and k % 3 == 1:
                direction = -1 if (k // 3) % 2 else 1
                for b in range(1, 4):
                    bx = xx + direction * b
                    by = yy - b // 2
                    frame.put(bx, by, "/" if direction < 0 else "\\", BROWN)
                    if b == 3:
                        frame.put(bx + direction, by + 1, "~" if b % 2 else "v", DIM)
        if base - height >= 0:
            for dx in (-2, -1, 0, 1, 2):
                frame.put(tx + dx + sway, base - height, "~" if abs(dx) != 2 else "v", DIM)

    def _draw_fog(self, frame: Frame, near: bool = True) -> None:
        for bank in self.fog:
            if (bank["style"] == DIM) != near:
                continue
            start = int(round(bank["x"]))
            y = bank["y"]
            length = bank["length"]
            for dx in range(length):
                x = start + dx
                if x < 0 or x >= frame.w or y < 0 or y >= frame.h:
                    continue
                n = (dx + int(self.time * 4.0) + int(self.time * 1.3)) % 7
                if n in (0, 3):
                    glyph, style = "~", bank["style"]
                elif n in (1, 5):
                    glyph, style = "·", DIM
                elif n == 2:
                    glyph, style = "░", DIM
                elif n == 4:
                    glyph, style = "-", bank["style"]
                else:
                    continue
                frame.put(x, y, glyph, style)

    def _draw_ground(self, frame: Frame) -> None:
        w, h = frame.w, frame.h
        gy = self.ground_y
        for x in range(w):
            wave = int(round(0.9 * math.sin(x * 0.2 + self.time * 0.3)))
            frame.put(x, gy, "▓" if (x + wave) % 3 else "▒", DIM if x % 5 else GREEN)
            for yy in range(gy + 1, h):
                frame.put(x, yy, "░" if (x * 3 + yy) % 4 else ".", DIM)
        for stone in self.gravestones:
            sx = stone["x"]
            for i, line in enumerate(GRAVE_ART):
                frame.text(sx, gy - len(GRAVE_ART) + 1 + i, line, stone["style"])
                break
            for i, line in enumerate(GRAVE_ART):
                yy = gy - len(GRAVE_ART) + 1 + i
                if yy >= max(self.top, gy - 8):
                    frame.text(sx - 1, yy, line, stone["style"])
        for pumpkin in self.pumpkins:
            px = pumpkin["x"]
            base = gy - len(PUMPKIN_ART) + 2
            for i, line in enumerate(PUMPKIN_ART):
                frame.text(px, base + i, line, pumpkin["style"])
            glow = math.sin(self.time * 1.2 + pumpkin["phase"])
            if glow > 0:
                frame.put(px + 2, base + 2, "o", YELLOW)

    def _draw_scene(self, frame: Frame) -> None:
        self._draw_sky(frame)
        self._draw_fog(frame, near=False)
        for tree in self.trees:
            self._draw_tree(frame, tree)
        self._draw_mansion(frame)
        self._draw_ground(frame)
        for spider in self.spiders:
            if spider.mode == "dangle":
                spider.draw(frame)
        for ghost in self.ghosts:
            ghost.draw(frame)
        for bat in self.bats:
            bat.draw(frame)
        for spider in self.spiders:
            if spider.mode == "crawl":
                spider.draw(frame)
        self._draw_fog(frame, near=True)


def create(
    width: int,
    height: int,
    ascii_only: bool = False,
    rng: Optional[random.Random] = None,
    ui_visible: bool = True,
) -> HauntedChannel:
    return HauntedChannel(width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible)

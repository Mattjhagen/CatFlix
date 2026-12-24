"""Channel 4: Bug Invasion."""

from __future__ import annotations

import math
import random
from typing import Any, Dict, List, Optional, Tuple

from engine import (
    BaseChannel,
    Frame,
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
from sprites import draw_ant, draw_beetle, draw_butterfly, draw_spider

NAME = "Bug Invasion"
NUMBER = 4
TAGLINE = "A miniature garden of flowers, grass, spiderwebs, butterflies, ants, beetles, and fireflies."


class Spider:
    W, H = 11, 5

    def __init__(self, ch: "BugInvasionChannel", x: Optional[float] = None, y: Optional[float] = None) -> None:
        rng = ch.rng
        self.ch = ch
        self.x = float(x if x is not None else rng.uniform(0, max(0, ch.w - self.W)))
        self.y = float(y if y is not None else rng.uniform(ch.top, max(ch.top, ch.h - self.H - 2)))
        angle = rng.uniform(0, math.tau)
        speed = rng.uniform(5.0, 9.0)
        self.vx = math.cos(angle) * speed
        self.vy = math.sin(angle) * speed
        self.style = rng.choice((WHITE, WHITE, YELLOW, CYAN))
        self.phase = rng.uniform(0.0, 8.0)
        self.turn = rng.uniform(0.5, 1.8)

    def update(self, dt: float) -> None:
        ch = self.ch
        self.phase += dt * 9.0
        self.turn -= dt
        if self.turn <= 0:
            self.turn = ch.rng.uniform(0.5, 1.8)
            angle = math.atan2(self.vy, self.vx) + ch.rng.uniform(-1.2, 1.2)
            speed = ch.rng.uniform(4.5, 9.0)
            self.vx = math.cos(angle) * speed
            self.vy = math.sin(angle) * speed
        self.x += self.vx * dt
        self.y += self.vy * dt
        max_x = float(max(0, ch.w - self.W))
        max_y = float(max(ch.top, ch.h - self.H - 2))
        if self.x < 0:
            self.x = 0.0
            self.vx = abs(self.vx)
        elif self.x > max_x:
            self.x = max_x
            self.vx = -abs(self.vx)
        if self.y < ch.top:
            self.y = float(ch.top)
            self.vy = abs(self.vy)
        elif self.y > max_y:
            self.y = max_y
            self.vy = -abs(self.vy)
        self.x = max(0.0, min(max_x, self.x))
        self.y = max(float(ch.top), min(max_y, self.y))


class Butterfly:
    W, H = 9, 5

    def __init__(self, ch: "BugInvasionChannel", x: Optional[float] = None, y: Optional[float] = None) -> None:
        rng = ch.rng
        self.ch = ch
        self.x = float(x if x is not None else rng.uniform(0, max(0, ch.w - self.W)))
        self.y = float(y if y is not None else rng.uniform(ch.top, max(ch.top, ch.h - self.H - 2)))
        self.style = rng.choice((YELLOW, PINK, CYAN, WHITE, BLUE))
        self.phase = rng.uniform(0.0, 8.0)
        self.turn = rng.uniform(0.15, 0.4)
        self._pick_velocity(initial=True)

    def _pick_velocity(self, initial: bool = False) -> None:
        rng = self.ch.rng
        angle = rng.uniform(0, math.tau)
        speed = rng.uniform(7.0, 14.0)
        self.vx = math.cos(angle) * speed
        if abs(self.vx) < 3.0:
            self.vx = (3.0 if self.vx >= 0 else -3.0) * rng.uniform(1.0, 1.8)
        self.vy = math.sin(angle) * rng.uniform(4.0, 9.0)
        self.turn = rng.uniform(0.12, 0.42)

    def update(self, dt: float) -> None:
        ch = self.ch
        rng = ch.rng
        self.phase += dt * 11.0
        self.turn -= dt
        if self.turn <= 0:
            self.turn = rng.uniform(0.12, 0.42)
            # A flutter is a sudden little burst, not a smooth glide.
            if rng.random() < 0.45:
                self.vx = -self.vx * rng.uniform(0.7, 1.3)
            self.vy = (rng.choice((-1, 1)) * rng.uniform(4.0, 10.0)) + math.sin(self.phase * 0.6) * 2.0
            self.vx += rng.uniform(-3.5, 3.5)
            self.vx = max(-15.0, min(15.0, self.vx))
        self.x += self.vx * dt
        self.y += self.vy * dt
        max_x = float(max(0, ch.w - self.W))
        max_y = float(max(ch.top, ch.h - self.H - 2))
        if self.x < 0:
            self.x = 0.0
            self.vx = abs(self.vx) * 0.9 + 1.0
        elif self.x > max_x:
            self.x = max_x
            self.vx = -abs(self.vx) * 0.9 - 1.0
        if self.y < ch.top:
            self.y = float(ch.top)
            self.vy = abs(self.vy)
        elif self.y > max_y:
            self.y = max_y
            self.vy = -abs(self.vy)
        self.x = max(0.0, min(max_x, self.x))
        self.y = max(float(ch.top), min(max_y, self.y))


class Fly:
    def __init__(self, ch: "BugInvasionChannel", x: Optional[float] = None, y: Optional[float] = None) -> None:
        rng = ch.rng
        self.ch = ch
        self.x = float(x if x is not None else rng.uniform(0, max(0, ch.w - 2)))
        self.y = float(y if y is not None else rng.uniform(ch.top, max(ch.top, ch.h - 3)))
        self.style = YELLOW if rng.random() < 0.65 else WHITE
        self.age = 0.0
        self.turn = rng.uniform(0.2, 0.7)
        self.trail: List[Tuple[float, float]] = []
        self._trail_accum = 0.0
        self._pick_velocity()

    def _pick_velocity(self) -> None:
        rng = self.ch.rng
        angle = rng.uniform(0, math.tau)
        speed = rng.uniform(24.0, 40.0)
        self.vx = math.cos(angle) * speed
        self.vy = math.sin(angle) * speed
        if abs(self.vx) < 12.0:
            self.vx = (12.0 if self.vx >= 0 else -12.0)
        self.turn = rng.uniform(0.22, 0.8)

    def update(self, dt: float) -> None:
        ch = self.ch
        self.age += dt
        self.turn -= dt
        if self.turn <= 0:
            # Flies make sudden, sharp direction changes.
            self._pick_velocity()
            if ch.rng.random() < 0.4:
                self.vx = -self.vx
        self.x += self.vx * dt
        self.y += self.vy * dt
        max_x = float(max(0, ch.w - 1))
        max_y = float(max(ch.top, ch.h - 2))
        if self.x < 0:
            self.x = 0.0
            self.vx = abs(self.vx)
        elif self.x > max_x:
            self.x = max_x
            self.vx = -abs(self.vx)
        if self.y < ch.top:
            self.y = float(ch.top)
            self.vy = abs(self.vy)
        elif self.y > max_y:
            self.y = max_y
            self.vy = -abs(self.vy)
        self._trail_accum += dt
        if self._trail_accum >= 0.035:
            self._trail_accum = 0.0
            self.trail.append((self.x, self.y))
            if len(self.trail) > 5:
                self.trail = self.trail[-5:]


class EdgeCrawler:
    """A beetle or ant walking clockwise or anticlockwise around the screen edge."""

    def __init__(self, ch: "BugInvasionChannel", kind: str = "ant", s: Optional[float] = None, direction: Optional[int] = None) -> None:
        rng = ch.rng
        self.ch = ch
        self.kind = kind
        self.direction = direction if direction in (-1, 1) else rng.choice((-1, 1))
        self.speed = rng.uniform(5.0, 9.0) if kind == "beetle" else rng.uniform(8.0, 14.0)
        self.style = rng.choice((ORANGE, YELLOW, BROWN)) if kind == "beetle" else rng.choice((BROWN, BROWN, WHITE, ORANGE))
        self.phase = rng.uniform(0.0, 8.0)
        perimeter = ch.edge_perimeter()
        self.s = float(s if s is not None else rng.uniform(0.0, max(0.001, perimeter)))

    def update(self, dt: float) -> None:
        ch = self.ch
        self.phase += dt * (8.0 if self.kind == "beetle" else 13.0)
        perimeter = ch.edge_perimeter()
        if perimeter <= 0:
            return
        self.s = (self.s + self.direction * self.speed * dt) % perimeter


class BugInvasionChannel(BaseChannel):
    id = "bugs"
    number = NUMBER
    name = NAME
    tagline = TAGLINE

    LIMITS = {"spider": 14, "butterfly": 14, "fly": 14, "beetle": 10, "ant": 20}

    def _init_scene(self) -> None:
        self.spiders: List[Spider] = []
        self.butterflies: List[Butterfly] = []
        self.flies: List[Fly] = []
        self.crawlers: List[EdgeCrawler] = []
        self._rebuild_layout()
        self._init_population()

    def _rebuild_layout(self) -> None:
        w, h = self.w, self.h
        rng = self.rng
        self.top_value = self.top
        self.floor_y = max(self.top + 4, h - 5) if h >= 14 else max(self.top + 1, h - 2)
        self.garden_top = max(self.top + 2, self.floor_y - 10)

        # Sparse sky sparkle and pollen specks in the air.
        self.air_dots: List[Tuple[int, int, int, float]] = []
        for _ in range(max(12, min(80, (w * h) // 55))):
            ax = rng.randrange(0, max(1, w))
            ay = rng.randrange(self.top, max(self.top + 1, self.floor_y - 2))
            self.air_dots.append((ax, ay, rng.choice((DIM, BLUE, SKY)), rng.uniform(0.0, 6.28)))

        # Drifting clouds near the top.
        self.garden_clouds: List[Dict[str, Any]] = []
        for i in range(max(2, min(4, w // 34))):
            self.garden_clouds.append(
                {
                    "x": rng.uniform(0.0, 1.0), "y": max(self.top + 1, rng.randint(1, max(2, h // 10))),
                    "speed": rng.uniform(0.6, 1.4), "length": rng.randint(8, 15), "phase": rng.uniform(0.0, 6.28),
                }
            )

        # Leafy bushes framing the bottom-left and bottom-right of the garden.
        self.bushes: List[Dict[str, Any]] = []
        bush_count = 2 if w >= 54 else 1
        for bi in range(bush_count):
            bw = rng.randint(8, max(9, min(15, w // 7)))
            bx = 1 if bi == 0 else w - bw - 1
            bh = rng.randint(3, max(4, min(6, self.floor_y - self.top - 3)))
            self.bushes.append(
                {"x": bx, "w": bw, "h": bh, "base": self.floor_y,
                 "style": rng.choice((GREEN, DIM, GREEN)), "phase": rng.uniform(0.0, 6.28),
                 "flowers": (PINK if bi == 0 else YELLOW)}
            )

        # Tall wildflowers rooted along the garden floor.
        self.flowers: List[Dict[str, Any]] = []
        flower_count = max(3, min(9, w // 13))
        for fi in range(flower_count):
            fx = int((fi + 0.5) * w / flower_count) + rng.randint(-3, 3)
            fx = max(3, min(w - 4, fx))
            # Keep tall flowers out of the corners where the bushes sit.
            if self.bushes and any(b["x"] <= fx <= b["x"] + b["w"] for b in self.bushes):
                fx = max(4, min(w - 5, fx + self.bushes[0]["w"] + 2))
            max_h = max(3, min(8, self.floor_y - self.garden_top))
            self.flowers.append(
                {
                    "x": fx, "h": rng.randint(max(3, max_h - 3), max_h),
                    "style": (PINK, YELLOW, RED, CYAN, MAGENTA, WHITE)[fi % 6],
                    "center": (YELLOW, WHITE, ORANGE, YELLOW, YELLOW, PINK)[fi % 6],
                    "kind": fi % 3, "phase": rng.uniform(0.0, 6.28),
                }
            )

        # Grass blades along the garden floor.
        self.grass_blades: List[Tuple[int, int, float, int]] = []
        for gx in range(0, max(1, w), 2):
            if rng.random() < 0.78:
                self.grass_blades.append(
                    (gx + rng.randint(-1, 1), rng.randint(1, 3), rng.uniform(0.0, 6.28), rng.choice((GREEN, GREEN, DIM, CYAN)))
                )

        # Fireflies drifting lazily above the flowers, each with a glow pulse.
        self.fireflies: List[Dict[str, Any]] = []
        for i in range(max(4, min(14, w // 10))):
            self.fireflies.append(
                {
                    "fx": rng.uniform(0.04, 0.96), "fy": rng.uniform(0.16, 0.86),
                    "phase": rng.uniform(0.0, 6.28), "speed": rng.uniform(0.25, 0.65),
                    "style": (YELLOW, GREEN, CYAN, YELLOW)[i % 4],
                }
            )

    def _init_population(self) -> None:
        w = self.w
        for _ in range(min(6, max(3, w // 30 + 1))):
            self.spiders.append(Spider(self))
        for _ in range(min(5, max(2, w // 35 + 1))):
            self.butterflies.append(Butterfly(self))
        for _ in range(3 if w < 60 else 4):
            self.flies.append(Fly(self))
        for i in range(max(2, min(5, w // 35))):
            s = i * self.edge_perimeter() / max(1, max(2, min(5, w // 35))) + 3
            self.crawlers.append(EdgeCrawler(self, "beetle", s=s, direction=1))
        ant_count = max(3, min(10, w // 18))
        for i in range(ant_count):
            s = i * self.edge_perimeter() / max(1, ant_count) + 6
            self.crawlers.append(EdgeCrawler(self, "ant", s=s, direction=1 if i % 2 == 0 else -1))

    @property
    def top(self) -> int:
        return 1 if self.h > 8 else 0

    def edge_perimeter(self) -> float:
        rw = self.w - 3
        rh = self.h - 3
        if rw <= 0 or rh <= 0:
            return 0.0
        return float(2 * (rw + rh))

    def _edge_point(self, s: float) -> Tuple[float, float]:
        w, h = self.w, self.h
        rw = w - 3
        rh = h - 3
        if rw <= 0 or rh <= 0:
            return w / 2.0, h / 2.0
        s = s % (2 * (rw + rh))
        if s < rw:
            return 1.0 + s, 1.0
        if s < rw + rh:
            return float(w - 2), 1.0 + (s - rw)
        if s < 2 * rw + rh:
            return float(w - 2 - (s - rw - rh)), float(h - 2)
        return 1.0, float(h - 2 - (s - 2 * rw - rh))

    def total_bugs(self) -> int:
        return len(self.spiders) + len(self.butterflies) + len(self.flies) + len(self.crawlers)

    def _resize_scene(self) -> None:
        old_perimeter = max(1.0, float(2 * (max(0, self.w - 3) + max(0, self.h - 3))))
        self._rebuild_layout()
        for spider in self.spiders:
            spider.x = max(0.0, min(float(max(0, self.w - Spider.W)), spider.x))
            spider.y = max(float(self.top), min(float(max(self.top, self.h - Spider.H - 2)), spider.y))
        for butterfly in self.butterflies:
            butterfly.x = max(0.0, min(float(max(0, self.w - Butterfly.W)), butterfly.x))
            butterfly.y = max(float(self.top), min(float(max(self.top, self.h - Butterfly.H - 2)), butterfly.y))
        for fly in self.flies:
            fly.x = max(0.0, min(float(max(0, self.w - 1)), fly.x))
            fly.y = max(float(self.top), min(float(max(self.top, self.h - 2)), fly.y))
            fly.trail = []
        perimeter = self.edge_perimeter()
        for crawler in self.crawlers:
            frac = (crawler.s % old_perimeter) / old_perimeter if old_perimeter > 0 else 0.0
            crawler.s = frac * perimeter

    def add_bugs(self, count: int = 4) -> None:
        for _ in range(max(0, int(count))):
            kind = self.rng.choice(("spider", "butterfly", "fly", "beetle", "ant", "butterfly", "spider"))
            if kind == "spider":
                if len(self.spiders) >= self.LIMITS[kind]:
                    self.spiders.pop(0)
                self.spiders.append(Spider(self))
            elif kind == "butterfly":
                if len(self.butterflies) >= self.LIMITS[kind]:
                    self.butterflies.pop(0)
                self.butterflies.append(Butterfly(self))
            elif kind == "fly":
                if len(self.flies) >= self.LIMITS[kind]:
                    self.flies.pop(0)
                self.flies.append(Fly(self))
            else:
                max_for_kind = self.LIMITS[kind]
                same = [c for c in self.crawlers if c.kind == kind]
                if len(same) >= max_for_kind:
                    self.crawlers.remove(same[0])
                self.crawlers.append(EdgeCrawler(self, kind))

    def _update_scene(self, dt: float) -> None:
        for spider in self.spiders:
            spider.update(dt)
        for butterfly in self.butterflies:
            butterfly.update(dt)
        for fly in self.flies:
            fly.update(dt)
        for crawler in self.crawlers:
            crawler.update(dt)

    def _draw_web_at(self, frame: Frame, cx: int, cy: int, span_x: int, span_y: int, phase: float) -> None:
        spokes = [(-span_x, 0), (-int(span_x * 0.62), int(span_y * 0.55)), (0, span_y)]
        for dx, dy in spokes:
            steps = max(abs(dx), abs(dy), 1)
            for k in range(2, steps + 1, 2):
                px = cx + int(round(dx * k / steps))
                py = cy + int(round(dy * k / steps))
                frame.put(px, py, "·", SKY)
        for frac in (0.3, 0.52, 0.74, 0.95):
            for a in range(len(spokes) - 1):
                ax, ay = spokes[a]
                bx, by = spokes[a + 1]
                for t in range(0, 5):
                    u = t / 4.0
                    px = cx + int(round((ax * (1 - u) + bx * u) * frac))
                    py = cy + int(round((ay * (1 - u) + by * u) * frac))
                    frame.put(px, py, "+" if t in (0, 4) else "─", DIM if t % 2 else SKY)
                    if t == 2 and math.sin(self.time * 1.7 + phase + frac * 4.0) > 0.55:
                        frame.put(px, py, "✦", WHITE)
        frame.put(cx - 2, cy + 1, "(o)" if int(self.time * 3 + phase) % 2 == 0 else "(O)", YELLOW)

    def _draw_web(self, frame: Frame) -> None:
        w, h = frame.w, frame.h
        if w < 32 or h < 12:
            return
        cx, cy = w - 3, 2
        self._draw_web_at(frame, cx, cy, min(18, w // 3), min(8, h // 4), 0.0)
        # A second, smaller garden web in the upper-left on wider terminals.
        if w >= 88 and h >= 24:
            self._draw_web_at(frame, 3, 3, min(11, w // 7), min(5, h // 6), 1.9)
            frame.put(4, 4, "o", WHITE)
            frame.put(5, 5, "·", SKY)

    def _draw_garden_background(self, frame: Frame) -> None:
        w, h = frame.w, frame.h
        top = self.top
        floor = self.floor_y
        # Soft sky specks, pollen, and tiny glints.
        for ax, ay, style, phase in self.air_dots:
            if ay >= floor - 1:
                continue
            if math.sin(self.time * 1.1 + phase) > -0.6:
                frame.put(ax, ay, "·" if style != BLUE else "✦", style)

        # Sun peeking over the garden.
        if w >= 48 and h >= 16:
            sx, sy = max(4, w - 14), max(top + 1, 2)
            for k in range(8):
                ang = self.time * 0.2 + k * math.pi / 4
                rx = int(round(sx + 2 + math.cos(ang) * 4.0))
                ry = int(round(sy + 1 + math.sin(ang) * 2.0))
                if top <= ry < self.garden_top:
                    frame.put(rx, ry, "+" if k % 2 else "·", YELLOW if k % 2 else ORANGE)
            frame.put(sx + 2, sy + 1, "●", YELLOW)
            frame.put(sx + 1, sy + 1, "(", ORANGE)
            frame.put(sx + 3, sy + 1, ")", ORANGE)

        # Slow drifting clouds.
        for cloud in self.garden_clouds:
            span = w + 26
            cx = (cloud["x"] * span + self.time * cloud["speed"]) % span - 13
            ix, iy = int(cx), max(top + 1, cloud["y"])
            n = cloud["length"]
            for k in range(0, n, 2):
                frame.put(ix + k, iy, "≈" if k % 4 == 0 else "~", SKY)
            for k in range(2, n - 1, 3):
                frame.put(ix + k, iy - 1, "(" if k % 3 else ".", SKY if k % 2 else DIM)
            frame.put(ix + n // 2, iy + 1, "~", SKY)
            frame.put(ix + n // 3, iy + 1, "·", DIM)

        # Lawn and soil strip: rich green rows with a soft grassy edge.
        for x in range(w):
            if (x + int(self.time * 0.8)) % 11 == 0:
                frame.put(x, floor, "~", GREEN)
            else:
                frame.put(x, floor, "▁", GREEN if x % 4 else DIM)
            if floor + 1 < h - 1:
                if x % 3 == 0:
                    frame.put(x, floor + 1, "·", GREEN if x % 2 else DIM)
                elif x % 7 == 0:
                    frame.put(x, floor + 1, "'", DIM)
            if floor + 2 < h - 1 and x % 5 == 0:
                frame.put(x, floor + 2, "·", DIM)
            if floor + 3 < h - 1 and x % 11 == 0:
                frame.put(x, floor + 3, "·", DIM)

        # Grass blades bending in a gentle breeze.
        for gx, gh, phase, style in self.grass_blades:
            sway = int(round(math.sin(self.time * 1.7 + phase) * 0.8))
            for k in range(gh):
                yy = floor - 1 - k
                if yy <= top:
                    break
                ch = "/" if (k + gx) % 2 else "\\"
                frame.put(gx + (sway if k == gh - 1 else 0), yy, ch, style)

        # Leafy bushes in the lower corners.
        for bush in self.bushes:
            bx, bw, bh, base = bush["x"], bush["w"], bush["h"], bush["base"]
            for row in range(bh):
                yy = base - bh + 1 + row
                if yy < top + 1 or yy >= base:
                    continue
                inset = max(0, (bh - 1 - row) // 2)
                for col in range(inset, bw - inset):
                    if (col + row) % 4 == 0:
                        ch, st = "&", GREEN
                    elif (col * 3 + row) % 7 == 0:
                        ch, st = "%", DIM
                    else:
                        ch, st = "✧", bush["style"]
                    sway = int(round(math.sin(self.time * 1.1 + bush["phase"] + col * 0.2) * 0.6))
                    if 0 <= bx + col + sway < w:
                        frame.put(bx + col + sway, yy, ch, st)
            for k in range(3):
                fx = bx + 2 + (k * max(1, bw - 4)) // 3
                fy = base - bh + (k % 2)
                if top + 1 <= fy < base:
                    frame.put(fx, fy, "o", bush["flowers"])

        # Tall wildflowers with stems, leaves, and layered petals.
        for flower in self.flowers:
            fx, fh, style = flower["x"], flower["h"], flower["style"]
            sway = int(round(math.sin(self.time * 1.25 + flower["phase"]) * 0.9))
            for j in range(fh):
                yy = floor - 1 - j
                if yy <= top:
                    break
                px = fx + (sway if j >= fh - 2 else 0)
                frame.put(px, yy, "|", GREEN)
                if j == 1 or (j == fh // 2 and fh >= 5):
                    side = -1 if j % 2 == 0 else 1
                    frame.put(px + side, yy, "/" if side < 0 else "\\", GREEN)
                    frame.put(px + side * 2, yy - 1, "*" if side < 0 else "~", GREEN)
            top_y = floor - fh
            if top_y > top:
                px = fx + sway
                center = flower["center"]
                if flower["kind"] == 0:
                    frame.put(px - 1, top_y, "(", style)
                    frame.put(px, top_y, "●" if not self.ascii_only else "o", center)
                    frame.put(px + 1, top_y, ")", style)
                    frame.put(px, top_y - 1, "*", style)
                    frame.put(px - 1, top_y + 1, "(", style)
                    frame.put(px + 1, top_y + 1, ")", style)
                elif flower["kind"] == 1:
                    frame.put(px, top_y, "✦" if not self.ascii_only else "*", style)
                    frame.put(px - 1, top_y, "o", center)
                    frame.put(px + 1, top_y, "o", center)
                    frame.put(px, top_y - 1, "o", style)
                    frame.put(px, top_y + 1, "o", style)
                else:
                    frame.put(px - 1, top_y, "\\", style)
                    frame.put(px + 1, top_y, "/", style)
                    frame.put(px, top_y, "♦" if not self.ascii_only else "*", center)
                    frame.put(px, top_y - 1, "o", style)

        # Fireflies: drifting glows above the flower bed.
        for i, firefly in enumerate(self.fireflies):
            span_y = max(1, floor - self.garden_top)
            fx = int(w * firefly["fx"] + math.sin(self.time * firefly["speed"] + firefly["phase"]) * w * 0.06)
            fy = int(self.garden_top + ((firefly["fy"] + math.sin(self.time * 0.4 + i) * 0.05) % 1.0) * span_y)
            fx = max(1, min(w - 2, fx))
            fy = max(top + 1, min(floor - 1, fy))
            pulse = 0.5 + 0.5 * math.sin(self.time * 2.4 + i * 1.3)
            if pulse > 0.35:
                frame.put(fx, fy, "●" if not self.ascii_only else "o", firefly["style"])
                if pulse > 0.75:
                    for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                        frame.put(fx + dx, fy + dy, "·", firefly["style"])
            else:
                frame.put(fx, fy, "·", firefly["style"])

    def _draw_crawler(self, frame: Frame, crawler: EdgeCrawler) -> None:
        px, py = self._edge_point(crawler.s)
        if crawler.kind == "beetle":
            x = int(round(px)) - 4
            y = int(round(py)) - 1
            x = max(0, min(max(0, frame.w - 10), x))
            y = max(0, min(max(0, frame.h - 3), y))
            draw_beetle(frame, x, y, crawler.style, crawler.phase, crawler.direction)
        else:
            x = int(round(px)) - 1
            y = int(round(py))
            x = max(0, min(max(0, frame.w - 3), x))
            y = max(0, min(frame.h - 1, y))
            draw_ant(frame, x, y, crawler.style, crawler.phase)

    def _draw_scene(self, frame: Frame) -> None:
        w, h = frame.w, frame.h
        self._draw_garden_background(frame)
        self._draw_web(frame)

        for crawler in self.crawlers:
            self._draw_crawler(frame, crawler)

        for spider in self.spiders:
            draw_spider(frame, int(round(spider.x)), int(round(spider.y)), spider.style, spider.phase)

        for butterfly in self.butterflies:
            draw_butterfly(frame, int(round(butterfly.x)), int(round(butterfly.y)), butterfly.style, butterfly.phase)

        for fly in self.flies:
            for i, (tx, ty) in enumerate(fly.trail):
                frame.put(int(round(tx)), int(round(ty)), "·", SKY if i < len(fly.trail) // 2 else DIM)
            fx, fy = int(round(fly.x)), int(round(fly.y))
            frame.put(fx, fy, "•", fly.style)
            frame.put(fx + 1, fy - 1, "·", WHITE)
            frame.put(fx - 1, fy + 1, "·", SKY)


def create(
    width: int,
    height: int,
    ascii_only: bool = False,
    rng: Optional[random.Random] = None,
    ui_visible: bool = True,
) -> BugInvasionChannel:
    return BugInvasionChannel(width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible)

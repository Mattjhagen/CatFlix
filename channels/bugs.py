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
TAGLINE = "Spiders, butterflies, beetles, ants, and sudden flies."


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
        self._init_population()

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
        self.top_value = self.top
        old_perimeter = max(1.0, float(2 * (max(0, self.w - 3) + max(0, self.h - 3))))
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

    def _draw_web(self, frame: Frame) -> None:
        w, h = frame.w, frame.h
        if w < 32 or h < 12:
            return
        cx, cy = w - 3, 2
        span_x = min(18, w // 3)
        span_y = min(8, h // 4)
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
        # One tiny resident spider sits near the web's centre, waving its legs.
        frame.put(cx - 2, cy + 1, "(o)" if int(self.time * 3) % 2 == 0 else "(O)", YELLOW)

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
        # Faint dotted wall texture.
        for y in range(2, h - 1, 3):
            for x in range(1 + (y % 2), w, 4):
                frame.put(x, y, "·", DIM)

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

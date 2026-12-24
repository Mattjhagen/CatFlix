"""Channel 2: Bird Watch."""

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
    DIM,
    GREEN,
    ORANGE,
    RED,
    SKY,
    WHITE,
    YELLOW,
)
from sprites import FEATHER_GLYPHS, draw_bird

NAME = "Bird Watch"
NUMBER = 2
TAGLINE = "Flapping wings, landing branches, and drifting feathers."

BIRD_W = 12
BIRD_H = 5
PERCH_H = 4
MAX_FEATHERS = 28


class Feather:
    def __init__(self, x: float, y: float, style: int, rng: random.Random) -> None:
        self.x = float(x)
        self.y = float(y)
        self.style = style
        self.glyph = rng.choice(FEATHER_GLYPHS)
        self.vx = rng.uniform(-4.0, 4.0)
        self.vy = rng.uniform(2.2, 4.8)
        self.sway = rng.uniform(3.0, 6.0)
        self.phase = rng.uniform(0.0, 6.28)
        self.age = 0.0
        self.life = 10.0

    def update(self, dt: float) -> None:
        self.age += dt
        self.life -= dt
        self.x += (self.vx + math.sin(self.age * 2.6 + self.phase) * self.sway) * dt
        self.y += (self.vy + 0.35 * math.sin(self.age * 1.7 + self.phase)) * dt


class Bird:
    def __init__(self, channel: "BirdWatchChannel", x: float, y: float, facing: int, style: int) -> None:
        rng = channel.rng
        self.channel = channel
        self.x = float(x)
        self.y = float(y)
        self.facing = facing
        self.style = style
        self.phase = rng.uniform(0.0, 6.28)
        self.age = rng.uniform(0.0, 5.0)
        self.vx = facing * rng.uniform(9.0, 15.0)
        self.base_y = float(y)
        self.cruise_y = float(y)
        self.bob = rng.uniform(0.7, 2.2)
        self.state = "fly"
        self.timer = rng.uniform(0.5, 2.2)
        self.target_x = 0.0
        self.target_y = 0.0
        self.perch_timer = 0.0
        self.dead = False

    def _choose_landing(self) -> bool:
        ch = self.channel
        branches = ch.branches
        if not branches:
            return False
        options: List[Dict[str, int]] = []
        for b in branches:
            lo = b["x1"] + 1
            hi = b["x2"] - (BIRD_W - 2)
            if hi < lo:
                continue
            if self.facing > 0 and hi > self.x + 3:
                options.append(b)
            elif self.facing < 0 and lo < self.x - 3:
                options.append(b)
        if not options:
            return False
        branch = ch.rng.choice(options)
        lo = branch["x1"] + 1
        hi = max(lo, branch["x2"] - (BIRD_W - 2))
        if self.facing > 0:
            tx = ch.rng.uniform(max(lo, self.x + 4), hi) if hi >= max(lo, self.x + 4) else lo
        else:
            tx = ch.rng.uniform(lo, min(hi, self.x - 4)) if min(hi, self.x - 4) >= lo else hi
        tx = max(0.0, min(float(max(0, ch.w - BIRD_W - 1)), tx))
        self.target_x = tx
        self.target_y = float(branch["y"] - PERCH_H + 1)
        return True

    def _take_off(self) -> None:
        rng = self.channel.rng
        self.state = "fly"
        self.facing = 1 if self.x < self.channel.w * 0.5 else -1
        self.vx = self.facing * rng.uniform(10.0, 16.0)
        self.base_y = self.y
        self.cruise_y = rng.uniform(self.channel.sky_top, self.channel.sky_bottom)
        self.age = 0.0
        self.bob = rng.uniform(0.8, 2.0)
        self.timer = rng.uniform(1.0, 2.2)

    def update(self, dt: float) -> bool:
        """Advance the bird.  Returns True when it should drop a feather."""
        ch = self.channel
        rng = ch.rng
        drop_feather = False
        self.phase += dt * 10.0

        if self.state == "perched":
            self.perch_timer -= dt
            if self.perch_timer <= 0:
                self._take_off()
            elif rng.random() < dt * 0.10:
                drop_feather = True
            return drop_feather

        if self.state == "to_perch":
            dx, dy = self.target_x - self.x, self.target_y - self.y
            dist = math.hypot(dx, dy)
            speed = max(8.0, abs(self.vx) * 1.15 + 3.0)
            if dist <= 0.8:
                self.x, self.y = self.target_x, self.target_y
                self.state = "perched"
                self.perch_timer = rng.uniform(3.5, 8.5)
                self.vx = 0.0
                if rng.random() < 0.7:
                    # Looking around while sitting on the branch.
                    self.facing = rng.choice((-1, 1))
            else:
                step = min(dist, speed * dt)
                self.x += dx / dist * step
                self.y += dy / dist * step
                if abs(dx) > 0.2:
                    self.facing = 1 if dx > 0 else -1
            return drop_feather

        # Flying.
        self.age += dt
        self.timer -= dt
        self.base_y += (self.cruise_y - self.base_y) * min(1.0, dt * 1.5)
        self.y = self.base_y + math.sin(self.age * 1.9 + self.phase * 0.25) * self.bob
        self.x += self.vx * dt
        if self.timer <= 0:
            if rng.random() < 0.7 and self._choose_landing():
                self.state = "to_perch"
                self.timer = 6.0
            else:
                self.timer = rng.uniform(0.6, 1.4)
        if rng.random() < dt * 0.025:
            drop_feather = True
        if self.x > ch.w + 2 or self.x + BIRD_W < -2:
            self.dead = True
        return drop_feather


class BirdWatchChannel(BaseChannel):
    id = "birds"
    number = NUMBER
    name = NAME
    tagline = TAGLINE

    def _init_scene(self) -> None:
        self.feathers: List[Feather] = []
        self.branches: List[Dict[str, int]] = []
        self.birds: List[Bird] = []
        self.clouds: List[Dict[str, Any]] = []
        self.stars: List[Dict[str, Any]] = []
        self._rebuild_layout()
        count = min(6, max(3, self.w // 24 + 2))
        for _ in range(count):
            self.birds.append(self._new_flying_bird(initial=True))
        if self.branches:
            self._add_perched_bird()
        self.feather_timer = self.rng.uniform(2.0, 5.0)

    def _rebuild_layout(self) -> None:
        w, h = self.w, self.h
        rng = self.rng
        self.sky_top = 1 if h > 8 else 0
        self.branches = []
        if w >= 24 and h >= 14:
            branch_count = 2 if (w < 50 or h < 17) else (3 if (w < 100 or h < 30) else 4)
            low = max(self.sky_top + 7, int(h * 0.50))
            high = max(low, h - 4)
            branch_count = min(branch_count, high - low + 1)
            if branch_count > 0:
                ys: List[int] = []
                for i in range(branch_count):
                    frac = i / max(1, branch_count - 1)
                    y = int(round(low + frac * (high - low)))
                    if i not in (0, branch_count - 1):
                        y += rng.randint(-1, 1)
                    ys.append(max(self.sky_top + 5, min(h - 3, y)))
                for y in sorted(set(ys)):
                    bw = rng.randint(max(14, int(w * 0.20)), min(w - 4, max(20, int(w * 0.42))))
                    bw = min(bw, w - 4)
                    if bw < 10:
                        continue
                    x1 = rng.randint(1, max(1, w - bw - 2))
                    x2 = min(w - 2, x1 + bw - 1)
                    self.branches.append({"x1": x1, "x2": x2, "y": y})
        if self.branches:
            self.sky_bottom = max(self.sky_top + 1, self.branches[0]["y"] - 8)
        else:
            self.sky_bottom = max(self.sky_top + 1, h - 7)
        self.sky_bottom = min(self.sky_bottom, max(self.sky_top + 1, h - 7))

        # Soft clouds near the top, built from short wavy runs.
        self.clouds = []
        cloud_count = max(2, min(5, w // 32))
        for _ in range(cloud_count):
            self.clouds.append(
                {
                    "x": rng.uniform(0.0, max(1.0, float(w))),
                    "y": rng.randint(1, max(2, max(3, int(h * 0.28)))),
                    "speed": rng.uniform(0.8, 2.2),
                    "length": rng.randint(8, 16),
                    "phase": rng.uniform(0.0, 6.28),
                }
            )

        self.stars = []
        star_count = min(30, max(6, w // 7))
        for _ in range(star_count):
            self.stars.append(
                {
                    "x": rng.randrange(0, max(1, w)),
                    "y": rng.randrange(self.sky_top, max(self.sky_top + 1, int(h * 0.45))),
                    "phase": rng.uniform(0.0, 6.28),
                    "style": rng.choice((DIM, SKY, BLUE)),
                }
            )

    def _new_flying_bird(self, initial: bool = False) -> Bird:
        rng = self.rng
        facing = rng.choice((-1, 1))
        if initial:
            x = rng.uniform(0, max(0, self.w - BIRD_W))
        else:
            x = -BIRD_W if facing > 0 else float(self.w + 1)
        y = rng.uniform(self.sky_top, self.sky_bottom)
        style = rng.choice((CYAN, CYAN, WHITE, YELLOW, BLUE, RED))
        return Bird(self, x, y, facing, style)

    def _add_perched_bird(self) -> None:
        if not self.branches:
            return
        b = self.rng.choice(self.branches)
        lo = b["x1"] + 1
        hi = max(lo, b["x2"] - (BIRD_W - 2))
        x = self.rng.uniform(lo, hi) if hi > lo else float(lo)
        bird = Bird(self, x, float(b["y"] - PERCH_H + 1), self.rng.choice((-1, 1)), self.rng.choice((CYAN, WHITE, YELLOW, RED)))
        bird.state = "perched"
        bird.perch_timer = self.rng.uniform(3.0, 7.5)
        bird.vx = 0.0
        self.birds.append(bird)

    def _resize_scene(self) -> None:
        self._rebuild_layout()
        for bird in self.birds:
            bird.x = max(-BIRD_W, min(float(self.w + 1), bird.x))
            bird.y = max(float(self.sky_top), min(float(max(self.sky_top, self.h - BIRD_H - 1)), bird.y))
            bird.base_y = max(float(self.sky_top), min(float(self.sky_bottom), bird.base_y))
            bird.cruise_y = max(float(self.sky_top), min(float(self.sky_bottom), bird.cruise_y))
            if bird.state != "fly":
                # A branch may have moved.  Let the bird fly and land again.
                bird.state = "fly"
                bird.vx = bird.facing * self.rng.uniform(9.0, 15.0)
                bird.timer = self.rng.uniform(0.6, 1.6)
                bird.age = 0.0
        self.feathers = [f for f in self.feathers if -4 <= f.x <= self.w + 4 and -2 <= f.y <= self.h + 2]

    def add_feather(self, x: float, y: float, style: Optional[int] = None) -> None:
        if len(self.feathers) >= MAX_FEATHERS:
            self.feathers.pop(0)
        style = style if style is not None else self.rng.choice((WHITE, WHITE, SKY, CYAN))
        self.feathers.append(Feather(x, y, style, self.rng))

    def _update_scene(self, dt: float) -> None:
        desired_birds = min(6, max(3, self.w // 24 + 2)) + (1 if self.branches else 0)
        survivors: List[Bird] = []
        for bird in self.birds:
            drop = bird.update(dt)
            if drop:
                self.add_feather(bird.x + BIRD_W * 0.55, bird.y + (PERCH_H if bird.state == "perched" else BIRD_H - 1), bird.style)
            if not bird.dead:
                survivors.append(bird)
        self.birds = survivors
        while len(self.birds) < desired_birds:
            self.birds.append(self._new_flying_bird(initial=False))

        for feather in self.feathers:
            feather.update(dt)
        self.feathers = [
            f for f in self.feathers
            if f.life > 0 and -5 <= f.x <= self.w + 5 and f.y <= self.h + 2
        ]

        self.feather_timer -= dt
        if self.feather_timer <= 0:
            self.feather_timer = self.rng.uniform(3.2, 7.0)
            perched = [b for b in self.birds if b.state == "perched"]
            source = self.rng.choice(perched) if perched else self.rng.choice(self.birds)
            self.add_feather(source.x + BIRD_W * 0.55, source.y + (PERCH_H if source.state == "perched" else BIRD_H - 1), source.style)

    def _draw_branch(self, frame: Frame, branch: Dict[str, int]) -> None:
        x1, x2, y = branch["x1"], branch["x2"], branch["y"]
        frame.hline(y, x1, x2, "─", BROWN)
        frame.hline(y, x1, min(x2, x1 + 2), "═", ORANGE)
        frame.put(x1, y, "╭", ORANGE)
        frame.put(x2, y, "╮", ORANGE)
        # Leaves and twigs above and below the branch.
        for i, x in enumerate(range(x1 + 4, x2 - 3, 7)):
            if i % 2 == 0 and y - 1 >= 0:
                frame.put(x, y - 1, "/", GREEN)
                frame.put(x + 1, y - 1, "\\", GREEN)
                frame.put(x + 2, y - 2, "·", GREEN)
            elif y + 1 < frame.h:
                frame.put(x + 1, y + 1, "\\", GREEN)
                frame.put(x + 2, y + 1, "/", GREEN)
                frame.put(x + 3, y + 2, "·", GREEN)

    def _draw_scene(self, frame: Frame) -> None:
        w, h = frame.w, frame.h

        # Stars and a crescent moon.
        for star in self.stars:
            if math.sin(self.time * 1.6 + star["phase"]) > -0.6:
                glyph = "·" if star["style"] != BLUE else "✦"
                frame.put(star["x"], star["y"], glyph, star["style"])
        if w >= 50 and h >= 16:
            mx = w - 9
            frame.text(mx, 2, " _   ", SKY)
            frame.text(mx, 3, "( )  ", SKY)
            frame.text(mx, 4, " `   ", SKY)

        # Slow clouds drift across the top.
        for cloud in self.clouds:
            cx = (cloud["x"] + self.time * cloud["speed"]) % (w + 26) - 13
            ix, iy = int(cx), cloud["y"]
            n = cloud["length"]
            for k in range(0, n, 2):
                frame.put(ix + k, iy, "≈" if k % 4 == 0 else "~", SKY)
            frame.put(ix + n // 3, iy + 1, "~", SKY)
            frame.put(ix + n // 2, iy + 1, "≈", SKY)
            frame.put(ix + (2 * n) // 3, iy + 1, "~", SKY)

        # Flying birds are in front of the sky and behind branches.
        for bird in self.birds:
            if bird.state != "perched":
                draw_bird(
                    frame, int(round(bird.x)), int(round(bird.y)), bird.facing,
                    bird.style, bird.phase, perched=False,
                )

        # Falling feathers drift in front of the branches.
        for feather in self.feathers:
            fx, fy = int(round(feather.x)), int(round(feather.y))
            frame.put(fx, fy, feather.glyph, feather.style)
            frame.put(fx + 1, fy + 1, "·", SKY)
            frame.put(fx - 1, fy + 2, "'", feather.style)

        for branch in self.branches:
            self._draw_branch(frame, branch)

        for bird in self.birds:
            if bird.state == "perched":
                draw_bird(
                    frame, int(round(bird.x)), int(round(bird.y)), bird.facing,
                    bird.style, bird.phase, perched=True,
                )


def create(
    width: int,
    height: int,
    ascii_only: bool = False,
    rng: Optional[random.Random] = None,
    ui_visible: bool = True,
) -> BirdWatchChannel:
    return BirdWatchChannel(width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible)

"""Channel 3: Bird Watch."""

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
    MAGENTA,
    ORANGE,
    PINK,
    RED,
    SKY,
    WHITE,
    YELLOW,
)
from sprites import FEATHER_GLYPHS, draw_bird

NAME = "Bird Watch"
NUMBER = 3
TAGLINE = "Trees, branches, clouds, flying birds, nests, and drifting feathers."

NEST_ART = (
    " .-~~~-. ",
    " \\_____/ ",
)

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
        self.ground_y = max(self.sky_top + 5, h - 4) if h >= 14 else max(self.sky_top + 1, h - 2)
        self.branches = []
        if w >= 24 and h >= 14:
            branch_count = 2 if (w < 50 or h < 17) else (3 if (w < 100 or h < 30) else 4)
            low = max(self.sky_top + 6, int(h * 0.48))
            high = max(low, self.ground_y - 4)
            branch_count = min(branch_count, high - low + 1)
            if branch_count > 0:
                ys: List[int] = []
                for i in range(branch_count):
                    frac = i / max(1, branch_count - 1)
                    y = int(round(low + frac * (high - low)))
                    if i not in (0, branch_count - 1):
                        y += rng.randint(-1, 1)
                    ys.append(max(self.sky_top + 5, min(self.ground_y - 4, y)))
                for y in sorted(set(ys)):
                    bw = rng.randint(max(14, int(w * 0.20)), min(w - 4, max(20, int(w * 0.42))))
                    bw = min(bw, w - 4)
                    if bw < 10:
                        continue
                    x1 = rng.randint(1, max(1, w - bw - 2))
                    x2 = min(w - 2, x1 + bw - 1)
                    self.branches.append({"x1": x1, "x2": x2, "y": y})
        if self.branches:
            self.sky_bottom = max(self.sky_top + 2, min(self.branches[0]["y"] - 5, self.ground_y - 8))
        else:
            self.sky_bottom = max(self.sky_top + 1, self.ground_y - 8)
        self.sky_bottom = min(self.sky_bottom, max(self.sky_top + 1, self.ground_y - 5))

        # ---- Woodland trees with layered leafy canopies ---------------------
        self.trees: List[Dict[str, Any]] = []
        self.nests: List[Dict[str, Any]] = []
        if w >= 44 and h >= 18:
            tree_positions = (0.13, 0.85, 0.47) if w >= 96 else (0.13, 0.85)
            for ti, fx in enumerate(tree_positions):
                tx = int(w * fx) + rng.randint(-2, 2)
                tx = max(6, min(w - 7, tx))
                top = max(self.sky_top + 2, int(h * (0.19 + 0.05 * (ti % 2))))
                canopy_cx = tx + rng.randint(-3, 3)
                canopy_cy = top + rng.randint(1, 2)
                rx = max(5, min(12, w // 11))
                ry = max(3, min(5, h // 8))
                leaves: List[Dict[str, Any]] = []
                for _ in range(max(36, min(120, (rx * ry) * 2))):
                    ang = rng.uniform(0.0, math.tau)
                    rad = math.sqrt(rng.uniform(0.0, 1.0))
                    lx = int(round(canopy_cx + math.cos(ang) * rx * rad))
                    ly = int(round(canopy_cy + math.sin(ang) * ry * rad))
                    if ly < self.sky_top + 1 or ly >= max(self.sky_top + 2, self.ground_y - 5) or lx < 0 or lx >= w:
                        continue
                    if rng.random() < 0.13:
                        style = rng.choice((DIM, GREEN))
                        glyph = rng.choice(("·", "~"))
                    else:
                        style = rng.choice((GREEN, GREEN, DIM))
                        glyph = rng.choice(("✦", "&", "%", "*", "~", "o"))
                    leaves.append({"x": lx, "y": ly, "glyph": glyph, "style": style, "phase": rng.uniform(0.0, 6.28)})
                self.trees.append(
                    {
                        "x": tx, "top": top, "base": self.ground_y,
                        "canopy_cx": canopy_cx, "canopy_cy": canopy_cy, "rx": rx, "ry": ry,
                        "leaves": leaves, "phase": rng.uniform(0.0, 6.28),
                        "fruit_style": (PINK, RED, YELLOW, ORANGE)[ti % 4],
                    }
                )

        # Nests sit on up to two branches and hold bobbing baby birds.
        if self.branches and w >= 60 and h >= 20:
            chosen = [self.branches[0]]
            if len(self.branches) >= 3:
                chosen.append(self.branches[2])
            elif len(self.branches) >= 2:
                chosen.append(self.branches[1])
            for ni, branch in enumerate(chosen):
                span = branch["x2"] - branch["x1"]
                nx = branch["x1"] + int(span * (0.30 if ni == 0 else 0.68))
                nx = max(branch["x1"] + 5, min(branch["x2"] - 5, nx))
                if nx + 5 >= w:
                    nx = max(4, w - 6)
                self.nests.append(
                    {"x": nx, "y": branch["y"] - 1, "babies": 3, "phase": rng.uniform(0.0, 6.28),
                     "styles": (YELLOW, ORANGE, WHITE)}
                )

        # ---- Meadow floor, grass blades, and wildflowers ---------------------
        self.grass_blades: List[Dict[str, Any]] = []
        for gx in range(1, max(2, w - 1), 2):
            if rng.random() < 0.82:
                self.grass_blades.append(
                    {"x": gx + rng.randint(-1, 1), "h": rng.randint(1, 3), "phase": rng.uniform(0.0, 6.28),
                     "style": rng.choice((GREEN, GREEN, DIM, CYAN))}
                )
        self.flowers: List[Dict[str, Any]] = []
        flower_count = max(2, min(8, w // 14))
        for fi in range(flower_count):
            fx = int((fi + 0.5) * w / flower_count) + rng.randint(-3, 3)
            fx = max(2, min(w - 3, fx))
            self.flowers.append(
                {"x": fx, "h": rng.randint(2, 4), "phase": rng.uniform(0.0, 6.28),
                 "style": (PINK, YELLOW, RED, CYAN, MAGENTA, WHITE)[fi % 6]}
            )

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

    def _draw_tree(self, frame: Frame, tree: Dict[str, Any]) -> None:
        tx, top, base = tree["x"], tree["top"], tree["base"]
        # Trunk with branching roots and a lighter bark stripe.
        for y in range(top, min(frame.h, base + 1)):
            for dx in (-1, 0, 1):
                if y < self.sky_top + 1:
                    continue
                ch = "│" if dx == 0 else ("║" if y % 4 else "│")
                if dx == -1 and y % 3 == 0:
                    ch = "·"
                if dx == 1 and y % 4 == 0:
                    ch = "│"
                frame.put(tx + dx, y, ch, BROWN if dx else (DIM if y % 5 == 0 else BROWN))
            if y > top + 2 and y % 6 == 2:
                side = -1 if (y // 6) % 2 == 0 else 1
                frame.put(tx + side * 2, y, "/" if side < 0 else "\\", BROWN)
                frame.put(tx + side * 3, y - 1, "~", BROWN)
        if base < frame.h:
            frame.put(tx, base, "┴", BROWN)
            frame.put(tx - 1, base, "/", ORANGE)
            frame.put(tx + 1, base, "\\", ORANGE)

        # Layered, gently swaying canopy.
        for leaf in tree["leaves"]:
            sway = int(round(math.sin(self.time * 0.9 + leaf["phase"] + tree["phase"]) * 0.75))
            y = leaf["y"] + sway // 2
            if y < self.sky_top + 1 or y >= self.ground_y:
                continue
            frame.put(leaf["x"] + sway, y, leaf["glyph"], leaf["style"])
        # A few fruit or blossom lights in the canopy.
        for k in range(3):
            lx = tree["canopy_cx"] + int(round(math.cos(self.time * 0.5 + k * 2.1 + tree["phase"]) * tree["rx"] * 0.65))
            ly = tree["canopy_cy"] + int(round(math.sin(self.time * 0.6 + k * 1.7) * tree["ry"] * 0.45))
            if self.sky_top + 1 <= ly < self.ground_y:
                frame.put(lx, ly, "o" if k % 2 else "*", tree["fruit_style"])

    def _draw_ground(self, frame: Frame) -> None:
        gy = self.ground_y
        if gy < 0 or gy >= frame.h:
            return
        # Soil line.
        for x in range(frame.w):
            if (x + int(self.time * 1.0)) % 9 == 0:
                frame.put(x, gy, "~", ORANGE)
            else:
                frame.put(x, gy, "▁", BROWN if x % 3 else DIM)
        # Grass blades in front of the soil.
        for blade in self.grass_blades:
            bx = blade["x"] + int(round(math.sin(self.time * 1.6 + blade["phase"]) * 0.5))
            for k in range(blade["h"]):
                yy = gy - 1 - k
                if yy <= self.sky_top:
                    break
                if yy < gy - 4:
                    break
                frame.put(bx + (k // 2 if k % 2 else -k // 2), yy, "(" if k % 2 else "/", blade["style"])
        # Wildflowers with swaying stems and bright petals.
        for flower in self.flowers:
            sway = int(round(math.sin(self.time * 1.3 + flower["phase"]) * 0.8))
            fx = flower["x"]
            top_y = gy - flower["h"]
            for j in range(flower["h"]):
                yy = gy - 1 - j
                if yy <= self.sky_top:
                    break
                frame.put(fx + (sway if j == flower["h"] - 1 else 0), yy, "|", GREEN)
                if j == 0:
                    frame.put(fx - 1, yy, "/", GREEN)
                    frame.put(fx + 1, yy, "\\", GREEN)
            if top_y > self.sky_top:
                px = fx + sway
                frame.put(px - 1, top_y, "(", flower["style"])
                frame.put(px, top_y, "*" if flower["style"] != YELLOW else "●", YELLOW)
                frame.put(px + 1, top_y, ")", flower["style"])

    def _draw_nest(self, frame: Frame, nest: Dict[str, Any]) -> None:
        nx, ny = nest["x"], nest["y"]
        # Twig nest body.
        for dy, line in enumerate(NEST_ART):
            for dx, ch in enumerate(line):
                if ch != " ":
                    frame.put(nx - 4 + dx, ny + dy, ch, BROWN if ch not in "~" else ORANGE)
        # Baby birds bob and open their beaks for food.
        for i in range(nest["babies"]):
            bx = nx - 2 + i * 2
            bob = 1 if math.sin(self.time * 3.0 + nest["phase"] + i * 1.4) > 0.1 else 0
            style = nest["styles"][i % len(nest["styles"])]
            frame.put(bx, ny - 1 + bob, "(", style)
            frame.put(bx + 1, ny - 1 + bob, "o", WHITE)
            frame.put(bx + 2, ny - 1 + bob, "^", ORANGE if bob else YELLOW)
            if bob and (int(self.time * 2 + i) % 2 == 0):
                frame.put(bx + 1, ny - 2, "·", YELLOW)

    def _draw_branch(self, frame: Frame, branch: Dict[str, int]) -> None:
        x1, x2, y = branch["x1"], branch["x2"], branch["y"]
        frame.hline(y, x1, x2, "─", BROWN)
        frame.hline(y, x1, min(x2, x1 + 2), "═", ORANGE)
        frame.put(x1, y, "╭", ORANGE)
        frame.put(x2, y, "╮", ORANGE)
        # Bark texture under the branch.
        for bx in range(x1 + 3, x2 - 1, 6):
            if y + 1 < frame.h:
                frame.put(bx, y + 1, "·", DIM)
        # Leaves and twigs above and below the branch.
        for i, x in enumerate(range(x1 + 4, x2 - 3, 7)):
            if i % 2 == 0 and y - 1 >= 0:
                frame.put(x, y - 1, "/", GREEN)
                frame.put(x + 1, y - 1, "\\", GREEN)
                frame.put(x + 2, y - 2, "·", GREEN)
                if i % 3 == 0:
                    frame.put(x + 1, y - 2, "*", PINK)
            elif y + 1 < frame.h:
                frame.put(x + 1, y + 1, "\\", GREEN)
                frame.put(x + 2, y + 1, "/", GREEN)
                frame.put(x + 3, y + 2, "·", GREEN)

    def _draw_scene(self, frame: Frame) -> None:
        w, h = frame.w, frame.h

        # Sparkling dawn sky.
        for star in self.stars:
            if math.sin(self.time * 1.6 + star["phase"]) > -0.6:
                glyph = "·" if star["style"] != BLUE else "✦"
                frame.put(star["x"], star["y"], glyph, star["style"])

        # A warm sun with slowly turning rays.
        if w >= 50 and h >= 16:
            sx, sy = 5, max(self.sky_top + 1, 2)
            for k in range(8):
                ang = self.time * 0.15 + k * math.pi / 4
                rx = int(round(sx + 1 + math.cos(ang) * 4.0))
                ry = int(round(sy + 1 + math.sin(ang) * 2.0))
                if ry >= self.sky_top and ry < self.ground_y:
                    frame.put(rx, ry, "·" if k % 2 else "+", YELLOW if k % 2 else ORANGE)
            frame.text(sx, sy, " \\|/ ", ORANGE)
            frame.text(sx, sy + 1, "--o--", YELLOW)
            frame.text(sx, sy + 2, " /|\\ ", ORANGE)

        # Slow clouds drift across the top.
        for cloud in self.clouds:
            cx = (cloud["x"] + self.time * cloud["speed"]) % (w + 26) - 13
            ix, iy = int(cx), cloud["y"]
            n = cloud["length"]
            for k in range(0, n, 2):
                frame.put(ix + k, iy, "≈" if k % 4 == 0 else "~", SKY)
            for k in range(2, n - 1, 3):
                frame.put(ix + k, iy - 1, "(" if k % 3 else ".", SKY if k % 2 else DIM)
            frame.put(ix + n // 3, iy + 1, "~", SKY)
            frame.put(ix + n // 2, iy + 1, "≈", SKY)
            frame.put(ix + (2 * n) // 3, iy + 1, "~", SKY)
            frame.put(ix + n // 4, iy + 1, "·", DIM)
            frame.put(ix + (3 * n) // 4, iy + 1, "·", DIM)

        # Woodland trees and meadow background.
        for tree in self.trees:
            self._draw_tree(frame, tree)
        self._draw_ground(frame)

        # Flying birds are in front of the sky and trees, behind branches.
        for bird in self.birds:
            if bird.state != "perched":
                draw_bird(
                    frame, int(round(bird.x)), int(round(bird.y)), bird.facing,
                    bird.style, bird.phase, perched=False,
                )

        for branch in self.branches:
            self._draw_branch(frame, branch)

        # Nests with bobbing baby birds.
        for nest in self.nests:
            self._draw_nest(frame, nest)

        for bird in self.birds:
            if bird.state == "perched":
                draw_bird(
                    frame, int(round(bird.x)), int(round(bird.y)), bird.facing,
                    bird.style, bird.phase, perched=True,
                )

        # Falling feathers drift in front of everything.
        for feather in self.feathers:
            fx, fy = int(round(feather.x)), int(round(feather.y))
            frame.put(fx, fy, feather.glyph, feather.style)
            frame.put(fx + 1, fy + 1, "·", SKY)
            frame.put(fx - 1, fy + 2, "'", feather.style)


def create(
    width: int,
    height: int,
    ascii_only: bool = False,
    rng: Optional[random.Random] = None,
    ui_visible: bool = True,
) -> BirdWatchChannel:
    return BirdWatchChannel(width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible)

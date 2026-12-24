"""Channel 1: Mouse Hunt."""

from __future__ import annotations

import math
import random
from typing import Any, Dict, List, Optional, Tuple

from engine import BaseChannel, Frame, BLUE, BROWN, CYAN, DEFAULT, DIM, ORANGE, SKY, WHITE, YELLOW
from sprites import draw_mouse

NAME = "Mouse Hunt"
NUMBER = 1
TAGLINE = "Scurrying mice, cheese, and very good hiding spots."

CHEESE_ART = (
    "  _____  ",
    " / o   \\ ",
    " \\_____/ ",
)
MOUSE_W = 11
MOUSE_H = 3
MAX_MICE = 18


class Mouse:
    """One mouse with a small, readable behaviour state machine."""

    def __init__(self, channel: "MouseHuntChannel", x: float, y: float, style: Optional[int] = None) -> None:
        self.channel = channel
        rng = channel.rng
        self.x = float(x)
        self.y = float(y)
        self.facing = rng.choice((-1, 1))
        self.vx = self.facing * rng.uniform(11.0, 17.0)
        self.vy = rng.uniform(-2.5, 2.5)
        self.style = style if style is not None else rng.choice((YELLOW, YELLOW, WHITE, SKY, CYAN))
        self.state = "run"
        self.timer = rng.uniform(0.9, 3.0)
        self.twitch_timer = 0.0
        self.hidden_timer = 0.0
        self.phase = rng.uniform(0.0, 10.0)
        self.target: Optional[Tuple[float, float]] = None

    def _start_pause(self) -> None:
        self.state = "pause"
        self.timer = self.channel.rng.uniform(0.35, 0.9)
        self.vx = 0.0
        self.vy = 0.0

    def _start_twitch(self) -> None:
        self.state = "twitch"
        self.timer = self.channel.rng.uniform(0.45, 0.9)
        self.twitch_timer = self.timer
        self.vx = 0.0
        self.vy = 0.0
        self.facing = self.channel.rng.choice((-1, 1))

    def _start_dash(self) -> None:
        rng = self.channel.rng
        self.state = "run"
        self.timer = rng.uniform(1.0, 2.4)
        if rng.random() < 0.55:
            self.facing = -self.facing
        self.vx = self.facing * rng.uniform(16.0, 23.0)
        self.vy = rng.uniform(-3.5, 3.5)

    def _start_hide(self) -> bool:
        obstacle = self.channel.pick_obstacle()
        if obstacle is None:
            return False
        tx = obstacle["x"] + obstacle["w"] // 2 - MOUSE_W // 2
        ty = obstacle["y"] + obstacle["h"] // 2 - 1
        self.target = (
            float(max(0, min(self.channel.max_x, tx))),
            float(max(self.channel.top_y, min(self.channel.bottom_y, ty))),
        )
        self.state = "to_hide"
        self.timer = 4.0
        return True

    def _reappear(self) -> None:
        ch = self.channel
        rng = ch.rng
        if ch.holes and rng.random() < 0.6:
            hx, _ = rng.choice(ch.holes)
            x = hx - 3 + rng.randint(-3, 3)
            y = ch.bottom_y
        else:
            if rng.random() < 0.5:
                x = -MOUSE_W + 1 if rng.random() < 0.5 else ch.max_x
                y = rng.uniform(ch.top_y, ch.bottom_y)
            else:
                x = rng.uniform(0, ch.max_x)
                y = ch.top_y if rng.random() < 0.5 else ch.bottom_y
        self.x = float(max(0, min(ch.max_x, x)))
        self.y = float(max(ch.top_y, min(ch.bottom_y, y)))
        self.state = "run"
        self.facing = rng.choice((-1, 1))
        self.vx = self.facing * rng.uniform(14.0, 21.0)
        self.vy = rng.uniform(-2.5, 2.5)
        self.timer = rng.uniform(1.0, 2.2)
        self.target = None
        ch.add_sparkle(self.x + MOUSE_W // 2, self.y + 1)

    def update(self, dt: float) -> None:
        ch = self.channel
        rng = ch.rng
        if self.twitch_timer > 0:
            self.twitch_timer = max(0.0, self.twitch_timer - dt)

        if self.state == "hidden":
            self.hidden_timer -= dt
            if self.hidden_timer <= 0:
                self._reappear()
            return

        if self.state == "to_hide":
            tx, ty = self.target if self.target is not None else (self.x, self.y)
            dx, dy = tx - self.x, ty - self.y
            dist = math.hypot(dx, dy)
            self.timer -= dt
            speed = 18.0
            if dist <= 1.2 or self.timer <= 0:
                self.x, self.y = tx, ty
                self.state = "hidden"
                self.hidden_timer = rng.uniform(1.1, 2.6)
                self.vx = self.vy = 0.0
                return
            self.facing = 1 if dx >= 0 else -1
            self.x += dx / dist * speed * dt
            self.y += dy / dist * speed * dt
            self.y = max(ch.top_y, min(ch.bottom_y, self.y))
            return

        if self.state == "pause":
            self.timer -= dt
            if self.timer <= 0:
                self._start_twitch()
            return

        if self.state == "twitch":
            self.timer -= dt
            if self.timer <= 0:
                self._start_dash()
            return

        # Running: wander, stop, twitch, hide, or change direction.
        self.timer -= dt
        if self.timer <= 0:
            roll = rng.random()
            if roll < 0.22 and ch.obstacles and self._start_hide():
                return
            if roll < 0.55:
                self._start_pause()
                return
            self.timer = rng.uniform(1.1, 2.8)
            if rng.random() < 0.65:
                self.facing = -self.facing
            self.vx = self.facing * rng.uniform(11.0, 17.0)
            self.vy = rng.uniform(-3.0, 3.0)

        self.x += self.vx * dt
        self.y += self.vy * dt
        if self.x < 0:
            self.x = 0.0
            self.facing = 1
            self.vx = abs(self.vx)
        elif self.x > ch.max_x:
            self.x = float(ch.max_x)
            self.facing = -1
            self.vx = -abs(self.vx)
        if self.y < ch.top_y:
            self.y = float(ch.top_y)
            self.vy = abs(self.vy)
        elif self.y > ch.bottom_y:
            self.y = float(ch.bottom_y)
            self.vy = -abs(self.vy)


class MouseHuntChannel(BaseChannel):
    id = "mice"
    number = NUMBER
    name = NAME
    tagline = TAGLINE

    def _init_scene(self) -> None:
        self.mice: List[Mouse] = []
        self.sparkles: List[Dict[str, Any]] = []
        self.cheese_timer = self.rng.uniform(16.0, 28.0)
        self._rebuild_layout()
        count = min(7, max(3, self.w // 24 + 2))
        for _ in range(count):
            self.mice.append(self._new_mouse())

    def _rebuild_layout(self) -> None:
        w, h = self.w, self.h
        if h >= 12:
            self.floor_y = h - 4
        else:
            self.floor_y = max(2, h - 2)
        self.top_y = 1 if h > 6 else 0
        self.bottom_y = max(self.top_y, self.floor_y - MOUSE_H)
        self.max_x = max(0, w - MOUSE_W)
        rng = self.rng

        # Mouse holes sit on the floor line.
        self.holes: List[Tuple[int, int]] = []
        for frac in (0.10, 0.50, 0.88):
            hx = int(w * frac) - 2
            hx = max(0, min(w - 4, hx))
            if all(abs(hx - ox) > 6 for ox, _ in self.holes):
                self.holes.append((hx, self.floor_y))

        # Stars high above the floor.
        self.stars: List[Tuple[int, int, float, int]] = []
        star_count = min(34, max(6, w // 7))
        for _ in range(star_count):
            sx = rng.randrange(0, max(1, w))
            sy = rng.randrange(0, max(1, self.floor_y - 6))
            self.stars.append((sx, sy, rng.uniform(0.0, 6.28), rng.choice((DIM, SKY, BLUE))))

        # Crates are obstacles that mice can hide behind.
        self.obstacles: List[Dict[str, int]] = []
        wanted = 2 if w < 50 else (3 if w < 95 else 4)
        oh = max(2, min(5, self.floor_y - self.top_y - 3))
        for _ in range(wanted * 8):
            if len(self.obstacles) >= wanted:
                break
            ow = rng.randint(5, 8)
            if w < ow + 8:
                ow = max(3, w - 6)
            if ow < 3:
                break
            ox = rng.randint(1, max(1, w - ow - 2))
            oy = self.floor_y - oh
            if any(not (ox + ow + 1 < o["x"] or ox > o["x"] + o["w"] + 1) for o in self.obstacles):
                continue
            self.obstacles.append({"x": ox, "y": oy, "w": ow, "h": oh})
        self.obstacles.sort(key=lambda o: o["x"])

        self._place_cheese()

    def _place_cheese(self) -> None:
        w = self.w
        if w < 10:
            self.cheese_x, self.cheese_y = 0, max(0, self.floor_y - 3)
            return
        self.cheese_x = self.rng.randint(1, max(1, w - 10))
        self.cheese_y = max(0, self.floor_y - 3)

    def _new_mouse(self, near_spawn: bool = False) -> Mouse:
        if near_spawn and self.holes and self.rng.random() < 0.55:
            hx, _ = self.rng.choice(self.holes)
            x = max(0, min(self.max_x, hx - 3 + self.rng.randint(-3, 3)))
            y = self.bottom_y
        else:
            x = self.rng.uniform(0, self.max_x)
            y = self.rng.uniform(self.top_y, self.bottom_y)
        return Mouse(self, x, y)

    def _resize_scene(self) -> None:
        self._rebuild_layout()
        for mouse in self.mice:
            mouse.x = float(max(0, min(self.max_x, mouse.x)))
            mouse.y = float(max(self.top_y, min(self.bottom_y, mouse.y)))
            if mouse.target is not None:
                mouse.target = (
                    float(max(0, min(self.max_x, mouse.target[0]))),
                    float(max(self.top_y, min(self.bottom_y, mouse.target[1]))),
                )
        self.sparkles = [
            s for s in self.sparkles if 0 <= s["x"] < self.w and 0 <= s["y"] < self.h
        ]

    def pick_obstacle(self) -> Optional[Dict[str, int]]:
        if not self.obstacles:
            return None
        return self.rng.choice(self.obstacles)

    def add_sparkle(self, x: float, y: float) -> None:
        self.sparkles.append(
            {
                "x": int(x), "y": int(y), "life": 0.6, "max": 0.6,
                "glyph": self.rng.choice(("✦", "✧", "·", "★")),
                "style": self.rng.choice((WHITE, YELLOW, SKY)),
            }
        )

    def add_mice(self, count: int = 5) -> None:
        for _ in range(max(0, int(count))):
            if len(self.mice) >= MAX_MICE:
                self.mice.pop(0)
            mouse = self._new_mouse(near_spawn=True)
            self.mice.append(mouse)
            self.add_sparkle(mouse.x + MOUSE_W // 2, mouse.y + 1)

    def _update_scene(self, dt: float) -> None:
        for mouse in self.mice:
            mouse.update(dt)
        if self.sparkles:
            for sparkle in self.sparkles:
                sparkle["life"] -= dt
            self.sparkles = [s for s in self.sparkles if s["life"] > 0]

        self.cheese_timer -= dt
        if self.cheese_timer <= 0:
            self.cheese_timer = self.rng.uniform(18.0, 32.0)
            old = (self.cheese_x, self.cheese_y)
            self._place_cheese()
            self.add_sparkle(old[0] + 4, old[1] + 1)
            self.add_sparkle(self.cheese_x + 4, self.cheese_y + 1)

    def _draw_scene(self, frame: Frame) -> None:
        w, h = frame.w, frame.h
        floor_y = self.floor_y

        # Night-sky twinkles.
        for sx, sy, phase, style in self.stars:
            if math.sin(self.time * 1.8 + phase) > -0.55:
                frame.put(sx, sy, "·" if style != BLUE else "✦", style)

        # Floor line and its soft dotted shadow.
        if 0 <= floor_y < h:
            frame.hline(floor_y, 0, w - 1, "─", DIM)
            if floor_y + 1 < h:
                for x in range(1, w, 3):
                    frame.put(x, floor_y + 1, "·", DIM)
        if 0 <= floor_y - 4 < h:
            # A faint baseboard gives the room some depth.
            for x in range(0, w, 12):
                frame.put(x, floor_y - 4, "╴", BLUE)
                frame.put(x + 1, floor_y - 4, "╶", BLUE)

        # Mouse holes: little arches at floor level.
        for hx, hy in self.holes:
            if hy - 1 >= 0:
                frame.text(hx, hy - 1, ".--.", BROWN)
            frame.text(hx, hy, "(  )", BROWN)

        # Cheese.
        if self.cheese_x < w:
            for dy, line in enumerate(CHEESE_ART):
                for dx, ch in enumerate(line):
                    if ch != " ":
                        style = YELLOW if ch not in "o" else ORANGE
                        frame.put(self.cheese_x + dx, self.cheese_y + dy, ch, style)
            if math.sin(self.time * 3.0) > 0.55:
                frame.put(self.cheese_x + 8, self.cheese_y, "·", WHITE)

        # Mice run in front of the cheese, then crates hide the ones behind them.
        for mouse in self.mice:
            if mouse.state == "hidden":
                continue
            twitch = mouse.state == "twitch" or mouse.twitch_timer > 0
            draw_mouse(
                frame, int(round(mouse.x)), int(round(mouse.y)), mouse.facing,
                mouse.style, self.time * 13.0 + mouse.phase, twitch=twitch,
            )

        # Crates.
        for obs in self.obstacles:
            ox, oy, ow, oh = obs["x"], obs["y"], obs["w"], obs["h"]
            frame.box(ox, oy, ow, oh, YELLOW, double=False)
            mid_x = ox + ow // 2
            mid_y = oy + oh // 2
            if oh >= 3:
                frame.hline(mid_y, ox + 1, ox + ow - 2, "─", BROWN)
            if ow >= 5 and oh >= 3:
                frame.vline(mid_x, oy + 1, mid_y - 1, "│", BROWN)
                frame.vline(mid_x + (1 if ow % 2 else 0), mid_y + 1, oy + oh - 2, "│", BROWN)
            elif ow >= 3:
                frame.put(mid_x, mid_y, "·", BROWN)

        # Reappearance and cheese-move sparkles.
        for sparkle in self.sparkles:
            phase = 1.0 - sparkle["life"] / sparkle["max"]
            glyph = sparkle["glyph"] if phase < 0.6 else "·"
            frame.put(sparkle["x"], sparkle["y"], glyph, sparkle["style"])


def create(
    width: int,
    height: int,
    ascii_only: bool = False,
    rng: Optional[random.Random] = None,
    ui_visible: bool = True,
) -> MouseHuntChannel:
    return MouseHuntChannel(width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible)

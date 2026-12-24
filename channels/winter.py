"""Channel 7: Winter Wonderland."""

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
    PINK,
    RED,
    SKY,
    WHITE,
    YELLOW,
)
from sprites import draw_bird, draw_mouse

NAME = "Winter Wonderland"
NUMBER = 8
TAGLINE = "Snow, trees, birds, running mice, and a Santa hat."

MOUSE_W = 11
SNOW_GLYPHS = ("*", "*", ".", "·", "+", "o", "•", "❄", "❅")


class SnowMouse:
    def __init__(self, ch: "WinterChannel") -> None:
        rng = ch.rng
        self.ch = ch
        self.facing = rng.choice((-1, 1))
        self.x = float(rng.uniform(0, max(0, ch.w - MOUSE_W))) if rng.random() < 0.75 else (-MOUSE_W if self.facing > 0 else ch.w + 1)
        self.y = float(rng.uniform(ch.mouse_top, ch.mouse_bottom))
        self.style = rng.choice((YELLOW, WHITE, SKY, CYAN, WHITE))
        self.vx = self.facing * rng.uniform(10.0, 16.0)
        self.phase = rng.uniform(0.0, 10.0)
        self.state = "run"
        self.timer = rng.uniform(0.8, 2.4)
        self.twitch_timer = 0.0
        self.santa = False
        self.santa_left = 0.0

    def _start_pause(self) -> None:
        self.state = "pause"
        self.timer = self.ch.rng.uniform(0.3, 0.75)
        self.vx = 0.0

    def _start_twitch(self) -> None:
        self.state = "twitch"
        self.timer = self.ch.rng.uniform(0.4, 0.8)
        self.twitch_timer = self.timer
        self.vx = 0.0

    def _start_dash(self) -> None:
        rng = self.ch.rng
        self.state = "run"
        self.timer = rng.uniform(0.9, 2.2)
        if rng.random() < 0.5:
            self.facing = -self.facing
        self.vx = self.facing * rng.uniform(14.0, 21.0)
        self.y = float(max(self.ch.mouse_top, min(self.ch.mouse_bottom, self.y + rng.uniform(-2.0, 2.0))))

    def _wrap(self) -> None:
        rng = self.ch.rng
        if self.facing > 0:
            self.x = -float(MOUSE_W)
        else:
            self.x = float(self.ch.w + 1)
        self.y = float(rng.uniform(self.ch.mouse_top, self.ch.mouse_bottom))
        self.vx = self.facing * rng.uniform(11.0, 18.0)

    def update(self, dt: float) -> None:
        self.phase += dt
        if self.twitch_timer > 0:
            self.twitch_timer = max(0.0, self.twitch_timer - dt)
        if self.santa:
            self.santa_left -= dt
            if self.santa_left <= 0:
                self.santa = False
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
        self.timer -= dt
        if self.timer <= 0:
            self.timer = self.ch.rng.uniform(0.9, 2.4)
            if self.ch.rng.random() < 0.45:
                self._start_pause()
                return
            if self.ch.rng.random() < 0.55:
                self.facing = -self.facing
            self.vx = self.facing * self.ch.rng.uniform(10.0, 17.0)
            self.y = float(max(self.ch.mouse_top, min(self.ch.mouse_bottom, self.y + self.ch.rng.uniform(-2.0, 2.0))))
        self.x += self.vx * dt
        if self.vx > 0 and self.x > self.ch.w + 2:
            self._wrap()
        elif self.vx < 0 and self.x + MOUSE_W < -2:
            self._wrap()


class SnowBird:
    def __init__(self, ch: "WinterChannel") -> None:
        rng = ch.rng
        self.ch = ch
        self.facing = rng.choice((-1, 1))
        self.x = float(rng.uniform(0, max(0, ch.w - 12))) if rng.random() < 0.6 else (-12.0 if self.facing > 0 else ch.w + 1)
        self.y = rng.uniform(ch.bird_top, ch.bird_bottom)
        self.base_y = self.y
        self.amp = rng.uniform(1.0, 2.8)
        self.freq = rng.uniform(1.0, 1.8)
        self.vx = self.facing * rng.uniform(8.0, 14.0)
        self.style = rng.choice((WHITE, CYAN, YELLOW, BLUE, RED))
        self.phase = rng.uniform(0.0, 8.0)
        self.age = 0.0

    def _wrap(self) -> None:
        rng = self.ch.rng
        if self.facing > 0:
            self.x = -12.0
        else:
            self.x = float(self.ch.w + 1)
        self.base_y = rng.uniform(self.ch.bird_top, self.ch.bird_bottom)
        self.y = self.base_y
        self.vx = self.facing * rng.uniform(8.0, 14.0)

    def update(self, dt: float) -> None:
        self.age += dt
        self.phase += dt * 9.0
        self.x += self.vx * dt
        self.y = self.base_y + math.sin(self.age * self.freq + self.phase * 0.2) * self.amp
        self.y = max(float(self.ch.bird_top), min(float(self.ch.bird_bottom + 2), self.y))
        if self.vx > 0 and self.x > self.ch.w + 2:
            self._wrap()
        elif self.vx < 0 and self.x + 12 < -2:
            self._wrap()


class WinterChannel(BaseChannel):
    id = "winter"
    number = NUMBER
    name = NAME
    tagline = TAGLINE

    def _init_scene(self) -> None:
        self.trees: List[Dict[str, Any]] = []
        self.stars: List[Dict[str, Any]] = []
        self.snowflakes: List[Dict[str, Any]] = []
        self.mice: List[SnowMouse] = []
        self.birds: List[SnowBird] = []
        self._rebuild_layout()
        self._populate_snow()
        for _ in range(min(5, max(3, self.w // 30 + 2))):
            self.mice.append(SnowMouse(self))
        for _ in range(min(4, max(2, self.w // 45 + 1))):
            self.birds.append(SnowBird(self))
        self.santa_timer = self.rng.uniform(4.0, 9.0)
        self.santa_next = self.rng.uniform(15.0, 25.0)
        self.santa_seen = 0

    def _rebuild_layout(self) -> None:
        w, h = self.w, self.h
        rng = self.rng
        self.top = 1 if h > 8 else 0
        if h >= 14:
            self.ground_y = max(self.top + 5, h - 4)
        else:
            self.ground_y = max(self.top + 2, h - 3)
        self.ground_y = min(self.ground_y, max(self.top + 2, h - 2))
        self.mouse_top = max(self.top, self.ground_y - 5)
        self.mouse_bottom = max(self.mouse_top, self.ground_y - 3)
        self.bird_top = self.top
        self.bird_bottom = max(self.bird_top, min(self.ground_y - 7, int(self.ground_y * 0.55)))

        # Stars high in the night sky.
        self.stars = []
        star_count = min(40, max(8, w // 6))
        for _ in range(star_count):
            self.stars.append(
                {
                    "x": rng.randrange(0, max(1, w)),
                    "y": rng.randrange(self.top, max(self.top + 1, int(self.ground_y * 0.55))),
                    "phase": rng.uniform(0.0, 6.28),
                    "style": rng.choice((WHITE, SKY, BLUE, DIM)),
                }
            )

        # Pine trees in a row.
        self.trees = []
        if w >= 16 and self.ground_y - self.top >= 5:
            count = max(2, min(5, w // 28 + 1))
            if w < 34:
                count = 2
            slot = w / count
            for i in range(count):
                cx = int((i + 0.5) * slot + rng.uniform(-slot * 0.15, slot * 0.15))
                cx = max(3, min(w - 4, cx))
                max_h = max(3, min(14, self.ground_y - self.top - 2))
                min_h = max(3, min(max_h, max_h - 3))
                height = rng.randint(min_h, max_h)
                max_w = max(5, min(int(height * 1.35) + 1, int(slot) - 2, 19))
                width = max(5, max_w | 1)
                top_y = self.ground_y - 2 - height
                lights: List[Dict[str, Any]] = []
                for _ in range(min(7, max(2, width // 3))):
                    row = rng.randint(2, max(2, height - 2))
                    half = int(round((row + 1) * (width / 2) / height))
                    if half < 1:
                        continue
                    lights.append(
                        {
                            "dx": rng.randint(-max(0, half - 1), max(0, half - 1)),
                            "dy": row,
                            "style": rng.choice((YELLOW, BLUE, WHITE, CYAN)),
                            "phase": rng.uniform(0.0, 6.28),
                        }
                    )
                self.trees.append(
                    {
                        "cx": cx, "height": height, "width": width, "top": top_y,
                        "lights": lights, "style": GREEN, "phase": rng.uniform(0.0, 6.28),
                    }
                )

    def _populate_snow(self) -> None:
        w, h = self.w, self.h
        rng = self.rng
        flake_count = max(18, min(115, (w * h) // 52))
        for _ in range(flake_count):
            self.snowflakes.append(self._new_flake(random_y=True))

    def _new_flake(self, random_y: bool = False) -> Dict[str, Any]:
        rng = self.rng
        return {
            "x": rng.uniform(0.0, max(1.0, float(self.w))),
            "y": rng.uniform(0.0, float(max(1, self.h))) if random_y else rng.uniform(-3.0, 0.0),
            "fall": rng.uniform(2.2, 6.5),
            "drift": rng.uniform(1.0, 4.0),
            "wind": rng.uniform(-1.2, 1.2),
            "phase": rng.uniform(0.0, 6.28),
            "glyph": rng.choice(SNOW_GLYPHS),
            "style": rng.choice((WHITE, WHITE, WHITE, SKY, CYAN)),
        }

    def _resize_scene(self) -> None:
        self._rebuild_layout()
        w, h = self.w, self.h
        for flake in self.snowflakes:
            flake["x"] = flake["x"] % max(1.0, float(w))
            flake["y"] = flake["y"] % max(1.0, float(h))
        for mouse in self.mice:
            mouse.y = float(max(self.mouse_top, min(self.mouse_bottom, mouse.y)))
            mouse.x = max(-float(MOUSE_W), min(float(w + 1), mouse.x))
        for bird in self.birds:
            bird.base_y = max(float(self.bird_top), min(float(self.bird_bottom), bird.base_y))
            bird.y = max(float(self.bird_top), min(float(max(self.bird_top, self.bird_bottom + 2)), bird.y))
            bird.x = max(-12.0, min(float(w + 1), bird.x))

    def _start_santa(self) -> None:
        candidates = [m for m in self.mice if not m.santa]
        if not candidates:
            return
        mouse = self.rng.choice(candidates)
        mouse.santa = True
        mouse.santa_left = self.rng.uniform(11.0, 17.0)
        self.santa_seen += 1

    def _update_scene(self, dt: float) -> None:
        for flake in self.snowflakes:
            flake["y"] += flake["fall"] * dt
            flake["x"] += (flake["wind"] + math.sin(self.time * 1.3 + flake["phase"]) * flake["drift"]) * dt
            if flake["y"] > self.h + 1:
                flake.update(self._new_flake(random_y=False))
            if flake["x"] < -1:
                flake["x"] += self.w + 2
            elif flake["x"] > self.w + 1:
                flake["x"] -= self.w + 2

        for mouse in self.mice:
            mouse.update(dt)
        for bird in self.birds:
            bird.update(dt)

        self.santa_timer -= dt
        if self.santa_timer <= 0:
            self._start_santa()
            self.santa_timer = self.santa_next

    def _draw_pine(self, frame: Frame, tree: Dict[str, Any]) -> None:
        cx, height, width, top = tree["cx"], tree["height"], tree["width"], tree["top"]
        base = self.ground_y - 1
        trunk_h = 2 if height >= 6 else 1
        foliage_bottom = base - trunk_h
        top_y = foliage_bottom - height + 1
        style = tree["style"]
        for dy in range(foliage_bottom + 1, base + 1):
            for dx in (-1, 0, 1):
                if height >= 5:
                    frame.put(cx + dx, dy, "█" if dx == 0 else "║", BROWN)
                else:
                    frame.put(cx + dx, dy, "║" if dx == 0 else " ", BROWN)
        half_max = width // 2
        for i in range(height):
            y = top_y + i
            if y < 0 or y >= frame.h:
                continue
            half = int(round((i + 1) * half_max / max(1, height)))
            if half <= 0:
                frame.put(cx, y, "▲", WHITE)
                continue
            left, right = cx - half, cx + half
            frame.put(left, y, "/", style)
            frame.put(right, y, "\\", style)
            for dx in range(-half + 1, half):
                frame.put(cx + dx, y, "░" if (dx + i) % 2 else "▒", style)
            if i % 3 == 2 or i == height - 1:
                # Snow sitting on the outer tips of a branch row.
                frame.put(left, y, "/", WHITE if i == height - 1 else style)
                frame.put(right, y, "\\", WHITE if i == height - 1 else style)
                frame.put(left + 1, y, "*", WHITE)
                frame.put(right - 1, y, "*", WHITE)
                frame.put(cx, y - 1, "*", WHITE)
                if i == height - 1:
                    frame.put(cx, y, "❄", WHITE)
        for light in tree["lights"]:
            if math.sin(self.time * 1.5 + light["phase"]) < -0.55:
                continue
            ly = top_y + light["dy"]
            lx = cx + light["dx"]
            frame.put(lx, ly, "●", light["style"])
            if light["style"] == YELLOW:
                frame.put(lx, ly, "●", YELLOW)

    def _draw_ground(self, frame: Frame) -> None:
        w, h = frame.w, frame.h
        gy = self.ground_y
        for x in range(w):
            wave = int(round(1.1 * math.sin(x * 0.19 + self.time * 0.25) + 0.7 * math.sin(x * 0.071 + 1.3)))
            surface = max(0, min(h - 1, gy - max(0, wave)))
            frame.put(x, gy, "▁", WHITE if (x // 4) % 2 else SKY)
            for yy in range(surface, min(h, gy + 2)):
                if yy != gy:
                    ch = "░" if (x + yy) % 4 else "·"
                    frame.put(x, yy, ch, DIM if (x + yy) % 2 else SKY)
            for yy in range(gy + 2, h):
                ch = "░" if (x * 3 + yy) % 5 else "·"
                frame.put(x, yy, ch, DIM if (x + yy * 2) % 3 else SKY)
            if wave > 1 and gy - 1 >= 0:
                frame.put(x, gy - 1, "·", WHITE)

    def _draw_scene(self, frame: Frame) -> None:
        w, h = frame.w, frame.h

        for star in self.stars:
            if math.sin(self.time * 1.7 + star["phase"]) > -0.45:
                glyph = "✦" if star["style"] != BLUE else "★"
                frame.put(star["x"], star["y"], glyph, star["style"])
        if w >= 50 and h >= 18:
            mx = w - 10
            frame.text(mx, 2, " _   ", SKY)
            frame.text(mx, 3, "( )  ", SKY)
            frame.text(mx, 4, " `   ", SKY)

        for tree in self.trees:
            self._draw_pine(frame, tree)

        self._draw_ground(frame)

        # Birds fly between the trees.
        for bird in self.birds:
            draw_bird(
                frame, int(round(bird.x)), int(round(bird.y)), bird.facing,
                bird.style, bird.phase, perched=False,
            )

        # Mice run through the snow, including the occasional Santa mouse.
        for mouse in self.mice:
            twitch = mouse.state == "twitch" or mouse.twitch_timer > 0
            draw_mouse(
                frame, int(round(mouse.x)), int(round(mouse.y)), mouse.facing,
                mouse.style, mouse.phase * 9.0, twitch=twitch, santa=mouse.santa,
            )

        # Snow falls in front of everything.
        for flake in self.snowflakes:
            glyph = flake["glyph"] if not self.ascii_only else flake["glyph"]
            frame.put(int(round(flake["x"])), int(round(flake["y"])), glyph, flake["style"])


def create(
    width: int,
    height: int,
    ascii_only: bool = False,
    rng: Optional[random.Random] = None,
    ui_visible: bool = True,
) -> WinterChannel:
    return WinterChannel(width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible)

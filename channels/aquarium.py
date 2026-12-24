"""Channel 2: Fish Tank."""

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
from sprites import draw_crab, draw_fish

NAME = "Fish Tank"
NUMBER = 2
TAGLINE = "Colourful fish, rising bubbles, and swaying plants."

FISH_W = 12
BIG_FISH_W = 25
CRAB_W = 12
MAX_FISH = 22


class Fish:
    def __init__(self, channel: "AquariumChannel", big: bool = False, x: Optional[float] = None, y: Optional[float] = None) -> None:
        rng = channel.rng
        self.channel = channel
        self.big = big
        self.style = rng.choice((YELLOW, CYAN, WHITE, BLUE, ORANGE, PINK, RED)) if not big else rng.choice((YELLOW, CYAN, RED, WHITE))
        self.facing = rng.choice((-1, 1))
        self.phase = rng.uniform(0.0, 20.0)
        self.base_y = float(y if y is not None else rng.uniform(channel.fish_top, channel.fish_bottom))
        top = channel.fish_top if not big else channel.big_top
        bottom = channel.fish_bottom if not big else channel.big_bottom
        self.base_y = max(float(top), min(float(max(top, bottom)), self.base_y))
        self.x = float(x) if x is not None else (-BIG_FISH_W if big else -FISH_W) if self.facing > 0 else float(channel.w + 1)
        speed = rng.uniform(4.0, 7.0) if big else rng.uniform(8.0, 16.0)
        self.vx = self.facing * speed
        self.wobble = rng.uniform(0.7, 1.7) if not big else rng.uniform(0.4, 0.9)
        self.freq = rng.uniform(1.2, 2.2)
        self.age = 0.0
        self.y = self.base_y

    def update(self, dt: float) -> None:
        ch = self.channel
        self.age += dt
        self.x += self.vx * dt
        self.y = self.base_y + math.sin(self.age * self.freq + self.phase) * self.wobble
        self.y = max(float(ch.fish_top), min(float(max(ch.fish_top, ch.fish_bottom)), self.y)) if not self.big else max(0.0, self.y)
        width = BIG_FISH_W if self.big else FISH_W
        if self.vx > 0 and self.x > ch.w + 2:
            self._wrap(-width - 1)
        elif self.vx < 0 and self.x < -width - 2:
            self._wrap(ch.w + 1)

    def _wrap(self, new_x: float) -> None:
        ch = self.channel
        rng = ch.rng
        self.x = float(new_x)
        if self.big:
            self.base_y = rng.uniform(ch.big_top, max(ch.big_top, ch.big_bottom))
        else:
            self.base_y = rng.uniform(ch.fish_top, max(ch.fish_top, ch.fish_bottom))
        self.y = self.base_y

    def clamp_to(self) -> None:
        ch = self.channel
        width = BIG_FISH_W if self.big else FISH_W
        self.x = max(float(-width - 1), min(float(ch.w + 1), self.x))
        top = ch.big_top if self.big else ch.fish_top
        bottom = ch.big_bottom if self.big else ch.fish_bottom
        self.base_y = max(float(top), min(float(max(top, bottom)), self.base_y))
        self.y = max(float(top), min(float(max(top, bottom) + 1), self.y))


class Crab:
    def __init__(self, channel: "AquariumChannel") -> None:
        rng = channel.rng
        self.channel = channel
        self.facing = rng.choice((-1, 1))
        self.style = rng.choice((RED, RED, ORANGE, WHITE))
        self.x = float(-CRAB_W if self.facing > 0 else channel.w + 1)
        self.y = float(channel.bottom_y - 4)
        self.vx = self.facing * rng.uniform(4.5, 7.5)
        self.phase = rng.uniform(0.0, 5.0)
        self.age = 0.0

    def update(self, dt: float) -> None:
        ch = self.channel
        self.age += dt
        self.phase += dt * 7.0
        self.x += self.vx * dt
        self.y = float(ch.bottom_y - 4)
        if self.vx > 0 and self.x > ch.w + 2:
            self.x = float(-CRAB_W - 1)
        elif self.vx < 0 and self.x < -CRAB_W - 2:
            self.x = float(ch.w + 1)

    def clamp_to(self) -> None:
        ch = self.channel
        self.x = max(float(-CRAB_W - 1), min(float(ch.w + 1), self.x))
        self.y = float(ch.bottom_y - 4)


class Bubble:
    def __init__(self, channel: "AquariumChannel", x: Optional[float] = None, y: Optional[float] = None) -> None:
        rng = channel.rng
        self.channel = channel
        self.x = float(x if x is not None else rng.uniform(1, max(1, channel.w - 2)))
        self.y = float(y if y is not None else channel.bottom_y - rng.uniform(0.0, 3.0))
        self.speed = rng.uniform(1.5, 4.0)
        self.phase = rng.uniform(0.0, 6.28)
        self.size = rng.choice((0, 1, 1, 2))  # small, medium, large
        self.style = rng.choice((CYAN, SKY, BLUE, WHITE))
        self.age = 0.0

    def update(self, dt: float) -> None:
        self.age += dt
        self.y -= self.speed * dt
        self.x += math.sin(self.age * 2.2 + self.phase) * 0.6 * dt
        if self.y < max(1.0, self.channel.surface_y + 1.0):
            self.reset()

    def reset(self) -> None:
        ch = self.channel
        self.x = ch.rng.uniform(1, max(1, ch.w - 2))
        self.y = float(ch.bottom_y - ch.rng.uniform(0, 3))
        self.speed = ch.rng.uniform(1.5, 4.0)
        self.phase = ch.rng.uniform(0.0, 6.28)
        self.style = ch.rng.choice((CYAN, SKY, BLUE, WHITE))
        self.age = 0.0


class AquariumChannel(BaseChannel):
    id = "aquarium"
    number = NUMBER
    name = NAME
    tagline = TAGLINE

    def _init_scene(self) -> None:
        self.fish: List[Fish] = []
        self.big_fish: Optional[Fish] = None
        self.crab: Optional[Crab] = None
        self.bubbles: List[Bubble] = []
        self.special_timer = self.rng.uniform(9.0, 20.0)
        self._rebuild_layout()
        count = min(9, max(4, self.w // 16 + 2))
        for _ in range(count):
            self.fish.append(self._new_fish())
        bubble_count = min(36, max(8, self.w // 5))
        for _ in range(bubble_count):
            self.bubbles.append(Bubble(self))

    def _new_fish(self, x: Optional[float] = None, y: Optional[float] = None) -> Fish:
        return Fish(self, big=False, x=x, y=y)

    def _rebuild_layout(self) -> None:
        w, h = self.w, self.h
        if h >= 14:
            self.surface_y = 2
            self.bottom_y = h - 4
        else:
            self.surface_y = 0
            self.bottom_y = max(1, h - 2)
        self.fish_top = self.surface_y + 2
        self.fish_bottom = max(self.fish_top, self.bottom_y - 6)
        self.big_top = self.fish_top + 1
        self.big_bottom = max(self.big_top, self.fish_bottom - 1)
        rng = self.rng
        # Seaweed positions are spread along the floor.
        self.plants: List[Dict[str, Any]] = []
        plant_count = max(2, min(8, w // 14))
        for i in range(plant_count):
            px = int((i + 0.5) * w / plant_count) + rng.randint(-max(1, w // 40), max(1, w // 40))
            px = max(1, min(w - 2, px))
            self.plants.append(
                {
                    "x": px,
                    "height": rng.randint(4, max(5, min(11, max(5, self.bottom_y - self.surface_y - 4)))),
                    "phase": rng.uniform(0.0, 6.28),
                    "style": rng.choice((GREEN, GREEN, CYAN)),
                    "lean": rng.uniform(0.7, 1.4),
                }
            )
        # Rocks on the sand.
        self.rocks: List[Tuple[int, int, int]] = []
        for _ in range(max(2, min(5, w // 28))):
            rx = rng.randint(1, max(1, w - 6))
            rw = rng.randint(3, 5)
            self.rocks.append((rx, rw, rng.choice((BROWN, DIM))))

        # Coral colonies rooted on the sandy floor: branching, fan, and tube coral.
        self.corals: List[Dict[str, Any]] = []
        coral_count = max(2, min(6, w // 22))
        for i in range(coral_count):
            cx = int((i + 0.5) * w / coral_count) + rng.randint(-3, 3)
            cx = max(2, min(w - 3, cx))
            max_h = max(3, min(9, self.bottom_y - self.surface_y - 5))
            self.corals.append(
                {
                    "x": cx,
                    "height": rng.randint(max(3, max_h - 3), max_h),
                    "kind": ("branch", "fan", "tube")[i % 3],
                    "style": (PINK, RED, ORANGE, MAGENTA, YELLOW, CYAN)[i % 6],
                    "phase": rng.uniform(0.0, 6.28),
                }
            )

        # Pebbles and little shells scattered on the sand for texture.
        self.pebbles: List[Tuple[int, str, int]] = []
        for _ in range(max(8, min(36, w // 3))):
            self.pebbles.append(
                (rng.randint(0, max(0, w - 1)), rng.choice(("·", "▪", ".", "•")), rng.choice((BROWN, ORANGE, WHITE, PINK)))
            )
        self.shells: List[Tuple[int, int]] = []
        for _ in range(max(1, min(4, w // 30))):
            self.shells.append((rng.randint(1, max(1, w - 5)), rng.choice((WHITE, PINK, YELLOW))))

        # Small coordinated schools of tiny fish that sweep through the tank.
        self.schools: List[Dict[str, Any]] = []
        school_count = 2 if w >= 74 else 1
        for i in range(school_count):
            self.schools.append(
                {
                    "offset": rng.uniform(0.0, 1.0),
                    "speed": rng.uniform(0.012, 0.022),
                    "dir": rng.choice((-1, 1)),
                    "fy": rng.uniform(0.35, 0.75),
                    "phase": rng.uniform(0.0, 6.28),
                    "style": (CYAN, YELLOW, PINK)[i % 3],
                    "accent": (SKY, WHITE, ORANGE)[i % 3],
                    "count": 14 if w >= 100 else 10,
                }
            )

    def _resize_scene(self) -> None:
        self._rebuild_layout()
        for fish in self.fish:
            fish.clamp_to()
        if self.big_fish is not None:
            self.big_fish.clamp_to()
        if self.crab is not None:
            self.crab.clamp_to()
        for bubble in self.bubbles:
            bubble.x = max(0.0, min(float(max(0, self.w - 1)), bubble.x))
            bubble.y = min(float(max(0, self.bottom_y)), max(0.0, bubble.y))

    def introduce_special(self, kind: str) -> None:
        """Bring in a large fish or a crab (used by the scene and by tests)."""
        if kind == "fish" and self.big_fish is None:
            self.big_fish = Fish(self, big=True)
        elif kind == "crab" and self.crab is None:
            self.crab = Crab(self)

    def add_fish(self, count: int = 4) -> None:
        for _ in range(max(0, int(count))):
            if len(self.fish) >= MAX_FISH:
                self.fish.pop(0)
            self.fish.append(self._new_fish())

    def _update_scene(self, dt: float) -> None:
        for fish in self.fish:
            fish.update(dt)
        if self.big_fish is not None:
            self.big_fish.update(dt)
        if self.crab is not None:
            self.crab.update(dt)
        for bubble in self.bubbles:
            bubble.update(dt)

        self.special_timer -= dt
        if self.special_timer <= 0:
            self.special_timer = self.rng.uniform(18.0, 36.0)
            if self.big_fish is None and self.crab is None:
                self.introduce_special("fish" if self.rng.random() < 0.6 else "crab")
            elif self.big_fish is not None and self.crab is None and self.rng.random() < 0.55:
                self.introduce_special("crab")
            elif self.crab is not None and self.big_fish is None and self.rng.random() < 0.55:
                self.introduce_special("fish")

    def _draw_plant(self, frame: Frame, plant: Dict[str, Any]) -> None:
        x = plant["x"]
        height = plant["height"]
        style = plant["style"]
        for i in range(height):
            y = self.bottom_y - 1 - i
            if y < 0:
                break
            sway = math.sin(self.time * 1.7 + plant["phase"] + i * 0.42) * plant["lean"] * (i / max(1, height))
            px = int(round(x + sway))
            glyph = "}" if i % 2 == 0 else "{" if not self.ascii_only else ")"
            if i % 3 == 2:
                glyph = "(" if i % 2 == 0 else ")"
            if i == height - 1:
                glyph = "✦" if style == GREEN else "•"
            frame.put(px, y, glyph, style)
            if i % 3 == 1:
                side = -1 if (i // 3) % 2 == 0 else 1
                frame.put(px + side, y, ")" if side > 0 else "(", style)
                frame.put(px + side * 2, y - 1, "·", style if style != CYAN else SKY)

    def _draw_coral(self, frame: Frame, coral: Dict[str, Any]) -> None:
        x = coral["x"]
        base = self.bottom_y - 1
        height = coral["height"]
        style = coral["style"]
        phase = coral["phase"]
        sway = int(round(math.sin(self.time * 1.15 + phase) * 0.75))
        kind = coral["kind"]
        if kind == "branch":
            frame.put(x, base, "█", style)
            for i in range(1, height + 1):
                yy = base - i
                if yy < self.surface_y + 2:
                    break
                bend = int(round(math.sin(self.time * 0.9 + phase + i * 0.35) * (i / max(1, height)) * 1.1))
                px = x + bend
                frame.put(px, yy, "│" if i % 2 else ("(" if sway < 0 else ")"), style)
                if i in (2, max(2, height // 2), max(2, height - 1)):
                    frame.put(px - 1, yy, "/", style)
                    frame.put(px + 1, yy, "\\", style)
                    frame.put(px - 2, yy - 1, "o" if i % 2 else "·", ORANGE if i % 2 else PINK)
                    frame.put(px + 2, yy - 1, "o" if i % 2 else "·", ORANGE if i % 2 else PINK)
            tip_x = x + sway
            frame.put(tip_x, base - height - 1, "✦" if height % 2 else "o", YELLOW if style != YELLOW else WHITE)
        elif kind == "fan":
            for j in range(height + 1):
                yy = base - j
                if yy < self.surface_y + 2:
                    break
                half = 1 + j // 2
                for dx in range(-half, half + 1):
                    if (dx + j) % 2 == 0 and yy == base - j:
                        glyph = "|" if abs(dx) <= 1 and j < 3 else ("─" if (dx + j) % 4 == 0 else "·")
                        frame.put(x + dx + int(round(math.sin(self.time * 1.2 + phase + j * 0.4) * 0.5)), yy, glyph, style if abs(dx) < half else (PINK if style != PINK else CYAN))
            frame.put(x, base + 1, "_", style)
            frame.put(x + sway, base - height - 1, "✦", YELLOW)
        else:
            heights = (height, max(2, height - 2), max(1, height - 4))
            for col, ch_h in enumerate(heights):
                px = x + col * 2
                for j in range(ch_h):
                    yy = base - j
                    if yy < self.surface_y + 2:
                        break
                    frame.put(px, yy, "|" if j % 2 else ":", style)
                    if j in (ch_h // 2,):
                        frame.put(px, yy, "─", ORANGE)
                frame.put(px, base - ch_h, "o" if col != 1 else "O", YELLOW if col == 1 else style)
                if col == 0:
                    frame.put(px - 1, base, "/", style)
                    frame.put(px - 1, base - 1, "·", PINK)

    def _draw_schools(self, frame: Frame) -> None:
        w = frame.w
        top = self.fish_top
        bottom = self.fish_bottom
        for si, school in enumerate(self.schools):
            span = w + 70
            base = (self.time * school["speed"] + school["offset"]) % 1.0
            if school["dir"] > 0:
                cx = -35 + base * span
            else:
                cx = w + 35 - base * span
            direction = school["dir"]
            cy = top + (bottom - top) * school["fy"] + math.sin(self.time * 0.8 + school["phase"]) * 2.5
            count = school["count"]
            for k in range(count):
                row = k // 4
                col = k % 4
                fx = int(round(cx + direction * (col * 4 - row * 1)))
                fy = int(round(cy + row * 2 - 3 + math.sin(self.time * 2.1 + k * 0.9 + school["phase"]) * 0.9))
                if fx < 0 or fx > w - 3 or fy < self.surface_y + 2 or fy >= self.bottom_y - 1:
                    continue
                glyph = "><>" if (k + int(self.time * 5)) % 3 else "<><"
                frame.text(fx, fy, glyph, school["style"] if k % 4 else school["accent"])
                if k % 3 == 0:
                    frame.put(fx - direction, fy, "·", school["accent"])

    def _draw_scene(self, frame: Frame) -> None:
        w, h = frame.w, frame.h
        surface = self.surface_y
        bottom = self.bottom_y

        # Water surface: two gently moving waves.
        if surface >= 0:
            for x in range(w):
                phase = self.time * 1.5 + x * 0.23
                if math.sin(phase) > -0.2:
                    frame.put(x, surface, "~" if (x + int(self.time * 4)) % 3 else "≈", CYAN if x % 5 else SKY)
                if surface + 1 < h and math.sin(phase + 1.2) > 0.15:
                    frame.put(x, surface + 1, "~", BLUE)

        # Slanting light rays made of sparse dots.
        for i, start_x in enumerate(range(0, w, max(24, w // 4))):
            for k in range(0, max(0, bottom - surface - 3), 2):
                px = start_x + int(k * 0.45) + int(2 * math.sin(self.time * 0.7 + i))
                py = surface + 2 + k
                if py < bottom:
                    frame.put(px, py, "·", DIM)

        # Sandy sea floor: dunes, ripples, and glittering grains.
        if 0 <= bottom < h:
            for x in range(w):
                ripple = math.sin(x * 0.45 + self.time * 0.8)
                if ripple > 0.55 and x % 3 == 0:
                    frame.put(x, bottom - 1, "~", ORANGE if x % 2 else BROWN)
                ch = "▁" if (x + int(self.time * 2)) % 7 not in (2, 5) else "~"
                frame.put(x, bottom, ch, BROWN if x % 4 else ORANGE)
                if x % 5 == 1:
                    frame.put(x, bottom - 1, ".", BROWN)
        if 0 <= bottom + 1 < h:
            for x in range(1, w, 3):
                frame.put(x, bottom + 1, "·", ORANGE if x % 2 else BROWN)
        if 0 <= bottom + 2 < h and bottom + 2 <= h - 2:
            for x in range(2, w, 5):
                frame.put(x, bottom + 2, "▪" if not self.ascii_only else ".", DIM)
        for px, glyph, style in self.pebbles:
            if 0 <= bottom + 1 < h:
                frame.put(px, bottom + 1, glyph if not self.ascii_only or glyph == "." else "·", style)
        for sx, style in self.shells:
            if 0 <= bottom - 1 < h:
                frame.text(sx, bottom - 1, "~o~", style)

        # Rocks.
        for rx, rw, style in self.rocks:
            if bottom - 1 >= 0:
                for k in range(rw):
                    frame.put(rx + k, bottom - 1, "▄" if k not in (0, rw - 1) else "▖", style)
                frame.put(rx + rw // 2, bottom - 2, "▄", style)
                frame.put(rx + rw // 2, bottom - 3, "·", ORANGE if style == BROWN else DIM)

        # Coral colonies sit behind the swaying plants and fish.
        for coral in self.corals:
            self._draw_coral(frame, coral)

        # Swaying underwater plants, rooted on the sand.
        for plant in self.plants:
            self._draw_plant(frame, plant)

        # Small schools sweep across the middle of the tank.
        self._draw_schools(frame)

        # Fish swim in front of the plants, with the big fish behind the rest.
        if self.big_fish is not None:
            self._draw_fish(frame, self.big_fish)
        for fish in self.fish:
            self._draw_fish(frame, fish)
        if self.crab is not None:
            draw_crab(frame, int(round(self.crab.x)), int(round(self.crab.y)), self.crab.style, self.crab.phase)

        # Rising bubbles.
        for bubble in self.bubbles:
            bx, by = int(round(bubble.x)), int(round(bubble.y))
            if bubble.size == 2:
                frame.put(bx, by, "O", bubble.style)
                frame.put(bx - 1, by, "(", bubble.style)
                frame.put(bx + 1, by, ")", bubble.style)
            elif bubble.size == 1:
                frame.put(bx, by, "o", bubble.style)
            else:
                frame.put(bx, by, "°", bubble.style)
                if math.sin(bubble.age * 3 + bubble.phase) > 0.55:
                    frame.put(bx + 2, by - 1, "·", bubble.style)

    def _draw_fish(self, frame: Frame, fish: Fish) -> None:
        draw_fish(
            frame, int(round(fish.x)), int(round(fish.y)), fish.facing,
            fish.style, fish.age * 8.5 + fish.phase, big=fish.big,
        )
        if fish.big:
            # A visible eye and a few sparkles make the big fish easy to spot.
            ex = int(round(fish.x)) + (9 if fish.facing > 0 else BIG_FISH_W - 11)
            ey = int(round(fish.y)) + 1
            frame.put(ex, ey, "o", WHITE)
            if math.sin(self.time * 3.0 + fish.phase) > 0.2:
                frame.put(int(round(fish.x)) + (3 if fish.facing > 0 else BIG_FISH_W - 7), int(round(fish.y)) - 1, "✦", YELLOW)


def create(
    width: int,
    height: int,
    ascii_only: bool = False,
    rng: Optional[random.Random] = None,
    ui_visible: bool = True,
) -> AquariumChannel:
    return AquariumChannel(width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible)

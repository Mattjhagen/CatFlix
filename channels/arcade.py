"""Channel 17: MattFlix Arcade.

An original retro arcade-inspired autonomous animation: a little pixel cat
ship glides along the lower playfield catching falling stars and gems while
dodging bouncing hazards, with drifting invader sprites, score popups, and
colourful particle bursts.  Everything is animated natively in the terminal.
"""

from __future__ import annotations

import math
import random
from typing import Any, Dict, List, Optional

from engine import (
    BaseChannel,
    Frame,
    BLUE,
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
from sprites import draw_art

NAME = "MattFlix Arcade"
NUMBER = 17
TAGLINE = "Original retro arcade action: sprites, collectibles, combos, and colorful effects."

HERO_A = (
    " /\\_/\\ ",
    "( o.o )",
    " > ^ < ",
)
HERO_SHIELD = (
    " /\\_/\\ ",
    "( O.O )",
    " > ~ < ",
)
INVADER_ART = (
    " /\\_/\\ ",
    "( o o )",
)
HAZARD_ART = (
    "\\_/",
    "/ \\",
)
COLLECT_GLYPHS = ("✦", "★", "◆", "●", "✧", "◇")
COLLECT_STYLES = (YELLOW, CYAN, PINK, WHITE, GREEN, ORANGE, MAGENTA)


class Collectible:
    def __init__(self, ch: "ArcadeChannel", x: float, y: float, kind: str = "orb") -> None:
        rng = ch.rng
        self.x = float(x)
        self.base_x = float(x)
        self.y = float(y)
        self.vy = rng.uniform(3.8, 6.2) if kind != "gem" else rng.uniform(2.8, 4.4)
        self.phase = rng.uniform(0.0, 6.28)
        self.sway = rng.uniform(1.0, 3.0)
        self.age = 0.0
        self.kind = kind
        self.value = 1 if kind == "orb" else (3 if kind == "star" else 10)
        self.style = YELLOW if kind == "star" else (SKY if kind == "orb" else PINK)
        self.glyph = "★" if kind == "star" else ("◆" if kind == "gem" else "●")
        if kind == "star" and rng.random() < 0.4:
            self.style = rng.choice(COLLECT_STYLES)
        elif kind == "orb":
            self.style = rng.choice((CYAN, SKY, WHITE, GREEN, ORANGE))

    def update(self, ch: "ArcadeChannel", dt: float) -> None:
        self.age += dt
        self.y += self.vy * dt
        self.x = self.base_x + math.sin(self.age * 2.2 + self.phase) * self.sway

    def draw(self, frame: Frame) -> None:
        ix, iy = int(round(self.x)), int(round(self.y))
        pulse = math.sin(self.age * 5.0 + self.phase) > -0.3
        frame.put(ix, iy, self.glyph if pulse else ("*" if self.kind != "gem" else "◇"), self.style)
        if self.kind == "gem":
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                frame.put(ix + dx, iy + dy, "·", self.style)
        else:
            frame.put(ix - 1, iy, "·", DIM)
            frame.put(ix + 1, iy, "·", DIM)


class Hazard:
    def __init__(self, ch: "ArcadeChannel", x: float, y: float, direction: int) -> None:
        rng = ch.rng
        self.x = float(x)
        self.y = float(y)
        self.vx = direction * rng.uniform(6.0, 11.0)
        self.vy = rng.uniform(4.0, 8.0) * rng.choice((-1, 1))
        self.style = rng.choice((RED, MAGENTA, ORANGE, PINK))
        self.phase = rng.uniform(0.0, 6.28)
        self.age = 0.0

    def update(self, ch: "ArcadeChannel", dt: float) -> None:
        self.age += dt
        self.x += self.vx * dt
        self.y += self.vy * dt
        left, right, top, bottom = ch._play_bounds()
        if self.x < left:
            self.x = float(left)
            self.vx = abs(self.vx)
        elif self.x > right - 3:
            self.x = float(max(left, right - 3))
            self.vx = -abs(self.vx)
        if self.y < top + 1:
            self.y = float(top + 1)
            self.vy = abs(self.vy)
        elif self.y > bottom - 2:
            self.y = float(max(top + 1, bottom - 2))
            self.vy = -abs(self.vy)

    def draw(self, frame: Frame) -> None:
        ix, iy = int(round(self.x)), int(round(self.y))
        spin = int(self.age * 6.0 + self.phase) % 4
        art = HAZARD_ART[spin % 2] if spin < 2 else ("/^\\", "\\ /")
        draw_art(frame, art, ix, iy, self.style, 1)
        frame.put(ix + 1, iy + 1, "x", WHITE if spin % 2 else self.style)


class ArcadeChannel(BaseChannel):
    id = "arcade"
    number = NUMBER
    name = NAME
    tagline = TAGLINE

    def _init_scene(self) -> None:
        self.hero: Dict[str, Any] = {}
        self.collectibles: List[Collectible] = []
        self.hazards: List[Hazard] = []
        self.invaders: List[Dict[str, Any]] = []
        self.particles: List[Dict[str, Any]] = []
        self.popups: List[Dict[str, Any]] = []
        self.score = 0
        self.collected = 0
        self.level = 1
        self.combo = 0
        self._spawn_timer = 0.4
        self._hazard_timer = 5.0
        self._build_field()
        # A few starter collectibles so the scene is busy immediately.
        for i in range(4):
            x = self.rng.uniform(self.hero["min_x"], self.hero["max_x"])
            y = self.rng.uniform(float(self.top + 3), float(self.hero["y"] - 4))
            self.collectibles.append(Collectible(self, x, y, "orb"))

    def _play_bounds(self) -> tuple:
        left = 2 if self.w >= 30 else 0
        right = self.w - 2 if self.w >= 30 else self.w
        top = self.top
        bottom = max(top + 4, self.h - (3 if self.h >= 10 else 1))
        return left, right, top, bottom

    def _build_field(self) -> None:
        w, h = self.w, self.h
        rng = self.rng
        self.top = 3 if h >= 14 else (2 if h >= 10 else 0)
        left, right, top, bottom = self._play_bounds()
        hero_y = max(top + 3, bottom - 4)
        self.hero = {
            "x": float((left + right) / 2.0),
            "start_x": float((left + right) / 2.0),
            "y": float(hero_y),
            "min_x": float(left + 1),
            "max_x": float(max(left + 1, right - 8)),
            "vx": 0.0,
            "speed": 22.0,
            "hurt_timer": 0.0,
            "width": 7,
        }
        # Retro invader formation near the top of the playfield.
        self.invaders = []
        cols = max(4, min(9, w // 12))
        rows = 1 if h < 16 else 2
        spacing = 7
        total_w = cols * spacing
        start_x = max(left + 2, (left + right - total_w) // 2)
        for r in range(rows):
            for c in range(cols):
                self.invaders.append(
                    {
                        "base_x": start_x + c * spacing + (spacing // 2 if r % 2 else 0),
                        "y": top + 1 + r * 3,
                        "phase": rng.uniform(0.0, 6.28),
                        "style": rng.choice((MAGENTA, PINK, CYAN, GREEN, YELLOW, ORANGE)),
                        "age": rng.uniform(0.0, 4.0),
                    }
                )

    def _resize_scene(self) -> None:
        w, h = self.w, self.h
        self._build_field()
        for item in self.collectibles:
            item.base_x = max(float(self.hero["min_x"]), min(float(self.hero["max_x"]), item.base_x))
            item.x = max(0.0, min(float(w - 1), item.x))
            item.y = min(item.y, float(max(0, h - 1)))
        for hazard in self.hazards:
            left, right, top, bottom = self._play_bounds()
            hazard.x = max(float(left), min(float(max(left, right - 4)), hazard.x))
            hazard.y = max(float(top + 1), min(float(max(top + 1, bottom - 2)), hazard.y))
        for particle in self.particles:
            particle["x"] = max(0.0, min(float(w - 1), particle["x"]))
            particle["y"] = max(0.0, min(float(h - 1), particle["y"]))
        for invader in self.invaders:
            invader["y"] = min(invader["y"], max(self.top + 1, h - 6))

    # -- effects -------------------------------------------------------------

    def _burst(self, x: float, y: float, style: int, count: int = 8, speed: float = 11.0) -> None:
        rng = self.rng
        for _ in range(count):
            if len(self.particles) >= 90:
                return
            angle = rng.uniform(0.0, math.tau)
            velocity = rng.uniform(speed * 0.35, speed)
            self.particles.append(
                {
                    "x": x,
                    "y": y,
                    "vx": math.cos(angle) * velocity,
                    "vy": math.sin(angle) * velocity,
                    "age": 0.0,
                    "life": rng.uniform(0.35, 0.8),
                    "glyph": rng.choice(("✦", "+", "·", "*", "•")),
                    "style": style if rng.random() < 0.7 else rng.choice(COLLECT_STYLES),
                }
            )

    def _spawn_collectible(self, from_invader: bool = False) -> None:
        if len(self.collectibles) >= max(10, self.w // 8):
            return
        rng = self.rng
        left, right, top, bottom = self._play_bounds()
        if from_invader and self.invaders:
            invader = rng.choice(self.invaders)
            x = float(invader["base_x"]) + (rng.uniform(-2.0, 2.0) if invader else 0.0)
            y = float(invader["y"] + 2)
        else:
            x = rng.uniform(float(left + 2), float(max(left + 3, right - 3)))
            y = float(top + 2)
        roll = rng.random()
        if roll < 0.08 and self.level >= 2:
            kind = "gem"
        elif roll < 0.35:
            kind = "star"
        else:
            kind = "orb"
        self.collectibles.append(Collectible(self, min(max(x, left + 1), right - 2), y, kind))

    def _collect(self, item: Collectible) -> None:
        self.score += item.value + min(3, self.combo // 3)
        self.collected += 1
        self.combo += 1
        style = YELLOW if item.kind == "star" else (PINK if item.kind == "gem" else CYAN)
        self._burst(item.x, item.y, style, count=8 if item.kind != "gem" else 14)
        if item.kind != "orb" or self.ui_visible:
            self.popups.append(
                {
                    "x": item.x,
                    "y": item.y - 1,
                    "text": f"+{item.value}",
                    "age": 0.0,
                    "life": 0.7,
                    "style": style,
                }
            )
        new_level = 1 + self.collected // 12
        if new_level != self.level:
            self.level = new_level
            self._burst(self.hero["x"] + 3.0, self.hero["y"], YELLOW, count=16, speed=15.0)
        if item.kind == "gem":
            self.add_mice(1)

    def _update_scene(self, dt: float) -> None:
        hero = self.hero
        hero["hurt_timer"] = max(0.0, float(hero["hurt_timer"]) - dt)

        # Invaders sway slowly side to side as one formation.
        sway = math.sin(self.time * 0.65) * max(2.0, min(10.0, self.w * 0.06))
        for invader in self.invaders:
            invader["phase"] += dt
            invader["age"] += dt

        # Hero autopilot: seek the lowest nearby collectible, avoid hazards.
        target_x = hero["x"]
        nearest: Optional[Collectible] = None
        nearest_score = float("inf")
        for item in self.collectibles:
            if item.y > hero["y"] - 2:
                continue
            estimate = (hero["y"] - item.y) / max(1.0, item.vy)
            value_bonus = 1.5 if item.kind == "gem" else (0.6 if item.kind == "star" else 0.0)
            score = estimate - value_bonus + abs(item.x - hero["x"]) / max(8.0, hero["speed"]) * 0.6
            if score < nearest_score:
                nearest_score = score
                nearest = item
        if nearest is not None:
            target_x = nearest.x - 3.0
        else:
            target_x = hero["start_x"] + math.sin(self.time * 0.8) * max(3.0, self.w * 0.12)
        # Push away from hazards that are close to the hero row.
        for hazard in self.hazards:
            dx = hero["x"] - hazard.x
            if abs(dx) < 9 and abs(hazard.y - hero["y"]) < 5:
                push = (9 - abs(dx)) * (1 if dx >= 0 else -1)
                target_x += push * 1.6
        target_x = max(hero["min_x"], min(hero["max_x"], target_x))
        desired_vx = max(-hero["speed"], min(hero["speed"], (target_x - hero["x"]) * 4.0))
        blend = min(1.0, dt * 6.0)
        hero["vx"] += (desired_vx - hero["vx"]) * blend
        hero["x"] += hero["vx"] * dt
        if hero["x"] < hero["min_x"]:
            hero["x"] = hero["min_x"]
            hero["vx"] = max(0.0, hero["vx"])
        elif hero["x"] > hero["max_x"]:
            hero["x"] = hero["max_x"]
            hero["vx"] = min(0.0, hero["vx"])
        # Thruster sparkles behind the hero.
        if self.rng.random() < dt * 18.0 and len(self.particles) < 70:
            self.particles.append(
                {
                    "x": hero["x"] + 3.0 + self.rng.uniform(-2.5, 2.5),
                    "y": hero["y"] + 3.0,
                    "vx": self.rng.uniform(-1.5, 1.5) - hero["vx"] * 0.08,
                    "vy": self.rng.uniform(2.0, 5.0),
                    "age": 0.0,
                    "life": self.rng.uniform(0.2, 0.45),
                    "glyph": self.rng.choice(("·", ".", "'")),
                    "style": self.rng.choice((CYAN, BLUE, SKY)),
                }
            )

        # Spawning.
        self._spawn_timer -= dt
        if self._spawn_timer <= 0:
            self._spawn_timer = max(0.32, self.rng.uniform(0.65, 1.15) / (1.0 + (self.level - 1) * 0.14))
            self._spawn_collectible(from_invader=self.invaders and self.rng.random() < 0.35)
        self._hazard_timer -= dt
        max_hazards = min(4, 1 + self.level // 2)
        if self._hazard_timer <= 0 and len(self.hazards) < max_hazards:
            self._hazard_timer = self.rng.uniform(4.5, 8.0)
            left, right, top, bottom = self._play_bounds()
            self.hazards.append(
                Hazard(self, self.rng.uniform(left + 2, max(left + 3, right - 5)), float(top + 4), self.rng.choice((-1, 1)))
            )

        # Collectibles fall, get caught, or leave the screen.
        hero_left = hero["x"] - 1.0
        hero_right = hero["x"] + hero["width"] + 1.0
        hero_top = hero["y"] - 1.0
        hero_bottom = hero["y"] + 3.0
        kept: List[Collectible] = []
        for item in self.collectibles:
            item.update(self, dt)
            caught = hero_left <= item.x <= hero_right and hero_top <= item.y <= hero_bottom
            if caught:
                self._collect(item)
                continue
            if item.y <= self.h + 1:
                kept.append(item)
        self.collectibles = kept

        # Hazards bounce; collisions briefly stun the hero with no flashing.
        for hazard in self.hazards:
            hazard.update(self, dt)
            hit = (
                hero["hurt_timer"] <= 0
                and hazard.x + 1 >= hero_left
                and hazard.x - 1 <= hero_right
                and hazard.y + 1 >= hero_top
                and hazard.y - 1 <= hero_bottom
            )
            if hit:
                hero["hurt_timer"] = 1.2
                self.combo = 0
                self.score = max(0, self.score - 2)
                self._burst(hazard.x, hazard.y, RED, count=10, speed=13.0)
                hazard.vy = -hazard.vy
                hazard.vx = -hazard.vx

        for particle in self.particles:
            particle["age"] += dt
            particle["x"] += particle["vx"] * dt
            particle["y"] += particle["vy"] * dt
            particle["vy"] += 2.0 * dt
        self.particles = [p for p in self.particles if p["age"] < p["life"]]
        for popup in self.popups:
            popup["age"] += dt
            popup["y"] -= dt * 2.2
        self.popups = [p for p in self.popups if p["age"] < p["life"]]

    def _draw_scene(self, frame: Frame) -> None:
        w, h = frame.w, frame.h
        left, right, top, bottom = self._play_bounds()
        # Retro neon border and scanline stars.
        for y in range(top, bottom + 1):
            frame.put(left, y, "│" if y % 2 else ":", BLUE if y % 3 else DIM)
            frame.put(right - 1, y, "│" if y % 2 else ":", BLUE if y % 3 else DIM)
        for x in range(left, right, 2):
            frame.put(x, top, "─", DIM)
            frame.put(x, bottom, "─", DIM)
        for i in range(max(10, (w * h) // 130)):
            sx = (i * 37 + 5) % max(1, w)
            sy = top + (i * 13 + 3) % max(1, bottom - top)
            if math.sin(self.time * 1.4 + i * 1.7) > -0.2:
                frame.put(sx, sy, "·" if i % 3 else "✦", DIM if i % 2 else BLUE)

        # Invader formation.
        sway = math.sin(self.time * 0.65) * max(2.0, min(10.0, w * 0.06))
        for invader in self.invaders:
            ix = int(round(invader["base_x"] + sway))
            iy = int(round(invader["y"]))
            blink = math.sin(self.time * 2.0 + invader["phase"]) > -0.55
            style = invader["style"] if blink else SKY
            draw_art(frame, INVADER_ART, ix, iy, style, 1)
            frame.put(ix + 3, iy + 1, "o", WHITE)

        for collectible in self.collectibles:
            collectible.draw(frame)
        for hazard in self.hazards:
            hazard.draw(frame)

        # Hero sprite (with a soft shield aura while recovering).
        hero = self.hero
        hx = int(round(hero["x"]))
        hy = int(round(hero["y"]))
        art = HERO_SHIELD if hero["hurt_timer"] > 0 else HERO_A
        draw_art(frame, art, hx, hy, YELLOW if hero["hurt_timer"] <= 0 else CYAN, 1)
        frame.put(hx + 3, hy + 1, "o" if hero["hurt_timer"] <= 0 else "O", WHITE)
        frame.put(hx + 5, hy + 1, "o" if hero["hurt_timer"] <= 0 else "O", WHITE)
        # Soft shadow/glow under the hero.
        for dx in range(0, 7, 2):
            if math.sin(self.time * 4.0 + dx) > -0.6:
                frame.put(hx + dx, hy + 3, "▁", BLUE if dx % 4 else CYAN)
        if hero["hurt_timer"] > 0:
            pulse = math.sin(self.time * 6.0) > -0.4
            if pulse:
                for dx, dy in ((-1, 0), (7, 0), (-1, 2), (7, 2), (0, -1), (6, -1), (0, 3), (6, 3)):
                    frame.put(hx + dx, hy + dy, "·", CYAN)

        for particle in self.particles:
            age_ratio = particle["age"] / max(0.01, particle["life"])
            frame.put(
                int(round(particle["x"])),
                int(round(particle["y"])),
                particle["glyph"] if age_ratio < 0.6 else ".", particle["style"] if age_ratio < 0.75 else DIM,
            )
        for popup in self.popups:
            frame.text(int(round(popup["x"])), int(round(popup["y"])), popup["text"], popup["style"])
        # Small arcade scoreboard, only when the interface is visible.
        if self.ui_visible and w >= 34 and top >= 2:
            frame.text(3, 1, f"SCORE {self.score:04d}", YELLOW, max_width=14)
            frame.text(max(18, w // 2 - 6), 1, f"LV {self.level:02d}", CYAN, max_width=8)
            frame.text(max(30, w - 20), 1, f"COMBO x{min(9, self.combo):02d}", PINK, max_width=16)


def create(
    width: int,
    height: int,
    ascii_only: bool = False,
    rng: Optional[random.Random] = None,
    ui_visible: bool = True,
) -> ArcadeChannel:
    return ArcadeChannel(width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible)

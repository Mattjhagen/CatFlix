"""Channel 7: Cat City."""

from __future__ import annotations

import math
import random
import textwrap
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
from sprites import draw_cat, draw_mouse

NAME = "Cat City"
NUMBER = 7
TAGLINE = "Cats on patrol: chasing, napping, stretching, and plotting."

MOUSE_W = 11
MAX_MICE = 10
CAT_CHASE_SPEED = 11.5
MOUSE_FLEE_SPEED = 7.8

ENCOUNTER_JOKES: Tuple[Tuple[str, str], ...] = (
    ("MRROW?", "?"),
    ("YAP?", "!"),
    ("WHO GOES THERE?", "?"),
    ("BOX?", "★"),
    ("YARN?", "♥"),
    ("FEED ME", "!"),
    ("NAP TIME", "z"),
    ("PSPSPS?", "!"),
    ("TOUCH GRASS", "*"),
    ("I DO WHAT I WANT", "!"),
    ("YOUR CHAIR NOW", "★"),
    ("FOUR PAWS ARE BETTER", "!"),
    ("I MEANT TO DO THAT", "♥"),
    ("THIS IS MY WINDOW", "◇"),
    ("THE RED DOT WAS HERE", "?"),
)


class CityMouse:
    def __init__(self, ch: "CatCityChannel") -> None:
        rng = ch.rng
        self.ch = ch
        self.x = float(rng.uniform(0, max(0, ch.w - MOUSE_W)))
        self.facing = rng.choice((-1, 1))
        self.normal_speed = rng.uniform(6.5, 10.5)
        self.speed = self.normal_speed
        self.style = rng.choice((YELLOW, WHITE, SKY, CYAN, WHITE))
        self.phase = rng.uniform(0.0, 10.0)
        self.turn_timer = rng.uniform(0.8, 2.4)
        self.pause_timer = 0.0
        self.twitch_timer = 0.0
        self.flee_timer = 0.0
        self.fleeing = False

    @property
    def cx(self) -> float:
        return self.x + MOUSE_W / 2.0

    def start_flee(self, from_cx: float) -> None:
        self.facing = 1 if self.cx >= from_cx else -1
        self.flee_timer = 6.0
        self.fleeing = True
        self.pause_timer = 0.0
        self.twitch_timer = 0.0
        self.speed = MOUSE_FLEE_SPEED

    def evade(self, from_cx: float) -> None:
        """Escape a pouncing cat by popping up somewhere far away."""
        ch = self.ch
        w = ch.w
        if from_cx < w * 0.5:
            new_x = max(ch.w * 0.62, from_cx + w * 0.5)
            self.facing = 1
        else:
            new_x = min(w * 0.38 - MOUSE_W, from_cx - w * 0.5 - MOUSE_W)
            self.facing = -1
        self.x = float(max(0.0, min(float(max(0, w - MOUSE_W)), new_x)))
        self.pause_timer = 0.0
        self.twitch_timer = 0.0
        self.flee_timer = 1.4
        self.fleeing = True
        self.speed = MOUSE_FLEE_SPEED

    def calmed(self) -> None:
        self.fleeing = False
        self.flee_timer = 0.0
        self.speed = self.normal_speed

    def update(self, dt: float) -> None:
        ch = self.ch
        rng = ch.rng
        self.phase += dt * 10.0
        if self.twitch_timer > 0:
            self.twitch_timer = max(0.0, self.twitch_timer - dt)

        if self.fleeing:
            self.flee_timer -= dt
            self.x += self.facing * MOUSE_FLEE_SPEED * dt
            if self.flee_timer <= 0:
                self.calmed()
                self.turn_timer = rng.uniform(0.9, 2.2)
        else:
            if self.pause_timer > 0:
                self.pause_timer -= dt
                if self.pause_timer <= 0:
                    self.twitch_timer = rng.uniform(0.35, 0.65)
            else:
                self.x += self.facing * self.speed * dt
                self.turn_timer -= dt
                if self.turn_timer <= 0:
                    self.turn_timer = rng.uniform(0.9, 2.4)
                    roll = rng.random()
                    if roll < 0.32:
                        self.facing = -self.facing
                    elif roll < 0.58:
                        self.pause_timer = rng.uniform(0.25, 0.6)

        # Mice leave at one side and hurry back in at the other.
        if self.x > ch.w + 2:
            self.x = -float(MOUSE_W)
        elif self.x + MOUSE_W < -2:
            self.x = float(ch.w + 1)


class Cat:
    def __init__(self, ch: "CatCityChannel") -> None:
        rng = ch.rng
        self.ch = ch
        self.cx = float(rng.uniform(4, max(4, ch.w - 4)))
        self.facing = rng.choice((-1, 1))
        self.style = rng.choice((YELLOW, WHITE, ORANGE, CYAN, PINK, BLUE))
        self.state = "walk"
        self.timer = rng.uniform(1.5, 4.0)
        self.duration = self.timer
        self.state_elapsed = 0.0
        self.speed = rng.uniform(2.8, 5.0)
        self.target: Optional[CityMouse] = None
        self.jump_height = 4.0
        self.bubble = ""
        self.bubble_timer = 0.0
        self.bubble_style = YELLOW

    def set_state(self, state: str, timer: float) -> None:
        self.state = state
        self.timer = timer
        self.duration = timer
        self.state_elapsed = 0.0


class CatCityChannel(BaseChannel):
    id = "city"
    number = NUMBER
    name = NAME
    tagline = TAGLINE

    def _init_scene(self) -> None:
        self.cats: List[Cat] = []
        self.mice: List[CityMouse] = []
        self.buildings: List[Dict[str, Any]] = []
        self.stars: List[Dict[str, Any]] = []
        self.lamps: List[int] = []
        self.sparkles: List[Dict[str, Any]] = []
        self.encounter: Optional[Dict[str, Any]] = None
        self.last_encounter: Optional[Dict[str, str]] = None
        self.encounter_timer = self.rng.uniform(9.0, 16.0)
        self._rebuild_layout()
        for _ in range(max(2, min(4, self.w // 32 + 1))):
            self.mice.append(CityMouse(self))
        for _ in range(max(3, min(4, self.w // 28 + 2))):
            self.cats.append(Cat(self))
        if self.cats and self.mice:
            # Start with action: one cat is already chasing a mouse.
            self._enter_chase(self.cats[0])

    # -- layout --------------------------------------------------------------

    def _rebuild_layout(self) -> None:
        w, h = self.w, self.h
        if h >= 16:
            self.street_y = h - 9
            self.cat_bottom = h - 4
        else:
            self.street_y = max(3, h - 6)
            self.cat_bottom = max(3, h - 3)
        self.street_y = max(1, min(self.street_y, max(1, h - 2)))
        self.cat_bottom = max(self.street_y + 3, min(h - 2, self.cat_bottom))
        self.cat_bottom = max(4, min(h - 2, self.cat_bottom))
        self.walk_top = self.cat_bottom - 4
        self.mouse_top = self.cat_bottom - 2
        self._rebuild_buildings()
        rng = self.rng

        # Stars high above the skyline.
        self.stars = []
        star_count = min(30, max(6, w // 7))
        for _ in range(star_count):
            self.stars.append(
                {
                    "x": rng.randrange(0, max(1, w)),
                    "y": rng.randrange(0, max(1, min(self.street_y - 4, max(2, self.street_y // 2)))),
                    "phase": rng.uniform(0.0, 6.28),
                    "style": rng.choice((DIM, SKY, BLUE, WHITE)),
                }
            )

        # Street lamps in front of the buildings.
        self.lamps = []
        if w >= 28:
            lamp_count = max(2, min(4, w // 36 + 1))
            for i in range(lamp_count):
                lx = int((i + 0.5) * w / lamp_count + rng.randint(-3, 3))
                lx = max(2, min(w - 3, lx))
                if all(abs(lx - other) > 8 for other in self.lamps):
                    self.lamps.append(lx)

    def _rebuild_buildings(self) -> None:
        w = self.w
        rng = self.rng
        self.buildings = []
        if w < 10 or self.street_y < 5:
            return
        max_h = max(3, min(11, self.street_y - 2))
        x = rng.randint(0, 2) if w > 44 else 0
        index = 0
        while x < w - 3:
            remaining = w - x
            bw = rng.randint(7, 12)
            if remaining < 16:
                bw = remaining
            bw = max(4, min(bw, remaining))
            bh = rng.randint(max(3, max_h - 3), max_h)
            top = max(1, self.street_y - bh)
            bh = self.street_y - top
            if bh < 2:
                break
            cinema = index % 4 == 2 and w >= 46
            style = PINK if cinema else rng.choice((BLUE, BLUE, SKY, CYAN, DIM))
            windows: List[Dict[str, Any]] = []
            for wy in range(top + 1, self.street_y - 1, 2):
                for wx in range(x + 2, x + bw - 1, 3):
                    if rng.random() < 0.62:
                        windows.append(
                            {
                                "dx": wx - x, "dy": wy - top,
                                "style": rng.choice((YELLOW, YELLOW, WHITE, SKY, BLUE, ORANGE)),
                                "phase": rng.uniform(0.0, 6.28),
                                "on": rng.random() < 0.82,
                            }
                        )
            self.buildings.append(
                {
                    "x": x, "w": bw, "h": bh, "top": top, "style": style,
                    "windows": windows, "cinema": cinema,
                    "antenna": (not cinema) and top >= 3 and rng.random() < 0.35,
                    "phase": rng.uniform(0.0, 6.28),
                }
            )
            x += bw + rng.randint(0, 2)
            index += 1
        if not self.buildings and w >= 6:
            # Tiny fallback skyline.
            self.buildings.append(
                {"x": 0, "w": w, "h": max(2, self.street_y - 1), "top": 1, "style": BLUE,
                 "windows": [], "cinema": False, "antenna": False, "phase": 0.0}
            )

    def _resize_scene(self) -> None:
        w, h = self.w, self.h
        self._rebuild_layout()
        for mouse in self.mice:
            mouse.x = float(max(-MOUSE_W, min(float(w + 1), mouse.x)))
        for cat in self.cats:
            cat.cx = max(2.0, min(float(max(2, w - 3)), cat.cx))
            if cat.state == "encounter":
                cat.set_state("walk", self.rng.uniform(1.0, 2.5))
                cat.target = None
        self.encounter = None
        self.encounter_timer = self.rng.uniform(4.0, 8.0)
        self.sparkles = [s for s in self.sparkles if 0 <= s["x"] < w and 0 <= s["y"] < h]

    # -- state changes -------------------------------------------------------

    def _nearest_mouse(self, cat: Cat) -> Optional[CityMouse]:
        if not self.mice:
            return None
        return min(self.mice, key=lambda m: abs(m.cx - cat.cx))

    def _enter_walk(self, cat: Cat, allow_turn: bool = True) -> None:
        rng = self.rng
        cat.set_state("walk", rng.uniform(2.0, 5.0))
        cat.speed = rng.uniform(2.8, 5.0)
        cat.target = None
        if allow_turn and rng.random() < 0.4:
            cat.facing = -cat.facing

    def _enter_chase(self, cat: Cat, target: Optional[CityMouse] = None) -> bool:
        mouse = target or self._nearest_mouse(cat)
        if mouse is None:
            self._enter_walk(cat, allow_turn=False)
            return False
        cat.set_state("chase", self.rng.uniform(5.0, 8.0))
        cat.target = mouse
        cat.facing = 1 if mouse.cx >= cat.cx else -1
        mouse.start_flee(cat.cx)
        cat.style = cat.style
        cat.bubble = "!"
        cat.bubble_timer = 0.9
        cat.bubble_style = YELLOW
        return True

    def _enter_sleep(self, cat: Cat) -> None:
        cat.set_state("sleep", self.rng.uniform(4.5, 9.0))
        cat.target = None

    def _enter_stretch(self, cat: Cat) -> None:
        cat.set_state("stretch", self.rng.uniform(1.6, 2.2))
        cat.target = None

    def _enter_jump(self, cat: Cat) -> None:
        cat.set_state("jump", self.rng.uniform(0.85, 1.05))
        cat.target = None
        cat.jump_height = self.rng.uniform(3.0, max(3.5, min(6.0, self.street_y * 0.6)))

    def _enter_play(self, cat: Cat, timer: Optional[float] = None) -> None:
        cat.set_state("play", timer if timer is not None else self.rng.uniform(2.6, 4.2))
        cat.target = None

    def _choose_next_state(self, cat: Cat) -> None:
        roll = self.rng.random()
        if roll < 0.32:
            self._enter_walk(cat)
        elif roll < 0.52:
            if not self._enter_chase(cat):
                self._enter_walk(cat)
        elif roll < 0.64:
            self._enter_sleep(cat)
        elif roll < 0.76:
            self._enter_stretch(cat)
        elif roll < 0.88:
            self._enter_jump(cat)
        else:
            self._enter_play(cat)

    def add_sparkle(self, x: float, y: float, style: int = YELLOW) -> None:
        if len(self.sparkles) >= 30:
            self.sparkles.pop(0)
        self.sparkles.append(
            {
                "x": int(round(x)), "y": int(round(y)), "life": 0.6, "max": 0.6,
                "glyph": self.rng.choice(("✦", "✧", "★", "·")), "style": style,
            }
        )

    def add_mice(self, count: int = 5) -> None:
        for _ in range(max(0, int(count))):
            if len(self.mice) >= MAX_MICE:
                old = self.mice.pop(0)
                if any(cat.target is old for cat in self.cats):
                    for cat in self.cats:
                        if cat.target is old:
                            cat.target = None
            mouse = CityMouse(self)
            self.mice.append(mouse)
            self.add_sparkle(mouse.cx, self.mouse_top + 1, WHITE)

    def trigger_encounter(self) -> bool:
        """Start a short, humorous face-off between two cats."""
        if self.encounter is not None or len(self.cats) < 2:
            return False
        pair = self.rng.sample(self.cats, 2)
        a, b = pair[0], pair[1]
        caption, symbol = self.rng.choice(ENCOUNTER_JOKES)
        for cat in pair:
            cat.set_state("encounter", 3.0)
            cat.target = None
            cat.bubble = ""
            cat.bubble_timer = 0.0
        a.facing = 1 if b.cx >= a.cx else -1
        b.facing = -a.facing
        self.encounter = {
            "cats": [a, b], "caption": caption, "symbol": symbol, "timer": 3.0, "max": 3.0,
            "style": self.rng.choice((YELLOW, WHITE, CYAN)),
        }
        self.last_encounter = {"caption": caption, "symbol": symbol}
        return True

    # -- update --------------------------------------------------------------

    def _update_cat(self, cat: Cat, dt: float) -> None:
        rng = self.rng
        cat.state_elapsed += dt
        if cat.bubble_timer > 0:
            cat.bubble_timer = max(0.0, cat.bubble_timer - dt)
        if cat.state == "encounter":
            return

        cat.timer -= dt
        if cat.state == "walk":
            if cat.timer <= 0:
                self._choose_next_state(cat)
                return
            cat.cx += cat.facing * cat.speed * dt
            left, right = 3.0, float(max(3, self.w - 4))
            if cat.cx <= left:
                cat.cx = left
                cat.facing = 1
            elif cat.cx >= right:
                cat.cx = right
                cat.facing = -1
            return

        if cat.state == "chase":
            mouse = cat.target
            if mouse is None or cat.timer <= 0:
                if mouse is not None:
                    mouse.calmed()
                self._enter_walk(cat)
                return
            dx = mouse.cx - cat.cx
            dist = abs(dx)
            if dist < 5.0:
                # A pounce! The mouse pops up somewhere else, and the cat plays.
                old_x = mouse.x
                mouse.evade(cat.cx)
                self.add_sparkle(old_x + MOUSE_W / 2, self.mouse_top + 1, YELLOW)
                self.add_sparkle(mouse.x + MOUSE_W / 2, self.mouse_top + 1, WHITE)
                cat.bubble = "✦"
                cat.bubble_timer = 1.0
                cat.bubble_style = YELLOW
                self._enter_play(cat, rng.uniform(1.8, 2.8))
                return
            cat.facing = 1 if dx > 0 else -1
            cat.cx += cat.facing * CAT_CHASE_SPEED * dt
            left, right = 3.0, float(max(3, self.w - 4))
            cat.cx = max(left, min(right, cat.cx))
            return

        if cat.state == "play":
            if cat.timer <= 0:
                self._enter_walk(cat)
            return

        if cat.state == "sleep":
            if cat.timer <= 0:
                self._enter_walk(cat)
            return

        if cat.state == "stretch":
            if cat.timer <= 0:
                self._enter_walk(cat)
            return

        if cat.state == "jump":
            if cat.timer <= 0:
                self._enter_walk(cat, allow_turn=False)
            return

        self._enter_walk(cat)

    def _update_scene(self, dt: float) -> None:
        for mouse in self.mice:
            mouse.update(dt)
        for cat in self.cats:
            self._update_cat(cat, dt)

        if self.encounter is not None:
            self.encounter["timer"] -= dt
            if self.encounter["timer"] <= 0:
                for cat in self.encounter["cats"]:
                    if cat.state == "encounter":
                        self._enter_walk(cat)
                self.encounter = None
                self.encounter_timer = self.rng.uniform(12.0, 24.0)
        else:
            self.encounter_timer -= dt
            if self.encounter_timer <= 0:
                if not self.trigger_encounter():
                    self.encounter_timer = self.rng.uniform(1.5, 3.0)

        if self.sparkles:
            for sparkle in self.sparkles:
                sparkle["life"] -= dt
            self.sparkles = [s for s in self.sparkles if s["life"] > 0]

    # -- drawing -------------------------------------------------------------

    def _cat_bottom(self, cat: Cat) -> int:
        if cat.state == "jump" and cat.duration > 0:
            p = max(0.0, min(1.0, cat.state_elapsed / cat.duration))
            return self.cat_bottom - int(round(cat.jump_height * 4.0 * p * (1.0 - p)))
        return self.cat_bottom

    def _draw_building(self, frame: Frame, b: Dict[str, Any]) -> None:
        x, bw, top = b["x"], b["w"], b["top"]
        style = b["style"]
        if b["antenna"] and top - 2 >= 0:
            ax = x + bw // 2
            frame.put(ax, top - 1, "│", SKY)
            blink = "●" if math.sin(self.time * 2.2 + b["phase"]) > -0.2 else "○"
            frame.put(ax, top - 2, blink, RED if not b["cinema"] else YELLOW)
        frame.box(x, top, bw, self.street_y - top, style, double=False)
        if b["cinema"]:
            # Marquee bulbs along the roofline of the cinema.
            for i, bx in enumerate(range(x + 1, x + bw - 1, 2)):
                lit = math.sin(self.time * 1.8 + i * 0.9 + b["phase"]) > -0.35
                frame.put(bx, top, "●" if lit else "○", YELLOW if i % 2 == 0 else WHITE)
        for win in b["windows"]:
            wx, wy = x + win["dx"], top + win["dy"]
            if not (top < wy < self.street_y - 1 and x < wx < x + bw - 1):
                continue
            if win["on"] and math.sin(self.time * 0.9 + win["phase"]) > -0.82:
                frame.put(wx, wy, "█", win["style"])
            else:
                frame.put(wx, wy, "░", DIM)
                frame.put(wx, wy, "·", DIM)

    def _draw_street(self, frame: Frame) -> None:
        w, h = frame.w, frame.h
        sy = self.street_y
        if 0 <= sy < h:
            frame.hline(sy, 0, w - 1, "─", SKY)
            for x in range(2, w, 9):
                frame.put(x, sy, "┬", SKY)
        # Road surface below the sidewalk.
        road_top = self.cat_bottom + 1
        for y in range(max(0, road_top), h):
            for x in range((y * 2) % 5, w, 5):
                frame.put(x, y, "·", DIM)
        lane_y = min(h - 2, self.cat_bottom + 2)
        if lane_y >= 0 and lane_y < h:
            for x in range(1, w, 10):
                frame.hline(lane_y, x, min(w - 1, x + 4), "─", ORANGE)
        if 0 <= self.cat_bottom < h:
            frame.hline(self.cat_bottom, 0, w - 1, "▁", DIM)

    def _draw_lamp(self, frame: Frame, lx: int) -> None:
        top = max(0, self.street_y - 6)
        if top < 0:
            return
        for y in range(top + 1, self.street_y + 1):
            frame.put(lx, y, "│", SKY)
        frame.put(lx, top, "●", YELLOW)
        frame.put(lx - 1, top, "(", SKY)
        frame.put(lx + 1, top, ")", SKY)
        for dx, dy in ((-2, 1), (2, 1), (-1, -1), (1, -1)):
            if math.sin(self.time * 2.0 + lx) > -0.3:
                frame.put(lx + dx, top + dy, "·", YELLOW if dy > 0 else WHITE)

    def _draw_speech_bubble(self, frame: Frame, cx: int, top_limit: int, caption: str, symbol: str, style: int) -> None:
        w, h = frame.w, frame.h
        # Cat mode and hidden-UI mode show only a symbol: no readable text.
        if not caption or not self.ui_visible or w < 16:
            bw, bh = 5, 3
            bx = max(0, min(w - bw, cx - 2)) if w >= bw else 0
            by = max(0, top_limit - bh)
            if w < bw or h < 4:
                frame.put(max(0, min(w - 1, cx)), max(0, min(h - 1, top_limit - 1)), symbol, style)
                return
            frame.box(bx, by, bw, bh, SKY, double=False)
            frame.put(bx + 2, by + 1, symbol, style)
            return
        max_text = max(6, min(22, w - 8))
        lines = textwrap.wrap(caption, width=max_text)[:2] or [caption]
        inner = max(len(line) for line in lines)
        bw = min(w - 2, inner + 4)
        bh = len(lines) + 2
        bx = max(1, min(w - bw - 1, cx - bw // 2))
        by = max(0, top_limit - bh)
        frame.box(bx, by, bw, bh, YELLOW, double=False)
        for i, line in enumerate(lines):
            frame.text(bx + 2, by + 1 + i, line[: max(0, bw - 4)], WHITE)
        if by + bh < h:
            frame.put(bx + bw // 2, by + bh, "\\", YELLOW)

    def _draw_scene(self, frame: Frame) -> None:
        w, h = frame.w, frame.h
        for star in self.stars:
            if math.sin(self.time * 1.7 + star["phase"]) > -0.55:
                frame.put(star["x"], star["y"], "·" if star["style"] != BLUE else "✦", star["style"])
        if w >= 54 and h >= 20:
            mx = w - 9
            frame.text(mx, 2, " _   ", SKY)
            frame.text(mx, 3, "( )  ", SKY)
            frame.text(mx, 4, " `   ", SKY)

        for b in self.buildings:
            self._draw_building(frame, b)
        self._draw_street(frame)
        for lx in self.lamps:
            self._draw_lamp(frame, lx)

        # Mice scurry along the sidewalk.
        for mouse in self.mice:
            draw_mouse(
                frame, int(round(mouse.x)), self.mouse_top, mouse.facing,
                mouse.style, mouse.phase, twitch=mouse.twitch_timer > 0 and not mouse.fleeing,
            )

        # Cats: walking, chasing, sleeping, stretching, jumping, playing.
        for cat in self.cats:
            bottom = self._cat_bottom(cat)
            if cat.state == "walk":
                sprite_state = "walk"
                tick = int(cat.state_elapsed * 7.0) % 2
            elif cat.state == "chase":
                sprite_state = "walk"
                tick = int(cat.state_elapsed * 13.0) % 2
            else:
                sprite_state = cat.state if cat.state != "encounter" else "sit"
                tick = 0
            draw_cat(frame, cat.cx, bottom, cat.facing, cat.style, sprite_state, tick)

            top = bottom - 4
            # Yarn ball while playing.
            if cat.state == "play":
                style = PINK if cat.style != PINK else CYAN
                bx = int(round(cat.cx + cat.facing * 9 + math.sin(cat.state_elapsed * 5.0) * 3))
                by = max(0, min(self.cat_bottom - 1, self.cat_bottom - 1))
                frame.put(bx - 1, by, "(", style)
                frame.put(bx, by, "●", YELLOW)
                frame.put(bx + 1, by, ")", style)
                if int(cat.state_elapsed * 5.0) % 2 == 0:
                    frame.put(bx, by - 1, "·", YELLOW)
            # Sleepy Zzz.
            if cat.state == "sleep":
                sleep_top = self.cat_bottom - 3
                for i in range(3):
                    progress = (self.time * 0.42 + i / 3.0 + cat.cx * 0.013) % 1.0
                    zy = sleep_top - 1 - int(progress * 4)
                    zx = int(round(cat.cx)) + 5 + int(progress * 4)
                    frame.put(zx, zy, "Z" if i == 2 else "z", WHITE if i == 2 else SKY)
            # Short punctuation bubble for a chase or a successful pounce.
            if cat.bubble and cat.bubble_timer > 0 and cat.state not in ("encounter",):
                frame.put(int(round(cat.cx)) + 5, max(0, top - 1), cat.bubble, cat.bubble_style)
                frame.put(int(round(cat.cx)) + 6, max(0, top - 1), "·", cat.bubble_style)

        for sparkle in self.sparkles:
            progress = 1.0 - sparkle["life"] / sparkle["max"]
            frame.put(sparkle["x"], sparkle["y"], sparkle["glyph"] if progress < 0.65 else "·", sparkle["style"])

        if self.encounter is not None:
            a, b = self.encounter["cats"]
            top_limit = self.walk_top - 1
            self._draw_speech_bubble(
                frame, int(round(a.cx)), top_limit, self.encounter["caption"],
                self.encounter["symbol"], self.encounter["style"],
            )
            # The second cat answers with the symbol (or a second small bubble).
            self._draw_speech_bubble(
                frame, int(round(b.cx)), top_limit, "", self.encounter["symbol"], self.encounter["style"]
            )


def create(
    width: int,
    height: int,
    ascii_only: bool = False,
    rng: Optional[random.Random] = None,
    ui_visible: bool = True,
) -> CatCityChannel:
    return CatCityChannel(width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible)

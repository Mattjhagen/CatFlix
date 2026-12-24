"""Channel 1: Mouse Hunt."""

from __future__ import annotations

import math
import random
from typing import Any, Dict, List, Optional, Tuple

from engine import BaseChannel, Frame, BLUE, BROWN, CYAN, DEFAULT, DIM, GREEN, MAGENTA, ORANGE, RED, SKY, WHITE, YELLOW
from sprites import draw_mouse

NAME = "Mouse Hunt"
NUMBER = 1
TAGLINE = "Scurrying mice, cheese, twitching whiskers, and very good hiding spots."

PORTRAIT_ART = (
    r" /\_/\ ",
    r"( o.o )",
    r" > ^ < ",
)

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
        count = min(9, max(4, self.w // 20 + 2))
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

        # ---- Cozy room shell: wainscoting, wallpaper, window, and picture --
        self.wainscot_y = max(self.top_y + 4, self.floor_y - max(3, min(7, h // 5))) if h >= 16 else None
        self.window: Optional[Dict[str, int]] = None
        self.window_stars: List[Tuple[int, int, float]] = []
        if w >= 64 and h >= 20 and self.wainscot_y is not None:
            win_w = min(22, max(14, int(w * 0.17)))
            win_h = min(8, max(5, int(h * 0.19)))
            win_x = max(3, int(w * 0.06))
            win_y = max(self.top_y + 2, 3)
            if win_x + win_w < int(w * 0.30) and win_y + win_h < self.wainscot_y - 1:
                self.window = {"x": win_x, "y": win_y, "w": win_w, "h": win_h}
                for i in range(4):
                    self.window_stars.append((rng.randint(1, win_w - 2), rng.randint(1, win_h - 2), rng.uniform(0.0, 6.28)))

        self.picture: Optional[Dict[str, int]] = None
        if w >= 84 and h >= 24 and self.wainscot_y is not None:
            pic_w, pic_h = 11, 5
            pic_x = min(w - pic_w - 3, int(w * 0.68))
            pic_y = max(self.top_y + 2, 4)
            if pic_y + pic_h < self.wainscot_y - 1:
                self.picture = {"x": pic_x, "y": pic_y, "w": pic_w, "h": pic_h}

        # A little wall shelf with books and a jar fills the middle of the room.
        self.shelf: Optional[Dict[str, int]] = None
        if w >= 90 and h >= 24 and self.wainscot_y is not None:
            sh_w = 16
            sh_x = int(w * 0.40)
            sh_y = max(self.top_y + 4, 5)
            win_right = self.window["x"] + self.window["w"] if self.window else 0
            pic_left = self.picture["x"] if self.picture else w
            if sh_x > win_right + 2 and sh_x + sh_w < pic_left - 1 and sh_y < self.wainscot_y - 4:
                self.shelf = {"x": sh_x, "y": sh_y, "w": sh_w}

        # A potted plant and a ball of yarn add floor-level life.
        self.plant: Optional[Dict[str, int]] = None
        if w >= 44 and h >= 16:
            self.plant = {"x": max(3, min(w - 6, w - 9)), "base": self.floor_y}
        self.yarn: Optional[Tuple[int, int]] = None
        if w >= 44 and h >= 16:
            self.yarn = (max(4, min(w - 8, int(w * 0.32))), self.floor_y)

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

    def _draw_window(self, frame: Frame) -> None:
        win = self.window
        if not win:
            return
        x, y, w, h = win["x"], win["y"], win["w"], win["h"]
        frame.fill(x, y, w, h, " ", DEFAULT)
        frame.box(x, y, w, h, SKY, double=False)
        frame.hline(y, x + 1, x + w - 2, "═", BROWN)
        frame.hline(y + h - 1, x + 1, x + w - 2, "═", BROWN)
        midx, midy = x + w // 2, y + h // 2
        frame.vline(midx, y + 1, y + h - 2, "│", BROWN)
        frame.hline(midy, x + 1, x + w - 2, "─", BROWN)
        frame.put(midx, midy, "┼", BROWN)
        # Crescent moon and twinkling stars beyond the glass.
        mx, my = x + w - 5, y + 1
        if mx > midx and my + 1 < y + h - 1:
            frame.put(mx, my, "(", YELLOW)
            frame.put(mx + 1, my + 1, ")", YELLOW)
            frame.put(mx, my + 1, "·", SKY)
        for sx, sy, phase in self.window_stars:
            gx, gy = x + sx, y + sy
            if gx in (midx,) or gy in (midy, y, y + h - 1):
                continue
            if math.sin(self.time * 1.4 + phase) > -0.55:
                frame.put(gx, gy, "✦" if int(phase * 3) % 2 else "·", WHITE if int(phase * 4) % 2 else SKY)
        # Sill.
        if y + h < frame.h - 1:
            frame.hline(y + h, x, x + w - 1, "▄", BROWN)

    def _draw_picture(self, frame: Frame) -> None:
        pic = self.picture
        if not pic:
            return
        x, y, pw, ph = pic["x"], pic["y"], pic["w"], pic["h"]
        frame.fill(x + 1, y + 1, pw - 2, ph - 2, " ", DEFAULT)
        frame.box(x, y, pw, ph, YELLOW, double=False)
        frame.put(x + 1, y + 1, "╔", ORANGE)
        frame.put(x + pw - 2, y + 1, "╗", ORANGE)
        frame.put(x + 1, y + ph - 2, "╚", ORANGE)
        frame.put(x + pw - 2, y + ph - 2, "╝", ORANGE)
        px = x + (pw - 8) // 2
        for row, line in enumerate(PORTRAIT_ART):
            frame.text(px, y + 1 + row, line, WHITE if row != 1 else YELLOW)
        # Tiny name plaque under the portrait.
        if y + ph < frame.h:
            frame.text(x + 3, y + ph, "· meow ·", SKY)

    def _draw_room(self, frame: Frame) -> None:
        w, h = frame.w, frame.h
        floor_y = self.floor_y
        top = self.top_y
        wains = self.wainscot_y
        # Wallpaper: small diamond dots on the upper wall.
        upper_bottom = wains if wains is not None else floor_y - 1
        for y in range(top + 1, max(top + 1, upper_bottom)):
            row = y - top
            if row % 3 == 1:
                for x in range((row * 2) % 6, w, 6):
                    frame.put(x, y, "·", DIM if (x + y) % 4 else BROWN)
            elif row % 3 == 2:
                for x in range((row * 3 + 2) % 12, w, 12):
                    frame.put(x, y, "'", DIM)
        # Wainscoting: warm wooden panels with a top rail.
        if wains is not None:
            if wains >= 0:
                for x in range(w):
                    frame.put(x, wains, "═" if x % 12 else "╦", BROWN)
            for y in range(max(top + 1, wains + 1), floor_y):
                for x in range(4, max(5, w - 2), 12):
                    frame.put(x, y, "│", BROWN if y % 2 else DIM)
                for xx in range(1, w):
                    if (xx + y) % 17 == 0:
                        frame.put(xx, y, "·", BROWN)
        # Skirting board just above the floor line.
        if floor_y - 1 > top:
            for x in range(w):
                if x % 10 == 0:
                    frame.put(x, floor_y - 1, "╴", BROWN)
                elif x % 10 == 1:
                    frame.put(x, floor_y - 1, "╶", BROWN)
        # Floor line and wooden boards below it.
        if 0 <= floor_y < h:
            frame.hline(floor_y, 0, w - 1, "─", BROWN)
            for x in range(0, w, 6):
                frame.put(x, floor_y, "┬", ORANGE)
        for y in range(floor_y + 1, h - 1):
            row = y - floor_y
            off = (row * 5) % 13
            for x in range(off, w, 13):
                frame.put(x, y, "│", DIM)
            for x in range(1 + (row % 2), w, 5):
                if (x + y) % 3 == 0:
                    frame.put(x, y, "─", BROWN)
        # A warm woven rug in the middle of the floor.
        if h - 2 > floor_y and w >= 60:
            rx0, rx1 = int(w * 0.28), int(w * 0.72)
            for x in range(rx0, rx1 + 1):
                if x in (rx0, rx1):
                    frame.put(x, floor_y + 1, "╚" if x == rx0 else "╝", YELLOW)
                else:
                    frame.put(x, floor_y + 1, "═" if (x - rx0) % 3 else "─", RED if (x - rx0) % 6 < 3 else ORANGE)
                if floor_y + 2 < h - 1:
                    frame.put(x, floor_y + 2, "~" if (x - rx0) % 4 == 0 else "·", MAGENTA if (x - rx0) % 8 < 4 else DIM)

    def _draw_props(self, frame: Frame) -> None:
        # Wall shelf: plank, brackets, books, and a little jar.
        if self.shelf:
            sx, sy, sw = self.shelf["x"], self.shelf["y"], self.shelf["w"]
            frame.hline(sy, sx, sx + sw - 1, "═", BROWN)
            frame.put(sx + 1, sy + 1, "\\", ORANGE)
            frame.put(sx + 2, sy + 1, "_", ORANGE)
            frame.put(sx + sw - 3, sy + 1, "_", ORANGE)
            frame.put(sx + sw - 2, sy + 1, "/", ORANGE)
            # Books standing on the shelf.
            for k, (col, height) in enumerate(((RED, 3), (GREEN, 2), (CYAN, 3), (YELLOW, 2))):
                bx = sx + 3 + k * 2
                for j in range(height):
                    frame.put(bx, sy - 1 - j, "█" if j % 2 == 0 else "▓", col)
                    frame.put(bx + 1, sy - 1 - j, "▌" if j % 2 else "│", BROWN)
            # A tiny jar with a star label and a cheese snack.
            frame.text(sx + 11, sy - 1, "[o]", SKY)
            frame.put(sx + 12, sy - 2, "^", YELLOW)
            frame.put(sx + 13, sy - 1, "*", ORANGE)
            frame.put(sx + 13, sy - 2, "·", YELLOW)

        # Potted plant beside the wall.
        if self.plant:
            px, base = self.plant["x"], self.plant["base"]
            if base - 1 >= 0:
                frame.text(px - 1, base - 1, "\\_/", BROWN)
                frame.text(px - 1, base - 2, "|_|", ORANGE)
                frame.put(px, base - 2, "o", ORANGE)
            for k, (dx, dy, glyph) in enumerate(((-2, 3, "/"), (2, 3, "\\"), (-1, 4, "("), (1, 4, ")"), (0, 5, "|"), (-2, 5, "~"), (2, 5, "~"))):
                yy = base - 2 - dy
                if yy > self.top_y:
                    frame.put(px + dx, yy, glyph, GREEN if k % 2 else DIM)
            if base - 8 > self.top_y:
                frame.put(px, base - 8, "*", RED if int(self.time * 0.7) % 2 else YELLOW)
                frame.put(px - 1, base - 8, "o", YELLOW)
                frame.put(px + 1, base - 8, "o", YELLOW)
        # A ball of yarn with a trailing thread.
        if self.yarn:
            yx, yb = self.yarn
            yy = yb - 1
            if yy > self.top_y:
                frame.text(yx, yy, "(@)", MAGENTA)
                frame.put(yx + 1, yy, "o", YELLOW)
                for k in range(1, 7):
                    frame.put(yx - k, yy + (k % 2), "~" if k % 2 else "-", MAGENTA)
                frame.put(yx - 7, yy + 1, "·", MAGENTA)

    def _draw_scene(self, frame: Frame) -> None:
        w, h = frame.w, frame.h
        floor_y = self.floor_y

        self._draw_room(frame)

        # Night-sky twinkles (outside the window as well as overhead).
        for sx, sy, phase, style in self.stars:
            if math.sin(self.time * 1.8 + phase) > -0.55:
                frame.put(sx, sy, "·" if style != BLUE else "✦", style)

        self._draw_window(frame)
        self._draw_picture(frame)
        self._draw_props(frame)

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

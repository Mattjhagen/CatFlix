"""Channel 6: Cozy Fireplace.

A year-round cozy cabin: a detailed stone-and-brick fireplace with a wooden
mantel, dancing orange/red/yellow flames, glowing embers, occasional rising
sparks, stacked firewood, a patterned rug, a sleeping cat with subtle
breathing and ear/tail movement, and a curtained window showing peaceful
seasonal scenery (winter, spring, summer, autumn, or the optional original
Christmas theme).  Everything is paced gently so real cats can watch without
a screen full of fast flashing.

Manual theme selection is always available regardless of date via the
``CATFLIX_FIREPLACE_THEME`` environment variable or the ``T`` key.
"""

from __future__ import annotations

import math
import os
import random
from typing import Any, Dict, List, Optional, Sequence, Tuple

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
from sprites import CAT_SLEEP, draw_art, draw_mouse, mirror_lines

NAME = "Cozy Fireplace"
NUMBER = 6
TAGLINE = "A year-round cabin hearth: stone fireplace, warm flames, seasonal window, and one very cozy cat."

THEMES = ("winter", "spring", "summer", "autumn", "christmas")
DEFAULT_THEME = "winter"
THEME_LABELS = {
    "winter": "WINTER SNOW",
    "spring": "SPRING RAIN",
    "summer": "SUMMER EVENING",
    "autumn": "AUTUMN LEAVES",
    "christmas": "CHRISTMAS",
}


def env_theme() -> str:
    value = os.environ.get("CATFLIX_FIREPLACE_THEME", "").strip().lower()
    return value if value in THEMES else DEFAULT_THEME

MOUSE_W = 11
MAX_MICE = 12
ORNAMENT_PERIOD = 4.5
ORNAMENT_GLYPHS = ("●", "o", "✦", "•", "*")
ORNAMENT_PALETTE = (YELLOW, RED, BLUE, WHITE, CYAN, MAGENTA, PINK, ORANGE)
SNOW_GLYPHS = ("*", "*", "·", "·", "+", "o", "❄", "❅")
STOCKING_BODIES = (RED, GREEN, BLUE, MAGENTA)

# Santa and two reindeer, flying left-to-right.  Rows are padded so mirroring
# works for right-to-left flights too.
_SLEIGH_ROWS = (
    "   __    /\\ /\\",
    " _/  \\__ o  o",
    "|__  __|_/ \\_/\\_",
    "   \\/   \\_/  \\_/",
)
SLEIGH_W = max(len(row) for row in _SLEIGH_ROWS)
SLEIGH_ART: Tuple[str, ...] = tuple(row.ljust(SLEIGH_W) for row in _SLEIGH_ROWS)
WREATH_ART = (
    " .-~-. ",
    "/  *  \\",
    "|  o  |",
    " \\ * / ",
    "  '-'  ",
)


class FloorMouse:
    """A mouse that crosses the living room floor and pauses for a twitch."""

    def __init__(self, ch: "FireplaceChannel", santa: bool = False) -> None:
        rng = ch.rng
        self.ch = ch
        self.facing = rng.choice((-1, 1))
        self.x = -float(MOUSE_W) - 2 if self.facing > 0 else float(ch.w + 2)
        self.style = WHITE if santa else rng.choice((YELLOW, WHITE, BLUE))
        self.speed = rng.uniform(5.0, 8.0) * (0.9 if santa else 1.0)
        self.phase = rng.uniform(0.0, 8.0)
        self.state = "run"
        self.timer = 0.0
        self.pause_in = rng.uniform(1.8, 5.0)
        self.santa = santa

    @property
    def alive(self) -> bool:
        if self.facing > 0:
            return self.x < self.ch.w + 4
        return self.x > -float(MOUSE_W) - 4

    @property
    def twitching(self) -> bool:
        return self.state in ("pause", "twitch")

    def update(self, dt: float) -> None:
        self.phase += dt * 7.0
        if self.state in ("pause", "twitch"):
            self.timer -= dt
            if self.timer <= 0:
                if self.state == "pause":
                    self.state = "twitch"
                    self.timer = 0.6
                else:
                    self.state = "run"
                    self.pause_in = self.ch.rng.uniform(2.5, 7.0)
            return
        self.x += self.facing * self.speed * dt
        self.pause_in -= dt
        if self.pause_in <= 0:
            self.state = "pause"
            self.timer = self.ch.rng.uniform(0.5, 1.0)


class FireplaceChannel(BaseChannel):
    id = "fireplace"
    number = NUMBER
    name = NAME
    tagline = TAGLINE

    # -- setup and layout ----------------------------------------------------

    def _init_scene(self) -> None:
        self.tiny = False
        self.top = 2
        self.floor_y = 1
        self.fireplace: Dict[str, Any] = {}
        self.window: Optional[Dict[str, int]] = None
        self.tree: Optional[Dict[str, int]] = None
        self.presents: List[Dict[str, int]] = []
        self.ornaments: List[Dict[str, Any]] = []
        self.cat: Optional[Dict[str, int]] = None
        self.snow: List[Dict[str, Any]] = []
        self.rain: List[Dict[str, Any]] = []
        self.leaves: List[Dict[str, Any]] = []
        self.fireflies: List[Dict[str, Any]] = []
        self.window_stars: List[Dict[str, Any]] = []
        self.woodpile: Optional[Dict[str, int]] = None
        self.theme_setting: str = env_theme()
        self.theme: str = self.theme_setting
        self.sparks: List[Dict[str, Any]] = []
        self.embers: List[Dict[str, Any]] = []
        self.zzz: List[Dict[str, Any]] = []
        self.mice: List[FloorMouse] = []
        self.sleigh: Optional[Dict[str, Any]] = None
        self.spark_timer = 0.35
        self.zzz_timer = 0.8
        self.mouse_timer = self.rng.uniform(4.0, 9.0)
        self.santa_timer = self.rng.uniform(45.0, 85.0)
        self.sleigh_timer = self.rng.uniform(35.0, 70.0)
        self.santa_seen = 0
        self.sleigh_seen = 0
        self._static_cache: Optional[Frame] = None
        self._static_key: Optional[Tuple[int, int, bool]] = None
        self._rebuild_layout()

    def _rebuild_layout(self) -> None:
        w, h = self.w, self.h
        rng = self.rng
        self._static_cache = None
        self._static_key = None
        self.top = 2 if h >= 10 else (1 if h >= 6 else 0)
        self.floor_y = max(0, min(h - 1, h - 2))
        self.tiny = not (w >= 48 and h >= 14 and self.floor_y - self.top >= 6)
        self.window = None
        self.tree = None
        self.presents = []
        self.ornaments = []
        self.cat = None
        self.snow = []
        self.rain = []
        self.leaves = []
        self.fireflies = []
        self.window_stars = []
        self.embers = []
        self.woodpile = None

        if self.tiny:
            self.fireplace = {
                "x": 0,
                "y": self.top,
                "w": w,
                "mantel_y": None,
                "open_x0": max(0, w // 4),
                "open_x1": max(0, w - 1 - w // 4),
                "open_y0": max(self.top, self.floor_y - 3),
                "open_y1": max(self.top, self.floor_y - 1),
            }
            return

        top, floor_y = self.top, self.floor_y
        fx = max(2, int(w * 0.04))
        fw = max(20, min(120, int(w * 0.40)))
        fw = min(fw, max(12, int(w * 0.48)))
        mantel_y = top + max(5, int((floor_y - top) * 0.34))
        mantel_y = min(max(top + 5, mantel_y), max(top + 5, floor_y - 5))
        opening_top = mantel_y + 5
        opening_bottom = floor_y - 1
        opening_x0 = fx + 6
        opening_x1 = fx + fw - 7
        if opening_x1 - opening_x0 < 4:
            opening_x0 = fx + 3
            opening_x1 = fx + fw - 4
        opening_x0 = max(fx + 1, opening_x0)
        opening_x1 = min(fx + fw - 2, opening_x1)
        self.fireplace = {
            "x": fx,
            "y": top,
            "w": fw,
            "mantel_y": mantel_y,
            "open_x0": opening_x0,
            "open_x1": opening_x1,
            "open_y0": opening_top,
            "open_y1": opening_bottom,
        }

        # Glowing coals along the log row.
        ex0, ex1 = opening_x0 + 2, opening_x1 - 2
        if ex1 >= ex0:
            for _ in range(min(8, max(3, (ex1 - ex0) // 3))):
                self.embers.append(
                    {
                        "x": rng.randint(ex0, ex1),
                        "phase": rng.uniform(0.0, 6.28),
                        "style": rng.choice((YELLOW, ORANGE, RED)),
                    }
                )

        # Snowy window in the upper right.
        if w >= 64 and h >= 18:
            win_w = min(72, max(16, int(w * 0.22)))
            win_x = w - win_w - 2
            win_y = 2
            win_h = max(5, min(18, int(h * 0.22))) if h >= 24 else 5
            if win_x > fx + fw + 4:
                self.window = {"x": win_x, "y": win_y, "w": win_w, "h": win_h}

        # Decorated tree below the window, with presents at its base.
        if self.window:
            tree_top = max(top + 3, self.window["y"] + self.window["h"] + 1)
        else:
            tree_top = max(top + 3, floor_y - max(6, min(12, int(h * 0.48))))
        foliage_bottom = floor_y - 4
        if foliage_bottom - tree_top < 3:
            tree_top = max(top + 1, foliage_bottom - 3)
        tree_area_left = fx + fw + 2
        tree_cx = tree_area_left + max(0, (w - tree_area_left) // 2)
        tree_cx = min(w - 4, max(tree_area_left + 3, tree_cx))
        half_max = max(3, min(28, int(w * 0.085)))
        height = max(1, foliage_bottom - tree_top + 1)
        self.tree = {
            "cx": tree_cx,
            "top": tree_top,
            "bottom": foliage_bottom,
            "height": height,
            "half": half_max,
        }

        # Ornaments sit inside the triangle.  Their colour changes slowly.
        if height >= 3 and half_max >= 3:
            count = max(5, min(64, half_max * 2))
            for _ in range(count):
                row = rng.randint(1, height - 1)
                frac = (row + 1) / max(1, height)
                half = max(1, int(round(frac * half_max)))
                inner = max(1, half - 1)
                self.ornaments.append(
                    {
                        "dx": rng.randint(-inner, inner),
                        "dy": row,
                        "glyph": rng.choice(ORNAMENT_GLYPHS),
                        "offset": rng.randrange(len(ORNAMENT_PALETTE)),
                        "cycle": ORNAMENT_PERIOD * rng.uniform(0.85, 1.25),
                    }
                )

        # Wrapped presents beneath the tree.
        if floor_y >= 6:
            start_x = max(0, tree_cx - half_max - 3)
            p_count = 4 if w >= 90 else 3
            cursor = start_x
            for i in range(p_count):
                bw = rng.choice((5, 6, 7)) if w >= 80 else 5
                bh = rng.choice((2, 3, 3, 4)) if floor_y >= 12 else 2
                if cursor + bw > w - 1:
                    break
                self.presents.append(
                    {
                        "x": cursor,
                        "y": floor_y - bh,
                        "w": bw,
                        "h": bh,
                        "style": rng.choice((RED, GREEN, BLUE, MAGENTA, CYAN, ORANGE)),
                        "ribbon": rng.choice((YELLOW, WHITE)),
                        "slot": i,
                    }
                )
                cursor += bw + rng.choice((0, 1))

        # The sleeping cat sits between the fireplace and the tree.
        cat_left = fx + fw + 1 + 5
        cat_right = tree_cx - half_max - 1 - 5
        if h >= 16 and cat_right >= cat_left:
            self.cat = {"cx": (cat_left + cat_right) // 2, "bottom": floor_y - 1}
        elif h >= 16 and fx + fw + 10 <= tree_cx - half_max:
            self.cat = {"cx": max(5, min(w - 6, fx + fw + 7)), "bottom": floor_y - 1}

        # Stacked firewood near the right side of the room, clear of the cat.
        if h >= 14 and w >= 60:
            wp_w = min(11, max(6, w // 12))
            wp_x = max(fx + fw + 2, w - wp_w - 2)
            if self.cat is not None:
                cat_left_edge = self.cat["cx"] - 7
                cat_right_edge = self.cat["cx"] + 8
                if not (wp_x + wp_w < cat_left_edge or wp_x > cat_right_edge):
                    wp_x = min(w - wp_w - 2, max(fx + fw + 2, cat_right_edge + 1))
            wp_h = min(5, max(3, (floor_y - self.top) // 4))
            if wp_x + wp_w < w:
                self.woodpile = {
                    "x": wp_x,
                    "y": max(self.top + 2, floor_y - wp_h),
                    "w": wp_w,
                    "h": wp_h,
                }

        # Seasonal weather particles and sparse stars for the window.
        if self.window:
            inner_w = self.window["w"] - 2
            inner_h = self.window["h"] - 2
            self._init_weather_particles(inner_w, inner_h)
            star_count = max(2, min(6, inner_w // 4))
            for _ in range(star_count):
                self.window_stars.append(
                    {
                        "x": rng.uniform(1.0, max(1.5, inner_w - 1.5)),
                        "y": rng.uniform(1.0, max(1.5, inner_h - 1.5)),
                        "phase": rng.uniform(0.0, 6.28),
                        "style": rng.choice((WHITE, SKY)),
                    }
                )

    def _init_weather_particles(self, inner_w: int, inner_h: int) -> None:
        rng = self.rng
        self.snow = []
        self.rain = []
        self.leaves = []
        self.fireflies = []
        if not self.window:
            return
        if self.theme in ("winter", "christmas"):
            count = max(8, min(30, (inner_w * inner_h) // 5))
            self.snow = [self._new_flake(True) for _ in range(count)]
        elif self.theme == "spring":
            count = max(6, min(24, (inner_w * inner_h) // 6))
            self.rain = [
                {
                    "x": rng.uniform(0.0, max(1.0, float(inner_w - 1))),
                    "y": rng.uniform(0.0, float(max(1, inner_h - 1))),
                    "fall": rng.uniform(5.0, 8.0),
                    "drift": rng.uniform(-0.8, -0.2),
                    "glyph": "/",
                    "style": rng.choice((SKY, CYAN)),
                }
                for _ in range(count)
            ]
        elif self.theme == "autumn":
            count = max(3, min(10, inner_w // 4))
            glyphs = ("*", "o", "+")
            styles = (ORANGE, RED, YELLOW, BROWN)
            self.leaves = [
                {
                    "x": rng.uniform(0.0, max(1.0, float(inner_w - 1))),
                    "y": rng.uniform(0.0, float(max(1, inner_h - 1))),
                    "fall": rng.uniform(0.7, 1.4),
                    "drift": rng.uniform(0.5, 1.3),
                    "phase": rng.uniform(0.0, 6.28),
                    "glyph": rng.choice(glyphs),
                    "style": rng.choice(styles),
                }
                for _ in range(count)
            ]
        elif self.theme == "summer":
            count = max(2, min(7, inner_w // 5))
            self.fireflies = [
                {
                    "x": rng.uniform(0.0, max(1.0, float(inner_w - 1))),
                    "y": rng.uniform(0.0, max(1.0, float(inner_h - 1))),
                    "phase": rng.uniform(0.0, 6.28),
                    "style": YELLOW,
                }
                for _ in range(count)
            ]

    def set_theme(self, theme: str) -> str:
        """Select a seasonal theme manually, regardless of the date."""
        value = str(theme or "").strip().lower()
        if value not in THEMES:
            value = DEFAULT_THEME
        self.theme_setting = value
        self.theme = value
        self._rebuild_layout()
        self._static_cache = None
        self._static_key = None
        if self.window:
            inner_w, inner_h = self.window["w"] - 2, self.window["h"] - 2
            self._init_weather_particles(inner_w, inner_h)
            self.window_stars = []
            rng = self.rng
            for _ in range(max(2, min(6, inner_w // 4))):
                self.window_stars.append(
                    {
                        "x": rng.uniform(1.0, max(1.5, inner_w - 1.5)),
                        "y": rng.uniform(1.0, max(1.5, inner_h - 1.5)),
                        "phase": rng.uniform(0.0, 6.28),
                        "style": rng.choice((WHITE, SKY)),
                    }
                )
        if self.theme != "christmas":
            self.sleigh = None
        return self.theme

    def cycle_theme(self) -> str:
        order = THEMES
        try:
            idx = order.index(self.theme)
        except ValueError:
            idx = 0
        return self.set_theme(order[(idx + 1) % len(order)])

    def handle_key(self, key: int) -> bool:
        """Cycle the seasonal theme with the T key."""
        if key in (ord("t"), ord("T")):
            self.cycle_theme()
            return True
        return False

    def _new_flake(self, random_y: bool = False) -> Dict[str, Any]:
        win = self.window
        if not win:
            return {}
        inner_w = max(1, win["w"] - 2)
        inner_h = max(1, win["h"] - 2)
        rng = self.rng
        return {
            "x": rng.uniform(0.0, max(1.0, float(inner_w - 1))),
            "y": rng.uniform(0.0, float(max(1, inner_h - 1))) if random_y else rng.uniform(-1.5, 0.0),
            "fall": rng.uniform(0.9, 2.0),
            "drift": rng.uniform(0.4, 1.1),
            "phase": rng.uniform(0.0, 6.28),
            "glyph": rng.choice(SNOW_GLYPHS),
            "style": rng.choice((WHITE, WHITE, SKY, CYAN)),
        }

    def _resize_scene(self) -> None:
        self._rebuild_layout()
        self._static_cache = None
        self._static_key = None
        for mouse in self.mice:
            mouse.x = max(-float(MOUSE_W) - 2, min(float(self.w + 2), mouse.x))
        self.sparks = []
        self.zzz = []
        self.spark_timer = 0.25
        self.zzz_timer = 0.5
        if self.window is None:
            self.sleigh = None

    # -- creatures and particles --------------------------------------------

    def _spawn_mouse(self, santa: bool = False) -> bool:
        if self.tiny or self.floor_y < 4 or len(self.mice) >= MAX_MICE:
            return False
        self.mice.append(FloorMouse(self, santa=santa))
        return True

    def add_mice(self, count: int = 5) -> None:
        """Release extra floor mice (capped) instead of overlay visitors."""
        try:
            count = int(count)
        except (TypeError, ValueError):
            return
        for _ in range(max(0, count)):
            if not self._spawn_mouse():
                break

    def _update_scene(self, dt: float) -> None:
        if self.tiny:
            return

        # Gentle weather inside the window.
        if self.window:
            inner_w = max(1, self.window["w"] - 2)
            inner_h = max(1, self.window["h"] - 2)
            for flake in self.snow:
                flake["y"] += flake["fall"] * dt
                flake["x"] += math.sin(self.time * 0.9 + flake["phase"]) * flake["drift"] * dt
                if flake["y"] > inner_h:
                    fresh = self._new_flake(False)
                    fresh["x"] = flake["x"] % max(1.0, float(inner_w))
                    flake.update(fresh)
                if flake["x"] < 0:
                    flake["x"] += inner_w
                elif flake["x"] > inner_w - 1:
                    flake["x"] -= inner_w
            for drop in self.rain:
                drop["y"] += drop["fall"] * dt
                drop["x"] += drop["drift"] * dt
                if drop["y"] > inner_h:
                    drop["y"] = -1.0
                    drop["x"] = self.rng.uniform(0.0, max(1.0, float(inner_w - 1)))
                if drop["x"] < 0:
                    drop["x"] += inner_w
                elif drop["x"] > inner_w - 1:
                    drop["x"] -= inner_w
            for leaf in self.leaves:
                leaf["y"] += leaf["fall"] * dt
                leaf["x"] += (math.sin(self.time * 1.1 + leaf["phase"]) * leaf["drift"] + 0.25) * dt
                if leaf["y"] > inner_h:
                    leaf["y"] = -1.0
                    leaf["x"] = self.rng.uniform(0.0, max(1.0, float(inner_w - 1)))
                if leaf["x"] < 0:
                    leaf["x"] += inner_w
                elif leaf["x"] > inner_w - 1:
                    leaf["x"] -= inner_w
            for fly in self.fireflies:
                fly["x"] += math.sin(self.time * 0.6 + fly["phase"]) * 0.35 * dt
                fly["y"] += math.cos(self.time * 0.5 + fly["phase"] * 1.3) * 0.30 * dt
                fly["x"] = max(0.0, min(float(inner_w - 1), fly["x"]))
                fly["y"] = max(0.0, min(float(inner_h - 1), fly["y"]))

        # Santa's sleigh is part of the optional Christmas theme only.
        if self.window and self.theme == "christmas":
            if self.sleigh is not None:
                self.sleigh["age"] += dt
                if self.sleigh["age"] >= self.sleigh["duration"]:
                    self.sleigh = None
                    self.sleigh_timer = self.rng.uniform(55.0, 115.0)
            else:
                self.sleigh_timer -= dt
                if self.sleigh_timer <= 0:
                    self.sleigh = {
                        "age": 0.0,
                        "duration": self.rng.uniform(15.0, 22.0),
                        "dir": self.rng.choice((-1, 1)),
                        "phase": self.rng.uniform(0.0, 6.28),
                    }
                    self.sleigh_seen += 1
        else:
            self.sleigh = None

        # Gently rising sparks from the fire.
        self.spark_timer -= dt
        if self.spark_timer <= 0 and self.embers:
            self.spark_timer = self.rng.uniform(0.55, 1.25)
            fp = self.fireplace
            if len(self.sparks) < 20 and fp["open_x1"] - fp["open_x0"] >= 4:
                left = fp["open_x0"] + 2
                right = fp["open_x1"] - 2
                self.sparks.append(
                    {
                        "x": float(self.rng.uniform(left, right)),
                        "y": float(fp["open_y1"] - 1),
                        "vy": -self.rng.uniform(0.8, 1.8),
                        "phase": self.rng.uniform(0.0, 6.28),
                        "age": 0.0,
                        "life": self.rng.uniform(2.2, 4.2),
                        "glyph": self.rng.choice(("·", "•", "✦", "'")),
                    }
                )
        for spark in self.sparks:
            spark["age"] += dt
            spark["y"] += spark["vy"] * dt
            spark["x"] += math.sin(self.time * 1.3 + spark["phase"]) * 0.45 * dt
        floor_limit = max(1, self.fireplace["open_y0"] - 2)
        self.sparks = [
            spark
            for spark in self.sparks
            if spark["age"] < spark["life"] and spark["y"] > floor_limit and 0 <= spark["x"] < self.w
        ]

        # Floating Z characters from the sleeping cat.
        self.zzz_timer -= dt
        if self.zzz_timer <= 0 and self.cat is not None and len(self.zzz) < 6:
            self.zzz_timer = self.rng.uniform(1.2, 2.0)
            self.zzz.append(
                {
                    "x": float(self.cat["cx"]) + self.rng.uniform(4.0, 7.0),
                    "y": float(self.cat["bottom"] - 4),
                    "age": 0.0,
                    "life": self.rng.uniform(3.0, 4.5),
                    "phase": self.rng.uniform(0.0, 6.28),
                }
            )
        for z in self.zzz:
            z["age"] += dt
            z["y"] -= 1.15 * dt
            z["x"] += math.sin(self.time * 1.1 + z["phase"]) * 0.35 * dt
        self.zzz = [z for z in self.zzz if z["age"] < z["life"] and z["y"] > self.top]

        # Occasional floor mice and the rare Santa-hat mouse.
        for mouse in self.mice:
            mouse.update(dt)
        self.mice = [mouse for mouse in self.mice if mouse.alive]
        self.mouse_timer -= dt
        if self.mouse_timer <= 0:
            self._spawn_mouse()
            self.mouse_timer = self.rng.uniform(6.0, 12.0)
        self.santa_timer -= dt
        if self.santa_timer <= 0:
            if self.theme == "christmas" and self._spawn_mouse(santa=True):
                self.santa_seen += 1
            self.santa_timer = self.rng.uniform(85.0, 150.0)

    # -- drawing helpers -----------------------------------------------------

    def _draw_tiny(self, frame: Frame) -> None:
        fy = max(0, min(frame.h - 1, self.floor_y))
        if fy > 0:
            frame.hline(fy, 0, frame.w - 1, "▄", BROWN)
        base_y = fy - 1
        for x in range(frame.w):
            hgt = 1 + (1 if math.sin(self.time * 1.8 + x * 0.9) > 0.1 else 0)
            for k in range(hgt):
                yy = base_y - k
                if yy >= 0:
                    frame.put(x, yy, "▲" if k == hgt - 1 else "█", YELLOW if k == 0 else ORANGE)

    def _draw_wall(self, frame: Frame) -> None:
        """Warm brick wallpaper behind the whole room (dim so the fire glows)."""
        w, h = frame.w, frame.h
        top, floor_y = self.top, self.floor_y
        bw = max(7, min(13, w // 14))
        for y in range(top, min(floor_y, h)):
            row = y - top
            if row % 2 == 0:
                frame.hline(y, 0, w - 1, "─", BROWN)
            else:
                off = ((row // 2) % 2) * (bw // 2)
                for x in range(off, w, bw):
                    frame.put(x, y, "│", BROWN)
                    if (x + y) % 5 == 0:
                        frame.put(x + 1, y, "·", DIM)

    def _draw_rug(self, frame: Frame) -> None:
        """A patterned rug in front of the hearth (behind the cat and mice)."""
        if not self.cat or self.floor_y < 2:
            return
        cx = self.cat["cx"]
        half = max(8, min(15, frame.w // 9))
        x0, x1 = max(1, cx - half), min(frame.w - 2, cx + half)
        y = self.floor_y
        for x in range(x0, x1 + 1):
            if x in (x0, x1):
                frame.put(x, y, "╚" if x == x0 else "╝", YELLOW)
            else:
                frame.put(x, y, "═" if (x - x0) % 3 else "─", RED if (x - x0) % 6 < 3 else ORANGE)
        if y - 1 > self.top:
            for x in range(x0 + 1, x1):
                glyph = "~" if (x - x0) % 4 == 0 else "·"
                frame.put(x, y - 1, glyph, MAGENTA if (x - x0) % 8 < 4 else DIM)

    def _draw_floor(self, frame: Frame) -> None:
        gy = self.floor_y
        if gy < 0 or gy >= frame.h:
            return
        for x in range(frame.w):
            if x % 9 == 4:
                frame.put(x, gy, "═", ORANGE)
            elif x % 9 == 0:
                frame.put(x, gy, "─", BROWN)
            else:
                frame.put(x, gy, "▄", BROWN)

    def _draw_brick_rect(self, frame: Frame, x0: int, y0: int, x1: int, y1: int) -> None:
        if x1 < x0 or y1 < y0:
            return
        for y in range(y0, y1 + 1):
            if y < 0 or y >= frame.h:
                continue
            row = y - y0
            if row % 3 == 2:
                for x in range(max(0, x0), min(frame.w - 1, x1) + 1):
                    if (x + y) % 9 == 0:
                        frame.put(x, y, "·", DIM)
                continue
            shift = 0 if (row // 3) % 2 == 0 else 2
            for x in range(max(0, x0), min(frame.w - 1, x1) + 1):
                if (x - x0 + shift) % 6 == 5:
                    frame.put(x, y, " ", DEFAULT)
                elif (x * 7 + y * 3) % 17 == 0:
                    frame.put(x, y, "▓", RED)
                elif (x + y) % 5 == 0:
                    frame.put(x, y, "▒", ORANGE)
                else:
                    frame.put(x, y, "▒", BROWN)

    def _draw_window(self, frame: Frame) -> None:
        win = self.window
        if not win:
            return
        x, y, w, h = win["x"], win["y"], win["w"], win["h"]
        # Curtain rod, valance, and drapes framing the window.
        if x - 2 >= 0 and x + w + 1 < frame.w and y - 1 >= 0:
            for xx in range(x - 2, x + w + 2):
                frame.put(xx, y - 1, "~" if xx % 2 == 0 else "-", GREEN if xx % 3 else RED)
            for yy in range(y, y + h):
                frame.put(x - 2, yy, "│" if yy % 2 else "(", RED if yy % 3 else MAGENTA)
                frame.put(x + w + 1, yy, "│" if yy % 2 else ")", RED if yy % 3 else MAGENTA)
                if yy == y + h // 2:
                    frame.put(x - 2, yy, "(", YELLOW)
                    frame.put(x + w + 1, yy, ")", YELLOW)
            frame.put(x - 2, y - 1, "╭", YELLOW)
            frame.put(x + w + 1, y - 1, "╮", YELLOW)
        frame.fill(x, y, w, h, " ", DEFAULT)
        frame.box(x, y, w, h, SKY, double=False)
        ix0, iy0 = x + 1, y + 1
        iw, ih = w - 2, h - 2
        if iw <= 0 or ih <= 0:
            return
        theme = self.theme
        # Seasonal outdoor scenery behind the panes.
        horizon = iy0 + max(2, ih - 3)
        if theme == "spring":
            # Green hills and a budding tree.
            for xx in range(ix0, ix0 + iw):
                wave = int(round(1.3 * math.sin((xx - ix0) * 0.3)))
                self._win_put(frame, xx, horizon + wave, "^", GREEN)
                self._win_put(frame, xx, min(iy0 + ih - 1, horizon + wave + 1), ".", GREEN)
            tx = ix0 + max(3, iw // 4)
            for row in range(iy0 + 1, horizon):
                self._win_put(frame, tx, row, "|", BROWN)
            for dx, ch in ((-2, "*"), (-1, "/"), (1, "\\"), (2, "*")):
                self._win_put(frame, tx + dx, iy0 + 2, ch, GREEN)
                self._win_put(frame, tx + dx, iy0 + 3, "*" if dx % 2 else "o", GREEN)
            for ci in range(max(1, iw // 12)):
                cx = ix0 + 2 + (ci * 11) % max(1, iw - 6)
                self._win_put(frame, cx, iy0 + 1, ".-.", SKY)
                self._win_put(frame, cx + 1, iy0 + 2, "(__)", SKY)
        elif theme == "summer":
            # Open evening sky with distant hills and warm fireflies.
            for xx in range(ix0, ix0 + iw):
                wave = int(round(1.0 * math.sin((xx - ix0) * 0.22 + 1.0)))
                self._win_put(frame, xx, horizon + wave, "^", GREEN)
            # Open shutters folded back at both sides.
            for yy in range(iy0, iy0 + ih):
                self._win_put(frame, x, yy, "/", BROWN)
                self._win_put(frame, x + w - 1, yy, "\\", BROWN)
        elif theme == "autumn":
            # Warm hills and a tree with orange/red foliage.
            for xx in range(ix0, ix0 + iw):
                wave = int(round(1.2 * math.sin((xx - ix0) * 0.28 + 0.5)))
                self._win_put(frame, xx, horizon + wave, "^", ORANGE)
            tx = ix0 + max(3, iw * 3 // 4)
            for row in range(iy0 + 2, horizon):
                self._win_put(frame, tx, row, "|", BROWN)
            for dx, dy, ch in ((-2, 0, "*"), (-1, 0, "o"), (1, 0, "*"), (2, 0, "o"),
                               (-1, -1, "+"), (1, -1, "*"), (0, -2, "o")):
                style = RED if (dx + dy) % 2 else ORANGE
                self._win_put(frame, tx + dx, iy0 + 2 + dy, ch, style)
        elif theme == "winter":
            # Distant snow hills and a bare tree.
            for xx in range(ix0, ix0 + iw):
                wave = int(round(1.0 * math.sin((xx - ix0) * 0.25)))
                self._win_put(frame, xx, horizon + wave, "_", WHITE)
            tx = ix0 + max(3, iw // 4)
            for row in range(iy0 + 2, horizon):
                self._win_put(frame, tx, row, "|", BROWN)
            self._win_put(frame, tx - 1, iy0 + 3, "/", BROWN)
            self._win_put(frame, tx + 1, iy0 + 3, "\\", BROWN)
        else:  # christmas: snowy hills, tree and town lights
            for xx in range(ix0, ix0 + iw):
                wave = int(round(1.0 * math.sin((xx - ix0) * 0.25)))
                self._win_put(frame, xx, horizon + wave, "_", WHITE)
            tx = ix0 + max(3, iw // 4)
            for row in range(iy0 + 2, horizon):
                self._win_put(frame, tx, row, "|", BROWN)
            for dx, ch in ((-1, "/"), (0, "*"), (1, "\\")):
                self._win_put(frame, tx + dx, iy0 + 2, ch, GREEN)
        # Window-pane mullions give the view depth.
        mid_x = x + w // 2
        mid_y = y + h // 2
        for yy in range(iy0, iy0 + ih):
            frame.put(mid_x, yy, "│", DIM)
        for xx in range(ix0, ix0 + iw):
            frame.put(xx, mid_y, "─", DIM)
        frame.put(mid_x, mid_y, "┼", SKY)
        # Sparse, dim sky dots.
        for row in range(iy0, iy0 + ih, 2):
            offset = (row - iy0) // 2 % 2
            for xx in range(ix0 + offset, ix0 + iw, 4):
                frame.put(xx, row, "·", DIM)
        # Crescent moon in the top-right corner.
        mx = ix0 + iw - 3
        my = iy0 + 1
        if mx >= ix0 and my + 1 < iy0 + ih:
            self._win_put(frame, mx, my, "☾", YELLOW)
            self._win_put(frame, mx + 1, my + 2, "·", SKY)
        sill_y = y + h
        if sill_y < frame.h - 1:
            frame.hline(sill_y, x, x + w - 1, "▄", BROWN)

    def _draw_window_dynamic(self, frame: Frame) -> None:
        win = self.window
        if not win:
            return
        x, y, w, h = win["x"], win["y"], win["w"], win["h"]
        ix0, iy0 = x + 1, y + 1
        iw, ih = w - 2, h - 2
        if iw <= 0 or ih <= 0:
            return
        # Slow-twinkling stars.
        for star in self.window_stars:
            if math.sin(self.time * 0.5 + star["phase"]) > -0.3:
                self._win_put(
                    frame,
                    ix0 + int(round(star["x"])),
                    iy0 + int(round(star["y"])),
                    "·" if star["style"] == SKY else "✦",
                    star["style"],
                )
        # Seasonal precipitation and light, clipped to the window panes.
        for flake in self.snow:
            self._win_put(
                frame,
                ix0 + int(round(flake["x"])),
                iy0 + int(round(flake["y"])),
                flake["glyph"],
                flake["style"],
            )
        for drop in self.rain:
            self._win_put(
                frame,
                ix0 + int(round(drop["x"])),
                iy0 + int(round(drop["y"])),
                drop["glyph"],
                drop["style"],
            )
        for leaf in self.leaves:
            self._win_put(
                frame,
                ix0 + int(round(leaf["x"])),
                iy0 + int(round(leaf["y"])),
                leaf["glyph"],
                leaf["style"],
            )
        for fly in self.fireflies:
            if math.sin(self.time * 1.2 + fly["phase"]) > -0.2:
                self._win_put(
                    frame,
                    ix0 + int(round(fly["x"])),
                    iy0 + int(round(fly["y"])),
                    "*",
                    fly["style"],
                )
        if self.theme == "christmas" and self.sleigh is not None:
            self._draw_sleigh(frame, ix0, iy0, iw, ih)

    def _win_put(self, frame: Frame, x: int, y: int, ch: str, style: int) -> None:
        win = self.window
        if not win:
            return
        if win["x"] + 1 <= x <= win["x"] + win["w"] - 2 and win["y"] + 1 <= y <= win["y"] + win["h"] - 2:
            frame.put(x, y, ch, style)

    def _draw_sleigh(self, frame: Frame, ix0: int, iy0: int, iw: int, ih: int) -> None:
        sleigh = self.sleigh
        if sleigh is None:
            return
        p = min(1.0, max(0.0, sleigh["age"] / max(0.1, sleigh["duration"])))
        direction = sleigh["dir"]
        span = iw + SLEIGH_W + 4
        if direction >= 0:
            sx = ix0 - SLEIGH_W - 2 + int(round(p * span))
            art = SLEIGH_ART
        else:
            sx = ix0 + iw + 2 - int(round(p * span))
            art = tuple(mirror_lines(SLEIGH_ART))
        bob = int(round(0.6 * math.sin(sleigh["age"] * 1.3 + sleigh["phase"]))) if ih >= 5 else 0
        sy = iy0 + max(0, min(ih - len(art), bob))
        for row, line in enumerate(art):
            for col, ch in enumerate(line):
                if ch == " ":
                    continue
                if direction >= 0:
                    on_sleigh = col <= 7
                else:
                    on_sleigh = col >= SLEIGH_W - 8
                if on_sleigh:
                    style = RED if ch not in "/\\|" else ORANGE
                else:
                    style = WHITE if ch == "o" else YELLOW
                self._win_put(frame, sx + col, sy + row, ch, style)
        # A few trailing sparkles make the sleigh easier to spot.
        if direction >= 0:
            trail_x = sx - 2
        else:
            trail_x = sx + SLEIGH_W + 1
        self._win_put(frame, trail_x, sy + 2, "✦", YELLOW)
        self._win_put(frame, trail_x + (-2 if direction >= 0 else 2), sy + 1, "·", SKY)

    def _draw_fireplace(self, frame: Frame) -> None:
        fp = self.fireplace
        fx, fw, top = fp["x"], fp["w"], fp["y"]
        mantel = fp.get("mantel_y")
        if mantel is None:
            return
        floor_y = self.floor_y
        # Narrow brick chimney above the mantel.
        side = max(4, fw // 5)
        chim_x0 = fx + side
        chim_x1 = fx + fw - 1 - side
        if chim_x1 >= chim_x0:
            self._draw_brick_rect(frame, chim_x0, top, chim_x1, mantel - 1)
            frame.hline(top, chim_x0, chim_x1, "▄", ORANGE)
        # Wide brick surround below the mantel.
        self._draw_brick_rect(frame, fx, mantel + 1, fx + fw - 1, floor_y - 1)
        # Thick wooden mantel shelf.
        shelf_l, shelf_r = max(0, fx - 2), min(frame.w - 1, fx + fw + 1)
        frame.hline(mantel, shelf_l, shelf_r, "▄", BROWN)
        if mantel - 1 >= top:
            frame.hline(mantel - 1, shelf_l + 1, shelf_r - 1, "▄", ORANGE)

        # Garland with baubles is part of the optional Christmas theme.
        if self.theme == "christmas":
            for x in range(shelf_l + 1, shelf_r):
                slot = (x - shelf_l) % 6
                if slot == 2:
                    frame.put(x, mantel, "~", GREEN)
                elif slot == 3:
                    frame.put(x, mantel, "&", GREEN)
                elif slot == 4:
                    frame.put(x, mantel, "*", RED if (x // 6) % 2 else YELLOW)
                elif slot == 0:
                    frame.put(x, mantel, "o", ORANGE)

        # Candles on the mantel ends, with slow glowing flames.
        if mantel - top >= 4:
            for ci, cx in enumerate((fx + 3, fx + fw - 4)):
                if cx <= shelf_l or cx >= shelf_r:
                    continue
                frame.put(cx, mantel - 1, "▄", ORANGE)
                frame.put(cx - 1, mantel - 1, "─", YELLOW)
                frame.put(cx + 1, mantel - 1, "─", YELLOW)
                frame.put(cx, mantel - 2, "│", WHITE)

        # A wreath hangs on the brick chimney only in the Christmas theme.
        if self.theme == "christmas" and mantel - top >= 6 and chim_x1 - chim_x0 >= 8:
            wy = top + 1 + max(0, (mantel - top - 6) // 2)
            wx = (chim_x0 + chim_x1) // 2 - 3
            if wy + 4 < mantel and wx >= chim_x0 and wx + 7 <= chim_x1 + 1:
                wreath_styles = {
                    ".": GREEN, "-": GREEN, "~": GREEN, "'": GREEN,
                    "/": GREEN, "\\": GREEN, "|": GREEN,
                    "*": RED, "o": YELLOW,
                }
                for row_i, line in enumerate(WREATH_ART):
                    for col_i, ch in enumerate(line):
                        if ch != " ":
                            style = wreath_styles.get(ch, GREEN)
                            frame.put(wx + col_i, wy + row_i, ch, style)
                # A red bow below the wreath.
                if wy + 5 < mantel:
                    frame.text(wx + 2, wy + 5, "\\/", RED)
                    frame.put(wx + 3, wy + 5, "o", YELLOW)

        ox0, ox1 = fp["open_x0"], fp["open_x1"]
        oy0, oy1 = fp["open_y0"], fp["open_y1"]
        if ox1 < ox0 or oy1 < oy0:
            return
        # Stone arch and hearth stones frame the firebox.
        if oy0 - 1 > top:
            frame.hline(oy0 - 1, ox0 - 1, ox1 + 1, "▄", BROWN)
            frame.put(ox0 - 1, oy0 - 1, "#", BROWN)
            frame.put(ox1 + 1, oy0 - 1, "#", BROWN)
        for y in range(oy0, oy1 + 1):
            frame.put(ox0 - 1, y, "#" if (y % 2) else "|", BROWN)
            frame.put(ox1 + 1, y, "#" if (y % 2) else "|", BROWN)

        # Black firebox with a low lintel.
        frame.fill(ox0, oy0, ox1 - ox0 + 1, oy1 - oy0 + 1, " ", DEFAULT)
        if oy0 - 1 > top:
            frame.hline(oy0 - 1, ox0, ox1, "▄", ORANGE)
        # Stone hearth slab in front of the opening.
        if floor_y - 1 > oy1:
            frame.hline(oy1 + 1, max(0, fx + 2), min(frame.w - 1, fx + fw - 3), "_", BROWN)

        # Logs at the base, with glowing embers.
        log_y = oy1
        for x in range(ox0 + 1, ox1):
            frame.put(x, log_y, "▄", BROWN if (x - ox0) % 5 else ORANGE)

    def _draw_fire_dynamic(self, frame: Frame) -> None:
        fp = self.fireplace
        if fp.get("mantel_y") is None:
            return
        fx, fw, top = fp["x"], fp["w"], fp["y"]
        mantel = fp["mantel_y"]
        shelf_l, shelf_r = max(0, fx - 2), min(frame.w - 1, fx + fw + 1)
        side = max(4, fw // 5)
        chim_x0 = fx + side
        chim_x1 = fx + fw - 1 - side

        # Candle flames.
        if mantel - top >= 4:
            for ci, cx in enumerate((fx + 3, fx + fw - 4)):
                if cx <= shelf_l or cx >= shelf_r:
                    continue
                if mantel - 3 > top:
                    flutter = math.sin(self.time * 1.9 + ci * 2.2) > 0.0
                    frame.put(cx, mantel - 3, "▲" if flutter else "'", YELLOW if flutter else ORANGE)
                    if math.sin(self.time * 1.1 + ci * 1.7) > 0.55:
                        frame.put(cx, mantel - 4, "·", YELLOW)
                        frame.put(cx + 1, mantel - 3, "·", ORANGE)

        # Wreath bauble blink (positions match the static Christmas wreath).
        if self.theme == "christmas" and mantel - top >= 6 and chim_x1 - chim_x0 >= 8:
            wy = top + 1 + max(0, (mantel - top - 6) // 2)
            wx = (chim_x0 + chim_x1) // 2 - 3
            if wy + 4 < mantel and wx >= chim_x0 and wx + 7 <= chim_x1 + 1:
                if int(self.time * 0.8) % 2:
                    for row_i, line in enumerate(WREATH_ART):
                        for col_i, ch in enumerate(line):
                            if ch == "o":
                                frame.put(wx + col_i, wy + row_i, ch, RED)

        ox0, ox1 = fp["open_x0"], fp["open_x1"]
        oy0, oy1 = fp["open_y0"], fp["open_y1"]
        if ox1 < ox0 or oy1 < oy0:
            return
        log_y = oy1
        for ember in self.embers:
            pulse = math.sin(self.time * 0.8 + ember["phase"])
            style = ember["style"] if pulse > -0.25 else DIM
            glyph = "●" if pulse > 0.15 else "•"
            frame.put(ember["x"], log_y, glyph, style)

        # Dancing flames, built from tapered columns.  Only slow sine waves
        # move the flames, so there is no rapid flicker.
        fx0 = ox0 + 1
        fx1 = ox1 - 1
        base_y = log_y - 1
        if fx1 >= fx0 and base_y >= oy0:
            span = fx1 - fx0 + 1
            center = (fx0 + fx1) / 2.0
            half_span = max(1.0, span / 2.0)
            max_h = base_y - oy0 + 1
            base = max(1.0, max_h * 0.62)
            for x in range(fx0, fx1 + 1):
                n = (x - center) / half_span
                tongue = 0.5 + 0.5 * math.sin(x * 0.95 + 0.7 + 0.6 * math.sin(self.time * 0.75 + x * 0.17))
                envelope = max(0.0, 1.0 - n * n * 0.85) * (0.62 + 0.38 * tongue)
                if envelope <= 0.02:
                    continue
                wave = (
                    1.05 * math.sin(self.time * 1.55 + x * 0.58)
                    + 0.65 * math.sin(self.time * 2.25 - x * 0.87 + 1.3)
                    + 0.4 * math.sin(self.time * 2.9 + x * 0.31)
                )
                h = int(round(min(float(max_h), max(1.0, base * 1.08 * envelope + (0.45 + 0.8 * envelope) * (0.6 + wave)))))
                top_y = base_y - h + 1
                edge = abs(n) * 6
                core = edge < 3.0
                for y in range(max(oy0, top_y), base_y + 1):
                    rel = (y - top_y) / max(1.0, float(h - 1))
                    if rel < 0.12:
                        ch, style = "▲", (YELLOW if core and x % 2 == 0 else ORANGE)
                    elif rel < 0.38:
                        if core and x % 3 == 0:
                            ch, style = "▓", YELLOW
                        else:
                            ch, style = "▓", ORANGE
                    elif rel < 0.74:
                        ch, style = "█", (YELLOW if core else ORANGE)
                    else:
                        ch, style = "█", (ORANGE if edge >= 4.0 else YELLOW)
                    frame.put(x, y, ch, style)

        # Sparks drift up from the flames.
        for spark in self.sparks:
            age_p = spark["age"] / max(0.1, spark["life"])
            if age_p < 0.4:
                style = YELLOW
            elif age_p < 0.75:
                style = ORANGE
            elif age_p < 0.9:
                style = RED
            else:
                style = DIM
            frame.put(int(round(spark["x"])), int(round(spark["y"])), spark["glyph"], style)

    def _draw_woodpile(self, frame: Frame) -> None:
        pile = self.woodpile
        if not pile:
            return
        x, y, w, h = pile["x"], pile["y"], pile["w"], pile["h"]
        rows = max(1, min(3, h // 2))
        for row in range(rows):
            ry = y + h - 1 - row * 2
            if ry < self.top or ry >= frame.h:
                continue
            stagger = row % 2
            for col in range(stagger, w - 3, 4):
                lx = x + col
                if lx + 3 >= frame.w:
                    break
                if ry - 1 >= self.top:
                    frame.text(lx, ry - 1, "o===o"[: min(5, w - col)], BROWN, max_width=min(5, w - col))
                frame.put(lx, ry, "(", ORANGE)
                frame.put(lx + 1, ry, "=", BROWN)
                frame.put(lx + 2, ry, "=", BROWN)
                if lx + 3 < frame.w:
                    frame.put(lx + 3, ry, ")", ORANGE)

    def _draw_ambient(self, frame: Frame) -> None:
        """Slow, subtle warm glow from the fire on the wall and floor."""
        fp = self.fireplace
        if fp.get("mantel_y") is None:
            return
        flicker = 0.5 + 0.30 * math.sin(self.time * 0.9) + 0.20 * math.sin(self.time * 1.7 + 0.8)
        style = ORANGE if flicker > 0.55 else (YELLOW if flicker > 0.35 else DIM)
        fx, fw = fp["x"], fp["w"]
        ox0, ox1 = fp["open_x0"], fp["open_x1"]
        oy0, oy1 = fp["open_y0"], fp["open_y1"]
        # Warm glow on the wall above and beside the firebox.
        for dx in (-2, -3, fw + 1, fw + 2):
            gx = fx + dx
            gy = oy0 + 1 + (dx % 2)
            if 0 <= gx < frame.w and self.top <= gy < frame.h:
                frame.put(gx, gy, ".", style)
        # Warm spill across the hearth and floor.
        gy = self.floor_y - 1
        if 0 <= gy < frame.h:
            for gx in range(max(0, fx + 1), min(frame.w, fx + fw - 1)):
                if (gx + int(self.time * 0.4)) % 3 == 0:
                    frame.put(gx, gy, ".", ORANGE if flicker > 0.5 else DIM)

    def _draw_stockings(self, frame: Frame) -> None:
        fp = self.fireplace
        fx, fw = fp["x"], fp["w"]
        mantel = fp.get("mantel_y")
        if mantel is None:
            return
        fractions = (0.14, 0.38, 0.62, 0.86) if fw >= 32 else (0.2, 0.5, 0.8)
        y = mantel + 1
        last_y = y + 3
        if last_y >= self.floor_y:
            return
        for i, frac in enumerate(fractions):
            sx = fx + int(fw * frac) - 2
            sx = max(fx + 1, min(fx + fw - 7, sx))
            body = STOCKING_BODIES[i % len(STOCKING_BODIES)]
            frame.text(sx, y, "▄▄▄▄▄", WHITE)
            for row in (1, 2):
                frame.text(sx, y + row, "║███║", body)
            frame.text(sx, y + 3, "╚███╚═╗", body)

    def _ornament_style(self, ornament: Dict[str, Any]) -> int:
        """Slow colour cycle: one step every few seconds, never per frame."""
        step = int(self.time / max(0.5, ornament["cycle"]))
        return ORNAMENT_PALETTE[(ornament["offset"] + step) % len(ORNAMENT_PALETTE)]

    def _draw_tree(self, frame: Frame) -> None:
        tree = self.tree
        if not tree:
            return
        cx, top, bottom = tree["cx"], tree["top"], tree["bottom"]
        height, half_max = tree["height"], tree["half"]
        trunk_bottom = min(self.floor_y - 1, bottom + 2)
        for y in range(bottom + 1, trunk_bottom + 1):
            frame.text(cx - 1, y, "███", BROWN)
        for row in range(height):
            y = top + row
            if y < 0 or y >= frame.h:
                continue
            frac = (row + 1) / max(1, height)
            half = max(1, int(round(frac * half_max)))
            left, right = cx - half, cx + half
            if left >= 0 and left < frame.w:
                frame.put(left, y, "/", GREEN)
            if right >= 0 and right < frame.w:
                frame.put(right, y, "\\", GREEN)
            for x in range(max(0, left + 1), min(frame.w - 1, right - 1) + 1):
                frame.put(x, y, "▒" if (x + y) % 4 == 0 else "░", GREEN)

    def _draw_tree_dynamic(self, frame: Frame) -> None:
        tree = self.tree
        if not tree:
            return
        cx, top = tree["cx"], tree["top"]
        height, half_max = tree["height"], tree["half"]
        # A golden star on top, pulsing slowly.
        if top - 1 > self.top:
            glow = math.sin(self.time * 0.9) > -0.35
            frame.put(cx, top - 1, "✦" if glow else "★", YELLOW if glow else WHITE)
            for dx, dy in ((-2, 0), (2, 0), (0, -1)):
                if math.sin(self.time * 0.9 + dx) > -0.1:
                    frame.put(cx + dx, top - 1 + dy, "·", SKY)
        # Ornaments change colour one step at a time, every few seconds.
        for ornament in self.ornaments:
            row = ornament["dy"]
            y = top + row
            if y < 0 or y >= frame.h:
                continue
            frac = (row + 1) / max(1, height)
            half = max(1, int(round(frac * half_max)))
            x = cx + ornament["dx"]
            if x <= cx - half or x >= cx + half:
                continue
            frame.put(x, y, ornament["glyph"], self._ornament_style(ornament))

    def _draw_presents(self, frame: Frame) -> None:
        for present in self.presents:
            x, y, w, h = present["x"], present["y"], present["w"], present["h"]
            if w < 2 or h < 1:
                continue
            style, ribbon = present["style"], present["ribbon"]
            if h >= 2 and w >= 3:
                frame.box(x, y, w, h, style, double=False)
            else:
                frame.hline(y, x, x + w - 1, "─", style)
            midx = x + w // 2
            frame.vline(midx, y, y + h - 1, "║", ribbon)
            frame.hline(y + h // 2, x, x + w - 1, "═", ribbon)
            if y - 1 > self.top and w >= 3:
                frame.text(midx - 1, y - 1, "/\\", ribbon)

    def _draw_cat(self, frame: Frame) -> None:
        if self.cat is None:
            return
        cx, bottom = self.cat["cx"], self.cat["bottom"]
        # Subtle breathing: one slow hump cycle, never rapid.
        breath = math.sin(self.time * 1.25)
        art_list: List[str] = list(CAT_SLEEP)
        if breath > 0.15:
            width = max(len(row) for row in CAT_SLEEP)
            art_list.insert(0, "  " + "▄" * max(1, width - 4))
        # Occasional ear and tail movement, spaced several seconds apart.
        ear_phase = (self.time + 1.3) % 9.0
        tail_phase = (self.time + 4.7) % 11.0
        if ear_phase < 0.45 and len(art_list) >= 2:
            row_i = 1 if len(art_list) == len(CAT_SLEEP) + 1 else 0
            row = art_list[row_i]
            if len(row) > 3 and row[3] == " ":
                art_list[row_i] = row[:3] + "^" + row[4:]
        if tail_phase < 0.60 and len(art_list) >= 3:
            row_i = 2 if len(art_list) == len(CAT_SLEEP) + 1 else 1
            row = art_list[row_i]
            if row.endswith("~ "):
                art_list[row_i] = row[:-2] + "'/"
            elif row.endswith("))~ "):
                art_list[row_i] = row[:-2] + ")^ "
        art: Sequence[str] = tuple(art_list)
        width = max(len(row) for row in art)
        half = width // 2
        cx = max(half, min(max(half, frame.w - 1 - half), cx))
        bottom = max(len(art) - 1, min(frame.h - 1, bottom))
        x = cx - half
        y = bottom - len(art) + 1
        draw_art(frame, art, x, y, WHITE, 1)
        # Floating Z characters drift up and fade gently.
        for z in self.zzz:
            p = z["age"] / max(0.1, z["life"])
            if p < 0.5:
                glyph, style = "z", WHITE
            elif p < 0.8:
                glyph, style = "Z", SKY
            else:
                glyph, style = "z", DIM
            frame.put(int(round(z["x"])), int(round(z["y"])), glyph, style)

    def _draw_mice(self, frame: Frame) -> None:
        if not self.mice:
            return
        y = max(0, self.floor_y - 3)
        for mouse in self.mice:
            mx = int(round(mouse.x))
            draw_mouse(
                frame, mx, y, mouse.facing, mouse.style, mouse.phase,
                twitch=mouse.twitching, santa=mouse.santa,
            )
            if mouse.santa:
                sparkle_x = mx + mouse.facing * 13
                fy = max(0, min(frame.h - 1, y))
                if 0 <= sparkle_x < frame.w:
                    frame.put(sparkle_x, fy, "✦", YELLOW)

    # -- entry point ---------------------------------------------------------

    def _draw_scene(self, frame: Frame) -> None:
        if self.tiny:
            self._draw_tiny(frame)
            return
        key = (frame.w, frame.h, bool(frame.ascii_only), self.theme)
        if self._static_cache is None or self._static_key != key:
            cache = Frame(frame.w, frame.h, ascii_only=frame.ascii_only)
            cache.clear()
            self._draw_wall(cache)
            self._draw_floor(cache)
            self._draw_rug(cache)
            self._draw_window(cache)
            self._draw_fireplace(cache)
            self._draw_woodpile(cache)
            if self.theme == "christmas":
                self._draw_stockings(cache)
                self._draw_tree(cache)
                self._draw_presents(cache)
            self._static_cache = cache
            self._static_key = key
        frame.blit_from(self._static_cache)
        self._draw_window_dynamic(frame)
        self._draw_fire_dynamic(frame)
        self._draw_ambient(frame)
        if self.theme == "christmas":
            self._draw_tree_dynamic(frame)
        self._draw_cat(frame)
        self._draw_mice(frame)


def create(
    width: int,
    height: int,
    ascii_only: bool = False,
    rng: Optional[random.Random] = None,
    ui_visible: bool = True,
    theme: Optional[str] = None,
) -> FireplaceChannel:
    if theme is not None:
        os.environ["CATFLIX_FIREPLACE_THEME"] = str(theme)
        try:
            return FireplaceChannel(width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible)
        finally:
            os.environ.pop("CATFLIX_FIREPLACE_THEME", None)
    return FireplaceChannel(width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible)

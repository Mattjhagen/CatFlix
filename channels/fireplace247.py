"""Channel 19: Fireplace 24/7.

A full-screen procedural fireplace.  The entire terminal viewport is the inside
of a burning fireplace: layered animated flames, large detailed logs, glowing
charcoal and embers, drifting ash, rising sparks and slow turbulent movement.
There are no cats, furniture, windows, Christmas decorations, borders or
persistent captions.  A small channel brand appears briefly while tuning in and
then fades away completely.

The animation uses multiple incommensurate slow sine waves so it never looks
like a short loop and never flashes rapidly.  All drawing uses ASCII glyphs and
ANSI colour styles; the standard Frame conversion keeps ``--ascii`` safe.
"""

from __future__ import annotations

import math
import random
from typing import Any, Dict, List, Optional

from engine import (
    BaseChannel,
    Frame,
    BROWN,
    CYAN,
    DEFAULT,
    DIM,
    ORANGE,
    RED,
    WHITE,
    YELLOW,
)

NAME = "Fireplace 24/7"
NUMBER = 19
TAGLINE = "A full-screen, non-repeating burning fireplace: layered flames, logs, embers, ash and sparks."
BRAND_SECONDS = 3.6
MAX_SPARKS = 26


def _flame_intensity(x: float, y: float, h: float, t: float) -> float:
    """Smooth turbulent flame field in [0, 1] for one cell."""
    ny = max(0.0, min(1.0, y / max(1.0, h)))
    # Multiple slow, incommensurate waves keep the motion non-repetitive.
    sway = 0.55 * math.sin(x * 0.21 + t * 0.83) + 0.35 * math.sin(x * 0.47 - t * 1.07 + 1.1)
    tongue = (
        0.5
        + 0.30 * math.sin(x * 0.71 + t * 0.59 + ny * 2.2)
        + 0.22 * math.sin(x * 1.23 - t * 0.91 + ny * 3.7)
        + 0.16 * math.sin(x * 0.13 + t * 0.37 + ny * 5.1)
    )
    # Base height envelope: wide at the fuel bed, tapering into tall tongues.
    height_factor = 0.34 + 0.40 * tongue + 0.18 * math.sin(x * 0.33 + t * 0.47 + 0.7)
    top = 1.0 - min(0.94, max(0.06, height_factor)) * (1.0 - 0.10 * math.sin(t * 0.31))
    if ny < top:
        return 0.0
    rel = (ny - top) / max(0.08, 1.0 - top)
    lateral = 1.0 - abs(sway) * 0.35 * rel
    value = lateral * (1.0 - rel * 0.55) + 0.12 * math.sin(rel * 7.0 + x * 0.4 + t * 0.8)
    return max(0.0, min(1.0, value))


def _log_edges(w: int, h: int, t: float) -> List[Dict[str, float]]:
    """Slowly shifting burning logs in the lower fuel bed."""
    base = h - 1
    logs: List[Dict[str, float]] = []
    for i, (frac_x, frac_w, frac_y, thick) in enumerate(
        ((0.04, 0.52, 0.10, 0.11), (0.42, 0.56, 0.06, 0.13), (0.14, 0.44, 0.20, 0.09))
    ):
        drift_x = 0.55 * math.sin(t * 0.07 + i * 2.1)
        drift_y = 0.35 * math.sin(t * 0.11 + i * 1.4)
        logs.append(
            {
                "x0": frac_x * w + drift_x,
                "x1": (frac_x + frac_w) * w + drift_x,
                "y": base - frac_y * h - drift_y,
                "thick": max(1.0, thick * h * 0.55),
            }
        )
    return logs


def _render_fire(
    frame: Frame,
    x: int,
    y: int,
    w: int,
    h: int,
    t: float,
    *,
    sparks: Optional[List[Dict[str, Any]]] = None,
) -> None:
    """Render the full fireplace interior clipped to the given rectangle."""
    x = max(0, int(x))
    y = max(0, int(y))
    w = max(0, min(int(w), frame.w - x))
    h = max(0, min(int(h), frame.h - y))
    if w <= 0 or h <= 0:
        return
    fuel_top = int(round(h * 0.66))
    # Deep firebrick background with a slow warm gradient near the fire.
    for yy in range(h):
        row = y + yy
        rel = yy / max(1, h - 1)
        for xx in range(w):
            col = x + xx
            if rel > 0.94:
                frame.put(col, row, " ", DEFAULT)
            elif rel > 0.82:
                frame.put(col, row, "_" if (xx + yy) % 5 else ".", DIM if rel < 0.9 else BROWN)
            else:
                glow = 0.5 + 0.5 * math.sin(t * 0.43 + xx * 0.11 + rel * 4.0)
                ch = "." if (xx * 3 + yy * 5) % 11 < 3 else " "
                style = BROWN if glow > 0.72 and rel > 0.35 else (RED if glow > 0.55 and rel > 0.55 else DEFAULT)
                frame.put(col, row, ch, style)
    # Layered flames: back (deep red), middle (orange), front (yellow).
    layers = (
        (0.0, 1.00, RED, ORANGE),
        (0.6, 0.84, ORANGE, YELLOW),
        (1.3, 0.66, YELLOW, WHITE),
    )
    flame_h = max(2.0, h * 0.62)
    for yy in range(0, fuel_top + 2):
        row = y + yy
        ny = yy / max(1.0, flame_h)
        for xx in range(w):
            col = x + xx
            cx = xx / max(1.0, float(w - 1))
            # Tongue shape strongest near the centre and at secondary peaks.
            envelope = 0.55 + 0.45 * math.sin(cx * math.pi)
            best = 0.0
            best_pair = (RED, ORANGE)
            for offset, scale, edge_style, core_style in layers:
                v = _flame_intensity(xx + offset * 5.0, yy + offset * 1.5, flame_h * scale, t)
                v *= envelope
                if v > best:
                    best = v
                    best_pair = (edge_style, core_style)
            if best <= 0.06:
                continue
            if best < 0.22:
                ch, style = ".", best_pair[0]
            elif best < 0.40:
                ch, style = ":", best_pair[0]
            elif best < 0.58:
                ch, style = "^", best_pair[0] if (xx + yy) % 3 else best_pair[1]
            elif best < 0.76:
                ch, style = "%", best_pair[1]
            elif best < 0.90:
                ch, style = "#", best_pair[1]
            else:
                ch, style = "@", WHITE if (xx + yy) % 4 == 0 else best_pair[1]
            # Do not paint flames over the solid fuel bed.
            if yy >= fuel_top and ch in ("#", "@"):
                ch = "*"
            frame.put(col, row, ch, style)
    # Glowing charcoal bed and ash beneath the logs.
    for xx in range(w):
        col = x + xx
        pulse = 0.5 + 0.5 * math.sin(t * 0.72 + xx * 0.33)
        for yy in range(fuel_top, h):
            row = y + yy
            if yy == fuel_top:
                ch, style = ("*", YELLOW) if pulse > 0.62 else ("+", ORANGE)
            elif (xx * 7 + yy * 3) % 5 == 0:
                ch, style = ("#", RED if pulse > 0.5 else BROWN)
            elif (xx + yy * 2) % 4 == 0:
                ch, style = ("~", ORANGE if pulse > 0.4 else DIM)
            else:
                ch, style = (" ", DEFAULT)
            frame.put(col, row, ch, style)
    # Large detailed burning logs, slowly shifting and glowing at the cracks.
    for li, log in enumerate(_log_edges(w, h, t)):
        y0 = int(round(y + log["y"]))
        thick = max(1, int(round(log["thick"])))
        x0 = int(round(x + log["x0"]))
        x1 = int(round(x + log["x1"]))
        for row_i in range(thick):
            row = y0 - row_i
            if row < y or row >= y + h:
                continue
            for col in range(max(x, x0), min(x + w, x1)):
                edge = col <= x0 + 1 or col >= x1 - 2
                crack = (col * 5 + row_i * 7 + li * 11) % 13 == 0
                pulse = math.sin(t * 0.6 + col * 0.18 + li)
                if edge:
                    ch, style = ("(", BROWN) if col <= x0 + 1 else (")", BROWN)
                elif crack and pulse > -0.2:
                    ch, style = ("#", ORANGE if pulse > 0.35 else RED)
                elif row_i == 0:
                    ch, style = ("=", BROWN)
                elif row_i == thick - 1:
                    ch, style = ("_", DIM)
                else:
                    ch, style = ("%", BROWN if (col + row_i) % 3 else ORANGE)
                frame.put(col, row, ch, style)
        # Ember glow at each log end.
        for gx in (x0, x1 - 1):
            if x <= gx < x + w:
                gy = y0 + 1
                if y <= gy < y + h:
                    frame.put(gx, gy, "*", YELLOW if math.sin(t * 0.8 + li) > 0 else ORANGE)
    # Drifting ash motes above the fuel bed.
    for i in range(max(2, w // 12)):
        ax = x + (i * 17 + int(t * (1.6 + (i % 3) * 0.4))) % max(1, w)
        ay = y + fuel_top - 1 - int((t * (1.1 + (i % 4) * 0.3) + i * 5.0) % max(1, fuel_top))
        if y <= ay < y + h and math.sin(t * 0.5 + i * 1.7) > -0.4:
            frame.put(ax, ay, ".", DIM)
    # Rising sparks.
    if sparks:
        for spark in sparks:
            age_p = spark["age"] / max(0.1, spark["life"])
            if age_p < 0.35:
                style, ch = YELLOW, "*"
            elif age_p < 0.62:
                style, ch = ORANGE, "+"
            elif age_p < 0.85:
                style, ch = RED, "."
            else:
                style, ch = DIM, "'"
            sx = int(round(spark["x"]))
            sy = int(round(spark["y"]))
            if x <= sx < x + w and y <= sy < y + h:
                frame.put(sx, sy, ch, style)


def draw_fireplace247_preview(
    frame: Frame,
    x: int,
    y: int,
    width: int,
    height: int,
    t: float,
    *,
    ascii_only: bool = False,
    brand: str = "",
) -> None:
    """Draw a clipped mini fireplace for the menu/guide viewport."""
    x = max(0, int(x))
    y = max(0, int(y))
    width = max(0, min(int(width), frame.w - x))
    height = max(0, min(int(height), frame.h - y))
    if width <= 0 or height <= 0:
        return
    _render_fire(frame, x, y, width, height, t)
    if brand and width >= len(brand) and height >= 1:
        frame.text(x + max(0, (width - len(brand)) // 2), y, brand[:width], YELLOW, max_width=width)


class Fireplace247Channel(BaseChannel):
    id = "fireplace247"
    number = NUMBER
    name = NAME
    tagline = TAGLINE

    def _init_scene(self) -> None:
        self.sparks: List[Dict[str, Any]] = []
        self.spark_timer = 0.4
        self.tune_time = 0.0
        self._phases = [self.rng.uniform(0.0, 6.28) for _ in range(6)]

    def _resize_scene(self) -> None:
        self.sparks = []

    def _update_scene(self, dt: float) -> None:
        self.tune_time += dt
        h = max(1, self.h)
        base_y = self.h * 0.64
        self.spark_timer -= dt
        if self.spark_timer <= 0 and len(self.sparks) < MAX_SPARKS:
            self.spark_timer = self.rng.uniform(0.35, 1.15)
            x0 = self.w * self.rng.uniform(0.12, 0.88)
            self.sparks.append(
                {
                    "x": float(x0),
                    "y": float(base_y + self.rng.uniform(0.0, 0.10) * h),
                    "vy": -self.rng.uniform(0.10, 0.26) * h / 6.0,
                    "drift": self.rng.uniform(0.35, 1.15),
                    "phase": self.rng.uniform(0.0, 6.28),
                    "age": 0.0,
                    "life": self.rng.uniform(3.2, 6.8),
                }
            )
        for spark in self.sparks:
            spark["age"] += dt
            spark["y"] += spark["vy"] * dt
            spark["x"] += math.sin(self.tune_time * 0.9 + spark["phase"]) * spark["drift"] * dt
        self.sparks = [
            spark
            for spark in self.sparks
            if spark["age"] < spark["life"] and spark["y"] >= -1.0 and -1.0 <= spark["x"] <= self.w + 1.0
        ]

    def _draw_brand(self, frame: Frame) -> None:
        if self.tune_time >= BRAND_SECONDS:
            return
        w, h = frame.w, frame.h
        label = "CH 19  FIREPLACE 24/7"
        if w < len(label) or h < 2:
            return
        # Brief tune-in caption near the top; it fades through dim to nothing.
        if self.tune_time < 2.0:
            style = WHITE
        elif self.tune_time < 2.8:
            style = YELLOW
        else:
            style = DIM
        bx = max(0, (w - len(label)) // 2)
        by = 1 if h >= 6 else 0
        frame.text(bx, by, label, style, max_width=w)

    def _draw_scene(self, frame: Frame) -> None:
        _render_fire(frame, 0, 0, frame.w, frame.h, self.time, sparks=self.sparks)
        self._draw_brand(frame)

    def handle_key(self, key: int) -> bool:
        return False


def create(
    width: int,
    height: int,
    ascii_only: bool = False,
    rng: Optional[random.Random] = None,
    ui_visible: bool = True,
) -> Fireplace247Channel:
    return Fireplace247Channel(width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible)

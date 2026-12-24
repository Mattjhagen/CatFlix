"""Channel 5: Laser Chase, plus the reusable laser dot overlay."""

from __future__ import annotations

import math
import random
from typing import Any, List, Optional, Tuple

from engine import (
    BaseChannel,
    Frame,
    BLUE,
    CYAN,
    DEFAULT,
    DIM,
    LASER_COLORS,
    LASER_STYLES,
    RED,
    SKY,
    WHITE,
    YELLOW,
)

NAME = "Laser Chase"
NUMBER = 7
TAGLINE = "One bright dot. Smooth moves. Total cat focus."


class LaserDot:
    """A bright dot with smooth acceleration, random targets, and pauses."""

    def __init__(
        self,
        width: int,
        height: int,
        color: str = "blue",
        rng: Optional[random.Random] = None,
        enabled: bool = True,
    ) -> None:
        self.w = max(1, int(width))
        self.h = max(1, int(height))
        self.rng = rng or random.Random()
        self.color = color if color in LASER_COLORS else "blue"
        self.style = LASER_STYLES[self.color]
        self.enabled = bool(enabled)
        self.x = self.w * 0.5
        self.y = self.h * 0.5
        self.vx = 0.0
        self.vy = 0.0
        self.target_x = self.x
        self.target_y = self.y
        self.state = "active"
        self.state_timer = 1.4
        self.retarget_timer = 0.5
        self.trail: List[Tuple[float, float]] = []
        self._trail_accum = 0.0
        self.respawn()

    # -- geometry ------------------------------------------------------------

    def _margins(self) -> Tuple[int, int, int, int]:
        mx = min(4, max(1, self.w // 12))
        my = min(3, max(1, self.h // 10))
        if self.w <= 4:
            mx = 0
        if self.h <= 4:
            my = 0
        return mx, my, max(mx, self.w - 1 - mx), max(my, self.h - 1 - my)

    def _new_target(self, far_from_current: bool = False) -> None:
        left, top, right, bottom = self._margins()
        best = None
        for _ in range(6 if far_from_current else 1):
            tx = self.rng.uniform(left, right)
            ty = self.rng.uniform(top, bottom)
            best = (tx, ty)
            if not far_from_current:
                break
            if math.hypot(tx - self.x, ty - self.y) > 0.35 * max(self.w, self.h):
                break
        if best is not None:
            self.target_x, self.target_y = best

    def respawn(self) -> None:
        left, top, right, bottom = self._margins()
        self.x = self.rng.uniform(left, right)
        self.y = self.rng.uniform(top, bottom)
        self.vx = self.rng.uniform(-0.15, 0.15) * max(1.0, self.w * 0.4)
        self.vy = self.rng.uniform(-0.15, 0.15) * max(1.0, self.h * 0.3)
        self._new_target()
        self.state = "active"
        self.state_timer = self.rng.uniform(1.2, 2.8)
        self.retarget_timer = self.rng.uniform(0.45, 1.0)
        self.trail = [(self.x, self.y)]
        self._trail_accum = 0.0

    def set_color(self, color: str) -> str:
        if color in LASER_COLORS:
            self.color = color
            self.style = LASER_STYLES[color]
        return self.color

    def resize(self, width: int, height: int) -> None:
        self.w = max(1, int(width))
        self.h = max(1, int(height))
        left, top, right, bottom = self._margins()
        self.x = max(left, min(right, self.x))
        self.y = max(top, min(bottom, self.y))
        self.target_x = max(left, min(right, self.target_x))
        self.target_y = max(top, min(bottom, self.target_y))
        self.trail = [(max(0.0, min(self.w - 1.0, tx)), max(0.0, min(self.h - 1.0, ty))) for tx, ty in self.trail]

    # -- motion --------------------------------------------------------------

    def update(self, dt: float) -> None:
        if not self.enabled or dt <= 0:
            return
        left, top, right, bottom = self._margins()
        max_vx = max(5.0, self.w * 0.46)
        max_vy = max(4.0, self.h * 0.34)

        self.state_timer -= dt
        self.retarget_timer -= dt

        if self.state == "pause":
            # Glide to a stop, then suddenly dart toward a new target.
            damp = max(0.0, 1.0 - min(1.0, dt * 7.0))
            self.vx *= damp
            self.vy *= damp
            if self.state_timer <= 0:
                self.state = "active"
                self._new_target(far_from_current=True)
                self.state_timer = self.rng.uniform(1.2, 3.0)
                self.retarget_timer = self.rng.uniform(0.55, 1.2)
                # A small kick gives the next acceleration a clear new direction.
                dx, dy = self.target_x - self.x, self.target_y - self.y
                dist = math.hypot(dx, dy) or 1.0
                self.vx += dx / dist * max_vx * 0.28
                self.vy += dy / dist * max_vy * 0.28
        else:
            if self.state_timer <= 0:
                self.state = "pause"
                self.state_timer = self.rng.uniform(0.25, 0.8)
            elif self.retarget_timer <= 0:
                if self.rng.random() < 0.5:
                    self._new_target(far_from_current=True)
                    # A sudden direction change: reverse or kick sideways.
                    self.vx = -self.vx * self.rng.uniform(0.4, 0.9) + self.rng.uniform(-1, 1) * max_vx * 0.2
                    self.vy = self.rng.uniform(-1, 1) * max_vy * 0.5
                self.retarget_timer = self.rng.uniform(0.55, 1.35)

        dx = self.target_x - self.x
        dy = self.target_y - self.y
        dist = math.hypot(dx, dy)
        if dist > 0.05 and self.state == "active":
            # Desired velocity falls off near the target, so turns are smooth.
            ease_x = min(1.0, max(0.28, dist / max(8.0, self.w * 0.28)))
            ease_y = min(1.0, max(0.28, dist / max(6.0, self.h * 0.28)))
            desired_vx = dx / dist * max_vx * ease_x
            desired_vy = dy / dist * max_vy * ease_y
        elif self.state == "pause":
            desired_vx = desired_vy = 0.0
        else:
            desired_vx = desired_vy = 0.0
            self._new_target()

        blend = min(1.0, dt * 4.2)
        self.vx += (desired_vx - self.vx) * blend
        self.vy += (desired_vy - self.vy) * blend
        # Hard safety clamp, separate from the smooth steering above.
        self.vx = max(-max_vx, min(max_vx, self.vx))
        self.vy = max(-max_vy, min(max_vy, self.vy))

        self.x += self.vx * dt
        self.y += self.vy * dt

        if self.x < left:
            self.x = float(left)
            self.vx = abs(self.vx)
            self._new_target()
        elif self.x > right:
            self.x = float(right)
            self.vx = -abs(self.vx)
            self._new_target()
        if self.y < top:
            self.y = float(top)
            self.vy = abs(self.vy)
            self._new_target()
        elif self.y > bottom:
            self.y = float(bottom)
            self.vy = -abs(self.vy)
            self._new_target()

        if self.state == "active" and dist < max(1.0, min(self.w, self.h) * 0.035):
            self._new_target()

        self._trail_accum += dt
        if self._trail_accum >= 0.035:
            self._trail_accum = 0.0
            self.trail.append((self.x, self.y))
            if len(self.trail) > 15:
                self.trail = self.trail[-15:]

    # -- drawing -------------------------------------------------------------

    def draw(self, frame: Frame) -> None:
        if not self.enabled:
            return
        style = self.style
        trail = self.trail
        count = len(trail)
        for i, (tx, ty) in enumerate(trail):
            age = i / max(1, count)
            if age > 0.78:
                glyph, trail_style = "·", DIM if style != RED else SKY
            elif age > 0.45:
                glyph, trail_style = "·", SKY
            else:
                glyph, trail_style = "•", style
            frame.put(int(round(tx)), int(round(ty)), glyph, trail_style)

        ix, iy = int(round(self.x)), int(round(self.y))
        # Soft plus-shaped glow, then the bright core.
        for gx, gy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
            frame.put(ix + gx, iy + gy, "·", style)
        for gx, gy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
            frame.put(ix + gx, iy + gy, ".", SKY)
        frame.put(ix, iy, "●", style)
        if not frame.ascii_only:
            frame.put(ix, iy, "●", style)


class LaserChaseChannel(BaseChannel):
    id = "laser"
    number = NUMBER
    name = NAME
    tagline = TAGLINE

    def _init_scene(self) -> None:
        self.laser_color = "blue"
        self.laser_enabled = True
        self.dot = LaserDot(self.w, self.h, color=self.laser_color, rng=self.rng, enabled=True)

    def _resize_scene(self) -> None:
        self.dot.resize(self.w, self.h)

    def _update_scene(self, dt: float) -> None:
        self.dot.enabled = self.laser_enabled
        self.dot.update(dt)

    def set_laser_color(self, color: str) -> str:
        self.laser_color = self.dot.set_color(color)
        return self.laser_color

    def toggle_laser(self) -> bool:
        self.laser_enabled = not self.laser_enabled
        self.dot.enabled = self.laser_enabled
        if self.laser_enabled and not self.dot.trail:
            self.dot.respawn()
        return self.laser_enabled

    def _draw_background(self, frame: Frame) -> None:
        w, h = frame.w, frame.h
        cx, cy = w / 2.0, h / 2.0
        base = max(6.0, min(w, h) * 0.9)
        for gy in range(2, h, 3):
            for gx in range(2 + (gy // 3 % 2) * 2, w, 4):
                frame.put(gx, gy, "·", DIM)
        # Slow concentric dotted rings: a calm play area behind the dot.
        for ring in range(3):
            radius = base * (0.18 + ring * 0.13)
            if radius <= 2:
                continue
            points = max(12, int(radius * 3.0))
            wobble = 1.0 + 0.025 * math.sin(self.time * 1.3 + ring * 1.7)
            for i in range(points):
                angle = (i / points) * math.tau + self.time * (0.08 if ring % 2 == 0 else -0.06)
                px = cx + math.cos(angle) * radius * wobble * 1.7
                py = cy + math.sin(angle) * radius * wobble
                glyph = "·" if i % 3 else "•"
                frame.put(int(round(px)), int(round(py)), glyph, BLUE if ring == 0 else DIM)
        # Corner brackets.
        for bx, by, sx, sy in ((1, 1, 1, 1), (w - 2, 1, -1, 1), (1, h - 2, 1, -1), (w - 2, h - 2, -1, -1)):
            frame.put(bx, by, "+", SKY)
            frame.put(bx + sx, by, "─", DIM)
            frame.put(bx, by + sy, "│", DIM)

        # A small "chase target" that orbits slowly for visual interest.
        orbit = 3 if min(w, h) > 12 else 2
        angle = self.time * 0.5
        ox = int(round(cx + math.cos(angle) * (w * 0.18)))
        oy = int(round(cy + math.sin(angle) * (h * 0.18)))
        frame.put(ox, oy, "◇", CYAN)
        frame.put(ox - 1, oy, "─", DIM)
        frame.put(ox + 1, oy, "─", DIM)

    def _draw_scene(self, frame: Frame) -> None:
        # The dot is drawn by draw() after extras so it is always on top.
        self._draw_background(frame)

    def draw(self, frame: Frame) -> None:
        self._draw_background(frame)
        self.extras.draw(frame)
        self.dot.enabled = self.laser_enabled
        self.dot.draw(frame)


def create(
    width: int,
    height: int,
    ascii_only: bool = False,
    rng: Optional[random.Random] = None,
    ui_visible: bool = True,
) -> LaserChaseChannel:
    return LaserChaseChannel(width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible)

"""Channel 13: Mouse Maze.

A procedurally generated, always-solvable maze.  Autonomous mice use breadth
first search to find the shortest route to each piece of cheese, collect it,
and then hunt the next one.  The layout is randomized and regenerates slowly
over time.
"""

from __future__ import annotations

import math
import random
from collections import deque
from typing import Any, Deque, Dict, List, Optional, Set, Tuple

from engine import (
    BaseChannel,
    Frame,
    BLUE,
    CYAN,
    DEFAULT,
    DIM,
    GREEN,
    PINK,
    SKY,
    WHITE,
    YELLOW,
)

NAME = "Mouse Maze"
NUMBER = 13
TAGLINE = "Solvable procedural mazes, autonomous mice, cheese runs, and new layouts."


def generate_maze(cells_w: int, cells_h: int, rng: random.Random) -> List[List[bool]]:
    """Return a perfect maze grid (True = wall, False = passage).

    Cells live at odd grid coordinates.  A randomized depth-first search
    carves every cell, so every passage is reachable from every other one.
    """
    cw = max(1, int(cells_w))
    ch = max(1, int(cells_h))
    gw, gh = cw * 2 + 1, ch * 2 + 1
    grid: List[List[bool]] = [[True] * gw for _ in range(gh)]
    start = (1, 1)
    grid[1][1] = False
    visited: Set[Tuple[int, int]] = {(0, 0)}
    stack: List[Tuple[int, int]] = [(0, 0)]
    while stack:
        cx, cy = stack[-1]
        neighbors = [
            (cx + dx, cy + dy)
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))
            if 0 <= cx + dx < cw and 0 <= cy + dy < ch and (cx + dx, cy + dy) not in visited
        ]
        if not neighbors:
            stack.pop()
            continue
        nx, ny = rng.choice(neighbors)
        visited.add((nx, ny))
        grid[ny * 2 + 1][nx * 2 + 1] = False
        grid[cy + ny + 1][cx + nx + 1] = False
        stack.append((nx, ny))
    return grid


def bfs_path(grid: List[List[bool]], start: Tuple[int, int], goal: Tuple[int, int]) -> Optional[List[Tuple[int, int]]]:
    """Shortest path between two grid cells, or None when unreachable."""
    rows = len(grid)
    cols = len(grid[0]) if rows else 0
    if not (0 <= start[0] < rows and 0 <= start[1] < cols) or not (0 <= goal[0] < rows and 0 <= goal[1] < cols):
        return None
    if grid[start[0]][start[1]] or grid[goal[0]][goal[1]]:
        return None
    prev: Dict[Tuple[int, int], Optional[Tuple[int, int]]] = {start: None}
    queue: Deque[Tuple[int, int]] = deque([start])
    found = False
    while queue:
        cur = queue.popleft()
        if cur == goal:
            found = True
            break
        r, c = cur
        for dr, dc in ((0, -1), (0, 1), (-1, 0), (1, 0)):
            nr, nc = r + dr, c + dc
            if 0 <= nr < rows and 0 <= nc < cols and not grid[nr][nc] and (nr, nc) not in prev:
                prev[(nr, nc)] = cur
                queue.append((nr, nc))
    if not found:
        return None
    path: List[Tuple[int, int]] = []
    node: Optional[Tuple[int, int]] = goal
    while node is not None:
        path.append(node)
        node = prev[node]
    path.reverse()
    return path


def _passage_cells(grid: List[List[bool]]) -> List[Tuple[int, int]]:
    cells = []
    for r in range(1, len(grid), 2):
        for c in range(1, len(grid[0]), 2):
            if not grid[r][c]:
                cells.append((r, c))
    return cells


class MazeMouse:
    def __init__(self, ch: "MazeChannel", cell: Tuple[int, int], index: int) -> None:
        self.ch = ch
        self.cell = cell
        self.x = float(cell[1])
        self.y = float(cell[0])
        self.path: List[Tuple[int, int]] = []
        self.segment = 0
        self.progress = 0.0
        self.facing = 1
        self.speed = ch.rng.uniform(5.5, 7.8)
        self.style = (WHITE, YELLOW, CYAN, PINK)[index % 4]
        self.goal: Optional[Tuple[int, int]] = None
        self.age = ch.rng.uniform(0.0, 4.0)

    def replan(self, cheese_cells: List[Tuple[int, int]]) -> None:
        if not cheese_cells:
            self.path = []
            self.goal = None
            return
        best_path: Optional[List[Tuple[int, int]]] = None
        for target in cheese_cells:
            if target == self.cell:
                candidate = [self.cell]
            else:
                candidate = bfs_path(self.ch.grid, self.cell, target)
            if candidate is None:
                continue
            if best_path is None or len(candidate) < len(best_path):
                best_path = candidate
        self.path = best_path or []
        self.goal = self.path[-1] if self.path else None
        self.segment = 0
        self.progress = 0.0

    def update(self, dt: float) -> None:
        self.age += dt
        if not self.path:
            self.replan([tuple(c) for c in self.ch.cheeses])
            if not self.path:
                return
        remaining = self.speed * dt
        while remaining > 0 and self.path:
            if self.segment >= len(self.path) - 1:
                self.cell = self.path[-1]
                self.x = float(self.cell[1])
                self.y = float(self.cell[0])
                # Arrived: collect the cheese at this cell.
                if tuple(self.cell) in [tuple(c) for c in self.ch.cheeses]:
                    self.ch._collect(tuple(self.cell), self)
                break
            a = self.path[self.segment]
            b = self.path[self.segment + 1]
            if b[1] > a[1]:
                self.facing = 1
            elif b[1] < a[1]:
                self.facing = -1
            self.progress += remaining
            remaining = 0.0
            if self.progress >= 1.0:
                self.progress -= 1.0
                self.segment += 1
                self.cell = b
                self.x = float(b[1])
                self.y = float(b[0])
            else:
                self.x = a[1] + (b[1] - a[1]) * self.progress
                self.y = a[0] + (b[0] - a[0]) * self.progress
                break
        if not self.path or self.segment >= len(self.path) - 1:
            # On a cheese cell or path ended: ask for a fresh route if needed.
            if self.path and self.segment >= len(self.path) - 1 and tuple(self.path[-1]) not in [tuple(c) for c in self.ch.cheeses]:
                self.replan([tuple(c) for c in self.ch.cheeses])

    def draw(self, frame: Frame, ox: int, oy: int) -> None:
        sx = ox + int(round(self.x * 2.0))
        sy = oy + int(round(self.y))
        body_style = self.style
        if self.facing >= 0:
            frame.put(sx, sy, "o", body_style)
            frame.put(sx + 1, sy, ">", WHITE)
            frame.put(sx - 1, sy, "~", body_style)
            frame.put(sx, sy - 1, "·", body_style)
        else:
            frame.put(sx, sy, "o", body_style)
            frame.put(sx - 1, sy, "<", WHITE)
            frame.put(sx + 1, sy, "~", body_style)
            frame.put(sx, sy - 1, "·", body_style)


class MazeChannel(BaseChannel):
    id = "maze"
    number = NUMBER
    name = NAME
    tagline = TAGLINE

    def _init_scene(self) -> None:
        self.grid: List[List[bool]] = []
        self.cells_w = 4
        self.cells_h = 3
        self.mice: List[MazeMouse] = []
        self.cheeses: List[Tuple[int, int]] = []
        self.flashes: List[Dict[str, Any]] = []
        self.score = 0
        self.collected = 0
        self.layouts_generated = 0
        self.layout_timer = self.rng.uniform(38.0, 60.0)
        self._maze_cache: Optional[Frame] = None
        self._maze_cache_key: Optional[Tuple[int, int, bool]] = None
        self._build_maze(initial=True)

    # -- maze construction ---------------------------------------------------

    def _play_area(self) -> Tuple[int, int, int, int]:
        """Return (left, top, avail_w, avail_h) inside the shared viewport."""
        vp = self.viewport
        w, h = vp.width, vp.height
        left = 2 if w >= 8 else 0
        right = left
        if h >= 12:
            top, bottom = 3, 2
        elif h >= 10:
            top, bottom = 2, 2
        else:
            top = 1 if h >= 6 else 0
            bottom = 1 if h >= 2 else 0
        avail_w = max(1, w - left - right)
        avail_h = max(1, h - top - bottom)
        return left, top, avail_w, avail_h

    def _cell_dims(self) -> Tuple[int, int]:
        w, h = self.w, self.h
        if w < 12 or h < 8:
            return 1, 1
        _left, _top, avail_w, avail_h = self._play_area()
        # One logical cell takes 4 screen columns and 2 rows (including walls).
        cw = max(1, min(120, (avail_w - 2) // 4))
        ch = max(1, min(60, (avail_h - 1) // 2))
        return cw, ch

    def maze_rows(self) -> List[str]:
        return ["".join("#" if wall else " " for wall in row) for row in self.grid]

    def is_solvable(self, start: Optional[Tuple[int, int]] = None, goal: Optional[Tuple[int, int]] = None) -> bool:
        cells = _passage_cells(self.grid)
        if not cells:
            return False
        if start is None:
            start = cells[0]
        if goal is None:
            goal = cells[-1]
        return bfs_path(self.grid, start, goal) is not None

    def regenerate(self) -> None:
        self._build_maze(initial=False)

    def _build_maze(self, initial: bool) -> None:
        cw, ch = self._cell_dims()
        self.cells_w, self.cells_h = cw, ch
        self._maze_cache = None
        self._maze_cache_key = None
        self.grid = generate_maze(cw, ch, self.rng)
        self.layouts_generated += 1
        cells = _passage_cells(self.grid)
        self.cheeses = []
        self.flashes = []
        self.score = 0
        self.layout_timer = self.rng.uniform(38.0, 60.0)

        # Start the mice at different corners, then send them toward cheese.
        starts = [cells[0], cells[-1], cells[len(cells) // 2]]
        mouse_count = max(1, min(3, self.w // 50 + 1))
        self.mice = [MazeMouse(self, starts[i % len(starts)], i) for i in range(mouse_count)]
        occupied = {tuple(m.cell) for m in self.mice}
        for _ in range(max(1, min(2, self.w // 70 + 1))):
            cheese = self._pick_cheese_cell(occupied)
            if cheese is not None:
                self.cheeses.append(cheese)
                occupied.add(cheese)
        for mouse in self.mice:
            mouse.replan([tuple(c) for c in self.cheeses])

    def _pick_cheese_cell(self, avoid: Set[Tuple[int, int]]) -> Optional[Tuple[int, int]]:
        cells = [c for c in _passage_cells(self.grid) if c not in avoid]
        if not cells:
            cells = _passage_cells(self.grid)
        if not cells:
            return None
        mouse_cells = [(int(round(m.y)), int(round(m.x))) for m in self.mice]
        far = [c for c in cells if any(abs(c[0] - mr) + abs(c[1] - mc) >= 4 for mr, mc in mouse_cells)]
        return self.rng.choice(far or cells)

    def _collect(self, cell: Tuple[int, int], mouse: MazeMouse) -> None:
        if cell not in self.cheeses:
            return
        self.cheeses.remove(cell)
        self.score += 1
        self.collected += 1
        self.flashes.append({"x": cell[1], "y": cell[0], "age": 0.0, "style": YELLOW})
        occupied = {tuple(m.cell) for m in self.mice} | set(self.cheeses)
        fresh = self._pick_cheese_cell(occupied)
        if fresh is not None:
            self.cheeses.append(fresh)
        for m in self.mice:
            m.replan([tuple(c) for c in self.cheeses])

    # -- hooks ---------------------------------------------------------------

    def _resize_scene(self) -> None:
        self._maze_cache = None
        self._maze_cache_key = None
        cw, ch = self._cell_dims()
        if cw != self.cells_w or ch != self.cells_h or not self.grid:
            self._build_maze(initial=False)
        else:
            self.extras.resize()

    def _update_scene(self, dt: float) -> None:
        for mouse in self.mice:
            mouse.update(dt)
        for flash in self.flashes:
            flash["age"] += dt
        self.flashes = [f for f in self.flashes if f["age"] < 0.7]
        self.layout_timer -= dt
        if self.layout_timer <= 0 and self.w >= 24 and self.h >= 12:
            self.regenerate()

    def _maze_origin(self) -> Tuple[int, int]:
        gw = len(self.grid[0]) if self.grid else 0
        gh = len(self.grid)
        pixel_w = gw * 2
        left, top, avail_w, avail_h = self._play_area()
        ox = left + max(0, (avail_w - pixel_w) // 2)
        oy = top + max(0, (avail_h - gh) // 2)
        ox = max(0, min(ox, self.w - pixel_w)) if self.w >= pixel_w else 0
        oy = max(0, min(oy, self.h - gh)) if self.h >= gh else 0
        return ox, oy

    def _draw_maze(self, frame: Frame) -> None:
        key = (frame.w, frame.h, bool(frame.ascii_only))
        if self._maze_cache is None or self._maze_cache_key != key:
            cache = Frame(frame.w, frame.h, ascii_only=frame.ascii_only)
            self._draw_maze_walls(cache)
            self._maze_cache = cache
            self._maze_cache_key = key
        frame.blit_from(self._maze_cache)

    def _draw_maze_walls(self, frame: Frame) -> None:
        ox, oy = self._maze_origin()
        for r, row in enumerate(self.grid):
            y = oy + r
            for c, wall in enumerate(row):
                x = ox + 2 * c
                if wall:
                    edge = r in (0, len(self.grid) - 1) or c in (0, len(row) - 1)
                    style = BLUE if edge else (SKY if (r + c) % 7 == 0 else DIM)
                    glyph = "█" if edge or (r + c) % 3 else "▓"
                    frame.put(x, y, glyph, style)
                    frame.put(x + 1, y, glyph, style)
                else:
                    frame.put(x, y, " ", DEFAULT)
                    frame.put(x + 1, y, " ", DEFAULT)
        # Subtle floor crumbs.
        for r in range(1, len(self.grid), 4):
            for c in range(1, len(self.grid[0]), 6):
                if not self.grid[r][c]:
                    frame.put(ox + 2 * c + 1, oy + r, "·", DIM)

    def _draw_scene(self, frame: Frame) -> None:
        if not self.grid:
            return
        ox, oy = self._maze_origin()
        frame.fill(0, 0, frame.w, frame.h, " ", DEFAULT)
        self._draw_maze(frame)
        # Cheese wheels.
        for cell in self.cheeses:
            r, c = cell
            x = ox + 2 * c
            y = oy + r
            pulse = math.sin(self.time * 3.0 + c) > 0.1
            frame.put(x + 1, y, "◆" if pulse else "◇", YELLOW)
            frame.put(x, y, "(", YELLOW)
            frame.put(x + 1, y - 1 if y - 1 >= 0 else y, "·", YELLOW)
        for mouse in self.mice:
            mouse.draw(frame, ox, oy)
        for flash in self.flashes:
            age = flash["age"]
            r, c = flash["y"], flash["x"]
            x = ox + 2 * c
            y = oy + r
            radius = int(age * 10) + 1
            for dx, dy in ((radius, 0), (-radius, 0), (0, radius), (0, -radius)):
                frame.put(x + dx, y + dy, "·" if age < 0.4 else " ", flash["style"] if age < 0.35 else DIM)
            if age < 0.25:
                frame.put(x, y, "*", WHITE)
        if self.ui_visible and self.w >= 34 and self.h >= 10:
            vp = frame.viewport
            label = f" CHEESE {self.score:02d}  MAZE {self.layouts_generated:02d} "
            label_y = 2 if self.h >= 12 else 1
            show_timer = self.h >= 12 and self.w >= 52
            label_w = min(30, self.w - 4 - (18 if show_timer else 0))
            frame.text(2, label_y, label, YELLOW, max_width=max(1, label_w))
            if show_timer:
                timer = max(0, int(round(self.layout_timer)))
                timer_text = f"NEW MAZE {timer:02d}s"
                frame.text(vp.width - len(timer_text) - 2, label_y, timer_text, SKY, max_width=len(timer_text))


def create(
    width: int,
    height: int,
    ascii_only: bool = False,
    rng: Optional[random.Random] = None,
    ui_visible: bool = True,
) -> MazeChannel:
    return MazeChannel(width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible)

"""Core engine for MattFlix: frame buffer, curses renderer, channels, shuffle.

The renderer is double-buffered twice over: every scene draws into a
:class:`Frame` (our own buffer), then :class:`CursesRenderer` copies that frame
to curses' virtual screen with ``noutrefresh`` and shows it with ``doupdate``.
Nothing touches the physical terminal until the complete frame is ready.
"""

from __future__ import annotations

import curses
import fcntl
import math
import os
import random
import struct
import termios
import time
import unicodedata
from typing import Any, Dict, List, Optional, Sequence, Tuple

from theme import ansi_color

from sprites import (
    ASCII_FALLBACK,
    BLUE,
    BROWN,
    CYAN,
    INFO_BG,
    INFO_DIM,
    INFO_GOLD,
    INFO_HIGHLIGHT,
    INFO_WHITE,
    DEFAULT,
    DIM,
    GREEN,
    MAGENTA,
    ORANGE,
    PINK,
    RED,
    SKY,
    STYLE_COUNT,
    WHITE,
    YELLOW,
    NAVY,
    NAVY_GOLD,
    NAVY_CYAN,
    NAVY_DIM,
    NAVY_RED,
    GUIDE,
    GUIDE_GOLD,
    GUIDE_CYAN,
    GUIDE_DIM,
    GUIDE_RED,
    SELECT_BAR,
    ascii_char,
    draw_ant,
    draw_beetle,
    draw_bird,
    draw_butterfly,
    draw_cat,
    draw_fish,
    draw_mouse,
    draw_spider,
    draw_ufo,
    draw_duck,
    draw_nyan_cat,
)

__all__ = [
    "ASCII_FALLBACK", "BLUE", "BROWN", "CYAN", "DEFAULT", "DIM", "GREEN",
    "INFO_BG", "INFO_DIM", "INFO_GOLD", "INFO_HIGHLIGHT", "INFO_WHITE",
    "MAGENTA", "ORANGE", "PINK", "RED", "SKY", "STYLE_COUNT", "WHITE", "YELLOW",
    "NAVY", "NAVY_GOLD", "NAVY_CYAN", "NAVY_DIM", "NAVY_RED", "SELECT_BAR",
    "GUIDE", "GUIDE_GOLD", "GUIDE_CYAN", "GUIDE_DIM", "GUIDE_RED",
    "GUIDE_BACKGROUND_STYLES", "PLAYBACK_STYLE_FALLBACK", "style_background",
    "EASTER_EGG_CHANNEL_KEYS",
    "Frame", "Viewport", "FramePacer", "CursesRenderer", "HeadlessRenderer", "BaseChannel", "ExtraLayer",
    "EasterEggLayer", "ShowController", "LASER_COLORS", "LASER_STYLES", "JOKES",
    "display_width", "glyph_width", "terminal_winsize",
]

# The Midnight design system owns all style specifications.  Every style uses
# Obsidian black as its base background; only the Amber selection bars use a
# non-black background (black text on Amber).  Blue is never a base background.
from theme import STYLE_SPECS, style_background, style_foreground_token, style_token, style_hex  # noqa: E402

# Historical guide style names remain for compatibility.  They now paint the
# same Midnight Obsidian surface as every other screen.
GUIDE_BACKGROUND_STYLES = frozenset({GUIDE, GUIDE_GOLD, GUIDE_CYAN, GUIDE_DIM, GUIDE_RED})
# Guide styles still map to their playback equivalents during transitions so
# stale guide styles never cross a transition boundary.
PLAYBACK_STYLE_FALLBACK: Dict[int, int] = {
    GUIDE: DEFAULT,
    GUIDE_GOLD: YELLOW,
    GUIDE_CYAN: CYAN,
    GUIDE_DIM: DIM,
    GUIDE_RED: RED,
}

LASER_COLORS = ("blue", "yellow", "white", "red")
LASER_STYLES = {"blue": BLUE, "yellow": YELLOW, "white": WHITE, "red": RED}

# Playful, manually triggered Easter eggs belong only on the cat-entertainment
# and arcade channels.  Ambient, fireplace, story, news, VulnWatch and utility
# channels never display them.
EASTER_EGG_CHANNEL_KEYS = frozenset({
    "mice", "aquarium", "birds", "bugs", "laser", "winter", "city",
    "farm", "maze", "haunted", "dinosaur", "duckpond", "arcade",
})

JOKES = (
    "the red dot got away. Again. Nobody knows where it went.",
    "the cat slept through the whole chase. Again.",
    "the fish won hide and seek. The cat is still looking.",
    "the mouse took the last piece of cheese. Twice.",
    "a bird stole the show, and then politely dropped a feather.",
    "the laser dot led everyone in a circle. It worked.",
    "the crab refused to answer questions about the bubbles.",
    "the cat found a box. The box won.",
    "the snowman was not available for comment.",
    "the mice formed a committee and adjourned for snacks.",
    "the parrot repeated the punchline better than the comedian.",
    "the anglerfish swore the light bulb was always on.",
    "the tractor took the scenic route around the barn. Twice.",
    "the maze mice filed a complaint about the cheese placement.",
    "the friendly ghost waved. The cat waved back.",
    "the volcano sneezed ash on the stegosaurus.",
    "the ducklings formed a very orderly queue.",
    "the arcade cat set a new high score and took a nap.",
)


# ---------------------------------------------------------------------------
# Viewport, text width, and terminal geometry
# ---------------------------------------------------------------------------


def glyph_width(ch: str) -> int:
    """Return terminal cells used by one glyph (0, 1, or 2)."""
    if not ch:
        return 0
    if ord(ch[0]) < 128:
        return 1
    if unicodedata.combining(ch):
        return 0
    return 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1


def display_width(text: Any) -> int:
    """Display width of a string in terminal cells."""
    return sum(glyph_width(ch) for ch in str(text))


def single_cell_glyph(ch: str, ascii_only: bool = False) -> str:
    """Map a glyph to exactly one terminal cell."""
    if not ch:
        return " "
    c = ch[0]
    code = ord(c)
    if code < 32 or code == 127:
        return " "
    # Fast path: every printable ASCII character is already one cell wide.
    if code < 128:
        return c
    if ascii_only or glyph_width(c) != 1:
        if ord(c) >= 128:
            mapped = ascii_char(c)
            if mapped and glyph_width(mapped) == 1:
                return mapped
            return "?"
        return c if glyph_width(c) == 1 else "?"
    return c


class Viewport:
    """The single authoritative drawing rectangle shared by every screen.

    Width and height always describe the visible terminal cells.  All layout
    code should use these helpers instead of fixed pixel/cell constants so the
    logo, menu, guide, HUD and channels stay inside the same bounds at any size.
    """

    __slots__ = ("width", "height")

    def __init__(self, width: int, height: int) -> None:
        self.width = max(1, int(width))
        self.height = max(1, int(height))

    @property
    def w(self) -> int:
        return self.width

    @property
    def h(self) -> int:
        return self.height

    def bounds(self) -> Tuple[int, int, int, int]:
        return (0, 0, self.width, self.height)

    def contains(self, x: int, y: int) -> bool:
        return 0 <= int(x) < self.width and 0 <= int(y) < self.height

    def clamp(self, x: int, y: int) -> Tuple[int, int]:
        return (max(0, min(self.width - 1, int(x))), max(0, min(self.height - 1, int(y))))

    def center_x(self, content_width: int) -> int:
        return max(0, (self.width - max(0, int(content_width))) // 2)

    def center_y(self, content_height: int) -> int:
        return max(0, (self.height - max(0, int(content_height))) // 2)

    def fit(self, width: int, height: int, min_width: int = 1, min_height: int = 1) -> Tuple[int, int]:
        return (
            max(min_width, min(self.width, int(width))),
            max(min_height, min(self.height, int(height))),
        )

    def inset(self, left: int = 0, top: int = 0, right: int = 0, bottom: int = 0) -> "Viewport":
        return Viewport(max(1, self.width - left - right), max(1, self.height - top - bottom))

    def clamp_rect(self, x: int, y: int, width: int, height: int) -> Tuple[int, int, int, int]:
        """Clamp a rectangle so it lies fully inside this viewport."""
        w = max(0, min(self.width, int(width)))
        h = max(0, min(self.height, int(height)))
        x = max(0, min(self.width - w, int(x)))
        y = max(0, min(self.height - h, int(y)))
        return (x, y, w, h)


def _query_fd_winsize(fd: int) -> Optional[Tuple[int, int]]:
    try:
        raw = fcntl.ioctl(fd, termios.TIOCGWINSZ, b"\0" * 8)
        rows, cols, _xpix, _ypix = struct.unpack("HHHH", raw)
        if rows > 0 and cols > 0:
            return (int(cols), int(rows))
    except (OSError, ValueError, struct.error):
        pass
    return None


def terminal_winsize(fds: Sequence[int] = (0, 1, 2)) -> Optional[Tuple[int, int]]:
    """Kernel TIOCGWINSZ size as (width, height), or None for non-TTYs."""
    for fd in fds:
        try:
            if not os.isatty(fd):
                continue
        except OSError:
            continue
        size = _query_fd_winsize(fd)
        if size is not None:
            return size
    return None


class FramePacer:
    """Monotonic frame scheduler with sleep and dropped-frame accounting."""

    def __init__(self, fps: float = 30.0, time_fn: Any = time.monotonic, sleep_fn: Any = time.sleep) -> None:
        self.time_fn = time_fn
        self.sleep_fn = sleep_fn
        self.fps = 30.0
        self.period = 1.0 / 30.0
        self.frames = 0
        self.dropped = 0
        self.max_gap = 0.0
        self._last_frame: Optional[float] = None
        self._start = self.time_fn()
        self._next_tick = self._start
        self.set_fps(fps, reset=False)

    def set_fps(self, fps: float, reset: bool = True) -> None:
        try:
            value = float(fps)
        except (TypeError, ValueError):
            value = 30.0
        self.fps = max(1.0, min(60.0, value))
        self.period = 1.0 / self.fps
        if reset:
            now = self.time_fn()
            self._next_tick = now
            self._last_frame = None

    @property
    def elapsed(self) -> float:
        return max(0.0, self.time_fn() - self._start)

    @property
    def actual_fps(self) -> float:
        elapsed = self.elapsed
        return (self.frames / elapsed) if elapsed > 0.001 else 0.0

    def wait(self) -> float:
        """Sleep until the next deadline and return the observed frame gap."""
        now = self.time_fn()
        if self.frames == 0 and self._last_frame is None and self._next_tick <= now:
            # Schedule the first interval from the end of the first frame so
            # the first frame is not mis-counted as dropped.
            self._next_tick = now + self.period
        wait = self._next_tick - now
        if wait > 0:
            self.sleep_fn(wait)
            now = self.time_fn()
        else:
            self.dropped += 1
        gap = 0.0 if self._last_frame is None else max(0.0, now - self._last_frame)
        if gap > self.max_gap:
            self.max_gap = gap
        self._last_frame = now
        self.frames += 1
        self._next_tick += self.period
        if self._next_tick < now - 1e-9:
            missed = int((now - self._next_tick) // self.period) + 1
            self.dropped += missed
            self._next_tick += missed * self.period
        return gap

    def reset_counters(self) -> None:
        self.frames = 0
        self.dropped = 0
        self.max_gap = 0.0
        self._start = self.time_fn()
        self._next_tick = self._start
        self._last_frame = None


# Sentinel so the first present() always applies the explicit playback black
# background instead of inheriting an old terminal/guide background.
_UNSET_BG = object()


# ---------------------------------------------------------------------------
# Frame buffer
# ---------------------------------------------------------------------------


class Frame:
    """A grid of single-width glyphs, each with a style ID."""

    __slots__ = ("w", "h", "ascii_only", "chars", "styles", "bg_style")

    def __init__(self, w: int, h: int, ascii_only: bool = False) -> None:
        self.w = max(1, int(w))
        self.h = max(1, int(h))
        self.ascii_only = bool(ascii_only)
        size = self.w * self.h
        self.chars: List[str] = [" "] * size
        self.styles: List[int] = [DEFAULT] * size
        # Optional full-screen background style.  None means the Midnight
        # default: explicit Obsidian terminal black.  The curses renderer
        # applies it via bkgd(), because curses otherwise skips blank cells and
        # the background colour never paints.  The guide uses GUIDE, which is
        # also Obsidian black in the Midnight theme.
        self.bg_style: Optional[int] = None

    @property
    def viewport(self) -> Viewport:
        return Viewport(self.w, self.h)

    def copy(self) -> "Frame":
        other = Frame(self.w, self.h, self.ascii_only)
        other.chars = self.chars.copy()
        other.styles = self.styles.copy()
        other.bg_style = self.bg_style
        return other

    def blit_from(self, src: "Frame") -> None:
        """Copy a cached layer with the same dimensions into this frame."""
        if src.w == self.w and src.h == self.h:
            self.chars[:] = src.chars
            self.styles[:] = src.styles

    def clear(self, style: int = DEFAULT) -> None:
        self.chars[:] = [" "] * (self.w * self.h)
        self.styles[:] = [int(style)] * (self.w * self.h)
        self.bg_style = None

    def _glyph(self, ch: Any) -> str:
        if ch is None:
            return " "
        text = str(ch)
        if not text:
            return " "
        return single_cell_glyph(text[0], self.ascii_only)

    def put(self, x: Any, y: Any, ch: Any, style: int = DEFAULT) -> None:
        """Put one glyph.  Positions outside the frame are ignored."""
        xi = int(round(float(x)))
        yi = int(round(float(y)))
        if xi < 0 or yi < 0 or xi >= self.w or yi >= self.h:
            return
        glyph = self._glyph(ch)
        idx = yi * self.w + xi
        self.chars[idx] = glyph
        self.styles[idx] = int(style)

    def text(self, x: Any, y: Any, text: Any, style: int = DEFAULT, max_width: Optional[int] = None) -> int:
        """Draw one line of text.  Returns the column after the last glyph."""
        yi = int(round(float(y)))
        xi = int(round(float(x)))
        if yi < 0 or yi >= self.h or not text:
            return xi
        limit = self.w if max_width is None else min(self.w, xi + max(0, int(max_width)))
        for ch in str(text):
            if ch in "\r\n":
                break
            glyph = self._glyph(ch)
            if not glyph or glyph == " ":
                if xi >= limit:
                    break
                if xi >= 0:
                    self.put(xi, yi, " ", style)
                xi += 1
                continue
            if xi >= limit:
                break
            if xi >= 0:
                self.put(xi, yi, glyph, style)
            xi += 1
        return xi

    def text_width(self, text: Any, max_width: Optional[int] = None) -> int:
        width = display_width(str(text))
        if max_width is None:
            return min(self.w, width)
        return min(self.w, max(0, int(max_width)), width)

    def text_center(self, y: Any, text: Any, style: int = DEFAULT, max_width: Optional[int] = None) -> int:
        """Draw text centred in the frame (or in ``max_width`` columns)."""
        avail = self.w if max_width is None else max(0, min(self.w, int(max_width)))
        clean = str(text)[:avail]
        if not clean:
            return -1
        clean_w = display_width(clean)
        return self.text(max(0, (self.w - clean_w) // 2), y, clean, style)

    def text_right(self, x_right: Any, y: Any, text: Any, style: int = DEFAULT) -> int:
        s = str(text)
        return self.text(int(x_right) - display_width(s) + 1, y, s, style)

    def hline(self, y: Any, x1: Any, x2: Any, ch: Any = "─", style: int = DEFAULT) -> None:
        yi = int(round(float(y)))
        if yi < 0 or yi >= self.h:
            return
        a = max(0, int(round(float(x1))))
        b = min(self.w - 1, int(round(float(x2))))
        if a > b:
            return
        glyph = self._glyph(ch)
        base = yi * self.w
        for x in range(a, b + 1):
            self.chars[base + x] = glyph
            self.styles[base + x] = int(style)

    def vline(self, x: Any, y1: Any, y2: Any, ch: Any = "│", style: int = DEFAULT) -> None:
        xi = int(round(float(x)))
        if xi < 0 or xi >= self.w:
            return
        a = max(0, int(round(float(y1))))
        b = min(self.h - 1, int(round(float(y2))))
        if a > b:
            return
        glyph = self._glyph(ch)
        for y in range(a, b + 1):
            idx = y * self.w + xi
            self.chars[idx] = glyph
            self.styles[idx] = int(style)

    def fill(self, x: Any, y: Any, width: Any, height: Any, ch: Any = " ", style: int = DEFAULT) -> None:
        x0 = max(0, int(round(float(x))))
        y0 = max(0, int(round(float(y))))
        x1 = min(self.w, x0 + max(0, int(width)))
        y1 = min(self.h, y0 + max(0, int(height)))
        if x0 >= x1 or y0 >= y1:
            return
        glyph = self._glyph(ch)
        for yy in range(y0, y1):
            base = yy * self.w
            for xx in range(x0, x1):
                self.chars[base + xx] = glyph
                self.styles[base + xx] = int(style)

    def box(self, x: Any, y: Any, width: Any, height: Any, style: int = BLUE, double: bool = False) -> None:
        """Draw a rectangle border with its top-left corner at (x, y)."""
        x0, y0, w, h = int(x), int(y), int(width), int(height)
        if w <= 0 or h <= 0:
            return
        if double:
            tl, tr, bl, br, hz, vt = "╔", "╗", "╚", "╝", "═", "║"
        else:
            tl, tr, bl, br, hz, vt = "┌", "┐", "└", "┘", "─", "│"
        if w == 1 and h == 1:
            self.put(x0, y0, tl, style)
            return
        if w == 1:
            self.vline(x0, y0, y0 + h - 1, vt, style)
            return
        if h == 1:
            self.hline(y0, x0, x0 + w - 1, hz, style)
            return
        self.hline(y0, x0 + 1, x0 + w - 2, hz, style)
        self.hline(y0 + h - 1, x0 + 1, x0 + w - 2, hz, style)
        self.vline(x0, y0 + 1, y0 + h - 2, vt, style)
        self.vline(x0 + w - 1, y0 + 1, y0 + h - 2, vt, style)
        self.put(x0, y0, tl, style)
        self.put(x0 + w - 1, y0, tr, style)
        self.put(x0, y0 + h - 1, bl, style)
        self.put(x0 + w - 1, y0 + h - 1, br, style)

    def row_text(self, y: int) -> str:
        if y < 0 or y >= self.h:
            return ""
        return "".join(self.chars[y * self.w:(y + 1) * self.w])

    def to_text(self) -> str:
        return "\n".join(self.row_text(y).rstrip() for y in range(self.h))

    def nonblank(self) -> int:
        return sum(1 for ch in self.chars if ch != " ")

    def style_counts(self) -> Dict[int, int]:
        counts: Dict[int, int] = {}
        for style in self.styles:
            if style != DEFAULT:
                counts[style] = counts.get(style, 0) + 1
        return counts


# ---------------------------------------------------------------------------
# Renderers
# ---------------------------------------------------------------------------


class CursesRenderer:
    """Curses backend with an explicit frame buffer and colour-safe styles."""

    def __init__(self, stdscr: Any, ascii_only: bool = False, color: bool = True) -> None:
        self.stdscr = stdscr
        self.ascii_only = bool(ascii_only)
        self.colors = False
        self.attrs: Dict[int, int] = {i: 0 for i in range(STYLE_COUNT)}
        self.w = 0
        self.h = 0
        self.curses_w = 0
        self.curses_h = 0
        self.kernel_w = 0
        self.kernel_h = 0
        self.viewport = Viewport(1, 1)
        self.frame: Frame = Frame(1, 1, self.ascii_only)
        self._need_clear = True
        self._prev_chars: Optional[List[str]] = None
        self._prev_styles: Optional[List[int]] = None
        self._bg_style: Any = _UNSET_BG
        self._terminal_suspended = False
        try:
            self.stdscr.nodelay(True)
            self.stdscr.keypad(True)
        except curses.error:
            pass
        try:
            curses.curs_set(0)
        except curses.error:
            pass
        self._init_colors(bool(color))
        self.sync_size(stdscr)

    def _init_colors(self, color: bool) -> None:
        self.colors = False
        if color:
            try:
                if curses.has_colors():
                    curses.start_color()
                    self.colors = True
            except curses.error:
                self.colors = False
        total_colors = 0
        if self.colors:
            try:
                total_colors = int(curses.COLORS)
            except (curses.error, AttributeError, ValueError):
                total_colors = 8
        for style_id in range(STYLE_COUNT):
            spec = STYLE_SPECS.get(style_id, (curses.COLOR_WHITE, False, False, False, curses.COLOR_BLACK))
            base, bright, bold, dim = spec[:4]
            background = style_background(style_id)
            attr = 0
            if self.colors:
                token = style_foreground_token(style_id)
                fg = ansi_color(token, bright=bool(bright), colors=total_colors)
                bg_token = "amber" if background == curses.COLOR_YELLOW else "obsidian"
                # ANSI fallback is Obsidian/Amber only; never substitute blue.
                bg = ansi_color(bg_token, colors=total_colors)
                try:
                    curses.init_pair(style_id + 1, fg, bg)
                    attr = curses.color_pair(style_id + 1)
                except curses.error:
                    attr = 0
            if bold:
                attr |= curses.A_BOLD
            if dim:
                attr |= curses.A_DIM
            self.attrs[style_id] = attr

    def suspend_terminal(self) -> None:
        """Restore the terminal before an optional fullscreen graphical player."""
        if self._terminal_suspended:
            return
        self._terminal_suspended = True
        try:
            curses.def_prog_mode()
        except (curses.error, AttributeError):
            pass
        try:
            curses.endwin()
        except curses.error:
            pass

    def restore_terminal(self) -> None:
        """Return curses to its previous mode and force a full repaint."""
        if not self._terminal_suspended:
            return
        self._terminal_suspended = False
        try:
            curses.reset_prog_mode()
        except (curses.error, AttributeError):
            pass
        try:
            self.stdscr.keypad(True)
            self.stdscr.nodelay(True)
            if hasattr(self.stdscr, "clearok"):
                self.stdscr.clearok(True)
            self.stdscr.refresh()
        except curses.error:
            pass
        # The menu/guide/browser underneath must repaint exactly as it was.
        self._need_clear = True
        self._prev_chars = None
        self._prev_styles = None
        self._bg_style = _UNSET_BG

    def sync_size(self, stdscr: Any = None) -> bool:
        """Synchronise the viewport with the real terminal (kernel winsize).

        Curses can be fooled by stale LINES/COLUMNS environment variables or
        by a missed resize notification.  The kernel TIOCGWINSZ value is the
        physical terminal, so we ask ncurses to match it and clamp to the
        smaller size if ncurses still disagrees.  This keeps every screen in
        the actual visible viewport on both a Linux console and SSH/tmux.
        """
        win = stdscr if stdscr is not None else self.stdscr
        try:
            rows, cols = win.getmaxyx()
        except (curses.error, AttributeError):
            return False
        cw, ch = max(1, int(cols)), max(1, int(rows))
        self.curses_w, self.curses_h = cw, ch
        target_w, target_h = cw, ch
        kernel = terminal_winsize()
        if kernel is not None:
            kw, kh = kernel
            self.kernel_w, self.kernel_h = kw, kh
            if (kw, kh) != (cw, ch):
                resized = False
                try:
                    resizeterm = getattr(curses, "resizeterm", None)
                    if resizeterm is not None:
                        resizeterm(kh, kw)
                        rows2, cols2 = win.getmaxyx()
                        if (int(cols2), int(rows2)) == (kw, kh):
                            target_w, target_h = kw, kh
                            resized = True
                except (curses.error, AttributeError, ValueError):
                    resized = False
                if not resized:
                    target_w, target_h = min(cw, kw), min(ch, kh)
        else:
            self.kernel_w, self.kernel_h = 0, 0
        target_w, target_h = max(1, target_w), max(1, target_h)
        if (target_w, target_h) != (self.w, self.h):
            self.resize(target_w, target_h)
            return True
        return False

    def resize(self, w: int, h: int) -> None:
        self.w = max(1, int(w))
        self.h = max(1, int(h))
        self.viewport = Viewport(self.w, self.h)
        self.frame = Frame(self.w, self.h, self.ascii_only)
        self._need_clear = True
        self._bg_style = _UNSET_BG
        self._prev_chars = None
        self._prev_styles = None

    def force_redraw(self) -> None:
        """Invalidate every cached cell and request a clean full repaint."""
        self._need_clear = True
        self._bg_style = _UNSET_BG
        self._prev_chars = None
        self._prev_styles = None
        try:
            clearok = getattr(self.stdscr, "clearok", None)
            if callable(clearok):
                clearok(True)
        except curses.error:
            pass

    def _attr_for_style(self, style: int, *, allow_guide_background: bool) -> int:
        """Return the terminal attribute for a style (guide styles are Midnight too)."""
        if not allow_guide_background and style in PLAYBACK_STYLE_FALLBACK:
            style = PLAYBACK_STYLE_FALLBACK[style]
        return self.attrs.get(style, self.attrs.get(DEFAULT, 0))

    def _background_attr(self, bg_style: Optional[int], *, allow_guide_background: bool) -> int:
        """Return an explicit Obsidian background pair (or Amber selection)."""
        if bg_style is None:
            return self.attrs.get(DEFAULT, 0)
        if not allow_guide_background and bg_style in PLAYBACK_STYLE_FALLBACK:
            bg_style = PLAYBACK_STYLE_FALLBACK[bg_style]
        if style_background(bg_style) not in (curses.COLOR_BLACK, curses.COLOR_YELLOW):
            return self.attrs.get(DEFAULT, 0)
        return self.attrs.get(bg_style, self.attrs.get(DEFAULT, 0))

    def present(self, frame: Frame) -> None:
        if (frame.w, frame.h) != (self.w, self.h):
            self.resize(frame.w, frame.h)
        is_guide = frame.bg_style in GUIDE_BACKGROUND_STYLES
        if frame.bg_style != self._bg_style or self._need_clear:
            if frame.bg_style != self._bg_style:
                self._bg_style = frame.bg_style
                try:
                    self.stdscr.bkgd(
                        " ",
                        self._background_attr(frame.bg_style, allow_guide_background=is_guide),
                    )
                except curses.error:
                    pass
                self._need_clear = True
            elif self._need_clear:
                # A resize or explicit clear must re-establish the same
                # explicit background pair, never fall back to terminal default.
                try:
                    self.stdscr.bkgd(
                        " ",
                        self._background_attr(frame.bg_style, allow_guide_background=is_guide),
                    )
                except curses.error:
                    pass
        if self._need_clear:
            try:
                self.stdscr.clear()
            except curses.error:
                pass
            self._need_clear = False
            self._prev_chars = None
            self._prev_styles = None
        fw, fh = frame.w, frame.h
        prev_chars = self._prev_chars
        prev_styles = self._prev_styles
        full_redraw = (
            prev_chars is None
            or prev_styles is None
            or len(prev_chars) != fw * fh
            or len(prev_styles) != fw * fh
        )
        for y in range(fh):
            base = y * fw
            if not full_redraw:
                # Skip an entirely unchanged row without touching curses.
                if (
                    frame.chars[base:base + fw] == prev_chars[base:base + fw]
                    and frame.styles[base:base + fw] == prev_styles[base:base + fw]
                ):
                    continue
            x = 0
            while x < fw:
                if not full_redraw and (
                    frame.chars[base + x] == prev_chars[base + x]
                    and frame.styles[base + x] == prev_styles[base + x]
                ):
                    x += 1
                    continue
                style = frame.styles[base + x]
                start = x
                x += 1
                while x < fw and frame.styles[base + x] == style:
                    if not full_redraw and (
                        frame.chars[base + x] == prev_chars[base + x]
                        and frame.styles[base + x] == prev_styles[base + x]
                    ):
                        break
                    x += 1
                end = x
                # Never write the bottom-right cell: on a terminal with
                # auto-wrap that can scroll the whole screen.
                if y == fh - 1:
                    end = min(end, fw - 1)
                if end <= start:
                    continue
                text = "".join(frame.chars[base + start:base + end])
                attr = self._attr_for_style(style, allow_guide_background=is_guide)
                try:
                    self.stdscr.addnstr(y, start, text, len(text), attr)
                except curses.error:
                    pass
        self._prev_chars = frame.chars.copy()
        self._prev_styles = frame.styles.copy()
        try:
            self.stdscr.noutrefresh()
            curses.doupdate()
        except curses.error:
            pass


class HeadlessRenderer:
    """Tiny in-memory renderer used by tests and diagnostics."""

    def __init__(self, w: int = 100, h: int = 30, ascii_only: bool = False) -> None:
        self.ascii_only = bool(ascii_only)
        self.frames = 0
        self.force_redraw_count = 0
        self.terminal_suspended = False
        self.terminal_suspend_count = 0
        self.terminal_restore_count = 0
        self.resize(w, h)

    def suspend_terminal(self) -> None:
        self.terminal_suspended = True
        self.terminal_suspend_count += 1

    def restore_terminal(self) -> None:
        self.terminal_suspended = False
        self.terminal_restore_count += 1

    def resize(self, w: int, h: int) -> None:
        self.w = max(1, int(w))
        self.h = max(1, int(h))
        self.viewport = Viewport(self.w, self.h)
        self.frame = Frame(self.w, self.h, self.ascii_only)

    def force_redraw(self) -> None:
        self.force_redraw_count += 1

    def present(self, frame: Frame) -> None:
        self.frames += 1
        self.w, self.h = frame.w, frame.h
        self.viewport = Viewport(self.w, self.h)
        self.frame = frame.copy()

    def snapshot(self) -> List[str]:
        return [self.frame.row_text(y) for y in range(self.frame.h)]


# ---------------------------------------------------------------------------
# Base channel and shared layers
# ---------------------------------------------------------------------------


class ExtraLayer:
    """Extra mice, bugs, or fish requested by keys B, M, and F.

    These visitors work over every channel, so the keys always do something.
    Native channels may also add extra creatures to their own scene.
    """

    LIMITS = {"mouse": 24, "bug": 36, "fish": 24}
    MAX_TOTAL = sum(LIMITS.values())

    def __init__(self, owner: "BaseChannel") -> None:
        self.owner = owner
        self.rng: random.Random = owner.rng
        self.creatures: List[Dict[str, Any]] = []

    def count(self, kind: Optional[str] = None) -> int:
        if kind is None:
            return len(self.creatures)
        return sum(1 for c in self.creatures if c["kind"] == kind)

    def _drop_oldest(self, kind: str) -> None:
        for idx, creature in enumerate(self.creatures):
            if creature["kind"] == kind:
                del self.creatures[idx]
                return

    def spawn(self, kind: str, count: int = 4) -> None:
        if kind not in self.LIMITS:
            return
        try:
            count = int(count)
        except (TypeError, ValueError):
            return
        if count <= 0:
            return
        w, h = self.owner.w, self.owner.h
        for _ in range(min(count, self.LIMITS[kind])):
            while self.count(kind) >= self.LIMITS[kind]:
                self._drop_oldest(kind)
            while len(self.creatures) >= self.MAX_TOTAL:
                self.creatures.pop(0)
            direction = self.rng.choice((-1, 1))
            phase = self.rng.uniform(0.0, 20.0)
            if kind == "mouse":
                x = self.rng.uniform(0, max(0, w - 11))
                y = self.rng.uniform(1, max(1, h - 5))
                vx, vy = direction * self.rng.uniform(9.0, 15.0), self.rng.uniform(-2.0, 2.0)
                style = self.rng.choice((YELLOW, WHITE, SKY, CYAN))
                sub = "mouse"
                turn = self.rng.uniform(1.0, 2.6)
            elif kind == "fish":
                x = -11.0 if direction > 0 else float(w)
                y = self.rng.uniform(1, max(1, h - 6))
                vx, vy = direction * self.rng.uniform(9.0, 15.0), 0.0
                style = self.rng.choice((YELLOW, CYAN, WHITE, BLUE, ORANGE, PINK))
                sub = "fish"
                turn = 999.0
            else:
                x = self.rng.uniform(0, max(0, w - 12))
                y = self.rng.uniform(1, max(1, h - 7))
                sub = self.rng.choice(("beetle", "butterfly", "fly", "spider"))
                style = self.rng.choice((YELLOW, CYAN, PINK, WHITE, ORANGE, GREEN))
                if sub == "fly":
                    vx, vy = direction * self.rng.uniform(22.0, 34.0), self.rng.uniform(-16.0, 16.0)
                    turn = self.rng.uniform(0.25, 0.75)
                else:
                    vx, vy = direction * self.rng.uniform(8.0, 14.0), self.rng.uniform(-7.0, 7.0)
                    turn = self.rng.uniform(0.5, 1.4)
            self.creatures.append(
                {
                    "kind": kind, "sub": sub, "x": x, "y": y, "base_y": y,
                    "vx": vx, "vy": vy, "style": style, "phase": phase,
                    "age": 0.0, "turn": turn,
                }
            )

    def resize(self) -> None:
        w, h = self.owner.w, self.owner.h
        for c in self.creatures:
            c["x"] = min(max(0.0, c["x"]), float(max(0, w - 12)))
            c["y"] = min(max(0.0, c["y"]), float(max(0, h - 6)))
            c["base_y"] = min(max(0.0, c["base_y"]), float(max(1, h - 6)))

    def update(self, dt: float) -> None:
        if dt <= 0:
            return
        w, h = self.owner.w, self.owner.h
        rng = self.rng
        for c in self.creatures:
            c["age"] += dt
            c["phase"] += dt
            kind = c["kind"]
            if kind == "fish":
                sw = 12
                c["x"] += c["vx"] * dt
                c["y"] = c["base_y"] + math.sin(c["age"] * 1.8 + c["phase"]) * 1.1
                if c["x"] > w + 2:
                    c["x"] = -sw - 1.0
                    c["base_y"] = rng.uniform(1, max(1, h - 6))
                elif c["x"] < -sw - 2:
                    c["x"] = float(w + 1)
                    c["base_y"] = rng.uniform(1, max(1, h - 6))
                c["y"] = min(max(0.0, c["y"]), float(max(0, h - 4)))
                continue

            sw = 11 if kind == "mouse" else (11 if c["sub"] in ("spider", "butterfly") else 8)
            sh = 3 if kind == "mouse" else (5 if c["sub"] in ("spider", "butterfly") else 3)
            c["turn"] -= dt
            if c["turn"] <= 0:
                if kind == "mouse":
                    c["vx"] = rng.choice((-1, 1)) * rng.uniform(9.0, 15.0)
                    c["vy"] = rng.uniform(-2.5, 2.5)
                    c["turn"] = rng.uniform(1.0, 2.8)
                elif c["sub"] == "fly":
                    c["vx"] = rng.choice((-1, 1)) * rng.uniform(22.0, 34.0)
                    c["vy"] = rng.uniform(-18.0, 18.0)
                    c["turn"] = rng.uniform(0.25, 0.75)
                else:
                    c["vx"] = rng.choice((-1, 1)) * rng.uniform(7.0, 14.0)
                    c["vy"] = rng.uniform(-8.0, 8.0)
                    c["turn"] = rng.uniform(0.5, 1.4)
            c["x"] += c["vx"] * dt
            c["y"] += c["vy"] * dt
            max_x = float(max(0, w - sw))
            min_y = 1.0 if h > 5 else 0.0
            max_y = float(max(0, h - sh - 1))
            if c["x"] < 0:
                c["x"] = 0.0
                c["vx"] = abs(c["vx"]) + (12.0 if c["sub"] == "fly" else 0.0)
            elif c["x"] > max_x:
                c["x"] = max_x
                c["vx"] = -abs(c["vx"]) - (12.0 if c["sub"] == "fly" else 0.0)
            if c["y"] < min_y:
                c["y"] = min_y
                c["vy"] = abs(c["vy"])
            elif c["y"] > max_y:
                c["y"] = max_y
                c["vy"] = -abs(c["vy"])

    def draw(self, frame: Frame) -> None:
        for c in self.creatures:
            x = int(round(c["x"]))
            y = int(round(c["y"]))
            kind = c["kind"]
            style = c["style"]
            facing = 1 if c["vx"] >= 0 else -1
            if kind == "mouse":
                twitch = (int(c["age"] * 2.2 + c["phase"]) % 11) == 0
                draw_mouse(frame, x, y, facing, style, c["phase"] * 8.0, twitch=twitch)
            elif kind == "fish":
                draw_fish(frame, x, y, facing, style, c["phase"] * 9.0)
            else:
                sub = c["sub"]
                if sub == "spider":
                    draw_spider(frame, x, y, style, c["phase"] * 10.0)
                elif sub == "butterfly":
                    draw_butterfly(frame, x, y, style, c["phase"] * 14.0)
                elif sub == "beetle":
                    draw_beetle(frame, x, y, style, c["phase"] * 10.0, facing)
                else:
                    fx, fy = x + 4, y + 1
                    frame.put(fx, fy, "•", YELLOW)
                    frame.put(fx + 1, fy - 1, "·", SKY)
                    frame.put(fx - 1, fy + 1, "·", DIM)
                    frame.put(fx - 2 if c["vx"] >= 0 else fx + 2, fy, "·", DIM)
                    frame.put(fx - 3 if c["vx"] >= 0 else fx + 3, fy + 1, "·", DIM)


class EasterEggLayer:
    """Occasional Nyan Cat, UFO abduction, and oversized rubber duck visits."""

    KINDS = ("nyan", "ufo", "duck")
    DURATIONS = {"nyan": 10.0, "ufo": 8.5, "duck": 9.5}

    def __init__(self, owner: "ShowController") -> None:
        self.owner = owner
        self.rng: random.Random = owner.rng
        self.active: Optional[Dict[str, Any]] = None
        self.last_kind: Optional[str] = None
        # Automatic timers are off by default.  Manual triggers are still
        # gated by the active channel's visual identity.
        self.automatic = False
        self.cooldown = self.rng.uniform(35.0, 80.0)

    def resize(self) -> None:
        if not self.active:
            return
        w, h = self.owner.w, self.owner.h
        self.active["y"] = min(max(0, int(self.active.get("y", 2))), max(0, h - 10))

    def is_allowed(self, key: Optional[str] = None) -> bool:
        channel = self.owner.channel_key if key is None else key
        return str(channel or "").strip().lower() in EASTER_EGG_CHANNEL_KEYS

    def cancel(self) -> None:
        """Clear any active overlay and pending automatic timer immediately."""
        self.active = None
        self.cooldown = self.rng.uniform(35.0, 80.0)

    def update(self, dt: float) -> None:
        if dt <= 0:
            return
        if self.active:
            self.active["age"] += dt
            if self.active["age"] >= self.active["duration"]:
                self.active = None
                self.cooldown = self.rng.uniform(45.0, 95.0)
            return
        if not self.automatic:
            return
        if not self.is_allowed():
            self.active = None
            return
        self.cooldown -= dt
        if self.cooldown <= 0:
            self.trigger()

    def trigger(self, kind: Optional[str] = None) -> Optional[str]:
        """Start an Easter egg now when the channel allows it.

        Returns the kind that started, or ``None`` when the active channel
        must keep its own independent visual identity.
        """
        if not self.is_allowed():
            self.active = None
            return None
        if kind in (None, "random"):
            choices = [k for k in self.KINDS if k != self.last_kind] or list(self.KINDS)
            kind = self.rng.choice(choices)
        if kind not in self.KINDS:
            kind = "nyan"
        w, h = self.owner.w, self.owner.h
        if kind == "nyan":
            y = int(h * 0.30 + math.sin(self.rng.uniform(0, 6.28)) * max(1, h * 0.08))
            y = min(max(1, y), max(1, h - 6))
        elif kind == "ufo":
            y = 2 if h >= 20 else 0
            y = min(y, max(0, h - 10))
        else:
            y = int(h * 0.52)
            y = min(max(0, y), max(0, h - 10))
        self.active = {
            "kind": kind, "age": 0.0, "duration": self.DURATIONS[kind],
            "dir": self.rng.choice((-1, 1)), "phase": self.rng.uniform(0.0, 6.28),
            "y": y,
        }
        self.last_kind = kind
        return kind

    def draw(self, frame: Frame) -> None:
        if not self.active:
            return
        if not self.is_allowed():
            self.active = None
            return
        kind = self.active["kind"]
        if kind == "nyan":
            self._draw_nyan(frame)
        elif kind == "ufo":
            self._draw_ufo(frame)
        else:
            self._draw_duck(frame)

    def _draw_nyan(self, frame: Frame) -> None:
        a = self.active
        assert a is not None
        w, h = frame.w, frame.h
        p = min(1.0, a["age"] / a["duration"])
        # Swim left-to-right with a long, wavy rainbow ribbon.
        x = int(-42 + p * (w + 58))
        y = a["y"]
        stripes = (PINK, YELLOW, GREEN, CYAN, BLUE)
        ribbon = 22 + int(8 * math.sin(a["age"] * 2.4))
        far = max(0, x - ribbon)
        for row, style in enumerate(stripes):
            ry = y - 1 + row
            if ry < 0 or ry >= h:
                continue
            wave = int(round(3 * math.sin(a["age"] * 5.0 + row * 0.7 + a["phase"])))
            x0 = max(0, far + wave)
            x1 = min(w - 1, x - 1)
            for xx in range(x0, x1 + 1):
                frame.put(xx, ry, "█", style)
            if x0 > 0 and row in (0, 4):
                frame.put(x0 - 1, ry, "✦", WHITE)
                frame.put(x0 - 3, ry, "·", style)
        if 0 <= x < w:
            draw_nyan_cat(frame, x, y, frame.ascii_only)

    def _draw_ufo(self, frame: Frame) -> None:
        a = self.active
        assert a is not None
        w, h = frame.w, frame.h
        p = min(1.0, a["age"] / a["duration"])
        direction = a["dir"]
        span = w + 44
        x = int(-22 + p * span) if direction > 0 else int(w + 22 - p * span)
        y = min(a["y"], max(0, h - 9))
        ux = x
        draw_ufo(frame, ux, y)
        frame.put(ux + 7, y + 2, "o", YELLOW)
        frame.put(ux + 10, y + 2, "o", WHITE)

        beam_rows = min(12, max(0, h - (y + 6) - 4))
        top = y + 5
        cx = ux + 7
        if beam_rows > 0:
            for r in range(beam_rows):
                ly = top + r
                half = 1 + r // 3
                frame.put(cx - half, ly, "\\", CYAN)
                frame.put(cx + half, ly, "/", CYAN)
                if r % 2 == 1:
                    frame.put(cx, ly, "·", SKY)
                    frame.put(cx - half // 2, ly, "·", DIM)
                    frame.put(cx + half // 2, ly, "·", DIM)
            sparkle_x = cx + int(round(7 * math.sin(a["age"] * 4.0)))
            frame.put(sparkle_x, top + 2, "✦", YELLOW)
            frame.put(cx - 8, top + 4, "✦", WHITE)
            # The mouse floats up the beam as the UFO crosses the screen.
            rise = min(1.0, max(0.0, (p - 0.18) / 0.72))
            m_top = top + beam_rows - 3
            m_bottom = top + 1
            my = int(round(m_top + (m_bottom - m_top) * (rise ** 1.4)))
            my = max(0, min(h - 4, my))
            facing = 1 if direction > 0 else -1
            draw_mouse(frame, cx - 5, my, facing, YELLOW, a["age"] * 9.0, twitch=True)
            frame.put(cx - 6, my, "·", YELLOW)
            frame.put(cx + 7, my, "·", YELLOW)

    def _draw_duck(self, frame: Frame) -> None:
        a = self.active
        assert a is not None
        w, h = frame.w, frame.h
        p = min(1.0, a["age"] / a["duration"])
        direction = a["dir"]
        span = w + 34
        x = int(-26 + p * span) if direction > 0 else int(w + 8 - p * span)
        base_y = min(a["y"], max(0, h - 10))
        y = base_y + int(round(math.sin(a["age"] * 2.2 + a["phase"])))
        y = max(0, min(h - 8, y))
        draw_duck(frame, x, y, direction)
        # Slow water ripples under the duck.
        if y + 8 < h:
            for k in range(3):
                rx = x + 3 + k * 6 + int(2 * math.sin(a["age"] * 3.0 + k))
                frame.put(rx, y + 8, "~", SKY if k % 2 else DIM)
                frame.put(rx + 1, y + 8, "~", SKY if k % 2 else DIM)
        frame.put(x + 17 if direction >= 0 else x + 2, y - 1, "♪" if int(a["age"] * 2) % 2 else "♫", BLUE)


class BaseChannel:
    """Base class for every animation channel."""

    id = ""
    number = 0
    name = "Channel"
    tagline = ""

    def __init__(
        self,
        width: int,
        height: int,
        ascii_only: bool = False,
        rng: Optional[random.Random] = None,
        ui_visible: bool = True,
    ) -> None:
        self.w = max(1, int(width))
        self.h = max(1, int(height))
        self.viewport = Viewport(self.w, self.h)
        self.ascii_only = bool(ascii_only)
        self.rng = rng or random.Random()
        self.ui_visible = bool(ui_visible)
        self.time = 0.0
        self.extras = ExtraLayer(self)
        self._init_scene()

    # Subclasses override these hooks.
    def _init_scene(self) -> None:
        pass

    def _resize_scene(self) -> None:
        pass

    def _update_scene(self, dt: float) -> None:
        pass

    def _draw_scene(self, frame: Frame) -> None:
        pass

    def resize(self, w: int, h: int) -> None:
        self.w = max(1, int(w))
        self.h = max(1, int(h))
        self.viewport = Viewport(self.w, self.h)
        self._resize_scene()
        self.extras.resize()

    def update(self, dt: float) -> None:
        try:
            dt = max(0.0, float(dt))
        except (TypeError, ValueError):
            return
        if dt <= 0:
            return
        self.time += dt
        self._update_scene(dt)
        self.extras.update(dt)

    def draw(self, frame: Frame) -> None:
        self._draw_scene(frame)
        self.extras.draw(frame)

    def close(self) -> None:
        """Release external resources (subprocesses, decoders) on switch/exit."""
        pass

    def suspend(self) -> None:
        """Pause external work while the guide is open; draw resumes lazily."""
        pass

    def resume(self) -> None:
        """Resume work after the guide closes."""
        pass

    def handle_key(self, key: int) -> bool:
        """Optional per-channel key handling.  Return True if consumed.

        The app offers live keys to the current channel before its own
        bindings (digits, Q, Esc and guide keys are never offered), so a
        channel such as CH 98 can use arrows/Enter for its own UI.
        """
        return False

    # Control hooks.  Native channels override these to add to their scene.
    def add_bugs(self, count: int = 4) -> None:
        self.extras.spawn("bug", count)

    def add_mice(self, count: int = 5) -> None:
        self.extras.spawn("mouse", count)

    def add_fish(self, count: int = 4) -> None:
        self.extras.spawn("fish", count)


# ---------------------------------------------------------------------------
# Show controller: channel switching, shuffle, transitions, overlays
# ---------------------------------------------------------------------------


class ShowController:
    """Owns the current channel, shuffle schedule, transitions, and overlays."""

    TRANSITION_SECONDS = 0.55
    SHUFFLE_MIN = 30.0
    SHUFFLE_MAX = 90.0

    def __init__(
        self,
        width: int,
        height: int,
        ascii_only: bool = False,
        rng: Optional[random.Random] = None,
        mode: str = "single",
        start_channel: Optional[str] = None,
        ui_visible: bool = True,
        jokes: bool = True,
        laser_color: str = "blue",
        news_service: Any = None,
        news_in_shuffle: bool = True,
        ci_in_shuffle: bool = False,
        vulnwatch_feed: Any = None,
        vulnwatch_status: str = "",
        cinema_service: Any = None,
    ) -> None:
        self.w = max(1, int(width))
        self.h = max(1, int(height))
        self.viewport = Viewport(self.w, self.h)
        self.news_service = news_service
        self.vulnwatch_feed = vulnwatch_feed
        self.vulnwatch_status = str(vulnwatch_status or "")
        self.cinema_service = cinema_service
        self.news_in_shuffle = bool(news_in_shuffle)
        self.ci_in_shuffle = bool(ci_in_shuffle)
        self.ascii_only = bool(ascii_only)
        self.rng = rng or random.Random()
        self.jokes = bool(jokes)
        self.ui_visible = bool(ui_visible)
        self.laser_color = laser_color if laser_color in LASER_COLORS else "blue"
        self.frame = Frame(self.w, self.h, self.ascii_only)
        self.current: Optional[BaseChannel] = None
        self.pending: Optional[BaseChannel] = None
        self.mode = "single"  # target mode; updates when a transition finishes
        self.transition: Optional[Dict[str, Any]] = None
        self.joke_text: Optional[str] = None
        self.joke_timer = 0.0
        self.shuffle_elapsed = 0.0
        self.shuffle_interval = 30.0
        self._history: List[str] = []
        self.last_single_key: Optional[str] = None
        self._last_frame: Optional[Frame] = None
        self.laser_overlay = self._new_laser()
        self.easter = EasterEggLayer(self)
        self._start(str(mode), start_channel)

    # -- construction helpers ------------------------------------------------

    def _new_laser(self) -> Any:
        # Lazy import: channels import BaseChannel from this module.
        from channels.laser import LaserDot

        return LaserDot(self.w, self.h, color=self.laser_color, rng=self.rng, enabled=False)

    def _create(self, key: str) -> BaseChannel:
        from channels import create_channel

        channel = create_channel(
            key, self.w, self.h, ascii_only=self.ascii_only, rng=self.rng,
            ui_visible=self.ui_visible, news_service=self.news_service,
            vulnwatch_feed=self.vulnwatch_feed,
            vulnwatch_status=self.vulnwatch_status,
            cinema_service=self.cinema_service,
        )
        if hasattr(channel, "set_laser_color"):
            channel.set_laser_color(self.laser_color)
        return channel

    def _start(self, mode: str, start_channel: Optional[str]) -> None:
        from channels import ALL_KEYS, SCRIPTED_KEYS, SHUFFLE_KEYS, normalize_channel

        if start_channel is not None:
            start_channel = normalize_channel(start_channel) or start_channel
        key: Optional[str] = None
        if start_channel in ALL_KEYS and start_channel != "shuffle":
            key = start_channel
        if mode == "shuffle":
            if key is None or key not in SCRIPTED_KEYS:
                key = self.rng.choice(SHUFFLE_KEYS)
            self.mode = "shuffle"
            self.current = self._create(key)
            self._history = [key]
            self.shuffle_elapsed = 0.0
            self.shuffle_interval = self.rng.uniform(self.SHUFFLE_MIN, self.SHUFFLE_MAX)
        else:
            self.mode = "single"
            key = key or "mice"
            self.current = self._create(key)
            self._history = [key]
            self.last_single_key = key
            self.shuffle_elapsed = 0.0

    # -- properties ----------------------------------------------------------

    @property
    def channel_key(self) -> str:
        target = self.pending or self.current
        return target.id if target is not None else ""

    @property
    def channel_name(self) -> str:
        target = self.pending or self.current
        return target.name if target is not None else ""

    @property
    def in_shuffle(self) -> bool:
        if self.transition is not None:
            return self.transition.get("new_mode") == "shuffle"
        return self.mode == "shuffle"

    @property
    def laser_target(self) -> Optional[BaseChannel]:
        return self.pending or self.current

    @property
    def laser_active(self) -> bool:
        target = self.laser_target
        if target is not None and target.id == "laser":
            return bool(getattr(target, "laser_enabled", False))
        return bool(self.laser_overlay.enabled)

    # -- channel selection ---------------------------------------------------

    def _next_shuffle_key(self) -> str:
        from channels import SHUFFLE_KEYS

        current_key = self.channel_key
        blocked = set(self._history[-2:])
        blocked.add(current_key)
        keys = list(SHUFFLE_KEYS)
        if self.ci_in_shuffle and "customerinfo" not in keys:
            keys.append("customerinfo")
        if not self.news_in_shuffle and "news" in keys:
            keys.remove("news")
        candidates = [k for k in keys if k not in blocked]
        if not candidates:
            candidates = [k for k in keys if k != current_key]
        if not candidates:
            candidates = keys
        return self.rng.choice(candidates)

    def _complete_transition(self, announce: bool = True) -> None:
        if self.transition is None or self.pending is None:
            self.transition = None
            self.pending = None
            return
        tr = self.transition
        channel = self.pending
        old_channel = self.current
        self.current = channel
        self.pending = None
        self.transition = None
        if old_channel is not None and old_channel is not channel:
            closer = getattr(old_channel, "close", None)
            if callable(closer):
                try:
                    closer()
                except Exception:
                    pass
        self.mode = tr["new_mode"]
        if self.mode == "single":
            self.last_single_key = channel.id
        self._history.append(channel.id)
        self._history = self._history[-6:]
        if self.mode == "shuffle":
            self.shuffle_elapsed = 0.0
            self.shuffle_interval = self.rng.uniform(self.SHUFFLE_MIN, self.SHUFFLE_MAX)
        if announce and tr["reason"] == "shuffle" and self.jokes and self.ui_visible:
            self.joke_text = self.rng.choice(JOKES)
            self.joke_timer = 2.8
        if hasattr(channel, "set_laser_color"):
            channel.set_laser_color(self.laser_color)

    def start_transition(self, key: str, reason: str = "manual", new_mode: str = "single") -> bool:
        from channels import ALL_KEYS, normalize_channel

        key = normalize_channel(key) or key
        if key not in ALL_KEYS or key == "shuffle":
            return False
        active = self.pending or self.current
        if new_mode == "single" and active is not None and active.id == key:
            # Never start a channel-switch transition when the active channel
            # would not actually change (for example a one-channel list).
            return False
        if self.transition is not None:
            self._complete_transition(announce=False)
        # Stop live decoding immediately when switching away from a channel.
        if self.current is not None:
            suspender = getattr(self.current, "suspend", None)
            if callable(suspender):
                try:
                    suspender()
                except Exception:
                    pass
        base = self._last_frame
        if base is None or (base.w, base.h) != (self.w, self.h):
            base = Frame(self.w, self.h, self.ascii_only)
        self.easter.cancel()
        self.pending = self._create(key)
        self.transition = {
            "old_frame": base.copy(),
            "elapsed": 0.0,
            "duration": self.TRANSITION_SECONDS,
            "reason": reason,
            "new_mode": new_mode,
        }
        self.joke_text = None
        self.joke_timer = 0.0
        self._last_frame = None
        return True

    def switch_to(self, key: str) -> bool:
        """Switch to a channel by key (or 'shuffle').  Starts a quick wipe."""
        from channels import ALL_KEYS, normalize_channel

        key = normalize_channel(key) or key
        if key == "shuffle":
            return self.enable_shuffle()
        if key not in ALL_KEYS:
            return False
        active = self.pending or self.current
        if active is not None and active.id == key:
            if self.in_shuffle:
                if self.transition is not None:
                    self._complete_transition(announce=False)
                self.mode = "single"
                self.last_single_key = key
                return True
            return False
        if self.transition is not None:
            self._complete_transition(announce=False)
        return self.start_transition(key, reason="manual", new_mode="single")

    def enable_shuffle(self) -> bool:
        """Enter shuffle mode and wipe to a fresh random scene."""
        if self.transition is not None:
            self._complete_transition(announce=False)
        nxt = self._next_shuffle_key()
        return self.start_transition(nxt, reason="shuffle", new_mode="shuffle")

    def disable_shuffle(self) -> bool:
        """Leave shuffle mode and return to the last single channel."""
        from channels import ALL_KEYS

        if not self.in_shuffle:
            return False
        if self.transition is not None:
            self._complete_transition(announce=False)
        target = self.last_single_key if self.last_single_key in ALL_KEYS else "mice"
        return self.start_transition(target, reason="manual", new_mode="single")

    # -- time and drawing ----------------------------------------------------

    def update(self, dt: float) -> None:
        try:
            dt = max(0.0, float(dt))
        except (TypeError, ValueError):
            return
        if dt <= 0:
            return
        if self.joke_timer > 0:
            self.joke_timer = max(0.0, self.joke_timer - dt)
            if self.joke_timer <= 0:
                self.joke_text = None
        self.easter.update(dt)
        if self.laser_overlay.enabled:
            self.laser_overlay.update(dt)
        if self.transition is not None and self.pending is not None:
            self.transition["elapsed"] += dt
            self.pending.update(dt)
            if self.transition["elapsed"] >= self.transition["duration"]:
                self._complete_transition(announce=True)
            return
        if self.current is None:
            return
        self.current.update(dt)
        if self.mode == "shuffle":
            self.shuffle_elapsed += dt
            if self.shuffle_elapsed >= self.shuffle_interval:
                nxt = self._next_shuffle_key()
                self.start_transition(nxt, reason="shuffle", new_mode="shuffle")

    def _draw_scene_overlays(self, frame: Frame, channel: BaseChannel) -> None:
        if self.laser_overlay.enabled and channel.id != "laser":
            self.laser_overlay.draw(frame)
        self.easter.draw(frame)

    def render(self, frame: Frame) -> None:
        if self.transition is not None and self.pending is not None:
            new_frame = Frame(self.w, self.h, self.ascii_only)
            self.pending.draw(new_frame)
            if self.laser_overlay.enabled and self.pending.id != "laser":
                self.laser_overlay.draw(new_frame)
            p = self.transition["elapsed"] / max(0.001, self.transition["duration"])
            self._blend(self.transition["old_frame"], new_frame, p, frame)
            return
        frame.clear()
        if self.current is not None:
            self.current.draw(frame)
            self._draw_scene_overlays(frame, self.current)
        self._last_frame = frame.copy()

    def _blend(self, old: Frame, new: Frame, progress: float, dst: Frame) -> None:
        """Vertical TV-static wipe.  There is never an empty frame."""
        # A transition is playback, never the guide: force the explicit black
        # playback background and map any stale guide style to its black-
        # background playback equivalent before it reaches the renderer.
        dst.bg_style = None
        fw, fh = dst.w, dst.h
        p = max(0.0, min(1.0, progress))
        band = max(1, int(fh * 0.12))
        edge = int(round(p * (fh + 2 * band)))
        tick = int(self.transition["elapsed"] * 30.0) if self.transition else 0
        static_chars = " .:-=+*#%@"
        static_styles = (WHITE, SKY, BLUE, DIM)

        def playback_styles(styles: Sequence[int]) -> List[int]:
            return [PLAYBACK_STYLE_FALLBACK.get(style, style) for style in styles]

        for y in range(fh):
            base = y * fw
            if p >= 1.0 or y < edge - band:
                dst.chars[base:base + fw] = new.chars[base:base + fw]
                dst.styles[base:base + fw] = playback_styles(new.styles[base:base + fw])
            elif y < edge + band:
                for x in range(fw):
                    ch = static_chars[(x * 7 + y * 13 + tick * 5) % len(static_chars)]
                    style = static_styles[(x + y * 3 + tick) % len(static_styles)]
                    dst.chars[base + x] = ch
                    dst.styles[base + x] = style
            else:
                dst.chars[base:base + fw] = old.chars[base:base + fw]
                dst.styles[base:base + fw] = playback_styles(old.styles[base:base + fw])

    def resize(self, w: int, h: int) -> None:
        self.w = max(1, int(w))
        self.h = max(1, int(h))
        self.viewport = Viewport(self.w, self.h)
        self.frame = Frame(self.w, self.h, self.ascii_only)
        if self.current is not None:
            self.current.resize(self.w, self.h)
        if self.pending is not None:
            self.pending.resize(self.w, self.h)
        if self.transition is not None:
            self.transition["old_frame"] = Frame(self.w, self.h, self.ascii_only)
        self._last_frame = None
        if hasattr(self.laser_overlay, "resize"):
            self.laser_overlay.resize(self.w, self.h)
        self.easter.resize()

    # -- controls ------------------------------------------------------------

    def _control_target(self) -> Optional[BaseChannel]:
        return self.pending or self.current

    def add_bugs(self, count: int = 4) -> int:
        target = self._control_target()
        if target is not None:
            target.add_bugs(count)
        return int(count)

    def add_mice(self, count: int = 5) -> int:
        target = self._control_target()
        if target is not None:
            target.add_mice(count)
        return int(count)

    def add_fish(self, count: int = 4) -> int:
        target = self._control_target()
        if target is not None:
            target.add_fish(count)
        return int(count)

    def toggle_laser(self) -> bool:
        target = self._control_target()
        if target is not None and target.id == "laser":
            return bool(target.toggle_laser())
        self.laser_overlay.enabled = not self.laser_overlay.enabled
        if self.laser_overlay.enabled and hasattr(self.laser_overlay, "respawn"):
            self.laser_overlay.respawn()
        return self.laser_overlay.enabled

    def set_laser_color(self, color: str) -> str:
        if color in LASER_COLORS:
            self.laser_color = color
            if hasattr(self.laser_overlay, "set_color"):
                self.laser_overlay.set_color(color)
            for channel in (self.current, self.pending):
                if channel is not None and hasattr(channel, "set_laser_color"):
                    channel.set_laser_color(color)
        return self.laser_color

    def cycle_laser_color(self) -> str:
        idx = LASER_COLORS.index(self.laser_color)
        return self.set_laser_color(LASER_COLORS[(idx + 1) % len(LASER_COLORS)])

    def trigger_easter_egg(self, kind: Optional[str] = None) -> Optional[str]:
        return self.easter.trigger(kind)

    def set_ui_visible(self, visible: bool) -> None:
        self.ui_visible = bool(visible)
        for channel in (self.current, self.pending):
            if channel is not None:
                channel.ui_visible = self.ui_visible

    # -- resource lifecycle -------------------------------------------------

    def suspend(self) -> None:
        """Stop decoders/transcribers while the guide or another overlay is open."""
        for channel in (self.current, self.pending):
            if channel is not None:
                suspender = getattr(channel, "suspend", None)
                if callable(suspender):
                    try:
                        suspender()
                    except Exception:
                        pass

    def resume(self) -> None:
        for channel in (self.current, self.pending):
            if channel is not None:
                resumer = getattr(channel, "resume", None)
                if callable(resumer):
                    try:
                        resumer()
                    except Exception:
                        pass

    def close(self) -> None:
        """Close every channel and its decoder/transcription subprocesses."""
        for channel in (self.current, self.pending):
            if channel is not None:
                closer = getattr(channel, "close", None)
                if callable(closer):
                    try:
                        closer()
                    except Exception:
                        pass


def truncate_text(text: Any, width: int) -> str:
    """Truncate text to a cell width, adding an ellipsis when needed."""
    text = str(text or "")
    width = max(0, int(width or 0))
    if display_width(text) <= width:
        return text
    if width <= 1:
        return text[:width]
    out = ""
    for ch in text:
        if display_width(out + ch + "…") > width:
            break
        out += ch
    return out + ("…" if out else "")


def marquee_text(
    text: Any,
    width: int,
    now: float,
    *,
    start_time: Optional[float] = None,
    delay: float = 1.0,
    speed: float = 0.12,
    pause: float = 1.0,
    reduced_motion: bool = False,
) -> str:
    """Return a non-blocking horizontal marquee slice for highlighted text."""
    text = str(text or "")
    width = max(0, int(width or 0))
    if width <= 0:
        return ""
    if reduced_motion or display_width(text) <= width:
        return truncate_text(text, width)
    if start_time is None:
        start_time = now
    chars = list(text)
    elapsed = max(0.0, float(now) - float(start_time))
    cycle = max(0.001, float(delay) + len(chars) * float(speed) + float(pause))
    pos = elapsed % cycle
    if pos < delay:
        start_char = 0
    elif pos < delay + len(chars) * speed:
        start_char = int((pos - delay) / max(0.001, speed))
    else:
        start_char = max(0, len(chars) - 1)
    start_char = max(0, min(start_char, len(chars) - 1))
    out = ""
    for ch in chars[start_char:]:
        if display_width(out + ch) > width:
            break
        out += ch
    if not out and chars:
        out = chars[start_char]
    return out


# Compatibility aliases.
def marquee(*args, **kwargs):
    return marquee_text(*args, **kwargs)

def scroll_text(*args, **kwargs):
    return marquee_text(*args, **kwargs)

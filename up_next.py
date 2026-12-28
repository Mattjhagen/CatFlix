"""Continuous-playback Up Next and Are You Still Watching overlays."""

from __future__ import annotations

from typing import Any, List, Optional, Sequence, Tuple

from artwork import poster_cells
from engine import (
    CYAN,
    DEFAULT,
    DIM,
    GREEN,
    SELECT_BAR,
    SKY,
    WHITE,
    YELLOW,
    display_width,
)


def _fit(text: Any, width: int) -> str:
    value = str(text or "")
    if width <= 0:
        return ""
    while value and display_width(value) > width:
        value = value[:-1]
    return value


def _wrap(text: Any, width: int, limit: int = 3) -> List[str]:
    words = str(text or "").split()
    lines: List[str] = []
    current = ""
    for word in words:
        candidate = word if not current else current + " " + word
        if display_width(candidate) <= max(4, width):
            current = candidate
        else:
            if current:
                lines.append(current)
            current = word
            if len(lines) >= limit:
                break
    if current and len(lines) < limit:
        lines.append(current)
    return [_fit(line, width) for line in lines[:limit]]


class UpNextController:
    """Countdown overlay with Play Now / Cancel and still-watching prompts."""

    def __init__(self) -> None:
        self.visible = False
        self.kind = "next"  # next | still_watching
        self.title = ""
        self.description = ""
        self.thumbnail_path = ""
        self.destination = "local_ascii"
        self.next_movie_id = ""
        self.pending_next_id = ""
        self.remaining = 0.0
        self.countdown = 10
        self.selected = 0  # 0 = Play Now/Continue, 1 = Cancel
        self._poster_cache: Optional[Tuple[str, int, int, bool, Any]] = None
        self.movie: Any = None

    def hide(self) -> None:
        self.visible = False
        self.kind = "next"
        self.title = ""
        self.description = ""
        self.thumbnail_path = ""
        self.next_movie_id = ""
        self.pending_next_id = ""
        self.remaining = 0.0
        self.selected = 0
        self.movie = None
        self._poster_cache = None

    def show_episode(
        self,
        movie: Any,
        *,
        title: str = "",
        description: str = "",
        thumbnail_path: str = "",
        countdown: int = 10,
        destination: str = "local_ascii",
    ) -> None:
        self.visible = True
        self.kind = "next"
        self.movie = movie
        self.next_movie_id = str(getattr(movie, "movie_id", "") or "")
        self.pending_next_id = self.next_movie_id
        self.title = str(title or getattr(movie, "title", "Next episode"))
        self.description = str(description or "Next episode in this series.")
        self.thumbnail_path = str(thumbnail_path or "")
        self.countdown = max(1, min(300, int(countdown)))
        self.remaining = float(self.countdown)
        self.destination = str(destination or "local_ascii")
        self.selected = 0
        self._poster_cache = None

    def show_still_watching(
        self,
        *,
        hours: int,
        pending_next_id: str = "",
        destination: str = "local_ascii",
    ) -> None:
        self.visible = True
        self.kind = "still_watching"
        self.movie = None
        self.title = "ARE YOU STILL WATCHING?"
        self.description = f"You have been watching for {int(hours)} hour(s). Continue watching?"
        self.thumbnail_path = ""
        self.next_movie_id = ""
        self.pending_next_id = str(pending_next_id or "")
        self.countdown = 0
        self.remaining = 0.0
        self.destination = str(destination or "local_ascii")
        self.selected = 0
        self._poster_cache = None

    def tick(self, dt: float) -> Optional[str]:
        if not self.visible or self.kind != "next":
            return None
        self.remaining = max(0.0, self.remaining - max(0.0, float(dt)))
        if self.remaining <= 0.0:
            return "play"
        return None

    def handle_key(self, key: Any) -> Optional[str]:
        """Return play/continue/cancel for confirmed actions, else None."""
        if not self.visible:
            return None
        if key in (27, ord("q"), ord("Q")):
            return "cancel"
        if key in (9, ord("l"), ord("L"), ord("j"), ord("J")):
            self.selected = (self.selected + 1) % 2
            return None
        if key in (ord("h"), ord("H"), ord("k"), ord("K")):
            self.selected = (self.selected - 1) % 2
            return None
        if key in (10, 13, ord(" ")):
            if self.selected == 0:
                return "continue" if self.kind == "still_watching" else "play"
            return "cancel"
        return None

    def handle_spotlight(self, kind: str) -> Optional[str]:
        kind = str(kind or "")
        if not self.visible:
            return None
        if kind == "pointer_double":
            return "cancel"
        if kind == "pointer_single":
            return self.handle_key(10)
        if kind in ("next", "back"):
            self.selected = (self.selected + 1) % 2
            return None
        return None

    def _poster(self, cols: int, rows: int, ascii_only: bool) -> List[List[Tuple[str, int]]]:
        path = self.thumbnail_path
        if not path:
            return []
        key = (path, cols, rows, ascii_only)
        if self._poster_cache is not None and self._poster_cache[:4] == key:
            return self._poster_cache[4]
        try:
            cells = poster_cells(path, cols, rows, ascii_only=ascii_only)
        except Exception:
            cells = []
        self._poster_cache = (*key, cells)
        return cells

    def render(self, frame: Any) -> None:
        if not self.visible:
            return
        frame.clear()
        frame.bg_style = None
        w, h = frame.w, frame.h
        ascii_only = bool(getattr(frame, "ascii_only", False))
        pw = min(74, max(30, w - 4))
        ph = min(22, max(13, h - 4))
        px = max(0, (w - pw) // 2)
        py = max(0, (h - ph) // 2)
        frame.fill(px, py, pw, ph, " ", DEFAULT)
        frame.box(px, py, pw, ph, YELLOW, double=False)
        headline = "UP NEXT" if self.kind == "next" else "ARE YOU STILL WATCHING?"
        frame.text(px + 2, py + 1, _fit(headline, pw - 4), YELLOW, max_width=pw - 4)
        frame.hline(py + 2, px + 1, pw - 2, "-" if ascii_only else "─", DIM)
        inner_y = py + 3
        inner_h = ph - 7
        thumb_w = 16 if pw >= 58 else 0
        if thumb_w and inner_h >= 4:
            tx = px + 2
            frame.box(tx, inner_y, thumb_w, min(inner_h, 10), DIM, double=False)
            cells = self._poster(thumb_w - 2, min(inner_h, 10) - 2, ascii_only)
            if cells:
                for oy, row in enumerate(cells[: min(inner_h, 10) - 2]):
                    for ox, (ch, style) in enumerate(row[: thumb_w - 2]):
                        frame.put(tx + 1 + ox, inner_y + 1 + oy, ch, style)
            else:
                frame.text(tx + 2, inner_y + max(1, min(inner_h, 10) // 2 - 1), _fit("UP NEXT", thumb_w - 4), DIM, max_width=thumb_w - 4)
                frame.text(tx + 2, inner_y + max(1, min(inner_h, 10) // 2), _fit("THUMBNAIL", thumb_w - 4), DIM, max_width=thumb_w - 4)
        tx = px + 2 + (thumb_w + 2 if thumb_w else 0)
        tw = pw - (tx - px) - 2
        ty = inner_y
        for line in _wrap(self.title.upper(), tw, 2):
            frame.text(tx, ty, line, WHITE, max_width=tw)
            ty += 1
        ty += 1
        for line in _wrap(self.description, tw, max(1, inner_h - ty + inner_y - 2)):
            if ty >= py + ph - 4:
                break
            frame.text(tx, ty, line, SKY, max_width=tw)
            ty += 1
        if self.kind == "next":
            countdown = f"PLAYING NEXT IN {int(self.remaining + 0.999)}s"
            frame.text(px + 2, py + ph - 4, _fit(countdown, pw - 4), CYAN, max_width=pw - 4)
        dest = f"DESTINATION: {self.destination.upper()}"
        frame.text(px + 2, py + ph - 3, _fit(dest, pw - 4), DIM, max_width=pw - 4)
        labels = ("CONTINUE", "CANCEL") if self.kind == "still_watching" else ("PLAY NOW", "CANCEL")
        bx = px + 2
        for idx, label in enumerate(labels):
            token = f" {label} "
            if idx == self.selected:
                frame.fill(bx - 1, py + ph - 2, display_width(token) + 2, 1, " ", SELECT_BAR)
                frame.text(bx, py + ph - 2, token, SELECT_BAR, max_width=display_width(token))
            else:
                frame.text(bx, py + ph - 2, token, WHITE, max_width=display_width(token))
            bx += display_width(token) + 4
        hint = "SPOTLIGHT: NEXT/BACK BUTTON  TOP SELECT  DOUBLE TOP CANCEL"
        frame.text(px + 2, py + ph - 1, _fit(hint, pw - 4), DIM, max_width=pw - 4)


__all__ = ["UpNextController"]

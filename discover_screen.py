"""Midnight Discover screen: recommendations, watchlist and acquisition UI."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from engine import (
    CYAN,
    DEFAULT,
    DIM,
    GREEN,
    RED,
    SELECT_BAR,
    SKY,
    WHITE,
    YELLOW,
    display_width,
)

SECTION_TITLES: Tuple[str, ...] = (
    "RECOMMENDED FOR YOU",
    "BECAUSE YOU WATCHED",
    "NEW EPISODES",
    "WATCHLIST",
    "RECENTLY ADDED",
    "FOLLOWED SERIES",
    "GENRE PREFERENCES",
    "BACKGROUND ACTIVITY",
    "DOWNLOAD MANAGER",
)
SECTION_KEYS: Tuple[str, ...] = (
    "recommended_for_you",
    "because_you_watched",
    "new_episodes",
    "watchlist",
    "recently_added",
    "followed_series",
    "genre_preferences",
    "background_activity",
    "download_manager",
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
        if display_width(candidate) <= max(6, width):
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


class DiscoverScreen:
    """Read-mostly Discover UI with Spotlight-friendly navigation."""

    def __init__(self, engine: Any, queue: Any = None, *, catalog_library_dir: str = "") -> None:
        self.engine = engine
        self.queue = queue
        self.catalog_library_dir = catalog_library_dir
        self.open = True
        self.section = 0
        self.selected = 0
        self._scroll = 0
        self.data: Dict[str, Any] = {}
        self.items: List[Dict[str, Any]] = []
        self.refresh()

    # -- data ---------------------------------------------------------------
    def close(self) -> None:
        self.open = False

    def set_section(self, index: int) -> None:
        self.section = max(0, min(len(SECTION_KEYS) - 1, int(index)))
        self.selected = 0
        self._scroll = 0
        self.refresh()

    def next_section(self, step: int) -> None:
        self.set_section((self.section + step) % len(SECTION_KEYS))

    def refresh(self) -> None:
        try:
            self.data = self.engine.section_data(limit=12)
        except Exception:
            self.data = {}
        self._build_items()
        if self.items:
            self.selected = max(0, min(len(self.items) - 1, self.selected))
        else:
            self.selected = 0

    def _build_items(self) -> None:
        key = SECTION_KEYS[self.section]
        items: List[Dict[str, Any]] = []
        if key == "recommended_for_you":
            items = list(self.data.get("recommended_for_you") or [])
        elif key == "because_you_watched":
            for section in self.data.get("because_you_watched") or []:
                for item in section.get("items") or []:
                    row = dict(item)
                    row["reason"] = section.get("title") or row.get("reason") or ""
                    items.append(row)
        elif key == "new_episodes":
            items = list(self.data.get("new_episodes") or [])
        elif key == "watchlist":
            items = list(self.data.get("watchlist") or [])
        elif key == "recently_added":
            items = list(self.data.get("recently_added") or [])
        elif key == "followed_series":
            for row in self.data.get("followed_series") or []:
                nxt = row.get("next")
                if nxt:
                    item = dict(nxt)
                    item["title"] = f"{row.get('series') or nxt.get('title')} - {nxt.get('title')}"
                    item["reason"] = f"{row.get('watched_count', 0)}/{row.get('total_episodes', 0)} watched"
                else:
                    item = {
                        "movie_id": "", "title": str(row.get("series") or "Series"),
                        "reason": f"{row.get('watched_count', 0)}/{row.get('total_episodes', 0)} watched - up to date",
                        "media_kind": "series",
                    }
                items.append(item)
        elif key == "genre_preferences":
            items = [
                {"movie_id": "", "title": str(row.get("genre") or ""), "reason": f"preference score {row.get('weight')}",
                 "media_kind": "preference"}
                for row in (self.data.get("genre_preferences") or [])
            ]
        elif key in ("background_activity", "download_manager"):
            if self.queue is not None:
                for task in self.queue.snapshot():
                    if key == "background_activity" and task.get("status") == "imported":
                        continue
                    item = dict(task)
                    item["movie_id"] = ""
                    item["title"] = str(task.get("title") or "Untitled")
                    item["reason"] = f"{task.get('status', '').upper()}  {int(round(float(task.get('progress') or 0) * 100))}%"
                    if task.get("error"):
                        item["reason"] += f"  {task.get('error')}"
                    item["media_kind"] = "acquisition"
                    items.append(item)
        self.items = items
        self.selected = max(0, min(len(self.items) - 1, self.selected)) if self.items else 0

    # -- actions ------------------------------------------------------------
    def _current(self) -> Optional[Dict[str, Any]]:
        if 0 <= self.selected < len(self.items):
            return self.items[self.selected]
        return None

    def _activate(self) -> Dict[str, Any]:
        item = self._current()
        if item is None:
            return {"action": "refresh"}
        if item.get("media_kind") == "acquisition":
            status = str(item.get("status") or "")
            task_id = str(item.get("task_id") or "")
            if status == "awaiting_approval":
                return {"action": "approve", "task_id": task_id}
            if status in ("approved", "paused"):
                return {"action": "process", "task_id": task_id}
            return {"action": "refresh"}
        movie_id = str(item.get("movie_id") or "")
        if not movie_id:
            return {"action": "refresh"}
        return {"action": "detail", "movie_id": movie_id}

    def _play(self) -> Dict[str, Any]:
        item = self._current()
        if item is None or not item.get("movie_id") or item.get("media_kind") == "acquisition":
            return {"action": "refresh"}
        return {"action": "play", "movie_id": str(item["movie_id"])}

    def handle_key(self, key: int) -> Optional[Dict[str, Any]]:
        if not self.open:
            return None
        if key in (27, ord("q"), ord("Q")):
            return {"action": "close"}
        if key in (curses_left(), ord("h"), ord("H")):
            self.next_section(-1)
            return {"action": "refresh"}
        if key in (curses_right(), 9, ord("l"), ord("L"), ord("["), ord("]")):
            self.next_section(-1 if key in (ord("["),) else 1)
            return {"action": "refresh"}
        if key in (curses_up(), ord("k"), ord("K")):
            if self.items:
                self.selected = (self.selected - 1) % len(self.items)
            return {"action": "refresh"}
        if key in (curses_down(), ord("j"), ord("J")):
            if self.items:
                self.selected = (self.selected + 1) % len(self.items)
            return {"action": "refresh"}
        if key in (10, 13, ord(" ")):
            return self._activate()
        if key in (ord("p"), ord("P")):
            return self._play()
        item = self._current()
        movie_id = str(item.get("movie_id") or "") if item else ""
        if key in (ord("w"), ord("W")) and movie_id:
            return {"action": "watchlist", "movie_id": movie_id}
        if key in (ord("f"), ord("F")) and movie_id:
            return {"action": "favorite", "movie_id": movie_id}
        if key in (ord("t"), ord("T")) and movie_id:
            return {"action": "thumb_up", "movie_id": movie_id}
        if key in (ord("d"), ord("D")) and movie_id:
            return {"action": "thumb_down", "movie_id": movie_id}
        if key in (ord("g"), ord("G")) and movie_id:
            return {"action": "follow", "movie_id": movie_id}
        if key in (ord("x"), ord("X")) and item and item.get("media_kind") == "acquisition":
            return {"action": "cancel", "task_id": str(item.get("task_id") or "")}
        if key in (ord("r"), ord("R")):
            return {"action": "refresh"}
        return None

    def handle_spotlight(self, kind: str) -> Optional[Dict[str, Any]]:
        if not self.open:
            return None
        kind = str(kind or "")
        if kind == "pointer_double":
            return {"action": "close"}
        if kind == "pointer_single":
            return self._activate()
        if kind in ("next", "back"):
            step = 1 if kind == "next" else -1
            if not self.items:
                self.next_section(step)
            elif step > 0 and self.selected >= len(self.items) - 1:
                self.next_section(1)
            elif step < 0 and self.selected <= 0:
                self.next_section(-1)
            else:
                self.selected = max(0, min(len(self.items) - 1, self.selected + step))
            return {"action": "refresh"}
        return None

    # -- rendering ----------------------------------------------------------
    def render(self, frame: Any) -> None:
        frame.clear()
        frame.bg_style = None
        w, h = frame.w, frame.h
        ascii_only = bool(getattr(frame, "ascii_only", False))
        marker = ">" if ascii_only else "▶"
        frame.text(1, 0, _fit(f"{marker} MATTFLIX DISCOVER", w - 2), YELLOW, max_width=w - 2)
        frame.text(1, 1, _fit(SECTION_TITLES[self.section], w - 2), CYAN, max_width=w - 2)
        # Section tabs (compact, current tab marked with brackets).
        tabs: List[str] = []
        for idx, title in enumerate(SECTION_TITLES):
            short = title.split(" ")[0] if w < 80 else title.title()
            tabs.append(f"[{short}]" if idx == self.section else short)
        frame.text(1, 2, _fit("  ".join(tabs), w - 2), DIM, max_width=w - 2)
        frame.hline(3, 0, w - 1, "=" if ascii_only else "─", DIM)

        top = 5
        list_h = max(1, h - top - 8)
        if self.selected < self._scroll:
            self._scroll = self.selected
        if self.selected >= self._scroll + list_h:
            self._scroll = self.selected - list_h + 1
        if not self.items:
            frame.text(2, top + 1, _fit("Nothing here yet. Watch, favorite or add to your watchlist to personalize Discover.", w - 4), DIM, max_width=w - 4)
        for row_idx, item in enumerate(self.items[self._scroll:self._scroll + list_h]):
            idx = self._scroll + row_idx
            y = top + row_idx
            title = str(item.get("title") or "Untitled")
            reason = str(item.get("reason") or "")
            badges = []
            if item.get("watchlisted"):
                badges.append("WATCHLIST")
            if item.get("favorite"):
                badges.append("FAVORITE")
            thumb = int(item.get("thumb") or 0)
            if thumb > 0:
                badges.append("THUMBS UP")
            elif thumb < 0:
                badges.append("THUMBS DOWN")
            if badges:
                reason = (reason + "  " + " ".join(badges)).strip()
            line = f"{title}" + (f"  ·  {reason}" if reason else "")
            if idx == self.selected:
                frame.fill(0, y, w, 1, " ", SELECT_BAR)
                frame.text(1, y, _fit(f"{marker} {line}", w - 2), SELECT_BAR, max_width=w - 2)
            else:
                frame.text(1, y, _fit(f"  {line}", w - 2), WHITE, max_width=w - 2)
        if self.items:
            item = self._current() or {}
            detail_y = max(top + list_h + 1, h - 7)
            meta = str(item.get("series") or "")
            if item.get("genres"):
                meta = (meta + "  ·  " if meta else "") + str(item.get("genres"))
            if meta:
                frame.text(2, detail_y, _fit(meta, w - 4), SKY, max_width=w - 4)
            detail = "Private and local. Uses your catalog, favorites, thumbs, watchlist and viewing history only."
            frame.text(2, detail_y + 1, _fit(detail, w - 4), DIM, max_width=w - 4)
        hint = "LEFT/RIGHT SECTION  UP/DOWN ITEM  ENTER OPEN/APPROVE/IMPORT  P PLAY  W WATCHLIST  F FAVORITE  T/D THUMB  ESC BACK"
        if ascii_only:
            hint = "LEFT/RIGHT SECTION  UP/DOWN ITEM  ENTER OPEN/APPROVE/IMPORT  P PLAY  W WATCHLIST  F FAVORITE  T/D THUMB  ESC BACK"
        frame.text(1, h - 2, _fit(hint, w - 2), CYAN, max_width=w - 2)
        frame.text(1, h - 1, _fit("SPOTLIGHT NEXT/BACK MOVES OR CHANGES SECTION  TOP SELECTS  DOUBLE TOP BACK", w - 2), DIM, max_width=w - 2)


def curses_up() -> int:
    try:
        import curses
        return int(curses.KEY_UP)
    except Exception:
        return 259


def curses_down() -> int:
    try:
        import curses
        return int(curses.KEY_DOWN)
    except Exception:
        return 258


def curses_left() -> int:
    try:
        import curses
        return int(curses.KEY_LEFT)
    except Exception:
        return 260


def curses_right() -> int:
    try:
        import curses
        return int(curses.KEY_RIGHT)
    except Exception:
        return 261


__all__ = ["DiscoverScreen", "SECTION_KEYS", "SECTION_TITLES"]

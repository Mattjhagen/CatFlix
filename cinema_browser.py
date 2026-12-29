"""CH 38 on-demand movie browser for MattFlix Cinema.

A lightweight, decoder-free library browser controlled by the keyboard or the
Spotlight remote.  It browses the private local catalog, searches titles,
resumes playback, shows recently watched movies and favorites, plays from the
beginning, and selects subtitle tracks.  Nothing on this screen starts FFmpeg,
an SSH fetch or a video decoder.
"""

from __future__ import annotations

import curses
import os
import signal
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from engine import (
    CYAN,
    DEFAULT,
    DIM,
    GREEN,
    ORANGE,
    RED,
    SELECT_BAR,
    SKY,
    WHITE,
    YELLOW,
    Frame,
    display_width,
)
from cinema import CinemaService, MovieEntry, CINEMA_CHANNEL_META_BY_KEY
from on_screen_keyboard import OnScreenKeyboard
from playback import PLAYBACK_LABELS

_TABS: Tuple[Tuple[str, str], ...] = (
    ("all", "ALL MOVIES"),
    ("resume", "RESUME"),
    ("recent", "RECENT"),
    ("favorites", "FAVORITES"),
    ("search", "SEARCH"),
    ("added", "ADDED"),
    ("series", "SERIES"),
    ("genres", "GENRES"),
)
_TAB_KEYS = [key for key, _label in _TABS]
_TAB_SHORT: Dict[str, str] = {
    "all": "ALL", "resume": "RES", "recent": "REC", "favorites": "FAV",
    "search": "FIND", "added": "NEW", "series": "TV", "genres": "GENRE",
}


def _fmt_duration(seconds: float) -> str:
    value = max(0, int(round(float(seconds))))
    hours, rem = divmod(value, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def _fit(text: str, width: int) -> str:
    if width <= 0:
        return ""
    value = str(text or "")
    while display_width(value) > width:
        value = value[:-1]
    return value


class CinemaBrowser:
    """Interactive full-screen on-demand browser for the Cinema service."""

    def __init__(self, service: CinemaService) -> None:
        self.service = service
        self.is_open = False
        self.section = "all"
        self.query = ""
        self.search_editing = False
        self.search_scope = "movies"
        self.on_screen_keyboard: Optional[OnScreenKeyboard] = None
        self._search_return_state: Optional[Tuple[str, str, int, int]] = None
        self.selected = 0
        self.scroll = 0
        self.message = ""
        self.message_until = 0.0
        self.t = 0.0
        self.playback_mode = "ascii"
        self.genre = ""
        self._whisper_thread: Optional[threading.Thread] = None
        self._whisper_procs: List[Any] = []
        self._whisper_lock = threading.Lock()

    # -- lifecycle -----------------------------------------------------------
    def open(self) -> None:
        self.is_open = True
        self.section = "all"
        self.query = ""
        self.search_editing = False
        self.search_scope = "movies"
        self._search_return_state = None
        if self.on_screen_keyboard is not None:
            self.on_screen_keyboard.close()
        self.selected = 0
        self.scroll = 0
        self.message = ""
        self.message_until = 0.0
        self.genre = ""
        # Local and synthetic libraries can be loaded immediately without
        # contacting R510.  A remote library uses the cached catalog here.
        if not self.service.movies() and self.service.can_refresh_local():
            try:
                self.service.refresh_catalog()
            except Exception as exc:
                self._set_message(f"CATALOG ERROR: {type(exc).__name__}", 3.0)

    def close(self) -> None:
        self.is_open = False
        self.search_editing = False
        if self.on_screen_keyboard is not None:
            self.on_screen_keyboard.close()
        with self._whisper_lock:
            procs = list(self._whisper_procs)
            self._whisper_procs.clear()
        for proc in procs:
            try:
                if proc.poll() is None:
                    os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
            except (OSError, ProcessLookupError, AttributeError):
                try:
                    proc.kill()
                except OSError:
                    pass
        thread = self._whisper_thread
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=0.3)
        self._whisper_thread = None

    def _register_whisper_proc(self, proc: Any) -> None:
        with self._whisper_lock:
            self._whisper_procs.append(proc)

    def _run_whisper(self, movie: MovieEntry) -> None:
        try:
            self.service.transcribe_movie(movie, register_proc=self._register_whisper_proc)
            self._set_message("WHISPER TRANSCRIPT READY - S SELECTS IT", 5.0)
        except Exception as exc:
            self._set_message(f"WHISPER FAILED: {type(exc).__name__}", 4.0)

    def start_whisper_for_selected(self) -> bool:
        """Start one explicit local Whisper transcription for the selected movie."""
        movie = self.selected_movie()
        if movie is None:
            self._set_message("NO MOVIE SELECTED")
            return False
        if not self.service.whisper_enabled:
            self._set_message("WHISPER OFF - SET CATFLIX_CINEMA_WHISPER=1", 3.0)
            return False
        if not self.service.whisper_supported():
            self._set_message("LOCAL WHISPER OR FFMPEG NOT FOUND", 3.0)
            return False
        if movie.source == "synthetic":
            self._set_message("SYNTHETIC TEST MOVIE HAS NO SPOKEN AUDIO", 3.0)
            return False
        thread = self._whisper_thread
        if thread is not None and thread.is_alive():
            self._set_message("WHISPER TRANSCRIPTION ALREADY RUNNING", 2.5)
            return False
        self._set_message("TRANSCRIBING ONE MOVIE WITH LOCAL WHISPER...", 4.0)
        worker = threading.Thread(target=self._run_whisper, args=(movie,), name="catflix-cinema-whisper", daemon=True)
        self._whisper_thread = worker
        worker.start()
        return True

    def _set_message(self, text: str, seconds: float = 2.2) -> None:
        self.message = str(text or "")
        self.message_until = time.monotonic() + max(0.2, float(seconds))

    def tick(self, dt: float) -> None:
        self.t += max(0.0, float(dt))
        if self.message and time.monotonic() >= self.message_until:
            self.message = ""

    # -- data helpers --------------------------------------------------------
    def items(self) -> List[MovieEntry]:
        if self.section == "search" and self.search_scope == "series":
            needle = " ".join(self.query.lower().split())
            return [
                movie for movie in self.service.section_movies("series")
                if not needle or needle in movie.series.lower() or needle in movie.title.lower()
            ]
        if self.section == "search" and self.search_scope == "movies":
            return [movie for movie in self.service.section_movies("search", self.query)
                    if movie.media_kind != "episode"]
        return self.service.section_movies(self.section, self.query)

    def selected_movie(self) -> Optional[MovieEntry]:
        items = self.items()
        if not items:
            return None
        self.selected = max(0, min(len(items) - 1, self.selected))
        return items[self.selected]

    def _clamp_selection(self) -> None:
        items = self.items()
        if not items:
            self.selected = 0
            self.scroll = 0
        else:
            self.selected = max(0, min(len(items) - 1, self.selected))

    def _set_section(self, section: str) -> None:
        if section not in _TAB_KEYS:
            return
        self.section = section
        self.selected = 0
        self.scroll = 0
        self.search_editing = False
        if section != "search":
            self.query = ""
        if section == "genres":
            genres = self.service.available_genres()
            if not self.service.genre_filter and genres:
                self.service.set_genre_filter(genres[0])
            self.genre = self.service.genre_filter

    def cycle_genre(self, step: int = 1) -> None:
        genres = self.service.available_genres()
        if not genres:
            self.service.set_genre_filter("")
            self.genre = ""
            self._set_message("NO GENRES AVAILABLE - METADATA OR TAGS NEEDED")
            return
        current = self.service.genre_filter or self.genre
        try:
            index = next(i for i, item in enumerate(genres) if item.lower() == current.lower())
        except StopIteration:
            index = 0 if step > 0 else len(genres) - 1
        else:
            index = (index + step) % len(genres)
        self.genre = self.service.set_genre_filter(genres[index])
        self.selected = 0
        self.scroll = 0
        self._set_message("GENRE: " + self.genre.upper())

    def _cycle_section(self, step: int) -> None:
        index = _TAB_KEYS.index(self.section) if self.section in _TAB_KEYS else 0
        self._set_section(_TAB_KEYS[(index + step) % len(_TAB_KEYS)])

    def _start_search(self) -> None:
        if self.search_editing:
            return
        self._search_return_state = (self.section, self.query, self.selected, self.scroll)
        if self.section == "series":
            self.search_scope = "series"
        elif self.section != "search":
            self.search_scope = "movies"
        if self.on_screen_keyboard is None:
            title = "TV SERIES SEARCH" if self.search_scope == "series" else "ON DEMAND SEARCH"
            self.on_screen_keyboard = OnScreenKeyboard(title)
        else:
            self.on_screen_keyboard.title = (
                "TV SERIES SEARCH" if self.search_scope == "series" else "ON DEMAND SEARCH"
            )
        self.query = ""
        self.section = "search"
        self.selected = 0
        self.scroll = 0
        self.search_editing = True
        self.on_screen_keyboard.open()

    def _cancel_search(self) -> None:
        if self.on_screen_keyboard is not None:
            self.on_screen_keyboard.close()
        saved = self._search_return_state
        self._search_return_state = None
        self.search_editing = False
        if saved is not None:
            self.section, self.query, self.selected, self.scroll = saved
        else:
            self.section = "all"
            self.query = ""
            self.selected = 0
            self.scroll = 0

    def _finish_search(self) -> None:
        self.query = self.on_screen_keyboard.capture() if self.on_screen_keyboard is not None else self.query
        if self.on_screen_keyboard is not None:
            self.on_screen_keyboard.close()
        self.search_editing = False
        self._search_return_state = None
        self.section = "search"
        self.selected = 0
        self.scroll = 0

    def _visible_rows(self, height: int) -> int:
        compact = height < 16
        return max(1, int(height) - (4 if compact else 6))

    def _ensure_visible(self, height: int) -> None:
        visible = self._visible_rows(height)
        if self.selected < self.scroll:
            self.scroll = self.selected
        elif self.selected >= self.scroll + visible:
            self.scroll = self.selected - visible + 1
        max_start = max(0, len(self.items()) - visible)
        self.scroll = max(0, min(max_start, self.scroll))

    # -- key handling --------------------------------------------------------
    def handle_key(self, key: int) -> Optional[Dict[str, Any]]:
        """Handle one key.  Returns an app action dict or None."""
        height = 30
        # -- search text entry ------------------------------------------------
        if self.search_editing:
            keyboard = self.on_screen_keyboard
            if keyboard is not None:
                action = keyboard.handle_key(key)
                if action == "submit":
                    self._finish_search()
                elif action == "cancel":
                    self._cancel_search()
                else:
                    self.query = keyboard.capture()
                return None

        if key == 27:
            return {"action": "close"}
        if key in (ord("q"), ord("Q")):
            return {"action": "close"}
        if key in (curses.KEY_UP, ord("k"), ord("K")):
            self.selected -= 1
            self._clamp_selection()
            return None
        if key in (curses.KEY_DOWN, ord("j"), ord("J")):
            self.selected += 1
            self._clamp_selection()
            return None
        if key == curses.KEY_PPAGE:
            self.selected -= 8
            self._clamp_selection()
            return None
        if key == curses.KEY_NPAGE:
            self.selected += 8
            self._clamp_selection()
            return None
        if key == curses.KEY_HOME:
            self.selected = 0
            return None
        if key == curses.KEY_END:
            self.selected = max(0, len(self.items()) - 1)
            return None
        if key == 9:  # Tab
            self._cycle_section(1)
            return None
        if key == curses.KEY_BTAB:
            self._cycle_section(-1)
            return None
        if key in (curses.KEY_LEFT,):
            self._cycle_section(-1)
            return None
        if key in (curses.KEY_RIGHT,):
            self._cycle_section(1)
            return None
        if ord("1") <= key <= ord("8"):
            self._set_section(_TAB_KEYS[key - ord("1")])
            return None
        if key in (ord("g"), ord("G")):
            if self.section != "genres":
                self._set_section("genres")
            else:
                self.cycle_genre(1)
            return None
        if key in (ord("d"), ord("D"), ord("i"), ord("I")):
            movie = self.selected_movie()
            if movie is None:
                self._set_message("NO MOVIE SELECTED")
                return None
            return {"action": "details", "movie_id": movie.movie_id}
        if key in (ord("/"),):
            self._start_search()
            return None
        if key in (ord("f"), ord("F")):
            movie = self.selected_movie()
            if movie is None:
                return None
            active = self.service.toggle_favorite(movie)
            self._set_message("FAVORITE ADDED" if active else "FAVORITE REMOVED")
            if self.section == "favorites":
                self._clamp_selection()
            return None
        if key in (ord("s"), ord("S")):
            movie = self.selected_movie()
            if movie is None:
                return None
            chosen = self.service.cycle_subtitle(movie, save=True)
            self._set_message("SUBTITLES: " + self.service.subtitle_label(movie, chosen).upper())
            return None
        if key in (ord("w"), ord("W")):
            self.start_whisper_for_selected()
            return None
        if key in (ord("p"), ord("P")):
            return {"action": "choose_mode"}
        if key in (ord("r"), ord("R")):
            if self.service.library.mode == "ssh":
                started = self.service.refresh_catalog_async()
                self._set_message("REFRESHING R510 CATALOG..." if started else "CATALOG REFRESH ALREADY RUNNING")
            else:
                try:
                    movies, status = self.service.refresh_catalog()
                    self._set_message(f"LIBRARY REFRESHED - {len(movies)} MOVIE(S)")
                except Exception as exc:
                    self._set_message(f"REFRESH ERROR: {type(exc).__name__}")
                self._clamp_selection()
            return None
        if key in (10, 13, curses.KEY_ENTER, ord(" ")):
            movie = self.selected_movie()
            if movie is None:
                self._set_message("NO MOVIE SELECTED")
                return None
            return {"action": "play", "movie_id": movie.movie_id, "from_beginning": False}
        if key in (ord("b"), ord("B")):
            movie = self.selected_movie()
            if movie is None:
                self._set_message("NO MOVIE SELECTED")
                return None
            return {"action": "play", "movie_id": movie.movie_id, "from_beginning": True}
        return None

    def handle_spotlight(self, kind: str) -> Optional[Dict[str, Any]]:
        if self.search_editing:
            keyboard = self.on_screen_keyboard
            if kind == "pointer_single":
                return self.handle_key(10)
            if kind == "pointer_double":
                return self.handle_key(27)
            if kind == "next":
                if keyboard is not None:
                    keyboard.move_focus_linear(1)
                return None
            if kind == "back":
                if keyboard is not None:
                    keyboard.move_focus_linear(-1)
                return None
            return None
        if kind == "next":
            return self.handle_key(curses.KEY_DOWN)
        if kind == "back":
            return self.handle_key(curses.KEY_UP)
        if kind == "pointer_single":
            return self.handle_key(10)
        if kind == "pointer_double":
            return self.handle_key(ord("f"))
        return None

    # -- drawing -------------------------------------------------------------
    def _draw_tabs(self, frame: Frame, y: int, width: int, x: int = 1) -> None:
        labels = [f" {index + 1}:{label} " for index, (_key, label) in enumerate(_TABS)]
        gap = 1
        total = sum(len(text) for text in labels) + gap * (len(labels) - 1)
        if total > width:
            labels = [
                f" {index + 1}:{_TAB_SHORT.get(key, label)} "
                for index, (key, label) in enumerate(_TABS)
            ]
            gap = 0
        cx = x
        for (key, _label), text in zip(_TABS, labels):
            style = SELECT_BAR if key == self.section else SKY
            if cx + len(text) > x + width:
                break
            frame.text(cx, y, text, style, max_width=width - (cx - x))
            cx += len(text) + gap

    def _draw_info_panel(self, frame: Frame, x: int, y: int, width: int, height: int, movie: Optional[MovieEntry]) -> None:
        if width < 8 or height < 2:
            return
        frame.box(x, y, width, height, YELLOW, double=False)
        inner_x, inner_y = x + 2, y + 1
        inner_w = max(4, width - 4)
        lines: List[Tuple[str, int]] = []
        if movie is None:
            lines.append(("NO MOVIE SELECTED", YELLOW))
            lines.append(("", DEFAULT))
            lines.append(("Browse with UP/DOWN.", SKY))
            lines.append(("Press / to search titles.", SKY))
            lines.append(("ENTER plays or resumes.", SKY))
            lines.append(("B plays from beginning.", SKY))
            lines.append(("P changes playback mode.", SKY))
        else:
            title = movie.title
            lines.append((_fit(title, inner_w), YELLOW))
            source = "SYNTHETIC TEST FOOTAGE" if movie.source == "synthetic" else "LOCAL AUTHORIZED LIBRARY"
            lines.append((_fit(source, inner_w), GREEN if movie.source == "synthetic" else SKY))
            duration = movie.effective_duration
            duration_text = _fmt_duration(duration) + ("" if movie.duration_known else " (EST)")
            lines.append((_fit("DURATION: " + duration_text, inner_w), WHITE))
            entry = self.service.state.entry(movie.movie_id)
            if entry and float(entry.get("position") or 0.0) > 0.5:
                pos = float(entry.get("position") or 0.0)
                state = "FINISHED" if entry.get("finished") else "RESUME"
                lines.append((_fit(f"{state}: {_fmt_duration(pos)} / {_fmt_duration(duration)}", inner_w), CYAN if not entry.get("finished") else GREEN))
                fraction = self.service.progress_fraction(movie)
                bar_w = max(4, inner_w - 5)
                filled = int(round(bar_w * fraction))
                lines.append(("[" + "#" * filled + "-" * (bar_w - filled) + "]", SKY))
            else:
                lines.append(("NOT STARTED", DIM))
            lines.append(("FAVORITE: " + ("YES" if self.service.state.is_favorite(movie.movie_id) else "NO"), ORANGE if self.service.state.is_favorite(movie.movie_id) else DIM))
            track_label = self.service.subtitle_label(movie).upper()
            lines.append((_fit("SUBTITLES: " + track_label, inner_w), WHITE))
            if self.service.subtitle_tracks(movie):
                lines.append((_fit("F/S CYCLES SUBTITLE TRACK", inner_w), DIM))
            else:
                lines.append(("NO SUBTITLE TRACKS FOUND", DIM))
            if self.service.whisper_enabled and movie.source != "synthetic":
                lines.append(("W: LOCAL WHISPER ONE MOVIE", DIM))
            lines.append(("", DEFAULT))
            if movie.media_kind == "episode" and movie.series:
                lines.append((_fit(f"S{int(movie.season or 0):02d}E{int(movie.episode or 0):02d} {movie.series.upper()}", inner_w), CYAN))
            if movie.genres:
                lines.append((_fit("GENRE: " + ", ".join(movie.genres).upper(), inner_w), SKY))
            lines.append(("PLAYBACK: " + PLAYBACK_LABELS.get(self.playback_mode, self.playback_mode).upper(), CYAN))
            lines.append(("ENTER: PLAY  D: DETAILS", CYAN))
            lines.append(("B: BEGIN  F: FAV  S: SUBS  P: MODE", CYAN))
        for offset, (text, style) in enumerate(lines):
            if offset >= height - 2:
                break
            frame.text(inner_x, inner_y + offset, _fit(text, inner_w), style, max_width=inner_w)

    def render(self, frame: Frame) -> None:
        """Draw the complete on-demand browser on a true black background."""
        w, h = frame.w, frame.h
        frame.fill(0, 0, w, h, " ", DEFAULT)
        frame.bg_style = None
        if w < 20 or h < 6:
            frame.text(0, 0, _fit("MATTFLIX CINEMA", w), YELLOW)
            return

        movie = self.selected_movie()
        movies_count = len(self.service.movies())
        # Header.
        brand = "> MATTFLIX CINEMA" if frame.ascii_only else "▶ MATTFLIX CINEMA"
        frame.text(1, 0, brand, YELLOW, max_width=max(0, w - 2))
        center = "ON-DEMAND MOVIE BROWSER"
        if w >= len(brand) + len(center) + 10:
            frame.text((w - len(center)) // 2, 0, center, CYAN, max_width=len(center))
        right = f"{movies_count} MOVIE(S)"
        if w >= len(brand) + len(right) + 4:
            frame.text(w - len(right) - 1, 0, right, SKY, max_width=len(right))

        # Tabs and search line.
        if h >= 3:
            self._draw_tabs(frame, 1, w - 2)
        search_y = 2 if h >= 7 else 1
        if self.section == "search" or self.search_editing:
            prompt = "SEARCH: " + self.query + ("_" if self.search_editing and int(self.t * 2.5) % 2 == 0 else "")
            frame.text(1, search_y, _fit(prompt, w - 2), YELLOW if self.search_editing else SKY, max_width=w - 2)
            if self.search_editing and w >= 46:
                hint = "TYPE TITLE  ENTER SHOW  ESC CANCEL"
                frame.text(w - len(hint) - 1, search_y, hint, DIM, max_width=len(hint))
        elif self.section == "genres":
            genre = self.service.genre_filter or "NONE"
            frame.text(1, search_y, _fit("GENRE: " + genre.upper() + "  (G NEXT GENRE)", w - 2), SKY, max_width=w - 2)
        else:
            source_text = self.service.source_summary
            frame.text(1, search_y, _fit("LIBRARY: " + source_text, w - 2), DIM, max_width=w - 2)

        # Layout.
        compact = w < 72 or h < 18
        list_top = 4 if h >= 10 else 3
        footer_y = h - 1
        hint_y = h - 2
        if compact:
            info_h = 0
            list_w = w - 2
            list_h = max(1, hint_y - list_top - (0 if h < 12 else 0))
            list_x = 1
            info_x = 1
        else:
            list_x = 1
            list_w = max(24, w - 35)
            info_x = w - 31
            info_y = list_top
            info_h = max(4, min(21, hint_y - list_top - 1))
            frame.vline(info_x - 1, list_top, hint_y - 1, "|" if frame.ascii_only else "│", DIM)
            self._draw_info_panel(frame, info_x, info_y, 30, info_h, movie)
            list_h = max(1, hint_y - list_top)

        frame.hline(max(0, list_top - 1), 0, w - 1, "-" if frame.ascii_only else "─", DIM)
        items = self.items()
        if not items:
            if self.search_editing:
                message = "TYPE A MOVIE TITLE, THEN PRESS ENTER"
            elif self.section == "search":
                message = "NO MOVIES MATCH YOUR SEARCH"
            elif self.section == "resume":
                message = "NO MOVIES TO RESUME YET"
            elif self.section == "recent":
                message = "NO RECENTLY WATCHED MOVIES YET"
            elif self.section == "favorites":
                message = "NO FAVORITES YET - PRESS F ON A MOVIE"
            elif self.section == "added":
                message = "NO RECENTLY ADDED MEDIA YET"
            elif self.section == "series":
                message = "NO TV SERIES OR EPISODES IN THIS LIBRARY"
            elif self.section == "genres":
                message = "NO TITLES WITH THIS GENRE YET"
            elif not self.service.library.configured:
                message = "CINEMA LIBRARY NOT CONFIGURED - SET CATFLIX_CINEMA_REMOTE_ROOT OR CATFLIX_CINEMA_LOCAL_DIR"
            else:
                message = "NO AUTHORIZED MOVIES IN THIS LIBRARY"
            y = list_top + 1
            for line in _wrap_text(message, max(10, list_w - 2))[:3]:
                if y >= footer_y:
                    break
                frame.text(list_x + 1, y, line, YELLOW if not items else SKY, max_width=list_w - 2)
                y += 1
            if h >= 12 and list_top + 4 < hint_y:
                frame.text(list_x + 1, list_top + 4, _fit("STATUS: " + self.service.status, list_w - 2), DIM, max_width=list_w - 2)
        else:
            self.selected = max(0, min(len(items) - 1, self.selected))
            if compact:
                visible = max(1, list_h)
            else:
                visible = max(1, list_h)
            if self.selected < self.scroll:
                self.scroll = self.selected
            elif self.selected >= self.scroll + visible:
                self.scroll = self.selected - visible + 1
            self.scroll = max(0, min(max(0, len(items) - visible), self.scroll))
            for row in range(visible):
                idx = self.scroll + row
                if idx >= len(items):
                    break
                entry = items[idx]
                y = list_top + row
                if y >= hint_y:
                    break
                is_sel = idx == self.selected
                fav = "*" if self.service.state.is_favorite(entry.movie_id) else " "
                progress = self.service.progress_fraction(entry)
                progress_text = ""
                if progress > 0.0:
                    progress_text = f"{int(progress * 100):2d}%"
                dur = _fmt_duration(entry.effective_duration)
                right_w = max(len(dur), len(progress_text)) + 1
                title_w = max(4, list_w - right_w - 5)
                title = _fit(entry.title, title_w)
                if is_sel:
                    frame.fill(list_x, y, list_w, 1, " ", SELECT_BAR)
                    line = f"> {fav} {title}"
                    frame.text(list_x, y, _fit(line, list_w), SELECT_BAR, max_width=list_w)
                    if progress_text:
                        frame.text(list_x + list_w - len(progress_text) - 1, y, progress_text, SELECT_BAR, max_width=len(progress_text))
                    else:
                        frame.text(list_x + list_w - len(dur) - 1, y, dur, SELECT_BAR, max_width=len(dur))
                else:
                    frame.text(list_x, y, _fit(f"  {fav} {title}", list_w - right_w), WHITE, max_width=list_w - right_w)
                    right_text = progress_text or dur
                    frame.text(list_x + list_w - len(right_text), y, right_text, GREEN if progress_text else SKY, max_width=len(right_text))
            if len(items) > visible and w >= 30:
                more = f"{self.selected + 1}/{len(items)}"
                frame.text(max(list_x + list_w - len(more), list_x), max(0, list_top - 1), more, DIM, max_width=len(more))

        # Compact info strip under the list on narrow/short terminals.
        if compact and movie is not None and hint_y - 1 > list_top + min(visible, len(items)) + 1:
            iy = min(hint_y - 3, list_top + min(visible, len(items)) + 1)
            summary = f"{movie.title} | {_fmt_duration(movie.effective_duration)} | SUBS: {self.service.subtitle_label(movie)}"
            frame.text(1, iy, _fit(summary, w - 2), SKY, max_width=w - 2)

        # Footer message, controls and Spotlight hint.
        if self.message:
            frame.text(1, hint_y, _fit(self.message, w - 2), YELLOW, max_width=w - 2)
        else:
            controls = "UP/DN MOVE ENTER PLAY D DETAILS F FAV P MODE B BEGIN S SUBS / SEARCH ESC"
            if w < len(controls) + 2:
                controls = "UP/DN ENTER D DETAILS F FAV S SUBS / ESC"
            frame.text(1, hint_y, _fit(controls, w - 2), CYAN, max_width=w - 2)
        footer = "SPOTLIGHT: NEXT/BACK MOVE | TOP SELECT | DOUBLE TOP FAVORITE"
        if w < len(footer) + 2:
            footer = "SPOTLIGHT: CHOOSE A MOVIE"
        frame.text(1, footer_y, _fit(footer, w - 2), DIM, max_width=w - 2)
        if self.search_editing and self.on_screen_keyboard is not None:
            self.on_screen_keyboard.render(frame)


def _wrap_text(text: str, width: int) -> List[str]:
    width = max(4, int(width))
    words = str(text or "").split()
    lines: List[str] = []
    current = ""
    for word in words:
        if not current:
            current = word
        elif len(current) + 1 + len(word) <= width:
            current += " " + word
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines or [""]

"""Milestone 5 Midnight movie/series detail page.

A full-screen, true-black detail page with an ANSI poster preview, title,
synopsis, year/runtime/rating, genres, director/cast, watch/resume, trailer,
favorite, player selection, subtitles, TV season/episode selection and manual
metadata-match correction.  Missing TMDB credentials or offline failures fall
back honestly to local library information.
"""

from __future__ import annotations

import curses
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
from artwork import poster_cells
from playback import PLAYBACK_LABELS


def _fit(text: Any, width: int) -> str:
    value = str(text or "")
    if width <= 0:
        return ""
    while display_width(value) > width:
        value = value[:-1]
    return value


def _wrap(text: Any, width: int, limit: int = 6) -> List[str]:
    width = max(4, int(width))
    words = str(text or "").split()
    lines: List[str] = []
    current = ""
    for word in words:
        candidate = word if not current else current + " " + word
        if display_width(candidate) <= width:
            current = candidate
            continue
        if current:
            lines.append(current)
        current = word
        if len(lines) >= limit:
            break
    if current and len(lines) < limit:
        lines.append(current)
    return [_fit(line, width) for line in lines[:limit]]


def _fmt_runtime(minutes: int) -> str:
    value = max(0, int(minutes or 0))
    if value <= 0:
        return ""
    hours, mins = divmod(value, 60)
    return f"{hours}H {mins:02d}M" if hours else f"{mins} MIN"


class MediaDetail:
    """Interactive detail page over a Cinema library item."""

    def __init__(self, service: Any, metadata_service: Any, *, playback_mode: str = "ascii") -> None:
        self.service = service
        self.metadata_service = metadata_service
        self.playback_mode = playback_mode
        self.is_open = False
        self.movie: Any = None
        self.base_movie: Any = None
        self.record: Any = None
        self.lookup_status = "none"
        self.lookup_message = ""
        self.candidates: Tuple[Any, ...] = ()
        self.episodes: List[Any] = []
        self.season_numbers: List[int] = []
        self.season_index = 0
        self.season_episodes: List[Any] = []
        self.episode_index = 0
        self.mode = "browse"  # browse | match_query | match_choose
        self.match_query = ""
        self.match_media_type = "movie"
        self.match_candidates: List[Any] = []
        self.match_index = 0
        self.message = ""
        self.message_until = 0.0
        self.t = 0.0
        self._poster_cache: Optional[Tuple[str, int, int, bool, List[List[Tuple[str, int]]]]] = None

    # -- lifecycle -----------------------------------------------------------
    def open(self, movie_id: str) -> bool:
        movie = self.service.find_movie(movie_id)
        if movie is None:
            return False
        self.movie = movie
        self.base_movie = movie
        self.is_open = True
        self.mode = "browse"
        self.match_query = ""
        self.match_candidates = []
        self.match_index = 0
        self.message = ""
        self._poster_cache = None
        self._setup_series(movie)
        self._load_metadata(refresh=False)
        return True

    def _setup_series(self, movie: Any) -> None:
        self.episodes = []
        self.season_numbers = []
        self.season_episodes = []
        self.season_index = 0
        self.episode_index = 0
        if not (getattr(movie, "media_kind", "") == "episode" and getattr(movie, "series", "")):
            return
        episodes = [
            item for item in self.service.movies()
            if getattr(item, "media_kind", "") == "episode"
            and str(getattr(item, "series", "")).lower() == str(movie.series).lower()
        ]
        episodes.sort(key=lambda m: (int(m.season or 0), int(m.episode or 0), m.title.lower(), m.movie_id))
        self.episodes = episodes
        self.season_numbers = sorted({int(item.season or 0) for item in episodes})
        self._select_episode(movie.movie_id)

    def _select_episode(self, movie_id: str) -> None:
        if not self.episodes:
            return
        for season in self.season_numbers:
            items = [item for item in self.episodes if int(item.season or 0) == season]
            for idx, item in enumerate(items):
                if item.movie_id == movie_id:
                    self.season_index = self.season_numbers.index(season)
                    self.season_episodes = items
                    self.episode_index = idx
                    self.movie = item
                    return

    def _set_season_index(self, index: int) -> None:
        if not self.episodes or not self.season_numbers:
            return
        self.season_index = max(0, min(len(self.season_numbers) - 1, index))
        season = self.season_numbers[self.season_index]
        self.season_episodes = [item for item in self.episodes if int(item.season or 0) == season]
        self.episode_index = 0
        if self.season_episodes:
            self.movie = self.season_episodes[0]
        self._load_metadata(refresh=False)

    def _move_episode(self, step: int) -> None:
        if not self.season_episodes:
            return
        self.episode_index = (self.episode_index + step) % len(self.season_episodes)
        self.movie = self.season_episodes[self.episode_index]

    def _load_metadata(self, *, refresh: bool) -> None:
        try:
            lookup = self.metadata_service.lookup(self.base_movie, refresh=refresh)
        except Exception:
            lookup = None
        if lookup is None:
            self.record = None
            self.lookup_status = "unavailable"
            self.lookup_message = "METADATA UNAVAILABLE"
            self.candidates = ()
            return
        self.record = lookup.record
        self.lookup_status = lookup.status
        self.lookup_message = lookup.message
        self.candidates = tuple(lookup.candidates)
        if self.record is not None and getattr(self.record, "media_type", "") == "tv":
            season = int(getattr(self.movie, "season", 0) or 0)
            if season > 0:
                ensure = getattr(self.metadata_service, "ensure_season", None)
                if callable(ensure):
                    try:
                        self.record = ensure(self.record, season)
                    except Exception:
                        pass
            self._apply_metadata_genres()

    def _apply_metadata_genres(self) -> None:
        if self.record is None or not getattr(self.record, "genres", ()):
            return
        setter = getattr(self.service, "set_movie_genres", None)
        if callable(setter):
            try:
                setter(self.base_movie, self.record.genres)
            except Exception:
                pass

    def close(self) -> None:
        self.is_open = False
        self.mode = "browse"

    def tick(self, dt: float) -> None:
        self.t += max(0.0, float(dt))
        if self.message and time.monotonic() >= self.message_until:
            self.message = ""

    def _set_message(self, text: str, seconds: float = 2.5) -> None:
        self.message = str(text or "")
        self.message_until = time.monotonic() + max(0.2, float(seconds))

    # -- target helpers ------------------------------------------------------
    def target_movie(self) -> Any:
        return self.movie if self.movie is not None else self.base_movie

    def is_series(self) -> bool:
        return bool(self.season_numbers)

    def _selected_episode_info(self) -> Optional[Dict[str, Any]]:
        if self.record is None or not self.is_series() or self.movie is None:
            return None
        try:
            return self.record.episode(int(self.movie.season or 0), int(self.movie.episode or 0))
        except Exception:
            return None

    def _selected_season_info(self) -> Any:
        if self.record is None or self.movie is None or not self.is_series():
            return None
        try:
            return self.record.season(int(self.movie.season or 0))
        except Exception:
            return None

    # -- input ---------------------------------------------------------------
    def handle_key(self, key: int) -> Optional[Dict[str, Any]]:
        if not self.is_open:
            return None
        if self.mode == "match_query":
            return self._handle_match_query_key(key)
        if self.mode == "match_choose":
            return self._handle_match_choose_key(key)
        if key in (27, ord("q"), ord("Q")):
            return {"action": "close"}
        if self.is_series() and key in (curses.KEY_LEFT, ord("h"), ord("H")):
            self._set_season_index(self.season_index - 1)
            return None
        if self.is_series() and key in (curses.KEY_RIGHT, ord("l"), ord("L")):
            self._set_season_index(self.season_index + 1)
            return None
        if self.is_series() and key in (curses.KEY_UP, ord("k"), ord("K")):
            self._move_episode(-1)
            return None
        if self.is_series() and key in (curses.KEY_DOWN, ord("j"), ord("J")):
            self._move_episode(1)
            return None
        if key in (10, 13, curses.KEY_ENTER, ord(" "), ord("r"), ord("R")):
            target = self.target_movie()
            if target is None:
                return None
            return {"action": "play", "movie_id": target.movie_id, "from_beginning": False}
        if key in (ord("b"), ord("B")):
            target = self.target_movie()
            if target is None:
                return None
            return {"action": "play", "movie_id": target.movie_id, "from_beginning": True}
        if key in (ord("f"), ord("F")):
            target = self.target_movie()
            if target is None:
                return None
            active = self.service.toggle_favorite(target)
            self._set_message("FAVORITE ADDED" if active else "FAVORITE REMOVED")
            return None
        if key in (ord("s"), ord("S")):
            target = self.target_movie()
            if target is None:
                return None
            chosen = self.service.cycle_subtitle(target, save=True)
            self._set_message("SUBTITLES: " + self.service.subtitle_label(target, chosen).upper())
            return None
        if key in (ord("t"), ord("T")):
            url = getattr(self.record, "trailer_url", "") if self.record is not None else ""
            if not url:
                self._set_message("NO OFFICIAL TRAILER LINK AVAILABLE")
                return None
            return {"action": "trailer", "url": url, "title": getattr(self.record, "trailer_name", "") or "Official Trailer"}
        if key in (ord("v"), ord("V")):
            path = self._poster_path()
            if not path:
                self._set_message("NO GRAPHICAL ARTWORK AVAILABLE")
                return None
            return {"action": "artwork", "path": path, "title": getattr(self.record, "display_title", "Artwork")}
        if key in (ord("p"), ord("P")):
            return {"action": "choose_mode"}
        if key in (ord("o"), ord("O")):
            target = self.target_movie()
            if target is None:
                return None
            title = getattr(self.base_movie, "title", "") or getattr(target, "title", "Movie")
            return {"action": "play_on", "movie_id": target.movie_id, "title": title}
        if key in (ord("m"), ord("M")):
            if not getattr(self.metadata_service, "configured", False):
                self._set_message("TMDB KEY NOT SET - SET CATFLIX_TMDB_API_KEY")
                return None
            self.mode = "match_query"
            self.match_media_type = self.metadata_service._media_type_for(self.base_movie)
            self.match_query = ""
            default_query = ""
            if self.record is not None:
                default_query = getattr(self.record, "display_title", "") or ""
            if not default_query:
                default_query = str(getattr(self.base_movie, "series", "") or getattr(self.base_movie, "title", "") or "")
            self.match_query = _fit(default_query, 40)
            return None
        return None

    def _handle_match_query_key(self, key: int) -> Optional[Dict[str, Any]]:
        if key == 27:
            self.mode = "browse"
            return None
        if key in (10, 13, curses.KEY_ENTER):
            query = self.match_query.strip()
            if not query:
                self._set_message("TYPE A TITLE TO SEARCH TMDB")
                return None
            results = self.metadata_service.search_candidates(
                query, self.match_media_type, None,
            )
            if not results:
                self.mode = "browse"
                self._set_message("NO TMDB RESULTS - CHECK KEY OR NETWORK", 3.0)
                return None
            self.match_candidates = list(results)
            self.match_index = 0
            self.mode = "match_choose"
            return None
        if key in (curses.KEY_BACKSPACE, 127, 8):
            self.match_query = self.match_query[:-1]
            return None
        if 32 <= key <= 126 and len(self.match_query) < 48:
            self.match_query += chr(key)
            return None
        return None

    def _handle_match_choose_key(self, key: int) -> Optional[Dict[str, Any]]:
        if key == 27:
            self.mode = "browse"
            return None
        if not self.match_candidates:
            self.mode = "browse"
            return None
        if key in (curses.KEY_UP, ord("k"), ord("K")):
            self.match_index = (self.match_index - 1) % len(self.match_candidates)
            return None
        if key in (curses.KEY_DOWN, ord("j"), ord("J")):
            self.match_index = (self.match_index + 1) % len(self.match_candidates)
            return None
        if key in (10, 13, curses.KEY_ENTER, ord(" ")):
            candidate = self.match_candidates[self.match_index]
            result = self.metadata_service.set_manual_match(
                self.base_movie, candidate.tmdb_id, candidate.media_type,
            )
            self.mode = "browse"
            self._poster_cache = None
            self.record = result.record
            self.lookup_status = result.status
            self.lookup_message = result.message
            self.candidates = tuple(result.candidates)
            if result.record is not None and getattr(result.record, "media_type", "") == "tv" and self.movie is not None:
                ensure = getattr(self.metadata_service, "ensure_season", None)
                if callable(ensure):
                    try:
                        self.record = ensure(self.record, int(self.movie.season or 0))
                    except Exception:
                        pass
            self._apply_metadata_genres()
            if result.record is not None:
                self._set_message("MANUAL MATCH SAVED")
            else:
                self._set_message(result.message or "MANUAL MATCH FAILED")
            return None
        return None

    def handle_spotlight(self, kind: str) -> Optional[Dict[str, Any]]:
        if kind == "next":
            return self.handle_key(curses.KEY_DOWN if self.mode != "match_query" else 0)
        if kind == "back":
            return self.handle_key(curses.KEY_UP if self.mode != "match_query" else 0)
        if kind in ("pointer_single", "pointer_double"):
            if self.mode == "match_choose":
                return self.handle_key(10)
            if self.mode == "match_query":
                return self.handle_key(10)
            return self.handle_key(10)
        return None

    # -- drawing -------------------------------------------------------------
    def _poster_for(self, path: str, cols: int, rows: int, ascii_only: bool) -> List[List[Tuple[str, int]]]:
        key = (path, cols, rows, ascii_only)
        if self._poster_cache is not None and self._poster_cache[:4] == key:
            return self._poster_cache[4]
        cells = poster_cells(path, cols, rows, ascii_only=ascii_only) if path else []
        self._poster_cache = (*key, cells)
        return cells

    def _poster_path(self) -> str:
        if self.record is None:
            return ""
        try:
            return self.metadata_service.artwork_path(self.record, "poster")
        except Exception:
            return ""

    def _draw_poster(self, frame: Frame, x: int, y: int, width: int, height: int) -> None:
        if width < 4 or height < 2:
            return
        frame.box(x, y, width, height, DIM, double=False)
        inner_x, inner_y = x + 1, y + 1
        inner_w, inner_h = width - 2, height - 2
        if inner_w <= 0 or inner_h <= 0:
            return
        path = self._poster_path()
        cells = self._poster_for(path, inner_w, inner_h, bool(frame.ascii_only))
        if not cells:
            placeholder = [
                " +------+ ",
                " |  NO  | ",
                " | ART  | ",
                " | POST | ",
                " +------+ ",
            ]
            for oy, line in enumerate(placeholder[:inner_h]):
                frame.text(inner_x + max(0, (inner_w - len(line)) // 2), inner_y + oy, _fit(line, inner_w), DIM, max_width=inner_w)
            frame.text(inner_x, inner_y + inner_h - 1, _fit("POSTER N/A", inner_w), DIM, max_width=inner_w)
            return
        for oy, row in enumerate(cells[:inner_h]):
            for ox, (ch, style) in enumerate(row[:inner_w]):
                frame.put(inner_x + ox, inner_y + oy, ch, style)
        # Attribution tag in the bottom border area when space permits.
        tag = "ART: TMDB" if self.record is not None and getattr(self.record, "source", "") == "tmdb" else ("SAMPLE" if self.record is not None and getattr(self.record, "source", "") == "synthetic" else "")
        if tag and width >= len(tag) + 4:
            frame.text(x + width - len(tag) - 2, y, " " + tag + " ", DIM, max_width=len(tag) + 2)

    def render(self, frame: Frame) -> None:
        w, h = frame.w, frame.h
        frame.clear()
        frame.bg_style = None
        ascii_only = bool(getattr(frame, "ascii_only", False))
        if w < 24 or h < 8:
            frame.text(0, 0, _fit("MATTFLIX CINEMA DETAIL", w), YELLOW)
            return
        movie = self.target_movie()
        record = self.record
        brand = "> MATTFLIX CINEMA" if ascii_only else "▶ MATTFLIX CINEMA"
        frame.text(1, 0, _fit(brand, max(4, w - 24)), YELLOW, max_width=max(4, w - 24))
        source_badge = {
            "matched": "TMDB", "synthetic": "SAMPLE", "ambiguous": "MATCH?",
            "review": "REVIEW", "unavailable": "OFFLINE", "none": "LOCAL",
        }.get(self.lookup_status, "LOCAL")
        badge_style = GREEN if self.lookup_status in ("matched", "synthetic") else (ORANGE if self.lookup_status in ("ambiguous", "review") else DIM)
        if w >= 40:
            frame.text(w - len(source_badge) - 2, 0, source_badge, badge_style, max_width=len(source_badge))
        title = (record.display_title if record is not None else getattr(movie, "title", "Untitled"))
        frame.text(1, 1, _fit(str(title).upper(), w - 2), YELLOW, max_width=w - 2)
        frame.hline(2, 0, w - 1, "-" if ascii_only else "─", DIM)

        if w < 58 or h < 18:
            self._render_compact(frame, movie, record, ascii_only)
            return

        left_w = max(18, min(24, int(w * 0.25)))
        poster_h = min(14, max(8, h - 15))
        self._draw_poster(frame, 1, 3, left_w, poster_h)
        rx = left_w + 3
        rw = max(16, w - rx - 2)

        # Metadata column.
        meta_parts: List[str] = []
        if record is not None:
            if getattr(record, "year", 0):
                meta_parts.append(str(record.year))
            runtime = _fmt_runtime(getattr(record, "runtime", 0))
            if runtime:
                meta_parts.append(runtime)
            if getattr(record, "rating", 0.0):
                meta_parts.append(f"RATING {float(record.rating):.1f}")
            if getattr(record, "source", "") == "synthetic":
                meta_parts.append("FICTIONAL SAMPLE")
        elif movie is not None:
            meta_parts.append(f"{int(movie.season or 0):02d}x{int(movie.episode or 0):02d}" if movie.media_kind == "episode" else "LOCAL LIBRARY")
        y = 3
        if meta_parts:
            frame.text(rx, y, _fit(" · ".join(meta_parts), rw), WHITE, max_width=rw)
            y += 1
        genres = tuple(getattr(record, "genres", ()) or ()) if record is not None else tuple(getattr(movie, "genres", ()) or ())
        if genres:
            frame.text(rx, y, _fit("GENRE: " + ", ".join(genres).upper(), rw), SKY, max_width=rw)
            y += 1
        directors = tuple(getattr(record, "directors", ()) or ()) if record is not None else ()
        if directors:
            frame.text(rx, y, _fit("DIR: " + ", ".join(directors).upper(), rw), CYAN, max_width=rw)
            y += 1
        cast = tuple(getattr(record, "cast", ()) or ()) if record is not None else ()
        if cast:
            names = ", ".join(name for name, _role in cast[:4])
            frame.text(rx, y, _fit("CAST: " + names, rw), WHITE, max_width=rw)
            y += 1
        y += 1
        overview = getattr(record, "overview", "") if record is not None else ""
        if overview:
            for line in _wrap(overview, rw, 5):
                if y >= poster_h + 3 - (2 if self.is_series() else 0):
                    break
                frame.text(rx, y, line, WHITE, max_width=rw)
                y += 1
        elif self.lookup_status == "ambiguous":
            for line in _wrap("Several TMDB titles match. Press M to choose the correct one.", rw, 2):
                if y < h - 10:
                    frame.text(rx, y, line, ORANGE, max_width=rw)
                    y += 1
        elif self.lookup_status == "review":
            hint = "Suggestion needs owner review. Press M to search or confirm."
            if self.candidates:
                top = self.candidates[0]
                hint = f"Suggested: {top.title} ({top.year or '----'}) - {int(round(float(getattr(top, 'confidence', 0.0) or 0.0) * 100))}% confidence. Press M to review."
            for line in _wrap(hint, rw, 2):
                if y < h - 10:
                    frame.text(rx, y, line, ORANGE, max_width=rw)
                    y += 1
        else:
            for line in _wrap(self.lookup_message or "Local library metadata only.", rw, 2):
                if y < h - 10:
                    frame.text(rx, y, line, DIM, max_width=rw)
                    y += 1

        # Episode/season panel for series, or trailer/attribution for movies.
        panel_y = poster_h + 4
        footer_y = h - 1
        hint_y = h - 2
        if self.is_series() and movie is not None:
            season_info = self._selected_season_info()
            season = int(movie.season or 0)
            frame.hline(panel_y - 1, 0, w - 1, "-" if ascii_only else "─", DIM)
            season_label = f"S{season:02d}"
            if season_info is not None and getattr(season_info, "name", ""):
                season_label += " · " + str(season_info.name)
            header = f"SEASON {season_label}  < > CHANGE SEASON   ^v EPISODE"
            frame.text(1, panel_y, _fit(header, w - 2), YELLOW, max_width=w - 2)
            max_rows = max(1, hint_y - panel_y - 3)
            start = 0
            if self.episode_index >= max_rows:
                start = self.episode_index - max_rows + 1
            row_y = panel_y + 1
            for offset, episode_item in enumerate(self.season_episodes[start:start + max_rows]):
                idx = start + offset
                is_sel = idx == self.episode_index
                ep_info = None
                if record is not None:
                    try:
                        ep_info = record.episode(season, int(episode_item.episode or 0))
                    except Exception:
                        ep_info = None
                ep_title = (ep_info or {}).get("name") or getattr(episode_item, "title", "")
                label = f"E{int(episode_item.episode or 0):02d} {ep_title}"
                if is_sel:
                    frame.fill(1, row_y, w - 2, 1, " ", SELECT_BAR)
                    frame.text(2, row_y, _fit("> " + label, w - 4), SELECT_BAR, max_width=w - 4)
                else:
                    frame.text(2, row_y, _fit("  " + label, w - 4), WHITE, max_width=w - 4)
                row_y += 1
            if hint_y - 2 > row_y:
                desc = ""
                ep_info = self._selected_episode_info()
                if ep_info is not None:
                    desc = str(ep_info.get("overview") or "")
                elif season_info is not None:
                    desc = str(getattr(season_info, "overview", "") or "")
                if desc:
                    for line in _wrap(desc, w - 4, 2):
                        if row_y >= hint_y - 1:
                            break
                        frame.text(2, row_y, line, SKY, max_width=w - 4)
                        row_y += 1
        else:
            info_y = poster_h + 5
            if record is not None and getattr(record, "trailer_url", ""):
                frame.text(rx, min(info_y, hint_y - 5), _fit("TRAILER: " + (record.trailer_name or "OFFICIAL TRAILER"), rw), SKY, max_width=rw)
            if record is not None and getattr(record, "attribution", ""):
                frame.fill(1, min(info_y + 1, hint_y - 4), w - 2, 1, " ", DEFAULT)
                frame.text(1, min(info_y + 1, hint_y - 4), _fit(record.attribution, w - 2), DIM, max_width=w - 2)
            if movie is not None:
                fav = "YES" if self.service.state.is_favorite(movie.movie_id) else "NO"
                subs = self.service.subtitle_label(movie).upper()
                line = f"FAVORITE: {fav} · SUBTITLES: {subs} · PLAYER: {PLAYBACK_LABELS.get(self.playback_mode, self.playback_mode).upper()}"
                frame.fill(1, hint_y - 1, w - 2, 1, " ", DEFAULT)
                frame.text(1, hint_y - 1, _fit(line, w - 2), DIM, max_width=w - 2)

        # Match modal or normal message/controls.
        if self.mode == "match_query":
            self._draw_match_query(frame, w, h)
        elif self.mode == "match_choose":
            self._draw_match_choose(frame, w, h)
        else:
            frame.fill(1, hint_y, w - 2, 1, " ", DEFAULT)
            if self.message:
                frame.text(1, hint_y, _fit(self.message, w - 2), YELLOW, max_width=w - 2)
            else:
                controls = "ENTER WATCH  O PLAY ON  R RESUME  T TRAILER  V ART  F FAV  P MODE  M MATCH  ESC"
                if display_width(controls) > w - 2:
                    controls = "ENTER WATCH  O PLAY ON  T TRAILER  V ART  F FAV  P MODE  M MATCH  ESC"
                if self.is_series() and display_width(controls) > w - 2:
                    controls = "ENTER WATCH  O PLAY ON  ^v EP  <> SEASON  T TRAILER  F FAV  ES"
                frame.text(1, hint_y, _fit(controls, w - 2), CYAN, max_width=w - 2)
            frame.fill(1, footer_y, w - 2, 1, " ", DEFAULT)
            if self.is_series():
                footer_text = "SPOTLIGHT: NEXT/BACK EPISODE · TOP WATCH · DOUBLE TOP FAVORITE"
            else:
                footer_text = "SPOTLIGHT: NEXT/BACK MOVE · TOP WATCH · DOUBLE TOP FAVORITE"
            frame.text(1, footer_y, _fit(footer_text, w - 2), DIM, max_width=w - 2)

    def _render_compact(self, frame: Frame, movie: Any, record: Any, ascii_only: bool) -> None:
        w, h = frame.w, frame.h
        y = 3
        if record is not None and getattr(record, "overview", ""):
            for line in _wrap(record.overview, w - 2, 2):
                if y >= h - 3:
                    break
                frame.text(1, y, line, WHITE, max_width=w - 2)
                y += 1
        elif self.lookup_message:
            frame.text(1, y, _fit(self.lookup_message, w - 2), DIM, max_width=w - 2)
            y += 1
        if movie is not None and y < h - 2:
            if self.is_series():
                label = f"S{int(movie.season or 0):02d}E{int(movie.episode or 0):02d} · {movie.title}"
            else:
                label = f"FAV: {'YES' if self.service.state.is_favorite(movie.movie_id) else 'NO'} · SUBS: {self.service.subtitle_label(movie).upper()}"
            frame.text(1, y, _fit(label, w - 2), SKY, max_width=w - 2)
        if self.mode == "match_query":
            self._draw_match_query(frame, w, h)
        elif self.mode == "match_choose":
            self._draw_match_choose(frame, w, h)
        else:
            frame.text(1, h - 2, _fit(self.message or "ENTER WATCH  T TRAILER  F FAV  M MATCH  ESC", w - 2), YELLOW if self.message else CYAN, max_width=w - 2)

    def _draw_match_query(self, frame: Frame, w: int, h: int) -> None:
        y = max(3, h - 6)
        frame.fill(1, y, w - 2, 3, " ", DEFAULT)
        frame.box(1, y, w - 2, 4, YELLOW, double=False)
        frame.text(3, y + 1, _fit("MANUAL MATCH · SEARCH TMDB (" + self.match_media_type.upper() + ")", w - 6), YELLOW, max_width=w - 6)
        cursor = "_" if int(self.t * 2.5) % 2 == 0 else ""
        frame.text(3, y + 2, _fit("QUERY: " + self.match_query + cursor, w - 6), WHITE, max_width=w - 6)

    def _draw_match_choose(self, frame: Frame, w: int, h: int) -> None:
        y = max(2, h - 10)
        height = min(9, h - y)
        frame.fill(1, y, w - 2, height, " ", DEFAULT)
        frame.box(1, y, w - 2, height, YELLOW, double=False)
        frame.text(3, y + 1, _fit("CHOOSE CORRECT MATCH · ENTER SAVE · ESC CANCEL", w - 6), YELLOW, max_width=w - 6)
        rows = max(1, height - 3)
        for offset, candidate in enumerate(self.match_candidates[:rows]):
            idx = offset
            confidence = float(getattr(candidate, "confidence", 0.0) or 0.0)
            label = f"{candidate.title} ({candidate.year or '----'})"
            if confidence > 0.0:
                label += f"  {int(round(confidence * 100))}%"
            row_y = y + 2 + offset
            if idx == self.match_index:
                frame.fill(2, row_y, w - 4, 1, " ", SELECT_BAR)
                frame.text(3, row_y, _fit("> " + label, w - 6), SELECT_BAR, max_width=w - 6)
            else:
                frame.text(3, row_y, _fit("  " + label, w - 6), WHITE, max_width=w - 6)


__all__ = ["MediaDetail"]

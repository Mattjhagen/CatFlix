"""Bulk metadata review service and owner confirmation screen.

The owner sees local catalog entries grouped by movie or series, fetches
confidence-scored TMDB suggestions, confirms a suggestion, or cycles to a
different candidate.  Suggestions are never saved automatically by this
screen: confirmation calls ``MetadataService.set_manual_match``.  All local
titles, filenames, candidates and match decisions stay in memory or in the
existing private 0600 metadata cache/state files.
"""

from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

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
    display_width,
)
from metadata import MetadataService, normalize_title
from metadata_matching import parse_media_filename


def _fit(text: Any, width: int) -> str:
    value = str(text or "")
    if width <= 0:
        return ""
    while value and display_width(value) > width:
        value = value[:-1]
    return value


@dataclasses.dataclass
class ReviewItem:
    key: str
    movie_id: str
    movie: Any
    title: str
    media_kind: str
    status: str = "pending"  # pending | suggested | uncertain | confirmed | auto | none | unavailable
    confidence: float = 0.0
    message: str = ""
    candidates: Tuple[Any, ...] = ()
    selected_candidate: int = 0
    group_movie_ids: Tuple[str, ...] = ()
    suggestion_checked: bool = False

    def current_candidate(self) -> Any:
        if not self.candidates:
            return None
        index = max(0, min(len(self.candidates) - 1, int(self.selected_candidate)))
        return self.candidates[index]


class MetadataReviewService:
    """Build a grouped catalog review queue and apply owner decisions."""

    def __init__(self, cinema_service: Any, metadata_service: Any) -> None:
        self.cinema_service = cinema_service
        self.metadata_service = metadata_service
        self.items: List[ReviewItem] = []
        self.last_error = ""

    def build(self) -> List[ReviewItem]:
        try:
            movies = list(self.cinema_service.movies())
        except Exception:
            movies = []
        movies = [
            movie for movie in movies
            if str(getattr(movie, "media_kind", "movie") or "movie") in ("movie", "episode")
            and str(getattr(movie, "source", "local") or "local") != "synthetic"
        ]
        groups: Dict[str, List[Any]] = {}
        for movie in movies:
            kind = str(getattr(movie, "media_kind", "movie") or "movie")
            series = str(getattr(movie, "series", "") or "")
            if kind == "episode" and series:
                key = f"tv:{normalize_title(series)}"
            else:
                key = self.metadata_service.media_key(movie)
            groups.setdefault(key, []).append(movie)
        items: List[ReviewItem] = []
        for key, grouped in groups.items():
            grouped.sort(key=lambda m: (int(getattr(m, "season", 0) or 0), int(getattr(m, "episode", 0) or 0), str(getattr(m, "movie_id", ""))))
            representative = grouped[0]
            kind = str(getattr(representative, "media_kind", "movie") or "movie")
            series = str(getattr(representative, "series", "") or "")
            if kind == "episode" and series:
                local_title = series
            else:
                local_title = str(getattr(representative, "title", "") or "Untitled")
            match = self.metadata_service.match_for(representative)
            item = ReviewItem(
                key=key,
                movie_id=str(getattr(representative, "movie_id", "") or ""),
                movie=representative,
                title=local_title,
                media_kind="series" if kind == "episode" and series else kind,
                group_movie_ids=tuple(str(getattr(m, "movie_id", "")) for m in grouped),
            )
            if isinstance(match, dict) and int(match.get("tmdb_id") or 0) > 0:
                confidence = float(match.get("confidence") or 0.0)
                if match.get("manual"):
                    item.status = "confirmed"
                    item.confidence = confidence or 1.0
                    item.message = "OWNER CONFIRMED"
                else:
                    item.status = "auto"
                    item.confidence = confidence
                    item.message = "EXISTING AUTO MATCH - REVIEW OR REPLACE"
                item.suggestion_checked = True
            items.append(item)
        items.sort(key=lambda item: (item.title.lower(), item.key))
        self.items = items
        return items

    def summary(self) -> Dict[str, int]:
        counts = {
            "total": len(self.items),
            "confirmed": 0,
            "auto": 0,
            "suggested": 0,
            "uncertain": 0,
            "pending": 0,
            "none": 0,
            "unavailable": 0,
        }
        for item in self.items:
            if item.status in counts:
                counts[item.status] += 1
        counts["needs_review"] = (
            counts["pending"] + counts["auto"] + counts["suggested"]
            + counts["uncertain"] + counts["none"] + counts["unavailable"]
        )
        return counts

    def fetch_suggestion(self, item: ReviewItem, *, force: bool = False) -> ReviewItem:
        if item.status == "confirmed" and not force:
            return item
        try:
            lookup = self.metadata_service.suggest(item.movie)
        except Exception as exc:
            self.last_error = type(exc).__name__
            item.status = "unavailable"
            item.message = "TMDB UNAVAILABLE - NOT CONFIRMED"
            item.suggestion_checked = True
            return item
        item.suggestion_checked = True
        item.confidence = float(getattr(lookup, "confidence", 0.0) or 0.0)
        item.message = str(getattr(lookup, "message", "") or "")
        item.candidates = tuple(getattr(lookup, "candidates", ()) or ())
        item.selected_candidate = 0
        status = str(getattr(lookup, "status", "") or "")
        if status == "matched":
            # Do not save automatically here: the owner must confirm in review.
            item.status = "suggested"
            item.message = "SUGGESTION READY - ENTER CONFIRMS"
        elif status in ("ambiguous", "review"):
            item.status = "uncertain"
        elif status == "none":
            item.status = "none"
            item.message = item.message or "NO TMDB MATCH"
        elif status == "unavailable":
            item.status = "unavailable"
            item.message = item.message or "TMDB UNAVAILABLE - NOT CONFIRMED"
        else:
            item.status = "uncertain"
        return item

    def fetch_suggestions(
        self,
        *,
        limit: Optional[int] = None,
        include_confirmed: bool = False,
        items: Optional[Sequence[ReviewItem]] = None,
    ) -> int:
        fetched = 0
        source = self.items if items is None else items
        for item in source:
            if limit is not None and fetched >= max(0, int(limit)):
                break
            if not include_confirmed and (
                item.status in ("confirmed", "suggested", "uncertain") or item.suggestion_checked
            ):
                continue
            self.fetch_suggestion(item)
            fetched += 1
        return fetched

    def _apply_confirmed_genres(self, item: ReviewItem, record: Any) -> None:
        genres = tuple(getattr(record, "genres", ()) or ())
        if not genres:
            return
        setter = getattr(self.cinema_service, "set_movie_genres", None)
        if not callable(setter):
            return
        finder = getattr(self.cinema_service, "find_movie", None)
        movies = []
        if callable(finder):
            for movie_id in item.group_movie_ids:
                try:
                    movie = finder(movie_id)
                except Exception:
                    movie = None
                if movie is not None:
                    movies.append(movie)
        if not movies:
            movies = [item.movie]
        for movie in movies:
            try:
                setter(movie, genres)
            except Exception:
                pass

    def confirm(self, item: ReviewItem, candidate_index: Optional[int] = None) -> bool:
        if item.candidates:
            index = item.selected_candidate if candidate_index is None else candidate_index
            index = max(0, min(len(item.candidates) - 1, int(index)))
            candidate = item.candidates[index]
        elif item.status in ("auto", "confirmed"):
            match = self.metadata_service.match_for(item.movie)
            if not isinstance(match, dict) or int(match.get("tmdb_id") or 0) <= 0:
                return False
            result = self.metadata_service.set_manual_match(
                item.movie, int(match["tmdb_id"]), str(match.get("media_type") or "")
            )
            if result.status == "matched":
                self._apply_confirmed_genres(item, result.record)
                item.status = "confirmed"
                item.confidence = 1.0
                item.message = "OWNER CONFIRMED"
                item.suggestion_checked = True
                return True
            item.message = result.message or "CONFIRMATION NOT SAVED"
            return False
        else:
            self.fetch_suggestion(item)
            if not item.candidates:
                return False
            candidate = item.candidates[0]
        result = self.metadata_service.set_manual_match(
            item.movie, int(candidate.tmdb_id), str(candidate.media_type or "")
        )
        if result.status == "matched":
            self._apply_confirmed_genres(item, result.record)
            item.status = "confirmed"
            item.selected_candidate = 0
            item.confidence = 1.0
            item.message = "OWNER CONFIRMED: " + str(getattr(result.record, "title", "") or candidate.title)
            return True
        item.message = result.message or "CONFIRMATION NOT SAVED"
        return False

    def reset_item(self, item: ReviewItem) -> bool:
        try:
            self.metadata_service.clear_manual_match(item.movie)
        except Exception:
            pass
        item.status = "pending"
        item.confidence = 0.0
        item.candidates = ()
        item.selected_candidate = 0
        item.message = "RESET - PRESS S FOR SUGGESTION"
        item.suggestion_checked = False
        return True

    def cycle_candidate(self, item: ReviewItem, step: int) -> bool:
        if len(item.candidates) <= 1:
            return False
        item.selected_candidate = (item.selected_candidate + int(step)) % len(item.candidates)
        candidate = item.current_candidate()
        if candidate is not None:
            item.confidence = float(getattr(candidate, "confidence", 0.0) or 0.0)
        return True


FILTERS: Tuple[str, ...] = ("all", "pending", "review", "confirmed")
FILTER_LABELS: Dict[str, str] = {
    "all": "ALL",
    "pending": "PENDING",
    "review": "NEEDS REVIEW",
    "confirmed": "CONFIRMED",
}


class MetadataReviewScreen:
    """Owner-facing bulk metadata confirmation interface."""

    def __init__(self, service: MetadataReviewService) -> None:
        self.service = service
        self.selected = 0
        self.scroll = 0
        self.filter = "all"
        self.message = ""
        self.last_batch = 0
        self.service.build()
        self._clamp()

    # -- helpers -------------------------------------------------------------
    def _visible_items(self) -> List[ReviewItem]:
        if self.filter == "pending":
            return [item for item in self.service.items if item.status not in ("confirmed", "auto")]
        if self.filter == "review":
            return [item for item in self.service.items if item.status != "confirmed"]
        if self.filter == "confirmed":
            return [item for item in self.service.items if item.status == "confirmed"]
        return list(self.service.items)

    def _clamp(self) -> None:
        items = self._visible_items()
        if not items:
            self.selected = 0
            self.scroll = 0
            return
        self.selected = max(0, min(len(items) - 1, self.selected))
        self.scroll = max(0, min(self.scroll, self.selected))

    def current(self) -> Optional[ReviewItem]:
        items = self._visible_items()
        if not items:
            return None
        return items[max(0, min(len(items) - 1, self.selected))]

    def set_filter(self, value: str) -> None:
        if value not in FILTERS:
            return
        self.filter = value
        self.selected = 0
        self.scroll = 0
        self.message = "FILTER: " + FILTER_LABELS[self.filter]

    # -- input ---------------------------------------------------------------
    def handle_key(self, key: int) -> Optional[Dict[str, str]]:
        import curses

        items = self._visible_items()
        if key in (curses.KEY_UP, ord("k"), ord("K")):
            if items:
                self.selected = (self.selected - 1) % len(items)
                self._clamp()
            return None
        if key in (curses.KEY_DOWN, ord("j"), ord("J")):
            if items:
                self.selected = (self.selected + 1) % len(items)
                self._clamp()
            return None
        if key == curses.KEY_PPAGE:
            self.selected = max(0, self.selected - 8)
            self._clamp()
            return None
        if key == curses.KEY_NPAGE:
            self.selected = min(max(0, len(items) - 1), self.selected + 8)
            self._clamp()
            return None
        if key == curses.KEY_HOME:
            self.selected = 0
            self._clamp()
            return None
        if key == curses.KEY_END:
            self.selected = max(0, len(items) - 1)
            self._clamp()
            return None
        if key in (curses.KEY_LEFT, ord("h"), ord("H")):
            item = self.current()
            if item is not None and self.service.cycle_candidate(item, -1):
                self.message = "CANDIDATE CHANGED - ENTER CONFIRMS"
            return None
        if key in (curses.KEY_RIGHT, ord("l"), ord("L")):
            item = self.current()
            if item is not None and self.service.cycle_candidate(item, 1):
                self.message = "CANDIDATE CHANGED - ENTER CONFIRMS"
            return None
        if key in (10, 13, curses.KEY_ENTER, ord(" ")):
            item = self.current()
            if item is None:
                return None
            if item.status in ("pending", "none", "unavailable") and not item.candidates:
                self.service.fetch_suggestion(item)
                if item.candidates:
                    self.message = "SUGGESTION READY - ENTER AGAIN TO CONFIRM"
                else:
                    self.message = item.message or "NO SUGGESTION"
                return None
            if self.service.confirm(item):
                self.message = item.message or "OWNER CONFIRMED"
            else:
                self.message = item.message or "CONFIRMATION NOT SAVED"
            return None
        if key in (ord("s"), ord("S")):
            item = self.current()
            if item is not None:
                self.service.fetch_suggestion(item, force=True)
                self.message = item.message or "SUGGESTION UPDATED"
            return None
        if key in (ord("a"), ord("A")):
            self.last_batch = self.service.fetch_suggestions(limit=10, items=self._visible_items())
            self.message = f"FETCHED {self.last_batch} SUGGESTION(S) - REVIEW AND CONFIRM"
            return None
        if key in (ord("x"), ord("X"), curses.KEY_BACKSPACE, 127, 8):
            item = self.current()
            if item is not None:
                self.service.reset_item(item)
                self.message = item.message
            return None
        if key in (ord("f"), ord("F"), 9):
            index = (FILTERS.index(self.filter) + 1) % len(FILTERS)
            self.set_filter(FILTERS[index])
            return None
        if key in (ord("r"), ord("R")):
            self.service.build()
            self._clamp()
            self.message = "CATALOG REVIEW LIST REFRESHED"
            return None
        if key in (27, ord("q"), ord("Q")):
            return {"action": "close"}
        return None

    def handle_spotlight(self, kind: str) -> Optional[Dict[str, str]]:
        import curses

        if kind == "next":
            return self.handle_key(curses.KEY_DOWN)
        if kind == "back":
            return self.handle_key(curses.KEY_UP)
        if kind == "pointer_single":
            return self.handle_key(10)
        if kind == "pointer_double":
            return self.handle_key(27)
        return None

    # -- rendering -----------------------------------------------------------
    def render(self, frame: Any) -> None:
        w, h = frame.w, frame.h
        ascii_only = bool(getattr(frame, "ascii_only", False))
        frame.clear()
        frame.bg_style = None
        brand = "> MATTFLIX" if ascii_only else "▶ MATTFLIX"
        x = frame.text(1, 0, brand, YELLOW, max_width=max(1, w - 2))
        frame.text(x + 2, 0, "METADATA REVIEW", CYAN, max_width=max(1, w - x - 3))
        frame.hline(1, 1, w - 2, "=" if ascii_only else "─", DIM)
        summary = self.service.summary()
        pending_work = sum(
            1 for item in self.service.items if item.status not in ("confirmed", "auto")
        )
        stats = (
            f"TOTAL {summary['total']}  AUTO {summary['auto']}  PENDING {pending_work}  "
            f"CONFIRMED {summary['confirmed']}  FILTER {FILTER_LABELS[self.filter]}"
        )
        frame.text(2, 2, _fit(stats, w - 4), SKY, max_width=max(1, w - 4))
        items = self._visible_items()
        if not items:
            frame.text(2, 4, _fit("No catalog items in this filter. Press R to refresh or F to change filter.", w - 4), DIM, max_width=max(1, w - 4))
        top = 4
        detail_h = 10 if h >= 24 else 5
        list_h = max(1, h - top - detail_h - 2)
        if self.selected < self.scroll:
            self.scroll = self.selected
        if self.selected >= self.scroll + list_h:
            self.scroll = self.selected - list_h + 1
        marker = ">" if ascii_only else "▶"
        for offset, item in enumerate(items[self.scroll:self.scroll + list_h]):
            idx = self.scroll + offset
            y = top + offset
            status_labels = {
                "confirmed": "CONFIRMED",
                "auto": "AUTO?",
                "suggested": "SUGGESTED",
                "uncertain": "UNCERTAIN",
                "pending": "PENDING",
                "none": "NO MATCH",
                "unavailable": "UNAVAILABLE",
            }
            status = status_labels.get(item.status, item.status.upper())
            confidence = f" {int(round(item.confidence * 100))}%" if item.confidence > 0 else ""
            kind = "SERIES" if item.media_kind == "series" else str(item.media_kind).upper()
            line = f"{item.title}  [{kind}]  {status}{confidence}"
            if idx == self.selected:
                frame.fill(1, y, max(1, w - 2), 1, " ", SELECT_BAR)
                frame.text(2, y, _fit(f"{marker} {line}", w - 4), SELECT_BAR, max_width=max(1, w - 4))
            else:
                style = GREEN if item.status == "confirmed" else (ORANGE if item.status in ("auto", "suggested", "uncertain") else WHITE)
                frame.text(2, y, _fit(f"  {line}", w - 4), style, max_width=max(1, w - 4))
        item = self.current()
        detail_y = min(h - detail_h - 1, top + list_h + 1)
        if item is not None and detail_y < h - 2:
            frame.hline(detail_y, 1, w - 2, "-" if ascii_only else "─", DIM)
            row_y = detail_y + 1
            frame.text(2, row_y, _fit(f"LOCAL: {item.title}", w - 4), WHITE, max_width=max(1, w - 4))
            row_y += 1
            if item.candidates:
                for idx, cand in enumerate(item.candidates[:max(1, detail_h - 4)]):
                    conf = int(round(float(getattr(cand, "confidence", 0.0) or 0.0) * 100))
                    choice_marker = ">" if idx == item.selected_candidate else " "
                    c_title = str(getattr(cand, "title", "") or "")
                    orig = str(getattr(cand, "original_title", "") or "")
                    alt = f" / {orig}" if orig and normalize_title(orig) != normalize_title(c_title) else ""
                    line = f"{choice_marker} {c_title}{alt} ({int(getattr(cand, 'year', 0) or 0) or '----'})  {conf}%"
                    style = YELLOW if idx == item.selected_candidate else WHITE
                    frame.text(2, row_y, _fit(line, w - 4), style, max_width=max(1, w - 4))
                    row_y += 1
            else:
                frame.text(2, row_y, _fit(item.message or "No suggestion yet. Press S or ENTER to fetch.", w - 4), ORANGE, max_width=max(1, w - 4))
                row_y += 1
            if item.message and item.candidates and row_y < h - 3:
                frame.text(2, row_y, _fit(item.message, w - 4), SKY, max_width=max(1, w - 4))
        if self.message and h >= 5:
            frame.text(2, h - 3, _fit(self.message, w - 4), YELLOW, max_width=max(1, w - 4))
        hint = "UP/DOWN ITEM  ENTER CONFIRM  LEFT/RIGHT CANDIDATE  S SUGGEST  A BATCH  X RESET  F FILTER  ESC BACK"
        frame.text(2, h - 2, _fit(hint, w - 4), CYAN, max_width=max(1, w - 4))


__all__ = [
    "FILTERS",
    "MetadataReviewScreen",
    "MetadataReviewService",
    "ReviewItem",
]

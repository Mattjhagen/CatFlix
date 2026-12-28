"""Shared MattFlix cinematic storytelling and character dialogue engine.

Standard library only.  The module is intentionally independent of any one
channel so MattFlix News, weather presenters, Bible Stories TV, The Classics and
future educational channels can reuse the same dialogue queue, reading-speed
pacing, anchored speech bubbles, narration/quote boxes, collision-aware layout
and character animation helpers.

ASCII-only art is used throughout so the physical TERM=linux 80x30 console and
``--ascii`` look the same and never rely on Unicode glyphs.
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from engine import (
    BaseChannel,
    Frame,
    NAVY,
    NAVY_CYAN,
    NAVY_DIM,
    NAVY_GOLD,
    NAVY_RED,
    SELECT_BAR,
)

DEFAULT_READING_WPM = 150.0
POST_BUBBLE_HOLD_SECONDS = 2.0
DEFAULT_PAGE_CHARS = 112
TRANSITION_SECONDS = 0.75
TITLE_CARD_SECONDS = 1.8
NAVY_PALETTE = {NAVY, NAVY_CYAN, NAVY_DIM, NAVY_GOLD, NAVY_RED, SELECT_BAR}


# ---------------------------------------------------------------------------
# Story data model
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DialogueLine:
    """One line in a story.  Quotes keep their exact source wording.

    ``kind`` is one of ``dialogue``, ``narration``, ``scripture`` or ``quote``.
    ``speaker`` should match an :class:`Actor` id when the bubble can be
    anchored to a character.  ``speaker_label`` supplies a readable name when
    the speaker is not a visible actor or its identity would be unclear.
    """

    speaker: str
    text: str
    kind: str = "dialogue"
    reference: str = ""
    source: str = ""
    speaker_label: str = ""
    gesture: str = ""
    translation: str = ""


@dataclass(frozen=True)
class Actor:
    """A character or animal placed in a scene."""

    id: str
    name: str
    role: str
    x: float
    style: int = NAVY
    walking: bool = False
    animal: bool = False
    elevation: float = 0.0
    label: bool = True
    facing: int = 1
    x_to: float = -1.0
    motion: str = ""


@dataclass(frozen=True)
class StoryScene:
    id: str
    title: str
    backdrop: str
    subtitle: str = ""
    actors: Tuple[Actor, ...] = ()
    lines: Tuple[DialogueLine, ...] = ()
    reference: str = ""


@dataclass(frozen=True)
class StoryEpisode:
    id: str
    title: str
    category: str
    summary: str
    scenes: Tuple[StoryScene, ...]
    source_note: str = ""
    era: str = ""


@dataclass(frozen=True)
class Beat:
    """One paginated bubble in the flattened episode queue."""

    episode_index: int
    scene_index: int
    line_index: int
    page_index: int
    page_count: int
    line: DialogueLine
    text: str
    scene_id: str
    episode_id: str


# ---------------------------------------------------------------------------
# Text, pagination and reading-speed geometry
# ---------------------------------------------------------------------------


def wrap_text(text: str, width: int) -> List[str]:
    """Wrap ``text`` on word boundaries to at most ``width`` cells."""
    width = max(1, int(width))
    words = str(text).split()
    if not words:
        return [""]
    lines: List[str] = []
    current = ""
    for word in words:
        if len(word) > width:
            if current:
                lines.append(current)
                current = ""
            while len(word) > width:
                lines.append(word[:width])
                word = word[width:]
            current = word
            continue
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


def split_pages(text: str, max_chars: int = DEFAULT_PAGE_CHARS) -> List[str]:
    """Split long passages into word-safe pages of at most ``max_chars``."""
    max_chars = max(16, int(max_chars))
    text = str(text)
    if len(text) <= max_chars:
        return [text]
    words = text.split(" ")
    pages: List[str] = []
    current = ""
    for word in words:
        if not word:
            continue
        if not current:
            current = word
        elif len(current) + 1 + len(word) <= max_chars:
            current += " " + word
        else:
            pages.append(current)
            current = word
        while len(current) > max_chars:
            pages.append(current[:max_chars])
            current = current[max_chars:]
    if current:
        pages.append(current)
    return pages or [""]


def paginate_text(text: str, width: int, max_lines: int) -> List[str]:
    """Paginate text to fit a bubble of ``width`` cells and ``max_lines`` rows."""
    capacity = max(16, int(width) * max(1, int(max_lines)))
    pages: List[str] = []
    for line in str(text).split("\n"):
        pages.extend(split_pages(line, capacity))
    return pages or [""]


def reading_seconds(text: str, wpm: float = DEFAULT_READING_WPM) -> float:
    """Time to type a bubble at the configured reading speed (words/minute)."""
    words = max(1, len(str(text).split()))
    wpm = max(30.0, min(600.0, float(wpm)))
    return max(0.25, words * 60.0 / wpm)


def build_beats(
    episodes: Sequence[StoryEpisode],
    max_chars_per_page: int = DEFAULT_PAGE_CHARS,
) -> Tuple[Beat, ...]:
    beats: List[Beat] = []
    for episode_index, episode in enumerate(episodes):
        for scene_index, scene in enumerate(episode.scenes):
            for line_index, line in enumerate(scene.lines):
                pages = split_pages(line.text, max_chars_per_page)
                for page_index, page in enumerate(pages):
                    beats.append(
                        Beat(
                            episode_index=episode_index,
                            scene_index=scene_index,
                            line_index=line_index,
                            page_index=page_index,
                            page_count=len(pages),
                            line=line,
                            text=page,
                            scene_id=scene.id,
                            episode_id=episode.id,
                        )
                    )
    return tuple(beats)


class DialogueEngine:
    """Time-based dialogue queue with typewriter reveal and reading controls.

    Defaults follow the MattFlix storytelling specification: 150 words per
    minute reveal speed and an additional 2-second hold after a bubble is
    fully revealed.  The hold is never shorter than 2 seconds by default.
    Global navigation (guide, channel changes, quit) stays outside this class.
    """

    def __init__(
        self,
        episodes: Sequence[StoryEpisode],
        *,
        reading_wpm: float = DEFAULT_READING_WPM,
        hold_seconds: float = POST_BUBBLE_HOLD_SECONDS,
        max_chars_per_page: int = DEFAULT_PAGE_CHARS,
        start_beat: int = 0,
    ) -> None:
        self.episodes: Tuple[StoryEpisode, ...] = tuple(episodes)
        self.reading_wpm = max(30.0, min(600.0, float(reading_wpm)))
        self.hold_seconds = max(POST_BUBBLE_HOLD_SECONDS, float(hold_seconds))
        self.max_chars_per_page = max(16, int(max_chars_per_page))
        self.beats: Tuple[Beat, ...] = build_beats(self.episodes, self.max_chars_per_page)
        self.index = 0
        if self.beats:
            self.index = max(0, min(len(self.beats) - 1, int(start_beat)))
        self.elapsed = 0.0
        self.paused = False
        self._scene_starts = self._build_scene_starts()

    def _build_scene_starts(self) -> Dict[Tuple[int, int], int]:
        starts: Dict[Tuple[int, int], int] = {}
        for i, beat in enumerate(self.beats):
            starts.setdefault((beat.episode_index, beat.scene_index), i)
        return starts

    def _scene_keys(self) -> List[Tuple[int, int]]:
        keys: List[Tuple[int, int]] = []
        for beat in self.beats:
            key = (beat.episode_index, beat.scene_index)
            if not keys or keys[-1] != key:
                keys.append(key)
        return keys

    @property
    def current_beat(self) -> Optional[Beat]:
        if not self.beats:
            return None
        return self.beats[self.index % len(self.beats)]

    @property
    def current_episode(self) -> Optional[StoryEpisode]:
        beat = self.current_beat
        if beat is None:
            return None
        return self.episodes[beat.episode_index]

    @property
    def current_scene(self) -> Optional[StoryScene]:
        beat = self.current_beat
        if beat is None:
            return None
        return self.episodes[beat.episode_index].scenes[beat.scene_index]

    @property
    def current_line(self) -> Optional[DialogueLine]:
        beat = self.current_beat
        return beat.line if beat is not None else None

    @property
    def current_text(self) -> str:
        beat = self.current_beat
        return beat.text if beat is not None else ""

    @property
    def reveal_seconds(self) -> float:
        return reading_seconds(self.current_text, self.reading_wpm)

    @property
    def beat_seconds(self) -> float:
        return self.reveal_seconds + self.hold_seconds

    @property
    def revealed_chars(self) -> int:
        text = self.current_text
        if self.paused and self.elapsed <= 0:
            return 0
        reveal = self.reveal_seconds
        if self.elapsed >= reveal:
            return len(text)
        return max(0, min(len(text), int(len(text) * max(0.0, self.elapsed) / reveal)))

    @property
    def typing_complete(self) -> bool:
        return self.revealed_chars >= len(self.current_text)

    @property
    def dwell_remaining(self) -> float:
        return max(0.0, self.beat_seconds - self.elapsed)

    def update(self, dt: float) -> bool:
        """Advance time.  Return True when the active beat changed."""
        if self.paused or not self.beats:
            return False
        try:
            dt = max(0.0, float(dt))
        except (TypeError, ValueError):
            return False
        if dt <= 0:
            return False
        self.elapsed += dt
        changed = False
        guard = 0
        while self.elapsed >= self.beat_seconds and guard < 1000:
            overflow = self.elapsed - self.beat_seconds
            self.index = (self.index + 1) % len(self.beats)
            self.elapsed = max(0.0, overflow)
            changed = True
            guard += 1
        return changed

    def next_beat(self) -> bool:
        if not self.beats:
            return False
        self.index = (self.index + 1) % len(self.beats)
        self.elapsed = 0.0
        return True

    def previous_beat(self) -> bool:
        """Replay previous dialogue, or the previous scene from its start."""
        if not self.beats:
            return False
        cur = self.beats[self.index % len(self.beats)]
        keys = self._scene_keys()
        current_scene_key = (cur.episode_index, cur.scene_index)
        if cur.line_index == 0 and cur.page_index == 0:
            try:
                pos = keys.index(current_scene_key)
            except ValueError:
                pos = 0
            previous_key = keys[(pos - 1) % len(keys)]
            self.index = self._scene_starts[previous_key]
        else:
            target = (cur.episode_index, cur.scene_index, cur.line_index, 0)
            # Walk back to the first beat of the previous page/line.
            idx = self.index
            for _ in range(len(self.beats)):
                if idx == 0:
                    break
                idx -= 1
                b = self.beats[idx]
                if (b.episode_index, b.scene_index, b.line_index, b.page_index) != (
                    cur.episode_index, cur.scene_index, cur.line_index, cur.page_index
                ):
                    # If the previous line has multiple pages, find its first page.
                    while idx > 0:
                        prev = self.beats[idx - 1]
                        if (prev.episode_index, prev.scene_index, prev.line_index) == (
                            b.episode_index, b.scene_index, b.line_index
                        ):
                            idx -= 1
                        else:
                            break
                    break
            if (self.beats[idx].episode_index, self.beats[idx].scene_index, self.beats[idx].line_index) == (
                cur.episode_index, cur.scene_index, cur.line_index
            ):
                idx = (self.index - 1) % len(self.beats)
            self.index = idx
        self.elapsed = 0.0
        return True

    def toggle_pause(self) -> bool:
        self.paused = not self.paused
        return self.paused

    def set_paused(self, paused: bool) -> None:
        self.paused = bool(paused)

    def restart_beat(self) -> None:
        self.elapsed = 0.0

    def restart_episode(self, episode_index: Optional[int] = None) -> None:
        if not self.beats:
            return
        for i, beat in enumerate(self.beats):
            if episode_index is None or beat.episode_index == episode_index:
                self.index = i
                self.elapsed = 0.0
                return

    def restart_scene(self) -> None:
        """Replay the current scene from its first line and page."""
        beat = self.current_beat
        if beat is None:
            return
        start = self._scene_starts.get((beat.episode_index, beat.scene_index))
        if start is not None:
            self.index = start
            self.elapsed = 0.0

    def set_reading_wpm(self, wpm: float) -> float:
        """Set the adjustable reading speed and return the clamped value."""
        try:
            self.reading_wpm = max(60.0, min(360.0, float(wpm)))
        except (TypeError, ValueError):
            pass
        return self.reading_wpm

    def adjust_reading_wpm(self, delta: float) -> float:
        return self.set_reading_wpm(self.reading_wpm + float(delta))


# ---------------------------------------------------------------------------
# Anchored speech bubbles, narration boxes and collision-aware placement
# ---------------------------------------------------------------------------


@dataclass
class BubblePlacement:
    rect: Tuple[int, int, int, int]
    lines: List[str]
    header: str
    source: str
    kind: str
    text: str
    border_style: int
    text_style: int
    header_style: int
    tail_cells: List[Tuple[int, int, str, int]]
    anchor: Optional[Tuple[int, int]] = None
    page_index: int = 0
    page_count: int = 1
    speaker_style: int = NAVY

    def collides(self, other: "BubblePlacement", pad: int = 0) -> bool:
        return _rects_overlap(self.rect, other.rect, pad)

    def contains(self, x: int, y: int) -> bool:
        rx, ry, rw, rh = self.rect
        return rx <= x < rx + rw and ry <= y < ry + rh


def _rects_overlap(a: Tuple[int, int, int, int], b: Tuple[int, int, int, int], pad: int = 0) -> bool:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return not (
        ax + aw + pad <= bx
        or bx + bw + pad <= ax
        or ay + ah + pad <= by
        or by + bh + pad <= ay
    )


def _clip_ascii(text: str, width: int) -> str:
    text = str(text)
    if width <= 0:
        return ""
    if len(text) <= width:
        return text
    if width <= 3:
        return text[:width]
    return text[: width - 3] + "..."


def bubble_header(line: DialogueLine, page_index: int = 0, page_count: int = 1) -> str:
    speaker = (line.speaker_label or line.speaker or "").replace("_", " ").upper()
    kind = (line.kind or "dialogue").lower()
    if kind == "narration":
        header = "NARRATION"
    elif kind == "scripture":
        header = "SCRIPTURE" if speaker in ("", "NARRATOR") else f"{speaker} - SCRIPTURE"
    elif kind == "quote":
        header = "QUOTE" if speaker in ("", "NARRATOR") else f"{speaker} - QUOTE"
    else:
        header = speaker or "SPEAKER"
    if page_count > 1:
        header = f"{header} ({page_index + 1}/{page_count})"
    return header


def bubble_source(line: DialogueLine) -> str:
    kind = (line.kind or "dialogue").lower()
    ref = (line.reference or "").strip()
    translation = (line.translation or "").strip()
    source = (line.source or "").strip()
    if kind == "narration":
        return "ORIGINAL NARRATION - NOT A DIRECT QUOTE"
    if kind == "scripture":
        base = source or "KJV"
        if translation and translation not in base:
            base += " (" + translation + ")"
        return _clip_ascii(f"SCRIPTURE - {base}" + (f" - {ref}" if ref else ""), 80)
    if kind == "quote":
        base = source or "PUBLIC DOMAIN"
        if ", trans. " in base:
            title, rest = base.split(", trans. ", 1)
            translator = rest.split(" (", 1)[0].replace("Benjamin ", "").replace("Marcus ", "")
            base = f"{title} ({translator}, PD)"
        elif "(public domain" in base:
            base = base.replace("(public domain", "(PD")
        if translation and translation.upper() not in base.upper():
            base += " [" + translation + "]"
        return _clip_ascii(f"QUOTE - {base}" + (f" - {ref}" if ref else ""), 110)
    return ""


SPEAKER_PALETTE = (NAVY_CYAN, SELECT_BAR, NAVY_GOLD, NAVY_RED)


def speaker_style(speaker: str) -> int:
    """Deterministic character-specific bubble colour."""
    name = (speaker or "").strip().lower()
    if not name:
        return NAVY_CYAN
    return SPEAKER_PALETTE[sum(ord(ch) for ch in name) % len(SPEAKER_PALETTE)]


def bubble_border_style(kind: str, speaker: str = "") -> int:
    k = (kind or "dialogue").lower()
    if k == "narration":
        return NAVY_GOLD
    if k == "scripture":
        return NAVY_CYAN
    if k == "quote":
        return NAVY_GOLD
    return speaker_style(speaker)


def bubble_header_style(kind: str, speaker: str = "") -> int:
    k = (kind or "dialogue").lower()
    if k == "narration":
        return SELECT_BAR
    if k == "scripture":
        # Scripture gets the high-contrast gold highlight bar so it stands out.
        return SELECT_BAR
    if k == "quote":
        return SELECT_BAR
    return speaker_style(speaker)


def _bubble_candidates(
    anchor: Optional[Tuple[int, int]],
    width: int,
    height: int,
    bounds: Tuple[int, int, int, int],
) -> List[Tuple[int, int, str]]:
    bx, by, bw, bh = bounds
    max_x = bx + max(0, bw - width)
    max_y = by + max(0, bh - height)
    if anchor is None:
        cx = bx + max(0, (bw - width) // 2)
        return [
            (cx, min(max_y, by + 1), "none"),
            (cx, max(by, max_y - 1), "none"),
            (min(max_x, max(bx, bx + 2)), min(max_y, by + 1), "none"),
        ]
    ax, ay = anchor
    above_y = ay - height - 2
    below_y = ay + 2
    left_x = ax - width - 2
    right_x = ax + 2
    centered_x = ax - width // 2
    left_above_x = ax - width + 2
    right_above_x = ax - 2
    mid_y = ay - height // 2

    def clamp(x: int, y: int) -> Tuple[int, int]:
        return max(bx, min(max_x, x)), max(by, min(max_y, y))

    raw = [
        (centered_x, above_y, "above"),
        (left_above_x, above_y, "above"),
        (right_above_x, above_y, "above"),
        (centered_x, below_y, "below"),
        (left_x, mid_y, "left"),
        (right_x, mid_y, "right"),
        (bx + max(0, (bw - width) // 2), by + 1, "top"),
        (bx + max(0, (bw - width) // 2), max_y, "bottom"),
    ]
    result: List[Tuple[int, int, str]] = []
    seen = set()
    for x, y, pref in raw:
        cx, cy = clamp(x, y)
        if (cx, cy, pref) not in seen:
            seen.add((cx, cy, pref))
            result.append((cx, cy, pref))
    return result


def _tail_cells(
    rect: Tuple[int, int, int, int],
    anchor: Tuple[int, int],
    bounds: Tuple[int, int, int, int],
    style: int,
) -> List[Tuple[int, int, str, int]]:
    """Return ASCII tail cells from the bubble toward its speaker anchor."""
    rx, ry, rw, rh = rect
    bx, by, bw, bh = bounds
    ax, ay = anchor
    center_x = rx + rw // 2
    cells: List[Tuple[int, int, str, int]] = []

    def add(x: int, y: int, ch: str) -> None:
        if bx <= x < bx + bw and by <= y < by + bh:
            if not (rx <= x < rx + rw and ry <= y < ry + rh):
                cells.append((x, y, ch, style))

    if ay >= ry + rh:
        top = ry + rh
        gap = ay - top
        rows = min(2, max(1, gap - 1)) if gap >= 1 else 0
        if gap >= 1 and rows == 0:
            add(center_x, top, "v")
        for i in range(rows):
            y = top + i
            t = (i + 1) / (rows + 1)
            x = int(round(center_x + (ax - center_x) * t))
            dx = ax - x
            ch = "\\" if dx > 0 else "/" if dx < 0 else "|"
            add(x, y, ch)
        if gap <= 1:
            add(center_x, top, "v")
    elif ay < ry:
        bottom = ry - 1
        gap = ry - ay
        rows = min(2, max(1, gap - 1)) if gap >= 1 else 0
        if gap >= 1 and rows == 0:
            add(center_x, bottom, "^")
        for i in range(rows):
            y = bottom - i
            t = (i + 1) / (rows + 1)
            x = int(round(center_x + (ax - center_x) * t))
            dx = ax - x
            ch = "/" if dx > 0 else "\\" if dx < 0 else "|"
            add(x, y, ch)
        if gap <= 1:
            add(center_x, bottom, "^")
    else:
        if ax < rx:
            gap = rx - ax
            y = min(max(ay, ry + 1), ry + rh - 2)
            for i in range(min(3, max(1, gap))):
                add(rx - 1 - i, y + (1 if i and gap > 2 else 0), "<" if i == min(2, gap - 1) else "-")
        else:
            gap = ax - (rx + rw - 1)
            y = min(max(ay, ry + 1), ry + rh - 2)
            outer = rx + rw
            for i in range(min(3, max(1, gap))):
                add(outer + i, y + (1 if i and gap > 2 else 0), ">" if i == min(2, gap - 1) else "-")
    return cells


def layout_bubble(
    text: str,
    *,
    line: Optional[DialogueLine] = None,
    kind: Optional[str] = None,
    speaker_label: str = "",
    source: str = "",
    reference: str = "",
    anchor: Optional[Tuple[int, int]] = None,
    bounds: Tuple[int, int, int, int],
    occupied: Iterable[BubblePlacement] = (),
    page_index: int = 0,
    page_count: int = 1,
    max_width: int = 48,
    min_width: int = 18,
) -> BubblePlacement:
    """Place one bubble inside ``bounds`` without overlapping ``occupied``."""
    if line is None:
        line = DialogueLine(
            speaker="narrator" if anchor is None else "",
            text=str(text),
            kind=kind or ("narration" if anchor is None else "dialogue"),
            source=source,
            reference=reference,
            speaker_label=speaker_label,
        )
    elif kind or speaker_label or source or reference:
        line = DialogueLine(
            speaker=line.speaker,
            text=line.text,
            kind=kind or line.kind,
            reference=reference or line.reference,
            source=source or line.source,
            speaker_label=speaker_label or line.speaker_label,
            gesture=line.gesture,
            translation=line.translation,
        )
    text_value = str(line.text)
    bx, by, bw, bh = [int(v) for v in bounds]
    bkind = (line.kind or "dialogue").lower()
    header = bubble_header(line, page_index, page_count)
    source_text = bubble_source(line) if line.kind != "dialogue" else ""
    is_narration = bkind == "narration" or (anchor is None and bkind in ("scripture", "quote"))

    max_inner = 58 if bkind != "dialogue" else 48
    width = min(int(max_width), max_inner, max(4, bw - 2))
    width = max(min(width, bw), min(int(min_width), bw))
    # Give narration and source lines enough room for readable labels.
    if bkind == "narration" or anchor is None:
        width = min(max(width, min(52, bw - 2)), bw - 2 if bw > 4 else bw)
    inner_w = max(1, width - 2)
    max_text_rows = max(1, min(5, bh - 5 - (1 if source_text else 0)))
    lines = wrap_text(text_value, inner_w)
    if len(lines) > max_text_rows:
        # Prefer pagination; if the caller passed raw long text, clip safely.
        lines = lines[:max_text_rows]
        if lines:
            lines[-1] = _clip_ascii(lines[-1] + "...", inner_w)
    source_line = _clip_ascii(source_text, inner_w) if source_text else ""
    height = 3 + len(lines) + (1 if source_line else 0)
    if is_narration and height > bh:
        height = max(3, bh)
    x = bx
    y = by
    pref = "none"
    candidates = _bubble_candidates(None if is_narration else anchor, width, height, (bx, by, bw, bh))
    occupied_list = list(occupied)
    chosen: Optional[Tuple[int, int, str]] = None
    best: Optional[Tuple[int, int, str]] = None
    best_overlap = 10 ** 9
    for cx, cy, cp in candidates:
        rect = (cx, cy, width, height)
        overlap = sum(
            1
            for other in occupied_list
            if _rects_overlap(rect, other.rect, 1)
        )
        if overlap == 0:
            chosen = (cx, cy, cp)
            break
        if overlap < best_overlap:
            best_overlap = overlap
            best = (cx, cy, cp)
    if chosen is None:
        chosen = best or (x, y, pref)
    x, y, pref = chosen
    rect = (x, y, width, height)
    speaker = line.speaker if bkind == "dialogue" else ""
    border = bubble_border_style(bkind, speaker)
    use_anchor = None if is_narration else anchor
    tail = _tail_cells(rect, use_anchor, (bx, by, bw, bh), border) if use_anchor is not None else []
    return BubblePlacement(
        rect=rect,
        lines=lines,
        header=_clip_ascii(header, inner_w),
        source=source_line,
        kind=bkind,
        text=text_value,
        border_style=border,
        text_style=NAVY,
        header_style=bubble_header_style(bkind, speaker),
        tail_cells=tail,
        anchor=use_anchor,
        page_index=page_index,
        page_count=page_count,
        speaker_style=speaker_style(speaker),
    )


def layout_bubbles(
    items: Sequence[Dict[str, object]],
    bounds: Tuple[int, int, int, int],
    *,
    max_width: int = 48,
) -> List[BubblePlacement]:
    """Place several bubbles sequentially with collision avoidance."""
    placements: List[BubblePlacement] = []
    for item in items:
        placement = layout_bubble(
            str(item.get("text", "")),
            line=item.get("line") if isinstance(item.get("line"), DialogueLine) else None,
            kind=str(item.get("kind", "dialogue")),
            speaker_label=str(item.get("speaker_label", "")),
            source=str(item.get("source", "")),
            reference=str(item.get("reference", "")),
            anchor=item.get("anchor") if isinstance(item.get("anchor"), tuple) else None,
            bounds=bounds,
            occupied=placements,
            page_index=int(item.get("page_index", 0)),
            page_count=int(item.get("page_count", 1)),
            max_width=max_width,
        )
        placements.append(placement)
    return placements


def render_bubble(
    frame: Frame,
    placement: BubblePlacement,
    visible_chars: Optional[int] = None,
) -> None:
    """Draw a placed bubble using ASCII borders, header, body, source and tail."""
    x, y, w, h = placement.rect
    if w < 4 or h < 3:
        return
    frame.fill(x, y, w, h, " ", NAVY)
    border = placement.border_style
    top_ch = "=" if placement.kind == "narration" else "-"
    frame.text(x, y, "+" + top_ch * (w - 2) + "+", border, max_width=w)
    frame.text(x, y + h - 1, "+" + top_ch * (w - 2) + "+", border, max_width=w)
    for row in range(1, h - 1):
        frame.put(x, y + row, "|", border)
        frame.put(x + w - 1, y + row, "|", border)
    if placement.header:
        header_text = _clip_ascii(placement.header, max(1, w - 4))
        frame.fill(x + 1, y + 1, max(0, len(header_text) + 2), 1, " ", placement.header_style)
        frame.text(x + 2, y + 1, header_text, placement.header_style, max_width=max(1, w - 4))
    inner_w = max(1, w - 4)
    max_text_rows = max(0, h - 3 - (1 if placement.source else 0))
    visible = placement.text if visible_chars is None else placement.text[: max(0, int(visible_chars))]
    shown_lines = wrap_text(visible, inner_w)
    if len(shown_lines) > max_text_rows:
        shown_lines = shown_lines[:max_text_rows]
    for i in range(max_text_rows):
        line = shown_lines[i] if i < len(shown_lines) else ""
        frame.text(x + 2, y + 2 + i, line, placement.text_style, max_width=inner_w)
    if visible_chars is not None and int(visible_chars) < len(placement.text):
        cursor_idx = max(0, int(visible_chars))
        # Place an ASCII cursor after the currently visible text.
        row_idx = min(max_text_rows - 1, max(0, len(shown_lines) - 1))
        col = len(shown_lines[-1]) if shown_lines else 0
        if max_text_rows > 0 and col < inner_w:
            frame.put(x + 2 + col, y + 2 + row_idx, "_", NAVY_CYAN)
    if placement.source:
        frame.text(x + 2, y + h - 2, placement.source, NAVY_DIM, max_width=inner_w)
    for tx, ty, ch, st in placement.tail_cells:
        frame.put(tx, ty, ch, st)


# ---------------------------------------------------------------------------
# Character and animal animation (ASCII)
# ---------------------------------------------------------------------------


def _actor_phase(actor: Actor) -> int:
    return sum(ord(ch) for ch in actor.id) % 4


def actor_art(actor: Actor, t: float, *, speaking: bool = False, gesture: str = "") -> Tuple[List[str], int, int]:
    """Return ``(rows, head_row, head_center_x)`` for an actor."""
    phase = _actor_phase(actor)
    bob = 1 if int(t * 2.2 + phase) % 2 == 0 else 0
    blink = (t + phase * 0.37) % 4.6 < 0.16
    mouth = "o" if (speaking and int(t * 7.0) % 2 == 0) else "."
    eyes = "- -" if blink else "o.o"
    step = int(t * 5.0 + phase) % 2 == 0
    role = actor.role
    facing_left = actor.facing < 0

    if role == "sheep":
        return [
            "  /\\_/\\  ",
            f" ( {eyes} ) ",
            " /|_|_|\\ " if step else " /|_|_|\\ ",
            "  ^   ^  ",
        ], 1, 5
    if role in ("camel", "donkey"):
        if role == "donkey":
            return [
                "  /\\  /\\  ",
                f" ( {eyes} ) ",
                " /|___|\\  ",
                "  |   |   " if step else " /|   |\\  ",
            ], 1, 5
        return [
            "   __     ",
            "  /  \\__  ",
            f" |  {eyes} \\__",
            " /|  | | |\\ ",
            "  |  | | |  ",
        ], 2, 6
    if role == "bird":
        return [
            " /\\ /\\ ",
            f"( {eyes} )",
            " \\ v / ",
        ], 1, 4
    if role == "lion":
        return [
            " \\#####/ ",
            f" ( {eyes} ) ",
            " /|\\_/|\\ ",
            "  |   |  ",
        ], 1, 5

    # Human and human-like roles.
    if role == "baby":
        return [
            "  _o_  ",
            " ( o.o )" if not speaking else " ( o_o )",
            " /|___|\\ ",
        ], 1, 4
    if role == "goliath":
        arms = " /|#|#|\\" if not (speaking and int(t * 5) % 2 == 0) else " /|#|#|/ "
        return [
            "   [=====]   ",
            f"  ( {eyes} )  " if not blink else "  ( - - )  ",
            "  /|#####|\\  ",
            arms,
            "  | |###| |  ",
            "  | |   | |  ",
            " /| |   | |\\ ",
            "  /       \\  ",
        ], 1, 6
    if role in ("child", "audience"):
        return [
            "  ___  ",
            f" ({eyes}) ",
            " /|_|\\ ",
            " /   \\ " if step else " \\   / ",
        ], 1, 4
    if role in ("listen", "disciple", "jury"):
        return [
            "  ___  ",
            f" ({eyes}) ",
            " /|_|\\ ",
            "  |_|  ",
        ], 1, 4
    if role == "prisoner":
        chain = "=" if step else "-"
        return [
            "  ___  ",
            f" ({eyes}) ",
            f" /|_|\\{chain}",
            "  |_|  ",
            " /   \\ ",
        ], 1, 4
    if role == "freed_prisoner":
        arm = "/" if step else "\\"
        return [
            "  ___   ",
            f" ({eyes})  ",
            f" /|_|\\ {arm} ",
            "  |_|   ",
            " /   \\  ",
        ], 1, 4
    if role == "angel":
        wing = "/\\" if int(t * 3 + phase) % 2 == 0 else "\\/"
        return [
            f"   * * *    ",
            f"  {wing}({eyes}){wing}  ",
            "   /|_|\\   ",
            " /~~|_|~~\\ ",
            "   /   \\   ",
        ], 1, 5
    if role == "david":
        sling = "o" if int(t * 4) % 2 == 0 else " "
        return [
            "  ___  ",
            f" ({eyes}) ",
            f" /|_|\\ {sling}",
            " /   \\ " if step else " \\   / ",
        ], 1, 4
    if role == "socrates":
        beard = "\\___/" if not speaking else "\\_o_/"
        arm = "/" if speaking and gesture in ("raise", "point", "teach") else "|"
        return [
            "  ___  ",
            f" ({eyes}) ",
            f"  {beard}  ",
            f" /=====\\ {arm}",
            "  | | |  ",
            " /     \\ ",
        ], 1, 4
    if role == "jesus":
        if speaking and gesture in ("teach", "raise", "point"):
            arms = "/|   |\\" if int(t * 3) % 2 == 0 else "\\|   |/"
        else:
            arms = " /|_|\\ "
        return [
            "  ___  ",
            f" ({eyes}) ",
            f" {arms} ",
            "  |~+~|  ",
            " /     \\ ",
        ], 1, 4
    if role == "mary":
        return [
            "  ___  ",
            f" ({eyes}) ",
            " /~~~\\ ",
            "  |~|  ",
            " /   \\ ",
        ], 1, 4
    if role == "joseph":
        staff = "|" if step else "|"
        return [
            "  ___  ",
            f" ({eyes})  ",
            f" /|~|\\ {staff}",
            "  |~|  ",
            " /   \\ ",
        ], 1, 4
    if role == "shepherd":
        return [
            "  ___   ",
            f" ({eyes})  ",
            " /|~|\\ |",
            "  |~|   ",
            " /   \\  ",
        ], 1, 4
    if role == "wise_man":
        gift = "[+]" if int(t * 2) % 2 == 0 else "[*]"
        return [
            "  ^_^   ",
            f" ({eyes})  ",
            f" /|~|\\ {gift}"[:10],
            "  |~|   ",
            " /   \\  ",
        ], 1, 4
    if role in ("saul", "king"):
        return [
            "  \\^/  ",
            f" ({eyes}) ",
            " /|~|\\ ",
            "  |~|  ",
            " /   \\ ",
        ], 1, 4
    if role in ("soldier", "israelite", "philistine"):
        return [
            "  _^_  ",
            f" ({eyes}) ",
            " /|#|\\ ",
            "  |#|  ",
            " /   \\ ",
        ], 1, 4
    if role == "glaucon":
        return [
            "  ___  ",
            f" ({eyes}) ",
            " /|~|\\ ",
            "  | |  ",
            " /   \\ ",
        ], 1, 4
    if role == "plato":
        scroll = "=" if int(t * 1.5) % 2 == 0 else "-"
        return [
            "  ___   ",
            f" ({eyes})  ",
            f" /|~|\\ {scroll}",
            "  |~|   ",
            " /   \\  ",
        ], 1, 4
    if role == "sophist":
        mask = "/\\" if not speaking else "o o"
        return [
            "  _^_  ",
            f" ({eyes}) ",
            f" /|~|\\ {mask[:2]}",
            "  |~|  ",
            " /   \\ ",
        ], 1, 4
    if role == "augustine":
        book = "[=]" if int(t * 1.2) % 2 == 0 else "[~]"
        return [
            "  ___   ",
            f" ({eyes})  ",
            f" /|~|\\ {book}",
            "  |~|   ",
            " /   \\  ",
        ], 1, 4
    if role == "pilgrim":
        pack = "&" if step else "%"
        return [
            "  ___   ",
            f" ({eyes})  ",
            f" /|~|\\ |",
            f"  |~|  {pack}",
            " /   \\  ",
        ], 1, 4
    if role == "evangelist":
        lamp = "*" if int(t * 2) % 2 == 0 else "+"
        return [
            "  ___   ",
            f" ({eyes})  ",
            f" /|~|\\ {lamp}",
            "  |~|   ",
            " /   \\  ",
        ], 1, 4
    if role == "giant":
        arms = " /|##|\\" if not (speaking and gesture in ("raise", "point", "threaten")) else " \\|##|/ "
        return [
            "  [===]  ",
            f" ( {eyes} ) ",
            "  /|##|\\  ",
            arms,
            "  | ## |  ",
            "  |    |  ",
            " /|    |\\ ",
            "  /    \\  ",
        ], 1, 5
    if role in ("roman", "citizen"):
        return [
            "  ___  ",
            f" ({eyes}) ",
            " /|~|\\ ",
            "  |~|  ",
            " /   \\ ",
        ], 1, 4
    if role == "watchman":
        return [
            "  _^_   ",
            f" ({eyes})  ",
            " /|#|\\ |",
            "  |#|   ",
            " /   \\  ",
        ], 1, 4
    # Generic robed person with gesture-aware arms.
    if speaking and gesture in ("raise", "point", "teach", "pray", "wave", "hold"):
        arms = "\\|_|/ " if int(t * 3) % 2 == 0 else " /|_|\\ "
    elif speaking and int(t * 4) % 2 == 0:
        arms = " \\|_|/ "
    else:
        arms = " /|_|\\ "
    return [
        "  ___  ",
        f" ({eyes}) ",
        arms,
        "  |_|  ",
        " /   \\ " if step else " \\   / ",
    ], 1, 4


def draw_actor(
    frame: Frame,
    actor: Actor,
    x: int,
    baseline: int,
    t: float,
    *,
    speaking: bool = False,
    gesture: str = "",
    label_area: bool = True,
) -> Tuple[int, int]:
    """Draw an actor with its feet at ``baseline``; return head anchor (x, y)."""
    rows, head_row, head_col = actor_art(actor, t, speaking=speaking, gesture=gesture)
    width = max(len(row) for row in rows)
    top = baseline - len(rows) + 1
    if actor.elevation:
        top -= int(round(actor.elevation * max(2, frame.h * 0.35)))
    primary = actor.style if actor.style in NAVY_PALETTE else NAVY
    for i, row in enumerate(rows):
        style = NAVY if i == head_row else primary
        if speaking and i in (head_row, head_row + 2) and int(t * 4) % 2 == 0:
            style = NAVY_GOLD
        frame.text(x, top + i, row, style, max_width=width)
    if speaking and gesture:
        gx = x + width if actor.facing >= 0 else max(0, x - 1)
        g = str(gesture).lower()
        if g in ("raise", "point", "teach", "pray"):
            ch = "*"
        elif g in ("wave", "hold"):
            ch = "~"
        elif g in ("kneel", "bow"):
            ch = "_"
        else:
            ch = "+"
        frame.put(gx, top + head_row, ch, NAVY_GOLD)
    if actor.label and label_area:
        label = actor.name.upper()[: max(6, width + 2)]
        lx = x + max(0, (width - len(label)) // 2)
        if 0 <= baseline + 1 < frame.h:
            frame.text(lx, baseline + 1, label, NAVY_DIM, max_width=max(width, len(label)))
    anchor_x = x + head_col
    anchor_y = top + head_row
    return anchor_x, anchor_y


# ---------------------------------------------------------------------------
# Layered ASCII environments
# ---------------------------------------------------------------------------


def _draw_stars(frame: Frame, sx: int, sy: int, sw: int, sh: int, t: float, count: int = 22) -> None:
    span = max(1, int(sh * 0.55))
    for i in range(count):
        x = sx + (i * 37 + 11) % max(1, sw)
        y = sy + (i * 13 + 3) % span
        twinkle = int(t * 1.7 + i) % 4
        ch = "*" if twinkle == 0 else "+" if twinkle == 1 else "." if twinkle == 2 else "'"
        frame.put(x, y, ch, NAVY if twinkle < 2 else NAVY_DIM)


def _draw_cloud(frame: Frame, x: int, y: int, t: float, style: int = NAVY_DIM) -> None:
    drift = int(math.sin(t * 0.22 + x * 0.05) * 2)
    frame.text(x + drift, y, " .--. ", style, max_width=8)
    frame.text(x + drift + 1, y + 1, "(____)", style, max_width=8)


def _draw_mountain(frame: Frame, cx: int, base: int, height: int, style: int = NAVY_DIM) -> None:
    for i in range(height):
        y = base - height + i + 1
        frame.put(cx - i, y, "/", style)
        frame.put(cx + i, y, "\\", style)
    frame.put(cx - height + 1, base - 1, "*", NAVY)
    frame.put(cx + height - 1, base - 1, "*", NAVY)


def _draw_hills(frame: Frame, sx: int, base: int, sw: int, t: float, style: int = NAVY_DIM, amp: int = 3) -> None:
    for x in range(sx, sx + sw):
        wave = int(round(amp * math.sin((x - sx) * 0.085 + t * 0.04)))
        hy = base - wave
        frame.put(x, hy, "~" if (x + int(t * 2)) % 7 else "^", style)
        if hy + 1 < frame.h:
            frame.put(x, hy + 1, ".", NAVY_DIM)


def _draw_ground(frame: Frame, sx: int, sy: int, sw: int, sh: int, style: int = NAVY_DIM) -> None:
    ground_y = sy + sh - 3
    frame.text(sx, ground_y, "_" * sw, style, max_width=sw)
    for i in range(0, sw, 11):
        frame.put(sx + i + (int(time_phase(0)) % 2), ground_y + 1, ".", style)


def time_phase(value: int) -> int:
    return 0


def _draw_town(frame: Frame, sx: int, base: int, sw: int, t: float) -> None:
    bw = max(9, min(14, sw // 5))
    count = max(1, sw // bw)
    x = sx + 1
    for i in range(count):
        h = 3 + (i * 2) % 4
        w = bw - 2
        top = base - h
        frame.text(x, top, "/" + "-" * (w - 2) + "\\", NAVY_GOLD, max_width=w)
        for row in range(1, h):
            frame.text(x, top + row, "|" + " " * (w - 2) + "|", NAVY_DIM, max_width=w)
        for wx in range(x + 2, x + w - 2, 3):
            lit = (int(t * 0.8) + i + wx) % 3 != 0
            frame.put(wx, top + 1 + (wx % max(1, h - 2)), "*" if lit else ".", NAVY_GOLD if lit else NAVY_DIM)
        frame.text(x + w // 2 - 1, base - 1, "[]", NAVY_DIM, max_width=4)
        x += bw


def _draw_stable(frame: Frame, sx: int, sy: int, sw: int, sh: int, base: int, t: float) -> None:
    st_w = min(max(20, sw // 3), 32)
    st_x = sx + max(2, (sw - st_w) // 3)
    st_h = min(8, max(4, sh // 3))
    top = base - st_h
    frame.text(st_x, top, "/" + "\\" * 0 + "-" * (st_w - 2) + "\\", NAVY_GOLD, max_width=st_w)
    frame.text(st_x + 1, top + 1, "/" + " " * (st_w - 4) + "\\", NAVY_GOLD, max_width=st_w - 2)
    for row in range(2, st_h):
        frame.text(st_x, top + row, "|" + " " * (st_w - 2) + "|", NAVY_DIM, max_width=st_w)
    for px in range(st_x + 2, st_x + st_w - 1, 5):
        frame.put(px, top + 2, "|", NAVY_DIM)
    # Manger with warm hay and a soft gold star beam.
    mx = st_x + st_w // 2 - 4
    my = base - 3
    frame.text(mx, my, "+-----+", NAVY_GOLD, max_width=7)
    frame.text(mx, my + 1, "| ~~~ |"[:7], NAVY_RED, max_width=7)
    frame.text(mx, my + 2, "+-----+", NAVY_GOLD, max_width=7)
    beam_x = sx + sw - 10
    for i in range(max(0, min(sh - 4, 12))):
        frame.put(beam_x - i // 2, sy + 2 + i, "\\", NAVY_DIM)


def _draw_star(frame: Frame, cx: int, cy: int, t: float) -> None:
    pulse = 0 if int(t * 2.5) % 2 == 0 else 1
    frame.put(cx, cy, "*" if pulse == 0 else "+", SELECT_BAR)
    for dx, dy, ch in ((-2, 0, "-"), (2, 0, "-"), (0, -1, "|"), (0, 1, "|"), (-1, 0, "+"), (1, 0, "+")):
        frame.put(cx + dx, cy + dy, ch, NAVY_GOLD)


def _draw_palm(frame: Frame, x: int, base: int, t: float) -> None:
    sway = int(math.sin(t * 0.9 + x * 0.1) * 1)
    for row in range(4):
        frame.put(x, base - row, "|", NAVY_DIM)
    frame.text(x - 2 + sway, base - 5, "\\ | /", NAVY_GOLD, max_width=6)
    frame.put(x - 3 + sway, base - 4, "/", NAVY_DIM)
    frame.put(x + 3 + sway, base - 4, "\\", NAVY_DIM)


def _draw_birds(frame: Frame, sx: int, sy: int, sw: int, t: float, count: int = 3) -> None:
    for i in range(count):
        bx = sx + (int(t * (3.0 + i)) + i * 23) % max(1, sw)
        by = sy + 2 + (i * 5) % 6 + (1 if int(t * 3 + i) % 2 else 0)
        frame.text(bx, by, "v" if int(t * 5 + i) % 2 == 0 else "~", NAVY, max_width=2)


def _draw_cave(frame: Frame, sx: int, sy: int, sw: int, sh: int, t: float, bright: bool = False) -> None:
    # Rock walls and uneven ceiling.
    for x in range(sx, sx + sw):
        if (x * 7 + 3) % 5 < 2:
            frame.put(x, sy, "#", NAVY_DIM)
        if (x * 5 + 1) % 7 < 3:
            frame.put(x, sy + 1, ".", NAVY_DIM)
    for y in range(sy, sy + sh):
        if (y * 3) % 4 == 0:
            frame.put(sx, y, "#", NAVY_DIM)
        frame.put(sx + 1, y, ":", NAVY_DIM)
    # Fire behind the prisoners.
    fx = sx + int(sw * 0.78)
    fy = sy + max(2, sh // 2)
    flick = int(t * 6) % 2
    frame.text(fx - 2, fy, " ^ " if not flick else "  ^", NAVY_GOLD, max_width=4)
    frame.text(fx - 2, fy + 1, "(***)" if bright else "( * )", NAVY_RED if bright else NAVY_GOLD, max_width=5)
    frame.text(fx - 2, fy + 2, " /^\\ ", NAVY_DIM, max_width=5)
    # Low wall and carried puppets/shadows on the left wall.
    wall_y = fy + 3
    if wall_y < sy + sh - 2:
        frame.text(sx + 2, wall_y, "-" * max(4, sw // 2), NAVY_DIM, max_width=max(4, sw // 2))
    shadow_area_x = sx + 3
    shadow_area_y = sy + max(3, sh // 3)
    for i in range(3):
        px = shadow_area_x + i * 8
        bob = 1 if int(t * 1.6 + i) % 2 == 0 else 0
        frame.text(px, shadow_area_y + bob, "/|\\" if i % 2 == 0 else "(o)", NAVY_DIM, max_width=3)
        frame.put(px + 1, shadow_area_y + bob + 1, "~" if i != 1 else "=", NAVY_DIM)
    # Entrance light on the far right for ascent/return scenes.
    if bright:
        edge = sx + sw - 1
        for i in range(min(sh - 2, 10)):
            frame.put(edge - (i % 3), sy + 2 + i, "*", NAVY_GOLD)


def _draw_columns(frame: Frame, sx: int, base: int, sw: int, sh: int, t: float, count: int = 4) -> None:
    spacing = max(8, sw // max(1, count))
    for i in range(count):
        cx = sx + 3 + i * spacing
        if cx + 4 >= sx + sw:
            break
        top = max(2, base - max(4, int(sh * 0.45)))
        frame.text(cx, top, "====", NAVY_GOLD, max_width=5)
        for row in range(top + 1, base):
            frame.put(cx + 1, row, "|", NAVY)
            frame.put(cx + 2, row, "|", NAVY_DIM)
        frame.text(cx, base, "====", NAVY_GOLD, max_width=5)


def _draw_house(frame: Frame, x: int, base: int, w: int, h: int, *, sand: bool = False, rain: bool = False) -> None:
    frame.text(x, base - h, "  /" + "-" * max(2, w - 4) + "\\", NAVY_GOLD, max_width=w)
    for row in range(1, h):
        frame.text(x + 1, base - h + row, "|" + " " * max(1, w - 2) + "|", NAVY_GOLD if not sand else NAVY_DIM, max_width=w)
    frame.text(x + w // 2 - 1, base - 2, "[]", NAVY_DIM, max_width=3)
    frame.text(x - 1, base, "/" + "_" * max(2, w) + "\\", NAVY if not sand else NAVY_DIM, max_width=w + 2)
    if rain:
        for i in range(10):
            rx = x - 2 + (i * 5 + int(0)) % (w + 4)
            frame.put(rx, base - h - 2 - (i % 3), "/", NAVY_DIM)


def _draw_rain(frame: Frame, sx: int, sy: int, sw: int, sh: int, t: float, count: int = 12) -> None:
    for i in range(count):
        rx = sx + (i * 17 + int(t * 9.0)) % max(1, sw)
        ry = sy + (i * 7 + int(t * 13.0)) % max(1, sh - 2)
        frame.put(rx, ry, "/", NAVY_DIM)


def _draw_leaves(frame: Frame, sx: int, sy: int, sw: int, sh: int, t: float, count: int = 10) -> None:
    for i in range(count):
        lx = sx + (i * 23 + int(t * (3.0 + i % 2))) % max(1, sw)
        ly = sy + (i * 11 + int(t * (2.0 + (i % 3) * 0.6))) % max(1, sh - 2)
        ch = "*" if i % 2 == 0 else "+"
        frame.put(lx, ly, ch, NAVY_GOLD if i % 3 else NAVY_CYAN)


def _draw_lantern(frame: Frame, x: int, y: int, t: float) -> None:
    if math.sin(t * 1.3 + x * 0.2) > -0.4:
        frame.put(x, y, "|", NAVY_DIM)
        frame.put(x, y + 1, "*" if int(t * 1.5 + x) % 2 == 0 else "o", NAVY_GOLD)
        frame.put(x, y + 2, "|", NAVY_DIM)


def _draw_smoke(frame: Frame, sx: int, sy: int, sw: int, sh: int, t: float) -> None:
    for i in range(max(2, sw // 16)):
        px = sx + (i * 21 + int(t * 1.5)) % max(1, sw)
        py = sy + 1 + (i * 5 + int(t * 0.8)) % max(1, sh // 3)
        frame.put(px, py, "~" if i % 2 else ":", NAVY_DIM)


def _draw_city_skyline(frame: Frame, sx: int, base: int, sw: int, t: float, style: int = NAVY_GOLD, burning: bool = False) -> None:
    count = max(2, sw // 12)
    for i in range(count):
        bw = max(5, min(10, sw // max(1, count + 1)))
        bx = sx + 2 + i * (bw + 2)
        if bx + bw >= sx + sw:
            break
        h = 3 + (i * 3) % 5
        frame.text(bx, base - h, "/" + "-" * (bw - 2) + "\\", style, max_width=bw)
        for row in range(1, h):
            frame.text(bx, base - h + row, "|" + " " * (bw - 2) + "|", NAVY_DIM, max_width=bw)
        for wx in range(bx + 2, bx + bw - 2, 3):
            lit = (int(t * 0.7) + i + wx) % 3 != 0
            frame.put(wx, base - h + 1 + (wx % max(1, h - 2)), "*" if lit else ".", style if lit else NAVY_DIM)
        if burning:
            frame.put(bx + bw // 2, base - h - 1, "*" if int(t * 2 + i) % 2 else "^", NAVY_RED)
            frame.put(bx + bw // 2 + 1, base - h - 2, ".", NAVY_GOLD)


def _draw_reeds(frame: Frame, sx: int, base: int, sw: int, t: float) -> None:
    for i in range(max(2, sw // 10)):
        rx = sx + 2 + i * 10
        if rx >= sx + sw:
            break
        sway = 1 if math.sin(t * 0.8 + i) > 0 else 0
        frame.text(rx, base - 2, "|" if not sway else "/", NAVY_DIM, max_width=2)
        frame.put(rx + sway, base - 3, "^", NAVY_DIM)


def _draw_forest_layer(frame: Frame, sx: int, base: int, sw: int, style: int = NAVY_DIM) -> None:
    for x in range(sx, sx + sw, 7):
        frame.put(x, base - 1, "^", style)
        frame.put(x + 1, base - 2, "/", style)
        frame.put(x + 2, base - 1, "|", style)


def _draw_light_beams(frame: Frame, cx: int, sy: int, sh: int, style: int = NAVY_GOLD) -> None:
    for i in range(max(2, min(sh - 2, 8))):
        frame.put(cx - i, sy + i, "\\", style)
        frame.put(cx + i, sy + i, "/", style)
        frame.put(cx, sy + i, "|", style)


def draw_backdrop(
    frame: Frame,
    backdrop: str,
    rect: Tuple[int, int, int, int],
    t: float,
    ascii_only: bool = False,
) -> None:
    """Draw a layered ASCII environment clipped to ``rect``."""
    sx, sy, sw, sh = [int(v) for v in rect]
    if sw <= 0 or sh <= 0:
        return
    sx = max(0, sx); sy = max(0, sy)
    sw = min(sw, frame.w - sx); sh = min(sh, frame.h - sy)
    if sw <= 0 or sh <= 0:
        return
    key = (backdrop or "hillside").lower()
    base = sy + sh - 3

    # Common sky elements.
    if key in ("stable", "angel_host", "wise_men", "reflection", "shepherds_field",
               "bethlehem_night", "road_bethlehem", "victory_reflection", "final_reflection"):
        _draw_stars(frame, sx, sy, sw, sh, t, count=20 if sw >= 40 else 8)
    if key in ("galilee_hillside", "beatitudes", "salt_light", "lords_prayer",
               "love_enemies", "lilies_field", "narrow_gate", "builders", "outside_sun"):
        # Warm sun and drifting clouds.
        sun_x = sx + sw - 9
        sun_y = sy + 3
        rays = "\\ | /" if int(t * 1.4) % 2 == 0 else "- * -"
        frame.text(sun_x, sun_y, "(O)", NAVY_GOLD, max_width=3)
        frame.text(sun_x - 2, sun_y, rays[:5], NAVY_DIM, max_width=5)
        for ci in range(max(0, sw // 26)):
            _draw_cloud(frame, sx + 6 + ci * 24 + int(t * 1.2) % 6, sy + 2 + (ci % 2) * 2, t)
        _draw_birds(frame, sx, sy, sw, t, count=2)

    if key in ("road_bethlehem", "bethlehem_night"):
        _draw_hills(frame, sx, base, sw, t, NAVY_DIM, amp=2)
        _draw_mountain(frame, sx + sw // 5, base, min(5, max(2, sh // 4)))
        _draw_mountain(frame, sx + sw * 2 // 3, base, min(4, max(2, sh // 5)))
        if key == "bethlehem_night":
            _draw_town(frame, sx + 2, base, sw, t)
        else:
            for i in range(max(0, sw // 18)):
                _draw_palm(frame, sx + 5 + i * 19, base, t)
            # Winding road.
            for row in range(0, sh - 3):
                rx = sx + sw // 2 + int(math.sin(row * 0.45) * 4)
                frame.put(rx, sy + row + 2, ".", NAVY_DIM)
                frame.put(rx + 1, sy + row + 2, ":", NAVY_DIM)
        _draw_star(frame, sx + sw - 10, sy + 3, t)
        _draw_ground(frame, sx, sy, sw, sh)
    elif key in ("stable", "shepherd_visit", "reflection"):
        _draw_stars(frame, sx, sy, sw, sh, t, count=16)
        _draw_stable(frame, sx, sy, sw, sh, base, t)
        _draw_ground(frame, sx, sy, sw, sh)
        _draw_star(frame, sx + sw - 10, sy + 3, t)
    elif key == "shepherds_field":
        _draw_hills(frame, sx, base, sw, t, NAVY_DIM, amp=2)
        for i in range(3):
            _draw_cloud(frame, sx + 5 + i * 19, sy + 2 + i % 2, t)
        # Campfire flicker.
        fx = sx + sw // 2
        fy = base - 1
        frame.text(fx, fy, "( * )" if int(t * 7) % 2 == 0 else "(**)", NAVY_RED, max_width=5)
        frame.text(fx - 1, fy + 1, " /|\\", NAVY_DIM, max_width=4)
        _draw_ground(frame, sx, sy, sw, sh)
    elif key == "angel_host":
        _draw_hills(frame, sx, base, sw, t, NAVY_DIM, amp=2)
        # Radiating glory behind the heavenly host.
        cx = sx + sw // 2
        cy = sy + max(3, sh // 4)
        for i in range(max(0, min(sh - 4, 8))):
            if cy - i >= sy:
                frame.put(cx, cy - i, "|", NAVY_GOLD)
            frame.put(max(sx, cx - i - 2), cy, "-", NAVY_DIM)
            frame.put(min(sx + sw - 1, cx + i + 2), cy, "-", NAVY_DIM)
        _draw_ground(frame, sx, sy, sw, sh)
    elif key == "wise_men":
        _draw_hills(frame, sx, base, sw, t, NAVY_DIM, amp=2)
        _draw_town(frame, sx + 1, base, sw, t)
        _draw_star(frame, sx + sw - 10, sy + 3, t)
        # House door where the later visit takes place.
        hx = sx + max(4, sw // 2 - 8)
        frame.text(hx, base - 5, "  /----\\", NAVY_GOLD, max_width=9)
        frame.text(hx, base - 4, "  |    |", NAVY_DIM, max_width=9)
        frame.text(hx, base - 3, "  | [] |", NAVY_GOLD, max_width=9)
        frame.text(hx, base - 2, "  |____|", NAVY_DIM, max_width=9)
        _draw_ground(frame, sx, sy, sw, sh)
    elif key in ("valley_elah", "goliath_face", "victory_reflection"):
        _draw_hills(frame, sx, base, sw, t, NAVY_DIM, amp=2)
        _draw_mountain(frame, sx + sw // 6, base, min(5, max(2, sh // 4)))
        _draw_mountain(frame, sx + sw * 5 // 6, base, min(5, max(2, sh // 4)))
        # Distant opposing armies: rows of tiny spear/helmet marks.
        army_y = base - 4
        for side_x, style, label in ((sx + 3, NAVY_DIM, "ISRAEL"), (sx + sw - 14, NAVY_GOLD, "PHILISTIA")):
            frame.text(side_x, army_y - 1, label, style, max_width=10)
            for i in range(8):
                frame.put(side_x + i, army_y, "^", style)
                frame.put(side_x + i, army_y + 1, "|", style)
        # Brook and valley grass.
        for x in range(sx + sw // 3, sx + sw * 2 // 3):
            wave = "~" if (x + int(t * 3)) % 4 else "-"
            frame.put(x, base - 1, wave, NAVY_CYAN)
        _draw_ground(frame, sx, sy, sw, sh)
    elif key in ("david_sheep", "brook_stones"):
        _draw_hills(frame, sx, base, sw, t, NAVY_DIM, amp=2)
        _draw_palm(frame, sx + sw - 5, base, t)
        if key == "brook_stones":
            for x in range(sx + 2, sx + sw - 2):
                frame.put(x, base - 1, "~" if (x + int(t * 3)) % 4 else "-", NAVY_CYAN)
            sx_stone = sx + sw // 2
            for i in range(5):
                frame.put(sx_stone + i * 2, base - 2, "o", NAVY_GOLD)
            frame.text(sx_stone - 4, base - 3, "FIVE SMOOTH STONES", NAVY_DIM, max_width=24)
        else:
            frame.text(sx + 3, base - 2, "~ brook ~", NAVY_CYAN, max_width=12)
        _draw_ground(frame, sx, sy, sw, sh)
    elif key == "israelite_camp":
        _draw_hills(frame, sx, base, sw, t, NAVY_DIM, amp=2)
        for i in range(max(1, sw // 12)):
            tx = sx + 3 + i * 12
            frame.text(tx, base - 4, "  /\\  ", NAVY_GOLD, max_width=6)
            frame.text(tx, base - 3, " /  \\ ", NAVY_DIM, max_width=6)
            frame.text(tx, base - 2, "/____\\", NAVY_DIM, max_width=6)
        for i in range(0, sw, 9):
            frame.put(sx + i + 2, base - 5, "|", NAVY_DIM)
        _draw_ground(frame, sx, sy, sw, sh)
    elif key in ("galilee_hillside", "beatitudes", "lords_prayer", "love_enemies", "closing_hillside"):
        _draw_hills(frame, sx, base, sw, t, NAVY_DIM, amp=3)
        # Lake and far shore.
        lake_y = base - 2
        for x in range(sx, sx + sw):
            if x % 5 != 0:
                frame.put(x, lake_y, "~" if (x + int(t * 2)) % 4 else "-", NAVY_CYAN)
        for i in range(max(1, sw // 18)):
            frame.text(sx + 2 + i * 17, base - 4, "^^", NAVY_DIM, max_width=4)
            frame.text(sx + 4 + i * 17, base - 3, "^", NAVY_DIM, max_width=2)
        _draw_ground(frame, sx, sy, sw, sh)
    elif key == "salt_light":
        _draw_hills(frame, sx, base, sw, t, NAVY_DIM, amp=3)
        # City on a hill and a candle on a stand.
        cx = sx + 5
        _draw_town(frame, cx, base - 1, min(sw // 2, 28), t)
        lx = sx + sw - 14
        frame.text(lx, base - 5, "  *  ", NAVY_GOLD, max_width=5)
        frame.text(lx, base - 4, " /|\\ ", NAVY_GOLD, max_width=5)
        frame.text(lx, base - 3, " _|_ ", NAVY_DIM, max_width=5)
        _draw_ground(frame, sx, sy, sw, sh)
    elif key == "lilies_field":
        _draw_hills(frame, sx, base, sw, t, NAVY_DIM, amp=3)
        for i in range(max(2, sw // 9)):
            fx = sx + 3 + i * 9
            fy = base - 2 - (i % 2)
            frame.text(fx, fy, "\\|/" if int(t * 1.5 + i) % 2 else "(*)", NAVY_GOLD, max_width=4)
        _draw_ground(frame, sx, sy, sw, sh)
    elif key == "narrow_gate":
        _draw_hills(frame, sx, base, sw, t, NAVY_DIM, amp=3)
        # Wide gate on the left, narrow gate on the right.
        frame.text(sx + 5, base - 5, "  ____  ", NAVY_DIM, max_width=9)
        frame.text(sx + 5, base - 4, " /    \\ ", NAVY_DIM, max_width=9)
        frame.text(sx + 5, base - 3, "/      \\", NAVY_DIM, max_width=9)
        frame.text(sx + 5, base - 2, "|      |", NAVY_DIM, max_width=9)
        nx = sx + sw - 18
        frame.text(nx, base - 5, "  /\\  ", NAVY_GOLD, max_width=6)
        frame.text(nx, base - 4, " /  \\ ", NAVY_GOLD, max_width=6)
        frame.text(nx, base - 3, "/    \\", NAVY_GOLD, max_width=6)
        frame.text(nx, base - 2, "|    |", NAVY_GOLD, max_width=6)
        frame.text(sx + 7, base - 1, "WIDE", NAVY_DIM, max_width=6)
        frame.text(nx + 1, base - 1, "NARROW", NAVY_GOLD, max_width=8)
        _draw_ground(frame, sx, sy, sw, sh)
    elif key == "builders":
        _draw_hills(frame, sx, base, sw, t, NAVY_DIM, amp=2)
        _draw_house(frame, sx + 3, base, 15, 4, rain=True)
        _draw_house(frame, sx + sw - 22, base, 15, 4, sand=True, rain=True)
        frame.text(sx + 4, base + 1, "ROCK", NAVY_GOLD, max_width=8)
        frame.text(sx + sw - 21, base + 1, "SAND", NAVY_GOLD, max_width=8)
        # Rain streaks.
        for i in range(max(4, sw // 6)):
            rx = sx + (i * 7 + int(t * 12)) % max(1, sw)
            ry = sy + 2 + (i * 3 + int(t * 9)) % max(1, sh - 5)
            frame.put(rx, ry, "/", NAVY_CYAN)
        _draw_ground(frame, sx, sy, sw, sh)
    elif key in ("cave", "cave_turn", "cave_ascent", "return_cave"):
        _draw_cave(frame, sx, sy, sw, sh, t, bright=key in ("cave_ascent", "return_cave"))
        # Rough floor.
        frame.text(sx, base, "_" * sw, NAVY_DIM, max_width=sw)
    elif key in ("outside_sun",):
        _draw_stars(frame, sx, sy, sw, sh, t, count=6)
        # Big sun and open sky.
        frame.text(sx + sw - 13, sy + 3, "  \\ | /  ", NAVY_GOLD, max_width=9)
        frame.text(sx + sw - 13, sy + 4, " --(O)-- ", NAVY_GOLD, max_width=9)
        frame.text(sx + sw - 13, sy + 5, "  / | \\  ", NAVY_GOLD, max_width=9)
        _draw_hills(frame, sx, base, sw, t, NAVY_DIM, amp=2)
        _draw_palm(frame, sx + 5, base, t)
        _draw_palm(frame, sx + 12, base, t)
        for i in range(max(2, sw // 20)):
            frame.put(sx + 18 + i * 19, base - 4, "T", NAVY_DIM)
            frame.put(sx + 18 + i * 19, base - 3, "|", NAVY_DIM)
        for x in range(sx + sw // 2, sx + sw):
            frame.put(x, base - 1, "~" if (x + int(t * 3)) % 4 else "-", NAVY_CYAN)
        _draw_ground(frame, sx, sy, sw, sh)
    elif key in ("athens_court", "athens_agora", "trial_defense", "verdict", "final_reflection"):
        _draw_hills(frame, sx, base, sw, t, NAVY_DIM, amp=1)
        _draw_columns(frame, sx, base, sw, sh, t, count=5 if sw >= 60 else 3)
        # Pediment / courthouse roof.
        roof_w = min(sw - 4, 54)
        rx = sx + max(2, (sw - roof_w) // 2)
        frame.text(rx + roof_w // 2 - 2, sy + 2, "/\\", NAVY_GOLD, max_width=4)
        frame.text(rx + 2, sy + 3, "/" + "-" * max(4, roof_w - 4) + "\\", NAVY_GOLD, max_width=roof_w)
        if key in ("athens_agora",):
            for i in range(max(1, sw // 14)):
                frame.text(sx + 4 + i * 14, base - 3, "[]", NAVY_DIM, max_width=3)
        elif key in ("athens_court", "trial_defense", "verdict"):
            # Jury rows at the side.
            for i in range(4):
                frame.put(sx + sw - 7 - (i % 2) * 2, base - 3 - i, "o", NAVY_DIM)
                frame.put(sx + sw - 7 - (i % 2) * 2, base - 2 - i, "|", NAVY_DIM)
        _draw_ground(frame, sx, sy, sw, sh)
    elif key == "prison_cell":
        _draw_stars(frame, sx, sy, sw, sh, t, count=4)
        # Stone cell with a barred window and a small lamp.
        for x in range(sx, sx + sw):
            if (x * 5) % 9 < 3:
                frame.put(x, sy, "#", NAVY_DIM)
            frame.put(x, base, "_", NAVY_DIM)
        wx = sx + sw - 14
        wy = sy + 3
        frame.text(wx, wy, ".------.", NAVY_CYAN, max_width=9)
        for row in range(1, 4):
            frame.text(wx, wy + row, "|" + ".|.|."[:7] + "|", NAVY_DIM, max_width=9)
        frame.text(wx, wy + 4, "'------'", NAVY_CYAN, max_width=9)
        _draw_lantern(frame, sx + 5, sy + 4, t)
        frame.text(sx + sw // 3, base - 1, "~ bench ~", NAVY_DIM, max_width=12)
        _draw_ground(frame, sx, sy, sw, sh)
    elif key == "sophist_studio":
        _draw_columns(frame, sx, base, sw, sh, t, count=4 if sw >= 60 else 2)
        # Hanging masks, scrolls and a low table.
        frame.text(sx + sw // 2 - 6, sy + 3, "(o)  [=]  (o)", NAVY_GOLD, max_width=18)
        frame.text(sx + sw // 2 - 5, base - 2, "/------------\\", NAVY_DIM, max_width=16)
        frame.text(sx + sw // 2 - 4, base - 1, "|== scroll ==|", NAVY_GOLD, max_width=16)
        _draw_lantern(frame, sx + 4, sy + 4, t)
        _draw_ground(frame, sx, sy, sw, sh)
    elif key == "saul_court":
        _draw_stars(frame, sx, sy, sw, sh, t, count=12)
        _draw_hills(frame, sx, base, sw, t, NAVY_DIM, amp=2)
        for i in range(max(1, sw // 14)):
            tx = sx + 3 + i * 14
            frame.text(tx, base - 4, "  /\\  ", NAVY_GOLD, max_width=6)
            frame.text(tx, base - 3, " /  \\ ", NAVY_DIM, max_width=6)
            frame.text(tx, base - 2, "/____\\", NAVY_DIM, max_width=6)
        frame.text(sx + sw // 2 + 4, base - 5, "  /\\  ", NAVY_GOLD, max_width=6)
        frame.text(sx + sw // 2 + 2, base - 4, " /__\\ ", NAVY_GOLD, max_width=7)
        frame.text(sx + sw // 2 + 1, base - 3, "|[]  []|", NAVY_GOLD, max_width=8)
        _draw_ground(frame, sx, sy, sw, sh)
    elif key in ("rome_street", "augustine_study"):
        _draw_stars(frame, sx, sy, sw, sh, t, count=10)
        if key == "rome_street":
            _draw_columns(frame, sx, base, sw, sh, t, count=5 if sw >= 60 else 3)
            _draw_city_skyline(frame, sx + 2, base, sw, t, NAVY_GOLD)
            frame.text(sx + 4, base - 1, "==== road ====", NAVY_DIM, max_width=16)
            _draw_lantern(frame, sx + sw - 8, sy + 4, t)
        else:
            # Quiet study with arched window, desk, book and candle.
            wx = sx + sw - 18
            wy = sy + 3
            frame.text(wx, wy, "   .--.   ", NAVY_CYAN, max_width=10)
            frame.text(wx, wy + 1, "  / ** \\  ", NAVY_DIM, max_width=10)
            frame.text(wx, wy + 2, " |  ||  | ", NAVY_GOLD, max_width=10)
            frame.text(wx, wy + 3, "  \\ ** /  ", NAVY_DIM, max_width=10)
            frame.text(wx, wy + 4, "   '--'   ", NAVY_CYAN, max_width=10)
            frame.text(sx + sw // 3, base - 2, "/----------------\\", NAVY_DIM, max_width=20)
            frame.text(sx + sw // 3 + 2, base - 3, "[=== book ===]", NAVY_GOLD, max_width=16)
            _draw_lantern(frame, sx + 5, sy + 5, t)
        _draw_ground(frame, sx, sy, sw, sh)
    elif key == "rome_burning":
        for x in range(sx, sx + sw):
            if (x * 3) % 7 < 3:
                frame.put(x, sy, ".", NAVY_DIM)
        _draw_city_skyline(frame, sx + 1, base, sw, t, NAVY_RED, burning=True)
        for i in range(max(4, sw // 8)):
            fx = sx + (i * 9 + int(t * 2.0)) % max(1, sw)
            fy = base - 1 - (i % 2)
            frame.put(fx, fy, "^" if int(t * 2 + i) % 2 else "*", NAVY_GOLD if i % 3 else NAVY_RED)
        _draw_smoke(frame, sx, sy, sw, sh, t)
        _draw_ground(frame, sx, sy, sw, sh)
    elif key == "two_cities":
        _draw_stars(frame, sx, sy, sw, sh, t, count=14)
        _draw_hills(frame, sx, base, sw, t, NAVY_DIM, amp=2)
        # Earthly city on the left, city of God on the right.
        _draw_city_skyline(frame, sx + 1, base, sw // 2, t, NAVY_RED)
        _draw_smoke(frame, sx + 2, sy + 2, sw // 2, sh // 2, t)
        cx = sx + sw * 3 // 4
        frame.text(cx - 6, base - 6, "  /\\  ", NAVY_GOLD, max_width=7)
        frame.text(cx - 8, base - 5, " /  \\ ", NAVY_GOLD, max_width=8)
        frame.text(cx - 10, base - 4, "/  *   \\", NAVY_GOLD, max_width=10)
        frame.text(cx - 12, base - 3, "/__|___|__\\", NAVY_CYAN, max_width=12)
        _draw_light_beams(frame, cx, sy + 2, max(4, sh // 2), NAVY_GOLD)
        for i in range(4):
            frame.put(cx - 10 + i * 6, base - 1, "=", NAVY_GOLD)
        _draw_ground(frame, sx, sy, sw, sh)
    elif key in ("pilgrim_road", "wicket_gate"):
        _draw_stars(frame, sx, sy, sw, sh, t, count=8)
        _draw_hills(frame, sx, base, sw, t, NAVY_DIM, amp=3)
        frame.text(sx + sw - 10, sy + 2, "(O)", NAVY_GOLD, max_width=3)
        for i in range(max(1, sw // 26)):
            _draw_cloud(frame, sx + 6 + i * 24, sy + 2 + i % 2, t)
        _draw_birds(frame, sx, sy, sw, t, count=2)
        if key == "wicket_gate":
            gx = sx + sw // 2 - 9
            frame.text(gx, base - 6, " _____", NAVY_GOLD, max_width=6)
            frame.text(gx, base - 5, "|  _  |", NAVY_GOLD, max_width=7)
            frame.text(gx, base - 4, "| | | |", NAVY_DIM, max_width=7)
            frame.text(gx, base - 3, "| | | |", NAVY_DIM, max_width=7)
            frame.text(gx, base - 2, "|_|_|_|", NAVY_GOLD, max_width=7)
            frame.text(gx - 5, base - 2, "WICKET GATE", NAVY_DIM, max_width=11)
            _draw_lantern(frame, gx - 2, base - 5, t)
        else:
            for row in range(max(2, sh - 4)):
                rx = sx + sw // 2 + int(math.sin(row * 0.5) * 5)
                frame.put(rx, sy + row + 2, ".", NAVY_DIM)
                frame.put(rx + 1, sy + row + 2, ":", NAVY_DIM)
            frame.text(sx + 4, base - 2, "[mile]", NAVY_GOLD, max_width=6)
        _draw_forest_layer(frame, sx, base, sw, NAVY_DIM)
        _draw_ground(frame, sx, sy, sw, sh)
    elif key == "slough_despair":
        for x in range(sx, sx + sw):
            frame.put(x, sy + 1, ".", NAVY_DIM)
            if (x + int(t)) % 5 == 0:
                frame.put(x, sy + 2, "~", NAVY_DIM)
        _draw_hills(frame, sx, base - 1, sw, t, NAVY_DIM, amp=2)
        # Muddy water bands and reeds.
        for row in range(2):
            y = base - 1 + row
            for x in range(sx, sx + sw):
                frame.put(x, y, "~" if (x + int(t * 1.5)) % 4 else "-", NAVY_DIM)
        _draw_reeds(frame, sx, base - 2, sw, t)
        frame.text(sx + sw // 2 - 7, sy + 3, "SL O U G H", NAVY_DIM, max_width=13)
        _draw_ground(frame, sx, sy, sw, sh)
    elif key == "cross_hill":
        _draw_stars(frame, sx, sy, sw, sh, t, count=8)
        _draw_hills(frame, sx, base, sw, t, NAVY_DIM, amp=3)
        cx = sx + sw // 2
        frame.text(cx - 2, base - 10, "_|_", NAVY_GOLD, max_width=3)
        frame.text(cx - 2, base - 9, " | ", NAVY_GOLD, max_width=3)
        frame.text(cx - 4, base - 8, "--|--", NAVY_GOLD, max_width=5)
        frame.text(cx - 2, base - 7, " | ", NAVY_GOLD, max_width=3)
        frame.text(cx - 2, base - 6, " | ", NAVY_GOLD, max_width=3)
        frame.text(cx - 2, base - 5, " | ", NAVY_GOLD, max_width=3)
        frame.text(cx - 1, base - 11, "*", NAVY_GOLD, max_width=1)
        _draw_light_beams(frame, cx, sy + 1, max(5, sh // 2), NAVY_GOLD)
        _draw_ground(frame, sx, sy, sw, sh)
    elif key == "vanity_fair":
        _draw_stars(frame, sx, sy, sw, sh, t, count=4)
        for i in range(max(2, sw // 12)):
            bx = sx + 2 + i * 12
            frame.text(bx, base - 6, " /\\ ", NAVY_GOLD, max_width=4)
            frame.text(bx, base - 5, "/  \\", NAVY_GOLD, max_width=4)
            frame.text(bx, base - 4, "|  |", NAVY_DIM, max_width=4)
            frame.text(bx, base - 3, "|==|", NAVY_CYAN if i % 2 else NAVY_RED, max_width=4)
            frame.put(bx + 2, base - 2, "o", NAVY_GOLD)
        # Restless crowd marks and dust.
        for i in range(max(4, sw // 12)):
            cx = sx + (i * 9 + int(t * 2.2)) % max(1, sw)
            frame.put(cx, base - 1, "o", NAVY_CYAN if i % 2 else NAVY_RED)
            frame.put(cx, base - 2, "|", NAVY_DIM)
        frame.text(sx + sw // 2 - 6, sy + 2, "VANITY FAIR", NAVY_GOLD, max_width=12)
        _draw_ground(frame, sx, sy, sw, sh)
    elif key == "river_crossing":
        _draw_stars(frame, sx, sy, sw, sh, t, count=10)
        _draw_hills(frame, sx, base - 2, sw, t, NAVY_DIM, amp=2)
        for row in range(3):
            y = base - 1 + row
            for x in range(sx, sx + sw):
                frame.put(x, y, "~" if (x + int(t * 1.4 + row)) % 4 else "-", NAVY_CYAN if row == 0 else NAVY_DIM)
        _draw_reeds(frame, sx, base - 3, sw, t)
        # Far shore light.
        frame.text(sx + sw - 12, sy + 3, "  /\\  ", NAVY_GOLD, max_width=6)
        frame.text(sx + sw - 14, sy + 4, " /  \\ ", NAVY_GOLD, max_width=7)
        frame.text(sx + sw - 16, sy + 5, "/  **  \\", NAVY_GOLD, max_width=9)
        _draw_ground(frame, sx, sy, sw, sh)
    elif key == "celestial_city":
        _draw_stars(frame, sx, sy, sw, sh, t, count=24)
        cx = sx + sw // 2
        _draw_light_beams(frame, cx, sy + 1, max(5, sh // 2), NAVY_GOLD)
        frame.text(cx - 10, base - 8, "   .------------.   ", NAVY_GOLD, max_width=20)
        frame.text(cx - 10, base - 7, "  /  /\\    /\\  \\  ", NAVY_GOLD, max_width=20)
        frame.text(cx - 10, base - 6, " |  /  \\  /  \\  | ", NAVY_GOLD, max_width=20)
        frame.text(cx - 10, base - 5, " | | [] | || [] | | ", NAVY_CYAN, max_width=20)
        frame.text(cx - 10, base - 4, " | |____|/  \\____|| ", NAVY_GOLD, max_width=20)
        frame.text(cx - 10, base - 3, " |____/  \\/  \\____|", NAVY_GOLD, max_width=20)
        frame.text(cx - 10, base - 2, "     |  []  |       ", NAVY_CYAN, max_width=20)
        for x in range(sx + 2, sx + sw - 2):
            frame.put(x, base - 1, "=" if (x + int(t * 2)) % 5 else "-", NAVY_GOLD)
        for i in range(3):
            tx = sx + 5 + i * 12
            frame.text(tx, base - 4, " & ", NAVY_CYAN, max_width=3)
            frame.put(tx + 1, base - 3, "|", NAVY_DIM)
        _draw_ground(frame, sx, sy, sw, sh)
    elif key in ("galilee_hillside",):
        _draw_hills(frame, sx, base, sw, t, NAVY_DIM, amp=3)
        _draw_ground(frame, sx, sy, sw, sh)
    else:
        _draw_hills(frame, sx, base, sw, t, NAVY_DIM, amp=3)
        _draw_ground(frame, sx, sy, sw, sh)


# ---------------------------------------------------------------------------
# Story stage rendering and reusable preview
# ---------------------------------------------------------------------------


def _actor_x(sx: int, sw: int, actor: Actor, art_w: int, t: float = 0.0) -> int:
    inner = max(1, sw - art_w)
    phase = sum(ord(ch) for ch in actor.id) % 7
    frac = float(actor.x)
    if actor.x_to >= 0.0 and abs(actor.x_to - actor.x) > 0.001:
        # Smooth cinematic movement between two marks.
        p = 0.5 + 0.5 * math.sin(t * 0.45 + phase * 0.7)
        frac = actor.x + (actor.x_to - actor.x) * p
    elif actor.walking or str(actor.motion).lower() in ("walk", "patrol", "sway"):
        # Gentle patrol movement so scenes feel alive without fast motion.
        span = 0.05 if str(actor.motion).lower() != "sway" else 0.02
        frac = actor.x + span * math.sin(t * 0.55 + phase)
    frac = max(0.0, min(1.0, frac))
    return sx + int(round(frac * inner))


def _actor_draw_all(
    frame: Frame,
    actors: Sequence[Actor],
    rect: Tuple[int, int, int, int],
    t: float,
    *,
    speaker_id: str = "",
    gesture: str = "",
    label: bool = True,
) -> Dict[str, Tuple[int, int]]:
    sx, sy, sw, sh = rect
    baseline = max(sy + 3, sy + sh - 2)
    anchors: Dict[str, Tuple[int, int]] = {}
    for actor in actors:
        try:
            rows, _head_row, _head_col = actor_art(actor, t, speaking=actor.id == speaker_id, gesture=gesture)
            art_w = max(4, max(len(r) for r in rows))
        except Exception:
            art_w = 7
        ax = _actor_x(sx, sw, actor, art_w, t)
        anchor = draw_actor(
            frame, actor, ax, baseline, t,
            speaking=(actor.id == speaker_id),
            gesture=gesture if actor.id == speaker_id else "",
            label_area=label,
        )
        anchors[actor.id] = anchor
    return anchors


def _draw_transition(
    frame: Frame,
    rect: Tuple[int, int, int, int],
    progress: float,
    style: str = "wipe",
) -> None:
    sx, sy, sw, sh = rect
    p = max(0.0, min(1.0, float(progress)))
    if p >= 1.0 or sw < 4 or sh < 2:
        return
    if style == "curtain":
        # Two soft gold curtains part from the centre.
        gap = int(p * (sw / 2.0))
        left = sx + sw // 2 - gap
        right = sx + sw // 2 + gap
        for edge_x, ch in ((left, "|"), (right, "|")):
            for dx, dch, st in ((0, ch, NAVY_GOLD), (-1 if edge_x < sx + sw // 2 else 1, ":", NAVY_CYAN)):
                xx = edge_x + dx
                if sx <= xx < sx + sw:
                    for y in range(sy, sy + sh):
                        frame.put(xx, y, dch, st)
        return
    if style == "iris":
        # Expanding diamond iris opening onto the new scene.
        cx = sx + sw // 2
        cy = sy + sh // 2
        radius = int(p * max(sw, sh) / 2.0)
        for dy in range(-radius, radius + 1):
            yy = cy + dy
            if not (sy <= yy < sy + sh):
                continue
            span = max(0, radius - abs(dy))
            for xx in (cx - span, cx + span):
                if sx <= xx < sx + sw:
                    frame.put(xx, yy, "+", NAVY_GOLD)
        return
    # Cinematic gold scanline wipe with soft trailing dots.
    x = sx + int(p * max(1, sw - 1))
    for dx, ch, st in ((0, "|", NAVY_GOLD), (1, ":", NAVY_CYAN), (2, ".", NAVY_DIM)):
        xx = x - dx
        if sx <= xx < sx + sw:
            for y in range(sy, sy + sh):
                frame.put(xx, y, ch, st)


def draw_stage_scene(
    frame: Frame,
    *,
    scene: StoryScene,
    line: DialogueLine,
    beat_text: str,
    rect: Tuple[int, int, int, int],
    t: float,
    visible_chars: Optional[int] = None,
    page_index: int = 0,
    page_count: int = 1,
    transition: float = 1.0,
    ascii_only: bool = False,
) -> Optional[BubblePlacement]:
    """Draw layered backdrop, actors and one anchored bubble inside ``rect``."""
    sx, sy, sw, sh = [int(v) for v in rect]
    if sw < 8 or sh < 4:
        return None
    draw_backdrop(frame, scene.backdrop, rect, t, ascii_only)
    speaker_id = line.speaker if line.kind != "narration" else ""
    anchors = _actor_draw_all(
        frame, scene.actors, rect, t,
        speaker_id=speaker_id,
        gesture=line.gesture,
        label=True,
    )
    anchor = None
    if line.kind != "narration" and line.speaker in anchors:
        anchor = anchors[line.speaker]
    placement = layout_bubble(
        beat_text,
        line=line,
        anchor=anchor,
        bounds=(sx, sy, sw, sh),
        page_index=page_index,
        page_count=page_count,
        max_width=min(48, max(20, sw - 8)),
    )
    transition_style = ("wipe", "curtain", "iris")[sum(ord(ch) for ch in scene.id) % 3]
    _draw_transition(frame, rect, transition, style=transition_style)
    render_bubble(frame, placement, visible_chars=visible_chars)
    return placement


class StoryChannel(BaseChannel):
    """Base class for Bible Stories TV, The Classics and future story channels."""

    channel_key = ""
    channel_title = "Story Channel"
    episodes: Tuple[StoryEpisode, ...] = ()
    source_badge = ""
    reading_wpm = DEFAULT_READING_WPM
    source_note = ""
    preview_episode = 0

    def __init__(
        self,
        width: int,
        height: int,
        ascii_only: bool = False,
        rng=None,
        ui_visible: bool = True,
        episodes: Optional[Sequence[StoryEpisode]] = None,
        reading_wpm: Optional[float] = None,
    ) -> None:
        self._episodes: Tuple[StoryEpisode, ...] = tuple(episodes) if episodes is not None else tuple(self.episodes)
        if reading_wpm is None:
            raw_wpm = os.environ.get("CATFLIX_STORY_WPM", "").strip()
            try:
                reading_wpm = float(raw_wpm) if raw_wpm else self.reading_wpm
            except ValueError:
                reading_wpm = self.reading_wpm
        self._reading_wpm = float(reading_wpm)
        self.engine = DialogueEngine(self._episodes, reading_wpm=self._reading_wpm)
        self._last_beat_index = self.engine.index
        self._last_scene_key = self._scene_key()
        self._last_episode_index = (self.engine.current_beat.episode_index if self.engine.current_beat else 0)
        self._transition_elapsed = 1.0
        self._scene_started_at = 0.0
        self._episode_started_at = 0.0
        super().__init__(width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible)

    def _init_scene(self) -> None:
        self.hud_rows = (0, max(0, self.h - 1))

    def _resize_scene(self) -> None:
        self.hud_rows = (0, max(0, self.h - 1))

    def _scene_key(self) -> Tuple[int, int]:
        beat = self.engine.current_beat
        return (beat.episode_index, beat.scene_index) if beat is not None else (0, 0)

    def _sync_beat(self, force_transition: bool = False) -> None:
        beat = self.engine.current_beat
        if beat is None:
            return
        key = (beat.episode_index, beat.scene_index)
        changed = self.engine.index != self._last_beat_index
        if (key != self._last_scene_key or beat.episode_index != self._last_episode_index) or force_transition and changed:
            self._last_scene_key = key
            self._last_episode_index = beat.episode_index
            self._transition_elapsed = 0.0
            self._scene_started_at = self.time
            if changed and beat.line_index == 0 and beat.page_index == 0:
                self._episode_started_at = self.time
        self._last_beat_index = self.engine.index

    def _update_scene(self, dt: float) -> None:
        changed = self.engine.update(dt)
        if changed:
            self._sync_beat(force_transition=True)
        if self._transition_elapsed < TRANSITION_SECONDS:
            self._transition_elapsed = min(TRANSITION_SECONDS, self._transition_elapsed + dt)

    def set_reading_wpm(self, wpm: float) -> float:
        self._reading_wpm = self.engine.set_reading_wpm(wpm)
        self.reading_wpm = self._reading_wpm
        return self._reading_wpm

    def handle_story_key(self, key: int) -> bool:
        """Reading controls: Space pause, N/Enter next, B replay, R scene, [ ] speed."""
        if key == ord(" "):
            self.engine.toggle_pause()
            return True
        if key in (ord("n"), ord("N"), 10, 13):
            self.engine.next_beat()
            self.engine.set_paused(False)
            self._sync_beat(force_transition=False)
            return True
        if key in (ord("b"), ord("B")):
            self.engine.previous_beat()
            self.engine.set_paused(False)
            self._sync_beat(force_transition=False)
            return True
        if key in (ord("r"), ord("R")):
            self.engine.restart_scene()
            self.engine.set_paused(False)
            self._sync_beat(force_transition=False)
            return True
        if key == ord("["):
            self.set_reading_wpm(self._reading_wpm - 15.0)
            return True
        if key == ord("]"):
            self.set_reading_wpm(self._reading_wpm + 15.0)
            return True
        return False

    def handle_key(self, key: int) -> bool:
        return self.handle_story_key(key)

    def _draw_header(self, frame: Frame, episode: StoryEpisode, scene: StoryScene, scene_index: int, w: int) -> None:
        left = f"{self.channel_title.upper()} | {episode.title.upper()}"
        right = f"SCENE {scene_index + 1}/{len(episode.scenes)}"
        if self.source_badge:
            right = f"{self.source_badge} | {right}"
        frame.text(1, 1, left, NAVY_GOLD, max_width=max(0, w - len(right) - 3))
        rx = max(1, w - len(right) - 1)
        if rx > w // 2:
            frame.text(rx, 1, right, NAVY_CYAN, max_width=len(right))

    def _draw_footer(self, frame: Frame, beat: Beat, episode: StoryEpisode, scene: StoryScene, w: int, h: int) -> None:
        line = beat.line
        progress_y = h - 4
        hint_y = h - 3
        source_y = h - 2
        total_lines = len(scene.lines)
        page = f" PAGE {beat.page_index + 1}/{beat.page_count}" if beat.page_count > 1 else ""
        status = "PAUSED" if self.engine.paused else "PLAYING"
        if w >= 58:
            meta = f"LINE {beat.line_index + 1}/{total_lines}{page} | {int(round(self.engine.reading_wpm))} WPM | {status}"
            if w >= 80 and beat.line_index >= 0:
                bar_w = min(18, max(6, w // 5))
                filled = int(max(0.0, min(1.0, self.engine.elapsed / max(0.001, self.engine.beat_seconds))) * bar_w)
                bar = "[" + "#" * filled + "-" * (bar_w - filled) + "]"
                meta += " " + bar
            frame.text(1, progress_y, meta, NAVY_DIM, max_width=w - 2)
        else:
            frame.text(1, progress_y, status, NAVY_DIM, max_width=w - 2)
        hint = "SPACE PAUSE  N NEXT  B REPLAY  R SCENE  [ ] SPEED  LEFT/RIGHT GUIDE"
        if w >= len(hint) + 2:
            frame.text(1, hint_y, hint, NAVY_DIM, max_width=w - 2)
        elif w >= 34:
            frame.text(1, hint_y, "SPACE N B R [ ]  GUIDE", NAVY_DIM, max_width=w - 2)
        else:
            frame.text(1, hint_y, "SPACE N B"[: max(0, w - 2)], NAVY_DIM, max_width=max(0, w - 2))
        # The source strip clearly labels quotes versus original narration.
        label = bubble_source(line)
        if line.kind == "dialogue":
            label = f"ORIGINAL DIALOGUE - {self.channel_title.upper()}"
        right = episode.source_note or self.source_note
        if w >= 60 and right:
            left_w = max(10, w - len(right) - 4)
            frame.text(1, source_y, label, NAVY_CYAN, max_width=left_w)
            frame.text(max(1, w - len(right) - 1), source_y, right, NAVY_GOLD, max_width=len(right))
        else:
            frame.text(1, source_y, label, NAVY_CYAN, max_width=w - 2)

    def _draw_scene(self, frame: Frame) -> None:
        w, h = frame.w, frame.h
        frame.fill(0, 0, w, h, " ", NAVY)
        beat = self.engine.current_beat
        episode = self.engine.current_episode
        scene = self.engine.current_scene
        if beat is None or episode is None or scene is None:
            frame.text(1, 1, self.channel_title.upper(), NAVY_GOLD, max_width=max(0, w - 2))
            return
        line = beat.line
        visible = self.engine.revealed_chars if self.engine.elapsed > 0 else 0
        if w < 48 or h < 14:
            self._draw_compact(frame, beat, episode, scene)
            return
        self._draw_header(frame, episode, scene, beat.scene_index, w)
        stage_top = 2
        stage_bottom = max(stage_top + 4, h - 5)
        stage_rect = (1, stage_top, max(4, w - 2), max(4, stage_bottom - stage_top + 1))
        transition_p = 1.0
        if self._transition_elapsed < TRANSITION_SECONDS:
            transition_p = self._transition_elapsed / TRANSITION_SECONDS
        # Episode/chapter title card over the top of the stage for a short beat.
        placement = draw_stage_scene(
            frame,
            scene=scene,
            line=line,
            beat_text=beat.text,
            rect=stage_rect,
            t=self.time,
            visible_chars=visible,
            page_index=beat.page_index,
            page_count=beat.page_count,
            transition=transition_p,
            ascii_only=self.ascii_only,
        )
        if placement is None and beat.line_index == 0 and beat.page_index == 0 and (self.time - self._episode_started_at) < TITLE_CARD_SECONDS:
            title = episode.title.upper()
            sub = episode.era or episode.category.upper()
            card_w = min(stage_rect[2] - 4, max(len(title) + 8, 34))
            if card_w >= 20:
                cx = 1 + max(2, (stage_rect[2] - card_w) // 2)
                top_y = stage_rect[1] + 1
                low_y = max(top_y, stage_rect[1] + stage_rect[3] - 4)
                cy = top_y
                frame.fill(cx, cy, card_w, 3, " ", NAVY)
                frame.text(cx, cy, "+" + "=" * (card_w - 2) + "+", NAVY_GOLD, max_width=card_w)
                frame.text(cx, cy + 1, "|" + title.center(card_w - 2)[: card_w - 2] + "|", NAVY_CYAN, max_width=card_w)
                frame.text(cx, cy + 2, "+" + sub.center(card_w - 2)[: card_w - 2] + "+", NAVY_GOLD, max_width=card_w)
        self._draw_footer(frame, beat, episode, scene, w, h)

    def _draw_compact(self, frame: Frame, beat: Beat, episode: StoryEpisode, scene: StoryScene) -> None:
        w, h = frame.w, frame.h
        frame.text(0, 0, self.channel_title.upper(), NAVY_GOLD, max_width=w)
        if h <= 2:
            return
        scene_line = f"{scene.title} | {beat.line.speaker.upper()}" if beat.line.kind == "narration" else scene.title
        frame.text(0, 1, scene_line.upper(), NAVY_CYAN, max_width=w)
        if h >= 6:
            stage_h = max(1, h - 4)
            rect = (0, 2, w, stage_h)
            draw_backdrop(frame, scene.backdrop, rect, self.time, self.ascii_only)
            if w >= 12 and stage_h >= 3:
                actors = scene.actors[: max(1, min(3, w // 8))]
                _actor_draw_all(frame, actors, rect, self.time, speaker_id=beat.line.speaker, gesture=beat.line.gesture, label=False)
        visible = self.engine.revealed_chars if self.engine.elapsed > 0 else 0
        text = beat.text[: max(0, visible)] if visible < len(beat.text) else beat.text
        body = wrap_text(beat.line.speaker.upper() + ": " + text, max(1, w)) if w >= 12 else [text[:w]]
        start_y = max(2, h - 3)
        for i, line in enumerate(body[: max(1, h - start_y - 1)]):
            frame.text(0, start_y + i, line, NAVY, max_width=w)
        if h >= 3:
            status = "PAUSED" if self.engine.paused else "SPACE N B"
            frame.text(0, h - 1, status, NAVY_DIM, max_width=w)


def draw_story_preview(
    frame: Frame,
    key: str,
    x: int,
    y: int,
    width: int,
    height: int,
    t: float,
    *,
    ascii_only: bool = False,
    episodes: Optional[Sequence[StoryEpisode]] = None,
    title: str = "",
) -> None:
    """Draw a clipped animated preview for the menu/guide viewport."""
    x = max(0, int(x)); y = max(0, int(y))
    width = max(0, min(int(width), frame.w - x))
    height = max(0, min(int(height), frame.h - y))
    if width <= 0 or height <= 0:
        return
    frame.fill(x, y, width, height, " ", NAVY)
    if width < 8:
        frame.put(x, y, "*" if int(t * 2) % 2 == 0 else "o", NAVY_GOLD)
        return
    name = title or ("BIBLE STORIES TV" if key == "bible" else "THE CLASSICS")
    if height == 1:
        scroll = int(t * 5) % max(1, len(name) + 3)
        line = (name + "   " + name)[scroll: scroll + width]
        frame.text(x, y, line, NAVY_GOLD, max_width=width)
        return
    chapter = "KJV" if key == "bible" else "PLATO"
    blink = "*" if int(t * 2) % 2 == 0 else "o"
    frame.text(x, y, _clip_ascii(name, max(1, width - 3)), NAVY_GOLD, max_width=max(1, width - 3))
    frame.put(x + width - 1, y, blink, NAVY_CYAN)
    if height < 3:
        frame.text(x, y + 1, _clip_ascii(chapter + " | ANIMATED STORY", width), NAVY_DIM, max_width=width)
        return
    stage = (x, y + 1, width, height - 1)
    backdrop_key = "cave" if key == "classics" else "stable"
    draw_backdrop(frame, backdrop_key, stage, t, ascii_only)
    if height >= 6 and width >= 20 and episodes:
        ep = episodes[0]
        scene = ep.scenes[0]
        actors = scene.actors[:2]
        anchors = _actor_draw_all(frame, actors, stage, t, label=False)
        # Mini typewriter dialogue excerpt from the first preview line.
        if scene.lines:
            line = scene.lines[0]
            text = line.text
            page = split_pages(text, 56)[0]
            reveal = max(1, int(len(page) * ((t * 0.6) % 1.0)))
            visible = page[:reveal]
            wrap = wrap_text(visible, max(8, width - 4))[:2]
            box_w = min(width - 2, 34)
            box_h = min(height - 3, 2 + len(wrap))
            by = y + height - box_h
            bx = x + 1
            frame.fill(bx, by, box_w, box_h, " ", NAVY)
            frame.text(bx, by, "+" + "-" * (box_w - 2) + "+", NAVY_GOLD if key == "classics" else NAVY_CYAN, max_width=box_w)
            for i, ln in enumerate(wrap[: max(0, box_h - 2)]):
                frame.text(bx + 2, by + 1 + i, ln, NAVY, max_width=box_w - 4)
    else:
        # Tiny preview: animated stable/columns mark and scroll label.
        frame.text(x, max(y + 1, y + height - 2), _clip_ascii(scene_label(key), width), NAVY_CYAN, max_width=width)
        for i in range(min(3, width // 6)):
            frame.put(x + i * 6 + int(t * 2) % 5, y + max(1, height - 3), "*", NAVY_GOLD)


def scene_label(key: str) -> str:
    if key == "bible":
        return "THE BIRTH OF JESUS | ANIMATED STORY"
    return "ALLEGORY OF THE CAVE | ANIMATED"

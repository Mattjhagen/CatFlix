"""CH 18: MattFlix News Network — an animated terminal-native news broadcast.

Real headlines come only from the asynchronous RSS/Atom service in ``news.py``.
Walter Catkite and Katie Purric are fictional cat anchors; dialogue is built
from deterministic templates around the verified headline and description.
No additional facts are invented, and offline/stale states are labelled
honestly.  Speech bubbles are clipped to a dedicated band above the anchors
and never overlap the anchors, lower third, ticker or HUD rows.
"""

from __future__ import annotations

import random
import textwrap
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

from engine import (
    BaseChannel,
    Frame,
    NAVY,
    NAVY_CYAN,
    NAVY_DIM,
    NAVY_GOLD,
    NAVY_RED,
    RED,
    SELECT_BAR,
    SKY,
    WHITE,
    YELLOW,
    display_width,
)
from news import NewsService, default_service, format_published, sanitize_text
from sprites import draw_mouse

NAME = "MattFlix News Network"
NUMBER = 18
TAGLINE = "Real headlines from verified public feeds, read by fictional cat anchors Walter Catkite and Katie Purric."

ANCHORS: Tuple[str, str] = ("Walter Catkite", "Katie Purric")
TURN_SECONDS = 6.5
JOKE_EVERY = 7

# A small stylised world map backdrop (ASCII-safe).
WORLD_MAP: Tuple[str, ...] = (
    " ..::..      ...::.     ..::....    ",
    " .:::::..   ..::::::.  .::::::::.  ",
    "  .::::..    .:::::.    ..::::..   ",
    "    ..         ...        ..::.    ",
    "   ....      ..::..        ...     ",
)

# Five-row anchor sprite (width 8).  Row 1 is the eyes; row 2 is the mouth.
ANCHOR_ART: Tuple[Tuple[str, ...], ...] = (
    (
        " /\\_/\\  ",
        "( o.o ) ",
        " > ^ <  ",
        "/|   |\\ ",
        " |___|  ",
    ),
    (
        " /\\_/\\  ",
        "( o.o ) ",
        " > - <  ",
        "/|   |\\ ",
        " |___|  ",
    ),
)


def wrap_bubble_text(text: Any, width: int) -> List[str]:
    """Wrap untrusted dialogue to ``width`` cells without control characters."""
    clean = sanitize_text(text, 600)
    if not clean:
        return []
    width = max(1, int(width))
    lines = textwrap.wrap(
        clean,
        width=width,
        break_long_words=True,
        break_on_hyphens=False,
    )
    # Final safety: never return a line wider than the requested width.
    safe: List[str] = []
    for line in lines:
        while display_width(line) > width:
            line = line[:-1]
        if line:
            safe.append(line)
    return safe


def dialogue_turns(
    snapshot: Optional[Dict[str, Any]],
    max_stories: int = 6,
    include_jokes: bool = True,
) -> List[Tuple[str, str, bool]]:
    """Return (speaker, text, is_real_news) turns from the current snapshot.

    Templates only restate the verified title/description/source/time.  Joke
    turns are explicitly labelled as jokes inside the sentence.
    """
    snap = snapshot or {}
    items: List[Dict[str, Any]] = [i for i in (snap.get("items") or []) if isinstance(i, dict)]
    status = str(snap.get("status", "loading"))
    status_text = str(snap.get("status_text", "LOADING NEWS"))
    if not items:
        if status == "offline":
            return [
                (ANCHORS[0], "We are offline right now, and no verified headlines are available.", False),
                (ANCHORS[1], "We will not invent the news. Please check back when our feed returns.", False),
            ]
        return [
            (ANCHORS[0], "We are waiting for the verified news feed to update.", False),
            (ANCHORS[1], "No headlines are available yet. We will read them when they arrive.", False),
        ]

    stale = bool(snap.get("stale"))
    turns: List[Tuple[str, str, bool]] = []
    for index, item in enumerate(items[:max_stories]):
        title = sanitize_text(item.get("title", ""), 180)
        summary = sanitize_text(item.get("summary", ""), 320)
        source = sanitize_text(item.get("source", "a public feed"), 60) or "a public feed"
        category = sanitize_text(item.get("category", ""), 24)
        published = format_published(item.get("published", ""))
        if not title:
            continue
        label = " stale cached" if stale else ""
        lead = f"From {source}: {title}"
        turns.append((ANCHORS[0], lead, True))
        if summary:
            detail = summary
        else:
            detail = f"That report is from {source}. The feed provided no further description."
        if category or published:
            bits = []
            if category:
                bits.append(category.upper())
            if published:
                bits.append(published)
            detail = detail + " (" + " - ".join(bits) + ")"
        turns.append((ANCHORS[1], detail, True))
        story_total = len(items[:max_stories])
        if include_jokes and index and (index % 2 == 0 or index == story_total - 1):
            turns.append(
                (
                    ANCHORS[1] if index % 2 else ANCHORS[0],
                    "Meanwhile, our studio mouse has stolen the cue cards again. That is a joke, not the news.",
                    False,
                )
            )
    if not turns:
        turns.append((ANCHORS[0], status_text + ". No headlines are available.", False))
    return turns


class NewsChannel(BaseChannel):
    id = "news"
    number = 18
    name = NAME
    tagline = TAGLINE

    def __init__(
        self,
        width: int,
        height: int,
        ascii_only: bool = False,
        rng: Optional[random.Random] = None,
        ui_visible: bool = True,
        service: Optional[NewsService] = None,
    ) -> None:
        # Must be set before BaseChannel.__init__ calls _init_scene().
        self.service: NewsService = service if service is not None else default_service()
        self.scene_time = 0.0
        self.snapshot_data: Dict[str, Any] = self.service.snapshot()
        self.turns: List[Tuple[str, str, bool]] = dialogue_turns(self.snapshot_data)
        self.turn_index = 0
        self.turn_elapsed = 0.0
        self._snapshot_timer = 0.0
        self._snapshot_sig: Any = None
        self._bubble_cache_key: Any = None
        self._bubble_cache_lines: List[str] = []
        self._lower_first = ""
        self._lower_second = ""
        self._ticker_text = ""
        # Layout/geometry exposed for validation tests.
        self.hud_rows: Tuple[int, ...] = ()
        self.ticker_y = 0
        self.lower_rect: Tuple[int, int, int, int] = (0, 0, 0, 0)
        self.bubble_rect: Optional[Tuple[int, int, int, int]] = None
        self.anchor_rects: List[Tuple[int, int, int, int]] = []
        self.desk_rect: Tuple[int, int, int, int] = (0, 0, 0, 0)
        self.compact = False
        super().__init__(width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible)

    # -- scene hooks ---------------------------------------------------------

    def _init_scene(self) -> None:
        self.scene_time = 0.0
        self.turn_elapsed = 0.0

    def _resize_scene(self) -> None:
        # Layout is recalculated every draw; clear stale geometry.
        self.bubble_rect = None
        self.anchor_rects = []
        self._compute_layout()

    def _prepare_texts(self, snapshot: Dict[str, Any]) -> None:
        items: List[Dict[str, Any]] = snapshot.get("items") or []
        stale = bool(snapshot.get("stale"))
        status = snapshot.get("status", "loading")
        status_text = str(snapshot.get("status_text", "LOADING NEWS"))
        if items:
            item = items[0]
            headline = sanitize_text(item.get("title", ""), 180)
            source = sanitize_text(item.get("source", ""), 60) or "PUBLIC FEED"
            category = sanitize_text(item.get("category", ""), 24).upper()
            published = format_published(item.get("published", ""))
            tag = "STALE CACHED NEWS" if stale else "REAL NEWS"
            self._lower_first = f" {tag}: {headline}"
            meta_bits = [tag, source.upper()]
            if category:
                meta_bits.append(category)
            if published:
                meta_bits.append(published)
            meta_bits.append("FICTIONAL CAT ANCHORS")
            self._lower_second = " " + " · ".join(meta_bits)
            headlines = [sanitize_text(i.get("title", ""), 180) for i in items if i.get("title")]
            line = " +++ ".join(headlines) if headlines else status_text
            self._ticker_text = sanitize_text(line, 4000)
        else:
            if status == "offline":
                self._lower_first = " NEWS OFFLINE - NO VERIFIED HEADLINES AVAILABLE"
                self._lower_second = " REAL NEWS FEED UNAVAILABLE · MATTFLIX ANCHORS ARE FICTIONAL"
            elif status == "stale":
                self._lower_first = " STALE CACHED NEWS - NO NEW HEADLINES"
                self._lower_second = " CACHED FEED UNAVAILABLE · FICTIONAL CAT ANCHORS"
            else:
                self._lower_first = " " + status_text
                self._lower_second = " REAL NEWS FEED · FICTIONAL CAT ANCHORS"
            self._ticker_text = sanitize_text(status_text, 4000)

    def _refresh_snapshot(self, force: bool = False) -> None:
        snapshot = self.service.snapshot()
        items = snapshot.get("items") or []
        first_title = items[0].get("title", "") if items else ""
        sig = (snapshot.get("fetched_at"), snapshot.get("status"), snapshot.get("stale"), len(items), first_title)
        if force or sig != self._snapshot_sig:
            self.snapshot_data = snapshot
            self._snapshot_sig = sig
            self._prepare_texts(snapshot)
            self.turns = dialogue_turns(snapshot)
            total = TURN_SECONDS * len(self.turns)
            if total > 0:
                self.scene_time = self.scene_time % total

    def _update_scene(self, dt: float) -> None:
        self.scene_time += dt
        self.turn_elapsed += dt
        self._snapshot_timer += dt
        # The app activates the shared service only while CH18 is playing or
        # previewed; reading the snapshot never blocks this update.  Refresh a
        # few times per second instead of copying item dicts every frame.
        if self._snapshot_timer >= 0.5 or self._snapshot_sig is None:
            self._snapshot_timer = 0.0
            self._refresh_snapshot()
        total = TURN_SECONDS * len(self.turns)
        if total > 0:
            self.scene_time = self.scene_time % total
            self.turn_index = int(self.scene_time / TURN_SECONDS) % len(self.turns)
            self.turn_elapsed = self.scene_time % TURN_SECONDS

    def _compute_layout(self) -> Dict[str, int]:
        w, h = self.w, self.h
        if self.ui_visible and h >= 2:
            top = 1
            hud_rows: Tuple[int, ...] = (0, h - 1)
            ticker_y = h - 2
            lower_y0 = max(top, ticker_y - 2)
            lower_y1 = max(top, ticker_y - 1)
            studio_bottom = max(top, lower_y0 - 1)
        else:
            top = 0
            hud_rows = ()
            ticker_y = h - 1
            lower_y0 = max(top, ticker_y - 2)
            lower_y1 = max(top, ticker_y - 1)
            studio_bottom = max(top, lower_y0 - 1)
        self.hud_rows = hud_rows
        self.ticker_y = ticker_y
        self.lower_rect = (0, lower_y0, w, max(1, lower_y1 - lower_y0 + 1))
        studio_h = max(1, studio_bottom - top + 1)
        compact = w < 32 or h < 10 or studio_h < 12
        self.compact = compact
        if compact:
            header_y = top
            desk_h = 1 if studio_bottom > top else 0
            desk_y = studio_bottom - desk_h + 1
            anchor_h = 3 if studio_bottom - (top + 2) >= 3 else max(1, studio_bottom - (top + 1))
            anchor_bottom = max(top + 1, desk_y - 1)
            anchor_top = max(top + 1, anchor_bottom - anchor_h + 1)
            bubble_y = top + 1
            bubble_bottom = max(bubble_y, anchor_top - 1)
            anchor_w = 7 if w >= 34 else 5
            gap = max(1, w // 5)
            left_x = max(1, (w // 2) - anchor_w - gap // 2 - 1)
            right_x = min(w - anchor_w - 1, (w // 2) + gap // 2)
            if right_x < left_x + anchor_w + 1:
                right_x = min(w - anchor_w, left_x + anchor_w + 1)
            if right_x >= w:
                right_x = max(0, w - anchor_w)
        else:
            header_y = top
            desk_h = 2 if studio_h >= 16 else 1
            desk_y = studio_bottom - desk_h + 1
            anchor_h = min(5, max(3, desk_y - (top + 1)))
            anchor_bottom = desk_y - 1
            anchor_top = anchor_bottom - anchor_h + 1
            anchor_w = 8
            left_x = max(1, (w // 4) - anchor_w // 2)
            right_x = min(w - anchor_w - 1, ((3 * w) // 4) - anchor_w // 2)
            if right_x < left_x + anchor_w + 2:
                right_x = min(w - anchor_w, left_x + anchor_w + 2)
            bubble_y = top + 1
            bubble_bottom = max(bubble_y, anchor_top - 1)
        self.anchor_rects = [
            (left_x, anchor_top, anchor_w, max(0, anchor_bottom - anchor_top + 1)),
            (right_x, anchor_top, anchor_w, max(0, anchor_bottom - anchor_top + 1)),
        ]
        self.desk_rect = (0, desk_y, w, max(0, desk_h))
        return {
            "top": top,
            "header_y": header_y,
            "studio_bottom": studio_bottom,
            "bubble_y": bubble_y,
            "bubble_bottom": bubble_bottom,
            "anchor_top": anchor_top,
            "anchor_bottom": anchor_bottom,
            "desk_y": desk_y,
            "desk_h": max(0, desk_h),
        }

    # -- drawing helpers -----------------------------------------------------

    def _draw_background(self, frame: Frame, layout: Dict[str, int]) -> None:
        w, top, bottom = self.w, layout["top"], layout["studio_bottom"]
        if bottom >= top:
            frame.fill(0, top, w, bottom - top + 1, " ", NAVY)
        # Stylised world map in the studio backdrop, just above the anchors.
        map_x = max(0, (w - max(len(row) for row in WORLD_MAP)) // 2)
        map_y = max(top + 1, layout["anchor_top"] - len(WORLD_MAP) - 1)
        for i, row in enumerate(WORLD_MAP):
            y = map_y + i
            if y > layout["anchor_top"] - 1:
                break
            frame.text(map_x, y, row, NAVY_CYAN if i % 2 == 0 else NAVY_DIM, max_width=w - map_x)

    def _draw_header(self, frame: Frame, layout: Dict[str, int], now: float) -> None:
        w, y = self.w, layout["header_y"]
        blink = int(self.scene_time * 2.0) % 2 == 0
        if w >= 32:
            frame.text(1, y, "● " if not frame.ascii_only else "O ", NAVY_RED if blink else NAVY_DIM, max_width=3)
            frame.text(3, y, "ON AIR", NAVY_RED, max_width=7)
            title = "MATTFLIX NEWS NETWORK"
            if w >= len(title) + 26:
                frame.text(max(12, (w - len(title)) // 2), y, title, NAVY_GOLD, max_width=len(title))
            stamp = time.strftime("%H:%M", time.localtime(now))
            if w >= 22:
                frame.text(w - len(stamp) - 1, y, stamp, NAVY_CYAN, max_width=len(stamp))
        else:
            frame.text(0, y, "ON AIR", NAVY_RED, max_width=w)

    def _draw_anchor(
        self,
        frame: Frame,
        x: int,
        y: int,
        width: int,
        height: int,
        *,
        talking: bool,
        blink: bool,
        style: int,
        facing: int = 1,
        flip_paper: bool = False,
    ) -> None:
        if width <= 0 or height <= 0:
            return
        # Draw an 8-wide, 5-row cat in a suit, clipped to its own rect.
        rows: List[str] = []
        if height >= 5 and width >= 8:
            rows = [
                " /\\_/\\  ",
                "( " + ("- -" if blink else "o o") + " ) ",
                " > " + ("o" if talking else "^") + " <  ",
                "/|   |\\ ",
                " |___|  ",
            ]
        elif height >= 4 and width >= 7:
            rows = [
                " /\\_/\\ ",
                "(o o)  " if not blink else "(- -)  ",
                " >" + ("o" if talking else "^") + "<   ",
                "/|___|\\ ",
            ]
        else:
            rows = [
                " /\\_/\\ ",
                "(o" + ("o" if talking else "-") + "o)  ",
                " >^<   ",
            ]
        if facing < 0:
            rows = [
                "".join({"(": ")", ")": "(", "<": ">", ">": "<", "/": "\\", "\\": "/"}.get(ch, ch)
                        for ch in reversed(row))
                for row in rows
            ]
        for i, row in enumerate(rows[:height]):
            frame.text(x, y + i, row, style, max_width=width)
        # Occasional paper shuffle near the anchor's hands.
        if height >= 4 and flip_paper:
            px = x + max(0, width - 4)
            py = y + height - 2
            frame.text(px, py, "/\\" if int(self.scene_time * 4) % 2 else "\\/", WHITE, max_width=min(2, width))

    def _draw_desk(self, frame: Frame, layout: Dict[str, int]) -> None:
        w, desk_y, desk_h = self.w, layout["desk_y"], layout["desk_h"]
        if desk_h <= 0:
            return
        frame.fill(0, desk_y, w, desk_h, " ", NAVY)
        frame.hline(desk_y, 0, w - 1, "─", NAVY_GOLD)
        if desk_h >= 2:
            frame.fill(0, desk_y + 1, w, desk_h - 1, " ", NAVY)
            label = "MATTFLIX NEWS NETWORK"
            placed_names: List[Tuple[int, int]] = []
            if len(self.anchor_rects) >= 2:
                names = ("WALTER CATKITE", "KATIE PURRIC")
                for i, (ax, _ay, aw, _ah) in enumerate(self.anchor_rects[:2]):
                    name = names[i]
                    nx = max(0, min(w - len(name), ax + (aw - len(name)) // 2))
                    frame.text(nx, desk_y + 1, name, NAVY_CYAN, max_width=min(len(name), w - nx))
                    placed_names.append((nx, nx + len(name)))
            if w >= len(label) + 2:
                lx = max(1, (w - len(label)) // 2)
                blocked = any(not (lx + len(label) <= a or b <= lx) for a, b in placed_names)
                if not blocked:
                    frame.text(lx, desk_y + 1, label, NAVY_GOLD, max_width=len(label))
            elif not placed_names and w >= len(label) + 2:
                frame.text(max(1, (w - len(label)) // 2), desk_y + 1, label, NAVY_GOLD, max_width=len(label))
        # Harmless running studio mouse on the desk every so often.
        cycle = 14.0
        phase = self.scene_time % cycle
        if 8.5 <= phase <= 12.5 and w >= 22:
            span = w - 12
            mx = 2 + int((phase - 8.5) / 4.0 * max(1, span))
            draw_mouse(frame, mx, max(0, desk_y - 1), 1, WHITE, self.scene_time * 10.0, twitch=True)

    def _draw_bubble(self, frame: Frame, layout: Dict[str, int], speaker: str, text: str, real: bool) -> None:
        w = self.w
        if not self.turns:
            return
        band_y = layout["bubble_y"]
        band_bottom = layout["bubble_bottom"]
        band_h = max(0, band_bottom - band_y + 1)
        if band_h <= 0:
            self.bubble_rect = None
            return
        cache_key = (idx_key := (self.turn_index, text, speaker, w))
        if cache_key != self._bubble_cache_key:
            self._bubble_cache_key = cache_key
            self._bubble_cache_lines = wrap_bubble_text(text, max(8, w - 8))
        wrapped = self._bubble_cache_lines
        if not wrapped:
            wrapped = ["No dialogue available."]
        if self.compact:
            # One- or two-row clipped captions: speaker + as much text as fits.
            lines = [f"{speaker.upper()}: " + " ".join(wrapped)]
            if band_h >= 2 and len(wrapped) > 1:
                lines = [f"{speaker.upper()}: {wrapped[0]}", " ".join(wrapped[1:])]
            lines = lines[:band_h]
            for i, line in enumerate(lines):
                style = NAVY_GOLD if i == 0 else NAVY
                clean = line
                while display_width(clean) > w:
                    clean = clean[:-1]
                frame.fill(0, band_y + i, w, 1, " ", NAVY)
                frame.text(0, band_y + i, clean, style, max_width=w)
            self.bubble_rect = (0, band_y, w, min(band_h, len(lines)))
            return
        # Normal layout: bounded bubble above the anchors.
        max_text_w = max(12, min(62, int(w * 0.62)))
        wrapped = wrap_bubble_text(text, max_text_w - 4)
        max_inner_lines = max(1, min(3, band_h - 3))
        shown_lines = wrapped[:max_inner_lines]
        if len(wrapped) > len(shown_lines) and shown_lines:
            last = shown_lines[-1]
            shown_lines[-1] = (last[:-1] if display_width(last) > 1 else last) + "…"
        inner_w = max(
            display_width(speaker) + 2,
            max((display_width(line) for line in shown_lines), default=0),
        )
        bw = min(w - 2, max(20, inner_w + 4))
        bh = min(band_h, max(3, len(shown_lines) + 3))
        bx = 2 if speaker == ANCHORS[0] else max(1, w - bw - 2)
        bx = max(0, min(w - bw, bx))
        by = band_y
        if by + bh - 1 > band_bottom:
            bh = max(1, band_bottom - by + 1)
        if bh < 3:
            # Not enough room for a box; fall back to one clipped line.
            line = (speaker.upper() + ": " + " ".join(wrapped))[:w]
            frame.fill(0, by, w, 1, " ", NAVY)
            frame.text(0, by, line, NAVY_GOLD, max_width=w)
            self.bubble_rect = (0, by, w, 1)
            return
        frame.fill(bx, by, bw, bh, " ", NAVY)
        frame.box(bx, by, bw, bh, NAVY_GOLD if real else NAVY_CYAN, double=False)
        frame.text(bx + 2, by + 1, speaker.upper(), NAVY_GOLD, max_width=bw - 4)
        for i, line in enumerate(shown_lines):
            if by + 2 + i >= by + bh - 1:
                break
            frame.text(bx + 2, by + 2 + i, line, NAVY, max_width=bw - 4)
        self.bubble_rect = (bx, by, bw, bh)

    def _draw_lower_third(self, frame: Frame, snapshot: Dict[str, Any]) -> None:
        w = self.w
        x, y, lw, lh = self.lower_rect
        first = self._lower_first
        second = self._lower_second
        # Row 1: high-contrast yellow banner (lower-third graphic).
        frame.fill(x, y, lw, 1, " ", SELECT_BAR)
        clean = first
        while display_width(clean) > lw:
            clean = clean[:-1]
        frame.text(x, y, clean, SELECT_BAR, max_width=lw)
        if lh >= 2:
            frame.fill(x, y + 1, lw, 1, " ", NAVY)
            clean2 = second
            while display_width(clean2) > lw:
                clean2 = clean2[:-1]
            frame.text(x, y + 1, clean2, NAVY_CYAN, max_width=lw)

    def _draw_ticker(self, frame: Frame, snapshot: Dict[str, Any]) -> None:
        w, y = self.w, self.ticker_y
        if y < 0 or y >= self.h:
            return
        line = " +++ " + self._ticker_text + " +++ MATTFLIX NEWS NETWORK "
        if not self._ticker_text:
            line = " MATTFLIX NEWS NETWORK "
        repeat = line * max(2, (w // max(1, len(line))) + 2)
        offset = int(self.scene_time * 8.0) % max(1, len(line))
        chunk = repeat[offset: offset + w]
        while display_width(chunk) < w:
            chunk += " "
        frame.fill(0, y, w, 1, " ", NAVY)
        frame.text(0, y, chunk, NAVY_GOLD, max_width=w)

    # -- scene ---------------------------------------------------------------

    def _draw_scene(self, frame: Frame) -> None:
        snapshot = self.snapshot_data
        if self._snapshot_sig is None:
            self._refresh_snapshot(force=True)
            snapshot = self.snapshot_data
        now = time.time()
        layout = self._compute_layout()
        if self.w < 8 or self.h < 4:
            frame.fill(0, 0, self.w, self.h, " ", NAVY)
            frame.text(0, 0, "NEWS", NAVY_GOLD, max_width=self.w)
            return
        self._draw_background(frame, layout)
        self._draw_header(frame, layout, now)

        if not self.turns:
            self.turns = dialogue_turns(snapshot)
        total = TURN_SECONDS * max(1, len(self.turns))
        idx = int((self.scene_time % total) / TURN_SECONDS) % len(self.turns)
        speaker, text, real = self.turns[idx]

        self._draw_bubble(frame, layout, speaker, text, real)
        blink = (self.scene_time % 4.2) > 3.95
        talking_w = speaker == ANCHORS[0]
        talking_k = speaker == ANCHORS[1]
        flip_w = (int(self.scene_time * 1.3) % 9 == 0) or (speaker == ANCHORS[0] and (self.scene_time % TURN_SECONDS) > 4.7)
        flip_k = (int(self.scene_time * 1.1) % 11 == 0) or (speaker == ANCHORS[1] and (self.scene_time % TURN_SECONDS) > 4.7)
        rects = self.anchor_rects
        if len(rects) >= 2:
            for i, (ax, ay, aw, ah) in enumerate(rects[:2]):
                # Never draw above the bubble band or below the desk.
                top_limit = layout["anchor_top"]
                bottom_limit = layout["desk_y"] - 1
                ay = max(top_limit, ay)
                ah = min(ah, max(0, bottom_limit - ay + 1))
                if ah <= 0 or aw <= 0:
                    continue
                self._draw_anchor(
                    frame, ax, ay, aw, ah,
                    talking=talking_w if i == 0 else talking_k,
                    blink=blink,
                    style=NAVY_GOLD if i == 0 else NAVY_CYAN,
                    flip_paper=flip_w if i == 0 else flip_k,
                )
        self._draw_desk(frame, layout)
        self._draw_lower_third(frame, snapshot)
        self._draw_ticker(frame, snapshot)


def create(
    width: int,
    height: int,
    ascii_only: bool = False,
    rng: Optional[random.Random] = None,
    ui_visible: bool = True,
    news_service: Optional[NewsService] = None,
) -> NewsChannel:
    return NewsChannel(
        width,
        height,
        ascii_only=ascii_only,
        rng=rng,
        ui_visible=ui_visible,
        service=news_service,
    )

"""Midnight Home launcher and startup settings for MattFlix.

The Home screen is an original entertainment launcher designed for the 80x30
physical console and adaptive larger terminals.  It shows only real status:
operational apps are marked READY, the limited startup setting is marked
STARTUP, and unfinished apps are clearly marked COMING SOON with a
"not available in this build" description.  Nothing in this module performs
network access, starts decoders, or reads private media.
"""

from __future__ import annotations

import textwrap
from typing import Any, Dict, List, Optional, Sequence, Tuple

from engine import (
    DEFAULT,
    DIM,
    GREEN,
    RED,
    SELECT_BAR,
    SKY,
    WHITE,
    YELLOW,
    CYAN,
    display_width,
)
from playback import PLAYBACK_LABELS, PLAYBACK_MODES

# Home app entries.  ``preview`` is either a channel key or "current".
HOME_APPS: Tuple[Dict[str, str], ...] = (
    {
        "key": "watch_tv",
        "title": "Watch TV",
        "subtitle": "Full channel guide",
        "status": "ready",
        "badge": "READY",
        "preview": "current",
        "description": "Browse every registered channel, including the original CatFlix Collection, in the full electronic program guide.",
    },
    {
        "key": "live_tv",
        "title": "Live TV",
        "subtitle": "Capitol, NASA, wildlife, Omaha",
        "status": "ready",
        "badge": "READY",
        "preview": "capitol_live",
        "description": "Open the guide filtered to online public live channels (CH 34-37).",
    },
    {
        "key": "movies",
        "title": "Movies",
        "subtitle": "MattFlix Cinema",
        "status": "ready",
        "badge": "READY",
        "preview": "cinema",
        "description": "Tune MattFlix Cinema (CH 38). Press O during playback for the on-demand browser.",
    },
    {
        "key": "tv_series",
        "title": "TV Series",
        "subtitle": "Series and episodes",
        "status": "planned",
        "badge": "SOON",
        "preview": "",
        "description": "Not available in this build. Series browsing is planned for a later milestone.",
    },
    {
        "key": "youtube",
        "title": "YouTube",
        "subtitle": "Optional official app",
        "status": "ready",
        "badge": "READY",
        "preview": "",
        "description": "Open the optional Midnight YouTube browser. Guest mode works without login; fullscreen playback uses official YouTube pages.",
    },
    {
        "key": "aviation",
        "title": "Aviation",
        "subtitle": "CH 47 airport camera",
        "status": "ready",
        "badge": "READY",
        "preview": "aviation_live",
        "description": "Tune Aviation Live (CH 47), the silent authorized airport camera converted to ASCII.",
    },
    {
        "key": "ambient",
        "title": "Ambient",
        "subtitle": "14 calm channels",
        "status": "ready",
        "badge": "READY",
        "preview": "fireplace",
        "description": "Open the Ambient category guide for fireplace, rain, library and night landscapes.",
    },
    {
        "key": "bible_classics",
        "title": "Bible & Classics",
        "subtitle": "CH 25-26 stories",
        "status": "ready",
        "badge": "READY",
        "preview": "bible",
        "description": "Open the story guide for Bible Stories TV (CH 25) and The Classics (CH 26).",
    },
    {
        "key": "my_day",
        "title": "My Day",
        "subtitle": "Briefing and dashboard",
        "status": "ready",
        "badge": "READY",
        "preview": "dailybrief",
        "description": "Tune Daily Briefing Broadcast (CH 97). CH 98 is the interactive task dashboard.",
    },
    {
        "key": "discover",
        "title": "Discover",
        "subtitle": "Recommendations and queue",
        "status": "ready",
        "badge": "READY",
        "preview": "current",
        "description": "Private local recommendations, Because you watched, new episodes, watchlist, recently added items, background activity and the guarded download manager.",
    },
    {
        "key": "settings",
        "title": "Settings",
        "subtitle": "Startup and playback",
        "status": "limited",
        "badge": "STARTUP",
        "preview": "",
        "description": "Choose the startup screen and preferred playback mode. The full Settings hub is planned for Milestone 9.",
    },
)

HOME_APPS_BY_KEY: Dict[str, Dict[str, str]] = {item["key"]: item for item in HOME_APPS}

STARTUP_OPTIONS: Tuple[Tuple[str, str, str], ...] = (
    ("home", "Home screen", "Open the Midnight launcher"),
    ("guide", "Program guide", "Open the full channel guide"),
    ("last", "Last channel", "Resume the last watched channel"),
)
STARTUP_LABELS: Dict[str, str] = {key: label for key, label, _ in STARTUP_OPTIONS}


def _wrap(text: str, width: int, max_lines: int = 2) -> List[str]:
    if width <= 1 or not text:
        return []
    lines = textwrap.wrap(str(text), width=width) or [str(text)]
    return lines[:max_lines]


def _clip(text: str, width: int) -> str:
    clean = str(text or "")
    if width <= 0:
        return ""
    while clean and display_width(clean) > width:
        clean = clean[:-1]
    return clean


def _badge_style(status: str) -> int:
    if status == "ready":
        return GREEN
    if status == "limited":
        return YELLOW
    return DIM


def _draw_unavailable_preview(
    frame: Any, app: Dict[str, str], x: int, y: int, w: int, h: int, t: float
) -> None:
    if w <= 0 or h <= 0:
        return
    ascii_only = bool(getattr(frame, "ascii_only", False))
    title = _clip(app.get("title", "").upper(), w)
    status = "NOT AVAILABLE YET"
    note = "PLANNED - NOT IN THIS BUILD"
    if h >= 3:
        frame.text(x + max(0, (w - display_width(title)) // 2), y + max(0, h // 2 - 1), title, WHITE, max_width=w)
        frame.text(x + max(0, (w - display_width(status)) // 2), y + h // 2, status, YELLOW, max_width=w)
        if h >= 4:
            frame.text(x + max(0, (w - display_width(note)) // 2), y + min(h - 1, h // 2 + 1), note, DIM, max_width=w)
        if h >= 5:
            blink = int(t * 2.0) % 2 == 0
            frame.put(x + 1, y + 1, "●" if blink and not ascii_only else ("O" if ascii_only else "o"), DIM)
    elif h == 1:
        frame.text(x, y, _clip(status, w), YELLOW, max_width=w)


def draw_home(frame: Any, selected: int, t: float, ctx: Optional[Dict[str, Any]] = None) -> None:
    """Draw the Midnight Home launcher into ``frame``."""
    ctx = ctx or {}
    frame.clear()
    frame.bg_style = None
    w, h = frame.w, frame.h
    ascii_only = bool(getattr(frame, "ascii_only", False))
    total = len(HOME_APPS)
    selected = max(0, min(total - 1, int(selected)))
    app = HOME_APPS[selected]

    if w < 24 or h < 6:
        # Tiny fallback: keep the app list usable.
        title = "MATTFLIX HOME" if w >= 13 else "HOME"
        frame.text(0, 0, _clip(title, w), YELLOW, max_width=w)
        visible = max(1, h - 1)
        start = max(0, min(total - visible, selected - visible // 2))
        for row in range(visible):
            idx = start + row
            if idx >= total:
                break
            item = HOME_APPS[idx]
            marker = ">" if idx == selected else " "
            text = f"{marker} {item['title']}"
            style = SELECT_BAR if idx == selected else WHITE
            if idx == selected:
                frame.fill(0, 1 + row, w, 1, " ", SELECT_BAR)
            frame.text(0, 1 + row, _clip(text, w), style, max_width=w)
        return

    clock = str(ctx.get("clock") or "")
    battery_text = str(ctx.get("battery_text") or "")
    network_text = str(ctx.get("network_text") or "")
    program_text = str(ctx.get("program_text") or "")
    channel_label = str(ctx.get("channel_label") or "")
    shelf_items = ctx.get("shelves") or {}
    preview_key = app.get("preview") or ctx.get("preview_key")
    preview_drawer = ctx.get("preview_drawer")
    if preview_key == "current":
        preview_key = ctx.get("current_key") or "mice"
    planned = app.get("status") == "planned"
    if planned:
        preview_key = ""

    # ---- header -----------------------------------------------------------
    brand = "▶ MATTFLIX" if not ascii_only else "> MATTFLIX"
    x = frame.text(1, 0, brand, YELLOW)
    x = frame.text(x + 2, 0, "HOME", CYAN)
    right_limit = w - 1
    if clock and clock_x_fits(clock, w, x + 2):
        clock_x = w - display_width(clock) - 1
        frame.text(clock_x, 0, clock, CYAN, max_width=display_width(clock))
        right_limit = clock_x - 2
    if battery_text and display_width(battery_text) + 2 <= right_limit - x - 2:
        bx = right_limit - display_width(battery_text)
        frame.text(bx, 0, battery_text, SKY, max_width=display_width(battery_text))
    date_text = "MATTFLIX MIDNIGHT EDITION · YOUR TELEVISION. YOUR WORLD."
    if network_text:
        date_text = date_text + " · " + network_text
    frame.text(1, 1, _clip(date_text, max(1, w - 2)), SKY, max_width=max(1, w - 2))
    divider = "═" if not ascii_only else "="
    frame.hline(2, 0, w - 1, divider, DIM)

    # ---- geometry ---------------------------------------------------------
    top = 3
    compact = w < 68
    menu_x = 2 if w >= 36 else 0
    menu_w = 24 if compact else (26 if w < 100 else 30)
    if menu_w > w - 4:
        menu_w = max(10, w - 4)
    right_x = menu_x + menu_w + 3 if w >= 68 else 0
    if w >= 68:
        right_w = max(10, w - right_x - 2)
        list_w = menu_w
    else:
        # Narrow fallback: app list only, details below.
        right_x = 0
        right_w = w
        list_w = w - 2
    show_preview = w >= 68
    preview_h = max(6, min(14, int(h * 0.34))) if show_preview else 0
    if show_preview and top + preview_h >= h - 6:
        preview_h = max(4, h - top - 7)
    preview_x = right_x
    preview_y = top

    # ---- app list ---------------------------------------------------------
    row = top
    for idx, item in enumerate(HOME_APPS):
        y = row + idx
        if y >= h - 1:
            break
        is_sel = idx == selected
        if is_sel:
            frame.fill(menu_x, y, list_w, 1, " ", SELECT_BAR)
            marker = ">" if ascii_only else "▶"
            title_style = SELECT_BAR
            badge_style = SELECT_BAR
        else:
            marker = " "
            title_style = WHITE
            badge_style = _badge_style(item.get("status", ""))
        label = f"{marker} {item['title']}"
        frame.text(menu_x + 1, y, _clip(label, list_w - 2), title_style, max_width=list_w - 2)
        badge = item.get("badge", "")
        if badge and display_width(badge) + display_width(label) + 3 <= list_w:
            frame.text(menu_x + list_w - display_width(badge), y, badge, badge_style, max_width=display_width(badge))

    # ---- featured preview and selected app details ------------------------
    details_y = top
    if show_preview:
        box_x, box_y, box_w, box_h = preview_x, preview_y, right_w, preview_h
        frame.box(box_x, box_y, box_w, box_h, YELLOW, double=False)
        tag = " COMING SOON " if planned else " FEATURED "
        if box_w - 2 > display_width(tag):
            frame.text(box_x + 2, box_y, tag, YELLOW, max_width=box_w - 4)
        inner_x, inner_y = box_x + 1, box_y + 1
        inner_w, inner_h = box_w - 2, box_h - 2
        if planned:
            _draw_unavailable_preview(frame, app, inner_x, inner_y, inner_w, inner_h, t)
        elif preview_key and callable(preview_drawer) and inner_w > 0 and inner_h > 0:
            try:
                preview_drawer(frame, preview_key, box_x, box_y, box_w, box_h, t)
            except Exception:
                _draw_unavailable_preview(frame, app, inner_x, inner_y, inner_w, inner_h, t)
        else:
            label = _clip(app["title"].upper(), inner_w)
            frame.text(inner_x + max(0, (inner_w - display_width(label)) // 2), inner_y + max(0, inner_h // 2), label, WHITE, max_width=inner_w)
        details_y = box_y + box_h + 1
        detail_x = box_x
        detail_w = box_w
    else:
        detail_x = menu_x
        detail_w = w - menu_x - 1
        details_y = top + total + 1

    if details_y < h - 2:
        title_text = app["title"].upper()
        frame.text(detail_x, details_y, _clip(title_text, detail_w), YELLOW, max_width=detail_w)
        badge = app.get("badge", "")
        if badge and display_width(title_text) + display_width(badge) + 4 <= detail_w:
            frame.text(detail_x + detail_w - display_width(badge), details_y, badge, _badge_style(app.get("status", "")), max_width=display_width(badge))
        desc_lines = _wrap(app.get("description", ""), detail_w, 2)
        dy = details_y + 1
        for line in desc_lines:
            if dy >= h - 1:
                break
            frame.text(detail_x, dy, line, WHITE if not planned else SKY, max_width=detail_w)
            dy += 1
        status_y = details_y + 1 + len(desc_lines)
        if status_y < h - 1 and planned:
            frame.text(detail_x, status_y, _clip("NOT AVAILABLE YET - NOT IN THIS BUILD", detail_w), YELLOW, max_width=detail_w)
        elif status_y < h - 1 and app.get("key") == "settings":
            frame.text(detail_x, status_y, _clip("STARTUP + PLAYBACK - FULL HUB PLANNED", detail_w), YELLOW, max_width=detail_w)

    # ---- library / now shelf ---------------------------------------------
    shelf_top = max(
        (preview_y + preview_h + 5) if show_preview else (details_y + 4),
        top + total + 2 if not show_preview else 0,
    )
    # Keep the shelf clear of the footer and of the details block.
    details_end = details_y + 4 + (2 if show_preview else 0)
    shelf_top = max(shelf_top, details_end)
    if shelf_top < h - 2:
        frame.hline(shelf_top - 1, 1, w - 2, "─" if not ascii_only else "-", DIM)
        entries: List[Tuple[str, str]] = [
            ("CONTINUE WATCHING", str(shelf_items.get("continue") or "NOTHING IN PROGRESS")),
            ("RECENTLY WATCHED", str(shelf_items.get("recent") or "NO RECENT WATCHES")),
            ("FAVORITES", str(shelf_items.get("favorites") or "NO FAVORITES YET")),
            ("WHAT'S ON NOW", program_text or "NO PROGRAM DATA"),
        ]
        if w >= 100 and shelf_top + 2 < h - 1:
            col_w = max(24, (w - 4) // 2)
            for i, (label, value) in enumerate(entries):
                col = i % 2
                line = i // 2
                sx = 2 + col * col_w
                sy = shelf_top + line * 2
                if sy >= h - 2:
                    break
                frame.text(sx, sy, _clip(label, col_w - 2), YELLOW, max_width=col_w - 2)
                if sy + 1 < h - 1:
                    frame.text(sx, sy + 1, _clip(value, col_w - 2), WHITE, max_width=col_w - 2)
        else:
            label_w = 18
            for i, (label, value) in enumerate(entries):
                sy = shelf_top + i
                if sy >= h - 1:
                    break
                frame.text(2, sy, _clip(label, label_w), YELLOW, max_width=label_w)
                frame.text(2 + label_w + 1, sy, _clip(value, max(1, w - label_w - 4)), WHITE, max_width=max(1, w - label_w - 4))
        if channel_label and shelf_top + len(entries) < h - 1 and w >= 80:
            frame.text(2, shelf_top + len(entries), _clip("FEATURED CHANNEL  " + channel_label, w - 4), SKY, max_width=w - 4)

    # ---- footer -----------------------------------------------------------
    hint = (
        "↑↓ BROWSE  ENTER SELECT  ESC BACK  G HOME  Q QUIT"
        if not ascii_only
        else "^v BROWSE  ENTER SELECT  ESC BACK  G HOME  Q QUIT"
    )
    frame.fill(0, h - 1, w, 1, " ", DEFAULT)
    frame.text(1, h - 1, _clip(hint, w - 10), CYAN, max_width=max(1, w - 10))
    page = f"{selected + 1}/{total}"
    if display_width(page) + 2 <= w:
        frame.text(w - display_width(page) - 1, h - 1, page, YELLOW, max_width=display_width(page))


def clock_x_fits(clock: str, width: int, left_used: int) -> bool:
    """Return True when the clock fits at the right of the header."""
    return display_width(clock) + left_used + 4 <= width


def draw_home_settings(
    frame: Any,
    selected: int,
    startup_screen: str,
    t: float = 0.0,
    *,
    ascii_only: bool = False,
    playback_mode: str = "ascii",
    availability: Optional[Dict[str, Any]] = None,
    page: int = 0,
    app_settings: Any = None,
    extra_rows: Optional[Sequence[Tuple[str, str]]] = None,
    extra_title: str = "",
) -> None:
    """Draw startup/playback, autoplay or cast/device settings pages."""
    w, h = frame.w, frame.h
    ascii_only = bool(ascii_only or getattr(frame, "ascii_only", False))
    # Clear the screen underneath so the modal stays calm and uncluttered.
    frame.clear()
    frame.bg_style = None
    if int(page or 0) >= 2:
        rows = list(extra_rows or [])
        total = max(1, len(rows))
        selected = max(0, min(total - 1, int(selected)))
        pw = min(68, max(28, w - 4))
        ph = 19
        px, py = max(0, (w - pw) // 2), max(0, (h - ph) // 2)
        px, py, pw, ph = min(px, max(0, w - pw)), min(py, max(0, h - ph)), min(pw, w), min(ph, h)
        frame.fill(px, py, pw, ph, " ", DEFAULT)
        frame.box(px, py, pw, ph, YELLOW, double=False)
        title = _clip(extra_title or "SETTINGS", pw - 4)
        frame.text(px + 2, py + 1, title, YELLOW, max_width=pw - 4)
        inner_w = max(8, pw - 4)
        marker = ">" if ascii_only else "▶"
        for idx, (label, value) in enumerate(rows):
            y = py + 3 + idx
            if y >= py + ph - 2:
                break
            line = f"{label}: {value}"
            if idx == selected:
                frame.fill(px + 1, y, pw - 2, 1, " ", SELECT_BAR)
                frame.text(px + 2, y, _clip(f"{marker} {line}", inner_w), SELECT_BAR, max_width=inner_w)
            else:
                frame.text(px + 2, y, _clip(f"  {line}", inner_w), WHITE, max_width=inner_w)
        hint = "↑↓ CHOOSE  ENTER APPLY  TAB PAGE  ESC BACK" if not ascii_only else "^v CHOOSE  ENTER APPLY  TAB PAGE  ESC BACK"
        frame.text(px + 2, py + ph - 2, _clip(hint, inner_w), CYAN, max_width=inner_w)
        return
    if int(page or 0) == 1:
        from app_settings import SETTING_ROWS, format_setting
        total = len(SETTING_ROWS)
        selected = max(0, min(total - 1, int(selected)))
        pw = min(64, max(26, w - 4))
        ph = 21
        px, py = max(0, (w - pw) // 2), max(0, (h - ph) // 2)
        px, py, pw, ph = min(px, max(0, w - pw)), min(py, max(0, h - ph)), min(pw, w), min(ph, h)
        frame.fill(px, py, pw, ph, " ", DEFAULT)
        frame.box(px, py, pw, ph, YELLOW, double=False)
        title = "SETTINGS - AUTOPLAY & SLEEP" if ascii_only else "SETTINGS · AUTOPLAY & SLEEP"
        frame.text(px + 2, py + 1, _clip(title, pw - 4), YELLOW, max_width=pw - 4)
        inner_w = max(8, pw - 4)
        marker = ">" if ascii_only else "▶"
        for idx, (field, label, _options) in enumerate(SETTING_ROWS):
            y = py + 3 + idx
            if y >= py + ph - 2:
                break
            value = format_setting(app_settings, field) if app_settings is not None else "-"
            line = f"{label}: {value}"
            if idx == selected:
                frame.fill(px + 1, y, pw - 2, 1, " ", SELECT_BAR)
                frame.text(px + 2, y, _clip(f"{marker} {line}", inner_w), SELECT_BAR, max_width=inner_w)
            else:
                frame.text(px + 2, y, _clip(f"  {line}", inner_w), WHITE, max_width=inner_w)
        nav_idx = len(SETTING_ROWS)
        nav_rows = (
            (nav_idx, "CAST & DEVICE SETTINGS"),
            (nav_idx + 1, "REMOTES - DISCOVER, TEST & ASSIGN"),
            (nav_idx + 2, "METADATA REVIEW - CONFIRM SUGGESTIONS"),
        )
        # The YouTube account entry lives on settings page 1; it is not
        # repeated on this page, which covers playback and device options.
        for row_idx, nav_line in nav_rows:
            nav_y = py + 3 + row_idx
            if nav_y >= py + ph - 2:
                break
            if row_idx == selected:
                frame.fill(px + 1, nav_y, pw - 2, 1, " ", SELECT_BAR)
                frame.text(px + 2, nav_y, _clip(f"{marker} {nav_line}", inner_w), SELECT_BAR, max_width=inner_w)
            else:
                frame.text(px + 2, nav_y, _clip(f"  {nav_line}", inner_w), WHITE, max_width=inner_w)
        marker_note = "Verified markers only; guide times are never guessed."
        preview_note = "Guide previews wait briefly; terminal audio stays muted."
        frame.text(px + 2, py + 16, _clip(marker_note, inner_w), SKY, max_width=inner_w)
        frame.text(px + 2, py + 17, _clip(preview_note, inner_w), SKY, max_width=inner_w)
        note = "Markers are used only when owner-verified; timestamps are never guessed."
        frame.text(px + 2, py + 14, _clip(note, inner_w), SKY, max_width=inner_w)
        hint = "↑↓ CHOOSE  ENTER CHANGE  TAB PAGE  ESC BACK" if not ascii_only else "^v CHOOSE  ENTER CHANGE  TAB PAGE  ESC BACK"
        frame.text(px + 2, py + ph - 2, _clip(hint, inner_w), CYAN, max_width=inner_w)
        return
    total = len(STARTUP_OPTIONS) + len(PLAYBACK_MODES) + 1
    selected = max(0, min(total - 1, int(selected)))
    avail_map = dict(availability or {})
    pw = min(64, max(26, w - 4))
    playback_header_y = 8
    modes_start_y = 9
    current_playback_y = modes_start_y + len(PLAYBACK_MODES)
    nav_y_offset = current_playback_y + 1
    note_y_offset = nav_y_offset + 2
    hint_y_offset = note_y_offset + 2
    ph = max(19, hint_y_offset + 3)
    px = max(0, (w - pw) // 2)
    py = max(0, (h - ph) // 2)
    px, py, pw, ph = min(px, max(0, w - pw)), min(py, max(0, h - ph)), min(pw, w), min(ph, h)
    frame.fill(px, py, pw, ph, " ", DEFAULT)
    frame.box(px, py, pw, ph, YELLOW, double=False)
    title = "SETTINGS · STARTUP & PLAYBACK" if not ascii_only else "SETTINGS - STARTUP & PLAYBACK"
    frame.text(px + 2, py + 1, _clip(title, pw - 4), YELLOW, max_width=pw - 4)
    inner_w = max(8, pw - 4)
    marker = ">" if ascii_only else "▶"

    frame.text(px + 2, py + 3, _clip("STARTUP SCREEN", inner_w), YELLOW, max_width=inner_w)
    for idx, (key, label, detail) in enumerate(STARTUP_OPTIONS):
        y = py + 4 + idx
        if y >= py + ph - 2:
            break
        is_sel = idx == selected
        line = f"{label}" + (f"  ·  {detail}" if inner_w >= 48 else "")
        if is_sel:
            frame.fill(px + 1, y, pw - 2, 1, " ", SELECT_BAR)
            frame.text(px + 2, y, _clip(f"{marker} {line}", inner_w), SELECT_BAR, max_width=inner_w)
        else:
            frame.text(px + 2, y, _clip(f"  {line}", inner_w), WHITE, max_width=inner_w)
    if py + 7 < py + ph - 2:
        frame.text(px + 2, py + 7, _clip("CURRENT STARTUP: " + STARTUP_LABELS.get(startup_screen, startup_screen), inner_w), GREEN, max_width=inner_w)

    if py + playback_header_y < py + ph - 2:
        frame.text(px + 2, py + playback_header_y, _clip("PLAYBACK MODE", inner_w), YELLOW, max_width=inner_w)
    base = len(STARTUP_OPTIONS)
    for offset, mode in enumerate(PLAYBACK_MODES):
        idx = base + offset
        y = py + modes_start_y + offset
        if y >= py + ph - 2:
            break
        info = avail_map.get(mode)
        if mode == "ascii":
            status = "READY (EXPERIMENTAL)"
        else:
            status = getattr(info, "short_reason", None) or (str(info) if info else "CHECK")
        line = f"{PLAYBACK_LABELS[mode]}  ·  {status}"
        if idx == selected:
            frame.fill(px + 1, y, pw - 2, 1, " ", SELECT_BAR)
            frame.text(px + 2, y, _clip(f"{marker} {line}", inner_w), SELECT_BAR, max_width=inner_w)
        else:
            frame.text(px + 2, y, _clip(f"  {line}", inner_w), WHITE, max_width=inner_w)
    if py + current_playback_y < py + ph - 2:
        frame.text(px + 2, py + current_playback_y, _clip("CURRENT PLAYBACK: " + PLAYBACK_LABELS.get(playback_mode, playback_mode), inner_w), GREEN, max_width=inner_w)
    nav_idx = len(STARTUP_OPTIONS) + len(PLAYBACK_MODES)
    nav_y = py + nav_y_offset
    if nav_y < py + ph - 2:
        nav_line = "MORE SETTINGS - AUTOPLAY, CAST & DEVICES"
        if nav_idx == selected:
            frame.fill(px + 1, nav_y, pw - 2, 1, " ", SELECT_BAR)
            frame.text(px + 2, nav_y, _clip(f"{marker} {nav_line}", inner_w), SELECT_BAR, max_width=inner_w)
        else:
            frame.text(px + 2, nav_y, _clip(f"  {nav_line}", inner_w), WHITE, max_width=inner_w)
    note = "Native playback never falls back to ASCII video automatically."
    if py + note_y_offset < py + ph - 2:
        frame.text(px + 2, py + note_y_offset, _clip(note, inner_w), SKY, max_width=inner_w)
    hint = "↑↓ CHOOSE  ENTER APPLY  TAB AUTOPLAY  ESC BACK" if not ascii_only else "^v CHOOSE  ENTER APPLY  TAB AUTOPLAY  ESC BACK"
    if py + hint_y_offset < py + ph - 1:
        frame.text(px + 2, py + hint_y_offset, _clip(hint, inner_w), CYAN, max_width=inner_w)


__all__ = [
    "HOME_APPS",
    "HOME_APPS_BY_KEY",
    "STARTUP_OPTIONS",
    "STARTUP_LABELS",
    "draw_home",
    "draw_home_settings",
]

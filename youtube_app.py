"""Milestone 6: optional Midnight YouTube browsing interface.

The app is guest-first and offline-safe.  It never starts network activity on
open unless explicit fixture data is requested; a search, tab refresh or
account action makes an official YouTube Data API request when configured.
Enter always hands the canonical official viewing page to the shared
fullscreen Chromium handler.  No credentials, cookies or tokens are rendered.
"""

from __future__ import annotations

import curses
import textwrap
import time
from on_screen_keyboard import (
    BACK_KEYS, DOWN_KEYS, END_KEYS, HOME_KEYS, LEFT_KEYS, OK_KEYS,
    OnScreenKeyboard, PDN_KEYS, PGUP_KEYS, RIGHT_KEYS, UP_KEYS,
)

from typing import Any, Dict, List, Optional, Sequence, Tuple

from engine import (
    DEFAULT,
    DIM,
    GREEN,
    SKY,
    WHITE,
    YELLOW,
    CYAN,
    RED,
    SELECT_BAR,
    display_width,
)
from youtube_official import (
    PROVIDER_LINKS,
    normalize_search_query,
    parse_youtube_target,
    provider_links,
    youtube_search_url,
)
from youtube_service import (
    YouTubeItem,
    YouTubeResult,
    YouTubeService,
    format_duration,
    format_published,
)

TABS: Tuple[Tuple[str, str, str], ...] = (
    ("search", "SEARCH", "SEARCH"),
    ("live", "LIVE", "LIVE"),
    ("channels", "CHANNELS", "CHANNELS"),
    ("subscriptions", "SUBSCRIPTIONS", "SUBS"),
    ("playlists", "PLAYLISTS", "PLAYLISTS"),
    ("watchlater", "WATCH LATER", "LATER"),
    ("bookmarks", "BOOKMARKS", "MARKS"),
)

TAB_KEYS: Dict[str, int] = {key: idx for idx, (key, _label, _short) in enumerate(TABS)}

_SPOTLIGHT_KINDS: Dict[str, str] = {
    "middle": "back", "up": "back", "back": "back", "previous": "back", "prev": "back",
    "bottom": "next", "down": "next", "next": "next",
    "top": "pointer_single", "select": "pointer_single", "pointer_single": "pointer_single",
    "double_top": "pointer_double", "top_double": "pointer_double",
    "double": "pointer_double", "pointer_double": "pointer_double",
}


def _fit(text: Any, width: int) -> str:
    clean = str(text or "")
    if width <= 0:
        return ""
    while clean and display_width(clean) > width:
        clean = clean[:-1]
    return clean


def _wrap(text: Any, width: int, max_lines: int = 3) -> List[str]:
    clean = " ".join(str(text or "").split())
    if width <= 1 or not clean:
        return []
    lines = textwrap.wrap(clean, width=max(4, width)) or [clean]
    return [_fit(line, width) for line in lines[:max_lines]]


class YouTubeApp:
    """Fullscreen Midnight browser for optional official YouTube access."""

    def __init__(self, service: Optional[YouTubeService] = None) -> None:
        self.service = service or YouTubeService()
        self.is_open = False
        self.tab_index = 0
        self.selected = 0
        self.items: List[YouTubeItem] = []
        self.query = ""
        self.last_query = ""
        self.tab_query: Dict[str, str] = {}
        self.query_before = ""
        self.mode = "browse"  # browse | query | details
        self.message = ""
        self.message_until = 0.0
        self.details_item: Optional[YouTubeItem] = None
        self.details_scroll = 0
        self._signin_active = False
        self._last_status = ""
        self.list_scroll = 0
        self.on_screen_keyboard: Optional[OnScreenKeyboard] = None
        self._on_screen_keyboard_return_browse = False
        self.keyboard_follows_physical = True

    def _ensure_keyboard(self) -> OnScreenKeyboard:
        if self.on_screen_keyboard is None:
            self.on_screen_keyboard = OnScreenKeyboard("YOUTUBE SEARCH")
        return self.on_screen_keyboard

    # -- lifecycle -----------------------------------------------------------
    def open(self, initial_tab: str = "search") -> bool:
        self.is_open = True
        self.mode = "browse"
        key = str(initial_tab or "search").strip().lower()
        self.tab_index = TAB_KEYS.get(key, 0)
        self.selected = 0
        self.list_scroll = 0
        self.query = ""
        self.last_query = ""
        self.message = ""
        self.message_until = 0.0
        self.tab_query = {}
        if self.service.fixture:
            self.tab_query["search"] = "midnight"
            self.last_query = "midnight"
            self.query = "midnight"
            self._load_tab(self.tab_index, query="midnight" if self.tab_index == 0 else None)
        else:
            self.items = []
            self._set_message(
                "GUEST MODE - PRESS / TO SEARCH OR ENTER TO OPEN OFFICIAL YOUTUBE",
                5.0,
            )
            if self.tab_index > 0:
                self._load_tab(self.tab_index)
        return True

    def close(self) -> None:
        self.is_open = False
        self.mode = "browse"
        self.message = ""
        self.message_until = 0.0
        if self._signin_active:
            self.service.cancel_sign_in()
            self._signin_active = False

    def _set_message(self, text: str, seconds: float = 3.2) -> None:
        self.message = str(text or "")
        self.message_until = time.monotonic() + max(0.3, float(seconds))

    def _message_active(self) -> bool:
        return bool(self.message) and time.monotonic() < self.message_until

    def tick(self, _dt: float) -> None:
        if not self.is_open:
            return
        if self._signin_active:
            status, message = self.service.poll_sign_in()
            if status == "waiting":
                if message:
                    self.message = message
                    self.message_until = time.monotonic() + 5.0
            elif status == "signed_in":
                self._signin_active = False
                self._set_message(message or "OFFICIAL GOOGLE SIGN-IN COMPLETE", 4.0)
                self._load_tab(self.tab_index)
            elif status in ("error", "cancelled"):
                self._signin_active = False
                self._set_message(message or "GOOGLE SIGN-IN NOT COMPLETED", 4.0)
        if self.message and time.monotonic() >= self.message_until:
            self.message = ""
            self.message_until = 0.0

    # -- data ----------------------------------------------------------------
    def _guest_or_offline_item(self, result: YouTubeResult) -> List[YouTubeItem]:
        if result.status not in ("guest", "offline") or not result.browse_url:
            return []
        target = parse_youtube_target(result.browse_url)
        if target is None:
            return []
        title = "OPEN OFFICIAL YOUTUBE SEARCH" if target.kind == "search" else "OPEN OFFICIAL YOUTUBE PAGE"
        if target.kind == "search" and target.query:
            title = f"OPEN YOUTUBE SEARCH: {target.query}"
        return [YouTubeItem(
            kind="search", title=title, url=target.url, query=target.query,
            channel="Official YouTube", description=result.message,
            source="official-link",
        )]

    def _provider_items(self) -> List[YouTubeItem]:
        items: List[YouTubeItem] = []
        for entry in provider_links():
            target = parse_youtube_target(entry["url"])
            if target is None:
                continue
            items.append(YouTubeItem(
                kind="channel", title=entry["title"], url=target.url,
                channel=target.channel, description=entry["description"],
                provider=entry["provider"], source="provider",
            ))
        return items

    def _load_tab(self, index: int, *, query: Optional[str] = None) -> None:
        index = max(0, min(len(TABS) - 1, int(index)))
        self.tab_index = index
        key = TABS[index][0]
        if query is not None:
            self.tab_query[key] = normalize_search_query(query)
        clean = normalize_search_query(self.tab_query.get(key, ""))
        if key == "search":
            self.last_query = clean
            self.query = clean
            self.query_before = clean
        result: YouTubeResult
        if key == "search":
            if clean:
                result = self.service.search_videos(clean)
            else:
                result = YouTubeResult(items=(), status="empty", message="PRESS / TO SEARCH YOUTUBE")
        elif key == "live":
            result = self.service.live_videos()
        elif key == "channels":
            if clean:
                result = self.service.search_channels(clean)
            elif self.service.fixture:
                result = self.service.search_channels("")
            elif not self.service.api_available:
                result = YouTubeResult(
                    items=tuple(self._provider_items()), status="ok",
                    message="OFFICIAL PROVIDER CHANNELS - NOT CONTINUOUS STREAMS",
                )
            else:
                result = self.service.search_channels("")
        elif key == "subscriptions":
            result = self.service.subscriptions()
        elif key == "playlists":
            result = self.service.account_playlists()
        elif key == "watchlater":
            result = self.service.watch_later()
        else:
            result = self.service.bookmarks()
        items = list(result.items)
        extras = self._guest_or_offline_item(result)
        if extras:
            items = extras + items
        self.items = items
        self.selected = 0
        self.list_scroll = 0
        self.details_item = None
        self.mode = "browse"
        if result.message:
            self._set_message(result.message, 4.0 if result.status != "ok" else 2.6)
        elif not items:
            self._set_message("NO ITEMS", 2.0)

    def _selected_item(self) -> Optional[YouTubeItem]:
        if not self.items or self.selected < 0 or self.selected >= len(self.items):
            return None
        return self.items[self.selected]

    def _start_query(self) -> None:
        key = TABS[self.tab_index][0]
        self.query_before = self.tab_query.get(key, "")
        self.query = ""
        self.mode = "query"
        # Search is always reachable with directional keys, OK and Back only.

    def _finish_query(self) -> None:
        clean = normalize_search_query(self.query)
        self.mode = "browse"
        self.on_screen_keyboard = None
        self.query = clean
        self.query_before = clean
        self.tab_query[TABS[self.tab_index][0]] = clean
        self._load_tab(self.tab_index, query=clean)
        # Keep the query visible in the status bar after a search.  The
        # search screen shows the last query while it is in browse mode.

    def _cancel_query(self) -> None:
        self.mode = "browse"
        self.query = self.query_before
        self.on_screen_keyboard = None

    def _open_details(self) -> None:
        item = self._selected_item()
        if item is None:
            return
        extra: Optional[YouTubeItem] = None
        if item.video_id:
            try:
                extra = self.service.video_details(item.video_id)
            except Exception:
                extra = None
        self.details_item = extra or item
        self.details_scroll = 0
        self.mode = "details"

    def _toggle_bookmark(self) -> None:
        item = self._selected_item()
        if item is None:
            return
        try:
            saved = self.service.toggle_bookmark(item)
        except Exception:
            self._set_message("BOOKMARK COULD NOT BE SAVED")
            return
        self._set_message("BOOKMARK SAVED LOCALLY" if saved else "BOOKMARK REMOVED")
        if self.tab_index == len(TABS) - 1:
            self._load_tab(self.tab_index)
            self._set_message("BOOKMARK SAVED LOCALLY" if saved else "BOOKMARK REMOVED")

    def _change_tab(self, step: int) -> None:
        self._load_tab((self.tab_index + step) % len(TABS))

    # -- input ---------------------------------------------------------------
    def _handle_query_key(self, key: int) -> Optional[Dict[str, Any]]:
        # On-screen keyboard owns every key while it is active.  Navigation is
        # limited to arrows, OK/Enter and Back/Escape so a physical keyboard
        # cannot bypass the remote-first flow.
        keyboard = self._ensure_keyboard()
        if self.mode == "query":
            # The keyboard is the input surface: arrow keys move its selection,
            # Enter submits, Back cancels, and characters type into the query.
            if keyboard.active:
                action = keyboard.handle_key(key)
                if action == "submit":
                    self.query = keyboard.capture()
                    self._finish_query()
                    return None
                if action == "cancel":
                    self._cancel_query()
                    return None
                if action == "char":
                    self.query = keyboard.capture()
                    self.query_before = self.query
                return None
            if 32 <= key <= 126:
                # Physical typing appends a character and keeps the cursor at
                # the end.  The keyboard stays active for remote navigation.
                if key == ord(" "):
                    self.query = self.query + " "
                else:
                    self.query = self.query + chr(key)
                self.query_before = self.query
                keyboard.text = self.query
                keyboard.cursor = len(self.query)
                return None
            if key in OK_KEYS:
                keyboard.open(self.query)
                self.query = keyboard.capture()
                self._finish_query()
                return None
            if key in BACK_KEYS:
                keyboard.open(self.query)
                keyboard.handle_key(27)
                self._cancel_query()
                return None
            if key == curses.KEY_HOME or key in (ord("g"), ord("G")):
                return {"action": "home"}
            if key == 27:
                self._cancel_query()
                return None
            if key in UP_KEYS or key in DOWN_KEYS or key in LEFT_KEYS or key in RIGHT_KEYS or key in PGUP_KEYS or key in PDN_KEYS or key in HOME_KEYS or key in END_KEYS:
                keyboard.open(self.query)
                keyboard.handle_key(key)
                return None
            return self._legacy_query_text(key)
        if key == curses.KEY_HOME:
            return {"action": "home"}
        if key == 27:
            self._cancel_query()
            return None
        if key in (10, 13, curses.KEY_ENTER):
            self._finish_query()
            return None
        if key in (curses.KEY_BACKSPACE, 8, 127):
            self.query = self.query[:-1]
            return None
        if key == 21:  # Ctrl-U
            self.query = ""
            return None
        if 32 <= key <= 126:
            # Physical typing is ignored while the remote-first keyboard is open.
            return None
        return None

    def _legacy_query_text(self, key: int) -> str:
        if key == curses.KEY_BACKSPACE or key in (8, 127):
            return self.query[:-1]
        if key == 21:  # Ctrl-U
            return ""
        if 32 <= key <= 126:
            if display_width(self.query) < 120:
                return self.query + chr(key)
        return self.query

    def _handle_details_key(self, key: int) -> Optional[Dict[str, Any]]:
        item = self.details_item
        if key == curses.KEY_HOME or key in (ord("g"), ord("G")):
            return {"action": "home"}
        if key == curses.KEY_LEFT or key in (getattr(curses, "KEY_BTAB", 353), ord("[")):
            self._change_tab(-1)
            return None
        if key in (curses.KEY_RIGHT, 9, ord("]")):
            self._change_tab(1)
            return None
        if key in (27, ord("q"), ord("Q")):
            self.mode = "browse"
            return None
        if key in (curses.KEY_DOWN, ord("j"), ord("J")):
            self.details_scroll = min(40, self.details_scroll + 1)
            return None
        if key in (curses.KEY_UP, ord("k"), ord("K")):
            self.details_scroll = max(0, self.details_scroll - 1)
            return None
        if key in (10, 13, curses.KEY_ENTER, ord(" ")):
            if item is None:
                return None
            return {"action": "open", "url": item.url, "title": item.title}
        if key in (ord("b"), ord("B")):
            if item is not None:
                self.items = [item] + [entry for entry in self.items if entry.url != item.url]
                self.selected = 0
                self._toggle_bookmark()
                if self.tab_index == len(TABS) - 1 and not self.service.is_bookmarked(item.url):
                    self.mode = "browse"
            return None
        return None

    def handle_key(self, key: int) -> Optional[Dict[str, Any]]:
        if not self.is_open:
            return None
        self.message = "" if not self._message_active() else self.message
        if self.mode == "query":
            return self._handle_query_key(key)
        if self.mode == "details":
            return self._handle_details_key(key)
        if key == curses.KEY_HOME or key in (ord("g"), ord("G")):
            return {"action": "home"}
        if key in (27, ord("q"), ord("Q")):
            return {"action": "close"}
        if key in (9, ord("t"), ord("T"), ord("]"), curses.KEY_RIGHT):
            self._change_tab(1)
            return None
        if key in (getattr(curses, "KEY_BTAB", 353), ord("["), curses.KEY_LEFT):
            self._change_tab(-1)
            return None
        if ord("1") <= key <= ord("7"):
            self._load_tab(key - ord("1"))
            return None
        if key in (curses.KEY_UP, ord("k"), ord("K")):
            if self.items:
                self.selected = (self.selected - 1) % len(self.items)
            return None
        if key in (curses.KEY_DOWN, ord("j"), ord("J")):
            if self.items:
                self.selected = (self.selected + 1) % len(self.items)
            return None
        if key == curses.KEY_PPAGE:
            self.selected = max(0, self.selected - 5)
            return None
        if key == curses.KEY_NPAGE:
            self.selected = min(max(0, len(self.items) - 1), self.selected + 5)
            return None
        if key in (ord("/"), ord("s"), ord("S")):
            self._start_query()
            return None
        if key in (ord("d"), ord("D")):
            self._open_details()
            return None
        if key in (ord("b"), ord("B")):
            self._toggle_bookmark()
            return None
        if key in (ord("r"), ord("R")):
            self._load_tab(self.tab_index)
            return None
        if key in (ord("a"), ord("A")):
            ok, message = self.service.begin_sign_in()
            self._set_message(message, 6.0)
            if ok:
                if self.service.fixture:
                    self._load_tab(self.tab_index)
                    self._set_message(message, 4.0)
                else:
                    self._signin_active = True
            return None
        if key in (ord("o"), ord("O")):
            self.service.sign_out()
            self._set_message("SIGNED OUT OF MATTFLIX - BROWSER COOKIES UNTOUCHED", 4.0)
            if self.tab_index in (3, 4, 5):
                self._load_tab(self.tab_index)
            return None
        if key in (10, 13, curses.KEY_ENTER, ord(" ")):
            item = self._selected_item()
            if item is None:
                return None
            return {"action": "open", "url": item.url, "title": item.title}
        return None

    def handle_spotlight(self, kind: str) -> Optional[Dict[str, Any]]:
        raw = str(kind or "").strip().lower()
        kind = _SPOTLIGHT_KINDS.get(raw, raw)
        if kind == "pointer_double":
            return {"action": "close"}
        if self.mode == "query":
            if kind == "pointer_single":
                return self.handle_key(10)
            return None
        if self.mode == "details":
            if kind == "next":
                return self.handle_key(curses.KEY_DOWN)
            if kind == "back":
                return self.handle_key(curses.KEY_UP)
            if kind == "pointer_single":
                return self.handle_key(10)
            return None
        if kind == "next":
            return self.handle_key(curses.KEY_DOWN)
        if kind == "back":
            return self.handle_key(curses.KEY_UP)
        if kind == "pointer_single":
            return self.handle_key(10)
        return None

    # -- rendering -----------------------------------------------------------
    def _kind_icon(self, item: YouTubeItem, ascii_only: bool) -> str:
        if item.live or item.kind == "live":
            return "!" if ascii_only else "●"
        if ascii_only:
            return {"channel": "C", "playlist": "P", "search": "/"}.get(item.kind, ">")
        return {"channel": "◉", "playlist": "▣", "search": "⌕", "shorts": "◆"}.get(item.kind, "▶")

    def _status_label(self, item: YouTubeItem) -> str:
        if item.live or item.kind == "live":
            return "LIVE NOW"
        if item.kind in ("video", "shorts"):
            return "ON DEMAND"
        return str(item.kind or "item").upper()

    def _draw_thumbnail(
        self, frame: Any, x: int, y: int, width: int, item: YouTubeItem, ascii_only: bool,
    ) -> int:
        """Draw one lightweight terminal artwork card. Returns rows used."""
        box_w = min(28, width)
        box_h = 4
        if box_w < 14:
            return 0
        live = bool(item.live or item.kind == "live")
        border = YELLOW if live else DIM
        frame.box(x, y, box_w, box_h, border, double=False)
        inner = box_w - 4
        if ascii_only:
            icon = "(!)" if live else {"channel": "[C]", "playlist": "[P]", "search": "[/]", "shorts": "[S]"}.get(item.kind, "[>]")
            play = "> PLAY"
        else:
            icon = "●" if live else {"channel": "◉", "playlist": "▣", "search": "⌕", "shorts": "◆"}.get(item.kind, "▶")
            play = "▶ PLAY"
        kind = "LIVE BROADCAST" if live else str(item.kind or "video").upper()
        frame.text(x + 2, y + 1, _fit(f"{icon} {kind}", inner), YELLOW if live else WHITE, max_width=inner)
        bottom = item.duration or ("LIVE NOW" if live else "")
        line = play + (" · " + bottom if bottom else "")
        frame.text(x + 2, y + 2, _fit(line, inner), GREEN if bottom else SKY, max_width=inner)
        return box_h

    def _list_step(self, rows: int) -> int:
        if rows >= 15:
            return 3
        if rows >= 12:
            return 2
        return 1

    def _visible_items(self, rows: int) -> Tuple[int, int]:
        if not self.items or rows <= 0:
            return 0, 0
        step = self._list_step(rows)
        per_page = max(1, rows // step)
        start = max(0, min(max(0, len(self.items) - per_page), self.list_scroll))
        if self.selected < start:
            start = self.selected
        elif self.selected >= start + per_page:
            start = self.selected - per_page + 1
        start = max(0, min(start, max(0, len(self.items) - per_page)))
        self.list_scroll = start
        return start, per_page

    def _draw_tabs(self, frame: Any, w: int, y: int, ascii_only: bool) -> None:
        short = w < 92
        x = 1
        for idx, (_key, label, short_label) in enumerate(TABS):
            text = TABS[idx][2] if short else TABS[idx][1]
            token = f" {idx + 1}:{text} "
            if x + display_width(token) > w - 1:
                break
            style = SELECT_BAR if idx == self.tab_index else CYAN
            frame.text(x, y, token, style, max_width=max(1, w - x - 1))
            x += display_width(token)

    def _draw_list(self, frame: Any, x: int, y: int, width: int, rows: int, ascii_only: bool) -> None:
        if width < 8 or rows < 1:
            return
        if not self.items:
            msg = "NO ITEMS IN THIS TAB"
            frame.text(x + 1, y + 1, _fit(msg, width - 2), DIM, max_width=width - 2)
            hint = "PRESS / TO SEARCH OR LEFT/RIGHT FOR NEXT TAB"
            frame.text(x + 1, y + 3, _fit(hint, width - 2), SKY, max_width=width - 2)
            return
        start, per_page = self._visible_items(rows)
        step = self._list_step(rows)
        for offset in range(per_page):
            idx = start + offset
            if idx >= len(self.items):
                break
            item = self.items[idx]
            row = y + offset * step
            if row >= y + rows:
                break
            is_sel = idx == self.selected
            style = SELECT_BAR if is_sel else (WHITE if idx % 2 == 0 else SKY)
            marker = ">" if ascii_only else "▶"
            icon = self._kind_icon(item, ascii_only)
            prefix = f"{marker if is_sel else ' '} {icon} "
            title = _fit(item.title.upper(), max(1, width - display_width(prefix) - 1))
            line = prefix + title
            if is_sel:
                frame.fill(x, row, width, 1, " ", SELECT_BAR)
                frame.text(x, row, _fit(line, width), SELECT_BAR, max_width=width)
            else:
                frame.text(x, row, line, style, max_width=width)
            if step >= 2 and row + 1 < y + rows:
                meta = item.channel or item.provider or ("LIVE BROADCAST" if item.live else "")
                tags: List[str] = []
                if meta:
                    tags.append(meta)
                if item.live or item.kind == "live":
                    tags.append("LIVE")
                if item.kind == "channel":
                    tags.append("CHANNEL")
                elif item.kind == "playlist":
                    tags.append("PLAYLIST")
                elif item.kind == "search":
                    tags.append("OFFICIAL PAGE")
                elif item.kind == "shorts":
                    tags.append("SHORTS")
                if item.duration:
                    tags.append(format_duration(item.duration))
                meta_line = "   " + " · ".join(tags)
                frame.text(x, row + 1, _fit(meta_line, width), YELLOW if is_sel else DIM, max_width=width)
            if step >= 3 and row + 2 < y + rows:
                extra: List[str] = []
                if item.published:
                    extra.append("PUBLISHED " + format_published(item.published))
                if item.views:
                    extra.append(item.views)
                if not extra and item.description:
                    extra.append(item.description)
                extra_line = "   " + " · ".join(extra)
                frame.text(x, row + 2, _fit(extra_line, width), SKY if is_sel else DIM, max_width=width)
        if start > 0:
            frame.put(x + width - 1, y, "^", YELLOW)
        if start + per_page < len(self.items):
            frame.put(x + width - 1, min(y + rows - 1, y + (per_page - 1) * step), "v", YELLOW)

    def _draw_preview(self, frame: Any, x: int, y: int, width: int, height: int, ascii_only: bool) -> None:
        if width < 12 or height < 4:
            return
        item = self.details_item if self.mode == "details" else self._selected_item()
        if item is None:
            frame.text(x, y, "MATTFLIX YOUTUBE", YELLOW, max_width=width)
            lines = [
                "OFFICIAL YOUTUBE VIEWING ONLY",
                "Guest mode works without Google login.",
                "Press / to search, or open an official",
                "provider channel from the Channels tab.",
                "B saves private local bookmarks.",
                "A uses official Google browser sign-in.",
                "HOME returns to MattFlix Home.",
            ]
            for i, line in enumerate(lines):
                if i < height - 2:
                    frame.text(x, y + 2 + i, _fit(line, width), SKY if i else WHITE, max_width=width)
            return
        badge = str(item.kind or "video").upper()
        if item.live:
            badge = "LIVE BROADCAST"
        if item.source == "bookmark":
            badge += " · LOCAL BOOKMARK"
        ty = y
        frame.text(x, ty, _fit(badge, width), YELLOW, max_width=width)
        ty += 1
        if height >= 12 and width >= 20:
            used = self._draw_thumbnail(frame, x, ty, width, item, ascii_only)
            if used:
                ty += used + 1
        for line in _wrap(item.title.upper(), width, 3):
            if ty >= y + height - 1:
                break
            frame.text(x, ty, line, WHITE, max_width=width)
            ty += 1
        if ty < y + height - 1:
            ty += 1
        meta_rows: List[Tuple[str, str, int]] = []
        if item.channel:
            meta_rows.append(("CHANNEL", item.channel, SKY))
        meta_rows.append(("STATUS", self._status_label(item), YELLOW if item.live else SKY))
        if item.published:
            meta_rows.append(("PUBLISHED", format_published(item.published), SKY))
        if item.duration:
            meta_rows.append(("DURATION", format_duration(item.duration), GREEN))
        if item.views:
            meta_rows.append(("VIEWS", item.views, GREEN))
        if self.service.is_bookmarked(item.url):
            meta_rows.append(("SAVED", "BOOKMARKED - LOCAL", GREEN))
        for label, value, style in meta_rows:
            if ty >= y + height - 1:
                break
            line = f"{label} · {value}"
            frame.text(x, ty, _fit(line, width), style, max_width=width)
            ty += 1
        if ty < y + height - 1:
            ty += 1
        desc_lines = _wrap(
            item.description or "No description available. Press Enter to open the official YouTube page.",
            width, 16,
        )
        max_desc = max(0, y + height - 1 - ty)
        offset = self.details_scroll if self.mode == "details" else 0
        shown = desc_lines[offset: offset + max_desc]
        for line in shown:
            frame.text(x, ty, line, WHITE, max_width=width)
            ty += 1
        if self.mode == "details" and len(desc_lines) > max_desc:
            frame.text(x, y + height - 1, "j/k SCROLL", DIM, max_width=width)

    def _footer_hint(self, ascii_only: bool, w: int) -> str:
        if self.mode == "query":
            hint = "TYPE QUERY  ENTER SEARCH  ESC CANCEL"
        elif self.mode == "details":
            hint = "j/k SCROLL  ENTER PLAY  B MARK  ESC BACK  HOME HOME"
            if display_width(hint) > w - 2:
                hint = "j/k SCROLL  ENTER PLAY  ESC BACK"
        else:
            hint = "↑↓ ITEM  ←→/TAB TAB  ENTER PLAY  / SEARCH  HOME HOME  ESC BACK"
            if display_width(hint) > w - 2:
                hint = "↑↓ ITEM  ←→ TAB  ENTER PLAY  / SEARCH  ESC BACK"
            if display_width(hint) > w - 2:
                hint = "↑↓ ENTER PLAY  / SEARCH  ESC BACK"
        if ascii_only:
            hint = hint.replace("↑↓", "^v").replace("←→", "<>")
        return hint

    def render(self, frame: Any) -> None:
        if not self.is_open:
            frame.clear()
            return
        frame.clear()
        w, h = frame.w, frame.h
        ascii_only = bool(getattr(frame, "ascii_only", False))
        frame.text(1, 0, _fit("▶ MATTFLIX YOUTUBE" if not ascii_only else "MATTFLIX YOUTUBE", w - 20), YELLOW, max_width=max(1, w - 20))
        badge = self.service.account_label
        if display_width(badge) + 2 <= w:
            frame.text(w - display_width(badge) - 1, 0, badge, GREEN if self.service.signed_in else SKY, max_width=display_width(badge))
        if h < 8:
            self._render_tiny(frame, w, h, ascii_only)
            return
        if w >= 74:
            frame.text(1, 1, _fit("OFFICIAL YOUTUBE VIEWING · GUEST MODE · PRIVATE LOCAL BOOKMARKS", w - 2), DIM, max_width=w - 2)
            self._draw_tabs(frame, w, 2, ascii_only)
            frame.hline(3, 1, w - 2, "-" if ascii_only else "─", DIM)
            top = 4
        else:
            self._draw_tabs(frame, w, 1, ascii_only)
            frame.hline(2, 1, w - 2, "-" if ascii_only else "─", DIM)
            top = 3
        status_y = h - 2
        controls_y = h - 1
        body_rows = max(1, status_y - top - 1)
        if self.mode == "details":
            self._draw_preview(frame, 1, top, w - 2, body_rows, ascii_only)
        elif w >= 76 and h >= 20:
            split = max(30, min(w - 28, int(w * 0.54)))
            self._draw_list(frame, 1, top, split - 1, body_rows, ascii_only)
            frame.vline(split, top, top + body_rows - 1, "|" if ascii_only else "│", DIM)
            self._draw_preview(frame, split + 2, top, w - split - 3, body_rows, ascii_only)
        else:
            self._draw_list(frame, 1, top, w - 2, body_rows, ascii_only)
        frame.fill(1, status_y, w - 2, 1, " ", DEFAULT)
        if self.mode == "query":
            frame.text(1, status_y, _fit("SEARCH: " + self.query, w - 3), YELLOW, max_width=w - 3)
            cursor_x = min(w - 2, 1 + len("SEARCH: ") + display_width(self.query))
            frame.put(cursor_x, status_y, "_", YELLOW)
        else:
            if self._message_active() and self.message:
                frame.text(1, status_y, _fit(self.message, w - 2), YELLOW, max_width=max(1, w - 2))
            else:
                key = TABS[self.tab_index][0]
                if key == "search" and self.last_query:
                    status = f"SEARCH: {self.last_query} · {len(self.items)} ITEM(S)"
                else:
                    status = f"{TABS[self.tab_index][1]} · {len(self.items)} ITEM(S) · OFFICIAL YOUTUBE ONLY"
                frame.text(1, status_y, _fit(status, w - 2), SKY, max_width=max(1, w - 2))
        hint = self._footer_hint(ascii_only, w)
        frame.fill(1, controls_y, w - 2, 1, " ", DEFAULT)
        frame.text(1, controls_y, _fit(hint, w - 2), CYAN, max_width=max(1, w - 2))

    def _render_tiny(self, frame: Any, w: int, h: int, ascii_only: bool) -> None:
        if not self.items:
            frame.text(1, 2, _fit("PRESS / TO SEARCH", w - 2), CYAN, max_width=w - 2)
            return
        item = self._selected_item()
        if item is None:
            return
        frame.text(1, 2, _fit(item.title.upper(), w - 2), WHITE, max_width=w - 2)
        frame.text(1, 3, _fit(f"{self.selected + 1}/{len(self.items)} · {item.channel}", w - 2), SKY, max_width=w - 2)
        if h >= 6:
            frame.text(1, h - 1, _fit("ENTER PLAY  ESC BACK", w - 2), CYAN, max_width=w - 2)


def draw_config_input(
    frame: Any,
    label: str,
    value: str,
    *,
    masked: bool = True,
    ascii_only: bool = False,
) -> None:
    """Draw a private configuration input overlay in the Midnight theme."""
    w, h = frame.w, frame.h
    if w < 30 or h < 8:
        return
    box_w = min(60, max(28, w - 6))
    box_h = 7
    x = max(0, (w - box_w) // 2)
    y = max(0, (h - box_h) // 2)
    frame.fill(x, y, box_w, box_h, " ", DEFAULT)
    frame.box(x, y, box_w, box_h, YELLOW, double=False)
    inner = max(8, box_w - 4)
    frame.text(x + 2, y + 1, _fit(label.upper(), inner), YELLOW, max_width=inner)
    shown = ("*" * len(str(value or ""))) if masked else str(value or "")
    frame.text(x + 2, y + 3, _fit(shown + "_", inner), WHITE, max_width=inner)
    frame.text(x + 2, y + 4, _fit("BLANK ENTER CANCELS - STORED PRIVATELY 0600", inner), SKY, max_width=inner)
    hint = "TYPE VALUE  ENTER SAVE  ESC CANCEL"
    if ascii_only:
        hint = hint.replace("·", ".")
    frame.text(x + 2, y + box_h - 2, _fit(hint, inner), CYAN, max_width=inner)


__all__ = ["TABS", "TAB_KEYS", "YouTubeApp", "draw_config_input"]

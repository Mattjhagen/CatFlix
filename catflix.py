#!/usr/bin/env python3
"""MattFlix: terminal entertainment for cats.

Run ``python3 catflix.py`` for the animated logo and retro TV channel menu, or
``python3 catflix.py --cat-mode`` for an unattended, text-free show.
"""

from __future__ import annotations

import argparse
import curses
import fcntl
import json
import locale
import math
import os
import random
import re
import shutil
import sys
import tempfile
import textwrap
import time
from collections import deque
from typing import Any, Deque, Dict, List, Optional, Sequence, Tuple

# Make imports work when this file is started through a symlink on PATH.
_ROOT = os.path.dirname(os.path.realpath(__file__))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from battery import (
    BatteryMonitor,
    BatteryNotification,
    BatterySnapshot,
    battery_diagnostics_lines,
    battery_indicator_texts,
)
from news import NewsService, format_published, sanitize_text, youtube_links as news_youtube_links
from schedule import (
    Program,
    SLOT_SECONDS,
    build_guide_schedule,
    current_program,
    format_slot_time,
    program_status_text,
    station_id,
)
from spotlight import (
    DEFAULT_DOUBLE_CLICK_MS,
    SPOTLIGHT_DOUBLE_CLICK_MAX_MS,
    SPOTLIGHT_DOUBLE_CLICK_MIN_MS,
    SpotlightInput,
    spotlight_diagnostics_lines,
)
from channels.customer_info import draw_info_preview
from channels.dailybrief import draw_briefing_preview
from home import (
    HOME_APPS,
    HOME_APPS_BY_KEY,
    STARTUP_LABELS,
    STARTUP_OPTIONS,
    draw_home,
    draw_home_settings,
)
from ambient import AMBIENT_KEYS as ALL_AMBIENT_KEYS, SCENE_DRAWERS as AMBIENT_SCENE_DRAWERS, draw_ambient_preview
from channels.fireplace247 import draw_fireplace247_preview
from live_sources import LIVE_CHANNEL_META_BY_KEY
from live_video import draw_live_preview
from cinema import (
    CINEMA_ACTIVE_KEYS,
    CINEMA_CHANNEL_META_BY_KEY,
    VIRTUAL_ACTIVE_KEYS,
    CinemaService,
    CinemaScheduleProvider,
    CombinedScheduleProvider,
)
from cinema_browser import CinemaBrowser
from on_screen_keyboard import OnScreenKeyboard
from brand_compat import apply_env_compat, env_value
from app_settings import (
    AppSettingsStore,
    SETTING_ROWS,
    cycle_setting,
    format_setting,
    verified_skip_markers,
)
from display_geometry import (
    DISPLAY_CELL_SIZE_OPTIONS,
    DISPLAY_GEOMETRY_MODES,
    DisplayGeometry,
    detect_geometry,
    format_geometry,
    geometry_report,
    normalize_cell_size,
    normalize_geometry_mode,
)
from up_next import UpNextController
from metadata_review import MetadataReviewScreen, MetadataReviewService
from remotes import RemoteManager
from remote_wizard import RemoteWizardScreen
from discover import DiscoverEngine
from discover_screen import DiscoverScreen
from acquisition import AcquisitionQueue
from casting import CastManager, DESTINATION_LABELS, DESTINATION_MODE, LOCAL_DESTINATIONS, capability_for
from cast_screen import CastScreen
from media_detail import MediaDetail
from metadata import MetadataService
from aviation import AVIATION_YOUTUBE_STREAMS_URL
from youtube_app import YouTubeApp, draw_config_input
from youtube_official import parse_youtube_target, youtube_search_url, resolve_youtube_playback_url
from youtube_service import YouTubeService
from playback import (
    DEFAULT_PLAYBACK_MODE,
    MpvHost,
    PLAYBACK_DESCRIPTIONS,
    PLAYBACK_LABELS,
    PLAYBACK_MODES,
    PlaybackMedia,
    PlaybackResult,
    PlaybackSession,
    SshfsMount,
    detect_all_players,
    detect_player,
    draw_playback_chooser,
    is_native_mode,
    live_media_for_channel,
    normalize_playback_mode,
    valid_playback_mode,
)
from channels.bible_stories import EPISODES as BIBLE_EPISODES
from channels.classics import EPISODES as CLASSICS_EPISODES
from channels import (
    ALL_KEYS,
    CHANNELS,
    LIVE_KEYS,
    MENU_ITEMS,
    SCRIPTED_KEYS,
    SHUFFLE_INFO,
    SHUFFLE_KEYS,
    TUNABLE_CHANNELS,
    TUNABLE_KEYS,
    UTILITY_CHANNELS,
    UTILITY_KEYS,
    VULNWATCH_INFO,
    channel_info,
    create_channel,
    disabled_channel_keys,
    guide_items,
    is_channel_enabled,
    is_channel_registered,
    manual_channel_keys,
    normalize_channel,
    ambient_channel_keys,
)
from channel_entry import (
    BACKSPACE_KEYS,
    ENTER_KEYS,
    MAX_CHANNEL_DIGITS,
    channel_entry_timeout,
    channel_name_for,
    decode_keypad_sequence,
    draw_channel_entry_overlay,
    normalize_key_event,
    resolve_channel_number,
)
from engine import (
    BaseChannel,
    CursesRenderer,
    Frame,
    FramePacer,
    HeadlessRenderer,
    LASER_COLORS,
    ShowController,
    Viewport,
    display_width,
    terminal_winsize,
    BLUE,
    BROWN,
    CYAN,
    DEFAULT,
    DIM,
    GREEN,
    MAGENTA,
    NAVY,
    NAVY_CYAN,
    NAVY_DIM,
    NAVY_GOLD,
    NAVY_RED,
    GUIDE,
    GUIDE_GOLD,
    GUIDE_CYAN,
    GUIDE_DIM,
    GUIDE_RED,
    ORANGE,
    PINK,
    RED,
    SELECT_BAR,
    SKY,
    WHITE,
    YELLOW,
)
from story import draw_story_preview
from vulnwatch import INTERACTIVE_REQUEST_EXIT_CODE, ReadOnlyVulnWatchFeed, VulnWatchSnapshot, feed_from_args
from sprites import (
    draw_beetle,
    draw_bird,
    draw_butterfly,
    draw_cat,
    draw_fish,
    draw_mouse,
    draw_spider,
)

apply_env_compat()

VERSION = "2.6.0"
DEFAULT_CAT_MODE_MINUTES = 15.0
SPEED_MIN = 0.25
SPEED_MAX = 4.0
SPEED_STEP = 0.25
DIGIT_TIMEOUT = 0.75  # seconds to wait for the second digit of CH 10-18 and 97-99

# Home / startup preferences.  The owner can start on the Home launcher, the
# full program guide, or the last watched channel.
STARTUP_SCREENS: Tuple[str, ...] = ("home", "guide", "last")
DEFAULT_STARTUP_SCREEN = "home"

# Program guide categories reachable from Home and the C key.
GUIDE_CATEGORY_ORDER: Tuple[Optional[str], ...] = (None, "live", "movies", "story", "utility", "ambient")
GUIDE_CATEGORY_TITLES: Dict[str, str] = {
    "ambient": "AMBIENT GUIDE",
    "live": "LIVE TV GUIDE",
    "movies": "MOVIE GUIDE",
    "story": "BIBLE & CLASSICS",
    "utility": "MY DAY",
    "aviation": "AVIATION GUIDE",
}
GUIDE_CATEGORY_SHORT: Dict[str, str] = {
    "ambient": "AMBIENT",
    "live": "LIVE TV",
    "movies": "MOVIES",
    "story": "STORIES",
    "utility": "MY DAY",
    "aviation": "AVIATION",
}
GUIDE_CATEGORY_LABELS: Dict[str, str] = {
    "ambient": "Ambient",
    "live": "Live TV",
    "movies": "Movies",
    "story": "Bible & Classics",
    "utility": "My Day",
    "aviation": "Aviation",
}

# Performance profiles.  Explicit --fps always takes precedence over a profile.
PERFORMANCE_MODES: Dict[str, int] = {"eco": 12, "balanced": 20, "smooth": 30}
PERFORMANCE_ORDER: Tuple[str, ...] = ("eco", "balanced", "smooth")
DEFAULT_PERFORMANCE_MODE = "eco"


def state_file() -> str:
    override = os.environ.get("CATFLIX_STATE_FILE")
    if override:
        return override
    return os.path.join(os.path.expanduser("~"), ".config", "catflix", "state.json")


def instance_lock_path() -> str:
    """Return the per-user single-instance lock path."""
    override = (os.environ.get("CATFLIX_INSTANCE_LOCK_FILE") or "").strip()
    if override:
        return os.path.abspath(os.path.expanduser(override))
    runtime = (os.environ.get("XDG_RUNTIME_DIR") or "").strip()
    base = runtime if runtime and os.path.isdir(runtime) else tempfile.gettempdir()
    return os.path.join(base, f"catflix-mattflix-{os.getuid()}.lock")


def acquire_instance_lock(path: Optional[str] = None) -> Optional[int]:
    """Return a held exclusive lock fd, or None if another MattFlix is running."""
    target = path or instance_lock_path()
    parent = os.path.dirname(os.path.abspath(target))
    try:
        if parent:
            os.makedirs(parent, exist_ok=True)
        fd = os.open(target, os.O_CREAT | os.O_RDWR, 0o600)
    except OSError:
        return None
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except (BlockingIOError, OSError):
        try:
            os.close(fd)
        except OSError:
            pass
        return None
    try:
        os.ftruncate(fd, 0)
        os.write(fd, f"{os.getpid()}\n".encode("ascii"))
    except OSError:
        pass
    return fd


def release_instance_lock(fd: Optional[int]) -> None:
    if fd is None:
        return
    try:
        fcntl.flock(fd, fcntl.LOCK_UN)
    except OSError:
        pass
    try:
        os.close(fd)
    except OSError:
        pass


def load_ui_state() -> Dict[str, str]:
    """Load the small integration state file (never credentials or secrets)."""
    path = state_file()
    try:
        with open(path, "r", encoding="utf-8") as handle:
            raw = json.load(handle)
    except (OSError, ValueError, TypeError):
        return {}
    if not isinstance(raw, dict):
        return {}
    state: Dict[str, str] = {}
    channel = raw.get("last_channel")
    if isinstance(channel, str) and normalize_channel(channel) in TUNABLE_KEYS:
        state["last_channel"] = normalize_channel(channel) or "mice"
    guide_key = raw.get("last_guide_key")
    if isinstance(guide_key, str):
        guide_key = guide_key.strip().lower()
        if guide_key == "vulnwatch" or normalize_channel(guide_key) in TUNABLE_KEYS:
            state["last_guide_key"] = "vulnwatch" if guide_key == "vulnwatch" else (normalize_channel(guide_key) or guide_key)
    startup = raw.get("startup_screen")
    if isinstance(startup, str) and startup.strip().lower() in STARTUP_SCREENS:
        state["startup_screen"] = startup.strip().lower()
    playback_mode = raw.get("playback_mode")
    if isinstance(playback_mode, str) and valid_playback_mode(playback_mode):
        state["playback_mode"] = normalize_playback_mode(playback_mode)
    previous = raw.get("previous_channel")
    if isinstance(previous, str) and normalize_channel(previous) in TUNABLE_KEYS:
        state["previous_channel"] = normalize_channel(previous) or ""
    return state


def save_ui_state(state: Dict[str, str], path: Optional[str] = None) -> None:
    """Atomically save the small state file, ignoring read-only homes."""
    target = path or state_file()
    clean: Dict[str, str] = {}
    channel = state.get("last_channel")
    if channel in TUNABLE_KEYS:
        clean["last_channel"] = channel
    guide_key = state.get("last_guide_key")
    if guide_key == "vulnwatch" or guide_key in TUNABLE_KEYS:
        clean["last_guide_key"] = guide_key
    startup = state.get("startup_screen")
    if isinstance(startup, str) and startup in STARTUP_SCREENS:
        clean["startup_screen"] = startup
    playback_mode = state.get("playback_mode")
    if isinstance(playback_mode, str) and valid_playback_mode(playback_mode):
        clean["playback_mode"] = normalize_playback_mode(playback_mode)
    previous = state.get("previous_channel")
    if previous in TUNABLE_KEYS:
        clean["previous_channel"] = previous
    try:
        parent = os.path.dirname(os.path.abspath(target))
        if parent:
            os.makedirs(parent, exist_ok=True)
        tmp = target + ".tmp"
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(clean, handle, indent=2)
            handle.write("\n")
        os.replace(tmp, target)
    except OSError:
        pass


def resolve_performance(args: Any) -> Tuple[str, int]:
    """Return (profile_name, effective_fps). Explicit --fps wins."""
    if getattr(args, "eco", False):
        requested = "eco"
    else:
        requested = getattr(args, "mode", None) or DEFAULT_PERFORMANCE_MODE
    if requested not in PERFORMANCE_MODES:
        requested = DEFAULT_PERFORMANCE_MODE
    explicit = getattr(args, "fps", None)
    if explicit is not None:
        target = max(1, min(60, int(explicit)))
        profile = requested if target == PERFORMANCE_MODES[requested] else "custom"
        return profile, target
    return requested, PERFORMANCE_MODES[requested]


def next_performance(profile: str) -> Tuple[str, int]:
    """Cycle Eco -> Balanced -> Smooth -> Eco."""
    if profile in PERFORMANCE_ORDER:
        nxt = PERFORMANCE_ORDER[(PERFORMANCE_ORDER.index(profile) + 1) % len(PERFORMANCE_ORDER)]
    else:
        nxt = DEFAULT_PERFORMANCE_MODE
    return nxt, PERFORMANCE_MODES[nxt]


def performance_label(profile: str, fps: int) -> str:
    if profile in PERFORMANCE_MODES:
        return f"{profile.upper()} {fps}FPS"
    return f"CUSTOM {fps}FPS"
# Numbered channels (CH 01-18, CH 97-99) are followed by the non-numbered shuffle mode.
MENU_KEYS = [c["key"] for c in MENU_ITEMS]
SHUFFLE_INDEX = MENU_KEYS.index("shuffle")
MODE_LABELS: Dict[str, str] = {
    "mice": "PURR MODE ENABLED",
    "aquarium": "ZEN MODE ENABLED",
    "birds": "TWEET MODE ENABLED",
    "bugs": "BUZZ MODE ENABLED",
    "space": "COSMIC MODE ENABLED",
    "fireplace": "COZY MODE ENABLED",
    "fireplace247": "HEARTH MODE ENABLED",
    "laser": "LASER MODE ENABLED",
    "winter": "FROSTY MODE ENABLED",
    "city": "CITY MODE ENABLED",
    "rainforest": "JUNGLE MODE ENABLED",
    "deepsea": "ABYSS MODE ENABLED",
    "farm": "HARVEST MODE ENABLED",
    "maze": "CHEESE MODE ENABLED",
    "haunted": "SPOOKY MODE ENABLED",
    "dinosaur": "ROAR MODE ENABLED",
    "duckpond": "POND MODE ENABLED",
    "arcade": "ARCADE MODE ENABLED",
    "news": "NEWS MODE ENABLED",
    "dailybrief": "BRIEFING MODE ENABLED",
    "tasks": "TASK MODE ENABLED",
    "customerinfo": "INFO MODE ENABLED",
    "bible": "SCRIPTURE MODE ENABLED",
    "classics": "CLASSICS MODE ENABLED",
    "rainy_night": "AMBIENT MODE ENABLED",
    "old_library": "AMBIENT MODE ENABLED",
    "midnight_express": "AMBIENT MODE ENABLED",
    "mountain_retreat": "AMBIENT MODE ENABLED",
    "late_night_cafe": "AMBIENT MODE ENABLED",
    "lighthouse": "AMBIENT MODE ENABLED",
    "zen_garden": "AMBIENT MODE ENABLED",
    "northern_lights": "AMBIENT MODE ENABLED",
    "orbital_observatory": "AMBIENT MODE ENABLED",
    "back_to_2002": "AMBIENT MODE ENABLED",
    "quiet_sanctuary": "AMBIENT MODE ENABLED",
    "ocean_sunset": "AMBIENT MODE ENABLED",
    "capitol_live": "LIVE TV MODE ENABLED",
    "earth_from_space": "LIVE TV MODE ENABLED",
    "wildlife_live": "LIVE TV MODE ENABLED",
    "omaha_live": "LIVE TV MODE ENABLED",
    "cinema": "CINEMA MODE ENABLED",
    "shuffle": "SHUFFLE MODE ENABLED",
}
LIVE_LABELS: Dict[str, str] = {"fireplace": "Cozy Fireplace", "fireplace247": "Fireplace 24/7", "bible": "Bible Stories TV", "classics": "The Classics"}

LOGO_LINES: Tuple[str, ...] = (
    " ██████╗ █████╗ ████████╗███████╗██╗     ██╗██╗  ██╗",
    "██╔════╝██╔══██╗╚══██╔══╝██╔════╝██║     ██║╚██╗██╔╝",
    "██║     ███████║   ██║   █████╗  ██║     ██║ ╚███╔╝ ",
    "██║     ██╔══██║   ██║   ██╔══╝  ██║     ██║ ██╔██╗ ",
    "╚██████╗██║  ██║   ██║   ██║     ███████╗██║██╔╝ ██╗",
    " ╚═════╝╚═╝  ╚═╝   ╚═╝   ╚═╝     ╚══════╝╚═╝╚═╝  ╚═╝",
)
LOGO_WIDTH = max(len(line) for line in LOGO_LINES)
LOGO_SPLIT = 27


# ---------------------------------------------------------------------------
# Small drawing helpers
# ---------------------------------------------------------------------------


def _inner_text(frame: Frame, x_left: int, width: int, y: int, text: str, style: int) -> None:
    if width <= 0:
        return
    clean = str(text)
    while clean and display_width(clean) > width:
        clean = clean[:-1]
    x = x_left + max(0, (width - display_width(clean)) // 2)
    frame.text(x, y, clean, style, max_width=width - (x - x_left))


def _draw_title(frame: Frame, x_left: int, width: int, y: int, reveal: float = 1.0) -> None:
    parts = (("C A T", BLUE), ("  ", DEFAULT), ("F L I X", YELLOW))
    total = sum(display_width(t) for t, _ in parts)
    x = x_left + max(0, (width - total) // 2)
    remaining = int(round(len("C A T  F L I X") * max(0.0, min(1.0, reveal))))
    for text, style in parts:
        if remaining <= 0:
            break
        shown = text[:remaining]
        x = frame.text(x, y, shown, style, max_width=max(0, x_left + width - x))
        remaining -= len(text)
        x = x + max(0, len(text) - len(shown)) if len(shown) < len(text) else x


def _format_speed(speed: float) -> str:
    text = f"{speed:.2f}".rstrip("0")
    if text.endswith("."):
        text += "0"
    return text + "x"


def _format_clock(seconds: float) -> str:
    seconds = max(0, int(round(seconds)))
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


def _sync_size(stdscr: Any, renderer: CursesRenderer) -> bool:
    sync = getattr(renderer, "sync_size", None)
    if callable(sync):
        try:
            return bool(sync(stdscr))
        except curses.error:
            return False
    try:
        h, w = stdscr.getmaxyx()
    except curses.error:
        return False
    w, h = max(1, int(w)), max(1, int(h))
    if (w, h) != (renderer.w, renderer.h):
        renderer.resize(w, h)
        return True
    return False


# ---------------------------------------------------------------------------
# Animated startup logo
# ---------------------------------------------------------------------------


def _draw_mascot(frame: Frame, cx: int, y: int, t: float) -> None:
    """A wide-eyed MattFlix mascot that blinks and looks around."""
    if y < 0 or y + 3 >= frame.h:
        return
    blink = (t % 2.5) > 2.36
    look_phase = math.sin(t * 2.4)
    look = 1 if look_phase > 0.4 else (-1 if look_phase < -0.4 else 0)
    eye = "-" if blink else "o"
    gap = 3 + look
    rows = (
        " /\\_____/\\ ",
        "(  " + eye + " " * gap + eye + "  )",
        " \\   ^   / ",
        "  \\_____/  ",
    )
    for i, line in enumerate(rows):
        x0 = cx - len(line) // 2
        frame.text(x0, y + i, line, WHITE if i == 2 else BLUE, max_width=frame.w)
    ex1 = cx - len(rows[1]) // 2 + 3
    ex2 = ex1 + 1 + gap
    frame.put(ex1, y + 1, eye, YELLOW if not blink else SKY)
    frame.put(ex2, y + 1, eye, YELLOW if not blink else SKY)


def draw_logo(frame: Frame, t: float, total: float = 2.6, ascii_only: bool = False) -> None:
    """Draw one frame of the animated MattFlix startup logo."""
    frame.clear()
    vp = frame.viewport
    w, h = vp.width, vp.height
    rng_t = t

    # Sparse twinkling stars.
    bg_count = max(8, min(52, (w * h) // 70))
    for i in range(bg_count):
        x = (i * 41 + 7) % w
        y = (i * 23 + 5) % h
        if math.sin(rng_t * 1.7 + i * 1.31) > -0.35:
            frame.put(x, y, "·" if i % 5 else "✦", SKY if i % 3 else BLUE)

    prompt = "press any key to skip"
    if w >= LOGO_WIDTH + 2 and h >= 13:
        show_mascot = h >= 24 and w >= 60
        stack_h = (4 + 1 if show_mascot else 0) + len(LOGO_LINES)
        top_y = max(1, vp.center_y(stack_h))
        logo_y = top_y + 5 if show_mascot else top_y
        lx = vp.center_x(LOGO_WIDTH)

        if show_mascot:
            _draw_mascot(frame, w // 2, top_y, t)

        reveal_cols = int((LOGO_WIDTH + 2) * min(1.0, t / 0.75))
        for r, line in enumerate(LOGO_LINES):
            for c, ch in enumerate(line):
                if ch == " " or c >= reveal_cols:
                    continue
                if ascii_only:
                    style = BLUE if c < LOGO_SPLIT else YELLOW
                else:
                    if c < LOGO_SPLIT:
                        style = BLUE
                    elif c < LOGO_SPLIT + 7:
                        style = CYAN
                    else:
                        style = YELLOW
                frame.put(lx + c, logo_y + r, ch, style)

        tagline = "TERMINAL ENTERTAINMENT FOR CATS"
        tag_y = logo_y + len(LOGO_LINES) + 1
        if tag_y < h - 1:
            shown = int(max(0.0, min(1.0, (t - 0.35) / 0.65)) * len(tagline))
            if shown > 0:
                _inner_text(frame, 0, w, tag_y, tagline[:shown], CYAN)

        marquee_y = tag_y + 1
        if marquee_y < h - 2 and w >= 44:
            left = max(2, (w - 44) // 2)
            for mx in range(left, min(w - 2, left + 44), 2):
                frame.put(mx, marquee_y, "·", DIM)
            star_x = 4 + int((t * 17) % max(1, w - 8))
            frame.put(min(w - 2, star_x), marquee_y, "✦", YELLOW)

        if h >= 20 and t > 0.3:
            mouse_y = h - 5
            span = w + 32
            mouse_x = int(round(-15 + ((t - 0.3) / max(0.3, total - 0.3)) * span))
            if -12 <= mouse_x <= w + 2:
                draw_mouse(frame, mouse_x, mouse_y, 1, YELLOW, phase=t * 12.0, twitch=False)

        if h >= 13:
            frame.text_center(h - 2, prompt if w >= 26 else "any key: skip", SKY, max_width=w)
    elif w >= 16 and h >= 5:
        title = "C A T F L I X" if w >= 18 else "MATTFLIX"
        shown = max(1, int(min(1.0, t / 0.65) * len(title)))
        frame.text_center(h // 2 - 1, title[:shown], YELLOW)
        if h >= 7:
            sub = "for curious cats"
            frame.text_center(h // 2, sub[: max(1, int(min(1.0, t / 0.7) * len(sub)))], CYAN)
        if h >= 9:
            tag = "terminal fun for cats"
            frame.text_center(h // 2 + 2, tag[: max(1, int(min(1.0, t / 0.7) * len(tag)))], WHITE)
        if h >= 10:
            frame.text_center(h - 2, prompt[: max(0, w - 2)], SKY)
    else:
        title = "MATTFLIX"[: max(1, min(w, 7))]
        shown = max(1, int(min(1.0, t / 0.5) * len(title)))
        frame.text(max(0, (w - len(title)) // 2), max(0, h // 2), title[:shown], YELLOW, max_width=w)


def show_startup(stdscr: Any, renderer: CursesRenderer, fps: float = 30.0, duration: float = 2.6) -> None:
    """Play the animated logo.  Any key skips it."""
    start = time.monotonic()
    pacer = FramePacer(max(1.0, min(60.0, float(fps))))
    while True:
        now = time.monotonic()
        elapsed = now - start
        if elapsed >= duration:
            break
        _sync_size(stdscr, renderer)
        while True:
            key = stdscr.getch()
            if key == -1:
                break
            if key == curses.KEY_RESIZE:
                _sync_size(stdscr, renderer)
                continue
            if key == 3:
                raise KeyboardInterrupt
            break
        else:
            key = -1
        if key not in (-1, curses.KEY_RESIZE):
            break
        frame = renderer.frame
        frame.clear()
        draw_logo(frame, elapsed, duration, frame.ascii_only)
        renderer.present(frame)
        pacer.wait()


# ---------------------------------------------------------------------------
# Retro TV channel menu
# ---------------------------------------------------------------------------


def _draw_preview(
    frame: Frame,
    key: str,
    px: int,
    py: int,
    t: float,
    *,
    vulnwatch_status: str = "",
    news_snapshot: Optional[Dict[str, Any]] = None,
) -> None:
    """A small animated scene preview for the selected channel."""
    if key in LIVE_CHANNEL_META_BY_KEY:
        # Lightweight status preview only: never start a decoder or FFmpeg.
        info = LIVE_CHANNEL_META_BY_KEY[key]
        draw_live_preview(
            frame, key, info.get("number", ""), info.get("name", key), info.get("station", "LIVE"),
            px, py, 27, 5, t, ascii_only=frame.ascii_only, kind="live",
        )
        return
    if key in CINEMA_ACTIVE_KEYS:
        info = CINEMA_CHANNEL_META_BY_KEY.get(key, {})
        draw_live_preview(
            frame, key, info.get("number", ""), info.get("name", key), info.get("station", "CINE"),
            px, py, 27, 5, t, ascii_only=frame.ascii_only, kind="cinema",
        )
        return
    if key == "mice":
        facing = 1 if int(t * 0.65) % 2 == 0 else -1
        draw_mouse(frame, px + 2 + int(round(2 * math.sin(t * 1.8))), py + 1, facing, YELLOW, t * 12.0)
        frame.text(px + 19, py + 1, " __ ", YELLOW)
        frame.text(px + 18, py + 2, "/o \\", YELLOW)
        frame.text(px + 18, py + 3, "\\__/", ORANGE)
        frame.put(px + 26, py, "·", SKY)
    elif key == "birds":
        draw_bird(frame, px + 3, py, 1, CYAN, t * 10.0, perched=False)
        frame.put(px + 20, py + 2, "~", WHITE)
        frame.put(px + 21, py + 3, "~", SKY)
        frame.put(px + 18, py + 4, "~", WHITE)
        frame.text(px + 24, py + 4, "--", BROWN)
        frame.put(px + 1, py + 1, "·", SKY)
    elif key == "aquarium":
        facing = 1 if int(t * 0.45) % 2 == 0 else -1
        fx = px + (3 if facing > 0 else 15) + int(round(3 * math.sin(t * 1.3)))
        draw_fish(frame, fx, py + 1, facing, YELLOW, t * 8.0)
        for k in range(3):
            by = py + 4 - int((t * 3.2 + k * 1.7) % 5)
            frame.put(px + 23 + k * 2, by, "o" if k % 2 else "°", CYAN if k % 2 else SKY)
        frame.put(px + 1, py + 4, "(", GREEN)
        frame.put(px + 1, py + 3, ")", GREEN)
        frame.put(px + 2, py + 2, "·", GREEN)
    elif key == "bugs":
        draw_butterfly(frame, px + 1 + int(round(3 * math.sin(t * 2.1))), py, PINK, t * 12.0)
        draw_beetle(frame, px + 14, py + 3, YELLOW, t * 9.0, 1)
        fly_x = px + 25 + int(round(2 * math.sin(t * 3.1)))
        fly_y = py + 1 + int(round(1.5 * math.sin(t * 2.3)))
        frame.put(fly_x, fly_y, "•", WHITE)
        frame.put(fly_x - 2, fly_y + 1, "·", SKY)
    elif key == "laser":
        lx = px + 4 + int(round((0.5 + 0.5 * math.sin(t * 1.25)) * 15))
        ly = py + 2 + int(round(math.sin(t * 1.9)))
        for k in range(1, 5):
            frame.put(lx - k * 2, py + 2, "·", DIM if k > 2 else SKY)
        for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0)):
            frame.put(lx + dx, ly + dy, "·", YELLOW)
        frame.put(lx, ly, "●", YELLOW)
    elif key == "winter":
        frame.put(px + 1, py + 1, "❄", WHITE)
        frame.put(px + 24, py, "*", SKY)
        frame.put(px + 20, py + 4, "+", WHITE)
        frame.put(px + 5, py + 4, "*", SKY)
        draw_mouse(frame, px + 8, py + 2, 1, WHITE, t * 10.0, twitch=(int(t * 1.5) % 4 == 0), santa=True)
        frame.text(px + 21, py + 2, "/\\", GREEN)
        frame.text(px + 20, py + 3, "/  \\", GREEN)
        frame.text(px + 19, py + 4, "/____\\", GREEN)
        frame.put(px + 22, py + 1, "*", WHITE)
    elif key == "fireplace247":
        draw_fireplace247_preview(frame, px, py, 27, 5, t, ascii_only=frame.ascii_only)
    elif key in ("bible", "classics"):
        episodes = BIBLE_EPISODES if key == "bible" else CLASSICS_EPISODES
        draw_story_preview(frame, key, px, py, 27, 5, t, ascii_only=frame.ascii_only, episodes=episodes)
    elif key in AMBIENT_SCENE_DRAWERS:
        draw_ambient_preview(frame, key, px, py, 27, 5, t, ascii_only=frame.ascii_only)
    elif key == "fireplace":
        # Cozy cabin hearth: stone fireplace, mantel, flames, window, cat.
        frame.text(px + 2, py, " .------.  .---. ", BROWN)
        frame.text(px + 2, py + 1, " |######|  | * | ", BROWN)
        frame.text(px + 2, py + 2, " |##▒▒##|  |___| ", BROWN)
        frame.text(px + 2, py + 3, " |▒█▲▲█▒|  o===o ", RED)
        frame.text(px + 3, py + 4, "  ▒█▲█▒   ( o.o) ", ORANGE)
        flick = int(t * 1.6) % 2 == 0
        frame.put(px + 6, py + 4, "▲" if flick else "█", YELLOW)
        frame.put(px + 8, py + 3, "▲" if not flick else "█", ORANGE)
        flake = int(t * 2.0) % 3
        frame.put(px + 14, py + 1 + flake, "·", WHITE)
        frame.put(px + 15, py + 2 - (flake % 2), "·", SKY)
    elif key == "city":
        draw_cat(frame, px + 9, py + 4, 1, YELLOW, "walk", int(t * 7.0) % 2)
        draw_mouse(frame, px + 17, py + 2, -1, WHITE, t * 12.0)
        frame.put(px + 1, py + 4, "·", DIM)
        frame.put(px + 26, py + 1, "·", SKY)
    elif key == "rainforest":
        frame.text(px + 1, py, "  /\\  /\\  ", GREEN)
        frame.text(px + 1, py + 1, " /  \\/  \\ ", GREEN)
        frame.text(px + 2, py + 2, " |~|~|~| ", DIM)
        px2 = px + 12 + int(round(3 * math.sin(t * 1.7)))
        frame.put(px2, py + 1, "o", YELLOW)
        frame.put(px2 + 2, py + 1, ">", RED)
        for k in range(3):
            frame.put(px + 20 + k * 2, py + int((t * 9 + k * 1.7) % 5), "/", SKY)
        frame.put(px + 2 + int(round(3 * math.sin(t * 1.3))), py + 4, "o", PINK)
        frame.text(px + 9, py + 4, "(___) ", GREEN)
    elif key == "deepsea":
        jx = px + 4 + int(round(2 * math.sin(t * 0.9)))
        frame.text(jx, py, " ___ ", CYAN)
        frame.text(jx, py + 1, "(o o)", MAGENTA)
        frame.text(jx, py + 2, "\\___/", MAGENTA)
        for k in range(3):
            frame.put(jx + 1 + k * 2, py + 3 + (int(t * 4 + k) % 2), "|", SKY)
        frame.text(px + 16, py + 1, "<>< ", YELLOW)
        for k in range(3):
            frame.put(px + 24, py + 4 - int((t * 4 + k * 1.5) % 5), "o", WHITE)
    elif key == "farm":
        frame.text(px + 1, py + 1, " /\\ ", WHITE)
        frame.text(px + 1, py + 2, "/__\\", RED)
        frame.text(px + 1, py + 3, "|[]|", RED)
        frame.text(px + 9 + int(round(3 * math.sin(t * 2))), py + 3, ">(o)", WHITE)
        tx = px + 17 + int(round(4 * math.sin(t * 1.2)))
        frame.text(tx, py + 2, "___ ", GREEN)
        frame.text(tx - 1, py + 3, "/_\\ ", GREEN)
        frame.put(px + 24, py + 4, "O", YELLOW)
        frame.put(px + 25, py + 4, "O", YELLOW)
    elif key == "maze":
        for r in range(4):
            line = "".join("#" if ((r * 5 + c * 3 + int(t * 0.8)) % 7 in (0, 1, 3)) else " " for c in range(9))
            frame.text(px + 3, py + r, line, BLUE if r % 2 else DIM)
        frame.text(px + 3 + int(round(2 + 2 * math.sin(t * 1.6))), py + 1, "o>", WHITE)
        frame.text(px + 11, py + 2, "◆", YELLOW)
        frame.put(px + 17, py + 1, "~", SKY)
    elif key == "haunted":
        moon_y = py + (1 if int(t * 1.5) % 2 else 0)
        frame.put(px + 22, moon_y, "(", WHITE)
        frame.put(px + 23, moon_y + 1, ")", WHITE)
        ghost_x = px + 12 + int(round(2 * math.sin(t * 1.2)))
        ghost_y = py + 1 + (1 if int(t * 1.5) % 2 else 0)
        frame.text(ghost_x, ghost_y, " /\\/\\ ", PINK)
        frame.text(ghost_x, ghost_y + 1, " (o o)", WHITE)
        frame.text(ghost_x + 1, ghost_y + 2, " ~~~ ", SKY)
        frame.text(px + 2, py + 2, "  /\\  ", BLUE)
        frame.text(px + 1, py + 3, " /  \\ ", BLUE)
        frame.text(px + 1, py + 4, "/____\\", DIM)
        fog_x = px + 17 + int(round(2 * math.sin(t * 0.8)))
        frame.text(fog_x, py + 4, "~~~", DIM)
    elif key == "dinosaur":
        frame.text(px + 1, py, "  /\\  ", DIM)
        frame.text(px + 1, py + 1, " /  \\ ", BROWN)
        frame.text(px + 1, py + 2, "/__▲_\\", BROWN)
        frame.put(px + 3, py + 1, "▲", RED)
        frame.put(px + 2, py + 3, "·", ORANGE)
        dx = int(round(3 * math.sin(t * 1.0)))
        frame.text(px + 11 + dx, py + 1, " ____", GREEN)
        frame.text(px + 10 + dx, py + 2, "/ o  \\_", GREEN)
        frame.text(px + 10 + dx, py + 3, "|__|__|", GREEN)
        frame.put(px + 23, py + 1, "v", CYAN)
    elif key == "duckpond":
        dx = px + 3 + int(round(3 * math.sin(t * 1.1)))
        frame.text(dx, py + 1, " _/o\\_ ", YELLOW)
        frame.text(dx, py + 2, "(___  >", YELLOW)
        frame.text(dx - 2, py + 3, " ~ ~ ~ ", SKY)
        frame.text(px + 16, py + 3, "(___) ", GREEN)
        frame.put(px + 24 + int(round(2 * math.sin(t * 2))), py + 1, "o", CYAN)
        frame.put(px + 26 + int(round(2 * math.sin(t * 2))), py + 1, "~", CYAN)
        frame.put(px + 18, py, "*", PINK)
    elif key == "arcade":
        hx = px + 8 + int(round(5 * math.sin(t * 1.8)))
        frame.text(hx, py + 2, "/\\_/\\", YELLOW)
        frame.text(hx, py + 3, "(o.o)", YELLOW)
        frame.put(px + 4 + int((t * 7) % 18), py + int((t * 11) % 3), "★", CYAN)
        frame.put(px + 2 + int((t * 5) % 16), py + 1, "◆", PINK)
        frame.put(px + 20, py + 1, "·", SKY)
        frame.put(px + 22, py + 3, "+", MAGENTA)
    elif key == "dailybrief":
        draw_briefing_preview(frame, px, py, 27, 5, t, ascii_only=frame.ascii_only)
    elif key == "tasks":
        frame.text(px + 1, py, " /\\_/\\", YELLOW)
        frame.text(px + 1, py + 1, "( o.o )" if int(t * 2) % 4 else "( -.- )", WHITE)
        frame.text(px + 1, py + 2, " > ^ <", YELLOW)
        frame.text(px + 11, py, "[x] DONE", GREEN)
        frame.text(px + 11, py + 1, "[ ] NEXT", WHITE)
        frame.text(px + 11, py + 2, "[ ] LATER", SKY)
        frame.put(px + 24, py + 4, "·", SKY)
    elif key == "space":
        frame.put(px + 3, py + 1, "✦", WHITE)
        frame.put(px + 9, py, "·", SKY)
        frame.put(px + 19, py + 2, "·", SKY)
        frame.text(px + 11, py, "_____", CYAN)
        frame.text(px + 10, py + 1, "/ O o \\", YELLOW)
        frame.put(px + 14, py + 2, "·", CYAN)
        frame.put(px + 4 + int(round(2 * math.sin(t * 1.6))), py + 3, "o", WHITE)
        frame.text(px + 3, py + 3, "( _ )", BLUE)
        frame.put(px + 22 + int(round(2 * math.sin(t * 2.2))), py + 1, "o", YELLOW)
    elif key == "news":
        snap = news_snapshot or {}
        items = snap.get("items") or []
        frame.text(px + 1, py, "MATTFLIX NEWS NETWORK", YELLOW)
        frame.text(px + 1, py + 1, "WALTER", CYAN)
        frame.text(px + 14, py + 1, "KATIE", CYAN)
        if px + 1 < frame.w:
            frame.text(px + 1, py + 2, "(o.o)", YELLOW)
            frame.text(px + 14, py + 2, "(o.o)", SKY)
        headline = ""
        if items:
            headline = sanitize_text(items[0].get("title", ""), 100)
            tag = "STALE NEWS: " if snap.get("stale") else "LIVE NEWS: "
            text_line = tag + headline
        else:
            text_line = str(snap.get("status_text") or "LOADING NEWS") + " — MATTFLIX NEWS NETWORK"
        scroll = int(t * 9) % max(1, len(text_line) + 4)
        line = (text_line + "   " + text_line)[scroll: scroll + 34]
        if not line:
            line = text_line
        frame.text(px, py + 4, line, WHITE)
    elif key == "customerinfo":
        draw_info_preview(frame, px, py, 27, 5, t, ascii_only=frame.ascii_only)
    elif key == "vulnwatch":
        # Read-only preview only.  It never opens SSH, forwards input, starts
        # monitoring, or runs a second VulnWatch session.
        snap = ReadOnlyVulnWatchFeed(capture_enabled=False, status_text=vulnwatch_status).snapshot()
        blink = int(t * 2.0) % 2 == 0
        frame.put(px + 1, py, "●" if blink else "○", GREEN if blink else DIM)
        frame.text(px + 3, py, "CH 00 VULNWATCH", GREEN)
        frame.text(px + 4, py + 1, "/##\\", GREEN)
        frame.text(px + 3, py + 2, "|####|", GREEN)
        frame.text(px + 4, py + 3, "\\##/", GREEN)
        frame.text(px + 1, py + 4, sanitize_text(snap.connection_text + " | " + snap.freshness_text, 80), WHITE)


def _draw_knob(frame: Frame, x: int, y: int, marker: str, style: int = YELLOW) -> None:
    frame.text(x, y, " .-. ", CYAN)
    frame.text(x, y + 1, "( " + marker + " )", style)
    frame.text(x, y + 2, " `-' ", CYAN)


def _draw_tv_menu(frame: Frame, selected: int, t: float) -> None:
    vp = frame.viewport
    w, h = vp.width, vp.height
    antenna = h >= 24
    th = max(1, min(25, (h - 4) if antenna else (h - 2)))
    tw = max(10, min(90, w - 4))
    x = vp.center_x(tw)
    y = max(0, vp.center_y(th) + (1 if antenna and vp.center_y(th) + 1 + th < h else 0))
    x, y, tw, th = vp.clamp_rect(x, y, tw, th)

    # Rabbit-ear antenna and its little red light.
    if antenna and y >= 2:
        cx = x + tw // 2
        frame.text(cx - 9, y - 2, "\\       /", CYAN)
        frame.text(cx - 5, y - 1, "\\     /", SKY)
        frame.put(cx, y - 1, "●", RED)
        if y >= 3:
            frame.put(cx - 11, y - 3, "·", SKY)
            frame.put(cx + 11, y - 3, "·", SKY)

    # Cabinet, screen bezel, and feet.  Clear the inside so backdrop stars
    # do not show through the controls or channel names.
    frame.box(x, y, tw, th, BLUE, double=True)
    frame.fill(x + 1, y + 1, tw - 2, th - 2, " ", DEFAULT)
    sx, sy = x + 2, y + 2
    sw, sh = tw - 11, th - 4
    frame.box(sx, sy, sw, sh, CYAN, double=False)
    frame.fill(sx + 1, sy + 1, sw - 2, sh - 2, " ", DEFAULT)
    if y + th < h:
        for fx in (x + 4, x + tw - 8):
            frame.text(fx, y + th, "▄▄▄", BLUE)

    ix, iy = sx + 1, sy + 1
    iw, ih = sw - 2, sh - 2
    if iw < 30 or ih < 10:
        _draw_compact_menu(frame, selected, t)
        return
    split = max(20, int(iw * 0.54))
    lw = split - 2
    rx = ix + split + 2
    rw = iw - split - 2
    info = MENU_ITEMS[selected]
    preview_key = SCRIPTED_KEYS[int(t / 1.6) % len(SCRIPTED_KEYS)] if info["key"] == "shuffle" else info["key"]

    # Screen header and moving marquee.
    _draw_title(frame, ix, iw, iy)
    for mx in range(ix + 2, ix + iw - 2):
        frame.put(mx, iy + 1, "·", DIM)
    star_x = ix + 3 + int((t * 11) % max(1, iw - 6))
    frame.put(star_x, iy + 1, "✦", YELLOW)
    frame.put(ix + iw - 3 - ((star_x - ix) % max(1, iw - 6)), iy + 1, "✦", WHITE)
    frame.vline(ix + split + 1, iy + 2, iy + ih - 2, "│", SKY)

    # Left side: current channel information.
    frame.text(ix + 2, iy + 2, "CHANNEL" if info["key"] != "shuffle" else "SHUFFLE MODE", SKY, max_width=lw)
    label_x = ix + 2
    badge = "[" + (info["number"] if info["number"] else "S") + "]"
    label_x = frame.text(label_x, iy + 3, badge, YELLOW)
    label_x = frame.text(label_x + 1, iy + 3, info["name"].upper(), WHITE, max_width=max(0, ix + split - 1 - label_x))
    tag_lines = textwrap.wrap(info["tagline"], width=max(10, lw))[:2]
    for i, line in enumerate(tag_lines):
        frame.text(ix + 2, iy + 4 + i, line, SKY, max_width=lw)
    prev_top = iy + max(7, ih - 6)
    _draw_preview(frame, preview_key, ix + 3, prev_top, t)

    # Right side: every channel choice.
    frame.text(rx, iy + 2, "CHANNELS", SKY, max_width=rw)
    list_top = iy + 3
    list_rows = max(1, (iy + ih - 1) - list_top)
    total = len(MENU_ITEMS)
    start = 0 if total <= list_rows else max(0, min(total - list_rows, selected - list_rows // 2))
    for row_i in range(list_rows):
        idx = start + row_i
        if idx >= total:
            break
        item = MENU_ITEMS[idx]
        row = list_top + row_i
        is_selected = idx == selected
        marker = "►" if is_selected else " "
        name_style = YELLOW if is_selected else WHITE
        num_style = YELLOW if is_selected else CYAN
        frame.text(rx, row, marker, YELLOW)
        num_text = item["number"] if item["number"] else "S"
        frame.text(rx + 2, row, num_text.rjust(2), num_style, max_width=2)
        name_x = rx + 5
        frame.text(name_x, row, item["name"].upper(), name_style, max_width=max(0, rx + rw - name_x))
    if start > 0:
        frame.put(rx + rw - 1, list_top, "▲", YELLOW)
    if start + list_rows < total:
        frame.put(rx + rw - 1, list_top + list_rows - 1, "▼", YELLOW)

    hint = "↑↓ BROWSE  1-18/97-99 CH  S SHUF  ENTER WATCH  Q QUIT"
    _inner_text(frame, ix, iw, iy + ih - 1, hint, SKY)

    # Right control panel: knobs, VU meter, and power light.
    panel_x = sx + sw + 2
    knob_col = panel_x + 1
    frame.text(panel_x + 2, y + 2, "TV", CYAN)
    frame.text(panel_x + 2, y + 3, "CH", SKY)
    knob_markers = ("/", "-", "\\", "-")
    _draw_knob(frame, knob_col, y + 4, knob_markers[selected % 4], YELLOW)
    frame.text(panel_x + 2, y + 8, "VU", SKY)
    for bar in range(4):
        level = 0.25 + 0.75 * abs(math.sin(t * 3.1 + bar * 0.9 + selected * 0.6))
        cells = 1 + int(level * 3.0)
        for row in range(4):
            lit = (4 - row) <= cells
            for col in range(4):
                if lit and col < 3 + (1 if level > 0.82 else 0) - (1 if col == 3 and bar % 2 else 0):
                    style = YELLOW if row == 0 else (WHITE if col >= 2 else CYAN)
                    frame.put(panel_x + 1 + col, y + 9 + row, "█", style)
                else:
                    frame.put(panel_x + 1 + col, y + 9 + row, "·", DIM)
    power_y = y + th - 4
    if power_y > y + 12:
        pulse = math.sin(t * 2.0) > -0.4
        frame.put(panel_x + 3, power_y, "●" if pulse else "○", RED if pulse else DIM)


def _draw_compact_menu(frame: Frame, selected: int, t: float) -> None:
    w, h = frame.w, frame.h
    if w >= 26 and h >= 8:
        frame.box(0, 0, w, h, BLUE, double=True)
        frame.fill(1, 1, w - 2, h - 2, " ", DEFAULT)
        _draw_title(frame, 2, w - 4, 1)
        list_top = 3 if h >= 10 else 2
        bottom_reserved = 3 if h >= 10 else 1
        total = len(MENU_ITEMS)
        visible = max(1, min(total, h - list_top - bottom_reserved))
        start = 0 if visible >= total else max(0, min(total - visible, selected - visible // 2))
        for row_i in range(visible):
            idx = start + row_i
            row_y = list_top + row_i
            if row_y >= h - 1:
                break
            info = MENU_ITEMS[idx]
            is_sel = idx == selected
            marker = "►" if is_sel else " "
            num_text = info["number"] if info["number"] else "S"
            text = f"{marker} {num_text.rjust(2)} {info['name'].upper()}"
            frame.text(2, row_y, text, YELLOW if is_sel else (WHITE if idx % 2 == 0 else SKY), max_width=w - 4)
        if h >= 10:
            desc = MENU_ITEMS[selected]["tagline"]
            frame.text(2, h - 3, desc, SKY, max_width=w - 4)
            _inner_text(frame, 1, w - 2, h - 2, "1-18/97-99  S SHUF  ↑↓ BROWSE  ENTER  Q QUIT", CYAN)
        return

    # Very small terminal: keep the menu usable with just the essentials.
    title = "MATTFLIX"[: max(1, w)]
    if h >= 1:
        frame.text(max(0, (w - len(title)) // 2), 0, title, YELLOW, max_width=w)
    visible = max(1, h - 1)
    total = len(MENU_ITEMS)
    start = max(0, min(max(0, total - visible), selected - visible // 2))
    for row_i in range(visible):
        idx = start + row_i
        if idx >= total:
            break
        info = MENU_ITEMS[idx]
        marker = ">" if idx == selected else " "
        num_text = info["number"] if info["number"] else "S"
        text = f"{marker}{num_text.rjust(2)} {info['name']}"
        frame.text(0, 1 + row_i, text, YELLOW if idx == selected else WHITE, max_width=w)


def draw_channel_menu(frame: Frame, selected: int, t: float, ascii_only: bool = False) -> None:
    """Draw the retro TV channel selection screen."""
    frame.clear()
    vp = frame.viewport
    w, h = vp.width, vp.height
    selected = max(0, min(len(MENU_ITEMS) - 1, int(selected)))

    # Backdrop sparkle field.
    count = max(6, min(54, (w * h) // 65))
    for i in range(count):
        x = (i * 53 + 7) % w
        y = (i * 29 + 3) % h
        if math.sin(t * 1.5 + i * 1.9) > -0.25:
            frame.put(x, y, "·" if i % 4 else "✦", SKY if i % 3 else DIM)

    if w >= 76 and h >= 22:
        _draw_tv_menu(frame, selected, t)
    else:
        _draw_compact_menu(frame, selected, t)


def channel_select_screen(
    stdscr: Any,
    renderer: CursesRenderer,
    fps: float = 24.0,
    initial: int = 0,
    spotlight: Any = None,
) -> Optional[str]:
    """Run the channel menu.  Returns a channel key, or None to quit.

    Keyboard arrows keep their existing meanings.  When Spotlight input is
    supplied, Middle (back) moves up/previous and Bottom (next) moves
    down/next, and Top selects the highlighted row.
    """
    selected = max(0, min(len(MENU_ITEMS) - 1, int(initial)))
    start = time.monotonic()
    pacer = FramePacer(max(1.0, min(60.0, float(fps))))
    pending: Optional[str] = None
    deadline = 0.0
    try:
        stdscr.timeout(0)
    except Exception:
        pass

    def choose(number: str) -> Optional[str]:
        key = normalize_channel(number)
        if key is None or key == "shuffle":
            return None
        return key

    def spotlight_choice() -> Optional[str]:
        nonlocal pending, selected
        spot = spotlight
        if spot is None:
            return None
        drainer = getattr(spot, "drain_actions", None)
        if not callable(drainer):
            return None
        try:
            actions = drainer()
        except Exception:
            actions = []
        for action in actions:
            kind = getattr(action, "kind", "")
            if kind == "next":
                pending = None
                selected = (selected + 1) % len(MENU_ITEMS)
            elif kind == "back":
                pending = None
                selected = (selected - 1) % len(MENU_ITEMS)
            elif kind in ("pointer_single", "pointer_double"):
                pending = None
                return MENU_KEYS[selected]
        return None

    while True:
        now = time.monotonic()
        if pending is not None and now >= deadline:
            chosen = choose(pending)
            pending = None
            if chosen is not None:
                return chosen
        while True:
            key = stdscr.getch()
            if key == -1:
                break
            if key == curses.KEY_RESIZE:
                _sync_size(stdscr, renderer)
                continue
            if key in (ord("q"), ord("Q"), 27, 3):
                return None
            if key in (curses.KEY_LEFT, curses.KEY_RIGHT) and spotlight is not None:
                direction = "left" if key == curses.KEY_LEFT else "right"
                checker = getattr(spotlight, "suppress_terminal_arrow", None)
                if callable(checker):
                    try:
                        if checker(direction):
                            continue
                    except Exception:
                        pass
            if key in (curses.KEY_UP, ord("k"), ord("K"), curses.KEY_LEFT, ord("h")):
                pending = None
                selected = (selected - 1) % len(MENU_ITEMS)
            elif key in (curses.KEY_DOWN, ord("j"), ord("J"), curses.KEY_RIGHT, ord("l")):
                pending = None
                selected = (selected + 1) % len(MENU_ITEMS)
            elif key in (10, 13, curses.KEY_ENTER, ord(" ")):
                pending = None
                return MENU_KEYS[selected]
            elif ord("0") <= key <= ord("9"):
                digit = chr(key)
                # Two-digit numbers must be checked before the standalone
                # "0" rule so 10, 20, 30 and 97-99 all resolve correctly.
                if pending == "1" and digit in "0123456789":
                    pending = None
                    chosen = choose("1" + digit)
                    if chosen is not None:
                        return chosen
                elif pending == "2" and digit in "0123456789":
                    pending = None
                    chosen = choose("2" + digit)
                    if chosen is not None:
                        return chosen
                elif pending == "3" and digit in "0123456789":
                    pending = None
                    chosen = choose("3" + digit)
                    if chosen is not None:
                        return chosen
                elif pending == "9" and digit in "789":
                    pending = None
                    chosen = choose("9" + digit)
                    if chosen is not None:
                        return chosen
                elif digit == "0":
                    # "0" alone is reserved for CH 00 and ignored in standalone.
                    if pending is not None:
                        chosen = choose(pending)
                        pending = None
                        if chosen is not None:
                            return chosen
                elif digit in "1239":
                    # 1 may become 10-18; 2 may become 20-26; 3 may become
                    # 30-37; 9 may become 97-99. All wait briefly, then
                    # resolve to CH 01, CH 02, CH 03 or CH 09 on timeout.
                    if pending is not None:
                        chosen = choose(pending)
                        if chosen is not None:
                            return chosen
                    pending = digit
                    deadline = time.monotonic() + DIGIT_TIMEOUT
                else:
                    if pending is not None:
                        chosen = choose(pending)
                        pending = None
                        if chosen is not None:
                            return chosen
                    chosen = choose(digit)
                    if chosen is not None:
                        return chosen
            elif key in (ord("s"), ord("S")):
                return "shuffle"
        chosen = spotlight_choice()
        if chosen is not None:
            return chosen
        _sync_size(stdscr, renderer)
        frame = renderer.frame
        frame.clear()
        draw_channel_menu(frame, selected, time.monotonic() - start, frame.ascii_only)
        renderer.present(frame)
        pacer.wait()


# ---------------------------------------------------------------------------
# Scrollable channel guide with animated previews
# ---------------------------------------------------------------------------


def _guide_number(item: Dict[str, str]) -> str:
    if item["key"] == "vulnwatch":
        return "00"
    if item["number"]:
        return f"{int(item['number']):02d}"
    return "S"


def _draw_guide_v21_legacy(
    frame: Frame,
    selected: int,
    current_key: str,
    t: float,
    ascii_only: bool = False,
    vulnwatch: bool = False,
    vulnwatch_status: str = "",
    profile_label: str = "",
) -> None:
    """Draw the scrollable, animated channel guide."""
    frame.clear()
    vp = frame.viewport
    w, h = vp.width, vp.height
    items = guide_items(vulnwatch)
    if not items:
        return
    selected = max(0, min(len(items) - 1, int(selected)))

    # Backdrop sparkles.
    count = max(6, min(54, (w * h) // 65))
    for i in range(count):
        x = (i * 53 + 7) % max(1, w)
        y = (i * 29 + 3) % max(1, h)
        if math.sin(t * 1.5 + i * 1.9) > -0.25:
            frame.put(x, y, "·" if i % 4 else "✦", SKY if i % 3 else DIM)

    item = items[selected]
    num = _guide_number(item)
    title_style = GREEN if item["key"] == "vulnwatch" else YELLOW

    # Small terminals: a compact scrolling list keeps every name readable.
    # The split list + animated preview layout needs about 52 columns.
    if w < 52 or h < 10:
        if w >= 30 and h >= 8:
            frame.box(0, 0, w, h, BLUE, double=True)
            frame.text(2, 1, "▶ MATTFLIX", YELLOW, max_width=12)
            list_top = 3
            footer_h = 3
        else:
            title = "▶ MATTFLIX GUIDE" if w >= 18 else "GUIDE"
            frame.text(0, 0, title[:w], YELLOW, max_width=w)
            list_top = 1
            footer_h = 1 if h >= 5 else 0
        visible = max(1, h - list_top - footer_h)
        total = len(items)
        start = 0 if total <= visible else max(0, min(total - visible, selected - visible // 2))
        for i in range(visible):
            idx = start + i
            if idx >= total:
                break
            entry = items[idx]
            is_sel = idx == selected
            marker = ">" if frame.ascii_only else ("►" if is_sel else " ")
            entry_num = _guide_number(entry)
            playing = " ●" if entry["key"] == current_key and entry["key"] != "vulnwatch" else ""
            text = f"{marker} {entry_num} {entry['name'].upper()}{playing}"
            style = GREEN if entry["key"] == "vulnwatch" else (YELLOW if is_sel else WHITE)
            frame.text(0 if list_top == 1 else 1, list_top + i, text, style, max_width=w - (0 if list_top == 1 else 2))
        if start > 0 and list_top > 1:
            frame.put(w - 2, list_top, "▲", YELLOW)
        if start + visible < total and list_top > 1:
            frame.put(w - 2, list_top + visible - 1, "▼", YELLOW)
        if footer_h:
            item = items[selected]
            title = f"CH {num} · {item['name']}"
            if footer_h >= 3 and w >= len(title) + 4:
                frame.text(2, h - 3, title, title_style, max_width=w - 4)
                if profile_label and w >= len(title) + len(profile_label) + 8:
                    frame.text(w - len(profile_label) - 2, h - 3, profile_label, SKY, max_width=len(profile_label))
            hint = "↑↓ ENTER WATCH  ESC BACK  S SHUF  Q QUIT" if w >= 46 else ("ENTER WATCH  ESC BACK" if w >= 24 else "ENTER ESC")
            hint_y = (h - 1) if list_top == 1 else ((h - 2) if footer_h >= 3 else (h - 1))
            frame.text(2 if list_top > 1 else 0, hint_y, hint[: max(1, w - (4 if list_top > 1 else 0))], SKY, max_width=w - (4 if list_top > 1 else 0))
        return

    # Full guide frame with golden brand, channel title, list and preview.
    frame.box(0, 0, w, h, BLUE, double=True)
    frame.text(2, 1, "▶ MATTFLIX", YELLOW, max_width=12)
    if profile_label and w >= 92:
        frame.text(14, 1, profile_label, SKY, max_width=16)
    if w >= 62:
        frame.text(max(12, vp.center_x(13)), 1, "CHANNEL GUIDE", SKY, max_width=13)
    title = f"CH {num} · {item['name']}"
    if w >= len(title) + 20:
        frame.text(w - len(title) - 2, 1, title, title_style, max_width=len(title))
    frame.hline(2, 1, w - 2, "─", DIM)

    left_x = 2
    list_top = 3
    list_bottom = h - 3
    visible = max(1, list_bottom - list_top + 1)
    left_w = max(14, min(28, int(w * 0.40)))
    total = len(items)
    start = 0 if total <= visible else max(0, min(total - visible, selected - visible // 2))
    for i in range(visible):
        idx = start + i
        if idx >= total:
            break
        entry = items[idx]
        is_sel = idx == selected
        y = list_top + i
        marker = "►" if is_sel else " "
        frame.text(left_x, y, marker, YELLOW if is_sel else DIM, max_width=1)
        entry_num = _guide_number(entry)
        num_style = GREEN if entry["key"] == "vulnwatch" else (YELLOW if is_sel else CYAN)
        nx = frame.text(left_x + 2, y, entry_num, num_style, max_width=2)
        playing = " ●" if entry["key"] == current_key and entry["key"] != "vulnwatch" else ""
        name_style = GREEN if entry["key"] == "vulnwatch" else (YELLOW if is_sel else WHITE)
        frame.text(nx + 1, y, entry["name"].upper() + playing, name_style, max_width=max(0, left_x + left_w - (nx + 1)))
    if start > 0:
        frame.put(left_x + left_w, list_top, "▲", YELLOW)
    if start + visible < total:
        frame.put(left_x + left_w, list_bottom, "▼", YELLOW)
    frame.vline(left_x + left_w + 1, 3, h - 4, "│", SKY)

    # Right side: selected channel information and an animated preview.
    rx = left_x + left_w + 3
    rw = w - rx - 2
    if rw >= 10:
        frame.text(rx, 3, item["name"], title_style, max_width=rw)
        tag_lines = textwrap.wrap(item["tagline"], width=max(8, rw))[:2]
        for i, line in enumerate(tag_lines):
            frame.text(rx, 4 + i, line, SKY, max_width=rw)
        py = 4 + len(tag_lines) + 1
        if item["key"] == "vulnwatch":
            frame.text(rx, py, "VULNWATCH", GREEN, max_width=rw)
            frame.text(rx, py + 1, "/##\\", GREEN, max_width=rw)
            frame.text(rx, py + 2, "\\##/", GREEN, max_width=rw)
            status = vulnwatch_status.strip() or "REMOTE DASHBOARD · CH 00"
            frame.text(rx, py + 4, status, WHITE if vulnwatch_status.strip() else SKY, max_width=rw)
        else:
            _draw_preview(frame, item["key"], rx + 2, py, t)
        if current_key in TUNABLE_KEYS and h >= 10:
            now = channel_info(current_key)["name"]
            frame.text(rx, h - 3, "● NOW PLAYING · " + now, SKY, max_width=rw)

    long_hint = "↑↓ SELECT  ENTER WATCH  1-18/97-99 JUMP  ESC BACK  S SHUF  SPACE PAUSE  H HUD  Q QUIT"
    short_hint = "↑↓ ENTER  ESC BACK  S SHUF  Q QUIT"
    hint = long_hint if len(long_hint) <= w - 4 else (short_hint if len(short_hint) <= w - 4 else "ESC BACK")
    frame.text(max(2, vp.center_x(len(hint))), h - 2, hint, SKY, max_width=max(0, w - 4))


# ---------------------------------------------------------------------------
# v2.2 full-screen retro television guide
# ---------------------------------------------------------------------------

GUIDE_LAYOUT_SIZES: Tuple[Tuple[int, int], ...] = (
    (40, 12), (80, 24), (80, 30), (120, 40), (128, 48), (160, 50), (240, 67),
)


def _guide_clock(now: Optional[float] = None) -> str:
    ts = time.time() if now is None else float(now)
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts))


def _guide_grid_layout(w: int) -> Dict[str, Any]:
    """Return the channel column and half-hour column boxes for the grid."""
    width = max(20, int(w))
    if width < 56:
        channel_w = 8
    elif width < 110:
        channel_w = 9
    else:
        channel_w = 11
    left_border_x = 0
    channel_x = 1
    channel_sep_x = channel_x + channel_w
    time_x = channel_sep_x + 1
    usable = max(4, width - time_x)
    min_cell = 16 if width >= 60 else 14
    max_slots = 10 if width >= 180 else 8
    slot_count = max(2, min(max_slots, usable // min_cell))
    base, rem = divmod(usable, slot_count)
    columns: List[Dict[str, int]] = []
    x = time_x
    for index in range(slot_count):
        span = base + (1 if index < rem else 0)
        columns.append({
            "x": x,
            "width": max(1, span - 1),
            "sep_x": x + span - 1,
        })
        x += span
    return {
        "left_border_x": left_border_x,
        "channel_x": channel_x,
        "channel_w": channel_w,
        "channel_sep_x": channel_sep_x,
        "time_x": time_x,
        "columns": columns,
        "slot_count": slot_count,
        "right_x": width - 1,
    }


def _guide_metrics(w: int, h: int, total: int = 19) -> Dict[str, Any]:
    """Shared guide geometry so rendering and smooth scrolling agree."""
    if w < 30 or h < 8:
        list_top = 1
        footer_h = 1 if h >= 5 else 0
        return {
            "tiny": True,
            "list_top": list_top,
            "list_header_y": -1,
            "visible": max(1, h - list_top - footer_h),
            "footer_y": h - 1,
            "footer_h": footer_h,
            "name_col": max(1, min(12, w - 6)),
            "preview": (0, 0, 0, 0),
            "info": (0, 0, 0, 0),
            "divider_y": -1,
            "row_h": 1,
        }
    content_left = 1
    content_w = max(1, w - 2)
    studio_top = 2
    studio_h = max(4, min(11, int(round(h * 0.32))))
    studio_h = min(studio_h, max(4, h - 5))
    if content_w < 50:
        preview_w = max(14, min(content_w, 14))
    else:
        preview_w = max(14, min(content_w - 14, int(content_w * 0.44)))
    info_x = content_left
    info_w = max(1, content_w - preview_w - 1)
    preview_x = info_x + info_w + 1
    preview_rect = (preview_x, studio_top, preview_w, studio_h)
    info_rect = (info_x, studio_top, info_w, studio_h)
    divider_y = studio_top + studio_h
    list_header_y = divider_y + 1
    list_top = list_header_y + 1
    footer_y = h - 1
    available_rows = max(1, footer_y - list_top)
    channel_total = max(1, int(total))
    if h >= 36:
        # Taller terminals keep two-line guide cells so the actual/placeholder
        # marker stays visible even as new channels join the registry.
        row_h = max(2, min(3, (available_rows + channel_total - 1) // channel_total))
    else:
        row_h = 1
    visible = max(1, available_rows // row_h)
    name_col = min(20, max(8, w - 6 - 8))
    return {
        "tiny": False,
        "content_left": content_left,
        "studio_top": studio_top,
        "studio_h": studio_h,
        "preview": preview_rect,
        "info": info_rect,
        "divider_y": divider_y,
        "list_header_y": list_header_y,
        "list_top": list_top,
        "visible": visible,
        "row_h": row_h,
        "footer_y": footer_y,
        "footer_h": 1,
        "name_col": name_col,
    }


def _guide_scroll_window(
    total: int, visible: int, selected: int, scroll_offset: Optional[float] = None
) -> int:
    """Return the first visible guide row, keeping the selection visible."""
    if total <= 0:
        return 0
    visible = max(1, int(visible))
    max_start = max(0, total - visible)
    if total <= visible:
        return 0
    target = max(0, min(max_start, int(selected) - visible // 2))
    if scroll_offset is None:
        start = target
    else:
        start = int(round(max(0.0, min(float(max_start), float(scroll_offset)))))
    if selected < start:
        start = int(selected)
    if selected >= start + visible:
        start = int(selected) - visible + 1
    return max(0, min(max_start, start))


def guide_scroll_target(w: int, h: int, total: int, selected: int) -> int:
    metrics = _guide_metrics(w, h, total)
    return _guide_scroll_window(total, int(metrics["visible"]), selected, None)


def _guide_program(item: Dict[str, str], news_snapshot: Optional[Dict[str, Any]] = None) -> str:
    key = item.get("key", "")
    if key == "vulnwatch":
        return "Remote VulnWatch dashboard gateway. Informational preview only."
    if key == "news":
        snap = news_snapshot or {}
        items = snap.get("items") or []
        if items:
            first = items[0]
            tag = "STALE NEWS: " if snap.get("stale") else "LIVE NEWS: "
            source = sanitize_text(first.get("source", ""), 40)
            title = sanitize_text(first.get("title", ""), 120)
            return tag + title + (f" [{source}]" if source else "")
        return str(snap.get("status_text") or item.get("tagline", ""))
    return item.get("tagline", "")


def _draw_guide_preview(
    frame: Frame,
    key: str,
    x: int,
    y: int,
    pw: int,
    ph: int,
    t: float,
    ascii_only: bool,
    vulnwatch_status: str = "",
    news_snapshot: Optional[Dict[str, Any]] = None,
    vulnwatch_snapshot: Optional[VulnWatchSnapshot] = None,
    preview_channel: Any = None,
    preview_state: str = "legacy",
    preview_title: str = "",
) -> None:
    """Render a live animated preview clipped to its own inner viewport."""
    inner_w = max(0, int(pw) - 2)
    inner_h = max(0, int(ph) - 2)
    if inner_w <= 0 or inner_h <= 0:
        return
    inner = Frame(inner_w, inner_h, ascii_only)
    inner.clear()
    if preview_channel is not None:
        try:
            preview_channel.draw(inner)
        except Exception:
            inner.clear()
            preview_state = "unavailable"
    elif preview_state != "legacy":
        inner.clear()
        title = {
            "off": "PREVIEW OFF",
            "tuning": "TUNING PREVIEW",
            "up_next": "UP NEXT",
            "ended": "PROGRAM ENDED",
            "unavailable": "PREVIEW UNAVAILABLE",
            "safe": "SAFE PREVIEW",
        }.get(preview_state, "PREVIEW UNAVAILABLE")
        inner.text_center(max(0, inner_h // 2 - (1 if preview_title else 0)), title, GUIDE_GOLD)
        if preview_title and inner_h >= 2:
            text = preview_title
            if display_width(text) > inner_w:
                text = text[:max(1, inner_w - 1)] + "…"
            inner.text_center(inner_h // 2 + 1, text, GUIDE)
    elif key == "vulnwatch":
        _draw_vulnwatch_preview_inner(inner, t, vulnwatch_status, vulnwatch_snapshot)
    elif key == "news":
        _draw_news_preview_inner(inner, t, news_snapshot)
    elif key == "customerinfo":
        draw_info_preview(inner, 0, 0, inner_w, inner_h, t, ascii_only=ascii_only)
    elif key == "dailybrief":
        px = max(0, (inner_w - 27) // 2)
        py = max(0, (inner_h - 5) // 2)
        draw_briefing_preview(inner, px, py, min(27, inner_w), min(5, inner_h), t, ascii_only=ascii_only)
    elif key == "fireplace247":
        draw_fireplace247_preview(inner, 0, 0, inner_w, inner_h, t, ascii_only=ascii_only)
    elif key in ("bible", "classics"):
        episodes = BIBLE_EPISODES if key == "bible" else CLASSICS_EPISODES
        draw_story_preview(inner, key, 0, 0, inner_w, inner_h, t, ascii_only=ascii_only, episodes=episodes)
    elif key in AMBIENT_SCENE_DRAWERS:
        draw_ambient_preview(inner, key, 0, 0, inner_w, inner_h, t, ascii_only=ascii_only)
    elif key in LIVE_CHANNEL_META_BY_KEY:
        info = LIVE_CHANNEL_META_BY_KEY[key]
        draw_live_preview(
            inner, key, info.get("number", ""), info.get("name", key), info.get("station", "LIVE"),
            0, 0, inner_w, inner_h, t, ascii_only=ascii_only, kind="live",
        )
    elif key in CINEMA_ACTIVE_KEYS:
        info = CINEMA_CHANNEL_META_BY_KEY.get(key, {})
        draw_live_preview(
            inner, key, info.get("number", ""), info.get("name", key), info.get("station", "CINE"),
            0, 0, inner_w, inner_h, t, ascii_only=ascii_only, kind="cinema",
        )
    else:
        px = max(0, (inner_w - 27) // 2)
        py = max(0, (inner_h - 5) // 2)
        _draw_preview(inner, key, px, py, t)
        if inner.nonblank() < 3 or inner_w < 20 or inner_h < 3:
            # Keep even tiny preview boxes clearly animated and identifiable.
            inner.clear()
            label = key.upper()
            while display_width(label) > inner_w:
                label = label[:-1]
            inner.text(max(0, (inner_w - display_width(label)) // 2), max(0, inner_h // 2), label, YELLOW, max_width=inner_w)
            blink = int(t * 3.0) % 2 == 0
            inner.put(min(inner_w - 1, int(t * 4) % max(1, inner_w)), 0, "●" if blink else "○", CYAN)
    # Blit every cell so the preview is strictly clipped to its own box.
    for yy in range(inner_h):
        base = yy * inner_w
        for xx in range(inner_w):
            idx = base + xx
            frame.put(x + 1 + xx, y + 1 + yy, inner.chars[idx], inner.styles[idx])


def _draw_vulnwatch_preview_inner(
    inner: Frame,
    t: float,
    vulnwatch_status: str,
    vulnwatch_snapshot: Optional[VulnWatchSnapshot] = None,
) -> None:
    inner.clear()
    w, h = inner.w, inner.h
    if w <= 0 or h <= 0:
        return
    inner.fill(0, 0, w, h, " ", GUIDE)
    snap = vulnwatch_snapshot or ReadOnlyVulnWatchFeed(
        capture_enabled=False, status_text=vulnwatch_status
    ).snapshot()
    blink = int(t * 2.0) % 2 == 0
    inner.put(0, 0, "●" if blink else "○", GUIDE_RED if blink else GUIDE_DIM)
    inner.text(2, 0, "CH 00 · VULNWATCH", GUIDE_GOLD, max_width=max(0, w - 2))
    if h >= 3 and w >= 12:
        sx = max(1, w // 2 - 3)
        inner.text(sx, 1, "/####\\", GUIDE_CYAN, max_width=w - sx)
        inner.text(sx, 2, "|####|", GUIDE_CYAN, max_width=w - sx)
        if h >= 4:
            inner.text(sx, 3, "\\####/", GUIDE_CYAN, max_width=w - sx)
        sweep_x = sx + 1 + (int(t * 2.0) % 4)
        inner.put(sweep_x, 2, "o" if inner.ascii_only else "·", YELLOW)
    status = snap.connection_text + " | " + snap.freshness_text
    if h >= 5:
        inner.fill(0, max(1, h - 2), w, 1, " ", GUIDE)
        inner.text(0, max(1, h - 2), "SAFE PREVIEW - NO SESSION", GUIDE_DIM, max_width=w)
    if h >= 6:
        inner.text(0, max(1, h - 3), sanitize_text(status, 80), WHITE, max_width=w)
    inner.fill(0, h - 1, w, 1, " ", GUIDE)
    inner.text(0, h - 1, sanitize_text("READ-ONLY · INFORMATIONAL PREVIEW ONLY", 80), GUIDE_CYAN, max_width=w)

def _draw_news_preview_inner(inner: Frame, t: float, news_snapshot: Optional[Dict[str, Any]]) -> None:
    inner.clear()
    w, h = inner.w, inner.h
    if w <= 0 or h <= 0:
        return
    inner.fill(0, 0, w, h, " ", GUIDE)
    snap = news_snapshot or {}
    items = snap.get("items") or []
    blink = int(t * 2.0) % 2 == 0
    label = "NEWS" if w < 14 else "MATTFLIX NEWS"
    inner.text(0, 0, ("● " if not inner.ascii_only else "O ") + "ON AIR", GUIDE_RED if blink else GUIDE_DIM, max_width=max(0, w // 2))
    if w >= len(label) + 10:
        inner.text(w - len(label), 0, label, GUIDE_GOLD, max_width=len(label))
    headline = ""
    if items:
        headline = sanitize_text(items[0].get("title", ""), 120)
        tag = "STALE: " if snap.get("stale") else "LIVE: "
        ticker_text = tag + headline
    else:
        ticker_text = str(snap.get("status_text") or "LOADING NEWS")
    if h >= 4:
        ay = max(1, h - 4)
        if w >= 16:
            inner.text(1, ay, "(o.o) ", GUIDE_GOLD)
            inner.text(max(8, w - 8), ay, "(o.o)", GUIDE_CYAN)
            if h >= 5:
                inner.text(1, ay + 1, " >^< ", GUIDE_GOLD)
                inner.text(max(8, w - 8), ay + 1, " >^< ", GUIDE_CYAN)
    # Scrolling ticker is always animating, even in tiny boxes.
    line = (ticker_text + " +++ " + ticker_text + " +++ ")[: max(60, len(ticker_text) * 2 + 12)]
    offset = int(t * 9.0) % max(1, len(ticker_text) + 5)
    chunk = line[offset: offset + w]
    if not chunk:
        chunk = ticker_text[:w]
    while display_width(chunk) < w:
        chunk += " "
    if h >= 2:
        inner.fill(0, h - 1, w, 1, " ", GUIDE)
        inner.text(0, h - 1, chunk, GUIDE_GOLD, max_width=w)
    else:
        inner.text(0, 0, chunk[: max(0, w - 8)], GUIDE_GOLD, max_width=max(0, w - 8))


def _guide_header_lines(item: Dict[str, str], num: str, width: int) -> List[Tuple[str, int]]:
    """Return selected-channel header lines, splitting on very narrow guides."""
    key = item.get("key", "")
    style = GUIDE_GOLD if key != "vulnwatch" else GUIDE_CYAN
    width = max(4, int(width))
    full = f"CH {num} · {item.get('name', '').upper()}"
    if display_width(full) <= width:
        return [(full, style)]
    lines: List[Tuple[str, int]] = [(f"CH {num}", style)]
    name = str(item.get("name") or "").upper()
    for part in textwrap.wrap(name, width=width) or [name]:
        lines.append((part, style))
    return lines


def _guide_selected_lines(
    item: Dict[str, str],
    width: int,
    news_snapshot: Optional[Dict[str, Any]] = None,
    program: Optional[Program] = None,
    selected_slot: int = 0,
    vulnwatch_status: str = "",
    vulnwatch_snapshot: Optional[VulnWatchSnapshot] = None,
    progress_text: str = "",
    now_ts: Optional[float] = None,
) -> List[Tuple[str, int]]:
    """Return selected-program title, description, duration and status lines."""
    key = item.get("key", "")
    width = max(4, int(width))
    lines: List[Tuple[str, int]] = []
    if program is None:
        program = current_program(item)
    title_line = program.title
    stamp = time.time() if now_ts is None else float(now_ts)
    start_ts = float(program.start_ts if program.start_ts is not None else stamp)
    end_ts = float(program.end_ts if program.end_ts is not None else start_ts + program.duration_minutes * 60)
    current_program_selected = start_ts <= stamp < end_ts
    status_line = program_status_text(program, 0 if current_program_selected else 1)
    status_style = GUIDE_CYAN if program.actual else GUIDE_DIM
    title_style = GUIDE_GOLD if program.actual else GUIDE
    progress_style = GUIDE_CYAN if selected_slot == 0 else GUIDE_DIM
    time_line = f"{format_slot_time(start_ts)} – {format_slot_time(end_ts)}"
    if start_ts <= stamp < end_ts:
        time_line += f" · {max(0, int((end_ts - stamp + 59) // 60))} min left"

    if key == "vulnwatch":
        snap = vulnwatch_snapshot or ReadOnlyVulnWatchFeed(
            capture_enabled=False, status_text=vulnwatch_status
        ).snapshot()
        lines.append((title_line, GUIDE_CYAN))
        lines.append((sanitize_text(snap.headline(), 180), GUIDE_CYAN))
        lines.append((sanitize_text(snap.connection_text + " | " + snap.freshness_text, 80), GUIDE))
        lines.append(("READ-ONLY BROADCAST - ENTER FOR INTERACTIVE MODE", GUIDE_GOLD))
        lines.append((status_line, status_style))
        if progress_text:
            lines.append((progress_text, progress_style))
        return lines

    if key == "customerinfo":
        lines.append((title_line, title_style))
        lines.append((status_line, status_style))
        if progress_text:
            lines.append((progress_text, progress_style))
        lines.append(("OFFLINE INSTRUCTIONAL LOOP - 5 MIN", GUIDE_GOLD))
        for line in textwrap.wrap(program.description, width=width)[:2]:
            lines.append((line, GUIDE_CYAN))
        return lines

    if key == "news":
        lines.append((title_line, title_style))
        lines.append((status_line, status_style))
        if progress_text:
            lines.append((progress_text, progress_style))
        snap = news_snapshot or {}
        news_items = snap.get("items") or []
        desc = sanitize_text(program.description, 180)
        for line in textwrap.wrap(desc, width=width)[:1]:
            lines.append((line, GUIDE_CYAN))
        if news_items:
            stale = bool(snap.get("stale"))
            first = news_items[0]
            tag = "STALE CACHED NEWS" if stale else "REAL NEWS FEED"
            lines.append((tag + " - FICTIONAL CAT ANCHORS", GUIDE_RED if stale else GUIDE_GOLD))
            headline = sanitize_text(first.get("title", ""), 180)
            for line in textwrap.wrap(headline, width=width)[:2] or [headline]:
                lines.append((line, GUIDE))
            summary = sanitize_text(first.get("summary", ""), 260)
            for line in textwrap.wrap(summary, width=width)[:1]:
                lines.append((line, GUIDE_CYAN))
            bits = [sanitize_text(first.get("source", ""), 40)]
            cat = sanitize_text(first.get("category", ""), 24)
            if cat:
                bits.append(cat.upper())
            when = format_published(first.get("published", ""))
            if when:
                bits.append(when)
            bits_text = " · ".join(b for b in bits if b)
            if bits_text:
                lines.append((bits_text, GUIDE_CYAN))
            snap_status = str(snap.get("status_text") or "")
            if snap_status:
                lines.append((snap_status, GUIDE_DIM))
        else:
            status_text = str(snap.get("status_text") or "LOADING NEWS")
            lines.append((status_text, GUIDE_GOLD))
            lines.append(("REAL NEWS FEED - FICTIONAL CAT ANCHORS", GUIDE_CYAN))
            for line in textwrap.wrap(str(item.get("tagline", "")), width=width)[:2]:
                lines.append((line, GUIDE))
        return lines

    lines.append((title_line, title_style))
    lines.append((status_line, status_style))
    lines.append((time_line, GUIDE_DIM))
    if progress_text:
        lines.append((progress_text, progress_style))
    description = sanitize_text(program.description, 220)
    description = re.sub(r"^Placeholder programming(?: for [^.]+)?\.\s*", "", description, flags=re.IGNORECASE)
    for line in textwrap.wrap(description, width=width)[:3]:
        lines.append((line, GUIDE_CYAN))
    if key in VIRTUAL_ACTIVE_KEYS:
        lines.append(("O: VIRTUAL TV OPTIONS  V: LIVE", GUIDE_GOLD))
    elif key in CINEMA_ACTIVE_KEYS:
        lines.append(("O: BROWSE ON-DEMAND MOVIE LIBRARY", GUIDE_GOLD))
    return lines


def draw_guide(
    frame: Frame,
    selected: int,
    current_key: str,
    t: float,
    ascii_only: bool = False,
    vulnwatch: bool = False,
    vulnwatch_status: str = "",
    profile_label: str = "",
    *,
    paused: bool = False,
    in_shuffle: bool = False,
    now: Optional[float] = None,
    scroll_offset: Optional[float] = None,
    news_snapshot: Optional[Dict[str, Any]] = None,
    battery_snapshot: Optional[BatterySnapshot] = None,
    selected_slot: int = 0,
    timeline_offset_slots: int = 0,
    schedule_provider: Any = None,
    category_label: str = "",
    ambient_mode: bool = False,
    ambient_interval: int = 30,
    vulnwatch_snapshot: Optional[VulnWatchSnapshot] = None,
    preview_channel: Any = None,
    preview_state: str = "legacy",
    preview_title: str = "",
) -> None:
    """Draw the classic satellite-receiver program guide in the Midnight theme."""
    ascii_only = bool(ascii_only or frame.ascii_only)
    frame.clear(GUIDE)
    # The guide uses the same Obsidian black surface as every other screen.
    # Mark the full-frame background style so blank cells are painted black too.
    frame.bg_style = GUIDE
    vp = frame.viewport
    w, h = vp.width, vp.height
    category_key = str(category_label or "").strip().lower()
    items = guide_items(vulnwatch, category=category_key or None)
    if not items:
        items = guide_items(vulnwatch)
    if not items:
        return
    selected = max(0, min(len(items) - 1, int(selected)))
    item = items[selected]
    num = _guide_number(item)
    total = len(items)
    metrics = _guide_metrics(w, h, total)
    now_ts = time.time() if now is None else float(now)
    clock = _guide_clock(now_ts)

    # ---- tiny fallback -------------------------------------------------
    if metrics["tiny"]:
        if category_key and category_key in GUIDE_CATEGORY_SHORT:
            title = ("▶ " if w >= 10 else "") + GUIDE_CATEGORY_SHORT[category_key]
            if w < 10:
                title = GUIDE_CATEGORY_SHORT[category_key][:w]
        else:
            title = "▶ MATTFLIX" if w >= 10 else "MATTFLIX"[:w]
        frame.text(0, 0, title, GUIDE_GOLD, max_width=w)
        if w >= 22 and h >= 2:
            frame.text(max(len(title) + 1, w - len(clock)), 0, clock, GUIDE_CYAN, max_width=w)
        list_top = int(metrics["list_top"])
        visible = int(metrics["visible"])
        start = _guide_scroll_window(total, visible, selected, scroll_offset)
        for i in range(visible):
            idx = start + i
            if idx >= total:
                break
            entry = items[idx]
            y = list_top + i
            is_sel = idx == selected
            marker = ">" if ascii_only else "►"
            text = f"{marker if is_sel else ' '} {_guide_number(entry)} {entry['name'].upper()}"
            if is_sel:
                frame.fill(0, y, w, 1, " ", SELECT_BAR)
                frame.text(0, y, text, SELECT_BAR, max_width=w)
            else:
                frame.text(0, y, text, GUIDE if entry["key"] != "vulnwatch" else GUIDE_CYAN, max_width=w)
        if int(metrics["footer_h"]) and w >= 10:
            hint = "ENTER ESC" if w < 24 else "ENTER WATCH  ESC BACK"
            frame.text(max(0, (w - len(hint)) // 2), h - 1, hint, GUIDE_CYAN, max_width=w)
        return

    content_left = int(metrics["content_left"])
    studio_top = int(metrics["studio_top"])
    studio_h = int(metrics["studio_h"])
    preview_rect = metrics["preview"]
    info_rect = metrics["info"]
    grid_layout = _guide_grid_layout(w)
    columns = grid_layout["columns"]
    slot_count = int(grid_layout["slot_count"])
    selected_slot = max(0, min(slot_count - 1, int(selected_slot)))
    browse_ts = now_ts + int(timeline_offset_slots) * SLOT_SECONDS
    guide_schedule = build_guide_schedule(items, slot_count, browse_ts, provider=schedule_provider)
    slot_starts = guide_schedule["slots"]
    schedule_rows = guide_schedule["programs"]
    selected_rows = schedule_rows.get(item["key"]) or [current_program(item, now_ts)]
    selected_program = selected_rows[selected_slot]

    # ---- header: gold MATTFLIX brand, guide title, local date/time -------
    brand = "▶ MATTFLIX" if not ascii_only else "> MATTFLIX"
    frame.text(1, 0, brand, GUIDE_GOLD, max_width=max(0, w - 2))
    header_left = 1 + display_width(brand) + (1 if w >= 50 else 0)
    guide_title = GUIDE_CATEGORY_TITLES.get(category_key, "CHANNEL GUIDE")
    gx = max(16, (w - len(guide_title)) // 2)
    title_drawn = w >= 50
    if title_drawn:
        frame.text(gx, 0, guide_title, GUIDE_CYAN, max_width=len(guide_title))
        header_left = max(header_left, gx + display_width(guide_title) + 1)
    clock_drawn = w >= len(clock) + 12
    clock_x = w - len(clock) - 1
    if clock_drawn:
        frame.text(clock_x, 0, clock, GUIDE_CYAN, max_width=len(clock))
    if battery_snapshot is not None:
        full_text, compact_text, battery_status = battery_indicator_texts(
            battery_snapshot, ascii_only=ascii_only
        )
        battery_style = {
            "charging": GUIDE_CYAN,
            "critical": GUIDE_RED,
            "low": GUIDE_GOLD,
            "normal": GUIDE_CYAN,
            "disconnected": GUIDE_DIM,
            "unavailable": GUIDE_DIM,
        }.get(battery_status, GUIDE_CYAN)
        right_exclusive = (clock_x - 1) if clock_drawn else (w - 1)
        available = right_exclusive - header_left
        battery_text = ""
        if display_width(full_text) <= available:
            battery_text = full_text
        elif display_width(compact_text) <= available:
            battery_text = compact_text
        if battery_text:
            bx = right_exclusive - display_width(battery_text)
            frame.text(bx, 0, battery_text, battery_style, max_width=right_exclusive - bx)

    # ---- playback status / mode row -------------------------------------
    frame.fill(0, 1, w, 1, " ", GUIDE)
    status_x = 1
    state_text = "PAUSED" if paused else "PLAYING"
    state_style = GUIDE_RED if paused else GUIDE_GOLD
    status_x = frame.text(status_x, 1, "■ " if paused and not ascii_only else ("|| " if paused else "● "), state_style, max_width=w)
    status_x = frame.text(status_x, 1, state_text, state_style, max_width=max(0, w - status_x - 1))
    current_label = ""
    if current_key == "vulnwatch":
        current_label = "CH 00 VULNWATCH"
    elif current_key in TUNABLE_KEYS:
        cinfo = channel_info(current_key)
        current_label = f"CH {int(cinfo['number']):02d} {cinfo['name'].upper()}"
    elif current_key == "shuffle":
        current_label = "SHUFFLE"
    if current_label and status_x + 3 + len(current_label) < w:
        status_x = frame.text(status_x + 2, 1, "NOW ", GUIDE_DIM, max_width=w)
        status_x = frame.text(status_x, 1, current_label, GUIDE, max_width=max(0, w - status_x - 1))
    if in_shuffle and status_x + 10 < w:
        status_x = frame.text(status_x + 2, 1, "SHUFFLE", GUIDE_CYAN, max_width=8)
    if ambient_mode and status_x + 14 < w:
        rot = "NEVER" if not ambient_interval else f"{ambient_interval}M"
        status_x = frame.text(status_x + 2, 1, f"AMBIENT {rot}", GUIDE_GOLD, max_width=14)
    elif category_key and status_x + 10 < w:
        cat_label = GUIDE_CATEGORY_SHORT.get(category_key, category_key.upper())
        status_x = frame.text(status_x + 2, 1, cat_label, GUIDE_CYAN, max_width=min(14, w - status_x - 2))
    profile_x = (w - len(profile_label) - 1) if profile_label else (w - 1)
    if profile_label and status_x + 2 + len(profile_label) < w:
        frame.text(w - len(profile_label) - 1, 1, profile_label, GUIDE_GOLD, max_width=len(profile_label))

    # ---- upper-right: actual selected-channel preview ------------------
    px, py, pw, ph = preview_rect
    frame.box(px, py, pw, ph, GUIDE_GOLD, double=True)
    _draw_guide_preview(
        frame, item["key"], px, py, pw, ph, t, ascii_only,
        vulnwatch_status=vulnwatch_status,
        news_snapshot=news_snapshot if item["key"] == "news" else None,
        vulnwatch_snapshot=vulnwatch_snapshot,
        preview_channel=preview_channel,
        preview_state=preview_state,
        preview_title=preview_title,
    )
    if pw >= 14:
        if preview_state == "off":
            tag = "PREVIEW OFF"
        elif preview_state == "tuning":
            tag = "TUNING PREVIEW"
        elif preview_state == "up_next":
            tag = "UP NEXT"
        elif preview_state == "ended":
            tag = "PROGRAM ENDED"
        elif preview_state == "unavailable":
            tag = "PREVIEW UNAVAILABLE"
        elif preview_state == "safe":
            tag = "SAFE PREVIEW"
        elif preview_state == "preview":
            tag = "LIVE PREVIEW · MUTED" if preview_channel is not None else "LIVE PREVIEW"
        elif item["key"] == "vulnwatch":
            tag = "SAFE PREVIEW"
        elif item["key"] in VIRTUAL_ACTIVE_KEYS:
            tag = "LINEAR TV PREVIEW"
        elif item["key"] in CINEMA_ACTIVE_KEYS:
            tag = "CINEMA PREVIEW"
        else:
            tag = "LIVE PREVIEW"
        tag_text = " " + tag + " "
        interior = pw - 2
        if len(tag_text) > interior:
            tag_text = tag if len(tag) <= interior else " " + tag[: max(0, interior - 2)] + " "
        if len(tag_text) <= interior:
            tx = px + 1 + (interior - len(tag_text)) // 2
            # Put the caption on the top border without losing the corners.
            frame.text(tx, py, tag_text, GUIDE_GOLD, max_width=interior)

    # ---- upper-left: selected program information -----------------------
    ix, iy, iw, ih = info_rect
    if iw >= 6 and ih >= 1:
        sep_char = "|" if ascii_only else "│"
        for sy in range(studio_top, min(h, studio_top + studio_h)):
            frame.put(px - 1, sy, sep_char, GUIDE_DIM)
        header_lines = _guide_header_lines(item, num, iw)
        header_drawn = 0
        for hi, (text, style) in enumerate(header_lines):
            if hi >= ih:
                break
            frame.text(ix, iy + hi, text[:iw], style, max_width=iw)
            header_drawn += 1
        if header_drawn < ih:
            progress_text = ""
            if slot_starts and selected_slot < len(slot_starts):
                bar_w = max(4, min(12, iw - 18))
                if selected_slot == 0 and float(selected_program.start_ts or slot_starts[selected_slot]) <= now_ts < float(selected_program.end_ts or (slot_starts[selected_slot] + SLOT_SECONDS)):
                    prog_start = float(selected_program.start_ts if selected_program.start_ts is not None else slot_starts[selected_slot])
                    prog_end = float(selected_program.end_ts if selected_program.end_ts is not None else prog_start + selected_program.duration_minutes * 60)
                    duration = max(60.0, prog_end - prog_start)
                    elapsed = max(0.0, min(1.0, (now_ts - prog_start) / duration))
                else:
                    elapsed = 0.0
                filled = int(round(elapsed * bar_w))
                bar = "#" * filled + "-" * (bar_w - filled)
                is_current_program = float(selected_program.start_ts or slot_starts[selected_slot]) <= now_ts < float(selected_program.end_ts or (slot_starts[selected_slot] + SLOT_SECONDS))
                progress_text = f"{'NOW' if is_current_program else 'UPCOMING'} [{bar}] {int(round(elapsed * 100)):3d}%"
            lines = _guide_selected_lines(
                item, max(4, iw), news_snapshot,
                program=selected_program, selected_slot=selected_slot,
                vulnwatch_status=vulnwatch_status,
                vulnwatch_snapshot=vulnwatch_snapshot,
                progress_text=progress_text,
                now_ts=now_ts,
            )
            if lines and display_width(lines[0][0]) > iw and t >= 1.2:
                title = lines[0][0]
                title_cells = max(1, iw - 1)
                text = title + "   "
                offset = int((t - 1.2) * 3.0) % max(1, len(text))
                marquee = (text + text)[offset:offset + title_cells]
                lines[0] = (marquee, lines[0][1])
            max_lines = ih - header_drawn
            for row_i, (text, style) in enumerate(lines[:max_lines]):
                clean = text
                while display_width(clean) > iw:
                    clean = clean[:-1]
                frame.text(ix, iy + header_drawn + row_i, clean, style, max_width=iw)

    # ---- divider and full-width satellite program grid ------------------
    divider_y = int(metrics["divider_y"])
    frame.hline(divider_y, 0, w - 1, "═" if not ascii_only else "=", GUIDE_CYAN)
    list_header_y = int(metrics["list_header_y"])
    list_top = int(metrics["list_top"])
    visible = int(metrics["visible"])
    row_h = max(1, int(metrics.get("row_h", 1)))
    footer_y = int(metrics["footer_y"])
    vchar = "|" if ascii_only else "│"
    left_x = int(grid_layout["left_border_x"])
    channel_x = int(grid_layout["channel_x"])
    channel_w = int(grid_layout["channel_w"])
    channel_sep_x = int(grid_layout["channel_sep_x"])
    sep_positions = [left_x, channel_sep_x] + [int(col["sep_x"]) for col in columns]
    start = _guide_scroll_window(total, visible, selected, scroll_offset)
    more_above = start > 0
    more_below = start + visible < total

    # Classic column heading row: CHANNEL on the left, half-hour times across.
    frame.fill(0, list_header_y, w, 1, " ", GUIDE)
    for sx in sep_positions:
        if 0 <= sx < w:
            frame.put(sx, list_header_y, vchar, GUIDE_CYAN)
    if more_above:
        scroll_char = "^" if ascii_only else "▲"
        scroll_style = GUIDE_GOLD
    elif more_below:
        scroll_char = "v" if ascii_only else "▼"
        scroll_style = GUIDE_CYAN
    else:
        scroll_char = " "
        scroll_style = GUIDE_DIM
    frame.put(channel_x, list_header_y, scroll_char, scroll_style)
    frame.text(channel_x + 1, list_header_y, "CHANNEL", GUIDE_DIM, max_width=max(0, channel_w - 1))
    for c_idx, col in enumerate(columns):
        cx = int(col["x"])
        cw = int(col["width"])
        label = format_slot_time(slot_starts[c_idx])
        if time.localtime(slot_starts[c_idx]).tm_yday != time.localtime(now_ts).tm_yday or time.localtime(slot_starts[c_idx]).tm_year != time.localtime(now_ts).tm_year:
            label = time.strftime("%b %d ", time.localtime(slot_starts[c_idx])) + label
        if c_idx == 0 and timeline_offset_slots == 0 and len(label) + 4 <= cw:
            label += " NOW"
        while display_width(label) > cw:
            label = label[:-1]
        lx = cx + max(0, (cw - display_width(label)) // 2)
        time_style = GUIDE_GOLD if c_idx == selected_slot else GUIDE_CYAN
        frame.text(lx, list_header_y, label, time_style, max_width=cw)

    timeline_start = float(slot_starts[0])
    timeline_end = float(slot_starts[-1]) + SLOT_SECONDS
    timeline_x = int(grid_layout["time_x"])
    timeline_width = max(1, w - timeline_x)
    timeline_seconds = max(1.0, timeline_end - timeline_start)
    now_x = timeline_x + max(0, min(timeline_width - 1, int((now_ts - timeline_start) / timeline_seconds * timeline_width)))
    # Program cards use their real interval, so a two-hour feature occupies one
    # uninterrupted span instead of repeating its title at each half-hour mark.
    for row_i in range(visible):
        idx = start + row_i
        if idx >= total:
            break
        entry = items[idx]
        key = entry["key"]
        row_programs = schedule_rows.get(key) or [current_program(entry, now_ts)] * slot_count
        is_sel = idx == selected
        playing = key == current_key and key != "vulnwatch"
        y0 = list_top + row_i * row_h
        for line in range(row_h):
            y = y0 + line
            if y >= footer_y:
                break
            if is_sel:
                frame.fill(channel_x, y, channel_w, 1, " ", SELECT_BAR)
            ch_style = SELECT_BAR if is_sel else (GUIDE_CYAN if key == "vulnwatch" else (GUIDE_GOLD if playing else GUIDE))
            if line == 0:
                marker = " "
                if is_sel:
                    marker = ">" if ascii_only else "►"
                elif playing:
                    marker = "O" if ascii_only else "●"
                station_w = max(1, channel_w - 4)
                station_text = station_id(entry)[:station_w].ljust(station_w)
                ch_text = f"{marker}{_guide_number(entry):>2} {station_text}"[:channel_w]
                frame.text(channel_x, y, ch_text, ch_style, max_width=channel_w)
            elif line == 1:
                name_style = SELECT_BAR if is_sel else GUIDE_DIM
                frame.text(channel_x + 1, y, str(entry.get("name", "")).upper(), name_style, max_width=max(0, channel_w - 1))
        seen = set()
        for c_idx, prog in enumerate(row_programs):
            p_start = float(prog.start_ts if prog.start_ts is not None else slot_starts[c_idx])
            p_end = float(prog.end_ts if prog.end_ts is not None else p_start + SLOT_SECONDS)
            identity = (p_start, p_end, prog.title, prog.source, prog.actual)
            if identity in seen or p_end <= timeline_start or p_start >= timeline_end:
                continue
            seen.add(identity)
            left = timeline_x + int(max(0.0, min(1.0, (p_start - timeline_start) / timeline_seconds)) * timeline_width)
            right = timeline_x + int(max(0.0, min(1.0, (p_end - timeline_start) / timeline_seconds)) * timeline_width + 0.999)
            left = max(timeline_x, min(w - 1, left))
            right = max(left + 1, min(w, right))
            if right <= left:
                continue
            selected_start = float(slot_starts[selected_slot])
            selected_end = selected_start + SLOT_SECONDS
            highlight = is_sel and p_start < selected_end and p_end > selected_start
            p_style = SELECT_BAR if highlight else (GUIDE_GOLD if prog.actual else GUIDE)
            for line in range(row_h):
                y = y0 + line
                if y >= footer_y:
                    break
                frame.fill(left, y, right - left, 1, " ", p_style)
                if line == 0:
                    frame.text(left + 1, y, prog.title, p_style, max_width=max(0, right - left - 2))
                elif line == 1:
                    start_label = format_slot_time(p_start).replace(" AM", "a").replace(" PM", "p")
                    end_label = format_slot_time(p_end).replace(" AM", "a").replace(" PM", "p")
                    frame.text(left + 1, y, f"{start_label} – {end_label}", p_style, max_width=max(0, right - left - 2))
        # The current-time marker runs through the schedule and points to the
        # same position shown by the live clock in the timeline header.
        if timeline_start <= now_ts <= timeline_end:
            frame.put(now_x, divider_y, "▼" if not ascii_only else "v", GUIDE_GOLD)

    # ---- footer: classic remote hints + position indicator --------------
    frame.fill(0, footer_y, w, 1, " ", GUIDE)
    page = f"{selected + 1}/{total}"
    has_page = w >= len(page) + 12
    if has_page:
        frame.text(w - len(page) - 1, footer_y, page, GUIDE_GOLD, max_width=len(page))
    avail = w - (len(page) + 3 if has_page else 2)
    hints = (
        "CH ▲▼ TIME ◄► ENTER WATCH A AMBIENT M AMBIENT MODE ESC BACK DIGITS JUMP S SHUF H HUD Q QUIT",
        "CH ▲▼ TIME ◄► ENTER WATCH A AMBIENT M MODE ESC BACK DIGITS JUMP Q QUIT",
        "CH ▲▼ TIME ◄► ENTER WATCH ESC BACK DIGITS JUMP S SHUF H HUD Q QUIT",
        "CH ▲▼ TIME ◄► ENTER WATCH A AMBIENT M MODE ESC BACK S SHUF Q QUIT",
        "CH ▲▼ TIME ◄► ENTER WATCH ESC BACK S SHUF Q QUIT",
        "CH ▲▼ TIME ◄► ENTER WATCH P PREVIEW ESC BACK Q QUIT",
        "ENTER WATCH  ESC BACK  Q QUIT",
        "ENTER ESC",
        "",
    ) if not ascii_only else (
        "CH ^v TIME <> ENTER WATCH A AMBIENT M AMBIENT MODE ESC BACK DIGITS JUMP S SHUF H HUD Q QUIT",
        "CH ^v TIME <> ENTER WATCH A AMBIENT M MODE ESC BACK DIGITS JUMP Q QUIT",
        "CH ^v TIME <> ENTER WATCH ESC BACK DIGITS JUMP S SHUF H HUD Q QUIT",
        "CH ^v TIME <> ENTER WATCH A AMBIENT M MODE ESC BACK S SHUF Q QUIT",
        "CH ^v TIME <> ENTER WATCH ESC BACK S SHUF Q QUIT",
        "CH ^v TIME <> ENTER WATCH P PREVIEW ESC BACK Q QUIT",
        "ENTER WATCH  ESC BACK  Q QUIT",
        "ENTER ESC",
        "",
    )
    hint = next((hint for hint in hints if display_width(hint) <= avail), "")
    if hint:
        hx = max(1, (w - display_width(hint) - (len(page) + 1 if has_page else 0)) // 2)
        frame.text(hx, footer_y, hint, GUIDE_CYAN, max_width=max(0, avail))


# ---------------------------------------------------------------------------
# HUD, joke banner, toast, and pause overlay
# ---------------------------------------------------------------------------


def _blit_black(frame: Frame, x: int, y: int, width: int, height: int) -> None:
    x0 = max(0, int(x))
    y0 = max(0, int(y))
    x1 = min(frame.w, int(x + width))
    y1 = min(frame.h, int(y + height))
    if x0 < x1 and y0 < y1:
        frame.fill(x0, y0, x1 - x0, y1 - y0, " ", DEFAULT)


def draw_hud(
    frame: Frame,
    controller: ShowController,
    paused: bool,
    speed: float,
    remaining: Optional[float],
    profile: str = DEFAULT_PERFORMANCE_MODE,
    fps: int = 12,
    measured_fps: Optional[float] = None,
    cpu_percent: Optional[float] = None,
    diagnostics: bool = False,
) -> None:
    """Draw the golden television chrome.

    Top-left: the golden MattFlix brand.  Top-right: channel number and title.
    Bottom-left: live status.  Bottom-right: performance/channel mode.  A
    compact telemetry strip and a control hint sit between them when space
    allows.  Diagnostics adds measured FPS and estimated CPU use.
    """
    vp = frame.viewport
    w, h = vp.width, vp.height
    if w < 12 or h < 1:
        return
    info = channel_info(controller.channel_key)
    channel_key = info["key"]
    shuffle = controller.in_shuffle
    remaining_shuffle = max(0, int(round(controller.shuffle_interval - controller.shuffle_elapsed)))
    title = f"CH {int(info['number']):02d} · {info['name']}"
    mode_text = MODE_LABELS.get(channel_key, "TV MODE ENABLED")
    live_name = LIVE_LABELS.get(channel_key, info["name"])
    if shuffle:
        live_name = f"{live_name} · NEXT {remaining_shuffle}s"
        mode_text = "SHUFFLE MODE ENABLED"
    perf_name = profile.upper() if profile in PERFORMANCE_MODES else "CUSTOM"
    perf_text = performance_label(profile, fps)

    # ---- Top row: golden brand (left), telemetry (middle), channel (right).
    frame.hline(0, 0, w - 1, " ", DEFAULT)
    brand = "▶ MATTFLIX"
    x = 1 if w >= 4 else 0
    if w >= len(brand) + 2:
        x = frame.text(x, 0, brand, YELLOW, max_width=w)
        brand_right = x
    else:
        brand_right = frame.text(0, 0, brand, YELLOW, max_width=w)

    laser_on = controller.laser_active
    tele_parts: List[Tuple[str, int]] = [(perf_text + "  ", CYAN), ("SPEED ", SKY), (_format_speed(speed), CYAN)]
    if remaining is not None:
        tele_parts.extend([("  LEFT ", SKY), (_format_clock(remaining), WHITE)])
    else:
        tele_parts.extend([("  ", DEFAULT), ("LIVE", WHITE)])
    tele_parts.extend([("  LASER ", SKY), ("ON" if laser_on else "OFF", YELLOW if laser_on else DIM)])
    if paused:
        tele_parts.extend([("  ", DEFAULT), ("PAUSED", RED)])
    if diagnostics and measured_fps is not None and cpu_percent is not None:
        tele_parts.extend([("  ", DEFAULT), (f"{measured_fps:.1f}FPS  CPU {cpu_percent:.0f}%", GREEN)])
    telemetry = "".join(text for text, _ in tele_parts)

    title_right = w - 1
    if w >= len(title) + 2:
        title_x = w - len(title) - 1
        # Golden channel number, pale title, all in the upper-right corner.
        frame.text(title_x, 0, title, YELLOW, max_width=len(title))
        title_right = title_x - 1
        # Mark the channel number itself in bright gold and the title in white.
        frame.text(title_x, 0, title[:5], YELLOW, max_width=5)
        frame.text(title_x + 5, 0, title[5:], WHITE, max_width=w - title_x - 5)
    else:
        # Very narrow: show as much of the channel title as fits.
        title_x = max(0, w - len(title))
        frame.text(title_x, 0, title[: w - title_x], YELLOW, max_width=w - title_x)
        title_right = title_x - 1

    # Fit the telemetry between the brand and the channel title when possible.
    tele_x = title_right - len(telemetry) - 1
    if tele_x > brand_right + 1:
        tx = tele_x
        for text, style in tele_parts:
            tx = frame.text(tx, 0, text, style, max_width=title_right)
    else:
        short_parts = [(perf_text + "  ", CYAN), ("SPEED ", SKY), (_format_speed(speed), CYAN)]
        if remaining is not None:
            short_parts.extend([("  LEFT ", SKY), (_format_clock(remaining), WHITE)])
        if diagnostics and measured_fps is not None and cpu_percent is not None:
            short_parts.extend([("  ", DEFAULT), (f"{measured_fps:.0f}F {cpu_percent:.0f}%", GREEN)])
        short_telemetry = "".join(text for text, _ in short_parts)
        sx = title_right - len(short_telemetry) - 1
        if sx > brand_right + 1:
            tx = sx
            for text, style in short_parts:
                tx = frame.text(tx, 0, text, style, max_width=title_right)

    # ---- Bottom row: live status (left), hint (middle), mode (right).
    # Live TV reserves the bottom rows for subtitles, so its HUD leaves them
    # untouched; the stream's caption label and status use that space.
    if h >= 2 and channel_key not in LIVE_CHANNEL_META_BY_KEY and channel_key not in CINEMA_ACTIVE_KEYS:
        frame.hline(h - 1, 0, w - 1, " ", DEFAULT)
        bottom = h - 1
        # Live status.
        live_parts: List[Tuple[str, int]] = [
            ("● ", RED), ("LIVE", WHITE), (" · ", SKY), (live_name, WHITE),
        ]
        live_text = "".join(text for text, _ in live_parts)
        live_x = 1
        lx = live_x
        for text, style in live_parts:
            lx = frame.text(lx, bottom, text, style, max_width=w)
        live_end = live_x + len(live_text)

        # Mode indicator, right aligned.  Show the performance profile when
        # it fits with the live caption; otherwise keep the channel mode.
        right_text = mode_text
        full_mode = perf_name + " · " + mode_text
        if w - len(full_mode) - 1 >= live_end + 1:
            right_text = full_mode
        mode_x = w - len(right_text) - 1
        if mode_x >= live_end + 1:
            frame.text(mode_x, bottom, right_text, YELLOW, max_width=w)
            mode_start = mode_x
        else:
            mode_start = w

        # Optional control hint, only when it fits cleanly between the captions.
        available = mode_start - live_end - 4
        medium_hint = "↑↓ CH  ←→ GUIDE  G HOME  S SHUF  SPACE  H HUD  Q QUIT"
        short_hint = "S SHUF  H HUD  Q QUIT"
        hint = medium_hint if len(medium_hint) <= available else (short_hint if len(short_hint) <= available else "")
        if hint:
            hint_x = live_end + 2 + max(0, (available - len(hint)) // 2)
            frame.text(hint_x, bottom, hint, SKY, max_width=max(0, mode_start - hint_x - 2))

    # "Previously on MattFlix..." banner during shuffle transitions.
    if controller.joke_text and controller.joke_timer > 0 and w >= 22 and h >= 7:
        header = "Previously on MattFlix..."
        max_text = max(12, min(62, w - 8))
        joke_lines = textwrap.wrap(controller.joke_text, width=max_text)[:2]
        inner = max([len(header)] + [len(line) for line in joke_lines])
        bw = min(w - 2, inner + 4)
        bh = 2 + len(joke_lines)
        bx = max(1, (w - bw) // 2)
        by = max(2, h - 2 - bh)
        _blit_black(frame, bx, by, bw, bh)
        frame.box(bx, by, bw, bh, YELLOW, double=False)
        _inner_text(frame, bx + 2, bw - 4, by + 1, header[: bw - 4], YELLOW)
        for i, line in enumerate(joke_lines):
            _inner_text(frame, bx + 2, bw - 4, by + 2 + i, line[: bw - 4], WHITE)
    elif controller.joke_timer <= 0:
        controller.joke_text = None

    # Pause overlay.
    if paused and w >= 16 and h >= 7:
        label = "PAUSED  -  SPACE TO RESUME" if w >= 34 else "PAUSED"
        bw = min(w - 2, len(label) + 6)
        bh = 3
        bx = max(0, (w - bw) // 2)
        by = max(1, (h - bh) // 2)
        _blit_black(frame, bx, by, bw, bh)
        frame.box(bx, by, bw, bh, YELLOW, double=False)
        _inner_text(frame, bx + 2, bw - 4, by + 1, label[: bw - 4], YELLOW)


def draw_toast(frame: Frame, text: str) -> None:
    w, h = frame.w, frame.h
    if not text or w < len(text) + 4 or h < 3:
        return
    clean = text[: w - 4]
    x = (w - len(clean)) // 2
    y = h - 2
    _blit_black(frame, x - 1, y, len(clean) + 2, 1)
    frame.text(x, y, clean, YELLOW)


def draw_channel_banner(
    frame: Frame,
    key: str,
    program: Optional[Program] = None,
    now_ts: Optional[float] = None,
    ascii_only: bool = False,
    schedule_provider: Any = None,
) -> None:
    """Draw a classic early-2000s satellite-receiver channel information banner."""
    w, h = frame.w, frame.h
    if w < 34 or h < 9:
        return
    ascii_only = bool(ascii_only or frame.ascii_only)
    try:
        if key == "shuffle":
            info = SHUFFLE_INFO
        elif key == "vulnwatch":
            info = VULNWATCH_INFO
        else:
            info = channel_info(key)
    except KeyError:
        return
    ts = time.time() if now_ts is None else float(now_ts)
    if program is None:
        program = current_program(info, ts, provider=schedule_provider)
    if info.get("number"):
        try:
            num = f"{int(info['number']):02d}"
        except (TypeError, ValueError):
            num = "00"
    else:
        num = "S"
    station = station_id(info)
    bw = min(76, max(34, w - 2))
    bh = 4
    x = max(1, (w - bw) // 2)
    y = max(1, h - bh - 2)
    if (key in LIVE_CHANNEL_META_BY_KEY or key in CINEMA_ACTIVE_KEYS) and h >= bh + 4:
        # Keep live/cinema captions in the bottom rows unobstructed by the banner.
        y = 2
    frame.fill(x, y, bw, bh, " ", NAVY)
    frame.box(x, y, bw, bh, NAVY_GOLD, double=False)
    badge_w = min(12, max(9, bw // 6))
    badge_x = x + 1
    frame.fill(badge_x, y + 1, badge_w, bh - 2, " ", SELECT_BAR)
    channel_tag = (f"CH {num}" if num != "S" else "SHUF")[:badge_w]
    frame.text(badge_x + max(0, (badge_w - len(channel_tag)) // 2), y + 1, channel_tag, SELECT_BAR, max_width=badge_w)
    frame.text(badge_x + max(0, (badge_w - len(station)) // 2), y + 2, station, SELECT_BAR, max_width=badge_w)
    content_x = badge_x + badge_w + 1
    content_right = x + bw - 2
    content_w = max(0, content_right - content_x + 1)
    if content_w <= 0:
        return
    title = str(info.get("name") or "").upper()
    clock = time.strftime("%I:%M %p", time.localtime(ts)).lstrip("0")
    show_clock = len(clock) + 3 <= content_w
    title_w = content_w - (len(clock) + 2 if show_clock else 0)
    frame.text(content_x, y + 1, title, NAVY_GOLD, max_width=title_w)
    if show_clock:
        frame.text(content_right - len(clock) + 1, y + 1, clock, NAVY_CYAN, max_width=len(clock))
    if key in LIVE_CHANNEL_META_BY_KEY:
        provider = str(info.get("provider") or "PUBLIC LIVE SOURCE").upper()
        program_line = f"LIVE TV - {provider}"
        line_style = NAVY_CYAN
    else:
        program_line = (
            f"{program.title} - {'Verified schedule' if program.actual else 'Estimated schedule'}"
            f" - {int(program.duration_minutes)} MIN"
        )
        line_style = NAVY_CYAN if program.actual else NAVY
    frame.text(content_x, y + 2, program_line, line_style, max_width=content_w)


def draw_battery_notification(
    frame: Frame,
    notification: Optional[BatteryNotification],
    ascii_only: bool = False,
) -> None:
    """Draw a compact Roku-style battery notification in the upper-right corner."""
    if notification is None:
        return
    w, h = frame.w, frame.h
    if w < 16 or h < 4:
        return
    ascii_only = bool(ascii_only or frame.ascii_only)
    kind = str(getattr(notification, "kind", ""))
    title = sanitize_text(str(getattr(notification, "title", "SPOTLIGHT")), 24).strip().upper() or "SPOTLIGHT"
    body = sanitize_text(str(getattr(notification, "body", "")), 120).strip() or "Battery update"
    accent = {
        "connection": GREEN,
        "disconnection": YELLOW,
        "charging": CYAN,
        "low": YELLOW,
        "critical": RED,
        "percentage": CYAN,
    }.get(kind, YELLOW)
    if kind == "critical":
        body_style = RED
    elif kind == "low" or kind == "disconnection":
        body_style = YELLOW
    elif kind == "charging":
        body_style = CYAN
    else:
        body_style = WHITE

    panel_max = min(30, max(18, w - 2))
    content_w = max(8, panel_max - 4)
    body_lines = textwrap.wrap(body, width=content_w) or [body]
    body_lines = body_lines[:2]
    if len(body_lines) == 1:
        content_len = max(len(title), len(body_lines[0]))
    else:
        content_len = max([len(title)] + [len(line) for line in body_lines])
    pw = min(panel_max, max(20, content_len + 4), w - 2)
    if pw < 12:
        return
    ph = 3 + len(body_lines)
    y = 2 if h >= 10 else 1
    if y + ph > h:
        y = max(0, h - ph)
    if y + ph > h:
        return
    x = w - pw - 1
    if x < 0:
        return
    _blit_black(frame, x, y, pw, ph)
    frame.box(x, y, pw, ph, accent, double=False)
    inner_x = x + 2
    inner_w = max(1, pw - 4)
    frame.text(inner_x, y + 1, title, accent, max_width=inner_w)
    for i, line in enumerate(body_lines):
        frame.text(inner_x, y + 2 + i, line[:inner_w], body_style, max_width=inner_w)


# ---------------------------------------------------------------------------
# Interactive application
# ---------------------------------------------------------------------------


class MattFlixApp:
    """The main animation loop and key handling."""

    def __init__(
        self,
        renderer: Any,
        stdscr: Any,
        *,
        cat_mode: bool,
        mode: str,
        start_channel: Optional[str],
        duration_seconds: Optional[float],
        fps: int,
        speed: float = 1.0,
        jokes: bool = True,
        laser_color: str = "blue",
        vulnwatch: bool = False,
        vulnwatch_status: str = "",
        seed: Optional[int] = None,
        profile: Optional[str] = None,
        open_guide: bool = False,
        hud_diagnostics: bool = False,
        state: Optional[Dict[str, str]] = None,
        state_path: Optional[str] = None,
        spotlight: Any = None,
        spotlight_enabled: bool = False,
        spotlight_double_click_ms: int = DEFAULT_DOUBLE_CLICK_MS,
        news_service: Optional[NewsService] = None,
        news_in_shuffle: bool = True,
        ci_in_shuffle: bool = False,
        news_offline: bool = False,
        battery_monitor: Any = None,
        battery_enabled: Optional[bool] = None,
        schedule_provider: Any = None,
        ambient_mode: bool = False,
        ambient_rotate_minutes: int = 30,
        vulnwatch_feed: Any = None,
        vulnwatch_host: str = "r510",
        vulnwatch_tmux_session: str = "",
        vulnwatch_status_file: str = "",
        guide_channel: Optional[str] = None,
        interactive_notice: float = 0.0,
        cinema_service: Optional[CinemaService] = None,
        open_home: bool = False,
        startup_screen: str = DEFAULT_STARTUP_SCREEN,
        playback_mode: Optional[str] = None,
        playback_session_factory: Any = None,
        player_env: Optional[Dict[str, str]] = None,
        player_socket_dir: Optional[str] = None,
        metadata_service: Any = None,
        youtube_service: Any = None,
        settings_store: Any = None,
        cast_manager: Any = None,
        jellyfin_client: Any = None,
        remote_manager: Any = None,
        native_host_factory: Any = None,
        display_probe: Any = None,
        display_mode: Optional[str] = None,
        display_cell_size: Optional[str] = None,
    ) -> None:
        self.renderer = renderer
        self.stdscr = stdscr
        self.cat_mode = bool(cat_mode)
        self.fps = max(1, min(60, int(fps)))
        if profile is None:
            inferred = next((name for name, value in PERFORMANCE_MODES.items() if value == self.fps), "custom")
            profile = inferred
        self.profile = profile
        self.hud_diagnostics = bool(hud_diagnostics)
        self.duration_sec = duration_seconds
        self.session_elapsed = 0.0
        self.speed = max(SPEED_MIN, min(SPEED_MAX, float(speed)))
        self.paused = False
        self.running = True
        self.ui_visible = not self.cat_mode
        self.toast_text: Optional[str] = None
        self.toast_timer = 0.0
        self.rng = random.Random(seed) if seed is not None else random.Random()
        self._owns_news = news_service is None
        self.news = news_service or NewsService(network_enabled=not bool(news_offline))
        self.news_in_shuffle = bool(news_in_shuffle)
        self.ci_in_shuffle = bool(ci_in_shuffle)
        self.vulnwatch = bool(vulnwatch)
        self.vulnwatch_status = str(vulnwatch_status or "")
        self.vulnwatch_feed = vulnwatch_feed or ReadOnlyVulnWatchFeed(
            host=str(vulnwatch_host or "r510"),
            tmux_session=str(vulnwatch_tmux_session or ""),
            capture_enabled=bool(vulnwatch_tmux_session),
            status_text=self.vulnwatch_status,
            status_file=str(vulnwatch_status_file or ""),
        )
        self.cinema_service = cinema_service or CinemaService()
        self.controller = ShowController(
            renderer.w,
            renderer.h,
            ascii_only=getattr(renderer, "ascii_only", False),
            rng=self.rng,
            mode=mode,
            start_channel=start_channel,
            ui_visible=self.ui_visible,
            jokes=bool(jokes and not self.cat_mode),
            laser_color=laser_color,
            news_service=self.news,
            news_in_shuffle=self.news_in_shuffle,
            ci_in_shuffle=self.ci_in_shuffle,
            vulnwatch_feed=self.vulnwatch_feed,
            vulnwatch_status=self.vulnwatch_status,
            cinema_service=self.cinema_service,
        )
        self.guide_channel = str(guide_channel or "").strip().lower() or None
        self.interactive_notice_timer = max(0.0, float(interactive_notice or 0.0))
        self.guide_open = False
        self.guide_selected = 0
        self.guide_program_col = 0
        self.guide_time_offset_slots = 0
        self.guide_preview_channel: Any = None
        self.guide_preview_identity: Optional[Tuple[Any, ...]] = None
        self.guide_preview_age = 0.0
        self.guide_preview_state = "off"
        self.guide_preview_title = ""
        self.guide_from_key: Optional[str] = None
        self.guide_from_startup = False
        self._guide_scroll: Optional[float] = None
        cinema_provider = CinemaScheduleProvider(self.cinema_service)
        if isinstance(schedule_provider, CombinedScheduleProvider) or schedule_provider is None:
            self.schedule_provider = schedule_provider if schedule_provider is not None else cinema_provider
        else:
            self.schedule_provider = CombinedScheduleProvider(schedule_provider, cinema_provider)
        self.cinema_browser: Optional[CinemaBrowser] = None
        self.media_detail: Optional[MediaDetail] = None
        self.youtube_app: Optional[YouTubeApp] = None
        self.youtube_service = youtube_service
        self.metadata_service = metadata_service
        if metadata_service is not None:
            self.cinema_service.metadata_service = metadata_service
        self.guide_category: Optional[str] = None
        self.ambient_mode = bool(ambient_mode)
        self.ambient_rotate_minutes = int(ambient_rotate_minutes) if int(ambient_rotate_minutes) in (15, 30, 60) else 0
        self.ambient_elapsed = 0.0
        self.ambient_brand_timer = 4.0 if self.ambient_mode else 0.0
        self.channel_banner_key: Optional[str] = None
        self.channel_banner_program: Optional[Program] = None
        self.channel_banner_timer = 0.0
        self.return_to_vulnwatch = False
        self._digit_buffer: Optional[str] = None
        self._digit_deadline = 0.0
        self.channel_entry_timeout = channel_entry_timeout()
        self._previous_channel_key: Optional[str] = None
        self.seed = seed
        self.state_path = state_path
        self.spotlight = spotlight
        self.spotlight_enabled = bool(spotlight_enabled)
        self.spotlight_double_click_ms = int(spotlight_double_click_ms)
        self._spotlight_error: Optional[str] = None
        if battery_enabled is None:
            battery_enabled = bool(spotlight_enabled or battery_monitor is not None)
        self.battery_enabled = bool(battery_enabled)
        self.battery = battery_monitor
        self._battery_started = False
        self._battery_error: Optional[str] = None
        self.battery_snapshot = BatterySnapshot.unavailable("BlueZ battery state not read yet")
        self._battery_active: Optional[BatteryNotification] = None
        self._battery_pending: Deque[BatteryNotification] = deque()
        self._battery_timer = 0.0
        saved = dict(state or {})
        saved_channel = saved.get("last_channel")
        self.last_channel_key = saved_channel if saved_channel in TUNABLE_KEYS else self.controller.channel_key
        saved_previous = saved.get("previous_channel")
        self._previous_channel_key = (
            saved_previous if saved_previous in TUNABLE_KEYS and saved_previous != self.last_channel_key else None
        )
        saved_guide = saved.get("last_guide_key")
        self.last_guide_key = saved_guide if (saved_guide == "vulnwatch" or saved_guide in TUNABLE_KEYS) else None
        saved_startup = saved.get("startup_screen")
        if startup_screen not in STARTUP_SCREENS:
            startup_screen = saved_startup if saved_startup in STARTUP_SCREENS else DEFAULT_STARTUP_SCREEN
        self.startup_screen = startup_screen
        saved_playback = saved.get("playback_mode")
        if not valid_playback_mode(playback_mode):
            playback_mode = saved_playback if valid_playback_mode(saved_playback) else None
        self.playback_mode = normalize_playback_mode(playback_mode, DEFAULT_PLAYBACK_MODE)
        self.playback_session_factory = playback_session_factory
        self._player_env = dict(player_env) if player_env is not None else None
        self._player_socket_dir = player_socket_dir
        if cast_manager is None:
            cast_manager = CastManager(
                playback_availability=lambda mode: detect_player(
                    mode, env=self._player_env, socket_dir=self._player_socket_dir,
                ),
            )
        self._playback_poll_interval = 0.05
        self.playback_chooser_open = False
        self.playback_chooser_selected = 0
        self.playback_chooser_context = "live"
        self.last_playback_result: Optional[PlaybackResult] = None
        self._native_active = False
        self._native_host_factory = native_host_factory
        self._sshfs_mounts: List[Any] = []
        self.last_native_action: Tuple[str, str] = ("exit", "")
        self.settings_store = settings_store if settings_store is not None else AppSettingsStore()
        try:
            self.app_settings = self.settings_store.load()
        except Exception:
            self.app_settings = None
        if self.app_settings is None:
            from app_settings import AppSettings
            self.app_settings = AppSettings()
        self._display_probe = display_probe
        self._display_mode_override = (
            normalize_geometry_mode(display_mode) if display_mode is not None else ""
        )
        _cell = normalize_cell_size(display_cell_size)
        self._display_cell_override = _cell if display_cell_size is not None and _cell != "auto" else ""
        self._display_calibration_enabled = bool(
            isinstance(renderer, CursesRenderer) or display_probe is not None
        )
        self.display_geometry: Optional[DisplayGeometry] = None
        self._display_signature: Optional[Tuple[Any, ...]] = None
        self._display_probe_interval = 1.0
        self._last_display_probe = -1e9
        self.up_next = UpNextController()
        self._up_next_source_movie_id = ""
        self._still_watching_next_movie: Any = None
        self._still_watching_source_movie: Any = None
        self.discover_engine: Any = None
        self.discover_screen: Any = None
        self.acquisition_queue: Any = None
        self.cast_manager = cast_manager
        self.jellyfin_client = jellyfin_client
        self.remote_manager = remote_manager if remote_manager is not None else RemoteManager()
        self.remote_wizard: Any = None
        self.metadata_review_service: Any = None
        self.metadata_review_screen: Any = None
        self.play_on_screen: Any = None
        self._settings_clear_confirm = False
        self._youtube_config_input: Optional[Dict[str, Any]] = None
        self._youtube_signin_active = False
        self._playback_destination_override = ""
        self.continuous_watch_seconds = 0.0
        self.sleep_timer_deadline: Optional[float] = None
        self.home_settings_page = 0
        if int(self.app_settings.sleep_timer_minutes or 0) > 0:
            self.sleep_timer_deadline = time.monotonic() + int(self.app_settings.sleep_timer_minutes) * 60.0
        self.home_open = bool(open_home and not self.cat_mode)
        self.home_selected = 0
        self.home_settings_open = False
        self.home_settings_selected = 0
        self.home_from_startup = bool(open_home and not self.cat_mode)
        self._home_shelves_cache: Optional[Dict[str, str]] = None
        self._pacer = FramePacer(self.fps)
        if self._display_calibration_enabled:
            try:
                self.recalibrate_display(reason="startup", notify=False)
            except Exception:
                pass
        self._measured_fps = 0.0
        self._cpu_percent = 0.0
        self._cpu_last_wall = time.monotonic()
        self._cpu_last_cpu = time.process_time()
        self._max_key_latency_ms = 0.0
        self.last_run_stats: Dict[str, Any] = {}
        if self.home_open:
            if open_guide:
                self.home_open = False
                self.open_guide(initial=True)
            else:
                self.controller.suspend()
        elif open_guide and not self.cat_mode:
            self.open_guide(initial=True)

    # -- feedback ------------------------------------------------------------

    def notify(self, text: str, seconds: float = 1.6) -> None:
        if self.cat_mode or not self.ui_visible:
            return
        self.toast_text = text
        self.toast_timer = float(seconds)

    def _start_battery(self) -> None:
        if not self.battery_enabled or self.cat_mode:
            return
        if self.battery is None:
            self.battery = BatteryMonitor()
        starter = getattr(self.battery, "start", None)
        if callable(starter):
            try:
                starter()
                self._battery_started = True
            except Exception as exc:
                self._battery_error = str(exc)
                self.battery = None

    def _stop_battery(self) -> None:
        monitor = self.battery
        if monitor is None or not self._battery_started:
            return
        stopper = getattr(monitor, "stop", None)
        if callable(stopper):
            try:
                stopper()
            except Exception:
                pass
        self._battery_started = False

    def _poll_battery(self) -> None:
        monitor = self.battery
        if not self.battery_enabled or self.cat_mode or monitor is None:
            return
        getter = getattr(monitor, "snapshot", None)
        if callable(getter):
            try:
                snapshot = getter()
            except Exception:
                snapshot = None
            if isinstance(snapshot, BatterySnapshot):
                self.battery_snapshot = snapshot
        drainer = getattr(monitor, "drain_notifications", None)
        if callable(drainer):
            try:
                events = drainer() or []
            except Exception:
                events = []
            for event in events:
                if isinstance(event, BatteryNotification):
                    self._queue_battery_notification(event)

    def _queue_battery_notification(self, event: BatteryNotification) -> None:
        if self.cat_mode or not self.ui_visible or event is None:
            return
        key = lambda item: (item.kind, item.body)
        if self._battery_active is not None and key(self._battery_active) == key(event):
            return
        if any(key(item) == key(event) for item in self._battery_pending):
            return
        if self._battery_active is None:
            self._battery_active = event
            self._battery_timer = float(event.duration)
            return
        if len(self._battery_pending) >= 3:
            self._battery_pending.popleft()
        self._battery_pending.append(event)

    def _update_banner(self, real_dt: float) -> None:
        if self.channel_banner_timer > 0:
            self.channel_banner_timer = max(0.0, self.channel_banner_timer - max(0.0, float(real_dt)))
            if self.channel_banner_timer <= 0:
                self.channel_banner_key = None
                self.channel_banner_program = None

    def _tick_battery_notification(self, real_dt: float) -> None:
        if self._battery_active is None:
            if self._battery_pending:
                self._battery_active = self._battery_pending.popleft()
                self._battery_timer = float(self._battery_active.duration)
            return
        self._battery_timer = max(0.0, self._battery_timer - max(0.0, float(real_dt)))
        if self._battery_timer <= 0:
            if self._battery_pending:
                self._battery_active = self._battery_pending.popleft()
                self._battery_timer = float(self._battery_active.duration)
            else:
                self._battery_active = None
                self._battery_timer = 0.0

    def current_battery_notification(self) -> Optional[BatteryNotification]:
        if self._battery_active is not None and self._battery_timer > 0:
            return self._battery_active
        return None

    def _remaining(self) -> Optional[float]:
        if self.duration_sec is None:
            return None
        return max(0.0, self.duration_sec - self.session_elapsed)

    # -- Midnight Home launcher ----------------------------------------------

    def home_preview_key(self) -> str:
        app = HOME_APPS[self.home_selected]
        if app.get("status") == "planned":
            return ""
        key = str(app.get("preview") or "")
        if key == "current":
            current = self.controller.channel_key
            if current in TUNABLE_KEYS:
                return current
            return self.last_channel_key if self.last_channel_key in TUNABLE_KEYS else "mice"
        return key if key in TUNABLE_KEYS else ""

    def _home_shelves(self) -> Dict[str, str]:
        if self._home_shelves_cache is not None:
            return self._home_shelves_cache
        result: Dict[str, str] = {
            "continue": "NOTHING IN PROGRESS",
            "recent": "NO RECENT WATCHES",
            "favorites": "NO FAVORITES YET",
        }
        state = getattr(self.cinema_service, "state", None)
        try:
            progress = getattr(state, "progress", {}) or {}
            active = [
                item for item in progress.values()
                if isinstance(item, dict) and not item.get("finished")
                and float(item.get("position") or 0.0) >= 5.0
            ]
            if active:
                result["continue"] = f"{len(active)} MOVIE{'S' if len(active) != 1 else ''} IN PROGRESS"
            recent = getattr(state, "recent", []) or []
            if recent:
                result["recent"] = f"{len(recent)} RECENT MOVIE{'S' if len(recent) != 1 else ''}"
            favorites = getattr(state, "favorites", []) or []
            if favorites:
                result["favorites"] = f"{len(favorites)} FAVORITE{'S' if len(favorites) != 1 else ''}"
        except Exception:
            pass
        self._home_shelves_cache = result
        return result

    def _home_preview_drawer(self, frame: Frame, key: str, x: int, y: int, w: int, h: int, t: float) -> None:
        snapshot = self.news.snapshot() if key == "news" else None
        vuln_snapshot = None
        if key == "vulnwatch" and self.vulnwatch_feed is not None:
            try:
                vuln_snapshot = self.vulnwatch_feed.snapshot()
            except Exception:
                vuln_snapshot = None
        _draw_guide_preview(
            frame, key, x, y, w, h, t, bool(frame.ascii_only),
            vulnwatch_status=self.vulnwatch_status,
            news_snapshot=snapshot,
            vulnwatch_snapshot=vuln_snapshot,
        )

    def home_context(self, now_ts: float) -> Dict[str, Any]:
        ascii_only = bool(getattr(self.renderer, "ascii_only", False))
        preview_key = self.home_preview_key()
        program_text = "SELECT AN APP"
        channel_label = ""
        if preview_key and preview_key in TUNABLE_KEYS:
            info = channel_info(preview_key)
            try:
                program = current_program(info, now_ts)
                program_text = f"{info['name'].upper()} · {program.marker} {program.title}"
            except Exception:
                program_text = info.get("name", preview_key).upper()
            channel_label = f"CH {int(info['number']):02d} {info['name'].upper()}"
        try:
            full_battery, compact_battery, _status = battery_indicator_texts(
                self.battery_snapshot, ascii_only=ascii_only
            )
            battery_text = full_battery
            if display_width(battery_text) > 18:
                battery_text = compact_battery
        except Exception:
            battery_text = "BAT --"
        try:
            news_status = str(self.news.snapshot().get("status") or "")
        except Exception:
            news_status = ""
        network_labels = {
            "live": "NEWS LIVE",
            "stale": "NEWS CACHE",
            "offline": "NEWS OFFLINE",
            "loading": "NEWS WAIT",
            "disabled": "NEWS OFF",
        }
        network_text = "NETWORK · " + network_labels.get(news_status, "NEWS STANDBY")
        return {
            "clock": _guide_clock(now_ts),
            "battery_text": battery_text,
            "network_text": network_text,
            "program_text": program_text,
            "channel_label": channel_label,
            "shelves": dict(self._home_shelves()),
            "preview_key": preview_key,
            "preview_drawer": self._home_preview_drawer,
            "current_key": self.controller.channel_key,
            "startup_screen": self.startup_screen,
        }

    def open_home(self) -> bool:
        if self.cat_mode:
            return False
        if self.cinema_browser is not None:
            self.close_cinema_browser()
        if self.youtube_app is not None:
            self.close_youtube_app(resume=False)
        if self.guide_open:
            self._stop_guide_preview()
            self.guide_preview_identity = None
            self.guide_open = False
            self.guide_from_startup = False
            self.guide_category = None
        self.home_open = True
        self.home_settings_open = False
        self.playback_chooser_open = False
        self._home_shelves_cache = None
        self._digit_buffer = None
        self._youtube_config_input = None
        self._cancel_youtube_signin()
        self.controller.suspend()
        return True

    def close_home(self, *, resume: bool = True) -> bool:
        if not self.home_open and not self.home_settings_open:
            return False
        self.home_open = False
        self.home_settings_open = False
        self._youtube_config_input = None
        self._cancel_youtube_signin()
        if resume and not self.guide_open and not self.cat_mode:
            self.controller.resume()
        return True

    def _cancel_youtube_signin(self) -> None:
        if self._youtube_signin_active and self.youtube_service is not None:
            try:
                self.youtube_service.cancel_sign_in()
            except Exception:
                pass
        self._youtube_signin_active = False

    def _ensure_youtube_service(self) -> Any:
        if self.youtube_service is None:
            self.youtube_service = YouTubeService()
        return self.youtube_service

    def _settings_youtube_rows(self) -> List[Any]:
        svc = self._ensure_youtube_service()
        signed = bool(svc.signed_in)
        account = (
            "SIGNED IN WITH GOOGLE (READ-ONLY)" if signed
            else "GUEST MODE - NO GOOGLE LOGIN REQUIRED"
        )
        if signed:
            signin_value = "PRESS ENTER TO SIGN OUT"
        elif svc.oauth_configured:
            signin_value = "PRESS ENTER TO SIGN IN"
        else:
            signin_value = "CLIENT ID NOT SET - ENTER"
        authorized = "AVAILABLE IN YOUTUBE WHEN AUTHORIZED" if signed else "SIGN IN WITH GOOGLE TO VIEW"
        return [
            ("ACCOUNT MODE", account),
            ("GOOGLE SIGN-IN (OFFICIAL OAUTH)", signin_value),
            ("YOUTUBE DATA API KEY", "CONFIGURED - ENTER TO CHANGE" if svc.api_key_configured else "NOT SET - ENTER TO CONFIGURE"),
            ("GOOGLE OAUTH CLIENT ID", "CONFIGURED - ENTER TO CHANGE" if svc.oauth_configured else "NOT SET - ENTER TO CONFIGURE"),
            ("GOOGLE OAUTH CLIENT SECRET", "CONFIGURED (OPTIONAL) - ENTER" if svc.oauth_secret_configured else "NOT SET (OPTIONAL) - ENTER"),
            ("SUBSCRIPTIONS", authorized),
            ("PLAYLISTS", authorized),
            ("WATCH LATER", authorized),
            ("PRIVATE LOCAL BOOKMARKS", f"{svc.bookmark_count} SAVED - ENTER TO OPEN"),
            ("PRIVACY", "PRIVATE FILES 0600 - NEVER IN GIT OR LOGS"),
            ("OPEN YOUTUBE APP", "PRESS ENTER"),
            ("BACK TO SETTINGS", "PRESS ENTER"),
        ]

    def _start_youtube_config_input(self, field: str, label: str, *, masked: bool = True) -> None:
        self._ensure_youtube_service()
        self._youtube_config_input = {"field": field, "label": label, "masked": bool(masked), "value": ""}

    def _handle_youtube_config_input_key(self, key: int) -> None:
        inp = self._youtube_config_input
        if not inp:
            return
        if key == 3:
            self._youtube_config_input = None
            self.running = False
            return
        if key == 27:
            self._youtube_config_input = None
            self.notify("CONFIGURATION CHANGE CANCELLED", seconds=2.0)
            return
        if key in (10, 13, curses.KEY_ENTER):
            value = str(inp.get("value") or "").strip()
            field = str(inp.get("field") or "")
            label = str(inp.get("label") or field).upper()
            self._youtube_config_input = None
            if not value:
                self.notify("NO CHANGE - EMPTY VALUE NOT SAVED", seconds=2.2)
                return
            svc = self._ensure_youtube_service()
            try:
                ok = svc.save_config(**{field: value})
            except Exception:
                ok = False
            self.notify(f"{label} SAVED PRIVATELY" if ok else f"{label} COULD NOT BE SAVED", seconds=2.6)
            return
        if key in (curses.KEY_BACKSPACE, 8, 127):
            inp["value"] = str(inp.get("value") or "")[:-1]
            return
        if key == 21:  # Ctrl-U
            inp["value"] = ""
            return
        if 32 <= key <= 126:
            current = str(inp.get("value") or "")
            if len(current) < 400:
                inp["value"] = current + chr(key)

    def _tick_youtube_account(self) -> None:
        if not (self.home_settings_open and self.home_settings_page == 4):
            return
        svc = self.youtube_service
        if svc is None or not self._youtube_signin_active:
            return
        try:
            status, message = svc.poll_sign_in()
        except Exception:
            status, message = "error", "GOOGLE SIGN-IN NOT COMPLETED"
        if status == "signed_in":
            self._youtube_signin_active = False
            self.notify(message or "OFFICIAL GOOGLE SIGN-IN COMPLETE", seconds=3.0)
        elif status in ("error", "cancelled"):
            self._youtube_signin_active = False
            self.notify(message or "GOOGLE SIGN-IN NOT COMPLETED", seconds=3.0)

    def _set_startup_screen(self, screen: str) -> bool:
        if screen not in STARTUP_SCREENS:
            return False
        self.startup_screen = screen
        self._persist_state()
        return True

    def _set_playback_mode(self, mode: str) -> bool:
        if not valid_playback_mode(mode):
            return False
        self.playback_mode = normalize_playback_mode(mode)
        if self.cinema_browser is not None:
            self.cinema_browser.playback_mode = self.playback_mode
        if self.media_detail is not None:
            self.media_detail.playback_mode = self.playback_mode
        self._persist_state()
        return True

    def _playback_availability(self) -> Dict[str, Any]:
        return detect_all_players(env=self._player_env, socket_dir=self._player_socket_dir)

    def _activate_home_item(self) -> None:
        app = HOME_APPS[self.home_selected]
        key = app.get("key", "")
        if app.get("status") == "planned":
            self.notify(f"{app['title']} is not available yet")
            return
        if key == "settings":
            self.home_settings_open = True
            self.home_settings_page = 0
            self.home_settings_selected = next(
                (i for i, (opt_key, _l, _d) in enumerate(STARTUP_OPTIONS) if opt_key == self.startup_screen),
                0,
            )
            return
        self.home_open = False
        self.home_settings_open = False
        if key == "discover":
            self.open_discover()
            return
        if key == "watch_tv":
            self.guide_category = None
            self.open_guide()
            return
        if key == "live_tv":
            self.guide_category = "live"
            self.open_guide()
            return
        if key == "movies":
            self._tune("cinema")
            return
        if key == "youtube":
            self.open_youtube_app()
            return
        if key == "aviation":
            self._tune("aviation_live")
            return
        if key == "ambient":
            self.guide_category = "ambient"
            self.open_guide()
            return
        if key == "bible_classics":
            self.guide_category = "story"
            self.open_guide()
            return
        if key == "my_day":
            self._tune("dailybrief")
            return
        self.controller.resume()

    def _handle_home_key(self, key: int) -> None:
        total = len(HOME_APPS)
        if key in (curses.KEY_UP, ord("k"), ord("K")):
            self.home_selected = (self.home_selected - 1) % total
            return
        if key in (curses.KEY_DOWN, ord("j"), ord("J")):
            self.home_selected = (self.home_selected + 1) % total
            return
        if key == curses.KEY_PPAGE:
            self.home_selected = max(0, self.home_selected - 5)
            return
        if key == curses.KEY_NPAGE:
            self.home_selected = min(total - 1, self.home_selected + 5)
            return
        if key in (curses.KEY_HOME,):
            self.home_selected = 0
            return
        if key in (curses.KEY_END,):
            self.home_selected = total - 1
            return
        if key in (10, 13, curses.KEY_ENTER, ord(" ")):
            self._activate_home_item()
            return
        if key in (27, ord("g"), ord("G")):
            self.close_home()
            return

    def _save_app_settings(self) -> None:
        try:
            self.settings_store.save(self.app_settings)
        except Exception:
            pass

    def _reset_sleep_timer(self) -> None:
        minutes = int(getattr(self.app_settings, "sleep_timer_minutes", 0) or 0)
        self.sleep_timer_deadline = time.monotonic() + minutes * 60.0 if minutes > 0 else None

    # -- display calibration -------------------------------------------------
    def _effective_display_mode(self) -> str:
        return self._display_mode_override or normalize_geometry_mode(
            getattr(self.app_settings, "display_geometry_mode", "auto")
        )

    def _effective_display_cell_size(self) -> str:
        return self._display_cell_override or normalize_cell_size(
            getattr(self.app_settings, "display_cell_size", "auto")
        )

    def _probe_display_geometry(self) -> Optional[DisplayGeometry]:
        mode = self._effective_display_mode()
        cell = self._effective_display_cell_size()
        probe = self._display_probe
        if probe is not None:
            try:
                return probe(mode=mode, cell_size=cell)
            except TypeError:
                try:
                    return probe(mode, cell)
                except TypeError:
                    return probe()
        return detect_geometry(mode=mode, cell_size=cell, apply_size=True)

    def _apply_display_geometry(self, geometry: DisplayGeometry, *, force_redraw: bool = False) -> bool:
        changed = False
        target = (geometry.cols, geometry.rows)
        if (self.renderer.w, self.renderer.h) != target:
            self.renderer.resize(target[0], target[1])
            changed = True
        if (self.controller.w, self.controller.h) != (self.renderer.w, self.renderer.h):
            self.controller.resize(self.renderer.w, self.renderer.h)
            changed = True
        sync = getattr(self.renderer, "sync_size", None)
        if callable(sync):
            try:
                if sync(self.stdscr):
                    changed = True
                    if (self.controller.w, self.controller.h) != (self.renderer.w, self.renderer.h):
                        self.controller.resize(self.renderer.w, self.renderer.h)
            except Exception:
                pass
        if changed or force_redraw:
            redraw = getattr(self.renderer, "force_redraw", None)
            if callable(redraw):
                try:
                    redraw()
                except Exception:
                    pass
        return changed

    def recalibrate_display(
        self, *, reason: str = "manual", notify: bool = True, force_redraw: bool = False,
    ) -> bool:
        """Detect the current monitor/console geometry and repaint cleanly."""
        if self._display_probe is None and not isinstance(self.renderer, CursesRenderer):
            return False
        try:
            geometry = self._probe_display_geometry()
        except Exception:
            geometry = None
        if geometry is None:
            return False
        self.display_geometry = geometry
        self._display_signature = geometry.signature
        self._last_display_probe = time.monotonic()
        clean = force_redraw or reason in ("manual", "recalibrate", "monitor-change", "settings")
        changed = self._apply_display_geometry(geometry, force_redraw=clean)
        if notify:
            self.notify(f"DISPLAY RECALIBRATED: {geometry.label}", 2.0)
        return changed

    def check_display_calibration(self, *, force: bool = False) -> bool:
        """Poll for monitor/font/TTY changes without blocking rendering."""
        if self._display_probe is None and not isinstance(self.renderer, CursesRenderer):
            return False
        now = time.monotonic()
        if not force and (now - self._last_display_probe) < self._display_probe_interval:
            return False
        self._last_display_probe = now
        try:
            geometry = self._probe_display_geometry()
        except Exception:
            geometry = None
        if geometry is None:
            return False
        changed = False
        if geometry.signature != self._display_signature or (
            (self.renderer.w, self.renderer.h) != (geometry.cols, geometry.rows)
        ):
            self.display_geometry = geometry
            self._display_signature = geometry.signature
            changed = self._apply_display_geometry(geometry, force_redraw=True)
            if changed:
                self.notify(f"DISPLAY RECALIBRATED: {geometry.label}", 2.0)
        return changed

    def _settings_display_rows(self) -> List[Any]:
        geo = self.display_geometry
        mode = format_setting(self.app_settings, "display_geometry_mode")
        cell = format_setting(self.app_settings, "display_cell_size")
        if geo is not None:
            monitor = (
                f"{geo.framebuffer[0]}x{geo.framebuffer[1]} FRAMEBUFFER"
                if geo.framebuffer else f"{geo.label} TERMINAL"
            )
            font = (
                f"{geo.font_cell[0]}x{geo.font_cell[1]} CELL"
                if geo.font_cell else "AUTO"
            )
            detected = format_geometry(geo)
        else:
            monitor = "PRESS RECALIBRATE TO DETECT"
            font = "AUTO"
            detected = "NOT DETECTED YET"
        rows: List[Any] = [
            ("CONSOLE GEOMETRY MODE", mode),
            ("CONSOLE CELL SIZE OVERRIDE", cell),
            ("DISPLAY / FRAMEBUFFER", monitor),
            ("CONSOLE FONT", font),
            ("DETECTED GEOMETRY", detected),
            ("ACTIVE VIEWPORT", f"{self.renderer.w}x{self.renderer.h}"),
            ("RECALIBRATE DISPLAY NOW", "PRESS ENTER"),
            ("BACK TO AUTOPLAY SETTINGS", "PRESS ENTER"),
        ]
        return rows

    def _apply_display_setting(self, index: int) -> None:
        if index == 0:
            cycle_setting(self.app_settings, "display_geometry_mode")
            self._save_app_settings()
            self.recalibrate_display(reason="settings", notify=False)
            self.notify(
                "CONSOLE GEOMETRY: " + format_setting(self.app_settings, "display_geometry_mode"),
                seconds=2.2,
            )
            return
        if index == 1:
            cycle_setting(self.app_settings, "display_cell_size")
            self._save_app_settings()
            self.recalibrate_display(reason="settings", notify=False)
            self.notify(
                "CONSOLE CELL SIZE: " + format_setting(self.app_settings, "display_cell_size"),
                seconds=2.2,
            )
            return
        if index in (2, 3, 4, 5, 6):
            changed = self.recalibrate_display(reason="recalibrate", notify=False)
            geo = self.display_geometry
            if geo is None:
                self.notify("DISPLAY GEOMETRY UNAVAILABLE", seconds=2.2)
            else:
                self.notify(
                    ("DISPLAY RECALIBRATED: " if changed else "DISPLAY READY: ") + geo.label,
                    seconds=2.2,
                )
            return
        if index == 7:
            self._set_settings_page(1)
            return

    def _settings_cast_rows(self) -> List[Any]:
        return [
            ("DEFAULT DESTINATION", self._destination_label()),
            ("STREAMING QUALITY", str(getattr(self.app_settings, "preferred_quality", "auto")).upper()),
            ("DIRECT PLAY PREFERENCE", "ON" if getattr(self.app_settings, "direct_play", True) else "OFF"),
            ("TRANSCODING LIMIT", f"{int(getattr(self.app_settings, 'max_transcodes', 1) or 1)} CONCURRENT"),
            ("DEVICE DISCOVERY", "PRESS ENTER TO DISCOVER LOCAL DEVICES"),
            ("PAIRED DEVICES & HISTORY", f"{self.cast_manager.paired_count()} PAIRED - PRESS ENTER"),
            ("BACK TO AUTOPLAY SETTINGS", "PRESS ENTER"),
        ]

    def _paired_devices(self) -> List[Any]:
        try:
            return list(self.cast_manager.registry.paired)
        except Exception:
            return []

    def _settings_device_rows(self) -> List[Any]:
        rows: List[Any] = []
        for item in self._paired_devices():
            _cap, label = capability_for(str(item.get("kind") or ""))
            rows.append((f"FORGET {str(item.get('name') or 'DEVICE').upper()}", f"{label} - PRESS ENTER"))
        active = getattr(self.cast_manager, "active_session", None)
        active_text = "NONE"
        if isinstance(active, dict):
            active_text = f"{str(active.get('name') or active.get('device_id') or 'DEVICE')} - PRESS ENTER"
        rows.append(("DISCONNECT PLAYBACK", active_text))
        try:
            history_count = len(self.cinema_service.state.recent)
        except Exception:
            history_count = 0
        rows.append(("CLEAR WATCH HISTORY", f"{history_count} RECENT ITEMS - PRESS ENTER"))
        rows.append(("BACK TO CAST SETTINGS", "PRESS ENTER"))
        return rows

    def _destination_label(self) -> str:
        dest = str(getattr(self.app_settings, "default_destination", "auto") or "auto")
        if dest in DESTINATION_LABELS:
            return DESTINATION_LABELS[dest].upper()
        for device in self.cast_manager.available_devices():
            if device.get("device_id") == dest:
                return f"{device.get('name')} ({str(device.get('label') or '').title()})".upper()
        return "SYSTEM DEFAULT (PLAYBACK MODE)"

    def _destination_choices(self) -> List[str]:
        choices = ["auto"] + list(LOCAL_DESTINATIONS)
        for item in self._paired_devices():
            did = str(item.get("device_id") or "")
            if did and did not in choices:
                choices.append(did)
        return choices

    def _home_settings_total(self) -> int:
        if self.home_settings_page == 1:
            return len(SETTING_ROWS) + 4
        if self.home_settings_page == 2:
            return len(self._settings_cast_rows())
        if self.home_settings_page == 3:
            return len(self._settings_device_rows())
        if self.home_settings_page == 4:
            return len(self._settings_youtube_rows())
        if self.home_settings_page == 5:
            return len(self._settings_display_rows())
        return len(STARTUP_OPTIONS) + len(PLAYBACK_MODES) + 1

    def _set_settings_page(self, page: int) -> None:
        self.home_settings_page = max(0, min(5, int(page)))
        self.home_settings_selected = 0
        self._settings_clear_confirm = False
        self._youtube_config_input = None

    def _apply_home_setting(self, index: int, page: Optional[int] = None) -> None:
        page = self.home_settings_page if page is None else int(page)
        if page == 1:
            if 0 <= index < len(SETTING_ROWS) and SETTING_ROWS[index][0] == "_youtube_account_nav":
                self._set_settings_page(4)
                self.home_settings_selected = 0
                return
            if 0 <= index < len(SETTING_ROWS):
                field, label, _opts = SETTING_ROWS[index]
                cycle_setting(self.app_settings, field)
                self._save_app_settings()
                if field == "sleep_timer_minutes":
                    self._reset_sleep_timer()
                self.notify(f"{label}: {format_setting(self.app_settings, field)}", seconds=2.0)
            elif index == len(SETTING_ROWS):
                self._set_settings_page(2)
            elif index == len(SETTING_ROWS) + 1:
                self.open_remote_wizard()
            elif index == len(SETTING_ROWS) + 2:
                self.open_metadata_review()
            elif index == len(SETTING_ROWS) + 3:
                self._set_settings_page(5)
            return
        if page == 4:
            self._apply_youtube_account_setting(index)
            return
        if page == 5:
            self._apply_display_setting(index)
            return
        if page == 2:
            if index == 0:
                choices = self._destination_choices()
                current = str(getattr(self.app_settings, "default_destination", "auto") or "auto")
                nxt = choices[(choices.index(current) + 1) % len(choices)] if current in choices else choices[0]
                self.app_settings.default_destination = nxt
                self.cast_manager.registry.default_destination = nxt
                self._save_app_settings()
                self.cast_manager.registry.save()
                self.notify("DEFAULT DESTINATION: " + self._destination_label(), seconds=2.2)
            elif index == 1:
                qualities = ("auto", "original", "1080p", "720p", "480p")
                current = str(getattr(self.app_settings, "preferred_quality", "auto") or "auto")
                self.app_settings.preferred_quality = qualities[(qualities.index(current) + 1) % len(qualities)] if current in qualities else "auto"
                self._save_app_settings()
                self.notify("STREAMING QUALITY: " + self.app_settings.preferred_quality.upper(), seconds=2.0)
            elif index == 2:
                self.app_settings.direct_play = not bool(getattr(self.app_settings, "direct_play", True))
                self._save_app_settings()
                self.notify("DIRECT PLAY: " + ("ON" if self.app_settings.direct_play else "OFF"), seconds=2.0)
            elif index == 3:
                limits = (1, 2, 3, 4)
                current = int(getattr(self.app_settings, "max_transcodes", 1) or 1)
                self.app_settings.max_transcodes = limits[(limits.index(current) + 1) % len(limits)] if current in limits else 1
                self._save_app_settings()
                self.notify(f"TRANSCODING LIMIT: {self.app_settings.max_transcodes} CONCURRENT", seconds=2.0)
            elif index == 4:
                found = self.cast_manager.discover(timeout=0.5)
                self.notify(f"DEVICE DISCOVERY COMPLETE - {len(found)} NEW DEVICE(S)", seconds=2.8)
            elif index == 5:
                self._set_settings_page(3)
            elif index == 6:
                self._set_settings_page(1)
            return
        if page == 3:
            paired = self._paired_devices()
            if 0 <= index < len(paired):
                device_id = str(paired[index].get("device_id") or "")
                name = str(paired[index].get("name") or device_id)
                self.cast_manager.registry.forget(device_id)
                if str(getattr(self.app_settings, "default_destination", "")) == device_id:
                    self.app_settings.default_destination = "auto"
                    self._save_app_settings()
                self.notify(f"FORGOT DEVICE: {name}", seconds=2.2)
                self.home_settings_selected = min(self.home_settings_selected, max(0, len(self._settings_device_rows()) - 1))
            elif index == len(paired):
                self.cast_manager.disconnect()
                self.notify("PLAYBACK DISCONNECTED", seconds=2.0)
            elif index == len(paired) + 1:
                if not self._settings_clear_confirm:
                    self._settings_clear_confirm = True
                    self.notify("PRESS ENTER AGAIN TO CLEAR WATCH HISTORY", seconds=3.0)
                else:
                    self._settings_clear_confirm = False
                    try:
                        state = self.cinema_service.state
                        state.progress.clear()
                        state.recent.clear()
                        state.save()
                        if self.discover_engine is not None:
                            self.discover_engine.refresh()
                        self.notify("WATCH HISTORY CLEARED", seconds=2.2)
                    except Exception:
                        self.notify("WATCH HISTORY COULD NOT BE CLEARED", seconds=2.2)
            elif index == len(paired) + 2:
                self._set_settings_page(2)
            return
        if 0 <= index < len(STARTUP_OPTIONS):
            screen = STARTUP_OPTIONS[index][0]
            if self._set_startup_screen(screen):
                self.notify("Startup screen: " + STARTUP_LABELS.get(screen, screen), seconds=2.0)
            return
        play_index = index - len(STARTUP_OPTIONS)
        if 0 <= play_index < len(PLAYBACK_MODES):
            mode = PLAYBACK_MODES[play_index]
            if self._set_playback_mode(mode):
                self.notify("Playback mode: " + PLAYBACK_LABELS[mode], seconds=2.0)
            return
        if index == len(STARTUP_OPTIONS) + len(PLAYBACK_MODES):
            self._set_settings_page(1)

    def _apply_youtube_account_setting(self, index: int) -> None:
        svc = self._ensure_youtube_service()
        if index == 0:
            self.notify(
                "SIGNED IN WITH GOOGLE (READ-ONLY)" if svc.signed_in
                else "GUEST MODE ACTIVE - NO GOOGLE LOGIN REQUIRED",
                seconds=2.6,
            )
            return
        if index == 1:
            if svc.signed_in:
                svc.sign_out()
                self._youtube_signin_active = False
                self.notify("SIGNED OUT OF MATTFLIX - BROWSER COOKIES UNTOUCHED", seconds=3.0)
                return
            if not svc.fixture and not svc.oauth_configured:
                self._start_youtube_config_input("client_id", "GOOGLE OAUTH CLIENT ID", masked=False)
                self.notify("SET AN OFFICIAL GOOGLE OAUTH CLIENT ID FIRST", seconds=3.0)
                return
            ok, message = svc.begin_sign_in()
            if ok and svc.fixture:
                self._youtube_signin_active = False
                self.notify(message or "SAMPLE ACCOUNT SIGNED IN", seconds=2.8)
            elif ok:
                self._youtube_signin_active = True
                self.notify(message or "OPENED GOOGLE SIGN-IN IN YOUR BROWSER", seconds=4.0)
            else:
                self._youtube_signin_active = False
                self.notify(message or "GOOGLE SIGN-IN NOT STARTED", seconds=3.0)
            return
        if index == 2:
            self._start_youtube_config_input("api_key", "YOUTUBE DATA API KEY", masked=True)
            return
        if index == 3:
            self._start_youtube_config_input("client_id", "GOOGLE OAUTH CLIENT ID", masked=False)
            return
        if index == 4:
            self._start_youtube_config_input("client_secret", "GOOGLE OAUTH CLIENT SECRET", masked=True)
            return
        if index == 5:
            self.open_youtube_app(initial_tab="subscriptions")
            return
        if index == 6:
            self.open_youtube_app(initial_tab="playlists")
            return
        if index == 7:
            self.open_youtube_app(initial_tab="watchlater")
            return
        if index == 8:
            self.open_youtube_app(initial_tab="bookmarks")
            return
        if index == 9:
            self.notify("CREDENTIALS LIVE PRIVATELY IN ~/.config/catflix/youtube.json MODE 0600", seconds=3.4)
            return
        if index == 10:
            self.open_youtube_app()
            return
        if index == 11:
            self._set_settings_page(1)
            return

    def _handle_home_settings_key(self, key: int) -> None:
        total = self._home_settings_total()
        if key in (9, curses.KEY_BTAB):
            step = -1 if key == curses.KEY_BTAB else 1
            self._set_settings_page((self.home_settings_page + step) % 6)
            return
        if key in (curses.KEY_UP, ord("k"), ord("K")):
            self.home_settings_selected = (self.home_settings_selected - 1) % total
            self._settings_clear_confirm = False
            return
        if key in (curses.KEY_DOWN, ord("j"), ord("J")):
            self.home_settings_selected = (self.home_settings_selected + 1) % total
            self._settings_clear_confirm = False
            return
        if key in (10, 13, curses.KEY_ENTER, ord(" ")):
            self._apply_home_setting(self.home_settings_selected)
            return
        if key in (27, curses.KEY_LEFT, ord("g"), ord("G")):
            if self.home_settings_page == 4:
                # Back from the YouTube account page selects its row on page 1.
                self.home_settings_page = 1
                self.home_settings_selected = next(
                    (i for i, row in enumerate(SETTING_ROWS) if row[0] == "_youtube_account_nav"),
                    len(SETTING_ROWS) - 1,
                )
                return
            if self.home_settings_page == 5:
                # Back from Display & Console selects its nav row on page 1.
                self.home_settings_page = 1
                self.home_settings_selected = len(SETTING_ROWS) + 3
                return
            if self.home_settings_page > 0:
                self._set_settings_page(self.home_settings_page - 1)
                return
            if key in (27, ord("g"), ord("G")):
                self.home_settings_open = False
                return
            return

    # -- Remotes configuration wizard ----------------------------------------
    def open_remote_wizard(self) -> bool:
        if self.cat_mode:
            return False
        if self.remote_manager is None:
            self.remote_manager = RemoteManager()
        self.remote_wizard = RemoteWizardScreen(self.remote_manager)
        self.home_settings_open = False
        self._digit_buffer = None
        return True

    def close_remote_wizard(self) -> bool:
        if self.remote_wizard is None:
            return False
        self.remote_wizard = None
        if self.home_open:
            self.home_settings_open = True
            self.home_settings_page = 1
            self.home_settings_selected = 0
        return True

    # -- bulk metadata review ------------------------------------------------
    def open_metadata_review(self) -> bool:
        if self.cat_mode:
            return False
        if self.metadata_service is None:
            self.metadata_service = MetadataService()
        self.cinema_service.metadata_service = self.metadata_service
        self.metadata_review_service = MetadataReviewService(self.cinema_service, self.metadata_service)
        self.metadata_review_screen = MetadataReviewScreen(self.metadata_review_service)
        self.home_settings_open = False
        self._digit_buffer = None
        return True

    def close_metadata_review(self) -> bool:
        if self.metadata_review_screen is None:
            return False
        self.metadata_review_screen = None
        if self.home_open:
            self.home_settings_open = True
            self.home_settings_page = 1
            self.home_settings_selected = 0
        return True

    def _handle_remote_action(self, action: Any) -> None:
        """Apply a canonical remote action through existing input contexts."""
        name = str(action or "")
        if not name:
            return
        if name == "guide":
            if self.guide_open:
                return
            if self.home_open or self.home_settings_open or self.remote_wizard is not None:
                return
            self.open_guide()
            return
        key_map = {
            "up": curses.KEY_UP,
            "down": curses.KEY_DOWN,
            "left": curses.KEY_LEFT,
            "right": curses.KEY_RIGHT,
            "select": 10,
            "back": 27,
            "home": ord("G"),
            "last_channel": ord("Z"),
            "play_pause": ord(" "),
            "channel_up": curses.KEY_UP,
            "channel_down": curses.KEY_DOWN,
        }
        key = key_map.get(name)
        if key is None and name.startswith("digit_") and name[6:].isdigit():
            key = ord(name[6:])
        if key is not None:
            self.handle_key(key, _from_remote=True)

    # -- Discover and acquisition --------------------------------------------
    def open_discover(self) -> bool:
        if self.cat_mode:
            return False
        if self.media_detail is not None:
            self.close_media_detail()
        if self.cinema_browser is not None:
            self.close_cinema_browser()
        if self.youtube_app is not None:
            self.close_youtube_app(resume=False)
        self.home_open = False
        self.home_settings_open = False
        self.playback_chooser_open = False
        if self.guide_open:
            self.guide_open = False
            self.guide_from_startup = False
            self.guide_category = None
        self._digit_buffer = None
        self.controller.suspend()
        if self.discover_engine is None:
            self.discover_engine = DiscoverEngine(self.cinema_service, self.metadata_service)
        if self.acquisition_queue is None:
            try:
                self.acquisition_queue = AcquisitionQueue()
            except Exception:
                self.acquisition_queue = None
        local_dir = str(getattr(getattr(self.cinema_service, "library", None), "local_dir", "") or "")
        self.discover_screen = DiscoverScreen(
            self.discover_engine, self.acquisition_queue,
            catalog_library_dir=local_dir if local_dir and os.path.isdir(local_dir) else "",
        )
        return True

    def close_discover(self, *, resume: bool = True) -> bool:
        if self.discover_screen is None:
            return False
        self.discover_screen.close()
        self.discover_screen = None
        if resume and not self.home_open and not self.guide_open and self.cinema_browser is None and self.youtube_app is None and self.media_detail is None:
            self.controller.resume()
        return True

    def _discover_catalog_refresh(self, path: str) -> None:
        try:
            self.cinema_service.refresh_catalog_async()
        except Exception:
            pass
        if self.discover_engine is not None:
            self.discover_engine.refresh()

    def _discover_metadata_lookup(self, task: Any, path: str) -> None:
        if self.metadata_service is None:
            return
        try:
            movie = self.cinema_service.find_movie(getattr(task, "task_id", ""))
            if movie is None:
                for item in self.cinema_service.movies():
                    if getattr(item, "path", "") == path:
                        movie = item
                        break
            if movie is not None:
                self.metadata_service.lookup(movie, refresh=True)
        except Exception:
            pass

    def _handle_discover_action(self, action: Any) -> None:
        if not isinstance(action, dict):
            return
        screen = self.discover_screen
        name = str(action.get("action") or "")
        if name == "close":
            self.close_discover()
            return
        if name == "refresh":
            if screen is not None:
                screen.refresh()
            return
        if screen is None:
            return
        movie_id = str(action.get("movie_id") or "")
        if name in ("watchlist", "favorite", "thumb_up", "thumb_down", "follow"):
            movie = self.cinema_service.find_movie(movie_id) if movie_id else None
            if movie is None:
                self.notify("ITEM NO LONGER IN LOCAL CATALOG")
                screen.refresh()
                return
            if name == "watchlist":
                active = bool(self.cinema_service.toggle_watchlist(movie))
                self.notify("ADDED TO WATCHLIST" if active else "REMOVED FROM WATCHLIST", seconds=2.0)
            elif name == "favorite":
                active = bool(self.cinema_service.toggle_favorite(movie))
                self.notify("ADDED TO FAVORITES" if active else "REMOVED FROM FAVORITES", seconds=2.0)
            elif name == "thumb_up":
                rating = self.cinema_service.set_thumb(movie, 1)
                self.notify("THUMBS UP SAVED" if rating == 1 else "THUMB CLEARED", seconds=2.0)
            elif name == "thumb_down":
                rating = self.cinema_service.set_thumb(movie, -1)
                self.notify("THUMBS DOWN SAVED" if rating == -1 else "THUMB CLEARED", seconds=2.0)
            elif name == "follow":
                active = bool(self.cinema_service.toggle_followed(movie))
                self.notify("FOLLOWED SERIES" if active else "UNFOLLOWED SERIES", seconds=2.0)
            if self.discover_engine is not None:
                self.discover_engine.refresh()
            screen.refresh()
            return
        if name == "play":
            self.close_discover(resume=False)
            if not self._play_cinema_movie(movie_id, from_beginning=False):
                self.notify("MOVIE COULD NOT START")
            return
        if name == "detail":
            self.close_discover(resume=False)
            if not self.open_media_detail(movie_id):
                self.notify("DETAIL UNAVAILABLE")
                self.controller.resume()
            return
        if name in ("approve", "process", "cancel"):
            task_id = str(action.get("task_id") or "")
            if self.acquisition_queue is None:
                self.notify("ACQUISITION QUEUE UNAVAILABLE")
                screen.refresh()
                return
            if name == "approve":
                ok = bool(self.acquisition_queue.approve(task_id))
                self.notify("IMPORT APPROVED" if ok else "APPROVAL NOT AVAILABLE", seconds=2.2)
            elif name == "cancel":
                task = self.acquisition_queue.get(task_id)
                if task is not None and str(getattr(task, "source", "")) not in ("",) and self.acquisition_queue.cancel(task_id):
                    self.notify("IMPORT CANCELLED", seconds=2.2)
                else:
                    self.notify("IMPORT NOT CANCELLED", seconds=2.2)
            else:
                local_dir = screen.catalog_library_dir
                if not local_dir or not os.path.isdir(local_dir):
                    self.notify("LOCAL AUTHORIZED LIBRARY DIR UNAVAILABLE - NOTHING IMPORTED", seconds=3.0)
                else:
                    status = self.acquisition_queue.process(
                        task_id, library_dir=local_dir,
                        catalog_refresh=self._discover_catalog_refresh,
                        metadata_lookup=self._discover_metadata_lookup,
                    )
                    self.notify(f"IMPORT: {status.upper()}", seconds=2.6)
                    if self.discover_engine is not None:
                        self.discover_engine.refresh()
            screen.refresh()
            return

    # -- shared playback mode chooser and external player handoff ------------

    def open_playback_chooser(self, context: str = "live") -> bool:
        if self.cat_mode:
            return False
        self.home_settings_open = False
        self.playback_chooser_open = True
        self.playback_chooser_context = "browser" if context == "browser" else "live"
        self.playback_chooser_selected = PLAYBACK_MODES.index(self.playback_mode)
        return True

    def close_playback_chooser(self) -> bool:
        if not self.playback_chooser_open:
            return False
        self.playback_chooser_open = False
        return True

    def _handle_playback_chooser_key(self, key: int) -> None:
        total = len(PLAYBACK_MODES)
        if key in (curses.KEY_UP, ord("k"), ord("K")):
            self.playback_chooser_selected = (self.playback_chooser_selected - 1) % total
            return
        if key in (curses.KEY_DOWN, ord("j"), ord("J")):
            self.playback_chooser_selected = (self.playback_chooser_selected + 1) % total
            return
        if key in (10, 13, curses.KEY_ENTER, ord(" ")):
            self._apply_playback_chooser()
            return
        if key in (27, ord("q"), ord("Q"), curses.KEY_LEFT, ord("g"), ord("G")):
            self.close_playback_chooser()
            return

    def _apply_playback_chooser(self) -> None:
        mode = PLAYBACK_MODES[max(0, min(len(PLAYBACK_MODES) - 1, self.playback_chooser_selected))]
        context = self.playback_chooser_context
        self._set_playback_mode(mode)
        self.close_playback_chooser()
        if context == "browser":
            message = "PLAYBACK MODE: " + PLAYBACK_LABELS[mode].upper()
            if self.cinema_browser is not None:
                self.cinema_browser._set_message(message, 2.5)
            if self.media_detail is not None:
                self.media_detail._set_message(message, 2.5)
            self.controller.suspend()
            return
        if mode == "ascii":
            self.notify("Playback: ASCII Video (Experimental)", seconds=2.0)
            return
        channel = self.controller.pending or self.controller.current
        if channel is None:
            self.notify("NO CHANNEL SELECTED - NATIVE PLAYBACK NOT STARTED", seconds=2.5)
            return
        key = str(getattr(channel, "id", "") or self.controller.channel_key)
        if self._native_video_key(key):
            self._maybe_auto_native(key)
            return
        media, error = live_media_for_channel(channel, mode)
        if media is None:
            self.notify(error or "NO NATIVE MEDIA AVAILABLE FOR THIS CHANNEL", seconds=3.0)
            return
        result = self._run_graphical_playback(media, mode)
        if result.status in ("failed", "fallback"):
            self.notify(result.error or "FULLSCREEN PLAYER FAILED", seconds=3.0)
        elif result.status == "stopped":
            self.notify("RETURNED TO MATTFLIX", seconds=2.0)
        else:
            self.notify("FULLSCREEN PLAYER CLOSED - RETURNED TO MATTFLIX", seconds=2.0)

    def _stopped_playback_result(self, session: Any, action: str, target: str = "") -> PlaybackResult:
        try:
            session.stop()
        except Exception:
            pass
        result = session.result(stopped_by_user=True)
        result.action = str(action or "exit")
        result.target = str(target or "")
        return result

    def _monitor_playback_session(self, session: Any, media: PlaybackMedia) -> PlaybackResult:
        """Wait for the player while remote and keyboard controls stay active."""
        interval = max(0.001, float(getattr(self, "_playback_poll_interval", 0.05)))
        skip_at = float(getattr(media, "skip_credits_at", 0.0) or 0.0)
        key = str(getattr(media, "channel_key", "") or self.controller.channel_key or "")
        state: Dict[str, Any] = {"start_over": False, "overlay": {"visible": False, "focus": 4, "menu": "", "menu_index": 0, "hide_at": 0.0}}
        digits: Dict[str, Any] = {"buffer": None, "deadline": 0.0}
        buffering_shown = False
        while True:
            code = session.poll()
            if code is not None:
                return session.result(stopped_by_user=False)
            ov = state.setdefault("overlay", {})
            if ov.get("visible") and not ov.get("menu") and time.monotonic() > float(ov.get("hide_at", 0.0) or 0.0):
                self._playback_overlay_hide(state)
            if skip_at > 0.0 and media.kind == "movie":
                pos_fn = getattr(session, "position", None)
                try:
                    position = float(pos_fn()) if callable(pos_fn) else 0.0
                except Exception:
                    position = 0.0
                if position >= skip_at:
                    session.stop()
                    return PlaybackResult(
                        status="completed", mode=getattr(session, "mode", ""),
                        position=float(media.duration or position), finished=True, error="",
                    )
            resolved = self._native_resolve_digits(digits, session, force=False)
            if resolved is not None:
                name, value = resolved
                return self._stopped_playback_result(session, name, value)
            action: Optional[Tuple[str, str]] = None
            for _ in range(32):
                try:
                    key_code = self._read_normalized_input()
                except Exception:
                    key_code = -1
                if key_code in (-1, None):
                    break
                if key_code == curses.KEY_RESIZE:
                    try:
                        self.handle_resize()
                    except Exception:
                        pass
                    continue
                if self._spotlight_suppresses(key_code):
                    continue
                mapped = ""
                if self.remote_manager is not None:
                    try:
                        translation = self.remote_manager.translate_key(key_code)
                    except Exception:
                        translation = None
                    if translation is not None:
                        if translation.suppressed:
                            continue
                        if translation.action:
                            mapped = translation.action
                ov_state = state.setdefault("overlay", {"visible": False, "focus": 4, "menu": "", "menu_index": 0, "hide_at": 0.0})
                overlay_visible = bool(ov_state.get("visible"))
                # Map physical keys to overlay actions while the overlay is open.
                overlay_key = None
                if overlay_visible:
                    if key_code in (curses.KEY_UP, ord("k"), ord("K")):
                        overlay_key = "up"
                    elif key_code in (curses.KEY_DOWN, ord("j"), ord("J")):
                        overlay_key = "down"
                    elif key_code in (curses.KEY_LEFT, ord(","), ord("<")):
                        overlay_key = "left"
                    elif key_code in (curses.KEY_RIGHT, ord("."), ord(">")):
                        overlay_key = "right"
                    elif key_code in (10, 13, getattr(curses, "KEY_ENTER", 343)):
                        overlay_key = "select"
                    elif key_code in (27,):
                        overlay_key = "close"
                    elif key_code in (ord("g"), ord("G")):
                        overlay_key = "close"
                        action = ("guide", "")
                    elif key_code in (ord("h"), ord("H")):
                        overlay_key = "close"
                        action = ("home", "")
                    elif key_code in (ord("i"), ord("I")):
                        ov_state["menu"] = "info"
                        overlay_key = "refresh"
                    elif key_code in (ord("t"), ord("T")):
                        ov_state["menu"] = "captions"
                        ov_state["menu_index"] = 0
                        overlay_key = "refresh"
                    elif key_code in (ord("b"), ord("B")):
                        ov_state["menu"] = "bluetooth"
                        ov_state["bt_index"] = 0
                        overlay_key = "refresh"
                    elif key_code in (ord("r"), ord("R")):
                        state["start_over_request"] = True
                        ov_state["message"] = "Start over requested"
                        overlay_key = "refresh"
                    elif key_code in (ord(" "),):
                        try:
                            session.toggle_pause()
                        except Exception:
                            pass
                        overlay_key = "refresh"
                if overlay_visible and overlay_key is not None and action is None:
                    if overlay_key != "refresh":
                        result_ov = self._playback_overlay_action(session, media, overlay_key, state)
                        if result_ov is not None:
                            action = result_ov
                    self._playback_overlay_show(session, media, state, force=True)
                    if action is not None:
                        break
                    continue
                # Hidden overlay: open it on control/navigation keys.
                if (not overlay_visible) and key_code in (10, 13, getattr(curses, "KEY_ENTER", 343)):
                    ov_state["visible"] = True
                    ov_state["focus"] = 4
                    self._playback_overlay_show(session, media, state, force=True)
                    continue
                if (not overlay_visible) and key_code in (ord(" "), ord("i"), ord("I"), ord("t"), ord("T"), ord("b"), ord("B"), ord("r"), ord("R")):
                    ov_state["visible"] = True
                    ov_state["focus"] = 4
                    if key_code == ord(" "):
                        try:
                            session.toggle_pause()
                        except Exception:
                            pass
                    elif key_code in (ord("i"), ord("I")):
                        ov_state["menu"] = "info"
                    elif key_code in (ord("t"), ord("T")):
                        ov_state["menu"] = "captions"
                        ov_state["menu_index"] = 0
                    elif key_code in (ord("b"), ord("B")):
                        ov_state["menu"] = "bluetooth"
                        ov_state["bt_index"] = 0
                    elif key_code in (ord("r"), ord("R")):
                        state["start_over_request"] = True
                        ov_state["message"] = "Start over requested"
                    self._playback_overlay_show(session, media, state, force=True)
                    if key_code in (ord(" "), ord("r"), ord("R")):
                        # also perform native feedback
                        pass
                    continue
                if mapped:
                    action = self._native_action(mapped, session, key, state, digits)
                else:
                    action = self._native_key(key_code, session, key, state, digits)
                if action:
                    break
            if action is None:
                spot = self.spotlight
                if spot is not None:
                    drainer = getattr(spot, "drain_actions", None)
                    actions: List[Any] = []
                    if callable(drainer):
                        try:
                            actions = list(drainer() or [])
                        except Exception:
                            actions = []
                    for event in actions:
                        kind = str(getattr(event, "kind", "") or "")
                        mapped = ""
                        if self.remote_manager is not None:
                            try:
                                translation = self.remote_manager.translate_spotlight(kind)
                            except Exception:
                                translation = None
                            if translation is not None:
                                if translation.suppressed:
                                    continue
                                if translation.action:
                                    mapped = translation.action
                        ov_state = state.setdefault("overlay", {"visible": False, "focus": 4, "menu": "", "menu_index": 0, "hide_at": 0.0})
                        if mapped:
                            action = self._native_action(mapped, session, key, state, digits)
                        elif kind == "pointer_double":
                            action = ("exit", "")
                        elif ov_state.get("visible"):
                            if kind == "pointer_single":
                                res = self._playback_overlay_action(session, media, "select", state)
                                action = res if res is not None else None
                                self._playback_overlay_show(session, media, state, force=True)
                            elif kind == "next":
                                res = self._playback_overlay_action(session, media, "down", state)
                                action = res if res is not None else None
                                self._playback_overlay_show(session, media, state, force=True)
                            elif kind == "back":
                                res = self._playback_overlay_action(session, media, "up", state)
                                action = res if res is not None else None
                                self._playback_overlay_show(session, media, state, force=True)
                        else:
                            if kind == "pointer_single":
                                ov_state["visible"] = True
                                ov_state["focus"] = 4
                                try:
                                    session.toggle_pause()
                                except Exception:
                                    pass
                                self._playback_overlay_show(session, media, state, force=True)
                                action = None
                            elif kind == "next":
                                action = self._native_action("channel_down", session, key, state, digits)
                                ov_state["visible"] = True
                                ov_state["focus"] = 4
                                self._playback_overlay_show(session, media, state, force=True)
                            elif kind == "back":
                                action = self._native_action("channel_up", session, key, state, digits)
                                ov_state["visible"] = True
                                ov_state["focus"] = 4
                                self._playback_overlay_show(session, media, state, force=True)
                        if action:
                            break
            if action is not None:
                name, value = action
                if name == "tune":
                    return self._stopped_playback_result(session, "tune", value)
                if name == "home":
                    return self._stopped_playback_result(session, "home", value)
                if name == "guide":
                    return self._stopped_playback_result(session, "guide", value)
                if name == "last_channel":
                    return self._stopped_playback_result(session, "last_channel", value)
                if name in ("exit", "terminal"):
                    return self._stopped_playback_result(session, "exit", value)
            if state.pop("start_over_request", False):
                if media.kind == "movie" and not media.is_live:
                    try:
                        session.seek_absolute(0.0)
                    except Exception:
                        pass
                    self._control_show(session, "START OVER", 1400)
                else:
                    return self._stopped_playback_result(session, "start_over", "")
            if state.pop("go_live_request", False):
                if media.is_live:
                    self._control_show(session, "LIVE", 1200)
                else:
                    return self._stopped_playback_result(session, "go_live", "")
            buffering = False
            try:
                buf_fn = getattr(session, "buffering", None)
                buffering = bool(buf_fn()) if callable(buf_fn) else False
            except Exception:
                buffering = False
            if buffering and not buffering_shown:
                buffering_shown = True
                self._control_show(session, "BUFFERING...", 1600)
            elif not buffering:
                buffering_shown = False
            time.sleep(interval)

    def _save_playback_result(self, media: PlaybackMedia, result: PlaybackResult) -> None:
        if media.kind != "movie" or not media.movie_id:
            return
        movie = self.cinema_service.find_movie(media.movie_id)
        if movie is None:
            return
        if result.status in ("completed", "stopped", "exited") or result.position > 0.5:
            position = movie.effective_duration if result.finished else result.position
            try:
                self.cinema_service.record_progress(movie, position, finished=result.finished, persist=True)
            except Exception:
                pass

    def _run_graphical_playback(self, media: PlaybackMedia, mode: str) -> PlaybackResult:
        """Run one owned graphical player with terminal/controller restoration."""
        mode = normalize_playback_mode(mode)
        availability = detect_player(mode, env=self._player_env, socket_dir=self._player_socket_dir)
        start_pos = float(media.start_position) if media.kind == "movie" else 0.0
        if not availability.available:
            self.last_playback_result = PlaybackResult("fallback", mode, position=start_pos, error=availability.reason)
            return self.last_playback_result
        factory = self.playback_session_factory
        result = PlaybackResult("failed", mode, position=start_pos, error="PLAYER START FAILED")
        session: Any = None
        self.controller.suspend()
        terminal_suspended = False
        try:
            if factory is not None:
                session = factory(media, mode, availability=availability, env=self._player_env)
            else:
                session = PlaybackSession(
                    media, mode, availability=availability, env=self._player_env,
                    socket_dir=self._player_socket_dir,
                )
            suspender = getattr(self.renderer, "suspend_terminal", None)
            if callable(suspender):
                suspender()
                terminal_suspended = True
            started = bool(session.start())
            if not started:
                error = str(getattr(session, "error", "") or "PLAYER START FAILED")
                result = PlaybackResult("failed", mode, position=start_pos, error=error)
            else:
                if media.title:
                    try:
                        session.show_overlay(media.title, 3200)
                    except Exception:
                        pass
                result = self._monitor_playback_session(session, media)
            self._save_playback_result(media, result)
            self.last_playback_result = result
            return result
        except Exception as exc:
            result = PlaybackResult("failed", mode, position=start_pos, error=f"{type(exc).__name__}: {exc}")
            self.last_playback_result = result
            return result
        finally:
            if session is not None:
                try:
                    session.close()
                except Exception:
                    pass
            if terminal_suspended:
                restorer = getattr(self.renderer, "restore_terminal", None)
                if callable(restorer):
                    try:
                        restorer()
                    except Exception:
                        pass
            if getattr(self, "_youtube_open_from_playback", False):
                # Return straight to the YouTube search screen; it keeps the
                # current tab, query and selection.
                self._youtube_open_from_playback = False
                if self.youtube_app is not None:
                    self.youtube_app.mode = "browse"
                    self.youtube_app.on_screen_keyboard = None
                self.controller.resume()
            elif (
                self.cinema_browser is None and not self.guide_open
                and not self.home_open and not self.playback_chooser_open
                and not self.cat_mode
            ):
                self.controller.resume()
            else:
                self.controller.suspend()

    # -- guide, digits, and channel selection --------------------------------

    def guide_items(self) -> List[Dict[str, str]]:
        if self.guide_category:
            return guide_items(self.vulnwatch, category=self.guide_category)
        return guide_items(self.vulnwatch)

    def _persist_state(self) -> None:
        if self.state_path is None:
            return
        save_ui_state(
            {
                "last_channel": self.last_channel_key or "mice",
                "previous_channel": self._previous_channel_key or "",
                "last_guide_key": self.last_guide_key or "",
                "startup_screen": self.startup_screen,
                "playback_mode": self.playback_mode,
            },
            self.state_path,
        )

    def _remember_guide(self) -> None:
        items = self.guide_items()
        if 0 <= self.guide_selected < len(items):
            self.last_guide_key = items[self.guide_selected]["key"]
            self._persist_state()

    def _stop_guide_preview(self) -> None:
        channel = self.guide_preview_channel
        self.guide_preview_channel = None
        if channel is not None:
            closer = getattr(channel, "close", None)
            if callable(closer):
                try:
                    closer()
                except Exception:
                    pass

    def _tick_guide_preview(self, dt: float) -> None:
        """Own at most one real channel preview, switching after a short dwell."""
        if not self.guide_open or self.cat_mode:
            self._stop_guide_preview()
            self.guide_preview_identity = None
            self.guide_preview_state = "off"
            return
        mode = str(getattr(self.app_settings, "guide_preview_mode", "live_muted") or "live_muted")
        if mode == "off":
            self._stop_guide_preview()
            self.guide_preview_identity = ("off",)
            self.guide_preview_state = "off"
            self.guide_preview_title = ""
            return
        items = self.guide_items()
        if not (0 <= self.guide_selected < len(items)):
            self._stop_guide_preview()
            self.guide_preview_state = "unavailable"
            return
        item = items[self.guide_selected]
        key = str(item.get("key") or "")
        metrics = _guide_metrics(self.renderer.w, self.renderer.h, len(items))
        px, py, pw, ph = metrics.get("preview", (0, 0, 0, 0))
        inner_w, inner_h = max(0, int(pw) - 2), max(0, int(ph) - 2)
        identity = (key, int(self.guide_program_col), int(self.guide_time_offset_slots), inner_w, inner_h, mode)
        if identity != self.guide_preview_identity:
            self._stop_guide_preview()
            self.guide_preview_identity = identity
            self.guide_preview_age = 0.0
            self.guide_preview_state = "tuning"
            self.guide_preview_title = ""
            return
        if inner_w <= 0 or inner_h <= 0:
            self._stop_guide_preview()
            self.guide_preview_state = "unavailable"
            return
        self.guide_preview_age += max(0.0, min(0.25, float(dt)))
        if self.guide_preview_age < 0.8:
            self.guide_preview_state = "tuning"
            return
        if self.guide_preview_channel is None and self.guide_preview_state in ("tuning", "up_next", "safe"):
            if key == "vulnwatch" or key == "shuffle":
                self.guide_preview_state = "legacy" if key == "vulnwatch" else "safe"
                return
            # Never play a program when its selected guide interval is ahead
            # of wall clock. This also applies to estimated schedule entries:
            # their timing may be uncertain, but a future slot is still not
            # permission to start its content early.
            if key in CINEMA_ACTIVE_KEYS:
                try:
                    slots = max(1, int(_guide_grid_layout(self.renderer.w)["slot_count"]))
                    browse_ts = time.time() + self.guide_time_offset_slots * SLOT_SECONDS
                    built = build_guide_schedule(
                        [item], slots, browse_ts, provider=self.schedule_provider,
                    )
                    programs = built.get("programs", {}).get(key) or []
                    program = programs[self.guide_program_col]
                except (Exception, IndexError):
                    program = None
                if program is not None:
                    now_ts = time.time()
                    start_ts = float(program.start_ts or now_ts)
                    end_ts = float(program.end_ts or start_ts)
                    if not (start_ts <= now_ts < end_ts):
                        self.guide_preview_state = "up_next" if start_ts > now_ts else "ended"
                        self.guide_preview_title = program.title
                        return
            try:
                channel = create_channel(
                    key, inner_w, inner_h,
                    ascii_only=getattr(self.renderer, "ascii_only", False),
                    rng=self.rng, ui_visible=False, news_service=self.news,
                    vulnwatch_feed=self.vulnwatch_feed,
                    vulnwatch_status=self.vulnwatch_status,
                    cinema_service=self.cinema_service,
                )
                self.guide_preview_channel = channel
                self.guide_preview_state = "preview"
            except Exception:
                self._stop_guide_preview()
                self.guide_preview_state = "unavailable"
                return
        channel = self.guide_preview_channel
        if channel is not None:
            try:
                channel.update(max(0.0, min(0.25, float(dt))))
            except Exception:
                self._stop_guide_preview()
                self.guide_preview_state = "unavailable"

    def open_guide(self, initial: bool = False) -> None:
        if self.cat_mode or self.guide_open:
            return
        self.home_open = False
        self.home_settings_open = False
        self.playback_chooser_open = False
        items = self.guide_items()
        if initial:
            target = self.guide_channel or self.last_guide_key or ("vulnwatch" if self.vulnwatch else self.controller.channel_key)
            self.guide_from_key = None
            self.guide_from_startup = True
        else:
            target = self.controller.channel_key
            self.guide_from_key = target
            self.guide_from_startup = False
        idx = next((i for i, item in enumerate(items) if item["key"] == target), 0)
        self.guide_selected = max(0, min(len(items) - 1, idx))
        self.guide_program_col = 0
        self.guide_time_offset_slots = 0
        self.guide_open = True
        self.controller.suspend()
        self._guide_scroll = float(guide_scroll_target(self.renderer.w, self.renderer.h, len(items), self.guide_selected))
        self._digit_buffer = None

    def _update_guide_scroll(self, dt: float) -> None:
        if not self.guide_open:
            self._guide_scroll = None
            return
        items = self.guide_items()
        target = float(guide_scroll_target(self.renderer.w, self.renderer.h, len(items), self.guide_selected))
        if self._guide_scroll is None:
            self._guide_scroll = target
            return
        delta = target - self._guide_scroll
        if abs(delta) <= 0.01:
            self._guide_scroll = target
            return
        step = max(0.0, min(1.0, float(dt) * 14.0))
        self._guide_scroll += delta * step

    def close_guide(self) -> bool:
        if not self.guide_open:
            return False
        self.guide_open = False
        self.guide_from_startup = False
        self.guide_category = None
        self._digit_buffer = None
        self._stop_guide_preview()
        self.guide_preview_identity = None
        self.controller.resume()
        return True

    # -- cinema on-demand browser ------------------------------------------
    def open_cinema_browser(self) -> bool:
        if self.cat_mode:
            return False
        if self.youtube_app is not None:
            self.close_youtube_app(resume=False)
        if self.media_detail is not None:
            self.media_detail.close()
            self.media_detail = None
        self.home_open = False
        self.home_settings_open = False
        self.playback_chooser_open = False
        if self.guide_open:
            self._stop_guide_preview()
            self.guide_preview_identity = None
            self.guide_open = False
            self.guide_from_startup = False
            self.guide_category = None
        self._digit_buffer = None
        self.controller.suspend()
        if self.metadata_service is not None:
            self.cinema_service.metadata_service = self.metadata_service
        self.cinema_browser = CinemaBrowser(self.cinema_service)
        self.cinema_browser.playback_mode = self.playback_mode
        self.cinema_browser.open()
        return True

    def close_cinema_browser(self) -> bool:
        if self.media_detail is not None:
            self.media_detail.close()
            self.media_detail = None
        if self.cinema_browser is None:
            return False
        self.cinema_browser.close()
        self.cinema_browser = None
        if not self.guide_open and self.youtube_app is None:
            self.controller.resume()
        return True

    def _handle_cinema_browser_action(self, action: Any) -> None:
        if not isinstance(action, dict):
            return
        name = str(action.get("action") or "")
        if name == "close":
            self.close_cinema_browser()
        elif name == "choose_mode":
            self.open_playback_chooser("browser")
        elif name == "details":
            self.open_media_detail(str(action.get("movie_id") or ""))
        elif name == "play":
            self._play_cinema_movie(
                str(action.get("movie_id") or ""),
                from_beginning=bool(action.get("from_beginning", False)),
            )

    # -- Milestone 5 movie detail page --------------------------------------
    def open_media_detail(self, movie_id: str) -> bool:
        if self.cat_mode or not movie_id:
            return False
        movie = self.cinema_service.find_movie(movie_id)
        if movie is None:
            return False
        if self.metadata_service is None:
            self.metadata_service = MetadataService(
                state_dir=self.cinema_service.library.state_dir,
                cache_dir=os.path.join(os.path.expanduser("~"), ".cache", "catflix", "metadata"),
            )
        self.cinema_service.metadata_service = self.metadata_service
        self.media_detail = MediaDetail(
            self.cinema_service, self.metadata_service, playback_mode=self.playback_mode,
        )
        if not self.media_detail.open(movie_id):
            self.media_detail = None
            return False
        return True

    def close_media_detail(self) -> bool:
        if self.media_detail is None:
            return False
        self.media_detail.close()
        self.media_detail = None
        if self.cinema_browser is None and self.youtube_app is None and not self.guide_open and not self.home_open and not self.home_settings_open and not self.cat_mode:
            self.controller.resume()
        return True

    def _handle_media_detail_action(self, action: Any) -> None:
        if not isinstance(action, dict):
            return
        name = str(action.get("action") or "")
        if name == "close":
            self.close_media_detail()
        elif name == "choose_mode":
            self.open_playback_chooser("browser")
        elif name == "trailer":
            self._open_trailer_url(str(action.get("url") or ""), str(action.get("title") or "Official Trailer"))
        elif name == "artwork":
            self._open_artwork_path(str(action.get("path") or ""), str(action.get("title") or "Artwork"))
        elif name == "play":
            movie_id = str(action.get("movie_id") or "")
            from_beginning = bool(action.get("from_beginning", False))
            ok = self._play_cinema_movie(movie_id, from_beginning=from_beginning)
            if not ok:
                self.notify("MOVIE COULD NOT START")
        elif name == "play_on":
            self.open_cast_screen(
                str(action.get("movie_id") or ""), str(action.get("title") or "Movie"),
                return_to_detail=True,
            )

    # -- Cast / Play On ------------------------------------------------------
    def open_cast_screen(self, movie_id: str, title: str = "Movie", *, return_to_detail: bool = False) -> bool:
        if self.cat_mode or not movie_id:
            return False
        self.play_on_screen = CastScreen(
            self.cast_manager, movie_id, title, return_to_detail=return_to_detail,
        )
        self.controller.suspend()
        return True

    def close_cast_screen(self) -> bool:
        if self.play_on_screen is None:
            return False
        self.play_on_screen.close()
        self.play_on_screen = None
        if (
            not self.guide_open and not self.home_open and not self.home_settings_open
            and self.cinema_browser is None and self.media_detail is None
            and self.youtube_app is None and not self.cat_mode
            and not self.playback_chooser_open
        ):
            self.controller.resume()
        return True

    def _handle_cast_action(self, action: Any) -> None:
        if not isinstance(action, dict):
            return
        name = str(action.get("action") or "")
        if name == "close":
            self.close_cast_screen()
            return
        if name == "play_on":
            movie_id = str(action.get("movie_id") or "")
            device_id = str(action.get("device_id") or "")
            return_to_detail = bool(action.get("return_to_detail", False))
            movie = self.cinema_service.find_movie(movie_id) if movie_id else None
            if movie is None:
                self.notify("ITEM NO LONGER IN LOCAL CATALOG")
                self.close_cast_screen()
                return
            result = self.cast_manager.play_on(movie, device_id, from_beginning=False)
            action_name = str(result.get("action") or "")
            if action_name == "unavailable":
                self.notify(str(result.get("reason") or "DEVICE UNAVAILABLE"), seconds=3.0)
                self.close_cast_screen()
                if return_to_detail and self.media_detail is None:
                    self.open_media_detail(movie_id)
                return
            if action_name == "dlna_browse":
                self.notify(str(result.get("reason") or "DLNA BROWSING ONLY"), seconds=4.0)
                self.close_cast_screen()
                if return_to_detail and self.media_detail is None:
                    self.open_media_detail(movie_id)
                return
            mode = str(result.get("mode") or self.playback_mode)
            if action_name == "remote_play":
                self.notify(f"PLAYING ON {device_id.upper()} ({str(result.get('capability') or '').upper()})", seconds=3.0)
                self.close_cast_screen()
                return
            self.close_cast_screen()
            if self.media_detail is not None:
                self.close_media_detail()
            self._playback_destination_override = device_id
            self._play_cinema_movie(movie_id, from_beginning=False, destination=device_id)
            return

    def _open_artwork_path(self, path: str, title: str = "Artwork") -> bool:
        """Open one private cached artwork file fullscreen in Chromium if possible."""
        clean = str(path or "").strip()
        if not clean or not os.path.isfile(clean) or self.cat_mode:
            self.notify("NO GRAPHICAL ARTWORK AVAILABLE")
            return False
        availability = detect_player("chromium", env=self._player_env, socket_dir=self._player_socket_dir)
        if not availability.available:
            self.notify("ARTWORK VIEWER UNAVAILABLE - " + availability.reason, seconds=3.0)
            return False
        media = PlaybackMedia(
            kind="artwork", title=str(title or "Artwork"), source=clean,
            browser_source=clean, source_label="PRIVATE CACHED ARTWORK",
        )
        result = self._run_graphical_playback(media, "chromium")
        if result.status in ("failed", "fallback"):
            self.notify(result.error or "ARTWORK VIEWER FAILED", seconds=3.0)
            return False
        self.notify("RETURNED TO MATTFLIX", seconds=2.0)
        return True

    # -- Milestone 6 optional YouTube app and official URL handler -----------
    def open_youtube_app(self, initial_tab: str = "search") -> bool:
        if self.cat_mode:
            return False
        if self.cinema_browser is not None:
            self.close_cinema_browser()
        if self.media_detail is not None:
            self.close_media_detail()
        self.home_open = False
        self.home_settings_open = False
        self.playback_chooser_open = False
        self._youtube_config_input = None
        self._cancel_youtube_signin()
        if self.guide_open:
            self.guide_open = False
            self.guide_from_startup = False
            self.guide_category = None
        self._digit_buffer = None
        self._youtube_on_screen_keyboard = None
        self.controller.suspend()
        self.youtube_app = YouTubeApp(self._ensure_youtube_service())
        self.youtube_app.open(initial_tab=initial_tab)
        return True

    def close_youtube_app(self, *, resume: bool = True) -> bool:
        if self.youtube_app is None:
            return False
        self.youtube_app.close()
        self.youtube_app = None
        if resume and not self.guide_open and not self.home_open and not self.cat_mode:
            self.controller.resume()
        return True

    def _youtube_feedback(self, message: str, seconds: float = 4.0) -> None:
        if self.youtube_app is not None:
            self.youtube_app._set_message(message, seconds)
        else:
            self.notify(message, seconds=seconds)

    def _youtube_on_screen_keyboard(self) -> Any:
        """Return the shared YouTube on-screen keyboard, creating it once."""
        if self.youtube_app is None:
            return None
        keyboard = getattr(self, "_youtube_on_screen_keyboard", None)
        if keyboard is None:
            keyboard = OnScreenKeyboard("YOUTUBE SEARCH")
            self._youtube_on_screen_keyboard = keyboard
        return keyboard

    def _handle_youtube_action(self, action: Any) -> None:
        if not isinstance(action, dict):
            return
        name = str(action.get("action") or "")
        if name == "close":
            self.close_youtube_app()
        elif name == "home":
            self.close_youtube_app(resume=False)
            self.open_home()
        elif name == "open":
            # Keep the YouTube screen and its search position.  The Chromium
            # player suspends the parent UI and returns to it when it closes.
            self._youtube_open_from_playback = True
            self._open_official_youtube_url(
                str(action.get("url") or ""), str(action.get("title") or "YouTube"),
                context="youtube",
            )

    def _open_official_youtube_url(self, url: str, title: str = "YouTube", *, context: str = "youtube") -> bool:
        """Validate and open one official YouTube page through Chromium.

        Shared by the YouTube app, movie trailers, Aviation, News and public
        broadcast links.  Only official viewing URLs are accepted; no media
        is extracted, proxied, downloaded or rehosted.
        """
        target = parse_youtube_target(str(url or ""))
        if target is None:
            self._youtube_feedback("NO OFFICIAL YOUTUBE LINK AVAILABLE", 4.0)
            return False
        return self._open_youtube_target(target, title, context=context)

    def _open_youtube_target(self, target: Any, title: str = "YouTube", *, context: str = "youtube") -> bool:
        if self.cat_mode:
            return False
        prefix = {
            "trailer": "TRAILER", "aviation": "AVIATION YOUTUBE",
            "news": "NEWS VIDEO", "public": "PUBLIC BROADCAST",
        }.get(context, "YOUTUBE")
        provider = "official-youtube"
        try:
            provider = str(getattr(self.app_settings, "youtube_playback_provider", provider) or provider)
        except Exception:
            pass
        # The default is Yout-ube Redirect, but explicit official mode stays
        # official.  Tests and embeds that ask for the official page are kept
        # on youtube.com.
        # YouTube search/detail playback uses the official page by default.
        # The Settings switch changes the provider for other integrations.
        if context == "youtube":
            provider = "official-youtube"
        resolved = resolve_youtube_playback_url(target, provider)
        if not resolved:
            resolved = getattr(target, "url", "") or ""
            provider = "official-youtube"
        source_label = "OFFICIAL YOUTUBE VIEWING PAGE" if provider == "official-youtube" else "YOUT-UBE PLAYBACK PROVIDER"
        media = PlaybackMedia(
            kind="youtube" if context == "youtube" else context,
            title=str(title or "YouTube"), source=resolved, browser_source=resolved,
            source_label=source_label,
        )
        availability = detect_player("chromium", env=self._player_env, socket_dir=self._player_socket_dir)
        if not availability.available:
            message = f"{prefix} UNAVAILABLE - {availability.reason} - OFFICIAL PAGE: {target.url}"
            if context == "youtube":
                self._youtube_feedback(message, 4.0)
            else:
                self.notify(message, seconds=4.0)
            return False
        result = self._run_graphical_playback(media, "chromium")
        if result.status in ("failed", "fallback") and provider != "official-youtube":
            fallback_url = getattr(target, "url", "") or ""
            if fallback_url and fallback_url != resolved:
                fallback_media = PlaybackMedia(
                    kind=media.kind, title=media.title, source=fallback_url, browser_source=fallback_url,
                    source_label="OFFICIAL YOUTUBE VIEWING PAGE (FALLBACK)",
                )
                result = self._run_graphical_playback(fallback_media, "chromium")
                if result.status in ("completed", "exited", "stopped"):
                    if context == "youtube":
                        self._youtube_feedback("RETURNED TO MATTFLIX · YOUTUBE", 2.4)
                    else:
                        self.notify(f"RETURNED TO MATTFLIX · {prefix}", seconds=2.4)
                    return True
        if result.status in ("failed", "fallback"):
            message = (result.error or f"{prefix} FAILED") + " - OFFICIAL PAGE: " + target.url
            if context == "youtube":
                self._youtube_feedback(message, 4.0)
            else:
                self.notify(message, seconds=4.0)
            return False
        if context == "trailer":
            self.notify("TRAILER CLOSED - RETURNED TO MATTFLIX", seconds=2.2)
        elif context == "youtube":
            self._youtube_feedback("RETURNED TO MATTFLIX · YOUTUBE", 2.4)
        else:
            self.notify(f"RETURNED TO MATTFLIX · {prefix}", seconds=2.4)
        return True

    def _open_trailer_url(self, url: str, title: str = "Official Trailer") -> bool:
        """Open one official YouTube trailer page in fullscreen Chromium."""
        target = parse_youtube_target(str(url or ""))
        if target is None or not target.video_id:
            self.notify("NO OFFICIAL YOUTUBE TRAILER LINK AVAILABLE")
            return False
        return self._open_youtube_target(target, str(title or "Official Trailer"), context="trailer")

    def _movie_resume_start(self, movie: Any, from_beginning: bool = False) -> float:
        if from_beginning:
            start = 0.0
        else:
            state = self.cinema_service.state
            saved = state.position(movie.movie_id)
            if state.is_finished(movie.movie_id) and saved >= movie.effective_duration - 1.0:
                start = 0.0
            else:
                start = max(0.0, saved)
        try:
            settings = self.app_settings
            if settings is not None and settings.skip_intro:
                markers = verified_skip_markers(
                    str(getattr(movie, "movie_id", "") or ""), float(getattr(movie, "effective_duration", 0.0) or 0.0),
                )
                intro_start = markers.get("intro_start")
                intro_end = markers.get("intro_end")
                if intro_end is not None and intro_end > start:
                    near_start = from_beginning or intro_start is None or intro_start - 2.0 <= start < intro_end
                    if near_start:
                        start = intro_end
        except Exception:
            pass
        return max(0.0, start)

    def _play_cinema_movie(
        self, movie_id: str, *, from_beginning: bool = False, destination: str = "",
    ) -> bool:
        if not movie_id or self.cat_mode:
            return False
        override = self._playback_destination_override
        self._playback_destination_override = ""
        dest = str(destination or override or self.cast_manager.default_destination(self.app_settings) or "auto")
        movie = self.cinema_service.find_movie(movie_id)
        if dest not in DESTINATION_MODE and dest != "auto" and movie is not None:
            result = self.cast_manager.play_on(movie, dest, from_beginning=from_beginning)
            result_name = str(result.get("action") or "")
            if result_name == "local_play":
                dest = str(result.get("device_id") or dest)
            elif result_name == "remote_play":
                self.notify(f"PLAYING ON {dest} ({str(result.get('capability') or '').upper()})", seconds=3.0)
                return True
            elif result_name == "dlna_browse":
                self.notify(str(result.get("reason") or "DLNA BROWSING ONLY"), seconds=4.0)
                return True
            else:
                self.notify(str(result.get("reason") or "DEVICE UNAVAILABLE"), seconds=3.0)
                return False
        mode = DESTINATION_MODE.get(dest, self.playback_mode)
        play_dest = dest if dest in DESTINATION_MODE else f"local_{mode}"
        if movie is not None and is_native_mode(mode):
            return self._play_movie_external(
                movie, from_beginning=from_beginning, mode_override=mode, destination=play_dest,
            )
        if movie is None:
            self.notify("MOVIE NOT FOUND IN LOCAL CATALOG", seconds=2.4)
            return False
        return self._play_cinema_movie_ascii(movie_id, from_beginning=from_beginning)

    def _play_movie_external(
        self, movie: Any, *, from_beginning: bool = False,
        mode_override: Optional[str] = None, destination: Optional[str] = None,
    ) -> bool:
        mode = normalize_playback_mode(mode_override, self.playback_mode) if mode_override else self.playback_mode
        play_dest = destination if destination in LOCAL_DESTINATIONS else f"local_{mode}"
        label = PLAYBACK_LABELS.get(mode, mode)
        availability = detect_player(mode, env=self._player_env, socket_dir=self._player_socket_dir)
        if not availability.available:
            # Native playback never silently falls back to ASCII video.
            self.notify(
                f"{label.upper()} UNAVAILABLE - {availability.reason} - SELECT ASCII VIDEO (EXPERIMENTAL) TO CONVERT",
                seconds=3.4,
            )
            return False
        if str(getattr(movie, "source", "")) == "synthetic":
            self.notify(
                "SYNTHETIC TEST FOOTAGE HAS NO NATIVE FILE - SELECT ASCII VIDEO (EXPERIMENTAL)",
                seconds=3.2,
            )
            return False
        start = self._movie_resume_start(movie, from_beginning=from_beginning)
        skip_credits_at = 0.0
        try:
            if self.app_settings is not None and self.app_settings.skip_credits:
                markers = verified_skip_markers(movie.movie_id, float(movie.effective_duration or 0.0))
                skip_credits_at = float(markers.get("credits_start", 0.0) or 0.0)
        except Exception:
            skip_credits_at = 0.0
        try:
            media, error = self._prepare_native_movie_media(
                movie, start,
                channel_key=str(getattr(self, "controller", None).channel_key if getattr(self, "controller", None) else ""),
            )
            if media is None:
                self.notify(error or "MOVIE FILE UNAVAILABLE", seconds=3.0)
                return False
            media = PlaybackMedia(
                kind=media.kind, title=media.title, source=media.source,
                browser_source=media.browser_source, is_live=media.is_live,
                movie_id=media.movie_id, start_position=start,
                duration=media.duration, source_label=media.source_label,
                skip_credits_at=skip_credits_at, subtitle_file=media.subtitle_file,
                subtitle_off=media.subtitle_off, channel_key=media.channel_key,
                schedule_key=media.schedule_key, seekable=media.seekable,
            )
            result = self._run_graphical_playback(media, mode)
        finally:
            self._release_remote_mounts()
        action = str(getattr(result, "action", "") or "")
        target = str(getattr(result, "target", "") or "")
        if action == "tune" and target:
            if self.media_detail is not None:
                self.close_media_detail()
            if self.cinema_browser is not None:
                self.close_cinema_browser()
            self._tune(target)
            return True
        if action == "last_channel" and self._previous_channel_key:
            if self.media_detail is not None:
                self.close_media_detail()
            if self.cinema_browser is not None:
                self.close_cinema_browser()
            self.toggle_last_channel()
            return True
        if action == "home":
            if self.media_detail is not None:
                self.close_media_detail()
            if self.cinema_browser is not None:
                self.close_cinema_browser()
            self.open_home()
            return True
        if action == "guide":
            if self.media_detail is not None:
                self.close_media_detail()
            if self.cinema_browser is not None:
                self.close_cinema_browser()
            self.open_guide()
            return True
        if result.status in ("failed", "fallback"):
            self.notify(
                (result.error or "FULLSCREEN PLAYER FAILED")
                + " - SELECT ASCII VIDEO (EXPERIMENTAL) TO CONVERT",
                seconds=3.4,
            )
            return False
        if result.status == "completed":
            next_episode = self.cinema_service.next_episode(movie)
            is_episode = str(getattr(movie, "media_kind", "") or "") == "episode"
            if next_episode is not None and is_episode:
                if self.app_settings is not None and not self.app_settings.autoplay_next:
                    self.notify(f"AUTOPLAY OFF - NEXT EPISODE: {next_episode.title}", seconds=2.6)
                    return True
                self._start_up_next(movie, next_episode, destination=play_dest)
                return True
            if is_episode:
                self.notify(f"FINAL EPISODE COMPLETE: {movie.title}", seconds=2.4)
                self.open_media_detail(movie.movie_id)
                return True
            self.notify(f"FINISHED: {movie.title}", seconds=2.4)
        elif result.status == "stopped":
            self.notify(f"RETURNED TO MATTFLIX · {movie.title}", seconds=2.4)
        else:
            self.notify(f"PLAYER CLOSED · {movie.title}", seconds=2.4)
        return True

    def _play_cinema_movie_ascii(self, movie_id: str, *, from_beginning: bool = False) -> bool:
        if not movie_id or self.cat_mode:
            return False
        if self.media_detail is not None:
            self.close_media_detail()
        self.close_cinema_browser()
        active = self.controller.pending or self.controller.current
        if active is not None and active.id in CINEMA_ACTIVE_KEYS:
            target = active
            self.controller.resume()
        else:
            self._tune("cinema")
            target = self.controller.pending or self.controller.current
        if target is None or not hasattr(target, "start_on_demand"):
            self.notify("CH 38 MATTFLIX CINEMA UNAVAILABLE")
            return False
        ok = bool(target.start_on_demand(movie_id, from_beginning=from_beginning))
        if ok:
            movie = self.cinema_service.find_movie(movie_id)
            title = movie.title if movie is not None else "MOVIE"
            self.notify(("FROM BEGINNING: " if from_beginning else "PLAYING: ") + title)
        else:
            self.notify("MOVIE NOT FOUND IN LOCAL CATALOG")
        return ok

    # -- continuous playback controller --------------------------------------
    @staticmethod
    def _episode_title(movie: Any, record: Any = None) -> str:
        series = str(getattr(movie, "series", "") or "").strip()
        season = int(getattr(movie, "season", 0) or 0)
        episode = int(getattr(movie, "episode", 0) or 0)
        base = str(getattr(movie, "title", "") or "Episode").strip()
        if record is not None:
            try:
                info = record.episode(season, episode)
                if info:
                    base = str(info.get("name") or base).strip()
            except Exception:
                pass
        if series and season and episode:
            return f"{series} - S{season:02d}E{episode:02d} {base}"
        return base

    def _start_up_next(self, movie: Any, next_episode: Any, *, destination: str) -> None:
        hours = int(getattr(self.app_settings, "still_watching_hours", 0) or 0) if self.app_settings is not None else 0
        if hours > 0 and self.continuous_watch_seconds >= hours * 3600.0:
            self._still_watching_next_movie = next_episode
            self._still_watching_source_movie = movie
            self.up_next.show_still_watching(
                hours=hours, pending_next_id=next_episode.movie_id, destination=destination,
            )
            self.notify("ARE YOU STILL WATCHING?", seconds=2.0)
            return
        record = None
        if self.metadata_service is not None:
            try:
                lookup = self.metadata_service.lookup(next_episode)
                record = getattr(lookup, "record", None)
            except Exception:
                record = None
        description = f"Next episode of {getattr(movie, 'series', '') or next_episode.title}."
        thumbnail = ""
        if record is not None:
            try:
                info = record.episode(int(next_episode.season), int(next_episode.episode))
                if info and str(info.get("overview") or "").strip():
                    description = str(info.get("overview")).strip()
            except Exception:
                pass
            try:
                thumbnail = self.metadata_service.artwork_path(record, "backdrop") or self.metadata_service.artwork_path(record, "poster")
            except Exception:
                thumbnail = ""
        self._up_next_source_movie_id = str(getattr(movie, "movie_id", "") or "")
        self.up_next.show_episode(
            next_episode,
            title=self._episode_title(next_episode, record),
            description=description,
            thumbnail_path=thumbnail,
            countdown=int(getattr(self.app_settings, "autoplay_countdown", 10) or 10),
            destination=destination,
        )

    def _handle_up_next_action(self, action: Any) -> None:
        if not action:
            return
        source_id = str(getattr(self, "_up_next_source_movie_id", "") or "")
        if action == "continue":
            pending_id = self.up_next.pending_next_id
            destination = self.up_next.destination
            self.up_next.hide()
            self.continuous_watch_seconds = 0.0
            next_movie = self.cinema_service.find_movie(pending_id) if pending_id else None
            if next_movie is None and self._still_watching_next_movie is not None:
                next_movie = self._still_watching_next_movie
            source_movie = self.cinema_service.find_movie(source_id) if source_id else None
            if source_movie is None:
                source_movie = self._still_watching_source_movie
            self._still_watching_next_movie = None
            self._still_watching_source_movie = None
            if next_movie is not None:
                self._start_up_next(source_movie or next_movie, next_movie, destination=destination)
            elif source_id:
                self.open_media_detail(source_id)
            return
        if action == "play":
            next_id = self.up_next.next_movie_id
            if not next_id and self.up_next.pending_next_id:
                next_movie = self.cinema_service.find_movie(self.up_next.pending_next_id)
                next_id = self.up_next.next_movie_id if next_movie is not None else ""
            destination = self.up_next.destination
            self.up_next.hide()
            if next_id:
                self._playback_destination_override = destination if destination not in ("", "auto") else ""
                if not self._play_cinema_movie(next_id, from_beginning=True):
                    self.notify("NEXT EPISODE FILE UNAVAILABLE", seconds=2.8)
                    if source_id:
                        self.open_media_detail(source_id)
            elif source_id:
                self.open_media_detail(source_id)
            return
        if action == "cancel":
            self.up_next.hide()
            self.continuous_watch_seconds = 0.0
            if source_id:
                self.open_media_detail(source_id)
            return

    def _tick_continuous(self, dt: float) -> None:
        if self.sleep_timer_deadline is not None and time.monotonic() >= self.sleep_timer_deadline:
            self.sleep_timer_deadline = None
            self.paused = True
            self.up_next.hide()
            self.notify("SLEEP TIMER EXPIRED - PAUSED", seconds=4.0)
        if self.up_next.visible:
            action = self.up_next.tick(dt)
            if action:
                self._handle_up_next_action(action)
            return
        if self.paused or self.cat_mode:
            return
        channel = self.controller.current
        on_demand = bool(getattr(channel, "on_demand", False))
        if on_demand or self.media_detail is not None:
            self.continuous_watch_seconds += max(0.0, float(dt))

    def _consume_channel_continuation(self) -> None:
        channel = self.controller.current
        getter = getattr(channel, "consume_return_to_detail", None)
        if not callable(getter):
            return
        try:
            movie_id = getter()
        except Exception:
            movie_id = ""
        if movie_id and self.media_detail is None:
            self.open_media_detail(movie_id)
            self.notify("SERIES DETAIL", seconds=2.4)

    def cycle_performance(self) -> None:
        self.profile, new_fps = next_performance(self.profile)
        self.fps = new_fps
        self._pacer.reset_counters()
        self._pacer.set_fps(new_fps)
        self.notify(f"Performance: {self.profile.upper()} · {new_fps} FPS", seconds=2.0)

    def _tune(self, key: str) -> None:
        # The guide/Home suspends live decoding; resume before tuning
        # (including selecting the same live channel again).
        self.home_open = False
        self.home_settings_open = False
        self.playback_chooser_open = False
        self._stop_guide_preview()
        self.guide_preview_identity = None
        self.controller.resume()
        if key == "shuffle":
            self.controller.enable_shuffle()
            self.notify("Shuffle mode ON")
        else:
            changed = self.controller.switch_to(key)
            if changed:
                old = self.last_channel_key
                if old and old != key and old in TUNABLE_KEYS:
                    self._previous_channel_key = old
                self.last_channel_key = key
                self._persist_state()
            try:
                if key == "vulnwatch":
                    self.notify("CH 00 VULNWATCH - READ-ONLY")
                else:
                    self.notify("Tuned to " + channel_info(key)["name"])
            except KeyError:
                pass
        try:
            banner_info = SHUFFLE_INFO if key == "shuffle" else channel_info(key)
        except KeyError:
            return
        self.channel_banner_key = banner_info["key"]
        self.channel_banner_program = current_program(
            banner_info, time.time(), provider=self.schedule_provider
        )
        self.channel_banner_timer = 4.0
        if self.ambient_mode:
            if key in ALL_AMBIENT_KEYS:
                self.ambient_elapsed = 0.0
                self.ambient_brand_timer = 4.0
            else:
                self.ambient_mode = False
                self.ambient_brand_timer = 0.0
        if not self.cat_mode and not self._native_active:
            self._maybe_auto_native(key)

    # -- MattFlix 2.6 native fullscreen television -------------------------

    def _native_video_key(self, key: str) -> bool:
        return key in LIVE_KEYS or key in CINEMA_ACTIVE_KEYS

    def _tune_in_native(self, key: str) -> bool:
        """Tune a target channel while the native player loop is active."""
        if key not in TUNABLE_KEYS:
            return False
        self._tune(key)
        try:
            self.controller.update(max(1.0, float(self.controller.TRANSITION_SECONDS) + 0.2))
        except Exception:
            pass
        return True

    def _maybe_auto_native(self, key: str) -> bool:
        """Start native playback automatically for a video-backed channel."""
        if self.cat_mode or self._native_active or not self._native_video_key(key):
            return False
        if not is_native_mode(self.playback_mode):
            return False
        if (
            self.home_open or self.home_settings_open or self.guide_open
            or self.playback_chooser_open or self.cinema_browser is not None
            or self.media_detail is not None or self.youtube_app is not None
        ):
            return False
        channel = self._current_channel()
        if channel is None or str(getattr(channel, "id", "")) != key:
            return False
        availability = detect_player(self.playback_mode, env=self._player_env, socket_dir=self._player_socket_dir)
        if not availability.available:
            # Never let terminal ASCII conversion replace native video silently.
            try:
                channel.suspend()
            except Exception:
                pass
            self.notify(
                (availability.reason or "NATIVE PLAYER UNAVAILABLE")
                + " - PRESS P TO CHOOSE ASCII VIDEO (EXPERIMENTAL) FOR TESTING",
                seconds=3.6,
            )
            return False
        if key in LIVE_KEYS:
            media, _error = live_media_for_channel(channel, self.playback_mode)
            if media is None:
                # No authorized live source right now, or explicit synthetic
                # test mode.  The channel shows its own offline slate; no
                # terminal ASCII decoder is started for a real source.
                message = _error or "NO AUTHORIZED LIVE SOURCE AVAILABLE"
                if "SYNTHETIC" in message.upper():
                    message += " - SELECT ASCII VIDEO (EXPERIMENTAL)"
                self.notify(message + " - NATIVE PLAYBACK NOT STARTED", seconds=3.4)
                return False
        elif key in CINEMA_ACTIVE_KEYS:
            service = getattr(channel, "service", self.cinema_service)
            try:
                slot = service.slot_at(time.time(), key)
            except Exception:
                slot = None
            if slot is None:
                try:
                    status = service.virtual_channel_status(key, time.time()) if key in VIRTUAL_ACTIVE_KEYS else service.status
                except Exception:
                    status = ""
                self.notify((status or "NO PROGRAM AVAILABLE") + " - NATIVE PLAYBACK NOT STARTED", seconds=3.0)
                return False
            if not bool(getattr(slot, "in_intermission", False)):
                movie = getattr(slot, "movie", None)
                if str(getattr(movie, "source", "")) == "synthetic":
                    try:
                        channel.suspend()
                    except Exception:
                        pass
                    self.notify(
                        "SYNTHETIC TEST FOOTAGE HAS NO NATIVE FILE - SELECT ASCII VIDEO (EXPERIMENTAL)",
                        seconds=3.2,
                    )
                    return False
        self._run_native_tv(self.playback_mode, key, availability=availability)
        return True

    def _current_channel(self) -> Any:
        return self.controller.pending or self.controller.current

    def _native_step_channel(self, current_key: str, step: int) -> str:
        keys = [item["key"] for item in self._manual_navigation_items()]
        if not keys:
            return current_key
        if current_key in keys:
            return keys[(keys.index(current_key) + int(step)) % len(keys)]
        return keys[0] if step > 0 else keys[-1]

    def _native_overlay_text(
        self, key: str, *, program_title: str = "", slot: Any = None, extra: str = "",
    ) -> str:
        try:
            info = channel_info(key)
        except KeyError:
            info = {"number": "", "name": key}
        number = str(info.get("number") or "").strip()
        name = str(info.get("name") or key).upper()
        lines = [f"CH {number:>2}  {name}"] if number else [name]
        if program_title:
            lines.append(program_title.upper())
            if slot is not None:
                try:
                    start_t = time.strftime("%H:%M", time.localtime(float(slot.start_ts)))
                    end_t = time.strftime("%H:%M", time.localtime(float(slot.feature_end_ts)))
                    lines.append(f"{start_t}-{end_t}")
                except Exception:
                    pass
        else:
            try:
                program = current_program(info, time.time(), provider=self.schedule_provider)
                if program is not None:
                    lines.append(f"{program.marker} {program.title}".strip())
            except Exception:
                pass
        if extra:
            lines.append(extra)
        return "\n".join(line for line in lines if line)[:500]

    def _control_show(self, control: Any, text: str, duration_ms: int = 2500) -> bool:
        try:
            show = getattr(control, "show_text", None) or getattr(control, "show_overlay", None)
            if callable(show):
                return bool(show(str(text or ""), int(duration_ms)))
        except Exception:
            return False
        return False

    # ---- fullscreen playback overlay (mpv OSD, no mouse) -----------------

    def _playback_overlay_controls(self, media: Any, state: Dict[str, Any]) -> List[Tuple[str, str]]:
        is_live = bool(getattr(media, "is_live", False))
        items = [
            ("back_guide", "Back to Guide"),
            ("home", "Home"),
            ("start_over", "Start Over"),
            ("rewind", "Rewind 10s"),
            ("play_pause", "Play/Pause"),
            ("forward", "Forward 30s"),
            ("volume_down", "Volume -"),
            ("volume_up", "Volume +"),
            ("mute", "Mute"),
            ("captions", "Captions"),
            ("audio", "Audio Track"),
            ("bluetooth", "Bluetooth Audio"),
            ("settings", "Playback Settings"),
            ("info", "Playback Info"),
        ]
        if is_live:
            items.insert(3, ("go_live", "Go Live"))
        return items

    def _playback_overlay_show(self, control: Any, media: Any, state: Dict[str, Any], *, force: bool = False) -> None:
        ov = state.setdefault("overlay", {})
        if not force and not ov.get("visible"):
            return
        ov["visible"] = True
        ov["hide_at"] = time.monotonic() + (9999.0 if ov.get("menu") else 5.0)
        controls = self._playback_overlay_controls(media, state)
        if not controls:
            return
        ov["controls"] = controls
        focus = max(0, min(int(ov.get("focus", 4)), len(controls) - 1))
        ov["focus"] = focus
        title = str(getattr(media, "title", "") or "MattFlix")
        source = str(getattr(media, "source_label", "") or "")
        pos = 0.0
        dur = 0.0
        try:
            pos = float(control.position()) if callable(getattr(control, "position", None)) else float(getattr(media, "start_position", 0.0) or 0.0)
        except Exception:
            pos = 0.0
        try:
            dur = float(control.duration()) if callable(getattr(control, "duration", None)) else float(getattr(media, "duration", 0.0) or 0.0)
        except Exception:
            dur = float(getattr(media, "duration", 0.0) or 0.0)
        if dur <= 0.0:
            dur = float(getattr(media, "duration", 0.0) or 0.0)
        pos = max(0.0, min(pos, dur if dur > 0 else pos))
        def fmt(sec: float) -> str:
            sec = max(0, int(sec))
            h = sec // 3600
            m = (sec % 3600) // 60
            s = sec % 60
            return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"
        bar_w = 28
        filled = int(round((pos / dur) * bar_w)) if dur > 0 else 0
        filled = max(0, min(bar_w, filled))
        bar = "█" * filled + "░" * (bar_w - filled)
        paused = bool(control.paused()) if callable(getattr(control, "paused", None)) else False
        muted = bool(control.muted()) if callable(getattr(control, "muted", None)) else False
        vol = control.volume() if callable(getattr(control, "volume", None)) else 100
        menu = ov.get("menu") or ""
        lines = []
        lines.append(f"{title}")
        if source:
            lines.append(source)
        lines.append(f"{fmt(pos)} / {fmt(dur) if dur > 0 else 'LIVE'}  {bar}")
        lines.append(("PAUSED" if paused else "PLAYING") + f"   VOL {int(vol)}" + (" MUTED" if muted else ""))
        # controls row
        row = []
        for i, (_cid, label) in enumerate(controls):
            if _cid == "play_pause":
                label = "Pause" if not paused else "Play"
            if _cid == "mute":
                label = "Unmute" if muted else "Mute"
            if i == focus:
                row.append(f"[ {label} ]")
            else:
                row.append(f"  {label}  ")
        # wrap controls into two lines
        mid = max(4, len(row) // 2)
        lines.append("".join(row[:mid]))
        lines.append("".join(row[mid:]))
        if menu == "captions":
            lines.append("CAPTIONS: Up/Down select  Enter apply  Esc back")
            tracks = control.list_subtitle_tracks() if callable(getattr(control, "list_subtitle_tracks", None)) else []
            sel = int(ov.get("menu_index", 0))
            for i, t in enumerate(tracks[:8]):
                mark = ">" if i == sel else " "
                cur = "*" if t.get("selected") else " "
                lines.append(f"{mark}{cur} {t.get('label','Track')}")
            if not tracks:
                lines.append("  No subtitles available")
        elif menu == "audio":
            lines.append("AUDIO: Up/Down select  Enter apply  Esc back")
            tracks = control.list_audio_tracks() if callable(getattr(control, "list_audio_tracks", None)) else []
            sel = int(ov.get("menu_index", 0))
            for i, t in enumerate(tracks[:8]):
                mark = ">" if i == sel else " "
                cur = "*" if t.get("selected") else " "
                lines.append(f"{mark}{cur} {t.get('label','Track')}")
            if not tracks:
                lines.append("  No audio tracks available")
        elif menu == "bluetooth":
            lines.append("BLUETOOTH / AUDIO OUTPUT")
            for line in self._playback_bluetooth_lines(control, ov)[:8]:
                lines.append(line)
        elif menu == "settings":
            lines.append("PLAYBACK SETTINGS: Left/Right adjust  Esc back")
            sdelay = control.subtitle_delay() if callable(getattr(control, "subtitle_delay", None)) else 0.0
            adelay = control.audio_delay() if callable(getattr(control, "audio_delay", None)) else 0.0
            sscale = control.subtitle_scale() if callable(getattr(control, "subtitle_scale", None)) else 1.0
            sel = int(ov.get("menu_index", 0))
            opts = [
                f"Subtitle size: {sscale:.2f}x",
                f"Subtitle delay: {sdelay:+.1f}s",
                f"Audio sync: {adelay:+.1f}s",
                "Autoplay next episode: " + ("ON" if getattr(self.app_settings, 'autoplay_next', True) else "OFF"),
            ]
            for i, opt in enumerate(opts):
                lines.append(("> " if i == sel else "  ") + opt)
        elif menu == "info":
            lines.append("PLAYBACK INFO  (I/Esc closes)")
            lines.append(f"Mode: {str(getattr(control,'mode','')).upper()}  Volume: {int(vol)}  Muted: {'YES' if muted else 'NO'}")
            lines.append(f"Position: {fmt(pos)} / {fmt(dur) if dur>0 else 'LIVE'}")
        else:
            lines.append("Enter: select   Arrows: move/seek   Esc: back   G: guide   H: home")
        msg = str(ov.get("message") or "").strip()
        if msg:
            lines.append(msg)
        # Use ASS tags for black box + amber highlight feel (mpv renders over video).
        # Keep it simple/plain for compatibility.
        text = "\n".join(lines[:14])
        try:
            control.show_text(text, 5200)
        except Exception:
            try:
                control.show_overlay(text, 5200)
            except Exception:
                pass

    # Compatibility aliases.
    def _show_playback_overlay(self, control, media, state, *, force=False):
        return self._playback_overlay_show(control, media, state, force=force)

    def _hide_playback_overlay(self, control=None, state=None, *a, **k):
        if state is None:
            return None
        return self._playback_overlay_hide(state)

    def _playback_overlay_hide(self, state: Dict[str, Any]) -> None:
        ov = state.setdefault("overlay", {})
        ov["visible"] = False
        ov["menu"] = ""
        ov["message"] = ""

    def _playback_bluetooth_lines(self, control: Any, ov: Dict[str, Any]) -> List[str]:
        # Best-effort local BlueZ/PipeWire status; no disconnect of Spotlight.
        lines = []
        try:
            import subprocess as _sp
            sink = _sp.run(["pactl", "get-default-sink"], capture_output=True, text=True, timeout=1.5)
            name = (sink.stdout or "").strip() or "unknown"
            lines.append(f"Output: {name[:60]}")
        except Exception:
            lines.append("Output: unavailable (pactl not available)")
        try:
            import subprocess as _sp
            devs = _sp.run(["bluetoothctl", "devices"], capture_output=True, text=True, timeout=1.5)
            paired = [ln.strip() for ln in (devs.stdout or "").splitlines() if ln.strip().startswith("Device ")]
            if not paired:
                lines.append("No paired Bluetooth devices found.")
            for i, ln in enumerate(paired[:5]):
                mark = ">" if i == int(ov.get("bt_index", 0)) else " "
                parts = ln.split(" ", 2)
                addr = parts[1] if len(parts) > 1 else ""
                label = parts[2] if len(parts) > 2 else addr
                status = "?"
                try:
                    info = _sp.run(["bluetoothctl", "info", addr], capture_output=True, text=True, timeout=1.5)
                    txt = info.stdout or ""
                    connected = "Connected: yes" in txt
                    status = "CONNECTED" if connected else "paired"
                except Exception:
                    status = "paired"
                lines.append(f"{mark} {label[:34]} [{status}]")
            lines.append("Enter: connect/disconnect  R: refresh  B/Esc: back")
            lines.append("Spotlight remote is not disconnected.")
        except Exception:
            lines.append("Bluetooth status unavailable (bluetoothctl not available)")
            lines.append("Press Esc/B to return.")
        return lines

    def _playback_overlay_action(self, control: Any, media: Any, key: str, state: Dict[str, Any]) -> Optional[Tuple[str, str]]:
        ov = state.setdefault("overlay", {"visible": False, "focus": 4, "menu": "", "menu_index": 0})
        menu = ov.get("menu") or ""
        controls = self._playback_overlay_controls(media, state)
        if not controls:
            return None
        focus = max(0, min(int(ov.get("focus", 4)), len(controls) - 1))
        # menu handling
        if menu == "captions":
            tracks = control.list_subtitle_tracks() if callable(getattr(control, "list_subtitle_tracks", None)) else []
            if not tracks:
                tracks = [{"id": "off", "label": "No subtitles available"}]
            idx = max(0, min(int(ov.get("menu_index", 0)), len(tracks)-1))
            if key in ("up", "prev"):
                ov["menu_index"] = (idx - 1) % len(tracks)
            elif key in ("down", "next"):
                ov["menu_index"] = (idx + 1) % len(tracks)
            elif key in ("select",):
                t = tracks[idx]
                if callable(getattr(control, "set_subtitle_track", None)):
                    control.set_subtitle_track(t.get("id"))
                ov["message"] = f"Subtitle: {t.get('label')}"
                ov["menu"] = ""
            elif key in ("back", "close"):
                ov["menu"] = ""
            elif key == "left":
                if callable(getattr(control, "set_subtitle_delay", None)): control.set_subtitle_delay(-0.5)
            elif key == "right":
                if callable(getattr(control, "set_subtitle_delay", None)): control.set_subtitle_delay(0.5)
            self._playback_overlay_show(control, media, state, force=True)
            return None
        if menu == "audio":
            tracks = control.list_audio_tracks() if callable(getattr(control, "list_audio_tracks", None)) else []
            if not tracks:
                tracks = [{"id": None, "label": "No audio tracks available"}]
            idx = max(0, min(int(ov.get("menu_index", 0)), len(tracks)-1))
            if key in ("up", "prev"):
                ov["menu_index"] = (idx - 1) % len(tracks)
            elif key in ("down", "next"):
                ov["menu_index"] = (idx + 1) % len(tracks)
            elif key in ("select",):
                t = tracks[idx]
                if t.get("id") is not None and callable(getattr(control, "set_audio_track", None)):
                    control.set_audio_track(t.get("id"))
                ov["message"] = f"Audio: {t.get('label')}"
                ov["menu"] = ""
            elif key in ("back", "close"):
                ov["menu"] = ""
            elif key == "left":
                if callable(getattr(control, "set_audio_delay", None)): control.set_audio_delay(-0.1)
            elif key == "right":
                if callable(getattr(control, "set_audio_delay", None)): control.set_audio_delay(0.1)
            self._playback_overlay_show(control, media, state, force=True)
            return None
        if menu == "bluetooth":
            if key in ("back","close"):
                ov["menu"] = ""
            elif key in ("up","prev"):
                ov["bt_index"] = max(0, int(ov.get("bt_index",0)) - 1)
            elif key in ("down","next"):
                ov["bt_index"] = int(ov.get("bt_index",0)) + 1
            elif key in ("select",):
                # best-effort toggle connect/disconnect on selected paired device
                try:
                    import subprocess as _sp
                    devs = _sp.run(["bluetoothctl", "devices"], capture_output=True, text=True, timeout=1.5)
                    paired = [ln.strip().split() for ln in (devs.stdout or "").splitlines() if ln.strip().startswith("Device ")]
                    idx = max(0, min(int(ov.get("bt_index",0)), max(0,len(paired)-1)))
                    if paired:
                        addr = paired[idx][1]
                        info = _sp.run(["bluetoothctl", "info", addr], capture_output=True, text=True, timeout=1.5)
                        connected = "Connected: yes" in (info.stdout or "")
                        cmd = "disconnect" if connected else "connect"
                        _sp.run(["bluetoothctl", cmd, addr], capture_output=True, text=True, timeout=8)
                        ov["message"] = f"Bluetooth {cmd} {addr}"
                except Exception:
                    ov["message"] = "Bluetooth action unavailable"
            elif key == "refresh":
                ov["message"] = "Bluetooth list refreshed"
            self._playback_overlay_show(control, media, state, force=True)
            return None
        if menu == "settings":
            idx = max(0, min(int(ov.get("menu_index", 0)), 3))
            if key in ("up","prev"):
                ov["menu_index"] = (idx - 1) % 4
            elif key in ("down","next"):
                ov["menu_index"] = (idx + 1) % 4
            elif key in ("left",):
                if idx == 0 and callable(getattr(control,"adjust_subtitle_scale",None)): control.adjust_subtitle_scale(-0.05)
                elif idx == 1 and callable(getattr(control,"set_subtitle_delay",None)): control.set_subtitle_delay(-0.5)
                elif idx == 2 and callable(getattr(control,"set_audio_delay",None)): control.set_audio_delay(-0.1)
                elif idx == 3: self.app_settings.autoplay_next = not bool(getattr(self.app_settings,'autoplay_next',True))
            elif key in ("right","select"):
                if idx == 0 and callable(getattr(control,"adjust_subtitle_scale",None)): control.adjust_subtitle_scale(0.05)
                elif idx == 1 and callable(getattr(control,"set_subtitle_delay",None)): control.set_subtitle_delay(0.5)
                elif idx == 2 and callable(getattr(control,"set_audio_delay",None)): control.set_audio_delay(0.1)
                elif idx == 3: self.app_settings.autoplay_next = not bool(getattr(self.app_settings,'autoplay_next',True))
            elif key in ("back","close"):
                ov["menu"] = ""
            self._playback_overlay_show(control, media, state, force=True)
            return None
        if menu == "info":
            if key in ("back","close","select","info"):
                ov["menu"] = ""
            self._playback_overlay_show(control, media, state, force=True)
            return None

        # no submenu
        if key in ("up", "prev"):
            ov["focus"] = (focus - 1) % len(controls)
            self._playback_overlay_show(control, media, state, force=True)
            return None
        if key in ("down", "next"):
            ov["focus"] = (focus + 1) % len(controls)
            self._playback_overlay_show(control, media, state, force=True)
            return None
        if key == "left":
            # seek while overlay is open
            try:
                control.seek_relative(-10.0)
            except Exception:
                pass
            self._playback_overlay_show(control, media, state, force=True)
            return None
        if key == "right":
            try:
                control.seek_relative(30.0)
            except Exception:
                pass
            self._playback_overlay_show(control, media, state, force=True)
            return None
        if key in ("back","close"):
            self._playback_overlay_hide(state)
            try:
                control.show_text("", 100)
            except Exception:
                pass
            return None
        if key == "select":
            cid = controls[focus][0]
            if cid == "back_guide":
                return ("guide", "")
            if cid == "home":
                return ("home", "")
            if cid == "start_over":
                state["start_over_request"] = True
                ov["message"] = "Start over requested"
            elif cid == "go_live":
                state["go_live_request"] = True
                ov["message"] = "Go live requested"
            elif cid == "rewind":
                try: control.seek_relative(-10.0)
                except Exception: pass
            elif cid == "play_pause":
                try: control.toggle_pause()
                except Exception: pass
            elif cid == "forward":
                try: control.seek_relative(30.0)
                except Exception: pass
            elif cid == "volume_down":
                try: control.adjust_volume(-5)
                except Exception: pass
            elif cid == "volume_up":
                try: control.adjust_volume(5)
                except Exception: pass
            elif cid == "mute":
                try: control.toggle_mute()
                except Exception: pass
            elif cid == "captions":
                ov["menu"] = "captions"; ov["menu_index"] = 0
            elif cid == "audio":
                ov["menu"] = "audio"; ov["menu_index"] = 0
            elif cid == "bluetooth":
                ov["menu"] = "bluetooth"; ov["bt_index"] = 0
            elif cid == "settings":
                ov["menu"] = "settings"; ov["menu_index"] = 0
            elif cid == "info":
                ov["menu"] = "info"
            self._playback_overlay_show(control, media, state, force=True)
            return None
        return None

        for name in ("show_text", "show_overlay"):
            fn = getattr(control, name, None)
            if callable(fn):
                try:
                    return bool(fn(text, duration_ms))
                except Exception:
                    return False
        return False

    def _create_native_host(self, availability: Any) -> Any:
        kwargs = {
            "env": self._player_env,
            "availability": availability,
            "socket_dir": self._player_socket_dir,
        }
        if self._native_host_factory is not None:
            return self._native_host_factory(**kwargs)
        return MpvHost(**kwargs)

    def _mount_remote_library(self, library: Any) -> Optional[Any]:
        host = str(getattr(getattr(library, "ssh_client", None), "host", "") or "").strip()
        remote_root = str(getattr(library, "remote_root", "") or "").strip() or "/"
        if not host:
            return None
        for mount in self._sshfs_mounts:
            if (
                getattr(mount, "host", "") == host
                and getattr(mount, "remote_root", "") == remote_root
                and getattr(mount, "mounted", False)
            ):
                return mount
        mount = SshfsMount(
            host, remote_root,
            env=self._player_env if self._player_env is not None else os.environ,
        )
        if not mount.mount():
            return None
        self._sshfs_mounts.append(mount)
        return mount

    def _release_remote_mount(self, mount: Any) -> None:
        if mount is None:
            return
        try:
            if mount in self._sshfs_mounts:
                self._sshfs_mounts.remove(mount)
        except Exception:
            pass
        try:
            mount.unmount()
        except Exception:
            pass

    def _release_remote_mounts(self) -> None:
        mounts = list(self._sshfs_mounts)
        self._sshfs_mounts = []
        for mount in mounts:
            try:
                mount.unmount()
            except Exception:
                pass

    def _native_subtitle_cache_path(self, movie: Any, track: Any, ext: str) -> str:
        cache_dir = os.path.join(os.path.expanduser("~"), ".cache", "catflix", "native-subs")
        try:
            os.makedirs(cache_dir, mode=0o700, exist_ok=True)
        except OSError:
            return ""
        safe_movie = "".join(ch for ch in str(getattr(movie, "movie_id", "movie")) if ch.isalnum() or ch in "_.-")[:48]
        safe_track = "".join(ch for ch in str(getattr(track, "id", "sub")) if ch.isalnum() or ch in "_.-")[:32]
        return os.path.join(cache_dir, f"{safe_movie}-{safe_track}{ext}")

    def _prepare_native_subtitle(self, movie: Any, local_path: str) -> Tuple[str, bool]:
        """Prepare the selected subtitle track as a small local file for mpv/VLC."""
        service = self.cinema_service
        try:
            selected = service.subtitle_selection(movie)
            tracks = service.subtitle_tracks(movie)
        except Exception:
            return "", True
        if not tracks or selected == "off":
            return "", True
        try:
            track = service.subtitle_track(movie, selected)
        except Exception:
            track = None
        if track is None:
            return "", True
        if str(getattr(track, "kind", "")) == "synthetic":
            return "", True
        try:
            if str(getattr(track, "kind", "")) == "sidecar":
                library = getattr(service, "library", None)
                if library is None:
                    return "", True
                raw = library.read_subtitle_bytes(movie, str(getattr(track, "path", "") or getattr(movie, "path", "")))
                ext = os.path.splitext(str(getattr(track, "path", "") or ""))[1].lower()
                if ext not in (".srt", ".vtt", ".ass", ".ssa", ".sub"):
                    ext = ".srt"
                dest = self._native_subtitle_cache_path(movie, track, ext)
                if not dest:
                    return "", True
                with open(dest, "wb") as handle:
                    handle.write(raw)
                try:
                    os.chmod(dest, 0o600)
                except OSError:
                    pass
                return dest, False
            if str(getattr(track, "kind", "")) == "embedded":
                index = int(getattr(track, "stream_index", -1) or -1)
                if index < 0:
                    return "", True
                library = getattr(service, "library", None)
                raw = b""
                if str(getattr(movie, "source", "")) == "ssh" and library is not None:
                    raw = library.ssh_client.extract_subtitle(
                        movie.path, index, ffmpeg=getattr(library, "remote_ffmpeg", "ffmpeg"),
                    )
                else:
                    ffmpeg = getattr(library, "ffmpeg", None) if library is not None else None
                    ffmpeg = ffmpeg or shutil.which("ffmpeg") or "ffmpeg"
                    proc = subprocess.run(
                        [
                            str(ffmpeg), "-hide_banner", "-nostdin", "-loglevel", "error",
                            "-i", local_path, "-map", f"0:{index}", "-vn", "-an", "-f", "srt", "pipe:1",
                        ],
                        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                        timeout=30.0,
                    )
                    raw = proc.stdout if proc.returncode == 0 else b""
                if not raw:
                    return "", True
                dest = self._native_subtitle_cache_path(movie, track, ".srt")
                if not dest:
                    return "", True
                with open(dest, "wb") as handle:
                    handle.write(raw)
                try:
                    os.chmod(dest, 0o600)
                except OSError:
                    pass
                return dest, False
        except Exception:
            return "", True
        return "", True

    def _prepare_native_movie_media(
        self,
        movie: Any,
        start_position: float,
        *,
        channel_key: str = "",
        schedule_key: str = "",
        source_label: str = "",
    ) -> Tuple[Optional[PlaybackMedia], str]:
        if movie is None:
            return None, "NO PROGRAM AVAILABLE"
        source = str(getattr(movie, "source", "") or "")
        if source == "synthetic":
            return None, "SYNTHETIC TEST FOOTAGE HAS NO NATIVE FILE - SELECT ASCII VIDEO (EXPERIMENTAL)"
        local_path = ""
        mount: Any = None
        if source == "local":
            try:
                local_path = str(self.cinema_service.materialize_movie(movie) or getattr(movie, "path", "") or "")
            except Exception:
                local_path = ""
            if not local_path:
                return None, "MOVIE FILE NOT FOUND"
        elif source == "ssh":
            library = getattr(self.cinema_service, "library", None)
            if library is not None:
                try:
                    library.validate_remote_path(getattr(movie, "path", ""))
                except Exception:
                    return None, "REMOTE PATH REJECTED"
                mount = self._mount_remote_library(library)
                if mount is not None:
                    try:
                        local_path = mount.local_path(str(getattr(movie, "path", "")))
                    except ValueError:
                        local_path = ""
            if not local_path or not os.path.isfile(local_path):
                # Last resort only: SSHFS was unavailable or the mount failed.
                if mount is not None:
                    self._release_remote_mount(mount)
                try:
                    local_path = str(self.cinema_service.materialize_movie(movie) or "")
                except Exception:
                    local_path = ""
            if not local_path or not os.path.isfile(local_path):
                return None, "MOVIE FILE UNAVAILABLE OVER READ-ONLY SSH"
        else:
            return None, "MOVIE SOURCE NOT PLAYABLE"
        subtitle_file, subtitle_off = self._prepare_native_subtitle(movie, local_path)
        label = source_label or (
            "READ-ONLY R510 STREAM (NO LOCAL COPY)" if source == "ssh" else "AUTHORIZED LOCAL MOVIE"
        )
        media = PlaybackMedia(
            kind="movie",
            title=str(getattr(movie, "title", "Movie") or "Movie"),
            source=local_path,
            browser_source=local_path,
            movie_id=str(getattr(movie, "movie_id", "") or ""),
            start_position=max(0.0, float(start_position or 0.0)),
            duration=float(getattr(movie, "effective_duration", 0.0) or 0.0),
            source_label=label,
            subtitle_file=subtitle_file,
            subtitle_off=subtitle_off,
            channel_key=channel_key,
            schedule_key=schedule_key,
        )
        return media, ""

    def _suspend_native_channel(self, key: str) -> None:
        channel = self._current_channel()
        if channel is not None and str(getattr(channel, "id", "")) == key:
            try:
                channel.suspend()
            except Exception:
                pass

    def _native_digit(self, key: str, digits: Dict[str, Any], control: Any, digit: str) -> Optional[Tuple[str, str]]:
        if len(digit) != 1 or not digit.isdigit():
            return None
        current = digits.get("buffer") or ""
        if len(current) < MAX_CHANNEL_DIGITS:
            current += digit
        digits["buffer"] = current
        digits["deadline"] = time.monotonic() + float(self.channel_entry_timeout)
        resolved = resolve_channel_number(current)
        self._control_show(control, f"CH {current}\n" + (channel_name_for(current) if resolved else "ENTER OK  WAIT..."), 1400)
        return None

    def _native_resolve_digits(self, digits: Dict[str, Any], control: Any, *, force: bool = False) -> Optional[Tuple[str, str]]:
        buffer = digits.get("buffer")
        if not buffer:
            return None
        if not force and time.monotonic() < float(digits.get("deadline") or 0.0):
            return None
        digits["buffer"] = None
        digits["deadline"] = 0.0
        target = resolve_channel_number(buffer)
        if not target:
            self._control_show(control, "CHANNEL UNAVAILABLE", 1500)
            return None
        return ("tune", target)

    def _native_action(
        self,
        action: str,
        control: Any,
        key: str,
        state: Dict[str, Any],
        digits: Dict[str, Any],
    ) -> Optional[Tuple[str, str]]:
        name = str(action or "").strip().lower()
        if not name:
            return None
        if name.startswith("digit_") and name[6:].isdigit():
            return self._native_digit(key, digits, control, name[6:])
        browser = str(getattr(control, "mode", "") or "") == "chromium"
        browser_key = getattr(control, "browser_key", None)
        if browser and callable(browser_key):
            browser_map = {
                "play_pause": "space",
                "rewind": "Left", "left": "Left", "channel_up": "Left", "up": "Left",
                "fast_forward": "Right", "right": "Right", "channel_down": "Right", "down": "Right",
                "volume_up": "Up", "volume_down": "Down",
            }
            if name in browser_map:
                try:
                    ok = bool(browser_key(browser_map[name]))
                except Exception:
                    ok = False
                if not ok and name == "play_pause":
                    self._control_show(control, "USE BROWSER KEYBOARD OR SPOTLIGHT DOUBLE TOP TO RETURN", 1800)
                return None
        if name in ("play_pause",):
            try:
                control.toggle_pause()
                paused = bool(getattr(control, "paused", lambda: False)())
                self._control_show(control, "PAUSED" if paused else "PLAYING", 1400)
            except Exception:
                pass
            return None
        if name == "volume_up":
            try:
                control.adjust_volume(5)
                level = control.volume() if callable(getattr(control, "volume", None)) else ""
                self._control_show(control, f"VOLUME {int(level)}" if level != "" else "VOLUME UP", 1200)
            except Exception:
                pass
            return None
        if name == "volume_down":
            try:
                control.adjust_volume(-5)
                level = control.volume() if callable(getattr(control, "volume", None)) else ""
                self._control_show(control, f"VOLUME {int(level)}" if level != "" else "VOLUME DOWN", 1200)
            except Exception:
                pass
            return None
        if name == "mute":
            try:
                control.toggle_mute()
                muted_now = bool(control.muted()) if callable(getattr(control, "muted", None)) else False
                self._control_show(control, "MUTED" if muted_now else "SOUND ON", 1400)
            except Exception:
                pass
            return None
        if name in ("rewind", "left"):
            try:
                ok = control.seek_relative(-10.0)
                if ok is False:
                    self._control_show(control, "REWIND NOT SUPPORTED ON THIS SOURCE", 1500)
                else:
                    self._control_show(control, "REWIND 10s", 1200)
            except Exception:
                pass
            return None
        if name in ("fast_forward", "right"):
            try:
                ok = control.seek_relative(30.0)
                if ok is False:
                    self._control_show(control, "FAST-FORWARD NOT SUPPORTED ON THIS SOURCE", 1500)
                else:
                    self._control_show(control, "FAST-FORWARD 30s", 1200)
            except Exception:
                pass
            return None
        if name == "subtitles":
            try:
                label = control.cycle_subtitles()
                if label:
                    self._control_show(control, str(label), 1600)
            except Exception:
                pass
            return None
        if name == "start_over":
            state["start_over_request"] = True
            return None
        if name == "go_live":
            state["go_live_request"] = True
            return None
        if name in ("exit", "back", "escape"):
            return ("exit", "")
        if name == "home":
            return ("home", "")
        if name == "guide":
            return ("guide", "")
        if name == "last_channel":
            target = self._previous_channel_key
            if target and target != key and target in TUNABLE_KEYS:
                return ("tune", target)
            self._control_show(control, "NO PREVIOUS CHANNEL", 1500)
            return None
        if name in ("channel_up", "up"):
            target = self._native_step_channel(key, -1)
            return ("tune", target) if target and target != key else None
        if name in ("channel_down", "down"):
            target = self._native_step_channel(key, 1)
            return ("tune", target) if target and target != key else None
        if name == "cast":
            try:
                cast_fn = getattr(control, "start_cast", None)
                if callable(cast_fn):
                    cast_fn()
                    self._control_show(control, "CAST REQUESTED", 1600)
                else:
                    self._control_show(control, "CAST USE PLAY ON FROM MOVIES", 2000)
            except Exception:
                self._control_show(control, "CAST NOT AVAILABLE IN NATIVE PLAYBACK", 2000)
            return None
        if name == "bluetooth":
            try:
                bt_fn = getattr(control, "toggle_bluetooth_audio", None)
                if callable(bt_fn):
                    bt_fn()
                    self._control_show(control, "BLUETOOTH AUDIO", 1600)
                else:
                    self._control_show(control, "BLUETOOTH AUDIO VIA SYSTEM", 2000)
            except Exception:
                self._control_show(control, "BLUETOOTH AUDIO VIA SYSTEM", 2000)
            return None
        return None

    def _native_key(
        self,
        key_code: int,
        control: Any,
        key: str,
        state: Dict[str, Any],
        digits: Dict[str, Any],
    ) -> Optional[Tuple[str, str]]:
        if ord("0") <= key_code <= ord("9"):
            return self._native_digit(key, digits, control, chr(key_code))
        if key_code in BACKSPACE_KEYS:
            buffer = digits.get("buffer") or ""
            digits["buffer"] = buffer[:-1] or None
            return None
        if key_code in ENTER_KEYS or key_code == getattr(curses, "KEY_ENTER", 343):
            if digits.get("buffer"):
                return self._native_resolve_digits(digits, control, force=True)
            return None
        if key_code in (curses.KEY_UP, curses.KEY_PPAGE, ord("k"), ord("K")):
            return self._native_action("channel_up", control, key, state, digits)
        if key_code in (curses.KEY_DOWN, curses.KEY_NPAGE, ord("j"), ord("J")):
            return self._native_action("channel_down", control, key, state, digits)
        if key_code in (curses.KEY_LEFT, ord(","), ord("<")):
            return self._native_action("rewind", control, key, state, digits)
        if key_code in (curses.KEY_RIGHT, ord("."), ord(">")):
            return self._native_action("fast_forward", control, key, state, digits)
        if key_code == ord(" "):
            return self._native_action("play_pause", control, key, state, digits)
        if key_code in (ord("+"), ord("=")):
            return self._native_action("volume_up", control, key, state, digits)
        if key_code in (ord("-"), ord("_")):
            return self._native_action("volume_down", control, key, state, digits)
        if key_code in (ord("m"), ord("M")):
            return self._native_action("mute", control, key, state, digits)
        if key_code in (ord("t"), ord("T")):
            return self._native_action("subtitles", control, key, state, digits)
        if key_code in (ord("r"), ord("R")):
            return self._native_action("start_over", control, key, state, digits)
        if key_code in (ord("v"), ord("V")):
            return self._native_action("go_live", control, key, state, digits)
        if key_code in (ord("l"), ord("L"), ord("z"), ord("Z")):
            return self._native_action("last_channel", control, key, state, digits)
        if key_code in (ord("c"), ord("C")):
            return self._native_action("cast", control, key, state, digits)
        if key_code in (ord("b"), ord("B")):
            return self._native_action("bluetooth", control, key, state, digits)
        if key_code in (ord("g"), ord("G"), getattr(curses, "KEY_F1", -1001), ord("f"), ord("F")):
            return ("guide", "")
        if key_code in (ord("h"), ord("H"), curses.KEY_HOME):
            return ("home", "")
        if key_code in (ord("q"), ord("Q"), 27):
            return ("exit", "")
        return None

    def _native_poll_input(
        self,
        control: Any,
        key: str,
        state: Dict[str, Any],
        digits: Dict[str, Any],
    ) -> Optional[Tuple[str, str]]:
        resolved = self._native_resolve_digits(digits, control, force=False)
        if resolved:
            return resolved
        for _ in range(32):
            try:
                raw = self._read_normalized_input()
            except Exception:
                raw = -1
            if raw in (-1, None):
                break
            if raw == curses.KEY_RESIZE:
                try:
                    self.handle_resize()
                except Exception:
                    pass
                continue
            if self._spotlight_suppresses(raw):
                continue
            action = ""
            if self.remote_manager is not None:
                try:
                    translation = self.remote_manager.translate_key(raw)
                except Exception:
                    translation = None
                if translation is not None:
                    if translation.suppressed:
                        continue
                    if translation.action:
                        action = translation.action
            if action:
                result = self._native_action(action, control, key, state, digits)
            else:
                result = self._native_key(raw, control, key, state, digits)
            if result:
                return result
        spot = self.spotlight
        if spot is not None:
            drainer = getattr(spot, "drain_actions", None)
            if callable(drainer):
                try:
                    actions = list(drainer() or [])
                except Exception:
                    actions = []
                for event in actions:
                    kind = str(getattr(event, "kind", "") or "")
                    mapped = ""
                    if self.remote_manager is not None:
                        try:
                            translation = self.remote_manager.translate_spotlight(kind)
                        except Exception:
                            translation = None
                        if translation is not None:
                            if translation.suppressed:
                                continue
                            if translation.action:
                                mapped = translation.action
                    if mapped:
                        result = self._native_action(mapped, control, key, state, digits)
                    elif kind == "pointer_double":
                        result = ("exit", "")
                    elif kind == "pointer_single":
                        result = self._native_action("play_pause", control, key, state, digits)
                    elif kind == "next":
                        result = self._native_action("channel_down", control, key, state, digits)
                    elif kind == "back":
                        result = self._native_action("channel_up", control, key, state, digits)
                    else:
                        result = None
                    if result:
                        return result
        return None

    def _native_apply_session_requests(self, control: Any, key: str, state: Dict[str, Any]) -> bool:
        """Apply Start Over / Go Live requests for the current channel."""
        if state.pop("start_over_request", False):
            if key in VIRTUAL_ACTIVE_KEYS or key in CINEMA_ACTIVE_KEYS:
                channel = self._current_channel()
                service = getattr(channel, "service", self.cinema_service)
                now = time.time()
                slot = service.slot_at(now, key)
                movie = getattr(slot, "movie", None) if slot is not None and not getattr(slot, "in_intermission", False) else state.get("movie")
                if movie is not None:
                    state["start_over"] = True
                    state["start_over_movie"] = movie
                    state["loaded_id"] = ""
                    try:
                        control.stop_media()
                    except Exception:
                        pass
                    self._control_show(control, "START OVER", 1600)
                    return True
            self._control_show(control, "START OVER UNAVAILABLE", 1600)
        if state.pop("go_live_request", False):
            state["start_over"] = False
            state["start_over_movie"] = None
            state["loaded_id"] = ""
            try:
                control.stop_media()
            except Exception:
                pass
            self._control_show(control, "GO LIVE", 1600)
            return True
        return False

    def _native_wait_until(self, target_ts: float, control: Any, key: str, state: Dict[str, Any], digits: Dict[str, Any]) -> Optional[Tuple[str, str]]:
        while self.running and time.time() < target_ts:
            action = self._native_poll_input(control, key, state, digits)
            if action:
                return action
            if state.pop("start_over_request", False) or state.pop("go_live_request", False):
                state["loaded_id"] = ""
                return None
            time.sleep(0.04)
        return None

    def _native_play_channel(self, host: Any, mode: str, key: str) -> Tuple[str, str]:
        """Run native playback for one channel until the user navigates away."""
        channel = self._current_channel()
        if channel is not None:
            try:
                channel.suspend()
            except Exception:
                pass
        state: Dict[str, Any] = {"loaded_id": "", "start_over": False, "start_over_movie": None, "movie": None}
        digits: Dict[str, Any] = {"buffer": None, "deadline": 0.0}
        live_retries = 0
        cinema_retries = 0
        buffering_shown = False
        last_slot_key = ""
        retry_slot_id = ""
        while self.running:
            now_ts = time.time()
            # Resolve the current program or live source and load it.
            intermission_until = 0.0
            if key in LIVE_KEYS:
                if state["loaded_id"] != key or getattr(host, "media", None) is None:
                    media, err = live_media_for_channel(channel, mode)
                    if media is None:
                        return ("error", err or "NO AUTHORIZED LIVE SOURCE AVAILABLE")
                    if not host.load(media, overlay=self._native_overlay_text(key)):
                        return ("error", str(getattr(host, "error", "") or "PLAYER LOAD FAILED"))
                    state["loaded_id"] = key
                    state["start_over"] = False
                    live_retries = 0
            elif key in CINEMA_ACTIVE_KEYS:
                channel = self._current_channel()
                if channel is not None:
                    try:
                        channel.suspend()
                    except Exception:
                        pass
                service = getattr(channel, "service", self.cinema_service)
                virtual = key in VIRTUAL_ACTIVE_KEYS
                if state.get("start_over") and state.get("start_over_movie") is not None:
                    movie = state["start_over_movie"]
                    wanted = f"{key}:startover:{getattr(movie, 'movie_id', '')}"
                    if state["loaded_id"] != wanted:
                        media, err = self._prepare_native_movie_media(
                            movie, 0.0, channel_key=key, schedule_key=key if virtual else "",
                        )
                        if media is None:
                            self.notify(err or "MOVIE UNAVAILABLE", seconds=3.0)
                            state["start_over"] = False
                            state["start_over_movie"] = None
                            state["loaded_id"] = ""
                        else:
                            overlay = self._native_overlay_text(key, program_title=str(getattr(movie, "title", "")), extra="START OVER")
                            if not host.load(media, overlay=overlay):
                                return ("error", str(getattr(host, "error", "") or "PLAYER LOAD FAILED"))
                            state["loaded_id"] = wanted
                else:
                    slot = service.slot_at(now_ts, key)
                    if slot is None:
                        status = (
                            service.virtual_channel_status(key, now_ts) if virtual
                            else (getattr(service, "status", "") or "NO AUTHORIZED MOVIES IN LIBRARY")
                        )
                        return ("error", status or "NO PROGRAM AVAILABLE")
                    if bool(getattr(slot, "in_intermission", False)):
                        intermission_until = float(getattr(slot, "end_ts", now_ts + 1.0))
                        if host.media is not None:
                            try:
                                host.stop_media()
                            except Exception:
                                pass
                        marker = f"{key}:intermission:{float(getattr(slot, 'end_ts', 0.0)):.2f}"
                        if state["loaded_id"] != marker:
                            state["loaded_id"] = marker
                            upcoming = service.slot_at(intermission_until + 0.5, key)
                            next_title = str(getattr(getattr(upcoming, "movie", None), "title", "UP NEXT"))
                            self._control_show(
                                host,
                                self._native_overlay_text(key, extra=f"UP NEXT: {next_title}"),
                                3000,
                            )
                    else:
                        slot_id = f"{key}:{slot.movie.movie_id}:{float(slot.start_ts):.2f}"
                        last_slot_key = slot_id
                        if state["loaded_id"] != slot_id:
                            media, err = self._prepare_native_movie_media(
                                slot.movie, float(slot.offset),
                                channel_key=key, schedule_key=key if virtual else "",
                            )
                            if media is None:
                                return ("error", err or "MOVIE UNAVAILABLE")
                            overlay = self._native_overlay_text(key, program_title=getattr(slot.movie, "title", ""), slot=slot)
                            if not host.load(media, overlay=overlay):
                                return ("error", str(getattr(host, "error", "") or "PLAYER LOAD FAILED"))
                            state["loaded_id"] = slot_id
                            state["movie"] = slot.movie
                            if slot_id != retry_slot_id:
                                retry_slot_id = slot_id
                                cinema_retries = 0
                            buffering_shown = False

            # Poll player events and playback end/error states.
            try:
                if hasattr(host, "drain_events"):
                    host.drain_events()
            except Exception:
                pass
            end_reason = ""
            try:
                end_fn = getattr(host, "end_reason", None)
                if callable(end_fn):
                    end_reason = str(end_fn() or "")
            except Exception:
                end_reason = ""
            alive_fn = getattr(host, "alive", None)
            alive = bool(alive_fn()) if callable(alive_fn) else True
            if not alive:
                return ("error", "PLAYER STOPPED")
            if key in LIVE_KEYS and end_reason in ("error", "eof"):
                if live_retries < 3:
                    live_retries += 1
                    self._control_show(host, f"RECONNECTING ({live_retries}/3)...", 1800)
                    state["loaded_id"] = ""
                    time.sleep(0.4)
                    continue
                return ("error", "LIVE STREAM FAILED AFTER RECONNECT ATTEMPTS")
            if key in CINEMA_ACTIVE_KEYS and intermission_until <= 0.0 and end_reason in ("eof", "error"):
                if end_reason == "error":
                    if cinema_retries >= 3:
                        return ("error", "VIDEO PLAYBACK FAILED AFTER RECONNECT ATTEMPTS")
                    cinema_retries += 1
                    self._control_show(host, f"PLAYBACK ERROR - RECONNECTING ({cinema_retries}/3)", 1800)
                    state["loaded_id"] = ""
                    time.sleep(0.35)
                    continue
                if state.get("start_over"):
                    self._control_show(host, "START OVER COMPLETE - RETURNING TO LIVE", 2200)
                    state["start_over"] = False
                    state["start_over_movie"] = None
                    state["loaded_id"] = ""
                    try:
                        host.stop_media()
                    except Exception:
                        pass
                    continue
                try:
                    host.stop_media()
                except Exception:
                    pass
                state["loaded_id"] = ""
                continue
            # Show buffering/loading overlay once when the player reports it.
            buffering = False
            try:
                buf_fn = getattr(host, "buffering", None)
                buffering = bool(buf_fn()) if callable(buf_fn) else False
            except Exception:
                buffering = False
            if buffering and not buffering_shown:
                buffering_shown = True
                self._control_show(host, "BUFFERING...", 1600)
            elif not buffering:
                buffering_shown = False

            # Handle intermission (no decoder running) while keeping remote input alive.
            if intermission_until > 0.0 and time.time() < intermission_until:
                action = self._native_wait_until(intermission_until, host, key, state, digits)
                if action:
                    return self._dispatch_native_result(action, host, key, state, digits)
                continue
            if intermission_until > 0.0 and time.time() >= intermission_until:
                state["loaded_id"] = ""

            action = self._native_poll_input(host, key, state, digits)
            if action:
                return self._dispatch_native_result(action, host, key, state, digits)
            if self._native_apply_session_requests(host, key, state):
                continue
            time.sleep(0.04)
        return ("exit", "")

    def _dispatch_native_result(
        self,
        action: Tuple[str, str],
        control: Any,
        key: str,
        state: Dict[str, Any],
        digits: Dict[str, Any],
    ) -> Optional[Tuple[str, str]]:
        name, value = action
        if name == "tune":
            return action
        return action

    def _run_native_tv(self, mode: str, initial_key: str, *, availability: Any = None) -> None:
        mode = normalize_playback_mode(mode)
        if self._native_active or self.cat_mode:
            return
        if not is_native_mode(mode):
            return
        availability = availability or detect_player(mode, env=self._player_env, socket_dir=self._player_socket_dir)
        if not availability.available:
            self._suspend_native_channel(initial_key)
            self.notify((availability.reason or "NATIVE PLAYER UNAVAILABLE") + " - NATIVE PLAYBACK NOT STARTED", seconds=3.0)
            return
        self._native_active = True
        host: Any = None
        terminal_suspended = False
        key = initial_key
        final_action = ("exit", "")
        try:
            if mode == "mpv":
                self.controller.suspend()
                suspender = getattr(self.renderer, "suspend_terminal", None)
                if callable(suspender):
                    suspender()
                    terminal_suspended = True
                host = self._create_native_host(availability)
                if host is None or not host.start():
                    error = str(getattr(host, "error", "") or "MPV START FAILED")
                    final_action = ("error", error)
                    return
                while self.running:
                    action = self._native_play_channel(host, mode, key)
                    name, value = action
                    if name == "error":
                        final_action = action
                        break
                    if name == "tune":
                        target = value
                        if not self._tune_in_native(target):
                            final_action = ("exit", "")
                            break
                        key = target
                        if not self._native_video_key(key):
                            final_action = ("terminal", "")
                            break
                        continue
                    final_action = action
                    break
            else:
                # VLC/Chromium fallback: one owned session per media item.
                while self.running:
                    media, err, meta = self._native_media_for_key(mode, key)
                    if meta and meta.get("intermission"):
                        until = float(meta.get("until") or 0.0)
                        self._suspend_native_channel(key)
                        while self.running and time.time() < until:
                            time.sleep(0.1)
                        if not self.running:
                            break
                        continue
                    if media is None:
                        self.notify(err or "NO NATIVE MEDIA AVAILABLE", seconds=3.0)
                        self._suspend_native_channel(key)
                        break
                    state: Dict[str, Any] = {"loaded_id": ""}
                    digits: Dict[str, Any] = {"buffer": None, "deadline": 0.0}
                    result = self._run_graphical_playback(media, mode)
                    if result.status in ("failed", "fallback"):
                        final_action = ("error", result.error or "FULLSCREEN PLAYER FAILED")
                        break
                    action = result.action
                    if action == "tune" and result.target:
                        target = result.target
                        if not self._tune_in_native(target):
                            break
                        key = target
                        if not self._native_video_key(key):
                            break
                        continue
                    if action == "last_channel" and self._previous_channel_key:
                        target = self._previous_channel_key
                        if target != key and self._tune_in_native(target):
                            key = target
                            if not self._native_video_key(key):
                                break
                            continue
                    if action == "start_over":
                        channel = self._current_channel()
                        try:
                            if callable(getattr(channel, "start_over", None)):
                                channel.start_over()
                        except Exception:
                            pass
                        continue
                    if action == "go_live":
                        channel = self._current_channel()
                        try:
                            if callable(getattr(channel, "go_live", None)):
                                channel.go_live()
                        except Exception:
                            pass
                        continue
                    final_action = (action or "exit", result.target)
                    break
        finally:
            if host is not None:
                try:
                    host.close()
                except Exception:
                    pass
            self._release_remote_mounts()
            if terminal_suspended:
                restorer = getattr(self.renderer, "restore_terminal", None)
                if callable(restorer):
                    try:
                        restorer()
                    except Exception:
                        pass
            self._native_active = False
            self.last_native_action = final_action
            name, _value = final_action
            if name == "home":
                self.open_home()
            elif name == "guide":
                self.open_guide()
            elif name == "terminal":
                self.controller.resume()
            elif name == "tune" and _value:
                self._tune(_value)
            elif name == "error":
                if self._native_video_key(key) and is_native_mode(self.playback_mode):
                    self.controller.suspend()
                self.notify((_value or "NATIVE PLAYBACK ERROR") + " - NATIVE PLAYBACK STOPPED", seconds=3.4)
            else:
                # Exiting native playback back to MattFlix: keep video-backed
                # terminal conversion disabled in native mode.
                if self._native_video_key(key) and is_native_mode(self.playback_mode):
                    self.controller.suspend()
                else:
                    self.controller.resume()
                if self.controller.channel_key:
                    try:
                        self.notify("RETURNED TO MATTFLIX", seconds=2.2)
                    except Exception:
                        pass

    def _native_media_for_key(self, mode: str, key: str) -> Tuple[Optional[PlaybackMedia], str, Optional[Dict[str, Any]]]:
        channel = self._current_channel()
        if key in LIVE_KEYS:
            media, err = live_media_for_channel(channel, mode)
            return media, err, None
        if key not in CINEMA_ACTIVE_KEYS:
            return None, "CHANNEL IS NOT VIDEO-BACKED", None
        service = getattr(channel, "service", self.cinema_service)
        now = time.time()
        slot = service.slot_at(now, key)
        if slot is None:
            status = (
                service.virtual_channel_status(key, now) if key in VIRTUAL_ACTIVE_KEYS
                else (getattr(service, "status", "") or "NO AUTHORIZED MOVIES IN LIBRARY")
            )
            return None, status or "NO PROGRAM AVAILABLE", None
        if bool(getattr(slot, "in_intermission", False)):
            return None, "", {"intermission": True, "until": float(getattr(slot, "end_ts", 0.0))}
        media, err = self._prepare_native_movie_media(
            slot.movie, float(slot.offset), channel_key=key,
            schedule_key=key if key in VIRTUAL_ACTIVE_KEYS else "",
        )
        return media, err, None

    def _auto_native_on_startup(self) -> bool:
        if self.cat_mode or self._native_active:
            return False
        if not is_native_mode(self.playback_mode):
            return False
        if self.home_open or self.guide_open or self.playback_chooser_open:
            return False
        key = self.controller.channel_key
        if not self._native_video_key(key):
            return False
        availability = detect_player(self.playback_mode, env=self._player_env, socket_dir=self._player_socket_dir)
        if not availability.available:
            self._suspend_native_channel(key)
            self.notify(
                (availability.reason or "NATIVE PLAYER UNAVAILABLE")
                + " - PRESS P TO CHOOSE ASCII VIDEO (EXPERIMENTAL) FOR TESTING",
                seconds=3.6,
            )
            return False
        self._run_native_tv(self.playback_mode, key, availability=availability)
        return True

    def toggle_ambient_mode(self, enabled: Optional[bool] = None) -> bool:
        """Toggle Ambient Mode; return the new state."""
        target = (not self.ambient_mode) if enabled is None else bool(enabled)
        self.ambient_mode = target
        self.ambient_elapsed = 0.0
        if target:
            if self.controller.channel_key not in ALL_AMBIENT_KEYS:
                keys = ambient_channel_keys() or ["fireplace247"]
                self._tune(keys[0])
            self.ambient_brand_timer = 4.0
            self.notify("Ambient Mode ON")
        else:
            self.ambient_brand_timer = 0.0
            self.notify("Ambient Mode OFF")
        return self.ambient_mode

    def cycle_ambient_rotation(self) -> int:
        """Cycle Ambient Mode rotation interval: 15, 30, 60 minutes, never (0)."""
        order = (15, 30, 60, 0)
        try:
            idx = order.index(self.ambient_rotate_minutes)
        except ValueError:
            idx = 1
        self.ambient_rotate_minutes = order[(idx + 1) % len(order)]
        self.ambient_elapsed = 0.0
        self.notify("Ambient rotation: " + ("Never" if self.ambient_rotate_minutes == 0 else f"{self.ambient_rotate_minutes} minutes"))
        return self.ambient_rotate_minutes

    def _rotate_ambient_if_due(self, dt: float) -> None:
        if not self.ambient_mode or self.guide_open or self.paused:
            return
        if self.ambient_rotate_minutes <= 0:
            self.ambient_elapsed = 0.0
            return
        self.ambient_elapsed += max(0.0, float(dt))
        if self.ambient_elapsed < self.ambient_rotate_minutes * 60.0:
            return
        keys = ambient_channel_keys()
        if not keys:
            self.ambient_elapsed = 0.0
            return
        current = self.controller.channel_key
        if current in keys:
            target = keys[(keys.index(current) + 1) % len(keys)]
        else:
            target = keys[0]
        self.ambient_elapsed = 0.0
        if target != current:
            self._tune(target)
        else:
            self.ambient_brand_timer = 4.0

    def _toggle_shuffle(self) -> None:
        if self.controller.in_shuffle:
            self.controller.disable_shuffle()
            self.notify("Shuffle mode OFF")
        else:
            self.controller.enable_shuffle()
            self.notify("Shuffle mode ON")

    def _manual_navigation_items(self) -> List[Dict[str, str]]:
        """Actual enabled registered channels for previous/next navigation."""
        disabled = disabled_channel_keys()
        return [
            item
            for item in guide_items(False)
            if is_channel_registered(item) and is_channel_enabled(item, disabled)
        ]

    def _guide_navigation_indices(self, items: List[Dict[str, str]]) -> List[int]:
        """Indices of guide rows that are actually registered and enabled."""
        disabled = disabled_channel_keys()
        return [
            i
            for i, item in enumerate(items)
            if is_channel_registered(item) and is_channel_enabled(item, disabled)
        ]

    def _step_channel(self, step: int) -> None:
        items = self._manual_navigation_items()
        keys = [item["key"] for item in items]
        if not keys:
            return
        current = self.controller.channel_key
        if current in keys:
            idx = (keys.index(current) + step) % len(keys)
        else:
            idx = 0 if step > 0 else len(keys) - 1
        target = keys[idx]
        if target == current and not self.controller.in_shuffle:
            return
        self._tune(target)

    def _set_guide_category(self, category: Optional[str]) -> None:
        if category not in GUIDE_CATEGORY_ORDER:
            category = None
        self.guide_category = category
        items = self.guide_items()
        current = self.controller.channel_key
        idx = next((i for i, item in enumerate(items) if item["key"] == current), 0) if items else 0
        self.guide_selected = max(0, min(len(items) - 1, idx)) if items else 0
        self._guide_scroll = float(guide_scroll_target(self.renderer.w, self.renderer.h, len(items), self.guide_selected))

    def _cycle_guide_category(self, step: int = 1) -> None:
        try:
            idx = GUIDE_CATEGORY_ORDER.index(self.guide_category)
        except ValueError:
            idx = 0
        category = GUIDE_CATEGORY_ORDER[(idx + step) % len(GUIDE_CATEGORY_ORDER)]
        self._set_guide_category(category)
        label = GUIDE_CATEGORY_LABELS.get(category or "", "All channels")
        self.notify(f"Guide category: {label}")

    def _step_guide_selection(self, step: int) -> None:
        """Wrap the guide selection across enabled registered channels."""
        items = self.guide_items()
        valid = self._guide_navigation_indices(items)
        if not valid:
            return
        if self.guide_selected in valid:
            pos = (valid.index(self.guide_selected) + step) % len(valid)
        else:
            after = [i for i in valid if i > self.guide_selected]
            if after:
                pos = valid.index(after[0]) if step > 0 else (valid.index(after[-1]) + step) % len(valid)
            else:
                pos = 0 if step > 0 else len(valid) - 1
        self.guide_selected = valid[pos]
        self._remember_guide()

    def _resolve_number(self, number: str) -> None:
        """Confirm channel digits; invalid entries stay on the current channel."""
        key = resolve_channel_number(number)
        if key is None:
            self.notify("Channel unavailable", seconds=2.5)
            return
        if self.guide_open:
            items = self.guide_items()
            idx = next((i for i, item in enumerate(items) if item["key"] == key), None)
            if idx is None and self.guide_category is not None:
                self.guide_category = None
                items = self.guide_items()
                idx = next((i for i, item in enumerate(items) if item["key"] == key), None)
            if idx is not None:
                self.guide_selected = idx
                self._remember_guide()
            return
        self._tune(key)

    def _digit_press(self, digit: str) -> None:
        if len(digit) != 1 or not digit.isdigit():
            return
        if self._digit_buffer is None:
            self._digit_buffer = digit
        elif len(self._digit_buffer) < MAX_CHANNEL_DIGITS:
            self._digit_buffer += digit
        else:
            return
        self._digit_deadline = time.monotonic() + float(self.channel_entry_timeout)

    def _backspace_channel_entry(self) -> bool:
        if self._digit_buffer is None:
            return False
        self._digit_buffer = self._digit_buffer[:-1]
        if not self._digit_buffer:
            self._digit_buffer = None
            self._digit_deadline = 0.0
        else:
            self._digit_deadline = time.monotonic() + float(self.channel_entry_timeout)
        return True

    def _confirm_channel_entry(self) -> bool:
        if self._digit_buffer is None:
            return False
        number = self._digit_buffer
        self._digit_buffer = None
        self._digit_deadline = 0.0
        self._resolve_number(number)
        return True

    def _cancel_channel_entry(self) -> bool:
        if self._digit_buffer is None:
            return False
        self._digit_buffer = None
        self._digit_deadline = 0.0
        return True

    def resolve_pending_digit(self, force: bool = False) -> Optional[str]:
        """Resolve the collected channel digits after timeout or on demand."""
        if self._digit_buffer is None:
            return None
        if not force and time.monotonic() < self._digit_deadline:
            return None
        number = self._digit_buffer
        self._digit_buffer = None
        self._digit_deadline = 0.0
        self._resolve_number(number)
        return number

    def toggle_last_channel(self) -> bool:
        """Toggle between the two most recently watched tunable channels."""
        current = self.controller.channel_key
        target = self._previous_channel_key
        if not target or target == current or target not in TUNABLE_KEYS:
            self.notify("NO PREVIOUS CHANNEL", seconds=2.0)
            return False
        try:
            info = channel_info(target)
        except KeyError:
            return False
        if not is_channel_enabled(info):
            self.notify("Channel unavailable", seconds=2.0)
            return False
        if self.guide_open:
            self.guide_open = False
            self.guide_from_startup = False
            self.guide_category = None
        self._cancel_channel_entry()
        self._tune(target)
        return True

    def _draw_channel_entry(self, frame: Frame) -> None:
        if self._digit_buffer is None or self.cat_mode or not self.ui_visible:
            return
        key = resolve_channel_number(self._digit_buffer)
        draw_channel_entry_overlay(
            frame,
            self._digit_buffer,
            key=key,
            channel_name=channel_name_for(self._digit_buffer) if key else "",
            t=time.monotonic(),
        )

    def _return_to_vulnwatch(self) -> None:
        self.return_to_vulnwatch = True
        self.guide_open = False
        self.guide_from_startup = False
        if self.state_path is not None:
            self._persist_state()
        self.running = False

    def _handle_virtual_channel_feedback(self, channel: Any) -> None:
        """Show a virtual channel notice and open the verified cast chooser."""
        notice_fn = getattr(channel, "consume_notice", None)
        if callable(notice_fn):
            try:
                text = str(notice_fn() or "")
            except Exception:
                text = ""
            if text:
                self.notify(text, seconds=2.6)
        action_fn = getattr(channel, "consume_action", None)
        if callable(action_fn):
            try:
                action = action_fn()
            except Exception:
                action = None
            if isinstance(action, dict) and action.get("action") == "cast":
                if self.open_cast_screen(
                    str(action.get("movie_id") or ""), str(action.get("title") or "Program"),
                ):
                    self.notify("CHOOSE A VERIFIED CAST DESTINATION", seconds=2.6)

    def _handle_live_key(self, key: int) -> None:
        active_overlay = self.controller.pending or self.controller.current
        if active_overlay is not None and getattr(active_overlay, "overlay_open", False):
            if active_overlay.handle_key(key):
                self._handle_virtual_channel_feedback(active_overlay)
                return
        if ord("0") <= key <= ord("9"):
            self._digit_press(chr(key))
            return
        if key in BACKSPACE_KEYS:
            self._backspace_channel_entry()
            return
        if key in (ord("z"), ord("Z")):
            self.toggle_last_channel()
            return
        # CH 98 uses arrows/Enter/Space/R for its task list; other channels
        # decline and fall through to the global bindings below.
        if key in (ord("o"), ord("O")) and self.controller.channel_key in CINEMA_ACTIVE_KEYS:
            if self.controller.channel_key in VIRTUAL_ACTIVE_KEYS:
                channel = self.controller.pending or self.controller.current
                if channel is not None and channel.handle_key(key):
                    self._handle_virtual_channel_feedback(channel)
                    return
            self.open_cinema_browser()
            return
        if key in (curses.KEY_HOME, ord("g"), ord("G")):
            self.open_home()
            return
        if key in (ord("p"), ord("P")):
            self.open_playback_chooser("live")
            return
        if key in (ord("y"), ord("Y")) and not self.cat_mode:
            if self.controller.channel_key == "aviation_live":
                self._open_official_youtube_url(
                    AVIATION_YOUTUBE_STREAMS_URL, "Aviation YouTube Streams", context="aviation",
                )
                return
            if self.controller.channel_key == "news":
                snapshot = self.news.snapshot()
                targets = news_youtube_links(snapshot)
                if targets:
                    self._open_youtube_target(targets[0], "News Video", context="news")
                    return
                items = snapshot.get("items") or []
                title = sanitize_text(items[0].get("title", ""), 100) if items else "news live"
                self._open_official_youtube_url(
                    youtube_search_url(title or "news live"), "News YouTube Search", context="news",
                )
                return
        channel = self.controller.pending or self.controller.current
        if channel is not None and channel.handle_key(key):
            self._handle_virtual_channel_feedback(channel)
            return
        if key in (curses.KEY_UP, ord("k"), ord("K")):
            self._step_channel(-1)
            return
        if key in (curses.KEY_DOWN, ord("j"), ord("J")):
            self._step_channel(1)
            return
        if key in (curses.KEY_LEFT, curses.KEY_RIGHT):
            self.open_guide()
            return
        if key == ord(" "):
            self.paused = not self.paused
            self.notify("Paused" if self.paused else "Resumed")
            return
        if key in (ord("+"), ord("=")):
            self.speed = min(SPEED_MAX, round(self.speed + SPEED_STEP, 2))
            self.notify("Speed " + _format_speed(self.speed))
            return
        if key in (ord("-"), ord("_")):
            self.speed = max(SPEED_MIN, round(self.speed - SPEED_STEP, 2))
            self.notify("Speed " + _format_speed(self.speed))
            return
        if key in (ord("b"), ord("B")):
            count = self.controller.add_bugs(4)
            self.notify(f"+{count} bugs!")
            return
        if key in (ord("a"), ord("A")):
            self.toggle_ambient_mode()
            return
        if key in (ord("i"), ord("I")):
            self.cycle_ambient_rotation()
            return
        if key in (ord("m"), ord("M")):
            count = self.controller.add_mice(5)
            self.notify(f"+{count} mice!")
            return
        if key in (ord("f"), ord("F")):
            count = self.controller.add_fish(4)
            self.notify(f"+{count} fish!")
            return
        if key in (ord("l"), ord("L")):
            active = self.controller.toggle_laser()
            self.notify("Laser ON" if active else "Laser OFF")
            return
        if key in (ord("c"), ord("C")):
            color = self.controller.cycle_laser_color()
            self.notify("Laser colour: " + color.upper())
            return
        if key in (ord("h"), ord("H")):
            if self.cat_mode:
                return
            self.ui_visible = not self.ui_visible
            self.controller.set_ui_visible(self.ui_visible)
            if self.ui_visible:
                self.notify("Interface shown")
            return
        if key in (ord("s"), ord("S")):
            self._toggle_shuffle()
            return
        if key == ord("E"):
            # Uppercase E cycles performance; lowercase e keeps the Easter egg.
            self.cycle_performance()
            return
        if key == ord("e"):
            kind = self.controller.trigger_easter_egg()
            if kind is None:
                self.notify("Easter eggs are not available on this channel", seconds=2.2)
                return
            label = {"nyan": "Nyan Cat", "ufo": "UFO abduction", "duck": "Rubber duck"}.get(kind, kind)
            self.notify("Easter egg: " + label + "!", seconds=2.2)
            return

    def _handle_guide_key(self, key: int) -> None:
        items = self.guide_items()
        if key in (ord("o"), ord("O")):
            selected_key = ""
            if items and 0 <= self.guide_selected < len(items):
                selected_key = items[self.guide_selected]["key"]
            if selected_key == "cinema":
                self.open_cinema_browser()
            elif selected_key in VIRTUAL_ACTIVE_KEYS:
                self.notify("TUNE THIS VIRTUAL CHANNEL THEN PRESS O FOR PROGRAM OPTIONS")
            else:
                self.notify("SELECT CH 38 MATTFLIX CINEMA TO BROWSE MOVIES")
            return
        if key == curses.KEY_LEFT:
            if self.guide_program_col > 0:
                self.guide_program_col -= 1
            else:
                self.guide_time_offset_slots = max(-7 * 48, self.guide_time_offset_slots - 1)
            return
        if key == curses.KEY_RIGHT:
            slots = max(1, int(_guide_grid_layout(self.renderer.w)["slot_count"]))
            if self.guide_program_col < slots - 1:
                self.guide_program_col += 1
            else:
                self.guide_time_offset_slots = min(7 * 48, self.guide_time_offset_slots + 1)
            return
        if key in (ord("p"), ord("P")):
            cycle_setting(self.app_settings, "guide_preview_mode")
            self._save_app_settings()
            self._stop_guide_preview()
            self.guide_preview_identity = None
            self.notify("GUIDE PREVIEW: " + format_setting(self.app_settings, "guide_preview_mode"), seconds=2.0)
            return
        if ord("0") <= key <= ord("9"):
            self._digit_press(chr(key))
            return
        if key in BACKSPACE_KEYS:
            self._backspace_channel_entry()
            return
        if key in (ord("z"), ord("Z")):
            self.toggle_last_channel()
            return
        if key in (ord("a"), ord("A")):
            self._set_guide_category(None if self.guide_category == "ambient" else "ambient")
            self.notify("Ambient guide" if self.guide_category == "ambient" else "All channels")
            return
        if key in (ord("c"), ord("C")):
            self._cycle_guide_category(1)
            return
        if key in (ord("g"), ord("G")):
            self.open_home()
            return
        if key in (ord("m"), ord("M")):
            selected_key = ""
            if items and 0 <= self.guide_selected < len(items):
                selected_key = items[self.guide_selected]["key"]
            target = selected_key if selected_key in ALL_AMBIENT_KEYS else ""
            current = self.controller.channel_key
            if not target:
                target = current if current in ALL_AMBIENT_KEYS else (ambient_channel_keys() or ["fireplace247"])[0]
            self.guide_open = False
            self.guide_from_startup = False
            self.guide_category = None
            self.ambient_mode = True
            self.ambient_elapsed = 0.0
            self.ambient_brand_timer = 4.0
            self.last_guide_key = target
            self._persist_state()
            self._tune(target)
            return
        if key in (curses.KEY_UP, ord("k"), ord("K")):
            self._step_guide_selection(-1)
            return
        if key in (curses.KEY_DOWN, ord("j"), ord("J")):
            self._step_guide_selection(1)
            return
        if key == curses.KEY_PPAGE:
            self._step_guide_selection(-8)
            return
        if key == curses.KEY_NPAGE:
            self._step_guide_selection(8)
            return
        if key == curses.KEY_HOME:
            if items:
                self.guide_selected = 0
                self._remember_guide()
            return
        if key == curses.KEY_END:
            if items:
                self.guide_selected = len(items) - 1
                self._remember_guide()
            return
        if key in (10, 13, curses.KEY_ENTER):
            if not items or not (0 <= self.guide_selected < len(items)):
                return
            item = items[self.guide_selected]
            self.last_guide_key = item["key"]
            if item["key"] == "vulnwatch":
                self._return_to_vulnwatch()
                return
            self.guide_open = False
            self.guide_from_startup = False
            self._persist_state()
            self._tune(item["key"])
            return
        if key == ord("E"):
            self.cycle_performance()
            return
        if key == ord(" "):
            self.paused = not self.paused
            self.notify("Paused" if self.paused else "Resumed")
            return
        if key in (ord("s"), ord("S")):
            self.guide_open = False
            self._toggle_shuffle()
            return
        if key in (ord("h"), ord("H")):
            if self.cat_mode:
                return
            self.ui_visible = not self.ui_visible
            self.controller.set_ui_visible(self.ui_visible)
            if self.ui_visible:
                self.notify("Interface shown")
            return

    def _spotlight_suppresses(self, key: int) -> bool:
        """Suppress a terminal arrow generated at the same time by Spotlight."""
        spot = self.spotlight
        if spot is None:
            return False
        if key == curses.KEY_RIGHT:
            direction = "right"
        elif key == curses.KEY_LEFT:
            direction = "left"
        else:
            return False
        checker = getattr(spot, "suppress_terminal_arrow", None)
        if not callable(checker):
            return False
        try:
            return bool(checker(direction))
        except Exception:
            return False

    def _handle_spotlight_action(self, action: Any) -> None:
        """Apply a verified Spotlight button action in the current context."""
        self._digit_buffer = None
        kind = getattr(action, "kind", "")
        if self.remote_wizard is not None:
            result = self.remote_wizard.handle_spotlight(str(kind or ""))
            if isinstance(result, dict) and result.get("action") == "close":
                self.close_remote_wizard()
            return
        if self.metadata_review_screen is not None:
            result = self.metadata_review_screen.handle_spotlight(str(kind or ""))
            if isinstance(result, dict) and result.get("action") == "close":
                self.close_metadata_review()
            return
        if self.remote_manager is not None:
            translation = self.remote_manager.translate_spotlight(str(kind or ""))
            if translation.suppressed:
                return
            if translation.action:
                self._handle_remote_action(translation.action)
                return
        if self.up_next.visible:
            self._handle_up_next_action(self.up_next.handle_spotlight(str(kind or "")))
            return
        if self.play_on_screen is not None:
            self._handle_cast_action(self.play_on_screen.handle_spotlight(str(kind or "")))
            return
        if self.discover_screen is not None:
            self._handle_discover_action(self.discover_screen.handle_spotlight(str(kind or "")))
            return
        if self.playback_chooser_open:
            total = len(PLAYBACK_MODES)
            if kind == "next":
                self.playback_chooser_selected = (self.playback_chooser_selected + 1) % total
            elif kind == "back":
                self.playback_chooser_selected = (self.playback_chooser_selected - 1) % total
            elif kind in ("pointer_single", "pointer_double"):
                self._apply_playback_chooser()
            return
        if self.youtube_app is not None:
            result = self.youtube_app.handle_spotlight(str(kind or ""))
            self._handle_youtube_action(result)
            return
        if self.media_detail is not None:
            result = self.media_detail.handle_spotlight(str(kind or ""))
            self._handle_media_detail_action(result)
            return
        if self.cinema_browser is not None:
            result = self.cinema_browser.handle_spotlight(str(kind or ""))
            self._handle_cinema_browser_action(result)
            return
        if self.home_settings_open:
            total = self._home_settings_total()
            if kind in ("next",):
                self.home_settings_selected = (self.home_settings_selected + 1) % total
            elif kind in ("back",):
                self.home_settings_selected = (self.home_settings_selected - 1) % total
            elif kind in ("pointer_single", "pointer_double"):
                self._apply_home_setting(self.home_settings_selected)
            return
        if self.home_open:
            if kind == "next":
                self.home_selected = (self.home_selected + 1) % len(HOME_APPS)
            elif kind == "back":
                self.home_selected = (self.home_selected - 1) % len(HOME_APPS)
            elif kind in ("pointer_single", "pointer_double"):
                self._activate_home_item()
            return
        if self.guide_open:
            if kind == "next":
                self._step_guide_selection(1)
            elif kind == "back":
                self._step_guide_selection(-1)
            elif kind in ("pointer_single", "pointer_double"):
                self._handle_guide_key(10)
            return
        channel = self.controller.pending or self.controller.current
        if channel is not None and hasattr(channel, "handle_up_next_spotlight"):
            try:
                if channel.handle_up_next_spotlight(kind):
                    return
            except Exception:
                pass
        if kind in ("next", "back"):
            # Interactive dashboards (for example CH 98 tasks) receive the
            # matching up/down key before channel navigation.  Other channels
            # decline and fall through to channel stepping.
            if channel is not None:
                nav_key = curses.KEY_DOWN if kind == "next" else curses.KEY_UP
                if channel.handle_key(nav_key):
                    return
        if kind == "next":
            self._step_channel(1)
        elif kind == "back":
            self._step_channel(-1)
        elif kind == "pointer_single":
            self.open_guide()
        elif kind == "pointer_double":
            self.paused = not self.paused
            self.notify("Paused" if self.paused else "Resumed")

    def _read_normalized_input(self) -> int:
        """Read a key, translating raw keypad escape sequences from console/SSH."""
        try:
            key = self.stdscr.getch()
        except curses.error:
            return -1
        if key != 27:
            return normalize_key_event(key)
        extras: list[int] = []
        for _ in range(2):
            try:
                nxt = self.stdscr.getch()
            except curses.error:
                nxt = -1
            if nxt == -1:
                break
            extras.append(nxt)
        if len(extras) == 2:
            decoded = decode_keypad_sequence(bytes([27] + extras))
            if decoded is not None:
                return decoded
        unget = getattr(self.stdscr, "ungetch", None)
        if extras and callable(unget):
            for extra in reversed(extras):
                try:
                    unget(extra)
                except Exception:
                    break
        return 27

    def handle_key(self, key: Any, *, _from_remote: bool = False) -> None:
        key = normalize_key_event(key)
        if not isinstance(key, int):
            return
        if self.remote_wizard is not None:
            result = self.remote_wizard.handle_key(key)
            if isinstance(result, dict) and result.get("action") == "close":
                self.close_remote_wizard()
            return
        if self.metadata_review_screen is not None:
            result = self.metadata_review_screen.handle_key(key)
            if isinstance(result, dict) and result.get("action") == "close":
                self.close_metadata_review()
            return
        if self._youtube_config_input is not None:
            self._handle_youtube_config_input_key(key)
            return
        if self.youtube_app is not None:
            # Context-aware YouTube input: digits 1-7 select tabs, never global
            # channel tuning.  Only Ctrl-C exits the whole MattFlix process.
            if key == 3:
                self.running = False
                return
            result = self.youtube_app.handle_key(key)
            self._handle_youtube_action(result)
            return
        if not _from_remote and self.remote_manager is not None:
            translation = self.remote_manager.translate_key(key)
            if translation.suppressed:
                return
            if translation.action:
                self._handle_remote_action(translation.action)
                return
        if self.up_next.visible:
            action = self.up_next.handle_key(key)
            self._handle_up_next_action(action)
            return
        if self.play_on_screen is not None:
            self._handle_cast_action(self.play_on_screen.handle_key(key))
            return
        if self.discover_screen is not None:
            self._handle_discover_action(self.discover_screen.handle_key(key))
            return
        if key == 3:
            self.running = False
            return
        if key in (-1, curses.KEY_RESIZE):
            return
        if self.playback_chooser_open:
            self._handle_playback_chooser_key(key)
            return
        if self.media_detail is not None:
            result = self.media_detail.handle_key(key)
            self._handle_media_detail_action(result)
            return
        if self.cinema_browser is not None:
            result = self.cinema_browser.handle_key(key)
            self._handle_cinema_browser_action(result)
            return
        if key in (ord("q"), ord("Q")):
            self.running = False
            return
        if self._spotlight_suppresses(key):
            return
        if self.home_settings_open:
            self._handle_home_settings_key(key)
            return
        if self.home_open:
            self._handle_home_key(key)
            return
        if self._digit_buffer is not None:
            if key == 27:
                self._cancel_channel_entry()
                return
            if key in ENTER_KEYS or key == curses.KEY_ENTER:
                self._confirm_channel_entry()
                return
            if key in BACKSPACE_KEYS:
                self._backspace_channel_entry()
                return
            if not (ord("0") <= key <= ord("9")):
                self._cancel_channel_entry()
        if key == 27:
            active_channel = self.controller.pending or self.controller.current
            close_overlay = getattr(active_channel, "close_overlay", None)
            if callable(close_overlay):
                try:
                    if close_overlay():
                        return
                except Exception:
                    pass
            if self.guide_open:
                if self.guide_from_startup:
                    self.guide_open = False
                    self.guide_from_startup = False
                    self._digit_buffer = None
                    self.running = False
                else:
                    self.close_guide()
            else:
                self.running = False
            return
        if self.guide_open:
            self._handle_guide_key(key)
            return
        self._handle_live_key(key)

    def handle_resize(self) -> bool:
        changed = False
        sync = getattr(self.renderer, "sync_size", None)
        if callable(sync):
            try:
                changed = bool(sync(self.stdscr))
            except curses.error:
                changed = False
        else:
            try:
                h, w = self.stdscr.getmaxyx()
            except curses.error:
                w, h = 0, 0
            if w and h:
                w, h = max(1, int(w)), max(1, int(h))
                if (w, h) != (self.renderer.w, self.renderer.h):
                    self.renderer.resize(w, h)
                    changed = True
        if (self.controller.w, self.controller.h) != (self.renderer.w, self.renderer.h):
            self.controller.resize(self.renderer.w, self.renderer.h)
            changed = True
        if self._display_calibration_enabled:
            try:
                if self.check_display_calibration():
                    changed = True
            except Exception:
                pass
        return changed

    # -- rendering -----------------------------------------------------------

    def _vulnwatch_active(self) -> bool:
        """CH 00 feed refreshes only while CH 00 is playing or previewed."""
        if self.controller.channel_key == "vulnwatch":
            return True
        if self.home_open and self.home_preview_key() == "vulnwatch":
            return True
        if self.guide_open:
            items = self.guide_items()
            if 0 <= self.guide_selected < len(items) and items[self.guide_selected]["key"] == "vulnwatch":
                return True
        return False

    def _update_vulnwatch_feed(self) -> None:
        feed = self.vulnwatch_feed
        if feed is None:
            return
        try:
            feed.set_active(self._vulnwatch_active())
        except Exception:
            pass

    def _news_active(self) -> bool:
        """News should fetch only while CH18 is playing or previewed."""
        if self.controller.channel_key == "news":
            return True
        if self.home_open and self.home_preview_key() == "news":
            return True
        if self.guide_open:
            items = self.guide_items()
            if 0 <= self.guide_selected < len(items) and items[self.guide_selected]["key"] == "news":
                return True
        return False

    def render(self, frame: Frame) -> None:
        if self.up_next.visible and self.ui_visible and not self.cat_mode:
            self.up_next.render(frame)
            return
        if self.play_on_screen is not None and self.ui_visible and not self.cat_mode:
            self.play_on_screen.render(frame)
            return
        if self.discover_screen is not None and self.ui_visible and not self.cat_mode:
            self.discover_screen.render(frame)
            return
        if self.playback_chooser_open and self.ui_visible and not self.cat_mode:
            draw_playback_chooser(
                frame, self.playback_chooser_selected, self.playback_mode,
                self._playback_availability(), time.monotonic(),
                ascii_only=getattr(self.renderer, "ascii_only", False),
            )
            notification = self.current_battery_notification()
            if notification is not None:
                draw_battery_notification(
                    frame, notification, ascii_only=getattr(self.renderer, "ascii_only", False)
                )
            return
        if self.metadata_review_screen is not None and self.ui_visible and not self.cat_mode:
            self.metadata_review_screen.render(frame)
            notification = self.current_battery_notification()
            if notification is not None:
                draw_battery_notification(
                    frame, notification, ascii_only=getattr(self.renderer, "ascii_only", False)
                )
            return
        if self.remote_wizard is not None and self.ui_visible and not self.cat_mode:
            self.remote_wizard.render(frame)
            notification = self.current_battery_notification()
            if notification is not None:
                draw_battery_notification(
                    frame, notification, ascii_only=getattr(self.renderer, "ascii_only", False)
                )
            return
        if self.home_open and self.ui_visible and not self.cat_mode:
            draw_home(frame, self.home_selected, time.monotonic(), self.home_context(time.time()))
            if self.home_settings_open:
                extra_rows: Any = ()
                extra_title = ""
                if self.home_settings_page == 2:
                    extra_rows = self._settings_cast_rows()
                    extra_title = "SETTINGS · CAST & PLAYBACK QUALITY"
                elif self.home_settings_page == 3:
                    extra_rows = self._settings_device_rows()
                    extra_title = "SETTINGS · PAIRED DEVICES & HISTORY"
                elif self.home_settings_page == 4:
                    extra_rows = self._settings_youtube_rows()
                    extra_title = "SETTINGS · YOUTUBE ACCOUNT"
                elif self.home_settings_page == 5:
                    extra_rows = self._settings_display_rows()
                    extra_title = "SETTINGS · DISPLAY & CONSOLE"
                draw_home_settings(
                    frame, self.home_settings_selected, self.startup_screen,
                    time.monotonic(),
                    ascii_only=getattr(self.renderer, "ascii_only", False),
                    playback_mode=self.playback_mode,
                    availability=self._playback_availability(),
                    page=self.home_settings_page,
                    app_settings=self.app_settings,
                    extra_rows=extra_rows,
                    extra_title=extra_title,
                )
                if self.home_settings_page == 4 and self._youtube_config_input is not None:
                    inp = self._youtube_config_input
                    draw_config_input(
                        frame, str(inp.get("label") or ""), str(inp.get("value") or ""),
                        masked=bool(inp.get("masked", True)),
                        ascii_only=getattr(self.renderer, "ascii_only", False),
                    )
            notification = self.current_battery_notification()
            if notification is not None:
                draw_battery_notification(
                    frame, notification, ascii_only=getattr(self.renderer, "ascii_only", False)
                )
            return
        if self.youtube_app is not None and not self.cat_mode:
            self.youtube_app.render(frame)
            notification = self.current_battery_notification()
            if notification is not None and self.ui_visible:
                draw_battery_notification(
                    frame, notification, ascii_only=getattr(self.renderer, "ascii_only", False)
                )
            return
        if self.media_detail is not None and not self.cat_mode:
            self.media_detail.render(frame)
            notification = self.current_battery_notification()
            if notification is not None and self.ui_visible:
                draw_battery_notification(
                    frame, notification, ascii_only=getattr(self.renderer, "ascii_only", False)
                )
            return
        if self.cinema_browser is not None and not self.cat_mode:
            self.cinema_browser.render(frame)
            notification = self.current_battery_notification()
            if notification is not None and self.ui_visible:
                draw_battery_notification(
                    frame, notification, ascii_only=getattr(self.renderer, "ascii_only", False)
                )
            return
        if self.guide_open and self.ui_visible and not self.cat_mode:
            vulnwatch_snapshot = self.vulnwatch_feed.snapshot() if self.vulnwatch_feed is not None else None
            draw_guide(
                frame, self.guide_selected, self.controller.channel_key, time.monotonic(),
                ascii_only=getattr(self.renderer, "ascii_only", False),
                vulnwatch=self.vulnwatch, vulnwatch_status=self.vulnwatch_status,
                profile_label=performance_label(self.profile, self.fps),
                paused=self.paused, in_shuffle=self.controller.in_shuffle,
                scroll_offset=self._guide_scroll,
                news_snapshot=self.news.snapshot(),
                battery_snapshot=self.battery_snapshot,
                selected_slot=self.guide_program_col,
                timeline_offset_slots=self.guide_time_offset_slots,
                schedule_provider=self.schedule_provider,
                preview_channel=self.guide_preview_channel,
                preview_state=self.guide_preview_state,
                preview_title=self.guide_preview_title,
                category_label=self.guide_category or "",
                ambient_mode=self.ambient_mode,
                ambient_interval=self.ambient_rotate_minutes,
                vulnwatch_snapshot=vulnwatch_snapshot,
            )
            if self.interactive_notice_timer > 0:
                draw_toast(frame, "VULNWATCH INTERACTIVE MODE - SELECT CH 00 OR ANOTHER CHANNEL")
            notification = self.current_battery_notification()
            if notification is not None and self.ui_visible and not self.cat_mode:
                draw_battery_notification(
                    frame, notification, ascii_only=getattr(self.renderer, "ascii_only", False)
                )
            self._draw_channel_entry(frame)
            return
        self.controller.render(frame)
        ambient_hud_hidden = (
            self.ambient_mode
            and self.controller.channel_key in ALL_AMBIENT_KEYS
            and self.ambient_brand_timer <= 0
        )
        if self.ui_visible and not self.cat_mode and not ambient_hud_hidden:
            draw_hud(
                frame, self.controller, self.paused, self.speed, self._remaining(),
                profile=self.profile, fps=self.fps,
                measured_fps=self._measured_fps, cpu_percent=self._cpu_percent,
                diagnostics=self.hud_diagnostics,
            )
            if (
                self.channel_banner_key and self.channel_banner_timer > 0
                and self.ui_visible and not self.cat_mode
            ):
                draw_channel_banner(
                    frame, self.channel_banner_key,
                    program=self.channel_banner_program,
                    now_ts=time.time(),
                    ascii_only=getattr(self.renderer, "ascii_only", False),
                    schedule_provider=self.schedule_provider,
                )
            if self.toast_text and self.toast_timer > 0 and not (self.controller.joke_text and self.controller.joke_timer > 0):
                draw_toast(frame, self.toast_text)
            notification = self.current_battery_notification()
            if notification is not None:
                draw_battery_notification(
                    frame, notification, ascii_only=getattr(self.renderer, "ascii_only", False)
                )
        self._draw_channel_entry(frame)

    # -- main loop -----------------------------------------------------------

    def _update_metrics(self) -> None:
        self._measured_fps = self._pacer.actual_fps
        now_wall = time.monotonic()
        now_cpu = time.process_time()
        elapsed = now_wall - self._cpu_last_wall
        if elapsed >= 0.25:
            sample = max(0.0, min(100.0, 100.0 * (now_cpu - self._cpu_last_cpu) / elapsed))
            self._cpu_percent = sample if self._cpu_percent <= 0 else (self._cpu_percent * 0.6 + sample * 0.4)
            self._cpu_last_wall = now_wall
            self._cpu_last_cpu = now_cpu

    def _write_run_stats(self, started_wall: float, started_cpu: float) -> None:
        elapsed = max(0.0, time.monotonic() - started_wall)
        cpu_seconds = max(0.0, time.process_time() - started_cpu)
        rss_kb = 0
        try:
            with open("/proc/self/status", "r", encoding="utf-8") as handle:
                for line in handle:
                    if line.startswith("VmRSS:"):
                        rss_kb = int(line.split()[1])
                        break
        except (OSError, ValueError, IndexError):
            pass
        stats = {
            "version": VERSION,
            "profile": self.profile,
            "target_fps": self.fps,
            "columns": self.controller.w,
            "rows": self.controller.h,
            "elapsed_seconds": round(elapsed, 3),
            "cpu_seconds": round(cpu_seconds, 3),
            "cpu_percent": round((100.0 * cpu_seconds / elapsed) if elapsed > 0 else 0.0, 2),
            "rss_kb": rss_kb,
            "rendered_frames": self._pacer.frames,
            "dropped_frames": self._pacer.dropped,
            "actual_fps": round(self._pacer.actual_fps, 2),
            "max_frame_gap_seconds": round(self._pacer.max_gap, 4),
            "max_key_latency_ms": round(self._max_key_latency_ms, 2),
            "last_channel": self.last_channel_key,
            "last_guide_key": self.last_guide_key or "",
            "return_to_vulnwatch": self.return_to_vulnwatch,
        }
        self.last_run_stats = stats
        path = os.environ.get("CATFLIX_STATS_FILE")
        if path:
            try:
                parent = os.path.dirname(os.path.abspath(path))
                if parent:
                    os.makedirs(parent, exist_ok=True)
                tmp = path + ".tmp"
                with open(tmp, "w", encoding="utf-8") as handle:
                    json.dump(stats, handle, indent=2)
                    handle.write("\n")
                os.replace(tmp, path)
            except OSError:
                pass

    def _start_spotlight(self) -> None:
        spot = self.spotlight
        if spot is None and self.spotlight_enabled:
            spot = SpotlightInput(
                double_click_ms=self.spotlight_double_click_ms,
                ownership_label="catflix",
            )
            self.spotlight = spot
        if spot is None:
            return
        starter = getattr(spot, "start", None)
        if callable(starter):
            try:
                starter()
            except Exception as exc:
                self._spotlight_error = str(exc)
                self.spotlight = None

    def _stop_spotlight(self) -> None:
        spot = self.spotlight
        if spot is None:
            return
        stopper = getattr(spot, "stop", None)
        if callable(stopper):
            try:
                stopper()
            except Exception:
                pass

    def run(self) -> None:
        self.stdscr.timeout(0)
        self.stdscr.keypad(True)
        try:
            curses.curs_set(0)
        except curses.error:
            pass
        self._pacer.set_fps(self.fps)
        self._pacer.reset_counters()
        self._cpu_last_wall = time.monotonic()
        self._cpu_last_cpu = time.process_time()
        started_wall = self._cpu_last_wall
        started_cpu = self._cpu_last_cpu
        last = started_wall
        self._start_spotlight()
        self._start_battery()
        try:
            self._auto_native_on_startup()
            while self.running:
                now = time.monotonic()
                raw_dt = max(0.0, now - last)
                real_dt = min(0.25, raw_dt)
                last = now

                self._poll_battery()
                self._tick_battery_notification(raw_dt)
                if self._news_active():
                    self.news.activate()
                else:
                    self.news.deactivate()
                self._update_vulnwatch_feed()
                self._update_guide_scroll(real_dt)
                if self.youtube_app is not None:
                    self.youtube_app.tick(real_dt)
                self._tick_youtube_account()
                if self.cinema_browser is not None:
                    self.cinema_browser.tick(real_dt)
                if self.media_detail is not None:
                    self.media_detail.tick(real_dt)

                # Drain all pending keys without blocking the animation.
                key_seen_at: Optional[float] = None
                while True:
                    key = self._read_normalized_input()
                    if key == -1:
                        break
                    if key == curses.KEY_RESIZE:
                        self.handle_resize()
                        continue
                    if key_seen_at is None:
                        key_seen_at = time.monotonic()
                    self.handle_key(key)
                    if not self.running:
                        break

                spot = self.spotlight
                if spot is not None and self.running:
                    drainer = getattr(spot, "drain_actions", None)
                    if callable(drainer):
                        try:
                            actions = drainer()
                        except Exception:
                            actions = []
                        for action in actions:
                            if key_seen_at is None:
                                key_seen_at = float(getattr(action, "timestamp", time.monotonic()))
                            self._handle_spotlight_action(action)
                            if not self.running:
                                break

                if self._digit_buffer is not None and time.monotonic() >= self._digit_deadline:
                    self.resolve_pending_digit(force=True)
                self._tick_guide_preview(real_dt)
                self.handle_resize()
                if not self.running:
                    break

                self.session_elapsed += real_dt
                if self.duration_sec is not None and self.session_elapsed >= self.duration_sec:
                    self.session_elapsed = self.duration_sec
                    frame = self.renderer.frame
                    frame.clear()
                    self.render(frame)
                    self.renderer.present(frame)
                    self._update_metrics()
                    self._pacer.wait()
                    break

                if not self.paused:
                    self.controller.update(real_dt * self.speed)
                self._tick_continuous(real_dt)
                self._consume_channel_continuation()

                if self.toast_timer > 0:
                    self.toast_timer = max(0.0, self.toast_timer - real_dt)
                    if self.toast_timer <= 0:
                        self.toast_text = None
                self._update_banner(raw_dt)
                if self.ambient_brand_timer > 0:
                    self.ambient_brand_timer = max(0.0, self.ambient_brand_timer - real_dt)
                if self.interactive_notice_timer > 0:
                    self.interactive_notice_timer = max(0.0, self.interactive_notice_timer - real_dt)
                self._rotate_ambient_if_due(real_dt)

                frame = self.renderer.frame
                frame.clear()
                self.render(frame)
                self.renderer.present(frame)
                if key_seen_at is not None:
                    latency_ms = (time.monotonic() - key_seen_at) * 1000.0
                    if latency_ms > self._max_key_latency_ms:
                        self._max_key_latency_ms = latency_ms
                self._update_metrics()
                self._pacer.wait()
        finally:
            # Always stop native players/extras, live decoders, Whisper and resolver workers on exit.
            self._stop_guide_preview()
            self._release_remote_mounts()
            self.controller.close()
            self._stop_spotlight()
            self._stop_battery()
            if self.vulnwatch_feed is not None:
                try:
                    self.vulnwatch_feed.stop()
                except Exception:
                    pass
            self.news.deactivate()
            stopper = getattr(self.news, "stop", None)
            if callable(stopper):
                try:
                    stopper()
                except Exception:
                    pass
            self._write_run_stats(started_wall, started_cpu)


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------


def _fps_type(value: str) -> int:
    try:
        fps = int(value)
    except (TypeError, ValueError):
        raise argparse.ArgumentTypeError("FPS must be a whole number between 1 and 60.")
    if fps < 1 or fps > 60:
        raise argparse.ArgumentTypeError("FPS must be between 1 and 60.")
    return fps


def _duration_type(value: str) -> float:
    try:
        minutes = float(value)
    except (TypeError, ValueError):
        raise argparse.ArgumentTypeError("Duration must be a number of minutes (0 means continuous).")
    if not math.isfinite(minutes) or minutes < 0:
        raise argparse.ArgumentTypeError("Duration must be zero or more minutes.")
    return minutes


def _spotlight_double_click_type(value: str) -> int:
    try:
        milliseconds = int(value)
    except (TypeError, ValueError):
        raise argparse.ArgumentTypeError(
            f"Double-click window must be a whole number of milliseconds "
            f"({SPOTLIGHT_DOUBLE_CLICK_MIN_MS}-{SPOTLIGHT_DOUBLE_CLICK_MAX_MS})."
        )
    if milliseconds < SPOTLIGHT_DOUBLE_CLICK_MIN_MS or milliseconds > SPOTLIGHT_DOUBLE_CLICK_MAX_MS:
        raise argparse.ArgumentTypeError(
            f"Double-click window must be between {SPOTLIGHT_DOUBLE_CLICK_MIN_MS} "
            f"and {SPOTLIGHT_DOUBLE_CLICK_MAX_MS} milliseconds."
        )
    return milliseconds


def _spotlight_allowed_over_ssh() -> bool:
    raw = (os.environ.get("CATFLIX_SPOTLIGHT_ALLOW_SSH") or "").strip().lower()
    return raw in ("1", "true", "yes", "on")


def _spotlight_enabled_for_args(args: argparse.Namespace) -> bool:
    """Return whether this process may open the physical Spotlight devices.

    SSH preview and test instances must never grab the physical remote by
    accident.  Set CATFLIX_SPOTLIGHT_ALLOW_SSH=1 only when that is intentional.
    """
    if bool(getattr(args, "no_spotlight", False)):
        return False
    disabled = os.environ.get("CATFLIX_DISABLE_SPOTLIGHT", "").strip().lower()
    if disabled in ("1", "true", "yes", "on"):
        return False
    ssh = bool(
        os.environ.get("SSH_CONNECTION")
        or os.environ.get("SSH_TTY")
        or os.environ.get("SSH_CLIENT")
    )
    if ssh and not _spotlight_allowed_over_ssh():
        return False
    return True


def _battery_enabled_for_args(args: argparse.Namespace) -> bool:
    """Battery monitoring is off when Spotlight or battery is disabled."""
    if not _spotlight_enabled_for_args(args):
        return False
    disabled = os.environ.get("CATFLIX_DISABLE_BATTERY", "").strip().lower()
    return disabled not in ("1", "true", "yes", "on")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="MattFlix",
        description="MattFlix: terminal entertainment for cats. Eighteen entertainment and news channels, CH 97 Daily Briefing Broadcast, CH 98 Interactive Daily Dashboard, CH 99 Customer Information Network, and shuffle.",
        epilog="Examples: MattFlix | MattFlix --channel mice | MattFlix --channel 10 | MattFlix --channel news | MattFlix --channel 97 | MattFlix --channel 98 | MattFlix --channel 99 | MattFlix --channel rainforest | MattFlix --cat-mode --duration 30 | MattFlix --cat-mode --duration 0",
    )
    parser.add_argument("-c", "--channel", metavar="NAME", help="Start channel: mice, fish, birds, bugs, space, fireplace, laser, winter, city, rainforest, deepsea, farm, maze, haunted, dinosaur, duckpond, arcade, news, fireplace247, bible, classics, dailybrief, tasks, customerinfo, or shuffle (or 1-19, 25, 26, 97, 98, 99). S selects shuffle; CH 00 is reserved for VulnWatch.")
    parser.add_argument("--cat-mode", action="store_true", help="Unattended mode: no menus or text, automatic scene rotation, 15 minutes by default.")
    parser.add_argument("--duration", type=_duration_type, default=None, metavar="MINUTES", help="Session length in minutes. 0 means continuous (cat mode default: 15).")
    parser.add_argument("--fps", type=_fps_type, default=None, metavar="N", help="Target frames per second, 1-60. Explicit --fps takes precedence over --mode/--eco.")
    parser.add_argument("--mode", choices=PERFORMANCE_ORDER, default=None, help="Performance profile: eco (12 FPS), balanced (20 FPS), smooth (30 FPS). Default: eco.")
    parser.add_argument("--eco", action="store_true", help="Shorthand for --mode eco (12 FPS).")
    parser.add_argument("--ascii", action="store_true", help="ASCII-only graphics for basic Linux consoles.")
    parser.add_argument("--laser-color", choices=LASER_COLORS, default="blue", help="Laser dot colour (default: blue).")
    parser.add_argument("--no-logo", action="store_true", help="Skip the animated startup logo.")
    parser.add_argument("--no-jokes", action="store_true", help="Do not show the 'Previously on MattFlix...' banner.")
    parser.add_argument("--seed", type=int, default=None, help="Random seed for repeatable scenes.")
    parser.add_argument("--vulnwatch", action="store_true", help="Integration mode: mark MattFlix as launched by the VulnWatch controller. CH 00 is always available as a read-only broadcast.")
    parser.add_argument("--vulnwatch-status", default="", metavar="TEXT", help="Read-only status text for CH 00 (never invented; supplied by the controller).")
    parser.add_argument("--vulnwatch-status-file", default="", metavar="PATH", help="Read-only local JSON/text status file for CH 00.")
    parser.add_argument("--vulnwatch-host", default=os.environ.get("VULNWATCH_SSH_HOST", "r510"), metavar="HOST", help="SSH host alias used for read-only CH 00 capture (default: r510).")
    parser.add_argument("--vulnwatch-tmux-session", default=os.environ.get("VULNWATCH_TMUX_SESSION", ""), metavar="NAME", help="Existing remote tmux session to capture read-only for CH 00 (disabled when empty).")
    parser.add_argument("--vulnwatch-guide-channel", default="", metavar="KEY", help="Start the guide on this channel row (used after detaching interactive VulnWatch).")
    parser.add_argument("--vulnwatch-interactive-notice", type=float, default=0.0, metavar="SECONDS", help="Show a brief interactive-mode indicator for this many seconds when the guide opens.")
    parser.add_argument("--open-guide", action="store_true", help="Start with the channel guide open (used after VulnWatch detach).")
    parser.add_argument("--startup", choices=STARTUP_SCREENS, default=None, help="Startup screen when no channel is selected: home (default), guide or last channel. Also CATFLIX_STARTUP.")
    parser.add_argument("--playback-mode", choices=PLAYBACK_MODES, default=None, help="Preferred playback mode: mpv (native fullscreen, default), vlc, chromium or ascii (experimental). Also CATFLIX_PLAYBACK_MODE.")
    parser.add_argument("--display-mode", choices=DISPLAY_GEOMETRY_MODES, default=None, help="Console geometry mode: auto (detect framebuffer/font, default) or 80x30 compatibility. Also CATFLIX_DISPLAY_MODE.")
    parser.add_argument("--display-cell-size", choices=DISPLAY_CELL_SIZE_OPTIONS, default=None, help="Override the detected console font cell size (WxH) or auto. Also CATFLIX_DISPLAY_CELL_SIZE.")
    parser.add_argument("--recalibrate-display", action="store_true", help="Detect console geometry, resize the current TTY unprivileged when needed, print the calibration report and exit.")
    parser.add_argument("--resume-last", action="store_true", help="Start on the last watched channel from the state file, or open the guide if none is saved.")
    parser.add_argument("--hud-diagnostics", action="store_true", help="Show measured FPS and estimated CPU use in the HUD telemetry.")
    parser.add_argument("--news-in-shuffle", action=argparse.BooleanOptionalAction, default=True, help="Include CH 18 MattFlix News Network in automatic shuffle (default: on). Use --no-news-in-shuffle to keep shuffle to CH 01-CH 17. CH 00 is never included.")
    parser.add_argument("--ci-in-shuffle", action=argparse.BooleanOptionalAction, default=False, help="Include CH 99 Customer Information Network in automatic shuffle (default: off; entertainment shuffle uses CH 01-CH 18). CH 00 is never included.")
    parser.add_argument("--ambient-mode", action="store_true", help="Start in Ambient Mode with an uncluttered view and auto-hiding channel branding.")
    parser.add_argument("--ambient-rotate", choices=("15", "30", "60", "never"), default="30", help="Ambient Mode rotation interval in minutes, or never (default: 30).")
    parser.add_argument("--news-offline", action="store_true", help="Use only the local news cache; never fetch RSS/Atom feeds from the network (also CATFLIX_NEWS_OFFLINE=1).")
    parser.add_argument("--no-spotlight", action="store_true", help="Disable Logitech Spotlight input (USB 046d:c53e or Bluetooth 046d:b503).")
    parser.add_argument("--spotlight-double-click-ms", type=_spotlight_double_click_type, default=None, metavar="MS", help=f"Spotlight Top double-click window in milliseconds ({SPOTLIGHT_DOUBLE_CLICK_MIN_MS}-{SPOTLIGHT_DOUBLE_CLICK_MAX_MS}; default {DEFAULT_DOUBLE_CLICK_MS}, env CATFLIX_SPOTLIGHT_DOUBLE_CLICK_MS).")
    parser.add_argument("--diagnostics", action="store_true", help="Print terminal, TTY, viewport, rendering, performance and Spotlight diagnostics, then exit.")
    parser.add_argument("--list-channels", action="store_true", help="List channels and exit.")
    parser.add_argument("--version", action="version", version=f"MattFlix {VERSION}")
    return parser


# Backward-compatible class alias for legacy integrations.
CatFlixApp = MattFlixApp


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = build_parser()
    args = parser.parse_args(argv)
    key: Optional[str] = None
    if args.channel is not None:
        key = normalize_channel(args.channel)
        if key is None:
            parser.error("unknown channel %r. Choose from: %s." % (args.channel, ", ".join(ALL_KEYS)))
    if args.spotlight_double_click_ms is None:
        raw_window = (os.environ.get("CATFLIX_SPOTLIGHT_DOUBLE_CLICK_MS") or "").strip()
        if raw_window:
            try:
                args.spotlight_double_click_ms = _spotlight_double_click_type(raw_window)
            except argparse.ArgumentTypeError as exc:
                parser.error(str(exc))
        else:
            args.spotlight_double_click_ms = DEFAULT_DOUBLE_CLICK_MS
    args.ambient_rotate_minutes = 0 if str(getattr(args, "ambient_rotate", "30")) == "never" else int(getattr(args, "ambient_rotate", "30"))
    raw_shuffle = (os.environ.get("CATFLIX_NEWS_IN_SHUFFLE") or "").strip().lower()
    if raw_shuffle in ("0", "false", "no", "off"):
        args.news_in_shuffle = False
    elif raw_shuffle in ("1", "true", "yes", "on"):
        args.news_in_shuffle = True
    raw_ci_shuffle = (os.environ.get("CATFLIX_CI_IN_SHUFFLE") or "").strip().lower()
    if raw_ci_shuffle in ("0", "false", "no", "off"):
        args.ci_in_shuffle = False
    elif raw_ci_shuffle in ("1", "true", "yes", "on"):
        args.ci_in_shuffle = True
    raw_offline = (os.environ.get("CATFLIX_NEWS_OFFLINE") or "").strip().lower()
    if raw_offline in ("1", "true", "yes", "on"):
        args.news_offline = True
    if getattr(args, "startup", None) is None:
        raw_startup = (os.environ.get("CATFLIX_STARTUP") or "").strip().lower()
        args.startup = raw_startup if raw_startup in STARTUP_SCREENS else None
    if getattr(args, "playback_mode", None) is None:
        raw_playback = (os.environ.get("CATFLIX_PLAYBACK_MODE") or "").strip().lower()
        args.playback_mode = raw_playback if raw_playback in PLAYBACK_MODES else None
    if getattr(args, "display_mode", None) is None:
        raw_display = normalize_geometry_mode(os.environ.get("CATFLIX_DISPLAY_MODE") or "")
        args.display_mode = raw_display if (os.environ.get("CATFLIX_DISPLAY_MODE") or "").strip() else None
    if getattr(args, "display_cell_size", None) is None:
        raw_cell = normalize_cell_size(os.environ.get("CATFLIX_DISPLAY_CELL_SIZE") or "")
        args.display_cell_size = raw_cell if raw_cell in DISPLAY_CELL_SIZE_OPTIONS and raw_cell != "auto" else None
    args.channel_key = key
    return args


def list_channels_text() -> str:
    lines = ["MattFlix channels:", "", "   #  NAME                 KEY        TAGLINE"]
    for item in TUNABLE_CHANNELS:
        lines.append(f"  {int(item['number']):02d}  {item['name']:<20} {item['key']:<10} {item['tagline']}")
    lines.append(f"   S  {SHUFFLE_INFO['name']:<20} {'shuffle':<10} {SHUFFLE_INFO['tagline']}")
    lines.append("")
    lines.append("  CH 00 is VulnWatch: read-only broadcast while surfing; select it in the guide (Enter/Spotlight) for interactive mode; never in shuffle.")
    lines.append("  CH 97 is Daily Briefing Broadcast (tasks, appointments, weather and headlines from the private catflix-tasks repo).")
    lines.append("  CH 98 is Interactive Daily Dashboard; it reads tasks.json and weather.json from the private catflix-tasks repo (~/.local/share/catflix-tasks).")
    lines.append("  CH 99 is Customer Information Network; it is excluded from automatic shuffle by default (enable with --ci-in-shuffle).")
    lines.append("  CH 34-37 are Live Television (Capitol Live, Earth from Space, Wildlife Live, Omaha Live). FFmpeg is optional; live streams are excluded from automatic shuffle by default.")
    lines.append("  Live captions are labelled CC BROADCASTER, AI CAPTIONS (WHISPER) or CAPTIONS UNAVAILABLE.")
    lines.append("  CH 38 is MattFlix Cinema: authorized local movies from the private R510 library (read-only SSH, remote FFmpeg preferred, local fallback), deterministic wall-clock schedule, O for on-demand browser; excluded from shuffle.")
    lines.append("  CH 39-46 are reserved for future MattFlix cinema channels (Action, Comedy, Sci-Fi, Classics, Documentary, Late Night, Series, On Demand) and are not enabled yet.")
    lines.append("  CH 47 is Aviation Live: silent authorized AviationWX.org airport camera images converted to ASCII with Pillow (FFmpeg not required); configurable with CATFLIX_AVIATION_FEED_URL or ~/.config/catflix/aviation_feeds.json; excluded from shuffle.")
    lines.append("  Shuffle is a mode, not a numbered channel: automatic shuffle rotates CH 01-CH 18 (CH 18 optional with --no-news-in-shuffle).")
    lines.append("  Home launcher is the default startup screen; choose home, guide or last channel with --startup or the Home Settings app (CATFLIX_STARTUP). G opens Home from playback or the guide; C cycles guide categories.")
    lines.append("  Playback modes: mpv (native fullscreen video, default), vlc (fullscreen fallback), chromium (official browser pages/YouTube) or ascii (experimental terminal video conversion only). Native playback opens on the physical display via CATFLIX_PLAYER_DISPLAY and never falls back to ASCII automatically. P opens the playback-mode chooser; O in CH 38 opens the movie browser.")
    return "\n".join(lines)


def resolve_session(args: argparse.Namespace) -> Tuple[str, Optional[str], Optional[float]]:
    """Return (start_mode, start_channel, duration_seconds) for the app."""
    key = getattr(args, "channel_key", None)
    if args.cat_mode:
        minutes = DEFAULT_CAT_MODE_MINUTES if args.duration is None else float(args.duration)
        duration = None if minutes == 0 else minutes * 60.0
        start_channel = key if key in TUNABLE_KEYS else None
        return "shuffle", start_channel, duration
    minutes = 0.0 if args.duration is None else float(args.duration)
    duration = None if minutes == 0 else minutes * 60.0
    if key == "shuffle":
        return "shuffle", None, duration
    return "single", key, duration


def resolve_playback_mode(args: argparse.Namespace, ui_state: Optional[Dict[str, str]] = None) -> str:
    """Return the preferred playback mode: ascii, vlc or chromium."""
    explicit = getattr(args, "playback_mode", None)
    if valid_playback_mode(explicit):
        return normalize_playback_mode(explicit)
    saved = (ui_state or {}).get("playback_mode")
    if valid_playback_mode(saved):
        return normalize_playback_mode(saved)
    return DEFAULT_PLAYBACK_MODE


def resolve_startup_screen(args: argparse.Namespace, ui_state: Optional[Dict[str, str]] = None) -> str:
    """Return the chosen startup screen: home, guide or last."""
    if getattr(args, "open_guide", False):
        return "guide"
    if getattr(args, "resume_last", False):
        return "last"
    explicit = getattr(args, "startup", None)
    if explicit in STARTUP_SCREENS:
        return str(explicit)
    saved = (ui_state or {}).get("startup_screen")
    if saved in STARTUP_SCREENS:
        return str(saved)
    return DEFAULT_STARTUP_SCREEN


def _diagnostics_report(args: argparse.Namespace) -> str:
    """Build a safe, one-shot display/rendering diagnostics report."""
    kernel = terminal_winsize()
    try:
        size = os.get_terminal_size(0 if sys.stdin.isatty() else 1)
        actual = f"{size.columns}x{size.lines}"
        actual_dims = (size.columns, size.lines)
    except OSError:
        actual = "unavailable"
        actual_dims = None
    if kernel is not None:
        kernel_text = f"{kernel[0]}x{kernel[1]}"
    else:
        kernel_text = "unavailable (not a TTY)"
    try:
        fallback = shutil.get_terminal_size(fallback=(80, 24))
        shutil_text = f"{fallback.columns}x{fallback.lines}"
        fallback_dims = (int(fallback.columns), int(fallback.lines))
    except OSError:
        shutil_text = "unavailable"
        fallback_dims = (80, 24)

    curses_rows: Any = "unavailable"
    curses_cols: Any = "unavailable"
    curses_note = ""
    if sys.stdin.isatty() and sys.stdout.isatty():
        result: Dict[str, Any] = {}

        def _probe(stdscr: Any) -> None:
            try:
                h, w = stdscr.getmaxyx()
                result["rows"], result["cols"] = int(h), int(w)
            except curses.error as exc:
                result["error"] = str(exc)

        try:
            curses.wrapper(_probe)
            if "rows" in result:
                curses_rows, curses_cols = result["rows"], result["cols"]
            else:
                curses_note = f" (probe: {result.get('error', 'unavailable')})"
        except (curses.error, OSError) as exc:
            curses_note = f" (probe failed: {exc})"
    else:
        curses_note = " (needs a TTY)"

    renderer_w, renderer_h = kernel or actual_dims or fallback_dims
    profile, fps = resolve_performance(args)
    ssh = bool(os.environ.get("SSH_CONNECTION") or os.environ.get("SSH_TTY") or os.environ.get("SSH_CLIENT"))
    tmux = bool(os.environ.get("TMUX"))
    locale_enc = locale.getpreferredencoding(False) or "unknown"
    lines = [
        f"MattFlix {VERSION} display diagnostics",
        f"terminal type (TERM): {os.environ.get('TERM', '(unset)')}",
        f"actual rows/columns: {actual} (os.get_terminal_size)",
        f"kernel TTY dimensions (TIOCGWINSZ): {kernel_text}",
        f"curses rows/columns: {curses_rows} rows, {curses_cols} columns{curses_note}",
        f"shutil terminal size: {shutil_text}",
        f"renderer viewport: {renderer_w}x{renderer_h} cells (authoritative kernel size, fallback to os/shutil)",
        f"COLUMNS override: {os.environ.get('COLUMNS', '(unset)')}",
        f"LINES override: {os.environ.get('LINES', '(unset)')}",
        f"LANG/LC_ALL/LC_CTYPE: {os.environ.get('LANG', '(unset)')} / {os.environ.get('LC_ALL', '(unset)')} / {os.environ.get('LC_CTYPE', '(unset)')}",
        f"rendering mode: {'ASCII' if args.ascii else 'Unicode'} (preferred encoding: {locale_enc})",
        f"performance profile: {profile} (target {fps} FPS; explicit --fps overrides profile)",
        f"run mode: {'SSH session' if ssh else 'local console'} / {'tmux' if tmux else 'no tmux'}",
        "SSH Spotlight guard: "
        + (
            "active (Spotlight/battery disabled; set CATFLIX_SPOTLIGHT_ALLOW_SSH=1 to override)"
            if ssh and not _spotlight_allowed_over_ssh()
            else "inactive"
        ),
        f"HUD diagnostics flag: {'on' if args.hud_diagnostics else 'off'}",
    ]
    try:
        _geo_mode = getattr(args, "display_mode", None) or "auto"
        _geo_cell = getattr(args, "display_cell_size", None) or "auto"
        _geo = detect_geometry(mode=_geo_mode, cell_size=_geo_cell, apply_size=False)
        _geo_lines = geometry_report(_geo, mode=_geo_mode).splitlines()
    except Exception as exc:
        _geo_lines = [f"display calibration unavailable: {exc}"]
    lines.append("display calibration:")
    lines.extend(f"  {line}" for line in _geo_lines)
    lines.extend(
        spotlight_diagnostics_lines(
            double_click_ms=int(getattr(args, "spotlight_double_click_ms", DEFAULT_DOUBLE_CLICK_MS)),
            enabled=_spotlight_enabled_for_args(args),
        )
    )
    lines.extend(battery_diagnostics_lines(enabled=_battery_enabled_for_args(args)))
    return "\n".join(lines)


def _run_curses(stdscr: Any, args: argparse.Namespace, key: Optional[str]) -> None:
    renderer = CursesRenderer(stdscr, ascii_only=bool(args.ascii))
    _display_mode_arg = getattr(args, "display_mode", None)
    _display_cell_arg = getattr(args, "display_cell_size", None)
    try:
        _saved_display = AppSettingsStore().load()
    except Exception:
        _saved_display = None
    _startup_mode = _display_mode_arg or getattr(_saved_display, "display_geometry_mode", "auto")
    _startup_cell = _display_cell_arg or getattr(_saved_display, "display_cell_size", "auto")
    try:
        _startup_geo = detect_geometry(mode=_startup_mode, cell_size=_startup_cell, apply_size=True)
    except Exception:
        _startup_geo = None
    if _startup_geo is not None:
        renderer.resize(_startup_geo.cols, _startup_geo.rows)
        try:
            renderer.sync_size(stdscr)
        except Exception:
            pass
    profile, fps = resolve_performance(args)
    news_service = NewsService(network_enabled=not bool(getattr(args, "news_offline", False)))
    vulnwatch_feed = feed_from_args(args)
    setattr(args, "effective_profile", profile)
    setattr(args, "effective_fps", fps)
    if args.cat_mode:
        start_mode, start_channel, duration = resolve_session(args)
        app = MattFlixApp(
            renderer, stdscr, cat_mode=True, mode=start_mode, start_channel=start_channel,
            duration_seconds=duration, fps=fps, jokes=False,
            laser_color=args.laser_color, seed=args.seed, profile=profile,
            spotlight_enabled=_spotlight_enabled_for_args(args),
            battery_enabled=_battery_enabled_for_args(args),
            spotlight_double_click_ms=int(getattr(args, "spotlight_double_click_ms", DEFAULT_DOUBLE_CLICK_MS)),
            news_service=news_service,
            news_in_shuffle=bool(getattr(args, "news_in_shuffle", True)),
            ci_in_shuffle=bool(getattr(args, "ci_in_shuffle", False)),
            display_mode=_display_mode_arg,
            display_cell_size=_display_cell_arg,
        )
        app.run()
        setattr(args, "return_to_vulnwatch", False)
        return

    ui_state = load_ui_state()
    guide_startup = bool(getattr(args, "open_guide", False))
    home_startup = False
    selected_key = key
    if guide_startup:
        selected_key = key or ui_state.get("last_channel") or "mice"
    elif selected_key is None and getattr(args, "resume_last", False):
        last_channel = ui_state.get("last_channel")
        if last_channel in TUNABLE_KEYS:
            selected_key = last_channel
        else:
            guide_startup = True
            selected_key = "mice"
    elif selected_key is None and getattr(args, "ambient_mode", False):
        last_channel = ui_state.get("last_channel")
        if last_channel in ALL_AMBIENT_KEYS:
            selected_key = last_channel
        else:
            selected_key = (ambient_channel_keys() or ["fireplace247"])[0]
    elif selected_key is None:
        startup = resolve_startup_screen(args, ui_state)
        last_channel = ui_state.get("last_channel")
        if startup == "guide":
            guide_startup = True
            selected_key = last_channel if last_channel in TUNABLE_KEYS else "mice"
        elif startup == "last" and last_channel in TUNABLE_KEYS:
            selected_key = last_channel
        elif startup == "last":
            guide_startup = True
            selected_key = "mice"
        else:
            home_startup = True
            selected_key = last_channel if last_channel in TUNABLE_KEYS else "mice"
    if not args.no_logo and not guide_startup:
        show_startup(stdscr, renderer, fps=fps, duration=2.6)
    if selected_key == "shuffle":
        start_mode, start_channel = "shuffle", None
    else:
        start_mode, start_channel = "single", selected_key
    if getattr(args, "ambient_mode", False) and start_mode == "single" and start_channel not in ALL_AMBIENT_KEYS:
        start_channel = (ambient_channel_keys() or ["fireplace247"])[0]
    minutes = 0.0 if args.duration is None else float(args.duration)
    duration = None if minutes == 0 else minutes * 60.0
    app = MattFlixApp(
        renderer, stdscr, cat_mode=False, mode=start_mode, start_channel=start_channel,
        duration_seconds=duration, fps=fps, jokes=not args.no_jokes,
        laser_color=args.laser_color, seed=args.seed,
        vulnwatch=bool(getattr(args, "vulnwatch", False)),
        vulnwatch_status=str(getattr(args, "vulnwatch_status", "") or ""),
        vulnwatch_feed=vulnwatch_feed,
        vulnwatch_host=str(getattr(args, "vulnwatch_host", "r510") or "r510"),
        vulnwatch_tmux_session=str(getattr(args, "vulnwatch_tmux_session", "") or ""),
        vulnwatch_status_file=str(getattr(args, "vulnwatch_status_file", "") or ""),
        guide_channel=str(getattr(args, "vulnwatch_guide_channel", "") or "") or None,
        interactive_notice=float(getattr(args, "vulnwatch_interactive_notice", 0.0) or 0.0),
        profile=profile, open_guide=guide_startup,
        open_home=home_startup,
        startup_screen=ui_state.get("startup_screen", DEFAULT_STARTUP_SCREEN),
        playback_mode=resolve_playback_mode(args, ui_state),
        hud_diagnostics=bool(getattr(args, "hud_diagnostics", False)),
        state=ui_state, state_path=state_file(),
        spotlight_enabled=_spotlight_enabled_for_args(args),
        battery_enabled=_battery_enabled_for_args(args),
        spotlight_double_click_ms=int(getattr(args, "spotlight_double_click_ms", DEFAULT_DOUBLE_CLICK_MS)),
        news_service=news_service,
        news_in_shuffle=bool(getattr(args, "news_in_shuffle", True)),
        ci_in_shuffle=bool(getattr(args, "ci_in_shuffle", False)),
        ambient_mode=bool(getattr(args, "ambient_mode", False)),
        ambient_rotate_minutes=int(getattr(args, "ambient_rotate_minutes", 30)),
        display_mode=_display_mode_arg,
        display_cell_size=_display_cell_arg,
    )
    app.run()
    setattr(args, "return_to_vulnwatch", bool(app.return_to_vulnwatch))
    setattr(args, "last_run_stats", app.last_run_stats)


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)
    if args.list_channels:
        print(list_channels_text())
        return 0
    if args.diagnostics:
        profile, fps = resolve_performance(args)
        setattr(args, "effective_profile", profile)
        setattr(args, "effective_fps", fps)
        print(_diagnostics_report(args))
        return 0
    if args.recalibrate_display:
        try:
            _saved = AppSettingsStore().load()
        except Exception:
            _saved = None
        _mode = args.display_mode or getattr(_saved, "display_geometry_mode", "auto")
        _cell = args.display_cell_size or getattr(_saved, "display_cell_size", "auto")
        _geo = detect_geometry(mode=_mode, cell_size=_cell, apply_size=True)
        print(f"MattFlix {VERSION} display recalibration")
        print(geometry_report(_geo, mode=_mode))
        return 0
    if os.geteuid() == 0:
        print("MattFlix must run as a normal user, not root.", file=sys.stderr)
        return 1
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print("MattFlix needs an interactive terminal. Run it directly in a terminal window.", file=sys.stderr)
        return 2
    lock_fd = acquire_instance_lock()
    if lock_fd is None:
        print("MattFlix is already running. Close the existing instance first.", file=sys.stderr)
        return 3
    try:
        try:
            locale.setlocale(locale.LC_ALL, "")
        except locale.Error:
            pass
        os.environ.setdefault("ESCDELAY", "25")
        try:
            curses.wrapper(_run_curses, args, args.channel_key)
        except KeyboardInterrupt:
            pass
        except curses.error as exc:
            print(f"Curses could not start: {exc}. Check that TERM is set (for example TERM=xterm-256color).", file=sys.stderr)
            return 1
    finally:
        release_instance_lock(lock_fd)
    if getattr(args, "return_to_vulnwatch", False):
        print("Returning to VulnWatch (CH 00).")
        return INTERACTIVE_REQUEST_EXIT_CODE
    elif not args.cat_mode:
        print("MattFlix signed off. Meow.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""CH 99: Customer Information Network - an offline instructional TV loop.

Mr. Whiskers, a feline customer-service host, explains MattFlix in ten chapters
over an approximately five-minute looping broadcast.  Every instruction is
generated from implemented features and verified configuration, never from a
network request or an AI model.  Planned features are clearly labelled
``PLANNED - NOT AVAILABLE YET``.

The broadcast is data-driven: edit :data:`SEGMENTS` (or pass a custom sequence
to :class:`CustomerInformationChannel`) to add, reorder or shorten chapters as
MattFlix evolves.  Durations, captions, highlighted Spotlight buttons, progress
and the next-chapter label all update automatically.
"""

from __future__ import annotations

import math
import random
import textwrap
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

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

NAME = "Customer Information Network"
NUMBER = 99
KEY = "customerinfo"
STATION = "INFO"
TAGLINE = (
    "Mr. Whiskers explains the Spotlight remote, classic guide, modes, "
    "battery, QuickLaunch and more in a five-minute offline loop."
)

TRANSITION_SECONDS = 1.8
WIPE_SECONDS = 0.7
BUTTONS: Tuple[str, ...] = ("Top", "Middle", "Bottom")
PROMO_SECONDS = 5.0


@dataclass(frozen=True)
class InstructionSegment:
    """One looping chapter of the customer information broadcast."""

    id: str
    title: str
    subtitle: str
    captions: Tuple[str, ...]
    hint: str
    duration: float = 30.0
    focus: Optional[str] = None
    beats: Tuple[Optional[str], ...] = ()
    kind: str = "standard"  # standard | promos | roadmap


SEGMENTS: Tuple[InstructionSegment, ...] = (
    InstructionSegment(
        id="welcome",
        title="WELCOME TO MATTFLIX",
        subtitle="OFFLINE HELP CHANNEL",
        duration=12.0,
        captions=(
            "Welcome to MattFlix. CH 01-18 are entertainment and news. CH 99 is Customer Information. CH 00 VulnWatch is a read-only broadcast while surfing; select it in the guide for interactive mode.",
            "Eco 12 FPS is the default. Entertainment channels work offline. CH 18 news is optional and reads public feeds only while active. CH 34-37 are Live Television: Capitol Live, Earth from Space, Wildlife Live and Omaha Live. Live streams are excluded from automatic shuffle by default.",
        ),
        hint="CH 99: CUSTOMER INFORMATION | OFFLINE | MR. WHISKERS",
    ),
    InstructionSegment(
        id="spotlight",
        title="SPOTLIGHT REMOTE CONTROLS",
        subtitle="USB OR BLUETOOTH | THREE BUTTONS",
        duration=48.0,
        captions=(
            "TOP single click opens the classic guide during playback. Inside the guide, Top selects the highlighted channel.",
            "MIDDLE button (KEY_RIGHT) tunes the previous channel during playback. In the guide, Middle moves the channel selection up.",
            "BOTTOM button (KEY_LEFT) tunes the next channel during playback. In the guide, Bottom moves the channel selection down.",
            "TOP double-click pauses or resumes during playback. In the guide, a top click selects. Long-press is not supported.",
            "Use MIDDLE to move up and BOTTOM to move down in the guide. Click TOP to watch the highlighted channel.",
            "The Spotlight uses Bluetooth or its USB receiver. Bluetooth is preferred when both transports are present.",
        ),
        hint="SPOTLIGHT: TOP = GUIDE / SELECT | MIDDLE = UP | BOTTOM = DOWN",
        beats=("Top", "Middle", "Bottom", "Top", "Top", None),
    ),
    InstructionSegment(
        id="guide",
        title="NAVIGATING THE CLASSIC GUIDE",
        subtitle="HALF-HOUR GRID | CHANNEL AND STATION COLUMNS",
        duration=30.0,
        captions=(
            "LEFT or RIGHT opens the classic guide. UP/DOWN scrolls channel rows. LEFT/RIGHT moves across half-hour columns.",
            "PAGEUP, PAGEDOWN, HOME and END jump through rows. Type the channel digits, then press Enter or wait 1.2 seconds.",
            "ENTER watches the selected channel. ESC returns to the previous channel. ~ marks placeholder and * marks actual schedule.",
        ),
        hint="GUIDE: CH UP/DOWN | TIME LEFT/RIGHT | ENTER WATCH | ESC BACK",
        beats=("Top", None, None),
    ),
    InstructionSegment(
        id="channels",
        title="CHANGING CHANNELS & PROGRAMS",
        subtitle="DIRECT TUNING | 00-999 ENTRY | CHANNEL BANNER",
        duration=30.0,
        captions=(
            "UP/DOWN or MIDDLE/BOTTOM changes channels during playback. MIDDLE tunes previous and BOTTOM tunes next. A classic gold channel banner appears for four seconds.",
            "Type a channel number from 00 to 999. Press Enter to confirm, or wait 1.2 seconds. Backspace deletes a digit and Escape cancels. Z toggles the last channel.",
            "In the guide, ENTER watches the selected channel. SPOTLIGHT TOP also selects the highlighted channel.",
            "Press S to toggle shuffle. CH 99 is excluded from automatic shuffle by default. VulnWatch never joins shuffle.",
            "CH 34-37 are live television. FFmpeg is optional; an offline slate shows source and status when a stream is unavailable. Captions are labelled CC BROADCASTER, AI CAPTIONS (WHISPER) or CAPTIONS UNAVAILABLE.",
        ),
        hint="CHANNELS: 00-999 | ENTER OR WAIT 1.2s | Z LAST CHANNEL | S SHUFFLE",
        beats=("Middle", "Bottom", "Top", None, None),
    ),
    InstructionSegment(
        id="modes",
        title="PAUSE, SHUFFLE & PERFORMANCE MODES",
        subtitle="SPACE | S SHUFFLE | E MODES",
        duration=30.0,
        captions=(
            "SPACE pauses or resumes. H hides the HUD. Plus and minus change animation speed from 0.25x to 4.0x.",
            "S toggles shuffle. It changes scenes every 30 to 90 seconds. CH 18 is included by default. CH 99 is excluded by default.",
            "E cycles Eco 12 FPS, Balanced 20 FPS and Smooth 30 FPS. Eco is the default. Lowercase e keeps the Easter egg.",
        ),
        hint="KEYS: SPACE PAUSE | S SHUFFLE | E PROFILE | H HUD | +/- SPEED",
    ),
    InstructionSegment(
        id="battery",
        title="BLUETOOTH & REMOTE BATTERY",
        subtitle="READ-ONLY BLUEZ STATUS | FIVE-SECOND NOTIFICATIONS",
        duration=30.0,
        captions=(
            "Pair the Spotlight in your operating system Bluetooth settings. MattFlix reads the remote and never changes pairing.",
            "Battery status is read-only over BlueZ D-Bus. Notifications show upper-right for five seconds. Low is 20% or less; critical is 10% or less.",
            "Charging shows only when BlueZ exposes it. Current hardware does not expose charging, so it shows unknown. Run --diagnostics to see status.",
        ),
        hint="BATTERY: READ-ONLY BLUEZ | LOW <= 20% | CRITICAL <= 10% | CHARGING ONLY IF EXPOSED",
    ),
    InstructionSegment(
        id="quicklaunch",
        title="QUICKLAUNCH TRIPLE-CLICK",
        subtitle="OPTIONAL | DISABLED BY DEFAULT | TTY4 SHELL",
        duration=30.0,
        captions=(
            "QuickLaunch is optional and disabled by default. Enable it with scripts/catflix-quicklaunch enable. It does not edit your shell startup files.",
            "At an idle tty4 zsh prompt, triple-click TOP within 1000 ms to launch MattFlix in Eco mode. Single, double or slow clicks do not launch.",
            "Busy terminals, SSH, tmux, Freebuff and running MattFlix instances block launch. Exit MattFlix to return to the shell and listener.",
        ),
        hint="QUICKLAUNCH: ENABLE FIRST | IDLE TTY4 ZSH | TOP x3 WITHIN 1000 MS",
        focus="Top",
    ),
    InstructionSegment(
        id="troubleshooting",
        title="TROUBLESHOOTING COMMON PROBLEMS",
        subtitle="TERMINAL | SPOTLIGHT | NEWS | GUIDE HONESTY",
        duration=30.0,
        captions=(
            "Wrong colours or glyphs? Set TERM=xterm-256color, or use --ascii on basic consoles. MattFlix needs an interactive terminal.",
            "No Spotlight input? Check permissions with --diagnostics. Use --no-spotlight to disable it. News offline? Use --news-offline for the cache only.",
            "Guide says placeholder? That is honest: ~ means no real schedule feed yet. Run python3 -m unittest discover to check the build.",
        ),
        hint="HELP: TERM=xterm-256color | --ascii | --diagnostics | --no-spotlight | --news-offline",
    ),
    InstructionSegment(
        id="promos",
        title="MATTFLIX CHANNEL PREVIEWS",
        subtitle="PROMOTIONAL PREVIEWS OF OTHER MATTFLIX CHANNELS",
        duration=30.0,
        kind="promos",
        captions=(
            "Promotional preview: Mouse Hunt, Fish Tank, Bird Watch and Bug Invasion on CH 01-04. Bright, gentle scenes for curious cats.",
            "Space Cats, Cozy Fireplace, Laser Chase, Winter Wonderland and Cat City on CH 05-09.",
            "Rainforest, Deep Sea, Farm Life and Mouse Maze on CH 10-13.",
            "Haunted House, Dinosaur World, Duck Pond and MattFlix Arcade on CH 14-17.",
            "CH 18 MattFlix News Network uses real public feed headlines with fictional cat anchors. It works offline from cache.",
            "CH 99 is your off-air help channel. Press Enter in the guide to watch any channel shown here.",
        ),
        hint="PROMOS: CH 01-18 ENTERTAINMENT AND NEWS | ENTER IN GUIDE TO WATCH",
    ),
    InstructionSegment(
        id="upcoming",
        title="UPCOMING MATTFLIX FEATURES",
        subtitle="ROADMAP ONLY | NOT AVAILABLE IN THIS BUILD",
        duration=30.0,
        kind="roadmap",
        captions=(
            "PLANNED ONLY - NOT AVAILABLE YET. MattFlix Studio AI schedule feed: the guide provider API is ready, but no live AI feed exists.",
            "PLANNED ONLY - NOT AVAILABLE YET. Real scheduled programs will show * only when a real provider marks actual=True. Today shows ~ placeholder.",
            "PLANNED ONLY - NOT AVAILABLE YET. CH 99 chapters are structured in SEGMENTS so new instructions can be added as MattFlix evolves.",
        ),
        hint="ROADMAP: PLANNED ONLY | NOT AVAILABLE YET | NO RELEASE DATE",
    ),
)

ANNOUNCEMENTS: Tuple[str, ...] = (
    "WELCOME TO MATTFLIX CUSTOMER INFORMATION NETWORK ON CH 99",
    "TYPE CHANNEL DIGITS; PRESS ENTER OR WAIT 1.2 SECONDS; Z TOGGLES LAST CHANNEL",
    "SPOTLIGHT: MIDDLE = PREVIOUS CHANNEL / UP; BOTTOM = NEXT CHANNEL / DOWN; TOP OPENS THE GUIDE",
    "TOP DOUBLE-CLICK PAUSES OR RESUMES DURING PLAYBACK",
    "ECO 12 FPS IS THE DEFAULT; PRESS E FOR BALANCED OR SMOOTH",
    "CH 99 IS EXCLUDED FROM AUTOMATIC SHUFFLE BY DEFAULT",
    "CH 34-37 LIVE TELEVISION: CAPITOL LIVE, EARTH FROM SPACE, WILDLIFE LIVE AND OMAHA LIVE",
    "LIVE STREAMS ARE EXCLUDED FROM AUTOMATIC SHUFFLE BY DEFAULT; GUIDE PREVIEWS ARE STATUS ONLY",
    "CH 00 IS VULNWATCH: READ-ONLY OR INTERACTIVE",
    "SPOTLIGHT BATTERY IS READ-ONLY OVER BLUEZ D-BUS",
    "QUICKLAUNCH IS OPTIONAL AND DISABLED BY DEFAULT",
    "CH 18 NEWS WORKS OFFLINE FROM ITS LOCAL CACHE",
    "THIS CHANNEL WORKS COMPLETELY OFFLINE",
)
TICKER_CYCLE = "   ***   ".join(ANNOUNCEMENTS) + "   ***   "

ROADMAP_ITEMS: Tuple[Tuple[str, str], ...] = (
    (
        "MATTFLIX STUDIO AI SCHEDULE FEED",
        "Planned only - not available yet. The guide ScheduleProvider API is ready, but no live AI or external schedule feed exists yet.",
    ),
    (
        "REAL SCHEDULED PROGRAMMING",
        "Planned only - not available yet. Guide programs stay marked ~ placeholder until a real provider marks actual=True.",
    ),
    (
        "EXPANDED INFORMATION CHAPTERS",
        "Planned only - not available yet. CH 99 chapters live in SEGMENTS and can be added or reordered offline.",
    ),
)

# Compact Mr. Whiskers face for small previews/compact layouts.
WHISKERS_FACE: Tuple[Tuple[Tuple[str, int], ...], ...] = (
    (("  /\\_/\\  ", NAVY_GOLD),),
    ((" ( o.o ) ", NAVY),),
    (("  > ^ <  ", NAVY_CYAN),),
    ((" @--+--@ ", NAVY_CYAN),),
)


def loop_seconds(segments: Optional[Sequence[InstructionSegment]] = None) -> float:
    """Return the total loop length in seconds for ``segments``."""
    segs = tuple(segments) if segments is not None else SEGMENTS
    return float(sum(max(0.1, float(seg.duration)) for seg in segs))


def segment_at(
    t: float, segments: Optional[Sequence[InstructionSegment]] = None
) -> Tuple[int, InstructionSegment, float, float]:
    """Return ``(index, segment, local_seconds, loop_elapsed)`` at time ``t``."""
    segs = tuple(segments) if segments is not None else SEGMENTS
    if not segs:
        raise ValueError("customer information requires at least one segment")
    total = loop_seconds(segs)
    elapsed = max(0.0, float(t)) % total
    cursor = 0.0
    for index, seg in enumerate(segs):
        duration = max(0.1, float(seg.duration))
        if elapsed < cursor + duration:
            return index, seg, elapsed - cursor, elapsed
        cursor += duration
    last = len(segs) - 1
    return last, segs[last], max(0.0, float(segs[last].duration) - 0.001), max(0.0, total - 0.001)


def beat_at(segment: InstructionSegment, local: float) -> Tuple[str, Optional[str]]:
    """Return the active caption and highlighted Spotlight button."""
    captions = segment.captions or ("",)
    duration = max(0.1, float(segment.duration))
    beat_index = int(max(0.0, float(local)) / duration * len(captions))
    beat_index = max(0, min(len(captions) - 1, beat_index))
    caption = captions[beat_index]
    button: Optional[str] = segment.focus
    if beat_index < len(segment.beats):
        button = segment.beats[beat_index]
    if button not in BUTTONS:
        button = None
    return caption, button


def promo_channels() -> List[Dict[str, str]]:
    """Return the implemented entertainment/news channels for promo cards."""
    try:
        from channels import CHANNELS

        return [dict(item) for item in CHANNELS if item.get("key") != KEY]
    except Exception:
        return []


def _clip_text(value: str, width: int) -> str:
    clean = str(value or "")
    width = max(0, int(width))
    return clean[:width]


def _wrap(value: str, width: int, limit: int = 2) -> List[str]:
    width = max(4, int(width))
    lines = textwrap.wrap(str(value or ""), width=width, break_long_words=True, break_on_hyphens=False)
    safe: List[str] = []
    for line in lines[: max(1, limit)]:
        safe.append(_clip_text(line, width))
    return safe or [""]


def _centered_x(frame: Frame, text: str, x_left: int, width: int) -> int:
    return x_left + max(0, (max(0, int(width)) - len(text)) // 2)


def _fill_badge(frame: Frame, x: int, y: int, width: int, text: str, style: int = SELECT_BAR) -> None:
    if width <= 0:
        return
    frame.fill(x, y, width, 1, " ", style)
    label = _clip_text(text, width)
    frame.text(x + max(0, (width - len(label)) // 2), y, label, style, max_width=width)


def draw_remote_compact(frame: Frame, x: int, y: int, focus: Optional[str], width: int) -> int:
    """Draw compact three-button remote labels and highlight ``focus``."""
    labels = []
    for name in BUTTONS:
        labels.append(f"[{name.upper()}]")
    line = " ".join(labels)  # 5 + 1 + 6 + 1 + 6 = 19
    if width < 10:
        text = _clip_text("REMOTE", width)
        frame.text(x, y, text, NAVY_CYAN, max_width=width)
        return len(text)
    if width < len(line):
        # Fit as many button labels as the width allows.
        used = 0
        for label, name in zip(labels, BUTTONS):
            if used + len(label) > width:
                break
            style = SELECT_BAR if name == focus else NAVY_CYAN
            frame.text(x + used, y, label, style, max_width=len(label))
            used += len(label) + 1
        return used
    cursor = x
    for label, name in zip(labels, BUTTONS):
        if name == focus:
            frame.fill(cursor, y, len(label), 1, " ", SELECT_BAR)
            frame.text(cursor, y, label, SELECT_BAR, max_width=len(label))
        else:
            frame.text(cursor, y, label, NAVY_CYAN, max_width=len(label))
        cursor += len(label) + 1
    return cursor - x - 1


def draw_remote(frame: Frame, x: int, y: int, focus: Optional[str] = None) -> Tuple[int, int]:
    """Draw the three-button Spotlight ASCII illustration (23x12 cells).

    The focused button is a gold SELECT_BAR block.  All glyphs are ASCII or
    map cleanly through Frame's ASCII fallback.
    """
    width = 23
    inner = width - 2
    frame.text(x, y, "+" + "-" * inner + "+", NAVY_CYAN, max_width=width)
    frame.text(x, y + 1, "|" + "SPOTLIGHT".center(inner) + "|", NAVY_GOLD, max_width=width)
    button_inner = 15
    for index, name in enumerate(BUTTONS):
        row = y + 2 + index * 3
        active = name == focus
        border_style = SELECT_BAR if active else NAVY_DIM
        label_style = SELECT_BAR if active else NAVY_GOLD
        if active:
            frame.fill(x + 3, row, button_inner + 2, 3, " ", SELECT_BAR)
        frame.text(x + 3, row, "+" + "-" * button_inner + "+", border_style, max_width=button_inner + 2)
        frame.text(
            x + 3, row + 1, "|" + name.upper().center(button_inner) + "|",
            label_style, max_width=button_inner + 2,
        )
        frame.text(x + 3, row + 2, "+" + "-" * button_inner + "+", border_style, max_width=button_inner + 2)
    frame.text(x, y + 11, "+" + "-" * inner + "+", NAVY_CYAN, max_width=width)
    return width, 12


def _whiskers_segments(t: float) -> List[Tuple[int, List[Tuple[str, int]]]]:
    """Return Mr. Whiskers' animated rows as (indent, styled segments)."""
    blink = (t % 4.6) < 0.17
    talking = int(t * 4.0) % 4 == 0
    eyes = "( -.- )" if blink else "( o.o )"
    mouth = "> o <" if talking else "> ^ <"
    pulse = "@" if int(t * 2.0) % 2 == 0 else "o"
    rows: List[Tuple[int, List[Tuple[str, int]]]] = [
        (7, [("/\\_/\\", NAVY_GOLD)]),
        (6, [(eyes, NAVY)]),
        (5, [("~~ ", NAVY), (mouth, NAVY_CYAN), (" ~~", NAVY)]),
        (3, [(f"{pulse}--+-----+--{pulse}", NAVY_CYAN)]),
        (6, [("/| ", NAVY), ("T", NAVY_GOLD), (" |\\", NAVY)]),
        (5, [("/ ", NAVY_CYAN), ("|", NAVY), ("   ", NAVY), ("|", NAVY), (" \\", NAVY_CYAN)]),
        (7, [("|", NAVY), ("   ", NAVY), ("|", NAVY)]),
        (6, [("/_____\\", NAVY_CYAN)]),
        (5, [("/       \\", NAVY_CYAN)]),
    ]
    return rows


def draw_whiskers(frame: Frame, x: int, y: int, t: float) -> Tuple[int, int]:
    """Draw Mr. Whiskers, the animated feline customer-service host."""
    bob = 1 if math.sin(t * 1.6) > 0.55 else 0
    top = y + bob
    for dx, segments in _whiskers_segments(t):
        cursor = x + dx
        for text, style in segments:
            cursor = frame.text(cursor, top, text, style, max_width=19 - (cursor - x))
        top += 1
    # Animated waving paw on the right.
    wave = "/" if math.sin(t * 2.2) > 0 else "\\"
    frame.text(x + 18, y + 4 + (1 if math.sin(t * 2.2) > 0.4 else 0), wave, NAVY_GOLD, max_width=1)
    return 19, 9


def draw_info_preview(
    frame: Frame,
    x: int,
    y: int,
    width: int,
    height: int,
    t: float,
    ascii_only: bool = False,
) -> None:
    """Draw the animated CH 99 preview inside a clipped rectangle.

    Used by the channel menu and the classic guide's preview viewport.  Only
    cells inside ``(x, y, x+width, y+height)`` are modified.
    """
    x = max(0, int(x))
    y = max(0, int(y))
    width = max(0, min(int(width), frame.w - x))
    height = max(0, min(int(height), frame.h - y))
    if width <= 0 or height <= 0:
        return
    frame.fill(x, y, width, height, " ", NAVY)
    if width < 8 or height < 1:
        frame.put(x, y, "*" if int(t * 2) % 2 == 0 else "o", NAVY_GOLD)
        return
    index, segment, local, _overall = segment_at(t)
    caption, focus = beat_at(segment, local)
    if height == 1:
        text = "CH 99 MATTFLIX CUSTOMER INFO"
        offset = int(t * 6) % max(1, len(text) + 2)
        frame.text(x, y, (text + "  " + text)[offset: offset + width], NAVY_GOLD, max_width=width)
        return
    if width >= 28 and height >= 6:
        frame.text(x + 1, y, "CH 99 CUSTOMER INFO", NAVY_GOLD, max_width=width - 2)
        frame.text(x + 1, y + 1, "MR. WHISKERS", NAVY, max_width=max(8, width // 2))
        face = "(-.-)" if (t % 4.6) < 0.17 else "(o.o)"
        frame.text(x + 1, y + 2, f"{face} >^<", NAVY_GOLD, max_width=10)
        # Animated compact remote on the right.
        rx = x + max(10, width - 28)
        draw_remote_compact(frame, rx, y + 2, focus, min(19, max(0, x + width - rx - 1)))
        if width >= 12:
            frame.put(x + width - 2, y + 2, "*" if int(t * 2) % 2 == 0 else "o", NAVY_CYAN)
        caption_lines = _wrap(f"{segment.title}: {caption}", width - 2, max(1, min(2, height - 4)))
        for i, line in enumerate(caption_lines):
            cap_y = y + 3 + i
            if cap_y < y + height - 1:
                frame.text(x + 1, cap_y, line, NAVY_CYAN, max_width=width - 2)
        ticker = f"MR. WHISKERS: {caption}"
        offset = int(t * 10) % max(1, len(ticker) + 4)
        line = (ticker + "   " + ticker)[offset: offset + max(0, width - 2)]
        frame.text(x + 1, y + height - 1, line, NAVY, max_width=width - 2)
        return
    # Compact preview for small guide boxes; the pulse keeps even 2-row boxes animated.
    header = "CH 99 INFO" if width >= 12 else "CH99"
    frame.text(x, y, header, NAVY_GOLD, max_width=width)
    pulse = "*" if int(t * 2) % 2 == 0 else "o"
    if width >= 10:
        frame.put(x + width - 1, y, pulse, NAVY_CYAN)
    if height >= 2:
        focus_name = focus.upper() if focus else "HELP"
        line = f"(o.o) {focus_name}" if width >= 15 else "(o.o)"
        frame.text(x, y + 1, line, NAVY, max_width=width)
        if width >= 15 and focus:
            label = f"[{focus.upper()}]"
            fx = x + max(0, width - len(label))
            if focus:
                frame.fill(fx, y + 1, min(len(label), width), 1, " ", SELECT_BAR)
                frame.text(fx, y + 1, label, SELECT_BAR, max_width=width)
    if height >= 3:
        text = f"MR. WHISKERS: {caption}"
        offset = int(t * 8) % max(1, len(text) + 4)
        line = (text + "   " + text)[offset: offset + width]
        frame.text(x, y + height - 1, line, NAVY_CYAN, max_width=width)


class CustomerInformationChannel(BaseChannel):
    """CH 99: looping, time-based, offline Customer Information Network."""

    id = KEY
    number = NUMBER
    name = NAME
    tagline = TAGLINE
    hud_rows = (0, -1)

    def __init__(
        self,
        width: int,
        height: int,
        ascii_only: bool = False,
        rng: Optional[random.Random] = None,
        ui_visible: bool = True,
        segments: Optional[Sequence[InstructionSegment]] = None,
    ) -> None:
        # Must be set before BaseChannel.__init__ calls _init_scene().
        self.segments: Tuple[InstructionSegment, ...] = (
            tuple(segments) if segments is not None else SEGMENTS
        )
        super().__init__(
            width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible,
        )

    def _init_scene(self) -> None:
        self.hud_rows = (0, max(0, self.h - 1))
        self.loop_total = loop_seconds(self.segments)

    def _resize_scene(self) -> None:
        self.hud_rows = (0, max(0, self.h - 1))
        self.loop_total = loop_seconds(self.segments)

    # -- drawing helpers -----------------------------------------------------

    def _draw_header(self, frame: Frame, w: int, seg_index: int, total: int, ascii_only: bool) -> None:
        y = 1
        badge_w = 6
        _fill_badge(frame, 1, y, badge_w, "CH 99")
        title = "MATTFLIX CUSTOMER INFORMATION NETWORK"
        tx = 1 + badge_w + 1
        right = f"SEG {seg_index + 1:02d}/{total:02d}"
        right_x = max(tx, w - len(right) - 1)
        frame.text(tx, y, title, NAVY_GOLD, max_width=max(0, right_x - tx - 1))
        if right_x + len(right) <= w - 1:
            frame.text(right_x, y, right, NAVY_CYAN, max_width=len(right))

    def _draw_title_card(
        self,
        frame: Frame,
        w: int,
        h: int,
        stage_top: int,
        stage_h: int,
        seg_index: int,
        total: int,
        segment: InstructionSegment,
        ascii_only: bool,
    ) -> None:
        card_w = min(64, max(20, w - 6))
        card_h = min(7, max(5, stage_h - 1))
        card_x = max(1, (w - card_w) // 2)
        card_y = stage_top + max(0, (stage_h - card_h) // 2)
        frame.fill(card_x, card_y, card_w, card_h, " ", NAVY)
        frame.box(card_x, card_y, card_w, card_h, NAVY_GOLD, double=True)
        inner_x = card_x + 2
        inner_w = max(4, card_w - 4)
        blink = "*" if ascii_only else ("★" if int(self.time * 2.0) % 2 == 0 else "☆")
        header = f"{blink} MATTFLIX CUSTOMER INFORMATION {blink}"
        frame.text(_centered_x(frame, header, inner_x, inner_w), card_y + 1, header, NAVY_CYAN, max_width=inner_w)
        line2 = f"CH 99  |  SEGMENT {seg_index + 1:02d} OF {total:02d}"
        frame.text(_centered_x(frame, line2, inner_x, inner_w), card_y + 2, line2, NAVY_GOLD, max_width=inner_w)
        title_lines = _wrap(segment.title.upper(), inner_w, 2)
        for i, line in enumerate(title_lines[: max(1, card_h - 5)]):
            frame.text(_centered_x(frame, line, inner_x, inner_w), card_y + 3 + i, line, NAVY_GOLD, max_width=inner_w)
        footer = "OFFLINE INSTRUCTIONAL TELEVISION"
        frame.text(_centered_x(frame, footer, inner_x, inner_w), card_y + card_h - 2, footer, NAVY_DIM, max_width=inner_w)

    def _draw_wipe(self, frame: Frame, top: int, bottom: int, progress: float, ascii_only: bool) -> None:
        w = frame.w
        p = max(0.0, min(1.0, float(progress)))
        band_x = int(p * max(1, w - 1))
        pattern = "|#:|." if ascii_only else "│▓░│."
        for dx in range(3):
            x = band_x + dx
            if x < 0 or x >= w:
                continue
            ch = pattern[dx % len(pattern)]
            style = (NAVY_GOLD, NAVY_CYAN, NAVY_DIM)[dx % 3]
            for y in range(max(0, top), min(frame.h, bottom + 1)):
                frame.put(x, y, ch, style)

    def _draw_promo_card(
        self, frame: Frame, x: int, y: int, width: int, height: int, local: float
    ) -> None:
        channels = promo_channels()
        if not channels or width < 10 or height < 3:
            frame.text(x, y, "MATTFLIX CHANNELS", NAVY_GOLD, max_width=width)
            return
        index = int(max(0.0, local) / PROMO_SECONDS) % len(channels)
        item = channels[index]
        try:
            number = f"{int(item.get('number', '0')):02d}"
        except (TypeError, ValueError):
            number = "??"
        header = "PROMO PREVIEW"
        frame.text(_centered_x(frame, header, x, width), y, header, NAVY_CYAN, max_width=width)
        badge = f" CH {number} "
        badge_w = min(len(badge), width)
        frame.fill(_centered_x(frame, badge, x, width), y + 1, badge_w, 1, " ", SELECT_BAR)
        frame.text(_centered_x(frame, badge, x, width), y + 1, badge[:badge_w], SELECT_BAR, max_width=badge_w)
        name = str(item.get("name") or "MattFlix").upper()
        frame.text(_centered_x(frame, name, x, width), y + 2, name, NAVY_GOLD, max_width=width)
        tagline = _wrap(str(item.get("tagline") or ""), width, max(1, height - 4))
        for i, line in enumerate(tagline):
            frame.text(x, y + 3 + i, line, NAVY, max_width=width)
        if height >= 4:
            dots = int((local * 2.0) % 3)
            marker = "." * dots
            frame.text(_centered_x(frame, marker, x, width), y + height - 2, marker or " ", NAVY_CYAN, max_width=width)

    def _draw_roadmap_card(
        self, frame: Frame, x: int, y: int, width: int, height: int, local: float
    ) -> None:
        items = ROADMAP_ITEMS
        if not items or width < 10 or height < 3:
            frame.text(x, y, "ROADMAP - NOT AVAILABLE YET", NAVY_GOLD, max_width=width)
            return
        index = int(max(0.0, local) / 10.0) % len(items)
        title, detail = items[index]
        badge = " PLANNED - NOT AVAILABLE YET "
        badge_w = min(len(badge), width)
        bx = _centered_x(frame, badge, x, width) if len(badge) <= width else x
        frame.fill(bx, y, badge_w, 1, " ", NAVY_RED)
        frame.text(bx, y, badge[:badge_w], NAVY_RED, max_width=badge_w)
        title_lines = _wrap(title.upper(), width, 2)
        for i, line in enumerate(title_lines):
            frame.text(_centered_x(frame, line, x, width), y + 2 + i, line, NAVY_GOLD, max_width=width)
        detail_y = y + 2 + len(title_lines) + 1
        detail_lines = _wrap(detail, width, max(1, height - (detail_y - y) - 1))
        for i, line in enumerate(detail_lines):
            frame.text(x, detail_y + i, line, NAVY, max_width=width)
        if height >= 4:
            note = "ROADMAP ONLY - NOT IN THIS BUILD"
            frame.text(_centered_x(frame, note, x, width), y + height - 1, note, NAVY_RED, max_width=width)

    def _draw_presenter_panel(
        self,
        frame: Frame,
        x: int,
        y: int,
        width: int,
        height: int,
        t: float,
        ascii_only: bool,
        compact: bool = False,
    ) -> None:
        interior_h = max(1, int(height))
        if compact:
            face = "(-.-)" if (t % 4.6) < 0.17 else "(o.o)"
            frame.text(_centered_x(frame, "/\\_/\\", x, width), y, "/\\_/\\", NAVY_GOLD, max_width=width)
            if interior_h >= 2:
                frame.text(_centered_x(frame, face, x, width), y + 1, face, NAVY, max_width=width)
            if interior_h >= 3:
                frame.text(_centered_x(frame, "MR. WHISKERS", x, width), y + 2, "MR. WHISKERS", NAVY_GOLD, max_width=width)
            return
        if height >= 11 and width >= 23:
            art_h = 9
            name_h = 2 if interior_h >= art_h + 2 else 0
            top = y + max(0, (interior_h - (art_h + name_h)) // 2)
            art_w = 19
            ax = x + max(0, (width - art_w) // 2)
            draw_whiskers(frame, ax, top, t)
            if name_h:
                name_y = top + art_h + 1
                frame.text(_centered_x(frame, "MR. WHISKERS", x, width), name_y, "MR. WHISKERS", NAVY_GOLD, max_width=width)
                if name_h >= 2 and width >= 22:
                    frame.text(_centered_x(frame, "CUSTOMER SERVICE HOST", x, width), name_y + 1, "CUSTOMER SERVICE HOST", NAVY_CYAN, max_width=width)
            return
        # Small panel: compact face + name.
        face = "(-.-)" if (t % 4.6) < 0.17 else "(o.o)"
        frame.text(_centered_x(frame, "/\\_/\\", x, width), y, "/\\_/\\", NAVY_GOLD, max_width=width)
        if interior_h >= 2:
            frame.text(_centered_x(frame, face, x, width), y + 1, face, NAVY, max_width=width)
        if interior_h >= 3:
            frame.text(_centered_x(frame, "MR. WHISKERS", x, width), y + 2, "MR. WHISKERS", NAVY_GOLD, max_width=width)

    def _draw_full(
        self,
        frame: Frame,
        w: int,
        h: int,
        t: float,
        index: int,
        segment: InstructionSegment,
        local: float,
        overall: float,
        ascii_only: bool,
    ) -> None:
        total = len(self.segments)
        caption, focus = beat_at(segment, local)
        self._draw_header(frame, w, index, total, ascii_only)
        # Classic title heading and chapter subtitle.
        title = segment.title.upper()
        frame.text(1, 2, title, NAVY_GOLD, max_width=w - 2)
        title_x = max(1, (w - len(title)) // 2)
        if title_x > 1:
            frame.fill(1, 2, w - 2, 1, " ", NAVY)
            _fill_badge(frame, 1, 2, 5, f"{index + 1:02d}")
            frame.text(title_x, 2, title, NAVY_GOLD, max_width=max(0, w - title_x - 1))
        subtitle = f"SEGMENT {index + 1:02d}/{total:02d} | {segment.subtitle}"
        frame.text(1, 3, subtitle, NAVY_CYAN, max_width=w - 2)

        stage_top = 4
        stage_h = h - 16
        stage_bottom = stage_top + stage_h - 1
        divider_y = stage_bottom + 1
        lower_top = divider_y + 1
        progress_y = h - 6
        ticker_y = h - 4
        footer_y = h - 2

        usable = w - 2
        gap = 1
        left_w = (usable - gap) // 2
        right_w = usable - gap - left_w
        left_x = 1
        right_x = left_x + left_w + gap

        # Stage panels: presenter left, remote/promo/roadmap right.
        frame.box(left_x, stage_top, left_w, stage_h, NAVY_CYAN, double=False)
        frame.box(right_x, stage_top, right_w, stage_h, NAVY_CYAN, double=False)
        left_tag = " MR. WHISKERS "
        frame.text(left_x + 2, stage_top, left_tag, NAVY_GOLD, max_width=max(0, left_w - 4))
        if segment.kind == "promos":
            right_tag = " CHANNEL PREVIEW "
        elif segment.kind == "roadmap":
            right_tag = " FUTURE ROADMAP "
        else:
            right_tag = " SPOTLIGHT REMOTE "
        frame.text(right_x + 2, stage_top, right_tag, NAVY_GOLD, max_width=max(0, right_w - 4))

        self._draw_presenter_panel(
            frame, left_x + 2, stage_top + 1, left_w - 4, stage_h - 2, t, ascii_only,
        )
        interior_x = right_x + 2
        interior_y = stage_top + 1
        interior_w = max(1, right_w - 4)
        interior_h = max(1, stage_h - 2)
        if segment.kind == "promos":
            self._draw_promo_card(frame, interior_x, interior_y, interior_w, interior_h, local)
        elif segment.kind == "roadmap":
            self._draw_roadmap_card(frame, interior_x, interior_y, interior_w, interior_h, local)
        else:
            if interior_h >= 12 and interior_w >= 23:
                remote_w, remote_h = 23, 12
                rx = interior_x + max(0, (interior_w - remote_w) // 2)
                ry = interior_y + max(0, (interior_h - remote_h) // 2)
                draw_remote(frame, rx, ry, focus)
            else:
                draw_remote_compact(
                    frame, interior_x, interior_y + max(0, (interior_h - 1) // 2), focus, interior_w
                )

        # Divider under the studio stage.
        frame.hline(divider_y, 0, w - 1, "═" if not ascii_only else "=", NAVY_CYAN)

        # Classic lower third: host badge, focused button, caption and keys.
        badge_w = min(13, max(10, w // 6))
        _fill_badge(frame, 1, lower_top, badge_w, "MR. WHISKERS")
        headline_x = 1 + badge_w + 2
        headline = segment.title.upper()
        if focus:
            focus_text = f"BUTTON: {focus.upper()}"
            fx = max(headline_x + 4, w - len(focus_text) - 1)
            frame.text(headline_x, lower_top, headline, NAVY_GOLD, max_width=max(0, fx - headline_x - 1))
            frame.text(fx, lower_top, focus_text, NAVY_CYAN, max_width=len(focus_text))
        else:
            frame.text(headline_x, lower_top, headline, NAVY_GOLD, max_width=max(0, w - headline_x - 1))
        caption_lines = _wrap(caption, w - 4, 2)
        for i, line in enumerate(caption_lines):
            frame.text(2, lower_top + 1 + i, line, NAVY, max_width=w - 4)
        frame.text(2, lower_top + 3, segment.hint, NAVY_DIM, max_width=w - 4)

        # Loop progress, next-chapter label and classic scrolling ticker.
        total_seconds = max(1.0, loop_seconds(self.segments))
        minutes = int(overall) // 60
        seconds = int(overall) % 60
        total_min = int(total_seconds) // 60
        total_sec = int(total_seconds) % 60
        progress_text = f"LOOP {minutes:02d}:{seconds:02d}/{total_min:02d}:{total_sec:02d}"
        frame.text(1, progress_y, progress_text, NAVY_GOLD, max_width=max(0, w - 2))
        bar_w = 12 if w >= 64 else 8
        filled = int(max(0.0, min(1.0, overall / total_seconds)) * bar_w)
        bar = "[" + "#" * filled + "-" * (bar_w - filled) + "]"
        bar_x = 1 + len(progress_text) + 2
        frame.text(bar_x, progress_y, bar, NAVY_CYAN, max_width=bar_w + 2)
        next_seg = self.segments[(index + 1) % total]
        next_text = f"NEXT: {next_seg.title.upper()}"
        next_x = bar_x + bar_w + 3
        if next_x + 8 < w:
            frame.text(next_x, progress_y, next_text, NAVY_DIM, max_width=max(0, w - next_x - 1))

        ticker_label = "ANNOUNCEMENTS" if w >= 64 else "TICKER"
        ticker_label_w = max(len(ticker_label) + 1, 8) if w >= 64 else 8
        _fill_badge(frame, 1, ticker_y, ticker_label_w, ticker_label)
        ticker_x = 1 + ticker_label_w + 1
        ticker_w = max(1, w - ticker_x - 1)
        offset = int(t * 14.0) % max(1, len(TICKER_CYCLE))
        stream = TICKER_CYCLE + TICKER_CYCLE
        chunk = stream[offset: offset + ticker_w]
        frame.text(ticker_x, ticker_y, chunk, NAVY_CYAN, max_width=ticker_w)

        footer_left = "CH 99 CUSTOMER INFORMATION NETWORK  |  OFFLINE INSTRUCTIONAL LOOP"
        footer_right = "MR. WHISKERS  |  24 HOURS"
        if len(footer_left) + len(footer_right) + 3 <= w - 2:
            frame.text(1, footer_y, footer_left, NAVY_GOLD, max_width=len(footer_left))
            frame.text(w - len(footer_right) - 1, footer_y, footer_right, NAVY_CYAN, max_width=len(footer_right))
        else:
            frame.text(1, footer_y, footer_left, NAVY_GOLD, max_width=max(0, w - 2))

        # Retro transitions: opening title card and closing static swipe.
        duration = max(0.1, float(segment.duration))
        if local < TRANSITION_SECONDS:
            self._draw_title_card(
                frame, w, h, stage_top, stage_h, index, total, segment, ascii_only,
            )
        elif local > duration - WIPE_SECONDS:
            progress = (local - (duration - WIPE_SECONDS)) / max(0.01, WIPE_SECONDS)
            self._draw_wipe(frame, stage_top, lower_top + 3, progress, ascii_only)

    def _draw_compact(
        self,
        frame: Frame,
        w: int,
        h: int,
        t: float,
        index: int,
        segment: InstructionSegment,
        local: float,
        overall: float,
        ascii_only: bool,
    ) -> None:
        total = len(self.segments)
        caption, focus = beat_at(segment, local)
        footer_y = h - 2
        ticker_y = h - 3
        if h <= 14:
            # Very short screens: header, title, one visual row, captions,
            # hint, progress, ticker and footer.
            _fill_badge(frame, 1, 1, 5, "CH 99")
            frame.text(7, 1, "MATTFLIX CUSTOMER INFO", NAVY_GOLD, max_width=max(0, w - 14))
            frame.text(w - 6, 1, f"{index + 1:02d}/{total:02d}", NAVY_CYAN, max_width=5) if w >= 22 else None
            frame.text(1, 2, segment.title.upper(), NAVY_GOLD, max_width=w - 2)
            if w >= 28:
                face = "(-.-)" if (t % 4.6) < 0.17 else "(o.o)"
                frame.text(1, 3, face, NAVY, max_width=6)
                draw_remote_compact(frame, 8, 3, focus, min(26, max(0, w - 9)))
            else:
                frame.text(1, 3, "MR. WHISKERS", NAVY_CYAN, max_width=w - 2)
            frame.hline(4, 0, w - 1, "═" if not ascii_only else "=", NAVY_CYAN)
            caption_lines = _wrap(f"MR. WHISKERS: {caption}", w - 2, 2)
            for i, line in enumerate(caption_lines):
                frame.text(1, 5 + i, line, NAVY, max_width=w - 2)
            frame.text(1, 7, segment.hint, NAVY_DIM, max_width=w - 2)
            minutes = int(overall) // 60
            seconds = int(overall) % 60
            total_seconds = max(1.0, loop_seconds(self.segments))
            frame.text(1, 8, f"LOOP {minutes:02d}:{seconds:02d}/{int(total_seconds) // 60:02d}:{int(total_seconds) % 60:02d}", NAVY_GOLD, max_width=w - 2)
            offset = int(t * 12.0) % max(1, len(TICKER_CYCLE))
            frame.text(1, ticker_y, (TICKER_CYCLE + TICKER_CYCLE)[offset: offset + max(1, w - 2)], NAVY_CYAN, max_width=w - 2)
            frame.text(1, footer_y, "CH 99 | MR. WHISKERS | OFFLINE", NAVY_GOLD, max_width=w - 2)
            return

        lower_top = h - 7
        divider_y = lower_top - 1
        visual_top = 4
        visual_bottom = divider_y - 1
        visual_h = max(1, visual_bottom - visual_top + 1)

        _fill_badge(frame, 1, 1, 5, "CH 99")
        frame.text(7, 1, "MATTFLIX CUSTOMER INFO", NAVY_GOLD, max_width=max(0, w - 15))
        frame.text(w - 5, 1, f"{index + 1:02d}/{total:02d}", NAVY_CYAN, max_width=5)
        frame.text(1, 2, segment.title.upper(), NAVY_GOLD, max_width=w - 2)
        frame.text(1, 3, f"SEG {index + 1:02d} | {segment.subtitle}", NAVY_CYAN, max_width=w - 2)

        if visual_h >= 7 and w >= 52:
            left_w = (w - 5) // 2
            right_w = w - 5 - left_w
            left_x, right_x = 1, left_w + 3
            frame.box(left_x, visual_top, left_w, visual_h, NAVY_CYAN, double=False)
            frame.box(right_x, visual_top, right_w, visual_h, NAVY_CYAN, double=False)
            frame.text(left_x + 2, visual_top, " MR. WHISKERS ", NAVY_GOLD, max_width=max(0, left_w - 4))
            right_tag = " CHANNEL PREVIEW " if segment.kind == "promos" else (
                " FUTURE ROADMAP " if segment.kind == "roadmap" else " SPOTLIGHT REMOTE "
            )
            frame.text(right_x + 2, visual_top, right_tag, NAVY_GOLD, max_width=max(0, right_w - 4))
            self._draw_presenter_panel(
                frame, left_x + 2, visual_top + 1, left_w - 4, visual_h - 2, t, ascii_only,
                compact=True,
            )
            ix, iy = right_x + 2, visual_top + 1
            iw, ih = max(1, right_w - 4), max(1, visual_h - 2)
            if segment.kind == "promos":
                self._draw_promo_card(frame, ix, iy, iw, ih, local)
            elif segment.kind == "roadmap":
                self._draw_roadmap_card(frame, ix, iy, iw, ih, local)
            elif ih >= 12 and iw >= 23:
                draw_remote(frame, ix + max(0, (iw - 23) // 2), iy + max(0, (ih - 12) // 2), focus)
            else:
                draw_remote_compact(frame, ix, iy + max(0, (ih - 1) // 2), focus, iw)
        else:
            face = "(-.-)" if (t % 4.6) < 0.17 else "(o.o)"
            frame.text(1, visual_top, f"{face} MR. WHISKERS", NAVY_GOLD, max_width=min(18, w - 2))
            if w >= 36 and visual_h >= 2:
                draw_remote_compact(frame, 20, visual_top, focus, max(0, w - 21))
            elif visual_h >= 2:
                draw_remote_compact(frame, 1, visual_top + 1, focus, w - 2)
            if visual_h >= 3:
                focus_text = f"FOCUS: {focus.upper()}" if focus else "OFFLINE HELP LOOP"
                frame.text(1, visual_top + 2, focus_text, NAVY_CYAN, max_width=w - 2)

        frame.hline(divider_y, 0, w - 1, "═" if not ascii_only else "=", NAVY_CYAN)
        caption_lines = _wrap(f"MR. WHISKERS: {caption}", w - 2, 2)
        for i, line in enumerate(caption_lines):
            frame.text(1, lower_top + i, line, NAVY, max_width=w - 2)
        frame.text(1, lower_top + 2, segment.hint, NAVY_DIM, max_width=w - 2)
        total_seconds = max(1.0, loop_seconds(self.segments))
        minutes = int(overall) // 60
        seconds = int(overall) % 60
        progress_text = f"LOOP {minutes:02d}:{seconds:02d}/{int(total_seconds) // 60:02d}:{int(total_seconds) % 60:02d}"
        bar_w = 10 if w >= 60 else 6
        filled = int(max(0.0, min(1.0, overall / total_seconds)) * bar_w)
        bar = "[" + "#" * filled + "-" * (bar_w - filled) + "]"
        frame.text(1, lower_top + 3, progress_text, NAVY_GOLD, max_width=max(0, w - 2))
        bx = 1 + len(progress_text) + 2
        if bx + bar_w + 2 <= w - 1:
            frame.text(bx, lower_top + 3, bar, NAVY_CYAN, max_width=bar_w + 2)
        offset = int(t * 12.0) % max(1, len(TICKER_CYCLE))
        frame.text(1, ticker_y, (TICKER_CYCLE + TICKER_CYCLE)[offset: offset + max(1, w - 2)], NAVY_CYAN, max_width=w - 2)
        frame.text(1, footer_y, "CH 99 | MR. WHISKERS | OFFLINE INSTRUCTIONAL LOOP", NAVY_GOLD, max_width=w - 2)

    def _draw_tiny(
        self,
        frame: Frame,
        w: int,
        h: int,
        t: float,
        index: int,
        segment: InstructionSegment,
        local: float,
    ) -> None:
        caption, _focus = beat_at(segment, local)
        header = "CH 99 INFO" if w >= 10 else "CH99"
        frame.text(0, 0, header, NAVY_GOLD, max_width=w)
        blink = "-" if (t % 4.6) < 0.17 else "o"
        if h >= 2:
            frame.text(0, 1, f"({blink}.{blink})", NAVY, max_width=w)
        if w >= 4 and h >= 2:
            frame.put(w - 1, 1, "*" if int(t * 2) % 2 == 0 else ".", NAVY_CYAN)
        if h >= 3:
            frame.text(0, 2, segment.title.upper(), NAVY_GOLD, max_width=w)
        if h >= 4:
            line = f"MR. WHISKERS: {caption}"
            offset = int(t * 8.0) % max(1, len(line) + 4)
            frame.text(0, h - 1, (line + "   " + line)[offset: offset + w], NAVY_CYAN, max_width=w)
        if h >= 5:
            frame.text(0, h - 2, f"SEG {index + 1:02d} | CH 99 OFFLINE", NAVY_DIM, max_width=w)

    def _draw_scene(self, frame: Frame) -> None:
        w, h = frame.w, frame.h
        frame.clear(NAVY)
        if w <= 0 or h <= 0:
            return
        ascii_only = bool(self.ascii_only or frame.ascii_only)
        t = max(0.0, float(self.time))
        index, segment, local, overall = segment_at(t, self.segments)
        if w < 40 or h < 12:
            self._draw_tiny(frame, w, h, t, index, segment, local)
        elif w < 70 or h < 26:
            self._draw_compact(frame, w, h, t, index, segment, local, overall, ascii_only)
        else:
            self._draw_full(frame, w, h, t, index, segment, local, overall, ascii_only)


def create(
    width: int,
    height: int,
    ascii_only: bool = False,
    rng: Optional[random.Random] = None,
    ui_visible: bool = True,
    segments: Optional[Sequence[InstructionSegment]] = None,
) -> CustomerInformationChannel:
    return CustomerInformationChannel(
        width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible,
        segments=segments,
    )

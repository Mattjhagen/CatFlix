"""CH 99: MattFlix Customer Information Network.

A looping, early-2000s satellite-TV style help channel: deep-blue field,
golden headings, white text, retro title cards, a scrolling ticker,
lower-third captions, and Mr. Whiskers presenting.  All content is original
MattFlix material.  Segments are data-driven (``SEGMENTS``) so the loop is
easy to extend as MattFlix evolves, and the loop is purely time-based, so it
stays compatible with pause and low-power/Eco rendering.

Only implemented features are presented as available.  Bluetooth remote
pairing, remote battery reporting, and the QuickLaunch triple-click gesture
are not in this codebase yet, so they appear only in the clearly-labelled
"Coming Soon" segment.
"""

from __future__ import annotations

import random
from typing import Any, Dict, List, Optional, Tuple

from engine import (
    BaseChannel,
    Frame,
    INFO_BG,
    INFO_DIM,
    INFO_GOLD,
    INFO_HIGHLIGHT,
    INFO_WHITE,
)
from channels.tasks import (
    apply_state,
    draw_info_background,
    draw_ticker,
    draw_whiskers,
    load_state,
    load_tasks,
    resolve_tasks_path,
    state_path_for,
)

NAME = "Customer Information"
NUMBER = 99
TAGLINE = "Mr. Whiskers explains your MattFlix: remote, guide, tasks, and troubleshooting."

# ---------------------------------------------------------------------------
# Segment list.  Durations sum to roughly five minutes.  Add a dict to extend
# the loop; kinds: text, remote, tasks, previews.
# ---------------------------------------------------------------------------

SEGMENTS: List[Dict[str, Any]] = [
    {
        "id": "welcome",
        "title": "WELCOME TO MATTFLIX",
        "duration": 25.0,
        "kind": "text",
        "lines": [
            "Welcome to the MattFlix Customer Information Network.",
            "",
            "I am Mr. Whiskers, and this channel loops all day with",
            "help for you and entertainment guidance for your cats.",
            "",
            "Seventeen entertainment channels, a daily task list on",
            "CH 98, and this help channel on CH 99.",
            "",
            "No subscription. No account. Just paws.",
        ],
        "caption": "MR. WHISKERS - CUSTOMER CARE",
    },
    {
        "id": "remote",
        "title": "YOUR SPOTLIGHT REMOTE",
        "duration": 40.0,
        "kind": "remote",
        "lines": [
            "Your Spotlight has three buttons.",
            "Watch each light up in turn.",
            "",
            "TOP: move up / previous.",
            "MIDDLE: select, check off.",
            "BOTTOM: move down / next.",
            "",
            "Keyboard: arrows, J/K, Enter.",
        ],
        "caption": "THREE BUTTONS. THAT IS THE WHOLE REMOTE.",
    },
    {
        "id": "guide",
        "title": "THE PROGRAM GUIDE",
        "duration": 35.0,
        "kind": "text",
        "lines": [
            "Press LEFT or RIGHT arrow to open the channel guide.",
            "",
            "UP and DOWN browse the lineup. Every channel shows a",
            "live animated preview before you commit.",
            "",
            "ENTER watches the highlighted channel.",
            "ESC returns to what you were watching.",
            "",
            "CH 98 and CH 99 live at the end of the guide.",
        ],
        "caption": "LEFT OR RIGHT OPENS THE GUIDE",
    },
    {
        "id": "changing",
        "title": "CHANGING CHANNELS",
        "duration": 35.0,
        "kind": "text",
        "lines": [
            "Type a channel number to tune directly.",
            "",
            "1 through 9 tune right away (1 and 9 pause a moment",
            "in case a second digit is coming).",
            "",
            "10 to 17 are the expanded lineup.",
            "98 is your Daily Tasks. 99 is this channel.",
            "",
            "UP and DOWN also step channel by channel.",
        ],
        "caption": "TYPE 98 FOR TASKS, 99 FOR HELP",
    },
    {
        "id": "modes",
        "title": "PAUSE, SHUFFLE, AND SPEED",
        "duration": 35.0,
        "kind": "text",
        "lines": [
            "SPACE pauses and resumes the picture.",
            "",
            "S turns Shuffle on and off. Shuffle rotates the",
            "entertainment channels CH 01 to CH 17 only - it will",
            "never interrupt your tasks or this help channel.",
            "",
            "PLUS and MINUS change playback speed.",
            "H hides or shows the on-screen display.",
            "",
            "Cat Mode runs unattended for the cats.",
        ],
        "caption": "SHUFFLE NEVER LANDS ON CH 98 OR 99",
    },
    {
        "id": "tasks",
        "title": "TODAY'S TASKS - CH 98",
        "duration": 40.0,
        "kind": "tasks",
        "lines": [
            "Your daily list from Lyra lives on CH 98.",
        ],
        "caption": "TUNE TO CH 98 TO CHECK ITEMS OFF",
    },
    {
        "id": "news",
        "title": "MATTFLIX NEWS",
        "duration": 35.0,
        "kind": "news",
        "lines": [
            "The latest from Lyra: outages, deadlines, and",
            "anything you asked to be kept posted on.",
        ],
        "caption": "NEWS ALSO SCROLLS ON CH 98",
    },
    {
        "id": "troubleshooting",
        "title": "TROUBLESHOOTING",
        "duration": 35.0,
        "kind": "text",
        "lines": [
            "Picture frozen? Press SPACE - you may be paused.",
            "",
            "Task list looks old? Tune to CH 98 and press R",
            "to refresh. Offline, MattFlix shows the last list",
            "it synced and keeps your check-offs safe locally.",
            "",
            "Text looks broken on an old console? Start with",
            "the --ascii option for plain ASCII graphics.",
            "",
            "Q quits and restores your terminal, always.",
        ],
        "caption": "PRESS R ON CH 98 TO REFRESH TASKS",
    },
    {
        "id": "previews",
        "title": "COMING UP ON MATTFLIX",
        "duration": 35.0,
        "kind": "previews",
        "lines": [
            "A quick tour of the entertainment lineup.",
        ],
        "caption": "SEVENTEEN CHANNELS OF CAT TELEVISION",
    },
    {
        "id": "coming-soon",
        "title": "COMING SOON",
        "duration": 30.0,
        "kind": "text",
        "lines": [
            "In development - not available yet:",
            "",
            "Bluetooth pairing for the Spotlight remote,",
            "remote battery level on screen, and the",
            "QuickLaunch triple-click gesture.",
            "",
            "Until they ship, the keyboard and your current",
            "remote setup work exactly as shown today.",
            "",
            "Thank you for watching MattFlix.",
        ],
        "caption": "COMING SOON - NOT YET AVAILABLE",
    },
]

TOTAL_DURATION = sum(float(seg["duration"]) for seg in SEGMENTS)


def segment_at(t: float) -> Tuple[Dict[str, Any], float]:
    """Return (segment, seconds_into_segment) for loop time ``t``."""
    pos = t % TOTAL_DURATION if TOTAL_DURATION > 0 else 0.0
    for seg in SEGMENTS:
        dur = float(seg["duration"])
        if pos < dur:
            return seg, pos
        pos -= dur
    return SEGMENTS[-1], float(SEGMENTS[-1]["duration"])


# ASCII Spotlight remote: three buttons, highlighted in turn.
REMOTE_ART: Tuple[str, ...] = (
    "   _______   ",
    "  /       \\  ",
    " |  [TOP]  | ",
    " |         | ",
    " |  [MID]  | ",
    " |         | ",
    " |  [BOT]  | ",
    "  \\_______/  ",
    "     | |     ",
)
REMOTE_BUTTON_ROWS = (2, 4, 6)  # rows of TOP / MID / BOT in REMOTE_ART
REMOTE_BUTTON_NAMES = ("TOP", "MIDDLE", "BOTTOM")


def draw_remote(frame: Frame, x: int, y: int, t: float) -> int:
    """Draw the remote with one button highlighted; return its index."""
    active = int(t // 3.0) % 3
    for i, line in enumerate(REMOTE_ART):
        style = INFO_WHITE
        if i in REMOTE_BUTTON_ROWS:
            btn = REMOTE_BUTTON_ROWS.index(i)
            style = INFO_HIGHLIGHT if btn == active else INFO_DIM
        frame.text(x, y + i, line, style)
    label = REMOTE_BUTTON_NAMES[active] + " BUTTON"
    frame.text(x, y + len(REMOTE_ART) + 1, label, INFO_GOLD, max_width=16)
    return active


PREVIEW_CHANNELS: Tuple[Tuple[str, str], ...] = (
    ("01", "Mouse Hunt"), ("02", "Fish Tank"), ("03", "Bird Watch"),
    ("04", "Bug Invasion"), ("05", "Space Cats"), ("06", "Christmas Fireplace"),
    ("07", "Laser Chase"), ("08", "Winter Wonderland"), ("09", "Cat City"),
    ("10", "Rainforest"), ("11", "Deep Sea"), ("12", "Farm Life"),
    ("13", "Mouse Maze"), ("14", "Haunted House"), ("15", "Dinosaur World"),
    ("16", "Duck Pond"), ("17", "MattFlix Arcade"),
    ("98", "Daily Tasks"), ("99", "Customer Information"),
)


class CustomerInfoChannel(BaseChannel):
    id = "info"
    number = NUMBER
    name = NAME
    tagline = TAGLINE

    def _init_scene(self) -> None:
        self._tasks_cache: Optional[Dict[str, Any]] = None
        self._tasks_loaded_segment = ""

    def _task_summary(self) -> List[str]:
        path = resolve_tasks_path()
        data = load_tasks(path)
        apply_state(data["tasks"], load_state(state_path_for(path)))
        tasks = data["tasks"]
        if not tasks:
            return [
                "No task list has arrived yet.",
                "",
                "Once Lyra's morning list syncs, today's items",
                "will be previewed right here.",
                "",
                "Tune to CH 98 any time to see the full list.",
            ]
        done = sum(1 for task in tasks if task["done"])
        lines = [f"{done} of {len(tasks)} done so far today.", ""]
        for task in tasks[:7]:
            box = "[x]" if task["done"] else "[ ]"
            lines.append(f"{box} {task['title']}")
        if len(tasks) > 7:
            lines.append(f"...and {len(tasks) - 7} more on CH 98.")
        return lines

    def _news_summary(self) -> List[str]:
        data = load_tasks(resolve_tasks_path())
        news = data.get("news", [])
        if not news:
            return [
                "No news is good news.",
                "",
                "When Lyra posts an outage update, a deadline,",
                "or anything you asked her to watch, it will",
                "appear here and scroll on CH 98.",
            ]
        lines: List[str] = []
        for item in news[:5]:
            marker = "! " if item["priority"] == "high" else "- "
            lines.append(marker + item["headline"])
            detail_bits = [b for b in (item["detail"], item["source"]) if b]
            if detail_bits:
                lines.append("    " + " - ".join(detail_bits))
            lines.append("")
        if len(news) > 5:
            lines.append(f"...and {len(news) - 5} more in the CH 98 ticker.")
        return lines

    def _draw_scene(self, frame: Frame) -> None:
        w, h = frame.w, frame.h
        t = self.time
        draw_info_background(frame, t)
        seg, into = segment_at(t)

        # Header band.
        frame.text_center(1, "MATTFLIX  CH 99  -  CUSTOMER INFORMATION NETWORK", INFO_GOLD)
        frame.hline(2, 1, w - 2, "=", INFO_GOLD)

        # Retro title card for the first three seconds of each segment.
        if into < 3.0 and h >= 14:
            card_w = min(w - 8, max(30, len(seg["title"]) + 10))
            card_x = (w - card_w) // 2
            card_y = max(4, h // 2 - 4)
            frame.box(card_x, card_y, card_w, 7, INFO_GOLD, double=True)
            frame.fill(card_x + 1, card_y + 1, card_w - 2, 5, " ", INFO_BG)
            frame.text_center(card_y + 2, "MATTFLIX PRESENTS", INFO_DIM)
            frame.text_center(card_y + 3, seg["title"][: max(0, w - 12)], INFO_GOLD)
            draw_ticker(frame, h - 3, "CH 98 DAILY TASKS  +++  CH 99 HELP AND INFORMATION  +++  "
                        "PRESS LEFT OR RIGHT FOR THE GUIDE", t)
            frame.text_center(h - 2, "THIS CHANNEL LOOPS - STAY TUNED", INFO_DIM)
            return

        show_presenter = w >= 56 and h >= 16
        text_x = 20 if show_presenter else 2
        if show_presenter:
            draw_whiskers(frame, 2, 5, t)
        frame.text(text_x, 4, seg["title"], INFO_GOLD, max_width=max(0, w - text_x - 2))
        frame.hline(5, text_x, w - 3, "-", INFO_DIM)

        kind = seg.get("kind", "text")
        if kind == "remote" and w >= 70:
            draw_remote(frame, w - 18, 7, t)
            lines = seg["lines"]
            text_w = max(10, w - text_x - 22)
        elif kind == "tasks":
            lines = list(seg["lines"]) + [""] + self._task_summary()
            text_w = max(10, w - text_x - 2)
        elif kind == "news":
            lines = list(seg["lines"]) + [""] + self._news_summary()
            text_w = max(10, w - text_x - 2)
        elif kind == "previews":
            # Rotating window over the lineup, six at a time.
            start = int(t // 4.0) % len(PREVIEW_CHANNELS)
            lines = list(seg["lines"]) + [""]
            for i in range(6):
                num, name = PREVIEW_CHANNELS[(start + i) % len(PREVIEW_CHANNELS)]
                lines.append(f"CH {num}  {name}")
            text_w = max(10, w - text_x - 2)
        else:
            lines = seg["lines"]
            text_w = max(10, w - text_x - 2)

        y = 7
        for line in lines:
            if y >= h - 5:
                break
            frame.text(text_x, y, line, INFO_WHITE, max_width=text_w)
            y += 1

        # Lower-third caption bar.
        caption = seg.get("caption", "")
        if caption and h >= 12:
            frame.fill(0, h - 5, w, 1, " ", INFO_HIGHLIGHT)
            frame.text_center(h - 5, caption[: max(0, w - 4)], INFO_HIGHLIGHT)

        # Segment progress dots.
        idx = SEGMENTS.index(seg)
        dots = " ".join("*" if i == idx else "." for i in range(len(SEGMENTS)))
        frame.text_center(h - 4, dots, INFO_DIM)

        draw_ticker(
            frame, h - 3,
            "CH 98 DAILY TASKS  +++  TYPE A CHANNEL NUMBER TO TUNE  +++  "
            "S FOR SHUFFLE  +++  SPACE TO PAUSE  +++  Q TO QUIT",
            t,
        )
        frame.text_center(h - 2, "MATTFLIX CUSTOMER INFORMATION - LOOPING ALL DAY", INFO_DIM)


def create(
    width: int,
    height: int,
    ascii_only: bool = False,
    rng: Optional[random.Random] = None,
    ui_visible: bool = True,
) -> CustomerInfoChannel:
    return CustomerInfoChannel(width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible)

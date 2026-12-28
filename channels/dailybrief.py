"""CH 97: Daily Briefing Broadcast.

A television-style morning briefing built from the private tasks.json and
weather.json files.  It rotates through four short segments (priorities,
appointments, weather and headlines) with two animated ASCII presenters and
readable speech bubbles.  Only verified data is shown; missing, malformed or
stale data produces an explicit label, never an invented value.
"""

from __future__ import annotations

import random
import textwrap
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple

from engine import INFO_BG, INFO_DIM, INFO_GOLD, INFO_HIGHLIGHT, INFO_WHITE, Frame
from channels.tasks import (
    apply_state,
    draw_info_background,
    draw_ticker,
    load_state,
    load_tasks,
    resolve_tasks_path,
    state_path_for,
)
import briefing
import insights

NAME = "Daily Briefing Broadcast"
NUMBER = 97
TAGLINE = "Mittens and Barometer Bea present today's priorities, appointments, weather and headlines."
ID = "dailybrief"
STATION = "BRF"

SEGMENTS: List[Dict[str, str]] = [
    {"id": "priorities", "title": "TODAY'S PRIORITIES"},
    {"id": "appointments", "title": "YOUR DAY"},
    {"id": "weather", "title": "WEATHER WATCH"},
    {"id": "headlines", "title": "THE HEADLINES"},
]
SEGMENT_SECONDS = 12.0
RELOAD_INTERVAL = 60.0
TOTAL_DURATION = SEGMENT_SECONDS * len(SEGMENTS)

# ---------------------------------------------------------------------------
# Original animated ASCII presenters
# ---------------------------------------------------------------------------

MORNING_OPEN = (
    r"   /\_/\   ",
    r"  ( o.o )  ",
    r"   > ^ <   ",
    r"  /|   |\  ",
    r" (_|   |_) ",
)
MORNING_BLINK = (
    r"   /\_/\   ",
    r"  ( -.- )  ",
    r"   > ^ <   ",
    r"  /|   |\  ",
    r" (_|   |_) ",
)
MORNING_TALK = (
    r"   /\_/\   ",
    r"  ( o.o )  ",
    r"   > o <   ",
    r"  /|   |\  ",
    r" (_|   |_) ",
)

WEATHER_OPEN = (
    r"   /\_/\   ",
    r"  ( o.o )  ",
    r"   > ^ <   ",
    r"  /|___|\  ",
    r" (_|   |_) ",
)
WEATHER_BLINK = (
    r"   /\_/\   ",
    r"  ( -.- )  ",
    r"   > ^ <   ",
    r"  /|___|\  ",
    r" (_|   |_) ",
)
WEATHER_TALK = (
    r"   /\_/\   ",
    r"  ( o.o )  ",
    r"   > o <   ",
    r"  /|___|\  ",
    r" (_|   |_) ",
)


def _lines(t: float, open_lines: Sequence[str], blink_lines: Sequence[str], talk_lines: Sequence[str]) -> Sequence[str]:
    phase = t % 4.0
    if phase < 0.18:
        return blink_lines
    if 1.0 <= phase < 2.2 and int(t * 6) % 2 == 0:
        return talk_lines
    return open_lines


def draw_morning_presenter(frame: Frame, x: int, y: int, t: float) -> None:
    """Animated morning host Mittens behind the briefing desk."""
    for i, line in enumerate(_lines(t, MORNING_OPEN, MORNING_BLINK, MORNING_TALK)):
        frame.text(x, y + i, line, INFO_WHITE)
    # A small desk and animated coffee steam.
    frame.text(x, y + 5, " /______\\ ", INFO_GOLD)
    frame.text(x + 12, y + 4, "c[_]" if int(t * 2) % 2 else "c{~}", INFO_GOLD)
    frame.text(x + 17, y + 3, "^" if int(t * 3) % 2 else " ", INFO_DIM)
    frame.text(x + 18, y + 2, "^" if int(t * 3 + 1) % 2 else " ", INFO_DIM)
    caption = "MITTENS"
    frame.text(x, y + 6, caption, INFO_GOLD, max_width=18)
    frame.text(x, y + 7, "MORNING HOST", INFO_DIM, max_width=18)


def draw_weather_presenter(frame: Frame, x: int, y: int, t: float) -> None:
    """Animated weather presenter Barometer Bea with moving weather icons."""
    for i, line in enumerate(_lines(t, WEATHER_OPEN, WEATHER_BLINK, WEATHER_TALK)):
        frame.text(x, y + i, line, INFO_WHITE)
    frame.text(x, y + 5, " /______\\ ", INFO_GOLD)
    # Weather map symbols: sun, drifting cloud, rain/snow, umbrella.
    spin = ("|", "/", "-", "\\")[int(t * 3) % 4]
    frame.text(x + 13, y + 1, f"  {spin}  ", INFO_GOLD)
    frame.text(x + 12, y + 2, "( o )", INFO_GOLD)
    frame.text(x + 13, y + 3, f"  {spin}  ", INFO_GOLD)
    cloud_x = x + 19 + (int(t * 2) % 2)
    frame.text(cloud_x, y + 2, " /\\_/\\ ", INFO_WHITE)
    drops = " " if int(t * 4) % 2 == 0 else "."
    frame.put(cloud_x + 2, y + 3, drops, INFO_DIM)
    frame.put(cloud_x + 5, y + 4, drops, INFO_DIM)
    frame.text(x, y + 6, "BAROMETER BEA", INFO_GOLD, max_width=18)
    frame.text(x, y + 7, "WEATHER DESK", INFO_DIM, max_width=18)


# ---------------------------------------------------------------------------
# Broadcast helpers
# ---------------------------------------------------------------------------


def segment_at(t: float) -> Tuple[Dict[str, str], float]:
    elapsed = max(0.0, float(t)) % TOTAL_DURATION
    index = int(elapsed // SEGMENT_SECONDS) % len(SEGMENTS)
    return SEGMENTS[index], elapsed - index * SEGMENT_SECONDS


def _wrap(text: str, width: int, limit: int = 6) -> List[str]:
    width = max(8, int(width))
    lines: List[str] = []
    for paragraph in str(text or "").splitlines() or [""]:
        wrapped = textwrap.wrap(paragraph, width=width) or [""]
        lines.extend(wrapped)
        if len(lines) >= limit:
            break
    return lines[:limit]


def draw_speech_bubble(
    frame: Frame,
    x: int,
    y: int,
    width: int,
    height: int,
    speaker: str,
    lines: Sequence[str],
    tail_x: Optional[int] = None,
) -> None:
    """Draw a readable, wrapped speech bubble with a small tail to the left."""
    if width < 10 or height < 3 or x < 0 or y < 0:
        return
    x = min(x, max(0, frame.w - width))
    y = min(y, max(0, frame.h - height))
    frame.box(x, y, width, height, INFO_GOLD, double=False)
    frame.fill(x + 1, y + 1, width - 2, height - 2, " ", INFO_BG)
    label = f" {speaker[: max(4, width - 4)]} "
    frame.text(x + 1, y, label, INFO_GOLD, max_width=max(0, width - 2))
    tail_char = "<" if frame.ascii_only else "◀"
    tail_y = y + 2 if height > 4 else y + 1
    if tail_x is not None and tail_x < x:
        for tx in range(tail_x, x):
            frame.put(tx, tail_y, tail_char, INFO_GOLD)
    inner_w = max(4, width - 4)
    max_lines = max(1, height - 2)
    wrapped: List[str] = []
    for line in lines:
        wrapped.extend(_wrap(str(line), inner_w, limit=max_lines))
        if len(wrapped) >= max_lines:
            break
    for i, line in enumerate(wrapped[:max_lines]):
        frame.text(x + 2, y + 1 + i, line, INFO_WHITE, max_width=inner_w)


def draw_briefing_preview(
    frame: Frame,
    px: int,
    py: int,
    width: int = 27,
    height: int = 5,
    t: float = 0.0,
    ascii_only: bool = False,
) -> None:
    """Small animated guide/menu preview; contains only fictional studio art."""
    width = max(12, int(width))
    height = max(4, int(height))
    frame.text(px, py, "CH 97 DAILY BRIEFING", INFO_GOLD, max_width=width)
    frame.text(px, py + 1, " /\\_/\\   ( o )  ", INFO_WHITE, max_width=width)
    frame.text(px, py + 2, "( o.o )   /|__|\\ ", INFO_GOLD, max_width=width)
    frame.text(px, py + 3, "> ^ <   MITTENS ", INFO_WHITE, max_width=width)
    if height > 4:
        spin = ("|", "/", "-", "\\")[int(t * 3) % 4]
        frame.text(px, py + 4, f"  {spin} WEATHER + NEWS  ", INFO_GOLD, max_width=width)


def _clock(dt: datetime) -> str:
    try:
        return dt.strftime("%I:%M %p").lstrip("0")
    except (ValueError, AttributeError):
        return ""


class DailyBriefingChannel:
    """CH 97 looping television-style daily briefing channel."""

    id = ID
    number = NUMBER
    name = NAME
    tagline = TAGLINE

    def __init__(
        self,
        width: int,
        height: int,
        ascii_only: bool = False,
        rng: Optional[random.Random] = None,
        ui_visible: bool = True,
    ) -> None:
        # BaseChannel-like init is intentionally simple; engine calls
        # update/draw/handle_key on channels.
        from channels.tasks import DailyTasksChannel  # avoid unused import cycles

        self.w = max(1, int(width))
        self.h = max(1, int(height))
        self.ascii_only = bool(ascii_only)
        self.rng = rng or random.Random()
        self.ui_visible = bool(ui_visible)
        self.time = 0.0
        self.now_override: Optional[datetime] = None
        self._since_reload = 0.0
        self.tasks_path = resolve_tasks_path()
        self.tasks_doc: Dict[str, Any] = {"status": "missing", "tasks": [], "news": [], "date": "", "generated_at": ""}
        self.news: List[Dict[str, Any]] = []
        self.insights: insights.InsightsSnapshot = insights.load_insights()
        self.appointments: List[Dict[str, Any]] = []
        self.weather: Dict[str, Any] = briefing.load_weather("/nonexistent/weather.json")
        self.privacy = False
        self.loaded_at: Optional[float] = None
        self.errors: List[str] = []
        self._reload()

    def _now(self) -> datetime:
        if self.now_override is None:
            return datetime.now(timezone.utc)
        if self.now_override.tzinfo is None:
            return self.now_override.replace(tzinfo=timezone.utc)
        return self.now_override

    def _reload(self) -> None:
        self.tasks_path = resolve_tasks_path()
        now = self._now()
        self.tasks_doc = load_tasks(self.tasks_path)
        state = load_state(state_path_for(self.tasks_path))
        apply_state(self.tasks_doc.get("tasks", []), state)
        # Read the private editorial snapshot atomically on each reload; any
        # missing/malformed controls fail closed to unpersonalized news.
        snapshot = insights.load_insights(now=now)
        self.insights = snapshot
        self.news = insights.select_news(
            list(self.tasks_doc.get("news", [])), snapshot=snapshot, now=now,
        )
        self.appointments = briefing.load_appointments(self.tasks_path, now=now)
        self.weather = briefing.load_weather(briefing.resolve_weather_path(self.tasks_path), now=now)
        self.privacy = briefing.privacy_enabled()
        self.loaded_at = time.time()
        self._since_reload = 0.0

    def update(self, dt: float) -> None:
        try:
            dt = max(0.0, float(dt))
        except (TypeError, ValueError):
            return
        self.time += dt
        self._since_reload += dt
        if self._since_reload >= RELOAD_INTERVAL:
            self._reload()

    def handle_key(self, key: int) -> bool:
        if key in (ord("r"), ord("R")):
            self._reload()
            return True
        return False

    # -- data-derived copy (never fabricated) ------------------------------

    @property
    def tasks(self) -> List[Dict[str, Any]]:
        return self.tasks_doc.get("tasks", [])

    def _next_appointment(self) -> Optional[Dict[str, Any]]:
        return self.appointments[0] if self.appointments else None

    def _bubble_lines(self, segment_id: str, now: datetime) -> List[str]:
        if segment_id == "priorities":
            if self.tasks:
                undone = sum(1 for t in self.tasks if not t["done"])
                done = len(self.tasks) - undone
                return [
                    "Good morning! Here are today's priorities.",
                    f"{done} done, {undone} still on the list.",
                    "Let's make today a good one.",
                ]
            return ["Good morning! There are no tasks on today's list.", "The cats approve of a clear day."]
        if segment_id == "appointments":
            reminder = briefing.active_reminder(self.appointments, now=now)
            if reminder is not None:
                return [
                    briefing.reminder_text(reminder, privacy=self.privacy, ascii_only=self.ascii_only),
                    "That is your departure reminder.",
                ]
            if self.appointments:
                return [
                    "Here is your next appointment.",
                    briefing.appointment_line(
                        self.appointments[0], privacy=self.privacy, now=now,
                        ascii_only=self.ascii_only, with_travel=False,
                    ),
                    "Travel details stay in the private briefing.",
                ]
            return ["Your calendar is clear today.", "No appointments are scheduled."]
        if segment_id == "weather":
            if self.weather and self.weather.get("valid"):
                lines = [briefing.weather_current_text(self.weather, ascii_only=self.ascii_only)]
                if self.weather.get("stale"):
                    lines.append(briefing.weather_stale_text(self.weather))
                lines.append("Here is the five-day outlook.")
                return lines
            return ["No verified weather data is available right now.", "Weather unavailable."]
        # headlines
        if self.news:
            return [
                "Here are today's headlines.",
                "Sourced reporting appears in the panel below.",
                "No profile details are shown on this broadcast.",
            ]
        return ["No fresh headlines are available right now.", "News unavailable."]

    def _ticker_text(self, now: Optional[datetime] = None) -> str:
        now_dt = now or self._now()
        bits: List[str] = []
        date = self.tasks_doc.get("date") or now_dt.strftime("%A, %B %d, %Y")
        bits.append(date)
        reminder = briefing.active_reminder(self.appointments, now=now_dt)
        if reminder is not None:
            bits.append(briefing.reminder_text(reminder, privacy=self.privacy, ascii_only=self.ascii_only))
        elif self.appointments:
            bits.append("NEXT: " + briefing.appointment_line(
                self.appointments[0], privacy=self.privacy, now=now_dt,
                ascii_only=self.ascii_only, with_travel=False,
            ))
        else:
            bits.append("No appointments today")
        bits.append(briefing.weather_ticker_text(self.weather, now=now_dt, ascii_only=self.ascii_only))
        for item in self.news[:2]:
            bits.append(item["headline"])
        if not self.news:
            bits.append("News unavailable")
        return "  +++  ".join(b for b in bits if b)

    # -- panels -------------------------------------------------------------

    def _draw_priorities(self, frame: Frame, x: int, y: int, width: int, height: int) -> None:
        frame.text(x, y, "TODAY'S PRIORITIES", INFO_GOLD, max_width=width)
        if not self.tasks:
            frame.text(x, y + 2, "No tasks on today's list.", INFO_WHITE, max_width=width)
            return
        rows = max(1, min(height - 1, 8))
        for i, task in enumerate(self.tasks[:rows]):
            box = "[x]" if task["done"] else "[ ]"
            style = INFO_DIM if task["done"] else INFO_WHITE
            suffix = ""
            if task.get("due"):
                suffix = f" ({task['due']})"
            if task.get("priority") in ("high", "urgent"):
                suffix += " !"
            line = f"{box} {task['title']}{suffix}"
            frame.text(x, y + 1 + i, line, style, max_width=width)
        if len(self.tasks) > rows:
            frame.text(x, y + 1 + rows, f"+{len(self.tasks) - rows} more on CH 98", INFO_DIM, max_width=width)

    def _draw_appointments(self, frame: Frame, x: int, y: int, width: int, height: int, now: datetime) -> None:
        frame.text(x, y, "UPCOMING APPOINTMENTS", INFO_GOLD, max_width=width)
        if not self.appointments:
            frame.text(x, y + 2, "No appointments today.", INFO_WHITE, max_width=width)
            frame.text(x, y + 3, "Travel and departure reminders are unavailable.", INFO_DIM, max_width=width)
            return
        row = y + 2
        bottom = y + height
        for appt in self.appointments[:3]:
            if row >= bottom:
                break
            title = briefing.display_title(appt, privacy=self.privacy)
            location = briefing.display_location(appt, privacy=self.privacy)
            line = f"{_clock(appt['start'])}  {title}"
            if location:
                line += f" @ {location}"
            frame.text(x, row, line, INFO_WHITE, max_width=width)
            row += 1
            if row >= bottom:
                break
            travel = briefing.travel_status(appt, now=now, ascii_only=self.ascii_only)
            unavailable = travel in (
                "travel estimate unavailable", "address unverified - no travel estimate",
                "address unverified · no travel estimate", "no travel needed",
            )
            style = INFO_DIM if unavailable else INFO_WHITE
            frame.text(x, row, "  " + travel, style, max_width=max(0, width - 2))
            row += 1
            if appt.get("travel") and row < bottom:
                stamp = briefing.travel_route_stamp(appt["travel"], now=now, ascii_only=self.ascii_only)
                frame.text(x + 2, row, stamp, INFO_DIM, max_width=max(0, width - 2))
                row += 1
        reminder = briefing.active_reminder(self.appointments, now=now)
        if reminder is not None and row < bottom:
            frame.text(x, row + 1, briefing.reminder_text(reminder, privacy=self.privacy, ascii_only=self.ascii_only), INFO_GOLD, max_width=width)

    def _draw_weather(self, frame: Frame, x: int, y: int, width: int, height: int, now: datetime) -> None:
        frame.text(x, y, "5-DAY FORECAST", INFO_GOLD, max_width=width)
        weather = self.weather
        if not weather or not weather.get("valid"):
            frame.text(x, y + 2, "WEATHER UNAVAILABLE", INFO_GOLD, max_width=width)
            frame.text(x, y + 3, "No verified forecast data is available.", INFO_WHITE, max_width=width)
            frame.text(x, y + 4, "Check the private weather.json source.", INFO_DIM, max_width=width)
            return
        row = y + 1
        frame.text(x, row, briefing.weather_current_text(weather, ascii_only=self.ascii_only), INFO_WHITE, max_width=width)
        row += 1
        days = briefing.weather_days(weather)
        bottom = y + height
        for day in days[:5]:
            if row >= bottom:
                break
            label = day.get("label") or day.get("date") or "Day"
            line = f"{label:<9} hi {day['high_f']} / lo {day['low_f']}"
            if day.get("precip_chance_pct") is not None:
                line += f"  {day['precip_chance_pct']}% precip"
            if day.get("summary"):
                line += f"  {day['summary']}"
            frame.text(x, row, line, INFO_WHITE, max_width=width)
            row += 1
        # Always make the five-day scope explicit; do not invent missing days.
        if len(days) < 5 and row < bottom:
            missing = 5 - len(days)
            frame.text(x, row, f"Outlook unavailable for {missing} more day(s).", INFO_DIM, max_width=width)
            row += 1
        if weather.get("stale") and row < bottom:
            frame.text(x, row, briefing.weather_stale_text(weather), INFO_GOLD, max_width=width)
            row += 1
        for alert in weather.get("alerts", [])[:2]:
            if row >= bottom:
                break
            frame.text(x, row, "ALERT: " + alert["headline"], INFO_GOLD, max_width=width)
            row += 1
        if weather.get("zone_label") and row < bottom:
            frame.text(x, row, "Zone: " + weather["zone_label"], INFO_DIM, max_width=width)

    def _published_label(self, item: Dict[str, Any]) -> str:
        raw = item.get("published_at") or item.get("ts") or ""
        if not raw:
            return ""
        try:
            parsed = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        except ValueError:
            return ""
        return "published " + parsed.strftime("%I:%M %p").lstrip("0")

    def _draw_headlines(self, frame: Frame, x: int, y: int, width: int, height: int) -> None:
        frame.text(x, y, "HEADLINES - SOURCED REPORTING", INFO_GOLD, max_width=width)
        if not self.news:
            frame.text(x, y + 2, "NO FRESH HEADLINES AVAILABLE", INFO_GOLD, max_width=width)
            frame.text(x, y + 3, "News unavailable - showing no invented stories.", INFO_WHITE, max_width=width)
            return
        bottom = y + height
        row = y + 1
        for item in self.news[:6]:
            if row >= bottom:
                break
            marker = "!" if item.get("priority") == "high" else "-"
            source = f"  [{item['source']}]" if item.get("source") else ""
            line = f"{marker} {item['headline']}{source}"
            style = INFO_WHITE if item.get("priority") == "high" else INFO_DIM
            frame.text(x, row, line, style, max_width=width)
            row += 1
            if row >= bottom:
                break
            meta_bits = [b for b in (
                item.get("source", ""),
                self._published_label(item),
                item.get("detail", ""),
            ) if b]
            if meta_bits:
                frame.text(x + 2, row, "  ·  ".join(meta_bits) if not frame.ascii_only else "  |  ".join(meta_bits),
                           INFO_DIM, max_width=max(0, width - 2))
                row += 1

    # -- drawing ------------------------------------------------------------

    def _draw_scene(self, frame: Frame) -> None:
        w, h = frame.w, frame.h
        t = self.time
        now = self._now()
        draw_info_background(frame, t)
        compact = h < 24 or w < 72
        frame.fill(0, 1, w, 1, " ", INFO_BG)
        frame.text_center(1, "MATTFLIX  CH 97  -  DAILY BRIEFING BROADCAST", INFO_GOLD)
        segment, into = segment_at(t)
        seg_index = SEGMENTS.index(segment)
        dots = " ".join("*" if i == seg_index else "." for i in range(len(SEGMENTS)))
        date = self.tasks_doc.get("date") or now.strftime("%A, %B %d, %Y")
        sub = f"{date}    {segment['title']}    {dots}"
        frame.text_center(2, sub[: max(0, w - 2)], INFO_WHITE)
        frame.hline(3, 1, w - 2, "=", INFO_GOLD)

        # Bottom rows: optional reminder/alert lower-third, ticker, footer.
        reminder = briefing.active_reminder(self.appointments, now=now)
        lower_y = h - 4
        if reminder is not None and reminder["level"] in ("lower_third", "banner"):
            fill = True
            frame.fill(0, lower_y, w, 1, " ", INFO_HIGHLIGHT)
            frame.text_center(lower_y, briefing.reminder_text(
                reminder, privacy=self.privacy, ascii_only=frame.ascii_only,
            )[: max(0, w - 4)], INFO_HIGHLIGHT)
        elif self.weather and self.weather.get("valid") and self.weather.get("alerts"):
            frame.fill(0, lower_y, w, 1, " ", INFO_BG)
            frame.text_center(lower_y, "WEATHER ALERT: " + self.weather["alerts"][0]["headline"][: max(0, w - 20)], INFO_GOLD)
        draw_ticker(frame, h - 3, self._ticker_text(now), t)
        footer = "CH 97 DAILY BRIEFING  |  R REFRESH  |  98 DASHBOARD  |  99 HELP  |  Q QUIT"
        frame.text_center(h - 2, footer[: max(0, w - 2)], INFO_DIM)

        top = 5
        bottom = h - 5  # exclusive content bottom
        if compact:
            # Keep the broadcast readable on smaller terminals.
            presenter_h = 8
            if w >= 40:
                if segment["id"] == "weather":
                    draw_weather_presenter(frame, 2, top, t)
                else:
                    draw_morning_presenter(frame, 2, top, t)
                bx = 22
            else:
                bx = 2
            bw = max(12, w - bx - 2)
            bubble_lines = self._bubble_lines(segment["id"], now)
            draw_speech_bubble(frame, bx, top, bw, max(4, min(7, bottom - top - presenter_h)), "MITTENS" if segment["id"] != "weather" else "BAROMETER BEA", bubble_lines, tail_x=bx - 2 if bx > 2 else None)
            detail_y = top + max(5, min(7, bottom - top - presenter_h)) + 1
            detail_h = max(1, bottom - detail_y)
            if detail_h >= 1:
                if segment["id"] == "priorities":
                    self._draw_priorities(frame, 2, detail_y, w - 4, detail_h)
                elif segment["id"] == "appointments":
                    self._draw_appointments(frame, 2, detail_y, w - 4, detail_h, now)
                elif segment["id"] == "weather":
                    self._draw_weather(frame, 2, detail_y, w - 4, detail_h, now)
                else:
                    self._draw_headlines(frame, 2, detail_y, w - 4, detail_h)
            return

        left_w = 24
        bubble_x = left_w + 2
        bubble_w = max(20, w - bubble_x - 2)
        bubble_h = 9
        frame.fill(0, top, w, 1, " ", INFO_BG)
        frame.text(2, top, segment["title"], INFO_GOLD, max_width=left_w)
        if segment["id"] == "weather":
            draw_weather_presenter(frame, 3, top + 2, t)
            speaker = "BAROMETER BEA"
        else:
            draw_morning_presenter(frame, 3, top + 2, t)
            speaker = "MITTENS"
        bubble_lines = self._bubble_lines(segment["id"], now)
        draw_speech_bubble(frame, bubble_x, top + 1, bubble_w, bubble_h, speaker, bubble_lines, tail_x=left_w)
        detail_y = top + bubble_h + 2
        detail_h = max(1, bottom - detail_y)
        if segment["id"] == "priorities":
            self._draw_priorities(frame, 2, detail_y, w - 4, detail_h)
        elif segment["id"] == "appointments":
            self._draw_appointments(frame, 2, detail_y, w - 4, detail_h, now)
        elif segment["id"] == "weather":
            self._draw_weather(frame, 2, detail_y, w - 4, detail_h, now)
        else:
            self._draw_headlines(frame, 2, detail_y, w - 4, detail_h)

    def draw(self, frame: Frame) -> None:
        self._draw_scene(frame)

    def resize(self, width: int, height: int) -> None:
        self.w = max(1, int(width))
        self.h = max(1, int(height))


def create(
    width: int,
    height: int,
    ascii_only: bool = False,
    rng: Optional[random.Random] = None,
    ui_visible: bool = True,
) -> DailyBriefingChannel:
    return DailyBriefingChannel(width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible)

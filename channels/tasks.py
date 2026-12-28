"""CH 98: Daily Tasks, presented by Mr. Whiskers.

Reads ``tasks.json`` from a private companion git repository (never from the
public MattFlix repo: the list is personal).  Lyra commits a fresh list each
morning; this channel pulls it, lets the viewer check items off with the
remote/keyboard, writes ``tasks-state.json`` next to it, and pushes the state
back so Lyra can close the loop.

Everything degrades gracefully: no file, a malformed file, no git, no
network, or a failed push all leave a friendly screen and a working local
cache.  Git work happens on a background thread with a timeout and never
blocks or crashes the UI.
"""

from __future__ import annotations

import curses
import json
import os
import random
import subprocess
import threading
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import briefing
import insights
from engine import (
    BaseChannel,
    Frame,
    INFO_BG,
    INFO_DIM,
    INFO_GOLD,
    INFO_HIGHLIGHT,
    INFO_WHITE,
)

NAME = "Interactive Daily Dashboard"
NUMBER = 98
TAGLINE = "Tasks, appointments, travel, weather and news in one interactive dashboard."

DEFAULT_REPO_DIR = os.path.join("~", ".local", "share", "catflix-tasks")
GIT_TIMEOUT = 20.0
PULL_INTERVAL = 3600.0  # hourly refresh while the channel is open

# ---------------------------------------------------------------------------
# Mr. Whiskers, the feline customer-service presenter (shared with CH 99)
# ---------------------------------------------------------------------------

WHISKERS_OPEN = (
    r"   /\_/\   ",
    r"  ( o.o )  ",
    r"   > ^ <   ",
    r"  /|   |\  ",
    r" (_|   |_) ",
)
WHISKERS_BLINK = (
    r"   /\_/\   ",
    r"  ( -.- )  ",
    r"   > ^ <   ",
    r"  /|   |\  ",
    r" (_|   |_) ",
)
WHISKERS_TALK = (
    r"   /\_/\   ",
    r"  ( o.o )  ",
    r"   > o <   ",
    r"  /|   |\  ",
    r" (_|   |_) ",
)


def whiskers_lines(t: float) -> Tuple[str, ...]:
    """Animated presenter: blinks, and 'talks' in short bursts."""
    phase = t % 4.0
    if phase < 0.18:
        return WHISKERS_BLINK
    if 1.0 <= phase < 2.2 and int(t * 6) % 2 == 0:
        return WHISKERS_TALK
    return WHISKERS_OPEN


def draw_whiskers(frame: Frame, x: int, y: int, t: float, caption: str = "MR. WHISKERS") -> None:
    for i, line in enumerate(whiskers_lines(t)):
        frame.text(x, y + i, line, INFO_WHITE)
    # Tail wag.
    wag = "~" if int(t * 2) % 2 == 0 else "-"
    frame.text(x + 10, y + 4, wag + "~", INFO_GOLD)
    if caption:
        frame.text(x, y + 6, caption, INFO_GOLD, max_width=16)
        frame.text(x, y + 7, "CUSTOMER CARE", INFO_DIM, max_width=16)


def draw_info_background(frame: Frame, t: float) -> None:
    """True-black field with a slow sparkle drift, early-2000s info-channel style."""
    frame.bg_style = INFO_BG
    frame.fill(0, 0, frame.w, frame.h, " ", INFO_BG)
    count = max(6, min(60, (frame.w * frame.h) // 55))
    for i in range(count):
        x = (i * 37 + 11) % max(1, frame.w)
        y = (i * 17 + 5) % max(1, frame.h)
        if (int(t * 0.8) + i) % 5 != 0:
            frame.put(x, y, "·", INFO_DIM)


def draw_ticker(frame: Frame, y: int, text: str, t: float, style: int = INFO_GOLD) -> None:
    """Scrolling announcement ticker along one row."""
    if y < 0 or y >= frame.h or frame.w < 4:
        return
    frame.fill(0, y, frame.w, 1, " ", INFO_BG)
    msg = "  +++  " + text.strip() + "  "
    if not msg.strip("+ "):
        return
    offset = int(t * 6) % len(msg)
    doubled = msg + msg
    frame.text(0, y, doubled[offset:offset + frame.w], style, max_width=frame.w)


# ---------------------------------------------------------------------------
# tasks.json / tasks-state.json data layer
# ---------------------------------------------------------------------------


def resolve_tasks_path(env: Optional[Dict[str, str]] = None) -> str:
    """Locate tasks.json: explicit file, private repo, config dir, then cwd."""
    env = os.environ if env is None else env
    explicit = env.get("CATFLIX_TASKS_FILE", "").strip()
    if explicit:
        return os.path.expanduser(explicit)
    repo = env.get("CATFLIX_TASKS_REPO", "").strip() or DEFAULT_REPO_DIR
    repo_tasks = os.path.join(os.path.expanduser(repo), "tasks.json")
    if os.path.isfile(repo_tasks) or os.path.isdir(os.path.expanduser(repo)):
        return repo_tasks
    config_tasks = os.path.expanduser(os.path.join("~", ".config", "catflix", "tasks.json"))
    if os.path.isfile(config_tasks):
        return config_tasks
    if os.path.isfile("tasks.json"):
        return os.path.abspath("tasks.json")
    # Nothing exists yet: report the canonical private-repo location so the
    # setup screen can tell the viewer exactly where the file belongs.
    return repo_tasks


def state_path_for(tasks_path: str) -> str:
    return os.path.join(os.path.dirname(os.path.abspath(tasks_path)), "tasks-state.json")


def _normalise_task(raw: Any, index: int) -> Optional[Dict[str, Any]]:
    if not isinstance(raw, dict):
        return None
    title = str(raw.get("title", "")).strip()
    if not title:
        return None
    task_id = str(raw.get("id", "")).strip() or f"task-{index + 1}"
    return {
        "id": task_id,
        "title": title,
        "detail": str(raw.get("detail", "")).strip(),
        "due": str(raw.get("due", "")).strip(),
        "priority": str(raw.get("priority", "")).strip().lower(),
        "done": bool(raw.get("done", False)),
    }


def _parse_iso(value: str) -> Optional[datetime]:
    """Parse an ISO date/datetime; return None when unparseable."""
    text = value.strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _normalise_news(raw: Any, index: int) -> Optional[Dict[str, Any]]:
    """Normalise one news entry; malformed entries are skipped, never fatal."""
    if not isinstance(raw, dict):
        return None
    headline = str(raw.get("headline", "")).strip()
    if not headline:
        return None
    priority = str(raw.get("priority", "normal")).strip().lower()
    if priority not in ("high", "normal"):
        priority = "normal"
    return {
        "id": str(raw.get("id", "")).strip() or f"news-{index + 1}",
        "headline": headline,
        "detail": str(raw.get("detail", "")).strip(),
        "source": str(raw.get("source", "")).strip(),
        "ts": str(raw.get("ts", "")).strip(),
        "priority": priority,
        "expires": str(raw.get("expires", "")).strip(),
        # Public provenance fields used by the local insights reader when the
        # private editorial controls are present. Legacy entries may omit them.
        "url": str(raw.get("url", "")).strip(),
        "published_at": str(raw.get("published_at", "")).strip(),
        "primary": raw.get("primary") is True,
        "corroborated": raw.get("corroborated") is True,
    }


def active_news(news: List[Dict[str, Any]], now: Optional[datetime] = None) -> List[Dict[str, Any]]:
    """Unexpired news, high priority first, then newest first.

    An ``expires`` date (YYYY-MM-DD) keeps the item through the end of that
    day; a full ISO datetime expires at that moment.  Unparseable expiry
    values are ignored (item stays).  Items without a parseable ``ts`` sort
    after dated items within their priority band.
    """
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    kept = []
    for item in news:
        expires_raw = item.get("expires", "")
        expires = _parse_iso(expires_raw)
        if expires is not None:
            # Date-only expiry: visible through that whole day.
            if len(expires_raw.strip()) == 10:
                if now.date() > expires.date():
                    continue
            elif now >= expires:
                continue
        kept.append(item)

    def sort_key(item: Dict[str, Any]):
        ts = _parse_iso(item.get("ts", ""))
        return (
            0 if item.get("priority") == "high" else 1,
            0 if ts is not None else 1,
            -(ts.timestamp() if ts is not None else 0.0),
        )

    return sorted(kept, key=sort_key)


def load_tasks(tasks_path: str) -> Dict[str, Any]:
    """Load and normalise tasks.json.  Never raises.

    Returns a dict with ``status`` in {ok, empty, missing, malformed},
    ``tasks``, ``date``, ``generated_at``, ``tomorrow`` (preview titles) and
    ``news`` (normalised, unexpired, high-priority-first headlines; the
    optional ``news`` array may be absent for backward compatibility).
    """
    result: Dict[str, Any] = {
        "status": "missing", "tasks": [], "date": "", "generated_at": "",
        "tomorrow": [], "news": [], "error": "",
    }
    try:
        with open(tasks_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        return result
    except (OSError, ValueError) as exc:
        result["status"] = "malformed"
        result["error"] = str(exc)
        return result
    if isinstance(data, list):  # tolerate a bare list of tasks
        data = {"tasks": data}
    if not isinstance(data, dict):
        result["status"] = "malformed"
        result["error"] = "top level is not an object"
        return result
    tasks = []
    for i, raw in enumerate(data.get("tasks") or []):
        task = _normalise_task(raw, i)
        if task is not None:
            tasks.append(task)
    tomorrow = []
    for raw in data.get("tomorrow") or []:
        if isinstance(raw, dict):
            title = str(raw.get("title", "")).strip()
        else:
            title = str(raw).strip()
        if title:
            tomorrow.append(title)
    news = []
    raw_news = data.get("news")
    if isinstance(raw_news, list):
        for i, raw in enumerate(raw_news):
            item = _normalise_news(raw, i)
            if item is not None:
                news.append(item)
    result.update(
        status="ok" if tasks else "empty",
        tasks=tasks,
        date=str(data.get("date", "")).strip(),
        generated_at=str(data.get("generated_at", "")).strip(),
        tomorrow=tomorrow,
        news=active_news(news),
    )
    return result


def load_state(state_path: str) -> Dict[str, Dict[str, str]]:
    """Load check-off state: {"checked": {id: iso}, "unchecked": {id: iso}}."""
    try:
        with open(state_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return {"checked": {}, "unchecked": {}}
    if not isinstance(data, dict):
        return {"checked": {}, "unchecked": {}}
    out: Dict[str, Dict[str, str]] = {"checked": {}, "unchecked": {}}
    for bucket in out:
        raw = data.get(bucket)
        if isinstance(raw, dict):
            out[bucket] = {str(k): str(v) for k, v in raw.items()}
    return out


def save_state(state_path: str, state: Dict[str, Dict[str, str]]) -> bool:
    """Atomically write tasks-state.json.  Returns success, never raises."""
    payload = {
        "version": 1,
        "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "checked": state.get("checked", {}),
        "unchecked": state.get("unchecked", {}),
    }
    tmp = state_path + ".tmp"
    try:
        os.makedirs(os.path.dirname(os.path.abspath(state_path)), exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, sort_keys=True)
            fh.write("\n")
        os.replace(tmp, state_path)
        return True
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        return False


def apply_state(tasks: List[Dict[str, Any]], state: Dict[str, Dict[str, str]]) -> None:
    """Merge local check-offs over the file's done flags (state wins)."""
    for task in tasks:
        if task["id"] in state["checked"]:
            task["done"] = True
        elif task["id"] in state["unchecked"]:
            task["done"] = False


# ---------------------------------------------------------------------------
# Git sync (background, best-effort, never blocks the UI)
# ---------------------------------------------------------------------------


class GitSync:
    """Pull tasks / push check-off state in the private tasks repository."""

    def __init__(self, tasks_path: str, enabled: Optional[bool] = None) -> None:
        self.tasks_path = os.path.abspath(tasks_path)
        self.repo_dir = os.path.dirname(self.tasks_path)
        if enabled is None:
            enabled = os.environ.get("CATFLIX_TASKS_NO_GIT", "") != "1"
        self.enabled = bool(enabled) and os.path.isdir(os.path.join(self.repo_dir, ".git"))
        self.last_pull_ok: Optional[float] = None
        self.last_push_ok: Optional[float] = None
        self.last_error = ""
        self.pending_push = False
        self._lock = threading.Lock()
        self._busy = False

    def _git(self, *args: str) -> Tuple[int, str]:
        env = dict(os.environ)
        env["GIT_TERMINAL_PROMPT"] = "0"
        try:
            proc = subprocess.run(
                ["git", "-C", self.repo_dir, *args],
                capture_output=True, text=True, timeout=GIT_TIMEOUT, env=env,
            )
            return proc.returncode, (proc.stdout + proc.stderr).strip()
        except (OSError, subprocess.TimeoutExpired) as exc:
            return 1, str(exc)

    def _run_async(self, work, kind: str = "") -> bool:
        if not self.enabled:
            return False
        with self._lock:
            if self._busy:
                return False
            self._busy = True

        def runner() -> None:
            try:
                work()
            except Exception as exc:  # sync must never take the TV down
                self.last_error = str(exc)
            finally:
                with self._lock:
                    self._busy = False
                # A check-off during a pull queues its push here instead of
                # being dropped; a failed push itself does not retry-loop.
                if kind != "push" and self.pending_push:
                    self.push_state_async()

        threading.Thread(target=runner, daemon=True, name="catflix-tasks-git").start()
        return True

    def pull_async(self, on_done=None) -> bool:
        def work() -> None:
            code, out = self._git("pull", "--ff-only", "--quiet")
            if code == 0:
                self.last_pull_ok = time.time()
                self.last_error = ""
            else:
                self.last_error = out.splitlines()[-1] if out else "git pull failed"
            if on_done is not None:
                on_done(code == 0)

        return self._run_async(work, kind="pull")

    def push_state_async(self) -> bool:
        """Commit + push tasks-state.json; keep pending flag on failure."""
        self.pending_push = True

        def work() -> None:
            state_file = os.path.basename(state_path_for(self.tasks_path))
            code, out = self._git("add", "--", state_file)
            if code != 0:
                self.last_error = out.splitlines()[-1] if out else "git add failed"
                return
            code, _ = self._git("diff", "--cached", "--quiet")
            if code != 0:  # staged changes exist
                stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
                code, out = self._git("commit", "--quiet", "-m", f"MattFlix check-offs {stamp}")
                if code != 0:
                    self.last_error = out.splitlines()[-1] if out else "git commit failed"
                    return
            code, out = self._git("push", "--quiet")
            if code == 0:
                self.last_push_ok = time.time()
                self.pending_push = False
                self.last_error = ""
            else:
                self.last_error = out.splitlines()[-1] if out else "git push failed"

        return self._run_async(work, kind="push")


# ---------------------------------------------------------------------------
# The channel
# ---------------------------------------------------------------------------


class DailyTasksChannel(BaseChannel):
    id = "tasks"
    number = NUMBER
    name = NAME
    tagline = TAGLINE

    def _init_scene(self) -> None:
        self.now_override: Optional[datetime] = None
        self.tasks_path = resolve_tasks_path()
        self.state_path = state_path_for(self.tasks_path)
        self.sync = GitSync(self.tasks_path)
        self.data: Dict[str, Any] = {"status": "missing", "tasks": [], "tomorrow": [], "news": []}
        self.insights: insights.InsightsSnapshot = insights.load_insights()
        self.appointments: List[Dict[str, Any]] = []
        self.weather: Dict[str, Any] = briefing.load_weather("/nonexistent/weather.json")
        self.privacy = False
        self.state = load_state(self.state_path)
        self.selected = 0
        self.scroll = 0
        self.stamp_timer = 0.0
        self.stamp_index = -1
        self.loaded_at: Optional[float] = None
        self._since_pull = 0.0
        self._reload()
        # Fresh list on channel open; reload when the pull lands.
        self.sync.pull_async(on_done=lambda ok: self._reload() if ok else None)

    # -- data ---------------------------------------------------------------

    def _now(self) -> datetime:
        if self.now_override is None:
            return datetime.now(timezone.utc)
        if self.now_override.tzinfo is None:
            return self.now_override.replace(tzinfo=timezone.utc)
        return self.now_override

    def _reload(self) -> None:
        self.data = load_tasks(self.tasks_path)
        self.state = load_state(self.state_path)
        apply_state(self.data["tasks"], self.state)
        now = self._now()
        snapshot = insights.load_insights(now=now)
        self.insights = snapshot
        if self.data.get("news"):
            self.data["news"] = insights.select_news(
                list(self.data["news"]), snapshot=snapshot, now=now,
            )
        self.appointments = briefing.load_appointments(self.tasks_path, now=now)
        self.weather = briefing.load_weather(
            briefing.resolve_weather_path(self.tasks_path), now=now
        )
        self.privacy = briefing.privacy_enabled()
        self.loaded_at = time.time()
        if self.data["tasks"]:
            self.selected = max(0, min(self.selected, len(self.data["tasks"]) - 1))
        else:
            self.selected = 0

    @property
    def tasks(self) -> List[Dict[str, Any]]:
        return self.data.get("tasks", [])

    @property
    def news(self) -> List[Dict[str, Any]]:
        return self.data.get("news", [])

    def done_count(self) -> int:
        return sum(1 for task in self.tasks if task["done"])

    def toggle_selected(self) -> bool:
        """Check/uncheck the highlighted task; persist + push state."""
        if not self.tasks:
            return False
        task = self.tasks[self.selected]
        task["done"] = not task["done"]
        stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        if task["done"]:
            self.state["checked"][task["id"]] = stamp
            self.state["unchecked"].pop(task["id"], None)
            self.stamp_timer = 1.2
            self.stamp_index = self.selected
        else:
            self.state["unchecked"][task["id"]] = stamp
            self.state["checked"].pop(task["id"], None)
        save_state(self.state_path, self.state)
        self.sync.push_state_async()
        return True

    def refresh(self) -> None:
        """'R' key: pull now (and retry a pending push), reload on success."""
        if self.sync.pending_push:
            self.sync.push_state_async()
        started = self.sync.pull_async(on_done=lambda ok: self._reload() if ok else None)
        if not started:
            self._reload()

    # -- input --------------------------------------------------------------

    def handle_key(self, key: int) -> bool:
        if key in (curses.KEY_UP, ord("k"), ord("K")):
            if self.tasks:
                self.selected = (self.selected - 1) % len(self.tasks)
            return True
        if key in (curses.KEY_DOWN, ord("j"), ord("J")):
            if self.tasks:
                self.selected = (self.selected + 1) % len(self.tasks)
            return True
        if key in (10, 13, curses.KEY_ENTER, ord(" ")):
            return self.toggle_selected()
        if key in (ord("r"), ord("R")):
            self.refresh()
            return True
        return False

    # -- time ---------------------------------------------------------------

    def _update_scene(self, dt: float) -> None:
        if self.stamp_timer > 0:
            self.stamp_timer = max(0.0, self.stamp_timer - dt)
        self._since_pull += dt
        if self._since_pull >= PULL_INTERVAL:
            self._since_pull = 0.0
            self.sync.pull_async(on_done=lambda ok: self._reload() if ok else None)

    # -- drawing ------------------------------------------------------------

    def _ticker_text(self) -> str:
        bits = []
        now = self._now()
        date = self.data.get("date") or datetime.now().strftime("%A, %B %d, %Y")
        bits.append(date)
        reminder = briefing.active_reminder(self.appointments, now=now)
        if reminder is not None:
            bits.append(briefing.reminder_text(reminder, privacy=self.privacy, ascii_only=self.ascii_only))
        elif self.appointments:
            bits.append("NEXT: " + briefing.appointment_line(
                self.appointments[0], privacy=self.privacy, now=now,
                ascii_only=self.ascii_only, with_travel=False,
            ))
        else:
            bits.append("No appointments today")
        weather_bits = briefing.weather_ticker_text(self.weather, now=now, ascii_only=self.ascii_only)
        if weather_bits:
            bits.append(weather_bits)
        if self.tasks:
            bits.append(f"{self.done_count()} of {len(self.tasks)} tasks done")
        # News interleaved after the task count, high priority first (the
        # loader already sorted); cap so the ticker stays readable.
        for item in self.news[:5]:
            label = "NEWS" if item["priority"] == "high" else "News"
            bits.append(f"{label}: {item['headline']}")
        if len(self.news) > 5:
            bits.append(f"+{len(self.news) - 5} more headlines on CH 99")
        tomorrow = self.data.get("tomorrow") or []
        if tomorrow:
            bits.append("Tomorrow: " + "; ".join(tomorrow[:4]))
        if self.sync.pending_push:
            bits.append("check-offs saved locally, sync pending")
        elif self.sync.last_error:
            bits.append("offline mode: showing last synced list")
        bits.append("CH 99 for help and information")
        return "  +++  ".join(bits)

    def _draw_setup(self, frame: Frame) -> None:
        w, h = frame.w, frame.h
        lines: List[Tuple[str, int]] = []
        if self.data["status"] == "malformed":
            lines = [
                ("OH NO - THE TASK LIST NEEDS A FIX", INFO_GOLD),
                ("", INFO_WHITE),
                ("Mr. Whiskers found tasks.json but could not read it.", INFO_WHITE),
                ("Lyra will repair it on the next morning update.", INFO_WHITE),
                ("", INFO_WHITE),
                (self.tasks_path, INFO_DIM),
            ]
        elif self.data["status"] == "empty":
            lines = [
                ("ALL CLEAR TODAY", INFO_GOLD),
                ("", INFO_WHITE),
                ("No tasks on today's list. The cats approve.", INFO_WHITE),
                ("A fresh list arrives from Lyra each morning.", INFO_WHITE),
            ]
        else:
            lines = [
                ("NO TASK LIST YET", INFO_GOLD),
                ("", INFO_WHITE),
                ("Mr. Whiskers is waiting for Lyra's first list.", INFO_WHITE),
                ("It belongs in your private tasks repository:", INFO_WHITE),
                ("", INFO_WHITE),
                (self.tasks_path, INFO_DIM),
                ("", INFO_WHITE),
                ("See TASKS-CHANNEL-SPEC.md for the one-time setup.", INFO_WHITE),
            ]
        y = max(4, h // 3)
        for text, style in lines:
            if y >= h - 3:
                break
            frame.text_center(y, text[: max(0, w - 4)], style)
            y += 1

    def _draw_appointments_panel(self, frame: Frame, x: int, y: int, height: int) -> None:
        """Compact upcoming appointments with verified travel and privacy."""
        panel_w = max(10, frame.w - x - 2)
        frame.hline(y, x, panel_w, "-", INFO_DIM)
        frame.text(x, y + 1, "UPCOMING APPOINTMENTS", INFO_GOLD, max_width=panel_w)
        now = self._now()
        max_rows = max(0, height - 2)
        for i, appt in enumerate(self.appointments[:max_rows]):
            row_y = y + 2 + i
            if row_y >= frame.h - 4:
                break
            line = briefing.appointment_line(
                appt, privacy=self.privacy, now=now,
                ascii_only=frame.ascii_only, with_travel=False,
            )
            travel = briefing.travel_status(appt, now=now, ascii_only=frame.ascii_only)
            line += (" | " if frame.ascii_only else " · ") + travel
            if appt.get("travel"):
                line += (" | " if frame.ascii_only else " · ") + briefing.travel_route_stamp(
                    appt["travel"], now=now, ascii_only=frame.ascii_only,
                )
            frame.text(x, row_y, line, INFO_WHITE, max_width=panel_w)

    def _weather_dashboard_line(self) -> str:
        now = self._now()
        if not self.weather or not self.weather.get("valid"):
            return "WEATHER UNAVAILABLE"
        parts = []
        current = briefing.weather_current_text(self.weather, ascii_only=self.ascii_only)
        if current:
            parts.append(current)
        # Put stale and alert labels before the forecast rows so they stay
        # visible even when a narrow 80x30 line is clipped.
        if self.weather.get("stale"):
            parts.append(briefing.weather_stale_text(self.weather))
        elif self.weather.get("alerts"):
            parts.append("ALERT: " + self.weather["alerts"][0]["headline"])
        days = briefing.weather_days(self.weather)
        for day in days[:5]:
            label = day.get("label") or day.get("date") or "Day"
            text = f"{label} {day['high_f']}/{day['low_f']}"
            if day.get("precip_chance_pct") is not None:
                text += f" {day['precip_chance_pct']}%"
            parts.append(text)
        return "WEATHER: " + briefing._join(parts, ascii_only=self.ascii_only)

    def _draw_news_panel(self, frame: Frame, x: int, y: int, height: int) -> None:
        """Headline panel under the tasks (only when the screen allows)."""
        w = frame.w
        panel_w = max(10, w - x - 2)
        frame.hline(y, x, panel_w, "-", INFO_DIM)
        heading = "MATTFLIX NEWS"
        if len(self.news) > 3:
            heading += f"  ({len(self.news)} HEADLINES - MORE ON CH 99)"
        frame.text(x, y + 1, heading, INFO_GOLD, max_width=panel_w)
        for i, item in enumerate(self.news[: height - 2]):
            row_y = y + 2 + i
            if row_y >= frame.h - 3:
                break
            marker = "!" if item["priority"] == "high" else "-"
            style = INFO_WHITE if item["priority"] == "high" else INFO_DIM
            text = item["headline"]
            if item["source"]:
                text += f"  ({item['source']})"
            frame.text(x, row_y, f"{marker} ", INFO_GOLD)
            frame.text(x + 2, row_y, text, style, max_width=max(0, panel_w - 2))

    def _draw_scene(self, frame: Frame) -> None:
        w, h = frame.w, frame.h
        t = self.time
        draw_info_background(frame, t)
        now = self._now()
        # Header band.
        frame.fill(0, 1, w, 1, " ", INFO_BG)
        frame.text_center(1, "MATTFLIX  CH 98  -  DAILY DASHBOARD", INFO_GOLD)
        date = self.data.get("date") or datetime.now().strftime("%A, %B %d, %Y")
        sub = date
        if self.tasks:
            sub += f"    {self.done_count()}/{len(self.tasks)} DONE"
        if self.news:
            sub += f"    {len(self.news)} NEWS"
        if self.weather and self.weather.get("valid") and self.weather.get("current"):
            sub += "    " + briefing.weather_current_text(self.weather, ascii_only=frame.ascii_only)
        elif self.weather:
            sub += "    WEATHER UNAVAILABLE"
        frame.text_center(2, sub[: max(0, w - 2)], INFO_WHITE)

        # UP NEXT + travel/reminder + forecast summary.  Unavailable and stale
        # states are shown explicitly; no travel or forecast value is invented.
        reminder = briefing.active_reminder(self.appointments, now=now)
        if reminder is not None:
            upnext = briefing.reminder_text(reminder, privacy=self.privacy, ascii_only=frame.ascii_only)
        else:
            upnext = briefing.up_next_line(
                self.appointments, privacy=self.privacy, now=now,
                ascii_only=frame.ascii_only,
            )
        frame.text(2, 3, upnext, INFO_GOLD if reminder is not None else INFO_WHITE, max_width=max(0, w - 4))
        route_stamp = ""
        if self.appointments:
            travel_line = briefing.travel_status(self.appointments[0], now=now, ascii_only=frame.ascii_only)
            if self.appointments[0].get("travel"):
                route_stamp = briefing.travel_route_stamp(
                    self.appointments[0]["travel"], now=now, ascii_only=frame.ascii_only,
                )
        else:
            travel_line = "No upcoming appointments. Travel and departure reminders unavailable."
        frame.text(2, 4, travel_line, INFO_DIM if not self.appointments else INFO_WHITE, max_width=max(0, w - 4))
        if route_stamp:
            frame.text(2, 5, route_stamp, INFO_DIM, max_width=max(0, w - 4))
        else:
            frame.fill(2, 5, max(0, w - 4), 1, " ", INFO_BG)
        frame.text(2, 6, self._weather_dashboard_line(), INFO_DIM if not (self.weather and self.weather.get("valid")) else INFO_WHITE, max_width=max(0, w - 4))
        frame.hline(7, 1, w - 2, "=", INFO_GOLD)

        show_presenter = w >= 56 and h >= 18
        list_x = 20 if show_presenter else 2
        if show_presenter:
            draw_whiskers(frame, 2, 9, t)
            greeting = "Good day! Here is" if self.tasks else "Hello! Mr. Whiskers"
            greeting2 = "today's list." if self.tasks else "at your service."
            frame.text(2, 18, greeting, INFO_WHITE, max_width=17)
            frame.text(2, 19, greeting2, INFO_WHITE, max_width=17)
            if self.loaded_at:
                stamp = datetime.fromtimestamp(self.loaded_at).strftime("%I:%M %p").lstrip("0")
                frame.text(2, 21, "UPDATED", INFO_DIM, max_width=17)
                frame.text(2, 22, stamp, INFO_WHITE, max_width=17)
            if self.sync.pending_push:
                frame.text(2, 24, "SYNC PENDING", INFO_GOLD, max_width=17)

        # News panel: below the tasks when the screen is tall enough
        # (80x30 included); on short screens news is ticker-only and the
        # header carries the headline count.
        news_panel_h = 0
        if self.news and h >= 22:
            news_panel_h = 2 + min(3 if h >= 36 else 2, len(self.news))
        high_news = [n for n in self.news if n["priority"] == "high"]
        appt_panel_h = 0
        if self.appointments and h >= 36:
            appt_panel_h = 2 + min(3, len(self.appointments))

        if not self.tasks:
            self._draw_setup(frame)
            if news_panel_h:
                self._draw_news_panel(frame, list_x, h - 4 - news_panel_h, news_panel_h)
        else:
            list_w = max(10, w - list_x - 2)
            top = 8
            # Reserve rows for appointments (large screens), news panel,
            # lower-third (high news), ticker and footer; tasks scroll in the rest.
            bottom = h - 5 - news_panel_h - (1 if high_news else 0) - appt_panel_h
            rows_visible = max(1, (bottom - top + 1) // 2)
            if self.selected < self.scroll:
                self.scroll = self.selected
            elif self.selected >= self.scroll + rows_visible:
                self.scroll = self.selected - rows_visible + 1
            self.scroll = max(0, min(self.scroll, max(0, len(self.tasks) - rows_visible)))
            for row in range(rows_visible):
                idx = self.scroll + row
                if idx >= len(self.tasks):
                    break
                task = self.tasks[idx]
                y = top + row * 2
                is_sel = idx == self.selected
                if is_sel:
                    frame.fill(list_x, y, list_w, 2, " ", INFO_HIGHLIGHT)
                box = "[x]" if task["done"] else "[ ]"
                marker = ">" if is_sel else " "
                title_style = INFO_HIGHLIGHT if is_sel else (INFO_DIM if task["done"] else INFO_WHITE)
                prio = ""
                if task["priority"] in ("high", "urgent"):
                    prio = " !"
                frame.text(list_x, y, f"{marker} {box} ", title_style)
                frame.text(list_x + 6, y, task["title"] + prio, title_style,
                           max_width=max(0, list_w - 6))
                detail_bits = [b for b in (task["due"], task["detail"]) if b]
                if detail_bits and y + 1 < h - 2:
                    detail_style = INFO_HIGHLIGHT if is_sel else INFO_DIM
                    frame.text(list_x + 6, y + 1, " - ".join(detail_bits), detail_style,
                               max_width=max(0, list_w - 6))
                # Paw stamp on a fresh check-off.
                if self.stamp_timer > 0 and idx == self.stamp_index and task["done"]:
                    paw = "PAW!" if frame.ascii_only else "*PAW*"
                    frame.text(list_x + list_w - len(paw) - 1, y, paw, INFO_GOLD)
            if self.scroll > 0:
                frame.put(w - 2, top, "^", INFO_GOLD)
            if self.scroll + rows_visible < len(self.tasks):
                frame.put(w - 2, bottom, "v", INFO_GOLD)
            if self.done_count() == len(self.tasks) and not high_news:
                frame.text_center(bottom + 1, "ALL DONE - FINE WORK. THE CATS ARE IMPRESSED.", INFO_GOLD)
            if appt_panel_h:
                self._draw_appointments_panel(frame, list_x, bottom + 2, appt_panel_h)
            if news_panel_h:
                self._draw_news_panel(frame, list_x, bottom + 2 + appt_panel_h, news_panel_h)

        # Mr. Whiskers lower-third: high-priority headlines rotate ~12s.
        if high_news and h >= 14:
            item = high_news[int(t // 12.0) % len(high_news)]
            frame.fill(0, h - 4, w, 1, " ", INFO_HIGHLIGHT)
            frame.text_center(h - 4, f"MR. WHISKERS: {item['headline']}"[: max(0, w - 4)],
                              INFO_HIGHLIGHT)

        draw_ticker(frame, h - 3, self._ticker_text(), t)
        footer = "UP/DN SELECT  ENTER CHECK  R REFRESH  <- GUIDE  97 BRIEF  99 INFO  Q QUIT"
        frame.text_center(h - 2, footer[: max(0, w - 2)], INFO_DIM)


def create(
    width: int,
    height: int,
    ascii_only: bool = False,
    rng: Optional[random.Random] = None,
    ui_visible: bool = True,
) -> DailyTasksChannel:
    return DailyTasksChannel(width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible)

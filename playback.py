"""Shared playback modes and safe graphical-player integration for MattFlix.

Milestone 3 keeps **ASCII Theater** as the built-in, display-free engine and
adds two optional fullscreen players:

* **Fullscreen VLC** through an existing VLC executable and graphical display.
* **Fullscreen Chromium** through the installed Chromium kiosk mode.

This module never starts an X server, changes display-manager/boot settings,
or launches a graphical player as root.  When a graphical player or display
is missing, callers keep the terminal-based ASCII Theater and show the real
reason.  Player processes run in their own session and are always stopped and
reaped by :class:`PlaybackSession`.
"""

from __future__ import annotations

import dataclasses
import os
import shutil
import signal
import subprocess
import time
from pathlib import Path
from typing import Any, Dict, Mapping, Optional, Sequence, Tuple

from engine import (
    DEFAULT,
    DIM,
    GREEN,
    SELECT_BAR,
    SKY,
    WHITE,
    YELLOW,
    CYAN,
    Frame,
    display_width,
)

PLAYBACK_MODES: Tuple[str, ...] = ("ascii", "vlc", "chromium")
DEFAULT_PLAYBACK_MODE = "ascii"
PLAYBACK_LABELS: Dict[str, str] = {
    "ascii": "ASCII Theater",
    "vlc": "Fullscreen VLC",
    "chromium": "Fullscreen Chromium",
}
PLAYBACK_SHORT_LABELS: Dict[str, str] = {
    "ascii": "ASCII",
    "vlc": "VLC",
    "chromium": "CHROMIUM",
}
PLAYBACK_DESCRIPTIONS: Dict[str, str] = {
    "ascii": "Built-in terminal engine. No display or extra player needed.",
    "vlc": "Fullscreen VLC on the graphical display. Private process.",
    "chromium": "Fullscreen Chromium kiosk with a private profile.",
}
VLC_BIN_ENV = "CATFLIX_VLC_BIN"
CHROMIUM_BIN_ENV = "CATFLIX_CHROMIUM_BIN"
DISPLAY_ENV = "CATFLIX_PLAYER_DISPLAY"
DEFAULT_CHROMIUM_PROFILE = "~/.cache/catflix/chromium-player"
POLL_SECONDS = 0.05


def valid_playback_mode(mode: Any) -> bool:
    return str(mode or "").strip().lower() in PLAYBACK_MODES


def normalize_playback_mode(mode: Any, default: str = DEFAULT_PLAYBACK_MODE) -> str:
    value = str(mode or "").strip().lower()
    return value if value in PLAYBACK_MODES else default


@dataclasses.dataclass(frozen=True)
class PlaybackMedia:
    """One item ready to hand to a playback backend."""

    kind: str  # movie | live
    title: str
    source: str
    browser_source: str = ""
    is_live: bool = False
    movie_id: str = ""
    start_position: float = 0.0
    duration: float = 0.0
    source_label: str = ""
    skip_credits_at: float = 0.0


@dataclasses.dataclass(frozen=True)
class PlayerAvailability:
    mode: str
    available: bool
    executable: str = ""
    display: str = ""
    reason: str = ""

    @property
    def status_label(self) -> str:
        if self.available:
            return "READY"
        return self.reason or "UNAVAILABLE"

    @property
    def short_reason(self) -> str:
        if self.available:
            return "READY"
        reason = self.reason.upper()
        if "ROOT" in reason:
            return "ROOT BLOCKED"
        if "DISPLAY" in reason or "GRAPHICAL" in reason or "WAYLAND" in reason or "X SOCKET" in reason:
            return "NO DISPLAY"
        if "NOT FOUND" in reason or "MISSING" in reason:
            return "NOT FOUND"
        return reason[:24] or "UNAVAILABLE"


@dataclasses.dataclass
class PlaybackResult:
    status: str  # completed | exited | stopped | failed | fallback
    mode: str
    position: float = 0.0
    finished: bool = False
    error: str = ""
    message: str = ""

    @property
    def ok(self) -> bool:
        return self.status in ("completed", "exited", "stopped")


def _env_value(env: Mapping[str, str], name: str) -> str:
    return str(env.get(name) or "").strip()


def _find_executable(mode: str, env: Mapping[str, str]) -> str:
    if mode == "vlc":
        override = _env_value(env, VLC_BIN_ENV)
        names: Sequence[str] = (override,) if override else ("vlc",)
    elif mode == "chromium":
        override = _env_value(env, CHROMIUM_BIN_ENV)
        names = (override,) if override else ("chromium", "chromium-browser", "google-chrome")
    else:
        return ""
    search_path = env.get("PATH") or os.environ.get("PATH") or ""
    for name in names:
        if not name:
            continue
        candidate = name
        if os.path.sep in name or name.startswith("~"):
            candidate = os.path.expanduser(name)
            if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
                return candidate
            continue
        found = shutil.which(name, path=search_path)
        if found:
            return found
    return ""


def _display_available(
    env: Mapping[str, str],
    socket_dir: str,
    uid: int,
) -> Tuple[bool, str, str]:
    """Return (available, display, reason) without starting any display server."""
    display = _env_value(env, DISPLAY_ENV) or _env_value(env, "DISPLAY")
    if display:
        # Local X11 displays use /tmp/.X11-unix/X<number>.  Remote/TCP display
        # names (for example host:10.0) are accepted as supplied by the owner.
        number: Optional[str] = None
        if display.startswith("unix:"):
            display = display[5:]
        if display.startswith(":"):
            tail = display[1:].split(".", 1)[0]
            if tail.isdigit():
                number = tail
        elif display.split(".", 1)[0].endswith(":0"):
            number = None  # remote display; cannot safely probe here
        if number is not None:
            socket_path = os.path.join(socket_dir, f"X{number}")
            if os.path.exists(socket_path):
                return True, display, ""
            return False, display, f"X SOCKET NOT FOUND FOR DISPLAY {display}"
        return True, display, ""
    wayland = _env_value(env, "WAYLAND_DISPLAY")
    if wayland:
        runtime = _env_value(env, "XDG_RUNTIME_DIR")
        if not runtime:
            runtime = f"/run/user/{uid}" if uid else ""
        candidate = wayland if os.path.isabs(wayland) else os.path.join(runtime, wayland)
        if candidate and os.path.exists(candidate):
            return True, f"wayland:{wayland}", ""
        return False, f"wayland:{wayland}", "WAYLAND SOCKET NOT FOUND"
    return False, "", "NO GRAPHICAL SESSION (SET DISPLAY OR CATFLIX_PLAYER_DISPLAY)"


def detect_player(
    mode: str,
    *,
    env: Optional[Mapping[str, str]] = None,
    socket_dir: Optional[str] = None,
    uid: Optional[int] = None,
) -> PlayerAvailability:
    """Check one playback mode without launching anything."""
    mode = normalize_playback_mode(mode)
    if mode == "ascii":
        return PlayerAvailability("ascii", True, executable="", display="", reason="")
    env_map = os.environ if env is None else env
    effective_uid = os.geteuid() if uid is None else int(uid)
    if effective_uid == 0:
        return PlayerAvailability(mode, False, reason="ROOT LAUNCH BLOCKED")
    executable = _find_executable(mode, env_map)
    if not executable:
        name = "VLC" if mode == "vlc" else "CHROMIUM"
        return PlayerAvailability(mode, False, reason=f"{name} NOT FOUND")
    sockets = socket_dir or _env_value(env_map, "CATFLIX_X11_SOCKET_DIR") or "/tmp/.X11-unix"
    ok, display, reason = _display_available(env_map, sockets, effective_uid)
    if not ok:
        return PlayerAvailability(mode, False, executable=executable, display=display, reason=reason)
    return PlayerAvailability(mode, True, executable=executable, display=display, reason="")


def detect_all_players(
    *,
    env: Optional[Mapping[str, str]] = None,
    socket_dir: Optional[str] = None,
    uid: Optional[int] = None,
) -> Dict[str, PlayerAvailability]:
    return {
        mode: detect_player(mode, env=env, socket_dir=socket_dir, uid=uid)
        for mode in PLAYBACK_MODES
    }


def _local_file_uri(path: str, start_seconds: float = 0.0) -> str:
    uri = Path(os.path.abspath(os.path.expanduser(path))).as_uri()
    if start_seconds and start_seconds >= 0.5:
        uri += f"#t={int(round(start_seconds))}"
    return uri


def browser_uri(source: str, start_seconds: float = 0.0) -> str:
    text = str(source or "").strip()
    if text.lower().startswith(("http://", "https://", "file://")):
        if start_seconds and start_seconds >= 0.5 and "#" not in text:
            return text + f"#t={int(round(start_seconds))}"
        return text
    return _local_file_uri(text, start_seconds)


def _chromium_profile_dir(env: Mapping[str, str]) -> str:
    override = _env_value(env, "CATFLIX_CHROMIUM_PROFILE_DIR")
    return os.path.abspath(os.path.expanduser(override or DEFAULT_CHROMIUM_PROFILE))


def build_command(
    media: PlaybackMedia,
    mode: str,
    availability: Optional[PlayerAvailability] = None,
    *,
    env: Optional[Mapping[str, str]] = None,
) -> list[str]:
    """Build an argv list for VLC or Chromium; no shell is involved."""
    mode = normalize_playback_mode(mode)
    env_map = os.environ if env is None else env
    if mode == "ascii":
        raise ValueError("ASCII Theater uses the built-in terminal engine")
    avail = availability or detect_player(mode, env=env_map)
    if not avail.available or not avail.executable:
        raise ValueError(avail.reason or f"{mode} is not available")
    if not media.source:
        raise ValueError("NO MEDIA SOURCE")
    if mode == "vlc":
        cmd = [
            avail.executable,
            "--fullscreen",
            "--no-video-title-show",
            "--no-snapshot-preview",
            "--play-and-exit",
            "--extraintf=rc",
            "--rc-fake-tty",
        ]
        if media.is_live:
            cmd.append("--network-caching=1000")
        elif media.start_position >= 0.5:
            cmd.append(f"--start-time={int(round(media.start_position))}")
        cmd.append(media.source)
        return cmd
    # Chromium kiosk/fullscreen with an isolated private profile.
    browser_source = media.browser_source or media.source
    uri = browser_uri(browser_source, 0.0 if media.is_live else media.start_position)
    cmd = [
        avail.executable,
        "--kiosk",
        "--start-fullscreen",
        "--autoplay-policy=no-user-gesture-required",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-session-crashed-bubble",
        "--disable-infobars",
        "--password-store=basic",
        f"--user-data-dir={_chromium_profile_dir(env_map)}",
        f"--app={uri}",
    ]
    return cmd


class PlaybackSession:
    """One owned external player process with resume/position tracking."""

    def __init__(
        self,
        media: PlaybackMedia,
        mode: str,
        *,
        env: Optional[Mapping[str, str]] = None,
        availability: Optional[PlayerAvailability] = None,
        socket_dir: Optional[str] = None,
        popen: Any = None,
        clock: Any = time.monotonic,
    ) -> None:
        self.media = media
        self.mode = normalize_playback_mode(mode)
        self.env = dict(os.environ if env is None else env)
        self.availability = availability or detect_player(self.mode, env=self.env, socket_dir=socket_dir)
        self._popen = popen or subprocess.Popen
        self._clock = clock
        self.proc: Any = None
        self.command: list[str] = []
        self.error = ""
        self._started_at: Optional[float] = None
        self._paused_at: Optional[float] = None
        self._paused_total = 0.0
        self._seek_adjust = 0.0
        self._stopped_by_user = False
        self._return_code: Optional[int] = None

    def start(self) -> bool:
        if self.mode == "ascii":
            self.error = "ASCII THEATER USES THE TERMINAL ENGINE"
            return False
        if os.geteuid() == 0:
            self.error = "ROOT LAUNCH BLOCKED"
            return False
        if not self.availability.available:
            self.error = self.availability.reason or "PLAYER UNAVAILABLE"
            return False
        try:
            self.command = build_command(self.media, self.mode, self.availability, env=self.env)
        except Exception as exc:
            self.error = str(exc) or type(exc).__name__
            return False
        child_env = dict(self.env)
        display = self.availability.display
        if display.startswith("wayland:"):
            child_env.setdefault("WAYLAND_DISPLAY", display.split(":", 1)[1])
        elif display:
            child_env["DISPLAY"] = display
        if self.mode == "chromium":
            try:
                os.makedirs(_chromium_profile_dir(self.env), mode=0o700, exist_ok=True)
            except OSError:
                pass
        try:
            self.proc = self._popen(
                self.command,
                stdin=subprocess.PIPE if self.mode == "vlc" else subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
                env=child_env,
            )
        except Exception as exc:
            self.proc = None
            self.error = f"{type(exc).__name__}: {exc}"
            return False
        self._started_at = float(self._clock())
        return True

    def poll(self) -> Optional[int]:
        if self.proc is None:
            return self._return_code
        try:
            code = self.proc.poll()
        except Exception:
            code = None
        if code is not None:
            self._return_code = int(code)
        return self._return_code

    def _active_seconds(self) -> float:
        if self._started_at is None:
            return 0.0
        now = float(self._clock())
        if self._paused_at is not None:
            elapsed = max(0.0, self._paused_at - self._started_at - self._paused_total)
        else:
            elapsed = max(0.0, now - self._started_at - self._paused_total)
        return elapsed

    def position(self) -> float:
        if self.media.is_live or self.media.kind != "movie":
            return 0.0
        value = max(0.0, float(self.media.start_position) + self._seek_adjust + self._active_seconds())
        duration = float(self.media.duration or 0.0)
        if duration > 0.0:
            value = min(value, duration)
        return max(0.0, value)

    def paused(self) -> bool:
        return self._paused_at is not None

    def _send_vlc(self, command: str) -> bool:
        if self.mode != "vlc" or self.proc is None:
            return False
        stream = getattr(self.proc, "stdin", None)
        if stream is None:
            return False
        try:
            text = command.rstrip("\n") + "\n"
            if hasattr(stream, "write"):
                data = text.encode("utf-8")
                try:
                    stream.write(data)
                except TypeError:
                    stream.write(text)
                flush = getattr(stream, "flush", None)
                if callable(flush):
                    flush()
                return True
        except Exception:
            return False
        return False

    def toggle_pause(self) -> bool:
        """Pause/resume VLC via its rc interface; Chromium is unsupported."""
        if self.mode != "vlc":
            return False
        now = float(self._clock())
        if self._paused_at is None:
            self._paused_at = now
        else:
            self._paused_total += max(0.0, now - self._paused_at)
            self._paused_at = None
        self._send_vlc("pause")
        return True

    def seek_relative(self, delta: float) -> float:
        """Seek a movie by seconds when the active player supports it."""
        if self.mode != "vlc" or self.media.is_live or self.media.kind != "movie":
            return self.position()
        current = self.position()
        duration = float(self.media.duration or 0.0)
        target = max(0.0, current + float(delta))
        if duration > 0.0:
            target = min(target, max(0.0, duration - 0.5))
        self._seek_adjust += target - current
        self._send_vlc(f"seek {int(round(max(0.0, float(delta))))}")
        return self.position()

    def stop(self, timeout: float = 3.0) -> None:
        self._stopped_by_user = True
        proc = self.proc
        if proc is None:
            return
        stream = getattr(proc, "stdin", None)
        if stream is not None:
            try:
                stream.close()
            except Exception:
                pass
        if self.poll() is None:
            pid = getattr(proc, "pid", None)
            try:
                if pid:
                    os.killpg(os.getpgid(int(pid)), signal.SIGTERM)
                else:
                    proc.terminate()
            except (OSError, ProcessLookupError, AttributeError, TypeError, ValueError):
                try:
                    proc.terminate()
                except Exception:
                    pass
            try:
                proc.wait(timeout=max(0.1, float(timeout)))
            except Exception:
                try:
                    if pid:
                        os.killpg(os.getpgid(int(pid)), signal.SIGKILL)
                    else:
                        proc.kill()
                except (OSError, ProcessLookupError, AttributeError, TypeError, ValueError):
                    try:
                        proc.kill()
                    except Exception:
                        pass
                try:
                    proc.wait(timeout=1.0)
                except Exception:
                    pass
        self.poll()

    def close(self) -> None:
        self.stop()
        stream = getattr(self.proc, "stdin", None) if self.proc is not None else None
        if stream is not None:
            try:
                stream.close()
            except Exception:
                pass

    def result(self, *, stopped_by_user: Optional[bool] = None) -> PlaybackResult:
        """Return an honest result from the process state and elapsed time."""
        code = self.poll()
        stopped = self._stopped_by_user if stopped_by_user is None else bool(stopped_by_user)
        position = self.position()
        duration = float(self.media.duration or 0.0)
        finished = bool(
            self.media.kind == "movie" and not stopped and code == 0
            and duration > 0.0 and position >= max(0.0, duration - 3.0)
        )
        if stopped:
            status = "stopped"
            error = ""
        elif code is None:
            status = "failed"
            error = "PLAYER STILL RUNNING"
        elif code != 0:
            status = "failed"
            error = f"PLAYER EXIT CODE {code}"
        elif finished:
            status = "completed"
            error = ""
        else:
            status = "exited"
            error = ""
        return PlaybackResult(
            status=status,
            mode=self.mode,
            position=position,
            finished=finished,
            error=error,
        )


def live_media_for_channel(channel: Any, mode: str = "vlc") -> Tuple[Optional[PlaybackMedia], str]:
    """Return an external-playback media item for an authorized live channel.

    Only the verified public TV channels (CH 34-37) are supported.  CH 47
    Aviation remains the authorized still-image ASCII camera and is never
    replaced or remapped.  Synthetic test sources stay in ASCII Theater.
    """
    channel_id = str(getattr(channel, "id", "") or "")
    from channels import LIVE_KEYS

    if channel_id not in LIVE_KEYS:
        if channel_id == "aviation_live":
            return None, "CH 47 AVIATION IS A STILL-IMAGE ASCII CAMERA; NO FULLSCREEN VIDEO SOURCE"
        return None, "FULLSCREEN LIVE PLAYBACK IS AVAILABLE FOR CH 34-37 ONLY"
    source: Any = None
    player = getattr(channel, "_player", None)
    if player is not None:
        getter = getattr(player, "active_source", None)
        try:
            source = getter() if callable(getter) else getter
        except Exception:
            source = None
    status = ""
    if source is None:
        try:
            from live_sources import resolve_channel_sources

            resolution = resolve_channel_sources(channel_id)
            status = str(getattr(resolution, "status", "") or "")
            candidates = [item for item in getattr(resolution, "sources", []) if not getattr(item, "synthetic", False)]
            source = candidates[0] if candidates else None
        except Exception:
            source = None
    if source is None:
        return None, status or "NO AUTHORIZED LIVE SOURCE AVAILABLE"
    if getattr(source, "synthetic", False) or str(getattr(source, "url", "")).startswith("synthetic://"):
        return None, "SYNTHETIC LIVE TEST SOURCE PLAYS IN ASCII THEATER"
    url = str(getattr(source, "url", "") or "")
    if not url.lower().startswith(("http://", "https://")):
        return None, "LIVE SOURCE DOES NOT SUPPORT FULLSCREEN PLAYBACK"
    page = str(getattr(source, "source_page", "") or "")
    browser_source = page if page.lower().startswith(("http://", "https://")) else url
    name = str(getattr(channel, "name", channel_id) or channel_id)
    label = str(getattr(source, "label", "") or "AUTHORIZED LIVE BROADCAST")
    return (
        PlaybackMedia(
            kind="live",
            title=f"{name} - {label}",
            source=url,
            browser_source=browser_source,
            is_live=True,
            source_label=label,
        ),
        "",
    )


def _clip(text: str, width: int) -> str:
    value = str(text or "")
    if width <= 0:
        return ""
    while value and display_width(value) > width:
        value = value[:-1]
    return value


def _wrap_lines(text: str, width: int, limit: int = 2) -> list[str]:
    words = str(text or "").split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = word if not current else current + " " + word
        if display_width(candidate) <= width:
            current = candidate
            continue
        if current:
            lines.append(current)
        current = word
        if len(lines) >= limit:
            break
    if current and len(lines) < limit:
        lines.append(current)
    return [_clip(line, width) for line in lines[:limit]]


def draw_playback_chooser(
    frame: Frame,
    selected: int,
    current_mode: str,
    availability: Optional[Mapping[str, PlayerAvailability]] = None,
    t: float = 0.0,
    *,
    ascii_only: bool = False,
) -> None:
    """Draw the Midnight playback-mode chooser modal."""
    w, h = frame.w, frame.h
    ascii_only = bool(ascii_only or getattr(frame, "ascii_only", False))
    frame.clear()
    frame.bg_style = None
    total = len(PLAYBACK_MODES)
    selected = max(0, min(total - 1, int(selected)))
    avail_map = dict(availability or {})
    if w < 28 or h < 10:
        for idx, mode in enumerate(PLAYBACK_MODES):
            y = idx
            if y >= h:
                break
            marker = ">" if idx == selected else " "
            frame.text(0, y, _clip(f"{marker}{PLAYBACK_SHORT_LABELS[mode]}", w), SELECT_BAR if idx == selected else WHITE)
        return
    pw = min(68, max(28, w - 4))
    ph = 15
    px = max(0, (w - pw) // 2)
    py = max(0, (h - ph) // 2)
    px, py, pw, ph = min(px, max(0, w - pw)), min(py, max(0, h - ph)), min(pw, w), min(ph, h)
    frame.box(px, py, pw, ph, YELLOW, double=False)
    inner_w = max(8, pw - 4)
    frame.text(px + 2, py + 1, _clip("PLAYBACK MODE", inner_w), YELLOW, max_width=inner_w)
    for idx, mode in enumerate(PLAYBACK_MODES):
        y = py + 3 + idx
        if y >= py + ph - 2:
            break
        info = avail_map.get(mode)
        if mode == "ascii":
            status = "READY"
        else:
            status = info.short_reason if info is not None else "CHECK"
        label = f"{PLAYBACK_LABELS[mode]}  ·  {status}"
        is_sel = idx == selected
        if is_sel:
            frame.fill(px + 1, y, pw - 2, 1, " ", SELECT_BAR)
            marker = ">" if ascii_only else "▶"
            frame.text(px + 2, y, _clip(f"{marker} {label}", inner_w), SELECT_BAR, max_width=inner_w)
        else:
            frame.text(px + 2, y, _clip(f"  {label}", inner_w), WHITE, max_width=inner_w)
    current_y = py + 3 + total
    frame.text(px + 2, current_y, _clip("CURRENT: " + PLAYBACK_LABELS.get(current_mode, current_mode), inner_w), GREEN, max_width=inner_w)
    chosen = PLAYBACK_MODES[selected]
    chosen_info = avail_map.get(chosen)
    if chosen == "ascii":
        detail = PLAYBACK_DESCRIPTIONS["ascii"]
    elif chosen_info is not None and not chosen_info.available:
        detail = f"UNAVAILABLE - {chosen_info.reason}"
    else:
        detail = PLAYBACK_DESCRIPTIONS[chosen]
    if py + 8 < py + ph - 2:
        for offset, line in enumerate(_wrap_lines(detail, inner_w, 2)):
            y = py + 8 + offset
            if y >= py + ph - 2:
                break
            frame.text(px + 2, y, line, SKY, max_width=inner_w)
    if py + 11 < py + ph - 2:
        frame.text(px + 2, py + 11, _clip("PREFERENCE SAVED FOR MOVIES AND LIVE TV. FALLS BACK TO ASCII.", inner_w), DIM, max_width=inner_w)
    hint = "↑↓ CHOOSE  ENTER APPLY  ESC BACK" if not ascii_only else "^v CHOOSE  ENTER APPLY  ESC BACK"
    if py + 13 < py + ph - 1:
        frame.text(px + 2, py + 13, _clip(hint, inner_w), CYAN, max_width=inner_w)


__all__ = [
    "DEFAULT_PLAYBACK_MODE",
    "PLAYBACK_DESCRIPTIONS",
    "PLAYBACK_LABELS",
    "PLAYBACK_MODES",
    "PLAYBACK_SHORT_LABELS",
    "PlaybackMedia",
    "PlaybackResult",
    "PlaybackSession",
    "PlayerAvailability",
    "browser_uri",
    "build_command",
    "detect_all_players",
    "detect_player",
    "draw_playback_chooser",
    "live_media_for_channel",
    "normalize_playback_mode",
    "valid_playback_mode",
]

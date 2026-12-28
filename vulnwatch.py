"""CH 00 VulnWatch read-only broadcast feed and safe interactive helpers.

MattFlix runs on Kali.  VulnWatch runs on the remote R510.  This module never
starts monitoring, never forwards keyboard or Spotlight input to R510, and
never invents monitoring results.

Read-only data can come from:
* the controller/status text passed with ``--vulnwatch-status``;
* a local status JSON/text file (``--vulnwatch-status-file``);
* a non-interactive, read-only capture of an existing remote tmux session
  (``tmux capture-pane -p -t <session>``) over SSH.

Remote capture uses SSH without a PTY and with BatchMode/ConnectTimeout, so it
cannot accept input and cannot create an interactive VulnWatch session.  All
remote work runs in a background daemon thread with a bounded timeout.  The
UI always reads a snapshot and never blocks on SSH.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

HOST_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:@-]*$")
SESSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
_ANSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07]*(?:\x07|\x1b\\)|\x1b[()][A-Za-z0-9]")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

DEFAULT_HOST = "r510"
DEFAULT_SSH_BIN = "ssh"
DEFAULT_TMUX_SESSION = "vulnwatch"
DEFAULT_PROBE_INTERVAL = 15.0
DEFAULT_STALE_AFTER = 45.0
DEFAULT_CAPTURE_TIMEOUT = 5.0
INTERACTIVE_REQUEST_EXIT_CODE = 43
MAX_CAPTURE_LINES = 24
MAX_CAPTURE_LINE_WIDTH = 160
MAX_STATUS_TEXT = 240


def clean_text(value: Any, limit: int = MAX_STATUS_TEXT) -> str:
    """Strip terminal controls from untrusted/captured text."""
    text = _ANSI_RE.sub("", str(value or ""))
    text = _CONTROL_RE.sub("", text)
    text = " ".join(text.split())
    return text[: max(1, int(limit))]


def clean_lines(value: Any, *, max_lines: int = MAX_CAPTURE_LINES,
                max_width: int = MAX_CAPTURE_LINE_WIDTH) -> Tuple[str, ...]:
    """Return bounded, control-free display lines."""
    raw = _ANSI_RE.sub("", str(value or ""))
    raw = _CONTROL_RE.sub("", raw.replace("\r", ""))
    lines: List[str] = []
    for line in raw.splitlines():
        cleaned = line.rstrip()
        if not cleaned.strip():
            continue
        cleaned = "".join(ch if ch == "\t" else ch for ch in cleaned).expandtabs(4)
        lines.append(cleaned[:max_width])
        if len(lines) >= max_lines:
            break
    return tuple(lines)


def validate_host(host: str) -> Optional[str]:
    text = str(host or "").strip()
    if not text:
        return "SSH host must not be empty."
    if text.startswith("-"):
        return "SSH host must not start with '-'."
    if not HOST_RE.match(text):
        return f"Invalid SSH host {host!r}; use an ~/.ssh/config alias or hostname."
    return None


def validate_session(session: str) -> Optional[str]:
    text = str(session or "").strip()
    if not text:
        return "Remote tmux session must not be empty."
    if text.startswith("-") or not SESSION_RE.match(text):
        return f"Invalid remote tmux session {session!r}."
    return None


def build_remote_capture_command(
    host: str = DEFAULT_HOST,
    tmux_session: str = DEFAULT_TMUX_SESSION,
    ssh_bin: str = DEFAULT_SSH_BIN,
) -> List[str]:
    """Build a fixed, non-interactive read-only screen capture command."""
    host_error = validate_host(host)
    if host_error:
        raise ValueError(host_error)
    session_error = validate_session(tmux_session)
    if session_error:
        raise ValueError(session_error)
    return [
        ssh_bin,
        "-T",
        "-o", "BatchMode=yes",
        "-o", "ConnectTimeout=4",
        host,
        "tmux", "capture-pane", "-p", "-t", tmux_session,
    ]


@dataclass(frozen=True)
class VulnWatchSnapshot:
    """One immutable read-only view of VulnWatch status."""

    state: str = "unconfigured"  # unconfigured, checking, connected, stale, offline
    summary: str = ""
    lines: Tuple[str, ...] = ()
    source: str = "none"
    host: str = DEFAULT_HOST
    connected: bool = False
    fresh: bool = False
    updated_at: Optional[float] = None
    age_seconds: Optional[float] = None
    stale_after: float = DEFAULT_STALE_AFTER
    error: str = ""

    @property
    def connection_text(self) -> str:
        if self.state == "connected":
            return f"R510 {self.host} CONNECTED"
        if self.state == "stale":
            return f"R510 {self.host} STALE"
        if self.state == "offline":
            return f"R510 {self.host} OFFLINE"
        if self.state == "checking":
            return f"R510 {self.host} CHECKING"
        return "READ-ONLY FEED NOT CONFIGURED"

    @property
    def freshness_text(self) -> str:
        if self.updated_at is None:
            return "NO LIVE DATA"
        age = self.age_seconds
        if age is None:
            return "UPDATED"
        if age < 0:
            age = 0.0
        if age < 60:
            age_text = f"{int(age)}s"
        elif age < 3600:
            age_text = f"{int(age // 60)}m"
        else:
            age_text = f"{int(age // 3600)}h"
        prefix = "STALE" if (self.state == "stale" or age > self.stale_after or not self.fresh) else "FRESH"
        return f"{prefix} - {age_text} AGO"

    def headline(self) -> str:
        if self.summary:
            return self.summary
        if self.state == "checking":
            return "Checking the read-only VulnWatch feed..."
        if self.state == "unconfigured":
            return "No read-only VulnWatch feed is configured for CH 00."
        if self.state == "offline":
            return "VulnWatch is unavailable. MattFlix continues without R510."
        if self.state == "stale":
            return "Showing the last available VulnWatch status (stale)."
        return self.lines[0] if self.lines else "VulnWatch status available."

    def to_dict(self) -> Dict[str, Any]:
        return {
            "state": self.state,
            "summary": self.summary,
            "lines": list(self.lines),
            "source": self.source,
            "host": self.host,
            "connected": self.connected,
            "fresh": self.fresh,
            "updated_at": self.updated_at,
            "age_seconds": self.age_seconds,
            "stale_after": self.stale_after,
            "error": self.error,
        }


def _state_from_status_text(text: str) -> Tuple[str, bool]:
    upper = text.upper()
    if not text:
        return "unconfigured", False
    if "OFFLINE" in upper or "UNAVAILABLE" in upper or "UNREACHABLE" in upper:
        return "offline", False
    if "CONNECTED" in upper or "ONLINE" in upper or "LIVE" in upper:
        return "connected", True
    return "unconfigured", False


def _parse_status_file(path: str, stale_after: float, clock: Callable[[], float]) -> VulnWatchSnapshot:
    try:
        stat = os.stat(path)
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            raw = handle.read(65536)
    except OSError as exc:
        return VulnWatchSnapshot(
            state="offline", source="status file", summary="Read-only status file unavailable.",
            error=f"{path}: {exc.strerror or exc}",
        )
    updated_at = float(stat.st_mtime)
    age = max(0.0, float(clock()) - updated_at)
    stale = age > stale_after
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        data = None
    if isinstance(data, dict):
        declared = str(data.get("state") or data.get("status") or "").strip().lower()
        summary = clean_text(data.get("summary") or data.get("message") or data.get("status_text") or "")
        raw_lines = data.get("lines")
        if raw_lines is None:
            raw_lines = data.get("screen") or data.get("output") or ""
        if isinstance(raw_lines, (list, tuple)):
            raw_lines = "\n".join(str(item) for item in raw_lines)
        lines = clean_lines(raw_lines)
        if data.get("updated_at") is not None:
            try:
                updated_at = float(data["updated_at"])
                if updated_at > 10 ** 12:
                    updated_at /= 1000.0
                age = max(0.0, float(clock()) - updated_at)
                stale = age > stale_after
            except (TypeError, ValueError):
                pass
        connected_field = data.get("connected")
        if declared in ("connected", "online", "live", "available"):
            state, connected = "connected", True
        elif declared in ("offline", "down", "unreachable", "error"):
            state, connected = "offline", False
        elif isinstance(connected_field, bool):
            state, connected = ("connected" if connected_field else "offline"), connected_field
        else:
            state, connected = ("connected" if lines or summary else "offline"), bool(lines or summary)
        if stale and state == "connected":
            state = "stale"
        return VulnWatchSnapshot(
            state=state,
            summary=summary or (lines[0] if lines else ""),
            lines=lines,
            source="status file",
            connected=connected and not stale,
            fresh=not stale,
            updated_at=updated_at,
            age_seconds=age,
            stale_after=stale_after,
            error="" if not stale else "status file is older than the freshness window",
        )
    lines = clean_lines(raw)
    if not lines:
        return VulnWatchSnapshot(
            state="offline", source="status file", summary="Read-only status file is empty.",
            updated_at=updated_at, age_seconds=age, stale_after=stale_after,
            error="empty status file",
        )
    state = "stale" if stale else "connected"
    return VulnWatchSnapshot(
        state=state,
        summary=lines[0],
        lines=lines,
        source="status file",
        connected=not stale,
        fresh=not stale,
        updated_at=updated_at,
        age_seconds=age,
        stale_after=stale_after,
        error="" if not stale else "status file is older than the freshness window",
    )


class ReadOnlyVulnWatchFeed:
    """Background, non-blocking read-only CH 00 status feed.

    ``runner`` is injectable for tests.  It receives the fixed command list and
    returns a CompletedProcess, ``(returncode, stdout, stderr)``, or a string.
    It must never forward input.
    """

    def __init__(
        self,
        *,
        host: str = DEFAULT_HOST,
        ssh_bin: str = DEFAULT_SSH_BIN,
        tmux_session: str = "",
        capture_enabled: bool = True,
        status_text: str = "",
        status_file: str = "",
        probe_interval: float = DEFAULT_PROBE_INTERVAL,
        stale_after: float = DEFAULT_STALE_AFTER,
        capture_timeout: float = DEFAULT_CAPTURE_TIMEOUT,
        runner: Optional[Callable[[Sequence[str]], Any]] = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.host = str(host or DEFAULT_HOST).strip()
        self.ssh_bin = str(ssh_bin or DEFAULT_SSH_BIN)
        self.tmux_session = str(tmux_session or "").strip()
        self.capture_enabled = bool(capture_enabled and self.tmux_session)
        self.status_text = clean_text(status_text, MAX_STATUS_TEXT)
        self.status_file = str(status_file or "").strip()
        self.probe_interval = max(0.25, float(probe_interval))
        self.stale_after = max(1.0, float(stale_after))
        self.capture_timeout = max(0.1, float(capture_timeout))
        self._runner = runner
        self._clock = clock
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._active = False
        self._last_good: Optional[VulnWatchSnapshot] = None
        self._capture_command: Optional[Tuple[str, ...]] = None
        if self.capture_enabled:
            try:
                self._capture_command = tuple(build_remote_capture_command(
                    self.host, self.tmux_session, self.ssh_bin
                ))
            except ValueError:
                self.capture_enabled = False
        self._snapshot = self._initial_snapshot()

    def _initial_snapshot(self) -> VulnWatchSnapshot:
        if self.status_file:
            return _parse_status_file(self.status_file, self.stale_after, self._clock)
        if self.status_text:
            state, connected = _state_from_status_text(self.status_text)
            return VulnWatchSnapshot(
                state=state,
                summary=self.status_text,
                lines=(self.status_text,),
                source="controller status",
                host=self.host,
                connected=connected,
                fresh=False,
                updated_at=None,
                stale_after=self.stale_after,
            )
        if self.capture_enabled:
            return VulnWatchSnapshot(
                state="checking",
                source="remote tmux capture",
                host=self.host,
                stale_after=self.stale_after,
            )
        return VulnWatchSnapshot(
            state="unconfigured",
            summary="No read-only VulnWatch feed is configured for CH 00.",
            source="none",
            host=self.host,
            stale_after=self.stale_after,
        )

    @property
    def active(self) -> bool:
        return self._active

    def snapshot(self) -> VulnWatchSnapshot:
        with self._lock:
            snap = self._snapshot
        if snap.updated_at is not None and snap.state in ("connected", "stale"):
            age = max(0.0, float(self._clock()) - snap.updated_at)
            stale = age > self.stale_after or not snap.fresh
            return VulnWatchSnapshot(
                state="stale" if stale else snap.state,
                summary=snap.summary,
                lines=snap.lines,
                source=snap.source,
                host=snap.host,
                connected=snap.connected and not stale,
                fresh=snap.fresh and not stale,
                updated_at=snap.updated_at,
                age_seconds=age,
                stale_after=snap.stale_after,
                error=snap.error,
            )
        return snap

    def set_active(self, active: bool) -> None:
        active = bool(active)
        if active == self._active:
            return
        self._active = active
        if active:
            self.start()
        else:
            self.stop()

    def start(self) -> None:
        if not (self.capture_enabled or self.status_file):
            self._active = True
            return
        if self._thread is not None and self._thread.is_alive():
            self._active = True
            return
        self._active = True
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._background_loop, name="catflix-vulnwatch-ro", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._active = False
        self._stop.set()
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=0.35)
        self._thread = None

    def _background_loop(self) -> None:
        while not self._stop.is_set():
            try:
                self.refresh_once()
            except Exception as exc:  # never let a broken feed stop MattFlix
                with self._lock:
                    self._snapshot = self._failure_snapshot(f"read-only feed error: {exc}")
            self._stop.wait(self.probe_interval)

    def _failure_snapshot(self, error: str) -> VulnWatchSnapshot:
        now = self._clock()
        if self._last_good is not None:
            age = max(0.0, float(now) - (self._last_good.updated_at or now))
            return VulnWatchSnapshot(
                state="stale",
                summary=self._last_good.summary,
                lines=self._last_good.lines,
                source=self._last_good.source,
                host=self.host,
                connected=False,
                fresh=False,
                updated_at=self._last_good.updated_at,
                age_seconds=age,
                stale_after=self.stale_after,
                error=clean_text(error, 160),
            )
        return VulnWatchSnapshot(
            state="offline",
            summary="VulnWatch is unavailable. MattFlix continues without R510.",
            source="remote tmux capture" if self.capture_enabled else "none",
            host=self.host,
            connected=False,
            fresh=False,
            updated_at=None,
            stale_after=self.stale_after,
            error=clean_text(error, 160),
        )

    def refresh_once(self) -> VulnWatchSnapshot:
        """Refresh one snapshot.  Safe to call synchronously in tests."""
        if self.status_file:
            next_snap = _parse_status_file(self.status_file, self.stale_after, self._clock)
        elif self.capture_enabled and self._capture_command:
            next_snap = self._capture_once(self._capture_command)
        else:
            next_snap = self._initial_snapshot()
        with self._lock:
            if next_snap.state in ("connected", "stale") and next_snap.lines:
                self._last_good = next_snap
            self._snapshot = next_snap
        return next_snap

    def _capture_once(self, command: Sequence[str]) -> VulnWatchSnapshot:
        if self._runner is None:
            try:
                result = subprocess.run(
                    list(command),
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    timeout=self.capture_timeout,
                    check=False,
                    text=True,
                    errors="replace",
                    shell=False,
                )
            except subprocess.TimeoutExpired:
                return self._failure_snapshot(f"read-only capture timed out after {self.capture_timeout:g}s")
            except OSError as exc:
                return self._failure_snapshot(f"read-only capture failed: {exc}")
            returncode = int(result.returncode)
            stdout = result.stdout or ""
            stderr = result.stderr or ""
        else:
            try:
                result = self._runner(list(command))
            except Exception as exc:
                return self._failure_snapshot(f"read-only capture failed: {exc}")
            if isinstance(result, (str, bytes)):
                returncode, stdout, stderr = 0, (result.decode("utf-8", "replace") if isinstance(result, bytes) else result), ""
            elif isinstance(result, tuple) and len(result) >= 2:
                returncode = int(result[0])
                stdout = str(result[1] or "")
                stderr = str(result[2] if len(result) > 2 else "")
            else:
                returncode = int(getattr(result, "returncode", 1))
                stdout = getattr(result, "stdout", "") or ""
                stderr = getattr(result, "stderr", "") or ""
                if isinstance(stdout, bytes):
                    stdout = stdout.decode("utf-8", "replace")
                if isinstance(stderr, bytes):
                    stderr = stderr.decode("utf-8", "replace")
        if returncode != 0:
            detail = clean_text(stderr, 140) or f"SSH status {returncode}"
            return self._failure_snapshot(f"read-only capture failed: {detail}")
        lines = clean_lines(stdout)
        if not lines:
            return self._failure_snapshot("read-only capture returned no VulnWatch screen")
        now = self._clock()
        summary = lines[0]
        return VulnWatchSnapshot(
            state="connected",
            summary=summary,
            lines=lines,
            source="remote tmux capture",
            host=self.host,
            connected=True,
            fresh=True,
            updated_at=now,
            age_seconds=0.0,
            stale_after=self.stale_after,
        )


def feed_from_args(args: Any) -> ReadOnlyVulnWatchFeed:
    """Create the CH 00 read-only feed from CLI arguments."""
    tmux_session = str(getattr(args, "vulnwatch_tmux_session", "") or "").strip()
    host = str(getattr(args, "vulnwatch_host", "") or DEFAULT_HOST).strip()
    status_file = str(getattr(args, "vulnwatch_status_file", "") or "").strip()
    capture = bool(tmux_session)
    return ReadOnlyVulnWatchFeed(
        host=host,
        tmux_session=tmux_session,
        capture_enabled=capture,
        status_text=str(getattr(args, "vulnwatch_status", "") or ""),
        status_file=status_file,
    )


def interactive_attach_command(
    host: str = DEFAULT_HOST,
    tmux_session: str = DEFAULT_TMUX_SESSION,
    ssh_bin: str = DEFAULT_SSH_BIN,
) -> List[str]:
    """Build the interactive SSH command that attaches to an existing tmux session.

    The command never creates a tmux session and never sends remote commands.
    Detaching the local SSH client leaves the remote tmux session alive.
    """
    host_error = validate_host(host)
    if host_error:
        raise ValueError(host_error)
    session_error = validate_session(tmux_session)
    if session_error:
        raise ValueError(session_error)
    return [ssh_bin, "-t", host, "tmux", "attach-session", "-t", tmux_session]


# Commands that are safe to mention in diagnostics/help (no secrets).
def describe_feed(feed: ReadOnlyVulnWatchFeed) -> str:
    snap = feed.snapshot()
    parts = [snap.connection_text, snap.freshness_text, f"source={snap.source}"]
    if feed.capture_enabled and feed.tmux_session:
        parts.append(f"capture=tmux:{feed.tmux_session}")
    if feed.status_file:
        parts.append("status_file=configured")
    return " / ".join(parts)

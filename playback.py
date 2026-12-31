"""Shared native video playback for MattFlix 2.6.

Native fullscreen video is the default for every video-backed channel:

* **mpv** is the preferred engine.  It runs fullscreen on the physical display,
  is controlled through a persistent JSON IPC socket, and detects hardware
  decoding before enabling it.
* **VLC** is the alternative fullscreen engine.
* **Chromium** kiosk is used for official browser viewing pages and YouTube.
* **ASCII** video conversion remains as an optional experimental setting for
  original terminal output and synthetic test footage.  Native playback never
  falls back to ASCII automatically.

Player processes run in their own session, never as root, and are always
stopped and reaped.  Display selection and VT handoff remain the job of the
existing player wrapper (``scripts/catflix-player-vt``).
"""

from __future__ import annotations

import dataclasses
import hashlib
import ipaddress
import json
import os
import shutil
import signal
import socket
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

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

PLAYBACK_MODES: Tuple[str, ...] = ("mpv", "vlc", "chromium", "ascii")
DEFAULT_PLAYBACK_MODE = "mpv"
PLAYBACK_LABELS: Dict[str, str] = {
    "mpv": "Native mpv",
    "vlc": "Fullscreen VLC",
    "chromium": "Fullscreen Chromium",
    "ascii": "ASCII Video (Experimental)",
}
PLAYBACK_SHORT_LABELS: Dict[str, str] = {
    "mpv": "MPV",
    "vlc": "VLC",
    "chromium": "CHROMIUM",
    "ascii": "ASCII",
}
PLAYBACK_DESCRIPTIONS: Dict[str, str] = {
    "mpv": "Native fullscreen video. IPC controls, hardware decoding when detected.",
    "vlc": "Alternative fullscreen VLC. Private process, basic remote controls.",
    "chromium": "Fullscreen Chromium kiosk for official browser streams and YouTube.",
    "ascii": "Experimental terminal ASCII video. Never selected automatically.",
}
MPV_BIN_ENV = "CATFLIX_MPV_BIN"
VLC_BIN_ENV = "CATFLIX_VLC_BIN"
CHROMIUM_BIN_ENV = "CATFLIX_CHROMIUM_BIN"
DISPLAY_ENV = "CATFLIX_PLAYER_DISPLAY"
DEFAULT_CHROMIUM_PROFILE = "~/.cache/catflix/chromium-player"
MPV_IPC_ENV = "CATFLIX_MPV_IPC_DIR"
SSHFS_BIN_ENV = "CATFLIX_SSHFS_BIN"
SSHFS_MOUNT_ENV = "CATFLIX_SSHFS_MOUNT_DIR"
R510_LAN_HOST_ENV = "CATFLIX_R510_LAN_HOST"
R510_LAN_DISCOVERY_ENV = "CATFLIX_R510_LAN_DISCOVERY"
R510_MEDIA_KEY_ENV = "CATFLIX_R510_MEDIA_KEY"
DEFAULT_R510_MEDIA_KEY = "~/.ssh/id_ed25519_mattflix_media"
R510_MEDIA_USER_ENV = "CATFLIX_R510_MEDIA_USER"
DEFAULT_R510_MEDIA_USER = "mattflix-media"
DRI_DIR_ENV = "CATFLIX_DRI_DIR"
POLL_SECONDS = 0.05

NATIVE_MODES: Tuple[str, ...] = ("mpv", "vlc", "chromium")
_FAKE_IPC_ENV = "CATFLIX_PLAYER_TEST_NO_IPC"


def valid_playback_mode(mode: Any) -> bool:
    return str(mode or "").strip().lower() in PLAYBACK_MODES


def normalize_playback_mode(mode: Any, default: str = DEFAULT_PLAYBACK_MODE) -> str:
    value = str(mode or "").strip().lower()
    return value if value in PLAYBACK_MODES else default


def is_native_mode(mode: Any) -> bool:
    return normalize_playback_mode(mode) in NATIVE_MODES


def _truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in ("1", "true", "yes", "on")


def detect_hardware_decode(
    env: Optional[Mapping[str, str]] = None,
    dri_dir: str = "/dev/dri",
) -> bool:
    """Detect an accessible DRM render node before enabling hardware decode.

    Nothing is enabled from a guessed CPU/GPU name: only an accessible
    ``renderD*`` node (or an explicit test override) enables ``hwdec``.
    """
    env_map = os.environ if env is None else env
    if _truthy(env_map.get("CATFLIX_DISABLE_HWDEC")):
        return False
    override = str(env_map.get(DRI_DIR_ENV) or "").strip()
    directory = os.path.expanduser(override) if override else dri_dir
    try:
        entries = sorted(os.listdir(directory))
    except OSError:
        return False
    for entry in entries:
        if not entry.startswith("renderD"):
            continue
        path = os.path.join(directory, entry)
        if os.path.exists(path) and os.access(path, os.R_OK | os.W_OK):
            return True
    return False


def hardware_decode_summary(env: Optional[Mapping[str, str]] = None) -> str:
    return "hardware decode ON (DRM render node)" if detect_hardware_decode(env) else "software decode (no DRM render node)"


@dataclasses.dataclass(frozen=True)
class PlaybackMedia:
    """One item ready to hand to a playback backend."""

    kind: str  # movie | live | youtube | artwork | ...
    title: str
    source: str
    browser_source: str = ""
    is_live: bool = False
    movie_id: str = ""
    start_position: float = 0.0
    duration: float = 0.0
    source_label: str = ""
    skip_credits_at: float = 0.0
    subtitle_file: str = ""
    subtitle_off: bool = False
    channel_key: str = ""
    schedule_key: str = ""
    seekable: bool = True
    http_headers: Tuple[Tuple[str, str], ...] = ()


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
    action: str = ""  # "" | tune | home | guide | exit | start_over | go_live | last_channel
    target: str = ""

    @property
    def ok(self) -> bool:
        return self.status in ("completed", "exited", "stopped")


def _env_value(env: Mapping[str, str], name: str) -> str:
    return str(env.get(name) or "").strip()


def _env_expanduser(path: str, env: Mapping[str, str]) -> str:
    """Expand ``~`` against the supplied environment, not only os.environ."""
    value = str(path or "").strip()
    if not value:
        return ""
    if value == "~" or value.startswith("~/"):
        home = _env_value(env, "HOME") or os.path.expanduser("~")
        return os.path.abspath(os.path.join(home, value[2:] if value.startswith("~/") else ""))
    return os.path.abspath(os.path.expanduser(value))


def r510_media_key_path(env: Optional[Mapping[str, str]] = None) -> str:
    """Return the dedicated media identity path (never a Borg backup key)."""
    env_map = os.environ if env is None else env
    override = _env_value(env_map, R510_MEDIA_KEY_ENV)
    return _env_expanduser(override or DEFAULT_R510_MEDIA_KEY, env_map)


def r510_media_user(env: Optional[Mapping[str, str]] = None) -> str:
    """Return the dedicated SFTP-only remote user for media access."""
    env_map = os.environ if env is None else env
    return _env_value(env_map, R510_MEDIA_USER_ENV) or DEFAULT_R510_MEDIA_USER


def _find_executable(mode: str, env: Mapping[str, str]) -> str:
    if mode == "mpv":
        override = _env_value(env, MPV_BIN_ENV)
        names: Sequence[str] = (override,) if override else ("mpv",)
    elif mode == "vlc":
        override = _env_value(env, VLC_BIN_ENV)
        names = (override,) if override else ("vlc",)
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
        number: Optional[str] = None
        if display.startswith("unix:"):
            display = display[5:]
        if display.startswith(":"):
            tail = display[1:].split(".", 1)[0]
            if tail.isdigit():
                number = tail
        elif display.split(".", 1)[0].endswith(":0"):
            number = None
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
        name = {"mpv": "MPV", "vlc": "VLC", "chromium": "CHROMIUM"}.get(mode, mode.upper())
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


def _mpv_ipc_dir(env: Mapping[str, str]) -> str:
    override = _env_value(env, MPV_IPC_ENV)
    if override:
        path = os.path.abspath(os.path.expanduser(override))
    else:
        runtime = _env_value(env, "XDG_RUNTIME_DIR") or tempfile.gettempdir()
        path = os.path.join(runtime, f"catflix-mpv-{os.getuid()}")
    try:
        os.makedirs(path, mode=0o700, exist_ok=True)
    except OSError:
        pass
    return path


_IPC_COUNTER = 0
_IPC_LOCK = threading.Lock()


def _new_ipc_path(env: Mapping[str, str], tag: str = "mpv") -> str:
    global _IPC_COUNTER
    with _IPC_LOCK:
        _IPC_COUNTER += 1
        counter = _IPC_COUNTER
    safe_tag = "".join(ch for ch in str(tag or "mpv") if ch.isalnum())[:12] or "mpv"
    name = f"{safe_tag}-{os.getpid()}-{counter}.sock"
    directory = _mpv_ipc_dir(env)
    # Keep UNIX socket paths under the 108-byte limit.
    candidate = os.path.join(directory, name)
    if len(candidate.encode("utf-8")) > 100:
        candidate = os.path.join(tempfile.gettempdir(), f"cf-{os.getpid()}-{counter}.sock")
    return candidate


def _mpv_common_args(env: Mapping[str, str], *, ipc_socket: str = "", idle: bool = False) -> List[str]:
    args = [
        "--fullscreen",
        "--no-border",
        "--no-osc",
        "--force-window=yes",
        "--keepaspect=yes",
        "--background-color=#000000",
        "--no-config",
        "--no-input-terminal",
        "--input-terminal=no",
        "--input-default-bindings=no",
        "--input-vo-keyboard=no",
        "--input-cursor=no",
        "--osd-level=1",
        "--osd-duration=3000",
        "--osd-font-size=34",
        "--osd-align-x=left",
        "--osd-align-y=top",
        "--osd-margin-x=48",
        "--osd-margin-y=40",
        "--volume=100",
        "--hwdec=" + ("auto-safe" if detect_hardware_decode(env) else "no"),
    ]
    if idle:
        args[:0] = ["--idle=yes"]
    if ipc_socket:
        args.append(f"--input-ipc-server={ipc_socket}")
    return args


def _mpv_extra_args(media: PlaybackMedia) -> List[str]:
    args: List[str] = []
    if media.title:
        args.append(f"--force-media-title={media.title}")
    if media.kind in ("live", "youtube"):
        args.extend(["--cache=yes", "--network-timeout=15"])
    headers = [f"{str(name).strip()}: {str(value).strip()}" for name, value in media.http_headers if str(name).strip()]
    if headers:
        args.append("--http-header-fields=" + ",".join(headers))
    if not media.is_live and media.start_position >= 0.5 and media.seekable:
        args.append(f"--start={float(media.start_position):.2f}")
    if media.subtitle_file:
        args.append(f"--sub-file={media.subtitle_file}")
    elif media.subtitle_off:
        args.append("--sid=no")
    if media.kind == "movie" and not media.is_live:
        args.append("--pause=no")
    return args


def build_command(
    media: PlaybackMedia,
    mode: str,
    availability: Optional[PlayerAvailability] = None,
    *,
    env: Optional[Mapping[str, str]] = None,
    ipc_socket: str = "",
) -> list[str]:
    """Build an argv list for mpv, VLC or Chromium; no shell is involved."""
    mode = normalize_playback_mode(mode)
    env_map = os.environ if env is None else env
    if not valid_playback_mode(mode):
        mode = DEFAULT_PLAYBACK_MODE
    if mode == "ascii":
        raise ValueError("ASCII video uses the built-in terminal engine")
    avail = availability or detect_player(mode, env=env_map)
    if not avail.available or not avail.executable:
        raise ValueError(avail.reason or f"{mode} is not available")
    if not media.source:
        raise ValueError("NO MEDIA SOURCE")
    if mode == "mpv":
        cmd = [avail.executable]
        cmd.extend(_mpv_common_args(env_map, ipc_socket=ipc_socket, idle=False))
        cmd.extend(_mpv_extra_args(media))
        cmd.extend(["--", media.source])
        return cmd
    if mode == "vlc":
        # Keep VLC's native OSD for volume/pause/seek feedback.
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
        elif media.start_position >= 0.5 and media.seekable:
            cmd.append(f"--start-time={int(round(media.start_position))}")
        if media.subtitle_file:
            cmd.append(f"--sub-file={media.subtitle_file}")
        elif media.subtitle_off:
            cmd.append("--no-sub-autodetect-file")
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


# ---------------------------------------------------------------------------
# mpv JSON IPC
# ---------------------------------------------------------------------------


class MpvIpc:
    """One persistent JSON IPC connection to an mpv process."""

    def __init__(self, socket_path: str, *, connect_timeout: float = 5.0) -> None:
        self.socket_path = str(socket_path)
        self.connect_timeout = max(0.05, float(connect_timeout))
        self._sock: Optional[socket.socket] = None
        self._reader: Optional[threading.Thread] = None
        self._send_lock = threading.Lock()
        self._lock = threading.Condition()
        self._request_id = 0
        self._responses: Dict[int, Dict[str, Any]] = {}
        self._events: List[Dict[str, Any]] = []
        self.properties: Dict[str, Any] = {}
        self.closed = False
        self.error = ""

    def connect(self) -> bool:
        deadline = time.monotonic() + self.connect_timeout
        while time.monotonic() < deadline:
            if os.path.exists(self.socket_path):
                sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                try:
                    sock.settimeout(1.0)
                    sock.connect(self.socket_path)
                except OSError:
                    try:
                        sock.close()
                    except OSError:
                        pass
                else:
                    sock.settimeout(None)
                    self._sock = sock
                    self.closed = False
                    self._reader = threading.Thread(
                        target=self._read_loop, name="catflix-mpv-ipc", daemon=True,
                    )
                    self._reader.start()
                    return True
            time.sleep(0.04)
        self.error = "MPV IPC SOCKET UNAVAILABLE"
        return False

    def _read_loop(self) -> None:
        sock = self._sock
        if sock is None:
            return
        buffer = b""
        try:
            while True:
                chunk = sock.recv(65536)
                if not chunk:
                    break
                buffer += chunk
                while b"\n" in buffer:
                    line, buffer = buffer.split(b"\n", 1)
                    if not line.strip():
                        continue
                    try:
                        message = json.loads(line.decode("utf-8", "replace"))
                    except ValueError:
                        continue
                    self._handle_message(message)
        except OSError:
            pass
        finally:
            with self._lock:
                self.closed = True
                self._lock.notify_all()

    def _handle_message(self, message: Dict[str, Any]) -> None:
        with self._lock:
            if "event" in message:
                event = str(message.get("event") or "")
                if event == "property-change" and message.get("name"):
                    self.properties[str(message["name"])] = message.get("data")
                else:
                    self._events.append(message)
            elif "request_id" in message:
                try:
                    request_id = int(message.get("request_id"))
                except (TypeError, ValueError):
                    request_id = 0
                self._responses[request_id] = message
            self._lock.notify_all()

    def _send(self, payload: Dict[str, Any]) -> bool:
        sock = self._sock
        if sock is None or self.closed:
            return False
        try:
            with self._send_lock:
                sock.sendall((json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8"))
            return True
        except OSError:
            self.closed = True
            return False

    def send_command(self, *args: Any) -> bool:
        """Send one command without waiting for the response."""
        return self._send({"command": list(args)})

    def command(self, *args: Any, timeout: float = 1.0) -> bool:
        with self._lock:
            self._request_id += 1
            request_id = self._request_id
        if not self._send({"command": list(args), "request_id": request_id}):
            return False
        deadline = time.monotonic() + max(0.02, float(timeout))
        with self._lock:
            while request_id not in self._responses:
                if self.closed:
                    return False
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return False
                self._lock.wait(min(0.05, remaining))
            response = self._responses.pop(request_id)
        return str(response.get("error") or "") == "success"

    def get_property(self, name: str, *, timeout: float = 0.35) -> Any:
        with self._lock:
            self._request_id += 1
            request_id = self._request_id
        if not self._send({"command": ["get_property", name], "request_id": request_id}):
            return None
        deadline = time.monotonic() + max(0.02, float(timeout))
        with self._lock:
            while request_id not in self._responses:
                if self.closed:
                    return None
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return None
                self._lock.wait(min(0.05, remaining))
            response = self._responses.pop(request_id)
        if str(response.get("error") or "") != "success":
            return None
        return response.get("data")

    def observe(self, property_name: str, observe_id: int) -> bool:
        return self.send_command("observe_property", int(observe_id), property_name)

    def show_text(self, text: str, duration_ms: int = 3000) -> bool:
        clean = str(text or "").strip()
        if not clean:
            return False
        return self.command("show-text", clean, int(duration_ms))

    def drain_events(self) -> List[Dict[str, Any]]:
        with self._lock:
            events = list(self._events)
            self._events.clear()
        return events

    def close(self) -> None:
        sock = self._sock
        self._sock = None
        self.closed = True
        with self._lock:
            self._lock.notify_all()
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                sock.close()
            except OSError:
                pass


def _mpv_ctx_env(env: Mapping[str, str], display: str) -> Dict[str, str]:
    child_env = dict(env)
    if display.startswith("wayland:"):
        child_env.setdefault("WAYLAND_DISPLAY", display.split(":", 1)[1])
    elif display:
        child_env["DISPLAY"] = display
    return child_env


class PlaybackSession:
    """One owned external player process with IPC controls and position tracking."""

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
        embed_window_id: int = 0,
        muted: bool = False,
        ipc_connect_timeout: float = 4.0,
    ) -> None:
        self.media = media
        self.mode = normalize_playback_mode(mode)
        self.env = dict(os.environ if env is None else env)
        self.availability = availability or detect_player(self.mode, env=self.env, socket_dir=socket_dir)
        self._popen = popen or subprocess.Popen
        self._clock = clock
        self.embed_window_id = max(0, int(embed_window_id or 0))
        self.ipc_connect_timeout = max(0.05, float(ipc_connect_timeout))
        self.proc: Any = None
        self.command: list[str] = []
        self.error = ""
        self.ipc: Optional[MpvIpc] = None
        self.ipc_path = ""
        self._started_at: Optional[float] = None
        self._paused_at: Optional[float] = None
        self._paused_total = 0.0
        self._seek_adjust = 0.0
        self._stopped_by_user = False
        self._return_code: Optional[int] = None
        self._volume = 100
        self._muted = bool(muted)
        self._eof = False
        self._ipc_error = ""
        self._buffering = False

    def start(self) -> bool:
        if not valid_playback_mode(self.mode) or self.mode == "ascii":
            self.error = "ASCII VIDEO USES THE TERMINAL ENGINE"
            return False
        if os.geteuid() == 0:
            self.error = "ROOT LAUNCH BLOCKED"
            return False
        if not self.availability.available:
            self.error = self.availability.reason or "PLAYER UNAVAILABLE"
            return False
        if self.mode == "mpv" and not _truthy(self.env.get(_FAKE_IPC_ENV)):
            self.ipc_path = _new_ipc_path(self.env, "mpv")
            try:
                if os.path.exists(self.ipc_path):
                    os.unlink(self.ipc_path)
            except OSError:
                pass
        try:
            self.command = build_command(
                self.media, self.mode, self.availability, env=self.env,
                ipc_socket=self.ipc_path,
            )
            if self.mode == "mpv" and self.embed_window_id:
                insertion = self.command.index("--") if "--" in self.command else len(self.command)
                embedded_args = [f"--wid={self.embed_window_id}", "--no-fullscreen"]
                if self._muted:
                    embedded_args.append("--mute=yes")
                self.command[insertion:insertion] = embedded_args
        except Exception as exc:
            self.error = str(exc) or type(exc).__name__
            return False
        child_env = _mpv_ctx_env(self.env, self.availability.display)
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
        if self.mode == "mpv" and self.ipc_path:
            self._connect_ipc(self.ipc_connect_timeout)
        return True

    def _connect_ipc(self, timeout: float) -> bool:
        """Attach JSON IPC if the player socket is ready; safe to retry."""
        if self.mode != "mpv" or not self.ipc_path:
            return False
        if self.ipc is not None:
            return True
        ipc = MpvIpc(self.ipc_path, connect_timeout=timeout)
        # A fake/test executable may not create a socket; never fail start
        # for that reason, simply keep process-exit based control.
        try:
            if ipc.connect():
                self.ipc = ipc
                for idx, name in enumerate(
                    ("pause", "time-pos", "duration", "eof-reached", "paused-for-cache",
                     "volume", "mute", "sid", "media-title", "core-idle"), start=1,
                ):
                    ipc.observe(name, idx)
                self._poll_ipc_events()
                self.ipc.show_text(self._overlay_text(), 3200)
                return True
        except Exception:
            self.ipc = None
        ipc.close()
        return False

    def connect_ipc(self, timeout: float = 0.15) -> bool:
        """Retry the player IPC connection for embedded sessions."""
        return self._connect_ipc(max(0.05, float(timeout)))

    def _overlay_text(self) -> str:
        title = str(self.media.title or "").strip()
        label = str(self.media.source_label or "").strip()
        if not title:
            return label
        return f"{title}\n{label}" if label else title

    def _poll_ipc_events(self) -> None:
        ipc = self.ipc
        if ipc is None:
            return
        for event in ipc.drain_events():
            name = str(event.get("event") or "")
            if name == "end-file":
                reason = str(event.get("reason") or "")
                if reason == "eof":
                    self._eof = True
                elif reason == "error":
                    message = str(event.get("file_error") or event.get("error") or "PLAYBACK ERROR")
                    self._ipc_error = message.upper() or "PLAYBACK ERROR"
            elif name == "file-loaded":
                self._eof = False
                self._ipc_error = ""
        props = ipc.properties
        if "eof-reached" in props and props.get("eof-reached"):
            self._eof = True
        if "pause" in props:
            paused = bool(props.get("pause"))
            if paused and self._paused_at is None:
                self._paused_at = float(self._clock())
            elif not paused and self._paused_at is not None:
                self._paused_total += max(0.0, float(self._clock()) - self._paused_at)
                self._paused_at = None
        if "volume" in props and props.get("volume") is not None:
            try:
                self._volume = int(round(float(props["volume"])))
            except (TypeError, ValueError):
                pass
        if "mute" in props:
            self._muted = bool(props.get("mute"))
        if "paused-for-cache" in props:
            self._buffering = bool(props.get("paused-for-cache"))

    def poll(self) -> Optional[int]:
        self._poll_ipc_events()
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

    def _ipc_time_pos(self) -> Optional[float]:
        ipc = self.ipc
        if ipc is None:
            return None
        props = ipc.properties
        value = props.get("time-pos")
        if value is None:
            return None
        try:
            return max(0.0, float(value))
        except (TypeError, ValueError):
            return None

    def position(self) -> float:
        live_pos = self._ipc_time_pos()
        if self.media.is_live:
            return max(0.0, float(live_pos or 0.0))
        if self.media.kind != "movie" and not self.media.duration:
            return max(0.0, float(live_pos or 0.0))
        if live_pos is not None and self.ipc is not None:
            value = live_pos if not self.media.seekable else max(0.0, live_pos)
        else:
            value = max(0.0, float(self.media.start_position) + self._seek_adjust + self._active_seconds())
        duration = float(self.media.duration or 0.0)
        if duration > 0.0:
            value = min(value, duration)
        return max(0.0, value)

    def paused(self) -> bool:
        ipc = self.ipc
        if ipc is not None and "pause" in ipc.properties:
            return bool(ipc.properties.get("pause"))
        return self._paused_at is not None

    def buffering(self) -> bool:
        return bool(self._buffering)

    def volume(self) -> int:
        return int(self._volume)

    def muted(self) -> bool:
        return bool(self._muted)

    def subtitle_label(self) -> str:
        ipc = self.ipc
        if ipc is None:
            return "SUBTITLES"
        sid = ipc.properties.get("sid", None)
        if sid in (None, "no", False):
            return "SUBTITLES OFF"
        return "SUBTITLES ON"

    def show_overlay(self, text: str, duration_ms: int = 3000) -> bool:
        if self.ipc is not None:
            return self.ipc.show_text(text, duration_ms)
        return False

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

    def browser_key(self, key: str) -> bool:
        """Forward one media/browser key to the active Chromium window.

        Chromium kiosk already receives keyboard and HID remote keys directly.
        This optional helper lets Spotlight/remote actions drive the official
        page (for example space for YouTube play/pause) through xdotool when
        it is installed.  It never installs packages or requires root.
        """
        if self.mode != "chromium":
            return False
        env = dict(self.env or {})
        display = str(
            env.get("DISPLAY") or env.get("CATFLIX_PLAYER_DISPLAY")
            or getattr(self.availability, "display", "") or ""
        ).strip()
        if not display or display.startswith("wayland:"):
            return False
        xdotool = shutil.which("xdotool", path=env.get("PATH"))
        if not xdotool:
            return False
        env["DISPLAY"] = display
        try:
            result = subprocess.run(
                [xdotool, "key", "--clearmodifiers", str(key)],
                env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                timeout=1.5, check=False,
            )
            return result.returncode == 0
        except Exception:
            return False

    def toggle_pause(self) -> bool:
        """Pause/resume through mpv IPC or VLC rc."""
        if self.mode == "mpv":
            if self.ipc is not None:
                ok = self.ipc.command("cycle", "pause")
                if ok:
                    # Keep immediate overlay feedback in sync before the next
                    # asynchronous property-change event arrives.
                    self.ipc.properties["pause"] = not bool(self.ipc.properties.get("pause"))
                    self.ipc.show_text("PAUSED" if self.ipc.properties["pause"] else "PLAYING", 1400)
                return ok
            return False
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
        """Seek by seconds when the active player supports it."""
        if self.media.is_live:
            return self.position()
        if self.mode == "mpv":
            if self.ipc is not None:
                self.ipc.command("seek", round(float(delta), 3), "relative")
                return self.position()
            return self.position()
        if self.mode != "vlc" or self.media.kind != "movie":
            return self.position()
        current = self.position()
        duration = float(self.media.duration or 0.0)
        target = max(0.0, current + float(delta))
        if duration > 0.0:
            target = min(target, max(0.0, duration - 0.5))
        self._seek_adjust += target - current
        self._send_vlc(f"seek {int(round(max(0.0, float(delta))))}")
        return self.position()

    def seek_absolute(self, target: float) -> float:
        if self.media.is_live:
            return self.position()
        if self.mode == "mpv" and self.ipc is not None:
            value = max(0.0, float(target))
            if self.media.duration > 0:
                value = min(value, max(0.0, float(self.media.duration) - 0.5))
            self.ipc.command("seek", round(value, 3), "absolute")
            return value
        if self.mode == "vlc" and self.media.kind == "movie":
            current = self.position()
            return self.seek_relative(float(target) - current)
        return self.position()

    def set_volume(self, volume: int) -> bool:
        """Set the embedded player volume explicitly."""
        value = max(0, min(130, int(volume)))
        if self.mode == "mpv" and self.ipc is not None:
            ok = self.ipc.command("set_property", "volume", value)
            if ok:
                self._volume = value
            return ok
        if self.mode == "vlc":
            self._volume = value
            self._send_vlc(f"volume {value}")
            return True
        return False

    def adjust_volume(self, delta: int) -> int:
        if self.mode == "mpv" and self.ipc is not None:
            self.ipc.command("add", "volume", int(delta))
            self._volume = max(0, min(130, self._volume + int(delta)))
            self.ipc.show_text(f"VOLUME {self._volume}%", 1600)
            return self._volume
        if self.mode == "vlc":
            self._volume = max(0, min(130, self._volume + int(delta)))
            self._send_vlc(f"volume {self._volume}")
        return self._volume

    def toggle_mute(self) -> bool:
        if self.mode == "mpv" and self.ipc is not None:
            self.ipc.command("cycle", "mute")
            self._muted = not self._muted
            self.ipc.show_text("MUTED" if self._muted else "SOUND ON", 1600)
            return self._muted
        if self.mode == "vlc":
            self._muted = not self._muted
            self._send_vlc("volmute" if self._muted else "volmute")
            return self._muted
        return False

    def set_muted(self, muted: bool) -> bool:
        """Set audio state explicitly for embedded preview sessions."""
        value = bool(muted)
        if self.mode == "mpv" and self.ipc is not None:
            ok = self.ipc.command("set_property", "mute", value)
            if ok:
                self._muted = value
            return ok
        if self.mode == "vlc":
            if value != self._muted:
                self._send_vlc("volmute")
            self._muted = value
            return True
        return False

    def set_paused(self, paused: bool) -> bool:
        """Set pause state explicitly for embedded preview sessions."""
        value = bool(paused)
        if self.mode == "mpv" and self.ipc is not None:
            ok = self.ipc.command("set_property", "pause", value)
            if ok:
                self.ipc.properties["pause"] = value
                now = float(self._clock())
                if value:
                    if self._paused_at is None:
                        self._paused_at = now
                else:
                    if self._paused_at is not None:
                        self._paused_total += max(0.0, now - self._paused_at)
                        self._paused_at = None
            return ok
        if self.mode == "vlc" and value != self.paused():
            self._send_vlc("pause")
            return True
        return False

    def cycle_subtitles(self) -> str:
        if self.mode == "mpv" and self.ipc is not None:
            self.ipc.command("cycle", "sub")
            label = self._mpv_subtitle_text()
            self.ipc.show_text(label, 1800)
            return label
        if self.mode == "vlc":
            self._send_vlc("subtitle")
            return "SUBTITLE TRACK CYCLED"
        return "SUBTITLES UNAVAILABLE"

    def _mpv_subtitle_text(self) -> str:
        ipc = self.ipc
        if ipc is None:
            return "SUBTITLES"
        try:
            tracks = ipc.get_property("track-list", timeout=0.25) or []
        except Exception:
            tracks = []
        sid = ipc.get_property("sid", timeout=0.25)
        subtitles = [
            track for track in tracks
            if isinstance(track, dict) and track.get("type") == "sub"
        ]
        if sid in (None, "no", False) or not subtitles:
            return "SUBTITLES OFF" if subtitles else "NO SUBTITLES"
        selected = next((t for t in subtitles if t.get("selected")), None)
        if selected is None:
            return "SUBTITLES ON"
        title = str(selected.get("title") or selected.get("lang") or "TRACK")
        return f"SUBTITLES: {title.upper()}"

    def list_subtitle_tracks(self):
        ipc = self.ipc
        if ipc is None:
            return []
        try:
            tracks = ipc.get_property("track-list", timeout=0.35) or []
        except Exception:
            tracks = []
        out = [{"id": "off", "label": "Captions Off", "selected": ipc.properties.get("sid") in (None, "no", False)}]
        for track in tracks:
            if not isinstance(track, dict) or track.get("type") != "sub":
                continue
            tid = track.get("id")
            lang = str(track.get("lang") or "").strip()
            title = str(track.get("title") or "").strip()
            forced = bool(track.get("forced"))
            label = title or lang.upper() or f"Track {tid}"
            if lang and title and lang.upper() not in title.upper():
                label = f"{title} [{lang.upper()}]"
            if forced:
                label += " (Forced)"
            out.append({"id": tid, "label": label, "lang": lang, "forced": forced,
                        "selected": bool(track.get("selected"))})
        if len(out) == 1:
            out[0]["label"] = "No subtitles available"
        return out

    def list_audio_tracks(self):
        ipc = self.ipc
        if ipc is None:
            return []
        try:
            tracks = ipc.get_property("track-list", timeout=0.35) or []
        except Exception:
            tracks = []
        out = []
        for track in tracks:
            if not isinstance(track, dict) or track.get("type") != "audio":
                continue
            tid = track.get("id")
            lang = str(track.get("lang") or "").strip()
            title = str(track.get("title") or "").strip()
            label = title or lang.upper() or f"Audio {tid}"
            if lang and title and lang.upper() not in title.upper():
                label = f"{title} [{lang.upper()}]"
            out.append({"id": tid, "label": label, "lang": lang, "selected": bool(track.get("selected"))})
        return out

    def set_subtitle_track(self, track_id):
        if self.ipc is None:
            return False
        value = "no" if str(track_id) in ("off", "no", "none", "") else int(track_id) if str(track_id).isdigit() else track_id
        ok = self.ipc.command("set_property", "sid", value)
        self.show_overlay(self._mpv_subtitle_text(), 1600)
        return ok

    def set_audio_track(self, track_id):
        if self.ipc is None:
            return False
        value = int(track_id) if str(track_id).isdigit() else track_id
        ok = self.ipc.command("set_property", "aid", value)
        self.show_overlay("AUDIO TRACK CHANGED", 1400)
        return ok

    def set_subtitle_delay(self, delta_seconds):
        if self.ipc is None:
            return 0.0
        self.ipc.command("add", "sub-delay", float(delta_seconds))
        try:
            value = float(self.ipc.get_property("sub-delay", timeout=0.25) or 0.0)
        except Exception:
            value = 0.0
        self.show_overlay(f"SUBTITLE DELAY {value:+.1f}s", 1400)
        return value

    def set_audio_delay(self, delta_seconds):
        if self.ipc is None:
            return 0.0
        self.ipc.command("add", "audio-delay", float(delta_seconds))
        try:
            value = float(self.ipc.get_property("audio-delay", timeout=0.25) or 0.0)
        except Exception:
            value = 0.0
        self.show_overlay(f"AUDIO SYNC {value:+.1f}s", 1400)
        return value

    def adjust_subtitle_scale(self, delta):
        if self.ipc is None:
            return 1.0
        self.ipc.command("add", "sub-scale", float(delta))
        try:
            value = float(self.ipc.get_property("sub-scale", timeout=0.25) or 1.0)
        except Exception:
            value = 1.0
        self.show_overlay(f"SUBTITLE SIZE {value:.2f}x", 1400)
        return value

    def subtitle_delay(self):
        if self.ipc is None:
            return 0.0
        try:
            return float(self.ipc.get_property("sub-delay", timeout=0.2) or 0.0)
        except Exception:
            return 0.0

    def audio_delay(self):
        if self.ipc is None:
            return 0.0
        try:
            return float(self.ipc.get_property("audio-delay", timeout=0.2) or 0.0)
        except Exception:
            return 0.0

    def subtitle_scale(self):
        if self.ipc is None:
            return 1.0
        try:
            return float(self.ipc.get_property("sub-scale", timeout=0.2) or 1.0)
        except Exception:
            return 1.0

    def duration(self):
        ipc = self.ipc
        if ipc is not None:
            try:
                value = ipc.get_property("duration", timeout=0.25)
                if value is not None:
                    return max(0.0, float(value))
            except Exception:
                pass
        return max(0.0, float(getattr(self.media, "duration", 0.0) or 0.0))

    def current_audio_track(self):
        for t in self.list_audio_tracks():
            if t.get("selected"):
                return t
        return None

    def current_subtitle_track(self):
        for t in self.list_subtitle_tracks():
            if t.get("selected"):
                return t
        return {"id":"off","label":"Captions Off","selected":True}

    # Compatibility aliases for callers/tests using shorter names.
    def subtitle_tracks(self):
        return self.list_subtitle_tracks()

    def audio_tracks(self):
        return self.list_audio_tracks()

    def set_subtitle(self, track_id):
        return self.set_subtitle_track(track_id)

    def set_subtitle_size(self, scale):
        try:
            return self.adjust_subtitle_scale(float(scale) - self.subtitle_scale())
        except Exception:
            return self.subtitle_scale()

    def stop(self, timeout: float = 3.0) -> None:
        self._stopped_by_user = True
        if self.ipc is not None:
            try:
                self.ipc.command("quit", timeout=0.5)
            except Exception:
                pass
            self.ipc.close()
            self.ipc = None
        proc = self.proc
        if proc is None:
            self._unlink_ipc_socket()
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
        self._unlink_ipc_socket()

    def _unlink_ipc_socket(self) -> None:
        if not self.ipc_path:
            return
        try:
            if os.path.exists(self.ipc_path):
                os.unlink(self.ipc_path)
        except OSError:
            pass

    def close(self) -> None:
        self.stop()
        stream = getattr(self.proc, "stdin", None) if self.proc is not None else None
        if stream is not None:
            try:
                stream.close()
            except Exception:
                pass

    def result(self, *, stopped_by_user: Optional[bool] = None) -> PlaybackResult:
        """Return an honest result from process state, IPC state and position."""
        code = self.poll()
        stopped = self._stopped_by_user if stopped_by_user is None else bool(stopped_by_user)
        position = self.position()
        duration = float(self.media.duration or 0.0)
        eof = bool(self._eof) or bool(self.ipc is not None and self.ipc.properties.get("eof-reached"))
        finished = bool(
            self.media.kind == "movie" and not stopped
            and ((code == 0 and eof) or (eof and code is None) or (code == 0 and duration > 0.0 and position >= max(0.0, duration - 3.0)))
        )
        if stopped:
            # A natural EOF can arrive just before the user stops.
            status = "completed" if (finished and eof and code in (0, None)) else "stopped"
            error = ""
        elif self._ipc_error:
            status = "failed"
            error = self._ipc_error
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


# ---------------------------------------------------------------------------
# Persistent mpv host for television channel switching
# ---------------------------------------------------------------------------


class MpvHost:
    """One long-lived idle mpv process reused for channel changes.

    The host stays alive between channels with an empty black fullscreen
    window.  Changing channels uses ``loadfile`` over the same IPC socket so
    the player wrapper/VT handoff starts only once and decoding never overlaps.
    """

    def __init__(
        self,
        *,
        env: Optional[Mapping[str, str]] = None,
        availability: Optional[PlayerAvailability] = None,
        socket_dir: Optional[str] = None,
        popen: Any = None,
        clock: Any = time.monotonic,
    ) -> None:
        self.env = dict(os.environ if env is None else env)
        self.availability = availability or detect_player("mpv", env=self.env, socket_dir=socket_dir)
        self._popen = popen or subprocess.Popen
        self._clock = clock
        self.proc: Any = None
        self.ipc: Optional[MpvIpc] = None
        self.ipc_path = ""
        self.error = ""
        self.media: Optional[PlaybackMedia] = None
        self.command: list[str] = []
        self._end_reason = ""
        self._file_loaded = False
        self._pending_overlay = ""
        self._last_position = 0.0
        self._loaded_at = 0.0
        self._buffering = False
        self._volume = 100
        self._muted = False
        self._sid = None
        self._started_at: Optional[float] = None
        self._paused_at: Optional[float] = None
        self._paused = False
        self._return_code: Optional[int] = None

    def start(self) -> bool:
        if os.geteuid() == 0:
            self.error = "ROOT LAUNCH BLOCKED"
            return False
        if not self.availability.available or not self.availability.executable:
            self.error = self.availability.reason or "MPV UNAVAILABLE"
            return False
        self.ipc_path = _new_ipc_path(self.env, "mpvhost")
        try:
            if os.path.exists(self.ipc_path):
                os.unlink(self.ipc_path)
        except OSError:
            pass
        self.command = [self.availability.executable]
        self.command.extend(_mpv_common_args(self.env, ipc_socket=self.ipc_path, idle=True))
        child_env = _mpv_ctx_env(self.env, self.availability.display)
        try:
            self.proc = self._popen(
                self.command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
                env=child_env,
            )
        except Exception as exc:
            self.proc = None
            self.error = f"{type(exc).__name__}: {exc}"
            return False
        ipc = MpvIpc(self.ipc_path, connect_timeout=5.0)
        if not ipc.connect():
            self.error = ipc.error or "MPV IPC CONNECTION FAILED"
            # Keep process handle so close() can reap it.
            self.terminate()
            return False
        self.ipc = ipc
        for idx, name in enumerate(
            ("pause", "time-pos", "duration", "eof-reached", "paused-for-cache",
             "volume", "mute", "sid", "idle-active", "core-idle", "media-title"), start=1,
        ):
            ipc.observe(name, idx)
        self._started_at = float(self._clock())
        return True

    def alive(self) -> bool:
        if self.proc is None:
            return False
        try:
            code = self.proc.poll()
        except Exception:
            code = None
        if code is not None:
            self._return_code = int(code)
            return False
        return True

    def load(self, media: PlaybackMedia, *, overlay: str = "") -> bool:
        """Switch the persistent host to one media item."""
        ipc = self.ipc
        if ipc is None or not self.alive():
            return False
        self.media = media
        self._end_reason = ""
        self._file_loaded = False
        self._last_position = 0.0
        self.error = ""
        self._pending_overlay = ""
        self._buffering = False
        self._loaded_at = float(self._clock())
        source = media.source
        if not source:
            self.error = "NO MEDIA SOURCE"
            return False
        options = ""
        if not media.is_live and media.start_position >= 0.5 and media.seekable:
            options = f"start={float(media.start_position):.2f}"
        args: List[Any] = ["loadfile", source, "replace", -1]
        if options:
            args.append(options)
        ok = ipc.command(*args, timeout=1.5)
        if not ok:
            self.error = "MPV LOADFILE FAILED"
            return False
        if media.subtitle_file:
            ipc.send_command("sub-add", media.subtitle_file, "select")
        elif media.subtitle_off:
            ipc.send_command("set_property", "sid", "no")
        ipc.send_command("set_property", "pause", False)
        self._paused = False
        if overlay:
            self._pending_overlay = overlay
            ipc.show_text(overlay, 3500)
        return True

    def stop_media(self) -> None:
        """Stop decoding but keep the black fullscreen host window alive."""
        if self.ipc is not None:
            self.ipc.command("stop", timeout=0.8)
        self.media = None
        self._file_loaded = False
        self._end_reason = "stop"

    def drain_events(self) -> List[Dict[str, Any]]:
        ipc = self.ipc
        if ipc is None:
            return []
        events = ipc.drain_events()
        for event in events:
            if str(event.get("event") or "") == "end-file":
                self._end_reason = str(event.get("reason") or "")
                if self._end_reason == "error" and not self.error:
                    self.error = "VIDEO PLAYBACK ERROR"
            elif str(event.get("event") or "") in ("file-loaded", "playback-restart"):
                self._file_loaded = True
                if self._pending_overlay:
                    ipc.show_text(self._pending_overlay, 3500)
                    self._pending_overlay = ""
        props = ipc.properties
        raw_pos = props.get("time-pos")
        if raw_pos is not None:
            try:
                self._last_position = max(0.0, float(raw_pos))
            except (TypeError, ValueError):
                pass
        self._buffering = bool(props.get("paused-for-cache") or props.get("core-idle"))
        if props.get("volume") is not None:
            try:
                self._volume = int(round(float(props.get("volume"))))
            except (TypeError, ValueError):
                pass
        self._muted = bool(props.get("mute"))
        if props.get("sid") is not None:
            self._sid = props.get("sid")
        if "pause" in props:
            self._paused = bool(props.get("pause"))
        return events

    def end_reason(self) -> str:
        self.drain_events()
        if self._end_reason:
            return self._end_reason
        ipc = self.ipc
        if ipc is not None and ipc.properties.get("eof-reached"):
            return "eof"
        if ipc is not None and ipc.properties.get("idle-active") and self.media is not None:
            return "idle"
        return ""

    def is_idle(self) -> bool:
        ipc = self.ipc
        return bool(ipc is not None and ipc.properties.get("idle-active"))

    def pending_eof(self) -> bool:
        ipc = self.ipc
        return bool(ipc is not None and ipc.properties.get("eof-reached"))

    def position(self) -> float:
        ipc = self.ipc
        if ipc is None:
            return 0.0
        value = ipc.properties.get("time-pos")
        if value is None:
            return max(0.0, self._last_position)
        try:
            return max(0.0, float(value))
        except (TypeError, ValueError):
            return 0.0

    def paused(self) -> bool:
        ipc = self.ipc
        if ipc is not None and "pause" in ipc.properties:
            return bool(ipc.properties.get("pause"))
        return bool(self._paused)

    def buffering(self) -> bool:
        self.drain_events()
        return bool(self._buffering)

    def volume(self) -> int:
        return int(self._volume)

    def muted(self) -> bool:
        return bool(self._muted)

    def toggle_pause(self) -> bool:
        if self.ipc is None:
            return False
        ok = self.ipc.command("cycle", "pause")
        if ok:
            self._paused = not bool(self._paused)
            self.ipc.properties["pause"] = self._paused
            self.ipc.show_text("PAUSED" if self._paused else "PLAYING", 1400)
        return ok

    def seek_relative(self, delta: float) -> bool:
        if self.ipc is None:
            return False
        return self.ipc.command("seek", round(float(delta), 3), "relative")

    def seek_absolute(self, target: float) -> bool:
        if self.ipc is None:
            return False
        return self.ipc.command("seek", round(max(0.0, float(target)), 3), "absolute")

    def adjust_volume(self, delta: int) -> int:
        if self.ipc is not None:
            self.ipc.command("add", "volume", int(delta), timeout=0.5)
            self._volume = max(0, min(130, self._volume + int(delta)))
            self.ipc.show_text(f"VOLUME {self._volume}%", 1600)
        return self._volume

    def toggle_mute(self) -> bool:
        if self.ipc is not None:
            self.ipc.command("cycle", "mute", timeout=0.5)
            self._muted = not self._muted
            self.ipc.show_text("MUTED" if self._muted else "SOUND ON", 1600)
        return self._muted

    def cycle_subtitles(self) -> str:
        if self.ipc is None:
            return "SUBTITLES UNAVAILABLE"
        self.ipc.command("cycle", "sub", timeout=0.5)
        label = self._subtitle_text()
        self.ipc.show_text(label, 1800)
        return label

    def _subtitle_text(self) -> str:
        ipc = self.ipc
        if ipc is None:
            return "SUBTITLES"
        tracks = ipc.get_property("track-list", timeout=0.25) or []
        subtitles = [t for t in tracks if isinstance(t, dict) and t.get("type") == "sub"]
        sid = ipc.properties.get("sid")
        if not subtitles:
            return "NO SUBTITLES"
        if sid in (None, "no", False):
            return "SUBTITLES OFF"
        selected = next((t for t in subtitles if t.get("selected")), None)
        if selected is None:
            return "SUBTITLES ON"
        title = str(selected.get("title") or selected.get("lang") or "TRACK")
        return f"SUBTITLES: {title.upper()}"

    def show_text(self, text: str, duration_ms: int = 3000) -> bool:
        if self.ipc is None:
            return False
        return self.ipc.show_text(text, duration_ms)

    def terminate(self) -> None:
        proc = self.proc
        if proc is not None and self.alive():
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
                proc.wait(timeout=2.0)
            except Exception:
                try:
                    if pid:
                        os.killpg(os.getpgid(int(pid)), signal.SIGKILL)
                    else:
                        proc.kill()
                except Exception:
                    pass
                try:
                    proc.wait(timeout=1.0)
                except Exception:
                    pass
        self._unlink_ipc_socket()

    def _unlink_ipc_socket(self) -> None:
        if not self.ipc_path:
            return
        try:
            if os.path.exists(self.ipc_path):
                os.unlink(self.ipc_path)
        except OSError:
            pass

    def close(self) -> None:
        if self.ipc is not None:
            try:
                self.ipc.command("quit", timeout=0.5)
            except Exception:
                pass
            self.ipc.close()
            self.ipc = None
        self.terminate()
        if self.ipc_path:
            try:
                if os.path.exists(self.ipc_path):
                    os.unlink(self.ipc_path)
            except OSError:
                pass


# ---------------------------------------------------------------------------
# Read-only SSHFS movie access (no full movie copy)
# ---------------------------------------------------------------------------


class SshfsMount:
    """Read-only SSHFS mount of the R510 movie library.

    Streaming a movie through a read-only FUSE mount lets mpv seek, read
    subtitles and decode directly without copying the whole file to Kali.
    """

    def __init__(
        self,
        ssh_host: str,
        remote_root: str,
        *,
        env: Optional[Mapping[str, str]] = None,
        mount_root: str = "",
        sshfs_bin: Optional[str] = None,
        timeout: float = 12.0,
        identity_file: Optional[str] = None,
        remote_user: Optional[str] = None,
    ) -> None:
        self.host = str(ssh_host or "").strip()
        self.remote_root = str(remote_root or "").strip() or "/"
        self.env = dict(os.environ if env is None else env)
        self.identity_file = (
            _env_expanduser(identity_file, self.env) if identity_file else r510_media_key_path(self.env)
        )
        self.remote_user = str(remote_user if remote_user is not None else r510_media_user(self.env)).strip()
        self.timeout = max(1.0, float(timeout))
        self.mount_root = (
            mount_root
            or _env_value(self.env, SSHFS_MOUNT_ENV)
            or os.path.join(os.path.expanduser("~"), ".cache", "catflix", "sshfs")
        )
        self.sshfs_bin = sshfs_bin or _env_value(self.env, SSHFS_BIN_ENV) or shutil.which("sshfs") or ""
        digest = hashlib.sha1(f"{self.host}:{self.remote_root}".encode("utf-8")).hexdigest()[:10]
        safe_host = "".join(ch for ch in self.host if ch.isalnum() or ch in "._-")[:24] or "r510"
        self.mountpoint = os.path.join(
            os.path.abspath(os.path.expanduser(self.mount_root)), f"{safe_host}-{digest}",
        )
        self.mounted = False
        self.error = ""
        self._we_mounted = False

    def is_mounted(self) -> bool:
        try:
            with open("/proc/self/mountinfo", "r", encoding="utf-8", errors="replace") as handle:
                target = os.path.abspath(self.mountpoint)
                for line in handle:
                    parts = line.split()
                    if len(parts) > 4 and parts[4] == target:
                        return True
        except OSError:
            return False
        return False

    def adopt_if_mounted(self) -> bool:
        """Adopt an existing read-only mount without creating a new SSH session."""
        try:
            if self.is_mounted():
                self.mounted = True
                self._we_mounted = False
                return True
        except Exception:
            pass
        return False

    def health_check(self, timeout: float = 2.0) -> bool:
        """Bounded probe so a stale FUSE mount cannot block the Guide."""
        try:
            if not self.is_mounted():
                self.mounted = False
                return False
        except Exception:
            return False
        result: Dict[str, bool] = {}
        done = threading.Event()

        def probe() -> None:
            try:
                with os.scandir(self.mountpoint) as entries:
                    next(entries, None)
                result["ok"] = True
            except Exception:
                result["ok"] = False
            finally:
                done.set()

        threading.Thread(target=probe, name="catflix-sshfs-health", daemon=True).start()
        done.wait(max(0.2, float(timeout)))
        healthy = bool(result.get("ok", False))
        if not healthy:
            self.mounted = False
        return healthy

    def mount(self) -> str:
        if not self.host or not self.sshfs_bin:
            self.error = "SSHFS NOT AVAILABLE"
            return ""
        if self.is_mounted():
            self.mounted = True
            return self.mountpoint
        if not self.identity_file or not os.path.isfile(self.identity_file):
            # Never fall back to another identity, especially Borg backup keys.
            self.error = "DEDICATED MEDIA KEY NOT FOUND"
            return ""
        try:
            os.makedirs(self.mountpoint, mode=0o700, exist_ok=True)
        except OSError as exc:
            self.error = f"SSHFS MOUNT DIR FAILED: {type(exc).__name__}"
            return ""
        options_parts = [
            "BatchMode=yes", "ConnectTimeout=8", "ro", "reconnect",
            "ServerAliveInterval=15", "ServerAliveCountMax=3",
            "StrictHostKeyChecking=yes",
            f"IdentityFile={self.identity_file}", "IdentitiesOnly=yes",
            "kernel_cache",
        ]
        options = ",".join(options_parts)
        target = self.host
        if self.remote_user and "@" not in target:
            target = f"{self.remote_user}@{target}"
        cmd = [self.sshfs_bin, f"{target}:{self.remote_root}", self.mountpoint, "-o", options]
        child_env = dict(self.env)
        try:
            proc = subprocess.run(
                cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                timeout=self.timeout, env=child_env, text=True,
            )
        except subprocess.TimeoutExpired:
            self.error = "SSHFS MOUNT TIMED OUT"
            self._cleanup_failed_mount()
            return ""
        except OSError as exc:
            self.error = f"SSHFS FAILED: {type(exc).__name__}"
            return ""
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip().splitlines()
            self.error = "SSHFS MOUNT FAILED" + (f": {detail[-1][:80]}" if detail else "")
            self._cleanup_failed_mount()
            return ""
        self.mounted = True
        self._we_mounted = True
        return self.mountpoint

    def local_path(self, remote_path: str) -> str:
        """Map one validated remote media path into the mounted library."""
        root = os.path.abspath(os.path.normpath(self.remote_root))
        target = os.path.abspath(os.path.normpath(str(remote_path or "")))
        if target == root:
            return self.mountpoint
        prefix = root.rstrip("/") + "/"
        if not target.startswith(prefix):
            raise ValueError("Remote path is outside the mounted library")
        relative = target[len(prefix):]
        candidate = os.path.abspath(os.path.join(self.mountpoint, relative))
        if not candidate.startswith(os.path.abspath(self.mountpoint) + os.sep):
            raise ValueError("Remote path escaped the mount")
        return candidate

    def _cleanup_failed_mount(self) -> None:
        try:
            os.rmdir(self.mountpoint)
        except OSError:
            pass

    def unmount(self, force: bool = False) -> None:
        if not self.mounted and not self.is_mounted():
            return
        self.mounted = False
        if not self._we_mounted and not force:
            return
        self._we_mounted = False
        for binary in ("fusermount3", "fusermount"):
            found = shutil.which(binary)
            if not found:
                continue
            try:
                subprocess.run(
                    [found, "-u", self.mountpoint], stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=6.0,
                )
                if not self.is_mounted():
                    return
            except Exception:
                continue
        try:
            subprocess.run(
                ["umount", self.mountpoint], stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=6.0,
            )
        except Exception:
            pass


def discover_r510_lan_host(
    configured_host: str = "r510",
    env: Optional[Mapping[str, str]] = None,
    timeout: float = 1.5,
) -> str:
    """Find the R510 LAN address for a host alias, without authenticating.

    An explicit ``CATFLIX_R510_LAN_HOST`` always wins.  Otherwise the local
    Tailscale status (a local read-only query) supplies the direct endpoint
    when it is a private LAN IPv4 address.  Host-key verification stays
    strict; this only chooses the network address.
    """
    env_map = os.environ if env is None else env
    explicit = str(env_map.get(R510_LAN_HOST_ENV, "") or "").strip()
    if explicit:
        return explicit
    if str(env_map.get(R510_LAN_DISCOVERY_ENV, "") or "").strip().lower() in ("0", "false", "no", "off"):
        return ""
    target = str(configured_host or "").strip().lower().rstrip(".")
    if not target:
        return ""
    try:
        ipaddress.ip_address(target)
        return ""
    except ValueError:
        pass
    binary = shutil.which("tailscale")
    if not binary:
        return ""
    try:
        proc = subprocess.run(
            [binary, "status", "--json"], stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, timeout=max(0.2, float(timeout)), env=dict(env_map),
        )
        data = json.loads(proc.stdout or "{}")
    except Exception:
        return ""
    peers = data.get("Peer") or {}
    if not isinstance(peers, dict):
        return ""
    cgnat = ipaddress.ip_network("100.64.0.0/10")
    for peer in peers.values():
        if not isinstance(peer, dict):
            continue
        names = {
            str(peer.get("HostName") or "").strip().lower(),
            str(peer.get("DNSName") or "").strip().lower().rstrip("."),
        }
        if target not in names and not any(name.startswith(target + ".") for name in names if name):
            continue
        endpoints = [peer.get("CurAddr")]
        endpoints.extend(peer.get("Endpoints") or [])
        for endpoint in endpoints:
            raw = str(endpoint or "").strip()
            if not raw:
                continue
            host = raw.rsplit(":", 1)[0] if raw.count(":") == 1 else raw
            host = host.strip("[]")
            try:
                address = ipaddress.ip_address(host)
            except ValueError:
                continue
            if address.version != 4 or not address.is_private or address in cgnat:
                continue
            return str(address)
    return ""


def r510_host_candidates(
    configured_host: str = "r510",
    env: Optional[Mapping[str, str]] = None,
) -> List[str]:
    """Order media hosts LAN first, then the existing SSH/Tailscale alias."""
    env_map = os.environ if env is None else env
    hosts: List[str] = []
    for value in (discover_r510_lan_host(configured_host, env_map), configured_host):
        clean = str(value or "").strip()
        if clean and clean not in hosts:
            hosts.append(clean)
    return hosts or ["r510"]


def _mount_is_healthy(mount: Any, deep: bool = True) -> bool:
    try:
        if not bool(mount.is_mounted()):
            return False
        if deep:
            checker = getattr(mount, "health_check", None)
            if callable(checker):
                return bool(checker())
        return True
    except Exception:
        return False


class PersistentMediaMount:
    """One shared read-only R510 connection with health/recovery backoff.

    The connection tries a reachable LAN address first (strict host-key
    checking), keeps the existing SSH/Tailscale alias as fallback, and adopts
    an already healthy mount so highlighting channels never re-authenticates.
    Failed mounts use one global backoff for all sections; concurrent callers
    share one in-flight mount attempt.
    """

    BACKOFF_SECONDS: Tuple[float, ...] = (2.0, 4.0, 8.0, 15.0, 30.0, 60.0)
    AUTH_BACKOFF_SECONDS = 60.0

    def __init__(
        self,
        configured_host: str,
        remote_root: str,
        *,
        hosts: Optional[Sequence[str]] = None,
        env: Optional[Mapping[str, str]] = None,
        mount_root: str = "",
        sshfs_bin: Optional[str] = None,
        timeout: float = 8.0,
        identity_file: Optional[str] = None,
        remote_user: Optional[str] = None,
    ) -> None:
        self.env = dict(os.environ if env is None else env)
        self.configured_host = str(configured_host or "r510").strip() or "r510"
        self.remote_root = str(remote_root or "").strip() or "/"
        self.identity_file = (
            _env_expanduser(identity_file, self.env) if identity_file else r510_media_key_path(self.env)
        )
        self.remote_user = str(remote_user if remote_user is not None else r510_media_user(self.env)).strip()
        self.hosts = [str(h).strip() for h in (hosts or r510_host_candidates(self.configured_host, self.env)) if str(h).strip()]
        if not self.hosts:
            self.hosts = [self.configured_host]
        self.mount_root = mount_root
        self.sshfs_bin = sshfs_bin
        self.timeout = max(1.0, float(timeout))
        self._lock = threading.RLock()
        self.mount: Any = None
        self.host = ""
        self.transport = ""
        self.state = "disconnected"
        self.error = ""
        self.failures = 0
        self.retry_after = 0.0
        self._last_deep_check = 0.0

    def _new_mount(self, host: str) -> Any:
        kwargs: Dict[str, Any] = {
            "env": self.env,
            "mount_root": self.mount_root,
            "timeout": self.timeout,
            "identity_file": self.identity_file,
            "remote_user": self.remote_user,
        }
        if self.sshfs_bin:
            kwargs["sshfs_bin"] = self.sshfs_bin
        return SshfsMount(host, self.remote_root, **kwargs)

    def _transport_for_host(self, host: str) -> str:
        value = str(host or "").strip()
        try:
            address = ipaddress.ip_address(value)
        except ValueError:
            return "TAILSCALE" if value == self.configured_host else "SSH"
        if address.version == 4:
            if address in ipaddress.ip_network("100.64.0.0/10"):
                return "TAILSCALE"
            if address.is_private:
                return "LAN"
        return "SSH"


    @staticmethod
    def _adopt(candidate: Any) -> bool:
        adopter = getattr(candidate, "adopt_if_mounted", None)
        try:
            if callable(adopter):
                return bool(adopter())
            if bool(candidate.is_mounted()):
                candidate.mounted = True
                candidate._we_mounted = False
                return True
        except Exception:
            pass
        return False

    @staticmethod
    def _release(candidate: Any, force: bool = False) -> None:
        if candidate is None:
            return
        try:
            try:
                candidate.unmount(force=True if force else False)
            except TypeError:
                candidate.unmount()
        except Exception:
            pass

    def _set_connected(self, candidate: Any, host: str) -> Any:
        self.mount = candidate
        self.host = host
        self.transport = self._transport_for_host(host)
        self.state = "connected"
        self.error = ""
        self.failures = 0
        self.retry_after = 0.0
        self._last_deep_check = time.monotonic()
        return candidate

    def _record_failure(self, error: str) -> None:
        now = time.monotonic()
        self.failures += 1
        delay = self.BACKOFF_SECONDS[min(self.failures - 1, len(self.BACKOFF_SECONDS) - 1)]
        lowered = str(error or "").lower()
        if any(marker in lowered for marker in (
            "auth", "permission denied", "publickey", "requires an additional check",
            "host key", "realpath",
        )):
            delay = max(delay, self.AUTH_BACKOFF_SECONDS)
        self.retry_after = now + delay
        self.state = "unavailable"
        self.error = str(error or "R510 library unavailable")

    def acquire(self) -> Any:
        with self._lock:
            now = time.monotonic()
            if self.mount is not None:
                deep = (now - self._last_deep_check) >= 2.0
                if _mount_is_healthy(self.mount, deep):
                    if deep:
                        self._last_deep_check = now
                    self.state = "connected"
                    self.error = ""
                    return self.mount
                old = self.mount
                self.mount = None
                self.host = ""
                self.transport = ""
                self.state = "recovering"
                self.error = "R510 connection lost"
                self._release(old, force=True)
            if now < self.retry_after:
                return None
            self.state = "connecting"
            candidates = [(host, self._new_mount(host)) for host in self.hosts]
            # Adopt an existing healthy mount first: no new SSH authentication.
            for host, candidate in candidates:
                if self._adopt(candidate):
                    if _mount_is_healthy(candidate, True):
                        return self._set_connected(candidate, host)
                    self._release(candidate, force=True)
            last_error = "R510 library unavailable"
            for host, candidate in candidates:
                try:
                    mounted = candidate.mount()
                except Exception as exc:
                    mounted = ""
                    candidate.error = f"SSHFS FAILED: {type(exc).__name__}"
                if mounted and _mount_is_healthy(candidate, True):
                    return self._set_connected(candidate, host)
                last_error = str(getattr(candidate, "error", "") or last_error)
                if mounted:
                    self._release(candidate, force=True)
            self._record_failure(last_error)
            return None

    def check_health(self) -> bool:
        """Background health probe; drop a dead mount so recovery can run."""
        with self._lock:
            if self.mount is None:
                return True
            if _mount_is_healthy(self.mount, True):
                self._last_deep_check = time.monotonic()
                self.state = "connected"
                return True
            old = self.mount
            self.mount = None
            self.host = ""
            self.transport = ""
            self.state = "recovering"
            self.error = "R510 connection lost"
            self._release(old, force=True)
            return False

    def retry_now(self) -> Any:
        """Explicit user retry from Settings; bypasses the current backoff."""
        with self._lock:
            self.retry_after = 0.0
            self.failures = 0
            if self.mount is not None:
                if _mount_is_healthy(self.mount, True):
                    return self._set_connected(self.mount, self.host)
                old = self.mount
                self.mount = None
                self.host = ""
                self.transport = ""
                self._release(old, force=True)
            self.state = "disconnected"
            self.error = ""
            return self.acquire()

    def status(self) -> Dict[str, Any]:
        """Non-blocking snapshot for Settings and diagnostics."""
        with self._lock:
            now = time.monotonic()
            state = self.state
            connected = bool(self.mount is not None and state == "connected")
            retry_in = max(0.0, float(self.retry_after) - now)
            if state == "unavailable" and retry_in > 0.0:
                label = f"UNAVAILABLE · RETRY {int(max(1, round(retry_in)))}S"
            elif state == "unavailable":
                label = "UNAVAILABLE · RETRY READY"
            elif state == "connected":
                label = f"CONNECTED · {self.transport or 'READY'}"
            elif state == "connecting":
                label = "CONNECTING"
            elif state == "recovering":
                label = "RECONNECTING"
            else:
                label = "NOT CONNECTED"
            return {
                "state": state,
                "connected": connected,
                "host": self.host if connected else "",
                "transport": self.transport if connected else "",
                "label": label,
                "error": self.error,
                "failures": int(self.failures),
                "retry_in": round(retry_in, 1),
                "read_only": True,
                "dedicated_key": bool(self.identity_file),
                "identity": "DEDICATED KEY" if self.identity_file else "",
            }

    def close(self) -> None:
        with self._lock:
            old = self.mount
            self.mount = None
            self.host = ""
            self.transport = ""
            self.state = "disconnected"
            if old is not None:
                # Only release mounts this process created; adopted mounts stay.
                self._release(old, force=False)


# ---------------------------------------------------------------------------
# Native media helpers
# ---------------------------------------------------------------------------


def live_media_for_channel(channel: Any, mode: str = "mpv") -> Tuple[Optional[PlaybackMedia], str]:
    """Return a native-playback media item for an authorized live channel.

    Only the verified public TV channels (CH 34-37) are supported.  CH 47
    Aviation remains the authorized still-image camera and official viewing
    pages, never remapped.  Synthetic test sources stay in ASCII mode because
    they are not real media streams.
    """
    channel_id = str(getattr(channel, "id", "") or "")
    from channels import LIVE_KEYS

    if channel_id not in LIVE_KEYS:
        if channel_id == "aviation_live":
            return None, "CH 47 AVIATION IS A STILL-IMAGE CAMERA; PRESS Y FOR OFFICIAL VIEWING PAGE"
        return None, "NATIVE LIVE PLAYBACK IS AVAILABLE FOR CH 34-37 ONLY"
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
        return None, "SYNTHETIC LIVE TEST SOURCE IS ASCII VIDEO TEST MODE ONLY"
    url = str(getattr(source, "url", "") or "")
    if not url.lower().startswith(("http://", "https://")):
        return None, "LIVE SOURCE DOES NOT SUPPORT NATIVE PLAYBACK"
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
            channel_key=channel_id,
            seekable=False,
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
    pw = min(72, max(32, w - 4))
    content_rows = 4 + total + 9  # header + modes + details/notes/hints
    ph = min(max(15, content_rows), max(10, h - 2))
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
            status = "READY (EXPERIMENTAL)"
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
    detail_y = current_y + 2
    if detail_y < py + ph - 2:
        for offset, line in enumerate(_wrap_lines(detail, inner_w, 2)):
            y = detail_y + offset
            if y >= py + ph - 3:
                break
            frame.text(px + 2, y, line, SKY, max_width=inner_w)
    note_y = py + ph - 4
    if note_y > detail_y + 1:
        frame.text(px + 2, note_y, _clip("PREFERENCE SAVED. NATIVE PLAYBACK NEVER FALLS BACK TO ASCII AUTOMATICALLY.", inner_w), DIM, max_width=inner_w)
    hint = "↑↓ CHOOSE  ENTER APPLY  ESC BACK" if not ascii_only else "^v CHOOSE  ENTER APPLY  ESC BACK"
    if py + ph - 2 < py + ph:
        frame.text(px + 2, py + ph - 2, _clip(hint, inner_w), CYAN, max_width=inner_w)


__all__ = [
    "DEFAULT_PLAYBACK_MODE",
    "MPV_BIN_ENV",
    "MpvHost",
    "MpvIpc",
    "NATIVE_MODES",
    "PLAYBACK_DESCRIPTIONS",
    "PLAYBACK_LABELS",
    "PLAYBACK_MODES",
    "PLAYBACK_SHORT_LABELS",
    "PlaybackMedia",
    "PlaybackResult",
    "PersistentMediaMount",
    "PlaybackSession",
    "PlayerAvailability",
    "DEFAULT_R510_MEDIA_KEY",
    "DEFAULT_R510_MEDIA_USER",
    "R510_LAN_DISCOVERY_ENV",
    "R510_LAN_HOST_ENV",
    "R510_MEDIA_KEY_ENV",
    "R510_MEDIA_USER_ENV",
    "SshfsMount",
    "discover_r510_lan_host",
    "r510_host_candidates",
    "r510_media_key_path",
    "r510_media_user",
    "browser_uri",
    "build_command",
    "detect_all_players",
    "detect_hardware_decode",
    "detect_player",
    "draw_playback_chooser",
    "hardware_decode_summary",
    "is_native_mode",
    "live_media_for_channel",
    "normalize_playback_mode",
    "valid_playback_mode",
]

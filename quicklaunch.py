"""MattFlix QuickLaunch: triple-click the Spotlight Top button at an idle prompt.

QuickLaunch is a lightweight, unprivileged shell integration for the physical
Kali console (tty4 by default).  A small listener owns only the Spotlight
pointer interface while zsh is idle at the prompt.  Three Top-button presses
within 1000 ms make the listener release the device and notify the shell
integration through a pipe.  The shell then runs MattFlix --eco directly in the
foreground, never by injecting keystrokes into the terminal.

Safety model:
* Disabled unless the explicit enable-state file exists.
* Only the configured physical TTY is targeted (default /dev/tty4).
* SSH, tmux, screen, Freebuff/Codebuff, XRDP and graphical X/Wayland environments are rejected.
* The shell must own the terminal foreground process group and be alive.
* An existing MattFlix/VulnWatch process or another QuickLaunch listener
  prevents launch/start; the listener lock prevents duplicate listeners.
* Spotlight discovery/validation/reconnect comes from spotlight.py; only the
  pointer role is opened, and the grab is released before notifying the shell.
* Gesture timing uses monotonic time; movement, releases, repeats, incomplete
  gestures, slow clicks and duplicate press events are ignored.
"""

from __future__ import annotations

import fcntl
import os
import queue
import signal
import tempfile
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, TextIO, Tuple

from spotlight import (
    BTN_LEFT,
    SpotlightInput,
    spotlight_diagnostics_lines,
)

DEFAULT_TTY = "/dev/tty4"
DEFAULT_WINDOW_MS = 1000
DEFAULT_DUPLICATE_MS = 25
DEFAULT_STATE_NAME = os.path.join("catflix", "quicklaunch.enabled")
DEFAULT_LOCK_NAME = "catflix-quicklaunch.lock"
FORBIDDEN_ENV_VARS = (
    "TMUX", "SSH_CONNECTION", "SSH_TTY", "FREEBUFF", "CODEBUFF", "STY",
    "XRDP_SESSION", "DISPLAY", "WAYLAND_DISPLAY",
)


def _env(env: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    return dict(os.environ if env is None else env)


def default_state_file(env: Optional[Dict[str, str]] = None) -> str:
    source = _env(env)
    override = (source.get("CATFLIX_QUICKLAUNCH_STATE_FILE") or "").strip()
    if override:
        return os.path.abspath(os.path.expanduser(override))
    base = source.get("XDG_CONFIG_HOME") or os.path.join(source.get("HOME", os.path.expanduser("~")), ".config")
    return os.path.join(os.path.expanduser(base), DEFAULT_STATE_NAME)


def default_lock_file(env: Optional[Dict[str, str]] = None) -> str:
    source = _env(env)
    override = (source.get("CATFLIX_QUICKLAUNCH_LOCK_FILE") or "").strip()
    if override:
        return os.path.abspath(os.path.expanduser(override))
    runtime = source.get("XDG_RUNTIME_DIR") or os.path.join(source.get("HOME", os.path.expanduser("~")), ".cache")
    return os.path.join(os.path.expanduser(runtime), DEFAULT_LOCK_NAME)


def default_target_tty(env: Optional[Dict[str, str]] = None) -> str:
    source = _env(env)
    override = (source.get("CATFLIX_QUICKLAUNCH_TTY") or "").strip()
    return override or DEFAULT_TTY


def is_enabled(state_file: Optional[str] = None, env: Optional[Dict[str, str]] = None) -> bool:
    path = state_file or default_state_file(env)
    return os.path.isfile(path)


def enable_quicklaunch(state_file: Optional[str] = None, env: Optional[Dict[str, str]] = None) -> str:
    path = state_file or default_state_file(env)
    directory = os.path.dirname(path) or "."
    os.makedirs(directory, exist_ok=True)
    fd, temp_path = tempfile.mkstemp(prefix=".quicklaunch-", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write("enabled\n")
            handle.flush()
            try:
                os.fsync(handle.fileno())
            except OSError:
                pass
        os.replace(temp_path, path)
    except Exception:
        try:
            os.unlink(temp_path)
        except OSError:
            pass
        raise
    return path


def disable_quicklaunch(
    state_file: Optional[str] = None,
    lock_file: Optional[str] = None,
    env: Optional[Dict[str, str]] = None,
    proc_root: str = "/proc",
) -> Tuple[str, Optional[int]]:
    path = state_file or default_state_file(env)
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass
    stopped = stop_active_listener(lock_file or default_lock_file(env), proc_root=proc_root)
    return path, stopped


def environment_block_reason(env: Optional[Dict[str, str]] = None) -> Optional[str]:
    source = _env(env)
    for key in FORBIDDEN_ENV_VARS:
        if (source.get(key) or "").strip():
            return f"blocked environment: {key} is set"
    return None


def tty_matches(tty_path: str, expected_tty: Optional[str] = None, env: Optional[Dict[str, str]] = None) -> bool:
    target = expected_tty or default_target_tty(env)
    try:
        return os.path.realpath(tty_path) == os.path.realpath(target)
    except OSError:
        return tty_path == target


def _read_cmdline(proc_root: str, pid: int) -> List[str]:
    try:
        with open(os.path.join(proc_root, str(pid), "cmdline"), "rb") as handle:
            raw = handle.read()
    except OSError:
        return []
    if not raw:
        return []
    return [part.decode("utf-8", "replace") for part in raw.split(b"\0") if part]


def _proc_stat_fields(proc_root: str, pid: int) -> List[str]:
    """Return fields after the comm field of /proc/<pid>/stat."""
    try:
        with open(os.path.join(proc_root, str(pid), "stat"), "r", encoding="utf-8", errors="replace") as handle:
            text = handle.read()
        close = text.rfind(")")
        if close >= 0:
            return text[close + 2 :].split()
    except OSError:
        pass
    return []


def _is_catflix_cmdline(argv: Sequence[str]) -> bool:
    if not argv:
        return False
    first_base = os.path.basename(argv[0])
    interpreter = first_base.startswith("python") or first_base in ("pypy3", "python")
    for arg in argv:
        base = os.path.basename(arg)
        if base in ("catflix.py", "MattFlix") and (interpreter or first_base == "MattFlix"):
            return True
        if base == "vulnwatch-catflix" and interpreter:
            return True
    return False


def find_catflix_processes(
    proc_root: str = "/proc",
    uid: Optional[int] = None,
    exclude_pids: Optional[Iterable[int]] = None,
) -> List[Dict[str, Any]]:
    """Return running MattFlix/VulnWatch controller processes for this user."""
    owner_uid = os.getuid() if uid is None else uid
    excluded = {int(pid) for pid in (exclude_pids or ())} | {os.getpid()}
    found: List[Dict[str, Any]] = []
    try:
        names = os.listdir(proc_root)
    except OSError:
        return found
    for name in names:
        if not name.isdigit():
            continue
        pid = int(name)
        if pid in excluded:
            continue
        pid_dir = os.path.join(proc_root, name)
        try:
            if os.stat(pid_dir).st_uid != owner_uid:
                continue
        except OSError:
            continue
        argv = _read_cmdline(proc_root, pid)
        if not _is_catflix_cmdline(argv):
            continue
        found.append({"pid": pid, "argv": argv, "cmdline": " ".join(argv)})
    found.sort(key=lambda item: item["pid"])
    return found


def shell_is_idle(
    tty_path: str,
    owner_pid: int,
    proc_root: str = "/proc",
) -> Tuple[bool, str]:
    """Check that owner_pid is alive, owns tty_path as stdin, and is foreground."""
    if owner_pid <= 0:
        return False, "invalid shell pid"
    try:
        os.kill(owner_pid, 0)
    except ProcessLookupError:
        return False, "shell process is gone"
    except PermissionError:
        return False, "shell process is not accessible"
    except OSError:
        return False, "shell process is not accessible"
    fields = _proc_stat_fields(proc_root, owner_pid)
    if len(fields) < 6:
        return False, "cannot read shell process state"
    state = fields[0]
    if state in ("T", "t", "Z"):
        return False, "shell is stopped or a zombie"
    try:
        foreground_pgid = int(fields[5])
    except ValueError:
        return False, "cannot read terminal foreground process group"
    try:
        owner_tty = os.readlink(os.path.join(proc_root, str(owner_pid), "fd", "0"))
    except OSError:
        return False, "cannot verify shell terminal"
    if os.path.realpath(owner_tty) != os.path.realpath(tty_path):
        return False, f"shell stdin is {owner_tty}, not {tty_path}"
    try:
        owner_pgid = os.getpgid(owner_pid)
    except OSError:
        return False, "cannot read shell process group"
    if foreground_pgid <= 0:
        return False, "shell has no controlling terminal foreground process group"
    if foreground_pgid != owner_pgid:
        return False, f"terminal is busy (foreground pgid {foreground_pgid}, shell pgid {owner_pgid})"
    return True, "idle shell prompt"


@dataclass
class TripleClickGesture:
    """Recognise three Top-button presses within a monotonic time window."""

    window_seconds: float = DEFAULT_WINDOW_MS / 1000.0
    duplicate_seconds: float = DEFAULT_DUPLICATE_MS / 1000.0
    presses: List[float] = field(default_factory=list)
    last_press: Optional[float] = None
    last_ignored_reason: str = ""

    def press(self, now: float) -> bool:
        self.last_ignored_reason = ""
        if self.last_press is not None and (now - self.last_press) < self.duplicate_seconds:
            self.last_ignored_reason = "duplicate press event"
            return False
        if self.last_press is not None and now < self.last_press:
            # Non-monotonic callback/clock: treat as a new gesture safely.
            self.presses = []
        if not self.presses or (now - self.presses[0]) > self.window_seconds:
            self.presses = [now]
        else:
            self.presses.append(now)
        self.last_press = now
        if len(self.presses) >= 3:
            # All presses are within window_seconds because an old first press
            # would have reset the list above.
            self.presses = []
            self.last_ignored_reason = "triple click recognised"
            return True
        return False

    def reset(self) -> None:
        self.presses = []
        self.last_press = None
        self.last_ignored_reason = ""


class InstanceLock:
    """Non-blocking per-user listener lock so two prompts cannot own input."""

    def __init__(self, path: str) -> None:
        self.path = path
        self._handle: Optional[TextIO] = None

    def acquire(self) -> bool:
        directory = os.path.dirname(self.path) or "."
        try:
            os.makedirs(directory, exist_ok=True)
            handle = open(self.path, "a+", encoding="utf-8")
        except OSError:
            return False
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (BlockingIOError, OSError):
            handle.close()
            return False
        try:
            handle.seek(0)
            handle.truncate()
            handle.write(f"{os.getpid()}\n")
            handle.flush()
            try:
                os.fsync(handle.fileno())
            except OSError:
                pass
        except OSError:
            pass
        self._handle = handle
        return True

    def release(self) -> None:
        handle = self._handle
        self._handle = None
        if handle is not None:
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
            try:
                handle.close()
            except OSError:
                pass


def read_pid_file(path: str) -> Optional[int]:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            text = handle.read().strip().split()
        if text and text[0].isdigit():
            return int(text[0])
    except OSError:
        pass
    return None


def write_pid_file(path: str, pid: Optional[int] = None) -> None:
    value = os.getpid() if pid is None else int(pid)
    directory = os.path.dirname(path) or "."
    try:
        os.makedirs(directory, exist_ok=True)
        fd, temp_path = tempfile.mkstemp(prefix=".quicklaunch-pid-", dir=directory)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(f"{value}\n")
                handle.flush()
            os.chmod(temp_path, 0o600)
            os.replace(temp_path, path)
        except Exception:
            try:
                os.unlink(temp_path)
            except OSError:
                pass
            raise
    except OSError:
        pass


def remove_pid_file(path: Optional[str], pid: Optional[int] = None) -> None:
    if not path:
        return
    expected = os.getpid() if pid is None else int(pid)
    try:
        if read_pid_file(path) == expected:
            os.unlink(path)
    except OSError:
        pass


def _is_quicklaunch_listener(pid: int, proc_root: str = "/proc") -> bool:
    argv = _read_cmdline(proc_root, pid)
    if not argv:
        return False
    joined = " ".join(argv)
    return "catflix-quicklaunch" in joined and "listen" in argv


def listener_status(lock_file: Optional[str] = None, env: Optional[Dict[str, str]] = None, proc_root: str = "/proc") -> Dict[str, Any]:
    path = lock_file or default_lock_file(env)
    info: Dict[str, Any] = {"lock_file": path, "held": False, "pid": None, "alive": False, "cmdline": ""}
    if not os.path.exists(path):
        return info
    handle = None
    try:
        handle = open(path, "a+", encoding="utf-8")
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (BlockingIOError, OSError):
            info["held"] = True
        else:
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
    except OSError:
        return info
    finally:
        if handle is not None:
            try:
                handle.close()
            except OSError:
                pass
    pid = read_pid_file(path)
    info["pid"] = pid
    if pid is not None:
        try:
            os.kill(pid, 0)
            info["alive"] = True
        except OSError:
            info["alive"] = False
        argv = _read_cmdline(proc_root, pid)
        info["cmdline"] = " ".join(argv)
        info["quicklaunch_listener"] = _is_quicklaunch_listener(pid, proc_root)
    return info


def stop_active_listener(
    lock_file: Optional[str] = None,
    env: Optional[Dict[str, str]] = None,
    proc_root: str = "/proc",
) -> Optional[int]:
    status = listener_status(lock_file, env=env, proc_root=proc_root)
    pid = status.get("pid")
    if not status.get("held") or not pid or not status.get("alive"):
        return None
    if not _is_quicklaunch_listener(int(pid), proc_root):
        return None
    try:
        os.kill(int(pid), signal.SIGTERM)
        return int(pid)
    except OSError:
        return None


def launch_block_reason(
    *,
    state_file: Optional[str] = None,
    tty_path: str,
    owner_pid: int,
    pointer_grabbed: bool = True,
    env: Optional[Dict[str, str]] = None,
    proc_root: str = "/proc",
    excluded_pids: Optional[Iterable[int]] = None,
) -> Optional[str]:
    source = _env(env)
    if not is_enabled(state_file, source):
        return "QuickLaunch is disabled"
    env_reason = environment_block_reason(source)
    if env_reason:
        return env_reason
    if not tty_matches(tty_path, env=source):
        return f"tty {tty_path} is not the configured QuickLaunch target"
    idle, reason = shell_is_idle(tty_path, owner_pid, proc_root=proc_root)
    if not idle:
        return reason
    if not pointer_grabbed:
        return "Spotlight pointer interface is not grabbed"
    processes = find_catflix_processes(proc_root=proc_root, exclude_pids=excluded_pids)
    if processes:
        first = processes[0]
        return f"MattFlix/VulnWatch is already running (pid {first['pid']}: {first['cmdline']})"
    return None


class QuickLaunchListener:
    """Event-driven listener that emits LAUNCH to the shell integration."""

    def __init__(
        self,
        *,
        tty_path: str,
        owner_pid: int,
        state_file: Optional[str] = None,
        lock_file: Optional[str] = None,
        target_tty: Optional[str] = None,
        window_ms: int = DEFAULT_WINDOW_MS,
        duplicate_ms: int = DEFAULT_DUPLICATE_MS,
        input_factory: Optional[Callable[[Callable[[str, int, float], None]], Any]] = None,
        env: Optional[Dict[str, str]] = None,
        proc_root: str = "/proc",
        debug: bool = False,
        debug_stream: Optional[TextIO] = None,
    ) -> None:
        self.tty_path = tty_path
        self.owner_pid = int(owner_pid)
        self.env = _env(env)
        self.state_file = state_file or default_state_file(self.env)
        self.lock_file = lock_file or default_lock_file(self.env)
        self.target_tty = target_tty or default_target_tty(self.env)
        self.proc_root = proc_root
        self.debug = debug
        self.debug_stream = debug_stream
        self.gesture = TripleClickGesture(
            window_seconds=max(0.05, float(window_ms) / 1000.0),
            duplicate_seconds=max(0.001, float(duplicate_ms) / 1000.0),
        )
        self._input_factory = input_factory
        self._input: Any = None
        self._queue: "queue.Queue[str]" = queue.Queue()
        self._lock = InstanceLock(self.lock_file)
        self._started = False

    def _debug(self, message: str) -> None:
        if not self.debug:
            return
        stream = self.debug_stream
        if stream is None:
            return
        try:
            stream.write(f"quicklaunch: {message}\n")
            stream.flush()
        except OSError:
            pass

    def _on_press(self, role: str, code: int, now: float) -> None:
        # Only the Spotlight Top button on the pointer interface is a gesture
        # input.  Unknown roles/codes cannot create a launch.
        if role != "pointer" or code != BTN_LEFT:
            return
        if self.gesture.press(now):
            self._queue.put("trigger")

    def _build_input(self, observer: Callable[[str, int, float], None]) -> Any:
        if self._input_factory is not None:
            return self._input_factory(observer)
        return SpotlightInput(
            double_click_ms=350,
            grab=True,
            rescan_seconds=1.0,
            press_observer=observer,
            roles=("pointer",),
            emit_actions=False,
        )

    def _pointer_grabbed(self) -> bool:
        active = getattr(self._input, "active_handles", None)
        if not callable(active):
            return False
        try:
            handles = active()
        except Exception:
            return False
        return any(getattr(info, "role", "") == "pointer" and bool(grabbed) for info, grabbed in handles)

    def _stop_input(self) -> None:
        if self._input is None:
            return
        stopper = getattr(self._input, "stop", None)
        if callable(stopper):
            try:
                stopper()
            except Exception:
                pass

    def request_stop(self) -> None:
        self._queue.put("stop")

    def _can_launch(self) -> Optional[str]:
        return launch_block_reason(
            state_file=self.state_file,
            tty_path=self.tty_path,
            owner_pid=self.owner_pid,
            pointer_grabbed=self._pointer_grabbed(),
            env=self.env,
            proc_root=self.proc_root,
            excluded_pids=(self.owner_pid,),
        )

    def start(self) -> bool:
        if self._started:
            return True
        if not is_enabled(self.state_file, self.env):
            self._debug("disabled")
            return False
        env_reason = environment_block_reason(self.env)
        if env_reason:
            self._debug(env_reason)
            return False
        if not tty_matches(self.tty_path, expected_tty=self.target_tty, env=self.env):
            self._debug(f"tty {self.tty_path} does not match target {self.target_tty}")
            return False
        idle, reason = shell_is_idle(self.tty_path, self.owner_pid, proc_root=self.proc_root)
        if not idle:
            self._debug(f"not starting: {reason}")
            return False
        if not self._lock.acquire():
            self._debug("another QuickLaunch listener owns the lock")
            return False
        self._input = self._build_input(self._on_press)
        try:
            self._input.start()
        except Exception as exc:
            self._debug(f"cannot start Spotlight input: {exc}")
            self._stop_input()
            self._input = None
            self._lock.release()
            return False
        self._started = True
        self._debug(
            f"listening tty={self.tty_path} owner={self.owner_pid} transport="
            f"{getattr(self._input, 'selected_transport', lambda: 'unknown')()}"
        )
        return True

    def run(self, out: Optional[TextIO] = None) -> int:
        stream = out
        if not self.start():
            return 3
        try:
            while True:
                try:
                    item = self._queue.get(timeout=1.0)
                except queue.Empty:
                    idle, reason = shell_is_idle(self.tty_path, self.owner_pid, proc_root=self.proc_root)
                    if not idle:
                        self._debug(f"stopping: {reason}")
                        return 0
                    continue
                if item == "stop":
                    return 0
                if item != "trigger":
                    continue
                reason = self._can_launch()
                if reason:
                    self._debug(f"launch ignored: {reason}")
                    self.gesture.reset()
                    continue
                # Release the Spotlight grab and stop the reader before the
                # shell starts MattFlix, so there is no ownership overlap.
                self._stop_input()
                self._started = False
                if stream is not None:
                    try:
                        stream.write("LAUNCH\n")
                        stream.flush()
                    except OSError:
                        return 1
                return 0
        finally:
            self._stop_input()
            self._started = False
            self._lock.release()

    def runtime_summary(self) -> Dict[str, Any]:
        data: Dict[str, Any] = {
            "tty": self.tty_path,
            "owner_pid": self.owner_pid,
            "state_file": self.state_file,
            "lock_file": self.lock_file,
            "enabled": is_enabled(self.state_file, self.env),
            "started": self._started,
            "gesture_presses": len(self.gesture.presses),
        }
        transport = getattr(self._input, "selected_transport", None)
        if callable(transport):
            try:
                data["selected_transport"] = transport()
            except Exception:
                pass
        state = getattr(self._input, "connection_state", None)
        if callable(state):
            try:
                data["connection_state"] = state()
            except Exception:
                pass
        return data


def _read_zshrc_integration(zshrc_path: Optional[str] = None) -> bool:
    path = zshrc_path or os.path.join(os.path.expanduser("~"), ".zshrc")
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                stripped = line.strip()
                if not stripped or stripped.startswith("#"):
                    continue
                if "catflix-quicklaunch.zsh" in stripped:
                    return True
    except OSError:
        return False
    return False


def diagnostics_lines(
    *,
    state_file: Optional[str] = None,
    lock_file: Optional[str] = None,
    tty_path: Optional[str] = None,
    owner_pid: Optional[int] = None,
    env: Optional[Dict[str, str]] = None,
    proc_root: str = "/proc",
    include_spotlight: bool = True,
    zshrc_path: Optional[str] = None,
) -> List[str]:
    source = _env(env)
    state = state_file or default_state_file(source)
    lock = lock_file or default_lock_file(source)
    target = default_target_tty(source)
    current_tty = ""
    try:
        if os.isatty(0):
            current_tty = os.ttyname(0)
    except OSError:
        current_tty = ""
    lines = [
        "MattFlix QuickLaunch diagnostics",
        f"enabled={'yes' if is_enabled(state, source) else 'no'} state_file={state}",
        f"target_tty={target} current_tty={current_tty or 'none'}",
        f"env_block={environment_block_reason(source) or 'none'}",
        f"shell_integration_installed={'yes' if _read_zshrc_integration(zshrc_path) else 'no'} "
        f"(source {os.path.join(os.path.dirname(os.path.abspath(__file__)), 'scripts', 'catflix-quicklaunch.zsh')})",
        f"window_ms={DEFAULT_WINDOW_MS} duplicate_ms={DEFAULT_DUPLICATE_MS} device_role=pointer button=BTN_LEFT(272)",
    ]
    if owner_pid is not None:
        idle, reason = shell_is_idle(tty_path or current_tty, owner_pid, proc_root=proc_root)
        lines.append(f"shell_idle={'yes' if idle else 'no'} reason={reason} owner_pid={owner_pid}")
    lock_info = listener_status(lock, env=source, proc_root=proc_root)
    lines.append(
        f"listener_lock={lock} held={'yes' if lock_info.get('held') else 'no'} "
        f"pid={lock_info.get('pid') or 'none'} alive={'yes' if lock_info.get('alive') else 'no'} "
        f"listener={'yes' if lock_info.get('quicklaunch_listener') else 'no'}"
    )
    processes = find_catflix_processes(proc_root=proc_root)
    if processes:
        lines.append(
            "running MattFlix/VulnWatch: "
            + ", ".join(f"pid={item['pid']} {item['cmdline']}" for item in processes)
        )
    else:
        lines.append("running MattFlix/VulnWatch: none")
    if include_spotlight:
        lines.extend(spotlight_diagnostics_lines())
    return lines

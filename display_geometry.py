"""Automatic console display calibration and geometry detection.

The physical Linux console is sized by the framebuffer resolution and the
console font cell.  A stale or forced TTY size (for example 80x30 after a
monitor change) does not change that physical capacity.  This module detects
the real geometry, applies an unprivileged TIOCSWINSZ resize on the process's
own TTY when needed, and reports a stable signature so the application can
repaint cleanly when the monitor, font or terminal size changes.

Remote sessions (SSH, tmux, XRDP, X11, Wayland) keep their own terminal size.
No privileged ioctl, GRUB, graphics driver or system configuration is used.
"""

from __future__ import annotations

import ctypes
import dataclasses
import fcntl
import os
import stat
import struct
import termios
from typing import Any, Dict, Mapping, Optional, Sequence, Tuple

KDFONTOP = 0x4B72
KD_FONT_OP_GET = 1
DEFAULT_FRAMEBUFFER_PATH = "/sys/class/graphics/fb0/virtual_size"
DISPLAY_GEOMETRY_MODES: Tuple[str, ...] = ("auto", "80x30")
DISPLAY_CELL_SIZE_OPTIONS: Tuple[str, ...] = ("auto", "8x16", "9x16", "8x8", "10x20", "16x32")
FALLBACK_GEOMETRY: Tuple[int, int] = (80, 30)
REMOTE_ENV_VARS: Tuple[str, ...] = (
    "SSH_CONNECTION", "SSH_TTY", "SSH_CLIENT", "TMUX", "STY",
    "XRDP_SESSION", "DISPLAY", "WAYLAND_DISPLAY", "FREEBUFF", "CODEBUFF",
)


class _ConsoleFontOp(ctypes.Structure):
    _fields_ = [
        ("op", ctypes.c_uint),
        ("flags", ctypes.c_uint),
        ("width", ctypes.c_uint),
        ("height", ctypes.c_uint),
        ("charcount", ctypes.c_uint),
        ("data", ctypes.c_void_p),
    ]


@dataclasses.dataclass(frozen=True)
class DisplayGeometry:
    """Detected console geometry and the evidence used to choose it."""

    cols: int
    rows: int
    source: str = "fallback"
    winsize: Optional[Tuple[int, int]] = None
    framebuffer: Optional[Tuple[int, int]] = None
    font_cell: Optional[Tuple[int, int]] = None
    tty: str = ""
    console: bool = False
    resized_tty: bool = False
    note: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "cols", max(1, int(self.cols)))
        object.__setattr__(self, "rows", max(1, int(self.rows)))

    @property
    def label(self) -> str:
        return f"{self.cols}x{self.rows}"

    @property
    def signature(self) -> Tuple[Any, ...]:
        """Stable key that changes when the monitor, font or size changes."""
        return (
            self.cols, self.rows, self.source,
            self.framebuffer, self.font_cell, self.tty,
        )


def normalize_geometry_mode(value: Any) -> str:
    text = str(value or "").strip().lower().replace("×", "x")
    if text in ("80x30", "80x30-compatible", "compatible", "legacy"):
        return "80x30"
    return "auto"


def parse_cell_size(value: Any) -> Optional[Tuple[int, int]]:
    text = str(value or "").strip().lower().replace("×", "x")
    if not text or text == "auto":
        return None
    parts = text.split("x", 1)
    if len(parts) != 2:
        return None
    try:
        width, height = int(parts[0]), int(parts[1])
    except (TypeError, ValueError):
        return None
    if not (1 <= width <= 64 and 1 <= height <= 64):
        return None
    return (width, height)


def normalize_cell_size(value: Any) -> str:
    parsed = parse_cell_size(value)
    if parsed is None:
        return "auto"
    return f"{parsed[0]}x{parsed[1]}"


def query_tty_winsize(fd: int) -> Optional[Tuple[int, int]]:
    """Return kernel TIOCGWINSZ size as (cols, rows) for one TTY fd."""
    try:
        if not os.isatty(fd):
            return None
        raw = fcntl.ioctl(fd, termios.TIOCGWINSZ, b"\0" * 8)
        rows, cols, _xpix, _ypix = struct.unpack("HHHH", raw)
        if rows > 0 and cols > 0:
            return (int(cols), int(rows))
    except (OSError, ValueError, struct.error):
        pass
    return None


def set_tty_winsize(fd: int, cols: int, rows: int) -> bool:
    """Set TIOCSWINSZ on a TTY owned by this process; never raises.

    On a Linux virtual console this is the same unprivileged resize that the
    documented ``stty -F /dev/tty4 rows N cols M`` fallback performs.
    """
    try:
        if not os.isatty(fd):
            return False
        if cols <= 0 or rows <= 0:
            return False
        fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", int(rows), int(cols), 0, 0))
        return query_tty_winsize(fd) == (int(cols), int(rows))
    except (OSError, ValueError, struct.error):
        return False


def query_font_cell(fd: int) -> Optional[Tuple[int, int]]:
    """Read the Linux console font cell size through KDFONTOP GET."""
    try:
        if not os.isatty(fd):
            return None
        op = _ConsoleFontOp()
        op.op = KD_FONT_OP_GET
        op.flags = 0
        op.width = 32
        op.height = 32
        op.charcount = 0
        op.data = None  # type: ignore[assignment]
        buffer = (ctypes.c_char * ctypes.sizeof(_ConsoleFontOp)).from_buffer_copy(op)
        fcntl.ioctl(fd, KDFONTOP, buffer)
        result = _ConsoleFontOp.from_buffer(buffer)
        width, height = int(result.width), int(result.height)
        if 1 <= width <= 64 and 1 <= height <= 64:
            return (width, height)
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    return None


def read_framebuffer_size(path: Optional[str] = None) -> Optional[Tuple[int, int]]:
    """Read the framebuffer virtual size as (width, height)."""
    target = path or os.environ.get("CATFLIX_FRAMEBUFFER_PATH") or DEFAULT_FRAMEBUFFER_PATH
    try:
        with open(target, "r", encoding="ascii", errors="replace") as handle:
            raw = handle.read().strip()
    except OSError:
        return None
    parts = raw.replace("x", ",").replace(" ", ",").split(",")
    try:
        width, height = int(parts[0]), int(parts[1])
    except (IndexError, ValueError):
        return None
    if width <= 0 or height <= 0:
        return None
    return (width, height)


def choose_tty_fd(fds: Sequence[int] = (0, 1, 2)) -> Optional[int]:
    for fd in fds:
        try:
            if os.isatty(fd):
                return fd
        except OSError:
            continue
    return None


def tty_name(fd: int) -> str:
    try:
        return os.ttyname(fd)
    except OSError:
        return ""


def is_physical_console(fd: int, env: Optional[Mapping[str, str]] = None) -> bool:
    """Return True only for a local Linux virtual console TTY."""
    source = os.environ if env is None else env
    for key in REMOTE_ENV_VARS:
        if str(source.get(key) or "").strip():
            return False
    try:
        if not os.isatty(fd):
            return False
        if not stat.S_ISCHR(os.fstat(fd).st_mode):
            return False
    except OSError:
        return False
    name = tty_name(fd)
    if not name.startswith("/dev/tty") or name.startswith("/dev/ttyprintk"):
        return False
    if name.startswith("/dev/pts/"):
        return False
    if name in ("/dev/tty",):
        return False
    term = str(source.get("TERM") or "").strip().lower()
    if term and term not in ("linux", "console"):
        return False
    return True


def detect_geometry(
    *,
    mode: Any = "auto",
    cell_size: Any = "auto",
    fds: Sequence[int] = (0, 1, 2),
    env: Optional[Mapping[str, str]] = None,
    framebuffer_path: Optional[str] = None,
    apply_size: bool = True,
) -> DisplayGeometry:
    """Detect the active geometry, optionally resizing the process's own TTY.

    * ``auto`` uses framebuffer/font on a physical Linux console, otherwise the
      kernel TIOCGWINSZ size.  If the TTY resize is refused, the kernel size is
      kept so drawing can never exceed the real console.
    * ``80x30`` is an explicit compatibility choice.  It is never the default.
    """
    normalized_mode = normalize_geometry_mode(mode)
    override_cell = parse_cell_size(cell_size)
    fd = choose_tty_fd(fds)
    winsize = query_tty_winsize(fd) if fd is not None else None
    console = fd is not None and is_physical_console(fd, env)
    name = tty_name(fd) if fd is not None else ""
    framebuffer = read_framebuffer_size(framebuffer_path)
    font_cell: Optional[Tuple[int, int]] = override_cell
    if font_cell is None and console and fd is not None:
        font_cell = query_font_cell(fd)

    if normalized_mode == "80x30":
        target = (80, 30)
        resized = False
        if apply_size and fd is not None and winsize != target:
            resized = set_tty_winsize(fd, *target)
        return DisplayGeometry(
            cols=target[0], rows=target[1], source="80x30-compatible",
            winsize=winsize, framebuffer=framebuffer, font_cell=font_cell,
            tty=name, console=console, resized_tty=resized,
            note="explicit 80x30 compatibility mode",
        )

    if console and framebuffer is not None and font_cell is not None:
        fbw, fbh = framebuffer
        fcw, fch = font_cell
        derived = (max(1, fbw // fcw), max(1, fbh // fch))
        if 10 <= derived[0] <= 1000 and 5 <= derived[1] <= 1000:
            resized = False
            note = ""
            if winsize != derived:
                if apply_size and fd is not None and set_tty_winsize(fd, *derived):
                    resized = True
                elif winsize is not None:
                    # Never draw a larger viewport than the console really has.
                    return DisplayGeometry(
                        cols=winsize[0], rows=winsize[1], source="winsize",
                        winsize=winsize, framebuffer=framebuffer, font_cell=font_cell,
                        tty=name, console=console, resized_tty=False,
                        note="framebuffer geometry available but tty resize was refused",
                    )
                else:
                    note = "tty resize unavailable; using detected capacity"
            return DisplayGeometry(
                cols=derived[0], rows=derived[1], source="framebuffer",
                winsize=winsize, framebuffer=framebuffer, font_cell=font_cell,
                tty=name, console=console, resized_tty=resized, note=note,
            )

    if winsize is not None:
        return DisplayGeometry(
            cols=winsize[0], rows=winsize[1], source="winsize",
            winsize=winsize, framebuffer=framebuffer, font_cell=font_cell,
            tty=name, console=console,
        )

    return DisplayGeometry(
        cols=FALLBACK_GEOMETRY[0], rows=FALLBACK_GEOMETRY[1], source="fallback",
        winsize=None, framebuffer=framebuffer, font_cell=font_cell,
        tty=name, console=console, note="no terminal size available",
    )


def geometry_report(geometry: DisplayGeometry, *, mode: Any = "auto") -> str:
    """Human-readable, secret-free calibration report."""
    def _pair(value: Optional[Tuple[int, int]], suffix: str) -> str:
        return f"{value[0]}x{value[1]}{suffix}" if value else "unavailable"

    lines = [
        f"display geometry mode: {normalize_geometry_mode(mode)}",
        f"physical Linux console: {'yes' if geometry.console else 'no'} {geometry.tty}".rstrip(),
        f"framebuffer virtual size: {_pair(geometry.framebuffer, '')}",
        f"console font cell: {_pair(geometry.font_cell, '')}",
        f"detected geometry: {geometry.label} ({geometry.source})",
        f"kernel TTY dimensions: {_pair(geometry.winsize, '')}",
        f"tty resized automatically: {'yes' if geometry.resized_tty else 'no'}",
    ]
    if geometry.note:
        lines.append(f"note: {geometry.note}")
    return "\n".join(lines)


def format_geometry(geometry: Optional[DisplayGeometry]) -> str:
    if geometry is None:
        return "unavailable"
    detail = geometry.source.replace("-", " ").upper()
    return f"{geometry.label} ({detail})"


__all__ = [
    "DEFAULT_FRAMEBUFFER_PATH",
    "DISPLAY_CELL_SIZE_OPTIONS",
    "DISPLAY_GEOMETRY_MODES",
    "DisplayGeometry",
    "detect_geometry",
    "format_geometry",
    "geometry_report",
    "is_physical_console",
    "normalize_cell_size",
    "normalize_geometry_mode",
    "parse_cell_size",
    "query_font_cell",
    "query_tty_winsize",
    "read_framebuffer_size",
    "set_tty_winsize",
]

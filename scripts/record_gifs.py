#!/usr/bin/env python3
"""Record MattFlix README GIFs directly from the real running application.

Every channel GIF is captured from a live ``python3 catflix.py --channel N``
process running inside a tmux pseudo-terminal at a fixed size.  The recorder
samples tmux's rendered screen (``capture-pane -p -e``) at the GIF frame rate,
renders each sampled screen with Pillow using the same monospace/golden look as
the app, quantises all frames to one shared palette, and writes an animated
GIF.  No simplified or documentation-only animations are used.

The trailer uses a real startup-logo capture, real per-channel captures with
real transition wipes triggered by key presses, and a closing card rendered
from the app's own logo art.

Dependencies: Python 3.9+, Pillow (``pip install --user Pillow``), tmux, and a
DejaVu Sans Mono font.  VHS is not required (and is not installed on the build
machine); see ``scripts/recordings/README.md`` for details.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / "scripts" / "recordings" / "channels.json"
DEFAULT_OUTPUT_DIR = ROOT / "assets" / "gifs"

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:  # pragma: no cover - handled for the user at runtime
    print(
        "Pillow is required to render GIFs.\n"
        "Install it for your user account with:  python3 -m pip install --user Pillow",
        file=sys.stderr,
    )
    raise SystemExit(1)

# ---------------------------------------------------------------------------
# Colours (kept in sync with the terminal rendering used for screenshots)
# ---------------------------------------------------------------------------

# Midnight palette: Obsidian #000000, Ivory #E8E8E8, Amber #E7AD58,
# Glacier #83B5DE, Sage #83C9A0.  ANSI blue/magenta fall back to Glacier/Amber
# so no renderer or terminal palette leaks a blue base.
NORMAL: Dict[int, Tuple[int, int, int]] = {
    0: (0, 0, 0),
    1: (224, 108, 117),
    2: (131, 201, 160),
    3: (231, 173, 88),
    4: (131, 181, 222),
    5: (231, 173, 88),
    6: (131, 181, 222),
    7: (232, 232, 232),
}
BRIGHT: Dict[int, Tuple[int, int, int]] = {
    0: (24, 24, 24),
    1: (255, 130, 138),
    2: (162, 226, 186),
    3: (247, 198, 124),
    4: (168, 207, 240),
    5: (247, 198, 124),
    6: (168, 207, 240),
    7: (248, 248, 248),
}
DEFAULT_FG = (232, 232, 232)
OUTER_BG = (0, 0, 0)
TERMINAL_BG = (0, 0, 0)
BORDER = (24, 24, 24)

Cell = Tuple[Any, ...]  # (glyph, fg, bold, dim[, bg])

FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/TTF/DejaVuSansMono.ttf",
    "/usr/local/share/fonts/DejaVuSansMono.ttf",
    "/Library/Fonts/DejaVuSansMono.ttf",
    "/System/Library/Fonts/Supplemental/DejaVuSansMono.ttf",
)
BOLD_FONT_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
    "/usr/share/fonts/dejavu/DejaVuSansMono-Bold.ttf",
    "/usr/share/fonts/TTF/DejaVuSansMono-Bold.ttf",
    "/usr/local/share/fonts/DejaVuSansMono-Bold.ttf",
    "/Library/Fonts/DejaVuSansMono-Bold.ttf",
    "/System/Library/Fonts/Supplemental/DejaVuSansMono-Bold.ttf",
)

# Partially filled block elements drawn as crisp rectangles instead of glyphs.
# Values are (left, top, right, bottom) fractions of one character cell.
BLOCK_RECTS: Dict[str, Tuple[float, float, float, float]] = {
    "█": (0.0, 0.0, 1.0, 1.0),
    "▉": (0.0, 0.0, 7 / 8, 1.0),
    "▊": (0.0, 0.0, 3 / 4, 1.0),
    "▋": (0.0, 0.0, 5 / 8, 1.0),
    "▌": (0.0, 0.0, 0.5, 1.0),
    "▍": (0.0, 0.0, 3 / 8, 1.0),
    "▎": (0.0, 0.0, 0.25, 1.0),
    "▏": (0.0, 0.0, 0.125, 1.0),
    "▐": (0.5, 0.0, 1.0, 1.0),
    "▀": (0.0, 0.0, 1.0, 0.5),
    "▄": (0.0, 0.5, 1.0, 1.0),
    "▁": (0.0, 7 / 8, 1.0, 1.0),
    "▂": (0.0, 3 / 4, 1.0, 1.0),
    "▃": (0.0, 5 / 8, 1.0, 1.0),
    "▅": (0.0, 3 / 8, 1.0, 5 / 8),
    "▆": (0.0, 1 / 4, 1.0, 1.0),
    "▇": (0.0, 1 / 8, 1.0, 1.0),
}

ANSI_CSI_RE = re.compile(r"\x1b\[([0-9;?]*)([@-~])")


# ---------------------------------------------------------------------------
# ANSI parsing (tmux capture output -> styled cells)
# ---------------------------------------------------------------------------


def _ansi_color(idx: int) -> Tuple[int, int, int]:
    if idx < 8:
        return NORMAL[idx]
    if idx < 16:
        return BRIGHT[idx - 8]
    if idx >= 232:
        v = 8 + (idx - 232) * 10
        return (v, v, v)
    n = idx - 16
    r, g, b = n // 36, (n // 6) % 6, n % 6
    return tuple(0 if c == 0 else 55 + c * 40 for c in (r, g, b))


def _apply_sgr(
    params: str,
    fg: Tuple[int, int, int],
    bold: bool,
    dim: bool,
    bg: Optional[Tuple[int, int, int]] = None,
) -> Tuple[Tuple[int, int, int], bool, bool, Optional[Tuple[int, int, int]]]:
    parts = [int(p) if p else 0 for p in params.split(";")] if params else [0]
    j = 0
    while j < len(parts):
        p = parts[j]
        if p == 0:
            fg, bold, dim, bg = DEFAULT_FG, False, False, None
        elif p == 1:
            bold = True
        elif p == 2:
            dim = True
        elif p == 22:
            bold = False
            dim = False
        elif p == 39:
            fg = DEFAULT_FG
        elif p == 49:
            bg = None
        elif 30 <= p <= 37:
            fg = NORMAL[p - 30]
        elif 40 <= p <= 47:
            bg = NORMAL[p - 40]
        elif 90 <= p <= 97:
            fg = BRIGHT[p - 90]

        elif 100 <= p <= 107:
            bg = BRIGHT[p - 100]
        elif p in (38, 48) and j + 1 < len(parts):
            mode = parts[j + 1]
            if mode == 5 and j + 2 < len(parts):
                color = _ansi_color(parts[j + 2])
                if p == 38:
                    fg = color
                else:
                    bg = color
                j += 2
            elif mode == 2 and j + 4 < len(parts):
                color = (parts[j + 2], parts[j + 3], parts[j + 4])
                if p == 38:
                    fg = color
                else:
                    bg = color
                j += 4
        j += 1
    return fg, bold, dim, bg


def _parse_ansi_line_state(
    raw: str, cols: int, state: Tuple[Tuple[int, int, int], bool, bool, Optional[Tuple[int, int, int]]]
) -> Tuple[List[Cell], Tuple[Tuple[int, int, int], bool, bool, Optional[Tuple[int, int, int]]]]:
    """Parse one captured row, carrying SGR state across rows.

    tmux emits a background colour once and lets it run over following lines
    (for example the CH 97-99 deep-blue field), so each row starts with the
    state left by the previous row.
    """
    cells: List[Cell] = []
    fg, bold, dim, bg = state
    i = 0
    n = len(raw)
    while i < n:
        ch = raw[i]
        if ch == "\x1b":
            m = ANSI_CSI_RE.match(raw, i)
            if m:
                params, final = m.group(1), m.group(2)
                if final == "m":
                    fg, bold, dim, bg = _apply_sgr(params, fg, bold, dim, bg)
                i = m.end()
                continue
            # Charset selection (ESC ( B) or other two-byte escapes.
            if i + 1 < n and raw[i + 1] in "()":
                i += 3 if i + 2 < n else 2
            else:
                i += 2
            continue
        if ch == "\r":
            i += 1
            continue
        if ch == "\t":
            while len(cells) < cols and len(cells) % 8:
                cells.append((" ", fg, bold, dim, bg))
            i += 1
            continue
        if len(cells) < cols:
            cells.append((ch, fg, bold, dim, bg))
        i += 1
    # tmux trims trailing blanks after leaving the active background colour
    # set.  Fill the rest of the row with the current SGR state so a navy
    # guide background or yellow selection bar reaches the edge.
    while len(cells) < cols:
        cells.append((" ", fg, bold, dim, bg))
    return cells, (fg, bold, dim, bg)


def parse_ansi_line(raw: str, cols: int, state=None):
    """Parse one captured row into styled cells.

    With no state argument this returns only the list of cells (the original
    API).  With a state argument it returns ``(cells, new_state)`` so callers
    can carry background colours across rows.
    """
    if state is None:
        cells, _state = _parse_ansi_line_state(
            raw, cols, (DEFAULT_FG, False, False, None)
        )
        return cells
    return _parse_ansi_line_state(raw, cols, state)


def parse_capture(raw: str, cols: int, rows: int) -> List[List[Cell]]:
    lines = raw.split("\n")
    screen: List[List[Cell]] = []
    state: Tuple[Tuple[int, int, int], bool, bool, Optional[Tuple[int, int, int]]] = (
        DEFAULT_FG, False, False, None
    )
    for line in lines[:rows]:
        cells, state = _parse_ansi_line_state(line, cols, state)
        screen.append(cells)
    while len(screen) < rows:
        screen.append([(" ", state[0], state[1], state[2], state[3])] * cols)
    return screen


def blank_screen(cols: int, rows: int) -> List[List[Cell]]:
    return [[(" ", DEFAULT_FG, False, False, TERMINAL_BG) for _ in range(cols)] for _ in range(rows)]


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------


def _find_font(candidates: Sequence[str], env_var: str) -> str:
    override = os.environ.get(env_var)
    if override and Path(override).is_file():
        return override
    for path in candidates:
        if Path(path).is_file():
            return path
    raise SystemExit(
        "A DejaVu Sans Mono font is required to render MattFlix GIFs.\n"
        "Install your distribution's DejaVu fonts package or set "
        f"{env_var}=/path/to/DejaVuSansMono.ttf"
    )


def build_palette_image() -> Image.Image:
    """Build one shared palette with base colours plus antialias shades."""
    colors: List[Tuple[int, int, int]] = []
    seen = set()

    def add(color: Tuple[int, int, int]) -> None:
        c = (int(color[0]), int(color[1]), int(color[2]))
        if c not in seen:
            seen.add(c)
            colors.append(c)

    for special in (TERMINAL_BG, OUTER_BG, BORDER, DEFAULT_FG, (102, 102, 102)):
        add(special)
        for level in (0.78, 0.60, 0.44, 0.30, 0.20, 0.11):
            add(tuple(int(v * level) for v in special))
    bases: List[Tuple[int, int, int]] = []
    for table in (NORMAL, BRIGHT):
        for idx in range(8):
            c = table[idx]
            if c not in bases and c not in (TERMINAL_BG, (0, 0, 0)):
                bases.append(c)
    for base in bases:
        add(base)
        for level in (0.82, 0.68, 0.54, 0.42, 0.31, 0.22, 0.14, 0.08):
            add(tuple(int(v * level) for v in base))
    # Pad to a full 256-entry palette so Pillow treats it as a palette image.
    flat = [v for c in colors[:256] for v in c]
    flat.extend([0] * (768 - len(flat)))
    pal = Image.new("P", (1, 1))
    pal.putpalette(flat)
    return pal


class TerminalRenderer:
    """Convert styled terminal cells into pixel frames."""

    def __init__(self, cols: int, rows: int, font_size: int = 15, pad: int = 12) -> None:
        self.cols = int(cols)
        self.rows = int(rows)
        self.pad = int(pad)
        self.font_path = _find_font(FONT_CANDIDATES, "CATFLIX_GIF_FONT")
        self.bold_font_path = _find_font(BOLD_FONT_CANDIDATES, "CATFLIX_GIF_FONT_BOLD")
        self.font = ImageFont.truetype(self.font_path, int(font_size))
        self.bold_font = ImageFont.truetype(self.bold_font_path, int(font_size))
        self.cell_w = max(6, int(math.ceil(self.font.getlength("M"))))
        ascent, descent = self.font.getmetrics()
        self.ascent = ascent
        self.cell_h = ascent + descent + 2
        self.width = self.cols * self.cell_w + self.pad * 2
        self.height = self.rows * self.cell_h + self.pad * 2
        self.palette_image = build_palette_image()

    def render(self, screen: Sequence[Sequence[Cell]]) -> Image.Image:
        img = Image.new("RGB", (self.width, self.height), OUTER_BG)
        draw = ImageDraw.Draw(img)
        pad = self.pad
        draw.rectangle(
            [pad - 1, pad - 1, self.width - pad, self.height - pad],
            fill=TERMINAL_BG,
            outline=BORDER,
        )
        cw, ch = self.cell_w, self.cell_h
        baseline_offset = self.ascent + 1
        for r in range(self.rows):
            row = screen[r] if r < len(screen) else ()
            top = pad + r * ch
            baseline = top + baseline_offset
            for c in range(self.cols):
                if c >= len(row):
                    break
                cell = row[c]
                glyph, fg, bold, dim = cell[:4]
                cell_bg = cell[4] if len(cell) > 4 else None
                x = pad + c * cw
                if cell_bg is not None:
                    draw.rectangle(
                        [x, top, x + cw - 1, top + ch - 1],
                        fill=cell_bg,
                    )
                if not glyph or glyph == " ":
                    continue
                color = tuple(int(v * 0.72) for v in fg) if dim else fg
                rect = BLOCK_RECTS.get(glyph)
                if rect is not None:
                    lf, tf, rf, bf = rect
                    x0 = x + int(round(lf * cw))
                    x1 = x + int(round(rf * cw)) - 1
                    y0 = top + int(round(tf * ch))
                    y1 = top + int(round(bf * ch)) - 1
                    if x1 >= x0 and y1 >= y0:
                        draw.rectangle([x0, y0, x1, y1], fill=color)
                    continue
                draw.text(
                    (x, baseline),
                    glyph,
                    font=self.bold_font if bold else self.font,
                    fill=color,
                    anchor="ls",
                )
        return img

    def quantize(self, rgb: Image.Image) -> Image.Image:
        return rgb.quantize(palette=self.palette_image, dither=Image.Dither.NONE)


# ---------------------------------------------------------------------------
# tmux capture helpers
# ---------------------------------------------------------------------------

TMUX_SOCKET = "catflix-gif-rec"
_ACTIVE_SESSIONS: set = set()


def record_env() -> Dict[str, str]:
    """Environment that guarantees recording subprocesses never touch hardware."""
    env = dict(os.environ)
    env["CATFLIX_DISABLE_SPOTLIGHT"] = "1"
    env["CATFLIX_DISABLE_BATTERY"] = "1"
    return env


def install_signal_handlers() -> None:
    """Turn termination signals into KeyboardInterrupt so cleanup runs."""
    def _handler(_signum: int, _frame: Any) -> None:
        raise KeyboardInterrupt
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        try:
            signal.signal(sig, _handler)
        except (ValueError, OSError):
            pass


def _require_tmux() -> str:
    path = shutil.which("tmux")
    if not path:
        raise SystemExit(
            "tmux is required to record MattFlix GIFs from the running app.\n"
            "Install tmux with your package manager, then run this script again."
        )
    return path


def _tmux(*args: str, check: bool = False) -> subprocess.CompletedProcess:
    cmd = ["tmux", "-L", TMUX_SOCKET, *args]
    try:
        proc = subprocess.run(cmd, text=True, capture_output=True, timeout=20)
    except subprocess.TimeoutExpired:
        proc = subprocess.CompletedProcess(cmd, 1, "", "tmux command timed out")
    except OSError as exc:
        proc = subprocess.CompletedProcess(cmd, 1, "", str(exc))
    if check and proc.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd)} failed: {proc.stderr.strip()}")
    return proc


def _session_name(base: str) -> str:
    clean = re.sub(r"[^A-Za-z0-9_-]", "-", base)[:28]
    return f"cf-{os.getpid()}-{clean}"[:48]


def start_app_session(
    name: str,
    argv: Sequence[str],
    cols: int,
    rows: int,
    extra_env: Optional[Dict[str, Any]] = None,
) -> str:
    session = _session_name(name)
    _tmux("kill-session", "-t", session)
    # Forward MattFlix tasks-channel settings so CH 98 can be recorded with
    # sample data (and git sync disabled) instead of a real private list.
    # Live TV recordings use only the local synthetic test source unless a
    # recording definition explicitly opts in to a real public source.
    merged_env: Dict[str, str] = {}
    for key in (
        "CATFLIX_TASKS_FILE", "CATFLIX_TASKS_REPO", "CATFLIX_TASKS_NO_GIT",
        "CATFLIX_LIVE_TEST_SOURCE", "CATFLIX_LIVE_TEST_CAPTIONS",
        "CATFLIX_CINEMA_TEST_SOURCE", "CATFLIX_CINEMA_STATE_DIR",
        "CATFLIX_CINEMA_CACHE_DIR", "CATFLIX_CINEMA_HIGH_CONTRAST",
        "CATFLIX_CINEMA_COLOR",
    ):
        if os.environ.get(key):
            merged_env[key] = os.environ[key]
    if isinstance(extra_env, dict):
        for key, value in extra_env.items():
            if key and value is not None:
                merged_env[str(key)] = str(value)
    passthrough = [f"{key}={value}" for key, value in merged_env.items()]
    command = shlex.join(
        [
            "env",
            "TERM=xterm-256color",
            "LANG=C.UTF-8",
            "LC_ALL=C.UTF-8",
            "CATFLIX_DISABLE_SPOTLIGHT=1",
            "CATFLIX_DISABLE_BATTERY=1",
            *passthrough,
            *argv,
        ]
    )
    try:
        proc = _tmux(
            "new-session", "-d", "-s", session,
            "-x", str(cols), "-y", str(rows),
            "-c", str(ROOT),
            command,
            check=True,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"could not start tmux session {session}: {proc.stderr.strip()}")
    except Exception:
        _tmux("kill-session", "-t", session)
        raise
    _ACTIVE_SESSIONS.add(session)
    return session


def _terminate_session(session: str, quit_keys: int = 1) -> None:
    _ACTIVE_SESSIONS.discard(session)
    for _ in range(max(0, int(quit_keys))):
        _tmux("send-keys", "-t", session, "q")
        time.sleep(0.12)
    _tmux("kill-session", "-t", session)


def stop_app_session(session: str) -> None:
    _terminate_session(session, quit_keys=1)


def cleanup_sessions() -> None:
    """Stop every tracked recording session and the private tmux server."""
    for session in list(_ACTIVE_SESSIONS):
        _terminate_session(session, quit_keys=0)
    _ACTIVE_SESSIONS.clear()
    _tmux("kill-server")


def capture_screen(session: str, cols: int, rows: int) -> List[List[Cell]]:
    proc = _tmux("capture-pane", "-p", "-e", "-t", session)
    if proc.returncode != 0:
        raise RuntimeError(
            f"tmux capture failed for {session}: {proc.stderr.strip()}. "
            "The app may have exited early; check its startup output."
        )
    return parse_capture(proc.stdout, cols, rows)


def send_key(session: str, key: str) -> None:
    _tmux("send-keys", "-t", session, "-l", key)


def app_argv(*extra: str) -> List[str]:
    return [sys.executable, str(ROOT / "catflix.py"), "--no-spotlight", *extra]


def _wait_until(target: float) -> None:
    wait = target - time.monotonic()
    if wait > 0:
        time.sleep(wait)


def capture_frames(
    session: str,
    seconds: float,
    fps: int,
    cols: int,
    rows: int,
    renderer: TerminalRenderer,
    progress: Optional[Callable[[int, int], None]] = None,
    events: Optional[Sequence[Dict[str, Any]]] = None,
) -> List[Image.Image]:
    """Capture real rendered frames from the running tmux session."""
    total = max(1, int(round(seconds * fps)))
    frames: List[Image.Image] = []
    interval = 1.0 / float(fps)
    start = time.monotonic()
    pending = sorted(
        (
            (float(event.get("at", 0.0)), str(event.get("key", "")))
            for event in (events or [])
            if isinstance(event, dict) and event.get("key")
        ),
        key=lambda item: item[0],
    )
    for i in range(total):
        target = start + i * interval
        _wait_until(target)
        elapsed = time.monotonic() - start
        while pending and elapsed >= pending[0][0]:
            _at, key = pending.pop(0)
            _tmux("send-keys", "-t", session, key)
        screen = capture_screen(session, cols, rows)
        rgb = renderer.render(screen)
        frames.append(renderer.quantize(rgb))
        if progress is not None:
            progress(i + 1, total)
    return frames


# ---------------------------------------------------------------------------
# Channel recording
# ---------------------------------------------------------------------------


def record_channel(
    spec: Dict[str, Any],
    cfg: Dict[str, Any],
    renderer: TerminalRenderer,
    cols: int,
    rows: int,
    fps: int,
    duration: float,
    seed: Optional[int],
) -> List[Image.Image]:
    channel = str(spec["channel"])
    use_seed = int(seed if seed is not None else spec.get("seed", 1))
    argv = ["--channel", channel, "--no-logo", "--no-jokes", "--fps", "30", "--seed", str(use_seed)]
    if spec.get("news_offline"):
        argv.append("--news-offline")
    session = start_app_session(
        f"ch-{spec['name']}",
        app_argv(*argv),
        cols,
        rows,
        extra_env=spec.get("env") if isinstance(spec.get("env"), dict) else None,
    )
    try:
        time.sleep(0.65)  # first painted frame + scene warm-up
        if spec.get("open_guide"):
            # Right arrow opens the real full-screen guide in the live app.
            _tmux("send-keys", "-t", session, "Right")
            time.sleep(0.45)
            for _ in range(int(spec.get("guide_down", 0))):
                _tmux("send-keys", "-t", session, "Down")
                time.sleep(0.10)
        return capture_frames(
            session, duration, fps, cols, rows, renderer,
            events=spec.get("key_events") if isinstance(spec.get("key_events"), list) else None,
        )
    finally:
        stop_app_session(session)


# ---------------------------------------------------------------------------
# Trailer
# ---------------------------------------------------------------------------


def _logo_lines() -> Sequence[str]:
    try:
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        import catflix  # local module; importing it does not start curses

        return catflix.LOGO_LINES
    except Exception:
        return ("MATTFLIX",)


def build_closing_screen(
    cols: int,
    rows: int,
    logo_mid_col: int,
    tagline: str,
    closing: str,
) -> List[List[Cell]]:
    screen = blank_screen(cols, rows)
    logo = _logo_lines()
    logo_w = max(len(line) for line in logo)
    start_y = max(3, rows // 2 - 9)

    def put(cx: int, y: int, text: str, fg: Tuple[int, int, int], bold: bool = False) -> None:
        if y < 0 or y >= rows:
            return
        for i, ch in enumerate(text):
            x = cx + i
            if 0 <= x < cols and ch != " ":
                screen[y][x] = (ch, fg, bold, False, TERMINAL_BG)

    # Golden/blue MattFlix logo built from the app's own startup art.
    for li, line in enumerate(logo):
        y = start_y + li
        x0 = max(0, (cols - logo_w) // 2)
        for ci, ch in enumerate(line):
            if ch == " ":
                continue
            x = x0 + ci
            if 0 <= x < cols and 0 <= y < rows:
                screen[y][x] = (ch, BRIGHT[3] if ci >= logo_mid_col else BRIGHT[4], True, False, TERMINAL_BG)

    # Decorative sparkles.
    for sx, sy, ch, color in (
        (6, 4, "✦", BRIGHT[3]), (cols - 8, 5, "✦", BRIGHT[6]),
        (10, rows - 7, "·", NORMAL[6]), (cols - 11, rows - 6, "✦", BRIGHT[3]),
        (cols // 2 - 12, start_y - 2, "·", BRIGHT[6]), (cols // 2 + 12, start_y - 2, "·", BRIGHT[6]),
    ):
        if 0 <= sx < cols and 0 <= sy < rows:
            screen[sy][sx] = (ch, color, False, False, TERMINAL_BG)

    tag_y = min(rows - 6, start_y + len(logo) + 2)
    put(max(0, (cols - len(tagline)) // 2), tag_y, tagline, NORMAL[6], bold=False)
    # A thin golden rule with a central star.
    rule_y = tag_y + 2
    rule_w = min(cols - 16, max(len(closing) + 10, 38))
    rule_x = (cols - rule_w) // 2
    if 0 <= rule_y < rows:
        for k in range(rule_w):
            ch = "─"
            if k == rule_w // 2:
                ch = "✦"
            elif k in (1, rule_w - 2):
                ch = "·"
            x = rule_x + k
            if 0 <= x < cols:
                screen[rule_y][x] = (ch, BRIGHT[3], True, False, TERMINAL_BG)
    closing_y = rule_y + 2
    put(max(0, (cols - len(closing)) // 2), closing_y, closing, BRIGHT[3], bold=True)
    return screen


def record_trailer(
    trailer_cfg: Dict[str, Any],
    renderer: TerminalRenderer,
    cols: int,
    rows: int,
    fps: int,
    seed: Optional[int],
) -> List[Image.Image]:
    seed_value = int(seed if seed is not None else trailer_cfg.get("seed", 7))
    frames: List[Image.Image] = []

    # 1. Startup logo captured from the real app (no --no-logo flag).
    logo_seconds = float(trailer_cfg.get("logo_seconds", 2.2))
    session = start_app_session(
        "trailer-logo",
        app_argv("--no-jokes", "--fps", "30", "--seed", str(seed_value)),
        cols,
        rows,
    )
    try:
        time.sleep(0.25)
        frames.extend(capture_frames(session, logo_seconds, fps, cols, rows, renderer))
    finally:
        # Any key skips the logo; the following q exits the channel menu.
        _terminate_session(session, quit_keys=2)

    # 2. Real previews of the configured channels (all 17 in the default
    #    lineup is optional), with real TV-static transitions triggered by
    #    tuning keys in the live app.
    segments = trailer_cfg.get("segments") or [
        {"channel": str(i), "seconds": 1.15} for i in range(1, 7)
    ]
    session = start_app_session(
        "trailer-channels",
        app_argv("--channel", "1", "--no-logo", "--no-jokes", "--fps", "30", "--seed", str(seed_value)),
        cols,
        rows,
    )
    try:
        time.sleep(0.65)
        for idx, segment in enumerate(segments):
            if idx > 0:
                send_key(session, str(segment["channel"]))
            frames.extend(
                capture_frames(session, float(segment["seconds"]), fps, cols, rows, renderer)
            )
    finally:
        stop_app_session(session)

    # 3. Closing card rendered with the app's logo art and both taglines.
    closing_screen = build_closing_screen(
        cols,
        rows,
        logo_mid_col=27,
        tagline=str(trailer_cfg.get("tagline", "All the entertainment. None of the subscription fees. Just paws.")),
        closing=str(trailer_cfg.get("closing", "Made for cats. Enjoyed by humans.")),
    )
    closing_seconds = float(trailer_cfg.get("closing_seconds", 2.2))
    card_rgb = renderer.render(closing_screen)
    card_frame = renderer.quantize(card_rgb)
    frames.extend([card_frame.copy() for _ in range(max(1, int(round(closing_seconds * fps))))])
    return frames


# ---------------------------------------------------------------------------
# Saving and CLI
# ---------------------------------------------------------------------------


def save_gif(frames: Sequence[Image.Image], path: Path, fps: int) -> None:
    if not frames:
        raise RuntimeError(f"no frames captured for {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    # Pillow's optimizer merges identical trailing frames (for example the
    # closing card) into a longer frame duration automatically.
    frames[0].save(
        path,
        format="GIF",
        save_all=True,
        append_images=list(frames[1:]),
        duration=max(20, int(round(1000.0 / float(fps)))),
        loop=0,
        optimize=True,
    )


def load_config(path: Path) -> Dict[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def _progress_printer(label: str) -> Callable[[int, int], None]:
    state = {"last": -1}

    def update(done: int, total: int) -> None:
        pct = int(done * 100 / max(1, total))
        bucket = pct // 10
        if bucket != state["last"] or done == total:
            state["last"] = bucket
            print(f"  {label}: {done}/{total} frames ({pct}%)", flush=True)

    return update


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Record the real MattFlix app as README GIFs using tmux + Pillow.",
    )
    parser.add_argument("--config", default=str(DEFAULT_CONFIG), help="Recording definitions JSON.")
    parser.add_argument(
        "--only",
        default="",
        help="Comma-separated GIF names or channel keys (mouse-hunt, fish, trailer, ...). Default: all.",
    )
    parser.add_argument("--no-trailer", action="store_true", help="Skip catflix-trailer.gif.")
    parser.add_argument("--fps", type=int, default=None, help="Override capture/GIF FPS (default: config).")
    parser.add_argument("--duration", type=float, default=None, help="Override each channel duration in seconds.")
    parser.add_argument("--cols", type=int, default=None, help="Override terminal columns.")
    parser.add_argument("--rows", type=int, default=None, help="Override terminal rows.")
    parser.add_argument("--seed", type=int, default=None, help="Override all recording seeds.")
    parser.add_argument("--output-dir", default=str(DEFAULT_OUTPUT_DIR), help="Directory for generated GIFs.")
    args = parser.parse_args(argv)

    install_signal_handlers()
    _require_tmux()
    cfg = load_config(Path(args.config))
    term = cfg.get("terminal", {})
    cols = int(args.cols or term.get("cols", 120))
    rows = int(args.rows or term.get("rows", 36))
    fps = int(args.fps or cfg.get("capture_fps", 15))
    font_size = int(cfg.get("font_size", 15))
    output_dir = Path(args.output_dir).resolve()
    gifs = list(cfg.get("gifs", []))
    trailer_cfg = cfg.get("trailer")

    only_tokens = [t.strip().lower() for t in args.only.split(",") if t.strip()]
    names = {spec["name"] for spec in gifs}
    if trailer_cfg:
        names.add(trailer_cfg.get("name", "catflix-trailer"))
    channel_aliases = {
        str(spec.get("channel", "")).lower(): spec["name"] for spec in gifs
    } | {
        str(spec.get("channel_key", "")).lower(): spec["name"] for spec in gifs
    } | {
        "fish": "fish-tank", "mouse": "mouse-hunt", "bird": "bird-watch",
        "bug": "bug-invasion", "space-cats": "space-cats", "cats": "space-cats",
        "fire": "cozy-fireplace", "cozy": "cozy-fireplace", "christmas": "cozy-fireplace",
        "fireplace": "cozy-fireplace", "fireplace247": "fireplace-247",
        "flame": "fireplace-247", "247": "fireplace-247",
        "bible": "bible-stories", "classics": "classics",
        "rainy": "rainy-night", "library": "old-library", "old-library": "old-library",
        "midnight": "midnight-express", "mountain": "mountain-retreat",
        "cafe": "late-night-cafe", "lighthouse": "lighthouse", "zen": "zen-garden",
        "aurora": "northern-lights", "orbit": "orbital-observatory",
        "2002": "back-to-2002", "sanctuary": "quiet-sanctuary", "sunset": "ocean-sunset",
        "capitol": "capitol-live", "capitol-live": "capitol-live", "capitol_live": "capitol-live",
        "earth": "earth-from-space", "nasa": "earth-from-space", "earth-from-space": "earth-from-space", "earth_from_space": "earth-from-space",
        "wildlife": "wildlife-live", "wildlife-live": "wildlife-live", "wildlife_live": "wildlife-live",
        "omaha": "omaha-live", "omaha-live": "omaha-live", "omaha_live": "omaha-live", "skycam": "omaha-live",
        "trailer": "catflix-trailer",
    }
    selected = set()
    for token in only_tokens:
        if token in ("all", "*"):
            selected.update(names)
        elif token in names:
            selected.add(token)
        elif token in channel_aliases:
            selected.add(channel_aliases[token])
        else:
            raise SystemExit(f"unknown --only target {token!r}; choose from: {', '.join(sorted(names))}")
    if not selected:
        selected = {spec["name"] for spec in gifs}
        if trailer_cfg and not args.no_trailer:
            selected.add(trailer_cfg.get("name", "catflix-trailer"))

    renderer = TerminalRenderer(cols, rows, font_size=font_size)
    print(
        f"MattFlix GIF recorder: terminal {cols}x{rows}, {fps} fps, "
        f"image {renderer.width}x{renderer.height}, output {output_dir}",
        flush=True,
    )
    exit_code = 0
    try:
        for spec in gifs:
            name = spec["name"]
            if name not in selected:
                continue
            duration = float(args.duration or spec.get("duration", 9.0))
            out_path = output_dir / f"{name}.gif"
            print(f"[{name}] recording live CH {spec['channel']} for {duration:g}s...", flush=True)
            started = time.monotonic()
            frames = record_channel(spec, cfg, renderer, cols, rows, fps, duration, args.seed)
            print(f"[{name}] captured {len(frames)} frames in {time.monotonic() - started:.1f}s; encoding...", flush=True)
            save_gif(frames, out_path, fps)
            size_mb = out_path.stat().st_size / (1024 * 1024)
            print(f"[{name}] wrote {out_path} ({size_mb:.2f} MB, {len(frames)} frames)", flush=True)
            del frames
        if trailer_cfg and trailer_cfg.get("name", "catflix-trailer") in selected:
            name = trailer_cfg.get("name", "catflix-trailer")
            out_path = output_dir / f"{name}.gif"
            print(f"[{name}] recording startup logo, live channel previews, and closing card...", flush=True)
            started = time.monotonic()
            frames = record_trailer(trailer_cfg, renderer, cols, rows, fps, args.seed)
            print(f"[{name}] captured {len(frames)} frames in {time.monotonic() - started:.1f}s; encoding...", flush=True)
            save_gif(frames, out_path, fps)
            size_mb = out_path.stat().st_size / (1024 * 1024)
            print(f"[{name}] wrote {out_path} ({size_mb:.2f} MB, {len(frames)} frames)", flush=True)
            del frames
    except KeyboardInterrupt:
        print("Interrupted.", file=sys.stderr)
        exit_code = 130
    except Exception as exc:
        print(f"Recording failed: {exc}", file=sys.stderr)
        exit_code = 1
    finally:
        cleanup_sessions()
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())

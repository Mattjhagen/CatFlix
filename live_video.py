"""Reusable live video -> ASCII terminal television engine for MattFlix.

FFmpeg is an optional external dependency.  The engine has no X11, Wayland,
desktop or graphical player requirement.  It decodes one authorized HLS or
direct video source at a time only while a live channel is being watched,
keeps a bounded frame buffer, and terminates its subprocesses cleanly.

The module is intentionally independent from curses so it can be reused by
MattFlix or by a small terminal client.  ``AsciiFrame.to_ansi()`` renders
24-bit ANSI colour; the MattFlix adapter maps cells to the existing curses
palette in ``channels/live_tv.py``.
"""

from __future__ import annotations

import base64
import collections
import dataclasses
import math
import os
import re
import shlex
import shutil
import signal
import subprocess
import tempfile
import textwrap
import threading
import time
import urllib.request
from typing import Any, Callable, Deque, Dict, Iterable, List, Optional, Sequence, Tuple

from sprites import (
    BLUE,
    BROWN,
    CYAN,
    DEFAULT,
    DIM,
    GREEN,
    MAGENTA,
    ORANGE,
    PINK,
    RED,
    SKY,
    WHITE,
    YELLOW,
)

# Character luminance ramp from dark to bright.  The leading space keeps
# dark pixels on the terminal's true black background.
LUMINANCE_RAMP = " .:-=+*#%@"
CAPTION_ROWS_WIDE = 4
CAPTION_ROWS_MEDIUM = 3
DEFAULT_LIVE_FPS = 10
MIN_LIVE_FPS = 8
MAX_LIVE_FPS = 12
BOUNDED_FRAME_BUFFER = 3

CAPTION_LABEL_BROADCASTER = "CC BROADCASTER"
CAPTION_LABEL_AI = "AI CAPTIONS (WHISPER)"
CAPTION_LABEL_MOVIE = "CC MOVIE SUBTITLES"
CAPTION_LABEL_UNAVAILABLE = "CAPTIONS UNAVAILABLE"

_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_TAG_RE = re.compile(r"<[^>]+>")
_ASS_TAG_RE = re.compile(r"\{[^}]*\}")

# Approximate RGB values for the existing MattFlix 16-colour screen palette.
# The live converter uses these to pick a readable coloured style while
# keeping every background cell black.
STYLE_RGB: Tuple[Tuple[int, Tuple[int, int, int]], ...] = (
    (WHITE, (255, 255, 255)),
    (YELLOW, (255, 235, 80)),
    (ORANGE, (255, 155, 55)),
    (RED, (255, 80, 80)),
    (GREEN, (80, 220, 100)),
    (CYAN, (80, 220, 235)),
    (SKY, (155, 205, 230)),
    (BLUE, (80, 120, 235)),
    (MAGENTA, (235, 85, 200)),
    (PINK, (245, 160, 200)),
    (BROWN, (180, 125, 75)),
)

# ---------------------------------------------------------------------------
# Source and caption data
# ---------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class ResolvedSource:
    """One verified stream candidate returned by a channel resolver."""

    url: str
    label: str = ""
    source_page: str = ""
    captions_url: str = ""
    caption_kind: str = "broadcaster"
    synthetic: bool = False
    headers: Tuple[Tuple[str, str], ...] = ()
    start_seconds: float = 0.0
    duration: Optional[float] = None
    synthetic_seed: int = 7
    synthetic_pattern: str = "bars"
    # Remote decoding: run FFmpeg on the owner's R510 over read-only SSH and
    # receive only small RGB frames on stdout.  Empty remote_host means local
    # decoding.
    remote_host: str = ""
    remote_ffmpeg: str = "ffmpeg"
    remote_ssh: str = "ssh"


@dataclasses.dataclass
class SourceResolution:
    """Result of resolving a channel's public sources.

    Empty ``sources`` means the channel should show its offline slate.  The
    ``status`` string is shown on that slate and never invents availability.
    """

    sources: List[ResolvedSource] = dataclasses.field(default_factory=list)
    status: str = ""
    source_summary: str = ""


@dataclasses.dataclass(frozen=True)
class Cue:
    start: float
    end: float
    text: str
    kind: str = "broadcaster"


def _clean_caption_text(value: str) -> str:
    text = _TAG_RE.sub("", str(value or ""))
    text = _CONTROL_RE.sub("", text)
    return " ".join(text.replace("\r", " ").replace("\n", " ").split())


def _parse_timestamp(value: str) -> Optional[float]:
    clean = str(value or "").strip().replace(",", ".")
    match = re.match(r"^(?:(\d+):)?(\d{1,2}):(\d{1,2})(?:\.(\d{1,3}))?$", clean)
    if not match:
        return None
    hours = int(match.group(1) or 0)
    minutes = int(match.group(2))
    seconds = int(match.group(3))
    millis = int((match.group(4) or "0").ljust(3, "0")[:3])
    return hours * 3600.0 + minutes * 60.0 + seconds + millis / 1000.0


def parse_webvtt(text: str, kind: str = "broadcaster") -> List[Cue]:
    """Parse WebVTT cues, ignoring NOTE/STYLE/REGION blocks."""
    cues: List[Cue] = []
    raw = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    blocks = re.split(r"\n\s*\n", raw)
    for block in blocks:
        lines = [line.strip("\ufeff") for line in block.split("\n")]
        if not lines:
            continue
        head = lines[0].strip()
        if head.upper().startswith(("WEBVTT", "NOTE", "STYLE", "REGION")):
            # A WEBVTT header can share a block with the first cue when there
            # is no blank line; remove only the header line.
            if head.upper().startswith("WEBVTT"):
                lines = lines[1:]
            else:
                continue
        timing_index = next((i for i, line in enumerate(lines) if "-->" in line), -1)
        if timing_index < 0:
            continue
        timing = lines[timing_index]
        left, right = timing.split("-->", 1)
        start = _parse_timestamp(left.strip())
        end_token = right.strip().split()[0] if right.strip() else ""
        end = _parse_timestamp(end_token)
        if start is None or end is None or end < start:
            continue
        body = _clean_caption_text(" ".join(lines[timing_index + 1:]))
        if body:
            cues.append(Cue(start=start, end=end, text=body, kind=kind))
    cues.sort(key=lambda cue: (cue.start, cue.end))
    return cues


def parse_srt(text: str, kind: str = "broadcaster") -> List[Cue]:
    """Parse SubRip (SRT) cues."""
    cues: List[Cue] = []
    raw = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    blocks = re.split(r"\n\s*\n", raw)
    for block in blocks:
        lines = [line.strip() for line in block.split("\n") if line.strip()]
        timing_index = next((i for i, line in enumerate(lines) if "-->" in line), -1)
        if timing_index < 0:
            continue
        left, right = lines[timing_index].split("-->", 1)
        start = _parse_timestamp(left.strip())
        end = _parse_timestamp(right.strip().split()[0] if right.strip() else "")
        if start is None or end is None or end < start:
            continue
        body = _clean_caption_text(" ".join(lines[timing_index + 1:]))
        if body:
            cues.append(Cue(start=start, end=end, text=body, kind=kind))
    cues.sort(key=lambda cue: (cue.start, cue.end))
    return cues


def parse_ass(text: str, kind: str = "movie") -> List[Cue]:
    """Parse Advanced SubStation Alpha (ASS/SSA) dialogue cues."""
    cues: List[Cue] = []
    raw = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    in_events = False
    fields: List[str] = []
    for line in raw.split("\n"):
        stripped = line.strip()
        lower = stripped.lower()
        if lower.startswith("["):
            in_events = lower == "[events]"
            fields = []
            continue
        if not in_events:
            continue
        if lower.startswith("format:"):
            fields = [part.strip().lower() for part in stripped.split(":", 1)[1].split(",")]
            continue
        if not lower.startswith("dialogue:"):
            continue
        body = stripped.split(":", 1)[1].lstrip()
        if fields:
            parts = body.split(",", len(fields) - 1)
            if len(parts) < len(fields):
                continue
            record = dict(zip(fields, parts))
        else:
            parts = body.split(",", 9)
            if len(parts) < 10:
                continue
            record = dict(zip(("layer", "start", "end", "style", "name", "marginl", "marginr", "marginv", "effect", "text"), parts))
        start = _parse_timestamp(record.get("start", ""))
        end = _parse_timestamp(record.get("end", ""))
        if start is None or end is None or end < start:
            continue
        text_value = record.get("text", "")
        text_value = _ASS_TAG_RE.sub("", text_value)
        text_value = re.sub(r"\\[Nn]", " ", text_value).replace("\\h", " ")
        body_text = _clean_caption_text(text_value)
        if body_text:
            cues.append(Cue(start=start, end=end, text=body_text, kind=kind))
    cues.sort(key=lambda cue: (cue.start, cue.end))
    return cues


def parse_captions(text: str, kind: str = "broadcaster") -> List[Cue]:
    raw = str(text or "")
    lower = raw.lower()
    if "[events]" in lower and "dialogue:" in lower:
        return parse_ass(raw, kind="movie" if kind == "broadcaster" else kind)
    if "WEBVTT" in raw.upper() or re.search(r"\d{2}:\d{2}:\d{2}\.\d{3}\s*-->", raw):
        cues = parse_webvtt(raw, kind=kind)
        if cues or "WEBVTT" in raw.upper():
            return cues
    return parse_srt(raw, kind=kind)


def caption_rows_for_height(height: int) -> int:
    """Reserve 3-4 terminal rows for readable subtitles."""
    h = max(0, int(height))
    if h >= 20:
        return CAPTION_ROWS_WIDE
    if h >= 12:
        return CAPTION_ROWS_MEDIUM
    return 0


@dataclasses.dataclass
class CaptionManager:
    """Caption source state with clear broadcaster / AI / unavailable labels."""

    mode: str = "unavailable"  # broadcaster | whisper | unavailable | synthetic | movie
    broadcaster_cues: List[Cue] = dataclasses.field(default_factory=list)
    ai_cues: List[Cue] = dataclasses.field(default_factory=list)
    synthetic_cues: List[Cue] = dataclasses.field(default_factory=list)
    movie_cues: List[Cue] = dataclasses.field(default_factory=list)
    broadcaster_configured: bool = False
    whisper_available: bool = False
    last_error: str = ""
    unavailable_lines: Tuple[str, ...] = ("NO BROADCASTER CC", "LOCAL WHISPER OFF")

    def set_broadcaster_cues(self, cues: Iterable[Cue]) -> None:
        self.broadcaster_cues = sorted(list(cues), key=lambda cue: (cue.start, cue.end))
        if self.broadcaster_cues:
            self.mode = "broadcaster"

    def set_ai_cues(self, cues: Iterable[Cue]) -> None:
        self.ai_cues = sorted(list(cues), key=lambda cue: (cue.start, cue.end))
        if self.ai_cues and not self.broadcaster_cues:
            self.mode = "whisper"

    def set_synthetic_cues(self, cues: Iterable[Cue]) -> None:
        """Set clearly-labelled test captions for the local synthetic source."""
        self.synthetic_cues = sorted(list(cues), key=lambda cue: (cue.start, cue.end))
        if self.synthetic_cues:
            self.mode = "synthetic"

    def set_movie_cues(self, cues: Iterable[Cue]) -> None:
        self.movie_cues = sorted(list(cues), key=lambda cue: (cue.start, cue.end))
        if self.movie_cues:
            self.mode = "movie"

    def mark_broadcaster_configured(self, configured: bool = True) -> None:
        self.broadcaster_configured = bool(configured)
        if configured and self.mode == "unavailable":
            self.mode = "broadcaster"

    def mark_unavailable(self, error: str = "") -> None:
        self.last_error = str(error or "")
        if self.broadcaster_cues:
            self.mode = "broadcaster"
        elif self.ai_cues:
            self.mode = "whisper"
        else:
            self.mode = "unavailable"

    @property
    def label(self) -> str:
        if self.mode == "broadcaster":
            return CAPTION_LABEL_BROADCASTER
        if self.mode == "whisper":
            return CAPTION_LABEL_AI
        if self.mode == "movie":
            return CAPTION_LABEL_MOVIE
        if self.mode == "synthetic":
            return "CC SYNTHETIC TEST"
        return CAPTION_LABEL_UNAVAILABLE

    @property
    def label_style(self) -> int:
        if self.mode == "broadcaster":
            return YELLOW
        if self.mode == "whisper":
            return MAGENTA
        if self.mode in ("synthetic", "movie"):
            return CYAN
        return DIM

    def active_cue(self, t: float) -> Optional[Cue]:
        now = max(0.0, float(t))
        if self.mode == "broadcaster":
            cues = self.broadcaster_cues
        elif self.mode == "whisper":
            cues = self.ai_cues
        elif self.mode == "synthetic":
            cues = self.synthetic_cues
        elif self.mode == "movie":
            cues = self.movie_cues
        else:
            cues = []
        for cue in cues:
            if cue.start <= now < cue.end:
                return cue
        return None

    def lines_at(self, t: float, width: int, max_lines: int) -> Tuple[List[str], str, int]:
        """Return wrapped active caption lines, label and label style."""
        width = max(4, int(width))
        max_lines = max(0, int(max_lines))
        label = self.label
        style = self.label_style
        cue = self.active_cue(t)
        if max_lines <= 0:
            return [], label, style
        if cue is None:
            if self.mode == "unavailable":
                return list(self.unavailable_lines)[:max_lines], label, style
            return [], label, style
        wrapped = textwrap.wrap(cue.text, width=width, break_long_words=True, break_on_hyphens=False)
        if not wrapped:
            wrapped = [""]
        if len(wrapped) > max_lines:
            kept = wrapped[:max_lines]
            if kept:
                kept[-1] = kept[-1][: max(0, width - 1)].rstrip() + "…"
            wrapped = kept
        return [line[:width] for line in wrapped], label, style


def draw_caption_area(
    frame: Any,
    manager: Optional[CaptionManager],
    t: float,
    *,
    start_row: Optional[int] = None,
    rows: Optional[int] = None,
    width: Optional[int] = None,
    ascii_only: bool = False,
    source_text: str = "",
) -> None:
    """Draw the reserved black subtitle area at the bottom of ``frame``.

    The first reserved row shows the caption source label, clearly marking
    broadcaster captions, AI-generated captions or captions unavailable.  The
    remaining rows show up to three wrapped subtitle lines.
    """
    h = int(getattr(frame, "h", 0))
    w = int(getattr(frame, "w", 0))
    if h <= 0 or w <= 0:
        return
    cap_rows = caption_rows_for_height(h) if rows is None else max(0, min(h, int(rows)))
    if cap_rows <= 0:
        return
    start = (h - cap_rows) if start_row is None else max(0, min(h - cap_rows, int(start_row)))
    max_width = w if width is None else max(1, min(w, int(width)))
    # True black background for the entire reserved area.
    frame.fill(0, start, w, cap_rows, " ", DEFAULT)
    mgr = manager or CaptionManager(mode="unavailable")
    text_rows = max(0, cap_rows - 1)
    lines, label, label_style = mgr.lines_at(t, max(4, max_width - 4), text_rows)
    label_text = "CC: " + label if ascii_only else label
    # Keep the label distinguishable from the dialogue and the source trim.
    left = 2 if w >= 40 else 0
    frame.text(left, start, label_text, label_style, max_width=max(0, max_width - left))
    if source_text and w >= len(label_text) + len(source_text) + 8:
        trim = _clean_caption_text(source_text).upper()
        if trim:
            frame.text(max(left, w - len(trim) - 2), start, trim, DIM, max_width=max(0, w - 2))
    if text_rows > 0:
        for index, line in enumerate(lines[:text_rows]):
            if not line:
                continue
            clean = line
            if ascii_only:
                clean = "".join(ch if ord(ch) < 128 else "?" for ch in clean)
            # Center short lines; left-align long lines with a small margin.
            avail = max(0, max_width - 2 * left)
            text = clean[:avail]
            x = left + max(0, (avail - len(text)) // 2) if len(text) < avail - 8 else left
            frame.text(x, start + 1 + index, text, WHITE, max_width=avail)


# ---------------------------------------------------------------------------
# ASCII conversion
# ---------------------------------------------------------------------------


@dataclasses.dataclass
class LiveRenderSettings:
    """User-adjustable live rendering settings."""

    color: bool = True
    brightness: int = 0
    contrast: int = 0
    subtitle_rows: int = 0  # 0 = automatic (4 at 80x30, 3 on medium screens)
    cell_aspect: float = 0.5  # terminal cell width / cell height (~1:2)
    ramp: str = LUMINANCE_RAMP
    high_contrast: bool = False

    @classmethod
    def from_env(cls, env: Optional[Dict[str, str]] = None) -> "LiveRenderSettings":
        source = os.environ if env is None else env
        def _clamp_int(name: str, low: int, high: int) -> int:
            try:
                return max(low, min(high, int(str(source.get(name, "0")).strip())))
            except (TypeError, ValueError):
                return 0
        color_raw = str(source.get("CATFLIX_LIVE_COLOR", "1")).strip().lower()
        color = color_raw not in ("0", "false", "no", "off")
        try:
            subtitle_rows = max(0, min(4, int(str(source.get("CATFLIX_LIVE_SUBTITLE_ROWS", "0")).strip())))
        except (TypeError, ValueError):
            subtitle_rows = 0
        ramp_raw = str(source.get("CATFLIX_LIVE_RAMP", "") or "")
        ramp = ramp_raw if len(ramp_raw) >= 4 and ramp_raw[0] == " " else LUMINANCE_RAMP
        high_raw = str(source.get("CATFLIX_LIVE_HIGH_CONTRAST", "0")).strip().lower()
        high_contrast = high_raw in ("1", "true", "yes", "on")
        return cls(
            color=color,
            brightness=_clamp_int("CATFLIX_LIVE_BRIGHTNESS", -100, 100),
            contrast=_clamp_int("CATFLIX_LIVE_CONTRAST", -100, 100),
            subtitle_rows=subtitle_rows,
            ramp=ramp,
            high_contrast=high_contrast,
        )

    @property
    def contrast_factor(self) -> float:
        # 0 -> 1.0, +100 -> 2.0, -100 -> 0.2
        return max(0.2, min(3.0, 1.0 + float(self.contrast) / 100.0))

    def adjust_luma(self, value: float) -> float:
        centered = (float(value) - 128.0) * self.contrast_factor + 128.0
        return max(0.0, min(255.0, centered + float(self.brightness) * 2.55))


def nearest_palette_style(rgb: Tuple[int, int, int]) -> int:
    """Return the closest existing MattFlix foreground colour style."""
    r, g, b = rgb
    best_style = WHITE
    best_dist = 10 ** 9
    for style, (pr, pg, pb) in STYLE_RGB:
        # Weighted RGB distance is quick and gives pleasing terminal colours.
        dist = 2 * (r - pr) ** 2 + 4 * (g - pg) ** 2 + 3 * (b - pb) ** 2
        if dist < best_dist:
            best_dist = dist
            best_style = style
    return best_style


def aspect_corrected_dimensions(
    source_width: int,
    source_height: int,
    cols: int,
    rows: int,
    cell_aspect: float = 0.5,
) -> Tuple[int, int]:
    """Return the largest aspect-correct cell box inside ``cols`` x ``rows``.

    Terminal cells are about twice as tall as wide.  ``cell_aspect`` is the
    cell width divided by cell height (0.5 for a 1:2 cell).
    """
    cols = max(1, int(cols))
    rows = max(1, int(rows))
    sw = max(1, int(source_width))
    sh = max(1, int(source_height))
    aspect = out_aspect = float(sw) / float(sh)
    grid_aspect = (float(cols) * max(0.1, float(cell_aspect))) / float(rows)
    if grid_aspect <= 0:
        return cols, rows
    if aspect >= grid_aspect:
        fit_cols = cols
        fit_rows = max(1, int(round(cols * (float(sh) / float(sw)) * max(0.1, float(cell_aspect)))))
    else:
        fit_rows = rows
        fit_cols = max(1, int(round(rows * (float(sw) / float(sh)) / max(0.1, float(cell_aspect)))))
    return max(1, min(cols, fit_cols)), max(1, min(rows, fit_rows))


@dataclasses.dataclass
class AsciiFrame:
    """Rendered ASCII grid with foreground palette styles and RGB colours."""

    width: int
    height: int
    chars: List[str]
    styles: List[int]
    colors: List[int]  # packed 0xRRGGBB per cell
    timestamp: float = 0.0

    def __post_init__(self) -> None:
        size = self.width * self.height
        if len(self.chars) != size or len(self.styles) != size or len(self.colors) != size:
            raise ValueError("AsciiFrame buffers must match width * height")

    @property
    def rows(self) -> List[str]:
        return ["".join(self.chars[y * self.width:(y + 1) * self.width]) for y in range(self.height)]

    def text(self) -> str:
        return "\n".join(self.rows)

    def to_ansi(self, color: Optional[bool] = None) -> str:
        """Return terminal ANSI text with a true black background.

        Colored mode uses 24-bit foreground escapes; grayscale uses a bright
        white foreground.  The background is never changed from black.
        """
        use_color = True if color is None else bool(color)
        out: List[str] = ["\x1b[0m\x1b[40m"]
        last_style: Optional[int] = None
        last_rgb: Optional[int] = None
        for y in range(self.height):
            base = y * self.width
            for x in range(self.width):
                idx = base + x
                ch = self.chars[idx]
                if ch == " ":
                    out.append(" ")
                    last_style = None
                    last_rgb = None
                    continue
                style = self.styles[idx]
                rgb = self.colors[idx]
                if use_color:
                    if rgb != last_rgb:
                        r = (rgb >> 16) & 0xFF
                        g = (rgb >> 8) & 0xFF
                        b = rgb & 0xFF
                        out.append(f"\x1b[38;2;{r};{g};{b}m")
                        last_rgb = rgb
                        last_style = None
                elif style != last_style:
                    out.append("\x1b[97m")
                    last_style = style
                    last_rgb = None
                out.append(ch)
            if y < self.height - 1:
                out.append("\x1b[0m\x1b[40m\n")
        out.append("\x1b[0m")
        return "".join(out)


class AsciiRenderer:
    """Convert raw RGB video frames to aspect-correct ASCII cells."""

    def __init__(self, settings: Optional[LiveRenderSettings] = None) -> None:
        self.settings = settings or LiveRenderSettings()

    def content_rows(self, total_rows: int) -> int:
        h = max(0, int(total_rows))
        cap = self.settings.subtitle_rows or caption_rows_for_height(h)
        cap = min(cap, max(0, h - 1)) if h > 0 else 0
        return max(1, h - cap)

    def pixel_dimensions(self, cols: int, content_rows: int) -> Tuple[int, int]:
        """FFmpeg output size: width in columns, doubled height for 1:2 cells."""
        return max(1, int(cols)), max(2, int(content_rows) * 2)

    @staticmethod
    def ffmpeg_video_filter(width: int, pixel_height: int) -> str:
        """Aspect-preserving scale and black letterbox for terminal cells."""
        w = max(1, int(width))
        ph = max(2, int(pixel_height))
        return (
            f"scale={w}:{ph}:force_original_aspect_ratio=decrease,"
            f"pad={w}:{ph}:(ow-iw)/2:(oh-ih)/2:color=black"
        )

    def _adjust_rgb(self, r: float, g: float, b: float) -> Tuple[int, int, int]:
        s = self.settings
        if s.brightness == 0 and s.contrast == 0 and not s.high_contrast:
            return (int(max(0, min(255, r))), int(max(0, min(255, g))), int(max(0, min(255, b))))
        factor = max(s.contrast_factor, 1.8) if s.high_contrast else s.contrast_factor
        offset = s.brightness * 2.55
        out: List[int] = []
        for value in (r, g, b):
            adjusted = (value - 128.0) * factor + 128.0 + offset
            out.append(int(max(0, min(255, adjusted))))
        return out[0], out[1], out[2]

    def render(
        self,
        rgb: bytes,
        raw_width: int,
        raw_height: int,
        cols: int,
        rows: int,
        *,
        timestamp: float = 0.0,
    ) -> AsciiFrame:
        """Render ``rgb`` raw pixels into ``cols`` x ``rows`` ASCII cells."""
        cols = max(1, int(cols))
        rows = max(1, int(rows))
        rw = max(1, int(raw_width))
        rh = max(1, int(raw_height))
        if len(rgb) < rw * rh * 3:
            # Treat a short frame as black rather than reading past the buffer.
            rgb = bytes(rw * rh * 3)
        ramp = self.settings.ramp or LUMINANCE_RAMP
        max_index = len(ramp) - 1
        chars: List[str] = [" "] * (cols * rows)
        styles: List[int] = [DEFAULT] * (cols * rows)
        colors: List[int] = [0] * (cols * rows)
        color_mode = bool(self.settings.color)

        for cy in range(rows):
            y0 = int(cy * rh / rows)
            y1 = max(y0 + 1, int((cy + 1) * rh / rows))
            y1 = min(rh, y1)
            for cx in range(cols):
                x0 = int(cx * rw / cols)
                x1 = max(x0 + 1, int((cx + 1) * rw / cols))
                x1 = min(rw, x1)
                sr = sg = sb = 0
                count = 0
                for py in range(y0, y1):
                    row_base = py * rw * 3
                    for px in range(x0, x1):
                        idx = row_base + px * 3
                        sr += rgb[idx]
                        sg += rgb[idx + 1]
                        sb += rgb[idx + 2]
                        count += 1
                if count <= 0:
                    continue
                r = sr / count
                g = sg / count
                b = sb / count
                rr, gg, bb = self._adjust_rgb(r, g, b)
                luma = 0.2126 * rr + 0.7152 * gg + 0.0722 * bb
                # Brightness and contrast already applied; still apply to luma
                # for grayscale/custom ramps.
                luma = max(0.0, min(255.0, luma))
                index = int(luma / 256.0 * len(ramp))
                index = max(0, min(max_index, index))
                if index <= 0:
                    # True black background: dark cells stay blank and clear.
                    continue
                idx = cy * cols + cx
                chars[idx] = ramp[index]
                colors[idx] = (rr << 16) | (gg << 8) | bb
                if color_mode:
                    style = nearest_palette_style((rr, gg, bb))
                    # Avoid the dim/blue guide background styles; all live
                    # styles have a true black background.
                    if style in (DEFAULT, DIM):
                        style = SKY
                    styles[idx] = style
                else:
                    styles[idx] = WHITE if index >= max(1, max_index // 2) else SKY
        return AsciiFrame(cols, rows, chars, styles, colors, timestamp=float(timestamp))


# ---------------------------------------------------------------------------
# Synthetic local test source (no FFmpeg required)
# ---------------------------------------------------------------------------


class SyntheticVideoSource:
    """Deterministic local video test source.

    Generates changing colour bars, a moving bright block and a soft diagonal
    so ASCII rendering, captions, reconnection and performance can be tested
    without any network connection or external asset.
    """

    def __init__(self, width: int, height: int, *, seed: int = 7, pattern: str = "bars") -> None:
        self.width = max(1, int(width))
        self.height = max(2, int(height))
        self.seed = int(seed)
        self.pattern = pattern

    def frame_at(self, t: float) -> bytes:
        w, h = self.width, self.height
        buf = bytearray(w * h * 3)
        sec = float(t)
        for y in range(h):
            row = y * w * 3
            fy = y / max(1, h - 1)
            for x in range(w):
                fx = x / max(1, w - 1)
                # Smooth vertical colour bars with a moving hue rotation.
                phase = (fx * 3.0 + sec * 0.13 + self.seed * 0.01) % 1.0
                if phase < 0.33:
                    r = int(220 * (1.0 - fy * 0.5))
                    g = int(70 + 140 * (phase / 0.33))
                    b = 40
                elif phase < 0.66:
                    p = (phase - 0.33) / 0.33
                    r = int(40 + 100 * p)
                    g = int(200 * (1.0 - fy * 0.4))
                    b = int(80 + 150 * p)
                else:
                    p = (phase - 0.66) / 0.34
                    r = int(50 + 50 * p)
                    g = int(80 + 80 * (1.0 - fy))
                    b = int(220 * (1.0 - fy * 0.35))
                # Diagonal luminance ramp helps exercise the full character set.
                diag = 0.5 + 0.5 * math.sin((fx * 2.5 + fy * 2.0 + sec * 0.8) * math.tau)
                if self.pattern == "gradient":
                    r = g = b = int(255 * diag)
                else:
                    r = int(r * (0.35 + 0.75 * diag))
                    g = int(g * (0.35 + 0.75 * diag))
                    b = int(b * (0.35 + 0.75 * diag))
                # A moving bright block/circle gives clear motion between frames.
                cx = 0.5 + 0.33 * math.sin(sec * 0.9 + self.seed * 0.1)
                cy = 0.5 + 0.28 * math.cos(sec * 0.7 + self.seed * 0.07)
                dx = (fx - cx) / 0.14
                dy = (fy - cy) / 0.28
                if dx * dx + dy * dy < 1.0:
                    r = min(255, r + 140)
                    g = min(255, g + 130)
                    b = min(255, b + 120)
                # Station identification stripe.
                if 0.08 < fy < 0.14 and 0.06 < fx < 0.94:
                    r, g, b = 235, 235, 235
                idx = row + x * 3
                buf[idx] = max(0, min(255, r))
                buf[idx + 1] = max(0, min(255, g))
                buf[idx + 2] = max(0, min(255, b))
        return bytes(buf)


# ---------------------------------------------------------------------------
# Decoders and player
# ---------------------------------------------------------------------------


@dataclasses.dataclass
class DecodedFrame:
    timestamp: float
    rgb: bytes
    width: int
    height: int
    sequence: int


class DecoderError(RuntimeError):
    pass


class BaseDecoder:
    """Common interface for FFmpeg and synthetic decoders."""

    width: int
    height: int

    def start(self) -> None:  # pragma: no cover - interface
        raise NotImplementedError

    def take_latest(self) -> Optional[DecodedFrame]:
        raise NotImplementedError

    @property
    def ended(self) -> bool:
        return True

    @property
    def ever_produced(self) -> bool:
        return False

    @property
    def buffered_frames(self) -> int:
        return 0

    def stop(self) -> None:
        pass


def find_ffmpeg() -> Optional[str]:
    override = (os.environ.get("CATFLIX_FFMPEG") or "").strip()
    if override:
        path = shutil.which(override) or (override if os.path.isfile(override) and os.access(override, os.X_OK) else "")
        if path:
            return path
    return shutil.which("ffmpeg")


def build_ffmpeg_command(
    url: str,
    width: int,
    pixel_height: int,
    fps: int = 12,
    *,
    ffmpeg: str = "ffmpeg",
    extra_args: Optional[Sequence[str]] = None,
    user_agent: str = "MattFlix/2.5 (live ASCII television)",
    threads: Optional[int] = 2,
) -> List[str]:
    """Build a bounded rawvideo FFmpeg command for one live stream."""
    w = max(1, int(width))
    ph = max(2, int(pixel_height))
    rate = max(MIN_LIVE_FPS, min(MAX_LIVE_FPS, int(fps)))
    cmd = [
        ffmpeg,
        "-hide_banner",
        "-nostdin",
        "-loglevel", "error",
        "-flags", "low_delay",
        "-fflags", "nobuffer",
        "-rw_timeout", "15000000",
    ]
    if str(url).lower().startswith(("http://", "https://")):
        cmd.extend(["-user_agent", user_agent, "-reconnect", "1", "-reconnect_streamed", "1", "-reconnect_delay_max", "2"])
    if extra_args:
        cmd.extend(str(arg) for arg in extra_args)
    cmd.extend([
        "-i", str(url),
        "-an", "-sn", "-dn",
        "-vf", f"fps={rate}," + AsciiRenderer.ffmpeg_video_filter(w, ph),
    ])
    if threads is not None and int(threads) > 0:
        cmd.extend(["-threads", str(min(8, int(threads)))])
    cmd.extend([
        "-f", "rawvideo",
        "-pix_fmt", "rgb24",
        "pipe:1",
    ])
    return cmd


def build_movie_ffmpeg_command(
    path: str,
    width: int,
    pixel_height: int,
    fps: int = 12,
    *,
    start_seconds: float = 0.0,
    ffmpeg: str = "ffmpeg",
) -> List[str]:
    """Build a single local movie decode command with audio disabled."""
    extra: List[str] = []
    try:
        offset = max(0.0, float(start_seconds))
    except (TypeError, ValueError):
        offset = 0.0
    if offset > 0.0:
        extra.extend(["-ss", f"{offset:.3f}"])
    return build_ffmpeg_command(str(path), width, pixel_height, fps, ffmpeg=ffmpeg, extra_args=extra)


def build_remote_ffmpeg_command(
    ssh_bin: str,
    host: str,
    remote_cmd: Sequence[str],
    *,
    connect_timeout: int = 8,
) -> List[str]:
    """Wrap a read-only remote FFmpeg/FFprobe command for passwordless SSH.

    BatchMode prevents interactive prompts without weakening authentication or
    host-key checking.  Every remote argument is shell-quoted, so movie paths
    with spaces or shell metacharacters are passed as one literal argument.
    """
    clean_host = str(host or "").strip()
    if not clean_host or not re.match(r"^[A-Za-z0-9_.@:-]+$", clean_host):
        raise ValueError("Invalid remote SSH host alias")
    if not remote_cmd:
        raise ValueError("Remote command is empty")
    quoted_command = shlex.join(str(part) for part in remote_cmd)
    return [
        str(ssh_bin), "-o", "BatchMode=yes", "-o",
        f"ConnectTimeout={max(2, int(connect_timeout))}",
        clean_host, quoted_command,
    ]


class FfmpegDecoder(BaseDecoder):
    """Decode one stream with FFmpeg into a small bounded raw-frame buffer."""

    def __init__(
        self,
        url: str,
        width: int,
        pixel_height: int,
        *,
        fps: int = 12,
        ffmpeg: Optional[str] = None,
        extra_args: Optional[Sequence[str]] = None,
        buffer_size: int = BOUNDED_FRAME_BUFFER,
        headers: Sequence[Tuple[str, str]] = (),
        start_seconds: float = 0.0,
        remote_host: str = "",
        remote_ffmpeg: str = "ffmpeg",
        remote_ssh_bin: str = "ssh",
    ) -> None:
        self.url = str(url)
        try:
            self.start_seconds = max(0.0, float(start_seconds))
        except (TypeError, ValueError):
            self.start_seconds = 0.0
        self.width = max(1, int(width))
        self.height = max(2, int(pixel_height))
        self.fps = max(MIN_LIVE_FPS, min(MAX_LIVE_FPS, int(fps)))
        self.remote_host = str(remote_host or "").strip()
        self.remote_ffmpeg = str(remote_ffmpeg or "ffmpeg").strip() or "ffmpeg"
        self.remote_ssh_bin = str(remote_ssh_bin or "ssh").strip() or "ssh"
        self.ffmpeg = ffmpeg or (None if self.remote_host else find_ffmpeg())
        self.extra_args = list(extra_args or [])
        self.headers = list(headers)
        self.frame_bytes = self.width * self.height * 3
        self.sequence = 0
        self._buffer: Deque[DecodedFrame] = collections.deque(maxlen=max(1, min(4, int(buffer_size))))
        self._lock = threading.Lock()
        self._last_taken = 0
        self._stop = threading.Event()
        self._reader: Optional[threading.Thread] = None
        self._proc: Optional[subprocess.Popen[bytes]] = None
        self._ended = True
        self._ever_produced = False
        self._error = ""

    @property
    def frame_buffer(self) -> Deque[DecodedFrame]:
        return self._buffer

    @property
    def buffered_frames(self) -> int:
        with self._lock:
            return len(self._buffer)

    @property
    def ended(self) -> bool:
        if self._proc is None:
            return self._ended
        return self._ended or self._proc.poll() is not None

    @property
    def ever_produced(self) -> bool:
        return self._ever_produced

    @property
    def returncode(self) -> Optional[int]:
        return None if self._proc is None else self._proc.poll()

    @property
    def error(self) -> str:
        return self._error

    def start(self) -> None:
        if not self.ffmpeg and not self.remote_host:
            raise DecoderError("FFmpeg is not installed")
        extra = list(self.extra_args)
        if self.start_seconds > 0.0 and "-ss" not in extra:
            extra = ["-ss", f"{self.start_seconds:.3f}"] + extra
        binary = self.remote_ffmpeg if self.remote_host else str(self.ffmpeg)
        cmd = build_ffmpeg_command(
            self.url, self.width, self.height, self.fps,
            ffmpeg=binary, extra_args=extra,
        )
        if self.remote_host:
            # Keep R510 decoding polite for other server workloads.
            try:
                nice_level = int(os.environ.get("CATFLIX_CINEMA_REMOTE_NICE", "10") or 10)
            except (TypeError, ValueError):
                nice_level = 10
            if nice_level > 0:
                cmd = ["nice", "-n", str(min(19, nice_level))] + cmd
            try:
                cmd = build_remote_ffmpeg_command(self.remote_ssh_bin, self.remote_host, cmd)
            except ValueError as exc:
                self._error = str(exc)
                self._ended = True
                raise DecoderError(str(exc)) from exc
        if self.headers and not self.remote_host:
            # Insert headers before -i (after all input options already added).
            try:
                idx = cmd.index("-i")
                header_value = "".join(f"{key}: {value}\r\n" for key, value in self.headers)
                cmd[idx:idx] = ["-headers", header_value]
            except ValueError:
                pass
        try:
            self._proc = subprocess.Popen(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                bufsize=0,
                start_new_session=True,
            )
        except OSError as exc:
            self._error = str(exc)
            self._ended = True
            raise DecoderError(str(exc)) from exc
        self._ended = False
        self._stop.clear()
        self._reader = threading.Thread(target=self._read_loop, name="catflix-live-ffmpeg", daemon=True)
        self._reader.start()

    def _read_exact(self, stream: Any, size: int) -> Optional[bytes]:
        chunks: List[bytes] = []
        remaining = size
        while remaining > 0 and not self._stop.is_set():
            try:
                chunk = stream.read(remaining)
            except (OSError, ValueError):
                return None
            if not chunk:
                return None
            chunks.append(chunk)
            remaining -= len(chunk)
        if remaining > 0:
            return None
        return b"".join(chunks)

    def _read_loop(self) -> None:
        proc = self._proc
        if proc is None or proc.stdout is None:
            self._ended = True
            return
        try:
            while not self._stop.is_set():
                raw = self._read_exact(proc.stdout, self.frame_bytes)
                if raw is None or len(raw) < self.frame_bytes:
                    break
                self.sequence += 1
                frame = DecodedFrame(
                    timestamp=time.monotonic(),
                    rgb=raw,
                    width=self.width,
                    height=self.height,
                    sequence=self.sequence,
                )
                with self._lock:
                    self._buffer.append(frame)
                self._ever_produced = True
        except Exception as exc:  # never let a decoder thread kill the app
            self._error = str(exc)
        finally:
            self._ended = True
            try:
                if proc.poll() is None:
                    proc.wait(timeout=0.2)
            except Exception:
                pass

    def take_latest(self) -> Optional[DecodedFrame]:
        with self._lock:
            if not self._buffer:
                return None
            frame = self._buffer[-1]
            if frame.sequence <= self._last_taken:
                return None
            self._last_taken = frame.sequence
            return frame

    def stop(self) -> None:
        self._stop.set()
        proc = self._proc
        if proc is not None:
            self._terminate_process(proc)
            try:
                if proc.stdout is not None:
                    proc.stdout.close()
            except OSError:
                pass
        reader = self._reader
        if reader is not None and reader.is_alive() and reader is not threading.current_thread():
            reader.join(timeout=0.5)
        self._ended = True
        self._reader = None

    @staticmethod
    def _terminate_process(proc: subprocess.Popen[bytes]) -> None:
        if proc.poll() is not None:
            return
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        except (OSError, ProcessLookupError, AttributeError):
            try:
                proc.terminate()
            except OSError:
                pass
        try:
            proc.wait(timeout=0.5)
            return
        except subprocess.TimeoutExpired:
            pass
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except (OSError, ProcessLookupError, AttributeError):
            try:
                proc.kill()
            except OSError:
                pass
        try:
            proc.wait(timeout=0.5)
        except Exception:
            pass


class SyntheticDecoder(BaseDecoder):
    """In-process decoder backed by :class:`SyntheticVideoSource`."""

    def __init__(
        self,
        width: int,
        pixel_height: int,
        *,
        fps: int = 12,
        seed: int = 7,
        pattern: str = "bars",
        finite_frames: int = 0,
        duration: Optional[float] = None,
        start_seconds: float = 0.0,
    ) -> None:
        self.width = max(1, int(width))
        self.height = max(2, int(pixel_height))
        self.fps = max(1, min(60, int(fps)))
        self.source = SyntheticVideoSource(self.width, self.height, seed=seed, pattern=pattern)
        self.finite_frames = max(0, int(finite_frames))
        self.duration = duration
        try:
            self.start_seconds = max(0.0, float(start_seconds))
        except (TypeError, ValueError):
            self.start_seconds = 0.0
        self.sequence = 0
        self._started = 0.0
        self._next = 0.0
        self._latest: Optional[DecodedFrame] = None
        self._latest_seq = 0
        self._stopped = False
        self._ever = False

    def start(self) -> None:
        self._started = time.monotonic()
        self._next = self._started
        self._stopped = False

    def take_latest(self) -> Optional[DecodedFrame]:
        if self._stopped or self.ended:
            return None
        now = time.monotonic()
        elapsed = self.start_seconds + max(0.0, now - self._started)
        if self.duration is not None and elapsed >= self.duration:
            return None
        if now < self._next:
            return None
        self.sequence += 1
        raw = self.source.frame_at(elapsed)
        self._latest = DecodedFrame(now, raw, self.width, self.height, self.sequence)
        self._latest_seq = self.sequence
        self._ever = True
        self._next = max(self._next + 1.0 / self.fps, now)
        if self.finite_frames and self.sequence >= self.finite_frames:
            self._stopped = True
        return self._latest

    @property
    def ended(self) -> bool:
        if self._stopped:
            return True
        if self.duration is not None and self._started:
            elapsed = self.start_seconds + max(0.0, time.monotonic() - self._started)
            if elapsed >= self.duration:
                return True
        return False

    @property
    def ever_produced(self) -> bool:
        return self._ever

    @property
    def buffered_frames(self) -> int:
        return 1 if self._latest is not None and not self._stopped else 0

    def stop(self) -> None:
        self._stopped = True


class AdaptiveFrameRate:
    """Keep live rendering between 8 and 12 FPS based on measured work."""

    def __init__(
        self,
        min_fps: float = MIN_LIVE_FPS,
        max_fps: float = MAX_LIVE_FPS,
        target_fps: float = DEFAULT_LIVE_FPS,
        sample_count: int = 5,
    ) -> None:
        self.min_fps = float(min_fps)
        self.max_fps = float(max_fps)
        self.target_fps = max(self.min_fps, min(self.max_fps, float(target_fps)))
        self.sample_count = max(1, int(sample_count))
        self._samples: Deque[float] = collections.deque(maxlen=self.sample_count)
        self._emitted = False

    def observe(self, work_seconds: float) -> float:
        """Record one render/decode work sample and return the new target FPS."""
        try:
            work = max(0.0, float(work_seconds))
        except (TypeError, ValueError):
            return self.target_fps
        self._samples.append(work)
        if len(self._samples) < self.sample_count:
            return self.target_fps
        average = sum(self._samples) / len(self._samples)
        budget = 1.0 / self.target_fps
        if average > budget * 0.80:
            self.target_fps = max(self.min_fps, self.target_fps - 1.0)
            self._samples.clear()
        elif average < budget * 0.30:
            self.target_fps = min(self.max_fps, self.target_fps + 1.0)
            self._samples.clear()
        return self.target_fps

    def should_emit(self, dt: float) -> bool:
        """Return True at the current adaptive frame interval."""
        if dt <= 0:
            return False
        self._phase = getattr(self, "_phase", 0.0) + float(dt)
        interval = 1.0 / max(1.0, self.target_fps)
        if self._phase >= interval:
            self._phase = self._phase % interval
            return True
        return False


class LiveVideoPlayer:
    """Own one active live source at a time.

    The worker resolves public sources, starts one decoder, reconnects with
    bounded exponential backoff after an interruption, and stops all decoders
    on :meth:`close`.  The frame buffer is inside the decoder and is bounded.
    """

    def __init__(
        self,
        key: str,
        resolver: Callable[[], SourceResolution],
        *,
        width: int,
        pixel_height: int,
        fps: int = 12,
        ffmpeg: Optional[str] = None,
        decoder_factory: Optional[Callable[[ResolvedSource, int, int, int], BaseDecoder]] = None,
        reconnect_base: float = 0.8,
        reconnect_max: float = 5.0,
        offline_retry: float = 12.0,
        settings: Optional[LiveRenderSettings] = None,
        synthetic: bool = False,
        single_shot: bool = False,
        allow_remote_decode: bool = False,
    ) -> None:
        self.key = key
        self.resolver = resolver
        self.width = max(1, int(width))
        self.pixel_height = max(2, int(pixel_height))
        self.fps = max(MIN_LIVE_FPS, min(MAX_LIVE_FPS, int(fps)))
        self.ffmpeg = ffmpeg if ffmpeg is not None else find_ffmpeg()
        self.decoder_factory = decoder_factory
        self.reconnect_base = max(0.01, float(reconnect_base))
        self.reconnect_max = max(self.reconnect_base, float(reconnect_max))
        self.offline_retry = max(0.01, float(offline_retry))
        self.settings = settings or LiveRenderSettings()
        self.synthetic = bool(synthetic)
        self.single_shot = bool(single_shot)
        self.allow_remote_decode = bool(allow_remote_decode)
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._worker: Optional[threading.Thread] = None
        self._decoder: Optional[BaseDecoder] = None
        self._state = "idle"
        self._status = "READY"
        self._source: Optional[ResolvedSource] = None
        self._source_summary = ""
        self._offline_reason = ""
        self._attempt = 0
        self._latest: Optional[DecodedFrame] = None
        self._latest_seq = 0

    # -- status -------------------------------------------------------------
    @property
    def state(self) -> str:
        with self._lock:
            return self._state

    @property
    def status_text(self) -> str:
        with self._lock:
            return self._status

    @property
    def active_source(self) -> Optional[ResolvedSource]:
        with self._lock:
            return self._source

    @property
    def source_summary(self) -> str:
        with self._lock:
            return self._source_summary or self._offline_reason

    @property
    def latest_frame(self) -> Optional[DecodedFrame]:
        with self._lock:
            return self._latest

    @property
    def decoder(self) -> Optional[BaseDecoder]:
        with self._lock:
            return self._decoder

    def _set_state(self, state: str, status: str = "") -> None:
        with self._lock:
            self._state = state
            if status:
                self._status = status

    # -- lifecycle ----------------------------------------------------------
    def start(self) -> None:
        if self._worker is not None and self._worker.is_alive():
            return
        self._stop.clear()
        if not self.synthetic and not self.ffmpeg and not self.allow_remote_decode:
            self._set_state("ffmpeg_missing", "FFMPEG NOT INSTALLED")
            self._offline_reason = "FFmpeg is required for live video. Install FFmpeg, then tune again."
            return
        self._set_state("resolving", "CONNECTING")
        self._worker = threading.Thread(target=self._run, name=f"catflix-live-{self.key}", daemon=True)
        self._worker.start()

    def close(self) -> None:
        self._stop.set()
        with self._lock:
            decoder = self._decoder
            self._decoder = None
            self._state = "closed"
            self._status = "CLOSED"
        if decoder is not None:
            try:
                decoder.stop()
            except Exception:
                pass
        worker = self._worker
        if worker is not None and worker.is_alive() and worker is not threading.current_thread():
            worker.join(timeout=1.0)
        self._worker = None

    def _make_decoder(self, source: ResolvedSource) -> BaseDecoder:
        if self.decoder_factory is not None:
            return self.decoder_factory(source, self.width, self.pixel_height, self.fps)
        if source.synthetic or str(source.url).startswith("synthetic://"):
            seed = source.synthetic_seed
            if seed == 7 and self.key == "wildlife_live":
                seed = 17
            return SyntheticDecoder(
                self.width, self.pixel_height, fps=self.fps,
                seed=seed, pattern=source.synthetic_pattern,
                start_seconds=source.start_seconds, duration=source.duration,
            )
        if source.remote_host:
            return FfmpegDecoder(
                source.url, self.width, self.pixel_height, fps=self.fps,
                ffmpeg=None, headers=source.headers,
                start_seconds=source.start_seconds,
                remote_host=source.remote_host,
                remote_ffmpeg=source.remote_ffmpeg,
                remote_ssh_bin=source.remote_ssh,
            )
        return FfmpegDecoder(
            source.url, self.width, self.pixel_height, fps=self.fps,
            ffmpeg=self.ffmpeg, headers=source.headers,
            start_seconds=source.start_seconds,
        )

    def _resolve(self) -> SourceResolution:
        try:
            result = self.resolver()
        except Exception as exc:
            return SourceResolution(sources=[], status=f"SOURCE ERROR: {exc}", source_summary="")
        if isinstance(result, ResolvedSource):
            return SourceResolution(sources=[result], status="")
        if result is None:
            return SourceResolution(sources=[], status="SOURCE UNAVAILABLE", source_summary="")
        return result

    def _run(self) -> None:
        resolution = SourceResolution()
        while not self._stop.is_set():
            with self._lock:
                summary = self._source_summary
            resolution = self._resolve()
            if resolution.source_summary:
                with self._lock:
                    self._source_summary = resolution.source_summary
            if not resolution.sources:
                reason = resolution.status or "SOURCE UNAVAILABLE"
                self._set_state("offline", reason)
                with self._lock:
                    self._offline_reason = reason
                if self.single_shot:
                    break
                if self._stop.wait(self.offline_retry):
                    break
                continue
            index = 0
            attempt = 0
            while not self._stop.is_set() and index < len(resolution.sources):
                source = resolution.sources[index]
                with self._lock:
                    self._source = source
                    self._offline_reason = ""
                self._set_state("connecting", f"CONNECTING: {source.label or 'LIVE SOURCE'}")
                try:
                    decoder = self._make_decoder(source)
                    decoder.start()
                except Exception as exc:
                    self._set_state("reconnecting", f"SOURCE ERROR: {exc}")
                    decoder = None
                if decoder is None:
                    index += 1
                    if self._stop.wait(min(self.reconnect_max, self.reconnect_base * (2 ** min(attempt, 3)))):
                        break
                    attempt += 1
                    # After a failed candidate, try the next source.
                    continue
                with self._lock:
                    self._decoder = decoder
                last_seq = 0
                while not self._stop.is_set():
                    latest = decoder.take_latest()
                    if latest is not None:
                        with self._lock:
                            self._latest = latest
                            self._latest_seq = latest.sequence
                        if latest.sequence != last_seq:
                            last_seq = latest.sequence
                            attempt = 0
                            self._set_state("live", f"LIVE: {source.label or 'STREAM'}")
                    if decoder.ended:
                        break
                    if self._stop.wait(0.02):
                        break
                with self._lock:
                    if self._decoder is decoder:
                        self._decoder = None
                produced = decoder.ever_produced
                try:
                    decoder.stop()
                except Exception:
                    pass
                if self._stop.is_set():
                    break
                if self.single_shot:
                    if produced:
                        self._set_state("ended", "ENDED")
                    else:
                        reason = f"PLAYBACK FAILED: {source.label or 'MOVIE FILE'}"
                        self._set_state("offline", reason)
                        with self._lock:
                            self._offline_reason = reason
                    break
                if not produced:
                    # Candidate failed before producing a frame: rotate to the
                    # next source, then after all fail retry resolution later.
                    index += 1
                    attempt += 1
                    delay = min(self.reconnect_max, self.reconnect_base * (2 ** min(attempt - 1, 3)))
                    self._set_state("reconnecting", f"RECONNECTING: {source.label or 'STREAM'}")
                    if self._stop.wait(delay):
                        break
                    continue
                # A previously live stream was interrupted: reconnect the same
                # source first, then rotate if it keeps failing.
                index = 0
                attempt += 1
                delay = min(self.reconnect_max, self.reconnect_base * (2 ** min(attempt - 1, 3)))
                self._set_state("reconnecting", f"RECONNECTING: {source.label or 'STREAM'}")
                if self._stop.wait(delay):
                    break
                if attempt >= 3:
                    index = 1 if len(resolution.sources) > 1 else 0
                # Rebuild resolution only after the candidate loop is exhausted;
                # reconnect_same keeps retrying the same source quickly.
                if index == 0:
                    # Loop on the same resolution entry.
                    continue
            if self._stop.is_set() or self.single_shot:
                break
            if not resolution.sources:
                continue
            # All candidates failed: update offline status and wait before a
            # fresh resolution (which may discover a newly live event).
            reason = resolution.status or "SOURCE OFFLINE / RECONNECTING"
            self._set_state("offline", reason)
            with self._lock:
                self._offline_reason = reason
            if self._stop.wait(self.offline_retry):
                break

    # -- caption helpers ----------------------------------------------------
    @staticmethod
    def fetch_captions(url: str, kind: str = "broadcaster", timeout: float = 5.0) -> List[Cue]:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "MattFlix/2.5 (live captions)"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as response:
            raw = response.read(1_000_000).decode("utf-8", "replace")
        return parse_captions(raw, kind=kind)


# ---------------------------------------------------------------------------
# Optional local Whisper transcription
# ---------------------------------------------------------------------------


def find_whisper_command(env: Optional[Dict[str, str]] = None) -> Optional[List[str]]:
    source = os.environ if env is None else env
    override = str(source.get("CATFLIX_WHISPER_CMD", "") or "").strip()
    if override:
        parts = shlex.split(override)
        if parts and (shutil.which(parts[0]) or (os.path.isfile(parts[0]) and os.access(parts[0], os.X_OK))):
            return parts
        return None
    for name in ("whisper", "whisper-cli", "whisper.cpp"):
        path = shutil.which(name)
        if path:
            return [path]
    return None


class WhisperCaptionWorker:
    """Optional local Whisper transcription worker.

    Disabled by default.  Enable with ``CATFLIX_LIVE_WHISPER=1``.  The worker
    captures short audio chunks with FFmpeg from the same authorized stream URL
    and invokes a locally installed Whisper CLI.  Cues are labelled
    ``AI CAPTIONS (WHISPER)``; no dialogue is invented.
    """

    def __init__(
        self,
        url: str,
        *,
        ffmpeg: Optional[str],
        whisper_cmd: Optional[List[str]],
        on_cues: Callable[[List[Cue]], None],
        chunk_seconds: float = 12.0,
        reconnect_delay: float = 2.0,
    ) -> None:
        self.url = str(url)
        self.ffmpeg = ffmpeg or find_ffmpeg()
        self.whisper_cmd = list(whisper_cmd or [])
        self.on_cues = on_cues
        self.chunk_seconds = max(4.0, float(chunk_seconds))
        self.reconnect_delay = max(0.05, float(reconnect_delay))
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._procs: List[subprocess.Popen[Any]] = []
        self._lock = threading.Lock()
        self._started_at = 0.0
        self._chunk_index = 0

    def start(self) -> None:
        if not self.ffmpeg or not self.whisper_cmd:
            return
        self._stop.clear()
        self._started_at = time.monotonic()
        self._thread = threading.Thread(target=self._run, name="catflix-whisper", daemon=True)
        self._thread.start()

    def _register(self, proc: subprocess.Popen[Any]) -> None:
        with self._lock:
            self._procs.append(proc)

    def _unregister(self, proc: subprocess.Popen[Any]) -> None:
        with self._lock:
            if proc in self._procs:
                self._procs.remove(proc)

    def _stop_proc(self, proc: subprocess.Popen[Any]) -> None:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        except (OSError, ProcessLookupError, AttributeError):
            try:
                proc.terminate()
            except OSError:
                pass
        try:
            proc.wait(timeout=0.4)
        except Exception:
            try:
                killpg = getattr(os, "killpg", None)
                if killpg is not None:
                    killpg(os.getpgid(proc.pid), signal.SIGKILL)
                else:
                    proc.kill()
            except Exception:
                pass

    def _run(self) -> None:
        while not self._stop.is_set():
            self._chunk_index += 1
            tmpdir = tempfile.mkdtemp(prefix="catflix-whisper-")
            wav_path = os.path.join(tmpdir, "chunk.wav")
            try:
                ffmpeg_cmd = [
                    self.ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "error",
                    "-rw_timeout", "10000000", "-i", self.url,
                    "-t", str(self.chunk_seconds), "-vn", "-ac", "1", "-ar", "16000",
                    "-f", "wav", wav_path,
                ]
                proc = subprocess.Popen(
                    ffmpeg_cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, start_new_session=True,
                )
                self._register(proc)
                try:
                    proc.wait(timeout=self.chunk_seconds + 15.0)
                except subprocess.TimeoutExpired:
                    self._stop_proc(proc)
                self._unregister(proc)
                if self._stop.is_set() or not os.path.isfile(wav_path):
                    if self._stop.wait(0.2):
                        break
                    continue
                args = []
                override_args = (os.environ.get("CATFLIX_WHISPER_ARGS") or "").strip()
                if override_args:
                    args = shlex.split(override_args)
                else:
                    args = [wav_path, "--output_format", "srt", "--output_dir", tmpdir]
                whisper_proc = subprocess.Popen(
                    self.whisper_cmd + args,
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, start_new_session=True,
                )
                self._register(whisper_proc)
                try:
                    whisper_proc.wait(timeout=max(30.0, self.chunk_seconds * 3))
                except subprocess.TimeoutExpired:
                    self._stop_proc(whisper_proc)
                self._unregister(whisper_proc)
                if self._stop.is_set():
                    break
                srt_files = [name for name in os.listdir(tmpdir) if name.lower().endswith(".srt")]
                if srt_files:
                    with open(os.path.join(tmpdir, srt_files[0]), "r", encoding="utf-8", errors="replace") as fh:
                        text = fh.read()
                    base = max(0.0, time.monotonic() - self._started_at - self.chunk_seconds)
                    cues = [
                        Cue(cue.start + base, cue.end + base, cue.text, "whisper")
                        for cue in parse_srt(text, kind="whisper")
                    ]
                    if cues and not self._stop.is_set():
                        try:
                            self.on_cues(cues)
                        except Exception:
                            pass
            except OSError:
                pass
            finally:
                shutil.rmtree(tmpdir, ignore_errors=True)
            if self._stop.wait(self.reconnect_delay):
                break

    def stop(self) -> None:
        self._stop.set()
        with self._lock:
            procs = list(self._procs)
            self._procs.clear()
        for proc in procs:
            self._stop_proc(proc)
        thread = self._thread
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=1.0)
        self._thread = None


# ---------------------------------------------------------------------------
# Lightweight guide/menu preview (never starts FFmpeg or a decoder)
# ---------------------------------------------------------------------------


def draw_live_preview(
    frame: Any,
    key: str,
    number: str,
    name: str,
    station: str,
    x: int,
    y: int,
    width: int,
    height: int,
    t: float,
    *,
    ascii_only: bool = False,
    kind: str = "",
) -> None:
    """Draw an animated status/thumbnail preview with no active decoder."""
    if width <= 0 or height <= 0:
        return
    w = int(width)
    h = int(height)
    # A true black field with a gold broadcast frame; no live decoder.
    frame.fill(x, y, w, h, " ", DEFAULT)
    blink = int(float(t) * 2.0) % 2 == 0
    style = YELLOW if blink else DIM
    if h >= 1:
        label = f"CH {int(number):02d} {station}" if w >= 16 else f"CH {int(number):02d}"
        frame.text(x, y, label[:w], YELLOW, max_width=w)
        if w >= len(label) + 8:
            badge = ("CINE" if blink else "TV") if kind == "cinema" else ("LIVE" if blink else "TV")
            frame.text(x + w - 8, y, badge, CYAN, max_width=8)
    if h >= 3:
        # Small stylised terminal television with rolling scanline.
        bw = min(w, max(8, w - 4))
        bx = x + max(0, (w - bw) // 2)
        top = y + 1
        inner = bw - 2
        frame.text(bx, top, "+" + "-" * inner + "+", CYAN, max_width=bw)
        for row in range(1, h - 2):
            yy = top + row
            scan = row == 1 + (int(t * 3.0) % max(1, h - 3))
            line = "|"
            if inner > 0:
                if scan:
                    line += (".".join([""] * 0) + "=" * inner)[:inner]
                elif row == 1:
                    line += ("LIVE TV".center(inner))[:inner]
                else:
                    bar = " .:-=+*#%@"[:]
                    line += "".join(bar[(int(t * 2.0) + col + row * 2) % len(bar)] for col in range(inner))
            line += "|"
            frame.text(bx, yy, line[:bw], style if scan else SKY, max_width=bw)
        frame.text(bx, top + max(0, h - 2), "+" + "-" * inner + "+", CYAN, max_width=bw)
    if h >= 2:
        note = "OFFLINE SLATE / STREAM STATUS"
        if kind == "cinema":
            note = "CINEMA LIBRARY STATUS - NO DECODER"
        elif kind:
            note = "HLS / DIRECT STATUS PREVIEW"
        frame.text(x, y + h - 1, note[:w], DIM, max_width=w)

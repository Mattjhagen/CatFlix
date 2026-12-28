"""Private artwork decoding and terminal-native poster previews.

Posters and backdrops are cached privately by :mod:`metadata`.  This module
turns an image into either:

* true-colour ANSI half-block lines (``render_ansi_poster``) for terminals
  that support 24-bit colour, or
* cell ``(glyph, style_id)`` rows for the Midnight curses renderer
  (``poster_cells``), using only the centralized black-background palette.

PNG decoding works with the Python standard library.  Pillow is used when it
is already installed (for example JPEG artwork); no package is installed by
MattFlix.
"""

from __future__ import annotations

import math
import os
import struct
import zlib
from pathlib import Path
from typing import Iterable, List, Optional, Sequence, Tuple

from engine import DEFAULT, DIM, GREEN, RED, SKY, WHITE, YELLOW
from theme import TOKEN_RGB

RGB = Tuple[int, int, int]
RAMP_ASCII = " .:-=+*#%@"
RAMP_UNICODE = " ░▒▓█"
STYLE_FOR_TOKEN = {
    "amber": YELLOW,
    "glacier": SKY,
    "sage": GREEN,
    "ivory": WHITE,
    "alert": RED,
    "graphite": DIM,
    "obsidian": DEFAULT,
}


def _decode_png(data: bytes) -> Tuple[int, int, List[List[RGB]]]:
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError("NOT A PNG IMAGE")
    pos = 8
    width = height = bit_depth = color_type = interlace = 0
    palette: List[RGB] = []
    idat = bytearray()
    while pos + 8 <= len(data):
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        ctype = data[pos + 4:pos + 8]
        chunk = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if ctype == b"IHDR":
            width, height, bit_depth, color_type, _comp, _filter, interlace = struct.unpack(">IIBBBBB", chunk[:13])
        elif ctype == b"PLTE":
            palette = [
                (chunk[i], chunk[i + 1], chunk[i + 2])
                for i in range(0, len(chunk) - 2, 3)
            ]
        elif ctype == b"IDAT":
            idat.extend(chunk)
        elif ctype == b"IEND":
            break
    if width <= 0 or height <= 0 or bit_depth != 8 or interlace != 0:
        raise ValueError("UNSUPPORTED PNG FORMAT")
    channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(color_type)
    if channels is None:
        raise ValueError("UNSUPPORTED PNG COLOR TYPE")
    raw = zlib.decompress(bytes(idat))
    stride = width * channels
    rows: List[bytearray] = []
    prev = bytearray(stride)
    idx = 0
    for _y in range(height):
        if idx >= len(raw):
            raise ValueError("TRUNCATED PNG")
        filt = raw[idx]
        idx += 1
        line = bytearray(raw[idx:idx + stride])
        idx += stride
        if len(line) < stride:
            raise ValueError("TRUNCATED PNG ROW")
        if filt == 1:
            for i in range(channels, stride):
                line[i] = (line[i] + line[i - channels]) & 0xFF
        elif filt == 2:
            for i in range(stride):
                line[i] = (line[i] + prev[i]) & 0xFF
        elif filt == 3:
            for i in range(stride):
                left = line[i - channels] if i >= channels else 0
                line[i] = (line[i] + ((left + prev[i]) >> 1)) & 0xFF
        elif filt == 4:
            for i in range(stride):
                a = line[i - channels] if i >= channels else 0
                b = prev[i]
                c = prev[i - channels] if i >= channels else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                pred = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
                line[i] = (line[i] + pred) & 0xFF
        elif filt != 0:
            raise ValueError("UNSUPPORTED PNG FILTER")
        prev = line
        rows.append(line)
    grid: List[List[RGB]] = []
    for line in rows:
        out_row: List[RGB] = []
        for x in range(width):
            base = x * channels
            if color_type in (0, 4):
                v = line[base]
                rgb = (v, v, v)
            elif color_type in (2, 6):
                rgb = (line[base], line[base + 1], line[base + 2])
            else:
                index = line[base]
                rgb = palette[index] if index < len(palette) else (0, 0, 0)
            out_row.append(rgb)
        grid.append(out_row)
    return width, height, grid


def _load_with_pillow(path: str, width: int, height: int) -> Optional[List[List[RGB]]]:
    try:
        from PIL import Image  # type: ignore
    except Exception:
        return None
    try:
        with Image.open(path) as image:
            image = image.convert("RGB")
            image = image.resize((max(1, width), max(1, height)))
            pixels = image.load()
            return [
                [(int(pixels[x, y][0]), int(pixels[x, y][1]), int(pixels[x, y][2])) for x in range(image.width)]
                for y in range(image.height)
            ]
    except Exception:
        return None


def sample_image(path: str, cols: int, rows: int) -> Optional[List[List[RGB]]]:
    """Return a ``rows`` x ``cols`` RGB grid for an image, or None on failure."""
    cols = max(1, int(cols))
    rows = max(1, int(rows))
    if not path or not os.path.isfile(path):
        return None
    try:
        data = Path(path).read_bytes()
    except OSError:
        return None
    grid: Optional[List[List[RGB]]] = None
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        try:
            width, height, source = _decode_png(data)
            if width > 0 and height > 0:
                grid = []
                for y in range(rows):
                    sy = min(height - 1, int((y + 0.5) * height / rows))
                    row: List[RGB] = []
                    for x in range(cols):
                        sx = min(width - 1, int((x + 0.5) * width / cols))
                        row.append(source[sy][sx])
                    grid.append(row)
        except Exception:
            grid = None
    if grid is None:
        grid = _load_with_pillow(path, cols, rows)
    return grid


def _luminance(rgb: RGB) -> float:
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def nearest_style(rgb: RGB) -> int:
    """Map an RGB colour to the nearest Midnight palette style."""
    if max(rgb) < 18:
        return DEFAULT
    best_name = "ivory"
    best_distance = float("inf")
    for name, token in TOKEN_RGB.items():
        if name == "obsidian":
            continue
        dist = sum((int(rgb[i]) - int(token[i])) ** 2 for i in range(3))
        if dist < best_distance:
            best_distance = dist
            best_name = name
    return STYLE_FOR_TOKEN.get(best_name, DEFAULT)


def poster_cells(path: str, cols: int, rows: int, *, ascii_only: bool = False) -> List[List[Tuple[str, int]]]:
    """Return Midnight frame cells for a poster preview (rows × cols)."""
    cols = max(1, int(cols))
    rows = max(1, int(rows))
    grid = sample_image(path, cols, rows)
    if grid is None:
        return []
    ramp = RAMP_ASCII if ascii_only else RAMP_UNICODE
    result: List[List[Tuple[str, int]]] = []
    for y in range(rows):
        line: List[Tuple[str, int]] = []
        for x in range(cols):
            rgb = grid[y][x]
            lum = max(0.0, min(255.0, _luminance(rgb)))
            level = int(round((lum / 255.0) * (len(ramp) - 1)))
            ch = ramp[max(0, min(len(ramp) - 1, level))]
            if ch == " " and not ascii_only:
                ch = " "
            line.append((ch, nearest_style(rgb)))
        result.append(line)
    return result


def render_ansi_poster(path: str, cols: int = 24, rows: int = 14, *, truecolor: bool = True, ascii_only: bool = False) -> List[str]:
    """Render true-colour ANSI lines using half blocks (two pixels per cell)."""
    cols = max(1, int(cols))
    rows = max(1, int(rows))
    grid = sample_image(path, cols, rows * 2)
    if grid is None:
        return []
    lines: List[str] = []
    for y in range(rows):
        top = grid[y * 2]
        bottom = grid[min(len(grid) - 1, y * 2 + 1)]
        parts: List[str] = []
        if ascii_only:
            for x in range(cols):
                rgb = top[x]
                level = int(round((_luminance(rgb) / 255.0) * (len(RAMP_ASCII) - 1)))
                ch = RAMP_ASCII[level]
                if truecolor:
                    parts.append(f"\x1b[38;2;{rgb[0]};{rgb[1]};{rgb[2]}m{ch}")
                else:
                    parts.append(ch)
        else:
            for x in range(cols):
                a, b = top[x], bottom[x]
                if truecolor:
                    parts.append(
                        f"\x1b[38;2;{a[0]};{a[1]};{a[2]}m\x1b[48;2;{b[0]};{b[1]};{b[2]}m▀"
                    )
                else:
                    parts.append("▀")
        if truecolor:
            parts.append("\x1b[0m")
        lines.append("".join(parts))
    return lines


def encode_png(width: int, height: int, pixels: Sequence[Sequence[RGB]]) -> bytes:
    """Encode an RGB image as a simple PNG (used for fictional sample art)."""
    width, height = max(1, int(width)), max(1, int(height))
    raw = bytearray()
    for y in range(height):
        raw.append(0)
        for x in range(width):
            r, g, b = pixels[y][x]
            raw.extend((int(r) & 0xFF, int(g) & 0xFF, int(b) & 0xFF))

    def chunk(kind: bytes, payload: bytes) -> bytes:
        return (
            struct.pack(">I", len(payload)) + kind + payload
            + struct.pack(">I", zlib.crc32(kind + payload) & 0xFFFFFFFF)
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
        + chunk(b"IEND", b"")
    )


__all__ = [
    "STYLE_FOR_TOKEN",
    "encode_png",
    "nearest_style",
    "poster_cells",
    "render_ansi_poster",
    "sample_image",
]

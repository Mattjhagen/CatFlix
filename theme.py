"""MattFlix Midnight Design System.

One centralized palette and token set for the whole application. The UI never
paints a blue base background: every channel, menu, overlay and guide uses
Obsidian near-black, with Graphite panels and Ivory/Amber/Glacier/Sage accents.

Terminal consoles have limited colours.  Each token declares its ANSI fallback
for 8/16-colour consoles (``TERM=linux`` on the physical 80x30 monitor).  The
fallback for Obsidian and Graphite is always black, never blue.
"""

from __future__ import annotations

import curses
from typing import Dict, Tuple

# ---------------------------------------------------------------------------
# Midnight palette tokens
# ---------------------------------------------------------------------------

OBSIDIAN = "#0D0D0F"
GRAPHITE = "#19191C"
PROGRAM_TILE = "#28282B"
IVORY = "#F4F4F5"
SECONDARY = "#A3A3A7"
AMBER = "#E4B35B"
GLACIER = "#83B5DE"
SAGE = "#83C9A0"
ALERT = "#E06C75"  # restrained warning/critical red, not a base background

TOKENS: Dict[str, str] = {
    "obsidian": OBSIDIAN,
    "graphite": GRAPHITE,
    "program_tile": PROGRAM_TILE,
    "ivory": IVORY,
    "secondary": SECONDARY,
    "amber": AMBER,
    "glacier": GLACIER,
    "sage": SAGE,
    "alert": ALERT,
}


def hex_to_rgb(value: str) -> Tuple[int, int, int]:
    """Return an (r, g, b) tuple for a ``#RRGGBB`` token value."""
    text = str(value or "").strip().lstrip("#")
    if len(text) == 3 and all(ch in "0123456789abcdefABCDEF" for ch in text):
        text = "".join(ch * 2 for ch in text)
    if len(text) != 6 or not all(ch in "0123456789abcdefABCDEF" for ch in text):
        return (0, 0, 0)
    return (int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16))


TOKEN_RGB: Dict[str, Tuple[int, int, int]] = {
    name: hex_to_rgb(value) for name, value in TOKENS.items()
}

# 8/16-colour ANSI fallbacks.  Obsidian and Graphite are always black.
# Blue is never a background fallback.
ANSI_FALLBACK: Dict[str, int] = {
    "obsidian": curses.COLOR_BLACK,
    "graphite": curses.COLOR_BLACK,
    "program_tile": curses.COLOR_BLACK,
    "ivory": curses.COLOR_WHITE,
    "secondary": curses.COLOR_WHITE,
    "amber": curses.COLOR_YELLOW,
    "glacier": curses.COLOR_CYAN,
    "sage": curses.COLOR_GREEN,
    "alert": curses.COLOR_RED,
}

# Style IDs.  Kept under their historical names so every channel, story, guide
# and utility screen uses the same centralized Midnight specification.
DEFAULT = 0
BLUE = 1
CYAN = 2
YELLOW = 3
WHITE = 4
RED = 5
GREEN = 6
MAGENTA = 7
ORANGE = 8
DIM = 9
PINK = 10
SKY = 11
BROWN = 12

# Playback palette (historical NAVY names): Ivory/Amber/Glacier on black.
NAVY = 13
NAVY_GOLD = 14
NAVY_CYAN = 15
NAVY_DIM = 16
NAVY_RED = 17
SELECT_BAR = 18

# Utility palette (CH 97-99).
INFO_BG = 19
INFO_GOLD = 20
INFO_WHITE = 21
INFO_DIM = 22
INFO_HIGHLIGHT = 23

# Program guide palette (historical GUIDE names): Midnight accents on Obsidian.
GUIDE = 24
GUIDE_GOLD = 25
GUIDE_CYAN = 26
GUIDE_DIM = 27
GUIDE_RED = 28
STYLE_COUNT = 29

# (base curses colour, use bright variant when available, bold, dim, background)
# Every style declares an explicit Obsidian black background, except the two
# amber selection/highlight bars which use black text on Amber.
STYLE_SPECS: Dict[int, Tuple[object, ...]] = {
    DEFAULT: (curses.COLOR_WHITE, False, False, False, curses.COLOR_BLACK),
    BLUE: (curses.COLOR_CYAN, True, True, False, curses.COLOR_BLACK),
    CYAN: (curses.COLOR_CYAN, True, True, False, curses.COLOR_BLACK),
    YELLOW: (curses.COLOR_YELLOW, True, True, False, curses.COLOR_BLACK),
    WHITE: (curses.COLOR_WHITE, True, True, False, curses.COLOR_BLACK),
    RED: (curses.COLOR_RED, True, True, False, curses.COLOR_BLACK),
    GREEN: (curses.COLOR_GREEN, True, False, False, curses.COLOR_BLACK),
    MAGENTA: (curses.COLOR_YELLOW, True, True, False, curses.COLOR_BLACK),
    ORANGE: (curses.COLOR_YELLOW, False, False, False, curses.COLOR_BLACK),
    DIM: (curses.COLOR_CYAN, False, False, True, curses.COLOR_BLACK),
    PINK: (curses.COLOR_YELLOW, False, False, False, curses.COLOR_BLACK),
    SKY: (curses.COLOR_CYAN, False, False, False, curses.COLOR_BLACK),
    BROWN: (curses.COLOR_YELLOW, False, False, True, curses.COLOR_BLACK),
    NAVY: (curses.COLOR_WHITE, True, False, False, curses.COLOR_BLACK),
    NAVY_GOLD: (curses.COLOR_YELLOW, True, True, False, curses.COLOR_BLACK),
    NAVY_CYAN: (curses.COLOR_CYAN, True, False, False, curses.COLOR_BLACK),
    NAVY_DIM: (curses.COLOR_CYAN, False, False, False, curses.COLOR_BLACK),
    NAVY_RED: (curses.COLOR_RED, True, True, False, curses.COLOR_BLACK),
    SELECT_BAR: (curses.COLOR_BLACK, False, True, False, curses.COLOR_YELLOW),
    INFO_BG: (curses.COLOR_WHITE, False, False, False, curses.COLOR_BLACK),
    INFO_GOLD: (curses.COLOR_YELLOW, True, True, False, curses.COLOR_BLACK),
    INFO_WHITE: (curses.COLOR_WHITE, True, True, False, curses.COLOR_BLACK),
    INFO_DIM: (curses.COLOR_CYAN, False, False, False, curses.COLOR_BLACK),
    INFO_HIGHLIGHT: (curses.COLOR_BLACK, False, True, False, curses.COLOR_YELLOW),
    GUIDE: (curses.COLOR_WHITE, True, False, False, curses.COLOR_BLACK),
    GUIDE_GOLD: (curses.COLOR_YELLOW, True, True, False, curses.COLOR_BLACK),
    GUIDE_CYAN: (curses.COLOR_WHITE, True, False, False, curses.COLOR_BLACK),
    GUIDE_DIM: (curses.COLOR_WHITE, False, False, True, curses.COLOR_BLACK),
    GUIDE_RED: (curses.COLOR_RED, True, True, False, curses.COLOR_BLACK),
}

# Which Midnight token each style uses for its foreground/background.
STYLE_TOKENS: Dict[int, str] = {
    DEFAULT: "ivory",
    BLUE: "glacier",
    CYAN: "glacier",
    YELLOW: "amber",
    WHITE: "ivory",
    RED: "alert",
    GREEN: "sage",
    MAGENTA: "amber",
    ORANGE: "amber",
    DIM: "glacier",
    PINK: "amber",
    SKY: "glacier",
    BROWN: "amber",
    NAVY: "ivory",
    NAVY_GOLD: "amber",
    NAVY_CYAN: "glacier",
    NAVY_DIM: "glacier",
    NAVY_RED: "alert",
    SELECT_BAR: "amber",
    INFO_BG: "ivory",
    INFO_GOLD: "amber",
    INFO_WHITE: "ivory",
    INFO_DIM: "glacier",
    INFO_HIGHLIGHT: "amber",
    GUIDE: "ivory",
    GUIDE_GOLD: "amber",
    GUIDE_CYAN: "ivory",
    GUIDE_DIM: "secondary",
    GUIDE_RED: "alert",
}

STYLE_BACKGROUND_TOKENS: Dict[int, str] = {
    style: ("amber" if spec[4] == curses.COLOR_YELLOW else "obsidian")
    for style, spec in STYLE_SPECS.items()
}


def style_background(style: int) -> int:
    """Return the explicit curses background colour for a style."""
    spec = STYLE_SPECS.get(style, ())
    return spec[4] if len(spec) > 4 else curses.COLOR_BLACK


def style_token(style: int) -> str:
    """Return the Midnight accent token name for a style."""
    return STYLE_TOKENS.get(style, "ivory")


def style_foreground_token(style: int) -> str:
    """Return the actual foreground token for a style.

    The two amber selection bars invert to Obsidian text on Amber, even though
    their accent token (used for badges/tests) is amber.
    """
    spec = STYLE_SPECS.get(style, ())
    if len(spec) >= 4 and spec[0] == curses.COLOR_BLACK:
        return "obsidian"
    return style_token(style)


def style_background_token(style: int) -> str:
    """Return the Midnight background token name for a style."""
    return STYLE_BACKGROUND_TOKENS.get(style, "obsidian")


def style_hex(style: int, *, background: bool = False) -> str:
    """Return the Midnight hex colour for a style (foreground by default)."""
    token = style_background_token(style) if background else style_foreground_token(style)
    return TOKENS.get(token, OBSIDIAN)


def ansi_color(token: str, *, bright: bool = False, colors: int = 8) -> int:
    """Return a safe ANSI colour index for a Midnight token.

    Obsidian and Graphite always fall back to black.  Blue is never returned
    for a background.
    """
    key = str(token or "ivory").lower()
    base = ANSI_FALLBACK.get(key, curses.COLOR_WHITE)
    if bright and int(colors) >= 16:
        return base + 8
    return base

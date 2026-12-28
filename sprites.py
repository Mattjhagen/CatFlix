"""Sprite art, ASCII fallbacks, and drawing helpers for CatFlix.

This module has no imports from the engine or the channels, so every other
module can use it without a circular import.  Art is made from single-width
characters only.  ``Frame.put`` applies the ASCII fallback table when needed.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any, Dict, Iterable, List, Sequence, Tuple

# Style IDs.  engine.py maps these to curses colours and attributes.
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
# Playback palette (kept under the historical NAVY names): foreground colours
# on the terminal's true black background.  These are used by story channels,
# ambient scenes, news, customer information and the playback banners.
NAVY = 13
NAVY_GOLD = 14
NAVY_CYAN = 15
NAVY_DIM = 16
NAVY_RED = 17
SELECT_BAR = 18

# Customer-information and daily-dashboard styles (CH 97-99): foreground on a
# true black field, plus a high-contrast yellow highlight bar.
INFO_BG = 19
INFO_GOLD = 20
INFO_WHITE = 21
INFO_DIM = 22
INFO_HIGHLIGHT = 23

# The nostalgic blue-and-gold satellite TV guide keeps its own blue-background
# palette so playback channels can stay black without changing guide styling.
GUIDE = 24
GUIDE_GOLD = 25
GUIDE_CYAN = 26
GUIDE_DIM = 27
GUIDE_RED = 28
STYLE_COUNT = 29

# Every non-ASCII glyph that can reach the screen should have a safe ASCII
# replacement.  Unknown non-ASCII characters are replaced with "o".
ASCII_FALLBACK: Dict[str, str] = {
    "█": "#", "▓": "#", "▒": "%", "░": ".", "▄": "_", "▀": '"', "▌": "|", "▐": "|",
    "▁": "_", "▂": "_", "▃": "_", "▅": "_", "▆": "_", "▇": "_", "▉": "#", "▊": "#",
    "▖": ".", "▗": ".", "▘": ".", "▝": ".", "▪": ".", "▫": ".", "■": "#", "□": "#", "◼": "#", "◻": "#",
    "═": "=", "║": "|", "╔": "+", "╗": "+", "╚": "+", "╝": "+", "╠": "+", "╣": "+",
    "╦": "+", "╩": "+", "╬": "+", "╭": "+", "╮": "+", "╯": "+", "╰": "+",
    "─": "-", "│": "|", "┌": "+", "┐": "+", "└": "+", "┘": "+", "├": "+", "┤": "+",
    "┬": "+", "┴": "+", "┼": "+", "╱": "/", "╲": "\\", "╳": "x", "╼": "-", "╾": "-",
    "●": "O", "○": "o", "◉": "O", "◎": "O", "•": "*", "∙": ".", "·": ".", "…": ".",
    "◆": "*", "◇": "o", "★": "*", "☆": "*", "✦": "+", "✧": "+", "✩": "*", "✵": "*",
    "▲": "^", "▼": "v", "►": ">", "◄": "<", "▸": ">", "◂": "<", "▶": ">", "◀": "<",
    "→": ">", "←": "<", "↑": "^", "↓": "v", "↔": "~", "↕": "|", "⇒": ">", "⇐": "<",
    "≈": "~", "♥": "v", "♡": "v", "♪": "n", "♫": "n", "☼": "*", "☾": "C",
    "❄": "*", "❅": "*", "❆": "*", "❯": ">", "❮": "<", "⟨": "(", "⟩": ")",
    "「": "[", "」": "]", "『": "[", "』": "]", "°": "o", "²": "2", "³": "3",
    "×": "x", "÷": "/", "‹": "<", "›": ">", "«": "<", "»": ">", "‼": "!", "⁉": "?",
    "“": '"', "”": '"', "‘": "'", "’": "'", "–": "-", "—": "-", "•": "*",
}
_ASCII_MAP = str.maketrans({ord(k): v for k, v in ASCII_FALLBACK.items() if len(v) == 1})

_MIRROR_SWAP = {
    "/": "\\", "\\": "/", "<": ">", ">": "<", "(": ")", ")": "(", "[": "]", "]": "[",
    "{": "}", "}": "{", "╭": "╮", "╮": "╭", "╰": "╯", "╯": "╰", "╱": "╲", "╲": "╱",
    "►": "◄", "◄": "►", "▸": "◂", "◂": "▸", "▶": "◀", "◀": "▶", "→": "←", "←": "→",
}


def ascii_char(ch: str) -> str:
    """Return one ASCII character for any single character."""
    if not ch:
        return " "
    if ord(ch[0]) < 128:
        return ch[0]
    return ASCII_FALLBACK.get(ch[0], "o")


@lru_cache(maxsize=512)
def _mirrored_cached(lines: Tuple[str, ...]) -> Tuple[str, ...]:
    return tuple("".join(_MIRROR_SWAP.get(c, c) for c in reversed(line)) for line in lines)


def mirror_lines(lines: Sequence[str]) -> List[str]:
    """Mirror art horizontally, including slashes and brackets."""
    return list(_mirrored_cached(tuple(lines)))


def art_size(lines: Sequence[str]) -> Tuple[int, int]:
    """Return (width, height) for a sprite block."""
    if not lines:
        return 0, 0
    return max((len(line) for line in lines), default=0), len(lines)


def draw_art(
    frame: Any,
    lines: Sequence[str],
    x: int,
    y: int,
    style: int = DEFAULT,
    facing: int = 1,
) -> Tuple[int, int]:
    """Draw sprite art with its top-left corner at (x, y).  Spaces are skipped."""
    art = tuple(lines) if facing >= 0 else _mirrored_cached(tuple(lines))
    width = 0
    for dy, line in enumerate(art):
        width = max(width, len(line))
        for dx, ch in enumerate(line):
            if ch != " ":
                frame.put(x + dx, y + dy, ch, style)
    return width, len(art)


# ---------------------------------------------------------------------------
# Mice
# ---------------------------------------------------------------------------

MOUSE_RUN_A = (
    "  __      ",
    " (o )___  ",
    "  \\_   \\__~",
)
MOUSE_RUN_B = (
    "  __      ",
    " (o )___  ",
    "  \\_   \\_~ ",
)
MOUSE_TWITCH = (
    "  __       ",
    " (o )>><__ ",
    "  \\_   \\__~",
)


def draw_mouse(
    frame: Any,
    x: int,
    y: int,
    facing: int = 1,
    style: int = YELLOW,
    phase: float = 0.0,
    twitch: bool = False,
    santa: bool = False,
) -> Tuple[int, int]:
    """Draw a mouse.  ``santa`` adds a small red hat and white pom-pom."""
    if twitch:
        art: Sequence[str] = MOUSE_TWITCH
    else:
        art = MOUSE_RUN_A if int(phase) % 2 == 0 else MOUSE_RUN_B
    src = tuple(art) if facing >= 0 else _mirrored_cached(tuple(art))
    width = draw_art(frame, src, x, y, style, 1)[0]
    if santa:
        top = y - 1
        if facing >= 0:
            frame.put(x + 1, top, "/", RED)
            frame.put(x + 2, top, "\\", RED)
            frame.put(x, top, "*", WHITE)
        else:
            frame.put(x + width - 3, top, "/", RED)
            frame.put(x + width - 2, top, "\\", RED)
            frame.put(x + width - 1, top, "*", WHITE)
    return width, len(art)


# ---------------------------------------------------------------------------
# Cats
# ---------------------------------------------------------------------------

CAT_WALK_A = (
    "  /\\_/\\   ",
    " ( o.o ) ~",
    "  > ^ <   ",
    " /|   |\\  ",
    "(_|   |_) ",
)
CAT_WALK_B = (
    "  /\\_/\\   ",
    " ( o.o ) ~",
    "  > ^ <  ~ ",
    "  |   |\\  ",
    " (_|  |_) ",
)
CAT_SIT = (
    "  /\\_/\\  ",
    " ( o.o ) ",
    "  > ^ <  ",
    "  /| |\\  ",
    " (_| |_) ",
)
CAT_SLEEP = (
    "   ____    ",
    "  /    \\__ ",
    " ( -.-  )~ ",
    "  \\____/   ",
)
CAT_STRETCH = (
    "      /\\_/\\ ",
    "     ( o.o )",
    " /\\  > ^ < ",
    "/  \\/|   | ",
    "_____|___|_",
)
CAT_JUMP = (
    "  /\\_/\\   ",
    " ( o.o )  ",
    "  > ^ <   ",
    " /|   |\\  ",
    "  \\   /   ",
)
CAT_PLAY = (
    "  /\\_/\\   ",
    " ( o.o )  ",
    "  > ^ <\\  ",
    " /|   |/  ",
    "(_|   |_) ",
)
CAT_SPRITES: Dict[str, Sequence[str]] = {
    "walk": CAT_WALK_A,
    "walk_b": CAT_WALK_B,
    "sit": CAT_SIT,
    "sleep": CAT_SLEEP,
    "stretch": CAT_STRETCH,
    "jump": CAT_JUMP,
    "play": CAT_PLAY,
}


def draw_cat(
    frame: Any,
    cx: float,
    bottom: int,
    facing: int = 1,
    style: int = YELLOW,
    state: str = "walk",
    tick: int = 0,
) -> Tuple[int, int]:
    """Draw a cat centred on column ``cx`` with its lowest row at ``bottom``."""
    if state == "walk":
        art: Sequence[str] = CAT_WALK_A if int(tick) % 2 == 0 else CAT_WALK_B
    else:
        art = CAT_SPRITES.get(state, CAT_WALK_A)
    src = tuple(art) if facing >= 0 else _mirrored_cached(tuple(art))
    width, height = art_size(src)
    x = int(round(cx)) - width // 2
    y = int(bottom) - height + 1
    draw_art(frame, src, x, y, style, 1)
    return width, height


# ---------------------------------------------------------------------------
# Birds and feathers
# ---------------------------------------------------------------------------

BIRD_UP = (
    " \\      // ",
    "  \\    //  ",
    "   \\__//   ",
    "  <(o  )>  ",
    "    /  \\   ",
)
BIRD_DOWN = (
    "  <(o  )>  ",
    "    //\\    ",
    "   //  \\   ",
    "  //    \\  ",
)
BIRD_MID = (
    "   \\  //   ",
    "    \\/    ",
    "  <(o  )>  ",
    "    /\\    ",
)
BIRD_PERCH = (
    "   __    ",
    "  (o )>  ",
    "   ||    ",
    "  _||_   ",
)
BIRD_FRAMES = (BIRD_UP, BIRD_MID, BIRD_DOWN, BIRD_MID)
FEATHER_GLYPHS = ("~", "}", ")", "`")


def draw_bird(
    frame: Any,
    x: int,
    y: int,
    facing: int = 1,
    style: int = CYAN,
    phase: float = 0.0,
    perched: bool = False,
) -> Tuple[int, int]:
    """Draw a flapping bird (or a perched bird) with its top-left at (x, y)."""
    if perched:
        art: Sequence[str] = BIRD_PERCH
    else:
        art = BIRD_FRAMES[int(phase) % len(BIRD_FRAMES)]
    return draw_art(frame, art, x, y, style, facing)


# ---------------------------------------------------------------------------
# Fish and crabs
# ---------------------------------------------------------------------------

FISH_A = (
    "   ____   ",
    " >< o  \\> ",
    "   \\___/  ",
)
FISH_B = (
    " ><____   ",
    "   < o  \\>",
    "   \\___/  ",
)
BIG_FISH_A = (
    "          ___________   ",
    "      ___/ o         \\__",
    "  ><     \\        __     >",
    "      \\___\\______/  \\___/ ",
    "           /     \\       ",
)
BIG_FISH_B = (
    "          ___________   ",
    "   ><___/ o         \\__ ",
    "         \\        __    >",
    "      \\___\\______/  \\___/ ",
    "           /     \\       ",
)
CRAB_UP = (
    " \\       / ",
    "  \\_   _/  ",
    "   (o o)   ",
    " <_/   \\_> ",
    "  /     \\  ",
)
CRAB_DOWN = (
    "  _     _  ",
    " / \\   / \\ ",
    "   (o o)   ",
    " <_/   \\_> ",
    "  /     \\  ",
)


def draw_fish(
    frame: Any,
    x: int,
    y: int,
    facing: int = 1,
    style: int = YELLOW,
    phase: float = 0.0,
    big: bool = False,
) -> Tuple[int, int]:
    if big:
        art: Sequence[str] = BIG_FISH_A if int(phase) % 2 == 0 else BIG_FISH_B
    else:
        art = FISH_A if int(phase) % 2 == 0 else FISH_B
    return draw_art(frame, art, x, y, style, facing)


def draw_crab(frame: Any, x: int, y: int, style: int = RED, phase: float = 0.0) -> Tuple[int, int]:
    art = CRAB_UP if int(phase) % 2 == 0 else CRAB_DOWN
    return draw_art(frame, art, x, y, style, 1)


# ---------------------------------------------------------------------------
# Small bugs
# ---------------------------------------------------------------------------

SPIDER_A = (
    "  \\     /  ",
    "   \\   /   ",
    "  --(o)--  ",
    "   /   \\   ",
    "  /     \\  ",
)
SPIDER_B = (
    " \\       / ",
    "  \\     /  ",
    " --(o o)-- ",
    "  /     \\  ",
    " /       \\ ",
)
BUTTERFLY_OPEN = (
    "\\\\   //",
    " \\\\ // ",
    "  (o)  ",
    " // \\\\ ",
    "//   \\\\",
)
BUTTERFLY_CLOSED = (
    "  \\ /  ",
    "   |   ",
    "  (o)  ",
    "   |   ",
    "  / \\  ",
)
BEETLE_A = (
    "  __o__   ",
    " /o   o\\  ",
    " \\_____/  ",
)
BEETLE_B = (
    "  __o__   ",
    " /o   o\\  ",
    " \\__ __/  ",
)
ANT_GLYPHS = ("o-o", "o>o", "o=o", "o<o")


def draw_spider(frame: Any, x: int, y: int, style: int = WHITE, phase: float = 0.0) -> Tuple[int, int]:
    art = SPIDER_A if int(phase) % 2 == 0 else SPIDER_B
    return draw_art(frame, art, x, y, style, 1)


def draw_butterfly(frame: Any, x: int, y: int, style: int = PINK, phase: float = 0.0) -> Tuple[int, int]:
    art = BUTTERFLY_OPEN if int(phase) % 2 == 0 else BUTTERFLY_CLOSED
    return draw_art(frame, art, x, y, style, 1)


def draw_beetle(frame: Any, x: int, y: int, style: int = ORANGE, phase: float = 0.0, facing: int = 1) -> Tuple[int, int]:
    art = BEETLE_A if int(phase) % 2 == 0 else BEETLE_B
    return draw_art(frame, art, x, y, style, facing)


def draw_ant(frame: Any, x: int, y: int, style: int = BROWN, phase: float = 0.0) -> Tuple[int, int]:
    glyph = ANT_GLYPHS[int(phase) % len(ANT_GLYPHS)]
    for dx, ch in enumerate(glyph):
        frame.put(x + dx, y, ch, style)
    return len(glyph), 1


# ---------------------------------------------------------------------------
# Easter egg art
# ---------------------------------------------------------------------------

NYAN_BODY = (
    " ___ ",
    "|o o|",
    "|___|",
    "|   |",
)
NYAN_HEAD = (
    " /\\_/\\ ",
    "( o.o )",
    " > ^ < ",
    " /| |\\ ",
)
UFO_ART = (
    "      ____      ",
    "   __/    \\__   ",
    "  /_  o  o  _\\  ",
    " /____________\\ ",
    "   \\  ||||  /   ",
)
DUCK_ART = (
    "          __        ",
    "         /  \\       ",
    "        | o  \\      ",
    "  ______\\     \\___  ",
    " /  ___  \\        \\ ",
    "(  (   )  \\  __   )",
    " \\  ---    \\/  \\ / ",
    "  \\_______________/  ",
)


def draw_nyan_cat(frame: Any, x: int, y: int, ascii_only: bool = False) -> Tuple[int, int]:
    """Draw the Nyan Cat body (without its rainbow trail)."""
    body_style = PINK
    head_style = WHITE
    draw_art(frame, NYAN_BODY, x, y, body_style, 1)
    draw_art(frame, NYAN_HEAD, x + 5, y, head_style, 1)
    return 12, 4


def draw_ufo(frame: Any, x: int, y: int) -> Tuple[int, int]:
    return draw_art(frame, UFO_ART, x, y, CYAN, 1)


def draw_duck(frame: Any, x: int, y: int, facing: int = 1) -> Tuple[int, int]:
    width = draw_art(frame, DUCK_ART, x, y, YELLOW, facing)[0]
    # A bright eye and bill make the oversized duck easy to read from afar.
    if facing >= 0:
        frame.put(x + 10, y + 2, "o", WHITE)
        frame.put(x + 14, y + 5, ">", ORANGE)
    else:
        frame.put(x + width - 11, y + 2, "o", WHITE)
        frame.put(x + width - 15, y + 5, "<", ORANGE)
    return width, len(DUCK_ART)

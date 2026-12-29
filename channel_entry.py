"""Numeric channel entry, keypad normalization and Midnight overlay."""

from __future__ import annotations

import curses
import os
import time
from typing import Any, Callable, Optional

from brand_compat import env_value
from channels import TUNABLE_KEYS, channel_info, is_channel_enabled, normalize_channel
from engine import DEFAULT, DIM, SELECT_BAR, WHITE, YELLOW, display_width

MAX_CHANNEL_DIGITS = 3
DEFAULT_ENTRY_TIMEOUT = 1.2

# VT100/xterm application keypad (SS3) and common Linux console/SSH keypad
# sequences.  Num Lock on usually delivers plain ASCII digits; Num Lock off
# in application keypad mode delivers these escape sequences.
_SS3_DIGITS = {
    "p": "0", "q": "1", "r": "2", "s": "3", "t": "4",
    "u": "5", "v": "6", "w": "7", "x": "8", "y": "9",
}
# Some terminals/keymaps send CSI variants for the same keypad keys.
_CSI_DIGITS = dict(_SS3_DIGITS)
_CSI_DIGITS.update({"P": "0", "Q": "1", "R": "2", "S": "3", "T": "4", "U": "5", "V": "6", "W": "7", "X": "8", "Y": "9"})

ENTER_KEYS = (10, 13)
BACKSPACE_KEYS = (8, 127, curses.KEY_BACKSPACE)


def channel_entry_timeout(environ: Any = None) -> float:
    raw = env_value("CATFLIX_CHANNEL_ENTRY_TIMEOUT", None, environ=environ)
    if raw is None or str(raw).strip() == "":
        raw = env_value("MATTFLIX_CHANNEL_ENTRY_TIMEOUT", "1.2", environ=environ)
    try:
        value = float(raw)
    except (TypeError, ValueError):
        value = DEFAULT_ENTRY_TIMEOUT
    return max(0.2, min(10.0, value))


def resolve_channel_number(digits: str) -> Optional[str]:
    """Resolve 00-999 with leading zeros retained for lookup; invalid -> None."""
    text = str(digits or "").strip()
    if not text or not text.isdigit() or len(text) > MAX_CHANNEL_DIGITS:
        return None
    canonical = str(int(text))  # preserve leading zeros visually, normalize lookup
    key = normalize_channel(canonical)
    if key is None or key == "shuffle" or key not in TUNABLE_KEYS:
        return None
    try:
        info = channel_info(key)
    except KeyError:
        return None
    if not is_channel_enabled(info):
        return None
    return key


def channel_name_for(digits: str) -> str:
    key = resolve_channel_number(digits)
    if key is None:
        return ""
    try:
        return str(channel_info(key).get("name") or key)
    except KeyError:
        return key


def decode_keypad_sequence(data: Any) -> Optional[Any]:
    """Translate raw keypad escape bytes/text to ASCII keys or control names."""
    if isinstance(data, (bytes, bytearray)):
        try:
            text = bytes(data).decode("latin-1")
        except Exception:
            return None
    elif isinstance(data, str):
        text = data
    else:
        return None
    if text.startswith("\x1b[Z") or text == "\x1b[Z":
        return getattr(curses, "KEY_BTAB", 353)
    if text.startswith("\x1bO") and len(text) >= 3:
        code = text[2]
        if code in _SS3_DIGITS:
            return ord(_SS3_DIGITS[code])
        if code in ("M", "m"):
            return 10  # keypad Enter
        if code in ("j", "k", "l", "n"):
            return None  # keypad operators/decimal are not channel digits
    if text.startswith("\x1b[") and len(text) >= 3:
        code = text[2]
        if code in _CSI_DIGITS:
            return ord(_CSI_DIGITS[code])
        if code in ("M", "m"):
            return 10
    return None


def normalize_key_event(key: Any) -> Any:
    """Normalize keypad Enter, Backspace and raw keypad escape sequences."""
    if isinstance(key, (bytes, bytearray, str)):
        decoded = decode_keypad_sequence(key)
        if decoded is not None:
            return decoded
        if isinstance(key, str) and len(key) == 1:
            return ord(key)
        if isinstance(key, str):  # already-normalized names
            low = key.lower()
            if low in ("enter", "return", "kp_enter"):
                return 10
            if low in ("backspace", "bs"):
                return curses.KEY_BACKSPACE
            if low in ("escape", "esc"):
                return 27
            if low.startswith("digit:") and key[-1:].isdigit():
                return ord(key[-1])
        return key
    if isinstance(key, int):
        if key == getattr(curses, "KEY_ENTER", 343):
            return 10
        if key in (curses.KEY_BACKSPACE, 127):
            return curses.KEY_BACKSPACE
        # Some Linux console/terminfo maps expose keypad Enter as KEY_SEOL or
        # KEY_EXIT?  Only treat explicit keypad Enter constants as Enter.
        for name in ("KEY_KPENTER", "KEY_KP_ENTER"):
            val = getattr(curses, name, None)
            if val is not None and key == val:
                return 10
    return key


def draw_channel_entry_overlay(
    frame: Any,
    digits: str,
    *,
    key: Optional[str] = None,
    channel_name: str = "",
    t: float = 0.0,
) -> None:
    """Draw the upper-right Midnight black and amber channel entry box."""
    if not digits:
        return
    w, h = frame.w, frame.h
    if w < 16 or h < 5:
        return
    ascii_only = bool(getattr(frame, "ascii_only", False))
    box_w = min(max(24, display_width(digits) + 12), max(16, w - 2), 38)
    box_h = 5 if digits else 4
    x = max(0, w - box_w - 1)
    y = 1 if h > box_h + 2 else 0
    frame.fill(x, y, box_w, min(box_h, h - y), " ", DEFAULT)
    frame.box(x, y, box_w, min(box_h, h - y), YELLOW, double=False)
    marker = ">" if ascii_only else "▶"
    blink = int(float(t) * 2.5) % 2 == 0
    cursor = "_" if blink else " "
    frame.text(x + 2, y + 1, f"{marker} CH ", YELLOW, max_width=box_w - 4)
    frame.text(x + 7, y + 1, digits + cursor, WHITE, max_width=max(1, box_w - 9))
    if key is not None and channel_name:
        frame.text(x + 2, y + 2, channel_name.upper(), WHITE, max_width=box_w - 4)
    else:
        frame.text(x + 2, y + 2, "Channel unavailable", YELLOW, max_width=box_w - 4)
    if box_h >= 5:
        hint = "ENTER OK  BKSP DEL  ESC CANCEL"
        frame.text(x + 2, y + 3, hint, DIM, max_width=box_w - 4)


__all__ = [
    "BACKSPACE_KEYS", "DEFAULT_ENTRY_TIMEOUT", "ENTER_KEYS", "MAX_CHANNEL_DIGITS",
    "channel_entry_timeout", "channel_name_for", "decode_keypad_sequence",
    "draw_channel_entry_overlay", "normalize_key_event", "resolve_channel_number",
]

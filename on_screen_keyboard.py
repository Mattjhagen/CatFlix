"""Reusable Midnight-themed on-screen keyboard for MattFlix.

The keyboard is drawn on an existing terminal ``Frame`` and driven by integer
key codes (curses/keyboard or remote action names).  It is deliberately
dependency-free so every app can reuse it.
"""

from __future__ import annotations

from typing import Dict, Iterable, List, Optional, Sequence, Tuple

try:  # pragma: no cover - curses exists on the target platform.
    import curses
except Exception:  # pragma: no cover - still importable outside a terminal.
    curses = None

from engine import DEFAULT, DIM, GUIDE, WHITE, YELLOW

MIDNIGHT = YELLOW
BLACK = DEFAULT
GRAY = DIM
STATUS_ROW = GUIDE


def _char_width(ch: str) -> int:
    if ch in (" ", ""):
        return 1
    if ch.isascii() and ch.isprintable():
        return 1
    return 2


def _fit(text: str, width: int) -> str:
    width = max(0, int(width))
    out: List[str] = []
    used = 0
    for ch in str(text or ""):
        if used >= width:
            break
        w = _char_width(ch)
        if used + w > width:
            break
        out.append(ch)
        used += w
    return "".join(out)


# Key codes for physical and remote input.
OK_KEYS = (10, 13, getattr(curses, "KEY_ENTER", 343)) if curses else (10, 13, 343)
BACK_KEYS = (27, curses.KEY_BACKSPACE if curses else 263, 127, 8) if curses else (27, 263, 127, 8)
LEFT_KEYS = (curses.KEY_LEFT, ord(","), ord("<")) if curses else (curses.KEY_LEFT, ord(","), ord("<"))
RIGHT_KEYS = (curses.KEY_RIGHT, ord("."), ord(">")) if curses else (curses.KEY_RIGHT, ord("."), ord(">"))
UP_KEYS = (curses.KEY_UP, ord("k"), ord("K")) if curses else (curses.KEY_UP, ord("k"), ord("K"))
DOWN_KEYS = (curses.KEY_DOWN, ord("j"), ord("J")) if curses else (curses.KEY_DOWN, ord("j"), ord("J"))
HOME_KEYS = (curses.KEY_HOME,) if curses else (curses.KEY_HOME,)
END_KEYS = (curses.KEY_END,) if curses else (curses.KEY_END,)
PGUP_KEYS = (curses.KEY_PPAGE,) if curses else (curses.KEY_PPAGE,)
PDN_KEYS = (curses.KEY_NPAGE,) if curses else (curses.KEY_NPAGE,)


class OnScreenKeyboard:
    """A reusable Midnight on-screen keyboard overlay.

    Usage::

        kb = OnScreenKeyboard()
        # in the search app's handle_key, before other handling:
        result = kb.handle_key(key)   # 'char' -> append, 'submit' -> enter,
                                      # 'cancel' -> esc, 'buffer' -> current text
        if kb.active:
            return None
    """

    TITLE = "MATTFLIX SEARCH"

    def __init__(self, title: str = "MATTFLIX SEARCH") -> None:
        self.title = str(title or "MATTFLIX SEARCH").upper()
        self.text = ""
        self.cursor = 0
        self.active = False
        self.layout = "qwerty"
        self.shift = False
        self.focus_row = 0
        self.focus_col = 0
        self.visible_chars = 24
        self.shift_hint = ""
        self.repeat_count = 0

    # -- keyboard model ------------------------------------------------------
    def _layout_rows(self, layout: str) -> List[List[str]]:
        if layout == "numbers":
            return [
                ["1", "2", "3", "4", "5", "6", "7", "8", "9", "0"],
                ["!", "@", "#", "$", "%", "^", "&", "*", "(", ")"],
                ["-", "_", "=", "+", "[", "]", "{", "}", "\\", "|"],
                [";", ":", "'", '"', ",", "<", ".", ">", "/", "?"],
                ["SYMBOLS", "CAPS", "SPACE", "BACK", "CLEAR"],
            ]
        letters = str.upper if self.shift else str.lower
        return [
            [letters(ch) for ch in "QWERTYUIOP"],
            [letters(ch) for ch in "ASDFGHJKL"] + [";"],
            [letters(ch) for ch in "ZXCVBNM"] + [",", ".", "/"],
            ["SYMBOLS", "CAPS", "SPACE", "BACK", "CLEAR"],
        ]

    def _numbers_rows(self) -> List[List[str]]:
        return [
            ["1", "2", "3", "4", "5", "6", "7", "8", "9", "0"],
            ["!", "@", "#", "$", "%", "^", "&", "*", "(", ")"],
            ["-", "_", "=", "+", "[", "]", "{", "}", "\\", "|"],
            [";", ":", "'", '"', ",", "<", ".", ">", "/", "?"],
            ["SYMBOLS", "CAPS", "SPACE", "BACK", "CLEAR"],
        ]

    def rows(self) -> List[List[str]]:
        if self.layout == "numbers":
            return self._numbers_rows()
        return self._layout_rows("qwerty")

    def _key_type(self, key: str) -> str:
        if key in ("SYMBOLS",):
            return "symbols"
        if key == "CAPS":
            return "caps"
        if key == "SPACE":
            return "space"
        if key == "BACK":
            return "back"
        if key == "CLEAR":
            return "clear"
        if key == "SUBMIT":
            return "submit"
        if key == "CANCEL":
            return "cancel"
        return "char"

    def open(self, text: str = "") -> None:
        self.active = True
        self.text = str(text or "")
        self.cursor = len(self.text)
        self.focus_row = 0
        self.focus_col = 0
        self.shift = False
        self.layout = "qwerty"
        self.repeat_count = 0

    def close(self) -> None:
        self.active = False

    def toggle_layout(self) -> None:
        self.layout = "numbers" if self.layout != "numbers" else "qwerty"
        self.focus_row = 0
        self.focus_col = 0

    def toggle_caps(self) -> None:
        self.shift = not self.shift
        self.focus_row = 0
        self.focus_col = 0

    def _rows_with_actions(self) -> List[List[Optional[str]]]:
        rows: List[List[Optional[str]]] = []
        for row in self.rows():
            items: List[Optional[str]] = []
            for cell in row:
                items.append(str(cell))
            if self.layout == "numbers":
                pass
            rows.append(items)
        # Add action row at the end for qwerty layouts.
        if self.layout != "numbers":
            rows.append(["SUBMIT", "CANCEL"])
        else:
            rows.append(["SUBMIT", "CANCEL"])
        return rows

    def _focus_key(self) -> Optional[str]:
        keymap = self._rows_with_actions()
        if self.focus_row >= len(keymap):
            self.focus_row = len(keymap) - 1
        row = keymap[self.focus_row]
        if self.focus_col >= len(row):
            self.focus_col = len(row) - 1
        return row[self.focus_col]

    def _move(self, row: int, col: int) -> None:
        keymap = self._rows_with_actions()
        self.focus_row = max(0, min(len(keymap) - 1, row))
        self.focus_col = max(0, min(len(keymap[self.focus_row]) - 1, col))

    def move_focus_linear(self, step: int) -> None:
        """Advance a one-axis remote through every key and the Search action."""
        keymap = self._rows_with_actions()
        flat = [(row, col) for row, keys in enumerate(keymap) for col in range(len(keys))]
        if not flat:
            return
        try:
            index = flat.index((self.focus_row, self.focus_col))
        except ValueError:
            index = 0
        self.focus_row, self.focus_col = flat[(index + int(step)) % len(flat)]

    def _insert(self, ch: str) -> None:
        if len(self.text) >= 120:
            return
        if self.shift:
            ch = ch.upper()
        self.text = self.text[: self.cursor] + ch + self.text[self.cursor :]
        self.cursor += 1
        self.repeat_count = 0

    def _backspace(self) -> None:
        if self.cursor <= 0:
            return
        self.text = self.text[: self.cursor - 1] + self.text[self.cursor :]
        self.cursor -= 1

    def _clear(self) -> None:
        self.text = ""
        self.cursor = 0

    def _submit(self) -> None:
        self.active = False

    def _cancel(self) -> None:
        self.active = False

    def _activate_focused_key(self) -> Optional[str]:
        key = self._focus_key()
        kind = self._key_type(str(key or ""))
        if kind == "submit":
            self._submit()
            return "submit"
        if kind == "cancel":
            self._cancel()
            return "cancel"
        if kind == "symbols":
            self.toggle_layout()
        elif kind == "caps":
            self.toggle_caps()
        elif kind == "space":
            self._insert(" ")
            return "char"
        elif kind == "back":
            self._backspace()
        elif kind == "clear":
            self._clear()
        elif kind == "char" and key:
            self._insert(str(key))
            return "char"
        return None

    def handle_key(self, key: int) -> Optional[str]:
        """Process one key code.

        Returns ``"char"``, ``"submit"``, ``"cancel"`` or ``None``.  When the
        keyboard is inactive the call returns ``None`` and does nothing.
        """
        if not self.active:
            return None
        if key == 27:
            self.active = False
            return "cancel"
        if key in (8, 127) or (curses is not None and key == curses.KEY_BACKSPACE):
            self._backspace()
            return None
        if key in OK_KEYS:
            return self._activate_focused_key()
        if key in LEFT_KEYS:
            self._move(self.focus_row, max(0, self.focus_col - 1))
            return None
        if key in RIGHT_KEYS:
            self._move(self.focus_row, min(len(self._rows_with_actions()[self.focus_row]) - 1, self.focus_col + 1))
            return None
        if key in UP_KEYS:
            self._move(self.focus_row - 1, self.focus_col)
            return None
        if key in DOWN_KEYS:
            self._move(self.focus_row + 1, self.focus_col)
            return None
        if key in PGUP_KEYS:
            self._move(max(0, self.focus_row - 2), self.focus_col)
            return None
        if key in PDN_KEYS:
            self._move(min(len(self._rows_with_actions()) - 1, self.focus_row + 2), self.focus_col)
            return None
        if key in HOME_KEYS:
            self._move(0, 0)
            return None
        if key in END_KEYS:
            rows = self._rows_with_actions()
            self._move(len(rows) - 1, len(rows[-1]) - 1)
            return None
        if key == ord("\t"):
            self.toggle_layout()
            return None
        if key == 21:  # Ctrl-U: clear entry.
            self._clear()
            return None
        if 32 <= key <= 126:
            # Physical typing while the keyboard is open.
            self.repeat_count += 1
            self._insert(chr(key))
            return "char"
        return None

    # -- rendering -----------------------------------------------------------
    def _render_row(self, frame, y: int, x: int, width: int, keys: Sequence[str], focused: bool) -> None:
        cell_width = max(1, int(width) // max(1, len(keys)))
        for col, key in enumerate(keys):
            label = str(key)
            if key == "SPACE":
                label = "SPACE"
            elif key == "BACK":
                label = "BACKSPACE"
            elif key == "CLEAR":
                label = "CLEAR"
            elif key == "CAPS":
                label = "CAPS"
            elif key == "SYMBOLS":
                label = "123/SYM"
            elif key == "SUBMIT":
                label = "SEARCH"
            elif key == "CANCEL":
                label = "CANCEL"
            is_focus = focused and col == self.focus_col
            style = MIDNIGHT if is_focus else (STATUS_ROW if col % 2 == 0 else WHITE)
            text = _fit(label, max(1, cell_width - 1))
            frame.text(x + col * cell_width, y, " " + text, style, max_width=cell_width)

    def render(self, frame) -> None:
        """Draw the keyboard overlay onto ``frame``.  Safe for any size."""
        w, h = frame.w, frame.h
        if w < 20 or h < 8:
            return
        pad_x = max(1, w // 8)
        box_w = min(w - 2 * pad_x, 112)
        # Keep enough rows for text line, four key rows, header and footer.
        box_h = min(h - 2 * max(1, h // 6), 20)
        box_h = max(8, box_h)
        x = max(0, (w - box_w) // 2)
        y = max(0, (h - box_h) // 2)
        frame.fill(x, y, box_w, box_h, " ", BLACK)
        try:
            frame.box(x, y, box_w, box_h, MIDNIGHT, double=False)
        except Exception:
            pass
        header = f" {self.title} "
        frame.text(x + 1, y + 1, _fit(header, box_w - 2), MIDNIGHT, max_width=box_w - 2)
        # Text line with cursor.
        prompt_y = y + 2
        frame.text(x + 1, prompt_y, "TYPE: ", STATUS_ROW, max_width=8)
        text_x = x + 9
        remaining = max(1, box_w - 10)
        shown = self.text[max(0, self.cursor - remaining + 1): self.cursor]
        frame.text(text_x, prompt_y, _fit(shown + "_", remaining), WHITE, max_width=remaining)
        rows = self._rows_with_actions()
        key_rows = rows[:-1]
        action_row = rows[-1]
        start_y = prompt_y + 2
        # A full keyboard needs about 10 rows.  On very small terminals the
        # key rows are still drawn and only the header/footer are compact.
        # On small heights only one key row plus the action row fit; the
        # keyboard stays usable and the text line remains visible.
        # Draw key rows with two-cell spacing when space allows, otherwise one.
        bottom_y = y + box_h - 2
        step_y = 2 if (start_y + len(key_rows) * 2 + 2) <= bottom_y else 1
        for idx, keys in enumerate(key_rows):
            if start_y + idx * step_y >= bottom_y:
                break
            self._render_row(frame, start_y + idx * step_y, x + 1, box_w - 2, keys, idx == self.focus_row)
        action_y = start_y + len(key_rows) * step_y
        if action_y < bottom_y:
            self._render_row(frame, action_y, x + 1, box_w - 2, action_row, self.focus_row == len(key_rows))
        footer = "ARROWS MOVE  OK SELECT  BACK CANCEL  TAB 123/SYM"
        frame.text(x + 1, y + box_h - 2, _fit(footer, box_w - 2), STATUS_ROW, max_width=box_w - 2)

    def capture(self) -> str:
        return self.text


__all__ = ["OnScreenKeyboard", "OK_KEYS", "BACK_KEYS"]

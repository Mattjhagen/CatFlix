"""Midnight Play On device selection modal."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from engine import CYAN, DEFAULT, DIM, GREEN, SELECT_BAR, SKY, WHITE, YELLOW, display_width


def _fit(text: Any, width: int) -> str:
    value = str(text or "")
    while value and display_width(value) > max(0, width):
        value = value[:-1]
    return value


class CastScreen:
    """Remote-navigable Play On menu listing only verified destinations."""

    def __init__(self, manager: Any, movie_id: str, title: str, *, return_to_detail: bool = True) -> None:
        self.manager = manager
        self.movie_id = str(movie_id or "")
        self.title = str(title or "Movie")
        self.return_to_detail = bool(return_to_detail)
        self.open = True
        self.selected = 0
        self.message = ""
        self.devices: List[Dict[str, Any]] = []
        self.refresh()

    def close(self) -> None:
        self.open = False

    def refresh(self) -> None:
        self.devices = self.manager.available_devices()
        if self.devices:
            self.selected = max(0, min(len(self.devices) - 1, self.selected))
        else:
            self.selected = 0

    def _current(self) -> Optional[Dict[str, Any]]:
        if 0 <= self.selected < len(self.devices):
            return self.devices[self.selected]
        return None

    def _choose(self) -> Dict[str, Any]:
        device = self._current()
        if device is None:
            return {"action": "close"}
        return {
            "action": "play_on",
            "movie_id": self.movie_id,
            "device_id": str(device.get("device_id") or ""),
            "return_to_detail": self.return_to_detail,
        }

    def handle_key(self, key: int) -> Optional[Dict[str, Any]]:
        if not self.open:
            return None
        import curses
        if key in (27, ord("q"), ord("Q")):
            return {"action": "close"}
        if key in (curses.KEY_UP, ord("k"), ord("K")):
            if self.devices:
                self.selected = (self.selected - 1) % len(self.devices)
            return None
        if key in (curses.KEY_DOWN, ord("j"), ord("J")):
            if self.devices:
                self.selected = (self.selected + 1) % len(self.devices)
            return None
        if key in (10, 13, curses.KEY_ENTER, ord(" ")):
            return self._choose()
        if key in (ord("r"), ord("R")):
            self.refresh()
            return None
        return None

    def handle_spotlight(self, kind: str) -> Optional[Dict[str, Any]]:
        if not self.open:
            return None
        import curses
        if kind == "next":
            return self.handle_key(curses.KEY_DOWN)
        if kind == "back":
            return self.handle_key(curses.KEY_UP)
        if kind == "pointer_single":
            return self.handle_key(10)
        if kind == "pointer_double":
            return self.handle_key(27)
        return None

    def render(self, frame: Any) -> None:
        frame.clear()
        frame.bg_style = None
        w, h = frame.w, frame.h
        ascii_only = bool(getattr(frame, "ascii_only", False))
        marker = ">" if ascii_only else "▶"
        frame.text(1, 0, _fit(f"{marker} PLAY ON", w - 2), YELLOW, max_width=w - 2)
        frame.text(1, 1, _fit(self.title.upper(), w - 2), WHITE, max_width=w - 2)
        frame.text(1, 2, _fit("CHOOSE A VERIFIED LOCAL OR DISCOVERED DEVICE", w - 2), CYAN, max_width=w - 2)
        frame.hline(3, 0, w - 1, "=" if ascii_only else "─", DIM)
        if not self.devices:
            frame.text(2, 5, _fit("NO VERIFIED DEVICES AVAILABLE. CONFIGURE PAIRED DEVICES IN SETTINGS OR RUN DISCOVERY.", w - 4), DIM, max_width=w - 4)
        else:
            max_rows = max(1, h - 9)
            start = max(0, min(len(self.devices) - max_rows, self.selected - max_rows + 1))
            for row_idx, device in enumerate(self.devices[start:start + max_rows]):
                idx = start + row_idx
                y = 5 + row_idx
                name = str(device.get("name") or "Device")
                label = str(device.get("label") or "UNKNOWN CAPABILITY")
                source = str(device.get("source") or "")
                line = f"{name}  ·  {label}  ·  {source.upper()}"
                if idx == self.selected:
                    frame.fill(0, y, w, 1, " ", SELECT_BAR)
                    frame.text(1, y, _fit(f"{marker} {line}", w - 2), SELECT_BAR, max_width=w - 2)
                else:
                    frame.text(1, y, _fit(f"  {line}", w - 2), WHITE, max_width=w - 2)
        frame.text(1, h - 2, _fit("UP/DOWN CHOOSE  ENTER PLAY ON  ESC BACK  SPOTLIGHT NEXT/BACK MOVE  TOP PLAY  DOUBLE TOP BACK", w - 2), CYAN, max_width=w - 2)
        frame.text(1, h - 1, _fit("ONLY VERIFIED OR DISCOVERED DEVICES ARE LISTED. DLNA IS BROWSING, NOT NATIVE CASTING.", w - 2), DIM, max_width=w - 2)


__all__ = ["CastScreen"]

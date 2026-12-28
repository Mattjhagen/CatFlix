"""CH 00 -- VulnWatch read-only television broadcast.

This channel shows only read-only status/capture data.  It never accepts
input for the remote service and never starts an interactive session.
Selecting CH 00 explicitly in the guide requests interactive mode through the
outer controller instead.
"""

from __future__ import annotations

from typing import Any, Optional

from engine import BaseChannel, Frame, NAVY, NAVY_CYAN, NAVY_DIM, NAVY_GOLD, NAVY_RED, GREEN, WHITE, YELLOW, DIM, SKY, RED
from news import sanitize_text
from vulnwatch import ReadOnlyVulnWatchFeed, VulnWatchSnapshot


def _snapshot(feed: Optional[ReadOnlyVulnWatchFeed], status_text: str = "") -> VulnWatchSnapshot:
    if feed is not None:
        return feed.snapshot()
    return ReadOnlyVulnWatchFeed(capture_enabled=False, status_text=status_text).snapshot()


def draw_vulnwatch_broadcast(
    frame: Frame,
    t: float,
    snapshot: VulnWatchSnapshot,
    *,
    ascii_only: bool = False,
    x: int = 0,
    y: int = 0,
    width: Optional[int] = None,
    height: Optional[int] = None,
    compact: bool = False,
) -> None:
    """Draw the read-only CH 00 broadcast inside a clipped region."""
    x = max(0, int(x))
    y = max(0, int(y))
    w = max(0, min(int(width if width is not None else frame.w - x), frame.w - x))
    h = max(0, min(int(height if height is not None else frame.h - y), frame.h - y))
    if w <= 0 or h <= 0:
        return
    ascii_only = bool(ascii_only or frame.ascii_only)
    frame.fill(x, y, w, h, " ", NAVY)
    if w < 8 or h < 2:
        frame.text(x, y, "CH 00", NAVY_GOLD, max_width=w)
        return

    def put(yy: int, text: str, style: int) -> None:
        if 0 <= yy < h:
            frame.text(x, y + yy, sanitize_text(str(text), max(16, w)), style, max_width=w)

    blink = int(t * 1.5) % 2 == 0
    dot = "O" if ascii_only else ("●" if blink else "○")
    title = "CH 00 VULNWATCH" if w >= 18 else "CH 00"
    put(0, dot + " " + title + ("" if w < 34 else " - READ-ONLY BROADCAST"), NAVY_GOLD)
    if h < 2:
        return

    connection = snapshot.connection_text
    freshness = snapshot.freshness_text
    if compact or h <= 4:
        put(1, f"{connection} | {freshness}", NAVY_CYAN if snapshot.connected else (NAVY_RED if snapshot.state == "offline" else NAVY_DIM))
        if h >= 3:
            put(2, snapshot.headline(), WHITE if snapshot.connected else YELLOW)
        if h >= 4:
            put(3, "READ-ONLY - INPUT NOT FORWARDED", NAVY_DIM)
        return

    conn_style = GREEN if snapshot.connected else (NAVY_RED if snapshot.state in ("offline", "stale") else NAVY_DIM)
    put(1, f"{connection} | {freshness}", conn_style)
    put(2, f"SOURCE: {snapshot.source.upper()}" + (f" | {snapshot.error}" if snapshot.error and h >= 5 else ""), NAVY_DIM)

    # Left side: slow radar/shield graphic.  Right side: actual status lines.
    left_w = 0
    if w >= 62:
        left_w = min(24, max(18, w // 4))
        cy = max(7, min(h - 3, 4 + (h - 4) // 2))
        cx = x + left_w // 2
        frame.text(x + 1, y + 4, "+------+", NAVY_CYAN, max_width=left_w)
        frame.text(x + 1, y + 5, "| /##\\ |", NAVY_CYAN, max_width=left_w)
        frame.text(x + 1, y + 6, "| #### |", NAVY_CYAN, max_width=left_w)
        frame.text(x + 1, y + 7, "| \\##/ |", NAVY_CYAN, max_width=left_w)
        frame.text(x + 1, y + 8, "+------+", NAVY_CYAN, max_width=left_w)
        sweep = int(t * 4.0) % 4
        for i in range(4):
            row = y + 5 + (i % 3)
            col = x + 4 + ((sweep + i) % 5)
            if row < y + h - 2 and col < x + left_w:
                frame.put(col, row, "o" if ascii_only else "·", YELLOW if i == 0 else SKY)
        put(10 if h > 11 else max(4, h - 3), "READ-ONLY", NAVY_GOLD)

    panel_x = x + left_w + (1 if left_w else 0)
    panel_w = w - left_w - (1 if left_w else 0)
    panel_top = 4
    bottom_limit = y + h - (2 if h >= 6 else 1)
    # Actual captured/status lines only.
    lines = list(snapshot.lines)
    if not lines and snapshot.summary:
        lines = [snapshot.summary]
    if not lines:
        lines = [snapshot.headline()]
    if snapshot.error and snapshot.state not in ("connected",):
        lines = lines + [f"Feed detail: {snapshot.error}"]
    row = panel_top
    max_rows = max(1, bottom_limit - (y + row))
    for line in lines[:max_rows]:
        if y + row >= bottom_limit:
            break
        frame.fill(panel_x, y + row, panel_w, 1, " ", NAVY)
        style = WHITE if snapshot.connected else (NAVY_RED if snapshot.state == "offline" else YELLOW)
        frame.text(panel_x, y + row, line, style, max_width=panel_w)
        row += 1
    if row == panel_top:
        frame.fill(panel_x, y + row, panel_w, 1, " ", NAVY)
        frame.text(panel_x, y + row, snapshot.headline(), YELLOW, max_width=panel_w)

    # Honest banner when unavailable; never fabricate monitoring results.
    if h >= 4:
        banner_y = y + h - 2
        if snapshot.state == "offline":
            frame.fill(x, banner_y, w, 1, " ", RED)
            frame.text(x + 1, banner_y, "R510 OFFLINE - MATTFLIX CONTINUES - NO MONITORING DATA", WHITE, max_width=max(0, w - 2))
        elif snapshot.state == "stale":
            frame.fill(x, banner_y, w, 1, " ", NAVY_DIM)
            frame.text(x + 1, banner_y, "STALE READ-ONLY DATA - LAST KNOWN VULNWATCH STATUS", YELLOW, max_width=max(0, w - 2))
        elif snapshot.state == "unconfigured":
            frame.fill(x, banner_y, w, 1, " ", NAVY_DIM)
            frame.text(x + 1, banner_y, "NO READ-ONLY FEED CONFIGURED - STATUS UNAVAILABLE", YELLOW, max_width=max(0, w - 2))
        else:
            frame.fill(x, banner_y, w, 1, " ", NAVY_DIM)
            frame.text(x + 1, banner_y, "READ-ONLY BROADCAST - KEYBOARD AND REMOTE INPUT NOT FORWARDED", SKY, max_width=max(0, w - 2))
    if h >= 3:
        frame.fill(x, y + h - 1, w, 1, " ", NAVY)
        frame.text(x + 1, y + h - 1, "GUIDE + ENTER ON CH 00 FOR INTERACTIVE VULNWATCH", NAVY_CYAN, max_width=max(0, w - 2))


def draw_vulnwatch_preview(
    frame: Frame,
    x: int,
    y: int,
    width: int,
    height: int,
    t: float,
    *,
    ascii_only: bool = False,
    snapshot: Optional[VulnWatchSnapshot] = None,
    status_text: str = "",
) -> None:
    snap = snapshot or _snapshot(None, status_text)
    draw_vulnwatch_broadcast(
        frame, t, snap, ascii_only=ascii_only,
        x=x, y=y, width=width, height=height, compact=True,
    )


class VulnWatchChannel(BaseChannel):
    """Read-only CH 00 broadcast channel.  Inputs are never forwarded."""

    id = "vulnwatch"
    number = 0
    name = "VulnWatch"
    station = "VULN"
    tagline = "Read-only VulnWatch broadcast. Select CH 00 in the guide for interactive mode."
    interactive = False
    read_only = True

    def __init__(
        self,
        width: int,
        height: int,
        ascii_only: bool = False,
        rng=None,
        ui_visible: bool = True,
        vulnwatch_feed: Optional[ReadOnlyVulnWatchFeed] = None,
        status_text: str = "",
    ) -> None:
        self.feed = vulnwatch_feed or ReadOnlyVulnWatchFeed(capture_enabled=False, status_text=status_text)
        self.status_text = status_text
        super().__init__(width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible)

    def _scene_snapshot(self) -> VulnWatchSnapshot:
        return self.feed.snapshot()

    def _draw_scene(self, frame: Frame) -> None:
        draw_vulnwatch_broadcast(frame, self.time, self._scene_snapshot(), ascii_only=self.ascii_only)

    def handle_key(self, key: int) -> bool:
        # Read-only mode never forwards keyboard input.
        return False


def draw_readonly_preview(frame: Frame, x: int, y: int, width: int, height: int, t: float,
                          *, ascii_only: bool = False, status_text: str = "") -> None:
    draw_vulnwatch_preview(frame, x, y, width, height, t, ascii_only=ascii_only, status_text=status_text)


def create(
    width: int,
    height: int,
    ascii_only: bool = False,
    rng=None,
    ui_visible: bool = True,
    *,
    vulnwatch_feed: Optional[ReadOnlyVulnWatchFeed] = None,
    vulnwatch_status: str = "",
) -> VulnWatchChannel:
    return VulnWatchChannel(
        width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible,
        vulnwatch_feed=vulnwatch_feed, status_text=vulnwatch_status,
    )

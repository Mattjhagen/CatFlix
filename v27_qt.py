"""PyQt6 fullscreen view for the MattFlix 2.7 interactive prototype.

Run ``python3 v27_prototype.py`` for fullscreen television, or use the
``--screenshot`` option to render a validation image.  The view uses custom
QPainter drawing only: true black Midnight background, amber focus, white
text, real local artwork and lightweight vector previews with no continuous
video decoding.
"""

from __future__ import annotations

import argparse
import math
import os
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

try:
    from PyQt6.QtCore import QPointF, QRect, QRectF, Qt, QTimer
    from PyQt6.QtGui import (
        QBrush,
        QColor,
        QCursor,
        QFont,
        QFontMetrics,
        QLinearGradient,
        QPainter,
        QPainterPath,
        QPen,
        QPixmap,
        QPolygonF,
        QRadialGradient,
    )
    from PyQt6.QtWidgets import QApplication, QWidget
except Exception as exc:  # pragma: no cover - import guard
    raise SystemExit(
        "MattFlix 2.7 prototype needs PyQt6 (python3-pyqt6). "
        f"Import failed: {type(exc).__name__}: {exc}"
    )

try:
    import theme as midnight_theme
except Exception:
    midnight_theme = None

from v27_state import (
    BACKDROP_PATH,
    GUIDE_CATEGORIES,
    POSTER_PATH,
    SCREENSAVER_SCENES,
    SECTIONS,
    VERSION,
    YT_TABS,
    PrototypeState,
    UIItem,
    clean_title,
    format_clock,
    format_duration,
)
from v27_preview import NativeGuidePreview, PlaybackOverlaySurface
from smart_downloads import SMART_DOWNLOAD_TABS, format_bytes, format_eta

BLACK = "#000000"
WHITE = "#FFFFFF"
AMBER = getattr(midnight_theme, "AMBER", "#E7AD58")
IVORY = getattr(midnight_theme, "IVORY", "#E8E8E8")
MUTED = "#A9A9A9"
DIM = "#757575"
PANEL = "#0D0D0D"
CARD = "#151515"
CARD_HOVER = "#1D1D1D"
BORDER = "#2E2E2E"
ALERT = getattr(midnight_theme, "ALERT", "#E06C75")
SAGE = getattr(midnight_theme, "SAGE", "#83C9A0")
# Midnight Elite's graphical guide and playback use a restrained black, ivory
# and champagne palette.  Older screens called this secondary accent Glacier;
# keeping that name avoids churn in their drawing code while removing the
# blue accent from the graphical experience.
GLACIER = AMBER
AMBER_SOFT = "#3A2A12"
LIVE = "#D9534F"


def C(value: str, alpha: int = 255) -> QColor:
    color = QColor(value)
    color.setAlpha(alpha)
    return color


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def wrap_index(index: int, count: int) -> int:
    return 0 if count <= 0 else index % count


def guide_layout_metrics(row_count: int, body_height: float, view_height: float) -> Tuple[float, int, float]:
    """Return target row height, visible row count and fixed row height.

    Sparse categories keep the same row height instead of stretching their
    few rows vertically to fill the guide body.
    """
    target_row_h = max(48.0, min(72.0, float(view_height) * 0.06))
    count = max(0, int(row_count))
    visible = max(1, min(max(1, count), int(max(0.0, body_height) / max(1.0, target_row_h))))
    row_h = min(target_row_h, max(1.0, body_height) / max(1, visible))
    return target_row_h, visible, row_h


def guide_progress_timing(
    start_ts: float, end_ts: float, now: float, *, enabled: bool = True,
) -> Tuple[float, int, int]:
    """Return progress fraction, remaining whole minutes, and total minutes.

    Progress and the remaining-time label come from the same program window so
    they always agree.  Remaining minutes round up until the boundary.
    """
    start = float(start_ts or 0.0)
    end = float(end_ts or 0.0)
    now_ts = float(now or 0.0)
    if end <= start:
        return 0.0, 0, 1
    duration_min = max(1, int(round((end - start) / 60.0)))
    if not enabled or now_ts >= end:
        return (1.0 if now_ts >= end else 0.0), 0, duration_min
    remaining = max(0, int(math.ceil(max(0.0, end - now_ts) / 60.0)))
    if now_ts <= start:
        return 0.0, remaining, duration_min
    fraction = max(0.0, min(1.0, (now_ts - start) / max(1.0, end - start)))
    return fraction, remaining, duration_min


def guide_info_layout(
    info: QRectF,
    action_count: int,
    *,
    has_details: bool = False,
    has_source: bool = False,
) -> Dict[str, Any]:
    """Lay out the guide details column without overlapping rectangles.

    Optional metadata lines are hidden first on short windows.  The synopsis
    and title are clipped to their own rectangles, and the action buttons keep
    a reserved footer area below all program text.
    """
    cols = 3 if int(action_count) > 4 else 2
    rows = max(1, (max(1, int(action_count)) + cols - 1) // cols)
    button_h = 34.0
    button_gap_y = 7.0
    buttons_y = info.bottom() - 10.0 - (rows * button_h + (rows - 1) * button_gap_y)
    left = info.left() + 14.0
    width = max(40.0, info.width() - 28.0)
    top = info.top() + 12.0
    bottom = max(top + 80.0, buttons_y - 10.0)
    available = max(80.0, bottom - top)
    content_w = max(40.0, info.width() - 24.0)
    title_h = max(26.0, min(44.0, info.height() * 0.09))
    timing_h, progress_h, line_h, extra_unit = 22.0, 5.0, 18.0, 18.0
    base_lower = timing_h + 4.0 + progress_h + 6.0 + line_h + 4.0 + line_h + 4.0 + line_h + 4.0
    desired_art = min(content_w * 0.56, info.height() * 0.29, available * 0.34)
    candidates = [(bool(has_details), bool(has_source))]
    if has_details and has_source:
        candidates.extend([(True, False), (False, False)])
    elif has_details or has_source:
        candidates.append((False, False))
    show_details = False
    show_source = False
    lower_h = base_lower
    max_art = 0.0
    for candidate_details, candidate_source in candidates:
        extras = (extra_unit if candidate_details else 0.0) + (2.0 * extra_unit if candidate_source else 0.0)
        candidate_lower = base_lower + extras
        candidate_art = available - title_h - 8.0 - 5.0 - 6.0 - candidate_lower - 16.0
        if candidate_art >= 0.0:
            show_details = candidate_details
            show_source = candidate_source
            lower_h = candidate_lower
            max_art = candidate_art
            break
    art_h = max(1.0, min(desired_art, max_art))
    art = QRectF(info.left() + 12.0, info.top() + 12.0, content_w, art_h)
    title_top = art.bottom() + 8.0
    title = QRectF(left, title_top, width, title_h)
    body_top = title.bottom() + 5.0
    lower_top = bottom - lower_h
    synopsis_h = max(0.0, min(116.0, lower_top - body_top - 6.0))
    synopsis = QRectF(left, body_top, width, synopsis_h)
    y = lower_top
    timing = QRectF(left, y, width, timing_h)
    y += timing_h + 4.0
    progress = QRectF(left, y, width, progress_h)
    y += progress_h + 6.0
    now_rect = QRectF(left, y, width, line_h)
    y += line_h + 4.0
    next_rect = QRectF(left, y, width, line_h)
    y += line_h + 4.0
    meta_rect = QRectF(left, y, width, line_h)
    y += line_h + 4.0
    details_rect = QRectF(left, y, width, extra_unit) if show_details else QRectF()
    if show_details:
        y += extra_unit
    source_rect = QRectF(left, y, width, extra_unit) if show_source else QRectF()
    if show_source:
        y += extra_unit
    fresh_rect = QRectF(left, y, width, extra_unit) if show_source else QRectF()
    return {
        "art": art, "title": title, "synopsis": synopsis, "timing": timing,
        "progress": progress, "now": now_rect, "next": next_rect, "meta": meta_rect,
        "details": details_rect, "source": source_rect, "fresh": fresh_rect,
        "buttons_y": buttons_y, "button_cols": cols, "button_h": button_h,
        "button_gap_y": button_gap_y, "show_details": show_details,
        "show_source": show_source,
    }


class PrototypeWindow(QWidget):
    """One fullscreen MattFlix television surface."""

    def __init__(self, state: PrototypeState, *, screenshot_mode: bool = False) -> None:
        super().__init__()
        self.state = state
        self.screenshot_mode = screenshot_mode
        self.setWindowTitle("MattFlix 2.7 Prototype")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setMinimumSize(800, 600)
        self.setAutoFillBackground(False)
        self._poster = QPixmap(str(POSTER_PATH))
        self._backdrop = QPixmap(str(BACKDROP_PATH))
        self._nav_rects: List[Tuple[str, QRectF]] = []
        self._frame = 0
        self._last_animate = 0.0
        self._guide_marquee_key = ""
        self._guide_marquee_since = time.monotonic()
        self._guide_preview_rect = QRect()
        self._guide_preview_program_start = 0.0
        self._guide_preview_program_end = 0.0
        self._live_preview_rect = QRect()
        self._playback_preview_rect = QRect()
        self._hit_regions: List[Tuple[str, QRectF, Any]] = []
        self._focus_rects: Dict[str, QRectF] = {}
        self._focus_rings: List[QRectF] = []
        self._hover: Optional[Tuple[str, Any]] = None
        self._pointer_pos: Optional[QPointF] = None
        self._pointer_inside = False
        self._last_pointer_activity = time.monotonic()
        self._cursor_hidden = False
        self._cursor_cache: Dict[bool, Any] = {}
        self._keyboard_rects: Dict[Tuple[int, int], QRectF] = {}
        self._playback_controls: Dict[str, QRectF] = {}
        self._playback_controls_visible = False
        self._info_overlay_rect = QRectF()
        self._spotlight: Any = None
        self._spotlight_passive = False
        self._remote_last: Dict[str, Tuple[str, float]] = {}
        self._remote_dedupe_seconds = 0.25
        self._remote_long_seconds = 0.65
        self._remote_dedupe_count = 0
        self._native_control_sync: Dict[str, Any] = {"session": None}
        self._art_cache: Dict[str, Any] = {}
        self._mouse_press_at = 0.0
        self._mouse_press_handled = False
        self._preview = NativeGuidePreview(self, state)
        self._playback_overlay = PlaybackOverlaySurface(self, self)
        self._playback_overlay.hide()
        self._apply_cursor()
        self._shot_path = ""
        self._paint_count = 0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._sync_timer()
        self._timer.start()
        self._started = time.monotonic()

    # ------------------------------------------------------------------ timers
    def _sync_timer(self) -> None:
        if self.state.overlay == "screensaver":
            interval = 400 if self.state.eco_mode else 80
        elif self.state.overlay == "guide" and self._preview.mode != "off":
            interval = 100
        elif self.state.eco_mode:
            interval = 250
        else:
            interval = 100
        self._timer.setInterval(interval)

    def _apply_cursor(self) -> None:
        large = bool(getattr(self.state, "pointer_large", False))
        if large == getattr(self, "_cursor_large", None) and getattr(self, "_cursor", None) is not None:
            if not self._cursor_hidden:
                self.setCursor(self._cursor)
            return
        cursor = self._cursor_cache.get(large)
        if cursor is None:
            if large:
                pix = QPixmap(52, 52)
                pix.fill(QColor(0, 0, 0, 0))
                painter = QPainter(pix)
                painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                painter.setPen(QPen(QColor(BLACK), 2))
                painter.setBrush(QBrush(QColor(AMBER)))
                painter.drawPolygon(QPolygonF([
                    QPointF(2, 2), QPointF(2, 42), QPointF(13, 32),
                    QPointF(21, 49), QPointF(30, 45), QPointF(22, 28), QPointF(37, 28),
                ]))
                painter.end()
                cursor = QCursor(pix, 2, 2)
            else:
                cursor = QCursor(Qt.CursorShape.ArrowCursor)
            self._cursor_cache[large] = cursor
        self._cursor = cursor
        self._cursor_large = large
        self._cursor_hidden = False
        self.setCursor(cursor)

    def _update_cursor_visibility(self) -> None:
        idle = time.monotonic() - self._last_pointer_activity
        active = self.state.overlay in ("playback", "guide") or self.isFullScreen() or self.state.section == "live"
        autohide = bool(getattr(self.state, "pointer_autohide", True))
        if autohide and active and idle >= 3.0:
            if not self._cursor_hidden:
                self._cursor_hidden = True
                self.setCursor(Qt.CursorShape.BlankCursor)
        elif self._cursor_hidden:
            self._cursor_hidden = False
            self.setCursor(self._cursor)

    def _note_pointer(self) -> None:
        self._last_pointer_activity = time.monotonic()
        if self._cursor_hidden:
            self._cursor_hidden = False
            self.setCursor(self._cursor)

    def _add_hit(self, kind: str, rect: Any, payload: Any = None) -> None:
        self._hit_regions.append((kind, QRectF(rect), payload))

    def _hit_at(self, pos: Any) -> Optional[Tuple[str, Any, QRectF]]:
        for kind, rect, payload in reversed(self._hit_regions):
            if rect.contains(pos):
                return kind, payload, rect
        return None

    def _is_hover(self, kind: str, payload: Any = None) -> bool:
        return self._hover == (kind, payload)

    def _sync_pointer_hover(self) -> None:
        """Keep hover highlighting aligned with the real pointer position."""
        if not self._pointer_inside or self._pointer_pos is None:
            return
        hit = self._hit_at(self._pointer_pos)
        new_hover = (hit[0], hit[1]) if hit is not None else None
        if new_hover == self._hover:
            return
        self._hover = new_hover
        self.update()
        if self.state.overlay == "playback":
            self._sync_playback_overlay()

    def _tick(self) -> None:
        self._poll_spotlight()
        self._update_cursor_visibility()
        self._sync_pointer_hover()
        self.state.tick()
        self._sync_native_controls()
        self._sync_ondemand_playback()
        if self.state.notice and time.monotonic() - self.state.notice_at > 2.8:
            self.state.clear_notice()
        self._sync_timer()
        now = time.monotonic()
        # Animate only the painted preview region where possible.
        self._sync_preview()
        dirty = self._animation_rect()
        if dirty is not None:
            self._last_animate = now
            self._frame += 1
            self.update(dirty)
        elif now - self._last_animate > 1.0:
            self._last_animate = now
            self._frame += 1
            self.update()

    def resizeEvent(self, event: Any) -> None:  # noqa: N802 - Qt API
        super().resizeEvent(event)
        self.state.set_viewport(self.width(), self.height())
        self._sync_preview()

    def _register_focus(self, key: str, rect: Any) -> None:
        if key:
            self._focus_rects[str(key)] = QRectF(rect)

    def _draw_focus_ring(self, p: QPainter, rect: Any, key: str = "", *, radius: float = 8.0, record: bool = True) -> None:
        """Draw the unmistakable amber focus outline around the focused control."""
        if key and record:
            self._register_focus(key, rect)
        ring = QRectF(rect).adjusted(-4.0, -4.0, 4.0, 4.0)
        if record:
            self._focus_rings.append(ring)
        p.save()
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(C(BLACK, 220), 6.0))
        p.drawRoundedRect(ring.adjusted(-2.0, -2.0, 2.0, 2.0), radius + 6.0, radius + 6.0)
        pen = QPen(C(AMBER), 3.5)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.drawRoundedRect(ring, radius + 4.0, radius + 4.0)
        p.restore()

    def _content_rect(self, w: float, h: float) -> QRectF:
        margin = max(18, int(w * 0.024))
        header_h = int(h * 0.085)
        nav_h = int(h * 0.06)
        footer_h = int(h * 0.062)
        top = header_h + nav_h + max(10, int(h * 0.018))
        bottom = h - footer_h - max(8, int(h * 0.012))
        return QRectF(margin, top, w - margin * 2, max(100, bottom - top))

    def _animation_rect(self) -> Optional[QRect]:
        """Return only the region with lightweight vector animation."""
        state = self.state
        w, h = self.width(), self.height()
        content = self._content_rect(w, h)
        if state.overlay == "screensaver":
            return QRect(0, 0, w, h)
        if state.overlay == "guide" and not self._guide_preview_rect.isEmpty():
            return self._guide_preview_rect.adjusted(-2, -2, 2, 2)
        if state.overlay is None and state.section == "live":
            left_w = content.width() * 0.44
            gap = max(16, content.width() * 0.018)
            right_x = content.left() + left_w + gap
            right_w = content.width() - left_w - gap
            preview_w = right_w - 28
            preview_h = min(preview_w * 9 / 16, content.height() * 0.44)
            return QRect(int(right_x + 14), int(content.top() + 14), int(preview_w + 2), int(preview_h + 2))
        if state.overlay is None and state.section == "screensavers":
            left_w = content.width() * 0.36
            gap = max(16, content.width() * 0.018)
            right_x = content.left() + left_w + gap
            right_w = content.width() - left_w - gap
            preview = QRectF(right_x + 14, content.top() + 14, right_w - 28, min(content.height() * 0.64, (right_w - 28) * 9 / 16))
            return QRect(int(preview.left()), int(preview.top()), int(preview.width() + 2), int(preview.height() + 2))
        if state.overlay == "playback" and state.playback.get("kind") == "channel":
            margin = max(18, int(w * 0.024))
            header_h = int(h * 0.085)
            stage_h = min(h * 0.62, (w - margin * 2) * 9 / 16)
            stage_w = min(w - margin * 2, stage_h * 16 / 9)
            stage = QRectF((w - stage_w) / 2, header_h + (h - header_h - stage_h) * 0.34, stage_w, stage_h)
            return QRect(int(stage.left()), int(stage.top()), int(stage.width() + 2), int(stage.height() + 2))
        return None

    # ------------------------------------------------------------ spotlight input
    def attach_spotlight(self, controller: Any, *, passive: bool = False) -> None:
        self._spotlight = controller
        self._spotlight_passive = bool(passive)

    def stop_spotlight(self) -> None:
        controller = self._spotlight
        self._spotlight = None
        if controller is not None:
            try:
                controller.stop()
            except Exception:
                pass

    def _poll_spotlight(self) -> None:
        controller = self._spotlight
        if controller is None:
            return
        try:
            actions = controller.drain_actions()
        except Exception:
            return
        for action in actions or ():
            self.handle_spotlight_action(action)

    def handle_spotlight_action(self, action: Any) -> bool:
        kind = str(getattr(action, "kind", action) or "").lower()
        mapping = {
            "middle": ("middle", False),
            "middle_long": ("middle", True),
            "bottom": ("bottom", False),
            "bottom_long": ("bottom", True),
            "top": ("top", False),
            "top_long": ("top", True),
            # Legacy SpotlightInput action names, supported for compatibility.
            "back": ("middle", False),
            "next": ("bottom", False),
            "pointer_single": ("top", False),
            "pointer_double": ("top", True),
        }
        pair = mapping.get(kind)
        if pair is None:
            return False
        button, is_long = pair
        return self.dispatch_remote(button, long=is_long, source="hid")

    def dispatch_remote(self, button: str, *, long: bool = False, source: str = "hid") -> bool:
        """Route one Spotlight press and suppress a duplicate HID/Qt event."""
        signature = f"{button}_{'long' if long else 'short'}"
        now = time.monotonic()
        previous = self._remote_last.get(signature)
        dedupe_window = 0.6 if previous is not None and previous[0] == "qt_click" else self._remote_dedupe_seconds
        if previous is not None and previous[0] != source and 0.0 <= now - previous[1] <= dedupe_window:
            self._remote_dedupe_count += 1
            return False
        self._remote_last[signature] = (source, now)
        self.state.apply_remote_button(button, long=long)
        self._after_key()
        return True

    # ------------------------------------------------------------------- inputs
    def keyPressEvent(self, event: Any) -> None:  # noqa: N802 - Qt API
        key = event.key()
        mods = event.modifiers()
        text = event.text() or ""
        state = self.state

        # When production QuickLaunch owns the global Spotlight lock and
        # pointer grab, raw buttons are read passively and X11 also delivers
        # the Spotlight Middle/Bottom as Left/Right keys.  Route those Qt
        # events through the same remote action; dispatch_remote suppresses
        # whichever copy arrives second.  Real keyboard arrows keep working.
        horizontal_panel = (
            (state.overlay is None and state.section == "downloads" and state.focus_region in ("downloads_tabs", "downloads_actions"))
            or (state.overlay is None and state.section == "search" and state.focus_region == "search_tabs")
            or (state.overlay is None and state.section == "settings" and state.focus_region == "settings")
            or (state.overlay is None and state.section in ("movies", "ondemand") and state.focus_region in ("filters", "search"))
            or (state.overlay is None and state.section == "youtube" and state.focus_region == "filters")
            or state.overlay == "remote_map"
        )
        if (
            self._spotlight_passive
            and key in (Qt.Key.Key_Right, Qt.Key.Key_Left)
            and state.overlay != "keyboard"
            and not horizontal_panel
        ):
            # Guide actions are also handled through the remote path: the
            # remote handler moves spatially inside the action panel and never
            # changes channels or the timeline.
            self.dispatch_remote("middle" if key == Qt.Key.Key_Right else "bottom", source="qt")
            return

        if key == Qt.Key.Key_F11:
            self._toggle_fullscreen()
            return

        if (
            state.overlay == "playback" and self._preview.engaged
            and state.playback.get("kind") == "channel"
            and key in (Qt.Key.Key_Escape, Qt.Key.Key_Backspace, getattr(Qt.Key, "Key_Back", Qt.Key.Key_Escape))
        ):
            # First Escape closes the controls overlay; next Escape returns to
            # Guide with the selected channel and preview preserved.
            if state.playback_overlay_visible:
                state.key("back")
            elif state.info_overlay_pinned:
                state.close_info_overlay()
            else:
                state.playback_overlay_visible = False
                state.playback["controls_visible"] = False
                state.playback["paused"] = False
                self._preview.set_paused(False)
                state.open_guide()
            self._after_key()
            return

        if state.overlay == "guide" and key == Qt.Key.Key_P:
            self._preview.cycle_mode()
            self._after_key()
            return
        if state.overlay == "guide" and key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and state.guide_focus_zone == "actions":
            self._activate_guide_action(int(state.guide_action_index))
            self._after_key()
            return

        if state.overlay == "keyboard":
            if key == Qt.Key.Key_Escape:
                state.key("back")
            elif key == Qt.Key.Key_Backspace:
                state.key("backspace")
            elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Tab):
                state.key("select")
            elif key == Qt.Key.Key_Up:
                state.key("up")
            elif key == Qt.Key.Key_Down:
                state.key("down")
            elif key == Qt.Key.Key_Left:
                state.key("left")
            elif key == Qt.Key.Key_Right:
                state.key("right")
            elif len(text) == 1 and 32 <= ord(text) < 127:
                state.type_char(text.upper() if text.isalpha() else text)
            else:
                super().keyPressEvent(event)
                return
            self._after_key()
            return

        mapping: Dict[int, str] = {
            Qt.Key.Key_Up: "up",
            Qt.Key.Key_Down: "down",
            Qt.Key.Key_Left: "left",
            Qt.Key.Key_Right: "right",
            Qt.Key.Key_Return: "select",
            Qt.Key.Key_Enter: "select",
            Qt.Key.Key_Backspace: "back",
            Qt.Key.Key_Escape: "back",
            Qt.Key.Key_Home: "home",
            Qt.Key.Key_H: "home",
            Qt.Key.Key_F1: "guide",
            Qt.Key.Key_G: "guide",
            Qt.Key.Key_C: "control_menu",
            getattr(Qt.Key, "Key_Menu", Qt.Key.Key_C): "control_menu",
            Qt.Key.Key_Slash: "search",
            Qt.Key.Key_S: "universal_search",
            Qt.Key.Key_F5: "universal_search",
            Qt.Key.Key_M: "movies",
            Qt.Key.Key_T: "series",
            Qt.Key.Key_O: "ondemand",
            Qt.Key.Key_PageUp: "channel_down",
            Qt.Key.Key_PageDown: "channel_up",
            Qt.Key.Key_Z: "last_channel",
            Qt.Key.Key_Plus: "volume_up",
            Qt.Key.Key_Equal: "volume_up",
            Qt.Key.Key_Minus: "volume_down",
            Qt.Key.Key_Underscore: "volume_down",
            Qt.Key.Key_BracketLeft: "genre_prev",
            Qt.Key.Key_BracketRight: "genre_next",
            Qt.Key.Key_F: "favorite",
            Qt.Key.Key_I: "info",
            Qt.Key.Key_X: "cancel_download",
            Qt.Key.Key_Delete: "cancel_download",
            Qt.Key.Key_B: "bookmark",
            Qt.Key.Key_R: "refresh",
            Qt.Key.Key_E: "toggle_eco",
            Qt.Key.Key_P: "play_pause",
            Qt.Key.Key_Space: "play_pause" if state.overlay == "screensaver" else (
                "space" if False else "play_pause"
            ),
            Qt.Key.Key_Question: "guide",
        }
        for attr, logical in (
            ("Key_MediaPlay", "play_pause"),
            ("Key_MediaTogglePlayPause", "play_pause"),
            ("Key_VolumeUp", "volume_up"),
            ("Key_VolumeDown", "volume_down"),
            ("Key_VolumeMute", "mute"),
            ("Key_ChannelUp", "channel_up"),
            ("Key_ChannelDown", "channel_down"),
            ("Key_Back", "back"),
        ):
            qt_key = getattr(Qt.Key, attr, None)
            if qt_key is not None:
                mapping[qt_key] = logical

        if key == Qt.Key.Key_Tab:
            state.key("prev_region" if mods & Qt.KeyboardModifier.ShiftModifier else "next_region")
        elif key == Qt.Key.Key_Backtab:
            state.key("prev_region")
        elif Qt.Key.Key_0 <= key <= Qt.Key.Key_9:
            state.key(f"digit:{key - Qt.Key.Key_0}")
        elif key in mapping:
            state.key(mapping[key])
        else:
            super().keyPressEvent(event)
            return
        self._after_key()

    def _toggle_fullscreen(self) -> None:
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def _after_key(self) -> None:
        self._apply_cursor()
        self._sync_timer()
        if self.state.notice:
            self.state.notice_at = time.monotonic()
        if self.state.playback.pop("fullscreen_toggle_request", False) and self.state.overlay == "playback":
            self._toggle_fullscreen()
        if self.state.overlay == "guide":
            self._playback_controls_visible = False
        elif self.state.overlay == "playback":
            self._playback_controls_visible = bool(getattr(self.state, "playback_overlay_visible", False))
        elif self.state.overlay == "control_menu":
            self._playback_controls_visible = bool(self.state.playback.get("controls_visible", False))
        self._sync_preview()
        self._sync_native_controls()
        self._sync_playback_overlay()
        self.update()

    def _sync_native_controls(self) -> None:
        """Keep native mpv mute/volume/captions aligned with playback state."""
        state = self.state
        preview = self._preview
        session = preview.session
        if (
            session is None
            or state.cast_active
            or state.overlay not in ("playback", "control_menu")
            or not state.playback
        ):
            self._native_control_sync["session"] = None
            return
        sync = self._native_control_sync
        if sync.get("session") is not session:
            muted = bool(session.muted())
            volume = int(session.volume() or 100)
            label = session.subtitle_label()
            captions_on = bool(label) and "NO SUBTITLES" not in label and "SUBTITLES OFF" not in label
            self._native_control_sync = {
                "session": session,
                "muted": muted,
                "volume": volume,
                "subtitles": captions_on,
            }
            state.playback["muted"] = muted
            state.playback["volume"] = volume
            state.playback["subtitles"] = captions_on
            sync = self._native_control_sync
        desired_muted = bool(state.playback.get("muted", False))
        if desired_muted != bool(sync["muted"]):
            if preview.set_muted(desired_muted):
                sync["muted"] = desired_muted
            else:
                state.playback["muted"] = bool(sync["muted"])
        desired_volume = int(state.playback.get("volume", sync["volume"]))
        if desired_volume != int(sync["volume"]):
            if preview.set_volume(desired_volume):
                sync["volume"] = desired_volume
            else:
                state.playback["volume"] = int(sync["volume"])
        desired_subtitles = bool(state.playback.get("subtitles", False))
        if desired_subtitles != bool(sync["subtitles"]):
            label = preview.cycle_subtitles()
            if "NO SUBTITLES" in label or "UNAVAILABLE" in label:
                actual = False
                state._notify(label or "NO SUBTITLES")
            elif "SUBTITLES OFF" in label:
                actual = False
                state._notify("CAPTIONS OFF")
            else:
                actual = True
                state._notify(label or "CAPTIONS ON")
            state.playback["subtitles"] = actual
            sync["subtitles"] = actual
        request = state.playback.pop("audio_track_request", None)
        if request is not None and session is not None:
            try:
                lister = getattr(session, "list_audio_tracks", None)
                tracks = list(lister()) if callable(lister) else []
                real = [track for track in tracks if isinstance(track, dict) and track.get("id") is not None]
                if not real:
                    state._notify("NO AUDIO TRACKS AVAILABLE")
                else:
                    index = int(request) % len(real)
                    setter = getattr(session, "set_audio_track", None)
                    if callable(setter):
                        setter(real[index].get("id"))
                    labels = [str(track.get("label") or f"TRACK {i + 1}") for i, track in enumerate(real)]
                    state.playback["audio_tracks"] = labels
                    state.playback["audio_track_index"] = index
                    state._notify(f"AUDIO TRACK · {labels[index].upper()}"[:140])
            except Exception:
                state._notify("AUDIO TRACK UNAVAILABLE")

    def _playback_stage_rect(self) -> QRect:
        w, h = self.width(), self.height()
        margin = max(18, int(w * 0.024))
        header_h = int(h * 0.085)
        stage_h = min(h * 0.62, (w - margin * 2) * 9 / 16)
        stage_w = min(w - margin * 2, stage_h * 16 / 9)
        stage = QRectF((w - stage_w) / 2, header_h + (h - header_h - stage_h) * 0.34, stage_w, stage_h)
        return stage.toRect()

    def _info_playback_preview_rect(self) -> QRect:
        """Upper-right native preview kept clear of the playback info overlay."""
        w, h = self.width(), self.height()
        margin = max(18, int(w * 0.024))
        header_h = int(h * 0.085)
        preview_w = min((w - margin * 2) * 0.34, 620.0)
        preview_h = preview_w * 9.0 / 16.0
        max_h = max(120.0, h * 0.32)
        if preview_h > max_h:
            preview_h = max_h
            preview_w = preview_h * 16.0 / 9.0
        return QRectF(
            w - margin - preview_w,
            header_h + max(12, int(h * 0.018)),
            preview_w,
            preview_h,
        ).toRect()

    def _sync_ondemand_playback(self) -> None:
        """Sync embedded movie/episode position, seeks and natural end."""
        state = self.state
        pb = state.playback
        if state.overlay != "playback" or not pb or not pb.get("ondemand_key") or pb.get("cast_active"):
            return
        session = self._preview.session
        if session is None:
            return
        try:
            session.poll()
        except Exception:
            pass
        try:
            position = float(session.position() or 0.0)
            duration = float(session.duration() or 0.0)
            if duration > 0.0 and abs((pb.get("duration") or 0.0) - duration) > 0.5:
                pb["duration"] = duration
            state.update_ondemand_playback(position, duration)
        except Exception:
            pass
        pending_seek = pb.get("seek_request")
        if pending_seek is not None:
            pb["seek_request"] = None
            try:
                session.seek_absolute(float(pending_seek))
            except Exception:
                pass
        eof = False
        try:
            if session.ipc is not None:
                eof = bool(session.ipc.properties.get("eof-reached"))
            eof = eof or bool(getattr(session, "_eof", False))
        except Exception:
            eof = False
        if eof and not pb.get("paused"):
            state.finish_ondemand_playback()

    def _activate_guide_action(self, index: int) -> None:
        """Activate one Guide action identically for Enter and mouse click."""
        state = self.state
        actions = state.guide_actions()
        if not actions:
            state.key("select")
            return
        index = wrap_index(int(index), len(actions))
        state.guide_focus_zone = "actions"
        state.guide_action_index = index
        action = actions[index]["id"]
        if action == "preview_audio":
            self._preview.toggle_audio()
            state.guide_preview_audio = self._preview.mode == "live_audio"
            state.guide_preview_enabled = self._preview.mode != "off"
        elif action == "preview_toggle":
            self._preview.toggle_enabled()
            state.guide_preview_audio = self._preview.mode == "live_audio"
            state.guide_preview_enabled = self._preview.mode != "off"
        else:
            state.key("select")

    def _sync_preview(self) -> None:
        """Drive the native preview even when it covers the parent window."""
        state = self.state
        state.guide_preview_audio = self._preview.mode == "live_audio"
        state.guide_preview_enabled = self._preview.mode != "off"
        if state.cast_active:
            self._playback_controls_visible = False
            self._preview.update(visible=False)
            return
        if state.overlay is None and state.section == "live":
            items = state.channel_items()
            if not items or self._live_preview_rect.isEmpty():
                self._preview.update(visible=False)
                return
            focus = wrap_index(state.focus_index("live"), len(items))
            key = str(items[focus].extra.get("key") or "")
            if not key:
                self._preview.update(visible=False)
                return
            self._preview.set_paused(False)
            self._preview.update(
                visible=True, key=key, rect=self._live_preview_rect, fullscreen=False,
                program_start=0.0, program_end=0.0, force=True,
            )
            return
        if state.overlay == "guide":
            rows = state.guide_rows()
            if not rows:
                # No highlighted channel (for example an empty filter): stop the
                # obsolete decoder immediately and never leave its frame visible.
                self._preview.update(visible=False)
                return
            if self._guide_preview_rect.isEmpty():
                # Wait for the first guide paint to set the preview rectangle;
                # hide only the native surface during that short gap so it
                # cannot block the parent guide from painting.  Keep the
                # current decoder alive.
                if self._preview.surface.isVisible():
                    self._preview.surface.hide()
                return
            focus = wrap_index(state.guide_index, len(rows))
            key = str(rows[focus].extra.get("key") or "")
            if not key:
                self._preview.update(visible=False)
                return
            if self._preview.session is not None:
                self._preview.set_paused(False)
            self._preview.update(
                visible=True, key=key, rect=self._guide_preview_rect, fullscreen=False,
                program_start=self._guide_preview_program_start,
                program_end=self._guide_preview_program_end,
            )
            return
        if state.overlay == "control_menu" and state.playback and (self._preview.engaged or self._preview.session is not None):
            # Keep the single active decoder alive while the remote control
            # menu covers it.  Hide only the native video surface so the
            # painted menu is not obscured; Back restores the same session.
            self._preview.set_paused(bool(state.playback.get("paused", False)))
            self._preview.surface.hide()
            return
        if state.overlay == "playback" and (
            self._preview.engaged
            or (state.playback.get("kind") == "channel" and state.playback.get("channel_key"))
            or state.playback.get("ondemand_key")
        ):
            key = str(state.playback.get("channel_key") or state.playback.get("ondemand_key") or "")
            if not key:
                self._preview.update(visible=False)
                return
            paused = bool(state.playback.get("paused", False))
            if state.info_overlay_open and state.playback.get("kind") == "channel":
                # Keep the single decoder alive in an upper-right preview so
                # the painted information overlay is never hidden by the
                # native video surface.
                rect = self._info_playback_preview_rect()
                self._playback_preview_rect = rect
                self._preview.update(
                    visible=True, key=key, rect=rect,
                    fullscreen=False, program_start=0.0, program_end=0.0,
                    force=True,
                )
                self._preview.set_paused(paused)
                self._sync_playback_overlay()
                return
            self._playback_preview_rect = QRect()
            # The video keeps the full window; the native playback overlay is
            # a sibling window stacked above it, so controls never shrink video.
            # Leave a one-pixel edge so Qt still paints/registers the parent
            # hit regions while the opaque native video window is attached.
            self._preview.update(
                visible=True, key=key, rect=self.rect().adjusted(0, 0, -1, -1),
                fullscreen=False, program_start=0.0, program_end=0.0, force=True,
            )
            self._preview.set_paused(paused)
            self._sync_playback_overlay()
            return
        self._preview.update(visible=False)
        self._sync_playback_overlay()

    def mousePressEvent(self, event: Any) -> None:  # noqa: N802 - Qt API
        self._mouse_press_at = time.monotonic()
        self._mouse_press_handled = False
        self._note_pointer()
        left = event.button() == Qt.MouseButton.LeftButton
        if not left:
            super().mousePressEvent(event)
            return
        pos = event.position()
        self._pointer_pos = QPointF(pos)
        self._pointer_inside = True
        hit = self._hit_at(pos)
        if hit is not None:
            self._mouse_press_handled = True
            if self._spotlight_passive:
                # A native Spotlight click also arrives as a HID Top press;
                # suppress that duplicate after this control activation.
                self._remote_last["top_short"] = ("qt_click", time.monotonic())
            self._activate_hit(*hit, pos)
            return
        if self._spotlight_passive:
            # Keep Spotlight native-click fallback when no control was clicked.
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event: Any) -> None:  # noqa: N802 - Qt API
        if (
            self._spotlight_passive
            and event.button() == Qt.MouseButton.LeftButton
            and self._mouse_press_at > 0.0
            and not self._mouse_press_handled
        ):
            elapsed = time.monotonic() - self._mouse_press_at
            self._mouse_press_at = 0.0
            self.dispatch_remote("top", long=elapsed >= self._remote_long_seconds, source="qt")
            event.accept()
            return
        self._mouse_press_at = 0.0
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: Any) -> None:  # noqa: N802 - Qt API
        self._note_pointer()
        if event.button() != Qt.MouseButton.LeftButton:
            super().mouseDoubleClickEvent(event)
            return
        hit = self._hit_at(event.position())
        if hit is None:
            super().mouseDoubleClickEvent(event)
            return
        kind, payload, _rect = hit
        state = self.state
        if kind in ("guide_program", "guide_row"):
            if kind == "guide_program":
                row_index, segment_index = payload
                state.guide_index = row_index
                state.guide_focus_zone = "programs"
                state.guide_program_index = segment_index
            else:
                state.guide_index = payload
                state.guide_focus_zone = "channels"
            state._select_guide_channel()
        elif kind == "live_row":
            state.set_focus(payload, "live")
            state.select()
        elif kind == "poster":
            section, index = payload
            state.set_focus(index, section)
            state.play_selected_directly()
        elif kind in ("series_row", "episode_row"):
            if kind == "series_row":
                state.series_index = payload
                state.episode_index = 0
                state.series_season_index = 0
            else:
                state.episode_index = payload
            state.play_selected_directly()
        elif kind in ("playback_stage", "play_pause"):
            self._toggle_fullscreen()
        elif kind == "search_row":
            if state.section == "search":
                state.focus_region = "content"
                state.focus["search"] = int(payload)
                state.select()
        elif kind == "youtube_row":
            state.focus_region = "content"
            state.focus["youtube"] = int(payload)
            state.select()
        elif kind in ("story_row", "news_row", "myday_row", "vulnwatch_row", "screensaver_row"):
            section_for_kind = {
                "story_row": "stories", "news_row": "news", "myday_row": "myday",
                "vulnwatch_row": "vulnwatch", "screensaver_row": "screensavers",
            }[kind]
            state.focus_region = "content"
            state.set_focus(int(payload), section_for_kind)
            state.select()
        self._after_key()

    def mouseMoveEvent(self, event: Any) -> None:  # noqa: N802 - Qt API
        self._note_pointer()
        self._pointer_pos = QPointF(event.position())
        self._pointer_inside = True
        hit = self._hit_at(event.position())
        new_hover = (hit[0], hit[1]) if hit is not None else None
        changed = new_hover != self._hover
        self._hover = new_hover
        state = self.state
        if state.overlay == "playback" and state.playback and not getattr(state, "playback_overlay_visible", False):
            state.show_playback_overlay()
            changed = True
        if hit is not None:
            kind, payload = hit[0], hit[1]
            if kind == "guide_row":
                if state.guide_index != payload or state.guide_focus_zone != "channels":
                    state.guide_index = payload
                    state.guide_focus_zone = "channels"
                    changed = True
            elif kind == "guide_program":
                row_index, segment_index = payload
                if state.guide_index != row_index or state.guide_focus_zone != "programs" or state.guide_program_index != segment_index:
                    state.guide_index = row_index
                    state.guide_focus_zone = "programs"
                    state.guide_program_index = segment_index
                    changed = True
            elif kind == "guide_action":
                action_count = state.guide_action_count()
                action_index = wrap_index(int(payload), action_count) if action_count else 0
                if state.guide_focus_zone != "actions" or int(state.guide_action_index) != action_index:
                    state.guide_focus_zone = "actions"
                    state.guide_action_index = action_index
                    changed = True
            elif kind == "live_row" and state.section == "live" and state.overlay is None:
                if state.focus_index("live") != payload:
                    state.set_focus(payload, "live")
                    changed = True
            elif kind == "poster":
                section, index = payload
                if state.section == section and state.focus_index(section) != index:
                    state.set_focus(index, section)
                    changed = True
            elif kind == "series_row" and state.series_index != payload:
                state.series_index = payload
                state.episode_index = 0
                changed = True
            elif kind == "episode_row" and state.episode_index != payload:
                state.episode_index = payload
                changed = True
            elif kind == "search_row" and state.section == "search" and state.focus_index("search") != int(payload):
                state.focus["search"] = int(payload)
                changed = True
            elif kind == "youtube_row" and state.focus_index("youtube") != payload:
                state.focus["youtube"] = int(payload)
                changed = True
            elif kind in ("story_row", "news_row", "myday_row", "vulnwatch_row", "screensaver_row"):
                section_for_kind = {
                    "story_row": "stories", "news_row": "news", "myday_row": "myday",
                    "vulnwatch_row": "vulnwatch", "screensaver_row": "screensavers",
                }[kind]
                if state.focus_index(section_for_kind) != payload:
                    state.set_focus(int(payload), section_for_kind)
                    changed = True
            elif kind == "settings_row" and state.setting_index != payload:
                state.setting_index = payload
                changed = True
            elif kind == "control_menu_row" and state.control_menu_index != payload:
                state.control_menu_index = payload
                changed = True
            elif kind == "cast_row":
                if state.cast_device_index != int(payload):
                    state.cast_device_index = int(payload)
                    rows = state.cast_dialog_rows()
                    if rows:
                        row = rows[wrap_index(int(payload), len(rows))]
                        state._cast_selected_id = str(row.get("device_id") or row.get("id") or "")
                    changed = True
            elif kind == "keyboard_key":
                row_index, col_index, _key = payload
                if state.keyboard.get("row") != row_index or state.keyboard.get("col") != col_index:
                    state.keyboard["row"] = row_index
                    state.keyboard["col"] = col_index
                    changed = True
        if changed:
            self.update()
            self._sync_preview()

    def leaveEvent(self, event: Any) -> None:  # noqa: N802 - Qt API
        self._pointer_inside = False
        if self._hover is not None:
            self._hover = None
            self.update()
        super().leaveEvent(event)

    def wheelEvent(self, event: Any) -> None:  # noqa: N802 - Qt API
        self._note_pointer()
        delta = event.angleDelta().y()
        if delta == 0:
            super().wheelEvent(event)
            return
        direction = -1 if delta > 0 else 1
        state = self.state
        if state.overlay == "screensaver":
            event.accept()
            return
        if state.overlay == "playback" and state.playback:
            state.adjust_volume(5 if direction < 0 else -5)
        else:
            for _ in range(abs(int(delta / 120)) or 1):
                state.key("up" if direction < 0 else "down")
        self._after_key()
        event.accept()

    def _activate_overlay_control(self, control_id: str) -> None:
        state = self.state
        keys = state.playback_control_keys()
        if control_id in keys:
            state.focus_region = "playback_controls"
            state.playback_control_index = keys.index(control_id)
        row = state._control_model_row(control_id)
        if not row.get("enabled"):
            state._notify(f"{row.get('label', control_id).upper()} UNAVAILABLE · {str(row.get('reason') or 'NOT SUPPORTED').upper()}"[:140])
            return
        state._activate_playback_control()

    def _activate_hit(self, kind: str, payload: Any, rect: QRectF, pos: Any) -> None:
        state = self.state
        if kind == "nav":
            state.go_section(str(payload))
        elif kind == "search_source":
            if state.section != "search":
                state.go_section("search")
            state.focus_region = "search_tabs"
            state.set_search_source(str(payload))
        elif kind == "search_row":
            if state.section == "search":
                state.focus_region = "content"
                state.focus["search"] = int(payload)
                state.select()
        elif kind == "cast_button":
            state.toggle_chromecast()
        elif kind == "cast_section":
            state.open_cast_dialog()
        elif kind == "cast_control":
            if state.overlay == "playback":
                state.focus_region = "playback_controls"
                keys = state.playback_control_keys()
                if "cast" in keys:
                    state.playback_control_index = keys.index("cast")
            state.open_cast_dialog()
        elif kind == "cast_row":
            state.cast_device_index = int(payload)
            rows = state.cast_dialog_rows()
            if rows:
                row = rows[wrap_index(int(payload), len(rows))]
                state._cast_selected_id = str(row.get("device_id") or row.get("id") or "")
            state._activate_cast_row()
        elif kind == "back":
            if state.overlay == "playback" and state.playback:
                self._activate_overlay_control("back")
            else:
                state.key("back")
        elif kind == "home":
            state.open_home()
        elif kind == "exit_fullscreen":
            self._toggle_fullscreen()
        elif kind == "info":
            state.toggle_info_overlay()
        elif kind == "guide_row":
            state.guide_index = payload
            state.guide_focus_zone = "channels"
        elif kind == "guide_program":
            row_index, segment_index = payload
            state.guide_index = row_index
            state.guide_focus_zone = "programs"
            state.guide_program_index = segment_index
        elif kind == "guide_filter":
            options = state.guide_category_options()
            if options:
                delta = -1 if pos.x() < rect.center().x() else 1
                state.guide_focus_zone = "filter"
                state.guide_category = wrap_index(state.guide_category + delta, len(options))
                state.guide_index = 0
                state._persist_guide_filter()
        elif kind == "guide_action":
            self._activate_guide_action(int(payload))
        elif kind == "live_row":
            state.focus_region = "content"
            state.set_focus(payload, "live")
        elif kind == "poster":
            section, index = payload
            if state.section == section:
                state.focus_region = "content"
                state.set_focus(index, section)
        elif kind == "series_row":
            state.focus_region = "content"
            state.series_focus = "series"
            state.series_index = payload
            state.episode_index = 0
        elif kind == "episode_row":
            state.focus_region = "content"
            state.series_focus = "episodes"
            state.episode_index = payload
        elif kind == "youtube_row":
            state.focus_region = "content"
            state.focus["youtube"] = int(payload)
        elif kind == "youtube_search_prompt":
            state.focus_region = "search"
            state.open_keyboard_for_section()
        elif kind in ("story_row", "news_row", "myday_row", "vulnwatch_row", "screensaver_row"):
            state.focus_region = "content"
            section_for_kind = {
                "story_row": "stories", "news_row": "news", "myday_row": "myday",
                "vulnwatch_row": "vulnwatch", "screensaver_row": "screensavers",
            }[kind]
            state.set_focus(int(payload), section_for_kind)
        elif kind == "keyboard_key":
            row_index, col_index, _key = payload
            state.keyboard["row"] = row_index
            state.keyboard["col"] = col_index
            state.key("select")
        elif kind == "settings_row":
            state.focus_region = "settings"
            state.setting_index = payload
            state._activate_setting()
        elif kind == "control_menu_row":
            state.control_menu_index = payload
            state._activate_control_menu()
        elif kind == "playback_stage":
            if state.playback:
                state.toggle_playback_overlay()
                self._playback_controls_visible = bool(getattr(state, "playback_overlay_visible", False))
        elif kind == "close_overlay":
            state.hide_playback_overlay()
        elif kind == "seek_bar":
            pb = state.playback
            if pb:
                row = state._control_model_row("seek_bar")
                if not row.get("enabled"):
                    state._notify(f"SEEK BAR UNAVAILABLE · {str(row.get('reason') or 'NOT SUPPORTED').upper()}"[:140])
                else:
                    duration = float(pb.get("duration") or 0.0)
                    fraction = clamp((pos.x() - rect.left()) / max(1.0, rect.width()), 0.0, 1.0)
                    state.seek_playback_to(fraction * duration)
        elif kind in (
            "start_over", "rewind", "forward", "prev_episode", "next_episode",
            "prev_channel", "next_channel", "mute", "volume_down", "volume_up",
            "audio_track", "info", "exit_fullscreen", "stop_watching", "subtitles",
            "cast_control", "home",
        ):
            control_id = {"cast_control": "cast"}.get(kind, kind)
            if state.overlay == "playback" and state.playback:
                self._activate_overlay_control(control_id)
            elif kind == "home":
                state.home()
            elif kind == "info":
                state.toggle_info_overlay()
            elif kind == "exit_fullscreen":
                self._toggle_fullscreen()
            elif kind == "subtitles":
                state.key("subtitles")
        elif kind == "play_pause":
            if state.overlay == "playback":
                state.focus_region = "playback_controls"
                state.playback_control_index = 0
            state.key("play_pause")
        elif kind == "volume_track":
            if state.playback:
                state.focus_region = "playback_controls"
                state.playback_control_index = 1
                fraction = clamp((pos.x() - rect.left()) / max(1.0, rect.width()), 0.0, 1.0)
                target = int(round(fraction * 100))
                if state.playback.get("cast_active"):
                    current = int(state.playback.get("volume", 70) or 0)
                    state.adjust_volume(target - current)
                else:
                    state.playback["volume"] = target
        elif kind == "subtitles":
            if state.overlay == "playback":
                state.focus_region = "playback_controls"
                state.playback_control_index = 2
            state.key("subtitles")
        elif kind == "filter_chip":
            state.focus_region = "filters"
            state.bar_focus_index = state.catalog_bar_index(f"filter:{payload}")
            state.set_ondemand_filter(str(payload))
        elif kind == "genre_chip":
            state.focus_region = "filters"
            state.bar_focus_index = state.catalog_bar_index("genre")
            delta = -1 if pos.x() < rect.center().x() else 1
            state.cycle_ondemand_genre(delta)
        elif kind == "search_chip":
            state.focus_region = "search"
            state.bar_focus_index = state.catalog_bar_index("search")
            state.open_keyboard_for_section()
        elif kind == "season_tab":
            state.series_season_index = int(payload)
            state.episode_index = 0
            state._notify(f"SEASON {state.selected_series_season()}")
        elif kind == "detail_action":
            state.focus_region = "detail"
            state.detail_action_index = int(payload)
            state._activate_detail_action()
        elif kind == "open_detail":
            if state.section in ("movies", "ondemand"):
                items = state.items_for_section()
                if items:
                    state.open_detail(items[state.focus_index()])
            elif state.section == "series":
                episode = state.current_episode_item()
                if episode is not None:
                    state.open_detail(episode)
        elif kind == "download_tab":
            if state.section != "downloads":
                state.go_section("downloads")
            state.focus_region = "downloads_tabs"
            state.set_downloads_tab(str(payload))
        elif kind == "download_row":
            payload_tab, payload_index = payload if isinstance(payload, (tuple, list)) else (state.downloads_tab, payload)
            if state.section == "downloads" and state.downloads_tab == str(payload_tab):
                state.focus_region = "downloads_rows"
                state.focus["downloads"] = int(payload_index)
                state._activate_download_row()
        elif kind == "download_action":
            if state.section == "downloads":
                state.focus_region = "downloads_actions"
                actions = state.current_download_actions()
                if str(payload) in actions:
                    state.download_action_index = actions.index(str(payload))
                state._downloads_action(str(payload))
        self._after_key()

    # ------------------------------------------------------------------- paint
    def paintEvent(self, event: Any) -> None:  # noqa: N802 - Qt API
        self._paint_count += 1
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        w, h = self.width(), self.height()
        self.state.set_viewport(w, h)
        painter.fillRect(0, 0, w, h, C(BLACK))
        t = time.monotonic() - self._started
        state = self.state
        self._hit_regions = []
        self._focus_rects = {}
        self._focus_rings = []
        self._keyboard_rects = {}
        self._playback_controls = {}
        self._info_overlay_rect = QRectF()

        if state.overlay == "screensaver":
            self._preview.update(visible=False)
            self._draw_screensaver(painter, QRectF(0, 0, w, h), t)
            state.register_focus_geometry(self._focus_rects)
            painter.end()
            return

        if state.overlay != "guide":
            self._draw_header(painter, w, h)
            self._draw_nav(painter, w, h)

        margin = max(18, int(w * 0.024))
        header_h = int(h * 0.085)
        nav_h = int(h * 0.06)
        footer_h = int(h * 0.062)
        top = max(10, int(h * 0.018)) if state.overlay == "guide" else header_h + nav_h + max(10, int(h * 0.018))
        bottom = h - footer_h - max(6, int(h * 0.008)) if state.overlay == "guide" else h - footer_h - max(8, int(h * 0.012))
        content = QRectF(margin, top, w - margin * 2, max(100, bottom - top))

        if state.overlay == "playback":
            full = QRectF(0, 0, w, h)
            self._draw_playback(painter, full, t)
            if state.info_overlay_open:
                self._draw_info_overlay(painter, full.adjusted(margin, header_h, -margin, -footer_h))
            self._draw_footer(painter, w, h)
            self._draw_notice(painter, w, h)
            state.register_focus_geometry(self._focus_rects)
            painter.end()
            self._sync_preview()
            return

        dispatch = {
            "home": self._draw_home,
            "live": self._draw_live,
            "movies": self._draw_movies,
            "series": self._draw_series,
            "ondemand": self._draw_ondemand,
            "downloads": self._draw_downloads,
            "search": self._draw_search,
            "youtube": self._draw_youtube,
            "stories": self._draw_stories,
            "news": self._draw_news,
            "myday": self._draw_myday,
            "vulnwatch": self._draw_vulnwatch,
            "settings": self._draw_settings,
            "screensavers": self._draw_screensavers,
        }
        drawer = dispatch.get(state.section, self._draw_live)
        if state.overlay != "detail":
            drawer(painter, content, t)
        if state.overlay is None:
            self._draw_section_cast_chip(painter, content)

        if state.overlay == "guide":
            self._draw_guide(painter, content)
        elif state.overlay == "keyboard":
            self._draw_keyboard(painter, content)
        elif state.overlay == "cast":
            self._draw_cast_dialog(painter, content)
        elif state.overlay == "remotes":
            self._draw_remotes(painter, content)
        elif state.overlay == "control_menu":
            self._draw_control_menu(painter, content)
        elif state.overlay == "remote_map":
            self._draw_remote_map(painter, content)
        elif state.overlay == "detail":
            self._draw_detail(painter, content, t)

        if state.info_overlay_open and (state.overlay == "guide" or state.section == "live"):
            self._draw_info_overlay(painter, content)

        self._draw_footer(painter, w, h)
        self._draw_notice(painter, w, h)
        state.register_focus_geometry(self._focus_rects)
        painter.end()
        self._sync_preview()

    def closeEvent(self, event: Any) -> None:  # noqa: N802 - Qt API
        self.stop_spotlight()
        try:
            self.state._leave_playback_saving()
        except Exception:
            pass
        self._playback_overlay.hide()
        self._preview.close()
        try:
            self.state.close_media_connection()
        except Exception:
            pass
        try:
            self.state.close_chromecast()
        except Exception:
            pass
        super().closeEvent(event)

    # ------------------------------------------------------------------ helpers
    def _font(self, px: float, *, bold: bool = False) -> QFont:
        font = QFont("DejaVu Sans")
        font.setPixelSize(max(9, int(round(px))))
        font.setBold(bold)
        return font

    def _text(
        self,
        p: QPainter,
        rect: QRectF,
        text: Any,
        font: QFont,
        color: str,
        *,
        align: int = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
        elide: bool = True,
    ) -> None:
        value = str(text or "")
        if not value:
            return
        p.setFont(font)
        p.setPen(QPen(C(color)))
        if elide and rect.width() > 0:
            metrics = QFontMetrics(font)
            value = metrics.elidedText(value, Qt.TextElideMode.ElideRight, max(4, int(rect.width())))
        p.drawText(rect, align, value)

    def _wrapped(
        self,
        p: QPainter,
        rect: QRectF,
        text: Any,
        font: QFont,
        color: str,
        *,
        align_h: int = int(Qt.AlignmentFlag.AlignLeft),
        align_v: int = int(Qt.AlignmentFlag.AlignTop),
    ) -> None:
        value = str(text or "")
        if not value:
            return
        p.setFont(font)
        p.setPen(QPen(C(color)))
        flags = align_h | align_v | int(Qt.TextFlag.TextWordWrap)
        p.drawText(rect, flags, value)

    def _panel(
        self,
        p: QPainter,
        rect: QRectF,
        *,
        fill: str = PANEL,
        border: str = BORDER,
        radius: float = 12.0,
        width: float = 1.2,
        alpha: int = 255,
    ) -> None:
        p.save()
        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)
        if fill and str(fill).lower() not in ("transparent", "none"):
            p.fillPath(path, C(fill, alpha))
        p.setBrush(Qt.BrushStyle.NoBrush)
        if border:
            p.setPen(QPen(C(border, alpha), width))
            p.drawPath(path)
        p.restore()

    def _pill(
        self,
        p: QPainter,
        rect: QRectF,
        text: str,
        font: QFont,
        *,
        fill: str = AMBER,
        fg: str = BLACK,
        border: str = "",
    ) -> None:
        self._panel(p, rect, fill=fill, border=border, radius=rect.height() / 2, width=1.0)
        self._text(p, rect, text, font, fg, align=int(Qt.AlignmentFlag.AlignCenter), elide=False)

    def _pill_auto(
        self,
        p: QPainter,
        x: float,
        y: float,
        height: float,
        text: str,
        font: QFont,
        *,
        fill: str = AMBER,
        fg: str = BLACK,
        border: str = "",
        padding: float = 26.0,
        max_width: Optional[float] = None,
    ) -> float:
        width = QFontMetrics(font).horizontalAdvance(text) + padding
        if max_width is not None:
            width = min(width, max_width)
        self._pill(p, QRectF(x, y, width, height), text, font, fill=fill, fg=fg, border=border)
        return width

    def _art_pixmap(self, path: str) -> Any:
        value = str(path or "")
        if not value or not os.path.isfile(value):
            return None
        cached = self._art_cache.get(value)
        if cached is not None:
            return cached
        pixmap = QPixmap(value)
        self._art_cache[value] = pixmap
        return pixmap

    def _image(self, p: QPainter, rect: QRectF, kind: str, radius: float = 10.0, path: str = "") -> None:
        pixmap = self._art_pixmap(path) if path else None
        if pixmap is None:
            pixmap = self._poster if kind == "poster" else self._backdrop
        p.save()
        path = QPainterPath()
        path.addRoundedRect(rect, radius, radius)
        p.setClipPath(path)
        if pixmap.isNull() or rect.width() <= 1 or rect.height() <= 1:
            p.fillRect(rect, C("#141414"))
            p.setPen(QPen(C("#262626")))
            for x in range(int(rect.left()), int(rect.right()), 24):
                p.drawLine(x, int(rect.top()), x + int(rect.height()), int(rect.bottom()))
        else:
            pw, ph = pixmap.width(), pixmap.height()
            target_ratio = rect.width() / rect.height()
            source_ratio = pw / ph
            if source_ratio > target_ratio:
                src_w = ph * target_ratio
                src = QRectF((pw - src_w) / 2, 0, src_w, ph)
            else:
                src_h = pw / target_ratio
                src = QRectF(0, (ph - src_h) / 2, pw, src_h)
            p.drawPixmap(rect, pixmap, src)
        p.restore()

    def _play_icon(self, p: QPainter, cx: float, cy: float, size: float, color: str = WHITE) -> None:
        poly = QPolygonF([QPointF(cx - size * 0.35, cy - size * 0.5), QPointF(cx + size * 0.55, cy), QPointF(cx - size * 0.35, cy + size * 0.5)])
        p.setBrush(QBrush(C(color)))
        p.setPen(QPen(Qt.PenStyle.NoPen))
        p.drawPolygon(poly)

    def _pause_icon(self, p: QPainter, cx: float, cy: float, size: float, color: str = WHITE) -> None:
        p.setBrush(QBrush(C(color)))
        p.setPen(QPen(Qt.PenStyle.NoPen))
        bar_w = max(2.0, size * 0.24)
        p.drawRoundedRect(QRectF(cx - size * 0.38, cy - size * 0.5, bar_w, size), 2, 2)
        p.drawRoundedRect(QRectF(cx + size * 0.38 - bar_w, cy - size * 0.5, bar_w, size), 2, 2)

    def _speaker_icon(self, p: QPainter, cx: float, cy: float, size: float, color: str, muted: bool = False) -> None:
        p.setPen(QPen(C(color), max(1.5, size * 0.08)))
        p.setBrush(QBrush(C(color)))
        poly = QPolygonF([
            QPointF(cx - size * 0.55, cy - size * 0.18), QPointF(cx - size * 0.28, cy - size * 0.18),
            QPointF(cx + size * 0.02, cy - size * 0.46), QPointF(cx + size * 0.02, cy + size * 0.46),
            QPointF(cx - size * 0.28, cy + size * 0.18), QPointF(cx - size * 0.55, cy + size * 0.18),
        ])
        p.drawPolygon(poly)
        p.setBrush(Qt.BrushStyle.NoBrush)
        if muted:
            p.drawLine(QPointF(cx + size * 0.28, cy - size * 0.28), QPointF(cx + size * 0.72, cy + size * 0.28))
            p.drawLine(QPointF(cx + size * 0.72, cy - size * 0.28), QPointF(cx + size * 0.28, cy + size * 0.28))
        else:
            for factor in (0.42, 0.78):
                p.drawArc(QRectF(cx - size * factor + size * 0.18, cy - size * factor, size * factor * 2, size * factor * 2), -55 * 16, 110 * 16)

    def _check_box(self, p: QPainter, rect: QRectF, checked: bool, *box_color: str) -> None:
        color = box_color[0] if box_color else AMBER
        fg = box_color[1] if len(box_color) > 1 else BLACK
        self._panel(p, rect, fill=color if checked else "transparent", border=color, radius=4, width=1.5)
        if checked:
            p.setPen(QPen(C(fg), max(1.8, rect.width() * 0.14), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(rect.left() + rect.width() * 0.2, rect.top() + rect.height() * 0.52), QPointF(rect.left() + rect.width() * 0.43, rect.top() + rect.height() * 0.75))
            p.drawLine(QPointF(rect.left() + rect.width() * 0.43, rect.top() + rect.height() * 0.75), QPointF(rect.left() + rect.width() * 0.82, rect.top() + rect.height() * 0.28))

    # ------------------------------------------------------------------ header/nav
    def _draw_header(self, p: QPainter, w: int, h: int) -> None:
        margin = max(18, int(w * 0.024))
        header_h = int(h * 0.085)
        logo_font = self._font(h * 0.047, bold=True)
        logo_rect = QRectF(margin, 0, w * 0.25, header_h)
        self._text(p, logo_rect, "MATTFLIX", logo_font, AMBER, elide=False)
        metrics = QFontMetrics(logo_font)
        brand_w = metrics.horizontalAdvance("MATTFLIX")
        sub_font = self._font(max(10, h * 0.018), bold=True)
        proto_label = "MIDNIGHT ELITE"
        proto_w = QFontMetrics(sub_font).horizontalAdvance(proto_label) + 24
        self._pill(p, QRectF(margin + brand_w + 12, header_h * 0.28, proto_w, header_h * 0.32), proto_label, sub_font, fill=AMBER, fg=BLACK)

        # Right-hand status cluster (positions computed before the subtitle).
        right = w - margin
        clock_font = self._font(h * 0.032, bold=True)
        clock_text = time.strftime("%H:%M")
        clock_rect = QRectF(right - h * 0.16, 0, h * 0.16, header_h)
        right = clock_rect.left() - 18
        eco_text = "ECO ON" if self.state.eco_mode else "ECO OFF"
        eco_w = h * 0.095
        eco_rect = QRectF(right - eco_w, header_h * 0.30, eco_w, header_h * 0.36)
        right = eco_rect.left() - 12
        account = getattr(self.state.youtube, "account_label", "GUEST MODE") if self.state.youtube is not None else "YOUTUBE OFF"
        account_text = str(account).upper()
        if len(account_text) > 17:
            account_text = account_text[:16]
        acc_w = min(w * 0.22, h * 0.28)
        acc_rect = QRectF(right - acc_w, header_h * 0.30, acc_w, header_h * 0.36)

        sub_left = margin + brand_w + 12 + proto_w + 14
        sub_rect = QRectF(sub_left, 0, max(0, acc_rect.left() - 12 - sub_left), header_h)
        if sub_rect.width() > 210:
            self._text(p, sub_rect, "Your entertainment, all in one place", self._font(max(10, h * 0.0165)), MUTED, elide=True)
        self._text(p, clock_rect, clock_text, clock_font, WHITE, align=int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter), elide=False)
        self._pill(p, eco_rect, eco_text, self._font(max(9, h * 0.0155), bold=True), fill="#1B1B1B" if self.state.eco_mode else AMBER_SOFT, fg=SAGE if self.state.eco_mode else AMBER, border=BORDER)
        self._pill(p, acc_rect, account_text, self._font(max(9, h * 0.015), bold=True), fill="#171717", fg=IVORY, border=BORDER)

    def _draw_nav(self, p: QPainter, w: int, h: int) -> None:
        margin = max(18, int(w * 0.024))
        nav_h = int(h * 0.06)
        y = int(h * 0.085)
        rect = QRectF(margin, y, w - margin * 2, nav_h)
        p.setPen(QPen(C("#222222"), 1))
        p.drawLine(int(rect.left()), int(rect.bottom()), int(rect.right()), int(rect.bottom()))
        display_names = {
            "live": "Live TV", "search": "Search", "movies": "Movies",
            "series": "Series", "ondemand": "On Demand",
            "downloads": "Downloads", "youtube": "YouTube",
            "stories": "Stories", "news": "News", "myday": "My Day",
            "vulnwatch": "VulnWatch", "settings": "Settings",
            "screensavers": "Screensavers",
        }
        labels = tuple((key, display_names.get(key, label.title())) for key, label in SECTIONS)
        cast_label = self.state.cast_button_label()
        all_labels = list(labels) + [("__cast__", cast_label)]
        gap = max(4, int(w * 0.006))
        usable = rect.width() - gap * (len(all_labels) - 1)
        # Proportional widths by label length, with safe minimums.
        weights = [max(4, len(label) * 0.82 + 1.3) for _key, label in all_labels]
        total_weight = sum(weights)
        widths = [usable * weight / total_weight for weight in weights]
        font = self._font(max(9, min(h * 0.0185, w * 0.0125)), bold=True)
        x = rect.left()
        self._nav_rects = []
        nav_region = self.state.focus_region == "nav"
        for index, ((section, label), cell_w) in enumerate(zip(labels, widths[:-1])):
            cell = QRectF(x, rect.top() + nav_h * 0.16, cell_w, nav_h * 0.64)
            tab_rect = QRectF(x, rect.top(), cell_w, nav_h)
            self._nav_rects.append((section, tab_rect))
            self._add_hit("nav", tab_rect, section)
            active = section == self.state.section
            focused = nav_region and int(self.state.nav_index) == index
            hovered = self._is_hover("nav", section)
            if active:
                self._panel(p, cell, fill=AMBER, border="", radius=cell.height() / 2, width=0)
                self._text(p, cell, label, font, BLACK, align=int(Qt.AlignmentFlag.AlignCenter), elide=True)
            elif focused:
                self._panel(p, cell, fill=AMBER_SOFT, border=AMBER, radius=cell.height() / 2, width=1.5)
                self._text(p, cell, label, font, AMBER, align=int(Qt.AlignmentFlag.AlignCenter), elide=True)
            else:
                if hovered:
                    self._panel(p, cell, fill=CARD_HOVER, border=AMBER, radius=cell.height() / 2, width=1)
                self._text(p, cell, label, font, WHITE if hovered else MUTED, align=int(Qt.AlignmentFlag.AlignCenter), elide=True)
            self._register_focus(f"nav:{section}", cell)
            if focused:
                self._draw_focus_ring(p, cell, f"nav:{section}", radius=cell.height() / 2)
            x += cell_w + gap
        # Global Cast slot after the section tabs; kept as its own hit kind so
        # section payload ordering stays unchanged.
        cast_w = widths[-1]
        cast_cell = QRectF(x, rect.top() + nav_h * 0.16, cast_w, nav_h * 0.64)
        cast_tab = QRectF(x, rect.top(), cast_w, nav_h)
        self._add_hit("cast_button", cast_tab)
        self._register_focus("nav:cast", cast_cell)
        cast_ring_index = len(SECTIONS)
        cast_focused = nav_region and int(self.state.nav_index) >= cast_ring_index
        cast_hovered = self._is_hover("cast_button")
        if self.state.cast_active:
            self._panel(p, cast_cell, fill=AMBER, border="", radius=cast_cell.height() / 2, width=0)
            self._text(p, cast_cell, cast_label, font, BLACK, align=int(Qt.AlignmentFlag.AlignCenter), elide=True)
        elif cast_focused or cast_hovered or self.state.overlay == "cast":
            self._panel(p, cast_cell, fill=AMBER_SOFT, border=AMBER, radius=cast_cell.height() / 2, width=1.5)
            self._text(p, cast_cell, cast_label, font, AMBER, align=int(Qt.AlignmentFlag.AlignCenter), elide=True)
        else:
            self._panel(p, cast_cell, fill="#171717", border=BORDER, radius=cast_cell.height() / 2, width=1.0)
            self._text(p, cast_cell, cast_label, font, IVORY, align=int(Qt.AlignmentFlag.AlignCenter), elide=True)
        if cast_focused or self.state.overlay == "cast":
            self._draw_focus_ring(p, cast_cell, "nav:cast", radius=cast_cell.height() / 2)

    def _draw_section_cast_chip(self, p: QPainter, content: QRectF) -> None:
        state = self.state
        if state.overlay is not None or state.section not in ("live", "movies", "series", "ondemand"):
            return
        pill_w = min(240.0, max(170.0, content.width() * 0.20))
        pill_h = 30.0
        rect = QRectF(content.right() - pill_w - 6, content.bottom() - pill_h - 6, pill_w, pill_h)
        self._add_hit("cast_section", rect)
        label = "CASTING · " + str(state.cast_session.get("device_name") or state.playback.get("cast_device") or "RECEIVER").upper() if state.cast_active else "CAST FROM THIS SCREEN"
        hovered = self._is_hover("cast_section")
        self._pill(
            p, rect, label, self._font(max(8.5, min(15.0, content.height() * 0.024)), bold=True),
            fill=AMBER if state.cast_active or hovered else "#171717",
            fg=BLACK if state.cast_active or hovered else AMBER,
            border=AMBER if state.cast_active else BORDER,
        )
        if state.focus_region == "cast_chip":
            self._draw_focus_ring(p, rect, "nav:cast_section", radius=rect.height() / 2)

    def _draw_footer(self, p: QPainter, w: int, h: int) -> None:
        footer_h = int(h * 0.062)
        y = h - footer_h
        p.fillRect(0, y, w, footer_h, C("#070707"))
        p.setPen(QPen(C(AMBER, 110), 1))
        p.drawLine(0, y, w, y)
        margin = max(18, int(w * 0.024))
        if self.state.overlay == "guide":
            hint = "CLICK CHANNEL OR PROGRAM · DOUBLE-CLICK WATCH · WHEEL SCROLL · BACK/HOME"
        else:
            hint = self.state.help_hints()
        font = self._font(max(9, h * 0.0165), bold=False)
        button_font = self._font(max(8, h * 0.0155), bold=True)
        button_h = max(22, footer_h - 16)
        button_y = y + (footer_h - button_h) / 2
        # Visible, clickable navigation controls: Back, Home and fullscreen exit.
        cursor_x = w - margin
        home_w = 64
        home_rect = QRectF(cursor_x - home_w, button_y, home_w, button_h)
        self._add_hit("home", home_rect)
        self._pill(p, home_rect, "HOME", button_font, fill=AMBER if self._is_hover("home") else "#171717", fg=BLACK if self._is_hover("home") else IVORY, border=BORDER)
        cursor_x = home_rect.left() - 6
        back_w = 60
        back_rect = QRectF(cursor_x - back_w, button_y, back_w, button_h)
        self._add_hit("back", back_rect)
        self._pill(p, back_rect, "BACK", button_font, fill=AMBER if self._is_hover("back") else "#171717", fg=BLACK if self._is_hover("back") else IVORY, border=BORDER)
        cursor_x = back_rect.left() - 6
        info_w = 68
        info_rect = QRectF(cursor_x - info_w, button_y, info_w, button_h)
        self._add_hit("info", info_rect)
        info_active = bool(getattr(self.state, "info_overlay_open", False))
        self._pill(p, info_rect, "INFO", button_font, fill=AMBER if (info_active or self._is_hover("info")) else "#171717", fg=BLACK if (info_active or self._is_hover("info")) else IVORY, border=BORDER)
        cursor_x = info_rect.left() - 6
        if self.isFullScreen():
            exit_w = 128
            exit_rect = QRectF(cursor_x - exit_w, button_y, exit_w, button_h)
            self._add_hit("exit_fullscreen", exit_rect)
            self._pill(p, exit_rect, "EXIT FULLSCREEN", button_font, fill=AMBER if self._is_hover("exit_fullscreen") else "#171717", fg=BLACK if self._is_hover("exit_fullscreen") else IVORY, border=BORDER)
            cursor_x = exit_rect.left() - 6
        rect = QRectF(margin, y, max(40, cursor_x - margin), footer_h)
        self._text(p, rect, hint, font, IVORY, elide=True)

    def _draw_notice(self, p: QPainter, w: int, h: int) -> None:
        notice = self.state.notice
        if not notice:
            return
        font = self._font(max(10, h * 0.018), bold=True)
        metrics = QFontMetrics(font)
        box_w = min(w - 60, max(220, metrics.horizontalAdvance(notice) + 34))
        header_h = int(h * 0.085)
        box = QRectF(w - max(18, int(w * 0.024)) - box_w, header_h + int(h * 0.018), box_w, max(30, int(h * 0.046)))
        self._panel(p, box, fill="#1C150A", border=AMBER, radius=8, width=1.2)
        self._text(p, box.adjusted(14, 0, -14, 0), notice, font, WHITE, align=int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), elide=True)

    def _draw_info_overlay(self, p: QPainter, area: QRectF) -> None:
        """Program information overlay; never covers the upper-right guide preview."""
        state = self.state
        try:
            info = state.info_overlay_data()
        except Exception:
            info = {}
        if not info:
            return
        guide = state.overlay == "guide"
        width = min(area.width() * (0.56 if guide else 0.62), 980)
        height = min(area.height() * (0.62 if guide else 0.70), 560)
        left = area.left() + (0 if guide else max(14, area.width() * 0.05))
        preview_rect = QRect()
        if guide:
            preview_rect = self._guide_preview_rect
        elif state.overlay == "playback":
            preview_rect = self._playback_preview_rect
        elif state.overlay is None and state.section == "live":
            preview_rect = self._live_preview_rect
        if not preview_rect.isEmpty():
            # Keep the real upper-right channel preview fully visible.
            width = min(width, max(280.0, preview_rect.left() - left - 12.0))
        top = area.top() + (area.height() - height) * 0.42
        panel = QRectF(left, top, width, height)
        self._info_overlay_rect = panel
        self._panel(p, panel, fill="#0D0D0F", border=AMBER, radius=14, width=1.6)
        pad = max(14.0, min(24.0, width * 0.028))
        inner = panel.adjusted(pad, pad * 0.8, -pad, -pad * 0.8)
        verified = str(info.get("verified") or "unavailable")
        badge_fg = "#0A0A0A" if verified == "verified" else ("#FFFFFF" if verified == "unavailable" else "#0A0A0A")
        badge_fill = AMBER if verified == "verified" else ("#3A3A3A" if verified == "unavailable" else ("#E4B35B" if verified == "estimated" else "#7A5A28"))
        header_font = self._font(max(10, height * 0.034), bold=True)
        self._text(p, QRectF(inner.left(), inner.top(), inner.width() * 0.55, 24), info.get("channel_label", ""), header_font, AMBER, elide=True)
        self._pill_auto(p, inner.right() - min(240, inner.width() * 0.42), inner.top(), 24, info.get("verified_label", "Unavailable"), self._font(max(8, height * 0.026), bold=True), fill=badge_fill, fg=badge_fg, border="", max_width=inner.width() * 0.40)
        live_status = str(info.get("live_status") or "UNKNOWN")
        status_rect = QRectF(inner.left(), inner.top() + 28, inner.width(), 22)
        status_text = live_status
        if verified == "pending":
            status_text = "LOADING SOURCE METADATA"
        elif verified == "unavailable":
            status_text = "PROGRAMMING UNAVAILABLE"
        self._text(p, status_rect, status_text, self._font(max(8, height * 0.028), bold=True), GLACIER if live_status in ("LIVE", "LIVE STREAM") else MUTED, elide=True)
        self._text(p, QRectF(inner.left(), status_rect.bottom() + 2, inner.width(), 30), info.get("title") or "Program information unavailable", self._font(max(14, height * 0.066), bold=True), WHITE, elide=True)
        y = status_rect.bottom() + 34
        art = str(info.get("artwork") or "")
        art_w = 0.0
        if art and QPixmap(str(art)).isNull() is False:
            art_w = min(112, inner.width() * 0.20)
            art_rect = QRectF(inner.left(), y, art_w, min(150, height * 0.30))
            pixmap = QPixmap(str(art)).scaled(int(art_rect.width()), int(art_rect.height()), Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
            p.save(); p.setClipRect(art_rect); p.drawPixmap(art_rect.toRect(), pixmap, QRect(0, 0, pixmap.width(), pixmap.height())); p.restore()
            self._panel(p, art_rect, fill="transparent", border=BORDER, radius=6, width=1)
        text_left = inner.left() + (art_w + 14 if art_w else 0)
        text_w = inner.right() - text_left
        desc_rect = QRectF(text_left, y, text_w, min(96, height * 0.20))
        self._wrapped(p, desc_rect, info.get("description") or "No description is available from this source.", self._font(max(9, height * 0.032)), "#D4D4D8")
        y = max(y + min(100, height * 0.21), desc_rect.bottom() + 2)
        timing = " · ".join(part for part in (info.get("time_range") or "Time unknown", info.get("elapsed_label") or "", info.get("remaining_label") or "") if part)
        detail_bits = []
        if info.get("genre"):
            detail_bits.append(str(info["genre"]))
        if info.get("rating"):
            detail_bits.append("Rated " + str(info["rating"]))
        if info.get("season") or info.get("episode"):
            detail_bits.append(f"S{int(info.get('season') or 0):02d} E{int(info.get('episode') or 0):02d}")
        upcoming = list(info.get("upcoming") or [])
        if upcoming:
            next_row = upcoming[0]
            next_time = time.strftime("%I:%M %p", time.localtime(float(next_row.get("start_ts") or 0))).lstrip("0")
            next_text = f"UP NEXT · {next_row.get('title', '')} · {next_time}"
        else:
            next_text = "UP NEXT · No upcoming program information"
        lines = [
            (timing, self._font(max(9, height * 0.031), bold=True), "#E4B35B"),
            (" · ".join(detail_bits) if detail_bits else "Genre, rating and episode information unavailable", self._font(max(8, height * 0.028)), "#A3A3A7"),
            (next_text, self._font(max(8, height * 0.027)), "#D4D4D8"),
            ("Source: " + str(info.get("source") or "Unavailable"), self._font(max(8, height * 0.026)), "#A3A3A7"),
            (str(info.get("freshness_label") or "Freshness unavailable") + " · I or INFO closes", self._font(max(8, height * 0.026)), "#A3A3A7"),
        ]
        if info.get("people"):
            lines.insert(3, (str(info["people"]), self._font(max(8, height * 0.025)), "#A3A3A7"))
        for text, font, color in lines:
            if y + 20 > inner.bottom():
                break
            self._text(p, QRectF(inner.left(), y, inner.width(), 22), text, font, color, elide=True)
            y += max(20, height * 0.047)

    # ------------------------------------------------------------- scene painter
    def _draw_scene(self, p: QPainter, rect: QRectF, scene: str, t: float) -> None:
        key = str(scene or "fireplace")
        if key in ("fireplace", "fireplace247", "mice", "bugs", "farm", "aviation_live", "capitol_live"):
            key = "fireplace"
        elif key in ("aquarium", "deepsea", "rainforest", "duckpond", "wildlife_live", "earth_from_space"):
            key = "aquarium"
        elif key in ("northern_lights", "winter", "space", "orbital_observatory", "mountain_retreat"):
            key = "northern_lights"
        elif key in ("rainy_night", "old_library", "city", "late_night_cafe", "midnight_express", "lighthouse", "zen_garden", "quiet_sanctuary", "ocean_sunset", "omaha_live", "cinema"):
            key = "rainy_night"
        p.save()
        p.setClipRect(rect)
        x, y, w, h = rect.x(), rect.y(), rect.width(), rect.height()
        if key == "fireplace":
            p.fillRect(rect, C("#040202"))
            glow = QRadialGradient(QPointF(x + w * 0.5, y + h * 0.82), max(w, h) * 0.62)
            glow.setColorAt(0.0, C("#D87A2A", 180))
            glow.setColorAt(0.45, C("#6B2E12", 105))
            glow.setColorAt(1.0, C(BLACK, 0))
            p.fillRect(rect, QBrush(glow))
            # Hearth silhouette.
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(C("#0A0504")))
            p.drawRect(QRectF(x, y + h * 0.80, w, h * 0.20))
            p.setBrush(QBrush(C("#17100A")))
            p.drawRoundedRect(QRectF(x + w * 0.23, y + h * 0.75, w * 0.54, h * 0.095), 5, 5)
            # Layered flame tongues.
            for layer, (color, scale) in enumerate((("#7A2D0C", 1.0), ("#D1691B", 0.72), ("#FFD37A", 0.40))):
                path = QPainterPath()
                base_y = y + h * 0.80
                width = w * 0.25 * scale
                height = h * 0.38 * scale
                sway = math.sin(t * 1.7 + layer * 0.9) * w * 0.014
                path.moveTo(x + w * 0.5 - width, base_y)
                path.cubicTo(
                    x + w * 0.5 - width * 0.5 + sway, base_y - height * 0.35,
                    x + w * 0.5 - width * 0.55, base_y - height * 0.65,
                    x + w * 0.5 + sway, base_y - height,
                )
                path.cubicTo(
                    x + w * 0.5 + width * 0.55, base_y - height * 0.58,
                    x + w * 0.5 + width * 0.55 + sway, base_y - height * 0.25,
                    x + w * 0.5 + width, base_y,
                )
                path.closeSubpath()
                p.fillPath(path, C(color, 190 if layer < 2 else 230))
            p.setPen(Qt.PenStyle.NoPen)
            for i in range(10):
                progress = (t * (0.15 + 0.06 * (i % 3)) + i * 0.37) % 1.0
                px = x + w * (0.42 + 0.16 * math.sin(i * 2.3 + t)) + w * 0.04 * math.sin(t * 2 + i)
                py = y + h * (0.76 - progress * 0.55)
                radius = max(1.0, h * 0.008 * (1 - progress))
                p.setBrush(QBrush(C("#FFB45C", int(220 * (1 - progress)))))
                p.drawEllipse(QPointF(px, py), radius, radius)
        elif key == "aquarium":
            p.fillRect(rect, C("#020706"))
            glow = QRadialGradient(QPointF(x + w * 0.5, y + h * 0.25), max(w, h) * 0.7)
            glow.setColorAt(0.0, C("#124A44", 110))
            glow.setColorAt(1.0, C(BLACK, 0))
            p.fillRect(rect, QBrush(glow))
            # Seaweed silhouettes.
            p.setPen(QPen(C("#1B4A32", 190), max(2.0, w * 0.006), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            for i in range(7):
                sx = x + w * (0.08 + i * 0.14)
                path = QPainterPath()
                path.moveTo(sx, y + h * 0.95)
                for step in range(1, 5):
                    px = sx + math.sin(t * 0.9 + i + step * 0.7) * w * 0.022
                    py = y + h * (0.95 - step * 0.11)
                    path.lineTo(px, py)
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawPath(path)
            # Fish as simple silhouettes.
            for i in range(6):
                color = (AMBER, GLACIER, SAGE, "#E8E8E8")[i % 4]
                direction = 1 if i % 2 == 0 else -1
                fx = x + ((t * (0.03 + 0.008 * i) * direction + i * 0.21) % 1.0) * w
                fy = y + h * (0.28 + 0.09 * (i % 4)) + math.sin(t * 1.1 + i) * h * 0.018
                size = h * (0.038 + 0.008 * (i % 3))
                p.setBrush(QBrush(C(color, 190)))
                p.setPen(Qt.PenStyle.NoPen)
                p.drawEllipse(QPointF(fx, fy), size, size * 0.48)
                tail = QPolygonF([
                    QPointF(fx - direction * size * 0.85, fy),
                    QPointF(fx - direction * size * 1.45, fy - size * 0.42),
                    QPointF(fx - direction * size * 1.45, fy + size * 0.42),
                ])
                p.drawPolygon(tail)
                p.setBrush(QBrush(C(BLACK)))
                p.drawEllipse(QPointF(fx + direction * size * 0.48, fy - size * 0.08), max(1.0, size * 0.10), max(1.0, size * 0.10))
            # Bubbles.
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(C(GLACIER, 105), max(1.0, w * 0.002)))
            for i in range(12):
                progress = (t * (0.10 + 0.03 * (i % 4)) + i * 0.19) % 1.0
                bx = x + w * (0.15 + 0.7 * ((i * 0.37) % 1.0)) + math.sin(t + i) * w * 0.01
                by = y + h * (0.95 - progress * 0.85)
                r = max(1.5, h * 0.012 * (0.6 + (i % 3) * 0.25))
                p.drawEllipse(QPointF(bx, by), r, r)
        elif key == "northern_lights":
            p.fillRect(rect, C(BLACK))
            for layer, (color, alpha) in enumerate(((SAGE, 80), (AMBER, 55), (IVORY, 35))):
                path = QPainterPath()
                base = y + h * (0.20 + layer * 0.07)
                path.moveTo(x, base)
                steps = 14
                for step in range(steps + 1):
                    px = x + w * step / steps
                    wave = math.sin(step * 0.55 + t * 0.45 + layer * 1.7) * h * (0.05 + layer * 0.015)
                    path.lineTo(px, base + wave)
                for step in range(steps, -1, -1):
                    px = x + w * step / steps
                    wave = math.sin(step * 0.45 + t * 0.35 + layer * 1.2) * h * 0.04
                    path.lineTo(px, base + h * 0.17 + wave)
                path.closeSubpath()
                p.fillPath(path, C(color, alpha))
            # Stars.
            p.setPen(Qt.PenStyle.NoPen)
            for i in range(28):
                sx = x + ((i * 0.371) % 1.0) * w
                sy = y + ((i * 0.173) % 0.55) * h
                twinkle = 0.5 + 0.5 * math.sin(t * 0.8 + i)
                p.setBrush(QBrush(C(WHITE, int(70 + 140 * twinkle))))
                p.drawEllipse(QPointF(sx, sy), 1.2, 1.2)
            # Dark horizon.
            poly = QPolygonF([QPointF(x, y + h), QPointF(x, y + h * 0.80), QPointF(x + w * 0.25, y + h * 0.74), QPointF(x + w * 0.52, y + h * 0.82), QPointF(x + w * 0.78, y + h * 0.72), QPointF(x + w, y + h * 0.80), QPointF(x + w, y + h)])
            p.setBrush(QBrush(C("#080A08")))
            p.drawPolygon(poly)
        elif key == "rainy_night":
            p.fillRect(rect, C("#030303"))
            # Warm window glow.
            window = QRectF(x + w * 0.16, y + h * 0.20, w * 0.24, h * 0.40)
            glow = QRadialGradient(QPointF(window.center()), max(w, h) * 0.45)
            glow.setColorAt(0.0, C("#B76A25", 90))
            glow.setColorAt(1.0, C(BLACK, 0))
            p.fillRect(rect, QBrush(glow))
            p.fillRect(window, C("#3A230F"))
            p.setPen(QPen(C(AMBER, 170), max(1.5, w * 0.003)))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(window)
            p.drawLine(int(window.center().x()), int(window.top()), int(window.center().x()), int(window.bottom()))
            p.drawLine(int(window.left()), int(window.center().y()), int(window.right()), int(window.center().y()))
            # Rain streaks.
            p.setPen(QPen(C(GLACIER, 75), max(1.0, w * 0.0018)))
            for i in range(42):
                rx = x + ((i * 0.177 + t * 0.045) % 1.0) * w
                ry = y + ((i * 0.291 + t * (0.35 + 0.04 * (i % 3))) % 1.0) * h
                length = h * (0.025 + 0.012 * (i % 3))
                p.drawLine(QPointF(rx, ry), QPointF(rx - length * 0.25, ry + length))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(C("#070707")))
            p.drawRect(QRectF(x, y + h * 0.86, w, h * 0.14))
        elif key == "black":
            p.fillRect(rect, C(BLACK))
        else:
            # Generic channel artwork: geometric Midnight pattern.
            p.fillRect(rect, C("#060606"))
            p.setPen(QPen(C("#1B1B1B"), max(1.0, w * 0.002)))
            step = max(16, int(w / 14))
            for gx in range(int(x), int(x + w), step):
                p.drawLine(gx, int(y), gx, int(y + h))
            for gy in range(int(y), int(y + h), step):
                p.drawLine(int(x), gy, int(x + w), gy)
            p.setPen(QPen(C(AMBER, 135), max(1.5, w * 0.004)))
            path = QPainterPath()
            for i in range(49):
                progress = i / 48
                px = x + w * progress
                py = y + h * (0.52 + 0.16 * math.sin(progress * math.tau * 2 + t * 0.8))
                if i == 0:
                    path.moveTo(px, py)
                else:
                    path.lineTo(px, py)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
            for i in range(5):
                px = x + w * ((0.12 + i * 0.19 + t * 0.008) % 1.0)
                py = y + h * (0.25 + 0.1 * math.sin(t * 0.7 + i))
                p.setBrush(QBrush(C(AMBER, 140)))
                p.setPen(Qt.PenStyle.NoPen)
                p.drawEllipse(QPointF(px, py), max(2.0, h * 0.009), max(2.0, h * 0.009))
        p.restore()

    def _channel_scene_key(self, channel_key: str) -> str:
        return channel_key or "cinema"

    # ---------------------------------------------------------------------- live
    def _draw_home(self, p: QPainter, content: QRectF, t: float) -> None:
        """Paint real catalog and playback shelves from the shared state."""
        shelves = self.state.home_shelves()
        title_h = max(34.0, content.height() * 0.075)
        self._text(p, QRectF(content.left() + 4, content.top(), content.width() - 8, title_h),
                   "Good evening" if 17 <= time.localtime().tm_hour < 23 else "Welcome to MattFlix",
                   self._font(max(20, content.height() * 0.047), bold=True), WHITE)
        self._text(p, QRectF(content.left() + 5, content.top() + title_h + 2, content.width() - 10, 22),
                   "Your cinema, channels and saved favorites", self._font(max(9, content.height() * 0.020)), MUTED)
        if not shelves:
            self._wrapped(p, content.adjusted(24, title_h + 30, -24, -20),
                          "Your Home shelves will appear when the local catalog or channel registry has content.",
                          self._font(max(13, content.height() * 0.030)), MUTED,
                          align_h=int(Qt.AlignmentFlag.AlignHCenter), align_v=int(Qt.AlignmentFlag.AlignVCenter))
            return
        body_top = content.top() + title_h + 34
        row_gap = max(5.0, content.height() * 0.009)
        row_h = max(68.0, (content.bottom() - body_top - row_gap * (len(shelves) - 1)) / len(shelves))
        flat_index = 0
        selected_index = self.state.focus_index("home")
        for shelf_index, (label, items) in enumerate(shelves):
            y = body_top + shelf_index * (row_h + row_gap)
            row = QRectF(content.left(), y, content.width(), row_h)
            self._text(p, QRectF(row.left() + 6, row.top(), row.width() - 12, 21), label,
                       self._font(max(10, row_h * 0.18), bold=True), AMBER)
            card_top = row.top() + 24
            card_h = row.height() - 27
            visible = min(5, len(items))
            if not items:
                self._text(p, QRectF(row.left() + 8, card_top, row.width() - 16, card_h),
                           "No titles yet", self._font(max(8, card_h * 0.19)), DIM)
            card_gap = max(7.0, content.width() * 0.008)
            card_w = (content.width() - card_gap * (visible - 1)) / max(1, visible)
            for card_index, item in enumerate(items[:visible]):
                card = QRectF(row.left() + card_index * (card_w + card_gap), card_top, card_w, card_h)
                current = flat_index == selected_index
                self._add_hit("poster", card, ("home", flat_index))
                self._panel(p, card, fill="#28282B" if current else "#19191C",
                            border=AMBER if current else "#29292C", radius=8, width=1.5 if current else 1.0)
                if current:
                    self._draw_focus_ring(p, card, f"content:home:{flat_index}", radius=8)
                artwork = str(item.extra.get("poster") or item.extra.get("backdrop") or "")
                art_w = min(card_h * 0.61, card.width() * 0.24)
                art_rect = QRectF(card.left() + 5, card.top() + 4, art_w, max(1, card.height() - 8))
                if artwork:
                    self._image(p, art_rect, "poster", radius=5, path=artwork)
                else:
                    self._panel(p, art_rect, fill="#111113", border="#3A3020", radius=5)
                    self._text(p, art_rect, item.title[:2].upper(), self._font(max(9, art_rect.height() * 0.28), bold=True), AMBER,
                               align=int(Qt.AlignmentFlag.AlignCenter), elide=False)
                text_x = art_rect.right() + 8
                text_w = max(24.0, card.right() - text_x - 8)
                title_area = QRectF(text_x, card.top() + 6, text_w, card_h * 0.54)
                self._wrapped(p, title_area, item.title,
                              self._font(max(9, card_h * 0.20), bold=True), WHITE)
                self._text(p, QRectF(text_x, card.top() + card_h * 0.58, text_w, card_h * 0.30),
                           item.subtitle or item.meta, self._font(max(7.5, card_h * 0.16)), MUTED)
                flat_index += 1
            for _item in items[visible:]:
                flat_index += 1

    def _draw_live(self, p: QPainter, content: QRectF, t: float) -> None:
        state = self.state
        items = state.channel_items()
        list_w = content.width() * 0.44
        gap = max(16, content.width() * 0.018)
        left = QRectF(content.left(), content.top(), list_w, content.height())
        right = QRectF(left.right() + gap, content.top(), content.width() - list_w - gap, content.height())

        self._panel(p, left, fill=PANEL, border=BORDER, radius=14)
        header_h = max(34, content.height() * 0.072)
        self._text(p, QRectF(left.left() + 18, left.top() + 4, left.width() - 36, header_h), "LIVE TELEVISION · CHANNEL SURF", self._font(max(11, content.height() * 0.026), bold=True), AMBER)
        p.setPen(QPen(C(BORDER), 1))
        p.drawLine(int(left.left() + 14), int(left.top() + header_h), int(left.right() - 14), int(left.top() + header_h))

        rows_top = left.top() + header_h + 6
        rows_bottom = left.bottom() - 8
        if not items:
            self._wrapped(p, left.adjusted(24, header_h + 24, -24, -24), "NO CHANNELS MATCH THIS FIND. PRESS / TO CLEAR SEARCH.", self._font(content.height() * 0.035, bold=True), MUTED, align_h=int(Qt.AlignmentFlag.AlignHCenter), align_v=int(Qt.AlignmentFlag.AlignVCenter))
            return
        row_h = max(42, int((rows_bottom - rows_top) / 9.2))
        visible = max(1, int((rows_bottom - rows_top) // row_h))
        focus = state.focus_index("live")
        start = max(0, min(focus - visible // 2, max(0, len(items) - visible)))
        row_font = self._font(max(12, row_h * 0.34), bold=True)
        meta_font = self._font(max(9, row_h * 0.23))
        num_font = self._font(max(11, row_h * 0.30), bold=True)
        for slot in range(visible):
            index = start + slot
            if index >= len(items):
                break
            item = items[index]
            selected = index == focus
            row = QRectF(left.left() + 8, rows_top + slot * row_h, left.width() - 16, row_h - 4)
            self._add_hit("live_row", row, index)
            self._register_focus(f"content:live:{index}", row)
            hovered = self._is_hover("live_row", index)
            if selected:
                self._panel(p, row, fill=AMBER, border="", radius=8, width=0)
                title_color, meta_color, num_color = BLACK, "#241A0A", BLACK
            else:
                if hovered:
                    self._panel(p, row, fill=CARD_HOVER, border=AMBER, radius=8, width=1)
                title_color, meta_color, num_color = WHITE, MUTED, AMBER
            if selected and state.focus_region == "content" and state.overlay is None:
                self._draw_focus_ring(p, row, f"content:live:{index}", radius=8)
            number = f"CH {item.number.zfill(2)}"
            num_rect = QRectF(row.left() + 12, row.top(), row.width() * 0.16, row.height())
            self._text(p, num_rect, number, num_font, num_color, elide=False)
            text_left = num_rect.right()
            self._text(p, QRectF(text_left, row.top() + row.height() * 0.12, row.width() * 0.56, row.height() * 0.45), item.title, row_font, title_color)
            self._text(p, QRectF(text_left, row.top() + row.height() * 0.55, row.width() * 0.65, row.height() * 0.35), item.meta, meta_font, meta_color)
            if item.id in state.favorites:
                self._pill(p, QRectF(row.right() - 48, row.top() + row.height() * 0.25, 38, row.height() * 0.46), "FAV", self._font(max(8, row_h * 0.2), bold=True), fill=BLACK if selected else AMBER, fg=AMBER if selected else BLACK)

        # Right preview panel.
        current = items[focus]
        key = str(current.extra.get("key") or "")
        raw = current.extra.get("raw") if isinstance(current.extra, dict) else {}
        self._panel(p, right, fill=PANEL, border=BORDER, radius=14)
        inner_pad = 14
        preview_w = right.width() - inner_pad * 2
        preview_h = min(preview_w * 9 / 16, right.height() * 0.44)
        preview = QRectF(right.left() + inner_pad, right.top() + inner_pad, preview_w, preview_h)
        self._live_preview_rect = preview.toRect()
        # The native preview surface covers this area with the real channel
        # engine.  This honest canvas is only visible before the surface maps.
        self._panel(p, preview, fill="#111113", border=BORDER, radius=10)
        self._text(p, QRectF(preview.left() + 16, preview.top(), preview.width() - 32, preview.height()), "TUNING SELECTED CHANNEL…", self._font(max(8, preview_h * 0.08), bold=True), MUTED, align=int(Qt.AlignmentFlag.AlignCenter), elide=True)
        self._pill(p, QRectF(preview.left() + 12, preview.top() + 12, max(72, right.width() * 0.20), 26), f"CH {str(current.number).zfill(2)}", self._font(max(9, preview_h * 0.10), bold=True), fill=AMBER, fg=BLACK)
        self._text(p, QRectF(preview.left() + 12, preview.bottom() - 32, preview.width() * 0.80, 22), "ACTUAL CHANNEL · SHARED ENGINE", self._font(max(8, preview_h * 0.075), bold=True), IVORY, elide=True)

        info_top = preview.bottom() + 18
        info_w = right.width() - inner_pad * 2
        self._text(p, QRectF(right.left() + inner_pad, info_top, info_w, 42), current.title, self._font(right.height() * 0.07, bold=True), WHITE)
        station = str(raw.get("station") or "")
        category = str(raw.get("category") or "original ascii")
        self._text(p, QRectF(right.left() + inner_pad, info_top + 44, info_w, 26), f"{current.subtitle}  |  {category.upper()}  |  {station}", self._font(max(10, right.height() * 0.028), bold=True), GLACIER)
        program, program_desc = state._channel_program(raw)
        now_rect = QRectF(right.left() + inner_pad, info_top + 84, info_w, 32)
        self._pill(p, QRectF(now_rect.left(), now_rect.top() + 4, 58, 24), "NOW", self._font(max(9, right.height() * 0.025), bold=True), fill=AMBER, fg=BLACK)
        self._text(p, QRectF(now_rect.left() + 68, now_rect.top(), info_w - 68, 32), program, self._font(max(11, right.height() * 0.031), bold=True), IVORY)
        desc_font = self._font(max(10, right.height() * 0.029))
        desc_rect = QRectF(right.left() + inner_pad, info_top + 122, info_w, max(48, right.height() * 0.17))
        self._wrapped(p, desc_rect, program_desc or current.description, desc_font, MUTED)
        chip_y = desc_rect.bottom() + 12
        chip_font = self._font(max(9, right.height() * 0.024), bold=True)
        chips = [("ENTER WATCH", AMBER, BLACK), ("F FAVORITE", "#171717", IVORY), ("G GUIDE", "#171717", IVORY), ("/ FIND", "#171717", IVORY)]
        cx = right.left() + inner_pad
        for text, bg, fg in chips:
            width = QFontMetrics(chip_font).horizontalAdvance(text) + 26
            if cx + width > right.right() - inner_pad:
                break
            self._pill(p, QRectF(cx, chip_y, width, 28), text, chip_font, fill=bg, fg=fg, border=BORDER if bg != AMBER else "")
            cx += width + 8

    # -------------------------------------------------------------------- movies
    def _draw_movies(self, p: QPainter, content: QRectF, t: float) -> None:
        self._draw_catalog_grid(p, content, "movies", "PERSONAL CINEMA · MOVIES", "MOVIES")

    def _draw_ondemand(self, p: QPainter, content: QRectF, t: float) -> None:
        self._draw_catalog_grid(p, content, "ondemand", "ON DEMAND · PERSONAL CINEMA", "TITLES")

    def _draw_catalog_grid(self, p: QPainter, content: QRectF, section: str, title: str, noun: str) -> None:
        state = self.state
        items = state.items_for_section(section)
        header_h = max(26, content.height() * 0.055)
        chips_h = max(30, content.height() * 0.062)
        query = state.library_query.strip()
        self._text(p, QRectF(content.left(), content.top(), content.width() * 0.56, header_h), f"{title}  ·  {len(items)} {noun}", self._font(content.height() * 0.031, bold=True), AMBER)
        if query:
            self._text(p, QRectF(content.left() + content.width() * 0.56, content.top(), content.width() * 0.44, header_h), f"SEARCH: {query.upper()}  /  CLEAR WITH /", self._font(max(9, content.height() * 0.022), bold=True), IVORY, align=int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter))
        # Filter chips, search chip and genre selector (mouse clickable).
        chip_font = self._font(max(8, content.height() * 0.022), bold=True)
        cx = content.left()
        chip_y = content.top() + header_h + 2
        chip_h = chips_h - 8
        bar_region = state.section == section and state.focus_region in ("filters", "search")
        focused_bar_key = state.current_filter_bar_key() if bar_region else ""
        for key, label in state.ondemand_filter_options():
            width = QFontMetrics(chip_font).horizontalAdvance(label) + 22
            rect = QRectF(cx, chip_y, width, chip_h)
            active = state.ondemand_filter == key
            focused = focused_bar_key == f"filter:{key}"
            self._add_hit("filter_chip", rect, key)
            self._register_focus(f"filter:{key}", rect)
            self._pill(p, rect, label, chip_font,
                       fill=AMBER if active else (AMBER_SOFT if focused else (CARD_HOVER if self._is_hover("filter_chip", key) else "#171717")),
                       fg=BLACK if active else (AMBER if focused else IVORY), border=AMBER if focused else ("" if active else BORDER))
            if focused:
                self._draw_focus_ring(p, rect, f"filter:{key}", radius=rect.height() / 2)
            cx += width + 6
        genre_label = state.ondemand_genre.title() if state.ondemand_genre else "ALL"
        genre_w = max(170.0, content.width() * 0.17)
        genre_rect = QRectF(content.right() - genre_w, chip_y, genre_w, chip_h)
        search_label = "SEARCH"
        search_w = min(
            QFontMetrics(chip_font).horizontalAdvance(search_label) + 22,
            max(56.0, genre_rect.left() - 6 - cx),
        )
        search_rect = QRectF(cx, chip_y, max(1.0, search_w), chip_h)
        search_focused = focused_bar_key == "search"
        self._add_hit("search_chip", search_rect)
        self._register_focus("search", search_rect)
        self._pill(p, search_rect, search_label, chip_font,
                   fill=AMBER if search_focused else (CARD_HOVER if self._is_hover("search_chip") else "#171717"),
                   fg=BLACK if search_focused else (IVORY if not state.library_query.strip() else AMBER),
                   border=AMBER if search_focused or state.library_query.strip() else BORDER)
        if search_focused:
            self._draw_focus_ring(p, search_rect, "search", radius=chip_h / 2)
        genre_focused = focused_bar_key == "genre"
        self._add_hit("genre_chip", genre_rect)
        self._register_focus("genre", genre_rect)
        self._pill(p, genre_rect, f"‹ GENRE · {genre_label.upper()} ›", chip_font,
                   fill=AMBER if genre_focused else "#171717", fg=BLACK if genre_focused else AMBER,
                   border=AMBER if genre_focused or state.ondemand_genre else BORDER)
        if genre_focused:
            self._draw_focus_ring(p, genre_rect, "genre", radius=chip_h / 2)
        if not items:
            self._panel(p, content.adjusted(0, header_h + chips_h + 6, 0, 0), fill=PANEL, border=BORDER, radius=14)
            self._wrapped(p, content.adjusted(40, header_h + chips_h + 50, -40, -50), f"NO {noun} MATCH THIS FILTER.\nPRESS B TO CHANGE FILTER · [ ] GENRE · S TO SEARCH.", self._font(content.height() * 0.045, bold=True), MUTED, align_h=int(Qt.AlignmentFlag.AlignHCenter), align_v=int(Qt.AlignmentFlag.AlignVCenter))
            return
        # Reserve a real action column and keep the synopsis inside its own
        # rectangle.  The old full-width paragraph could paint under the
        # Details button on long descriptions at 720p.
        detail_h = max(112, content.height() * 0.22)
        grid_top = content.top() + header_h + chips_h + 4
        grid_rect = QRectF(content.left(), grid_top, content.width(), content.height() - (header_h + chips_h) - detail_h - 16)
        cols = state.movie_columns()
        rows_visible = 2
        gap = max(10, content.width() * 0.013)
        cell_w = (grid_rect.width() - gap * (cols - 1)) / cols
        cell_h = (grid_rect.height() - gap) / rows_visible
        focus = state.focus_index(section)
        first_row = (focus // cols // rows_visible) * rows_visible
        title_font = self._font(max(10, cell_h * 0.082), bold=True)
        meta_font = self._font(max(8, cell_h * 0.062))
        for offset in range(cols * rows_visible):
            index = first_row * cols + offset
            if index >= len(items):
                break
            item = items[index]
            col = offset % cols
            row = offset // cols
            cell = QRectF(grid_rect.left() + col * (cell_w + gap), grid_rect.top() + row * (cell_h + gap), cell_w, cell_h)
            selected = index == focus
            poster_h = max(72.0, cell_h - max(42, cell_h * 0.25))
            poster_w = min(cell.width() * 0.76, poster_h * (2.0 / 3.0))
            poster = QRectF(cell.center().x() - poster_w / 2, cell.top(), poster_w, poster_h)
            self._add_hit("poster", poster, (section, index))
            self._image(p, poster, "poster", radius=9, path=str(item.extra.get("poster") or ""))
            if selected:
                self._panel(p, poster.adjusted(-2.5, -2.5, 2.5, 2.5), fill="transparent", border=AMBER, radius=10, width=3)
            elif self._is_hover("poster", (section, index)):
                self._panel(p, poster, fill="transparent", border=WHITE, radius=9, width=2)
            else:
                self._panel(p, poster, fill="transparent", border=BORDER, radius=9, width=1)
            self._register_focus(f"content:{section}:{index}", poster)
            if selected and state.focus_region == "content":
                self._draw_focus_ring(p, poster, f"content:{section}:{index}", radius=9)
            if item.duration:
                self._pill(p, QRectF(poster.right() - 58, poster.bottom() - 26, 50, 18), item.duration, self._font(max(7, cell_h * 0.055), bold=True), fill="#060606", fg=AMBER, border=BORDER)
            favorite = bool(item.extra.get("favorite")) or item.id in state.favorites
            if favorite:
                self._pill(p, QRectF(poster.left() + 6, poster.top() + 6, 36, 18), "FAV", self._font(max(7, cell_h * 0.052), bold=True), fill=AMBER, fg=BLACK)
            if item.extra.get("mylist"):
                self._pill(p, QRectF(poster.left() + 46, poster.top() + 6, 52, 18), "MY LIST", self._font(max(7, cell_h * 0.048), bold=True), fill="#171717", fg=AMBER, border=AMBER)
            progress = float(item.extra.get("progress") or 0.0)
            resume = float(item.extra.get("resume") or 0.0)
            if progress > 0.0:
                track = QRectF(poster.left() + 6, poster.bottom() - 9, max(10.0, poster.width() - 12), 4)
                p.fillRect(track, C("#262626"))
                p.fillRect(QRectF(track.left(), track.top(), max(3.0, track.width() * min(1.0, progress)), 4), C(AMBER))
            if resume > 0.0:
                self._pill(p, QRectF(poster.left() + 6, poster.bottom() - 30, 92, 18), f"RESUME {format_clock(resume)}", self._font(max(7, cell_h * 0.05), bold=True), fill="#060606", fg=IVORY, border=AMBER)
            self._text(p, QRectF(cell.left(), poster.bottom() + 4, cell.width(), cell_h * 0.095), item.title, title_font, AMBER if selected else WHITE)
            self._text(p, QRectF(cell.left(), poster.bottom() + 4 + cell_h * 0.095, cell.width(), cell_h * 0.075), item.subtitle, meta_font, MUTED)
        # Selected title detail strip (click to open the full detail page).
        current = items[focus]
        detail = QRectF(content.left(), content.bottom() - detail_h, content.width(), detail_h)
        self._add_hit("open_detail", detail)
        self._panel(p, detail, fill=PANEL, border=AMBER if self._is_hover("open_detail") else BORDER, radius=12)
        action_rect = QRectF(detail.right() - 188, detail.top() + 12, 170, 30)
        self._text(p, QRectF(detail.left() + 18, detail.top() + 8, detail.width() - 224, detail_h * 0.30), current.title, self._font(max(13, detail_h * 0.19), bold=True), WHITE)
        meta_line = f"{current.meta}  ·  {current.subtitle}"
        resume = float(current.extra.get("resume") or 0.0)
        if resume > 0.0:
            meta_line += f"  ·  RESUME {format_clock(resume)}"
        self._text(p, QRectF(detail.left() + 18, detail.top() + 8 + detail_h * 0.28, detail.width() - 36, detail_h * 0.20), meta_line, self._font(max(9, detail_h * 0.115), bold=True), AMBER)
        synopsis_rect = QRectF(detail.left() + 18, detail.top() + 8 + detail_h * 0.50, detail.width() - 220, max(24, detail_h * 0.42))
        p.save()
        p.setClipRect(synopsis_rect)
        self._wrapped(p, synopsis_rect, current.description, self._font(max(8.5, detail_h * 0.115)), MUTED)
        p.restore()
        self._add_hit("open_detail", action_rect)
        self._register_focus("catalog:open_detail", action_rect)
        self._pill(p, action_rect, "ENTER · DETAILS", chip_font, fill=AMBER, fg=BLACK)
        if state.focus_region == "detail" and self._is_hover("open_detail"):
            self._draw_focus_ring(p, action_rect, "catalog:open_detail", radius=action_rect.height() / 2)

    def _draw_search(self, p: QPainter, content: QRectF, t: float) -> None:
        state = self.state
        header_h = max(26, content.height() * 0.055)
        tabs_h = max(32, content.height() * 0.066)
        query = state.search_query.strip()
        title = f"UNIVERSAL SEARCH · {query.upper()}" if query else "UNIVERSAL SEARCH · PRESS S TO SEARCH"
        self._text(p, QRectF(content.left(), content.top(), content.width() * 0.58, header_h), title, self._font(content.height() * 0.029, bold=True), AMBER)
        self._text(p, QRectF(content.left() + content.width() * 0.58, content.top(), content.width() * 0.42, header_h), state.search_status_text(), self._font(max(7.5, content.height() * 0.019), bold=True), MUTED, align=int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter))
        chip_font = self._font(max(8, content.height() * 0.020), bold=True)
        cx = content.left()
        chip_y = content.top() + header_h + 2
        chip_h = tabs_h - 8
        for key, label in state.search_source_options():
            width = QFontMetrics(chip_font).horizontalAdvance(label) + 20
            rect = QRectF(cx, chip_y, width, chip_h)
            active = key == state.search_source
            focused = active and state.focus_region == "search_tabs"
            self._add_hit("search_source", rect, key)
            self._register_focus(f"search_source:{key}", rect)
            self._register_focus(f"search_tab:{key}", rect)
            self._pill(p, rect, label, chip_font,
                       fill=AMBER if active else (CARD_HOVER if self._is_hover("search_source", key) else "#171717"),
                       fg=BLACK if active else IVORY, border="" if active else BORDER)
            if focused:
                self._draw_focus_ring(p, rect, f"search_source:{key}", radius=rect.height() / 2)
            cx += width + 6
            if cx > content.right() - 30:
                break
        top = content.top() + header_h + tabs_h + 6
        gap = max(14, content.width() * 0.014)
        left_w = content.width() * 0.52
        left = QRectF(content.left(), top, left_w, content.bottom() - top)
        right = QRectF(left.right() + gap, top, content.width() - left_w - gap, content.bottom() - top)
        self._panel(p, left, fill=PANEL, border=BORDER, radius=14)
        self._panel(p, right, fill=PANEL, border=BORDER, radius=14)
        items = state.search_items()
        focus = state.focus_index("search") if items else 0
        rows_top = left.top() + 8
        if not items:
            message = "NO RESULTS YET.\nPRESS S TO SEARCH ALL SOURCES."
            if query:
                message = "NO RESULTS MATCH THIS SEARCH.\nPRESS S TO SEARCH AGAIN · LEFT/RIGHT SOURCE."
            if state.search_service is not None and state.search_service.loading:
                message = "LOCAL RESULTS READY.\nONLINE PROVIDERS ARE STILL SEARCHING..."
            self._wrapped(p, left.adjusted(20, 16, -20, -16), message, self._font(max(10, content.height() * 0.027), bold=True), MUTED, align_h=int(Qt.AlignmentFlag.AlignHCenter), align_v=int(Qt.AlignmentFlag.AlignVCenter))
        else:
            row_h = max(52.0, min(78.0, (left.height() - 16) / 5.4))
            visible = max(1, int((left.height() - 16) // row_h))
            start = max(0, min(focus - visible // 2, max(0, len(items) - visible)))
            for slot in range(visible):
                index = start + slot
                if index >= len(items):
                    break
                item = items[index]
                selected = index == focus
                row = QRectF(left.left() + 8, rows_top + slot * row_h, left.width() - 16, row_h - 5)
                self._add_hit("search_row", row, index)
                self._register_focus(f"content:search:{index}", row)
                self._register_focus(f"search_row:{index}", row)
                if selected:
                    self._panel(p, row, fill="#241B0D", border=AMBER, radius=8, width=1.5)
                elif self._is_hover("search_row", index):
                    self._panel(p, row, fill=CARD_HOVER, border=AMBER, radius=8, width=1)
                if selected and state.focus_region == "content":
                    self._draw_focus_ring(p, row, f"content:search:{index}", radius=8)
                thumb_w = row_h * 0.66
                thumb = QRectF(row.left() + 8, row.top() + 5, thumb_w, row.height() - 10)
                self._image(p, thumb, "poster", radius=5, path=str(item.extra.get("poster") or ""))
                self._panel(p, thumb, fill="transparent", border=BORDER, radius=5, width=1)
                text_left = thumb.right() + 10
                text_w = row.right() - text_left - 8
                self._pill(p, QRectF(row.right() - 64, row.top() + 5, 56, 17), item.badge, self._font(max(6.5, row_h * 0.15), bold=True), fill=AMBER if selected else "#171717", fg=BLACK if selected else AMBER, border="" if selected else BORDER)
                self._text(p, QRectF(text_left, row.top() + row.height() * 0.10, text_w - 66, row.height() * 0.34), item.title, self._font(max(10, row_h * 0.27), bold=True), AMBER if selected else WHITE)
                self._text(p, QRectF(text_left, row.top() + row.height() * 0.43, text_w, row.height() * 0.24), item.subtitle, self._font(max(8, row_h * 0.20)), IVORY if selected else MUTED)
                meta = item.meta
                if item.extra.get("downloaded"):
                    meta = "DOWNLOADED · " + meta
                self._text(p, QRectF(text_left, row.top() + row.height() * 0.69, text_w, row.height() * 0.22), meta, self._font(max(7, row_h * 0.17), bold=True), AMBER if selected else DIM)
        if not items:
            return
        current = items[focus]
        pad = 16
        inner = right.adjusted(pad, pad, -pad, -pad)
        result = current.extra.get("result")
        poster_w = min(inner.width() * 0.30, (right.height() - pad * 2) * 0.62)
        poster_h = min(poster_w * 1.5, right.height() * 0.46)
        poster_w = poster_h / 1.5 if poster_h > 0 else 80
        poster = QRectF(inner.left(), inner.top(), poster_w, poster_h)
        self._image(p, poster, "poster", radius=8, path=str(current.extra.get("poster") or ""))
        self._panel(p, poster, fill="transparent", border=AMBER, radius=8, width=1.2)
        text_left = poster.right() + 14
        text_w = max(80.0, inner.right() - text_left)
        title_rect = QRectF(text_left, inner.top(), text_w, max(48, right.height() * 0.13))
        self._wrapped(p, title_rect, current.title, self._font(max(14, right.height() * 0.043), bold=True), WHITE)
        self._text(p, QRectF(text_left, title_rect.bottom() + 2, text_w, 22), current.subtitle, self._font(max(9, right.height() * 0.025), bold=True), AMBER)
        self._text(p, QRectF(text_left, title_rect.bottom() + 24, text_w, 22), current.meta, self._font(max(8, right.height() * 0.021), bold=True), MUTED)
        desc_top = max(poster.bottom(), title_rect.bottom() + 50) + 10
        self._wrapped(p, QRectF(inner.left(), desc_top, inner.width(), max(40, inner.bottom() - desc_top - 30)), current.description, self._font(max(9, right.height() * 0.026)), IVORY)
        hint = f"SOURCE: {state.search_source_label()} · ENTER ACTIONS · ESC BACK"
        self._text(p, QRectF(inner.left(), inner.bottom() - 20, inner.width(), 18), hint, self._font(max(7.5, right.height() * 0.019), bold=True), DIM)

    def _draw_downloads(self, p: QPainter, content: QRectF, t: float) -> None:
        state = self.state
        manager = state.downloads
        tab = state.downloads_tab
        header_h = max(26, content.height() * 0.05)
        tabs_h = max(32, content.height() * 0.066)
        self._text(p, QRectF(content.left(), content.top(), content.width() * 0.62, header_h), f"SMART DOWNLOADS · {state.downloads_tab_label()}", self._font(content.height() * 0.031, bold=True), AMBER)
        if manager is None:
            self._text(p, QRectF(content.left() + content.width() * 0.62, content.top(), content.width() * 0.38, header_h), "UNAVAILABLE", self._font(max(9, content.height() * 0.022), bold=True), ALERT, align=int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter))
        else:
            mode_label = "AUTOMATIC" if manager.automatic_enabled else "APPROVAL ONLY"
            count = len(state.downloads_items())
            right_text = f"{count} ITEMS · MODE {mode_label}" if tab in ("discover", "recommended", "settings") else f"{count} ITEMS · MODE {mode_label}"
            self._text(p, QRectF(content.left() + content.width() * 0.62, content.top(), content.width() * 0.38, header_h), right_text, self._font(max(8.5, content.height() * 0.021), bold=True), MUTED, align=int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter))
        chip_font = self._font(max(8, content.height() * 0.021), bold=True)
        cx = content.left()
        chip_y = content.top() + header_h + 2
        chip_h = tabs_h - 8
        for key, label in SMART_DOWNLOAD_TABS:
            width = QFontMetrics(chip_font).horizontalAdvance(label) + 22
            rect = QRectF(cx, chip_y, width, chip_h)
            active = key == tab
            focused = active and state.focus_region == "downloads_tabs"
            self._add_hit("download_tab", rect, key)
            self._register_focus(f"download_tab:{key}", rect)
            self._pill(p, rect, label, chip_font,
                       fill=AMBER if active else (CARD_HOVER if self._is_hover("download_tab", key) else "#171717"),
                       fg=BLACK if active else IVORY, border="" if active else BORDER)
            if focused:
                self._draw_focus_ring(p, rect, f"download_tab:{key}", radius=rect.height() / 2)
            cx += width + 6
        list_top = content.top() + header_h + tabs_h + 6
        gap = max(14, content.width() * 0.014)
        left_w = content.width() * 0.54
        left = QRectF(content.left(), list_top, left_w, content.bottom() - list_top)
        right = QRectF(left.right() + gap, list_top, content.width() - left_w - gap, content.bottom() - list_top)
        self._panel(p, left, fill=PANEL, border=BORDER, radius=14)
        self._panel(p, right, fill=PANEL, border=BORDER, radius=14)
        items = state.downloads_items()
        focus = state.focus_index("downloads") if items else 0
        rows_top = left.top() + 8
        if not items:
            empty = {
                "discover": "NO DISCOVERY TITLES YET.\nPRESS R OR CLICK REFRESH DISCOVERY.",
                "recommended": "NO RECOMMENDATIONS YET.\nADD FAVORITES OR WATCH HISTORY, THEN PRESS R.",
                "queue": "DOWNLOAD QUEUE IS EMPTY.\nREQUEST A TITLE FROM RECOMMENDED OR DISCOVER.",
                "active": "NO ACTIVE DOWNLOADS.",
                "completed": "NO COMPLETED DOWNLOADS YET.",
                "failed": "NO FAILED DOWNLOADS.",
                "settings": "NO SETTINGS AVAILABLE.",
            }.get(tab, "NO ITEMS.")
            self._wrapped(p, left.adjusted(20, 16, -20, -16), empty, self._font(max(10, content.height() * 0.027), bold=True), MUTED, align_h=int(Qt.AlignmentFlag.AlignHCenter), align_v=int(Qt.AlignmentFlag.AlignVCenter))
        else:
            row_h = max(42.0, min(66.0, (left.height() - 16) / 6.0))
            visible = max(1, int((left.height() - 16) // row_h))
            start = max(0, min(focus - visible // 2, max(0, len(items) - visible)))
            for slot in range(visible):
                index = start + slot
                if index >= len(items):
                    break
                item = items[index]
                selected = index == focus
                row = QRectF(left.left() + 8, rows_top + slot * row_h, left.width() - 16, row_h - 5)
                self._add_hit("download_row", row, (tab, index))
                self._register_focus(f"download_row:{index}", row)
                if selected:
                    self._panel(p, row, fill=AMBER, border="", radius=8, width=0)
                elif self._is_hover("download_row", (tab, index)):
                    self._panel(p, row, fill=CARD_HOVER, border=AMBER, radius=8, width=1)
                if selected and state.focus_region == "downloads_rows":
                    self._draw_focus_ring(p, row, f"download_row:{index}", radius=8)
                fg = BLACK if selected else WHITE
                sub_fg = "#2B1F0C" if selected else MUTED
                meta_fg = "#2B1F0C" if selected else AMBER
                self._text(p, QRectF(row.left() + 12, row.top() + 4, row.width() - 24, row.height() * 0.40), item.title, self._font(max(10, row_h * 0.29), bold=True), fg)
                self._text(p, QRectF(row.left() + 12, row.top() + row.height() * 0.42, row.width() - 24, row.height() * 0.26), item.subtitle, self._font(max(8, row_h * 0.20)), sub_fg)
                self._text(p, QRectF(row.left() + 12, row.top() + row.height() * 0.68, row.width() - 24, row.height() * 0.24), item.meta, self._font(max(7.5, row_h * 0.18), bold=True), meta_fg)
                progress = item.extra.get("progress") if isinstance(item.extra, dict) else None
                if isinstance(progress, dict) and progress.get("status") in ("downloading", "paused"):
                    track = QRectF(row.left() + 12, row.bottom() - 7, max(20.0, row.width() - 24), 4)
                    p.fillRect(track, C("#262626" if not selected else "#5A4520"))
                    p.fillRect(QRectF(track.left(), track.top(), max(3.0, track.width() * clamp(float(progress.get("progress") or 0.0), 0.0, 1.0)), 4), C(AMBER if not selected else BLACK))
        # Right detail panel.
        pad = 16
        inner = right.adjusted(pad, pad, -pad, -pad)
        if not items:
            self._wrapped(p, inner, "SMART DOWNLOADS\nAPPROVAL-ONLY LOCAL IMPORTS · NO R510 WRITES · NO DRM BYPASS", self._font(max(10, content.height() * 0.026), bold=True), MUTED, align_h=int(Qt.AlignmentFlag.AlignHCenter), align_v=int(Qt.AlignmentFlag.AlignVCenter))
            if tab in ("discover", "recommended"):
                btn_font = self._font(max(8.5, content.height() * 0.020), bold=True)
                label = "REFRESH DISCOVERY"
                width = QFontMetrics(btn_font).horizontalAdvance(label) + 26
                rect = QRectF(inner.left(), right.bottom() - 48, width, max(26.0, min(34.0, content.height() * 0.045)))
                self._add_hit("download_action", rect, "refresh")
                self._register_focus("download_action:refresh", rect)
                self._pill(p, rect, label, btn_font, fill=AMBER, fg=BLACK)
                if state.focus_region == "downloads_actions":
                    self._draw_focus_ring(p, rect, "download_action:refresh", radius=rect.height() / 2)
            return
        current = items[focus]
        action_y = right.bottom() - 48
        top_box = QRectF(inner.left(), inner.top(), inner.width(), max(60.0, action_y - inner.top() - 8))
        self._text(p, QRectF(inner.left(), inner.top(), inner.width(), 34), current.title, self._font(max(15, content.height() * 0.045), bold=True), WHITE)
        self._text(p, QRectF(inner.left(), inner.top() + 34, inner.width(), 24), current.meta, self._font(max(8.5, content.height() * 0.020), bold=True), AMBER)
        desc_top = inner.top() + 60
        if current.subtitle:
            self._wrapped(p, QRectF(inner.left(), desc_top, inner.width(), min(54.0, content.height() * 0.09)), current.subtitle, self._font(max(10, content.height() * 0.026), bold=True), IVORY)
            desc_top += min(58.0, content.height() * 0.095)
        if tab == "settings" and manager is not None:
            self._wrapped(p, QRectF(inner.left(), desc_top, inner.width(), max(40.0, top_box.bottom() - desc_top)), current.description, self._font(max(9.5, content.height() * 0.024)), MUTED)
            note = "ENTER / CLICK TO CHANGE · AUTOMATIC MODE REQUIRES TWO CONFIRMS" if str(current.extra.get("setting_id")) != "staging" else "CONFIGURABLE WITH CATFLIX_DOWNLOAD_STAGING_DIR OR PRIVATE SETTINGS"
            self._text(p, QRectF(inner.left(), top_box.bottom() - 20, inner.width(), 18), note, self._font(max(8, content.height() * 0.018), bold=True), DIM)
            if str(current.extra.get("setting_id")) == "mode" and state._downloads_auto_confirm:
                self._pill(p, QRectF(inner.left(), top_box.bottom() - 48, min(260.0, inner.width()), 24), "CONFIRM OWNER APPROVAL · ENTER/CLICK", self._font(max(8, content.height() * 0.019), bold=True), fill=AMBER, fg=BLACK)
        elif current.kind == "download_task":
            task = current.extra.get("task")
            progress = current.extra.get("progress") or {}
            info_lines = [
                f"STATUS {current.subtitle}",
                f"QUALITY {task.quality.upper()} · SCHEDULE {task.schedule.upper()} · SOURCE {task.source}",
            ]
            if task.error:
                info_lines.append(f"ERROR {task.error}")
            if getattr(task, "sha256", ""):
                info_lines.append(f"SHA-256 {task.sha256[:24]}… · INTEGRITY {'VERIFIED' if task.verified else 'UNVERIFIED'}")
            body = "\n".join(info_lines)
            if current.description:
                body += "\n" + current.description
            self._wrapped(p, QRectF(inner.left(), desc_top, inner.width(), max(40.0, top_box.bottom() - desc_top - 30)), body, self._font(max(9, content.height() * 0.022)), MUTED)
            if progress:
                track = QRectF(inner.left(), top_box.bottom() - 22, inner.width(), 8)
                p.fillRect(track, C("#232323"))
                fraction = clamp(float(progress.get("progress") or 0.0), 0.0, 1.0)
                p.fillRect(QRectF(track.left(), track.top(), max(2.0, track.width() * fraction), 8), C(AMBER))
                eta_text = format_eta(progress.get("eta_seconds"))
                self._text(p, QRectF(inner.left(), top_box.bottom() - 14, inner.width(), 12), f"{format_bytes(progress.get('bytes_done', 0))} / {format_bytes(progress.get('size', 0))} · {progress.get('percent', 0):.0f}% · ETA {eta_text}", self._font(max(7.5, content.height() * 0.017), bold=True), MUTED)
        else:
            entry = current.extra.get("entry") if isinstance(current.extra, dict) else None
            if isinstance(entry, Mapping):
                detail = str(entry.get("overview") or current.description or "")
                if entry.get("genres"):
                    detail += "\nGENRES: " + ", ".join(str(g) for g in entry.get("genres") or ())
                if entry.get("cast"):
                    detail += "\nCAST: " + ", ".join(str(a) for a in (entry.get("cast") or ())[:4])
                if entry.get("directors"):
                    detail += "\nDIRECTOR: " + ", ".join(str(d) for d in entry.get("directors") or ())
                reason = str(entry.get("reason") or current.extra.get("reason") or "")
                if reason:
                    detail += f"\nWHY: {reason}"
                detail += f"\nSCOPE: {'IN LIBRARY' if entry.get('in_library') else 'OUTSIDE LIBRARY'} · SOURCE {str(entry.get('source') or 'DISCOVERY').upper()}"
            else:
                detail = current.description
            self._wrapped(p, QRectF(inner.left(), desc_top, inner.width(), max(40.0, top_box.bottom() - desc_top - 26)), detail, self._font(max(9.5, content.height() * 0.023)), MUTED)
            if manager is not None:
                profile = manager.cached_preference_profile()
                if profile:
                    parts = []
                    for label, key in (("GENRES", "genres"), ("ACTORS", "actors"), ("DIRECTORS", "directors")):
                        rows = profile.get(key) or []
                        if rows:
                            parts.append(f"{label}: " + ", ".join(name for name, _weight in rows[:3]))
                    if parts:
                        self._text(p, QRectF(inner.left(), top_box.bottom() - 20, inner.width(), 18), "PREFERENCES · " + " · ".join(parts), self._font(max(7.5, content.height() * 0.017), bold=True), DIM)
                sources = manager.authorized_sources()
                files = manager.authorized_files(current.title)
                self._text(p, QRectF(inner.left(), top_box.bottom() - 38, inner.width(), 18), f"AUTHORIZED SOURCES {len(sources)} · MATCHED FILES {len(files)}", self._font(max(7.5, content.height() * 0.017), bold=True), AMBER)
        # Clickable action chips.
        actions: List[Tuple[str, str]] = []
        if tab == "settings":
            rid = str(current.extra.get("setting_id") or "")
            if rid != "staging":
                label = "CONFIRM ENABLE" if (rid == "mode" and state._downloads_auto_confirm) else "CHANGE"
                actions.append(("primary", label))
        elif tab in ("discover", "recommended"):
            actions.append(("primary", "REQUEST DOWNLOAD"))
            actions.append(("refresh", "REFRESH DISCOVERY"))
        elif tab == "queue":
            actions.append(("primary", "APPROVE & DOWNLOAD"))
            actions.append(("cancel", "CANCEL"))
        elif tab == "active":
            task = current.extra.get("task")
            primary = "START" if getattr(task, "status", "") == "approved" else ("RESUME" if getattr(task, "status", "") == "paused" else "PAUSE")
            actions.append(("primary", primary))
            actions.append(("cancel", "CANCEL"))
        elif tab == "completed":
            actions.append(("primary", "VERIFY INTEGRITY"))
        elif tab == "failed":
            actions.append(("primary", "RETRY"))
            actions.append(("cancel", "CANCEL"))
        ax = inner.left()
        ay = action_y
        btn_font = self._font(max(8.5, content.height() * 0.020), bold=True)
        for action_index, (action_id, label) in enumerate(actions):
            width = QFontMetrics(btn_font).horizontalAdvance(label) + 26
            rect = QRectF(ax, ay, width, max(26.0, min(34.0, content.height() * 0.045)))
            if ax + width > inner.right():
                break
            self._add_hit("download_action", rect, action_id)
            self._register_focus(f"download_action:{action_id}", rect)
            focused = state.focus_region == "downloads_actions" and int(state.download_action_index) == action_index
            hovered = self._is_hover("download_action", action_id)
            self._pill(p, rect, label, btn_font,
                       fill=AMBER if (action_id == "primary" or hovered or focused) else "#171717",
                       fg=BLACK if (action_id == "primary" or hovered or focused) else IVORY,
                       border="" if (action_id == "primary" or focused) else BORDER)
            if focused:
                self._draw_focus_ring(p, rect, f"download_action:{action_id}", radius=rect.height() / 2)
            ax += width + 8

    def _draw_detail(self, p: QPainter, content: QRectF, t: float) -> None:
        state = self.state
        item = state.detail.get("item") if isinstance(state.detail, dict) else None
        if item is None:
            return
        info = item.extra.get("info") if isinstance(item.extra, dict) else {}
        poster_w = min(content.width() * 0.26, content.height() * 0.52)
        poster_h = min(content.height() * 0.82, poster_w * 1.5)
        poster_w = poster_h / 1.5
        poster = QRectF(content.left() + 16, content.top() + 16, poster_w, poster_h)
        self._panel(p, content, fill=PANEL, border=BORDER, radius=14)
        self._image(p, poster, "poster", radius=10, path=str(item.extra.get("poster") or ""))
        self._panel(p, poster, fill="transparent", border=AMBER, radius=10, width=1.5)
        right_left = poster.right() + 26
        text_w = max(100.0, content.right() - right_left - 20)
        title_rect = QRectF(right_left, content.top() + 16, text_w, max(52.0, content.height() * 0.125))
        self._wrapped(p, title_rect, item.title, self._font(max(17, content.height() * 0.045), bold=True), WHITE)
        series_line = str(info.get("series") or "")
        if series_line and item.kind == "episode":
            series_line = f"{series_line}  ·  S{int(info.get('season') or 0):02d}E{int(info.get('episode') or 0):02d}"
        meta_bits = [part for part in (
            series_line,
            str(info.get("year") or ""),
            f"★ {float(info.get('rating') or 0):.1f}" if float(info.get("rating") or 0) > 0 else "",
            item.duration,
            (", ".join(str(g).title() for g in (info.get("genres") or ()))) or "",
            str(info.get("resolution") or ""),
        ) if part]
        self._text(p, QRectF(right_left, title_rect.bottom() + 4, text_w, 26), "  ·  ".join(meta_bits), self._font(max(9, content.height() * 0.023), bold=True), AMBER)
        progress = float(item.extra.get("progress") or 0.0)
        resume = float(item.extra.get("resume") or 0.0)
        desc_top = title_rect.bottom() + 38
        if progress > 0.0:
            track = QRectF(right_left, desc_top, min(text_w, 520), 6)
            p.fillRect(track, C("#262626"))
            p.fillRect(QRectF(track.left(), track.top(), max(4.0, track.width() * min(1.0, progress)), 6), C(AMBER))
            progress_text = f"WATCHED {int(round(progress * 100))}%" + (f"  ·  RESUME {format_clock(resume)}" if resume > 0 else "  ·  FINISHED" if progress >= 0.98 else "")
            self._text(p, QRectF(right_left + min(text_w, 520) + 12, desc_top - 8, text_w - min(text_w, 520) - 12, 22), progress_text, self._font(max(8, content.height() * 0.021), bold=True), AMBER)
            desc_top += 22
        overview_rect = QRectF(right_left, desc_top, text_w, max(60.0, content.height() * 0.30))
        self._wrapped(p, overview_rect, item.description, self._font(max(10, content.height() * 0.028)), IVORY, align_h=int(Qt.AlignmentFlag.AlignLeft), align_v=int(Qt.AlignmentFlag.AlignTop))
        actions = state.detail_actions()
        if actions:
            two_rows = len(actions) > 4
            per_row = (len(actions) + 1) // 2 if two_rows else max(1, len(actions))
            action_h = max(32, content.height() * (0.062 if two_rows else 0.085))
            gap = 8 if two_rows else 12
            action_w = min(240.0, (text_w - gap * (per_row - 1)) / max(1, per_row))
            rows_total = 2 if two_rows else 1
            ay = content.bottom() - 34 - action_h * rows_total - (gap if two_rows else 0)
            focus = int(state.detail_action_index)
            for index, action in enumerate(actions):
                row_index, col_index = divmod(index, per_row)
                ax = right_left + col_index * (action_w + gap)
                rect = QRectF(ax, ay + row_index * (action_h + gap), action_w, action_h)
                self._add_hit("detail_action", rect, index)
                active = index == focus
                hover = self._is_hover("detail_action", index)
                self._pill(p, rect, action.get("label", ""), self._font(max(7.5, action_h * (0.34 if two_rows else 0.27)), bold=True),
                           fill=AMBER if active else (CARD_HOVER if hover else "#171717"),
                           fg=BLACK if active else IVORY, border="" if active else BORDER)
                self._register_focus(f"detail:{index}", rect)
                if active and state.focus_region == "detail":
                    self._draw_focus_ring(p, rect, f"detail:{index}", radius=rect.height() / 2)
        self._text(p, QRectF(right_left, content.bottom() - 26, text_w, 18), "ARROWS CHOOSE ACTION  ·  ENTER CONFIRM  ·  F FAVORITE  ·  ESC BACK", self._font(max(8, content.height() * 0.021), bold=True), MUTED)
        source_line = "READ-ONLY R510 LIBRARY" if str(info.get("metadata_status") or "") else "PERSONAL CINEMA"
        self._text(p, QRectF(poster.left(), poster.bottom() + 10, poster.width(), max(18.0, content.bottom() - poster.bottom() - 18)), source_line, self._font(max(8, content.height() * 0.020), bold=True), MUTED, align=int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop), elide=False)

    # -------------------------------------------------------------------- series
    def _draw_series(self, p: QPainter, content: QRectF, t: float) -> None:
        state = self.state
        rows = state.series_items()
        left_w = content.width() * 0.36
        gap = max(16, content.width() * 0.018)
        left = QRectF(content.left(), content.top(), left_w, content.height())
        right = QRectF(left.right() + gap, content.top(), content.width() - left_w - gap, content.height())
        self._panel(p, left, fill=PANEL, border=BORDER, radius=14)
        header_h = max(34, content.height() * 0.07)
        self._text(p, QRectF(left.left() + 16, left.top() + 4, left.width() - 32, header_h), "TV SERIES · PERSONAL CINEMA", self._font(max(11, content.height() * 0.03), bold=True), AMBER)
        p.setPen(QPen(C(BORDER), 1))
        p.drawLine(int(left.left() + 12), int(left.top() + header_h), int(left.right() - 12), int(left.top() + header_h))
        rows_top = left.top() + header_h + 6
        if not rows:
            self._wrapped(p, left.adjusted(20, header_h + 20, -20, -20), "NO SERIES MATCH THIS SEARCH.\nPRESS / TO SEARCH AGAIN.", self._font(content.height() * 0.032, bold=True), MUTED, align_h=int(Qt.AlignmentFlag.AlignHCenter), align_v=int(Qt.AlignmentFlag.AlignVCenter))
            return
        row_h = max(42, min(64, (left.height() - header_h - 12) / 4.5))
        visible = max(1, int((left.height() - header_h - 12) // row_h))
        focus = wrap_index(state.series_index, len(rows))
        start = max(0, min(focus - visible // 2, max(0, len(rows) - visible)))
        for slot in range(visible):
            index = start + slot
            if index >= len(rows):
                break
            item = rows[index]
            selected = index == focus
            row = QRectF(left.left() + 8, rows_top + slot * row_h, left.width() - 16, row_h - 5)
            self._add_hit("series_row", row, index)
            self._register_focus(f"content:series:{index}", row)
            if selected:
                self._panel(p, row, fill=AMBER, border="", radius=8, width=0)
            elif self._is_hover("series_row", index):
                self._panel(p, row, fill=CARD_HOVER, border=AMBER, radius=8, width=1)
            if selected and state.focus_region == "content" and state.series_focus == "series":
                self._draw_focus_ring(p, row, f"content:series:{index}", radius=8)
            self._text(p, QRectF(row.left() + 12, row.top() + row.height() * 0.12, row.width() * 0.76, row.height() * 0.46), item.title, self._font(max(11, row_h * 0.31), bold=True), BLACK if selected else WHITE)
            self._text(p, QRectF(row.left() + 12, row.top() + row.height() * 0.57, row.width() * 0.82, row.height() * 0.32), item.subtitle, self._font(max(9, row_h * 0.22)), "#2B1F0C" if selected else MUTED)
            if item.id in state.favorites:
                self._text(p, QRectF(row.right() - 40, row.top(), 32, row.height()), "FAV", self._font(max(8, row_h * 0.20), bold=True), BLACK if selected else AMBER, align=int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter), elide=False)

        # Right panel: series hero plus episode list.
        self._panel(p, right, fill=PANEL, border=BORDER, radius=14)
        current_series = rows[focus]
        hero_h = min(right.height() * 0.26, right.width() * 0.20)
        hero = QRectF(right.left() + 12, right.top() + 12, right.width() - 24, hero_h)
        self._image(p, hero, "backdrop", radius=10, path=str(current_series.extra.get("backdrop") or current_series.extra.get("poster") or ""))
        overlay_grad = QLinearGradient(QPointF(hero.left(), hero.top()), QPointF(hero.right(), hero.top()))
        overlay_grad.setColorAt(0.0, C(BLACK, 215))
        overlay_grad.setColorAt(0.7, C(BLACK, 80))
        overlay_grad.setColorAt(1.0, C(BLACK, 20))
        p.save()
        clip = QPainterPath()
        clip.addRoundedRect(hero, 10, 10)
        p.setClipPath(clip)
        p.fillRect(hero, QBrush(overlay_grad))
        p.restore()
        self._panel(p, hero, fill="transparent", border=BORDER, radius=10)
        self._text(p, QRectF(hero.left() + 18, hero.top() + 10, hero.width() * 0.68, hero_h * 0.42), current_series.title, self._font(max(14, hero_h * 0.20), bold=True), WHITE)
        self._text(p, QRectF(hero.left() + 18, hero.top() + 10 + hero_h * 0.40, hero.width() * 0.68, hero_h * 0.28), current_series.subtitle, self._font(max(9, hero_h * 0.115), bold=True), AMBER)
        self._text(p, QRectF(hero.left() + 18, hero.bottom() - hero_h * 0.26, hero.width() * 0.76, hero_h * 0.20), "UP/DOWN SERIES · [ ] SEASON · LEFT/RIGHT EPISODE · ENTER DETAILS", self._font(max(7, hero_h * 0.090), bold=True), IVORY)

        episodes = state.series_episode_items()
        seasons = state.series_season_numbers()
        season_top = hero.bottom() + 8
        season_h = max(24, right.height() * 0.050)
        sx = right.left() + 14
        season_font = self._font(max(8, season_h * 0.50), bold=True)
        for index, season in enumerate(seasons):
            label = f"SEASON {int(season)}"
            sw = QFontMetrics(season_font).horizontalAdvance(label) + 22
            srect = QRectF(sx, season_top, sw, season_h)
            selected_season = index == int(state.series_season_index)
            self._add_hit("season_tab", srect, index)
            self._pill(p, srect, label, season_font,
                       fill=AMBER if selected_season else "#171717", fg=BLACK if selected_season else IVORY,
                       border="" if selected_season else BORDER)
            sx += sw + 6
            if sx > right.right() - 70:
                break
        ep_top = season_top + season_h + 6
        ep_bottom = right.bottom() - 10
        self._text(p, QRectF(right.left() + 16, ep_top, right.width() - 32, 24), f"SEASON {state.selected_series_season()} · {len(episodes)} EPISODES", self._font(max(9, right.height() * 0.024), bold=True), AMBER)
        ep_list_top = ep_top + 26
        if not episodes:
            self._text(p, QRectF(right.left() + 16, ep_list_top, right.width() - 32, 40), "NO EPISODES AVAILABLE", self._font(max(10, right.height() * 0.028), bold=True), MUTED)
            return
        ep_focus = wrap_index(state.episode_index, len(episodes))
        ep_row_h = max(36, int((ep_bottom - ep_list_top) / 6.2))
        ep_visible = max(1, int((ep_bottom - ep_list_top) // ep_row_h))
        ep_start = max(0, min(ep_focus - ep_visible // 2, max(0, len(episodes) - ep_visible)))
        for slot in range(ep_visible):
            index = ep_start + slot
            if index >= len(episodes):
                break
            episode = episodes[index]
            selected = index == ep_focus
            row = QRectF(right.left() + 12, ep_list_top + slot * ep_row_h, right.width() - 24, ep_row_h - 4)
            self._add_hit("episode_row", row, index)
            self._register_focus(f"content:episode:{index}", row)
            if selected:
                self._panel(p, row, fill="#241B0D", border=AMBER, radius=7, width=1.5)
                p.fillRect(QRectF(row.left(), row.top() + 4, 4, row.height() - 8), C(AMBER))
            elif self._is_hover("episode_row", index):
                self._panel(p, row, fill=CARD_HOVER, border=WHITE, radius=7, width=1)
            if selected and state.focus_region == "content" and state.series_focus == "episodes":
                self._draw_focus_ring(p, row, f"content:episode:{index}", radius=7)
            title_color = AMBER if selected else WHITE
            row_title = str(episode.extra.get("episode_title") or episode.title)
            if episode.extra.get("favorite") or episode.id in state.favorites:
                row_title = "★ " + row_title
            resume = float(episode.extra.get("resume") or 0.0)
            if resume > 0.0:
                row_title += f"  ·  RESUME {format_clock(resume)}"
            self._text(p, QRectF(row.left() + 14, row.top(), row.width() * 0.74, row.height()), row_title, self._font(max(10, ep_row_h * 0.34), bold=selected), title_color)
            self._text(p, QRectF(row.left() + row.width() * 0.74, row.top(), row.width() * 0.24 - 10, row.height()), episode.duration, self._font(max(9, ep_row_h * 0.27), bold=True), AMBER if selected else MUTED, align=int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter), elide=False)
            progress = float(episode.extra.get("progress") or 0.0)
            if progress > 0.0:
                p.fillRect(QRectF(row.left() + 14, row.bottom() - 2, max(4.0, (row.width() - 28) * min(1.0, progress)), 2), C(AMBER))
        current_ep = episodes[ep_focus]
        desc_h = max(30, right.height() * 0.075)
        desc_text = f"{current_ep.title}  ·  {current_ep.meta}"
        overview = str(current_ep.description or "").strip()
        if overview and "No description is available" not in overview:
            desc_text = f"{overview[:120]}  ·  {current_ep.meta}"
        self._text(p, QRectF(right.left() + 16, right.bottom() - desc_h + 2, right.width() - 32, desc_h - 2), desc_text, self._font(max(8, right.height() * 0.023)), MUTED)

    # ------------------------------------------------------------------- youtube
    def _draw_youtube(self, p: QPainter, content: QRectF, t: float) -> None:
        state = self.state
        tabs_h = max(32, content.height() * 0.07)
        gap = max(4, content.width() * 0.005)
        usable = content.width() - gap * (len(YT_TABS) - 1)
        weights = [max(4.0, len(label) * 0.78 + 1.0) for _key, label in YT_TABS]
        total = sum(weights)
        widths = [usable * w / total for w in weights]
        font = self._font(max(9, tabs_h * 0.34), bold=True)
        x = content.left()
        for index, ((_key, label), cell_w) in enumerate(zip(YT_TABS, widths)):
            cell = QRectF(x, content.top(), cell_w, tabs_h * 0.78)
            focused_tab = index == state.yt_tab and state.focus_region == "filters"
            self._register_focus(f"youtube_tab:{index}", cell)
            self._pill(p, cell, label, font,
                       fill=AMBER if index == state.yt_tab else (AMBER_SOFT if focused_tab else "transparent"),
                       fg=BLACK if index == state.yt_tab else (AMBER if focused_tab else MUTED),
                       border=AMBER if focused_tab else "")
            if focused_tab:
                self._draw_focus_ring(p, cell, f"youtube_tab:{index}", radius=cell.height() / 2)
            x += cell_w + gap
        body_top = content.top() + tabs_h + 4
        body = QRectF(content.left(), body_top, content.width(), content.height() - tabs_h - 4)
        items = state.youtube_items()
        focus = state.focus_index("youtube")
        left_w = body.width() * 0.50
        gap_x = max(16, body.width() * 0.018)
        left = QRectF(body.left(), body.top(), left_w, body.height())
        right = QRectF(left.right() + gap_x, body.top(), body.width() - left_w - gap_x, body.height())
        self._panel(p, left, fill=PANEL, border=BORDER, radius=14)

        if not items:
            self._wrapped(p, left.adjusted(24, 24, -24, -24), "YOUTUBE IS EMPTY. PRESS / TO SEARCH.", self._font(body.height() * 0.04, bold=True), MUTED, align_h=int(Qt.AlignmentFlag.AlignHCenter), align_v=int(Qt.AlignmentFlag.AlignVCenter))
            return
        first = items[focus]
        if first.kind == "youtube_info":
            self._draw_youtube_prompt(p, left, first)
            self._add_hit("youtube_search_prompt", left)
        else:
            row_h = max(64, min(92, (left.height() - 16) / 5.2))
            visible = max(1, int((left.height() - 16) // row_h))
            start = max(0, min(focus - visible // 2, max(0, len(items) - visible)))
            title_font = self._font(max(11, row_h * 0.27), bold=True)
            sub_font = self._font(max(9, row_h * 0.21))
            meta_font = self._font(max(8, row_h * 0.18))
            for slot in range(visible):
                index = start + slot
                if index >= len(items):
                    break
                item = items[index]
                selected = index == focus
                row = QRectF(left.left() + 8, left.top() + 8 + slot * row_h, left.width() - 16, row_h - 5)
                self._add_hit("youtube_row", row, index)
                self._register_focus(f"content:youtube:{index}", row)
                if selected:
                    self._panel(p, row, fill="#241B0D", border=AMBER, radius=8, width=1.5)
                if selected and state.focus_region == "content":
                    self._draw_focus_ring(p, row, f"content:youtube:{index}", radius=8)
                thumb_w = row_h * 1.55
                thumb = QRectF(row.left() + 8, row.top() + 6, thumb_w, row.height() - 12)
                self._image(p, thumb, "thumb", radius=6)
                self._panel(p, thumb, fill="transparent", border=BORDER, radius=6, width=1)
                self._play_icon(p, thumb.center().x(), thumb.center().y(), min(thumb.width(), thumb.height()) * 0.36, IVORY)
                text_left = thumb.right() + 10
                text_w = row.right() - text_left - 8
                if item.live:
                    self._pill(p, QRectF(row.right() - 48, row.top() + 5, 40, 17), "LIVE", self._font(max(7, row_h * 0.16), bold=True), fill=LIVE, fg=WHITE)
                self._text(p, QRectF(text_left, row.top() + row.height() * 0.10, text_w - (50 if item.live else 0), row.height() * 0.34), item.title, title_font, AMBER if selected else WHITE)
                self._text(p, QRectF(text_left, row.top() + row.height() * 0.43, text_w, row.height() * 0.24), item.subtitle, sub_font, IVORY if selected else MUTED)
                meta_text = item.meta
                if item.extra.get("fixture"):
                    meta_text = (meta_text + " · SAMPLE").strip(" ·")
                self._text(p, QRectF(text_left, row.top() + row.height() * 0.69, text_w, row.height() * 0.22), meta_text, meta_font, AMBER if selected else DIM)

        # Detail panel.
        current = items[focus]
        self._panel(p, right, fill=PANEL, border=BORDER, radius=14)
        pad = 14
        inner_w = right.width() - pad * 2
        preview_h = min(inner_w * 9 / 16, right.height() * 0.40)
        preview = QRectF(right.left() + pad, right.top() + pad, inner_w, preview_h)
        if current.kind == "youtube_info":
            self._draw_youtube_prompt(p, QRectF(right.left() + pad, right.top() + pad, inner_w, right.height() - pad * 2), current, detail=True)
            return
        self._image(p, preview, "thumb", radius=10)
        # Soft dark gradient on the thumbnail.
        grad = QLinearGradient(QPointF(0, preview.top()), QPointF(0, preview.bottom()))
        grad.setColorAt(0.0, C(BLACK, 0))
        grad.setColorAt(0.65, C(BLACK, 40))
        grad.setColorAt(1.0, C(BLACK, 210))
        p.save()
        clip = QPainterPath()
        clip.addRoundedRect(preview, 10, 10)
        p.setClipPath(clip)
        p.fillRect(preview, QBrush(grad))
        p.restore()
        self._panel(p, preview, fill="transparent", border=BORDER, radius=10)
        self._play_icon(p, preview.center().x(), preview.center().y(), min(preview.width(), preview.height()) * 0.24, IVORY)
        if current.live:
            self._pill(p, QRectF(preview.left() + 12, preview.top() + 12, 58, 24), "LIVE", self._font(max(9, preview_h * 0.10), bold=True), fill=LIVE, fg=WHITE)
        else:
            self._pill(p, QRectF(preview.left() + 12, preview.top() + 12, max(64, right.width() * 0.20), 24), current.badge, self._font(max(8, preview_h * 0.09), bold=True), fill=AMBER, fg=BLACK)
        if current.duration:
            self._pill(p, QRectF(preview.right() - 68, preview.bottom() - 34, 58, 24), current.duration, self._font(max(9, preview_h * 0.09), bold=True), fill="#060606", fg=WHITE, border=BORDER)

        y = preview.bottom() + 12
        self._text(p, QRectF(right.left() + pad, y, inner_w, max(26, right.height() * 0.055)), current.title, self._font(max(13, right.height() * 0.044), bold=True), WHITE)
        y += max(30, right.height() * 0.06)
        self._text(p, QRectF(right.left() + pad, y, inner_w, 24), current.subtitle, self._font(max(10, right.height() * 0.031), bold=True), AMBER)
        y += 26
        self._text(p, QRectF(right.left() + pad, y, inner_w, 22), current.meta, self._font(max(9, right.height() * 0.026)), MUTED)
        y += 28
        desc_rect = QRectF(right.left() + pad, y, inner_w, max(50, right.height() * 0.22))
        self._wrapped(p, desc_rect, current.description, self._font(max(10, right.height() * 0.028)), IVORY)
        # Metadata / roadmap strip at bottom.
        bottom_box_h = max(56, right.height() * 0.18)
        box = QRectF(right.left() + pad, right.bottom() - pad - bottom_box_h, inner_w, bottom_box_h)
        self._panel(p, box, fill="#0A0A0A", border=BORDER, radius=8)
        tags = []
        if current.extra.get("fixture"):
            tags.append("SAMPLE DATA · FICTIONAL")
        if current.extra.get("published"):
            tags.append(f"PUBLISHED {current.extra['published']}")
        if current.extra.get("video_id"):
            tags.append(f"ID {current.extra['video_id']}")
        tags.append("ENTER: OFFICIAL PLAYER / MANAGED WINDOW")
        self._text(p, QRectF(box.left() + 12, box.top() + 6, box.width() - 24, box.height() * 0.36), "  ·  ".join(tags[:2]), self._font(max(8, right.height() * 0.023), bold=True), AMBER)
        self._text(p, QRectF(box.left() + 12, box.top() + box.height() * 0.40, box.width() - 24, box.height() * 0.24), "  ·  ".join(tags[2:]), self._font(max(8, right.height() * 0.022)), MUTED)
        self._text(p, QRectF(box.left() + 12, box.top() + box.height() * 0.67, box.width() - 24, box.height() * 0.24), f"ACCOUNT: {getattr(state.youtube, 'account_label', 'GUEST MODE')}  ·  EMBED → PHASE 5", self._font(max(8, right.height() * 0.022)), AMBER if current.extra.get("fixture") is False else MUTED)

    def _draw_youtube_prompt(self, p: QPainter, rect: QRectF, item: UIItem, *, detail: bool = False) -> None:
        pad = 26
        inner = rect.adjusted(pad, pad, -pad, -pad)
        self._panel(p, inner, fill="#0A0A0A", border=BORDER, radius=12)
        # On-screen keyboard motif.
        icon_w = min(inner.width() * 0.40, 190)
        icon_h = icon_w * 0.52
        icon_rect = QRectF(inner.center().x() - icon_w / 2, inner.top() + inner.height() * 0.10, icon_w, icon_h)
        self._panel(p, icon_rect, fill=CARD, border=AMBER, radius=10)
        key_size = max(8.0, icon_h * 0.17)
        for row in range(2):
            for col in range(5):
                kx = icon_rect.left() + icon_w * 0.10 + col * icon_w * 0.165
                ky = icon_rect.top() + icon_h * 0.18 + row * icon_h * 0.27
                p.fillRect(QRectF(kx, ky, key_size, key_size), C(AMBER if (row == 0 and col == 2) else "#3A3A3A"))
        self._text(p, QRectF(inner.left() + 14, icon_rect.bottom() + inner.height() * 0.05, inner.width() - 28, max(30, inner.height() * 0.13)), item.title, self._font(max(13, inner.height() * 0.09), bold=True), AMBER if not detail else WHITE, align=int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter))
        sub_top = icon_rect.bottom() + inner.height() * 0.20
        self._text(p, QRectF(inner.left() + 16, sub_top, inner.width() - 32, max(22, inner.height() * 0.08)), item.subtitle, self._font(max(9, inner.height() * 0.055), bold=True), IVORY, align=int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter))
        desc_top = sub_top + max(30, inner.height() * 0.10)
        self._wrapped(p, QRectF(inner.left() + 18, desc_top, inner.width() - 36, max(40, inner.bottom() - desc_top - 54)), item.description, self._font(max(9, inner.height() * 0.05)), MUTED, align_h=int(Qt.AlignmentFlag.AlignHCenter), align_v=int(Qt.AlignmentFlag.AlignTop))
        hint = "PRESS / TO OPEN THE REMOTE ON-SCREEN KEYBOARD"
        self._pill(p, QRectF(inner.left() + 18, inner.bottom() - 42, inner.width() - 36, 30), hint, self._font(max(8, inner.height() * 0.05), bold=True), fill=AMBER_SOFT, fg=AMBER, border=AMBER_SOFT)

    # ------------------------------------------------------------------- stories
    def _draw_stories(self, p: QPainter, content: QRectF, t: float) -> None:
        state = self.state
        items = state.story_items()
        focus = state.focus_index("stories")
        left_w = content.width() * 0.46
        gap = max(16, content.width() * 0.018)
        left = QRectF(content.left(), content.top(), left_w, content.height())
        right = QRectF(left.right() + gap, content.top(), content.width() - left_w - gap, content.height())
        self._panel(p, left, fill=PANEL, border=BORDER, radius=14)
        header_h = max(32, content.height() * 0.07)
        self._text(p, QRectF(left.left() + 16, left.top() + 4, left.width() - 32, header_h), "STORIES · ORIGINAL ASCII PROGRAMMING", self._font(max(11, content.height() * 0.03), bold=True), AMBER)
        p.setPen(QPen(C(BORDER), 1))
        p.drawLine(int(left.left() + 12), int(left.top() + header_h), int(left.right() - 12), int(left.top() + header_h))
        if not items:
            return
        row_h = max(48, min(72, (left.height() - header_h - 12) / 6.2))
        visible = max(1, int((left.height() - header_h - 12) // row_h))
        start = max(0, min(focus - visible // 2, max(0, len(items) - visible)))
        for slot in range(visible):
            index = start + slot
            if index >= len(items):
                break
            item = items[index]
            selected = index == focus
            row = QRectF(left.left() + 8, left.top() + header_h + 6 + slot * row_h, left.width() - 16, row_h - 5)
            self._add_hit("story_row", row, index)
            self._register_focus(f"content:stories:{index}", row)
            if selected:
                self._panel(p, row, fill=AMBER, border="", radius=8, width=0)
            if selected and state.focus_region == "content":
                self._draw_focus_ring(p, row, f"content:stories:{index}", radius=8)
            badge_font = self._font(max(7, row_h * 0.17), bold=True)
            badge_w = QFontMetrics(badge_font).horizontalAdvance(item.badge) + 18
            self._pill(p, QRectF(row.left() + 10, row.top() + 5, badge_w, 17), item.badge, badge_font, fill=BLACK if selected else "#171717", fg=AMBER if selected else IVORY, border="" if selected else BORDER)
            self._text(p, QRectF(row.left() + 10, row.top() + row.height() * 0.44, row.width() - 20, row.height() * 0.34), item.title, self._font(max(11, row_h * 0.30), bold=True), BLACK if selected else WHITE)
            self._text(p, QRectF(row.left() + 10, row.top() + row.height() * 0.76, row.width() - 20, row.height() * 0.21), item.subtitle, self._font(max(8, row_h * 0.19)), "#2B1F0C" if selected else MUTED)
        current = items[focus]
        self._panel(p, right, fill=PANEL, border=BORDER, radius=14)
        hero_h = min(right.height() * 0.42, right.width() * 0.56)
        hero = QRectF(right.left() + 12, right.top() + 12, right.width() - 24, hero_h)
        self._image(p, hero, "backdrop", radius=10)
        grad = QLinearGradient(QPointF(0, hero.top()), QPointF(0, hero.bottom()))
        grad.setColorAt(0.0, C(BLACK, 20))
        grad.setColorAt(1.0, C(BLACK, 220))
        p.save()
        clip = QPainterPath()
        clip.addRoundedRect(hero, 10, 10)
        p.setClipPath(clip)
        p.fillRect(hero, QBrush(grad))
        p.restore()
        self._panel(p, hero, fill="transparent", border=BORDER, radius=10)
        self._pill(p, QRectF(hero.left() + 12, hero.top() + 12, max(100, right.width() * 0.32), 24), current.badge, self._font(max(8, hero_h * 0.065), bold=True), fill=AMBER, fg=BLACK)
        self._text(p, QRectF(hero.left() + 16, hero.bottom() - hero_h * 0.36, hero.width() - 32, hero_h * 0.28), current.title, self._font(max(14, hero_h * 0.13), bold=True), WHITE)
        y = hero.bottom() + 14
        self._text(p, QRectF(right.left() + 16, y, right.width() - 32, 24), current.subtitle, self._font(max(10, right.height() * 0.029), bold=True), GLACIER)
        y += 30
        desc_h = max(48, min(right.bottom() - y - 120, right.height() * 0.24))
        self._wrapped(p, QRectF(right.left() + 16, y, right.width() - 32, desc_h), current.description, self._font(max(10, right.height() * 0.029)), IVORY)
        y += desc_h + 8
        self._text(p, QRectF(right.left() + 16, y, right.width() - 32, 22), current.meta, self._font(max(9, right.height() * 0.025), bold=True), AMBER)
        y += 26
        source = current.extra.get("source_note") if isinstance(current.extra, dict) else ""
        self._wrapped(p, QRectF(right.left() + 16, y, right.width() - 32, max(30, right.bottom() - y - 46)), f"SOURCE: {source or 'Original MattFlix ASCII story programming'}", self._font(max(8, right.height() * 0.022)), MUTED)
        pill_font = self._font(max(8, right.height() * 0.022), bold=True)
        self._pill_auto(p, right.left() + 16, right.bottom() - 36, 24, "F FAVORITE · ENTER WATCH", pill_font, fill="#171717", fg=IVORY, border=BORDER, max_width=right.width() - 32)

    # ---------------------------------------------------------------------- news
    def _draw_news(self, p: QPainter, content: QRectF, t: float) -> None:
        state = self.state
        items = state.news_items()
        focus = state.focus_index("news")
        left_w = content.width() * 0.52
        gap = max(16, content.width() * 0.018)
        left = QRectF(content.left(), content.top(), left_w, content.height())
        right = QRectF(left.right() + gap, content.top(), content.width() - left_w - gap, content.height())
        self._panel(p, left, fill=PANEL, border=BORDER, radius=14)
        snap_status = str(state.news_snapshot.get("status_text") or "OFFLINE") if isinstance(state.news_snapshot, dict) else "OFFLINE"
        header_h = max(32, content.height() * 0.07)
        self._text(p, QRectF(left.left() + 16, left.top() + 4, left.width() * 0.62, header_h), "NEWS · OFFLINE CACHE", self._font(max(11, content.height() * 0.03), bold=True), AMBER)
        self._text(p, QRectF(left.left() + left.width() * 0.55, left.top() + 4, left.width() * 0.43 - 16, header_h), snap_status[:38], self._font(max(8, content.height() * 0.024)), MUTED, align=int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter))
        p.setPen(QPen(C(BORDER), 1))
        p.drawLine(int(left.left() + 12), int(left.top() + header_h), int(left.right() - 12), int(left.top() + header_h))
        if not items:
            return
        rows_top = left.top() + header_h + 6
        row_h = max(48, min(74, (left.height() - header_h - 12) / 5.2))
        visible = max(1, int((left.height() - header_h - 12) // row_h))
        start = max(0, min(focus - visible // 2, max(0, len(items) - visible)))
        for slot in range(visible):
            index = start + slot
            if index >= len(items):
                break
            item = items[index]
            selected = index == focus
            row = QRectF(left.left() + 8, rows_top + slot * row_h, left.width() - 16, row_h - 5)
            self._add_hit("news_row", row, index)
            self._register_focus(f"content:news:{index}", row)
            if selected:
                self._panel(p, row, fill=AMBER, border="", radius=8, width=0)
            if selected and state.focus_region == "content":
                self._draw_focus_ring(p, row, f"content:news:{index}", radius=8)
            self._text(p, QRectF(row.left() + 10, row.top() + row.height() * 0.08, row.width() - 20, row.height() * 0.28), item.subtitle, self._font(max(8, row_h * 0.20), bold=True), "#2B1F0C" if selected else AMBER)
            self._text(p, QRectF(row.left() + 10, row.top() + row.height() * 0.35, row.width() - 20, row.height() * 0.42), item.title, self._font(max(10, row_h * 0.27), bold=True), BLACK if selected else WHITE)
            self._text(p, QRectF(row.left() + 10, row.top() + row.height() * 0.76, row.width() - 20, row.height() * 0.20), item.meta, self._font(max(8, row_h * 0.18)), "#2B1F0C" if selected else DIM)
        current = items[focus]
        self._panel(p, right, fill=PANEL, border=BORDER, radius=14)
        # Weather sample card.
        weather = state.weather if isinstance(state.weather, dict) else {}
        weather_h = min(right.height() * 0.31, right.width() * 0.30)
        box = QRectF(right.left() + 12, right.top() + 12, right.width() - 24, weather_h)
        self._panel(p, box, fill="#0A0A0A", border=BORDER, radius=10)
        current_w = weather.get("current") if isinstance(weather.get("current"), dict) else {}
        today_w = weather.get("today") if isinstance(weather.get("today"), dict) else {}
        self._pill(p, QRectF(box.left() + 12, box.top() + 10, 132, 22), "SAMPLE WEATHER", self._font(max(8, weather_h * 0.07), bold=True), fill=AMBER_SOFT, fg=AMBER, border=AMBER_SOFT)
        self._text(p, QRectF(box.left() + 154, box.top() + 8, box.width() - 166, 26), str(weather.get("zone_label") or "Example City, NE"), self._font(max(9, weather_h * 0.085), bold=True), IVORY)
        temp = current_w.get("temp_f")
        temp_text = f"{temp}°F" if temp is not None else "--°F"
        self._text(p, QRectF(box.left() + 14, box.top() + weather_h * 0.30, box.width() * 0.34, weather_h * 0.44), temp_text, self._font(max(22, weather_h * 0.38), bold=True), WHITE)
        cond = f"{current_w.get('conditions', 'No live data')}  ·  {current_w.get('wind', '')}".strip(" ·")
        self._text(p, QRectF(box.left() + box.width() * 0.38, box.top() + weather_h * 0.30, box.width() * 0.58, weather_h * 0.24), cond, self._font(max(9, weather_h * 0.10), bold=True), IVORY)
        forecast = f"HIGH {today_w.get('high_f', '--')}°F  LOW {today_w.get('low_f', '--')}°F  ·  {today_w.get('summary', 'Sample forecast')}"
        self._text(p, QRectF(box.left() + box.width() * 0.38, box.top() + weather_h * 0.55, box.width() * 0.58, weather_h * 0.22), forecast, self._font(max(8, weather_h * 0.088)), MUTED)
        self._text(p, QRectF(box.left() + 12, box.bottom() - weather_h * 0.18, box.width() - 24, weather_h * 0.14), "FICTIONAL SAMPLE WEATHER.JSON — NO LIVE FETCH IN PROTOTYPE", self._font(max(7, weather_h * 0.07)), DIM)
        y = box.bottom() + 14
        self._text(p, QRectF(right.left() + 16, y, right.width() - 32, 24), current.subtitle, self._font(max(9, right.height() * 0.027), bold=True), AMBER)
        y += 28
        self._wrapped(p, QRectF(right.left() + 16, y, right.width() - 32, max(30, right.height() * 0.11)), current.title, self._font(max(14, right.height() * 0.047), bold=True), WHITE)
        y += max(40, right.height() * 0.13)
        self._text(p, QRectF(right.left() + 16, y, right.width() - 32, 22), current.meta, self._font(max(9, right.height() * 0.025)), MUTED)
        y += 28
        self._wrapped(p, QRectF(right.left() + 16, y, right.width() - 32, max(40, right.bottom() - y - 16)), current.description or "No summary is available for this cached item.", self._font(max(10, right.height() * 0.029)), IVORY)

    # --------------------------------------------------------------------- myday
    def _draw_myday(self, p: QPainter, content: QRectF, t: float) -> None:
        state = self.state
        items = state.dashboard_items()
        focus = state.focus_index("myday")
        left_w = content.width() * 0.52
        gap = max(16, content.width() * 0.018)
        left = QRectF(content.left(), content.top(), left_w, content.height())
        right = QRectF(left.right() + gap, content.top(), content.width() - left_w - gap, content.height())
        self._panel(p, left, fill=PANEL, border=BORDER, radius=14)
        header_h = max(32, content.height() * 0.07)
        self._text(p, QRectF(left.left() + 16, left.top() + 4, left.width() - 32, header_h), "MY DAY · DAILY DASHBOARD", self._font(max(11, content.height() * 0.03), bold=True), AMBER)
        p.setPen(QPen(C(BORDER), 1))
        p.drawLine(int(left.left() + 12), int(left.top() + header_h), int(left.right() - 12), int(left.top() + header_h))
        if not items:
            return
        rows_top = left.top() + header_h + 6
        row_h = max(56, min(82, (left.height() - header_h - 12) / 4.2))
        visible = max(1, int((left.height() - header_h - 12) // row_h))
        start = max(0, min(focus - visible // 2, max(0, len(items) - visible)))
        for slot in range(visible):
            index = start + slot
            if index >= len(items):
                break
            item = items[index]
            selected = index == focus
            row = QRectF(left.left() + 8, rows_top + slot * row_h, left.width() - 16, row_h - 6)
            self._add_hit("myday_row", row, index)
            self._register_focus(f"content:myday:{index}", row)
            if selected:
                self._panel(p, row, fill="#241B0D", border=AMBER, radius=8, width=1.5)
            if selected and state.focus_region == "content":
                self._draw_focus_ring(p, row, f"content:myday:{index}", radius=8)
            task = item.extra.get("task", {}) if isinstance(item.extra, dict) else {}
            checked = bool(task.get("done", False))
            box_size = max(16.0, row.height() * 0.32)
            box_rect = QRectF(row.left() + 12, row.center().y() - box_size / 2, box_size, box_size)
            self._check_box(p, box_rect, checked, AMBER, BLACK)
            title = str(task.get("title") or item.title)
            title_color = MUTED if checked else (WHITE if not selected else WHITE)
            text_font = self._font(max(11, row_h * 0.29), bold=True)
            title_rect = QRectF(box_rect.right() + 12, row.top() + row.height() * 0.14, row.width() - box_size - 40, row.height() * 0.40)
            self._text(p, title_rect, title, text_font, title_color)
            if checked:
                p.setPen(QPen(C(MUTED), 1))
                p.drawLine(int(title_rect.left()), int(title_rect.center().y()), int(title_rect.right()), int(title_rect.center().y()))
            self._text(p, QRectF(box_rect.right() + 12, row.top() + row.height() * 0.56, row.width() - box_size - 40, row.height() * 0.26), item.subtitle, self._font(max(9, row_h * 0.21)), AMBER)
        current = items[focus]
        task = current.extra.get("task", {}) if isinstance(current.extra, dict) else {}
        self._panel(p, right, fill=PANEL, border=BORDER, radius=14)
        self._text(p, QRectF(right.left() + 16, right.top() + 12, right.width() - 32, 34), "TASK DETAIL", self._font(max(11, right.height() * 0.032), bold=True), AMBER)
        self._wrapped(p, QRectF(right.left() + 16, right.top() + 52, right.width() - 32, max(36, right.height() * 0.12)), str(task.get("title") or current.title), self._font(max(14, right.height() * 0.05), bold=True), WHITE)
        self._wrapped(p, QRectF(right.left() + 16, right.top() + 112, right.width() - 32, max(40, right.height() * 0.16)), str(task.get("detail") or current.description), self._font(max(10, right.height() * 0.03)), IVORY)
        facts = [
            ("DUE", str(task.get("due") or "TODAY")),
            ("PRIORITY", str(task.get("priority") or "normal").upper()),
            ("STATE", "DONE" if task.get("done") else "OPEN"),
        ]
        fy = right.top() + max(150, right.height() * 0.40)
        for label, value in facts:
            self._text(p, QRectF(right.left() + 16, fy, right.width() * 0.30, 28), label, self._font(max(9, right.height() * 0.026), bold=True), MUTED)
            self._text(p, QRectF(right.left() + 16 + right.width() * 0.30, fy, right.width() * 0.54, 28), value, self._font(max(10, right.height() * 0.030), bold=True), AMBER)
            fy += 32
        # Tomorrow panel.
        tomorrow = "  ·  ".join(state.tomorrow_items[:3]) if state.tomorrow_items else "No sample items"
        box = QRectF(right.left() + 14, right.bottom() - max(100, right.height() * 0.24), right.width() - 28, max(86, right.height() * 0.21))
        self._panel(p, box, fill="#0A0A0A", border=BORDER, radius=10)
        self._text(p, QRectF(box.left() + 12, box.top() + 8, box.width() - 24, 24), "TOMORROW", self._font(max(9, right.height() * 0.026), bold=True), AMBER)
        self._wrapped(p, QRectF(box.left() + 12, box.top() + 34, box.width() - 24, box.height() - 58), tomorrow, self._font(max(9, right.height() * 0.027)), IVORY)
        self._text(p, QRectF(box.left() + 12, box.bottom() - 22, box.width() - 24, 16), "SAMPLE DASHBOARD · PHASE 6 CONNECTS PRIVATE TASK STORE", self._font(max(7, right.height() * 0.019)), DIM)

    # ----------------------------------------------------------------- vulnwatch
    def _draw_vulnwatch(self, p: QPainter, content: QRectF, t: float) -> None:
        state = self.state
        items = state.vulnwatch_items()
        focus = state.focus_index("vulnwatch")
        panel = content.adjusted(content.width() * 0.06, 0, -content.width() * 0.06, 0)
        self._panel(p, panel, fill=PANEL, border=BORDER, radius=16)
        self._pill_auto(p, panel.left() + 22, panel.top() + 20, 26, "CH 00 · READ ONLY", self._font(max(9, panel.height() * 0.03), bold=True), fill=ALERT, fg=BLACK)
        self._text(p, QRectF(panel.left() + 22, panel.top() + 54, panel.width() - 44, panel.height() * 0.12), "VULNWATCH", self._font(max(26, panel.height() * 0.10), bold=True), WHITE)
        self._text(p, QRectF(panel.left() + 22, panel.top() + 54 + panel.height() * 0.10, panel.width() - 44, panel.height() * 0.05), "UNIFIED TELEVISION · READ-ONLY BROADCAST SURFACE", self._font(max(10, panel.height() * 0.03), bold=True), AMBER)
        rows_top = panel.top() + panel.height() * 0.28
        row_h = max(64, panel.height() * 0.17)
        if items:
            for index, item in enumerate(items[:3]):
                selected = index == focus
                row = QRectF(panel.left() + 20, rows_top + index * (row_h + 8), panel.width() - 40, row_h)
                self._add_hit("vulnwatch_row", row, index)
                self._register_focus(f"content:vulnwatch:{index}", row)
                self._panel(p, row, fill="#241B0D" if selected else "#0A0A0A", border=AMBER if selected else BORDER, radius=10, width=1.5 if selected else 1)
                if selected and state.focus_region == "content":
                    self._draw_focus_ring(p, row, f"content:vulnwatch:{index}", radius=10)
                badge_font = self._font(max(7.5, row_h * 0.16), bold=True)
                badge_w = QFontMetrics(badge_font).horizontalAdvance(item.badge) + 20
                self._pill(p, QRectF(row.left() + 12, row.top() + 10, badge_w, 20), item.badge, badge_font, fill=AMBER if selected else "#171717", fg=BLACK if selected else IVORY, border="" if selected else BORDER)
                self._text(p, QRectF(row.left() + 24 + badge_w, row.top() + 8, row.width() - badge_w - 38, row.height() * 0.34), item.title, self._font(max(11, row_h * 0.27), bold=True), WHITE)
                self._text(p, QRectF(row.left() + 12, row.top() + row.height() * 0.43, row.width() - 24, row.height() * 0.26), item.subtitle + "  ·  " + item.meta, self._font(max(9, row_h * 0.20), bold=True), AMBER)
                self._text(p, QRectF(row.left() + 12, row.top() + row.height() * 0.71, row.width() - 24, row.height() * 0.22), item.description, self._font(max(8, row_h * 0.18)), MUTED)
        self._text(p, QRectF(panel.left() + 22, panel.bottom() - 58, panel.width() - 44, 22), "NO REMOTE DASHBOARD, TMUX SESSION OR R510 SERVICE IS STARTED OR CHANGED BY THIS PROTOTYPE.", self._font(max(8, panel.height() * 0.024), bold=True), IVORY)
        self._text(p, QRectF(panel.left() + 22, panel.bottom() - 32, panel.width() - 44, 20), "UP/DOWN INFO · ENTER OPENS READ-ONLY SLATE · PHASE 6 EMBEDS EXISTING READ-ONLY FEED", self._font(max(8, panel.height() * 0.023)), AMBER)

    # ------------------------------------------------------------------- settings
    def _draw_settings(self, p: QPainter, content: QRectF, t: float) -> None:
        state = self.state
        rows = state.settings_rows()
        focus = wrap_index(state.setting_index, len(rows)) if rows else 0
        left_w = content.width() * 0.54
        gap = max(16, content.width() * 0.018)
        left = QRectF(content.left(), content.top(), left_w, content.height())
        right = QRectF(left.right() + gap, content.top(), content.width() - left_w - gap, content.height())
        self._panel(p, left, fill=PANEL, border=BORDER, radius=14)
        header_h = max(32, content.height() * 0.07)
        self._text(p, QRectF(left.left() + 16, left.top() + 4, left.width() - 32, header_h), "SETTINGS · REMOTE FIRST", self._font(max(11, content.height() * 0.03), bold=True), AMBER)
        p.setPen(QPen(C(BORDER), 1))
        p.drawLine(int(left.left() + 12), int(left.top() + header_h), int(left.right() - 12), int(left.top() + header_h))
        rows_top = left.top() + header_h + 8
        if rows:
            row_h = max(28, int((left.height() - header_h - 18) / len(rows)))
            for index, row in enumerate(rows):
                selected = index == focus
                cell = QRectF(left.left() + 8, rows_top + index * row_h, left.width() - 16, row_h - 4)
                self._add_hit("settings_row", cell, index)
                if selected:
                    self._panel(p, cell, fill=AMBER, border="", radius=8, width=0)
                elif self._is_hover("settings_row", index):
                    self._panel(p, cell, fill=CARD_HOVER, border=AMBER, radius=8, width=1.4)
                self._register_focus(f"settings:{index}", cell)
                if selected and state.focus_region == "settings":
                    self._draw_focus_ring(p, cell, f"settings:{index}", radius=8)
                label_font = self._font(max(9, min(row_h * 0.31, 19)), bold=True)
                self._text(p, QRectF(cell.left() + 12, cell.top(), cell.width() * 0.55 - 12, cell.height()), row["label"], label_font, BLACK if selected else WHITE)
                value_color = "#1F1608" if selected else AMBER
                value_font = self._font(max(8.5, min(row_h * 0.26, 16)), bold=True)
                self._text(p, QRectF(cell.left() + cell.width() * 0.55, cell.top(), cell.width() * 0.36, cell.height()), row["value"], value_font, value_color, align=int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter))
                if row["kind"] in ("action", "cycle"):
                    self._text(p, QRectF(cell.right() - 22, cell.top(), 16, cell.height()), ">" if row["kind"] == "action" else "‹›", self._font(max(9, row_h * 0.28), bold=True), BLACK if selected else MUTED, align=int(Qt.AlignmentFlag.AlignCenter), elide=False)
        current = rows[focus] if rows else None
        self._panel(p, right, fill=PANEL, border=BORDER, radius=14)
        if current:
            self._pill(p, QRectF(right.left() + 16, right.top() + 16, min(150, right.width() * 0.42), 24), "SETTING DETAIL", self._font(max(8, right.height() * 0.024), bold=True), fill=AMBER_SOFT, fg=AMBER, border=AMBER_SOFT)
            self._text(p, QRectF(right.left() + 16, right.top() + 48, right.width() - 32, 38), current["label"], self._font(max(14, right.height() * 0.05), bold=True), WHITE)
            self._text(p, QRectF(right.left() + 16, right.top() + 88, right.width() - 32, 28), current["value"], self._font(max(11, right.height() * 0.032), bold=True), AMBER)
            self._wrapped(p, QRectF(right.left() + 16, right.top() + 124, right.width() - 32, max(50, right.height() * 0.20)), current["description"], self._font(max(10, right.height() * 0.03)), IVORY)
        # Status box at bottom.
        box = QRectF(right.left() + 14, right.bottom() - max(150, right.height() * 0.34), right.width() - 28, max(130, right.height() * 0.31))
        self._panel(p, box, fill="#0A0A0A", border=BORDER, radius=10)
        self._text(p, QRectF(box.left() + 12, box.top() + 8, box.width() - 24, 22), "ENGINE STATUS · READ-ONLY", self._font(max(8, right.height() * 0.024), bold=True), AMBER)
        media_status = state.media_connection_status()
        lines = [
            "FRONTEND: PYQT6 FULLSCREEN · VECTOR PAINTED",
            "ENGINE: EXISTING PYTHON CHANNELS + CINEMA",
            "PLAYERS: " + " · ".join(f"{mode.upper()} {state._player_status(mode)}" for mode in ("mpv", "chromium", "vlc")),
            "REMOTES: SPOTLIGHT · G60S PRO · CARDPUTER",
            "MEDIA: " + str(media_status.get("label") or "NOT CONNECTED") + " · READ-ONLY SFTP · DEDICATED KEY",
        ]
        ly = box.top() + 32
        for line in lines:
            self._text(p, QRectF(box.left() + 12, ly, box.width() - 24, 20), line, self._font(max(7.5, right.height() * 0.021), bold=True), MUTED if "PLAYERS" not in line else IVORY)
            ly += max(20, right.height() * 0.038)

    # ---------------------------------------------------------------- screensaver panel
    def _draw_screensavers(self, p: QPainter, content: QRectF, t: float) -> None:
        state = self.state
        items = state.screensaver_items()
        focus = state.focus_index("screensavers")
        left_w = content.width() * 0.36
        gap = max(16, content.width() * 0.018)
        left = QRectF(content.left(), content.top(), left_w, content.height())
        right = QRectF(left.right() + gap, content.top(), content.width() - left_w - gap, content.height())
        self._panel(p, left, fill=PANEL, border=BORDER, radius=14)
        header_h = max(32, content.height() * 0.07)
        self._text(p, QRectF(left.left() + 16, left.top() + 4, left.width() - 32, header_h), "SCREENSAVERS · ECO SAFE", self._font(max(11, content.height() * 0.03), bold=True), AMBER)
        p.setPen(QPen(C(BORDER), 1))
        p.drawLine(int(left.left() + 12), int(left.top() + header_h), int(left.right() - 12), int(left.top() + header_h))
        row_h = max(54, int((left.height() - header_h - 18) / len(items)))
        for index, item in enumerate(items):
            selected = index == focus
            row = QRectF(left.left() + 8, left.top() + header_h + 8 + index * row_h, left.width() - 16, row_h - 5)
            self._add_hit("screensaver_row", row, index)
            self._register_focus(f"content:screensavers:{index}", row)
            if selected:
                self._panel(p, row, fill=AMBER, border="", radius=8, width=0)
            if selected and state.focus_region == "content":
                self._draw_focus_ring(p, row, f"content:screensavers:{index}", radius=8)
            self._text(p, QRectF(row.left() + 12, row.top() + row.height() * 0.18, row.width() - 24, row.height() * 0.44), item.title, self._font(max(11, row_h * 0.32), bold=True), BLACK if selected else WHITE)
            self._text(p, QRectF(row.left() + 12, row.top() + row.height() * 0.58, row.width() - 24, row.height() * 0.30), item.subtitle, self._font(max(8, row_h * 0.21)), "#2B1F0C" if selected else MUTED)
        self._panel(p, right, fill=PANEL, border=BORDER, radius=14)
        current = items[focus]
        scene = str(current.extra.get("scene") or "fireplace")
        preview = QRectF(right.left() + 14, right.top() + 14, right.width() - 28, min(right.height() * 0.64, (right.width() - 28) * 9 / 16))
        self._draw_scene(p, preview, scene, t)
        self._panel(p, preview, fill="transparent", border=BORDER, radius=10)
        self._pill_auto(p, preview.left() + 12, preview.top() + 12, 24, "LIVE VECTOR PREVIEW", self._font(max(8, preview.height() * 0.075), bold=True), fill="#060606", fg=AMBER, border=BORDER, max_width=preview.width() - 24)
        self._text(p, QRectF(right.left() + 18, preview.bottom() + 16, right.width() - 36, 36), current.title, self._font(max(16, right.height() * 0.06), bold=True), WHITE)
        self._wrapped(p, QRectF(right.left() + 18, preview.bottom() + 58, right.width() - 36, max(34, right.height() * 0.11)), current.description, self._font(max(10, right.height() * 0.03)), MUTED)
        self._pill_auto(p, right.left() + 18, right.bottom() - 44, 28, "ENTER START · LEFT/RIGHT SWITCH", self._font(max(8, right.height() * 0.024), bold=True), fill=AMBER_SOFT, fg=AMBER, border=AMBER_SOFT, max_width=right.width() - 36)

    # ------------------------------------------------------------- fullscreen overlays
    def _draw_screensaver(self, p: QPainter, rect: QRectF, t: float) -> None:
        state = self.state
        scene = state.screensaver_scene()
        keys = [key for key, _name, _desc in SCREENSAVER_SCENES]
        index = keys.index(scene) if scene in keys else 0
        paused = bool(state.screensaver.get("paused", False))
        anim_t = 0.0 if paused or scene == "black" else t
        self._draw_scene(p, rect, scene, anim_t)
        margin = max(20, int(rect.width() * 0.026))
        label = next((name for key, name, _desc in SCREENSAVER_SCENES if key == scene), "SCREENSAVER")
        self._pill(p, QRectF(margin, margin, max(210, rect.width() * 0.24), 34), f"MATTFLIX · {label}", self._font(max(11, rect.height() * 0.026), bold=True), fill="#080808", fg=AMBER, border=BORDER)
        if paused:
            self._pill(p, QRectF(rect.center().x() - 70, margin, 140, 34), "PAUSED", self._font(max(11, rect.height() * 0.026), bold=True), fill=AMBER, fg=BLACK)
        if state.eco_mode:
            eco_font = self._font(max(9, rect.height() * 0.022), bold=True)
            eco_w = QFontMetrics(eco_font).horizontalAdvance("ECO SCREENSAVER") + 28
            self._pill(p, QRectF(rect.right() - margin - eco_w, margin, eco_w, 34), "ECO SCREENSAVER", eco_font, fill="#080808", fg=SAGE, border=BORDER)
        hint = "ESC RETURN · LEFT/RIGHT SCENE · SPACE PAUSE · NO VIDEO DECODER"
        font = self._font(max(10, rect.height() * 0.026))
        metrics = QFontMetrics(font)
        box_w = min(rect.width() - margin * 2, metrics.horizontalAdvance(hint) + 40)
        footer = QRectF(rect.center().x() - box_w / 2, rect.bottom() - margin - 38, box_w, 38)
        self._panel(p, footer, fill="#080808", border=BORDER, radius=19)
        self._text(p, footer, hint, font, IVORY, align=int(Qt.AlignmentFlag.AlignCenter), elide=False)

    def _draw_guide(self, p: QPainter, content: QRectF) -> None:
        """Midnight Elite schedule view, backed by the production registries."""
        state = self.state
        p.fillRect(content, C("#0D0D0F"))
        outer = content.adjusted(content.width() * 0.018, 0, -content.width() * 0.018, 0)
        self._panel(p, outer, fill="#0D0D0F", border="", radius=16, width=0)
        pad = max(12, outer.width() * 0.014)
        header_h = max(42, outer.height() * 0.075)
        title_font = self._font(max(15, outer.height() * 0.034), bold=True)
        self._text(p, QRectF(outer.left() + pad, outer.top() + 4, 155, header_h - 5), "Guide", title_font, "#E4B35B")
        filter_w = min(300, outer.width() * 0.28)
        filter_rect = QRectF(outer.right() - filter_w - pad, outer.top() + 5, filter_w, header_h - 10)
        self._add_hit("guide_filter", filter_rect)
        filter_fill = "#3A2A12" if state.guide_focus_zone == "filter" else ("#2A2A2E" if self._is_hover("guide_filter") else "#19191C")
        self._pill(p, filter_rect, f"‹  {state.guide_category_label().title()}  ›", self._font(max(10, outer.height() * 0.024), bold=True), fill=filter_fill, fg="#E4B35B", border=AMBER if state.guide_focus_zone == "filter" else "")
        self._register_focus("guide:filter", filter_rect)
        if state.guide_focus_zone == "filter":
            self._draw_focus_ring(p, filter_rect, "guide:filter", radius=filter_rect.height() / 2)
        fixture_label = str(getattr(state, "guide_screenshot_fixture", "") or "")
        if fixture_label:
            self._pill(p, QRectF(outer.left() + pad + 150, outer.top() + 7, min(outer.width() * 0.45, 380), header_h - 14), fixture_label, self._font(max(8, outer.height() * 0.018), bold=True), fill="#19191C", fg="#E4B35B", border="")

        rows = state.guide_rows()
        focus = wrap_index(state.guide_index, len(rows)) if rows else 0
        left_w = outer.width() * 0.605
        gap = max(10, pad * 0.7)
        grid = QRectF(outer.left() + pad, outer.top() + header_h, left_w - pad * 0.4, outer.height() - header_h - pad)
        info = QRectF(grid.right() + gap, grid.top(), outer.right() - pad - (grid.right() + gap), grid.height())
        self._panel(p, grid, fill="#19191C", border="", radius=12, width=0)
        self._panel(p, info, fill="#19191C", border="", radius=12, width=0)
        if not rows:
            self._text(p, grid.adjusted(18, 18, -18, -18), "No channels in this filter", self._font(16, bold=True), "#A3A3A7")
            return

        # At 1280 pixels the guide shows two hours; larger screens reveal
        # additional schedule without shrinking typography.
        now = time.time()
        timeline_start = math.floor(now / 1800.0) * 1800.0 + float(state.guide_time_offset) * 3600.0
        # Reserve enough width per program block for a readable title. A
        # fourth hour at 1080p class widths made every block look abbreviated.
        timeline_hours = 2 if self.width() < 1600 else 3
        timeline_end = timeline_start + timeline_hours * 3600.0
        channel_w = max(176, min(276, grid.width() * 0.36))
        time_left = grid.left() + channel_w
        time_w = grid.right() - time_left - 10
        header_y = grid.top() + 7
        head_h = max(30, grid.height() * 0.07)
        # The current-time marker has its own vertical rule and top pointer.
        # Keep the first tick label clear on compact and expanded timelines.
        self._text(p, QRectF(grid.left() + 12, header_y, channel_w - 24, head_h), "CHANNEL", self._font(max(8, head_h * 0.31), bold=True), "#A3A3A7")
        schedule = state.guide_schedule(timeline_start, slot_count=timeline_hours * 2)
        for tick in range(timeline_hours * 2 + 1):
            x = time_left + time_w * tick / (timeline_hours * 2)
            stamp = time.strftime("%I:%M", time.localtime(timeline_start + tick * 1800)).lstrip("0")
            self._text(p, QRectF(x - 34, header_y, 68, head_h), stamp, self._font(max(9, head_h * 0.31), bold=True), "#C7C7CC", align=int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter))
        body_top = header_y + head_h + 2
        body_height = grid.bottom() - body_top - 8
        # Keep a consistent row height.  A sparse category must never stretch
        # its few programming rows to fill the whole guide body.
        _target_row_h, visible, row_h = guide_layout_metrics(len(rows), body_height, self.height())
        first = max(0, min(focus - visible // 2, max(0, len(rows) - visible)))
        for slot in range(visible):
            idx = first + slot
            item = rows[idx]
            selected = idx == focus
            y = body_top + slot * row_h
            row_rect = QRectF(grid.left() + 6, y + 1, grid.width() - 12, max(1, row_h - 3))
            self._add_hit("guide_row", row_rect, idx)
            hovered = self._is_hover("guide_row", idx) or self._is_hover("guide_program", (idx, None))
            self._register_focus(f"guide:row:{idx}", row_rect)
            if selected:
                self._panel(p, row_rect, fill="#2B2114", border="#E4B35B", radius=7, width=1.4)
                p.fillRect(QRectF(row_rect.left(), row_rect.top() + 5, 4, row_rect.height() - 10), C("#E4B35B"))
            elif hovered:
                self._panel(p, row_rect, fill="#1F1B14", border="#7A5A28", radius=7, width=1)
            if selected and state.guide_focus_zone in ("channels", "programs"):
                self._draw_focus_ring(p, row_rect, f"guide:row:{idx}", radius=7)
            # Original station identity: a compact monogram built from registry data.
            logo_d = min(30, row_rect.height() * 0.56)
            logo = QRectF(row_rect.left() + 9, row_rect.center().y() - logo_d / 2, logo_d, logo_d)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(C("#3A2A12" if selected else "#28282B")))
            p.drawEllipse(logo)
            station = str(item.extra.get("raw", {}).get("station") or item.title[:3]).upper()[:4]
            self._text(p, logo, station[:2], self._font(max(7, logo_d * 0.34), bold=True), "#E4B35B", align=int(Qt.AlignmentFlag.AlignCenter), elide=False)
            label_x = logo.right() + 7
            number = str(item.number or "").zfill(2)
            number_w = max(28, min(38, row_rect.height() * 0.62))
            self._text(p, QRectF(label_x, row_rect.top(), number_w, row_rect.height()), number, self._font(max(10, row_rect.height() * 0.27), bold=True), "#E4B35B", elide=False)
            favorite_mark = "★ " if item.id in state.favorites else ""
            self._text(p, QRectF(label_x + number_w, row_rect.top(), max(10, time_left - label_x - number_w - 4), row_rect.height()), favorite_mark + item.title, self._font(max(10, row_rect.height() * 0.25), bold=selected), "#F4F4F5" if selected else "#C7C7CC")

            programs = schedule.get("programs", {}).get(str(item.extra.get("key") or ""), [])
            segments = []
            seen = set()
            for pindex, program in enumerate(programs):
                slot_ts = float(schedule.get("slots", [timeline_start] * 12)[pindex])
                start_ts = float(getattr(program, "start_ts", 0) or slot_ts)
                end_ts = float(getattr(program, "end_ts", 0) or (slot_ts + max(1, float(getattr(program, "duration_minutes", 30))) * 60))
                if end_ts <= timeline_start or start_ts >= timeline_end:
                    continue
                identity = (str(getattr(program, "title", "")), round(start_ts), round(end_ts))
                if identity in seen:
                    continue
                seen.add(identity)
                segments.append((start_ts, end_ts, program))
            if segments and all(str(getattr(seg[2], "source", "")) in ("cinema-empty", "virtual-unavailable") for seg in segments):
                first_start = min(seg[0] for seg in segments)
                last_end = max(seg[1] for seg in segments)
                segments = [(first_start, last_end, segments[0][2])]
            current_segment = next((n for n, (st, en, _pr) in enumerate(segments) if st <= now < en), 0)
            chosen_segment = max(0, min(len(segments) - 1, state.guide_program_index)) if segments else -1
            for segment_index, (start_ts, end_ts, program) in enumerate(segments):
                clipped_start = max(timeline_start, start_ts)
                clipped_end = min(timeline_end, end_ts)
                x = time_left + time_w * (clipped_start - timeline_start) / (timeline_end - timeline_start)
                right = time_left + time_w * (clipped_end - timeline_start) / (timeline_end - timeline_start)
                block = QRectF(x + 1, row_rect.top() + 3, max(2, right - x - 2), max(1, row_rect.height() - 6))
                self._add_hit("guide_program", block, (idx, segment_index))
                is_focused = selected and state.guide_focus_zone == "programs" and segment_index == chosen_segment
                hovered_block = self._is_hover("guide_program", (idx, segment_index))
                if selected and state.guide_focus_zone != "programs" and segment_index == current_segment:
                    state.guide_program_index = current_segment
                self._panel(p, block, fill="#503817" if is_focused else ("#3A3124" if hovered_block else "#28282B"), border=AMBER if is_focused else ("#E4B35B" if hovered_block else ""), radius=5, width=2.4 if is_focused else (1.4 if hovered_block else 0))
                if is_focused:
                    self._draw_focus_ring(p, block, f"guide:program:{idx}:{segment_index}", radius=5)
                text_rect = block.adjusted(8 if is_focused else 7, 0, -5, 0)
                label = "Schedule unavailable" if str(getattr(program, "source", "")) in ("cinema-empty", "virtual-unavailable") else clean_title(getattr(program, "title", "Program"))
                self._text(p, text_rect, label, self._font(max(10, row_rect.height() * 0.29), bold=is_focused or (selected and segment_index == current_segment)), "#FFFFFF" if is_focused else "#EAEAEA", elide=True)
            now_x = time_left + time_w * (now - timeline_start) / (timeline_end - timeline_start)
            if time_left <= now_x <= time_left + time_w:
                p.setPen(QPen(C(GLACIER, 235), 1.8))
                p.drawLine(QPointF(now_x, body_top), QPointF(now_x, grid.bottom() - 5))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QBrush(C(GLACIER, 245)))
                p.drawPolygon(QPolygonF([
                    QPointF(now_x - 5, body_top), QPointF(now_x + 5, body_top), QPointF(now_x, body_top + 7),
                ]))

        chosen = rows[focus]
        key = str(chosen.extra.get("key") or "")
        selected_programs = schedule.get("programs", {}).get(key, [])
        entries = []
        seen_programs = set()
        for pindex, candidate in enumerate(selected_programs):
            slot_ts = float(schedule.get("slots", [timeline_start] * len(selected_programs))[pindex])
            start_candidate = float(getattr(candidate, "start_ts", 0) or slot_ts)
            end_candidate = float(getattr(candidate, "end_ts", 0) or (slot_ts + float(getattr(candidate, "duration_minutes", 30) or 30) * 60))
            identity = (str(getattr(candidate, "title", "")), round(start_candidate), round(end_candidate))
            if identity not in seen_programs and end_candidate > timeline_start and start_candidate < timeline_end:
                seen_programs.add(identity)
                entries.append((start_candidate, end_candidate, candidate, slot_ts))
        current_entry = next((entry for entry in entries if entry[0] <= now < entry[1]), None)
        if state.guide_focus_zone == "programs" and entries:
            state.guide_program_index = max(0, min(len(entries) - 1, state.guide_program_index))
            program_start, program_end, program, program_slot_ts = entries[state.guide_program_index]
        elif current_entry is not None:
            program_start, program_end, program, program_slot_ts = current_entry
            state.guide_program_index = entries.index(current_entry)
        elif entries:
            program_start, program_end, program, program_slot_ts = entries[0]
            state.guide_program_index = 0
        else:
            program, program_start, program_end = None, timeline_start, timeline_start + 1800
            program_slot_ts = timeline_start
        try:
            meta_info = state.guide_program_info(chosen, program, now_ts=now)
        except Exception:
            meta_info = {}
        hard_unavailable = bool(program and str(getattr(program, "source", "")) in ("cinema-empty", "virtual-unavailable"))
        unavailable = hard_unavailable or str(meta_info.get("verified") or "") == "unavailable"
        raw_title = chosen.title if hard_unavailable else str(meta_info.get("title") or getattr(program, "title", "") or chosen.title)
        title = raw_title if hard_unavailable else clean_title(raw_title)
        marquee_key = f"{key}|{title}"
        if marquee_key != self._guide_marquee_key:
            self._guide_marquee_key = marquee_key
            self._guide_marquee_since = time.monotonic()
        if hard_unavailable:
            desc = "Program information is unavailable right now."
        elif unavailable:
            desc = str(meta_info.get("description") or "Program information is unavailable right now.")
        elif program and str(getattr(program, "source", "")) == "placeholder":
            desc = str(chosen.extra.get("raw", {}).get("tagline") or chosen.description or "")
        else:
            desc = str(meta_info.get("description") or getattr(program, "description", "") or chosen.description or chosen.extra.get("raw", {}).get("tagline", ""))
        artwork = QPixmap()
        meta_art = str(meta_info.get("artwork") or "")
        if meta_art:
            artwork = QPixmap(meta_art)
        # Reuse only already-cached metadata artwork; guide painting never starts network work.
        service = getattr(state, "_cinema", None)
        metadata = getattr(service, "metadata_service", None) if service is not None else None
        if artwork.isNull() and metadata is not None:
            try:
                for movie in service.movies():
                    if clean_title(getattr(movie, "title", "")) == clean_title(title):
                        path = metadata.artwork_path(movie, "backdrop") or metadata.artwork_path(movie, "poster")
                        if path:
                            artwork = QPixmap(str(path))
                        break
            except Exception:
                pass
        details = []
        if meta_info.get("rating"):
            details.append("Rated " + str(meta_info["rating"]))
        if meta_info.get("season") or meta_info.get("episode"):
            details.append(f"S{int(meta_info.get('season') or 0):02d} E{int(meta_info.get('episode') or 0):02d}")
        if meta_info.get("genre"):
            details.append(str(meta_info["genre"]))
        media_entry = None
        if service is not None:
            try:
                media_entry = next((movie for movie in service.movies() if clean_title(getattr(movie, "title", "")) == clean_title(title)), None)
            except Exception:
                media_entry = None
        if media_entry is not None:
            if getattr(media_entry, "series", "") and getattr(media_entry, "season", 0) and getattr(media_entry, "episode", 0):
                episode_label = f"S{int(media_entry.season):02d} E{int(media_entry.episode):02d}"
                if episode_label not in details:
                    details.append(episode_label)
            if not meta_info.get("genre"):
                existing = {str(item).lower() for item in details}
                for genre in getattr(media_entry, "genres", ())[:2]:
                    label = str(genre).title()
                    if label.lower() not in existing:
                        existing.add(label.lower())
                        details.append(label)
            if getattr(media_entry, "subtitle_tracks", ()):
                details.append("Captions")
        action_labels = [str(action.get("label") or "") for action in state.guide_actions()]
        layout = guide_info_layout(
            info, len(action_labels), has_details=bool(details), has_source=bool(meta_info),
        )
        art_rect = layout["art"]
        self._guide_preview_rect = art_rect.toRect()
        if not artwork.isNull():
            scaled = artwork.scaled(int(art_rect.width()), int(art_rect.height()), Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
            p.save(); p.setClipRect(art_rect); p.drawPixmap(art_rect.toRect(), scaled, QRect(0, 0, scaled.width(), scaled.height())); p.restore()
        else:
            # Original channel identity card is used while cached artwork is unavailable.
            self._panel(p, art_rect, fill="#111113", border="", radius=9, width=0)
            identity = str(chosen.extra.get("raw", {}).get("station") or "MATTFLIX").upper()
            self._text(p, QRectF(art_rect.left() + 14, art_rect.top() + 8, art_rect.width() - 28, art_rect.height() * 0.56), identity, self._font(max(16, art_rect.height() * 0.18), bold=True), "#E4B35B")
            self._text(p, QRectF(art_rect.left() + 14, art_rect.bottom() - 34, art_rect.width() - 28, 25), "ORIGINAL CHANNEL", self._font(max(8, art_rect.height() * 0.07), bold=True), "#A3A3A7")
        if self._preview.mode == "off":
            badge_w = min(art_rect.width() - 20, 176.0)
            self._pill(p, QRectF(art_rect.left() + 10, art_rect.bottom() - 34, badge_w, 25), "LIVE PREVIEW OFF", self._font(max(8, art_rect.height() * 0.07), bold=True), fill="#0D0D0F", fg=AMBER, border=BORDER)
        title_rect = layout["title"]
        title_font = self._font(max(15, info.height() * 0.045), bold=True)
        metrics = QFontMetrics(title_font)
        title_width = metrics.horizontalAdvance(title)
        p.save(); p.setClipRect(title_rect)
        p.setPen(C("#F4F4F5")); p.setFont(title_font)
        if title_width > title_rect.width() and state.guide_focus_zone == "programs":
            delay = max(0.0, time.monotonic() - self._guide_marquee_since - 1.5)
            offset = (delay * 34) % (title_width + 36)
            p.drawText(QPointF(title_rect.left() - offset, title_rect.center().y() + metrics.ascent() * 0.35), title)
            p.drawText(QPointF(title_rect.left() - offset + title_width + 36, title_rect.center().y() + metrics.ascent() * 0.35), title)
        else:
            p.drawText(title_rect, int(Qt.AlignmentFlag.AlignVCenter), metrics.elidedText(title, Qt.TextElideMode.ElideRight, int(title_rect.width())))
        p.restore()
        synopsis = layout["synopsis"]
        p.save(); p.setClipRect(synopsis)
        self._wrapped(p, synopsis, desc, self._font(max(9, info.height() * 0.022)), "#A3A3A7")
        p.restore()
        start_ts = float(program_start)
        end_ts = float(program_end)
        self._guide_preview_program_start = start_ts
        self._guide_preview_program_end = end_ts
        timing = f"{time.strftime('%I:%M %p', time.localtime(start_ts)).lstrip('0')} – {time.strftime('%I:%M %p', time.localtime(end_ts)).lstrip('0')}"
        is_current = bool(program and not unavailable and start_ts <= now < end_ts)
        elapsed, remaining, duration_min = guide_progress_timing(start_ts, end_ts, now, enabled=is_current)
        if unavailable or not program:
            timing_text = "Program schedule unavailable"
        elif is_current:
            timing_text = f"{timing}   ·   {remaining} min left"
        elif now < start_ts:
            starts_in = max(1, int(math.ceil((start_ts - now) / 60.0)))
            timing_text = f"{timing}   ·   starts in {starts_in} min"
        else:
            timing_text = f"{timing}   ·   ended"
        self._text(p, layout["timing"], timing_text, self._font(max(9, info.height() * 0.022), bold=True), "#E4B35B")
        progress_rect = layout["progress"]
        self._panel(p, progress_rect, fill="#38383B", border="", radius=3, width=0)
        if elapsed > 0:
            self._panel(p, QRectF(progress_rect.left(), progress_rect.top(), progress_rect.width() * elapsed, progress_rect.height()), fill="#E4B35B", border="", radius=3, width=0)
        now_entry = next((entry for entry in entries if entry[0] <= now < entry[1]), None)
        upcoming_entry = next((entry for entry in entries if entry[0] >= (now_entry[1] if now_entry else now) and str(getattr(entry[2], "source", "")) not in ("cinema-empty", "virtual-unavailable")), None)
        now_title = (chosen.title if unavailable else clean_title(str(getattr(now_entry[2], "title", "") or chosen.title))) if now_entry else "Schedule unavailable"
        next_program = upcoming_entry[2] if upcoming_entry else None
        next_text = "Next · " + (clean_title(str(getattr(next_program, "title", ""))) if next_program else "Schedule unavailable")
        self._text(p, layout["now"], "Now · " + now_title, self._font(max(8, info.height() * 0.018), bold=True), "#F4F4F5", elide=True)
        self._text(p, layout["next"], next_text, self._font(max(8, info.height() * 0.018)), "#A3A3A7", elide=True)
        if meta_info.get("verified_label"):
            verified = str(meta_info.get("verified_label"))
        else:
            verified = "Verified schedule" if bool(getattr(program, "actual", False)) else "Estimated schedule"
        self._text(p, layout["meta"], "Unavailable" if unavailable else f"{duration_min} min  ·  {verified}  ·  {meta_info.get('live_status', 'UNKNOWN')}", self._font(max(8, info.height() * 0.017)), "#A3A3A7", elide=True)
        if layout["show_details"] and details:
            self._text(p, layout["details"], "  ·  ".join(details), self._font(max(8, info.height() * 0.017)), "#A3A3A7", elide=True)
        if layout["show_source"] and meta_info:
            source_text = "Source: " + str(meta_info.get("source") or "Unavailable")
            fresh_text = str(meta_info.get("freshness_label") or "Freshness unavailable")
            if meta_info.get("time_range"):
                fresh_text += " · " + str(meta_info.get("elapsed_label") or "") + " · " + str(meta_info.get("remaining_label") or "")
            self._text(p, layout["source"], source_text, self._font(max(7.5, info.height() * 0.0155)), "#8B8B90", elide=True)
            self._text(p, layout["fresh"], fresh_text, self._font(max(7.5, info.height() * 0.0155)), "#8B8B90", elide=True)
        action_cols = int(layout["button_cols"])
        buttons_y = float(layout["buttons_y"])
        button_gap_x, button_gap_y = 8, float(layout["button_gap_y"])
        button_w = (info.width() - 24 - button_gap_x * (action_cols - 1)) / action_cols
        button_h = float(layout["button_h"])
        for action_index, label in enumerate(action_labels):
            col, row = action_index % action_cols, action_index // action_cols
            button = QRectF(info.left() + 12 + col * (button_w + button_gap_x), buttons_y + row * (button_h + button_gap_y), button_w, button_h)
            self._add_hit("guide_action", button, action_index)
            self._register_focus(f"guide:action:{action_index}", button)
            selected_action = state.guide_focus_zone == "actions" and state.guide_action_index == action_index
            selected_channel = state.guide_focus_zone == "channels" and action_index == 0
            hovered_action = self._is_hover("guide_action", action_index)
            fill = "#E4B35B" if selected_action or selected_channel or hovered_action else "#28282B"
            fg = "#0D0D0F" if selected_action or selected_channel or hovered_action else "#F4F4F5"
            self._pill(p, button, label, self._font(max(8, info.height() * 0.018), bold=True), fill=fill, fg=fg, border="")
            if selected_action:
                self._draw_focus_ring(p, button, f"guide:action:{action_index}", radius=button.height() / 2)

    def _draw_cast_dialog(self, p: QPainter, content: QRectF) -> None:
        state = self.state
        rows = state.cast_dialog_rows()
        panel_w = min(content.width() * 0.92, 880.0)
        panel_h = min(content.height() * 0.92, 620.0)
        panel = QRectF(content.center().x() - panel_w / 2, content.center().y() - panel_h / 2, panel_w, panel_h)
        self._panel(p, panel, fill="#070707", border=AMBER, radius=16, width=1.5)
        self._text(p, QRectF(panel.left() + 22, panel.top() + 12, panel.width() - 44, 36), "CHROMECAST", self._font(max(14, panel_h * 0.060), bold=True), AMBER)
        self._text(p, QRectF(panel.left() + 22, panel.top() + 46, panel.width() - 44, 24), state.cast_dialog_status(), self._font(max(9, panel_h * 0.030), bold=True), IVORY)
        self._text(p, QRectF(panel.left() + 22, panel.top() + 70, panel.width() - 44, 22), str(state.chromecast_status or "NOT CONNECTED"), self._font(max(8.5, panel_h * 0.027)), MUTED)
        list_top = panel.top() + 102
        footer_h = 34
        row_gap = 7.0
        available = max(120.0, panel.bottom() - footer_h - list_top - 8)
        row_h = min(66.0, max(36.0, (available - row_gap * max(0, len(rows) - 1)) / max(1, len(rows))))
        row_h = min(row_h, 66.0)
        if len(rows) * (row_h + row_gap) > available:
            row_h = max(30.0, (available - row_gap * max(0, len(rows) - 1)) / max(1, len(rows)))
        selected = int(state.cast_device_index)
        if rows:
            selected = wrap_index(selected, len(rows))
        for index, row in enumerate(rows):
            if index >= 12:
                break
            y = list_top + index * (row_h + row_gap)
            if y + row_h > panel.bottom() - footer_h:
                break
            rect = QRectF(panel.left() + 18, y, panel.width() - 36, row_h)
            self._add_hit("cast_row", rect, index)
            is_selected = state.focus_region == "cast" and index == selected
            hovered = self._is_hover("cast_row", index)
            kind = str(row.get("kind") or "action")
            is_device = kind == "device"
            fill = "#26221A" if is_selected else ("#202024" if hovered else "#141416")
            border = AMBER if is_selected or hovered else ("#3A3020" if is_device else BORDER)
            self._panel(p, rect, fill=fill, border=border, radius=10, width=1.5 if is_selected else 1.0)
            label_font = self._font(max(9, row_h * 0.34), bold=True)
            detail_font = self._font(max(8, row_h * 0.25))
            self._text(p, QRectF(rect.left() + 14, rect.top() + 3, rect.width() - 28, row_h * 0.54), str(row.get("label") or ""), label_font, AMBER if is_selected else WHITE)
            detail = str(row.get("detail") or "")
            if row_h >= 42:
                self._text(p, QRectF(rect.left() + 14, rect.top() + row_h * 0.50, rect.width() - 28, row_h * 0.40), detail, detail_font, MUTED if not is_selected else IVORY)
            if is_selected:
                self._draw_focus_ring(p, rect, f"cast:row:{index}", radius=10)
        self._text(p, QRectF(panel.left() + 22, panel.bottom() - 30, panel.width() - 44, 24), "ARROWS SELECT · ENTER CONNECT OR ACT · ESC BACK · MOUSE CLICK", self._font(max(8, panel_h * 0.025), bold=True), MUTED, align=int(Qt.AlignmentFlag.AlignCenter))

    def _draw_keyboard(self, p: QPainter, content: QRectF) -> None:
        state = self.state
        kb = state.keyboard
        panel_w = min(content.width() * 0.90, 980)
        panel_h = min(content.height() * 0.88, 580)
        panel = QRectF(content.center().x() - panel_w / 2, content.center().y() - panel_h / 2, panel_w, panel_h)
        self._panel(p, panel, fill="#050505", border=AMBER, radius=16, width=1.5)
        self._text(p, QRectF(panel.left() + 20, panel.top() + 12, panel.width() - 40, 32), kb.get("title", "SEARCH"), self._font(max(13, panel_h * 0.060), bold=True), AMBER)
        input_rect = QRectF(panel.left() + 20, panel.top() + 56, panel.width() - 40, max(38, panel_h * 0.12))
        self._panel(p, input_rect, fill="#0D0D0D", border=BORDER, radius=8)
        text = str(kb.get("text") or "")
        input_font = self._font(max(13, panel_h * 0.055), bold=True)
        self._text(p, QRectF(input_rect.left() + 14, input_rect.top(), input_rect.width() - 28, input_rect.height()), text + "|", input_font, WHITE, elide=False)
        grid_top = input_rect.bottom() + max(12, panel_h * 0.03)
        grid = state.keyboard_grid()
        row_gap = max(7, panel_h * 0.02)
        col_gap = max(5, panel.width() * 0.008)
        row_h = (panel.bottom() - 14 - grid_top - row_gap * (len(grid) - 1)) / len(grid)
        focus_row = int(kb.get("row", 0))
        focus_col = int(kb.get("col", 0))
        key_font = self._font(max(8, row_h * 0.36), bold=True)
        for r, row_keys in enumerate(grid):
            y = grid_top + r * (row_h + row_gap)
            total_gap = col_gap * (len(row_keys) - 1)
            usable = panel.width() - 40 - total_gap
            widths = []
            for key in row_keys:
                weight = 1.0
                if key in ("SPACE", "BACKSPACE"):
                    weight = 2.2
                elif key in ("CLEAR", "CANCEL", "SEARCH"):
                    weight = 1.55
                widths.append(weight)
            total_weight = sum(widths)
            x = panel.left() + 20
            for c, key in enumerate(row_keys):
                cell_w = usable * widths[c] / total_weight
                cell = QRectF(x, y, cell_w, row_h)
                self._keyboard_rects[(r, c)] = cell
                self._add_hit("keyboard_key", cell, (r, c, key))
                focused = r == focus_row and c == focus_col
                hovered = self._is_hover("keyboard_key", (r, c, key))
                if hovered and not focused:
                    self._panel(p, cell, fill=CARD_HOVER, border=AMBER, radius=7, width=1.4)
                if focused:
                    self._panel(p, cell, fill=AMBER, border="", radius=7, width=0)
                    self._draw_focus_ring(p, cell, f"keyboard:{r}:{c}", radius=7)
                    self._text(p, cell, key, key_font, BLACK, align=int(Qt.AlignmentFlag.AlignCenter), elide=False)
                else:
                    special = key in ("SEARCH", "CANCEL", "CLEAR", "BACKSPACE")
                    self._panel(p, cell, fill="#181818" if not special else "#101010", border=BORDER, radius=7, width=1)
                    self._text(p, cell, key, key_font, AMBER if key == "SEARCH" else IVORY, align=int(Qt.AlignmentFlag.AlignCenter), elide=True)
                x += cell_w + col_gap

    def _draw_remotes(self, p: QPainter, content: QRectF) -> None:
        state = self.state
        panel_w = min(content.width() * 0.64, 700)
        panel_h = min(content.height() * 0.78, 520)
        panel = QRectF(content.center().x() - panel_w / 2, content.center().y() - panel_h / 2, panel_w, panel_h)
        self._panel(p, panel, fill="#050505", border=AMBER, radius=16, width=1.5)
        self._text(p, QRectF(panel.left() + 20, panel.top() + 14, panel.width() - 40, 34), "BLUETOOTH & REMOTES", self._font(max(13, panel_h * 0.055), bold=True), AMBER)
        self._text(p, QRectF(panel.left() + 20, panel.top() + 48, panel.width() - 40, 22), "EXISTING REMOTEMANAGER PROFILES · PROTOTYPE ONLY · PAIR VIA OS", self._font(max(8, panel_h * 0.028), bold=True), MUTED)
        rows = state.remote_rows()
        rows_top = panel.top() + 82
        row_h = max(42, min(58, (panel.height() - 170) / max(1, len(rows))))
        focus = wrap_index(state.remotes_index, len(rows)) if rows else 0
        for index, row in enumerate(rows):
            selected = index == focus
            cell = QRectF(panel.left() + 16, rows_top + index * row_h, panel.width() - 32, row_h - 6)
            if selected:
                self._panel(p, cell, fill="#241B0D", border=AMBER, radius=8, width=1.4)
                self._draw_focus_ring(p, cell, f"remotes:{index}", radius=8)
            box = QRectF(cell.left() + 12, cell.center().y() - 11, 22, 22)
            self._check_box(p, box, bool(row["enabled"]), AMBER, BLACK)
            self._text(p, QRectF(box.right() + 12, cell.top() + 2, cell.width() * 0.60, cell.height() * 0.55), row["name"], self._font(max(10, row_h * 0.30), bold=True), WHITE)
            self._text(p, QRectF(box.right() + 12, cell.top() + cell.height() * 0.53, cell.width() * 0.60, cell.height() * 0.36), f"{row['kind'].upper()}  ·  {row['transport'] or 'SYSTEM INPUT'}", self._font(max(8, row_h * 0.21)), MUTED)
            self._pill(p, QRectF(cell.right() - 92, cell.top() + cell.height() * 0.25, 80, cell.height() * 0.48), "ENABLED" if row["enabled"] else "DISABLED", self._font(max(8, row_h * 0.22), bold=True), fill=AMBER if row["enabled"] else "#181818", fg=BLACK if row["enabled"] else MUTED, border="" if row["enabled"] else BORDER)
        self._wrapped(p, QRectF(panel.left() + 20, panel.bottom() - 72, panel.width() - 40, 48), "Spotlight: Middle short = next channel, Bottom short = previous channel, Top short = watch/select, Top long = back; Middle/Bottom long = page. Mappings are editable in Settings.", self._font(max(8, panel_h * 0.028)), MUTED)
        self._text(p, QRectF(panel.left() + 20, panel.bottom() - 24, panel.width() - 40, 16), "ESC BACK · ENTER TOGGLE PROTOTYPE STATE", self._font(max(8, panel_h * 0.025), bold=True), AMBER)

    def _draw_control_menu(self, p: QPainter, content: QRectF) -> None:
        state = self.state
        rows = state.control_menu_rows()
        focus = wrap_index(state.control_menu_index, len(rows)) if rows else 0
        panel_w = min(content.width() * 0.74, 880)
        panel_h = min(content.height() * 0.96, 740)
        panel = QRectF(content.center().x() - panel_w / 2, content.center().y() - panel_h / 2, panel_w, panel_h)
        self._panel(p, panel, fill="#050505", border=AMBER, radius=16, width=1.5)
        self._text(p, QRectF(panel.left() + 22, panel.top() + 12, panel.width() - 44, 34), "REMOTE CONTROL MENU", self._font(max(13, panel_h * 0.052), bold=True), AMBER)
        self._text(p, QRectF(panel.left() + 22, panel.top() + 42, panel.width() - 44, 18), "MIDDLE / BOTTOM MOVE · TOP SELECTS · TOP LONG RETURNS", self._font(max(8, panel_h * 0.024), bold=True), MUTED)
        rows_top = panel.top() + 68
        footer_h = 26
        row_h = max(24, min(46, (panel.bottom() - footer_h - rows_top) / max(1, len(rows)) - 3))
        for index, row in enumerate(rows):
            selected = index == focus
            cell = QRectF(panel.left() + 16, rows_top + index * (row_h + 3), panel.width() - 32, row_h)
            self._add_hit("control_menu_row", cell, index)
            if selected:
                self._panel(p, cell, fill="#2B2114", border=AMBER, radius=8, width=1.6)
                p.fillRect(QRectF(cell.left(), cell.top() + 4, 4, cell.height() - 8), C(AMBER))
                self._draw_focus_ring(p, cell, f"control_menu:{index}", radius=8)
            elif self._is_hover("control_menu_row", index):
                self._panel(p, cell, fill=CARD_HOVER, border=WHITE, radius=8, width=1.2)
            label_font = self._font(max(9, min(15, row_h * 0.36)), bold=True)
            value_font = self._font(max(8, min(12, row_h * 0.28)), bold=True)
            self._text(p, QRectF(cell.left() + 16, cell.top(), cell.width() * 0.62, cell.height()), row["label"], label_font, WHITE if selected else IVORY)
            self._text(p, QRectF(cell.left() + cell.width() * 0.62, cell.top(), cell.width() * 0.34, cell.height()), row["value"], value_font, AMBER, align=int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter))
            if selected:
                self._text(p, QRectF(cell.right() - 20, cell.top(), 16, cell.height()), "›", self._font(max(10, row_h * 0.40), bold=True), AMBER, align=int(Qt.AlignmentFlag.AlignCenter), elide=False)
        self._text(p, QRectF(panel.left() + 20, panel.bottom() - 22, panel.width() - 40, 16), "BACK RETURNS TO THE PREVIOUS SCREEN", self._font(max(8, panel_h * 0.022), bold=True), MUTED, align=int(Qt.AlignmentFlag.AlignCenter))

    def _draw_remote_map(self, p: QPainter, content: QRectF) -> None:
        state = self.state
        rows = state.remote_map_rows()
        focus = wrap_index(state.remote_map_index, len(rows)) if rows else 0
        panel_w = min(content.width() * 0.76, 860)
        panel_h = min(content.height() * 0.86, 620)
        panel = QRectF(content.center().x() - panel_w / 2, content.center().y() - panel_h / 2, panel_w, panel_h)
        self._panel(p, panel, fill="#050505", border=AMBER, radius=16, width=1.5)
        self._text(p, QRectF(panel.left() + 22, panel.top() + 14, panel.width() - 44, 34), "REMOTE BUTTON MAPPINGS", self._font(max(13, panel_h * 0.055), bold=True), AMBER)
        self._text(p, QRectF(panel.left() + 22, panel.top() + 46, panel.width() - 44, 20), "SPOTLIGHT · SHORT AND LONG PRESS · SAVED TO APP SETTINGS", self._font(max(8, panel_h * 0.026), bold=True), MUTED)
        rows_top = panel.top() + 82
        row_h = max(40, min(64, (panel.bottom() - 74 - rows_top) / max(1, len(rows))))
        for index, row in enumerate(rows):
            selected = index == focus
            cell = QRectF(panel.left() + 18, rows_top + index * row_h, panel.width() - 36, row_h - 6)
            if selected:
                self._panel(p, cell, fill="#2B2114", border=AMBER, radius=9, width=1.5)
                self._draw_focus_ring(p, cell, f"remote_map:{index}", radius=9)
            self._text(p, QRectF(cell.left() + 16, cell.top(), cell.width() * 0.42, cell.height()), row["label"], self._font(max(10, row_h * 0.28), bold=True), WHITE if selected else IVORY)
            value_color = AMBER if selected else "#C7C7CC"
            self._text(p, QRectF(cell.left() + cell.width() * 0.42, cell.top(), cell.width() * 0.44, cell.height()), row["value"], self._font(max(9, row_h * 0.25), bold=True), value_color, align=int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter))
            self._text(p, QRectF(cell.right() - 26, cell.top(), 22, cell.height()), "‹›", self._font(max(8, row_h * 0.24), bold=True), AMBER if selected else MUTED, align=int(Qt.AlignmentFlag.AlignCenter), elide=False)
        self._text(p, QRectF(panel.left() + 20, panel.bottom() - 26, panel.width() - 40, 18), "LEFT/RIGHT CHANGE · TOP/ENTER CYCLE · TOP LONG BACK", self._font(max(8, panel_h * 0.026), bold=True), AMBER, align=int(Qt.AlignmentFlag.AlignCenter))

    def _playback_hint_rect(self) -> QRect:
        w, h = max(1, self.width()), max(1, self.height())
        width = min(620, max(260, w - 80))
        height = 38
        x = (w - width) // 2
        y = h - height - 18
        return QRect(int(x), int(y), int(width), int(height))

    def _sync_playback_overlay(self) -> None:
        """Schedule native overlay placement outside the parent paint pass."""
        if getattr(self, "_playback_overlay_pending", False):
            return
        self._playback_overlay_pending = True
        QTimer.singleShot(0, self._apply_playback_overlay)

    def _apply_playback_overlay(self) -> None:
        self._playback_overlay_pending = False
        overlay = getattr(self, "_playback_overlay", None)
        if overlay is None:
            return
        try:
            state = self.state
            info_preview = bool(state.info_overlay_open and state.playback.get("kind") == "channel")
            if (
                state.overlay == "playback" and state.playback
                and not state.cast_active and not info_preview
            ):
                visible = bool(getattr(state, "playback_overlay_visible", False))
                target = (self.rect().adjusted(0, 0, -1, -1) if visible else self._playback_hint_rect())
                if overlay.geometry() != target:
                    overlay.setGeometry(target)
                if not overlay.isVisible():
                    overlay.show()
                overlay.raise_()
                overlay.update()
            elif overlay.isVisible():
                overlay.hide()
        except RuntimeError:
            return

    def _paint_playback_hint(self, p: QPainter, rect: QRectF) -> None:
        p.fillRect(rect, QColor(0, 0, 0, 220))
        self._panel(p, rect, fill="#080808", border=AMBER, radius=rect.height() / 2, width=1.1, alpha=235)
        hint = "ENTER · CONTROLS   |   MOVE MOUSE   |   ESC · BACK   |   G · GUIDE"
        self._text(
            p, rect.adjusted(14, 0, -14, 0), hint,
            self._font(max(8.5, rect.height() * 0.34), bold=True), IVORY,
            align=int(Qt.AlignmentFlag.AlignCenter),
        )

    def _paint_playback_overlay(self, p: QPainter, rect: QRectF) -> None:
        state = self.state
        if state.overlay != "playback" or not state.playback:
            return
        if not getattr(state, "playback_overlay_visible", False):
            self._paint_playback_hint(p, rect)
            return
        self._paint_playback_controls(p, rect, record=False, scrim=True, include_header=True)

    def _paint_playback_controls(
        self, p: QPainter, rect: QRectF, *, record: bool = True,
        scrim: bool = False, include_header: bool = True,
    ) -> None:
        state = self.state
        pb = state.playback
        if not pb:
            return
        model = state.playback_controls()
        by_id = {row["id"]: row for row in model}
        keys = [row["id"] for row in model]
        w, h = rect.width(), rect.height()
        if w <= 0 or h <= 0:
            return
        margin = max(14, int(w * 0.022))
        footer_h = int(h * 0.062)
        if scrim:
            p.fillRect(rect, QColor(0, 0, 0, 132))
        if include_header:
            header_h = max(48, int(h * 0.082))
            header = QRectF(rect.left(), rect.top(), w, header_h)
            p.fillRect(header, QColor(6, 6, 6, 232))
            p.setPen(QPen(C(BORDER), 1))
            p.drawLine(QPointF(header.left(), header.bottom()), QPointF(header.right(), header.bottom()))
            badge = str(pb.get("badge") or "PLAYBACK")[:22]
            self._pill_auto(
                p, margin, header_h * 0.28, header_h * 0.38, badge,
                self._font(max(8, h * 0.016), bold=True),
                fill=LIVE if pb.get("live") else AMBER,
                fg=WHITE if pb.get("live") else BLACK,
                max_width=w * 0.20,
            )
            self._text(
                p, QRectF(margin + w * 0.22, 4, w * 0.50, header_h - 8),
                pb.get("title", "Playback"), self._font(max(12, h * 0.026), bold=True), WHITE,
                align=int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            )
            close_w = min(170, max(104, int(w * 0.14)))
            close_rect = QRectF(rect.right() - margin - close_w, header_h * 0.26, close_w, header_h * 0.42)
            if record:
                self._add_hit("close_overlay", close_rect)
            self._pill(
                p, close_rect, "HIDE CONTROLS", self._font(max(8, h * 0.0155), bold=True),
                fill=AMBER if self._is_hover("close_overlay") else "#171717",
                fg=BLACK if self._is_hover("close_overlay") else IVORY, border=BORDER,
            )
        panel_h = min(250, max(176, int(h * 0.34)))
        panel_bottom = rect.bottom() - footer_h - 8
        panel = QRectF(rect.left() + margin, panel_bottom - panel_h, w - margin * 2, panel_h)
        self._panel(p, panel, fill="#080808", border=AMBER, radius=14, width=1.2, alpha=236)
        inner = panel.adjusted(14, 10, -14, -10)
        seek_h = 26
        seek_hit = QRectF(inner.left(), inner.top(), inner.width(), seek_h)
        if record:
            self._add_hit("seek_bar", seek_hit)
            self._playback_controls["seek_bar"] = seek_hit
        seek_row = by_id.get("seek_bar", {"enabled": False, "reason": "Seek unavailable"})
        duration = float(pb.get("duration") or 0.0)
        position = float(pb.get("position") or 0.0)
        track = QRectF(inner.left(), inner.top() + 10, max(60, inner.width() - 168), 6)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(C("#262626")))
        p.drawRoundedRect(track, 3, 3)
        if seek_row.get("enabled") and duration > 0:
            frac = clamp(position / duration, 0.0, 1.0)
            p.setBrush(QBrush(C(AMBER)))
            p.drawRoundedRect(QRectF(track.left(), track.top(), max(5.0, track.width() * frac), track.height()), 3, 3)
            p.setBrush(QBrush(C(IVORY)))
            p.drawEllipse(QPointF(track.left() + track.width() * frac, track.center().y()), 6, 6)
            seek_label = f"{format_clock(position)} / {format_clock(duration)}"
            seek_color = IVORY
        else:
            seek_label = str(seek_row.get("reason") or "SEEK UNAVAILABLE").upper()
            seek_color = MUTED
        self._text(
            p, QRectF(track.right() + 10, inner.top(), inner.right() - track.right() - 10, seek_h),
            seek_label, self._font(max(8, h * 0.016), bold=True), seek_color,
            align=int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter),
        )
        rows = [
            ["play_pause", "start_over", "rewind", "forward", "prev_episode", "next_episode"],
            ["prev_channel", "next_channel", "stop_watching", "back", "home", "exit_fullscreen"],
            ["mute", "volume_track", "volume_down", "volume_up", "subtitles", "audio_track", "info", "cast"],
        ]
        weights = {
            "volume_track": 2.2, "back": 1.35, "exit_fullscreen": 1.35,
            "stop_watching": 1.2, "audio_track": 1.25, "info": 1.25, "subtitles": 1.08,
        }
        gap = 8
        rows_top = inner.top() + seek_h + 8
        available_h = max(24, inner.bottom() - rows_top)
        row_h = min(46.0, max(24.0, (available_h - gap * 2) / 3))
        total_h = row_h * 3 + gap * 2
        y = rows_top + max(0.0, (available_h - total_h) / 2)
        focused_id = ""
        if state.focus_region == "playback_controls" and keys:
            focused_id = keys[clamp(int(state.playback_control_index), 0, len(keys) - 1)]
        elif state.focus_region == "playback":
            focused_id = "play_pause"
        if focused_id == "seek_bar" and (record or getattr(state, "playback_overlay_visible", False)):
            self._draw_focus_ring(p, seek_hit, "playback:seek_bar", radius=5, record=record)
        hover_map = {"cast": "cast_control"}
        for row_ids in rows:
            total_weight = sum(float(weights.get(control_id, 1.0)) for control_id in row_ids)
            usable_w = inner.width() - gap * (len(row_ids) - 1)
            x = inner.left()
            for control_id in row_ids:
                row = by_id.get(control_id, {"id": control_id, "label": control_id, "enabled": False, "reason": "Unavailable"})
                weight = float(weights.get(control_id, 1.0))
                bw = usable_w * weight / max(0.01, total_weight)
                button = QRectF(x, y, bw, row_h)
                x += bw + gap
                hit_kind = {"cast": "cast_control"}.get(control_id, control_id)
                if record:
                    self._add_hit(hit_kind, button)
                    self._playback_controls[control_id] = button
                enabled = bool(row.get("enabled"))
                hovered = self._is_hover(hit_kind) or (control_id == "cast" and self._is_hover("cast_control"))
                fill = "#1B160C" if hovered and enabled else ("#171717" if enabled else "#0E0E0E")
                border = AMBER if hovered and enabled else (BORDER if enabled else "#1D1D1D")
                if control_id == "play_pause" and not pb.get("paused"):
                    label = "PAUSE"
                else:
                    label = str(row.get("label") or control_id)
                if control_id == "volume_track":
                    self._panel(p, button, fill=fill, border=border, radius=7, width=1.0)
                    volume = int(pb.get("volume", 70))
                    muted = bool(pb.get("muted", False))
                    self._text(
                        p, QRectF(button.left() + 8, button.top(), button.width() * 0.42, button.height()),
                        f"VOL {volume}%" if not muted else "MUTED",
                        self._font(max(8, min(12, row_h * 0.30)), bold=True), IVORY,
                    )
                    vt = QRectF(button.left() + button.width() * 0.45, button.center().y() - 2, button.width() * 0.46, 4)
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QBrush(C("#262626")))
                    p.drawRoundedRect(vt, 2, 2)
                    p.setBrush(QBrush(C(AMBER if not muted else DIM)))
                    p.drawRoundedRect(QRectF(vt.left(), vt.top(), vt.width() * ((volume / 100.0) if not muted else 0.0), vt.height()), 2, 2)
                else:
                    self._panel(p, button, fill=fill, border=border, radius=7, width=1.0)
                    font_px = max(8, min(12.5, row_h * 0.31))
                    if enabled:
                        self._text(
                            p, button.adjusted(8, 0, -8, 0), label,
                            self._font(font_px, bold=True), IVORY,
                            align=int(Qt.AlignmentFlag.AlignCenter),
                        )
                    else:
                        label_rect = QRectF(button.left() + 6, button.top() + 2, button.width() - 12, button.height() * 0.54)
                        reason_rect = QRectF(button.left() + 6, button.top() + button.height() * 0.52, button.width() - 12, button.height() * 0.44)
                        self._text(p, label_rect, label, self._font(font_px, bold=True), MUTED, align=int(Qt.AlignmentFlag.AlignCenter))
                        self._text(
                            p, reason_rect, str(row.get("reason") or "Unavailable").upper(),
                            self._font(max(7, font_px * 0.72)), DIM, align=int(Qt.AlignmentFlag.AlignCenter),
                        )
                if row_h >= 34 and control_id != "volume_track":
                    pass
                if control_id == focused_id and (record or getattr(state, "playback_overlay_visible", False)):
                    self._draw_focus_ring(p, button, f"playback:{control_id}", radius=7, record=record)
            y += row_h + gap

    def _draw_playback(self, p: QPainter, rect: QRectF, t: float) -> None:
        state = self.state
        pb = state.playback
        w, h = rect.width(), rect.height()
        p.fillRect(rect, C(BLACK))
        margin = max(18, int(w * 0.024))
        header_h = int(h * 0.085)
        # Top integrated playback bar.
        logo_font = self._font(h * 0.036, bold=True)
        self._text(p, QRectF(margin, 10, w * 0.16, header_h - 16), "MATTFLIX", logo_font, AMBER, elide=False)
        logo_w = QFontMetrics(logo_font).horizontalAdvance("MATTFLIX")
        badge = str(pb.get("badge") or "PLAYBACK")[:22]
        self._pill_auto(p, margin + logo_w + 14, header_h * 0.28, header_h * 0.36, badge, self._font(max(8, h * 0.017), bold=True), fill=LIVE if pb.get("live") else AMBER, fg=WHITE if pb.get("live") else BLACK, max_width=w * 0.22)
        self._text(p, QRectF(w * 0.34, 10, w * 0.34, header_h - 16), pb.get("title", "Playback"), self._font(max(12, h * 0.027), bold=True), WHITE, align=int(Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter))
        back_font = self._font(max(8, h * 0.016), bold=True)
        back_w = QFontMetrics(back_font).horizontalAdvance("ESC BACK") + 28
        back_rect = QRectF(w - margin - back_w, header_h * 0.28, back_w, header_h * 0.36)
        self._add_hit("back", back_rect)
        self._pill(p, back_rect, "ESC BACK", back_font, fill=AMBER if self._is_hover("back") else "#171717", fg=BLACK if self._is_hover("back") else IVORY, border=BORDER)
        self._register_focus("playback:back", back_rect)
        control_keys = state.playback_control_keys()
        back_key_index = control_keys.index("back") if "back" in control_keys else 99
        if state.focus_region == "playback_controls" and int(state.playback_control_index) == back_key_index:
            self._draw_focus_ring(p, back_rect, "playback:back", radius=back_rect.height() / 2)
        note = str(pb.get("note") or "")
        if note:
            self._text(p, QRectF(margin, header_h + 2, w - margin * 2, max(20, h * 0.032)), note, self._font(max(8.5, h * 0.019)), MUTED, align=int(Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter))

        # Stage.
        stage_h = min(h * 0.62, (w - margin * 2) * 9 / 16)
        stage_w = min(w - margin * 2, stage_h * 16 / 9)
        stage = QRectF((w - stage_w) / 2, header_h + (h - header_h - stage_h) * 0.34, stage_w, stage_h)
        kind = str(pb.get("kind") or "movie")
        self._add_hit("playback_stage", stage)
        if kind == "channel":
            # The shared native channel surface paints above this canvas; it
            # stays transparent for pointer events so this region remains
            # clickable and never swallows navigation clicks.
            p.fillRect(stage, C("#050505"))
            self._text(p, stage, "TUNING CHANNEL…", self._font(max(10, h * 0.022), bold=True), MUTED, align=int(Qt.AlignmentFlag.AlignCenter), elide=True)
        else:
            self._image(p, stage, "poster" if kind in ("movie", "episode") else "backdrop", radius=4)
            # Cinematic overlay.
            grad = QLinearGradient(QPointF(0, stage.top()), QPointF(0, stage.bottom()))
            grad.setColorAt(0.0, C(BLACK, 80))
            grad.setColorAt(0.5, C(BLACK, 15))
            grad.setColorAt(1.0, C(BLACK, 225))
            p.save()
            clip = QPainterPath()
            clip.addRoundedRect(stage, 4, 4)
            p.setClipPath(clip)
            p.fillRect(stage, QBrush(grad))
            p.restore()
        self._panel(p, stage, fill="transparent", border=BORDER, radius=4, width=1.2)
        if kind == "youtube":
            # Official player placeholder panel, with embed/manage status.
            box_w = stage.width() * 0.68
            box_h = stage.height() * 0.52
            box = QRectF(stage.center().x() - box_w / 2, stage.center().y() - box_h / 2, box_w, box_h)
            self._panel(p, box, fill="#080808", border=AMBER, radius=10, width=1.5)
            self._pill_auto(p, box.left() + 14, box.top() + 12, 24, "YOUTUBE", self._font(max(9, box_h * 0.085), bold=True), fill=LIVE, fg=WHITE)
            self._wrapped(p, QRectF(box.left() + 16, box.top() + box_h * 0.30, box.width() - 32, box_h * 0.24), pb.get("state", ""), self._font(max(8, box_h * 0.075), bold=True), AMBER, align_h=int(Qt.AlignmentFlag.AlignHCenter), align_v=int(Qt.AlignmentFlag.AlignVCenter))
            url = str(pb.get("embed_url") or pb.get("url") or "")
            self._text(p, QRectF(box.left() + 14, box.top() + box_h * 0.57, box.width() - 28, box_h * 0.15), url, self._font(max(8, box_h * 0.062)), IVORY, align=int(Qt.AlignmentFlag.AlignCenter))
            self._text(p, QRectF(box.left() + 14, box.top() + box_h * 0.75, box.width() - 28, box_h * 0.14), "OFFICIAL PLAYER ONLY · NO AD OR ACCESS BYPASS", self._font(max(7, box_h * 0.055), bold=True), MUTED, align=int(Qt.AlignmentFlag.AlignCenter))
        elif kind != "channel":
            self._play_icon(p, stage.center().x(), stage.center().y(), min(stage.width(), stage.height()) * 0.18, IVORY)
        # Stage title overlay.  A scheduled event is not labelled LIVE unless
        # the metadata provider matched it to the selected live stream.
        program_status = str(pb.get("program_live_status") or "")
        if kind == "channel":
            if program_status in ("LIVE", "LIVE STREAM"):
                stage_badge, stage_fill, stage_fg = "LIVE", LIVE, WHITE
            elif program_status == "PRERECORDED":
                stage_badge, stage_fill, stage_fg = "PRERECORDED", AMBER, BLACK
            elif program_status == "SCHEDULED EVENT":
                stage_badge, stage_fill, stage_fg = "SCHEDULED EVENT", AMBER, BLACK
            elif program_status == "UNAVAILABLE":
                stage_badge, stage_fill, stage_fg = "UNAVAILABLE", "#3A3A3A", WHITE
            else:
                stage_badge, stage_fill, stage_fg = "CHANNEL", "#3A2A12", AMBER
        else:
            stage_badge = "LIVE" if pb.get("live") else str(pb.get("badge") or "PLAYBACK")[:16]
            stage_fill = LIVE if pb.get("live") else AMBER
            stage_fg = WHITE if pb.get("live") else BLACK
        self._pill_auto(p, stage.left() + 14, stage.top() + 14, 24, stage_badge, self._font(max(8, h * 0.016), bold=True), fill=stage_fill, fg=stage_fg, max_width=stage.width() * 0.45)
        title_font = self._font(max(14, h * 0.036), bold=True)
        stage_title = str(pb.get("program_title") or pb.get("title", "")) if kind == "channel" else str(pb.get("title", ""))
        self._text(p, QRectF(stage.left() + 16, stage.bottom() - stage.height() * 0.22, stage.width() - 32, stage.height() * 0.10), stage_title, title_font, WHITE)
        if kind == "channel" and pb.get("program_verified"):
            stage_detail = f"{pb.get('subtitle', '')}  ·  {pb.get('program_verified', '')}  ·  {pb.get('program_freshness', '')}"
        else:
            stage_detail = f"{pb.get('subtitle', '')}  ·  {pb.get('meta', '')}"
        self._text(p, QRectF(stage.left() + 16, stage.bottom() - stage.height() * 0.12, stage.width() - 32, stage.height() * 0.07), stage_detail, self._font(max(9, h * 0.022), bold=True), AMBER)
        self._paint_playback_controls(p, rect, record=True, scrim=False, include_header=True)
        return

        # Integrated control bar below stage.
        bar = QRectF(margin, stage.bottom() + 14, w - margin * 2, max(54, h * 0.095))
        self._panel(p, bar, fill="#0A0A0A", border=BORDER, radius=12)
        # Progress / live line.
        bar_font = self._font(max(8, h * 0.017), bold=True)
        if pb.get("live"):
            self._pill(p, QRectF(bar.left() + 16, bar.top() + 12, 60, 22), "LIVE", bar_font, fill=LIVE, fg=WHITE)
            self._text(p, QRectF(bar.left() + 84, bar.top() + 8, bar.width() * 0.30, 28), "LIVE SURFACE · SEEK UNAVAILABLE", self._font(max(8, h * 0.017)), MUTED)
        else:
            duration = float(pb.get("duration") or 0.0)
            position = float(pb.get("position") or 0.0)
            progress_w = bar.width() - 150
            track = QRectF(bar.left() + 16, bar.top() + 20, progress_w, 5)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(C("#262626")))
            p.drawRoundedRect(track, 2.5, 2.5)
            frac = clamp(position / duration, 0.0, 1.0) if duration > 0 else 0.0
            if frac > 0:
                p.setBrush(QBrush(C(AMBER)))
                p.drawRoundedRect(QRectF(track.left(), track.top(), max(4.0, track.width() * frac), track.height()), 2.5, 2.5)
            self._text(p, QRectF(bar.right() - 124, bar.top() + 8, 110, 28), f"{format_clock(position)} / {format_clock(duration) if duration else '--:--'}", self._font(max(8, h * 0.017), bold=True), IVORY, align=int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter), elide=False)
        controls = QRectF(bar.left() + 14, bar.top() + 32, bar.width() - 28, bar.height() - 38)
        play_rect = QRectF(controls.left() + 4, controls.top(), 116, controls.height())
        self._add_hit("play_pause", play_rect)
        self._playback_controls["play_pause"] = play_rect
        self._register_focus("playback:play_pause", play_rect)
        if state.focus_region == "playback" or (state.focus_region == "playback_controls" and int(state.playback_control_index) == 0):
            self._draw_focus_ring(p, play_rect, "playback:play_pause", radius=6)
        # Play/pause icon.
        paused = bool(pb.get("paused", False))
        if paused:
            self._play_icon(p, controls.left() + 12, controls.center().y(), 18, AMBER)
        else:
            self._pause_icon(p, controls.left() + 12, controls.center().y(), 18, AMBER)
        self._text(p, QRectF(controls.left() + 30, controls.top(), 90, controls.height()), "PAUSED" if paused else "PLAYING", bar_font, AMBER if paused else IVORY)
        # Volume bar.
        volume = int(pb.get("volume", 70))
        muted = bool(pb.get("muted", False))
        vol_x = controls.left() + 128
        self._speaker_icon(p, vol_x + 10, controls.center().y(), 18, IVORY if not muted else MUTED, muted=muted)
        vtrack = QRectF(vol_x + 28, controls.center().y() - 2, 96, 4)
        volume_hit = QRectF(vtrack.left() - 6, controls.top(), vtrack.width() + 12, controls.height())
        self._add_hit("volume_track", volume_hit)
        self._playback_controls["volume_track"] = volume_hit
        self._register_focus("playback:volume_track", volume_hit)
        if state.focus_region == "playback_controls" and int(state.playback_control_index) == 1:
            self._draw_focus_ring(p, volume_hit, "playback:volume_track", radius=6)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QBrush(C("#262626")))
        p.drawRoundedRect(vtrack, 2, 2)
        p.setBrush(QBrush(C(AMBER if not muted else DIM)))
        p.drawRoundedRect(QRectF(vtrack.left(), vtrack.top(), vtrack.width() * (volume / 100.0 if not muted else 0), vtrack.height()), 2, 2)
        self._text(p, QRectF(vtrack.right() + 8, controls.top(), 72, controls.height()), f"{volume}%", bar_font, IVORY)
        subs_on = bool(pb.get("subtitles", False))
        cc_rect = QRectF(controls.right() - 238, controls.top() + 2, 80, controls.height() - 4)
        self._add_hit("subtitles", cc_rect)
        self._pill(p, cc_rect, "CC ON" if subs_on else "CC OFF", bar_font, fill=AMBER if subs_on or self._is_hover("subtitles") else "#171717", fg=BLACK if subs_on or self._is_hover("subtitles") else MUTED, border="" if subs_on else BORDER)
        self._register_focus("playback:subtitles", cc_rect)
        if state.focus_region == "playback_controls" and int(state.playback_control_index) == 2:
            self._draw_focus_ring(p, cc_rect, "playback:subtitles", radius=6)
        cast_key_index = control_keys.index("cast") if "cast" in control_keys else 99
        cast_rect = QRectF(cc_rect.left() - 96, controls.top() + 2, 88, controls.height() - 4)
        self._add_hit("cast_control", cast_rect)
        cast_label = "CASTING" if pb.get("cast_active") else "CAST"
        self._pill(p, cast_rect, cast_label, bar_font, fill=AMBER if pb.get("cast_active") or self._is_hover("cast_control") else "#171717", fg=BLACK if pb.get("cast_active") or self._is_hover("cast_control") else AMBER, border="" if pb.get("cast_active") else BORDER)
        self._register_focus("playback:cast", cast_rect)
        if state.focus_region == "playback_controls" and int(state.playback_control_index) == cast_key_index:
            self._draw_focus_ring(p, cast_rect, "playback:cast", radius=6)
        remote_hint = "TOP MENU · LONG GUIDE" if pb.get("controls_visible") else "NOTE: PHASE 4 / 5"
        self._pill(p, QRectF(controls.right() - 148, controls.top() + 2, 148, controls.height() - 4), remote_hint, self._font(max(7, h * 0.014), bold=True), fill="#171717", fg=AMBER if pb.get("controls_visible") else MUTED, border=BORDER)



# ---------------------------------------------------------------------- startup
def _parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="MattFlix 2.7 interactive PyQt6 prototype")
    parser.add_argument("--section", choices=["home", *[key for key, _label in SECTIONS]], default="live")
    parser.add_argument("--overlay", choices=("guide", "keyboard", "remotes", "screensaver", "playback", "control_menu", "remote_map"), default="")
    parser.add_argument("--query", default="", help="YouTube search query for the prototype")
    parser.add_argument("--focus", type=int, default=0, help="Initial focus index in the selected section")
    parser.add_argument("--guide-channel", default="", help="Select this registered channel in a guide screenshot")
    parser.add_argument("--guide-focus", choices=("channels", "programs", "filter", "actions"), default="channels", help="Initial guide focus for visual validation")
    parser.add_argument("--synthetic-fixture-label", default="", help="Label a screenshot-only synthetic fixture")
    parser.add_argument("--fixture", action="store_true", help="Use fictional YouTube fixture data (no credentials, no network)")
    parser.add_argument("--screenshot", default="", help="Render one PNG and exit")
    parser.add_argument("--screenshot-delay-ms", type=int, default=350, help="Wait for live UI state before screenshot")
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=720)
    parser.add_argument("--windowed", action="store_true")
    parser.add_argument("--no-spotlight", action="store_true", help="Disable physical Spotlight input for this run")
    return parser.parse_args(argv)


def build_state(args: argparse.Namespace) -> PrototypeState:
    youtube = None
    if args.fixture:
        from youtube_service import YouTubeService

        temp_dir = Path(tempfile.mkdtemp(prefix="catflix-v27-fixture-"))
        youtube = YouTubeService(
            fixture=True,
            config_dir=str(temp_dir),
            state_dir=str(temp_dir / "state"),
            config_path=str(temp_dir / "youtube.json"),
            token_path=str(temp_dir / "state" / "token.json"),
            bookmarks_path=str(temp_dir / "state" / "bookmarks.json"),
        )
    state = PrototypeState(youtube=youtube)
    if args.query:
        state.yt_query = args.query.strip()[:64]
        state.yt_tab = 0
        state._load_youtube_tab()
    state.go_section(args.section)
    if args.focus:
        count = len(state.items_for_section(args.section)) if args.section not in ("series", "settings") else 0
        if count:
            state.set_focus(args.focus)
        elif args.section == "series" and count == 0:
            state.series_index = max(0, args.focus)
        elif args.section == "settings":
            state.setting_index = max(0, args.focus)
    if args.overlay == "guide":
        state.open_guide()
        if args.guide_channel:
            rows = state.guide_rows()
            state.guide_index = next((index for index, item in enumerate(rows) if item.extra.get("key") == args.guide_channel), 0)
        state.guide_focus_zone = args.guide_focus
        state.guide_screenshot_fixture = args.synthetic_fixture_label
    elif args.overlay == "keyboard":
        state.open_keyboard("youtube" if args.section == "youtube" else "live")
    elif args.overlay == "remotes":
        state.open_remotes()
    elif args.overlay == "screensaver":
        if args.section == "screensavers":
            items = state.screensaver_items()
            scene = str(items[state.focus_index("screensavers")].extra.get("scene") or "fireplace")
        else:
            scene = state.default_screensaver
        state.open_screensaver(scene)
    elif args.overlay == "playback":
        state.select()
    elif args.overlay == "control_menu":
        state.open_control_menu()
    elif args.overlay == "remote_map":
        state.open_remote_map()
    state.clear_notice()
    return state


def _spotlight_disabled() -> bool:
    for name in ("CATFLIX_DISABLE_SPOTLIGHT", "CATFLIX_NO_SPOTLIGHT", "MATTFLIX_DISABLE_SPOTLIGHT"):
        if str(os.environ.get(name, "")).strip().lower() in ("1", "true", "yes", "on"):
            return True
    return False


def create_spotlight_controller() -> Tuple[Any, bool]:
    """Create passive Spotlight input without grabbing or disturbing QuickLaunch.

    The app always uses a no-lock, no-grab button/pointer reader so the mouse
    is never exclusively grabbed.  Qt receives native pointer movement and
    clicks; HID/Qt dedupe in the window prevents double actions.
    """
    if _spotlight_disabled():
        return None, False
    try:
        from spotlight import SpotlightInput
    except Exception:
        return None, False
    long_ms = 650
    # Midnight Elite accepts Spotlight native mouse movement and clicks through
    # Qt and reads button HID events passively.  It never takes the global
    # ownership lock or exclusively grabs the pointer, so it cannot block a
    # conventional mouse, touchpad, air mouse, or production QuickLaunch.
    passive = SpotlightInput(
        long_press_ms=long_ms,
        semantic_buttons=True,
        roles=("buttons", "pointer"),
        grab=False,
        require_lock=False,
        ownership_label="midnight-elite-passive",
    )
    try:
        passive.start()
    except Exception:
        try:
            passive.stop()
        except Exception:
            pass
        return None, False
    return passive, True


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = _parse_args(argv)
    app = QApplication([sys.argv[0]])
    app.setApplicationName("MattFlix 2.7 Prototype")
    state = build_state(args)
    screenshot_mode = bool(args.screenshot)
    window = PrototypeWindow(state, screenshot_mode=screenshot_mode)
    if not screenshot_mode and not getattr(args, "no_spotlight", False):
        controller, passive = create_spotlight_controller()
        if controller is not None:
            window.attach_spotlight(controller, passive=passive)
        app.aboutToQuit.connect(window.stop_spotlight)
    window.resize(max(640, args.width), max(480, args.height))
    if screenshot_mode:
        window.show()
        def _grab() -> None:
            target = Path(args.screenshot)
            target.parent.mkdir(parents=True, exist_ok=True)
            pixmap = window.grab()
            ok = pixmap.save(str(target), "PNG")
            print(("SCREENSHOT " if ok else "SCREENSHOT FAILED ") + str(target))
            app.quit()
        QTimer.singleShot(max(0, min(10000, int(args.screenshot_delay_ms))), _grab)
    elif args.windowed:
        window.show()
    else:
        window.showFullScreen()
        window.setCursor(Qt.CursorShape.BlankCursor)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

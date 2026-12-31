"""Contextual input routing regression tests for Midnight Elite.

These tests prove that active menus, dialogs, text entry and visible playback
controls consume directional keys and never fall through to channel surfing or
the embedded player.  They also cover the Spotlight/mouse integration path.
"""

from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from cinema import CinemaState
from playback import _mpv_common_args
from v27_state import PrototypeState

try:
    from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt
    from PyQt6.QtGui import QKeyEvent, QMouseEvent
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication
    from v27_qt import PrototypeWindow
except Exception:  # pragma: no cover - Qt runtime unavailable
    QApplication = None
    PrototypeWindow = None
    QEvent = QPoint = QPointF = Qt = QKeyEvent = QMouseEvent = QTest = None


def _movie(title, movie_id, *, kind="movie", series="", season=0, episode=0,
           genres=("drama",), duration=200.0, mtime=100.0):
    return SimpleNamespace(
        title=title, movie_id=movie_id, media_kind=kind, series=series,
        season=season, episode=episode, genres=tuple(genres), duration=duration,
        effective_duration=duration, metadata_known=True, mtime=mtime,
        source="local", path=f"/tmp/{movie_id}.mp4", width=1280, height=720,
        size=1000, episode_title="",
    )


class RoutingCinema:
    def __init__(self, state_dir: str, movies) -> None:
        self.state = CinemaState(state_dir)
        self._movies = list(movies)

    def movies(self):
        return list(self._movies)

    def catalog_series(self):
        return []

    def find_movie(self, movie_id):
        for movie in self._movies:
            if movie.movie_id == movie_id:
                return movie
        return None

    def record_progress(self, movie, position, finished=False):
        self.state.record_progress(movie.movie_id, position, movie.effective_duration, finished=finished)

    def toggle_favorite(self, movie):
        return self.state.toggle_favorite(movie.movie_id)

    def toggle_watchlist(self, movie):
        return self.state.toggle_watchlist(movie.movie_id)

    def next_episode(self, movie):
        return None


class InputRoutingFixtureMixin:
    def build_state(self) -> PrototypeState:
        self._temp = tempfile.TemporaryDirectory(prefix="midnight-input-routing-")
        self.tmp = Path(self._temp.name)
        (self.tmp / "cinema").mkdir(parents=True, exist_ok=True)
        movies = [
            _movie("Alpha Movie", "m-alpha", duration=200.0, mtime=400.0),
            _movie("Beta Movie", "m-beta", duration=120.0, mtime=300.0, genres=("comedy",)),
        ]
        self.cinema = RoutingCinema(str(self.tmp / "cinema"), movies)
        state = PrototypeState(cinema=self.cinema, env={
            "HOME": str(self.tmp),
            "CATFLIX_APP_SETTINGS": str(self.tmp / "settings.json"),
            "CATFLIX_CINEMA_LOCAL_DIR": str(self.tmp / "empty-media"),
            "CATFLIX_YOUTUBE_FIXTURE": "1",
        })
        return state

    def open_live(self, state: PrototypeState, key: str = "mice") -> None:
        state._tune_channel_key(key)
        state.info_overlay_open = False
        state.info_overlay_pinned = False

    def open_movie(self, state: PrototypeState) -> None:
        state.go_section("movies")
        state.focus_region = "content"
        state.set_focus(0, "movies")
        state.key("select")
        state.detail_action_index = 0
        state.key("select")


class InputRoutingStateTests(InputRoutingFixtureMixin, unittest.TestCase):
    def setUp(self):
        self.state = self.build_state()

    def tearDown(self):
        self._temp.cleanup()

    def test_hidden_live_up_down_surf_and_enter_reveals_controls(self):
        state = self.state
        self.open_live(state, "mice")
        first = state.tuned_channel
        self.assertFalse(state.playback_overlay_visible)
        state.key("up")
        second = state.tuned_channel
        self.assertNotEqual(second, first)
        self.assertFalse(state.playback_overlay_visible)
        state.key("down")
        self.assertEqual(state.tuned_channel, first)
        state.key("select")  # Enter reveals controls
        self.assertTrue(state.playback_overlay_visible)
        self.assertEqual(state.tuned_channel, first)

    def test_visible_playback_controls_consume_all_arrows_and_do_not_change_channel(self):
        state = self.state
        self.open_live(state, "mice")
        tuned = state.tuned_channel
        state.show_playback_overlay()
        keys = state.playback_control_keys()
        seen = {keys[state.playback_control_index]}
        for key in ("up", "down", "left", "right"):
            before = state.playback_control_index
            state.key(key)
            seen.add(keys[state.playback_control_index])
            self.assertEqual(state.tuned_channel, tuned)
            if key in ("up", "left", "down", "right"):
                self.assertNotEqual(state.playback_control_index, before, key)
        self.assertGreaterEqual(len(seen), 2)
        state.playback_control_index = keys.index("play_pause")
        state.key("select")
        self.assertTrue(state.playback.get("paused"))
        self.assertEqual(state.tuned_channel, tuned)
        state.playback_control_index = keys.index("next_channel")
        state.key("select")  # only explicit channel control changes channel
        self.assertNotEqual(state.tuned_channel, tuned)
        self.assertTrue(state.playback_overlay_visible)
        # Back/Escape closes the visible overlay only and never surfs.
        current = state.tuned_channel
        state.key("back")
        self.assertFalse(state.playback_overlay_visible)
        self.assertEqual(state.tuned_channel, current)

    def test_control_menu_directional_and_remote_never_change_channel(self):
        state = self.state
        self.open_live(state, "mice")
        tuned = state.tuned_channel
        state.open_control_menu()
        self.assertEqual(state.overlay, "control_menu")
        start = state.control_menu_index
        state.key("up")
        self.assertNotEqual(state.control_menu_index, start)
        self.assertEqual(state.tuned_channel, tuned)
        state.key("down")
        self.assertEqual(state.control_menu_index, start)
        state.key("left")
        state.key("right")
        self.assertEqual(state.control_menu_index, start)
        self.assertEqual(state.tuned_channel, tuned)
        state.apply_remote_button("middle")
        self.assertNotEqual(state.control_menu_index, start)
        state.apply_remote_button("bottom")
        self.assertEqual(state.control_menu_index, start)
        self.assertEqual(state.tuned_channel, tuned)
        # Digits and info shortcut are consumed by the active menu too.
        state.key("3")
        self.assertEqual(state.digit_buffer, "")
        self.assertEqual(state.tuned_channel, tuned)
        state.key("i")
        self.assertFalse(state.info_overlay_open)
        self.assertEqual(state.tuned_channel, tuned)

    def test_guide_directional_and_remote_never_change_channel_while_playing(self):
        state = self.state
        self.open_live(state, "mice")
        tuned = state.tuned_channel
        state.open_guide()
        state.guide_focus_zone = "channels"
        rows = state.guide_rows()
        start = state.guide_index
        state.key("down")
        self.assertEqual(state.guide_index, (start + 1) % len(rows))
        self.assertEqual(state.tuned_channel, tuned)
        state.key("up")
        self.assertEqual(state.guide_index, start)
        self.assertEqual(state.tuned_channel, tuned)
        state.apply_remote_button("middle")
        self.assertEqual(state.guide_index, (start + 1) % len(rows))
        self.assertEqual(state.tuned_channel, tuned)
        state.apply_remote_button("bottom")
        self.assertEqual(state.guide_index, start)
        self.assertEqual(state.tuned_channel, tuned)

    def test_dialogs_and_other_menus_consume_directionals_without_tuning(self):
        state = self.state
        self.open_live(state, "mice")
        tuned = state.tuned_channel
        for opener in (
            lambda: state.open_remote_map(),
            lambda: state.open_remotes(),
            lambda: state.open_screensaver("fireplace"),
            lambda: state.open_control_menu(),
        ):
            opener()
            before_overlay = state.overlay
            for key in ("up", "down", "left", "right", "3"):
                state.key(key)
                self.assertEqual(state.tuned_channel, tuned, before_overlay)
                self.assertEqual(state.overlay, before_overlay, before_overlay)
            state.key("back")
            self.assertNotEqual(state.overlay, before_overlay)
            self.assertEqual(state.tuned_channel, tuned)

    def test_keyboard_text_entry_consumes_letters_digits_and_arrows(self):
        state = self.state
        self.open_live(state, "mice")
        tuned = state.tuned_channel
        state.open_keyboard("youtube")
        self.assertEqual(state.overlay, "keyboard")
        state.key("i")
        self.assertEqual(str(state.keyboard.get("text")).lower(), "i")
        self.assertFalse(state.info_overlay_open)
        self.assertEqual(state.tuned_channel, tuned)
        row = int(state.keyboard.get("row", 0))
        col = int(state.keyboard.get("col", 0))
        state.key("right")
        self.assertEqual((state.keyboard.get("row"), state.keyboard.get("col")), (row, col + 1))
        self.assertEqual(state.overlay, "keyboard")
        self.assertEqual(state.tuned_channel, tuned)

    def test_pinned_info_overlay_consumes_arrows_and_escape_closes_it_first(self):
        state = self.state
        self.open_live(state, "mice")
        tuned = state.tuned_channel
        state.key("i")
        self.assertTrue(state.info_overlay_open and state.info_overlay_pinned)
        for key in ("up", "down", "left", "right", "channel_up", "channel_down", "page_up", "page_down"):
            state.key(key)
            self.assertEqual(state.tuned_channel, tuned, key)
            self.assertEqual(state.overlay, "playback", key)
        state.apply_remote_button("middle")
        state.apply_remote_button("bottom")
        self.assertEqual(state.tuned_channel, tuned)
        state.key("escape")
        self.assertFalse(state.info_overlay_open and state.info_overlay_pinned)
        self.assertEqual(state.overlay, "playback")
        self.assertEqual(state.tuned_channel, tuned)

    def test_spotlight_middle_bottom_respect_playback_menu_context(self):
        state = self.state
        self.open_live(state, "mice")
        tuned = state.tuned_channel
        state.show_playback_overlay()
        keys = state.playback_control_keys()
        state.playback_control_index = keys.index("play_pause")
        state.apply_remote_button("middle")
        first = state.playback_control_index
        self.assertEqual(keys[first], "volume_track")
        self.assertEqual(state.tuned_channel, tuned)
        state.apply_remote_button("bottom")
        self.assertEqual(state.playback_control_index, keys.index("play_pause"))
        self.assertEqual(state.tuned_channel, tuned)
        state.apply_remote_button("top")  # activates focused play_pause
        self.assertTrue(state.playback.get("paused"))
        self.assertEqual(state.tuned_channel, tuned)
        state.apply_remote_button("top", long=True)
        self.assertFalse(state.playback_overlay_visible)
        self.assertEqual(state.tuned_channel, tuned)
        # Hidden controls: Middle/Bottom surf channels again.
        state.apply_remote_button("middle")
        self.assertNotEqual(state.tuned_channel, tuned)
        self.assertFalse(state.playback_overlay_visible)

    def test_non_live_hidden_remote_buttons_never_jump_to_live_channel(self):
        state = self.state
        self.open_movie(state)
        self.assertEqual(state.overlay, "playback")
        self.assertEqual(state.playback.get("kind"), "movie")
        tuned = state.tuned_channel
        volume = int(state.playback.get("volume", 70))
        state.apply_remote_button("middle")
        self.assertEqual(state.playback.get("kind"), "movie")
        self.assertEqual(state.tuned_channel, tuned)
        self.assertEqual(state.overlay, "playback")
        self.assertEqual(int(state.playback.get("volume", 70)), min(100, volume + 5))

    def test_mpv_does_not_accept_keyboard_or_pointer_input(self):
        args = _mpv_common_args({"HOME": str(self.tmp)})
        self.assertIn("--input-default-bindings=no", args)
        self.assertIn("--input-vo-keyboard=no", args)
        self.assertIn("--input-cursor=no", args)


@unittest.skipIf(QApplication is None or PrototypeWindow is None, "PyQt6 and its native runtime libraries are unavailable")
class InputRoutingQtTests(InputRoutingFixtureMixin, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["midnight-input-routing-tests"])

    def setUp(self):
        self.state = self.build_state()
        self.window = PrototypeWindow(self.state)

    def tearDown(self):
        self.window.stop_spotlight()
        self.window._playback_overlay.hide()
        self.window._preview.surface.hide()
        self.window._preview.close()
        self.window.close()
        self.window.hide()
        self.window.deleteLater()
        self.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.app.processEvents()
        self._temp.cleanup()

    def _show(self, width: int = 1280, height: int = 720) -> None:
        self.window.resize(width, height)
        self.window.show()
        self.window.raise_()
        self.window.activateWindow()
        self.window.setFocus()
        self.app.processEvents()

    def _paint(self) -> None:
        before = self.window._paint_count
        deadline = time.monotonic() + 3.0
        while True:
            if not self.window.isVisible():
                self.window.show()
            self.window.raise_()
            self.window.activateWindow()
            self.window.setFocus()
            self.app.processEvents()
            self.window.repaint()
            self.app.processEvents()
            if self.window._paint_count > before or time.monotonic() >= deadline:
                break
            time.sleep(0.01)
        self.assertGreater(self.window._paint_count, before, "window did not paint")

    def _press(self, key, text: str = "") -> None:
        self.window.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier, text))
        self.app.processEvents()

    def _find(self, kind: str, predicate=None):
        for hit_kind, rect, payload in reversed(self.window._hit_regions):
            if hit_kind == kind and (predicate is None or predicate(payload)):
                return rect, payload
        self.fail(f"no hit region kind={kind}")

    def _move(self, point: QPoint) -> None:
        local = QPointF(point)
        self.window.mouseMoveEvent(QMouseEvent(
            QEvent.Type.MouseMove, local, local, Qt.MouseButton.NoButton,
            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
        ))
        self.app.processEvents()

    def _open_live_without_decoder(self, key: str = "mice") -> None:
        self.open_live(self.state, key)
        self.window._preview.engaged = True
        self.window._preview.target_key = key
        self.window._preview.session_key = key
        self.window._preview.update = lambda **kwargs: None
        self.window._preview.set_paused = lambda paused: None

    def test_qt_hidden_live_up_down_surf_and_visible_arrows_navigate_menu(self):
        state = self.state
        self._show()
        self._open_live_without_decoder("mice")
        first = state.tuned_channel
        self._press(Qt.Key.Key_Up)
        self.assertNotEqual(state.tuned_channel, first)
        self.assertFalse(state.playback_overlay_visible)
        second = state.tuned_channel
        self._press(Qt.Key.Key_Down)
        self.assertEqual(state.tuned_channel, first)
        self._press(Qt.Key.Key_Return)  # Enter reveals controls
        self.assertTrue(state.playback_overlay_visible)
        self._paint()
        for key in (Qt.Key.Key_Down, Qt.Key.Key_Up, Qt.Key.Key_Right, Qt.Key.Key_Left):
            before = state.playback_control_index
            self._press(key)
            self.assertNotEqual(state.playback_control_index, before, key)
            self.assertEqual(state.tuned_channel, first)
        self.assertIn("playback:play_pause", state.focus_geometry)
        self.assertTrue(state.focus_geometry)
        self._press(Qt.Key.Key_Escape)  # closes visible overlay only
        self.assertFalse(state.playback_overlay_visible)
        self.assertEqual(state.overlay, "playback")
        self.assertEqual(state.tuned_channel, first)
        self._press(Qt.Key.Key_Escape)  # hidden Escape returns to Guide
        self.assertEqual(state.overlay, "guide")
        self.assertEqual(state.tuned_channel, first)

    def test_qt_spotlight_passive_arrows_navigate_visible_controls_not_channels(self):
        state = self.state
        self._show()
        self._open_live_without_decoder("mice")
        self.window.attach_spotlight(SimpleNamespace(drain_actions=lambda: []), passive=True)
        state.show_playback_overlay()
        tuned = state.tuned_channel
        keys = state.playback_control_keys()
        state.playback_control_index = keys.index("play_pause")
        self._press(Qt.Key.Key_Right)
        self.assertEqual(keys[state.playback_control_index], "volume_track")
        self.assertEqual(state.tuned_channel, tuned)
        self._press(Qt.Key.Key_Left)
        self.assertEqual(keys[state.playback_control_index], "play_pause")
        self.assertEqual(state.tuned_channel, tuned)

    def test_qt_mouse_reveal_hover_single_click_and_spotlight_dedupe(self):
        state = self.state
        self._show()
        self._open_live_without_decoder("mice")
        self.window.attach_spotlight(SimpleNamespace(drain_actions=lambda: []), passive=True)
        self._paint()
        self.assertFalse(state.playback_overlay_visible)
        preview = self.window._preview.surface
        overlay = self.window._playback_overlay
        self.assertTrue(preview.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents))
        self.assertEqual(preview.focusPolicy(), Qt.FocusPolicy.NoFocus)
        self.assertTrue(overlay.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents))
        self.assertEqual(overlay.focusPolicy(), Qt.FocusPolicy.NoFocus)

        # Native pointer movement reveals playback controls.
        self._move(QPoint(self.window.width() // 2, self.window.height() // 2))
        self.assertTrue(state.playback_overlay_visible)
        self._paint()
        play_rect, _ = self._find("play_pause")
        centre = QPoint(int(play_rect.center().x()), int(play_rect.center().y()))
        # Hover highlighting follows the actual pointer.
        self._move(centre)
        self.assertEqual(self.window._hover, ("play_pause", None))
        self._paint()
        self.assertEqual(self.window._hover, ("play_pause", None))

        # One mouse click activates the intended control exactly once, and a
        # duplicate HID Top event from the same Spotlight click is suppressed.
        before_paused = bool(state.playback.get("paused"))
        QTest.mouseClick(self.window, Qt.MouseButton.LeftButton, pos=centre)
        self.app.processEvents()
        self.assertNotEqual(bool(state.playback.get("paused")), before_paused)
        self.assertEqual(state.overlay, "playback")
        self.assertFalse(self.window.handle_spotlight_action(SimpleNamespace(kind="top")))

    def test_qt_keyboard_text_entry_i_does_not_toggle_info(self):
        state = self.state
        self._show()
        self._open_live_without_decoder("mice")
        state.open_keyboard("youtube")
        self._press(Qt.Key.Key_I, "i")
        self.assertEqual(str(state.keyboard.get("text")).lower(), "i")
        self.assertFalse(state.info_overlay_open)
        self.assertEqual(state.overlay, "keyboard")

    def test_qt_control_menu_up_down_never_changes_channel(self):
        state = self.state
        self._show()
        self._open_live_without_decoder("mice")
        tuned = state.tuned_channel
        state.open_control_menu()
        start = state.control_menu_index
        self._press(Qt.Key.Key_Down)
        self.assertNotEqual(state.control_menu_index, start)
        self.assertEqual(state.tuned_channel, tuned)
        self._press(Qt.Key.Key_Up)
        self.assertEqual(state.control_menu_index, start)
        self.assertEqual(state.tuned_channel, tuned)


if __name__ == "__main__":
    unittest.main()

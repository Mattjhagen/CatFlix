from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

try:
    from PyQt6.QtCore import QEvent, QPoint, QPointF, QRect, Qt
    from PyQt6.QtGui import QMouseEvent
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication
    from v27_qt import PrototypeWindow
    from v27_state import PrototypeState
except Exception:
    QApplication = None
    PrototypeWindow = None
    PrototypeState = None
    QPoint = None
    QRect = None
    Qt = None
    QTest = None


@unittest.skipIf(QApplication is None or PrototypeWindow is None, "PyQt6 and its native runtime libraries are unavailable")
class MidnightMouseQtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["mattflix-mouse-qt-tests"])

    def setUp(self):
        self._temp = tempfile.TemporaryDirectory(prefix="midnight-mouse-qt-")
        self.tmp_path = Path(self._temp.name)

        def movie(title, kind="movie", **extra):
            values = dict(
                title=title, movie_id=title.lower().replace(" ", "-"), duration=5400.0,
                genres=("drama",), media_kind=kind, series="", season=0, episode=0,
            )
            values.update(extra)
            return SimpleNamespace(**values)

        movies = [movie(f"Sample Movie {i}") for i in range(4)]
        episodes = [
            movie("Sample Episode 1", kind="episode", series="Sample Series", season=1, episode=1),
            movie("Sample Episode 2", kind="episode", series="Sample Series", season=1, episode=2),
        ]
        series = [SimpleNamespace(title="Sample Series", episode_count=2, season_count=1)]
        cinema = SimpleNamespace(
            movies=lambda: movies + episodes,
            catalog_series=lambda: series,
            source_summary="TEST CATALOG",
        )
        self.state = PrototypeState(cinema=cinema, env={
            "HOME": str(self.tmp_path),
            "CATFLIX_APP_SETTINGS": str(self.tmp_path / "settings.json"),
            "CATFLIX_CINEMA_LOCAL_DIR": str(self.tmp_path / "empty-media"),
            "CATFLIX_YOUTUBE_FIXTURE": "1",
        })
        self.window = PrototypeWindow(self.state)

    def tearDown(self):
        from PyQt6.QtCore import QEvent

        self.window.stop_spotlight()
        self.window._preview.surface.hide()
        self.window._preview.close()
        self.window.close()
        self.window.hide()
        self.window.deleteLater()
        self.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.app.processEvents()
        self._temp.cleanup()

    def _paint(self) -> None:
        before = self.window._paint_count
        deadline = time.monotonic() + 3.0
        while True:
            if not self.window.isFullScreen():
                self.window.resize(1280, 720)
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

    def _find(self, kind: str, predicate=None):
        for hit_kind, rect, payload in reversed(self.window._hit_regions):
            if hit_kind == kind and (predicate is None or predicate(payload)):
                return rect, payload
        self.fail(f"no hit region kind={kind}")

    def _click(self, rect) -> None:
        QTest.mouseClick(
            self.window, Qt.MouseButton.LeftButton,
            pos=QPoint(int(rect.center().x()), int(rect.center().y())),
        )
        self.app.processEvents()

    def _hover(self, point: QPoint) -> None:
        local = QPointF(point)
        event = QMouseEvent(
            QEvent.Type.MouseMove, local, local, Qt.MouseButton.NoButton,
            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
        )
        self.window.mouseMoveEvent(event)
        self.app.processEvents()

    def test_clickable_nav_tabs_and_visible_home_back_controls(self):
        self.state.go_section("movies")
        self._paint()
        rect, payload = self._find("nav", lambda p: p == "settings")
        self._click(rect)
        self.assertEqual(self.state.section, "settings")
        self._paint()
        home_rect, _ = self._find("home")
        self._click(home_rect)
        self.assertEqual(self.state.section, "live")
        self.assertIsNone(self.state.overlay)
        # Back from a non-live section returns to Live TV.
        self.state.go_section("movies")
        self._paint()
        back_rect, _ = self._find("back")
        self._click(back_rect)
        self.assertEqual(self.state.section, "live")

    def test_guide_hover_debounces_preview_and_double_click_watches(self):
        rows = self.state.guide_rows()
        key_to_index = {str(row.extra.get("key")): i for i, row in enumerate(rows)}
        mice_index = key_to_index["mice"]
        other_index = key_to_index["aquarium"]
        self.state.tuned_channel = "mice"
        self.state.open_guide()
        self.state.guide_index = mice_index
        self.state.guide_focus_zone = "channels"
        self._paint()
        row_rect, _ = self._find("guide_row", lambda p: p == other_index)
        self._hover(QPoint(int(row_rect.left() + 30), int(row_rect.center().y())))
        self.assertEqual(self.state.guide_index, other_index)
        self.assertEqual(self.state.guide_focus_zone, "channels")
        preview = self.window._preview
        self.assertEqual(preview.target_key, "aquarium")
        self.assertFalse(preview.pending, "preview must debounce instead of starting immediately")
        self.assertIsNone(preview.session)
        # Program block selection also debounces preview.
        self.state.guide_index = mice_index
        self._paint()
        prog_rect, prog_payload = self._find("guide_program", lambda p: p[0] == mice_index)
        self.state.guide_focus_zone = "channels"
        self._hover(QPoint(int(prog_rect.center().x()), int(prog_rect.center().y())))
        self.assertEqual(self.state.guide_focus_zone, "programs")
        self.assertEqual(self.state.guide_index, mice_index)
        # Double-click program enters fullscreen watch mode.
        self._click(prog_rect)
        self.state.guide_index = mice_index
        self._paint()
        prog_rect, _ = self._find("guide_program", lambda p: p[0] == mice_index)
        QTest.mouseDClick(
            self.window, Qt.MouseButton.LeftButton,
            pos=QPoint(int(prog_rect.center().x()), int(prog_rect.center().y())),
        )
        self.app.processEvents()
        self.assertEqual(self.state.overlay, "playback")
        self.assertEqual(self.state.tuned_channel, "mice")

    def test_guide_clickable_filter_and_action_buttons(self):
        self.state.open_guide()
        self._paint()
        filter_rect, _ = self._find("guide_filter")
        start_label = self.state.guide_category_label()
        self._click(QRect(int(filter_rect.left() + 4), int(filter_rect.top()), int(filter_rect.width() // 3), int(filter_rect.height())))
        self.assertNotEqual(self.state.guide_category_label(), start_label)
        self.state.open_guide()
        self.state.guide_focus_zone = "channels"
        self._paint()
        action_rect, _ = self._find("guide_action", lambda p: p == 0)
        self._click(action_rect)
        self.assertEqual(self.state.overlay, "playback")

    def test_wheel_scrolls_live_list_and_guide(self):
        self.state.focus["live"] = 0
        self._paint()
        from PyQt6.QtCore import QPointF
        from PyQt6.QtGui import QWheelEvent
        event = QWheelEvent(
            QPointF(40, 300), QPointF(40, 300), QPoint(0, 0), QPoint(0, -120),
            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase, False,
        )
        self.window.wheelEvent(event)
        self.assertEqual(self.state.focus_index("live"), 1)
        self.state.open_guide()
        self.state.guide_index = 0
        self._paint()
        event = QWheelEvent(
            QPointF(300, 300), QPointF(300, 300), QPoint(0, 0), QPoint(0, -120),
            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
            Qt.ScrollPhase.NoScrollPhase, False,
        )
        self.window.wheelEvent(event)
        self.assertNotEqual(self.state.guide_index, 0)

    def test_clickable_posters_series_episodes_and_keyboard(self):
        self.state.go_section("movies")
        self._paint()
        poster_rect, payload = self._find("poster", lambda p: p[0] == "movies" and p[1] == 1)
        self._click(poster_rect)
        self.assertEqual(self.state.focus_index("movies"), 1)
        self._paint()
        poster_rect, payload = self._find("poster", lambda p: p[0] == "movies" and p[1] == 2)
        QTest.mouseDClick(
            self.window, Qt.MouseButton.LeftButton,
            pos=QPoint(int(poster_rect.center().x()), int(poster_rect.center().y())),
        )
        self.app.processEvents()
        self.assertEqual(self.state.overlay, "playback")
        self.assertIn(self.state.playback.get("kind"), ("movie", "episode"))

        self.state.overlay = None
        self.state.playback = {}
        self.state.go_section("series")
        self._paint()
        series_rect, series_payload = self._find("series_row", lambda p: p == 0)
        self._click(series_rect)
        self.assertEqual(self.state.series_index, 0)
        self._paint()
        episode_rect, episode_payload = self._find("episode_row", lambda p: p == 1)
        self._click(episode_rect)
        self.assertEqual(self.state.episode_index, 1)

        self.state.open_keyboard("movies")
        self._paint()
        key_rect, key_payload = self._find("keyboard_key", lambda p: p[2] == "A")
        self._click(key_rect)
        self.assertEqual(self.state.keyboard.get("text"), "A")

    def test_clickable_settings_and_control_menu(self):
        self.state.go_section("settings")
        rows = self.state.settings_rows()
        index = next(i for i, row in enumerate(rows) if row["id"] == "pointer_large")
        self.state.setting_index = index
        self._paint()
        row_rect, _ = self._find("settings_row", lambda p: p == index)
        self.assertTrue(self.state.pointer_large is False)
        self._click(row_rect)
        self.assertTrue(self.state.pointer_large)
        self._paint()
        row_rect, _ = self._find("settings_row", lambda p: p == index)
        self._click(row_rect)
        self.assertFalse(self.state.pointer_large)

        self.state.go_section("live")
        self.state._tune_channel_key("mice")
        self.state.open_control_menu()
        self._paint()
        menu_rect, menu_payload = self._find("control_menu_row", lambda p: p == 3)
        self._click(menu_rect)
        self.assertTrue(self.state.playback.get("paused"))

    def test_playback_controls_and_mpv_surface_accepts_pointer_events(self):
        self.state._tune_channel_key("mice")
        self.assertTrue(self.window._preview.surface.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents))
        self._paint()
        play_rect, _ = self._find("play_pause")
        self._click(play_rect)
        self.assertTrue(self.state.playback.get("paused"))
        self._paint()
        play_rect, _ = self._find("play_pause")
        self._click(play_rect)
        self.assertFalse(self.state.playback.get("paused"))
        self._paint()
        volume_rect, _ = self._find("volume_track")
        self._click(QRect(int(volume_rect.left() + volume_rect.width() * 3 // 4), int(volume_rect.top()), 2, int(volume_rect.height())))
        self.assertGreaterEqual(int(self.state.playback.get("volume", 0)), 70)
        self._paint()
        subtitles_rect, _ = self._find("subtitles")
        before = bool(self.state.playback.get("subtitles"))
        self._click(subtitles_rect)
        self.assertNotEqual(bool(self.state.playback.get("subtitles")), before)
        self._paint()
        back_rect, _ = self._find("back")
        self._click(back_rect)
        self.assertIn(self.state.overlay, ("guide", None))

    def test_fullscreen_exit_control_and_cursor_autohide(self):
        self.window.resize(1280, 720)
        self.window.showFullScreen()
        self.app.processEvents()
        self.assertTrue(self.window.isFullScreen())
        deadline = time.monotonic() + 2.0
        exit_rect = None
        while time.monotonic() < deadline:
            self._paint()
            try:
                exit_rect, _ = self._find("exit_fullscreen")
                break
            except AssertionError:
                exit_rect = None
                time.sleep(0.02)
        self.assertIsNotNone(exit_rect, "fullscreen exit control was not painted")
        self._click(exit_rect)
        self.assertFalse(self.window.isFullScreen())

        # Cursor auto-hide during inactivity and optional large cursor.
        self.window._note_pointer()
        self.window._last_pointer_activity = time.monotonic() - 5.0
        self.window._update_cursor_visibility()
        self.assertTrue(self.window._cursor_hidden)
        self.assertEqual(self.window.cursor().shape(), Qt.CursorShape.BlankCursor)
        self.window._note_pointer()
        self.assertFalse(self.window._cursor_hidden)
        self.state.pointer_large = True
        self.window._apply_cursor()
        self.assertTrue(self.window._cursor_large)

    def test_live_section_uses_real_channel_engine_preview(self):
        self.state.tuned_channel = "mice"
        self.state.section = "live"
        self.state._sync_live_focus()
        preview = self.window._preview
        self._paint()
        self.assertFalse(self.window._live_preview_rect.isEmpty())
        deadline = time.monotonic() + 4.0
        while time.monotonic() < deadline:
            self._paint()
            self.window._sync_preview()
            if preview.session_key == "mice" and preview.surface._mode == "ascii":
                break
            time.sleep(0.05)
        self.assertEqual(preview.session_key, "mice")
        self.assertEqual(preview.surface._mode, "ascii")
        self.assertIsNotNone(preview.surface._channel)
        self.assertEqual(list(preview.surface.geometry().getRect()), list(self.window._live_preview_rect.getRect()))
        self.assertTrue(preview.surface.isVisible())

    def test_guide_preview_off_does_not_disable_fullscreen_playback(self):
        self._paint()
        preview = self.window._preview
        preview.settings.guide_preview_mode = "off"
        preview.update(visible=True, key="mice", rect=QRect(0, 0, 320, 180), program_start=0.0, program_end=0.0)
        self.assertFalse(preview.surface.isVisible())
        self.assertFalse(preview.pending)
        preview.update(visible=True, key="mice", rect=QRect(0, 0, 320, 180), program_start=0.0, program_end=0.0, force=True)
        self.assertTrue(preview.surface.isVisible())
        preview.update(visible=False)

    def test_honest_unavailable_state_when_library_does_not_answer(self):
        preview = self.window._preview
        stopped = {"called": False}

        class SlowService:
            def materialize_movie(self, movie):
                time.sleep(3.0)
                return "/tmp/never"

            def stop_active_transfers(self):
                stopped["called"] = True

            def virtual_channel_status(self, key, now):
                return "R510 READ-ONLY LIBRARY"

        os.environ["CATFLIX_PREVIEW_LIBRARY_TIMEOUT"] = "1"
        try:
            with self.assertRaises(TimeoutError):
                preview._bounded_materialize(SlowService(), SimpleNamespace(title="Test"))
        finally:
            os.environ.pop("CATFLIX_PREVIEW_LIBRARY_TIMEOUT", None)
        self.assertTrue(stopped["called"])

    def test_numeric_tuning_channel_surfing_and_guide_return(self):
        state = self.state
        state.section = "live"
        state.overlay = None
        state.playback = {}
        state.key("digit:3")
        state.key("digit:8")
        self.assertEqual(state.tuned_channel, "cinema")
        self.assertEqual(state.overlay, "playback")
        state.key("channel_down")
        self.assertNotEqual(state.tuned_channel, "cinema")
        surfed = state.tuned_channel
        state.open_guide()
        self.assertEqual(state.overlay, "guide")
        state.key("back")
        self.assertEqual(state.overlay, "playback")
        self.assertEqual(state.tuned_channel, surfed)


if __name__ == "__main__":
    unittest.main()

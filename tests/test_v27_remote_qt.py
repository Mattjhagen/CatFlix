from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

try:
    from PyQt6.QtCore import QEvent, QRect, Qt
    from PyQt6.QtGui import QKeyEvent
    from PyQt6.QtWidgets import QApplication
    from v27_qt import PrototypeWindow, guide_layout_metrics
    from v27_state import PrototypeState
except Exception:
    QApplication = None
    PrototypeWindow = None
    PrototypeState = None
    guide_layout_metrics = None
    QEvent = None
    QRect = None
    Qt = None
    QKeyEvent = None


@unittest.skipIf(QApplication is None or PrototypeWindow is None, "PyQt6 and its native runtime libraries are unavailable")
class MidnightRemoteQtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["mattflix-remote-qt-tests"])

    def setUp(self):
        self._temp = tempfile.TemporaryDirectory(prefix="midnight-remote-qt-")
        self.tmp_path = Path(self._temp.name)
        self.state = PrototypeState(env={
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

    def test_sparse_guide_rows_never_stretch(self):
        for height, body, count in ((720, 520, 1), (720, 520, 2), (720, 520, 8), (1200, 850, 3)):
            target, visible, row_h = guide_layout_metrics(count, body, height)
            self.assertLessEqual(row_h, target)
            self.assertLessEqual(row_h * visible, body + 0.001)
            if count <= max(1, int(body / target)):
                self.assertAlmostEqual(row_h, target)

    def test_hid_and_qt_duplicate_do_not_trigger_twice(self):
        state = self.state
        state.open_guide()
        self.window.attach_spotlight(SimpleNamespace(drain_actions=lambda: []), passive=True)
        start = state.guide_index
        rows = state.guide_rows()
        self.assertTrue(self.window.handle_spotlight_action(SimpleNamespace(kind="middle")))
        expected = (start + 1) % len(rows)
        self.assertEqual(state.guide_index, expected)
        event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Right, Qt.KeyboardModifier.NoModifier)
        self.window.keyPressEvent(event)
        self.assertEqual(state.guide_index, expected)
        self.assertGreaterEqual(self.window._remote_dedupe_count, 1)

        # Qt first, then HID: the second source is suppressed.
        self.window._remote_last.clear()
        self.window.keyPressEvent(event)
        qt_expected = (expected + 1) % len(rows)
        self.assertEqual(state.guide_index, qt_expected)
        self.assertFalse(self.window.handle_spotlight_action(SimpleNamespace(kind="middle")))
        self.assertEqual(state.guide_index, qt_expected)

    def test_passive_qt_arrows_route_to_remote_channel_navigation(self):
        state = self.state
        state.open_guide()
        state.guide_focus_zone = "filter"
        category = state.guide_category
        self.window.attach_spotlight(SimpleNamespace(drain_actions=lambda: []), passive=True)
        start = state.guide_index
        event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Right, Qt.KeyboardModifier.NoModifier)
        self.window.keyPressEvent(event)
        self.assertEqual(state.guide_category, category)
        self.assertEqual(state.guide_focus_zone, "channels")
        self.assertEqual(state.guide_index, (start + 1) % len(state.guide_rows()))

    def test_empty_guide_filter_stops_obsolete_preview_decoder(self):
        class FakeSession:
            ipc = None

            def __init__(self):
                self.stopped = False
                self.closed = False

            def stop(self):
                self.stopped = True

            def close(self):
                self.closed = True

        state = self.state
        state.favorites.clear()
        state.open_guide()
        options = state.guide_category_options()
        state.guide_category = next(i for i, (key, _label) in enumerate(options) if key == "favorites")
        self.assertEqual(state.guide_rows(), [])
        preview = self.window._preview
        fake = FakeSession()
        preview.target_key = "mice"
        preview.session_key = "mice"
        preview.session = fake
        preview.surface.setGeometry(QRect(0, 0, 320, 180))
        preview.surface.show()
        self.window._sync_preview()
        self.assertTrue(fake.stopped)
        self.assertTrue(fake.closed)
        self.assertIsNone(preview.session)
        self.assertEqual(preview.surface._mode, "status")
        self.assertFalse(preview.surface.isVisible())

    def test_native_playback_controls_route_to_session_and_menu_keeps_decoder(self):
        class FakeSession:
            ipc = None

            def __init__(self):
                self._muted = True
                self._volume = 100
                self.paused_value = False
                self.cycle_calls = 0
                self.stopped = False
                self.closed = False

            def connect_ipc(self, _timeout=0.0):
                return False

            def poll(self):
                return None

            def buffering(self):
                return False

            def muted(self):
                return self._muted

            def volume(self):
                return self._volume

            def subtitle_label(self):
                return "SUBTITLES OFF"

            def set_muted(self, value):
                self._muted = bool(value)
                return True

            def set_volume(self, value):
                self._volume = int(value)
                return True

            def set_paused(self, value):
                self.paused_value = bool(value)
                return True

            def cycle_subtitles(self):
                self.cycle_calls += 1
                return "SUBTITLES: ENGLISH"

            def stop(self):
                self.stopped = True

            def close(self):
                self.closed = True

        state = self.state
        state.open_guide()
        state.playback = {
            "kind": "channel", "channel_key": "mice", "channel_number": "27",
            "volume": 70, "muted": False, "subtitles": False, "paused": False,
            "controls_visible": False,
        }
        state.overlay = "playback"
        self.window.show()
        self.app.processEvents()
        preview = self.window._preview
        fake = FakeSession()
        preview.engaged = True
        preview.target_key = "mice"
        preview.session_key = "mice"
        preview.session = fake
        preview.surface.setGeometry(QRect(0, 0, 640, 360))
        preview.surface.show()

        self.window._after_key()
        self.assertTrue(state.playback["muted"])
        self.assertEqual(state.playback["volume"], 100)

        state.toggle_mute()
        self.window._after_key()
        self.assertFalse(state.playback["muted"])
        self.assertFalse(fake.muted())

        state.adjust_volume(-10)
        self.window._after_key()
        self.assertEqual(state.playback["volume"], 90)
        self.assertEqual(fake.volume(), 90)

        state.toggle_subtitles()
        self.window._after_key()
        self.assertEqual(fake.cycle_calls, 1)
        self.assertTrue(state.playback["subtitles"])

        state._playback_top_short()
        self.window._after_key()
        self.assertEqual(state.overlay, "control_menu")
        self.assertIs(preview.session, fake)
        self.assertFalse(fake.stopped)
        self.assertFalse(fake.closed)
        self.assertFalse(preview.surface.isVisible())

        state.back()
        self.window._after_key()
        self.assertEqual(state.overlay, "playback")
        self.assertIs(preview.session, fake)
        self.assertTrue(preview.surface.isVisible())

    def test_control_menu_and_remote_map_paint_without_error(self):
        state = self.state
        state.open_guide()
        state.apply_remote_button("top")
        state.open_control_menu()
        self.window.resize(1280, 720)
        self.window.show()
        self.app.processEvents()
        image = self.window.grab().toImage()
        self.assertGreater(image.width(), 0)
        state.back()
        state.overlay = None
        state.open_remote_map()
        self.window.update()
        self.app.processEvents()
        image = self.window.grab().toImage()
        self.assertGreater(image.width(), 0)

    def _press(self, key, text: str = ""):
        self.window.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier, text))

    def test_keyboard_shortcuts_navigate_sections_and_overlays(self):
        state = self.state
        self._press(Qt.Key.Key_M)
        self.assertEqual(state.section, "movies")
        self._press(Qt.Key.Key_T)
        self.assertEqual(state.section, "series")
        self._press(Qt.Key.Key_O)
        self.assertEqual(state.section, "ondemand")
        self._press(Qt.Key.Key_H)
        self.assertEqual(state.section, "home")
        self.assertIsNone(state.overlay)

        self._press(Qt.Key.Key_G)
        self.assertEqual(state.overlay, "guide")
        rows = state.guide_rows()
        self.assertTrue(rows)
        self._press(Qt.Key.Key_F)
        self.assertIn(rows[state.guide_index].id, state.favorites)
        self._press(Qt.Key.Key_Escape)
        self.assertIsNone(state.overlay)

        self._press(Qt.Key.Key_O)
        self._press(Qt.Key.Key_S)
        self.assertEqual(state.overlay, "keyboard")
        self.assertEqual(state.keyboard.get("target"), "ondemand")
        self._press(Qt.Key.Key_M, "m")
        self.assertEqual(state.overlay, "keyboard")
        self.assertEqual(state.keyboard.get("text"), "M")
        self.assertEqual(state.section, "ondemand")
        self._press(Qt.Key.Key_Escape)
        self.assertIsNone(state.overlay)

    def test_keyboard_digits_playback_volume_and_fullscreen(self):
        state = self.state
        self._press(Qt.Key.Key_H)
        channel_before = state.tuned_channel
        self._press(Qt.Key.Key_PageDown)
        self.assertNotEqual(state.tuned_channel, channel_before)
        self._press(Qt.Key.Key_3, "3")
        self.assertEqual(state.digit_buffer, "3")
        state.digit_buffer = ""

        volume_before = state._prototype_volume
        self._press(Qt.Key.Key_Plus)
        self.assertGreater(state._prototype_volume, volume_before)
        self._press(Qt.Key.Key_Minus)
        self.assertEqual(state._prototype_volume, volume_before)

        self._press(Qt.Key.Key_G)
        self.assertEqual(state.overlay, "guide")
        self._press(Qt.Key.Key_Return)
        self.assertEqual(state.overlay, "playback")
        self._press(Qt.Key.Key_Space)
        self.assertTrue(state.playback.get("paused"))
        self._press(Qt.Key.Key_Space)
        self.assertFalse(state.playback.get("paused"))
        self._press(Qt.Key.Key_Escape)
        self.assertNotEqual(state.overlay, "playback")

        self._press(Qt.Key.Key_F11)
        self.assertTrue(self.window.isFullScreen())
        self._press(Qt.Key.Key_F11)
        self.assertFalse(self.window.isFullScreen())


if __name__ == "__main__":
    unittest.main()

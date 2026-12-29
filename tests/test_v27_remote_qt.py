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
        self.window.stop_spotlight()
        self.window._preview.close()
        self.window.close()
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


if __name__ == "__main__":
    unittest.main()

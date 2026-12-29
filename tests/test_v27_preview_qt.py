from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

try:
    from PyQt6.QtWidgets import QApplication, QWidget
    from v27_preview import NativeGuidePreview, PreviewSurface
except Exception:
    QApplication = None
    QWidget = None
    NativeGuidePreview = None
    PreviewSurface = None


@unittest.skipIf(QApplication is None, "PyQt6 and its native runtime libraries are unavailable")
class QtGuidePreviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["mattflix-qt-preview-tests"])

    def test_original_channel_animation_renders_to_native_surface(self):
        import channels

        host = QWidget()
        surface = PreviewSurface(host)
        surface.setGeometry(0, 0, 640, 360)
        surface.set_channel(channels.create_channel("mice", 96, 34, ui_visible=False))
        host.show()
        surface.show()
        self.app.processEvents()
        image = surface.grab().toImage()
        self.assertEqual((image.width(), image.height()), (640, 360))
        colors = {image.pixelColor(x, y).name() for x in range(0, 640, 11) for y in range(0, 360, 11)}
        self.assertGreater(len(colors), 3)
        surface.set_channel(None)
        host.close()

    def test_virtual_program_preview_uses_current_wall_clock_offset(self):
        with tempfile.TemporaryDirectory(prefix="mattflix-synthetic-preview-") as tmp:
            media_path = Path(tmp) / "authorized-synthetic.mp4"
            media_path.write_bytes(b"synthetic test media container")
            movie = SimpleNamespace(
                title="Synthetic Scheduled Feature", movie_id="synthetic-feature",
                effective_duration=180.0,
            )
            slot = SimpleNamespace(movie=movie, offset=37.5)
            service = SimpleNamespace(
                slot_at=lambda now, key: slot,
                materialize_movie=lambda item: str(media_path),
            )
            state = SimpleNamespace(env={"CATFLIX_APP_SETTINGS": str(Path(tmp) / "settings.json")}, _cinema=service)
            host = QWidget()
            preview = NativeGuidePreview(host, state)
            try:
                scheduled = preview._resolve("cinema", False)["media"]
                restarted = preview._resolve("cinema", True)["media"]
                self.assertEqual(scheduled.source, str(media_path))
                self.assertAlmostEqual(scheduled.start_position, 37.5)
                self.assertEqual(restarted.start_position, 0.0)
            finally:
                preview.close()
                host.close()

    def test_future_schedule_shows_airtime_instead_of_tuning_early(self):
        with tempfile.TemporaryDirectory(prefix="mattflix-preview-settings-") as tmp:
            state = SimpleNamespace(env={"CATFLIX_APP_SETTINGS": str(Path(tmp) / "settings.json")})
            host = QWidget()
            preview = NativeGuidePreview(host, state)
            future = time.time() + 3600
            try:
                preview.update(visible=True, key="mice", program_start=future, program_end=future + 1800)
                preview.changed_at = time.monotonic() - 1.0
                preview.update(visible=True, key="mice", program_start=future, program_end=future + 1800)
                self.assertIn("Upcoming program", preview.surface._status)
                self.assertFalse(preview.pending)
                self.assertIsNone(preview.session)
            finally:
                preview.close()
                host.close()


if __name__ == "__main__":
    unittest.main()

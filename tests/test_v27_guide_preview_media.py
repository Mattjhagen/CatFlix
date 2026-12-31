"""Guide preview media-path, recovery and layout regression tests."""

from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path

import playback
from types import SimpleNamespace
from unittest import mock

from cinema import clean_display_title
from v27_state import clean_title

try:
    from PyQt6.QtCore import QPoint, QPointF, QRect, QRectF, QEvent, Qt
    from PyQt6.QtGui import QKeyEvent, QMouseEvent
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication, QWidget
    from v27_preview import NativeGuidePreview
    from v27_qt import PrototypeWindow, guide_info_layout, guide_progress_timing
    from v27_state import PrototypeState
except Exception:  # pragma: no cover - Qt runtime unavailable
    QApplication = QWidget = NativeGuidePreview = PrototypeWindow = None
    PrototypeState = None
    QPoint = QRect = QRectF = QEvent = Qt = QKeyEvent = QTest = None
    guide_info_layout = guide_progress_timing = None


class FakeMount:
    instances = []
    fail_remaining = 0
    fail_hosts = set()
    existing_mounted_hosts = set()
    mapping = {}

    def __init__(self, host, root, **kwargs):
        self.host = host
        self.root = root
        self.error = ""
        self.mount_calls = 0
        self.unmount_calls = 0
        self.healthy = True
        self._mounted = False
        self._we_mounted = False
        FakeMount.instances.append(self)

    def is_mounted(self):
        return self._mounted or self.host in FakeMount.existing_mounted_hosts

    def adopt_if_mounted(self):
        if self.is_mounted():
            self._mounted = True
            self._we_mounted = False
            return True
        return False

    def health_check(self, timeout=2.0):
        return bool(self.is_mounted() and self.healthy)

    def mount(self):
        self.mount_calls += 1
        if FakeMount.fail_remaining > 0:
            FakeMount.fail_remaining -= 1
            self.error = "SSHFS MOUNT FAILED"
            return ""
        if self.host in FakeMount.fail_hosts:
            self.error = "SSHFS MOUNT FAILED: Permission denied (publickey,password)"
            return ""
        self._mounted = True
        self._we_mounted = True
        return "/mnt/fake"

    def local_path(self, path):
        return FakeMount.mapping.get(str(path), "")

    def unmount(self, force=False):
        self.unmount_calls += 1
        if not self._we_mounted and not force:
            return
        self._mounted = False
        self._we_mounted = False
        FakeMount.existing_mounted_hosts.discard(self.host)


@unittest.skipIf(NativeGuidePreview is None, "PyQt6 and its native runtime libraries are unavailable")
class GuidePreviewMediaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["mattflix-guide-preview-tests"])

    def setUp(self):
        FakeMount.instances = []
        FakeMount.fail_remaining = 0
        FakeMount.fail_hosts = set()
        FakeMount.existing_mounted_hosts = set()
        FakeMount.mapping = {}
        discover = mock.patch("playback.discover_r510_lan_host", return_value="")
        discover.start()
        self.addCleanup(discover.stop)
        self._tmp = tempfile.TemporaryDirectory(prefix="midnight-guide-preview-media-")
        self.tmp = Path(self._tmp.name)
        self.host = QWidget()
        self.settings_path = str(self.tmp / "settings.json")
        self.state = SimpleNamespace(
            _cinema=None, ondemand=None, guide_start_over=False,
            env={"HOME": str(self.tmp), "CATFLIX_APP_SETTINGS": self.settings_path},
        )
        self.preview = NativeGuidePreview(self.host, self.state)
        self.preview.settings.guide_preview_mode = "live_muted"

    def tearDown(self):
        self.preview.close()
        self.host.close()
        self.host.deleteLater()
        self.app.processEvents()
        self._tmp.cleanup()

    def _movie(self, remote_path, title="The Good Dinosaur 2068 360p"):
        return SimpleNamespace(
            source="ssh", path=remote_path, title=title, movie_id="m-good",
            effective_duration=100.0,
        )

    def _service(self, movie, offset=12.0):
        library = SimpleNamespace(
            remote_root="/srv/storage/MBMovies/MBDownload",
            ssh_client=SimpleNamespace(host="r510"),
            validate_remote_path=lambda path: path,
        )
        slot = SimpleNamespace(movie=movie, offset=offset)
        materialize = mock.Mock(side_effect=AssertionError("preview must not copy the movie"))
        return SimpleNamespace(
            library=library,
            slot_at=lambda now, key: slot,
            virtual_channel_status=lambda key, now: "VIRTUAL LINEAR TV READY",
            materialize_movie=materialize,
        )

    def test_scheduled_cinema_uses_shared_read_only_mount_and_cleans_title(self):
        actual = self.tmp / "movie.mp4"
        actual.write_bytes(b"authorized media test placeholder")
        remote = "/srv/storage/MBMovies/MBDownload/The Good Dinosaur_2068_360p.mp4"
        FakeMount.mapping = {remote: str(actual)}
        movie = self._movie(remote)
        service = self._service(movie, offset=12.0)
        self.state._cinema = service
        with mock.patch("playback.SshfsMount", FakeMount):
            result = self.preview._resolve("cinema_family", False)
        self.assertNotIn("status", result)
        media = result["media"]
        self.assertEqual(media.source, str(actual))
        self.assertEqual(media.start_position, 12.0)
        self.assertEqual(media.duration, 100.0)
        self.assertEqual(media.title, "The Good Dinosaur")
        service.materialize_movie.assert_not_called()
        self.assertEqual(len(FakeMount.instances), 1)
        self.assertEqual(FakeMount.instances[0].mount_calls, 1)

        # On Demand reuses the exact same mount instead of mounting again.
        ondemand_movie = self._movie(remote, title="On Demand Copy 2068 360p")
        self.state.ondemand = SimpleNamespace(
            find=lambda movie_id: ondemand_movie,
            info=lambda item: {"title": "The Good Dinosaur"},
            resume_position=lambda item: 33.0,
        )
        with mock.patch("playback.SshfsMount", FakeMount):
            second = self.preview._resolve("ondemand:m-good", False)
        self.assertEqual(second["media"].source, str(actual))
        self.assertEqual(second["media"].start_position, 33.0)
        self.assertEqual(len(FakeMount.instances), 1)
        self.assertEqual(FakeMount.instances[0].mount_calls, 1)

    def test_mount_failure_backs_off_then_recovers_automatically(self):
        actual = self.tmp / "movie.mp4"
        actual.write_bytes(b"authorized media test placeholder")
        remote = "/srv/storage/MBMovies/MBDownload/The Good Dinosaur_2068_360p.mp4"
        FakeMount.mapping = {remote: str(actual)}
        movie = self._movie(remote)
        self.state._cinema = self._service(movie)
        FakeMount.fail_remaining = 1
        with mock.patch("playback.SshfsMount", FakeMount):
            failed = self.preview._resolve("cinema_family", False)
            self.assertIn("Scheduled program unavailable", failed["status"])
            self.assertIn("R510 library unavailable", failed["status"])
            self.assertEqual(len(FakeMount.instances), 1)
            # No reconnect attempt while the bounded backoff is active, even
            # while the user keeps highlighting other channels in the Guide.
            for key in ("cinema_action_live", "cinema_drama", "cinema_thriller"):
                again = self.preview._resolve(key, False)
                self.assertIn("R510 library unavailable", again["status"])
            self.assertEqual(len(FakeMount.instances), 1)
            self.preview._media_connection.retry_after = 0.0
            # Once the backoff elapses, the same shared connection recovers.
            recovered = self.preview._resolve("cinema_family", False)
        self.assertNotIn("status", recovered)
        self.assertEqual(recovered["media"].source, str(actual))
        self.assertEqual(len(FakeMount.instances), 2)
        self.assertEqual(self.preview._media_connection.failures, 0)

    def test_lan_host_is_preferred_and_tailscale_alias_is_fallback(self):
        actual = self.tmp / "movie.mp4"
        actual.write_bytes(b"authorized media test placeholder")
        remote = "/srv/storage/MBMovies/MBDownload/The Good Dinosaur_2068_360p.mp4"
        FakeMount.mapping = {remote: str(actual)}
        movie = self._movie(remote)
        self.state._cinema = self._service(movie)
        with mock.patch("playback.discover_r510_lan_host", return_value="192.168.0.169"), mock.patch("playback.SshfsMount", FakeMount):
            result = self.preview._resolve("cinema_family", False)
        self.assertNotIn("status", result)
        self.assertEqual([m.host for m in FakeMount.instances], ["192.168.0.169", "r510"])
        self.assertEqual([m.mount_calls for m in FakeMount.instances], [1, 0])
        self.assertEqual(self.preview._media_connection.host, "192.168.0.169")

        # If LAN authentication is unavailable, the configured Tailscale alias
        # is tried and used; no key or host-key checking is weakened.
        FakeMount.instances = []
        FakeMount.fail_hosts = {"192.168.0.169"}
        self.preview._close_ondemand_mount()
        with mock.patch("playback.discover_r510_lan_host", return_value="192.168.0.169"), mock.patch("playback.SshfsMount", FakeMount):
            fallback = self.preview._resolve("cinema_family", False)
        self.assertNotIn("status", fallback)
        self.assertEqual([m.host for m in FakeMount.instances], ["192.168.0.169", "r510"])
        self.assertEqual([m.mount_calls for m in FakeMount.instances], [1, 1])
        self.assertEqual(self.preview._media_connection.host, "r510")

    def test_existing_live_mount_is_adopted_without_new_authentication(self):
        actual = self.tmp / "movie.mp4"
        actual.write_bytes(b"authorized media test placeholder")
        remote = "/srv/storage/MBMovies/MBDownload/The Good Dinosaur_2068_360p.mp4"
        FakeMount.mapping = {remote: str(actual)}
        FakeMount.existing_mounted_hosts = {"r510"}
        movie = self._movie(remote)
        self.state._cinema = self._service(movie)
        with mock.patch("playback.SshfsMount", FakeMount):
            result = self.preview._resolve("cinema_family", False)
            second = self.preview._resolve("cinema_action_live", False)
        self.assertNotIn("status", result)
        self.assertNotIn("status", second)
        self.assertEqual(FakeMount.instances[0].mount_calls, 0)
        self.assertEqual(len(FakeMount.instances), 1)
        self.assertEqual(self.preview._media_connection.failures, 0)

    def test_media_health_monitor_drops_dead_mount_and_recovers(self):
        actual = self.tmp / "movie.mp4"
        actual.write_bytes(b"authorized media test placeholder")
        remote = "/srv/storage/MBMovies/MBDownload/The Good Dinosaur_2068_360p.mp4"
        FakeMount.mapping = {remote: str(actual)}
        movie = self._movie(remote)
        service = self._service(movie)
        self.state._cinema = service

        class FakeSession:
            ipc = None
            def __init__(self):
                self.stopped = False
                self.closed = False
            def stop(self):
                self.stopped = True
            def close(self):
                self.closed = True

        with mock.patch("playback.SshfsMount", FakeMount):
            result = self.preview._resolve("cinema_family", False)
            self.assertNotIn("status", result)
            connection = self.preview._media_connection
            first_mount = connection.mount
            first_mount.healthy = False
            fake_session = FakeSession()
            self.preview.session = fake_session
            self.preview.session_key = "cinema_family"
            self.preview.target_key = "cinema_family"
            self.preview._health_check_at = 0.0
            self.preview._monitor_media_health()
            deadline = time.monotonic() + 2.0
            while not self.preview._media_unhealthy and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertTrue(self.preview._media_unhealthy)
            self.assertIsNone(connection.mount)
            now = time.time()
            self.preview.update(
                visible=True, key="cinema_family", rect=QRect(0, 0, 300, 160),
                program_start=now - 10.0, program_end=now + 100.0,
            )
            self.assertTrue(fake_session.stopped)
            self.assertTrue(fake_session.closed)
            self.assertIn("reconnecting", self.preview.status_text)
            # Recovery uses the shared connection after the retry window.
            connection.retry_after = 0.0
            self.preview.failed_key = ""
            recovered = self.preview._resolve("cinema_family", False)
        self.assertNotIn("status", recovered)
        self.assertEqual(len(FakeMount.instances), 2)
        self.assertIsNot(connection.mount, first_mount)

    def test_retry_now_reports_connection_and_recovers_after_loss(self):
        actual = self.tmp / "movie.mp4"
        actual.write_bytes(b"authorized media test placeholder")
        remote = "/srv/storage/MBMovies/MBDownload/The Good Dinosaur_2068_360p.mp4"
        FakeMount.mapping = {remote: str(actual)}
        movie = self._movie(remote)
        self.state._cinema = self._service(movie)
        with mock.patch("playback.SshfsMount", FakeMount):
            result = self.preview._resolve("cinema_family", False)
            self.assertNotIn("status", result)
            connection = self.preview._media_connection
            connected = connection.status()
            self.assertTrue(connected["connected"])
            self.assertEqual(connected["label"], "CONNECTED · TAILSCALE")
            self.assertTrue(connected["read_only"])
            self.assertTrue(connected["dedicated_key"])
            first_mount = connection.mount
            first_mount.healthy = False
            self.assertFalse(connection.check_health())
            recovering = connection.status()
            self.assertFalse(recovering["connected"])
            self.assertEqual(recovering["label"], "RECONNECTING")
            recovered = connection.retry_now()
            self.assertIsNotNone(recovered)
            self.assertIsNot(connection.mount, first_mount)
            self.assertTrue(connection.status()["connected"])
            self.assertEqual(len(FakeMount.instances), 2)
            self.assertEqual(connection.failures, 0)

    def test_state_owned_connection_stays_open_when_preview_closes(self):
        actual = self.tmp / "movie.mp4"
        actual.write_bytes(b"authorized media test placeholder")
        remote = "/srv/storage/MBMovies/MBDownload/The Good Dinosaur_2068_360p.mp4"
        FakeMount.mapping = {remote: str(actual)}
        self.state._cinema = self._service(self._movie(remote))
        connection = playback.PersistentMediaMount("r510", "/srv/storage/MBMovies/MBDownload")
        self.state.media_connection = lambda host, root: connection
        with mock.patch("playback.SshfsMount", FakeMount):
            result = self.preview._resolve("cinema_family", False)
            self.assertNotIn("status", result)
            self.assertIs(self.preview._media_connection, connection)
            self.assertFalse(self.preview._media_connection_owned)
            first_mount = connection.mount
            self.preview.close()
            self.assertIs(connection.mount, first_mount)
            self.assertEqual(first_mount.unmount_calls, 0)
        connection.close()

    def test_stale_request_cancelled_debounce_preserved_and_backoff_bounded(self):
        now = time.time()
        rect = QRect(0, 0, 300, 160)
        start, end = now - 1800.0, now + 1800.0
        self.preview.update(visible=True, key="cinema_action", rect=rect, program_start=start, program_end=end)
        self.assertEqual(self.preview.target_key, "cinema_action")
        self.assertFalse(self.preview.pending, "800 ms debounce must delay resolution")

        self.preview.generation = 5
        self.preview.pending = True
        self.preview.pending_key = "cinema_action"
        self.preview.failed_key = "cinema_action"
        self.preview.update(visible=True, key="cinema_drama", rect=rect, program_start=start, program_end=end)
        self.assertEqual(self.preview.target_key, "cinema_drama")
        self.assertFalse(self.preview.pending)
        self.assertEqual(self.preview.generation, 6)
        self.assertEqual(self.preview.failed_key, "")
        self.assertEqual(self.preview.surface._status, "Loading preview…")

        # An obsolete result is dropped and cannot clear or fail the new target.
        self.preview.results.put((5, "cinema_action", {"status": "old failure"}))
        self.preview._drain_results()
        self.assertFalse(self.preview.pending)
        self.assertEqual(self.preview.failed_key, "")
        self.assertEqual(self.preview.surface._status, "Loading preview…")

        # The retained 800 ms dwell starts a new request only after selection settles.
        self.preview.changed_at = time.monotonic() - 1.0
        with mock.patch.object(self.preview, "_resolve", return_value={"status": "temporary error"}):
            self.preview.update(visible=True, key="cinema_drama", rect=rect, program_start=start, program_end=end)
            self.assertTrue(self.preview.pending)
            self.assertIsNotNone(self.preview._resolve_thread)
            self.preview._resolve_thread.join(2.0)
        self.preview._drain_results()
        self.assertEqual(self.preview.failed_key, "cinema_drama")

        first_delay = self.preview.retry_after - time.monotonic()
        self.preview._fail("cinema_drama", "temporary error")
        second_delay = self.preview.retry_after - time.monotonic()
        self.assertGreater(first_delay, 0.0)
        self.assertGreater(second_delay, first_delay)
        self.assertLessEqual(second_delay, 15.5)

    def test_off_state_is_distinct_and_fullscreen_reuses_guide_session(self):
        now = time.time()
        rect = QRect(0, 0, 300, 160)
        self.preview.settings.guide_preview_mode = "off"
        self.preview.update(visible=True, key="mice", rect=rect)
        self.assertFalse(self.preview.surface.isVisible())
        self.assertFalse(self.preview.pending)
        self.assertEqual(self.preview.status_text, "Live preview is off")

        class FakeSession:
            ipc = None
            def __init__(self):
                self.stopped = False
                self.closed = False
            def connect_ipc(self, timeout=0.0):
                return False
            def poll(self):
                return None
            def buffering(self):
                return False
            def stop(self):
                self.stopped = True
            def close(self):
                self.closed = True

        self.preview.settings.guide_preview_mode = "live_muted"
        fake = FakeSession()
        self.preview.target_key = "cinema"
        self.preview.target_program_start = now - 10.0
        self.preview.target_program_end = now + 1800.0
        self.preview.session_key = "cinema"
        self.preview.session = fake
        self.preview.changed_at = time.monotonic() - 2.0
        generation = self.preview.generation
        self.preview.update(
            visible=True, key="cinema", rect=self.host.rect(), fullscreen=True,
            program_start=0.0, program_end=0.0, force=True,
        )
        self.assertIs(self.preview.session, fake)
        self.assertFalse(fake.stopped)
        self.assertEqual(self.preview.generation, generation)

        # A real scheduled boundary still cancels the old program and debounces.
        self.preview.changed_at = time.monotonic() - 2.0
        self.preview.update(
            visible=True, key="cinema", rect=rect,
            program_start=now + 1800.0, program_end=now + 3600.0,
        )
        self.assertFalse(self.preview.session is fake)
        self.assertTrue(fake.stopped)
        self.assertTrue(fake.closed)
        self.assertGreater(self.preview.generation, generation)
        self.assertFalse(self.preview.pending)
        self.assertGreater(time.monotonic() - self.preview.changed_at, -1.0)
        self.assertLess(time.monotonic() - self.preview.changed_at, 0.8)


class GuideTextAndLayoutTests(unittest.TestCase):
    def test_titles_drop_resolution_and_file_identifiers(self):
        cases = {
            "Good Kill 2924 360p": "Good Kill",
            "The Good Dinosaur 2068 360p": "The Good Dinosaur",
            "The Good Dinosaur (2015) 1080p BluRay x264-YTS.MX.mkv": "The Good Dinosaur (2015)",
            "Good Kill_2924_360p.mp4": "Good Kill",
            "Finding Nemo 902 360p": "Finding Nemo",
            "The Book of Eli 1750 360p": "The Book of Eli",
            "The Hunger Games\uf022 Mockingjay - Part 1 472 360p": "The Hunger Games' Mockingjay - Part 1",
            "Family Guy 3 S05E02 1080p": "Family Guy S05E02",
            "Family Guy_3_S05E02_1080p.mkv": "Family Guy S05E02",
            "1917 20509 360p": "1917",
            "Blade Runner 2049": "Blade Runner 2049",
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(clean_title(raw), expected)
                self.assertEqual(clean_display_title(raw), expected)

    def test_progress_and_remaining_minutes_agree(self):
        self.assertEqual(guide_progress_timing(1000.0, 2800.0, 1000.0), (0.0, 30, 30))
        fraction, remaining, total = guide_progress_timing(1000.0, 2800.0, 1900.0)
        self.assertAlmostEqual(fraction, 0.5, places=6)
        self.assertEqual(remaining, 15)
        self.assertEqual(total, 30)
        fraction, remaining, _total = guide_progress_timing(1000.0, 2800.0, 2791.0)
        self.assertGreater(fraction, 0.99)
        self.assertEqual(remaining, 1)
        self.assertEqual(guide_progress_timing(1000.0, 2800.0, 2800.0), (1.0, 0, 30))
        self.assertEqual(guide_progress_timing(1000.0, 2800.0, 1900.0, enabled=False), (0.0, 0, 30))

    def test_info_rectangles_never_overlap_at_common_window_sizes(self):
        for width, height in ((340, 300), (420, 360), (500, 450), (640, 560)):
            info = QRectF(0, 0, width, height)
            for actions in (4, 6):
                for details, source in ((False, False), (True, False), (True, True)):
                    with self.subTest(width=width, height=height, actions=actions, details=details, source=source):
                        layout = guide_info_layout(info, actions, has_details=details, has_source=source)
                        art = layout["art"]
                        title = layout["title"]
                        synopsis = layout["synopsis"]
                        timing = layout["timing"]
                        progress = layout["progress"]
                        now_rect = layout["now"]
                        next_rect = layout["next"]
                        meta = layout["meta"]
                        details_rect = layout["details"]
                        source_rect = layout["source"]
                        fresh_rect = layout["fresh"]
                        buttons_y = float(layout["buttons_y"])
                        rects = [art, title, synopsis, timing, progress, now_rect, next_rect, meta]
                        if layout["show_details"]:
                            rects.append(details_rect)
                        if layout["show_source"]:
                            rects.extend([source_rect, fresh_rect])
                        for rect in rects:
                            self.assertGreaterEqual(rect.top(), info.top() - 0.001)
                            self.assertLessEqual(rect.bottom(), buttons_y + 0.001)
                            self.assertGreaterEqual(rect.left(), info.left() - 0.001)
                            self.assertLessEqual(rect.right(), info.right() + 0.001)
                            self.assertGreaterEqual(rect.height(), -0.001)
                        self.assertLessEqual(art.bottom(), title.top() + 0.001)
                        self.assertLessEqual(title.bottom(), synopsis.top() + 0.001)
                        self.assertLessEqual(synopsis.bottom(), timing.top() + 0.001)
                        self.assertLessEqual(timing.bottom(), progress.top() + 0.001)
                        self.assertLessEqual(progress.bottom(), now_rect.top() + 0.001)
                        self.assertLessEqual(now_rect.bottom(), next_rect.top() + 0.001)
                        self.assertLessEqual(next_rect.bottom(), meta.top() + 0.001)
                        if layout["show_details"]:
                            self.assertLessEqual(meta.bottom(), details_rect.top() + 0.001)
                            self.assertLessEqual(details_rect.bottom(), buttons_y + 0.001)
                        if layout["show_source"]:
                            self.assertLessEqual(source_rect.bottom(), fresh_rect.top() + 0.001)
                            self.assertLessEqual(fresh_rect.bottom(), buttons_y + 0.001)
                        cols = int(layout["button_cols"])
                        rows = (actions + cols - 1) // cols
                        button_bottom = buttons_y + rows * 34.0 + (rows - 1) * 7.0
                        self.assertLessEqual(button_bottom, info.bottom() + 0.001)



@unittest.skipIf(PrototypeWindow is None, "PyQt6 and its native runtime libraries are unavailable")
class GuideActionPanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["mattflix-guide-action-tests"])

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="midnight-guide-actions-")
        self.tmp = Path(self._tmp.name)
        self.movie = SimpleNamespace(
            title="Mouse Hunt", movie_id="mouse-hunt", duration=5400.0,
            effective_duration=5400.0, genres=("family",), media_kind="movie",
            series="", season=0, episode=0,
        )
        self.watchlist = set()
        owner = self

        class FakeCinema:
            source_summary = "TEST CATALOG"

            def movies(self):
                return [owner.movie]

            def catalog_series(self):
                return []

            def toggle_watchlist(self, movie):
                if movie.movie_id in owner.watchlist:
                    owner.watchlist.remove(movie.movie_id)
                    return False
                owner.watchlist.add(movie.movie_id)
                return True

        self.state = PrototypeState(cinema=FakeCinema(), env={
            "HOME": str(self.tmp),
            "CATFLIX_APP_SETTINGS": str(self.tmp / "settings.json"),
            "CATFLIX_CINEMA_LOCAL_DIR": str(self.tmp / "empty-media"),
            "CATFLIX_YOUTUBE_FIXTURE": "1",
        })
        self.state._guide_selected_movie = lambda: self.movie
        self.state._chromecast_service = SimpleNamespace(
            discovery_state="idle", discovery_active=lambda: False,
            start_discovery=lambda *args: None, devices=lambda: [],
            snapshot=lambda: {"active": False, "devices": []},
        )
        self.state.refresh_cast_devices = lambda: None
        self.window = PrototypeWindow(self.state)
        self.window.resize(1280, 720)
        self.window.show()
        self.app.processEvents()

    def tearDown(self):
        self.window.stop_spotlight()
        self.window._preview.close()
        self.window.close()
        self.window.hide()
        self.window.deleteLater()
        self.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.app.processEvents()
        self._tmp.cleanup()

    def _paint(self) -> None:
        self.window._paint_count = 0
        deadline = time.monotonic() + 2.0
        while self.window._paint_count == 0 and time.monotonic() < deadline:
            self.app.processEvents()
            self.window.repaint()
            self.app.processEvents()
            time.sleep(0.01)
        self.assertGreater(self.window._paint_count, 0, "window did not paint")

    def _reset_guide(self) -> None:
        self.watchlist.clear()
        self.window._preview._save_mode("live_muted")
        self.state.guide_preview_audio = False
        self.state.guide_preview_enabled = True
        self.state.playback = {}
        self.state.playback_overlay_visible = False
        self.state.guide_start_over = False
        self.state.open_guide()
        self.state.guide_focus_zone = "actions"
        self.state.guide_action_index = 0
        self.app.processEvents()

    def test_passive_spotlight_arrows_navigate_all_six_actions_after_tab(self) -> None:
        from types import SimpleNamespace as NS

        self.state.open_guide()
        self.state.guide_focus_zone = "channels"
        self.state.guide_action_index = 0
        self.window.attach_spotlight(NS(drain_actions=lambda: []), passive=True)
        actions = self.state.guide_actions()
        self.assertEqual(
            [item["label"] for item in actions],
            ["Watch Live", "Start Over", "Audio Muted", "Preview Off", "Watch Later", "Cast"],
        )
        self.assertEqual(self.state.guide_action_count(), 6)
        self._paint()
        for index in range(6):
            self.assertIn(f"guide:action:{index}", self.state.focus_geometry)
        QTest.keyClick(self.window, Qt.Key.Key_Tab)
        QTest.keyClick(self.window, Qt.Key.Key_Tab)
        self.assertEqual(self.state.guide_focus_zone, "actions")
        self.assertEqual(self.state.guide_action_index, 0)
        visited = {0}
        # Actual rendered layout: 3 columns x 2 rows.
        for key, expected in (
            (Qt.Key.Key_Right, 1),
            (Qt.Key.Key_Right, 2),
            (Qt.Key.Key_Down, 5),
            (Qt.Key.Key_Left, 4),
            (Qt.Key.Key_Left, 3),
            (Qt.Key.Key_Up, 0),
        ):
            QTest.keyClick(self.window, key)
            self.assertEqual(self.state.guide_focus_zone, "actions")
            self.assertEqual(self.state.guide_action_index, expected)
            visited.add(expected)
            self._paint()
            focused = self.state.focus_geometry[f"guide:action:{expected}"]
            fx, fy, fw, fh = focused
            ring_centres = [(ring.center().x(), ring.center().y()) for ring in self.window._focus_rings]
            self.assertTrue(
                any(abs(cx - (fx + fw / 2.0)) <= 4 and abs(cy - (fy + fh / 2.0)) <= 4 for cx, cy in ring_centres),
                f"amber focus ring does not follow action {expected}",
            )
        self.assertEqual(visited, set(range(6)))

    def test_arrow_keys_in_actions_do_not_change_channel_timeline_or_category(self) -> None:
        from types import SimpleNamespace as NS

        self._reset_guide()
        self.window.attach_spotlight(NS(drain_actions=lambda: []), passive=True)
        self.state.guide_index = min(1, len(self.state.guide_rows()) - 1)
        self.state.guide_time_offset = 4
        category = self.state.guide_category
        channel = self.state.guide_index
        self._paint()
        for key in (
            Qt.Key.Key_Right, Qt.Key.Key_Right, Qt.Key.Key_Down,
            Qt.Key.Key_Left, Qt.Key.Key_Up, Qt.Key.Key_Down, Qt.Key.Key_Left,
        ):
            QTest.keyClick(self.window, key)
        self.assertEqual(self.state.overlay, "guide")
        self.assertEqual(self.state.guide_focus_zone, "actions")
        self.assertEqual(self.state.guide_index, channel)
        self.assertEqual(self.state.guide_time_offset, 4)
        self.assertEqual(self.state.guide_category, category)

    def test_tab_and_shift_tab_cycle_focus_regions_from_actions(self) -> None:
        self._reset_guide()
        self._paint()
        QTest.keyClick(self.window, Qt.Key.Key_Tab)
        self.assertEqual(self.state.guide_focus_zone, "filter")
        self._reset_guide()
        self._paint()
        QTest.keyClick(self.window, Qt.Key.Key_Tab, Qt.KeyboardModifier.ShiftModifier)
        self.assertEqual(self.state.guide_focus_zone, "programs")

    def test_escape_returns_focus_to_guide_before_closing(self) -> None:
        self.state.open_guide()
        self.state.guide_index = min(2, len(self.state.guide_rows()) - 1)
        self.state.guide_focus_zone = "actions"
        self.state.guide_action_index = 3
        self._paint()
        QTest.keyClick(self.window, Qt.Key.Key_Escape)
        self.assertEqual(self.state.overlay, "guide")
        self.assertEqual(self.state.guide_focus_zone, "channels")
        self.assertEqual(self.state.guide_index, min(2, len(self.state.guide_rows()) - 1))
        QTest.keyClick(self.window, Qt.Key.Key_Escape)
        self.assertIsNone(self.state.overlay)

    def test_mouse_hover_and_click_synchronize_action_focus(self) -> None:
        self._reset_guide()
        self._paint()
        rects = {
            payload: rect for kind, rect, payload in self.window._hit_regions
            if kind == "guide_action"
        }
        watch_later = rects[4]
        local = QPointF(int(watch_later.center().x()), int(watch_later.center().y()))
        self.window.mouseMoveEvent(QMouseEvent(
            QEvent.Type.MouseMove, local, local, Qt.MouseButton.NoButton,
            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
        ))
        self.app.processEvents()
        self.assertEqual(self.state.guide_focus_zone, "actions")
        self.assertEqual(self.state.guide_action_index, 4)
        QTest.keyClick(self.window, Qt.Key.Key_Left)
        self.assertEqual(self.state.guide_action_index, 3)
        preview_off = rects[3]
        QTest.mouseClick(
            self.window, Qt.MouseButton.LeftButton,
            pos=QPoint(int(preview_off.center().x()), int(preview_off.center().y())),
        )
        self.app.processEvents()
        self.assertEqual(self.state.guide_focus_zone, "actions")
        self.assertEqual(self.state.guide_action_index, 3)
        self.assertEqual(self.window._preview.mode, "off")

    def test_preview_off_and_on_toggle_via_keyboard_only(self) -> None:
        self.watchlist.clear()
        self.window._preview._save_mode("live_muted")
        self.state.guide_preview_audio = False
        self.state.guide_preview_enabled = True
        self.state.playback = {}
        self.state.playback_overlay_visible = False
        self.state.open_guide()
        self.state.guide_focus_zone = "channels"
        self.state.guide_action_index = 0
        self._paint()
        QTest.keyClick(self.window, Qt.Key.Key_Tab)
        QTest.keyClick(self.window, Qt.Key.Key_Tab)
        QTest.keyClick(self.window, Qt.Key.Key_Down)
        self.assertEqual(self.state.guide_action_index, 3)
        QTest.keyClick(self.window, Qt.Key.Key_Return)
        self.app.processEvents()
        self.assertEqual(self.window._preview.mode, "off")
        self.assertFalse(self.state.guide_preview_enabled)
        self.assertEqual(self.state.guide_actions()[3]["label"], "Preview Live")
        QTest.keyClick(self.window, Qt.Key.Key_Return)
        self.app.processEvents()
        self.assertEqual(self.window._preview.mode, "live_muted")
        self.assertTrue(self.state.guide_preview_enabled)
        self.assertEqual(self.state.guide_actions()[3]["label"], "Preview Off")

    def test_passive_arrows_do_not_trap_other_horizontal_button_panels(self) -> None:
        from types import SimpleNamespace as NS
        from unittest import mock

        self.window.attach_spotlight(NS(drain_actions=lambda: []), passive=True)

        # Smart Downloads action buttons stay horizontal.
        self.state.overlay = None
        self.state.section = "downloads"
        self.state.focus_region = "downloads_actions"
        self.state.download_action_index = 0
        with mock.patch.object(self.state, "current_download_actions", return_value=["primary", "cancel"]):
            QTest.keyClick(self.window, Qt.Key.Key_Right)
            self.assertEqual(self.state.focus_region, "downloads_actions")
            self.assertEqual(self.state.download_action_index, 1)
            QTest.keyClick(self.window, Qt.Key.Key_Left)
            self.assertEqual(self.state.download_action_index, 0)

        # Downloads tabs and universal search tabs move horizontally.
        self.state.focus_region = "downloads_tabs"
        before_tab = self.state.downloads_tab
        QTest.keyClick(self.window, Qt.Key.Key_Right)
        self.assertEqual(self.state.focus_region, "downloads_tabs")
        self.assertNotEqual(self.state.downloads_tab, before_tab)
        self.state.go_section("search")
        self.state.focus_region = "search_tabs"
        before_source = self.state.search_source
        QTest.keyClick(self.window, Qt.Key.Key_Right)
        self.assertEqual(self.state.focus_region, "search_tabs")
        self.assertNotEqual(self.state.search_source, before_source)

        # Remote map Left/Right changes the mapping instead of the row.
        self.state.overlay = None
        self.state.open_remote_map()
        before_row = self.state.remote_map_index
        before_value = self.state.remote_map_rows()[0]["value"]
        QTest.keyClick(self.window, Qt.Key.Key_Right)
        self.assertEqual(self.state.remote_map_index, before_row)
        self.assertNotEqual(self.state.remote_map_rows()[0]["value"], before_value)
        QTest.keyClick(self.window, Qt.Key.Key_Left)
        self.assertEqual(self.state.remote_map_rows()[0]["value"], before_value)

        # Catalog filter chips move horizontally instead of dropping to content.
        self.state.overlay = None
        self.state.go_section("movies")
        self.state.focus_region = "filters"
        self.state.bar_focus_index = 0
        before_bar = self.state.current_filter_bar_key()
        QTest.keyClick(self.window, Qt.Key.Key_Right)
        self.assertNotEqual(self.state.current_filter_bar_key(), before_bar)
        self.assertIn(self.state.focus_region, ("filters", "search"))
        self.assertEqual(self.state.bar_focus_index, 1)

        # Settings Left/Right cycles the selected value, not the row.
        self.state.overlay = None
        self.state.go_section("settings")
        self.state.focus_region = "settings"
        self.state.setting_index = 0
        with mock.patch.object(self.state, "_cycle_setting") as cycle:
            QTest.keyClick(self.window, Qt.Key.Key_Right)
        cycle.assert_called_once_with(1)
        self.assertEqual(self.state.focus_region, "settings")

    def test_all_six_guide_actions_work_with_keyboard_and_mouse(self) -> None:
        from unittest import mock

        with mock.patch.object(
            self.state, "_cast_request_for_selected_guide",
            return_value=({"kind": "channel", "title": "Test Channel"}, ""),
        ):
            self._exercise_six_actions()

    def _exercise_six_actions(self) -> None:
        for mode in ("keyboard", "mouse"):
            for index, action in enumerate(("watch_live", "start_over", "preview_audio", "preview_toggle", "watch_later", "cast")):
                with self.subTest(mode=mode, action=action):
                    self._reset_guide()
                    self.window._paint_count = 0
                    self._paint()
                    if mode == "keyboard":
                        paths = {
                            0: (),
                            1: (Qt.Key.Key_Right,),
                            2: (Qt.Key.Key_Right, Qt.Key.Key_Right),
                            3: (Qt.Key.Key_Down,),
                            4: (Qt.Key.Key_Down, Qt.Key.Key_Right),
                            5: (Qt.Key.Key_Down, Qt.Key.Key_Right, Qt.Key.Key_Right),
                        }
                        self.state.guide_focus_zone = "actions"
                        self.state.guide_action_index = 0
                        for key in paths[index]:
                            QTest.keyClick(self.window, key)
                        self.assertEqual(self.state.guide_action_index, index)
                        QTest.keyClick(self.window, Qt.Key.Key_Return)
                        self.app.processEvents()
                    else:
                        rect = next(
                            rect for kind, rect, payload in reversed(self.window._hit_regions)
                            if kind == "guide_action" and payload == index
                        )
                        QTest.mouseClick(
                            self.window, Qt.MouseButton.LeftButton,
                            pos=QPoint(int(rect.center().x()), int(rect.center().y())),
                        )
                        self.app.processEvents()
                    if action == "watch_live":
                        self.assertEqual(self.state.overlay, "playback")
                        self.assertFalse(self.state.guide_start_over)
                    elif action == "start_over":
                        self.assertEqual(self.state.overlay, "playback")
                        self.assertTrue(self.state.guide_start_over)
                    elif action == "preview_audio":
                        self.assertEqual(self.window._preview.mode, "live_audio")
                        self.assertTrue(self.state.guide_preview_audio)
                        self.assertEqual(self.state.guide_actions()[2]["label"], "Audio On")
                    elif action == "preview_toggle":
                        self.assertEqual(self.window._preview.mode, "off")
                        self.assertFalse(self.state.guide_preview_enabled)
                        self.assertEqual(self.state.guide_actions()[3]["label"], "Preview Live")
                        # Activating it again restores muted live preview.
                        if mode == "keyboard":
                            QTest.keyClick(self.window, Qt.Key.Key_Return)
                        else:
                            rect = next(
                                rect for kind, rect, payload in reversed(self.window._hit_regions)
                                if kind == "guide_action" and payload == index
                            )
                            QTest.mouseClick(
                                self.window, Qt.MouseButton.LeftButton,
                                pos=QPoint(int(rect.center().x()), int(rect.center().y())),
                            )
                        self.app.processEvents()
                        self.assertEqual(self.window._preview.mode, "live_muted")
                        self.assertTrue(self.state.guide_preview_enabled)
                    elif action == "watch_later":
                        self.assertIn("mouse-hunt", self.watchlist)
                        self.assertIn("WATCH LATER", self.state.notice)
                    elif action == "cast":
                        self.assertEqual(self.state.overlay, "cast")


if __name__ == "__main__":
    unittest.main()

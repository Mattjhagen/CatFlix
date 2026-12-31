"""Dedicated fullscreen playback overlay, navigation and MPV integration tests."""

from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from cinema import CinemaState
from v27_state import PrototypeState, UIItem

try:
    from PyQt6.QtCore import QEvent, QPoint, QPointF, QRect, Qt
    from PyQt6.QtGui import QKeyEvent, QMouseEvent
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication
    from v27_qt import PrototypeWindow
except Exception:  # pragma: no cover - Qt runtime unavailable
    QApplication = None
    PrototypeWindow = None
    QEvent = QPoint = QPointF = QRect = Qt = QKeyEvent = QMouseEvent = QTest = None


def _movie(title, movie_id, *, kind="movie", series="", season=0, episode=0,
           genres=("drama",), duration=200.0, mtime=100.0):
    return SimpleNamespace(
        title=title, movie_id=movie_id, media_kind=kind, series=series,
        season=season, episode=episode, genres=tuple(genres), duration=duration,
        effective_duration=duration, metadata_known=True, mtime=mtime,
        source="local", path=f"/tmp/{movie_id}.mp4", width=1280, height=720,
        size=1000, episode_title="",
    )


class PlaybackCinema:
    def __init__(self, state_dir: str, movies) -> None:
        self.state = CinemaState(state_dir)
        self._movies = list(movies)

    def movies(self):
        return list(self._movies)

    def catalog_series(self):
        groups = {}
        for movie in self._movies:
            if movie.media_kind == "episode" and movie.series:
                groups.setdefault(movie.series, []).append(movie)
        return [
            SimpleNamespace(
                title=name, episode_count=len(items),
                season_count=len({m.season for m in items}), year=0,
            )
            for name, items in sorted(groups.items())
        ]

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
        if movie.media_kind != "episode":
            return None
        rows = sorted(
            [m for m in self._movies if m.media_kind == "episode" and m.series == movie.series],
            key=lambda m: (m.season, m.episode),
        )
        current = (movie.season, movie.episode)
        for item in rows:
            if (item.season, item.episode) > current:
                return item
        return None


class PlaybackFixtureMixin:
    def build_state(self) -> PrototypeState:
        self._temp = tempfile.TemporaryDirectory(prefix="midnight-playback-nav-")
        self.tmp = Path(self._temp.name)
        (self.tmp / "cinema").mkdir(parents=True, exist_ok=True)
        movies = [
            _movie("Alpha Movie", "m-alpha", duration=200.0, mtime=400.0),
            _movie("Beta Movie", "m-beta", duration=120.0, mtime=300.0, genres=("comedy",)),
            _movie("Gamma Movie", "m-gamma", duration=150.0, mtime=200.0, genres=("sci-fi",)),
            _movie("Show S01E01", "e-s1-1", kind="episode", series="Show", season=1, episode=1, duration=50.0, mtime=490.0),
            _movie("Show S01E02", "e-s1-2", kind="episode", series="Show", season=1, episode=2, duration=50.0, mtime=480.0),
            _movie("Show S01E03", "e-s1-3", kind="episode", series="Show", season=1, episode=3, duration=50.0, mtime=470.0),
        ]
        self.cinema = PlaybackCinema(str(self.tmp / "cinema"), movies)
        state = PrototypeState(cinema=self.cinema, env={
            "HOME": str(self.tmp),
            "CATFLIX_APP_SETTINGS": str(self.tmp / "settings.json"),
            "CATFLIX_CINEMA_LOCAL_DIR": str(self.tmp / "empty-media"),
            "CATFLIX_YOUTUBE_FIXTURE": "1",
        })
        state.ondemand.toggle_my_list(movies[0])
        state.ondemand.toggle_my_list(movies[1])
        return state

    def open_movie(self, state: PrototypeState, index: int = 0) -> None:
        state.go_section("movies")
        state.set_ondemand_filter("all")
        state.focus_region = "content"
        state.set_focus(index, "movies")
        state.key("select")  # detail
        state.detail_action_index = 0
        state.key("select")  # watch

    def open_episode(self, state: PrototypeState, episode_index: int = 0) -> None:
        state.go_section("series")
        state.focus_region = "content"
        state.series_index = 0
        state.episode_index = episode_index
        state.key("select")  # episode detail
        state.detail_action_index = 0
        state.key("select")  # watch

    def open_channel(self, state: PrototypeState, key: str = "mice") -> None:
        state._tune_channel_key(key)
        state.info_overlay_open = False


class PlaybackNavigationStateTests(PlaybackFixtureMixin, unittest.TestCase):
    def setUp(self):
        self.state = self.build_state()

    def tearDown(self):
        self._temp.cleanup()

    def test_control_model_is_content_aware_and_explains_disabled_actions(self):
        state = self.state
        required = {
            "back", "home", "play_pause", "start_over", "rewind", "forward",
            "seek_bar", "prev_episode", "next_episode", "prev_channel", "next_channel",
            "volume_track", "mute", "subtitles", "audio_track", "info", "cast",
            "exit_fullscreen", "stop_watching",
        }
        self.open_movie(state)
        movie = {row["id"]: row for row in state.playback_controls()}
        self.assertTrue(required.issubset(movie))
        self.assertEqual(movie["back"]["label"], "BACK TO LIBRARY")
        for control_id in ("play_pause", "start_over", "rewind", "forward", "seek_bar", "mute", "audio_track", "info", "cast", "exit_fullscreen", "stop_watching"):
            self.assertTrue(movie[control_id]["enabled"], control_id)
        self.assertFalse(movie["prev_episode"]["enabled"])
        self.assertIn("episode", movie["prev_episode"]["reason"].lower())
        self.assertFalse(movie["prev_channel"]["enabled"])
        self.assertIn("channel", movie["prev_channel"]["reason"].lower())

        state.overlay = None
        state.playback = {}
        self.open_channel(state)
        channel = {row["id"]: row for row in state.playback_controls()}
        self.assertEqual(channel["back"]["label"], "BACK TO GUIDE")
        self.assertTrue(channel["play_pause"]["enabled"])
        self.assertTrue(channel["prev_channel"]["enabled"])
        self.assertTrue(channel["next_channel"]["enabled"])
        for control_id in ("start_over", "rewind", "forward", "seek_bar"):
            self.assertFalse(channel[control_id]["enabled"], control_id)
            self.assertIn("live", channel[control_id]["reason"].lower())

        state.overlay = None
        state.playback = {}
        state._open_youtube_item(UIItem(
            id="youtube:test", title="Official Video", kind="youtube",
            url="https://www.youtube.com/watch?v=test",
            extra={"video_id": "test", "fixture": False},
        ))
        youtube = {row["id"]: row for row in state.playback_controls()}
        for control_id in ("play_pause", "start_over", "rewind", "forward", "seek_bar", "subtitles", "audio_track", "cast"):
            self.assertFalse(youtube[control_id]["enabled"], control_id)
            self.assertIn("youtube", youtube[control_id]["reason"].lower())
        self.assertTrue(youtube["info"]["enabled"])
        self.assertTrue(youtube["stop_watching"]["enabled"])

    def test_enter_escape_overlay_and_exact_library_state_restore(self):
        state = self.state
        state.go_section("movies")
        state.set_ondemand_filter("mylist")
        state.focus_region = "content"
        selected = state.focus_index("movies")
        state.key("select")
        self.assertEqual(state.overlay, "detail")
        state.key("select")
        self.assertEqual(state.overlay, "playback")
        self.assertFalse(state.playback_overlay_visible)

        state.key("select")  # Enter reveals controls
        self.assertTrue(state.playback_overlay_visible)
        self.assertEqual(state.focus_region, "playback_controls")
        self.assertIn("PLAYBACK CONTROLS", state.notice)

        keys = state.playback_control_keys()
        visited = {keys[0]}
        for _ in range(len(keys) - 1):
            state.key("down")
            visited.add(keys[state.playback_control_index])
        self.assertEqual(visited, set(keys))

        # Disabled controls stay reachable and explain why they cannot run.
        prev_ep = keys.index("prev_episode")
        state.playback_control_index = prev_ep
        state.key("select")
        self.assertIn("UNAVAILABLE", state.notice)
        self.assertIn("EPISODE", state.notice)

        opened_id = str(state.playback.get("movie_id") or "")
        state.update_ondemand_playback(42.0, 200.0)
        state.key("back")  # first Escape closes overlay only
        self.assertEqual(state.overlay, "playback")
        self.assertFalse(state.playback_overlay_visible)
        state.key("back")  # second Escape returns to the previous screen
        self.assertEqual(state.overlay, "detail")
        self.assertEqual(state.ondemand_filter, "mylist")
        self.assertEqual(state.focus_index("movies"), selected)
        self.assertEqual(state.ondemand.resume_position(self.cinema.find_movie(opened_id)), 42.0)
        self.assertEqual(state.detail_actions()[0]["label"], "RESUME 0:42")

        state.detail_action_index = 0
        state.key("select")
        self.assertEqual(state.playback.get("resume_position"), 42.0)
        self.assertEqual(state.playback.get("position"), 42.0)

    def test_back_to_library_control_preserves_filter_and_selection(self):
        state = self.state
        state.go_section("movies")
        state.set_ondemand_filter("mylist")
        state.focus_region = "content"
        state.set_focus(0, "movies")
        selected_id = state.items_for_section()[0].id
        state.play_selected_directly()
        self.assertEqual(state.overlay, "playback")
        state.show_playback_overlay()
        keys = state.playback_control_keys()
        state.playback_control_index = keys.index("back")
        state.key("select")
        self.assertIsNone(state.overlay)
        self.assertEqual(state.section, "movies")
        self.assertEqual(state.ondemand_filter, "mylist")
        self.assertEqual(state.focus_region, "content")
        self.assertEqual(state.items_for_section()[state.focus_index("movies")].id, selected_id)

    def test_episode_next_previous_and_seek_start_over(self):
        state = self.state
        self.open_episode(state, 0)
        self.assertEqual(state.playback.get("movie_id"), "e-s1-1")
        model = {row["id"]: row for row in state.playback_controls()}
        self.assertFalse(model["prev_episode"]["enabled"])
        self.assertTrue(model["next_episode"]["enabled"])
        keys = state.playback_control_keys()
        state.show_playback_overlay()
        state.playback_control_index = keys.index("next_episode")
        state.key("select")
        self.assertEqual(state.overlay, "playback")
        self.assertTrue(state.playback_overlay_visible)
        self.assertEqual(state.playback.get("movie_id"), "e-s1-2")
        model = {row["id"]: row for row in state.playback_controls()}
        self.assertTrue(model["prev_episode"]["enabled"])
        self.assertTrue(model["next_episode"]["enabled"])
        state.playback_control_index = state.playback_control_keys().index("prev_episode")
        state.key("select")
        self.assertEqual(state.playback.get("movie_id"), "e-s1-1")

        state.playback["duration"] = 50.0
        state.playback["position"] = 10.0
        state.seek_playback_to(37.0)
        self.assertEqual(state.playback["position"], 37.0)
        self.assertEqual(state.playback["seek_request"], 37.0)
        state.key("refresh")  # R starts over
        self.assertEqual(state.playback["position"], 0.0)
        self.assertEqual(state.playback["seek_request"], 0.0)
        state.key("play_pause")
        self.assertTrue(state.playback.get("paused"))
        state.key("play_pause")
        self.assertFalse(state.playback.get("paused"))

    def test_channel_controls_and_audio_track_request(self):
        state = self.state
        self.open_channel(state, "mice")
        first = state.playback.get("channel_key")
        state.show_playback_overlay()
        keys = state.playback_control_keys()
        state.playback_control_index = keys.index("next_channel")
        state.key("select")
        self.assertNotEqual(state.playback.get("channel_key"), first)
        self.assertEqual(state.overlay, "playback")
        self.assertTrue(state.playback_overlay_visible)
        state.playback_control_index = state.playback_control_keys().index("prev_channel")
        state.key("select")
        self.assertEqual(state.playback.get("channel_key"), first)
        self.assertTrue(state.playback_overlay_visible)

        state.overlay = None
        state.playback = {}
        self.open_movie(state)
        state.playback["audio_tracks"] = ["English 5.1", "Commentary"]
        state.playback["audio_track_index"] = 0
        state.cycle_audio_track()
        self.assertEqual(state.playback.get("audio_track_index"), 1)
        self.assertEqual(state.playback.get("audio_track_request"), 1)
        self.assertIn("COMMENTARY", state.notice)

    def test_live_guide_home_and_start_over_behavior(self):
        state = self.state
        self.open_channel(state, "mice")
        self.assertEqual(state.playback.get("kind"), "channel")
        tuned = state.tuned_channel
        state.playback["position"] = 12.0
        state.key("start_over")
        self.assertEqual(state.playback["position"], 12.0)
        self.assertIn("START OVER UNAVAILABLE", state.notice)

        state.show_playback_overlay()
        state.key("guide")  # G opens Guide, preserving live channel/playback
        self.assertEqual(state.overlay, "guide")
        self.assertEqual(state.tuned_channel, tuned)
        self.assertEqual(state.playback.get("channel_key"), tuned)
        self.assertFalse(state.playback_overlay_visible)
        state.key("back")  # Guide returns to the previous playback screen
        self.assertEqual(state.overlay, "playback")
        self.assertEqual(state.tuned_channel, tuned)

        state.key("home")  # H opens Home and ends playback
        self.assertIsNone(state.overlay)
        self.assertEqual(state.section, "live")
        self.assertEqual(state.playback, {})

    def test_home_saves_movie_progress_before_leaving(self):
        state = self.state
        self.open_movie(state)
        state.update_ondemand_playback(73.0, 200.0)
        state.key("home")
        self.assertIsNone(state.overlay)
        self.assertEqual(state.playback, {})
        self.assertEqual(state.section, "live")
        self.assertEqual(state.ondemand.resume_position(self.cinema.find_movie("m-alpha")), 73.0)


@unittest.skipIf(QApplication is None or PrototypeWindow is None, "PyQt6 and its native runtime libraries are unavailable")
class PlaybackNavigationQtTests(PlaybackFixtureMixin, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["midnight-playback-nav-tests"])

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

    def _paint(self, width: int = 1280, height: int = 720) -> None:
        before = self.window._paint_count
        if not self.window.isFullScreen():
            self.window.resize(width, height)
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

    def _click(self, rect) -> None:
        QTest.mouseClick(
            self.window, Qt.MouseButton.LeftButton,
            pos=QPoint(int(rect.center().x()), int(rect.center().y())),
        )
        self.app.processEvents()

    def test_overlay_surface_is_above_full_video_and_mpv_does_not_take_input(self):
        state = self.state
        self._show()
        self.open_movie(state)
        self.window._after_key()
        self.app.processEvents()
        self._paint()
        self._paint()
        surface = self.window._preview.surface
        overlay = self.window._playback_overlay
        self.assertTrue(surface.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents))
        self.assertEqual(surface.focusPolicy(), Qt.FocusPolicy.NoFocus)
        self.assertTrue(overlay.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents))
        self.assertEqual(overlay.focusPolicy(), Qt.FocusPolicy.NoFocus)
        self.assertTrue(surface.isVisible())
        video_rect = surface.geometry()
        self.assertGreaterEqual(video_rect.width(), self.window.width() - 1)
        self.assertGreaterEqual(video_rect.height(), self.window.height() - 1)

        self._press(Qt.Key.Key_Return)  # Enter reveals controls
        self.assertTrue(state.playback_overlay_visible)
        self._paint()
        self._paint()
        self.assertTrue(overlay.isVisible())
        self.assertGreaterEqual(overlay.geometry().width(), self.window.width() - 1)
        self.assertGreaterEqual(overlay.geometry().height(), self.window.height() - 1)
        # Showing controls must not shrink the video surface.
        self.assertEqual(surface.geometry(), video_rect)
        for kind in (
            "start_over", "rewind", "forward", "seek_bar", "prev_episode", "next_episode",
            "prev_channel", "next_channel", "volume_track", "mute", "subtitles",
            "audio_track", "info", "cast_control", "exit_fullscreen", "stop_watching",
            "back", "home", "play_pause",
        ):
            self._find(kind)

        self._press(Qt.Key.Key_Escape)  # closes overlay first
        self.assertEqual(state.overlay, "playback")
        self.assertFalse(state.playback_overlay_visible)
        self._press(Qt.Key.Key_Escape)  # returns to previous screen
        self.assertEqual(state.overlay, "detail")

    def test_keyboard_only_controls_reachability_and_global_shortcuts(self):
        state = self.state
        self._show()
        self.open_movie(state)
        self.window._after_key()
        self.app.processEvents()
        self._press(Qt.Key.Key_Return)
        self.assertTrue(state.playback_overlay_visible)
        self._paint()
        keys = state.playback_control_keys()
        seen = set()
        for _ in range(len(keys) * 2):
            self._paint()
            current = keys[state.playback_control_index]
            seen.add(current)
            if current == "start_over":
                break
            self._press(Qt.Key.Key_Right)
        self.assertIn("start_over", seen)
        state.playback["position"] = 80.0
        state.playback["duration"] = 200.0
        self._press(Qt.Key.Key_Return)
        self.assertEqual(state.playback.get("position"), 0.0)
        self._press(Qt.Key.Key_Escape)
        self.assertFalse(state.playback_overlay_visible)
        self._press(Qt.Key.Key_Escape)
        self.assertEqual(state.overlay, "detail")

        # G and H work while watching; R starts over when supported.
        state.overlay = None
        state.playback = {}
        self.open_channel(state, "mice")
        self.window._after_key()
        self.app.processEvents()
        tuned = state.tuned_channel
        self._press(Qt.Key.Key_G)
        self.assertEqual(state.overlay, "guide")
        self.assertEqual(state.tuned_channel, tuned)
        self.assertEqual(state.playback.get("channel_key"), tuned)
        self._press(Qt.Key.Key_H)
        self.assertIsNone(state.overlay)
        self.assertEqual(state.playback, {})

    def test_mouse_only_reveal_seek_start_over_and_stop(self):
        state = self.state
        self._show()
        self.open_movie(state)
        self.window._after_key()
        self.app.processEvents()
        self._paint()
        self.assertFalse(state.playback_overlay_visible)
        local = QPointF(self.window.width() / 2, self.window.height() / 2)
        self.window.mouseMoveEvent(QMouseEvent(
            QEvent.Type.MouseMove, local, local, Qt.MouseButton.NoButton,
            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
        ))
        self.app.processEvents()
        self.assertTrue(state.playback_overlay_visible)
        self._paint()
        seek_rect, _ = self._find("seek_bar")
        QTest.mouseClick(
            self.window, Qt.MouseButton.LeftButton,
            pos=QPoint(int(seek_rect.left() + seek_rect.width() * 0.75), int(seek_rect.center().y())),
        )
        self.app.processEvents()
        self.assertGreater(state.playback.get("position", 0.0), 100.0)
        self._paint()
        start_rect, _ = self._find("start_over")
        self._click(start_rect)
        self.assertEqual(state.playback.get("position"), 0.0)
        self._paint()
        stop_rect, _ = self._find("stop_watching")
        self._click(stop_rect)
        self.assertNotEqual(state.overlay, "playback")
        self.assertEqual(state.playback, {})

    def test_control_overlay_keeps_single_decoder_alive(self):
        class FakeSession:
            ipc = None
            def __init__(self):
                self.stopped = False
                self.closed = False
            def stop(self):
                self.stopped = True
            def close(self):
                self.closed = True
            def poll(self):
                return None
            def buffering(self):
                return False
            def connect_ipc(self, timeout=0.0):
                return False
            def position(self):
                return 0.0
            def duration(self):
                return 0.0
            def paused(self):
                return False
            def muted(self):
                return False
            def volume(self):
                return 70
            def subtitle_label(self):
                return "SUBTITLES OFF"

        state = self.state
        self._show()
        self.open_channel(state, "mice")
        preview = self.window._preview
        fake = FakeSession()
        preview.engaged = True
        preview.target_key = "mice"
        preview.session_key = "mice"
        preview.session = fake
        preview.surface.setGeometry(self.window.rect().adjusted(0, 0, -1, -1))
        preview.surface.show()
        self.window._after_key()
        self.app.processEvents()
        self._paint()
        self._press(Qt.Key.Key_Return)
        self._paint()
        self._paint()
        self.assertIs(preview.session, fake)
        self.assertFalse(fake.stopped)
        self.assertFalse(fake.closed)

    def test_audio_track_cycle_reaches_embedded_player(self):
        class FakeSession:
            ipc = None
            def __init__(self):
                self.tracks = [{"id": 1, "label": "English 5.1"}, {"id": 2, "label": "Commentary"}]
                self.selected = 1
                self.muted_value = False
                self.volume_value = 70
            def muted(self):
                return self.muted_value
            def volume(self):
                return self.volume_value
            def subtitle_label(self):
                return "SUBTITLES OFF"
            def list_audio_tracks(self):
                return self.tracks
            def set_audio_track(self, track_id):
                self.selected = track_id
                return True
            def set_muted(self, value):
                self.muted_value = bool(value)
                return True
            def set_volume(self, value):
                self.volume_value = int(value)
                return True
            def set_paused(self, value):
                return True
            def connect_ipc(self, timeout=0.0):
                return False
            def poll(self):
                return None
            def buffering(self):
                return False
            def position(self):
                return 0.0
            def duration(self):
                return 200.0
            def stop(self):
                pass
            def close(self):
                pass

        state = self.state
        self._show()
        self.open_movie(state)
        preview = self.window._preview
        fake = FakeSession()
        preview.engaged = True
        preview.target_key = str(state.playback.get("ondemand_key"))
        preview.session_key = preview.target_key
        preview.session = fake
        preview.surface.setGeometry(self.window.rect().adjusted(0, 0, -1, -1))
        preview.surface.show()
        state.cycle_audio_track()
        self.window._after_key()
        self.app.processEvents()
        self.assertEqual(fake.selected, 1)
        self.assertEqual(state.playback.get("audio_track_index"), 0)
        self.assertIn("ENGLISH 5.1", state.notice)
        state.cycle_audio_track()
        self.window._after_key()
        self.app.processEvents()
        self.assertEqual(fake.selected, 2)
        self.assertEqual(state.playback.get("audio_track_index"), 1)

    def test_launch_player_stops_previous_session_before_replacement(self):
        class OldSession:
            def __init__(self):
                self.stopped = False
                self.closed = False
            def stop(self):
                self.stopped = True
            def close(self):
                self.closed = True

        class NewSession:
            last = None
            def __init__(self, *args, **kwargs):
                self.started = False
                self.stopped = False
                self.closed = False
                NewSession.last = self
            def start(self):
                self.started = True
                return True
            def stop(self):
                self.stopped = True
            def close(self):
                self.closed = True

        self._show()
        preview = self.window._preview
        old = OldSession()
        preview.session = old
        preview.session_key = "ondemand:m-alpha"
        media = SimpleNamespace(kind="movie", source="/tmp/a.mp4", title="A", start_position=0.0,
                                duration=200.0, movie_id="m-alpha", schedule_key="ondemand",
                                is_live=False, seekable=True, http_headers=(), subtitle_file="",
                                subtitle_off=False, browser_source="")
        availability = SimpleNamespace(available=True, executable="/usr/bin/mpv", reason="", display="")
        with mock.patch("playback.detect_player", return_value=availability), \
             mock.patch("playback.PlaybackSession", NewSession):
            preview._launch_player("ondemand:m-alpha", media)
        self.assertTrue(old.stopped)
        self.assertTrue(old.closed)
        self.assertIsNotNone(NewSession.last)
        self.assertTrue(NewSession.last.started)
        self.assertIs(preview.session, NewSession.last)
        self.assertEqual(preview.session_key, "ondemand:m-alpha")


if __name__ == "__main__":
    unittest.main()

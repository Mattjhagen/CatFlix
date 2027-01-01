"""Spatial focus navigation regression tests for Midnight Elite."""

from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

from cinema import CinemaState
from v27_state import SECTIONS, PrototypeState


def _movie(index: int, *, kind: str = "movie", series: str = "", season: int = 0, episode: int = 0,
           genres=("drama",), duration=100.0):
    title = f"Sample Movie {index:02d}" if kind == "movie" else f"Sample Episode {season}.{episode}"
    return SimpleNamespace(
        title=title,
        movie_id=f"m-{index:02d}",
        media_kind=kind,
        series=series,
        season=season,
        episode=episode,
        genres=tuple(genres),
        duration=duration,
        effective_duration=duration,
        metadata_known=True,
        mtime=1000.0 - index,
        source="local",
        path=f"/tmp/sample-{index:02d}.mp4",
        width=1280,
        height=720,
        size=1000,
        episode_title="",
    )


class SpatialCinema:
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
        return None


class SpatialStateTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="midnight-spatial-state-")
        self.tmp = Path(self._tmp.name)
        movies = [_movie(index) for index in range(12)]
        self.cinema = SpatialCinema(str(self.tmp / "cinema"), movies)
        (self.tmp / "cinema").mkdir(parents=True, exist_ok=True)
        self.cinema = SpatialCinema(str(self.tmp / "cinema"), movies)
        self.state = PrototypeState(cinema=self.cinema, env={
            "HOME": str(self.tmp),
            "CATFLIX_APP_SETTINGS": str(self.tmp / "settings.json"),
            "CATFLIX_CINEMA_LOCAL_DIR": str(self.tmp / "empty-media"),
            "CATFLIX_YOUTUBE_FIXTURE": "1",
        })
        # Give My List, Continue Watching and For You real rows.
        self.state.ondemand.toggle_my_list(movies[1])
        self.state.ondemand.toggle_my_list(movies[2])
        self.state.ondemand.toggle_favorite(movies[0])
        self.state.ondemand.record_progress(movies[3], 40.0, 100.0)

    def tearDown(self):
        self._tmp.cleanup()

    def _to_nav(self) -> None:
        for _ in range(6):
            if self.state.focus_region == "nav":
                return
            self.state.key("up")
        self.fail("could not reach global navigation with Up")

    def _focus_bar_key(self, key: str) -> None:
        target = self.state.catalog_bar_index(key)
        for _ in range(20):
            if self.state.current_filter_bar_key() == key:
                return
            self.state.key("left" if self.state.bar_focus_index > target else "right")
        self.fail(f"could not focus {key}")

    def test_ondemand_grid_up_reaches_filters_then_global_tabs_and_down_reverses(self):
        state = self.state
        state.key("ondemand")  # O shortcut
        self.assertEqual(state.section, "ondemand")
        self.assertEqual(state.focus_region, "content")
        state.key("up")
        self.assertEqual(state.focus_region, "filters")
        state.key("up")
        self.assertEqual(state.focus_region, "nav")
        self.assertEqual(state.nav_index, [key for key, _ in SECTIONS].index("ondemand"))
        state.key("down")
        self.assertEqual(state.focus_region, "filters")
        state.key("down")
        self.assertEqual(state.focus_region, "content")

    def test_global_tabs_to_movies_enter_and_continue_watching(self):
        state = self.state
        state.key("ondemand")
        state.key("up")
        state.key("up")
        self.assertEqual(state.focus_region, "nav")
        movie_index = [key for key, _ in SECTIONS].index("movies")
        while state.nav_index > movie_index:
            state.key("left")
        while state.nav_index < movie_index:
            state.key("right")
        state.key("select")
        self.assertEqual(state.section, "movies")
        self.assertEqual(state.focus_region, "content")

        state.key("up")  # filters
        self.assertEqual(state.focus_region, "filters")
        self._focus_bar_key("filter:continue")
        state.key("select")
        self.assertEqual(state.ondemand_filter, "continue")
        self.assertEqual(state.focus_region, "filters")
        state.key("down")
        self.assertEqual(state.focus_region, "content")
        self.assertTrue(state.movie_items())

    def test_all_five_filters_and_search_genre_reachable_with_arrows_and_enter(self):
        state = self.state
        state.go_section("movies")
        state.key("up")
        reached = set()
        for _ in range(len(state.catalog_bar_keys())):
            reached.add(state.current_filter_bar_key())
            state.key("right")
        self.assertTrue({
            "filter:all", "filter:continue", "filter:mylist",
            "filter:recent", "filter:recommended", "genre", "search",
        } <= reached)
        for key in ("filter:all", "filter:continue", "filter:mylist", "filter:recent", "filter:recommended"):
            self._focus_bar_key(key)
            state.key("select")
            self.assertEqual(state.ondemand_filter, key.split(":", 1)[1])
            self.assertNotEqual(state.overlay, "keyboard")
        # Search region opens the on-screen keyboard and preserves text entry.
        self._focus_bar_key("search")
        self.assertEqual(state.focus_region, "search")
        state.key("select")
        self.assertEqual(state.overlay, "keyboard")
        state.type_char("S")
        self.assertEqual(state.keyboard.get("text"), "S")
        state.key("back")
        self.assertIsNone(state.overlay)

    def test_mylist_select_title_enter_playback_escape_restores_selection(self):
        state = self.state
        state.go_section("movies")
        state.key("up")
        self._focus_bar_key("filter:mylist")
        state.key("select")
        self.assertEqual(state.ondemand_filter, "mylist")
        state.key("down")
        self.assertEqual(state.focus_region, "content")
        selected = state.focus_index("movies")
        state.key("select")  # open detail page
        self.assertEqual(state.overlay, "detail")
        self.assertEqual(state.focus_region, "detail")
        state.key("select")  # WATCH NOW
        self.assertEqual(state.overlay, "playback")
        self.assertEqual(state.focus_region, "playback")
        state.key("escape")  # back to detail
        self.assertEqual(state.overlay, "detail")
        self.assertEqual(state.focus_region, "detail")
        self.assertEqual(state.focus_index("movies"), selected)
        state.key("escape")  # back to catalog
        self.assertIsNone(state.overlay)
        self.assertEqual(state.section, "movies")
        self.assertEqual(state.focus_region, "content")
        self.assertEqual(state.focus_index("movies"), selected)

    def test_youtube_and_smart_downloads_reachable_without_shortcuts(self):
        state = self.state
        state.go_section("live")
        state.set_focus(0)
        state.key("up")
        self.assertEqual(state.focus_region, "nav")
        youtube_index = [key for key, _ in SECTIONS].index("youtube")
        while state.nav_index < youtube_index:
            state.key("right")
        state.key("select")
        self.assertEqual(state.section, "youtube")
        self.assertEqual(state.focus_region, "content")
        state.key("up")
        self.assertEqual(state.focus_region, "filters")
        state.key("up")
        self.assertEqual(state.focus_region, "nav")

        downloads_index = [key for key, _ in SECTIONS].index("downloads")
        while state.nav_index > downloads_index:
            state.key("left")
        while state.nav_index < downloads_index:
            state.key("right")
        state.key("select")
        self.assertEqual(state.section, "downloads")
        self.assertEqual(state.focus_region, "downloads_rows")
        state.key("up")
        self.assertEqual(state.focus_region, "downloads_tabs")
        state.key("up")
        self.assertEqual(state.focus_region, "nav")
        state.key("down")
        self.assertEqual(state.focus_region, "downloads_tabs")
        state.key("down")
        self.assertEqual(state.focus_region, "downloads_actions")
        state.key("up")
        self.assertEqual(state.focus_region, "downloads_rows")

    def test_all_sections_reachable_with_arrows_enter_and_escape_only(self):
        state = self.state
        state.go_section("live")
        state.set_focus(0)
        state.key("up")
        self.assertEqual(state.focus_region, "nav")
        for index, (section, _label) in enumerate(SECTIONS):
            while state.nav_index > index:
                state.key("left")
            while state.nav_index < index:
                state.key("right")
            state.key("select")
            self.assertEqual(state.section, section)
            self.assertRegex(state.focus_region, r"^(content|settings|downloads_rows)$")
            self._to_nav()

    def test_tab_and_shift_tab_cycle_focus_regions(self):
        state = self.state
        state.go_section("movies")
        self.assertEqual(state.focus_region, "content")
        state.key("next_region")
        self.assertEqual(state.focus_region, "nav")
        state.key("next_region")
        self.assertEqual(state.focus_region, "filters")
        state.key("next_region")
        self.assertEqual(state.focus_region, "search")
        state.key("next_region")
        self.assertEqual(state.focus_region, "content")
        state.key("prev_region")
        self.assertEqual(state.focus_region, "search")
        state.key("prev_region")
        self.assertEqual(state.focus_region, "filters")

    def test_escape_from_nav_or_filters_restores_content_selection(self):
        state = self.state
        state.go_section("movies")
        state.set_focus(2)
        state.key("up")
        self.assertEqual(state.focus_region, "filters")
        state.key("escape")
        self.assertEqual(state.focus_region, "content")
        self.assertEqual(state.focus_index("movies"), 2)
        self.assertEqual(state.section, "movies")
        state.key("up")
        state.key("up")
        self.assertEqual(state.focus_region, "nav")
        state.nav_index = 0  # highlight another tab without activating it
        state.key("escape")
        self.assertEqual(state.section, "movies")
        self.assertEqual(state.focus_region, "content")
        self.assertEqual(state.focus_index("movies"), 2)

    def test_responsive_grid_columns_and_grid_navigation_path(self):
        state = self.state
        state.go_section("movies")
        widths = {800: None, 1280: None, 1920: None}
        for width in widths:
            state.set_viewport(width, width * 9 // 16)
            widths[width] = state.movie_columns()
        self.assertLess(widths[800], widths[1280])
        self.assertLess(widths[1280], widths[1920])
        self.assertGreaterEqual(min(widths.values()), 2)
        self.assertLessEqual(max(widths.values()), 6)

        for width, cols in widths.items():
            state.set_viewport(width, width * 9 // 16)
            state._enter_focus_region("content")
            state.set_focus(0)
            self.assertEqual(state.focus_region, "content")
            state.key("right")
            self.assertEqual(state.focus_index("movies"), 1)
            state.key("down")
            self.assertEqual(state.focus_index("movies"), min(1 + cols, len(state.movie_items()) - 1))
            state.key("left")
            self.assertEqual(state.focus_index("movies"), min(cols, len(state.movie_items()) - 1))
            state.key("up")
            self.assertEqual(state.focus_index("movies"), 0)
            state.key("up")  # first row -> filters
            self.assertEqual(state.focus_region, "filters")

    def test_playback_controls_region_uses_tab_and_preserves_shortcuts(self):
        state = self.state
        state.go_section("movies")
        state.key("select")  # detail
        state.key("select")  # watch
        self.assertEqual(state.overlay, "playback")
        position = float(state.playback.get("position") or 0.0)
        state.key("right")
        self.assertEqual(float(state.playback.get("position") or 0.0), position + 10.0)
        volume = int(state.playback.get("volume") or 0)
        state.key("up")
        self.assertEqual(int(state.playback.get("volume") or 0), min(100, volume + 5))
        state.key("next_region")
        self.assertEqual(state.focus_region, "playback_controls")
        state.key("right")
        self.assertEqual(state.playback_control_index, 1)
        state.key("select")  # mute control
        self.assertTrue(state.playback.get("muted"))
        state.key("prev_region")
        self.assertEqual(state.focus_region, "playback")


try:
    from PyQt6.QtCore import QEvent, QPointF, QRectF, Qt
    from PyQt6.QtGui import QKeyEvent
    from PyQt6.QtWidgets import QApplication
    from v27_qt import PrototypeWindow
except Exception:
    QApplication = None
    PrototypeWindow = None
    QEvent = None
    QPointF = None
    QRectF = None
    Qt = None
    QKeyEvent = None


@unittest.skipIf(QApplication is None or PrototypeWindow is None, "PyQt6 and its native runtime libraries are unavailable")
class SpatialQtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["midnight-spatial-qt-tests"])

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="midnight-spatial-qt-")
        self.tmp = Path(self._tmp.name)
        movies = [_movie(index) for index in range(14)]
        self.cinema = SpatialCinema(str(self.tmp / "cinema"), movies)
        (self.tmp / "cinema").mkdir(parents=True, exist_ok=True)
        self.cinema = SpatialCinema(str(self.tmp / "cinema"), movies)
        self.state = PrototypeState(cinema=self.cinema, env={
            "HOME": str(self.tmp),
            "CATFLIX_APP_SETTINGS": str(self.tmp / "settings.json"),
            "CATFLIX_CINEMA_LOCAL_DIR": str(self.tmp / "empty-media"),
            "CATFLIX_YOUTUBE_FIXTURE": "1",
        })
        self.state.ondemand.toggle_my_list(movies[1])
        self.state.ondemand.toggle_my_list(movies[2])
        self.state.ondemand.record_progress(movies[3], 40.0, 100.0)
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
        self._tmp.cleanup()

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

    def _press_shift(self, key) -> None:
        self.window.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.ShiftModifier))
        self.app.processEvents()

    def _assert_ring_on(self, geometry_key: str) -> None:
        self.assertIn(geometry_key, self.state.focus_geometry, f"no registered geometry for {geometry_key}")
        x, y, w, h = self.state.focus_geometry[geometry_key]
        target = QRectF(x, y, w, h)
        self.assertTrue(self.window._focus_rings, "no amber focus ring was painted")
        self.assertTrue(
            any(ring.intersects(target) or ring.contains(target.center()) for ring in self.window._focus_rings),
            f"focus ring was not painted on {geometry_key}",
        )

    def test_painted_focus_rings_and_exact_owner_sequences(self):
        state = self.state
        # O -> title grid -> Up -> filters -> Up -> global tabs.
        self._press(Qt.Key.Key_O, "o")
        self._paint()
        self.assertEqual(state.section, "ondemand")
        self.assertEqual(state.focus_region, "content")
        self._press(Qt.Key.Key_Up)
        self._paint()
        self.assertEqual(state.focus_region, "filters")
        self._assert_ring_on("filter:all")
        self._press(Qt.Key.Key_Up)
        self._paint()
        self.assertEqual(state.focus_region, "nav")
        self._assert_ring_on("nav:ondemand")

        # Global tabs -> Movies -> Enter.
        movie_index = [key for key, _ in SECTIONS].index("movies")
        while state.nav_index > movie_index:
            self._press(Qt.Key.Key_Left)
        self._paint()
        self._assert_ring_on("nav:movies")
        self._press(Qt.Key.Key_Return)
        self._paint()
        self.assertEqual(state.section, "movies")
        self.assertEqual(state.focus_region, "content")
        self._assert_ring_on("content:movies:0")

        # Movies -> filters -> Continue Watching -> Enter.
        self._press(Qt.Key.Key_Up)
        self._press(Qt.Key.Key_Right)
        self._paint()
        self.assertEqual(state.current_filter_bar_key(), "filter:continue")
        self._assert_ring_on("filter:continue")
        self._press(Qt.Key.Key_Return)
        self.assertEqual(state.ondemand_filter, "continue")
        self._paint()

        # My List -> select title -> Enter -> playback -> Escape.
        self._press(Qt.Key.Key_Right)
        self.assertEqual(state.current_filter_bar_key(), "filter:mylist")
        self._press(Qt.Key.Key_Return)
        self.assertEqual(state.ondemand_filter, "mylist")
        self._press(Qt.Key.Key_Down)
        self._paint()
        self.assertEqual(state.focus_region, "content")
        selected = state.focus_index("movies")
        self._assert_ring_on(f"content:movies:{selected}")
        self._press(Qt.Key.Key_Return)
        self._paint()
        self.assertEqual(state.overlay, "detail")
        self.assertEqual(state.focus_region, "detail")
        self._assert_ring_on("detail:0")
        self._press(Qt.Key.Key_Return)
        self.app.processEvents()
        self.assertEqual(state.overlay, "playback")
        self.assertEqual(state.focus_region, "playback")
        # Pause shows the control bar (and its amber focus ring).
        self._press(Qt.Key.Key_Space)
        self._paint()
        self._assert_ring_on("playback:play_pause")
        seek_index = state.playback_control_keys().index("seek_bar")
        state.focus_region = "playback_controls"
        state.playback_control_index = seek_index
        self._paint()
        self._assert_ring_on("playback:seek_bar")
        state.focus_region = "playback"
        self._press(Qt.Key.Key_Escape)
        self._paint()
        self.assertEqual(state.overlay, "detail")
        self.assertEqual(state.focus_region, "detail")
        self._press(Qt.Key.Key_Escape)
        self._paint()
        self.assertIsNone(state.overlay)
        self.assertEqual(state.focus_region, "content")
        self.assertEqual(state.focus_index("movies"), selected)

    def test_tab_and_shift_tab_qt_cycle_regions_and_rings(self):
        state = self.state
        state.go_section("movies")
        self._paint()
        self._assert_ring_on("content:movies:0")
        self._press(Qt.Key.Key_Tab)
        self._paint()
        self.assertEqual(state.focus_region, "nav")
        self._assert_ring_on("nav:movies")
        self._press(Qt.Key.Key_Tab)
        self._paint()
        self.assertEqual(state.focus_region, "filters")
        self._assert_ring_on("filter:all")
        self._press(Qt.Key.Key_Tab)
        self._paint()
        self.assertEqual(state.focus_region, "search")
        self._assert_ring_on("search")
        self._press(Qt.Key.Key_Tab)
        self._paint()
        self.assertEqual(state.focus_region, "content")
        self._press_shift(Qt.Key.Key_Backtab)
        self.assertEqual(state.focus_region, "search")

    def test_responsive_columns_match_rendered_rows_and_scrolling_stays_visible(self):
        state = self.state
        state.go_section("movies")
        counts = {}
        for width, height in ((800, 600), (1280, 720), (1920, 1080)):
            state.set_viewport(width, height)
            state._enter_focus_region("content")
            state.set_focus(0)
            self._paint(width, height)
            cols = state.movie_columns()
            counts[width] = cols
            poster_hits = [
                (rect, payload) for kind, rect, payload in self.window._hit_regions
                if kind == "poster" and payload[0] == "movies"
            ]
            self.assertTrue(poster_hits)
            first_y = None
            first_row = []
            for rect, _payload in poster_hits:
                if first_y is None or abs(rect.top() - first_y) < 2.0:
                    first_y = rect.top() if first_y is None else first_y
                    first_row.append(rect)
            self.assertLessEqual(len(first_row), cols)
            self.assertEqual(len(first_row), min(cols, len(state.movie_items())))
            # Horizontal geometry follows ascending order.
            xs = [rect.left() for rect in first_row]
            self.assertEqual(xs, sorted(xs))
            # Grid navigation uses the rendered responsive column count.
            state.set_focus(0)
            self._paint(width, height)
            self._press(Qt.Key.Key_Down)
            self.assertEqual(state.focus_index("movies"), cols)
            self._press(Qt.Key.Key_Right)
            self.assertEqual(state.focus_index("movies"), cols + 1)
            self._press(Qt.Key.Key_Left)
            self.assertEqual(state.focus_index("movies"), cols)
            # Put focus on the last title and verify it scrolls into view.
            state.set_focus(len(state.movie_items()) - 1)
            self._paint(width, height)
            last = len(state.movie_items()) - 1
            self.assertIn(f"content:movies:{last}", state.focus_geometry)
            x, y, w, h = state.focus_geometry[f"content:movies:{last}"]
            self.assertGreater(y, 0)
            self.assertLess(y + h, self.window.height())
            self._assert_ring_on(f"content:movies:{last}")
        self.assertLess(counts[800], counts[1280])
        self.assertLess(counts[1280], counts[1920])

    def test_nav_and_filter_visible_ordering_matches_section_and_filter_order(self):
        state = self.state
        state.go_section("movies")
        self._paint()
        nav_rects = [(payload, rect) for kind, rect, payload in self.window._hit_regions if kind == "nav"]
        nav_rects.sort(key=lambda item: item[1].left())
        self.assertEqual([payload for payload, _rect in nav_rects], [key for key, _ in SECTIONS])
        filter_rects = [(payload, rect) for kind, rect, payload in self.window._hit_regions if kind == "filter_chip"]
        filter_rects.sort(key=lambda item: item[1].left())
        self.assertEqual(
            [payload for payload, _rect in filter_rects],
            [key for key, _label in state.ondemand_filter_options()],
        )
        state.key("up")
        start = state.current_filter_bar_key()
        state.key("right")
        self._paint()
        self.assertNotEqual(state.current_filter_bar_key(), start)
        self._assert_ring_on(state.current_filter_bar_key())


if __name__ == "__main__":
    unittest.main()

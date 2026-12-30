"""Phase 2 on-demand catalog, persistence, detail and playback tests."""

from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

from cinema import CinemaState
from ondemand import OnDemandService
from v27_state import PrototypeState


def _movie(title, movie_id, *, kind="movie", series="", season=0, episode=0,
           genres=("drama",), duration=100.0, mtime=100.0, source="local", path="/tmp/x.mp4",
           width=1280, height=720):
    return SimpleNamespace(
        title=title, movie_id=movie_id, media_kind=kind, series=series, season=season,
        episode=episode, genres=tuple(genres), duration=duration, effective_duration=duration,
        metadata_known=True, mtime=mtime, source=source, path=path, width=width, height=height,
        size=1000, episode_title="",
    )


class FakeState(CinemaState):
    pass


class FakeCinema:
    def __init__(self, state_dir: str, movies, metadata_service=None) -> None:
        self.state = CinemaState(state_dir)
        self._movies = list(movies)
        self.metadata_service = metadata_service

    def movies(self):
        return list(self._movies)

    def catalog_series(self):
        groups = {}
        for movie in self._movies:
            if movie.media_kind == "episode" and movie.series:
                groups.setdefault(movie.series, []).append(movie)
        return [
            SimpleNamespace(title=name, episode_count=len(items),
                            season_count=len({m.season for m in items}), year=0)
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
        key = (movie.season, movie.episode)
        rows = sorted(
            [m for m in self._movies if m.media_kind == "episode" and m.series == movie.series],
            key=lambda m: (m.season, m.episode),
        )
        for item in rows:
            if (item.season, item.episode) > key:
                return item
        return None


class FakeMetadata:
    def __init__(self, matches, poster_path="") -> None:
        self.matches = dict(matches)
        self.poster_path = poster_path

    def match_for(self, movie):
        key = movie.movie_id
        if movie.media_kind == "episode" and movie.series:
            key = "tv:" + movie.series
        return self.matches.get(key)

    def lookup(self, movie):
        key = movie.movie_id
        if movie.media_kind == "episode" and movie.series:
            key = "tv:" + movie.series
        entry = self.matches.get(key)
        if not entry:
            return SimpleNamespace(record=None, status="unavailable")
        record = SimpleNamespace(
            display_title=entry["title"], overview=entry.get("overview", ""),
            genres=tuple(entry.get("genres", ())), year=entry.get("year", 0),
            rating=entry.get("rating", 0.0), runtime=entry.get("runtime", 0),
            poster_path="/poster.jpg", backdrop_path="/backdrop.jpg",
        )
        return SimpleNamespace(record=record, status="matched")

    def artwork_path(self, record, kind="poster"):
        return self.poster_path


def build_catalog():
    movies = [
        _movie("Alpha Movie", "m-alpha", genres=("drama",), mtime=300.0, duration=200.0),
        _movie("Beta Movie", "m-beta", genres=("comedy",), mtime=100.0, duration=100.0),
        _movie("Gamma Movie", "m-gamma", genres=("sci-fi",), mtime=200.0, duration=150.0),
        _movie("Delta Drama", "m-delta", genres=("drama",), mtime=50.0, duration=160.0),
    ]
    episodes = [
        _movie("Show S01E01", "e-s1-1", kind="episode", series="Show", season=1, episode=1, genres=("comedy",), duration=50.0, mtime=400.0),
        _movie("Show S01E02", "e-s1-2", kind="episode", series="Show", season=1, episode=2, genres=("comedy",), duration=50.0, mtime=390.0),
        _movie("Show S02E01", "e-s2-1", kind="episode", series="Show", season=2, episode=1, genres=("comedy",), duration=50.0, mtime=380.0),
    ]
    return movies, episodes


class OnDemandServiceTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="midnight-ondemand-")
        self.tmp = Path(self._tmp.name)
        self.poster = self.tmp / "poster.png"
        self.poster.write_bytes(b"not-an-image-but-exists")
        movies, episodes = build_catalog()
        self.metadata = FakeMetadata({
            "m-alpha": {"title": "Alpha Movie", "overview": "A real matched overview.", "genres": ("Drama", "Thriller"), "year": 1999, "rating": 7.5},
            "tv:Show": {"title": "Show", "overview": "A matched series overview.", "genres": ("Comedy",), "year": 2001},
        }, poster_path=str(self.poster))
        self.cinema = FakeCinema(str(self.tmp), movies + episodes, self.metadata)
        self.service = OnDemandService(self.cinema, self.metadata)

    def tearDown(self):
        self._tmp.cleanup()

    def test_catalog_metadata_series_and_seasons(self):
        self.assertEqual(len(self.service.movies()), 4)
        self.assertEqual(len(self.service.episodes()), 3)
        info = self.service.info(self.cinema.find_movie("m-alpha"))
        self.assertEqual(info["overview"], "A real matched overview.")
        self.assertEqual(info["poster"], str(self.poster))
        self.assertEqual(info["year"], 1999)
        self.assertEqual(info["rating"], 7.5)
        series = self.service.series()
        self.assertEqual([s.title for s in series], ["Show"])
        self.assertEqual(self.service.seasons_for("Show"), [1, 2])
        season1 = self.service.episodes_for("Show", 1)
        self.assertEqual([m.movie_id for m in season1], ["e-s1-1", "e-s1-2"])
        episode_info = self.service.info(season1[0])
        self.assertEqual(episode_info["overview"], "A matched series overview.")
        self.assertEqual(episode_info["season"], 1)

    def test_progress_resume_and_persistence(self):
        alpha = self.cinema.find_movie("m-alpha")
        self.service.record_progress(alpha, 80.0, 200.0)
        self.assertEqual(self.service.resume_position(alpha), 80.0)
        self.assertAlmostEqual(self.service.progress_fraction(alpha), 0.4, places=2)
        self.assertEqual([m.movie_id for m in self.service.continue_watching()], ["m-alpha"])
        self.service.record_progress(alpha, 199.0, 200.0, finished=True)
        self.assertEqual(self.service.resume_position(alpha), 0.0)
        self.assertEqual(self.service.continue_watching(), [])
        # A fresh instance reads the persisted private state.
        reloaded = FakeCinema(str(self.tmp), self.cinema.movies(), self.metadata)
        again = OnDemandService(reloaded, self.metadata)
        entry = again.progress_entry(reloaded.find_movie("m-alpha"))
        self.assertTrue(entry["finished"])

    def test_favorites_my_list_filters_genres_search(self):
        alpha = self.cinema.find_movie("m-alpha")
        beta = self.cinema.find_movie("m-beta")
        self.assertTrue(self.service.toggle_favorite(alpha))
        self.assertTrue(self.service.is_favorite(alpha))
        self.assertTrue(self.service.toggle_my_list(beta))
        self.assertTrue(self.service.is_in_my_list(beta))
        self.assertEqual([m.movie_id for m in self.service.my_list()], ["m-alpha", "m-beta"])
        self.assertEqual([m.movie_id for m in self.service.browse("movies", "mylist")], ["m-alpha", "m-beta"])
        self.assertEqual([m.movie_id for m in self.service.browse("movies", "recent")], ["m-alpha", "m-gamma", "m-beta", "m-delta"])
        self.assertEqual([m.movie_id for m in self.service.browse("movies", genre="comedy")], ["m-beta"])
        self.assertEqual([m.movie_id for m in self.service.browse("movies", query="matched overview")], ["m-alpha"])
        self.assertEqual([m.movie_id for m in self.service.browse("movies", query="sci-fi")], ["m-gamma"])
        # Persistence of favorites and list.
        reloaded = FakeCinema(str(self.tmp), self.cinema.movies(), self.metadata)
        again = OnDemandService(reloaded, self.metadata)
        self.assertTrue(again.is_favorite(reloaded.find_movie("m-alpha")))
        self.assertTrue(again.is_in_my_list(reloaded.find_movie("m-beta")))

    def test_recommendations_from_local_history(self):
        alpha = self.cinema.find_movie("m-alpha")
        self.service.toggle_favorite(alpha)
        self.assertEqual(self.service.genre_affinity().get("drama"), 3.0)
        rows = self.service.browse("movies", "recommended")
        self.assertEqual([m.movie_id for m in rows], ["m-delta"])
        self.assertEqual(self.service.recommendation_reason(rows[0]), "Because you like Drama")
        # Ongoing viewing history also feeds the local profile without remote calls.
        show = self.cinema.find_movie("e-s1-1")
        self.service.record_progress(show, 10.0, 50.0)
        self.assertGreater(self.service.genre_affinity().get("comedy", 0.0), 0.0)
        self.assertIn("e-s1-2", [m.movie_id for m in self.service.browse("ondemand", "recommended")])
        # Completed titles are excluded from recommendations.
        self.service.record_progress(alpha, 200.0, 200.0, finished=True)
        self.assertNotIn("m-alpha", [m.movie_id for m in self.service.browse("movies", "recommended")])

    def test_next_episode(self):
        first = self.cinema.find_movie("e-s1-1")
        second = self.service.next_episode(first)
        self.assertEqual(second.movie_id, "e-s1-2")
        last = self.cinema.find_movie("e-s2-1")
        self.assertIsNone(self.service.next_episode(last))
        movie = self.cinema.find_movie("m-alpha")
        self.assertIsNone(self.service.next_episode(movie))


class OnDemandStateTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="midnight-ondemand-state-")
        self.tmp = Path(self._tmp.name)
        movies, episodes = build_catalog()
        self.metadata = FakeMetadata({
            "m-alpha": {"title": "Alpha Movie", "overview": "A real matched overview.", "genres": ("Drama",), "year": 1999, "rating": 7.5},
            "tv:Show": {"title": "Show", "overview": "A matched series overview.", "genres": ("Comedy",), "year": 2001},
        }, poster_path=str(self.tmp / "poster.png"))
        (self.tmp / "poster.png").write_bytes(b"x")
        self.cinema = FakeCinema(str(self.tmp / "cinema"), movies + episodes, self.metadata)
        (self.tmp / "cinema").mkdir(parents=True, exist_ok=True)
        self.cinema = FakeCinema(str(self.tmp / "cinema"), movies + episodes, self.metadata)
        self.state = PrototypeState(cinema=self.cinema, env={
            "HOME": str(self.tmp),
            "CATFLIX_APP_SETTINGS": str(self.tmp / "settings.json"),
            "CATFLIX_YOUTUBE_FIXTURE": "1",
        })

    def tearDown(self):
        self._tmp.cleanup()

    def test_movie_detail_filters_genres_and_favorites(self):
        state = self.state
        state.go_section("movies")
        self.assertEqual(len(state.movie_items()), 4)
        self.assertEqual(state.movie_items()[0].extra["info"]["overview"], "A real matched overview.")
        state.key("select")
        self.assertEqual(state.overlay, "detail")
        labels = [a["id"] for a in state.detail_actions()]
        self.assertEqual(labels[:3], ["watch", "favorite", "mylist"])
        state.detail_action_index = 1
        state.key("select")
        self.assertTrue(state.ondemand.is_favorite(self.cinema.find_movie("m-alpha")))
        state.detail_action_index = 2
        state.key("select")
        self.assertTrue(state.ondemand.is_in_my_list(self.cinema.find_movie("m-alpha")))
        state.key("back")
        self.assertIsNone(state.overlay)
        # Filter cycling and genre cycling.
        state.key("bookmark")
        self.assertEqual(state.ondemand_filter, "continue")
        state.key("genre_next")
        self.assertNotEqual(state.ondemand_genre, "")
        state.set_ondemand_filter("all")
        state.set_ondemand_genre("comedy")
        self.assertEqual([i.extra["raw"].movie_id for i in state.movie_items()], ["m-beta"])
        state.set_ondemand_genre("")
        state.set_focus(1)
        state.key("favorite")
        self.assertIn("movie:m-beta", state.favorites)
        self.assertTrue(state.ondemand.is_favorite(self.cinema.find_movie("m-beta")))

    def test_series_seasons_and_episode_detail(self):
        state = self.state
        state.go_section("series")
        rows = state.series_items()
        self.assertEqual(len(rows), 1)
        self.assertEqual(state.series_season_numbers(), [1, 2])
        self.assertEqual([i.id for i in state.series_episode_items()], ["episode:e-s1-1", "episode:e-s1-2"])
        state.key("genre_next")
        self.assertEqual(state.selected_series_season(), 2)
        self.assertEqual([i.id for i in state.series_episode_items()], ["episode:e-s2-1"])
        state.key("genre_prev")
        state.key("select")
        self.assertEqual(state.overlay, "detail")
        self.assertIn("next_episode", [a["id"] for a in state.detail_actions()])

    def test_recommended_filter_and_reason_in_state(self):
        state = self.state
        alpha = self.cinema.find_movie("m-alpha")
        state.ondemand.toggle_favorite(alpha)
        state.go_section("movies")
        state.set_ondemand_filter("recommended")
        items = state.movie_items()
        self.assertEqual([i.extra["raw"].movie_id for i in items], ["m-delta"])
        self.assertEqual(items[0].extra["reason"], "Because you like Drama")
        self.assertEqual(items[0].subtitle, "Because you like Drama")

    def test_search_with_keyboard_filters_movies_and_ondemand(self):
        state = self.state
        state.go_section("movies")
        state.key("search")
        self.assertEqual(state.overlay, "keyboard")
        self.assertEqual(state.keyboard.get("target"), "movies")
        for char in "beta":
            state.type_char(char)
        state.key("select")  # activates current key; move to SEARCH/keyboard submit via helper
        state.keyboard["text"] = "beta"
        state._submit_keyboard("beta")
        self.assertEqual(state.library_query, "beta")
        state.section = "movies"
        self.assertEqual([i.extra["raw"].movie_id for i in state.movie_items()], ["m-beta"])
        state.open_keyboard("ondemand")
        state._submit_keyboard("Show")
        self.assertEqual(state.section, "ondemand")
        self.assertEqual({i.extra["raw"].movie_id for i in state.ondemand_items()}, {"e-s1-1", "e-s1-2", "e-s2-1"})

    def test_movie_playback_resume_persistence_and_back(self):
        state = self.state
        state.go_section("movies")
        state.key("select")  # detail
        state.detail_action_index = 0
        state.key("select")  # watch
        self.assertEqual(state.overlay, "playback")
        self.assertEqual(state.playback.get("kind"), "movie")
        self.assertTrue(state.playback.get("ondemand_key"))
        state.update_ondemand_playback(42.0, 200.0)
        state._save_ondemand_progress(finished=False)
        self.assertEqual(state.ondemand.resume_position(self.cinema.find_movie("m-alpha")), 42.0)
        state.key("back")
        self.assertEqual(state.overlay, "detail")
        self.assertEqual(state.detail_actions()[0]["label"], "RESUME 0:42")
        # Reopening sets the resume start position in playback state.
        state.detail_action_index = 0
        state.key("select")
        self.assertEqual(state.playback.get("resume_position"), 42.0)
        self.assertEqual(state.playback.get("position"), 42.0)
        # Seek and Start Over requests are exposed for the embedded player.
        state.key("fast_forward")
        self.assertEqual(state.playback.get("seek_request"), 52.0)
        state.start_over_playback()
        self.assertEqual(state.playback.get("seek_request"), 0.0)

    def test_episode_auto_next_and_finish(self):
        state = self.state
        state.go_section("series")
        state.key("select")  # episode detail
        self.assertEqual(state.overlay, "detail")
        state.detail_action_index = 0
        state.key("select")
        first_key = state.playback.get("ondemand_key")
        self.assertTrue(first_key)
        state.playback["position"] = 49.0
        moved = state.finish_ondemand_playback()
        self.assertTrue(moved)
        self.assertEqual(state.overlay, "playback")
        self.assertNotEqual(state.playback.get("ondemand_key"), first_key)
        self.assertEqual(state.playback.get("movie_id"), "e-s1-2")
        entry = state.ondemand.state.entry("e-s1-1")
        self.assertTrue(entry["finished"])
        state.playback["position"] = 50.0
        moved = state.finish_ondemand_playback()
        self.assertTrue(moved)
        self.assertEqual(state.playback.get("movie_id"), "e-s2-1")
        state.playback["position"] = 50.0
        moved = state.finish_ondemand_playback()
        self.assertFalse(moved)
        self.assertEqual(state.overlay, "detail")

    def test_pause_mute_volume_state_updates(self):
        state = self.state
        state.go_section("movies")
        state.key("select")
        state.key("select")  # play
        state.key("play_pause")
        self.assertTrue(state.playback.get("paused"))
        state.adjust_volume(10)
        self.assertGreater(state.playback.get("volume"), 0)
        state.toggle_mute()
        self.assertTrue(state.playback.get("muted"))
        state.key("back")
        self.assertEqual(state.overlay, "detail")


class OnDemandQtTests(unittest.TestCase):
    def setUp(self):
        from PyQt6.QtWidgets import QApplication
        from v27_qt import PrototypeWindow
        self._tmp = tempfile.TemporaryDirectory(prefix="midnight-ondemand-qt-")
        self.tmp = Path(self._tmp.name)
        movies, episodes = build_catalog()
        self.metadata = FakeMetadata({
            "m-alpha": {"title": "Alpha Movie", "overview": "A real matched overview.", "genres": ("Drama",), "year": 1999, "rating": 7.5},
            "tv:Show": {"title": "Show", "overview": "A matched series overview.", "genres": ("Comedy",), "year": 2001},
        }, poster_path=str(self.tmp / "poster.png"))
        (self.tmp / "poster.png").write_bytes(b"x")
        self.cinema = FakeCinema(str(self.tmp / "cinema"), movies + episodes, self.metadata)
        self.state = PrototypeState(cinema=self.cinema, env={
            "HOME": str(self.tmp),
            "CATFLIX_APP_SETTINGS": str(self.tmp / "settings.json"),
            "CATFLIX_YOUTUBE_FIXTURE": "1",
        })
        self.app = QApplication.instance() or QApplication(["ondemand-qt"])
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

    def _paint(self):
        before = self.window._paint_count
        deadline = time.monotonic() + 3.0
        while True:
            self.window.resize(1280, 720)
            if not self.window.isVisible():
                self.window.show()
            self.window.raise_(); self.window.activateWindow(); self.window.setFocus()
            self.app.processEvents(); self.window.repaint(); self.app.processEvents()
            if self.window._paint_count > before or time.monotonic() >= deadline:
                break
            time.sleep(0.01)
        self.assertGreater(self.window._paint_count, before, "window did not paint")

    def _hit(self, kind, predicate=None):
        for hk, rect, payload in reversed(self.window._hit_regions):
            if hk == kind and (predicate is None or predicate(payload)):
                return rect, payload
        self.fail(f"no hit region kind={kind}")

    def _click(self, rect):
        from PyQt6.QtTest import QTest
        from PyQt6.QtCore import Qt, QPoint
        QTest.mouseClick(self.window, Qt.MouseButton.LeftButton,
                         pos=QPoint(int(rect.center().x()), int(rect.center().y())))
        self.app.processEvents()

    def test_detail_overlay_actions_chips_and_season_tabs_are_clickable(self):
        self.state.go_section("movies")
        self._paint()
        chip, key = self._hit("filter_chip", lambda p: p == "mylist")
        self._click(chip)
        self.assertEqual(self.state.ondemand_filter, "mylist")
        self.state.set_ondemand_filter("all")
        self._paint()
        detail, _ = self._hit("open_detail")
        self._click(detail)
        self.assertEqual(self.state.overlay, "detail")
        self._paint()
        fav, idx = self._hit("detail_action", lambda p: p == 1)
        self._click(fav)
        self.assertTrue(self.state.ondemand.is_favorite(self.cinema.find_movie("m-alpha")))
        self._paint()
        # Back action in the detail overlay returns to browse.
        back, idx = self._hit("detail_action", lambda p: self.state.detail_actions()[p]["id"] == "back")
        self._click(back)
        self.assertIsNone(self.state.overlay)
        # Season tabs switch the episode list in the series drawer.
        self.state.go_section("series")
        self._paint()
        tab2, payload = self._hit("season_tab", lambda p: p == 1)
        self._click(tab2)
        self.assertEqual(self.state.selected_series_season(), 2)
        self.assertEqual(self.state.series_episode_items()[0].id, "episode:e-s2-1")


if __name__ == "__main__":
    unittest.main()

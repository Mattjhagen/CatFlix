"""Universal media search tests for Midnight Elite."""

from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from cinema import CinemaState
from ondemand import OnDemandService
from smart_downloads import SmartDownloadsManager
from universal_search import (
    MovieBoxProvider,
    UniversalSearchService,
    _safe_media_name,
    _split_media_filename,
    group_results,
    SearchResult,
)
from v27_state import PrototypeState, SECTIONS


def _movie(title, movie_id, *, kind="movie", series="", season=0, episode=0,
           genres=("drama",), duration=200.0, mtime=100.0):
    return SimpleNamespace(
        title=title, movie_id=movie_id, media_kind=kind, series=series,
        season=season, episode=episode, genres=tuple(genres), duration=duration,
        effective_duration=duration, metadata_known=True, mtime=mtime,
        source="local", path=f"/tmp/{movie_id}.mp4", width=1280, height=720,
        size=1000, episode_title="",
    )


class SearchCinema:
    def __init__(self, state_dir: str, movies, metadata_service=None) -> None:
        self.state = CinemaState(state_dir)
        self._movies = list(movies)
        self.metadata_service = metadata_service
        self.refresh_count = 0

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
        rows = sorted(
            [m for m in self._movies if m.media_kind == "episode" and m.series == movie.series],
            key=lambda m: (m.season, m.episode),
        )
        later = [m for m in rows if (m.season, m.episode) > (movie.season, movie.episode)]
        return later[0] if later else None

    def refresh_catalog(self):
        self.refresh_count += 1


class SearchMetadata:
    def __init__(self) -> None:
        self.matches = {
            "m-alpha": {
                "title": "Alpha Movie", "overview": "A matched overview.",
                "genres": ("Drama",), "year": 1999, "rating": 7.5,
                "cast": (("Star Actor", "Lead"),), "directors": ("Jane Director",),
            },
            "tv:Show": {
                "title": "Show", "overview": "A series overview.",
                "genres": ("Comedy",), "year": 2001, "rating": 7.0,
            },
        }
        self.tmdb = []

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
            genres=tuple(entry.get("genres", ())), cast=tuple(entry.get("cast", ())),
            directors=tuple(entry.get("directors", ())), year=entry.get("year", 0),
            rating=entry.get("rating", 0.0), runtime=0, poster_path="", backdrop_path="",
        )
        return SimpleNamespace(record=record, status="matched")

    def artwork_path(self, record, kind="poster"):
        return ""

    def search_candidates(self, query, media_type="movie", year=None):
        return []

    def search(self, query, media_type="movie", year=None):
        needle = str(query or "").lower().strip()
        return [
            dict(item) for item in self.tmdb
            if item.get("media_type", "movie") == media_type
            and needle in str(item.get("title") or item.get("name") or "").lower()
        ]


class UniversalSearchBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="midnight-universal-search-")
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.inbox = self.tmp / "inbox"
        self.inbox.mkdir()
        self.library = self.tmp / "library"
        self.library.mkdir()
        self.downloads_dir = self.tmp / "downloads"
        movies = [
            _movie("Alpha Movie", "m-alpha", genres=("drama",), duration=200.0),
            _movie("Beta Movie", "m-beta", genres=("comedy",), duration=120.0),
            _movie("Show S01E01", "e-s1-1", kind="episode", series="Show", season=1, episode=1, genres=("comedy",)),
            _movie("Show S01E02", "e-s1-2", kind="episode", series="Show", season=1, episode=2, genres=("comedy",)),
        ]
        self.metadata = SearchMetadata()
        self.cinema = SearchCinema(str(self.tmp / "cinema"), movies, self.metadata)
        self.ondemand = OnDemandService(self.cinema, self.metadata)
        self.state = PrototypeState(cinema=self.cinema, env={
            "HOME": str(self.tmp),
            "CATFLIX_APP_SETTINGS": str(self.tmp / "settings.json"),
            "CATFLIX_CINEMA_LOCAL_DIR": str(self.tmp / "empty-media"),
            "CATFLIX_YOUTUBE_TEST_FIXTURE": "1",
            "CATFLIX_DOWNLOAD_LIBRARY_DIR": str(self.library),
        })

    def make_manager(self, **kwargs):
        params = dict(
            ondemand=self.ondemand,
            metadata_service=self.metadata,
            sources=[{"id": "owner-inbox", "inbox_dir": str(self.inbox)}],
            downloads_dir=str(self.downloads_dir),
            library_dir=str(self.library),
        )
        params.update(kwargs)
        manager = SmartDownloadsManager(**params)
        manager.settings.min_free_bytes = 0
        manager.save_settings()
        return manager

    def attach_manager(self, **kwargs):
        manager = self.make_manager(**kwargs)
        self.state._downloads = manager
        return manager

    def write_inbox(self, name, payload=b"authorized-test-media"):
        path = self.inbox / name
        path.write_bytes(payload)
        return path


class UniversalSearchProviderTests(UniversalSearchBase):
    def test_provider_helpers_validate_filenames_and_group_duplicates(self):
        self.assertEqual(_safe_media_name("Safe Film 1080p.mp4"), "Safe Film 1080p.mp4")
        self.assertEqual(_safe_media_name("../evil.mp4"), "evil.mp4")
        self.assertEqual(_safe_media_name("../../.hidden.mp4"), "")
        self.assertEqual(_safe_media_name("bad.exe"), "")
        self.assertEqual(_safe_media_name("partial.mp4.part"), "")
        parsed = _split_media_filename("My Show S02E03 (2021) 1080p.mkv")
        self.assertEqual(parsed["kind"], "episode")
        self.assertEqual((parsed["season"], parsed["episode"]), (2, 3))
        self.assertEqual(parsed["year"], 2021)
        self.assertEqual(parsed["quality"], "1080p")
        self.assertEqual(parsed["series"], "My Show")
        local = SearchResult(key="local:1", title="Alpha Movie", kind="movie", year=1999,
                             providers=("local_r510",), downloaded=True, local_movie_ids=("m-alpha",),
                             qualities=("1080p",))
        tmdb = SearchResult(key="tmdb:1", title="Alpha Movie", kind="movie", year=1999,
                            providers=("tmdb",), tmdb_id=501, synopsis="Overview", rating=7.5)
        merged = group_results([local, tmdb])
        self.assertEqual(len(merged), 1)
        self.assertEqual(set(merged[0].providers), {"local_r510", "tmdb"})
        self.assertTrue(merged[0].downloaded)
        self.assertEqual(merged[0].local_movie_ids, ("m-alpha",))
        self.assertEqual(merged[0].synopsis, "Overview")

    def test_local_r510_and_downloaded_providers_return_immediately(self):
        (self.library / "Extra Film 1080p.mp4").write_bytes(b"authorized-download")
        (self.library / "bad.exe").write_bytes(b"not-media")
        (self.library / "Partial 720p.mp4.part").write_bytes(b"incomplete")
        os.symlink(self.library / "Extra Film 1080p.mp4", self.library / "Link Film 720p.mp4")
        manager = self.attach_manager()
        state = self.state
        results = state.universal_search("Alpha")
        self.assertEqual([r.title for r in results], ["Alpha Movie"])
        self.assertTrue(results[0].downloaded)
        self.assertIn("local_r510", results[0].providers)
        service = state.search_service
        service.wait(3.0)
        # Downloaded provider sees only safe complete regular files.
        service.search("Extra", background=False)
        downloaded = service.results("local_downloads")
        titles = [row.title for row in downloaded]
        self.assertIn("Extra Film", titles)
        self.assertNotIn("bad", titles)
        self.assertNotIn("Partial 720p", titles)
        self.assertNotIn("Link Film", titles)
        extra = next(row for row in downloaded if row.title == "Extra Film")
        self.assertEqual(extra.qualities, ("1080p",))
        self.assertTrue(extra.downloaded)
        self.assertEqual(len(extra.local_paths), 1)

    def test_youtube_tmdb_and_smart_downloads_all_group_with_local(self):
        (self.library / "Extra Film 1080p.mp4").write_bytes(b"authorized-download")
        self.metadata.tmdb = [
            {"id": 501, "media_type": "movie", "title": "Alpha Movie",
             "release_date": "1999-03-01", "overview": "TMDB overview.", "vote_average": 7.5},
            {"id": 502, "media_type": "tv", "title": "Show", "name": "Show",
             "first_air_date": "2001-01-01", "overview": "TMDB series.", "vote_average": 8.0},
        ]
        self.attach_manager(discovery_catalog=[
            {"title": "Alpha Movie", "media_type": "movie", "year": 1999, "rating": 7.5,
             "overview": "Discovery overview", "genres": ("Drama",)},
            {"title": "Queued Film", "media_type": "movie", "year": 2024, "rating": 6.0},
        ])
        self.write_inbox("Queued Film 1080p.mp4")
        manager = self.state._downloads
        manager.refresh_discovery()
        state = self.state
        results = state.universal_search("Alpha")
        service = state.search_service
        self.assertTrue(service.wait(3.0))
        grouped = [r for r in service.results("all") if r.title == "Alpha Movie"]
        self.assertEqual(len(grouped), 1)
        self.assertTrue({"local_r510", "tmdb", "smart_downloads"} <= set(grouped[0].providers))
        self.assertEqual(grouped[0].tmdb_id, 501)
        self.assertEqual(grouped[0].rating, 7.5)
        self.assertTrue(grouped[0].downloaded)
        # YouTube results are distinct video kind from fixture search.
        youtube = state.universal_search("midnight")
        self.assertTrue(service.wait(3.0))
        yt_rows = service.results("youtube")
        self.assertTrue(yt_rows)
        self.assertTrue(all(r.kind == "youtube" for r in yt_rows))
        # Local episode vs TMDB series keep distinct kinds.
        state.universal_search("Show")
        self.assertTrue(service.wait(3.0))
        kinds = {r.kind for r in service.results("all") if "show" in r.title.lower()}
        self.assertIn("episode", kinds)
        self.assertIn("series", kinds)

    def test_moviebox_provider_is_unavailable_without_authorized_api(self):
        provider = MovieBoxProvider()
        rows, status = provider.search("anything", {"env": {}})
        self.assertEqual(rows, [])
        self.assertIn("unavailable", status.lower())
        self.assertIn("owner", status.lower())
        rows, status = provider.search("anything", {"env": {
            "CATFLIX_MOVIEBOX_API_URL": "https://example.invalid/api",
            "CATFLIX_MOVIEBOX_AUTHORIZED": "1",
        }})
        self.assertEqual(rows, [])
        self.assertIn("no documented", status.lower())
        # The service reports the honest provider failure without crashing.
        service = UniversalSearchService(env={})
        results = service.search("alpha", background=False)
        self.assertEqual(results, [])
        self.assertIn("unavailable", service.statuses().get("moviebox", "").lower())

    def test_state_search_action_requests_authorized_download_and_blocks_duplicates(self):
        self.write_inbox("Queued Film 1080p.mp4")
        manager = self.attach_manager(discovery_catalog=[
            {"title": "Queued Film", "media_type": "movie", "year": 2024, "rating": 6.0,
             "genres": ("Drama",)},
        ])
        manager.refresh_discovery()
        state = self.state
        state.universal_search("Queued")
        self.assertTrue(state.search_service.wait(3.0))
        items = state.search_items()
        self.assertEqual(len(items), 1)
        result = items[0].extra["result"]
        actions = state.search_result_actions(result)
        ids = [row["id"] for row in actions]
        for required in ("watch_local", "watch_provider", "request_download", "download_quality",
                         "mylist", "like", "dislike", "cast", "episodes", "back"):
            self.assertIn(required, ids)
        # Cycle quality, then request an approval-only authorized import.
        state._activate_search_result_action("download_quality", result)
        self.assertEqual(state.search_quality, "4k")
        state._activate_search_result_action("request_download", result)
        tasks = list(manager.queue.tasks.values())
        self.assertEqual(len(tasks), 1)
        self.assertEqual(tasks[0].status, "awaiting_approval")
        self.assertEqual(tasks[0].quality, "4k")
        self.assertEqual(manager.settings.mode, "approval")
        self.assertIn(
            "APPROVE DOWNLOAD",
            [row["label"] for row in state.search_result_actions(result)],
        )
        # A second activation approves/starts the existing task; no duplicate
        # is created and the search detail stays synchronized.
        state._activate_search_result_action("request_download", result)
        self.assertEqual(len(manager.queue.tasks.values()), 1)
        self.assertIn("APPROVED", state.notice)
        self.assertTrue(manager.wait_task(tasks[0].task_id, timeout=5.0))
        self.assertEqual(manager.get(tasks[0].task_id).status, "imported")
        # My List, like and dislike are local-only states.
        state._activate_search_result_action("mylist", result)
        state._activate_search_result_action("like", result)
        state._activate_search_result_action("dislike", result)
        self.assertTrue(state.search_votes[result.key] == -1)
        # Unsupported provider watch/cast and remote episodes are honest.
        state._activate_search_result_action("watch_provider", result)
        self.assertIn("NO AUTHORIZED", state.notice)
        state._activate_search_result_action("episodes", result)
        self.assertIn("NO LOCAL EPISODES", state.notice)

    def test_search_watch_local_plays_downloaded_file_outside_catalog(self):
        self.attach_manager()
        path = self.library / "Downloaded Film 1080p.mp4"
        path.write_bytes(b"authorized-local-download")
        state = self.state
        state.universal_search("Downloaded")
        self.assertTrue(state.search_service.wait(3.0))
        items = state.search_items()
        self.assertEqual(len(items), 1)
        result = items[0].extra["result"]
        self.assertIn("local_downloads", result.providers)
        actions = state.search_result_actions(result)
        self.assertIn("WATCH LOCALLY", [row["label"] for row in actions])
        state._activate_search_result_action("watch_local", result)
        self.assertEqual(state.overlay, "playback")
        movie_id = str(state.playback.get("movie_id") or "")
        self.assertTrue(movie_id.startswith("download:"))
        raw = state.ondemand.find(movie_id)
        self.assertIsNotNone(raw)
        self.assertEqual(raw.source, "local")
        self.assertEqual(raw.path, str(path.resolve()))
        # A path outside the Smart Downloads library is rejected.
        outside = self.tmp / "outside.mp4"
        outside.write_bytes(b"not-in-library")
        fake = SearchResult(
            key="downloaded:outside", title="Outside", providers=("local_downloads",),
            local_paths=(str(outside),), downloaded=True, kind="movie",
        )
        self.assertIsNone(state._downloaded_local_raw(fake))

    def test_search_actions_watch_local_resume_episodes_and_restore_after_playback(self):
        alpha = self.cinema.find_movie("m-alpha")
        self.ondemand.record_progress(alpha, 42.0, 200.0)
        state = self.state
        state.universal_search("Alpha")
        self.assertTrue(state.search_service.wait(3.0))
        items = state.search_items()
        result = items[0].extra["result"]
        actions = state.search_result_actions(result)
        self.assertIn("RESUME 0:42", actions[0]["label"])
        state.section = "search"
        state.focus_region = "content"
        state.focus["search"] = 0
        state.open_detail(items[0])
        self.assertEqual(state.overlay, "detail")
        state.detail_action_index = 0
        state.key("select")
        self.assertEqual(state.overlay, "playback")
        self.assertEqual(state.playback.get("movie_id"), "m-alpha")
        self.assertEqual(state.playback.get("resume_position"), 42.0)
        state.key("back")  # to detail
        self.assertEqual(state.overlay, "detail")
        state.key("back")  # to search results
        self.assertIsNone(state.overlay)
        self.assertEqual(state.section, "search")
        self.assertEqual(state.search_query, "Alpha")
        self.assertEqual(state.focus["search"], 0)
        self.assertEqual([i.title for i in state.search_items()], ["Alpha Movie"])
        # View seasons and episodes navigates to the local series catalog.
        state.universal_search("Show")
        self.assertTrue(state.search_service.wait(3.0))
        episode_row = next(item for item in state.search_items() if item.badge == "EPISODE")
        state._activate_search_result_action("episodes", episode_row.extra["result"])
        self.assertEqual(state.section, "series")
        self.assertTrue(state.series_episode_items())

    def test_search_source_tabs_and_nav_entry_and_no_channel_tuning(self):
        self.assertIn("search", [key for key, _label in SECTIONS])
        state = self.state
        state._tune_channel_key("mice")
        tuned = state.tuned_channel
        state.open_universal_search()
        self.assertEqual(state.section, "search")
        self.assertEqual(state.overlay, "keyboard")
        self.assertEqual(state.keyboard.get("target"), "universal")
        self.assertEqual(state.tuned_channel, tuned)
        state.key("3")  # typing digit in keyboard never tunes
        self.assertEqual(state.keyboard.get("text"), "3")
        self.assertEqual(state.tuned_channel, tuned)
        state.key("back")
        state.universal_search("Alpha")
        self.assertTrue(state.search_service.wait(3.0))
        state.focus_region = "content"
        state.key("up")
        self.assertEqual(state.focus_region, "search_tabs")
        start = state.search_source
        state.key("right")
        self.assertNotEqual(state.search_source, start)
        self.assertEqual(state.tuned_channel, tuned)
        state.key("3")
        self.assertEqual(state.tuned_channel, tuned)
        self.assertEqual(state.digit_buffer, "")
        state.set_search_source("all")
        self.assertEqual(len(state.search_results("all")), len(state.search_items()))


try:
    from PyQt6.QtCore import QEvent, QPoint, Qt
    from PyQt6.QtGui import QKeyEvent
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication
    from v27_qt import PrototypeWindow
except Exception:  # pragma: no cover - Qt runtime unavailable
    QApplication = None
    PrototypeWindow = None
    QEvent = QPoint = Qt = QKeyEvent = QTest = None


@unittest.skipIf(QApplication is None or PrototypeWindow is None, "PyQt6 and its native runtime libraries are unavailable")
class UniversalSearchQtTests(UniversalSearchBase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(["midnight-universal-search-qt-tests"])

    def setUp(self):
        super().setUp()
        self.attach_manager()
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
        self._tmp.cleanup()

    def _show(self, width=1280, height=720):
        self.window.resize(width, height)
        self.window.show()
        self.window.raise_()
        self.window.activateWindow()
        self.window.setFocus()
        self.app.processEvents()

    def _paint(self):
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

    def _press(self, key, text=""):
        self.window.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier, text))
        self.app.processEvents()

    def _find(self, kind, predicate=None):
        for hit_kind, rect, payload in reversed(self.window._hit_regions):
            if hit_kind == kind and (predicate is None or predicate(payload)):
                return rect, payload
        self.fail(f"no hit region kind={kind}")

    def test_qt_s_opens_search_physical_keyboard_sources_mouse_and_actions(self):
        state = self.state
        self._show()
        self._paint()
        # Always-visible Search nav action is present.
        nav_payloads = [payload for kind, _rect, payload in self.window._hit_regions if kind == "nav"]
        self.assertIn("search", nav_payloads)
        # S from Live opens the universal search page and shared keyboard.
        self._press(Qt.Key.Key_S)
        self.assertEqual(state.section, "search")
        self.assertEqual(state.overlay, "keyboard")
        self.assertEqual(state.keyboard.get("target"), "universal")
        for key, text in ((Qt.Key.Key_A, "a"), (Qt.Key.Key_L, "l"), (Qt.Key.Key_P, "p"),
                          (Qt.Key.Key_H, "h"), (Qt.Key.Key_A, "a")):
            self._press(key, text)
        self.assertEqual(str(state.keyboard.get("text")).lower(), "alpha")
        state._submit_keyboard("Alpha")
        self.assertTrue(state.search_service.wait(3.0))
        self._paint()
        tabs = [(payload, rect) for kind, rect, payload in self.window._hit_regions if kind == "search_source"]
        self.assertTrue(any(payload == "all" for payload, _ in tabs))
        rows = [rect for kind, rect, _payload in self.window._hit_regions if kind == "search_row"]
        self.assertTrue(rows)
        self.assertIn("search_source:all", state.focus_geometry)
        self.assertIn("content:search:0", state.focus_geometry)
        # Single click on a source filter applies it.
        source_rect, _ = self._find("search_source", lambda p: p == "tmdb")
        QTest.mouseClick(self.window, Qt.MouseButton.LeftButton,
                         pos=QPoint(int(source_rect.center().x()), int(source_rect.center().y())))
        self.app.processEvents()
        self.assertEqual(state.search_source, "tmdb")
        state.set_search_source("all")
        self._paint()
        # Single click on a result opens its detail action menu.
        row_rect, _ = self._find("search_row", lambda p: p == 0)
        QTest.mouseClick(self.window, Qt.MouseButton.LeftButton,
                         pos=QPoint(int(row_rect.center().x()), int(row_rect.center().y())))
        self.app.processEvents()
        self.assertEqual(state.overlay, "detail")
        self._paint()
        actions = [(payload, rect) for kind, rect, payload in self.window._hit_regions if kind == "detail_action"]
        self.assertGreaterEqual(len(actions), 8)
        # Click the quality action and confirm it cycles the authorized quality.
        before = state.search_quality
        quality_index, quality_rect = next(
            (payload, rect) for payload, rect in actions
            if state.detail_actions()[payload]["id"] == "download_quality"
        )
        QTest.mouseClick(self.window, Qt.MouseButton.LeftButton,
                         pos=QPoint(int(quality_rect.center().x()), int(quality_rect.center().y())))
        self.app.processEvents()
        self.assertNotEqual(state.search_quality, before)
        # Escape returns to the search page with the query and results preserved.
        self._press(Qt.Key.Key_Escape)
        self.assertIsNone(state.overlay)
        self.assertEqual(state.section, "search")
        self.assertEqual(state.search_query, "Alpha")
        self.assertTrue(state.search_items())


if __name__ == "__main__":
    unittest.main()

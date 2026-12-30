"""Phase 4 Smart Downloads, discovery and approval queue tests."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

from cinema import CinemaState
from ondemand import OnDemandService
from smart_downloads import SmartDownloadsManager, sanitize_media_filename
from v27_state import PrototypeState


def _movie(title, movie_id, *, kind="movie", series="", season=0, episode=0,
           genres=("drama",), duration=100.0, mtime=100.0, source="local", path="/tmp/x.mp4"):
    return SimpleNamespace(
        title=title, movie_id=movie_id, media_kind=kind, series=series, season=season,
        episode=episode, genres=tuple(genres), duration=duration, effective_duration=duration,
        metadata_known=True, mtime=mtime, source=source, path=path, width=1280, height=720,
        size=1000, episode_title="",
    )


class FakeCinema:
    def __init__(self, state_dir: str, movies, metadata_service=None) -> None:
        self.state = CinemaState(state_dir)
        self._movies = list(movies)
        self.metadata_service = metadata_service
        self.refreshed = []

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
        self.refreshed.append(True)
        return list(self._movies), "REFRESHED"


class FakeMetadata:
    def __init__(self, matches) -> None:
        self.matches = dict(matches)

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


def build_catalog():
    movies = [
        _movie("Alpha Movie", "m-alpha", genres=("drama",), mtime=300.0, duration=200.0),
        _movie("Beta Movie", "m-beta", genres=("comedy",), mtime=100.0, duration=100.0),
        _movie("Gamma Movie", "m-gamma", genres=("sci-fi",), mtime=200.0, duration=150.0),
        _movie("Delta Drama", "m-delta", genres=("drama",), mtime=250.0, duration=160.0),
    ]
    episodes = [
        _movie("Show S01E01", "e-s1-1", kind="episode", series="Show", season=1, episode=1, genres=("comedy",), mtime=400.0),
        _movie("Show S01E02", "e-s1-2", kind="episode", series="Show", season=1, episode=2, genres=("comedy",), mtime=390.0),
    ]
    return movies, episodes


class SmartDownloadsBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="midnight-smart-downloads-")
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.inbox = self.tmp / "inbox"
        self.inbox.mkdir()
        self.library = self.tmp / "library"
        self.downloads_dir = self.tmp / "downloads"
        movies, episodes = build_catalog()
        self.metadata = FakeMetadata({
            "m-alpha": {"title": "Alpha Movie", "overview": "A matched overview.", "genres": ("Drama",),
                        "year": 1999, "rating": 7.5, "cast": (("Star Actor", "Lead"),), "directors": ("Jane Director",)},
            "tv:Show": {"title": "Show", "overview": "A matched series overview.", "genres": ("Comedy",),
                        "year": 2001, "rating": 7.0},
        })
        self.cinema = FakeCinema(str(self.tmp / "cinema"), movies + episodes, self.metadata)
        self.ondemand = OnDemandService(self.cinema, self.metadata)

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

    def write_media(self, name, payload=b"authorized-test-media"):
        path = self.inbox / name
        path.write_bytes(payload)
        return path


class DiscoveryAndRecommendationTests(SmartDownloadsBase):
    def test_discovery_outside_library_recommendations_followed_episodes_and_reasons(self):
        favorite = self.cinema.find_movie("m-alpha")
        self.ondemand.toggle_favorite(favorite)
        episode1 = self.cinema.find_movie("e-s1-1")
        self.ondemand.record_progress(episode1, 50.0, 50.0, finished=True)
        manager = self.make_manager(discovery_catalog=[
            {"title": "Alpha Movie", "media_type": "movie", "year": 1999, "genres": ("Drama",)},
            {"title": "External Drama", "media_type": "movie", "year": 2024, "genres": ("Drama",),
             "cast": ("Star Actor",), "directors": ("Jane Director", "Jane Director"), "rating": 8.1},
            {"title": "Outside Comedy", "media_type": "tv", "year": 2023, "genres": ("Comedy",), "rating": 6.0},
            {"title": "No Preference Title", "media_type": "movie", "year": 2020, "genres": ("Western",)},
        ])
        self.assertEqual(manager.settings.mode, "approval")
        entries = manager.refresh_discovery()
        titles = [entry["title"] for entry in entries]
        self.assertNotIn("Alpha Movie", titles)  # filtered out: already in local library
        self.assertIn("External Drama", titles)
        profile = manager.cached_preference_profile()
        self.assertTrue(profile.get("genres"))
        self.assertIn("Star Actor", [name for name, _weight in profile.get("actors", ())])
        self.assertIn("Jane Director", [name for name, _weight in profile.get("directors", ())])

        recs = manager.recommended_entries(limit=30)
        by_title = {}
        for entry in recs:
            by_title.setdefault(entry["title"], entry)
            self.assertTrue(entry["reason"], f"missing reason for {entry['title']}")
        self.assertNotIn("Alpha Movie", by_title)  # favorite is not recommended to itself
        self.assertIn("Delta Drama", by_title)
        self.assertIn("Drama", by_title["Delta Drama"]["reason"])
        self.assertIn("External Drama", by_title)
        self.assertIn("Drama", by_title["External Drama"]["reason"])
        self.assertTrue(all(entry["reason"] for entry in entries))
        followed = [entry for entry in recs if "followed series" in entry["reason"]]
        self.assertEqual(len(followed), 1)
        self.assertIn("Show", followed[0]["reason"])
        self.assertEqual(followed[0]["season"], 1)
        self.assertEqual(followed[0]["episode"], 2)
        self.assertNotIn("Show S01E01", by_title)
        self.assertTrue(by_title["External Drama"]["in_library"] is False)

    def test_optional_local_ollama_recommendations_and_failure_status(self):
        calls = []

        def transport(url, payload):
            calls.append((url, payload))
            return json.dumps({"response": json.dumps({"items": [
                {"title": "Ollama Pick", "media_type": "movie", "year": 2020,
                 "reason": "Matches your local drama preference"},
            ]})})

        manager = self.make_manager(ollama_transport=transport)
        # Disabled by default: no local or network call.
        result = manager.refresh_ollama_recommendations()
        self.assertEqual(result["status"], "OFF")
        self.assertEqual(calls, [])
        message = manager.cycle_setting("ollama")
        self.assertIn("ON", message)
        result = manager.refresh_ollama_recommendations()
        self.assertEqual(result["status"], "OK")
        self.assertEqual(calls[0][0].split("/api/")[-1], "generate")
        second = manager.recommended_entries(limit=30)
        self.assertIn("Ollama Pick", [entry["title"] for entry in second])
        ollama_entry = next(entry for entry in second if entry["title"] == "Ollama Pick")
        self.assertTrue(ollama_entry["reason"].startswith("Ollama:"))

        def broken(url, payload):
            raise OSError("connection refused")

        second_manager = self.make_manager(downloads_dir=str(self.tmp / "dl2"), ollama_transport=broken)
        second_manager.cycle_setting("ollama")
        status = second_manager.refresh_ollama_recommendations()
        self.assertTrue(status["status"].startswith("UNAVAILABLE"))
        self.assertEqual(status["items"], [])


class DownloadManagementTests(SmartDownloadsBase):
    def test_approval_only_default_no_write_before_approval_duplicates_and_refresh(self):
        media = self.write_media("Test Movie 1080p.mp4", b"authorized-test-media-payload")
        expected_sha = hashlib.sha256(media.read_bytes()).hexdigest()
        refreshed = []
        looked_up = []
        manager = self.make_manager(
            catalog_refresh=lambda path: refreshed.append(path),
            metadata_lookup=lambda task, path: looked_up.append((task.task_id, path)) or {"title": task.title, "artwork": "/tmp/art.jpg"},
        )
        self.assertEqual(manager.settings.mode, "approval")
        with self.assertRaises(ValueError):
            manager.request_download({"title": "Test Movie", "in_library": True})
        with self.assertRaises(ValueError):
            manager.request_download({"title": "No Such Authorized File"})
        task = manager.request_download({"title": "Test Movie", "media_type": "movie"})
        self.assertEqual(task.status, "awaiting_approval")
        self.assertEqual(task.filename, "Test Movie 1080p.mp4")
        self.assertEqual(task.quality, "1080p")
        self.assertFalse(self.library.exists())
        self.assertEqual(manager.process_task(task.task_id), "awaiting_approval")
        self.assertFalse((self.library / "Test Movie 1080p.mp4").exists())
        # Duplicate request detection before approval.
        with self.assertRaises(ValueError) as ctx:
            manager.request_download({"title": "Test Movie", "media_type": "movie"})
        self.assertIn("DUPLICATE", str(ctx.exception))
        self.assertTrue(manager.approve(task.task_id))
        status = manager.process_task(task.task_id)
        self.assertEqual(status, "imported")
        imported = self.library / "Test Movie 1080p.mp4"
        self.assertTrue(imported.is_file())
        self.assertEqual(imported.read_bytes(), media.read_bytes())
        self.assertEqual(task.sha256, expected_sha)
        self.assertTrue(task.verified)
        self.assertEqual(refreshed, [str(imported)])
        self.assertEqual(looked_up[0][0], task.task_id)
        self.assertEqual(manager.metadata_match(task.task_id), {"title": "Test Movie", "artwork": "/tmp/art.jpg"})
        self.assertTrue(manager.verify_integrity(task.task_id))
        imported.write_bytes(b"tampered")
        self.assertFalse(manager.verify_integrity(task.task_id))
        # Duplicate content from another filename is rejected by hash.
        imported.write_bytes(media.read_bytes())
        self.write_media("Another Name 1080p.mp4", media.read_bytes())
        other = manager.request_download({"title": "Another Name", "media_type": "movie"})
        manager.approve(other.task_id)
        self.assertEqual(manager.process_task(other.task_id), "duplicate")
        self.assertFalse((self.library / "Another Name 1080p.mp4").exists())

    def test_automatic_acquisition_requires_owner_approval(self):
        self.write_media("Auto Movie 1080p.mp4", b"auto-media-payload")
        manager = self.make_manager()
        self.assertFalse(manager.set_mode("automatic"))
        self.assertEqual(manager.settings.mode, "approval")
        self.assertFalse(manager.toggle_automatic())
        self.assertEqual(manager.settings.mode, "approval")
        first = manager.request_download({"title": "Auto Movie", "media_type": "movie"})
        self.assertEqual(first.status, "awaiting_approval")
        manager.cancel(first.task_id)
        self.assertTrue(manager.set_mode("automatic", owner_approval=True))
        self.assertTrue(manager.automatic_enabled)
        second = manager.request_download({"title": "Auto Movie", "media_type": "movie"})
        self.assertEqual(second.status, "approved")
        results = manager.process_pending()
        self.assertEqual(results[0]["status"], "imported")
        self.assertTrue((self.library / "Auto Movie 1080p.mp4").is_file())
        # Turning approval-only back does not need owner approval.
        self.assertTrue(manager.toggle_automatic())
        self.assertFalse(manager.automatic_enabled)

    def test_quality_preference_720_1080_4k_when_available(self):
        self.write_media("Quality Movie 720p.mp4", b"q720")
        self.write_media("Quality Movie 1080p.mp4", b"q1080")
        self.write_media("Quality Movie 2160p.mp4", b"q2160")
        self.write_media("Fallback Movie 720p.mp4", b"fallback")
        manager = self.make_manager()
        manager.settings.quality = "720p"
        t720 = manager.request_download({"title": "Quality Movie"})
        self.assertEqual(t720.filename, "Quality Movie 720p.mp4")
        manager.cancel(t720.task_id)
        manager.settings.quality = "1080p"
        t1080 = manager.request_download({"title": "Quality Movie"})
        self.assertEqual(t1080.filename, "Quality Movie 1080p.mp4")
        manager.cancel(t1080.task_id)
        manager.settings.quality = "4k"
        t4k = manager.request_download({"title": "Quality Movie"})
        self.assertEqual(t4k.filename, "Quality Movie 2160p.mp4")
        manager.cancel(t4k.task_id)
        tfallback = manager.request_download({"title": "Fallback Movie"})
        self.assertEqual(tfallback.filename, "Fallback Movie 720p.mp4")
        self.assertEqual(tfallback.quality, "4k")

    def test_filename_sanitization_unsafe_paths_and_unauthorized_sources(self):
        self.assertEqual(sanitize_media_filename("../../safe.mp4"), "safe.mp4")
        for bad in ("", ".hidden.mp4", "movie.exe", "movie.mp4.part", "bad\nname.mp4", ".."):
            with self.assertRaises(ValueError):
                sanitize_media_filename(bad)
        self.write_media("Safe Film 1080p.mp4", b"safe")
        manager = self.make_manager()
        task = manager.request_download({"title": "Safe Film", "media_type": "movie"},
                                        filename="../Safe Film 1080p.mp4", source_id="owner-inbox")
        self.assertEqual(task.filename, "Safe Film 1080p.mp4")
        manager.cancel(task.task_id)
        with self.assertRaises(ValueError):
            manager.request_download({"title": "Safe Film"}, filename="Safe Film 1080p.mp4", source_id="provider-api")

    def test_storage_limit_minimum_free_space_and_schedule(self):
        self.write_media("Limit Movie 1080p.mp4", b"x" * 4096)
        manager = self.make_manager()
        manager.settings.max_storage_bytes = 100
        manager.save_settings()
        task = manager.request_download({"title": "Limit Movie"})
        manager.approve(task.task_id)
        self.assertEqual(manager.process_task(task.task_id), "failed")
        self.assertEqual(task.error, "STORAGE LIMIT REACHED")
        manager.cancel(task.task_id)
        manager.settings.max_storage_bytes = 0
        manager.settings.min_free_bytes = 10 ** 15
        manager.save_settings()
        task2 = manager.request_download({"title": "Limit Movie"})
        manager.approve(task2.task_id)
        self.assertEqual(manager.process_task(task2.task_id), "failed")
        self.assertEqual(task2.error, "MINIMUM FREE SPACE")
        manager.cancel(task2.task_id)
        manager.settings.min_free_bytes = 0
        manager.save_settings()
        task3 = manager.request_download({"title": "Limit Movie"}, schedule="overnight")
        manager.approve(task3.task_id)
        status = manager.process_task(task3.task_id, now_hour=12)
        self.assertEqual(status, "approved")
        self.assertEqual(task3.error, "QUEUED FOR OVERNIGHT WINDOW")
        self.assertFalse((self.library / "Limit Movie 1080p.mp4").exists())
        self.assertEqual(manager.process_task(task3.task_id, now_hour=2), "imported")
        self.assertTrue((self.library / "Limit Movie 1080p.mp4").is_file())

    def test_pause_resume_cancel_retry_progress_eta_and_integrity(self):
        big = self.write_media("Slow Movie 1080p.mp4", b"a" * (3 * 1024 * 1024))
        manager = self.make_manager()
        manager.settings.bandwidth_kbps = 2000
        manager.save_settings()
        task = manager.request_download({"title": "Slow Movie"})
        manager.approve(task.task_id)
        self.assertTrue(manager.start_task(task.task_id))
        deadline = time.monotonic() + 5.0
        saw_progress = False
        saw_eta = False
        while time.monotonic() < deadline:
            info = manager.progress_info(task.task_id)
            if task.status == "downloading" and info.get("bytes_done", 0) > 0:
                saw_progress = True
                self.assertGreater(info["percent"], 0.0)
                if info.get("eta_seconds") is not None:
                    saw_eta = True
                    break
            time.sleep(0.02)
        self.assertTrue(saw_progress, "download did not report progress")
        self.assertTrue(saw_eta, "download did not report estimated completion")
        self.assertTrue(manager.pause(task.task_id))
        self.assertTrue(manager.wait_task(task.task_id, timeout=5.0))
        self.assertEqual(task.status, "paused")
        self.assertFalse((self.library / "Slow Movie 1080p.mp4").exists())
        self.assertFalse(manager.is_processing(task.task_id))
        self.assertTrue(manager.resume(task.task_id))
        self.assertEqual(task.status, "approved")
        self.assertTrue(manager.start_task(task.task_id))
        self.assertTrue(manager.wait_task(task.task_id, timeout=10.0))
        self.assertEqual(task.status, "imported")
        self.assertTrue(manager.verify_integrity(task.task_id))
        self.assertEqual(big.stat().st_size, 3 * 1024 * 1024)

        # Cancel an active slow download and retry a cancelled task.
        self.write_media("Cancel Movie 1080p.mp4", b"b" * (3 * 1024 * 1024))
        cancel_task = manager.request_download({"title": "Cancel Movie"})
        manager.approve(cancel_task.task_id)
        manager.start_task(cancel_task.task_id)
        time.sleep(0.05)
        self.assertTrue(manager.cancel(cancel_task.task_id))
        self.assertTrue(manager.wait_task(cancel_task.task_id, timeout=5.0))
        self.assertEqual(cancel_task.status, "cancelled")
        self.assertFalse((self.library / "Cancel Movie 1080p.mp4").exists())
        self.assertTrue(manager.retry(cancel_task.task_id))
        self.assertEqual(cancel_task.status, "approved")

        # Retry a failed task after the authorized file appears.
        broken = manager.request_download({"title": "Broken Movie"}, filename="Broken Movie 1080p.mp4", source_id="owner-inbox")
        manager.approve(broken.task_id)
        self.assertEqual(manager.process_task(broken.task_id), "failed")
        self.assertEqual(broken.error, "AUTHORIZED FILE NOT FOUND")
        self.write_media("Broken Movie 1080p.mp4", b"now-available")
        self.assertTrue(manager.retry(broken.task_id))
        self.assertEqual(manager.process_task(broken.task_id), "imported")

    def test_settings_persistence_staging_and_tab_rows(self):
        self.write_media("Settings Movie 1080p.mp4", b"settings-media")
        custom_staging = self.tmp / "custom-staging"
        manager = self.make_manager(staging_dir=str(custom_staging))
        self.assertEqual(manager.settings.staging_dir, str(custom_staging))
        self.assertIn("4K", manager.cycle_setting("quality"))
        self.assertIn("720P", manager.cycle_setting("quality"))
        self.assertIn("ON", manager.cycle_setting("ollama"))
        self.assertEqual(manager.cycle_setting("schedule"), "DOWNLOAD SCHEDULE: OVERNIGHT")
        changed = manager.cycle_setting("bandwidth")
        self.assertIn("BANDWIDTH LIMIT", changed)
        rows = {row["id"]: row for row in manager.settings_rows()}
        self.assertEqual(set(rows), {"mode", "quality", "storage_limit", "min_free", "schedule", "bandwidth", "staging", "ollama"})
        self.assertEqual(rows["mode"]["value"], "AUTOMATIC" if manager.automatic_enabled else "APPROVAL ONLY")
        task = manager.request_download({"title": "Settings Movie"})
        manager.approve(task.task_id)
        self.assertEqual(manager.process_task(task.task_id, now_hour=2), "imported")
        self.assertEqual(list(custom_staging.glob("*")), [])
        reloaded = self.make_manager(staging_dir=str(custom_staging))
        self.assertEqual(reloaded.get(task.task_id).status, "imported")
        self.assertEqual(reloaded.settings.ollama_enabled, True)
        self.assertEqual(reloaded.tab_rows("completed")[0]["title"], "Settings Movie")


class SmartDownloadsStateAndQtTests(SmartDownloadsBase):
    def make_state(self, manager_kwargs=None):
        movies = self.cinema._movies
        state = PrototypeState(cinema=self.cinema, env={
            "HOME": str(self.tmp),
            "CATFLIX_APP_SETTINGS": str(self.tmp / "settings.json"),
            "CATFLIX_YOUTUBE_FIXTURE": "1",
        })
        kwargs = dict(
            ondemand=state.ondemand,
            metadata_service=self.metadata,
            sources=[{"id": "owner-inbox", "inbox_dir": str(self.inbox)}],
            downloads_dir=str(self.downloads_dir),
            library_dir=str(self.library),
        )
        if manager_kwargs:
            kwargs.update(manager_kwargs)
        manager = SmartDownloadsManager(**kwargs)
        manager.settings.min_free_bytes = 0
        manager.save_settings()
        state._downloads = manager
        return state, manager

    def test_state_smart_downloads_tabs_keyboard_requests_approval_and_settings_confirm(self):
        self.write_media("External Film 1080p.mp4", b"external-film")
        state, manager = self.make_state(manager_kwargs={
            "discovery_catalog": [{"title": "External Film", "media_type": "movie", "year": 2024, "genres": ("Drama",), "rating": 7.9}],
        })
        state.go_section("downloads")
        self.assertEqual(state.section, "downloads")
        self.assertEqual(state.downloads_tab, "discover")
        tabs = []
        for _ in range(7):
            tabs.append(state.downloads_tab)
            state.key("right")
        self.assertEqual(len(set(tabs)), 7)
        self.assertEqual(state.downloads_tab, "discover")
        state.key("left")
        self.assertEqual(state.downloads_tab, "settings")
        self.assertEqual(len(state.downloads_items()), 8)
        # Automatic mode needs two Enter confirmations.
        state.focus["downloads"] = 0
        state.key("select")
        self.assertTrue(state._downloads_auto_confirm)
        self.assertEqual(manager.settings.mode, "approval")
        state.key("select")
        self.assertEqual(manager.settings.mode, "automatic")
        self.assertFalse(state._downloads_auto_confirm)
        state.key("select")
        self.assertEqual(manager.settings.mode, "approval")
        # Refresh discovery and request a download from the Recommended tab.
        state.set_downloads_tab("discover")
        state.key("refresh")
        self.assertEqual(len(state.downloads_items()), 1)
        self.assertEqual(state.downloads_items()[0].title, "External Film")
        state.key("select")
        self.assertEqual(len(manager.tasks_for_tab("queue")), 1)
        # Queue tab: Enter approves and starts the background download.
        state.set_downloads_tab("queue")
        self.assertEqual(len(state.downloads_items()), 1)
        state.key("select")
        task = manager.tasks_for_tab("queue")[0] if manager.tasks_for_tab("queue") else list(manager.queue.tasks.values())[0]
        self.assertTrue(manager.wait_task(task.task_id, timeout=5.0))
        self.assertEqual(manager.get(task.task_id).status, "imported")
        state.set_downloads_tab("completed")
        self.assertEqual(state.downloads_items()[0].title, "External Film")
        state.key("select")
        self.assertIn("VERIFIED", state.notice)
        # Cancel key on a queued task.
        self.write_media("Queued Film 1080p.mp4", b"queued")
        state.set_downloads_tab("discover")
        # Discovery catalog only contains External Film; use manager direct request for queued task.
        queued = manager.request_download({"title": "Queued Film"})
        state.set_downloads_tab("queue")
        self.assertEqual(manager.tab_rows("queue")[0]["task"].task_id, queued.task_id)
        state.key("cancel_download")
        self.assertEqual(manager.get(queued.task_id).status, "cancelled")

    def test_qt_smart_downloads_tabs_rows_and_actions_clickable(self):
        try:
            from PyQt6.QtWidgets import QApplication
            from PyQt6.QtCore import Qt, QPoint
            from PyQt6.QtTest import QTest
        except Exception as exc:
            self.skipTest(f"PyQt6 unavailable: {exc}")
        from v27_qt import PrototypeWindow

        self.write_media("Qt Movie 1080p.mp4", b"qt-movie-media")
        state, manager = self.make_state(manager_kwargs={
            "discovery_catalog": [{"title": "Qt Movie", "media_type": "movie", "year": 2024,
                                   "genres": ("Drama",), "rating": 8.0}],
        })
        app = QApplication.instance() or QApplication(["smart-downloads-qt"])
        window = PrototypeWindow(state)
        self.window = window
        self.addCleanup(self._cleanup_qt)
        state.go_section("downloads")

        def paint():
            before = window._paint_count
            deadline = time.monotonic() + 3.0
            while True:
                window.resize(1280, 720)
                if not window.isVisible():
                    window.show()
                window.raise_()
                window.activateWindow()
                window.setFocus()
                app.processEvents()
                window.repaint()
                app.processEvents()
                if window._paint_count > before or time.monotonic() >= deadline:
                    break
                time.sleep(0.01)
            self.assertGreater(window._paint_count, before, "window did not paint")

        def hit(kind, predicate=None):
            for hk, rect, payload in reversed(window._hit_regions):
                if hk == kind and (predicate is None or predicate(payload)):
                    return rect, payload
            self.fail(f"no hit region kind={kind}")

        def click(rect):
            QTest.mouseClick(window, Qt.MouseButton.LeftButton,
                             pos=QPoint(int(rect.center().x()), int(rect.center().y())))
            app.processEvents()

        paint()
        tab, _ = hit("download_tab", lambda p: p == "settings")
        click(tab)
        self.assertEqual(state.downloads_tab, "settings")
        paint()
        row, payload = hit("download_row", lambda p: p[0] == "settings" and p[1] == 1)
        click(row)
        self.assertEqual(manager.settings.quality, "4k")
        paint()
        tab, _ = hit("download_tab", lambda p: p == "discover")
        click(tab)
        self.assertEqual(state.downloads_tab, "discover")
        paint()
        refresh, _ = hit("download_action", lambda p: p == "refresh")
        click(refresh)
        self.assertEqual(state.downloads_items()[0].title, "Qt Movie")
        paint()
        row, _ = hit("download_row", lambda p: p[0] == "discover" and p[1] == 0)
        click(row)
        self.assertEqual(len(manager.tasks_for_tab("queue")), 1)
        paint()
        tab, _ = hit("download_tab", lambda p: p == "queue")
        click(tab)
        paint()
        row, _ = hit("download_row", lambda p: p[0] == "queue" and p[1] == 0)
        click(row)
        task = list(manager.queue.tasks.values())[0]
        self.assertTrue(manager.wait_task(task.task_id, timeout=5.0))
        self.assertEqual(manager.get(task.task_id).status, "imported")
        paint()
        tab, _ = hit("download_tab", lambda p: p == "completed")
        click(tab)
        paint()
        verify, _ = hit("download_action", lambda p: p == "primary")
        click(verify)
        self.assertIn("VERIFIED", state.notice)

    def _cleanup_qt(self):
        window = getattr(self, "window", None)
        if window is None:
            return
        try:
            window.stop_spotlight()
        except Exception:
            pass
        try:
            window._preview.surface.hide()
            window._preview.close()
        except Exception:
            pass
        try:
            window.close()
            window.hide()
            window.deleteLater()
        except Exception:
            pass
        try:
            from PyQt6.QtWidgets import QApplication
            app = QApplication.instance()
            if app is not None:
                from PyQt6.QtCore import QEvent
                app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
                app.processEvents()
        except Exception:
            pass
        self.window = None


if __name__ == "__main__":
    unittest.main()

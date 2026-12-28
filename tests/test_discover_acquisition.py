"""Private Discover recommendations, Midnight UI and guarded acquisition queue."""

from __future__ import annotations

import curses
import json
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import catflix
import home
from acquisition import AcquisitionQueue
from app_settings import AppSettingsStore
from cinema import CinemaState
from discover import DiscoverEngine
from discover_screen import DiscoverScreen, SECTION_KEYS
from engine import Frame, HeadlessRenderer, style_background
from tests.test_cli import FakeScreen


def movie(mid, title, kind="movie", *, series="", season=0, episode=0, mtime=0.0):
    return SimpleNamespace(
        movie_id=mid, title=title, media_kind=kind, series=series, season=season,
        episode=episode, genres=(), mtime=mtime, effective_duration=100.0, duration=100.0,
        source="local", metadata_known=True,
    )


class FakeService:
    def __init__(self, movies, state):
        self._movies = list(movies)
        self.state = state

    def movies(self):
        return list(self._movies)

    def find_movie(self, mid):
        return next((m for m in self._movies if m.movie_id == mid), None)

    def toggle_watchlist(self, movie):
        return self.state.toggle_watchlist(movie.movie_id)

    def toggle_favorite(self, movie):
        return self.state.toggle_favorite(movie.movie_id)

    def set_thumb(self, movie, value):
        return self.state.set_thumb(movie.movie_id, value)

    def toggle_followed(self, movie):
        return self.state.toggle_followed(movie.movie_id)


class FakeMetadata:
    def __init__(self, genres):
        self.genres = genres

    def lookup(self, movie):
        return SimpleNamespace(record=SimpleNamespace(genres=tuple(self.genres.get(movie.movie_id, ()))))


class DiscoverEngineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.state = CinemaState(self.tmp.name)
        self.movies = [
            movie("m1", "Action One", mtime=10),
            movie("m2", "Action Two", mtime=30),
            movie("m3", "Comedy One", mtime=20),
            movie("e1", "Pilot", "episode", series="Space Show", season=1, episode=1, mtime=5),
            movie("e2", "Second", "episode", series="Space Show", season=1, episode=2, mtime=50),
            movie("e10", "Third", "episode", series="Space Show", season=1, episode=10, mtime=40),
            movie("e3", "New Season", "episode", series="Space Show", season=2, episode=1, mtime=60),
            movie("o1", "Other Pilot", "episode", series="Another Show", season=1, episode=1, mtime=15),
        ]
        self.genres = {
            "m1": ("Action",), "m2": ("Action", "Thriller"), "m3": ("Comedy",),
            "e1": ("Sci-Fi",), "e2": ("Sci-Fi",), "e10": ("Sci-Fi",), "e3": ("Sci-Fi",),
            "o1": ("Drama",),
        }
        self.service = FakeService(self.movies, self.state)
        self.engine = DiscoverEngine(self.service, FakeMetadata(self.genres))

    def test_explicit_preferences_recommendations_and_no_sensitive_inference(self) -> None:
        # With no explicit signals, recommendations fall back to unwatched recent items.
        self.assertEqual(len(self.engine.recommended_for_you(limit=20)), len(self.movies))
        self.state.toggle_favorite("m1")
        self.state.toggle_watchlist("m3")
        self.state.set_thumb("m2", -1)
        self.assertEqual(self.state.thumb("m2"), -1)
        self.assertEqual(dict(self.engine.genre_preferences())["comedy"], 2.0)
        recs = [m.movie_id for m in self.engine.recommended_for_you(limit=20)]
        self.assertNotIn("m1", recs)  # already a favorite, still unwatched
        self.assertNotIn("m2", recs)  # explicit thumbs down
        self.assertNotIn("m3", recs)  # already on the watchlist
        self.assertIn("e3", recs)     # remaining unwatched item with a positive signal
        # Thumbs down excludes the only similar candidate; clearing it restores it.
        self.assertEqual(self.engine.similar_movies("m1"), [])
        self.state.set_thumb("m2", 0)
        self.assertEqual(self.engine.similar_movies("m1")[0].movie_id, "m2")
        self.state.set_thumb("m2", -1)
        self.assertNotIn("m2", [m.movie_id for m in self.engine.similar_movies("m1")])
        # Persisted explicit state survives a reload.
        reloaded = CinemaState(self.tmp.name)
        self.assertTrue(reloaded.is_favorite("m1"))
        self.assertTrue(reloaded.is_watchlisted("m3"))
        self.assertEqual(reloaded.thumb("m2"), -1)

    def test_because_you_watched_followed_series_next_unwatched_and_new_seasons(self) -> None:
        self.state.record_progress("m1", 50.0, 100.0, finished=False)
        sections = self.engine.because_you_watched()
        self.assertTrue(sections)
        self.assertIn("Action One", sections[0]["title"])
        self.assertIn("m2", [m.movie_id for m in sections[0]["items"]])

        self.state.toggle_followed("e1")
        self.assertTrue(self.state.is_followed("e1"))
        nxt = self.engine.next_unwatched_episode("Space Show")
        self.assertEqual(nxt.movie_id, "e1")  # numeric order, not alphabetical
        self.state.record_progress("e1", 100.0, 100.0, finished=True)
        self.assertEqual(self.engine.next_unwatched_episode("Space Show").movie_id, "e2")
        self.state.record_progress("e2", 100.0, 100.0, finished=True)
        self.state.record_progress("e10", 100.0, 100.0, finished=True)
        self.assertEqual(self.engine.next_unwatched_episode("Space Show").movie_id, "e3")
        followed = self.engine.followed_series()
        self.assertEqual(followed[0]["series"], "Space Show")
        self.assertEqual(followed[0]["next_episode"].movie_id, "e3")
        self.assertEqual(self.engine.new_seasons()[0].movie_id, "e3")

    def test_watchlist_recently_added_new_episodes_and_honest_empty_signals(self) -> None:
        self.state.toggle_watchlist("m3")
        self.assertEqual([m.movie_id for m in self.engine.watchlist()], ["m3"])
        self.assertEqual([m.movie_id for m in self.engine.recently_added(limit=2)], ["e3", "e2"])
        new_eps = [m.movie_id for m in self.engine.new_episodes(limit=3)]
        self.assertEqual(new_eps[0], "e3")
        self.assertEqual(self.engine.similar_movies("missing"), [])
        data = self.engine.section_data()
        for key in ("recommended_for_you", "because_you_watched", "recommended_tv", "followed_series",
                    "next_unwatched", "new_seasons", "new_episodes", "watchlist", "recently_added", "genre_preferences"):
            self.assertIn(key, data)
        self.assertTrue(set(SECTION_KEYS).issuperset({"recommended_for_you", "because_you_watched", "new_episodes", "watchlist", "recently_added"}))


class DiscoverScreenTests(unittest.TestCase):
    def test_screen_sections_spotlight_actions_and_render(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state = CinemaState(tmp)
            state.toggle_watchlist("m1")
            service = FakeService([movie("m1", "Action One"), movie("m2", "Action Two")], state)
            engine = DiscoverEngine(service, None)
            queue = AcquisitionQueue(
                os.path.join(tmp, "queue.json"), sources=[],
                staging_dir=os.path.join(tmp, "staging"),
            )
            screen = DiscoverScreen(engine, queue)
            frame = Frame(80, 30, False)
            screen.render(frame)
            text = frame.to_text()
            self.assertIn("MATTFLIX DISCOVER", text)
            self.assertIn("RECOMMENDED FOR YOU", text)
            for style in frame.styles:
                self.assertNotEqual(style_background(style), curses.COLOR_BLUE)
            # Cycles through every Discover section with Spotlight only.
            seen = {screen.section}
            for _ in range(len(SECTION_KEYS) + 1):
                action = screen.handle_spotlight("next")
                for _ in range(max(1, len(screen.items))):
                    if action and action.get("action") == "detail":
                        break
                    action = screen.handle_spotlight("next")
                seen.add(screen.section)
            self.assertEqual(seen, set(range(len(SECTION_KEYS))))
            # Jump to Watchlist; selecting opens detail, P plays.
            screen.set_section(SECTION_KEYS.index("watchlist"))
            self.assertEqual(screen.handle_spotlight("pointer_single"), {"action": "detail", "movie_id": "m1"})
            self.assertEqual(screen.handle_key(ord("p")), {"action": "play", "movie_id": "m1"})
            self.assertEqual(screen.handle_key(ord("w")), {"action": "watchlist", "movie_id": "m1"})
            self.assertEqual(screen.handle_key(ord("f")), {"action": "favorite", "movie_id": "m1"})
            self.assertEqual(screen.handle_key(ord("t")), {"action": "thumb_up", "movie_id": "m1"})
            self.assertEqual(screen.handle_key(ord("d")), {"action": "thumb_down", "movie_id": "m1"})
            self.assertEqual(screen.handle_key(ord("g")), {"action": "follow", "movie_id": "m1"})
            self.assertEqual(screen.handle_spotlight("pointer_double"), {"action": "close"})
            screen.set_section(SECTION_KEYS.index("download_manager"))
            frame = Frame(80, 30, True)
            screen.render(frame)
            self.assertIn("DOWNLOAD MANAGER", frame.to_text())

    def test_download_manager_approval_via_enter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            inbox = os.path.join(tmp, "inbox")
            os.makedirs(inbox)
            with open(os.path.join(inbox, "approved.mp4"), "wb") as handle:
                handle.write(b"authorized-test-media")
            queue = AcquisitionQueue(
                os.path.join(tmp, "queue.json"),
                sources=[{"id": "owner-inbox", "inbox_dir": inbox}],
                staging_dir=os.path.join(tmp, "staging"),
            )
            task = queue.add_task("Approved Movie", "owner-inbox", "approved.mp4")
            engine = DiscoverEngine(FakeService([], CinemaState(os.path.join(tmp, "state"))), None)
            screen = DiscoverScreen(engine, queue, catalog_library_dir=os.path.join(tmp, "library"))
            screen.set_section(SECTION_KEYS.index("download_manager"))
            self.assertEqual(screen.items[0]["status"], "awaiting_approval")
            self.assertEqual(screen.handle_spotlight("pointer_single"), {"action": "approve", "task_id": task.task_id})
            self.assertEqual(queue.approve(task.task_id), True)
            screen.refresh()
            self.assertEqual(screen.handle_spotlight("pointer_single"), {"action": "process", "task_id": task.task_id})
            self.assertEqual(screen.handle_key(ord("x")), {"action": "cancel", "task_id": task.task_id})


class AcquisitionQueueTests(unittest.TestCase):
    def _make_queue(self, tmp, **kwargs):
        inbox = os.path.join(tmp, "inbox")
        staging = os.path.join(tmp, "staging")
        library = os.path.join(tmp, "library")
        os.makedirs(inbox, exist_ok=True)
        os.makedirs(library, exist_ok=True)
        sources = [{"id": "owner-inbox", "inbox_dir": inbox}]
        queue = AcquisitionQueue(
            os.path.join(tmp, "queue.json"), sources=sources, staging_dir=staging, **kwargs,
        )
        return queue, inbox, staging, library

    def test_manual_approval_import_validation_duplicate_and_no_overwrite(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            queue, inbox, staging, library = self._make_queue(tmp, max_storage_bytes=10_000_000)
            src = os.path.join(inbox, "new_movie.mp4")
            payload = b"x" * 4096
            with open(src, "wb") as handle:
                handle.write(payload)
            with self.assertRaises(ValueError):
                queue.add_task("Bad Source", "provider-api", "new_movie.mp4")
            with self.assertRaises(ValueError):
                queue.add_task("Part File", "owner-inbox", "new_movie.mp4.part")
            task = queue.add_task("New Movie", "owner-inbox", "new_movie.mp4")
            self.assertEqual(task.status, "awaiting_approval")
            # Manual approval is required.
            self.assertEqual(queue.process(task.task_id, library_dir=library), "awaiting_approval")
            self.assertFalse(os.path.exists(os.path.join(library, "new_movie.mp4")))
            self.assertTrue(queue.approve(task.task_id))
            refreshed = []
            looked_up = []
            # No credentials or server paths leak into the public snapshot.
            public = queue.snapshot()[0]
            serialized = json.dumps(public).lower()
            self.assertNotIn("/tmp", serialized)
            self.assertNotIn("inbox_dir", serialized)
            status = queue.process(
                task.task_id, library_dir=library,
                catalog_refresh=lambda path: refreshed.append(path),
                metadata_lookup=lambda t, path: looked_up.append(t.task_id),
            )
            self.assertEqual(status, "imported")
            with open(os.path.join(library, "new_movie.mp4"), "rb") as handle:
                self.assertEqual(handle.read(), payload)
            self.assertEqual(refreshed, [os.path.join(library, "new_movie.mp4")])
            self.assertEqual(looked_up, [task.task_id])
            self.assertFalse(os.path.exists(os.path.join(staging, task.task_id + ".mattflix-staging")))
            self.assertTrue(os.path.isfile(src))  # source is never deleted

            # Same filename in the library is never overwritten.
            dest = os.path.join(library, "new_movie.mp4")
            with open(dest, "wb") as handle:
                handle.write(b"existing-library-content")
            task2 = queue.add_task("New Movie", "owner-inbox", "new_movie.mp4")
            queue.approve(task2.task_id)
            self.assertEqual(queue.process(task2.task_id, library_dir=library), "duplicate")
            with open(dest, "rb") as handle:
                self.assertEqual(handle.read(), b"existing-library-content")

            # Same bytes under another name are detected as duplicates.
            copy_name = os.path.join(inbox, "copy.mp4")
            with open(copy_name, "wb") as handle:
                handle.write(payload)
            task3 = queue.add_task("Copy Movie", "owner-inbox", "copy.mp4")
            queue.approve(task3.task_id)
            self.assertEqual(queue.process(task3.task_id, library_dir=library), "duplicate")
            self.assertFalse(os.path.exists(os.path.join(library, "copy.mp4")))

            # Overnight schedule refuses daytime execution.
            overnight_src = os.path.join(inbox, "overnight.mp4")
            with open(overnight_src, "wb") as handle:
                handle.write(b"overnight-media")
            task4 = queue.add_task("Overnight", "owner-inbox", "overnight.mp4", schedule="overnight")
            queue.approve(task4.task_id)
            self.assertEqual(queue.process(task4.task_id, library_dir=library, now_hour=12), "approved")
            self.assertEqual(queue.get(task4.task_id).error, "QUEUED FOR OVERNIGHT WINDOW")
            self.assertEqual(queue.process(task4.task_id, library_dir=library, now_hour=1), "imported")

    def test_limits_pause_cancel_and_persistence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            queue, inbox, staging, library = self._make_queue(tmp, max_storage_bytes=100)
            src = os.path.join(inbox, "big.mp4")
            with open(src, "wb") as handle:
                handle.write(b"z" * 500)
            task = queue.add_task("Big", "owner-inbox", "big.mp4")
            queue.approve(task.task_id)
            self.assertEqual(queue.process(task.task_id, library_dir=library, library_bytes=0), "failed")
            self.assertEqual(queue.get(task.task_id).error, "STORAGE LIMIT REACHED")
            self.assertEqual(os.listdir(library), [])

            task2 = queue.add_task("Doomed", "owner-inbox", "big.mp4")
            self.assertTrue(queue.cancel(task2.task_id))
            self.assertEqual(queue.get(task2.task_id).status, "cancelled")
            task3 = queue.add_task("Paused", "owner-inbox", "big.mp4", max_bytes=100)
            queue.approve(task3.task_id)
            self.assertEqual(queue.process(task3.task_id, library_dir=library), "failed")
            self.assertEqual(queue.get(task3.task_id).error, "EXCEEDS TASK SIZE LIMIT")
            # Queue state reloads from private JSON.
            reloaded = AcquisitionQueue(queue.queue_path, sources=[{"id": "owner-inbox", "inbox_dir": inbox}], staging_dir=staging)
            self.assertEqual(len(reloaded.tasks), 3)
            self.assertEqual(reloaded.get(task2.task_id).status, "cancelled")

    def test_pause_resume_and_staging_cleanup(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            queue, inbox, staging, library = self._make_queue(tmp)
            src = os.path.join(inbox, "chunks.mp4")
            with open(src, "wb") as handle:
                handle.write(b"a" * 5000)
            task = queue.add_task("Chunks", "owner-inbox", "chunks.mp4")
            queue.approve(task.task_id)
            orig_save = queue.save
            calls = {"n": 0}

            def save_and_pause():
                calls["n"] += 1
                if calls["n"] == 2:
                    queue.pause(task.task_id)
                return orig_save()

            queue.save = save_and_pause
            status = queue.process(task.task_id, library_dir=library, chunk_bytes=1024)
            self.assertEqual(status, "paused")
            self.assertEqual(os.listdir(library), [])
            self.assertTrue(queue.resume(task.task_id))
            queue.save = orig_save
            self.assertEqual(queue.process(task.task_id, library_dir=library, chunk_bytes=1024), "imported")
            self.assertEqual(os.listdir(library), ["chunks.mp4"])


class DiscoverIntegrationTests(unittest.TestCase):
    def test_home_has_discover_and_opens_spotlight_navigable_screen(self) -> None:
        self.assertIn("discover", {item["key"] for item in home.HOME_APPS})
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "sources.json"), "w", encoding="utf-8") as handle:
                json.dump({"sources": []}, handle)
            with mock.patch.dict(os.environ, {"CATFLIX_ACQUISITION_SOURCES": os.path.join(tmp, "sources.json"),
                                              "CATFLIX_ACQUISITION_DIR": os.path.join(tmp, "acq")}):
                app = catflix.MattFlixApp(
                    HeadlessRenderer(80, 30), FakeScreen(80, 30), cat_mode=False, mode="single",
                    start_channel="mice", duration_seconds=None, fps=12, seed=2,
                    settings_store=AppSettingsStore(os.path.join(tmp, "settings.json")),
                )
                state = CinemaState(tmp)
                state.toggle_watchlist("m1")
                app.cinema_service = FakeService([movie("m1", "Action One")], state)
                app.open_home()
                app.home_selected = next(i for i, item in enumerate(home.HOME_APPS) if item["key"] == "discover")
                app.handle_key(10)
                self.assertIsNotNone(app.discover_screen)
                frame = app.renderer.frame
                frame.clear()
                app.render(frame)
                self.assertIn("MATTFLIX DISCOVER", frame.to_text())
                # Spotlight reaches Watchlist by moving through sections.
                for _ in range(len(SECTION_KEYS) + 1):
                    if app.discover_screen.section == SECTION_KEYS.index("watchlist"):
                        break
                    for _ in range(max(1, len(app.discover_screen.items))):
                        app._handle_spotlight_action(SimpleNamespace(kind="next"))
                        if app.discover_screen is None:
                            break
                    if app.discover_screen is None:
                        break
                self.assertIsNotNone(app.discover_screen)
                self.assertEqual(app.discover_screen.section, SECTION_KEYS.index("watchlist"))
                app._handle_discover_action({"action": "watchlist", "movie_id": "m1"})
                self.assertFalse(state.is_watchlisted("m1"))
                app._handle_discover_action({"action": "thumb_up", "movie_id": "m1"})
                self.assertEqual(state.thumb("m1"), 1)
                app._handle_discover_action({"action": "follow", "movie_id": "m1"})
                app._handle_discover_action({"action": "close"})
                self.assertIsNone(app.discover_screen)

    def test_proposed_worker_is_documented_but_not_installed(self) -> None:
        unit = os.path.join(ROOT, "deploy", "mattflix-discover-worker.service.example")
        self.assertTrue(os.path.isfile(unit))
        with open(unit, encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn("PROPOSED ONLY - NOT INSTALLED OR ENABLED", text)
        self.assertIn("CPUQuota=20%", text)
        self.assertIn("MemoryMax=512M", text)
        self.assertIn("IPAddressDeny=any", text)
        self.assertIn("ReadOnlyPaths=", text)
        self.assertIn("NoNewPrivileges=yes", text)


if __name__ == "__main__":
    unittest.main()

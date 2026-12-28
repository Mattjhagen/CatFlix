"""Milestone 4 tests: private incremental movie/TV media catalog.

All folders, filenames and metadata are anonymized synthetic fixtures.  No
R510 access, real library paths or copyrighted media are used.
"""

from __future__ import annotations

import os
import stat
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import catflix
import cinema
import cinema_browser
import playback
from engine import Frame, HeadlessRenderer
from tests.test_cli import FakeScreen
from media_catalog import (
    MediaCatalog,
    is_ignored_part,
    low_priority_command,
    parse_episode_filename,
    parse_media_path,
    parse_movie_filename,
)


def build_fixture_library(base: str) -> str:
    """Create an anonymized library that mirrors the approved R510 layout."""
    root = os.path.join(base, "MBDownload")
    paths = [
        # Movies outside series folders.
        "Alpha Signal (2021).mkv",
        "Beta Harbor (2019) 1080p BluRay x264.mkv",
        "Gamma Short.mp4",
        # TV shows organized by seasons, one filename without episode marker.
        "Delta Show (2020)/Season 01/Delta.Show.S01E02.Harbor.mkv",
        "Delta Show (2020)/Season 01/Delta.Show.S01E01.Pilot.mkv",
        "Delta Show (2020)/Season 02/02 - The Return.mkv",
        "Delta Show (2020)/Season 02/Delta Show 2x01 - New Dawn.mkv",
        # Backup/migration and garbage must not be indexed as movies.
        "Migration Backups/Old Movie (2010).mkv",
        "MBDownload.migration/Echo Backup (2012).mkv",
        "_Backup/Other Copy.mp4",
        ".Trash/Alpha Signal (2021).mkv",
        "Duplicate Copies/Alpha Signal (2021).mkv",
        # Incomplete downloads.
        "Pending Feature (2024).mp4.part",
        "Zero Byte Movie (2023).mp4",
    ]
    for rel in paths:
        target = Path(root, rel)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"" if rel.startswith("Zero Byte") else b"synthetic media bytes")
    Path(root, "Alpha Signal (2021).en.srt").write_text(
        "1\n00:00:01,000 --> 00:00:02,000\nSynthetic\n", encoding="utf-8",
    )
    return root


class MediaCatalogParsingTests(unittest.TestCase):
    def test_parsing_rules_derive_movies_and_series_from_folders(self) -> None:
        title, year = parse_movie_filename("Beta Harbor (2019) 1080p BluRay x264-DEMO.mkv")
        self.assertEqual(title, "Beta Harbor")
        self.assertEqual(year, 2019)
        title2, year2 = parse_movie_filename("Alpha_Signal_2021.mkv")
        self.assertEqual((title2, year2), ("Alpha Signal", 2021))
        self.assertEqual(parse_episode_filename("Delta.Show.S01E02.Harbor.mkv"), ("Delta Show", 1, 2, "Harbor"))
        self.assertEqual(parse_episode_filename("Delta Show 2x01 - New Dawn.mkv"), ("Delta Show", 2, 1, "New Dawn"))
        # Folder structure: show folder + season folder + filename.
        episode = parse_media_path("Delta Show (2020)/Season 01/Delta.Show.S01E01.Pilot.mkv", size=10)
        self.assertEqual(
            (episode["kind"], episode["series"], episode["season"], episode["episode"], episode["episode_title"]),
            ("episode", "Delta Show", 1, 1, "Pilot"),
        )
        # Bare-number fallback inside a season folder.
        bare = parse_media_path("Delta Show (2020)/Season 02/02 - The Return.mkv", size=10)
        self.assertEqual((bare["kind"], bare["series"], bare["season"], bare["episode"]), ("episode", "Delta Show", 2, 2))
        # Movies outside series folders.
        movie = parse_media_path("Alpha Signal (2021).mkv", size=10)
        self.assertEqual((movie["kind"], movie["title"], movie["year"]), ("movie", "Alpha Signal", 2021))
        # Indexing must not assume every file is a movie.
        self.assertNotEqual(movie["kind"], episode["kind"])
        clip = parse_media_path("Gamma Trailer (2020).mp4", size=10, duration=90.0, metadata_known=True)
        self.assertEqual(clip["kind"], "clip")
        partial = parse_media_path("Pending Feature (2024).mp4.part", size=10)
        self.assertEqual((partial["kind"], partial["status"]), ("incomplete", "incomplete"))
        zero = parse_media_path("Zero Byte Movie (2023).mp4", size=0)
        self.assertEqual((zero["kind"], zero["status"]), ("incomplete", "incomplete"))

    def test_backup_and_migration_paths_are_ignored(self) -> None:
        for name in ("Migration Backups", "MBDownload.migration", "_Backup", ".Trash", "@eaDir", "$RECYCLE.BIN"):
            self.assertTrue(is_ignored_part(name, is_dir=True), name)
        for name in ("Echo Backup.mkv", "Movie (2020).bak", "Old File_old.mkv"):
            self.assertTrue(is_ignored_part(name, is_dir=False), name)
        for name in ("Alpha Signal (2021).mkv", "Delta Show", "Season 01", "Oldboy (2003).mkv"):
            self.assertFalse(is_ignored_part(name, is_dir=False), name)

    def test_low_priority_command_uses_nice_when_available(self) -> None:
        cmd = low_priority_command(["ffprobe", "file.mkv"])
        if cmd[0] != "ffprobe":
            self.assertEqual(cmd[:3], [cmd[0], "-n", "10"])
        self.assertEqual(cmd[-2:], ["ffprobe", "file.mkv"])


class MediaCatalogScanTests(unittest.TestCase):
    def make_catalog(self, td: str, **kwargs) -> MediaCatalog:
        return MediaCatalog(state_dir=os.path.join(td, "state"), env={}, **kwargs)

    def test_fixture_scan_skips_backups_and_indexes_movies_series_episodes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = build_fixture_library(td)
            catalog = self.make_catalog(td)
            probes = []

            def probe(path: str):
                probes.append(os.path.basename(path))
                return {
                    "duration": 90.0 if "Gamma Short" in path else 1800.0,
                    "video": {"codec_name": "h264", "width": 1920, "height": 1080},
                    "audio_tracks": ["aac"],
                }

            result = catalog.scan_local(root, probe_fn=probe)
            self.assertEqual(result["status"], "CATALOG READY")
            self.assertGreaterEqual(result["ignored"], 4)
            # Backup/migration files were not probed or indexed.
            self.assertNotIn("Old Movie (2010).mkv", probes)
            self.assertNotIn("Echo Backup (2012).mkv", probes)
            all_items = catalog.all_media("local")
            rels = {item.relative_path for item in all_items}
            self.assertIn("Alpha Signal (2021).mkv", rels)
            self.assertIn("Beta Harbor (2019) 1080p BluRay x264.mkv", rels)
            self.assertFalse(any("Backup" in rel or "migration" in rel for rel in rels))
            # Series/seasons/episodes ordered by season and episode, not path.
            series = catalog.series_list("local")
            self.assertEqual([(s.title, s.season_count, s.episode_count) for s in series], [("Delta Show", 2, 4)])
            seasons = catalog.seasons("Delta Show", "local")
            self.assertEqual([(s.season, s.episode_count) for s in seasons], [(1, 2), (2, 2)])
            s1 = catalog.episodes("Delta Show", 1, "local")
            self.assertEqual([e.episode for e in s1], [1, 2])
            self.assertEqual(s1[0].episode_title, "Pilot")
            s2 = catalog.episodes("Delta Show", 2, "local")
            self.assertEqual([e.episode for e in s2], [1, 2])
            self.assertEqual(s2[0].episode_title, "New Dawn")
            # Movies exclude episodes and incomplete files.
            movie_titles = sorted(m.title for m in catalog.movies("local"))
            self.assertEqual(movie_titles, ["Alpha Signal", "Beta Harbor"])
            # Continue watching / favorites / recently watched.
            alpha = next(m for m in catalog.movies("local") if m.title == "Alpha Signal")
            episode = s1[1]
            catalog.record_progress(alpha.movie_id, 300.0, 5400.0)
            catalog.record_progress(episode.movie_id, 120.0, 1800.0)
            self.assertEqual([m.movie_id for m in catalog.continue_watching("local")], [episode.movie_id, alpha.movie_id])
            self.assertEqual([m.movie_id for m in catalog.recently_watched("local")], [episode.movie_id, alpha.movie_id])
            self.assertTrue(catalog.toggle_favorite(alpha.movie_id))
            self.assertEqual([m.movie_id for m in catalog.favorites("local")], [alpha.movie_id])
            # Finished items leave Continue Watching but stay in Recently Watched.
            catalog.record_progress(alpha.movie_id, 5400.0, 5400.0, finished=True)
            self.assertEqual([m.movie_id for m in catalog.continue_watching("local")], [episode.movie_id])
            self.assertIn(alpha.movie_id, [m.movie_id for m in catalog.recently_watched("local")])
            # Autoplay next episode ordering, including season rollover.
            self.assertEqual(catalog.next_episode("Delta Show", 1, 1, "local").episode, 2)
            self.assertEqual(catalog.next_episode("Delta Show", 1, 2, "local").season, 2)
            self.assertEqual(catalog.next_episode("Delta Show", 2, 1, "local").episode, 2)
            self.assertIsNone(catalog.next_episode("Delta Show", 2, 2, "local"))
            # Search by title, series, episode title.
            self.assertEqual([m.title for m in catalog.search("harbor", "local")], ["Beta Harbor", "Delta Show S01E02 Harbor"])
            # Genres are queryable once supplied.
            catalog.update_genres(alpha.movie_id, ["sci-fi", "drama"], "local")
            self.assertEqual(catalog.genres("local"), ["drama", "sci-fi"])
            self.assertEqual([m.movie_id for m in catalog.by_genre("sci-fi", "local")], [alpha.movie_id])
            # Duplicate detection: same file size + title flagged; canonical retained.
            self.assertEqual(len(catalog.duplicates("local")), 1)
            dup = catalog.duplicates("local")[0]
            self.assertEqual(dup.canonical.relative_path, "Alpha Signal (2021).mkv")
            self.assertEqual(len(dup.duplicates), 1)
            self.assertEqual(dup.duplicates[0].relative_path, "Duplicate Copies/Alpha Signal (2021).mkv")
            # Recently added orders by mtime.
            added = catalog.recently_added(3, "local")
            self.assertEqual(len(added), 3)
            # Missing and incomplete detection.
            issues = catalog.missing_or_incomplete("local")
            self.assertEqual({m.relative_path for m in issues["incomplete"]}, {
                "Pending Feature (2024).mp4.part", "Zero Byte Movie (2023).mp4",
            })
            self.assertEqual(issues["missing"], [])
            # Private permissions and path redaction.
            db_path = os.path.join(td, "state", "library.sqlite3")
            self.assertEqual(stat.S_IMODE(os.stat(db_path).st_mode) & 0o077, 0)
            self.assertEqual(stat.S_IMODE(os.stat(os.path.join(td, "state")).st_mode) & 0o077, 0)
            self.assertNotIn("Alpha Signal (2021).mkv", repr(alpha))
            catalog.close()

    def test_incremental_rescan_reuses_cache_and_marks_missing(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = build_fixture_library(td)
            catalog = self.make_catalog(td)
            calls = []

            def probe(path: str):
                calls.append(os.path.basename(path))
                return {"duration": 1800.0, "video": {"codec_name": "h264"}}

            first = catalog.scan_local(root, probe_fn=probe)
            self.assertGreater(first["probes"], 0)
            first_calls = len(calls)
            # Unchanged rescan must not probe again.
            second = catalog.scan_local(root, probe_fn=probe)
            self.assertEqual(second["probes"], 0)
            self.assertEqual(second["media"], first["media"])
            self.assertGreaterEqual(second["reused"], second["media"] - 2)
            self.assertEqual(len(calls), first_calls)
            # Changed file is reprobed once; removed file becomes missing.
            changed = Path(root, "Alpha Signal (2021).mkv")
            changed.write_bytes(b"changed synthetic bytes")
            os.remove(Path(root, "Beta Harbor (2019) 1080p BluRay x264.mkv"))
            third = catalog.scan_local(root, probe_fn=probe)
            self.assertEqual(third["probes"], 1)
            self.assertEqual(calls[-1], "Alpha Signal (2021).mkv")
            missing = catalog.missing_or_incomplete("local")["missing"]
            self.assertEqual([m.relative_path for m in missing], ["Beta Harbor (2019) 1080p BluRay x264.mkv"])
            # Missing file returns when it reappears.
            Path(root, "Beta Harbor (2019) 1080p BluRay x264.mkv").write_bytes(b"synthetic media bytes")
            fourth = catalog.scan_local(root, probe_fn=probe)
            self.assertGreaterEqual(fourth["probes"], 1)
            self.assertEqual(catalog.missing_or_incomplete("local")["missing"], [])
            catalog.close()

    def test_bounded_concurrency_and_read_only_original_files(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = build_fixture_library(td)
            catalog = self.make_catalog(td, max_workers=2)
            self.assertEqual(catalog.max_workers, 2)
            self.assertLessEqual(catalog.max_workers, 4)
            active = 0
            peak = 0
            lock = threading.Lock()

            def probe(path: str):
                nonlocal active, peak
                with lock:
                    active += 1
                    peak = max(peak, active)
                time.sleep(0.03)
                with lock:
                    active -= 1
                return {"duration": 1800.0, "video": {"codec_name": "h264"}}

            before = {}
            for dirpath, _dirs, files in os.walk(root):
                for name in files:
                    full = os.path.join(dirpath, name)
                    st = os.stat(full)
                    before[full] = (st.st_size, st.st_mtime_ns, Path(full).read_bytes())
            catalog.scan_local(root, probe_fn=probe)
            self.assertLessEqual(peak, 2)
            self.assertGreaterEqual(peak, 1)
            after = {}
            for dirpath, _dirs, files in os.walk(root):
                for name in files:
                    full = os.path.join(dirpath, name)
                    st = os.stat(full)
                    after[full] = (st.st_size, st.st_mtime_ns, Path(full).read_bytes())
            self.assertEqual(before, after)
            catalog.close()

    def test_sync_entries_maps_existing_cinema_entries_without_probe(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = build_fixture_library(td)
            entries = []
            for dirpath, _dirs, names in os.walk(root):
                for name in names:
                    if name.endswith((".mkv", ".mp4")):
                        full = os.path.join(dirpath, name)
                        rel = os.path.relpath(full, root).replace("\\", "/")
                        st = os.stat(full)
                        spec = parse_media_path(rel, size=st.st_size)
                        entries.append(cinema.MovieEntry(
                            movie_id="mv-test", title=spec["title"], path=full, source="local",
                            extension=os.path.splitext(name)[1], duration=1800.0, size=st.st_size,
                            mtime=st.st_mtime, metadata_known=True, media_kind=spec["kind"],
                            series=spec["series"], season=spec["season"], episode=spec["episode"],
                            genres=("drama",),
                        ))
            catalog = self.make_catalog(td)
            result = catalog.sync_entries(entries, root=root, mode="local")
            self.assertGreater(result["media"], 0)
            self.assertEqual([s.title for s in catalog.series_list("local")], ["Delta Show"])
            self.assertEqual([m.title for m in catalog.movies("local")][:1], ["Alpha Signal"])
            self.assertEqual(catalog.genres("local"), ["drama"])
            # Missing/incomplete from existing entries: partial file not present.
            catalog.close()


class MediaCatalogServiceIntegrationTests(unittest.TestCase):
    def local_service(self, td: str) -> cinema.CinemaService:
        root = build_fixture_library(td)
        lib = cinema.CinemaLibrary(
            env={}, state_dir=os.path.join(td, "state"), cache_dir=os.path.join(td, "cache"),
            local_dir=root, synthetic=False,
            probe_fn=lambda path: {
                "duration": 1800.0 if "Gamma Short" not in path else 60.0,
                "video": {"codec_name": "h264"},
            },
        )
        service = cinema.CinemaService(lib)
        service.refresh_catalog()
        return service

    def test_service_catalog_series_sections_and_autoplay_order(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = self.local_service(td)
            movies = service.movies()
            episodes = [m for m in movies if m.media_kind == "episode"]
            self.assertEqual(len(episodes), 4)
            ordered = service.section_movies("series")
            self.assertEqual(
                [(m.series, m.season, m.episode) for m in ordered],
                [("Delta Show", 1, 1), ("Delta Show", 1, 2), ("Delta Show", 2, 1), ("Delta Show", 2, 2)],
            )
            e1 = ordered[0]
            next_ep = service.next_episode(e1)
            self.assertIsNotNone(next_ep)
            self.assertEqual((next_ep.season, next_ep.episode), (1, 2))
            self.assertEqual(service.next_episode(ordered[-1]), None)
            # Catalog synced with the same private library; duplicates detected.
            self.assertEqual(len(service.catalog_duplicates()), 1)
            self.assertEqual([s.title for s in service.catalog_series()], ["Delta Show"])
            self.assertEqual([s.season for s in service.catalog_seasons("Delta Show")], [1, 2])
            self.assertEqual([e.episode for e in service.catalog_episodes("Delta Show", 2)], [1, 2])
            issues = service.catalog_issues()
            self.assertGreaterEqual(len(issues["incomplete"]), 1)
            self.assertTrue(any("Zero Byte" in m.relative_path for m in issues["incomplete"]))
            # Movie entries are canonical only in the catalog.
            titles = sorted(m.title for m in service.catalog_movies())
            self.assertEqual(titles, ["Alpha Signal", "Beta Harbor"])
            # Recently Added orders by modification time descending.
            added = service.section_movies("added")
            self.assertTrue(added)
            self.assertEqual(added[0].mtime, max(m.mtime for m in service.movies()))
            # Genre browsing uses genres attached to movies.
            alpha = next(m for m in service.movies() if m.title.startswith("Alpha Signal") and m.media_kind == "movie")
            service.media_catalog.update_genres(alpha.movie_id, ["drama"], "local")
            self.assertIn("drama", service.available_genres())
            service.set_genre_filter("drama")
            self.assertIn(alpha.movie_id, [m.movie_id for m in service.section_movies("genres")])
            # Private watch state mirrors to the catalog for continue watching/favorites.
            service.record_progress(e1, 90.0, persist=True)
            self.assertTrue(service.toggle_favorite(e1))
            self.assertTrue(service.media_catalog.is_favorite(e1.movie_id))
            self.assertIn(e1.movie_id, [m.movie_id for m in service.media_catalog.continue_watching("local")])
            self.assertIn(e1.movie_id, [m.movie_id for m in service.media_catalog.favorites("local")])
            service.media_catalog.close()

    def test_browser_new_sections_details_action_and_spotlight(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = self.local_service(td)
            browser = cinema_browser.CinemaBrowser(service)
            browser.open()
            # Existing key mapping is preserved; new sections use 6-8 and Tab.
            browser.handle_key(ord("7"))
            self.assertEqual(browser.section, "series")
            self.assertEqual(len(browser.items()), 4)
            self.assertEqual(browser.items()[0].episode, 1)
            action = browser.handle_key(ord("d"))
            self.assertEqual(action["action"], "details")
            self.assertEqual(action["movie_id"], browser.selected_movie().movie_id)
            browser.handle_key(ord("6"))
            self.assertEqual(browser.section, "added")
            browser.handle_key(ord("g"))
            self.assertEqual(browser.section, "genres")
            browser.handle_key(ord("g"))
            self.assertEqual(browser.section, "genres")
            frame = Frame(80, 30)
            browser.render(frame)
            text = frame.to_text()
            self.assertIn("TV", text)
            self.assertIn("DETAILS", text)
            # Render every new section at 80x30 and 40x12 without crashing.
            for key in ("6", "7", "8"):
                browser.handle_key(ord(key))
                for w, h in ((80, 30), (40, 12)):
                    frame = Frame(w, h)
                    browser.render(frame)
            browser.close()

    def test_external_playback_autoplays_next_episode(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = self.local_service(td)
            ordered = service.section_movies("series")
            first, second = ordered[0], ordered[1]
            screen = FakeScreen(80, 30)
            renderer = HeadlessRenderer(80, 30)
            app = catflix.MattFlixApp(
                renderer, screen, cat_mode=False, mode="single", start_channel="mice",
                duration_seconds=None, fps=12, seed=2, cinema_service=service,
            )
            app.playback_mode = "vlc"
            calls = []

            def fake_run(media, mode):
                calls.append(media.movie_id)
                if len(calls) == 1:
                    return playback.PlaybackResult("completed", mode, position=media.duration, finished=True)
                return playback.PlaybackResult("stopped", mode, position=5.0)

            available = playback.PlayerAvailability("vlc", True, executable="/bin/true")
            with mock.patch("catflix.detect_player", return_value=available), mock.patch.object(
                app, "_run_graphical_playback", side_effect=fake_run,
            ):
                ok = app._play_cinema_movie(first.movie_id, from_beginning=True)
                self.assertTrue(app.up_next.visible)
                app._handle_up_next_action("play")
            self.assertTrue(ok)
            self.assertEqual(calls, [first.movie_id, second.movie_id])


if __name__ == "__main__":
    unittest.main()

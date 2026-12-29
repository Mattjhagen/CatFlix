"""Phase 2 tests: filename normalization, confidence matching and bulk review."""

from __future__ import annotations

import curses
import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import catflix
import media_catalog
import metadata
import metadata_matching
from engine import Frame, HeadlessRenderer
from metadata_review import MetadataReviewScreen, MetadataReviewService
from tests.test_cli import FakeScreen
from tests.test_metadata import FakeTmdbTransport, meta_service


class OriginalTitleTransport(FakeTmdbTransport):
    def __call__(self, url: str, headers, timeout):
        self.calls.append((url, dict(headers)))
        if url.startswith("https://image.tmdb.org/"):
            return self.image_bytes
        parsed = urlparse(url)
        path = parsed.path
        query = parse_qs(parsed.query)
        if path.endswith("/search/movie"):
            return {"results": [{
                "id": 501, "title": "Different Local Title", "original_title": "El Film Original",
                "release_date": "2022-03-04", "overview": "Alternate title fixture.",
                "poster_path": "/alt.png",
            }]}
        if path.endswith("/movie/501"):
            return {
                "id": 501, "title": "Different Local Title", "original_title": "El Film Original",
                "overview": "Alternate title fixture.", "release_date": "2022-03-04",
                "runtime": 101, "vote_average": 7.2, "genres": [{"name": "Drama"}],
                "credits": {"cast": [], "crew": []}, "videos": {"results": []},
            }
        return super().__call__(url, headers, timeout)


def movie_entry(movie_id: str, title: str, path: str, **extra):
    values = dict(
        movie_id=movie_id, title=title, path=path, source="local",
        media_kind="movie", series="", season=0, episode=0,
    )
    values.update(extra)
    return SimpleNamespace(**values)


class FakeCinema:
    def __init__(self, movies):
        self._movies = list(movies)
        self.genres = {}

    def movies(self):
        return list(self._movies)

    def find_movie(self, movie_id):
        return next((m for m in self._movies if getattr(m, "movie_id", "") == movie_id), None)

    def set_movie_genres(self, movie, genres):
        self.genres[movie.movie_id] = tuple(genres)


class FilenameNormalizationTests(unittest.TestCase):
    def test_release_tags_underscores_years_and_punctuation(self) -> None:
        cases = [
            ("Beta Harbor (2019) 1080p BluRay x264-DEMO.mkv", "Beta Harbor", 2019, "movie"),
            ("Alpha_Signal_2021.mkv", "Alpha Signal", 2021, "movie"),
            ("The.Movie.2020.1080p.WEB-DL.DDP5.1.H.264-GROUP.mkv", "The Movie", 2020, "movie"),
            ("Spider-Man.No.Way.Home.2021.2160p.UHD.BluRay.REMUX.HEVC.Atmos-FGT.mkv",
             "Spider-Man No Way Home", 2021, "movie"),
            ("Movie.Title.2018.720p.BluRay.x265.10bit.AAC5.1.mkv", "Movie Title", 2018, "movie"),
        ]
        for filename, title, year, kind in cases:
            parsed = metadata_matching.parse_media_filename(filename)
            self.assertEqual(parsed.title, title, filename)
            self.assertEqual(parsed.year, year, filename)
            self.assertEqual(kind, "movie")

    def test_meaningful_title_numbers_are_preserved(self) -> None:
        for filename, title, year in (
            ("Blade Runner 2049 (2017) 1080p BluRay.mkv", "Blade Runner 2049", 2017),
            ("2001 A Space Odyssey (1968).mkv", "2001 A Space Odyssey", 1968),
            ("1917.2019.1080p.BluRay.x264.mkv", "1917", 2019),
            ("Se7en.1995.1080p.BluRay.mkv", "Se7en", 1995),
        ):
            parsed = metadata_matching.parse_media_filename(filename)
            self.assertEqual(parsed.title, title, filename)
            self.assertEqual(parsed.year, year, filename)

    def test_numeric_provider_identifiers_and_alt_titles(self) -> None:
        cases = [
            ("Movie.Title.[tmdb-12345].1080p.mkv", "Movie Title", "tmdb", "12345"),
            ("Movie.Title.tt1234567.2020.mkv", "Movie Title", "imdb", "tt1234567"),
            ("Movie Title (2020) [12345].mkv", "Movie Title", "numeric", "12345"),
            ("Movie.Title.{tvdb-98765}.mkv", "Movie Title", "tvdb", "98765"),
        ]
        for filename, title, provider, value in cases:
            parsed = metadata_matching.parse_media_filename(filename)
            self.assertEqual(parsed.title, title, filename)
            self.assertIn((provider, value), parsed.provider_ids, filename)

    def test_season_episode_tags_and_episode_titles(self) -> None:
        parsed = metadata_matching.parse_media_filename("Delta.Show.S01E02.Harbor.1080p.WEB-DL.mkv")
        self.assertEqual((parsed.title, parsed.season, parsed.episode, parsed.episode_title),
                         ("Delta Show", 1, 2, "Harbor"))
        parsed = metadata_matching.parse_media_filename("Delta Show 2x01 - New Dawn.mkv")
        self.assertEqual((parsed.title, parsed.season, parsed.episode, parsed.episode_title),
                         ("Delta Show", 2, 1, "New Dawn"))
        parsed = metadata_matching.parse_media_filename("Show.Season.1.Episode.3.Pilot.720p.mkv")
        self.assertEqual((parsed.title, parsed.season, parsed.episode, parsed.episode_title),
                         ("Show", 1, 3, "Pilot"))
        # Shared catalog parser uses the same normalization.
        self.assertEqual(
            media_catalog.parse_movie_filename("Beta Harbor (2019) 1080p BluRay x264-DEMO.mkv"),
            ("Beta Harbor", 2019),
        )
        self.assertEqual(
            media_catalog.parse_episode_filename("Delta.Show.S01E02.Harbor.1080p.WEB-DL.mkv"),
            ("Delta Show", 1, 2, "Harbor"),
        )


class ConfidenceTests(unittest.TestCase):
    def test_confidence_scoring_and_original_title(self) -> None:
        exact, kind, delta = metadata_matching.title_match_confidence("The Matrix", 1999, "The Matrix", "", 1999)
        self.assertEqual(kind, "exact")
        self.assertGreaterEqual(exact, metadata_matching.AUTO_MATCH_THRESHOLD)
        self.assertEqual(delta, 0)
        wrong_year, _kind, delta = metadata_matching.title_match_confidence("The Matrix", 2020, "The Matrix", "", 1999)
        self.assertLess(wrong_year, metadata_matching.AUTO_MATCH_THRESHOLD)
        self.assertNotEqual(delta, 0)
        original, kind, _delta = metadata_matching.title_match_confidence(
            "El Film Original", 2022, "Different Local Title", "El Film Original", 2022,
        )
        self.assertEqual(kind, "original_exact")
        self.assertGreaterEqual(original, metadata_matching.AUTO_MATCH_THRESHOLD)
        fuzzy, kind, _delta = metadata_matching.title_match_confidence(
            "The Matrix Reloaded", 2003, "The Matrix", "", 2003,
        )
        self.assertEqual(kind, "fuzzy")
        self.assertLess(fuzzy, metadata_matching.AUTO_MATCH_THRESHOLD)

    def test_choose_match_never_auto_accepts_uncertain(self) -> None:
        ambiguous = metadata_matching.choose_match(
            "Fixture Film", 0,
            [
                {"title": "Fixture Film", "year": 2021},
                {"title": "Fixture Film", "year": 1999},
            ],
        )
        self.assertEqual(ambiguous["status"], "ambiguous")
        self.assertLess(ambiguous["margin"], metadata_matching.AUTO_MATCH_MARGIN)
        wrong_year = metadata_matching.choose_match(
            "Fixture Film", 2024,
            [{"title": "Fixture Film", "year": 1999}],
        )
        self.assertEqual(wrong_year["status"], "review")
        fuzzy = metadata_matching.choose_match(
            "Fixture Film Extended", 2021,
            [{"title": "Fixture Film", "year": 2021}],
        )
        self.assertEqual(fuzzy["status"], "review")
        matched = metadata_matching.choose_match(
            "Fixture Film", 2021,
            [
                {"title": "Fixture Film", "year": 2021},
                {"title": "Fixture Film", "year": 1999},
            ],
        )
        self.assertEqual(matched["status"], "matched")
        self.assertGreaterEqual(matched["confidence"], metadata_matching.AUTO_MATCH_THRESHOLD)


class MetadataLookupPhase2Tests(unittest.TestCase):
    def test_release_year_disambiguates_same_title_candidates(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            transport = FakeTmdbTransport(ambiguous=True)
            service = meta_service(td, transport)
            movie = movie_entry(
                "mv-year", "Fixture Film",
                os.path.join(td, "Fixture.Film.2021.1080p.BluRay.x264-GROUP.mkv"),
            )
            lookup = service.lookup(movie)
            self.assertEqual(lookup.status, "matched")
            self.assertEqual(lookup.record.tmdb_id, 101)
            self.assertGreaterEqual(lookup.confidence, metadata_matching.AUTO_MATCH_THRESHOLD)
            # Query used the cleaned title/year, not the raw release filename.
            search_urls = [url for url, _h in transport.calls if "/search/movie" in url]
            self.assertTrue(search_urls)
            self.assertIn("query=Fixture+Film", search_urls[0])
            self.assertIn("year=2021", search_urls[0])

    def test_ambiguous_or_low_confidence_is_not_saved(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            transport = FakeTmdbTransport(ambiguous=True)
            service = meta_service(td, transport)
            movie = movie_entry("mv-amb", "Fixture Film", os.path.join(td, "Fixture Film.mkv"))
            lookup = service.lookup(movie)
            self.assertEqual(lookup.status, "ambiguous")
            self.assertIsNone(service.match_for(movie))
            self.assertTrue(all(c.confidence > 0 for c in lookup.candidates))
            self.assertFalse(os.path.exists(service.matches_path))

    def test_original_title_matches_without_guessing(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            transport = OriginalTitleTransport()
            service = meta_service(td, transport)
            movie = movie_entry(
                "mv-orig", "El.Film.Original.2022.1080p.WEB-DL.mkv",
                os.path.join(td, "El.Film.Original.2022.1080p.WEB-DL.mkv"),
            )
            lookup = service.lookup(movie)
            self.assertEqual(lookup.status, "matched")
            self.assertEqual(lookup.record.title, "Different Local Title")
            self.assertEqual(lookup.candidates[0].original_title, "El Film Original")
            self.assertEqual(lookup.candidates[0].match_type, "original_exact")


class ProviderIdFallbackTests(unittest.TestCase):
    def test_trailing_numeric_provider_id_retry_only_when_empty(self) -> None:
        from tests.test_metadata_matching import movie_entry
        from tests.test_metadata import FakeTmdbTransport

        class ExactOnlyTransport(FakeTmdbTransport):
            def __call__(self, url, headers, timeout):
                parsed = urlparse(url)
                query = parse_qs(parsed.query)
                if parsed.path.endswith("/search/movie"):
                    if query.get("query", [""])[0] != "Fixture Film":
                        self.calls.append((url, dict(headers)))
                        return {"results": []}
                return super().__call__(url, headers, timeout)

        with tempfile.TemporaryDirectory() as td:
            transport = ExactOnlyTransport()
            service = meta_service(td, transport)
            movie = movie_entry(
                "m-provider", "Fixture Film 5806",
                os.path.join(td, "Fixture Film_5806_360p.mkv"),
            )
            lookup = service.lookup(movie)
            self.assertEqual(lookup.status, "matched")
            self.assertEqual(lookup.record.title, "Fixture Film")
            self.assertIsNotNone(service.match_for(movie))


class BulkReviewTests(unittest.TestCase):
    def make_review(self, td: str):
        movies = [
            movie_entry("m1", "Fixture Film", os.path.join(td, "Fixture Film (2021).mkv")),
            movie_entry(
                "e1", "Fixture Show S01E01 Pilot",
                os.path.join(td, "Fixture Show", "Season 01", "Fixture.Show.S01E01.Pilot.mkv"),
                media_kind="episode", series="Fixture Show", season=1, episode=1,
            ),
            movie_entry(
                "e2", "Fixture Show S01E02 Harbor",
                os.path.join(td, "Fixture Show", "Season 01", "Fixture.Show.S01E02.Harbor.mkv"),
                media_kind="episode", series="Fixture Show", season=1, episode=2,
            ),
        ]
        meta = meta_service(td)
        service = MetadataReviewService(FakeCinema(movies), meta)
        return service, meta

    def test_grouping_suggestions_confirm_and_reset(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            review, meta = self.make_review(td)
            items = review.build()
            self.assertEqual(len(items), 2)  # one movie + one grouped series
            by_kind = {item.media_kind: item for item in items}
            self.assertEqual(by_kind["series"].title, "Fixture Show")
            self.assertEqual(len(by_kind["series"].group_movie_ids), 2)
            self.assertEqual(review.summary()["pending"], 2)
            # Fetching a suggestion does not save any match silently.
            fetched = review.fetch_suggestions()
            self.assertEqual(fetched, 2)
            for item in items:
                self.assertEqual(item.status, "suggested")
                self.assertGreater(item.confidence, 0)
                self.assertIsNone(meta.match_for(item.movie))
            # Owner confirms one item.
            movie_item = by_kind["movie"]
            self.assertTrue(review.confirm(movie_item))
            self.assertEqual(movie_item.status, "confirmed")
            self.assertTrue(meta.match_for(movie_item.movie)["manual"])
            self.assertEqual(review.summary()["confirmed"], 1)
            # Owner-confirmed metadata genres reach every movie in the group.
            self.assertIn("Drama", review.cinema_service.genres.get(movie_item.movie_id, ()))
            # Reset removes the saved confirmation.
            self.assertTrue(review.reset_item(movie_item))
            self.assertEqual(movie_item.status, "pending")
            self.assertIsNone(meta.match_for(movie_item.movie))
            # A confirmation is private and contains no credential.
            self.assertTrue(review.confirm(movie_item))
            with open(meta.matches_path, "r", encoding="utf-8") as handle:
                saved = handle.read()
            self.assertNotIn("fixture-secret-key", saved)

    def test_bulk_screen_rendering_navigation_and_spotlight(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            review, meta = self.make_review(td)
            screen = MetadataReviewScreen(review)
            frame = Frame(80, 30, False)
            screen.render(frame)
            text = frame.to_text()
            self.assertIn("METADATA REVIEW", text)
            self.assertIn("Fixture Film", text)
            self.assertIn("Fixture Show", text)
            self.assertIn("TOTAL 2", text)
            # Enter fetches the suggestion, Enter again confirms it.
            screen.handle_key(10)
            self.assertEqual(screen.current().status, "suggested")
            self.assertIsNone(meta.match_for(screen.current().movie))
            screen.handle_key(10)
            self.assertEqual(screen.current().status, "confirmed")
            self.assertTrue(meta.match_for(screen.current().movie)["manual"])
            # Filter through pending, needs-review and confirmed back to all.
            screen.handle_key(ord("f"))
            self.assertEqual(screen.filter, "pending")
            self.assertTrue(all(item.status not in ("confirmed", "auto") for item in screen._visible_items()))
            screen.handle_key(ord("f"))
            self.assertEqual(screen.filter, "review")
            screen.handle_key(ord("f"))
            self.assertEqual(screen.filter, "confirmed")
            screen.handle_key(ord("f"))
            self.assertEqual(screen.filter, "all")
            # Batch suggestion for remaining items.
            screen.handle_key(ord("a"))
            self.assertIn("FETCHED", screen.message)
            # Spotlight next/back and select/close.
            before = screen.selected
            screen.handle_spotlight("next")
            self.assertNotEqual(screen.selected, before)
            screen.handle_spotlight("back")
            self.assertEqual(screen.selected, before)
            self.assertEqual(screen.handle_spotlight("pointer_double"), {"action": "close"})
            screen.render(frame)
            self.assertIn("METADATA REVIEW", frame.to_text())

    def test_pending_filter_excludes_auto_and_batch_uses_visible_items(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            movies = [
                movie_entry("m1", "Fixture Film", os.path.join(td, "Fixture Film (2021).mkv")),
                movie_entry("m2", "Second Film", os.path.join(td, "Second Film (2020).mkv")),
            ]
            meta = meta_service(td)
            # Save one high-confidence auto match before opening review.
            self.assertEqual(meta.lookup(movies[0]).status, "matched")
            service = MetadataReviewService(FakeCinema(movies), meta)
            screen = MetadataReviewScreen(service)
            self.assertEqual(service.summary()["auto"], 1)
            screen.set_filter("pending")
            visible = screen._visible_items()
            self.assertEqual(len(visible), 1)
            self.assertEqual(visible[0].movie.movie_id, "m2")
            screen.handle_key(ord("a"))
            self.assertIn(visible[0].status, ("suggested", "uncertain"))
            self.assertTrue(visible[0].candidates)
            self.assertEqual(screen.last_batch, 1)
            self.assertIsNone(meta.match_for(visible[0].movie))
            auto_item = next(item for item in service.items if item.movie.movie_id == "m1")
            self.assertEqual(auto_item.status, "auto")

    def test_cycling_candidates_confirms_owner_correction(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service, meta = self.make_review(td)
            # Reuse ambiguous transport for the movie so two candidates exist.
            transport = FakeTmdbTransport(ambiguous=True)
            service.metadata_service = meta_service(td, transport)
            service.build()
            item = next(item for item in service.items if item.media_kind == "movie")
            # Without a year in path both candidates tie; fetch directly.
            item.movie = movie_entry("m1", "Fixture Film", os.path.join(td, "Fixture Film.mkv"))
            service.fetch_suggestion(item)
            self.assertEqual(item.status, "uncertain")
            self.assertEqual(len(item.candidates), 2)
            self.assertTrue(service.cycle_candidate(item, 1))
            chosen = item.current_candidate()
            self.assertTrue(service.confirm(item))
            saved = meta.match_for(item.movie)
            self.assertEqual(saved["tmdb_id"], chosen.tmdb_id)
            self.assertTrue(saved["manual"])


class AppIntegrationTests(unittest.TestCase):
    def test_settings_metadata_review_opens_and_closes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            screen = FakeScreen(80, 30)
            renderer = HeadlessRenderer(80, 30)
            service = FakeCinema([
                movie_entry("m1", "Fixture Film", os.path.join(td, "Fixture Film (2021).mkv")),
            ])
            meta = meta_service(td)
            app = catflix.MattFlixApp(
                renderer, screen, cat_mode=False, mode="single", start_channel="mice",
                duration_seconds=None, fps=12, seed=2, cinema_service=service,
                metadata_service=meta,
            )
            app.open_home()
            app.home_selected = next(i for i, item in enumerate(catflix.HOME_APPS) if item["key"] == "settings")
            app.handle_key(10)
            app.home_settings_page = 1
            app.home_settings_selected = len(catflix.SETTING_ROWS) + 2
            frame = renderer.frame
            frame.clear()
            app.render(frame)
            self.assertIn("METADATA REVIEW - CONFIRM SUGGESTIONS", frame.to_text())
            app.handle_key(10)
            self.assertIsNotNone(app.metadata_review_screen)
            self.assertFalse(app.home_settings_open)
            frame.clear()
            app.render(frame)
            self.assertIn("METADATA REVIEW", frame.to_text())
            app.handle_key(ord("4"))
            self.assertIsNone(app._digit_buffer)
            app.handle_key(27)
            self.assertIsNone(app.metadata_review_screen)
            self.assertTrue(app.home_settings_open)
            self.assertEqual(app.home_settings_page, 1)


if __name__ == "__main__":
    unittest.main()

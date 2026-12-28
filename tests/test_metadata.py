"""Milestone 5 tests: optional TMDB metadata, private cache, artwork and detail page.

All credentials, TMDB responses and artwork are synthetic fixtures.  No real
network request, credential or copyrighted movie data is used.
"""

from __future__ import annotations

import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from urllib.parse import parse_qs, urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import artwork
import catflix
import cinema
import media_detail
import metadata
import playback
from engine import Frame, HeadlessRenderer
from tests.test_cli import FakeScreen
from tests.test_media_catalog import build_fixture_library


def tiny_png() -> bytes:
    pixels = [[(231, 173, 88), (131, 181, 222)], [(131, 201, 160), (24, 24, 24)]]
    return artwork.encode_png(2, 2, pixels)


MOVIE_DETAILS = {
    "id": 101,
    "title": "Fixture Film",
    "original_title": "Fixture Film Original",
    "overview": "A fictional fixture crew follows an impossible signal.",
    "release_date": "2021-05-01",
    "runtime": 112,
    "vote_average": 8.1,
    "poster_path": "/poster-fixture.png",
    "backdrop_path": "/backdrop-fixture.png",
    "genres": [{"name": "Drama"}, {"name": "Sci-Fi"}],
    "credits": {
        "cast": [{"name": "Actor One", "character": "Lead"}, {"name": "Actor Two", "character": "Pilot"}],
        "crew": [{"name": "Director One", "job": "Director"}],
    },
    "videos": {
        "results": [
            {"site": "YouTube", "type": "Trailer", "official": True, "key": "OFFICIAL123", "name": "Official Trailer"},
            {"site": "YouTube", "type": "Teaser", "official": False, "key": "TEASER456", "name": "Teaser"},
        ],
    },
}

MOVIE_DETAILS_ALT = dict(MOVIE_DETAILS, id=202, title="Fixture Film Alt", release_date="1999-02-02", overview="Alternate fixture match.", runtime=98)

TV_DETAILS = {
    "id": 301,
    "name": "Fixture Show",
    "original_name": "Fixture Show",
    "overview": "A fictional television fixture series.",
    "first_air_date": "2020-03-04",
    "episode_run_time": [42],
    "vote_average": 7.9,
    "poster_path": "/tv-poster.png",
    "backdrop_path": "/tv-backdrop.png",
    "genres": [{"name": "Mystery"}],
    "seasons": [
        {"season_number": 1, "name": "Season 1", "overview": "First fixture season.", "episode_count": 2},
        {"season_number": 2, "name": "Season 2", "overview": "Second fixture season.", "episode_count": 1},
    ],
    "credits": {
        "cast": [{"name": "TV Actor", "character": "Detective"}],
        "crew": [{"name": "TV Director", "job": "Director"}],
    },
    "videos": {"results": [{"site": "YouTube", "type": "Trailer", "official": True, "key": "TVTRAILER", "name": "Series Trailer"}]},
}


class FakeTmdbTransport:
    def __init__(self, *, ambiguous: bool = False, fail: bool = False) -> None:
        self.ambiguous = ambiguous
        self.fail = fail
        self.calls = []
        self.image_bytes = tiny_png()

    def __call__(self, url: str, headers, timeout):
        self.calls.append((url, dict(headers)))
        if self.fail:
            raise RuntimeError("synthetic offline")
        if url.startswith("https://image.tmdb.org/"):
            return self.image_bytes
        parsed = urlparse(url)
        path = parsed.path
        query = parse_qs(parsed.query)
        if path.endswith("/search/movie"):
            if str(query.get("query", [""])[0]).lower() == "no match":
                return {"results": []}
            if self.ambiguous:
                return {"results": [
                    {"id": 101, "title": "Fixture Film", "release_date": "2021-01-01", "overview": "One", "poster_path": "/a.png"},
                    {"id": 202, "title": "Fixture Film", "release_date": "1999-01-01", "overview": "Two", "poster_path": "/b.png"},
                ]}
            return {"results": [{"id": 101, "title": "Fixture Film", "release_date": "2021-05-01", "overview": "Search", "poster_path": "/poster-fixture.png"}]}
        if path.endswith("/search/tv"):
            if self.ambiguous:
                return {"results": [
                    {"id": 301, "name": "Fixture Show", "first_air_date": "2020-03-04", "overview": "One"},
                    {"id": 202, "name": "Fixture Show Alt", "first_air_date": "2020-03-04", "overview": "Two"},
                ]}
            return {"results": [{"id": 301, "name": "Fixture Show", "first_air_date": "2020-03-04", "overview": "Search TV"}]}
        if path.endswith("/movie/101"):
            return MOVIE_DETAILS
        if path.endswith("/movie/202"):
            return MOVIE_DETAILS_ALT
        if path.endswith("/tv/301"):
            return TV_DETAILS
        if path.endswith("/tv/202"):
            return dict(TV_DETAILS, id=202, name="Fixture Show Alt", original_name="Fixture Show Alt")
        if "/season/1" in path:
            return {"name": "Season 1", "overview": "First fixture season.", "episodes": [
                {"episode_number": 1, "name": "Pilot Fixture", "overview": "First episode overview.", "runtime": 42},
                {"episode_number": 2, "name": "Harbor Fixture", "overview": "Second episode overview.", "runtime": 43},
            ]}
        if "/season/2" in path:
            return {"name": "Season 2", "overview": "Second fixture season.", "episodes": [
                {"episode_number": 1, "name": "Return Fixture", "overview": "Third episode overview.", "runtime": 44},
                {"episode_number": 2, "name": "Finale Fixture", "overview": "Fourth episode overview.", "runtime": 45},
            ]}
        return {}


def meta_service(td: str, transport=None, *, env=None, config_path=None) -> metadata.MetadataService:
    return metadata.MetadataService(
        state_dir=os.path.join(td, "state"), cache_dir=os.path.join(td, "cache"),
        env=env if env is not None else {"CATFLIX_TMDB_API_KEY": "fixture-secret-key"},
        config_path=config_path or os.path.join(td, "missing-tmdb.json"),
        transport=transport or FakeTmdbTransport(), timeout=2.0,
    )


def local_movie(td: str, **overrides) -> cinema.MovieEntry:
    base = dict(
        movie_id="mv-fixture-1", title="Fixture Film", path=os.path.join(td, "Fixture Film (2021).mkv"),
        source="local", extension=".mkv", duration=6720.0, size=100, mtime=10.0,
        metadata_known=True, media_kind="movie", genres=("cinema", "movie"),
    )
    base.update(overrides)
    return cinema.MovieEntry(**base)


class MetadataCredentialTests(unittest.TestCase):
    def test_credentials_from_env_and_private_config_are_redacted(self) -> None:
        creds = metadata.load_credentials({"CATFLIX_TMDB_API_KEY": "secret-value"}, "/no/such/file")
        self.assertTrue(creds.configured)
        self.assertNotIn("secret-value", repr(creds))
        self.assertNotIn("secret-value", str(creds))
        with tempfile.TemporaryDirectory() as td:
            cfg = os.path.join(td, "tmdb.json")
            Path(cfg).write_text(json.dumps({"api_key": "file-secret", "read_access_token": ""}), encoding="utf-8")
            creds2 = metadata.load_credentials({}, cfg)
            self.assertEqual(creds2.api_key, "file-secret")
            self.assertNotIn("file-secret", repr(creds2))
            token_creds = metadata.load_credentials({"CATFLIX_TMDB_READ_ACCESS_TOKEN": "token-secret"}, cfg)
            self.assertEqual(token_creds.read_access_token, "token-secret")
        example = Path(ROOT, "metadata.example.json").read_text(encoding="utf-8")
        self.assertIn("YOUR_TMDB_API_KEY_HERE", example)
        self.assertNotIn("sk-", example)

    def test_unconfigured_service_is_offline_and_synthetic_is_labelled(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            transport = mock.Mock(side_effect=AssertionError("no network without credential"))
            service = meta_service(td, transport, env={})
            self.assertFalse(service.configured)
            movie = local_movie(td)
            lookup = service.lookup(movie)
            self.assertEqual(lookup.status, "unavailable")
            self.assertIsNone(lookup.record)
            self.assertIn("KEY NOT SET", lookup.message)
            transport.assert_not_called()
            synthetic = next(m for m in cinema.synthetic_movies() if m.movie_id == "synthetic-signal")
            syn = service.lookup(synthetic)
            self.assertEqual(syn.status, "synthetic")
            self.assertTrue(syn.record is not None)
            self.assertEqual(syn.record.source, "synthetic")
            self.assertIn("FICTIONAL", syn.record.attribution)
            self.assertEqual(syn.record.trailer_url, "")
            transport.assert_not_called()


class MetadataLookupTests(unittest.TestCase):
    def test_tmdb_movie_lookup_cache_artwork_and_privacy(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            transport = FakeTmdbTransport()
            service = meta_service(td, transport)
            movie = local_movie(td)
            lookup = service.lookup(movie)
            self.assertEqual(lookup.status, "matched")
            record = lookup.record
            self.assertIsNotNone(record)
            self.assertEqual(record.title, "Fixture Film")
            self.assertEqual(record.year, 2021)
            self.assertEqual(record.runtime, 112)
            self.assertEqual(record.overview, "A fictional fixture crew follows an impossible signal.")
            self.assertEqual(record.genres, ("Drama", "Sci-Fi"))
            self.assertEqual(record.directors, ("Director One",))
            self.assertEqual(record.cast, (("Actor One", "Lead"), ("Actor Two", "Pilot")))
            self.assertEqual(record.rating, 8.1)
            self.assertEqual(record.trailer_url, "https://www.youtube.com/watch?v=OFFICIAL123")
            self.assertEqual(record.trailer_name, "Official Trailer")
            self.assertIn("TMDB", record.attribution)
            # Cache and match files are private; the credential is absent from them.
            cache_dir = os.path.join(td, "cache")
            self.assertEqual(stat.S_IMODE(os.stat(cache_dir).st_mode) & 0o077, 0)
            for dirpath, _dirs, files in os.walk(cache_dir):
                for name in files:
                    path = os.path.join(dirpath, name)
                    self.assertEqual(stat.S_IMODE(os.stat(path).st_mode) & 0o077, 0, path)
                    self.assertNotIn("fixture-secret-key", Path(path).read_bytes().decode("utf-8", "ignore"))
            matches_path = os.path.join(td, "state", "metadata_matches.json")
            self.assertEqual(stat.S_IMODE(os.stat(matches_path).st_mode) & 0o077, 0)
            self.assertNotIn("fixture-secret-key", Path(matches_path).read_text(encoding="utf-8"))
            saved = json.loads(Path(matches_path).read_text(encoding="utf-8"))
            self.assertEqual(saved["mv-fixture-1"]["tmdb_id"], 101)
            self.assertFalse(saved["mv-fixture-1"]["manual"])
            # Artwork downloads privately and is reused without another request.
            art_path = service.artwork_path(record, "poster")
            self.assertTrue(art_path and os.path.isfile(art_path))
            self.assertIn(os.path.join("cache", "artwork"), art_path)
            self.assertEqual(stat.S_IMODE(os.stat(art_path).st_mode) & 0o077, 0)
            image_calls = [url for url, _h in transport.calls if url.startswith("https://image.tmdb.org/")]
            self.assertEqual(len(image_calls), 1)
            self.assertIn("poster-fixture.png", image_calls[0])
            self.assertEqual(service.artwork_path(record, "poster"), art_path)
            self.assertEqual(len([url for url, _h in transport.calls if url.startswith("https://image.tmdb.org/")]), 1)
            # Offline second instance reuses private cache and saved match.
            offline_transport = FakeTmdbTransport(fail=True)
            service2 = meta_service(td, offline_transport)
            lookup2 = service2.lookup(movie)
            self.assertEqual(lookup2.status, "matched")
            self.assertEqual(lookup2.record.overview, record.overview)
            self.assertEqual(offline_transport.calls, [])

    def test_bearer_token_header_keeps_secret_out_of_url(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            transport = FakeTmdbTransport()
            service = meta_service(td, transport, env={"CATFLIX_TMDB_READ_ACCESS_TOKEN": "bearer-secret"})
            movie = local_movie(td)
            lookup = service.lookup(movie)
            self.assertEqual(lookup.status, "matched")
            first_url, first_headers = transport.calls[0]
            self.assertNotIn("bearer-secret", first_url)
            self.assertNotIn("api_key=", first_url)
            self.assertEqual(first_headers.get("Authorization"), "Bearer bearer-secret")

    def test_ambiguous_match_and_manual_correction_persist(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            transport = FakeTmdbTransport(ambiguous=True)
            service = meta_service(td, transport)
            # No release year in the filename, so two same-title candidates
            # cannot be distinguished automatically.
            movie = local_movie(td, path=os.path.join(td, "Fixture Film.mkv"))
            lookup = service.lookup(movie)
            self.assertEqual(lookup.status, "ambiguous")
            self.assertEqual(len(lookup.candidates), 2)
            self.assertIsNone(service.match_for(movie))
            # Manual search and correction.
            results = service.search_candidates("Fixture Film", "movie")
            self.assertEqual([c.tmdb_id for c in results], [101, 202])
            chosen = service.set_manual_match(movie, 202, "movie")
            self.assertEqual(chosen.status, "matched")
            self.assertEqual(chosen.record.title, "Fixture Film Alt")
            self.assertEqual(chosen.record.year, 1999)
            matches_path = os.path.join(td, "state", "metadata_matches.json")
            self.assertEqual(stat.S_IMODE(os.stat(matches_path).st_mode) & 0o077, 0)
            saved = json.loads(Path(matches_path).read_text())
            self.assertTrue(saved["mv-fixture-1"]["manual"])
            self.assertEqual(saved["mv-fixture-1"]["tmdb_id"], 202)
            # Reload offline: manual match remains and cached details are used.
            offline = meta_service(td, FakeTmdbTransport(fail=True))
            again = offline.lookup(movie)
            self.assertEqual(again.status, "matched")
            self.assertEqual(again.record.title, "Fixture Film Alt")
            self.assertIn("MANUAL MATCH", again.message)
            # Clearing the manual match removes it.
            offline.clear_manual_match(movie)
            self.assertIsNone(offline.match_for(movie))

    def test_tv_series_season_episode_metadata_and_trailer(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = meta_service(td)
            episode = local_movie(
                td, movie_id="mv-ep-1", title="Fixture Show S01E01 Pilot", media_kind="episode",
                series="Fixture Show", season=1, episode=1, path=os.path.join(td, "Fixture Show", "Season 01", "Fixture.Show.S01E01.Pilot.mkv"),
            )
            self.assertEqual(service.media_key(episode), "tv:fixture show")
            lookup = service.lookup(episode)
            self.assertEqual(lookup.status, "matched")
            record = lookup.record
            self.assertEqual(record.media_type, "tv")
            self.assertEqual(record.title, "Fixture Show")
            self.assertEqual(record.year, 2020)
            self.assertEqual(record.trailer_url, "https://www.youtube.com/watch?v=TVTRAILER")
            season1 = record.season(1)
            self.assertIsNotNone(season1)
            self.assertEqual(season1.overview, "First fixture season.")
            self.assertEqual(len(season1.episodes), 2)
            self.assertEqual(record.episode(1, 2)["name"], "Harbor Fixture")
            self.assertIn("Second episode", record.episode(1, 2)["overview"])
            # Season 2 is loaded lazily and cached.
            record2 = service.ensure_season(record, 2)
            season2 = record2.season(2)
            self.assertEqual(len(season2.episodes), 2)
            self.assertEqual(season2.episodes[0]["name"], "Return Fixture")
            self.assertEqual(record2.episode(2, 1)["overview"], "Third episode overview.")


class ArtworkTests(unittest.TestCase):
    def test_fictional_png_decoding_cells_and_ansi_preview(self) -> None:
        sample = Path(ROOT) / "assets" / "midnight" / "sample-poster.png"
        self.assertTrue(sample.is_file())
        grid = artwork.sample_image(str(sample), 10, 8)
        self.assertIsNotNone(grid)
        self.assertEqual((len(grid), len(grid[0])), (8, 10))
        cells = artwork.poster_cells(str(sample), 12, 8)
        self.assertEqual((len(cells), len(cells[0])), (8, 12))
        self.assertTrue(any(ch != " " for row in cells for ch, _style in row))
        ansi = artwork.render_ansi_poster(str(sample), 8, 4, truecolor=True)
        self.assertEqual(len(ansi), 4)
        self.assertTrue(all("\x1b[38;2;" in line and "▀" in line for line in ansi))
        ascii_lines = artwork.render_ansi_poster(str(sample), 8, 4, truecolor=False, ascii_only=True)
        self.assertTrue(all("\x1b[" not in line for line in ascii_lines))
        ascii_cells = artwork.poster_cells(str(sample), 8, 4, ascii_only=True)
        self.assertTrue(all(ord(ch) < 128 for row in ascii_cells for ch, _style in row))
        self.assertEqual(artwork.poster_cells(os.path.join(str(sample.parent), "missing.png"), 8, 4), [])
        self.assertEqual(artwork.render_ansi_poster(os.path.join(str(sample.parent), "missing.png")), [])


class MediaDetailIntegrationTests(unittest.TestCase):
    def synthetic_service(self, td: str) -> cinema.CinemaService:
        lib = cinema.CinemaLibrary(env={}, state_dir=os.path.join(td, "state"), cache_dir=os.path.join(td, "cache"), synthetic=True)
        return cinema.CinemaService(lib)

    def local_service(self, td: str) -> cinema.CinemaService:
        root = build_fixture_library(td)
        lib = cinema.CinemaLibrary(
            env={}, state_dir=os.path.join(td, "state"), cache_dir=os.path.join(td, "cache"),
            local_dir=root, synthetic=False,
            probe_fn=lambda path: {"duration": 1800.0, "video": {"codec_name": "h264"}},
        )
        service = cinema.CinemaService(lib)
        service.refresh_catalog()
        return service

    def test_synthetic_detail_page_rendering_actions_and_no_display_trailer(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = self.synthetic_service(td)
            movie = next(m for m in service.movies() if m.movie_id == "synthetic-signal")
            meta = metadata.MetadataService(
                state_dir=os.path.join(td, "state"), cache_dir=os.path.join(td, "cache"),
                env={}, config_path=os.path.join(td, "none.json"), transport=mock.Mock(side_effect=AssertionError("offline")),
            )
            detail = media_detail.MediaDetail(service, meta, playback_mode="vlc")
            self.assertTrue(detail.open(movie.movie_id))
            frame = Frame(80, 30)
            detail.render(frame)
            text = frame.to_text()
            self.assertIn("MATTFLIX CINEMA", text)
            self.assertIn("SYNTHETIC MOVIE: SIGNAL BEYOND", text)
            self.assertIn("FICTIONAL SAMPLE", text)
            self.assertIn("GENRE:", text)
            self.assertIn("ENTER WATCH", text)
            self.assertIn("TRAILER", text)
            self.assertGreater(frame.nonblank(), 150)
            # ASCII fallback and larger/smaller sizes render safely.
            for w, h in ((120, 40), (80, 30), (40, 12), (20, 6)):
                other = Frame(w, h, ascii_only=(w <= 40))
                detail.render(other)
            # Favorite/subtitle/trailer/play actions.
            fav_before = service.state.is_favorite(movie.movie_id)
            detail.handle_key(ord("f"))
            self.assertNotEqual(service.state.is_favorite(movie.movie_id), fav_before)
            sub_before = service.state.get_subtitle(movie.movie_id)
            detail.handle_key(ord("s"))
            self.assertNotEqual(service.state.get_subtitle(movie.movie_id), sub_before)
            detail.handle_key(ord("t"))
            self.assertIn("NO OFFICIAL TRAILER", detail.message)
            art_action = detail.handle_key(ord("v"))
            self.assertEqual(art_action["action"], "artwork")
            self.assertTrue(art_action["path"].endswith("sample-poster.png"))
            action = detail.handle_key(10)
            self.assertEqual(action, {"action": "play", "movie_id": movie.movie_id, "from_beginning": False})
            self.assertEqual(detail.handle_key(ord("b"))["from_beginning"], True)
            self.assertEqual(detail.handle_key(ord("p")), {"action": "choose_mode"})
            self.assertEqual(detail.handle_spotlight("pointer_single")["action"], "play")
            # App integration with no graphical display: trailer fails gracefully.
            screen = FakeScreen(80, 30)
            renderer = HeadlessRenderer(80, 30)
            app = catflix.MattFlixApp(
                renderer, screen, cat_mode=False, mode="single", start_channel="mice",
                duration_seconds=None, fps=12, seed=2, cinema_service=service,
            )
            available = playback.PlayerAvailability("chromium", False, reason="NO DISPLAY")
            with mock.patch("catflix.detect_player", return_value=available):
                self.assertFalse(app._open_trailer_url("https://www.youtube.com/watch?v=OFFICIAL123", "Official Trailer"))
            self.assertIn("TRAILER UNAVAILABLE - NO DISPLAY", app.toast_text)
            self.assertIn("OFFICIAL PAGE", app.toast_text)
            with mock.patch("catflix.detect_player", return_value=available):
                self.assertFalse(app._open_artwork_path(art_action["path"], "Sample"))
            self.assertIn("ARTWORK VIEWER UNAVAILABLE - NO DISPLAY", app.toast_text)
            # Player chooser context and detail action.
            self.assertTrue(app.open_media_detail(movie.movie_id))
            self.assertIsNotNone(app.media_detail)
            app.render(app.renderer.frame)
            self.assertIn("SYNTHETIC MOVIE", app.renderer.frame.to_text())
            app.handle_key(ord("p"))
            self.assertTrue(app.playback_chooser_open)
            app._apply_playback_chooser()
            self.assertTrue(app.media_detail is not None)
            app.handle_key(27)  # close detail
            self.assertIsNone(app.media_detail)

    def test_detail_tv_seasons_episodes_and_manual_match_flow(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = self.local_service(td)
            ordered = service.section_movies("series")
            first = ordered[0]
            transport = FakeTmdbTransport(ambiguous=True)
            meta = meta_service(td, transport)
            detail = media_detail.MediaDetail(service, meta, playback_mode="ascii")
            self.assertTrue(detail.open(first.movie_id))
            self.assertTrue(detail.is_series())
            self.assertEqual(detail.season_numbers, [1, 2])
            self.assertEqual(detail.movie.movie_id, first.movie_id)
            frame = Frame(80, 30)
            detail.render(frame)
            text = frame.to_text()
            self.assertIn("SEASON", text)
            self.assertIn("Delta Show S01E01", text)
            self.assertIn("Several TMDB titles match", text)
            # Up/Down selects episodes; Right switches season.
            detail.handle_key(ord("j"))
            self.assertEqual(detail.movie.episode, 2)
            detail.handle_key(ord("l"))
            self.assertEqual(detail.movie.season, 2)
            self.assertEqual(detail.movie.episode, 1)
            self.assertEqual(detail.season_index, 1)
            # Manual match flow: M -> query -> Enter -> choose -> Enter save.
            detail.handle_key(ord("m"))
            self.assertEqual(detail.mode, "match_query")
            self.assertEqual(detail.match_query, "Delta Show")
            detail.handle_key(10)
            self.assertEqual(detail.mode, "match_choose")
            self.assertEqual(len(detail.match_candidates), 2)
            detail.handle_key(ord("j"))
            detail.handle_key(10)
            self.assertEqual(detail.mode, "browse")
            self.assertEqual(detail.lookup_status, "matched")
            self.assertEqual(detail.record.tmdb_id, 202)
            saved = json.loads(Path(td, "state", "metadata_matches.json").read_text())
            self.assertTrue(saved["tv:delta show"]["manual"])
            self.assertEqual(saved["tv:delta show"]["tmdb_id"], 202)
            # Selected season/episode description and play action for the episode.
            detail.render(frame)
            self.assertIn("FIXTURE SHOW ALT", frame.to_text())
            action = detail.handle_key(10)
            self.assertEqual(action["action"], "play")
            self.assertEqual(action["movie_id"], detail.movie.movie_id)


if __name__ == "__main__":
    unittest.main()

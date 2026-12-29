"""V2.5 Personal Cinema Network tests (synthetic-first, no R510 access).

Uses original synthetic footage, temporary local files, and fake FFprobe /
FFmpeg / SSH scripts.  No real movie library, network, R510 connection or
physical Kali console is required.  The real R510 movie test is intentionally
pending separate owner approval.
"""

from __future__ import annotations

import json
import curses
import os
import shlex
import stat
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import catflix
import cinema
import live_video
from channels import (
    CINEMA_KEYS,
    MENU_ITEMS,
    SHUFFLE_KEYS,
    TUNABLE_CHANNELS,
    TUNABLE_KEYS,
    channel_info,
    create_channel,
    guide_items,
    manual_channel_keys,
    normalize_channel,
)
from channels.cinema import CinemaChannel, draw_cinema_slate
from channels.live_tv import draw_offline_slate
from cinema import (
    CINEMA_ACTIVE_KEYS,
    CINEMA_CHANNEL_META,
    CINEMA_CHANNELS,
    CINEMA_RESERVED_CHANNELS,
    DEFAULT_MOVIE_DURATION,
    VIRTUAL_ACTIVE_KEYS,
    CinemaService,
)
from cinema_browser import CinemaBrowser
from engine import Frame, HeadlessRenderer, ShowController
from tests.test_cli import FakeScreen


def wait_until(predicate, timeout: float = 3.0, interval: float = 0.01):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = predicate()
        if result:
            return result
        time.sleep(interval)
    return predicate()


def pump_until(channel, frame, predicate, timeout: float = 3.0, interval: float = 0.01):
    """Drive a channel like the app loop (update + draw) until predicate is true."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            channel.update(0.02)
            frame.clear()
            channel.draw(frame)
        except Exception:
            pass
        if predicate():
            return True
        time.sleep(interval)
    return predicate()


def temp_service(base: str) -> CinemaService:
    lib = cinema.CinemaLibrary(
        env={}, state_dir=base, cache_dir=os.path.join(base, "cache"), synthetic=True,
    )
    return CinemaService(lib)


def write_exe(path: str, body: str) -> str:
    path_obj = Path(path)
    path_obj.write_text(body, encoding="utf-8")
    path_obj.chmod(path_obj.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return str(path_obj)


def make_app(
    start: str = "mice", service: CinemaService | None = None,
    w: int = 80, h: int = 30, guide_open: bool = False,
    playback_mode: str | None = None,
):
    screen = FakeScreen(w, h)
    renderer = HeadlessRenderer(w, h)
    app = catflix.MattFlixApp(
        renderer, screen, cat_mode=False, mode="single", start_channel=start,
        duration_seconds=None, fps=12, seed=2, cinema_service=service,
        open_guide=guide_open, playback_mode=playback_mode,
    )
    return app, app.controller, renderer, screen


class CinemaEngineTests(unittest.TestCase):
    def test_ass_parsing_and_caption_label_sync(self) -> None:
        ass = (
            "[Script Info]\nTitle: Test\n[Events]\n"
            "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
            "Dialogue: 0,0:00:01.00,0:00:03.50,Default,,0,0,0,,{\\an8}Hello\\Nworld\n"
            "Dialogue: 0,0:00:03.50,0:00:05.00,Default,,0,0,0,,Second line\n"
        )
        cues = live_video.parse_ass(ass)
        self.assertEqual(len(cues), 2)
        self.assertEqual(cues[0].text, "Hello world")
        self.assertAlmostEqual(cues[0].start, 1.0)
        self.assertAlmostEqual(cues[0].end, 3.5)
        self.assertEqual(cues[0].kind, "movie")
        # parse_captions auto-detects ASS.
        self.assertEqual(len(live_video.parse_captions(ass)), 2)
        manager = live_video.CaptionManager(mode="movie")
        manager.set_movie_cues(cues)
        self.assertEqual(manager.label, "CC MOVIE SUBTITLES")
        self.assertEqual(manager.active_cue(2.0).text, "Hello world")
        self.assertEqual(manager.active_cue(4.0).text, "Second line")
        self.assertIsNone(manager.active_cue(5.5))
        self.assertEqual(manager.lines_at(2.0, 40, 3)[0], ["Hello world"])
        # Custom cinema unavailable text and no broadcaster instructions.
        off = live_video.CaptionManager(
            mode="unavailable", unavailable_lines=("SUBTITLES OFF", "PRESS T TO SELECT TRACK")
        )
        self.assertEqual(off.lines_at(0.0, 40, 2)[0], ["SUBTITLES OFF", "PRESS T TO SELECT TRACK"])

    def test_movie_ffmpeg_command_disables_audio_and_seeks_before_input(self) -> None:
        cmd = live_video.build_movie_ffmpeg_command(
            "/private/movies/Test Movie (2020).mkv", 80, 52, 12, start_seconds=125.5,
            ffmpeg="/usr/bin/ffmpeg",
        )
        self.assertEqual(cmd[0], "/usr/bin/ffmpeg")
        self.assertLess(cmd.index("-ss"), cmd.index("-i"))
        self.assertEqual(cmd[cmd.index("-ss") + 1], "125.500")
        self.assertEqual(cmd[cmd.index("-i") + 1], "/private/movies/Test Movie (2020).mkv")
        self.assertIn("-an", cmd)
        self.assertIn("-sn", cmd)
        self.assertNotIn("-reconnect", cmd)
        filter_value = cmd[cmd.index("-vf") + 1]
        self.assertIn("fps=12", filter_value)
        self.assertIn("force_original_aspect_ratio=decrease", filter_value)
        self.assertIn("pad=80:52", filter_value)
        self.assertIn("color=black", filter_value)
        self.assertEqual(cmd[cmd.index("-f") + 1], "rawvideo")
        self.assertEqual(cmd[cmd.index("-pix_fmt") + 1], "rgb24")
        # Bounded decode threads keep remote/local decoding polite.
        self.assertEqual(cmd[cmd.index("-threads") + 1], "2")
        # No -ss when starting from the beginning.
        cmd0 = live_video.build_movie_ffmpeg_command("a.mp4", 80, 30, 10)
        self.assertNotIn("-ss", cmd0)
        self.assertIn("-an", cmd0)

    def test_high_contrast_and_grayscale_rendering(self) -> None:
        rgb = bytes([110, 110, 110] * (8 * 8))
        normal = live_video.AsciiRenderer(live_video.LiveRenderSettings(color=True))
        high = live_video.AsciiRenderer(live_video.LiveRenderSettings(color=True, high_contrast=True))
        gray = live_video.AsciiRenderer(live_video.LiveRenderSettings(color=False, high_contrast=True))
        f_normal = normal.render(rgb, 8, 8, 4, 4)
        f_high = high.render(rgb, 8, 8, 4, 4)
        self.assertNotEqual(f_normal.text(), f_high.text())
        f_gray = gray.render(rgb, 8, 8, 4, 4)
        self.assertTrue(all(style in (0, live_video.WHITE, live_video.SKY) for style in f_gray.styles))
        # Channel environment overrides for cinema-specific settings.
        with mock.patch.dict(os.environ, {
            "CATFLIX_CINEMA_HIGH_CONTRAST": "1", "CATFLIX_CINEMA_COLOR": "0",
        }, clear=False):
            with tempfile.TemporaryDirectory() as td:
                channel = CinemaChannel("cinema", 80, 30, service=temp_service(td))
                self.assertTrue(channel._settings.high_contrast)
                self.assertFalse(channel._settings.color)
                channel.close()

    def test_embedded_subtitle_extraction_with_fake_ffmpeg(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            media = Path(td) / "movie.mp4"
            media.write_bytes(b"0")
            script = write_exe(
                str(Path(td) / "fake-ffmpeg"),
                "#!/bin/sh\n"
                "case \"$*\" in\n"
                "  *'-f srt'*) printf '1\\n00:00:01,000 --> 00:00:03,000\\nEmbedded line\\n' ;;\n"
                "esac\n",
            )
            cues = cinema.extract_embedded_subtitle(str(media), 2, ffmpeg=script)
            self.assertEqual(len(cues), 1)
            self.assertEqual(cues[0].text, "Embedded line")
            self.assertEqual(cues[0].kind, "movie")


class CinemaRegistryScheduleTests(unittest.TestCase):
    def test_virtual_linear_channels_and_ch38_registration(self) -> None:
        expected_numbers = [str(n) for n in range(38, 47)] + ["48", "49", "50", "51", "52"]
        self.assertEqual([item["number"] for item in CINEMA_CHANNEL_META], expected_numbers)
        self.assertEqual([item["number"] for item in CINEMA_RESERVED_CHANNELS], ["39"])
        expected_keys = [item["key"] for item in CINEMA_CHANNELS]
        self.assertEqual(CINEMA_KEYS, expected_keys)
        self.assertEqual(CINEMA_ACTIVE_KEYS, tuple(expected_keys))
        self.assertEqual(VIRTUAL_ACTIVE_KEYS, tuple(expected_keys[1:]))
        self.assertEqual(normalize_channel("38"), "cinema")
        self.assertEqual(normalize_channel("cinema"), "cinema")
        self.assertEqual(normalize_channel("movies"), "cinema")
        self.assertEqual(channel_info("38")["name"], "MattFlix Cinema")
        self.assertIsNone(normalize_channel("39"))
        for number, key in zip(["40", "41", "42", "43", "44", "45", "46", "48", "49", "50", "51", "52"], VIRTUAL_ACTIVE_KEYS):
            self.assertEqual(normalize_channel(number), key)
            self.assertIn(number, [item["number"] for item in TUNABLE_CHANNELS])
            self.assertIn(key, TUNABLE_KEYS)
            self.assertIn(key, [item["key"] for item in MENU_ITEMS])
            self.assertIn(key, [item["key"] for item in guide_items(False)])
            self.assertNotIn(key, SHUFFLE_KEYS)
            self.assertEqual(create_channel(number, 80, 30).id, key)
        self.assertNotIn("39", [item["number"] for item in TUNABLE_CHANNELS])
        self.assertNotIn("39", [item["number"] for item in guide_items(False)])
        self.assertIn("cinema", TUNABLE_KEYS)
        self.assertIn("aviation_live", [item["key"] for item in guide_items(False)])
        self.assertEqual(channel_info("47")["key"], "aviation_live")
        keys = manual_channel_keys()
        self.assertLess(keys.index("omaha_live"), keys.index("cinema"))
        self.assertEqual(keys[keys.index("cinema") + 1], VIRTUAL_ACTIVE_KEYS[0])
        aviation_index = keys.index("aviation_live")
        self.assertEqual(keys[aviation_index - 1], "cinema_shorts")
        self.assertEqual(keys[aviation_index + 1], "cinema_action_live")
        self.assertEqual(keys.index("cinema_animation") + 1, keys.index("dailybrief"))
        self.assertEqual(create_channel("38", 80, 30).id, "cinema")

    def test_scheduler_deterministic_wall_clock_offsets_and_upcoming(self) -> None:
        movies = cinema.synthetic_movies()
        scheduler = cinema.CinemaScheduler()
        now = cinema.CINEMA_EPOCH + 123.0
        slot = scheduler.slot_at(now, movies)
        self.assertIsNotNone(slot)
        same = scheduler.slot_at(now + 10.0, movies)
        self.assertEqual(same.movie.movie_id, slot.movie.movie_id)
        self.assertAlmostEqual(same.offset, slot.offset + 10.0, places=6)
        later = scheduler.slot_at(slot.end_ts + 2.0, movies)
        self.assertNotEqual(later.movie.movie_id, slot.movie.movie_id)
        self.assertAlmostEqual(later.offset, 2.0, places=5)
        # Another scheduler instance gives identical results.
        self.assertEqual(cinema.CinemaScheduler().slot_at(now, movies), slot)
        upcoming = scheduler.upcoming(now, movies, 3)
        self.assertEqual(len(upcoming), 3)
        self.assertAlmostEqual(upcoming[0].start_ts, slot.end_ts, places=6)
        self.assertEqual(upcoming[0].movie.movie_id, later.movie.movie_id)
        self.assertGreater(scheduler.cycle_seconds(movies), 0)
        self.assertIsNone(scheduler.slot_at(now, []))

    def test_guide_provider_shows_titles_start_end_and_upcoming(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = temp_service(td)
            provider = cinema.CinemaScheduleProvider(service)
            items = [item for item in guide_items(False) if item["key"] == "cinema"]
            slots = [cinema.CINEMA_EPOCH + 60.0, cinema.CINEMA_EPOCH + 2000.0]
            rows = provider.programs_for(items, slots, slots[0])["cinema"]
            self.assertEqual(len(rows), 2)
            slot0 = service.scheduler.slot_at(slots[0] + 1.0, service.movies())
            self.assertTrue(rows[0].actual)
            self.assertEqual(rows[0].title, slot0.movie.title)
            self.assertIn("Movie:", rows[0].description)
            self.assertIn("Airing", rows[0].description)
            self.assertIn("Upcoming:", rows[0].description)
            self.assertEqual(rows[0].source, "cinema-schedule")
            # Empty library gives an honest non-actual placeholder.
            service._movies = []
            empty = provider.programs_for(items, slots, slots[0])["cinema"]
            self.assertFalse(empty[0].actual)
            self.assertIn("CINEMA LIBRARY", empty[0].title)

    def test_app_guide_integrates_cinema_schedule_and_library_preview(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = temp_service(td)
            with mock.patch("live_video.LiveVideoPlayer.__init__", side_effect=AssertionError("no decoder")):
                frame = Frame(80, 30)
                catflix._draw_preview(frame, "cinema", 2, 2, 1.0)
                self.assertIn("CINEMA", frame.to_text())
                frame2 = Frame(80, 30)
                catflix._draw_guide_preview(frame2, "cinema", 2, 2, 40, 12, 1.0, False)
                self.assertIn("CINEMA", frame2.to_text())
            app, ctrl, renderer, _ = make_app("mice", service=service)
            app.open_guide()
            items = app.guide_items()
            app.guide_selected = next(i for i, item in enumerate(items) if item["key"] == "cinema")
            frame = renderer.frame
            frame.clear()
            app.render(frame)
            text = frame.to_text()
            slot = service.slot_at(time.time())
            self.assertIn("MATTFLIX CINEMA", text)
            self.assertIn("MOVIE:", text.upper())
            self.assertIn("BROWSE ON-DEMAND", text)
            self.assertIn("*", text)  # actual schedule marker
            # Early slot title matches the wall-clock movie title.
            self.assertTrue(any(line[:10] in text or slot.movie.title[:8].upper() in text.upper() for line in [slot.movie.title]))
            app.close_guide()
            ctrl.close()


class CinemaLibraryStateTests(unittest.TestCase):
    def test_synthetic_library_is_clearly_labelled_and_private(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = temp_service(td)
            movies = service.movies()
            self.assertEqual(len(movies), 4)
            self.assertTrue(all(movie.source == "synthetic" for movie in movies))
            self.assertTrue(all("synthetic" in movie.title.lower() for movie in movies))
            self.assertTrue(all(movie.subtitle_tracks and movie.subtitle_tracks[0].kind == "synthetic" for movie in movies))
            cues = cinema.synthetic_movie_cues(movies[0])
            self.assertGreater(len(cues), 10)
            self.assertTrue(all(cue.kind == "movie" for cue in cues))
            self.assertIn("synthetic test footage", cues[0].text.lower())
            # Synthetic playback does not create catalog/state files until state is used.
            self.assertFalse(os.path.exists(os.path.join(td, "cinema.sqlite3")))
            self.assertEqual(service.subtitle_selection(movies[0]), "synthetic:0")

    def test_local_library_scan_sidecars_embedded_metadata_cache_and_permissions(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            media_dir = os.path.join(td, "media")
            os.makedirs(media_dir)
            names = ["Alpha.2020.mp4", "Bravo.mkv", "Charlie.avi", "Delta.mov", "Echo.webm", "_ignore.txt"]
            for name in names:
                Path(media_dir, name).write_bytes(b"not a real movie")
            Path(media_dir, "Alpha.2020.en.srt").write_text("1\n00:00:01,000 --> 00:00:02,000\nHello\n", encoding="utf-8")
            Path(media_dir, "Alpha.2020.es.vtt").write_text("WEBVTT\n\n00:00:00.000 --> 00:00:02.000\nHola\n", encoding="utf-8")
            Path(media_dir, "Bravo.ass").write_text("[Events]\nFormat: Start, End, Text\nDialogue: 0:00:01.00,0:00:02.00,Ass line\n", encoding="utf-8")
            calls = []

            def probe(path: str):
                calls.append(os.path.basename(path))
                return {
                    "duration": 120.0 if "Alpha" in path else 90.0,
                    "video": {"codec_name": "h264", "width": 1920, "height": 1080},
                    "subtitles": [
                        {"stream_index": 2, "codec_name": "subrip", "language": "eng", "title": ""},
                        {"stream_index": 3, "codec_name": "hdmv_pgs_subtitle", "language": "eng", "title": "Bitmap"},
                    ],
                }

            lib = cinema.CinemaLibrary(
                env={}, state_dir=os.path.join(td, "state"), cache_dir=os.path.join(td, "cache"),
                local_dir=media_dir, synthetic=False, probe_fn=probe,
            )
            self.assertEqual(lib.mode, "local")
            movies, status = lib.refresh()
            self.assertEqual(len(movies), 5)
            self.assertIn("5 ITEM", status)
            alpha = next(m for m in movies if m.title.startswith("Alpha"))
            self.assertEqual(alpha.duration, 120.0)
            self.assertEqual(alpha.video_codec, "h264")
            self.assertEqual(len(alpha.sidecars), 2)
            track_ids = [t.id for t in alpha.subtitle_tracks]
            self.assertEqual(track_ids[:2], ["sidecar:0", "sidecar:1"])
            self.assertIn("embedded:2", track_ids)
            # Bitmap subtitle codecs are skipped.
            self.assertNotIn("embedded:3", track_ids)
            # SRT/VTT/ASS sidecars are discovered, text files are ignored.
            self.assertEqual(len([m for m in movies if m.extension in cinema.MEDIA_EXTENSIONS]), 5)
            self.assertIn("not a real movie", Path(media_dir, "Alpha.2020.mp4").read_text())
            self.assertEqual(set(calls), {"Alpha.2020.mp4", "Bravo.mkv", "Charlie.avi", "Delta.mov", "Echo.webm"})
            # Private SQLite catalog was written with owner-only permissions.
            db_path = os.path.join(td, "state", "cinema.sqlite3")
            self.assertTrue(os.path.isfile(db_path))
            self.assertEqual(stat.S_IMODE(os.stat(db_path).st_mode) & 0o077, 0)
            self.assertFalse(os.path.exists(os.path.join(td, "state", "catalog.json")))
            # Second instance reuses cached metadata and does not probe again.
            def fail_probe(path: str):
                raise AssertionError("cached metadata should be reused")
            lib2 = cinema.CinemaLibrary(
                env={}, state_dir=os.path.join(td, "state"), cache_dir=os.path.join(td, "cache"),
                local_dir=media_dir, synthetic=False, probe_fn=fail_probe,
            )
            movies2, _ = lib2.refresh()
            self.assertEqual(len(movies2), 5)
            alpha2 = next(m for m in movies2 if m.title.startswith("Alpha"))
            self.assertEqual(alpha2.duration, 120.0)
            # FFmpeg-like local materialization returns the original path unchanged.
            self.assertEqual(lib2.local_path_for(alpha2), alpha2.path)

    def test_missing_ffprobe_uses_fallback_duration_without_crashing(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            media_dir = os.path.join(td, "media")
            os.makedirs(media_dir)
            Path(media_dir, "Fallback.mp4").write_bytes(b"x")
            lib = cinema.CinemaLibrary(
                env={}, state_dir=os.path.join(td, "state"), local_dir=media_dir,
                synthetic=False, probe_fn=lambda path: {},
            )
            movies, _ = lib.refresh()
            self.assertEqual(len(movies), 1)
            self.assertFalse(movies[0].metadata_known)
            self.assertEqual(movies[0].effective_duration, DEFAULT_MOVIE_DURATION)
            self.assertEqual(lib.local_path_for(movies[0]), movies[0].path)

    def test_watch_state_resume_recent_favorites_search_subtitles_persist(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = temp_service(td)
            movies = {movie.movie_id: movie for movie in service.movies()}
            first = movies["synthetic-signal"]
            second = movies["synthetic-garden"]
            self.assertEqual(service.resume_movies(), [])
            service.record_progress(first, 125.0, persist=True)
            service.record_progress(second, 40.0, persist=True)
            self.assertEqual([m.movie_id for m in service.resume_movies()], [second.movie_id, first.movie_id])
            self.assertEqual([m.movie_id for m in service.recent_movies()], [second.movie_id, first.movie_id])
            self.assertTrue(service.state.toggle_favorite(first.movie_id))
            self.assertEqual([m.movie_id for m in service.favorite_movies()], [first.movie_id])
            self.assertEqual([m.movie_id for m in service.search_movies("MIDNIGHT")], ["synthetic-tram"])
            self.assertEqual(service.search_movies("no such title"), [])
            # Subtitle cycling: default synthetic -> off -> synthetic.
            self.assertEqual(service.subtitle_selection(first), "synthetic:0")
            self.assertEqual(service.cycle_subtitle(first), "off")
            self.assertEqual(service.subtitle_selection(first), "off")
            self.assertEqual(service.cycle_subtitle(first), "synthetic:0")
            self.assertEqual(service.subtitle_label(first), "Synthetic English (test captions)")
            state_path = os.path.join(td, "state.json")
            self.assertEqual(stat.S_IMODE(os.stat(state_path).st_mode) & 0o077, 0)
            reloaded = cinema.CinemaState(td)
            self.assertEqual(reloaded.position(first.movie_id), 125.0)
            self.assertEqual(reloaded.recent[0], second.movie_id)
            self.assertTrue(reloaded.is_favorite(first.movie_id))
            self.assertEqual(reloaded.get_subtitle(first.movie_id), "synthetic:0")
            # Finished movies drop out of resume and appear in recent/favorites lists.
            service.record_progress(first, first.effective_duration, finished=True, persist=True)
            self.assertNotIn(first.movie_id, [m.movie_id for m in service.resume_movies()])
            self.assertIn(first.movie_id, [m.movie_id for m in service.recent_movies()])

    def test_sidecar_and_embedded_subtitle_loading(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            media_dir = os.path.join(td, "media")
            os.makedirs(media_dir)
            media = Path(media_dir, "Film.mp4")
            media.write_bytes(b"x")
            srt = Path(media_dir, "Film.srt")
            srt.write_text("1\n00:00:02,000 --> 00:00:04,000\nSidecar line\n", encoding="utf-8")
            lib = cinema.CinemaLibrary(
                env={}, state_dir=os.path.join(td, "state"), local_dir=media_dir, synthetic=False,
                probe_fn=lambda p: {"duration": 100.0, "subtitles": [
                    {"stream_index": 5, "codec_name": "subrip", "language": "eng"},
                ]},
            )
            service = CinemaService(lib)
            movies, _ = service.refresh_catalog()
            movie = movies[0]
            self.assertEqual(service.subtitle_selection(movie), "sidecar:0")
            cues = service.load_subtitle_cues(movie, "sidecar:0", local_path=movie.path)
            self.assertEqual([c.text for c in cues], ["Sidecar line"])
            script = write_exe(
                str(Path(td) / "fake-ffmpeg"),
                "#!/bin/sh\nprintf '1\\n00:00:05,000 --> 00:00:07,000\\nEmbedded line\\n'\n",
            )
            lib.ffmpeg = script
            embedded = service.load_subtitle_cues(movie, "embedded:5", local_path=movie.path)
            self.assertEqual([c.text for c in embedded], ["Embedded line"])

    def test_ssh_client_is_read_only_lists_materializes_and_cancels(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            remote_media = "/srv/movies/Owner Film (2021).mkv"
            remote_sidecar = "/srv/movies/Owner Film (2021).en.srt"
            content = Path(td) / "remote-content.bin"
            content.write_bytes(b"FAKE-MOVIE-BYTES")
            sidecar = Path(td) / "remote-sidecar.srt"
            sidecar.write_text("1\n00:00:01,000 --> 00:00:02,000\nRemote line\n", encoding="utf-8")
            ssh_log = Path(td) / "ssh.log"
            fake_ssh = write_exe(
                str(Path(td) / "fake-ssh"),
                "#!/bin/sh\n"
                "echo \"$*\" >> \"$FAKE_SSH_LOG\"\n"
                "for last; do :; done\n"
                "case \"$last\" in\n"
                "  find*)\n"
                "    oldifs=\"$IFS\"; IFS='\n'\n"
                "    for p in $FAKE_SSH_PATHS; do printf '%s\\0' \"$p\"; done\n"
                "    exit 0 ;;\n"
                "  cat*)\n"
                "    if [ -n \"$FAKE_SSH_SLEEP\" ]; then sleep \"$FAKE_SSH_SLEEP\"; fi\n"
                "    if [ -n \"$FAKE_SSH_SIDECAR\" ] && [ -n \"$FAKE_SSH_LAST_CAT\" ]; then :; fi\n"
                "    cat \"$FAKE_SSH_CONTENT\"; exit 0 ;;\n"
                "esac\n"
                "exit 1\n",
            )
            env = {
                "CATFLIX_CINEMA_SSH": fake_ssh,
                "CATFLIX_CINEMA_REMOTE_ROOT": "/srv/movies",
                "CATFLIX_CINEMA_SSH_HOST": "r510",
                "FAKE_SSH_LOG": str(ssh_log),
                "FAKE_SSH_PATHS": remote_media + "\n" + remote_sidecar,
                "FAKE_SSH_CONTENT": str(content),
            }
            with mock.patch.dict(os.environ, env, clear=False):
                lib = cinema.CinemaLibrary(
                    env=env, state_dir=os.path.join(td, "state"), cache_dir=os.path.join(td, "cache"),
                    synthetic=False,
                )
                self.assertEqual(lib.mode, "ssh")
                service = CinemaService(lib)
                movies, status = service.refresh_catalog()
                self.assertEqual(len(movies), 1)
                movie = movies[0]
                self.assertEqual(movie.source, "ssh")
                self.assertEqual(movie.title, "Owner Film (2021)")
                self.assertEqual(movie.sidecars, (remote_sidecar,))
                self.assertIn("R510", status)
                log_text = ssh_log.read_text(encoding="utf-8")
                self.assertIn("find", log_text)
                self.assertNotIn("rm ", log_text)
                self.assertNotIn("mv ", log_text)
                self.assertNotIn("chmod", log_text)
                # Read a remote sidecar through read-only cat.
                env2 = dict(env, FAKE_SSH_CONTENT=str(sidecar))
                with mock.patch.dict(os.environ, env2, clear=False):
                    raw = lib.read_subtitle_bytes(movie, remote_sidecar)
                self.assertIn(b"Remote line", raw)
                path = lib.materialize(movie)
                self.assertTrue(path.startswith(os.path.join(td, "cache")))
                self.assertEqual(Path(path).read_bytes(), b"FAKE-MOVIE-BYTES")
                self.assertEqual(stat.S_IMODE(os.stat(path).st_mode) & 0o077, 0)
                # Cached copy is reused without a second fetch.
                calls_before = ssh_log.read_text(encoding="utf-8").count("cat --")
                self.assertEqual(lib.materialize(movie), path)
                self.assertEqual(ssh_log.read_text(encoding="utf-8").count("cat --"), calls_before)
                # Cancellation kills an in-flight read-only SSH subprocess.
                slow = Path(td) / "cache" / "slow.webm"
                env3 = dict(env, FAKE_SSH_SLEEP="20")
                with mock.patch.dict(os.environ, env3, clear=False):
                    errors = []
                    thread = threading.Thread(
                        target=lambda: self._fetch_expect_error(lib.ssh_client, remote_media, str(slow), errors),
                        daemon=True,
                    )
                    thread.start()
                    self.assertTrue(wait_until(lambda: ssh_log.read_text(encoding="utf-8").count("cat --") >= calls_before + 1, 2.0))
                    lib.stop_active_transfers()
                    thread.join(timeout=2.0)
                    self.assertFalse(thread.is_alive())
                    self.assertTrue(errors)
                    self.assertFalse(slow.exists())

    def test_classification_movies_episodes_clips_and_incomplete(self) -> None:
        classify = cinema.classify_media
        kind, series, season, episode, _ = classify("/m/Owner Movie (2020).mp4", duration=7200.0, size=100, metadata_known=True)
        self.assertEqual((kind, series, season, episode), ("movie", "", 0, 0))
        kind, series, season, episode, label = classify("/m/Show.Name.S01E02.mkv", duration=1800.0, size=100, metadata_known=True)
        self.assertEqual((kind, series, season, episode), ("episode", "Show Name", 1, 2))
        self.assertIn("Show Name S01E02", label)
        kind, series, season, episode, _ = classify("/m/Show 2x03.mkv", duration=1800.0, size=100, metadata_known=True)
        self.assertEqual((kind, series, season, episode), ("episode", "Show", 2, 3))
        self.assertEqual(classify("/m/Owner Trailer.mp4", duration=120.0, size=100, metadata_known=True)[0], "clip")
        self.assertEqual(classify("/m/Owner Short.mp4", duration=300.0, size=100, metadata_known=True)[0], "clip")
        self.assertEqual(classify("/m/Zero.mp4", duration=0.0, size=0, metadata_known=False)[0], "incomplete")
        self.assertEqual(classify("/m/Broken.mp4.part", duration=0.0, size=100, metadata_known=False)[0], "incomplete")

    def test_remote_sqlite_catalog_incremental_probe_and_remote_decode(self) -> None:
        remote_media = "/srv/movies/Owner Show S01E02 (2020);echo PWNED.mkv"
        remote_sidecar = "/srv/movies/Owner Show S01E02 (2020);echo PWNED.en.srt"
        probe = {
            "format": {"duration": "3600.0", "tags": {"showtitle": "Owner Show", "season_number": "1", "episode_sort": "2"}},
            "streams": [
                {"index": 0, "codec_type": "video", "codec_name": "h264", "width": 1920, "height": 1080},
                {"index": 1, "codec_type": "audio", "codec_name": "aac", "channels": 2, "tags": {"language": "eng"}},
                {"index": 3, "codec_type": "subtitle", "codec_name": "subrip", "tags": {"language": "eng"}},
            ],
        }
        ssh_body = (
            "#!/usr/bin/env python3\n"
            "import json, os, re, sys, time\n"
            "args = sys.argv[1:]\n"
            "open(os.environ['FAKE_SSH_LOG'], 'a').write(json.dumps(args) + '\\n')\n"
            "cmd = args[-1]\n"
            "if cmd.startswith('find '):\n"
            "    for path, size, mtime in json.loads(os.environ['FAKE_SSH_ENTRIES']):\n"
            "        sys.stdout.buffer.write(f'{size}\\t{mtime}\\t{path}\\0'.encode())\n"
            "    sys.exit(0)\n"
            "if cmd.startswith('rem-ffprobe '):\n"
            "    sys.stdout.write(os.environ['FAKE_SSH_PROBE'])\n"
            "    sys.exit(0)\n"
            "if cmd.startswith('cat '):\n"
            "    sys.stdout.write(os.environ.get('FAKE_SSH_SIDECAR', ''))\n"
            "    sys.exit(0)\n"
            "if cmd.startswith('nice -n 10 rem-ffmpeg ') or cmd.startswith('rem-ffmpeg '):\n"
            "    if '-f srt' in cmd:\n"
            "        sys.stdout.write('1\\n00:00:01,000 --> 00:00:02,000\\nRemote embedded\\n')\n"
            "        sys.exit(0)\n"
            "    m = re.search(r'scale=(\\d+):(\\d+)', cmd)\n"
            "    w, h = map(int, m.groups())\n"
            "    frame = bytes([20, 120, 220]) * (w * h)\n"
            "    while True:\n"
            "        try:\n"
            "            os.write(1, frame)\n"
            "        except BrokenPipeError:\n"
            "            break\n"
            "        time.sleep(0.1)\n"
            "sys.exit(1)\n"
        )
        with tempfile.TemporaryDirectory() as td:
            ssh_log = Path(td) / "ssh.log"
            fake_ssh = write_exe(str(Path(td) / "fake-ssh"), ssh_body)
            env = {
                "CATFLIX_CINEMA_SSH": fake_ssh,
                "CATFLIX_CINEMA_REMOTE_ROOT": "/srv/movies",
                "CATFLIX_CINEMA_SSH_HOST": "r510",
                "CATFLIX_CINEMA_REMOTE_FFMPEG": "rem-ffmpeg",
                "CATFLIX_CINEMA_REMOTE_FFPROBE": "rem-ffprobe",
                "CATFLIX_CINEMA_PROBE_WORKERS": "2",
                "FAKE_SSH_LOG": str(ssh_log),
                "FAKE_SSH_ENTRIES": json.dumps([[remote_media, 12345, 100.5], [remote_sidecar, 100, 100.5]]),
                "FAKE_SSH_PROBE": json.dumps(probe),
                "FAKE_SSH_SIDECAR": "1\n00:00:01,000 --> 00:00:02,000\nRemote sidecar\n",
            }
            with mock.patch.dict(os.environ, env, clear=False):
                lib = cinema.CinemaLibrary(
                    env=env, state_dir=os.path.join(td, "state"), cache_dir=os.path.join(td, "cache"),
                    synthetic=False,
                )
                self.assertTrue(lib.prefer_remote_decode)
                self.assertEqual(lib.remote_ffmpeg, "rem-ffmpeg")
                service = cinema.CinemaService(lib)
                movies, status = service.refresh_catalog()
                self.assertEqual(len(movies), 1)
                self.assertIn("R510", status)
                movie = movies[0]
                self.assertEqual(movie.media_kind, "episode")
                self.assertEqual((movie.series, movie.season, movie.episode), ("Owner Show", 1, 2))
                self.assertEqual(movie.audio_tracks, ("aac eng 2ch",))
                self.assertEqual([t.id for t in movie.subtitle_tracks], ["sidecar:0", "embedded:3"])
                self.assertEqual(movie.video_codec, "h264")
                self.assertAlmostEqual(movie.duration, 3600.0)
                db_path = os.path.join(td, "state", "cinema.sqlite3")
                self.assertEqual(stat.S_IMODE(os.stat(db_path).st_mode) & 0o077, 0)
                # Path restriction rejects anything outside the approved root.
                with self.assertRaises(ValueError):
                    lib.validate_remote_path("/etc/passwd")
                # Unchanged files reuse SQLite metadata: no second FFprobe call.
                probe_calls = ssh_log.read_text().count("rem-ffprobe")
                self.assertEqual(probe_calls, 1)
                lib2 = cinema.CinemaLibrary(
                    env=env, state_dir=os.path.join(td, "state"), cache_dir=os.path.join(td, "cache"),
                    synthetic=False,
                )
                cached, _ = lib2.load_cached_catalog()
                self.assertEqual([m.movie_id for m in cached], [movie.movie_id])
                lib2.refresh()
                self.assertEqual(ssh_log.read_text().count("rem-ffprobe"), probe_calls)
                # Embedded subtitles extract remotely without fetching the movie.
                cues = service.load_subtitle_cues(movie, "embedded:3")
                self.assertEqual([c.text for c in cues], ["Remote embedded"])
                # On-demand playback prefers remote decode even without local FFmpeg.
                service.state.record_progress(movie.movie_id, 125.0, 3600.0, save=True)
                channel = CinemaChannel("cinema", 80, 30, service=service)
                self.assertTrue(channel.start_on_demand(movie.movie_id, resume=True))
                frame = Frame(80, 30)
                channel.draw(frame)
                self.assertTrue(channel._using_remote_decode)
                self.assertIsNone(channel._materialized_path)
                self.assertTrue(wait_until(lambda: channel.player_state == "live" and channel._player.latest_frame is not None, 3.0))
                channel.close()
                self.assertIsNone(channel._player)
                lines = [json.loads(line) for line in ssh_log.read_text().splitlines()]
                decode_cmd = next(
                    a[-1] for a in lines
                    if "rem-ffmpeg " in a[-1] and "-f srt" not in a[-1] and "rawvideo" in a[-1]
                )
                self.assertIn("nice -n 10 rem-ffmpeg", decode_cmd)
                tokens = shlex.split(decode_cmd)
                self.assertEqual(tokens[tokens.index("-i") + 1], remote_media)
                self.assertIn("-an", tokens)
                self.assertLess(tokens.index("-ss"), tokens.index("-i"))
                self.assertAlmostEqual(float(tokens[tokens.index("-ss") + 1]), 125.0, delta=0.5)
                self.assertFalse(any(
                    a[-1].startswith("cat ") and remote_media in a[-1]
                    for a in lines
                ))

    def test_optional_one_movie_whisper_caches_separately_and_labels_ai(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            media_dir = os.path.join(td, "media")
            os.makedirs(media_dir)
            media = Path(media_dir) / "Spoken Film.mp4"
            media.write_bytes(b"x")
            fake_ffmpeg = write_exe(
                str(Path(td) / "fake-ffmpeg"),
                "#!/usr/bin/env python3\n"
                "import os, re, sys, time\n"
                "args = sys.argv\n"
                "if 'rawvideo' in args:\n"
                "    vf = args[args.index('-vf') + 1]\n"
                "    w, h = map(int, re.search(r'scale=(\\d+):(\\d+)', vf).groups())\n"
                "    frame = bytes([50, 100, 150]) * (w * h)\n"
                "    while True:\n"
                "        try: os.write(1, frame)\n"
                "        except BrokenPipeError: break\n"
                "        time.sleep(0.1)\n"
                "else:\n"
                "    open(args[-1], 'wb').write(b'RIFFfakewav')\n",
            )
            whisper_log = Path(td) / "whisper.log"
            fake_whisper = write_exe(
                str(Path(td) / "fake-whisper"),
                "#!/usr/bin/env python3\n"
                "import os, sys\n"
                "open(os.environ['FAKE_WHISPER_LOG'], 'a').write('called\\n')\n"
                "args = sys.argv[1:]\n"
                "out = args[args.index('--output_dir') + 1]\n"
                "open(os.path.join(out, 'audio.srt'), 'w').write('1\\n00:00:01,000 --> 00:00:03,000\\nWhisper line\\n')\n",
            )
            env = {
                "CATFLIX_CINEMA_WHISPER": "1",
                "CATFLIX_WHISPER_CMD": fake_whisper,
                "CATFLIX_WHISPER_ARGS": "",
                "FAKE_WHISPER_LOG": str(whisper_log),
            }
            with mock.patch.dict(os.environ, env, clear=False):
                lib = cinema.CinemaLibrary(
                    env={}, state_dir=os.path.join(td, "state"), cache_dir=os.path.join(td, "cache"),
                    local_dir=media_dir, synthetic=False, ffmpeg=fake_ffmpeg,
                    probe_fn=lambda p: {"duration": 100.0, "subtitles": []},
                )
                service = CinemaService(lib)
                self.assertTrue(service.whisper_enabled)
                self.assertTrue(service.whisper_supported())
                movies, _ = service.refresh_catalog()
                movie = movies[0]
                self.assertEqual(service.subtitle_tracks(movie), [])
                transcript = service.transcribe_movie(movie)
                self.assertTrue(transcript.startswith(os.path.join(td, "state", "transcripts")))
                self.assertEqual(stat.S_IMODE(os.stat(transcript).st_mode) & 0o077, 0)
                self.assertIn("00:00:01,000 --> 00:00:03,000", Path(transcript).read_text())
                tracks = service.subtitle_tracks(movie)
                self.assertEqual([t.id for t in tracks], ["whisper:0"])
                self.assertEqual(tracks[0].kind, "whisper")
                self.assertIn("WHISPER", tracks[0].label.upper())
                self.assertIn("AUTOMATED", tracks[0].label.upper())
                self.assertEqual(service.subtitle_selection(movie), "whisper:0")
                cues = service.load_subtitle_cues(movie, "whisper:0")
                self.assertEqual([(c.text, c.kind) for c in cues], [("Whisper line", "whisper")])
                # Cached transcript is reused without launching Whisper again.
                calls = whisper_log.read_text().count("called")
                self.assertEqual(service.transcribe_movie(movie), transcript)
                self.assertEqual(whisper_log.read_text().count("called"), calls)
                # Synthetic test movies have no spoken audio and fail honestly.
                with self.assertRaises(RuntimeError):
                    service.transcribe_movie(cinema.synthetic_movies()[0])
                # Whisper captions carry the automated AI caption label in playback.
                channel = CinemaChannel("cinema", 80, 30, service=service, ffmpeg=fake_ffmpeg)
                self.assertTrue(channel.start_on_demand(movie.movie_id, from_beginning=True))
                frame = Frame(80, 30)
                channel.draw(frame)
                self.assertTrue(wait_until(lambda: bool(channel.caption_manager.ai_cues), 3.0))
                self.assertEqual(channel.caption_manager.label, "AI CAPTIONS (WHISPER)")
                self.assertEqual(channel.caption_manager.movie_cues, [])
                self.assertEqual(channel.caption_manager.ai_cues[0].text, "Whisper line")
                channel.close()

    @staticmethod
    def _fetch_expect_error(client: cinema.SshCinemaClient, remote: str, dest: str, errors: list) -> None:
        try:
            client.fetch_file(remote, dest)
        except Exception as exc:
            errors.append(str(exc))


class CinemaChannelTests(unittest.TestCase):
    def test_channel_construction_and_update_do_not_start_decoder(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            with mock.patch("live_video.LiveVideoPlayer.__init__", side_effect=AssertionError("decoder must not start")):
                channel = CinemaChannel("cinema", 80, 30, service=temp_service(td))
                channel.update(1.0)
                self.assertIsNone(channel._player)
                channel.close()

    def test_synthetic_broadcast_playback_captions_and_slate(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = temp_service(td)
            base = cinema.CINEMA_EPOCH + 40.0
            with mock.patch("channels.cinema.time.time", return_value=base):
                channel = CinemaChannel("cinema", 80, 30, service=service)
                frame = Frame(80, 30)
                channel.draw(frame)
                self.assertTrue(channel._started)
                self.assertIsNotNone(channel._player)
                self.assertTrue(wait_until(lambda: channel._player is not None and channel._player.latest_frame is not None, 2.0))
                channel.update(0.05)
                frame.clear()
                channel.draw(frame)
                text = frame.to_text()
                self.assertGreater(frame.nonblank(), 1000)
                self.assertIn("CC MOVIE SUBTITLES", text)
                self.assertIn("SYNTHETIC TEST FOOTAGE", text)
                movie = channel.current_movie
                self.assertIsNotNone(movie)
                slot = service.slot_at(base)
                self.assertEqual(movie.movie_id, slot.movie.movie_id)
                self.assertFalse(channel.on_demand)
                self.assertGreater(channel.video_position, 0.0)
                pos = channel.video_time
                active = channel.caption_manager.active_cue(pos)
                self.assertIsNotNone(active)
                self.assertLessEqual(active.start, pos)
                self.assertLess(active.end, pos + 9.0)
                # Bottom caption rows are reserved for the movie subtitle label.
                self.assertIn("CC MOVIE SUBTITLES", frame.row_text(26))
                self.assertTrue(any(frame.row_text(y).strip() for y in range(26, 30)))
                # Close stops the in-process decoder.
                player = channel._player
                channel.close()
                self.assertIsNone(channel._player)
                self.assertEqual(player.state, "closed")
                self.assertTrue(channel._closed)

    def test_original_station_ident_movie_intro_and_intermission_slates(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = temp_service(td)
            movies = service.movies()
            slot = service.scheduler.slot_at(cinema.CINEMA_EPOCH + 40.0, movies)
            self.assertIsNotNone(slot)
            self.assertAlmostEqual(slot.end_ts - slot.start_ts, slot.feature_seconds + 30.0, places=3)
            base = slot.start_ts + slot.feature_seconds
            channel = CinemaChannel("cinema", 80, 30, service=service)
            frame = Frame(80, 30)
            with mock.patch("channels.cinema.time.time", return_value=base + 2.0):
                channel.draw(frame)
                text = frame.to_text()
                self.assertIn("ORIGINAL STATION IDENT", text)
                self.assertIn("MATTFLIX CINEMA", text)
                self.assertIsNone(channel._player)
            with mock.patch("channels.cinema.time.time", return_value=base + 9.0):
                frame.clear()
                channel.draw(frame)
                text = frame.to_text()
                self.assertIn("MOVIE INTRODUCTION", text)
                self.assertIn("UP NEXT", text)
                self.assertIsNone(channel._player)
            with mock.patch("channels.cinema.time.time", return_value=base + 20.0):
                frame.clear()
                channel.draw(frame)
                text = frame.to_text()
                self.assertIn("INTERMISSION", text)
                self.assertIn("UP NEXT:", text)
                self.assertIsNone(channel._player)
            channel.close()

    def test_ffmpeg_movie_decoder_subprocess_is_terminated_on_close(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            media_dir = os.path.join(td, "media")
            os.makedirs(media_dir)
            Path(media_dir, "Local.mp4").write_bytes(b"x")
            log = Path(td) / "ffmpeg.log"
            pidfile = Path(td) / "ffmpeg.pid"
            fake_ffmpeg = write_exe(
                str(Path(td) / "fake-ffmpeg"),
                "#!/usr/bin/env python3\n"
                "import json, os, re, signal, sys, time\n"
                "open(os.environ['FAKE_FFMPEG_LOG'], 'a').write(json.dumps(sys.argv) + '\\n')\n"
                "if 'rawvideo' not in sys.argv:\n"
                "    sys.stdout.write('1\\n00:00:01,000 --> 00:00:02,000\\nFake embedded\\n'); sys.exit(0)\n"
                "pid = os.getpid()\n"
                "open(os.environ['FAKE_FFMPEG_PID'], 'w').write(str(pid))\n"
                "vf = sys.argv[sys.argv.index('-vf') + 1]\n"
                "w, h = map(int, re.search(r'scale=(\\d+):(\\d+)', vf).groups())\n"
                "frame = bytes([80, 160, 240]) * (w * h)\n"
                "while True:\n"
                "    try:\n"
                "        os.write(1, frame)\n"
                "    except BrokenPipeError:\n"
                "        break\n"
                "    time.sleep(1.0 / 12.0)\n",
            )
            lib = cinema.CinemaLibrary(
                env={}, state_dir=os.path.join(td, "state"), cache_dir=os.path.join(td, "cache"),
                local_dir=media_dir, synthetic=False, ffmpeg=fake_ffmpeg,
                probe_fn=lambda p: {"duration": 600.0, "video": {"codec_name": "h264"}, "subtitles": [
                    {"stream_index": 2, "codec_name": "subrip", "language": "eng"},
                ]},
            )
            service = CinemaService(lib)
            env = {"FAKE_FFMPEG_LOG": str(log), "FAKE_FFMPEG_PID": str(pidfile)}
            with mock.patch.dict(os.environ, env, clear=False):
                channel = CinemaChannel("cinema", 80, 30, service=service, ffmpeg=fake_ffmpeg)
                frame = Frame(80, 30)
                channel.draw(frame)
                self.assertTrue(wait_until(lambda: pidfile.exists() and channel.player_state == "live", 3.0))
                self.assertTrue(wait_until(lambda: len(channel.caption_manager.movie_cues) > 0, 2.0))
                channel.update(0.1)
                frame.clear()
                channel.draw(frame)
                self.assertIn("CC MOVIE SUBTITLES", frame.to_text())
                self.assertEqual(channel.caption_manager.movie_cues[0].text, "Fake embedded")
                self.assertGreater(frame.nonblank(), 100)
                pid = int(pidfile.read_text())
                os.kill(pid, 0)
                logged = [json.loads(line) for line in log.read_text().splitlines()]
                raw_args = next(args for args in logged if "rawvideo" in args)
                self.assertIn("-an", raw_args)
                self.assertLess(raw_args.index("-ss"), raw_args.index("-i"))
                self.assertNotIn("-reconnect", raw_args)
                channel.close()
                self.assertTrue(wait_until(lambda: not self._pid_alive(pid), 2.0))
                self.assertIsNone(channel._player)

    @staticmethod
    def _pid_alive(pid: int) -> bool:
        try:
            os.kill(pid, 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            return True

    def test_wall_clock_recalculation_after_channel_return(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = temp_service(td)
            movies = service.movies()
            base = cinema.CINEMA_EPOCH + 40.0
            first_slot = service.scheduler.slot_at(base, movies)
            self.assertIsNotNone(first_slot)
            frame = Frame(80, 30)
            with mock.patch("channels.cinema.time.time", return_value=base):
                channel = CinemaChannel("cinema", 80, 30, service=service)
                channel.draw(frame)
                self.assertEqual(channel.current_movie.movie_id, first_slot.movie.movie_id)
                self.assertAlmostEqual(channel._base_position, first_slot.offset, places=3)
                channel.close()
            # Tuning back near the start of the next movie recalculates offset.
            return_time = first_slot.end_ts + 2.5
            with mock.patch("channels.cinema.time.time", return_value=return_time):
                slot = service.scheduler.slot_at(return_time, movies)
                channel2 = CinemaChannel("cinema", 80, 30, service=service)
                channel2.draw(frame)
                self.assertEqual(channel2.current_movie.movie_id, slot.movie.movie_id)
                self.assertAlmostEqual(channel2._base_position, slot.offset, places=2)
                self.assertAlmostEqual(channel2._base_position, 2.5, places=2)
                channel2.close()

    def test_guide_open_suspends_cinema_and_resume_restarts_lazily(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = temp_service(td)
            app, ctrl, renderer, _ = make_app("cinema", service=service)
            frame = renderer.frame
            frame.clear()
            app.render(frame)
            cinema_channel = ctrl.current
            self.assertTrue(cinema_channel._started)
            self.assertIsNotNone(cinema_channel._player)
            app.open_guide()
            self.assertIsNone(cinema_channel._player)
            self.assertTrue(cinema_channel._suspended)
            frame.clear()
            app.render(frame)
            self.assertIn("CHANNEL GUIDE", frame.to_text())
            self.assertIsNone(cinema_channel._player)
            app.close_guide()
            self.assertFalse(cinema_channel._suspended)
            self.assertIsNone(cinema_channel._player)
            frame.clear()
            app.render(frame)
            self.assertIsNotNone(cinema_channel._player)
            ctrl.close()
            cinema_channel.close()

    def test_rapid_switching_closes_previous_cinema_decoder(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = temp_service(td)
            app, ctrl, renderer, _ = make_app("cinema", service=service)
            frame = renderer.frame
            frame.clear()
            app.render(frame)
            old = ctrl.current
            self.assertIsNotNone(old._player)
            app._tune("mice")
            self.assertIsNone(old._player)
            self.assertIsNotNone(ctrl.pending)
            ctrl.update(0.7)
            self.assertTrue(old._closed)
            app._tune("cinema")
            pending_cinema = ctrl.pending
            self.assertIsNotNone(pending_cinema)
            ctrl.update(0.7)
            self.assertIs(ctrl.current, pending_cinema)
            self.assertFalse(pending_cinema._closed)
            ctrl.close()
            self.assertTrue(pending_cinema._closed)

    def test_seek_subtitles_and_play_from_beginning(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = temp_service(td)
            channel = CinemaChannel("cinema", 80, 30, service=service)
            movie = service.find_movie("synthetic-signal")
            self.assertIsNotNone(movie)
            self.assertTrue(channel.start_on_demand(movie.movie_id, from_beginning=True))
            frame = Frame(80, 30)
            channel.draw(frame)
            self.assertTrue(pump_until(channel, frame, lambda: channel.player_state == "live" and channel.video_position > 0.1))
            self.assertTrue(channel.on_demand)
            start_pos = channel.video_position
            # Cycle subtitles: synthetic track -> off -> synthetic.
            self.assertEqual(channel._subtitle_track_id, "synthetic:0")
            self.assertTrue(channel.handle_key(ord("t")))
            self.assertEqual(channel._subtitle_track_id, "off")
            self.assertEqual(channel.caption_label, "CAPTIONS UNAVAILABLE")
            self.assertTrue(channel.handle_key(ord("t")))
            self.assertTrue(wait_until(lambda: len(channel.caption_manager.movie_cues) > 0, 2.0))
            self.assertEqual(channel.caption_label, "CC MOVIE SUBTITLES")
            self.assertEqual(service.state.get_subtitle(movie.movie_id), "synthetic:0")
            # Seek forward 10 seconds; playback restarts and captions follow clock.
            self.assertTrue(channel.handle_key(ord(".")))
            self.assertTrue(channel.on_demand)
            self.assertAlmostEqual(channel._base_position, start_pos + 10.0, delta=1.5)
            self.assertTrue(pump_until(channel, frame, lambda: channel.player_state == "live" and channel.video_position > channel._base_position))
            active = channel.caption_manager.active_cue(channel.video_time)
            self.assertIsNotNone(active)
            self.assertLessEqual(active.start, channel.video_time + 0.05)
            self.assertLessEqual(channel.video_time, active.end + 1.0)
            # B restarts from the beginning in on-demand mode.
            self.assertTrue(channel.handle_key(ord("b")))
            self.assertAlmostEqual(channel._base_position, 0.0, places=3)
            self.assertTrue(pump_until(channel, frame, lambda: channel.player_state == "live" and channel.video_position > 0.0))
            channel.close()

    def test_on_demand_suspend_resume_saves_position(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = temp_service(td)
            channel = CinemaChannel("cinema", 80, 30, service=service)
            movie = service.find_movie("synthetic-garden")
            self.assertTrue(channel.start_on_demand(movie.movie_id, from_beginning=True))
            frame = Frame(80, 30)
            channel.draw(frame)
            self.assertTrue(pump_until(channel, frame, lambda: channel.player_state == "live" and channel.video_position > 0.15))
            before = channel.video_position
            self.assertGreater(before, 0.1)
            channel.suspend()
            self.assertIsNone(channel._player)
            saved = service.state.position(movie.movie_id)
            self.assertGreater(saved, 0.1)
            self.assertAlmostEqual(saved, before, delta=0.6)
            channel.resume()
            frame.clear()
            channel.draw(frame)
            self.assertAlmostEqual(channel._base_position, saved, delta=0.2)
            channel.close()

    def test_on_demand_ended_slate_and_replay(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = temp_service(td)
            track = cinema.SubtitleTrack(
                id="synthetic:0", kind="synthetic", label="Synthetic English", format="builtin", language="en"
            )
            movie = cinema.MovieEntry(
                movie_id="short-test", title="Synthetic Short Test", path="synthetic://short-test",
                source="synthetic", duration=9.0, metadata_known=True,
                subtitle_tracks=(track,), genres=("cinema",),
            )
            service._movies = [movie]
            service.state.record_progress(movie.movie_id, 8.6, 9.0, save=True)
            channel = CinemaChannel("cinema", 80, 30, service=service)
            self.assertTrue(channel.start_on_demand(movie.movie_id, resume=True))
            frame = Frame(80, 30)
            channel.draw(frame)
            self.assertTrue(pump_until(channel, frame, lambda: channel._ended_on_demand, 3.0))
            frame.clear()
            channel.draw(frame)
            text = frame.to_text()
            self.assertIn("MOVIE ENDED", text)
            self.assertIn("PLAY FROM BEGINNING", text)
            self.assertTrue(service.state.is_finished(movie.movie_id))
            # Replay from beginning restarts on-demand playback.
            self.assertTrue(channel.handle_key(ord("b")))
            self.assertAlmostEqual(channel._base_position, 0.0, places=3)
            self.assertTrue(pump_until(channel, frame, lambda: channel.player_state == "live" and channel.video_position > 0.0, 3.0))
            self.assertFalse(channel._ended_on_demand)
            channel.close()

    def test_cinema_slate_compact_and_ascii_safe(self) -> None:
        info = cinema.CINEMA_CHANNEL_META_BY_KEY["cinema"]
        for w, h in ((80, 30), (40, 12), (20, 6), (6, 4)):
            for ascii_only in (False, True):
                frame = Frame(w, h, ascii_only)
                draw_cinema_slate(
                    frame, info, "READING LIBRARY", "SYNTHETIC TEST FOOTAGE", 1.2,
                    connecting=True, movie_title="Synthetic Test", ascii_only=ascii_only,
                )
                self.assertGreater(frame.nonblank(), 0, (w, h, ascii_only))
                if ascii_only:
                    self.assertTrue(all(ord(ch) < 128 for ch in frame.chars))


class CinemaBrowserIntegrationTests(unittest.TestCase):
    def test_browser_is_decoder_free_and_supports_browse_play_favorite_subtitles(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = temp_service(td)
            with mock.patch("live_video.LiveVideoPlayer.__init__", side_effect=AssertionError("decoder must not start")):
                browser = CinemaBrowser(service)
                browser.open()
                frame = Frame(80, 30)
                browser.render(frame)
                text = frame.to_text()
                self.assertIn("ON-DEMAND MOVIE BROWSER", text)
                self.assertIn("Synthetic", text)
                # Search entry.
                browser.handle_key(ord("/"))
                for ch in "tram":
                    browser.handle_key(ord(ch))
                # OK inserts the currently focused key. Search is submitted
                # only after moving focus to the visible Search action.
                for _ in range(len(browser.on_screen_keyboard._rows_with_actions()) - 1):
                    browser.handle_key(curses.KEY_DOWN)
                browser.handle_key(10)
                self.assertEqual(browser.section, "search")
                self.assertEqual(len(browser.items()), 1)
                self.assertIn("Midnight Tram", browser.items()[0].title)
                # Favorite and subtitle cycle.
                movie = browser.selected_movie()
                self.assertIsNotNone(movie)
                browser.handle_key(ord("f"))
                self.assertTrue(service.state.is_favorite(movie.movie_id))
                old_sub = service.state.get_subtitle(movie.movie_id)
                browser.handle_key(ord("s"))
                self.assertNotEqual(service.state.get_subtitle(movie.movie_id), old_sub)
                # Enter returns play action; B returns from-beginning action.
                action = browser.handle_key(10)
                self.assertEqual(action["action"], "play")
                self.assertFalse(action["from_beginning"])
                action_b = browser.handle_key(ord("b"))
                self.assertEqual(action_b["action"], "play")
                self.assertTrue(action_b["from_beginning"])
                # Tabs: resume/recent/favorites and Escape close.
                browser.handle_key(ord("4"))
                self.assertEqual(browser.section, "favorites")
                self.assertEqual([m.movie_id for m in browser.items()], [movie.movie_id])
                self.assertEqual(browser.handle_key(27), {"action": "close"})
                # Spotlight navigation maps to the same actions.
                browser.handle_spotlight("next")
                browser.handle_spotlight("back")
                self.assertEqual(browser.handle_spotlight("pointer_single")["action"], "play")
                browser.handle_spotlight("pointer_double")

    def test_app_guide_o_opens_browser_and_play_enters_on_demand_cinema(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = temp_service(td)
            app, ctrl, renderer, _ = make_app("mice", service=service, guide_open=True, playback_mode="ascii")
            items = app.guide_items()
            app.guide_selected = next(i for i, item in enumerate(items) if item["key"] == "cinema")
            frame = renderer.frame
            frame.clear()
            app.render(frame)
            self.assertIn("BROWSE ON-DEMAND", frame.to_text())
            app.handle_key(ord("o"))
            self.assertIsNotNone(app.cinema_browser)
            self.assertFalse(app.guide_open)
            frame.clear()
            app.render(frame)
            self.assertIn("ON-DEMAND MOVIE BROWSER", frame.to_text())
            # Select synthetic-signal and play from beginning with Shift+B.
            browser = app.cinema_browser
            browser._set_section("all")
            target = next((i for i, m in enumerate(browser.items()) if m.movie_id == "synthetic-signal"), 0)
            browser.selected = target
            app.handle_key(ord("B"))
            self.assertIsNone(app.cinema_browser)
            self.assertEqual(ctrl.channel_key, "cinema")
            target_channel = ctrl.pending or ctrl.current
            self.assertTrue(target_channel.on_demand)
            self.assertEqual(target_channel._manual_movie_id, "synthetic-signal")
            self.assertAlmostEqual(target_channel._base_position, 0.0, places=3)
            ctrl.update(0.7)
            frame.clear()
            app.render(frame)
            self.assertTrue(wait_until(lambda: target_channel.player_state == "live" and target_channel._player.latest_frame is not None, 2.0))
            self.assertEqual(target_channel.current_movie.movie_id, "synthetic-signal")
            app.handle_key(ord("o"))
            self.assertIsNotNone(app.cinema_browser)
            self.assertIsNone(target_channel._player)
            self.assertTrue(target_channel._suspended)
            # Esc closes browser and resumes the on-demand movie.
            app.handle_key(27)
            self.assertIsNone(app.cinema_browser)
            frame.clear()
            app.render(frame)
            self.assertIsNotNone(target_channel._player)
            ctrl.close()
            target_channel.close()

    def test_spotlight_browser_navigation_selects_and_plays_movie(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = temp_service(td)
            app, ctrl, renderer, _ = make_app("mice", service=service, playback_mode="ascii")
            app.open_cinema_browser()
            self.assertIsNotNone(app.cinema_browser)
            app._handle_spotlight_action(SimpleNamespace(kind="next"))
            app._handle_spotlight_action(SimpleNamespace(kind="back"))
            app._handle_spotlight_action(SimpleNamespace(kind="pointer_double"))
            app._handle_spotlight_action(SimpleNamespace(kind="pointer_single"))
            self.assertIsNone(app.cinema_browser)
            self.assertEqual(ctrl.channel_key, "cinema")
            target = ctrl.pending or ctrl.current
            self.assertTrue(target.on_demand)
            ctrl.close()

    def test_opening_browser_on_playing_cinema_stops_decoder(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            service = temp_service(td)
            app, ctrl, renderer, _ = make_app("cinema", service=service)
            frame = renderer.frame
            frame.clear()
            app.render(frame)
            channel = ctrl.current
            self.assertIsNotNone(channel._player)
            app.handle_key(ord("o"))
            self.assertIsNotNone(app.cinema_browser)
            self.assertIsNone(channel._player)
            self.assertTrue(channel._suspended)
            app.handle_key(27)
            self.assertIsNone(app.cinema_browser)
            frame.clear()
            app.render(frame)
            self.assertIsNotNone(channel._player)
            ctrl.close()
            channel.close()


class CinemaConfigAndGenreTests(unittest.TestCase):
    def test_private_config_sets_r510_library_and_env_wins(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            config = os.path.join(td, "cinema.json")
            Path(config).write_text(json.dumps({
                "ssh_host": "r510",
                "remote_root": "/srv/storage/MBMovies/MBDownload",
                "decode_mode": "auto",
            }), encoding="utf-8")
            lib = cinema.CinemaLibrary(
                env={"CATFLIX_CINEMA_CONFIG": config},
                state_dir=os.path.join(td, "state"), cache_dir=os.path.join(td, "cache"),
            )
            self.assertEqual(lib.mode, "ssh")
            self.assertEqual(lib.ssh_client.host, "r510")
            self.assertEqual(lib.remote_root, "/srv/storage/MBMovies/MBDownload")
            self.assertEqual(lib.decode_mode, "auto")
            # Environment variables override the private config file.
            lib2 = cinema.CinemaLibrary(
                env={
                    "CATFLIX_CINEMA_CONFIG": config,
                    "CATFLIX_CINEMA_SSH_HOST": "other-host",
                    "CATFLIX_CINEMA_REMOTE_ROOT": "/srv/other",
                    "CATFLIX_CINEMA_DECODE_MODE": "local",
                },
                state_dir=os.path.join(td, "state"), cache_dir=os.path.join(td, "cache"),
            )
            self.assertEqual(lib2.ssh_client.host, "other-host")
            self.assertEqual(lib2.remote_root, "/srv/other")
            self.assertEqual(lib2.decode_mode, "local")
            # A plain env mapping without CATFLIX_CINEMA_CONFIG stays isolated.
            lib3 = cinema.CinemaLibrary(
                env={}, state_dir=os.path.join(td, "state"),
                cache_dir=os.path.join(td, "cache"), synthetic=True,
            )
            self.assertEqual(lib3.remote_root, "")
            self.assertEqual(lib3.mode, "synthetic")

    def test_runtime_catalog_ignores_apple_double_and_backup_paths(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            lib = cinema.CinemaLibrary(
                env={}, state_dir=os.path.join(td, "state"), cache_dir=os.path.join(td, "cache"),
                remote_root="/srv/movies", synthetic=False,
            )
            good = "/srv/movies/Owner Film (2020).mp4"
            entries = [
                (good, 100, 10.0),
                ("/srv/movies/._Owner Film (2020).mp4", 4096, 10.0),
                ("/srv/movies/Migration Backups/Old Film (2010).mp4", 100, 10.0),
            ]
            movies = lib._refresh_entries(
                "ssh", entries, probe_media_fn=lambda path: {
                    "duration": 5400.0, "video": {"codec_name": "h264"},
                },
            )
            self.assertEqual([m.path for m in movies], [good])
            cached, _status = lib.load_cached_catalog()
            self.assertEqual([m.path for m in cached], [good])
            lib.close()

    def test_verified_genres_persist_to_both_catalogs_and_virtual_channels(self) -> None:
        from tests.test_media_catalog import build_fixture_library

        with tempfile.TemporaryDirectory() as td:
            root = build_fixture_library(td)
            lib = cinema.CinemaLibrary(
                env={}, state_dir=os.path.join(td, "state"), cache_dir=os.path.join(td, "cache"),
                local_dir=root, synthetic=False,
                probe_fn=lambda path: {"duration": 1800.0, "video": {"codec_name": "h264"}},
            )
            service = CinemaService(lib)
            movies, _status = service.refresh_catalog()
            movie = next(m for m in movies if m.media_kind == "movie")
            service.set_movie_genres(movie, ("Science Fiction", "Drama", "drama"))
            updated = service.find_movie(movie.movie_id)
            self.assertIn("sci-fi", updated.genres)
            self.assertIn("Drama", updated.genres)
            self.assertEqual(updated.genres.count("Drama"), 1)
            # Both the private runtime catalog and the series/movie catalog keep it.
            row = lib._connect_db().execute(
                "SELECT genres FROM media WHERE movie_id = ?", (movie.movie_id,),
            ).fetchone()
            self.assertIn("sci-fi", json.loads(str(row["genres"])))
            catalog_row = service.media_catalog.connect().execute(
                "SELECT genres FROM media WHERE movie_id = ?", (movie.movie_id,),
            ).fetchone()
            self.assertIn("sci-fi", json.loads(str(catalog_row["genres"])))
            # Verified Sci-Fi metadata now schedules the Sci-Fi virtual channel.
            now = cinema.CINEMA_EPOCH + 100.0
            slot = service.slot_at(now, "cinema_scifi")
            self.assertIsNotNone(slot)
            self.assertEqual(slot.movie.movie_id, movie.movie_id)
            service.media_catalog.close()
            lib.close()


if __name__ == "__main__":
    unittest.main()

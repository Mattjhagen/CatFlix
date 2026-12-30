"""V2.5 tests for the reusable live ASCII video engine and public resolvers.

Uses only the local synthetic source, parsing fixtures and tiny fake
subprocesses.  No network, real FFmpeg, Whisper or physical console is needed.
"""

from __future__ import annotations

import os
import stat
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import live_sources
import live_video
from engine import DEFAULT, Frame


def wait_until(predicate, timeout: float = 3.0, interval: float = 0.01):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = predicate()
        if result:
            return result
        time.sleep(interval)
    return predicate()


class RendererAndAsciiTests(unittest.TestCase):
    def test_synthetic_render_at_80x30_uses_true_black_and_luminance_ramp(self) -> None:
        settings = live_video.LiveRenderSettings()
        renderer = live_video.AsciiRenderer(settings)
        cols, rows = 80, 30
        content_rows = renderer.content_rows(rows)
        self.assertEqual(content_rows, 26)
        pw, ph = renderer.pixel_dimensions(cols, content_rows)
        self.assertEqual((pw, ph), (80, 52))
        source = live_video.SyntheticVideoSource(pw, ph)
        raw = source.frame_at(1.25)
        a = renderer.render(raw, pw, ph, cols, content_rows, timestamp=1.25)
        b = renderer.render(source.frame_at(2.0), pw, ph, cols, content_rows, timestamp=2.0)
        self.assertEqual((a.width, a.height), (80, 26))
        self.assertEqual(len(a.chars), 80 * 26)
        self.assertNotEqual(a.chars, b.chars)
        allowed = set(live_video.LUMINANCE_RAMP)
        self.assertTrue(set(a.chars).issubset(allowed))
        self.assertGreater(sum(1 for ch in a.chars if ch != " "), 500)
        self.assertIn("@", "".join(a.chars) + "".join(b.chars))
        ansi = a.to_ansi()
        self.assertTrue(ansi.startswith("\x1b[0m\x1b[40m"))
        self.assertIn("\x1b[38;2;", ansi)
        gray = a.to_ansi(color=False)
        self.assertIn("\x1b[97m", gray)
        self.assertNotIn("\x1b[38;2;", gray)
        # Style IDs are valid MattFlix palette styles (no background fills).
        self.assertTrue(all(style != DEFAULT or ch == " " for ch, style in zip(a.chars, a.styles)))

    def test_grayscale_mode_has_no_colour_and_brightness_contrast_change_output(self) -> None:
        source = live_video.SyntheticVideoSource(40, 20)
        raw = source.frame_at(0.7)
        gray = live_video.AsciiRenderer(live_video.LiveRenderSettings(color=False)).render(
            raw, 40, 20, 40, 10, timestamp=0.7,
        )
        self.assertTrue(all(style in (live_video.WHITE, live_video.SKY) for style in gray.styles))
        base = live_video.AsciiRenderer(live_video.LiveRenderSettings()).render(raw, 40, 20, 40, 10)
        bright = live_video.AsciiRenderer(live_video.LiveRenderSettings(brightness=40)).render(raw, 40, 20, 40, 10)
        dark = live_video.AsciiRenderer(live_video.LiveRenderSettings(brightness=-60)).render(raw, 40, 20, 40, 10)
        self.assertGreater(sum(1 for ch in bright.chars if ch != " "), sum(1 for ch in dark.chars if ch != " "))
        high_contrast = live_video.AsciiRenderer(live_video.LiveRenderSettings(contrast=80)).render(raw, 40, 20, 40, 10)
        self.assertNotEqual(base.chars, high_contrast.chars)

    def test_aspect_correction_for_16_9_and_portrait_sources(self) -> None:
        self.assertEqual(live_video.aspect_corrected_dimensions(1920, 1080, 80, 26), (80, 22))
        self.assertEqual(live_video.aspect_corrected_dimensions(1080, 1920, 80, 26), (29, 26))
        self.assertIn("force_original_aspect_ratio=decrease", live_video.AsciiRenderer.ffmpeg_video_filter(80, 52))
        self.assertIn("color=black", live_video.AsciiRenderer.ffmpeg_video_filter(80, 52))

    def test_ffmpeg_command_is_bounded_hls_direct_and_has_no_gui_requirement(self) -> None:
        cmd = live_video.build_ffmpeg_command("https://example.test/live/master.m3u8", 80, 52, fps=10, ffmpeg="/usr/bin/ffmpeg")
        self.assertEqual(cmd[0], "/usr/bin/ffmpeg")
        self.assertIn("-reconnect", cmd)
        self.assertIn("-flags", cmd)
        joined = " ".join(cmd)
        self.assertIn("fps=10", joined)
        self.assertIn("rawvideo", joined)
        self.assertIn("rgb24", joined)
        self.assertNotIn("x11", joined.lower())
        self.assertNotIn("sdl", joined.lower())
        direct = live_video.build_ffmpeg_command("/tmp/video.mp4", 80, 52, fps=60, ffmpeg="/usr/bin/ffmpeg")
        self.assertIn("fps=12", " ".join(direct))
        self.assertNotIn("-reconnect", direct)

    def test_renderer_performance_is_suitable_for_terminal_loop(self) -> None:
        renderer = live_video.AsciiRenderer()
        source = live_video.SyntheticVideoSource(80, 52)
        started = time.perf_counter()
        for i in range(30):
            renderer.render(source.frame_at(i * 0.1), 80, 52, 80, 26, timestamp=i * 0.1)
        elapsed = time.perf_counter() - started
        # 30 frames per second is far below the Eco 12 FPS budget even on a
        # slow machine; the adaptive loop also limits work to 8-12 FPS.
        self.assertLess(elapsed, 5.0)


class CaptionTests(unittest.TestCase):
    def test_webvtt_and_srt_parsing_and_wrapping(self) -> None:
        vtt = (
            "WEBVTT\n\n"
            "NOTE comment\n\n"
            "00:00:01.000 --> 00:00:04.500 align:start\n"
            "<v Speaker>Hello world, this is a long caption that must wrap cleanly "
            "across several reserved terminal rows without inventing words.</v>\n\n"
            "00:00:05.000 --> 00:00:08.000\nSecond line.\n"
        )
        cues = live_video.parse_webvtt(vtt)
        self.assertEqual(len(cues), 2)
        self.assertEqual(cues[0].kind, "broadcaster")
        self.assertNotIn("<v", cues[0].text)
        self.assertGreaterEqual(len(live_video.textwrap.wrap(cues[0].text, width=30)), 4)
        mgr = live_video.CaptionManager()
        mgr.set_broadcaster_cues(cues)
        self.assertEqual(mgr.mode, "broadcaster")
        self.assertEqual(mgr.label, live_video.CAPTION_LABEL_BROADCASTER)
        lines, label, _style = mgr.lines_at(2.0, width=30, max_lines=3)
        self.assertEqual(label, "CC BROADCASTER")
        self.assertEqual(len(lines), 3)
        self.assertTrue(all(len(line) <= 30 for line in lines))
        self.assertEqual(mgr.active_cue(6.0).text, "Second line.")
        self.assertIsNone(mgr.active_cue(9.0))
        srt = "1\n00:00:00,500 --> 00:00:02,000\nSRT caption\n"
        srt_cues = live_video.parse_captions(srt)
        self.assertEqual(len(srt_cues), 1)
        self.assertAlmostEqual(srt_cues[0].start, 0.5)

    def test_caption_labels_broadcaster_ai_and_unavailable(self) -> None:
        broadcaster = live_video.CaptionManager()
        broadcaster.set_broadcaster_cues([live_video.Cue(0, 5, "Broadcaster words", "broadcaster")])
        ai = live_video.CaptionManager()
        ai.mark_unavailable("No broadcaster CC")
        ai.set_ai_cues([live_video.Cue(0, 5, "AI words", "whisper")])
        unavailable = live_video.CaptionManager()
        unavailable.mark_unavailable("No captions")
        self.assertEqual(broadcaster.label, "CC BROADCASTER")
        self.assertEqual(ai.label, "AI CAPTIONS (WHISPER)")
        self.assertEqual(unavailable.label, "CAPTIONS UNAVAILABLE")
        self.assertEqual(broadcaster.active_cue(1).text, "Broadcaster words")
        self.assertEqual(ai.active_cue(1).text, "AI words")
        # A configured broadcaster caption source stays broadcaster-preferring
        # when AI cues arrive; broadcaster captions always win.
        broadcaster.set_ai_cues([live_video.Cue(0, 5, "AI words", "whisper")])
        self.assertEqual(broadcaster.label, "CC BROADCASTER")
        self.assertEqual(broadcaster.active_cue(1).text, "Broadcaster words")

    def test_bottom_three_to_four_rows_reserved_and_true_black(self) -> None:
        self.assertEqual(live_video.caption_rows_for_height(30), 4)
        self.assertEqual(live_video.caption_rows_for_height(24), 4)
        self.assertEqual(live_video.caption_rows_for_height(14), 3)
        self.assertEqual(live_video.caption_rows_for_height(8), 0)
        mgr = live_video.CaptionManager()
        mgr.set_broadcaster_cues([
            live_video.Cue(0, 10, "A readable subtitle that wraps over the available lines " * 2, "broadcaster")
        ])
        frame = Frame(80, 30)
        for y in range(26, 30):
            for x in range(80):
                frame.put(x, y, "X", live_video.YELLOW)
        live_video.draw_caption_area(frame, mgr, 1.0, ascii_only=False)
        self.assertIn("CC BROADCASTER", frame.row_text(26))
        # No old content remains in the reserved area; caption styles are the
        # flat foreground-only live styles (foreground styles never paint a
        # coloured background; the terminal background stays true black).
        allowed_styles = (DEFAULT, live_video.YELLOW, live_video.WHITE, live_video.DIM)
        for y in range(26, 30):
            for x in range(80):
                self.assertNotEqual(frame.chars[y * 80 + x], "X")
                self.assertIn(frame.styles[y * 80 + x], allowed_styles)
        self.assertIn("subtitle", frame.to_text().lower())
        unavailable = Frame(80, 30)
        live_video.draw_caption_area(unavailable, live_video.CaptionManager(mode="unavailable"), 1.0)
        text = unavailable.to_text()
        self.assertIn("CAPTIONS UNAVAILABLE", text)
        self.assertIn("NO BROADCASTER CC", text)


class SourceResolverTests(unittest.TestCase):
    def test_house_only_returns_live_broadcast_and_prefers_east_feed_and_captions(self) -> None:
        archived = [{
            "isLiveBroadcast": "False",
            "asset": {"files": [{"type": "HLS", "url": "https://example.test/archive.m3u8"}]},
        }]
        self.assertIsNone(live_sources.parse_house_broadcast(archived))
        events = [{
            "isLiveBroadcast": "True",
            "asset": {"files": [
                {"type": "HLS", "url": "https://example.test/west.m3u8#t=10"},
                {"type": "HLS", "url": "https://example.test/east.m3u8#t=10"},
                {"type": "WEBVTT", "url": "https://example.test/east.vtt"},
            ]},
        }]
        source = live_sources.parse_house_broadcast(events)
        self.assertIsNotNone(source)
        self.assertEqual(source.url, "https://example.test/east.m3u8")
        self.assertEqual(source.captions_url, "https://example.test/east.vtt")
        self.assertEqual(source.caption_kind, "broadcaster")

    def test_senate_schedule_builds_official_stv_hls_only_for_stv_filename(self) -> None:
        schedule = {"floorProceedings": [{
            "convenedSessionStream": "https://www.senate.gov/isvp/?comm=stv&filename=stv-2026-12-27-001"
        }]}
        source = live_sources.parse_senate_schedule(schedule)
        self.assertIsNotNone(source)
        self.assertEqual(
            source.url,
            "https://www-senate-gov-media-srs.akamaized.net/hls/live/2096634/stv/stv-2026-12-27-001/master.m3u8",
        )
        self.assertEqual(source.caption_kind, "broadcaster")
        self.assertIsNone(live_sources.parse_senate_schedule({"floorProceedings": [{"convenedSessionStream": "https://www.senate.gov/isvp/?comm=other&filename=x"}]}))

    def test_nasa_uses_official_hls_and_never_extracts_youtube(self) -> None:
        streams = [
            {"title": "ISS Live Stream", "live-stream-link": "https://www.youtube.com/watch?v=abc"},
            {"title": "Spacewalk 103", "live-stream-link": "https://official.test/spacewalk/master.m3u8"},
            {"title": "MediaTailor | NASA+", "live-stream-link": "https://official.test/plus/master.m3u8"},
        ]
        iss, plus = live_sources.parse_nasa_live_streams(streams)
        self.assertIsNotNone(iss)
        self.assertEqual(iss.url, "https://official.test/spacewalk/master.m3u8")
        self.assertIsNotNone(plus)
        self.assertEqual(plus.url, "https://official.test/plus/master.m3u8")
        self.assertNotIn("youtube", iss.url.lower())
        # A scheduled event is used only inside its live window.
        scheduled = [{
            "title": {"rendered": "ISS Earth View"},
            "meta": {"first_aired_date": 100, "end_aired_date": 200, "video-url": "https://official.test/iss.m3u8"},
        }]
        active, _ = live_sources.parse_nasa_live_streams([], scheduled, now=150)
        self.assertIsNotNone(active)
        self.assertEqual(active.url, "https://official.test/iss.m3u8")
        inactive, _ = live_sources.parse_nasa_live_streams([], scheduled, now=250)
        self.assertIsNone(inactive)

    def test_hdontap_extracts_public_hls_and_omaha_uses_verified_ketv_channel(self) -> None:
        html = '<script>var x = {"streamSrc":"https:\\/\\/live.hdontap.com\\/hls\\/x.stream\\/playlist.m3u8?t=abc\\u0026e=1"};</script>'
        self.assertEqual(
            live_sources.parse_hdontap_stream_src(html),
            "https://live.hdontap.com/hls/x.stream/playlist.m3u8?t=abc&e=1",
        )
        with mock.patch.object(live_sources, "_probe_hls", return_value=True):
            omaha = live_sources.resolve_omaha_live()
        self.assertEqual(len(omaha.sources), 1)
        self.assertEqual(omaha.sources[0].url, "https://content.uplynk.com/channel/81bd8c4f6fe84af29e87a0ae0c9acc08.m3u8")
        with mock.patch.object(live_sources, "_probe_hls", return_value=False):
            offline = live_sources.resolve_omaha_live()
        self.assertEqual(offline.sources, [])
        self.assertIn("OFFLINE", offline.status)

    def test_synthetic_env_override_returns_synthetic_source_with_optional_test_captions(self) -> None:
        with mock.patch.dict(os.environ, {"CATFLIX_LIVE_TEST_SOURCE": "1", "CATFLIX_LIVE_TEST_CAPTIONS": "1"}, clear=False):
            resolution = live_sources.resolve_channel_sources("wildlife_live")
        self.assertEqual(len(resolution.sources), 1)
        source = resolution.sources[0]
        self.assertTrue(source.synthetic)
        self.assertTrue(source.url.startswith("synthetic://"))
        self.assertEqual(source.caption_kind, "synthetic")
        self.assertIn("LOCAL SYNTHETIC", source.label)
        self.assertIn("NO NETWORK", resolution.source_summary)


class FakeSubprocessTests(unittest.TestCase):
    def _make_script(self, body: str) -> str:
        tmpdir = tempfile.mkdtemp(prefix="catflix-live-test-")
        path = os.path.join(tmpdir, "fake_ffmpeg.py")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("#!/usr/bin/env python3\n" + body)
        os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        self.addCleanup(lambda: _rmtree(tmpdir))
        return path

    def test_ffmpeg_decoder_reads_bounded_frames_and_stop_kills_process_group(self) -> None:
        frame_bytes = 8 * 4 * 3
        script = self._make_script(
            "import sys, time\n"
            f"frame = bytes([255]) * {frame_bytes}\n"
            "try:\n"
            "    while True:\n"
            "        sys.stdout.buffer.write(frame)\n"
            "        sys.stdout.buffer.flush()\n"
            "        time.sleep(0.01)\n"
            "except (BrokenPipeError, KeyboardInterrupt):\n"
            "    pass\n"
        )
        decoder = live_video.FfmpegDecoder("fake://stream", 8, 4, fps=10, ffmpeg=script, buffer_size=2)
        decoder.start()
        self.assertTrue(wait_until(lambda: decoder.take_latest() is not None, 2.0))
        self.assertLessEqual(decoder.buffered_frames, 2)
        # take_latest is non-blocking and only emits a new sequence once.
        first = decoder.take_latest()
        second = decoder.take_latest()
        if first is not None and second is not None:
            self.assertGreater(second.sequence, first.sequence)
        proc = decoder._proc
        self.assertIsNotNone(proc)
        pid = proc.pid
        decoder.stop()
        self.assertIsNotNone(proc.poll())
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)
        self.assertTrue(decoder.ended)

    def test_whisper_worker_stops_its_ffmpeg_subprocess_without_orphans(self) -> None:
        script = self._make_script("import time\ntime.sleep(30)\n")
        worker = live_video.WhisperCaptionWorker(
            "fake://stream", ffmpeg=script, whisper_cmd=["/bin/true"],
            on_cues=lambda cues: None, chunk_seconds=4.0, reconnect_delay=0.1,
        )
        worker.start()
        self.assertTrue(wait_until(lambda: len(worker._procs) > 0, 2.0))
        pid = worker._procs[0].pid
        worker.stop()
        with self.assertRaises(ProcessLookupError):
            os.kill(pid, 0)
        self.assertEqual(worker._procs, [])
        self.assertIsNone(worker._thread)

    def test_player_reconnects_after_interruption_and_stops_all_decoders(self) -> None:
        active = {"count": 0, "created": 0, "stops": 0}
        lock = __import__("threading").Lock()

        class FiniteDecoder(BaseChannel if False else live_video.BaseDecoder):
            def __init__(self, source, width, height, fps):
                self.source = source
                self.width = width
                self.height = height
                self.fps = fps
                self.sequence = 0
                self.left = 2
                self.started = False
                self.stopped = False
                self.ever = False
                with lock:
                    active["created"] += 1

            def start(self):
                self.started = True
                with lock:
                    active["count"] += 1

            def take_latest(self):
                if self.stopped or self.left <= 0:
                    return None
                self.sequence += 1
                self.left -= 1
                self.ever = True
                return live_video.DecodedFrame(time.monotonic(), bytes([120]) * (self.width * self.height * 3), self.width, self.height, self.sequence)

            @property
            def ended(self):
                return self.left <= 0 or self.stopped

            @property
            def ever_produced(self):
                return self.ever

            @property
            def buffered_frames(self):
                return 0

            def stop(self):
                if not self.stopped:
                    self.stopped = True
                    if self.started:
                        with lock:
                            active["count"] -= 1
                            active["stops"] += 1

        source = live_video.ResolvedSource(url="fake://stream", label="FAKE", synthetic=True)
        player = live_video.LiveVideoPlayer(
            "fake", lambda: live_video.SourceResolution(sources=[source]), width=8, pixel_height=4,
            fps=10, ffmpeg="/bin/true", decoder_factory=FiniteDecoder,
            reconnect_base=0.02, reconnect_max=0.05, offline_retry=0.05,
        )
        player.start()
        self.assertTrue(wait_until(lambda: active["created"] >= 2, 2.0))
        self.assertTrue(wait_until(lambda: active["created"] >= 3 and player.state == "live", 2.0))
        self.assertEqual(player.state, "live")
        self.assertIsNotNone(player.latest_frame)
        player.close()
        self.assertIsNone(player.decoder)
        self.assertEqual(player.state, "closed")
        self.assertEqual(active["count"], 0)

    def test_player_rotates_to_next_candidate_after_failed_source(self) -> None:
        tried = []

        class GoodDecoder(live_video.BaseDecoder):
            def __init__(self, source, width, height, fps):
                self.width = width
                self.height = height
                self.seq = 0
                self.used = 0
                self.ever = False
                self.stopped = False

            def start(self):
                pass

            def take_latest(self):
                if self.used >= 1:
                    return None
                self.used += 1
                self.seq += 1
                self.ever = True
                return live_video.DecodedFrame(time.monotonic(), bytes(self.width * self.height * 3), self.width, self.height, self.seq)

            @property
            def ended(self):
                return self.used >= 1

            @property
            def ever_produced(self):
                return self.ever

            def stop(self):
                self.stopped = True

        def factory(source, width, height, fps):
            tried.append(source.label)
            if source.label == "BAD":
                raise live_video.DecoderError("simulated failure")
            return GoodDecoder(source, width, height, fps)

        sources = [
            live_video.ResolvedSource(url="fake://bad", label="BAD", synthetic=True),
            live_video.ResolvedSource(url="fake://good", label="GOOD", synthetic=True),
        ]
        player = live_video.LiveVideoPlayer(
            "rotate", lambda: live_video.SourceResolution(sources=sources), width=8, pixel_height=4,
            fps=10, ffmpeg="/bin/true", decoder_factory=factory,
            reconnect_base=0.01, reconnect_max=0.02, offline_retry=0.1,
            single_shot=True,
        )
        player.start()
        self.assertTrue(wait_until(lambda: "GOOD" in tried and player.latest_frame is not None, 2.0))
        self.assertIn("BAD", tried)
        self.assertEqual(player.active_source.label, "GOOD")
        player.close()

    def test_adaptive_frame_rate_stays_between_8_and_12_fps(self) -> None:
        afr = live_video.AdaptiveFrameRate(min_fps=8, max_fps=12, target_fps=10, sample_count=2)
        for _ in range(20):
            afr.observe(0.5)
        self.assertEqual(afr.target_fps, 8.0)
        for _ in range(50):
            afr.observe(0.0001)
        self.assertEqual(afr.target_fps, 12.0)
        self.assertGreaterEqual(afr.target_fps, 8.0)
        self.assertLessEqual(afr.target_fps, 12.0)
        self.assertFalse(afr.should_emit(0.0))
        self.assertTrue(any(afr.should_emit(0.1) for _ in range(10)))

def _rmtree(path: str) -> None:
    import shutil

    shutil.rmtree(path, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()

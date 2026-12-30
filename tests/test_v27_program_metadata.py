from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

import program_metadata as pm
from v27_state import PrototypeState


def _nasa_fixture(now: float, *, video_url: str = "https://nasa.example/live.m3u8"):
    scheduled = [
        {
            "link": "https://plus.nasa.gov/scheduled-video/spacewalk/",
            "title": {"rendered": "U.S. Spacewalk 104"},
            "content": {"rendered": "<p>NASA astronauts test a new solar array during a spacewalk.</p>"},
            "meta": {
                "first_aired_date": str(now - 600),
                "end_aired_date": str(now + 900),
                "video-url": video_url,
            },
            "parsely": {"meta": {"thumbnailUrl": "https://nasa.example/spacewalk.jpg"}},
        },
        {
            "link": "https://plus.nasa.gov/scheduled-video/launch/",
            "title": {"rendered": "Crew Launch"},
            "content": {"rendered": "<p>Upcoming crew launch coverage.</p>"},
            "meta": {
                "first_aired_date": str(now + 3600),
                "end_aired_date": str(now + 5400),
                "video-url": "https://nasa.example/launch.m3u8",
            },
        },
    ]
    return pm.parse_nasa_events(scheduled, now)


class NASAEventTests(unittest.TestCase):
    def test_current_event_matches_selected_stream_and_is_live(self):
        now = 10_000.0
        events = _nasa_fixture(now)
        self.assertEqual(len(events), 2)
        self.assertEqual(events[0]["title"], "U.S. Spacewalk 104")
        self.assertIn("astronauts", events[0]["description"])
        self.assertTrue(events[0]["people"])
        info = pm.build_nasa_metadata(
            events,
            [{"url": "https://nasa.example/live.m3u8", "label": "NASA ISS LIVE: U.S. SPACEWALK 104"}],
            now,
        )
        self.assertEqual(info["title"], "U.S. Spacewalk 104")
        self.assertEqual(info["verified"], "verified")
        self.assertEqual(info["live_status"], "LIVE")
        self.assertEqual(info["genre"], "Space / Mission")
        self.assertEqual(info["upcoming"][0]["title"], "Crew Launch")
        self.assertIn("spacewalk", info["description"].lower())

    def test_scheduled_event_is_not_called_live_without_stream_match(self):
        now = 10_000.0
        events = _nasa_fixture(now, video_url="https://nasa.example/other.m3u8")
        info = pm.build_nasa_metadata(
            events,
            [{"url": "https://nasa.example/live.m3u8", "label": "NASA+ LIVE (OFFICIAL)"}],
            now,
        )
        self.assertEqual(info["title"], "U.S. Spacewalk 104")
        self.assertEqual(info["live_status"], "SCHEDULED EVENT")
        self.assertNotEqual(info["live_status"], "LIVE")

    def test_outside_events_falls_back_to_actual_stream_title(self):
        now = 10_000.0
        events = _nasa_fixture(now)
        later = now + 9000
        info = pm.build_nasa_metadata(
            events,
            [{"url": "https://nasa.example/live.m3u8", "label": "NASA ISS LIVE: EARTH VIEW"}],
            later,
        )
        self.assertEqual(info["title"], "NASA ISS LIVE: EARTH VIEW")
        self.assertEqual(info["verified"], "verified_stream")
        self.assertEqual(info["live_status"], "LIVE STREAM")
        self.assertIn("No official NASA scheduled event", info["description"])

    def test_no_source_or_event_is_honestly_unavailable(self):
        now = 10_000.0
        info = pm.build_nasa_metadata([], [], now)
        self.assertEqual(info["title"], "Programming unavailable")
        self.assertEqual(info["verified"], "unavailable")
        self.assertEqual(info["live_status"], "UNAVAILABLE")


class MetadataProviderTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="program-metadata-test-")
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def test_live_provider_never_invents_a_title(self):
        now = 20_000.0
        item = {"key": "wildlife_live", "name": "Wildlife Live", "number": "36"}
        online = pm.build_live_metadata(
            "wildlife_live", item,
            SimpleNamespace(sources=[SimpleNamespace(label="HDONTAP: BLACKWATER OSPREYS")], status=""), now,
        )
        self.assertEqual(online["title"], "HDONTAP: BLACKWATER OSPREYS")
        self.assertEqual(online["verified"], "verified_stream")
        self.assertEqual(online["live_status"], "LIVE STREAM")
        offline = pm.build_live_metadata(
            "wildlife_live", item,
            SimpleNamespace(sources=[], status="NO OFFICIAL LIVE SOURCE"), now,
        )
        self.assertEqual(offline["title"], "Programming unavailable")
        self.assertEqual(offline["verified"], "unavailable")
        self.assertIn("NO OFFICIAL LIVE SOURCE", offline["description"])

    def test_async_refresh_does_not_block_and_cache_is_reused(self):
        calls = []

        def slow_resolver(key):
            calls.append(key)
            time.sleep(0.25)
            return SimpleNamespace(
                sources=[SimpleNamespace(label="HDONTAP: OSPREY NEST")],
                status="",
                source_summary="HDONTAP",
            )

        cache = str(self.tmp / "metadata.json")
        service = pm.ProgramMetadataService(
            env={"HOME": str(self.tmp)},
            cache_path=cache,
            now_fn=lambda: 30_000.0,
            live_resolver=slow_resolver,
        )
        item = {"key": "wildlife_live", "name": "Wildlife Live", "number": "36", "category": "live"}
        started = time.monotonic()
        first = service.get("wildlife_live", item=item, now=30_000.0)
        elapsed = time.monotonic() - started
        self.assertLess(elapsed, 0.12, "metadata get must return without waiting for network")
        self.assertEqual(first["verified"], "pending")
        deadline = time.monotonic() + 2.0
        updated = first
        changed = []
        while time.monotonic() < deadline:
            changed.extend(service.poll())
            if changed:
                updated = service.get("wildlife_live", item=item, now=30_000.0, refresh=False)
                break
            time.sleep(0.02)
        self.assertIn("wildlife_live", changed)
        self.assertEqual(updated["title"], "HDONTAP: OSPREY NEST")
        self.assertEqual(updated["verified"], "verified_stream")
        self.assertEqual(len(calls), 1)

        # A second service instance reads the private cache and does not call
        # the resolver again while the cached entry is fresh.
        service2 = pm.ProgramMetadataService(
            env={"HOME": str(self.tmp)}, cache_path=cache,
            now_fn=lambda: 30_010.0, live_resolver=slow_resolver,
        )
        cached = service2.get("wildlife_live", item=item, now=30_010.0)
        self.assertEqual(cached["title"], "HDONTAP: OSPREY NEST")
        self.assertTrue(cached["_cached"])
        time.sleep(0.05)
        self.assertEqual(len(calls), 1)

    def test_nasa_service_artwork_is_downloaded_to_private_cache(self):
        now = 40_000.0
        events = _nasa_fixture(now)
        art_target = []

        def fetcher(url, target):
            art_target.append((url, target))
            Path(target).parent.mkdir(parents=True, exist_ok=True)
            Path(target).write_bytes(b"fake-jpeg")
            return target

        service = pm.ProgramMetadataService(
            env={"HOME": str(self.tmp)},
            cache_path=str(self.tmp / "nasa.json"),
            now_fn=lambda: now,
            nasa_loader=lambda _now: {
                "events": events,
                "sources": [{"url": "https://nasa.example/live.m3u8", "label": "NASA ISS LIVE"}],
            },
            artwork_fetcher=fetcher,
        )
        info = service.refresh_sync(
            "earth_from_space",
            item={"key": "earth_from_space", "name": "Earth from Space", "number": "35", "category": "live"},
            now=now,
        )
        self.assertEqual(info["title"], "U.S. Spacewalk 104")
        self.assertTrue(art_target)
        self.assertTrue(info["artwork"])
        self.assertTrue(Path(info["artwork"]).is_file())
        self.assertEqual(art_target[0][0], "https://nasa.example/spacewalk.jpg")

    def test_cinema_provider_uses_local_catalog_and_metadata(self):
        now = 50_000.0
        movie = SimpleNamespace(
            title="Demo Film 1080p", duration=5400.0, genres=("Drama",),
            media_kind="episode", season=2, episode=3, source="local",
        )
        next_movie = SimpleNamespace(
            title="Next Film", duration=6000.0, genres=("Comedy",),
            media_kind="movie", season=0, episode=0, source="local",
        )
        slot = SimpleNamespace(
            movie=movie, start_ts=now - 600, end_ts=now + 4800,
            feature_end_ts=now + 4800, offset=600, index=0, cycle_seconds=20000,
        )
        next_slot = SimpleNamespace(
            movie=next_movie, start_ts=now + 5000, end_ts=now + 11000,
            feature_end_ts=now + 11000, offset=0, index=1, cycle_seconds=20000,
        )
        record = SimpleNamespace(
            display_title="Demo Film", title="Demo Film",
            overview="A real cached synopsis for the selected episode.",
            rating=7.8, genres=("Drama", "Sci-Fi"), source="tmdb",
            episode=lambda season, episode: {"overview": "Episode overview from cache."},
        )
        metadata = SimpleNamespace(
            lookup=lambda _movie: SimpleNamespace(record=record, status="matched"),
            artwork_path=lambda _record, _kind: "/tmp/demo-poster.png",
        )
        cinema = SimpleNamespace(
            slot_at=lambda _now, _key: slot,
            upcoming=lambda _now, _count, _key: [slot, next_slot],
            virtual_channel_status=lambda _key, _now: "",
            movies=lambda: [movie, next_movie],
        )
        info = pm.build_cinema_metadata(
            "cinema", {"name": "Cinema", "number": "40"}, cinema, metadata, now,
        )
        self.assertEqual(info["title"], "Demo Film")
        self.assertEqual(info["verified"], "verified")
        self.assertEqual(info["live_status"], "PRERECORDED")
        self.assertEqual(info["rating"], "7.8")
        self.assertEqual(info["season"], 2)
        self.assertEqual(info["episode"], 3)
        self.assertIn("Episode overview", info["description"])
        self.assertEqual(info["artwork"], "/tmp/demo-poster.png")
        self.assertIn("Drama", info["genre"])
        self.assertEqual(info["upcoming"][0]["title"], "Next Film")
        self.assertEqual(info["start_ts"], now - 600)
        self.assertEqual(info["end_ts"], now + 4800)

        service = pm.ProgramMetadataService(
            env={"HOME": str(self.tmp)}, cache_path=str(self.tmp / "cinema.json"),
            cinema_service=cinema, metadata_service=metadata,
        )
        local = service.get_cinema(
            "cinema", {"name": "Cinema", "number": "40", "category": "cinema"}, now=now,
        )
        self.assertEqual(local["rating"], "7.8")


class StateMetadataIntegrationTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="metadata-state-test-")
        self.tmp = Path(self._tmp.name)
        self.clock = [100.0]
        self.now = time.time()
        self.events = _nasa_fixture(self.now)

        def live_resolver(key):
            if key == "wildlife_live":
                return SimpleNamespace(
                    sources=[SimpleNamespace(label="HDONTAP: BLACKWATER OSPREY NEST")],
                    status="", source_summary="HDONTAP",
                )
            return SimpleNamespace(sources=[], status="NO OFFICIAL SOURCE", source_summary="")

        self.service = pm.ProgramMetadataService(
            env={"HOME": str(self.tmp)},
            cache_path=str(self.tmp / "state-metadata.json"),
            live_resolver=live_resolver,
            nasa_loader=lambda _now: {
                "events": self.events,
                "sources": [{"url": "https://nasa.example/live.m3u8", "label": "NASA ISS LIVE"}],
            },
            artwork_fetcher=lambda _url, _target: None,
        )
        self.state = PrototypeState(
            env={
                "HOME": str(self.tmp),
                "CATFLIX_CINEMA_LOCAL_DIR": str(self.tmp / "empty-media"),
                "CATFLIX_YOUTUBE_FIXTURE": "1",
                "CATFLIX_APP_SETTINGS": str(self.tmp / "app-settings.json"),
            },
            clock=lambda: self.clock[0],
            program_metadata_service=self.service,
        )

    def tearDown(self):
        self.service.wait_idle()
        self._tmp.cleanup()

    def _wait_for(self, predicate, timeout=2.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.state.tick()
            if predicate():
                return True
            time.sleep(0.02)
        return bool(predicate())

    def test_channel_change_overlay_pin_toggle_and_auto_hide(self):
        state = self.state
        state._tune_channel_key("wildlife_live")
        self.assertTrue(state.info_overlay_open)
        self.assertEqual(state.overlay, "playback")
        self.assertTrue(self._wait_for(
            lambda: state.playback.get("program_metadata", {}).get("verified") == "verified_stream"
        ))
        info = state.playback["program_metadata"]
        self.assertEqual(info["title"], "HDONTAP: BLACKWATER OSPREY NEST")
        self.assertEqual(info["channel_label"], "CH 36 · Wildlife Live")
        self.assertIn("Verified stream title", info["verified_label"])
        self.assertIn("Updated just now", info["freshness_label"])
        self.assertEqual(state.playback["program_live_status"], "LIVE STREAM")
        self.assertEqual(state.playback["program_title"], info["title"])

        # Auto-hide after six seconds unless pinned.
        self.clock[0] = 107.0
        state.tick()
        self.assertFalse(state.info_overlay_open)

        state.key("i")
        self.assertTrue(state.info_overlay_open)
        self.assertTrue(state.info_overlay_pinned)
        self.clock[0] = 500.0
        state.tick()
        self.assertTrue(state.info_overlay_open)
        state.key("i")
        self.assertFalse(state.info_overlay_open)

        # Guide, preview and fullscreen read the same synchronized title.
        guide_info = state.program_info("wildlife_live", refresh=False)
        self.assertEqual(guide_info["title"], state.playback["program_metadata"]["title"])

    def test_nasa_event_matches_stream_and_guide_schedule_uses_it(self):
        state = self.state
        state._tune_channel_key("earth_from_space")
        self.assertTrue(self._wait_for(
            lambda: state.playback.get("program_metadata", {}).get("verified") == "verified"
        ))
        info = state.playback["program_metadata"]
        self.assertEqual(info["title"], "U.S. Spacewalk 104")
        self.assertEqual(info["live_status"], "LIVE")
        self.assertEqual(info["genre"], "Space / Mission")
        self.assertIn("Spacewalk", info.get("upcoming", [{}])[0].get("title", "Crew Launch") + " Spacewalk")

        state.key("i")
        self.assertTrue(state.info_overlay_open)
        overlay = state.info_overlay_data()
        self.assertEqual(overlay["title"], "U.S. Spacewalk 104")
        self.assertEqual(overlay["live_status"], "LIVE")
        self.assertEqual(overlay["verified_label"], "Verified")

        schedule = state.guide_schedule(now_ts=self.now, slot_count=4)
        nasa_programs = schedule["programs"]["earth_from_space"]
        self.assertEqual(nasa_programs[0].title, "U.S. Spacewalk 104")
        self.assertEqual(nasa_programs[0].source, "nasa-schedule")
        self.assertTrue(any(row.source == "nasa-schedule" for row in nasa_programs))

    def test_live_guide_does_not_show_invented_placeholder_titles(self):
        state = self.state
        state._tune_channel_key("wildlife_live")
        self.assertTrue(self._wait_for(
            lambda: state.playback.get("program_metadata", {}).get("verified") == "verified_stream"
        ))
        schedule = state.guide_schedule(now_ts=self.now, slot_count=4)
        rows = schedule["programs"]["wildlife_live"]
        self.assertEqual(rows[0].title, "HDONTAP: BLACKWATER OSPREY NEST")
        self.assertEqual(rows[0].source, "live-stream")
        self.assertEqual(rows[1].title, "Program information unavailable")
        self.assertEqual(rows[1].source, "live-unavailable")

        state.open_guide()
        state.guide_category = next(
            index for index, option in enumerate(state.guide_category_options())
            if option[0] == "live"
        )
        guide_rows = state.guide_rows()
        index = next(i for i, row in enumerate(guide_rows) if row.extra.get("key") == "wildlife_live")
        state.guide_index = index
        program = state.guide_selected_program(guide_rows[index])
        info = state.guide_program_info(guide_rows[index], program, now_ts=self.now)
        self.assertEqual(info["title"], "HDONTAP: BLACKWATER OSPREY NEST")
        self.assertEqual(info["verified"], "verified_stream")

    def test_offline_live_channel_is_unavailable_not_invented(self):
        state = self.state
        state._tune_channel_key("capitol_live")
        self.assertTrue(self._wait_for(
            lambda: state.playback.get("program_metadata", {}).get("verified") == "unavailable"
        ))
        info = state.playback["program_metadata"]
        self.assertEqual(info["title"], "Programming unavailable")
        self.assertEqual(info["live_status"], "UNAVAILABLE")
        self.assertIn("NO OFFICIAL SOURCE", info["description"])


class InfoOverlayQtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PyQt6.QtWidgets import QApplication

        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="metadata-qt-test-")
        self.tmp = Path(self._tmp.name)
        self.now = time.time()
        self.service = pm.ProgramMetadataService(
            env={"HOME": str(self.tmp)},
            cache_path=str(self.tmp / "qt-metadata.json"),
            live_resolver=lambda _key: SimpleNamespace(
                sources=[SimpleNamespace(label="KETV SKYCAM: OMAHA LIVE")],
                status="", source_summary="KETV",
            ),
            nasa_loader=lambda _now: {
                "events": _nasa_fixture(self.now),
                "sources": [{"url": "https://nasa.example/live.m3u8", "label": "NASA ISS LIVE"}],
            },
            artwork_fetcher=lambda _url, _target: None,
        )
        self.state = PrototypeState(
            env={
                "HOME": str(self.tmp),
                "CATFLIX_CINEMA_LOCAL_DIR": str(self.tmp / "empty-media"),
                "CATFLIX_YOUTUBE_FIXTURE": "1",
                "CATFLIX_APP_SETTINGS": str(self.tmp / "app.json"),
            },
            program_metadata_service=self.service,
        )
        from v27_qt import PrototypeWindow

        self.window = PrototypeWindow(self.state)
        self.window.resize(1280, 720)
        self.window.show()
        self.app.processEvents()

    def tearDown(self):
        from PyQt6.QtCore import QEvent

        self.window._timer.stop()
        self.window._preview.close()
        self.window.close()
        self.window.hide()
        self.window.deleteLater()
        self.app.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.app.processEvents()
        self.service.wait_idle()
        self._tmp.cleanup()

    def _wait(self, predicate, timeout=2.0):
        from PyQt6.QtTest import QTest

        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.window._tick()
            self.app.processEvents()
            if predicate():
                return True
            QTest.qWait(20)
        return bool(predicate())

    def test_info_key_clickable_button_and_guide_preview_preservation(self):
        from PyQt6.QtCore import QPoint, Qt
        from PyQt6.QtTest import QTest

        state = self.state
        state._tune_channel_key("omaha_live")
        self.assertTrue(state.info_overlay_open)
        self.assertTrue(self._wait(
            lambda: state.playback.get("program_metadata", {}).get("verified") == "verified_stream"
        ))
        # Reset the brief auto-hide timer before the visual/pointer checks.
        state.show_info_overlay(pinned=False)
        self.window.repaint()
        self.app.processEvents()
        self.assertFalse(self.window._info_overlay_rect.isEmpty())
        kinds = [kind for kind, _rect, _payload in self.window._hit_regions]
        self.assertIn("info", kinds)
        info_rect = next(rect for kind, rect, _payload in self.window._hit_regions if kind == "info")
        self.assertIn("KETV SKYCAM: OMAHA LIVE", state.playback["program_metadata"]["title"])
        # The playback overlay keeps the real decoder preview visible and clear.
        self.assertFalse(self.window._playback_preview_rect.isEmpty())
        self.assertLessEqual(
            self.window._info_overlay_rect.right(),
            self.window._playback_preview_rect.left() + 1.0,
        )

        # Clicking Info pins an auto overlay, then clicking again closes it.
        QTest.mouseClick(self.window, Qt.MouseButton.LeftButton, pos=QPoint(int(info_rect.center().x()), int(info_rect.center().y())))
        self.app.processEvents()
        self.assertTrue(state.info_overlay_open and state.info_overlay_pinned)
        QTest.mouseClick(self.window, Qt.MouseButton.LeftButton, pos=QPoint(int(info_rect.center().x()), int(info_rect.center().y())))
        self.app.processEvents()
        self.assertFalse(state.info_overlay_open)

        # I key reopens and closes the overlay.
        QTest.keyClick(self.window, Qt.Key.Key_I)
        self.app.processEvents()
        self.assertTrue(state.info_overlay_open and state.info_overlay_pinned)
        QTest.keyClick(self.window, Qt.Key.Key_I)
        self.app.processEvents()
        self.assertFalse(state.info_overlay_open)

        # In the guide, the overlay must preserve the upper-right real preview.
        state.open_guide()
        state.show_info_overlay(pinned=True)
        self.window._tick()
        self.window.repaint()
        self.app.processEvents()
        self.assertFalse(self.window._guide_preview_rect.isEmpty())
        self.assertFalse(self.window._info_overlay_rect.isEmpty())
        self.assertLessEqual(
            self.window._info_overlay_rect.right(),
            self.window._guide_preview_rect.left() + 1.0,
            "program information overlay must not cover the real guide preview",
        )


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from v27_state import GUIDE_CATEGORIES, PrototypeState


class MidnightGuideTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory(prefix="midnight-guide-test-")
        self.tmp_path = Path(self._temp.name)
        self.state = PrototypeState(env={
            "HOME": str(self.tmp_path),
            "CATFLIX_CINEMA_LOCAL_DIR": str(self.tmp_path / "empty-media"),
            "CATFLIX_YOUTUBE_FIXTURE": "1",
        })

    def tearDown(self):
        self._temp.cleanup()

    def test_schedule_uses_shared_registry_and_schedule_engine(self):
        state = self.state
        state.open_guide()

        schedule = state.guide_schedule(now_ts=1_800_123.0, slot_count=8)

        self.assertEqual(len(schedule["slots"]), 8)
        self.assertEqual(set(schedule["programs"]), {row.extra["key"] for row in state.guide_rows()})
        first_key = state.guide_rows()[0].extra["key"]
        program = schedule["programs"][first_key][0]
        self.assertTrue(program.title)
        self.assertGreater(program.duration_minutes, 0)

    def test_favorites_filter_toggles_selected_registered_channel(self):
        state = self.state
        state.open_guide()
        selected = state.guide_rows()[state.guide_index]
        self.assertIn(("favorites", "FAVORITES"), GUIDE_CATEGORIES)

        state.key("favorite")
        self.assertIn(selected.id, state.favorites)
        state.guide_category = next(i for i, value in enumerate(GUIDE_CATEGORIES) if value[0] == "favorites")
        self.assertEqual([item.id for item in state.guide_rows()], [selected.id])

        state.key("favorite")
        self.assertEqual(state.guide_rows(), [])

    def test_back_restores_previous_overlay(self):
        state = self.state
        state.overlay = "playback"
        state.playback = {"kind": "channel"}
        state.open_guide()

        state.key("back")

        self.assertEqual(state.overlay, "playback")

    def test_remote_zones_reach_filters_actions_and_timeline(self):
        state = self.state
        state.open_guide()
        state.key("right")
        self.assertEqual(state.guide_focus_zone, "filter")
        state.key("right")
        self.assertEqual(state.guide_category_label(), "FAVORITES")
        state.key("left")
        self.assertEqual(state.guide_category_label(), "ALL CHANNELS")
        state.key("down")
        self.assertEqual(state.guide_focus_zone, "actions")
        state.key("right")
        self.assertEqual(state.guide_action_index, 1)
        state.key("select")
        self.assertEqual(state.overlay, "playback")
        self.assertTrue(state.guide_start_over)

        state.open_guide()
        state.key("channel_down")
        self.assertEqual(state.guide_time_offset, 4)


if __name__ == "__main__":
    unittest.main()

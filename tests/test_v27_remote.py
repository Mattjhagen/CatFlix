from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path

from app_settings import REMOTE_BUTTON_SLOTS
from v27_state import CONTROL_MENU_ITEMS, KEYBOARD_ROWS, PrototypeState


class MidnightRemoteStateTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory(prefix="midnight-remote-test-")
        self.tmp_path = Path(self._temp.name)
        self.settings_path = str(self.tmp_path / "settings.json")
        self.state = self._new_state()

    def tearDown(self):
        self._temp.cleanup()

    def _new_state(self):
        return PrototypeState(env={
            "HOME": str(self.tmp_path),
            "CATFLIX_APP_SETTINGS": self.settings_path,
            "CATFLIX_CINEMA_LOCAL_DIR": str(self.tmp_path / "empty-media"),
            "CATFLIX_YOUTUBE_FIXTURE": "1",
        })

    def test_guide_buttons_navigate_channels_not_categories(self):
        state = self.state
        state.open_guide()
        state.guide_focus_zone = "filter"
        category = state.guide_category
        rows = state.guide_rows()
        start = state.guide_index
        state.apply_remote_button("middle")
        self.assertEqual(state.guide_focus_zone, "channels")
        self.assertEqual(state.guide_category, category)
        self.assertEqual(state.guide_index, (start + 1) % len(rows))
        state.apply_remote_button("bottom")
        self.assertEqual(state.guide_index, start)
        state.apply_remote_button("middle", long=True)
        self.assertEqual(state.guide_index, (start + 6) % len(rows))
        state.apply_remote_button("bottom", long=True)
        self.assertEqual(state.guide_index, start)
        selected = rows[start].extra.get("key")
        state.apply_remote_button("top")
        self.assertEqual(state.overlay, "playback")
        self.assertEqual(state.tuned_channel, selected)

        # Opened from playback, Top long returns to the previous playback screen.
        state.open_guide()
        state.apply_remote_button("top", long=True)
        self.assertEqual(state.overlay, "playback")
        state.back()
        state.open_guide()
        state.apply_remote_button("top", long=True)
        self.assertIsNone(state.overlay)

    def test_playback_buttons_next_previous_controls_and_guide(self):
        state = self.state
        state.open_guide()
        state.apply_remote_button("top")
        self.assertEqual(state.overlay, "playback")
        first_channel = state.tuned_channel
        state.apply_remote_button("middle")
        second_channel = state.tuned_channel
        self.assertNotEqual(second_channel, first_channel)
        state.apply_remote_button("bottom")
        self.assertEqual(state.tuned_channel, first_channel)
        self.assertFalse(state.playback.get("controls_visible"))
        # Top shows the remote playback control menu.
        state.apply_remote_button("top")
        self.assertEqual(state.overlay, "control_menu")
        self.assertTrue(state.playback.get("controls_visible"))
        ids = [row["id"] for row in state.control_menu_rows()]
        state.control_menu_index = ids.index("play_pause")
        state.apply_remote_button("top")
        self.assertTrue(state.playback.get("paused"))
        state.apply_remote_button("top", long=True)
        self.assertEqual(state.overlay, "playback")
        state.apply_remote_button("top", long=True)
        self.assertEqual(state.overlay, "guide")

    def test_control_menu_has_all_required_items_and_remote_navigation(self):
        state = self.state
        state.open_guide()
        state.apply_remote_button("top")
        state.open_control_menu()
        rows = state.control_menu_rows()
        ids = [row["id"] for row in rows]
        expected = [
            "guide", "home", "filters", "play_pause", "start_over", "go_live",
            "rewind", "fast_forward", "captions", "bluetooth_audio",
            "chromecast", "volume", "settings",
        ]
        self.assertEqual(ids, expected)
        self.assertEqual(len(CONTROL_MENU_ITEMS), 13)
        self.assertEqual(state.control_menu_index, 0)
        state.apply_remote_button("middle")
        self.assertEqual(state.control_menu_index, 1)
        state.apply_remote_button("bottom")
        self.assertEqual(state.control_menu_index, 0)
        state.apply_remote_button("top", long=True)
        self.assertEqual(state.overlay, "playback")

    def test_control_menu_actions_work(self):
        state = self.state

        def activate(item_id):
            state.open_control_menu()
            ids = [row["id"] for row in state.control_menu_rows()]
            state.control_menu_index = ids.index(item_id)
            state.apply_remote_button("top")

        state.open_guide()
        state.apply_remote_button("top")
        state.playback["paused"] = False
        state.playback["subtitles"] = False
        state.playback["position"] = 40.0
        state.playback["live"] = False
        activate("play_pause")
        self.assertTrue(state.playback["paused"])
        activate("start_over")
        self.assertEqual(state.playback["position"], 0.0)
        state.playback["position"] = 40.0
        activate("rewind")
        self.assertEqual(state.playback["position"], 30.0)
        activate("fast_forward")
        self.assertEqual(state.playback["position"], 40.0)
        activate("go_live")
        self.assertTrue(state.playback["live"])
        activate("captions")
        self.assertTrue(state.playback["subtitles"])
        activate("bluetooth_audio")
        self.assertTrue(state.bluetooth_audio)
        activate("chromecast")
        self.assertIn("NO VERIFIED", state.chromecast_status)
        before = state.playback["volume"]
        activate("volume")
        self.assertEqual(state.playback["volume"], min(100, before + 10))
        activate("filters")
        self.assertEqual(state.overlay, "guide")
        self.assertEqual(state.guide_focus_zone, "filter")
        activate("home")
        self.assertIsNone(state.overlay)
        self.assertEqual(state.section, "live")
        activate("settings")
        self.assertEqual(state.section, "settings")
        self.assertIsNone(state.overlay)
        activate("guide")
        self.assertEqual(state.overlay, "guide")

    def test_keyboard_every_cell_and_action_reachable_with_three_buttons(self):
        state = self.state
        state.open_keyboard("youtube")
        grid = state.keyboard_grid()
        cells = [(row, col) for row, labels in enumerate(grid) for col in range(len(labels))]
        labels = {label for row in grid for label in row}
        for symbol in "ABCXYZ0123456789!?@#$%&*()[]{}<>:/\\|~`^+=_,.;\"'-":
            self.assertIn(symbol, labels)
        for action in ("SPACE", "BACKSPACE", "CLEAR", "CANCEL", "SEARCH"):
            self.assertIn(action, labels)
        reached = set()
        for _ in range(len(cells)):
            reached.add((int(state.keyboard["row"]), int(state.keyboard["col"])))
            state.apply_remote_button("middle")
        self.assertEqual(reached, set(cells))
        # Reverse navigation also wraps across the full grid.
        self.assertEqual(set(KEYBOARD_ROWS), set(state.keyboard_grid()))

        # Enter a symbol using only Middle/Top, then cancel with Top long.
        target = "?"
        target_index = next(index for index, (row, col) in enumerate(cells) if grid[row][col] == target)
        state.open_keyboard("youtube")
        for _ in range(target_index):
            state.apply_remote_button("middle")
        state.apply_remote_button("top")
        self.assertIn(target, state.keyboard["text"])
        state.apply_remote_button("top", long=True)
        self.assertIsNone(state.overlay)

        # SEARCH action is reachable with only middle/top.

        search_index = cells.index((len(grid) - 1, grid[-1].index("SEARCH")))
        state.open_keyboard("youtube")
        for _ in range(search_index):
            state.apply_remote_button("middle")
        state.apply_remote_button("top")
        self.assertIsNone(state.overlay)

    def test_remote_mappings_are_configurable_and_persisted(self):
        state = self.state
        state.go_section("settings")
        rows = state.settings_rows()
        ids = [row["id"] for row in rows]
        self.assertIn("remote_map", ids)
        state.setting_index = ids.index("remote_map")
        state.key("select")
        self.assertEqual(state.overlay, "remote_map")
        self.assertEqual(len(state.remote_map_rows()), len(REMOTE_BUTTON_SLOTS))
        # Cycle Middle short from context -> next -> previous -> select -> back.
        for _ in range(4):
            state.apply_remote_button("top")
        self.assertEqual(state.remote_mappings["middle_short"], "back")
        self.assertEqual(state.overlay, "remote_map")
        state.apply_remote_button("top", long=True)
        self.assertIsNone(state.overlay)

        restored = self._new_state()
        self.assertEqual(restored.remote_mappings["middle_short"], "back")
        restored.open_guide()
        restored.apply_remote_button("middle")
        self.assertIsNone(restored.overlay)

    def test_settings_media_connection_status_and_manual_reconnect(self):
        state = self.state
        rows = state.settings_rows()
        row = next(item for item in rows if item["id"] == "media_status")
        self.assertEqual(row["label"], "R510 MEDIA CONNECTION")
        self.assertEqual(row["value"], "NOT CONNECTED")
        self.assertIn("read-only", row["description"].lower())

        class FakeConnection:
            def __init__(self):
                self.retry_calls = 0
                self.closed = False

            def status(self):
                return {
                    "state": "connected", "connected": True, "host": "192.168.0.169",
                    "transport": "LAN", "label": "CONNECTED · LAN", "error": "",
                    "failures": 0, "retry_in": 0.0, "read_only": True,
                    "dedicated_key": True, "identity": "DEDICATED KEY",
                }

            def retry_now(self):
                self.retry_calls += 1
                return self

            def close(self):
                self.closed = True

        fake = FakeConnection()
        state._media_connection = fake
        rows = state.settings_rows()
        row = next(item for item in rows if item["id"] == "media_status")
        self.assertEqual(row["value"], "CONNECTED · LAN")
        state.setting_index = [item["id"] for item in rows].index("media_status")
        state._activate_setting()
        deadline = time.monotonic() + 2.0
        while fake.retry_calls == 0 and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertGreaterEqual(fake.retry_calls, 1)
        self.assertIn("CHECKING NOW", state.notice)
        state.close_media_connection()
        self.assertTrue(fake.closed)

    def test_remote_mapping_override_can_open_control_menu(self):
        state = self.state
        state.remote_mappings["bottom_short"] = "control_menu"
        state.open_guide()
        state.apply_remote_button("bottom")
        self.assertEqual(state.overlay, "control_menu")


if __name__ == "__main__":
    unittest.main()

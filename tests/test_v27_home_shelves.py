from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from v27_state import SECTIONS, PrototypeState


class MidnightHomeShelfTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="midnight-home-test-")
        self.root = Path(self.temp.name)
        self.state = PrototypeState(env={
            "HOME": str(self.root),
            "CATFLIX_CINEMA_LOCAL_DIR": str(self.root / "empty-media"),
            "CATFLIX_APP_SETTINGS": str(self.root / "settings.json"),
        })

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_home_has_requested_data_backed_shelves(self) -> None:
        shelves = self.state.home_shelves()
        self.assertEqual([label for label, _items in shelves], [
            "Continue Watching", "For You", "Recently Added", "Favorites", "Live Now",
        ])
        live = dict(shelves)["Live Now"]
        self.assertTrue(live)
        self.assertTrue(all(item.kind == "channel" for item in live))
        # Empty local catalog means these shelves stay empty instead of using
        # invented titles or timestamps.
        self.assertEqual(dict(shelves)["Recently Added"], [])

    def test_home_button_enters_home_and_arrows_reach_live_cards(self) -> None:
        self.state.open_home()
        self.assertEqual(self.state.section, "home")
        first = self.state.current_item()
        self.assertEqual(first.kind, "channel")
        self.state.key("right")
        self.assertNotEqual(self.state.current_item().id, first.id)
        self.state.key("tab")
        self.assertIn(self.state.section, {key for key, _label in SECTIONS})

        self.state.open_home()
        self.state.key("back")
        self.assertEqual(self.state.section, "live")

    def test_remote_home_action_opens_home_when_not_playing(self) -> None:
        self.state.key("home")
        self.assertEqual(self.state.section, "home")


if __name__ == "__main__":
    unittest.main()

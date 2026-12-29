"""Tests for the unified remote configuration system (Phase 1)."""

from __future__ import annotations

import curses
import os
import stat
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import catflix
import remotes
from engine import Frame, HeadlessRenderer
from remote_wizard import RemoteWizardScreen
from tests.test_cli import FakeScreen


class FakeClock:
    def __init__(self, value: float = 100.0) -> None:
        self.value = value

    def __call__(self) -> float:
        return self.value


def candidate(identity: str = "usb:1234:abcd:calibrated", name: str = "Owner calibrated HID") -> remotes.RemoteDevice:
    return remotes.RemoteDevice(
        device_id=identity,
        name=name,
        kind="hid_candidate",
        transport="usb",
        vendor="1234",
        product="abcd",
        uniq="calibrated",
        path="/dev/input/event99",
        identity=identity,
        capabilities="EV_KEY,EV_REL",
        calibrated=False,
        reason="owner observed",
    )


def spotlight_device() -> remotes.RemoteDevice:
    return remotes.RemoteDevice(
        device_id="spotlight:bluetooth:046d:b503",
        name="SPOTLIGHT Keyboard",
        kind="spotlight",
        transport="bluetooth",
        vendor="046d",
        product="b503",
        identity="bluetooth:046d:b503",
        path="/dev/input/event9",
    )


class ProfileTests(unittest.TestCase):
    def test_defaults_preserve_spotlight_and_do_not_guess_g60s_or_cardputer_ids(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            manager = remotes.RemoteManager(os.path.join(tmp, "remotes.json"))
            profiles = {item.profile_id: item for item in manager.list_profiles()}
            self.assertEqual(
                set(profiles),
                {"keyboard", "keypad", "spotlight", "g60s_pro", "cardputer"},
            )
            self.assertEqual(profiles["spotlight"].kind, "spotlight")
            self.assertTrue(profiles["spotlight"].enabled)
            self.assertTrue(profiles["spotlight"].calibrated)
            self.assertEqual(profiles["spotlight"].bindings, {})  # legacy behavior
            for pid in ("g60s_pro", "cardputer"):
                profile = profiles[pid]
                self.assertFalse(profile.paired)
                self.assertFalse(profile.calibrated)
                self.assertEqual(profile.identity, "")
                self.assertEqual(profile.vendor, "")
                self.assertEqual(profile.product, "")
                self.assertEqual(profile.bindings, {})
            self.assertTrue(profiles["keyboard"].calibrated)
            self.assertTrue(profiles["keypad"].calibrated)

    def test_profiles_persist_privately_and_restore_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "remotes.json")
            manager = remotes.RemoteManager(path)
            self.assertTrue(manager.assign_button("g60s_pro", curses.KEY_F2, "home"))
            self.assertTrue(manager.set_enabled("keypad", False))
            self.assertTrue(manager.bind_identity("g60s_pro", candidate()))
            self.assertTrue(os.path.exists(path))
            if os.name == "posix":
                self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
            loaded = remotes.RemoteManager(path)
            profile = loaded.profile("g60s_pro")
            self.assertIsNotNone(profile)
            assert profile is not None
            self.assertEqual(profile.bindings.get("KEY_F2"), "home")
            self.assertEqual(profile.identity, "usb:1234:abcd:calibrated")
            self.assertTrue(profile.paired)
            self.assertFalse(loaded.profile("keypad").enabled)
            # No secrets, history or media paths are written.
            with open(path, "r", encoding="utf-8") as handle:
                text = handle.read()
            self.assertNotIn("password", text.lower())
            self.assertNotIn("token", text.lower())
            self.assertTrue(loaded.restore_profile_defaults("g60s_pro"))
            profile = loaded.profile("g60s_pro")
            assert profile is not None
            self.assertEqual(profile.identity, "")
            self.assertEqual(profile.bindings, {})
            self.assertTrue(loaded.restore_all_defaults())
            self.assertTrue(loaded.profile("keypad").enabled)

    def test_generic_discovery_never_guesses_unknown_remote_identifiers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sysfs = os.path.join(tmp, "sys")
            # One unclassified keyboard-like device: it must stay a candidate.
            device = os.path.join(sysfs, "event7", "device")
            os.makedirs(os.path.join(device, "id"))
            os.makedirs(os.path.join(device, "capabilities"))
            for name, value in (("vendor", "beef"), ("product", "cafe"), ("bustype", "0003")):
                with open(os.path.join(device, "id", name), "w", encoding="utf-8") as handle:
                    handle.write(value + "\n")
            with open(os.path.join(device, "name"), "w", encoding="utf-8") as handle:
                handle.write("Owner air mouse\n")
            with open(os.path.join(device, "capabilities", "ev"), "w", encoding="utf-8") as handle:
                handle.write("2\n")  # bit 1 = EV_KEY
            with open(os.path.join(device, "capabilities", "key"), "w", encoding="utf-8") as handle:
                handle.write("100000000000\n")
            devices = remotes.discover_generic_inputs(sysfs, "/dev/input")
            self.assertEqual(len(devices), 1)
            self.assertEqual(devices[0].kind, "hid_candidate")
            self.assertEqual(devices[0].vendor, "beef")
            self.assertEqual(devices[0].product, "cafe")
            self.assertEqual(devices[0].path, "/dev/input/event7")
            self.assertFalse(devices[0].calibrated)


class TranslationTests(unittest.TestCase):
    def test_simultaneous_profiles_merge_custom_bindings_and_cardputer_protocol(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            clock = FakeClock()
            manager = remotes.RemoteManager(os.path.join(tmp, "remotes.json"), clock=clock)
            # Both profiles are active at once.
            self.assertTrue(manager.assign_button("g60s_pro", curses.KEY_F2, "last_channel"))
            self.assertEqual(manager.translate_key(curses.KEY_F1, now=1.0).action, "guide")
            clock.value = 2.0
            self.assertEqual(manager.translate_key(curses.KEY_F2, now=2.0).action, "last_channel")
            clock.value = 3.0
            self.assertEqual(manager.translate_key(curses.KEY_F6, now=3.0).action, "channel_up")
            clock.value = 4.0
            self.assertEqual(manager.translate_key(curses.KEY_F7, now=4.0).action, "channel_down")
            # Plain keyboard shortcuts pass through untouched.
            clock.value = 5.0
            self.assertIsNone(manager.translate_key(ord("g"), now=5.0).action)
            self.assertIsNone(manager.translate_key(curses.KEY_UP, now=5.0).action)
            # Disabling the Cardputer profile disables its protocol aliases only.
            manager.set_enabled("cardputer", False)
            clock.value = 6.0
            self.assertIsNone(manager.translate_key(curses.KEY_F1, now=6.0).action)
            clock.value = 7.0
            self.assertEqual(manager.translate_key(curses.KEY_F2, now=7.0).action, "last_channel")

    def test_duplicate_suppression_across_remotes_and_bindings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            clock = FakeClock(10.0)
            manager = remotes.RemoteManager(os.path.join(tmp, "remotes.json"), clock=clock, dedupe_ms=100)
            self.assertTrue(manager.assign_button("g60s_pro", curses.KEY_F2, "guide"))
            first = manager.translate_key(curses.KEY_F1, now=10.0)
            self.assertEqual(first.action, "guide")
            # Same action arriving from another enabled remote/alias inside the
            # dedupe window is suppressed.
            duplicate = manager.translate_key(curses.KEY_F2, now=10.04)
            self.assertTrue(duplicate.suppressed)
            self.assertIsNone(duplicate.action)
            # After the window, the action works again.
            later = manager.translate_key(curses.KEY_F1, now=10.20)
            self.assertEqual(later.action, "guide")
            # A different action is never suppressed.
            other = manager.translate_key(curses.KEY_F6, now=10.21)
            self.assertEqual(other.action, "channel_up")
            # Preview never records or consumes dedupe state.
            preview = manager.preview_key(curses.KEY_F6)
            self.assertEqual(preview.action, "channel_up")
            again = manager.translate_key(curses.KEY_F6, now=10.35)
            self.assertEqual(again.action, "channel_up")

    def test_custom_binding_lookup_and_conflict_report(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            manager = remotes.RemoteManager(os.path.join(tmp, "remotes.json"))
            manager.assign_button("g60s_pro", curses.KEY_F2, "home")
            manager.assign_button("keyboard", curses.KEY_F2, "guide")
            conflicts = manager.binding_conflicts()
            self.assertEqual(len(conflicts), 1)
            self.assertEqual(conflicts[0]["key"], "KEY_F2")
            self.assertEqual(conflicts[0]["action"], "home")
            self.assertEqual(conflicts[0]["existing_action"], "guide")


class StatusTests(unittest.TestCase):
    def test_connection_and_reconnection_status(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            manager = remotes.RemoteManager(os.path.join(tmp, "remotes.json"))
            spotlight = spotlight_device()
            manager.bind_identity("g60s_pro", candidate())
            present = [spotlight, candidate()]
            status = manager.refresh_status(present, now=1.0)
            self.assertTrue(status["keyboard"]["connected"])
            self.assertTrue(status["keypad"]["connected"])
            self.assertTrue(status["spotlight"]["connected"])
            self.assertTrue(status["g60s_pro"]["connected"])
            self.assertEqual(status["cardputer"]["state"], "not_bound")
            # Both bound devices disappear: state is reconnecting, not a fake connection.
            missing = manager.refresh_status([], now=2.0)
            self.assertFalse(missing["spotlight"]["connected"])
            self.assertEqual(missing["spotlight"]["state"], "reconnecting")
            self.assertFalse(missing["g60s_pro"]["connected"])
            self.assertEqual(missing["g60s_pro"]["state"], "reconnecting")
            # Reappearance increments reconnect counts.
            back = manager.refresh_status(present, now=3.0)
            self.assertTrue(back["spotlight"]["connected"])
            self.assertEqual(back["spotlight"]["reconnects"], 1)
            self.assertTrue(back["g60s_pro"]["connected"])
            self.assertEqual(back["g60s_pro"]["reconnects"], 1)
            self.assertIn("RECONNECTS: 1", manager.status_text("g60s_pro"))
            # Disabled profiles never report connected.
            manager.set_enabled("keypad", False)
            disabled = manager.refresh_status(present, now=4.0)
            self.assertFalse(disabled["keypad"]["connected"])
            self.assertEqual(disabled["keypad"]["state"], "disabled")

    def test_binding_identity_only_accepts_calibrated_remote_profiles(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            manager = remotes.RemoteManager(os.path.join(tmp, "remotes.json"))
            self.assertFalse(manager.bind_identity("keyboard", candidate()))
            self.assertFalse(manager.bind_identity("spotlight", candidate()))
            self.assertTrue(manager.bind_identity("cardputer", candidate("usb:1234:abcd:card")))
            profile = manager.profile("cardputer")
            assert profile is not None
            self.assertTrue(profile.paired)
            self.assertEqual(profile.vendor, "1234")
            self.assertTrue(manager.reset_identity("cardputer"))
            self.assertFalse(profile.paired)
            self.assertEqual(profile.identity, "")


class WizardTests(unittest.TestCase):
    def test_wizard_discovery_test_assign_and_restore_render(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            manager = remotes.RemoteManager(os.path.join(tmp, "remotes.json"))
            devices = [spotlight_device(), candidate()]
            with mock.patch.object(manager, "discover_devices", return_value=devices):
                wizard = RemoteWizardScreen(manager)
                frame = Frame(80, 30, False)
                wizard.render(frame)
                text = frame.to_text()
                self.assertIn("SETTINGS / REMOTES", text)
                self.assertIn("LOGITECH SPOTLIGHT", text)
                self.assertIn("G60S PRO AIR MOUSE", text)
                self.assertIn("DISCOVER DEVICES", text)
                # Test buttons view shows observed keys and pass-through.
                wizard.selected = 0  # Standard keyboard profile
                wizard.handle_key(10)
                self.assertEqual(wizard.view, "profile")
                wizard.selected = 1
                wizard.handle_key(10)
                self.assertEqual(wizard.view, "test")
                wizard.handle_key(ord("g"))
                self.assertIn("KEY_G", wizard.last_test)
                self.assertIn("PASS-THROUGH", wizard.last_test)
                wizard.handle_spotlight("pointer_single")
                self.assertIn("SPOTLIGHT_POINTER_SINGLE", wizard.last_test)
                wizard.handle_key(27)
                self.assertEqual(wizard.view, "profile")
                wizard.handle_key(27)
                self.assertEqual(wizard.view, "profiles")
                # G60S profile: bind observed candidate and add a custom assignment.
                profiles = manager.list_profiles()
                g60s_index = next(i for i, item in enumerate(profiles) if item.profile_id == "g60s_pro")
                wizard.selected = g60s_index
                wizard.handle_key(10)
                self.assertEqual(wizard.view, "profile")
                wizard.selected = 3  # bind discovered device
                wizard.handle_key(10)
                self.assertEqual(wizard.view, "discover")
                candidate_index = next(i for i, item in enumerate(wizard.devices) if item.kind == "hid_candidate")
                wizard.selected = candidate_index
                wizard.handle_key(10)
                self.assertEqual(wizard.view, "profile")
                self.assertEqual(manager.profile("g60s_pro").identity, "usb:1234:abcd:calibrated")
                wizard.selected = 2  # edit assignments
                wizard.handle_key(10)
                self.assertEqual(wizard.view, "assign")
                wizard.selected = 0  # add assignment
                wizard.handle_key(10)
                self.assertEqual(wizard.view, "choose_action")
                guide_index = remotes.VALID_ACTIONS.index("guide")
                wizard.selected = guide_index
                wizard.handle_key(10)
                self.assertEqual(wizard.view, "capture")
                wizard.handle_key(curses.KEY_F2)
                self.assertEqual(wizard.view, "assign")
                self.assertEqual(manager.profile("g60s_pro").bindings.get("KEY_F2"), "guide")
                # Rendering remains valid at 80x30 and ASCII.
                wizard.render(frame)
                self.assertIn("SETTINGS / REMOTES", frame.to_text())
                # Full restore from the main menu.
                wizard.handle_key(27)
                wizard.handle_key(27)
                wizard.selected = len(manager.list_profiles()) + 2  # Restore defaults
                wizard.handle_key(10)
                self.assertEqual(manager.profile("g60s_pro").bindings, {})
                self.assertEqual(manager.profile("g60s_pro").identity, "")

    def test_evtest_and_protocol_audit_contract(self) -> None:
        lines = remotes.evtest_calibration_lines()
        joined = "\n".join(lines)
        self.assertIn("evtest", joined)
        self.assertIn("G60S Pro", joined)
        self.assertIn("Do not guess", joined)
        self.assertIn("vendor/product", joined)
        self.assertEqual(remotes.CARDPUTER_FIRMWARE_URL, "https://github.com/Mattjhagen/MattFlix-Remote")
        self.assertEqual(remotes.PROTOCOL_KEY_ACTIONS, {
            "KEY_F1": "guide", "KEY_F2": "volume_down", "KEY_F3": "volume_up",
            "KEY_F4": "mute", "KEY_F5": "subtitles", "KEY_F6": "channel_up",
            "KEY_F7": "channel_down", "KEY_F8": "rewind", "KEY_F9": "fast_forward",
            "KEY_F10": "start_over", "KEY_F11": "go_live", "KEY_F12": "exit",
        })
        table = {row["key"]: row["action"] for row in remotes.protocol_table()}
        for key in ("KEY_UP", "KEY_DOWN", "ENTER", "ESC", "KEY_G", "KEY_Z", "SPACE"):
            self.assertIn(key, table)
        self.assertEqual(table["KEY_F1"], "guide")
        self.assertEqual(table["KEY_F6"], "channel_up")
        self.assertEqual(table["KEY_F7"], "channel_down")
        # Capture names for physical HID codes are stable.
        self.assertEqual(remotes.key_name_from_sysfs_code(103), "KEY_UP")
        self.assertEqual(remotes.key_name_from_sysfs_code(64), "KEY_F6")


class AppIntegrationTests(unittest.TestCase):
    def make_app(self, tmp: str):
        screen = FakeScreen(80, 30)
        renderer = HeadlessRenderer(80, 30)
        manager = remotes.RemoteManager(os.path.join(tmp, "remotes.json"))
        app = catflix.MattFlixApp(
            renderer, screen, cat_mode=False, mode="single", start_channel="mice",
            duration_seconds=None, fps=12, seed=2, remote_manager=manager,
        )
        return app, renderer, manager

    def test_settings_remotes_wizard_opens_renders_and_closes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app, renderer, _manager = self.make_app(tmp)
            app.open_home()
            app.home_selected = next(i for i, item in enumerate(catflix.HOME_APPS) if item["key"] == "settings")
            app.handle_key(10)
            app.home_settings_page = 1
            app.home_settings_selected = len(catflix.SETTING_ROWS) + 1
            frame = renderer.frame
            frame.clear()
            app.render(frame)
            self.assertIn("REMOTES - DISCOVER, TEST & ASSIGN", frame.to_text())
            app.handle_key(10)
            self.assertIsNotNone(app.remote_wizard)
            self.assertFalse(app.home_settings_open)
            frame.clear()
            app.render(frame)
            self.assertIn("SETTINGS / REMOTES", frame.to_text())
            # Digit keys are isolated while the wizard is open.
            app.handle_key(ord("4"))
            self.assertIsNone(app._digit_buffer)
            app.handle_key(27)
            self.assertIsNone(app.remote_wizard)
            self.assertTrue(app.home_settings_open)
            self.assertEqual(app.home_settings_page, 1)

    def test_cardputer_protocol_keys_drive_app_actions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app, renderer, manager = self.make_app(tmp)
            app.controller.resume()
            # F1 opens the guide from live playback.
            app.handle_key(curses.KEY_F1)
            self.assertTrue(app.guide_open)
            app.handle_key(27)
            # Disabling the Cardputer profile disables its protocol aliases.
            manager.set_enabled("cardputer", False)
            app.handle_key(curses.KEY_F1)
            self.assertFalse(app.guide_open)

    def test_custom_mapping_and_spotlight_legacy_preserved(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app, _renderer, manager = self.make_app(tmp)
            app.controller.resume()
            manager.assign_button("g60s_pro", curses.KEY_F2, "home")
            app.handle_key(curses.KEY_F2)
            self.assertTrue(app.home_open)
            app.close_home()
            # Default Spotlight mapping is still handled by the legacy path.
            with mock.patch.object(app, "_step_channel") as step:
                app._handle_spotlight_action(SimpleNamespace(kind="next"))
                step.assert_called_once_with(1)


if __name__ == "__main__":
    unittest.main()

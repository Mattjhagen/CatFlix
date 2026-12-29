"""Tests for Logitech Spotlight input, MattFlix mappings and controller handoff."""

from __future__ import annotations

import contextlib
import curses
import io
import os
import sys
import tempfile
import threading
import time
import unittest
from collections import deque
from importlib.machinery import SourceFileLoader
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import catflix
import spotlight
from engine import HeadlessRenderer
from tests.test_cli import FakeScreen

SCRIPT = os.path.join(ROOT, "scripts", "vulnwatch-catflix")
controller = SourceFileLoader("vulnwatch_catflix_controller_spotlight_tests", SCRIPT).load_module()


def _bitmap_text(bits, word_bits=spotlight.WORD_BITS) -> str:
    if not bits:
        return "0"
    count = max(bits) // word_bits + 1
    words = [0] * count
    for bit in bits:
        words[bit // word_bits] |= 1 << (bit % word_bits)
    return " ".join(f"{word:x}" for word in reversed(words))


def _make_sysfs(root: str, nodes):
    """Create a fake /sys/class/input tree. nodes: name -> dict."""
    for event_name, data in nodes.items():
        device = os.path.join(root, event_name, "device")
        os.makedirs(os.path.join(device, "id"), exist_ok=True)
        os.makedirs(os.path.join(device, "capabilities"), exist_ok=True)
        with open(os.path.join(device, "id", "vendor"), "w", encoding="utf-8") as handle:
            handle.write(data["vendor"] + "\n")
        with open(os.path.join(device, "id", "product"), "w", encoding="utf-8") as handle:
            handle.write(data["product"] + "\n")
        default_bus = "0005" if data["product"].lower() == "b503" else "0003"
        with open(os.path.join(device, "id", "bustype"), "w", encoding="utf-8") as handle:
            handle.write(str(data.get("bus", default_bus)) + "\n")
        with open(os.path.join(device, "name"), "w", encoding="utf-8") as handle:
            handle.write(data.get("name", event_name) + "\n")
        if "uniq" in data:
            with open(os.path.join(device, "uniq"), "w", encoding="utf-8") as handle:
                handle.write(str(data["uniq"]) + "\n")
        if "phys" in data:
            with open(os.path.join(device, "phys"), "w", encoding="utf-8") as handle:
                handle.write(str(data["phys"]) + "\n")
        with open(os.path.join(device, "capabilities", "ev"), "w", encoding="utf-8") as handle:
            handle.write(_bitmap_text(set(data.get("ev", []))) + "\n")
        with open(os.path.join(device, "capabilities", "key"), "w", encoding="utf-8") as handle:
            handle.write(_bitmap_text(set(data.get("key", []))) + "\n")


def _event(ev_type: int, code: int, value: int) -> bytes:
    return spotlight.EVENT_STRUCT.pack(0, 0, ev_type, code, value)


class DiscoveryTests(unittest.TestCase):
    def test_discovers_by_usb_id_and_capabilities_not_event_numbers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sysfs = os.path.join(tmp, "sys")
            os.makedirs(sysfs)
            _make_sysfs(
                sysfs,
                {
                    # Deliberately unusual event numbers, not event9/event10.
                    "event42": {
                        "vendor": "046d", "product": "c53e", "name": "Spotlight receiver",
                        "ev": {spotlight.EV_KEY, 4, 17}, "key": {spotlight.KEY_LEFT, spotlight.KEY_RIGHT},
                    },
                    "event43": {
                        "vendor": "046d", "product": "c53e", "name": "Spotlight receiver mouse",
                        "ev": {spotlight.EV_KEY, spotlight.EV_REL, 4}, "key": {spotlight.BTN_LEFT},
                    },
                    "event44": {
                        "vendor": "046d", "product": "c53e", "name": "Consumer control",
                        "ev": {spotlight.EV_KEY, spotlight.EV_REL, 3},
                        "key": {spotlight.KEY_LEFT, spotlight.KEY_RIGHT, spotlight.BTN_LEFT},
                    },
                    "event45": {
                        "vendor": "046d", "product": "c53e", "name": "System control",
                        "ev": {spotlight.EV_KEY}, "key": {0x100},
                    },
                    "event46": {
                        "vendor": "046d", "product": "c534", "name": "Other Logitech receiver",
                        "ev": {spotlight.EV_KEY, spotlight.EV_REL},
                        "key": {spotlight.KEY_LEFT, spotlight.KEY_RIGHT},
                    },
                    "event47": {
                        "vendor": "046d", "product": "4023", "name": "Wireless Keyboard paired with c534",
                        "ev": {spotlight.EV_KEY}, "key": {spotlight.KEY_LEFT, spotlight.KEY_RIGHT},
                    },
                    "event48": {
                        "vendor": "1234", "product": "5678", "name": "Unrelated keyboard",
                        "ev": {spotlight.EV_KEY}, "key": {spotlight.KEY_LEFT, spotlight.KEY_RIGHT},
                    },
                },
            )
            result = spotlight.discover_spotlight_devices(sysfs_input=sysfs, dev_input="/dev/input")
            selected = {item.role: item for item in result.devices}
            self.assertEqual(set(selected), {"buttons", "pointer"})
            self.assertEqual(selected["buttons"].path, "/dev/input/event42")
            self.assertEqual(selected["pointer"].path, "/dev/input/event43")
            self.assertEqual(
                {item.path for item in result.ignored},
                {"/dev/input/event44", "/dev/input/event45"},
            )
            excluded = {(item.path, item.product) for item in result.excluded_other_receiver}
            self.assertIn(("/dev/input/event46", "c534"), excluded)
            self.assertIn(("/dev/input/event47", "4023"), excluded)
            all_paths = {item.path for item in result.devices + result.ignored + result.excluded_other_receiver}
            self.assertNotIn("/dev/input/event48", all_paths)

    def test_missing_sysfs_is_quiet_and_empty(self) -> None:
        result = spotlight.discover_spotlight_devices(
            sysfs_input="/tmp/catflix-no-such-sysfs", dev_input="/dev/input"
        )
        self.assertEqual(result.devices, [])
        self.assertEqual(result.ignored, [])

    def test_bitmap_round_trip_and_diagnostics(self) -> None:
        bits = {0, 1, 63, 64, 105, 106, 272, 300}
        self.assertEqual(spotlight.parse_bitmap_words(_bitmap_text(bits)), frozenset(bits))
        with tempfile.TemporaryDirectory() as tmp:
            sysfs = os.path.join(tmp, "sys")
            os.makedirs(sysfs)
            _make_sysfs(
                sysfs,
                {
                    "event51": {
                        "vendor": "046d", "product": "c53e", "name": "Spotlight", "role": "",
                        "ev": {spotlight.EV_KEY}, "key": {spotlight.KEY_LEFT, spotlight.KEY_RIGHT},
                    },
                    "event52": {
                        "vendor": "046d", "product": "c53e", "name": "Spotlight Mouse",
                        "ev": {spotlight.EV_KEY, spotlight.EV_REL}, "key": {spotlight.BTN_LEFT},
                    },
                    "event53": {
                        "vendor": "046d", "product": "c534", "name": "Other receiver",
                        "ev": {spotlight.EV_KEY}, "key": {spotlight.KEY_LEFT, spotlight.KEY_RIGHT},
                    },
                },
            )
            text = "\n".join(
                spotlight.spotlight_diagnostics_lines(
                    sysfs_root=sysfs, dev_root="/dev/input", double_click_ms=500
                )
            )
            self.assertIn("receiver=046d:c53e", text)
            self.assertIn("excluded_receiver=046d:c534", text)
            self.assertIn("double_click=500ms", text)
            self.assertIn("role=buttons path=/dev/input/event51", text)
            self.assertIn("role=pointer path=/dev/input/event52", text)
            self.assertIn("excluded other Logitech interfaces", text)
            self.assertIn("event53", text)


class BluetoothDiscoveryTests(unittest.TestCase):
    def test_bluetooth_b503_discovery_roles_and_bus_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sysfs = os.path.join(tmp, "sys")
            os.makedirs(sysfs)
            mac = "f1:37:2f:5c:39:d2"
            _make_sysfs(
                sysfs,
                {
                    "event21": {
                        "vendor": "046d", "product": "b503", "bus": "0005",
                        "name": "SPOTLIGHT Keyboard", "uniq": mac,
                        "ev": {spotlight.EV_KEY, spotlight.EV_REL, 4},
                        "key": {spotlight.KEY_LEFT, spotlight.KEY_RIGHT, 1, 30, 31},
                    },
                    "event22": {
                        "vendor": "046d", "product": "b503", "bus": "0005",
                        "name": "SPOTLIGHT Mouse", "uniq": mac,
                        "ev": {spotlight.EV_KEY, spotlight.EV_REL},
                        "key": {spotlight.BTN_LEFT},
                    },
                    # Same product but wrong bus: must be rejected, not opened.
                    "event23": {
                        "vendor": "046d", "product": "b503", "bus": "0003",
                        "name": "SPOTLIGHT Keyboard wrong bus", "uniq": mac,
                        "ev": {spotlight.EV_KEY}, "key": {spotlight.KEY_LEFT, spotlight.KEY_RIGHT},
                    },
                    # USB product on Bluetooth bus: also rejected.
                    "event24": {
                        "vendor": "046d", "product": "c53e", "bus": "0005",
                        "name": "Spotlight wrong bus", "uniq": mac,
                        "ev": {spotlight.EV_KEY}, "key": {spotlight.KEY_LEFT, spotlight.KEY_RIGHT},
                    },
                    # Unrelated Bluetooth keyboard: never listed as a candidate.
                    "event25": {
                        "vendor": "1234", "product": "b503", "bus": "0005",
                        "name": "Unrelated Bluetooth keyboard", "uniq": "aa:bb:cc:dd:ee:ff",
                        "ev": {spotlight.EV_KEY}, "key": {spotlight.KEY_LEFT, spotlight.KEY_RIGHT},
                    },
                    # c534 receiver remains excluded.
                    "event26": {
                        "vendor": "046d", "product": "c534", "bus": "0003",
                        "name": "Other Logitech receiver",
                        "ev": {spotlight.EV_KEY}, "key": {spotlight.KEY_LEFT, spotlight.KEY_RIGHT},
                    },
                    # Valid b503 but unsupported capabilities.
                    "event27": {
                        "vendor": "046d", "product": "b503", "bus": "0005",
                        "name": "SPOTLIGHT extra", "uniq": mac,
                        "ev": {spotlight.EV_KEY}, "key": {spotlight.KEY_LEFT},
                    },
                },
            )
            result = spotlight.discover_spotlight_devices(sysfs_input=sysfs, dev_input="/dev/input")
            self.assertEqual(result.transport, "bluetooth")
            self.assertEqual(result.transports_available, ["bluetooth"])
            selected = {item.role: item for item in result.devices}
            self.assertEqual(set(selected), {"buttons", "pointer"})
            self.assertEqual(selected["buttons"].path, "/dev/input/event21")
            self.assertEqual(selected["pointer"].path, "/dev/input/event22")
            for item in selected.values():
                self.assertEqual(item.product, "b503")
                self.assertEqual(item.bus, "0005")
                self.assertEqual(item.transport, "bluetooth")
                self.assertEqual(item.identity, f"bluetooth:046d:b503:{mac}")
            ignored = {item.path: item for item in result.ignored}
            self.assertIn("/dev/input/event23", ignored)
            self.assertIn("bus mismatch", ignored["/dev/input/event23"].reason)
            self.assertIn("/dev/input/event24", ignored)
            self.assertIn("bus mismatch", ignored["/dev/input/event24"].reason)
            self.assertIn("/dev/input/event27", ignored)
            self.assertNotIn("/dev/input/event25", ignored)
            all_paths = {item.path for item in result.devices + result.ignored + result.excluded_other_receiver}
            self.assertNotIn("/dev/input/event25", all_paths)
            self.assertIn("/dev/input/event26", {item.path for item in result.excluded_other_receiver})

    def test_bluetooth_preferred_over_usb_without_opening_both(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sysfs = os.path.join(tmp, "sys")
            os.makedirs(sysfs)
            _make_sysfs(
                sysfs,
                {
                    "event31": {
                        "vendor": "046d", "product": "c53e", "bus": "0003",
                        "name": "Spotlight USB Keyboard", "phys": "usb-1:1",
                        "ev": {spotlight.EV_KEY}, "key": {spotlight.KEY_LEFT, spotlight.KEY_RIGHT},
                    },
                    "event32": {
                        "vendor": "046d", "product": "c53e", "bus": "0003",
                        "name": "Spotlight USB Mouse", "phys": "usb-1:2",
                        "ev": {spotlight.EV_KEY, spotlight.EV_REL}, "key": {spotlight.BTN_LEFT},
                    },
                    "event41": {
                        "vendor": "046d", "product": "b503", "bus": "0005",
                        "name": "SPOTLIGHT Keyboard", "uniq": "f1:37:2f:5c:39:d2",
                        "ev": {spotlight.EV_KEY, spotlight.EV_REL},
                        "key": {spotlight.KEY_LEFT, spotlight.KEY_RIGHT, 30},
                    },
                    "event42": {
                        "vendor": "046d", "product": "b503", "bus": "0005",
                        "name": "SPOTLIGHT Mouse", "uniq": "f1:37:2f:5c:39:d2",
                        "ev": {spotlight.EV_KEY, spotlight.EV_REL}, "key": {spotlight.BTN_LEFT},
                    },
                },
            )
            result = spotlight.discover_spotlight_devices(sysfs_input=sysfs, dev_input="/dev/input")
            self.assertEqual(result.transport, "bluetooth")
            self.assertEqual(result.transports_available, ["bluetooth", "usb"])
            self.assertEqual({item.path for item in result.devices}, {"/dev/input/event41", "/dev/input/event42"})
            ignored = {item.path: item for item in result.ignored}
            self.assertIn("/dev/input/event31", ignored)
            self.assertIn("/dev/input/event32", ignored)
            self.assertIn("bluetooth preferred", ignored["/dev/input/event31"].reason)
            self.assertIn("bluetooth preferred", ignored["/dev/input/event32"].reason)

    def test_usb_fallback_and_identity_pairing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sysfs = os.path.join(tmp, "sys")
            os.makedirs(sysfs)
            _make_sysfs(
                sysfs,
                {
                    "event51": {
                        "vendor": "046d", "product": "c53e", "bus": "0003",
                        "name": "Spotlight USB Keyboard", "phys": "usb-2:1",
                        "ev": {spotlight.EV_KEY}, "key": {spotlight.KEY_LEFT, spotlight.KEY_RIGHT},
                    },
                    "event52": {
                        "vendor": "046d", "product": "c53e", "bus": "0003",
                        "name": "Spotlight USB Mouse", "phys": "usb-2:2",
                        "ev": {spotlight.EV_KEY, spotlight.EV_REL}, "key": {spotlight.BTN_LEFT},
                    },
                },
            )
            result = spotlight.discover_spotlight_devices(sysfs_input=sysfs, dev_input="/dev/input")
            self.assertEqual(result.transport, "usb")
            self.assertEqual(result.transports_available, ["usb"])
            self.assertEqual({item.path for item in result.devices}, {"/dev/input/event51", "/dev/input/event52"})
            for item in result.devices:
                self.assertEqual(item.bus, "0003")
                self.assertEqual(item.transport, "usb")

        # With two Bluetooth identities, pair the keyboard and mouse by uniq.
        with tempfile.TemporaryDirectory() as tmp:
            sysfs = os.path.join(tmp, "sys")
            os.makedirs(sysfs)
            _make_sysfs(
                sysfs,
                {
                    "event61": {
                        "vendor": "046d", "product": "b503", "bus": "0005",
                        "name": "SPOTLIGHT Keyboard", "uniq": "aa:aa:aa:aa:aa:aa",
                        "ev": {spotlight.EV_KEY, spotlight.EV_REL},
                        "key": {spotlight.KEY_LEFT, spotlight.KEY_RIGHT},
                    },
                    "event62": {
                        "vendor": "046d", "product": "b503", "bus": "0005",
                        "name": "SPOTLIGHT Mouse other", "uniq": "bb:bb:bb:bb:bb:bb",
                        "ev": {spotlight.EV_KEY, spotlight.EV_REL}, "key": {spotlight.BTN_LEFT},
                    },
                    "event63": {
                        "vendor": "046d", "product": "b503", "bus": "0005",
                        "name": "SPOTLIGHT Mouse", "uniq": "aa:aa:aa:aa:aa:aa",
                        "ev": {spotlight.EV_KEY, spotlight.EV_REL}, "key": {spotlight.BTN_LEFT},
                    },
                },
            )
            result = spotlight.discover_spotlight_devices(sysfs_input=sysfs, dev_input="/dev/input")
            selected = {item.role: item for item in result.devices}
            self.assertEqual(selected["buttons"].path, "/dev/input/event61")
            self.assertEqual(selected["pointer"].path, "/dev/input/event63")
            self.assertEqual(selected["buttons"].identity, selected["pointer"].identity)
            self.assertIn("/dev/input/event62", {item.path for item in result.ignored})

    def test_diagnostics_reports_transport_connection_state_and_access(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sysfs = os.path.join(tmp, "sys")
            dev = os.path.join(tmp, "dev")
            os.makedirs(sysfs)
            os.makedirs(dev)
            mac = "f1:37:2f:5c:39:d2"
            _make_sysfs(
                sysfs,
                {
                    "event71": {
                        "vendor": "046d", "product": "b503", "bus": "0005",
                        "name": "SPOTLIGHT Keyboard", "uniq": mac,
                        "ev": {spotlight.EV_KEY, spotlight.EV_REL},
                        "key": {spotlight.KEY_LEFT, spotlight.KEY_RIGHT},
                    },
                    "event72": {
                        "vendor": "046d", "product": "b503", "bus": "0005",
                        "name": "SPOTLIGHT Mouse", "uniq": mac,
                        "ev": {spotlight.EV_KEY, spotlight.EV_REL}, "key": {spotlight.BTN_LEFT},
                    },
                },
            )
            for node in ("event71", "event72"):
                open(os.path.join(dev, node), "w").close()
            # Isolate the read-only diagnostics probe from any live MattFlix
            # instance that may own the user's real ownership lock.
            lock_env = {"CATFLIX_SPOTLIGHT_LOCK_FILE": os.path.join(tmp, "spotlight.lock")}
            with mock.patch.dict(os.environ, lock_env, clear=False):
                text = "\n".join(
                    spotlight.spotlight_diagnostics_lines(
                        sysfs_root=sysfs, dev_root=dev, double_click_ms=350
                    )
                )
            self.assertIn("receiver=046d:c53e", text)
            self.assertIn("bluetooth=046d:b503", text)
            self.assertIn("transport_preference=bluetooth>usb", text)
            self.assertIn("selected_transport=bluetooth", text)
            self.assertIn("selection_policy=bluetooth (usb fallback", text)
            self.assertIn("device_selection=buttons=", text)
            self.assertIn("connection_state=available", text)
            self.assertIn("bus=0005 transport=bluetooth", text)
            self.assertIn("readable=yes", text)
            self.assertIn("openable=yes", text)
            self.assertIn("selected role=buttons path=", text)
            self.assertIn("selected role=pointer path=", text)

            # Unprivileged permission failure is reported honestly, not hidden.
            os.chmod(os.path.join(dev, "event71"), 0)
            os.chmod(os.path.join(dev, "event72"), 0)
            try:
                with mock.patch.dict(os.environ, lock_env, clear=False):
                    denied = "\n".join(
                        spotlight.spotlight_diagnostics_lines(sysfs_root=sysfs, dev_root=dev)
                    )
            finally:
                os.chmod(os.path.join(dev, "event71"), 0o600)
                os.chmod(os.path.join(dev, "event72"), 0o600)
            self.assertIn("connection_state=permission_denied", denied)
            self.assertIn("readable=no", denied)
            self.assertIn("permission hint", denied)


class EventAndClickTests(unittest.TestCase):
    def test_parse_input_events_handles_partial_records_and_ignores_non_keys(self) -> None:
        data = (
            _event(spotlight.EV_KEY, spotlight.KEY_RIGHT, 1)
            + _event(spotlight.EV_KEY, spotlight.KEY_RIGHT, 0)
            + _event(spotlight.EV_KEY, spotlight.KEY_LEFT, 1)
            + _event(spotlight.EV_REL, 0, 5)
            + _event(spotlight.EV_KEY, spotlight.BTN_LEFT, 1)
            + _event(spotlight.EV_KEY, spotlight.BTN_LEFT, 0)
        )
        cut = spotlight.EVENT_SIZE + 5
        events, remainder = spotlight.parse_input_events(data[:cut])
        self.assertEqual(len(events), 1)
        self.assertEqual(remainder, data[spotlight.EVENT_SIZE:cut])
        more, remainder = spotlight.parse_input_events(data[cut:], remainder)
        events.extend(more)
        self.assertEqual(remainder, b"")
        self.assertEqual(
            events,
            [
                (spotlight.EV_KEY, spotlight.KEY_RIGHT, 1),
                (spotlight.EV_KEY, spotlight.KEY_RIGHT, 0),
                (spotlight.EV_KEY, spotlight.KEY_LEFT, 1),
                (spotlight.EV_REL, 0, 5),
                (spotlight.EV_KEY, spotlight.BTN_LEFT, 1),
                (spotlight.EV_KEY, spotlight.BTN_LEFT, 0),
            ],
        )

    def test_click_decoder_waits_for_double_click_window(self) -> None:
        decoder = spotlight.ClickDecoder(0.30)
        self.assertEqual(decoder.press(0.0), [])
        self.assertEqual(decoder.poll(0.20), [])
        self.assertEqual(decoder.poll(0.30), [spotlight.SpotlightAction("pointer_single", 0.30, spotlight.BTN_LEFT)])
        self.assertFalse(decoder.pending)

        decoder = spotlight.ClickDecoder(0.30)
        self.assertEqual(decoder.press(0.0), [])
        self.assertEqual(decoder.press(0.20), [spotlight.SpotlightAction("pointer_double", 0.20, spotlight.BTN_LEFT)])
        self.assertEqual(decoder.poll(0.60), [])
        self.assertFalse(decoder.pending)

        # A second press after the window closes the first single and starts a new pending click.
        decoder = spotlight.ClickDecoder(0.30)
        self.assertEqual(decoder.press(0.0), [])
        actions = decoder.press(0.40)
        self.assertEqual(actions, [spotlight.SpotlightAction("pointer_single", 0.40, spotlight.BTN_LEFT)])
        self.assertTrue(decoder.pending)
        self.assertEqual(len(decoder.poll(0.71)), 1)
        self.assertEqual(decoder.poll(0.71), [])

        # A configurable window changes when the single click is emitted.
        short = spotlight.ClickDecoder(0.10)
        self.assertEqual(short.press(0.0), [])
        self.assertEqual(short.poll(0.09), [])
        self.assertEqual(len(short.poll(0.10)), 1)


class FakeSpec:
    """Fake device discovery/opener for SpotlightInput tests."""

    def __init__(self) -> None:
        self.paths = []  # list of (path, role)
        self.pipes = {}  # path -> latest (read_fd, write_fd)
        self.all_pipes = []  # every (read_fd, write_fd) for safe cleanup
        self.open_count = {}  # path -> number of opens
        self.grab_calls = []
        self.grab_ok = True
        self.open_errors = set()
        self.transport_by_path = {}
        self.bus_by_path = {}
        self.identity_by_path = {}
        self.stat_keys = {}  # path -> fake device-node stat key, None if absent
        self.lock = threading.Lock()

    def discovery(self):
        with self.lock:
            out = []
            for path, role in self.paths:
                transport = self.transport_by_path.get(path, "unknown")
                out.append(
                    spotlight.DeviceInfo(
                        path=path,
                        sysfs=path,
                        name=path,
                        vendor="046d",
                        product=spotlight.SPOTLIGHT_BLUETOOTH_PRODUCT if transport == "bluetooth" else "c53e",
                        role=role,
                        bus=self.bus_by_path.get(path, "0005" if transport == "bluetooth" else "0003"),
                        transport=transport,
                        identity=self.identity_by_path.get(path, path),
                    )
                )
            return out

    def stat(self, path: str):
        with self.lock:
            return self.stat_keys.get(path)

    def opener(self, path: str) -> int:
        if path in self.open_errors:
            raise PermissionError(13, "Permission denied")
        read_fd, write_fd = os.pipe()
        os.set_blocking(read_fd, False)
        with self.lock:
            self.pipes[path] = (read_fd, write_fd)
            self.all_pipes.append((read_fd, write_fd))
            self.open_count[path] = self.open_count.get(path, 0) + 1
        return read_fd

    def grabber(self, fd: int, enable: bool) -> bool:
        self.grab_calls.append((fd, enable))
        return self.grab_ok

    def write(self, path: str, data: bytes) -> None:
        with self.lock:
            write_fd = self.pipes[path][1]
        os.write(write_fd, data)

    def close_writer(self, path: str) -> None:
        with self.lock:
            item = self.pipes.get(path)
        if item:
            try:
                os.close(item[1])
            except OSError:
                pass
        with self.lock:
            self.pipes.pop(path, None)

    def cleanup(self) -> None:
        with self.lock:
            pipes = list(self.all_pipes)
            self.all_pipes = []
        for read_fd, write_fd in pipes:
            for fd in (read_fd, write_fd):
                try:
                    os.close(fd)
                except OSError:
                    pass


def _wait_action(instance, timeout=1.5):
    action = instance.pop_action(timeout=timeout)
    return action


class SpotlightInputTests(unittest.TestCase):
    def setUp(self) -> None:
        self.cleanups = []

    def tearDown(self) -> None:
        for cleanup in reversed(self.cleanups):
            try:
                cleanup()
            except Exception:
                pass

    def _make(self, **kwargs):
        spec = FakeSpec()
        self.cleanups.append(spec.cleanup)
        lock_dir = tempfile.mkdtemp(prefix="catflix-spotlight-lock-")
        self.cleanups.append(lambda: __import__("shutil").rmtree(lock_dir, ignore_errors=True))
        kwargs.setdefault("lock_file", os.path.join(lock_dir, "spotlight.lock"))
        instance = spotlight.SpotlightInput(
            double_click_ms=120,
            rescan_seconds=0.03,
            discovery=spec.discovery,
            opener=spec.opener,
            grabber=spec.grabber,
            stat_fn=spec.stat,
            **kwargs,
        )
        self.cleanups.append(instance.stop)
        return spec, instance

    def test_next_back_and_releases_ignored_and_grab_release(self) -> None:
        spec, instance = self._make()
        spec.paths = [("/dev/input/fake-buttons", "buttons")]
        instance.start()
        self.assertIsNone(instance.safety_error())
        self.assertTrue(instance.active_handles()[0][1])
        spec.write("/dev/input/fake-buttons", _event(spotlight.EV_KEY, spotlight.KEY_RIGHT, 1))
        action = _wait_action(instance)
        self.assertEqual(action.kind, "back")
        spec.write(
            "/dev/input/fake-buttons",
            _event(spotlight.EV_KEY, spotlight.KEY_RIGHT, 0)
            + _event(spotlight.EV_KEY, spotlight.KEY_RIGHT, 2)
            + _event(spotlight.EV_KEY, spotlight.KEY_LEFT, 1)
            + _event(spotlight.EV_KEY, spotlight.KEY_LEFT, 0),
        )
        action = _wait_action(instance)
        self.assertEqual(action.kind, "next")
        self.assertIsNone(instance.pop_action(timeout=0.15))
        self.assertFalse(instance.suppress_terminal_arrow("right"))
        instance.stop()
        self.assertIn(True, [enable for _fd, enable in spec.grab_calls])
        self.assertIn(False, [enable for _fd, enable in spec.grab_calls])
        self.assertEqual(instance.active_handles(), [])

    def test_pointer_motion_ignored_and_double_click_detected_without_early_single(self) -> None:
        spec, instance = self._make()
        spec.paths = [("/dev/input/fake-pointer", "pointer")]
        instance.start()
        start = time.monotonic()
        # Movement must not produce actions.
        spec.write(
            "/dev/input/fake-pointer",
            _event(spotlight.EV_REL, 0, 12)
            + _event(spotlight.EV_REL, 1, -3)
            + _event(spotlight.EV_KEY, spotlight.BTN_LEFT, 0),
        )
        self.assertIsNone(instance.pop_action(timeout=0.05))
        # Two distinct click sequences inside the 120 ms window -> one double.
        spec.write(
            "/dev/input/fake-pointer",
            _event(spotlight.EV_KEY, spotlight.BTN_LEFT, 1)
            + _event(spotlight.EV_KEY, spotlight.BTN_LEFT, 0)
            + _event(spotlight.EV_KEY, spotlight.BTN_LEFT, 1)
            + _event(spotlight.EV_KEY, spotlight.BTN_LEFT, 0),
        )
        action = _wait_action(instance)
        self.assertEqual(action.kind, "pointer_double")
        self.assertLess(time.monotonic() - start, 0.5)
        self.assertIsNone(instance.pop_action(timeout=0.18))
        # One click is delayed until the double-click window closes.
        spec.write("/dev/input/fake-pointer", _event(spotlight.EV_KEY, spotlight.BTN_LEFT, 1))
        started = time.monotonic()
        action = _wait_action(instance)
        self.assertEqual(action.kind, "pointer_single")
        self.assertGreaterEqual(time.monotonic() - started, 0.06)

    def test_ungrabbed_fallback_suppresses_only_matching_terminal_arrow(self) -> None:
        spec, instance = self._make()
        spec.grab_ok = False
        spec.paths = [("/dev/input/fake-buttons", "buttons")]
        instance.start()
        self.assertIsNotNone(instance.safety_error())
        spec.write("/dev/input/fake-buttons", _event(spotlight.EV_KEY, spotlight.KEY_RIGHT, 1))
        self.assertEqual(_wait_action(instance).kind, "back")
        self.assertTrue(instance.suppress_terminal_arrow("right"))
        self.assertFalse(instance.suppress_terminal_arrow("left"))
        # After the dedupe window, keyboard arrows are not suppressed.
        time.sleep(spotlight.DEFAULT_DEDUPE_MS / 1000.0 + 0.06)
        self.assertFalse(instance.suppress_terminal_arrow("right"))

    def test_usb_disconnect_and_reconnect_uses_new_event_node(self) -> None:
        spec, instance = self._make()
        spec.paths = [("/dev/input/event91", "buttons")]
        instance.start()
        spec.write("/dev/input/event91", _event(spotlight.EV_KEY, spotlight.KEY_RIGHT, 1))
        self.assertEqual(_wait_action(instance).kind, "back")
        # Unplug: remove the sysfs node and close the old event stream.
        spec.paths = []
        spec.close_writer("/dev/input/event91")
        deadline = time.monotonic() + 1.5
        while time.monotonic() < deadline and instance.active_handles():
            time.sleep(0.02)
        self.assertEqual(instance.active_handles(), [])
        # Reconnect: same receiver gets a different event number.
        spec.paths = [("/dev/input/event123", "buttons")]
        deadline = time.monotonic() + 1.5
        while time.monotonic() < deadline and not any(
            info.path == "/dev/input/event123" for info, _grabbed in instance.active_handles()
        ):
            time.sleep(0.02)
        self.assertTrue(any(info.path == "/dev/input/event123" for info, _g in instance.active_handles()))
        self.assertIsNone(instance.safety_error())
        spec.write("/dev/input/event123", _event(spotlight.EV_KEY, spotlight.KEY_LEFT, 1))
        self.assertEqual(_wait_action(instance).kind, "next")

    def test_bluetooth_buttons_pointer_mappings_and_duplicate_prevention(self) -> None:
        spec, instance = self._make()
        spec.paths = [
            ("/dev/input/event9", "buttons"),
            ("/dev/input/event9", "buttons"),  # duplicate discovery entry
            ("/dev/input/event10", "pointer"),
        ]
        for path in ("/dev/input/event9", "/dev/input/event10"):
            spec.transport_by_path[path] = "bluetooth"
            spec.identity_by_path[path] = "bluetooth:046d:b503:f1:37:2f:5c:39:d2"
        instance.start()
        self.assertEqual(instance.selected_transport(), "bluetooth")
        self.assertEqual(instance.connection_state(), "connected")
        self.assertEqual(len(instance.active_handles()), 2)
        self.assertEqual(spec.open_count.get("/dev/input/event9"), 1)
        self.assertEqual(spec.open_count.get("/dev/input/event10"), 1)
        self.assertIn("runtime_selected_transport=bluetooth", "\n".join(instance.diagnostics_lines()))
        self.assertIn("connection_state=connected", "\n".join(instance.diagnostics_lines()))
        spec.write("/dev/input/event9", _event(spotlight.EV_KEY, spotlight.KEY_RIGHT, 1))
        self.assertEqual(_wait_action(instance).kind, "back")
        self.assertIsNone(instance.pop_action(timeout=0.12))
        spec.write("/dev/input/event9", _event(spotlight.EV_KEY, spotlight.KEY_LEFT, 1))
        self.assertEqual(_wait_action(instance).kind, "next")
        spec.write(
            "/dev/input/event10",
            _event(spotlight.EV_KEY, spotlight.BTN_LEFT, 1)
            + _event(spotlight.EV_KEY, spotlight.BTN_LEFT, 0)
            + _event(spotlight.EV_KEY, spotlight.BTN_LEFT, 1)
            + _event(spotlight.EV_KEY, spotlight.BTN_LEFT, 0),
        )
        self.assertEqual(_wait_action(instance).kind, "pointer_double")

    def test_invalid_transport_identity_is_never_opened_or_grabbed(self) -> None:
        spec, instance = self._make()
        spec.paths = [("/dev/input/event99", "buttons")]
        spec.transport_by_path["/dev/input/event99"] = "bluetooth"
        spec.bus_by_path["/dev/input/event99"] = "0003"  # wrong bus for b503
        instance.start()
        self.assertEqual(instance.active_handles(), [])
        self.assertNotIn("/dev/input/event99", spec.open_count)
        self.assertEqual(spec.grab_calls, [])
        self.assertEqual(instance.connection_state(), "no_devices")
        self.assertIn(
            "vendor/product/bus validation failed",
            " ".join(item.reason for item in instance.ignored_devices()),
        )

    def test_bluetooth_recreated_same_event_number_reopens_stale_fds(self) -> None:
        spec, instance = self._make()
        paths = ["/dev/input/event9", "/dev/input/event10"]
        spec.paths = [(paths[0], "buttons"), (paths[1], "pointer")]
        for index, path in enumerate(paths):
            spec.transport_by_path[path] = "bluetooth"
            spec.identity_by_path[path] = "bluetooth:046d:b503:old-mac"
            spec.stat_keys[path] = (13, 73 + index, 1000)
        instance.start()
        self.assertEqual(instance.connection_state(), "connected")
        self.assertEqual(len(instance.active_handles()), 2)
        spec.write(paths[0], _event(spotlight.EV_KEY, spotlight.KEY_RIGHT, 1))
        self.assertEqual(_wait_action(instance).kind, "back")

        # Bluetooth sleep/reconnect recreated both nodes with the same event
        # numbers but new sysfs identity and device-node metadata.  Old fds are
        # still open, so identity/stat checks (not EOF) must detect the change.
        for index, path in enumerate(paths):
            spec.identity_by_path[path] = "bluetooth:046d:b503:new-mac"
            spec.stat_keys[path] = (13, 73 + index, 2000)
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            if (
                spec.open_count.get(paths[0]) == 2
                and spec.open_count.get(paths[1]) == 2
                and instance.connection_state() == "connected"
            ):
                break
            time.sleep(0.02)
        self.assertEqual(spec.open_count.get(paths[0]), 2)
        self.assertEqual(spec.open_count.get(paths[1]), 2)
        self.assertGreaterEqual(instance.reconnect_count(), 1)
        self.assertEqual(len(instance.active_handles()), 2)
        self.assertIsNone(instance.safety_error())
        self.assertFalse(instance.suppress_terminal_arrow("right"))
        spec.write(paths[0], _event(spotlight.EV_KEY, spotlight.KEY_RIGHT, 1))
        self.assertEqual(_wait_action(instance).kind, "back")
        spec.write(paths[1], _event(spotlight.EV_KEY, spotlight.BTN_LEFT, 1))
        self.assertEqual(_wait_action(instance).kind, "pointer_single")

    def test_bluetooth_sleep_disappear_and_reconnect_same_event_node(self) -> None:
        spec, instance = self._make()
        paths = ["/dev/input/event9", "/dev/input/event10"]
        spec.paths = [(paths[0], "buttons"), (paths[1], "pointer")]
        for path in paths:
            spec.transport_by_path[path] = "bluetooth"
            spec.identity_by_path[path] = "bluetooth:046d:b503:f1:37:2f:5c:39:d2"
        instance.start()
        self.assertEqual(instance.connection_state(), "connected")

        # Bluetooth sleeps: sysfs disappears and the old streams close.
        spec.paths = []
        for path in paths:
            spec.close_writer(path)
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline and instance.active_handles():
            time.sleep(0.02)
        self.assertEqual(instance.active_handles(), [])
        self.assertIn(instance.connection_state(), ("reconnecting", "disconnected", "no_devices"))

        # Bluetooth wakes and reuses the same event numbers.
        spec.paths = [(paths[0], "buttons"), (paths[1], "pointer")]
        deadline = time.monotonic() + 2.5
        while time.monotonic() < deadline and len(instance.active_handles()) < 2:
            time.sleep(0.02)
        self.assertEqual(len(instance.active_handles()), 2)
        self.assertEqual(instance.connection_state(), "connected")
        self.assertGreaterEqual(instance.reconnect_count(), 1)
        self.assertEqual(instance.selected_transport(), "bluetooth")
        self.assertIsNone(instance.safety_error())
        spec.write(paths[1], _event(spotlight.EV_KEY, spotlight.BTN_LEFT, 1))
        self.assertEqual(_wait_action(instance).kind, "pointer_single")

    def test_bluetooth_adapter_disconnect_reconnect_new_nodes_without_restart(self) -> None:
        spec, instance = self._make()
        old_paths = ["/dev/input/event9", "/dev/input/event10"]
        spec.paths = [(old_paths[0], "buttons"), (old_paths[1], "pointer")]
        for path in old_paths:
            spec.transport_by_path[path] = "bluetooth"
            spec.identity_by_path[path] = "bluetooth:046d:b503:old-mac"
        instance.start()
        self.assertEqual(instance.connection_state(), "connected")
        self.assertEqual(len(instance.active_handles()), 2)

        # Adapter failure: every Bluetooth node disappears and streams close.
        spec.paths = []
        for path in old_paths:
            spec.close_writer(path)
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline and instance.active_handles():
            time.sleep(0.02)
        self.assertEqual(instance.active_handles(), [])
        self.assertIn(instance.connection_state(), ("reconnecting", "disconnected", "no_devices"))

        # Recovery without restart: new event numbers and identity appear.
        new_paths = ["/dev/input/event41", "/dev/input/event42"]
        for path in new_paths:
            spec.transport_by_path[path] = "bluetooth"
            spec.identity_by_path[path] = "bluetooth:046d:b503:new-mac"
        spec.paths = [(new_paths[0], "buttons"), (new_paths[1], "pointer")]
        deadline = time.monotonic() + 2.5
        while time.monotonic() < deadline and len(instance.active_handles()) < 2:
            time.sleep(0.02)
        self.assertEqual(len(instance.active_handles()), 2)
        self.assertEqual(instance.connection_state(), "connected")
        self.assertEqual(instance.selected_transport(), "bluetooth")
        self.assertGreaterEqual(instance.reconnect_count(), 1)
        self.assertIsNone(instance.safety_error())
        self.assertFalse(instance.suppress_terminal_arrow("right"))
        # The reversed mapping works on the rediscovered nodes.
        spec.write(new_paths[0], _event(spotlight.EV_KEY, spotlight.KEY_RIGHT, 1))
        self.assertEqual(_wait_action(instance).kind, "back")
        spec.write(new_paths[0], _event(spotlight.EV_KEY, spotlight.KEY_LEFT, 1))
        self.assertEqual(_wait_action(instance).kind, "next")
        spec.write(new_paths[1], _event(spotlight.EV_KEY, spotlight.BTN_LEFT, 1))
        self.assertEqual(_wait_action(instance).kind, "pointer_single")

    def test_permission_error_reports_safety_error_without_crashing(self) -> None:
        spec, instance = self._make()
        spec.paths = [("/dev/input/no-access", "buttons")]
        spec.open_errors.add("/dev/input/no-access")
        instance.start()
        self.assertIsNone(_wait_action(instance, timeout=0.1))
        error = instance.safety_error()
        self.assertIsNotNone(error)
        self.assertIn("Permission denied", error)
        self.assertIn("/dev/input/no-access", error)
        self.assertIn("/dev/input/no-access", instance.open_errors())
        self.assertEqual(instance.connection_state(), "permission_denied")
        runtime = "\n".join(instance.diagnostics_lines())
        self.assertIn("connection_state=permission_denied", runtime)
        self.assertIn("open_error=/dev/input/no-access: Permission denied", runtime)

    def test_semantic_buttons_short_and_long_press(self) -> None:
        spec, instance = self._make(semantic_buttons=True, long_press_ms=70)
        spec.paths = [("/dev/input/fake-buttons", "buttons"), ("/dev/input/fake-pointer", "pointer")]
        instance.start()
        # Short press: physical Middle (KEY_RIGHT) -> middle, Bottom (KEY_LEFT) -> bottom.
        spec.write(
            "/dev/input/fake-buttons",
            _event(spotlight.EV_KEY, spotlight.KEY_RIGHT, 1)
            + _event(spotlight.EV_KEY, spotlight.KEY_RIGHT, 0)
            + _event(spotlight.EV_KEY, spotlight.KEY_LEFT, 1)
            + _event(spotlight.EV_KEY, spotlight.KEY_LEFT, 0),
        )
        self.assertEqual(_wait_action(instance).kind, "middle")
        self.assertEqual(_wait_action(instance).kind, "bottom")
        # Physical Top short press arrives on release.
        spec.write(
            "/dev/input/fake-pointer",
            _event(spotlight.EV_KEY, spotlight.BTN_LEFT, 1)
            + _event(spotlight.EV_KEY, spotlight.BTN_LEFT, 0),
        )
        self.assertEqual(_wait_action(instance).kind, "top")
        # Long press emits while held; the later release must not emit again.
        for path, code, expected in (
            ("/dev/input/fake-buttons", spotlight.KEY_RIGHT, "middle_long"),
            ("/dev/input/fake-buttons", spotlight.KEY_LEFT, "bottom_long"),
            ("/dev/input/fake-pointer", spotlight.BTN_LEFT, "top_long"),
        ):
            spec.write(path, _event(spotlight.EV_KEY, code, 1))
            action = _wait_action(instance, timeout=1.0)
            self.assertEqual(action.kind, expected)
            spec.write(path, _event(spotlight.EV_KEY, code, 0))
            self.assertIsNone(instance.pop_action(timeout=0.12))

    def test_passive_mode_reads_buttons_without_lock_or_grab(self) -> None:
        spec, instance = self._make(
            semantic_buttons=True, long_press_ms=70, require_lock=False, grab=False,
            roles=("buttons",),
        )
        spec.paths = [("/dev/input/fake-buttons", "buttons")]
        instance.start()
        self.assertFalse(os.path.exists(instance._ownership_path))
        self.assertEqual(spec.grab_calls, [])
        self.assertEqual(instance.connection_state(), "connected")
        self.assertEqual(instance.active_handles()[0][1], False)
        spec.write(
            "/dev/input/fake-buttons",
            _event(spotlight.EV_KEY, spotlight.KEY_RIGHT, 1)
            + _event(spotlight.EV_KEY, spotlight.KEY_RIGHT, 0)
            + _event(spotlight.EV_KEY, spotlight.KEY_LEFT, 1)
            + _event(spotlight.EV_KEY, spotlight.KEY_LEFT, 0),
        )
        self.assertEqual(_wait_action(instance).kind, "middle")
        self.assertEqual(_wait_action(instance).kind, "bottom")
        instance.stop()
        self.assertEqual(spec.grab_calls, [])


class FakeSpotlightAppInput:
    def __init__(self, actions=None):
        self.actions = list(actions or [])
        self.started = 0
        self.stopped = 0
        self.suppress = {"right": False, "left": False}

    def start(self):
        self.started += 1

    def stop(self):
        self.stopped += 1

    def drain_actions(self):
        actions, self.actions = self.actions, []
        return actions

    def suppress_terminal_arrow(self, direction):
        return self.suppress.get(direction, False)


def _make_app(**kwargs):
    screen = FakeScreen(120, 40)
    renderer = HeadlessRenderer(120, 40)
    app = catflix.MattFlixApp(
        renderer, screen, cat_mode=False, mode="single", start_channel=kwargs.pop("start", "mice"),
        duration_seconds=None, fps=kwargs.pop("fps", 12), seed=2, **kwargs,
    )
    return app, screen


class FakeMenuSpotlight:
    def __init__(self, actions=None):
        self.actions = list(actions or [])
        self.suppress = {"right": False, "left": False}

    def drain_actions(self):
        actions, self.actions = self.actions, []
        return actions

    def suppress_terminal_arrow(self, direction):
        return self.suppress.get(direction, False)


class MattFlixSpotlightMappingTests(unittest.TestCase):
    def test_reversed_navigation_mapping_in_playback_and_guide(self) -> None:
        app, _screen = _make_app(start="mice")
        # Middle emits back (up/previous); Bottom emits next (down/next).
        app._handle_spotlight_action(spotlight.SpotlightAction("back", 0))
        self.assertEqual(app.controller.channel_key, "vulnwatch")
        app._handle_spotlight_action(spotlight.SpotlightAction("next", 0))
        self.assertEqual(app.controller.channel_key, "mice")
        app.open_guide()
        app.guide_selected = 1
        app._handle_spotlight_action(spotlight.SpotlightAction("back", 0))
        self.assertEqual(app.guide_selected, 0)
        app._handle_spotlight_action(spotlight.SpotlightAction("next", 0))
        self.assertEqual(app.guide_selected, 1)

    def test_startup_menu_spotlight_mapping_and_keyboard_arrows_preserved(self) -> None:
        # Keyboard Left/Right keep their original menu meanings.
        screen = FakeScreen(80, 30)
        screen.keys = [curses.KEY_RIGHT, 10]
        got = catflix.channel_select_screen(screen, HeadlessRenderer(80, 30), fps=60, initial=0)
        self.assertEqual(got, catflix.MENU_KEYS[1])
        screen = FakeScreen(80, 30)
        screen.keys = [curses.KEY_LEFT, 10]
        got = catflix.channel_select_screen(screen, HeadlessRenderer(80, 30), fps=60, initial=1)
        self.assertEqual(got, catflix.MENU_KEYS[0])
        # Spotlight Middle (back) moves up and wraps; Top selects.
        fake = FakeMenuSpotlight([SimpleNamespace(kind="back"), SimpleNamespace(kind="pointer_single")])
        screen = FakeScreen(80, 30)
        got = catflix.channel_select_screen(
            screen, HeadlessRenderer(80, 30), fps=60, initial=0, spotlight=fake
        )
        self.assertEqual(got, catflix.MENU_KEYS[-1])
        # Spotlight Bottom (next) moves down; Top selects.
        fake = FakeMenuSpotlight([
            SimpleNamespace(kind="next"),
            SimpleNamespace(kind="next"),
            SimpleNamespace(kind="pointer_single"),
        ])
        screen = FakeScreen(80, 30)
        got = catflix.channel_select_screen(
            screen, HeadlessRenderer(80, 30), fps=60, initial=0, spotlight=fake
        )
        self.assertEqual(got, catflix.MENU_KEYS[2])

    def test_playback_next_back_top_and_double_click_pause(self) -> None:
        app, _screen = _make_app(start="mice")
        app._digit_press("1")
        self.assertIsNotNone(app._digit_buffer)
        app._handle_spotlight_action(spotlight.SpotlightAction("next", 0))
        self.assertIsNone(app._digit_buffer)
        self.assertEqual(app.controller.channel_key, catflix.SCRIPTED_KEYS[1])
        app._handle_spotlight_action(spotlight.SpotlightAction("back", 0))
        self.assertEqual(app.controller.channel_key, "mice")
        app._handle_spotlight_action(spotlight.SpotlightAction("pointer_single", 0))
        self.assertTrue(app.guide_open)
        app.close_guide()
        self.assertFalse(app.paused)
        app._handle_spotlight_action(spotlight.SpotlightAction("pointer_double", 0))
        self.assertTrue(app.paused)
        app._handle_spotlight_action(spotlight.SpotlightAction("pointer_double", 0))
        self.assertFalse(app.paused)
        # Top double-click never opens the guide in playback.
        self.assertFalse(app.guide_open)

    def test_guide_next_back_and_top_select(self) -> None:
        app, _screen = _make_app(start="mice")
        app.open_guide()
        items = app.guide_items()
        app.guide_selected = 0
        app._handle_spotlight_action(spotlight.SpotlightAction("next", 0))
        self.assertEqual(app.guide_selected, 1)
        app._handle_spotlight_action(spotlight.SpotlightAction("back", 0))
        self.assertEqual(app.guide_selected, 0)
        app.guide_selected = 1
        target = items[1]["key"]
        app._handle_spotlight_action(spotlight.SpotlightAction("pointer_single", 0))
        self.assertFalse(app.guide_open)
        self.assertEqual(app.controller.channel_key, target)
        # Double-click Top also selects in the guide.
        app.open_guide()
        app.guide_selected = 2
        target = app.guide_items()[2]["key"]
        app._handle_spotlight_action(spotlight.SpotlightAction("pointer_double", 0))
        self.assertFalse(app.guide_open)
        self.assertEqual(app.controller.channel_key, target)

    def test_keyboard_left_right_preserved_and_duplicate_spotlight_arrow_suppressed(self) -> None:
        fake = FakeSpotlightAppInput()
        app, _screen = _make_app(spotlight=fake)
        fake.suppress["right"] = True
        app.handle_key(curses.KEY_RIGHT)
        self.assertFalse(app.guide_open)
        fake.suppress["right"] = False
        app.handle_key(curses.KEY_RIGHT)
        self.assertTrue(app.guide_open)
        app.close_guide()
        fake.suppress["left"] = True
        app.handle_key(curses.KEY_LEFT)
        self.assertFalse(app.guide_open)
        fake.suppress["left"] = False
        app.handle_key(curses.KEY_LEFT)
        self.assertTrue(app.guide_open)

    def test_run_starts_and_stops_spotlight_and_drains_actions(self) -> None:
        fake = FakeSpotlightAppInput([spotlight.SpotlightAction("next", time.monotonic())])
        app, screen = _make_app(spotlight=fake, fps=60)
        screen.keys = [-1, ord("q")]
        app.run()
        self.assertEqual((fake.started, fake.stopped), (1, 1))
        self.assertEqual(app.controller.channel_key, catflix.SCRIPTED_KEYS[1])

    def test_cli_options_and_env_validation(self) -> None:
        args = catflix.parse_args(["--no-spotlight", "--spotlight-double-click-ms", "500"])
        self.assertTrue(args.no_spotlight)
        self.assertEqual(args.spotlight_double_click_ms, 500)
        self.assertFalse(catflix._spotlight_enabled_for_args(args))
        with mock.patch.dict(
            os.environ,
            {"SSH_CONNECTION": "", "SSH_TTY": "", "SSH_CLIENT": "",
             "CATFLIX_SPOTLIGHT_ALLOW_SSH": "", "CATFLIX_DISABLE_SPOTLIGHT": ""},
            clear=False,
        ):
            self.assertTrue(catflix._spotlight_enabled_for_args(catflix.parse_args([])))
        with mock.patch.dict(os.environ, {"CATFLIX_DISABLE_SPOTLIGHT": "1"}, clear=False):
            self.assertFalse(catflix._spotlight_enabled_for_args(catflix.parse_args([])))
        with mock.patch.dict(os.environ, {"CATFLIX_SPOTLIGHT_DOUBLE_CLICK_MS": "450"}, clear=False):
            self.assertEqual(catflix.parse_args([]).spotlight_double_click_ms, 450)
        with mock.patch.dict(os.environ, {"CATFLIX_SPOTLIGHT_DOUBLE_CLICK_MS": "oops"}, clear=False):
            with contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as ctx:
                    catflix.parse_args([])
            self.assertEqual(ctx.exception.code, 2)
        for bad in ("10", "5000", "abc"):
            with contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as ctx:
                    catflix.parse_args(["--spotlight-double-click-ms", bad])
            self.assertEqual(ctx.exception.code, 2)

    def test_diagnostics_includes_spotlight_details(self) -> None:
        args = catflix.parse_args(["--no-spotlight", "--spotlight-double-click-ms", "400"])
        report = catflix._diagnostics_report(args)
        self.assertIn("Spotlight input: enabled=no", report)
        self.assertIn("046d:c53e", report)
        self.assertIn("046d:b503", report)
        self.assertIn("transport_preference=bluetooth>usb", report)
        self.assertIn("selected_transport=", report)
        self.assertIn("connection_state=", report)
        self.assertIn("excluded_receiver=046d:c534", report)
        self.assertIn("double_click=400ms", report)
        with mock.patch.object(
            catflix, "spotlight_diagnostics_lines",
            return_value=["Spotlight input: mocked-device /dev/input/eventX"],
        ) as mocked:
            text = catflix._diagnostics_report(args)
            self.assertIn("mocked-device", text)
            mocked.assert_called_once()
            self.assertFalse(mocked.call_args.kwargs["enabled"])


class FakeProcess:
    def __init__(self, exit_code=None, exits_after_polls=None):
        self.returncode = exit_code
        self._remaining = exits_after_polls
        self.signals = []
        self.terminated = False
        self.killed = False

    def poll(self):
        if self.returncode is not None:
            return self.returncode
        if self._remaining is not None:
            self._remaining -= 1
            if self._remaining < 0:
                self.returncode = 0
                return 0
        return None

    def send_signal(self, sig):
        self.signals.append(sig)
        self.returncode = 130

    def wait(self, timeout=None):
        if self.returncode is None:
            self.returncode = 0
        return self.returncode

    def terminate(self):
        self.terminated = True
        self.returncode = -15

    def kill(self):
        self.killed = True
        self.returncode = -9


class FakeControllerSpotlight:
    def __init__(self, actions=None, safety=None, safety_after=None):
        self.actions = deque(actions or [])
        self.safety = safety
        self.safety_after = deque(safety_after or [])
        self.started = 0
        self.stopped = 0
        self.cleared = 0
        self.events = []

    def start(self):
        self.started += 1
        self.events.append("start")

    def stop(self):
        self.stopped += 1
        self.events.append("stop")

    def clear_actions(self):
        self.cleared += 1
        self.events.append("clear")

    def safety_error(self):
        if self.safety_after:
            value = self.safety_after.popleft()
            if value:
                return value
        return self.safety

    def pop_action(self, timeout=0.0):
        if self.actions:
            return self.actions.popleft()
        time.sleep(min(float(timeout), 0.005))
        return None


class ControllerSpotlightTests(unittest.TestCase):
    def test_top_opens_guide_and_next_back_are_never_forwarded(self) -> None:
        spot = FakeControllerSpotlight([spotlight.SpotlightAction("next", 0), spotlight.SpotlightAction("back", 0)])
        proc = FakeProcess(exits_after_polls=3)
        out = io.StringIO()
        status = controller._run_ssh_with_spotlight(
            ["ssh", "-t", "r510"], spot, out, popen=lambda cmd: proc, poll_interval=0.001
        )
        self.assertEqual(status, 0)
        self.assertEqual(proc.signals, [])
        self.assertEqual(spot.actions, deque())

        # A single Top press is consumed/dropped and never detaches interactive SSH.
        spot_single = FakeControllerSpotlight([spotlight.SpotlightAction("pointer_single", 0)])
        proc_single = FakeProcess(exits_after_polls=3)
        out_single = io.StringIO()
        status = controller._run_ssh_with_spotlight(
            ["ssh", "-t", "r510"], spot_single, out_single, popen=lambda cmd: proc_single, poll_interval=0.001
        )
        self.assertEqual(status, 0)
        self.assertEqual(proc_single.signals, [])
        # Double-press Top detaches the local SSH client with SIGTERM.
        spot2 = FakeControllerSpotlight([spotlight.SpotlightAction("pointer_double", 0)])
        proc2 = FakeProcess()
        out2 = io.StringIO()
        status = controller._run_ssh_with_spotlight(
            ["ssh", "-t", "r510"], spot2, out2, popen=lambda cmd: proc2, poll_interval=0.001
        )
        self.assertEqual(status, controller.HANDOFF_EXIT_CODE)
        self.assertIn("double-press", out2.getvalue())
        self.assertEqual(len(proc2.signals), 1)
        self.assertEqual(proc2.signals[0], controller.signal.SIGTERM)

    def test_ungrabbed_spotlight_fails_closed_before_or_during_ssh(self) -> None:
        spot = FakeControllerSpotlight(safety="event9: EVIOCGRAB failed")
        proc = FakeProcess()
        out = io.StringIO()
        status = controller._run_ssh_with_spotlight(
            ["ssh", "-t", "r510"], spot, out, popen=lambda cmd: proc, poll_interval=0.001
        )
        self.assertEqual(status, controller.SPOTLIGHT_SAFETY_EXIT_CODE)
        self.assertEqual(proc.signals, [])
        self.assertIn("Spotlight isolation failed", out.getvalue())

        class SafetyAfterSpot(FakeControllerSpotlight):
            def pop_action(self, timeout=0.0):
                self.safety = "event10: disconnected ungrabbed"
                time.sleep(0.001)
                return None

        spot2 = SafetyAfterSpot()
        proc2 = FakeProcess()
        out2 = io.StringIO()
        status = controller._run_ssh_with_spotlight(
            ["ssh", "-t", "r510"], spot2, out2, popen=lambda cmd: proc2, poll_interval=0.001
        )
        self.assertEqual(status, controller.SPOTLIGHT_SAFETY_EXIT_CODE)
        self.assertEqual(len(proc2.signals), 1)
        self.assertIn("Spotlight isolation lost", out2.getvalue())

    def _run_loop(self, statuses, spotlight_obj, script_statuses=None):
        calls = []
        statuses = deque(statuses)
        script_statuses = deque(script_statuses or [])

        def runner(cmd):
            calls.append(list(cmd))
            if cmd and cmd[0] == "ssh":
                value = statuses.popleft()
            else:
                value = script_statuses.popleft() if script_statuses else 0
            if isinstance(value, BaseException):
                raise value
            return value

        def ssh_runner(cmd, spot, stream):
            calls.append(("ssh_spot", list(cmd), spot.events[:]))
            return statuses.popleft()

        out = io.StringIO()
        with tempfile.NamedTemporaryFile() as temp, mock.patch.object(
            controller.shutil, "which", return_value="/usr/bin/ssh"
        ):
            rc = controller.run_controller(
                host="r510", ssh_bin="ssh", remote_bin="vulnwatch",
                catflix_script=temp.name, runner=runner, out=out,
                enable_spotlight=True, spotlight=spotlight_obj, ssh_runner=ssh_runner,
            )
        return rc, calls, out.getvalue()

    def test_controller_releases_spotlight_for_local_catflix_then_regrabs(self) -> None:
        spot = FakeControllerSpotlight()
        rc, calls, output = self._run_loop(
            [controller.HANDOFF_EXIT_CODE], spot,
            script_statuses=[controller.INTERACTIVE_REQUEST_EXIT_CODE, 0],
        )
        self.assertEqual(rc, 0)
        # Local MattFlix starts first without grabbing Spotlight.  The controller
        # grabs only for the explicit interactive attach, then releases it for
        # the local guide; quitting the guide exits without reconnecting.
        self.assertEqual((spot.started, spot.stopped), (1, 1))
        ssh_seen = [call for call in calls if isinstance(call, tuple) and call[0] == "ssh_spot"]
        self.assertEqual(len(ssh_seen), 1)
        self.assertEqual(spot.events, ["start", "clear", "stop"])
        local_calls = [call for call in calls if isinstance(call, list) and call[0] == sys.executable]
        self.assertEqual(len(local_calls), 2)
        self.assertIn("--resume-last", local_calls[0])
        self.assertNotIn("--open-guide", local_calls[0])
        self.assertIn("--open-guide", local_calls[1])
        self.assertIn("Opening local MattFlix guide", output)

    def test_controller_safety_failures_return_2_without_opening_ssh(self) -> None:
        spot = FakeControllerSpotlight(safety="permission denied")
        rc, calls, output = self._run_loop(
            [], spot, script_statuses=[controller.INTERACTIVE_REQUEST_EXIT_CODE]
        )
        self.assertEqual(rc, 2)
        self.assertIn("Spotlight cannot be isolated", output)
        self.assertEqual((spot.started, spot.stopped), (1, 1))
        local_calls = [call for call in calls if isinstance(call, list) and call[0] == sys.executable]
        self.assertEqual(len(local_calls), 1)
        self.assertEqual([c for c in calls if isinstance(c, tuple) and c[0] == "ssh_spot"], [])

        spot2 = FakeControllerSpotlight()
        rc, calls, output = self._run_loop(
            [controller.SPOTLIGHT_SAFETY_EXIT_CODE], spot2,
            script_statuses=[controller.INTERACTIVE_REQUEST_EXIT_CODE],
        )
        self.assertEqual(rc, 2)
        self.assertEqual(len(calls), 2)
        self.assertIn("Spotlight isolation was lost", output)
        self.assertEqual((spot2.started, spot2.stopped), (1, 1))

    def test_controller_diagnostics_and_cli_report_spotlight_without_connecting(self) -> None:
        with tempfile.NamedTemporaryFile() as temp:
            text = controller.controller_diagnostics(
                host="r510", ssh_bin="ssh", remote_bin="vulnwatch",
                catflix_script=temp.name, double_click_ms=500,
            )
        self.assertIn("VulnWatch + MattFlix controller diagnostics", text)
        self.assertIn("VULNWATCH_CATFLIX_HANDOFF=signal", text)
        self.assertIn("not disabled", text)
        self.assertIn("Spotlight input:", text)
        self.assertIn("046d:c53e", text)
        self.assertIn("046d:b503", text)
        self.assertIn("selected_transport=", text)
        self.assertIn("connection_state=", text)
        self.assertIn("double_click=500ms", text)
        self.assertIn("fail closed", text)
        args = controller.build_parser().parse_args(["--diagnostics", "--spotlight-double-click-ms", "500"])
        self.assertTrue(args.diagnostics)
        self.assertEqual(args.spotlight_double_click_ms, 500)
        self.assertEqual(controller.resolve_double_click_ms(None), spotlight.DEFAULT_DOUBLE_CLICK_MS)


if __name__ == "__main__":
    unittest.main()

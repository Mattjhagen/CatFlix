"""Tests for BlueZ Spotlight battery status, notifications and guide indicator."""

from __future__ import annotations

import os
import re
import sys
import time
import unittest
from types import SimpleNamespace
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import battery
import catflix
from battery import (
    BatteryMonitor,
    BatteryNotification,
    BatterySnapshot,
    BatteryStateMachine,
    BlueZBatteryBackend,
    battery_diagnostics_lines,
    battery_indicator_texts,
    monitor_line_requires_refresh,
)
from channels import guide_items
from engine import (
    Frame,
    HeadlessRenderer,
    GUIDE,
    GUIDE_CYAN,
    GUIDE_DIM,
    GUIDE_GOLD,
    GUIDE_RED,
    RED,
    SELECT_BAR,
)
from tests.test_cli import FakeScreen

FIXED_NOW = 1766580000.0
GUIDE_STYLES = {GUIDE, GUIDE_CYAN, GUIDE_DIM, GUIDE_GOLD, GUIDE_RED, SELECT_BAR}


def _snap(
    pct=100,
    connected=True,
    charging=None,
    available=None,
    source="GATT Battery Service",
    error="",
) -> BatterySnapshot:
    if available is None:
        available = pct is not None
    return BatterySnapshot(
        available=available,
        percentage=pct,
        connected=connected,
        charging=charging,
        charging_source="explicit test property" if charging is not None else "not exposed by BlueZ Battery1",
        source=source,
        device_path="/org/bluez/hci0/dev_F1_37_2F_5C_39_D2",
        address="F1:37:2F:5C:39:D2",
        error=error,
    )


class FakeBlueZ:
    """Fake read-only busctl runner with mutable paths and properties."""

    def __init__(self) -> None:
        self.paths = [
            "/org/bluez/hci0/dev_F1_37_2F_5C_39_D0",
            "/org/bluez/hci0/dev_F1_37_2F_5C_39_D2",
        ]
        self.props = {
            ("/org/bluez/hci0/dev_F1_37_2F_5C_39_D0", "org.bluez.Device1", "Alias"): 's "SPOTLIGHT"',
            ("/org/bluez/hci0/dev_F1_37_2F_5C_39_D0", "org.bluez.Device1", "Address"): 's "F1:37:2F:5C:39:D0"',
            ("/org/bluez/hci0/dev_F1_37_2F_5C_39_D0", "org.bluez.Device1", "Modalias"): 's "usb:v046DpB503d0032"',
            ("/org/bluez/hci0/dev_F1_37_2F_5C_39_D0", "org.bluez.Device1", "Connected"): "b false",
            ("/org/bluez/hci0/dev_F1_37_2F_5C_39_D2", "org.bluez.Device1", "Alias"): 's "SPOTLIGHT"',
            ("/org/bluez/hci0/dev_F1_37_2F_5C_39_D2", "org.bluez.Device1", "Address"): 's "F1:37:2F:5C:39:D2"',
            ("/org/bluez/hci0/dev_F1_37_2F_5C_39_D2", "org.bluez.Device1", "Modalias"): 's "usb:v046DpB503d0032"',
            ("/org/bluez/hci0/dev_F1_37_2F_5C_39_D2", "org.bluez.Device1", "Connected"): "b true",
            ("/org/bluez/hci0/dev_F1_37_2F_5C_39_D2", "org.bluez.Battery1", "Percentage"): "y 100",
            ("/org/bluez/hci0/dev_F1_37_2F_5C_39_D2", "org.bluez.Battery1", "Source"): 's "GATT Battery Service"',
        }
        self.calls = []
        self.fail_tree = False

    def __call__(self, args):
        args = list(args)
        self.calls.append(args)
        if "tree" in args:
            if self.fail_tree:
                return SimpleNamespace(returncode=1, stdout="", stderr="Failed to connect to system bus")
            return SimpleNamespace(returncode=0, stdout="\n".join(self.paths) + "\n", stderr="")
        if "get-property" in args:
            path, interface, name = args[4], args[5], args[6]
            key = (path, interface, name)
            if key in self.props:
                return SimpleNamespace(returncode=0, stdout=self.props[key] + "\n", stderr="")
            return SimpleNamespace(
                returncode=1,
                stdout="",
                stderr=f"Failed to get property {name} on interface {interface}: No such interface",
            )
        return SimpleNamespace(returncode=1, stdout="", stderr="unexpected command")


def _discovery_bluetooth(mac: str = "f1:37:2f:5c:39:d2"):
    info = SimpleNamespace(
        product="b503",
        transport="bluetooth",
        uniq=mac,
        identity=f"bluetooth:046d:b503:{mac}",
        phys="00:1a:7d:da:71:13",
    )
    return SimpleNamespace(devices=[info, info], transport="bluetooth")


class BlueZBackendTests(unittest.TestCase):
    def test_reads_battery1_and_connected_for_live_spotlight_object(self) -> None:
        fake = FakeBlueZ()
        backend = BlueZBatteryBackend(runner=fake, discovery=_discovery_bluetooth)
        snapshot = backend.snapshot()
        self.assertTrue(snapshot.available)
        self.assertEqual(snapshot.percentage, 100)
        self.assertTrue(snapshot.connected)
        self.assertIsNone(snapshot.charging)
        self.assertEqual(snapshot.charging_source, "not exposed by BlueZ Battery1")
        self.assertEqual(snapshot.source, "GATT Battery Service")
        self.assertEqual(snapshot.device_path, "/org/bluez/hci0/dev_F1_37_2F_5C_39_D2")
        self.assertEqual(snapshot.address, "F1:37:2F:5C:39:D2")
        self.assertEqual(snapshot.error, "")
        # Read-only operations only; no write/set/connect calls.
        for call in fake.calls:
            self.assertNotIn("set-property", call)
            self.assertNotIn("Connect", call)
            self.assertNotIn("Disconnect", call)
            self.assertIn(call[:3], (["busctl", "--system", "tree"], ["busctl", "--system", "get-property"]))

    def test_fallback_modalias_prefers_connected_object_when_sysfs_absent(self) -> None:
        fake = FakeBlueZ()
        backend = BlueZBatteryBackend(runner=fake, discovery=lambda: SimpleNamespace(devices=[]))
        snapshot = backend.snapshot()
        self.assertEqual(snapshot.device_path, "/org/bluez/hci0/dev_F1_37_2F_5C_39_D2")
        self.assertEqual(snapshot.percentage, 100)
        self.assertTrue(snapshot.connected)

    def test_explicit_charging_properties_and_no_percentage_inference(self) -> None:
        fake = FakeBlueZ()
        backend = BlueZBatteryBackend(runner=fake, discovery=_discovery_bluetooth)
        path = "/org/bluez/hci0/dev_F1_37_2F_5C_39_D2"
        fake.props[(path, "org.bluez.Battery1", "Charging")] = "b true"
        snap = backend.snapshot()
        self.assertIs(snap.charging, True)
        self.assertIn("Charging", snap.charging_source)
        fake.props[(path, "org.bluez.Battery1", "Charging")] = "b false"
        snap = backend.snapshot()
        self.assertIs(snap.charging, False)
        del fake.props[(path, "org.bluez.Battery1", "Charging")]
        fake.props[(path, "org.bluez.Battery1", "Status")] = 's "Charging"'
        snap = backend.snapshot()
        self.assertIs(snap.charging, True)
        self.assertIn("Status", snap.charging_source)
        fake.props[(path, "org.bluez.Battery1", "Status")] = 's "Discharging"'
        snap = backend.snapshot()
        self.assertIs(snap.charging, False)
        del fake.props[(path, "org.bluez.Battery1", "Status")]
        snap = backend.snapshot()
        self.assertIsNone(snap.charging)

        # Increasing percentage with no explicit charging property never emits
        # a verified charging event.
        state = BatteryStateMachine()
        self.assertEqual([e.kind for e in state.apply(_snap(70, connected=True, charging=None))], ["connection"])
        self.assertEqual([e.kind for e in state.apply(_snap(80, connected=True, charging=None))], ["percentage"])
        self.assertEqual([e.kind for e in state.apply(_snap(90, connected=True, charging=None))], ["percentage"])
        # Only an explicit charging property produces the verified event.
        events = state.apply(_snap(91, charging=True))
        self.assertEqual([e.kind for e in events], ["charging"])
        self.assertIn("Charging - 91%", events[0].body)

    def test_unavailable_missing_bus_dbus_and_missing_device_are_graceful(self) -> None:
        fake = FakeBlueZ()
        fake.fail_tree = True
        backend = BlueZBatteryBackend(runner=fake, discovery=_discovery_bluetooth)
        snap = backend.snapshot()
        self.assertFalse(snap.available)
        self.assertIsNone(snap.percentage)
        self.assertIsNone(snap.connected)
        self.assertIn("BlueZ D-Bus unavailable", snap.error)
        lines = battery_diagnostics_lines(backend=backend, gdbus_available=True, busctl_available=True)
        text = "\n".join(lines)
        self.assertIn("battery_available=no", text)
        self.assertIn("percentage=unavailable", text)
        self.assertIn("error=", text)

        # Previously found object disappears after the tree is readable: this
        # is an explicit absence/disconnection, not a generic D-Bus failure.
        fake2 = FakeBlueZ()
        backend2 = BlueZBatteryBackend(runner=fake2, discovery=_discovery_bluetooth)
        self.assertTrue(backend2.snapshot().connected)
        fake2.paths = []
        snap2 = backend2.snapshot()
        self.assertFalse(snap2.available)
        self.assertIs(snap2.connected, False)
        self.assertIn("no Bluetooth Spotlight", snap2.error)

        # D-Bus failure after a cached object must not fake a disconnect.
        fake3 = FakeBlueZ()
        backend3 = BlueZBatteryBackend(runner=fake3, discovery=_discovery_bluetooth)
        self.assertTrue(backend3.snapshot().connected)
        fake3.fail_tree = True
        snap3 = backend3.snapshot()
        self.assertIsNone(snap3.connected)
        self.assertFalse(snap3.available)

    def test_missing_busctl_command_does_not_raise(self) -> None:
        def runner(_args):
            raise FileNotFoundError("busctl missing")

        backend = BlueZBatteryBackend(runner=runner, discovery=_discovery_bluetooth)
        snap = backend.snapshot()
        self.assertFalse(snap.available)
        self.assertIn("busctl missing", snap.error)

    def test_invalid_percentage_is_unavailable(self) -> None:
        fake = FakeBlueZ()
        path = "/org/bluez/hci0/dev_F1_37_2F_5C_39_D2"
        fake.props[(path, "org.bluez.Battery1", "Percentage")] = "y 150"
        backend = BlueZBatteryBackend(runner=fake, discovery=_discovery_bluetooth)
        snap = backend.snapshot()
        self.assertFalse(snap.available)
        self.assertIsNone(snap.percentage)
        self.assertIn("invalid Battery1.Percentage", snap.error)

    def test_monitor_signal_filter(self) -> None:
        battery_line = (
            "/org/bluez/hci0/dev_F1_37_2F_5C_39_D2: "
            "org.freedesktop.DBus.Properties.PropertiesChanged "
            "('org.bluez.Battery1', {'Percentage': <byte 0x64>}, @as [])"
        )
        device_line = (
            "/org/bluez/hci0/dev_F1_37_2F_5C_39_D2: "
            "org.freedesktop.DBus.Properties.PropertiesChanged "
            "('org.bluez.Device1', {'Connected': <true>}, @as [])"
        )
        added = (
            "/org/bluez/hci0/dev_F1_37_2F_5C_39_D2: "
            "org.freedesktop.DBus.ObjectManager.InterfacesAdded "
            "('/org/bluez/hci0/dev_F1_37_2F_5C_39_D2', {'org.bluez.Battery1': {}})"
        )
        unrelated = (
            "/org/bluez/hci0/dev_F4_4E_FC_0C_CC_70: "
            "org.freedesktop.DBus.Properties.PropertiesChanged "
            "('org.bluez.Battery1', {'Percentage': <byte 0x32>}, @as [])"
        )
        self.assertTrue(monitor_line_requires_refresh(battery_line))
        self.assertTrue(monitor_line_requires_refresh(device_line))
        self.assertTrue(monitor_line_requires_refresh(added))
        self.assertTrue(monitor_line_requires_refresh(unrelated))
        self.assertFalse(
            monitor_line_requires_refresh(
                unrelated, "/org/bluez/hci0/dev_F1_37_2F_5C_39_D2"
            )
        )
        self.assertTrue(
            monitor_line_requires_refresh(
                battery_line, "/org/bluez/hci0/dev_F1_37_2F_5C_39_D2"
            )
        )
        self.assertFalse(monitor_line_requires_refresh("Monitoring signals from all objects owned by org.bluez"))
        self.assertFalse(monitor_line_requires_refresh(""))
        # Outgoing Signals that are not property/interface updates do not refresh.
        self.assertFalse(
            monitor_line_requires_refresh(
                "/org/bluez/hci0/dev_F1_37_2F_5C_39_D2: org.bluez.Device1.Disconnected ()"
            )
        )


class StateMachineTests(unittest.TestCase):
    def test_connection_percentage_low_and_critical_events_dedupe(self) -> None:
        state = BatteryStateMachine()
        events = state.apply(_snap(100, connected=True))
        self.assertEqual([e.kind for e in events], ["connection"])
        self.assertEqual(events[0].title, "SPOTLIGHT")
        self.assertIn("Connected - 100%", events[0].body)
        self.assertEqual(events[0].duration, 5.0)
        self.assertEqual(state.apply(_snap(100, connected=True)), [])
        self.assertEqual(state.apply(_snap(100, connected=True)), [])

        events = state.apply(_snap(95, connected=True))
        self.assertEqual([e.kind for e in events], ["percentage"])
        self.assertIn("Battery 95%", events[0].body)
        self.assertEqual(state.apply(_snap(95, connected=True)), [])

        events = state.apply(_snap(20, connected=True))
        self.assertEqual([e.kind for e in events], ["low"])
        self.assertIn("Battery low - 20%", events[0].body)
        self.assertEqual(state.apply(_snap(20, connected=True)), [])
        # A small change while still low shows the percentage, not low again.
        events = state.apply(_snap(19, connected=True))
        self.assertEqual([e.kind for e in events], ["percentage"])
        self.assertNotIn("low", [e.kind for e in events])

        events = state.apply(_snap(10, connected=True))
        self.assertEqual([e.kind for e in events], ["critical"])
        self.assertIn("Battery critical - 10%", events[0].body)
        self.assertEqual(state.apply(_snap(10, connected=True)), [])
        events = state.apply(_snap(9, connected=True))
        self.assertEqual([e.kind for e in events], ["percentage"])

        # Rising above the thresholds resets them for a later crossing.
        self.assertEqual([e.kind for e in state.apply(_snap(25, connected=True))], ["percentage"])
        self.assertEqual([e.kind for e in state.apply(_snap(15, connected=True))], ["low"])
        self.assertEqual([e.kind for e in state.apply(_snap(5, connected=True))], ["critical"])

    def test_initial_low_or_critical_emits_connection_and_threshold(self) -> None:
        low_state = BatteryStateMachine()
        events = low_state.apply(_snap(15, connected=True))
        self.assertEqual([e.kind for e in events], ["connection", "low"])
        self.assertIn("Connected - 15%", events[0].body)
        self.assertIn("Battery low - 15%", events[1].body)

        critical_state = BatteryStateMachine()
        events = critical_state.apply(_snap(5, connected=True))
        self.assertEqual([e.kind for e in events], ["connection", "critical"])
        self.assertIn("Battery critical - 5%", events[1].body)

    def test_verified_charging_only_on_explicit_property(self) -> None:
        state = BatteryStateMachine()
        self.assertEqual([e.kind for e in state.apply(_snap(80, charging=None))], ["connection"])
        self.assertEqual([e.kind for e in state.apply(_snap(85, charging=None))], ["percentage"])
        self.assertEqual([e.kind for e in state.apply(_snap(88, charging=None))], ["percentage"])

        events = state.apply(_snap(89, charging=True))
        self.assertEqual([e.kind for e in events], ["charging"])
        self.assertIn("Charging - 89%", events[0].body)
        self.assertEqual(state.apply(_snap(89, charging=True)), [])
        events = state.apply(_snap(90, charging=True))
        self.assertEqual([e.kind for e in events], ["percentage"])
        self.assertIn("Charging", events[0].body)
        events = state.apply(_snap(91, charging=False))
        self.assertEqual([e.kind for e in events], ["percentage"])
        self.assertNotIn("Charging", events[0].body)
        # False -> True is an explicit charging transition again.
        self.assertEqual([e.kind for e in state.apply(_snap(92, charging=True))], ["charging"])
        # A percentage change while explicitly charging is a percentage update,
        # not a repeated charging transition.
        self.assertEqual([e.kind for e in state.apply(_snap(93, charging=True))], ["percentage"])
        # Losing the property (unknown) must not create another charging event.
        self.assertEqual(state.apply(_snap(93, charging=None)), [])
        events = state.apply(_snap(94, charging=True))
        self.assertNotIn("charging", [e.kind for e in events])
        self.assertEqual([e.kind for e in events], ["percentage"])

    def test_disconnect_reconnect_and_unavailable_do_not_spam(self) -> None:
        state = BatteryStateMachine()
        self.assertEqual(state.apply(_snap(100, connected=False)), [])
        self.assertEqual(state.apply(_snap(100, connected=False)), [])
        events = state.apply(_snap(100, connected=True))
        self.assertEqual([e.kind for e in events], ["connection"])
        events = state.apply(_snap(100, connected=False))
        self.assertEqual([e.kind for e in events], ["disconnection"])
        self.assertIn("Disconnected", events[0].body)
        self.assertEqual(state.apply(_snap(100, connected=False)), [])
        # Unknown connection state (for example a transient D-Bus failure) does
        # not fake a disconnection.  Reconnecting after an explicit disconnect
        # does show a connection event again.
        self.assertEqual(state.apply(_snap(None, connected=None, available=False)), [])
        events = state.apply(_snap(100, connected=True))
        self.assertEqual([e.kind for e in events], ["connection"])
        # A transient unknown state while already connected does not duplicate.
        self.assertEqual(state.apply(_snap(None, connected=None, available=False)), [])
        self.assertEqual(state.apply(_snap(100, connected=True)), [])
        # Charging state is not kept across a disconnection: an explicit later
        # charging snapshot is a fresh verified event.
        self.assertEqual([e.kind for e in state.apply(_snap(100, connected=True, charging=True))], ["charging"])
        self.assertEqual([e.kind for e in state.apply(_snap(None, connected=False, charging=None))], ["disconnection"])
        self.assertEqual(state.apply(_snap(100, connected=False, charging=True)), [])
        self.assertEqual([e.kind for e in state.apply(_snap(100, connected=True, charging=True))], ["connection", "charging"])
        events = state.apply(_snap(100, connected=False))
        self.assertEqual([e.kind for e in events], ["disconnection"])
        events = state.apply(_snap(90, connected=True))
        self.assertEqual([e.kind for e in events], ["connection"])
        self.assertIn("Connected - 90%", events[0].body)

    def test_unavailable_snapshot_is_quiet(self) -> None:
        state = BatteryStateMachine()
        events = state.apply(BatterySnapshot.unavailable("no device"))
        self.assertEqual(events, [])


class FakeBackend:
    def __init__(self, snapshots):
        self.snapshots = list(snapshots)
        self.calls = 0

    def snapshot(self):
        index = min(self.calls, len(self.snapshots) - 1)
        self.calls += 1
        return self.snapshots[index]


class FakeMonitorProcess:
    def __init__(self, lines):
        self.stdout = iter(lines)
        self.returncode = None
        self.terminated = False

    def poll(self):
        return self.returncode

    def terminate(self):
        self.terminated = True
        self.returncode = -15

    def wait(self, timeout=None):
        if self.returncode is None:
            self.returncode = 0
        return self.returncode

    def kill(self):
        self.terminate()


class BatteryMonitorTests(unittest.TestCase):
    def _wait_until(self, predicate, timeout=3.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return
            time.sleep(0.01)
        raise AssertionError("timed out waiting for battery monitor condition")

    def test_snapshot_only_start_stop_and_diagnostics(self) -> None:
        backend = FakeBackend([_snap(100, connected=True)])
        monitor = BatteryMonitor(backend=backend, monitor_enabled=False)
        started = monitor.start()
        self.assertTrue(started)
        self._wait_until(lambda: monitor.snapshot().percentage == 100 and backend.calls >= 1)
        self._wait_until(lambda: monitor.diagnostics_lines()[0].strip().endswith("snapshot_only"))
        events = monitor.drain_notifications()
        self.assertEqual([e.kind for e in events], ["connection"])
        self.assertEqual(monitor.drain_notifications(), [])
        text = "\n".join(monitor.diagnostics_lines())
        self.assertIn("runtime_battery_monitor=snapshot_only", text)
        self.assertIn("runtime_battery_percentage=100%", text)
        self.assertIn("runtime_battery_refreshes=1", text)
        self.assertIn("events=1", text)
        monitor.stop()
        self.assertIn("stopped", monitor.diagnostics_lines()[0])
        # Repeated refresh of the same state does not create duplicate events.
        monitor.refresh()
        self.assertEqual(monitor.drain_notifications(), [])

    def test_event_monitor_refreshes_only_on_property_signal(self) -> None:
        backend = FakeBackend([
            _snap(100, connected=True),
            _snap(80, connected=True),
            _snap(80, connected=True),
        ])
        lines = [
            "Monitoring signals from all objects owned by org.bluez",
            "The name org.bluez is owned by :1.2",
            (
                "/org/bluez/hci0/dev_F1_37_2F_5C_39_D2: "
                "org.freedesktop.DBus.Properties.PropertiesChanged "
                "('org.bluez.Battery1', {'Percentage': <byte 0x50>}, @as [])"
            ),
        ]
        process = FakeMonitorProcess(lines)
        monitor = BatteryMonitor(
            backend=backend,
            monitor_factory=lambda: process,
            restart_delay=5.0,
        )
        collected = []
        monitor.start()
        try:
            self._wait_until(lambda: monitor.snapshot().percentage == 80 and backend.calls >= 2)
            self._wait_until(lambda: "runtime_battery_monitor=monitoring" in "\n".join(monitor.diagnostics_lines()) or backend.calls >= 2)
            collected.extend(monitor.drain_notifications())
            self._wait_until(lambda: backend.calls >= 2)
            collected.extend(monitor.drain_notifications())
            kinds = [event.kind for event in collected]
            self.assertIn("connection", kinds)
            self.assertEqual(kinds.count("connection"), 1)
            self.assertEqual(kinds.count("percentage"), 1)
            body = next(event.body for event in collected if event.kind == "percentage")
            self.assertIn("Battery 80%", body)
            text = "\n".join(monitor.diagnostics_lines())
            refresh_match = re.search(r"runtime_battery_refreshes=(\d+)", text)
            self.assertIsNotNone(refresh_match)
            self.assertGreaterEqual(int(refresh_match.group(1)), 2)
            self.assertRegex(text, r"runtime_battery_monitor=(monitoring|reconnecting|stopped)")
            self.assertIn("runtime_battery_percentage=80%", text)
        finally:
            monitor.stop()
        # No further event-drain or refresh needed after stop; same snapshot
        # does not add duplicates.
        self.assertEqual(monitor.drain_notifications(), [])
        self.assertEqual([e.kind for e in monitor.drain_notifications()], [])

    def test_monitor_command_missing_is_reported_not_raised(self) -> None:
        backend = FakeBackend([_snap(100, connected=True)])

        def missing_factory():
            raise FileNotFoundError("gdbus missing")

        monitor = BatteryMonitor(backend=backend, monitor_factory=missing_factory)
        monitor.start()
        self._wait_until(lambda: "runtime_battery_monitor=unavailable" in "\n".join(monitor.diagnostics_lines()))
        text = "\n".join(monitor.diagnostics_lines())
        self.assertIn("gdbus missing", text)
        monitor.stop()


class BatteryDrawingTests(unittest.TestCase):
    def _notification(self, kind: str) -> BatteryNotification:
        bodies = {
            "connection": "Connected - 100%",
            "disconnection": "Disconnected",
            "percentage": "Battery 80%",
            "low": "Battery low - 20%",
            "critical": "Battery critical - 10%",
            "charging": "Charging - 90%",
        }
        return BatteryNotification(kind=kind, title="SPOTLIGHT", body=bodies[kind], percent=10 if kind == "critical" else None)

    def test_roku_style_upper_right_ascii_and_unicode(self) -> None:
        for ascii_only in (False, True):
            for kind in ("connection", "disconnection", "percentage", "low", "critical", "charging"):
                with self.subTest(ascii=ascii_only, kind=kind):
                    frame = Frame(80, 30, ascii_only)
                    frame.clear()
                    catflix.draw_battery_notification(frame, self._notification(kind), ascii_only=ascii_only)
                    text = frame.to_text()
                    self.assertIn("SPOTLIGHT", text)
                    self.assertIn(self._notification(kind).body, text)
                    self.assertEqual(len(frame.chars), 80 * 30)
                    if ascii_only:
                        self.assertTrue(all(ord(ch) < 128 for ch in frame.chars))
                    rows = [i for i in range(30) if "SPOTLIGHT" in frame.row_text(i)]
                    self.assertEqual(len(rows), 1)
                    self.assertLessEqual(rows[0], 4)
                    row = frame.row_text(rows[0])
                    self.assertGreaterEqual(row.find("SPOTLIGHT"), 40)
                    # Bottom-right of the notification stays on-screen.
                    self.assertLessEqual(len(row.rstrip()), 80)
        critical = Frame(80, 30)
        critical.clear()
        catflix.draw_battery_notification(critical, self._notification("critical"), ascii_only=False)
        self.assertIn(RED, critical.styles)
        charging = Frame(80, 30)
        charging.clear()
        catflix.draw_battery_notification(charging, self._notification("charging"), ascii_only=False)
        self.assertIn(catflix.CYAN, charging.styles)

    def test_small_screens_and_long_body_do_not_clip_or_crash(self) -> None:
        for w, h in ((16, 4), (24, 8), (40, 12), (80, 30)):
            for ascii_only in (False, True):
                with self.subTest(size=(w, h), ascii=ascii_only):
                    frame = Frame(w, h, ascii_only)
                    frame.clear()
                    event = BatteryNotification(
                        kind="critical",
                        title="SPOTLIGHT",
                        body="Battery critical - 10% remaining. Connect the Spotlight when convenient.",
                    )
                    catflix.draw_battery_notification(frame, event, ascii_only=ascii_only)
                    self.assertEqual(len(frame.chars), w * h)
                    if ascii_only:
                        self.assertTrue(all(ord(ch) < 128 for ch in frame.chars))
                    # Never draws outside the frame; text is clipped safely.
                    for y in range(h):
                        self.assertEqual(len(frame.row_text(y)), w)
        tiny = Frame(10, 3)
        tiny.clear()
        catflix.draw_battery_notification(tiny, self._notification("charging"), ascii_only=True)
        self.assertEqual(tiny.to_text().strip(), "")

    def test_guide_battery_indicator_full_and_compact_layouts(self) -> None:
        for ascii_only in (False, True):
            with self.subTest(ascii=ascii_only):
                frame = Frame(80, 30, ascii_only)
                catflix.draw_guide(
                    frame, 0, "mice", 1.0,
                    ascii_only=ascii_only, profile_label="ECO 12FPS",
                    now=FIXED_NOW, battery_snapshot=_snap(100),
                )
                row0 = frame.row_text(0)
                full, compact, status = battery_indicator_texts(_snap(100), ascii_only=ascii_only)
                self.assertEqual(status, "normal")
                self.assertIn(full, row0)
                self.assertIn("CHANNEL GUIDE", row0)
                self.assertIn("MATTFLIX", row0)
                clock = catflix._guide_clock(FIXED_NOW)
                self.assertIn(clock, row0)
                title_idx = row0.find("CHANNEL GUIDE")
                battery_idx = row0.find(full)
                clock_idx = row0.find(clock)
                self.assertLess(title_idx, battery_idx)
                self.assertLessEqual(battery_idx + len(full), clock_idx)
                self.assertLessEqual(clock_idx + len(clock), 80)
                self.assertEqual(len(frame.chars), 80 * 30)
                for idx, style in enumerate(frame.styles):
                    if style in GUIDE_STYLES:
                        continue
                    metrics = catflix._guide_metrics(80, 30)
                    px, py, pw, ph = metrics["preview"]
                    yy, xx = divmod(idx, 80)
                    self.assertTrue(px <= xx < px + pw and py <= yy < py + ph)
                if ascii_only:
                    self.assertTrue(all(ord(ch) < 128 for ch in frame.chars))

        expected_ascii = {
            100: ("BAT [####] 100%", "normal"),
            15: ("BAT [#---] 15%", "low"),
            5: ("BAT [#---] 5%", "critical"),
        }
        for pct, (text, status) in expected_ascii.items():
            snapshot = _snap(pct)
            full, compact, got_status = battery_indicator_texts(snapshot, ascii_only=True)
            self.assertEqual((full, got_status), (text, status))
            frame = Frame(80, 30, True)
            catflix.draw_guide(frame, 0, "mice", 1.0, ascii_only=True, now=FIXED_NOW, battery_snapshot=snapshot)
            self.assertIn(text, frame.row_text(0))

        full_chg, compact_chg, status = battery_indicator_texts(_snap(80, charging=True), ascii_only=True)
        self.assertEqual(status, "charging")
        self.assertEqual(full_chg, "CHG [####] 80%")
        self.assertEqual(compact_chg, "CHG 80%")
        self.assertEqual(battery_indicator_texts(_snap(100, connected=False), ascii_only=True), ("BAT OFF", "BAT OFF", "disconnected"))
        self.assertEqual(battery_indicator_texts(_snap(None, connected=False, available=False), ascii_only=True), ("BAT OFF", "BAT OFF", "disconnected"))
        self.assertEqual(battery_indicator_texts(BatterySnapshot.unavailable("none"), ascii_only=True), ("BAT --", "BAT --", "unavailable"))
        self.assertEqual(battery_indicator_texts(None, ascii_only=True), ("BAT --", "BAT --", "unavailable"))

        # 40x12 uses the compact indicator and clips nothing.
        frame40 = Frame(40, 12, True)
        catflix.draw_guide(frame40, 0, "mice", 1.0, ascii_only=True, now=FIXED_NOW, battery_snapshot=_snap(100))
        row40 = frame40.row_text(0)
        self.assertIn("[####] 100%", row40)
        self.assertNotIn("BAT [####]", row40)
        self.assertTrue(all(ord(ch) < 128 for ch in frame40.chars))
        self.assertEqual(len(frame40.chars), 40 * 12)

        # Visual status colors remain in the guide palette.
        for snapshot, expected_style in (
            (_snap(100), GUIDE_CYAN),
            (_snap(15), GUIDE_GOLD),
            (_snap(5), GUIDE_RED),
            (_snap(80, charging=True), GUIDE_CYAN),
            (_snap(100, connected=False), GUIDE_DIM),
            (BatterySnapshot.unavailable("none"), GUIDE_DIM),
        ):
            frame = Frame(80, 30, True)
            catflix.draw_guide(frame, 0, "mice", 1.0, ascii_only=True, now=FIXED_NOW, battery_snapshot=snapshot)
            self.assertIn(expected_style, frame.styles)

    def test_guide_battery_indicator_all_layout_sizes_no_clipping(self) -> None:
        sizes = ((40, 12), (80, 24), (80, 30), (120, 40), (128, 48), (160, 50), (240, 67))
        for w, h in sizes:
            for ascii_only in (False, True):
                with self.subTest(size=(w, h), ascii=ascii_only):
                    frame = Frame(w, h, ascii_only)
                    catflix.draw_guide(
                        frame, 0, "mice", 1.0,
                        ascii_only=ascii_only, profile_label="ECO 12FPS",
                        now=FIXED_NOW, battery_snapshot=_snap(42, charging=True),
                    )
                    text = frame.to_text()
                    self.assertIn("MATTFLIX", text)
                    if ascii_only:
                        self.assertTrue(all(ord(ch) < 128 for ch in frame.chars))
                    self.assertEqual(len(frame.chars), w * h)
                    if w >= 80 and h >= 24:
                        self.assertIn("CHG", frame.row_text(0))
                        self.assertIn("42%", frame.row_text(0))


class FakeBatteryMonitor:
    def __init__(self, snapshot=None, notifications=None):
        self._snapshot = snapshot or _snap(100)
        self._notifications = list(notifications or [])
        self.started = 0
        self.stopped = 0

    def start(self):
        self.started += 1

    def stop(self):
        self.stopped += 1

    def snapshot(self):
        return self._snapshot

    def drain_notifications(self):
        events, self._notifications = self._notifications, []
        return events


class BatteryAppTests(unittest.TestCase):
    def _make_app(self, monitor=None, w=80, h=30, ascii_only=False, **kwargs):
        screen = FakeScreen(w, h)
        renderer = HeadlessRenderer(w, h, ascii_only=ascii_only)
        app = catflix.MattFlixApp(
            renderer, screen, cat_mode=kwargs.pop("cat_mode", False), mode="single",
            start_channel="mice", duration_seconds=None, fps=12, seed=2,
            battery_monitor=monitor, **kwargs,
        )
        return app, renderer, screen

    def test_notification_lifecycle_five_seconds_and_queue_dedupe(self) -> None:
        first = BatteryNotification("connection", "SPOTLIGHT", "Connected - 100%", duration=5.0)
        second = BatteryNotification("percentage", "SPOTLIGHT", "Battery 80%", duration=5.0)
        monitor = FakeBatteryMonitor(_snap(80), [first, second, second])
        app, renderer, _screen = self._make_app(monitor=monitor)
        app._poll_battery()
        self.assertEqual(app.battery_snapshot.percentage, 80)
        self.assertEqual(app.current_battery_notification(), first)
        # Duplicate queue attempt while the first is active is ignored.
        app._queue_battery_notification(first)
        self.assertEqual(len(app._battery_pending), 1)
        self.assertEqual(app._battery_pending[0], second)

        frame = Frame(80, 30)
        frame.clear()
        app.render(frame)
        self.assertIn("SPOTLIGHT", frame.to_text())
        self.assertIn("Connected - 100%", frame.to_text())

        app._tick_battery_notification(4.9)
        self.assertEqual(app.current_battery_notification(), first)
        app._tick_battery_notification(0.2)
        self.assertEqual(app.current_battery_notification(), second)
        self.assertEqual(app._battery_timer, 5.0)
        app._tick_battery_notification(4.9)
        self.assertEqual(app.current_battery_notification(), second)
        app._tick_battery_notification(0.2)
        self.assertIsNone(app.current_battery_notification())

        frame2 = Frame(80, 30)
        frame2.clear()
        app.render(frame2)
        self.assertNotIn("SPOTLIGHT", frame2.to_text())

    def test_guide_render_shows_battery_and_notification_ascii(self) -> None:
        monitor = FakeBatteryMonitor(_snap(15), [BatteryNotification("low", "SPOTLIGHT", "Battery low - 15%")])
        app, renderer, _screen = self._make_app(monitor=monitor, ascii_only=True)
        app._poll_battery()
        app.open_guide()
        frame = Frame(80, 30, True)
        app.render(frame)
        text = frame.to_text()
        self.assertIn("BAT [#---] 15%", text)
        self.assertIn("SPOTLIGHT", text)
        self.assertIn("Battery low - 15%", text)
        self.assertTrue(all(ord(ch) < 128 for ch in frame.chars))

    def test_run_starts_and_stops_battery_monitor_without_blocking(self) -> None:
        monitor = FakeBatteryMonitor(_snap(100), [BatteryNotification("connection", "SPOTLIGHT", "Connected - 100%")])
        app, _renderer, screen = self._make_app(monitor=monitor)
        screen.keys = [-1, ord("q")]
        app.run()
        self.assertEqual((monitor.started, monitor.stopped), (1, 1))
        self.assertEqual(app.battery_snapshot.percentage, 100)

    def test_cat_mode_suppresses_battery_notifications(self) -> None:
        monitor = FakeBatteryMonitor(_snap(100), [BatteryNotification("connection", "SPOTLIGHT", "Connected - 100%")])
        app, _renderer, _screen = self._make_app(monitor=monitor, cat_mode=True)
        app._poll_battery()
        self.assertIsNone(app.current_battery_notification())
        self.assertFalse(app._battery_pending)

    def test_diagnostics_include_battery_section_and_enabled_flag(self) -> None:
        fake_backend = SimpleNamespace(snapshot=lambda: _snap(100))
        lines = battery_diagnostics_lines(
            enabled=True, backend=fake_backend, gdbus_available=True, busctl_available=True
        )
        text = "\n".join(lines)
        self.assertIn("Spotlight battery (BlueZ D-Bus)", text)
        self.assertIn("battery_enabled=yes", text)
        self.assertIn("interface=org.bluez.Battery1", text)
        self.assertIn("event_monitor=available (gdbus monitor)", text)
        self.assertIn("battery_available=yes percentage=100%", text)
        self.assertIn("connected=yes", text)
        self.assertIn("charging=unknown", text)
        self.assertIn("source=GATT Battery Service", text)
        disabled = "\n".join(battery_diagnostics_lines(enabled=False, backend=fake_backend))
        self.assertIn("battery_enabled=no", disabled)

        args = catflix.parse_args(["--no-spotlight"])
        with mock.patch.object(catflix, "spotlight_diagnostics_lines", return_value=["Spotlight input: mocked"]), \
             mock.patch.object(catflix, "battery_diagnostics_lines", return_value=["Spotlight battery: mocked"]) as mocked_battery:
            report = catflix._diagnostics_report(args)
        self.assertIn("Spotlight input: mocked", report)
        self.assertIn("Spotlight battery: mocked", report)
        mocked_battery.assert_called_once()
        self.assertFalse(mocked_battery.call_args.kwargs["enabled"])


if __name__ == "__main__":
    unittest.main()

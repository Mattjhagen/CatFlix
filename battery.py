"""Lightweight BlueZ D-Bus battery status for the Bluetooth Spotlight.

Reads the Spotlight's standard BlueZ ``org.bluez.Battery1`` percentage and
``org.bluez.Device1`` connection state over the system D-Bus.  ``gdbus
monitor`` provides event-driven property updates; there is no periodic
polling loop.  Charging state is reported only when BlueZ or the hardware
explicitly exposes a charging property.  An increasing percentage is never
treated as charging.

All D-Bus reads happen on a background thread (or in the one-shot
diagnostics command), never on the animation thread, and are read-only:
nothing here pairs, connects, disconnects or modifies Bluetooth settings.
"""

from __future__ import annotations

import math
import re
import shutil
import subprocess
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable, List, Optional, Sequence, Tuple

from spotlight import (
    LOGITECH_VENDOR,
    SPOTLIGHT_BLUETOOTH_PRODUCT,
    discover_spotlight_devices,
)

LOW_BATTERY_PERCENT = 20
CRITICAL_BATTERY_PERCENT = 10
NOTIFICATION_SECONDS = 5.0
BLUEZ_SERVICE = "org.bluez"
BATTERY_INTERFACE = "org.bluez.Battery1"
DEVICE_INTERFACE = "org.bluez.Device1"
DEFAULT_MONITOR_COMMAND = ("gdbus", "monitor", "--system", "--dest", BLUEZ_SERVICE)
_DEVICE_PATH_RE = re.compile(r"^/org/bluez/hci\d+/dev_[0-9A-Fa-f_]+$")
_MAC_RE = re.compile(r"(?i)(?<![0-9a-f])([0-9a-f]{2}(?::[0-9a-f]{2}){5})(?![0-9a-f])")


@dataclass(frozen=True)
class BatterySnapshot:
    available: bool = False
    percentage: Optional[int] = None
    connected: Optional[bool] = None
    charging: Optional[bool] = None
    charging_source: str = ""
    source: str = ""
    device_path: str = ""
    address: str = ""
    error: str = ""

    @classmethod
    def unavailable(cls, reason: str = "", **kwargs: Any) -> "BatterySnapshot":
        return cls(available=False, error=reason, **kwargs)


@dataclass(frozen=True)
class BatteryNotification:
    kind: str  # connection, disconnection, percentage, low, critical, charging
    title: str
    body: str
    duration: float = NOTIFICATION_SECONDS
    percent: Optional[int] = None
    charging: Optional[bool] = None


@dataclass
class BatteryStateMachine:
    """Convert snapshots into deduplicated, meaningful notification events."""

    low_threshold: int = LOW_BATTERY_PERCENT
    critical_threshold: int = CRITICAL_BATTERY_PERCENT
    initialized: bool = False
    connected_seen: Optional[bool] = None
    charging_seen: Optional[bool] = None
    last_percentage: Optional[int] = None
    low_active: bool = False
    critical_active: bool = False
    events_emitted: int = 0
    last_event_kind: str = ""

    def _emit(self, events: List[BatteryNotification], kind: str, body: str, percent: Optional[int] = None, charging: Optional[bool] = None) -> None:
        events.append(
            BatteryNotification(
                kind=kind,
                title="SPOTLIGHT",
                body=body,
                duration=NOTIFICATION_SECONDS,
                percent=percent,
                charging=charging,
            )
        )
        self.events_emitted += 1
        self.last_event_kind = kind

    def _reset_thresholds(self) -> None:
        self.low_active = False
        self.critical_active = False

    def apply(self, snapshot: BatterySnapshot) -> List[BatteryNotification]:
        events: List[BatteryNotification] = []
        percentage: Optional[int] = None
        if snapshot.available and isinstance(snapshot.percentage, int):
            percentage = max(0, min(100, int(snapshot.percentage)))
        connected = snapshot.connected if snapshot.connected in (True, False) else None
        charging = snapshot.charging if snapshot.charging in (True, False) else None
        first = not self.initialized
        self.initialized = True

        connection_event = False
        charging_event = False
        threshold_event = False

        # ---- connection / disconnection transitions ------------------------
        if connected is True:
            if self.connected_seen is not True:
                body = "Connected"
                if percentage is not None:
                    body += f" - {percentage}%"
                self._emit(events, "connection", body, percentage, charging)
                connection_event = True
                if percentage is not None:
                    self.last_percentage = percentage
                self._reset_thresholds()
                if percentage is not None:
                    # Keep thresholds accurate for this first connected sample.
                    threshold_event = self._evaluate_thresholds(events, percentage, charging)
        elif connected is False:
            if self.connected_seen is True:
                self._emit(events, "disconnection", "Disconnected", None, None)
                connection_event = True
                self._reset_thresholds()
                self.last_percentage = None
        if connected is not None:
            self.connected_seen = connected

        # ---- explicit charging only ----------------------------------------
        if connected is not False:
            if charging is True and self.charging_seen is not True:
                body = "Charging"
                if percentage is not None:
                    body += f" - {percentage}%"
                self._emit(events, "charging", body, percentage, True)
                charging_event = True
                if percentage is not None:
                    self.last_percentage = percentage
            if charging is not None:
                self.charging_seen = charging
        else:
            # A disconnected device has no verified charging state.
            self.charging_seen = None

        # ---- percentage / low / critical -----------------------------------
        if connected is not False and percentage is not None:
            if not threshold_event and not connection_event and not charging_event:
                threshold_event = self._evaluate_thresholds(events, percentage, charging)
            elif not threshold_event:
                # A connection/charging event already includes the percentage;
                # still keep threshold state current without duplicating it.
                self._update_threshold_flags(percentage)
            if (
                not threshold_event
                and not connection_event
                and not charging_event
                and percentage != self.last_percentage
            ):
                body = f"Battery {percentage}%"
                if charging is True:
                    body += " - Charging"
                self._emit(events, "percentage", body, percentage, charging)
                self.last_percentage = percentage
        elif connected is False:
            self.last_percentage = None

        return events

    def _update_threshold_flags(self, percentage: int) -> None:
        if percentage > self.low_threshold:
            self.low_active = False
            self.critical_active = False
        elif percentage <= self.critical_threshold:
            self.low_active = True
            self.critical_active = True
        elif percentage <= self.low_threshold:
            self.low_active = True
            self.critical_active = False

    def _evaluate_thresholds(
        self,
        events: List[BatteryNotification],
        percentage: int,
        charging: Optional[bool],
    ) -> bool:
        """Update threshold state and emit low/critical once per crossing."""
        if percentage > self.low_threshold:
            self._reset_thresholds()
            return False
        if percentage <= self.critical_threshold:
            self.low_active = True
            if not self.critical_active:
                self._emit(
                    events,
                    "critical",
                    f"Battery critical - {percentage}%",
                    percentage,
                    charging,
                )
                self.critical_active = True
                self.last_percentage = percentage
                return True
            return False
        self.critical_active = False
        if percentage <= self.low_threshold and not self.low_active:
            self._emit(
                events,
                "low",
                f"Battery low - {percentage}%",
                percentage,
                charging,
            )
            self.low_active = True
            self.last_percentage = percentage
            return True
        return False


def _parse_busctl_property(text: str) -> Optional[Tuple[str, str]]:
    lines = [line.strip() for line in str(text or "").splitlines() if line.strip()]
    if not lines:
        return None
    line = lines[-1]
    match = re.match(r"^(\S+)\s+(.*)$", line)
    if match:
        return match.group(1), match.group(2).strip()
    return "", line


def _parse_bool_value(raw: str) -> Optional[bool]:
    value = str(raw or "").strip().lower()
    if value in ("true", "yes", "1"):
        return True
    if value in ("false", "no", "0"):
        return False
    return None


def _parse_int_value(raw: str) -> Optional[int]:
    value = str(raw or "").strip()
    if not value:
        return None
    try:
        return int(value, 0)
    except ValueError:
        match = re.search(r"-?(?:0x[0-9a-fA-F]+|\d+)", value)
        if not match:
            return None
        try:
            return int(match.group(0), 0)
        except ValueError:
            return None


def _parse_string_value(raw: str) -> str:
    value = str(raw or "").strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        value = value[1:-1]
    return value


class BlueZBatteryBackend:
    """Read-only BlueZ D-Bus access (no writes, pairing or connections)."""

    def __init__(
        self,
        runner: Optional[Callable[[List[str]], Any]] = None,
        discovery: Optional[Callable[[], Any]] = None,
        timeout: float = 1.5,
    ) -> None:
        self._runner = runner or self._default_runner
        self._discovery = discovery or discover_spotlight_devices
        self.timeout = float(timeout)
        self._last_device_path = ""

    def _default_runner(self, args: List[str]) -> Any:
        return subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=self.timeout,
            check=False,
        )

    def _run(self, args: List[str]) -> Tuple[int, str, str]:
        try:
            result = self._runner(args)
        except subprocess.TimeoutExpired:
            return 124, "", f"D-Bus command timed out after {self.timeout:g}s"
        except OSError as exc:
            return 127, "", str(exc)
        except Exception as exc:  # keep UI/diagnostics graceful on odd failures
            return 1, "", str(exc)
        return (
            int(getattr(result, "returncode", 1)),
            str(getattr(result, "stdout", "") or ""),
            str(getattr(result, "stderr", "") or ""),
        )

    def _get_property(self, path: str, interface: str, name: str) -> Tuple[bool, str, str]:
        rc, out, err = self._run(
            ["busctl", "--system", "get-property", BLUEZ_SERVICE, path, interface, name]
        )
        if rc != 0:
            message = (err or out).strip()
            if message:
                message = message.splitlines()[-1]
            else:
                message = f"busctl exit {rc}"
            return False, "", message
        parsed = _parse_busctl_property(out)
        if parsed is None:
            return False, "", "empty property response"
        return True, parsed[1], ""

    def _spotlight_mac(self) -> str:
        try:
            result = self._discovery()
        except Exception:
            return ""
        for info in getattr(result, "devices", []) or []:
            if (
                str(getattr(info, "product", "")).lower() == SPOTLIGHT_BLUETOOTH_PRODUCT
                and str(getattr(info, "transport", "")) == "bluetooth"
            ):
                for attr in ("uniq", "identity", "phys"):
                    match = _MAC_RE.search(str(getattr(info, attr, "") or ""))
                    if match:
                        return match.group(1).upper()
        return ""

    def _tree_paths(self) -> Tuple[List[str], str]:
        rc, out, err = self._run(
            ["busctl", "--system", "tree", "--list", BLUEZ_SERVICE]
        )
        if rc != 0:
            message = (err or out).strip() or f"busctl exit {rc}"
            return [], message.splitlines()[-1]
        paths = []
        for line in out.splitlines():
            candidate = line.strip()
            if _DEVICE_PATH_RE.match(candidate):
                paths.append(candidate)
        return paths, ""

    def _address_for_path(self, path: str) -> str:
        ok, raw, _ = self._get_property(path, DEVICE_INTERFACE, "Address")
        if ok:
            value = _parse_string_value(raw).strip().upper()
            if _MAC_RE.fullmatch(value):
                return value
        suffix = path.rsplit("/", 1)[-1]
        if suffix.startswith("dev_"):
            parts = suffix[4:].split("_")
            if len(parts) == 6 and all(len(part) == 2 for part in parts):
                return ":".join(parts).upper()
        return ""

    def _find_device_path(self) -> Tuple[str, str, str, bool]:
        """Return (path, address, error, d_bus_failed)."""
        paths, tree_error = self._tree_paths()
        if tree_error:
            return "", "", f"BlueZ D-Bus unavailable: {tree_error}", True
        mac = self._spotlight_mac()
        if mac:
            suffix = "dev_" + mac.upper().replace(":", "_")
            for path in paths:
                if path.rsplit("/", 1)[-1] == suffix:
                    self._last_device_path = path
                    return path, mac, "", False
        modalias_candidates: List[str] = []
        for path in paths:
            ok, raw, _ = self._get_property(path, DEVICE_INTERFACE, "Modalias")
            if not ok:
                continue
            modalias = _parse_string_value(raw).upper()
            if LOGITECH_VENDOR.upper() in modalias and SPOTLIGHT_BLUETOOTH_PRODUCT.upper() in modalias:
                modalias_candidates.append(path)
        if modalias_candidates:
            # Prefer a currently connected Spotlight object when stale bonded
            # device objects share the same USB modalias.
            chosen = modalias_candidates[0]
            for path in modalias_candidates:
                ok, raw, _ = self._get_property(path, DEVICE_INTERFACE, "Connected")
                if ok and _parse_bool_value(raw) is True:
                    chosen = path
                    break
            address = self._address_for_path(chosen) or mac
            self._last_device_path = chosen
            return chosen, address, "", False
        for path in paths:
            for prop in ("Alias", "Name"):
                ok, raw, _ = self._get_property(path, DEVICE_INTERFACE, prop)
                if ok and _parse_string_value(raw).strip().lower() == "spotlight":
                    address = self._address_for_path(path) or mac
                    self._last_device_path = path
                    return path, address, "", False
        self._last_device_path = ""
        return "", mac, "no Bluetooth Spotlight (046d:b503) in BlueZ D-Bus", False

    def _read_charging(self, path: str) -> Tuple[Optional[bool], str]:
        """Charging only when explicitly exposed by Battery1/hardware/OS."""
        ok, raw, _ = self._get_property(path, BATTERY_INTERFACE, "Charging")
        if ok:
            parsed = _parse_bool_value(raw)
            if parsed is not None:
                return parsed, "explicit Battery1.Charging"
        ok, raw, _ = self._get_property(path, BATTERY_INTERFACE, "Status")
        if ok:
            status = _parse_string_value(raw).strip().lower()
            if status:
                if "charg" in status and "discharg" not in status and "not charg" not in status:
                    return True, f"explicit Battery1.Status={status}"
                if status in ("discharging", "full", "not charging", "idle"):
                    return False, f"explicit Battery1.Status={status}"
                return None, f"unrecognized Battery1.Status={status}"
        return None, "not exposed by BlueZ Battery1"

    def snapshot(self) -> BatterySnapshot:
        had_cached = bool(self._last_device_path)
        path, address, find_error, d_bus_failed = self._find_device_path()
        if not path:
            if d_bus_failed:
                return BatterySnapshot.unavailable(find_error, address=address)
            if had_cached:
                # The previously found Spotlight object disappeared.  This is
                # an explicit absence, not a D-Bus read failure.
                return BatterySnapshot.unavailable(
                    find_error or "Spotlight device missing from BlueZ",
                    connected=False,
                    address=address,
                )
            return BatterySnapshot.unavailable(find_error or "Spotlight battery unavailable", address=address)

        connected: Optional[bool] = None
        errors: List[str] = []
        ok, raw, err = self._get_property(path, DEVICE_INTERFACE, "Connected")
        if ok:
            connected = _parse_bool_value(raw)
            if connected is None:
                errors.append(f"invalid Connected value: {raw}")
        else:
            errors.append(f"Connected: {err}")

        percentage: Optional[int] = None
        ok, raw, err = self._get_property(path, BATTERY_INTERFACE, "Percentage")
        if ok:
            parsed = _parse_int_value(raw)
            if parsed is not None and 0 <= parsed <= 100:
                percentage = parsed
            else:
                errors.append(f"invalid Battery1.Percentage value: {raw}")
        else:
            errors.append(f"Battery1.Percentage: {err}")

        source = ""
        ok, raw, _ = self._get_property(path, BATTERY_INTERFACE, "Source")
        if ok:
            source = _parse_string_value(raw)

        charging, charging_source = self._read_charging(path)
        available = percentage is not None
        error = "" if available else ("; ".join(errors) or "Battery1 Percentage unavailable")
        return BatterySnapshot(
            available=available,
            percentage=percentage,
            connected=connected,
            charging=charging,
            charging_source=charging_source,
            source=source,
            device_path=path,
            address=address or "",
            error=error,
        )


def monitor_line_requires_refresh(line: str, device_path: Optional[str] = None) -> bool:
    """Return True for the Spotlight's BlueZ Battery1/Device1 signals."""
    text = str(line or "").strip()
    if not text or text.startswith("Monitoring "):
        return False
    if "/org/bluez/" not in text:
        return False
    if device_path:
        signal_path = text.split(":", 1)[0].strip()
        if signal_path != device_path:
            return False
    relevant_interface = BATTERY_INTERFACE in text or DEVICE_INTERFACE in text
    if not relevant_interface:
        return False
    return any(
        marker in text
        for marker in (
            "org.freedesktop.DBus.Properties.PropertiesChanged",
            "org.freedesktop.DBus.ObjectManager.InterfacesAdded",
            "org.freedesktop.DBus.ObjectManager.InterfacesRemoved",
        )
    )


class BatteryMonitor:
    """Background event-driven BlueZ monitor with a thread-safe UI queue."""

    def __init__(
        self,
        backend: Optional[BlueZBatteryBackend] = None,
        monitor_command: Optional[Sequence[str]] = None,
        monitor_factory: Optional[Callable[[], Any]] = None,
        monitor_enabled: bool = True,
        clock: Callable[[], float] = time.monotonic,
        restart_delay: float = 1.0,
    ) -> None:
        self.backend = backend or BlueZBatteryBackend()
        self.monitor_command = list(monitor_command or DEFAULT_MONITOR_COMMAND)
        self._monitor_factory = monitor_factory
        self.monitor_enabled = bool(monitor_enabled)
        self.clock = clock
        self.restart_delay = max(0.01, float(restart_delay))
        self._state = BatteryStateMachine()
        self._lock = threading.Lock()
        self._snapshot = BatterySnapshot.unavailable("BlueZ battery state not read yet")
        self._notifications: List[BatteryNotification] = []
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._proc: Any = None
        self._monitor_state = "not_started"
        self._monitor_error = ""
        self._refresh_count = 0
        self._monitor_restarts = 0
        self._events_total = 0
        self._last_event_kind = ""

    # -- state consumption ------------------------------------------------
    def process_snapshot(self, snapshot: BatterySnapshot) -> List[BatteryNotification]:
        with self._lock:
            events = self._state.apply(snapshot)
            self._snapshot = snapshot
            if events:
                self._notifications.extend(events)
                self._events_total += len(events)
                self._last_event_kind = events[-1].kind
            return events

    def refresh(self) -> BatterySnapshot:
        try:
            snapshot = self.backend.snapshot()
        except Exception as exc:
            snapshot = BatterySnapshot.unavailable(f"battery backend error: {exc}")
        with self._lock:
            self._refresh_count += 1
        self.process_snapshot(snapshot)
        return snapshot

    def snapshot(self) -> BatterySnapshot:
        with self._lock:
            return self._snapshot

    def drain_notifications(self) -> List[BatteryNotification]:
        with self._lock:
            events, self._notifications = self._notifications, []
            return events

    # -- lifecycle ---------------------------------------------------------
    def _spawn_monitor(self) -> Any:
        if self._monitor_factory is not None:
            return self._monitor_factory()
        return subprocess.Popen(
            self.monitor_command,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            bufsize=1,
        )

    def start(self) -> bool:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return True
            self._stop_event.clear()
            self._monitor_state = "starting"
            self._monitor_error = ""
            self._thread = threading.Thread(target=self._run_loop, name="catflix-battery", daemon=True)
            self._thread.start()
        return True

    def stop(self) -> None:
        self._stop_event.set()
        with self._lock:
            proc = self._proc
        if proc is not None:
            try:
                proc.terminate()
            except Exception:
                pass
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2.0)
        with self._lock:
            self._monitor_state = "stopped"
            self._proc = None

    def _run_loop(self) -> None:
        try:
            self.refresh()  # initial one-shot snapshot; no periodic polling
            if not self.monitor_enabled:
                with self._lock:
                    self._monitor_state = "snapshot_only"
                return
            while not self._stop_event.is_set():
                try:
                    proc = self._spawn_monitor()
                except OSError as exc:
                    with self._lock:
                        self._monitor_state = "unavailable"
                        self._monitor_error = f"event monitor unavailable: {exc}"
                    return
                except Exception as exc:
                    with self._lock:
                        self._monitor_state = "unavailable"
                        self._monitor_error = f"event monitor unavailable: {exc}"
                    return
                with self._lock:
                    self._proc = proc
                    self._monitor_state = "monitoring"
                    self._monitor_error = ""
                try:
                    stdout = getattr(proc, "stdout", None)
                    if stdout is not None:
                        for line in stdout:
                            if self._stop_event.is_set():
                                break
                            # Accept BlueZ device property signals globally: a
                            # stale bonded object may be cached while the real
                            # Spotlight reconnects under another object path.
                            # Snapshot matching keeps notifications Spotlight-only.
                            if monitor_line_requires_refresh(line):
                                self.refresh()
                finally:
                    try:
                        if proc.poll() is None:
                            proc.terminate()
                            try:
                                proc.wait(timeout=1.0)
                            except Exception:
                                try:
                                    proc.kill()
                                except Exception:
                                    pass
                    except Exception:
                        pass
                    with self._lock:
                        self._proc = None
                if self._stop_event.is_set():
                    break
                code = getattr(proc, "returncode", None)
                with self._lock:
                    self._monitor_state = "reconnecting"
                    self._monitor_error = f"event monitor exited (code {code})"
                # One refresh after a monitor exit catches changes during a
                # BlueZ restart; then wait for events again, not a poll loop.
                self.refresh()
                with self._lock:
                    restarts = self._monitor_restarts
                delay = min(30.0, self.restart_delay * (2 ** min(restarts, 5)))
                if self._stop_event.wait(delay):
                    break
                with self._lock:
                    self._monitor_restarts += 1
        finally:
            with self._lock:
                if self._monitor_state not in ("snapshot_only", "unavailable"):
                    self._monitor_state = "stopped"
                self._proc = None

    def diagnostics_lines(self) -> List[str]:
        with self._lock:
            snap = self._snapshot
            state = self._monitor_state
            error = self._monitor_error
            refreshes = self._refresh_count
            restarts = self._monitor_restarts
            events_total = self._events_total
            last_event = self._last_event_kind
        percentage = f"{snap.percentage}%" if snap.percentage is not None else "unavailable"
        connected = "yes" if snap.connected is True else ("no" if snap.connected is False else "unknown")
        if snap.charging is True:
            charging = f"yes ({snap.charging_source or 'explicit'})"
        elif snap.charging is False:
            charging = f"no ({snap.charging_source or 'explicit'})"
        else:
            charging = f"unknown ({snap.charging_source or 'not exposed'})"
        lines = [
            f"  runtime_battery_monitor={state}",
            f"  runtime_battery_refreshes={refreshes} restarts={restarts} events={events_total}",
            f"  runtime_battery_last_event={last_event or 'none'}",
            f"  runtime_battery_percentage={percentage} connected={connected} charging={charging}",
        ]
        if snap.device_path:
            lines.append(f"  runtime_battery_device={snap.device_path}")
        if snap.error:
            lines.append(f"  runtime_battery_error={snap.error}")
        if error:
            lines.append(f"  runtime_battery_monitor_error={error}")
        return lines


def battery_bar(percentage: int, ascii_only: bool = False, cells: int = 4) -> str:
    cells = max(1, int(cells))
    pct = max(0, min(100, int(percentage)))
    filled = int(math.ceil(pct * cells / 100.0)) if pct > 0 else 0
    filled = max(0, min(cells, filled))
    if ascii_only:
        return "[" + "#" * filled + "-" * (cells - filled) + "]"
    return "▰" * filled + "▱" * (cells - filled)


def battery_indicator_texts(
    snapshot: Optional[BatterySnapshot],
    ascii_only: bool = False,
) -> Tuple[str, str, str]:
    """Return (full, compact, status) for the guide battery indicator."""
    if snapshot is None:
        return "BAT --", "BAT --", "unavailable"
    if snapshot.connected is False:
        return "BAT OFF", "BAT OFF", "disconnected"
    percentage = snapshot.percentage if snapshot.available and isinstance(snapshot.percentage, int) else None
    if percentage is None:
        return "BAT --", "BAT --", "unavailable"
    pct = max(0, min(100, int(percentage)))
    bar = battery_bar(pct, ascii_only=ascii_only)
    if snapshot.charging is True:
        return f"CHG {bar} {pct}%", f"CHG {pct}%", "charging"
    if pct <= CRITICAL_BATTERY_PERCENT:
        status = "critical"
    elif pct <= LOW_BATTERY_PERCENT:
        status = "low"
    else:
        status = "normal"
    return f"BAT {bar} {pct}%", f"{bar} {pct}%", status


def battery_diagnostics_lines(
    enabled: bool = True,
    backend: Optional[BlueZBatteryBackend] = None,
    gdbus_available: Optional[bool] = None,
    busctl_available: Optional[bool] = None,
) -> List[str]:
    """One-shot read-only diagnostics; never grabs or changes Bluetooth."""
    if gdbus_available is None:
        gdbus_available = shutil.which("gdbus") is not None
    if busctl_available is None:
        busctl_available = shutil.which("busctl") is not None
    backend = backend or BlueZBatteryBackend()
    try:
        snapshot = backend.snapshot()
    except Exception as exc:
        snapshot = BatterySnapshot.unavailable(f"battery backend error: {exc}")
    percentage = f"{snapshot.percentage}%" if snapshot.percentage is not None else "unavailable"
    connected = "yes" if snapshot.connected is True else ("no" if snapshot.connected is False else "unknown")
    if snapshot.charging is True:
        charging = f"yes ({snapshot.charging_source or 'explicit'})"
    elif snapshot.charging is False:
        charging = f"no ({snapshot.charging_source or 'explicit'})"
    else:
        charging = f"unknown ({snapshot.charging_source or 'not exposed'})"
    lines = [
        "Spotlight battery (BlueZ D-Bus):",
        f"  battery_enabled={'yes' if enabled else 'no'} transport=bluetooth interface={BATTERY_INTERFACE}",
        f"  event_monitor={'available (gdbus monitor)' if gdbus_available else 'unavailable (gdbus missing)'} busctl={'available' if busctl_available else 'unavailable'}",
        f"  battery_available={'yes' if snapshot.available else 'no'} percentage={percentage}",
        f"  connected={connected} charging={charging}",
        f"  source={snapshot.source or 'unknown'} device_path={snapshot.device_path or 'none'} address={snapshot.address or 'unknown'}",
    ]
    if snapshot.error:
        lines.append(f"  error={snapshot.error}")
    return lines

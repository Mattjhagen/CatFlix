#!/usr/bin/env python3
"""Read-only, device-specific capture of Logitech Spotlight HID events.

This tool never grabs devices and never takes the MattFlix ownership lock.
It identifies SPOTLIGHT Keyboard/Mouse input nodes by sysfs vendor/product/bus
and the SPOTLIGHT raw HID node by sysfs.  Every raw input_event and raw HID
report is written with monotonic and wall-clock timestamps.  It rescans and
reopens devices after Bluetooth disconnect/reconnect without restarting.
"""

from __future__ import annotations

import argparse
import errno
import json
import os
import select
import signal
import struct
import sys
import time
from typing import Dict, List, Optional, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from spotlight import discover_spotlight_devices, parse_input_events

EVENT_STRUCT = struct.Struct("@llHHi")
EV_SYN = 0
EV_KEY = 1
EV_REL = 2
EV_MSC = 4

KEY_NAMES: Dict[int, str] = {
    105: "KEY_LEFT",
    106: "KEY_RIGHT",
    103: "KEY_UP",
    108: "KEY_DOWN",
    28: "KEY_ENTER",
    96: "KEY_KPENTER",
    1: "KEY_ESC",
    42: "KEY_BACKSPACE",
    57: "KEY_SPACE",
    272: "BTN_LEFT",
    273: "BTN_RIGHT",
    274: "BTN_MIDDLE",
    275: "BTN_SIDE",
    276: "BTN_EXTRA",
}
REL_NAMES = {0: "REL_X", 1: "REL_Y", 6: "REL_HWHEEL", 7: "REL_DIAL", 8: "REL_WHEEL"}
EV_NAMES = {0: "EV_SYN", 1: "EV_KEY", 2: "EV_REL", 4: "EV_MSC"}


def _name(kind: str, code: int) -> str:
    if kind == "EV_KEY":
        return KEY_NAMES.get(code, f"KEY_{code}")
    if kind == "EV_REL":
        return REL_NAMES.get(code, f"REL_{code}")
    return f"{kind}_{code}"


def _find_spotlight_hidraw() -> List[str]:
    """Find the read-only raw HID node for the SPOTLIGHT HID device."""
    found: List[str] = []
    root = "/sys/class/hidraw"
    try:
        names = sorted(os.listdir(root))
    except OSError:
        return found
    for name in names:
        if not name.startswith("hidraw"):
            continue
        uevent = os.path.join(root, name, "device", "uevent")
        try:
            with open(uevent, "r", encoding="utf-8", errors="replace") as handle:
                text = handle.read()
        except OSError:
            continue
        upper = text.upper()
        if "HID_NAME=SPOTLIGHT" in upper or "0000B503" in upper or "046D:B503" in upper:
            found.append(os.path.join("/dev", name))
    return found


class _Capture:
    def __init__(self, log: object, started: float) -> None:
        self.log = log
        self.started = started
        self.evdev: Dict[str, Tuple[int, object, bytes]] = {}
        self.hidraw: Dict[str, int] = {}

    def close_all(self) -> None:
        for path, (fd, _item, _buf) in list(self.evdev.items()):
            try:
                os.close(fd)
            except OSError:
                pass
        for path, fd in list(self.hidraw.items()):
            try:
                os.close(fd)
            except OSError:
                pass
        self.evdev.clear()
        self.hidraw.clear()

    def _close_fd(self, fd: int) -> None:
        for path, (current, _item, _buf) in list(self.evdev.items()):
            if current == fd:
                self.evdev.pop(path, None)
                break
        for path, current in list(self.hidraw.items()):
            if current == fd:
                self.hidraw.pop(path, None)
                break
        try:
            os.close(fd)
        except OSError:
            pass

    def rescan(self) -> None:
        discovery = discover_spotlight_devices()
        wanted_evdev = {
            item.path: item
            for item in discovery.devices
            if item.role in ("buttons", "pointer")
        }
        for path in list(self.evdev):
            if path not in wanted_evdev:
                self._close_fd(self.evdev[path][0])
        for path, item in wanted_evdev.items():
            if path in self.evdev:
                continue
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
            except OSError as exc:
                self._log({"kind": "open_error", "path": path, "error": str(exc)})
                continue
            self.evdev[path] = (fd, item, b"")
            self._log({"kind": "open", "path": path, "role": item.role, "name": item.name})
        wanted_hidraw = set(_find_spotlight_hidraw())
        for path in list(self.hidraw):
            if path not in wanted_hidraw:
                self._close_fd(self.hidraw[path])
        for path in sorted(wanted_hidraw):
            if path in self.hidraw:
                continue
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
            except OSError as exc:
                self._log({"kind": "hidraw_open_error", "path": path, "error": str(exc)})
                continue
            self.hidraw[path] = fd
            self._log({"kind": "hidraw_open", "path": path})

    def _log(self, row: Dict[str, object]) -> None:
        self.log.write(json.dumps(row) + "\n")
        self.log.flush()
        print(json.dumps(row), flush=True)

    def fds(self) -> List[int]:
        return [fd for fd, _item, _buf in self.evdev.values()] + list(self.hidraw.values())

    def read_fd(self, fd: int) -> None:
        for path, (current, item, buffer) in list(self.evdev.items()):
            if current != fd:
                continue
            try:
                data = os.read(fd, 4096)
            except BlockingIOError:
                return
            except OSError as exc:
                if exc.errno not in (errno.EAGAIN, errno.EWOULDBLOCK):
                    self._close_fd(fd)
                return
            if not data:
                self._close_fd(fd)
                return
            events, buffer = parse_input_events(data, buffer)
            self.evdev[path] = (fd, item, buffer)
            now_mono = time.monotonic()
            now_wall = time.time()
            for ev_type, code, value in events:
                if ev_type == EV_SYN:
                    continue
                kind = EV_NAMES.get(ev_type, f"EV_{ev_type}")
                self._log({
                    "kind": "event",
                    "wall_time": round(now_wall, 6),
                    "mono": round(now_mono - self.started, 6),
                    "path": path,
                    "role": item.role,
                    "device_name": item.name,
                    "event_type": kind,
                    "code": code,
                    "name": _name(kind, code),
                    "value": value,
                })
            return
        for path, current in list(self.hidraw.items()):
            if current != fd:
                continue
            try:
                data = os.read(fd, 4096)
            except BlockingIOError:
                return
            except OSError as exc:
                if exc.errno not in (errno.EAGAIN, errno.EWOULDBLOCK):
                    self._close_fd(fd)
                return
            if not data:
                self._close_fd(fd)
                return
            self._log({
                "kind": "hidraw_report",
                "wall_time": round(time.time(), 6),
                "mono": round(time.monotonic() - self.started, 6),
                "path": path,
                "report_id": data[0] if data else None,
                "length": len(data),
                "raw_hex": data.hex(),
            })


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default=os.path.join(ROOT, "artifacts", "spotlight-hid-capture.jsonl"))
    parser.add_argument("--seconds", type=float, default=120.0)
    parser.add_argument("--no-hidraw", action="store_true")
    args = parser.parse_args()

    discovery = discover_spotlight_devices()
    hidraw_paths = [] if args.no_hidraw else _find_spotlight_hidraw()
    out_path = os.path.abspath(args.output)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    started = time.monotonic()
    deadline = started + max(1.0, float(args.seconds))
    with open(out_path, "w", encoding="utf-8") as log:
        start = {
            "kind": "capture_start",
            "wall_time": time.time(),
            "monotonic": started,
            "transport": discovery.transport,
            "devices": [
                {
                    "path": item.path,
                    "role": item.role,
                    "name": item.name,
                    "vendor": item.vendor,
                    "product": item.product,
                    "bus": item.bus,
                    "transport": item.transport,
                    "identity": item.identity,
                    "uniq": item.uniq,
                    "phys": item.phys,
                    "caps": item.capability_text(),
                }
                for item in discovery.devices
            ],
            "hidraw": hidraw_paths,
            "note": "read-only capture; no EVIOCGRAB; no ownership lock; rescans on reconnect",
        }
        log.write(json.dumps(start) + "\n")
        log.flush()
        print(json.dumps(start), flush=True)
        capture = _Capture(log, started)
        capture.rescan()
        stop = False

        def _stop(_signum: int, _frame: object) -> None:
            nonlocal stop
            stop = True

        signal.signal(signal.SIGTERM, _stop)
        signal.signal(signal.SIGINT, _stop)
        last_scan = time.monotonic()
        while not stop and time.monotonic() < deadline:
            now = time.monotonic()
            if now - last_scan >= 1.0:
                capture.rescan()
                last_scan = now
            fds = capture.fds()
            timeout = max(0.0, min(0.5, deadline - time.monotonic()))
            if not fds:
                time.sleep(timeout)
                continue
            try:
                readable, _, _ = select.select(fds, [], [], timeout)
            except (OSError, ValueError):
                # A stale descriptor: let the rescan replace it.
                for fd in fds:
                    capture._close_fd(fd)
                continue
            for fd in readable:
                capture.read_fd(fd)
        end = {"kind": "capture_end", "wall_time": time.time(), "mono": round(time.monotonic() - started, 6)}
        capture._log(end)
        capture.close_all()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

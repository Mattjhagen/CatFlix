"""Logitech Spotlight receiver/Bluetooth input for MattFlix.

The hardware mapping was verified on Kali with evtest:

* USB receiver 046d:c53e (bus 0003): keyboard-like interface has
  KEY_RIGHT (106) = Middle, KEY_LEFT (105) = Bottom; mouse-like interface has
  BTN_LEFT (272) = Top/Pointer.
* Direct Bluetooth 046d:b503 (bus 0005): SPOTLIGHT Keyboard has the same
  KEY_RIGHT/KEY_LEFT buttons; SPOTLIGHT Mouse has BTN_LEFT = Top/Pointer.
* MattFlix maps Middle (KEY_RIGHT) to UP / previous and Bottom (KEY_LEFT) to
  DOWN / next, matching the physical remote layout confirmed by the owner.
* The separate Logitech receiver 046d:c534 is never opened or grabbed.

Devices are discovered by sysfs bus/vendor/product IDs, device identity and
interface capabilities, never by fixed event numbers.  Bluetooth is preferred
when both transports are present.  A background reader uses select() (event
driven, no busy loop), grabs the selected interfaces when allowed so their keys
are not also delivered to the terminal, and re-discovers after USB or Bluetooth
sleep, disconnect and reconnect (including recreated nodes with the same event
number).
"""

from __future__ import annotations

import errno
import fcntl
import os
import queue
import re
import select
import struct
import threading
import time
from dataclasses import dataclass, field, replace
from typing import Any, Callable, Dict, FrozenSet, List, Optional, Sequence, Set, Tuple

# Linux input event constants
EV_SYN = 0
EV_KEY = 1
EV_REL = 2
KEY_LEFT = 105
KEY_RIGHT = 106
BTN_LEFT = 272

LOGITECH_VENDOR = "046d"
SPOTLIGHT_USB_PRODUCT = "c53e"
SPOTLIGHT_BLUETOOTH_PRODUCT = "b503"
SPOTLIGHT_PRODUCT = SPOTLIGHT_USB_PRODUCT  # retained for existing callers/tests
SPOTLIGHT_PRODUCTS = (SPOTLIGHT_USB_PRODUCT, SPOTLIGHT_BLUETOOTH_PRODUCT)
OTHER_RECEIVER_PRODUCT = "c534"
BUS_USB = "0003"
BUS_BLUETOOTH = "0005"
TRANSPORT_PREFERENCE = ("bluetooth", "usb")
_TRANSPORT_BY_PRODUCT = {
    SPOTLIGHT_USB_PRODUCT: ("usb", BUS_USB),
    SPOTLIGHT_BLUETOOTH_PRODUCT: ("bluetooth", BUS_BLUETOOTH),
}

WORD_BITS = struct.calcsize("@L") * 8
EVENT_STRUCT = struct.Struct("@llHHi")
EVENT_SIZE = EVENT_STRUCT.size
EVIOCGRAB = (1 << 30) | (struct.calcsize("i") << 16) | (ord("E") << 8) | 0x90

DEFAULT_DOUBLE_CLICK_MS = 350
SPOTLIGHT_DOUBLE_CLICK_MIN_MS = 50
SPOTLIGHT_DOUBLE_CLICK_MAX_MS = 2000
DEFAULT_DEDUPE_MS = 300
DEFAULT_OWNERSHIP_LOCK_NAME = "catflix-spotlight.lock"
_ROLE_LABELS = {"buttons": "Middle/Bottom buttons", "pointer": "Top pointer"}
_HEX_RE = re.compile(r"^[0-9a-fA-F]+$")


def default_ownership_lock_file(env: Optional[Dict[str, str]] = None) -> str:
    """Return the per-user lock file that allows only one Spotlight owner."""
    source = os.environ if env is None else env
    override = (source.get("CATFLIX_SPOTLIGHT_LOCK_FILE") or "").strip()
    if override:
        return os.path.abspath(os.path.expanduser(override))
    runtime = source.get("XDG_RUNTIME_DIR") or os.path.join(
        source.get("HOME", os.path.expanduser("~")), ".cache"
    )
    return os.path.join(os.path.expanduser(runtime), DEFAULT_OWNERSHIP_LOCK_NAME)


def _proc_cmdline(pid: int, proc_root: str = "/proc") -> str:
    try:
        with open(os.path.join(proc_root, str(pid), "cmdline"), "rb") as handle:
            raw = handle.read()
    except OSError:
        return ""
    return " ".join(
        part.decode("utf-8", "replace") for part in raw.split(b"\0") if part
    )


def probe_spotlight_ownership(
    lock_file: Optional[str] = None,
    proc_root: str = "/proc",
) -> Dict[str, Any]:
    """Read-only probe of the Spotlight ownership lock (never grabs devices)."""
    path = lock_file or default_ownership_lock_file()
    info: Dict[str, Any] = {
        "lock_file": path,
        "held": False,
        "pid": None,
        "alive": False,
        "label": "",
        "cmdline": "",
    }
    if not os.path.exists(path):
        return info
    pid: Optional[int] = None
    label = ""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            lines = handle.read().splitlines()
        if lines and lines[0].strip().isdigit():
            pid = int(lines[0].strip())
        if len(lines) > 1:
            label = lines[1].strip()
    except OSError:
        pass
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return info
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (BlockingIOError, OSError):
            info["held"] = True
        else:
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            except OSError:
                pass
    finally:
        try:
            os.close(fd)
        except OSError:
            pass
    info["pid"] = pid
    info["label"] = label
    if pid is not None:
        try:
            os.kill(pid, 0)
            info["alive"] = True
        except OSError:
            info["alive"] = False
        info["cmdline"] = _proc_cmdline(pid, proc_root=proc_root)
    return info


class SpotlightOwnershipLock:
    """Non-blocking per-user lock for exclusive Spotlight device control."""

    def __init__(self, path: str, label: str = "catflix") -> None:
        self.path = path
        self.label = label
        self.error: Optional[str] = None
        self._fd: Optional[int] = None

    def acquire(self) -> bool:
        if self._fd is not None:
            return True
        directory = os.path.dirname(self.path) or "."
        try:
            os.makedirs(directory, exist_ok=True)
            fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        except OSError as exc:
            self.error = f"cannot open ownership lock {self.path}: {exc}"
            return False
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (BlockingIOError, OSError):
            try:
                os.close(fd)
            except OSError:
                pass
            return False
        try:
            payload = f"{os.getpid()}\n{self.label}\n".encode("utf-8")
            os.lseek(fd, 0, os.SEEK_SET)
            os.ftruncate(fd, 0)
            os.write(fd, payload)
            try:
                os.fsync(fd)
            except OSError:
                pass
        except OSError:
            pass
        self._fd = fd
        self.error = None
        return True

    def release(self) -> None:
        fd = self._fd
        self._fd = None
        if fd is None:
            return
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        except OSError:
            pass
        try:
            os.close(fd)
        except OSError:
            pass

    def owner_info(self, proc_root: str = "/proc") -> Dict[str, Any]:
        info = probe_spotlight_ownership(self.path, proc_root=proc_root)
        info["owned_by_self"] = self._fd is not None
        if self._fd is not None:
            info["held"] = True
            info["pid"] = os.getpid()
            info["alive"] = True
            info["label"] = self.label
            info["cmdline"] = _proc_cmdline(os.getpid(), proc_root=proc_root)
        return info


def _ownership_status_line(lock_file: Optional[str] = None) -> str:
    info = probe_spotlight_ownership(lock_file)
    if not info.get("held"):
        return f"  spotlight_ownership=free lock_file={info['lock_file']}"
    owner = f"pid={info.get('pid') if info.get('pid') is not None else 'unknown'}"
    alive = "yes" if info.get("alive") else "no"
    cmd = info.get("cmdline") or info.get("label") or "unknown process"
    if info.get("pid") == os.getpid():
        return f"  spotlight_ownership=owned_by_this_process {owner} alive={alive} cmd={cmd!r} lock_file={info['lock_file']}"
    return (
        f"  spotlight_ownership=owned_by_other {owner} alive={alive} "
        f"cmd={cmd!r} lock_file={info['lock_file']} "
        "(a second instance will not open or grab the Spotlight devices)"
    )


def parse_bitmap_words(text: str, word_bits: int = WORD_BITS) -> FrozenSet[int]:
    """Decode a Linux sysfs capability bitmap (most-significant word first)."""
    words: List[int] = []
    for item in str(text or "").split():
        if not _HEX_RE.match(item):
            continue
        words.append(int(item, 16))
    bits: Set[int] = set()
    for index, word in enumerate(reversed(words)):
        base = index * word_bits
        value = word
        while value:
            low = value & -value
            bit = low.bit_length() - 1
            bits.add(base + bit)
            value ^= low
    return frozenset(bits)


def _read_text(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read().strip()
    except OSError:
        return ""


@dataclass(frozen=True)
class DeviceInfo:
    path: str
    sysfs: str
    name: str
    vendor: str
    product: str
    role: str  # "buttons", "pointer", or "ignored"
    event_types: FrozenSet[int] = field(default_factory=frozenset)
    key_codes: FrozenSet[int] = field(default_factory=frozenset)
    bus: str = ""
    transport: str = "unknown"
    uniq: str = ""
    phys: str = ""
    identity: str = ""
    reason: str = ""

    def capability_text(self) -> str:
        parts: List[str] = []
        if EV_KEY in self.event_types:
            parts.append("EV_KEY")
        if EV_REL in self.event_types:
            parts.append("EV_REL")
        if KEY_RIGHT in self.key_codes and KEY_LEFT in self.key_codes:
            parts.append("KEY_LEFT+KEY_RIGHT")
        if BTN_LEFT in self.key_codes:
            parts.append("BTN_LEFT")
        return ",".join(parts) or "none"


@dataclass
class DiscoveryResult:
    devices: List[DeviceInfo] = field(default_factory=list)
    ignored: List[DeviceInfo] = field(default_factory=list)
    excluded_other_receiver: List[DeviceInfo] = field(default_factory=list)
    transport: str = "none"
    transports_available: List[str] = field(default_factory=list)


def _device_identity(device_dir: str, transport: str, vendor: str, product: str, uniq: str) -> str:
    """Stable identity for one physical Spotlight transport/device."""
    clean_uniq = uniq.strip()
    if clean_uniq and clean_uniq.lower() not in ("00-00-00-00", "00:00:00:00:00:00"):
        return f"{transport}:{vendor}:{product}:{clean_uniq}"
    # USB receiver interfaces share the parent device directory even when they
    # have different input/inputN children and no useful uniq value.
    core = os.path.dirname(os.path.realpath(device_dir))
    return f"{transport}:{vendor}:{product}:{core}"


def discover_spotlight_devices(
    sysfs_input: str = "/sys/class/input",
    dev_input: str = "/dev/input",
) -> DiscoveryResult:
    """Find Spotlight interfaces by bus/vendor/product, identity and caps.

    Supported transports:
    * USB 046d:c53e on bus 0003.
    * Direct Bluetooth 046d:b503 on bus 0005.

    Bluetooth is preferred when both transports are available.  Only one
    transport is selected, with at most one interface for each role:
    * buttons: EV_KEY with KEY_LEFT and KEY_RIGHT, without BTN_LEFT
      (the Bluetooth SPOTLIGHT Keyboard also advertises EV_REL and extra keys);
    * pointer: EV_KEY with BTN_LEFT and EV_REL, without KEY_LEFT/KEY_RIGHT.

    Interfaces from 046d:c534 and other non-Spotlight Logitech devices are
    recorded as excluded and never selected.  Bus mismatches and unsupported
    capabilities are recorded as ignored/rejected.
    """
    result = DiscoveryResult()
    try:
        names = os.listdir(sysfs_input)
    except OSError:
        return result

    def _event_sort_key(name: str) -> Tuple[int, str]:
        suffix = name[5:]
        return (int(suffix), name) if suffix.isdigit() else (10**9, name)

    candidates: Dict[str, Dict[str, List[DeviceInfo]]] = {
        transport: {"buttons": [], "pointer": []} for transport in TRANSPORT_PREFERENCE
    }
    for node in sorted((n for n in names if n.startswith("event")), key=_event_sort_key):
        device_dir = os.path.join(sysfs_input, node, "device")
        vendor = _read_text(os.path.join(device_dir, "id", "vendor")).lower()
        if vendor != LOGITECH_VENDOR:
            # Includes unrelated keyboards, mice and Bluetooth devices: never
            # opened, grabbed or even listed as Spotlight candidates.
            continue
        product = _read_text(os.path.join(device_dir, "id", "product")).lower()
        bus = _read_text(os.path.join(device_dir, "id", "bustype")).lower()
        name = _read_text(os.path.join(device_dir, "name"))
        uniq = _read_text(os.path.join(device_dir, "uniq"))
        phys = _read_text(os.path.join(device_dir, "phys"))
        path = os.path.join(dev_input, node)
        if product not in SPOTLIGHT_PRODUCTS:
            # Includes the separate 046d:c534 receiver and its paired
            # keyboard/mouse interfaces (for example 4023/4091): never opened.
            result.excluded_other_receiver.append(
                DeviceInfo(
                    path=path, sysfs=device_dir, name=name, vendor=vendor,
                    product=product, role="excluded", bus=bus,
                    transport="excluded", uniq=uniq, phys=phys,
                    reason="non-Spotlight Logitech device (excluded)",
                )
            )
            continue
        transport, expected_bus = _TRANSPORT_BY_PRODUCT[product]
        if bus != expected_bus:
            result.ignored.append(
                DeviceInfo(
                    path=path, sysfs=device_dir, name=name, vendor=vendor,
                    product=product, role="ignored", bus=bus,
                    transport="unknown", uniq=uniq, phys=phys,
                    reason=f"bus mismatch: {product} requires bus {expected_bus}",
                )
            )
            continue
        event_types = parse_bitmap_words(_read_text(os.path.join(device_dir, "capabilities", "ev")))
        key_codes = parse_bitmap_words(_read_text(os.path.join(device_dir, "capabilities", "key")))
        role = "ignored"
        reason = "unsupported capabilities for Spotlight interface"
        if EV_KEY in event_types:
            buttons_caps = KEY_LEFT in key_codes and KEY_RIGHT in key_codes
            pointer_caps = BTN_LEFT in key_codes
            if buttons_caps and not pointer_caps:
                role = "buttons"
            elif pointer_caps and EV_REL in event_types and not buttons_caps:
                role = "pointer"
        info = DeviceInfo(
            path=path,
            sysfs=device_dir,
            name=name,
            vendor=vendor,
            product=product,
            role=role,
            event_types=event_types,
            key_codes=key_codes,
            bus=bus,
            transport=transport,
            uniq=uniq,
            phys=phys,
            identity=_device_identity(device_dir, transport, vendor, product, uniq),
            reason="" if role in ("buttons", "pointer") else reason,
        )
        if role in ("buttons", "pointer"):
            candidates[transport][role].append(info)
        else:
            result.ignored.append(info)

    result.transports_available = [
        transport
        for transport in TRANSPORT_PREFERENCE
        if candidates[transport]["buttons"] or candidates[transport]["pointer"]
    ]
    if result.transports_available:
        selected = result.transports_available[0]
        result.transport = selected
        selected_roles = candidates[selected]
        chosen: List[DeviceInfo] = []
        if selected_roles["buttons"] and selected_roles["pointer"]:
            # Prefer a keyboard/mouse pair from the same physical identity.
            pointer_by_identity = {item.identity: item for item in selected_roles["pointer"]}
            matched = next(
                (item for item in selected_roles["buttons"] if item.identity in pointer_by_identity),
                None,
            )
            if matched is not None:
                chosen = [matched, pointer_by_identity[matched.identity]]
            else:
                chosen = [selected_roles["buttons"][0], selected_roles["pointer"][0]]
        else:
            for role in ("buttons", "pointer"):
                if selected_roles[role]:
                    chosen.append(selected_roles[role][0])
        result.devices = sorted(chosen, key=lambda item: (item.role != "buttons", item.path))
        for transport, roles in candidates.items():
            for _role, items in roles.items():
                for item in items:
                    if item in chosen:
                        continue
                    why = (
                        "bluetooth preferred over usb"
                        if transport != selected
                        else "duplicate role or device not selected"
                    )
                    result.ignored.append(replace(item, role="ignored", reason=why))
    result.ignored.sort(key=lambda item: item.path)
    result.excluded_other_receiver.sort(key=lambda item: item.path)
    return result


def _normalize_discovery(value: Any) -> DiscoveryResult:
    if isinstance(value, DiscoveryResult):
        return value
    if isinstance(value, (list, tuple)):
        devices = [item for item in value if isinstance(item, DeviceInfo)]
        transports = [
            transport
            for transport in TRANSPORT_PREFERENCE
            if any(info.transport == transport for info in devices)
        ]
        return DiscoveryResult(
            devices=devices,
            transport=transports[0] if transports else "none",
            transports_available=transports,
        )
    return DiscoveryResult()


def open_evdev(path: str) -> int:
    return os.open(path, os.O_RDONLY | os.O_NONBLOCK)


def grab_evdev(fd: int, enable: bool) -> bool:
    """Grab/release exclusive access; requires read access, not root."""
    try:
        fcntl.ioctl(fd, EVIOCGRAB, 1 if enable else 0)
        return True
    except OSError:
        return False


def parse_input_events(data: bytes, remainder: bytes = b"") -> Tuple[List[Tuple[int, int, int]], bytes]:
    """Parse complete input_event records, returning (events, leftover bytes)."""
    buf = remainder + bytes(data)
    count = len(buf) // EVENT_SIZE
    events: List[Tuple[int, int, int]] = []
    for index in range(count):
        _sec, _usec, ev_type, code, value = EVENT_STRUCT.unpack_from(buf, index * EVENT_SIZE)
        events.append((int(ev_type), int(code), int(value)))
    return events, buf[count * EVENT_SIZE:]


@dataclass(frozen=True)
class SpotlightAction:
    kind: str  # back (up/previous), next (down/next), pointer_single, pointer_double
    timestamp: float
    raw_code: Optional[int] = None


class ClickDecoder:
    """Configurable single/double click detection for the Top button.

    A single click is never emitted until the double-click window expires.
    Two presses inside the window emit pointer_double immediately.
    """

    def __init__(self, window_seconds: float = DEFAULT_DOUBLE_CLICK_MS / 1000.0) -> None:
        self.window_seconds = max(0.01, float(window_seconds))
        self._pending: Optional[float] = None
        self._pending_code: Optional[int] = BTN_LEFT

    @property
    def pending(self) -> bool:
        return self._pending is not None

    def deadline(self) -> Optional[float]:
        if self._pending is None:
            return None
        return self._pending + self.window_seconds

    def press(self, now: float, code: int = BTN_LEFT) -> List[SpotlightAction]:
        actions: List[SpotlightAction] = []
        if self._pending is not None:
            delta = now - self._pending
            if 0.0 <= delta <= self.window_seconds:
                self._pending = None
                return [SpotlightAction("pointer_double", now, code)]
            actions.append(SpotlightAction("pointer_single", now, self._pending_code))
            self._pending = None
        self._pending = now
        self._pending_code = code
        return actions

    def poll(self, now: float) -> List[SpotlightAction]:
        if self._pending is not None and now - self._pending >= self.window_seconds:
            code = self._pending_code
            self._pending = None
            return [SpotlightAction("pointer_single", now, code)]
        return []


@dataclass
class _Handle:
    info: DeviceInfo
    fd: int
    grabbed: bool
    buffer: bytes = b""
    node_key: Any = None


def _default_node_key(path: str) -> Any:
    """Return a live device-node key, or None when the path cannot be stat'ed."""
    try:
        st = os.stat(path)
        return (st.st_rdev, st.st_ino, st.st_ctime_ns)
    except OSError:
        return None


class SpotlightInput:
    """Event-driven Spotlight reader with grab, dedupe and reconnect."""

    def __init__(
        self,
        double_click_ms: int = DEFAULT_DOUBLE_CLICK_MS,
        grab: bool = True,
        dedupe_ms: int = DEFAULT_DEDUPE_MS,
        rescan_seconds: float = 1.0,
        discovery: Optional[Callable[[], Any]] = None,
        opener: Optional[Callable[[str], int]] = None,
        grabber: Optional[Callable[[int, bool], bool]] = None,
        clock: Callable[[], float] = time.monotonic,
        select_fn: Optional[Callable[..., Any]] = None,
        sysfs_root: Optional[str] = None,
        dev_root: Optional[str] = None,
        stat_fn: Optional[Callable[[str], Any]] = None,
        roles: Optional[Sequence[str]] = None,
        press_observer: Optional[Callable[[str, int, float], None]] = None,
        emit_actions: bool = True,
        lock_file: Optional[str] = None,
        ownership_label: str = "catflix",
        long_press_ms: int = 0,
        semantic_buttons: bool = False,
        require_lock: bool = True,
    ) -> None:
        self.semantic_buttons = bool(semantic_buttons)
        self.require_lock = bool(require_lock)
        self.long_press_seconds = (
            max(0.05, float(long_press_ms) / 1000.0)
            if long_press_ms and int(long_press_ms) > 0
            else (0.6 if self.semantic_buttons else 0.0)
        )
        self._deferred_buttons = bool(self.semantic_buttons or self.long_press_seconds > 0.0)
        self._press_started: Dict[Tuple[str, int], float] = {}
        self._press_long_fired: set[Tuple[str, int]] = set()
        self.double_click_ms = max(
            SPOTLIGHT_DOUBLE_CLICK_MIN_MS,
            min(SPOTLIGHT_DOUBLE_CLICK_MAX_MS, int(double_click_ms)),
        )
        self.grab = bool(grab)
        self.dedupe_seconds = max(0.05, min(1.0, float(dedupe_ms) / 1000.0))
        self.rescan_seconds = max(0.01, float(rescan_seconds))
        self._discovery = discovery or (
            lambda: discover_spotlight_devices(
                sysfs_input=sysfs_root or "/sys/class/input",
                dev_input=dev_root or "/dev/input",
            )
        )
        self._opener = opener or open_evdev
        self._grabber = grabber or grab_evdev
        self._clock = clock
        self._select = select_fn or select.select
        self._stat_fn = stat_fn or _default_node_key
        self._roles = frozenset(roles) if roles else frozenset(("buttons", "pointer"))
        self._press_observer = press_observer
        self._emit_actions = bool(emit_actions)
        self._ownership_path = lock_file or default_ownership_lock_file()
        self._ownership = SpotlightOwnershipLock(self._ownership_path, label=ownership_label)
        self._owns_spotlight = False
        self._ownership_info: Dict[str, Any] = {}
        self._ownership_error: Optional[str] = None

        self._lock = threading.Lock()
        self._handles: Dict[str, _Handle] = {}
        self._open_errors: Dict[str, str] = {}
        self._grab_errors: Dict[str, str] = {}
        self._discovered: List[DeviceInfo] = []
        self._ignored: List[DeviceInfo] = []
        self._excluded: List[DeviceInfo] = []
        self._discovery_error: Optional[str] = None
        self._last_direction: Dict[str, float] = {}
        self._selected_transport = "none"
        self._transports_available: List[str] = []
        self._connection_state = "not_started"
        self._was_disconnected = False
        self._ever_connected = False
        self._reconnect_count = 0
        self._last_disconnect: Optional[float] = None
        self._last_disconnect_reason: Optional[str] = None

        self._actions: "queue.Queue[SpotlightAction]" = queue.Queue()
        self._click = ClickDecoder(self.double_click_ms / 1000.0)
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._stop_r: Optional[int] = None
        self._stop_w: Optional[int] = None
        self._started = False
        self._last_scan = 0.0

    # -- lifecycle -----------------------------------------------------------

    def start(self) -> bool:
        with self._lock:
            if self._started:
                return True
        self._actions = queue.Queue()
        self._click = ClickDecoder(self.double_click_ms / 1000.0)
        self._press_started = {}
        self._press_long_fired = set()
        self._last_direction = {}
        self._open_errors = {}
        self._grab_errors = {}
        self._was_disconnected = False
        self._ever_connected = False
        self._reconnect_count = 0
        self._last_disconnect = None
        self._last_disconnect_reason = None
        self._connection_state = "scanning"
        self._selected_transport = "none"
        self._transports_available = []
        self._ownership_info = {}
        self._ownership_error = None
        self._stop_event.clear()
        try:
            self._stop_r, self._stop_w = os.pipe()
            os.set_blocking(self._stop_r, False)
            os.set_blocking(self._stop_w, False)
        except OSError:
            self._stop_r = self._stop_w = None
        self._scan_once()
        self._last_scan = self._clock()
        self._thread = threading.Thread(target=self._loop, name="catflix-spotlight", daemon=True)
        self._thread.start()
        with self._lock:
            self._started = True
        return True

    def stop(self) -> None:
        with self._lock:
            was_started = self._started
            self._started = False
        self._stop_event.set()
        if self._stop_w is not None:
            try:
                os.write(self._stop_w, b"x")
            except OSError:
                pass
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2.0)
        with self._lock:
            for path in list(self._handles):
                self._close_handle_locked(self._handles.pop(path))
            self._ownership.release()
            self._owns_spotlight = False
            self._ownership_info = {}
            self._thread = None
        for fd_name in ("_stop_r", "_stop_w"):
            fd = getattr(self, fd_name)
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    pass
                setattr(self, fd_name, None)
        if was_started:
            self._actions = queue.Queue()

    def _close_handle_locked(self, handle: Optional[_Handle]) -> None:
        if handle is None:
            return
        if handle.grabbed and self.grab:
            try:
                self._grabber(handle.fd, False)
            except OSError:
                pass
        try:
            os.close(handle.fd)
        except OSError:
            pass

    # -- discovery and reading ----------------------------------------------

    def _select_identity_transport_locked(self, result: DiscoveryResult) -> None:
        if result.transports_available:
            self._transports_available = list(result.transports_available)
        if result.transport in ("usb", "bluetooth"):
            self._selected_transport = result.transport
        elif not self._was_disconnected:
            self._selected_transport = "none"

    def _update_connection_state_locked(self) -> None:
        if not self._owns_spotlight:
            if self._ownership_error and "owned by another" in self._ownership_error:
                self._connection_state = "owned_by_other"
            else:
                self._connection_state = "ownership_unavailable"
            return
        if not self._discovered:
            if self._was_disconnected:
                self._connection_state = "reconnecting"
            elif self._ever_connected:
                self._connection_state = "disconnected"
            else:
                self._connection_state = "no_devices"
            return
        paths = {info.path for info in self._discovered}
        open_errors = [
            self._open_errors.get(info.path, "") for info in self._discovered if info.path in self._open_errors
        ]
        if all(path in self._handles for path in paths):
            if all(self._handles[path].grabbed for path in paths) or not self.grab:
                self._connection_state = "connected"
            else:
                self._connection_state = "connected_ungrabbed"
        elif any(path in self._handles for path in paths):
            self._connection_state = "reconnecting" if self._was_disconnected else "partial"
        elif any("permission" in error.lower() or "denied" in error.lower() for error in open_errors):
            self._connection_state = "permission_denied"
        elif self._was_disconnected:
            self._connection_state = "reconnecting"
        else:
            self._connection_state = "unavailable"

    def _try_acquire_ownership_locked(self) -> bool:
        if self._owns_spotlight:
            return True
        if not self.require_lock:
            # Passive read-only mode (for example while production QuickLaunch
            # owns the global lock and pointer grab).  Never grab devices and
            # never take or disturb the production ownership lock.
            self._owns_spotlight = True
            self._ownership_error = None
            self._ownership_info = {}
            return True
        if self._ownership.acquire():
            self._owns_spotlight = True
            self._ownership_error = None
            self._ownership_info = {}
            return True
        info = self._ownership.owner_info()
        self._ownership_info = info
        if info.get("held") and not info.get("owned_by_self"):
            pid = info.get("pid") if info.get("pid") is not None else "unknown"
            owner = info.get("cmdline") or info.get("label") or "another process"
            self._ownership_error = (
                "Spotlight input devices are owned by another MattFlix/controller instance "
                f"(pid {pid}: {owner}); only one instance can control the remote"
            )
        else:
            detail = self._ownership.error or f"lock file {self._ownership_path} is busy"
            self._ownership_error = f"could not acquire Spotlight ownership lock: {detail}"
        return False

    def _scan_once(self) -> None:
        try:
            raw = self._discovery()
            result = _normalize_discovery(raw)
        except Exception as exc:  # never let a broken sysfs/device stop MattFlix
            with self._lock:
                self._discovery_error = str(exc)
                self._connection_state = "discovery_error"
            return
        with self._lock:
            self._discovery_error = None
            self._discovered = list(result.devices)
            self._ignored = list(result.ignored)
            self._excluded = list(result.excluded_other_receiver)
            self._select_identity_transport_locked(result)
            wanted: Dict[str, DeviceInfo] = {}
            for info in self._discovered:
                if info.role not in self._roles or not info.path:
                    continue
                expected = _TRANSPORT_BY_PRODUCT.get(info.product)
                valid_identity = (
                    info.vendor == LOGITECH_VENDOR
                    and expected is not None
                    and info.bus == expected[1]
                    and (info.transport in (expected[0], "", "unknown"))
                )
                if not valid_identity or info.path in wanted:
                    if not valid_identity:
                        # Never open or grab a discovery entry whose
                        # bus/vendor/product/transport identity is not valid.
                        self._ignored.append(
                            replace(info, role="ignored", reason="vendor/product/bus validation failed")
                        )
                    # Duplicate discovery entry for the same node: never open
                    # or grab it twice.
                    continue
                wanted[info.path] = info
            # Only validated, de-duplicated interfaces participate in
            # connection state and opening/grab decisions.
            self._discovered = list(wanted.values())

            # One process owns the physical remote at a time.  A competing
            # instance must not keep the same devices open or read them.
            if not self._try_acquire_ownership_locked():
                for path in list(self._handles):
                    self._close_handle_locked(self._handles.pop(path))
                self._open_errors.clear()
                self._grab_errors.clear()
                self._update_connection_state_locked()
                return

            disconnect_reasons: List[str] = []
            for path in list(self._handles):
                handle = self._handles[path]
                info = wanted.get(path)
                reason = ""
                if info is None:
                    reason = f"{path} removed"
                elif handle.info.identity and info.identity and handle.info.identity != info.identity:
                    reason = f"{path} recreated with a new device identity"
                elif (
                    handle.info.role != info.role
                    or handle.info.transport != info.transport
                    or handle.info.product != info.product
                    or handle.info.bus != info.bus
                ):
                    reason = f"{path} replaced by a different interface"
                else:
                    try:
                        os.fstat(handle.fd)
                    except OSError:
                        reason = f"{path} stale file descriptor"
                    else:
                        current_key = self._stat_fn(path)
                        if current_key is None and handle.node_key is not None:
                            reason = f"{path} device node disappeared"
                        elif (
                            current_key is not None
                            and handle.node_key is not None
                            and current_key != handle.node_key
                        ):
                            reason = f"{path} recreated in place"
                        elif current_key is not None and handle.node_key is None:
                            handle.node_key = current_key
                if reason:
                    self._handles.pop(path, None)
                    self._close_handle_locked(handle)
                    disconnect_reasons.append(reason)
                    continue
                # Same identity: refresh metadata (name/caps may be re-read).
                handle.info = info

            # Enforce one active handle per role even if a custom discovery
            # returns duplicate interfaces.
            role_paths: Dict[str, str] = {}
            for path in sorted(self._handles):
                handle = self._handles[path]
                role = handle.info.role
                if role in role_paths:
                    self._handles.pop(path, None)
                    self._close_handle_locked(handle)
                    disconnect_reasons.append(f"{path} duplicate {role} ownership")
                else:
                    role_paths[role] = path

            opened_any = False
            for path in sorted(wanted):
                info = wanted[path]
                if path in self._handles:
                    continue
                if info.role in role_paths:
                    # Another interface already owns this role; never open two
                    # devices that could emit duplicate events.
                    self._ignored.append(
                        replace(info, role="ignored", reason="duplicate role already owned")
                    )
                    continue
                try:
                    fd = self._opener(path)
                except OSError as exc:
                    self._open_errors[path] = exc.strerror or str(exc)
                    continue
                grabbed = False
                if self.grab:
                    try:
                        grabbed = bool(self._grabber(fd, True))
                    except OSError:
                        grabbed = False
                    if not grabbed:
                        self._grab_errors[path] = "EVIOCGRAB failed"
                    else:
                        self._grab_errors.pop(path, None)
                else:
                    self._grab_errors.pop(path, None)
                self._open_errors.pop(path, None)
                node_key = self._stat_fn(path)
                self._handles[path] = _Handle(
                    info=info, fd=fd, grabbed=grabbed, buffer=b"", node_key=node_key
                )
                role_paths[info.role] = path
                opened_any = True
            for path in list(self._open_errors):
                if path not in wanted:
                    self._open_errors.pop(path, None)
            for path in list(self._grab_errors):
                if path not in wanted or path not in self._handles:
                    self._grab_errors.pop(path, None)

            if disconnect_reasons:
                self._last_disconnect = self._clock()
                self._last_disconnect_reason = "; ".join(disconnect_reasons)
                if opened_any:
                    self._reconnect_count += 1
                    self._was_disconnected = False
                else:
                    self._was_disconnected = True
            elif opened_any and self._was_disconnected:
                self._reconnect_count += 1
                self._was_disconnected = False
            if self._handles:
                self._ever_connected = True
            self._update_connection_state_locked()

    def _timeout(self, now: float) -> float:
        timeout = max(0.0, self.rescan_seconds - (now - self._last_scan))
        with self._lock:
            no_handles = not self._handles
            press_deadlines = [
                started + self.long_press_seconds - now
                for key, started in self._press_started.items()
                if key not in self._press_long_fired
            ] if self._deferred_buttons and self.long_press_seconds > 0 else []
        if no_handles:
            # Recover quickly after sleep/disconnect or initial absence.
            timeout = min(timeout, 0.25)
        deadline = self._click.deadline()
        if deadline is not None:
            timeout = min(timeout, max(0.0, deadline - now))
        for press_deadline in press_deadlines:
            timeout = min(timeout, max(0.0, press_deadline))
        return max(0.0, timeout)

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            now = self._clock()
            self._flush_click(now)
            self._flush_long_presses(now)
            timeout = self._timeout(now)
            with self._lock:
                fds = ([self._stop_r] if self._stop_r is not None else []) + [
                    handle.fd for handle in self._handles.values()
                ]
            try:
                readable, _, _ = self._select(fds, [], [], timeout)
            except (OSError, ValueError):
                # A stale/closed descriptor or interrupted select: force a
                # fresh identity/stat check on the next opportunity.
                readable = []
                with self._lock:
                    self._last_scan = now - self.rescan_seconds
            if self._stop_r is not None and self._stop_r in readable:
                try:
                    os.read(self._stop_r, 64)
                except OSError:
                    pass
                break
            now = self._clock()
            self._flush_click(now)
            self._flush_long_presses(now)
            for fd in readable:
                if fd == self._stop_r:
                    continue
                self._read_fd(fd, now)
            if now - self._last_scan >= self.rescan_seconds or not self._handles:
                self._last_scan = now
                self._scan_once()

    def _read_fd(self, fd: int, now: float) -> None:
        with self._lock:
            handle = next((h for h in self._handles.values() if h.fd == fd), None)
        if handle is None:
            return
        try:
            data = os.read(fd, 4096)
        except BlockingIOError:
            return
        except OSError as exc:
            if exc.errno in (errno.EAGAIN, errno.EWOULDBLOCK):
                return
            self._disconnect(fd, handle)
            return
        if not data:
            self._disconnect(fd, handle)
            return
        events, handle.buffer = parse_input_events(data, handle.buffer)
        role = handle.info.role
        for ev_type, code, value in events:
            if ev_type != EV_KEY:
                continue
            valid_button = (
                (role == "buttons" and code in (KEY_RIGHT, KEY_LEFT))
                or (role == "pointer" and code == BTN_LEFT)
            )
            if not valid_button:
                continue
            key = (role, code)
            if self._deferred_buttons:
                if value == 1:
                    if self._press_observer is not None:
                        try:
                            self._press_observer(role, code, now)
                        except Exception:
                            pass
                    if role == "buttons":
                        self._record_direction("right" if code == KEY_RIGHT else "left", now)
                    self._press_started[key] = now
                    self._press_long_fired.discard(key)
                elif value == 0:
                    started = self._press_started.pop(key, None)
                    if started is None:
                        continue
                    fired = key in self._press_long_fired
                    self._press_long_fired.discard(key)
                    if fired:
                        continue
                    is_long = bool(
                        self.long_press_seconds > 0
                        and (now - started) >= self.long_press_seconds - 1e-9
                    )
                    self._emit_button_action(role, code, now, is_long)
                # value == 2 (key repeat) is ignored for Spotlight buttons.
                continue
            if value != 1:
                # Legacy mode: releases, key repeats and non-key events are
                # ignored exactly as before.
                continue
            if self._press_observer is not None:
                try:
                    self._press_observer(role, code, now)
                except Exception:
                    pass
            if role == "buttons":
                # Physical Middle (KEY_RIGHT) is the legacy back action.
                # Physical Bottom (KEY_LEFT) is the legacy next action.
                if code == KEY_RIGHT:
                    self._record_direction("right", now)
                    self._emit(SpotlightAction("back", now, code))
                elif code == KEY_LEFT:
                    self._record_direction("left", now)
                    self._emit(SpotlightAction("next", now, code))
            elif role == "pointer" and code == BTN_LEFT:
                for action in self._click.press(now, code):
                    self._emit(action)

    def _disconnect(self, fd: int, handle: _Handle) -> None:
        with self._lock:
            current = self._handles.get(handle.info.path)
            if current is not None and current.fd == fd:
                self._handles.pop(handle.info.path, None)
                self._close_handle_locked(current)
                self._press_started = {}
                self._press_long_fired = set()
                self._was_disconnected = True
                self._last_disconnect = self._clock()
                self._last_disconnect_reason = f"{handle.info.path} disconnected"
                # Force an immediate re-discovery on the next loop.
                self._last_scan = self._clock() - self.rescan_seconds
                self._update_connection_state_locked()

    def _record_direction(self, direction: str, now: float) -> None:
        with self._lock:
            self._last_direction[direction] = now

    def _emit_button_action(self, role: str, code: int, now: float, is_long: bool) -> None:
        if role == "buttons" and code == KEY_RIGHT:
            base, legacy = "middle", "back"
        elif role == "buttons" and code == KEY_LEFT:
            base, legacy = "bottom", "next"
        elif role == "pointer" and code == BTN_LEFT:
            base, legacy = "top", "pointer_single"
        else:
            return
        if self.semantic_buttons:
            kind = f"{base}_long" if is_long else base
        else:
            kind = f"{legacy}_long" if is_long else legacy
        self._emit(SpotlightAction(kind, now, code))

    def _flush_long_presses(self, now: float) -> None:
        if not self._deferred_buttons or self.long_press_seconds <= 0:
            return
        fired_now: List[Tuple[str, int]] = []
        with self._lock:
            for key, started in list(self._press_started.items()):
                if key in self._press_long_fired:
                    continue
                if (now - started) >= self.long_press_seconds - 1e-9:
                    self._press_long_fired.add(key)
                    fired_now.append(key)
        for role, code in fired_now:
            self._emit_button_action(role, code, now, True)

    def _flush_click(self, now: float) -> None:
        for action in self._click.poll(now):
            self._emit(action)

    def _emit(self, action: SpotlightAction) -> None:
        if self._emit_actions:
            self._actions.put(action)

    # -- consumer API --------------------------------------------------------

    def drain_actions(self) -> List[SpotlightAction]:
        actions: List[SpotlightAction] = []
        while True:
            try:
                actions.append(self._actions.get_nowait())
            except queue.Empty:
                break
        return actions

    def pop_action(self, timeout: float = 0.0) -> Optional[SpotlightAction]:
        try:
            if timeout <= 0:
                return self._actions.get_nowait()
            return self._actions.get(timeout=float(timeout))
        except queue.Empty:
            return None

    def clear_actions(self) -> None:
        while self.pop_action(0.0) is not None:
            pass

    def suppress_terminal_arrow(self, direction: str) -> bool:
        """True if a terminal arrow is a duplicate of a Spotlight event.

        When the Spotlight button interface is successfully grabbed, it cannot
        generate terminal keys, so real keyboard Left/Right are never suppressed.
        """
        with self._lock:
            buttons = [h for h in self._handles.values() if h.info.role == "buttons"]
            if buttons and all(h.grabbed for h in buttons):
                return False
            last = self._last_direction.get(direction)
        if last is None:
            return False
        return 0.0 <= (self._clock() - last) <= self.dedupe_seconds

    def safety_error(self) -> Optional[str]:
        """Return why Spotlight cannot be isolated, or None when safe.

        Used by the VulnWatch controller, which must never forward Spotlight
        events to the remote TUI.  MattFlix playback can run in fallback mode
        without a grab (with terminal-arrow deduplication).
        """
        with self._lock:
            if not self._owns_spotlight:
                if self._discovered and self._ownership_error:
                    return self._ownership_error
                if self._discovered:
                    return "Spotlight ownership lock is not held"
            for info in self._discovered:
                handle = self._handles.get(info.path)
                if handle is None:
                    reason = self._open_errors.get(info.path) or self._grab_errors.get(info.path) or "not opened"
                    return f"{info.path} ({info.name}): {reason}"
                if self.grab and not handle.grabbed:
                    reason = self._grab_errors.get(info.path) or "EVIOCGRAB failed"
                    return f"{info.path} ({info.name}): {reason}"
            return None

    def discovered_devices(self) -> List[DeviceInfo]:
        with self._lock:
            return list(self._discovered)

    def ignored_devices(self) -> List[DeviceInfo]:
        with self._lock:
            return list(self._ignored)

    def excluded_devices(self) -> List[DeviceInfo]:
        with self._lock:
            return list(self._excluded)

    def active_handles(self) -> List[Tuple[DeviceInfo, bool]]:
        with self._lock:
            return [(handle.info, handle.grabbed) for handle in self._handles.values()]

    def open_errors(self) -> Dict[str, str]:
        with self._lock:
            return dict(self._open_errors)

    def connection_state(self) -> str:
        with self._lock:
            return self._connection_state

    def selected_transport(self) -> str:
        with self._lock:
            return self._selected_transport

    def reconnect_count(self) -> int:
        with self._lock:
            return self._reconnect_count

    def diagnostics_lines(self) -> List[str]:
        """Runtime transport/connection state for diagnostics and tests."""
        with self._lock:
            roles = ", ".join(
                f"{handle.info.role}:{handle.info.path}({handle.info.transport},{'grabbed' if handle.grabbed else 'ungrabbed'})"
                for handle in sorted(self._handles.values(), key=lambda h: h.info.path)
            ) or "none"
            lines = [
                f"  runtime_selected_transport={self._selected_transport}",
                f"  runtime_connection_state={self._connection_state}",
                f"  connection_state={self._connection_state}",
                f"  spotlight_ownership={'passive_read_only_no_lock' if self._owns_spotlight and not self.require_lock else ('owned_by_this_process' if self._owns_spotlight else 'not_owned')}",
                f"  ownership_lock={self._ownership_path}",
                f"  active_devices={roles}",
                f"  reconnects={self._reconnect_count}",
            ]
            if self._ownership_error:
                lines.append(f"  ownership_error={self._ownership_error}")
            if self._ownership_info.get("held") and not self._owns_spotlight:
                lines.append(
                    "  ownership_owner_pid="
                    f"{self._ownership_info.get('pid')} "
                    f"alive={'yes' if self._ownership_info.get('alive') else 'no'} "
                    f"cmd={self._ownership_info.get('cmdline') or self._ownership_info.get('label') or 'unknown'!r}"
                )
            if self._last_disconnect_reason:
                lines.append(f"  last_disconnect={self._last_disconnect_reason}")
            for path, error in sorted(self._open_errors.items()):
                lines.append(f"  open_error={path}: {error}")
            for path, error in sorted(self._grab_errors.items()):
                lines.append(f"  grab_error={path}: {error}")
            return lines


def spotlight_diagnostics_lines(
    sysfs_root: Optional[str] = None,
    dev_root: Optional[str] = None,
    double_click_ms: int = DEFAULT_DOUBLE_CLICK_MS,
    enabled: bool = True,
) -> List[str]:
    """Safe diagnostics for MattFlix --diagnostics and controller --diagnostics.

    Performs a read-only openability probe to verify unprivileged access.  It
    never grabs devices or changes permissions.
    """
    result = discover_spotlight_devices(
        sysfs_input=sysfs_root or "/sys/class/input",
        dev_input=dev_root or "/dev/input",
    )
    lines = [
        f"Spotlight input: enabled={'yes' if enabled else 'no'}, "
        f"receiver={LOGITECH_VENDOR}:{SPOTLIGHT_USB_PRODUCT}, "
        f"bluetooth={LOGITECH_VENDOR}:{SPOTLIGHT_BLUETOOTH_PRODUCT}, "
        f"transport_preference=bluetooth>usb, "
        f"excluded_receiver={LOGITECH_VENDOR}:{OTHER_RECEIVER_PRODUCT}, "
        f"double_click={double_click_ms}ms"
    ]
    ownership = probe_spotlight_ownership()
    lines.append(_ownership_status_line())
    owner_held_by_other = bool(ownership.get("held")) and ownership.get("pid") != os.getpid()
    available = result.transports_available or []
    if "bluetooth" in available and "usb" in available:
        policy = "bluetooth preferred over usb"
    elif "bluetooth" in available:
        policy = "bluetooth (usb fallback available when Bluetooth is absent)"
    elif "usb" in available:
        policy = "usb fallback (no Bluetooth Spotlight found)"
    else:
        policy = "none"
    selection = ", ".join(f"{info.role}={info.path}" for info in result.devices) or "none"
    readable_by_path: Dict[str, bool] = {}
    openable_by_path: Dict[str, bool] = {}
    open_errors: Dict[str, str] = {}
    for info in result.devices:
        readable = os.access(info.path, os.R_OK)
        readable_by_path[info.path] = readable
        openable = False
        if readable:
            try:
                probe_fd = open_evdev(info.path)
            except OSError as exc:
                open_errors[info.path] = exc.strerror or str(exc)
            else:
                openable = True
                try:
                    os.close(probe_fd)
                except OSError:
                    pass
        openable_by_path[info.path] = openable
    if not result.devices:
        connection_state = "no_devices"
    elif owner_held_by_other:
        connection_state = "owned_by_other"
    elif any(not readable_by_path.get(info.path, False) for info in result.devices):
        connection_state = "permission_denied"
    elif any(not openable_by_path.get(info.path, False) for info in result.devices):
        connection_state = "open_failed"
    else:
        connection_state = "available"
    lines.extend(
        [
            f"  available_transports={','.join(available) or 'none'}",
            f"  selected_transport={result.transport}",
            f"  selection_policy={policy}",
            f"  device_selection={selection}",
            f"  connection_state={connection_state} (discovery probe; no device grabbed)",
        ]
    )
    if result.devices:
        for info in result.devices:
            readable = readable_by_path.get(info.path, False)
            openable = openable_by_path.get(info.path, False)
            identity = info.identity or "unknown"
            lines.append(
                f"  selected role={info.role} path={info.path} name={info.name!r} "
                f"vendor={info.vendor} product={info.product} bus={info.bus or 'unknown'} "
                f"transport={info.transport} caps={info.capability_text()} "
                f"readable={'yes' if readable else 'no'} "
                f"writable={'yes' if os.access(info.path, os.W_OK) else 'no'} "
                f"openable={'yes' if openable else 'no'} "
                f"identity={identity} "
                f"device={_ROLE_LABELS.get(info.role, info.role)}"
            )
            if info.path in open_errors:
                lines.append(f"    open_error={open_errors[info.path]}")
    else:
        lines.append("  no 046d:c53e USB or 046d:b503 Bluetooth Spotlight buttons/pointer interfaces found")
    if result.ignored:
        lines.append(
            "  ignored Spotlight interfaces: "
            + ", ".join(
                f"{item.path}({item.name}; {item.vendor}:{item.product}; {item.reason or 'not selected'})"
                for item in result.ignored
            )
        )
    if result.excluded_other_receiver:
        lines.append(
            "  excluded other Logitech interfaces, including 046d:c534 receiver devices (never opened): "
            + ", ".join(
                f"{item.path}({item.name}; {item.vendor}:{item.product})"
                for item in result.excluded_other_receiver
            )
        )
    if any(not readable_by_path.get(info.path, False) for info in result.devices):
        lines.append("  permission hint: do not install udev rules without approval; see README")
    return lines

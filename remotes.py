"""Unified remote profiles for Logitech Spotlight, G60S Pro, Cardputer and keyboards.

The manager stores only owner configuration in a private JSON file (0600):
device identities captured by the owner, enabled profiles and optional button
assignments.  It never reads media, history or credentials and it never guesses
vendor/product identifiers for the G60S Pro or the M5Stack Cardputer ADV.
Unknown input devices are reported as generic HID candidates until the owner
binds them with the Settings > Remotes wizard or the evtest procedure.
"""

from __future__ import annotations

import dataclasses
import curses
import json
import os
import re
import time
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import spotlight

REMOTE_ACTIONS: Tuple[str, ...] = (
    "up",
    "down",
    "left",
    "right",
    "select",
    "back",
    "home",
    "guide",
    "last_channel",
    "play_pause",
    "channel_up",
    "channel_down",
    "volume_up",
    "volume_down",
    "mute",
    "rewind",
    "fast_forward",
    "start_over",
    "go_live",
    "subtitles",
    "exit",
)
DIGIT_ACTIONS: Tuple[str, ...] = tuple(f"digit_{digit}" for digit in range(10))
VALID_ACTIONS: Tuple[str, ...] = REMOTE_ACTIONS + DIGIT_ACTIONS
ACTION_LABELS: Dict[str, str] = {
    "up": "Up",
    "down": "Down",
    "left": "Left",
    "right": "Right",
    "select": "Select",
    "back": "Back",
    "home": "Home",
    "guide": "Guide",
    "last_channel": "Last channel",
    "play_pause": "Play / pause",
    "channel_up": "Channel up",
    "channel_down": "Channel down",
    "volume_up": "Volume up",
    "volume_down": "Volume down",
    "mute": "Mute",
    "rewind": "Rewind",
    "fast_forward": "Fast-forward",
    "start_over": "Start over",
    "go_live": "Go live",
    "subtitles": "Subtitles",
    "exit": "Exit to MattFlix",
    **{f"digit_{digit}": f"Digit {digit}" for digit in range(10)},
}

# Cardputer protocol v1.  F1, F6 and F7 are unused by the existing keyboard
# shortcuts; all other protocol actions reuse existing non-conflicting keys.
# The audit and HID usage table live in REMOTE-CALIBRATION.md.
PROTOCOL_BUTTONS: Tuple[Tuple[str, str, str], ...] = (
    ("KEY_UP", "up", "Up"),
    ("KEY_DOWN", "down", "Down"),
    ("KEY_LEFT", "left", "Left"),
    ("KEY_RIGHT", "right", "Right"),
    ("ENTER", "select", "Select"),
    ("ESC", "back", "Back"),
    ("KEY_G", "home", "Home (G)"),
    ("KEY_F1", "guide", "Guide (F1; new non-conflicting alias)"),
    ("KEY_Z", "last_channel", "Last channel (Z)"),
    ("SPACE", "play_pause", "Play / pause (Space)"),
    ("KEY_F6", "channel_up", "Channel up (F6; new non-conflicting alias)"),
    ("KEY_F7", "channel_down", "Channel down (F7; new non-conflicting alias)"),
    ("KEY_F2", "volume_down", "Volume down (F2; native playback)"),
    ("KEY_F3", "volume_up", "Volume up (F3; native playback)"),
    ("KEY_F4", "mute", "Mute (F4; native playback)"),
    ("KEY_F5", "subtitles", "Subtitles (F5; native playback)"),
    ("KEY_F8", "rewind", "Rewind (F8; native playback)"),
    ("KEY_F9", "fast_forward", "Fast-forward (F9; native playback)"),
    ("KEY_F10", "start_over", "Start over (F10; virtual TV)"),
    ("KEY_F11", "go_live", "Go live (F11; virtual TV)"),
    ("KEY_F12", "exit", "Exit back to MattFlix (F12; native playback)"),
)
PROTOCOL_DIGITS: Tuple[Tuple[str, str, str], ...] = tuple(
    (f"DIGIT_{digit}", f"digit_{digit}", f"Digit {digit}") for digit in range(10)
)
# Only new F-key aliases are handled by the protocol layer.  Existing keys
# keep their historical direct handling, so Spotlight and keyboard behavior do
# not change.
PROTOCOL_KEY_ACTIONS: Dict[str, str] = {
    "KEY_F1": "guide",
    "KEY_F6": "channel_up",
    "KEY_F7": "channel_down",
    "KEY_F2": "volume_down",
    "KEY_F3": "volume_up",
    "KEY_F4": "mute",
    "KEY_F5": "subtitles",
    "KEY_F8": "rewind",
    "KEY_F9": "fast_forward",
    "KEY_F10": "start_over",
    "KEY_F11": "go_live",
    "KEY_F12": "exit",
}
CARDPUTER_PROTOCOL_VERSION = "mattflix-remote-v1"
CARDPUTER_FIRMWARE_URL = "https://github.com/Mattjhagen/MattFlix-Remote"

DEFAULT_DEDUPE_MS = 100
MIN_DEDUPE_MS = 0
MAX_DEDUPE_MS = 1000
DEFAULT_OWNERSHIP_LABEL = "mattflix-remotes"

_SPECIAL_KEY_NAMES: Dict[int, str] = {
    27: "ESC",
    10: "ENTER",
    13: "ENTER",
    9: "TAB",
    8: "BACKSPACE",
    127: "BACKSPACE",
    32: "SPACE",
    curses.KEY_UP: "KEY_UP",
    curses.KEY_DOWN: "KEY_DOWN",
    curses.KEY_LEFT: "KEY_LEFT",
    curses.KEY_RIGHT: "KEY_RIGHT",
    curses.KEY_ENTER: "ENTER",
    curses.KEY_BACKSPACE: "BACKSPACE",
    curses.KEY_HOME: "KEY_HOME",
    curses.KEY_END: "KEY_END",
    curses.KEY_PPAGE: "KEY_PPAGE",
    curses.KEY_NPAGE: "KEY_NPAGE",
    curses.KEY_PPAGE: "KEY_PPAGE",
    curses.KEY_DC: "KEY_DELETE",
    **{getattr(curses, f"KEY_F{n}", -1000 - n): f"KEY_F{n}" for n in range(1, 13)},
}
_KEY_NAME_RE = re.compile(r"^[A-Z0-9_]{1,40}$")
_IDENTITY_FIELDS = ("identity", "vendor", "product", "uniq")


def default_remotes_path() -> str:
    override = os.environ.get("MATTFLIX_REMOTES_CONFIG") or os.environ.get("CATFLIX_REMOTES_CONFIG")
    if override:
        return os.path.abspath(os.path.expanduser(override))
    return os.path.join(os.path.expanduser("~"), ".config", "catflix", "remotes.json")


def default_dedupe_ms() -> int:
    raw = os.environ.get("MATTFLIX_REMOTE_DEDUPE_MS") or os.environ.get("CATFLIX_REMOTE_DEDUPE_MS") or ""
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return DEFAULT_DEDUPE_MS
    return max(MIN_DEDUPE_MS, min(MAX_DEDUPE_MS, value))


def key_name_for(key: int) -> str:
    """Stable human-readable name for a terminal key or keypad code."""
    if isinstance(key, bool) or not isinstance(key, int):
        return ""
    special = _SPECIAL_KEY_NAMES.get(key)
    if special:
        return special
    if 33 <= key <= 126:
        char = chr(key)
        if char.isalpha():
            return "KEY_" + char.upper()
        if char.isdigit():
            return "DIGIT_" + char
        punct = {
            "/": "SLASH", ".": "DOT", ",": "COMMA", "-": "MINUS", "+": "PLUS",
            "=": "EQUALS", "_": "UNDERSCORE", "?": "QUESTION", ":": "COLON",
            ";": "SEMICOLON", "!": "BANG", "@": "AT", "#": "HASH", "$": "DOLLAR",
            "%": "PERCENT", "&": "AMP", "*": "STAR", "(": "LPAREN", ")": "RPAREN",
        }
        return punct.get(char, f"CHAR_{key}")
    return f"KEY_{key}"


def key_name_from_sysfs_code(code: int) -> str:
    """Map a Linux evdev KEY_* code to the protocol name used by profiles."""
    names = {
        105: "KEY_LEFT",
        106: "KEY_RIGHT",
        103: "KEY_UP",
        108: "KEY_DOWN",
        28: "ENTER",
        96: "ENTER",
        1: "ESC",
        42: "BACKSPACE",
        14: "BACKSPACE",
        57: "SPACE",
        11: "DIGIT_0",
        2: "DIGIT_1",
        3: "DIGIT_2",
        4: "DIGIT_3",
        5: "DIGIT_4",
        6: "DIGIT_5",
        7: "DIGIT_6",
        8: "DIGIT_7",
        9: "DIGIT_8",
        10: "DIGIT_9",
        59: "KEY_F1",
        60: "KEY_F2",
        61: "KEY_F3",
        62: "KEY_F4",
        63: "KEY_F5",
        64: "KEY_F6",
        65: "KEY_F7",
        66: "KEY_F8",
        67: "KEY_F9",
        68: "KEY_F10",
        87: "KEY_F11",
        88: "KEY_F12",
        30: "KEY_A",
        48: "KEY_B",
        46: "KEY_C",
        32: "KEY_D",
        18: "KEY_E",
        33: "KEY_F",
        34: "KEY_G",
        35: "KEY_H",
        23: "KEY_I",
        36: "KEY_J",
        37: "KEY_K",
        38: "KEY_L",
        50: "KEY_M",
        49: "KEY_N",
        24: "KEY_O",
        25: "KEY_P",
        16: "KEY_Q",
        19: "KEY_R",
        31: "KEY_S",
        20: "KEY_T",
        22: "KEY_U",
        47: "KEY_V",
        17: "KEY_W",
        45: "KEY_X",
        21: "KEY_Y",
        44: "KEY_Z",
    }
    return names.get(int(code), f"KEY_{int(code)}")


def sanitize_action(action: Any) -> str:
    text = str(action or "").strip().lower()
    return text if text in VALID_ACTIONS else ""


def sanitize_button_name(name: Any) -> str:
    text = str(name or "").strip().upper().replace(" ", "_").replace("-", "_")
    return text if _KEY_NAME_RE.match(text) else ""


@dataclasses.dataclass
class RemoteProfile:
    profile_id: str
    name: str
    kind: str  # spotlight | g60s_pro | cardputer | keyboard | keypad
    transport: str  # builtin | auto | bluetooth | usb | 2.4ghz
    enabled: bool = True
    paired: bool = False
    calibrated: bool = False
    identity: str = ""
    vendor: str = ""
    product: str = ""
    uniq: str = ""
    bindings: Dict[str, str] = dataclasses.field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        data = dataclasses.asdict(self)
        data["bindings"] = dict(sorted(self.bindings.items()))
        return data

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any], fallback: "RemoteProfile") -> "RemoteProfile":
        def _text(name: str, limit: int = 120) -> str:
            return str(raw.get(name) or "").strip()[:limit]

        identity = _text("identity", 240) or fallback.identity
        vendor = _text("vendor", 16).lower() or fallback.vendor
        product = _text("product", 16).lower() or fallback.product
        uniq = _text("uniq", 80) or fallback.uniq
        bindings: Dict[str, str] = dict(fallback.bindings)
        raw_bindings = raw.get("bindings")
        if isinstance(raw_bindings, Mapping):
            for raw_key, raw_action in raw_bindings.items():
                key_name = sanitize_button_name(raw_key)
                action = sanitize_action(raw_action)
                if key_name and action:
                    bindings[key_name] = action
        return cls(
            profile_id=fallback.profile_id,
            name=fallback.name,
            kind=fallback.kind,
            transport=fallback.transport,
            enabled=bool(raw.get("enabled", fallback.enabled)),
            paired=bool(raw.get("paired", fallback.paired)),
            calibrated=bool(raw.get("calibrated", fallback.calibrated)),
            identity=identity,
            vendor=vendor,
            product=product,
            uniq=uniq,
            bindings=bindings,
        )


def default_profiles() -> List[RemoteProfile]:
    """Return fresh default profiles.  No guessed G60S/Cardputer hardware IDs."""
    return [
        RemoteProfile(
            profile_id="keyboard",
            name="Standard keyboard",
            kind="keyboard",
            transport="builtin",
            enabled=True,
            paired=True,
            calibrated=True,
            bindings={},
        ),
        RemoteProfile(
            profile_id="keypad",
            name="Numeric keypad",
            kind="keypad",
            transport="builtin",
            enabled=True,
            paired=True,
            calibrated=True,
            bindings={},
        ),
        RemoteProfile(
            profile_id="spotlight",
            name="Logitech Spotlight",
            kind="spotlight",
            transport="auto",
            enabled=True,
            paired=True,
            calibrated=True,
            bindings={},  # empty means preserve the verified contextual behavior
        ),
        RemoteProfile(
            profile_id="g60s_pro",
            name="G60S Pro air mouse",
            kind="g60s_pro",
            transport="auto",
            enabled=True,
            paired=False,
            calibrated=False,
            bindings={},
        ),
        RemoteProfile(
            profile_id="cardputer",
            name="MattFlix Remote (Cardputer ADV)",
            kind="cardputer",
            transport="auto",
            enabled=True,
            paired=False,
            calibrated=False,
            bindings={},
        ),
    ]


def _default_profile_map() -> Dict[str, RemoteProfile]:
    return {profile.profile_id: profile for profile in default_profiles()}


@dataclasses.dataclass(frozen=True)
class RemoteDevice:
    device_id: str
    name: str
    kind: str
    transport: str
    vendor: str = ""
    product: str = ""
    uniq: str = ""
    phys: str = ""
    path: str = ""
    identity: str = ""
    capabilities: str = ""
    calibrated: bool = True
    reason: str = ""


@dataclasses.dataclass
class RemoteTranslation:
    action: Optional[str] = None
    suppressed: bool = False
    source_profile: str = ""
    key_name: str = ""


def _read_text(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read().strip()
    except OSError:
        return ""


def _transport_from_bus(bus: str) -> str:
    value = str(bus or "").strip().lower()
    if value == spotlight.BUS_USB:
        return "usb"
    if value == spotlight.BUS_BLUETOOTH:
        return "bluetooth"
    return f"bus:{value}" if value else "unknown"


def _generic_identity(device_dir: str, transport: str, vendor: str, product: str, uniq: str) -> str:
    clean_uniq = str(uniq or "").strip()
    if clean_uniq and clean_uniq.lower() not in ("00-00-00-00", "00:00:00:00:00:00"):
        return f"{transport}:{vendor}:{product}:{clean_uniq}"
    core = os.path.dirname(os.path.realpath(device_dir))
    return f"{transport}:{vendor}:{product}:{core}"


def discover_generic_inputs(
    sysfs_input: str = "/sys/class/input",
    dev_input: str = "/dev/input",
) -> List[RemoteDevice]:
    """List input devices from sysfs without opening or grabbing them.

    Spotlight devices with their verified IDs are classified as Spotlight.
    Every other keyboard-like device is an unclassified HID candidate: no
    vendor/product is assumed for the G60S Pro or Cardputer.
    """
    try:
        names = os.listdir(sysfs_input)
    except OSError:
        return []

    def sort_key(node: str) -> Tuple[int, str]:
        suffix = node[5:]
        return (int(suffix), node) if suffix.isdigit() else (10**9, node)

    result: List[RemoteDevice] = []
    for node in sorted((name for name in names if name.startswith("event")), key=sort_key):
        device_dir = os.path.join(sysfs_input, node, "device")
        vendor = _read_text(os.path.join(device_dir, "id", "vendor")).lower()
        product = _read_text(os.path.join(device_dir, "id", "product")).lower()
        bus = _read_text(os.path.join(device_dir, "id", "bustype")).lower()
        name = _read_text(os.path.join(device_dir, "name")) or node
        uniq = _read_text(os.path.join(device_dir, "uniq"))
        phys = _read_text(os.path.join(device_dir, "phys"))
        event_types = spotlight.parse_bitmap_words(
            _read_text(os.path.join(device_dir, "capabilities", "ev"))
        )
        key_codes = spotlight.parse_bitmap_words(
            _read_text(os.path.join(device_dir, "capabilities", "key"))
        )
        if spotlight.EV_KEY not in event_types or not key_codes:
            continue
        transport = _transport_from_bus(bus)
        identity = _generic_identity(device_dir, transport, vendor, product, uniq)
        is_spotlight = vendor == spotlight.LOGITECH_VENDOR and product in spotlight.SPOTLIGHT_PRODUCTS
        path = os.path.join(dev_input, node)
        capable = "EV_KEY"
        if spotlight.EV_REL in event_types:
            capable += ",EV_REL"
        result.append(
            RemoteDevice(
                device_id=identity,
                name=name,
                kind="spotlight" if is_spotlight else "hid_candidate",
                transport=transport,
                vendor=vendor,
                product=product,
                uniq=uniq,
                phys=phys,
                path=path,
                identity=identity,
                capabilities=capable,
                calibrated=is_spotlight,
                reason=(
                    "verified Spotlight transport"
                    if is_spotlight
                    else "unclassified HID device; bind it in Settings > Remotes if this is your remote"
                ),
            )
        )
    return result


class RemoteManager:
    """Persistent profiles, key translation, dedupe and connection status."""

    def __init__(
        self,
        path: Optional[str] = None,
        *,
        sysfs_input: str = "/sys/class/input",
        dev_input: str = "/dev/input",
        clock: Any = time.monotonic,
        dedupe_ms: Optional[int] = None,
    ) -> None:
        self.path = os.path.abspath(path or default_remotes_path())
        self.sysfs_input = sysfs_input
        self.dev_input = dev_input
        self.clock = clock
        self.dedupe_ms = max(
            MIN_DEDUPE_MS,
            min(MAX_DEDUPE_MS, int(default_dedupe_ms() if dedupe_ms is None else dedupe_ms)),
        )
        self.profiles: Dict[str, RemoteProfile] = _default_profile_map()
        self._profile_order: List[str] = [profile.profile_id for profile in default_profiles()]
        self._status: Dict[str, Dict[str, Any]] = {}
        self._last_event: Optional[Tuple[str, float]] = None
        self._recent_events: List[Dict[str, Any]] = []
        self.load()

    # -- persistence ---------------------------------------------------------
    def load(self) -> bool:
        defaults = _default_profile_map()
        profiles = {key: dataclasses.replace(value, bindings=dict(value.bindings)) for key, value in defaults.items()}
        try:
            with open(self.path, "r", encoding="utf-8") as handle:
                raw = json.load(handle)
        except (OSError, ValueError, TypeError):
            self.profiles = profiles
            return False
        if not isinstance(raw, Mapping):
            self.profiles = profiles
            return False
        try:
            self.dedupe_ms = max(
                MIN_DEDUPE_MS,
                min(MAX_DEDUPE_MS, int(raw.get("dedupe_ms", self.dedupe_ms))),
            )
        except (TypeError, ValueError):
            pass
        raw_profiles = raw.get("profiles")
        if isinstance(raw_profiles, Sequence) and not isinstance(raw_profiles, (str, bytes)):
            by_id = {
                str(item.get("profile_id") or ""): item
                for item in raw_profiles
                if isinstance(item, Mapping)
            }
            for profile_id, fallback in defaults.items():
                item = by_id.get(profile_id)
                if isinstance(item, Mapping):
                    profiles[profile_id] = RemoteProfile.from_dict(item, fallback)
        self.profiles = profiles
        return True

    def save(self) -> bool:
        payload = {
            "version": 1,
            "dedupe_ms": int(self.dedupe_ms),
            "profiles": [self.profiles[pid].to_dict() for pid in self._profile_order if pid in self.profiles],
        }
        try:
            parent = os.path.dirname(self.path)
            if parent:
                os.makedirs(parent, mode=0o700, exist_ok=True)
            tmp = f"{self.path}.tmp.{os.getpid()}"
            with open(tmp, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, indent=2, sort_keys=True)
                handle.write("\n")
            try:
                os.chmod(tmp, 0o600)
            except OSError:
                pass
            os.replace(tmp, self.path)
            return True
        except OSError:
            return False

    # -- profile operations --------------------------------------------------
    def profile(self, profile_id: str) -> Optional[RemoteProfile]:
        return self.profiles.get(str(profile_id or ""))

    def list_profiles(self) -> List[RemoteProfile]:
        return [self.profiles[pid] for pid in self._profile_order if pid in self.profiles]

    def set_enabled(self, profile_id: str, enabled: bool) -> bool:
        profile = self.profile(profile_id)
        if profile is None:
            return False
        profile.enabled = bool(enabled)
        self.save()
        return True

    def toggle_enabled(self, profile_id: str) -> bool:
        profile = self.profile(profile_id)
        if profile is None:
            return False
        profile.enabled = not bool(profile.enabled)
        self.save()
        return True

    def assign_button(self, profile_id: str, button: Any, action: Any) -> bool:
        """Assign one key name (or curses key code) to a canonical action."""
        profile = self.profile(profile_id)
        if profile is None:
            return False
        key_name = key_name_for(button) if isinstance(button, int) else sanitize_button_name(button)
        clean_action = sanitize_action(action)
        if not key_name or not clean_action:
            return False
        profile.bindings[key_name] = clean_action
        profile.calibrated = True
        self.save()
        return True

    def remove_binding(self, profile_id: str, button: Any) -> bool:
        profile = self.profile(profile_id)
        if profile is None:
            return False
        key_name = key_name_for(button) if isinstance(button, int) else sanitize_button_name(button)
        if key_name not in profile.bindings:
            return False
        del profile.bindings[key_name]
        self.save()
        return True

    def restore_profile_defaults(self, profile_id: str) -> bool:
        defaults = _default_profile_map()
        fallback = defaults.get(str(profile_id or ""))
        if fallback is None:
            return False
        self.profiles[profile_id] = fallback
        self._status.pop(profile_id, None)
        self.save()
        return True

    def restore_all_defaults(self) -> bool:
        self.profiles = _default_profile_map()
        self._profile_order = [profile.profile_id for profile in default_profiles()]
        self._status.clear()
        self._last_event = None
        self._recent_events.clear()
        self.dedupe_ms = default_dedupe_ms()
        self.save()
        return True

    def bind_identity(self, profile_id: str, device: RemoteDevice) -> bool:
        """Bind an owner-selected discovered device to a non-Spotlight profile."""
        profile = self.profile(profile_id)
        if profile is None or profile.kind not in ("g60s_pro", "cardputer"):
            return False
        if not device.identity:
            return False
        profile.identity = str(device.identity)[:240]
        profile.vendor = str(device.vendor or "").lower()[:16]
        profile.product = str(device.product or "").lower()[:16]
        profile.uniq = str(device.uniq or "")[:80]
        profile.paired = True
        profile.calibrated = True
        self._status.pop(profile_id, None)
        self.save()
        return True

    def reset_identity(self, profile_id: str) -> bool:
        profile = self.profile(profile_id)
        if profile is None or profile.kind not in ("g60s_pro", "cardputer"):
            return False
        profile.identity = ""
        profile.vendor = ""
        profile.product = ""
        profile.uniq = ""
        profile.paired = False
        profile.calibrated = False
        self._status.pop(profile_id, None)
        self.save()
        return True

    def active_bindings(self) -> List[Tuple[str, str, str]]:
        """Return (profile_id, key_name, action) in profile priority order."""
        rows: List[Tuple[str, str, str]] = []
        for profile in self.list_profiles():
            if not profile.enabled:
                continue
            for key_name, action in sorted(profile.bindings.items()):
                if action in VALID_ACTIONS and key_name:
                    rows.append((profile.profile_id, key_name, action))
        return rows

    def binding_conflicts(self) -> List[Dict[str, str]]:
        seen: Dict[str, Tuple[str, str]] = {}
        conflicts: List[Dict[str, str]] = []
        for profile_id, key_name, action in self.active_bindings():
            previous = seen.get(key_name)
            if previous and previous[1] != action:
                conflicts.append(
                    {
                        "key": key_name,
                        "action": action,
                        "existing_action": previous[1],
                        "profile": profile_id,
                        "existing_profile": previous[0],
                    }
                )
            elif previous is None:
                seen[key_name] = (profile_id, action)
        return conflicts

    # -- discovery and status ------------------------------------------------
    def discover_devices(self) -> List[RemoteDevice]:
        """Read-only discovery of built-in, Spotlight and generic HID devices."""
        devices: List[RemoteDevice] = [
            RemoteDevice(
                device_id="builtin:keyboard",
                name="Standard keyboard",
                kind="keyboard",
                transport="builtin",
                identity="builtin:keyboard",
                capabilities="terminal input",
                calibrated=True,
                reason="Built-in terminal input",
            ),
            RemoteDevice(
                device_id="builtin:keypad",
                name="Numeric keypad",
                kind="keypad",
                transport="builtin",
                identity="builtin:keypad",
                capabilities="terminal input + keypad escape decoder",
                calibrated=True,
                reason="Built-in terminal input (Num Lock safe)",
            ),
        ]
        generic = discover_generic_inputs(self.sysfs_input, self.dev_input)
        seen_identities = {item.identity for item in devices}
        for item in generic:
            if item.kind == "spotlight":
                continue  # reported with the verified Spotlight transport policy below
            if item.identity in seen_identities:
                continue
            seen_identities.add(item.identity)
            devices.append(item)
        spot = spotlight.discover_spotlight_devices(self.sysfs_input, self.dev_input)
        for info in spot.devices:
            identity = info.identity or info.path
            devices.append(
                RemoteDevice(
                    device_id=f"spotlight:{identity}",
                    name=info.name or "Logitech Spotlight",
                    kind="spotlight",
                    transport=info.transport,
                    vendor=info.vendor,
                    product=info.product,
                    uniq=info.uniq,
                    phys=info.phys,
                    path=info.path,
                    identity=identity,
                    capabilities=info.capability_text(),
                    calibrated=True,
                    reason=f"verified Spotlight {info.role} interface",
                )
            )
        return devices

    def refresh_status(
        self,
        devices: Optional[Sequence[RemoteDevice]] = None,
        *,
        now: Optional[float] = None,
    ) -> Dict[str, Dict[str, Any]]:
        """Refresh connection/reconnection status for every profile.

        ``devices`` can be injected by tests or the discovery wizard.  Built-in
        profiles are always connected through the terminal.  Spotlight is
        connected when verified Spotlight interfaces are present.  G60S Pro
        and Cardputer profiles become connected only after the owner binds an
        identity observed in discovery; replicas trigger a reconnect count.
        """
        timestamp = float(self.clock() if now is None else now)
        discovered = list(self.discover_devices() if devices is None else devices)
        generic = [item for item in discovered if item.kind != "spotlight"]
        spotlight_devices = [item for item in discovered if item.kind == "spotlight"]
        current: Dict[str, Dict[str, Any]] = {}
        for profile in self.list_profiles():
            previous = self._status.get(profile.profile_id, {})
            ever_connected = bool(previous.get("ever_connected", False))
            reconnects = int(previous.get("reconnects", 0) or 0)
            last_seen = previous.get("last_seen")
            connected = False
            state = "disconnected"
            reason = ""
            if not profile.enabled:
                state = "disabled"
                reason = "Profile disabled in Settings > Remotes"
            elif profile.transport == "builtin":
                connected = True
                state = "connected"
                reason = "Built-in terminal input"
            elif profile.kind == "spotlight":
                if spotlight_devices:
                    connected = True
                    state = "connected"
                    reason = ", ".join(sorted({item.transport for item in spotlight_devices}))
                elif ever_connected:
                    state = "reconnecting"
                    reason = "Spotlight interfaces not present; waiting for reconnect"
                else:
                    state = "disconnected"
                    reason = "No verified Spotlight interface found"
            else:
                matches = [
                    item for item in generic
                    if profile.identity and item.identity == profile.identity
                ]
                if matches:
                    connected = True
                    state = "connected"
                    reason = matches[0].name or matches[0].path
                elif not profile.identity:
                    state = "not_bound"
                    reason = "Run Discover and bind the owner-captured device identity"
                elif ever_connected:
                    state = "reconnecting"
                    reason = "Bound device not present; waiting for reconnect"
                else:
                    state = "disconnected"
                    reason = "Bound device not present"
            if connected:
                if ever_connected and not bool(previous.get("connected", False)) and previous.get("has_disconnected"):
                    reconnects += 1
                last_seen = timestamp
                ever_connected = True
                has_disconnected = False
            else:
                has_disconnected = bool(ever_connected)
            status = {
                "profile_id": profile.profile_id,
                "name": profile.name,
                "kind": profile.kind,
                "enabled": bool(profile.enabled),
                "connected": connected,
                "state": state,
                "reason": reason,
                "reconnects": reconnects,
                "ever_connected": ever_connected,
                "has_disconnected": has_disconnected,
                "last_seen": last_seen,
            }
            self._status[profile.profile_id] = status
            current[profile.profile_id] = dict(status)
        return current

    def status(self, profile_id: Optional[str] = None) -> Any:
        if profile_id is not None:
            return dict(self._status.get(str(profile_id), {}))
        if not self._status:
            return {}
        return {pid: dict(row) for pid, row in self._status.items()}

    def status_text(self, profile_id: str) -> str:
        status = self._status.get(str(profile_id))
        if not status:
            self.refresh_status()
            status = self._status.get(str(profile_id), {})
        state = str(status.get("state") or "unknown")
        reconnects = int(status.get("reconnects", 0) or 0)
        labels = {
            "connected": "CONNECTED",
            "reconnecting": "RECONNECTING",
            "disconnected": "DISCONNECTED",
            "not_bound": "NOT BOUND",
            "disabled": "DISABLED",
        }
        label = labels.get(state, state.upper().replace("_", " "))
        return f"{label}" + (f" (RECONNECTS: {reconnects})" if reconnects else "")

    # -- translation and duplicate suppression -------------------------------
    def _is_duplicate(self, action: str, now: float) -> bool:
        if self.dedupe_ms <= 0:
            return False
        if self._last_event is None:
            return False
        previous_action, previous_time = self._last_event
        if previous_action != action:
            return False
        return 0.0 <= (now - previous_time) <= (self.dedupe_ms / 1000.0)

    def _record_event(self, action: str, now: float, source: str, key: str = "") -> None:
        self._last_event = (action, now)
        self._recent_events.append(
            {"action": action, "timestamp": now, "source": source, "key": key}
        )
        if len(self._recent_events) > 32:
            del self._recent_events[:-32]

    def recent_events(self, limit: int = 8) -> List[Dict[str, Any]]:
        return [dict(item) for item in self._recent_events[-max(1, int(limit)):]]

    def _key_candidates(self, key: int) -> Tuple[str, List[Tuple[str, str]]]:
        key_name = key_name_for(key)
        if not key_name:
            return "", []
        candidates = [
            (profile.profile_id, action)
            for profile in self.list_profiles()
            if profile.enabled
            for mapped_key, action in sorted(profile.bindings.items())
            if mapped_key == key_name and action in VALID_ACTIONS
        ]
        # Cardputer protocol aliases only apply when its profile is enabled.
        cardputer = self.profile("cardputer")
        if cardputer is not None and cardputer.enabled:
            protocol_action = PROTOCOL_KEY_ACTIONS.get(key_name)
            if protocol_action and not any(action == protocol_action for _pid, action in candidates):
                candidates.append(("cardputer", protocol_action))
        return key_name, candidates

    def preview_key(self, key: int) -> RemoteTranslation:
        """Return the configured translation without recording or suppressing."""
        key_name, candidates = self._key_candidates(key)
        if not candidates:
            return RemoteTranslation(key_name=key_name)
        profile_id, action = candidates[0]
        return RemoteTranslation(action=action, source_profile=profile_id, key_name=key_name)

    def translate_key(self, key: int, *, now: Optional[float] = None) -> RemoteTranslation:
        """Translate a terminal key through enabled profile assignments.

        Normal keyboard keys without an assignment pass through untouched.
        The Cardputer protocol aliases (F1/F6/F7) are active for the default
        Cardputer profile; custom assignments from any enabled profile are
        merged in profile order.  Identical actions inside the dedupe window
        are suppressed across remotes.
        """
        timestamp = float(self.clock() if now is None else now)
        key_name, candidates = self._key_candidates(key)
        if not candidates:
            return RemoteTranslation(key_name=key_name)
        profile_id, action = candidates[0]
        if self._is_duplicate(action, timestamp):
            return RemoteTranslation(suppressed=True, source_profile=profile_id, key_name=key_name)
        self._record_event(action, timestamp, source=profile_id, key=key_name)
        return RemoteTranslation(
            action=action, source_profile=profile_id, key_name=key_name
        )

    def translate_spotlight(self, kind: str, *, now: Optional[float] = None) -> RemoteTranslation:
        """Optional custom Spotlight mapping; empty means legacy behavior.

        The default Spotlight profile has no bindings, so the existing
        contextual actions (next/back/pointer_single/pointer_double) are
        preserved exactly.  An owner can bind a Spotlight kind to a canonical
        action in the wizard if a different behavior is required.
        """
        timestamp = float(self.clock() if now is None else now)
        profile = self.profile("spotlight")
        if profile is None or not profile.enabled:
            return RemoteTranslation()
        mapping_name = {
            "next": "SPOTLIGHT_NEXT",
            "back": "SPOTLIGHT_BACK",
            "pointer_single": "SPOTLIGHT_TOP",
            "pointer_double": "SPOTLIGHT_TOP_DOUBLE",
        }.get(str(kind or ""))
        action = profile.bindings.get(mapping_name or "", "")
        if not action:
            return RemoteTranslation()
        if self._is_duplicate(action, timestamp):
            return RemoteTranslation(suppressed=True, source_profile="spotlight", key_name=mapping_name or "")
        self._record_event(action, timestamp, source="spotlight", key=mapping_name or "")
        return RemoteTranslation(action=action, source_profile="spotlight", key_name=mapping_name or "")


def protocol_table() -> List[Dict[str, str]]:
    """Return the audited Cardputer/Cardputer-style HID keyboard protocol."""
    rows: List[Dict[str, str]] = []
    for key_name, action, label in PROTOCOL_BUTTONS + PROTOCOL_DIGITS:
        rows.append({"key": key_name, "action": action, "label": label})
    return rows


def evtest_calibration_lines() -> List[str]:
    """Safe owner-run physical calibration procedure (no permission changes)."""
    return [
        "PHYSICAL EVTEST CALIBRATION (owner-run, read-only; do not change udev or system permissions)",
        "1. Connect exactly one remote, or unplug the other one. For Bluetooth models pair first.",
        "2. Run: evtest",
        "3. Select the event node by its printed name. Do not guess vendor/product IDs from a web page.",
        "4. Press each physical button once. Record EV_KEY code names such as KEY_UP, KEY_ENTER or BTN_SIDE.",
        "5. Repeat release events and confirm each button emits one press/release pair; note any repeats.",
        "6. G60S Pro: test both 2.4 GHz receiver and Bluetooth modes separately if both are offered.",
        "7. Open MattFlix: Settings > Remotes > Discover devices. Bind the observed device identity.",
        "8. Select the profile > Edit assignments, choose an action, and press the physical button.",
        "9. Select Test buttons and verify every action. Restore defaults removes all custom bindings.",
        "10. Keep vendor/product identity exactly as sysfs/evtest shows it; MattFlix never guesses them.",
    ]


__all__ = [
    "ACTION_LABELS",
    "CARDPUTER_FIRMWARE_URL",
    "CARDPUTER_PROTOCOL_VERSION",
    "DEFAULT_DEDUPE_MS",
    "DIGIT_ACTIONS",
    "PROTOCOL_BUTTONS",
    "PROTOCOL_DIGITS",
    "PROTOCOL_KEY_ACTIONS",
    "REMOTE_ACTIONS",
    "RemoteDevice",
    "RemoteManager",
    "RemoteProfile",
    "RemoteTranslation",
    "VALID_ACTIONS",
    "default_profiles",
    "default_remotes_path",
    "discover_generic_inputs",
    "evtest_calibration_lines",
    "key_name_for",
    "key_name_from_sysfs_code",
    "protocol_table",
    "sanitize_action",
    "sanitize_button_name",
]

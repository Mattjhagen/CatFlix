"""MattFlix Cast and multi-device destination model.

Design rules:
- Local ASCII, VLC, Chromium and the MattFlix browser player are available
  locally.  Remote devices are shown ONLY when actually discovered or when
  explicitly configured and verified by the owner.
- Native casting, companion-app playback, DLNA browsing and screen mirroring
  are kept distinct; no capability is claimed without a matching adapter.
- No public exposure, automated scanning loop, credential storage or remote
  service mutation is performed here.  Discovery is explicit and owner-driven.
"""

from __future__ import annotations

import dataclasses
import json
import os
import socket
import time
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

LOCAL_MPV = "local_mpv"
LOCAL_ASCII = "local_ascii"
LOCAL_VLC = "local_vlc"
LOCAL_CHROMIUM = "local_chromium"
BROWSER_PLAYER = "mattflix_browser"

LOCAL_DESTINATIONS = (LOCAL_MPV, LOCAL_ASCII, LOCAL_VLC, LOCAL_CHROMIUM, BROWSER_PLAYER)
DESTINATION_MODE = {
    LOCAL_MPV: "mpv",
    LOCAL_ASCII: "ascii",
    LOCAL_VLC: "vlc",
    LOCAL_CHROMIUM: "chromium",
    BROWSER_PLAYER: "chromium",
}
DESTINATION_LABELS = {
    "auto": "System default (playback mode)",
    LOCAL_MPV: "Local native mpv",
    LOCAL_ASCII: "Local ASCII Theater (Experimental)",
    LOCAL_VLC: "Local VLC",
    LOCAL_CHROMIUM: "Local Chromium",
    BROWSER_PLAYER: "MattFlix browser player",
}

KIND_CAPABILITY = {
    "google_cast": ("native_casting", "NATIVE CASTING"),
    "chromecast": ("native_casting", "NATIVE CASTING"),
    "roku": ("companion_playback", "COMPANION APP"),
    "fire_tv": ("companion_playback", "COMPANION APP"),
    "airplay": ("native_casting", "AIRPLAY RECEIVER"),
    "dlna": ("dlna_browsing", "DLNA BROWSING"),
    "screen_mirror": ("screen_mirroring", "SCREEN MIRRORING"),
    LOCAL_MPV: ("local_playback", "LOCAL NATIVE MPV PLAYBACK"),
    LOCAL_ASCII: ("local_playback", "LOCAL ASCII PLAYBACK"),
    LOCAL_VLC: ("local_playback", "LOCAL VLC PLAYBACK"),
    LOCAL_CHROMIUM: ("local_playback", "LOCAL CHROMIUM PLAYBACK"),
    BROWSER_PLAYER: ("local_playback", "MATTFLIX BROWSER PLAYER"),
}

KIND_ALIASES = {
    "chromecast": "google_cast",
    "googlecast": "google_cast",
    "google_cast": "google_cast",
    "roku": "roku",
    "firetv": "fire_tv",
    "fire_tv": "fire_tv",
    "airplay": "airplay",
    "dlna": "dlna",
    "minidlna": "dlna",
    "screen_mirror": "screen_mirror",
    "android_tv": "fire_tv",
    "mattflix_browser": BROWSER_PLAYER,
    "browser": BROWSER_PLAYER,
}


def default_cast_config_path() -> str:
    override = os.environ.get("CATFLIX_CAST_CONFIG") or os.environ.get("MATTFLIX_CAST_CONFIG")
    if override:
        return os.path.abspath(override)
    return os.path.join(os.path.expanduser("~"), ".config", "catflix", "cast_devices.json")


def normalize_kind(kind: str) -> str:
    key = str(kind or "").strip().lower()
    if key in LOCAL_DESTINATIONS:
        return key
    if key in KIND_ALIASES:
        return KIND_ALIASES[key]
    return key


def capability_for(kind: str) -> tuple[str, str]:
    norm = normalize_kind(kind)
    return KIND_CAPABILITY.get(norm, ("unknown", "UNKNOWN CAPABILITY"))


@dataclasses.dataclass
class CastDevice:
    device_id: str
    name: str
    kind: str
    capability: str
    label: str
    source: str  # local | configured | discovered
    verified: bool = False
    address: str = ""
    paired: bool = False
    adapter_available: bool = False
    notes: str = ""

    def to_public(self) -> Dict[str, Any]:
        return {
            "device_id": self.device_id,
            "name": self.name,
            "kind": self.kind,
            "capability": self.capability,
            "label": self.label,
            "source": self.source,
            "verified": self.verified,
            "paired": self.paired,
            "adapter_available": self.adapter_available,
            "notes": self.notes,
        }

    def to_config(self) -> Dict[str, Any]:
        data = self.to_public()
        data["address"] = self.address
        return data


class CastRegistry:
    """Private paired-device and destination configuration."""

    def __init__(self, path: Optional[str] = None) -> None:
        self.path = os.path.abspath(path or default_cast_config_path())
        self.paired: List[Dict[str, Any]] = []
        self.discovered: Dict[str, Dict[str, Any]] = {}
        self.default_destination = "auto"
        self.preferred_device_id = ""
        self.last_discovery = 0.0
        self.dlna_server = ""
        self._load()

    def _load(self) -> None:
        try:
            with open(self.path, "r", encoding="utf-8") as handle:
                raw = json.load(handle)
        except (OSError, ValueError, TypeError):
            return
        if not isinstance(raw, Mapping):
            return
        paired = raw.get("paired_devices")
        if isinstance(paired, list):
            for item in paired:
                if not isinstance(item, Mapping):
                    continue
                device_id = str(item.get("device_id") or item.get("id") or "").strip()
                name = str(item.get("name") or device_id).strip()
                kind = normalize_kind(str(item.get("kind") or ""))
                if not device_id or kind not in KIND_CAPABILITY or kind in LOCAL_DESTINATIONS:
                    continue
                # Configured devices count only when explicitly verified.
                if item.get("verified") is not True:
                    continue
                self.paired.append({
                    "device_id": device_id,
                    "name": name,
                    "kind": kind,
                    "verified": True,
                    "address": str(item.get("address") or "").strip(),
                    "paired": bool(item.get("paired", True)),
                    "notes": str(item.get("notes") or "").strip()[:160],
                    "adapter_available": bool(item.get("adapter_available", False)),
                })
        self.default_destination = str(raw.get("default_destination") or "auto").strip()[:80] or "auto"
        self.preferred_device_id = str(raw.get("preferred_device_id") or "").strip()[:200]
        self.dlna_server = str(raw.get("dlna_server") or "").strip()[:200]
        tm = raw.get("last_discovery")
        try:
            self.last_discovery = float(tm or 0.0)
        except (TypeError, ValueError):
            self.last_discovery = 0.0

    def save(self) -> bool:
        try:
            parent = os.path.dirname(self.path)
            if parent:
                os.makedirs(parent, mode=0o700, exist_ok=True)
            tmp = f"{self.path}.tmp.{os.getpid()}"
            with open(tmp, "w", encoding="utf-8") as handle:
                json.dump({
                    "version": 1,
                    "paired_devices": self.paired,
                    "default_destination": self.default_destination,
                    "preferred_device_id": self.preferred_device_id,
                    "dlna_server": self.dlna_server,
                    "last_discovery": self.last_discovery,
                }, handle, indent=2, sort_keys=True)
                handle.write("\n")
            try:
                os.chmod(tmp, 0o600)
            except OSError:
                pass
            os.replace(tmp, self.path)
            return True
        except OSError:
            return False

    def forget(self, device_id: str) -> bool:
        needle = str(device_id or "")
        before = len(self.paired)
        self.paired = [item for item in self.paired if item.get("device_id") != needle]
        self.discovered.pop(needle, None)
        if self.default_destination == needle:
            self.default_destination = "auto"
        if self.preferred_device_id == needle:
            self.preferred_device_id = ""
        if len(self.paired) != before or needle in self.discovered:
            self.save()
            return True
        self.save()
        return len(self.paired) != before

    def set_preferred(self, device_id: str) -> str:
        needle = str(device_id or "").strip()
        if not needle:
            self.preferred_device_id = ""
        elif any(str(item.get("device_id")) == needle for item in self.paired) or needle in self.discovered:
            self.preferred_device_id = needle
        else:
            return ""
        self.save()
        return self.preferred_device_id

    def preferred(self) -> str:
        return str(self.preferred_device_id or "")

    def add_manual(self, address: str, *, name: str = "", device_id: str = "") -> Optional[Dict[str, Any]]:
        """Add an owner-supplied Chromecast IP/host as a verified manual device."""
        addr = str(address or "").strip()[:200]
        if not addr or any(ch in addr for ch in " \t/\\'\"<>\r\n"):
            return None
        if addr.startswith("[") and "]" in addr:
            host = addr[1:addr.index("]")]
        elif addr.count(":") == 1:
            host = addr.split(":", 1)[0]
        else:
            host = addr
        try:
            import ipaddress
            ipaddress.ip_address(host)
        except ValueError:
            if not all(part and len(part) <= 63 and all(ch.isalnum() or ch in "-." for ch in part) for part in host.split(".")) or "." not in host:
                return None
        did = str(device_id or f"manual:{addr}").strip()[:120]
        label = str(name or "").strip()[:120] or f"Chromecast ({addr})"
        item = {
            "device_id": did, "name": label, "kind": "google_cast", "verified": True,
            "address": addr, "paired": True, "notes": "Manually configured Chromecast address",
            "adapter_available": True,
        }
        self.paired = [entry for entry in self.paired if entry.get("device_id") != did and entry.get("address") != addr]
        self.paired.append(item)
        self.save()
        return dict(item)

    def add_discovered(self, devices: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
        added: List[Dict[str, Any]] = []
        for raw in devices:
            if not isinstance(raw, Mapping):
                continue
            device_id = str(raw.get("device_id") or raw.get("id") or "").strip()
            kind = normalize_kind(str(raw.get("kind") or ""))
            if not device_id or kind not in KIND_CAPABILITY or kind in LOCAL_DESTINATIONS:
                continue
            if raw.get("verified") is False:
                continue
            item = {
                "device_id": device_id,
                "name": str(raw.get("name") or device_id).strip()[:120],
                "kind": kind,
                "address": str(raw.get("address") or "").strip()[:200],
                "verified": True,
                "paired": False,
                "source": "discovered",
                "notes": str(raw.get("notes") or "Discovered on the local network").strip()[:160],
                "adapter_available": bool(raw.get("adapter_available", False)),
            }
            self.discovered[device_id] = item
            added.append(dict(item))
        self.last_discovery = time.time()
        return added


# Optional explicit SSDP discovery.  It sends one small M-SEARCH and waits only
# for the requested timeout.  Tests inject a callable instead of touching the
# network, and normal UI startup never auto-runs this.
def ssdp_discover(timeout: float = 1.0, *, transport: Optional[Callable[[bytes, float], List[bytes]]] = None) -> List[Dict[str, Any]]:
    payload = (
        "M-SEARCH * HTTP/1.1\r\n"
        "HOST: 239.255.255.250:1900\r\n"
        'MAN: "ssdp:discover"\r\n'
        "MX: 1\r\n"
        "ST: ssdp:all\r\n\r\n"
    ).encode("ascii")
    responses: List[bytes] = []
    if transport is not None:
        try:
            responses = list(transport(payload, max(0.05, min(5.0, float(timeout)))) or [])
        except Exception:
            responses = []
    else:
        sock = None
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
            sock.settimeout(max(0.05, min(2.0, float(timeout))))
            sock.sendto(payload, ("239.255.255.250", 1900))
            deadline = time.monotonic() + max(0.05, min(5.0, float(timeout)))
            while time.monotonic() < deadline:
                try:
                    data, addr = sock.recvfrom(4096)
                except socket.timeout:
                    break
                except OSError:
                    break
                if data:
                    responses.append(data + b"\nX-ADDR: " + str(addr[0]).encode("ascii", "ignore"))
        except OSError:
            responses = []
        finally:
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass
    found: Dict[str, Dict[str, Any]] = {}
    for raw in responses:
        try:
            text = raw.decode("utf-8", "replace") if isinstance(raw, (bytes, bytearray)) else str(raw) + "\n"
        except Exception:
            continue
        headers: Dict[str, str] = {}
        for line in text.replace("\r", "\n").split("\n"):
            if ":" in line:
                key, value = line.split(":", 1)
                headers[key.strip().lower()] = value.strip()
        server = (headers.get("server") or "").lower()
        usn = headers.get("usn") or ""
        location = headers.get("location") or ""
        address = headers.get("x-addr") or ""
        if not address and location:
            try:
                from urllib.parse import urlparse
                address = urlparse(location).hostname or ""
            except Exception:
                address = ""
        kind = ""
        if "roku" in server or "roku" in usn.lower():
            kind = "roku"
        elif "chromecast" in server or "google" in server or "eureka" in usn.lower():
            kind = "google_cast"
        elif "fire tv" in server or "firetv" in server or "amazon" in server:
            kind = "fire_tv"
        elif "airplay" in server:
            kind = "airplay"
        elif "minidlna" in server or "dlna" in usn.lower() or "upnp:rootdevice" in usn.lower():
            kind = "dlna"
        if not kind or not address:
            continue
        device_id = usn.split("::")[0].strip() or f"{kind}:{address}"
        name = f"{headers.get('friendlyname') or kind.replace('_', ' ').title()} ({address})"
        found[device_id] = {
            "device_id": device_id, "name": name, "kind": kind,
            "address": address, "verified": True, "source": "discovered",
            "adapter_available": False,
        }
    return list(found.values())


class CastManager:
    """Device list, Play On resolution and active session tracking."""

    def __init__(
        self,
        registry: Optional[CastRegistry] = None,
        *,
        playback_availability: Optional[Callable[[str], Any]] = None,
        discoverer: Optional[Callable[[float], List[Mapping[str, Any]]]] = None,
        transport: Optional[Callable[..., Any]] = None,
    ) -> None:
        self.registry = registry if registry is not None else CastRegistry()
        self._playback_availability = playback_availability
        self._discoverer = discoverer if discoverer is not None else ssdp_discover
        self._transport = transport
        self.active_session: Optional[Dict[str, Any]] = None

    # -- availability -------------------------------------------------------
    def _local_available(self, mode: str) -> bool:
        if mode == "ascii":
            return True
        if self._playback_availability is None:
            return False
        try:
            info = self._playback_availability(mode)
        except Exception:
            return False
        return bool(getattr(info, "available", info is True))

    def local_devices(self) -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        for dest in LOCAL_DESTINATIONS:
            mode = DESTINATION_MODE[dest]
            available = self._local_available(mode)
            if not available:
                continue
            capability, label = capability_for(dest)
            rows.append({
                "device_id": dest,
                "name": DESTINATION_LABELS.get(dest, dest),
                "kind": dest,
                "capability": capability,
                "label": label,
                "source": "local",
                "verified": True,
                "paired": False,
                "adapter_available": True,
                "notes": "",
            })
        return rows

    def configured_devices(self) -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        for raw in self.registry.paired:
            kind = normalize_kind(str(raw.get("kind") or ""))
            capability, label = capability_for(kind)
            adapter = bool(raw.get("adapter_available")) or bool(self._transport is not None and kind != "dlna")
            rows.append({
                "device_id": str(raw.get("device_id")), "name": str(raw.get("name")),
                "kind": kind, "capability": capability, "label": label,
                "source": "configured", "verified": bool(raw.get("verified") is True),
                "paired": True, "adapter_available": adapter,
                "address": str(raw.get("address") or ""),
                "preferred": str(raw.get("device_id")) == str(self.registry.preferred_device_id or ""),
                "notes": str(raw.get("notes") or ""),
            })
        if self.registry.dlna_server:
            # Owner-verified existing MiniDLNA/DLNA configuration (browsing only).
            capability, label = capability_for("dlna")
            rows.append({
                "device_id": "dlna_server", "name": "MiniDLNA / DLNA server",
                "kind": "dlna", "capability": capability, "label": label,
                "source": "configured", "verified": True, "paired": False,
                "adapter_available": False,
                "notes": "Owner-verified DLNA browsing; library is never moved or duplicated",
            })
        return rows

    def discovered_devices(self) -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        for raw in self.registry.discovered.values():
            kind = normalize_kind(str(raw.get("kind") or ""))
            capability, label = capability_for(kind)
            adapter = bool(raw.get("adapter_available")) or bool(self._transport is not None and kind != "dlna")
            rows.append({
                "device_id": str(raw.get("device_id")), "name": str(raw.get("name")),
                "kind": kind, "capability": capability, "label": label,
                "source": "discovered", "verified": True, "paired": False,
                "adapter_available": adapter,
                "address": str(raw.get("address") or ""),
                "preferred": str(raw.get("device_id")) == str(self.registry.preferred_device_id or ""),
                "notes": str(raw.get("notes") or "Discovered on the local network"),
            })
        return rows

    def available_devices(self) -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        seen = set()
        for group in (self.local_devices(), self.configured_devices(), self.discovered_devices()):
            for row in group:
                if not row.get("verified"):
                    continue
                key = row.get("device_id")
                if key in seen:
                    continue
                seen.add(key)
                rows.append(row)
        return rows

    def discover(self, timeout: float = 1.0) -> List[Dict[str, Any]]:
        try:
            found = self._discoverer(timeout) or []
        except Exception:
            found = []
        added = self.registry.add_discovered(found)
        self.registry.save()
        return added

    def device(self, device_id: str) -> Optional[Dict[str, Any]]:
        needle = str(device_id or "")
        return next((d for d in self.available_devices() if d.get("device_id") == needle), None)

    def default_destination(self, app_settings: Any = None) -> str:
        if app_settings is not None:
            configured = str(getattr(app_settings, "default_destination", "") or "").strip()
        else:
            configured = self.registry.default_destination
        if not configured or configured == "auto":
            return "auto"
        if configured in LOCAL_DESTINATIONS:
            return configured
        if self.device(configured) is not None:
            return configured
        return "auto"

    def paired_count(self) -> int:
        return len(self.registry.paired)

    # -- playback -----------------------------------------------------------
    def play_on(self, movie: Any, device_id: str, *, from_beginning: bool = False) -> Dict[str, Any]:
        """Resolve Play On for one selected, verified destination.

        Returns a dictionary with ``action``:
        - ``local_play`` + ``mode`` for local ASCII/VLC/Chromium/browser player.
        - ``remote_play`` when a configured transport accepted the request.
        - ``dlna_browse`` for DLNA browsing only (never claims native casting).
        - ``unavailable`` with an honest reason otherwise.
        """
        device = self.device(device_id)
        if device is None:
            return {"action": "unavailable", "reason": "DEVICE NOT DISCOVERED OR VERIFIED"}
        kind = str(device.get("kind") or "")
        if kind in LOCAL_DESTINATIONS:
            mode = DESTINATION_MODE[kind]
            if not self._local_available(mode):
                return {"action": "unavailable", "reason": "LOCAL PLAYER UNAVAILABLE"}
            self.active_session = {
                "device_id": kind, "name": device.get("name"), "movie_id": str(getattr(movie, "movie_id", "") or ""),
                "mode": "local", "capability": "local_playback", "started": time.time(),
            }
            return {"action": "local_play", "mode": mode, "device_id": kind, "capability": "local_playback"}
        if kind == "dlna":
            self.active_session = {
                "device_id": str(device.get("device_id")), "name": device.get("name"),
                "movie_id": str(getattr(movie, "movie_id", "") or ""),
                "mode": "dlna_browsing", "capability": "dlna_browsing", "started": time.time(),
            }
            return {
                "action": "dlna_browse", "device_id": str(device.get("device_id")),
                "capability": "dlna_browsing",
                "reason": "BROWSE THE EXISTING DLNA LIBRARY ON YOUR TV; NO CAST STREAM WAS SENT",
            }
        capability, _label = capability_for(kind)
        if capability == "screen_mirroring":
            return {"action": "unavailable", "reason": "SCREEN MIRRORING IS NOT SUPPORTED BY THIS ADAPTER"}
        if self._transport is None:
            return {"action": "unavailable", "reason": "REMOTE DEVICE ADAPTER UNAVAILABLE - NOTHING SENT"}
        try:
            ok = bool(self._transport(device, movie, from_beginning=from_beginning))
        except Exception:
            ok = False
        if not ok:
            return {"action": "unavailable", "reason": "DEVICE DID NOT ACCEPT PLAYBACK"}
        self.active_session = {
            "device_id": str(device.get("device_id")), "name": device.get("name"),
            "movie_id": str(getattr(movie, "movie_id", "") or ""),
            "mode": capability, "capability": capability, "started": time.time(),
        }
        return {"action": "remote_play", "device_id": str(device.get("device_id")), "capability": capability}

    def disconnect(self) -> bool:
        had = self.active_session is not None
        self.active_session = None
        return had


__all__ = [
    "BROWSER_PLAYER", "CastDevice", "CastManager", "CastRegistry", "DESTINATION_LABELS",
    "DESTINATION_MODE", "KIND_CAPABILITY", "LOCAL_ASCII", "LOCAL_CHROMIUM", "LOCAL_DESTINATIONS",
    "LOCAL_MPV", "LOCAL_VLC", "capability_for", "default_cast_config_path", "normalize_kind", "ssdp_discover",
]

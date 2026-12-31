"""Google Chromecast discovery, playback and restricted LAN media serving.

This module builds on the existing cast registry in ``casting.py``.  It only
exposes explicitly selected media through random, expiring URLs and never
publishes R510 paths, SSH credentials or a directory listing.  Discovery is
asynchronous and optional adapters are injected for tests.
"""

from __future__ import annotations

import dataclasses
import errno
import ipaddress
import json
import mimetypes
import os
import re
import secrets
import shutil
import socket
import subprocess
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple
from urllib.parse import urlsplit

from casting import CastRegistry, normalize_kind

DIRECT_MIME = {
    ".mp4": "video/mp4",
    ".m4v": "video/mp4",
    ".webm": "video/webm",
    ".mp3": "audio/mpeg",
    ".aac": "audio/aac",
    ".flac": "audio/flac",
    ".wav": "audio/wav",
    ".ogg": "audio/ogg",
    ".opus": "audio/ogg",
}
IMAGE_MIME = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}
REMUX_EXTENSIONS = {".mkv", ".mov", ".ts", ".m2ts", ".avi", ".m4v", ".divx", ".mpg", ".mpeg"}
COMPATIBLE_VIDEO = {"h264", "avc1", "vp8", "vp9", "av1"}
COMPATIBLE_AUDIO = {"aac", "mp3", "opus", "vorbis", "flac", "pcm_s16le", "pcm_s24le"}
DEFAULT_URL_TTL = 6 * 60 * 60.0


@dataclasses.dataclass
class CastMediaRequest:
    title: str
    description: str = ""
    artwork: str = ""
    artwork_path: str = ""
    path: str = ""
    url: str = ""
    content_type: str = ""
    live: bool = False
    position: float = 0.0
    duration: float = 0.0
    movie_id: str = ""
    kind: str = ""
    profile_key: str = ""
    channel_key: str = ""


@dataclasses.dataclass
class MediaPlan:
    ok: bool
    mode: str  # direct | remux | transcode | live | unsupported
    content_type: str
    reason: str = ""
    source_path: str = ""
    live_url: str = ""


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        result = float(value)
        return result if result == result else default
    except (TypeError, ValueError):
        return default


def _which(program: str) -> str:
    value = str(program or "").strip()
    if not value:
        return ""
    return value if os.path.isfile(value) and os.access(value, os.X_OK) else (shutil.which(value) or "")


def detect_lan_ip() -> str:
    """Detect the primary trusted LAN IPv4 interface without sending data."""
    env = os.environ.get("CATFLIX_CAST_LAN_IP") or os.environ.get("MATTFLIX_CAST_LAN_IP")
    if env:
        host = validate_bind_host(env)
        if host:
            return host
    sock = None
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(0.2)
        sock.connect(("10.255.255.255", 1))
        address = sock.getsockname()[0]
        host = validate_bind_host(address)
        if host:
            return host
    except OSError:
        pass
    finally:
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass
    return "127.0.0.1"


def validate_bind_host(host: str) -> str:
    """Accept one concrete LAN/loopback IP; refuse wildcard/public listeners."""
    text = str(host or "").strip()
    if not text or text in ("0.0.0.0", "::", "*"):
        return ""
    try:
        # Strip brackets/port for [::1]:8080 if a user supplied one.
        if text.startswith("[") and "]" in text:
            text = text[1:text.index("]")]
        elif text.count(":") == 1:
            text = text.split(":", 1)[0]
        address = ipaddress.ip_address(text)
    except ValueError:
        return ""
    if address.is_unspecified or address.is_multicast:
        return ""
    if not (address.is_private or address.is_loopback or address.is_link_local):
        return ""
    return str(address)


def validate_device_address(address: str) -> str:
    text = str(address or "").strip()[:200]
    if not text or any(ch in text for ch in " \t/\\'\"<>\r\n"):
        return ""
    host = text
    if text.startswith("[") and "]" in text:
        host = text[1:text.index("]")]
    elif text.count(":") == 1:
        host = text.split(":", 1)[0]
    try:
        ipaddress.ip_address(host)
        return text
    except ValueError:
        if "." not in host:
            return ""
        parts = host.split(".")
        if all(part and len(part) <= 63 and all(ch.isalnum() or ch == "-" for ch in part) for part in parts):
            return text
    return ""


def inspect_media_codecs(path: str, ffprobe: str = "ffprobe") -> Dict[str, str]:
    binary = _which(ffprobe)
    if not binary:
        return {}
    try:
        result = subprocess.run(
            [binary, "-v", "error", "-print_format", "json", "-show_streams", path],
            capture_output=True, text=True, timeout=15.0, check=False,
        )
        if result.returncode != 0:
            return {}
        payload = json.loads(result.stdout or "{}")
    except (OSError, ValueError, subprocess.SubprocessError):
        return {}
    video = audio = ""
    for stream in payload.get("streams", []) if isinstance(payload, dict) else []:
        if not isinstance(stream, Mapping):
            continue
        codec = str(stream.get("codec_name") or "").lower()
        if stream.get("codec_type") == "video" and not video:
            video = codec
        elif stream.get("codec_type") == "audio" and not audio:
            audio = codec
    return {"video": video, "audio": audio}


def plan_media(
    request: CastMediaRequest,
    *,
    ffmpeg: str = "ffmpeg",
    ffprobe: str = "ffprobe",
    allow_transcode: bool = True,
) -> MediaPlan:
    """Classify one selected source as direct, remux, transcode or unsupported."""
    if request.live or request.url:
        url = str(request.url or "").strip()
        if not url.lower().startswith(("http://", "https://")):
            return MediaPlan(False, "unsupported", "", "LIVE SOURCE URL IS NOT CHROMECAST COMPATIBLE", live_url=url)
        content_type = str(request.content_type or "").strip()
        lower = urlsplit(url).path.lower()
        if not content_type:
            if lower.endswith(".m3u8"):
                content_type = "application/vnd.apple.mpegurl"
            elif lower.endswith(".mpd"):
                content_type = "application/dash+xml"
            else:
                content_type = DIRECT_MIME.get(Path(lower).suffix, "video/mp4")
        if content_type not in ("application/vnd.apple.mpegurl", "application/dash+xml", "video/mp4", "video/webm"):
            content_type = "application/vnd.apple.mpegurl" if lower.endswith(".m3u8") else "video/mp4"
        return MediaPlan(True, "live", content_type, live_url=url)

    path = str(request.path or "").strip()
    if not path:
        return MediaPlan(False, "unsupported", "", "NO CASTABLE MEDIA SOURCE WAS SELECTED")
    try:
        if not os.path.isfile(path) or os.path.getsize(path) <= 0:
            return MediaPlan(False, "unsupported", "", "SELECTED MEDIA FILE IS NOT AVAILABLE")
    except OSError:
        return MediaPlan(False, "unsupported", "", "SELECTED MEDIA FILE IS NOT AVAILABLE")
    suffix = Path(path).suffix.lower()
    if suffix in DIRECT_MIME:
        return MediaPlan(True, "direct", DIRECT_MIME[suffix], source_path=path)
    ffmpeg_bin = _which(ffmpeg)
    if not ffmpeg_bin:
        return MediaPlan(False, "unsupported", "", "FFMPEG IS REQUIRED TO REMUX OR TRANSCODE THIS FORMAT")
    codecs = inspect_media_codecs(path, ffprobe)
    video = str(codecs.get("video") or "")
    audio = str(codecs.get("audio") or "")
    if suffix in REMUX_EXTENSIONS or not suffix:
        video_ok = (not video) or video in COMPATIBLE_VIDEO
        audio_ok = (not audio) or audio in COMPATIBLE_AUDIO
        if video_ok and audio_ok:
            return MediaPlan(True, "remux", "video/mp4", source_path=path)
    if not allow_transcode:
        return MediaPlan(False, "unsupported", "", "THIS MEDIA NEEDS FFMPEG TRANSCODING, WHICH IS DISABLED")
    return MediaPlan(True, "transcode", "video/mp4", source_path=path)


def parse_range_header(value: str, size: int) -> Optional[Tuple[int, int]]:
    """Parse one HTTP byte range; return inclusive (start, end) or None."""
    if size <= 0:
        return None
    text = str(value or "").strip()
    if not text.lower().startswith("bytes="):
        return None
    spec = text[6:].split(",", 1)[0].strip()
    if "-" not in spec:
        return None
    start_text, end_text = spec.split("-", 1)
    try:
        if not start_text:
            if not end_text:
                return None
            length = int(end_text)
            if length <= 0:
                return None
            length = min(length, size)
            return size - length, size - 1
        start = int(start_text)
        end = int(end_text) if end_text else size - 1
    except ValueError:
        return None
    if start < 0 or start >= size:
        return None
    end = min(end, size - 1)
    if end < start:
        return None
    return start, end


class CastMediaServer:
    """Restricted loopback/LAN HTTP server with expiring opaque tokens."""

    def __init__(
        self,
        host: Optional[str] = None,
        port: int = 0,
        *,
        ttl: Optional[float] = None,
        env: Optional[Mapping[str, str]] = None,
    ) -> None:
        env_map = dict(os.environ if env is None else env)
        configured = host or env_map.get("CATFLIX_CAST_BIND_HOST") or env_map.get("MATTFLIX_CAST_BIND_HOST")
        if configured:
            resolved = validate_bind_host(configured)
            if not resolved and str(configured).strip().lower() == "auto":
                resolved = detect_lan_ip()
            if not resolved:
                raise ValueError("CAST_BIND_HOST_MUST_BE_PRIVATE_LAN_OR_LOOPBACK_IP")
        else:
            resolved = detect_lan_ip()
        if ttl is None:
            ttl = _safe_float(env_map.get("CATFLIX_CAST_URL_TTL"), DEFAULT_URL_TTL)
        self.host = resolved
        self.requested_port = int(port or 0)
        self.ttl = max(1.0, float(ttl))
        self._lock = threading.Lock()
        self._grants: Dict[str, Dict[str, Any]] = {}
        self._server: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None
        self.port = 0

    @property
    def running(self) -> bool:
        return self._server is not None

    def _base_url(self) -> str:
        host = f"[{self.host}]" if ":" in self.host else self.host
        return f"http://{host}:{self.port}"

    def start(self) -> str:
        with self._lock:
            if self._server is not None:
                return self._base_url()
        handler = self._handler_class()
        server = ThreadingHTTPServer((self.host, self.requested_port), handler)
        server.daemon_threads = True
        thread = threading.Thread(target=server.serve_forever, name="mattflix-cast-http", daemon=True)
        thread.start()
        with self._lock:
            self._server = server
            self.port = int(server.server_address[1])
            self._thread = thread
        return self._base_url()

    def _handler_class(self) -> type:
        owner = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "MattFlixCast/1.0"
            sys_version = ""

            def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003
                return

            def _grant(self) -> Optional[Dict[str, Any]]:
                parts = [p for p in urlsplit(self.path).path.split("/") if p]
                if len(parts) != 2 or parts[0] != "media":
                    return None
                token = parts[1]
                if len(token) < 20 or not re.fullmatch(r"[A-Za-z0-9_-]{20,200}", token):
                    return None
                return owner._lookup(token)

            def _send_error_json(self, code: int, message: str) -> None:
                body = json.dumps({"error": message}).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                if self.command != "HEAD":
                    try:
                        self.wfile.write(body)
                    except OSError:
                        pass

            def _serve(self, head_only: bool) -> None:
                if self.command not in ("GET", "HEAD"):
                    self._send_error_json(405, "method_not_allowed")
                    return
                grant = self._grant()
                if grant is None:
                    self._send_error_json(404, "media_not_found")
                    return
                path = str(grant.get("path") or "")
                try:
                    size = os.path.getsize(path)
                except OSError:
                    self._send_error_json(404, "media_not_found")
                    return
                if size <= 0:
                    self._send_error_json(404, "media_empty")
                    return
                range_header = str(self.headers.get("Range") or "").strip()
                start, end = 0, size - 1
                status = 200
                if range_header:
                    parsed = parse_range_header(range_header, size)
                    if parsed is None:
                        self.send_response(416)
                        self.send_header("Content-Range", f"bytes */{size}")
                        self.send_header("Content-Length", "0")
                        self.send_header("Accept-Ranges", "bytes")
                        self.send_header("Cache-Control", "no-store")
                        self.end_headers()
                        return
                    start, end = parsed
                    status = 206
                length = end - start + 1
                content_type = str(grant.get("content_type") or "application/octet-stream")
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(length))
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                if status == 206:
                    self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
                self.end_headers()
                if head_only:
                    return
                remaining = length
                try:
                    with open(path, "rb") as handle:
                        handle.seek(start)
                        while remaining > 0:
                            chunk = handle.read(min(64 * 1024, remaining))
                            if not chunk:
                                break
                            self.wfile.write(chunk)
                            remaining -= len(chunk)
                except (OSError, BrokenPipeError, ConnectionResetError):
                    return

            def do_GET(self) -> None:  # noqa: N802
                self._serve(False)

            def do_HEAD(self) -> None:  # noqa: N802
                self._serve(True)

            def do_POST(self) -> None:  # noqa: N802
                self._send_error_json(405, "method_not_allowed")

            def do_PUT(self) -> None:  # noqa: N802
                self._send_error_json(405, "method_not_allowed")

            def do_DELETE(self) -> None:  # noqa: N802
                self._send_error_json(405, "method_not_allowed")

        return Handler

    def register_file(self, path: str, *, content_type: str = "", title: str = "") -> Dict[str, Any]:
        target = os.path.abspath(str(path or ""))
        if not os.path.isfile(target) or os.path.getsize(target) <= 0:
            raise FileNotFoundError("media file is unavailable")
        mime = str(content_type or "").strip() or mimetypes.guess_type(target)[0] or "application/octet-stream"
        token = secrets.token_urlsafe(32)
        expires = time.time() + self.ttl
        grant = {
            "path": target,
            "content_type": mime,
            "title": re.sub(r"[^A-Za-z0-9 _.-]", "", str(title or ""))[:120],
            "expires": expires,
        }
        with self._lock:
            self._purge_locked()
            self._grants[token] = grant
        return {
            "token": token,
            "url": f"{self._base_url()}/media/{token}",
            "expires_at": expires,
            "content_type": mime,
        }

    def _lookup(self, token: str) -> Optional[Dict[str, Any]]:
        now = time.time()
        with self._lock:
            grant = self._grants.get(token)
            if grant is None:
                return None
            if float(grant.get("expires") or 0.0) <= now:
                self._grants.pop(token, None)
                return None
            return dict(grant)

    def _purge_locked(self) -> None:
        now = time.time()
        for token in [key for key, value in self._grants.items() if float(value.get("expires") or 0.0) <= now]:
            self._grants.pop(token, None)

    def revoke(self, token: str) -> None:
        if not token:
            return
        with self._lock:
            self._grants.pop(str(token), None)

    def clear(self) -> None:
        with self._lock:
            self._grants.clear()

    def active_tokens(self) -> List[str]:
        with self._lock:
            self._purge_locked()
            return list(self._grants.keys())

    def stop(self) -> None:
        with self._lock:
            server = self._server
            self._server = None
            self._thread = None
            self._grants.clear()
        if server is not None:
            try:
                server.shutdown()
            except Exception:
                pass
            try:
                server.server_close()
            except Exception:
                pass


def normalize_discovered(raw: Mapping[str, Any]) -> Optional[Dict[str, Any]]:
    if not isinstance(raw, Mapping):
        return None
    device_id = str(raw.get("device_id") or raw.get("id") or raw.get("uuid") or "").strip()
    address = validate_device_address(str(raw.get("address") or raw.get("host") or ""))
    if not device_id or not address:
        return None
    kind = normalize_kind(str(raw.get("kind") or "google_cast"))
    if kind not in ("google_cast", "chromecast"):
        return None
    return {
        "device_id": device_id[:160],
        "name": str(raw.get("name") or raw.get("friendly_name") or device_id).strip()[:120],
        "kind": "google_cast",
        "address": address,
        "source": "discovered",
        "verified": True,
        "paired": False,
        "adapter_available": True,
        "notes": "Discovered by PyChromecast/Zeroconf",
    }


class PyChromecastConnection:
    """Thin wrapper around one pychromecast Chromecast connection."""

    def __init__(self, cast: Any) -> None:
        self.cast = cast

    def play_media(
        self, url: str, content_type: str, *, title: str, description: str = "",
        artwork: str = "", position: float = 0.0, live: bool = False,
    ) -> None:
        wait = getattr(self.cast, "wait", None)
        if callable(wait):
            wait(timeout=8.0)
        controller = self.cast.media_controller
        metadata = {
            "metadataType": 0,
            "title": str(title or "MattFlix")[:120],
            "subtitle": str(description or "")[:240],
        }
        if artwork:
            metadata["images"] = [{"url": str(artwork)}]
        kwargs: Dict[str, Any] = {
            "title": str(title or "MattFlix")[:120],
            "autoplay": True,
            "stream_type": "LIVE" if live else "BUFFERED",
            "metadata": metadata,
        }
        if artwork:
            kwargs["thumb"] = str(artwork)
        if position and position > 0.0 and not live:
            kwargs["current_time"] = float(position)
        controller.play_media(str(url), str(content_type), **kwargs)

    def status(self) -> Dict[str, Any]:
        cast_status = getattr(self.cast, "status", None)
        controller = self.cast.media_controller
        media_status = getattr(controller, "status", None)
        volume = _safe_float(getattr(cast_status, "volume_level", 0.0))
        return {
            "app_id": getattr(cast_status, "app_id", None),
            "volume": max(0, min(100, int(round(volume * 100)))),
            "muted": bool(getattr(cast_status, "volume_muted", False)),
            "player_state": str(getattr(media_status, "player_state", "") or ""),
            "current_time": max(0.0, _safe_float(getattr(media_status, "current_time", 0.0))),
            "duration": max(0.0, _safe_float(getattr(media_status, "duration", 0.0))),
            "idle_reason": str(getattr(media_status, "idle_reason", "") or ""),
            "content_id": str(getattr(media_status, "content_id", "") or ""),
        }

    def pause(self) -> None:
        self.cast.media_controller.pause(timeout=6.0)

    def resume(self) -> None:
        self.cast.media_controller.play(timeout=6.0)

    def seek(self, position: float) -> None:
        self.cast.media_controller.seek(max(0.0, float(position)), timeout=6.0)

    def stop_media(self) -> None:
        stop = getattr(self.cast.media_controller, "stop", None)
        if callable(stop):
            stop(timeout=6.0)

    def set_volume(self, volume: int) -> None:
        self.cast.set_volume(max(0.0, min(1.0, float(volume) / 100.0)))

    def set_muted(self, muted: bool) -> None:
        self.cast.set_volume_muted(bool(muted))

    def disconnect(self) -> None:
        try:
            self.cast.disconnect(timeout=2.0)
        except Exception:
            pass


class PyChromecastBackend:
    """Real PyChromecast/Zeroconf backend. Imported lazily."""

    def __init__(self) -> None:
        self._casts: Dict[str, Any] = {}
        self._browsers: List[Any] = []
        self._zeroconf: Any = None

    def discover(self, timeout: float, known_hosts: Sequence[str]) -> List[Dict[str, Any]]:
        try:
            import pychromecast  # type: ignore
            from zeroconf import Zeroconf  # type: ignore
        except Exception as exc:
            raise RuntimeError("PYCHROMECAST_OR_ZEROCONF_UNAVAILABLE") from exc
        if self._zeroconf is None:
            self._zeroconf = Zeroconf()
        hosts = [str(value) for value in known_hosts if validate_device_address(str(value))]
        result = pychromecast.get_chromecasts(
            timeout=max(0.5, min(15.0, float(timeout))),
            known_hosts=hosts or None,
            zeroconf_instance=self._zeroconf,
        )
        if isinstance(result, tuple):
            casts, browser = result
            if browser is not None:
                self._browsers.append(browser)
        else:
            casts = result
        rows: List[Dict[str, Any]] = []
        for cast in casts or []:
            info = getattr(cast, "cast_info", None)
            address = str(getattr(cast, "host", "") or getattr(info, "host", "") or "")
            device_id = str(getattr(cast, "uuid", "") or getattr(info, "uuid", "") or "")
            name = str(getattr(cast, "name", "") or getattr(info, "friendly_name", "") or "Chromecast")
            if not address:
                continue
            normalized = normalize_discovered({
                "device_id": device_id or f"cast:{address}", "name": name,
                "address": address, "kind": "google_cast",
            })
            if normalized:
                self._casts[normalized["device_id"]] = cast
                rows.append(normalized)
        return rows

    def connect(self, device: Mapping[str, Any]) -> PyChromecastConnection:
        try:
            import pychromecast  # type: ignore
            from zeroconf import Zeroconf  # type: ignore
        except Exception as exc:
            raise RuntimeError("PYCHROMECAST_OR_ZEROCONF_UNAVAILABLE") from exc
        if self._zeroconf is None:
            self._zeroconf = Zeroconf()
        device_id = str(device.get("device_id") or "")
        address = validate_device_address(str(device.get("address") or ""))
        cast = self._casts.get(device_id)
        if cast is None:
            if not address:
                raise RuntimeError("CAST_DEVICE_ADDRESS_UNAVAILABLE")
            result = pychromecast.get_chromecasts(
                timeout=6.0, known_hosts=[address], zeroconf_instance=self._zeroconf,
            )
            casts, browser = result if isinstance(result, tuple) else (result, None)
            if browser is not None:
                self._browsers.append(browser)
            for candidate in casts or []:
                info = getattr(candidate, "cast_info", None)
                candidate_id = str(getattr(candidate, "uuid", "") or getattr(info, "uuid", "") or "")
                candidate_host = str(getattr(candidate, "host", "") or getattr(info, "host", "") or "")
                if candidate_id == device_id or (address and candidate_host == address):
                    cast = candidate
                    self._casts[candidate_id or device_id] = candidate
                    break
            if cast is None and casts:
                cast = casts[0]
        if cast is None:
            raise RuntimeError("CAST_DEVICE_NOT_FOUND")
        return PyChromecastConnection(cast)

    def close(self) -> None:
        for connection in list(self._casts.values()):
            try:
                connection.disconnect(timeout=1.0)
            except Exception:
                pass
        self._casts.clear()
        for browser in self._browsers:
            try:
                browser.stop_discovery()
            except Exception:
                pass
        self._browsers.clear()
        if self._zeroconf is not None:
            try:
                self._zeroconf.close()
            except Exception:
                pass
            self._zeroconf = None


class ChromecastService:
    """Async discovery, connection, casting and status management."""

    def __init__(
        self,
        registry: Optional[CastRegistry] = None,
        *,
        backend: Any = None,
        media_server: Optional[CastMediaServer] = None,
        env: Optional[Mapping[str, str]] = None,
        ffmpeg: str = "ffmpeg",
        ffprobe: str = "ffprobe",
        allow_transcode: bool = True,
        cast_runner: Optional[Callable[[Sequence[str], float], int]] = None,
        clock: Any = None,
    ) -> None:
        self.env = dict(os.environ if env is None else env)
        self.registry = registry if registry is not None else CastRegistry()
        self.backend = backend if backend is not None else PyChromecastBackend()
        self.server = media_server if media_server is not None else CastMediaServer(env=self.env)
        self.ffmpeg = ffmpeg
        self.ffprobe = ffprobe
        self.allow_transcode = bool(allow_transcode)
        self._cast_runner = cast_runner
        self._clock = clock or time.time
        self._lock = threading.RLock()
        self._discovery_thread: Optional[threading.Thread] = None
        self.discovery_state = "idle"
        self.discovery_error = ""
        self.discovered: Dict[str, Dict[str, Any]] = {}
        self._connection: Any = None
        self._device: Dict[str, Any] = {}
        self._active_play: Dict[str, Any] = {}
        self._tokens: List[str] = []
        self._temp_dirs: List[str] = []
        self._processes: List[subprocess.Popen] = []
        self._reconnect_attempted = False
        self.session: Dict[str, Any] = {"active": False, "state": "idle", "status": "NOT CONNECTED"}

    # -- registry / devices -------------------------------------------------
    def devices(self) -> List[Dict[str, Any]]:
        rows: Dict[str, Dict[str, Any]] = {}
        preferred = str(getattr(self.registry, "preferred_device_id", "") or "")
        for raw in getattr(self.registry, "paired", []):
            kind = normalize_kind(str(raw.get("kind") or "google_cast"))
            if kind != "google_cast":
                continue
            device_id = str(raw.get("device_id") or "")
            if not device_id:
                continue
            rows[device_id] = {
                "device_id": device_id, "name": str(raw.get("name") or device_id),
                "kind": "google_cast", "address": str(raw.get("address") or ""),
                "source": "configured", "verified": True, "paired": True,
                "preferred": device_id == preferred, "available": True,
                "status": "READY", "notes": str(raw.get("notes") or ""),
            }
        with self._lock:
            discovered = dict(self.discovered)
        for device_id, raw in discovered.items():
            if device_id in rows:
                rows[device_id]["discovered"] = True
                rows[device_id]["available"] = True
                rows[device_id]["status"] = "ONLINE"
                continue
            rows[device_id] = {
                "device_id": device_id, "name": str(raw.get("name") or device_id),
                "kind": "google_cast", "address": str(raw.get("address") or ""),
                "source": "discovered", "verified": True, "paired": False,
                "preferred": device_id == preferred, "available": True,
                "status": "ONLINE", "notes": str(raw.get("notes") or ""),
            }
        for raw in getattr(self.registry, "discovered", {}).values():
            kind = normalize_kind(str(raw.get("kind") or "google_cast"))
            device_id = str(raw.get("device_id") or "")
            if kind == "google_cast" and device_id and device_id not in rows:
                rows[device_id] = {
                    "device_id": device_id, "name": str(raw.get("name") or device_id),
                    "kind": "google_cast", "address": str(raw.get("address") or ""),
                    "source": "discovered", "verified": True, "paired": False,
                    "preferred": device_id == preferred, "available": False,
                    "status": "OFFLINE / SAVED", "notes": str(raw.get("notes") or "Previously discovered"),
                }
        for row in rows.values():
            if self._device and row.get("device_id") == self._device.get("device_id"):
                row["connected"] = True
                row["available"] = True
                row["status"] = "CONNECTED"
            if self.session.get("active") and row.get("device_id") == self.session.get("device_id"):
                row["casting"] = True
                row["status"] = "CASTING"
        return list(rows.values())

    def device(self, device_id: str) -> Optional[Dict[str, Any]]:
        needle = str(device_id or "")
        return next((row for row in self.devices() if row.get("device_id") == needle), None)

    def add_manual(self, address: str, *, name: str = "", device_id: str = "") -> Optional[Dict[str, Any]]:
        validated = validate_device_address(address)
        if not validated:
            return None
        saved = self.registry.add_manual(validated, name=name, device_id=device_id)
        if saved is None:
            return None
        return self.device(str(saved.get("device_id") or ""))

    def prefer(self, device_id: str) -> bool:
        chosen = str(device_id or "")
        if not chosen or self.device(chosen) is None:
            return False
        self.registry.set_preferred(chosen)
        return True

    # -- asynchronous discovery --------------------------------------------
    def start_discovery(self, timeout: float = 4.0, *, force: bool = False) -> bool:
        with self._lock:
            if self._discovery_thread is not None and self._discovery_thread.is_alive():
                return False
            if not force and self.discovery_state == "discovering":
                return False
            self.discovery_state = "discovering"
            self.discovery_error = ""
            thread = threading.Thread(
                target=self._discovery_worker, args=(max(0.5, min(15.0, float(timeout))),),
                name="mattflix-chromecast-discovery", daemon=True,
            )
            self._discovery_thread = thread
            thread.start()
            return True

    def _discovery_worker(self, timeout: float) -> None:
        try:
            manual = [
                str(row.get("address") or "")
                for row in self.registry.paired
                if normalize_kind(str(row.get("kind") or "")) == "google_cast" and row.get("address")
            ]
            found = self.backend.discover(timeout, manual)
            normalized: Dict[str, Dict[str, Any]] = {}
            for raw in found or []:
                row = normalize_discovered(raw)
                if row is not None:
                    normalized[row["device_id"]] = row
            with self._lock:
                self.discovered = normalized
                self.discovery_state = "done"
                self.discovery_error = ""
            if normalized:
                self.registry.add_discovered(list(normalized.values()))
                self.registry.save()
        except Exception as exc:
            with self._lock:
                self.discovery_state = "error"
                self.discovery_error = str(exc) or type(exc).__name__
                self.discovery_error = self.discovery_error.replace("\n", " ")[:180]

    def discovery_active(self) -> bool:
        thread = self._discovery_thread
        return bool(thread is not None and thread.is_alive())

    def wait_for_discovery(self, timeout: float = 5.0) -> str:
        thread = self._discovery_thread
        if thread is not None:
            thread.join(timeout=max(0.1, float(timeout)))
        return self.discovery_state

    # -- connection ---------------------------------------------------------
    def connect(self, device_id: str) -> Dict[str, Any]:
        device = self.device(device_id)
        if device is None:
            return {"ok": False, "reason": "DEVICE NOT FOUND"}
        with self._lock:
            self.session = {
                "active": False, "state": "connecting", "status": f"CONNECTING TO {device.get('name', 'CHROMECAST')}",
                "device_id": device["device_id"], "device_name": device.get("name", "Chromecast"),
            }
        try:
            connection = self.backend.connect(device)
        except Exception as exc:
            reason = str(exc) or type(exc).__name__
            with self._lock:
                self.session.update({"active": False, "state": "error", "error": reason, "status": "CONNECTION FAILED"})
            return {"ok": False, "reason": reason}
        with self._lock:
            self._connection = connection
            self._device = dict(device)
            self._reconnect_attempted = False
            self.session.update({
                "active": False, "state": "connected", "status": f"CONNECTED TO {device.get('name', 'CHROMECAST')}",
                "device_id": device["device_id"], "device_name": device.get("name", "Chromecast"),
                "error": "",
            })
        self.registry.set_preferred(str(device["device_id"]))
        return {"ok": True, "device": device, "status": "CONNECTED"}

    # -- media preparation --------------------------------------------------
    def _remove_temp_dirs(self) -> None:
        for directory in list(self._temp_dirs):
            try:
                shutil.rmtree(directory, ignore_errors=True)
            except Exception:
                pass
        self._temp_dirs.clear()

    def _terminate_processes(self) -> None:
        for proc in list(self._processes):
            try:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=2.0)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait(timeout=2.0)
            except Exception:
                pass
        self._processes.clear()

    def _cleanup_media_assets(self) -> None:
        self._terminate_processes()
        for token in self._tokens:
            try:
                self.server.revoke(token)
            except Exception:
                pass
        self._tokens.clear()
        try:
            self.server.stop()
        except Exception:
            pass
        self._remove_temp_dirs()

    def _prepare_ffmpeg(self, plan: MediaPlan, *, title: str) -> Tuple[str, str]:
        source = plan.source_path
        directory = tempfile.mkdtemp(prefix="mattflix-cast-")
        self._temp_dirs.append(directory)
        output = os.path.join(directory, "cast-media.mp4")
        binary = _which(self.ffmpeg)
        if not binary:
            raise RuntimeError("FFMPEG_UNAVAILABLE")
        if plan.mode == "remux":
            args = [binary, "-hide_banner", "-loglevel", "error", "-y", "-i", source,
                    "-c", "copy", "-movflags", "+faststart", "-f", "mp4", output]
        else:
            args = [binary, "-hide_banner", "-loglevel", "error", "-y", "-i", source,
                    "-c:v", "libx264", "-preset", "veryfast", "-c:a", "aac", "-b:a", "192k",
                    "-movflags", "+faststart", "-f", "mp4", output]
        if self._cast_runner is not None:
            code = int(self._cast_runner(args, 180.0))
        else:
            proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
            self._processes.append(proc)
            try:
                _, stderr = proc.communicate(timeout=180.0)
                code = int(proc.returncode or 0)
            except subprocess.TimeoutExpired:
                proc.terminate()
                try:
                    proc.wait(timeout=3.0)
                except subprocess.TimeoutExpired:
                    proc.kill()
                raise RuntimeError("FFMPEG_TIMED_OUT")
            finally:
                if proc in self._processes:
                    self._processes.remove(proc)
            if code != 0 and stderr:
                plan_error = str(stderr or "").strip().splitlines()[-1:] or []
                raise RuntimeError("FFMPEG_FAILED" + (f": {plan_error[0][:100]}" if plan_error else ""))
        if code != 0 or not os.path.isfile(output) or os.path.getsize(output) <= 0:
            raise RuntimeError("FFMPEG_FAILED")
        return output, "video/mp4"

    def _prepare_media(self, request: CastMediaRequest, plan: MediaPlan) -> Dict[str, Any]:
        if plan.mode == "live":
            return {
                "url": plan.live_url, "content_type": plan.content_type,
                "artwork_url": str(request.artwork or "") if str(request.artwork or "").startswith(("http://", "https://")) else "",
                "tokens": [],
            }
        file_path = plan.source_path
        content_type = plan.content_type
        if plan.mode in ("remux", "transcode"):
            file_path, content_type = self._prepare_ffmpeg(plan, title=request.title)
        base_url = self.server.start()
        media = self.server.register_file(file_path, content_type=content_type, title=request.title)
        tokens = [media["token"]]
        artwork_url = str(request.artwork or "") if str(request.artwork or "").startswith(("http://", "https://")) else ""
        artwork_path = str(request.artwork_path or "").strip()
        if not artwork_url and artwork_path and os.path.isfile(artwork_path):
            ext = Path(artwork_path).suffix.lower()
            if ext in IMAGE_MIME:
                try:
                    art = self.server.register_file(artwork_path, content_type=IMAGE_MIME[ext], title="artwork")
                    artwork_url = art["url"]
                    tokens.append(art["token"])
                except Exception:
                    artwork_url = ""
        return {"url": media["url"], "content_type": content_type, "artwork_url": artwork_url, "tokens": tokens}

    # -- cast / controls ----------------------------------------------------
    def cast_to(self, device_id: str, request: CastMediaRequest) -> Dict[str, Any]:
        plan = plan_media(
            request, ffmpeg=self.ffmpeg, ffprobe=self.ffprobe,
            allow_transcode=self.allow_transcode,
        )
        if not plan.ok:
            with self._lock:
                self.session.update({"active": False, "state": "unsupported", "error": plan.reason, "status": "UNSUPPORTED MEDIA"})
            return {"ok": False, "reason": plan.reason, "mode": "unsupported"}
        if self._connection is None or not self._device or self._device.get("device_id") != str(device_id):
            if self._connection is not None:
                self.stop(disconnect=True)
            connected = self.connect(device_id)
            if not connected.get("ok"):
                return {"ok": False, "reason": str(connected.get("reason") or "CONNECTION FAILED"), "mode": plan.mode}
        self._cleanup_media_assets()
        try:
            prepared = self._prepare_media(request, plan)
        except Exception as exc:
            reason = str(exc) or type(exc).__name__
            self._cleanup_media_assets()
            with self._lock:
                self.session.update({"active": False, "state": "error", "error": reason, "status": "CAST PREPARATION FAILED"})
            return {"ok": False, "reason": reason, "mode": plan.mode}
        connection = self._connection
        try:
            connection.play_media(
                prepared["url"], prepared["content_type"], title=request.title,
                description=request.description, artwork=prepared.get("artwork_url", ""),
                position=float(request.position or 0.0), live=bool(request.live),
            )
        except Exception as exc:
            reason = str(exc) or type(exc).__name__
            self._cleanup_media_assets()
            with self._lock:
                self.session.update({"active": False, "state": "error", "error": reason, "status": "CAST FAILED"})
            return {"ok": False, "reason": reason, "mode": plan.mode}
        self._tokens = list(prepared.get("tokens") or [])
        self._active_play = {
            "url": prepared["url"], "content_type": prepared["content_type"],
            "plan_mode": plan.mode, "request": request, "artwork_url": prepared.get("artwork_url", ""),
        }
        self._reconnect_attempted = False
        device = dict(self._device)
        session = {
            "active": True, "state": "casting", "status": f"CASTING TO {device.get('name', 'CHROMECAST')}",
            "device_id": device.get("device_id", ""), "device_name": device.get("name", "Chromecast"),
            "title": request.title, "description": request.description,
            "artwork": request.artwork or prepared.get("artwork_url", ""),
            "position": float(request.position or 0.0), "duration": float(request.duration or 0.0),
            "paused": False, "live": bool(request.live), "mode": plan.mode,
            "movie_id": request.movie_id, "kind": request.kind, "profile_key": request.profile_key,
            "channel_key": request.channel_key, "volume": 100, "muted": False,
            "finished": False, "error": "", "recovering": False,
        }
        with self._lock:
            self.session = session
        return {"ok": True, "mode": plan.mode, "plan_mode": plan.mode, "device": device, "session": dict(session)}

    def pause(self) -> Dict[str, Any]:
        if not self.session.get("active") or self._connection is None:
            return {"ok": False, "reason": "NOT CASTING"}
        try:
            self._connection.pause()
        except Exception as exc:
            return {"ok": False, "reason": str(exc) or type(exc).__name__}
        with self._lock:
            self.session["paused"] = True
            self.session["state"] = "paused"
            self.session["status"] = "CAST PAUSED"
        return {"ok": True}

    def resume(self) -> Dict[str, Any]:
        if not self.session.get("active") or self._connection is None:
            return {"ok": False, "reason": "NOT CASTING"}
        try:
            self._connection.resume()
        except Exception as exc:
            return {"ok": False, "reason": str(exc) or type(exc).__name__}
        with self._lock:
            self.session["paused"] = False
            self.session["state"] = "casting"
            self.session["status"] = f"CASTING TO {self.session.get('device_name', 'CHROMECAST')}"
        return {"ok": True}

    def seek(self, position: float) -> Dict[str, Any]:
        if not self.session.get("active") or self._connection is None:
            return {"ok": False, "reason": "NOT CASTING"}
        if self.session.get("live"):
            return {"ok": False, "reason": "LIVE STREAM · SEEK UNAVAILABLE"}
        target = max(0.0, float(position))
        duration = float(self.session.get("duration") or 0.0)
        if duration > 0:
            target = min(duration, target)
        try:
            self._connection.seek(target)
        except Exception as exc:
            return {"ok": False, "reason": str(exc) or type(exc).__name__}
        with self._lock:
            self.session["position"] = target
        return {"ok": True, "position": target}

    def set_volume(self, volume: int) -> Dict[str, Any]:
        value = max(0, min(100, int(volume)))
        if self._connection is None:
            return {"ok": False, "reason": "NOT CONNECTED"}
        try:
            self._connection.set_volume(value)
        except Exception as exc:
            return {"ok": False, "reason": str(exc) or type(exc).__name__}
        with self._lock:
            self.session["volume"] = value
        return {"ok": True, "volume": value}

    def set_muted(self, muted: bool) -> Dict[str, Any]:
        if self._connection is None:
            return {"ok": False, "reason": "NOT CONNECTED"}
        try:
            self._connection.set_muted(bool(muted))
        except Exception as exc:
            return {"ok": False, "reason": str(exc) or type(exc).__name__}
        with self._lock:
            self.session["muted"] = bool(muted)
        return {"ok": True, "muted": bool(muted)}

    def stop(self, *, disconnect: bool = False) -> Dict[str, Any]:
        previous = dict(self.session)
        if self._connection is not None:
            try:
                self._connection.stop_media()
            except Exception:
                pass
            if disconnect:
                try:
                    self._connection.disconnect()
                except Exception:
                    pass
                self._connection = None
                self._device = {}
        self._cleanup_media_assets()
        self._active_play = {}
        with self._lock:
            self.session = {
                "active": False, "state": "stopped", "status": "CAST STOPPED",
                "device_id": previous.get("device_id", ""), "device_name": previous.get("device_name", ""),
                "position": previous.get("position", 0.0), "title": previous.get("title", ""),
            }
        return previous

    def _disconnect_connection(self) -> None:
        if self._connection is not None:
            try:
                self._connection.disconnect()
            except Exception:
                pass
        self._connection = None

    def _reconnect(self) -> bool:
        if self._reconnect_attempted:
            with self._lock:
                self.session["state"] = "disconnected"
                self.session["status"] = "CAST DEVICE DISCONNECTED"
                self.session["error"] = "CAST DEVICE DISCONNECTED"
                self.session["recovering"] = False
            return False
        self._reconnect_attempted = True
        play = dict(self._active_play)
        request = play.get("request")
        with self._lock:
            previous = dict(self.session)
        device = self.device(str(previous.get("device_id") or ""))
        with self._lock:
            self.session["state"] = "reconnecting"
            self.session["status"] = "RECONNECTING TO CHROMECAST"
            self.session["recovering"] = True
        if device is None or request is None:
            with self._lock:
                self.session["state"] = "disconnected"
                self.session["status"] = "CAST DEVICE DISCONNECTED"
                self.session["recovering"] = False
            return False
        self._disconnect_connection()
        connected = self.connect(str(device["device_id"]))
        if not connected.get("ok") or self._connection is None:
            restored = dict(previous)
            restored.update({
                "active": True, "state": "disconnected", "status": "CAST DEVICE DISCONNECTED",
                "error": str(connected.get("reason") or "RECONNECT FAILED"), "recovering": False,
            })
            with self._lock:
                self.session = restored
            return False
        try:
            position = float(previous.get("position") or 0.0)
            self._connection.play_media(
                play.get("url", ""), play.get("content_type", "video/mp4"),
                title=request.title, description=request.description,
                artwork=play.get("artwork_url", ""), position=position, live=bool(request.live),
            )
        except Exception as exc:
            restored = dict(previous)
            restored.update({
                "active": True, "state": "disconnected", "status": "CAST DEVICE DISCONNECTED",
                "error": str(exc) or type(exc).__name__, "recovering": False,
            })
            with self._lock:
                self.session = restored
            return False
        restored = dict(previous)
        restored.update({
            "active": True, "state": "casting" if not previous.get("paused") else "paused",
            "status": f"CAST RECOVERED · {request.title.upper()}"[:120],
            "error": "", "recovering": False,
        })
        with self._lock:
            self.session = restored
        return True

    def refresh_status(self) -> Dict[str, Any]:
        with self._lock:
            active = bool(self.session.get("active"))
            connection = self._connection
        if not active or connection is None:
            return dict(self.session)
        try:
            status = connection.status()
        except Exception:
            self._reconnect()
            return dict(self.session)
        with self._lock:
            current = self.session
            if not current.get("active"):
                return dict(current)
            if "volume" in status:
                current["volume"] = int(status["volume"])
            current["muted"] = bool(status.get("muted", current.get("muted", False)))
            duration = float(status.get("duration") or 0.0)
            if duration > 0:
                current["duration"] = duration
            position = float(status.get("current_time") or 0.0)
            if position >= 0:
                current["position"] = position
            state = str(status.get("player_state") or "").upper()
            if state:
                current["paused"] = state == "PAUSED"
                if state == "PAUSED":
                    current["state"] = "paused"
                    current["status"] = "CAST PAUSED"
                elif state == "PLAYING":
                    current["state"] = "casting"
                    current["status"] = f"CASTING TO {current.get('device_name', 'CHROMECAST')}"
                elif state == "BUFFERING":
                    current["state"] = "casting"
                    current["status"] = "CAST BUFFERING"
                elif state == "IDLE":
                    idle = str(status.get("idle_reason") or "").upper()
                    if idle == "FINISHED":
                        current["finished"] = True
                        current["state"] = "finished"
                        current["status"] = "CAST PLAYBACK FINISHED"
                    elif idle == "ERROR":
                        current["state"] = "error"
                        current["error"] = "RECEIVER PLAYBACK ERROR"
                        current["status"] = "RECEIVER PLAYBACK ERROR"
            return dict(current)

    def close(self) -> None:
        try:
            self.stop(disconnect=True)
        except Exception:
            pass
        try:
            self.backend.close()
        except Exception:
            pass

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            return dict(self.session)


__all__ = [
    "CastMediaRequest", "CastMediaServer", "ChromecastService", "DEFAULT_URL_TTL",
    "DIRECT_MIME", "IMAGE_MIME", "MediaPlan", "PyChromecastBackend", "PyChromecastConnection",
    "detect_lan_ip", "inspect_media_codecs", "normalize_discovered", "parse_range_header",
    "plan_media", "validate_bind_host", "validate_device_address",
]

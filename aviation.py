"""Configurable authorized still-image aviation feeds for MattFlix CH 47.

The default feed is a public camera operated by AviationWX.org at Scappoose
Airport (KSPB), an access_type=public, permission_required=false airport
listed in the AviationWX.org public API.  Only the current still image is
fetched into memory for terminal display; nothing is written to disk, recorded
or redistributed.

Additional authorized image feeds can be added with
``CATFLIX_AVIATION_FEED_URL`` or ``~/.config/catflix/aviation_feeds.json``.
Only direct HTTP(S) image URLs are accepted.  Flightradar24/YouTube feeds are
deliberately not used: Flightradar24's terms limit access to a human-operated
browser/app, and YouTube's embed terms require the YouTube player.
"""

from __future__ import annotations

import dataclasses
import io
import json
import os
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

from live_video import BaseDecoder, DecodedFrame, DecoderError, ResolvedSource, SourceResolution

USER_AGENT = "MattFlix/2.5 (aviation camera ASCII display; current image only)"

DEFAULT_FEEDS_FILE = "~/.config/catflix/aviation_feeds.json"
DEFAULT_REFRESH_SECONDS = 60
# One image per minute stays under AviationWX.org's anonymous limits
# (50/min, 500/hour, 2,000/day) even if watched continuously for 24 hours.
MIN_REFRESH_SECONDS = 60
MAX_REFRESH_SECONDS = 900
DEFAULT_MAX_AGE_SECONDS = 7200
MAX_IMAGE_BYTES = 2_000_000

AVIATION_CHANNEL_META: List[Dict[str, str]] = [
    {
        "key": "aviation_live",
        "number": "47",
        "name": "Aviation Live",
        "station": "AVIA",
        "category": "live",
        "tagline": "Silent authorized airport camera image converted to live ASCII; configurable for other authorized feeds.",
        "provider": "AviationWX.org public camera",
        "source_summary": "AVIATIONWX.ORG PUBLIC AIRPORT CAMERA / SCAPPOOSE (KSPB)",
        "attribution": "Weather data from AviationWX.org",
    },
]

AVIATION_CHANNEL_META_BY_KEY: Dict[str, Dict[str, str]] = {
    item["key"]: item for item in AVIATION_CHANNEL_META
}

DEFAULT_FEED: Dict[str, Any] = {
    "url": "https://api.aviationwx.org/v1/airports/kspb/webcams/0/image?size=360",
    "label": "Scappoose Airport - North Runway",
    "source_page": "https://kspb.aviationwx.org/",
    "attribution": "Weather data from AviationWX.org",
    "refresh_seconds": 60,
    "metadata_url": "https://api.aviationwx.org/v1/airports/kspb/webcams",
    "metadata_index": 0,
    "max_age_seconds": DEFAULT_MAX_AGE_SECONDS,
}

_FEED_ERRORS: Dict[str, Tuple[float, str]] = {}
_FEED_ERRORS_LOCK = threading.Lock()
_CONFIG_CACHE: Dict[str, Any] = {"key": None, "feeds": None}


def _truthy(value: Any) -> bool:
    return str(value or "").strip().lower() in ("1", "true", "yes", "on")


def _env_truthy(name: str) -> bool:
    return _truthy(os.environ.get(name, ""))


def _clamp_refresh(value: Any, *, allow_short: bool = False) -> float:
    low = 0.05 if allow_short else MIN_REFRESH_SECONDS
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return float(DEFAULT_REFRESH_SECONDS)
    if parsed <= 0:
        return float(DEFAULT_REFRESH_SECONDS)
    return max(low, min(float(MAX_REFRESH_SECONDS), parsed))


def _valid_http_url(url: Any) -> bool:
    text = str(url or "").strip()
    return text.lower().startswith(("http://", "https://")) and len(text) > 8


def _normalize_feed(raw: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(raw, dict):
        return None
    url = str(raw.get("url", "") or "").strip()
    if not _valid_http_url(url):
        return None
    feed = dict(DEFAULT_FEED)
    feed.update(raw)
    feed["url"] = url
    feed["label"] = str(raw.get("label") or "Authorized aviation camera").strip()
    feed["source_page"] = str(raw.get("source_page") or "").strip()
    feed["attribution"] = str(raw.get("attribution") or "Authorized aviation camera feed").strip()
    feed["refresh_seconds"] = _clamp_refresh(raw.get("refresh_seconds", 60))
    try:
        max_age = float(raw.get("max_age_seconds", DEFAULT_MAX_AGE_SECONDS))
    except (TypeError, ValueError):
        max_age = float(DEFAULT_MAX_AGE_SECONDS)
    feed["max_age_seconds"] = max(30.0, max_age)
    metadata_url = str(raw.get("metadata_url") or "").strip()
    feed["metadata_url"] = metadata_url if _valid_http_url(metadata_url) else ""
    try:
        feed["metadata_index"] = max(0, int(raw.get("metadata_index", 0)))
    except (TypeError, ValueError):
        feed["metadata_index"] = 0
    return feed


def feeds_file_path() -> str:
    override = (os.environ.get("CATFLIX_AVIATION_FEEDS_FILE") or "").strip()
    return os.path.expanduser(override or DEFAULT_FEEDS_FILE)


def load_feeds() -> Tuple[List[Dict[str, Any]], str]:
    """Return configured feeds and an optional configuration error.

    Precedence: explicit single-feed environment variables, then the JSON
    feeds file, then the built-in AviationWX.org KSPB public camera.
    """
    env_url = (os.environ.get("CATFLIX_AVIATION_FEED_URL") or "").strip()
    if env_url:
        if not _valid_http_url(env_url):
            return [], "INVALID AVIATION FEED URL (USE HTTP OR HTTPS)"
        raw = {
            "url": env_url,
            "label": os.environ.get("CATFLIX_AVIATION_FEED_LABEL", "Authorized aviation camera"),
            "source_page": os.environ.get("CATFLIX_AVIATION_FEED_PAGE", ""),
            "attribution": os.environ.get("CATFLIX_AVIATION_ATTRIBUTION", "Authorized aviation camera feed"),
            "refresh_seconds": os.environ.get("CATFLIX_AVIATION_REFRESH_SECONDS", 60),
            "metadata_url": os.environ.get("CATFLIX_AVIATION_METADATA_URL", ""),
        }
        feed = _normalize_feed(raw)
        if feed is None:
            return [], "INVALID AVIATION FEED CONFIGURATION"
        return [feed], ""

    path = feeds_file_path()
    try:
        st = os.stat(path)
    except FileNotFoundError:
        return [dict(DEFAULT_FEED)], ""
    except OSError as exc:
        return [], f"AVIATION FEED CONFIG UNREADABLE: {exc}"
    cache_key = (path, st.st_mtime_ns, st.st_size)
    if _CONFIG_CACHE.get("key") == cache_key and _CONFIG_CACHE.get("feeds") is not None:
        return [dict(item) for item in _CONFIG_CACHE["feeds"]], ""
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except Exception as exc:
        return [], f"AVIATION FEED CONFIG INVALID: {exc}"
    raw_feeds = data.get("feeds") if isinstance(data, dict) else None
    if not isinstance(raw_feeds, list) or not raw_feeds:
        return [], "AVIATION FEED CONFIG HAS NO FEEDS"
    feeds: List[Dict[str, Any]] = []
    for raw in raw_feeds:
        if isinstance(raw, dict) and raw.get("enabled", True) in (False, 0, "0", "false", "no", "off"):
            continue
        normalized = _normalize_feed(raw)
        if normalized is not None:
            feeds.append(normalized)
    if not feeds:
        return [], "AVIATION FEED CONFIG HAS NO VALID HTTP(S) IMAGE FEEDS"
    _CONFIG_CACHE["key"] = cache_key
    _CONFIG_CACHE["feeds"] = [dict(item) for item in feeds]
    return feeds, ""


def attribution_for_url(url: str) -> str:
    feeds, _error = load_feeds()
    for feed in feeds:
        if feed.get("url") == url:
            return str(feed.get("attribution") or "Authorized aviation camera feed")
    return "Authorized aviation camera feed"


def refresh_seconds_for_url(url: str) -> float:
    feeds, _error = load_feeds()
    for feed in feeds:
        if feed.get("url") == url:
            return _clamp_refresh(feed.get("refresh_seconds", DEFAULT_REFRESH_SECONDS))
    return float(DEFAULT_REFRESH_SECONDS)


def pil_available() -> bool:
    try:
        import PIL.Image  # noqa: F401
        import PIL.ImageOps  # noqa: F401
    except Exception:
        return False
    return True


def _metadata_captured_at(metadata_url: str, index: int) -> Optional[float]:
    req = urllib.request.Request(metadata_url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=6.0) as response:
        raw = response.read(1_000_000)
    data = json.loads(raw.decode("utf-8", "replace"))
    if not isinstance(data, dict):
        return None
    webcams = data.get("webcams")
    if not isinstance(webcams, list) or not webcams:
        return None
    cam = next((item for item in webcams if isinstance(item, dict) and int(item.get("index", -1)) == index), None)
    if cam is None:
        cam = webcams[0] if isinstance(webcams[0], dict) else None
    if not cam:
        return None
    try:
        return float(cam.get("captured_at"))
    except (TypeError, ValueError):
        return None


def record_feed_error(url: str, message: str) -> None:
    with _FEED_ERRORS_LOCK:
        _FEED_ERRORS[str(url)] = (time.monotonic(), str(message or "IMAGE FETCH FAILED"))


def clear_feed_error(url: str) -> None:
    with _FEED_ERRORS_LOCK:
        _FEED_ERRORS.pop(str(url), None)


def recent_feed_error(url: str, max_age: float = 8.0) -> str:
    with _FEED_ERRORS_LOCK:
        item = _FEED_ERRORS.get(str(url))
    if not item:
        return ""
    age = time.monotonic() - item[0]
    if age > max_age:
        return ""
    return item[1]


def resolve_aviation_source() -> SourceResolution:
    """Resolve the configured authorized camera feed, never inventing one."""
    meta = AVIATION_CHANNEL_META_BY_KEY["aviation_live"]
    summary = meta["source_summary"]
    if _env_truthy("CATFLIX_AVIATION_OFFLINE"):
        return SourceResolution(sources=[], status="AVIATION CAMERA FEED DISABLED (OFFLINE)", source_summary=summary)
    if not pil_available():
        return SourceResolution(
            sources=[],
            status="PILLOW NOT INSTALLED - INSTALL PYTHON3-PIL FOR AVIATION CAMERA IMAGES",
            source_summary=summary,
        )
    feeds, error = load_feeds()
    if error:
        return SourceResolution(sources=[], status=error, source_summary=summary)
    reasons: List[str] = []
    for feed in feeds:
        url = str(feed["url"])
        failed = recent_feed_error(url)
        if failed:
            reasons.append(f"{feed['label'].upper()}: {failed}")
            continue
        metadata_url = str(feed.get("metadata_url") or "")
        if metadata_url:
            try:
                captured_at = _metadata_captured_at(metadata_url, int(feed.get("metadata_index", 0)))
            except Exception as exc:
                reasons.append(f"{feed['label'].upper()}: CAMERA METADATA UNAVAILABLE ({type(exc).__name__})")
                continue
            if captured_at is None:
                reasons.append(f"{feed['label'].upper()}: CAMERA NOT LISTED OR OFFLINE")
                continue
            age = time.time() - captured_at
            if age > float(feed.get("max_age_seconds", DEFAULT_MAX_AGE_SECONDS)):
                hours = max(0.0, age) / 3600.0
                reasons.append(f"{feed['label'].upper()}: CAMERA IMAGE STALE ({hours:.1f} H OLD)")
                continue
        label = str(feed.get("label") or "Authorized aviation camera").upper()
        return SourceResolution(
            sources=[
                ResolvedSource(
                    url=url,
                    label=label,
                    source_page=str(feed.get("source_page") or ""),
                    captions_url="",
                    caption_kind="",
                    synthetic=False,
                    headers=(("Accept", "image/*"),),
                )
            ],
            status="",
            source_summary=summary,
        )
    status = "AVIATION CAMERA OFFLINE"
    if reasons:
        status += ": " + "; ".join(reasons[:2])
    return SourceResolution(sources=[], status=status[:240], source_summary=summary)


class CameraImageDecoder(BaseDecoder):
    """Poll one authorized still-image URL and output aspect-correct RGB frames.

    The decoder keeps only the latest frame in memory, fetches at the camera's
    refresh interval (default 60 seconds; configuration is clamped to 60-900
    seconds), and ends on a fetch/decode failure so the shared player can show
    its offline slate and retry with bounded backoff.
    """

    def __init__(
        self,
        url: str,
        width: int,
        pixel_height: int,
        *,
        fps: int = 12,
        refresh_seconds: float = DEFAULT_REFRESH_SECONDS,
        headers: Tuple[Tuple[str, str], ...] = (),
        timeout: float = 8.0,
        allow_short_refresh: bool = False,
    ) -> None:
        self.url = str(url)
        self.width = max(1, int(width))
        self.height = max(2, int(pixel_height))
        self.fps = max(1, int(fps))
        self.refresh_seconds = _clamp_refresh(refresh_seconds, allow_short=allow_short_refresh)
        self.headers = dict(headers or {})
        self.timeout = max(0.5, float(timeout))
        self._lock = threading.Lock()
        self._latest: Optional[DecodedFrame] = None
        self._last_taken = 0
        self._sequence = 0
        self._ever_produced = False
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._ended = True
        self._error = ""

    @property
    def ended(self) -> bool:
        return self._ended

    @property
    def ever_produced(self) -> bool:
        return self._ever_produced

    @property
    def buffered_frames(self) -> int:
        with self._lock:
            if self._latest is not None and self._latest.sequence != self._last_taken:
                return 1
            return 0

    @property
    def error(self) -> str:
        return self._error

    def take_latest(self) -> Optional[DecodedFrame]:
        with self._lock:
            if self._latest is None or self._latest.sequence == self._last_taken:
                return None
            self._last_taken = self._latest.sequence
            return self._latest

    def _fetch(self) -> bytes:
        if not _valid_http_url(self.url):
            raise DecoderError("Invalid aviation image URL")
        headers = {"User-Agent": USER_AGENT, "Accept": "image/*"}
        headers.update(self.headers)
        req = urllib.request.Request(self.url, headers=headers)
        with urllib.request.urlopen(req, timeout=self.timeout) as response:
            raw = response.read(MAX_IMAGE_BYTES + 1)
        if len(raw) > MAX_IMAGE_BYTES:
            raise DecoderError("Aviation camera image exceeds size limit")
        if not raw:
            raise DecoderError("Aviation camera returned an empty image")
        return raw

    def _decode_to_rgb(self, raw: bytes) -> bytes:
        try:
            from PIL import Image, ImageOps
        except Exception as exc:  # pragma: no cover - exercised only without Pillow
            raise DecoderError("Pillow is not installed for aviation camera images") from exc
        try:
            with Image.open(io.BytesIO(raw)) as source:
                image = ImageOps.exif_transpose(source).convert("RGB")
                resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS", Image.BILINEAR)
                fitted = ImageOps.contain(image, (self.width, self.height), resample)
                canvas = Image.new("RGB", (self.width, self.height), (0, 0, 0))
                canvas.paste(fitted, ((self.width - fitted.width) // 2, (self.height - fitted.height) // 2))
                return canvas.tobytes()
        except Exception as exc:
            raise DecoderError(f"Aviation camera image could not be decoded: {exc}") from exc

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                raw = self._fetch()
                rgb = self._decode_to_rgb(raw)
            except Exception as exc:
                message = str(exc) or type(exc).__name__
                self._error = message
                self._ended = True
                record_feed_error(self.url, message)
                return
            with self._lock:
                self._sequence += 1
                self._latest = DecodedFrame(
                    timestamp=time.monotonic(),
                    rgb=rgb,
                    width=self.width,
                    height=self.height,
                    sequence=self._sequence,
                )
                self._ever_produced = True
            clear_feed_error(self.url)
            if self._stop.wait(self.refresh_seconds):
                return

    def start(self) -> None:
        if not pil_available():
            self._error = "Pillow is not installed for aviation camera images"
            self._ended = True
            raise DecoderError(self._error)
        self._stop.clear()
        self._ended = False
        self._thread = threading.Thread(target=self._run, name="catflix-aviation-camera", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        thread = self._thread
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=0.5)
        self._ended = True


# Official YouTube channel streams page for the shared Chromium URL handler.
# It is a listing page, not a directly playable or continuously online feed.
AVIATION_YOUTUBE_STREAMS_URL = "https://www.youtube.com/@Flightradar24DotCom/streams"


def aviation_youtube_target():
    """Return the validated official aviation streams target, if supported."""
    from youtube_official import parse_youtube_target
    return parse_youtube_target(AVIATION_YOUTUBE_STREAMS_URL)

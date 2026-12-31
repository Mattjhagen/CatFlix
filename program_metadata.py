"""Dynamic, source-backed program metadata and EPG providers.

This module extends the Midnight Elite channel metadata without inventing
program information.  Every result carries a verification state:

* ``verified`` - an official schedule/event or local catalog entry backs it.
* ``verified_stream`` - the actual selected live stream title is shown; no
  scheduled program is claimed.
* ``estimated`` - the existing MattFlix placeholder schedule backs it.
* ``unavailable`` - no usable source exists right now.
* ``pending`` - an asynchronous refresh is still running.

Network refreshes run in daemon threads and never block navigation or paint.
Results and artwork are cached privately on disk.
"""

from __future__ import annotations

import copy
import hashlib
import html
import json
import os
import queue
import re
import threading
import time
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

NASA_LIVE_STREAMS_API = "https://plus.nasa.gov/wp-json/nasaplus/v1/live-streams"
NASA_SCHEDULED_API = "https://plus.nasa.gov/wp-json/wp/v2/scheduled_video?per_page=20"
NASA_SOURCE_PAGE = "https://www.nasa.gov/live/"
NASA_KEY = "earth_from_space"

DEFAULT_TTL = 240.0
NEGATIVE_RETRY_SECONDS = 45.0
MAX_ARTWORK_BYTES = 2_000_000
MAX_CACHE_BYTES = 3_000_000

_TAG_RE = re.compile(r"<[^>]+>")
_SPACE_RE = re.compile(r"\s+")

LIVE_GENRES = {
    "capitol_live": "Government / Public Affairs",
    "wildlife_live": "Nature / Wildlife",
    "omaha_live": "Weather / Skycam",
    "earth_from_space": "Space / Mission",
    "aviation_live": "Aviation / Live",
}

LIVE_SOURCES = {
    "capitol_live": "US House Clerk / US Senate official live feeds",
    "wildlife_live": "HDOnTap official wildlife camera page",
    "omaha_live": "KETV NewsWatch 7 Skycam Network",
    "earth_from_space": "NASA+ official live-stream and scheduled-video APIs",
    "aviation_live": "Aviation live source resolver",
}

VERIFIED_LABELS = {
    "verified": "Verified",
    "verified_stream": "Verified stream title",
    "estimated": "Estimated",
    "unavailable": "Unavailable",
    "pending": "Loading",
}


def clean_text(value: Any, limit: int = 400) -> str:
    text = html.unescape(_TAG_RE.sub(" ", str(value or "")))
    return _SPACE_RE.sub(" ", text.replace("\r", " ").replace("\n", " ")).strip()[:limit]


def _rendered(value: Any) -> str:
    if isinstance(value, Mapping):
        value = value.get("rendered") or value.get("raw") or ""
    return clean_text(value)


def verified_label(status: Any) -> str:
    return VERIFIED_LABELS.get(str(status or "").strip().lower(), "Unavailable")


def freshness_label(freshness_ts: Any, now: Any = None, verified: str = "") -> str:
    if str(verified or "") == "estimated":
        return "Estimated by local schedule"
    if str(verified or "") == "pending":
        return "Refreshing in background"
    try:
        stamp = float(freshness_ts or 0.0)
    except (TypeError, ValueError):
        stamp = 0.0
    if stamp <= 0.0:
        return "Freshness unavailable"
    current = time.time() if now is None else float(now)
    age = max(0, int(current - stamp))
    if age < 10:
        return "Updated just now"
    if age < 60:
        return f"Updated {age}s ago"
    if age < 3600:
        return f"Updated {max(1, age // 60)} min ago"
    if age < 86400:
        return f"Updated {age // 3600}h ago"
    return "Updated " + time.strftime("%Y-%m-%d", time.localtime(stamp))


def format_time_range(start_ts: Any, end_ts: Any) -> str:
    try:
        start = float(start_ts or 0.0)
        end = float(end_ts or 0.0)
    except (TypeError, ValueError):
        return ""
    if start <= 0.0 or end <= start:
        return ""
    return (
        time.strftime("%I:%M %p", time.localtime(start)).lstrip("0")
        + " - "
        + time.strftime("%I:%M %p", time.localtime(end)).lstrip("0")
    )


def timing_labels(info: Mapping[str, Any], now: Any) -> Tuple[str, str, str]:
    """Return ``(start_end, elapsed, remaining)`` honest labels."""
    try:
        start = float(info.get("start_ts") or 0.0)
        end = float(info.get("end_ts") or 0.0)
    except (TypeError, ValueError):
        start, end = 0.0, 0.0
    current = float(now)
    start_end = format_time_range(start, end)
    if start <= 0.0 or end <= start:
        return start_end, "Elapsed unavailable", "Remaining unavailable"
    if current < start:
        return start_end, "Not started", f"Starts in {max(1, int((start - current) // 60))} min"
    if current >= end:
        return start_end, "Ended", "Ended"
    elapsed_min = max(0, int((current - start) // 60))
    remain_min = max(0, int((end - current + 59) // 60))
    return start_end, f"{elapsed_min} min elapsed", f"{remain_min} min left"


def default_info() -> Dict[str, Any]:
    return {
        "title": "",
        "description": "",
        "channel_number": "",
        "channel_name": "",
        "artwork": "",
        "artwork_url": "",
        "start_ts": None,
        "end_ts": None,
        "genre": "",
        "rating": "",
        "season": None,
        "episode": None,
        "live_status": "UNKNOWN",
        "upcoming": [],
        "source": "",
        "freshness_ts": 0.0,
        "verified": "unavailable",
        "status_note": "",
        "event_url": "",
        "people": "",
    }


def _artwork_hash(url: str) -> str:
    return hashlib.sha256(str(url).encode("utf-8", "replace")).hexdigest()[:20]


def _atomic_write(path: str, data: bytes, mode: int = 0o600) -> bool:
    try:
        parent = os.path.dirname(os.path.abspath(path))
        if parent:
            os.makedirs(parent, mode=0o700, exist_ok=True)
        tmp = f"{path}.tmp.{os.getpid()}.{threading.get_ident()}"
        with open(tmp, "wb") as handle:
            handle.write(data)
        try:
            os.chmod(tmp, mode)
        except OSError:
            pass
        os.replace(tmp, path)
        return True
    except OSError:
        return False


def _read_json(path: str) -> Any:
    try:
        if os.path.getsize(path) > MAX_CACHE_BYTES:
            return None
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError, TypeError):
        return None


def _write_json(path: str, payload: Any) -> bool:
    try:
        data = (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8")
    except (TypeError, ValueError):
        return False
    return _atomic_write(path, data)


# ---------------------------------------------------------------------------
# NASA official event schedule


def parse_nasa_events(scheduled: Any, now: Optional[float] = None) -> List[Dict[str, Any]]:
    """Parse NASA+ scheduled-video entries into wall-clock events.

    Only entries with a real title and valid start/end timestamps are used.
    """
    current = time.time() if now is None else float(now)
    events: List[Dict[str, Any]] = []
    if not isinstance(scheduled, list):
        return events
    for event in scheduled:
        if not isinstance(event, Mapping):
            continue
        title = _rendered(event.get("title"))
        meta = event.get("meta") or {}
        if not title or not isinstance(meta, Mapping):
            continue
        try:
            start = float(meta.get("first_aired_date") or 0.0)
            end = float(meta.get("end_aired_date") or 0.0)
        except (TypeError, ValueError):
            continue
        if start <= 0.0 or end <= start:
            continue
        description = _rendered(event.get("content"))
        artwork_url = ""
        parsely = event.get("parsely") or {}
        pmeta = parsely.get("meta") if isinstance(parsely, Mapping) else {}
        if isinstance(pmeta, Mapping):
            artwork_url = str(pmeta.get("thumbnailUrl") or "")
            if not artwork_url and isinstance(pmeta.get("image"), Mapping):
                artwork_url = str(pmeta["image"].get("url") or "")
        people = ""
        if re.search(r"\bastronaut|\bcrew\b|\bmission specialist|\bcommander", description, re.IGNORECASE):
            people = "Astronaut / crew information is included in the official mission description."
        events.append({
            "title": title,
            "description": description[:1200],
            "start_ts": start,
            "end_ts": end,
            "artwork_url": artwork_url,
            "video_url": str(meta.get("video-url") or ""),
            "event_url": str(event.get("link") or ""),
            "people": people,
            "phase": "current" if start <= current < end else ("upcoming" if start >= current else "past"),
        })
    events.sort(key=lambda item: float(item["start_ts"]))
    return events


def _upcoming_events(events: Sequence[Mapping[str, Any]], now: float, limit: int = 5) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for event in events:
        start = float(event.get("start_ts") or 0.0)
        if start < now:
            continue
        rows.append({
            "title": str(event.get("title") or ""),
            "start_ts": start,
            "end_ts": float(event.get("end_ts") or 0.0),
            "source": "NASA+ official schedule",
            "verified": "verified",
        })
    return rows[:limit]


def build_nasa_metadata(
    events: Sequence[Mapping[str, Any]],
    sources: Sequence[Mapping[str, Any]],
    now: float,
    *,
    artwork_path: str = "",
) -> Dict[str, Any]:
    """Match official events to the current time and actual selected stream."""
    info = default_info()
    info.update({
        "channel_name": "Earth from Space",
        "channel_number": "35",
        "genre": "Space / Mission",
        "freshness_ts": float(now),
        "source": "NASA+ official scheduled-video and live-stream APIs",
    })
    current_event = next(
        (event for event in events if float(event["start_ts"]) <= now < float(event["end_ts"])),
        None,
    )
    selected_source = dict(sources[0]) if sources else None
    upcoming = _upcoming_events(events, now)
    info["upcoming"] = upcoming
    if current_event is not None:
        source_matches = bool(
            selected_source
            and current_event.get("video_url")
            and str(selected_source.get("url") or "") == str(current_event.get("video_url") or "")
        )
        info.update({
            "title": str(current_event.get("title") or ""),
            "description": str(current_event.get("description") or "Official NASA schedule entry. No description is included."),
            "start_ts": float(current_event["start_ts"]),
            "end_ts": float(current_event["end_ts"]),
            "artwork": artwork_path,
            "artwork_url": str(current_event.get("artwork_url") or ""),
            "event_url": str(current_event.get("event_url") or ""),
            "people": str(current_event.get("people") or ""),
            "live_status": "LIVE" if source_matches else "SCHEDULED EVENT",
            "verified": "verified",
            "status_note": (
                "Official NASA event matches the selected live stream."
                if source_matches
                else "Official NASA schedule event. The selected stream is not confirmed as this event, so it is not marked live."
            ),
        })
        return info
    if selected_source is not None:
        info.update({
            "title": str(selected_source.get("label") or "").strip() or "NASA live stream",
            "description": "Actual selected NASA stream title. No official NASA scheduled event matches the current time.",
            "live_status": "LIVE STREAM",
            "verified": "verified_stream",
            "status_note": "Stream title comes from the official NASA live-stream source.",
        })
        return info
    info.update({
        "title": "Programming unavailable",
        "description": "No official NASA live stream or current scheduled event is available.",
        "live_status": "UNAVAILABLE",
        "verified": "unavailable",
        "status_note": "NASA official APIs returned no usable live source or current event.",
    })
    return info


# ---------------------------------------------------------------------------
# Live channels and other official sources


def build_live_metadata(
    key: str,
    item: Mapping[str, Any],
    resolution: Any,
    now: float,
) -> Dict[str, Any]:
    info = default_info()
    info.update({
        "channel_name": str(item.get("name") or key),
        "channel_number": str(item.get("number") or ""),
        "genre": LIVE_GENRES.get(key, str(item.get("genres") or "Live")),
        "freshness_ts": float(now),
        "source": LIVE_SOURCES.get(key, str(item.get("provider") or "Official live source resolver")),
    })
    sources = list(getattr(resolution, "sources", ()) or ())
    status = str(getattr(resolution, "status", "") or "")
    summary = str(getattr(resolution, "source_summary", "") or "")
    if sources:
        label = str(getattr(sources[0], "label", "") or "").strip()
        info.update({
            "title": label or "Official live stream",
            "description": "Actual live source title. No broadcaster program schedule is available for this stream.",
            "live_status": "LIVE STREAM",
            "verified": "verified_stream",
            "status_note": "Verified live source title. Program title is not invented.",
            "source": LIVE_SOURCES.get(key, summary or str(item.get("provider") or "Official live source resolver")),
        })
        return info
    info.update({
        "title": "Programming unavailable",
        "description": status or summary or "No official live source is available right now.",
        "live_status": "UNAVAILABLE",
        "verified": "unavailable",
        "status_note": "Official live source resolver returned no usable stream.",
    })
    return info


# ---------------------------------------------------------------------------
# Local Cinema / Virtual TV metadata and schedule


def _clean_media_title(value: Any) -> str:
    text = str(value or "Untitled").replace("\uf020", "'")
    text = re.sub(r"\s+\d{2,6}\s+\d{3,4}p\s*$", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s+\d{2,6}(?=\s+S\d+E\d+)", "", text, flags=re.IGNORECASE)
    try:
        from cinema import clean_display_title

        cleaned = clean_display_title(text)
        if cleaned:
            text = cleaned
    except Exception:
        pass
    text = _SPACE_RE.sub(" ", text).strip()
    return text or "Untitled"


def _local_artwork_path(metadata_service: Any, record: Any) -> str:
    """Use only an artwork file that is already in the private cache."""
    if record is None:
        return ""
    if str(getattr(record, "source", "")) == "synthetic":
        try:
            return str(metadata_service.artwork_path(record, "poster") or "")
        except Exception:
            return ""
    cache_dir = getattr(metadata_service, "cache_dir", None)
    if not cache_dir:
        # Test or alternate metadata services may expose an already-local path.
        try:
            return str(metadata_service.artwork_path(record, "poster") or "")
        except Exception:
            return ""
    remote = str(getattr(record, "poster_path", "") or "")
    if not remote:
        return ""
    if not remote.startswith("/"):
        safe = re.sub(r"[^A-Za-z0-9_.-]", "_", remote)
        local = os.path.join(cache_dir, "artwork", safe)
        return local if os.path.isfile(local) else ""
    dest = os.path.join(
        cache_dir, "artwork",
        hashlib.sha256(f"poster:{remote}".encode("utf-8")).hexdigest() + ".img",
    )
    return dest if os.path.isfile(dest) and os.path.getsize(dest) > 0 else ""


def _lookup_movie_metadata(movie: Any, metadata_service: Any) -> Tuple[Any, str, str]:
    """Read cached local metadata only; never start a blocking network request."""
    if metadata_service is None:
        return None, "", ""
    try:
        if getattr(metadata_service, "configured", False) and str(getattr(movie, "source", "")) != "synthetic":
            entry = metadata_service.match_for(movie) if hasattr(metadata_service, "match_for") else None
            if not entry or not int(entry.get("tmdb_id") or 0):
                return None, "", ""
            kind = str(entry.get("media_type") or "movie")
            key = f"/{kind}/{int(entry['tmdb_id'])}?" + urllib.parse.urlencode(
                {"append_to_response": "videos,credits", "language": "en-US"}
            )
            cache_get = getattr(metadata_service, "_cache_get", None)
            if callable(cache_get) and cache_get(key) is None:
                return None, "", ""
        lookup = metadata_service.lookup(movie)
        record = getattr(lookup, "record", None)
    except Exception:
        record = None
    artwork = _local_artwork_path(metadata_service, record) if record is not None else ""
    title = ""
    if record is not None:
        title = clean_text(getattr(record, "display_title", "") or getattr(record, "title", ""), 160)
    return record, artwork, title


def _movie_info(
    movie: Any,
    *,
    metadata_service: Any,
    start_ts: Optional[float] = None,
    end_ts: Optional[float] = None,
    now: Optional[float] = None,
) -> Dict[str, Any]:
    record, artwork, meta_title = _lookup_movie_metadata(movie, metadata_service)
    title = meta_title or _clean_media_title(getattr(movie, "title", ""))
    overview = clean_text(getattr(record, "overview", ""), 1200) if record is not None else ""
    rating = ""
    if record is not None:
        try:
            value = float(getattr(record, "rating", 0.0) or 0.0)
        except (TypeError, ValueError):
            value = 0.0
        if value > 0.0:
            rating = f"{value:.1f}"
    genres = tuple(getattr(record, "genres", ()) or ()) if record is not None else ()
    if not genres:
        genres = tuple(str(value) for value in (getattr(movie, "genres", ()) or ()))
    season = getattr(movie, "season", 0) or None
    episode = getattr(movie, "episode", 0) or None
    if record is not None and (season or getattr(movie, "media_kind", "movie") == "episode"):
        try:
            raw_ep = record.episode(int(season or 1), int(episode or 0)) if episode else None
            if raw_ep and raw_ep.get("overview"):
                overview = clean_text(raw_ep.get("overview"), 1200)
        except Exception:
            pass
    meta_parts = ["Local Cinema catalog + wall-clock schedule"]
    if record is not None and str(getattr(record, "source", "")) == "tmdb":
        meta_parts.append("TMDB metadata (cached)")
    elif record is not None:
        meta_parts.append("local metadata")
    return {
        "title": title,
        "description": overview or "No synopsis is available in the local catalog for this title.",
        "artwork": artwork,
        "artwork_url": "",
        "start_ts": start_ts,
        "end_ts": end_ts,
        "genre": ", ".join(str(value) for value in genres[:3]),
        "rating": rating,
        "season": season,
        "episode": episode,
        "live_status": "PRERECORDED",
        "source": " / ".join(meta_parts),
        "verified": "verified",
        "freshness_ts": float(time.time() if now is None else now),
        "status_note": "Local catalog title and deterministic wall-clock schedule.",
    }


def build_cinema_metadata(
    key: str,
    item: Mapping[str, Any],
    service: Any,
    metadata_service: Any,
    now: float,
) -> Dict[str, Any]:
    info = default_info()
    info.update({
        "channel_name": str(item.get("name") or key),
        "channel_number": str(item.get("number") or ""),
        "freshness_ts": float(now),
        "source": "Local Cinema catalog + wall-clock schedule",
        "live_status": "UNAVAILABLE",
        "verified": "unavailable",
    })
    if service is None:
        info.update({
            "title": "Programming unavailable",
            "description": "Local Cinema catalog is not available.",
        })
        return info
    try:
        slot = service.slot_at(now, key)
    except Exception:
        slot = None
    if slot is None:
        status = ""
        try:
            status = str(service.virtual_channel_status(key, now) or "")
        except Exception:
            status = ""
        info.update({
            "title": "Programming unavailable",
            "description": clean_text(status, 500) or "No scheduled title is available for this channel.",
            "status_note": "No local catalog title matches this time.",
        })
        return info
    movie = getattr(slot, "movie", None)
    start = float(getattr(slot, "start_ts", now) or now)
    feature_end = float(getattr(slot, "feature_end_ts", 0.0) or getattr(slot, "end_ts", start + 1800) or start + 1800)
    detail = _movie_info(
        movie, metadata_service=metadata_service,
        start_ts=start, end_ts=feature_end, now=now,
    )
    for field in ("title", "description", "artwork", "artwork_url", "start_ts", "end_ts",
                  "genre", "rating", "season", "episode", "live_status", "source", "verified", "status_note"):
        info[field] = detail[field]
    upcoming: List[Dict[str, Any]] = []
    try:
        for next_slot in service.upcoming(now, 4, key):
            next_movie = getattr(next_slot, "movie", None)
            next_start = float(getattr(next_slot, "start_ts", 0.0) or 0.0)
            next_end = float(getattr(next_slot, "feature_end_ts", 0.0) or getattr(next_slot, "end_ts", 0.0) or 0.0)
            if next_movie is movie and abs(next_start - start) < 1.0:
                continue
            upcoming.append({
                "title": _clean_media_title(getattr(next_movie, "title", "")),
                "start_ts": next_start,
                "end_ts": next_end,
                "source": "Local Cinema catalog + wall-clock schedule",
                "verified": "verified",
            })
    except Exception:
        upcoming = []
    info["upcoming"] = upcoming[:4]
    return info


def build_original_metadata(
    key: str,
    item: Mapping[str, Any],
    program: Any,
    now: float,
    upcoming: Optional[Sequence[Mapping[str, Any]]] = None,
) -> Dict[str, Any]:
    """Metadata for original ASCII/ambient channels from the local schedule."""
    info = default_info()
    actual = bool(getattr(program, "actual", False))
    source = str(getattr(program, "source", "") or "placeholder")
    unavailable = source in ("cinema-empty", "virtual-unavailable")
    info.update({
        "title": str(getattr(program, "title", "") or item.get("name") or key),
        "description": str(getattr(program, "description", "") or item.get("tagline") or ""),
        "channel_name": str(item.get("name") or key),
        "channel_number": str(item.get("number") or ""),
        "start_ts": getattr(program, "start_ts", None),
        "end_ts": getattr(program, "end_ts", None),
        "genre": ", ".join(str(value) for value in str(item.get("genres") or "").split(",") if value.strip())[:80],
        "rating": "",
        "season": None,
        "episode": None,
        "live_status": "PRERECORDED" if item.get("category") == "cinema" else "UNKNOWN",
        "upcoming": list(upcoming or []),
        "source": "Local MattFlix schedule" if actual else "MattFlix estimated placeholder schedule",
        "freshness_ts": float(now),
        "verified": "unavailable" if unavailable else ("verified" if actual else "estimated"),
        "status_note": (
            "Program information is unavailable."
            if unavailable
            else ("Local schedule entry." if actual else "Estimated placeholder program, not a verified live program.")
        ),
    })
    return info


# ---------------------------------------------------------------------------
# Asynchronous cached service


class ProgramMetadataService:
    """Non-blocking metadata fetcher with private disk cache and providers."""

    def __init__(
        self,
        *,
        env: Optional[Mapping[str, str]] = None,
        now_fn: Callable[[], float] = time.time,
        cache_path: Optional[str] = None,
        artwork_dir: Optional[str] = None,
        ttl: float = DEFAULT_TTL,
        live_resolver: Optional[Callable[[str], Any]] = None,
        nasa_loader: Optional[Callable[[float], Mapping[str, Any]]] = None,
        artwork_fetcher: Optional[Callable[[str, str], Optional[str]]] = None,
        cinema_service: Any = None,
        metadata_service: Any = None,
    ) -> None:
        source_env = dict(os.environ if env is None else env)
        default_cache_root = source_env.get("XDG_CACHE_HOME") or os.path.join(
            os.path.expanduser("~"), ".cache"
        )
        self.cache_path = os.path.abspath(
            cache_path
            or source_env.get("CATFLIX_PROGRAM_METADATA_CACHE")
            or os.path.join(default_cache_root, "catflix", "program_metadata.json")
        )
        self.artwork_dir = os.path.abspath(
            artwork_dir
            or source_env.get("CATFLIX_PROGRAM_METADATA_ARTWORK_DIR")
            or os.path.join(os.path.dirname(self.cache_path), "program_artwork")
        )
        self.env = source_env
        self.now_fn = now_fn
        self.ttl = max(10.0, float(ttl))
        self.live_resolver = live_resolver
        self.nasa_loader = nasa_loader
        self.artwork_fetcher = artwork_fetcher
        self.cinema_service = cinema_service
        self.metadata_service = metadata_service
        self._lock = threading.RLock()
        self._inflight: set[str] = set()
        self._threads: List[threading.Thread] = []
        self._updates: "queue.Queue[str]" = queue.Queue()
        self._cache: Dict[str, Any] = {}
        raw = _read_json(self.cache_path)
        if isinstance(raw, Mapping):
            self._cache = {str(key): dict(value) for key, value in raw.items() if isinstance(value, Mapping)}
        self.last_error = ""

    # -- cache ---------------------------------------------------------------
    def _save_cache(self) -> None:
        with self._lock:
            snapshot = copy.deepcopy(self._cache)
        _write_json(self.cache_path, snapshot)

    def _cached(self, key: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            record = self._cache.get(key)
            if not isinstance(record, Mapping) or not isinstance(record.get("data"), Mapping):
                return None
            data = copy.deepcopy(dict(record["data"]))
            try:
                data["freshness_ts"] = float(record.get("fetched_at") or data.get("freshness_ts") or 0.0)
            except (TypeError, ValueError):
                data["freshness_ts"] = 0.0
            data["_cached"] = True
            return data

    def _store(self, key: str, data: Mapping[str, Any], fetched_at: float) -> None:
        with self._lock:
            self._cache[key] = {
                "fetched_at": float(fetched_at),
                "data": copy.deepcopy(dict(data)),
            }
        self._save_cache()

    def _stale(self, key: str, now: float) -> bool:
        with self._lock:
            record = self._cache.get(key)
            if not isinstance(record, Mapping):
                return True
            try:
                fetched_at = float(record.get("fetched_at") or 0.0)
            except (TypeError, ValueError):
                return True
            retry_at = float(record.get("retry_at") or 0.0)
            if retry_at > now:
                return False
            return now - fetched_at > self.ttl

    def poll(self) -> List[str]:
        """Return channel keys whose background metadata changed."""
        changed: List[str] = []
        while True:
            try:
                changed.append(self._updates.get_nowait())
            except queue.Empty:
                break
        return changed

    def refreshing(self, key: str) -> bool:
        with self._lock:
            return key in self._inflight

    # -- public getters ------------------------------------------------------
    def get(
        self,
        key: str,
        *,
        item: Optional[Mapping[str, Any]] = None,
        now: Optional[float] = None,
        refresh: bool = True,
    ) -> Dict[str, Any]:
        """Return cached metadata immediately and schedule a background refresh."""
        current = self.now_fn() if now is None else float(now)
        data = self._cached(key)
        if refresh and self._stale(key, current):
            self._start_refresh(key, dict(item or {}), current)
        if data is not None:
            return data
        pending = default_info()
        pending.update({
            "title": "Loading program information...",
            "description": "",
            "channel_name": str((item or {}).get("name") or key),
            "channel_number": str((item or {}).get("number") or ""),
            "source": LIVE_SOURCES.get(key, "Source metadata"),
            "freshness_ts": current,
            "verified": "pending",
            "live_status": "UNKNOWN",
            "status_note": "Source metadata refresh is running in the background.",
        })
        return pending

    def _start_refresh(self, key: str, item: Dict[str, Any], now: float) -> None:
        with self._lock:
            if key in self._inflight:
                return
            self._inflight.add(key)
        def worker() -> None:
            try:
                self._refresh_worker(key, item, now)
            finally:
                with self._lock:
                    self._threads = [entry for entry in self._threads if entry.is_alive()]

        thread = threading.Thread(
            target=worker,
            name=f"program-metadata-{key}",
            daemon=True,
        )
        with self._lock:
            self._threads.append(thread)
        thread.start()

    def wait_idle(self, timeout: float = 2.0) -> None:
        """Wait briefly for background refresh threads to finish (used at shutdown)."""
        deadline = time.monotonic() + max(0.0, float(timeout))
        with self._lock:
            threads = [entry for entry in self._threads if entry.is_alive()]
        for thread in threads:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            thread.join(remaining)

    def refresh_sync(self, key: str, *, item: Optional[Mapping[str, Any]] = None, now: Optional[float] = None) -> Dict[str, Any]:
        """Synchronous refresh used by tests and explicit refresh paths."""
        current = self.now_fn() if now is None else float(now)
        data = self._build_provider(key, dict(item or {}), current)
        self._store(key, data, current)
        return self._cached(key) or data

    def _refresh_worker(self, key: str, item: Dict[str, Any], now: float) -> None:
        try:
            data = self._build_provider(key, item, now)
            self._store(key, data, self.now_fn())
        except Exception as exc:
            self.last_error = f"{type(exc).__name__}: {exc}"[:200]
            failed = default_info()
            failed.update({
                "title": "Programming unavailable",
                "description": "The metadata source did not answer. Cached data is used when available.",
                "channel_name": str(item.get("name") or key),
                "channel_number": str(item.get("number") or ""),
                "source": LIVE_SOURCES.get(key, "Source metadata"),
                "freshness_ts": self.now_fn(),
                "verified": "unavailable",
                "live_status": "UNAVAILABLE",
                "status_note": "Background metadata refresh failed.",
            })
            with self._lock:
                self._cache[key] = {
                    "fetched_at": self.now_fn(),
                    "retry_at": self.now_fn() + NEGATIVE_RETRY_SECONDS,
                    "data": failed,
                }
            self._save_cache()
        finally:
            with self._lock:
                self._inflight.discard(key)
            self._updates.put(key)

    def _build_provider(self, key: str, item: Mapping[str, Any], now: float) -> Dict[str, Any]:
        if key == NASA_KEY:
            return self._fetch_nasa(key, item, now)
        category = str(item.get("category") or "")
        if category == "live" or key in LIVE_SOURCES:
            return self._fetch_live(key, item, now)
        if category == "cinema":
            return build_cinema_metadata(key, item, self.cinema_service, self.metadata_service, now)
        raise RuntimeError("No asynchronous provider for channel")

    def _fetch_nasa(self, key: str, item: Mapping[str, Any], now: float) -> Dict[str, Any]:
        if self.nasa_loader is not None:
            payload = self.nasa_loader(now)
            events = list(payload.get("events") or []) if isinstance(payload, Mapping) else []
            sources = list(payload.get("sources") or []) if isinstance(payload, Mapping) else []
            info = build_nasa_metadata(events, sources, now)
            info["channel_name"] = str(item.get("name") or info.get("channel_name") or "Earth from Space")
            info["channel_number"] = str(item.get("number") or info.get("channel_number") or "35")
            return self._attach_artwork(info, self.artwork_fetcher)
        import live_sources

        events: List[Dict[str, Any]] = []
        sources: List[Dict[str, Any]] = []
        scheduled = live_sources._http_json(NASA_SCHEDULED_API, timeout=5.0)  # read-only public API
        events = parse_nasa_events(scheduled, now)
        resolution = live_sources.resolve_channel_sources(key)
        for source in getattr(resolution, "sources", ()) or ():
            sources.append({
                "url": str(getattr(source, "url", "") or ""),
                "label": str(getattr(source, "label", "") or ""),
            })
        info = build_nasa_metadata(events, sources, now)
        info["channel_name"] = str(item.get("name") or info.get("channel_name") or "Earth from Space")
        info["channel_number"] = str(item.get("number") or info.get("channel_number") or "35")
        return self._attach_artwork(info, self.artwork_fetcher)

    def _fetch_live(self, key: str, item: Mapping[str, Any], now: float) -> Dict[str, Any]:
        if self.live_resolver is not None:
            resolution = self.live_resolver(key)
        else:
            import live_sources

            resolution = live_sources.resolve_channel_sources(key)
        return build_live_metadata(key, item, resolution, now)

    # -- artwork -------------------------------------------------------------
    def _attach_artwork(
        self,
        info: Dict[str, Any],
        fetcher: Optional[Callable[[str, str], Optional[str]]],
    ) -> Dict[str, Any]:
        url = str(info.get("artwork_url") or "")
        if not url or str(info.get("artwork") or ""):
            return info
        target = os.path.join(self.artwork_dir, _artwork_hash(url) + ".img")
        if os.path.isfile(target) and os.path.getsize(target) > 0:
            info["artwork"] = target
            return info
        if fetcher is not None:
            try:
                path = fetcher(url, target)
            except Exception:
                path = None
        else:
            path = download_artwork(url, target)
        if path and os.path.isfile(path):
            info["artwork"] = path
        return info

    # -- local cinema --------------------------------------------------------
    def get_cinema(
        self,
        key: str,
        item: Mapping[str, Any],
        *,
        now: Optional[float] = None,
        selected_program: Any = None,
    ) -> Dict[str, Any]:
        """Build local Cinema/Virtual TV metadata without network access."""
        current = self.now_fn() if now is None else float(now)
        info = build_cinema_metadata(
            key, item, self.cinema_service, self.metadata_service, current,
        )
        service = self.cinema_service
        title_hint = str(getattr(selected_program, "title", "") or "") if selected_program is not None else ""
        if service is not None and title_hint:
            try:
                movie = next(
                    (candidate for candidate in service.movies()
                     if _clean_media_title(getattr(candidate, "title", "")).lower() == title_hint.lower()),
                    None,
                )
            except Exception:
                movie = None
            if movie is not None and title_hint.lower() != str(info.get("title", "")).lower():
                start = getattr(selected_program, "start_ts", None)
                end = getattr(selected_program, "end_ts", None)
                detail = _movie_info(
                    movie, metadata_service=self.metadata_service,
                    start_ts=float(start) if start else None,
                    end_ts=float(end) if end else None,
                    now=current,
                )
                for field in ("title", "description", "artwork", "artwork_url", "start_ts", "end_ts",
                              "genre", "rating", "season", "episode", "live_status", "source", "verified", "status_note"):
                    info[field] = detail[field]
        info["channel_name"] = str(item.get("name") or key)
        info["channel_number"] = str(item.get("number") or "")
        return info


def download_artwork(url: str, target: str, *, timeout: float = 3.0) -> Optional[str]:
    """Download one official event image into the private cache."""
    try:
        request = urllib.request.Request(
            url,
            headers={"User-Agent": "MattFlix/2.7 (program metadata artwork cache)"},
        )
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = response.read(MAX_ARTWORK_BYTES + 1)
        if not data or len(data) > MAX_ARTWORK_BYTES:
            return None
        if _atomic_write(target, data, 0o600):
            return target
    except Exception:
        return None
    return None

"""Smart Downloads and discovery for Midnight Elite.

This module integrates the existing On Demand recommendation engine with the
guarded local acquisition queue.  It starts in approval-only mode, only accepts
owner-approved local import sources, never bypasses DRM/access controls, and
never writes to the R510 library.  Discovery can use a configured TMDB
credential or an injected/offline discovery catalog; optional Ollama assistance
is local and disabled by default.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import re
import shutil
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from acquisition import (
    ALLOWED_EXTENSIONS,
    INCOMPLETE_SUFFIXES,
    AcquisitionQueue,
    AcquisitionTask,
    default_sources_path,
)

SMART_DOWNLOAD_TABS: Tuple[Tuple[str, str], ...] = (
    ("discover", "DISCOVER"),
    ("recommended", "RECOMMENDED"),
    ("queue", "DOWNLOAD QUEUE"),
    ("active", "ACTIVE DOWNLOADS"),
    ("completed", "COMPLETED"),
    ("failed", "FAILED"),
    ("settings", "SETTINGS"),
)
SMART_DOWNLOAD_TAB_KEYS = tuple(key for key, _label in SMART_DOWNLOAD_TABS)
QUALITY_OPTIONS = ("720p", "1080p", "4k")
QUALITY_RANK = {"720p": 1, "1080p": 2, "4k": 3}
STORAGE_OPTIONS = (0, 5, 10, 20, 50)
MIN_FREE_OPTIONS = (0, 512 * 1024 * 1024, 1 * 1024 ** 3, 2 * 1024 ** 3, 5 * 1024 ** 3)
BANDWIDTH_OPTIONS = (0, 2, 5, 10, 20)  # Mbps
DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"
DEFAULT_OLLAMA_MODEL = "llama3.2"


def _atomic_json(path: str, data: Mapping[str, Any]) -> bool:
    try:
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, mode=0o700, exist_ok=True)
        tmp = f"{path}.tmp.{os.getpid()}.{threading.get_ident()}"
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2, sort_keys=True)
            handle.write("\n")
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, path)
        return True
    except OSError:
        return False


def _load_json(path: str) -> Any:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError, TypeError):
        return None


def _norm_key(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").lower()).strip()


def _token_key(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value or "").lower())


def sanitize_media_filename(filename: Any) -> str:
    """Return a safe basename or raise ValueError for unsafe media names."""
    raw = str(filename or "").replace("\\", "/").strip()
    name = raw.split("/")[-1].strip()
    if not name or name in (".", "..") or name.startswith("."):
        raise ValueError("A safe filename is required")
    if any(ch in name for ch in ("\x00", "\n", "\r", "\t")):
        raise ValueError("Filename contains invalid characters")
    ext = os.path.splitext(name)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValueError("Unsupported media file type")
    low = name.lower()
    if any(low.endswith(suffix) for suffix in INCOMPLETE_SUFFIXES):
        raise ValueError("Incomplete files cannot be requested")
    return name


def detect_quality(filename: Any) -> str:
    text = str(filename or "").lower()
    if "2160p" in text or "4k" in text or "uhd" in text:
        return "4k"
    if "1080p" in text:
        return "1080p"
    if "720p" in text:
        return "720p"
    return ""


def format_bytes(value: Any) -> str:
    try:
        size = max(0.0, float(value or 0.0))
    except (TypeError, ValueError):
        size = 0.0
    if size < 1024:
        return f"{int(size)} B"
    for unit in ("KB", "MB", "GB", "TB"):
        size /= 1024.0
        if size < 1024 or unit == "TB":
            return f"{size:.1f} {unit}"
    return f"{size:.1f} TB"


def format_eta(seconds: Any) -> str:
    if seconds is None:
        return "--:--"
    try:
        value = max(0, int(float(seconds)))
    except (TypeError, ValueError):
        return "--:--"
    if value >= 3600:
        return f"{value // 3600}:{(value % 3600) // 60:02d}:{value % 60:02d}"
    return f"{value // 60}:{value % 60:02d}"


@dataclasses.dataclass
class DownloadSettings:
    mode: str = "approval"
    quality: str = "1080p"
    max_storage_bytes: int = 0
    min_free_bytes: int = 2 * 1024 ** 3
    schedule: str = "anytime"
    overnight_start: int = 23
    overnight_end: int = 6
    bandwidth_kbps: int = 0
    staging_dir: str = ""
    ollama_enabled: bool = False
    preferred_genres: Tuple[str, ...] = ()
    preferred_actors: Tuple[str, ...] = ()
    preferred_directors: Tuple[str, ...] = ()

    def to_dict(self) -> Dict[str, Any]:
        data = dataclasses.asdict(self)
        for key in ("preferred_genres", "preferred_actors", "preferred_directors"):
            data[key] = list(self.preferred_genres if key == "preferred_genres" else self.preferred_actors if key == "preferred_actors" else self.preferred_directors)
        return data

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "DownloadSettings":
        base = cls()
        values: Dict[str, Any] = {}
        for field in dataclasses.fields(cls):
            if field.name not in raw:
                continue
            value = raw.get(field.name)
            default = field.default
            try:
                if isinstance(default, bool):
                    values[field.name] = bool(value)
                elif isinstance(default, int):
                    values[field.name] = max(0, int(value)) if field.name != "overnight_start" and field.name != "overnight_end" else int(value) % 24
                elif isinstance(default, tuple):
                    values[field.name] = tuple(str(item) for item in (value or ()) if str(item or "").strip())
                else:
                    values[field.name] = str(value if value is not None else default)
            except (TypeError, ValueError):
                pass
        settings = base
        for name, value in values.items():
            setattr(settings, name, value)
        if settings.mode not in ("approval", "automatic"):
            settings.mode = "approval"
        settings.quality = settings.quality if settings.quality in QUALITY_OPTIONS else "1080p"
        settings.schedule = settings.schedule if settings.schedule in ("anytime", "overnight") else "anytime"
        return settings


class SmartDownloadsManager:
    """Discovery, approval queue, download control and settings owner."""

    def __init__(
        self,
        *,
        ondemand: Any = None,
        metadata_service: Any = None,
        env: Optional[Mapping[str, str]] = None,
        sources: Optional[Sequence[Mapping[str, Any]]] = None,
        sources_path: Optional[str] = None,
        downloads_dir: Optional[str] = None,
        staging_dir: Optional[str] = None,
        library_dir: Optional[str] = None,
        discovery_catalog: Optional[Sequence[Mapping[str, Any]]] = None,
        discover_provider: Optional[Callable[[], Sequence[Mapping[str, Any]]]] = None,
        tmdb_client: Any = None,
        catalog_refresh: Optional[Callable[[str], Any]] = None,
        metadata_lookup: Optional[Callable[[AcquisitionTask, str], Any]] = None,
        ollama_transport: Optional[Callable[[str, Dict[str, Any]], Any]] = None,
        ollama_url: str = "",
        ollama_model: str = "",
        now_fn: Optional[Callable[[], float]] = None,
    ) -> None:
        self.env = dict(os.environ if env is None else env)
        self.ondemand = ondemand
        self.metadata_service = metadata_service or getattr(ondemand, "metadata_service", None)
        self.discovery_catalog = [dict(item) for item in (discovery_catalog or [])]
        self.discover_provider = discover_provider
        self.tmdb_client = tmdb_client
        self.catalog_refresh = catalog_refresh
        self.metadata_lookup = metadata_lookup
        self.ollama_transport = ollama_transport
        self.ollama_url = str(ollama_url or self.env.get("CATFLIX_OLLAMA_URL") or DEFAULT_OLLAMA_URL).rstrip("/")
        self.ollama_model = str(ollama_model or self.env.get("CATFLIX_OLLAMA_MODEL") or DEFAULT_OLLAMA_MODEL)
        self._now = now_fn or time.time

        base = downloads_dir or self.env.get("CATFLIX_DOWNLOADS_DIR") or os.path.join(
            os.path.expanduser("~"), ".cache", "catflix", "acquisition"
        )
        self.downloads_dir = os.path.abspath(base)
        self.queue_path = os.path.join(self.downloads_dir, "queue.json")
        self.settings_path = os.path.join(self.downloads_dir, "settings.json")
        self.discovery_cache_path = os.path.join(self.downloads_dir, "discovery.json")
        self.sources_path = os.path.abspath(
            sources_path or self.env.get("CATFLIX_DOWNLOAD_SOURCES")
            or self.env.get("CATFLIX_ACQUISITION_SOURCES") or default_sources_path()
        )
        self.library_dir = os.path.abspath(
            library_dir or self.env.get("CATFLIX_DOWNLOAD_LIBRARY_DIR")
            or self.env.get("CATFLIX_CINEMA_LOCAL_DIR")
            or os.path.join(os.path.expanduser("~"), ".local", "share", "catflix", "downloads", "library")
        )
        default_staging = os.path.join(self.downloads_dir, "staging")
        env_staging = staging_dir or self.env.get("CATFLIX_DOWNLOAD_STAGING_DIR") or default_staging
        self.settings = DownloadSettings()
        raw = _load_json(self.settings_path)
        if isinstance(raw, Mapping):
            self.settings = DownloadSettings.from_dict(raw)
        self.settings.staging_dir = os.path.abspath(self.settings.staging_dir or env_staging)
        if staging_dir:
            self.settings.staging_dir = os.path.abspath(staging_dir)
        self.queue = AcquisitionQueue(
            self.queue_path,
            sources_path=self.sources_path,
            staging_dir=self.settings.staging_dir,
            sources=sources,
            max_storage_bytes=self.settings.max_storage_bytes,
            max_bandwidth_kbps=self.settings.bandwidth_kbps,
            overnight_start=self.settings.overnight_start,
            overnight_end=self.settings.overnight_end,
        )
        self._apply_queue_settings()
        self._lock = threading.Lock()
        self._threads: Dict[str, threading.Thread] = {}
        self._run_started: Dict[str, float] = {}
        self._discovery: List[Dict[str, Any]] = []
        self._discovery_status = ""
        self._discovery_loaded = False
        self._metadata_matches: Dict[str, Dict[str, Any]] = {}
        self._ollama_result: Dict[str, Any] = {}
        self._profile_cache: Dict[str, List[Tuple[str, float]]] = {}
        self.discovery_source = "none"
        self.last_refresh_path = ""
        self.last_error = ""

    # ---------------------------------------------------------------- settings
    def _apply_queue_settings(self) -> None:
        self.queue.staging_dir = os.path.abspath(self.settings.staging_dir)
        self.queue.max_storage_bytes = max(0, int(self.settings.max_storage_bytes))
        self.queue.max_bandwidth_kbps = max(0, int(self.settings.bandwidth_kbps))
        self.queue.overnight_start = int(self.settings.overnight_start) % 24
        self.queue.overnight_end = int(self.settings.overnight_end) % 24

    def save_settings(self) -> bool:
        self._apply_queue_settings()
        return _atomic_json(self.settings_path, self.settings.to_dict())

    def set_mode(self, mode: str, *, owner_approval: bool = False) -> bool:
        """Switch acquisition mode. Automatic mode requires owner approval."""
        key = str(mode or "").strip().lower()
        if key not in ("approval", "automatic"):
            return False
        if key == "automatic" and not owner_approval:
            self.last_error = "OWNER APPROVAL REQUIRED FOR AUTOMATIC ACQUISITION"
            return False
        self.settings.mode = key
        self.save_settings()
        return True

    @property
    def automatic_enabled(self) -> bool:
        return self.settings.mode == "automatic"

    def toggle_automatic(self, *, owner_approval: bool = False) -> bool:
        if self.automatic_enabled:
            self.settings.mode = "approval"
            self.save_settings()
            return True
        return self.set_mode("automatic", owner_approval=owner_approval)

    def settings_rows(self) -> List[Dict[str, str]]:
        s = self.settings
        storage = "UNLIMITED" if s.max_storage_bytes <= 0 else format_bytes(s.max_storage_bytes)
        min_free = "NONE" if s.min_free_bytes <= 0 else format_bytes(s.min_free_bytes)
        bandwidth = "UNLIMITED" if s.bandwidth_kbps <= 0 else f"{s.bandwidth_kbps // 1000 or 1} Mbps"
        mode = "AUTOMATIC" if self.automatic_enabled else "APPROVAL ONLY"
        return [
            {"id": "mode", "label": "ACQUISITION MODE", "value": mode, "kind": "action",
             "description": "Approval only is the safe default. Enabling automatic acquisition needs explicit owner confirmation and still uses approved local sources only."},
            {"id": "quality", "label": "QUALITY PREFERENCE", "value": s.quality.upper(), "kind": "cycle",
             "description": "Prefer 720p, 1080p or 4K when an authorized source has that version. Falls back to the closest available authorized quality."},
            {"id": "storage_limit", "label": "STORAGE LIMIT", "value": storage, "kind": "cycle",
             "description": "Maximum total size of staged and imported downloads. Existing R510 media is never modified."},
            {"id": "min_free", "label": "MINIMUM FREE SPACE", "value": min_free, "kind": "cycle",
             "description": "Downloads fail safely before starting when the staging/library filesystem would drop below this free space."},
            {"id": "schedule", "label": "DOWNLOAD SCHEDULE", "value": s.schedule.upper(), "kind": "cycle",
             "description": f"Anytime or overnight window ({s.overnight_start:02d}:00-{s.overnight_end:02d}:00). Overnight tasks wait until the window opens."},
            {"id": "bandwidth", "label": "BANDWIDTH LIMIT", "value": bandwidth, "kind": "cycle",
             "description": "Optional copy-rate limit for authorized local imports. Unlimited uses full local disk speed."},
            {"id": "staging", "label": "STAGING DIRECTORY", "value": s.staging_dir, "kind": "static",
             "description": "Configurable local staging directory. Set CATFLIX_DOWNLOAD_STAGING_DIR or edit the private settings file; incomplete files never enter the library."},
            {"id": "ollama", "label": "LOCAL OLLAMA ASSIST", "value": "ON" if s.ollama_enabled else "OFF", "kind": "cycle",
             "description": f"Optional local Ollama at {self.ollama_url} suggests titles with explanations. No cloud service is used; disabled by default."},
        ]

    def cycle_setting(self, row_id: str, delta: int = 1) -> str:
        """Cycle one settings row and return a short status message."""
        s = self.settings
        step = 1 if delta >= 0 else -1
        if row_id == "quality":
            index = QUALITY_OPTIONS.index(s.quality) if s.quality in QUALITY_OPTIONS else 1
            s.quality = QUALITY_OPTIONS[(index + step) % len(QUALITY_OPTIONS)]
            self.save_settings()
            return f"QUALITY PREFERENCE: {s.quality.upper()}"
        if row_id == "storage_limit":
            current = (s.max_storage_bytes // (1024 ** 3)) if s.max_storage_bytes else 0
            values = list(STORAGE_OPTIONS)
            if current not in values:
                values.append(current)
                values.sort()
            index = values.index(current) if current in values else 0
            chosen = values[(index + step) % len(values)]
            s.max_storage_bytes = 0 if chosen == 0 else int(chosen * 1024 ** 3)
            self.save_settings()
            return f"STORAGE LIMIT: {'UNLIMITED' if chosen == 0 else f'{chosen} GB'}"
        if row_id == "min_free":
            values = list(MIN_FREE_OPTIONS)
            current = min(values, key=lambda item: abs(item - s.min_free_bytes))
            index = values.index(current)
            chosen = values[(index + step) % len(values)]
            s.min_free_bytes = int(chosen)
            self.save_settings()
            return f"MINIMUM FREE SPACE: {'NONE' if chosen == 0 else format_bytes(chosen)}"
        if row_id == "schedule":
            s.schedule = "overnight" if s.schedule == "anytime" else "anytime"
            self.save_settings()
            return f"DOWNLOAD SCHEDULE: {s.schedule.upper()}"
        if row_id == "bandwidth":
            current = max(0, int(round(s.bandwidth_kbps / 1000.0)))
            values = list(BANDWIDTH_OPTIONS)
            if current not in values:
                values.append(current)
                values.sort()
            index = values.index(current) if current in values else 0
            chosen = values[(index + step) % len(values)]
            s.bandwidth_kbps = int(chosen * 1000)
            self.save_settings()
            return f"BANDWIDTH LIMIT: {'UNLIMITED' if chosen == 0 else f'{chosen} Mbps'}"
        if row_id == "ollama":
            s.ollama_enabled = not s.ollama_enabled
            self.save_settings()
            return f"LOCAL OLLAMA ASSIST: {'ON' if s.ollama_enabled else 'OFF'}"
        return ""

    # ------------------------------------------------------------- media state
    def _state(self) -> Any:
        return getattr(self.ondemand, "state", None)

    def _media(self) -> List[Any]:
        if self.ondemand is None:
            return []
        try:
            return list(self.ondemand.all_media() or [])
        except Exception:
            return []

    def _info(self, movie: Any) -> Dict[str, Any]:
        if self.ondemand is None:
            return {}
        try:
            return dict(self.ondemand.info(movie) or {})
        except Exception:
            return {}

    def _record(self, movie: Any) -> Any:
        meta = self.metadata_service
        if meta is None:
            return None
        try:
            if hasattr(meta, "match_for") and meta.match_for(movie) is None:
                return None
            lookup = meta.lookup(movie)
            return getattr(lookup, "record", None)
        except Exception:
            return None

    def library_titles(self) -> set[str]:
        titles: set[str] = set()
        for movie in self._media():
            info = self._info(movie)
            for value in (getattr(movie, "title", ""), info.get("title", ""), getattr(movie, "series", ""), info.get("series", "")):
                key = _norm_key(value)
                if key:
                    titles.add(key)
        return titles

    def preference_profile(self) -> Dict[str, List[Tuple[str, float]]]:
        """Build genre, actor and director preferences from explicit local signals."""
        genres: Dict[str, float] = {}
        actors: Dict[str, float] = {}
        directors: Dict[str, float] = {}
        if self.ondemand is not None and hasattr(self.ondemand, "genre_affinity"):
            try:
                genres.update({str(k).lower(): float(v) for k, v in self.ondemand.genre_affinity().items()})
            except Exception:
                pass
        state = self._state()
        signal_ids: List[Tuple[str, float]] = []
        if state is not None:
            for attr, weight in (("favorites", 3.0), ("watchlist", 2.0), ("recent", 1.5)):
                try:
                    for movie_id in (getattr(state, attr, ()) or ()):
                        signal_ids.append((str(movie_id), weight))
                except Exception:
                    pass
            try:
                for movie_id in (getattr(state, "progress", {}) or {}).keys():
                    signal_ids.append((str(movie_id), 1.0))
            except Exception:
                pass
        for movie_id, weight in signal_ids:
            movie = None
            try:
                movie = self.ondemand.find(movie_id) if self.ondemand is not None else None
            except Exception:
                movie = None
            if movie is None:
                continue
            record = self._record(movie)
            if record is None:
                continue
            for actor, _character in (getattr(record, "cast", ()) or ())[:10]:
                key = str(actor or "").strip()
                if key:
                    actors[key] = actors.get(key, 0.0) + weight
            for director in (getattr(record, "directors", ()) or ()):
                key = str(director or "").strip()
                if key:
                    directors[key] = directors.get(key, 0.0) + weight
            for genre in (getattr(record, "genres", ()) or ()):
                key = str(genre or "").strip().lower()
                if key:
                    genres[key] = genres.get(key, 0.0) + weight
        for name in self.settings.preferred_genres:
            genres[name.lower()] = genres.get(name.lower(), 0.0) + 4.0
        for name in self.settings.preferred_actors:
            actors[name] = actors.get(name, 0.0) + 4.0
        for name in self.settings.preferred_directors:
            directors[name] = directors.get(name, 0.0) + 4.0

        def _sorted(values: Mapping[str, float], limit: int = 8) -> List[Tuple[str, float]]:
            rows = [(key, round(value, 2)) for key, value in values.items() if value > 0]
            rows.sort(key=lambda item: (-item[1], item[0].lower()))
            return rows[:limit]

        return {
            "genres": _sorted(genres),
            "actors": _sorted(actors),
            "directors": _sorted(directors),
        }

    # -------------------------------------------------------------- discovery
    def _normalize_entry(self, raw: Mapping[str, Any], default_source: str = "") -> Optional[Dict[str, Any]]:
        if not isinstance(raw, Mapping):
            return None
        title = str(raw.get("title") or raw.get("name") or "").strip()
        if not title:
            return None
        media_type = str(raw.get("media_type") or raw.get("kind") or "movie").lower()
        if media_type not in ("movie", "tv", "episode"):
            media_type = "movie"
        genres = [str(g).strip() for g in (raw.get("genres") or ()) if str(g).strip()]
        cast = [str(c[0] if isinstance(c, (list, tuple)) and c else c).strip() for c in (raw.get("cast") or ()) if str(c).strip()]
        directors = [str(d).strip() for d in (raw.get("directors") or ()) if str(d).strip()]
        try:
            year = int(raw.get("year") or 0)
        except (TypeError, ValueError):
            year = 0
        try:
            rating = float(raw.get("rating") or 0.0)
        except (TypeError, ValueError):
            rating = 0.0
        entry = {
            "key": str(raw.get("key") or f"{media_type}:{_token_key(title)}:{year}"),
            "title": title,
            "media_type": media_type,
            "year": year,
            "rating": rating,
            "genres": tuple(genres),
            "cast": tuple(cast),
            "directors": tuple(directors),
            "overview": str(raw.get("overview") or "").strip(),
            "poster": str(raw.get("poster") or "").strip(),
            "series": str(raw.get("series") or "").strip(),
            "season": int(raw.get("season") or 0 or 0),
            "episode": int(raw.get("episode") or 0 or 0),
            "tmdb_id": int(raw.get("tmdb_id") or 0 or 0),
            "source": str(raw.get("source") or default_source or "discovery").strip(),
            "filename": str(raw.get("filename") or "").strip(),
            "source_id": str(raw.get("source_id") or "").strip(),
            "in_library": bool(raw.get("in_library", False)),
            "reason": str(raw.get("reason") or "").strip(),
        }
        return entry

    def _tmdb_discover(self, limit: int = 30) -> List[Dict[str, Any]]:
        meta = self.metadata_service
        api: Optional[Callable[..., Any]] = None
        if self.tmdb_client is not None and hasattr(self.tmdb_client, "_request"):
            api = lambda path, params=None: self.tmdb_client._request(path, params or {})
        elif meta is not None and hasattr(meta, "configured") and bool(meta.configured) and hasattr(meta, "_api"):
            api = meta._api
        if api is None:
            return []
        genre_maps: Dict[str, Dict[int, str]] = {}
        entries: List[Dict[str, Any]] = []
        for media_type, endpoint in (("movie", "/genre/movie/list"), ("tv", "/genre/tv/list")):
            try:
                data = api(endpoint, {"language": "en-US"})
                rows = data.get("genres") if isinstance(data, Mapping) else []
                genre_maps[media_type] = {int(item["id"]): str(item.get("name") or "") for item in rows if isinstance(item, Mapping) and item.get("id")}
            except Exception:
                genre_maps[media_type] = {}
        for media_type, path in (("movie", "/discover/movie"), ("tv", "/discover/tv")):
            try:
                data = api(path, {
                    "language": "en-US", "sort_by": "popularity.desc",
                    "include_adult": "false", "page": 1, "vote_count.gte": 50,
                })
            except Exception as exc:
                self.last_error = f"DISCOVERY UNAVAILABLE: {type(exc).__name__}"
                continue
            rows = data.get("results") if isinstance(data, Mapping) else []
            for item in (rows if isinstance(rows, list) else []):
                if not isinstance(item, Mapping):
                    continue
                title = str(item.get("title") or item.get("name") or "").strip()
                if not title:
                    continue
                date = str(item.get("release_date") or item.get("first_air_date") or "")
                year = int(date[:4]) if date[:4].isdigit() else 0
                ids = item.get("genre_ids") if isinstance(item.get("genre_ids"), list) else []
                genres = [genre_maps.get(media_type, {}).get(int(gid), "") for gid in ids if str(gid).isdigit()]
                poster = str(item.get("poster_path") or "")
                entry = self._normalize_entry({
                    "title": title, "media_type": media_type, "year": year,
                    "rating": item.get("vote_average") or 0.0,
                    "genres": [g for g in genres if g],
                    "overview": item.get("overview") or "",
                    "tmdb_id": item.get("id") or 0,
                    "source": "tmdb",
                }, "tmdb")
                if entry is not None:
                    entries.append(entry)
                if len(entries) >= limit:
                    return entries
        return entries

    def refresh_discovery(self, limit: int = 40) -> List[Dict[str, Any]]:
        """Resolve external discovery titles and cache them privately."""
        raw: Sequence[Mapping[str, Any]] = []
        source = "none"
        status = ""
        if self.discovery_catalog:
            raw = self.discovery_catalog
            source = "catalog"
        elif self.discover_provider is not None:
            try:
                raw = self.discover_provider() or []
                source = "provider"
            except Exception as exc:
                raw = []
                source = "provider"
                status = f"DISCOVERY UNAVAILABLE: {type(exc).__name__}"
        else:
            entries = self._tmdb_discover(limit=limit)
            raw = entries
            source = "tmdb" if entries else "none"
            status = "" if entries else (self.last_error or "DISCOVERY UNAVAILABLE - SET TMDB CREDENTIAL")
        library = self.library_titles()
        try:
            profile = self.preference_profile()
        except Exception:
            profile = {}
        self._profile_cache = profile
        normalized: List[Dict[str, Any]] = []
        seen: set[str] = set()
        for item in raw:
            entry = self._normalize_entry(item, source)
            if entry is None:
                continue
            if entry["source"] in ("library", "local"):
                continue
            if _norm_key(entry["title"]) in library or _norm_key(entry["series"]) in library:
                entry["in_library"] = True
                continue
            key = f"{_norm_key(entry['title'])}|{entry['media_type']}"
            if key in seen:
                continue
            seen.add(key)
            entry["in_library"] = False
            if not entry.get("reason"):
                _score, reason = self._score_entry(entry, profile)
                entry["reason"] = reason
            normalized.append(entry)
        normalized.sort(key=lambda e: (-float(e.get("rating") or 0.0), str(e.get("title", "")).lower()))
        self._discovery = normalized[: max(1, int(limit))]
        self._discovery_status = status
        self.discovery_source = source
        self._discovery_loaded = True
        _atomic_json(self.discovery_cache_path, {
            "version": 1, "updated": self._now(), "source": source,
            "entries": self._discovery,
        })
        return list(self._discovery)

    def _ensure_discovery_loaded(self) -> None:
        if self._discovery_loaded:
            return
        self._discovery_loaded = True
        cached = _load_json(self.discovery_cache_path)
        if isinstance(cached, Mapping):
            self.discovery_source = str(cached.get("source") or "cache")
            rows = cached.get("entries") if isinstance(cached.get("entries"), list) else []
            self._discovery = [entry for entry in (self._normalize_entry(item, self.discovery_source) for item in rows) if entry is not None]
            return
        if self.discovery_catalog:
            self._discovery = []
            self.discovery_source = "catalog"

    def discover_entries(self) -> List[Dict[str, Any]]:
        """Titles outside the existing local library (cached until refresh)."""
        self._ensure_discovery_loaded()
        return [dict(entry) for entry in self._discovery if not entry.get("in_library")]

    def cached_preference_profile(self) -> Dict[str, List[Tuple[str, float]]]:
        return {key: list(rows) for key, rows in self._profile_cache.items()}

    def discovery_status(self) -> str:
        self._ensure_discovery_loaded()
        if self._discovery_status:
            return self._discovery_status
        if not self._discovery:
            return "NO DISCOVERY TITLES YET - PRESS R TO REFRESH"
        return f"{len(self._discovery)} TITLES OUTSIDE YOUR LIBRARY · SOURCE {self.discovery_source.upper()}"

    def _score_entry(self, entry: Mapping[str, Any], profile: Mapping[str, Sequence[Tuple[str, float]]]) -> Tuple[float, str]:
        genres = {str(g).lower() for g in entry.get("genres") or ()}
        cast = {str(a).lower() for a in entry.get("cast") or ()}
        directors = {str(d).lower() for d in entry.get("directors") or ()}
        best_score = 0.0
        reason = ""
        for name, weight in profile.get("genres", ()):
            if name.lower() in genres and weight > best_score:
                best_score = float(weight)
                reason = f"Because you like {name.title()}"
        for name, weight in profile.get("actors", ()):
            if name.lower() in cast and weight > best_score:
                best_score = float(weight)
                reason = f"Because you watch {name}"
        for name, weight in profile.get("directors", ()):
            if name.lower() in directors and weight > best_score:
                best_score = float(weight)
                reason = f"Directed by {name}"
        if not reason:
            reason = "Popular outside your library"
        try:
            rating = float(entry.get("rating") or 0.0)
        except (TypeError, ValueError):
            rating = 0.0
        return best_score * 10.0 + rating, reason

    def _followed_new_episodes(self, limit: int = 10) -> List[Dict[str, Any]]:
        if self.ondemand is None:
            return []
        state = self._state()
        followed: set[str] = set()
        if state is not None:
            for attr in ("favorites", "watchlist", "recent"):
                for movie_id in (getattr(state, attr, ()) or ()):
                    try:
                        movie = self.ondemand.find(str(movie_id))
                    except Exception:
                        movie = None
                    if movie is not None and str(getattr(movie, "media_kind", "")) == "episode":
                        series = str(getattr(movie, "series", "") or "").strip().lower()
                        if series:
                            followed.add(series)
            for movie_id in (getattr(state, "progress", {}) or {}).keys():
                try:
                    movie = self.ondemand.find(str(movie_id))
                except Exception:
                    movie = None
                if movie is not None and str(getattr(movie, "media_kind", "")) == "episode":
                    series = str(getattr(movie, "series", "") or "").strip().lower()
                    if series:
                        followed.add(series)
        rows: List[Dict[str, Any]] = []
        for series in sorted(followed):
            nxt = self._next_unwatched_episode(series)
            if nxt is None:
                continue
            info = self._info(nxt)
            series_name = str(getattr(nxt, "series", "") or info.get("series") or series).strip()
            movie_id = str(getattr(nxt, "movie_id", ""))
            rows.append({
                "key": f"episode:{movie_id}",
                "title": str(info.get("title") or getattr(nxt, "title", "")),
                "media_type": "episode",
                "series": series_name,
                "season": int(getattr(nxt, "season", 0) or 0),
                "episode": int(getattr(nxt, "episode", 0) or 0),
                "year": int(info.get("year") or 0),
                "rating": float(info.get("rating") or 0.0),
                "genres": tuple(info.get("genres") or ()),
                "overview": str(info.get("overview") or ""),
                "poster": str(info.get("poster") or ""),
                "in_library": True,
                "source": "library",
                "reason": f"New episode · followed series: {series_name}",
            })
            if len(rows) >= max(1, int(limit)):
                break
        return rows

    def _next_unwatched_episode(self, series_key: str) -> Any:
        episodes = []
        for movie in self._media():
            if str(getattr(movie, "media_kind", "")) != "episode":
                continue
            if str(getattr(movie, "series", "") or "").strip().lower() == series_key:
                episodes.append(movie)
        episodes.sort(key=lambda m: (
            int(getattr(m, "season", 0) or 0), int(getattr(m, "episode", 0) or 0),
            str(getattr(m, "title", "")).lower(), str(getattr(m, "movie_id", "")),
        ))
        for movie in episodes:
            try:
                entry = self.ondemand.progress_entry(movie) if self.ondemand is not None else {}
            except Exception:
                entry = {}
            if entry:
                try:
                    if entry.get("finished") or float(entry.get("position") or 0.0) >= 5.0:
                        continue
                except (TypeError, ValueError):
                    pass
            return movie
        return None

    def _series_first_episode(self, series_key: str) -> Any:
        episodes = []
        for movie in self._media():
            if str(getattr(movie, "media_kind", "")) != "episode":
                continue
            if str(getattr(movie, "series", "") or "").strip().lower() == series_key:
                episodes.append(movie)
        episodes.sort(key=lambda m: (
            int(getattr(m, "season", 0) or 0), int(getattr(m, "episode", 0) or 0),
            str(getattr(m, "title", "")).lower(), str(getattr(m, "movie_id", "")),
        ))
        return episodes[0] if episodes else None

    def recommended_entries(self, limit: int = 30) -> List[Dict[str, Any]]:
        """Integrated recommendations: local engine, new episodes and discovery."""
        entries: List[Dict[str, Any]] = []
        seen: set[str] = set()
        seen_titles: set[str] = set()
        for episode in self._followed_new_episodes(limit=10):
            title_key = f"{_norm_key(episode.get('title', ''))}|{episode.get('media_type', '')}"
            if episode["key"] in seen or title_key in seen_titles:
                continue
            seen.add(episode["key"])
            seen_titles.add(title_key)
            entries.append(episode)
        if self.ondemand is not None:
            try:
                recs = self.ondemand.recommended(limit=limit)
            except Exception:
                recs = []
            for movie in recs:
                info = self._info(movie)
                title = str(info.get("title") or getattr(movie, "title", "") or "Untitled")
                media_type = "episode" if str(getattr(movie, "media_kind", "")) == "episode" else "movie"
                title_key = f"{_norm_key(title)}|{media_type}"
                if title_key in seen_titles:
                    continue
                try:
                    reason = self.ondemand.recommendation_reason(movie) or ""
                except Exception:
                    reason = ""
                if not reason:
                    genres = list(info.get("genres") or ())
                    reason = f"Because you like {str(genres[0]).title()}" if genres else "Recommended for your profile"
                key = f"library:{getattr(movie, 'movie_id', '')}"
                if key in seen:
                    continue
                seen.add(key)
                seen_titles.add(title_key)
                entries.append({
                    "key": key, "title": title,
                    "media_type": media_type,
                    "series": str(info.get("series") or ""), "year": int(info.get("year") or 0),
                    "rating": float(info.get("rating") or 0.0),
                    "genres": tuple(info.get("genres") or ()),
                    "overview": str(info.get("overview") or ""),
                    "poster": str(info.get("poster") or ""),
                    "in_library": True, "source": "library", "reason": reason,
                    "movie_id": str(getattr(movie, "movie_id", "")),
                })
        profile = self.preference_profile()
        library = self.library_titles()
        scored: List[Tuple[float, Dict[str, Any]]] = []
        for entry in self.discover_entries():
            if _norm_key(entry.get("title", "")) in library:
                continue
            score, reason = self._score_entry(entry, profile)
            item = dict(entry)
            item["reason"] = reason
            scored.append((score, item))
        scored.sort(key=lambda pair: (-pair[0], str(pair[1].get("title", "")).lower()))
        for _score, item in scored:
            key = f"discover:{_token_key(item['title'])}|{item['media_type']}"
            if key in seen:
                continue
            seen.add(key)
            entries.append(item)
        for item in self._ollama_entries():
            key = f"ollama:{_token_key(item.get('title', ''))}"
            if key in seen:
                continue
            seen.add(key)
            entries.append(item)
        return entries[: max(1, int(limit))]

    # --------------------------------------------------------------- Ollama
    def _ollama_entries(self) -> List[Dict[str, Any]]:
        if not self.settings.ollama_enabled:
            return []
        items = self._ollama_result.get("items") if isinstance(self._ollama_result, Mapping) else []
        result: List[Dict[str, Any]] = []
        for item in (items if isinstance(items, list) else []):
            entry = self._normalize_entry(item, "ollama")
            if entry is None:
                continue
            entry["in_library"] = bool(item.get("in_library", False))
            entry["reason"] = f"Ollama: {entry['reason'] or 'Suggested from your local preferences'}"
            result.append(entry)
        return result

    def _ollama_transport_request(self, url: str, payload: Mapping[str, Any], timeout: float = 8.0) -> Any:
        if self.ollama_transport is not None:
            return self.ollama_transport(url, dict(payload))
        request = urllib.request.Request(
            url, data=json.dumps(dict(payload)).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read().decode("utf-8", "replace")

    def refresh_ollama_recommendations(self, limit: int = 8) -> Dict[str, Any]:
        """Ask a local Ollama model for optional explained suggestions."""
        if not self.settings.ollama_enabled:
            self._ollama_result = {"status": "OFF", "items": []}
            return dict(self._ollama_result)
        profile = self.preference_profile()
        candidates = self.recommended_entries(limit=limit)
        prompt = (
            "You are a local movie recommendation assistant. Use only the preferences and "
            "candidate titles below. Return JSON with an items array of objects with title, "
            "media_type, year, reason. Do not invent private data.\n"
            f"Preferences: {json.dumps({k: [name for name, _w in rows[:5]] for k, rows in profile.items()})}\n"
            f"Candidates: {json.dumps([{'title': e.get('title'), 'media_type': e.get('media_type'), 'reason': e.get('reason')} for e in candidates[:limit]])}\n"
        )
        payload = {"model": self.ollama_model, "prompt": prompt, "stream": False, "format": "json"}
        try:
            raw = self._ollama_transport_request(f"{self.ollama_url}/api/generate", payload)
            if isinstance(raw, Mapping):
                body = raw
            else:
                text = str(raw or "").strip()
                for candidate in (text, text.splitlines()[-1] if text else ""):
                    try:
                        body = json.loads(candidate)
                        break
                    except ValueError:
                        continue
                else:
                    body = {}
            response_text = body.get("response") if isinstance(body, Mapping) else ""
            parsed: Any = None
            if isinstance(response_text, Mapping):
                parsed = response_text
            elif isinstance(response_text, str) and response_text.strip():
                try:
                    parsed = json.loads(response_text)
                except ValueError:
                    parsed = None
            items = parsed.get("items") if isinstance(parsed, Mapping) else []
            normalized = []
            library = self.library_titles()
            for item in (items if isinstance(items, list) else []):
                entry = self._normalize_entry(item, "ollama") if isinstance(item, Mapping) else None
                if entry is None:
                    continue
                entry["in_library"] = _norm_key(entry["title"]) in library
                entry["reason"] = str(item.get("reason") or "Suggested from your local preferences")
                entry["source"] = "ollama"
                normalized.append(entry)
            self._ollama_result = {"status": "OK" if normalized else "EMPTY", "items": normalized[:limit]}
        except Exception as exc:
            self._ollama_result = {"status": f"UNAVAILABLE: {type(exc).__name__}", "items": []}
        return {"status": self._ollama_result.get("status"), "items": [dict(item) for item in self._ollama_result.get("items", [])]}

    # ----------------------------------------------------- authorized sources
    def authorized_sources(self) -> List[Dict[str, Any]]:
        return self.queue.approved_sources()

    def _scan_source(self, source: Mapping[str, Any]) -> List[Dict[str, Any]]:
        inbox = str(source.get("inbox_dir") or "")
        rows: List[Dict[str, Any]] = []
        if not inbox or not os.path.isdir(inbox):
            return rows
        try:
            names = sorted(os.listdir(inbox))
        except OSError:
            return rows
        for name in names:
            low = name.lower()
            if name.startswith(".") or any(low.endswith(suffix) for suffix in INCOMPLETE_SUFFIXES):
                continue
            if os.path.splitext(name)[1].lower() not in ALLOWED_EXTENSIONS:
                continue
            path = os.path.join(inbox, name)
            if not os.path.isfile(path):
                continue
            try:
                size = int(os.path.getsize(path))
            except OSError:
                size = 0
            if size <= 0:
                continue
            rows.append({
                "source_id": str(source.get("id") or ""),
                "source_name": str(source.get("name") or source.get("id") or ""),
                "filename": name,
                "quality": detect_quality(name),
                "size": size,
            })
        return rows

    def authorized_files(self, title: Optional[str] = None) -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        for source in self.authorized_sources():
            rows.extend(self._scan_source(source))
        if title:
            wanted = [token for token in re.split(r"[^a-z0-9]+", str(title).lower()) if token]
            matched = []
            for row in rows:
                name_key = _token_key(row["filename"])
                if all(token in name_key for token in wanted):
                    matched.append(row)
            rows = matched
        return rows

    def _pick_authorized_file(self, title: str, quality: str, source_id: str = "") -> Optional[Dict[str, Any]]:
        rows = self.authorized_files(title)
        if source_id:
            rows = [row for row in rows if row["source_id"] == source_id]
        if not rows:
            return None
        preferred = quality if quality in QUALITY_RANK else "1080p"
        target_rank = QUALITY_RANK[preferred]
        with_quality = [row for row in rows if row["quality"] in QUALITY_RANK]
        exact = [row for row in with_quality if row["quality"] == preferred]
        if exact:
            return sorted(exact, key=lambda r: (-r["size"], r["filename"]))[0]
        lower = [row for row in with_quality if QUALITY_RANK[row["quality"]] < target_rank]
        if lower:
            return sorted(lower, key=lambda r: (-QUALITY_RANK[r["quality"]], -r["size"], r["filename"]))[0]
        higher = [row for row in with_quality if QUALITY_RANK[row["quality"]] > target_rank]
        if higher:
            return sorted(higher, key=lambda r: (QUALITY_RANK[r["quality"]], -r["size"], r["filename"]))[0]
        return sorted(rows, key=lambda r: (-r["size"], r["filename"]))[0]

    def _find_duplicate(self, title: str, filename: str) -> Optional[AcquisitionTask]:
        title_key = _norm_key(title)
        filename_key = os.path.basename(filename).lower()
        for task in self.queue.tasks.values():
            if task.status in ("failed", "cancelled", "duplicate"):
                continue
            if _norm_key(task.title) == title_key or task.filename.lower() == filename_key:
                return task
        return None

    def request_download(
        self,
        entry: Any,
        *,
        source_id: str = "",
        filename: str = "",
        quality: str = "",
        schedule: str = "",
    ) -> AcquisitionTask:
        """Create an approval-queue request for one title from an authorized source."""
        if isinstance(entry, Mapping):
            title = str(entry.get("title") or "").strip()
            media_kind = str(entry.get("media_type") or "movie")
            entry_source = str(entry.get("source_id") or "")
            entry_file = str(entry.get("filename") or "")
            in_library = bool(entry.get("in_library", False))
        else:
            title = str(entry or "").strip()
            media_kind = "movie"
            entry_source = ""
            entry_file = ""
            in_library = False
        if not title:
            raise ValueError("A title is required")
        if in_library or _norm_key(title) in self.library_titles():
            raise ValueError("ALREADY IN LIBRARY")
        picked: Optional[Dict[str, Any]] = None
        if not filename:
            picked = self._pick_authorized_file(title, quality or self.settings.quality, source_id or entry_source)
            if picked is None:
                raise ValueError("NO AUTHORIZED SOURCE FILE")
            filename = str(picked["filename"])
            source_id = str(picked["source_id"])
        filename = sanitize_media_filename(filename)
        if not source_id:
            source_id = entry_source
        if not source_id:
            for source in self.authorized_sources():
                if any(row["filename"] == filename and row["source_id"] == source["id"] for row in self._scan_source(source)):
                    source_id = str(source["id"])
                    break
        if source_id not in {str(source["id"]) for source in self.authorized_sources()}:
            raise ValueError("Source is not an approved local import source")
        if self._find_duplicate(title, filename) is not None:
            raise ValueError("DUPLICATE REQUEST")
        chosen_quality = (quality or self.settings.quality or detect_quality(filename) or "1080p").lower()
        task = self.queue.add_task(
            title, source_id, filename,
            media_kind="episode" if media_kind in ("episode", "tv", "series") else "movie",
            schedule=schedule or self.settings.schedule,
            quality=chosen_quality,
        )
        if self.automatic_enabled:
            self.queue.approve(task.task_id)
        return task

    # ----------------------------------------------------------- queue actions
    def get(self, task_id: str) -> Optional[AcquisitionTask]:
        return self.queue.get(task_id)

    def approve(self, task_id: str) -> bool:
        return self.queue.approve(task_id)

    def pause(self, task_id: str) -> bool:
        return self.queue.pause(task_id)

    def resume(self, task_id: str) -> bool:
        return self.queue.resume(task_id)

    def cancel(self, task_id: str) -> bool:
        return self.queue.cancel(task_id)

    def retry(self, task_id: str) -> bool:
        return self.queue.retry(task_id)

    def tasks_for_tab(self, tab: str) -> List[AcquisitionTask]:
        statuses = {
            "queue": ("awaiting_approval",),
            "active": ("downloading", "paused", "approved"),
            "completed": ("imported",),
            "failed": ("failed", "duplicate", "cancelled"),
        }.get(tab, ())
        order = {"downloading": 0, "paused": 1, "approved": 2, "awaiting_approval": 3, "failed": 4, "duplicate": 5, "cancelled": 6, "imported": 7}
        rows = [task for task in self.queue.tasks.values() if task.status in statuses]
        rows.sort(key=lambda t: (order.get(t.status, 9), -float(t.updated or 0.0), t.title.lower()))
        return rows

    def progress_info(self, task_or_id: Any) -> Dict[str, Any]:
        task = self.queue.get(task_or_id) if isinstance(task_or_id, str) else task_or_id
        if task is None:
            return {}
        now = float(self._now())
        started = float(self._run_started.get(task.task_id) or getattr(task, "started", 0.0) or 0.0)
        elapsed = max(0.0, now - started) if started > 0 else 0.0
        size = max(0, int(getattr(task, "size", 0) or 0))
        done = max(0, int(getattr(task, "bytes_done", 0) or 0))
        rate = (done / elapsed) if elapsed > 0.05 and done > 0 else 0.0
        eta: Optional[float] = None
        if task.status == "downloading" and size > done and rate > 0.0:
            eta = (size - done) / rate
        percent = 100.0 * (done / size) if size > 0 else (100.0 if task.status == "imported" else float(task.progress or 0.0) * 100.0)
        return {
            "task_id": task.task_id,
            "status": task.status,
            "percent": round(max(0.0, min(100.0, percent)), 1),
            "progress": round(max(0.0, min(1.0, done / size if size > 0 else float(task.progress or 0.0))), 3),
            "bytes_done": done,
            "size": size,
            "rate_bps": rate,
            "elapsed": elapsed,
            "eta_seconds": eta,
        }

    def _source_file_for(self, task: AcquisitionTask) -> str:
        source = self.queue.sources.get(task.source)
        if source is None:
            return ""
        return os.path.join(source["inbox_dir"], os.path.basename(task.filename))

    def process_task(self, task_id: str, *, now_hour: Optional[int] = None) -> str:
        """Verify limits and import one approved task into the local library."""
        task = self.queue.get(task_id)
        if task is None:
            return "missing"
        if task.status not in ("approved", "paused"):
            return task.status
        if task.status == "paused":
            return "paused"
        candidate = self._source_file_for(task)
        try:
            candidate_size = os.path.getsize(candidate) if candidate and os.path.isfile(candidate) else 0
        except OSError:
            candidate_size = 0
        if candidate_size > 0:
            for directory in (self.settings.staging_dir, self.library_dir, self.downloads_dir):
                probe = directory
                while probe and not os.path.exists(probe):
                    parent = os.path.dirname(probe)
                    if parent == probe:
                        break
                    probe = parent
                try:
                    free = shutil.disk_usage(probe).free
                except OSError:
                    continue
                if self.settings.min_free_bytes > 0 and free - candidate_size < self.settings.min_free_bytes:
                    return self.queue.fail(task_id, "MINIMUM FREE SPACE")
        try:
            os.makedirs(self.library_dir, mode=0o700, exist_ok=True)
        except OSError:
            return self.queue.fail(task_id, "LIBRARY DIR UNAVAILABLE")
        self._run_started[task_id] = float(self._now())
        try:
            with self._lock:
                if task_id in self._threads and self._threads[task_id] is threading.current_thread():
                    pass
            status = self.queue.process(
                task_id,
                library_dir=self.library_dir,
                catalog_refresh=self._catalog_refresh_callback,
                metadata_lookup=self._metadata_callback,
                now_hour=now_hour,
            )
        finally:
            self._run_started.pop(task_id, None)
        return status

    def _catalog_refresh_callback(self, path: str) -> None:
        self.last_refresh_path = str(path)
        if self.catalog_refresh is not None:
            self.catalog_refresh(path)

    def _metadata_callback(self, task: AcquisitionTask, path: str) -> None:
        result: Any = None
        if self.metadata_lookup is not None:
            result = self.metadata_lookup(task, path)
        else:
            meta = self.metadata_service
            if meta is not None and hasattr(meta, "search_candidates"):
                media_type = "tv" if task.media_kind == "episode" else "movie"
                try:
                    candidates = meta.search_candidates(task.title, media_type)
                except Exception:
                    candidates = []
                if candidates:
                    candidate = candidates[0]
                    result = {
                        "title": str(getattr(candidate, "title", "") or task.title),
                        "year": int(getattr(candidate, "year", 0) or 0),
                        "tmdb_id": int(getattr(candidate, "tmdb_id", 0) or 0),
                        "media_type": media_type,
                        "artwork": "",
                    }
                    try:
                        if hasattr(meta, "artwork_for_candidate"):
                            result["artwork"] = str(meta.artwork_for_candidate(candidate) or "")
                    except Exception:
                        pass
        if result is not None:
            self._metadata_matches[task.task_id] = result if isinstance(result, dict) else {"value": result}

    def metadata_match(self, task_id: str) -> Optional[Dict[str, Any]]:
        return self._metadata_matches.get(task_id)

    def start_task(self, task_id: str, *, now_hour: Optional[int] = None) -> bool:
        task = self.queue.get(task_id)
        if task is None or task.status != "approved":
            return False
        with self._lock:
            existing = self._threads.get(task_id)
            if existing is not None and existing.is_alive():
                return False
            thread = threading.Thread(
                target=self.process_task, kwargs={"task_id": task_id, "now_hour": now_hour},
                name=f"smart-download-{task_id}", daemon=True,
            )
            self._threads[task_id] = thread
            thread.start()
        return True

    def is_processing(self, task_id: str) -> bool:
        thread = self._threads.get(task_id)
        return bool(thread is not None and thread.is_alive())

    def wait_task(self, task_id: str, timeout: float = 10.0) -> bool:
        thread = self._threads.get(task_id)
        if thread is None:
            return True
        thread.join(timeout=max(0.0, float(timeout)))
        return not thread.is_alive()

    def process_pending(self, *, now_hour: Optional[int] = None) -> List[Dict[str, Any]]:
        results: List[Dict[str, Any]] = []
        for task in list(self.queue.tasks.values()):
            if task.status != "approved":
                continue
            if task.schedule == "overnight" and not self.queue.in_overnight_window(now_hour):
                results.append({"task_id": task.task_id, "status": task.status, "error": "QUEUED FOR OVERNIGHT WINDOW"})
                continue
            status = self.process_task(task.task_id, now_hour=now_hour)
            results.append({"task_id": task.task_id, "status": status, "error": task.error})
        return results

    def verify_integrity(self, task_id: str) -> bool:
        task = self.queue.get(task_id)
        if task is None or not task.sha256 or not task.imported_path:
            return False
        if not os.path.isfile(task.imported_path):
            return False
        digest = hashlib.sha256()
        try:
            with open(task.imported_path, "rb") as handle:
                while True:
                    chunk = handle.read(1024 * 1024)
                    if not chunk:
                        break
                    digest.update(chunk)
        except OSError:
            return False
        return digest.hexdigest() == task.sha256

    # ------------------------------------------------------------ UI snapshots
    def tab_rows(self, tab: str) -> List[Dict[str, Any]]:
        if tab == "discover":
            rows = []
            for entry in self.discover_entries():
                rows.append({
                    "kind": "download_discover", "entry": entry,
                    "title": entry["title"],
                    "subtitle": entry.get("reason") or "",
                    "meta": self._entry_meta(entry, "OUTSIDE LIBRARY"),
                })
            return rows
        if tab == "recommended":
            rows = []
            for entry in self.recommended_entries():
                rows.append({
                    "kind": "download_recommend", "entry": entry,
                    "title": entry["title"],
                    "subtitle": entry.get("reason") or "Recommended",
                    "meta": self._entry_meta(entry, "IN LIBRARY" if entry.get("in_library") else "DISCOVERY"),
                })
            return rows
        if tab == "settings":
            return [dict(row) for row in self.settings_rows()]
        rows = []
        for task in self.tasks_for_tab(tab):
            progress = self.progress_info(task)
            rows.append({
                "kind": "download_task", "task": task, "progress": progress,
                "title": task.title,
                "subtitle": self._task_subtitle(task, progress),
                "meta": f"{task.status.replace('_', ' ').upper()} · {task.quality.upper()} · {format_bytes(task.size or progress.get('size', 0))}",
                "description": task.error or "",
            })
        return rows

    def _entry_meta(self, entry: Mapping[str, Any], scope: str) -> str:
        bits = [
            str(entry.get("media_type") or "movie").upper(),
            str(entry.get("year") or "") if entry.get("year") else "",
            ", ".join(str(g) for g in (entry.get("genres") or ())[:3]),
            f"★ {float(entry.get('rating') or 0):.1f}" if float(entry.get("rating") or 0) > 0 else "",
            scope,
        ]
        return " · ".join(bit for bit in bits if bit)

    def _task_subtitle(self, task: AcquisitionTask, progress: Mapping[str, Any]) -> str:
        if task.status == "imported":
            return "IMPORTED · INTEGRITY VERIFIED" if task.verified else "IMPORTED"
        if task.status in ("failed", "duplicate", "cancelled"):
            return task.error or task.status.replace("_", " ").upper()
        if task.status == "downloading":
            eta = progress.get("eta_seconds")
            eta_text = format_eta(eta) if eta is not None else "--:--"
            speed = f"{format_bytes(progress.get('rate_bps', 0))}/s" if progress.get("rate_bps") else "CALCULATING"
            return f"{progress.get('percent', 0):.0f}% · ETA {eta_text} · {speed}"
        if task.status == "approved":
            return "APPROVED · READY TO DOWNLOAD"
        if task.status == "paused":
            return f"PAUSED · {progress.get('percent', 0):.0f}%"
        if task.status == "awaiting_approval":
            return "AWAITING APPROVAL · OWNER CONFIRMATION REQUIRED"
        return task.status.upper().replace("_", " ")


__all__ = [
    "SMART_DOWNLOAD_TABS",
    "SMART_DOWNLOAD_TAB_KEYS",
    "QUALITY_OPTIONS",
    "DownloadSettings",
    "SmartDownloadsManager",
    "detect_quality",
    "format_bytes",
    "format_eta",
    "sanitize_media_filename",
]

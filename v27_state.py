"""Pure-Python state model for the MattFlix 2.7 graphical prototype.

The model owns all navigation, remote actions, section data and prototype
playback state.  It has no GUI dependency, so it can be tested headlessly.
The PyQt6 view is in ``v27_qt.py``.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import threading
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from app_settings import (
    DEFAULT_REMOTE_BUTTON_MAPPINGS,
    REMOTE_BUTTON_SLOTS,
    REMOTE_MAPPING_LABELS,
    REMOTE_MAPPING_OPTIONS,
)
from smart_downloads import (
    QUALITY_OPTIONS,
    SMART_DOWNLOAD_TABS,
    SMART_DOWNLOAD_TAB_KEYS,
    SmartDownloadsManager,
    format_bytes,
    format_eta,
)
from universal_search import (
    SOURCE_LABELS,
    SOURCE_TABS,
    SearchResult,
    UniversalSearchService,
    detect_quality,
)

VERSION = "2.7.0-prototype"
ROOT = Path(__file__).resolve().parent
POSTER_PATH = ROOT / "assets" / "midnight" / "sample-poster.png"
BACKDROP_PATH = ROOT / "assets" / "midnight" / "sample-backdrop.png"

SECTIONS: Tuple[Tuple[str, str], ...] = (
    ("live", "LIVE TV"),
    ("search", "SEARCH"),
    ("movies", "MOVIES"),
    ("series", "TV SERIES"),
    ("ondemand", "ON DEMAND"),
    ("downloads", "SMART DOWNLOADS"),
    ("youtube", "YOUTUBE"),
    ("stories", "STORIES"),
    ("news", "NEWS"),
    ("myday", "MY DAY"),
    ("vulnwatch", "VULNWATCH"),
    ("settings", "SETTINGS"),
    ("screensavers", "SCREENSAVERS"),
)
SECTION_LABELS = {"home": "HOME", **dict(SECTIONS)}

YT_TABS: Tuple[Tuple[str, str], ...] = (
    ("search", "SEARCH"),
    ("live", "LIVE"),
    ("channels", "CHANNELS"),
    ("playlists", "PLAYLISTS"),
    ("subscriptions", "SUBSCRIPTIONS"),
    ("bookmarks", "BOOKMARKS"),
    ("watchlater", "WATCH LATER"),
)

GUIDE_CATEGORIES: Tuple[Tuple[str, str], ...] = (
    ("all", "ALL CHANNELS"),
    ("favorites", "FAVORITES"),
    ("recent", "RECENTLY WATCHED"),
    ("live", "LIVE TV"),
    ("virtual", "VIRTUAL TV"),
    ("movies", "MOVIES"),
    ("series", "SERIES"),
    ("news", "NEWS"),
    ("documentary", "DOCUMENTARY"),
    ("family", "FAMILY"),
    ("animation", "ANIMATION"),
    ("ambient", "AMBIENT & ASCII"),
)

SCREENSAVER_SCENES: Tuple[Tuple[str, str, str], ...] = (
    ("fireplace", "FIREPLACE", "Warm hearth glow. No video decoder is used."),
    ("aquarium", "AQUARIUM", "Slow bubbles and drifting fish silhouettes."),
    ("northern_lights", "NORTHERN LIGHTS", "Soft ribbons over a quiet horizon."),
    ("rainy_night", "RAINY NIGHT", "Fine rain and a warm window light."),
    ("black", "BLACK SCREEN", "True black rest screen for Eco mode."),
)

KEYBOARD_ROWS: Tuple[Tuple[str, ...], ...] = (
    tuple("ABCDEFGHIJKLM"),
    tuple("NOPQRSTUVWXYZ"),
    tuple("0123456789"),
    ("!", "@", "#", "$", "%", "^", "&", "*", "(", ")", "-", "_", "=", "+"),
    ("[", "]", "{", "}", "\\", "|", ";", ":", "'", '"', ",", ".", "/", "?", "`", "~", "<", ">"),
    ("SPACE", "BACKSPACE", "CLEAR", "CANCEL", "SEARCH"),
)
GUIDE_PAGE_STEP = 6

CONTROL_MENU_ITEMS: Tuple[Tuple[str, str, str], ...] = (
    ("guide", "GUIDE", "Open the channel guide"),
    ("home", "HOME", "Return to Live TV home"),
    ("filters", "FILTERS", "Open guide category filters"),
    ("play_pause", "PLAY / PAUSE", "Pause or resume the current program"),
    ("start_over", "START OVER", "Restart the current program from the beginning"),
    ("go_live", "GO LIVE", "Return a live channel to the live edge"),
    ("rewind", "REWIND", "Seek backward 10 seconds"),
    ("fast_forward", "FAST FORWARD", "Seek forward 10 seconds"),
    ("captions", "CAPTIONS", "Toggle program captions"),
    ("bluetooth_audio", "BLUETOOTH AUDIO", "Toggle Bluetooth audio output state"),
    ("chromecast", "CHROMECAST", "Show Chromecast destination state"),
    ("volume", "VOLUME", "Adjust playback volume"),
    ("settings", "SETTINGS", "Open application settings"),
)

_QUALITY_SUFFIX = re.compile(r"\s+\d{2,6}\s+(?:\d{3,4}p)\s*$", re.IGNORECASE)
_EPISODE_ID = re.compile(r"\s+\d{2,6}(?=\s+S\d+E\d+)", re.IGNORECASE)
_ARCHIVE_SUFFIX = re.compile(r"\s+\d{3,6}$")
_HIDDEN_TITLE_CHARS = re.compile(r"[\uf020-\uf0ff]")
_SPACES = re.compile(r"\s+")


def clean_title(title: Any) -> str:
    """Turn a CinemaService file title into readable television text."""
    text = _HIDDEN_TITLE_CHARS.sub("'", str(title or "Untitled"))
    text = _EPISODE_ID.sub("", text)
    text = _QUALITY_SUFFIX.sub("", text)
    try:
        from cinema import clean_display_title

        cleaned = clean_display_title(text)
        if cleaned:
            text = cleaned
    except Exception:
        if _ARCHIVE_SUFFIX.search(text) and _ARCHIVE_SUFFIX.sub("", text).strip():
            text = _ARCHIVE_SUFFIX.sub("", text)
    text = _SPACES.sub(" ", text).strip()
    return text or "Untitled"


def clean_series_title(title: Any) -> str:
    """Remove a trailing archive number from TV series names for display."""
    text = clean_title(title)
    stripped = re.sub(r"\s+\d+$", "", text).strip()
    if stripped and re.search(r"[A-Za-z]", stripped):
        return stripped
    return text


def format_published(value: Any) -> str:
    """Render an ISO/cached timestamp as a compact YYYY-MM-DD HH:MM value."""
    text = str(value or "").strip()
    if not text:
        return ""
    match = re.match(r"^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})", text)
    if match:
        return f"{match.group(1)} {match.group(2)}"
    return text[:19]


def format_clock(seconds: float) -> str:
    try:
        value = max(0, int(float(seconds)))
    except (TypeError, ValueError):
        value = 0
    hours, rem = divmod(value, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def format_duration(seconds: float) -> str:
    try:
        value = max(0, int(float(seconds)))
    except (TypeError, ValueError):
        value = 0
    if value <= 0:
        return "--:--"
    return f"{value // 60}:{value % 60:02d}"


@dataclass(frozen=True)
class UIItem:
    id: str
    title: str
    subtitle: str = ""
    meta: str = ""
    description: str = ""
    badge: str = ""
    artwork: str = "poster"  # poster | backdrop | thumb | none
    kind: str = "info"
    number: str = ""
    url: str = ""
    duration: str = ""
    live: bool = False
    extra: Mapping[str, Any] = field(default_factory=dict)


def _wrap_index(index: int, count: int) -> int:
    if count <= 0:
        return 0
    return index % count


def _clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))


def _result_get(result: Any, key: str, default: Any = None) -> Any:
    if isinstance(result, Mapping):
        return result.get(key, default)
    return getattr(result, key, default)


def _norm_search(value: Any) -> str:
    return " ".join(str(value or "").lower().replace("-", " ").split())


def _token_search(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value or "").lower())


class PrototypeState:
    """Remote-first television state for the MattFlix 2.7 prototype."""

    def __init__(
        self,
        *,
        env: Optional[Mapping[str, str]] = None,
        cinema: Any = None,
        youtube: Any = None,
        news: Any = None,
        remotes: Any = None,
        clock: Any = None,
        allow_service_writes: bool = False,
        program_metadata_service: Any = None,
        downloads: Any = None,
        chromecast_service: Any = None,
    ) -> None:
        self.env = dict(os.environ if env is None else env)
        self.clock = clock or time.monotonic
        self.allow_service_writes = bool(allow_service_writes)

        # Existing engine services (read-only unless explicitly allowed).
        self._cinema = cinema
        self._ondemand: Any = None
        self.ondemand_filter = "all"
        self.ondemand_genre = ""
        self.series_season_index = 0
        self.detail: Dict[str, Any] = {}
        self.detail_action_index = 0
        self._last_ondemand_save = 0.0
        self._downloads = downloads
        self._search_service: Optional[UniversalSearchService] = None
        self.search_query = ""
        self.search_source = "all"
        self.search_index = 0
        self.search_quality = "1080p"
        self.search_my_list: set[str] = set()
        self.search_votes: Dict[str, int] = {}
        self._search_revision_seen = 0
        self._search_status_notice_at = 0.0
        self.downloads_tab = "discover"
        self._downloads_auto_confirm = False
        self.youtube = youtube
        self._news = news
        self._remotes = remotes
        self.catalog_error = ""
        self.movies: List[Any] = []
        self.series: List[Any] = []
        self._episodes_by_series: Dict[str, List[Any]] = {}
        self._channels: List[Dict[str, Any]] = []
        self._channel_by_key: Dict[str, Dict[str, Any]] = {}
        self._guide_by_category: Dict[str, List[Dict[str, Any]]] = {}
        self._program_cache: Dict[str, Tuple[float, str, str]] = {}
        self.program_metadata_service = program_metadata_service
        self._program_metadata_next_sync = 0.0

        # Navigation state.
        self.section = "live"
        self.focus: Dict[str, int] = {key: 0 for key, _ in SECTIONS}
        self.focus_region = "content"
        self.view_width = 1280
        self.view_height = 720
        self.nav_index = 0
        self.bar_focus_index = 0
        self.download_action_index = 0
        self.playback_control_index = 0
        self.series_focus = "series"
        self.focus_geometry: Dict[str, Tuple[float, float, float, float]] = {}
        self._detail_return_region = "content"
        self.series_index = 0
        self.episode_index = 0
        self.setting_index = 0
        self.live_query = ""
        self.library_query = ""
        self.series_query = ""

        # YouTube state.
        self.yt_tab = 0
        self.yt_index = 0
        self.yt_query = ""
        self._yt_items: List[UIItem] = []
        self._yt_status = ""
        self._yt_browse_url = ""

        # Channel tuning and live state.
        self.tuned_channel = "mice"
        self.previous_channel = ""
        self.recent_channels: List[str] = []
        self.digit_buffer = ""
        self._digit_changed_at = 0.0

        # Overlays.
        self.overlay: Optional[str] = None  # playback|guide|keyboard|remotes|screensaver|control_menu|remote_map
        self.playback: Dict[str, Any] = {}
        self.playback_overlay_visible = False
        self._playback_browse_return: Dict[str, Any] = {}
        self.keyboard: Dict[str, Any] = {}
        self.guide_category = 0
        self._guide_settings_store: Any = None
        self.guide_filter_key = "all"
        self.remote_mappings: Dict[str, str] = dict(DEFAULT_REMOTE_BUTTON_MAPPINGS)
        self._media_connection: Any = None
        self._media_connection_key = ""
        self._media_connection_lock = threading.RLock()
        self._media_reconnect_thread: Any = None
        try:
            from app_settings import AppSettingsStore

            settings_path = self.env.get("CATFLIX_APP_SETTINGS") or self.env.get("MATTFLIX_APP_SETTINGS")
            self._guide_settings_store = AppSettingsStore(path=settings_path)
            loaded_settings = self._guide_settings_store.load()
            self.guide_filter_key = loaded_settings.guide_filter
            self.pointer_autohide = bool(getattr(loaded_settings, "pointer_autohide", True))
            self.pointer_large = bool(getattr(loaded_settings, "pointer_large", False))
            self.remote_mappings = dict(DEFAULT_REMOTE_BUTTON_MAPPINGS)
            self.remote_mappings.update(dict(getattr(loaded_settings, "remote_button_mappings", {}) or {}))
        except Exception:
            self._guide_settings_store = None
        if not hasattr(self, "pointer_autohide"):
            self.pointer_autohide = True
        if not hasattr(self, "pointer_large"):
            self.pointer_large = False
        self.guide_index = 0
        self.guide_focus_zone = "channels"  # channels | filter | actions
        self.guide_action_index = 0
        self.guide_program_index = 0
        self.guide_time_offset = 0
        self.guide_start_over = False
        self.guide_preview_audio = False
        self.guide_preview_enabled = True
        self._guide_schedule_cache: Dict[Tuple[int, int], Dict[str, Any]] = {}
        self._guide_return_overlay: Optional[str] = None
        self.remotes_index = 0
        self.remote_enabled: Dict[str, bool] = {}
        self.screensaver: Dict[str, Any] = {}
        self.control_menu_index = 0
        self._control_menu_return_overlay: Optional[str] = None
        self.remote_map_index = 0
        self.bluetooth_audio = False
        self.chromecast_enabled = False
        self.chromecast_status = "NOT CONNECTED"
        self._chromecast_service = chromecast_service
        self.cast_devices: List[Dict[str, Any]] = []
        self.cast_device_index = 0
        self.cast_session: Dict[str, Any] = {}
        self.cast_dialog_return_overlay: Optional[str] = None
        self._cast_selected_id = ""
        self._cast_active_request: Any = None
        self._cast_pending_request: Any = None
        self._cast_pending_error = ""
        self._cast_last_poll = 0.0
        self._cast_last_state = ""
        self._cast_last_save = 0.0
        self._cast_finished_key = ""
        self._keyboard_return_overlay: Optional[str] = None

        # Favorites (prototype-local, in memory).
        self.favorites: set[str] = set()
        self.home_shelf_index = 0
        self.home_card_index = 0

        # Settings values.
        self._prototype_volume = 70
        self.eco_mode = str(self.env.get("CATFLIX_V27_ECO", "1")).strip().lower() not in ("0", "false", "no", "off")
        self.playback_engine = "mpv"
        self.default_screensaver = "fireplace"

        # My Day sample tasks (in memory; Phase 6 connects the private store).
        self.tasks: List[Dict[str, Any]] = []
        self.weather: Dict[str, Any] = {}

        # Transient notice and program information overlay.
        self.notice = ""
        self.notice_at = 0.0
        self.info_overlay_open = False
        self.info_overlay_pinned = False
        self.info_overlay_channel = ""
        self.info_overlay_until = 0.0

        self._load_engine_data()
        self._init_program_metadata()
        self._load_auxiliary_data()
        self._load_youtube_tab()
        self._sync_live_focus()

    # ------------------------------------------------------------------ data
    def _service(self, name: str, factory: Any) -> Any:
        value = getattr(self, name if name != "cinema" else "_cinema")
        if value is not None:
            return value
        try:
            created = factory()
        except Exception as exc:  # pragma: no cover - defensive startup path
            self.catalog_error = f"{type(exc).__name__}: {exc}"
            return None
        setattr(self, name if name != "cinema" else "_cinema", created)
        return created

    def _load_engine_data(self) -> None:
        import channels

        self._channels = [dict(item) for item in channels.manual_channel_items()]
        self._channel_by_key = {item["key"]: item for item in self._channels}
        self._program_cache.clear()

        try:
            service = self._service("cinema", self._make_cinema)
            raw_movies = list(service.movies()) if service is not None else []
            self.movies = sorted(
                (m for m in raw_movies if getattr(m, "media_kind", "movie") != "episode"),
                key=lambda m: clean_title(getattr(m, "title", "")).lower(),
            )
            self.series = list(service.catalog_series()) if service is not None else []
            episodes: Dict[str, List[Any]] = {}
            for movie in raw_movies:
                if getattr(movie, "media_kind", "") != "episode":
                    continue
                series_name = str(getattr(movie, "series", "") or "")
                if series_name:
                    episodes.setdefault(series_name, []).append(movie)
            for rows in episodes.values():
                rows.sort(key=lambda m: (int(getattr(m, "season", 0) or 0), int(getattr(m, "episode", 0) or 0), str(getattr(m, "title", ""))))
            self._episodes_by_series = episodes
        except Exception as exc:
            self.catalog_error = f"{type(exc).__name__}: {exc}"
            self.movies = []
            self.series = []
            self._episodes_by_series = {}

        if self.youtube is None:
            try:
                from youtube_service import YouTubeService

                self.youtube = YouTubeService(env=self.env)
            except Exception as exc:  # pragma: no cover - defensive
                self.catalog_error = self.catalog_error or f"{type(exc).__name__}: {exc}"
                self.youtube = None
        self._youtube_fixture = bool(getattr(self.youtube, "fixture", False))
        if self._youtube_fixture and not self.yt_query:
            self.yt_query = "midnight"

        if self._remotes is None:
            try:
                from remotes import RemoteManager

                self._remotes = RemoteManager(env=self.env) if "env" in RemoteManager.__init__.__code__.co_varnames else RemoteManager()
            except Exception:
                self._remotes = None
        if self._remotes is not None:
            try:
                for profile in self._remotes.list_profiles():
                    self.remote_enabled[profile.profile_id] = bool(profile.enabled)
            except Exception:
                self.remote_enabled = {}
        if "spotlight" not in self.remote_enabled:
            self.remote_enabled.update({"keyboard": True, "keypad": True, "spotlight": True, "g60s_pro": True, "cardputer": True})

    @staticmethod
    def _make_cinema() -> Any:
        import cinema

        return cinema.CinemaService()

    @property
    def search_service(self) -> Optional[UniversalSearchService]:
        """Lazy unified search service over the existing local/online providers."""
        if self._search_service is None:
            try:
                meta = getattr(self._cinema, "metadata_service", None) if self._cinema is not None else None
                if meta is None and self.ondemand is not None:
                    meta = getattr(self.ondemand, "metadata_service", None)
                self._search_service = UniversalSearchService(
                    ondemand=self.ondemand,
                    downloads=self.downloads,
                    youtube=self.youtube,
                    metadata_service=meta,
                    env=self.env,
                )
            except Exception as exc:
                self.catalog_error = f"{type(exc).__name__}: {exc}"
                return None
        return self._search_service

    @property
    def downloads(self) -> Any:
        """Lazy Smart Downloads manager over the existing recommendation engine."""
        if self._downloads is None:
            try:
                od = self.ondemand
                meta = getattr(self._cinema, "metadata_service", None) if self._cinema is not None else None
                if meta is None and od is not None:
                    meta = getattr(od, "metadata_service", None)
                self._downloads = SmartDownloadsManager(
                    ondemand=od,
                    metadata_service=meta,
                    env=self.env,
                    catalog_refresh=self._refresh_download_catalog,
                )
            except Exception as exc:
                self.catalog_error = f"{type(exc).__name__}: {exc}"
                self._downloads = None
        return self._downloads

    def _refresh_download_catalog(self, path: str) -> None:
        """Refresh the local catalog after a verified import (never R510 writes)."""
        service = self._cinema
        if service is None:
            return
        try:
            refresh = getattr(service, "refresh_catalog", None)
            if callable(refresh):
                refresh()
        except Exception:
            pass

    @property
    def ondemand(self) -> Any:
        """Lazy local on-demand catalog and watch-state service."""
        if self._ondemand is None:
            try:
                from ondemand import OnDemandService

                self._ondemand = OnDemandService(
                    self._cinema, getattr(self._cinema, "metadata_service", None) if self._cinema is not None else None,
                )
            except Exception:
                self._ondemand = None
        elif self._ondemand is not None and self._ondemand.metadata_service is None and self._cinema is not None:
            meta = getattr(self._cinema, "metadata_service", None)
            if meta is not None:
                self._ondemand.metadata_service = meta
        return self._ondemand

    @property
    def chromecast(self) -> Any:
        """Lazy Chromecast service; shares the existing CastRegistry store."""
        if self._chromecast_service is None:
            from casting import CastRegistry, default_cast_config_path
            from chromecast_cast import ChromecastService

            path = self.env.get("CATFLIX_CAST_CONFIG") or self.env.get("MATTFLIX_CAST_CONFIG") or default_cast_config_path()
            self._chromecast_service = ChromecastService(
                registry=CastRegistry(path), env=self.env,
            )
        return self._chromecast_service

    @property
    def cast_active(self) -> bool:
        return bool(self.cast_session.get("active")) or bool(self.playback.get("cast_active"))

    def cast_button_label(self) -> str:
        if self.cast_active:
            name = str(self.cast_session.get("device_name") or self.playback.get("cast_device") or "CHROMECAST")
            return f"CASTING · {name.upper()}"[:26]
        if self.cast_session.get("state") == "connected":
            name = str(self.cast_session.get("device_name") or "CHROMECAST")
            return f"CAST READY · {name.upper()}"[:26]
        if self._chromecast_service is not None and self._chromecast_service.discovery_active():
            return "CAST · SEARCHING"
        return "CAST"

    def _init_program_metadata(self) -> None:
        cinema_service = self._cinema
        metadata_service = getattr(cinema_service, "metadata_service", None) if cinema_service is not None else None
        if metadata_service is None and cinema_service is not None:
            try:
                from metadata import MetadataService

                metadata_service = MetadataService(env=self.env)
                cinema_service.metadata_service = metadata_service
            except Exception:
                metadata_service = None
        if self.program_metadata_service is None:
            try:
                from program_metadata import ProgramMetadataService

                self.program_metadata_service = ProgramMetadataService(
                    env=self.env,
                    cinema_service=cinema_service,
                    metadata_service=metadata_service,
                )
            except Exception:
                self.program_metadata_service = None
        else:
            if getattr(self.program_metadata_service, "cinema_service", None) is None:
                self.program_metadata_service.cinema_service = cinema_service
            if getattr(self.program_metadata_service, "metadata_service", None) is None:
                self.program_metadata_service.metadata_service = metadata_service

    def _base_program_info(self, item: Mapping[str, Any], now: float) -> Dict[str, Any]:
        """Build honest local metadata without network access."""
        import program_metadata
        import schedule

        key = str(item.get("key") or "")
        category = str(item.get("category") or "")
        program = None
        try:
            program = schedule.current_program(dict(item), now)
        except Exception:
            program = None
        upcoming: List[Dict[str, Any]] = []
        if category not in ("live", "cinema") and program is not None:
            try:
                slots = schedule.half_hour_slots(now, 4)[1:]
                for index, slot in enumerate(slots, start=1):
                    nxt = schedule.placeholder_program(item, slot, now, slot_index=index)
                    upcoming.append({
                        "title": str(nxt.title),
                        "start_ts": float(nxt.start_ts or slot),
                        "end_ts": float(nxt.end_ts or slot + 1800),
                        "source": "MattFlix estimated placeholder schedule",
                        "verified": "estimated",
                    })
            except Exception:
                upcoming = []
        info = program_metadata.build_original_metadata(key, item, program, now, upcoming)
        if category == "live" and key != program_metadata.NASA_KEY:
            # Never invent a live program title before a real source answers.
            info.update({
                "title": "Loading program information...",
                "description": "",
                "verified": "pending",
                "live_status": "UNKNOWN",
                "source": program_metadata.LIVE_SOURCES.get(key, str(item.get("provider") or "Official live source resolver")),
                "status_note": "Waiting for verified broadcaster metadata.",
                "start_ts": None,
                "end_ts": None,
                "upcoming": [],
            })
        if category == "cinema":
            info.update({
                "title": "Loading program information...",
                "description": "",
                "verified": "pending",
                "live_status": "UNKNOWN",
                "source": "Local Cinema catalog + wall-clock schedule",
                "status_note": "Local schedule metadata is loading.",
                "start_ts": None,
                "end_ts": None,
            })
        return info

    def program_info(
        self,
        key: str,
        item: Optional[Mapping[str, Any]] = None,
        *,
        now_ts: Optional[float] = None,
        refresh: bool = True,
        selected_program: Any = None,
    ) -> Dict[str, Any]:
        """Return merged dynamic program metadata for guide, preview and playback."""
        import program_metadata

        chosen_item = dict(item) if item is not None else dict(self._channel_by_key.get(key) or {})
        if not chosen_item:
            chosen_item = {"key": key, "name": key}
        category = str(chosen_item.get("category") or "")
        current = time.time() if now_ts is None else float(now_ts)
        service = self.program_metadata_service
        if category == "cinema":
            info = None
            if service is not None and hasattr(service, "get_cinema"):
                try:
                    info = service.get_cinema(key, chosen_item, now=current, selected_program=selected_program)
                except Exception:
                    info = None
            if info is None:
                info = self._base_program_info(chosen_item, current)
                try:
                    import cinema

                    svc = self._service("cinema", self._make_cinema)
                    info.update(program_metadata.build_cinema_metadata(
                        key, chosen_item, svc, getattr(svc, "metadata_service", None), current,
                    ))
                except Exception:
                    pass
        elif category == "live" and service is not None:
            try:
                info = service.get(key, item=chosen_item, now=current, refresh=refresh)
            except Exception:
                info = self._base_program_info(chosen_item, current)
        else:
            info = self._base_program_info(chosen_item, current)
        info = dict(info)
        info["key"] = key
        info["channel_name"] = str(chosen_item.get("name") or info.get("channel_name") or key)
        info["channel_number"] = str(chosen_item.get("number") or info.get("channel_number") or "")
        info["name"] = info["channel_name"]
        info.setdefault("upcoming", [])
        if selected_program is not None:
            info = self._apply_selected_program(info, chosen_item, selected_program, current)
        info["verified_label"] = program_metadata.verified_label(info.get("verified"))
        info["freshness_label"] = program_metadata.freshness_label(
            info.get("freshness_ts"), current, str(info.get("verified") or ""),
        )
        start_end, elapsed, remaining = program_metadata.timing_labels(info, current)
        info["time_range"] = start_end
        info["elapsed_label"] = elapsed
        info["remaining_label"] = remaining
        info["channel_label"] = f"CH {str(info['channel_number']).zfill(2)} · {info['channel_name']}"
        return info

    def _apply_selected_program(
        self,
        info: Dict[str, Any],
        item: Mapping[str, Any],
        program: Any,
        now: float,
    ) -> Dict[str, Any]:
        category = str(item.get("category") or "")
        source = str(getattr(program, "source", "") or "placeholder")
        start = getattr(program, "start_ts", None)
        end = getattr(program, "end_ts", None)
        title = str(getattr(program, "title", "") or "")
        description = str(getattr(program, "description", "") or "")
        is_now = bool(start is not None and end is not None and float(start) <= now < float(end))
        if category == "live" and source in ("placeholder", "live-unavailable", "live-pending"):
            if is_now and str(info.get("verified")) in ("verified", "verified_stream"):
                return info
            pending = source == "live-pending"
            info.update({
                "title": "Loading program information..." if pending else "Program information unavailable",
                "description": (
                    "Source metadata refresh is running in the background."
                    if pending
                    else "No official schedule entry is available for this time. The stream title is shown only for the current live channel."
                ),
                "start_ts": start,
                "end_ts": end,
                "verified": "pending" if pending else "unavailable",
                "live_status": "UNKNOWN",
                "source": "No official schedule for this time",
                "status_note": "Program title is not invented.",
            })
            return info
        if category == "live":
            if title:
                info["title"] = title
                info["description"] = description or info.get("description") or ""
            if start is not None and end is not None:
                info["start_ts"] = float(start)
                info["end_ts"] = float(end)
            if source == "nasa-schedule":
                info["verified"] = "verified"
                info["source"] = "NASA+ official scheduled-video API"
                if description:
                    info["description"] = description
            return info
        if category == "cinema":
            if title:
                if str(info.get("title") or "").lower() != title.lower():
                    info["title"] = clean_title(title)
                info["description"] = description or info.get("description") or ""
            if start is not None and end is not None:
                info["start_ts"] = float(start)
                info["end_ts"] = float(end)
            return info
        if title:
            info["title"] = title
            info["description"] = description or item.get("tagline") or info.get("description") or ""
        if start is not None and end is not None:
            info["start_ts"] = float(start)
            info["end_ts"] = float(end)
        return info

    def guide_program_info(
        self,
        chosen: Optional[UIItem],
        program: Any,
        *,
        now_ts: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Metadata for the program selected in the guide, synchronized with the channel."""
        if chosen is None:
            return {}
        key = str(chosen.extra.get("key") or "")
        raw = chosen.extra.get("raw") if isinstance(chosen.extra, Mapping) else {}
        now = time.time() if now_ts is None else float(now_ts)
        return self.program_info(key, raw if isinstance(raw, Mapping) else None, now_ts=now, refresh=True, selected_program=program)

    def show_info_overlay(self, *, pinned: bool = False, seconds: float = 6.0) -> None:
        self.info_overlay_open = True
        self.info_overlay_pinned = bool(pinned)
        self.info_overlay_channel = self._info_channel_key()
        self.info_overlay_until = float(self.clock()) + max(1.0, float(seconds))

    def toggle_info_overlay(self) -> None:
        if self.info_overlay_open and self.info_overlay_pinned:
            self.info_overlay_open = False
            self.info_overlay_pinned = False
            return
        self.show_info_overlay(pinned=True)

    def close_info_overlay(self) -> None:
        self.info_overlay_open = False
        self.info_overlay_pinned = False

    def _info_channel_key(self) -> str:
        if self.overlay == "guide":
            rows = self.guide_rows()
            if rows:
                chosen = rows[_wrap_index(self.guide_index, len(rows))]
                return str(chosen.extra.get("key") or self.tuned_channel)
        return str(self.playback.get("channel_key") or self.playback.get("channel") or self.tuned_channel)

    def info_overlay_data(self) -> Dict[str, Any]:
        key = self._info_channel_key()
        item = self._channel_by_key.get(key) or self.current_channel_item()
        if not item:
            return {}
        if self.overlay == "guide":
            rows = self.guide_rows()
            if rows:
                chosen = rows[_wrap_index(self.guide_index, len(rows))]
                program = self.guide_selected_program(chosen)
                return self.guide_program_info(chosen, program)
        return self.program_info(key, item, refresh=True)

    def _sync_program_metadata(self, *, refresh: bool = True) -> None:
        if self.playback.get("kind") != "channel":
            return
        key = str(self.playback.get("channel_key") or self.playback.get("channel") or "")
        if not key:
            return
        item = self._channel_by_key.get(key) or self.current_channel_item()
        if not item:
            return
        info = self.program_info(key, item, refresh=refresh)
        self.playback["program_metadata"] = info
        self.playback["program_title"] = info.get("title", "")
        self.playback["program_live_status"] = info.get("live_status", "UNKNOWN")
        self.playback["program_verified"] = info.get("verified_label", "")
        self.playback["program_freshness"] = info.get("freshness_label", "")
        self.playback["meta"] = f"NOW: {info.get('title') or 'Program information unavailable'}"
        if info.get("description"):
            self.playback["description"] = str(info["description"])

    def _load_auxiliary_data(self) -> None:
        # News: cached offline snapshot only (no network fetch).
        try:
            if self._news is None:
                from news import NewsService

                self._news = NewsService(network_enabled=False)
            self.news_snapshot = self._news.snapshot()
        except Exception as exc:
            self.news_snapshot = {"items": [], "status_text": f"OFFLINE ({type(exc).__name__})"}

        # Fictional sample weather/tasks, clearly labelled as samples.
        self.weather = self._load_sample_json("weather.json.example")
        tasks_raw = self._load_sample_json("tasks.json.example")
        self.tasks = []
        for task in tasks_raw.get("tasks", []) if isinstance(tasks_raw, dict) else []:
            if not isinstance(task, Mapping):
                continue
            self.tasks.append({
                "id": str(task.get("id") or task.get("title") or "task"),
                "title": str(task.get("title") or "Untitled task"),
                "detail": str(task.get("detail") or ""),
                "due": str(task.get("due") or ""),
                "priority": str(task.get("priority") or "normal"),
                "done": bool(task.get("done", False)),
            })
        if not self.tasks:
            self.tasks = [
                {"id": "sample-1", "title": "Check the daily briefing", "detail": "Sample dashboard row for the prototype.", "due": "Today", "priority": "normal", "done": False},
                {"id": "sample-2", "title": "Pick a movie night title", "detail": "Open Movies and press F to favorite a title.", "due": "Evening", "priority": "low", "done": False},
            ]
        self.tomorrow_items = [str(item.get("title") or "") for item in tasks_raw.get("tomorrow", []) if isinstance(item, Mapping)] if isinstance(tasks_raw, dict) else []

    @staticmethod
    def _load_sample_json(filename: str) -> Dict[str, Any]:
        try:
            raw = json.loads((ROOT / filename).read_text(encoding="utf-8"))
            return raw if isinstance(raw, dict) else {}
        except (OSError, ValueError, TypeError):
            return {}

    def _channel_program(self, item: Mapping[str, Any]) -> Tuple[str, str]:
        key = str(item.get("key") or "")
        now = self.clock()
        cached = self._program_cache.get(key)
        if cached is not None and abs(now - cached[0]) < 20.0:
            return cached[1], cached[2]
        try:
            info = self.program_info(key, item, refresh=False)
            title = str(info.get("title") or "Program information unavailable")
            detail = str(info.get("description") or item.get("tagline") or "")
        except Exception:
            title = "Program information unavailable"
            detail = str(item.get("tagline") or "")
        self._program_cache[key] = (now, title, detail)
        return title, detail

    # -------------------------------------------------------------- section data
    @property
    def channels(self) -> List[Dict[str, Any]]:
        return self._channels

    def channel_items(self) -> List[UIItem]:
        query = self.live_query.strip().lower()
        rows: List[UIItem] = []
        for item in self._channels:
            key = str(item.get("key") or "")
            name = str(item.get("name") or key)
            number = str(item.get("number") or "")
            tagline = str(item.get("tagline") or "")
            program_title, _ = self._channel_program(item)
            haystack = f"{number} {name} {item.get('station', '')} {tagline}".lower()
            if query and query not in haystack:
                continue
            badge = "LIVE TV" if item.get("category") == "live" else "ASCII"
            if key == "vulnwatch":
                badge = "READ-ONLY"
            rows.append(UIItem(
                id=f"channel:{key}", title=name, subtitle=f"CH {number.zfill(2)} · {item.get('station', '')}",
                meta=f"NOW: {program_title}", description=tagline, badge=badge,
                artwork="backdrop", kind="channel", number=number, live=True,
                extra={"key": key, "raw": dict(item)},
            ))
        return rows

    def current_channel_item(self) -> Dict[str, Any]:
        return self._channel_by_key.get(self.tuned_channel) or (self._channels[0] if self._channels else {})

    def _media_ui_item(self, movie: Any, *, prefix: Optional[str] = None) -> UIItem:
        od = self.ondemand
        info = od.info(movie) if od is not None else {}
        kind = str(getattr(movie, "media_kind", "movie") or "movie")
        movie_id = str(getattr(movie, "movie_id", "") or clean_title(getattr(movie, "title", "")))
        prefix = prefix or ("episode" if kind == "episode" else "movie")
        title = str(info.get("title") or clean_title(getattr(movie, "title", "")))
        if kind == "episode":
            title = clean_title(getattr(movie, "title", "")) or title
        series = clean_series_title(str(info.get("series") or getattr(movie, "series", "") or ""))
        season = int(getattr(movie, "season", 0) or 0)
        number = int(getattr(movie, "episode", 0) or 0)
        genres = [str(g) for g in (info.get("genres") or ())]
        genres_text = ", ".join(g.title() for g in genres[:4])
        duration = format_duration(getattr(movie, "duration", 0.0))
        overview = str(info.get("overview") or "").strip()
        if not overview:
            if kind == "episode" and series:
                overview = f"Episode {number} of season {season} from {series}. No description is available for this title."
            else:
                overview = "No description is available for this title."
        year = int(info.get("year", 0) or 0)
        rating = float(info.get("rating", 0.0) or 0.0)
        if kind == "episode":
            row_title = ep_title = title
            full_title = f"{series} · S{season:02d}E{number:02d}" if series else title
            subtitle = full_title if series else (genres_text or "Personal Cinema")
            meta = f"{duration} · S{season:02d}E{number:02d}" + (f" · {year}" if year else "")
            badge = "EPISODE"
        else:
            full_title = title
            row_title = title
            subtitle = " · ".join(part for part in (genres_text or "Personal Cinema", str(year) if year else "") if part)
            meta = f"{duration} · LOCAL LIBRARY" + (f" · ★ {rating:.1f}" if rating > 0 else "")
            badge = "MOVIE"
        extra: Dict[str, Any] = {
            "raw": movie,
            "info": info,
            "poster": str(info.get("poster") or ""),
            "backdrop": str(info.get("backdrop") or ""),
            "favorite": bool(od.is_favorite(movie)) if od is not None else False,
            "mylist": bool(od.is_in_my_list(movie)) if od is not None else False,
            "progress": float(od.progress_fraction(movie)) if od is not None else 0.0,
            "resume": float(od.resume_position(movie)) if od is not None else 0.0,
            "episode_title": ep_title if kind == "episode" else "",
        }
        return UIItem(
            id=f"{prefix}:{movie_id}", title=row_title, subtitle=subtitle,
            meta=meta, description=overview, badge=badge, artwork="poster",
            kind="episode" if kind == "episode" else "movie", duration=duration,
            extra=extra,
        )

    def ondemand_filter_options(self) -> List[Tuple[str, str]]:
        from ondemand import FILTERS

        return list(FILTERS)

    def ondemand_genre_options(self) -> List[str]:
        options = [""]
        try:
            options.extend(self.ondemand.genres())
        except Exception:
            pass
        return options

    def ondemand_items(self) -> List[UIItem]:
        """On-demand catalog rows: movies and episodes from the shared catalog."""
        return self._browse_media_items("ondemand")

    # ------------------------------------------------------------ universal search
    def search_source_options(self) -> List[Tuple[str, str]]:
        return list(SOURCE_TABS)

    def search_source_label(self) -> str:
        return SOURCE_LABELS.get(self.search_source, "ALL SOURCES")

    def set_search_source(self, source: str) -> None:
        key = str(source or "all")
        if key not in SOURCE_LABELS:
            return
        self.search_source = key
        self.focus["search"] = 0
        self._notify(f"SEARCH SOURCE · {self.search_source_label()}")

    def cycle_search_source(self, delta: int = 1) -> None:
        keys = [key for key, _label in SOURCE_TABS]
        if not keys:
            return
        current = self.search_source if self.search_source in keys else "all"
        self.search_source = keys[_wrap_index(keys.index(current) + delta, len(keys))]
        self.focus["search"] = 0
        self._notify(f"SEARCH SOURCE · {self.search_source_label()}")

    def open_universal_search(self) -> None:
        """Open the universal search page (or the existing scoped search)."""
        if self.section in ("movies", "ondemand", "series", "youtube"):
            # Preserve the existing section-scoped search shortcut there.
            self.open_keyboard_for_section()
            return
        self.go_section("search")
        self.open_keyboard("universal")

    def universal_search(self, query: str) -> List[SearchResult]:
        clean = _SPACES.sub(" ", str(query or "")).strip()[:64]
        self.search_query = clean
        self.focus["search"] = 0
        service = self.search_service
        if service is None:
            self._notify("SEARCH SERVICE UNAVAILABLE")
            return []
        meta = getattr(self._cinema, "metadata_service", None) if self._cinema is not None else None
        if meta is None and self.ondemand is not None:
            meta = getattr(self.ondemand, "metadata_service", None)
        service.set_context(
            ondemand=self.ondemand, downloads=self.downloads, youtube=self.youtube,
            metadata_service=meta, env=self.env,
        )
        results = service.search(clean)
        self._search_revision_seen = service.revision
        return results

    def search_results(self, source: Optional[str] = None) -> List[SearchResult]:
        service = self._search_service
        if service is None:
            return []
        return service.results(self.search_source if source is None else source)

    def search_status_text(self) -> str:
        service = self._search_service
        return service.provider_summary() if service is not None else "SEARCH UNAVAILABLE"

    def _search_task_for(self, result: Any) -> Dict[str, Any]:
        manager = self._downloads
        if manager is None:
            return {}
        title_key = _norm_search(_result_get(result, "title", ""))
        try:
            for task in getattr(getattr(manager, "queue", None), "tasks", {}).values():
                if _norm_search(getattr(task, "title", "")) != title_key:
                    continue
                try:
                    progress = dict(manager.progress_info(task) or {})
                except Exception:
                    progress = {}
                return {
                    "task_id": str(getattr(task, "task_id", "") or ""),
                    "status": str(getattr(task, "status", "") or ""),
                    "progress": progress,
                }
        except Exception:
            return {}
        return {}

    def search_items(self) -> List[UIItem]:
        """Map grouped results to shared UI rows (poster, metadata, providers)."""
        rows: List[UIItem] = []
        for result in self.search_results():
            raw_key = str(_result_get(result, "key", "") or "")
            if not raw_key:
                grouped_fn = _result_get(result, "grouped_id", None)
                raw_key = str(grouped_fn() if callable(grouped_fn) else "")
            key = raw_key
            kind = str(_result_get(result, "kind", "movie") or "movie")
            title = str(_result_get(result, "title", "Untitled") or "Untitled")
            year = int(_result_get(result, "year", 0) or 0)
            rating = float(_result_get(result, "rating", 0.0) or 0.0)
            runtime = str(_result_get(result, "runtime", "") or "")
            synopsis = str(_result_get(result, "synopsis", "") or "")
            poster = str(_result_get(result, "poster", "") or "")
            providers = tuple(_result_get(result, "providers", ()) or ())
            qualities = tuple(_result_get(result, "qualities", ()) or ())
            downloaded = bool(_result_get(result, "downloaded", False))
            resume = float(_result_get(result, "resume", 0.0) or 0.0)
            progress = float(_result_get(result, "progress", 0.0) or 0.0)
            series = str(_result_get(result, "series", "") or "")
            season = int(_result_get(result, "season", 0) or 0)
            episode = int(_result_get(result, "episode", 0) or 0)
            genres = tuple(_result_get(result, "genres", ()) or ())
            task = self._search_task_for(result)
            download_status = str(_result_get(result, "download_status", "") or task.get("status") or "")
            download_progress = float(_result_get(result, "download_progress", 0.0) or 0.0)
            task_progress = task.get("progress") or {}
            if isinstance(task_progress, Mapping):
                download_progress = max(download_progress, float(task_progress.get("progress") or 0.0))
            info = {
                "title": title, "year": year, "rating": rating,
                "overview": synopsis, "series": series,
                "season": season, "episode": episode,
                "genres": genres, "runtime": runtime,
                "resolution": ", ".join(q.upper() for q in qualities),
                "poster": poster,
            }
            subtitle_bits = [kind.upper()]
            if series and kind in ("episode", "series"):
                subtitle_bits.append(series)
            if kind == "episode" and (season or episode):
                subtitle_bits.append(f"S{season:02d}E{episode:02d}")
            if year:
                subtitle_bits.append(str(year))
            if rating > 0:
                subtitle_bits.append(f"★ {rating:.1f}")
            if runtime:
                subtitle_bits.append(runtime)
            provider_names = [SOURCE_LABELS.get(pid, pid.upper()) for pid in providers]
            meta_bits = [" · ".join(provider_names) or "SOURCE"]
            meta_bits.append("DOWNLOADED" if downloaded else ("DOWNLOADING" if download_status in ("downloading", "paused", "approved", "awaiting_approval") else "NOT DOWNLOADED"))
            if qualities:
                meta_bits.append("QUALITY " + ", ".join(q.upper() for q in qualities))
            if download_status:
                meta_bits.append(f"{download_status.replace('_', ' ').upper()} {int(round(download_progress * 100))}%")
            extra = {
                "search_result": True,
                "result": result,
                "result_key": key,
                "poster": poster,
                "info": info,
                "mylist": key in self.search_my_list,
                "favorite": self.search_votes.get(key, 0) > 0,
                "vote": self.search_votes.get(key, 0),
                "progress": max(progress, download_progress),
                "resume": resume,
                "download": task,
                "providers": providers,
                "downloaded": downloaded,
            }
            rows.append(UIItem(
                id=f"search:{key or len(rows)}",
                title=title, subtitle=" · ".join(bit for bit in subtitle_bits if bit),
                meta=" · ".join(bit for bit in meta_bits if bit),
                description=synopsis or "No description is available for this title.",
                badge=kind.upper(), artwork="poster", kind="search_result",
                duration=runtime, url=str(_result_get(result, "watch_url", "") or _result_get(result, "url", "") or ""),
                extra=extra,
            ))
        return rows

    def build_search_ui_items(self) -> List[UIItem]:
        return self.search_items()

    def search_result_actions(self, result: Any) -> List[Dict[str, str]]:
        key = str(_result_get(result, "key", "") or "")
        kind = str(_result_get(result, "kind", "movie") or "movie")
        downloaded = bool(_result_get(result, "downloaded", False))
        local_ids = tuple(_result_get(result, "local_movie_ids", ()) or ())
        resume = float(_result_get(result, "resume", 0.0) or 0.0)
        providers = tuple(_result_get(result, "providers", ()) or ())
        watch_url = str(_result_get(result, "watch_url", "") or _result_get(result, "url", "") or "")
        vote = int(self.search_votes.get(key, 0) or 0)
        in_list = key in self.search_my_list
        task = self._search_task_for(result)
        status = str(_result_get(result, "download_status", "") or task.get("status") or "")
        progress = float(_result_get(result, "download_progress", 0.0) or 0.0)
        if isinstance(task.get("progress"), Mapping):
            progress = max(progress, float(task["progress"].get("progress") or 0.0))
        if downloaded or local_ids:
            download_label = "ALREADY DOWNLOADED"
        elif status == "awaiting_approval":
            download_label = "APPROVE DOWNLOAD"
        elif status == "approved":
            download_label = "START DOWNLOAD"
        elif status == "downloading":
            download_label = "PAUSE DOWNLOAD"
        elif status == "paused":
            download_label = "RESUME DOWNLOAD"
        elif status in ("failed", "cancelled"):
            download_label = "RETRY DOWNLOAD"
        elif status == "duplicate":
            download_label = "DUPLICATE BLOCKED"
        else:
            download_label = "REQUEST DOWNLOAD"
        watch_local_label = f"RESUME {format_clock(resume)}" if resume > 0 else "WATCH LOCALLY"
        if "youtube" in providers:
            provider_label = "WATCH ON YOUTUBE"
        elif any(pid not in ("local_r510", "local_downloads", "tmdb", "smart_downloads") for pid in providers):
            provider_label = "WATCH THROUGH PROVIDER"
        else:
            provider_label = "WATCH THROUGH PROVIDER"
        return [
            {"id": "watch_local", "label": watch_local_label},
            {"id": "watch_provider", "label": provider_label},
            {"id": "request_download", "label": download_label},
            {"id": "download_quality", "label": f"QUALITY · {self.search_quality.upper()}"},
            {"id": "mylist", "label": "REMOVE FROM MY LIST" if in_list else "ADD TO MY LIST"},
            {"id": "like", "label": "LIKED" if vote > 0 else "LIKE"},
            {"id": "dislike", "label": "DISLIKED" if vote < 0 else "DISLIKE"},
            {"id": "cast", "label": "CAST"},
            {"id": "episodes", "label": "VIEW EPISODES" if kind in ("series", "episode") else "SEASONS & EPISODES"},
            {"id": "back", "label": "BACK"},
        ]

    def _downloaded_local_raw(self, result: Any) -> Optional[Any]:
        """Build a verified local media handle for a downloaded search result.

        Imported downloads may not yet be in the on-demand catalog.  Only
        regular media files inside the Smart Downloads library are accepted;
        the handle is registered in memory for playback and never written back
        to the catalog.
        """
        od = self.ondemand
        manager = self._downloads
        if od is None or manager is None:
            return None
        root = os.path.realpath(str(getattr(manager, "library_dir", "") or ""))
        if not root or not os.path.isdir(root):
            return None
        ext_ok = {".mp4", ".mkv", ".avi", ".mov", ".m4v", ".webm", ".ts", ".mpg", ".mpeg", ".wmv"}
        for candidate in tuple(_result_get(result, "local_paths", ()) or ()):
            text = str(candidate or "")
            if not text or os.path.islink(text):
                continue
            real = os.path.realpath(text)
            if not real.startswith(root + os.sep):
                continue
            try:
                if not os.path.isfile(real) or os.path.getsize(real) <= 0:
                    continue
            except OSError:
                continue
            name = os.path.basename(real)
            ext = os.path.splitext(name)[1].lower()
            if not name or name.startswith(".") or ext not in ext_ok:
                continue
            from types import SimpleNamespace

            kind = str(_result_get(result, "kind", "movie") or "movie")
            media_kind = "episode" if kind in ("episode", "series") else "movie"
            title = str(_result_get(result, "title", "") or os.path.splitext(name)[0])
            movie_id = "download:" + hashlib.sha1(real.encode("utf-8")).hexdigest()[:12]
            try:
                mtime = float(os.path.getmtime(real))
                size = int(os.path.getsize(real))
            except OSError:
                mtime, size = 0.0, 0
            raw = SimpleNamespace(
                movie_id=movie_id, title=title, source="local", path=real,
                media_kind=media_kind,
                series=str(_result_get(result, "series", "") or ""),
                season=int(_result_get(result, "season", 0) or 0),
                episode=int(_result_get(result, "episode", 0) or 0),
                genres=tuple(_result_get(result, "genres", ()) or ()),
                duration=0.0, effective_duration=0.0, metadata_known=True,
                width=0, height=0, size=size, extension=ext, mtime=mtime,
                episode_title="",
            )
            register = getattr(od, "register_local_media", None)
            if callable(register):
                register(raw)
            return raw
        return None

    def _find_local_raw(self, result: Any) -> Optional[Any]:
        od = self.ondemand
        if od is None:
            return None
        for movie_id in tuple(_result_get(result, "local_movie_ids", ()) or ()):
            raw = od.find(str(movie_id))
            if raw is not None:
                return raw
        title_key = _token_search(_result_get(result, "title", ""))
        series_key = _token_search(_result_get(result, "series", ""))
        for movie in od.all_media():
            info = od.info(movie)
            candidates = {
                _token_search(getattr(movie, "title", "")),
                _token_search(info.get("title", "")),
                _token_search(info.get("series", "")),
                _token_search(getattr(movie, "series", "")),
            }
            if (title_key and title_key in candidates) or (series_key and series_key in candidates):
                return movie
        return self._downloaded_local_raw(result)

    def _activate_search_result_action(self, action_id: str, result: Any) -> None:
        key = str(_result_get(result, "key", "") or "")
        if action_id == "watch_local":
            raw = self._find_local_raw(result)
            if raw is None:
                self._notify("LOCAL FILE NOT FOUND IN CATALOG")
                return
            kind = "episode" if str(getattr(raw, "media_kind", "")) == "episode" else "movie"
            self._open_playback_item(self._media_ui_item(raw, prefix=kind))
            return
        if action_id == "watch_provider":
            providers = tuple(_result_get(result, "providers", ()) or ())
            url = str(_result_get(result, "watch_url", "") or _result_get(result, "url", "") or "")
            if url and ("youtube" in providers or str(_result_get(result, "kind", "")) == "youtube"):
                video_id = str(_result_get(result, "youtube_video_id", "") or "")
                item = UIItem(
                    id=f"youtube:{video_id or url}",
                    title=str(_result_get(result, "title", "YouTube")),
                    subtitle=str(_result_get(result, "series", "YouTube")),
                    meta=str(_result_get(result, "runtime", "")),
                    description=str(_result_get(result, "synopsis", "")),
                    badge="YOUTUBE", artwork="thumb", kind="youtube", url=url,
                    duration=str(_result_get(result, "runtime", "")),
                    extra={"video_id": video_id, "fixture": False},
                )
                self._open_youtube_item(item)
                return
            self._notify("NO AUTHORIZED PLAYBACK SOURCE FOR THIS RESULT")
            return
        if action_id == "request_download":
            manager = self.downloads
            if manager is None:
                self._notify("SMART DOWNLOADS UNAVAILABLE")
                return
            if bool(_result_get(result, "downloaded", False)) or tuple(_result_get(result, "local_movie_ids", ()) or ()):
                self._notify("ALREADY AVAILABLE LOCALLY")
                return
            existing_task = self._search_task_for(result)
            existing_id = str(existing_task.get("task_id") or "")
            current = manager.get(existing_id) if existing_id else None
            if current is not None:
                status = str(current.status or "")
                if status == "awaiting_approval":
                    if manager.approve(existing_id):
                        started = manager.start_task(existing_id)
                        self._notify("DOWNLOAD APPROVED · STARTED" if started else "DOWNLOAD APPROVED · READY TO START")
                    else:
                        self._notify("TASK IS NOT AWAITING APPROVAL")
                elif status == "approved":
                    started = manager.start_task(existing_id)
                    self._notify("DOWNLOAD STARTED" if started else "DOWNLOAD ALREADY STARTING")
                elif status == "downloading":
                    manager.pause(existing_id)
                    self._notify("DOWNLOAD PAUSED")
                elif status == "paused":
                    if manager.resume(existing_id):
                        started = manager.start_task(existing_id)
                        self._notify("DOWNLOAD RESUMED" if started else "DOWNLOAD READY TO RESUME")
                    else:
                        self._notify("TASK CANNOT BE RESUMED")
                elif status in ("failed", "cancelled"):
                    if manager.retry(existing_id):
                        started = manager.start_task(existing_id)
                        self._notify("DOWNLOAD RETRIED · STARTED" if started else "DOWNLOAD RETRIED")
                    else:
                        self._notify("TASK CANNOT BE RETRIED")
                elif status == "imported":
                    self._notify("ALREADY DOWNLOADED")
                elif status == "duplicate":
                    self._notify("DUPLICATE REQUEST BLOCKED")
                else:
                    self._notify(f"DOWNLOAD {status.replace('_', ' ').upper()}"[:140])
                self._refresh_search_detail_item(key)
                return
            entry = _result_get(result, "download_entry", {}) or {}
            if not isinstance(entry, Mapping) or not entry:
                kind = str(_result_get(result, "kind", "movie") or "movie")
                entry = {
                    "title": str(_result_get(result, "title", "") or ""),
                    "media_type": "tv" if kind in ("series", "episode") else "movie",
                    "series": str(_result_get(result, "series", "") or ""),
                    "season": int(_result_get(result, "season", 0) or 0),
                    "episode": int(_result_get(result, "episode", 0) or 0),
                }
            try:
                task = manager.request_download(dict(entry), quality=self.search_quality)
            except ValueError as exc:
                self._notify(str(exc).upper()[:140])
                return
            if manager.automatic_enabled:
                manager.start_task(task.task_id)
                self._notify("AUTOMATIC ACQUISITION STARTED · APPROVED LOCAL SOURCE")
            else:
                self._notify(f"DOWNLOAD QUEUED · QUALITY {self.search_quality.upper()} · APPROVAL REQUIRED")
            self._refresh_search_detail_item(key)
            return
        if action_id == "download_quality":
            options = list(QUALITY_OPTIONS)
            current = self.search_quality if self.search_quality in options else options[1]
            self.search_quality = options[(options.index(current) + 1) % len(options)]
            self._notify(f"DOWNLOAD QUALITY · {self.search_quality.upper()}")
            self._refresh_search_detail_item(key)
            return
        if action_id == "mylist":
            raw = self._find_local_raw(result)
            if raw is not None and self.ondemand is not None:
                active = bool(self.ondemand.toggle_my_list(raw))
                if active:
                    self.search_my_list.add(key)
                else:
                    self.search_my_list.discard(key)
                self._notify("ADDED TO MY LIST" if active else "REMOVED FROM MY LIST")
            else:
                if key in self.search_my_list:
                    self.search_my_list.discard(key)
                    self._notify("REMOVED FROM MY LIST")
                else:
                    self.search_my_list.add(key)
                    self._notify("ADDED TO MY LIST")
            self._refresh_search_detail_item(key)
            return
        if action_id in ("like", "dislike"):
            target = 1 if action_id == "like" else -1
            current = int(self.search_votes.get(key, 0) or 0)
            self.search_votes[key] = 0 if current == target else target
            self._notify("LIKED" if self.search_votes[key] > 0 else ("DISLIKED" if self.search_votes[key] < 0 else "RATING CLEARED"))
            self._refresh_search_detail_item(key)
            return
        if action_id == "cast":
            raw = self._find_local_raw(result)
            if raw is None:
                self._notify("CAST UNAVAILABLE · NO LOCAL AUTHORIZED SOURCE")
                return
            kind = "episode" if str(getattr(raw, "media_kind", "")) == "episode" else "movie"
            media_item = self._media_ui_item(raw, prefix=kind)
            self.detail = {"item": media_item}
            self.detail_action_index = 0
            self.open_cast_dialog()
            return
        if action_id == "episodes":
            self._search_view_episodes(result)
            return
        if action_id == "back":
            self.back()
            return

    def _refresh_search_detail_item(self, key: str) -> None:
        item = self.detail.get("item") if isinstance(self.detail, Mapping) else None
        if item is None or item.kind != "search_result":
            return
        current_key = str((item.extra.get("result_key") if isinstance(item.extra, Mapping) else "") or "")
        if current_key != key:
            return
        for candidate in self.search_items():
            if str(candidate.extra.get("result_key") or "") == key:
                self.detail["item"] = candidate
                break

    def _search_view_episodes(self, result: Any) -> None:
        od = self.ondemand
        series = str(_result_get(result, "series", "") or "")
        if not series and str(_result_get(result, "kind", "")) in ("series", "episode"):
            series = str(_result_get(result, "title", "") or "")
        episodes = []
        if od is not None and series:
            try:
                episodes = list(od.episodes_for(series) or [])
            except Exception:
                episodes = []
        raw = self._find_local_raw(result)
        if not episodes and raw is not None and str(getattr(raw, "media_kind", "")) == "episode":
            series = str(getattr(raw, "series", "") or series)
            episodes = list(od.episodes_for(series) or []) if od is not None else []
        if not episodes:
            self._notify("NO LOCAL EPISODES AVAILABLE FOR THIS TITLE")
            return
        self.detail = {}
        self.overlay = None
        self.go_section("series")
        self.series_query = series
        rows = self.series_items()
        self.series_index = 0
        target = _token_search(series)
        for index, row in enumerate(rows):
            if target and target in _token_search(row.title):
                self.series_index = index
                break
        self.series_focus = "episodes"
        self.episode_index = 0
        if raw is not None and str(getattr(raw, "media_kind", "")) == "episode":
            raw_series = str(getattr(raw, "series", "") or series)
            self.series_query = raw_series
            rows = self.series_items()
            for index, row in enumerate(rows):
                if _token_search(raw_series) in _token_search(row.title) or _token_search(row.title) in _token_search(raw_series):
                    self.series_index = index
                    break
            for index, ep in enumerate(self.series_episode_items()):
                if str(ep.extra.get("raw").movie_id if hasattr(ep.extra.get("raw"), "movie_id") else "") == str(getattr(raw, "movie_id", "")):
                    self.episode_index = index
                    break
        self.focus_region = "content"
        self._notify(f"SEASONS & EPISODES · {series.upper()}"[:140])

    def downloads_tab_label(self) -> str:
        return dict(SMART_DOWNLOAD_TABS).get(self.downloads_tab, self.downloads_tab.upper())

    def downloads_tab_rows(self, tab: Optional[str] = None) -> List[Dict[str, Any]]:
        manager = self.downloads
        if manager is None:
            return []
        try:
            return list(manager.tab_rows(tab or self.downloads_tab) or [])
        except Exception as exc:
            self.catalog_error = f"{type(exc).__name__}: {exc}"
            return []

    def downloads_items(self) -> List[UIItem]:
        """Smart Downloads rows for the active tab."""
        tab = self.downloads_tab
        rows = self.downloads_tab_rows(tab)
        items: List[UIItem] = []
        if tab == "settings":
            for row in rows:
                rid = str(row.get("id") or "")
                desc = str(row.get("description") or "")
                items.append(UIItem(
                    id=f"download_setting:{rid}", title=str(row.get("label") or rid),
                    subtitle=str(row.get("value") or ""), meta=str(row.get("kind") or "").upper()
                    + (" · SETTING" if row.get("kind") != "static" else " · READ ONLY"),
                    description=desc, badge="SETTING", artwork="none", kind="download_setting",
                    extra={"row": row, "setting_id": rid},
                ))
            return items
        for row in rows:
            kind = str(row.get("kind") or "download_discover")
            extra = dict(row)
            entry = row.get("entry")
            if isinstance(entry, Mapping):
                extra["reason"] = str(entry.get("reason") or row.get("subtitle") or "")
                extra["overview"] = str(entry.get("overview") or "")
                extra["entry"] = dict(entry)
            items.append(UIItem(
                id=f"{kind}:{str(row.get('title') or len(items)).lower().replace(' ', '_')}",
                title=str(row.get("title") or "Untitled"),
                subtitle=str(row.get("subtitle") or ""),
                meta=str(row.get("meta") or ""),
                description=str(row.get("description") or (entry.get("overview") if isinstance(entry, Mapping) else "") or ""),
                badge="SMART DOWNLOADS", artwork="none", kind=kind, extra=extra,
            ))
        return items

    def cycle_downloads_tab(self, delta: int = 1) -> None:
        if self.overlay is not None:
            return
        index = SMART_DOWNLOAD_TAB_KEYS.index(self.downloads_tab) if self.downloads_tab in SMART_DOWNLOAD_TAB_KEYS else 0
        self.downloads_tab = SMART_DOWNLOAD_TAB_KEYS[_wrap_index(index + delta, len(SMART_DOWNLOAD_TAB_KEYS))]
        self.focus["downloads"] = 0
        self._downloads_auto_confirm = False
        self._notify(f"SMART DOWNLOADS · {self.downloads_tab_label()}")

    def set_downloads_tab(self, tab: str) -> None:
        if tab not in SMART_DOWNLOAD_TAB_KEYS:
            return
        self.downloads_tab = tab
        self.focus["downloads"] = 0
        self._downloads_auto_confirm = False
        if self.overlay is None and self.section == "downloads":
            self._notify(f"SMART DOWNLOADS · {self.downloads_tab_label()}")

    def _current_downloads_item(self) -> Optional[UIItem]:
        items = self.downloads_items()
        if not items:
            return None
        return items[_wrap_index(self.focus_index("downloads"), len(items))]

    def _refresh_downloads(self) -> None:
        manager = self.downloads
        if manager is None:
            self._notify("SMART DOWNLOADS UNAVAILABLE")
            return
        if self.downloads_tab in ("discover", "recommended"):
            try:
                entries = manager.refresh_discovery()
            except Exception as exc:
                self._notify(f"DISCOVERY UNAVAILABLE: {type(exc).__name__}")
                return
            message = manager.discovery_status()
            if manager.settings.ollama_enabled:
                ollama = manager.refresh_ollama_recommendations()
                message += f" · OLLAMA {ollama.get('status', '')}"
            self._notify(message or f"DISCOVERY REFRESHED · {len(entries)} TITLES")
        elif self.downloads_tab == "failed":
            self._retry_download_selected()
        else:
            self._notify("PRESS TAB LEFT/RIGHT TO SWITCH SMART DOWNLOADS TAB")

    def _activate_download_setting(self, row_id: str, delta: int = 1) -> None:
        manager = self.downloads
        if manager is None:
            return
        if row_id == "mode":
            if manager.automatic_enabled:
                manager.toggle_automatic()
                self._downloads_auto_confirm = False
                self._notify("ACQUISITION MODE: APPROVAL ONLY")
                return
            if not self._downloads_auto_confirm:
                self._downloads_auto_confirm = True
                self._notify("PRESS ENTER AGAIN TO APPROVE AUTOMATIC ACQUISITION")
                return
            ok = manager.toggle_automatic(owner_approval=True)
            self._downloads_auto_confirm = False
            self._notify("ACQUISITION MODE: AUTOMATIC (OWNER APPROVED)" if ok else "AUTOMATIC MODE NOT ENABLED")
            return
        self._downloads_auto_confirm = False
        message = manager.cycle_setting(row_id, delta)
        if message:
            self._notify(message)

    def _activate_download_row(self) -> None:
        manager = self.downloads
        if manager is None:
            self._notify("SMART DOWNLOADS UNAVAILABLE")
            return
        item = self._current_downloads_item()
        if item is None:
            if self.downloads_tab in ("discover", "recommended"):
                self._notify("NO TITLES YET · PRESS R TO REFRESH")
            return
        if self.downloads_tab == "settings":
            self._activate_download_setting(str(item.extra.get("setting_id") or ""))
            return
        self._downloads_auto_confirm = False
        if self.downloads_tab in ("discover", "recommended"):
            entry = item.extra.get("entry") or {}
            try:
                task = manager.request_download(entry)
            except ValueError as exc:
                self._notify(str(exc))
                return
            if manager.automatic_enabled:
                manager.start_task(task.task_id)
                self._notify("AUTOMATIC ACQUISITION STARTED · APPROVED LOCAL SOURCE")
            else:
                self._notify("DOWNLOAD QUEUED · OWNER APPROVAL REQUIRED")
            return
        task = item.extra.get("task")
        if task is None:
            return
        if self.downloads_tab == "queue":
            if manager.approve(task.task_id):
                manager.start_task(task.task_id)
                self._notify("APPROVED · DOWNLOAD STARTED")
            else:
                self._notify("TASK IS NOT AWAITING APPROVAL")
        elif self.downloads_tab == "active":
            if task.status == "downloading":
                manager.pause(task.task_id)
                self._notify("DOWNLOAD PAUSED")
            elif task.status == "paused":
                if manager.resume(task.task_id):
                    manager.start_task(task.task_id)
                    self._notify("DOWNLOAD RESUMED")
            elif task.status == "approved":
                manager.start_task(task.task_id)
                self._notify("DOWNLOAD STARTED")
        elif self.downloads_tab == "completed":
            ok = manager.verify_integrity(task.task_id)
            self._notify("INTEGRITY VERIFIED · SHA-256 MATCH" if ok else "INTEGRITY CHECK FAILED")
        elif self.downloads_tab == "failed":
            if manager.retry(task.task_id):
                self._notify("DOWNLOAD RETRIED · APPROVED QUEUE")
            else:
                self._notify("TASK CANNOT BE RETRIED")

    def _retry_download_selected(self) -> None:
        manager = self.downloads
        item = self._current_downloads_item()
        task = item.extra.get("task") if item is not None else None
        if manager is None or task is None:
            self._notify("RETRY IS AVAILABLE IN THE FAILED TAB")
            return
        if manager.retry(task.task_id):
            self._notify("DOWNLOAD RETRIED · APPROVED QUEUE")
        else:
            self._notify("TASK CANNOT BE RETRIED")

    def cancel_download_selected(self) -> None:
        manager = self.downloads
        item = self._current_downloads_item()
        task = item.extra.get("task") if item is not None else None
        if manager is None or task is None:
            self._notify("NO DOWNLOAD SELECTED")
            return
        if manager.cancel(task.task_id):
            self._notify("DOWNLOAD CANCELLED")
        else:
            self._notify("TASK CANNOT BE CANCELLED")

    def _downloads_action(self, action: str) -> None:
        if action in ("primary", "activate"):
            self._activate_download_row()
        elif action == "refresh":
            self._refresh_downloads()
        elif action == "cancel":
            self.cancel_download_selected()
        elif action == "retry":
            self._retry_download_selected()
        elif action == "tab_left":
            self.cycle_downloads_tab(-1)
        elif action == "tab_right":
            self.cycle_downloads_tab(1)

    def movie_items(self) -> List[UIItem]:
        return self._browse_media_items("movies")

    def _browse_media_items(self, section: str) -> List[UIItem]:
        od = self.ondemand
        if od is None:
            return []
        try:
            rows = od.browse(section, self.ondemand_filter, self.ondemand_genre, self.library_query)
        except Exception:
            return []
        items = [self._media_ui_item(movie) for movie in rows]
        if self.ondemand_filter == "recommended":
            labelled = []
            for item in items:
                reason = od.recommendation_reason(item.extra.get("raw"))
                if reason:
                    item.extra["reason"] = reason
                    item = replace(item, subtitle=reason)
                labelled.append(item)
            items = labelled
        return items

    def series_items(self) -> List[UIItem]:
        od = self.ondemand
        rows: List[UIItem] = []
        try:
            source = od.series_browse(self.series_query) if od is not None else self.series
        except Exception:
            source = self.series
        for series in source:
            raw_title = str(getattr(series, "title", "") or "")
            title = clean_series_title(raw_title)
            count = int(getattr(series, "episode_count", 0) or 0)
            seasons = int(getattr(series, "season_count", 0) or 0)
            episodes = od.episodes_for(raw_title) if od is not None else []
            info = od.info(episodes[0]) if od is not None and episodes else {}
            overview = str(info.get("overview") or "").strip()
            if not overview:
                overview = f"{seasons} season(s) and {count} episode(s). No description is available for this series."
            rows.append(UIItem(
                id=f"series:{title}", title=title, subtitle=f"{seasons} SEASON(S) · {count} EPISODE(S)",
                meta=f"{info.get('year')} · PERSONAL CINEMA" if info.get("year") else "PERSONAL CINEMA",
                description=overview, badge="SERIES", artwork="poster", kind="series",
                extra={"raw": series, "info": info, "poster": str(info.get("poster") or ""), "backdrop": str(info.get("backdrop") or ""), "raw_title": raw_title},
            ))
        return rows

    def _series_seasons(self, raw_title: str) -> List[int]:
        od = self.ondemand
        if od is not None:
            seasons = od.seasons_for(raw_title)
            if seasons:
                return seasons
        return sorted({int(getattr(m, "season", 0) or 0) for m in self._episodes_by_series.get(raw_title, [])})

    def selected_series(self) -> Optional[Any]:
        rows = self.series_items()
        if not rows:
            return None
        return rows[_wrap_index(self.series_index, len(rows))].extra.get("raw")

    def selected_series_title(self) -> str:
        rows = self.series_items()
        if not rows:
            return ""
        item = rows[_wrap_index(self.series_index, len(rows))]
        return str(item.extra.get("raw_title") or getattr(item.extra.get("raw"), "title", "") or "")

    def series_season_numbers(self) -> List[int]:
        return self._series_seasons(self.selected_series_title()) if self.selected_series_title() else []

    def selected_series_season(self) -> int:
        seasons = self.series_season_numbers()
        if not seasons:
            return 0
        self.series_season_index = _clamp(self.series_season_index, 0, len(seasons) - 1)
        return seasons[self.series_season_index]

    def series_episode_items(self) -> List[UIItem]:
        series = self.selected_series()
        if series is None:
            return []
        raw_title = self.selected_series_title()
        shown_series = clean_series_title(raw_title)
        episodes = self.ondemand.episodes_for(raw_title, self.selected_series_season()) if self.ondemand is not None else self._episodes_by_series.get(raw_title, [])
        if not episodes:
            episodes = self._episodes_by_series.get(raw_title, [])
        rows: List[UIItem] = []
        for episode in episodes:
            item = self._media_ui_item(episode, prefix="episode")
            rows.append(UIItem(
                id=item.id, title=item.title, subtitle=f"S{int(getattr(episode, 'season', 0) or 0):02d}E{int(getattr(episode, 'episode', 0) or 0):02d} · {shown_series}",
                meta=item.meta, description=item.description, badge="EPISODE",
                artwork="backdrop", kind="episode", duration=item.duration, extra=item.extra,
            ))
        return rows

    def story_items(self) -> List[UIItem]:
        rows: List[UIItem] = []
        try:
            from channels import bible_stories, classics
        except Exception:
            return rows
        groups = (
            ("BIBLE STORIES · CH 25", bible_stories.EPISODES, "STORY"),
            ("THE CLASSICS · CH 26", classics.EPISODES, "CLASSICS"),
        )
        for badge, episodes, kind in groups:
            for episode in episodes:
                scenes = len(getattr(episode, "scenes", ()) or ())
                rows.append(UIItem(
                    id=f"story:{kind.lower()}:{getattr(episode, 'id', 'episode')}",
                    title=str(getattr(episode, "title", "Story")),
                    subtitle=f"{getattr(episode, 'category', '')} · {getattr(episode, 'era', '')}".strip(" ·"),
                    meta=f"{scenes} SCENES · ORIGINAL ASCII PROGRAMMING",
                    description=str(getattr(episode, "summary", "") or ""),
                    badge=badge, artwork="backdrop", kind="story",
                    extra={"raw": episode, "kind": kind, "source_note": str(getattr(episode, "source_note", "") or "")},
                ))
        return rows

    def news_items(self) -> List[UIItem]:
        rows: List[UIItem] = []
        snap = self.news_snapshot if isinstance(self.news_snapshot, Mapping) else {}
        for index, raw in enumerate(snap.get("items", []) if isinstance(snap.get("items"), list) else []):
            if not isinstance(raw, Mapping):
                continue
            title = str(raw.get("title") or "Headline")
            source = str(raw.get("source") or "News cache")
            summary = str(raw.get("summary") or raw.get("description") or "")
            rows.append(UIItem(
                id=f"news:{index}:{title[:32]}", title=title, subtitle=source,
                meta=format_published(raw.get("published") or raw.get("time") or "") or "CACHED ITEM",
                description=summary, badge="HEADLINE", artwork="backdrop", kind="news",
                extra={"raw": dict(raw)},
            ))
        if not rows:
            status = str(snap.get("status_text") or "OFFLINE CACHE EMPTY")
            rows.append(UIItem(
                id="news:offline", title="NO CACHED HEADLINES", subtitle=status,
                meta="NEWS OFFLINE SAFE MODE", description="MattFlix news runs in offline mode in this prototype. No network fetch is attempted.",
                badge="NEWS", artwork="backdrop", kind="news_info",
            ))
        return rows

    def dashboard_items(self) -> List[UIItem]:
        rows: List[UIItem] = []
        for task in self.tasks:
            mark = "[x]" if task.get("done") else "[ ]"
            rows.append(UIItem(
                id=f"task:{task['id']}", title=f"{mark}  {task['title']}",
                subtitle=f"DUE: {task.get('due') or 'TODAY'} · {str(task.get('priority', 'normal')).upper()}",
                meta="SAMPLE TASK · PRESS ENTER TO TOGGLE",
                description=str(task.get("detail") or "Prototype dashboard row. Phase 6 connects the private task store."),
                badge="MY DAY", artwork="none", kind="task", extra={"task": task},
            ))
        return rows

    def vulnwatch_items(self) -> List[UIItem]:
        info = self._channel_by_key.get("vulnwatch") or {
            "number": "0", "name": "VulnWatch", "station": "VULN",
            "tagline": "Read-only VulnWatch broadcast during surfing.",
        }
        rows = [
            UIItem(id="vuln:readonly", title="CH 00 · READ-ONLY BROADCAST", subtitle=str(info.get("name") or "VulnWatch"),
                   meta="REMOTE DASHBOARD NOT STARTED", description=str(info.get("tagline") or ""),
                   badge="VULNWATCH", artwork="backdrop", kind="vulnwatch_info"),
            UIItem(id="vuln:isolation", title="SESSION ISOLATION", subtitle="Separate remote modes stay separate",
                   meta="EXISTING VULNWATCH LOGIC PRESERVED", description="This prototype never starts, stops or changes the remote VulnWatch dashboard or its tmux sessions.",
                   badge="STATUS", artwork="backdrop", kind="vulnwatch_info"),
            UIItem(id="vuln:next", title="INTEGRATION POINT", subtitle="Unified television broadcast",
                   meta="PHASE 6: EMBED EXISTING READ-ONLY FEED", description="The unified interface will show the read-only VulnWatch broadcast in the same fullscreen experience without exposing desktop controls.",
                   badge="ROADMAP", artwork="backdrop", kind="vulnwatch_info"),
        ]
        return rows

    def screensaver_items(self) -> List[UIItem]:
        rows: List[UIItem] = []
        for key, name, description in SCREENSAVER_SCENES:
            rows.append(UIItem(
                id=f"saver:{key}", title=name, subtitle="LIGHTWEIGHT QPAINTER SCENE",
                meta="NO VIDEO DECODER · ECO MODE SAFE", description=description,
                badge="SCREENSAVER", artwork="none", kind="screensaver", extra={"scene": key},
            ))
        return rows

    def _media_connection_target(self) -> Tuple[str, str]:
        library = getattr(getattr(self, "_cinema", None), "library", None)
        host = str(getattr(getattr(library, "ssh_client", None), "host", "") or "r510").strip() or "r510"
        root = str(getattr(library, "remote_root", "") or "/srv/storage/MBMovies/MBDownload").strip()
        return host, root or "/srv/storage/MBMovies/MBDownload"

    def media_connection(self, host: str = "", root: str = "") -> Any:
        """Return one shared read-only media connection for previews and Settings."""
        default_host, default_root = self._media_connection_target()
        host = str(host or default_host or "r510").strip() or "r510"
        root = str(root or default_root or "/srv/storage/MBMovies/MBDownload").strip() or "/srv/storage/MBMovies/MBDownload"
        key = f"{host}:{root}"
        with self._media_connection_lock:
            if self._media_connection is not None and self._media_connection_key == key:
                return self._media_connection
            if self._media_connection is not None:
                try:
                    self._media_connection.close()
                except Exception:
                    pass
            from playback import PersistentMediaMount

            try:
                timeout = max(1.0, float(self.env.get("CATFLIX_PREVIEW_MOUNT_TIMEOUT", "8") or 8.0))
            except (TypeError, ValueError):
                timeout = 8.0
            self._media_connection = PersistentMediaMount(host, root, env=self.env, timeout=timeout)
            self._media_connection_key = key
            return self._media_connection

    def media_connection_status(self) -> Dict[str, Any]:
        with self._media_connection_lock:
            connection = self._media_connection
            if connection is None:
                return {
                    "state": "disconnected", "connected": False, "host": "", "transport": "",
                    "label": "NOT CONNECTED", "error": "", "failures": 0, "retry_in": 0.0,
                    "read_only": True, "dedicated_key": True, "identity": "DEDICATED KEY",
                }
            try:
                return dict(connection.status())
            except Exception as exc:
                return {
                    "state": "unavailable", "connected": False, "host": "", "transport": "",
                    "label": "STATUS UNAVAILABLE", "error": type(exc).__name__,
                    "failures": 0, "retry_in": 0.0, "read_only": True,
                    "dedicated_key": True, "identity": "DEDICATED KEY",
                }

    def _media_reconnect_worker(self) -> None:
        try:
            connection = self._media_connection
            if connection is None:
                connection = self.media_connection()
            connection.retry_now()
        except Exception:
            pass

    def reconnect_media_connection(self, background: bool = True) -> Dict[str, Any]:
        """Check or reconnect the shared R510 connection from Settings."""
        with self._media_connection_lock:
            connection = self._media_connection
        if connection is None:
            connection = self.media_connection()
        if not background:
            try:
                connection.retry_now()
            except Exception:
                pass
            return self.media_connection_status()
        thread = self._media_reconnect_thread
        if thread is None or not thread.is_alive():
            worker = threading.Thread(
                target=self._media_reconnect_worker, name="mattflix-media-reconnect", daemon=True,
            )
            self._media_reconnect_thread = worker
            worker.start()
        return self.media_connection_status()

    def close_media_connection(self) -> None:
        with self._media_connection_lock:
            connection = self._media_connection
            self._media_connection = None
            self._media_connection_key = ""
        if connection is not None:
            try:
                connection.close()
            except Exception:
                pass

    def settings_rows(self) -> List[Dict[str, str]]:
        youtube_service = self.youtube
        account = getattr(youtube_service, "account_label", "GUEST MODE") if youtube_service is not None else "UNAVAILABLE"
        if youtube_service is not None and getattr(youtube_service, "fixture", False):
            account = "FIXTURE GUEST"
        player_status = self._player_status("mpv")
        media = self.media_connection_status()
        media_description = (
            "Shared read-only SFTP over SSH for Guide previews, Cinema, Virtual TV and On Demand. "
            "LAN is preferred with Tailscale fallback. The dedicated MattFlix key keeps strict host-key verification. "
            "ENTER checks and reconnects now."
        )
        media_error = str(media.get("error") or "").strip()
        if media_error and not media.get("connected"):
            media_description += f" Last error: {media_error[:80]}."
        return [
            {"id": "eco", "label": "ECO MODE", "value": "ON" if self.eco_mode else "OFF", "kind": "cycle",
             "description": "Eco limits preview and screensaver painting to a slow, lightweight cadence. Video decoding is never continuous."},
            {"id": "engine", "label": "PLAYBACK ENGINE", "value": self.playback_engine.upper(), "kind": "cycle",
             "description": f"Native mpv or managed Chromium window. Existing player check: {player_status}."},
            {"id": "media_status", "label": "R510 MEDIA CONNECTION", "value": str(media.get("label") or "NOT CONNECTED"), "kind": "action",
             "description": media_description},
            {"id": "youtube", "label": "YOUTUBE ACCOUNT", "value": account, "kind": "action",
             "description": "Guest mode, optional API config and official Google OAuth live in the existing YouTube service. No password is requested in MattFlix."},
            {"id": "remotes", "label": "REMOTES & BLUETOOTH", "value": f"{sum(1 for v in self.remote_enabled.values() if v)} ENABLED", "kind": "action",
             "description": "Spotlight, G60S Pro and Cardputer profiles from the existing RemoteManager. Pair Bluetooth devices with the official OS tool."},
            {"id": "remote_map", "label": "REMOTE BUTTON MAPPINGS", "value": f"{sum(1 for value in self.remote_mappings.values() if value != 'context')} CUSTOM", "kind": "action",
             "description": "Configure what the Spotlight Middle, Bottom and Top buttons do on short and long press. Context default follows the active screen."},
            {"id": "screensaver", "label": "DEFAULT SCREENSAVER", "value": self.default_screensaver.replace("_", " ").upper(), "kind": "cycle",
             "description": "The scene used when the screensaver starts from this prototype."},
            {"id": "pointer_autohide", "label": "HIDE IDLE POINTER", "value": "ON" if self.pointer_autohide else "OFF", "kind": "cycle",
             "description": "Hide the mouse pointer after three seconds without movement during playback and fullscreen. Any movement shows it again."},
            {"id": "pointer_large", "label": "LARGE HIGH-CONTRAST POINTER", "value": "ON" if self.pointer_large else "OFF", "kind": "cycle",
             "description": "Use a larger amber pointer that is easier to see from across the room on a television."},
            {"id": "theme", "label": "THEME", "value": "MIDNIGHT", "kind": "static",
             "description": "True black background, white text, amber focus highlight. No blue base background."},
            {"id": "privacy", "label": "PRIVACY & SECRETS", "value": "PRIVATE FILES", "kind": "static",
             "description": "Prototype reads existing configuration without exposing secrets. Credentials are never written to Git or logs."},
            {"id": "about", "label": "ABOUT", "value": "2.7 PROTOTYPE", "kind": "action",
             "description": f"MattFlix {VERSION}: Phase 2 interactive graphical prototype. PyQt6 fullscreen view on the existing Python channel engine, catalog and controller logic."},
        ]

    def _player_status(self, mode: str) -> str:
        try:
            import playback

            availability = playback.detect_player(mode, env=self.env)
            return availability.status_label
        except Exception as exc:
            return f"CHECK FAILED ({type(exc).__name__})"

    # --------------------------------------------------------------- YouTube data
    def _load_youtube_tab(self) -> None:
        self._yt_items = []
        self._yt_status = ""
        self._yt_browse_url = ""
        service = self.youtube
        if service is None:
            self._yt_items = [UIItem(id="yt:unavailable", title="YOUTUBE SERVICE UNAVAILABLE", subtitle="No module", description="The existing YouTubeService could not be loaded.", badge="YOUTUBE", artwork="none", kind="youtube_info")]
            return
        tab_key = YT_TABS[_wrap_index(self.yt_tab, len(YT_TABS))][0]
        try:
            if tab_key == "search":
                if not self.yt_query.strip():
                    account = getattr(service, "account_label", "GUEST MODE")
                    self._yt_items = [UIItem(
                        id="yt:search-prompt", title="PRESS / TO SEARCH YOUTUBE",
                        subtitle=f"{account} · OFFICIAL YOUTUBE DATA API v3",
                        meta="ENTER OPENS OFFICIAL YOUTUBE SEARCH",
                        description="Type a query with the remote on-screen keyboard. Guest mode needs no credentials. With API or Google sign-in, actual individual results appear inside MattFlix.",
                        badge="SEARCH", artwork="backdrop", kind="youtube_info",
                        url="https://www.youtube.com/",
                    )]
                    self._yt_status = account
                    return
                result = service.search_videos(self.yt_query)
            else:
                result = {
                    "live": service.live_videos,
                    "channels": lambda: service.search_channels(""),
                    "playlists": getattr(service, "account_playlists", lambda: service.search_channels("")),
                    "subscriptions": service.subscriptions,
                    "bookmarks": service.bookmarks,
                    "watchlater": service.watch_later,
                }[tab_key]()
        except Exception as exc:
            self._yt_items = [UIItem(
                id="yt:error", title="YOUTUBE SERVICE ERROR", subtitle=type(exc).__name__,
                meta="NO CREDENTIAL OR PRIVATE DATA IS SHOWN",
                description="The YouTube request failed. Existing configuration and bookmarks are unchanged.",
                badge="YOUTUBE", artwork="none", kind="youtube_info",
            )]
            return
        self._yt_status = str(getattr(result, "message", "") or "")
        self._yt_browse_url = str(getattr(result, "browse_url", "") or "")
        items = list(getattr(result, "items", ()) or ())
        mapped: List[UIItem] = []
        for raw in items:
            mapped.append(self._map_youtube_item(raw))
        if not mapped:
            title = self._yt_status or "NO RESULTS"
            description = "Press / for a new search." if tab_key == "search" else "Sign in with official Google OAuth or configure the optional YouTube Data API key in the existing YouTube Account settings."
            mapped.append(UIItem(
                id=f"yt:{tab_key}:empty", title=title,
                subtitle=f"{getattr(service, 'account_label', 'GUEST MODE')} · {YT_TABS[_wrap_index(self.yt_tab, len(YT_TABS))][1]}",
                meta="ENTER OPENS OFFICIAL YOUTUBE",
                description=description, badge=YT_TABS[_wrap_index(self.yt_tab, len(YT_TABS))][1],
                artwork="backdrop", kind="youtube_info", url=self._yt_browse_url or "https://www.youtube.com/",
            ))
        self._yt_items = mapped

    def _map_youtube_item(self, raw: Any) -> UIItem:
        fixture = bool(getattr(self.youtube, "fixture", False))
        title = str(getattr(raw, "title", "") or "Untitled")
        channel = str(getattr(raw, "channel", "") or getattr(raw, "provider", "") or "")
        description = str(getattr(raw, "description", "") or "")
        duration = str(getattr(raw, "duration", "") or "")
        live = bool(getattr(raw, "live", False))
        published = str(getattr(raw, "published", "") or "")[:10]
        views = str(getattr(raw, "views", "") or "")
        url = str(getattr(raw, "url", "") or "")
        kind = str(getattr(raw, "kind", "video") or "video")
        video_id = str(getattr(raw, "video_id", "") or "")
        meta_bits = [bit for bit in (duration, published, views) if bit]
        badge = "LIVE" if live else kind.upper()
        fixture_tag = "SAMPLE · FICTIONAL DATA" if fixture else ""
        return UIItem(
            id=url or f"yt:{title}", title=title, subtitle=channel, meta=" · ".join(meta_bits),
            description=description, badge=badge, artwork="thumb", kind="youtube",
            url=url, duration=duration, live=live,
            extra={"raw": raw, "video_id": video_id, "published": published, "views": views, "fixture": fixture, "fixture_tag": fixture_tag, "kind": kind},
        )

    def youtube_items(self) -> List[UIItem]:
        return list(self._yt_items)

    @property
    def youtube_status(self) -> str:
        return self._yt_status

    @property
    def youtube_browse_url(self) -> str:
        return self._yt_browse_url

    # --------------------------------------------------------------- index access
    def items_for_section(self, section: Optional[str] = None) -> List[UIItem]:
        name = section or self.section
        return {
            "home": lambda: [item for _label, items in self.home_shelves() for item in items],
            "live": self.channel_items,
            "movies": self.movie_items,
            "series": self.series_items,
            "ondemand": self.ondemand_items,
            "downloads": self.downloads_items,
            "search": self.search_items,
            "youtube": self.youtube_items,
            "stories": self.story_items,
            "news": self.news_items,
            "myday": self.dashboard_items,
            "vulnwatch": self.vulnwatch_items,
            "screensavers": self.screensaver_items,
            "settings": lambda: [],
        }.get(name, lambda: [])() or []

    def focus_index(self, section: Optional[str] = None) -> int:
        name = section or self.section
        if name == "home":
            shelves = [(label, items) for label, items in self.home_shelves() if items]
            if not shelves:
                return 0
            shelf_index = _clamp(int(self.home_shelf_index), 0, len(shelves) - 1)
            base = sum(len(items) for _label, items in shelves[:shelf_index])
            return base + _clamp(int(self.home_card_index), 0, len(shelves[shelf_index][1]) - 1)
        count = len(self.items_for_section(name))
        return _wrap_index(self.focus.get(name, 0), count) if count else 0

    def set_focus(self, index: int, section: Optional[str] = None) -> None:
        name = section or self.section
        if name == "home":
            shelves = [(label, items) for label, items in self.home_shelves() if items]
            remaining = max(0, int(index))
            for shelf_index, (_label, items) in enumerate(shelves):
                if remaining < len(items):
                    self.home_shelf_index = shelf_index
                    self.home_card_index = remaining
                    return
                remaining -= len(items)
            if shelves:
                self.home_shelf_index = len(shelves) - 1
                self.home_card_index = len(shelves[-1][1]) - 1
            return
        count = len(self.items_for_section(name))
        self.focus[name] = _wrap_index(index, count) if count else 0

    def home_shelves(self) -> List[Tuple[str, List[UIItem]]]:
        """Build Home shelves only from real catalog and viewing data."""
        movies = self.movie_items()
        series = self.series_items()
        catalog = movies + series
        continue_watching = [item for item in catalog if float(item.extra.get("resume") or 0) > 0 and float(item.extra.get("progress") or 0) < 0.98]
        favorites = [item for item in catalog if item.id in self.favorites or bool(item.extra.get("favorite"))]
        added: List[Tuple[float, UIItem]] = []
        for item in catalog:
            info = item.extra.get("info") if isinstance(item.extra, dict) else {}
            raw = item.extra.get("raw") if isinstance(item.extra, dict) else None
            stamp = (info.get("added_at") or info.get("date_added") or info.get("created_at")) if isinstance(info, Mapping) else None
            if not stamp:
                stamp = (getattr(raw, "added_at", None) or getattr(raw, "date_added", None)
                         or getattr(raw, "mtime", None))
            try:
                numeric_stamp = float(stamp)
            except (TypeError, ValueError):
                numeric_stamp = 0.0
            if numeric_stamp > 0:
                added.append((numeric_stamp, item))
        recently_added = [item for _stamp, item in sorted(added, key=lambda pair: pair[0], reverse=True)]
        recommended: List[UIItem] = []
        manager = self.downloads
        if manager is not None:
            try:
                entries = manager.recommended_entries(limit=12)
            except Exception:
                entries = []
            by_title = {item.title.casefold(): item for item in catalog}
            for entry in entries:
                title = str(entry.get("title") or "").casefold() if isinstance(entry, Mapping) else ""
                item = by_title.get(title)
                if item is not None and item not in recommended:
                    recommended.append(item)
        live = self.channel_items()
        return [
            ("Continue Watching", continue_watching[:6]),
            ("For You", recommended[:6]),
            ("Recently Added", recently_added[:6]),
            ("Favorites", favorites[:6]),
            ("Live Now", live[:6]),
        ]

    def current_item(self) -> Optional[UIItem]:
        if self.overlay == "playback":
            return None
        if self.overlay in ("guide", "keyboard", "remotes", "screensaver"):
            return None
        if self.section == "settings":
            rows = self.settings_rows()
            return None if not rows else UIItem(id=f"setting:{rows[_wrap_index(self.setting_index, len(rows))]['id']}", title=rows[_wrap_index(self.setting_index, len(rows))]["label"], kind="setting")
        if self.section == "series":
            return None
        items = self.items_for_section()
        if not items:
            return None
        return items[self.focus_index()]

    def current_series_item(self) -> Optional[UIItem]:
        rows = self.series_items()
        return None if not rows else rows[_wrap_index(self.series_index, len(rows))]

    def current_episode_item(self) -> Optional[UIItem]:
        rows = self.series_episode_items()
        return None if not rows else rows[_wrap_index(self.episode_index, len(rows))]

    def current_setting_row(self) -> Optional[Dict[str, str]]:
        rows = self.settings_rows()
        return None if not rows else rows[_wrap_index(self.setting_index, len(rows))]

    def current_id(self) -> str:
        if self.overlay == "playback":
            return str(self.playback.get("item_id") or "")
        if self.section == "series":
            episode = self.current_episode_item()
            return episode.id if episode else ""
        if self.section == "settings":
            row = self.current_setting_row()
            return f"setting:{row['id']}" if row else ""
        item = self.current_item()
        return item.id if item else ""

    # -------------------------------------------------------------- notifications
    def _notify(self, message: str) -> None:
        self.notice = str(message or "")[:160]
        self.notice_at = self.clock()

    def clear_notice(self) -> None:
        self.notice = ""

    def tick(self, now: Optional[float] = None) -> None:
        """Commit pending channel digits and update dynamic program metadata."""
        current = self.clock() if now is None else float(now)
        if self.digit_buffer and current - self._digit_changed_at >= 1.2:
            self.commit_digits()
        changed: List[str] = []
        if self.program_metadata_service is not None:
            try:
                changed = list(self.program_metadata_service.poll())
            except Exception:
                changed = []
        if changed:
            self._program_cache.clear()
            self._guide_schedule_cache.clear()
        if self.info_overlay_open and not self.info_overlay_pinned and current >= self.info_overlay_until:
            self.info_overlay_open = False
        if self.playback.get("kind") == "channel" or self.info_overlay_open:
            if changed or current - self._program_metadata_next_sync >= 1.0:
                self._program_metadata_next_sync = current
                try:
                    self._sync_program_metadata(refresh=True)
                except Exception:
                    pass
        if self.overlay == "playback" and self.playback.get("ondemand_key") and not self.playback.get("paused"):
            if current - self._last_ondemand_save >= 5.0:
                self._save_ondemand_progress(finished=False)
        if self._chromecast_service is not None or self.cast_session.get("active") or self.overlay == "cast":
            self.poll_cast()
        if self._search_service is not None and self._search_service.revision != self._search_revision_seen:
            self._search_revision_seen = self._search_service.revision
            if self.section == "search" and self.overlay is None and self.search_query.strip():
                count = len(self.search_results())
                loading = self._search_service.loading
                self._notify(f"SEARCH · {count} RESULT(S)" + (" · ONLINE SEARCH CONTINUES" if loading else ""))
                self.build_search_ui_items()

    # ---------------------------------------------------------------- navigation
    def next_section(self) -> None:
        if self.overlay is not None:
            return
        keys = [key for key, _ in SECTIONS]
        index = keys.index(self.section) if self.section in keys else -1
        self.section = SECTIONS[_wrap_index(index + 1, len(SECTIONS))][0]
        self._sync_section_focus()
        self.digit_buffer = ""
        self._notify(f"SECTION: {SECTION_LABELS[self.section]}")

    def prev_section(self) -> None:
        if self.overlay is not None:
            return
        keys = [key for key, _ in SECTIONS]
        index = keys.index(self.section) if self.section in keys else 0
        self.section = SECTIONS[_wrap_index(index - 1, len(SECTIONS))][0]
        self._sync_section_focus()
        self.digit_buffer = ""
        self._notify(f"SECTION: {SECTION_LABELS[self.section]}")

    def _sync_section_focus(self) -> None:
        keys = [key for key, _ in SECTIONS]
        self.nav_index = keys.index(self.section) if self.section in keys else 0
        if self.section == "settings":
            self.focus_region = "settings"
        elif self.section == "downloads":
            self.focus_region = "downloads_rows"
        else:
            self.focus_region = "content"

    def go_section(self, section: str) -> None:
        if section not in SECTION_LABELS:
            return
        if self.overlay is not None:
            previous = self.overlay
            self.overlay = None
            if previous == "playback":
                if self.playback.get("cast_active"):
                    self._save_cast_progress(finished=False)
                self.playback = {}
            elif previous == "screensaver":
                self.screensaver = {}
            elif previous in ("control_menu", "remote_map"):
                self._control_menu_return_overlay = None
                self._guide_return_overlay = None
        self.section = section
        self._sync_section_focus()
        if section != "live":
            self.close_info_overlay()
        self._notify(f"SECTION: {SECTION_LABELS[section]}")

    def home(self) -> None:
        if self.playback:
            self._leave_playback_saving()
        self.playback = {}
        self._playback_browse_return = {}
        self.playback_overlay_visible = False
        self.overlay = None
        self.digit_buffer = ""
        self.section = "home"
        self._sync_section_focus()
        self.home_shelf_index = 0
        self.home_card_index = 0
        self._notify("HOME")

    def open_home(self) -> None:
        """Open the graphical Home screen from its visible navigation button."""
        self.home()

    def _sync_live_focus(self) -> None:
        items = self.channel_items()
        for index, item in enumerate(items):
            if item.id == f"channel:{self.tuned_channel}":
                self.focus["live"] = index
                return

    def help_hints(self) -> str:
        if self.overlay == "detail":
            return "ARROWS CHOOSE ACTION · ENTER CONFIRM · F FAVORITE · ESC BACK"
        if self.section == "search":
            if self.focus_region == "search_tabs":
                return "LEFT/RIGHT SOURCE FILTER · ENTER APPLY · DOWN RESULTS · UP NAVIGATION"
            if self.focus_region == "nav":
                return "LEFT/RIGHT CHOOSE SECTION · ENTER OPEN · DOWN SOURCE FILTERS · TAB REGION"
            return "UP/DOWN RESULT · ENTER ACTIONS · S SEARCH · LEFT/RIGHT SOURCE · TAB REGION"
        if self.overlay == "keyboard":
            return "MIDDLE NEXT · BOTTOM PREVIOUS · TOP SELECT · TOP LONG CANCEL · TYPE OR ARROWS"
        if self.overlay == "cast":
            return "ARROWS CHOOSE · ENTER CONNECT OR ACTION · ESC CLOSE · MOUSE CLICK"
        if self.overlay == "guide":
            return "MIDDLE NEXT CHANNEL · BOTTOM PREVIOUS CHANNEL · TOP WATCH · TOP LONG BACK"
        if self.overlay == "remotes":
            return "UP/DOWN DEVICE · ENTER TOGGLE PROTOTYPE STATE · ESC BACK"
        if self.overlay == "screensaver":
            return "LEFT/RIGHT SCENE · SPACE PAUSE · ESC RETURN"
        if self.overlay == "playback":
            return "MIDDLE NEXT CH · BOTTOM PREV CH · TOP CONTROLS · I INFO · SPACE PAUSE · ESC BACK · H HOME"
        if self.overlay == "control_menu":
            return "MIDDLE NEXT · BOTTOM PREVIOUS · TOP SELECT · TOP LONG BACK"
        if self.overlay == "remote_map":
            return "MIDDLE/BOTTOM BUTTON · LEFT/RIGHT CHANGE · TOP CYCLE · TOP LONG BACK"
        if self.focus_region == "nav":
            return "LEFT/RIGHT CHOOSE SECTION · ENTER OPEN · DOWN CONTENT · TAB REGION · ESC BACK"
        if self.focus_region in ("filters", "search") and self.section in ("movies", "ondemand"):
            return "LEFT/RIGHT FILTER · ENTER APPLY · UP NAVIGATION · DOWN CONTENT · TAB REGION"
        if self.section == "live":
            return "UP/DOWN SELECT · ENTER WATCH · 1-9 TUNE · PGUP/PGDN CH · I INFO · G GUIDE"
        if self.section == "movies":
            return "ARROWS BROWSE · ENTER DETAILS · UP FILTERS · B FILTER · [ ] GENRE · S SEARCH · F FAVORITE"
        if self.section == "ondemand":
            return "ARROWS BROWSE · ENTER DETAILS · UP FILTERS · B FILTER · [ ] GENRE · S SEARCH · F FAVORITE"
        if self.section == "downloads":
            return "UP TABS/NAV · DOWN ROWS/ACTIONS · LEFT/RIGHT CHOOSE · ENTER ACTION · R REFRESH · X CANCEL · TAB REGION"
        if self.section == "series":
            return "UP/DOWN SERIES · [ ] SEASON · LEFT/RIGHT EPISODE · ENTER DETAILS · F FAVORITE"
        if self.section == "youtube":
            return "UP/DOWN RESULT · LEFT/RIGHT TAB · ENTER OPEN · S SEARCH · B BOOKMARK · F FAVORITE"
        if self.section == "stories":
            return "UP/DOWN STORY · ENTER WATCH · F FAVORITE · TAB SECTION · G GUIDE"
        if self.section == "news":
            return "UP/DOWN HEADLINE · ENTER OPEN · TAB SECTION · G GUIDE · ESC BACK"
        if self.section == "myday":
            return "UP/DOWN TASK · ENTER TOGGLE CHECK-OFF · TAB SECTION · G GUIDE"
        if self.section == "vulnwatch":
            return "UP/DOWN INFO · ENTER OPEN READ-ONLY SLATE · TAB SECTION · G GUIDE"
        if self.section == "settings":
            return "UP/DOWN SETTING · LEFT/RIGHT CHANGE · ENTER OPEN/TOGGLE · TAB SECTION"
        if self.section == "screensavers":
            return "UP/DOWN SCENE · ENTER START · TAB SECTION · G GUIDE"
        return "ARROWS SELECT · ENTER OPEN · ESC BACK · TAB SECTION · G GUIDE"

    # ------------------------------------------------------------------ key handling
    def key(self, name: str) -> None:
        """Dispatch one logical key/remote action."""
        key = str(name or "").lower()

        # Raw physical Spotlight button actions with long-press support.
        raw_spotlight = {
            "spotlight_middle": ("middle", False),
            "spotlight_middle_short": ("middle", False),
            "spotlight_middle_long": ("middle", True),
            "spotlight_bottom": ("bottom", False),
            "spotlight_bottom_short": ("bottom", False),
            "spotlight_bottom_long": ("bottom", True),
            "spotlight_top": ("top", False),
            "spotlight_top_short": ("top", False),
            "spotlight_top_long": ("top", True),
        }
        if key in raw_spotlight:
            button, is_long = raw_spotlight[key]
            self.apply_remote_button(button, long=is_long)
            return

        # Legacy logical Spotlight actions remain supported for existing callers.
        spotlight_map = {
            "spotlight_previous": "up",
            "spotlight_next": "down",
            "spotlight_select": "select",
            "spotlight_return": "back",
            "spotlight_home": "home",
        }
        key = spotlight_map.get(key, key)

        # Input priority 2: the on-screen keyboard and text entry consume every
        # key, including letters such as I, digits, arrows and Escape.
        if self.overlay == "keyboard":
            if len(key) == 1 and key.isprintable():
                self.type_char(key)
                return
            if key == "space":
                self.type_char(" ")
                return
            self._key_keyboard(key)
            return

        # Input priority 1: active dialogs and menus consume input before any
        # global shortcut, guide navigation or fullscreen channel surfing.
        if self.overlay == "cast":
            self._key_cast(key)
            return
        if self.overlay == "detail":
            self._key_detail(key)
            return
        if self.overlay == "remotes":
            self._key_remotes(key)
            return
        if self.overlay == "remote_map":
            self._key_remote_map(key)
            return
        if self.overlay == "control_menu":
            self._key_control_menu(key)
            return
        if self.overlay == "screensaver":
            self._key_screensaver(key)
            return

        # Input priority 3: visible fullscreen playback controls consume all
        # directional keys and activation.  Information can still toggle.
        if self.overlay == "playback" and self.playback_overlay_visible:
            if key in ("info", "i"):
                self.toggle_info_overlay()
                return
            if key in ("next_region", "prev_region", "focus_next", "focus_prev"):
                self.cycle_focus_region(1 if key in ("next_region", "focus_next") else -1)
                return
            self._key_playback(key)
            return

        # Input priority 4: a pinned program information overlay consumes
        # directional keys before guide/content navigation and channel surfing.
        if key in ("info", "i"):
            self.toggle_info_overlay()
            return
        if self.info_overlay_pinned:
            if key in (
                "up", "down", "left", "right",
                "channel_up", "channel_down", "page_up", "page_down",
            ):
                return
            if key in ("back", "escape") and self.overlay in (None, "guide", "playback"):
                self.close_info_overlay()
                return

        if key in ("next_region", "prev_region", "focus_next", "focus_prev"):
            self.cycle_focus_region(1 if key in ("next_region", "focus_next") else -1)
            return

        if self.section == "search" and self.overlay is None and (
            key.startswith("digit:") or (len(key) == 1 and key.isdigit())
        ):
            # Search entry and the universal search page never tune channels.
            return
        if key.startswith("digit:") or (len(key) == 1 and key.isdigit()):
            digit = key.split(":", 1)[-1]
            self._press_digit(digit)
            return

        if key in ("control_menu", "controls", "open_controls"):
            self.open_control_menu()
            return
        if key in ("page_up", "page_down"):
            self._page_vertical(-1 if key == "page_up" else 1)
            return
        if key == "filters":
            self.open_filters()
            return
        if key in ("genre_prev", "genre_next"):
            delta = -1 if key == "genre_prev" else 1
            if self.section == "series" and self.overlay is None:
                self._series_season_step(delta)
            else:
                self.cycle_ondemand_genre(delta)
            return
        if key == "settings":
            self.overlay = None
            self.go_section("settings")
            return
        if key in (
            "start_over", "go_live", "rewind", "fast_forward", "captions",
            "subtitles", "bluetooth_audio", "chromecast", "mute", "volume_up", "volume_down",
        ):
            self._media_action(key)
            return

        if self.overlay == "guide":
            self._key_guide(key)
            return
        if self.overlay == "playback":
            self._key_playback(key)
            return

        handlers = {
            "up": lambda: self.move_focus("up"),
            "down": lambda: self.move_focus("down"),
            "left": lambda: self.move_focus("left"),
            "right": lambda: self.move_focus("right"),
            "select": self.select,
            "enter": self.select,
            "back": self.back,
            "escape": self.back,
            "home": self.home,
            "guide": self.open_guide,
            "movies": lambda: self.go_section("movies"),
            "series": lambda: self.go_section("series"),
            "ondemand": lambda: self.go_section("ondemand"),
            "downloads": lambda: self.go_section("downloads"),
            "cancel_download": self.cancel_download_selected,
            "download_refresh": self._refresh_downloads,
            "next_section": self.next_section,
            "tab": self.next_section,
            "prev_section": self.prev_section,
            "backtab": self.prev_section,
            "search": self.open_keyboard_for_section,
            "universal_search": self.open_universal_search,
            "slash": self.open_keyboard_for_section,
            "channel_up": lambda: self._channel_step(1),
            "channel_down": lambda: self._channel_step(-1),
            "last_channel": self.last_channel,
            "play_pause": self.play_pause,
            "volume_up": lambda: self.adjust_volume(5),
            "volume_down": lambda: self.adjust_volume(-5),
            "mute": self.toggle_mute,
            "subtitles": self.toggle_subtitles,
            "favorite": self.toggle_favorite,
            "bookmark": self.toggle_bookmark,
            "refresh": self.refresh_youtube,
            "toggle_eco": self.toggle_eco,
        }
        if key == "refresh" and self.section == "downloads" and self.overlay is None:
            self._refresh_downloads()
            return
        handler = handlers.get(key)
        if handler is not None:
            handler()

    def type_char(self, char: str) -> None:
        """Handle a physical printable character (used inside the on-screen keyboard)."""
        if self.overlay == "keyboard" and len(char) == 1 and 32 <= ord(char) < 127:
            self.keyboard["text"] = (str(self.keyboard.get("text") or "") + char)[:64]
            self._notify("TYPE · ENTER SUBMIT · ESC CANCEL")

    # ----------------------------------------------------------- spotlight remote
    def apply_remote_button(self, button: str, long: bool = False) -> None:
        """Apply a physical Spotlight Middle/Bottom/Top press with optional long press."""
        name = str(button or "").lower()
        if name not in ("middle", "bottom", "top"):
            return
        slot = f"{name}_{'long' if long else 'short'}"
        mapped = str(self.remote_mappings.get(slot, "context") or "context")
        if mapped != "context":
            self._dispatch_remote_mapping(mapped)
            return
        self._default_remote_button(name, bool(long))

    def _dispatch_remote_mapping(self, action: str) -> None:
        if action == "next":
            self.key("down")
        elif action == "previous":
            self.key("up")
        elif action in ("select", "back"):
            self.key(action)
        elif action == "play_pause":
            self.play_pause()
        elif action == "control_menu":
            self.open_control_menu()
        elif action == "guide":
            self.open_guide()
        elif action == "home":
            self.home()
        elif action == "filters":
            self.open_filters()
        elif action == "settings":
            self.overlay = None
            self.go_section("settings")
        elif action == "page_up":
            self._page_vertical(-1)
        elif action == "page_down":
            self._page_vertical(1)
        elif action == "rewind":
            self._seek_playback(-10)
        elif action == "fast_forward":
            self._seek_playback(10)
        elif action == "captions":
            self.toggle_subtitles()
        elif action == "volume_up":
            self.adjust_volume(5)
        elif action == "volume_down":
            self.adjust_volume(-5)

    def _default_remote_button(self, button: str, long: bool) -> None:
        if self.overlay == "keyboard":
            if button == "top":
                self.key("back" if long else "select")
            elif button == "middle":
                self._move_keyboard_linear(5 if long else 1)
            elif button == "bottom":
                self._move_keyboard_linear(-5 if long else -1)
            return
        # Program information overlay consumes directional buttons before
        # guide/content navigation and channel surfing, unless higher-priority
        # playback controls are visible.
        if self.info_overlay_pinned and not (self.overlay == "playback" and self.playback_overlay_visible):
            if button == "top":
                self.toggle_info_overlay()
            return
        if self.overlay == "guide":
            if self.guide_focus_zone == "actions":
                # Spotlight Middle/Bottom and passive Qt arrows stay inside the
                # action panel; they never surf channels or move the timeline.
                if button == "top":
                    if long:
                        self.key("back")
                    else:
                        self.key("select")
                else:
                    self.key("right" if button == "middle" else "left")
                return
            if button == "top":
                if long:
                    self.key("back")
                else:
                    self._select_guide_channel()
                return
            rows = self.guide_rows()
            if not rows:
                return
            self.guide_focus_zone = "channels"
            step = GUIDE_PAGE_STEP if long else 1
            delta = step if button == "middle" else -step
            self.guide_index = _wrap_index(self.guide_index + delta, len(rows))
            return
        if self.overlay == "playback":
            is_live = self.playback.get("kind") == "channel" or bool(self.playback.get("channel_key"))
            if self.playback_overlay_visible:
                # Visible playback controls are a menu: Middle/Bottom navigate
                # controls and Top activates or closes them.  Never surf here.
                if button == "top":
                    if long:
                        self.key("back")
                    else:
                        self.key("select")
                elif button == "middle":
                    self.key("down")
                elif button == "bottom":
                    self.key("up")
                return
            if button == "top":
                if long:
                    self.key("guide")
                else:
                    self._playback_top_short()
                return
            if is_live:
                if button == "middle":
                    self._channel_step(1)
                elif button == "bottom":
                    self._channel_step(-1)
                return
            # Non-live hidden playback never jumps to a live channel.
            if button == "middle":
                self.adjust_volume(5)
            elif button == "bottom":
                self.adjust_volume(-5)
            return
        # Menus, overlays and sections: move between visible controls.
        if button == "top":
            self.key("back" if long else "select")
        elif button == "middle":
            self._page_vertical(1) if long else self.key("down")
        elif button == "bottom":
            self._page_vertical(-1) if long else self.key("up")

    def _page_vertical(self, direction: int) -> None:
        if self.overlay == "keyboard":
            self._move_keyboard_linear(5 * direction)
            return
        if self.overlay == "guide":
            rows = self.guide_rows()
            if rows:
                self.guide_focus_zone = "channels"
                self.guide_index = _wrap_index(self.guide_index + direction * GUIDE_PAGE_STEP, len(rows))
            return
        if self.overlay == "control_menu":
            self.control_menu_index = _wrap_index(self.control_menu_index + direction * 5, len(CONTROL_MENU_ITEMS))
            return
        if self.overlay == "remote_map":
            self.remote_map_index = _wrap_index(self.remote_map_index + direction * 5, len(REMOTE_BUTTON_SLOTS))
            return
        if self.overlay == "remotes":
            rows = self.remote_rows()
            if rows:
                self.remotes_index = _wrap_index(self.remotes_index + direction * 5, len(rows))
            return
        if self.overlay == "screensaver":
            self.key("right" if direction > 0 else "left")
            return
        if self.section == "settings" and self.overlay is None:
            rows = self.settings_rows()
            if rows:
                self.setting_index = _wrap_index(self.setting_index + direction * 5, len(rows))
            return
        self._move_vertical(direction * 5)

    # ------------------------------------------------------- spatial focus navigation
    def set_viewport(self, width: float, height: float) -> None:
        try:
            self.view_width = max(320, int(width))
            self.view_height = max(240, int(height))
        except (TypeError, ValueError):
            pass

    def register_focus_geometry(self, rects: Mapping[str, Any]) -> None:
        merged: Dict[str, Tuple[float, float, float, float]] = {}
        for key, rect in dict(rects or {}).items():
            try:
                if hasattr(rect, "x"):
                    merged[str(key)] = (float(rect.x()), float(rect.y()), float(rect.width()), float(rect.height()))
                else:
                    x, y, w, h = rect
                    merged[str(key)] = (float(x), float(y), float(w), float(h))
            except Exception:
                continue
        self.focus_geometry = merged

    def spatial_neighbor(
        self,
        keys: Sequence[str],
        current: int,
        direction: str,
        *,
        fallback_cols: int = 0,
    ) -> int:
        """Return the adjacent control in one direction using screen geometry.

        Rendered rectangles come from ``focus_geometry``.  The nearest control
        in the requested direction wins, with a strong penalty for drifting to
        another row or column.  If no rendered geometry is available (for
        example in state-only tests), an optional uniform grid is used.
        """
        ordered = [str(key) for key in keys]
        if not ordered:
            return 0
        current = _clamp(int(current), 0, len(ordered) - 1)
        direction = str(direction or "").lower()
        rects: List[Optional[Tuple[float, float, float, float]]] = []
        for key in ordered:
            raw = self.focus_geometry.get(key) if isinstance(self.focus_geometry, Mapping) else None
            try:
                rect = (float(raw[0]), float(raw[1]), float(raw[2]), float(raw[3])) if raw is not None else None
            except (TypeError, ValueError, IndexError):
                rect = None
            rects.append(rect)
        if all(rect is not None for rect in rects):
            cx, cy = rects[current][0] + rects[current][2] / 2.0, rects[current][1] + rects[current][3] / 2.0
            best_index = current
            best_score = float("inf")
            for index, rect in enumerate(rects):
                if index == current or rect is None:
                    continue
                nx, ny = rect[0] + rect[2] / 2.0, rect[1] + rect[3] / 2.0
                dx, dy = nx - cx, ny - cy
                if direction == "left" and dx < -0.5:
                    score = -dx + abs(dy) * 8.0
                elif direction == "right" and dx > 0.5:
                    score = dx + abs(dy) * 8.0
                elif direction == "up" and dy < -0.5:
                    score = -dy + abs(dx) * 8.0
                elif direction == "down" and dy > 0.5:
                    score = dy + abs(dx) * 8.0
                else:
                    continue
                if score < best_score:
                    best_score = score
                    best_index = index
            return best_index
        cols = int(fallback_cols or 0)
        if cols <= 0:
            if direction in ("left", "up"):
                return max(0, current - 1)
            if direction in ("right", "down"):
                return min(len(ordered) - 1, current + 1)
            return current
        row, col = divmod(current, cols)
        count = len(ordered)
        if direction == "left":
            return current - 1 if col > 0 else current
        if direction == "right":
            row_end = min(count - 1, row * cols + cols - 1)
            return current + 1 if current < row_end else current
        if direction == "up":
            if row <= 0:
                return current
            target = (row - 1) * cols + col
            return target if target < count else current
        if direction == "down":
            target = (row + 1) * cols + col
            return target if target < count else current
        return current

    def guide_action_keys(self) -> List[str]:
        return [f"guide:action:{index}" for index in range(self.guide_action_count())]

    def catalog_bar_keys(self) -> List[str]:
        options = [key for key, _label in self.ondemand_filter_options()]
        return [f"filter:{key}" for key in options] + ["search", "genre"]

    def catalog_bar_index(self, key: str) -> int:
        keys = self.catalog_bar_keys()
        return keys.index(key) if key in keys else 0

    def current_filter_bar_key(self) -> str:
        keys = self.catalog_bar_keys()
        if not keys:
            return ""
        return keys[_clamp(self.bar_focus_index, 0, len(keys) - 1)]

    def _filter_bar_label(self, key: str) -> str:
        if key.startswith("filter:"):
            value = key.split(":", 1)[1]
            return dict(self.ondemand_filter_options()).get(value, value.upper())
        if key == "search":
            return "SEARCH"
        if key == "genre":
            label = self.ondemand_genre.title() if self.ondemand_genre else "ALL"
            return f"GENRE · {label.upper()}"
        return key.upper()

    def _activate_nav(self) -> None:
        keys = [key for key, _label in SECTIONS]
        if not keys:
            return
        if int(self.nav_index) >= len(keys):
            self.nav_index = len(keys)
            self.open_cast_dialog()
            return
        self.nav_index = _clamp(self.nav_index, 0, len(keys) - 1)
        self.go_section(keys[self.nav_index])

    def _activate_filter_bar(self) -> None:
        key = self.current_filter_bar_key()
        if key.startswith("filter:"):
            self.focus_region = "filters"
            self.set_ondemand_filter(key.split(":", 1)[1])
        elif key == "search":
            self.focus_region = "search"
            self.open_keyboard_for_section()
        elif key == "genre":
            self.focus_region = "filters"
            self.cycle_ondemand_genre(1)

    def current_download_actions(self) -> List[str]:
        tab = self.downloads_tab
        items = self.downloads_items()
        if tab == "settings":
            current = self._current_downloads_item()
            if current is not None and str(current.extra.get("setting_id") or "") != "staging":
                return ["primary"]
            return []
        if tab in ("discover", "recommended"):
            return (["primary"] if items else []) + ["refresh"]
        if tab in ("queue", "active", "failed"):
            return ["primary", "cancel"]
        if tab == "completed":
            return ["primary"]
        return []

    def _activate_download_action(self) -> None:
        actions = self.current_download_actions()
        if not actions:
            return
        action = actions[_clamp(self.download_action_index, 0, len(actions) - 1)]
        self._downloads_action(action)

    def _enter_focus_region(self, region: str) -> None:
        region = str(region or "content")
        if region == "nav":
            keys = [key for key, _label in SECTIONS]
            self.nav_index = keys.index(self.section) if self.section in keys else 0
            self.focus_region = "nav"
            return
        if region == "filters":
            if self.section in ("movies", "ondemand"):
                self.bar_focus_index = self.catalog_bar_index(f"filter:{self.ondemand_filter}")
                self.focus_region = "filters"
                return
            if self.section == "youtube":
                self.focus_region = "filters"
                return
            if self.section == "downloads":
                self.focus_region = "downloads_tabs"
                return
        if region == "search_tabs" and self.section == "search":
            self.focus_region = "search_tabs"
            return
        if region == "search" and self.section in ("movies", "ondemand"):
            self.bar_focus_index = self.catalog_bar_index("search")
            self.focus_region = "search"
            return
        if region == "downloads_tabs" and self.section == "downloads":
            self.focus_region = "downloads_tabs"
            return
        if region == "downloads_rows" and self.section == "downloads":
            self.focus_region = "downloads_rows"
            return
        if region == "downloads_actions" and self.section == "downloads":
            self.download_action_index = 0
            self.focus_region = "downloads_actions"
            return
        if region == "settings" and self.section == "settings":
            self.focus_region = "settings"
            return
        if region == "playback_controls" and self.overlay == "playback":
            self.playback_control_index = 0
            self.focus_region = "playback_controls"
            return
        if region == "cast" and self.overlay == "cast":
            self.focus_region = "cast"
            return
        self.focus_region = "settings" if self.section == "settings" and region == "content" else "content"

    def focus_regions(self) -> List[str]:
        if self.overlay == "cast":
            return ["cast"]
        if self.overlay == "detail":
            return ["detail"]
        if self.overlay == "playback":
            return ["playback", "playback_controls"]
        if self.overlay == "guide":
            return ["filters", "guide_channels", "guide_programs", "guide_actions"]
        if self.overlay is not None:
            return ["content"]
        if self.section in ("movies", "ondemand"):
            return ["nav", "filters", "search", "content"]
        if self.section == "search":
            return ["nav", "search_tabs", "content"]
        if self.section == "youtube":
            return ["nav", "filters", "content"]
        if self.section == "downloads":
            return ["nav", "downloads_tabs", "downloads_rows", "downloads_actions"]
        if self.section == "settings":
            return ["nav", "settings"]
        return ["nav", "content"]

    def cycle_focus_region(self, delta: int = 1) -> None:
        if self.overlay == "guide":
            zones = ["filter", "channels", "programs", "actions"]
            current = self.guide_focus_zone if self.guide_focus_zone in zones else "channels"
            target = zones[_wrap_index(zones.index(current) + (1 if delta >= 0 else -1), len(zones))]
            self.guide_focus_zone = target
            self._notify(f"GUIDE FOCUS · {target.upper()}")
            return
        if self.overlay == "playback":
            if self.focus_region == "playback_controls":
                self.focus_region = "playback"
                self.hide_playback_overlay()
                self._notify("PLAYBACK SHORTCUTS")
            else:
                self.playback_control_index = 0
                self.show_playback_overlay()
            return
        regions = self.focus_regions()
        if len(regions) <= 1:
            return
        current = self.focus_region
        if current not in regions:
            current = "content" if "content" in regions else regions[0]
        target = regions[_wrap_index(regions.index(current) + (1 if delta >= 0 else -1), len(regions))]
        self._enter_focus_region(target)
        self._notify(f"FOCUS · {target.replace('_', ' ').upper()}")

    def _at_first_content_row(self) -> bool:
        if self.section in ("movies", "ondemand"):
            return self.focus_index() < self.movie_columns()
        if self.section == "series":
            return self.series_index <= 0
        if self.section == "settings":
            return self.setting_index <= 0
        if self.section == "downloads":
            return self.focus.get("downloads", 0) <= 0
        if self.section == "search":
            return self.focus_index("search") <= 0
        return self.focus_index() <= 0

    def move_focus(self, direction: str) -> None:
        direction = str(direction or "").lower()
        if self.overlay is not None or direction not in ("up", "down", "left", "right"):
            return
        section = self.section
        if section == "search":
            if self.focus_region == "search_tabs":
                if direction in ("left", "right"):
                    self.cycle_search_source(-1 if direction == "left" else 1)
                elif direction == "up":
                    self._enter_focus_region("nav")
                elif direction == "down":
                    self.focus_region = "content"
                return
            if self.focus_region == "nav":
                keys = [key for key, _label in SECTIONS]
                if direction in ("left", "right") and keys:
                    delta = -1 if direction == "left" else 1
                    self.nav_index = _clamp(self.nav_index + delta, 0, len(keys))
                    if self.nav_index >= len(keys):
                        self._notify("CAST · OPEN CAST DEVICES")
                    else:
                        self._notify(f"SECTION · {SECTION_LABELS[keys[self.nav_index]]}")
                elif direction == "down":
                    self._enter_focus_region("search_tabs")
                return
            items = self.search_items()
            if direction in ("left", "right"):
                self.cycle_search_source(-1 if direction == "left" else 1)
            elif direction == "up":
                if not items or self.focus_index("search") <= 0:
                    self.focus_region = "search_tabs"
                else:
                    self.focus["search"] = self.focus_index("search") - 1
            elif direction == "down":
                if items and self.focus_index("search") < len(items) - 1:
                    self.focus["search"] = self.focus_index("search") + 1
            return
        if section == "home":
            if direction in ("left", "right"):
                self._move_horizontal(-1 if direction == "left" else 1)
            else:
                self._move_vertical(-1 if direction == "up" else 1)
            return
        if self.focus_region == "nav":
            keys = [key for key, _label in SECTIONS]
            if direction in ("left", "right") and keys:
                delta = -1 if direction == "left" else 1
                self.nav_index = _clamp(self.nav_index + delta, 0, len(keys))
                if self.nav_index >= len(keys):
                    self._notify("CAST · OPEN CAST DEVICES")
                else:
                    self._notify(f"SECTION · {SECTION_LABELS[keys[self.nav_index]]}")
            elif direction == "down":
                if section in ("movies", "ondemand"):
                    self._enter_focus_region("filters")
                elif section == "youtube":
                    self._enter_focus_region("filters")
                elif section == "downloads":
                    self._enter_focus_region("downloads_tabs")
                elif section == "search":
                    self._enter_focus_region("search_tabs")
                elif section == "settings":
                    self._enter_focus_region("settings")
                else:
                    self.focus_region = "content"
            return
        if section in ("movies", "ondemand") and self.focus_region in ("filters", "search"):
            keys = self.catalog_bar_keys()
            if direction in ("left", "right") and keys:
                delta = -1 if direction == "left" else 1
                self.bar_focus_index = _clamp(self.bar_focus_index + delta, 0, len(keys) - 1)
                key = keys[self.bar_focus_index]
                self.focus_region = "search" if key == "search" else "filters"
                self._notify(self._filter_bar_label(key))
            elif direction == "up":
                self._enter_focus_region("nav")
            elif direction == "down":
                self.focus_region = "content"
            return
        if section == "youtube" and self.focus_region == "filters":
            if direction in ("left", "right"):
                self.yt_tab = _wrap_index(self.yt_tab + (-1 if direction == "left" else 1), len(YT_TABS))
                self.yt_index = 0
                self.focus["youtube"] = 0
                self._load_youtube_tab()
                self._notify(f"YOUTUBE · {YT_TABS[self.yt_tab][1]}")
            elif direction == "up":
                self._enter_focus_region("nav")
            elif direction == "down":
                self.focus_region = "content"
            return
        if section == "downloads":
            if self.focus_region == "downloads_tabs":
                if direction in ("left", "right"):
                    self.cycle_downloads_tab(-1 if direction == "left" else 1)
                elif direction == "down":
                    self.focus_region = "downloads_rows" if self.downloads_items() else "downloads_actions"
                elif direction == "up":
                    self._enter_focus_region("nav")
                return
            if self.focus_region == "downloads_actions":
                actions = self.current_download_actions()
                if direction in ("left", "right") and actions:
                    self.download_action_index = _wrap_index(
                        self.download_action_index + (-1 if direction == "left" else 1), len(actions))
                elif direction in ("up", "down"):
                    self.focus_region = "downloads_rows"
                return
            items = self.downloads_items()
            if direction in ("left", "right"):
                # Keep the existing tab cycling gesture on the horizontal tab row.
                self.cycle_downloads_tab(-1 if direction == "left" else 1)
            elif direction == "up":
                if not items or self.focus.get("downloads", 0) <= 0:
                    self._enter_focus_region("downloads_tabs")
                else:
                    self.focus["downloads"] = self.focus.get("downloads", 0) - 1
            elif direction == "down":
                if items and self.focus.get("downloads", 0) < len(items) - 1:
                    self.focus["downloads"] = self.focus.get("downloads", 0) + 1
                else:
                    self.download_action_index = 0
                    self.focus_region = "downloads_actions"
            return
        if section == "settings" and self.focus_region in ("settings", "content"):
            rows = self.settings_rows()
            if not rows:
                return
            self.focus_region = "settings"
            if direction == "up":
                if self.setting_index <= 0:
                    self._enter_focus_region("nav")
                else:
                    self.setting_index -= 1
            elif direction == "down":
                self.setting_index = min(len(rows) - 1, self.setting_index + 1)
            elif direction in ("left", "right"):
                self._cycle_setting(-1 if direction == "left" else 1)
            return
        if direction == "up" and self._at_first_content_row():
            if section in ("movies", "ondemand"):
                self._enter_focus_region("filters")
            elif section == "youtube":
                self._enter_focus_region("filters")
            elif section == "search":
                self._enter_focus_region("search_tabs")
            else:
                self._enter_focus_region("nav")
            return
        if section in ("movies", "ondemand"):
            self._move_catalog_grid(direction)
        elif section == "series":
            self._move_series_content(direction)
        elif section == "youtube":
            if direction in ("left", "right"):
                self.yt_tab = _wrap_index(self.yt_tab + (-1 if direction == "left" else 1), len(YT_TABS))
                self.yt_index = 0
                self.focus["youtube"] = 0
                self._load_youtube_tab()
                self._notify(f"YOUTUBE · {YT_TABS[self.yt_tab][1]}")
            else:
                self._move_vertical_content(direction)
        else:
            self._move_vertical_content(direction)

    def _move_vertical_content(self, direction: str) -> None:
        items = self.items_for_section()
        if not items:
            return
        index = self.focus_index()
        if direction == "up":
            if index <= 0:
                self._enter_focus_region("nav")
            else:
                self.set_focus(index - 1)
        elif direction == "down":
            self.set_focus(min(len(items) - 1, index + 1))

    def _move_series_content(self, direction: str) -> None:
        rows = self.series_items()
        if not rows:
            return
        if direction in ("up", "down"):
            self.series_focus = "series"
            if direction == "up":
                if self.series_index <= 0:
                    self._enter_focus_region("nav")
                else:
                    self.series_index -= 1
                    self.episode_index = 0
                    self.series_season_index = 0
            else:
                if self.series_index < len(rows) - 1:
                    self.series_index += 1
                    self.episode_index = 0
                    self.series_season_index = 0
            return
        episodes = self.series_episode_items()
        if episodes:
            self.series_focus = "episodes"
            delta = -1 if direction == "left" else 1
            self.episode_index = _clamp(self.episode_index + delta, 0, len(episodes) - 1)

    def _move_catalog_grid(self, direction: str) -> None:
        items = self.items_for_section()
        if not items:
            return
        cols = self.movie_columns()
        count = len(items)
        index = self.focus_index()
        row, col = divmod(index, cols)
        target = index
        if direction == "left":
            if col > 0:
                target = index - 1
        elif direction == "right":
            last_col = min(cols, count - row * cols) - 1
            if col < last_col:
                target = index + 1
        elif direction == "up":
            if row > 0:
                target = index - cols
        elif direction == "down":
            candidate = index + cols
            if candidate < count:
                target = candidate
            else:
                next_row_start = (row + 1) * cols
                if next_row_start < count:
                    target = count - 1
        self.set_focus(_clamp(target, 0, count - 1))

    # -------------------------------------------------------------- focus movement
    def _move_vertical(self, delta: int) -> None:
        if self.section == "home":
            shelves = [(label, items) for label, items in self.home_shelves() if items]
            if not shelves:
                return
            self.home_shelf_index = _clamp(self.home_shelf_index + delta, 0, len(shelves) - 1)
            self.home_card_index = min(self.home_card_index, len(shelves[self.home_shelf_index][1]) - 1)
            return
        if self.section == "series":
            rows = self.series_items()
            if not rows:
                return
            self.series_index = _wrap_index(self.series_index + delta, len(rows))
            self.episode_index = 0
            self.series_season_index = 0
            return
        if self.section == "movies" and self.library_query.strip():
            pass
        items = self.items_for_section()
        if items:
            self.set_focus(self.focus_index() + delta)
            return
        if self.section == "series":
            return
        if self.section == "settings":
            rows = self.settings_rows()
            if rows:
                self.setting_index = _wrap_index(self.setting_index + delta, len(rows))

    def _move_horizontal(self, delta: int) -> None:
        if self.section == "home":
            shelves = [(label, items) for label, items in self.home_shelves() if items]
            if not shelves:
                return
            self.home_shelf_index = _clamp(self.home_shelf_index, 0, len(shelves) - 1)
            self.home_card_index = _clamp(self.home_card_index + delta, 0, len(shelves[self.home_shelf_index][1]) - 1)
            return
        if self.section == "youtube":
            self.yt_tab = _wrap_index(self.yt_tab + delta, len(YT_TABS))
            self.yt_index = 0
            self._load_youtube_tab()
            self._notify(f"YOUTUBE · {YT_TABS[self.yt_tab][1]}")
            self.focus["youtube"] = 0
            return
        if self.section in ("movies", "ondemand"):
            items = self.items_for_section()
            if not items:
                return
            cols = self.movie_columns()
            row = self.focus_index() // cols
            col = self.focus_index() % cols
            max_row_start = ((len(items) - 1) // cols) * cols
            target_row = min(row, max_row_start // cols)
            row_items = min(cols, len(items) - target_row * cols)
            new_col = _clamp(col + delta, 0, max(0, row_items - 1))
            self.set_focus(target_row * cols + new_col)
            return
        if self.section == "series":
            episodes = self.series_episode_items()
            if episodes:
                self.episode_index = _wrap_index(self.episode_index + delta, len(episodes))
            return
        if self.section == "settings":
            self._cycle_setting(delta)
            return
        if self.section == "downloads":
            self.cycle_downloads_tab(delta)
            return
        if self.section in ("stories", "news", "screensavers"):
            return
        if self.section == "myday":
            return

    def movie_columns(self) -> int:
        """Responsive column count derived from the rendered viewport width."""
        width = max(320, int(getattr(self, "view_width", 1280) or 1280))
        margin = max(18, int(width * 0.024))
        content_w = max(100, width - margin * 2)
        gap = max(10, content_w * 0.013)
        cols = int((content_w + gap) // (230.0 + gap))
        return max(2, min(6, cols))

    # -------------------------------------------------------------- section select
    def select(self) -> None:
        if self.overlay == "keyboard":
            self._activate_keyboard_key()
            return
        if self.overlay == "cast":
            self._activate_cast_row()
            return
        if self.overlay == "guide":
            self._select_guide_channel()
            return
        if self.overlay == "remotes":
            self._toggle_remote_profile()
            return
        if self.overlay == "screensaver":
            self._toggle_screensaver_pause()
            return
        if self.overlay == "playback":
            if self.focus_region == "playback_controls":
                self._activate_playback_control()
            else:
                self._toggle_playback_pause()
            return
        if self.overlay == "control_menu":
            self._activate_control_menu()
            return
        if self.overlay == "remote_map":
            self._cycle_remote_mapping(1)
            return
        if self.overlay == "detail":
            self._activate_detail_action()
            return

        # Focus regions: Enter activates only the focused region element.
        if self.focus_region == "nav":
            self._activate_nav()
            return
        if self.section == "search":
            if self.focus_region == "search_tabs":
                self._notify(f"SOURCE · {self.search_source_label()}")
                return
            items = self.search_items()
            if items:
                self.open_detail(items[self.focus_index("search")])
            else:
                self._notify("NO SEARCH RESULTS · PRESS S TO SEARCH")
            return
        if self.section in ("movies", "ondemand") and self.focus_region in ("filters", "search"):
            self._activate_filter_bar()
            return
        if self.section == "youtube" and self.focus_region == "filters":
            self._load_youtube_tab()
            self._notify(f"YOUTUBE · {YT_TABS[_wrap_index(self.yt_tab, len(YT_TABS))][1]}")
            return
        if self.section == "downloads":
            if self.focus_region == "downloads_tabs":
                self._notify(f"SMART DOWNLOADS · {self.downloads_tab_label()}")
                return
            if self.focus_region == "downloads_actions":
                self._activate_download_action()
                return

        if self.section == "home":
            items = self.items_for_section("home")
            item = items[self.focus_index("home")] if items else None
            if item is None:
                self._notify("HOME HAS NO AVAILABLE ITEMS")
            elif item.kind == "channel":
                self._open_channel_playback(item)
            else:
                self.open_detail(item)
        elif self.section == "live":
            items = self.channel_items()
            if not items:
                self._notify("NO CHANNELS AVAILABLE")
                return
            self._open_channel_playback(items[self.focus_index()])
        elif self.section in ("movies", "ondemand"):
            items = self.items_for_section()
            if items:
                self.open_detail(items[self.focus_index()])
        elif self.section == "series":
            episode = self.current_episode_item()
            if episode is not None:
                self.open_detail(episode)
            else:
                self._notify("NO EPISODES FOR THIS SERIES")
        elif self.section == "youtube":
            items = self.youtube_items()
            if items:
                self._open_youtube_item(items[self.focus_index()])
        elif self.section == "stories":
            items = self.story_items()
            if items:
                self._open_playback_item(items[self.focus_index()])
        elif self.section == "news":
            items = self.news_items()
            if items:
                self._open_playback_item(items[self.focus_index()])
        elif self.section == "myday":
            rows = self.dashboard_items()
            if rows:
                task = rows[self.focus_index()].extra.get("task")
                if isinstance(task, dict):
                    task["done"] = not bool(task.get("done"))
                    self._notify(f"TASK {'DONE' if task['done'] else 'OPEN'}: {task['title']}")
                self.set_focus(self.focus_index())
        elif self.section == "vulnwatch":
            items = self.vulnwatch_items()
            if items:
                self._open_playback_item(items[self.focus_index()])
        elif self.section == "settings":
            self._activate_setting()
        elif self.section == "downloads":
            self._activate_download_row()
        elif self.section == "screensavers":
            items = self.screensaver_items()
            if items:
                scene = str(items[self.focus_index()].extra.get("scene") or self.default_screensaver)
                self.open_screensaver(scene)

    def back(self) -> None:
        if self.overlay is None:
            if self.section == "home":
                self.go_section("live")
                return
            if self.focus_region == "nav":
                self._sync_section_focus()
                self._notify("BACK TO CONTENT")
                return
            if self.section in ("movies", "ondemand") and self.focus_region in ("filters", "search"):
                self.focus_region = "content"
                self._notify("BACK TO CONTENT")
                return
            if self.section == "youtube" and self.focus_region == "filters":
                self.focus_region = "content"
                self._notify("BACK TO RESULTS")
                return
            if self.section == "downloads" and self.focus_region in ("downloads_tabs", "downloads_actions"):
                self.focus_region = "downloads_rows"
                self._notify("BACK TO DOWNLOAD LIST")
                return
            if self.section == "search" and self.focus_region == "search_tabs":
                self.focus_region = "content"
                self._notify("BACK TO SEARCH RESULTS")
                return
        if self.overlay == "keyboard":
            return_to_cast = self._keyboard_return_overlay == "cast"
            self.keyboard = {}
            self._keyboard_return_overlay = None
            if return_to_cast:
                self.overlay = "cast"
                self.focus_region = "cast"
                self.refresh_cast_devices()
                self._notify("CAST DEVICE SETUP")
            else:
                self.overlay = None
                self._notify("SEARCH CANCELLED")
            return
        if self.overlay == "cast":
            self.close_cast_dialog()
            return
        if self.overlay == "control_menu":
            previous = self._control_menu_return_overlay
            self._control_menu_return_overlay = None
            self.overlay = previous if previous in ("playback", "guide") else None
            if self.overlay == "playback" and not self.playback:
                self.overlay = None
            if self.overlay == "playback" and self.playback:
                self.playback["controls_visible"] = False
                self.playback_overlay_visible = False
                self.focus_region = "playback"
            return
        if self.overlay == "remote_map":
            self.overlay = None
            self._notify("REMOTE BUTTON MAPPINGS SAVED")
            return
        if self.overlay == "guide":
            self.overlay = self._guide_return_overlay
            self._guide_return_overlay = None
            if self.overlay == "playback" and not self.playback:
                self.overlay = None
            return
        if self.overlay == "remotes":
            self.overlay = None
            return
        if self.overlay == "screensaver":
            self.overlay = None
            self.screensaver = {}
            self._notify("SCREENSAVER CLOSED")
            return
        if self.overlay == "detail":
            self.detail = {}
            self.overlay = None
            self.focus_region = getattr(self, "_detail_return_region", "content") or "content"
            self._notify("BACK TO CATALOG")
            return
        if self.overlay == "playback":
            self.playback_overlay_visible = False
            if self.playback.get("cast_active"):
                self._save_cast_progress(finished=False)
                had_detail = bool(self.detail)
                self.playback = {}
                self._restore_browse_context(had_detail)
                self._notify("CAST CONTINUES ON RECEIVER · BROWSING")
                return
            if self.playback.get("ondemand_key"):
                self._save_ondemand_progress(finished=False)
                had_detail = bool(self.detail)
                self.playback = {}
                self._restore_browse_context(had_detail)
                self._notify("RESUME LATER FROM YOUR CATALOG" if had_detail else "RETURNED TO CATALOG")
                return
            self.overlay = None
            self.playback = {}
            self.focus_region = "content"
            self._notify("RETURNED TO MATTFLIX")
            return
        if self.section != "live":
            self.section = "live"
            self._sync_section_focus()
            self._sync_live_focus()
            self._notify("BACK TO LIVE TV")
        else:
            self._notify("LIVE TV HOME")

    # ---------------------------------------------------------------- on-demand UI
    def _series_season_step(self, delta: int) -> None:
        seasons = self.series_season_numbers()
        if not seasons:
            return
        self.series_season_index = _wrap_index(self.series_season_index + delta, len(seasons))
        self.episode_index = 0
        self._notify(f"SEASON {seasons[self.series_season_index]}")

    def cycle_ondemand_filter(self, delta: int = 1) -> None:
        options = [key for key, _label in self.ondemand_filter_options()]
        if not options:
            return
        current = self.ondemand_filter if self.ondemand_filter in options else options[0]
        self.ondemand_filter = options[_wrap_index(options.index(current) + delta, len(options))]
        self.focus["movies"] = 0
        self.focus["ondemand"] = 0
        label = dict(self.ondemand_filter_options()).get(self.ondemand_filter, self.ondemand_filter)
        self._notify(f"BROWSE · {label}")

    def set_ondemand_filter(self, key: str) -> None:
        options = [value for value, _label in self.ondemand_filter_options()]
        if key not in options:
            return
        self.ondemand_filter = key
        self.focus["movies"] = 0
        self.focus["ondemand"] = 0
        label = dict(self.ondemand_filter_options()).get(key, key)
        self._notify(f"BROWSE · {label}")

    def cycle_ondemand_genre(self, delta: int = 1) -> None:
        options = self.ondemand_genre_options()
        current = self.ondemand_genre if self.ondemand_genre in options else ""
        self.ondemand_genre = options[_wrap_index(options.index(current) + delta, len(options))]
        self.focus["movies"] = 0
        self.focus["ondemand"] = 0
        self._notify(f"GENRE · {self.ondemand_genre.title() if self.ondemand_genre else 'ALL'}")

    def set_ondemand_genre(self, genre: str) -> None:
        value = str(genre or "").strip().lower()
        options = [item.lower() for item in self.ondemand_genre_options()]
        if value not in options:
            value = ""
        self.ondemand_genre = value
        self.focus["movies"] = 0
        self.focus["ondemand"] = 0
        self._notify(f"GENRE · {value.title() if value else 'ALL'}")

    def open_detail(self, item: UIItem) -> None:
        self.detail = {"item": item}
        self.detail_action_index = 0
        self.overlay = "detail"
        self._detail_return_region = self.focus_region if self.focus_region not in ("nav", "filters", "search") else "content"
        self.focus_region = "detail"
        self._notify(f"DETAILS · {item.title.upper()}"[:140])

    def detail_actions(self) -> List[Dict[str, str]]:
        item = self.detail.get("item") if isinstance(self.detail, Mapping) else None
        if item is None:
            return []
        if item.kind == "search_result" or (isinstance(item.extra, Mapping) and item.extra.get("search_result")):
            result = item.extra.get("result") if isinstance(item.extra, Mapping) else None
            if result is not None:
                return self.search_result_actions(result)
        raw = item.extra.get("raw") if isinstance(item.extra, Mapping) else None
        od = self.ondemand
        resume = float(od.resume_position(raw)) if raw is not None and od is not None else 0.0
        favorite = bool(od.is_favorite(raw)) if raw is not None and od is not None else False
        in_list = bool(od.is_in_my_list(raw)) if raw is not None and od is not None else False
        actions: List[Dict[str, str]] = [
            {"id": "watch", "label": f"RESUME {format_clock(resume)}" if resume > 0 else "WATCH NOW"},
            {"id": "favorite", "label": "REMOVE FAVORITE" if favorite else "ADD TO FAVORITES"},
            {"id": "mylist", "label": "REMOVE FROM MY LIST" if in_list else "ADD TO MY LIST"},
        ]
        if (
            raw is not None and od is not None
            and str(getattr(raw, "media_kind", "")) == "episode"
            and od.next_episode(raw) is not None
        ):
            actions.append({"id": "next_episode", "label": "PLAY NEXT EPISODE"})
        actions.append({"id": "back", "label": "BACK"})
        return actions

    def _activate_detail_action(self) -> None:
        item = self.detail.get("item") if isinstance(self.detail, Mapping) else None
        actions = self.detail_actions()
        if item is None or not actions:
            return
        action = actions[_clamp(self.detail_action_index, 0, len(actions) - 1)]
        if item.kind == "search_result" or (isinstance(item.extra, Mapping) and item.extra.get("search_result")):
            result = item.extra.get("result") if isinstance(item.extra, Mapping) else None
            if result is not None:
                self._activate_search_result_action(str(action.get("id") or ""), result)
                return
        raw = item.extra.get("raw") if isinstance(item.extra, Mapping) else None
        od = self.ondemand
        action_id = action.get("id")
        if action_id == "watch":
            self._open_playback_item(item)
        elif action_id == "favorite":
            self.toggle_favorite()
        elif action_id == "mylist":
            if raw is not None and od is not None:
                active = od.toggle_my_list(raw)
                self._notify("ADDED TO MY LIST" if active else "REMOVED FROM MY LIST")
        elif action_id == "next_episode":
            if raw is not None and od is not None:
                nxt = od.next_episode(raw)
                if nxt is not None:
                    self.detail = {"item": self._media_ui_item(nxt, prefix="episode")}
                    self.detail_action_index = 0
                    self._notify("NEXT EPISODE SELECTED")
        elif action_id == "back":
            self.back()

    def _key_detail(self, key: str) -> None:
        actions = self.detail_actions()
        if key in ("back", "escape"):
            self.back()
        elif key in ("left", "up"):
            if actions:
                self.detail_action_index = _wrap_index(self.detail_action_index - 1, len(actions))
        elif key in ("right", "down"):
            if actions:
                self.detail_action_index = _wrap_index(self.detail_action_index + 1, len(actions))
        elif key in ("select", "enter", "play_pause"):
            self._activate_detail_action()
        elif key == "favorite":
            self.toggle_favorite()
        elif key in ("search", "universal_search"):
            self.open_universal_search()
        elif key == "home":
            self.home()
        elif key == "guide":
            self.open_guide()

    def _ondemand_context_item(self) -> Optional[UIItem]:
        if self.overlay == "detail":
            item = self.detail.get("item") if isinstance(self.detail, Mapping) else None
            return item if isinstance(item, UIItem) else None
        if self.overlay in ("playback", "control_menu") and self.playback.get("movie_id"):
            od = self.ondemand
            raw = od.find(str(self.playback.get("movie_id"))) if od is not None else None
            if raw is not None:
                kind = "episode" if str(getattr(raw, "media_kind", "")) == "episode" else "movie"
                return self._media_ui_item(raw, prefix=kind)
            return None
        if self.overlay is not None:
            return None
        if self.section == "series":
            return self.current_episode_item()
        if self.section in ("movies", "ondemand"):
            items = self.items_for_section()
            if items:
                return items[self.focus_index()]
        return None

    def play_selected_directly(self) -> None:
        """Start playback from a double-click without opening the detail page."""
        if self.section in ("movies", "ondemand"):
            items = self.items_for_section()
            if items:
                self._open_playback_item(items[self.focus_index()])
        elif self.section == "series":
            episode = self.current_episode_item()
            if episode is not None:
                self._open_playback_item(episode)

    def _save_ondemand_progress(self, *, finished: bool = False) -> None:
        if not self.playback.get("ondemand_key") or self.ondemand is None:
            return
        raw = self.ondemand.find(str(self.playback.get("movie_id") or ""))
        if raw is None:
            return
        position = float(self.playback.get("position") or 0.0)
        duration = float(self.playback.get("duration") or 0.0)
        self.ondemand.record_progress(raw, position, duration, finished=finished)
        self._last_ondemand_save = self.clock()

    def update_ondemand_playback(self, position: float, duration: float = 0.0) -> None:
        """Sync embedded player position and persist progress periodically."""
        if not self.playback.get("ondemand_key"):
            return
        try:
            self.playback["position"] = max(0.0, float(position))
            if float(duration or 0.0) > 0.0:
                self.playback["duration"] = float(duration)
        except (TypeError, ValueError):
            return
        if self.playback.get("paused"):
            self.playback["state"] = "PAUSED"
        else:
            self.playback["state"] = "PLAYING"
        if self.clock() - self._last_ondemand_save >= 5.0:
            self._save_ondemand_progress(finished=False)

    def finish_ondemand_playback(self) -> bool:
        """Handle natural end of a movie/episode and auto-play the next episode."""
        if not self.playback.get("ondemand_key") or getattr(self, "_ondemand_eof_handled", False):
            return False
        self._ondemand_eof_handled = True
        raw = self.ondemand.find(str(self.playback.get("movie_id") or "")) if self.ondemand is not None else None
        if raw is not None:
            self._save_ondemand_progress(finished=True)
        nxt = None
        if raw is not None and str(getattr(raw, "media_kind", "")) == "episode" and self.ondemand is not None:
            nxt = self.ondemand.next_episode(raw)
        if nxt is not None:
            item = self._media_ui_item(nxt, prefix="episode")
            self._open_playback_item(item)
            self._notify(f"NEXT EPISODE · {item.title.upper()}"[:140])
            return True
        had_detail = bool(self.detail)
        self.playback = {}
        self.overlay = "detail" if had_detail else None
        self._notify("PLAYBACK FINISHED")
        return False

    # ---------------------------------------------------------------- playback overlay
    def _capture_browse_context(self) -> Dict[str, Any]:
        return {
            "section": self.section,
            "focus": dict(self.focus),
            "ondemand_filter": self.ondemand_filter,
            "ondemand_genre": self.ondemand_genre,
            "series_index": self.series_index,
            "episode_index": self.episode_index,
            "series_season_index": self.series_season_index,
            "series_focus": self.series_focus,
            "bar_focus_index": self.bar_focus_index,
            "detail": dict(self.detail) if isinstance(self.detail, Mapping) else {},
            "detail_action_index": self.detail_action_index,
            "guide_category": self.guide_category,
            "guide_filter_key": self.guide_filter_key,
            "guide_focus_zone": self.guide_focus_zone,
            "guide_index": self.guide_index,
            "search_query": self.search_query,
            "search_source": self.search_source,
            "search_index": int(self.focus.get("search", 0)),
            "search_quality": self.search_quality,
        }

    def _restore_browse_context(self, had_detail: bool = False) -> None:
        ctx = self._playback_browse_return if isinstance(self._playback_browse_return, dict) else {}
        if ctx:
            self.section = str(ctx.get("section") or self.section)
            focus = ctx.get("focus")
            if isinstance(focus, Mapping):
                self.focus.update({key: int(value) for key, value in focus.items() if str(key) in self.focus})
            self.ondemand_filter = str(ctx.get("ondemand_filter") or self.ondemand_filter)
            self.ondemand_genre = str(ctx.get("ondemand_genre") or self.ondemand_genre)
            self.series_index = int(ctx.get("series_index", self.series_index) or 0)
            self.episode_index = int(ctx.get("episode_index", self.episode_index) or 0)
            self.series_season_index = int(ctx.get("series_season_index", self.series_season_index) or 0)
            self.series_focus = str(ctx.get("series_focus") or self.series_focus)
            self.bar_focus_index = int(ctx.get("bar_focus_index", self.bar_focus_index) or 0)
            detail = ctx.get("detail")
            self.detail = dict(detail) if had_detail and isinstance(detail, Mapping) and detail else (dict(self.detail) if had_detail else {})
            self.detail_action_index = int(ctx.get("detail_action_index", self.detail_action_index) or 0)
            self.guide_category = int(ctx.get("guide_category", self.guide_category) or 0)
            self.guide_filter_key = str(ctx.get("guide_filter_key") or self.guide_filter_key)
            self.guide_focus_zone = str(ctx.get("guide_focus_zone") or self.guide_focus_zone)
            self.guide_index = int(ctx.get("guide_index", self.guide_index) or 0)
            self.search_query = str(ctx.get("search_query", self.search_query) or "")
            self.search_source = str(ctx.get("search_source", self.search_source) or "all")
            self.search_quality = str(ctx.get("search_quality", self.search_quality) or "1080p")
            self.focus["search"] = int(ctx.get("search_index", self.focus.get("search", 0)) or 0)
        elif not had_detail:
            self.detail = {}
        self.overlay = "detail" if had_detail else None
        self.focus_region = "detail" if had_detail else "content"
        self._playback_browse_return = {}

    def _leave_playback_saving(self) -> None:
        if not self.playback:
            return
        if self.playback.get("cast_active"):
            self._save_cast_progress(finished=False)
        elif self.playback.get("ondemand_key"):
            self._save_ondemand_progress(finished=False)

    def _open_playback_item(self, item: UIItem) -> None:
        if self.overlay != "playback":
            self._playback_browse_return = self._capture_browse_context()
        kind = item.kind
        duration = 0.0
        raw = item.extra.get("raw")
        od = self.ondemand
        if kind in ("movie", "episode") and raw is not None:
            duration = float(getattr(raw, "effective_duration", getattr(raw, "duration", 0.0)) or 0.0)
        if kind in ("movie", "episode") and raw is not None and str(getattr(raw, "source", "") or "") in ("ssh", "local"):
            movie_id = str(getattr(raw, "movie_id", "") or item.id.split(":", 1)[-1])
            resume = float(od.resume_position(raw)) if od is not None else 0.0
            info = od.info(raw) if od is not None else {}
            title = str(info.get("title") or item.title)
            self.playback = {
                "kind": kind,
                "item_id": item.id,
                "movie_id": movie_id,
                "ondemand_key": f"ondemand:{movie_id}",
                "title": title,
                "subtitle": item.subtitle,
                "meta": item.meta,
                "description": item.description,
                "badge": item.badge,
                "artwork": item.artwork,
                "url": "",
                "embed_url": "",
                "live": False,
                "duration": duration,
                "position": resume,
                "resume_position": resume,
                "volume": int(self.playback.get("volume", 70)) if self.playback else 70,
                "muted": bool(self.playback.get("muted", False)) if self.playback else False,
                "subtitles": bool(self.playback.get("subtitles", False)) if self.playback else False,
                "paused": False,
                "controls_visible": False,
                "seek_request": None,
                "state": "RESUMING" if resume > 0 else "LOADING",
                "note": (f"RESUMING AT {format_clock(resume)} · READ-ONLY R510 STREAM" if resume > 0 else "AUTHORIZED PERSONAL LIBRARY · NATIVE PLAYBACK"),
            }
            self._ondemand_eof_handled = False
            self._last_ondemand_save = self.clock()
            self.overlay = "playback"
            self.playback_overlay_visible = False
            self.focus_region = "playback"
            self.playback_control_index = 0
            self._notify((f"RESUMING {title.upper()} AT {format_clock(resume)}" if resume > 0 else f"PLAYING {title.upper()}")[:140])
            return
        self.playback = {
            "kind": kind,
            "item_id": item.id,
            "title": item.title,
            "subtitle": item.subtitle,
            "meta": item.meta,
            "description": item.description,
            "badge": item.badge,
            "artwork": item.artwork,
            "url": item.url,
            "embed_url": "",
            "live": bool(item.live),
            "duration": duration,
            "position": 0.0,
            "volume": int(self.playback.get("volume", 70)) if self.playback else 70,
            "muted": bool(self.playback.get("muted", False)) if self.playback else False,
            "subtitles": bool(self.playback.get("subtitles", False)) if self.playback else False,
            "paused": False,
            "controls_visible": False,
            "state": "PLAYBACK SURFACE READY · PROTOTYPE",
            "note": "",
        }
        if kind == "story":
            self.playback["note"] = "Original ASCII storytelling episode. The existing story engine renders this channel in Phase 6."
        elif kind == "news":
            self.playback["note"] = "Cached news headline readout. CH 18 news broadcast integrates in Phase 6."
        elif kind == "vulnwatch_info":
            self.playback["state"] = "READ-ONLY SLATE · NO SESSION STARTED"
            self.playback["note"] = "The prototype never starts the interactive VulnWatch remote dashboard."
        self.overlay = "playback"
        self.playback_overlay_visible = False
        self.focus_region = "playback"
        self.playback_control_index = 0

    def _open_channel_playback(self, item: UIItem) -> None:
        if self.overlay != "playback":
            self._playback_browse_return = self._capture_browse_context()
        raw = item.extra.get("raw") if isinstance(item.extra, Mapping) else item
        if not isinstance(raw, Mapping):
            raw = self.current_channel_item()
        key = str(raw.get("key") or self.tuned_channel)
        number = str(raw.get("number") or "0")
        name = str(raw.get("name") or key)
        program_title, program_desc = self._channel_program(raw)
        if key != self.tuned_channel:
            self.previous_channel = self.tuned_channel
            self.tuned_channel = key
        self.section = "live"
        self._sync_live_focus()
        self.playback = {
            "kind": "channel",
            "item_id": f"channel:{key}",
            "title": name,
            "subtitle": f"CH {number.zfill(2)} · {raw.get('station', '')}",
            "meta": f"NOW: {program_title}",
            "description": program_desc or str(raw.get("tagline") or ""),
            "badge": "LIVE TV" if raw.get("category") == "live" else "ORIGINAL ASCII",
            "artwork": "backdrop",
            "url": "",
            "embed_url": "",
            "live": True,
            "duration": 0.0,
            "position": 0.0,
            "volume": int(self.playback.get("volume", 70)),
            "muted": bool(self.playback.get("muted", False)),
            "subtitles": bool(self.playback.get("subtitles", False)),
            "paused": bool(self.playback.get("paused", False)) if self.overlay == "playback" else False,
            "controls_visible": False,
            "state": "CHANNEL ENGINE ACTIVE",
            "note": "Shared channel engine · one decoder stays active across guide preview and fullscreen.",
            "channel_key": key,
            "channel_number": number,
        }
        self.overlay = "playback"
        self.playback_overlay_visible = False
        self.focus_region = "playback"
        self.playback_control_index = 0
        self._sync_program_metadata(refresh=True)
        self.show_info_overlay()

    def _open_youtube_item(self, item: UIItem) -> None:
        if self.overlay != "playback":
            self._playback_browse_return = self._capture_browse_context()
        if item.kind == "youtube_info":
            if not item.url:
                self._notify("PRESS / TO SEARCH YOUTUBE")
                return
            self.playback = {
                "kind": "youtube",
                "item_id": item.id,
                "title": item.title,
                "subtitle": item.subtitle,
                "meta": item.meta,
                "description": item.description,
                "badge": "OFFICIAL YOUTUBE",
                "artwork": "backdrop",
                "url": item.url,
                "embed_url": "",
                "live": False,
                "duration": 0.0,
                "position": 0.0,
                "volume": int(self.playback.get("volume", 70)),
                "muted": bool(self.playback.get("muted", False)),
                "subtitles": bool(self.playback.get("subtitles", False)),
                "paused": False,
                "controls_visible": False,
                "state": "MANAGED OFFICIAL WINDOW READY · PHASE 5",
                "note": "Guest mode opens the official YouTube search page in managed fullscreen Chromium and returns to MattFlix with selection preserved.",
            }
            self.overlay = "playback"
            self.playback_overlay_visible = False
            self.focus_region = "playback"
            self.playback_control_index = 0
            return

        video_id = str(item.extra.get("video_id") or "")
        fixture = bool(item.extra.get("fixture", False))
        embed_url = ""
        if video_id:
            try:
                from youtube_official import youtube_embed_url

                embed_url = youtube_embed_url(video_id)
            except Exception:
                embed_url = ""
        if fixture:
            state = "SAMPLE ITEM · FICTIONAL DATA · NO PLAYBACK"
            note = "Fixture data only. Real YouTube results open in the official embedded player where permitted, or in a managed fullscreen Chromium window with automatic return."
        else:
            state = "OFFICIAL YOUTUBE EMBED READY · PHASE 5"
            note = "Official embed URL is used where YouTube permits embedding. If embedding is unavailable, a managed fullscreen official Chromium window provides remote navigation and automatic return to MattFlix."
        self.playback = {
            "kind": "youtube",
            "item_id": item.id,
            "title": item.title,
            "subtitle": item.subtitle,
            "meta": item.meta,
            "description": item.description,
            "badge": "LIVE" if item.live else "OFFICIAL YOUTUBE",
            "artwork": "thumb",
            "url": item.url,
            "embed_url": embed_url,
            "live": bool(item.live),
            "duration": 0.0,
            "position": 0.0,
            "volume": int(self.playback.get("volume", 70)),
            "muted": bool(self.playback.get("muted", False)),
            "subtitles": bool(self.playback.get("subtitles", False)),
            "paused": False,
            "controls_visible": False,
            "state": state,
            "note": note,
            "video_id": video_id,
            "fixture": fixture,
        }
        self.overlay = "playback"
        self.playback_overlay_visible = False
        self.focus_region = "playback"
        self.playback_control_index = 0

    def _episode_neighbor(self, delta: int) -> Any:
        """Return the previous/next episode record for the active episode."""
        pb = self.playback
        od = self.ondemand
        if od is None or str(pb.get("kind")) != "episode":
            return None
        raw = od.find(str(pb.get("movie_id") or ""))
        if raw is None or str(getattr(raw, "media_kind", "")) != "episode":
            return None
        if delta > 0:
            return od.next_episode(raw)
        series = str(getattr(raw, "series", "") or "").strip().lower()
        current = (int(getattr(raw, "season", 0) or 0), int(getattr(raw, "episode", 0) or 0))
        candidates: List[Any] = []
        for item in od.episodes():
            if str(getattr(item, "series", "") or "").strip().lower() != series:
                continue
            key = (int(getattr(item, "season", 0) or 0), int(getattr(item, "episode", 0) or 0))
            if key < current:
                candidates.append((key, item))
        if not candidates:
            return None
        candidates.sort(key=lambda pair: pair[0])
        return candidates[-1][1]

    def playback_controls(self) -> List[Dict[str, Any]]:
        """One content-aware control model shared by keyboard, mouse and painting."""
        pb = self.playback if isinstance(self.playback, dict) else {}
        has = bool(pb)
        kind = str(pb.get("kind") or "")
        live = bool(pb.get("live"))
        is_channel = kind == "channel" or bool(pb.get("channel_key"))
        is_youtube = kind == "youtube"
        is_episode = kind == "episode"
        ondemand = bool(pb.get("ondemand_key"))
        cast_active = bool(pb.get("cast_active"))
        duration = float(pb.get("duration") or 0.0)
        seekable = has and not live and not is_youtube and (cast_active or ondemand or kind in ("movie", "episode"))
        if is_youtube:
            youtube_reason = "Official YouTube player controls this action"
        else:
            youtube_reason = ""
        rows: List[Dict[str, Any]] = []

        def add(control_id: str, label: str, enabled: bool = True, reason: str = "") -> None:
            rows.append({"id": control_id, "label": label, "enabled": bool(enabled and has), "reason": "" if (enabled and has) else (reason or ("No active playback" if not has else "Not supported for this content"))})

        add("play_pause", "PLAY" if pb.get("paused") else "PAUSE", has and not is_youtube, youtube_reason)
        add("volume_track", "VOLUME", has)
        add("subtitles", "CAPTIONS ON" if pb.get("subtitles") else "CAPTIONS OFF", has and not is_youtube, youtube_reason)
        add("cast", "CASTING" if cast_active else "CAST", has and not is_youtube, youtube_reason)
        back_label = "BACK TO GUIDE" if is_channel else "BACK TO LIBRARY"
        add("back", back_label, has)
        add("home", "HOME", has)
        if is_channel:
            start_reason = "Live TV cannot start over"
        elif live:
            start_reason = "Live content cannot start over"
        else:
            start_reason = youtube_reason or "Start Over is not available for this content"
        add("start_over", "START OVER", seekable, start_reason)
        if is_channel or live:
            seek_reason = "Live TV cannot seek"
        else:
            seek_reason = youtube_reason or "Seeking is not available for this content"
        add("rewind", "REWIND 10S", seekable, seek_reason)
        add("forward", "FORWARD 10S", seekable, seek_reason)
        seekbar_reason = seek_reason if not seekable else ("Seek bar is available when duration is known" if duration <= 0 else seek_reason)
        add("seek_bar", "SEEK", seekable and duration > 0, seekbar_reason)
        episode_reason = "Episode navigation is for TV episodes" if not is_episode else "No episode in that direction"
        has_prev = bool(is_episode and ondemand and self._episode_neighbor(-1) is not None)
        has_next = bool(is_episode and ondemand and self._episode_neighbor(1) is not None)
        add("prev_episode", "PREVIOUS EPISODE", has_prev, episode_reason if not is_episode else "Already at the first episode")
        add("next_episode", "NEXT EPISODE", has_next, episode_reason if not is_episode else "Already at the last episode")
        channel_reason = "Channel navigation is only for live channels" if not is_channel else youtube_reason
        add("prev_channel", "PREVIOUS CHANNEL", is_channel and not is_youtube, channel_reason)
        add("next_channel", "NEXT CHANNEL", is_channel and not is_youtube, channel_reason)
        add("mute", "UNMUTE" if pb.get("muted") else "MUTE", has)
        add("volume_down", "VOLUME -", has)
        add("volume_up", "VOLUME +", has)
        audio_reason = youtube_reason or ("No audio track selection is available" if not has else "Audio tracks are not available right now")
        add("audio_track", "AUDIO TRACK", has and not is_youtube, audio_reason)
        add("info", "PROGRAM INFO", has)
        add("exit_fullscreen", "EXIT FULLSCREEN", has)
        add("stop_watching", "STOP WATCHING", has)
        return rows

    def playback_control_keys(self) -> List[str]:
        return [row["id"] for row in self.playback_controls()]

    def show_playback_overlay(self) -> None:
        if self.overlay != "playback" or not self.playback:
            return
        self.playback_overlay_visible = True
        self.playback["controls_visible"] = True
        self.focus_region = "playback_controls"
        self._notify("PLAYBACK CONTROLS · ARROWS MOVE · ENTER SELECT · ESC CLOSE")

    def hide_playback_overlay(self) -> None:
        if self.overlay != "playback" or not self.playback:
            return
        self.playback_overlay_visible = False
        self.playback["controls_visible"] = False
        if self.focus_region == "playback_controls":
            self.focus_region = "playback"

    def toggle_playback_overlay(self) -> None:
        if self.playback_overlay_visible:
            self.hide_playback_overlay()
        else:
            self.show_playback_overlay()

    def _control_model_row(self, control_id: str) -> Dict[str, Any]:
        for row in self.playback_controls():
            if row["id"] == control_id:
                return row
        return {"id": control_id, "label": control_id, "enabled": False, "reason": "Unknown control"}

    def _activate_playback_control(self) -> None:
        keys = self.playback_control_keys()
        if not keys:
            return
        control_id = keys[_clamp(self.playback_control_index, 0, len(keys) - 1)]
        row = self._control_model_row(control_id)
        if not row.get("enabled"):
            self._notify(f"{row.get('label', control_id).upper()} UNAVAILABLE · {str(row.get('reason') or 'NOT SUPPORTED').upper()}"[:140])
            return
        if control_id == "play_pause":
            self._toggle_playback_pause()
        elif control_id == "volume_track":
            self.toggle_mute()
        elif control_id == "subtitles":
            self.toggle_subtitles()
        elif control_id == "cast":
            self.open_cast_dialog()
        elif control_id == "back":
            self.playback_back_to_previous()
        elif control_id == "home":
            self.home()
        elif control_id == "start_over":
            self.start_over_playback()
        elif control_id == "rewind":
            self._seek_playback(-10)
        elif control_id == "forward":
            self._seek_playback(10)
        elif control_id == "seek_bar":
            self._notify("SEEK BAR · LEFT/RIGHT ADJUST · CLICK TO JUMP")
        elif control_id == "prev_episode":
            self._episode_step(-1)
        elif control_id == "next_episode":
            self._episode_step(1)
        elif control_id == "prev_channel":
            was_visible = bool(self.playback_overlay_visible)
            self._channel_step(-1)
            if was_visible and self.overlay == "playback" and self.playback:
                self.playback_overlay_visible = True
                self.playback["controls_visible"] = True
                self.focus_region = "playback_controls"
        elif control_id == "next_channel":
            was_visible = bool(self.playback_overlay_visible)
            self._channel_step(1)
            if was_visible and self.overlay == "playback" and self.playback:
                self.playback_overlay_visible = True
                self.playback["controls_visible"] = True
                self.focus_region = "playback_controls"
        elif control_id == "mute":
            self.toggle_mute()
        elif control_id == "volume_down":
            self.adjust_volume(-5)
        elif control_id == "volume_up":
            self.adjust_volume(5)
        elif control_id == "audio_track":
            self.cycle_audio_track()
        elif control_id == "info":
            self.toggle_info_overlay()
        elif control_id == "exit_fullscreen":
            self.playback["fullscreen_toggle_request"] = True
            self._notify("FULLSCREEN TOGGLE · F11")
        elif control_id == "stop_watching":
            self.stop_watching()

    def playback_back_to_previous(self) -> None:
        """Back control: live returns to Guide; VOD returns to the library."""
        if not self.playback:
            return
        self.playback_overlay_visible = False
        if self.playback.get("cast_active"):
            self.back()
            return
        if self.playback.get("ondemand_key"):
            self._save_ondemand_progress(finished=False)
            self.playback = {}
            self._restore_browse_context(False)
            self.overlay = None
            self.focus_region = "content"
            self._notify("BACK TO LIBRARY")
            return
        if self.playback.get("kind") == "channel" or self.playback.get("channel_key"):
            self.playback["controls_visible"] = False
            self.open_guide()
            return
        self.back()

    def stop_watching(self) -> None:
        if not self.playback:
            self._notify("NO ACTIVE PLAYBACK")
            return
        self.playback_overlay_visible = False
        kind = self.playback.get("kind")
        if self.playback.get("ondemand_key") or self.playback.get("cast_active"):
            self.back()
            self._notify("STOPPED WATCHING")
            return
        if kind == "channel":
            self.playback["controls_visible"] = False
            self._leave_playback_saving()
            self.playback = {}
            self.overlay = None
            self.focus_region = "content"
            self._sync_live_focus()
            self._notify("STOPPED WATCHING")
            return
        self.back()
        self._notify("STOPPED WATCHING")

    def _episode_step(self, delta: int) -> None:
        if not self.playback or str(self.playback.get("kind")) != "episode":
            self._notify("EPISODE NAVIGATION UNAVAILABLE · NOT A TV EPISODE")
            return
        nxt = self._episode_neighbor(delta)
        if nxt is None:
            self._notify("NO PREVIOUS EPISODE" if delta < 0 else "NO NEXT EPISODE")
            return
        was_overlay_visible = bool(self.playback_overlay_visible)
        self._save_ondemand_progress(finished=False)
        item = self._media_ui_item(nxt, prefix="episode")
        self._open_playback_item(item)
        self.playback_overlay_visible = was_overlay_visible
        self.playback["controls_visible"] = was_overlay_visible
        if was_overlay_visible:
            self.focus_region = "playback_controls"
        if self.detail:
            self.detail = {"item": item}
            if self._playback_browse_return:
                self._playback_browse_return["detail"] = dict(self.detail)
        self._notify(("PREVIOUS EPISODE · " if delta < 0 else "NEXT EPISODE · ") + item.title.upper()[:120])

    def cycle_audio_track(self) -> None:
        if not self.playback:
            self._notify("NO ACTIVE PLAYBACK")
            return
        if str(self.playback.get("kind")) == "youtube":
            self._notify("AUDIO TRACK UNAVAILABLE · OFFICIAL YOUTUBE PLAYER CONTROLS THIS ACTION")
            return
        tracks = self.playback.get("audio_tracks")
        count = len(tracks) if isinstance(tracks, (list, tuple)) and tracks else 0
        current = int(self.playback.get("audio_track_index") or 0)
        if count <= 0:
            self.playback["audio_track_request"] = 0
            self._notify("AUDIO TRACK REQUESTED · PLAYER WILL LIST AVAILABLE TRACKS")
            return
        target = (current + 1) % count
        self.playback["audio_track_index"] = target
        self.playback["audio_track_request"] = target
        label = str(tracks[target]) if target < len(tracks) else f"TRACK {target + 1}"
        self._notify(f"AUDIO TRACK · {label.upper()}"[:140])

    def _key_playback(self, key: str) -> None:
        pb = self.playback
        if not pb:
            return
        if key == "home":
            self.home()
            return
        if key == "guide":
            if pb.get("ondemand_key"):
                self._save_ondemand_progress(finished=False)
            self.playback_overlay_visible = False
            pb["controls_visible"] = False
            self.open_guide()
            return
        if key in ("start_over", "refresh"):
            self.start_over_playback()
            return
        if key in ("back", "escape") and self.playback_overlay_visible:
            self.hide_playback_overlay()
            self._notify("CONTROLS CLOSED · ESC AGAIN TO LEAVE PLAYBACK")
            return
        if key in ("info", "i"):
            self.toggle_info_overlay()
            return
        is_live_channel = pb.get("kind") == "channel" or bool(pb.get("channel_key"))
        if is_live_channel and not self.playback_overlay_visible:
            # Hidden fullscreen live controls: Up/Down surf channels and Enter
            # reveals controls.  Visible menus never reach this branch.
            if key in ("select", "enter"):
                self.show_playback_overlay()
                return
            if key in ("up", "channel_up"):
                self._channel_step(1)
                return
            if key in ("down", "channel_down"):
                self._channel_step(-1)
                return
        controls_active = (
            self.playback_overlay_visible or self.focus_region == "playback_controls"
        ) and not (is_live_channel and not self.playback_overlay_visible)
        if controls_active:
            keys = self.playback_control_keys()
            if key in ("back", "escape"):
                self.hide_playback_overlay()
                self._notify("CONTROLS CLOSED · ESC AGAIN TO LEAVE PLAYBACK")
                return
            if key in ("left", "right", "up", "down") and keys:
                current_id = keys[_clamp(self.playback_control_index, 0, len(keys) - 1)]
                if current_id == "seek_bar" and key in ("left", "right"):
                    self._seek_playback(-10 if key == "left" else 10)
                    return
                delta = -1 if key in ("left", "up") else 1
                self.playback_control_index = _wrap_index(self.playback_control_index + delta, len(keys))
                row = self._control_model_row(keys[self.playback_control_index])
                detail = f" · UNAVAILABLE: {row.get('reason')}" if not row.get("enabled") else ""
                self._notify((f"PLAYBACK CONTROL · {row.get('label', keys[self.playback_control_index])}{detail}")[:140])
            elif key in ("select", "enter"):
                self._activate_playback_control()
            elif key == "play_pause":
                self._toggle_playback_pause()
            elif key == "subtitles":
                self.toggle_subtitles()
            elif key == "mute":
                self.toggle_mute()
            elif key == "volume_up":
                self.adjust_volume(5)
            elif key == "volume_down":
                self.adjust_volume(-5)
            return
        if key in ("back", "escape"):
            self.back()
            return
        if key in ("select", "enter"):
            self.show_playback_overlay()
            return
        if key == "play_pause":
            self._toggle_playback_pause()
        elif key == "left":
            self._seek_playback(-10)
        elif key == "right":
            self._seek_playback(10)
        elif key == "up":
            self.adjust_volume(5)
        elif key == "down":
            self.adjust_volume(-5)
        elif key == "volume_up":
            self.adjust_volume(5)
        elif key == "volume_down":
            self.adjust_volume(-5)
        elif key == "mute":
            self.toggle_mute()
        elif key == "subtitles":
            self.toggle_subtitles()
        elif key == "favorite":
            self.toggle_favorite()
        elif key == "channel_up":
            self._channel_step(1)
        elif key == "channel_down":
            self._channel_step(-1)
        elif key == "last_channel":
            self.last_channel()

    def _playback_top_short(self) -> None:
        if self.overlay != "playback" or not self.playback:
            return
        # Top shows the remote playback control menu.  Inside the menu, Middle/
        # Bottom move, Top selects and Top long returns to playback.
        self.playback["controls_visible"] = True
        self.open_control_menu()

    def _media_action(self, key: str) -> None:
        if key == "start_over":
            self.start_over_playback()
        elif key == "go_live":
            self.go_live_playback()
        elif key == "rewind":
            self._seek_playback(-10)
        elif key == "fast_forward":
            self._seek_playback(10)
        elif key in ("captions", "subtitles"):
            self.toggle_subtitles()
        elif key == "bluetooth_audio":
            self.toggle_bluetooth_audio()
        elif key == "chromecast":
            self.toggle_chromecast()
        elif key == "mute":
            self.toggle_mute()
        elif key == "volume_up":
            self.adjust_volume(5)
        elif key == "volume_down":
            self.adjust_volume(-5)

    def start_over_playback(self) -> None:
        if not self.playback:
            self._notify("NO ACTIVE PLAYBACK")
            return
        if self.playback.get("live") or str(self.playback.get("kind")) == "youtube":
            reason = "LIVE TV CANNOT START OVER" if self.playback.get("live") else "OFFICIAL YOUTUBE PLAYER CONTROLS PLAYBACK"
            self._notify(f"START OVER UNAVAILABLE · {reason}")
            return
        self.playback["position"] = 0.0
        self.playback["paused"] = False
        if self.playback.get("ondemand_key"):
            self.playback["seek_request"] = 0.0
        self._notify("START OVER · FROM THE BEGINNING")

    def go_live_playback(self) -> None:
        if not self.playback:
            self._notify("NO ACTIVE PLAYBACK")
            return
        self.playback["live"] = True
        self.playback["position"] = 0.0
        self.playback["paused"] = False
        self._notify("GO LIVE")

    def toggle_bluetooth_audio(self) -> None:
        self.bluetooth_audio = not bool(self.bluetooth_audio)
        self._notify("BLUETOOTH AUDIO ON" if self.bluetooth_audio else "BLUETOOTH AUDIO OFF")

    def toggle_chromecast(self) -> None:
        if self.overlay != "cast":
            self.open_cast_dialog()
        else:
            self.close_cast_dialog()

    # ---------------------------------------------------------------- Chromecast
    def cast_dialog_rows(self) -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        for device in self.cast_devices:
            device_id = str(device.get("device_id") or device.get("uuid") or device.get("id") or device.get("address") or "")
            if not device_id:
                continue
            name = str(device.get("name") or "Chromecast")
            address = str(device.get("address") or "")
            if device.get("casting"):
                availability = "CASTING"
            elif device.get("connected"):
                availability = "CONNECTED"
            elif device.get("available") is False:
                availability = "OFFLINE"
            else:
                availability = "AVAILABLE"
            parts = [availability]
            if device.get("preferred"):
                parts.append("PREFERRED")
            if device.get("manual"):
                parts.append("MANUAL IP")
            if address:
                parts.append(address)
            rows.append({
                "id": f"device:{device_id}", "kind": "device", "label": name,
                "detail": " · ".join(parts), "device_id": device_id, "device": device,
                "action": "",
            })
        session = self.cast_session or {}
        if session.get("active"):
            paused = bool(session.get("paused") or (self.playback.get("cast_active") and self.playback.get("paused")))
            vol = int(session.get("volume", 70) or 0)
            muted = bool(session.get("muted"))
            rows.extend([
                {"id": "action:pause", "kind": "action", "label": "RESUME" if paused else "PAUSE",
                 "detail": "Resume receiver playback" if paused else "Pause receiver playback", "action": "resume" if paused else "pause"},
                {"id": "action:volume_up", "kind": "action", "label": "VOLUME +10",
                 "detail": f"Receiver volume {vol}%", "action": "volume_up"},
                {"id": "action:volume_down", "kind": "action", "label": "VOLUME -10",
                 "detail": f"Receiver volume {vol}%", "action": "volume_down"},
                {"id": "action:mute", "kind": "action", "label": "UNMUTE" if muted else "MUTE",
                 "detail": "Receiver audio", "action": "mute"},
                {"id": "action:kali", "kind": "action", "label": "RETURN PLAYBACK TO KALI",
                 "detail": "Stop receiver and resume locally", "action": "return_to_kali"},
                {"id": "action:stop", "kind": "action", "label": "STOP CASTING",
                 "detail": "Stop receiver and end cast playback", "action": "stop"},
            ])
        discovering = self._chromecast_service is not None and self._chromecast_service.discovery_active()
        rows.extend([
            {"id": "action:discover", "kind": "action", "label": "SEARCH FOR DEVICES",
             "detail": "Searching the trusted LAN..." if discovering else "Async Chromecast discovery", "action": "discover"},
            {"id": "action:manual", "kind": "action", "label": "ADD DEVICE BY IP",
             "detail": "Manual Chromecast IP address", "action": "manual"},
            {"id": "action:back", "kind": "action", "label": "BACK",
             "detail": "Close Cast devices", "action": "back"},
        ])
        return rows

    def cast_dialog_status(self) -> str:
        service = self._chromecast_service
        parts: List[str] = []
        if service is not None:
            parts.append(str(getattr(service, "discovery_state", "idle")).upper())
        else:
            parts.append("IDLE")
        if self.cast_session.get("active"):
            parts.append(str(self.cast_session.get("status") or "CASTING"))
        elif self.cast_session.get("state") == "connected":
            parts.append("CONNECTED")
        else:
            parts.append("NOT CONNECTED")
        parts.append(f"{len([d for d in self.cast_devices if d.get('available', True) is not False])} FOUND")
        return " · ".join(parts)

    def refresh_cast_devices(self) -> None:
        service = self._chromecast_service
        if service is None:
            return
        try:
            self.cast_devices = list(service.devices())
        except Exception:
            self.cast_devices = []
        rows = self.cast_dialog_rows()
        target = self._cast_selected_id
        if not target:
            target = str(self.cast_session.get("device_id") or "")
        if not target:
            pref = next((str(d.get("device_id") or d.get("uuid") or d.get("id") or "") for d in self.cast_devices if d.get("preferred")), "")
            target = pref
        index = 0
        for i, row in enumerate(rows):
            if row.get("device_id") == target or row.get("id") == target:
                index = i
                break
        self.cast_device_index = _clamp(index, 0, max(0, len(rows) - 1))
        if rows and self.cast_device_index < len(rows):
            row = rows[self.cast_device_index]
            self._cast_selected_id = str(row.get("device_id") or row.get("id") or "")

    def open_cast_dialog(self, request: Any = None) -> None:
        if self.overlay == "cast":
            return
        pending = request
        error = ""
        if pending is None and self.overlay == "guide":
            pending, error = self._cast_request_for_selected_guide()
        elif pending is None:
            pending, error = self._cast_request_for_context()
        self._cast_pending_request = pending
        self._cast_pending_error = error
        self.cast_dialog_return_overlay = self.overlay if self.overlay in ("playback", "guide", "detail") else None
        self.overlay = "cast"
        self.focus_region = "cast"
        service = self.chromecast
        self.refresh_cast_devices()
        try:
            state = str(service.discovery_state or "idle")
        except Exception:
            state = "idle"
        if state in ("idle", "error") and not self.cast_devices:
            try:
                service.start_discovery(4.0)
            except Exception:
                pass
        self.refresh_cast_devices()
        if not self.cast_devices and not self.cast_active:
            self.chromecast_status = "NO VERIFIED DEVICE · SEARCH OR ADD BY IP"
        self._notify("CAST · CHOOSE A DEVICE OR ADD ONE BY IP")

    def close_cast_dialog(self) -> None:
        if self.overlay != "cast":
            return
        self._cast_pending_request = None
        self._cast_pending_error = ""
        return_to = self.cast_dialog_return_overlay
        self.cast_dialog_return_overlay = None
        if return_to == "playback" and self.playback:
            self.overlay = "playback"
            self.focus_region = "playback"
        elif return_to == "guide":
            self.overlay = "guide"
            self.focus_region = "content"
        elif return_to == "detail" and self.detail:
            self.overlay = "detail"
            self.focus_region = "detail"
        else:
            self.overlay = None
            self._sync_section_focus()
        self._notify("CAST DEVICES CLOSED")

    def _key_cast(self, key: str) -> None:
        rows = self.cast_dialog_rows()
        if key in ("up", "down", "left", "right"):
            if not rows:
                return
            if key in ("up", "left"):
                delta = -1
            else:
                delta = 1
            self.cast_device_index = _clamp(self.cast_device_index + delta, 0, len(rows) - 1)
            row = rows[self.cast_device_index]
            self._cast_selected_id = str(row.get("device_id") or row.get("id") or "")
            return
        if key in ("select", "enter"):
            self._activate_cast_row()
            return
        if key in ("back", "escape", "home"):
            self.close_cast_dialog()
            return
        if key == "play_pause" and self.cast_session.get("active"):
            self._cast_action("resume" if self.cast_session.get("paused") else "pause")

    def _activate_cast_row(self) -> None:
        rows = self.cast_dialog_rows()
        if not rows:
            return
        index = _clamp(self.cast_device_index, 0, len(rows) - 1)
        row = rows[index]
        if row.get("kind") == "device":
            self._cast_selected_id = str(row.get("device_id") or "")
            request = self._cast_pending_request
            error = self._cast_pending_error
            if request is None and not error:
                request, error = self._cast_request_for_context()
            self.start_cast_to(str(row.get("device_id") or ""), request)
            if request is None and error:
                self._notify(error[:140])
            return
        self._cast_action(str(row.get("action") or ""))

    def _cast_action(self, action: str) -> None:
        if action == "back":
            self.close_cast_dialog()
            return
        if action == "discover":
            service = self.chromecast
            try:
                service.start_discovery(5.0)
            except Exception:
                self._notify("CAST DISCOVERY UNAVAILABLE")
                return
            self.refresh_cast_devices()
            self._notify("CAST · SEARCHING FOR DEVICES")
            return
        if action == "manual":
            self.open_keyboard("cast_manual")
            return
        if action in ("pause", "resume"):
            service = self._chromecast_service
            if service is None or not self.cast_session.get("active"):
                self._notify("NO ACTIVE CAST SESSION")
                return
            result = service.pause() if action == "pause" else service.resume()
            if _result_get(result, "ok", False):
                self._apply_cast_session(service.snapshot())
                if self.playback.get("cast_active"):
                    self.playback["paused"] = action == "pause"
                    self.playback["state"] = "PAUSED" if action == "pause" else "CASTING"
                self._notify("CAST PAUSED" if action == "pause" else "CAST RESUMED")
            else:
                self._notify(str(_result_get(result, "reason", "") or _result_get(result, "message", "CAST CONTROL FAILED"))[:140])
            return
        if action in ("volume_up", "volume_down", "mute"):
            service = self._chromecast_service
            if service is None or not self.cast_session.get("active"):
                self._notify("NO ACTIVE CAST SESSION")
                return
            if action == "mute":
                new_muted = not bool(self.cast_session.get("muted"))
                result = service.set_muted(new_muted)
                label = "CAST MUTED" if new_muted else "CAST UNMUTED"
            else:
                delta = 10 if action == "volume_up" else -10
                new_volume = _clamp(int(self.cast_session.get("volume", 70) or 0) + delta, 0, 100)
                result = service.set_volume(new_volume)
                label = f"CAST VOLUME {new_volume}%"
            if _result_get(result, "ok", False):
                self._apply_cast_session(service.snapshot())
                self._notify(label)
            else:
                self._notify(str(_result_get(result, "reason", "") or _result_get(result, "message", "CAST CONTROL FAILED"))[:140])
            return
        if action == "stop":
            self.stop_cast()
            return
        if action == "return_to_kali":
            self.return_playback_to_kali()

    def add_manual_cast_device(self, address: str) -> bool:
        try:
            device = self.chromecast.add_manual(address)
        except Exception as exc:
            self._notify(str(exc).upper()[:140] or "INVALID CHROMECAST IP ADDRESS")
            return False
        if device is None:
            self._notify("INVALID CHROMECAST IP ADDRESS")
            return False
        self.refresh_cast_devices()
        device_id = str(device.get("device_id") or device.get("uuid") or device.get("id") or device.get("address") or "")
        self._cast_selected_id = f"device:{device_id}" if device_id else self._cast_selected_id
        rows = self.cast_dialog_rows()
        for i, row in enumerate(rows):
            if row.get("device_id") == device_id:
                self.cast_device_index = i
                break
        self._notify(f"MANUAL CAST DEVICE ADDED · {address}")
        return True

    def _bounded_cast_materialize(self, movie: Any) -> str:
        service = self._cinema
        if service is None:
            raise ValueError("PERSONAL LIBRARY UNAVAILABLE")
        materialize = getattr(service, "materialize_movie", None)
        if not callable(materialize):
            raise ValueError("PERSONAL LIBRARY UNAVAILABLE")
        result: Dict[str, Any] = {}
        done = threading.Event()

        def worker() -> None:
            try:
                result["path"] = materialize(movie)
            except Exception as exc:  # pragma: no cover - defensive boundary
                result["error"] = str(exc) or "MATERIALIZE FAILED"
            finally:
                done.set()

        thread = threading.Thread(target=worker, name="cast-library-materialize", daemon=True)
        thread.start()
        try:
            timeout = float(self.env.get("CATFLIX_CAST_LIBRARY_TIMEOUT", "8") or "8")
        except ValueError:
            timeout = 8.0
        if not done.wait(timeout):
            stop = getattr(service, "stop_active_transfers", None)
            if callable(stop):
                try:
                    stop()
                except Exception:
                    pass
            raise ValueError("READ-ONLY LIBRARY DID NOT RESPOND")
        if result.get("error"):
            raise ValueError(str(result["error"]).upper()[:140])
        path = str(result.get("path") or "")
        if not path or not os.path.isfile(path):
            raise ValueError("AUTHORIZED MEDIA FILE UNAVAILABLE")
        return path

    def _materialize_cast_media(self, movie: Any) -> str:
        source = str(getattr(movie, "source", "") or "")
        raw_path = str(getattr(movie, "path", "") or "")
        if source == "local":
            if raw_path and os.path.isfile(raw_path):
                return raw_path
            raise ValueError("MEDIA FILE UNAVAILABLE")
        if source == "synthetic":
            raise ValueError("SYNTHETIC TEST MEDIA CANNOT CAST")
        if source == "ssh":
            service = self._cinema
            library = getattr(service, "library", None) if service is not None else None
            validator = getattr(library, "validate_remote_path", None)
            if callable(validator):
                try:
                    validator(raw_path)
                except Exception:
                    raise ValueError("REMOTE MEDIA PATH IS NOT AUTHORIZED")
            return self._bounded_cast_materialize(movie)
        raise ValueError("MEDIA SOURCE NOT AUTHORIZED FOR CAST")

    def _cast_artwork(self, poster: str, backdrop: str = "") -> Tuple[str, str]:
        remote = ""
        local = ""
        for candidate in (backdrop, poster):
            text = str(candidate or "").strip()
            if not text:
                continue
            if text.lower().startswith(("http://", "https://")):
                if not remote:
                    remote = text
            elif os.path.isfile(text):
                if not local:
                    local = text
        return remote, local

    def _build_cast_request_for_item(self, item: UIItem, *, position: Optional[float] = None) -> Any:
        from chromecast_cast import CastMediaRequest

        raw = item.extra.get("raw") if isinstance(item.extra, Mapping) else None
        if item.kind == "channel" and isinstance(raw, Mapping):
            return self._build_cast_request_for_channel(raw)
        if raw is None:
            raise ValueError("THIS ITEM HAS NO AUTHORIZED CAST MEDIA")
        source = str(getattr(raw, "source", "") or "")
        if source not in ("ssh", "local"):
            raise ValueError("ONLY AUTHORIZED R510 AND LOCAL MEDIA CAN CAST")
        path = self._materialize_cast_media(raw)
        od = self.ondemand
        info = od.info(raw) if od is not None else {}
        movie_id = str(getattr(raw, "movie_id", "") or item.id.split(":", 1)[-1])
        duration = float(getattr(raw, "effective_duration", getattr(raw, "duration", 0.0)) or 0.0)
        resume = float(od.resume_position(raw)) if od is not None else 0.0
        start_position = resume if position is None else max(0.0, float(position))
        artwork, artwork_path = self._cast_artwork(str(info.get("poster") or item.extra.get("poster") or ""), str(info.get("backdrop") or item.extra.get("backdrop") or ""))
        description = str(item.description or info.get("overview") or "").strip()
        return CastMediaRequest(
            title=item.title, description=description, artwork=artwork, artwork_path=artwork_path,
            path=path, position=start_position, duration=duration, movie_id=movie_id,
            kind=item.kind, profile_key=f"ondemand:{movie_id}",
        )

    def _build_cast_request_for_channel(self, raw: Mapping[str, Any]) -> Any:
        from chromecast_cast import CastMediaRequest

        key = str(raw.get("key") or self.tuned_channel or "")
        number = str(raw.get("number") or "0")
        name = str(raw.get("name") or key)
        import channels

        if key in channels.CINEMA_KEYS or str(raw.get("category") or "") == "cinema":
            service = self._cinema
            if service is None:
                raise ValueError("CINEMA LIBRARY UNAVAILABLE")
            now_ts = time.time()
            slot = service.slot_at(now_ts, key)
            if slot is None:
                status_fn = getattr(service, "virtual_channel_status", None)
                status = str(status_fn(key, now_ts) or "") if callable(status_fn) else ""
                raise ValueError((status or "NO SCHEDULED PROGRAM").upper()[:140])
            movie = getattr(slot, "movie", None)
            if movie is None:
                raise ValueError("NO SCHEDULED PROGRAM")
            if getattr(slot, "in_intermission", False):
                raise ValueError("CURRENT PROGRAM IS IN INTERMISSION · CAST NOT AVAILABLE")
            path = self._materialize_cast_media(movie)
            od = self.ondemand
            info = od.info(movie) if od is not None else {}
            movie_id = str(getattr(movie, "movie_id", "") or "")
            title = str(info.get("title") or clean_title(getattr(movie, "title", "")) or name)
            description = str(info.get("overview") or raw.get("tagline") or "").strip()
            artwork, artwork_path = self._cast_artwork(str(info.get("poster") or ""), str(info.get("backdrop") or ""))
            duration = float(getattr(movie, "effective_duration", getattr(movie, "duration", 0.0)) or 0.0)
            return CastMediaRequest(
                title=title, description=description, artwork=artwork, artwork_path=artwork_path,
                path=path, position=max(0.0, float(getattr(slot, "offset", 0.0) or 0.0)),
                duration=duration, movie_id=movie_id, kind="channel",
                profile_key=f"cinema:{key}:{movie_id}", channel_key=key,
            )
        from live_sources import resolve_channel_sources

        resolution = resolve_channel_sources(key)
        sources = list(getattr(resolution, "sources", []) or [])
        if not sources:
            status = str(getattr(resolution, "status", "") or "").strip()
            if not status:
                status = "THIS CHANNEL HAS NO CAST-COMPATIBLE LIVE STREAM"
            raise ValueError(status.upper()[:140])
        chosen = None
        for source in sources:
            url = str(getattr(source, "url", "") or "")
            headers = tuple(getattr(source, "headers", ()) or ())
            if url.lower().startswith(("http://", "https://")) and not headers and not getattr(source, "synthetic", False):
                chosen = source
                break
        if chosen is None:
            raise ValueError("LIVE SOURCE REQUIRES CUSTOM HEADERS · CAST NOT SUPPORTED")
        url = str(getattr(chosen, "url", "") or "")
        lower = url.lower().split("?", 1)[0]
        if lower.endswith(".m3u8"):
            content_type = "application/vnd.apple.mpegurl"
        elif lower.endswith(".mpd"):
            content_type = "application/dash+xml"
        elif lower.endswith(".webm"):
            content_type = "video/webm"
        else:
            content_type = "video/mp4"
        program_title, program_desc = self._channel_program(dict(raw))
        fallback = str(raw.get("tagline") or "").strip()
        title = name if not program_title or program_title == "Program information unavailable" else f"{name} · {program_title}"
        return CastMediaRequest(
            title=title, description=str(program_desc or fallback), artwork="backdrop",
            url=url, content_type=content_type, live=True, kind="channel",
            profile_key=f"channel:{key}", channel_key=key,
        )

    def _cast_request_for_selected_guide(self) -> Tuple[Optional[Any], str]:
        try:
            rows = self.guide_rows()
            if not rows:
                return None, "NO CHANNEL SELECTED"
            item = rows[_wrap_index(self.guide_index, len(rows))]
            raw = item.extra.get("raw") if isinstance(item.extra, Mapping) else None
            raw_map = dict(raw) if isinstance(raw, Mapping) else {}
            raw_map.setdefault("key", str(item.extra.get("key") or ""))
            raw_map.setdefault("name", item.title)
            if not raw_map.get("key"):
                return None, "NO CHANNEL SELECTED"
            return self._build_cast_request_for_channel(raw_map), ""
        except ValueError as exc:
            return None, str(exc)
        except Exception:
            return None, "CAST NOT AVAILABLE FOR THIS CHANNEL"

    def _cast_request_for_context(self) -> Tuple[Optional[Any], str]:
        _replace_request = replace

        try:
            pb = self.playback or {}
            if pb:
                channel_key = str(pb.get("channel_key") or "")
                if channel_key:
                    raw = self._channel_by_key.get(channel_key)
                    if raw is not None:
                        return self._build_cast_request_for_channel(raw), ""
                movie_id = str(pb.get("movie_id") or "")
                raw = self.ondemand.find(movie_id) if self.ondemand is not None and movie_id else None
                if raw is not None:
                    item = self._media_ui_item(raw)
                    position = float(pb.get("position") or 0.0)
                    return self._build_cast_request_for_item(item, position=position), ""
                if self._cast_active_request is not None and self.cast_active:
                    pos = float(self.cast_session.get("position") or 0.0)
                    return _replace_request(self._cast_active_request, position=pos), ""
            if self.overlay == "detail" and self.detail:
                return self._build_cast_request_for_item(self.detail), ""
            if self.overlay == "cast" and self._cast_active_request is not None and self.cast_active:
                pos = float(self.cast_session.get("position") or 0.0)
                return _replace_request(self._cast_active_request, position=pos), ""
            items = self.items_for_section()
            try:
                index = int(self.focus_index(self.section))
            except Exception:
                index = 0
            if items:
                item = items[_clamp(index, 0, len(items) - 1)]
                if item.kind == "channel" or item.kind in ("movie", "episode"):
                    return self._build_cast_request_for_item(item), ""
            return None, "NO CASTABLE ITEM SELECTED"
        except ValueError as exc:
            return None, str(exc)
        except Exception:
            return None, "CAST NOT AVAILABLE FOR THIS ITEM"

    def start_cast_to(self, device_id: str, request: Any = None) -> Any:
        from chromecast_cast import CastMediaRequest  # noqa: F401 - type availability

        service = self.chromecast
        if not device_id:
            self._notify("CAST · NO DEVICE SELECTED")
            return None
        if request is None:
            request, error = self._cast_request_for_context()
            if request is None:
                result = service.connect(device_id)
                self._apply_cast_session(service.snapshot())
                if _result_get(result, "ok", False):
                    device = _result_get(result, "device", {})
                    name = str(device.get("name", "Chromecast")) if isinstance(device, Mapping) else str(self.cast_session.get("device_name") or "Chromecast")
                    self._notify(f"CAST READY · {name.upper()}" if not error else f"CAST READY · {error}"[:140])
                    self.refresh_cast_devices()
                else:
                    message = str(_result_get(result, "reason", "") or error or "CAST CONNECTION FAILED")
                    self._notify(message[:140])
                    self.refresh_cast_devices()
                return result
        result = service.cast_to(device_id, request)
        self._cast_selected_id = f"device:{device_id}"
        self._apply_cast_session(service.snapshot())
        if not _result_get(result, "ok", False):
            message = str(_result_get(result, "reason", "") or "CAST UNAVAILABLE FOR THIS MEDIA")
            self._notify(f"CAST UNAVAILABLE · {message}"[:140])
            self.refresh_cast_devices()
            return result
        session = service.snapshot()
        self._cast_active_request = request
        self._cast_pending_request = None
        self._cast_pending_error = ""
        self._cast_finished_key = ""
        self._cast_last_state = "casting"
        self._cast_last_save = self.clock()
        device_name = str(session.get("device_name") or "Chromecast")
        mode = str(_result_get(result, "mode", "direct") or "direct")
        if request.channel_key:
            raw = self._channel_by_key.get(str(request.channel_key))
            if raw is not None:
                if str(raw.get("category") or "") == "cinema":
                    self.previous_channel = self.tuned_channel
                self.tuned_channel = str(request.channel_key)
        self.playback = {
            "kind": request.kind or ("channel" if request.channel_key else "movie"),
            "item_id": f"cast:{request.movie_id or request.channel_key or request.title}",
            "movie_id": request.movie_id,
            "ondemand_key": f"ondemand:{request.movie_id}" if request.movie_id and not request.channel_key else "",
            "channel_key": request.channel_key,
            "title": request.title,
            "subtitle": f"CHROMECAST · {device_name.upper()}",
            "meta": f"{mode.upper()} · {device_name.upper()}",
            "description": request.description,
            "badge": "LIVE TV" if request.live else "CHROMECAST",
            "artwork": request.artwork or "backdrop",
            "url": "",
            "embed_url": "",
            "live": bool(request.live),
            "duration": float(session.get("duration") or request.duration or 0.0),
            "position": float(session.get("position") or request.position or 0.0),
            "volume": int(session.get("volume", 70) or 70),
            "muted": bool(session.get("muted")),
            "subtitles": False,
            "paused": bool(session.get("paused")),
            "controls_visible": False,
            "seek_request": None,
            "state": "CASTING",
            "note": f"CASTING TO {device_name.upper()} · {mode.upper()} · ESC BROWSES WHILE CASTING",
            "cast_active": True,
            "cast_device": device_name,
            "cast_device_id": device_id,
            "cast_mode": mode,
            "cast_profile_key": request.profile_key,
            "cast_artwork_path": request.artwork_path,
            "cast_endpoint": str(session.get("url") or ""),
        }
        self.overlay = "playback"
        self.focus_region = "playback"
        self.playback_control_index = 0
        self.cast_dialog_return_overlay = None
        self.refresh_cast_devices()
        self._notify(f"CASTING TO {device_name.upper()} · {mode.upper()}"[:140])
        return result

    def stop_cast(self) -> None:
        self._save_cast_progress(finished=False)
        service = self._chromecast_service
        if service is not None:
            try:
                service.stop(disconnect=True)
            except Exception:
                pass
            self._apply_cast_session(service.snapshot())
        self._cast_active_request = None
        self._cast_finished_key = ""
        self._cast_last_state = "stopped"
        self.chromecast_enabled = False
        self.chromecast_status = "CAST STOPPED"
        self.cast_session = {}
        self.playback = {}
        if self.overlay == "cast":
            self.close_cast_dialog()
        elif self.detail and self.overlay == "playback":
            self.overlay = "detail"
            self.focus_region = "detail"
        else:
            if self.overlay == "playback":
                self.overlay = None
            self._sync_section_focus()
        self.refresh_cast_devices()
        self._notify("CAST STOPPED")

    def return_playback_to_kali(self) -> None:
        self._save_cast_progress(finished=False)
        service = self._chromecast_service
        session = self.cast_session or {}
        position = max(float(session.get("position") or 0.0), float(self.playback.get("position") or 0.0))
        request = self._cast_active_request
        if service is not None:
            try:
                service.stop(disconnect=True)
            except Exception:
                pass
            self._apply_cast_session(service.snapshot())
        self._cast_active_request = None
        self._cast_finished_key = ""
        self._cast_last_state = "stopped"
        self.chromecast_enabled = False
        self.chromecast_status = "RETURNED TO KALI"
        self.cast_session = {}
        returned = False
        if request is not None:
            if request.channel_key and not request.movie_id:
                raw = self._channel_by_key.get(str(request.channel_key))
                if raw is not None:
                    self._open_channel_playback(self._channel_item(raw))
                    returned = True
            else:
                movie_id = str(request.movie_id or "")
                raw = self.ondemand.find(movie_id) if self.ondemand is not None and movie_id else None
                if raw is not None:
                    item = self._media_ui_item(raw)
                    self._open_playback_item(item)
                    if self.playback:
                        self.playback["position"] = position
                        if not self.playback.get("live"):
                            self.playback["seek_request"] = position
                        self.playback["state"] = "RESUMING ON KALI"
                        self.playback["note"] = f"RETURNED TO KALI · RESUMING AT {format_clock(position)}"
                    returned = True
        if not returned:
            self.playback = {}
            if self.overlay == "cast":
                self.close_cast_dialog()
            elif self.overlay == "playback":
                self.overlay = None
                self._sync_section_focus()
        elif self.overlay == "cast":
            self.close_cast_dialog()
        self.refresh_cast_devices()
        self._notify(f"RETURNED TO KALI · RESUMED AT {format_clock(position)}"[:140])

    def _save_cast_progress(self, *, finished: bool = False) -> None:
        od = self.ondemand
        if od is None:
            return
        session = self.cast_session or {}
        pb = self.playback or {}
        movie_id = str(session.get("movie_id") or pb.get("movie_id") or "")
        if not movie_id:
            return
        raw = od.find(movie_id)
        if raw is None:
            return
        position = max(float(session.get("position") or 0.0), float(pb.get("position") or 0.0))
        duration = float(session.get("duration") or pb.get("duration") or getattr(raw, "effective_duration", 0.0) or 0.0)
        if duration > 0:
            position = min(position, duration)
        try:
            od.record_progress(raw, max(0.0, position), duration or None, finished=finished)
        except Exception:
            pass
        self._cast_last_save = self.clock()

    def _finish_cast_playback(self, session: Mapping[str, Any]) -> None:
        self._save_cast_progress(finished=True)
        od = self.ondemand
        movie_id = str(session.get("movie_id") or self.playback.get("movie_id") or "")
        raw = od.find(movie_id) if od is not None and movie_id else None
        next_raw = od.next_episode(raw) if od is not None and raw is not None else None
        if next_raw is not None:
            try:
                item = self._media_ui_item(next_raw)
                request = self._build_cast_request_for_item(item, position=0.0)
                device_id = str(session.get("device_id") or self.cast_session.get("device_id") or "")
                if device_id and request is not None:
                    result = self.start_cast_to(device_id, request)
                    if _result_get(result, "ok", False):
                        self._notify(f"NEXT EPISODE · {item.title.upper()}"[:140])
                        return
            except Exception:
                pass
        service = self._chromecast_service
        if service is not None:
            try:
                service.stop(disconnect=True)
            except Exception:
                pass
            self._apply_cast_session(service.snapshot())
        self._cast_active_request = None
        self._cast_finished_key = ""
        self._cast_last_state = "finished"
        self.chromecast_enabled = False
        self.chromecast_status = "CAST FINISHED"
        self.cast_session = {}
        self.playback = {}
        if self.detail:
            self.overlay = "detail"
            self.focus_region = "detail"
        else:
            self.overlay = None
            self._sync_section_focus()
        self.refresh_cast_devices()
        self._notify("CAST PLAYBACK FINISHED")

    def _apply_cast_session(self, session: Mapping[str, Any]) -> None:
        session = dict(session or {})
        self.cast_session = session
        state = str(session.get("state") or "idle")
        status = str(session.get("status") or "")
        if session.get("active"):
            self.chromecast_enabled = True
            self.chromecast_status = status or "CASTING"
            pb = self.playback
            if pb and pb.get("cast_active"):
                pb["position"] = float(session.get("position") or pb.get("position") or 0.0)
                pb["duration"] = float(session.get("duration") or pb.get("duration") or 0.0)
                pb["paused"] = bool(session.get("paused"))
                pb["volume"] = int(session.get("volume", pb.get("volume", 70)) or 0)
                pb["muted"] = bool(session.get("muted"))
                pb["state"] = status.upper() if status else "CASTING"
                if state == "reconnecting":
                    pb["note"] = "CHROMECAST DISCONNECTED · RECONNECTING..."
                elif state == "casting":
                    mode = str(pb.get("cast_mode") or "direct").upper()
                    device_name = str(pb.get("cast_device") or session.get("device_name") or "CHROMECAST").upper()
                    pb["note"] = f"CASTING TO {device_name} · {mode} · ESC BROWSES WHILE CASTING"
            if session.get("movie_id") and not session.get("live"):
                if self.clock() - self._cast_last_save >= 5.0:
                    self._save_cast_progress(finished=False)
            finished = bool(session.get("finished"))
            if not finished and not session.get("live") and not session.get("paused"):
                duration = float(session.get("duration") or 0.0)
                position = float(session.get("position") or 0.0)
                if duration > 0 and position >= max(0.0, duration - 1.0) and state in ("casting", "paused"):
                    finished = True
                    session["finished"] = True
                    self.cast_session = session
            if finished and state == "finished" or finished:
                key = str(session.get("profile_key") or session.get("movie_id") or "")
                if key and key != self._cast_finished_key:
                    self._cast_finished_key = key
                    self._finish_cast_playback(session)
                    self._cast_last_state = state
                    return
            if state != self._cast_last_state:
                if state == "reconnecting":
                    self._notify("CHROMECAST · RECONNECTING")
                elif state == "disconnected":
                    self._notify("CHROMECAST · DISCONNECTED")
                elif state == "casting" and self._cast_last_state == "reconnecting":
                    self._notify("CHROMECAST · RECONNECTED")
                self._cast_last_state = state
        else:
            if state in ("stopped", "idle", "disconnected", "error", "unsupported") and self._cast_last_state in ("casting", "paused", "reconnecting"):
                self.chromecast_enabled = False
                self.chromecast_status = status or "NOT CONNECTED"
                if self.playback.get("cast_active"):
                    self.playback["state"] = (status or state).upper()
                    if state == "disconnected":
                        self.playback["note"] = "CHROMECAST DISCONNECTED · OPEN CAST TO RECONNECT"
                if state != self._cast_last_state:
                    self._notify((f"CHROMECAST · {status}" if status else "CHROMECAST · NOT CONNECTED")[:140])
            self._cast_last_state = state

    def close_chromecast(self) -> None:
        """Save cast progress and release owned server, FFmpeg and receiver workers."""
        if self.cast_session.get("active"):
            self._save_cast_progress(finished=False)
        service = self._chromecast_service
        if service is not None:
            try:
                service.close()
            except Exception:
                pass
        self._chromecast_service = None
        self._cast_active_request = None
        self._cast_pending_request = None
        self.cast_session = {}
        self.chromecast_enabled = False

    def poll_cast(self, force: bool = False) -> Dict[str, Any]:
        service = self._chromecast_service
        if service is None:
            return self.cast_session
        now = time.monotonic()
        if not force and self._cast_last_poll and now - self._cast_last_poll < 0.8:
            return self.cast_session
        self._cast_last_poll = now
        try:
            if self.overlay == "cast" or getattr(service, "discovery_active", lambda: False)():
                self.refresh_cast_devices()
            active = bool(self.cast_session.get("active")) or bool(getattr(service, "snapshot", lambda: {})().get("active"))
            session = service.refresh_status() if active else service.snapshot()
        except Exception:
            return self.cast_session
        self._apply_cast_session(session)
        if self.overlay == "cast":
            self.refresh_cast_devices()
        return self.cast_session

    def _toggle_playback_pause(self) -> None:
        if not self.playback:
            self._notify("NO ACTIVE PLAYBACK")
            return
        if self.playback.get("cast_active"):
            service = self._chromecast_service
            if service is None or not self.cast_session.get("active"):
                self._notify("NO ACTIVE CAST SESSION")
                return
            want_pause = not bool(self.playback.get("paused", False))
            result = service.pause() if want_pause else service.resume()
            if _result_get(result, "ok", False):
                self._apply_cast_session(service.snapshot())
                self.playback["paused"] = want_pause
                self.playback["state"] = "PAUSED" if want_pause else "CASTING"
                self._notify("CAST PAUSED" if want_pause else "CAST RESUMED")
            else:
                self._notify(str(_result_get(result, "reason", "CAST CONTROL FAILED"))[:140])
            return
        self.playback["paused"] = not bool(self.playback.get("paused", False))
        if self.playback.get("paused"):
            self.playback["state"] = "PAUSED · INTEGRATED OVERLAY"
            self._notify("PLAYBACK PAUSED")
        else:
            kind = self.playback.get("kind")
            if kind == "channel":
                self.playback["state"] = "CHANNEL ENGINE ACTIVE"
            elif kind == "youtube":
                self.playback["state"] = "SAMPLE ITEM · FICTIONAL DATA · NO PLAYBACK" if self.playback.get("fixture") else "OFFICIAL YOUTUBE EMBED READY · PHASE 5"
            elif self.playback.get("ondemand_key"):
                self.playback["state"] = "PLAYING"
            else:
                self.playback["state"] = "PLAYBACK SURFACE READY · PROTOTYPE"
            self._notify("PLAYBACK RESUMED")

    def _seek_playback(self, delta: float) -> None:
        if not self.playback:
            self._notify("NO ACTIVE PLAYBACK")
            return
        if self.playback.get("live"):
            self._notify("LIVE PLAYBACK · SEEK NOT AVAILABLE")
            return
        if str(self.playback.get("kind")) == "youtube":
            self._notify("SEEK UNAVAILABLE · OFFICIAL YOUTUBE PLAYER CONTROLS PLAYBACK")
            return
        duration = float(self.playback.get("duration") or 0.0)
        position = float(self.playback.get("position") or 0.0) + delta
        self.seek_playback_to(position)

    def seek_playback_to(self, target: float) -> None:
        """Seek to an absolute position (interactive seek bar and tests)."""
        if not self.playback:
            self._notify("NO ACTIVE PLAYBACK")
            return
        if self.playback.get("live"):
            self._notify("LIVE PLAYBACK · SEEK NOT AVAILABLE")
            return
        if str(self.playback.get("kind")) == "youtube":
            self._notify("SEEK UNAVAILABLE · OFFICIAL YOUTUBE PLAYER CONTROLS PLAYBACK")
            return
        duration = float(self.playback.get("duration") or 0.0)
        position = float(target)
        if duration > 0:
            position = max(0.0, min(duration, position))
        else:
            position = max(0.0, position)
        if self.playback.get("cast_active"):
            service = self._chromecast_service
            if service is None or not self.cast_session.get("active"):
                self._notify("NO ACTIVE CAST SESSION")
                return
            result = service.seek(position)
            if _result_get(result, "ok", False):
                self._apply_cast_session(service.snapshot())
                self.playback["position"] = float(self.cast_session.get("position") or position)
                self._notify(f"CAST SEEK {format_clock(position)}" + (f" / {format_clock(duration)}" if duration else ""))
            else:
                self._notify(str(_result_get(result, "reason", "CAST SEEK FAILED"))[:140])
            return
        self.playback["position"] = position
        if self.playback.get("ondemand_key"):
            self.playback["seek_request"] = position
        self._notify(f"SEEK {format_clock(position)}" + (f" / {format_clock(duration)}" if duration else ""))

    def adjust_volume(self, delta: int) -> None:
        fallback = int(getattr(self, "_prototype_volume", 70))
        current = int(self.playback.get("volume", fallback)) if self.playback else fallback
        current = _clamp(current + int(delta), 0, 100)
        self._prototype_volume = current
        if self.playback.get("cast_active") and self._chromecast_service is not None and self.cast_session.get("active"):
            result = self._chromecast_service.set_volume(current)
            if _result_get(result, "ok", False):
                self._apply_cast_session(self._chromecast_service.snapshot())
                self._notify(f"CAST VOLUME {current}%")
            else:
                self._notify(str(_result_get(result, "reason", "CAST VOLUME FAILED"))[:140])
            return
        if self.playback:
            self.playback["volume"] = current
            self.playback["muted"] = False
        self._notify(f"VOLUME {current}%")

    def toggle_mute(self) -> None:
        if self.playback and self.playback.get("cast_active") and self._chromecast_service is not None and self.cast_session.get("active"):
            muted = not bool(self.cast_session.get("muted"))
            result = self._chromecast_service.set_muted(muted)
            if _result_get(result, "ok", False):
                self._apply_cast_session(self._chromecast_service.snapshot())
                self._notify("CAST MUTED" if muted else "CAST UNMUTED")
            else:
                self._notify(str(_result_get(result, "reason", "CAST MUTE FAILED"))[:140])
            return
        if self.playback:
            self.playback["muted"] = not bool(self.playback.get("muted", False))
            muted = self.playback["muted"]
        else:
            muted = True
            self.playback["muted"] = True
        self._notify("MUTED" if muted else "SOUND ON")

    def toggle_subtitles(self) -> None:
        if self.playback:
            self.playback["subtitles"] = not bool(self.playback.get("subtitles", False))
            on = self.playback["subtitles"]
        else:
            on = True
        self._notify("SUBTITLES ON" if on else "SUBTITLES OFF")

    def play_pause(self) -> None:
        if self.overlay in ("playback", "control_menu") and self.playback:
            self._toggle_playback_pause()
        elif self.overlay == "control_menu" and not self.playback:
            self._notify("NO ACTIVE PLAYBACK")
        else:
            self.select()

    def toggle_favorite(self) -> None:
        context = self._ondemand_context_item()
        raw = context.extra.get("raw") if context is not None and isinstance(context.extra, Mapping) else None
        if raw is not None and self.ondemand is not None:
            active = bool(self.ondemand.toggle_favorite(raw))
            if active:
                self.favorites.add(context.id)
            else:
                self.favorites.discard(context.id)
            self._notify("ADDED TO FAVORITES" if active else "REMOVED FROM FAVORITES")
            return
        item_id = self.current_id()
        if not item_id:
            self._notify("NOTHING TO FAVORITE")
            return
        if item_id in self.favorites:
            self.favorites.remove(item_id)
            self._notify("REMOVED FROM FAVORITES")
        else:
            self.favorites.add(item_id)
            self._notify("ADDED TO FAVORITES")

    def toggle_bookmark(self) -> None:
        if self.overlay is None and self.section in ("movies", "ondemand"):
            self.cycle_ondemand_filter(1)
            return
        if self.overlay != "playback" and self.section == "youtube":
            items = self.youtube_items()
            if items:
                item = items[self.focus_index()]
                if item.kind == "youtube" and not item.extra.get("fixture"):
                    raw = item.extra.get("raw")
                    if raw is not None and self.youtube is not None and self.allow_service_writes:
                        try:
                            added = bool(self.youtube.toggle_bookmark(raw))
                            self._notify("BOOKMARK ADDED" if added else "BOOKMARK REMOVED")
                            self._load_youtube_tab()
                            return
                        except Exception as exc:
                            self._notify(f"BOOKMARK FAILED: {type(exc).__name__}")
                            return
                self.toggle_favorite()
                return
        self._notify("BOOKMARKS ARE AVAILABLE IN YOUTUBE")

    def refresh_youtube(self) -> None:
        if self.section == "youtube" or self.overlay == "playback" and self.playback.get("kind") == "youtube":
            self._load_youtube_tab()
            self._notify("YOUTUBE REFRESHED")
            return
        self._notify("REFRESH IS AVAILABLE IN YOUTUBE")

    # ---------------------------------------------------------------- channel tuning
    def _channel_step(self, delta: int) -> None:
        items = self._channels
        if not items:
            return
        keys = [str(item.get("key") or "") for item in items]
        current = self.tuned_channel if self.tuned_channel in keys else keys[0]
        index = keys.index(current)
        key = keys[_wrap_index(index + delta, len(keys))]
        self._tune_channel_key(key)

    def _press_digit(self, digit: str) -> None:
        if not digit.isdigit():
            return
        now = self.clock()
        if self.digit_buffer and now - self._digit_changed_at > 1.2:
            self.digit_buffer = ""
        buffer = (self.digit_buffer + digit)[-2:]
        self.digit_buffer = buffer
        self._digit_changed_at = now
        matches = self._channels_with_prefix(buffer)
        exact = [item for item in self._channels if str(item.get("number")) == buffer]
        longer = any(str(item.get("number", "")).startswith(buffer) and str(item.get("number")) != buffer for item in self._channels)
        if exact and (len(buffer) == 2 or not longer):
            self.commit_digits()
        elif not matches:
            self._notify(f"NO CHANNEL {buffer}")
        else:
            self._notify(f"CHANNEL INPUT: {buffer} · ENTER TO TUNE")

    def _channels_with_prefix(self, prefix: str) -> List[Dict[str, Any]]:
        return [item for item in self._channels if str(item.get("number", "")).startswith(prefix)]

    def commit_digits(self) -> bool:
        buffer = self.digit_buffer
        self.digit_buffer = ""
        if not buffer:
            return False
        exact = [item for item in self._channels if str(item.get("number")) == buffer]
        if exact:
            self._tune_channel_key(str(exact[0].get("key") or ""))
            return True
        matches = self._channels_with_prefix(buffer)
        if matches:
            self._tune_channel_key(str(matches[0].get("key") or ""))
            return True
        self._notify(f"NO CHANNEL {buffer}")
        return False

    def _tune_channel_key(self, key: str) -> None:
        item = self._channel_by_key.get(key)
        if item is None:
            return
        if self.cast_active:
            device_id = str(self.cast_session.get("device_id") or self.playback.get("cast_device_id") or "")
            if device_id:
                try:
                    request = self._build_cast_request_for_channel(item)
                except ValueError as exc:
                    self._notify(f"CAST UNAVAILABLE · {str(exc).upper()}"[:140])
                    return
                result = self.start_cast_to(device_id, request)
                if _result_get(result, "ok", False):
                    self.recent_channels = [key] + [value for value in self.recent_channels if value != key]
                    self.recent_channels = self.recent_channels[:32]
                    self.previous_channel = self.tuned_channel if self.tuned_channel != key else self.previous_channel
                    self.tuned_channel = key
                    self.digit_buffer = ""
                    self.section = "live"
                    self._sync_live_focus()
                    self._notify(f"CAST TUNED TO {str(item.get('name') or key).upper()}"[:140])
                return
        self.recent_channels = [key] + [value for value in self.recent_channels if value != key]
        self.recent_channels = self.recent_channels[:32]
        self.previous_channel = self.tuned_channel if self.tuned_channel != key else self.previous_channel
        self.tuned_channel = key
        self.digit_buffer = ""
        self.section = "live"
        number = str(item.get("number") or "")
        name = str(item.get("name") or key)
        self._open_channel_playback(UIItem(
            id=f"channel:{key}", title=name, subtitle=f"CH {number.zfill(2)}", kind="channel",
            number=number, live=True, extra={"key": key, "raw": dict(item)},
        ))
        self._notify(f"TUNED TO CH {number.zfill(2)} · {name.upper()}")

    def last_channel(self) -> None:
        if not self.previous_channel or self.previous_channel == self.tuned_channel:
            self._notify("NO LAST CHANNEL")
            return
        target = self.previous_channel
        self.previous_channel = self.tuned_channel
        self._tune_channel_key(target)
        self._notify("LAST CHANNEL")

    # ---------------------------------------------------------------- on-screen keyboard
    def open_keyboard_for_section(self) -> None:
        target = {
            "youtube": "youtube",
            "live": "live",
            "movies": "movies",
            "series": "series",
            "ondemand": "ondemand",
            "search": "universal",
        }.get(self.section, "youtube")
        self.open_keyboard(target)

    def open_keyboard(self, target: str = "youtube") -> None:
        title = {
            "youtube": "SEARCH YOUTUBE",
            "live": "FIND A CHANNEL",
            "movies": "SEARCH MOVIES",
            "series": "SEARCH TV SERIES",
            "ondemand": "SEARCH ON DEMAND",
            "universal": "SEARCH EVERYTHING",
            "cast_manual": "ADD CHROMECAST IP",
        }.get(target, "SEARCH")
        existing = {
            "youtube": self.yt_query,
            "live": self.live_query,
            "movies": self.library_query,
            "series": self.series_query,
            "ondemand": self.library_query,
            "universal": self.search_query,
            "cast_manual": "",
        }.get(target, "")
        self._keyboard_return_overlay = self.overlay if self.overlay == "cast" else None
        self.keyboard = {
            "target": target,
            "title": title,
            "text": existing,
            "row": 0,
            "col": 0,
        }
        self.overlay = "keyboard"
        self._notify(f"{title} · MIDDLE NEXT · BOTTOM PREVIOUS · TOP SELECT")

    def cancel_keyboard(self) -> None:
        return_to_cast = self._keyboard_return_overlay == "cast"
        self.keyboard = {}
        self._keyboard_return_overlay = None
        if return_to_cast:
            self.overlay = "cast"
            self.focus_region = "cast"
            self.refresh_cast_devices()
            self._notify("CAST DEVICE SETUP")
        else:
            self.overlay = None
            self._notify("SEARCH CANCELLED")

    def keyboard_grid(self) -> Tuple[Tuple[str, ...], ...]:
        return KEYBOARD_ROWS

    def _move_keyboard(self, d_row: int, d_col: int) -> None:
        grid = self.keyboard_grid()
        row = _clamp(int(self.keyboard.get("row", 0)) + d_row, 0, len(grid) - 1)
        col = int(self.keyboard.get("col", 0)) + d_col
        if d_row == 0:
            if d_col > 0 and col >= len(grid[row]):
                row = _wrap_index(row + 1, len(grid))
                col = 0
            elif d_col < 0 and col < 0:
                row = _wrap_index(row - 1, len(grid))
                col = len(grid[row]) - 1
        col = _clamp(col, 0, len(grid[row]) - 1)
        self.keyboard["row"] = row
        self.keyboard["col"] = col

    def _move_keyboard_linear(self, delta: int) -> None:
        grid = self.keyboard_grid()
        cells = [(row, col) for row, labels in enumerate(grid) for col in range(len(labels))]
        if not cells:
            return
        current = (
            _clamp(int(self.keyboard.get("row", 0)), 0, len(grid) - 1),
            _clamp(int(self.keyboard.get("col", 0)), 0, len(grid[_clamp(int(self.keyboard.get("row", 0)), 0, len(grid) - 1)]) - 1),
        )
        index = cells.index(current) if current in cells else 0
        row, col = cells[_wrap_index(index + delta, len(cells))]
        self.keyboard["row"] = row
        self.keyboard["col"] = col

    def _key_keyboard(self, key: str) -> None:
        if key in ("back", "escape"):
            self.cancel_keyboard()
        elif key == "up":
            self._move_keyboard(-1, 0)
        elif key == "down":
            self._move_keyboard(1, 0)
        elif key == "left":
            self._move_keyboard(0, -1)
        elif key == "right":
            self._move_keyboard(0, 1)
        elif key in ("page_up", "previous"):
            self._move_keyboard_linear(-5)
        elif key in ("page_down", "next"):
            self._move_keyboard_linear(5)
        elif key in ("select", "enter"):
            self._activate_keyboard_key()
        elif key == "backspace":
            self.keyboard["text"] = str(self.keyboard.get("text") or "")[:-1]

    def _activate_keyboard_key(self) -> None:
        grid = self.keyboard_grid()
        row = _clamp(int(self.keyboard.get("row", 0)), 0, len(grid) - 1)
        col = _clamp(int(self.keyboard.get("col", 0)), 0, len(grid[row]) - 1)
        label = grid[row][col]
        text = str(self.keyboard.get("text") or "")
        if label == "SPACE":
            self.keyboard["text"] = (text + " ")[:64]
        elif label == "BACKSPACE":
            self.keyboard["text"] = text[:-1]
        elif label == "CLEAR":
            self.keyboard["text"] = ""
        elif label == "CANCEL":
            self.cancel_keyboard()
        elif label == "SEARCH":
            self._submit_keyboard(text)
        else:
            self.keyboard["text"] = (text + label)[:64]

    def _submit_keyboard(self, text: str) -> None:
        target = str(self.keyboard.get("target") or "youtube")
        query = _SPACES.sub(" ", str(text or "")).strip()[:64]
        return_to_cast = self._keyboard_return_overlay == "cast"
        self.keyboard = {}
        self._keyboard_return_overlay = None
        if target == "cast_manual":
            self.overlay = "cast"
            self.focus_region = "cast"
            self.add_manual_cast_device(query)
            return
        self.overlay = None
        if target == "universal":
            self.section = "search"
            self._sync_section_focus()
            self.focus_region = "content"
            self.universal_search(query)
            self._notify(f"SEARCHING ALL SOURCES: {query or 'EMPTY'}"[:140])
            return
        if target == "youtube":
            self.yt_query = query
            self.yt_tab = 0
            self.yt_index = 0
            self.focus["youtube"] = 0
            self.section = "youtube"
            self._sync_section_focus()
            self._load_youtube_tab()
            self._notify(f"YOUTUBE SEARCH: {query or 'EMPTY'}")
        elif target == "live":
            self.live_query = query
            self.section = "live"
            self._sync_section_focus()
            self.set_focus(0)
            self._notify(f"CHANNEL FIND: {query or 'ALL'}")
        elif target in ("movies", "ondemand"):
            self.library_query = query
            self.section = target
            self._sync_section_focus()
            self.set_focus(0)
            self._notify(f"MOVIE SEARCH: {query or 'ALL'}")
        elif target == "series":
            self.series_query = query
            self.section = "series"
            self._sync_section_focus()
            self.series_index = 0
            self.episode_index = 0
            self._notify(f"SERIES SEARCH: {query or 'ALL'}")

    # --------------------------------------------------------------------- guide
    def open_guide(self) -> None:
        if self.overlay == "guide":
            return
        if self.overlay == "playback" and self.playback:
            if self.playback.get("ondemand_key"):
                self._save_ondemand_progress(finished=False)
            self.playback_overlay_visible = False
            self.playback["controls_visible"] = False
        self._guide_return_overlay = self.overlay
        self.overlay = "guide"
        self.guide_focus_zone = "channels"
        self.guide_action_index = 0
        options = self.guide_category_options()
        self.guide_category = next((index for index, option in enumerate(options) if option[0] == self.guide_filter_key), 0)
        self.guide_index = 0
        rows = self.guide_rows()
        for index, item in enumerate(rows):
            if item.extra.get("key") == self.tuned_channel:
                self.guide_index = index
                break
        self._notify("MATTFLIX GUIDE")

    def guide_rows(self) -> List[UIItem]:
        import channels

        options = self.guide_category_options()
        key, _label = options[_wrap_index(self.guide_category, len(options))]
        rows = channels.guide_items(False)
        if key == "favorites":
            rows = [item for item in rows if f"guide:{item.get('key', '')}" in self.favorites]
        elif key == "recent":
            recent = {value: index for index, value in enumerate(self.recent_channels)}
            rows = [item for item in rows if item.get("key") in recent]
            rows.sort(key=lambda item: recent.get(item.get("key", ""), 999))
        elif key == "live":
            rows = [item for item in rows if item.get("category") == "live"]
        elif key == "virtual":
            rows = [item for item in rows if item.get("category") == "cinema" and item.get("linear") == "1"]
        elif key == "movies":
            rows = [item for item in rows if item.get("category") == "cinema" and "series" not in str(item.get("genres", "")).lower()]
        elif key == "series":
            rows = [item for item in rows if "series" in str(item.get("genres", "")).lower()]
        elif key == "news":
            rows = [item for item in rows if item.get("key") == "news"]
        elif key in ("documentary", "family", "animation"):
            rows = [item for item in rows if key in str(item.get("genres", "")).lower()]
        elif key == "ambient":
            rows = [item for item in rows if item.get("category") == "ambient" or item.get("key") in channels.AMBIENT_ALL_KEYS]
        result: List[UIItem] = []
        for item in rows:
            info = dict(item)
            key_name = str(info.get("key") or "")
            program_title, _desc = self._channel_program(info)
            result.append(UIItem(
                id=f"guide:{key_name}", title=str(info.get("name") or key_name),
                subtitle=f"CH {str(info.get('number') or '').zfill(2)} · {info.get('station', '')}",
                meta=f"NOW: {program_title}", description=str(info.get("tagline") or ""),
                badge=str(info.get("category") or "channel").upper(), artwork="none",
                kind="channel", number=str(info.get("number") or ""), live=True,
                extra={"key": key_name, "raw": info},
            ))
        return result

    def guide_category_options(self) -> Tuple[Tuple[str, str], ...]:
        """Expose only guide filters backed by registered metadata."""
        import channels

        registry = channels.guide_items(False)
        keys = {str(item.get("key") or "") for item in registry}
        genres = " ".join(str(item.get("genres") or "").lower() for item in registry)
        available = {
            "all": True,
            "favorites": True,
            "recent": True,
            "live": any(item.get("category") == "live" for item in registry),
            "virtual": any(item.get("category") == "cinema" and item.get("linear") == "1" for item in registry),
            "movies": any(item.get("category") == "cinema" for item in registry),
            "series": "series" in genres,
            "news": "news" in keys,
            "documentary": "documentary" in genres,
            "family": "family" in genres,
            "animation": "animation" in genres,
            "ambient": bool(channels.AMBIENT_ALL_KEYS),
        }
        return tuple(pair for pair in GUIDE_CATEGORIES if available.get(pair[0], False))

    def guide_schedule(self, now_ts: Optional[float] = None, slot_count: int = 12) -> Dict[str, Any]:
        """Build the guide from the shared channel registry and schedule engine.

        Cinema and virtual linear channels use the same provider as the
        terminal guide. Other channels use the schedule engine's existing
        estimated schedule. No alternate catalog is introduced here.
        """
        import channels
        import schedule

        current = time.time() if now_ts is None else float(now_ts)
        cache_key = (int(math.floor(current / 1800.0)), max(1, int(slot_count)))
        cached = self._guide_schedule_cache.get(cache_key)
        if cached is not None:
            return cached

        rows = channels.guide_items(False)
        provider = None
        service = self._service("cinema", self._make_cinema)
        if service is not None:
            try:
                from cinema import CinemaScheduleProvider, CombinedScheduleProvider

                provider = CombinedScheduleProvider(cinema=CinemaScheduleProvider(service))
            except Exception:
                provider = None
        built = schedule.build_guide_schedule(rows, slot_count, current, provider=provider)
        self._patch_dynamic_schedule(built, current, rows)
        self._guide_schedule_cache[cache_key] = built
        while len(self._guide_schedule_cache) > 8:
            self._guide_schedule_cache.pop(next(iter(self._guide_schedule_cache)))
        return built

    def _patch_dynamic_schedule(
        self,
        built: Dict[str, Any],
        now: float,
        rows: Sequence[Mapping[str, Any]],
    ) -> None:
        """Overlay cached source-backed NASA/live metadata onto schedule rows."""
        import program_metadata
        import schedule

        slots = [float(value) for value in (built.get("slots") or [])]
        programs = built.get("programs") or {}
        item_by_key = {str(item.get("key") or ""): dict(item) for item in rows}
        service = self.program_metadata_service
        for key in (program_metadata.NASA_KEY, "capitol_live", "wildlife_live", "omaha_live", "aviation_live"):
            item = item_by_key.get(key)
            if not item or key not in programs:
                continue
            info: Dict[str, Any] = {}
            try:
                if service is not None:
                    info = service.get(key, item=item, now=now, refresh=False)
            except Exception:
                info = {}
            verified = str(info.get("verified") or "")
            events: List[Dict[str, Any]] = []
            if key == program_metadata.NASA_KEY and verified == "verified":
                current_start = info.get("start_ts")
                current_end = info.get("end_ts")
                if current_start and current_end:
                    events.append({
                        "title": str(info.get("title") or ""),
                        "description": str(info.get("description") or ""),
                        "start_ts": float(current_start),
                        "end_ts": float(current_end),
                        "status": str(info.get("live_status") or "SCHEDULED EVENT"),
                    })
                for upcoming in info.get("upcoming") or []:
                    if upcoming.get("start_ts") and upcoming.get("end_ts"):
                        events.append({
                            "title": str(upcoming.get("title") or ""),
                            "description": "Official NASA scheduled event.",
                            "start_ts": float(upcoming["start_ts"]),
                            "end_ts": float(upcoming["end_ts"]),
                            "status": "SCHEDULED EVENT",
                        })
            patched = []
            for index, slot in enumerate(slots):
                slot_end = slot + schedule.SLOT_SECONDS
                match = next(
                    (event for event in events
                     if float(event["start_ts"]) < slot_end and float(event["end_ts"]) > slot),
                    None,
                )
                if match is not None:
                    patched.append(schedule.Program(
                        channel_key=key,
                        title=str(match.get("title") or "NASA event"),
                        description=str(match.get("description") or ""),
                        duration_minutes=schedule.SLOT_MINUTES,
                        actual=True,
                        status=str(match.get("status") or "SCHEDULED EVENT"),
                        source="nasa-schedule",
                        start_ts=float(match["start_ts"]),
                        end_ts=float(match["end_ts"]),
                    ))
                elif verified in ("verified", "verified_stream") and slot <= now < slot_end:
                    patched.append(schedule.Program(
                        channel_key=key,
                        title=str(info.get("title") or "Official live stream"),
                        description=str(info.get("description") or ""),
                        duration_minutes=schedule.SLOT_MINUTES,
                        actual=False,
                        status=str(info.get("live_status") or "LIVE STREAM"),
                        source="live-stream",
                        start_ts=slot,
                        end_ts=slot_end,
                    ))
                elif verified == "pending":
                    patched.append(schedule.Program(
                        channel_key=key,
                        title="Loading program information...",
                        description="Source metadata refresh is running in the background.",
                        duration_minutes=schedule.SLOT_MINUTES,
                        actual=False,
                        status="",
                        source="live-pending",
                        start_ts=slot,
                        end_ts=slot_end,
                    ))
                else:
                    patched.append(schedule.Program(
                        channel_key=key,
                        title="Program information unavailable",
                        description="No official schedule entry is available for this time.",
                        duration_minutes=schedule.SLOT_MINUTES,
                        actual=False,
                        status="",
                        source="live-unavailable",
                        start_ts=slot,
                        end_ts=slot_end,
                    ))
            programs[key] = patched
        built["programs"] = programs

    def guide_category_label(self) -> str:
        options = self.guide_category_options()
        return options[_wrap_index(self.guide_category, len(options))][1]

    def _persist_guide_filter(self) -> None:
        options = self.guide_category_options()
        self.guide_category = _wrap_index(self.guide_category, len(options))
        self.guide_filter_key = options[self.guide_category][0]
        if self._guide_settings_store is None:
            return
        try:
            settings = self._guide_settings_store.load()
            settings.guide_filter = self.guide_filter_key
            self._guide_settings_store.save(settings)
        except Exception:
            pass

    def _guide_selected_movie(self) -> Any:
        rows = self.guide_rows()
        if not rows:
            return None
        item = rows[_wrap_index(self.guide_index, len(rows))]
        service = self._service("cinema", self._make_cinema)
        if service is None:
            return None
        try:
            candidate = self.guide_selected_program(item)
            title = clean_title(getattr(candidate, "title", "")) if candidate is not None else ""
            if not title:
                return None
            for movie in service.movies():
                if clean_title(getattr(movie, "title", "")) == title:
                    return movie
        except Exception:
            pass
        return None

    def guide_actions(self) -> List[Dict[str, str]]:
        """Single source of truth for Guide action labels, keys and activation."""
        actions = [
            {"id": "watch_live", "label": "Watch Live"},
            {"id": "start_over", "label": "Start Over"},
            {"id": "preview_audio", "label": "Audio On" if self.guide_preview_audio else "Audio Muted"},
            {"id": "preview_toggle", "label": "Preview Live" if not self.guide_preview_enabled else "Preview Off"},
        ]
        if self._guide_selected_movie() is not None:
            actions.append({"id": "watch_later", "label": "Watch Later"})
        actions.append({"id": "cast", "label": "Cast"})
        return actions

    def guide_action_count(self) -> int:
        """Return the actions supported by the currently selected channel plus Cast."""
        return len(self.guide_actions())

    def guide_selected_program(self, item: Optional[UIItem] = None) -> Any:
        rows = self.guide_rows()
        if not rows:
            return None
        chosen = item or rows[_wrap_index(self.guide_index, len(rows))]
        key = str(chosen.extra.get("key") or "")
        now = time.time() + float(self.guide_time_offset) * 3600.0
        schedule = self.guide_schedule(now_ts=now, slot_count=12)
        slots = schedule.get("slots", [])
        entries = []
        seen = set()
        for index, candidate in enumerate(schedule.get("programs", {}).get(key, [])):
            slot = float(slots[index]) if index < len(slots) else now
            start = float(getattr(candidate, "start_ts", 0) or slot)
            end = float(getattr(candidate, "end_ts", 0) or (slot + float(getattr(candidate, "duration_minutes", 30) or 30) * 60))
            identity = (str(getattr(candidate, "title", "")), round(start), round(end))
            if identity not in seen:
                seen.add(identity)
                entries.append((start, end, candidate))
        if not entries:
            return None
        if self.guide_focus_zone == "programs":
            return entries[_wrap_index(self.guide_program_index, len(entries))][2]
        current = next((entry for entry in entries if entry[0] <= now < entry[1]), None)
        return (current or entries[0])[2]

    def guide_toggle_watch_later(self) -> bool:
        rows = self.guide_rows()
        if not rows:
            return False
        item = rows[_wrap_index(self.guide_index, len(rows))]
        service = self._service("cinema", self._make_cinema)
        if service is None:
            return False
        try:
            movie = self._guide_selected_movie()
            if movie is not None:
                active = bool(service.toggle_watchlist(movie))
                self._notify("ADDED TO WATCH LATER" if active else "REMOVED FROM WATCH LATER")
                return active
        except Exception:
            pass
        self._notify("WATCH LATER UNAVAILABLE")
        return False

    def _key_guide(self, key: str) -> None:
        if key in ("back", "escape", "guide"):
            if self.guide_focus_zone == "actions":
                # Escape leaves the action panel and returns focus to the Guide
                # channel list instead of closing the Guide.
                self.guide_focus_zone = "channels"
                self._notify("GUIDE FOCUS · CHANNELS")
                return
            self.overlay = self._guide_return_overlay
            self._guide_return_overlay = None
            if self.overlay == "playback" and not self.playback:
                self.overlay = None
            return
        rows = self.guide_rows()
        if self.guide_focus_zone == "actions" and key in ("up", "down", "left", "right"):
            actions = self.guide_actions()
            if actions:
                keys = [f"guide:action:{index}" for index in range(len(actions))]
                self.guide_action_index = self.spatial_neighbor(
                    keys, self.guide_action_index, key, fallback_cols=3,
                )
                self.guide_action_index = _clamp(self.guide_action_index, 0, len(actions) - 1)
            return
        if self.guide_focus_zone == "actions" and key in ("channel_up", "channel_down"):
            return
        if key == "up":
            if self.guide_focus_zone == "channels":
                self.guide_index = _wrap_index(self.guide_index - 1, len(rows)) if rows else 0
            elif self.guide_focus_zone == "filter":
                self.guide_focus_zone = "programs"
            elif self.guide_focus_zone == "programs":
                self.guide_index = _wrap_index(self.guide_index - 1, len(rows)) if rows else 0
            else:
                self.guide_focus_zone = "filter"
        elif key == "down":
            if self.guide_focus_zone in ("channels", "programs"):
                self.guide_index = _wrap_index(self.guide_index + 1, len(rows)) if rows else 0
            elif self.guide_focus_zone == "filter":
                self.guide_focus_zone = "actions"
            else:
                self.guide_focus_zone = "programs"
        elif key == "left":
            if self.guide_focus_zone == "channels":
                self.guide_focus_zone = "actions"
            elif self.guide_focus_zone == "filter":
                self.guide_focus_zone = "channels"
            elif self.guide_focus_zone == "programs":
                self.guide_program_index = max(0, self.guide_program_index - 1)
            else:
                self.guide_action_index = _wrap_index(self.guide_action_index - 1, self.guide_action_count())
        elif key == "right":
            if self.guide_focus_zone == "channels":
                self.guide_focus_zone = "programs"
            elif self.guide_focus_zone == "filter":
                self.guide_category = _wrap_index(self.guide_category + 1, len(self.guide_category_options()))
                self.guide_index = 0
                self._persist_guide_filter()
            elif self.guide_focus_zone == "programs":
                self.guide_program_index += 1
            else:
                self.guide_action_index = _wrap_index(self.guide_action_index + 1, self.guide_action_count())
        elif key in ("channel_up", "channel_down"):
            # Remote channel-up/down keys browse the timeline in four-hour steps.
            self.guide_time_offset = getattr(self, "guide_time_offset", 0) + (-4 if key == "channel_up" else 4)
        elif key == "favorite":
            rows = self.guide_rows()
            if rows:
                item = rows[_wrap_index(self.guide_index, len(rows))]
                item_id = item.id
                if item_id in self.favorites:
                    self.favorites.remove(item_id)
                    self._notify("REMOVED FROM FAVORITES")
                else:
                    self.favorites.add(item_id)
                    self._notify("ADDED TO FAVORITES")
                self._guide_schedule_cache.clear()
        elif key in ("select", "enter"):
            actions = self.guide_actions()
            action = actions[_wrap_index(self.guide_action_index, len(actions))]["id"] if actions else "watch_live"
            if self.guide_focus_zone == "actions" and action == "cast":
                request, error = self._cast_request_for_selected_guide()
                if request is None:
                    self._notify((error or "CAST NOT AVAILABLE FOR THIS CHANNEL")[:140])
                else:
                    self.open_cast_dialog(request)
            elif self.guide_focus_zone == "actions" and action == "preview_audio":
                self.guide_preview_audio = not self.guide_preview_audio
                self._notify("PREVIEW AUDIO ON" if self.guide_preview_audio else "PREVIEW AUDIO MUTED")
            elif self.guide_focus_zone == "actions" and action == "preview_toggle":
                self.guide_preview_enabled = not self.guide_preview_enabled
                self._notify("LIVE PREVIEW ON" if self.guide_preview_enabled else "LIVE PREVIEW OFF")
            elif self.guide_focus_zone == "actions" and action == "watch_later":
                self.guide_toggle_watch_later()
            else:
                self._select_guide_channel(start_over=self.guide_focus_zone == "actions" and action == "start_over")
        elif key == "home":
            self.home()

    def _select_guide_channel(self, *, start_over: bool = False) -> None:
        rows = self.guide_rows()
        if not rows:
            return
        item = rows[_wrap_index(self.guide_index, len(rows))]
        key = str(item.extra.get("key") or "")
        self.guide_start_over = bool(start_over)
        self._guide_return_overlay = None
        self.overlay = None
        if key:
            self._tune_channel_key(key)

    # ------------------------------------------------------------------- remotes
    def remote_rows(self) -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        profiles = []
        if self._remotes is not None:
            try:
                profiles = list(self._remotes.list_profiles())
            except Exception:
                profiles = []
        seen = set()
        for profile in profiles:
            pid = str(getattr(profile, "profile_id", "remote"))
            seen.add(pid)
            rows.append({
                "id": pid,
                "name": str(getattr(profile, "name", pid)),
                "kind": str(getattr(profile, "kind", "remote")),
                "transport": str(getattr(profile, "transport", "")),
                "enabled": bool(self.remote_enabled.get(pid, False)),
                "calibrated": bool(getattr(profile, "calibrated", True)),
            })
        for pid, name in (("spotlight", "Logitech Spotlight"), ("g60s_pro", "G60S Pro air mouse"), ("cardputer", "MattFlix Remote (Cardputer ADV)")):
            if pid not in seen:
                rows.append({"id": pid, "name": name, "kind": "remote", "transport": "", "enabled": bool(self.remote_enabled.get(pid, True)), "calibrated": True})
        return rows

    def open_remotes(self) -> None:
        self.remotes_index = 0
        self.overlay = "remotes"
        self._notify("BLUETOOTH & REMOTES")

    def _key_remotes(self, key: str) -> None:
        if key in ("back", "escape"):
            self.overlay = None
            return
        rows = self.remote_rows()
        if not rows:
            return
        if key == "up":
            self.remotes_index = _wrap_index(self.remotes_index - 1, len(rows))
        elif key == "down":
            self.remotes_index = _wrap_index(self.remotes_index + 1, len(rows))
        elif key in ("select", "enter"):
            self._toggle_remote_profile()

    def _toggle_remote_profile(self) -> None:
        rows = self.remote_rows()
        if not rows:
            return
        row = rows[_wrap_index(self.remotes_index, len(rows))]
        pid = row["id"]
        self.remote_enabled[pid] = not bool(self.remote_enabled.get(pid, False))
        state = "ENABLED" if self.remote_enabled[pid] else "DISABLED"
        self._notify(f"{row['name'].upper()} {state} (PROTOTYPE ONLY)")

    # ---------------------------------------------------- remote control menu
    def open_control_menu(self) -> None:
        if self.overlay == "control_menu":
            return
        self._control_menu_return_overlay = self.overlay
        self.overlay = "control_menu"
        self.control_menu_index = 0
        self._notify("PLAYBACK CONTROLS")

    def control_menu_rows(self) -> List[Dict[str, str]]:
        has_playback = bool(self.playback)
        volume = int(self.playback.get("volume", getattr(self, "_prototype_volume", 70))) if has_playback else int(getattr(self, "_prototype_volume", 70))
        values = {
            "guide": "OPEN",
            "home": "OPEN",
            "filters": "OPEN",
            "play_pause": ("PAUSED" if self.playback.get("paused") else "PLAYING") if has_playback else "NO PLAYBACK",
            "start_over": "READY" if has_playback else "NO PLAYBACK",
            "go_live": ("LIVE" if self.playback.get("live") else "READY") if has_playback else "NO PLAYBACK",
            "rewind": "-10 SEC",
            "fast_forward": "+10 SEC",
            "captions": "ON" if (has_playback and self.playback.get("subtitles")) else "OFF",
            "bluetooth_audio": "ON" if self.bluetooth_audio else "OFF",
            "chromecast": self.chromecast_status,
            "volume": f"{volume}%",
            "settings": "OPEN",
        }
        rows: List[Dict[str, str]] = []
        for item_id, label, description in CONTROL_MENU_ITEMS:
            rows.append({
                "id": item_id,
                "label": label,
                "value": values.get(item_id, ""),
                "description": description,
            })
        return rows

    def _key_control_menu(self, key: str) -> None:
        rows = self.control_menu_rows()
        if key in ("back", "escape"):
            self.back()
        elif key == "home":
            self._control_menu_return_overlay = None
            self.home()
        elif key == "up":
            if rows:
                self.control_menu_index = _wrap_index(self.control_menu_index - 1, len(rows))
        elif key == "down":
            if rows:
                self.control_menu_index = _wrap_index(self.control_menu_index + 1, len(rows))
        elif key in ("select", "enter"):
            self._activate_control_menu()
        elif key in ("guide", "filters", "settings"):
            self._run_control_action(key)

    def _activate_control_menu(self) -> None:
        rows = self.control_menu_rows()
        if not rows:
            return
        row = rows[_wrap_index(self.control_menu_index, len(rows))]
        self._run_control_action(row["id"])

    def _run_control_action(self, action: str) -> None:
        if action == "guide":
            self.overlay = None
            self._guide_return_overlay = None
            self.open_guide()
        elif action == "home":
            self._control_menu_return_overlay = None
            self.home()
        elif action == "filters":
            self.open_filters()
        elif action == "play_pause":
            self.play_pause()
        elif action == "start_over":
            self.start_over_playback()
        elif action == "go_live":
            self.go_live_playback()
        elif action == "rewind":
            self._seek_playback(-10)
        elif action == "fast_forward":
            self._seek_playback(10)
        elif action == "captions":
            self.toggle_subtitles()
        elif action == "bluetooth_audio":
            self.toggle_bluetooth_audio()
        elif action == "chromecast":
            self.toggle_chromecast()
        elif action == "volume":
            volume = int(self.playback.get("volume", getattr(self, "_prototype_volume", 70))) if self.playback else int(getattr(self, "_prototype_volume", 70))
            self.adjust_volume(10 if volume < 100 else -volume)
        elif action == "settings":
            self.overlay = None
            self._control_menu_return_overlay = None
            self.go_section("settings")

    # ------------------------------------------------ remote button mapping UI
    def open_filters(self) -> None:
        if self.overlay != "guide":
            self.open_guide()
        self.guide_focus_zone = "filter"
        self._notify(f"GUIDE FILTER · {self.guide_category_label()}")

    def remote_map_rows(self) -> List[Dict[str, str]]:
        rows: List[Dict[str, str]] = []
        for slot, label in REMOTE_BUTTON_SLOTS:
            action = str(self.remote_mappings.get(slot, "context") or "context")
            rows.append({
                "slot": slot,
                "label": label.upper(),
                "action": action,
                "value": REMOTE_MAPPING_LABELS.get(action, action.upper()),
            })
        return rows

    def open_remote_map(self) -> None:
        self.remote_map_index = 0
        self.overlay = "remote_map"
        self._notify("REMOTE BUTTON MAPPINGS")

    def _key_remote_map(self, key: str) -> None:
        rows = self.remote_map_rows()
        if key in ("back", "escape"):
            self.back()
        elif key == "up" and rows:
            self.remote_map_index = _wrap_index(self.remote_map_index - 1, len(rows))
        elif key == "down" and rows:
            self.remote_map_index = _wrap_index(self.remote_map_index + 1, len(rows))
        elif key in ("left", "right", "select", "enter"):
            self._cycle_remote_mapping(-1 if key == "left" else 1)

    def _cycle_remote_mapping(self, delta: int) -> None:
        rows = self.remote_map_rows()
        if not rows:
            return
        row = rows[_wrap_index(self.remote_map_index, len(rows))]
        current = row["action"]
        options = REMOTE_MAPPING_OPTIONS
        index = options.index(current) if current in options else 0
        new_action = options[_wrap_index(index + delta, len(options))]
        self.remote_mappings[row["slot"]] = new_action
        self._persist_remote_mappings()
        self._notify(f"{row['label']} · {REMOTE_MAPPING_LABELS.get(new_action, new_action.upper())}")

    def _persist_remote_mappings(self) -> None:
        if self._guide_settings_store is None:
            return
        try:
            settings = self._guide_settings_store.load()
            settings.remote_button_mappings = dict(self.remote_mappings)
            self._guide_settings_store.save(settings)
        except Exception:
            pass

    # ------------------------------------------------------------------ screensaver
    def open_screensaver(self, scene: str = "") -> None:
        valid = {key for key, _name, _desc in SCREENSAVER_SCENES}
        chosen = scene if scene in valid else self.default_screensaver
        if chosen not in valid:
            chosen = SCREENSAVER_SCENES[0][0]
        self.screensaver = {"scene": chosen, "paused": False}
        self.overlay = "screensaver"
        self._notify(f"SCREENSAVER · {chosen.replace('_', ' ').upper()}")

    def screensaver_scene(self) -> str:
        return str(self.screensaver.get("scene") or self.default_screensaver)

    def _key_screensaver(self, key: str) -> None:
        if key in ("back", "escape"):
            self.back()
        elif key in ("left", "right"):
            keys = [key_name for key_name, _n, _d in SCREENSAVER_SCENES]
            index = keys.index(self.screensaver_scene()) if self.screensaver_scene() in keys else 0
            index = _wrap_index(index + (1 if key == "right" else -1), len(keys))
            self.screensaver["scene"] = keys[index]
            self._notify(f"SCREENSAVER · {keys[index].replace('_', ' ').upper()}")
        elif key in ("select", "enter", "play_pause"):
            self._toggle_screensaver_pause()

    def _toggle_screensaver_pause(self) -> None:
        self.screensaver["paused"] = not bool(self.screensaver.get("paused", False))
        self._notify("SCREENSAVER PAUSED" if self.screensaver["paused"] else "SCREENSAVER RESUMED")

    # -------------------------------------------------------------------- settings
    def cycle_setting(self, row_id: str, delta: int = 1) -> None:
        if row_id == "eco":
            self.eco_mode = not self.eco_mode
            self._notify(f"ECO MODE {'ON' if self.eco_mode else 'OFF'}")
            return
        if row_id == "engine":
            modes = ("mpv", "chromium", "vlc")
            index = modes.index(self.playback_engine) if self.playback_engine in modes else 0
            self.playback_engine = modes[_wrap_index(index + delta, len(modes))]
            self._notify(f"PLAYBACK ENGINE: {self.playback_engine.upper()}")
            return
        if row_id == "screensaver":
            keys = [key for key, _name, _desc in SCREENSAVER_SCENES]
            index = keys.index(self.default_screensaver) if self.default_screensaver in keys else 0
            self.default_screensaver = keys[_wrap_index(index + delta, len(keys))]
            self._notify(f"DEFAULT SCREENSAVER: {self.default_screensaver.replace('_', ' ').upper()}")
            return
        if row_id in ("pointer_autohide", "pointer_large"):
            attr = row_id
            setattr(self, attr, not bool(getattr(self, attr, False)))
            if self._guide_settings_store is not None:
                try:
                    settings = self._guide_settings_store.load()
                    setattr(settings, attr, bool(getattr(self, attr)))
                    self._guide_settings_store.save(settings)
                except Exception:
                    pass
            self._notify(f"{'HIDE IDLE POINTER' if row_id == 'pointer_autohide' else 'LARGE POINTER'} {'ON' if getattr(self, attr) else 'OFF'}")

    def _cycle_setting(self, delta: int) -> None:
        row = self.current_setting_row()
        if row is not None:
            self.cycle_setting(row["id"], delta)

    def _activate_setting(self) -> None:
        row = self.current_setting_row()
        if row is None:
            return
        rid = row["id"]
        if rid in ("eco", "engine", "screensaver", "pointer_autohide", "pointer_large"):
            self.cycle_setting(rid, 1)
        elif rid == "media_status":
            self.reconnect_media_connection(background=True)
            self._notify("R510 MEDIA CONNECTION · CHECKING NOW")
        elif rid == "remotes":
            self.open_remotes()
        elif rid == "remote_map":
            self.open_remote_map()
        elif rid == "youtube":
            self.go_section("youtube")
        elif rid == "about":
            self._notify(f"MATTFLIX {VERSION.upper()} · PYQT6 FRONTEND · PYTHON ENGINE")
        elif rid == "privacy":
            self._notify("SECRETS STAY IN PRIVATE FILES · NEVER IN GIT OR LOGS")
        elif rid == "theme":
            self._notify("MIDNIGHT THEME IS LOCKED · TRUE BLACK")

    def toggle_eco(self) -> None:
        self.eco_mode = not self.eco_mode
        self._notify(f"ECO MODE {'ON' if self.eco_mode else 'OFF'}")

    # ------------------------------------------------------------------- summary
    def snapshot(self) -> Dict[str, Any]:
        """Small read-only view used by tests and diagnostics."""
        return {
            "version": VERSION,
            "section": self.section,
            "overlay": self.overlay,
            "tuned_channel": self.tuned_channel,
            "previous_channel": self.previous_channel,
            "digit_buffer": self.digit_buffer,
            "yt_tab": YT_TABS[_wrap_index(self.yt_tab, len(YT_TABS))][0],
            "yt_query": self.yt_query,
            "eco_mode": self.eco_mode,
            "focus": self.focus_index() if self.overlay is None else None,
            "favorites": sorted(self.favorites),
            "notice": self.notice,
        }

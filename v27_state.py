"""Pure-Python state model for the MattFlix 2.7 graphical prototype.

The model owns all navigation, remote actions, section data and prototype
playback state.  It has no GUI dependency, so it can be tested headlessly.
The PyQt6 view is in ``v27_qt.py``.
"""

from __future__ import annotations

import json
import math
import os
import re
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
    SMART_DOWNLOAD_TABS,
    SMART_DOWNLOAD_TAB_KEYS,
    SmartDownloadsManager,
    format_bytes,
    format_eta,
)

VERSION = "2.7.0-prototype"
ROOT = Path(__file__).resolve().parent
POSTER_PATH = ROOT / "assets" / "midnight" / "sample-poster.png"
BACKDROP_PATH = ROOT / "assets" / "midnight" / "sample-backdrop.png"

SECTIONS: Tuple[Tuple[str, str], ...] = (
    ("live", "LIVE TV"),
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
SECTION_LABELS = dict(SECTIONS)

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
    text = _QUALITY_SUFFIX.sub("", text)
    text = _EPISODE_ID.sub("", text)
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
        self.keyboard: Dict[str, Any] = {}
        self.guide_category = 0
        self._guide_settings_store: Any = None
        self.guide_filter_key = "all"
        self.remote_mappings: Dict[str, str] = dict(DEFAULT_REMOTE_BUTTON_MAPPINGS)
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
        self.chromecast_status = "NO VERIFIED DEVICE"

        # Favorites (prototype-local, in memory).
        self.favorites: set[str] = set()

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

    def settings_rows(self) -> List[Dict[str, str]]:
        youtube_service = self.youtube
        account = getattr(youtube_service, "account_label", "GUEST MODE") if youtube_service is not None else "UNAVAILABLE"
        if youtube_service is not None and getattr(youtube_service, "fixture", False):
            account = "FIXTURE GUEST"
        player_status = self._player_status("mpv")
        return [
            {"id": "eco", "label": "ECO MODE", "value": "ON" if self.eco_mode else "OFF", "kind": "cycle",
             "description": "Eco limits preview and screensaver painting to a slow, lightweight cadence. Video decoding is never continuous."},
            {"id": "engine", "label": "PLAYBACK ENGINE", "value": self.playback_engine.upper(), "kind": "cycle",
             "description": f"Native mpv or managed Chromium window. Existing player check: {player_status}."},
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
            "live": self.channel_items,
            "movies": self.movie_items,
            "series": self.series_items,
            "ondemand": self.ondemand_items,
            "downloads": self.downloads_items,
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
        count = len(self.items_for_section(name))
        return _wrap_index(self.focus.get(name, 0), count) if count else 0

    def set_focus(self, index: int, section: Optional[str] = None) -> None:
        name = section or self.section
        count = len(self.items_for_section(name))
        self.focus[name] = _wrap_index(index, count) if count else 0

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

    # ---------------------------------------------------------------- navigation
    def next_section(self) -> None:
        if self.overlay is not None:
            return
        index = [key for key, _ in SECTIONS].index(self.section)
        self.section = SECTIONS[_wrap_index(index + 1, len(SECTIONS))][0]
        self._sync_section_focus()
        self.digit_buffer = ""
        self._notify(f"SECTION: {SECTION_LABELS[self.section]}")

    def prev_section(self) -> None:
        if self.overlay is not None:
            return
        index = [key for key, _ in SECTIONS].index(self.section)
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
        self.overlay = None
        self.digit_buffer = ""
        self.section = "live"
        self._sync_section_focus()
        self._sync_live_focus()
        self._notify("HOME · LIVE TV")

    def _sync_live_focus(self) -> None:
        items = self.channel_items()
        for index, item in enumerate(items):
            if item.id == f"channel:{self.tuned_channel}":
                self.focus["live"] = index
                return

    def help_hints(self) -> str:
        if self.overlay == "detail":
            return "ARROWS CHOOSE ACTION · ENTER CONFIRM · F FAVORITE · ESC BACK"
        if self.overlay == "keyboard":
            return "MIDDLE NEXT · BOTTOM PREVIOUS · TOP SELECT · TOP LONG CANCEL · TYPE OR ARROWS"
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

        if key in ("info", "i"):
            self.toggle_info_overlay()
            return

        if self.overlay == "keyboard":
            if len(key) == 1 and key.isprintable():
                self.type_char(key)
                return
            if key == "space":
                self.type_char(" ")
                return
            self._key_keyboard(key)
            return

        if key in ("next_region", "prev_region", "focus_next", "focus_prev"):
            self.cycle_focus_region(1 if key in ("next_region", "focus_next") else -1)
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
        if self.overlay == "remotes":
            self._key_remotes(key)
            return
        if self.overlay == "screensaver":
            self._key_screensaver(key)
            return
        if self.overlay == "playback":
            self._key_playback(key)
            return
        if self.overlay == "control_menu":
            self._key_control_menu(key)
            return
        if self.overlay == "remote_map":
            self._key_remote_map(key)
            return
        if self.overlay == "detail":
            self._key_detail(key)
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
        if self.overlay == "guide":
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
            if button == "top":
                if long:
                    self.key("guide")
                else:
                    self._playback_top_short()
                return
            if button == "middle":
                self._channel_step(1)
            elif button == "bottom":
                self._channel_step(-1)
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
        self.focus_region = "settings" if self.section == "settings" and region == "content" else "content"

    def focus_regions(self) -> List[str]:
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
                self._notify("PLAYBACK SHORTCUTS")
            else:
                self.playback_control_index = 0
                self.focus_region = "playback_controls"
                self._notify("PLAYBACK CONTROLS")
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
        return self.focus_index() <= 0

    def move_focus(self, direction: str) -> None:
        direction = str(direction or "").lower()
        if self.overlay is not None or direction not in ("up", "down", "left", "right"):
            return
        section = self.section
        if self.focus_region == "nav":
            keys = [key for key, _label in SECTIONS]
            if direction in ("left", "right") and keys:
                delta = -1 if direction == "left" else 1
                self.nav_index = _clamp(self.nav_index + delta, 0, len(keys) - 1)
                self._notify(f"SECTION · {SECTION_LABELS[keys[self.nav_index]]}")
            elif direction == "down":
                if section in ("movies", "ondemand"):
                    self._enter_focus_region("filters")
                elif section == "youtube":
                    self._enter_focus_region("filters")
                elif section == "downloads":
                    self._enter_focus_region("downloads_tabs")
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

        if self.section == "live":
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
        if self.overlay == "keyboard":
            self.overlay = None
            self.keyboard = {}
            self._notify("SEARCH CANCELLED")
            return
        if self.overlay == "control_menu":
            previous = self._control_menu_return_overlay
            self._control_menu_return_overlay = None
            self.overlay = previous if previous in ("playback", "guide") else None
            if self.overlay == "playback" and not self.playback:
                self.overlay = None
            if self.overlay == "playback" and self.playback:
                self.playback["controls_visible"] = False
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
            if self.playback.get("ondemand_key"):
                self._save_ondemand_progress(finished=False)
                had_detail = bool(self.detail)
                self.playback = {}
                self.overlay = "detail" if had_detail else None
                self.focus_region = "detail" if had_detail else "content"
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
        elif key == "search":
            self.open_keyboard_for_section()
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
    def _open_playback_item(self, item: UIItem) -> None:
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
        self.focus_region = "playback"
        self.playback_control_index = 0

    def _open_channel_playback(self, item: UIItem) -> None:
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
        self.focus_region = "playback"
        self.playback_control_index = 0
        self._sync_program_metadata(refresh=True)
        self.show_info_overlay()

    def _open_youtube_item(self, item: UIItem) -> None:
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
        self.focus_region = "playback"
        self.playback_control_index = 0

    def playback_control_keys(self) -> List[str]:
        return ["play_pause", "volume_track", "subtitles", "back"]

    def _activate_playback_control(self) -> None:
        keys = self.playback_control_keys()
        if not keys:
            return
        key = keys[_clamp(self.playback_control_index, 0, len(keys) - 1)]
        if key == "play_pause":
            self._toggle_playback_pause()
        elif key == "volume_track":
            self.toggle_mute()
        elif key == "subtitles":
            self.toggle_subtitles()
        elif key == "back":
            self.back()

    def _key_playback(self, key: str) -> None:
        if self.focus_region == "playback_controls":
            keys = self.playback_control_keys()
            if key in ("back", "escape"):
                self.back()
            elif key in ("left", "right", "up", "down") and keys:
                delta = -1 if key in ("left", "up") else 1
                self.playback_control_index = _wrap_index(self.playback_control_index + delta, len(keys))
                self._notify(f"PLAYBACK CONTROL · {keys[self.playback_control_index].replace('_', ' ').upper()}")
            elif key in ("select", "enter"):
                self._activate_playback_control()
            elif key == "home":
                self.home()
            elif key == "play_pause":
                self._toggle_playback_pause()
            elif key == "subtitles":
                self.toggle_subtitles()
            elif key == "mute":
                self.toggle_mute()
            return
        if key in ("back", "escape"):
            self.back()
        elif key == "home":
            self.home()
        elif key == "guide":
            self.open_guide()
        elif key in ("select", "enter", "play_pause"):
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
        self.chromecast_enabled = False
        self.chromecast_status = "NO VERIFIED DEVICE"
        self._notify("CHROMECAST · NO VERIFIED DESTINATION CONFIGURED")

    def _toggle_playback_pause(self) -> None:
        if not self.playback:
            self._notify("NO ACTIVE PLAYBACK")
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
        duration = float(self.playback.get("duration") or 0.0)
        position = float(self.playback.get("position") or 0.0) + delta
        if duration > 0:
            position = max(0.0, min(duration, position))
        else:
            position = max(0.0, position)
        self.playback["position"] = position
        if self.playback.get("ondemand_key"):
            self.playback["seek_request"] = position
        self._notify(f"SEEK {format_clock(position)}" + (f" / {format_clock(duration)}" if duration else ""))

    def adjust_volume(self, delta: int) -> None:
        fallback = int(getattr(self, "_prototype_volume", 70))
        current = int(self.playback.get("volume", fallback)) if self.playback else fallback
        current = _clamp(current + int(delta), 0, 100)
        self._prototype_volume = current
        if self.playback:
            self.playback["volume"] = current
            self.playback["muted"] = False
        self._notify(f"VOLUME {current}%")

    def toggle_mute(self) -> None:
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
        }.get(self.section, "youtube")
        self.open_keyboard(target)

    def open_keyboard(self, target: str = "youtube") -> None:
        title = {
            "youtube": "SEARCH YOUTUBE",
            "live": "FIND A CHANNEL",
            "movies": "SEARCH MOVIES",
            "series": "SEARCH TV SERIES",
            "ondemand": "SEARCH ON DEMAND",
        }.get(target, "SEARCH")
        existing = {
            "youtube": self.yt_query,
            "live": self.live_query,
            "movies": self.library_query,
            "series": self.series_query,
            "ondemand": self.library_query,
        }.get(target, "")
        self.keyboard = {
            "target": target,
            "title": title,
            "text": existing,
            "row": 0,
            "col": 0,
        }
        self.overlay = "keyboard"
        self._notify(f"{title} · MIDDLE NEXT · BOTTOM PREVIOUS · TOP SELECT")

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
            self.overlay = None
            self.keyboard = {}
            self._notify("SEARCH CANCELLED")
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
            self.overlay = None
            self.keyboard = {}
            self._notify("SEARCH CANCELLED")
        elif label == "SEARCH":
            self._submit_keyboard(text)
        else:
            self.keyboard["text"] = (text + label)[:64]

    def _submit_keyboard(self, text: str) -> None:
        target = str(self.keyboard.get("target") or "youtube")
        query = _SPACES.sub(" ", str(text or "")).strip()[:64]
        self.overlay = None
        self.keyboard = {}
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

    def guide_action_count(self) -> int:
        """Return the actions supported by the currently selected movie."""
        rows = self.guide_rows()
        if not rows:
            return 4
        item = rows[_wrap_index(self.guide_index, len(rows))]
        if str(item.extra.get("raw", {}).get("category") or "") != "cinema":
            return 4
        service = self._service("cinema", self._make_cinema)
        if service is None:
            return 4
        try:
            candidate = self.guide_selected_program(item)
            title = clean_title(getattr(candidate, "title", "")) if candidate is not None else ""
            if title and any(clean_title(getattr(movie, "title", "")) == title for movie in service.movies()):
                return 5
        except Exception:
            pass
        return 4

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
            candidate = self.guide_selected_program(item)
            title = clean_title(getattr(candidate, "title", "")) if candidate is not None else ""
            movie = next((value for value in service.movies() if clean_title(getattr(value, "title", "")) == title), None)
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
            self.overlay = self._guide_return_overlay
            self._guide_return_overlay = None
            if self.overlay == "playback" and not self.playback:
                self.overlay = None
            return
        rows = self.guide_rows()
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
            if self.guide_focus_zone == "actions" and self.guide_action_index == 2:
                self.guide_preview_audio = not self.guide_preview_audio
                self._notify("PREVIEW AUDIO ON" if self.guide_preview_audio else "PREVIEW AUDIO MUTED")
            elif self.guide_focus_zone == "actions" and self.guide_action_index == 3:
                self.guide_preview_enabled = not self.guide_preview_enabled
                self._notify("LIVE PREVIEW ON" if self.guide_preview_enabled else "LIVE PREVIEW OFF")
            elif self.guide_focus_zone == "actions" and self.guide_action_index == 4:
                self.guide_toggle_watch_later()
            else:
                self._select_guide_channel(start_over=self.guide_focus_zone == "actions" and self.guide_action_index == 1)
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

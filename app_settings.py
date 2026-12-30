"""Persistent private app settings for MattFlix/MattFlix.

The store keeps playback, autoplay, sleep, casting and discover preferences in
a private JSON file (0600) under the existing compatible MattFlix config folder.
No credential, media path or viewing history is stored here.
"""

from __future__ import annotations

import dataclasses
import json
import os
import time
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from display_geometry import (
    DISPLAY_CELL_SIZE_OPTIONS,
    DISPLAY_GEOMETRY_MODES,
    normalize_cell_size,
    normalize_geometry_mode,
)

AUTOPLAY_COUNTDOWN_OPTIONS = (5, 10, 15, 30)
STILL_WATCHING_OPTIONS = (0, 2, 4, 6)
SLEEP_TIMER_OPTIONS = (0, 30, 60, 90, 120)
GUIDE_PREVIEW_OPTIONS = ("off", "live_muted", "live_audio")
REMOTE_BUTTON_SLOTS = (
    ("middle_short", "Middle short"),
    ("bottom_short", "Bottom short"),
    ("top_short", "Top short"),
    ("top_long", "Top long"),
    ("middle_long", "Middle long"),
    ("bottom_long", "Bottom long"),
)
REMOTE_MAPPING_OPTIONS = (
    "context",
    "next",
    "previous",
    "select",
    "back",
    "play_pause",
    "control_menu",
    "guide",
    "home",
    "filters",
    "settings",
    "page_up",
    "page_down",
    "rewind",
    "fast_forward",
    "captions",
    "volume_up",
    "volume_down",
)
REMOTE_MAPPING_LABELS = {
    "context": "CONTEXT DEFAULT",
    "next": "Next",
    "previous": "Previous",
    "select": "Select",
    "back": "Back",
    "play_pause": "Play / pause",
    "control_menu": "Control menu",
    "guide": "Guide",
    "home": "Home",
    "filters": "Filters",
    "settings": "Settings",
    "page_up": "Page up",
    "page_down": "Page down",
    "rewind": "Rewind",
    "fast_forward": "Fast-forward",
    "captions": "Captions",
    "volume_up": "Volume up",
    "volume_down": "Volume down",
}
DEFAULT_REMOTE_BUTTON_MAPPINGS = {slot: "context" for slot, _label in REMOTE_BUTTON_SLOTS}


def default_settings_path() -> str:
    override = os.environ.get("CATFLIX_APP_SETTINGS") or os.environ.get("MATTFLIX_APP_SETTINGS")
    if override:
        return override
    return os.path.join(os.path.expanduser("~"), ".config", "catflix", "app_settings.json")


@dataclasses.dataclass
class AppSettings:
    autoplay_next: bool = True
    autoplay_countdown: int = 10
    still_watching_hours: int = 0
    sleep_timer_minutes: int = 0
    skip_intro: bool = True
    skip_credits: bool = True
    default_destination: str = "auto"
    preferred_quality: str = "auto"
    direct_play: bool = True
    max_transcodes: int = 1
    personalized_recommendations: bool = True
    youtube_playback_provider: str = "yout-ube-redirect"
    guide_preview_mode: str = "live_muted"
    guide_filter: str = "all"
    pointer_autohide: bool = True
    pointer_large: bool = False
    display_geometry_mode: str = "auto"
    display_cell_size: str = "auto"
    remote_button_mappings: Dict[str, str] = dataclasses.field(
        default_factory=lambda: dict(DEFAULT_REMOTE_BUTTON_MAPPINGS)
    )

    def to_dict(self) -> Dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "AppSettings":
        base = cls()
        if not isinstance(raw, Mapping):
            return base

        def _bool(name: str) -> bool:
            value = raw.get(name, getattr(base, name))
            return value if isinstance(value, bool) else base_value(value, getattr(base, name))

        def base_value(value: Any, fallback: bool) -> bool:
            if isinstance(value, (int, float)):
                return bool(value)
            text = str(value or "").strip().lower()
            if text in ("1", "true", "yes", "on"):
                return True
            if text in ("0", "false", "no", "off"):
                return False
            return fallback

        def _int_choice(name: str, options: Sequence[int]) -> int:
            try:
                value = int(raw.get(name, getattr(base, name)))
            except (TypeError, ValueError):
                return int(getattr(base, name))
            return value if value in options else int(getattr(base, name))

        destination = str(raw.get("default_destination") or base.default_destination).strip()[:80]
        quality = str(raw.get("preferred_quality") or base.preferred_quality).strip().lower()[:20]
        if quality not in ("auto", "original", "1080p", "720p", "480p"):
            quality = base.preferred_quality
        provider = str(raw.get("youtube_playback_provider") or base.youtube_playback_provider).strip().lower()[:40]
        if provider not in ("yout-ube-redirect", "yout-ube-queue-player", "official-youtube"):
            provider = base.youtube_playback_provider
        preview_mode = str(raw.get("guide_preview_mode") or base.guide_preview_mode).strip().lower()[:20]
        if preview_mode not in GUIDE_PREVIEW_OPTIONS:
            preview_mode = base.guide_preview_mode
        guide_filter = str(raw.get("guide_filter") or base.guide_filter).strip().lower()[:32]
        if guide_filter not in ("all", "favorites", "recent", "live", "virtual", "movies", "series", "news", "documentary", "family", "animation", "ambient"):
            guide_filter = base.guide_filter
        try:
            max_transcodes = int(raw.get("max_transcodes", base.max_transcodes))
        except (TypeError, ValueError):
            max_transcodes = base.max_transcodes
        remote_mappings = dict(DEFAULT_REMOTE_BUTTON_MAPPINGS)
        raw_mappings = raw.get("remote_button_mappings")
        if isinstance(raw_mappings, Mapping):
            for slot, _label in REMOTE_BUTTON_SLOTS:
                candidate = str(raw_mappings.get(slot) or "").strip().lower()
                if candidate in REMOTE_MAPPING_OPTIONS:
                    remote_mappings[slot] = candidate
        return cls(
            autoplay_next=_bool("autoplay_next"),
            autoplay_countdown=_int_choice("autoplay_countdown", AUTOPLAY_COUNTDOWN_OPTIONS),
            still_watching_hours=_int_choice("still_watching_hours", STILL_WATCHING_OPTIONS),
            sleep_timer_minutes=_int_choice("sleep_timer_minutes", SLEEP_TIMER_OPTIONS),
            skip_intro=_bool("skip_intro"),
            skip_credits=_bool("skip_credits"),
            default_destination=destination or base.default_destination,
            preferred_quality=quality,
            direct_play=_bool("direct_play"),
            max_transcodes=max(0, min(8, max_transcodes)),
            personalized_recommendations=_bool("personalized_recommendations"),
            youtube_playback_provider=provider,
            guide_preview_mode=preview_mode,
            guide_filter=guide_filter,
            pointer_autohide=_bool("pointer_autohide"),
            pointer_large=_bool("pointer_large"),
            display_geometry_mode=normalize_geometry_mode(raw.get("display_geometry_mode", base.display_geometry_mode)),
            display_cell_size=normalize_cell_size(raw.get("display_cell_size", base.display_cell_size)),
            remote_button_mappings=remote_mappings,
        )


YOUTUBE_PROVIDER_OPTIONS = ("yout-ube-redirect", "yout-ube-queue-player", "official-youtube")

# (field, label, options / type)
SETTING_ROWS: Tuple[Tuple[str, str, Any], ...] = (
    ("autoplay_next", "AUTOPLAY NEXT EPISODE", ("on_off",)),
    ("autoplay_countdown", "AUTOPLAY COUNTDOWN", AUTOPLAY_COUNTDOWN_OPTIONS),
    ("still_watching_hours", "ARE YOU STILL WATCHING", STILL_WATCHING_OPTIONS),
    ("sleep_timer_minutes", "SLEEP TIMER", SLEEP_TIMER_OPTIONS),
    ("skip_intro", "SKIP INTRO (VERIFIED MARKERS)", ("on_off",)),
    ("skip_credits", "SKIP CREDITS (VERIFIED MARKERS)", ("on_off",)),
    ("youtube_playback_provider", "YOUTUBE PLAYBACK PROVIDER", YOUTUBE_PROVIDER_OPTIONS),
    ("guide_preview_mode", "GUIDE PREVIEW", GUIDE_PREVIEW_OPTIONS),
    ("_youtube_account_nav", "YOUTUBE ACCOUNT - GUEST, API & SIGN-IN", ("page4",)),
)


def format_setting(settings: AppSettings, field: str) -> str:
    value = getattr(settings, field, None)
    if field in ("autoplay_next", "skip_intro", "skip_credits"):
        return "ON" if value else "OFF"
    if field == "autoplay_countdown":
        return f"{int(value)} SECONDS"
    if field == "still_watching_hours":
        return "OFF" if not int(value or 0) else f"{int(value)} HOURS"
    if field == "sleep_timer_minutes":
        return "OFF" if not int(value or 0) else f"{int(value)} MINUTES"
    if field == "_youtube_account_nav":
        return "PRESS ENTER"
    if field == "youtube_playback_provider":
        labels = {
            "yout-ube-redirect": "YOUT-UBE REDIRECT",
            "yout-ube-queue-player": "YOUT-UBE QUEUE PLAYER",
            "official-youtube": "OFFICIAL YOUTUBE",
        }
        return labels.get(str(value), str(value).upper())
    if field == "guide_preview_mode":
        return {
            "off": "OFF",
            "live_muted": "LIVE PREVIEW (MUTED)",
            "live_audio": "LIVE PREVIEW WITH AUDIO",
        }.get(str(value), "LIVE PREVIEW (MUTED)")
    if field == "display_geometry_mode":
        labels = {"auto": "AUTO (DETECTED)", "80x30": "80X30 COMPATIBLE"}
        return labels.get(str(value), str(value).upper())
    if field == "display_cell_size":
        return "AUTO" if str(value) == "auto" else str(value).upper()
    return str(value)


def cycle_setting(settings: AppSettings, field: str) -> AppSettings:
    """Return a copy with one allowed setting advanced to its next value."""
    current = getattr(settings, field)
    if field in ("autoplay_next", "skip_intro", "skip_credits"):
        setattr(settings, field, not bool(current))
        return settings
    if field == "display_geometry_mode":
        options = DISPLAY_GEOMETRY_MODES
        current_text = normalize_geometry_mode(current)
        nxt = options[(options.index(current_text) + 1) % len(options)]
        setattr(settings, field, nxt)
        return settings
    if field == "display_cell_size":
        options = DISPLAY_CELL_SIZE_OPTIONS
        current_text = normalize_cell_size(current)
        nxt = options[(options.index(current_text) + 1) % len(options)]
        setattr(settings, field, nxt)
        return settings
    options_map = {
        "autoplay_countdown": AUTOPLAY_COUNTDOWN_OPTIONS,
        "still_watching_hours": STILL_WATCHING_OPTIONS,
        "sleep_timer_minutes": SLEEP_TIMER_OPTIONS,
        "youtube_playback_provider": YOUTUBE_PROVIDER_OPTIONS,
        "guide_preview_mode": GUIDE_PREVIEW_OPTIONS,
    }
    options = options_map.get(field)
    if not options:
        return settings
    if current in options:
        nxt = options[(options.index(current) + 1) % len(options)]
    else:
        try:
            value = int(current)
        except (TypeError, ValueError):
            value = options[0]
        if value not in options:
            nxt = options[0]
        else:
            nxt = options[(options.index(value) + 1) % len(options)]
    setattr(settings, field, nxt)
    return settings


class AppSettingsStore:
    """Small atomic private settings store."""

    def __init__(self, path: Optional[str] = None) -> None:
        self.path = os.path.abspath(path or default_settings_path())

    def load(self) -> AppSettings:
        try:
            with open(self.path, "r", encoding="utf-8") as handle:
                raw = json.load(handle)
        except (OSError, ValueError, TypeError):
            return AppSettings()
        return AppSettings.from_dict(raw if isinstance(raw, Mapping) else {})

    def save(self, settings: AppSettings) -> bool:
        try:
            parent = os.path.dirname(self.path)
            if parent:
                os.makedirs(parent, mode=0o700, exist_ok=True)
            tmp = f"{self.path}.tmp.{os.getpid()}"
            with open(tmp, "w", encoding="utf-8") as handle:
                json.dump(settings.to_dict(), handle, indent=2, sort_keys=True)
                handle.write("\n")
            try:
                os.chmod(tmp, 0o600)
            except OSError:
                pass
            os.replace(tmp, self.path)
            return True
        except OSError:
            return False


def default_markers_path() -> str:
    override = os.environ.get("CATFLIX_SKIP_MARKERS") or os.environ.get("MATTFLIX_SKIP_MARKERS")
    if override:
        return override
    return os.path.join(os.path.expanduser("~"), ".config", "catflix", "cinema", "skip_markers.json")


def verified_skip_markers(
    movie_id: str, duration: float, *, path: Optional[str] = None,
) -> Dict[str, float]:
    """Return only owner-verified intro/credits markers; never guess values.

    Expected optional private format::

        {"movie-id": {"verified": true, "source": "manual-check",
                       "intro_start": 0, "intro_end": 62,
                       "credits_start": 3920, "credits_end": 4020}}

    Entries without ``verified: true`` and a non-empty source are ignored.  A
    marker is accepted only when its bounds are numeric, ordered and inside
    the media duration (when a duration is known).
    """
    if not movie_id:
        return {}
    try:
        with open(path or default_markers_path(), "r", encoding="utf-8") as handle:
            raw = json.load(handle)
    except (OSError, ValueError, TypeError):
        return {}
    if not isinstance(raw, Mapping):
        return {}
    entry = raw.get(movie_id)
    if not isinstance(entry, Mapping) or entry.get("verified") is not True:
        return {}
    if not str(entry.get("source") or "").strip():
        return {}
    try:
        media_duration = max(0.0, float(duration or 0.0))
    except (TypeError, ValueError):
        media_duration = 0.0

    def _num(name: str) -> Optional[float]:
        value = entry.get(name)
        if value is None or isinstance(value, bool):
            return None
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        if number < 0.0:
            return None
        if media_duration > 0.0 and number > media_duration + 0.5:
            return None
        return number

    markers: Dict[str, float] = {}
    intro_start = _num("intro_start")
    intro_end = _num("intro_end")
    if intro_start is not None and intro_end is not None and 0.0 <= intro_start < intro_end:
        markers["intro_start"] = intro_start
        markers["intro_end"] = intro_end
    credits_start = _num("credits_start")
    credits_end = _num("credits_end")
    if credits_start is not None:
        end = credits_end if credits_end is not None else media_duration
        if credits_start < end and (media_duration <= 0.0 or end <= media_duration + 0.5):
            markers["credits_start"] = credits_start
            if credits_end is not None:
                markers["credits_end"] = credits_end
    return markers


__all__ = [
    "AUTOPLAY_COUNTDOWN_OPTIONS",
    "AppSettings",
    "AppSettingsStore",
    "SETTING_ROWS",
    "SLEEP_TIMER_OPTIONS",
    "STILL_WATCHING_OPTIONS",
    "cycle_setting",
    "default_markers_path",
    "default_settings_path",
    "format_setting",
    "verified_skip_markers",
]

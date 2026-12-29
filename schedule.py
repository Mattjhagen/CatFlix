"""Extensible half-hour programming schedule for the MattFlix satellite guide.

The guide works without network access or external data.  Its default schedule
is deterministic placeholder programming derived from the channel registry.
Future schedule sources (for example MattFlix Studio AI or a local JSON feed)
can subclass :class:`ScheduleProvider` and return :class:`Program` objects for
each channel and half-hour slot.  Programs are explicitly marked as actual
scheduled programming only when the provider sets ``actual=True``; everything
else is marked and displayed as placeholder programming.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import lru_cache
from typing import Any, Dict, List, Mapping, Optional, Sequence

SLOT_MINUTES = 30
SLOT_SECONDS = SLOT_MINUTES * 60

_CONTROL_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07]*(?:\x07|\x1b\\)|[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

# Short four/five-character station identifiers used in the guide's left column.
STATION_IDS: Dict[str, str] = {
    "mice": "MICE",
    "aquarium": "FISH",
    "birds": "BIRD",
    "bugs": "BUGS",
    "space": "SPACE",
    "fireplace": "FIRE",
    "fireplace247": "FLAM",
    "bible": "BIBL",
    "classics": "CLSC",
    "rainy_night": "RNGT",
    "old_library": "LIB",
    "midnight_express": "EXPR",
    "mountain_retreat": "MTN",
    "late_night_cafe": "CAFE",
    "lighthouse": "LGHT",
    "zen_garden": "ZEN",
    "northern_lights": "AUR",
    "orbital_observatory": "ORB",
    "back_to_2002": "2002",
    "quiet_sanctuary": "SANC",
    "ocean_sunset": "SUN",
    "laser": "LASR",
    "winter": "WINT",
    "city": "CITY",
    "rainforest": "RAIN",
    "deepsea": "DEEP",
    "farm": "FARM",
    "maze": "MAZE",
    "haunted": "HAUN",
    "dinosaur": "DINO",
    "duckpond": "DUCK",
    "arcade": "ARCD",
    "news": "NEWS",
    "dailybrief": "BRF",
    "tasks": "TASK",
    "customerinfo": "INFO",
    "capitol_live": "CAPTL",
    "earth_from_space": "NASA",
    "wildlife_live": "WILD",
    "omaha_live": "OMAH",
    "cinema": "CINE",
    "aviation_live": "AVIA",
    "cinema_action": "ACTN",
    "cinema_comedy": "COM",
    "cinema_scifi": "SCFI",
    "cinema_classics": "CLSC",
    "cinema_documentary": "DOC",
    "cinema_late_night": "LATE",
    "cinema_series": "SERI",
    "cinema_on_demand": "ONDM",
    "shuffle": "SHUF",
    "vulnwatch": "VULN",
}

# Deterministic placeholder titles.  These are not claims about real broadcasts.
_PLACEHOLDER_TITLES: Dict[str, Sequence[str]] = {
    "mice": ("Mouse Hunt", "Cheese Chase", "Hiding Spots", "Whisker Watch"),
    "aquarium": ("Fish Tank", "Coral Cove", "Bubble Reef", "Deep Blue"),
    "birds": ("Bird Watch", "Nest Life", "Falling Feathers", "Tree Top"),
    "bugs": ("Bug Invasion", "Garden Patrol", "Firefly Night", "Ant Trail"),
    "space": ("Space Cats", "Moon Mice", "Star Field", "UFO Watch"),
    "fireplace": ("Cozy Fireplace", "Cabin Hearth", "Fireside Evening", "Hearth & Home"),
    "fireplace247": ("Fireplace 24/7", "Burning Logs", "Ember Glow", "Hearth Watch"),
    "bible": ("The Birth of Jesus", "David and Goliath", "The Sermon on the Mount"),
    "classics": ("Plato's Allegory of the Cave", "The Trial of Socrates", "Plato's Sophist", "Augustine's City of God", "The Pilgrim's Progress"),
    "rainy_night": ("Rainy Night", "Wet Streets", "Window Rain", "Quiet Storm"),
    "old_library": ("The Old Library", "Reading Hour", "Dust Motes", "Lamplight"),
    "midnight_express": ("Midnight Express", "Night Train", "Passing Lights", "Quiet Carriage"),
    "mountain_retreat": ("Mountain Retreat", "Still Lake", "Pine Ridge", "Cabin Dawn"),
    "late_night_cafe": ("Late Night Cafe", "Last Cup", "Warm Lamplight", "Slow Steam"),
    "lighthouse": ("Lighthouse", "Beam Watch", "Night Sea", "Rock Shore"),
    "zen_garden": ("Zen Garden", "Raked Sand", "Koi Pond", "Bamboo Breeze"),
    "northern_lights": ("Northern Lights", "Aurora Watch", "Winter Sky", "Frozen Lake"),
    "orbital_observatory": ("Orbital Observatory", "Planet Watch", "Star Drift", "Dome Night"),
    "back_to_2002": ("Back to 2002", "CRT Glow", "Desktop Days", "Spin the CD"),
    "quiet_sanctuary": ("Quiet Sanctuary", "Candlelight", "Stained Glass", "Still Pews"),
    "ocean_sunset": ("Ocean Sunset", "Golden Tide", "Sea Glitter", "Slow Horizon"),
    "laser": ("Laser Chase", "Red Dot Run", "Dot Dash", "Pounce Time"),
    "winter": ("Winter Wonderland", "Snow Day", "Frosty Pines", "Sled Mice"),
    "city": ("Cat City", "Alley Patrol", "Rooftop Nap", "Night Watch"),
    "rainforest": ("Rainforest", "Jungle Rain", "Parrot Perch", "Frog Pond"),
    "deepsea": ("Deep Sea", "Jelly Glow", "Angler Watch", "Sunken Reef"),
    "farm": ("Farm Life", "Barnyard", "Tractor Run", "Hen House"),
    "maze": ("Mouse Maze", "Cheese Run", "Dead Ends", "Maze Master"),
    "haunted": ("Haunted House", "Friendly Ghost", "Fog Watch", "Spider Web"),
    "dinosaur": ("Dinosaur World", "Volcano Day", "Dino Stomp", "Fossil Hunt"),
    "duckpond": ("Duck Pond", "Duckling Swim", "Pond Ripples", "Lily Pads"),
    "arcade": ("MattFlix Arcade", "High Score", "Pixel Pounce", "Bonus Round"),
    "news": ("MattFlix News", "News Brief", "The Daily Purr", "Headline Hour"),
    "aviation_live": ("Aviation Live", "Airport Camera", "Silent Approach", "Weather at the Field"),
    "dailybrief": ("Daily Briefing", "Morning Briefing", "Weather Watch", "Headlines"),
    "tasks": ("Daily Dashboard", "Today's Tasks", "Task Check-In", "Up Next"),
    "customerinfo": (
        "Customer Information",
        "Welcome to MattFlix",
        "Spotlight Remote Controls",
        "Classic Guide Tour",
        "Changing Channels",
        "Modes and Battery",
        "QuickLaunch Guide",
        "Troubleshooting",
        "Channel Previews",
        "Upcoming Features",
    ),
    "capitol_live": ("Capitol Live", "House Floor Watch", "Senate Floor Watch", "Capitol Update"),
    "earth_from_space": ("Earth from Space", "ISS Live Watch", "NASA+ Live", "Orbital View"),
    "wildlife_live": ("Wildlife Live", "Osprey Watch", "Deer Feeder", "Wildlife Camera"),
    "omaha_live": ("Omaha Live", "KETV Skycam", "Omaha Weather Watch", "Skyline View"),
    "shuffle": ("MattFlix Shuffle", "Random Scene", "Surprise Show", "Next Up"),
    "vulnwatch": ("VulnWatch Gateway", "Safe Preview", "Gateway Info", "Remote Desk"),
}


def _clean(text: Any, limit: int = 160) -> str:
    value = _CONTROL_RE.sub("", str(text or ""))
    value = " ".join(value.replace("\r", " ").replace("\n", " ").split())
    return value[: max(1, int(limit))]


@dataclass(frozen=True)
class Program:
    """A guide program, with optional exact wall-clock boundaries."""

    channel_key: str
    title: str
    description: str
    duration_minutes: int = SLOT_MINUTES
    actual: bool = False
    status: str = ""
    source: str = "placeholder"
    start_ts: Optional[float] = None
    end_ts: Optional[float] = None

    @property
    def marker(self) -> str:
        return "*" if self.actual else "~"

    @property
    def kind_label(self) -> str:
        return "ACTUAL SCHEDULE" if self.actual else "PLACEHOLDER PROGRAMMING"


def slot_start(now_ts: Optional[float] = None) -> float:
    """Return the local half-hour boundary at or before ``now_ts``."""
    ts = time.time() if now_ts is None else float(now_ts)
    dt = datetime.fromtimestamp(ts)
    minute = 0 if dt.minute < 30 else 30
    return dt.replace(minute=minute, second=0, microsecond=0).timestamp()


def half_hour_slots(now_ts: Optional[float] = None, count: int = 4) -> List[float]:
    """Return ``count`` consecutive local half-hour starts beginning at now."""
    count = max(1, int(count))
    base = datetime.fromtimestamp(slot_start(now_ts))
    return [(base + timedelta(minutes=SLOT_MINUTES * i)).timestamp() for i in range(count)]


def format_slot_time(start_ts: float) -> str:
    """Format a half-hour column heading, for example ``6:30 PM``."""
    dt = datetime.fromtimestamp(float(start_ts))
    hour = dt.hour % 12 or 12
    suffix = "AM" if dt.hour < 12 else "PM"
    return f"{hour}:{dt.minute:02d} {suffix}"


def station_id(item: Mapping[str, Any]) -> str:
    """Return the abbreviated station identifier for a guide item."""
    key = str(item.get("key") or "").strip().lower()
    raw = str(item.get("station") or "").strip().upper()
    if not raw:
        raw = STATION_IDS.get(key, "")
    if not raw:
        name = "".join(ch for ch in str(item.get("name") or "").upper() if ch.isalnum())
        raw = name[:4] or key[:4].upper() or "CH"
    return raw[:5]


def _title_for(item: Mapping[str, Any], slot_index: int, slot_ts: float) -> str:
    key = str(item.get("key") or "")
    name = _clean(item.get("name") or key.title() or "MattFlix", 60) or "MattFlix"
    titles = _PLACEHOLDER_TITLES.get(key)
    if not titles:
        titles = (name, f"More {name}", f"{name} Classic", f"The {name} Show")
    offset = sum(ord(ch) for ch in key)
    index = (int(float(slot_ts) // SLOT_SECONDS) + offset + int(slot_index)) % len(titles)
    return _clean(titles[index], 48) or name


@lru_cache(maxsize=1024)
def _placeholder_cached(
    key: str, raw_name: str, raw_tagline: str, slot_ts: float, slot_index: int
) -> Program:
    name = _clean(raw_name, 60) or "MattFlix"
    tagline = _clean(raw_tagline, 180)
    item = {"key": key, "name": name, "tagline": tagline}
    title = _title_for(item, slot_index, slot_ts)
    if key == "vulnwatch":
        description = "Placeholder programming: read-only VulnWatch broadcast only. Select CH 00 in the guide for interactive mode; no session is started."
    elif key == "shuffle":
        description = "Random MattFlix scenes every 30 to 90 seconds. Placeholder schedule entry."
    elif tagline:
        description = f"Placeholder programming for {name}. {tagline}"
    else:
        description = f"Placeholder programming for {name}."
    return Program(
        channel_key=key,
        title=title,
        description=_clean(description, 220),
        duration_minutes=SLOT_MINUTES,
        actual=False,
        status="",
        source="placeholder",
        start_ts=float(slot_ts),
        end_ts=float(slot_ts) + SLOT_SECONDS,
    )


def placeholder_program(
    item: Mapping[str, Any],
    slot_ts: float,
    now_ts: Optional[float] = None,
    slot_index: int = 0,
) -> Program:
    """Build one clearly-labelled placeholder program for a channel/slot."""
    key = str(item.get("key") or "")
    raw_name = str(item.get("name") or key.title() or "MattFlix")
    raw_tagline = str(item.get("tagline") or "")
    return _placeholder_cached(key, raw_name, raw_tagline, round(float(slot_ts), 3), int(slot_index))


def _coerce_program(value: Any, item: Mapping[str, Any], slot_ts: float) -> Optional[Program]:
    """Validate a provider value.  Bad entries fall back to placeholders."""
    key = str(item.get("key") or "")
    if isinstance(value, Program):
        actual = bool(value.actual)
        start_ts = _optional_timestamp(value.start_ts, float(slot_ts))
        end_ts = _optional_timestamp(value.end_ts, float(slot_ts) + SLOT_SECONDS)
        if end_ts <= start_ts:
            start_ts, end_ts = float(slot_ts), float(slot_ts) + SLOT_SECONDS
        return Program(
            channel_key=key,
            title=_clean(value.title, 80) or _title_for(item, 0, slot_ts),
            description=_clean(value.description, 260),
            duration_minutes=max(SLOT_MINUTES, int(value.duration_minutes or SLOT_MINUTES)),
            actual=actual,
            status=_clean(value.status, 40),
            source=_clean(value.source, 40) or ("actual" if actual else "placeholder"),
            start_ts=start_ts,
            end_ts=end_ts,
        )
    if isinstance(value, Mapping):
        title = _clean(value.get("title") or "", 80)
        if not title:
            return None
        try:
            duration = max(SLOT_MINUTES, int(value.get("duration_minutes", SLOT_MINUTES)))
        except (TypeError, ValueError):
            duration = SLOT_MINUTES
        actual = bool(value.get("actual", False))
        source = _clean(value.get("source") or ("actual" if actual else "placeholder"), 40)
        start_ts = _optional_timestamp(value.get("start_ts"), float(slot_ts))
        end_ts = _optional_timestamp(value.get("end_ts"), float(slot_ts) + SLOT_SECONDS)
        if end_ts <= start_ts:
            start_ts, end_ts = float(slot_ts), float(slot_ts) + SLOT_SECONDS
        return Program(
            channel_key=key,
            title=title,
            description=_clean(value.get("description") or "", 260),
            duration_minutes=duration,
            actual=actual,
            status=_clean(value.get("status") or "", 40),
            source=source,
            start_ts=start_ts,
            end_ts=end_ts,
        )
    return None


def _optional_timestamp(value: Any, fallback: float) -> float:
    try:
        return float(value) if value is not None else float(fallback)
    except (TypeError, ValueError):
        return float(fallback)


class ScheduleProvider:
    """Base interface for schedule sources such as a future MattFlix Studio AI.

    Implementations return a mapping of channel key to a sequence containing one
    ``Program`` (or dict with the same fields) per half-hour slot.  Missing or
    invalid entries are filled with placeholder programming.  Set
    ``actual=True`` on a Program only when it comes from a real schedule source.
    """

    def programs_for(
        self,
        items: Sequence[Mapping[str, Any]],
        slot_starts: Sequence[float],
        now_ts: float,
    ) -> Mapping[str, Sequence[Any]]:
        return {}


@lru_cache(maxsize=64)
def _default_schedule_cached(
    item_specs: Sequence[tuple], slot_count: int, base_ts: float
) -> Dict[str, Any]:
    items = [dict(key=key, name=name, tagline=tagline) for key, name, tagline in item_specs]
    slots = half_hour_slots(base_ts, slot_count)
    programs: Dict[str, List[Program]] = {}
    for item in items:
        key = str(item.get("key") or "")
        programs[key] = [
            placeholder_program(item, slot_ts, base_ts, slot_index=index)
            for index, slot_ts in enumerate(slots)
        ]
    return {"slots": slots, "programs": programs}


def build_guide_schedule(
    items: Sequence[Mapping[str, Any]],
    slot_count: int = 4,
    now_ts: Optional[float] = None,
    provider: Optional[Any] = None,
) -> Dict[str, Any]:
    """Build half-hour slots and program rows for every guide item.

    The result is ``{"slots": [...], "programs": {key: [Program, ...]}}``.
    Provider exceptions are swallowed and replaced with placeholder programming
    so a failing future schedule feed can never interrupt the guide.
    """
    ts = time.time() if now_ts is None else float(now_ts)
    count = max(1, int(slot_count))
    if provider is None:
        specs = tuple(
            (str(item.get("key") or ""), str(item.get("name") or ""), str(item.get("tagline") or ""))
            for item in items
        )
        return _default_schedule_cached(specs, count, round(slot_start(ts), 3))
    slots = half_hour_slots(ts, count)
    overrides: Mapping[str, Sequence[Any]] = {}
    if provider is not None:
        builder = getattr(provider, "programs_for", None)
        if callable(builder):
            try:
                raw = builder(items, slots, ts)
                if isinstance(raw, Mapping):
                    overrides = raw
            except Exception:
                overrides = {}
    programs: Dict[str, List[Program]] = {}
    for item in items:
        key = str(item.get("key") or "")
        supplied = overrides.get(key) if overrides else None
        row: List[Program] = []
        for index, slot_ts in enumerate(slots):
            value = None
            if isinstance(supplied, (list, tuple)) and index < len(supplied):
                value = supplied[index]
            program = _coerce_program(value, item, slot_ts) if value is not None else None
            if program is None:
                program = placeholder_program(item, slot_ts, ts, slot_index=index)
            row.append(program)
        programs[key] = row
    return {"slots": slots, "programs": programs}


def current_program(
    item: Mapping[str, Any],
    now_ts: Optional[float] = None,
    provider: Optional[Any] = None,
) -> Program:
    """Return the current half-hour program for one item."""
    schedule = build_guide_schedule([item], 1, now_ts, provider=provider)
    key = str(item.get("key") or "")
    return schedule["programs"][key][0]


def program_status_text(program: Program, slot_index: int = 0) -> str:
    """Human-readable status line for the selected-program info panel."""
    bits = ["Verified schedule" if program.actual else "Estimated schedule", f"{int(program.duration_minutes)} min"]
    bits.append("NOW" if int(slot_index) == 0 else "UPCOMING")
    if program.status:
        bits.append(program.status.upper())
    return " · ".join(bits)

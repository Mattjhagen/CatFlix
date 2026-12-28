"""Shared MattFlix Daily Briefing reader (CH 97 and CH 98).

This module reads the approved private data contract in ``catflix-tasks``:
optional ``appointments`` in ``tasks.json`` and the separate ``weather.json``.
It renders only verified data, never invents travel estimates or forecasts,
fails closed on malformed input, and keeps addresses/credentials in the private
files.  All helpers are pure standard-library code.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple

DEFAULT_ARRIVAL_BUFFER_MIN = 10
DEFAULT_REMINDER_MINUTES = (30, 15, 5)
TRAVEL_STALE_HOURS = 3
WEATHER_STALE_HOURS = 3
MAX_FORECAST_DAYS = 5
DEFAULT_SETTINGS_PATH = os.path.join("~", ".config", "catflix", "settings.json")

_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_TOKEN_RE = re.compile(r"[a-z0-9]+")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


# ---------------------------------------------------------------------------
# Small parsing and text helpers
# ---------------------------------------------------------------------------


def _clean(value: Any, limit: int = 240) -> str:
    if value is None:
        return ""
    text = _CONTROL_RE.sub("", str(value)).replace("\r", " ").replace("\n", " ").strip()
    return text[:limit]


def parse_iso_dt(value: Any, require_offset: bool = True) -> Optional[datetime]:
    """Parse an ISO datetime (or date) safely.  Return None when invalid."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        if require_offset:
            return None
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def parse_date(value: Any) -> Optional[date]:
    if not isinstance(value, str) or not _DATE_RE.match(value.strip()):
        return None
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        return None


def _number(value: Any) -> Optional[float]:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if value != value or value in (float("inf"), float("-inf")):
        return None
    return float(value)


def _clock(dt: datetime) -> str:
    """Return a readable local clock time in the datetime's own offset."""
    try:
        return dt.strftime("%I:%M %p").lstrip("0")
    except (ValueError, AttributeError):
        return ""


def _join(parts: Sequence[str], ascii_only: bool = False) -> str:
    sep = " | " if ascii_only else " · "
    return sep.join(p for p in parts if p)


def _now(now: Optional[datetime]) -> datetime:
    if now is None:
        return datetime.now(timezone.utc)
    if now.tzinfo is None:
        return now.replace(tzinfo=timezone.utc)
    return now


# ---------------------------------------------------------------------------
# Appointments, travel, deduplication and privacy
# ---------------------------------------------------------------------------


def caldav_event_id(title: str, start_iso: str, location: str) -> str:
    """Deterministic stable id for an in-memory CalDAV fallback appointment."""
    def norm(value: str) -> str:
        return re.sub(r"\s+", " ", _TOKEN_RE.sub(" ", _clean(value).lower())).strip()

    raw = f"{norm(title)}|{_clean(start_iso)}|{norm(location)}".encode("utf-8")
    return "caldav-" + hashlib.sha256(raw).hexdigest()[:12]


def _norm_text(value: Any) -> str:
    text = _clean(value).lower()
    text = re.sub(r"^(appointment|appt)\s*:?\s*", "", text)
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _location_matches(left: str, right: str) -> bool:
    a, b = _norm_text(left), _norm_text(right)
    if not a or not b:
        return True  # either side empty counts as a match
    if a == b:
        return True
    ta, tb = a.split(), b.split()
    # Street number + first street-name token (for example "123 example").
    if ta and tb and ta[0].isdigit() and tb[0].isdigit():
        if ta[0] == tb[0] and len(ta) > 1 and len(tb) > 1 and ta[1] == tb[1]:
            return True
    stop = {"the", "and", "of", "at", "in", "on", "st", "street", "ave", "avenue", "rd", "road", "ne", "nw", "se", "sw"}
    sig_a = {t for t in ta if len(t) > 1 and t not in stop}
    sig_b = {t for t in tb if len(t) > 1 and t not in stop}
    return len(sig_a & sig_b) >= 2


def _same_appointment(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    if _norm_text(a["title"]) != _norm_text(b["title"]):
        return False
    if abs((a["start"] - b["start"]).total_seconds()) > 15 * 60:
        return False
    loc_a = " ".join(x for x in (a.get("location_name", ""), a.get("address", "")) if x)
    loc_b = " ".join(x for x in (b.get("location_name", ""), b.get("address", "")) if x)
    return _location_matches(loc_a, loc_b)


def _normalise_travel(
    raw: Any,
    kind: str,
    address_verified: bool,
    start: datetime,
    arrival_buffer: float,
) -> Optional[Dict[str, Any]]:
    """Return only fully verified travel; never infer or repair missing data."""
    if not isinstance(raw, dict) or kind != "in_person" or not address_verified:
        return None
    estimate_kind = _clean(raw.get("estimate_kind"), 20).lower()
    if estimate_kind not in ("basic", "traffic_aware"):
        return None
    routing_source = _clean(raw.get("routing_source"), 120)
    if not routing_source:
        return None
    routed_at = parse_iso_dt(raw.get("routed_at"))
    depart_by = parse_iso_dt(raw.get("depart_by"))
    if routed_at is None or depart_by is None:
        return None
    distance = _number(raw.get("distance_mi"))
    duration = _number(raw.get("duration_min"))
    if distance is None or duration is None or distance < 0 or duration < 0:
        return None
    if depart_by > start:
        return None
    traffic_raw = raw.get("traffic")
    if estimate_kind == "basic":
        if traffic_raw is not None:
            return None  # basic estimates must never claim live traffic
        traffic = None
    else:
        if not isinstance(traffic_raw, dict):
            return None
        delay = _number(traffic_raw.get("delay_min"))
        summary = _clean(traffic_raw.get("summary"), 120)
        if delay is None or delay < 0 or not summary:
            return None
        traffic = {"delay_min": delay, "summary": summary}
    buffer_value = _number(raw.get("arrival_buffer_min"))
    if buffer_value is None or buffer_value < 0:
        buffer_value = arrival_buffer
    return {
        "from_label": _clean(raw.get("from_label"), 80) or "Home",
        "distance_mi": round(distance, 1),
        "duration_min": round(duration),
        "depart_by": depart_by,
        "depart_by_iso": depart_by.isoformat(),
        "arrival_buffer_min": buffer_value,
        "estimate_kind": estimate_kind,
        "traffic": traffic,
        "routing_source": routing_source,
        "routed_at": routed_at,
        "routed_at_iso": routed_at.isoformat(),
    }


def _normalise_reminders(raw: Any, has_travel: bool, reminders_present: bool) -> List[int]:
    if not has_travel:
        return []
    if not reminders_present:
        return list(DEFAULT_REMINDER_MINUTES)
    if not isinstance(raw, list):
        return list(DEFAULT_REMINDER_MINUTES)
    out: List[int] = []
    for item in raw:
        number = _number(item.get("minutes_before_departure")) if isinstance(item, dict) else None
        if number is None or number <= 0 or number > 24 * 60:
            continue
        minutes = int(round(number))
        if minutes not in out:
            out.append(minutes)
    return sorted(out, reverse=True)


def normalise_appointments(
    raw_items: Any,
    now: Optional[datetime] = None,
    extra_caldav: Optional[Sequence[Any]] = None,
) -> List[Dict[str, Any]]:
    """Parse, validate, deduplicate, remove past items and sort appointments.

    Malformed entries are skipped.  Muse entries win over matching CalDAV
    fallback entries.  A missing/empty list returns ``[]``.
    """
    now_dt = _now(now)
    items: List[Dict[str, Any]] = []
    combined: List[Any] = []
    if isinstance(raw_items, list):
        combined.extend(raw_items)
    if isinstance(extra_caldav, list):
        combined.extend(extra_caldav)
    for raw in combined:
        if not isinstance(raw, dict):
            continue
        appt_id = _clean(raw.get("id"), 120)
        title = _clean(raw.get("title"), 160)
        start = parse_iso_dt(raw.get("start"))
        if not appt_id or not title or start is None:
            continue
        source = _clean(raw.get("source", "muse"), 20).lower() or "muse"
        if source not in ("muse", "caldav"):
            continue
        end_raw = raw.get("end")
        end = parse_iso_dt(end_raw) if end_raw not in (None, "") else None
        if end_raw not in (None, "") and end is None:
            continue
        kind = _clean(raw.get("kind", "unknown"), 20).lower() or "unknown"
        if kind not in ("in_person", "virtual", "phone", "unknown"):
            kind = "unknown"
        address = _clean(raw.get("address"), 240) or None
        address_verified = raw.get("address_verified") is True
        buffer_value = _number(raw.get("arrival_buffer_min"))
        if buffer_value is None or buffer_value < 0:
            buffer_value = float(DEFAULT_ARRIVAL_BUFFER_MIN)
        travel = _normalise_travel(raw.get("travel"), kind, address_verified, start, buffer_value)
        reminders = _normalise_reminders(raw.get("reminders"), travel is not None, "reminders" in raw)
        items.append({
            "id": appt_id,
            "source": source,
            "title": title,
            "start": start,
            "start_iso": start.isoformat(),
            "end": end,
            "end_iso": end.isoformat() if end else None,
            "kind": kind,
            "location_name": _clean(raw.get("location_name"), 120),
            "address": address,
            "address_verified": address_verified,
            "arrival_buffer_min": buffer_value,
            "travel": travel,
            "reminders": reminders,
        })

    muse = [a for a in items if a["source"] == "muse"]
    caldav = [a for a in items if a["source"] == "caldav"]
    kept: List[Dict[str, Any]] = list(muse)
    for candidate in caldav:
        if any(_same_appointment(candidate, existing) for existing in muse):
            continue
        if any(candidate["id"] == existing["id"] for existing in kept):
            continue
        kept.append(candidate)

    upcoming: List[Dict[str, Any]] = []
    for appt in kept:
        end = appt["end"] or (appt["start"] + timedelta(hours=1))
        if end <= now_dt:
            continue
        upcoming.append(appt)
    upcoming.sort(key=lambda a: a["start"])
    return upcoming


def load_appointments(tasks_path: str, now: Optional[datetime] = None) -> List[Dict[str, Any]]:
    """Read optional appointments from a private tasks.json.  Never raises."""
    try:
        with open(tasks_path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return []
    if isinstance(data, dict):
        return normalise_appointments(data.get("appointments"), now=now)
    return []


def privacy_enabled(
    env: Optional[Dict[str, str]] = None,
    settings_path: Optional[str] = None,
) -> bool:
    """Read CATFLIX_PRIVACY or machine-local settings.json privacy_mode."""
    env = os.environ if env is None else env
    raw = (env.get("CATFLIX_PRIVACY") or "").strip().lower()
    if raw in ("1", "true", "yes", "on"):
        return True
    if raw in ("0", "false", "no", "off"):
        return False
    path = os.path.expanduser(settings_path or DEFAULT_SETTINGS_PATH)
    try:
        with open(path, "r", encoding="utf-8") as handle:
            settings = json.load(handle)
    except (OSError, ValueError):
        return False
    return isinstance(settings, dict) and settings.get("privacy_mode") is True


def display_title(appt: Dict[str, Any], privacy: bool = False) -> str:
    if privacy:
        return f"Appointment {_clock(appt['start'])}".strip()
    return appt["title"]


def display_location(appt: Dict[str, Any], privacy: bool = False) -> str:
    if privacy:
        return ""
    # Full addresses stay private; the default display uses the location name only.
    return appt.get("location_name") or ""


def travel_is_stale(travel: Dict[str, Any], now: Optional[datetime] = None) -> bool:
    now_dt = _now(now)
    routed_at = travel.get("routed_at")
    depart_by = travel.get("depart_by")
    if not isinstance(routed_at, datetime) or not isinstance(depart_by, datetime):
        return True
    limit = timedelta(hours=TRAVEL_STALE_HOURS)
    return (now_dt - routed_at) > limit or (depart_by - routed_at) > limit


def travel_estimate_label(travel: Dict[str, Any]) -> str:
    source = _clean(travel.get("routing_source"), 80)
    short_source = source.split("(")[0].strip() or source
    if travel.get("estimate_kind") == "basic":
        return f"{short_source} basic estimate, no live traffic"
    traffic = travel.get("traffic") or {}
    delay = traffic.get("delay_min")
    label = f"{short_source} live traffic"
    if delay:
        label += f" (+{int(delay)} min)" if float(delay).is_integer() else f" (+{delay} min)"
    return label


def format_travel(
    travel: Optional[Dict[str, Any]],
    now: Optional[datetime] = None,
    ascii_only: bool = False,
    compact: bool = False,
) -> str:
    """Format verified travel including source, kind, timestamp and stale flag."""
    if not travel:
        return ""
    parts = [
        f"leave {_clock(travel['depart_by'])}",
        f"{float(travel['distance_mi']):.1f} mi",
        f"{int(round(float(travel['duration_min'])))} min",
        travel_estimate_label(travel),
    ]
    if not compact:
        if travel.get("from_label"):
            parts.insert(1, f"from {travel['from_label']}")
        parts.append(travel_route_stamp(travel, now=now, ascii_only=ascii_only))
    return _join(parts, ascii_only)


def travel_route_stamp(
    travel: Dict[str, Any],
    now: Optional[datetime] = None,
    ascii_only: bool = False,
) -> str:
    """Return the routing timestamp and stale marker for a second display line."""
    if not travel:
        return ""
    bits = [f"routed {_clock(travel['routed_at'])}"]
    if travel_is_stale(travel, now):
        bits.append("STALE")
    return _join(bits, ascii_only)


def travel_status(
    appt: Dict[str, Any],
    now: Optional[datetime] = None,
    ascii_only: bool = False,
) -> str:
    """Return verified travel text, or a clear unavailable state."""
    kind = appt.get("kind", "unknown")
    if kind in ("virtual", "phone"):
        return "no travel needed"
    if kind != "in_person":
        return "travel estimate unavailable"
    if not appt.get("address_verified") and not appt.get("travel"):
        return "address unverified - no travel estimate" if ascii_only else "address unverified · no travel estimate"
    if appt.get("travel"):
        return format_travel(appt["travel"], now=now, ascii_only=ascii_only, compact=True)
    return "travel estimate unavailable"


def appointment_line(
    appt: Dict[str, Any],
    privacy: bool = False,
    now: Optional[datetime] = None,
    ascii_only: bool = False,
    with_travel: bool = True,
) -> str:
    title = display_title(appt, privacy)
    location = display_location(appt, privacy)
    sep = " | " if ascii_only else " · "
    left = f"{_clock(appt['start'])}  {title}"
    if location:
        left += f" @ {location}"
    if not with_travel:
        return left
    travel = travel_status(appt, now=now, ascii_only=ascii_only)
    return left + sep + travel if travel else left


def up_next_line(
    appointments: Sequence[Dict[str, Any]],
    privacy: bool = False,
    now: Optional[datetime] = None,
    ascii_only: bool = False,
) -> str:
    if not appointments:
        return "UP NEXT: No appointments today"
    appt = appointments[0]
    return "UP NEXT: " + appointment_line(appt, privacy=privacy, now=now, ascii_only=ascii_only)


# ---------------------------------------------------------------------------
# Departure reminders (30 / 15 / 5)
# ---------------------------------------------------------------------------


def active_reminder(
    appointments: Sequence[Dict[str, Any]],
    now: Optional[datetime] = None,
) -> Optional[Dict[str, Any]]:
    """Return the most urgent active departure reminder, or None."""
    now_dt = _now(now)
    best: Optional[Dict[str, Any]] = None
    for appt in appointments:
        travel = appt.get("travel")
        if not travel:
            continue
        depart = travel.get("depart_by")
        if not isinstance(depart, datetime):
            continue
        if now_dt >= depart:
            continue
        for raw_minutes in appt.get("reminders") or []:
            minutes = int(raw_minutes)
            threshold_time = depart - timedelta(minutes=minutes)
            if now_dt < threshold_time:
                continue
            candidate = {
                "appointment": appt,
                "minutes_before": minutes,
                "depart_by": depart,
                "minutes_until_depart": max(0, int((depart - now_dt).total_seconds() // 60)),
                "level": "banner" if minutes <= 5 else ("lower_third" if minutes <= 15 else "ticker"),
            }
            if best is None or minutes < best["minutes_before"] or (
                minutes == best["minutes_before"] and depart < best["depart_by"]
            ):
                best = candidate
    return best


def reminder_text(
    reminder: Dict[str, Any],
    privacy: bool = False,
    ascii_only: bool = False,
) -> str:
    minutes = int(reminder["minutes_before"])
    if privacy:
        return f"LEAVE IN {minutes} MIN"
    appt = reminder["appointment"]
    title = appt["title"]
    depart = _clock(reminder["depart_by"])
    dash = " - " if ascii_only else " — "
    return f"LEAVE IN {minutes} MIN{dash}{title}, depart {depart}"


def reminder_bell_enabled(env: Optional[Dict[str, str]] = None) -> bool:
    env = os.environ if env is None else env
    return (env.get("CATFLIX_REMINDER_BELL") or "").strip().lower() in ("1", "true", "yes", "on")


# ---------------------------------------------------------------------------
# Weather (separate weather.json, National Weather Service contract)
# ---------------------------------------------------------------------------


def resolve_weather_path(tasks_path: Optional[str] = None, env: Optional[Dict[str, str]] = None) -> str:
    env = os.environ if env is None else env
    explicit = (env.get("CATFLIX_WEATHER_FILE") or "").strip()
    if explicit:
        return os.path.expanduser(explicit)
    if tasks_path:
        return os.path.join(os.path.dirname(os.path.abspath(os.path.expanduser(tasks_path))), "weather.json")
    explicit_tasks = (env.get("CATFLIX_TASKS_FILE") or "").strip()
    if explicit_tasks:
        return os.path.join(os.path.dirname(os.path.abspath(os.path.expanduser(explicit_tasks))), "weather.json")
    repo = (env.get("CATFLIX_TASKS_REPO") or "").strip() or os.path.join("~", ".local", "share", "catflix-tasks")
    return os.path.join(os.path.expanduser(repo), "weather.json")


def _flag_entry(raw: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(raw, dict):
        return None
    high = _number(raw.get("high_f"))
    low = _number(raw.get("low_f"))
    if high is None or low is None:
        return None
    precip = raw.get("precip_chance_pct")
    precip_value: Optional[float] = None
    if precip is not None:
        precip_value = _number(precip)
        if precip_value is None or precip_value < 0 or precip_value > 100:
            return None
    summary = _clean(raw.get("summary"), 120)
    return {
        "high_f": round(high),
        "low_f": round(low),
        "precip_chance_pct": int(round(precip_value)) if precip_value is not None else None,
        "summary": summary,
    }


def _empty_weather(status: str) -> Dict[str, Any]:
    return {
        "status": status, "valid": False, "stale": False,
        "source": "", "zone_label": "", "generated_at": None,
        "generated_at_text": "", "current": None, "today": None,
        "tomorrow": None, "forecast": [], "alerts": [], "error": "",
    }


def load_weather(weather_path: str, now: Optional[datetime] = None) -> Dict[str, Any]:
    """Load and validate private weather.json.  Never raises or fabricates."""
    now_dt = _now(now)
    try:
        with open(weather_path, "r", encoding="utf-8") as handle:
            raw = json.load(handle)
    except FileNotFoundError:
        return _empty_weather("missing")
    except (OSError, ValueError):
        result = _empty_weather("malformed")
        result["error"] = "weather file unreadable or invalid"
        return result
    if not isinstance(raw, dict):
        return _empty_weather("malformed")
    generated = parse_iso_dt(raw.get("generated_at"))
    source = _clean(raw.get("source"), 120)
    zone = _clean(raw.get("zone_label"), 80)
    if generated is None or not source:
        return _empty_weather("malformed")

    current_raw = raw.get("current")
    current: Optional[Dict[str, Any]] = None
    if current_raw is not None:
        if not isinstance(current_raw, dict):
            return _empty_weather("malformed")
        temp = _number(current_raw.get("temp_f"))
        if temp is None:
            return _empty_weather("malformed")
        observed = parse_iso_dt(current_raw.get("observed_at")) if current_raw.get("observed_at") else None
        if current_raw.get("observed_at") and observed is None:
            return _empty_weather("malformed")
        current = {
            "temp_f": round(temp),
            "conditions": _clean(current_raw.get("conditions"), 100),
            "wind": _clean(current_raw.get("wind"), 60),
            "observed_at": observed,
            "station": _clean(current_raw.get("station"), 20),
        }

    today = _flag_entry(raw["today"]) if raw.get("today") is not None else None
    tomorrow = _flag_entry(raw["tomorrow"]) if raw.get("tomorrow") is not None else None
    if raw.get("today") is not None and today is None:
        return _empty_weather("malformed")
    if raw.get("tomorrow") is not None and tomorrow is None:
        return _empty_weather("malformed")

    forecast: List[Dict[str, Any]] = []
    if raw.get("forecast") is not None:
        if not isinstance(raw["forecast"], list):
            return _empty_weather("malformed")
        seen_dates = set()
        for item in raw["forecast"]:
            if not isinstance(item, dict):
                return _empty_weather("malformed")
            day_date = parse_date(item.get("date"))
            entry = _flag_entry(item)
            if day_date is None or entry is None or day_date.isoformat() in seen_dates:
                return _empty_weather("malformed")
            seen_dates.add(day_date.isoformat())
            entry["date"] = day_date.isoformat()
            entry["label"] = day_date.strftime("%a")
            forecast.append(entry)
        forecast.sort(key=lambda d: d["date"])
        forecast = forecast[:MAX_FORECAST_DAYS]

    alerts: List[Dict[str, Any]] = []
    if raw.get("alerts") is not None:
        if not isinstance(raw["alerts"], list):
            return _empty_weather("malformed")
        for item in raw["alerts"]:
            if not isinstance(item, dict):
                continue
            alert_id = _clean(item.get("id"), 120)
            headline = _clean(item.get("headline"), 160) or _clean(item.get("event"), 120)
            expires = parse_iso_dt(item.get("expires"))
            if not alert_id or not headline or expires is None:
                continue
            if expires <= now_dt:
                continue  # expired alerts never display
            alerts.append({
                "id": alert_id,
                "event": _clean(item.get("event"), 120),
                "headline": headline,
                "severity": _clean(item.get("severity"), 40),
                "expires": expires,
            })

    if current is None and today is None and tomorrow is None and not forecast:
        result = _empty_weather("empty")
        result.update(source=source, zone_label=zone, generated_at=generated,
                      generated_at_text=_clock(generated), stale=(now_dt - generated) > timedelta(hours=WEATHER_STALE_HOURS))
        return result

    stale = (now_dt - generated) > timedelta(hours=WEATHER_STALE_HOURS)
    result = {
        "status": "ok", "valid": True, "stale": stale,
        "source": source, "zone_label": zone,
        "generated_at": generated, "generated_at_text": _clock(generated),
        "current": current, "today": today, "tomorrow": tomorrow,
        "forecast": forecast, "alerts": alerts, "error": "",
    }
    return result


def weather_days(weather: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Return up to five forecast rows from explicit forecast or today/tomorrow."""
    if not weather or not weather.get("valid"):
        return []
    if weather.get("forecast"):
        return list(weather["forecast"])[:MAX_FORECAST_DAYS]
    days: List[Dict[str, Any]] = []
    if weather.get("today"):
        days.append(dict(weather["today"], label="Today", date=""))
    if weather.get("tomorrow"):
        days.append(dict(weather["tomorrow"], label="Tomorrow", date=""))
    return days


def weather_current_text(weather: Dict[str, Any], ascii_only: bool = False) -> str:
    if not weather or not weather.get("valid") or not weather.get("current"):
        if weather and weather.get("status") == "stale":
            return "WEATHER UNAVAILABLE"
        return "WEATHER UNAVAILABLE"
    current = weather["current"]
    degree = "F" if ascii_only else "°F"
    line = f"{current['temp_f']}{degree} {current['conditions']}".strip()
    if current.get("wind"):
        line += f", {current['wind']}"
    return line


def weather_summary_text(
    weather: Dict[str, Any],
    now: Optional[datetime] = None,
    ascii_only: bool = False,
) -> str:
    if not weather or not weather.get("valid"):
        status = (weather or {}).get("status", "missing")
        if status == "empty":
            return "Weather unavailable - no forecast data"
        return "Weather unavailable"
    parts: List[str] = []
    current = weather.get("current")
    if current:
        parts.append(weather_current_text(weather, ascii_only=ascii_only))
    today = weather.get("today")
    if today:
        parts.append(
            f"Today hi {today['high_f']} / lo {today['low_f']}"
            + (f", {today['precip_chance_pct']}% precip" if today.get("precip_chance_pct") is not None else "")
            + (f", {today['summary']}" if today.get("summary") else "")
        )
    if weather.get("stale"):
        parts.append(weather_stale_text(weather))
    return _join(parts, ascii_only=ascii_only)


def weather_stale_text(weather: Dict[str, Any], now: Optional[datetime] = None) -> str:
    if not weather or not weather.get("valid"):
        return ""
    if not weather.get("stale"):
        return ""
    generated_text = weather.get("generated_at_text") or _clock(weather.get("generated_at"))
    return f"weather as of {generated_text}".strip()


def weather_ticker_text(
    weather: Dict[str, Any],
    now: Optional[datetime] = None,
    ascii_only: bool = False,
) -> str:
    if not weather or not weather.get("valid"):
        status = (weather or {}).get("status", "missing")
        return "Weather unavailable" if status != "empty" else "No weather forecast"
    bits: List[str] = []
    current = weather.get("current")
    if current:
        bits.append(weather_current_text(weather, ascii_only=ascii_only))
    today = weather.get("today")
    if today:
        text = f"Today hi {today['high_f']} / lo {today['low_f']}"
        if today.get("precip_chance_pct") is not None:
            text += f", {today['precip_chance_pct']}% precip"
        bits.append(text)
    if weather.get("stale"):
        bits.append(weather_stale_text(weather))
    for alert in weather.get("alerts", [])[:2]:
        bits.append(f"ALERT: {alert['headline']}")
    return _join(bits, ascii_only=ascii_only)

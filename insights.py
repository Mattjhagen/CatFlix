"""Read-only reader for the private catflix-insights editorial controls.

This module only reads three JSON files from a private checkout outside the
public MattFlix repository:

    editorial/preferences.json
    sources/chatgpt.json
    sources/muse.json

It validates them strictly with the Python standard library, applies owner
approval, expiry, revocation, topic exclusions and privacy defenses, then ranks
already-retrieved public news stories locally. It never performs network I/O,
never writes files, never exports conversations, and never turns insights into
search queries. Missing, malformed or disabled controls fail closed to
unpersonalized news. Private data is never logged.
"""

from __future__ import annotations

import json
import math
import os
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple
from urllib.parse import urlparse

SOURCES: Tuple[str, ...] = ("chatgpt", "muse")
REQUIRED_EXCLUSIONS: Tuple[str, ...] = (
    "raw-conversations",
    "credentials-and-secrets",
    "health-and-disability",
    "religious-or-political-profiles",
    "financial-and-legal-details",
    "relationships-and-family",
    "precise-location-and-routes",
    "contacts-and-identifiers",
    "calendar-email-and-task-content",
    "third-party-private-data",
    "inferred-sensitive-traits",
)

_ID_RE = re.compile(r"^[a-z][a-z0-9-]{1,63}$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# Defense-in-depth terms for questionable topics. An owner approval is not
# permission to store or use sensitive data; matching entries are excluded.
_SENSITIVE_TERMS: Tuple[str, ...] = (
    "raw conversation", "conversation transcript", "chat history", "chat log",
    "prompt history", "password", "passphrase", "api key", "access token",
    "secret key", "social security", "ssn", "bank account", "credit card",
    "tax return", "medical record", "diagnosis", "medication", "prescription",
    "disability", "therapy", "mental health", "religious belief",
    "political party", "voting record", "divorce", "custody",
    "home address", "street address", "gps", "precise location",
    "phone number", "email address", "contact list", "calendar entry",
    "task list", "third party private", "personality profile",
    "inferred trait",
)


class InsightsValidationError(ValueError):
    """A safe validation error; the message never includes private content."""


@dataclass(frozen=True)
class InsightsSnapshot:
    """Validated, in-memory view of the private insights checkout."""

    valid: bool = False
    enabled: bool = False
    status: str = "missing"
    reason: str = "missing"
    preferences: Optional[Dict[str, Any]] = None
    entries: Tuple[Dict[str, Any], ...] = ()
    loaded_at: Optional[datetime] = None
    today: Optional[date] = None

    @property
    def preferences_valid(self) -> bool:
        return self.preferences is not None


def _falseish_env(name: str) -> bool:
    value = os.environ.get(name, "").strip().lower()
    return value in ("", "0", "false", "no", "off")


def _utc(value: Optional[datetime]) -> datetime:
    if value is None:
        return datetime.now(timezone.utc)
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _is_bool(value: Any) -> bool:
    return isinstance(value, bool)


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _valid_date(value: Any) -> bool:
    if not isinstance(value, str) or not _DATE_RE.match(value):
        return False
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return False
    return parsed.isoformat() == value


def _parse_date(value: str) -> date:
    return date.fromisoformat(value)


def _safe_text(value: Any, *, allow_empty: bool = False, max_len: Optional[int] = None) -> bool:
    if not isinstance(value, str):
        return False
    if value != value.strip():
        return False
    if not value:
        return allow_empty
    if max_len is not None and len(value) > max_len:
        return False
    for char in value:
        if char in "\r\n\t":
            return False
        if ord(char) < 32 or ord(char) == 127:
            return False
        if unicodedata.category(char) in ("Cc", "Cf", "Cs", "Zl", "Zp"):
            return False
    return True


def _exact_object(value: Any, required: Iterable[str]) -> Dict[str, Any]:
    if not isinstance(value, dict):
        raise InsightsValidationError("object_invalid")
    expected = set(required)
    if set(value.keys()) != expected:
        raise InsightsValidationError("object_keys_invalid")
    return value


def _unique_list(value: Any, *, max_items: Optional[int] = None) -> List[Any]:
    if not isinstance(value, list):
        raise InsightsValidationError("list_invalid")
    if max_items is not None and len(value) > max_items:
        raise InsightsValidationError("list_too_long")
    seen = set()
    for item in value:
        if item in seen:
            raise InsightsValidationError("list_duplicate")
        seen.add(item)
    return value


def validate_preferences(doc: Any) -> Dict[str, Any]:
    """Strictly validate editorial/preferences.json against schema v1."""
    top = _exact_object(doc, (
        "schema_version", "enabled", "personalization", "privacy", "news", "weather",
    ))
    if not _is_int(top["schema_version"]) or top["schema_version"] != 1:
        raise InsightsValidationError("preferences_version_invalid")
    if not _is_bool(top["enabled"]):
        raise InsightsValidationError("preferences_enabled_invalid")

    personal = _exact_object(top["personalization"], (
        "approved_only", "require_expiration", "max_personalized_fraction",
        "allowed_sources", "excluded_topics",
    ))
    if personal["approved_only"] is not True or personal["require_expiration"] is not True:
        raise InsightsValidationError("personalization_flags_invalid")
    fraction = personal["max_personalized_fraction"]
    if not _is_number(fraction) or not (0 <= float(fraction) <= 0.5):
        raise InsightsValidationError("personalization_fraction_invalid")
    allowed = _unique_list(personal["allowed_sources"])
    for source in allowed:
        if source not in SOURCES:
            raise InsightsValidationError("personalization_source_invalid")
    excluded = _unique_list(personal["excluded_topics"])
    for topic in excluded:
        if not isinstance(topic, str) or not _ID_RE.match(topic):
            raise InsightsValidationError("personalization_topic_invalid")

    privacy = _exact_object(top["privacy"], (
        "excluded_categories", "allow_raw_conversations", "allow_sensitive_inference",
        "allow_external_profile_export", "allow_public_repo_export",
        "allow_household_private_details",
    ))
    categories = _unique_list(privacy["excluded_categories"])
    for category in categories:
        if not isinstance(category, str) or not category.strip():
            raise InsightsValidationError("privacy_category_invalid")
        if not _safe_text(category):
            raise InsightsValidationError("privacy_category_invalid")
    for required in REQUIRED_EXCLUSIONS:
        if required not in categories:
            raise InsightsValidationError("privacy_exclusion_missing")
    for flag in (
        "allow_raw_conversations", "allow_sensitive_inference",
        "allow_external_profile_export", "allow_public_repo_export",
        "allow_household_private_details",
    ):
        if privacy[flag] is not False:
            raise InsightsValidationError("privacy_flag_invalid")

    news = _exact_object(top["news"], (
        "max_age_hours", "require_source_url", "require_published_at",
        "separate_fact_and_analysis", "deduplicate", "fallback",
    ))
    if not _is_int(news["max_age_hours"]) or not (1 <= news["max_age_hours"] <= 168):
        raise InsightsValidationError("news_age_invalid")
    for flag in ("require_source_url", "require_published_at", "separate_fact_and_analysis", "deduplicate"):
        if news[flag] is not True:
            raise InsightsValidationError("news_flag_invalid")
    if news["fallback"] != "unpersonalized":
        raise InsightsValidationError("news_fallback_invalid")

    weather = _exact_object(top["weather"], (
        "enabled", "location_source", "require_observed_or_forecast_at",
    ))
    if not _is_bool(weather["enabled"]):
        raise InsightsValidationError("weather_enabled_invalid")
    if weather["location_source"] != "existing-local-config":
        raise InsightsValidationError("weather_location_source_invalid")
    if weather["require_observed_or_forecast_at"] is not True:
        raise InsightsValidationError("weather_timestamp_required")

    return top


def validate_source_document(doc: Any, expected_source: str) -> Dict[str, Any]:
    """Strictly validate sources/<source>.json against schema v1."""
    if expected_source not in SOURCES:
        raise InsightsValidationError("source_name_invalid")
    top = _exact_object(doc, ("schema_version", "source", "updated_on", "insights"))
    if not _is_int(top["schema_version"]) or top["schema_version"] != 1:
        raise InsightsValidationError("source_version_invalid")
    if top["source"] != expected_source:
        raise InsightsValidationError("source_id_invalid")
    if not _valid_date(top["updated_on"]):
        raise InsightsValidationError("source_updated_on_invalid")
    if not isinstance(top["insights"], list) or len(top["insights"]) > 100:
        raise InsightsValidationError("insights_list_invalid")

    seen_ids = set()
    for raw in top["insights"]:
        entry = _exact_object(raw, ("id", "topic", "label", "keywords", "approval"))
        if not isinstance(entry["id"], str) or not _ID_RE.match(entry["id"]):
            raise InsightsValidationError("insight_id_invalid")
        if entry["id"] in seen_ids:
            raise InsightsValidationError("insight_id_duplicate")
        seen_ids.add(entry["id"])
        if not isinstance(entry["topic"], str) or not _ID_RE.match(entry["topic"]):
            raise InsightsValidationError("insight_topic_invalid")
        if not _safe_text(entry["label"], max_len=80):
            raise InsightsValidationError("insight_label_invalid")
        keywords = _unique_list(entry["keywords"], max_items=8)
        for keyword in keywords:
            if not isinstance(keyword, str) or not _safe_text(keyword, max_len=60):
                raise InsightsValidationError("insight_keyword_invalid")

        approval = _exact_object(entry["approval"], (
            "status", "approved_by", "approved_on", "expires_on",
        ))
        status = approval["status"]
        if status not in ("pending", "approved", "revoked"):
            raise InsightsValidationError("approval_status_invalid")
        approved_by = approval["approved_by"]
        if approved_by not in ("owner", None):
            raise InsightsValidationError("approval_owner_invalid")
        approved_on = approval["approved_on"]
        expires_on = approval["expires_on"]
        if approved_on is not None and not _valid_date(approved_on):
            raise InsightsValidationError("approval_date_invalid")
        if expires_on is not None and not _valid_date(expires_on):
            raise InsightsValidationError("approval_date_invalid")
        if (approved_on is None) != (expires_on is None):
            raise InsightsValidationError("approval_range_incomplete")
        if approved_on is not None and expires_on is not None:
            if _parse_date(expires_on) <= _parse_date(approved_on):
                raise InsightsValidationError("approval_range_invalid")

        if status == "approved":
            if approved_by != "owner" or approved_on is None or expires_on is None:
                raise InsightsValidationError("approval_incomplete")
        elif status == "pending":
            if approved_by is not None or approved_on is not None or expires_on is not None:
                raise InsightsValidationError("pending_approval_not_empty")
        else:  # revoked
            if approved_by is not None and (approved_on is None or expires_on is None):
                raise InsightsValidationError("revoked_approval_incomplete")

    return top


def _sensitive_topic(entry: Dict[str, Any]) -> bool:
    text = " ".join([entry.get("label", "")] + list(entry.get("keywords", []))).casefold()
    # Normalize punctuation to single spaces for simple phrase matching.
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return any(re.search(r"(?:^| )" + re.escape(term.casefold()) + r"(?: |$)", text)
               for term in _SENSITIVE_TERMS)


def _read_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _load_source(path: Path, source_name: str) -> List[Dict[str, Any]]:
    doc = validate_source_document(_read_json(path), source_name)
    entries = []
    for raw in doc["insights"]:
        entry = dict(raw)
        entry["approval"] = dict(raw["approval"])
        entry["source"] = source_name
        entries.append(entry)
    return entries


def resolve_insights_dir(insights_dir: Optional[str] = None) -> Path:
    raw = insights_dir
    if raw is None:
        raw = os.environ.get("CATFLIX_INSIGHTS_DIR") or "~/.local/share/catflix-insights"
    return Path(raw).expanduser()


def load_insights(
    insights_dir: Optional[str] = None,
    now: Optional[datetime] = None,
    today: Optional[date] = None,
) -> InsightsSnapshot:
    """Load and validate the private editorial checkout.

    Any missing or malformed required file disables personalization and leaves
    preferences unavailable, so callers fail closed to unpersonalized news.
    A valid preferences file with ``enabled: false`` is reported as disabled
    while keeping its public-news controls available.
    """
    now_dt = _utc(now)
    day = today or now_dt.date()
    if not _falseish_env("CATFLIX_INSIGHTS_DISABLED"):
        return InsightsSnapshot(
            valid=False, enabled=False, status="disabled", reason="disabled_by_env",
            loaded_at=now_dt, today=day,
        )
    root = resolve_insights_dir(insights_dir)
    prefs_path = root / "editorial" / "preferences.json"
    try:
        prefs = validate_preferences(_read_json(prefs_path))
    except FileNotFoundError:
        return InsightsSnapshot(
            valid=False, enabled=False, status="missing", reason="missing_preferences",
            loaded_at=now_dt, today=day,
        )
    except (OSError, ValueError, TypeError, json.JSONDecodeError, InsightsValidationError) as exc:
        reason = "malformed_preferences" if isinstance(exc, InsightsValidationError) else "preferences_unreadable"
        return InsightsSnapshot(
            valid=False, enabled=False, status="malformed", reason=reason,
            loaded_at=now_dt, today=day,
        )

    entries: List[Dict[str, Any]] = []
    for source_name in SOURCES:
        path = root / "sources" / f"{source_name}.json"
        try:
            entries.extend(_load_source(path, source_name))
        except FileNotFoundError:
            return InsightsSnapshot(
                valid=False, enabled=False, status="missing", reason="missing_source",
                preferences=prefs, entries=(), loaded_at=now_dt, today=day,
            )
        except (OSError, ValueError, TypeError, json.JSONDecodeError, InsightsValidationError) as exc:
            reason = "malformed_source" if isinstance(exc, InsightsValidationError) else "source_unreadable"
            return InsightsSnapshot(
                valid=False, enabled=False, status="malformed", reason=reason,
                preferences=prefs, entries=(), loaded_at=now_dt, today=day,
            )

    enabled = bool(prefs["enabled"])
    return InsightsSnapshot(
        valid=True,
        enabled=enabled,
        status="ok" if enabled else "disabled",
        reason="ok" if enabled else "disabled_by_preferences",
        preferences=prefs,
        entries=tuple(entries),
        loaded_at=now_dt,
        today=day,
    )


def eligible_topics(
    snapshot: Optional[InsightsSnapshot],
    today: Optional[date] = None,
) -> List[Dict[str, Any]]:
    """Return approved, current, privacy-safe topics, deduplicated by topic."""
    if snapshot is None or not snapshot.valid or not snapshot.enabled or snapshot.preferences is None:
        return []
    day = today or datetime.now(timezone.utc).date()
    day_iso = day.isoformat()
    personal = snapshot.preferences["personalization"]
    allowed_sources = set(personal["allowed_sources"])
    excluded = set(personal["excluded_topics"])
    revoked = {
        entry["topic"] for entry in snapshot.entries
        if entry.get("approval", {}).get("status") == "revoked"
    }
    blocked = excluded | revoked
    by_topic: Dict[str, Dict[str, Any]] = {}
    for entry in snapshot.entries:
        if entry.get("source") not in allowed_sources:
            continue
        approval = entry.get("approval", {})
        status = approval.get("status")
        topic = entry.get("topic")
        if not isinstance(topic, str) or status != "approved":
            continue
        if topic in blocked:
            continue
        if approval.get("approved_by") != "owner":
            continue
        approved_on = approval.get("approved_on")
        expires_on = approval.get("expires_on")
        # Re-check approval/expiry at selection time (UTC calendar days).
        if not approved_on or not expires_on:
            continue
        if not (approved_on <= day_iso < expires_on):
            continue
        if _sensitive_topic(entry):
            continue
        if topic not in by_topic:
            by_topic[topic] = {
                "topic": topic,
                "label": entry["label"],
                "keywords": list(entry["keywords"]),
            }
        else:
            existing = by_topic[topic]
            for keyword in entry["keywords"]:
                if keyword not in existing["keywords"] and len(existing["keywords"]) < 8:
                    existing["keywords"].append(keyword)
    return [by_topic[key] for key in sorted(by_topic)]


def _valid_public_url(value: Any) -> bool:
    if not isinstance(value, str) or not value or value != value.strip():
        return False
    if any(ord(char) < 33 or ord(char) == 127 for char in value):
        return False
    try:
        parsed = urlparse(value)
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return False
    if parsed.username or parsed.password:
        return False
    host = (parsed.hostname or "").lower()
    if not host or host in ("localhost",) or host.endswith(".local"):
        return False
    return True


def _parse_published(value: Any) -> Optional[datetime]:
    if not isinstance(value, str) or not value.strip():
        return None
    if not _safe_text(value):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def _prepare_story(
    story: Dict[str, Any],
    now: datetime,
    max_age_hours: int,
    controls: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    headline = story.get("headline")
    if not _safe_text(headline):
        return None
    detail = story.get("detail", "")
    if not isinstance(detail, str) or not _safe_text(detail, allow_empty=True):
        return None
    source = story.get("source")
    if not _safe_text(source):
        return None
    url = story.get("url", "")
    if controls["require_source_url"] and not _valid_public_url(url):
        return None
    if url and not _valid_public_url(url):
        return None
    if controls["require_published_at"]:
        raw_published = story.get("published_at") or story.get("ts")
    else:
        raw_published = story.get("published_at") or story.get("ts") or ""
    if raw_published:
        published = _parse_published(raw_published)
        if published is None:
            return None
        if controls["require_published_at"] and not raw_published:
            return None
    else:
        published = datetime.min.replace(tzinfo=timezone.utc)
    if published.tzinfo is not None and published.year > 1:
        if published > now + timedelta(minutes=5):
            return None
        if now - published > timedelta(hours=max_age_hours):
            return None
        if published < now - timedelta(hours=max_age_hours):
            return None
    elif controls["require_published_at"]:
        return None
    out = dict(story)
    out["headline"] = headline
    out["detail"] = detail
    out["source"] = source
    out["url"] = url
    out["published_at"] = raw_published
    priority = str(out.get("priority", "normal")).strip().lower()
    out["priority"] = priority if priority in ("high", "normal") else "normal"
    out["primary"] = story.get("primary") is True
    out["corroborated"] = story.get("corroborated") is True
    out["_published_dt"] = published
    return out


def _base_sort_key(story: Dict[str, Any]) -> Tuple[int, int, int, float, str]:
    published = story.get("_published_dt")
    stamp = published.timestamp() if isinstance(published, datetime) and published.year > 1 else 0.0
    return (
        0 if story.get("priority") == "high" else 1,
        0 if story.get("primary") else 1,
        0 if story.get("corroborated") else 1,
        -stamp,
        str(story.get("id", "")),
    )


def _title_key(headline: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", headline.casefold()).strip()


def _url_key(url: str) -> str:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    path = parsed.path.rstrip("/")
    return f"{host}{path}?{parsed.query}" if parsed.query else f"{host}{path}"


def _deduplicate(stories: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    ordered = sorted(stories, key=_base_sort_key)
    kept: List[Dict[str, Any]] = []
    seen_urls: Dict[str, Dict[str, Any]] = {}
    seen_titles: Dict[str, Dict[str, Any]] = {}
    for story in ordered:
        url_key = _url_key(story["url"]) if story.get("url") else ""
        title_key = _title_key(story["headline"])
        existing = seen_urls.get(url_key) or seen_titles.get(title_key)
        if existing is not None:
            if existing.get("source", "").casefold() != story.get("source", "").casefold():
                existing["corroborated"] = True
            continue
        kept.append(story)
        if url_key:
            seen_urls[url_key] = story
        if title_key:
            seen_titles[title_key] = story
    return kept


def _keyword_match(text: str, keyword: str) -> bool:
    needle = re.sub(r"\s+", " ", keyword.strip().casefold())
    if not needle:
        return False
    pattern = r"(?<![a-z0-9])" + re.escape(needle) + r"(?![a-z0-9])"
    return re.search(pattern, text) is not None


def _match_story(story: Dict[str, Any], topics: Sequence[Dict[str, Any]]) -> Tuple[int, int]:
    text = " ".join((story.get("headline", ""), story.get("detail", ""), story.get("source", "")))
    text = re.sub(r"\s+", " ", text.casefold())
    matched_topics = 0
    matched_keywords = 0
    for topic in topics:
        hits = sum(1 for keyword in topic.get("keywords", []) if _keyword_match(text, keyword))
        if hits:
            matched_topics += 1
            matched_keywords += hits
    return matched_topics, matched_keywords


def _public_fallback(stories: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [dict(story) for story in stories if isinstance(story, dict)]


def select_news(
    stories: Sequence[Dict[str, Any]],
    snapshot: Optional[InsightsSnapshot] = None,
    now: Optional[datetime] = None,
    today: Optional[date] = None,
) -> List[Dict[str, Any]]:
    """Filter and rank already-retrieved public stories locally.

    Controls are honored only when preferences validated. If any required file
    is missing or malformed, personalization fails closed and the legacy
    unpersonalized story order is returned unchanged. When controls are valid,
    every story must carry a public source URL, an offset-aware published
    timestamp within ``max_age_hours`` and provenance; duplicates are removed.
    At most ``floor(total * max_personalized_fraction)`` stories are selected
    primarily for matching approved insights. No private reason is attached.
    """
    now_dt = _utc(now)
    day = today or now_dt.date()
    if snapshot is None:
        snapshot = load_insights(now=now_dt, today=day)
    if snapshot is None or snapshot.preferences is None:
        return _public_fallback(stories)

    prefs = snapshot.preferences
    controls = prefs["news"]
    max_age_hours = int(controls["max_age_hours"])
    prepared: List[Dict[str, Any]] = []
    for story in stories:
        if not isinstance(story, dict):
            continue
        item = _prepare_story(story, now_dt, max_age_hours, controls)
        if item is not None:
            prepared.append(item)
    if controls["deduplicate"]:
        prepared = _deduplicate(prepared)
    else:
        prepared.sort(key=_base_sort_key)

    topics = eligible_topics(snapshot, today=day) if snapshot.enabled else []
    personalized_slots = 0
    if topics and prepared and snapshot.enabled:
        try:
            fraction = Decimal(str(prefs["personalization"]["max_personalized_fraction"]))
            personalized_slots = int((Decimal(len(prepared)) * fraction).to_integral_value(rounding="ROUND_FLOOR"))
        except (InvalidOperation, ValueError):
            personalized_slots = 0
        personalized_slots = max(0, min(personalized_slots, len(prepared) // 2))
        matched = []
        for story in prepared:
            topic_hits, keyword_hits = _match_story(story, topics)
            if topic_hits > 0:
                matched.append((story, topic_hits, keyword_hits))
        matched.sort(key=lambda row: (-row[1], _base_sort_key(row[0])))
        chosen = [row[0] for row in matched[:personalized_slots]]
        chosen_ids = {id(story) for story in chosen}
        rest = sorted((s for s in prepared if id(s) not in chosen_ids), key=_base_sort_key)
        ordered = chosen + rest
    else:
        chosen_ids = set()
        ordered = sorted(prepared, key=_base_sort_key)

    result: List[Dict[str, Any]] = []
    for story in ordered:
        clean = {key: value for key, value in story.items() if key != "_published_dt"}
        clean["personalized"] = id(story) in chosen_ids
        result.append(clean)
    return result


# Short alias used by tests and callers that think in terms of ranking.
rank_stories = select_news

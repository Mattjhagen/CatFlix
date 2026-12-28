"""Optional asynchronous RSS/Atom news aggregation for CH18.

This module uses only the Python standard library.  External content is
handled strictly as untrusted text: XML entities are rejected, HTML/script
markup, ANSI escapes and control characters are stripped, text is truncated,
and responses are bounded in time and size.  Nothing fetched is ever
executed or interpreted as an instruction.

The worker thread is event-driven.  It starts only when the news channel (or
its guide preview) activates it, fetches at most once per refresh interval,
and never blocks the animation or input loop.  A small JSON cache is written
atomically so offline runs can show clearly labelled stale headlines.
"""

from __future__ import annotations

import email.utils
import html
import json
import os
import re
import threading
import time
import unicodedata
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

VERSION = "2.2.0"
REFRESH_SECONDS = 15 * 60.0
DEFAULT_TIMEOUT = 6.0
DEFAULT_MAX_BYTES = 512 * 1024
DEFAULT_MAX_ITEMS = 40
TITLE_LIMIT = 180
SUMMARY_LIMIT = 320
USER_AGENT = "MattFlix/2.2 (+https://github.com/Mattjhagen/CatFlix; terminal RSS reader)"

# Verified public feeds (checked during v2.2 development; all returned valid
# XML with HTTP 200 and no API key).  `local` (Omaha/Nebraska) is optional and
# can be disabled with CATFLIX_NEWS_LOCAL=0 or by passing custom feeds.
CATEGORY_LABELS: Dict[str, str] = {
    "world": "WORLD",
    "us": "US",
    "science": "SCIENCE",
    "technology": "TECH",
    "business": "BUSINESS",
    "positive": "POSITIVE",
    "local": "OMAHA / NEBRASKA",
}

FEEDS: Tuple[Dict[str, str], ...] = (
    {"category": "world", "name": "BBC World", "url": "https://feeds.bbci.co.uk/news/world/rss.xml"},
    {"category": "us", "name": "NPR National", "url": "https://feeds.npr.org/1003/rss.xml"},
    {"category": "science", "name": "NPR Science", "url": "https://feeds.npr.org/1007/rss.xml"},
    {"category": "technology", "name": "NPR Technology", "url": "https://feeds.npr.org/1019/rss.xml"},
    {"category": "business", "name": "NPR Business", "url": "https://feeds.npr.org/1006/rss.xml"},
    {"category": "positive", "name": "Good News Network", "url": "https://www.goodnewsnetwork.org/feed/"},
    {"category": "local", "name": "Omaha World-Herald", "url": "https://omaha.com/search/?f=rss"},
)

_ANSI_RE = re.compile(
    r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07]*(?:\x07|\x1b\\)|[()][A-Za-z0-9]|[=>])"
)
_SCRIPT_RE = re.compile(r"<(script|style)\b[^>]*>.*?</\1\s*>", re.IGNORECASE | re.DOTALL)
_TAG_RE = re.compile(r"<[^>]*>", re.DOTALL)
_SPACE_RE = re.compile(r"[ \t\f\v]+")
_DEDUP_RE = re.compile(r"[^a-z0-9]+")


def _strip_markup(text: Any, limit: int) -> str:
    """Turn untrusted feed text into one safe, short, printable line."""
    if text is None:
        return ""
    value = str(text)
    # Strip markup, unescape, and strip again so double-encoded tags cannot
    # survive as literal markup.
    value = _SCRIPT_RE.sub(" ", value)
    value = _TAG_RE.sub(" ", value)
    for _ in range(3):
        unescaped = html.unescape(value)
        unescaped = _SCRIPT_RE.sub(" ", unescaped)
        unescaped = _TAG_RE.sub(" ", unescaped)
        if unescaped == value:
            break
        value = unescaped
    value = _ANSI_RE.sub("", value)
    # Remove C0/C1 controls (including newlines/tabs), bidi controls and
    # replacement oddities.  Never allow terminal escape sequences through.
    cleaned: List[str] = []
    for ch in value:
        cat = unicodedata.category(ch)
        if ch in "\r\n\t":
            cleaned.append(" ")
            continue
        if cat.startswith("C") or ch == "\x7f":
            continue
        cleaned.append(ch)
    value = "".join(cleaned)
    value = _SPACE_RE.sub(" ", value).strip()
    # Inline tags leave a harmless space before punctuation; tidy it.
    value = re.sub(r"\s+([.,;:!?])", r"\1", value)
    if len(value) > limit:
        value = value[: max(0, limit - 1)].rstrip() + "…"
    return value


def sanitize_text(text: Any, limit: int = SUMMARY_LIMIT) -> str:
    """Public helper: return terminal-safe plain text, truncated to ``limit``."""
    return _strip_markup(text, max(1, int(limit)))


def normalize_title(title: str) -> str:
    return _DEDUP_RE.sub(" ", title.lower()).strip()


def _parse_published(raw: str) -> Tuple[str, float]:
    """Return (ISO UTC string, unix timestamp) or ("", 0.0)."""
    text = (raw or "").strip()
    if not text:
        return "", 0.0
    dt: Optional[datetime] = None
    try:
        dt = email.utils.parsedate_to_datetime(text)
    except (TypeError, ValueError, IndexError):
        dt = None
    if dt is None:
        candidate = text
        if candidate.endswith("Z"):
            candidate = candidate[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(candidate)
        except (TypeError, ValueError):
            dt = None
    if dt is None:
        return "", 0.0
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    dt = dt.astimezone(timezone.utc)
    return dt.isoformat(timespec="seconds"), dt.timestamp()


def format_published(value: Any) -> str:
    """Format a stored ISO timestamp in a compact, readable UTC form."""
    if not value:
        return ""
    text = str(value)
    candidate = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        dt = datetime.fromisoformat(candidate)
    except (TypeError, ValueError):
        return _strip_markup(text, 24)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    dt = dt.astimezone(timezone.utc)
    return dt.strftime("%Y-%m-%d %H:%M UTC")


def _local_name(tag: Any) -> str:
    text = str(tag)
    if "}" in text:
        return text.rsplit("}", 1)[-1]
    if ":" in text:
        return text.rsplit(":", 1)[-1]
    return text


def _child_text(element: ET.Element, names: Sequence[str]) -> str:
    for child in list(element):
        if _local_name(child.tag) in names:
            text = "".join(child.itertext())
            if text.strip():
                return text
    return ""


def _child_link(element: ET.Element) -> str:
    fallback = ""
    for child in list(element):
        if _local_name(child.tag) != "link":
            continue
        href = child.attrib.get("href", "").strip()
        rel = child.attrib.get("rel", "alternate").strip().lower()
        text = "".join(child.itertext()).strip()
        candidate = href or text
        if candidate and rel in ("", "alternate"):
            return candidate[:400]
        if candidate and not fallback:
            fallback = candidate[:400]
    return fallback


def parse_feed(
    data: bytes,
    source_name: str = "",
    category: str = "",
    max_items: int = 20,
) -> List[Dict[str, Any]]:
    """Parse RSS 2.0 or Atom bytes into sanitized item dictionaries.

    Malformed XML, DOCTYPE/ENTITY declarations and unsupported documents
    return an empty list instead of raising.
    """
    if not data or not isinstance(data, (bytes, bytearray)):
        return []
    blob = bytes(data)
    if b"<!DOCTYPE" in blob.upper() or b"<!ENTITY" in blob.upper():
        return []
    try:
        text = blob.decode("utf-8", errors="replace")
    except Exception:
        return []
    # Remove terminal escapes and illegal XML control characters before
    # parsing, so malicious controls are discarded safely rather than
    # causing a crash or surviving into displayed text.
    text = _ANSI_RE.sub("", text)
    text = "".join(
        ch for ch in text
        if ch in "\t\n\r" or (ord(ch) >= 32 and ord(ch) != 127)
    )
    try:
        root = ET.fromstring(text)
    except (ET.ParseError, ValueError, TypeError):
        return []
    entries = [node for node in root.iter() if _local_name(node.tag) in ("item", "entry")]
    items: List[Dict[str, Any]] = []
    for entry in entries[: max(1, int(max_items))]:
        title = _strip_markup(_child_text(entry, ("title",)), TITLE_LIMIT)
        if not title:
            continue
        summary = _strip_markup(
            _child_text(entry, ("description", "summary", "content", "subtitle")),
            SUMMARY_LIMIT,
        )
        published_iso, published_ts = _parse_published(
            _child_text(entry, ("pubDate", "published", "updated", "date", "issued", "modified"))
        )
        link = _strip_markup(_child_link(entry), 400)
        items.append(
            {
                "title": title,
                "summary": summary,
                "link": link,
                "source": _strip_markup(source_name, 60),
                "category": category,
                "published": published_iso,
                "published_ts": published_ts,
            }
        )
    return items


def dedupe_items(items: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Remove stories with the same normalized headline (first one wins)."""
    seen: set[str] = set()
    result: List[Dict[str, Any]] = []
    for item in items:
        title = str(item.get("title", ""))
        key = normalize_title(title)
        if not key or key in seen:
            continue
        seen.add(key)
        result.append(item)
    return result


def default_cache_path() -> str:
    override = os.environ.get("CATFLIX_NEWS_CACHE")
    if override:
        return override
    return os.path.join(os.path.expanduser("~"), ".config", "catflix", "news_cache.json")


def default_feeds(local_enabled: bool = True) -> List[Dict[str, str]]:
    feeds = [dict(feed) for feed in FEEDS]
    if not local_enabled:
        feeds = [feed for feed in feeds if feed["category"] != "local"]
    return feeds


def _default_fetch(url: str, timeout: float, max_bytes: int) -> bytes:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml;q=0.9, */*;q=0.1",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        status = getattr(response, "status", 200)
        if status and int(status) >= 400:
            raise OSError(f"HTTP {status}")
        data = response.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError("response too large")
    return data


class NewsService:
    """Background RSS/Atom cache manager shared by CH18 and the guide preview."""

    def __init__(
        self,
        *,
        cache_path: Optional[str] = None,
        feeds: Optional[Sequence[Dict[str, str]]] = None,
        fetcher: Optional[Callable[[str, float, int], bytes]] = None,
        timeout: float = DEFAULT_TIMEOUT,
        max_bytes: int = DEFAULT_MAX_BYTES,
        refresh_interval: float = REFRESH_SECONDS,
        max_items: int = DEFAULT_MAX_ITEMS,
        now_fn: Callable[[], float] = time.time,
        network_enabled: bool = True,
        local_enabled: Optional[bool] = None,
    ) -> None:
        self.cache_path = cache_path if cache_path is not None else default_cache_path()
        if feeds is None:
            if local_enabled is None:
                raw_local = (os.environ.get("CATFLIX_NEWS_LOCAL") or "").strip().lower()
                local_enabled = raw_local not in ("0", "false", "no", "off")
            feeds = default_feeds(bool(local_enabled))
        self.feeds: List[Dict[str, str]] = [dict(feed) for feed in feeds]
        self.fetcher = fetcher or _default_fetch
        self.timeout = max(0.1, min(60.0, float(timeout)))
        self.max_bytes = max(1024, min(8 * 1024 * 1024, int(max_bytes)))
        self.refresh_interval = max(1.0, float(refresh_interval))
        self.max_items = max(1, min(200, int(max_items)))
        self.now_fn = now_fn
        self.network_enabled = bool(network_enabled)
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._wake_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._active_marked = 0.0
        self._fetching = False
        self._last_attempt: float = 0.0
        self._last_error: Optional[str] = None
        self._items: List[Dict[str, Any]] = []
        self._fetched_at: Optional[float] = None
        self._sources: List[Dict[str, Any]] = []
        self._cache_loaded = False
        self._load_cache()

    # -- cache ---------------------------------------------------------------

    def _load_cache(self) -> None:
        try:
            with open(self.cache_path, "r", encoding="utf-8") as handle:
                raw = json.load(handle)
        except (OSError, ValueError, TypeError):
            self._cache_loaded = True
            return
        if not isinstance(raw, dict):
            self._cache_loaded = True
            return
        items: List[Dict[str, Any]] = []
        raw_items = raw.get("items")
        if isinstance(raw_items, list):
            for entry in raw_items[: self.max_items]:
                if not isinstance(entry, dict):
                    continue
                title = sanitize_text(entry.get("title", ""), TITLE_LIMIT)
                if not title:
                    continue
                summary = sanitize_text(entry.get("summary", ""), SUMMARY_LIMIT)
                source = sanitize_text(entry.get("source", ""), 60)
                category = sanitize_text(entry.get("category", ""), 24).lower()
                published = sanitize_text(entry.get("published", ""), 40)
                published_ts = entry.get("published_ts", 0.0)
                try:
                    published_ts = float(published_ts)
                except (TypeError, ValueError):
                    published_ts = 0.0
                items.append(
                    {
                        "title": title,
                        "summary": summary,
                        "link": sanitize_text(entry.get("link", ""), 400),
                        "source": source,
                        "category": category,
                        "published": published,
                        "published_ts": published_ts,
                    }
                )
        fetched = raw.get("fetched_at")
        try:
            fetched_at = float(fetched) if fetched is not None else None
        except (TypeError, ValueError):
            fetched_at = None
        raw_sources = raw.get("sources")
        sources = [s for s in raw_sources if isinstance(s, dict)] if isinstance(raw_sources, list) else []
        with self._lock:
            self._items = dedupe_items(items)[: self.max_items]
            self._fetched_at = fetched_at
            self._sources = sources
            # A fresh cache counts as the last successful fetch, so a new
            # process does not download all feeds again inside the 15-minute
            # refresh window.
            if fetched_at is not None:
                self._last_attempt = max(self._last_attempt, float(fetched_at))
        self._cache_loaded = True

    def _save_cache(self, items: List[Dict[str, Any]], fetched_at: float, sources: List[Dict[str, Any]]) -> None:
        payload = {
            "version": 1,
            "fetched_at": fetched_at,
            "items": items,
            "sources": sources,
        }
        try:
            parent = os.path.dirname(os.path.abspath(self.cache_path))
            if parent:
                os.makedirs(parent, exist_ok=True)
            tmp = f"{self.cache_path}.tmp.{os.getpid()}.{threading.get_ident()}"
            with open(tmp, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, ensure_ascii=True, indent=2)
                handle.write("\n")
                handle.flush()
                try:
                    os.fsync(handle.fileno())
                except OSError:
                    pass
            os.replace(tmp, self.cache_path)
        except OSError:
            try:
                os.unlink(tmp)  # type: ignore[possibly-undefined]
            except (OSError, UnboundLocalError):
                pass

    # -- lifecycle -----------------------------------------------------------

    def _is_active(self, now: float) -> bool:
        # The app calls activate() every frame while CH18 (or its preview) is
        # on screen.  A short grace window avoids stopping mid-frame.
        return (now - self._active_marked) <= 2.5

    def activate(self) -> None:
        """Mark news as active/previewed and wake the worker if a refresh is due."""
        now = self.now_fn()
        with self._lock:
            self._active_marked = time.monotonic()
            if self.network_enabled:
                self._start_thread_locked()
            due = self._refresh_due_locked(now)
        if due:
            self._wake_event.set()

    def deactivate(self) -> None:
        with self._lock:
            self._active_marked = 0.0

    def _start_thread_locked(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._worker, name="catflix-news", daemon=True)
        self._thread.start()

    def start(self) -> None:
        with self._lock:
            self._start_thread_locked()

    def stop(self, timeout: float = 2.5) -> None:
        self._stop_event.set()
        self._wake_event.set()
        thread = self._thread
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=timeout)
        with self._lock:
            if self._thread is not None and not self._thread.is_alive():
                self._thread = None

    def _refresh_due_locked(self, now: float) -> bool:
        if not self.network_enabled:
            return False
        if self._fetching:
            return False
        if self._last_attempt > 0 and (now - self._last_attempt) < self.refresh_interval:
            return False
        return True

    def _worker(self) -> None:
        while not self._stop_event.is_set():
            now = self.now_fn()
            with self._lock:
                due = self._refresh_due_locked(now) and self._is_active(time.monotonic())
            if due:
                self.refresh_once()
                continue
            # No polling when inactive: wait until activated or stopped.
            self._wake_event.wait(5.0)
            self._wake_event.clear()

    # -- fetching ------------------------------------------------------------

    def refresh_once(self) -> Dict[str, Any]:
        """Fetch all feeds once (bounded), update the cache, and return snapshot()."""
        now = self.now_fn()
        with self._lock:
            if self._fetching:
                return self.snapshot(now)
            self._fetching = True
            self._last_attempt = now
        all_items: List[Dict[str, Any]] = []
        sources: List[Dict[str, Any]] = []
        errors = 0
        successes = 0
        try:
            if not self.network_enabled:
                for feed in self.feeds:
                    sources.append(
                        {
                            "category": feed.get("category", ""),
                            "name": feed.get("name", ""),
                            "url": feed.get("url", ""),
                            "status": "disabled",
                        }
                    )
                with self._lock:
                    self._sources = sources
                    self._last_error = "news network disabled"
                return self.snapshot(now)
            for feed in self.feeds:
                url = str(feed.get("url", ""))
                name = str(feed.get("name", ""))
                category = str(feed.get("category", ""))
                try:
                    data = self.fetcher(url, self.timeout, self.max_bytes)
                    parsed = parse_feed(data, source_name=name, category=category, max_items=20)
                    if not parsed:
                        raise ValueError("no usable items")
                    successes += 1
                    all_items.extend(parsed)
                    sources.append(
                        {
                            "category": category,
                            "name": name,
                            "url": url,
                            "status": "ok",
                            "items": len(parsed),
                        }
                    )
                except Exception as exc:  # untrusted network input must never crash the worker
                    errors += 1
                    sources.append(
                        {
                            "category": category,
                            "name": name,
                            "url": url,
                            "status": "error",
                            "error": sanitize_text(type(exc).__name__, 40),
                        }
                    )
            items = dedupe_items(all_items)[: self.max_items]
            if successes > 0 and items:
                with self._lock:
                    self._items = items
                    self._fetched_at = now
                    self._sources = sources
                    self._last_error = None
                self._save_cache(items, now, sources)
            else:
                with self._lock:
                    self._sources = sources if sources else self._sources
                    self._last_error = "all feeds unavailable" if errors else "no items"
        finally:
            with self._lock:
                self._fetching = False
        return self.snapshot(now)

    # -- reading -------------------------------------------------------------

    def snapshot(self, now: Optional[float] = None) -> Dict[str, Any]:
        current = self.now_fn() if now is None else float(now)
        with self._lock:
            items = [dict(item) for item in self._items]
            fetched_at = self._fetched_at
            sources = [dict(s) for s in self._sources]
            last_error = self._last_error
            last_attempt = self._last_attempt
            fetching = self._fetching
            network_enabled = self.network_enabled
        age = max(0.0, current - fetched_at) if fetched_at is not None else None
        stale = fetched_at is None or age is None or age > self.refresh_interval
        if items and not stale:
            status = "live"
            status_text = "LIVE NEWS"
        elif items and stale:
            status = "stale"
            status_text = "STALE CACHED NEWS"
        elif fetching:
            status = "loading"
            status_text = "LOADING NEWS"
        elif last_attempt > 0 or not network_enabled:
            status = "offline"
            status_text = "NEWS OFFLINE - NO HEADLINES AVAILABLE"
        else:
            status = "loading"
            status_text = "LOADING NEWS"
        return {
            "items": items,
            "fetched_at": fetched_at,
            "age_seconds": age,
            "stale": stale,
            "status": status,
            "status_text": status_text,
            "sources": sources,
            "last_error": last_error,
            "last_attempt": last_attempt,
            "network_enabled": network_enabled,
        }


_DEFAULT_SERVICE: Optional[NewsService] = None
_DEFAULT_LOCK = threading.Lock()


def default_service() -> NewsService:
    """Shared cache-only service used when a channel has no app service.

    The app always passes its own network-enabled NewsService.  Unit tests and
    standalone channel factories therefore never touch the network by accident.
    """
    global _DEFAULT_SERVICE
    with _DEFAULT_LOCK:
        if _DEFAULT_SERVICE is None:
            _DEFAULT_SERVICE = NewsService(network_enabled=False)
        return _DEFAULT_SERVICE


def reset_default_service() -> None:
    global _DEFAULT_SERVICE
    with _DEFAULT_LOCK:
        if _DEFAULT_SERVICE is not None:
            _DEFAULT_SERVICE.stop(timeout=0.2)
        _DEFAULT_SERVICE = None


def youtube_links(snapshot: Any, limit: int = 8) -> List[Any]:
    """Return validated official YouTube targets found in a news snapshot.

    Feed text is untrusted.  Only canonical official YouTube URLs are returned
    through the shared URL handler; no media is downloaded or proxied.
    """
    from youtube_official import extract_youtube_urls

    targets: List[Any] = []
    seen = set()
    source = snapshot if isinstance(snapshot, dict) else {}
    for item in source.get("items") or []:
        if not isinstance(item, dict):
            continue
        text = " ".join(str(item.get(field) or "") for field in ("title", "summary", "link"))
        for target in extract_youtube_urls(text, limit=limit):
            if target.url in seen:
                continue
            seen.add(target.url)
            targets.append(target)
            if len(targets) >= max(1, int(limit)):
                return targets
    return targets

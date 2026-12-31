"""Unified media search for MattFlix / Midnight Elite.

Searches the existing read-only R510 catalog, locally downloaded media, YouTube,
the TMDB discovery integration and the Smart Downloads catalog and queue.
MovieBox is intentionally adapter-only: no undocumented endpoint, scraping or
access-control bypass is used.  It stays unavailable until the owner supplies a
documented, authorized API configuration.

No media file is executed.  Filenames are validated before they are listed or
imported and provider credentials are never logged or stored in Git.
"""

from __future__ import annotations

import dataclasses
import os
import re
import threading
import time
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from acquisition import ALLOWED_EXTENSIONS, INCOMPLETE_SUFFIXES

SOURCE_TABS: Tuple[Tuple[str, str], ...] = (
    ("all", "ALL SOURCES"),
    ("local_r510", "R510 LIBRARY"),
    ("local_downloads", "DOWNLOADED"),
    ("youtube", "YOUTUBE"),
    ("moviebox", "MOVIEBOX"),
    ("tmdb", "TMDB"),
    ("smart_downloads", "SMART DOWNLOADS"),
)
SOURCE_LABELS = dict(SOURCE_TABS)
PROVIDER_IDS = tuple(key for key, _label in SOURCE_TABS if key != "all")
RESULT_KINDS: Tuple[str, ...] = ("movie", "series", "episode", "youtube")

_EPISODE_RE = re.compile(r"(?i)\bS(\d{1,2})\s*E(\d{1,3})\b")
_YEAR_RE = re.compile(r"\((\d{4})\)|\b(19\d{2}|20\d{2})\b")
_QUALITY_RE = re.compile(r"(?i)(2160p|4k|uhd|1080p|720p|480p|360p)")
_SPACES = re.compile(r"\s+")


def _norm(value: Any) -> str:
    return " ".join(str(value or "").lower().replace("-", " ").split())


def _token(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value or "").lower())


def detect_quality(value: Any) -> str:
    text = str(value or "").lower()
    match = _QUALITY_RE.search(text)
    if not match:
        return ""
    token = match.group(1).lower()
    if token in ("2160p", "4k", "uhd"):
        return "4k"
    return token


def _runtime_label(seconds: Any, existing: Any = "") -> str:
    text = str(existing or "").strip()
    if text:
        return text
    try:
        value = max(0, int(float(seconds or 0)))
    except (TypeError, ValueError):
        value = 0
    if value <= 0:
        return ""
    hours, rem = divmod(value, 3600)
    minutes, _secs = divmod(rem, 60)
    return f"{hours}h {minutes:02d}m" if hours else f"{minutes}m"


def _split_media_filename(filename: str) -> Dict[str, Any]:
    """Parse a safe media basename into display metadata without executing it."""
    name = os.path.basename(str(filename or "").replace("\\", "/"))
    stem, ext = os.path.splitext(name)
    ext = ext.lower()
    info: Dict[str, Any] = {
        "filename": name, "ext": ext, "title": stem, "kind": "movie",
        "series": "", "season": 0, "episode": 0,
        "year": 0, "quality": detect_quality(name),
    }
    episode = _EPISODE_RE.search(stem)
    if episode:
        info["kind"] = "episode"
        info["season"] = int(episode.group(1))
        info["episode"] = int(episode.group(2))
        series = stem[: episode.start()].strip(" ._-")
        info["series"] = series or stem
        info["title"] = stem
    year = _YEAR_RE.search(stem)
    if year:
        info["year"] = int(year.group(1) or year.group(2))
    cleaned = _YEAR_RE.sub("", stem)
    cleaned = _EPISODE_RE.sub("", cleaned)
    cleaned = re.sub(r"(?i)[._]+", " ", cleaned)
    cleaned = re.sub(r"(?i)\b(2160p|4k|uhd|1080p|720p|480p|360p)\b", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" -_.")
    if cleaned:
        info["title"] = cleaned
    return info


def _safe_media_name(filename: str) -> str:
    raw = str(filename or "").replace("\\", "/").strip()
    name = raw.split("/")[-1].strip()
    if not name or name in (".", "..") or name.startswith("."):
        return ""
    if any(ch in name for ch in ("\x00", "\n", "\r", "\t")):
        return ""
    low = name.lower()
    if any(low.endswith(suffix) for suffix in INCOMPLETE_SUFFIXES):
        return ""
    if os.path.splitext(low)[1] not in ALLOWED_EXTENSIONS:
        return ""
    return name


@dataclasses.dataclass
class SearchResult:
    """One unified result, possibly merged from several providers."""

    key: str
    title: str
    kind: str = "movie"
    year: int = 0
    rating: float = 0.0
    runtime: str = ""
    synopsis: str = ""
    poster: str = ""
    providers: Tuple[str, ...] = ()
    qualities: Tuple[str, ...] = ()
    downloaded: bool = False
    resume: float = 0.0
    progress: float = 0.0
    local_movie_ids: Tuple[str, ...] = ()
    local_paths: Tuple[str, ...] = ()
    tmdb_id: int = 0
    youtube_video_id: str = ""
    url: str = ""
    watch_url: str = ""
    series: str = ""
    season: int = 0
    episode: int = 0
    download_entry: Dict[str, Any] = dataclasses.field(default_factory=dict)
    task_id: str = ""
    download_status: str = ""
    download_progress: float = 0.0
    genres: Tuple[str, ...] = ()
    provider_status: Dict[str, str] = dataclasses.field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        data = dataclasses.asdict(self)
        data["providers"] = list(self.providers)
        data["qualities"] = list(self.qualities)
        data["local_movie_ids"] = list(self.local_movie_ids)
        data["local_paths"] = list(self.local_paths)
        data["genres"] = list(self.genres)
        data["provider_status"] = dict(self.provider_status)
        return data

    def provider_text(self) -> str:
        return " · ".join(SOURCE_LABELS.get(item, item.upper()) for item in self.providers)

    def quality_text(self) -> str:
        return ", ".join(q.upper() for q in self.qualities) if self.qualities else "UNKNOWN"

    def grouped_id(self) -> str:
        if self.tmdb_id:
            scope = "episode" if self.kind == "episode" else ("series" if self.kind == "series" else "movie")
            return f"tmdb:{scope}:{self.tmdb_id}"
        if self.kind == "youtube" and self.youtube_video_id:
            return f"youtube:{self.youtube_video_id}"
        if self.kind == "episode" and self.series:
            return f"episode:{_token(self.series)}:{self.season}:{self.episode}:{self.year}"
        return f"{self.kind}:{_token(self.title)}:{self.year}"


def _title_group_key(row: SearchResult) -> str:
    if row.kind == "youtube":
        return f"youtube:{row.youtube_video_id or _token(row.title)}"
    if row.kind == "episode" and row.series:
        return f"episode:{_token(row.series)}:{row.season}:{row.episode}:{row.year}"
    return f"{row.kind}:{_token(row.title)}:{row.year}"


def group_results(rows: Iterable[SearchResult]) -> List[SearchResult]:
    """Merge duplicate titles by provider identifier, or title and year."""
    grouped: Dict[str, SearchResult] = {}
    aliases: Dict[str, str] = {}
    order: List[str] = []
    for row in rows:
        id_key = row.grouped_id()
        title_key = _title_group_key(row)
        key = aliases.get(id_key) or aliases.get(title_key)
        if key is None:
            key = title_key
            aliases[id_key] = key
            aliases[title_key] = key
            grouped[key] = dataclasses.replace(
                row,
                providers=tuple(dict.fromkeys(row.providers)),
                qualities=tuple(dict.fromkeys(row.qualities)),
            )
            order.append(key)
            continue
        existing = grouped[key]
        merged_providers = tuple(dict.fromkeys(existing.providers + row.providers))
        merged_qualities = tuple(dict.fromkeys(existing.qualities + row.qualities))
        merged_status = dict(existing.provider_status)
        merged_status.update(row.provider_status)
        local_ids = tuple(dict.fromkeys(existing.local_movie_ids + row.local_movie_ids))
        local_paths = tuple(dict.fromkeys(existing.local_paths + row.local_paths))
        prefer_local = bool(local_ids or local_paths)
        grouped[key] = dataclasses.replace(
            existing,
            title=existing.title or row.title,
            kind=existing.kind if existing.kind != "movie" or row.kind == "movie" else row.kind,
            year=existing.year or row.year,
            rating=max(float(existing.rating or 0.0), float(row.rating or 0.0)),
            runtime=existing.runtime or row.runtime,
            synopsis=existing.synopsis or row.synopsis,
            poster=existing.poster or row.poster,
            providers=merged_providers,
            qualities=merged_qualities,
            downloaded=bool(existing.downloaded or row.downloaded),
            resume=max(float(existing.resume or 0.0), float(row.resume or 0.0)),
            progress=max(float(existing.progress or 0.0), float(row.progress or 0.0)),
            local_movie_ids=local_ids,
            local_paths=local_paths,
            tmdb_id=existing.tmdb_id or row.tmdb_id,
            youtube_video_id=existing.youtube_video_id or row.youtube_video_id,
            url=existing.url or row.url,
            watch_url=row.watch_url or existing.watch_url if not prefer_local else existing.watch_url or row.watch_url,
            download_entry=existing.download_entry or row.download_entry,
            task_id=existing.task_id or row.task_id,
            download_status=row.download_status or existing.download_status,
            download_progress=max(float(existing.download_progress or 0.0), float(row.download_progress or 0.0)),
            genres=tuple(dict.fromkeys(existing.genres + row.genres)),
            provider_status=merged_status,
        )
    return [grouped[key] for key in order]


def _matches(query: str, *values: Any) -> bool:
    needle = _norm(query)
    if not needle:
        return True
    haystack = " ".join(_norm(value) for value in values if value)
    return all(part in haystack for part in needle.split())


class LocalR510Provider:
    id = "local_r510"
    online = False

    def search(self, query: str, ctx: Mapping[str, Any]) -> Tuple[List[SearchResult], str]:
        ondemand = ctx.get("ondemand")
        if ondemand is None:
            return [], "R510 library unavailable"
        rows: List[SearchResult] = []
        try:
            media = list(ondemand.all_media())
        except Exception as exc:
            return [], f"R510 library error: {type(exc).__name__}"
        for movie in media:
            try:
                info = dict(ondemand.info(movie) or {})
            except Exception:
                info = {}
            title = str(info.get("title") or _split_media_filename(getattr(movie, "title", "")).get("title") or "Untitled")
            series = str(info.get("series") or getattr(movie, "series", "") or "")
            kind = "episode" if str(getattr(movie, "media_kind", "")) == "episode" else "movie"
            overview = str(info.get("overview") or "")
            genres = tuple(str(g) for g in (info.get("genres") or ()))
            if not _matches(query, title, series, overview, " ".join(genres), getattr(movie, "title", "")):
                continue
            resolution = str(info.get("resolution") or "")
            quality = detect_quality(resolution) or detect_quality(getattr(movie, "title", ""))
            movie_id = str(getattr(movie, "movie_id", "") or "")
            try:
                resume = float(ondemand.resume_position(movie) or 0.0)
            except Exception:
                resume = 0.0
            rows.append(SearchResult(
                key=f"local:{movie_id}",
                title=series if kind == "episode" and not title else title,
                kind=kind,
                year=int(info.get("year") or 0),
                rating=float(info.get("rating") or 0.0),
                runtime=_runtime_label(getattr(movie, "effective_duration", getattr(movie, "duration", 0.0))),
                synopsis=overview,
                poster=str(info.get("poster") or ""),
                providers=(self.id,),
                qualities=(quality,) if quality else (),
                downloaded=True,
                resume=resume,
                local_movie_ids=(movie_id,) if movie_id else (),
                series=series,
                season=int(getattr(movie, "season", 0) or 0),
                episode=int(getattr(movie, "episode", 0) or 0),
                genres=genres,
            ))
            if len(rows) >= 200:
                break
        return rows, f"R510: {len(rows)} result(s)"


class DownloadedLibraryProvider:
    id = "local_downloads"
    online = False

    def search(self, query: str, ctx: Mapping[str, Any]) -> Tuple[List[SearchResult], str]:
        manager = ctx.get("downloads")
        if manager is None:
            return [], "Downloaded library unavailable"
        root = str(getattr(manager, "library_dir", "") or "")
        if not root or not os.path.isdir(root):
            return [], "Downloaded library empty"
        rows: List[SearchResult] = []
        try:
            for directory, dirnames, filenames in os.walk(root):
                dirnames[:] = [d for d in dirnames if not d.startswith(".")]
                for filename in filenames:
                    safe = _safe_media_name(filename)
                    if not safe:
                        continue
                    full = os.path.join(directory, safe)
                    try:
                        if os.path.islink(full) or not os.path.isfile(full):
                            continue
                        size = os.path.getsize(full)
                    except OSError:
                        continue
                    if size <= 0:
                        continue
                    parsed = _split_media_filename(safe)
                    if not _matches(query, parsed["title"], parsed.get("series", ""), safe):
                        continue
                    rows.append(SearchResult(
                        key=f"downloaded:{safe.lower()}",
                        title=parsed["title"],
                        kind=parsed["kind"],
                        year=int(parsed.get("year") or 0),
                        runtime="",
                        synopsis="Locally downloaded media file.",
                        providers=(self.id,),
                        qualities=(parsed["quality"],) if parsed.get("quality") else (),
                        downloaded=True,
                        local_paths=(full,),
                        series=str(parsed.get("series") or ""),
                        season=int(parsed.get("season") or 0),
                        episode=int(parsed.get("episode") or 0),
                    ))
                    if len(rows) >= 200:
                        break
                if len(rows) >= 200:
                    break
        except OSError as exc:
            return rows, f"Downloaded library error: {type(exc).__name__}"
        return rows, f"Downloaded: {len(rows)} file(s)"


class YouTubeProvider:
    id = "youtube"
    online = True

    def search(self, query: str, ctx: Mapping[str, Any]) -> Tuple[List[SearchResult], str]:
        service = ctx.get("youtube")
        if service is None:
            return [], "YouTube unavailable"
        try:
            result = service.search_videos(query)
        except Exception as exc:
            return [], f"YouTube error: {type(exc).__name__}"
        rows: List[SearchResult] = []
        for item in list(getattr(result, "items", ()) or ()):
            kind = str(getattr(item, "kind", "video") or "video")
            if kind not in ("video", "live"):
                continue
            title = str(getattr(item, "title", "") or "Untitled")
            channel = str(getattr(item, "channel", "") or getattr(item, "provider", "") or "")
            description = str(getattr(item, "description", "") or "")
            if not _matches(query, title, channel, description):
                continue
            rows.append(SearchResult(
                key=f"youtube:{getattr(item, 'video_id', '') or getattr(item, 'url', '') or title}",
                title=title,
                kind="youtube",
                year=0,
                runtime=str(getattr(item, "duration", "") or ""),
                synopsis=description,
                providers=(self.id,),
                qualities=(),
                youtube_video_id=str(getattr(item, "video_id", "") or ""),
                url=str(getattr(item, "url", "") or ""),
                watch_url=str(getattr(item, "url", "") or ""),
                series=channel,
                genres=(),
            ))
        status = str(getattr(result, "message", "") or "")
        return rows, f"YouTube: {len(rows) or status or 'no results'}"


class MovieBoxProvider:
    """Adapter guarded by explicit owner authorization.

    Public review found no documented MovieBox API and identified MovieBox
    as an ambiguous, unlicensed streaming brand.  This adapter never scrapes,
    guesses endpoints or bypasses access controls.
    """

    id = "moviebox"
    online = True

    def search(self, query: str, ctx: Mapping[str, Any]) -> Tuple[List[SearchResult], str]:
        env = ctx.get("env") or {}
        api_url = str(env.get("CATFLIX_MOVIEBOX_API_URL") or "").strip()
        authorized = str(env.get("CATFLIX_MOVIEBOX_AUTHORIZED") or "").strip().lower() in ("1", "true", "yes")
        if not api_url or not authorized:
            return [], (
                "MovieBox unavailable: no documented public API. "
                "Owner must provide the exact service URL and authorized API configuration."
            )
        return [], (
            "MovieBox unavailable: authorized endpoint configured, but no documented "
            "provider adapter schema was supplied. No undocumented access is used."
        )


class TMDBProvider:
    id = "tmdb"
    online = True

    def search(self, query: str, ctx: Mapping[str, Any]) -> Tuple[List[SearchResult], str]:
        meta = ctx.get("metadata_service")
        if meta is None:
            return [], "TMDB unavailable"
        search_fn: Optional[Callable[..., Any]] = None
        if hasattr(meta, "search") and callable(getattr(meta, "search")):
            search_fn = meta.search
        api_client = getattr(meta, "_api", None) if hasattr(meta, "_api") else None
        if api_client is None:
            api_client = getattr(meta, "client", None)
        rows: List[SearchResult] = []
        errors: List[str] = []
        for media_type in ("movie", "tv"):
            try:
                data: Any = None
                if callable(search_fn):
                    data = search_fn(query, media_type)
                elif api_client is not None and hasattr(api_client, "search"):
                    data = api_client.search(query, media_type)
                if not isinstance(data, Sequence) or isinstance(data, (str, bytes)):
                    continue
            except Exception as exc:
                errors.append(type(exc).__name__)
                continue
            for raw in data:
                if not isinstance(raw, Mapping):
                    continue
                title = str(raw.get("title") or raw.get("name") or "").strip()
                if not title:
                    continue
                date = str(raw.get("release_date") or raw.get("first_air_date") or "")
                year = int(date[:4]) if date[:4].isdigit() else int(raw.get("year") or 0)
                tmdb_id = int(raw.get("id") or raw.get("tmdb_id") or 0)
                kind = "series" if media_type == "tv" else "movie"
                poster_path = str(raw.get("poster_path") or raw.get("poster") or "")
                rows.append(SearchResult(
                    key=f"tmdb:{media_type}:{tmdb_id or title}",
                    title=title,
                    kind=kind,
                    year=year,
                    rating=float(raw.get("vote_average") or raw.get("rating") or 0.0),
                    synopsis=str(raw.get("overview") or ""),
                    poster=poster_path if os.path.isfile(poster_path) else "",
                    providers=(self.id,),
                    tmdb_id=tmdb_id,
                    genres=tuple(str(g) for g in (raw.get("genres") or ())),
                ))
        if not rows and errors:
            return [], f"TMDB unavailable: {errors[0]}"
        return rows, f"TMDB: {len(rows)} result(s)" if rows else "TMDB unavailable: credential not configured or no results"


class SmartDownloadsProvider:
    id = "smart_downloads"
    online = False

    def search(self, query: str, ctx: Mapping[str, Any]) -> Tuple[List[SearchResult], str]:
        manager = ctx.get("downloads")
        if manager is None:
            return [], "Smart Downloads unavailable"
        entries: List[Mapping[str, Any]] = []
        try:
            entries.extend(list(manager.discover_entries() or []))
        except Exception:
            pass
        try:
            recommended = getattr(manager, "recommended_entries", None)
            if callable(recommended):
                entries.extend(list(recommended() or []))
        except Exception:
            pass
        rows: List[SearchResult] = []
        seen: set[str] = set()
        for entry in entries:
            title = str(entry.get("title") or "").strip()
            if not title or not _matches(query, title, entry.get("overview", ""), " ".join(entry.get("genres") or ())):
                continue
            dedupe = entry.get("key") or f"{_token(title)}:{entry.get('year', 0)}"
            if dedupe in seen:
                continue
            seen.add(dedupe)
            media_type = str(entry.get("media_type") or "movie").lower()
            kind = "series" if media_type == "tv" else ("episode" if media_type == "episode" else "movie")
            rows.append(SearchResult(
                key=f"smart:{dedupe}",
                title=title,
                kind=kind,
                year=int(entry.get("year") or 0),
                rating=float(entry.get("rating") or 0.0),
                synopsis=str(entry.get("overview") or ""),
                poster=str(entry.get("poster") or ""),
                providers=(self.id,),
                downloaded=bool(entry.get("in_library")),
                series=str(entry.get("series") or ""),
                season=int(entry.get("season") or 0),
                episode=int(entry.get("episode") or 0),
                download_entry=dict(entry),
                tmdb_id=int(entry.get("tmdb_id") or 0),
                genres=tuple(str(g) for g in (entry.get("genres") or ())),
            ))
        # Queue entries show progress and are never duplicated.
        try:
            tasks = list(getattr(getattr(manager, "queue", None), "tasks", {}).values())
        except Exception:
            tasks = []
        for task in tasks:
            title = str(getattr(task, "title", "") or "")
            if not title or not _matches(query, title):
                continue
            progress = {}
            try:
                progress = dict(manager.progress_info(task) or {})
            except Exception:
                progress = {}
            status = str(getattr(task, "status", "") or "")
            existing = next((row for row in rows if _token(row.title) == _token(title)), None)
            if existing is not None:
                existing.task_id = str(getattr(task, "task_id", "") or "")
                existing.download_status = status
                existing.download_progress = float(progress.get("progress") or 0.0)
                existing.providers = tuple(dict.fromkeys(existing.providers + (self.id,)))
                continue
            rows.append(SearchResult(
                key=f"smart-task:{getattr(task, 'task_id', '')}",
                title=title,
                kind="episode" if str(getattr(task, "media_kind", "movie")) == "episode" else "movie",
                providers=(self.id,),
                qualities=(str(getattr(task, "quality", "") or "").lower(),) if getattr(task, "quality", "") else (),
                task_id=str(getattr(task, "task_id", "") or ""),
                download_status=status,
                download_progress=float(progress.get("progress") or 0.0),
                downloaded=status == "imported",
            ))
        return rows, f"Smart Downloads: {len(rows)} result(s)"


PROVIDERS = {
    provider.id: provider
    for provider in (
        LocalR510Provider(), DownloadedLibraryProvider(), YouTubeProvider(),
        MovieBoxProvider(), TMDBProvider(), SmartDownloadsProvider(),
    )
}
LOCAL_IDS = tuple(pid for pid, provider in PROVIDERS.items() if not provider.online)
ONLINE_IDS = tuple(pid for pid, provider in PROVIDERS.items() if provider.online)


class UniversalSearchService:
    """Run local providers immediately and online providers asynchronously."""

    def __init__(
        self,
        *,
        ondemand: Any = None,
        downloads: Any = None,
        youtube: Any = None,
        metadata_service: Any = None,
        env: Optional[Mapping[str, str]] = None,
        providers: Optional[Mapping[str, Any]] = None,
    ) -> None:
        self.ctx: Dict[str, Any] = {
            "ondemand": ondemand,
            "downloads": downloads,
            "youtube": youtube,
            "metadata_service": metadata_service,
            "env": dict(env or {}),
        }
        self.providers = dict(PROVIDERS)
        if providers:
            self.providers.update(providers)
        self.query = ""
        self._lock = threading.Lock()
        self._generation = 0
        self._local_results: List[SearchResult] = []
        self._online_results: List[SearchResult] = []
        self._results: List[SearchResult] = []
        self._statuses: Dict[str, str] = {}
        self._pending: set[str] = set()
        self._loading = False
        self._threads: List[threading.Thread] = []
        self._updated_at = 0.0
        self.revision = 0

    def set_context(self, **values: Any) -> None:
        self.ctx.update(values)

    def enabled_providers(self, env: Optional[Mapping[str, str]] = None) -> Tuple[str, ...]:
        source = self.ctx.get("env") if env is None else env
        raw = str((source or {}).get("CATFLIX_SEARCH_PROVIDERS") or "").strip()
        if not raw:
            return PROVIDER_IDS
        wanted = {part.strip().lower() for part in raw.split(",") if part.strip()}
        return tuple(pid for pid in PROVIDER_IDS if pid in wanted)

    def _run_provider(self, pid: str, query: str, generation: int) -> Tuple[List[SearchResult], str]:
        provider = self.providers.get(pid)
        if provider is None:
            return [], f"{pid}: unavailable"
        try:
            rows, status = provider.search(query, self.ctx)
            return list(rows or []), str(status or "")
        except Exception as exc:
            return [], f"{SOURCE_LABELS.get(pid, pid)} error: {type(exc).__name__}"

    def search(self, query: str, *, background: bool = True) -> List[SearchResult]:
        clean = _SPACES.sub(" ", str(query or "")).strip()[:120]
        with self._lock:
            self._generation += 1
            generation = self._generation
            self.query = clean
            self._local_results = []
            self._online_results = []
            self._results = []
            self._statuses = {}
            self._pending = set()
            self._loading = True
            self._threads = []
        enabled = set(self.enabled_providers())
        if not clean:
            with self._lock:
                self._loading = False
                self._results = []
                self.revision += 1
            return []
        local_rows: List[SearchResult] = []
        for pid in LOCAL_IDS:
            if pid not in enabled:
                continue
            rows, status = self._run_provider(pid, clean, generation)
            local_rows.extend(rows)
            with self._lock:
                self._statuses[pid] = status
        merged = group_results(local_rows)
        with self._lock:
            if generation != self._generation:
                return []
            self._local_results = list(merged)
            self._results = list(merged)
            self._updated_at = time.time()
            self.revision += 1
        online_ids = [pid for pid in ONLINE_IDS if pid in enabled]
        if background:
            with self._lock:
                self._pending = set(online_ids)
                self._loading = bool(online_ids)
            for pid in online_ids:
                thread = threading.Thread(
                    target=self._online_worker,
                    args=(pid, clean, generation),
                    name=f"universal-search-{pid}",
                    daemon=True,
                )
                with self._lock:
                    self._threads.append(thread)
                thread.start()
        else:
            for pid in online_ids:
                self._online_worker(pid, clean, generation)
        return list(self.results())

    def _online_worker(self, pid: str, query: str, generation: int) -> None:
        rows, status = self._run_provider(pid, query, generation)
        with self._lock:
            if generation != self._generation:
                return
            self._online_results.extend(rows)
            self._statuses[pid] = status
            self._pending.discard(pid)
            self._loading = bool(self._pending)
            combined = group_results(list(self._local_results) + list(self._online_results))
            self._results = combined
            self._updated_at = time.time()
            self.revision += 1

    def wait(self, timeout: float = 5.0) -> bool:
        deadline = time.monotonic() + max(0.0, float(timeout))
        while True:
            with self._lock:
                threads = list(self._threads)
                loading = self._loading
            for thread in threads:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                thread.join(timeout=remaining)
            if not loading or time.monotonic() >= deadline:
                return not loading
            time.sleep(0.01)

    def poll(self) -> bool:
        with self._lock:
            loading = self._loading
        if loading:
            for thread in list(self._threads):
                if not thread.is_alive():
                    continue
        return loading

    @property
    def loading(self) -> bool:
        with self._lock:
            return bool(self._loading)

    def results(self, source: str = "all") -> List[SearchResult]:
        with self._lock:
            rows = list(self._results)
        if source and source != "all":
            rows = [row for row in rows if source in row.providers]
        return rows

    def statuses(self) -> Dict[str, str]:
        with self._lock:
            return dict(self._statuses)

    def provider_summary(self) -> str:
        statuses = self.statuses()
        if self.loading:
            online = "ONLINE SEARCHING"
        else:
            online = "ONLINE READY"
        parts = [online]
        for pid in PROVIDER_IDS:
            if pid in statuses:
                parts.append(f"{SOURCE_LABELS.get(pid, pid)}: {'OK' if not statuses[pid].lower().startswith(('unavailable', 'error')) else statuses[pid]}")
        return " · ".join(parts)

    def result_by_key(self, key: str) -> Optional[SearchResult]:
        for row in self.results("all"):
            if row.key == key or row.grouped_id() == key:
                return row
        return None

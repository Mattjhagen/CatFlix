"""Milestone 5: optional TMDB metadata, private cache and manual matching.

TMDB integration is optional and uses an owner-provided API credential from
``CATFLIX_TMDB_API_KEY`` / ``CATFLIX_TMDB_READ_ACCESS_TOKEN`` or the private
file ``~/.config/catflix/tmdb.json``.  Credentials are never printed, logged
or written to Git.  When no credential is configured, and for synthetic test
footage, clearly labelled offline/fictional sample metadata is used instead
and no network request is made.

Metadata, match corrections and artwork are cached privately (directory 0700,
files 0600).  Manual correction of ambiguous or wrong matches is supported
through :meth:`MetadataService.set_manual_match`.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from metadata_matching import (
    choose_match,
    clean_text as _match_clean_text,
    parse_media_filename,
    year_from_series_path,
)

TMDB_API_BASE = "https://api.themoviedb.org/3"
TMDB_IMAGE_BASE = "https://image.tmdb.org/t/p/w500"
TMDB_BACKDROP_BASE = "https://image.tmdb.org/t/p/w780"
ATTRIBUTION = (
    "Metadata and images from TMDB. This product uses the TMDB API but is not "
    "endorsed or certified by TMDB."
)
DEFAULT_CACHE_TTL = 14 * 24 * 3600.0
MAX_CACHE_BYTES = 2_000_000
MAX_ARTWORK_BYTES = 8_000_000
SAMPLE_POSTER_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "assets", "midnight", "sample-poster.png",
)


def normalize_title(value: Any) -> str:
    from metadata_matching import normalize_title as _normalize
    return _normalize(value)


def _clean(value: Any, limit: int = 4000) -> str:
    text = str(value or "").replace("\r", " ").replace("\n", " ")
    return " ".join(text.split())[:limit]


def _atomic_write(path: str, data: bytes, mode: int = 0o600) -> bool:
    try:
        parent = os.path.dirname(os.path.abspath(path))
        if parent:
            os.makedirs(parent, mode=0o700, exist_ok=True)
        tmp = f"{path}.tmp.{os.getpid()}"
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


def _write_json(path: str, data: Any) -> bool:
    try:
        payload = (json.dumps(data, indent=2, sort_keys=True) + "\n").encode("utf-8")
    except (TypeError, ValueError):
        return False
    return _atomic_write(path, payload, 0o600)


@dataclasses.dataclass(frozen=True)
class TmdbCredentials:
    api_key: str = ""
    read_access_token: str = ""

    @property
    def configured(self) -> bool:
        return bool(self.api_key or self.read_access_token)

    def __repr__(self) -> str:  # never expose secret values
        return "TmdbCredentials(configured=%r)" % self.configured

    __str__ = __repr__


def load_credentials(
    env: Optional[Mapping[str, str]] = None,
    config_path: Optional[str] = None,
) -> TmdbCredentials:
    """Load the owner-provided credential without logging or exposing it."""
    source = os.environ if env is None else env
    api_key = str(source.get("CATFLIX_TMDB_API_KEY") or "").strip()
    token = str(source.get("CATFLIX_TMDB_READ_ACCESS_TOKEN") or "").strip()
    path = config_path or os.path.join(
        os.path.expanduser("~"), ".config", "catflix", "tmdb.json",
    )
    if not api_key and not token:
        raw = _read_json(path)
        if isinstance(raw, dict):
            api_key = str(raw.get("api_key") or "").strip()
            token = str(raw.get("read_access_token") or "").strip()
    return TmdbCredentials(api_key=api_key, read_access_token=token)


@dataclasses.dataclass
class SeasonInfo:
    season_number: int
    name: str = ""
    overview: str = ""
    poster_path: str = ""
    episode_count: int = 0
    air_date: str = ""
    episodes: Tuple[Dict[str, Any], ...] = ()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "season_number": self.season_number, "name": self.name, "overview": self.overview,
            "poster_path": self.poster_path, "episode_count": self.episode_count,
            "air_date": self.air_date, "episodes": list(self.episodes),
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "SeasonInfo":
        return cls(
            season_number=int(raw.get("season_number") or 0),
            name=_clean(raw.get("name"), 200), overview=_clean(raw.get("overview")),
            poster_path=_clean(raw.get("poster_path"), 300),
            episode_count=int(raw.get("episode_count") or 0),
            air_date=_clean(raw.get("air_date"), 40),
            episodes=tuple(
                dict(item) for item in (raw.get("episodes") or []) if isinstance(item, Mapping)
            ),
        )


@dataclasses.dataclass
class MetadataRecord:
    media_type: str = "movie"  # movie | tv | synthetic
    tmdb_id: int = 0
    title: str = ""
    original_title: str = ""
    overview: str = ""
    release_date: str = ""
    year: int = 0
    runtime: int = 0
    genres: Tuple[str, ...] = ()
    cast: Tuple[Tuple[str, str], ...] = ()  # (actor, character)
    directors: Tuple[str, ...] = ()
    rating: float = 0.0
    poster_path: str = ""  # remote TMDB path, not a local private path
    backdrop_path: str = ""
    seasons: Tuple[SeasonInfo, ...] = ()
    trailer_url: str = ""
    trailer_name: str = ""
    source: str = "tmdb"  # tmdb | synthetic | none
    attribution: str = ""
    updated: float = 0.0

    @property
    def display_title(self) -> str:
        return self.title or self.original_title or "Untitled"

    def season(self, season_number: int) -> Optional[SeasonInfo]:
        for item in self.seasons:
            if int(item.season_number) == int(season_number):
                return item
        return None

    def episode(self, season_number: int, episode_number: int) -> Optional[Dict[str, Any]]:
        info = self.season(season_number)
        if info is None:
            return None
        for item in info.episodes:
            if int(item.get("episode_number") or 0) == int(episode_number):
                return dict(item)
        return None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "media_type": self.media_type, "tmdb_id": self.tmdb_id, "title": self.title,
            "original_title": self.original_title, "overview": self.overview,
            "release_date": self.release_date, "year": self.year, "runtime": self.runtime,
            "genres": list(self.genres), "cast": [list(item) for item in self.cast],
            "directors": list(self.directors), "rating": self.rating,
            "poster_path": self.poster_path, "backdrop_path": self.backdrop_path,
            "seasons": [item.to_dict() for item in self.seasons],
            "trailer_url": self.trailer_url, "trailer_name": self.trailer_name,
            "source": self.source, "attribution": self.attribution, "updated": self.updated,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "MetadataRecord":
        return cls(
            media_type=str(raw.get("media_type") or "movie"),
            tmdb_id=int(raw.get("tmdb_id") or 0),
            title=_clean(raw.get("title"), 300),
            original_title=_clean(raw.get("original_title"), 300),
            overview=_clean(raw.get("overview")),
            release_date=_clean(raw.get("release_date"), 40),
            year=int(raw.get("year") or 0),
            runtime=int(raw.get("runtime") or 0),
            genres=tuple(str(item) for item in (raw.get("genres") or [])),
            cast=tuple(
                (str(item[0]), str(item[1])) for item in (raw.get("cast") or [])
                if isinstance(item, (list, tuple)) and len(item) >= 2
            ),
            directors=tuple(str(item) for item in (raw.get("directors") or [])),
            rating=float(raw.get("rating") or 0.0),
            poster_path=_clean(raw.get("poster_path"), 300),
            backdrop_path=_clean(raw.get("backdrop_path"), 300),
            seasons=tuple(
                SeasonInfo.from_dict(item) for item in (raw.get("seasons") or [])
                if isinstance(item, Mapping)
            ),
            trailer_url=_clean(raw.get("trailer_url"), 500),
            trailer_name=_clean(raw.get("trailer_name"), 200),
            source=str(raw.get("source") or "tmdb"),
            attribution=_clean(raw.get("attribution"), 400),
            updated=float(raw.get("updated") or 0.0),
        )


@dataclasses.dataclass(frozen=True)
class MatchCandidate:
    tmdb_id: int
    media_type: str
    title: str
    year: int
    overview: str = ""
    poster_path: str = ""
    original_title: str = ""
    confidence: float = 0.0
    match_type: str = ""
    year_delta: int = 0


@dataclasses.dataclass
class MetadataLookup:
    record: Optional[MetadataRecord]
    status: str  # matched | synthetic | ambiguous | review | none | unavailable
    candidates: Tuple[MatchCandidate, ...] = ()
    message: str = ""
    confidence: float = 0.0
    margin: float = 0.0


class TmdbClient:
    """Small standard-library TMDB v3 client with injectable transport."""

    def __init__(
        self,
        credentials: TmdbCredentials,
        *,
        transport: Optional[Callable[..., Any]] = None,
        timeout: float = 10.0,
        api_base: str = TMDB_API_BASE,
    ) -> None:
        self.credentials = credentials
        self.transport = transport or self._urllib_transport
        self.timeout = max(1.0, float(timeout))
        self.api_base = api_base.rstrip("/")

    @staticmethod
    def _urllib_transport(url: str, headers: Mapping[str, str], timeout: float) -> bytes:
        request = urllib.request.Request(url, headers=dict(headers), method="GET")
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read(MAX_ARTWORK_BYTES + 1)

    def _request(self, path: str, params: Optional[Mapping[str, Any]] = None) -> Any:
        if not self.credentials.configured:
            raise RuntimeError("TMDB CREDENTIAL NOT CONFIGURED")
        query = {str(k): str(v) for k, v in (params or {}).items() if v is not None and v != ""}
        headers: Dict[str, str] = {"Accept": "application/json"}
        if self.credentials.read_access_token:
            headers["Authorization"] = f"Bearer {self.credentials.read_access_token}"
        elif self.credentials.api_key:
            query["api_key"] = self.credentials.api_key
        url = f"{self.api_base}/{path.lstrip('/')}"
        if query:
            url += "?" + urllib.parse.urlencode(query)
        payload = self.transport(url, headers, self.timeout)
        if isinstance(payload, (bytes, bytearray)):
            payload = bytes(payload)
            if payload[:16].lstrip().startswith((b"\x89PNG",)):
                return payload
            try:
                return json.loads(payload.decode("utf-8"))
            except (ValueError, UnicodeError):
                return None
        return payload

    def search(self, query: str, media_type: str = "movie", year: Optional[int] = None) -> List[Dict[str, Any]]:
        kind = "tv" if str(media_type).lower() == "tv" else "movie"
        params: Dict[str, Any] = {"query": str(query or ""), "include_adult": "false", "page": 1}
        if year:
            params["year" if kind == "movie" else "first_air_date_year"] = int(year)
        data = self._request(f"/search/{kind}", params)
        results = data.get("results") if isinstance(data, dict) else None
        return [dict(item) for item in results if isinstance(item, Mapping)] if isinstance(results, list) else []

    def details(self, media_type: str, tmdb_id: int) -> Optional[Dict[str, Any]]:
        kind = "tv" if str(media_type).lower() == "tv" else "movie"
        data = self._request(
            f"/{kind}/{int(tmdb_id)}",
            {"append_to_response": "videos,credits", "language": "en-US"},
        )
        return dict(data) if isinstance(data, Mapping) else None

    def season(self, tv_id: int, season_number: int) -> Optional[Dict[str, Any]]:
        data = self._request(f"/tv/{int(tv_id)}/season/{int(season_number)}", {"language": "en-US"})
        return dict(data) if isinstance(data, Mapping) else None


def _year_from_date(value: Any) -> int:
    match = re.match(r"^(\d{4})", str(value or "").strip())
    return int(match.group(1)) if match else 0


def _pick_trailer(videos: Any) -> Tuple[str, str]:
    """Return (official viewing-page URL, title) for a trailer."""
    items = videos.get("results") if isinstance(videos, Mapping) else None
    if not isinstance(items, list):
        return "", ""
    candidates = []
    for item in items:
        if not isinstance(item, Mapping):
            continue
        site = str(item.get("site") or "").strip().lower()
        kind = str(item.get("type") or "").strip().lower()
        key = str(item.get("key") or "").strip()
        if not key or site != "youtube":
            continue
        if kind not in ("trailer", "teaser"):
            continue
        official = 1 if item.get("official") else 0
        score = (2 if kind == "trailer" else 1, official)
        candidates.append((score, key, _clean(item.get("name"), 200)))
    if not candidates:
        return "", ""
    candidates.sort(key=lambda item: item[0], reverse=True)
    _score, key, name = candidates[0]
    safe_key = re.sub(r"[^A-Za-z0-9_-]", "", key)
    if not safe_key:
        return "", ""
    return f"https://www.youtube.com/watch?v={safe_key}", name


def _record_from_details(raw: Mapping[str, Any], media_type: str) -> MetadataRecord:
    kind = "tv" if str(media_type).lower() == "tv" else "movie"
    if kind == "tv":
        title = str(raw.get("name") or raw.get("original_name") or "Untitled Series")
        original = str(raw.get("original_name") or "")
        date = str(raw.get("first_air_date") or "")
        runtime = 0
        runtimes = raw.get("episode_run_time") or []
        if isinstance(runtimes, list) and runtimes:
            try:
                runtime = int(runtimes[0] or 0)
            except (TypeError, ValueError):
                runtime = 0
    else:
        title = str(raw.get("title") or raw.get("original_title") or "Untitled Movie")
        original = str(raw.get("original_title") or "")
        date = str(raw.get("release_date") or "")
        try:
            runtime = int(raw.get("runtime") or 0)
        except (TypeError, ValueError):
            runtime = 0
    genres = tuple(
        _clean(item.get("name"), 60) for item in (raw.get("genres") or [])
        if isinstance(item, Mapping) and item.get("name")
    )
    credits = raw.get("credits") if isinstance(raw.get("credits"), Mapping) else {}
    cast_items = credits.get("cast") if isinstance(credits.get("cast"), list) else []
    cast = tuple(
        (_clean(item.get("name"), 80), _clean(item.get("character"), 80))
        for item in cast_items[:10] if isinstance(item, Mapping) and item.get("name")
    )
    crew = credits.get("crew") if isinstance(credits.get("crew"), list) else []
    directors = tuple(
        _clean(item.get("name"), 80) for item in crew
        if isinstance(item, Mapping) and str(item.get("job") or "").lower() == "director" and item.get("name")
    )
    trailer_url, trailer_name = _pick_trailer(raw.get("videos"))
    seasons: List[SeasonInfo] = []
    for item in (raw.get("seasons") or []):
        if not isinstance(item, Mapping):
            continue
        seasons.append(SeasonInfo(
            season_number=int(item.get("season_number") or 0),
            name=_clean(item.get("name"), 200),
            overview=_clean(item.get("overview")),
            poster_path=_clean(item.get("poster_path"), 300),
            episode_count=int(item.get("episode_count") or 0),
            air_date=_clean(item.get("air_date"), 40),
        ))
    try:
        rating = float(raw.get("vote_average") or 0.0)
    except (TypeError, ValueError):
        rating = 0.0
    return MetadataRecord(
        media_type=kind, tmdb_id=int(raw.get("id") or 0), title=_clean(title, 300),
        original_title=_clean(original, 300), overview=_clean(raw.get("overview")),
        release_date=_clean(date, 40), year=_year_from_date(date), runtime=max(0, runtime),
        genres=genres, cast=cast, directors=directors, rating=round(rating, 1),
        poster_path=_clean(raw.get("poster_path"), 300),
        backdrop_path=_clean(raw.get("backdrop_path"), 300),
        seasons=tuple(sorted(seasons, key=lambda item: item.season_number)),
        trailer_url=trailer_url, trailer_name=trailer_name,
        source="tmdb", attribution=ATTRIBUTION, updated=time.time(),
    )


def _season_episodes(raw: Mapping[str, Any]) -> Tuple[Dict[str, Any], ...]:
    episodes = []
    for item in (raw.get("episodes") or []):
        if not isinstance(item, Mapping):
            continue
        episodes.append({
            "episode_number": int(item.get("episode_number") or 0),
            "name": _clean(item.get("name"), 200),
            "overview": _clean(item.get("overview")),
            "air_date": _clean(item.get("air_date"), 40),
            "still_path": _clean(item.get("still_path"), 300),
            "runtime": int(item.get("runtime") or 0),
        })
    return tuple(episodes)


def candidate_from_result(item: Mapping[str, Any], media_type: str) -> MatchCandidate:
    kind = "tv" if str(media_type).lower() == "tv" else "movie"
    title = item.get("title") if kind == "movie" else item.get("name")
    original = item.get("original_title") if kind == "movie" else item.get("original_name")
    date = item.get("release_date") if kind == "movie" else item.get("first_air_date")
    return MatchCandidate(
        tmdb_id=int(item.get("id") or 0), media_type=kind,
        title=_clean(title or original, 200),
        year=_year_from_date(date), overview=_clean(item.get("overview"), 600),
        poster_path=_clean(item.get("poster_path"), 300),
        original_title=_clean(original or "", 200),
    )


def _synthetic_record(movie: Any) -> Tuple[MetadataRecord, str]:
    movie_id = str(getattr(movie, "movie_id", "") or "")
    title = str(getattr(movie, "title", "") or "Synthetic Movie")
    samples = {
        "synthetic-signal": ("A fictional crew follows an impossible signal across a quiet moon.", "Sci-Fi", "Drama", 86, 7.8, "Ava Sample", ("Milo Fixture", "Rae Example")),
        "synthetic-garden": ("A fictional documentary about a garden growing in orbit.", "Documentary", "Short", 25, 7.4, "Nora Example", ("Iris Fixture",)),
        "synthetic-tram": ("A fictional night conductor takes the last tram through a sleeping city.", "Drama", "Mystery", 30, 7.6, "Theo Sample", ("Luca Fixture", "Mina Example")),
        "synthetic-reel": ("An original colour-bar test reel for MattFlix Cinema.", "Test", "Short", 15, 6.0, "MattFlix Sample Unit", ("Test Pattern",)),
    }
    overview, g1, g2, runtime, rating, director, cast = samples.get(
        movie_id,
        ("An original fictional MattFlix sample title used only for offline previews.", "Sample", "Short", 20, 7.0, "MattFlix Sample Unit", ("Sample Performer",)),
    )
    poster = SAMPLE_POSTER_PATH if os.path.isfile(SAMPLE_POSTER_PATH) else ""
    return MetadataRecord(
        media_type="synthetic", tmdb_id=0, title=title, original_title=title,
        overview=overview, release_date="2026-01-01", year=2026, runtime=runtime,
        genres=(g1, g2), cast=tuple((actor, "Fictional cast") for actor in cast),
        directors=(director,), rating=rating, poster_path="",
        trailer_url="", trailer_name="",
        source="synthetic", attribution="FICTIONAL SAMPLE METADATA - NOT A REAL MOVIE", updated=time.time(),
    ), poster


class MetadataService:
    """Optional TMDB lookup, private cache, artwork download and manual match."""

    def __init__(
        self,
        *,
        state_dir: Optional[str] = None,
        cache_dir: Optional[str] = None,
        env: Optional[Mapping[str, str]] = None,
        config_path: Optional[str] = None,
        transport: Optional[Callable[..., Any]] = None,
        timeout: float = 10.0,
        cache_ttl: float = DEFAULT_CACHE_TTL,
    ) -> None:
        source_env = os.environ if env is None else env
        default_state = os.path.join(os.path.expanduser("~"), ".config", "catflix", "cinema")
        default_cache = os.path.join(os.path.expanduser("~"), ".cache", "catflix", "metadata")
        self.state_dir = os.path.abspath(state_dir or str(source_env.get("CATFLIX_CINEMA_STATE_DIR", "") or default_state))
        self.cache_dir = os.path.abspath(cache_dir or str(source_env.get("CATFLIX_METADATA_CACHE_DIR", "") or default_cache))
        self.env = dict(source_env)
        self.config_path = config_path
        self._transport = transport
        self._timeout = timeout
        self.cache_ttl = max(0.0, float(cache_ttl))
        self.matches_path = os.path.join(self.state_dir, "metadata_matches.json")
        self._matches: Optional[Dict[str, Any]] = None
        self._credentials = load_credentials(source_env, config_path)
        self.last_error = ""

    @property
    def configured(self) -> bool:
        return self._credentials.configured

    def _client(self) -> TmdbClient:
        return TmdbClient(self._credentials, transport=self._transport, timeout=self._timeout)

    # -- private cache -------------------------------------------------------
    def _cache_file(self, key: str) -> str:
        digest = hashlib.sha256(key.encode("utf-8", "replace")).hexdigest()
        return os.path.join(self.cache_dir, f"{digest}.json")

    def _cache_get(self, key: str) -> Any:
        path = self._cache_file(key)
        raw = _read_json(path)
        if not isinstance(raw, dict):
            return None
        if float(raw.get("expires") or 0.0) < time.time():
            return None
        return raw.get("payload")

    def _cache_put(self, key: str, payload: Any) -> None:
        os.makedirs(self.cache_dir, mode=0o700, exist_ok=True)
        try:
            os.chmod(self.cache_dir, 0o700)
        except OSError:
            pass
        _write_json(self._cache_file(key), {
            "key": key, "expires": time.time() + self.cache_ttl, "payload": payload,
        })

    def _api(self, path: str, params: Optional[Mapping[str, Any]] = None) -> Any:
        key = path + "?" + urllib.parse.urlencode({str(k): str(v) for k, v in (params or {}).items()})
        cached = self._cache_get(key)
        if cached is not None:
            return cached
        if not self.configured:
            raise RuntimeError("TMDB CREDENTIAL NOT CONFIGURED")
        payload = self._client()._request(path, params)
        if payload is not None:
            self._cache_put(key, payload)
        return payload

    # -- manual match storage ------------------------------------------------
    def _load_matches(self) -> Dict[str, Any]:
        if self._matches is not None:
            return self._matches
        raw = _read_json(self.matches_path)
        self._matches = dict(raw) if isinstance(raw, dict) else {}
        return self._matches

    def _save_matches(self) -> None:
        os.makedirs(self.state_dir, mode=0o700, exist_ok=True)
        _write_json(self.matches_path, self._load_matches())

    @staticmethod
    def media_key(movie: Any) -> str:
        if isinstance(movie, Mapping):
            movie_id = str(movie.get("movie_id") or "")
            title = str(movie.get("title") or "")
            media_kind = str(movie.get("media_kind") or "movie")
            series = str(movie.get("series") or "")
        else:
            movie_id = str(getattr(movie, "movie_id", "") or "")
            title = str(getattr(movie, "title", "") or "")
            media_kind = str(getattr(movie, "media_kind", "movie") or "movie")
            series = str(getattr(movie, "series", "") or "")
        if media_kind == "episode" and series:
            return f"tv:{normalize_title(series)}"
        return movie_id or f"{media_kind}:{normalize_title(title)}"

    def match_for(self, movie: Any) -> Optional[Dict[str, Any]]:
        entry = self._load_matches().get(self.media_key(movie))
        return dict(entry) if isinstance(entry, dict) else None

    # -- lookup --------------------------------------------------------------
    def _media_type_for(self, movie: Any) -> str:
        if isinstance(movie, Mapping):
            kind = str(movie.get("media_kind") or "movie")
            series = str(movie.get("series") or "")
        else:
            kind = str(getattr(movie, "media_kind", "movie") or "movie")
            series = str(getattr(movie, "series", "") or "")
        return "tv" if kind == "episode" or series else "movie"

    @staticmethod
    def _movie_field(movie: Any, name: str, default: Any = "") -> Any:
        if isinstance(movie, Mapping):
            return movie.get(name, default)
        return getattr(movie, name, default)

    def _query_title_year(self, movie: Any) -> Tuple[str, int]:
        media_type = self._media_type_for(movie)
        title_field = _clean(self._movie_field(movie, "title"), 400)
        series_field = _clean(self._movie_field(movie, "series"), 400)
        path = _clean(self._movie_field(movie, "path"), 1000)
        try:
            year = int(self._movie_field(movie, "year", 0) or 0)
        except (TypeError, ValueError):
            year = 0
        path_name = os.path.basename(path) if path else ""
        path_parsed = parse_media_filename(path_name) if path_name else None
        title_parsed = parse_media_filename(title_field) if title_field else None
        if media_type == "tv":
            source = series_field or (title_parsed.title if title_parsed else "") or title_field
            parsed_series = parse_media_filename(source) if source else None
            title = (parsed_series.title if parsed_series and parsed_series.episode else source) or source
            if parsed_series is not None and parsed_series.episode:
                title = parsed_series.title or source
            if not year and path:
                year = year_from_series_path(path)
            if not year and path_parsed is not None:
                year = int(path_parsed.year or 0)
        else:
            if path_parsed is not None and path_parsed.title and path_parsed.title != "Untitled":
                title = path_parsed.title
            elif title_parsed is not None and title_parsed.title and title_parsed.title != "Untitled":
                title = title_parsed.title
            else:
                title = title_field
            if not year and path_parsed is not None:
                year = int(path_parsed.year or 0)
            if not year and title_parsed is not None:
                year = int(title_parsed.year or 0)
        title = re.sub(r"(?i)\s+S\d{1,2}E\d{1,3}.*$", "", title).strip()
        return title, int(year or 0)

    def suggest(self, movie: Any, *, limit: int = 8) -> MetadataLookup:
        """Return confidence-scored candidates without saving an automatic match."""
        source = str(self._movie_field(movie, "source") or "")
        if source == "synthetic":
            record, poster_local = _synthetic_record(movie)
            if poster_local:
                record._sample_poster = poster_local
            return MetadataLookup(record=record, status="synthetic", message="FICTIONAL SAMPLE METADATA")
        if not self.configured:
            return MetadataLookup(
                record=None, status="unavailable",
                message="TMDB KEY NOT SET - SET CATFLIX_TMDB_API_KEY AND PRESS M",
            )
        title, year = self._query_title_year(movie)
        if not title:
            return MetadataLookup(record=None, status="none", message="NO TITLE TO MATCH")
        media_type = self._media_type_for(movie)

        def _search(search_title: str) -> List[Dict[str, Any]]:
            results = self._api(f"/search/{'tv' if media_type == 'tv' else 'movie'}", {
                "query": search_title, "include_adult": "false", "page": 1,
                **({"year": year} if year and media_type == "movie" else {}),
                **({"first_air_date_year": year} if year and media_type == "tv" else {}),
            })
            items = results.get("results") if isinstance(results, Mapping) else []
            return [dict(item) for item in (items if isinstance(items, list) else []) if isinstance(item, Mapping)][:max(1, int(limit))]

        try:
            raw_items = _search(title)
            effective_title = title
            if not raw_items:
                # Library folders/files can append an underscore provider ID
                # (for example "Show_119" or "Title_5806_360p").  Retry
                # once without one trailing numeric group; scores are checked
                # against the fallback title so fuzzy guesses cannot auto-save.
                fallback = re.sub(r"(?i)\s+\d{1,10}$", "", title).strip()
                if fallback and fallback != title:
                    raw_items = _search(fallback)
                    if raw_items:
                        effective_title = fallback
        except Exception as exc:
            self.last_error = type(exc).__name__
            return MetadataLookup(
                record=None, status="unavailable",
                message="TMDB UNAVAILABLE - CACHED DATA USED WHEN AVAILABLE",
            )
        if not raw_items:
            return MetadataLookup(record=None, status="none", candidates=(), message="NO TMDB MATCH - PRESS M TO SEARCH")
        base = [candidate_from_result(item, media_type) for item in raw_items]
        decision = choose_match(
            effective_title, year,
            [
                {"title": item.title, "original_title": item.original_title, "year": item.year}
                for item in base
            ],
        )
        score_by_index = {int(row["index"]): row for row in decision["scores"]}
        enriched = [
            dataclasses.replace(
                item,
                confidence=float(score_by_index[idx]["confidence"]),
                match_type=str(score_by_index[idx]["match_type"]),
                year_delta=int(score_by_index[idx]["year_delta"]),
            )
            for idx, item in enumerate(base)
        ]
        ordered = sorted(
            enriched,
            key=lambda item: (-item.confidence, abs(item.year_delta), item.title.lower()),
        )
        return MetadataLookup(
            record=None, status=str(decision["status"]), candidates=tuple(ordered),
            message=str(decision["message"]),
            confidence=float(decision["confidence"]),
            margin=float(decision["margin"]),
        )

    def _record_for_tv(self, raw: Mapping[str, Any], movie: Any) -> MetadataRecord:
        record = _record_from_details(raw, "tv")
        season_num = int(getattr(movie, "season", 0) or 0)
        if season_num > 0:
            cached = self._api(f"/tv/{record.tmdb_id}/season/{season_num}", {"language": "en-US"})
            if isinstance(cached, Mapping):
                episodes = _season_episodes(cached)
                info = record.season(season_num)
                if info is not None:
                    info.episodes = episodes
                    if cached.get("overview"):
                        info.overview = _clean(cached.get("overview"))
                else:
                    record.seasons = tuple(sorted(
                        list(record.seasons) + [SeasonInfo(
                            season_number=season_num, name=_clean(cached.get("name"), 200),
                            overview=_clean(cached.get("overview")),
                            poster_path=_clean(cached.get("poster_path"), 300),
                            episode_count=len(episodes), episodes=episodes,
                        )], key=lambda item: item.season_number,
                    ))
        return record

    def lookup(self, movie: Any, *, refresh: bool = False) -> MetadataLookup:
        """Return metadata for a movie/episode; never raises on failure."""
        source = str(getattr(movie, "source", "") or (movie.get("source") if isinstance(movie, Mapping) else "") or "")
        if source == "synthetic":
            record, poster_local = _synthetic_record(movie)
            if poster_local:
                # Synthetic sample poster is a public fictional asset, not a TMDB path.
                record._sample_poster = poster_local
            return MetadataLookup(record=record, status="synthetic", message="FICTIONAL SAMPLE METADATA")
        media_type = self._media_type_for(movie)
        entry = self.match_for(movie)
        if not self.configured and not entry:
            return MetadataLookup(
                record=None, status="unavailable",
                message="TMDB KEY NOT SET - SET CATFLIX_TMDB_API_KEY AND PRESS M",
            )
        try:
            if entry and int(entry.get("tmdb_id") or 0) > 0:
                kind = str(entry.get("media_type") or media_type)
                raw = self._api(f"/{kind}/{int(entry['tmdb_id'])}", {"append_to_response": "videos,credits", "language": "en-US"})
                if isinstance(raw, Mapping):
                    record = self._record_for_tv(raw, movie) if kind == "tv" else _record_from_details(raw, "movie")
                    return MetadataLookup(
                        record=record, status="matched",
                        message="MANUAL MATCH" if entry.get("manual") else "MATCHED",
                        confidence=float(entry.get("confidence") or (1.0 if entry.get("manual") else 0.0)),
                    )
            suggestion = self.suggest(movie)
            if suggestion.status != "matched" or not suggestion.candidates:
                return suggestion
            chosen = suggestion.candidates[0]
            self._save_auto_match(movie, chosen)
            raw = self._api(f"/{chosen.media_type}/{chosen.tmdb_id}", {"append_to_response": "videos,credits", "language": "en-US"})
            if not isinstance(raw, Mapping):
                return MetadataLookup(
                    record=None, status="none", candidates=suggestion.candidates,
                    message="TMDB DETAILS UNAVAILABLE", confidence=suggestion.confidence,
                    margin=suggestion.margin,
                )
            record = self._record_for_tv(raw, movie) if chosen.media_type == "tv" else _record_from_details(raw, "movie")
            return MetadataLookup(
                record=record, status="matched", candidates=suggestion.candidates,
                message="MATCHED", confidence=suggestion.confidence, margin=suggestion.margin,
            )
        except Exception as exc:
            self.last_error = type(exc).__name__
            return MetadataLookup(record=None, status="unavailable", message="TMDB UNAVAILABLE - CACHED DATA USED WHEN AVAILABLE")

    def _save_auto_match(self, movie: Any, candidate: MatchCandidate) -> None:
        key = self.media_key(movie)
        if key in self._load_matches():
            return
        self._load_matches()[key] = {
            "tmdb_id": candidate.tmdb_id, "media_type": candidate.media_type,
            "title": candidate.title, "year": candidate.year, "manual": False,
            "confidence": candidate.confidence, "match_type": candidate.match_type,
            "updated": time.time(),
        }
        self._save_matches()

    def ensure_season(self, record: MetadataRecord, season_number: int) -> MetadataRecord:
        """Load season description and episode list into an existing record."""
        if record is None or record.media_type != "tv" or record.tmdb_id <= 0:
            return record
        season_number = int(season_number)
        info = record.season(season_number)
        if info is not None and info.episodes:
            return record
        try:
            raw = self._api(f"/tv/{record.tmdb_id}/season/{season_number}", {"language": "en-US"})
        except Exception as exc:
            self.last_error = type(exc).__name__
            return record
        if not isinstance(raw, Mapping):
            return record
        episodes = _season_episodes(raw)
        if info is not None:
            info.episodes = episodes
            if raw.get("overview"):
                info.overview = _clean(raw.get("overview"))
            if raw.get("name"):
                info.name = _clean(raw.get("name"), 200)
        else:
            record.seasons = tuple(sorted(
                list(record.seasons) + [SeasonInfo(
                    season_number=season_number, name=_clean(raw.get("name"), 200),
                    overview=_clean(raw.get("overview")),
                    poster_path=_clean(raw.get("poster_path"), 300),
                    episode_count=len(episodes), episodes=episodes,
                )], key=lambda item: item.season_number,
            ))
        return record

    def search_candidates(self, query: str, media_type: str = "movie", year: Optional[int] = None) -> List[MatchCandidate]:
        """Search TMDB for manual correction; returns [] when unconfigured/offline."""
        if not self.configured or not str(query or "").strip():
            return []
        try:
            data = self._api(f"/search/{'tv' if media_type == 'tv' else 'movie'}", {
                "query": str(query), "include_adult": "false", "page": 1,
                **({"year": year} if year and media_type == "movie" else {}),
            })
        except Exception as exc:
            self.last_error = type(exc).__name__
            return []
        items = data.get("results") if isinstance(data, Mapping) else []
        return [
            candidate_from_result(item, media_type)
            for item in (items if isinstance(items, list) else []) if isinstance(item, Mapping)
        ][:8]

    def set_manual_match(self, movie: Any, tmdb_id: int, media_type: Optional[str] = None) -> MetadataLookup:
        """Save a manual correction and return the fetched metadata."""
        if not self.configured:
            return MetadataLookup(record=None, status="unavailable", message="TMDB KEY NOT SET")
        kind = "tv" if (media_type or self._media_type_for(movie)) == "tv" else "movie"
        key = self.media_key(movie)
        entry = {
            "tmdb_id": int(tmdb_id), "media_type": kind, "manual": True,
            "confidence": 1.0, "updated": time.time(),
        }
        try:
            raw = self._api(f"/{kind}/{int(tmdb_id)}", {"append_to_response": "videos,credits", "language": "en-US"})
            if isinstance(raw, Mapping):
                record = self._record_for_tv(raw, movie) if kind == "tv" else _record_from_details(raw, "movie")
                entry["title"] = record.title
                entry["year"] = record.year
                self._load_matches()[key] = entry
                self._save_matches()
                return MetadataLookup(record=record, status="matched", message="MANUAL MATCH SAVED", confidence=1.0)
        except Exception as exc:
            self.last_error = type(exc).__name__
        return MetadataLookup(record=None, status="unavailable", message="TMDB UNAVAILABLE - MANUAL MATCH NOT SAVED")

    def clear_manual_match(self, movie: Any) -> None:
        key = self.media_key(movie)
        if key in self._load_matches():
            del self._load_matches()[key]
            self._save_matches()

    # -- artwork -------------------------------------------------------------
    def artwork_path(self, record: Optional[MetadataRecord], kind: str = "poster") -> str:
        """Return a local private artwork path or the bundled fictional sample."""
        if record is not None and record.source == "synthetic":
            sample = getattr(record, "_sample_poster", "") or SAMPLE_POSTER_PATH
            return sample if os.path.isfile(sample) else ""
        if record is None:
            return ""
        remote = record.poster_path if kind == "poster" else record.backdrop_path
        if not remote:
            return ""
        if not str(remote).startswith("/"):
            safe = re.sub(r"[^A-Za-z0-9_.-]", "_", str(remote))
            local = os.path.join(self.cache_dir, "artwork", safe)
            return local if os.path.isfile(local) else ""
        if not self.configured:
            return ""
        base = TMDB_IMAGE_BASE if kind == "poster" else TMDB_BACKDROP_BASE
        url = base + remote
        safe_name = hashlib.sha256(f"{kind}:{remote}".encode("utf-8")).hexdigest() + ".img"
        art_dir = os.path.join(self.cache_dir, "artwork")
        dest = os.path.join(art_dir, safe_name)
        if os.path.isfile(dest) and os.path.getsize(dest) > 0:
            return dest
        try:
            os.makedirs(art_dir, mode=0o700, exist_ok=True)
            headers = {"Accept": "image/*"}
            if self._credentials.read_access_token:
                headers["Authorization"] = f"Bearer {self._credentials.read_access_token}"
            if self._transport is not None:
                data = self._transport(url, headers, self._timeout)
            else:
                request = urllib.request.Request(url, headers=headers, method="GET")
                with urllib.request.urlopen(request, timeout=self._timeout) as response:
                    data = response.read(MAX_ARTWORK_BYTES + 1)
            if isinstance(data, Mapping):
                return ""
            if not isinstance(data, (bytes, bytearray)):
                return ""
            data = bytes(data)
            if len(data) > MAX_ARTWORK_BYTES or len(data) < 16:
                return ""
            if not _atomic_write(dest, data, 0o600):
                return ""
            return dest
        except Exception as exc:
            self.last_error = type(exc).__name__
            return ""


__all__ = [
    "ATTRIBUTION",
    "MatchCandidate",
    "MetadataLookup",
    "MetadataRecord",
    "MetadataService",
    "SeasonInfo",
    "TmdbClient",
    "TmdbCredentials",
    "load_credentials",
    "normalize_title",
]

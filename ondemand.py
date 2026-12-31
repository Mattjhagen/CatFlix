"""Local on-demand catalog service for Midnight Elite.

Wraps the existing private CinemaService catalog, watch state and optional
TMDB metadata service.  All state is local and uses the existing private
Cinema state files; no media is copied or modified here.
"""

from __future__ import annotations

import os
import re
import time
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

FILTERS: Tuple[Tuple[str, str], ...] = (
    ("all", "ALL TITLES"),
    ("continue", "CONTINUE WATCHING"),
    ("mylist", "MY LIST"),
    ("recent", "RECENTLY ADDED"),
    ("recommended", "FOR YOU"),
)

GENERIC_GENRES = {"cinema", "movie", "movies", "series", "tv", "episode", "clip", "video"}
_HIDDEN = re.compile(r"[\uf020-\uf0ff]")
_SPACES = re.compile(r"\s+")


def clean_title(value: Any) -> str:
    text = _HIDDEN.sub("'", str(value or ""))
    text = _SPACES.sub(" ", text).strip()
    return text or "Untitled"


def _norm_genres(values: Iterable[Any]) -> Tuple[str, ...]:
    result: List[str] = []
    for value in values or ():
        text = str(value or "").strip().lower()
        if not text or text in GENERIC_GENRES or text in result:
            continue
        result.append(text)
    return tuple(result)


def format_duration(seconds: Any) -> str:
    try:
        value = max(0, int(float(seconds or 0)))
    except (TypeError, ValueError):
        value = 0
    if value <= 0:
        return "--:--"
    hours, rem = divmod(value, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


class OnDemandService:
    """Read-only catalog queries plus persistent local viewing state."""

    def __init__(self, cinema_service: Any, metadata_service: Any = None) -> None:
        self.service = cinema_service
        self.metadata_service = metadata_service
        self._info_cache: Dict[str, Dict[str, Any]] = {}
        self._series_info_cache: Dict[str, Dict[str, Any]] = {}
        self._local_overrides: Dict[str, Any] = {}

    # ------------------------------------------------------------------ catalog
    def _raw_movies(self) -> List[Any]:
        if self.service is None:
            return []
        try:
            rows = list(self.service.movies() or [])
        except Exception:
            return []
        return [m for m in rows if str(getattr(m, "media_kind", "movie") or "movie") not in ("clip", "incomplete")]

    def movies(self) -> List[Any]:
        return [m for m in self._raw_movies() if str(getattr(m, "media_kind", "movie") or "movie") == "movie"]

    def episodes(self) -> List[Any]:
        rows = [m for m in self._raw_movies() if str(getattr(m, "media_kind", "") or "") == "episode"]
        rows.sort(key=lambda m: (
            str(getattr(m, "series", "")).lower(), int(getattr(m, "season", 0) or 0),
            int(getattr(m, "episode", 0) or 0), str(getattr(m, "movie_id", "")),
        ))
        return rows

    def all_media(self) -> List[Any]:
        return self.movies() + self.episodes()

    def register_local_media(self, movie: Any) -> Any:
        """Expose one verified local download to playback without catalog writes."""
        movie_id = str(getattr(movie, "movie_id", "") or "")
        if movie_id:
            self._local_overrides[movie_id] = movie
            self._info_cache.pop(movie_id, None)
        return movie

    def find(self, movie_id: str) -> Optional[Any]:
        needle = str(movie_id or "")
        if not needle:
            return None
        if needle in self._local_overrides:
            return self._local_overrides[needle]
        if self.service is not None:
            try:
                found = self.service.find_movie(needle)
                if found is not None:
                    return found
            except Exception:
                pass
        for movie in self._raw_movies():
            if str(getattr(movie, "movie_id", "")) == needle:
                return movie
        return None

    def series(self) -> List[Any]:
        if self.service is None:
            return []
        try:
            rows = list(self.service.catalog_series() or [])
            if rows:
                return rows
        except Exception:
            pass
        groups: Dict[str, List[Any]] = {}
        for movie in self.episodes():
            name = str(getattr(movie, "series", "") or "")
            if name:
                groups.setdefault(name, []).append(movie)
        from types import SimpleNamespace

        return [
            SimpleNamespace(
                title=name, episode_count=len(items),
                season_count=len({int(getattr(m, "season", 0) or 0) for m in items}), year=0,
            )
            for name, items in sorted(groups.items(), key=lambda pair: pair[0].lower())
        ]

    def _series_name(self, series: Any) -> str:
        return str(series if isinstance(series, str) else getattr(series, "title", "") or "")

    def episodes_for(self, series: Any, season: Optional[int] = None) -> List[Any]:
        key = self._series_name(series).strip().lower()
        rows = [m for m in self.episodes() if str(getattr(m, "series", "")).strip().lower() == key]
        if season is not None:
            rows = [m for m in rows if int(getattr(m, "season", 0) or 0) == int(season)]
        return rows

    def seasons_for(self, series: Any) -> List[int]:
        return sorted({int(getattr(m, "season", 0) or 0) for m in self.episodes_for(series)})

    # ------------------------------------------------------------------ metadata
    def info(self, movie: Any) -> Dict[str, Any]:
        movie_id = str(getattr(movie, "movie_id", "") or "")
        if movie_id and movie_id in self._info_cache:
            return self._info_cache[movie_id]
        kind = str(getattr(movie, "media_kind", "movie") or "movie")
        raw_series = str(getattr(movie, "series", "") or "")
        series_raw = clean_title(raw_series) if raw_series else ""
        record = None
        status = "local"
        meta = self.metadata_service
        if meta is None and self.service is not None:
            meta = getattr(self.service, "metadata_service", None)
        lookup_movie = movie
        cached_series = self._series_info_cache.get(series_raw.lower()) if kind == "episode" and series_raw else None
        if cached_series is not None:
            record = cached_series.get("_record")
            status = str(cached_series.get("metadata_status") or "local")
        elif meta is not None:
            # Keep catalog lists fast and offline-safe: only resolve titles that
            # already have an approved metadata match, plus synthetic samples.
            has_match = True
            match_for = getattr(meta, "match_for", None)
            if callable(match_for) and str(getattr(movie, "source", "") or "") != "synthetic":
                try:
                    has_match = match_for(movie) is not None
                except Exception:
                    has_match = False
            if has_match:
                try:
                    lookup = meta.lookup(lookup_movie)
                    record = getattr(lookup, "record", None)
                    status = str(getattr(lookup, "status", "") or "local")
                except Exception:
                    record = None
        poster = backdrop = ""
        if record is not None and meta is not None:
            try:
                poster = str(meta.artwork_path(record, "poster") or "")
            except Exception:
                poster = ""
            try:
                backdrop = str(meta.artwork_path(record, "backdrop") or "")
            except Exception:
                backdrop = ""
        if cached_series is not None:
            poster = str(cached_series.get("poster") or poster)
            backdrop = str(cached_series.get("backdrop") or backdrop)
        title = clean_title(getattr(record, "display_title", "") if record is not None else getattr(movie, "title", ""))
        overview = str(getattr(record, "overview", "") or "").strip() if record is not None else ""
        genres = _norm_genres(getattr(movie, "genres", ()) or ())
        if not genres and record is not None:
            genres = _norm_genres(getattr(record, "genres", ()) or ())
        info = {
            "movie_id": movie_id,
            "title": title,
            "series": series_raw,
            "season": int(getattr(movie, "season", 0) or 0),
            "episode": int(getattr(movie, "episode", 0) or 0),
            "kind": kind,
            "overview": str(cached_series.get("overview") or "") if cached_series is not None else overview,
            "year": int(getattr(record, "year", 0) or 0),
            "rating": float(getattr(record, "rating", 0.0) or 0.0),
            "runtime": int(getattr(record, "runtime", 0) or 0),
            "genres": tuple(cached_series.get("genres") or genres) if cached_series is not None else genres,
            "poster": poster,
            "backdrop": backdrop,
            "metadata_status": status,
            "duration": float(getattr(movie, "effective_duration", getattr(movie, "duration", 0.0)) or 0.0),
            "resolution": (
                f"{int(getattr(movie, 'width', 0) or 0)}x{int(getattr(movie, 'height', 0) or 0)}"
                if int(getattr(movie, "width", 0) or 0) > 0 else ""
            ),
        }
        if movie_id:
            self._info_cache[movie_id] = info
        if kind == "episode" and series_raw and cached_series is None:
            stored = dict(info)
            stored["movie_id"] = ""
            stored["_record"] = record
            self._series_info_cache[series_raw.lower()] = stored
        return info

    # ------------------------------------------------------------------ watch state
    @property
    def state(self) -> Any:
        return getattr(self.service, "state", None) if self.service is not None else None

    def progress_entry(self, movie: Any) -> Dict[str, Any]:
        movie_id = str(getattr(movie, "movie_id", "") or "")
        if not movie_id:
            return {}
        state = self.state
        if state is not None:
            try:
                entry = state.entry(movie_id)
                if isinstance(entry, dict):
                    return dict(entry)
            except Exception:
                pass
        catalog = getattr(self.service, "media_catalog", None) if self.service is not None else None
        if catalog is not None:
            try:
                entry = catalog.watch_entry(movie_id)
                if isinstance(entry, dict):
                    return dict(entry)
            except Exception:
                pass
        return {}

    def progress_fraction(self, movie: Any) -> float:
        entry = self.progress_entry(movie)
        try:
            position = float(entry.get("position") or 0.0)
            duration = float(entry.get("duration") or getattr(movie, "effective_duration", 0.0) or 0.0)
        except (TypeError, ValueError):
            return 0.0
        if duration <= 0.0:
            return 0.0
        return max(0.0, min(1.0, position / duration))

    def resume_position(self, movie: Any) -> float:
        entry = self.progress_entry(movie)
        if not entry or entry.get("finished"):
            return 0.0
        try:
            position = float(entry.get("position") or 0.0)
            duration = float(entry.get("duration") or getattr(movie, "effective_duration", 0.0) or 0.0)
        except (TypeError, ValueError):
            return 0.0
        if position < 5.0:
            return 0.0
        if duration > 0.0 and position >= max(0.0, duration - 5.0):
            return 0.0
        return position

    def record_progress(self, movie: Any, position: float, duration: float = 0.0, *, finished: bool = False) -> None:
        if movie is None or self.service is None:
            return
        try:
            self.service.record_progress(movie, max(0.0, float(position)), bool(finished))
        except Exception:
            pass

    def is_favorite(self, movie: Any) -> bool:
        state = self.state
        movie_id = str(getattr(movie, "movie_id", "") or "")
        try:
            return bool(state.is_favorite(movie_id)) if state is not None and movie_id else False
        except Exception:
            return False

    def toggle_favorite(self, movie: Any) -> bool:
        if movie is None or self.service is None:
            return False
        try:
            return bool(self.service.toggle_favorite(movie))
        except Exception:
            return False

    def is_in_my_list(self, movie: Any) -> bool:
        state = self.state
        movie_id = str(getattr(movie, "movie_id", "") or "")
        if state is None or not movie_id:
            return False
        try:
            if hasattr(state, "is_watchlisted") and state.is_watchlisted(movie_id):
                return True
            return movie_id in list(getattr(state, "watchlist", ()) or ())
        except Exception:
            return False

    def toggle_my_list(self, movie: Any) -> bool:
        if movie is None or self.service is None:
            return False
        try:
            if hasattr(self.service, "toggle_watchlist"):
                return bool(self.service.toggle_watchlist(movie))
            state = self.state
            if state is not None and hasattr(state, "toggle_watchlist"):
                return bool(state.toggle_watchlist(str(getattr(movie, "movie_id", ""))))
        except Exception:
            pass
        return False

    def next_episode(self, movie: Any) -> Optional[Any]:
        if movie is None or str(getattr(movie, "media_kind", "")) != "episode":
            return None
        if self.service is not None:
            try:
                found = self.service.next_episode(movie)
                if found is not None:
                    return found
            except Exception:
                pass
        current_series = str(getattr(movie, "series", "") or "").strip().lower()
        current_key = (int(getattr(movie, "season", 0) or 0), int(getattr(movie, "episode", 0) or 0))
        for item in self.episodes():
            if str(getattr(item, "series", "") or "").strip().lower() != current_series:
                continue
            if (int(getattr(item, "season", 0) or 0), int(getattr(item, "episode", 0) or 0)) > current_key:
                return item
        return None

    # ------------------------------------------------------------------ browse lists
    def continue_watching(self, base: Optional[Sequence[Any]] = None) -> List[Any]:
        source = list(base) if base is not None else self.all_media()
        rows: List[Tuple[float, Any]] = []
        for movie in source:
            entry = self.progress_entry(movie)
            if not entry or entry.get("finished"):
                continue
            try:
                position = float(entry.get("position") or 0.0)
                duration = float(entry.get("duration") or getattr(movie, "effective_duration", 0.0) or 0.0)
                updated = float(entry.get("updated") or 0.0)
            except (TypeError, ValueError):
                continue
            if position >= 5.0 and (duration <= 0.0 or position < max(0.0, duration - 5.0)):
                rows.append((updated, movie))
        rows.sort(key=lambda pair: (-pair[0], str(getattr(pair[1], "title", "")).lower()))
        return [movie for _updated, movie in rows]

    def my_list(self, base: Optional[Sequence[Any]] = None) -> List[Any]:
        source = list(base) if base is not None else self.all_media()
        state = self.state
        if state is None:
            return []
        ids: List[str] = []
        try:
            ids.extend(str(x) for x in (getattr(state, "favorites", ()) or ()))
            ids.extend(str(x) for x in (getattr(state, "watchlist", ()) or ()))
        except Exception:
            return []
        wanted = {value for value in ids if value}
        order = {value: index for index, value in enumerate(ids)}
        rows = [m for m in source if str(getattr(m, "movie_id", "")) in wanted]
        rows.sort(key=lambda m: order.get(str(getattr(m, "movie_id", "")), 999))
        return rows

    def recently_added(self, base: Optional[Sequence[Any]] = None, limit: int = 30) -> List[Any]:
        source = list(base) if base is not None else self.all_media()
        rows = sorted(
            source,
            key=lambda m: (-float(getattr(m, "mtime", 0.0) or 0.0), str(getattr(m, "title", "")).lower()),
        )
        return rows[: max(1, int(limit))]

    def _movie_genres(self, movie: Any) -> set[str]:
        genres = set(_norm_genres(getattr(movie, "genres", ()) or ()))
        movie_id = str(getattr(movie, "movie_id", "") or "")
        cached = self._info_cache.get(movie_id)
        if cached is not None:
            genres.update(_norm_genres(cached.get("genres") or ()))
        if str(getattr(movie, "media_kind", "")) == "episode":
            series_cached = self._series_info_cache.get(clean_title(getattr(movie, "series", "")).lower())
            if series_cached is not None:
                genres.update(_norm_genres(series_cached.get("genres") or ()))
        if not genres and str(getattr(movie, "source", "") or "") != "synthetic":
            try:
                genres.update(_norm_genres(self.info(movie).get("genres") or ()))
            except Exception:
                pass
        return genres

    def genre_affinity(self) -> Dict[str, float]:
        """Build a local taste profile from favorites, list and viewing history."""
        weights: Dict[str, float] = {}
        state = self.state
        if state is None:
            return weights
        sources: List[Tuple[Sequence[Any], float]] = (
            (getattr(state, "favorites", ()) or (), 3.0),
            (getattr(state, "watchlist", ()) or (), 2.0),
            (getattr(state, "recent", ()) or (), 1.5),
        )
        try:
            progress_ids = list((getattr(state, "progress", {}) or {}).keys())
        except Exception:
            progress_ids = []
        sources = sources + ((progress_ids, 1.0),)
        for ids, weight in sources:
            for movie_id in ids:
                key = str(movie_id or "")
                if not key:
                    continue
                movie = self.find(key)
                if movie is None:
                    continue
                for genre in self._movie_genres(movie):
                    weights[genre] = weights.get(genre, 0.0) + weight
        return weights

    def recommendation_reason(self, movie: Any) -> str:
        profile = self.genre_affinity()
        matched = sorted(
            (genre for genre in self._movie_genres(movie) if profile.get(genre, 0.0) > 0.0),
            key=lambda g: (-profile.get(g, 0.0), g),
        )
        if not matched:
            return ""
        return f"Because you like {matched[0].title()}"

    def recommended(
        self,
        base: Optional[Sequence[Any]] = None,
        limit: int = 30,
    ) -> List[Any]:
        """Return local-only recommendations; no remote calls or downloads."""
        source = list(base) if base is not None else self.all_media()
        profile = self.genre_affinity()
        state = self.state
        skip: set[str] = set()
        if state is not None:
            for attr in ("favorites", "watchlist"):
                try:
                    skip.update(str(x) for x in (getattr(state, attr, ()) or ()))
                except Exception:
                    pass
            for movie in source:
                entry = self.progress_entry(movie)
                if not entry:
                    continue
                try:
                    pos = float(entry.get("position") or 0.0)
                except (TypeError, ValueError):
                    pos = 0.0
                if entry.get("finished") or pos >= 5.0:
                    skip.add(str(getattr(movie, "movie_id", "")))
        # For episodic content, recommend the first episode of each series.
        first_eps: Dict[str, str] = {}
        for movie in sorted(
            [m for m in source if str(getattr(m, "media_kind", "")) == "episode"],
            key=lambda m: (
                str(getattr(m, "series", "")).lower(),
                int(getattr(m, "season", 0) or 0),
                int(getattr(m, "episode", 0) or 0),
                str(getattr(m, "movie_id", "")),
            ),
        ):
            series = str(getattr(movie, "series", "") or "").strip().lower()
            movie_id = str(getattr(movie, "movie_id", "") or "")
            if series and series not in first_eps and movie_id not in skip:
                first_eps[series] = movie_id
        first_ids = set(first_eps.values())
        scored: List[Tuple[float, float, Any]] = []
        for movie in source:
            movie_id = str(getattr(movie, "movie_id", "") or "")
            if not movie_id or movie_id in skip:
                continue
            if str(getattr(movie, "media_kind", "")) == "episode" and movie_id not in first_ids:
                continue
            genres = self._movie_genres(movie)
            score = sum(profile.get(genre, 0.0) for genre in genres)
            info = self._info_cache.get(movie_id) or {}
            try:
                rating = float(info.get("rating") or 0.0)
            except (TypeError, ValueError):
                rating = 0.0
            try:
                mtime = float(getattr(movie, "mtime", 0.0) or 0.0)
            except (TypeError, ValueError):
                mtime = 0.0
            if profile and score <= 0.0:
                continue
            scored.append((score * 10.0 + rating, mtime, movie))
        if not scored:
            # Cold start (or no genre overlap): fall back to recent catalog items.
            scored = [
                (0.0, float(getattr(m, "mtime", 0.0) or 0.0), m)
                for m in source
                if str(getattr(m, "movie_id", "") or "") not in skip
                and (
                    str(getattr(m, "media_kind", "")) != "episode"
                    or str(getattr(m, "movie_id", "") or "") in first_ids
                )
            ]
        scored.sort(key=lambda row: (
            -row[0], -row[1], str(getattr(row[2], "title", "")).lower(),
            str(getattr(row[2], "movie_id", "")),
        ))
        return [movie for _score, _mtime, movie in scored[: max(1, int(limit))]]

    def genres(self) -> List[str]:
        found: set[str] = set()
        for movie in self.all_media():
            for genre in _norm_genres(getattr(movie, "genres", ()) or ()):
                found.add(genre)
            movie_id = str(getattr(movie, "movie_id", "") or "")
            cached = self._info_cache.get(movie_id)
            if cached is not None:
                found.update(_norm_genres(cached.get("genres") or ()))
            if str(getattr(movie, "media_kind", "")) == "episode":
                series_cached = self._series_info_cache.get(clean_title(getattr(movie, "series", "")).lower())
                if series_cached is not None:
                    found.update(_norm_genres(series_cached.get("genres") or ()))
        return sorted(found, key=str.lower)

    def _matches_query(self, movie: Any, query: str) -> bool:
        needle = " ".join(str(query or "").lower().split())
        if not needle:
            return True
        info = self.info(movie) if str(getattr(movie, "source", "") or "") != "synthetic" else {}
        haystack = " ".join((
            str(getattr(movie, "title", "")), str(getattr(movie, "series", "")),
            str(info.get("title") or ""), str(info.get("overview") or ""),
            " ".join(str(g) for g in (getattr(movie, "genres", ()) or ())),
            " ".join(str(g) for g in (info.get("genres") or ())),
            str(getattr(movie, "season", "") or ""), str(getattr(movie, "episode", "") or ""),
        )).lower()
        return all(part in haystack for part in needle.split())

    def browse(
        self,
        section: str = "movies",
        filter_key: str = "all",
        genre: str = "",
        query: str = "",
    ) -> List[Any]:
        if section == "movies":
            base = self.movies()
        elif section == "series":
            base = self.episodes()
        else:
            base = self.all_media()
        key = str(filter_key or "all").lower()
        if key == "continue":
            base = self.continue_watching(base)
        elif key == "mylist":
            base = self.my_list(base)
        elif key == "recent":
            base = self.recently_added(base, limit=40)
        elif key == "recommended":
            base = self.recommended(base, limit=40)
        else:
            base = sorted(
                base,
                key=lambda m: (
                    str(getattr(m, "series", "") or "").lower(),
                    int(getattr(m, "season", 0) or 0),
                    int(getattr(m, "episode", 0) or 0),
                    str(getattr(m, "title", "")).lower(),
                    str(getattr(m, "movie_id", "")),
                ),
            )
        wanted_genre = str(genre or "").strip().lower()
        if wanted_genre:
            filtered: List[Any] = []
            for movie in base:
                genres = set(_norm_genres(getattr(movie, "genres", ()) or ()))
                movie_id = str(getattr(movie, "movie_id", "") or "")
                cached = self._info_cache.get(movie_id)
                if cached is not None:
                    genres.update(_norm_genres(cached.get("genres") or ()))
                if str(getattr(movie, "media_kind", "")) == "episode":
                    series_cached = self._series_info_cache.get(clean_title(getattr(movie, "series", "")).lower())
                    if series_cached is not None:
                        genres.update(_norm_genres(series_cached.get("genres") or ()))
                if wanted_genre in genres:
                    filtered.append(movie)
            base = filtered
        if query.strip():
            base = [m for m in base if self._matches_query(m, query)]
        return base

    def series_browse(self, query: str = "") -> List[Any]:
        needle = " ".join(str(query or "").lower().split())
        rows = self.series()
        if not needle:
            return rows
        result = []
        for series in rows:
            title = self._series_name(series)
            episodes = self.episodes_for(title)
            info = self.info(episodes[0]) if episodes else {}
            haystack = f"{title} {info.get('overview', '')} {' '.join(info.get('genres') or ())}".lower()
            if all(part in haystack for part in needle.split()):
                result.append(series)
        return result

    # ------------------------------------------------------------------ playback
    def resolve_local_path(self, movie: Any, mount: Any) -> str:
        """Resolve a playable local path without modifying the R510 library."""
        source = str(getattr(movie, "source", "") or "")
        path = str(getattr(movie, "path", "") or "")
        if source == "local":
            return path if path and os.path.isfile(path) else ""
        if source == "ssh":
            if mount is None:
                return ""
            return str(mount.local_path(path) or "")
        return ""

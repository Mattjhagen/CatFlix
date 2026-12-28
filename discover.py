"""Private, local MattFlix Discover recommendation engine.

Recommendations use only the owner's authorized local catalog, explicit
preferences (favorites, thumbs, watchlist, followed series) and local viewing
activity, optionally enriched with cached TMDB genres.  No sensitive personal
characteristics are inferred, nothing is sent to a third party here, and all
state stays in the existing private CatFlix config/state locations.
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

GENERIC_GENRES = {"cinema", "movie", "movies", "series", "tv", "episode", "clip", "video"}


def _norm_genres(values: Iterable[Any]) -> List[str]:
    result: List[str] = []
    for value in values or ():
        text = str(value or "").strip().lower()
        if not text or text in GENERIC_GENRES:
            continue
        if text not in result:
            result.append(text)
    return result


class DiscoverEngine:
    """Deterministic recommendations from explicit local signals."""

    def __init__(self, service: Any, metadata_service: Any = None) -> None:
        self.service = service
        self.metadata_service = metadata_service
        self._genre_cache: Dict[str, List[str]] = {}
        self._meta_cache: Dict[str, Any] = {}

    def refresh(self) -> None:
        self._genre_cache.clear()
        self._meta_cache.clear()

    # -- catalog helpers -----------------------------------------------------
    def movies(self) -> List[Any]:
        try:
            result = list(self.service.movies() or [])
        except Exception:
            return []
        return [m for m in result if str(getattr(m, "media_kind", "") or "") != "incomplete"]

    def find_movie(self, movie_id: str) -> Optional[Any]:
        if not movie_id:
            return None
        try:
            movie = self.service.find_movie(movie_id)
        except Exception:
            movie = None
        if movie is not None:
            return movie
        return next((m for m in self.movies() if str(getattr(m, "movie_id", "")) == movie_id), None)

    @property
    def state(self) -> Any:
        return getattr(self.service, "state", None)

    def metadata_for(self, movie: Any) -> Any:
        key = str(getattr(movie, "movie_id", "") or "")
        if not key:
            return None
        if key in self._meta_cache:
            return self._meta_cache[key]
        record = None
        if self.metadata_service is not None:
            try:
                lookup = self.metadata_service.lookup(movie)
                record = getattr(lookup, "record", None)
            except Exception:
                record = None
        self._meta_cache[key] = record
        return record

    def genres_for(self, movie: Any) -> List[str]:
        key = str(getattr(movie, "movie_id", "") or "")
        if key in self._genre_cache:
            return list(self._genre_cache[key])
        raw: List[Any] = list(getattr(movie, "genres", ()) or ())
        record = self.metadata_for(movie)
        if record is not None:
            raw.extend(getattr(record, "genres", ()) or ())
        genres = _norm_genres(raw)
        if key:
            self._genre_cache[key] = genres
        return list(genres)

    @staticmethod
    def _kind(movie: Any) -> str:
        return str(getattr(movie, "media_kind", "movie") or "movie")

    @staticmethod
    def _series_key(movie: Any) -> str:
        return str(getattr(movie, "series", "") or "").strip().lower()

    @classmethod
    def _series_title(cls, episodes: Sequence[Any]) -> str:
        for movie in episodes:
            title = str(getattr(movie, "series", "") or "").strip()
            if title:
                return title
        return ""

    def _episodes_by_series(self) -> Dict[str, List[Any]]:
        groups: Dict[str, List[Any]] = {}
        for movie in self.movies():
            if self._kind(movie) != "episode":
                continue
            key = self._series_key(movie)
            if not key:
                continue
            groups.setdefault(key, []).append(movie)
        for key in groups:
            groups[key].sort(key=lambda m: (
                int(getattr(m, "season", 0) or 0), int(getattr(m, "episode", 0) or 0),
                str(getattr(m, "title", "")).lower(), str(getattr(m, "movie_id", "")),
            ))
        return groups

    def _is_finished(self, movie: Any) -> bool:
        state = self.state
        if state is None:
            return False
        try:
            return bool(state.is_finished(movie.movie_id))
        except Exception:
            return False

    def _is_favorite(self, movie: Any) -> bool:
        state = self.state
        if state is None:
            return False
        try:
            return bool(state.is_favorite(movie.movie_id))
        except Exception:
            return False

    def _thumb(self, movie: Any) -> int:
        state = self.state
        if state is None:
            return 0
        try:
            return int(state.thumb(movie.movie_id))
        except Exception:
            return 0

    def _recent_ids(self) -> List[str]:
        state = self.state
        return [str(x) for x in (getattr(state, "recent", None) or [])[:20]]

    def _favorite_ids(self) -> List[str]:
        state = self.state
        return [str(x) for x in (getattr(state, "favorites", None) or [])]

    def _watchlist_ids(self) -> List[str]:
        state = self.state
        return [str(x) for x in (getattr(state, "watchlist", None) or [])]

    def _followed_ids(self) -> List[str]:
        state = self.state
        return [str(x) for x in (getattr(state, "followed", None) or [])]

    def _thumbs(self) -> Dict[str, int]:
        state = self.state
        return dict(getattr(state, "thumbs", None) or {})

    # -- next episode / followed series -------------------------------------
    def next_unwatched_episode(self, movie_or_series: Any) -> Optional[Any]:
        """Return the first unwatched episode in numeric season/episode order."""
        groups = self._episodes_by_series()
        key = ""
        if isinstance(movie_or_series, str):
            needle = movie_or_series.strip().lower()
            if needle in groups:
                key = needle
            else:
                found = self.find_movie(movie_or_series)
                if found is not None and self._kind(found) == "episode":
                    key = self._series_key(found)
        else:
            if self._kind(movie_or_series) == "episode":
                key = self._series_key(movie_or_series)
        if not key:
            return None
        for episode in groups.get(key, []):
            if not self._is_finished(episode) and self._thumb(episode) != -1:
                return episode
        return None

    def followed_series(self, limit: int = 12) -> List[Dict[str, Any]]:
        groups = self._episodes_by_series()
        explicit_ids = set(self._followed_ids())
        explicit_series = set()
        for movie_id in explicit_ids:
            movie = self.find_movie(movie_id)
            if movie is not None and self._kind(movie) == "episode":
                explicit_series.add(self._series_key(movie))
        favorite_ids = set(self._favorite_ids())
        favorite_series = {
            self._series_key(self.find_movie(mid))
            for mid in favorite_ids if self.find_movie(mid) is not None and self._kind(self.find_movie(mid)) == "episode"
        }
        recent_series = {
            self._series_key(self.find_movie(mid))
            for mid in self._recent_ids() if self.find_movie(mid) is not None and self._kind(self.find_movie(mid)) == "episode"
        }
        rows: List[Dict[str, Any]] = []
        for key, episodes in groups.items():
            if not episodes:
                continue
            explicit = key in explicit_series
            is_fav = key in favorite_series
            in_progress = key in recent_series
            if not (explicit or is_fav or in_progress):
                continue
            nxt = self.next_unwatched_episode(key)
            if nxt is None and not explicit:
                continue
            rows.append({
                "series": self._series_title(episodes),
                "key": key,
                "episodes": episodes,
                "next_episode": nxt,
                "watched_count": sum(1 for ep in episodes if self._is_finished(ep)),
                "total_episodes": len(episodes),
                "explicit": explicit,
            })
        rows.sort(key=lambda r: (0 if r["explicit"] else 1, 0 if r["next_episode"] is not None else 1, r["series"].lower()))
        return rows[: max(1, int(limit))]

    # -- explicit preference weighting --------------------------------------
    def genre_preferences(self, limit: int = 8) -> List[Tuple[str, float]]:
        weights: Dict[str, float] = {}
        for mid in self._favorite_ids():
            movie = self.find_movie(mid)
            if movie is None:
                continue
            for genre in self.genres_for(movie):
                weights[genre] = weights.get(genre, 0.0) + 3.0
        for mid, rating in self._thumbs().items():
            movie = self.find_movie(mid)
            if movie is None:
                continue
            for genre in self.genres_for(movie):
                weights[genre] = weights.get(genre, 0.0) + (4.0 if rating > 0 else -5.0)
        for mid in self._watchlist_ids():
            movie = self.find_movie(mid)
            if movie is None:
                continue
            for genre in self.genres_for(movie):
                weights[genre] = weights.get(genre, 0.0) + 2.0
        for idx, mid in enumerate(self._recent_ids()):
            movie = self.find_movie(mid)
            if movie is None:
                continue
            weight = 1.5 if idx < 5 else 0.75
            for genre in self.genres_for(movie):
                weights[genre] = weights.get(genre, 0.0) + weight
        for row in self.followed_series(limit=50):
            if not row["explicit"]:
                continue
            for genre in self.genres_for(row["episodes"][0]):
                weights[genre] = weights.get(genre, 0.0) + 2.0
        positive = [(g, round(w, 2)) for g, w in weights.items() if w > 0]
        positive.sort(key=lambda item: (-item[1], item[0]))
        return positive[: max(1, int(limit))]

    def _genre_score(self, movie: Any, weights: Dict[str, float]) -> float:
        return sum(weights.get(genre, 0.0) for genre in self.genres_for(movie))

    # -- recommendations -----------------------------------------------------
    def recommended_for_you(self, limit: int = 10) -> List[Any]:
        weights = dict(self.genre_preferences(limit=50))
        favorited = set(self._favorite_ids())
        watchlisted = set(self._watchlist_ids())
        recent = set(self._recent_ids())
        explicit = bool(weights or favorited or watchlisted)
        scored: List[Tuple[float, str, Any]] = []
        for movie in self.movies():
            mid = str(getattr(movie, "movie_id", ""))
            if self._thumb(movie) == -1:
                continue
            if mid in favorited or mid in watchlisted:
                continue
            if self._kind(movie) == "episode" and self._is_finished(movie):
                continue
            if not explicit:
                # No explicit signals: show unwatched, recently added items.
                if self._is_finished(movie):
                    continue
                score = float(getattr(movie, "mtime", 0.0) or 0.0)
            else:
                score = self._genre_score(movie, weights)
                if mid in favorited:
                    score += 2.0
                if mid in watchlisted:
                    score += 1.5
                if mid in recent:
                    score -= 2.5
                if self._is_finished(movie):
                    score -= 4.0
                if self._kind(movie) == "episode":
                    score -= 0.25
            scored.append((score, str(getattr(movie, "title", "")).lower(), movie))
        scored.sort(key=lambda item: (-item[0], item[1], str(getattr(item[2], "movie_id", ""))))
        return [movie for _score, _title, movie in scored[: max(1, int(limit))]]

    def similar_movies(self, movie_id: str, limit: int = 6) -> List[Any]:
        source = self.find_movie(movie_id)
        if source is None:
            return []
        source_genres = set(self.genres_for(source))
        if not source_genres:
            return []
        scored: List[Tuple[int, str, Any]] = []
        source_series = self._series_key(source)
        for movie in self.movies():
            if str(getattr(movie, "movie_id", "")) == str(getattr(source, "movie_id", "")):
                continue
            if self._kind(movie) != "movie":
                continue
            if self._thumb(movie) == -1:
                continue
            if source_series and self._series_key(movie) == source_series:
                continue
            shared = source_genres.intersection(self.genres_for(movie))
            if not shared:
                continue
            scored.append((len(shared), str(getattr(movie, "title", "")).lower(), movie))
        scored.sort(key=lambda item: (-item[0], item[1], str(getattr(item[2], "movie_id", ""))))
        return [movie for _score, _title, movie in scored[: max(1, int(limit))]]

    def because_you_watched(self, source_limit: int = 3, item_limit: int = 6) -> List[Dict[str, Any]]:
        sources: List[Any] = []
        seen_ids = set()
        for movie_id in self._recent_ids() + self._favorite_ids():
            if movie_id in seen_ids:
                continue
            movie = self.find_movie(movie_id)
            if movie is None:
                continue
            seen_ids.add(movie_id)
            sources.append(movie)
            if len(sources) >= max(1, int(source_limit)) * 2:
                break
        sections: List[Dict[str, Any]] = []
        for source in sources:
            source_genres = set(self.genres_for(source))
            if not source_genres:
                continue
            source_series = self._series_key(source)
            scored: List[Tuple[int, str, Any]] = []
            for movie in self.movies():
                if str(getattr(movie, "movie_id", "")) == str(getattr(source, "movie_id", "")):
                    continue
                if self._thumb(movie) == -1:
                    continue
                if self._kind(movie) == "episode" and self._is_finished(movie):
                    continue
                if source_series and self._series_key(movie) == source_series:
                    continue
                shared = source_genres.intersection(self.genres_for(movie))
                if not shared:
                    continue
                scored.append((len(shared), str(getattr(movie, "title", "")).lower(), movie))
            scored.sort(key=lambda item: (-item[0], item[1], str(getattr(item[2], "movie_id", ""))))
            items = [movie for _score, _title, movie in scored[: max(1, int(item_limit))]]
            if items:
                sections.append({
                    "source": source,
                    "title": f"Because you watched {getattr(source, 'title', '')}",
                    "items": items,
                })
            if len(sections) >= max(1, int(source_limit)):
                break
        return sections

    def recommended_tv(self, limit: int = 8) -> List[Any]:
        weights = dict(self.genre_preferences(limit=50))
        explicit_followed = set()
        for movie_id in self._followed_ids() + self._favorite_ids():
            movie = self.find_movie(movie_id)
            if movie is not None and self._kind(movie) == "episode":
                explicit_followed.add(self._series_key(movie))
        scored: List[Tuple[float, str, Any]] = []
        for key, episodes in self._episodes_by_series().items():
            nxt = self.next_unwatched_episode(key)
            if nxt is None:
                continue
            score = self._genre_score(episodes[0], weights)
            if key in explicit_followed:
                score += 5.0
            scored.append((score, str(getattr(nxt, "title", "")).lower(), nxt))
        scored.sort(key=lambda item: (-item[0], item[1], str(getattr(item[2], "movie_id", ""))))
        return [movie for _score, _title, movie in scored[: max(1, int(limit))]]

    def new_episodes(self, limit: int = 8) -> List[Any]:
        episodes = [
            movie for movie in self.movies()
            if self._kind(movie) == "episode" and not self._is_finished(movie) and self._thumb(movie) != -1
        ]
        episodes.sort(key=lambda m: (
            -float(getattr(m, "mtime", 0.0) or 0.0),
            self._series_key(m), int(getattr(m, "season", 0) or 0),
            int(getattr(m, "episode", 0) or 0), str(getattr(m, "movie_id", "")),
        ))
        return episodes[: max(1, int(limit))]

    def new_seasons(self, limit: int = 8) -> List[Any]:
        results: List[Tuple[float, int, str, Any]] = []
        for key, episodes in self._episodes_by_series().items():
            if not episodes:
                continue
            latest_season = max(int(getattr(ep, "season", 0) or 0) for ep in episodes)
            if latest_season <= 1:
                continue
            season_eps = [ep for ep in episodes if int(getattr(ep, "season", 0) or 0) == latest_season]
            for ep in season_eps:
                if self._is_finished(ep) or self._thumb(ep) == -1:
                    continue
                results.append((float(getattr(ep, "mtime", 0.0) or 0.0), latest_season, key, ep))
        results.sort(key=lambda item: (-item[0], item[2], int(getattr(item[3], "episode", 0) or 0)))
        return [ep for _mtime, _season, _key, ep in results[: max(1, int(limit))]]

    def watchlist(self, limit: int = 20) -> List[Any]:
        items: List[Any] = []
        seen = set()
        for movie_id in self._watchlist_ids():
            if movie_id in seen:
                continue
            movie = self.find_movie(movie_id)
            if movie is None:
                continue
            seen.add(movie_id)
            items.append(movie)
            if len(items) >= max(1, int(limit)):
                break
        return items

    def recently_added(self, limit: int = 10) -> List[Any]:
        movies = self.movies()
        movies.sort(key=lambda m: (
            -float(getattr(m, "mtime", 0.0) or 0.0),
            str(getattr(m, "title", "")).lower(), str(getattr(m, "movie_id", "")),
        ))
        return movies[: max(1, int(limit))]

    def entries_for(self, movies: Sequence[Any], reason: str = "") -> List[Dict[str, Any]]:
        result: List[Dict[str, Any]] = []
        for movie in movies:
            state = self.state
            watchlisted = bool(state and hasattr(state, "is_watchlisted") and state.is_watchlisted(movie.movie_id))
            result.append({
                "movie_id": str(getattr(movie, "movie_id", "")),
                "title": str(getattr(movie, "title", "") or "Untitled"),
                "series": str(getattr(movie, "series", "") or ""),
                "season": int(getattr(movie, "season", 0) or 0),
                "episode": int(getattr(movie, "episode", 0) or 0),
                "media_kind": self._kind(movie),
                "genres": ", ".join(g.title() for g in self.genres_for(movie)[:3]),
                "reason": reason,
                "watchlisted": watchlisted,
                "favorite": self._is_favorite(movie),
                "thumb": self._thumb(movie),
            })
        return result

    def section_data(self, limit: int = 10) -> Dict[str, Any]:
        """Return all Discover sections as plain data for the Midnight UI."""
        recommended = self.recommended_for_you(limit=limit)
        because = [
            {"title": section["title"], "items": self.entries_for(section["items"], "Because you watched")}
            for section in self.because_you_watched(item_limit=limit)
        ]
        new_eps = self.new_episodes(limit=limit)
        new_seasons = self.new_seasons(limit=limit)
        watchlist = self.watchlist(limit=limit)
        recently = self.recently_added(limit=limit)
        followed = self.followed_series(limit=limit)
        tv = self.recommended_tv(limit=limit)
        prefs = self.genre_preferences(limit=limit)
        return {
            "recommended_for_you": self.entries_for(recommended),
            "because_you_watched": because,
            "recommended_tv": self.entries_for(tv),
            "followed_series": [
                {
                    "series": row["series"],
                    "watched_count": row["watched_count"],
                    "total_episodes": row["total_episodes"],
                    "next": self.entries_for([row["next_episode"]])[0] if row["next_episode"] is not None else None,
                }
                for row in followed
            ],
            "next_unwatched": self.entries_for([ep for ep in (self.next_unwatched_episode(r["series"]) for r in followed) if ep is not None]),
            "new_seasons": self.entries_for(new_seasons),
            "new_episodes": self.entries_for(new_eps),
            "watchlist": self.entries_for(watchlist),
            "recently_added": self.entries_for(recently),
            "genre_preferences": [{"genre": g.title(), "weight": w} for g, w in prefs],
        }


__all__ = ["GENERIC_GENRES", "DiscoverEngine"]

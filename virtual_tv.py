"""Virtual Linear Television: persistent seven-day schedules and wall clock.

Virtual channels share the owner's authorized cinema catalog but never decode
media for off-screen channels.  Each channel has a deterministic seven-day
schedule persisted in private local state (0600).  The schedule is built only
from titles that are present, available and classified by verified genre/series
metadata - no genre is inferred from a filename and missing files are never
scheduled.

The virtual broadcast clock is wall-clock time.  Seeking, Start Over or Go Live
never edits the persisted schedule; Start Over is only an independent playback
session inside the tuned channel.
"""

from __future__ import annotations

import dataclasses
import json
import math
import os
import stat
import threading
import time
import zlib
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

WEEK_SECONDS = 7 * 24 * 60 * 60
SCHEDULE_VERSION = 1
CINEMA_EPOCH = 1704067200.0  # Monday 2024-01-01 UTC
SYNTHETIC_MOVIE_MIN_DURATION = 8.0
CINEMA_INTERMISSION_SECONDS = 30.0
DEFAULT_MOVIE_DURATION = 5400.0

AvailabilityFn = Callable[[Any], bool]


@dataclasses.dataclass(frozen=True)
class VirtualSlot:
    """One scheduled virtual broadcast slot (feature plus 30s continuity)."""

    movie: Any
    start_ts: float
    end_ts: float
    offset: float
    index: int
    cycle_seconds: float

    @property
    def feature_seconds(self) -> float:
        return max(SYNTHETIC_MOVIE_MIN_DURATION, float(self.movie.effective_duration))

    @property
    def feature_end_ts(self) -> float:
        return self.start_ts + self.feature_seconds

    @property
    def in_intermission(self) -> bool:
        return self.offset >= self.feature_seconds

    @property
    def intermission_offset(self) -> float:
        return max(0.0, self.offset - self.feature_seconds)

    @property
    def remaining(self) -> float:
        return max(0.0, self.end_ts - (self.start_ts + self.offset))


def slot_seconds(movie: Any) -> float:
    duration = float(getattr(movie, "effective_duration", DEFAULT_MOVIE_DURATION) or 0.0)
    return max(SYNTHETIC_MOVIE_MIN_DURATION, duration) + CINEMA_INTERMISSION_SECONDS


def _clean_text(value: Any, limit: int = 120) -> str:
    text = " ".join(str(value or "").replace("\r", " ").replace("\n", " ").split())
    return text[:max(1, int(limit))]


def _movie_genres(movie: Any) -> Tuple[str, ...]:
    return tuple(str(item).strip().lower() for item in (getattr(movie, "genres", ()) or ()) if str(item).strip())


def eligible_for_channel(movie: Any, meta: Mapping[str, Any], availability: AvailabilityFn) -> bool:
    """Return True only when a title is available and verified for a channel.

    Classification comes from explicit genre metadata or the verified
    movie/episode distinction.  Filenames are never used to guess a genre.
    """
    if movie is None:
        return False
    kind = str(getattr(movie, "media_kind", "movie") or "movie").lower()
    if kind in ("clip", "incomplete"):
        return False
    try:
        if not availability(movie):
            return False
    except Exception:
        return False
    wanted = str(meta.get("genres") or "").strip().lower()
    if not wanted:
        return False
    if wanted == "series":
        return kind == "episode" and bool(str(getattr(movie, "series", "") or "").strip())
    if kind == "episode":
        return False
    if wanted == "all":
        return True
    return wanted in _movie_genres(movie)


def ordered_for_channel(
    movies: Sequence[Any],
    meta: Mapping[str, Any],
    availability: AvailabilityFn,
) -> List[Any]:
    selected = [movie for movie in movies if eligible_for_channel(movie, meta, availability)]
    return sorted(selected, key=lambda item: (_clean_text(getattr(item, "title", "")).lower(), str(getattr(item, "movie_id", ""))))


class VirtualTVStore:
    """Private persisted seven-day schedule for virtual linear channels."""

    def __init__(self, state_dir: str, *, path: Optional[str] = None, epoch: float = CINEMA_EPOCH) -> None:
        self.state_dir = os.path.abspath(str(state_dir or "."))
        self.path = os.path.abspath(path or os.path.join(self.state_dir, "virtual_tv_schedule.json"))
        self.epoch = float(epoch)
        self._lock = threading.RLock()
        self._block_start: Optional[float] = None
        self._data: Optional[Dict[str, Any]] = None
        self._reasons: Dict[str, str] = {}
        self.last_error = ""

    # -- block/window helpers ------------------------------------------------
    def block_bounds(self, now_ts: float) -> Tuple[float, float, int]:
        index = int(math.floor((float(now_ts) - self.epoch) / float(WEEK_SECONDS)))
        start = self.epoch + float(index * WEEK_SECONDS)
        return start, start + float(WEEK_SECONDS), index

    @staticmethod
    def _atomic_write(path: str, data: Mapping[str, Any]) -> bool:
        try:
            parent = os.path.dirname(os.path.abspath(path))
            if parent:
                os.makedirs(parent, mode=0o700, exist_ok=True)
            tmp = f"{path}.tmp.{os.getpid()}.{threading.get_ident()}"
            with open(tmp, "w", encoding="utf-8") as handle:
                json.dump(data, handle, indent=2, sort_keys=True)
                handle.write("\n")
            try:
                os.chmod(tmp, 0o600)
            except OSError:
                pass
            os.replace(tmp, path)
            return True
        except (OSError, TypeError, ValueError) as exc:
            self.last_error = f"SCHEDULE SAVE FAILED: {type(exc).__name__}"
            return False

    @staticmethod
    def _valid_entries(raw: Any) -> List[Dict[str, Any]]:
        entries: List[Dict[str, Any]] = []
        if not isinstance(raw, list):
            return entries
        for item in raw:
            if not isinstance(item, Mapping):
                continue
            movie_id = str(item.get("movie_id") or "").strip()
            if not movie_id:
                continue
            try:
                start = float(item.get("start_ts"))
                end = float(item.get("end_ts"))
                index = int(item.get("index") or 0)
            except (TypeError, ValueError):
                continue
            if end <= start:
                continue
            entries.append({
                "movie_id": movie_id, "start_ts": start, "end_ts": end, "index": index,
            })
        entries.sort(key=lambda row: (row["start_ts"], row["end_ts"], row["movie_id"]))
        return entries

    def _load_for_block(self, block_start: float) -> Optional[Dict[str, Any]]:
        try:
            if os.path.getsize(self.path) > 8_000_000:
                return None
            with open(self.path, "r", encoding="utf-8") as handle:
                raw = json.load(handle)
        except (OSError, ValueError, TypeError):
            return None
        if not isinstance(raw, Mapping):
            return None
        if int(raw.get("version") or 0) != SCHEDULE_VERSION:
            return None
        try:
            stored_start = float(raw.get("block_start"))
        except (TypeError, ValueError):
            return None
        if abs(stored_start - float(block_start)) > 0.5:
            return None
        channels_raw = raw.get("channels") if isinstance(raw.get("channels"), Mapping) else {}
        channels: Dict[str, List[Dict[str, Any]]] = {}
        cycles: Dict[str, float] = {}
        for key, value in channels_raw.items():
            if not isinstance(value, Mapping):
                continue
            channel_key = str(key or "").strip()
            if not channel_key:
                continue
            channels[channel_key] = self._valid_entries(value.get("entries"))
            try:
                cycles[channel_key] = max(0.0, float(value.get("cycle_seconds") or 0.0))
            except (TypeError, ValueError):
                cycles[channel_key] = 0.0
        return {
            "version": SCHEDULE_VERSION,
            "block_start": float(raw.get("block_start") or block_start),
            "block_end": float(raw.get("block_end") or (block_start + WEEK_SECONDS)),
            "channels": channels,
            "cycles": cycles,
        }

    def _new_data(self, block_start: float, block_end: float) -> Dict[str, Any]:
        return {
            "version": SCHEDULE_VERSION,
            "block_start": float(block_start),
            "block_end": float(block_end),
            "channels": {},
            "cycles": {},
        }

    def _build_entries(
        self, channel_key: str, ordered: Sequence[Any], block_start: float, block_end: float, block_index: int,
    ) -> Tuple[List[Dict[str, Any]], float]:
        if not ordered:
            return [], 0.0
        durations = [slot_seconds(movie) for movie in ordered]
        cycle = sum(durations)
        if cycle <= 0.0:
            return [], 0.0
        seed = zlib.crc32(f"{channel_key}:{block_index}:{len(ordered)}".encode("utf-8")) & 0x7FFFFFFF
        index = seed % len(ordered)
        cursor = float(block_start)
        entries: List[Dict[str, Any]] = []
        guard = 0
        while cursor < float(block_end) and guard < 50_000:
            movie = ordered[index]
            duration = durations[index]
            entries.append({
                "movie_id": str(getattr(movie, "movie_id", "")),
                "start_ts": cursor,
                "end_ts": cursor + duration,
                "index": int(index),
            })
            cursor += duration
            index = (index + 1) % len(ordered)
            guard += 1
        return entries, cycle

    def ensure_block(
        self,
        now_ts: float,
        movies: Sequence[Any],
        specs: Sequence[Mapping[str, Any]],
        availability: AvailabilityFn,
    ) -> Dict[str, Any]:
        block_start, block_end, block_index = self.block_bounds(now_ts)
        with self._lock:
            if self._block_start != block_start or self._data is None:
                loaded = self._load_for_block(block_start)
                self._data = loaded if loaded is not None else self._new_data(block_start, block_end)
                self._block_start = block_start
                self._reasons = {}
            data = self._data
            assert data is not None
            channels: Dict[str, Any] = data.setdefault("channels", {})
            cycles: Dict[str, Any] = data.setdefault("cycles", {})
            changed = False
            for meta in specs:
                key = str(meta.get("key") or "").strip()
                if not key:
                    continue
                if key not in channels:
                    ordered = ordered_for_channel(movies, meta, availability)
                    entries, cycle = self._build_entries(key, ordered, block_start, block_end, block_index)
                    channels[key] = entries
                    cycles[key] = cycle
                    changed = True
                    if not entries:
                        self._reasons[key] = self._empty_reason(meta)
                elif not channels[key]:
                    # An empty channel is retried when verified media becomes
                    # available; a non-empty persisted schedule is never edited.
                    ordered = ordered_for_channel(movies, meta, availability)
                    if ordered:
                        entries, cycle = self._build_entries(key, ordered, block_start, block_end, block_index)
                        channels[key] = entries
                        cycles[key] = cycle
                        self._reasons.pop(key, None)
                        changed = True
            if changed:
                data["block_end"] = float(block_end)
                self._atomic_write(self.path, data)
            return data

    @staticmethod
    def _empty_reason(meta: Mapping[str, Any]) -> str:
        wanted = str(meta.get("genres") or "").strip().lower()
        name = str(meta.get("name") or "VIRTUAL CHANNEL").upper()
        if wanted == "series":
            return f"{name}: NO VERIFIED SERIES EPISODES - NOTHING SCHEDULED"
        if wanted:
            return f"{name}: NO VERIFIED {wanted.upper()} TITLES - NOTHING SCHEDULED"
        return f"{name}: NO VERIFIED TITLES - NOTHING SCHEDULED"

    @staticmethod
    def _movies_by_id(movies: Sequence[Any]) -> Dict[str, Any]:
        mapping: Dict[str, Any] = {}
        for movie in movies:
            movie_id = str(getattr(movie, "movie_id", "") or "")
            if movie_id:
                mapping[movie_id] = movie
        return mapping

    def _check_entry(
        self,
        key: str,
        entry: Mapping[str, Any],
        by_id: Mapping[str, Any],
        availability: AvailabilityFn,
    ) -> Optional[Any]:
        movie = by_id.get(str(entry.get("movie_id") or ""))
        if movie is None:
            self._reasons[key] = "SCHEDULED PROGRAM MISSING FROM CATALOG - NOT REPLACED AUTOMATICALLY"
            return None
        try:
            available = bool(availability(movie))
        except Exception:
            available = False
        if not available:
            self._reasons[key] = "SCHEDULED PROGRAM FILE UNAVAILABLE - NOT REPLACED AUTOMATICALLY"
            return None
        self._reasons.pop(key, None)
        return movie

    def slot_at(
        self,
        channel_key: str,
        movies: Sequence[Any],
        specs: Sequence[Mapping[str, Any]],
        now_ts: float,
        availability: AvailabilityFn,
    ) -> Optional[VirtualSlot]:
        key = str(channel_key or "")
        data = self.ensure_block(now_ts, movies, specs, availability)
        entries = data.get("channels", {}).get(key) or []
        if not entries:
            meta = next((item for item in specs if str(item.get("key") or "") == key), {})
            self._reasons.setdefault(key, self._empty_reason(meta))
            return None
        by_id = self._movies_by_id(movies)
        now = float(now_ts)
        chosen: Optional[Mapping[str, Any]] = None
        for entry in entries:
            if float(entry["start_ts"]) <= now < float(entry["end_ts"]):
                chosen = entry
                break
        if chosen is None:
            # Match the scheduler guard at the exact final boundary.
            if entries and now >= float(entries[-1]["end_ts"]) - 1e-6:
                chosen = entries[-1]
            else:
                return None
        with self._lock:
            movie = self._check_entry(key, chosen, by_id, availability)
            if movie is None:
                return None
            start = float(chosen["start_ts"])
            end = float(chosen["end_ts"])
            cycle = float(data.get("cycles", {}).get(key) or 0.0)
            return VirtualSlot(
                movie=movie,
                start_ts=start,
                end_ts=end,
                offset=max(0.0, min(end - start, now - start)),
                index=int(chosen.get("index") or 0),
                cycle_seconds=cycle,
            )

    def upcoming(
        self,
        channel_key: str,
        movies: Sequence[Any],
        specs: Sequence[Mapping[str, Any]],
        now_ts: float,
        count: int = 3,
        availability: Optional[AvailabilityFn] = None,
    ) -> List[VirtualSlot]:
        key = str(channel_key or "")
        avail = availability or (lambda _movie: True)
        data = self.ensure_block(now_ts, movies, specs, avail)
        entries = data.get("channels", {}).get(key) or []
        if not entries:
            return []
        by_id = self._movies_by_id(movies)
        now = float(now_ts)
        result: List[VirtualSlot] = []
        cycle = float(data.get("cycles", {}).get(key) or 0.0)
        # Find the last entry that started at or before now; the next entry is
        # the upcoming one.  If now is inside a slot, skip that slot.
        cursor_index = 0
        for idx, entry in enumerate(entries):
            if float(entry["start_ts"]) <= now < float(entry["end_ts"]):
                cursor_index = idx + 1
                break
            if float(entry["start_ts"]) > now:
                cursor_index = idx
                break
        else:
            cursor_index = len(entries)
        idx = cursor_index
        while idx < len(entries) and len(result) < max(0, int(count)):
            entry = entries[idx]
            with self._lock:
                movie = self._check_entry(key, entry, by_id, avail)
            if movie is not None:
                start = float(entry["start_ts"])
                end = float(entry["end_ts"])
                result.append(VirtualSlot(
                    movie=movie, start_ts=start, end_ts=end, offset=0.0,
                    index=int(entry.get("index") or 0), cycle_seconds=cycle,
                ))
            idx += 1
        return result

    def status(
        self,
        channel_key: str,
        movies: Sequence[Any],
        specs: Sequence[Mapping[str, Any]],
        now_ts: float,
        availability: AvailabilityFn,
    ) -> str:
        key = str(channel_key or "")
        data = self.ensure_block(now_ts, movies, specs, availability)
        entries = data.get("channels", {}).get(key) or []
        if not entries:
            meta = next((item for item in specs if str(item.get("key") or "") == key), {})
            return self._reasons.get(key) or self._empty_reason(meta)
        if self.slot_at(key, movies, specs, now_ts, availability) is None:
            return self._reasons.get(key) or "SCHEDULED PROGRAM UNAVAILABLE - NOT REPLACED AUTOMATICALLY"
        return "VIRTUAL LINEAR TV READY"

    def entries_for(self, channel_key: str, now_ts: float, movies: Sequence[Any], specs: Sequence[Mapping[str, Any]], availability: AvailabilityFn) -> List[Dict[str, Any]]:
        data = self.ensure_block(now_ts, movies, specs, availability)
        return [dict(item) for item in (data.get("channels", {}).get(str(channel_key or "")) or [])]

    def channel_available(
        self,
        channel_key: str,
        movies: Sequence[Any],
        specs: Sequence[Mapping[str, Any]],
        now_ts: float,
        availability: AvailabilityFn,
    ) -> bool:
        return bool(self.slot_at(channel_key, movies, specs, now_ts, availability))


__all__ = [
    "AvailabilityFn",
    "CINEMA_EPOCH",
    "CINEMA_INTERMISSION_SECONDS",
    "SCHEDULE_VERSION",
    "VirtualSlot",
    "VirtualTVStore",
    "WEEK_SECONDS",
    "eligible_for_channel",
    "ordered_for_channel",
    "slot_seconds",
]

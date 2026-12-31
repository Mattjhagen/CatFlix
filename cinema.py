"""MattFlix V2.5 Personal Cinema Network engine.

The private movie library stays on the owner's Dell R510 (or in an explicitly
configured local test directory).  MattFlix reads metadata read-only and
prefers decoding on the R510 with its existing FFmpeg, receiving only small
RGB frames over the existing passwordless SSH connection; local decoding and
synthetic footage remain available as fallbacks.  The catalog is stored in a
private local SQLite database and watch history, favorites, subtitle choices
and playback state in private local files.  No real movie listings, paths,
frames, subtitles or media are ever written into the public repository.

When ``CATFLIX_CINEMA_TEST_SOURCE=1`` (or no library is configured), the
service uses original synthetic test footage.  Real hardware/network testing is
deliberately gated behind explicit owner configuration and approval.
"""

from __future__ import annotations

import concurrent.futures
import dataclasses
import hashlib
import json
import os
import re
import shlex
import shutil
import signal
import sqlite3
import subprocess
import tempfile
import threading
import time
import zlib
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from live_video import Cue, build_remote_ffmpeg_command, find_ffmpeg, find_whisper_command, parse_captions, parse_srt
from media_catalog import MediaCatalog, is_ignored_part, parse_movie_filename
from virtual_tv import VirtualTVStore

# Reserved channel numbers CH 38-46.  Only CH 38 is enabled in the registry
# until the owner enables genre/series/on-demand channels after validating the
# proof of concept.
CINEMA_CHANNEL_META: List[Dict[str, str]] = [
    {
        "key": "cinema", "number": "38", "name": "MattFlix Cinema", "station": "CINE",
        "category": "cinema", "enabled": "1", "genres": "all",
        "tagline": "Authorized movies from the owner's R510 library, scheduled by wall clock, with optional on-demand browsing and playlists.",
        "source_summary": "AUTHORIZED LOCAL MOVIE LIBRARY - READ-ONLY R510 OVER SSH",
    },
    {
        "key": "cinema_action", "number": "39", "name": "MattFlix Action", "station": "ACTN",
        "category": "cinema", "enabled": "0", "genres": "action",
        "tagline": "Reserved CH 39 for a future MattFlix Action channel (not enabled yet).",
    },
    {
        "key": "cinema_comedy", "number": "40", "name": "MattFlix Comedy", "station": "COM",
        "category": "cinema", "enabled": "1", "genres": "comedy", "linear": "1",
        "tagline": "Virtual Linear TV: verified comedy titles on a persistent seven-day schedule.",
    },
    {
        "key": "cinema_scifi", "number": "41", "name": "MattFlix Sci-Fi", "station": "SCFI",
        "category": "cinema", "enabled": "1", "genres": "sci-fi", "linear": "1",
        "tagline": "Virtual Linear TV: verified sci-fi titles on a persistent seven-day schedule.",
    },
    {
        "key": "cinema_classics", "number": "42", "name": "MattFlix Classics", "station": "CLSC",
        "category": "cinema", "enabled": "1", "genres": "classics", "linear": "1",
        "tagline": "Virtual Linear TV: titles verified as classics on a persistent seven-day schedule.",
    },
    {
        "key": "cinema_documentary", "number": "43", "name": "MattFlix Documentary", "station": "DOC",
        "category": "cinema", "enabled": "1", "genres": "documentary", "linear": "1",
        "tagline": "Virtual Linear TV: verified documentary titles on a persistent seven-day schedule.",
    },
    {
        "key": "cinema_late_night", "number": "44", "name": "MattFlix Late Night", "station": "LATE",
        "category": "cinema", "enabled": "1", "genres": "late-night", "linear": "1",
        "tagline": "Virtual Linear TV: verified late-night titles on a persistent seven-day schedule.",
    },
    {
        "key": "cinema_series", "number": "45", "name": "MattFlix Series", "station": "SERI",
        "category": "cinema", "enabled": "1", "genres": "series", "linear": "1",
        "tagline": "Virtual Linear TV: ordered television episodes on a persistent seven-day schedule.",
    },
    {
        "key": "cinema_shorts", "number": "46", "name": "MattFlix Shorts", "station": "SHOR",
        "category": "cinema", "enabled": "1", "genres": "short", "linear": "1",
        "tagline": "Virtual Linear TV: verified short films on a persistent seven-day schedule.",
    },
    {
        "key": "cinema_action_live", "number": "48", "name": "MattFlix Action", "station": "ACTN",
        "category": "cinema", "enabled": "1", "genres": "action", "linear": "1",
        "tagline": "Virtual Linear TV: verified action titles on a persistent seven-day schedule.",
    },
    {
        "key": "cinema_drama", "number": "49", "name": "MattFlix Drama", "station": "DRAM",
        "category": "cinema", "enabled": "1", "genres": "drama", "linear": "1",
        "tagline": "Virtual Linear TV: verified drama titles on a persistent seven-day schedule.",
    },
    {
        "key": "cinema_thriller", "number": "50", "name": "MattFlix Thriller", "station": "THRL",
        "category": "cinema", "enabled": "1", "genres": "thriller", "linear": "1",
        "tagline": "Virtual Linear TV: verified thriller titles on a persistent seven-day schedule.",
    },
    {
        "key": "cinema_family", "number": "51", "name": "MattFlix Family", "station": "FAM",
        "category": "cinema", "enabled": "1", "genres": "family", "linear": "1",
        "tagline": "Virtual Linear TV: verified family titles on a persistent seven-day schedule.",
    },
    {
        "key": "cinema_animation", "number": "52", "name": "MattFlix Animation", "station": "ANIM",
        "category": "cinema", "enabled": "1", "genres": "animation", "linear": "1",
        "tagline": "Virtual Linear TV: verified animation titles on a persistent seven-day schedule.",
    },
]
CINEMA_CHANNELS: List[Dict[str, str]] = [dict(item) for item in CINEMA_CHANNEL_META if item.get("enabled") == "1"]
CINEMA_RESERVED_CHANNELS: List[Dict[str, str]] = [dict(item) for item in CINEMA_CHANNEL_META if item.get("enabled") != "1"]
CINEMA_CHANNEL_META_BY_KEY: Dict[str, Dict[str, str]] = {item["key"]: item for item in CINEMA_CHANNEL_META}
CINEMA_ACTIVE_KEYS: Tuple[str, ...] = tuple(item["key"] for item in CINEMA_CHANNELS)
CINEMA_ACTIVE_NUMBERS: Tuple[str, ...] = tuple(item["number"] for item in CINEMA_CHANNELS)
CINEMA_RESERVED_NUMBERS: Tuple[str, ...] = tuple(item["number"] for item in CINEMA_RESERVED_CHANNELS)
VIRTUAL_CHANNELS: List[Dict[str, str]] = [
    dict(item) for item in CINEMA_CHANNEL_META
    if item.get("enabled") == "1" and item.get("linear") == "1"
]
VIRTUAL_ACTIVE_KEYS: Tuple[str, ...] = tuple(item["key"] for item in VIRTUAL_CHANNELS)
VIRTUAL_ACTIVE_NUMBERS: Tuple[str, ...] = tuple(item["number"] for item in VIRTUAL_CHANNELS)

MEDIA_EXTENSIONS: Tuple[str, ...] = (".mp4", ".mkv", ".avi", ".mov", ".webm")
SUBTITLE_EXTENSIONS: Tuple[str, ...] = (".srt", ".vtt", ".ass", ".ssa")
DEFAULT_MOVIE_DURATION = 5400.0  # 90 minute fallback when FFprobe has no metadata
CINEMA_INTERMISSION_SECONDS = 30.0  # original station ident, upcoming-movie intro and intermission
CINEMA_EPOCH = 1704067200.0  # deterministic wall-clock schedule anchor (2024-01-01 UTC)
SYNTHETIC_MOVIE_MIN_DURATION = 8.0
MAX_SIDECAR_BYTES = 2_000_000
MAX_CATALOG_BYTES = 4_000_000

_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_HOST_RE = re.compile(r"^[A-Za-z0-9_.@:-]+$")
_LANG_RE = re.compile(r"^[a-zA-Z]{2,3}(?:[-_][A-Za-z0-9]{2,8})?$")
_GENRE_ALIASES = {
    "science fiction": "sci-fi",
    "science-fiction": "sci-fi",
    "sci fi": "sci-fi",
    "sci-fi": "sci-fi",
}


def default_cinema_config_path() -> str:
    return os.path.join(os.path.expanduser("~"), ".config", "catflix", "cinema.json")


def load_cinema_config(
    source_env: Optional[Mapping[str, str]] = None,
    config_path: Optional[str] = None,
) -> Dict[str, str]:
    """Read optional private Cinema library settings without exposing secrets.

    Environment variables always take precedence.  This file holds only the
    read-only library location (for example ssh_host and remote_root) and is
    never required when the matching environment variables are set.
    """
    source = os.environ if source_env is None else source_env
    path = config_path or str(source.get("CATFLIX_CINEMA_CONFIG") or "").strip()
    if not path:
        if source_env is not None:
            return {}
        path = default_cinema_config_path()
    try:
        if not os.path.isfile(path) or os.path.getsize(path) > 64_000:
            return {}
        with open(path, "r", encoding="utf-8") as handle:
            raw = json.load(handle)
    except (OSError, ValueError, TypeError):
        return {}
    if not isinstance(raw, Mapping):
        return {}
    allowed = ("ssh_host", "remote_root", "local_dir", "decode_mode")
    config: Dict[str, str] = {}
    for key in allowed:
        value = str(raw.get(key) or "").strip()
        if value:
            config[key] = value
    return config


def normalize_genres(genres: Sequence[Any]) -> Tuple[str, ...]:
    """Return clean verified genre labels with known TMDB channel aliases."""
    clean: set[str] = set()
    for item in genres or ():
        text = str(item or "").strip()
        if not text:
            continue
        clean.add(_GENRE_ALIASES.get(text.lower(), text))
    return tuple(sorted(clean, key=str.lower))


def _env_truthy(name: str, env: Optional[Mapping[str, str]] = None) -> bool:
    source = os.environ if env is None else env
    return str(source.get(name, "")).strip().lower() in ("1", "true", "yes", "on")


_DISPLAY_TITLE_JUNK_RE = re.compile(
    r"\b(?:360|480|576|720|1080|1440|2160)p\b|\b(?:4k|uhd|hdr|brrip|bluray|webrip|web-dl|x264|x265|h264|h265|yts|rarbg)\b",
    re.IGNORECASE,
)
_DISPLAY_TITLE_ID_RE = re.compile(r"(?<!\d)\d{4,}(?!\d)")


def _clean_title(value: str) -> str:
    text = _CONTROL_RE.sub("", str(value or ""))
    # Original filenames use private-use glyphs for punctuation such as colons.
    text = re.sub(r"[\uf020-\uf0ff]", "'", text)
    # Remove a trailing file extension before separator normalization.
    text = re.sub(r"\.[A-Za-z0-9]{2,4}$", "", text.strip())
    # Drop common release-site tags before dots become separators.
    text = re.sub(r"(?i)\s*[-_.]?\s*(?:yts(?:\.mx)?|yify|rarbg|eztv|ettv|tgx)\b.*$", " ", text)
    text = text.replace(".", " ").replace("_", " ")
    # Drop technical filename/release clutter from fallback titles while keeping
    # the original media path intact elsewhere.
    # Keep a parenthetical year such as "(2021)" before stripping numeric ids.
    text = re.sub(r"[\[\(](?!\s*(?:19|20)\d{2}\s*[\]\)]).*?[\]\)]", " ", text)
    had_release_tag = bool(_DISPLAY_TITLE_JUNK_RE.search(text))
    text = _DISPLAY_TITLE_JUNK_RE.sub(" ", text)
    # Remove a dangling release-group suffix left after a codec tag.
    text = re.sub(r"(?<=\s)-\s*[A-Za-z0-9]{2,20}\s*$", " ", text)
    # Four-digit years are title text; longer numeric ids are media identifiers.
    text = re.sub(r"(?<![\d.])\d{5,}(?![\d.])", " ", text)
    # Remove a provider id between the title and an episode marker.
    text = re.sub(r"\s+\d{1,6}(?=\s+S\d+E\d+)\b", " ", text)
    # R510 filenames also carry a short numeric id such as "_2924_".
    provider_id = re.search(r"\s+(\d{3,7})\s*$", text)
    if provider_id:
        number = provider_id.group(1)
        looks_like_year = len(number) == 4 and 1900 <= int(number) <= 2030
        if len(number) >= 5 or int(number) > 2100 or (had_release_tag and not looks_like_year):
            text = text[:provider_id.start()]
    text = " ".join(text.replace("\r", " ").replace("\n", " ").split())
    text = re.sub(r"\s*[-|]\s*$", "", text).strip()
    text = re.sub(r"\s{2,}", " ", text)
    return text[:120]


def clean_display_title(value: str) -> str:
    """Public helper used by guide/UI code and tests."""
    return _clean_title(value)


def display_title(value: str) -> str:
    return clean_display_title(value)


def title_from_filename(filename: str) -> str:
    """Return a human title from a media filename without guessing metadata."""
    stem = Path(str(filename)).stem
    stem = re.sub(r"[._]+", " ", stem)
    title = " ".join(stem.split()).strip()
    if not title:
        return "Untitled Movie"
    if title == title.lower():
        title = title.title()
    return _clean_title(title)


def _movie_id(source: str, path: str) -> str:
    digest = hashlib.sha1(f"{source}:{path}".encode("utf-8", "replace")).hexdigest()[:12]
    return f"mv-{digest}"


def _atomic_write_json(path: str, data: Any, mode: int = 0o600) -> bool:
    try:
        parent = os.path.dirname(os.path.abspath(path))
        if parent:
            os.makedirs(parent, mode=0o700, exist_ok=True)
        tmp = f"{path}.tmp.{os.getpid()}"
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2, sort_keys=True)
            handle.write("\n")
        try:
            os.chmod(tmp, mode)
        except OSError:
            pass
        os.replace(tmp, path)
        return True
    except (OSError, TypeError, ValueError):
        return False


def _atomic_write_text(path: str, text: str, mode: int = 0o600) -> bool:
    try:
        parent = os.path.dirname(os.path.abspath(path))
        if parent:
            os.makedirs(parent, mode=0o700, exist_ok=True)
        tmp = f"{path}.tmp.{os.getpid()}"
        with open(tmp, "w", encoding="utf-8") as handle:
            handle.write(str(text))
        try:
            os.chmod(tmp, mode)
        except OSError:
            pass
        os.replace(tmp, path)
        return True
    except OSError:
        return False


def _load_json(path: str, max_bytes: int = MAX_CATALOG_BYTES) -> Any:
    try:
        if os.path.getsize(path) > max_bytes:
            return None
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError, TypeError):
        return None


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------


@dataclasses.dataclass(frozen=True)
class SubtitleTrack:
    """One selectable embedded, sidecar or synthetic subtitle track."""

    id: str
    kind: str  # sidecar | embedded | synthetic
    label: str
    path: str = ""
    stream_index: int = -1
    language: str = ""
    format: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "SubtitleTrack":
        return cls(
            id=str(raw.get("id") or ""),
            kind=str(raw.get("kind") or "sidecar"),
            label=str(raw.get("label") or "Subtitle"),
            path=str(raw.get("path") or ""),
            stream_index=int(raw.get("stream_index") or -1),
            language=str(raw.get("language") or ""),
            format=str(raw.get("format") or ""),
        )


@dataclasses.dataclass(frozen=True)
class MovieEntry:
    """One local/library movie entry.  Paths stay in local private state."""

    movie_id: str
    title: str
    path: str
    source: str = "local"  # local | ssh | synthetic
    extension: str = ""
    duration: float = 0.0
    size: int = 0
    mtime: float = 0.0
    sidecars: Tuple[str, ...] = ()
    subtitle_tracks: Tuple[SubtitleTrack, ...] = ()
    video_codec: str = ""
    width: int = 0
    height: int = 0
    genres: Tuple[str, ...] = ()
    metadata_known: bool = False
    media_kind: str = "movie"  # movie | episode | clip | incomplete
    series: str = ""
    season: int = 0
    episode: int = 0
    audio_tracks: Tuple[str, ...] = ()
    embedded_title: str = ""

    @property
    def effective_duration(self) -> float:
        try:
            value = float(self.duration)
        except (TypeError, ValueError):
            value = 0.0
        return value if value >= SYNTHETIC_MOVIE_MIN_DURATION else DEFAULT_MOVIE_DURATION

    @property
    def duration_known(self) -> bool:
        return self.metadata_known and self.duration >= SYNTHETIC_MOVIE_MIN_DURATION

    def to_dict(self) -> Dict[str, Any]:
        return {
            "movie_id": self.movie_id,
            "title": self.title,
            "path": self.path,
            "source": self.source,
            "extension": self.extension,
            "duration": self.duration,
            "size": self.size,
            "mtime": self.mtime,
            "sidecars": list(self.sidecars),
            "subtitle_tracks": [track.to_dict() for track in self.subtitle_tracks],
            "video_codec": self.video_codec,
            "width": self.width,
            "height": self.height,
            "genres": list(self.genres),
            "metadata_known": self.metadata_known,
            "media_kind": self.media_kind,
            "series": self.series,
            "season": self.season,
            "episode": self.episode,
            "audio_tracks": list(self.audio_tracks),
            "embedded_title": self.embedded_title,
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "MovieEntry":
        calls = [
            SubtitleTrack.from_dict(item)
            for item in (raw.get("subtitle_tracks") or [])
            if isinstance(item, Mapping) and item.get("id")
        ]
        return cls(
            movie_id=str(raw.get("movie_id") or ""),
            title=_clean_title(raw.get("title") or "Untitled Movie"),
            path=str(raw.get("path") or ""),
            source=str(raw.get("source") or "local"),
            extension=str(raw.get("extension") or ""),
            duration=float(raw.get("duration") or 0.0),
            size=int(raw.get("size") or 0),
            mtime=float(raw.get("mtime") or 0.0),
            sidecars=tuple(str(item) for item in (raw.get("sidecars") or [])),
            subtitle_tracks=tuple(calls),
            video_codec=str(raw.get("video_codec") or ""),
            width=int(raw.get("width") or 0),
            height=int(raw.get("height") or 0),
            genres=tuple(str(item) for item in (raw.get("genres") or [])),
            metadata_known=bool(raw.get("metadata_known", False)),
            media_kind=str(raw.get("media_kind") or "movie"),
            series=str(raw.get("series") or ""),
            season=int(raw.get("season") or 0),
            episode=int(raw.get("episode") or 0),
            audio_tracks=tuple(str(item) for item in (raw.get("audio_tracks") or [])),
            embedded_title=str(raw.get("embedded_title") or ""),
        )


@dataclasses.dataclass(frozen=True)
class MovieSlot:
    """The movie that deterministic wall-clock schedule says is playing."""

    movie: MovieEntry
    start_ts: float
    end_ts: float
    offset: float
    index: int
    cycle_seconds: float

    @property
    def feature_seconds(self) -> float:
        return max(SYNTHETIC_MOVIE_MIN_DURATION, self.movie.effective_duration)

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


# ---------------------------------------------------------------------------
# Synthetic test library (original, no FFmpeg/network required)
# ---------------------------------------------------------------------------


def synthetic_movies() -> List[MovieEntry]:
    """Return the clearly-labelled synthetic cinema test library."""
    specs = (
        ("synthetic-signal", "Synthetic Movie: Signal Beyond", 2700.0, 14, "bars", ("feature", "sci-fi")),
        ("synthetic-garden", "Synthetic Short: Orbital Garden", 1500.0, 23, "gradient", ("short", "documentary")),
        ("synthetic-tram", "Synthetic Movie: Midnight Tram", 1800.0, 31, "bars", ("feature", "late-night")),
        ("synthetic-reel", "Synthetic Reel: Colour Bars", 900.0, 42, "bars", ("short", "test")),
    )
    movies: List[MovieEntry] = []
    for movie_id, title, duration, seed, pattern, genres in specs:
        track = SubtitleTrack(
            id="synthetic:0", kind="synthetic", label="Synthetic English (test captions)",
            format="builtin", language="en",
        )
        movies.append(MovieEntry(
            movie_id=movie_id, title=title, path=f"synthetic://{movie_id}", source="synthetic",
            extension=".synthetic", duration=duration, size=0, mtime=0.0,
            sidecars=(), subtitle_tracks=(track,), video_codec="synthetic-rgb", width=320, height=180,
            genres=genres, metadata_known=True,
        ))
    return movies


def synthetic_seed_for_movie(movie: MovieEntry) -> int:
    return zlib.crc32(movie.movie_id.encode("utf-8")) & 0x7FFFFFFF


def synthetic_pattern_for_movie(movie: MovieEntry) -> str:
    if movie.genres and "documentary" in movie.genres:
        return "gradient"
    return "bars"


def synthetic_movie_cues(movie: MovieEntry) -> List[Cue]:
    """Original synthetic captions covering the entire synthetic movie."""
    duration = max(SYNTHETIC_MOVIE_MIN_DURATION, movie.effective_duration)
    lines = (
        f"{movie.title} - original synthetic test footage.",
        "No copyrighted film, frame, subtitle or real library path is shown.",
        "MattFlix Cinema renders local ASCII video on a true black background.",
        "Subtitles are synchronized to the movie playback clock.",
        "Press T to select another subtitle track, or O to browse the library.",
    )
    cues: List[Cue] = []
    step = 8.0
    index = 0
    start = 0.0
    while start < duration:
        end = min(duration, start + step)
        cues.append(Cue(start=start, end=end, text=lines[index % len(lines)], kind="movie"))
        start = end
        index += 1
    return cues


# ---------------------------------------------------------------------------
# FFprobe metadata helpers
# ---------------------------------------------------------------------------


def find_ffprobe(env: Optional[Mapping[str, str]] = None) -> Optional[str]:
    source = os.environ if env is None else env
    override = str(source.get("CATFLIX_FFPROBE", "") or "").strip()
    if override:
        path = shutil.which(override) or (override if os.path.isfile(override) and os.access(override, os.X_OK) else "")
        if path:
            return path
    return shutil.which("ffprobe")


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _parse_probe_dict(raw: Any) -> Dict[str, Any]:
    """Normalize FFprobe JSON into the small metadata set MattFlix needs."""
    if not isinstance(raw, dict):
        return {}
    fmt = raw.get("format") if isinstance(raw.get("format"), dict) else {}
    tags = fmt.get("tags") if isinstance(fmt.get("tags"), dict) else {}
    try:
        duration = max(0.0, float(fmt.get("duration") or 0.0))
    except (TypeError, ValueError):
        duration = 0.0
    video: Dict[str, Any] = {}
    subtitles: List[Dict[str, Any]] = []
    audio: List[str] = []
    for stream in raw.get("streams") or []:
        if not isinstance(stream, dict):
            continue
        codec_type = str(stream.get("codec_type") or "")
        codec_name = str(stream.get("codec_name") or "")
        stags = stream.get("tags") if isinstance(stream.get("tags"), dict) else {}
        language = str(stags.get("language") or "").strip()
        title = str(stags.get("title") or "").strip()
        if codec_type == "video" and not video:
            video = {
                "codec_name": codec_name,
                "width": _safe_int(stream.get("width")),
                "height": _safe_int(stream.get("height")),
            }
            if duration <= 0.0:
                try:
                    duration = max(0.0, float(stream.get("duration") or 0.0))
                except (TypeError, ValueError):
                    pass
        elif codec_type == "subtitle":
            subtitles.append({
                "stream_index": _safe_int(stream.get("index"), -1),
                "codec_name": codec_name,
                "language": language,
                "title": title,
            })
        elif codec_type == "audio":
            channels = _safe_int(stream.get("channels"))
            label = codec_name or "audio"
            if language:
                label += f" {language}"
            if channels:
                label += f" {channels}ch"
            audio.append(label)
    format_title = _clean_title(tags.get("title") or "")
    series = _clean_title(tags.get("showtitle") or tags.get("show_title") or "")
    season = _safe_int(tags.get("season_number") or tags.get("season"), 0)
    episode = _safe_int(tags.get("episode_sort") or tags.get("episode_number") or tags.get("episode"), 0)
    return {
        "duration": duration,
        "video": video,
        "subtitles": subtitles,
        "audio_tracks": audio,
        "format_title": format_title,
        "series": series,
        "season": max(0, season),
        "episode": max(0, episode),
    }


def decode_probe_json(data: bytes) -> Dict[str, Any]:
    if not data:
        return {}
    try:
        raw = json.loads(data[:2_000_000].decode("utf-8", "replace"))
    except (ValueError, TypeError):
        return {}
    return _parse_probe_dict(raw)


def probe_media(path: str, ffprobe: Optional[str] = None, timeout: float = 12.0) -> Dict[str, Any]:
    """Read local media metadata with FFprobe.  Returns {} when unavailable."""
    binary = ffprobe if ffprobe is not None else find_ffprobe()
    if not binary:
        return {}
    cmd = [
        binary, "-v", "error", "-print_format", "json",
        "-show_format", "-show_streams", str(path),
    ]
    try:
        proc = subprocess.run(
            cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=max(1.0, float(timeout)), start_new_session=True,
        )
    except (OSError, subprocess.TimeoutExpired):
        return {}
    if proc.returncode != 0 or not proc.stdout:
        return {}
    return decode_probe_json(proc.stdout)


def parse_episode_identifier(filename: str) -> Tuple[str, int, int, str]:
    """Extract (series, season, episode, episode title) from a filename."""
    stem = Path(str(filename)).stem
    clean = " ".join(re.sub(r"[._]+", " ", stem).split())
    patterns = (
        r"(?i)^(?P<series>.+?)\s*[\s._-]*S(?P<s>\d{1,2})[ ._-]*E(?P<e>\d{1,3})\b[ ._-]*(?P<rest>.*)$",
        r"(?i)^(?P<series>.+?)\s*[\s._-]*(?P<s>\d{1,2})x(?P<e>\d{1,3})\b[ ._-]*(?P<rest>.*)$",
        r"(?i)^(?P<series>.+?)\s*[\s._-]*Season[ ._-]*(?P<s>\d{1,2})\s*Episode[ ._-]*(?P<e>\d{1,3})\b[ ._-]*(?P<rest>.*)$",
    )
    for pattern in patterns:
        match = re.match(pattern, clean)
        if match:
            return (
                _clean_title(match.group("series")) or "Series",
                max(1, _safe_int(match.group("s"), 1)),
                max(1, _safe_int(match.group("e"), 1)),
                _clean_title(match.group("rest") or ""),
            )
    return "", 0, 0, ""


def classify_media(
    path: str,
    *,
    duration: float = 0.0,
    size: int = 0,
    metadata_known: bool = False,
    series: str = "",
    season: int = 0,
    episode: int = 0,
) -> Tuple[str, str, int, int, str]:
    """Distinguish movies, episodes, clips and incomplete files without guessing."""
    name = Path(str(path)).name
    lower = name.lower()
    stem = Path(name).stem
    if size <= 0 or lower.startswith("._") or lower.endswith((".part", ".tmp", ".crdownload", ".download", ".partial", ".incomplete")):
        return "incomplete", series, season, episode, ""
    parsed_series, parsed_season, parsed_episode, rest = parse_episode_identifier(name)
    if not series and parsed_series:
        series, season, episode = parsed_series, parsed_season, parsed_episode
    if not series:
        # The approved library organizes television in Show/Season NN folders;
        # derive that structure without assuming every file is a movie.
        path_parts = Path(str(path)).parts
        for idx in range(len(path_parts) - 2, 0, -1):
            match = re.match(r"(?i)^(?:season|series|s)[ ._-]*(\d{1,3})$", path_parts[idx].strip())
            if not match:
                continue
            folder_season = max(1, int(match.group(1)))
            folder_show = parse_movie_filename(path_parts[idx - 1])[0]
            if not folder_show:
                folder_show = title_from_filename(path_parts[idx - 1])
            series, season = folder_show, folder_season
            if episode <= 0:
                bare_text = " ".join(re.sub(r"[._]+", " ", stem).split())
                bare = re.match(r"(?i)^(?:e(?:p(?:isode)?)?[ ._-]*)?(\d{1,3})(?:[ ._-]+(.*))?$", bare_text)
                if bare:
                    episode = max(1, int(bare.group(1)))
                    if not rest:
                        rest = _clean_title(bare.group(2) or "")
            break
    if series and season > 0 and episode > 0:
        label = _clean_title(f"{series} S{season:02d}E{episode:02d} {rest}".strip())
        return "episode", series, season, episode, label
    clip_marker = re.search(r"(?i)\b(trailer|sample|clip|teaser|promo|featurette|behind the scenes)\b", stem)
    if clip_marker or (metadata_known and 0.0 < float(duration) < 600.0):
        return "clip", series, season, episode, ""
    return "movie", series, season, episode, ""


def _title_guess_from_sidecar(media_stem: str, sidecar_stem: str) -> str:
    suffix = sidecar_stem[len(media_stem):].lstrip("._- ") if sidecar_stem.lower().startswith(media_stem.lower()) else ""
    return suffix[:40]


def _build_subtitle_tracks(
    sidecars: Sequence[str],
    media_stem: str,
    embedded: Sequence[Mapping[str, Any]] = (),
) -> Tuple[SubtitleTrack, ...]:
    tracks: List[SubtitleTrack] = []
    for index, sidecar in enumerate(sidecars):
        ext = Path(sidecar).suffix.lower()
        fmt = ext.lstrip(".").upper() or "SUB"
        suffix = _title_guess_from_sidecar(media_stem, Path(sidecar).stem)
        language = suffix if suffix and _LANG_RE.match(suffix) else ""
        label = f"{fmt} {suffix.upper()}" if suffix else fmt
        tracks.append(SubtitleTrack(
            id=f"sidecar:{index}", kind="sidecar", label=label.strip(), path=str(sidecar),
            language=language.lower(), format=fmt.lower(),
        ))
    for item in embedded:
        codec = str(item.get("codec_name") or "subtitle").upper()
        language = str(item.get("language") or "").strip()
        title = str(item.get("title") or "").strip()
        stream_index = int(item.get("stream_index") or -1)
        if stream_index < 0:
            continue
        # Text subtitle codecs can be extracted with FFmpeg; bitmap formats are
        # listed by FFprobe but not supported as terminal text.
        supported = {"subrip", "srt", "ass", "ssa", "webvtt", "mov_text", "text", "utf8"}
        if codec.lower() not in supported:
            continue
        label_parts = ["Embedded", codec]
        if language:
            label_parts.append(language.upper())
        elif title:
            label_parts.append(title[:24])
        else:
            label_parts.append(f"#{stream_index}")
        tracks.append(SubtitleTrack(
            id=f"embedded:{stream_index}", kind="embedded", label=" ".join(label_parts),
            stream_index=stream_index, language=language.lower(), format=codec.lower(),
        ))
    return tuple(tracks)


# ---------------------------------------------------------------------------
# Read-only SSH client and local private catalog/metadata cache
# ---------------------------------------------------------------------------


class SshCinemaClient:
    """Read-only SSH access to the owner's R510 library.

    Uses the existing passwordless SSH configuration (default host alias
    ``r510``).  Never disables host-key checks, never writes to the remote
    host, and tracks subprocess groups so channel changes/exit terminate them.
    """

    def __init__(
        self,
        host: str = "r510",
        *,
        ssh_bin: Optional[str] = None,
        remote_timeout: float = 20.0,
        fetch_timeout: float = 900.0,
    ) -> None:
        clean_host = str(host or "r510").strip()
        if not clean_host or not _HOST_RE.match(clean_host):
            raise ValueError("Invalid cinema SSH host alias")
        self.host = clean_host
        self.ssh_bin = ssh_bin or os.environ.get("CATFLIX_CINEMA_SSH", "").strip() or "ssh"
        self.remote_timeout = max(1.0, float(remote_timeout))
        self.fetch_timeout = max(10.0, float(fetch_timeout))
        self._lock = threading.Lock()
        self._procs: List[subprocess.Popen[Any]] = []
        self._stopped = False
        self.allowed_root = ""
        self.remote_ffmpeg = os.environ.get("CATFLIX_CINEMA_REMOTE_FFMPEG", "").strip() or "ffmpeg"
        self.remote_ffprobe = os.environ.get("CATFLIX_CINEMA_REMOTE_FFPROBE", "").strip() or "ffprobe"

    def _base(self) -> List[str]:
        return [
            self.ssh_bin, "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
            self.host,
        ]

    def _register(self, proc: subprocess.Popen[Any]) -> None:
        with self._lock:
            self._procs.append(proc)

    def _unregister(self, proc: subprocess.Popen[Any]) -> None:
        with self._lock:
            if proc in self._procs:
                self._procs.remove(proc)

    @staticmethod
    def _kill_proc(proc: subprocess.Popen[Any]) -> None:
        if proc.poll() is not None:
            return
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        except (OSError, ProcessLookupError, AttributeError):
            try:
                proc.terminate()
            except OSError:
                pass
        try:
            proc.wait(timeout=0.6)
            return
        except subprocess.TimeoutExpired:
            pass
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except (OSError, ProcessLookupError, AttributeError):
            try:
                proc.kill()
            except OSError:
                pass
        try:
            proc.wait(timeout=0.5)
        except Exception:
            pass

    def stop(self) -> None:
        self._stopped = True
        with self._lock:
            procs = list(self._procs)
            self._procs.clear()
        for proc in procs:
            self._kill_proc(proc)

    def reset(self) -> None:
        self._stopped = False

    def _check_path(self, path: str) -> str:
        """Restrict remote commands to approved media paths (no shell injection)."""
        clean = str(path or "")
        if not clean or "\x00" in clean or "\n" in clean or "\r" in clean:
            raise ValueError("Invalid remote cinema path")
        if self.allowed_root:
            root = os.path.normpath(self.allowed_root)
            candidate = os.path.normpath(clean)
            if candidate != root and not candidate.startswith(root + os.sep):
                raise ValueError("Remote path is outside the approved cinema library")
        return clean

    def _run_capture(self, remote_cmd: str, timeout: float) -> bytes:
        if self._stopped:
            raise RuntimeError("CINEMA TRANSFER CANCELLED")
        cmd = self._base() + [remote_cmd]
        try:
            proc = subprocess.Popen(
                cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        except OSError as exc:
            raise RuntimeError(f"SSH UNAVAILABLE: {exc}") from exc
        self._register(proc)
        try:
            out, _ = proc.communicate(timeout=max(1.0, float(timeout)))
        except subprocess.TimeoutExpired:
            self._kill_proc(proc)
            raise RuntimeError("R510 READ-ONLY SSH TIMED OUT")
        except Exception as exc:
            self._kill_proc(proc)
            raise RuntimeError("R510 READ-ONLY SSH FAILED") from exc
        finally:
            self._unregister(proc)
        if self._stopped:
            raise RuntimeError("CINEMA TRANSFER CANCELLED")
        if proc.returncode == 255:
            # Tailscale SSH can occasionally ask for owner authentication.
            # BatchMode keeps it non-interactive; ask the owner to run ssh once.
            raise RuntimeError("R510 SSH AUTH REQUIRED - RUN SSH ONCE, THEN RETRY")
        if proc.returncode != 0:
            raise RuntimeError(f"R510 READ-ONLY SSH ERROR (EXIT {proc.returncode})")
        return out or b""

    def list_entries(self, root: str) -> Tuple[List[Tuple[str, int, float]], str]:
        """List media paths with size/mtime using read-only find (NUL-separated)."""
        clean_root = str(root or "").strip()
        try:
            clean_root = self._check_path(clean_root)
        except ValueError as exc:
            return [], str(exc)
        quoted = shlex.quote(clean_root)
        patterns = " -o ".join(f"-iname '*{ext}'" for ext in (MEDIA_EXTENSIONS + SUBTITLE_EXTENSIONS))
        remote_cmd = (
            f"find {quoted} -maxdepth 6 -type f \\( {patterns} \\) "
            "-printf '%s\\t%T@\\t%p\\0'"
        )
        try:
            out = self._run_capture(remote_cmd, self.remote_timeout)
        except RuntimeError as exc:
            return [], str(exc)
        entries: List[Tuple[str, int, float]] = []
        for chunk in out.split(b"\x00"):
            if not chunk:
                continue
            item = chunk.decode("utf-8", "replace")
            parts = item.split("\t", 2)
            if len(parts) == 3:
                try:
                    size = max(0, int(float(parts[0])))
                except (TypeError, ValueError):
                    size = 0
                try:
                    mtime = max(0.0, float(parts[1]))
                except (TypeError, ValueError):
                    mtime = 0.0
                path = parts[2].strip()
            else:
                size, mtime, path = 0, 0.0, item.strip()
            if path:
                entries.append((path, size, mtime))
        return entries, ""

    def list_paths(self, root: str) -> Tuple[List[str], str]:
        """List media/subtitle paths under the remote library root (read-only)."""
        clean_root = str(root or "").strip()
        if not clean_root or "\x00" in clean_root or "\n" in clean_root:
            return [], "CINEMA REMOTE ROOT NOT CONFIGURED"
        if self._stopped:
            return [], "CINEMA TRANSFER CANCELLED"
        quoted = shlex.quote(clean_root)
        patterns = " -o ".join(f"-iname '*{ext}'" for ext in (MEDIA_EXTENSIONS + SUBTITLE_EXTENSIONS))
        remote_cmd = (
            f"find {quoted} -maxdepth 6 -type f \\( {patterns} \\) -print0"
        )
        cmd = self._base() + [remote_cmd]
        try:
            proc = subprocess.Popen(
                cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
        except OSError as exc:
            return [], f"SSH UNAVAILABLE: {exc}"
        self._register(proc)
        try:
            out, _ = proc.communicate(timeout=self.remote_timeout)
        except subprocess.TimeoutExpired:
            self._kill_proc(proc)
            return [], "CINEMA LIBRARY LISTING TIMED OUT"
        except Exception:
            self._kill_proc(proc)
            return [], "CINEMA LIBRARY LISTING FAILED"
        finally:
            self._unregister(proc)
        if self._stopped:
            return [], "CINEMA TRANSFER CANCELLED"
        if proc.returncode != 0:
            return [], f"R510 READ-ONLY SSH ERROR (EXIT {proc.returncode})"
        paths: List[str] = []
        for chunk in (out or b"").split(b"\x00"):
            if not chunk:
                continue
            try:
                item = chunk.decode("utf-8", "replace").strip()
            except Exception:
                continue
            if item:
                paths.append(item)
        return paths, ""

    def read_bytes(self, path: str, max_bytes: int = MAX_SIDECAR_BYTES) -> bytes:
        clean = self._check_path(path)
        remote_cmd = f"cat -- {shlex.quote(clean)}"
        out = self._run_capture(remote_cmd, self.remote_timeout)
        return out[:max_bytes]

    def probe_media(self, path: str, ffprobe: Optional[str] = None, timeout: float = 12.0) -> Dict[str, Any]:
        """Run FFprobe on the R510 and return normalized metadata (read-only)."""
        try:
            clean = self._check_path(path)
        except ValueError:
            return {}
        binary = ffprobe or self.remote_ffprobe
        remote_cmd = shlex.join([
            str(binary), "-v", "error", "-print_format", "json",
            "-show_format", "-show_streams", clean,
        ])
        try:
            out = self._run_capture(remote_cmd, timeout)
        except RuntimeError:
            return {}
        return decode_probe_json(out)

    def extract_subtitle(self, path: str, stream_index: int, ffmpeg: Optional[str] = None, timeout: float = 30.0) -> bytes:
        """Extract one embedded text subtitle on the R510 over read-only SSH."""
        clean = self._check_path(path)
        binary = ffmpeg or self.remote_ffmpeg
        remote_cmd = shlex.join([
            str(binary), "-hide_banner", "-nostdin", "-loglevel", "error",
            "-i", clean, "-map", f"0:{int(stream_index)}", "-vn", "-an", "-f", "srt", "pipe:1",
        ])
        return self._run_capture(remote_cmd, timeout)[:MAX_SIDECAR_BYTES]

    def fetch_file(self, path: str, destination: str) -> None:
        """Copy one remote movie into the local private cache without modifying R510."""
        if self._stopped:
            raise RuntimeError("Cinema transfer cancelled")
        clean = self._check_path(path)
        parent = os.path.dirname(os.path.abspath(destination))
        if parent:
            os.makedirs(parent, mode=0o700, exist_ok=True)
        tmp = f"{destination}.part.{os.getpid()}"
        remote_cmd = f"cat -- {shlex.quote(clean)}"
        cmd = self._base() + [remote_cmd]
        try:
            with open(tmp, "wb") as out_handle:
                proc = subprocess.Popen(
                    cmd, stdin=subprocess.DEVNULL, stdout=out_handle, stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
                self._register(proc)
                try:
                    proc.wait(timeout=self.fetch_timeout)
                except subprocess.TimeoutExpired:
                    self._kill_proc(proc)
                    raise RuntimeError("Cinema movie fetch timed out")
                finally:
                    self._unregister(proc)
            if self._stopped or proc.returncode != 0:
                raise RuntimeError("Cinema movie fetch failed")
            if os.path.getsize(tmp) <= 0:
                raise RuntimeError("Cinema movie fetch produced an empty file")
            try:
                os.chmod(tmp, 0o600)
            except OSError:
                pass
            os.replace(tmp, destination)
        finally:
            try:
                if os.path.exists(tmp):
                    os.unlink(tmp)
            except OSError:
                pass


class CinemaLibrary:
    """Library scanner, private SQLite catalog, and read-only remote reader."""

    SCHEMA = """
    CREATE TABLE IF NOT EXISTS media (
        mode TEXT NOT NULL,
        path TEXT NOT NULL,
        movie_id TEXT NOT NULL,
        title TEXT NOT NULL,
        size INTEGER NOT NULL DEFAULT 0,
        mtime REAL NOT NULL DEFAULT 0,
        media_kind TEXT NOT NULL DEFAULT 'movie',
        series TEXT NOT NULL DEFAULT '',
        season INTEGER NOT NULL DEFAULT 0,
        episode INTEGER NOT NULL DEFAULT 0,
        extension TEXT NOT NULL DEFAULT '',
        duration REAL NOT NULL DEFAULT 0,
        video_codec TEXT NOT NULL DEFAULT '',
        width INTEGER NOT NULL DEFAULT 0,
        height INTEGER NOT NULL DEFAULT 0,
        audio_tracks TEXT NOT NULL DEFAULT '[]',
        sidecars TEXT NOT NULL DEFAULT '[]',
        subtitle_tracks TEXT NOT NULL DEFAULT '[]',
        embedded_title TEXT NOT NULL DEFAULT '',
        genres TEXT NOT NULL DEFAULT '[]',
        metadata_known INTEGER NOT NULL DEFAULT 0,
        probe_json TEXT NOT NULL DEFAULT '{}',
        updated REAL NOT NULL DEFAULT 0,
        PRIMARY KEY (mode, path)
    );
    CREATE TABLE IF NOT EXISTS library_meta (
        mode TEXT PRIMARY KEY, updated REAL NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT ''
    );
    """

    def __init__(
        self,
        *,
        env: Optional[Mapping[str, str]] = None,
        state_dir: Optional[str] = None,
        cache_dir: Optional[str] = None,
        local_dir: Optional[str] = None,
        remote_root: Optional[str] = None,
        ssh_host: Optional[str] = None,
        synthetic: Optional[bool] = None,
        probe_fn: Optional[Callable[[str], Dict[str, Any]]] = None,
        ssh_client: Optional[SshCinemaClient] = None,
        ffmpeg: Optional[str] = None,
    ) -> None:
        source_env = os.environ if env is None else env
        default_state = os.path.join(os.path.expanduser("~"), ".config", "catflix", "cinema")
        default_cache = os.path.join(os.path.expanduser("~"), ".cache", "catflix", "cinema")
        config = load_cinema_config(env)
        self.state_dir = os.path.abspath(state_dir or str(source_env.get("CATFLIX_CINEMA_STATE_DIR", "") or default_state))
        self.cache_dir = os.path.abspath(cache_dir or str(source_env.get("CATFLIX_CINEMA_CACHE_DIR", "") or default_cache))
        if local_dir is not None:
            self.local_dir = os.path.abspath(str(local_dir))
        elif source_env.get("CATFLIX_CINEMA_LOCAL_DIR"):
            self.local_dir = os.path.abspath(str(source_env.get("CATFLIX_CINEMA_LOCAL_DIR")))
        elif config.get("local_dir"):
            self.local_dir = os.path.abspath(config["local_dir"])
        else:
            self.local_dir = ""
        env_remote = str(source_env.get("CATFLIX_CINEMA_REMOTE_ROOT", "") or "").strip()
        self.remote_root = str(
            remote_root if remote_root is not None else (env_remote or config.get("remote_root") or "")
        ).strip()
        host = ssh_host if ssh_host is not None else (
            source_env.get("CATFLIX_CINEMA_SSH_HOST", "") or config.get("ssh_host") or "r510"
        )
        self.ssh_client = ssh_client or SshCinemaClient(host=host)
        if self.remote_root:
            self.ssh_client.allowed_root = self.remote_root
        self._synthetic = _env_truthy("CATFLIX_CINEMA_TEST_SOURCE", source_env) if synthetic is None else bool(synthetic)
        self.ffprobe = find_ffprobe(source_env)
        self.ffmpeg = ffmpeg if ffmpeg is not None else find_ffmpeg()
        self.remote_ffmpeg = str(source_env.get("CATFLIX_CINEMA_REMOTE_FFMPEG", "") or "ffmpeg").strip() or "ffmpeg"
        self.remote_ffprobe = str(source_env.get("CATFLIX_CINEMA_REMOTE_FFPROBE", "") or "ffprobe").strip() or "ffprobe"
        self.ssh_client.remote_ffmpeg = self.remote_ffmpeg
        self.ssh_client.remote_ffprobe = self.remote_ffprobe
        self.decode_mode = str(
            source_env.get("CATFLIX_CINEMA_DECODE_MODE", "") or config.get("decode_mode") or "auto"
        ).strip().lower()
        if self.decode_mode not in ("auto", "remote", "local"):
            self.decode_mode = "auto"
        try:
            self.probe_workers = max(1, min(8, int(source_env.get("CATFLIX_CINEMA_PROBE_WORKERS", "4") or 4)))
        except (TypeError, ValueError):
            self.probe_workers = 4
        self.force_reprobe = _env_truthy("CATFLIX_CINEMA_REPROBE", source_env)
        self._probe_fn = probe_fn
        self.db_path = os.path.join(self.state_dir, "cinema.sqlite3")
        self.catalog_path = self.db_path
        self._db_conn: Optional[sqlite3.Connection] = None
        self._db_lock = threading.Lock()
        self._lock = threading.Lock()
        if self.mode == "ssh":
            self.ssh_client.reset()

    # -- configuration -------------------------------------------------------
    @property
    def mode(self) -> str:
        if self._synthetic:
            return "synthetic"
        if self.local_dir:
            return "local"
        if self.remote_root:
            return "ssh"
        return "none"

    @property
    def configured(self) -> bool:
        return self.mode != "none"

    @property
    def source_summary(self) -> str:
        mode = self.mode
        if mode == "synthetic":
            return "SYNTHETIC TEST FOOTAGE - ORIGINAL MATTFLIX TEST PATTERN"
        if mode == "local":
            return "LOCAL AUTHORIZED MOVIE DIRECTORY (READ-ONLY)"
        if mode == "ssh":
            return f"R510 READ-ONLY SSH LIBRARY ({self.ssh_client.host})"
        return "CINEMA LIBRARY NOT CONFIGURED - SET CATFLIX_CINEMA_REMOTE_ROOT OR CATFLIX_CINEMA_LOCAL_DIR"

    @property
    def is_synthetic(self) -> bool:
        return self.mode == "synthetic"

    @property
    def prefer_remote_decode(self) -> bool:
        """SSH libraries decode on the R510 with its FFmpeg unless disabled."""
        return self.mode == "ssh" and self.decode_mode != "local"

    def validate_remote_path(self, path: str) -> str:
        return self.ssh_client._check_path(path)

    def _connect_db(self) -> sqlite3.Connection:
        with self._db_lock:
            if self._db_conn is not None:
                return self._db_conn
            os.makedirs(self.state_dir, mode=0o700, exist_ok=True)
            conn = sqlite3.connect(self.db_path, timeout=10.0)
            conn.row_factory = sqlite3.Row
            conn.executescript(self.SCHEMA)
            conn.commit()
            try:
                os.chmod(self.db_path, 0o600)
            except OSError:
                pass
            self._db_conn = conn
            return conn

    def close(self) -> None:
        with self._db_lock:
            conn = self._db_conn
            self._db_conn = None
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass

    def __del__(self) -> None:  # pragma: no cover - best effort cleanup
        try:
            self.close()
        except Exception:
            pass

    def _probe(self, mode: str, path: str) -> Dict[str, Any]:
        if self._probe_fn is not None:
            try:
                data = self._probe_fn(path)
                return dict(data) if isinstance(data, dict) else {}
            except Exception:
                return {}
        if mode == "ssh":
            return self.ssh_client.probe_media(path, ffprobe=self.remote_ffprobe)
        return probe_media(path, self.ffprobe)

    def _row_to_meta(self, row: Mapping[str, Any]) -> Dict[str, Any]:
        try:
            raw = json.loads(str(row.get("probe_json") or "{}"))
        except (ValueError, TypeError):
            raw = {}
        if isinstance(raw, dict) and raw:
            return raw
        return {
            "duration": float(row.get("duration") or 0.0),
            "video": {"codec_name": row.get("video_codec") or "", "width": row.get("width") or 0, "height": row.get("height") or 0},
            "subtitles": [],
        }

    def _row_to_entry(self, row: Mapping[str, Any]) -> MovieEntry:
        def json_list(name: str) -> List[Any]:
            try:
                value = json.loads(str(row.get(name) or "[]"))
            except (ValueError, TypeError):
                value = []
            return value if isinstance(value, list) else []

        tracks = [
            SubtitleTrack.from_dict(item) for item in json_list("subtitle_tracks")
            if isinstance(item, Mapping) and item.get("id")
        ]
        return MovieEntry(
            movie_id=str(row.get("movie_id") or ""), title=str(row.get("title") or "Untitled Movie"),
            path=str(row.get("path") or ""), source=str(row.get("mode") or "local"),
            extension=str(row.get("extension") or ""), duration=float(row.get("duration") or 0.0),
            size=int(row.get("size") or 0), mtime=float(row.get("mtime") or 0.0),
            sidecars=tuple(str(x) for x in json_list("sidecars")), subtitle_tracks=tuple(tracks),
            video_codec=str(row.get("video_codec") or ""), width=int(row.get("width") or 0),
            height=int(row.get("height") or 0), genres=tuple(str(x) for x in json_list("genres")),
            metadata_known=bool(row.get("metadata_known")), media_kind=str(row.get("media_kind") or "movie"),
            series=str(row.get("series") or ""), season=int(row.get("season") or 0),
            episode=int(row.get("episode") or 0), audio_tracks=tuple(str(x) for x in json_list("audio_tracks")),
            embedded_title=str(row.get("embedded_title") or ""),
        )

    def _upsert_row(self, mode: str, entry: MovieEntry, probe_json: str, conn: sqlite3.Connection) -> None:
        conn.execute(
            """INSERT OR REPLACE INTO media (
                mode, path, movie_id, title, size, mtime, media_kind, series, season, episode,
                extension, duration, video_codec, width, height, audio_tracks, sidecars,
                subtitle_tracks, embedded_title, genres, metadata_known, probe_json, updated
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                mode, entry.path, entry.movie_id, entry.title, entry.size, entry.mtime,
                entry.media_kind, entry.series, entry.season, entry.episode, entry.extension,
                entry.duration, entry.video_codec, entry.width, entry.height,
                json.dumps(list(entry.audio_tracks)), json.dumps(list(entry.sidecars)),
                json.dumps([track.to_dict() for track in entry.subtitle_tracks]),
                entry.embedded_title, json.dumps(list(entry.genres)), int(entry.metadata_known),
                probe_json, time.time(),
            ),
        )

    def _row_cache_matches(self, row: Mapping[str, Any], size: int, mtime: float) -> bool:
        if self.force_reprobe:
            return False
        cached_size = int(row.get("size") or 0)
        cached_mtime = float(row.get("mtime") or 0.0)
        if cached_size == 0 and cached_mtime == 0.0:
            # Remote listing without stat data: reuse by path only.
            return True
        return cached_size == int(size) and abs(cached_mtime - float(mtime)) <= 0.001

    # -- entry construction --------------------------------------------------
    def _entry_from_meta(
        self,
        mode: str,
        media_path: str,
        meta: Mapping[str, Any],
        sidecars: Sequence[str],
        *,
        size: int = 0,
        mtime: float = 0.0,
    ) -> MovieEntry:
        video = meta.get("video") if isinstance(meta.get("video"), dict) else {}
        sidecar_list = tuple(str(item) for item in sidecars)
        embedded_subs = meta.get("subtitles") if isinstance(meta.get("subtitles"), list) else []
        tracks = _build_subtitle_tracks(sidecar_list, Path(media_path).stem, embedded_subs)
        duration = float(meta.get("duration") or 0.0)
        metadata_known = duration >= SYNTHETIC_MOVIE_MIN_DURATION
        embedded_title = _clean_title(meta.get("format_title") or "")
        meta_series = _clean_title(meta.get("series") or "")
        meta_season = max(0, _safe_int(meta.get("season"), 0))
        meta_episode = max(0, _safe_int(meta.get("episode"), 0))
        media_kind, series, season, episode, episode_label = classify_media(
            media_path, duration=duration, size=int(size), metadata_known=metadata_known,
            series=meta_series, season=meta_season, episode=meta_episode,
        )
        filename_title = title_from_filename(Path(media_path).name)
        if media_kind == "episode":
            title = embedded_title or episode_label or filename_title
        elif embedded_title:
            title = embedded_title
        else:
            title = filename_title
        genres = ["cinema"]
        if media_kind == "episode":
            genres.append("series")
        elif media_kind == "movie":
            genres.append("movie")
        return MovieEntry(
            movie_id=_movie_id(mode, media_path),
            title=title, path=str(media_path), source=mode,
            extension=Path(media_path).suffix.lower(), duration=duration,
            size=int(size), mtime=float(mtime), sidecars=sidecar_list,
            subtitle_tracks=tracks, video_codec=str(video.get("codec_name") or ""),
            width=int(video.get("width") or 0), height=int(video.get("height") or 0),
            genres=tuple(genres), metadata_known=metadata_known,
            media_kind=media_kind, series=series, season=season, episode=episode,
            audio_tracks=tuple(str(item) for item in (meta.get("audio_tracks") or [])),
            embedded_title=embedded_title,
        )

    @staticmethod
    def _is_media(path: str) -> bool:
        return Path(str(path)).suffix.lower() in MEDIA_EXTENSIONS

    @staticmethod
    def _is_sidecar(path: str) -> bool:
        return Path(str(path)).suffix.lower() in SUBTITLE_EXTENSIONS

    @staticmethod
    def _sidecars_for(media_path: str, paths: Iterable[str]) -> List[str]:
        media_stem = Path(media_path).stem.lower()
        matches: List[str] = []
        for candidate in paths:
            if candidate == media_path or not CinemaLibrary._is_sidecar(candidate):
                continue
            side_stem = Path(candidate).stem.lower()
            if (
                side_stem == media_stem
                or side_stem.startswith(media_stem + ".")
                or side_stem.startswith(media_stem + "_")
                or side_stem.startswith(media_stem + "-")
            ):
                matches.append(candidate)
        matches.sort(key=lambda item: item.lower())
        return matches

    def _refresh_entries(
        self,
        mode: str,
        entries: Sequence[Tuple[str, int, float]],
        probe_media_fn: Optional[Callable[[str], Dict[str, Any]]] = None,
    ) -> List[MovieEntry]:
        """Index media incrementally with bounded probe concurrency.

        Unchanged files (same size/mtime) reuse the private SQLite row and are
        never probed again.  New or changed files are probed by a small
        thread pool and committed as they complete.
        """
        conn = self._connect_db()
        cached_rows: Dict[str, Dict[str, Any]] = {}
        for row in conn.execute("SELECT * FROM media WHERE mode = ?", (mode,)):
            cached_rows[str(row["path"])] = dict(row)
        all_paths = [path for path, _size, _mtime in entries]
        media_entries: List[Tuple[str, int, float]] = []
        for path, size, mtime in entries:
            parts = [part for part in str(path).replace("\\", "/").split("/") if part]
            if any(
                is_ignored_part(part, is_dir=idx < len(parts) - 1)
                for idx, part in enumerate(parts)
            ):
                continue
            if self._is_media(path):
                media_entries.append((str(path), max(0, int(size)), max(0.0, float(mtime))))
        media_entries.sort(key=lambda item: item[0])
        result_by_path: Dict[str, MovieEntry] = {}
        pending: List[Tuple[str, int, float, List[str]]] = []
        for media_path, size, mtime in media_entries:
            sidecars = self._sidecars_for(media_path, all_paths)
            row = cached_rows.get(media_path)
            if row is not None and self._row_cache_matches(row, size, mtime):
                entry = self._row_to_entry(row)
                if list(entry.sidecars) != sidecars:
                    meta = self._row_to_meta(row)
                    entry = self._entry_from_meta(mode, media_path, meta, sidecars, size=size, mtime=mtime)
                    self._upsert_row(mode, entry, json.dumps(meta), conn)
                result_by_path[media_path] = entry
            else:
                pending.append((media_path, size, mtime, sidecars))
        if pending:
            def probe_one(item: Tuple[str, int, float, List[str]]) -> Dict[str, Any]:
                path = item[0]
                if probe_media_fn is not None:
                    try:
                        data = probe_media_fn(path)
                        return dict(data) if isinstance(data, dict) else {}
                    except Exception:
                        return {}
                return self._probe(mode, path)

            with concurrent.futures.ThreadPoolExecutor(
                max_workers=self.probe_workers, thread_name_prefix="catflix-cinema-probe",
            ) as pool:
                futures = {pool.submit(probe_one, item): item for item in pending}
                completed = 0
                for future in concurrent.futures.as_completed(futures):
                    item = futures[future]
                    try:
                        meta = future.result()
                    except Exception:
                        meta = {}
                    media_path, size, mtime, sidecars = item
                    entry = self._entry_from_meta(mode, media_path, meta, sidecars, size=size, mtime=mtime)
                    self._upsert_row(mode, entry, json.dumps(meta), conn)
                    result_by_path[media_path] = entry
                    completed += 1
                    if completed % 16 == 0:
                        conn.commit()
            conn.commit()
        return [result_by_path[path] for path, _size, _mtime in media_entries]

    def _scan_local(self) -> Tuple[List[MovieEntry], str]:
        root = self.local_dir
        if not root or not os.path.isdir(root):
            return [], "CINEMA LOCAL DIRECTORY NOT FOUND"
        entries: List[Tuple[str, int, float]] = []
        try:
            for dirpath, dirnames, filenames in os.walk(root):
                dirnames[:] = sorted(
                    d for d in dirnames if not d.startswith(".") and not is_ignored_part(d, is_dir=True)
                )
                rel_depth = os.path.relpath(dirpath, root).count(os.sep)
                if rel_depth >= 6:
                    dirnames[:] = []
                for name in sorted(filenames):
                    if name.startswith(".") or is_ignored_part(name, is_dir=False):
                        continue
                    full = os.path.join(dirpath, name)
                    if not (self._is_media(full) or self._is_sidecar(full)):
                        continue
                    try:
                        stat = os.stat(full)
                        size, mtime = int(stat.st_size), float(stat.st_mtime)
                    except OSError:
                        size, mtime = 0, 0.0
                    entries.append((full, size, mtime))
        except OSError as exc:
            return [], f"CINEMA LOCAL SCAN ERROR: {exc}"
        movies = self._refresh_entries("local", entries)
        return movies, f"LOCAL AUTHORIZED LIBRARY - {len(movies)} ITEM(S)"

    def _scan_remote(self) -> Tuple[List[MovieEntry], str]:
        if not self.remote_root:
            return [], "CINEMA REMOTE ROOT NOT CONFIGURED"
        entries, error = self.ssh_client.list_entries(self.remote_root)
        if error:
            return [], error
        movies = self._refresh_entries("ssh", entries)
        return movies, f"R510 READ-ONLY LIBRARY - {len(movies)} ITEM(S)"

    def _scan_synthetic(self) -> Tuple[List[MovieEntry], str]:
        movies = synthetic_movies()
        return movies, f"SYNTHETIC TEST FOOTAGE - {len(movies)} TEST MOVIE(S)"

    # -- catalog cache (private SQLite database on Kali) ----------------------
    def load_cached_catalog(self) -> Tuple[List[MovieEntry], str]:
        mode = self.mode
        if mode == "synthetic":
            return self._scan_synthetic()
        if mode == "none":
            return [], self.source_summary
        conn = self._connect_db()
        rows = list(conn.execute("SELECT * FROM media WHERE mode = ? ORDER BY path", (mode,)))
        if not rows:
            return [], "CINEMA CATALOG NOT SCANNED YET"
        movies = [self._row_to_entry(dict(row)) for row in rows]
        meta_row = conn.execute("SELECT status FROM library_meta WHERE mode = ?", (mode,)).fetchone()
        status = str(meta_row["status"] if meta_row is not None and meta_row["status"] else f"{mode.upper()} CINEMA LIBRARY")
        return movies, status

    def _save_catalog_status(self, mode: str, status: str) -> None:
        conn = self._connect_db()
        conn.execute(
            "INSERT OR REPLACE INTO library_meta (mode, updated, status) VALUES (?, ?, ?)",
            (mode, time.time(), status),
        )
        conn.commit()

    def refresh(self) -> Tuple[List[MovieEntry], str]:
        mode = self.mode
        if mode == "synthetic":
            return self._scan_synthetic()
        if mode == "local":
            movies, status = self._scan_local()
            self._save_catalog_status(mode, status)
            return movies, status
        if mode == "ssh":
            self.ssh_client.reset()
            movies, status = self._scan_remote()
            self._save_catalog_status(mode, status)
            return movies, status
        return [], self.source_summary

    def local_path_for(self, movie: MovieEntry) -> Optional[str]:
        if movie.source == "synthetic":
            return None
        if movie.source == "local":
            return movie.path if os.path.isfile(movie.path) else None
        return None

    def movie_available(self, movie: MovieEntry) -> bool:
        """Verify a catalog title is present without starting a decoder.

        Local files are checked directly.  Read-only R510 catalog entries were
        verified by the catalog scan and must still have a safe remote path.
        Synthetic test footage is always logically available.
        """
        if movie is None:
            return False
        source = str(getattr(movie, "source", "") or "")
        if source == "synthetic":
            return True
        if source == "local":
            path = str(getattr(movie, "path", "") or "")
            return bool(path) and os.path.isfile(path) and os.path.getsize(path) > 0
        if source == "ssh":
            try:
                self.validate_remote_path(str(getattr(movie, "path", "") or ""))
                return True
            except ValueError:
                return False
        return False

    def cached_remote_path(self, movie: MovieEntry) -> str:
        safe_id = re.sub(r"[^A-Za-z0-9_.-]", "_", movie.movie_id)
        ext = movie.extension if movie.extension.lower() in MEDIA_EXTENSIONS else ".bin"
        return os.path.join(self.cache_dir, f"{safe_id}{ext}")

    def materialize(self, movie: MovieEntry) -> str:
        """Return a local readable path for a movie, fetching remote files read-only."""
        local = self.local_path_for(movie)
        if local is not None:
            return local
        if movie.source == "synthetic":
            raise ValueError("Synthetic movies are decoded in-process")
        if movie.source != "ssh":
            raise FileNotFoundError("Cinema movie file is not available")
        destination = self.cached_remote_path(movie)
        if os.path.isfile(destination) and os.path.getsize(destination) > 0:
            return destination
        self.ssh_client.reset()
        self.ssh_client.fetch_file(movie.path, destination)
        return destination

    def read_subtitle_bytes(self, movie: MovieEntry, path: str) -> bytes:
        if movie.source == "ssh":
            self.ssh_client.reset()
            return self.ssh_client.read_bytes(path, MAX_SIDECAR_BYTES)
        try:
            with open(path, "rb") as handle:
                return handle.read(MAX_SIDECAR_BYTES)
        except OSError as exc:
            raise RuntimeError(f"Subtitle file unavailable: {exc}") from exc

    def stop_active_transfers(self) -> None:
        self.ssh_client.stop()


# ---------------------------------------------------------------------------
# Deterministic wall-clock scheduler
# ---------------------------------------------------------------------------


class CinemaScheduler:
    """Deterministic per-channel wall-clock movie schedule.

    The schedule is a pure function of the sorted movie list and wall-clock
    time.  No decoder runs for off-screen channels; on tuning back, the
    channel asks this scheduler for the current movie and exact offset.
    """

    def __init__(self, epoch: float = CINEMA_EPOCH) -> None:
        self.epoch = float(epoch)

    @staticmethod
    def ordered(movies: Sequence[MovieEntry], channel_key: str = "cinema") -> List[MovieEntry]:
        meta = CINEMA_CHANNEL_META_BY_KEY.get(channel_key, {})
        wanted = str(meta.get("genres") or "all").strip().lower()
        filtered: List[MovieEntry] = []
        for movie in movies:
            if movie.media_kind in ("clip", "incomplete"):
                continue
            if wanted in ("", "all"):
                filtered.append(movie)
            elif wanted == "series":
                if movie.media_kind == "episode":
                    filtered.append(movie)
            elif wanted in tuple(str(g).lower() for g in movie.genres):
                filtered.append(movie)
        return sorted(filtered, key=lambda movie: (movie.title.lower(), movie.movie_id))

    def slot_seconds(self, movie: MovieEntry) -> float:
        return max(SYNTHETIC_MOVIE_MIN_DURATION, movie.effective_duration) + CINEMA_INTERMISSION_SECONDS

    def cycle_seconds(self, movies: Sequence[MovieEntry], channel_key: str = "cinema") -> float:
        return sum(self.slot_seconds(m) for m in self.ordered(movies, channel_key))

    def slot_at(
        self,
        now_ts: float,
        movies: Sequence[MovieEntry],
        channel_key: str = "cinema",
    ) -> Optional[MovieSlot]:
        ordered = self.ordered(movies, channel_key)
        if not ordered:
            return None
        durations = [self.slot_seconds(m) for m in ordered]
        cycle = sum(durations)
        elapsed = (float(now_ts) - self.epoch) % cycle
        for index, (movie, duration) in enumerate(zip(ordered, durations)):
            if elapsed < duration:
                start_ts = float(now_ts) - elapsed
                return MovieSlot(
                    movie=movie, start_ts=start_ts, end_ts=start_ts + duration,
                    offset=elapsed, index=index, cycle_seconds=cycle,
                )
            elapsed -= duration
        # Floating point guard: return the last movie at its final instant.
        movie, duration = ordered[-1], durations[-1]
        start_ts = float(now_ts)
        return MovieSlot(movie, start_ts, start_ts + duration, 0.0, len(ordered) - 1, cycle)

    def upcoming(
        self,
        now_ts: float,
        movies: Sequence[MovieEntry],
        count: int = 3,
        channel_key: str = "cinema",
    ) -> List[MovieSlot]:
        ordered = self.ordered(movies, channel_key)
        if not ordered:
            return []
        current = self.slot_at(now_ts, ordered, channel_key)
        if current is None:
            return []
        result: List[MovieSlot] = []
        durations = [self.slot_seconds(m) for m in ordered]
        cycle = sum(durations)
        cursor_ts = current.end_ts
        index = (current.index + 1) % len(ordered)
        for _ in range(max(0, int(count))):
            duration = durations[index]
            result.append(MovieSlot(ordered[index], cursor_ts, cursor_ts + duration, 0.0, index, cycle))
            cursor_ts += duration
            index = (index + 1) % len(ordered)
        return result


# ---------------------------------------------------------------------------
# Private local watch state
# ---------------------------------------------------------------------------


class CinemaState:
    """Private local watch history, resume positions, favorites and subtitles."""

    def __init__(self, state_dir: str, *, path: Optional[str] = None) -> None:
        self.state_dir = state_dir
        self.path = path or os.path.join(state_dir, "state.json")
        self.progress: Dict[str, Dict[str, Any]] = {}
        self.recent: List[str] = []
        self.favorites: List[str] = []
        self.subtitle_choice: Dict[str, str] = {}
        self.thumbs: Dict[str, int] = {}
        self.watchlist: List[str] = []
        self.followed: List[str] = []
        self._load()

    def _load(self) -> None:
        raw = _load_json(self.path)
        if not isinstance(raw, dict):
            return
        progress = raw.get("progress") if isinstance(raw.get("progress"), dict) else {}
        for key, value in progress.items():
            if isinstance(value, dict):
                try:
                    self.progress[str(key)] = {
                        "position": max(0.0, float(value.get("position") or 0.0)),
                        "duration": max(0.0, float(value.get("duration") or 0.0)),
                        "updated": float(value.get("updated") or 0.0),
                        "finished": bool(value.get("finished", False)),
                    }
                except (TypeError, ValueError):
                    continue
        self.recent = [str(x) for x in (raw.get("recent") or []) if isinstance(x, str)][:50]
        self.favorites = [str(x) for x in (raw.get("favorites") or []) if isinstance(x, str)][:100]
        choices = raw.get("subtitle_choice") if isinstance(raw.get("subtitle_choice"), dict) else {}
        self.subtitle_choice = {str(k): str(v) for k, v in choices.items()}
        thumbs = raw.get("thumbs") if isinstance(raw.get("thumbs"), dict) else {}
        for key, value in thumbs.items():
            try:
                rating = int(value)
            except (TypeError, ValueError):
                continue
            if rating in (-1, 1):
                self.thumbs[str(key)] = rating
        self.watchlist = [str(x) for x in (raw.get("watchlist") or []) if isinstance(x, str)][:200]
        self.followed = [str(x) for x in (raw.get("followed") or []) if isinstance(x, str)][:200]

    def save(self) -> bool:
        return _atomic_write_json(self.path, {
            "version": 1,
            "progress": self.progress,
            "recent": self.recent,
            "favorites": self.favorites,
            "subtitle_choice": self.subtitle_choice,
            "thumbs": self.thumbs,
            "watchlist": self.watchlist,
            "followed": self.followed,
        })

    def record_progress(
        self, movie_id: str, position: float, duration: float,
        finished: bool = False, *, recent: bool = True, save: bool = True,
    ) -> None:
        try:
            pos = max(0.0, float(position))
            dur = max(0.0, float(duration))
        except (TypeError, ValueError):
            return
        if dur > 0.0:
            pos = min(pos, dur)
        if finished and dur > 0.0:
            pos = dur
        self.progress[movie_id] = {
            "position": pos, "duration": dur, "updated": time.time(), "finished": bool(finished),
        }
        if recent:
            self.recent = [movie_id] + [item for item in self.recent if item != movie_id]
            self.recent = self.recent[:50]
        if save:
            self.save()

    def position(self, movie_id: str) -> float:
        item = self.progress.get(movie_id) or {}
        try:
            return max(0.0, float(item.get("position") or 0.0))
        except (TypeError, ValueError):
            return 0.0

    def entry(self, movie_id: str) -> Optional[Dict[str, Any]]:
        item = self.progress.get(movie_id)
        return dict(item) if isinstance(item, dict) else None

    def is_finished(self, movie_id: str) -> bool:
        item = self.progress.get(movie_id) or {}
        return bool(item.get("finished", False))

    def toggle_favorite(self, movie_id: str) -> bool:
        if movie_id in self.favorites:
            self.favorites = [item for item in self.favorites if item != movie_id]
            active = False
        else:
            self.favorites = [movie_id] + [item for item in self.favorites if item != movie_id]
            active = True
        self.save()
        return active

    def is_favorite(self, movie_id: str) -> bool:
        return movie_id in self.favorites

    def set_thumb(self, movie_id: str, value: int) -> int:
        """Store an explicit thumbs up (1), down (-1) or clear (0)."""
        try:
            rating = int(value)
        except (TypeError, ValueError):
            rating = 0
        if rating not in (-1, 1):
            self.thumbs.pop(movie_id, None)
            rating = 0
        else:
            self.thumbs[movie_id] = rating
        self.save()
        return rating

    def thumb(self, movie_id: str) -> int:
        return int(self.thumbs.get(movie_id) or 0)

    def toggle_watchlist(self, movie_id: str) -> bool:
        if movie_id in self.watchlist:
            self.watchlist = [item for item in self.watchlist if item != movie_id]
            active = False
        else:
            self.watchlist = [movie_id] + [item for item in self.watchlist if item != movie_id]
            active = True
        self.save()
        return active

    def is_watchlisted(self, movie_id: str) -> bool:
        return movie_id in self.watchlist

    def toggle_followed(self, movie_id: str) -> bool:
        if movie_id in self.followed:
            self.followed = [item for item in self.followed if item != movie_id]
            active = False
        else:
            self.followed = [movie_id] + [item for item in self.followed if item != movie_id]
            active = True
        self.save()
        return active

    def is_followed(self, movie_id: str) -> bool:
        return movie_id in self.followed

    def get_subtitle(self, movie_id: str) -> Optional[str]:
        return self.subtitle_choice.get(movie_id)

    def set_subtitle(self, movie_id: str, track_id: str, *, save: bool = True) -> None:
        self.subtitle_choice[movie_id] = str(track_id)
        if save:
            self.save()


# ---------------------------------------------------------------------------
# Subtitle extraction helper
# ---------------------------------------------------------------------------


def extract_embedded_subtitle(
    local_path: str,
    stream_index: int,
    *,
    ffmpeg: Optional[str] = None,
    register_proc: Optional[Callable[[subprocess.Popen[Any]], None]] = None,
    timeout: float = 30.0,
    remote_host: str = "",
    remote_ssh: str = "ssh",
) -> List[Cue]:
    """Extract one text subtitle stream with FFmpeg (local or read-only SSH)."""
    if remote_host:
        binary = ffmpeg or "ffmpeg"
        if not local_path:
            raise RuntimeError("Remote movie path is not available")
        cmd = build_remote_ffmpeg_command(remote_ssh, remote_host, [
            binary, "-hide_banner", "-nostdin", "-loglevel", "error",
            "-i", str(local_path), "-map", f"0:{int(stream_index)}",
            "-vn", "-an", "-f", "srt", "pipe:1",
        ])
    else:
        binary = ffmpeg if ffmpeg is not None else find_ffmpeg()
        if not binary:
            raise RuntimeError("FFmpeg is required for embedded subtitles")
        if not local_path or not os.path.isfile(local_path):
            raise RuntimeError("Movie file is not available locally")
        cmd = [
            binary, "-hide_banner", "-nostdin", "-loglevel", "error",
            "-i", local_path, "-map", f"0:{int(stream_index)}",
            "-vn", "-an", "-f", "srt", "pipe:1",
        ]
    proc = subprocess.Popen(
        cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    if register_proc is not None:
        register_proc(proc)
    try:
        out, _ = proc.communicate(timeout=max(2.0, float(timeout)))
    except subprocess.TimeoutExpired:
        SshCinemaClient._kill_proc(proc)
        raise RuntimeError("Embedded subtitle extraction timed out")
    finally:
        if register_proc is not None:
            # Channel removes/kills registered procs on close; poll is harmless.
            pass
    if proc.returncode != 0 or not out:
        raise RuntimeError("Embedded subtitle extraction failed")
    raw = out[:MAX_SIDECAR_BYTES].decode("utf-8", "replace")
    cues = parse_srt(raw, kind="movie")
    if not cues:
        cues = parse_captions(raw, kind="movie")
    return cues


# ---------------------------------------------------------------------------
# Cinema service
# ---------------------------------------------------------------------------


class CinemaService:
    """Shared cinema catalog, scheduler, state, SSH cache and subtitle loader."""

    def __init__(self, library: Optional[CinemaLibrary] = None, state: Optional[CinemaState] = None) -> None:
        self.library = library or CinemaLibrary()
        self.state = state or CinemaState(self.library.state_dir)
        self.scheduler = CinemaScheduler()
        self._movies: Optional[List[MovieEntry]] = None
        self._status = ""
        self._lock = threading.Lock()
        self._refresh_thread: Optional[threading.Thread] = None
        self.whisper_enabled = _env_truthy("CATFLIX_CINEMA_WHISPER")
        self.whisper_cmd = find_whisper_command()
        self._media_catalog: Optional[MediaCatalog] = None
        self._catalog_dirty = True
        self.genre_filter = ""
        self.metadata_service: Any = None
        self._virtual_store: Optional[VirtualTVStore] = None

    # -- catalog -------------------------------------------------------------
    @property
    def status(self) -> str:
        if self._status:
            return self._status
        return self.library.source_summary

    @property
    def source_summary(self) -> str:
        return self.library.source_summary

    def movies(self) -> List[MovieEntry]:
        with self._lock:
            if self._movies is None:
                movies, status = self.library.load_cached_catalog()
                self._movies = list(movies)
                self._status = status
                self._catalog_dirty = True
            return list(self._movies)

    def refresh_catalog(self) -> Tuple[List[MovieEntry], str]:
        movies, status = self.library.refresh()
        with self._lock:
            self._movies = list(movies)
            self._status = status
            self._catalog_dirty = True
        return movies, status

    # -- Milestone 4 private series/episode catalog ---------------------------
    @property
    def media_catalog(self) -> MediaCatalog:
        if self._media_catalog is None:
            self._media_catalog = MediaCatalog(state_dir=self.library.state_dir)
        return self._media_catalog

    def _catalog_mode(self) -> str:
        mode = self.library.mode
        return mode if mode in ("local", "ssh") else ""

    def _catalog_root(self) -> str:
        return str(self.library.local_dir or self.library.remote_root or "")

    def _sync_catalog(self, *, force: bool = False) -> None:
        mode = self._catalog_mode()
        if not mode:
            return
        if not force and not self._catalog_dirty:
            return
        try:
            self.media_catalog.sync_entries(
                self.movies(), root=self._catalog_root(), mode=mode,
                genres_for=lambda entry: entry.genres,
            )
            self._catalog_dirty = False
        except Exception:
            pass

    def catalog_movies(self) -> List[Any]:
        self._sync_catalog()
        mode = self._catalog_mode()
        return self.media_catalog.movies(mode) if mode else []

    def catalog_series(self) -> List[Any]:
        self._sync_catalog()
        mode = self._catalog_mode()
        return self.media_catalog.series_list(mode) if mode else []

    def catalog_seasons(self, series: str) -> List[Any]:
        self._sync_catalog()
        mode = self._catalog_mode()
        return self.media_catalog.seasons(series, mode) if mode else []

    def catalog_episodes(self, series: str, season: Optional[int] = None) -> List[Any]:
        self._sync_catalog()
        mode = self._catalog_mode()
        return self.media_catalog.episodes(series, season, mode) if mode else []

    def catalog_recently_added(self, limit: int = 50) -> List[Any]:
        self._sync_catalog()
        mode = self._catalog_mode()
        return self.media_catalog.recently_added(limit, mode) if mode else []

    def catalog_duplicates(self) -> List[Any]:
        self._sync_catalog()
        mode = self._catalog_mode()
        return self.media_catalog.duplicates(mode) if mode else []

    def catalog_issues(self) -> Dict[str, List[Any]]:
        self._sync_catalog()
        mode = self._catalog_mode()
        if not mode:
            return {"missing": [], "incomplete": []}
        return self.media_catalog.missing_or_incomplete(mode)

    def available_genres(self) -> List[str]:
        genres: set[str] = set()
        for movie in self.movies():
            genres.update(str(g).strip() for g in movie.genres if str(g).strip())
        self._sync_catalog()
        mode = self._catalog_mode()
        if mode:
            try:
                genres.update(self.media_catalog.genres(mode))
            except Exception:
                pass
        return sorted(genres, key=str.lower)

    def set_movie_genres(self, movie: MovieEntry, genres: Sequence[str]) -> None:
        """Store verified metadata genres in both private catalog databases."""
        clean = normalize_genres(genres)
        if not clean:
            return
        with self._lock:
            if self._movies:
                self._movies = [
                    dataclasses.replace(item, genres=clean)
                    if item.movie_id == movie.movie_id else item
                    for item in self._movies
                ]
        if self._catalog_mode():
            self._sync_catalog()
            try:
                self.media_catalog.update_genres(movie.movie_id, clean, self._catalog_mode())
            except Exception:
                pass
        try:
            conn = self.library._connect_db()
            conn.execute(
                "UPDATE media SET genres = ?, updated = ? WHERE movie_id = ? AND mode = ?",
                (json.dumps(list(clean)), time.time(), movie.movie_id, str(movie.source or "")),
            )
            conn.commit()
        except Exception:
            pass
        self._catalog_dirty = True

    def set_genre_filter(self, genre: str) -> str:
        value = str(genre or "").strip()
        genres = self.available_genres()
        if value and value not in genres:
            match = next((item for item in genres if item.lower() == value.lower()), "")
            value = match
        self.genre_filter = value
        return value

    def next_episode(self, movie: MovieEntry) -> Optional[MovieEntry]:
        """Return the next episode in season/episode order for autoplay."""
        if movie is None or movie.media_kind != "episode" or not movie.series:
            return None
        current_key = (int(movie.season or 0), int(movie.episode or 0))
        episodes = [
            item for item in self.movies()
            if item.media_kind == "episode" and item.series.lower() == movie.series.lower()
            and item.movie_id != movie.movie_id
        ]
        episodes.sort(key=lambda m: (int(m.season or 0), int(m.episode or 0), m.title.lower(), m.movie_id))
        for item in episodes:
            if (int(item.season or 0), int(item.episode or 0)) > current_key:
                return item
        return None

    autoplay_next_episode = next_episode

    def refresh_catalog_async(self) -> bool:
        with self._lock:
            thread = self._refresh_thread
            if thread is not None and thread.is_alive():
                return False
            worker = threading.Thread(target=self._background_refresh, name="catflix-cinema-catalog", daemon=True)
            self._refresh_thread = worker
            worker.start()
            return True

    def _background_refresh(self) -> None:
        try:
            self.refresh_catalog()
        except Exception as exc:
            with self._lock:
                self._status = f"CINEMA CATALOG ERROR: {len(str(exc)) and type(exc).__name__}"

    def can_refresh_local(self) -> bool:
        return self.library.mode == "local"

    def find_movie(self, movie_id: str) -> Optional[MovieEntry]:
        for movie in self.movies():
            if movie.movie_id == movie_id:
                return movie
        return None

    # -- Virtual Linear TV ---------------------------------------------------
    @property
    def virtual_store(self) -> VirtualTVStore:
        if self._virtual_store is None:
            self._virtual_store = VirtualTVStore(self.library.state_dir)
        return self._virtual_store

    def _virtual_specs(self) -> List[Dict[str, str]]:
        return [
            CINEMA_CHANNEL_META_BY_KEY[key]
            for key in VIRTUAL_ACTIVE_KEYS
            if key in CINEMA_CHANNEL_META_BY_KEY
        ]

    def is_movie_available(self, movie: MovieEntry) -> bool:
        try:
            return bool(self.library.movie_available(movie))
        except Exception:
            return False

    def virtual_channel_status(self, channel_key: str, now_ts: Optional[float] = None) -> str:
        ts = time.time() if now_ts is None else float(now_ts)
        key = str(channel_key or "")
        if key not in VIRTUAL_ACTIVE_KEYS:
            return self.status
        return self.virtual_store.status(
            key, self.movies(), self._virtual_specs(), ts, self.is_movie_available,
        )

    def virtual_channel_available(self, channel_key: str, now_ts: Optional[float] = None) -> bool:
        ts = time.time() if now_ts is None else float(now_ts)
        key = str(channel_key or "")
        if key not in VIRTUAL_ACTIVE_KEYS:
            return False
        return self.virtual_store.channel_available(
            key, self.movies(), self._virtual_specs(), ts, self.is_movie_available,
        )

    def slot_at(self, now_ts: float, channel_key: str = "cinema") -> Optional[MovieSlot]:
        if channel_key in VIRTUAL_ACTIVE_KEYS:
            return self.virtual_store.slot_at(
                channel_key, self.movies(), self._virtual_specs(), float(now_ts), self.is_movie_available,
            )
        return self.scheduler.slot_at(now_ts, self.movies(), channel_key)

    def upcoming(self, now_ts: float, count: int = 3, channel_key: str = "cinema") -> List[MovieSlot]:
        if channel_key in VIRTUAL_ACTIVE_KEYS:
            return self.virtual_store.upcoming(
                channel_key, self.movies(), self._virtual_specs(), float(now_ts), count, self.is_movie_available,
            )
        return self.scheduler.upcoming(now_ts, self.movies(), count, channel_key)

    # -- browser lists -------------------------------------------------------
    def resume_movies(self) -> List[MovieEntry]:
        result: List[MovieEntry] = []
        for movie in self.movies():
            entry = self.state.entry(movie.movie_id)
            if not entry or entry.get("finished"):
                continue
            position = float(entry.get("position") or 0.0)
            duration = float(entry.get("duration") or 0.0)
            if position >= 5.0 and (duration <= 0.0 or position < duration - 5.0):
                result.append(movie)
        result.sort(key=lambda m: float((self.state.entry(m.movie_id) or {}).get("updated") or 0.0), reverse=True)
        return result

    def recent_movies(self) -> List[MovieEntry]:
        by_id = {movie.movie_id: movie for movie in self.movies()}
        return [by_id[movie_id] for movie_id in self.state.recent if movie_id in by_id]

    def favorite_movies(self) -> List[MovieEntry]:
        by_id = {movie.movie_id: movie for movie in self.movies()}
        return [by_id[movie_id] for movie_id in self.state.favorites if movie_id in by_id]

    def search_movies(self, query: str) -> List[MovieEntry]:
        needle = " ".join(str(query or "").lower().split())
        if not needle:
            return []
        return [
            movie for movie in self.movies()
            if needle in movie.title.lower() or (movie.series and needle in movie.series.lower())
        ]

    def section_movies(self, section: str, query: str = "") -> List[MovieEntry]:
        section = str(section or "all").lower()
        if section == "resume":
            return self.resume_movies()
        if section == "recent":
            return self.recent_movies()
        if section == "favorites":
            return self.favorite_movies()
        if section == "search":
            return self.search_movies(query)
        if section == "added":
            return sorted(
                self.movies(),
                key=lambda m: (-float(m.mtime or 0.0), m.title.lower(), m.movie_id),
            )
        if section == "series":
            episodes = [m for m in self.movies() if m.media_kind == "episode" and m.series]
            return sorted(
                episodes,
                key=lambda m: (m.series.lower(), int(m.season or 0), int(m.episode or 0), m.title.lower(), m.movie_id),
            )
        if section == "genres":
            needle = self.genre_filter.strip().lower()
            if not needle:
                return []
            catalog_ids: set[str] = set()
            if self._catalog_mode():
                self._sync_catalog()
                try:
                    catalog_ids = {
                        item.movie_id for item in self.media_catalog.by_genre(needle, self._catalog_mode())
                    }
                except Exception:
                    catalog_ids = set()
            return sorted(
                [
                    m for m in self.movies()
                    if m.movie_id in catalog_ids
                    or any(str(g).lower() == needle for g in m.genres)
                ],
                key=lambda m: (m.series.lower(), m.season, m.episode, m.title.lower(), m.movie_id),
            )
        return sorted(
            self.movies(),
            key=lambda m: (m.series.lower(), m.season, m.episode, m.title.lower(), m.movie_id),
        )

    # -- playback resolution -------------------------------------------------
    def materialize_movie(self, movie: MovieEntry) -> Optional[str]:
        if movie.source == "synthetic":
            return None
        return self.library.materialize(movie)

    def stop_active_transfers(self) -> None:
        self.library.stop_active_transfers()

    def record_progress(
        self, movie: MovieEntry, position: float, finished: bool = False, *, persist: bool = True,
    ) -> None:
        self.state.record_progress(
            movie.movie_id, position, movie.effective_duration, finished=finished, save=persist,
        )
        if self._catalog_mode():
            try:
                self.media_catalog.record_progress(
                    movie.movie_id, position, movie.effective_duration, finished=finished,
                )
            except Exception:
                pass

    def toggle_favorite(self, movie: MovieEntry) -> bool:
        active = self.state.toggle_favorite(movie.movie_id)
        if self._catalog_mode():
            try:
                self.media_catalog.toggle_favorite(movie.movie_id, active=active)
            except Exception:
                pass
        return active

    def toggle_watchlist(self, movie: MovieEntry) -> bool:
        active = self.state.toggle_watchlist(movie.movie_id)
        if self._catalog_mode():
            try:
                self.media_catalog.toggle_favorite(movie.movie_id, active=active)
            except Exception:
                pass
        return active

    def set_thumb(self, movie: MovieEntry, value: int) -> int:
        return self.state.set_thumb(movie.movie_id, value)

    def toggle_followed(self, movie: MovieEntry) -> bool:
        return self.state.toggle_followed(movie.movie_id)

    def progress_fraction(self, movie: MovieEntry) -> float:
        entry = self.state.entry(movie.movie_id)
        if not entry:
            return 0.0
        duration = float(entry.get("duration") or movie.effective_duration)
        if duration <= 0.0:
            return 0.0
        return max(0.0, min(1.0, float(entry.get("position") or 0.0) / duration))

    # -- optional one-movie local Whisper transcription ----------------------
    def whisper_transcript_path(self, movie: MovieEntry) -> str:
        safe_id = re.sub(r"[^A-Za-z0-9_.-]", "_", movie.movie_id)
        return os.path.join(self.library.state_dir, "transcripts", f"{safe_id}.whisper.srt")

    def whisper_cached_track(self, movie: MovieEntry) -> Optional[SubtitleTrack]:
        path = self.whisper_transcript_path(movie)
        if not os.path.isfile(path) or os.path.getsize(path) <= 0:
            return None
        return SubtitleTrack(
            id="whisper:0", kind="whisper",
            label="AI CAPTIONS (WHISPER) - AUTOMATED TRANSCRIPTION",
            path=path, language="en", format="whisper",
        )

    def whisper_supported(self) -> bool:
        """Local Whisper plus audio extraction (local FFmpeg or R510 FFmpeg)."""
        command = self.whisper_cmd or find_whisper_command()
        return bool(command) and (bool(self.library.ffmpeg) or self.library.prefer_remote_decode)

    def transcribe_movie(
        self,
        movie: MovieEntry,
        *,
        register_proc: Optional[Callable[[subprocess.Popen[Any]], None]] = None,
        extract_timeout: float = 3600.0,
        whisper_timeout: float = 7200.0,
    ) -> str:
        """Transcribe one explicitly selected movie locally and cache it separately.

        Off by default (``CATFLIX_CINEMA_WHISPER=1``) and never runs for the
        whole library.  Generated SRT cues are timestamped, cached under private
        state, and clearly labelled as automated Whisper transcription.  No
        dialogue is invented: an empty transcript is an error.
        """
        if movie.source == "synthetic":
            raise RuntimeError("Synthetic test movie has no spoken audio")
        cached_path = self.whisper_transcript_path(movie)
        if os.path.isfile(cached_path) and os.path.getsize(cached_path) > 0:
            return cached_path
        whisper_cmd = self.whisper_cmd or find_whisper_command()
        if not whisper_cmd:
            raise RuntimeError("Local Whisper command not found")
        tmpdir = tempfile.mkdtemp(prefix="catflix-cinema-whisper-")
        wav_path = os.path.join(tmpdir, "audio.wav")
        try:
            remote_audio = movie.source == "ssh" and self.library.prefer_remote_decode
            if remote_audio:
                ssh_client = self.library.ssh_client
                ssh_client.reset()
                clean_path = self.library.validate_remote_path(movie.path)
                extract_cmd = build_remote_ffmpeg_command(
                    ssh_client.ssh_bin, ssh_client.host,
                    [self.library.remote_ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "error",
                     "-i", clean_path, "-vn", "-ac", "1", "-ar", "16000", "-f", "wav", "pipe:1"],
                )
            else:
                local_path = self.library.local_path_for(movie)
                if local_path is None:
                    local_path = self.library.materialize(movie)
                ffmpeg = self.library.ffmpeg or find_ffmpeg()
                if not ffmpeg:
                    raise RuntimeError("FFmpeg is required for Whisper audio extraction")
                extract_cmd = [
                    ffmpeg, "-hide_banner", "-nostdin", "-loglevel", "error",
                    "-i", local_path, "-vn", "-ac", "1", "-ar", "16000", "-f", "wav", wav_path,
                ]
            with open(wav_path, "wb") as out_handle:
                proc = subprocess.Popen(
                    extract_cmd, stdin=subprocess.DEVNULL,
                    stdout=out_handle if remote_audio else subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL, start_new_session=True,
                )
                if register_proc is not None:
                    register_proc(proc)
                try:
                    proc.wait(timeout=max(5.0, float(extract_timeout)))
                except subprocess.TimeoutExpired:
                    SshCinemaClient._kill_proc(proc)
                    raise RuntimeError("Whisper audio extraction timed out")
            if proc.returncode != 0 or not os.path.isfile(wav_path) or os.path.getsize(wav_path) <= 0:
                raise RuntimeError("Whisper audio extraction failed")
            override_args = (os.environ.get("CATFLIX_WHISPER_ARGS") or "").strip()
            if override_args:
                args = shlex.split(override_args)
            else:
                args = [wav_path, "--output_format", "srt", "--output_dir", tmpdir]
            whisper_proc = subprocess.Popen(
                list(whisper_cmd) + args, stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
            )
            if register_proc is not None:
                register_proc(whisper_proc)
            try:
                whisper_proc.wait(timeout=max(30.0, float(whisper_timeout)))
            except subprocess.TimeoutExpired:
                SshCinemaClient._kill_proc(whisper_proc)
                raise RuntimeError("Local Whisper transcription timed out")
            if whisper_proc.returncode != 0:
                raise RuntimeError("Local Whisper transcription failed")
            srt_files = sorted(
                name for name in os.listdir(tmpdir) if name.lower().endswith(".srt")
            )
            if not srt_files:
                raise RuntimeError("Local Whisper produced no SRT captions")
            try:
                with open(os.path.join(tmpdir, srt_files[0]), "r", encoding="utf-8", errors="replace") as handle:
                    raw = handle.read()
            except OSError as exc:
                raise RuntimeError("Local Whisper transcript unreadable") from exc
            if not parse_srt(raw, kind="whisper"):
                raise RuntimeError("Local Whisper produced no timestamped dialogue")
            if not _atomic_write_text(cached_path, raw):
                raise RuntimeError("Whisper transcript cache write failed")
            return cached_path
        finally:
            shutil.rmtree(tmpdir, ignore_errors=True)

    # -- subtitle selection and loading -------------------------------------
    def subtitle_tracks(self, movie: MovieEntry) -> List[SubtitleTrack]:
        tracks = list(movie.subtitle_tracks)
        whisper = self.whisper_cached_track(movie)
        if whisper is not None and not any(track.id == whisper.id for track in tracks):
            tracks.append(whisper)
        return tracks

    def subtitle_order(self, movie: MovieEntry) -> List[str]:
        return ["off"] + [track.id for track in self.subtitle_tracks(movie)]

    def subtitle_selection(self, movie: MovieEntry) -> str:
        saved = self.state.get_subtitle(movie.movie_id)
        order = self.subtitle_order(movie)
        if saved in order:
            return str(saved)
        return order[1] if len(order) > 1 else "off"

    def subtitle_track(self, movie: MovieEntry, track_id: Optional[str] = None) -> Optional[SubtitleTrack]:
        selected = self.subtitle_selection(movie) if track_id is None else str(track_id)
        for track in self.subtitle_tracks(movie):
            if track.id == selected:
                return track
        return None

    def subtitle_label(self, movie: MovieEntry, track_id: Optional[str] = None) -> str:
        selected = self.subtitle_selection(movie) if track_id is None else str(track_id)
        if selected == "off":
            return "OFF" if self.subtitle_tracks(movie) else "UNAVAILABLE"
        track = self.subtitle_track(movie, selected)
        return track.label if track is not None else "UNAVAILABLE"

    def cycle_subtitle(self, movie: MovieEntry, *, save: bool = True) -> str:
        order = self.subtitle_order(movie)
        current = self.subtitle_selection(movie)
        try:
            index = order.index(current)
        except ValueError:
            index = 0
        chosen = order[(index + 1) % len(order)]
        self.state.set_subtitle(movie.movie_id, chosen, save=save)
        return chosen

    def load_subtitle_cues(
        self,
        movie: MovieEntry,
        track_id: str,
        *,
        local_path: Optional[str] = None,
        register_proc: Optional[Callable[[subprocess.Popen[Any]], None]] = None,
    ) -> List[Cue]:
        """Load movie subtitle cues.  Returns [] when subtitles are off."""
        if not track_id or track_id == "off":
            return []
        track = self.subtitle_track(movie, track_id)
        if track is None:
            return []
        if track.kind == "synthetic" or movie.source == "synthetic":
            return synthetic_movie_cues(movie)
        if track.kind == "whisper":
            transcript_path = track.path or self.whisper_transcript_path(movie)
            try:
                with open(transcript_path, "r", encoding="utf-8", errors="replace") as handle:
                    raw = handle.read(MAX_SIDECAR_BYTES)
            except OSError as exc:
                raise RuntimeError(f"Whisper transcript unavailable: {exc}") from exc
            return parse_srt(raw, kind="whisper")
        if track.kind == "sidecar":
            raw_bytes = self.library.read_subtitle_bytes(movie, track.path or movie.path)
            raw = raw_bytes.decode("utf-8-sig", "replace")
            return parse_captions(raw, kind="movie")
        if track.kind == "embedded":
            if movie.source == "ssh" and local_path is None and self.library.prefer_remote_decode:
                # Prefer extracting the subtitle on the R510 over SSH; no full
                # movie transfer is needed.
                try:
                    raw_bytes = self.library.ssh_client.extract_subtitle(
                        movie.path, track.stream_index, ffmpeg=self.library.remote_ffmpeg,
                    )
                except Exception as exc:
                    raise RuntimeError(f"Remote embedded subtitle extraction failed: {exc}") from exc
                raw = raw_bytes.decode("utf-8", "replace")
                cues = parse_srt(raw, kind="movie")
                if not cues:
                    cues = parse_captions(raw, kind="movie")
                return cues
            if local_path is None:
                local_path = self.materialize_movie(movie)
            if local_path is None:
                raise RuntimeError("Embedded subtitle needs a local movie file")
            return extract_embedded_subtitle(
                local_path, track.stream_index, ffmpeg=self.library.ffmpeg, register_proc=register_proc,
            )
        return []


# ---------------------------------------------------------------------------
# Guide schedule provider
# ---------------------------------------------------------------------------


def _clock(ts: float) -> str:
    return time.strftime("%I:%M %p", time.localtime(float(ts))).lstrip("0")


def _duration_minutes(seconds: float) -> int:
    try:
        return max(1, int(round(float(seconds) / 60.0)))
    except (TypeError, ValueError):
        return 30


class CinemaScheduleProvider:
    """Provide actual wall-clock movie listings for active cinema channels."""

    def __init__(self, service: CinemaService) -> None:
        self.service = service

    @staticmethod
    def _program_from_slot(key: str, slot: Any, upcoming: Sequence[Any], *, linear: bool) -> Any:
        from schedule import Program

        movie = slot.movie
        clean_movie_title = _clean_title(str(getattr(movie, "title", "") or "")) or "Untitled"
        next_text = ""
        if upcoming:
            nxt = upcoming[0]
            next_title = _clean_title(str(getattr(nxt.movie, "title", "") or "")) or "Untitled"
            next_text = f" Upcoming: {next_title} at {_clock(nxt.start_ts)}."
        prefix = "Program" if linear else "Movie"
        kind_text = ""
        if getattr(movie, "media_kind", "") == "episode" and getattr(movie, "series", ""):
            clean_series = _clean_title(str(getattr(movie, "series", "") or "")) or "Series"
            kind_text = (
                f" Series: {clean_series} S{int(movie.season or 0):02d}"
                f"E{int(movie.episode or 0):02d}."
            )
        genres = [
            str(item) for item in (getattr(movie, "genres", ()) or ())
            if str(item).strip().lower() not in ("cinema", "movie", "series")
        ]
        genre_text = f" Verified genres: {', '.join(genres[:4])}." if linear and genres else ""
        description = (
            f"{prefix}: {clean_movie_title}.{kind_text} Airing {_clock(slot.start_ts)} - {_clock(slot.feature_end_ts)} "
            f"({_duration_minutes(slot.feature_end_ts - slot.start_ts)} min).{genre_text} "
            "A 30-second original station ident, upcoming-program introduction and intermission follow."
            f"{next_text}"
        )
        return Program(
            channel_key=key,
            title=clean_movie_title,
            description=description,
            duration_minutes=_duration_minutes(slot.end_ts - slot.start_ts),
            actual=True,
            status=f"{_clock(slot.start_ts)}-{_clock(slot.feature_end_ts)}",
            source="virtual-schedule" if linear else "cinema-schedule",
            start_ts=float(slot.start_ts),
            end_ts=float(slot.feature_end_ts),
        )

    def programs_for(
        self,
        items: Sequence[Mapping[str, Any]],
        slot_starts: Sequence[float],
        now_ts: float,
    ) -> Dict[str, List[Any]]:
        from schedule import Program

        result: Dict[str, List[Any]] = {}
        movies = self.service.movies()
        for item in items:
            key = str(item.get("key") or "")
            if key not in CINEMA_ACTIVE_KEYS:
                continue
            if key in VIRTUAL_ACTIVE_KEYS:
                programs: List[Any] = []
                for slot_ts in slot_starts:
                    ts = float(slot_ts) + 1.0
                    slot = self.service.slot_at(ts, key)
                    if slot is None:
                        reason = self.service.virtual_channel_status(key, ts)
                        programs.append(Program(
                            channel_key=key,
                            title="PROGRAM UNAVAILABLE - NOTHING SCHEDULED",
                            description=reason,
                            duration_minutes=30,
                            actual=False,
                            status="UNAVAILABLE",
                            source="virtual-unavailable",
                        ))
                        continue
                    upcoming = self.service.upcoming(ts, 2, key)
                    programs.append(self._program_from_slot(key, slot, upcoming, linear=True))
                result[key] = programs
                continue
            ordered = self.service.scheduler.ordered(movies, key)
            if not ordered:
                message = "CINEMA LIBRARY NOT CONFIGURED"
                reason = self.service.source_summary
                result[key] = [
                    Program(
                        channel_key=key,
                        title=message,
                        description=f"Authorized local movie library unavailable: {reason}. Set CATFLIX_CINEMA_REMOTE_ROOT (R510 read-only) or CATFLIX_CINEMA_LOCAL_DIR, then refresh CH 38.",
                        duration_minutes=30,
                        actual=False,
                        status="NO LIBRARY",
                        source="cinema-empty",
                    )
                    for _slot in slot_starts
                ]
                continue
            programs = []
            for slot_ts in slot_starts:
                slot = self.service.scheduler.slot_at(float(slot_ts) + 1.0, ordered, key)
                if slot is None:
                    continue
                upcoming = self.service.scheduler.upcoming(float(slot_ts) + 1.0, ordered, 2, key)
                programs.append(self._program_from_slot(key, slot, upcoming, linear=False))
            result[key] = programs
        return result


class CombinedScheduleProvider:
    """Merge a user schedule provider with the local cinema schedule."""

    def __init__(self, primary: Any = None, cinema: Optional[CinemaScheduleProvider] = None) -> None:
        self.primary = primary
        self.cinema = cinema

    def programs_for(
        self,
        items: Sequence[Mapping[str, Any]],
        slot_starts: Sequence[float],
        now_ts: float,
    ) -> Dict[str, List[Any]]:
        merged: Dict[str, List[Any]] = {}
        if self.primary is not None and self.primary is not self:
            builder = getattr(self.primary, "programs_for", None)
            if callable(builder):
                try:
                    raw = builder(items, slot_starts, now_ts)
                    if isinstance(raw, Mapping):
                        merged.update({str(k): list(v) for k, v in raw.items() if isinstance(v, (list, tuple))})
                except Exception:
                    pass
        if self.cinema is not None:
            try:
                extra = self.cinema.programs_for(items, slot_starts, now_ts)
            except Exception:
                extra = {}
            for key, value in extra.items():
                if key not in merged:
                    merged[key] = value
        return merged

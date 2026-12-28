"""Milestone 4: private incremental personal media catalog.

The catalog indexes the owner's authorized movie and television library in a
private SQLite database.  It is designed for the real R510 layout observed by
the owner: movies live outside series folders, and television shows are
grouped in ``Show/Season NN`` folders.  Parsing is derived from paths and
filenames, never from the assumption that every video file is one movie.

Safety properties:

* Read-only scanning.  Original media is never renamed, moved or deleted.
* Backup/migration folders and partial downloads are skipped or flagged.
* New or changed files are probed with bounded concurrency and low-priority
  FFprobe commands; unchanged files reuse cached rows.
* The database keeps watch state, paths and metadata private (0700 directory,
  0600 database file) and paths are omitted from the object repr.
"""

from __future__ import annotations

import concurrent.futures
import dataclasses
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

MEDIA_EXTENSIONS: Tuple[str, ...] = (".mp4", ".mkv", ".avi", ".mov", ".webm", ".m4v", ".ts")
SUBTITLE_EXTENSIONS: Tuple[str, ...] = (".srt", ".vtt", ".ass", ".ssa")
INCOMPLETE_SUFFIXES: Tuple[str, ...] = (
    ".part", ".tmp", ".crdownload", ".download", ".partial", ".incomplete", ".!qb", ".bak",
)
BACKUP_DIR_RE = re.compile(
    r"(?i)^(?:backup|backups|migration|migrations|migrated|old[_-]?backup|backup[_-]?old|"
    r"recycle|trash|lost\+found|@eadir|__macosx|system volume information|\$recycle\.bin)$"
)
BACKUP_FILE_RE = re.compile(
    r"(?i)(?:(?:^|[._\-\s])(?:backup|migration|migrated|old[_-]?backup|backup[_-]?old)(?:$|[._\-\s])|"
    r"[._-](?:old|bak|backup)(?:\.[A-Za-z0-9]+)?$)"
)
SEASON_DIR_RE = re.compile(r"(?i)^(?:season|series|s)[ ._-]*(\d{1,3})$")
EPISODE_PATTERNS: Tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)^(?P<series>.+?)[\s._-]*s(?P<s>\d{1,2})[ ._-]*e(?P<e>\d{1,3})\b[ ._-]*(?P<rest>.*)$"),
    re.compile(r"(?i)^(?P<series>.+?)[\s._-]*(?P<s>\d{1,2})x(?P<e>\d{1,3})\b[ ._-]*(?P<rest>.*)$"),
    re.compile(r"(?i)^(?P<series>.+?)[\s._-]*season[ ._-]*(?P<s>\d{1,2})[ ._-]*episode[ ._-]*(?P<e>\d{1,3})\b[ ._-]*(?P<rest>.*)$"),
)
BARE_EPISODE_RE = re.compile(r"(?i)^(?:e(?:p(?:isode)?)?[ ._-]*)?(?P<e>\d{1,3})(?:[ ._-]+(?P<rest>.*))?$")
YEAR_RE = re.compile(r"(?:^|[\s._\-\(\[])((?:19|20)\d{2})(?:$|[\s._\-\)\]])")
QUALITY_RE = re.compile(
    r"(?i)\b(?:480p|576p|720p|1080p|2160p|4k|uhd|hdr|bluray|blu-ray|brrip|bdrip|webrip|web-dl|"
    r"webdl|hdtv|dvdrip|x264|x265|h264|h265|hevc|avc|aac|ac3|dts|dubbed|subbed|remux|proper|repack)\b"
)
CLIP_RE = re.compile(r"(?i)\b(trailer|sample|clip|teaser|promo|featurette|behind the scenes)\b")
CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def clean_text(value: Any, limit: int = 160) -> str:
    text = CONTROL_RE.sub("", str(value or ""))
    return " ".join(text.replace("\r", " ").replace("\n", " ").split())[:limit]


def natural_key(value: str) -> Tuple[Any, ...]:
    return tuple(int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", str(value or "")))


def movie_id_for(source: str, path: str) -> str:
    digest = hashlib.sha1(f"{source}:{path}".encode("utf-8", "replace")).hexdigest()[:12]
    return f"mv-{digest}"


def is_ignored_part(name: str, *, is_dir: bool) -> bool:
    """Return True for hidden, backup, migration and system metadata entries."""
    text = str(name or "").strip()
    if not text or text.startswith("."):
        return True
    if is_dir and BACKUP_DIR_RE.match(text):
        return True
    if BACKUP_FILE_RE.search(text):
        return True
    return False


def is_media_name(name: str) -> bool:
    lower = str(name or "").lower()
    if lower.endswith(INCOMPLETE_SUFFIXES):
        return False
    return os.path.splitext(lower)[1] in MEDIA_EXTENSIONS


def is_partial_media_name(name: str) -> bool:
    lower = str(name or "").lower()
    for suffix in INCOMPLETE_SUFFIXES:
        if lower.endswith(suffix):
            base = name[: -len(suffix)]
            return os.path.splitext(base.lower())[1] in MEDIA_EXTENSIONS
    return False


def is_subtitle_name(name: str) -> bool:
    return os.path.splitext(str(name or "").lower())[1] in SUBTITLE_EXTENSIONS


def strip_extension(name: str) -> str:
    lower = str(name or "").lower()
    for suffix in INCOMPLETE_SUFFIXES:
        if lower.endswith(suffix):
            name = name[: -len(suffix)]
            lower = name.lower()
    return os.path.splitext(name)[0]


def parse_movie_filename(filename: str) -> Tuple[str, int]:
    """Return (clean title, year) without guessing provider metadata."""
    stem = strip_extension(Path(str(filename)).name)
    text = " ".join(re.sub(r"[._]+", " ", stem).split())
    year = 0
    match = YEAR_RE.search(text)
    if match:
        year = int(match.group(1))
        before = text[: match.start()].strip(" -_([")
        after = text[match.end():].strip(" -_)]")
        title_part = before if before else after
        if not before and after:
            title_part = QUALITY_RE.sub(" ", after)
    else:
        title_part = QUALITY_RE.sub(" ", text)
    title = " ".join(title_part.replace("(", " ").replace(")", " ").split()).strip(" -_")
    if not title:
        title = "Untitled Movie"
    return clean_text(title.title() if title == title.lower() else title, 120), year


def parse_episode_filename(filename: str) -> Tuple[str, int, int, str]:
    """Return (series, season, episode, episode title) from a filename."""
    stem = strip_extension(Path(str(filename)).name)
    text = " ".join(re.sub(r"[._]+", " ", stem).split())
    for pattern in EPISODE_PATTERNS:
        match = pattern.match(text)
        if match:
            series = clean_text(match.group("series").title() if match.group("series").islower() else match.group("series"))
            season = max(1, int(match.group("s")))
            episode = max(1, int(match.group("e")))
            rest = clean_text(match.group("rest") or "")
            rest = " ".join(rest.replace("-", " ").split())
            return series, season, episode, rest
    return "", 0, 0, ""


def parse_media_path(relative_path: str, *, duration: float = 0.0, size: int = 0, metadata_known: bool = False) -> Dict[str, Any]:
    """Derive catalog fields from a path relative to the library root.

    Movies are files outside season folders without episode markers.  TV show
    folders contain ``Season N``/``S<N>``/``Series N`` subfolders; episode
    numbers come from the filename, with a bare-number fallback inside a
    season folder.  Incomplete downloads are flagged, not indexed as movies.
    """
    rel = str(relative_path or "").replace("\\", "/").strip("/")
    parts = [part for part in rel.split("/") if part]
    filename = parts[-1] if parts else ""
    dirs = parts[:-1]
    lower = filename.lower()
    size_i = max(0, int(size or 0))
    if size_i <= 0 or lower.endswith(INCOMPLETE_SUFFIXES) or lower.startswith("._"):
        return {
            "kind": "incomplete", "title": "", "series": "", "season": 0, "episode": 0,
            "episode_title": "", "year": 0, "status": "incomplete", "sort_key": natural_key(filename),
        }

    season_dir = 0
    season_index = -1
    for idx, part in enumerate(dirs):
        match = SEASON_DIR_RE.match(part.strip())
        if match:
            season_dir = max(1, int(match.group(1)))
            season_index = idx
    series_folder = ""
    series_year = 0
    if season_index > 0:
        series_folder = dirs[season_index - 1]
        series_year = parse_movie_filename(series_folder)[1]
        series_folder = parse_movie_filename(series_folder)[0]

    parsed_series, parsed_season, parsed_episode, rest = parse_episode_filename(filename)
    if not parsed_series and season_dir:
        stem = strip_extension(Path(filename).name)
        text = " ".join(re.sub(r"[._]+", " ", stem).split())
        bare = BARE_EPISODE_RE.match(text)
        if bare:
            parsed_season = season_dir
            parsed_episode = max(1, int(bare.group("e")))
            rest = clean_text(bare.group("rest") or "")

    if season_dir and parsed_episode:
        series = series_folder or parsed_series or "Series"
        season = season_dir
        episode = parsed_episode
        episode_title = rest
        title = clean_text(f"{series} S{season:02d}E{episode:02d}" + (f" {episode_title}" if episode_title else ""))
        return {
            "kind": "episode", "title": title, "series": series, "season": season,
            "episode": episode, "episode_title": episode_title, "year": series_year,
            "status": "present", "sort_key": (series.lower(), season, episode, natural_key(filename)),
        }
    if parsed_series and parsed_season and parsed_episode:
        series = parsed_series
        season = parsed_season
        episode = parsed_episode
        title = clean_text(f"{series} S{season:02d}E{episode:02d}" + (f" {rest}" if rest else ""))
        return {
            "kind": "episode", "title": title, "series": series, "season": season,
            "episode": episode, "episode_title": rest, "year": series_year,
            "status": "present", "sort_key": (series.lower(), season, episode, natural_key(filename)),
        }

    title, year = parse_movie_filename(filename)
    if CLIP_RE.search(Path(filename).stem) or (metadata_known and 0.0 < float(duration) < 600.0):
        return {
            "kind": "clip", "title": title, "series": "", "season": 0, "episode": 0,
            "episode_title": "", "year": year, "status": "present", "sort_key": title.lower(),
        }
    return {
        "kind": "movie", "title": title, "series": "", "season": 0, "episode": 0,
        "episode_title": "", "year": year, "status": "present", "sort_key": title.lower(),
    }


def low_priority_command(command: Sequence[str]) -> List[str]:
    """Prepend ``nice -n 10`` when available so scans yield to playback."""
    base = [str(part) for part in command]
    nice = shutil.which("nice")
    if nice:
        return [nice, "-n", "10", *base]
    return base


def probe_low_priority(path: str, ffprobe: Optional[str] = None) -> Dict[str, Any]:
    """Read-only, low-priority FFprobe metadata probe (best effort)."""
    binary = ffprobe or shutil.which("ffprobe")
    if not binary:
        return {}
    cmd = low_priority_command([
        binary, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path),
    ])
    try:
        proc = subprocess.run(
            cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=12.0, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return {}
    if proc.returncode != 0 or not proc.stdout:
        return {}
    try:
        raw = json.loads(proc.stdout.decode("utf-8", "replace"))
    except (ValueError, UnicodeError):
        return {}
    if not isinstance(raw, dict):
        return {}
    fmt = raw.get("format") if isinstance(raw.get("format"), dict) else {}
    streams = raw.get("streams") if isinstance(raw.get("streams"), list) else []
    video = next((s for s in streams if isinstance(s, dict) and s.get("codec_type") == "video"), {})
    audio = [s for s in streams if isinstance(s, dict) and s.get("codec_type") == "audio"]
    try:
        duration = float(fmt.get("duration") or 0.0)
    except (TypeError, ValueError):
        duration = 0.0
    return {
        "duration": max(0.0, duration),
        "video": {
            "codec_name": str(video.get("codec_name") or ""),
            "width": int(video.get("width") or 0),
            "height": int(video.get("height") or 0),
        },
        "audio_tracks": [str(s.get("codec_name") or "") for s in audio],
        "incomplete": not bool(video) or duration <= 0.0,
    }


@dataclasses.dataclass(frozen=True)
class CatalogMedia:
    media_id: int
    movie_id: str
    mode: str
    relative_path: str = dataclasses.field(default="", repr=False)
    path: str = dataclasses.field(default="", repr=False)
    kind: str = "movie"
    title: str = ""
    series: str = ""
    season: int = 0
    episode: int = 0
    episode_title: str = ""
    year: int = 0
    duration: float = 0.0
    size: int = 0
    mtime: float = 0.0
    status: str = "present"
    duplicate_of: int = 0
    genres: Tuple[str, ...] = ()
    subtitle_count: int = 0
    metadata_known: bool = False
    added_at: float = 0.0
    updated_at: float = 0.0

    @property
    def present(self) -> bool:
        return self.status == "present"

    @property
    def is_duplicate(self) -> bool:
        return self.duplicate_of > 0


@dataclasses.dataclass(frozen=True)
class CatalogSeries:
    title: str
    year: int
    season_count: int
    episode_count: int


@dataclasses.dataclass(frozen=True)
class CatalogSeason:
    series: str
    season: int
    episode_count: int


@dataclasses.dataclass(frozen=True)
class CatalogDuplicate:
    fingerprint: str
    canonical: CatalogMedia
    duplicates: Tuple[CatalogMedia, ...]


class MediaCatalog:
    """Private incremental SQLite catalog for movies, series and episodes."""

    SCHEMA = """
    CREATE TABLE IF NOT EXISTS media (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        mode TEXT NOT NULL,
        path TEXT NOT NULL,
        relative_path TEXT NOT NULL DEFAULT '',
        movie_id TEXT NOT NULL,
        kind TEXT NOT NULL DEFAULT 'movie',
        title TEXT NOT NULL DEFAULT '',
        series TEXT NOT NULL DEFAULT '',
        season INTEGER NOT NULL DEFAULT 0,
        episode INTEGER NOT NULL DEFAULT 0,
        episode_title TEXT NOT NULL DEFAULT '',
        year INTEGER NOT NULL DEFAULT 0,
        duration REAL NOT NULL DEFAULT 0,
        size INTEGER NOT NULL DEFAULT 0,
        mtime REAL NOT NULL DEFAULT 0,
        status TEXT NOT NULL DEFAULT 'present',
        fingerprint TEXT NOT NULL DEFAULT '',
        duplicate_of INTEGER NOT NULL DEFAULT 0,
        genres TEXT NOT NULL DEFAULT '[]',
        subtitle_count INTEGER NOT NULL DEFAULT 0,
        metadata_known INTEGER NOT NULL DEFAULT 0,
        added_at REAL NOT NULL DEFAULT 0,
        updated_at REAL NOT NULL DEFAULT 0,
        UNIQUE(mode, path)
    );
    CREATE INDEX IF NOT EXISTS idx_media_kind ON media(mode, kind, status);
    CREATE INDEX IF NOT EXISTS idx_media_series ON media(mode, series, season, episode);
    CREATE TABLE IF NOT EXISTS watch_state (
        movie_id TEXT PRIMARY KEY,
        position REAL NOT NULL DEFAULT 0,
        duration REAL NOT NULL DEFAULT 0,
        updated REAL NOT NULL DEFAULT 0,
        finished INTEGER NOT NULL DEFAULT 0,
        favorite INTEGER NOT NULL DEFAULT 0,
        favorite_at REAL NOT NULL DEFAULT 0
    );
    CREATE TABLE IF NOT EXISTS scan_meta (
        mode TEXT PRIMARY KEY,
        scanned_at REAL NOT NULL DEFAULT 0,
        status TEXT NOT NULL DEFAULT '',
        media_count INTEGER NOT NULL DEFAULT 0,
        missing_count INTEGER NOT NULL DEFAULT 0
    );
    """

    def __init__(
        self,
        *,
        state_dir: Optional[str] = None,
        env: Optional[Mapping[str, str]] = None,
        max_workers: Optional[int] = None,
        db_path: Optional[str] = None,
    ) -> None:
        source_env = os.environ if env is None else env
        default_state = os.path.join(os.path.expanduser("~"), ".config", "catflix", "cinema")
        self.state_dir = os.path.abspath(state_dir or str(source_env.get("CATFLIX_CINEMA_STATE_DIR", "") or default_state))
        self.db_path = os.path.abspath(db_path or os.path.join(self.state_dir, "library.sqlite3"))
        raw_workers = max_workers if max_workers is not None else source_env.get("CATFLIX_MEDIA_SCAN_WORKERS", "2")
        try:
            workers = int(raw_workers)
        except (TypeError, ValueError):
            workers = 2
        self.max_workers = max(1, min(4, workers))
        self._conn: Optional[sqlite3.Connection] = None
        self._lock = threading.Lock()
        self.last_scan_probes = 0
        self.last_scan_reused = 0
        self.last_scan_ignored = 0

    # -- database ------------------------------------------------------------
    def connect(self) -> sqlite3.Connection:
        with self._lock:
            if self._conn is not None:
                return self._conn
            os.makedirs(self.state_dir, mode=0o700, exist_ok=True)
            try:
                os.chmod(self.state_dir, 0o700)
            except OSError:
                pass
            conn = sqlite3.connect(self.db_path, timeout=10.0)
            conn.row_factory = sqlite3.Row
            conn.executescript(self.SCHEMA)
            conn.commit()
            try:
                os.chmod(self.db_path, 0o600)
            except OSError:
                pass
            self._conn = conn
            return conn

    def close(self) -> None:
        with self._lock:
            conn, self._conn = self._conn, None
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass

    def _row_to_media(self, row: Mapping[str, Any]) -> CatalogMedia:
        if not isinstance(row, dict):
            row = dict(row)
        try:
            genres_raw = json.loads(str(row.get("genres") or "[]"))
        except (TypeError, ValueError):
            genres_raw = []
        return CatalogMedia(
            media_id=int(row.get("id") or 0),
            movie_id=str(row.get("movie_id") or ""),
            mode=str(row.get("mode") or ""),
            relative_path=str(row.get("relative_path") or ""),
            path=str(row.get("path") or ""),
            kind=str(row.get("kind") or "movie"),
            title=str(row.get("title") or ""),
            series=str(row.get("series") or ""),
            season=int(row.get("season") or 0),
            episode=int(row.get("episode") or 0),
            episode_title=str(row.get("episode_title") or ""),
            year=int(row.get("year") or 0),
            duration=float(row.get("duration") or 0.0),
            size=int(row.get("size") or 0),
            mtime=float(row.get("mtime") or 0.0),
            status=str(row.get("status") or "present"),
            duplicate_of=int(row.get("duplicate_of") or 0),
            genres=tuple(str(item) for item in genres_raw) if isinstance(genres_raw, list) else (),
            subtitle_count=int(row.get("subtitle_count") or 0),
            metadata_known=bool(row.get("metadata_known")),
            added_at=float(row.get("added_at") or 0.0),
            updated_at=float(row.get("updated_at") or 0.0),
        )

    @staticmethod
    def _fingerprint(kind: str, title: str, series: str, season: int, episode: int, size: int, duration: float) -> str:
        if kind == "episode" and series and season > 0 and episode > 0:
            return f"episode:{series.lower()}:s{season:02d}e{episode:02d}:{size}"
        if kind in ("movie", "clip") and title:
            dur_part = int(round(duration / 5.0)) if duration > 0 else 0
            return f"{kind}:{title.lower()}:{size}:{dur_part}"
        return ""

    def _upsert(
        self, conn: sqlite3.Connection, *, mode: str, path: str, relative_path: str,
        size: int, mtime: float, spec: Mapping[str, Any], duration: float = 0.0,
        metadata_known: bool = False, genres: Sequence[str] = (), subtitle_count: int = 0,
        added_at: Optional[float] = None,
    ) -> int:
        now = time.time()
        fingerprint = self._fingerprint(
            str(spec.get("kind") or "movie"), str(spec.get("title") or ""),
            str(spec.get("series") or ""), int(spec.get("season") or 0),
            int(spec.get("episode") or 0), int(size), float(duration),
        )
        existing = conn.execute(
            "SELECT id, added_at FROM media WHERE mode = ? AND path = ?", (mode, path),
        ).fetchone()
        movie_id = movie_id_for(mode, path)
        added = float(added_at if added_at is not None else (existing["added_at"] if existing else now))
        if existing is not None:
            conn.execute(
                """UPDATE media SET relative_path = ?, movie_id = ?, kind = ?, title = ?, series = ?,
                   season = ?, episode = ?, episode_title = ?, year = ?, duration = ?, size = ?,
                   mtime = ?, status = ?, fingerprint = ?, genres = ?, subtitle_count = ?,
                   metadata_known = ?, updated_at = ? WHERE id = ?""",
                (
                    relative_path, movie_id, str(spec.get("kind") or "movie"), str(spec.get("title") or ""),
                    str(spec.get("series") or ""), int(spec.get("season") or 0), int(spec.get("episode") or 0),
                    str(spec.get("episode_title") or ""), int(spec.get("year") or 0), float(duration),
                    int(size), float(mtime), str(spec.get("status") or "present"), fingerprint,
                    json.dumps(sorted({str(g) for g in genres if str(g).strip()})), int(subtitle_count),
                    int(bool(metadata_known)), now, int(existing["id"]),
                ),
            )
            return int(existing["id"])
        cur = conn.execute(
            """INSERT INTO media (
                mode, path, relative_path, movie_id, kind, title, series, season, episode,
                episode_title, year, duration, size, mtime, status, fingerprint, duplicate_of,
                genres, subtitle_count, metadata_known, added_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?)""",
            (
                mode, path, relative_path, movie_id, str(spec.get("kind") or "movie"),
                str(spec.get("title") or ""), str(spec.get("series") or ""), int(spec.get("season") or 0),
                int(spec.get("episode") or 0), str(spec.get("episode_title") or ""), int(spec.get("year") or 0),
                float(duration), int(size), float(mtime), str(spec.get("status") or "present"), fingerprint,
                json.dumps(sorted({str(g) for g in genres if str(g).strip()})), int(subtitle_count),
                int(bool(metadata_known)), added, now,
            ),
        )
        return int(cur.lastrowid)

    def _finish_scan(self, conn: sqlite3.Connection, mode: str, seen_paths: Iterable[str]) -> None:
        seen = set(seen_paths)
        rows = list(conn.execute("SELECT id, path FROM media WHERE mode = ?", (mode,)))
        now = time.time()
        for row in rows:
            path = str(row["path"])
            if path not in seen:
                conn.execute(
                    "UPDATE media SET status = 'missing', updated_at = ? WHERE id = ? AND status = 'present'",
                    (now, int(row["id"])),
                )
        # Duplicate detection: same episode identity or movie title + size.
        groups: Dict[str, List[Mapping[str, Any]]] = {}
        for row in conn.execute(
            "SELECT id, path, relative_path, fingerprint FROM media WHERE mode = ? AND status = 'present' AND fingerprint <> ''",
            (mode,),
        ):
            groups.setdefault(str(row["fingerprint"]), []).append(dict(row))
        conn.execute("UPDATE media SET duplicate_of = 0 WHERE mode = ?", (mode,))
        for items in groups.values():
            if len(items) < 2:
                continue
            items.sort(key=lambda item: (str(item["relative_path"]).count("/"), len(str(item["relative_path"])), str(item["relative_path"]).lower()))
            canonical_id = int(items[0]["id"])
            for duplicate in items[1:]:
                conn.execute(
                    "UPDATE media SET duplicate_of = ? WHERE id = ?",
                    (canonical_id, int(duplicate["id"])),
                )
        present = int(conn.execute(
            "SELECT COUNT(*) FROM media WHERE mode = ? AND status = 'present'", (mode,),
        ).fetchone()[0])
        missing = int(conn.execute(
            "SELECT COUNT(*) FROM media WHERE mode = ? AND status = 'missing'", (mode,),
        ).fetchone()[0])
        conn.execute(
            "INSERT OR REPLACE INTO scan_meta (mode, scanned_at, status, media_count, missing_count) VALUES (?, ?, ?, ?, ?)",
            (mode, now, "CATALOG READY", present, missing),
        )
        conn.commit()

    # -- scanning ------------------------------------------------------------
    def scan_local(
        self,
        root: str,
        *,
        probe_fn: Optional[Callable[[str], Dict[str, Any]]] = None,
        mode: str = "local",
        ffprobe: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Incrementally scan a local authorized directory (read-only)."""
        base = os.path.abspath(os.path.expanduser(str(root or "")))
        if not base or not os.path.isdir(base):
            return {"status": "CATALOG ROOT NOT FOUND", "media": 0, "probes": 0, "reused": 0, "ignored": 0}
        conn = self.connect()
        existing: Dict[str, Mapping[str, Any]] = {}
        for row in conn.execute("SELECT * FROM media WHERE mode = ?", (mode,)):
            existing[str(row["path"])] = dict(row)
        files: List[Tuple[str, str, int, float]] = []
        subtitles: List[str] = []
        ignored = 0
        for dirpath, dirnames, filenames in os.walk(base):
            kept_dirs: List[str] = []
            for name in sorted(dirnames):
                if is_ignored_part(name, is_dir=True):
                    ignored += 1
                    continue
                kept_dirs.append(name)
            dirnames[:] = kept_dirs
            rel_dir = os.path.relpath(dirpath, base)
            if rel_dir != "." and rel_dir.count(os.sep) >= 8:
                dirnames[:] = []
            for name in sorted(filenames):
                full = os.path.join(dirpath, name)
                rel = os.path.relpath(full, base).replace("\\", "/")
                if is_ignored_part(name, is_dir=False):
                    ignored += 1
                    continue
                if is_subtitle_name(name):
                    subtitles.append(full)
                    continue
                if not is_media_name(name) and not is_partial_media_name(name):
                    # Subtitle and non-media files were handled above.
                    continue
                try:
                    st = os.stat(full)
                    size, mtime = int(st.st_size), float(st.st_mtime)
                except OSError:
                    size, mtime = 0, 0.0
                files.append((full, rel, size, mtime))
        files.sort(key=lambda item: item[1].lower())
        subtitle_stems = {os.path.splitext(os.path.basename(path))[0].lower() for path in subtitles}
        pending: List[Tuple[str, str, int, float]] = []
        specs: Dict[str, Dict[str, Any]] = {}
        reused = 0
        probes = 0
        cached_by_path = existing
        for full, rel, size, mtime in files:
            spec = parse_media_path(rel, size=size)
            if spec["kind"] == "incomplete" or not is_media_name(os.path.basename(full)):
                spec["kind"] = "incomplete"
                spec["status"] = "incomplete"
                specs[full] = {"spec": spec, "size": size, "mtime": mtime, "rel": rel, "probe": {}}
                continue
            row = cached_by_path.get(full)
            if (
                row is not None
                and int(row.get("size") or 0) == size
                and abs(float(row.get("mtime") or 0.0) - mtime) <= 0.001
                and str(row.get("status") or "") == "present"
            ):
                reused += 1
                cached = self._row_to_media(row)
                # Refresh path-derived fields without probing the file again.
                spec["kind"] = cached.kind or spec["kind"]
                spec["title"] = cached.title or spec["title"]
                spec["series"] = cached.series or spec["series"]
                spec["season"] = cached.season or spec["season"]
                spec["episode"] = cached.episode or spec["episode"]
                spec["episode_title"] = cached.episode_title or spec["episode_title"]
                spec["year"] = cached.year or spec["year"]
                specs[full] = {
                    "spec": spec, "size": size, "mtime": mtime, "rel": rel,
                    "duration": cached.duration, "metadata_known": cached.metadata_known,
                    "genres": cached.genres, "subtitle_count": cached.subtitle_count,
                    "added_at": cached.added_at, "probe": {},
                }
            else:
                pending.append((full, rel, size, mtime))

        def do_probe(item: Tuple[str, str, int, float]) -> Dict[str, Any]:
            full = item[0]
            if probe_fn is not None:
                try:
                    data = probe_fn(full)
                    return dict(data) if isinstance(data, dict) else {}
                except Exception:
                    return {}
            return probe_low_priority(full, ffprobe=ffprobe)

        if pending:
            with concurrent.futures.ThreadPoolExecutor(
                max_workers=self.max_workers, thread_name_prefix="catflix-media-probe",
            ) as pool:
                future_map = {pool.submit(do_probe, item): item for item in pending}
                for future in concurrent.futures.as_completed(future_map):
                    full, rel, size, mtime = future_map[future]
                    probes += 1
                    try:
                        meta = future.result()
                    except Exception:
                        meta = {}
                    duration = float(meta.get("duration") or 0.0)
                    known = duration >= 8.0
                    spec = parse_media_path(rel, duration=duration, size=size, metadata_known=known)
                    if meta.get("incomplete") and spec["kind"] not in ("episode",):
                        spec["kind"] = "incomplete"
                        spec["status"] = "incomplete"
                    if spec["kind"] == "episode" and meta.get("series"):
                        spec["series"] = clean_text(meta.get("series")) or spec["series"]
                        spec["season"] = int(meta.get("season") or spec["season"])
                        spec["episode"] = int(meta.get("episode") or spec["episode"])
                        spec["title"] = clean_text(f"{spec['series']} S{int(spec['season']):02d}E{int(spec['episode']):02d}")
                    sub_count = 0
                    stem = os.path.splitext(os.path.basename(full))[0].lower()
                    for candidate in subtitles:
                        cstem = os.path.splitext(os.path.basename(candidate))[0].lower()
                        if cstem == stem or cstem.startswith(stem + ".") or cstem.startswith(stem + "_") or cstem.startswith(stem + "-"):
                            sub_count += 1
                    specs[full] = {
                        "spec": spec, "size": size, "mtime": mtime, "rel": rel,
                        "duration": duration, "metadata_known": known,
                        "genres": (), "subtitle_count": sub_count, "probe": meta,
                    }

        # Only paths that contain media are considered "seen"; ignored backups
        # and temporary files are left out.
        media_paths: List[str] = []
        for full, item in specs.items():
            spec = item["spec"]
            # Complete media and partial downloads of media are catalogued;
            # the latter keep status 'incomplete' and are not treated as movies.
            media_paths.append(full)
            self._upsert(
                conn, mode=mode, path=full, relative_path=item["rel"],
                size=item["size"], mtime=item["mtime"], spec=spec,
                duration=float(item.get("duration") or 0.0),
                metadata_known=bool(item.get("metadata_known")),
                genres=tuple(item.get("genres") or ()),
                subtitle_count=int(item.get("subtitle_count") or 0),
                added_at=item.get("added_at"),
            )
            # Clear duplicate marker for present items; _finish_scan recalculates.
            conn.execute("UPDATE media SET duplicate_of = 0 WHERE mode = ? AND path = ?", (mode, full))
        conn.commit()
        self._finish_scan(conn, mode, media_paths)
        self.last_scan_probes = probes
        self.last_scan_reused = reused
        self.last_scan_ignored = ignored
        return {
            "status": "CATALOG READY", "media": len(media_paths), "probes": probes,
            "reused": reused, "ignored": ignored,
        }

    def sync_entries(
        self,
        entries: Sequence[Any],
        *,
        root: str,
        mode: str = "local",
        genres_for: Optional[Callable[[Any], Sequence[str]]] = None,
    ) -> Dict[str, Any]:
        """Upsert already-probed Cinema entries without scanning again.

        Used by ``CinemaService`` after its existing read-only library scan so
        the two private catalogs stay consistent without double probing.
        """
        conn = self.connect()
        root_abs = os.path.abspath(os.path.expanduser(str(root or ""))) if root else ""
        seen: List[str] = []
        now = time.time()
        for entry in entries:
            path = str(getattr(entry, "path", "") or "")
            if not path or path.startswith("synthetic://"):
                continue
            if root_abs and os.path.isabs(path):
                try:
                    rel = os.path.relpath(path, root_abs).replace("\\", "/")
                except ValueError:
                    rel = os.path.basename(path)
            else:
                rel = path.lstrip("/")
            rel_parts = [part for part in rel.replace("\\", "/").split("/") if part]
            if any(is_ignored_part(part, is_dir=idx < len(rel_parts) - 1) for idx, part in enumerate(rel_parts)):
                continue
            duration = float(getattr(entry, "duration", 0.0) or 0.0)
            known = bool(getattr(entry, "metadata_known", False))
            size = int(getattr(entry, "size", 0) or 0)
            spec = parse_media_path(rel, duration=duration, size=size, metadata_known=known)
            media_kind = str(getattr(entry, "media_kind", "") or "")
            series = clean_text(getattr(entry, "series", "") or "")
            season = int(getattr(entry, "season", 0) or 0)
            episode = int(getattr(entry, "episode", 0) or 0)
            if media_kind == "episode" and series and season > 0 and episode > 0:
                spec["kind"] = "episode"
                spec["series"] = series
                spec["season"] = season
                spec["episode"] = episode
                title = str(getattr(entry, "title", "") or spec.get("title") or "")
                spec["title"] = clean_text(f"{series} S{season:02d}E{episode:02d}")
                if title and title.lower().startswith(spec["title"].lower()):
                    rest = title[len(spec["title"]):].strip()
                    if rest:
                        spec["episode_title"] = clean_text(rest)
                spec["status"] = "present" if size > 0 else "incomplete"
            elif media_kind in ("clip", "incomplete"):
                spec["kind"] = media_kind
                if media_kind == "incomplete":
                    spec["status"] = "incomplete"
            elif media_kind == "movie" and spec.get("kind") not in ("episode", "clip"):
                spec["kind"] = "movie"
                spec["status"] = "present" if size > 0 else "incomplete"
            if str(getattr(entry, "source", "")) == "synthetic":
                continue
            if spec["status"] != "incomplete" and size <= 0:
                spec["status"] = "incomplete"
            genres = genres_for(entry) if callable(genres_for) else getattr(entry, "genres", ()) or ()
            tracks = getattr(entry, "subtitle_tracks", ()) or ()
            self._upsert(
                conn, mode=mode, path=path, relative_path=rel, size=size,
                mtime=float(getattr(entry, "mtime", 0.0) or 0.0), spec=spec,
                duration=duration, metadata_known=known, genres=tuple(genres or ()),
                subtitle_count=len(tracks),
                added_at=float(getattr(entry, "mtime", 0.0) or 0.0) or now,
            )
            if spec["status"] == "present":
                seen.append(path)
        conn.commit()
        self._finish_scan(conn, mode, seen)
        return {"media": len(seen)}

    # -- queries -------------------------------------------------------------
    def _media_rows(self, mode: Optional[str], where: str = "", params: Tuple[Any, ...] = (), order: str = "title COLLATE NOCASE") -> List[CatalogMedia]:
        conn = self.connect()
        clauses = []
        args: List[Any] = []
        if mode is not None:
            clauses.append("mode = ?")
            args.append(mode)
        if where:
            clauses.append(where)
            args.extend(params)
        sql = "SELECT * FROM media"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY " + order
        return [self._row_to_media(row) for row in conn.execute(sql, args)]

    def movies(self, mode: Optional[str] = None) -> List[CatalogMedia]:
        return self._media_rows(mode, "status = 'present' AND kind = 'movie' AND duplicate_of = 0")

    def recently_added(self, limit: int = 50, mode: Optional[str] = None) -> List[CatalogMedia]:
        rows = self._media_rows(
            mode, "status = 'present' AND kind IN ('movie', 'episode') AND duplicate_of = 0",
            order="mtime DESC, relative_path COLLATE NOCASE",
        )
        return rows[: max(1, int(limit))]

    def series_list(self, mode: Optional[str] = None) -> List[CatalogSeries]:
        conn = self.connect()
        clauses = ["status = 'present'", "kind = 'episode'", "duplicate_of = 0", "series <> ''"]
        args: List[Any] = []
        if mode is not None:
            clauses.append("mode = ?")
            args.append(mode)
        rows = list(conn.execute(
            "SELECT series, MAX(year) AS year, COUNT(DISTINCT season) AS seasons, COUNT(*) AS episodes "
            "FROM media WHERE " + " AND ".join(clauses) + " GROUP BY series ORDER BY series COLLATE NOCASE",
            args,
        ))
        return [
            CatalogSeries(str(row["series"]), int(row["year"] or 0), int(row["seasons"] or 0), int(row["episodes"] or 0))
            for row in rows
        ]

    def seasons(self, series: str, mode: Optional[str] = None) -> List[CatalogSeason]:
        conn = self.connect()
        clauses = ["status = 'present'", "kind = 'episode'", "duplicate_of = 0", "LOWER(series) = LOWER(?)"]
        args: List[Any] = [str(series or "")]
        if mode is not None:
            clauses.append("mode = ?")
            args.append(mode)
        rows = list(conn.execute(
            "SELECT season, COUNT(*) AS episodes FROM media WHERE " + " AND ".join(clauses) +
            " GROUP BY season ORDER BY season",
            args,
        ))
        return [CatalogSeason(str(series or ""), int(row["season"] or 0), int(row["episodes"] or 0)) for row in rows]

    def episodes(self, series: str, season: Optional[int] = None, mode: Optional[str] = None) -> List[CatalogMedia]:
        conn = self.connect()
        clauses = ["status = 'present'", "kind = 'episode'", "duplicate_of = 0", "LOWER(series) = LOWER(?)"]
        args: List[Any] = [str(series or "")]
        if season is not None:
            clauses.append("season = ?")
            args.append(int(season))
        if mode is not None:
            clauses.append("mode = ?")
            args.append(mode)
        rows = list(conn.execute(
            "SELECT * FROM media WHERE " + " AND ".join(clauses) +
            " ORDER BY season, episode, relative_path COLLATE NOCASE",
            args,
        ))
        result = [self._row_to_media(row) for row in rows]
        result.sort(key=lambda m: (m.season, m.episode, natural_key(m.relative_path)))
        return result

    def next_episode(self, series: str, season: int, episode: int, mode: Optional[str] = None) -> Optional[CatalogMedia]:
        ordered = self.episodes(series, mode=mode)
        key = (int(season), int(episode))
        for item in ordered:
            if (item.season, item.episode) > key:
                return item
        return None

    def search(self, query: str, mode: Optional[str] = None, limit: int = 100) -> List[CatalogMedia]:
        needle = " ".join(str(query or "").lower().split())
        if not needle:
            return []
        items = self._media_rows(mode, "status = 'present' AND kind IN ('movie', 'episode') AND duplicate_of = 0")
        matches = [
            item for item in items
            if needle in item.title.lower() or needle in item.series.lower()
            or needle in item.episode_title.lower() or str(item.year) == needle
        ]
        matches.sort(key=lambda m: (m.series.lower(), m.season, m.episode, m.title.lower()))
        return matches[: max(1, int(limit))]

    def genres(self, mode: Optional[str] = None) -> List[str]:
        conn = self.connect()
        clauses = ["status = 'present'", "genres <> '[]'"]
        args: List[Any] = []
        if mode is not None:
            clauses.append("mode = ?")
            args.append(mode)
        found = set()
        for row in conn.execute("SELECT genres FROM media WHERE " + " AND ".join(clauses), args):
            try:
                raw = json.loads(str(row["genres"] or "[]"))
            except (TypeError, ValueError):
                raw = []
            if isinstance(raw, list):
                found.update(str(item).strip() for item in raw if str(item).strip())
        return sorted(found, key=str.lower)

    def by_genre(self, genre: str, mode: Optional[str] = None) -> List[CatalogMedia]:
        needle = str(genre or "").strip().lower()
        if not needle:
            return []
        result = []
        for item in self._media_rows(mode, "status = 'present' AND kind IN ('movie', 'episode') AND duplicate_of = 0"):
            if any(g.lower() == needle for g in item.genres):
                result.append(item)
        return result

    def update_genres(self, movie_id: str, genres: Sequence[str], mode: Optional[str] = None) -> None:
        conn = self.connect()
        clauses = ["movie_id = ?"]
        args: List[Any] = [str(movie_id)]
        if mode is not None:
            clauses.append("mode = ?")
            args.append(mode)
        conn.execute(
            "UPDATE media SET genres = ?, updated_at = ? WHERE " + " AND ".join(clauses),
            (json.dumps(sorted({str(g) for g in genres if str(g).strip()})), time.time(), *args),
        )
        conn.commit()

    def duplicates(self, mode: Optional[str] = None) -> List[CatalogDuplicate]:
        conn = self.connect()
        clauses = ["duplicate_of > 0"]
        args: List[Any] = []
        if mode is not None:
            clauses.append("mode = ?")
            args.append(mode)
        rows = list(conn.execute("SELECT * FROM media WHERE " + " AND ".join(clauses) + " ORDER BY fingerprint", args))
        if not rows:
            return []
        by_id = {m.media_id: m for m in self._media_rows(mode, "status = 'present'")}
        groups: Dict[int, List[CatalogMedia]] = {}
        for row in rows:
            item = self._row_to_media(row)
            groups.setdefault(item.duplicate_of, []).append(item)
        result: List[CatalogDuplicate] = []
        for canonical_id, duplicates in groups.items():
            canonical = by_id.get(canonical_id)
            if canonical is None:
                continue
            fingerprint = canonical.title.lower()
            result.append(CatalogDuplicate(fingerprint, canonical, tuple(duplicates)))
        return result

    def missing_or_incomplete(self, mode: Optional[str] = None) -> Dict[str, List[CatalogMedia]]:
        missing = self._media_rows(mode, "status = 'missing'")
        incomplete = self._media_rows(mode, "status = 'incomplete'")
        return {"missing": missing, "incomplete": incomplete}

    def all_media(self, mode: Optional[str] = None, include_duplicates: bool = True) -> List[CatalogMedia]:
        where = "status = 'present'"
        if not include_duplicates:
            where += " AND duplicate_of = 0"
        return self._media_rows(mode, where, order="relative_path COLLATE NOCASE")

    def status(self, mode: Optional[str] = None) -> str:
        conn = self.connect()
        if mode is not None:
            row = conn.execute("SELECT status FROM scan_meta WHERE mode = ?", (mode,)).fetchone()
        else:
            row = conn.execute("SELECT status FROM scan_meta ORDER BY scanned_at DESC LIMIT 1").fetchone()
        return str(row["status"] if row is not None and row["status"] else "CATALOG NOT SCANNED")

    # -- private watch state -------------------------------------------------
    def record_progress(
        self, movie_id: str, position: float, duration: float,
        finished: bool = False, *,
        recent: bool = True, updated: Optional[float] = None,
    ) -> None:
        conn = self.connect()
        try:
            pos = max(0.0, float(position))
            dur = max(0.0, float(duration))
        except (TypeError, ValueError):
            return
        if dur > 0.0:
            pos = min(pos, dur)
        if finished and dur > 0.0:
            pos = dur
        stamp = time.time() if updated is None else float(updated)
        conn.execute(
            """INSERT INTO watch_state (movie_id, position, duration, updated, finished)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(movie_id) DO UPDATE SET
               position = excluded.position, duration = excluded.duration,
               updated = excluded.updated, finished = excluded.finished""",
            (str(movie_id), pos, dur, stamp, int(bool(finished))),
        )
        conn.commit()

    def watch_entry(self, movie_id: str) -> Optional[Dict[str, Any]]:
        conn = self.connect()
        row = conn.execute("SELECT * FROM watch_state WHERE movie_id = ?", (str(movie_id),)).fetchone()
        if row is None:
            return None
        return {
            "position": float(row["position"] or 0.0), "duration": float(row["duration"] or 0.0),
            "updated": float(row["updated"] or 0.0), "finished": bool(row["finished"]),
            "favorite": bool(row["favorite"]), "favorite_at": float(row["favorite_at"] or 0.0),
        }

    def toggle_favorite(self, movie_id: str, *, active: Optional[bool] = None, updated: Optional[float] = None) -> bool:
        conn = self.connect()
        row = conn.execute("SELECT favorite FROM watch_state WHERE movie_id = ?", (str(movie_id),)).fetchone()
        current = bool(row["favorite"]) if row is not None else False
        target = (not current) if active is None else bool(active)
        if row is None:
            conn.execute(
                "INSERT INTO watch_state (movie_id, favorite, favorite_at, updated) VALUES (?, ?, ?, ?)",
                (str(movie_id), int(target), time.time() if target else 0.0, time.time()),
            )
        else:
            conn.execute(
                "UPDATE watch_state SET favorite = ?, favorite_at = ? WHERE movie_id = ?",
                (int(target), (time.time() if updated is None else float(updated)) if target else 0.0, str(movie_id)),
            )
        conn.commit()
        return target

    def is_favorite(self, movie_id: str) -> bool:
        entry = self.watch_entry(movie_id)
        return bool(entry and entry.get("favorite"))

    def _ordered_with_watch(self, query: str, mode: Optional[str], limit: int) -> List[CatalogMedia]:
        conn = self.connect()
        rows = [self._row_to_media(row) for row in conn.execute(query, (mode,))]
        return rows[: max(1, int(limit))]

    def continue_watching(self, mode: Optional[str] = None, limit: int = 50) -> List[CatalogMedia]:
        rows = self._ordered_with_watch(
            "SELECT m.* FROM media m JOIN watch_state w ON w.movie_id = m.movie_id "
            "WHERE m.status = 'present' AND m.mode = ? AND w.finished = 0 AND w.position >= 5.0 "
            "AND (w.duration <= 0 OR w.position < w.duration - 5.0) "
            "ORDER BY w.updated DESC",
            mode, limit,
        )
        return rows

    def recently_watched(self, mode: Optional[str] = None, limit: int = 50) -> List[CatalogMedia]:
        return self._ordered_with_watch(
            "SELECT m.* FROM media m JOIN watch_state w ON w.movie_id = m.movie_id "
            "WHERE m.status = 'present' AND m.mode = ? AND w.updated > 0 ORDER BY w.updated DESC",
            mode, limit,
        )

    def favorites(self, mode: Optional[str] = None, limit: int = 100) -> List[CatalogMedia]:
        return self._ordered_with_watch(
            "SELECT m.* FROM media m JOIN watch_state w ON w.movie_id = m.movie_id "
            "WHERE m.status = 'present' AND m.mode = ? AND w.favorite = 1 ORDER BY w.favorite_at DESC, m.title",
            mode, limit,
        )


__all__ = [
    "CatalogDuplicate",
    "CatalogMedia",
    "CatalogSeason",
    "CatalogSeries",
    "MediaCatalog",
    "clean_text",
    "is_ignored_part",
    "is_media_name",
    "is_partial_media_name",
    "is_subtitle_name",
    "low_priority_command",
    "movie_id_for",
    "natural_key",
    "parse_episode_filename",
    "parse_media_path",
    "parse_movie_filename",
    "probe_low_priority",
]

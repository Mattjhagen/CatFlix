"""Guarded, optional media acquisition queue for MattFlix Discover.

Only owner-approved sources are accepted.  This module never bypasses DRM,
authentication, provider restrictions or download permissions and never
downloads from a provider API.  It imports already-completed authorized files
from an approved local inbox, keeps incomplete copies outside the active
library, checks duplicates, enforces optional limits/overnight windows, never
overwrites existing media, and refreshes the catalog only after validation.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import re
import shutil
import time
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

ALLOWED_EXTENSIONS = {".mp4", ".mkv", ".avi", ".mov", ".webm", ".m4v", ".ts", ".mpg", ".mpeg", ".wmv"}
INCOMPLETE_SUFFIXES = (".part", ".partial", ".tmp", ".temp", ".crdownload", ".download", ".incomplete", ".filepart")
STAGING_SUFFIX = ".mattflix-staging"
DEFAULT_CHUNK_BYTES = 1024 * 1024


def default_acquisition_dir() -> str:
    override = os.environ.get("CATFLIX_ACQUISITION_DIR") or os.environ.get("MATTFLIX_ACQUISITION_DIR")
    if override:
        return os.path.abspath(override)
    return os.path.join(os.path.expanduser("~"), ".cache", "catflix", "acquisition")


def default_sources_path() -> str:
    override = os.environ.get("CATFLIX_ACQUISITION_SOURCES") or os.environ.get("MATTFLIX_ACQUISITION_SOURCES")
    if override:
        return os.path.abspath(override)
    return os.path.join(os.path.expanduser("~"), ".config", "catflix", "acquisition", "sources.json")


def _atomic_json(path: str, data: Mapping[str, Any]) -> bool:
    try:
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, mode=0o700, exist_ok=True)
        tmp = f"{path}.tmp.{os.getpid()}"
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2, sort_keys=True)
            handle.write("\n")
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, path)
        return True
    except OSError:
        return False


def _load_json(path: str) -> Any:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError, TypeError):
        return None


def _safe_basename(filename: str) -> str:
    name = str(filename or "").replace("\\", "/").split("/")[-1].strip()
    if not name or name in (".", "..") or name.startswith("."):
        return ""
    return name


def _is_complete_name(filename: str) -> bool:
    low = filename.lower()
    if any(low.endswith(suffix) for suffix in INCOMPLETE_SUFFIXES):
        return False
    if low.startswith("._"):
        return False
    return True


def _sha256_file(path: str, stop_check: Optional[Callable[[], bool]] = None) -> Optional[str]:
    digest = hashlib.sha256()
    try:
        with open(path, "rb") as handle:
            while True:
                if stop_check is not None and stop_check():
                    return None
                chunk = handle.read(DEFAULT_CHUNK_BYTES)
                if not chunk:
                    break
                digest.update(chunk)
    except OSError:
        return None
    return digest.hexdigest()


def _dir_size(path: str) -> int:
    total = 0
    try:
        for entry in os.scandir(path):
            if entry.is_file(follow_symlinks=False):
                try:
                    total += int(entry.stat(follow_symlinks=False).st_size)
                except OSError:
                    pass
    except OSError:
        return 0
    return total


@dataclasses.dataclass
class AcquisitionTask:
    task_id: str
    title: str
    source: str
    filename: str
    media_kind: str = "movie"
    status: str = "awaiting_approval"
    progress: float = 0.0
    bytes_done: int = 0
    size: int = 0
    error: str = ""
    sha256: str = ""
    staging_name: str = ""
    imported_path: str = ""
    max_bytes: int = 0
    schedule: str = "anytime"
    quality: str = "1080p"
    started: float = 0.0
    verified: bool = False
    created: float = 0.0
    updated: float = 0.0

    def to_public(self) -> Dict[str, Any]:
        """Return a UI/log-safe view: no source paths, URLs or credentials."""
        return {
            "task_id": self.task_id,
            "title": self.title,
            "source": self.source,
            "media_kind": self.media_kind,
            "status": self.status,
            "progress": round(max(0.0, min(1.0, float(self.progress))), 3),
            "size": int(self.size),
            "error": self.error,
            "schedule": self.schedule,
            "quality": self.quality,
            "verified": bool(self.verified),
            "created": self.created,
            "updated": self.updated,
        }

    def to_dict(self) -> Dict[str, Any]:
        data = dataclasses.asdict(self)
        return data

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> "AcquisitionTask":
        fields = {f.name: f for f in dataclasses.fields(cls)}
        values: Dict[str, Any] = {}
        for name, field in fields.items():
            if name not in raw:
                continue
            default = field.default
            value = raw.get(name)
            if default is dataclasses.MISSING:
                values[name] = str(value if value is not None else "")
            elif isinstance(default, bool):
                values[name] = bool(value)
            elif isinstance(default, int):
                try:
                    values[name] = int(value)
                except (TypeError, ValueError):
                    values[name] = default
            elif isinstance(default, float):
                try:
                    values[name] = float(value)
                except (TypeError, ValueError):
                    values[name] = default
            else:
                values[name] = str(value if value is not None else "")
        return cls(**values)


class AcquisitionQueue:
    """Persistent, owner-approved local import queue."""

    def __init__(
        self,
        queue_path: Optional[str] = None,
        *,
        sources_path: Optional[str] = None,
        staging_dir: Optional[str] = None,
        sources: Optional[Sequence[Mapping[str, Any]]] = None,
        max_storage_bytes: int = 0,
        max_bandwidth_kbps: int = 0,
        overnight_start: int = 23,
        overnight_end: int = 6,
    ) -> None:
        self.queue_path = os.path.abspath(queue_path or os.path.join(default_acquisition_dir(), "queue.json"))
        self.sources_path = os.path.abspath(sources_path or default_sources_path())
        self.staging_dir = os.path.abspath(staging_dir or os.path.join(default_acquisition_dir(), "staging"))
        self.max_storage_bytes = max(0, int(max_storage_bytes))
        self.max_bandwidth_kbps = max(0, int(max_bandwidth_kbps))
        self.overnight_start = int(overnight_start) % 24
        self.overnight_end = int(overnight_end) % 24
        self.tasks: Dict[str, AcquisitionTask] = {}
        self.sources: Dict[str, Dict[str, Any]] = {}
        self._load_sources(sources)
        self._load()

    # -- configuration / persistence ----------------------------------------
    def _load_sources(self, explicit: Optional[Sequence[Mapping[str, Any]]]) -> None:
        raw = _load_json(self.sources_path)
        config = raw if isinstance(raw, Mapping) else {}
        if explicit is not None:
            entries = explicit
        else:
            entries = config.get("sources") if isinstance(config.get("sources"), list) else []
        for entry in entries:
            if not isinstance(entry, Mapping):
                continue
            source_id = str(entry.get("id") or "").strip()
            if not source_id or entry.get("enabled") is False:
                continue
            inbox = str(entry.get("inbox_dir") or "").strip()
            mode = str(entry.get("mode") or "import").strip().lower()
            if mode != "import" or not inbox:
                # Only approved local completed-file inboxes are supported;
                # provider APIs, DRM or credentialed downloaders are not.
                continue
            self.sources[source_id] = {
                "id": source_id,
                "name": str(entry.get("name") or source_id),
                "mode": "import",
                "inbox_dir": os.path.abspath(inbox),
            }
        if not self.max_storage_bytes:
            try:
                self.max_storage_bytes = max(0, int(config.get("max_storage_bytes") or 0))
            except (TypeError, ValueError):
                self.max_storage_bytes = 0
        if not self.max_bandwidth_kbps:
            try:
                self.max_bandwidth_kbps = max(0, int(config.get("max_bandwidth_kbps") or 0))
            except (TypeError, ValueError):
                self.max_bandwidth_kbps = 0
        if "overnight_start" in config:
            try:
                self.overnight_start = int(config.get("overnight_start")) % 24
            except (TypeError, ValueError):
                pass
        if "overnight_end" in config:
            try:
                self.overnight_end = int(config.get("overnight_end")) % 24
            except (TypeError, ValueError):
                pass

    def _load(self) -> None:
        raw = _load_json(self.queue_path)
        if not isinstance(raw, Mapping):
            return
        tasks = raw.get("tasks") if isinstance(raw.get("tasks"), list) else []
        for item in tasks:
            if not isinstance(item, Mapping):
                continue
            try:
                task = AcquisitionTask.from_dict(item)
            except Exception:
                continue
            if task.task_id:
                self.tasks[task.task_id] = task

    def save(self) -> bool:
        return _atomic_json(self.queue_path, {
            "version": 1,
            "tasks": [task.to_dict() for task in self.tasks.values()],
        })

    def approved_sources(self) -> List[Dict[str, Any]]:
        return [dict(src) for src in self.sources.values()]

    # -- queue lifecycle -----------------------------------------------------
    def add_task(
        self, title: str, source: str, filename: str, *,
        media_kind: str = "movie", max_bytes: int = 0, schedule: str = "anytime",
        quality: str = "1080p",
    ) -> AcquisitionTask:
        source_id = str(source or "").strip()
        if source_id not in self.sources:
            raise ValueError("Source is not an approved local import source")
        clean_name = _safe_basename(filename)
        if not clean_name:
            raise ValueError("A safe filename is required")
        ext = os.path.splitext(clean_name)[1].lower()
        if ext not in ALLOWED_EXTENSIONS:
            raise ValueError("Unsupported media file type")
        quality_key = str(quality or "1080p").strip().lower()
        if quality_key == "4k":
            quality_key = "4k"
        elif quality_key in ("720p", "1080p"):
            pass
        else:
            quality_key = "1080p"
        now = time.time()
        seq = len(self.tasks) + 1
        task_id = f"task-{int(now * 1000)}-{seq}"
        while task_id in self.tasks:
            seq += 1
            task_id = f"task-{int(now * 1000)}-{seq}"
        task = AcquisitionTask(
            task_id=task_id,
            title=str(title or os.path.splitext(clean_name)[0]).strip()[:200],
            source=source_id,
            filename=clean_name,
            media_kind="episode" if str(media_kind).lower() == "episode" else "movie",
            status="awaiting_approval",
            max_bytes=max(0, int(max_bytes or 0)),
            schedule="overnight" if str(schedule).lower() == "overnight" else "anytime",
            quality=quality_key,
            created=now,
            updated=now,
        )
        self.tasks[task_id] = task
        self.save()
        return task

    def get(self, task_id: str) -> Optional[AcquisitionTask]:
        return self.tasks.get(str(task_id or ""))

    def approve(self, task_id: str) -> bool:
        task = self.get(task_id)
        if task is None or task.status != "awaiting_approval":
            return False
        if task.source not in self.sources:
            task.error = "SOURCE NOT APPROVED"
            task.updated = time.time()
            self.save()
            return False
        task.status = "approved"
        task.error = ""
        task.updated = time.time()
        self.save()
        return True

    def pause(self, task_id: str) -> bool:
        task = self.get(task_id)
        if task is None or task.status not in ("downloading", "approved", "paused"):
            return False
        task.status = "paused"
        task.updated = time.time()
        self.save()
        return True

    def resume(self, task_id: str) -> bool:
        task = self.get(task_id)
        if task is None or task.status != "paused":
            return False
        task.status = "approved"
        task.error = ""
        task.updated = time.time()
        self.save()
        return True

    def cancel(self, task_id: str) -> bool:
        task = self.get(task_id)
        if task is None or task.status == "imported":
            return False
        task.status = "cancelled"
        task.error = ""
        task.updated = time.time()
        self._remove_staging(task)
        self.save()
        return True

    def retry(self, task_id: str) -> bool:
        """Return a failed, duplicate or cancelled task to the approved queue."""
        task = self.get(task_id)
        if task is None or task.status not in ("failed", "duplicate", "cancelled"):
            return False
        if task.source not in self.sources:
            task.error = "SOURCE NOT APPROVED"
            task.updated = time.time()
            self.save()
            return False
        task.status = "approved"
        task.error = ""
        task.progress = 0.0
        task.bytes_done = 0
        task.sha256 = ""
        task.verified = False
        task.started = 0.0
        task.imported_path = ""
        task.staging_name = ""
        task.updated = time.time()
        self.save()
        return True

    def fail(self, task_id: str, error: str) -> str:
        task = self.get(task_id)
        if task is None:
            return "missing"
        return self._fail(task, str(error or "FAILED")[:120])

    def _remove_staging(self, task: AcquisitionTask) -> None:
        if not task.staging_name:
            return
        path = os.path.abspath(os.path.join(self.staging_dir, os.path.basename(task.staging_name)))
        staging_root = os.path.abspath(self.staging_dir)
        if os.path.commonpath([path, staging_root]) != staging_root:
            return
        try:
            if os.path.isfile(path):
                os.remove(path)
        except OSError:
            pass
        task.staging_name = ""

    def in_overnight_window(self, hour: Optional[int] = None) -> bool:
        hour = int(time.localtime().tm_hour if hour is None else hour) % 24
        start, end = self.overnight_start, self.overnight_end
        if start == end:
            return True
        if start < end:
            return start <= hour < end
        return hour >= start or hour < end

    def _existing_hashes(self) -> Dict[str, str]:
        return {
            task.sha256: task.task_id
            for task in self.tasks.values()
            if task.status == "imported" and task.sha256 and task.imported_path
        }

    def process(
        self,
        task_id: str,
        *,
        library_dir: str,
        catalog_refresh: Optional[Callable[[str], Any]] = None,
        metadata_lookup: Optional[Callable[[AcquisitionTask, str], Any]] = None,
        now_hour: Optional[int] = None,
        library_bytes: Optional[int] = None,
        chunk_bytes: int = DEFAULT_CHUNK_BYTES,
    ) -> str:
        """Validate and import one approved completed file; return its status."""
        task = self.get(task_id)
        if task is None:
            return "missing"
        if task.status not in ("approved", "paused"):
            return task.status
        source = self.sources.get(task.source)
        if source is None:
            task.status = "failed"
            task.error = "SOURCE NOT APPROVED"
            task.updated = time.time()
            self.save()
            return task.status
        if task.schedule == "overnight" and not self.in_overnight_window(now_hour):
            task.error = "QUEUED FOR OVERNIGHT WINDOW"
            task.updated = time.time()
            self.save()
            return task.status
        candidate_name = _safe_basename(task.filename)
        if not candidate_name or not _is_complete_name(candidate_name):
            task.status = "failed"
            task.error = "INCOMPLETE OR UNSAFE FILE"
            task.updated = time.time()
            self.save()
            return task.status
        candidate = os.path.join(source["inbox_dir"], candidate_name)
        if not os.path.isfile(candidate):
            task.status = "failed"
            task.error = "AUTHORIZED FILE NOT FOUND"
            task.updated = time.time()
            self.save()
            return task.status
        try:
            size = int(os.path.getsize(candidate))
        except OSError:
            size = 0
        if size <= 0:
            task.status = "failed"
            task.error = "EMPTY FILE"
            task.updated = time.time()
            self.save()
            return task.status
        task.size = size
        if task.max_bytes > 0 and size > task.max_bytes:
            task.status = "failed"
            task.error = "EXCEEDS TASK SIZE LIMIT"
            task.updated = time.time()
            self.save()
            return task.status
        if not os.path.isdir(library_dir):
            task.status = "failed"
            task.error = "LIBRARY DIR UNAVAILABLE"
            task.updated = time.time()
            self.save()
            return task.status
        try:
            os.makedirs(self.staging_dir, mode=0o700, exist_ok=True)
        except OSError:
            task.status = "failed"
            task.error = "STAGING DIR UNAVAILABLE"
            task.updated = time.time()
            self.save()
            return task.status
        # Incomplete files stay outside the active library, and atomic
        # promotion into the library requires the same filesystem.
        try:
            same_device = os.stat(self.staging_dir).st_dev == os.stat(library_dir).st_dev
        except OSError:
            same_device = False
        if not same_device:
            task.status = "failed"
            task.error = "STAGING MUST BE ON LIBRARY FILESYSTEM"
            task.updated = time.time()
            self.save()
            return task.status
        usage = int(library_bytes) if library_bytes is not None else _dir_size(library_dir)
        if self.max_storage_bytes > 0 and usage + size > self.max_storage_bytes:
            task.status = "failed"
            task.error = "STORAGE LIMIT REACHED"
            task.updated = time.time()
            self.save()
            return task.status

        staging_name = f"{task.task_id}{STAGING_SUFFIX}"
        staging_path = os.path.join(self.staging_dir, staging_name)
        task.staging_name = staging_name
        task.status = "downloading"
        task.bytes_done = 0
        task.progress = 0.0
        task.error = ""
        task.started = time.time()
        task.verified = False
        task.updated = time.time()
        self.save()
        digest = hashlib.sha256()
        started = time.monotonic()
        stop_reason = ""
        try:
            with open(candidate, "rb") as src, open(staging_path, "wb") as dst:
                while True:
                    current = self.get(task_id) or task
                    if current.status == "cancelled":
                        stop_reason = "cancelled"
                        break
                    if current.status == "paused":
                        stop_reason = "paused"
                        break
                    chunk = src.read(max(1024, int(chunk_bytes)))
                    if not chunk:
                        break
                    dst.write(chunk)
                    digest.update(chunk)
                    task.bytes_done += len(chunk)
                    task.progress = min(1.0, task.bytes_done / max(1, size))
                    task.updated = time.time()
                    self.save()
                    if self.max_bandwidth_kbps > 0:
                        expected = task.bytes_done / (self.max_bandwidth_kbps * 1024.0 / 8.0)
                        delay = expected - (time.monotonic() - started)
                        if delay > 0:
                            time.sleep(min(delay, 0.25))
                dst.flush()
                try:
                    os.fsync(dst.fileno())
                except OSError:
                    pass
        except OSError:
            stop_reason = "io-error"
        if stop_reason == "cancelled":
            self._remove_staging(task)
            task.status = "cancelled"
            task.updated = time.time()
            self.save()
            return task.status
        if stop_reason == "paused":
            task.status = "paused"
            task.updated = time.time()
            self.save()
            return task.status
        if stop_reason:
            self._remove_staging(task)
            task.status = "failed"
            task.error = "COPY FAILED"
            task.updated = time.time()
            self.save()
            return task.status

        # Validate the staged file before it can enter the active library.
        try:
            staged_size = os.path.getsize(staging_path)
        except OSError:
            staged_size = -1
        if staged_size != size:
            self._remove_staging(task)
            task.status = "failed"
            task.error = "VALIDATION FAILED - SIZE MISMATCH"
            task.updated = time.time()
            self.save()
            return task.status
        task.sha256 = digest.hexdigest()
        task.verified = True
        duplicates = self._existing_hashes()
        if task.sha256 in duplicates and duplicates[task.sha256] != task.task_id:
            self._remove_staging(task)
            task.status = "duplicate"
            task.error = "DUPLICATE OF AUTHORIZED LIBRARY ITEM"
            task.updated = time.time()
            self.save()
            return task.status
        dest_name = candidate_name
        dest_path = os.path.join(library_dir, dest_name)
        if os.path.exists(dest_path):
            self._remove_staging(task)
            task.status = "duplicate"
            task.error = "DESTINATION ALREADY EXISTS - NOT OVERWRITTEN"
            task.updated = time.time()
            self.save()
            return task.status
        try:
            # Atomic move: incomplete content never exists inside the library
            # and an existing destination is never overwritten.
            os.link(staging_path, dest_path)
            os.remove(staging_path)
        except FileExistsError:
            self._remove_staging(task)
            task.status = "duplicate"
            task.error = "DESTINATION ALREADY EXISTS - NOT OVERWRITTEN"
            task.updated = time.time()
            self.save()
            return task.status
        except OSError:
            try:
                if os.path.exists(dest_path) and os.path.exists(staging_path):
                    return self._fail(task, "IMPORT FAILED")
                os.rename(staging_path, dest_path)
            except OSError:
                return self._fail(task, "IMPORT FAILED")
        task.staging_name = ""
        task.status = "imported"
        task.progress = 1.0
        task.bytes_done = size
        task.imported_path = dest_path
        task.error = ""
        task.updated = time.time()
        self.save()
        if metadata_lookup is not None:
            try:
                metadata_lookup(task, dest_path)
            except Exception:
                pass
        if catalog_refresh is not None:
            try:
                catalog_refresh(dest_path)
            except Exception:
                task.error = "IMPORTED - CATALOG REFRESH FAILED"
                task.updated = time.time()
                self.save()
        return task.status

    def _fail(self, task: AcquisitionTask, error: str) -> str:
        self._remove_staging(task)
        task.status = "failed"
        task.error = error
        task.updated = time.time()
        self.save()
        return task.status

    def process_pending(
        self, *, library_dir: str,
        catalog_refresh: Optional[Callable[[str], Any]] = None,
        metadata_lookup: Optional[Callable[[AcquisitionTask, str], Any]] = None,
        now_hour: Optional[int] = None,
        library_bytes: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        results: List[Dict[str, Any]] = []
        for task in list(self.tasks.values()):
            if task.status != "approved":
                continue
            status = self.process(
                task.task_id, library_dir=library_dir,
                catalog_refresh=catalog_refresh, metadata_lookup=metadata_lookup,
                now_hour=now_hour, library_bytes=library_bytes,
            )
            results.append({"task_id": task.task_id, "status": status, "error": task.error})
        return results

    def active_jobs(self) -> List[AcquisitionTask]:
        return [t for t in self.tasks.values() if t.status in ("awaiting_approval", "approved", "downloading", "paused")]

    def snapshot(self) -> List[Dict[str, Any]]:
        order = {"downloading": 0, "paused": 1, "approved": 2, "awaiting_approval": 3, "failed": 4, "duplicate": 5, "cancelled": 6, "imported": 7}
        tasks = sorted(self.tasks.values(), key=lambda t: (order.get(t.status, 9), -t.updated, t.title.lower()))
        return [task.to_public() for task in tasks]


__all__ = [
    "ALLOWED_EXTENSIONS",
    "AcquisitionQueue",
    "AcquisitionTask",
    "default_acquisition_dir",
    "default_sources_path",
]

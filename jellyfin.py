"""Optional read-only Jellyfin integration for MattFlix.

Jellyfin is a complementary backend, never a replacement for the working
MiniDLNA service on R510.  This client reuses existing media files through
read-only mounts and does not duplicate, rename, move or delete anything.
Credentials are kept only in a private 0600 config file and are never logged.
No network call is made unless explicitly configured and invoked.
"""

from __future__ import annotations

import dataclasses
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

DEFAULT_TIMEOUT = 8.0


def default_jellyfin_config_path() -> str:
    override = os.environ.get("CATFLIX_JELLYFIN_CONFIG") or os.environ.get("MATTFLIX_JELLYFIN_CONFIG")
    if override:
        return os.path.abspath(override)
    return os.path.join(os.path.expanduser("~"), ".config", "catflix", "jellyfin.json")


@dataclasses.dataclass
class JellyfinConfig:
    base_url: str = ""
    api_key: str = ""
    user_id: str = ""
    device_id: str = "mattflix"
    timeout: float = DEFAULT_TIMEOUT
    read_only: bool = True

    @property
    def configured(self) -> bool:
        return bool(self.base_url and (self.api_key or self.user_id))

    def public_dict(self) -> Dict[str, Any]:
        """Never include api_key or user_id values."""
        return {
            "base_url": self.base_url,
            "configured": self.configured,
            "has_api_key": bool(self.api_key),
            "has_user_id": bool(self.user_id),
            "read_only": self.read_only,
        }

    @classmethod
    def load(cls, path: Optional[str] = None) -> "JellyfinConfig":
        try:
            with open(path or default_jellyfin_config_path(), "r", encoding="utf-8") as handle:
                raw = json.load(handle)
        except (OSError, ValueError, TypeError):
            return cls()
        if not isinstance(raw, Mapping):
            return cls()
        try:
            timeout = max(1.0, min(30.0, float(raw.get("timeout") or DEFAULT_TIMEOUT)))
        except (TypeError, ValueError):
            timeout = DEFAULT_TIMEOUT
        base = str(raw.get("base_url") or "").strip().rstrip("/")
        return cls(
            base_url=base,
            api_key=str(raw.get("api_key") or "").strip(),
            user_id=str(raw.get("user_id") or "").strip(),
            device_id=str(raw.get("device_id") or "mattflix").strip()[:80],
            timeout=timeout,
            read_only=bool(raw.get("read_only", True)),
        )

    def save(self, path: Optional[str] = None) -> bool:
        target = os.path.abspath(path or default_jellyfin_config_path())
        try:
            parent = os.path.dirname(target)
            if parent:
                os.makedirs(parent, mode=0o700, exist_ok=True)
            tmp = f"{target}.tmp.{os.getpid()}"
            with open(tmp, "w", encoding="utf-8") as handle:
                json.dump({
                    "base_url": self.base_url, "api_key": self.api_key,
                    "user_id": self.user_id, "device_id": self.device_id,
                    "timeout": self.timeout, "read_only": True,
                }, handle, indent=2, sort_keys=True)
                handle.write("\n")
            try:
                os.chmod(tmp, 0o600)
            except OSError:
                pass
            os.replace(tmp, target)
            return True
        except OSError:
            return False


class JellyfinClient:
    """Small read-only Jellyfin API client with injectable transport."""

    def __init__(
        self,
        config: Optional[JellyfinConfig] = None,
        *,
        transport: Optional[Callable[[str, str, Mapping[str, str], Optional[bytes]], Any]] = None,
        config_path: Optional[str] = None,
    ) -> None:
        self.config = config if config is not None else JellyfinConfig.load(config_path)
        self.transport = transport

    @property
    def configured(self) -> bool:
        return self.config.configured

    def _headers(self) -> Dict[str, str]:
        headers = {
            "Accept": "application/json",
            "User-Agent": "MattFlix/2.6 (optional Jellyfin reader)",
            "X-Emby-Client": "MattFlix",
            "X-Emby-Device-Id": self.config.device_id,
        }
        if self.config.api_key:
            headers["X-Emby-Token"] = self.config.api_key
        return headers

    def request(self, path: str, *, method: str = "GET", params: Optional[Mapping[str, Any]] = None) -> Any:
        """Perform a read-only GET; any mutation method is refused."""
        if str(method).upper() != "GET":
            raise ValueError("Jellyfin integration is read-only")
        if not self.config.base_url:
            raise RuntimeError("Jellyfin is not configured")
        query = ""
        if params:
            clean = {k: v for k, v in params.items() if v is not None}
            query = "?" + urllib.parse.urlencode(clean, doseq=True)
        url = self.config.base_url.rstrip("/") + "/" + path.lstrip("/") + query
        headers = self._headers()
        if self.transport is not None:
            return self.transport(method, url, headers, None)
        request = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(request, timeout=self.config.timeout) as response:
                body = response.read()
                content_type = response.headers.get("Content-Type", "")
                if "json" in content_type.lower() or body[:1] in (b"{", b"["):
                    return json.loads(body.decode("utf-8", "replace"))
                return body
        except (urllib.error.URLError, OSError, ValueError) as exc:
            raise RuntimeError(f"Jellyfin request failed: {type(exc).__name__}") from exc

    # -- read-only catalog methods ------------------------------------------
    def health(self) -> Dict[str, Any]:
        if not self.configured:
            return {"available": False, "reason": "JELLYFIN NOT CONFIGURED"}
        try:
            info = self.request("/System/Info/Public")
        except Exception as exc:
            return {"available": False, "reason": str(exc)}
        if not isinstance(info, Mapping):
            return {"available": False, "reason": "UNEXPECTED JELLYFIN RESPONSE"}
        return {
            "available": True,
            "server_name": str(info.get("ServerName") or "Jellyfin"),
            "version": str(info.get("Version") or ""),
        }

    def libraries(self) -> List[Dict[str, Any]]:
        data = self.request("/Library/MediaFolders") if self.configured else {"Items": []}
        items = data.get("Items") if isinstance(data, Mapping) else []
        return [
            {"id": str(item.get("Id") or ""), "name": str(item.get("Name") or "Library"), "type": str(item.get("CollectionType") or "")}
            for item in (items or []) if isinstance(item, Mapping) and item.get("Id")
        ]

    def catalog(self, *, item_types: Sequence[str] = ("Movie", "Series"), limit: int = 120) -> List[Dict[str, Any]]:
        if not self.configured:
            return []
        data = self.request("/Items", params={
            "Recursive": "true",
            "IncludeItemTypes": ",".join(item_types),
            "Fields": "Overview,Genres,ProductionYear,RunTimeTicks,PrimaryImageAspectRatio",
            "Limit": max(1, min(500, int(limit))),
        })
        items = data.get("Items") if isinstance(data, Mapping) else []
        rows: List[Dict[str, Any]] = []
        for item in items or []:
            if not isinstance(item, Mapping):
                continue
            rows.append(self._normalize_item(item))
        return rows

    def seasons(self, series_id: str) -> List[Dict[str, Any]]:
        if not self.configured or not series_id:
            return []
        data = self.request(f"/Shows/{urllib.parse.quote(str(series_id), safe='')}/Seasons", params={"UserId": self.config.user_id or None})
        items = data.get("Items") if isinstance(data, Mapping) else []
        return [self._normalize_item(item) for item in (items or []) if isinstance(item, Mapping)]

    def episodes(self, series_id: str, *, season_id: str = "") -> List[Dict[str, Any]]:
        if not self.configured or not series_id:
            return []
        params = {"UserId": self.config.user_id or None, "SeasonId": season_id or None, "Fields": "Overview,Genres"}
        data = self.request(f"/Shows/{urllib.parse.quote(str(series_id), safe='')}/Episodes", params=params)
        items = data.get("Items") if isinstance(data, Mapping) else []
        rows = [self._normalize_item(item) for item in (items or []) if isinstance(item, Mapping)]
        rows.sort(key=lambda r: (int(r.get("season") or 0), int(r.get("episode") or 0), r.get("name") or ""))
        return rows

    def resume_items(self) -> List[Dict[str, Any]]:
        if not self.configured or not self.config.user_id:
            return []
        data = self.request(f"/Users/{urllib.parse.quote(self.config.user_id, safe='')}/Items/Resume", params={"Limit": 30})
        items = data.get("Items") if isinstance(data, Mapping) else []
        return [self._normalize_item(item) for item in (items or []) if isinstance(item, Mapping)]

    def recently_added(self, limit: int = 30) -> List[Dict[str, Any]]:
        if not self.configured or not self.config.user_id:
            return []
        data = self.request(f"/Users/{urllib.parse.quote(self.config.user_id, safe='')}/Items/Latest", params={"Limit": max(1, min(100, int(limit)))})
        items = data if isinstance(data, list) else (data.get("Items") if isinstance(data, Mapping) else [])
        return [self._normalize_item(item) for item in (items or []) if isinstance(item, Mapping)]

    def sessions(self) -> List[Dict[str, Any]]:
        if not self.configured:
            return []
        data = self.request("/Sessions")
        items = data if isinstance(data, list) else []
        rows: List[Dict[str, Any]] = []
        for session in items:
            if not isinstance(session, Mapping):
                continue
            rows.append({
                "id": str(session.get("Id") or ""),
                "device_name": str(session.get("DeviceName") or "Unknown device"),
                "client": str(session.get("Client") or ""),
                "user_name": str(session.get("UserName") or ""),
                "now_playing": str((session.get("NowPlayingItem") or {}).get("Name") or "") if isinstance(session.get("NowPlayingItem"), Mapping) else "",
                "position_ticks": int(session.get("PlayState", {}).get("PositionTicks") or 0) if isinstance(session.get("PlayState"), Mapping) else 0,
            })
        return rows

    def artwork_url(self, item_id: str, *, kind: str = "Primary", max_width: int = 600) -> str:
        if not self.config.base_url or not item_id:
            return ""
        return (
            self.config.base_url.rstrip("/") + f"/Items/{urllib.parse.quote(str(item_id), safe='')}/Images/{kind}"
            + f"?maxWidth={int(max_width)}&tag=0"
        )

    def direct_play_stream_url(self, item_id: str, *, media_source_id: str = "") -> str:
        """Return a direct-play URL for an authorized item (no server transcode)."""
        if not self.config.base_url or not item_id:
            return ""
        params = {
            "static": "true",
            "api_key": self.config.api_key,
            "MediaSourceId": media_source_id or None,
            "DeviceId": self.config.device_id,
        }
        clean = {k: v for k, v in params.items() if v}
        return self.config.base_url.rstrip("/") + f"/Videos/{urllib.parse.quote(str(item_id), safe='')}/stream?" + urllib.parse.urlencode(clean)

    @staticmethod
    def _normalize_item(item: Mapping[str, Any]) -> Dict[str, Any]:
        provider_ids = item.get("ProviderIds") if isinstance(item.get("ProviderIds"), Mapping) else {}
        ticks = item.get("RunTimeTicks")
        try:
            runtime_seconds = max(0, int(ticks or 0) // 10_000_000)
        except (TypeError, ValueError):
            runtime_seconds = 0
        return {
            "id": str(item.get("Id") or ""),
            "name": str(item.get("Name") or "Untitled"),
            "type": str(item.get("Type") or ""),
            "overview": str(item.get("Overview") or ""),
            "genres": [str(g) for g in (item.get("Genres") or []) if isinstance(g, (str, int))],
            "year": int(item.get("ProductionYear") or 0) if str(item.get("ProductionYear") or "").isdigit() else 0,
            "series_id": str(item.get("SeriesId") or ""),
            "series_name": str(item.get("SeriesName") or ""),
            "season": int(item.get("ParentIndexNumber") or item.get("SeasonNumber") or 0) if str(item.get("ParentIndexNumber") or "").isdigit() else 0,
            "episode": int(item.get("IndexNumber") or 0) if str(item.get("IndexNumber") or "").isdigit() else 0,
            "runtime_seconds": runtime_seconds,
            "tmdb_id": str(provider_ids.get("Tmdb") or ""),
            "imdb_id": str(provider_ids.get("Imdb") or ""),
            "image_tag": str(item.get("ImageTags", {}).get("Primary") or "") if isinstance(item.get("ImageTags"), Mapping) else "",
            "media_source_id": str((item.get("MediaSources") or [{}])[0].get("Id") or "") if isinstance(item.get("MediaSources"), list) and item.get("MediaSources") and isinstance(item.get("MediaSources")[0], Mapping) else "",
            "path": str(item.get("Path") or ""),
        }


# Proposed optional Jellyfin deployment note for owner review (not installed).
JELLYFIN_FIT_ASSESSMENT = {
    "host": "R510 (dual Intel Xeon E5620, 16 threads reported, existing Docker)",
    "storage": "6.8 TB pool, about 5.6 TB available; reuse existing library via read-only mount",
    "transcoding": "No hardware iGPU transcode; software transcode is CPU-limited; prefer direct play and low concurrent transcodes",
    "complementary": "Keep working MiniDLNA container untouched; run Jellyfin only after owner approval, bind to localhost/LAN only, never public",
    "proposed_limits": {"cpus": 2.0, "memory": "2g", "read_only_media_mount": True, "max_concurrent_video_transcodes": 1},
    "install_status": "NOT INSTALLED - PROPOSAL ONLY",
}


__all__ = ["JELLYFIN_FIT_ASSESSMENT", "JellyfinClient", "JellyfinConfig", "default_jellyfin_config_path"]

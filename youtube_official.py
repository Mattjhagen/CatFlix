"""Milestone 6: reusable official YouTube URL handler.

Normalizes only official YouTube viewing pages.  MattFlix never extracts
manifests, proxies video, mirrors pages, skips ads or bypasses provider
restrictions.  The handler is shared by the optional YouTube app, movie
trailers, Aviation, News and public-broadcast links.
"""

from __future__ import annotations

import dataclasses
import re
import urllib.parse
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

YOUTUBE_VIEW_BASE = "https://www.youtube.com"
YOUTUBE_EMBED_BASE = "https://www.youtube.com/embed"
YOUTUBE_OFFICIAL_HOSTS = frozenset({
    "youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com",
    "youtu.be", "www.youtu.be",
})
YOUTUBE_NOCOOKIE_HOSTS = frozenset({"www.youtube-nocookie.com", "youtube-nocookie.com"})
YOUTUBE_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,20}$")
YOUTUBE_PLAYLIST_ID_RE = re.compile(r"^[A-Za-z0-9_-]{2,64}$")
YOUTUBE_CHANNEL_ID_RE = re.compile(r"^UC[A-Za-z0-9_-]{10,40}$")
YOUTUBE_HANDLE_RE = re.compile(r"^@[A-Za-z0-9_.-]{1,100}$")
YOUTUBE_CHANNEL_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")
YOUTUBE_CHANNEL_SUFFIXES = frozenset({"", "streams", "videos", "live", "featured", "playlists", "shorts"})
CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")

# Official provider pages used by the YouTube quick-links tab and MattFlix
# integrations.  These are ordinary YouTube channel/stream listings, not
# guaranteed continuous streams and never direct manifest URLs.
PROVIDER_LINKS: Tuple[Dict[str, str], ...] = (
    {
        "provider": "aviation", "title": "Flightradar24 · Streams",
        "url": "https://www.youtube.com/@Flightradar24DotCom/streams",
        "description": "Official Flightradar24 channel streams page. Individual feeds may be offline; not a direct stream URL.",
    },
    {
        "provider": "aviation", "title": "NASA · Official Channel",
        "url": "https://www.youtube.com/@NASA",
        "description": "Official NASA channel page. Live events depend on NASA's schedule.",
    },
    {
        "provider": "news", "title": "PBS NewsHour · Official Channel",
        "url": "https://www.youtube.com/@PBSNewsHour",
        "description": "Official PBS NewsHour channel page. Normal YouTube playback and ads apply.",
    },
    {
        "provider": "news", "title": "Associated Press · Official Channel",
        "url": "https://www.youtube.com/@AssociatedPress",
        "description": "Official Associated Press channel page. Normal YouTube playback and ads apply.",
    },
    {
        "provider": "public", "title": "Nebraska Public Media · Official Channel",
        "url": "https://www.youtube.com/@NebraskaPublicMedia",
        "description": "Official Nebraska Public Media channel page. Broadcast availability depends on the provider.",
    },
)


@dataclasses.dataclass(frozen=True)
class YouTubeTarget:
    """One validated official YouTube destination."""

    kind: str  # home | video | shorts | live | playlist | channel | search | embed
    url: str
    video_id: str = ""
    playlist_id: str = ""
    channel: str = ""
    query: str = ""
    is_live: bool = False
    embed_url: str = ""
    label: str = ""


def normalize_search_query(value: Any, limit: int = 120) -> str:
    text = CONTROL_RE.sub("", str(value or ""))
    return " ".join(text.replace("\r", " ").replace("\n", " ").split())[:limit]


def youtube_watch_url(video_id: str) -> str:
    clean = str(video_id or "").strip()
    if not YOUTUBE_VIDEO_ID_RE.match(clean):
        return ""
    return f"{YOUTUBE_VIEW_BASE}/watch?v={clean}"


def youtube_embed_url(video_id: str) -> str:
    clean = str(video_id or "").strip()
    if not YOUTUBE_VIDEO_ID_RE.match(clean):
        return ""
    return f"{YOUTUBE_EMBED_BASE}/{clean}"


def youtube_shorts_url(video_id: str) -> str:
    clean = str(video_id or "").strip()
    if not YOUTUBE_VIDEO_ID_RE.match(clean):
        return ""
    return f"{YOUTUBE_VIEW_BASE}/shorts/{clean}"


def youtube_playlist_url(playlist_id: str) -> str:
    clean = str(playlist_id or "").strip()
    if not YOUTUBE_PLAYLIST_ID_RE.match(clean):
        return ""
    return f"{YOUTUBE_VIEW_BASE}/playlist?list={urllib.parse.quote(clean, safe='')}"


def youtube_playlist_embed_url(playlist_id: str) -> str:
    clean = str(playlist_id or "").strip()
    if not YOUTUBE_PLAYLIST_ID_RE.match(clean):
        return ""
    return f"{YOUTUBE_EMBED_BASE}/videoseries?list={urllib.parse.quote(clean, safe='')}"


def youtube_search_url(query: str, *, live: bool = False) -> str:
    clean = normalize_search_query(query)
    if not clean:
        return f"{YOUTUBE_VIEW_BASE}/"
    suffix = " live" if live else ""
    return f"{YOUTUBE_VIEW_BASE}/results?search_query={urllib.parse.quote(clean + suffix, safe='')}"


def youtube_channel_url(handle_or_path: str) -> str:
    """Build an official channel URL from an @handle, UC id or channel path."""
    raw = str(handle_or_path or "").strip().strip("/")
    if not raw:
        return ""
    if raw.startswith("@"):
        handle = raw.split("/", 1)[0]
        if not YOUTUBE_HANDLE_RE.match(handle):
            return ""
        suffix = raw.split("/", 1)[1] if "/" in raw else ""
        if suffix and suffix not in YOUTUBE_CHANNEL_SUFFIXES:
            return ""
        return f"{YOUTUBE_VIEW_BASE}/{handle}" + (f"/{suffix}" if suffix else "")
    if raw.startswith("channel/"):
        cid = raw.split("/", 1)[1].split("/", 1)[0]
        if not YOUTUBE_CHANNEL_ID_RE.match(cid):
            return ""
        suffix = raw.split("/", 2)[2] if raw.count("/") >= 2 else ""
        if suffix and suffix not in YOUTUBE_CHANNEL_SUFFIXES:
            return ""
        return f"{YOUTUBE_VIEW_BASE}/channel/{cid}" + (f"/{suffix}" if suffix else "")
    for prefix in ("c/", "user/"):
        if raw.startswith(prefix):
            name = raw.split("/", 1)[1].split("/", 1)[0]
            if not YOUTUBE_CHANNEL_NAME_RE.match(name):
                return ""
            return f"{YOUTUBE_VIEW_BASE}/{prefix}{name}"
    if YOUTUBE_CHANNEL_ID_RE.match(raw):
        return f"{YOUTUBE_VIEW_BASE}/channel/{raw}"
    return ""


def _reject_reason(raw: str) -> bool:
    """Return True when a raw URL must be rejected before parsing."""
    text = str(raw or "").strip()
    if not text or len(text) > 2000 or CONTROL_RE.search(text):
        return True
    if text.startswith("//") or "\\" in text:
        return True
    lowered = text.lower()
    if lowered.startswith(("javascript:", "data:", "file:", "ftp:")):
        return True
    return False


def parse_youtube_target(raw_url: Any, *, allow_embed: bool = True) -> Optional[YouTubeTarget]:
    """Normalize one official YouTube URL, or return None when invalid/unsupported."""
    raw = str(raw_url or "").strip()
    if _reject_reason(raw):
        return None
    if "://" not in raw:
        # Accept bare official host/path only; do not guess plain words.
        host_guess = raw.split("/", 1)[0].lower()
        if host_guess not in YOUTUBE_OFFICIAL_HOSTS and host_guess not in YOUTUBE_NOCOOKIE_HOSTS:
            return None
        raw = "https://" + raw
    try:
        parsed = urllib.parse.urlsplit(raw)
    except ValueError:
        return None
    if parsed.scheme.lower() not in ("http", "https"):
        return None
    if parsed.username or parsed.password or parsed.port not in (None, 80, 443):
        return None
    host = (parsed.hostname or "").lower()
    is_official = host in YOUTUBE_OFFICIAL_HOSTS
    is_nocookie = host in YOUTUBE_NOCOOKIE_HOSTS
    if not is_official and not (allow_embed and is_nocookie):
        return None
    path = parsed.path or "/"
    segments = [urllib.parse.unquote(part) for part in path.split("/") if part]
    query = urllib.parse.parse_qs(parsed.query or "", keep_blank_values=False)

    if host in ("youtu.be", "www.youtu.be"):
        if not segments:
            return None
        vid = segments[0]
        if not YOUTUBE_VIDEO_ID_RE.match(vid) or len(segments) > 1:
            return None
        return YouTubeTarget(
            kind="video", url=youtube_watch_url(vid), video_id=vid,
            embed_url=youtube_embed_url(vid), label="VIDEO",
        )

    if is_nocookie:
        if len(segments) == 2 and segments[0] == "embed" and YOUTUBE_VIDEO_ID_RE.match(segments[1]):
            vid = segments[1]
            return YouTubeTarget(
                kind="embed", url=youtube_watch_url(vid), video_id=vid,
                embed_url=youtube_embed_url(vid), label="VIDEO",
            )
        if len(segments) == 3 and segments[0] == "embed" and segments[1] == "videoseries":
            pid = (query.get("list") or [""])[0]
            if not YOUTUBE_PLAYLIST_ID_RE.match(pid):
                return None
            return YouTubeTarget(
                kind="playlist", url=youtube_playlist_url(pid), playlist_id=pid,
                embed_url=youtube_playlist_embed_url(pid), label="PLAYLIST",
            )
        return None

    if not segments:
        return YouTubeTarget(kind="home", url=f"{YOUTUBE_VIEW_BASE}/", label="YOUTUBE")

    head = segments[0].lower()
    if head == "watch":
        vid = (query.get("v") or [""])[0]
        if not YOUTUBE_VIDEO_ID_RE.match(vid):
            return None
        raw_playlist = (query.get("list") or [""])[0]
        if raw_playlist and not YOUTUBE_PLAYLIST_ID_RE.match(raw_playlist):
            return None
        playlist = raw_playlist
        url = youtube_watch_url(vid) + (f"&list={urllib.parse.quote(playlist, safe='')}" if playlist else "")
        return YouTubeTarget(
            kind="video", url=url, video_id=vid, playlist_id=playlist,
            embed_url=youtube_embed_url(vid), label="VIDEO",
        )
    if head in ("shorts", "live", "embed"):
        if len(segments) != 2 or not YOUTUBE_VIDEO_ID_RE.match(segments[1]):
            return None
        vid = segments[1]
        is_live = head == "live"
        kind = "live" if is_live else ("embed" if head == "embed" else "shorts")
        url = youtube_watch_url(vid) if (head in ("live", "embed")) else youtube_shorts_url(vid)
        return YouTubeTarget(
            kind=kind, url=url, video_id=vid, is_live=is_live,
            embed_url=youtube_embed_url(vid), label="LIVE" if is_live else ("SHORTS" if kind == "shorts" else "VIDEO"),
        )
    if head == "playlist":
        pid = (query.get("list") or [""])[0]
        if not YOUTUBE_PLAYLIST_ID_RE.match(pid):
            return None
        return YouTubeTarget(
            kind="playlist", url=youtube_playlist_url(pid), playlist_id=pid,
            embed_url=youtube_playlist_embed_url(pid), label="PLAYLIST",
        )
    if head == "results":
        raw_query = (query.get("search_query") or [""])[0]
        clean = normalize_search_query(raw_query)
        if not clean:
            return None
        return YouTubeTarget(kind="search", url=youtube_search_url(clean), query=clean, label="SEARCH")
    if head == "feed":
        if len(segments) != 2:
            return None
        page = segments[1].lower()
        if page not in ("subscriptions", "playlists", "library", "trending"):
            return None
        return YouTubeTarget(kind="feed", url=f"{YOUTUBE_VIEW_BASE}/feed/{page}", label="YOUTUBE FEED")
    if head in ("channel", "c", "user") or head.startswith("@"):
        suffix = ""
        if head.startswith("@"):
            if not YOUTUBE_HANDLE_RE.match(segments[0]):
                return None
            if len(segments) > 2:
                return None
            suffix = (segments[1] if len(segments) == 2 else "")
            if suffix and suffix not in YOUTUBE_CHANNEL_SUFFIXES:
                return None
            url = f"{YOUTUBE_VIEW_BASE}/{segments[0]}" + (f"/{suffix}" if suffix else "")
            return YouTubeTarget(kind="channel", url=url, channel=segments[0], label="CHANNEL")
        if len(segments) < 2 or len(segments) > 3:
            return None
        suffix = segments[2] if len(segments) == 3 else ""
        if suffix and suffix not in YOUTUBE_CHANNEL_SUFFIXES:
            return None
        path_value = f"{segments[0].lower()}/{segments[1]}" + (f"/{suffix}" if suffix else "")
        built = youtube_channel_url(path_value)
        if not built:
            return None
        return YouTubeTarget(kind="channel", url=built, channel=path_value, label="CHANNEL")
    return None


def normalize_youtube_url(raw_url: Any) -> str:
    target = parse_youtube_target(raw_url)
    return target.url if target is not None else ""


def extract_youtube_urls(text: Any, limit: int = 8) -> List[YouTubeTarget]:
    """Extract validated official YouTube URLs from untrusted feed text."""
    raw = str(text or "")
    found: List[Tuple[int, str]] = []
    for match in re.finditer(r"https?://[^\s<>\"']+", raw):
        candidate = match.group(0).rstrip(".,;:)!?]}'\"")
        target = parse_youtube_target(candidate)
        if target is not None:
            found.append((match.start(), target.url))
    results: List[YouTubeTarget] = []
    seen = set()
    for _pos, url in sorted(found):
        if url in seen:
            continue
        seen.add(url)
        target = parse_youtube_target(url)
        if target is not None:
            results.append(target)
        if len(results) >= max(1, int(limit)):
            break
    return results


def first_valid_target(urls: Iterable[Any]) -> Optional[YouTubeTarget]:
    for url in urls:
        target = parse_youtube_target(url)
        if target is not None:
            return target
    return None


def provider_links(provider: Optional[str] = None) -> List[Dict[str, str]]:
    """Return official provider channel pages, optionally filtered by category."""
    result: List[Dict[str, str]] = []
    wanted = str(provider or "").strip().lower()
    for item in PROVIDER_LINKS:
        if wanted and item["provider"] != wanted:
            continue
        target = parse_youtube_target(item["url"])
        if target is None:
            continue
        entry = dict(item)
        entry["url"] = target.url
        entry["kind"] = target.kind
        result.append(entry)
    return result


__all__ = [
    "PROVIDER_LINKS",
    "YouTubeTarget",
    "extract_youtube_urls",
    "first_valid_target",
    "normalize_search_query",
    "normalize_youtube_url",
    "parse_youtube_target",
    "provider_links",
    "youtube_channel_url",
    "youtube_embed_url",
    "youtube_playlist_embed_url",
    "youtube_playlist_url",
    "youtube_search_url",
    "youtube_shorts_url",
    "youtube_watch_url",
]


YOUT_UBE_REDIRECT_BASE = "https://www.yout-ube.com"
YOUT_UBE_PLAYER_BASE = "https://yout-ube.mattjhagen.xyz/player.html"

YOUTUBE_PLAYBACK_PROVIDERS = ("yout-ube-redirect", "yout-ube-queue-player", "official-youtube")


def _safe_youtube_id(value: Any) -> str:
    clean = str(value or "").strip()
    return clean if YOUTUBE_VIDEO_ID_RE.match(clean) else ""


def _safe_playlist_id(value: Any) -> str:
    clean = str(value or "").strip()
    return clean if YOUTUBE_PLAYLIST_ID_RE.match(clean) else ""


def yout_ube_redirect_url(target: Any) -> str:
    """Convert a validated YouTube target using the yout-ube redirect rules."""
    if not isinstance(target, YouTubeTarget):
        return ""
    vid = _safe_youtube_id(getattr(target, "video_id", ""))
    pid = _safe_playlist_id(getattr(target, "playlist_id", ""))
    kind = str(getattr(target, "kind", "") or "").lower()
    if kind == "playlist" and pid and not vid:
        params = urllib.parse.urlencode({"list": pid})
        return f"{YOUT_UBE_REDIRECT_BASE}/embed/videoseries?{params}"
    if kind == "shorts" and vid:
        return f"{YOUT_UBE_REDIRECT_BASE}/shorts/{vid}"
    if kind == "live" and vid:
        return f"{YOUT_UBE_REDIRECT_BASE}/live/{vid}"
    if kind == "embed" and vid:
        return f"{YOUT_UBE_REDIRECT_BASE}/embed/{vid}"
    if vid:
        params = {"v": vid}
        if pid:
            params["list"] = pid
        return f"{YOUT_UBE_REDIRECT_BASE}/watch?{urllib.parse.urlencode(params)}"
    if pid:
        params = urllib.parse.urlencode({"list": pid})
        return f"{YOUT_UBE_REDIRECT_BASE}/embed/videoseries?{params}"
    return ""


def yout_ube_player_url(target: Any) -> str:
    """Build the hosted yout-ube queue-player URL for a validated target."""
    if not isinstance(target, YouTubeTarget):
        return ""
    vid = _safe_youtube_id(getattr(target, "video_id", ""))
    pid = _safe_playlist_id(getattr(target, "playlist_id", ""))
    params = {"autoplay": "1", "iv_load_policy": "3"}
    if pid and not vid:
        params["list"] = pid
        return f"{YOUT_UBE_PLAYER_BASE}?{urllib.parse.urlencode(params)}"
    if not vid:
        return ""
    params["v"] = vid
    if pid:
        params["list"] = pid
        params["loop"] = "1"
    else:
        params["loop"] = "0"
    return f"{YOUT_UBE_PLAYER_BASE}?{urllib.parse.urlencode(params)}"


def resolve_youtube_playback_url(target: Any, provider: str = "yout-ube-redirect") -> str:
    """Return the URL MattFlix should open for a YouTube target."""
    provider = str(provider or "").strip().lower()
    if provider in ("yout-ube-redirect", "redirect"):
        url = yout_ube_redirect_url(target)
        return url or (getattr(target, "url", "") if isinstance(target, YouTubeTarget) else "")
    if provider in ("yout-ube-queue-player", "queue-player", "player"):
        url = yout_ube_player_url(target)
        return url or (getattr(target, "url", "") if isinstance(target, YouTubeTarget) else "")
    if isinstance(target, YouTubeTarget):
        return str(getattr(target, "url", "") or "")
    return ""

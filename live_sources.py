"""Verified public live-television sources and metadata for MattFlix V2.5.

Every resolver below uses official public pages/APIs or explicitly authorized
public webcam embeds.  No resolver invents a stream URL, bypasses DRM or an
authentication/subscription gate, or presents a recording as a live stream.
When a source is unavailable, the resolver returns no source plus an honest
status for the channel's offline broadcast slate.

Verified source notes (checked 2026-12-27):
- CH 34 Capitol Live: US House Clerk HouseLive public API
  (``liveproxy-.../broadcastevents/YYYYMMDD``) supplies official HLS and
  WebVTT broadcaster captions only while ``isLiveBroadcast`` is true.  The
  US Senate floor webcast API supplies the official ``stv`` HLS playlist;
  its current filename is read from ``senate.gov/.../floor_schedule.json``.
- CH 35 Earth from Space: NASA+ public REST API supplies official live HLS
  (NASA+ and ISS/spacewalk events).  NASA's current ISS camera streams are
  YouTube-only; the resolver uses an official NASA HLS feed only and never
  extracts YouTube manifests or plays an on-demand recording as live.
- CH 36 Wildlife Live: official HDOnTap public stream pages expose the
  authorized HLS ``streamSrc`` for the Blackwater Wildlife Refuge Ospreys cam
  and the Leesburg deer-feeder cam.  The resolver respects the public embed
  page's own status and never bypasses a block.
- CH 37 Omaha Live: KETV NewsWatch 7 public Skycam page exposes the live
  ``content.uplynk.com/channel/...m3u8`` ChristmasLand Skycam stream.
"""

from __future__ import annotations

import datetime as _dt
import json
import os
import re
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Sequence, Tuple

from aviation import AVIATION_CHANNEL_META, resolve_aviation_source
from live_video import ResolvedSource, SourceResolution, parse_captions

USER_AGENT = "MattFlix/2.5 (live ASCII television; public-source resolver)"


def _truthy(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in ("1", "true", "yes", "on")


def _env_truthy(name: str) -> bool:
    return _truthy(os.environ.get(name, ""))


def _http_get(url: str, *, timeout: float = 5.0, headers: Optional[Dict[str, str]] = None) -> str:
    request_headers = {"User-Agent": USER_AGENT}
    if headers:
        request_headers.update(headers)
    req = urllib.request.Request(url, headers=request_headers)
    with urllib.request.urlopen(req, timeout=timeout) as response:
        raw = response.read(2_000_000)
    return raw.decode("utf-8", "replace")


def _http_json(url: str, *, timeout: float = 5.0, headers: Optional[Dict[str, str]] = None) -> Any:
    return json.loads(_http_get(url, timeout=timeout, headers=headers))


def _probe_hls(url: str, *, timeout: float = 4.0, headers: Optional[Dict[str, str]] = None) -> bool:
    """Check that a public HLS playlist is currently reachable as HLS."""
    if not str(url).lower().startswith(("http://", "https://")):
        return False
    try:
        request_headers = {"User-Agent": USER_AGENT}
        if headers:
            request_headers.update(headers)
        req = urllib.request.Request(url, headers=request_headers)
        with urllib.request.urlopen(req, timeout=timeout) as response:
            if int(getattr(response, "status", 200)) != 200:
                return False
            head = response.read(2048).decode("utf-8", "replace")
        return "#EXTM3U" in head.upper()
    except Exception:
        return False


def _strip_fragment(url: str) -> str:
    return str(url or "").split("#", 1)[0]


# ---------------------------------------------------------------------------
# CH 34 Capitol Live: official US House and US Senate feeds
# ---------------------------------------------------------------------------


HOUSE_API_BASE = "https://liveproxy-azapp-prod-eastus2-003.azurewebsites.net"
HOUSE_SOURCE_PAGE = "https://live.house.gov/"
SENATE_SCHEDULE_JSON = "https://www.senate.gov/legislative/schedule/floor_schedule.json"
SENATE_ISVP_PAGE = "https://www.senate.gov/isvp/stv.html"
SENATE_HLS_STV = "https://www-senate-gov-media-srs.akamaized.net/hls/live/2096634/stv/{filename}/master.m3u8"
SENATE_SOURCE_PAGE = "https://www.senate.gov/floor/"

_CAPITOL_OFFLINE_STATUS = "NOT IN SESSION OR NO OFFICIAL LIVE FEED"


def _us_eastern_date() -> _dt.date:
    try:
        from zoneinfo import ZoneInfo

        return _dt.datetime.now(_dt.timezone.utc).astimezone(ZoneInfo("America/New_York")).date()
    except Exception:
        # US Eastern is UTC-5 in winter and UTC-4 during daylight time.
        now = _dt.datetime.now(_dt.timezone.utc)
        offset = 5 if 11 <= now.month or now.month <= 3 else 4
        return (now - _dt.timedelta(hours=offset)).date()


def parse_house_broadcast(events: Any, *, status: str = "") -> Optional[ResolvedSource]:
    """Parse a HouseLive broadcast-events response.

    A recording is never returned: the official ``isLiveBroadcast`` flag must
    be true.  Broadcaster WebVTT captions are included when the API supplies
    them alongside the live HLS manifest.
    """
    if not isinstance(events, list):
        return None
    for event in events:
        if not isinstance(event, dict):
            continue
        if not _truthy(event.get("isLiveBroadcast")):
            continue
        files = ((event.get("asset") or {}).get("files") or []) if isinstance(event.get("asset"), dict) else []
        hls_url = ""
        caption_url = ""
        for entry in files:
            if not isinstance(entry, dict):
                continue
            kind = str(entry.get("type") or "").upper()
            url = _strip_fragment(str(entry.get("url") or ""))
            if kind == "HLS" and url and ("east" in url.lower() or not hls_url):
                if not hls_url or "east" in url.lower():
                    hls_url = url
            if kind == "WEBVTT" and url:
                if not caption_url or "east" in url.lower():
                    caption_url = url
        if hls_url:
            return ResolvedSource(
                url=hls_url,
                label="US HOUSE FLOOR (OFFICIAL)",
                source_page=HOUSE_SOURCE_PAGE,
                captions_url=caption_url,
                caption_kind="broadcaster" if caption_url else "",
            )
    return None


def resolve_house_live() -> Tuple[Optional[ResolvedSource], str]:
    day = _us_eastern_date().strftime("%Y%m%d")
    url = f"{HOUSE_API_BASE}/broadcastevents/{day}"
    try:
        events = _http_json(url, timeout=5.0, headers={"Origin": "https://live.house.gov", "Referer": HOUSE_SOURCE_PAGE})
    except Exception as exc:
        return None, f"HOUSE SOURCE CHECK FAILED ({type(exc).__name__})"
    source = parse_house_broadcast(events)
    if source is None:
        return None, "HOUSE NOT IN SESSION"
    return source, ""


def parse_senate_schedule(data: Any) -> Optional[ResolvedSource]:
    """Build the official Senate ``stv`` HLS URL from the public schedule."""
    if not isinstance(data, dict):
        return None
    proceedings = data.get("floorProceedings") or []
    if not isinstance(proceedings, list) or not proceedings:
        return None
    first = proceedings[0]
    if not isinstance(first, dict):
        return None
    stream_page = str(first.get("convenedSessionStream") or "")
    if not stream_page:
        return None
    try:
        query = urllib.parse.urlparse(stream_page).query
        params = urllib.parse.parse_qs(query)
        comm = (params.get("comm") or [""])[0]
        filename = (params.get("filename") or [""])[0]
    except Exception:
        return None
    if comm == "stv" and re.fullmatch(r"[A-Za-z0-9_.-]+", filename or ""):
        url = SENATE_HLS_STV.format(filename=filename)
        return ResolvedSource(
            url=url,
            label="US SENATE FLOOR (OFFICIAL)",
            source_page=SENATE_SOURCE_PAGE,
        )
    return None


def resolve_senate_live() -> Tuple[Optional[ResolvedSource], str]:
    try:
        data = _http_json(SENATE_SCHEDULE_JSON, timeout=5.0)
    except Exception as exc:
        return None, f"SENATE SOURCE CHECK FAILED ({type(exc).__name__})"
    source = parse_senate_schedule(data)
    if source is None:
        return None, "SENATE NOT IN SESSION"
    if not _probe_hls(source.url, timeout=4.0):
        return None, "SENATE FLOOR STREAM OFFLINE"
    return source, ""


def resolve_capitol_live() -> SourceResolution:
    sources: List[ResolvedSource] = []
    notes: List[str] = []
    house, house_note = resolve_house_live()
    if house is not None:
        sources.append(house)
    elif house_note:
        notes.append(house_note)
    senate, senate_note = resolve_senate_live()
    if senate is not None:
        sources.append(senate)
    elif senate_note:
        notes.append(senate_note)
    if sources:
        return SourceResolution(
            sources=sources,
            status="",
            source_summary="US HOUSE CLERK / US SENATE OFFICIAL FLOOR FEEDS",
        )
    detail = " | ".join(notes[:2]) if notes else _CAPITOL_OFFLINE_STATUS
    return SourceResolution(
        sources=[],
        status=f"{_CAPITOL_OFFLINE_STATUS}: {detail}",
        source_summary="US HOUSE CLERK HOUSELIVE / US SENATE FLOOR WEBCAST",
    )


# ---------------------------------------------------------------------------
# CH 35 Earth from Space: official NASA live HLS only
# ---------------------------------------------------------------------------


NASA_LIVE_STREAMS_API = "https://plus.nasa.gov/wp-json/nasaplus/v1/live-streams"
NASA_SCHEDULED_API = "https://plus.nasa.gov/wp-json/wp/v2/scheduled_video?per_page=20"
NASA_SOURCE_PAGE = "https://www.nasa.gov/live/"
_ISS_TITLE_RE = re.compile(r"(iss|international space station|space station|spacewalk|earth)", re.I)


def _is_official_hls_url(url: str) -> bool:
    """Allow only direct official HTTP(S) HLS; never YouTube/extractor URLs."""
    low = str(url or "").lower()
    if not low.startswith(("http://", "https://")):
        return False
    if "youtube.com" in low or "youtu.be" in low or "googlevideo.com" in low:
        return False
    return ".m3u8" in low or "/hls/" in low


def parse_nasa_live_streams(streams: Any, scheduled: Any = None, *, now: Optional[float] = None) -> Tuple[Optional[ResolvedSource], Optional[ResolvedSource]]:
    """Return ``(iss_event_source, nasa_plus_fallback)`` from NASA APIs.

    Only entries with clear official NASA HLS URLs are considered.  NASA's
    current YouTube-only ISS cameras are never extracted or proxied.
    """
    now_ts = (datetime_now() if now is None else float(now))
    iss_source: Optional[ResolvedSource] = None
    plus_source: Optional[ResolvedSource] = None
    if isinstance(streams, list):
        for entry in streams:
            if not isinstance(entry, dict):
                continue
            title = str(entry.get("title") or "")
            url = str(entry.get("live-stream-link") or "")
            if not url or not _is_official_hls_url(url):
                # Never extract or proxy YouTube-only ISS cameras.
                continue
            if _ISS_TITLE_RE.search(title) and "TEST" not in title.upper():
                if iss_source is None:
                    iss_source = ResolvedSource(
                        url=url,
                        label=f"NASA ISS LIVE: {title}".upper(),
                        source_page="https://plus.nasa.gov/",
                    )
            elif "NASA+" in title.upper() or "MEDIATAILOR" in title.upper():
                if plus_source is None:
                    plus_source = ResolvedSource(
                        url=url,
                        label="NASA+ LIVE (OFFICIAL)",
                        source_page="https://plus.nasa.gov/",
                    )
    if iss_source is None and isinstance(scheduled, list):
        for event in scheduled:
            if not isinstance(event, dict):
                continue
            title = str(((event.get("title") or {}).get("rendered") if isinstance(event.get("title"), dict) else event.get("title")) or "")
            content = str(((event.get("content") or {}).get("rendered") if isinstance(event.get("content"), dict) else event.get("content")) or "")
            meta = event.get("meta") or {}
            if not isinstance(meta, dict):
                continue
            if not _ISS_TITLE_RE.search(title + " " + content):
                continue
            try:
                start = float(meta.get("first_aired_date") or 0)
                end = float(meta.get("end_aired_date") or 0)
            except (TypeError, ValueError):
                continue
            if start and end and not (start <= now_ts <= end):
                continue
            url = str(meta.get("video-url") or "")
            if url and _is_official_hls_url(url):
                iss_source = ResolvedSource(
                    url=url,
                    label=f"NASA ISS LIVE: {title}".upper(),
                    source_page="https://plus.nasa.gov/",
                )
                break
    return iss_source, plus_source


def datetime_now() -> float:
    import time

    return time.time()


def resolve_earth_from_space() -> SourceResolution:
    streams: Any = None
    scheduled: Any = None
    errors: List[str] = []
    try:
        streams = _http_json(NASA_LIVE_STREAMS_API, timeout=5.0)
    except Exception as exc:
        errors.append(f"NASA LIVE CHECK FAILED ({type(exc).__name__})")
    if streams is not None:
        try:
            scheduled = _http_json(NASA_SCHEDULED_API, timeout=5.0)
        except Exception:
            scheduled = None
    iss_source, plus_source = parse_nasa_live_streams(streams, scheduled)
    sources: List[ResolvedSource] = []
    if iss_source is not None and _probe_hls(iss_source.url, timeout=4.0):
        sources.append(iss_source)
    if plus_source is not None and _probe_hls(plus_source.url, timeout=4.0):
        # NASA+ is an official live NASA feed.  The source label clearly says
        # NASA+ so the channel never claims a general NASA+ programme is an
        # ISS camera view.
        sources.append(plus_source)
    if sources:
        return SourceResolution(
            sources=sources,
            status="",
            source_summary="NASA+ / OFFICIAL NASA ISS LIVE EVENT HLS",
        )
    detail = " | ".join(errors) if errors else "NO OFFICIAL NASA HLS LIVE STREAM CURRENTLY AVAILABLE"
    return SourceResolution(
        sources=[],
        status=detail,
        source_summary="NASA+ LIVE / NASA SPACE STATION VIEWS (OFFICIAL HLS ONLY)",
    )


# ---------------------------------------------------------------------------
# CH 36 Wildlife Live: authorized HDOnTap wildlife cams
# ---------------------------------------------------------------------------


WILDLIFE_CAMS: Tuple[Tuple[str, str], ...] = (
    (
        "BLACKWATER WILDLIFE REFUGE OSPREYS",
        "https://hdontap.com/stream/170625/blackwater-wildlife-refuge-ospreys-live-cam/",
    ),
    (
        "LEESBURG GEORGIA DEER FEEDER",
        "https://hdontap.com/stream/203120/leesburg-georgia-live-deer-feeder-webcam/",
    ),
)
WILDLIFE_SOURCE_PAGE = WILDLIFE_CAMS[0][1]


def parse_hdontap_stream_src(page_html: str) -> str:
    """Extract the public HLS streamSrc exposed by an official HDOnTap page."""
    raw = str(page_html or "")
    match = re.search(r'"streamSrc"\s*:\s*"([^"]+)"', raw)
    if not match:
        match = re.search(r'"streamSrc"\s*:\s*"([^"]+)"', raw.replace("\\/", "/").replace("\\u0026", "&"))
    if not match:
        return ""
    url = match.group(1).replace("\\/", "/").replace("\\u0026", "&").replace("\\&", "&")
    return url if ".m3u8" in url else ""


def resolve_wildlife_live() -> SourceResolution:
    notes: List[str] = []
    for label, page_url in WILDLIFE_CAMS:
        try:
            html = _http_get(page_url, timeout=5.0)
        except Exception as exc:
            notes.append(f"{label} CHECK FAILED ({type(exc).__name__})")
            continue
        stream = parse_hdontap_stream_src(html)
        if not stream:
            notes.append(f"{label} OFFLINE")
            continue
        headers = (("Referer", page_url), ("User-Agent", USER_AGENT))
        if not _probe_hls(stream, timeout=4.0, headers=dict(headers)):
            notes.append(f"{label} STREAM OFFLINE")
            continue
        return SourceResolution(
            sources=[
                ResolvedSource(
                    url=stream,
                    label=label,
                    source_page=page_url,
                    headers=headers,
                )
            ],
            status="",
            source_summary="HDONTAP PUBLIC WILDLIFE CAMS",
        )
    detail = " | ".join(notes[:2]) if notes else "WILDLIFE CAMERAS OFFLINE"
    return SourceResolution(
        sources=[],
        status=detail,
        source_summary="HDONTAP / BLACKWATER OSPREYS / LEESBURG DEER FEEDER",
    )


# ---------------------------------------------------------------------------
# CH 37 Omaha Live: KETV Skycam Network
# ---------------------------------------------------------------------------


OMAH_LIVE_HLS = "https://content.uplynk.com/channel/81bd8c4f6fe84af29e87a0ae0c9acc08.m3u8"
OMAH_SOURCE_PAGE = "https://www.ketv.com/article/ketv-skycams/62067807"


def resolve_omaha_live() -> SourceResolution:
    if _probe_hls(OMAH_LIVE_HLS, timeout=4.0):
        return SourceResolution(
            sources=[
                ResolvedSource(
                    url=OMAH_LIVE_HLS,
                    label="KETV SKYCAM: CHRISTMASLAND (OFFICIAL)",
                    source_page=OMAH_SOURCE_PAGE,
                )
            ],
            status="",
            source_summary="KETV NEWSWATCH 7 SKYCAM NETWORK",
        )
    return SourceResolution(
        sources=[],
        status="KETV SKYCAM STREAM OFFLINE",
        source_summary="KETV NEWSWATCH 7 SKYCAM NETWORK",
    )


# ---------------------------------------------------------------------------
# Channel metadata and resolver selection
# ---------------------------------------------------------------------------


LIVE_CHANNEL_META: List[Dict[str, str]] = [
    {
        "key": "capitol_live",
        "number": "34",
        "name": "Capitol Live",
        "station": "CAPTL",
        "category": "live",
        "tagline": "Authorized official US House and Senate floor feeds, with status and an offline broadcast slate.",
        "provider": "US House Clerk / US Senate",
        "source_summary": "US HOUSE CLERK HOUSELIVE / US SENATE FLOOR WEBCAST",
    },
    {
        "key": "earth_from_space",
        "number": "35",
        "name": "Earth from Space",
        "station": "NASA",
        "category": "live",
        "tagline": "Official NASA live HLS for ISS events and NASA+; YouTube-only ISS cameras are not extracted.",
        "provider": "NASA",
        "source_summary": "NASA+ LIVE / NASA SPACE STATION VIEWS (OFFICIAL HLS ONLY)",
    },
    {
        "key": "wildlife_live",
        "number": "36",
        "name": "Wildlife Live",
        "station": "WILD",
        "category": "live",
        "tagline": "Authorized public wildlife and feeder webcams, including Blackwater ospreys and a deer feeder.",
        "provider": "HDOnTap public wildlife cams",
        "source_summary": "HDONTAP / BLACKWATER OSPREYS / LEESBURG DEER FEEDER",
    },
    {
        "key": "omaha_live",
        "number": "37",
        "name": "Omaha Live",
        "station": "OMAH",
        "category": "live",
        "tagline": "Authorized KETV NewsWatch 7 Skycam live view of Omaha weather and skyline.",
        "provider": "KETV NewsWatch 7 Skycam Network",
        "source_summary": "KETV NEWSWATCH 7 SKYCAM NETWORK",
    },
]

LIVE_CHANNEL_META_BY_KEY: Dict[str, Dict[str, str]] = {
    item["key"]: item for item in (list(LIVE_CHANNEL_META) + list(AVIATION_CHANNEL_META))
}

_RESOLVERS = {
    "capitol_live": resolve_capitol_live,
    "earth_from_space": resolve_earth_from_space,
    "wildlife_live": resolve_wildlife_live,
    "omaha_live": resolve_omaha_live,
    "aviation_live": resolve_aviation_source,
}

SYNTHETIC_CAPTION_VTT = """WEBVTT

00:00:00.000 --> 00:00:04.000
Synthetic MattFlix live television test pattern.

00:00:04.000 --> 00:00:08.000
Aspect ratio correction, colour ASCII and captions are working.

00:00:08.000 --> 00:00:12.000
No network stream is used for this local test source.

00:00:12.000 --> 00:00:16.000
Broadcaster captions, AI captions and captions unavailable are clearly labelled.
"""


def synthetic_resolution(key: str) -> SourceResolution:
    meta = LIVE_CHANNEL_META_BY_KEY.get(key, {"name": key, "source_summary": "LOCAL SYNTHETIC TEST SOURCE"})
    captions = ""
    if _env_truthy("CATFLIX_LIVE_TEST_CAPTIONS"):
        # The synthetic source carries a clearly-labelled test caption track.
        captions = "synthetic://captions"
    return SourceResolution(
        sources=[
            ResolvedSource(
                url=f"synthetic://{key}",
                label=f"LOCAL SYNTHETIC TEST SOURCE: {meta.get('name', key).upper()}",
                source_page="",
                captions_url=captions,
                caption_kind="synthetic" if captions else "",
                synthetic=True,
            )
        ],
        status="",
        source_summary="LOCAL SYNTHETIC VIDEO TEST SOURCE (NO NETWORK)",
    )


def resolve_channel_sources(key: str) -> SourceResolution:
    """Resolve one live channel to verified candidate sources."""
    if _env_truthy("CATFLIX_LIVE_TEST_SOURCE"):
        return synthetic_resolution(key)
    resolver = _RESOLVERS.get(key)
    if resolver is None:
        return SourceResolution(
            sources=[],
            status="UNKNOWN LIVE CHANNEL",
            source_summary=LIVE_CHANNEL_META_BY_KEY.get(key, {}).get("source_summary", ""),
        )
    result = resolver()
    if not result.source_summary:
        result.source_summary = LIVE_CHANNEL_META_BY_KEY.get(key, {}).get("source_summary", "")
    return result


def synthetic_caption_cues() -> List[Any]:
    """Return the clearly-labelled synthetic test captions."""
    return parse_captions(SYNTHETIC_CAPTION_VTT, kind="synthetic")

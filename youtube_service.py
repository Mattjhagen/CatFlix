"""Milestone 6: optional official YouTube data, OAuth and local bookmarks.

Guest mode works without any Google credential or API key: MattFlix offers
official YouTube search/URL handoff, official provider channel links and
private local bookmarks.  When the owner supplies a YouTube Data API v3 key,
public search, channels, playlists and live broadcasts work in the app.  When
the owner completes the optional official Google browser OAuth flow, the
minimum read-only scope enables subscriptions, account playlists and Watch
Later where YouTube supports them.

Safety properties:

* OAuth uses only accounts.google.com / oauth2.googleapis.com and a localhost
  loopback redirect.  MattFlix never collects a Google password and never reads
  Chromium cookies or session storage.
* Tokens and bookmarks live in private files (0600) outside Git; token and
  credential objects redact their values from repr/str and errors never include
  tokens or API keys.
* No unofficial mirrors, manifest extraction, ad skipping, download/rehosting
  or watch-history/recommendation claims are implemented.
"""

from __future__ import annotations

import base64
import dataclasses
import hashlib
import json
import os
import re
import secrets
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from youtube_official import (
    PROVIDER_LINKS,
    YouTubeTarget,
    normalize_search_query,
    parse_youtube_target,
    provider_links,
    youtube_channel_url,
    youtube_playlist_url,
    youtube_search_url,
    youtube_watch_url,
)

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
YOUTUBE_API_BASE = "https://www.googleapis.com/youtube/v3"
YOUTUBE_READONLY_SCOPE = "https://www.googleapis.com/auth/youtube.readonly"
DEFAULT_TIMEOUT = 8.0
MAX_RESPONSE_BYTES = 2_000_000


def _clean(value: Any, limit: int = 5000) -> str:
    text = str(value or "").replace("\r", " ").replace("\n", " ")
    return " ".join(text.split())[:limit]


def format_duration(value: Any) -> str:
    """Convert ISO-8601 video durations (PT12M30S) to 12:30 or 1:02:03."""
    raw = str(value or "").strip()
    if not raw:
        return ""
    if ":" in raw and raw.replace(":", "").isdigit():
        return raw[:12]
    match = re.match(r"^P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$", raw, re.IGNORECASE)
    if not match:
        return raw[:16]
    days, hours, minutes, seconds = (int(part or 0) for part in match.groups())
    total_hours = days * 24 + hours
    if not (total_hours or minutes or seconds):
        return ""
    if total_hours:
        return f"{total_hours}:{minutes:02d}:{seconds:02d}"
    if minutes:
        return f"{minutes}:{seconds:02d}"
    return f"0:{seconds:02d}"


def format_published(value: Any) -> str:
    """Return a compact date (YYYY-MM-DD) from an official API timestamp."""
    raw = _clean(value, 40)
    if len(raw) >= 10 and re.match(r"^\d{4}-\d{2}-\d{2}", raw):
        return raw[:10]
    return raw[:20]


def format_views(value: Any) -> str:
    """Format an official view count without inventing data."""
    raw = _clean(value, 40)
    if not raw:
        return ""
    if raw.isdigit():
        return f"{int(raw):,} views"
    return raw[:24]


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


def _read_private_json(path: str) -> Any:
    try:
        if os.path.getsize(path) > MAX_RESPONSE_BYTES:
            return None
        with open(path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except (OSError, ValueError, TypeError):
        return None


def _write_private_json(path: str, data: Any) -> bool:
    try:
        payload = (json.dumps(data, indent=2, sort_keys=True) + "\n").encode("utf-8")
    except (TypeError, ValueError):
        return False
    return _atomic_write(path, payload, 0o600)


@dataclasses.dataclass(frozen=True)
class YouTubeConfig:
    api_key: str = ""
    client_id: str = ""
    client_secret: str = ""
    scope: str = YOUTUBE_READONLY_SCOPE

    @property
    def api_configured(self) -> bool:
        return bool(self.api_key or self.oauth_ready)

    @property
    def oauth_ready(self) -> bool:
        return bool(self.client_id)

    def __repr__(self) -> str:  # never expose secret values
        return "YouTubeConfig(api_key=%r, oauth_ready=%r)" % (bool(self.api_key), self.oauth_ready)

    __str__ = __repr__


@dataclasses.dataclass(frozen=True)
class YouTubeToken:
    access_token: str = ""
    refresh_token: str = ""
    expires_at: float = 0.0
    scope: str = ""
    token_type: str = "Bearer"

    @property
    def usable(self) -> bool:
        return bool(self.access_token or self.refresh_token)

    @property
    def expired(self) -> bool:
        return bool(self.access_token) and float(self.expires_at or 0.0) <= time.time() + 30.0

    def __repr__(self) -> str:
        return "YouTubeToken(present=%r, refresh_present=%r, expired=%r)" % (
            bool(self.access_token), bool(self.refresh_token), self.expired,
        )

    __str__ = __repr__


def load_youtube_config(
    env: Optional[Mapping[str, str]] = None,
    config_path: Optional[str] = None,
) -> YouTubeConfig:
    source = os.environ if env is None else env
    api_key = str(source.get("CATFLIX_YOUTUBE_API_KEY") or "").strip()
    client_id = str(source.get("CATFLIX_YOUTUBE_CLIENT_ID") or "").strip()
    client_secret = str(source.get("CATFLIX_YOUTUBE_CLIENT_SECRET") or "").strip()
    path = config_path or os.path.join(os.path.expanduser("~"), ".config", "catflix", "youtube.json")
    if not (api_key or client_id or client_secret):
        raw = _read_private_json(path)
        if isinstance(raw, dict):
            api_key = str(raw.get("api_key") or "").strip()
            client_id = str(raw.get("client_id") or "").strip()
            client_secret = str(raw.get("client_secret") or "").strip()
    return YouTubeConfig(api_key=api_key, client_id=client_id, client_secret=client_secret)


def pkce_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


@dataclasses.dataclass
class YouTubeItem:
    kind: str  # video | shorts | live | channel | playlist | search | provider
    title: str
    url: str
    video_id: str = ""
    channel: str = ""
    description: str = ""
    published: str = ""
    thumbnail: str = ""
    live: bool = False
    playlist_id: str = ""
    query: str = ""
    duration: str = ""
    views: str = ""
    provider: str = ""
    source: str = "youtube"

    def to_dict(self) -> Dict[str, Any]:
        return dataclasses.asdict(self)


@dataclasses.dataclass
class YouTubeResult:
    items: Tuple[YouTubeItem, ...] = ()
    status: str = "ok"  # ok | guest | signin | offline | error | empty
    message: str = ""
    browse_url: str = ""


class YouTubeAPIError(RuntimeError):
    """Sanitized API error with no credential material."""


def _items_from_search(payload: Any, *, live_only: bool = False) -> List[YouTubeItem]:
    items: List[YouTubeItem] = []
    raw_items = payload.get("items") if isinstance(payload, Mapping) else None
    if not isinstance(raw_items, list):
        return items
    for raw in raw_items:
        if not isinstance(raw, Mapping):
            continue
        ident = raw.get("id") if isinstance(raw.get("id"), Mapping) else {}
        snippet = raw.get("snippet") if isinstance(raw.get("snippet"), Mapping) else {}
        kind = str(ident.get("kind") or "")
        vid = str(ident.get("videoId") or "")
        channel_id = str(ident.get("channelId") or "")
        playlist_id = str(ident.get("playlistId") or "")
        title = _clean(snippet.get("title"), 200)
        channel = _clean(snippet.get("channelTitle") or snippet.get("title"), 120)
        description = _clean(snippet.get("description"), 600)
        published = _clean(snippet.get("publishedAt"), 40)
        live_state = str(snippet.get("liveBroadcastContent") or "").lower()
        thumbs = snippet.get("thumbnails") if isinstance(snippet.get("thumbnails"), Mapping) else {}
        high = thumbs.get("high") if isinstance(thumbs.get("high"), Mapping) else {}
        thumb = str(high.get("url") or "") if high else ""
        if vid:
            target = parse_youtube_target(youtube_watch_url(vid))
            if target is None:
                continue
            items.append(YouTubeItem(
                kind="live" if (live_only or live_state == "live") else "video",
                title=title or "Untitled YouTube video", url=target.url, video_id=vid,
                channel=channel, description=description, published=published,
                thumbnail=thumb, live=live_only or live_state == "live",
            ))
        elif playlist_id:
            target = parse_youtube_target(youtube_playlist_url(playlist_id))
            if target is not None:
                items.append(YouTubeItem(
                    kind="playlist", title=title or "YouTube playlist", url=target.url,
                    playlist_id=playlist_id, channel=channel, description=description,
                    published=published, thumbnail=thumb,
                ))
        elif channel_id or kind == "youtube#channel":
            target = parse_youtube_target(youtube_channel_url(channel_id))
            if target is not None:
                items.append(YouTubeItem(
                    kind="channel", title=title or "YouTube channel", url=target.url,
                    channel=channel_id, description=description, published=published,
                    thumbnail=thumb,
                ))
    return items


def _items_from_playlist_items(payload: Any) -> List[YouTubeItem]:
    items: List[YouTubeItem] = []
    raw_items = payload.get("items") if isinstance(payload, Mapping) else None
    if not isinstance(raw_items, list):
        return items
    for raw in raw_items:
        if not isinstance(raw, Mapping):
            continue
        snippet = raw.get("snippet") if isinstance(raw.get("snippet"), Mapping) else {}
        content = raw.get("contentDetails") if isinstance(raw.get("contentDetails"), Mapping) else {}
        resource = snippet.get("resourceId") if isinstance(snippet.get("resourceId"), Mapping) else {}
        vid = str(content.get("videoId") or resource.get("videoId") or "")
        target = parse_youtube_target(youtube_watch_url(vid)) if vid else None
        if target is None:
            continue
        title = _clean(snippet.get("title"), 200)
        channel = _clean(snippet.get("videoOwnerChannelTitle") or snippet.get("channelTitle"), 120)
        thumbs = snippet.get("thumbnails") if isinstance(snippet.get("thumbnails"), Mapping) else {}
        high = thumbs.get("high") if isinstance(thumbs.get("high"), Mapping) else {}
        items.append(YouTubeItem(
            kind="video", title=title or "Untitled YouTube video", url=target.url,
            video_id=vid, channel=channel, description=_clean(snippet.get("description"), 600),
            thumbnail=str(high.get("url") or "") if high else "",
            published=_clean(content.get("videoPublishedAt") or snippet.get("publishedAt"), 40),
        ))
    return items


class LocalOAuthFlow:
    """Official Google browser OAuth with PKCE and a localhost loopback redirect."""

    def __init__(self, *, open_browser: Optional[Callable[[str], Any]] = None, timeout: float = 180.0) -> None:
        self.open_browser = open_browser or webbrowser.open
        self.timeout = max(10.0, float(timeout))
        self.verifier = ""
        self.state = ""
        self.redirect_uri = ""
        self.auth_url = ""
        self._server: Optional[HTTPServer] = None
        self._thread: Optional[threading.Thread] = None
        self._event = threading.Event()
        self._code = ""
        self._error = ""
        self._started_at = 0.0
        self.status = "idle"  # idle | waiting | received | error | cancelled
        self.message = ""

    def build_auth_url(self, config: YouTubeConfig, redirect_uri: str) -> str:
        self.verifier = secrets.token_urlsafe(64)[:96]
        self.state = secrets.token_urlsafe(32)
        self.redirect_uri = redirect_uri
        challenge = pkce_challenge(self.verifier)
        params = {
            "client_id": config.client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": config.scope or YOUTUBE_READONLY_SCOPE,
            "access_type": "offline",
            "include_granted_scopes": "true",
            "prompt": "consent",
            "state": self.state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
        self.auth_url = GOOGLE_AUTH_URL + "?" + urllib.parse.urlencode(params)
        return self.auth_url

    def begin(self, config: YouTubeConfig) -> Tuple[bool, str]:
        if not config.oauth_ready or not config.client_id:
            return False, "GOOGLE OAUTH CLIENT ID NOT CONFIGURED"
        if self.status == "waiting":
            return False, "GOOGLE SIGN-IN ALREADY OPEN"
        captured: Dict[str, str] = {}

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                parsed = urllib.parse.urlsplit(self.path)
                params = urllib.parse.parse_qs(parsed.query)
                if parsed.path != "/oauth2/callback":
                    self.send_response(404)
                    self.end_headers()
                    return
                captured["state"] = (params.get("state") or [""])[0]
                captured["code"] = (params.get("code") or [""])[0]
                captured["error"] = (params.get("error") or [""])[0]
                body = b"<!doctype html><title>MattFlix</title><p>You can return to MattFlix now.</p>"
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
                self._flow._event.set()

            def log_message(self, _format: str, *_args: Any) -> None:
                # Never log callback query parameters.
                return

        Handler._flow = self  # type: ignore[attr-defined]
        try:
            server = HTTPServer(("127.0.0.1", 0), Handler)
        except OSError as exc:
            self.status = "error"
            self.message = "LOCAL SIGN-IN CALLBACK UNAVAILABLE"
            return False, self.message
        port = int(server.server_address[1])
        self._server = server
        self._event.clear()
        self._code = ""
        self._error = ""
        self._started_at = time.monotonic()
        self.build_auth_url(config, f"http://127.0.0.1:{port}/oauth2/callback")
        self.status = "waiting"
        self.message = "OPENED GOOGLE SIGN-IN IN YOUR BROWSER"

        def run() -> None:
            try:
                server.timeout = 0.25
                deadline = time.monotonic() + self.timeout
                while time.monotonic() < deadline and self.status == "waiting":
                    server.handle_request()
                    if self._event.is_set():
                        break
            except Exception:
                pass
            finally:
                if self._event.is_set():
                    if captured.get("error"):
                        self._error = "GOOGLE SIGN-IN WAS NOT COMPLETED"
                        self.status = "error"
                    elif captured.get("state") != self.state:
                        self._error = "GOOGLE SIGN-IN STATE CHECK FAILED"
                        self.status = "error"
                    elif captured.get("code"):
                        self._code = captured["code"]
                        self.status = "received"
                    else:
                        self._error = "GOOGLE SIGN-IN RETURNED NO CODE"
                        self.status = "error"
                    self.message = self._error or "GOOGLE SIGN-IN RECEIVED - FINISHING"
                elif self.status == "waiting":
                    self._error = "GOOGLE SIGN-IN TIMED OUT"
                    self.status = "error"
                    self.message = self._error
                try:
                    server.server_close()
                except Exception:
                    pass

        self._thread = threading.Thread(target=run, name="catflix-youtube-oauth", daemon=True)
        self._thread.start()
        try:
            self.open_browser(self.auth_url)
        except Exception:
            self.cancel()
            self.status = "error"
            self._error = "NO SYSTEM BROWSER FOR GOOGLE SIGN-IN"
            self.message = self._error
            return False, self.message
        return True, self.message

    def poll(self) -> Tuple[str, str, str]:
        """Return (status, code, message); completed is reported by service."""
        return self.status, self._code, self._error or self.message

    def cancel(self) -> None:
        self.status = "cancelled"
        self.message = "GOOGLE SIGN-IN CANCELLED"


class YouTubeService:
    """Optional YouTube Data API v3 client with guest/offline behavior."""

    def __init__(
        self,
        *,
        state_dir: Optional[str] = None,
        config_dir: Optional[str] = None,
        env: Optional[Mapping[str, str]] = None,
        config_path: Optional[str] = None,
        token_path: Optional[str] = None,
        bookmarks_path: Optional[str] = None,
        transport: Optional[Callable[..., Any]] = None,
        token_transport: Optional[Callable[..., Any]] = None,
        timeout: float = DEFAULT_TIMEOUT,
        fixture: Optional[bool] = None,
        oauth_flow_factory: Optional[Callable[..., LocalOAuthFlow]] = None,
    ) -> None:
        source_env = os.environ if env is None else env
        default_config = os.path.join(os.path.expanduser("~"), ".config", "catflix")
        default_state = os.path.join(os.path.expanduser("~"), ".config", "catflix", "youtube")
        self.config_dir = os.path.abspath(config_dir or str(source_env.get("CATFLIX_YOUTUBE_CONFIG_DIR", "") or default_config))
        self.state_dir = os.path.abspath(state_dir or str(source_env.get("CATFLIX_YOUTUBE_STATE_DIR", "") or default_state))
        self.config_path = config_path or os.path.join(self.config_dir, "youtube.json")
        self.token_path = token_path or os.path.join(self.state_dir, "token.json")
        self.bookmarks_path = bookmarks_path or os.path.join(self.state_dir, "bookmarks.json")
        self.env = dict(source_env)
        self._transport = transport
        self._token_transport = token_transport
        self.timeout = max(2.0, float(timeout))
        self.config = load_youtube_config(self.env, self.config_path)
        self._token: Optional[YouTubeToken] = self._load_token()
        self._bookmarks: Optional[List[Dict[str, Any]]] = None
        self._oauth_flow_factory = oauth_flow_factory or (lambda **kw: LocalOAuthFlow(**kw))
        self._oauth_flow: Optional[LocalOAuthFlow] = None
        if fixture is None:
            fixture = str(source_env.get("CATFLIX_YOUTUBE_TEST_FIXTURE", "") or "").strip().lower() in ("1", "true", "yes", "on")
        self.fixture = bool(fixture)
        self.last_error = ""
        self._fixture_signed_in = False

    # -- config / token privacy ---------------------------------------------
    def _load_token(self) -> Optional[YouTubeToken]:
        raw = _read_private_json(self.token_path)
        if not isinstance(raw, dict):
            return None
        token = YouTubeToken(
            access_token=str(raw.get("access_token") or ""),
            refresh_token=str(raw.get("refresh_token") or ""),
            expires_at=float(raw.get("expires_at") or 0.0),
            scope=str(raw.get("scope") or ""),
            token_type=str(raw.get("token_type") or "Bearer"),
        )
        return token if token.usable else None

    def _save_token(self, token: YouTubeToken) -> bool:
        self._token = token
        os.makedirs(self.state_dir, mode=0o700, exist_ok=True)
        try:
            os.chmod(self.state_dir, 0o700)
        except OSError:
            pass
        return _write_private_json(self.token_path, {
            "access_token": token.access_token, "refresh_token": token.refresh_token,
            "expires_at": token.expires_at, "scope": token.scope, "token_type": token.token_type,
        })

    @property
    def configured(self) -> bool:
        return bool(self.config.api_key or self.signed_in or self.config.oauth_ready)

    @property
    def api_available(self) -> bool:
        return bool(self.config.api_key or self.signed_in)

    @property
    def api_key_configured(self) -> bool:
        return bool(self.config.api_key)

    @property
    def oauth_configured(self) -> bool:
        return bool(self.config.client_id)

    @property
    def oauth_secret_configured(self) -> bool:
        return bool(self.config.client_secret)

    @property
    def bookmark_count(self) -> int:
        return len(self._load_bookmarks())

    def reload_config(self) -> None:
        """Re-read optional YouTube configuration from env and private file."""
        self.config = load_youtube_config(self.env, self.config_path)

    def save_config(
        self,
        *,
        api_key: Optional[str] = None,
        client_id: Optional[str] = None,
        client_secret: Optional[str] = None,
    ) -> bool:
        """Store optional API/OAuth fields in the private config file (0600).

        ``None`` leaves a field unchanged; an empty string clears it.  Values
        are never logged or included in error messages.
        """
        data: Dict[str, str] = {}
        raw = _read_private_json(self.config_path)
        if isinstance(raw, Mapping):
            for field in ("api_key", "client_id", "client_secret"):
                value = re.sub(r"[\x00-\x1f\x7f]", "", str(raw.get(field) or "")).strip()
                if value:
                    data[field] = value[:400]
        for field, value in (
            ("api_key", api_key), ("client_id", client_id), ("client_secret", client_secret),
        ):
            if value is None:
                continue
            clean = re.sub(r"[\x00-\x1f\x7f\s]", "", str(value))[:400]
            if clean:
                data[field] = clean
            else:
                data.pop(field, None)
        ok = _write_private_json(self.config_path, data)
        if ok:
            self.reload_config()
        return ok

    @property
    def signed_in(self) -> bool:
        if self.fixture and self._fixture_signed_in:
            return True
        return bool(self._token is not None and self._token.usable)

    @property
    def account_label(self) -> str:
        if self.fixture and self._fixture_signed_in:
            return "SIGNED IN (SAMPLE)"
        if self.signed_in:
            return "SIGNED IN"
        return "GUEST MODE"

    # -- OAuth ---------------------------------------------------------------
    def begin_sign_in(self) -> Tuple[bool, str]:
        if self.fixture:
            self._fixture_signed_in = True
            return True, "SAMPLE ACCOUNT SIGNED IN"
        if self.signed_in:
            return True, "ALREADY SIGNED IN"
        if not self.config.oauth_ready:
            self.last_error = "oauth_not_configured"
            return False, "GOOGLE OAUTH CLIENT ID NOT CONFIGURED"
        self._cancel_oauth()
        flow = self._oauth_flow_factory()
        self._oauth_flow = flow
        ok, message = flow.begin(self.config)
        if not ok:
            self.last_error = "oauth_begin_failed"
        return ok, message

    def poll_sign_in(self) -> Tuple[str, str]:
        """Advance the official Google OAuth flow without logging secrets."""
        if self.fixture:
            return ("signed_in" if self._fixture_signed_in else "idle", "SAMPLE ACCOUNT " + ("ACTIVE" if self._fixture_signed_in else "GUEST"))
        flow = self._oauth_flow
        if flow is None:
            return "idle", ""
        status, code, message = flow.poll()
        if status == "waiting":
            return "waiting", message
        if status == "received" and code:
            try:
                self.exchange_code(code, flow.redirect_uri, flow.verifier)
                self._oauth_flow = None
                return "signed_in", "OFFICIAL GOOGLE SIGN-IN COMPLETE"
            except Exception as exc:
                self.last_error = type(exc).__name__
                self._oauth_flow = None
                return "error", "GOOGLE SIGN-IN TOKEN EXCHANGE FAILED"
        if status in ("error", "cancelled"):
            self._oauth_flow = None
            return status, message or "GOOGLE SIGN-IN NOT COMPLETED"
        return status, message

    def cancel_sign_in(self) -> None:
        self._cancel_oauth()

    def _cancel_oauth(self) -> None:
        if self._oauth_flow is not None:
            try:
                self._oauth_flow.cancel()
            except Exception:
                pass
            self._oauth_flow = None

    def _token_request(self, form: Mapping[str, str]) -> Dict[str, Any]:
        body = urllib.parse.urlencode(dict(form)).encode("ascii")
        headers = {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"}
        if self._token_transport is not None:
            payload = self._token_transport(GOOGLE_TOKEN_URL, headers, body, self.timeout)
        else:
            request = urllib.request.Request(GOOGLE_TOKEN_URL, data=body, headers=headers, method="POST")
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                payload = response.read(MAX_RESPONSE_BYTES + 1)
        if isinstance(payload, (bytes, bytearray)):
            payload = json.loads(bytes(payload).decode("utf-8"))
        if not isinstance(payload, Mapping):
            raise YouTubeAPIError("GOOGLE TOKEN RESPONSE INVALID")
        if payload.get("error"):
            raise YouTubeAPIError("GOOGLE SIGN-IN REFUSED")
        return dict(payload)

    def exchange_code(self, code: str, redirect_uri: str, code_verifier: str) -> YouTubeToken:
        if not self.config.client_id:
            raise YouTubeAPIError("GOOGLE OAUTH CLIENT ID NOT CONFIGURED")
        form = {
            "code": str(code), "client_id": self.config.client_id,
            "redirect_uri": str(redirect_uri), "grant_type": "authorization_code",
            "code_verifier": str(code_verifier),
        }
        if self.config.client_secret:
            form["client_secret"] = self.config.client_secret
        payload = self._token_request(form)
        now = time.time()
        previous = self._token
        refresh = str(payload.get("refresh_token") or (previous.refresh_token if previous else ""))
        token = YouTubeToken(
            access_token=str(payload.get("access_token") or ""),
            refresh_token=refresh,
            expires_at=now + float(payload.get("expires_in") or 3600),
            scope=str(payload.get("scope") or self.config.scope or YOUTUBE_READONLY_SCOPE),
            token_type=str(payload.get("token_type") or "Bearer"),
        )
        if not token.usable or not self._save_token(token):
            raise YouTubeAPIError("GOOGLE TOKEN COULD NOT BE STORED")
        return token

    def refresh_access_token(self) -> bool:
        token = self._token
        if token is None or not token.refresh_token or not self.config.client_id:
            return False
        form = {
            "client_id": self.config.client_id, "refresh_token": token.refresh_token,
            "grant_type": "refresh_token",
        }
        if self.config.client_secret:
            form["client_secret"] = self.config.client_secret
        try:
            payload = self._token_request(form)
        except Exception as exc:
            self.last_error = type(exc).__name__
            return False
        refreshed = YouTubeToken(
            access_token=str(payload.get("access_token") or ""),
            refresh_token=str(payload.get("refresh_token") or token.refresh_token),
            expires_at=time.time() + float(payload.get("expires_in") or 3600),
            scope=str(payload.get("scope") or token.scope),
            token_type=str(payload.get("token_type") or token.token_type),
        )
        return refreshed.usable and self._save_token(refreshed)

    def sign_out(self) -> bool:
        """Remove local MattFlix OAuth tokens.  Browser cookies are never touched."""
        self._cancel_oauth()
        self._token = None
        self._fixture_signed_in = False
        try:
            if os.path.exists(self.token_path):
                os.remove(self.token_path)
        except OSError:
            pass
        return True

    # -- bookmarks -----------------------------------------------------------
    def _load_bookmarks(self) -> List[Dict[str, Any]]:
        if self._bookmarks is not None:
            return self._bookmarks
        raw = _read_private_json(self.bookmarks_path)
        result: List[Dict[str, Any]] = []
        if isinstance(raw, list):
            for entry in raw:
                if not isinstance(entry, Mapping):
                    continue
                url = str(entry.get("url") or "")
                target = parse_youtube_target(url)
                if target is None:
                    continue
                result.append({
                    "kind": str(entry.get("kind") or target.kind),
                    "title": _clean(entry.get("title"), 200) or target.url,
                    "url": target.url,
                    "video_id": str(entry.get("video_id") or target.video_id),
                    "channel": _clean(entry.get("channel"), 120),
                    "playlist_id": target.playlist_id,
                    "added": float(entry.get("added") or 0.0),
                })
        self._bookmarks = result[:100]
        return self._bookmarks

    def _save_bookmarks(self) -> None:
        os.makedirs(self.state_dir, mode=0o700, exist_ok=True)
        try:
            os.chmod(self.state_dir, 0o700)
        except OSError:
            pass
        _write_private_json(self.bookmarks_path, self._load_bookmarks())

    def is_bookmarked(self, url: str) -> bool:
        target = parse_youtube_target(url)
        if target is None:
            return False
        return any(str(entry.get("url")) == target.url for entry in self._load_bookmarks())

    def toggle_bookmark(self, item: YouTubeItem) -> bool:
        """Toggle one local private bookmark; returns True when now saved."""
        target = parse_youtube_target(item.url)
        if target is None:
            return False
        entries = self._load_bookmarks()
        keep = [entry for entry in entries if str(entry.get("url")) != target.url]
        if len(keep) != len(entries):
            self._bookmarks = keep
            self._save_bookmarks()
            return False
        keep.insert(0, {
            "kind": item.kind or target.kind, "title": _clean(item.title, 200) or target.url,
            "url": target.url, "video_id": target.video_id or item.video_id,
            "channel": _clean(item.channel, 120), "playlist_id": target.playlist_id,
            "added": time.time(),
        })
        self._bookmarks = keep[:100]
        self._save_bookmarks()
        return True

    def bookmarks(self) -> YouTubeResult:
        entries = self._load_bookmarks()
        if not entries:
            return YouTubeResult(items=(), status="empty", message="NO LOCAL BOOKMARKS - PRESS B ON AN ITEM")
        items = tuple(YouTubeItem(
            kind=str(entry.get("kind") or "video"), title=str(entry.get("title") or ""),
            url=str(entry.get("url") or ""), video_id=str(entry.get("video_id") or ""),
            channel=str(entry.get("channel") or ""), playlist_id=str(entry.get("playlist_id") or ""),
            source="bookmark",
        ) for entry in entries)
        return YouTubeResult(items=items, status="ok", message=f"{len(items)} LOCAL BOOKMARK(S)")

    # -- official API calls --------------------------------------------------
    def _api_get(self, path: str, params: Mapping[str, Any], *, authenticated: bool = False) -> Any:
        query = {str(k): str(v) for k, v in params.items() if v is not None and v != ""}
        headers: Dict[str, str] = {"Accept": "application/json"}
        token = self._token
        use_token = bool(
            token is not None and token.usable
            and (authenticated or not self.config.api_key)
        )
        if use_token:
            if token is not None and token.expired and token.refresh_token:
                self.refresh_access_token()
                token = self._token
            if token is not None and token.access_token:
                headers["Authorization"] = f"Bearer {token.access_token}"
        elif self.config.api_key:
            query["key"] = self.config.api_key
        else:
            raise YouTubeAPIError("YOUTUBE API KEY NOT SET")
        url = f"{YOUTUBE_API_BASE}/{path.lstrip('/')}"
        if query:
            url += "?" + urllib.parse.urlencode(query)
        try:
            if self._transport is not None:
                payload = self._transport(url, headers, self.timeout)
            else:
                request = urllib.request.Request(url, headers=headers, method="GET")
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    payload = response.read(MAX_RESPONSE_BYTES + 1)
            if isinstance(payload, (bytes, bytearray)):
                if len(payload) > MAX_RESPONSE_BYTES:
                    raise YouTubeAPIError("YOUTUBE RESPONSE TOO LARGE")
                payload = json.loads(bytes(payload).decode("utf-8"))
            if not isinstance(payload, Mapping):
                raise YouTubeAPIError("YOUTUBE RESPONSE INVALID")
            if payload.get("error"):
                raise YouTubeAPIError("YOUTUBE API REFUSED THE REQUEST")
            return dict(payload)
        except YouTubeAPIError:
            self.last_error = "api_refused"
            raise
        except Exception as exc:
            self.last_error = type(exc).__name__
            raise YouTubeAPIError("YOUTUBE OFFLINE OR UNAVAILABLE") from exc

    def _guest(self, *, browse_url: str = "", message: str = "") -> YouTubeResult:
        return YouTubeResult(
            items=(), status="guest", browse_url=browse_url,
            message=message or "GUEST MODE - PRESS ENTER TO OPEN OFFICIAL YOUTUBE",
        )

    def _offline(self, exc: Exception, *, browse_url: str = "") -> YouTubeResult:
        return YouTubeResult(
            items=(), status="offline", browse_url=browse_url,
            message="YOUTUBE OFFLINE OR UNAVAILABLE - TRY AGAIN OR OPEN OFFICIAL PAGE",
        )

    def _fixture_items(self, kind: str) -> List[YouTubeItem]:
        fixture_map = {
            "search": [
                YouTubeItem(kind="video", title="Midnight Test Pattern", url=youtube_watch_url("YTFIXTURE01"),
                            video_id="YTFIXTURE01", channel="MattFlix Sample Channel",
                            description="Fictional sample video metadata for the Midnight preview. No real video or channel is shown.",
                            published="2026-12-28T00:00:00Z", duration="12:30", views="1,234 views"),
                YouTubeItem(kind="video", title="Sample Night Train", url=youtube_watch_url("YTFIXTURE02"),
                            video_id="YTFIXTURE02", channel="Fixture Media",
                            description="Second fictional sample item used only for offline UI previews.",
                            published="2026-12-27T00:00:00Z", duration="08:15", views="987 views"),
                YouTubeItem(kind="shorts", title="Sample Short: Neon Cat", url=youtube_watch_url("YTFIXTURE03"),
                            video_id="YTFIXTURE03", channel="MattFlix Sample Channel",
                            description="Fictional sample short.", published="2026-12-26T00:00:00Z"),
            ],
            "live": [
                YouTubeItem(kind="live", title="Sample Live Broadcast", url=youtube_watch_url("YTFIXTURE10"),
                            video_id="YTFIXTURE10", channel="MattFlix Sample News",
                            description="Fictional live-broadcast sample. Not a real stream.", live=True,
                            published="2026-12-28T00:00:00Z"),
                YouTubeItem(kind="live", title="Sample Airport Stream", url=youtube_watch_url("YTFIXTURE11"),
                            video_id="YTFIXTURE11", channel="Fixture Aviation", live=True,
                            description="Fictional aviation sample. Check provider for real availability."),
            ],
            "channels": [
                YouTubeItem(kind="channel", title="MattFlix Sample Channel", url=youtube_channel_url("@MattFlixSample"),
                            channel="@MattFlixSample", description="Fictional sample channel."),
                YouTubeItem(kind="channel", title="Fixture News Channel", url=youtube_channel_url("@FixtureNews"),
                            channel="@FixtureNews", description="Fictional sample news channel."),
            ],
            "subscriptions": [
                YouTubeItem(kind="channel", title="MattFlix Sample Channel", url=youtube_channel_url("@MattFlixSample"),
                            channel="@MattFlixSample", description="Fictional subscription sample."),
            ],
            "playlists": [
                YouTubeItem(kind="playlist", title="Sample Midnight Playlist", url=youtube_playlist_url("PLFIXTURE123456"),
                            playlist_id="PLFIXTURE123456", channel="MattFlix Sample Channel",
                            description="Fictional sample playlist."),
            ],
            "watchlater": [
                YouTubeItem(kind="video", title="Midnight Test Pattern", url=youtube_watch_url("YTFIXTURE01"),
                            video_id="YTFIXTURE01", channel="MattFlix Sample Channel",
                            description="Fictional sample watch-later item."),
            ],
        }
        return list(fixture_map.get(kind, []))

    def _enrich_video_items(self, items: List[YouTubeItem]) -> List[YouTubeItem]:
        """Add duration, live status, description and views from videos.list.

        Search results do not include duration.  One official batch request
        fills the missing public metadata.  Failure keeps the search result.
        """
        ids = [item.video_id for item in items if item.video_id]
        if not ids or not self.api_available:
            return items
        try:
            payload = self._api_get("videos", {
                "part": "snippet,contentDetails,statistics",
                "id": ",".join(ids[:50]),
            })
        except YouTubeAPIError:
            return items
        details: Dict[str, Mapping[str, Any]] = {}
        raw_items = payload.get("items") if isinstance(payload, Mapping) else None
        if not isinstance(raw_items, list):
            return items
        for raw in raw_items:
            if not isinstance(raw, Mapping):
                continue
            vid = str(raw.get("id") or "")
            if vid:
                details[vid] = raw
        for item in items:
            raw = details.get(item.video_id)
            if raw is None:
                continue
            snippet = raw.get("snippet") if isinstance(raw.get("snippet"), Mapping) else {}
            content = raw.get("contentDetails") if isinstance(raw.get("contentDetails"), Mapping) else {}
            stats = raw.get("statistics") if isinstance(raw.get("statistics"), Mapping) else {}
            live_state = str(snippet.get("liveBroadcastContent") or "").lower()
            if live_state == "live":
                item.live = True
                if item.kind == "video":
                    item.kind = "live"
            duration = format_duration(content.get("duration"))
            if duration:
                item.duration = duration
            published = _clean(snippet.get("publishedAt"), 40)
            if published:
                item.published = published
            description = _clean(snippet.get("description"), 600)
            if description and len(description) > len(item.description):
                item.description = description
            views = format_views(stats.get("viewCount"))
            if views:
                item.views = views
        return items

    def search_videos(self, query: str) -> YouTubeResult:
        clean = normalize_search_query(query)
        if not clean:
            return YouTubeResult(items=(), status="empty", message="TYPE A SEARCH QUERY")
        browse = youtube_search_url(clean)
        if self.fixture:
            result = self._fixture_items("search")
            return YouTubeResult(items=tuple(result), status="ok", message="SAMPLE RESULTS - FICTIONAL DATA", browse_url=browse)
        if not self.api_available:
            return self._guest(browse_url=browse, message="GUEST MODE - PRESS ENTER TO OPEN OFFICIAL YOUTUBE SEARCH")
        try:
            payload = self._api_get("search", {
                "part": "snippet", "type": "video", "q": clean, "maxResults": 20,
                "safeSearch": "moderate", "videoEmbeddable": "true",
            })
            items = self._enrich_video_items(_items_from_search(payload))
            if not items:
                return YouTubeResult(items=(), status="empty", message="NO YOUTUBE RESULTS", browse_url=browse)
            return YouTubeResult(items=tuple(items), status="ok", message=f"{len(items)} RESULT(S)", browse_url=browse)
        except YouTubeAPIError as exc:
            return self._offline(exc, browse_url=browse)

    def live_videos(self) -> YouTubeResult:
        browse = youtube_search_url("live")
        if self.fixture:
            return YouTubeResult(items=tuple(self._fixture_items("live")), status="ok", message="SAMPLE LIVE - FICTIONAL DATA", browse_url=browse)
        if not self.api_available:
            return self._guest(browse_url=browse, message="GUEST MODE - PRESS ENTER TO OPEN OFFICIAL YOUTUBE LIVE SEARCH")
        try:
            payload = self._api_get("search", {
                "part": "snippet", "type": "video", "eventType": "live",
                "order": "viewCount", "maxResults": 20, "safeSearch": "moderate",
            })
            items = self._enrich_video_items(_items_from_search(payload, live_only=True))
            if not items:
                return YouTubeResult(items=(), status="empty", message="NO LIVE BROADCASTS RETURNED", browse_url=browse)
            return YouTubeResult(items=tuple(items), status="ok", message=f"{len(items)} LIVE BROADCAST(S)", browse_url=browse)
        except YouTubeAPIError as exc:
            return self._offline(exc, browse_url=browse)

    def search_channels(self, query: str = "") -> YouTubeResult:
        clean = normalize_search_query(query)
        if self.fixture:
            return YouTubeResult(items=tuple(self._fixture_items("channels")), status="ok", message="SAMPLE CHANNELS - FICTIONAL DATA")
        if not self.api_available:
            return self._guest(browse_url=youtube_search_url(clean or "official channels"),
                               message="GUEST MODE - PRESS ENTER TO OPEN OFFICIAL YOUTUBE CHANNELS")
        if not clean:
            providers: List[YouTubeItem] = []
            for item in provider_links():
                target = parse_youtube_target(item["url"])
                if target is not None:
                    providers.append(YouTubeItem(
                        kind="channel", title=item["title"], url=target.url, channel=target.channel,
                        description=item["description"], provider=item["provider"], source="provider",
                    ))
            return YouTubeResult(items=tuple(providers), status="ok", message="OFFICIAL PROVIDER CHANNELS - NOT CONTINUOUS STREAMS")
        try:
            payload = self._api_get("search", {
                "part": "snippet", "type": "channel", "q": clean, "maxResults": 20,
                "safeSearch": "moderate",
            })
            items = _items_from_search(payload)
            if not items:
                return YouTubeResult(items=(), status="empty", message="NO CHANNELS RETURNED")
            return YouTubeResult(items=tuple(items), status="ok", message=f"{len(items)} CHANNEL(S)")
        except YouTubeAPIError as exc:
            return self._offline(exc, browse_url=youtube_search_url(clean))

    def subscriptions(self) -> YouTubeResult:
        if self.fixture:
            return YouTubeResult(items=tuple(self._fixture_items("subscriptions")), status="ok", message="SAMPLE SUBSCRIPTIONS - FICTIONAL DATA")
        if not self.signed_in:
            return YouTubeResult(items=(), status="signin", message="SIGN IN WITH GOOGLE TO VIEW SUBSCRIPTIONS")
        try:
            payload = self._api_get("subscriptions", {
                "part": "snippet", "mine": "true", "maxResults": 25, "order": "alphabetical",
            }, authenticated=True)
            items: List[YouTubeItem] = []
            for raw in (payload.get("items") or []):
                if not isinstance(raw, Mapping):
                    continue
                snippet = raw.get("snippet") if isinstance(raw.get("snippet"), Mapping) else {}
                resource = snippet.get("resourceId") if isinstance(snippet.get("resourceId"), Mapping) else {}
                channel_id = str(resource.get("channelId") or "")
                target = parse_youtube_target(youtube_channel_url(channel_id)) if channel_id else None
                if target is None:
                    continue
                items.append(YouTubeItem(
                    kind="channel", title=_clean(snippet.get("title"), 200) or "YouTube channel",
                    url=target.url, channel=channel_id, description=_clean(snippet.get("description"), 400),
                ))
            if not items:
                return YouTubeResult(items=(), status="empty", message="NO SUBSCRIPTIONS RETURNED")
            return YouTubeResult(items=tuple(items), status="ok", message=f"{len(items)} SUBSCRIPTION(S)")
        except YouTubeAPIError as exc:
            return self._offline(exc)

    def account_playlists(self) -> YouTubeResult:
        if self.fixture:
            return YouTubeResult(items=tuple(self._fixture_items("playlists")), status="ok", message="SAMPLE PLAYLISTS - FICTIONAL DATA")
        if not self.signed_in and not self.config.api_key:
            return YouTubeResult(items=(), status="signin", message="SIGN IN WITH GOOGLE OR SET AN API KEY FOR PLAYLISTS")
        if not self.signed_in:
            return self._guest(browse_url="https://www.youtube.com/feed/playlists",
                               message="GUEST MODE - OPEN OFFICIAL YOUTUBE PLAYLISTS")
        try:
            payload = self._api_get("playlists", {
                "part": "snippet,contentDetails", "mine": "true", "maxResults": 25,
            }, authenticated=True)
            items: List[YouTubeItem] = []
            for raw in (payload.get("items") or []):
                if not isinstance(raw, Mapping):
                    continue
                snippet = raw.get("snippet") if isinstance(raw.get("snippet"), Mapping) else {}
                pid = str(raw.get("id") or "")
                target = parse_youtube_target(youtube_playlist_url(pid)) if pid else None
                if target is None:
                    continue
                items.append(YouTubeItem(
                    kind="playlist", title=_clean(snippet.get("title"), 200) or "YouTube playlist",
                    url=target.url, playlist_id=pid, channel=_clean(snippet.get("channelTitle"), 120),
                    description=_clean(snippet.get("description"), 400),
                ))
            if not items:
                return YouTubeResult(items=(), status="empty", message="NO ACCOUNT PLAYLISTS RETURNED")
            return YouTubeResult(items=tuple(items), status="ok", message=f"{len(items)} PLAYLIST(S)")
        except YouTubeAPIError as exc:
            return self._offline(exc)

    def watch_later(self) -> YouTubeResult:
        if self.fixture:
            return YouTubeResult(items=tuple(self._fixture_items("watchlater")), status="ok", message="SAMPLE WATCH LATER - FICTIONAL DATA")
        if not self.signed_in:
            return YouTubeResult(items=(), status="signin", message="SIGN IN WITH GOOGLE TO VIEW WATCH LATER")
        try:
            payload = self._api_get("playlistItems", {
                "part": "snippet,contentDetails", "playlistId": "WL", "maxResults": 25,
            }, authenticated=True)
            items = _items_from_playlist_items(payload)
            if not items:
                return YouTubeResult(items=(), status="empty", message="WATCH LATER IS EMPTY OR NOT EXPOSED BY THE API")
            return YouTubeResult(items=tuple(items), status="ok", message=f"{len(items)} WATCH LATER ITEM(S)")
        except YouTubeAPIError as exc:
            return self._offline(exc)

    def playlist_items(self, playlist_id: str) -> YouTubeResult:
        target = parse_youtube_target(youtube_playlist_url(playlist_id))
        if target is None:
            return YouTubeResult(items=(), status="error", message="INVALID YOUTUBE PLAYLIST")
        if self.fixture:
            return YouTubeResult(items=tuple(self._fixture_items("search")), status="ok", message="SAMPLE PLAYLIST ITEMS - FICTIONAL DATA")
        if not self.api_available:
            return self._guest(browse_url=target.url, message="GUEST MODE - PRESS ENTER TO OPEN OFFICIAL PLAYLIST")
        try:
            payload = self._api_get("playlistItems", {
                "part": "snippet,contentDetails", "playlistId": playlist_id, "maxResults": 25,
            })
            items = _items_from_playlist_items(payload)
            if not items:
                return YouTubeResult(items=(), status="empty", message="PLAYLIST ITEMS NOT AVAILABLE", browse_url=target.url)
            return YouTubeResult(items=tuple(items), status="ok", message=f"{len(items)} ITEM(S)", browse_url=target.url)
        except YouTubeAPIError as exc:
            return self._offline(exc, browse_url=target.url)

    def video_details(self, video_id: str) -> Optional[YouTubeItem]:
        target = parse_youtube_target(youtube_watch_url(video_id))
        if target is None:
            return None
        if self.fixture:
            for item in self._fixture_items("search"):
                if item.video_id == video_id:
                    return item
            return None
        if not self.api_available:
            return None
        try:
            payload = self._api_get("videos", {
                "part": "snippet,contentDetails,statistics", "id": video_id,
            })
            raw_items = payload.get("items") if isinstance(payload, Mapping) else None
            if not isinstance(raw_items, list) or not raw_items or not isinstance(raw_items[0], Mapping):
                return None
            raw = raw_items[0]
            snippet = raw.get("snippet") if isinstance(raw.get("snippet"), Mapping) else {}
            stats = raw.get("statistics") if isinstance(raw.get("statistics"), Mapping) else {}
            live_state = str(snippet.get("liveBroadcastContent") or "").lower()
            return YouTubeItem(
                kind="live" if live_state == "live" else "video",
                title=_clean(snippet.get("title"), 200) or "Untitled YouTube video",
                url=target.url, video_id=video_id,
                channel=_clean(snippet.get("channelTitle"), 120),
                description=_clean(snippet.get("description"), 3000),
                published=_clean(snippet.get("publishedAt"), 40),
                duration=_clean(raw.get("contentDetails", {}).get("duration") if isinstance(raw.get("contentDetails"), Mapping) else "", 40),
                views=_clean(stats.get("viewCount"), 40), live=live_state == "live",
            )
        except YouTubeAPIError:
            return None

    def provider_items(self) -> List[YouTubeItem]:
        items: List[YouTubeItem] = []
        for entry in provider_links():
            target = parse_youtube_target(entry["url"])
            if target is None:
                continue
            items.append(YouTubeItem(
                kind="channel", title=entry["title"], url=target.url, channel=target.channel,
                description=entry["description"], provider=entry["provider"], source="provider",
            ))
        return items


__all__ = [
    "GOOGLE_AUTH_URL",
    "GOOGLE_TOKEN_URL",
    "YOUTUBE_API_BASE",
    "YOUTUBE_READONLY_SCOPE",
    "LocalOAuthFlow",
    "YouTubeAPIError",
    "YouTubeConfig",
    "YouTubeItem",
    "YouTubeResult",
    "YouTubeService",
    "YouTubeToken",
    "format_duration",
    "format_published",
    "format_views",
    "load_youtube_config",
    "pkce_challenge",
]

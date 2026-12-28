"""MattFlix V2.5 live television channels CH 34-37.

This adapter connects the reusable :mod:`live_video` engine to the MattFlix
channel model.  It decodes a live source only while the channel is watched,
draws colored or grayscale ASCII with a true black background, reserves the
bottom 3-4 rows for captions, and shows an offline broadcast slate whenever a
source is unavailable.  Guide/menu previews never call this class; they use
the lightweight, decoder-free :func:`live_video.draw_live_preview`.
"""

from __future__ import annotations

import os
import textwrap
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from engine import (
    BaseChannel,
    Frame,
    CYAN,
    DEFAULT,
    DIM,
    GREEN,
    ORANGE,
    RED,
    SKY,
    WHITE,
    YELLOW,
)
from live_sources import (
    LIVE_CHANNEL_META_BY_KEY,
    resolve_channel_sources,
    synthetic_caption_cues,
)
from live_video import (
    AsciiFrame,
    AsciiRenderer,
    CaptionManager,
    LiveRenderSettings,
    LiveVideoPlayer,
    ResolvedSource,
    SourceResolution,
    WhisperCaptionWorker,
    draw_caption_area,
    find_ffmpeg,
    find_whisper_command,
)


def _env_truthy(name: str) -> bool:
    return str(os.environ.get(name, "")).strip().lower() in ("1", "true", "yes", "on")


def _clean_upper(value: Any) -> str:
    return " ".join(str(value or "").upper().split())


def _center_text(frame: Frame, y: int, text: str, style: int, *, x: int = 0, width: Optional[int] = None) -> None:
    if y < 0 or y >= frame.h or not text:
        return
    span = frame.w - x if width is None else max(0, min(frame.w - x, int(width)))
    clean = str(text)
    while clean and len(clean) > span:
        clean = clean[:-1]
    if not clean:
        return
    tx = x + max(0, (span - len(clean)) // 2)
    frame.text(tx, y, clean, style, max_width=span)


def _wrap_lines(text: str, width: int, limit: int = 3) -> List[str]:
    w = max(4, int(width))
    lines = textwrap.wrap(_clean_upper(text), width=w, break_long_words=True, break_on_hyphens=False)
    if len(lines) > limit:
        kept = lines[:limit]
        kept[-1] = kept[-1][: max(0, w - 1)].rstrip() + "…"
        lines = kept
    return lines


def draw_offline_slate(
    frame: Frame,
    info: Dict[str, Any],
    status: str,
    source_summary: str,
    t: float,
    *,
    connecting: bool = False,
    ffmpeg_missing: bool = False,
    ascii_only: bool = False,
) -> None:
    """Draw an attractive true-black broadcast slate with source and status."""
    w, h = frame.w, frame.h
    frame.fill(0, 0, w, h, " ", DEFAULT)
    frame.bg_style = None
    number = str(info.get("number") or "").strip()
    station = _clean_upper(info.get("station"))
    name = _clean_upper(info.get("name") or "LIVE TELEVISION")
    blink = int(float(t) * 2.0) % 2 == 0
    accent = YELLOW if blink else ORANGE

    if w < 30 or h < 11:
        # Compact slate for very small terminals.
        _center_text(frame, 0, f"CH {number} {station}".strip(), YELLOW)
        _center_text(frame, 1, name, CYAN)
        _center_text(frame, 2, "CONNECTING" if connecting else "OFFLINE SLATE", accent)
        for idx, line in enumerate(_wrap_lines(status, max(8, w - 2), 2)):
            _center_text(frame, 3 + idx, line, WHITE)
        for idx, line in enumerate(_wrap_lines(source_summary, max(8, w - 2), 1)):
            _center_text(frame, 6 + idx, line, DIM)
        return

    # Outer double-line gold frame on true black.
    inner_x, inner_y = 2, 2
    inner_w, inner_h = w - 4, h - 4
    frame.box(inner_x, inner_y, inner_w, inner_h, YELLOW, double=True)
    title_tag = "MATTFLIX LIVE TELEVISION"
    _center_text(frame, inner_y + 1, title_tag, YELLOW, x=inner_x + 1, width=inner_w - 2)
    station_tag = f"CH {number}  {station}".strip()
    if w >= 58:
        frame.text(inner_x + 3, inner_y + 1, station_tag, CYAN, max_width=max(0, inner_w // 2))
        signal = "CONNECTING..." if connecting else ("NO SIGNAL" if blink else "OFFLINE")
        frame.text(inner_x + inner_w - 3 - len(signal), inner_y + 1, signal, accent, max_width=len(signal) + 2)

    # Big channel name.
    name_y = inner_y + 3
    _center_text(frame, name_y, name, CYAN, x=inner_x + 2, width=inner_w - 4)
    _center_text(frame, name_y + 1, "AUTHORIZED PUBLIC LIVE SOURCE", DIM, x=inner_x + 2, width=inner_w - 4)

    # Headline plate.
    headline_y = name_y + 3
    headline = "TUNING LIVE SOURCE" if connecting else ("SIGNAL LOST - RECONNECTING" if "RECONNECT" in status.upper() else "OFFLINE BROADCAST SLATE")
    plate_w = min(inner_w - 8, max(24, len(headline) + 8))
    plate_x = inner_x + max(1, (inner_w - plate_w) // 2)
    frame.fill(plate_x, headline_y, plate_w, 1, " ", DEFAULT)
    frame.text(plate_x, headline_y, "[" + headline.center(max(0, plate_w - 2))[: plate_w - 2] + "]", accent, max_width=plate_w)
    if ffmpeg_missing:
        _center_text(frame, headline_y + 1, "FFMPEG NOT INSTALLED - INSTALL FFMPEG TO RECEIVE LIVE VIDEO", RED, x=inner_x + 2, width=inner_w - 4)

    # Status and source detail, clearly labelled.
    body_w = max(20, inner_w - 10)
    body_x = inner_x + max(2, (inner_w - body_w) // 2)
    y = headline_y + (3 if ffmpeg_missing else 2)
    status_lines = _wrap_lines("STATUS: " + (status or "SOURCE UNAVAILABLE"), body_w, 2)
    for line in status_lines:
        frame.text(body_x, y, line, WHITE, max_width=body_w)
        y += 1
    y += 1
    source_lines = _wrap_lines("SOURCE: " + (source_summary or "PUBLIC LIVE SOURCE NOT CONFIGURED"), body_w, 2)
    for line in source_lines:
        frame.text(body_x, y, line, SKY, max_width=body_w)
        y += 1

    # Small animated signal-search strip above the footer.  This is drawing
    # only: no decoder or network request is started by the slate.
    strip_y = inner_y + inner_h - 5
    if strip_y > y:
        strip_w = min(inner_w - 8, 46)
        sx = inner_x + max(1, (inner_w - strip_w) // 2)
        ramp = " .:-=+*#%@"
        if ffmpeg_missing or not connecting:
            phase = int(float(t) * 0.0)  # static scan for an offline slate
        else:
            phase = int(float(t) * 6.0)
        bar = "".join(ramp[(col + phase) % len(ramp)] for col in range(strip_w))
        frame.text(sx, strip_y, bar, YELLOW if (blink and connecting) else DIM, max_width=strip_w)
        frame.text(sx, strip_y + 1, "RECEIVER STANDBY" if not connecting else "ACQUIRING HLS / DIRECT STREAM", DIM, max_width=strip_w)

    footer_y = inner_y + inner_h - 2
    footer = "AUTOMATIC RETRY | GUIDE FOR CHANNELS | CH UP/DOWN TO SURF"
    if w >= len(footer) + 6:
        _center_text(frame, footer_y, footer, YELLOW, x=inner_x + 2, width=inner_w - 4)
    else:
        _center_text(frame, footer_y, "GUIDE | CH UP/DOWN", YELLOW, x=inner_x + 2, width=inner_w - 4)


class LiveTVChannel(BaseChannel):
    """One tunable live television channel backed by the shared player."""

    def __init__(
        self,
        key: str,
        width: int,
        height: int,
        ascii_only: bool = False,
        rng: Any = None,
        ui_visible: bool = True,
        *,
        settings: Optional[LiveRenderSettings] = None,
        resolver: Optional[Callable[[], SourceResolution]] = None,
        ffmpeg: Optional[str] = None,
        decoder_factory: Optional[Callable[[ResolvedSource, int, int, int], Any]] = None,
        synthetic: Optional[bool] = None,
        whisper_enabled: Optional[bool] = None,
        whisper_cmd: Optional[List[str]] = None,
        captions_fetcher: Optional[Callable[[str, str], Any]] = None,
        reconnect_base: float = 0.8,
        reconnect_max: float = 5.0,
        offline_retry: float = 12.0,
    ) -> None:
        meta = LIVE_CHANNEL_META_BY_KEY.get(key)
        if meta is None:
            raise KeyError(f"Unknown live channel: {key!r}")
        self.id = key
        self.number = int(meta.get("number") or 0)
        self.name = meta.get("name", key)
        self.station = meta.get("station", key[:4].upper())
        self.tagline = meta.get("tagline", "")
        self._meta = meta
        self._settings = settings or LiveRenderSettings.from_env()
        self._renderer = AsciiRenderer(self._settings)
        self._resolver = resolver or (lambda: resolve_channel_sources(key))
        self._ffmpeg = find_ffmpeg() if ffmpeg is None else ffmpeg
        self._decoder_factory = decoder_factory
        self._synthetic_test = _env_truthy("CATFLIX_LIVE_TEST_SOURCE") if synthetic is None else bool(synthetic)
        self._reconnect_base = float(reconnect_base)
        self._reconnect_max = float(reconnect_max)
        self._offline_retry = float(offline_retry)
        self._captions_fetcher = captions_fetcher
        self._whisper_enabled = _env_truthy("CATFLIX_LIVE_WHISPER") if whisper_enabled is None else bool(whisper_enabled)
        if whisper_cmd is not None:
            self._whisper_cmd = list(whisper_cmd)
        elif self._whisper_enabled:
            self._whisper_cmd = find_whisper_command() or []
        else:
            self._whisper_cmd = []
        self._player: Optional[LiveVideoPlayer] = None
        self._started = False
        self._suspended = False
        self._closed = False
        self._latest: Optional[Any] = None
        self._latest_key: Tuple[int, float, int, int] = (-1, 0.0, 0, 0)
        self._rendered: Optional[AsciiFrame] = None
        self._video_started_at: Optional[float] = None
        self._video_t = 0.0
        self._frame_received_at = 0.0
        self._caption_lock = threading.Lock()
        self.caption_manager = CaptionManager()
        self._caption_url = ""
        self._caption_generation = 0
        self._caption_thread: Optional[threading.Thread] = None
        self._whisper_worker: Optional[WhisperCaptionWorker] = None
        self._last_source_url = ""
        super().__init__(width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible)

    # -- lazy lifecycle ------------------------------------------------------
    def _init_scene(self) -> None:
        # Decoder and network work never start here; only draw() starts them.
        return

    def _stop_player(self) -> None:
        player = self._player
        self._player = None
        if player is not None:
            try:
                player.close()
            except Exception:
                pass
        self._started = False
        self._latest = None
        self._rendered = None
        self._latest_key = (-1, 0.0, 0, 0)

    def _stop_caption_tasks(self) -> None:
        self._caption_generation += 1
        worker = self._whisper_worker
        self._whisper_worker = None
        if worker is not None:
            try:
                worker.stop()
            except Exception:
                pass
        thread = self._caption_thread
        self._caption_thread = None
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=0.35)

    def _reset_caption_state(self, manager: Optional[CaptionManager] = None) -> None:
        with self._caption_lock:
            self.caption_manager = manager or CaptionManager()

    def _resize_scene(self) -> None:
        # A size change changes the FFmpeg raw-frame geometry.  Stop the old
        # decoder; the next watched draw creates one with the new geometry.
        if self._started:
            self._stop_player()
            self._stop_caption_tasks()
            self._reset_caption_state()

    def suspend(self) -> None:
        """Stop decoding while the guide/preview is open; resume lazily."""
        self._suspended = True
        self._stop_player()
        self._stop_caption_tasks()

    def resume(self) -> None:
        self._suspended = False

    def close(self) -> None:
        """Stop all FFmpeg, Whisper and resolver work owned by this channel."""
        if self._closed:
            return
        self._closed = True
        self._suspended = True
        self._stop_player()
        self._stop_caption_tasks()
        self._reset_caption_state()

    def __del__(self) -> None:  # pragma: no cover - best effort fallback
        try:
            self.close()
        except Exception:
            pass

    # -- captions ------------------------------------------------------------
    def _start_whisper(self, source: ResolvedSource, generation: int, manager: CaptionManager) -> None:
        if not self._whisper_enabled or not self._whisper_cmd or not self._ffmpeg:
            return
        if source.synthetic or str(source.url).startswith("synthetic://"):
            return

        def on_cues(cues: List[Any]) -> None:
            if self._closed or generation != self._caption_generation:
                return
            with self._caption_lock:
                if generation != self._caption_generation or self._closed:
                    return
                if not manager.broadcaster_cues:
                    manager.set_ai_cues(cues)

        worker = WhisperCaptionWorker(
            source.url,
            ffmpeg=self._ffmpeg,
            whisper_cmd=self._whisper_cmd,
            on_cues=on_cues,
        )
        if generation == self._caption_generation:
            self._whisper_worker = worker
            worker.start()

    def _start_caption_tasks(self, source: ResolvedSource) -> None:
        if self._closed or source.url == self._caption_url:
            return
        self._stop_caption_tasks()
        self._caption_url = source.url
        generation = self._caption_generation
        manager = CaptionManager()
        with self._caption_lock:
            self.caption_manager = manager
        if source.caption_kind == "synthetic":
            manager.set_synthetic_cues(synthetic_caption_cues())
            return
        if source.caption_kind == "broadcaster" and source.captions_url:
            manager.mark_broadcaster_configured(True)
            fetcher = self._captions_fetcher or LiveVideoPlayer.fetch_captions

            def fetch_captions() -> None:
                cues: List[Any] = []
                try:
                    cues = list(fetcher(source.captions_url, "broadcaster"))
                except Exception as exc:
                    with self._caption_lock:
                        if generation == self._caption_generation and not self._closed:
                            manager.last_error = f"Broadcaster captions unavailable: {type(exc).__name__}"
                if self._closed or generation != self._caption_generation:
                    return
                if cues:
                    with self._caption_lock:
                        if generation == self._caption_generation and not self._closed:
                            manager.set_broadcaster_cues(cues)
                    return
                # Prefer broadcaster captions; fall back only when none load.
                if self._whisper_enabled and self._whisper_cmd and self._ffmpeg:
                    with self._caption_lock:
                        if generation == self._caption_generation and not self._closed:
                            manager.mode = "whisper"
                    self._start_whisper(source, generation, manager)
                else:
                    with self._caption_lock:
                        if generation == self._caption_generation and not self._closed:
                            manager.mode = "unavailable"
                            if not manager.last_error:
                                manager.last_error = "Broadcaster captions returned no cues"

            thread = threading.Thread(target=fetch_captions, name=f"catflix-live-cc-{self.id}", daemon=True)
            self._caption_thread = thread
            thread.start()
            return
        # No broadcaster captions on this source: optional local Whisper, or
        # an honest "CAPTIONS UNAVAILABLE" label.
        if self._whisper_enabled and self._whisper_cmd and self._ffmpeg:
            manager.mode = "whisper"
            self._start_whisper(source, generation, manager)
        else:
            manager.mode = "unavailable"

    # -- player start / frame intake ----------------------------------------
    def _ensure_player(self, frame: Frame) -> None:
        content_rows = self._renderer.content_rows(frame.h)
        pixel_height = max(2, content_rows * 2)
        player = self._player
        if player is not None and player.width == frame.w and player.pixel_height == pixel_height and not player.state == "closed":
            return
        if player is not None:
            self._stop_player()
            self._stop_caption_tasks()
            self._reset_caption_state()
            self._caption_url = ""
            self._last_source_url = ""
            self._video_started_at = None
            self._video_t = 0.0
        player = LiveVideoPlayer(
            self.id,
            self._resolver,
            width=frame.w,
            pixel_height=pixel_height,
            fps=12,
            ffmpeg=self._ffmpeg,
            decoder_factory=self._decoder_factory,
            reconnect_base=self._reconnect_base,
            reconnect_max=self._reconnect_max,
            offline_retry=self._offline_retry,
            settings=self._settings,
            synthetic=self._synthetic_test,
        )
        self._player = player
        player.start()
        self._started = True

    def _capture_latest(self) -> None:
        player = self._player
        if player is None:
            return
        latest = player.latest_frame
        if latest is not None and latest is not self._latest:
            self._latest = latest
            self._frame_received_at = time.monotonic()
            if self._video_started_at is None:
                self._video_started_at = latest.timestamp
            self._video_t = max(0.0, latest.timestamp - self._video_started_at)
        source = player.active_source
        if source is not None and source.url != self._last_source_url:
            self._last_source_url = source.url
            self._start_caption_tasks(source)

    def _update_scene(self, dt: float) -> None:
        self._capture_latest()

    @property
    def video_time(self) -> float:
        """Current video clock used to synchronize captions."""
        return self._video_t

    @property
    def player_state(self) -> str:
        return self._player.state if self._player is not None else "idle"

    @property
    def caption_label(self) -> str:
        return self.caption_manager.label

    # -- drawing -------------------------------------------------------------
    def _source_summary_text(self) -> str:
        if self._player is not None:
            summary = self._player.source_summary
            if summary and "FFmpeg is required" not in summary:
                return summary
        return str(self._meta.get("source_summary") or self._meta.get("provider") or "")

    def _draw_live_frame(self, frame: Frame, rendered: AsciiFrame, content_rows: int) -> None:
        cols = min(frame.w, rendered.width)
        for y in range(min(content_rows, rendered.height)):
            src = y * rendered.width
            dst = y * frame.w
            frame.chars[dst:dst + cols] = rendered.chars[src:src + cols]
            frame.styles[dst:dst + cols] = rendered.styles[src:src + cols]

    def _draw_footer_area(
        self,
        frame: Frame,
        content_rows: int,
        cap_rows: int,
        state: str,
        source: Optional[ResolvedSource],
    ) -> None:
        draw_caption_area(
            frame,
            self.caption_manager,
            self._video_t,
            start_row=content_rows,
            rows=cap_rows,
            ascii_only=frame.ascii_only,
            source_text=state.upper() if state == "live" else "RECONNECTING",
        )

    def _draw_scene(self, frame: Frame) -> None:
        if self._closed:
            return
        if self._suspended:
            draw_offline_slate(
                frame, self._meta, "LIVE CHANNEL STANDBY", self._meta.get("source_summary", ""),
                self.time, connecting=False, ascii_only=frame.ascii_only,
            )
            return
        if not self._started and self._player is None:
            self._ensure_player(frame)
        self._capture_latest()
        player = self._player
        state = player.state if player is not None else "idle"
        status = player.status_text if player is not None else "READY"
        summary = self._source_summary_text()
        content_rows = self._renderer.content_rows(frame.h)
        cap_rows = frame.h - content_rows

        # Use the latest frame while live, or briefly while reconnecting.  A
        # stale/offline stream switches to the attractive offline slate.
        frame_age = time.monotonic() - self._frame_received_at if self._latest is not None else 1e9
        show_frame = (
            self._latest is not None
            and state in ("live", "reconnecting")
            and (state == "live" or frame_age <= 5.0)
        )
        if show_frame:
            key = (self._latest.sequence, self._latest.timestamp, frame.w, content_rows)
            if self._rendered is None or key != self._latest_key:
                try:
                    self._rendered = self._renderer.render(
                        self._latest.rgb, self._latest.width, self._latest.height,
                        frame.w, content_rows, timestamp=self._latest.timestamp,
                    )
                    self._latest_key = key
                except Exception:
                    self._rendered = None
            if self._rendered is not None:
                frame.fill(0, 0, frame.w, content_rows, " ", DEFAULT)
                self._draw_live_frame(frame, self._rendered, content_rows)
                if state == "reconnecting":
                    tag = "RECONNECTING"
                    frame.fill(max(0, frame.w - len(tag) - 2), 0, len(tag) + 2, 1, " ", DEFAULT)
                    frame.text(frame.w - len(tag) - 1, 0, tag, YELLOW, max_width=len(tag) + 1)
                self._draw_footer_area(
                    frame, content_rows, cap_rows, state,
                    player.active_source if player is not None else None,
                )
                return

        connecting = state in ("resolving", "connecting", "idle")
        draw_offline_slate(
            frame,
            self._meta,
            status or ("CONNECTING" if connecting else "SOURCE UNAVAILABLE"),
            summary,
            self.time,
            connecting=connecting,
            ffmpeg_missing=(state == "ffmpeg_missing"),
            ascii_only=frame.ascii_only,
        )


def create(
    key: str,
    width: int,
    height: int,
    ascii_only: bool = False,
    rng: Any = None,
    ui_visible: bool = True,
    **kwargs: Any,
) -> LiveTVChannel:
    return LiveTVChannel(
        key, width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible, **kwargs
    )

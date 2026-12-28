"""CH 38 MattFlix Cinema: scheduled and on-demand local movie playback.

The channel starts one FFmpeg decoder only while it is actually watched.  It
uses deterministic wall-clock scheduling for broadcast mode, keeps the bottom
rows free for synchronized movie subtitles, and shows true-black slates when
the library is unconfigured, loading or unavailable.  Guide/menu previews use
the lightweight decoder-free preview and never construct this channel's player.
"""

from __future__ import annotations

import curses
import dataclasses
import os
import signal
import subprocess
import textwrap
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from engine import (
    BaseChannel,
    Frame,
    CYAN,
    DEFAULT,
    DIM,
    GREEN,
    ORANGE,
    RED,
    SELECT_BAR,
    SKY,
    WHITE,
    YELLOW,
)
from app_settings import AppSettingsStore
from up_next import UpNextController
from live_video import (
    AsciiFrame,
    AsciiRenderer,
    CaptionManager,
    LiveRenderSettings,
    LiveVideoPlayer,
    ResolvedSource,
    SourceResolution,
    draw_caption_area,
    find_ffmpeg,
)
from cinema import (
    CINEMA_CHANNEL_META_BY_KEY,
    CINEMA_INTERMISSION_SECONDS,
    VIRTUAL_ACTIVE_KEYS,
    CinemaService,
    MovieEntry,
    MovieSlot,
    SubtitleTrack,
    synthetic_pattern_for_movie,
    synthetic_seed_for_movie,
)
from channels.live_tv import _center_text, _clean_upper, _env_truthy, _wrap_lines


def _clock(seconds: float) -> str:
    value = max(0, int(round(float(seconds))))
    return f"{value // 60:02d}:{value % 60:02d}"


def draw_cinema_slate(
    frame: Frame,
    info: Dict[str, Any],
    status: str,
    source_summary: str,
    t: float,
    *,
    connecting: bool = False,
    ffmpeg_missing: bool = False,
    movie_title: str = "",
    headline: str = "",
    ascii_only: bool = False,
    footer: Optional[str] = None,
) -> None:
    """Draw an attractive true-black cinema slate with honest status."""
    w, h = frame.w, frame.h
    frame.fill(0, 0, w, h, " ", DEFAULT)
    frame.bg_style = None
    if footer is None:
        if str(info.get("linear") or "") == "1":
            footer = "O: OPTIONS  R: START OVER  V: LIVE  W: WATCH LATER  I: INFO"
        else:
            footer = "O: BROWSE  T: SUBTITLES  , .: SEEK  LEFT/RIGHT: GUIDE"
    number = str(info.get("number") or "38").strip()
    station = _clean_upper(info.get("station") or "CINE")
    name = _clean_upper(info.get("name") or "MATTFLIX CINEMA")
    blink = int(float(t) * 2.0) % 2 == 0
    accent = YELLOW if blink else ORANGE

    if w < 30 or h < 11:
        _center_text(frame, 0, f"CH {number} {station}".strip(), YELLOW)
        _center_text(frame, 1, name, CYAN)
        _center_text(frame, 2, headline or ("LOADING MOVIE" if connecting else "CINEMA SLATE"), accent)
        if movie_title:
            _center_text(frame, 3, _clean_upper(movie_title), WHITE)
        for idx, line in enumerate(_wrap_lines(status, max(8, w - 2), 2)):
            _center_text(frame, 4 + idx, line, WHITE)
        for idx, line in enumerate(_wrap_lines(source_summary, max(8, w - 2), 1)):
            _center_text(frame, 7 + idx, line, DIM)
        return

    inner_x, inner_y = 2, 2
    inner_w, inner_h = w - 4, h - 4
    frame.box(inner_x, inner_y, inner_w, inner_h, YELLOW, double=True)
    title_tag = "MATTFLIX CINEMA"
    _center_text(frame, inner_y + 1, title_tag, YELLOW, x=inner_x + 1, width=inner_w - 2)
    station_tag = f"CH {number}  {station}".strip()
    if w >= 58:
        frame.text(inner_x + 3, inner_y + 1, station_tag, CYAN, max_width=max(0, inner_w // 2))
        signal = "LOADING..." if connecting else ("CINEMA" if blink else "CH 38")
        frame.text(inner_x + inner_w - 3 - len(signal), inner_y + 1, signal, accent, max_width=len(signal) + 2)

    name_y = inner_y + 3
    _center_text(frame, name_y, name, CYAN, x=inner_x + 2, width=inner_w - 4)
    _center_text(
        frame, name_y + 1, "AUTHORIZED LOCAL MOVIE LIBRARY - READ ONLY",
        DIM, x=inner_x + 2, width=inner_w - 4,
    )

    headline_y = name_y + 3
    plate = headline or ("LOADING MOVIE" if connecting else "CINEMA SLATE")
    if ffmpeg_missing:
        plate = "FFMPEG NOT INSTALLED"
    plate_w = min(inner_w - 8, max(24, len(plate) + 8))
    plate_x = inner_x + max(1, (inner_w - plate_w) // 2)
    frame.fill(plate_x, headline_y, plate_w, 1, " ", DEFAULT)
    frame.text(plate_x, headline_y, "[" + plate.center(max(0, plate_w - 2))[: plate_w - 2] + "]", accent, max_width=plate_w)
    y = headline_y + 1
    if ffmpeg_missing:
        _center_text(frame, y, "INSTALL FFMPEG TO DECODE LOCAL MOVIES", RED, x=inner_x + 2, width=inner_w - 4)
        y += 1
    elif movie_title:
        for line in _wrap_lines(movie_title, max(20, inner_w - 10), 2)[:2]:
            _center_text(frame, y, line, WHITE, x=inner_x + 2, width=inner_w - 4)
            y += 1
    y += 1

    body_w = max(20, inner_w - 10)
    body_x = inner_x + max(2, (inner_w - body_w) // 2)
    status_lines = _wrap_lines("STATUS: " + (status or "CINEMA LIBRARY IDLE"), body_w, 2)
    for line in status_lines:
        frame.text(body_x, y, line, WHITE, max_width=body_w)
        y += 1
    y += 1
    source_lines = _wrap_lines("SOURCE: " + (source_summary or "CINEMA LIBRARY NOT CONFIGURED"), body_w, 2)
    for line in source_lines:
        frame.text(body_x, y, line, SKY, max_width=body_w)
        y += 1
    if _env_truthy("CATFLIX_CINEMA_TEST_SOURCE"):
        y += 1
        for line in _wrap_lines("ORIGINAL SYNTHETIC TEST FOOTAGE - NO COPYRIGHTED MEDIA", body_w, 1):
            frame.text(body_x, y, line, GREEN, max_width=body_w)
            y += 1

    strip_y = inner_y + inner_h - 5
    if strip_y > y:
        strip_w = min(inner_w - 8, 46)
        sx = inner_x + max(1, (inner_w - strip_w) // 2)
        ramp = " .:-=+*#%@"
        phase = int(float(t) * 6.0) if connecting else 0
        bar = "".join(ramp[(col + phase) % len(ramp)] for col in range(strip_w))
        frame.text(sx, strip_y, bar, YELLOW if (blink and connecting) else DIM, max_width=strip_w)
        frame.text(
            sx, strip_y + 1,
            "OPENING LOCAL MOVIE" if connecting else "PRIVATE LOCAL CINEMA - ONE DECODER ONLY",
            DIM, max_width=strip_w,
        )

    footer_y = inner_y + inner_h - 2
    if w >= len(footer) + 6:
        _center_text(frame, footer_y, footer, YELLOW, x=inner_x + 2, width=inner_w - 4)
    else:
        short_footer = "O: OPTIONS  V: LIVE" if str(info.get("linear") or "") == "1" else "O: BROWSE  T: SUBS"
        _center_text(frame, footer_y, short_footer, YELLOW, x=inner_x + 2, width=inner_w - 4)


def draw_cinema_bumper_slate(
    frame: Frame,
    info: Dict[str, Any],
    source_summary: str,
    t: float,
    *,
    phase: str,
    movie_title: str = "",
    countdown: float = 0.0,
    ascii_only: bool = False,
) -> None:
    """Draw original MattFlix Cinema continuity: ident, intro or intermission."""
    w, h = frame.w, frame.h
    frame.fill(0, 0, w, h, " ", DEFAULT)
    frame.bg_style = None
    number = str(info.get("number") or "38").strip()
    station = _clean_upper(info.get("station") or "CINE")
    labels = {
        "ident": ("ORIGINAL STATION IDENT", "MATTFLIX CINEMA"),
        "intro": ("MOVIE INTRODUCTION", "UP NEXT"),
        "intermission": ("INTERMISSION", "UP NEXT"),
    }
    right_tag, headline = labels.get(phase, labels["intermission"])
    blink = int(float(t) * 2.0) % 2 == 0
    accent = YELLOW if blink else ORANGE
    if w < 30 or h < 10:
        _center_text(frame, 0, f"CH {number} {station}".strip(), YELLOW)
        _center_text(frame, 1, "MATTFLIX CINEMA", CYAN)
        _center_text(frame, 2, right_tag, accent)
        if movie_title:
            _center_text(frame, 3, _clean_upper(movie_title), WHITE)
        if phase == "intermission":
            _center_text(frame, 4, f"RESUME IN {_clock(countdown)}", SKY)
        return
    inner_x, inner_y = 2, 2
    inner_w, inner_h = w - 4, h - 4
    frame.box(inner_x, inner_y, inner_w, inner_h, YELLOW, double=True)
    frame.text(inner_x + 3, inner_y + 1, f"CH {number} {station}".strip(), CYAN, max_width=max(0, inner_w // 3))
    _center_text(frame, inner_y + 1, "MATTFLIX CINEMA", YELLOW, x=inner_x + 1, width=inner_w - 2)
    if w >= 58:
        frame.text(inner_x + inner_w - 3 - len(right_tag), inner_y + 1, right_tag, accent, max_width=len(right_tag) + 2)
    headline_y = inner_y + 4
    _center_text(frame, headline_y, headline, accent, x=inner_x + 2, width=inner_w - 4)
    body_w = max(20, inner_w - 12)
    body_x = inner_x + max(2, (inner_w - body_w) // 2)
    y = headline_y + 2
    if phase == "ident":
        marquee = " .:-=+*#%@"
        strip = "".join(marquee[(col + int(float(t) * 8.0)) % len(marquee)] for col in range(min(body_w, 44)))
        frame.text(body_x, y, strip, YELLOW, max_width=body_w)
        y += 2
        for line in ("ORIGINAL MATTFLIX CINEMA PRESENTATION", "AUTHORIZED LOCAL MOVIES - CH 38 CINE"):
            _center_text(frame, y, line, CYAN, x=inner_x + 2, width=inner_w - 4)
            y += 1
        y += 1
        if movie_title:
            for line in _wrap_lines("MOVIE INTRODUCTION: " + movie_title, body_w, 2):
                _center_text(frame, y, line, WHITE, x=inner_x + 2, width=inner_w - 4)
                y += 1
    elif phase == "intro":
        _center_text(frame, y, "NOW STARTING", CYAN, x=inner_x + 2, width=inner_w - 4)
        y += 2
        if movie_title:
            for line in _wrap_lines(movie_title, body_w, 2):
                _center_text(frame, y, line, WHITE, x=inner_x + 2, width=inner_w - 4)
                y += 1
        y += 1
        _center_text(frame, y, "ORIGINAL CONTINUITY - MOVIE INTRODUCTION", DIM, x=inner_x + 2, width=inner_w - 4)
    else:
        count_text = _clock(countdown)
        _center_text(frame, y, count_text, WHITE, x=inner_x + 2, width=inner_w - 4)
        y += 2
        if movie_title:
            for line in _wrap_lines("UP NEXT: " + movie_title, body_w, 2):
                _center_text(frame, y, line, CYAN, x=inner_x + 2, width=inner_w - 4)
                y += 1
        y += 1
        ramp = " .:-=+*#%@"
        phase_i = int(float(t) * 5.0)
        strip = "".join(ramp[(col + phase_i) % len(ramp)] for col in range(min(body_w, 44)))
        frame.text(body_x, y, strip, DIM, max_width=body_w)
        y += 1
        _center_text(frame, y, "MATTFLIX CINEMA INTERMISSION", DIM, x=inner_x + 2, width=inner_w - 4)
    footer = "O: BROWSE  T: SUBTITLES  LEFT/RIGHT: GUIDE"
    footer_y = inner_y + inner_h - 2
    _center_text(frame, footer_y, footer, YELLOW, x=inner_x + 2, width=inner_w - 4)


class CinemaChannel(BaseChannel):
    """CH 38 scheduled/on-demand local movie channel backed by the shared player."""

    def __init__(
        self,
        key: str,
        width: int,
        height: int,
        ascii_only: bool = False,
        rng: Any = None,
        ui_visible: bool = True,
        *,
        service: Optional[CinemaService] = None,
        settings: Optional[LiveRenderSettings] = None,
        ffmpeg: Optional[str] = None,
        offline_retry: float = 12.0,
    ) -> None:
        meta = CINEMA_CHANNEL_META_BY_KEY.get(key)
        if meta is None or meta.get("enabled") != "1":
            raise KeyError(f"Unknown or reserved cinema channel: {key!r}")
        self.id = key
        self.number = int(meta.get("number") or 38)
        self.name = meta.get("name", key)
        self.station = meta.get("station", "CINE")
        self.tagline = meta.get("tagline", "")
        self._meta = meta
        self._virtual_linear = bool(key in VIRTUAL_ACTIVE_KEYS)
        base_settings = settings or LiveRenderSettings.from_env()
        overrides: Dict[str, Any] = {}
        if "CATFLIX_CINEMA_HIGH_CONTRAST" in os.environ:
            overrides["high_contrast"] = _env_truthy("CATFLIX_CINEMA_HIGH_CONTRAST")
        if "CATFLIX_CINEMA_COLOR" in os.environ:
            overrides["color"] = not (str(os.environ.get("CATFLIX_CINEMA_COLOR", "")).strip().lower() in ("0", "false", "no", "off"))
        self._settings = dataclasses.replace(base_settings, **overrides) if overrides else base_settings
        self._renderer = AsciiRenderer(self._settings)
        self.service = service or CinemaService()
        self._ffmpeg = find_ffmpeg() if ffmpeg is None else ffmpeg
        self._offline_retry = max(0.1, float(offline_retry))

        self._player: Optional[LiveVideoPlayer] = None
        self._started = False
        self._suspended = False
        self._closed = False
        self._latest: Optional[Any] = None
        self._latest_key: Tuple[int, float, int, int] = (-1, 0.0, 0, 0)
        self._rendered: Optional[AsciiFrame] = None
        self._video_started_at: Optional[float] = None
        self._base_position = 0.0
        self._video_t = 0.0
        self._frame_received_at = 0.0

        self._movie: Optional[MovieEntry] = None
        self._slot: Optional[MovieSlot] = None
        self._on_demand = False
        self._manual_movie_id: Optional[str] = None
        self._pending_start: Optional[float] = None
        self._materialized_path: Optional[str] = None
        self._using_remote_decode = False
        self._materialize_error = ""
        self._loading = False
        self._loading_status = ""
        self._materialize_generation = 0
        self._materialize_thread: Optional[threading.Thread] = None
        self._catalog_attempted = False
        self._catalog_loading = False
        self._catalog_error = ""
        self._catalog_thread: Optional[threading.Thread] = None
        self._ended_on_demand = False
        self._up_next = UpNextController()
        self._return_to_detail_movie_id = ""
        self._last_progress_save = 0.0
        self._progress_lock = threading.Lock()

        self._subtitle_lock = threading.Lock()
        self.caption_manager = CaptionManager(
            mode="unavailable",
            unavailable_lines=("NO MOVIE SUBTITLES", "PRESS T TO SELECT TRACK"),
        )
        self._subtitle_track_id = "off"
        self._subtitle_generation = 0
        self._subtitle_thread: Optional[threading.Thread] = None
        self._subtitle_procs_lock = threading.Lock()
        self._subtitle_procs: List[subprocess.Popen[Any]] = []

        # Virtual Linear TV session state.  Start Over is an independent
        # playback session and never edits the persisted broadcast schedule.
        self._virtual_start_over = False
        self._start_over_pending = False
        self._start_over_slot: Optional[Any] = None
        self._ended_start_over = False
        self._overlay_mode = ""
        self._menu_selected = 0
        self._virtual_notice = ""
        self._virtual_notice_until = 0.0
        self._pending_action: Optional[Dict[str, Any]] = None
        self._info_movie_id = ""
        self._info_record: Optional[Dict[str, Any]] = None
        self._info_poster = ""
        self._info_error = ""
        self._info_loading = False
        self._info_generation = 0
        self._info_thread: Optional[threading.Thread] = None
        self._info_cache: Dict[str, Dict[str, Any]] = {}
        super().__init__(width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible)

    # -- lifecycle -----------------------------------------------------------
    def _init_scene(self) -> None:
        # No catalog scan, SSH call, FFmpeg or decoder starts on construction.
        return

    def _unavailable_manager(self, line1: str, line2: str = "") -> CaptionManager:
        lines = (line1,) if not line2 else (line1, line2)
        return CaptionManager(mode="unavailable", unavailable_lines=lines)

    def _stop_subtitle_tasks(self) -> None:
        self._subtitle_generation += 1
        with self._subtitle_procs_lock:
            procs = list(self._subtitle_procs)
            self._subtitle_procs.clear()
        for proc in procs:
            try:
                if proc.poll() is None:
                    os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
                    try:
                        proc.wait(timeout=0.3)
                    except Exception:
                        os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except (OSError, ProcessLookupError, AttributeError):
                try:
                    proc.kill()
                except OSError:
                    pass
        thread = self._subtitle_thread
        self._subtitle_thread = None
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=0.4)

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
        self._video_started_at = None

    def _stop_info_worker(self) -> None:
        self._info_generation += 1
        thread = self._info_thread
        self._info_thread = None
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=0.15)
        self._info_loading = False

    def _stop_pending_work(self) -> None:
        self._materialize_generation += 1
        thread = self._materialize_thread
        self._materialize_thread = None
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=0.15)
        self._loading = False
        self._loading_status = ""
        try:
            self.service.stop_active_transfers()
        except Exception:
            pass
        cthread = self._catalog_thread
        self._catalog_thread = None
        if cthread is not None and cthread.is_alive() and cthread is not threading.current_thread():
            cthread.join(timeout=0.15)
        self._catalog_loading = False

    def _current_position(self) -> float:
        player = self._player
        if player is not None and self._latest is not None and self._video_started_at is not None:
            elapsed = max(0.0, float(self._latest.timestamp) - self._video_started_at)
            pos = self._base_position + elapsed
        elif self._started:
            pos = self._base_position
        else:
            pos = self._base_position
        movie = self._movie
        if movie is not None and movie.duration_known:
            pos = min(pos, movie.effective_duration)
        return max(0.0, pos)

    def _save_progress(self, finished: bool = False) -> None:
        movie = self._movie
        if movie is None:
            return
        pos = self._current_position()
        try:
            self.service.record_progress(movie, pos, finished=finished, persist=True)
        except Exception:
            pass
        self._last_progress_save = time.monotonic()

    def _autosave_progress(self) -> None:
        if self._movie is None or not self._started or self._closed:
            return
        now = time.monotonic()
        if now - self._last_progress_save < 2.0:
            return
        player = self._player
        state = player.state if player is not None else ""
        if state not in ("live", "connecting", "resolving"):
            return
        self._save_progress(False)

    def _resize_scene(self) -> None:
        if self._closed:
            return
        if self._player is not None or self._started:
            pos = self._current_position()
            was_on_demand = self._on_demand
            self._stop_player()
            if was_on_demand:
                self._pending_start = pos
        # A resize while waiting for a remote fetch keeps the fetch; the next
        # draw starts the decoder with the new terminal geometry.

    def suspend(self) -> None:
        """Stop decoding/SSH/extraction while the guide/browser is open."""
        if self._closed:
            return
        self._suspended = True
        if self._movie is not None and self._started:
            pos = self._current_position()
            self._save_progress(False)
            if self._on_demand:
                self._pending_start = pos
            if self._virtual_start_over:
                self._start_over_pending = True
                self._pending_start = pos
        self._stop_player()
        self._stop_subtitle_tasks()
        self._stop_pending_work()

    def resume(self) -> None:
        self._suspended = False

    def close(self) -> None:
        """Stop all decoder, FFmpeg, SSH and subtitle work owned by this channel."""
        if self._closed:
            return
        if self._movie is not None and self._started:
            self._save_progress(False)
        self._closed = True
        self._suspended = True
        self._stop_player()
        self._stop_subtitle_tasks()
        self._stop_pending_work()
        self._stop_info_worker()
        with self._subtitle_lock:
            self.caption_manager = self._unavailable_manager("CINEMA CLOSED")

    def __del__(self) -> None:  # pragma: no cover - best effort fallback
        try:
            self.close()
        except Exception:
            pass

    # -- catalog / schedule / materialization --------------------------------
    def _ensure_catalog(self) -> None:
        if self.service.movies():
            return
        if self._catalog_attempted:
            return
        mode = self.service.library.mode
        if mode == "none":
            self._catalog_attempted = True
            self._catalog_error = ""
            return
        self._catalog_attempted = True
        if mode == "local":
            try:
                self.service.refresh_catalog()
            except Exception as exc:
                self._catalog_error = f"CINEMA CATALOG ERROR: {type(exc).__name__}"
            return
        if mode == "ssh":
            self._catalog_loading = True
            self._catalog_error = ""
            generation = self._materialize_generation
            try:
                self.service.refresh_catalog_async()
            except Exception as exc:
                self._catalog_loading = False
                self._catalog_error = f"CINEMA CATALOG ERROR: {type(exc).__name__}"
                return

            def watch() -> None:
                deadline = time.monotonic() + 60.0
                while time.monotonic() < deadline and not self._closed and not self._suspended:
                    thread = self.service._refresh_thread
                    if thread is None or not thread.is_alive():
                        break
                    time.sleep(0.1)
                if generation == self._materialize_generation:
                    self._catalog_loading = False
                    if not self.service.movies():
                        self._catalog_error = self.service.status or "CINEMA LIBRARY EMPTY"

            thread = threading.Thread(target=watch, name="catflix-cinema-catalog-watch", daemon=True)
            self._catalog_thread = thread
            thread.start()

    def _prepare_and_begin(
        self, frame: Frame, movie: MovieEntry, start_position: float,
        *, on_demand: bool, slot: Optional[MovieSlot] = None,
    ) -> None:
        self._stop_player()
        self._stop_subtitle_tasks()
        self._stop_pending_work()
        self._movie = movie
        self._slot = slot
        self._on_demand = bool(on_demand)
        self._manual_movie_id = movie.movie_id if on_demand else None
        self._ended_on_demand = False
        duration = movie.effective_duration
        pos = max(0.0, float(start_position))
        if movie.duration_known:
            pos = min(pos, max(0.0, duration - 0.5))
        self._base_position = pos
        self._video_t = pos
        self._video_started_at = None
        self._pending_start = None
        self._materialized_path = None
        self._using_remote_decode = False
        self._materialize_error = ""
        if movie.source == "synthetic":
            self._materialized_path = None
            self._start_player_now(frame)
            return
        if movie.source == "local":
            local = self.service.materialize_movie(movie)
            if not local:
                self._materialize_error = "MOVIE FILE NOT FOUND"
                return
            self._materialized_path = local
            self._start_player_now(frame)
            return
        if self.service.library.prefer_remote_decode:
            # Preferred path: decode on the R510 with its existing FFmpeg and
            # stream only small RGB frames over the existing read-only SSH
            # connection.  No movie copy is fetched onto Kali.
            try:
                self.service.library.validate_remote_path(movie.path)
            except ValueError as exc:
                self._materialize_error = f"REMOTE PATH REJECTED: {type(exc).__name__}"
                return
            self._using_remote_decode = True
            self._loading = False
            self._start_player_now(frame)
            return
        # Local-decode fallback: fetch into the private local cache on a
        # worker thread, keeping the draw loop responsive and cancellable.
        self._loading = True
        self._loading_status = "FETCHING MOVIE VIA READ-ONLY SSH"
        generation = self._materialize_generation

        def worker() -> None:
            try:
                path = self.service.materialize_movie(movie)
                err = ""
            except Exception:
                path = None
                err = "MOVIE FETCH FAILED - CHECK READ-ONLY SSH AND R510 LIBRARY"
            if generation != self._materialize_generation or self._closed:
                return
            self._materialized_path = path
            self._materialize_error = err
            self._loading = False

        thread = threading.Thread(target=worker, name="catflix-cinema-fetch", daemon=True)
        self._materialize_thread = thread
        thread.start()

    def _start_player_now(self, frame: Frame) -> None:
        movie = self._movie
        if movie is None or self._closed or self._suspended:
            return
        content_rows = self._renderer.content_rows(frame.h)
        pixel_height = max(2, content_rows * 2)
        start_at = max(0.0, float(self._base_position))
        remote_decode = bool(self._using_remote_decode and movie.source == "ssh")
        if movie.source != "synthetic" and not self._materialized_path and not remote_decode:
            self._materialize_error = "MOVIE FILE NOT AVAILABLE"
            return
        path = self._materialized_path
        synthetic = movie.source == "synthetic"
        duration = movie.effective_duration if movie.duration_known else None
        library = self.service.library
        remote_host = library.ssh_client.host if remote_decode else ""
        remote_ffmpeg = library.remote_ffmpeg if remote_decode else "ffmpeg"
        remote_ssh = library.ssh_client.ssh_bin if remote_decode else "ssh"

        def resolver() -> SourceResolution:
            source = ResolvedSource(
                url=(f"synthetic://{movie.movie_id}" if synthetic else (movie.path if remote_decode else str(path))),
                label=movie.title,
                synthetic=synthetic,
                start_seconds=start_at,
                duration=duration,
                synthetic_seed=synthetic_seed_for_movie(movie),
                synthetic_pattern=synthetic_pattern_for_movie(movie),
                caption_kind="movie",
                remote_host=remote_host,
                remote_ffmpeg=remote_ffmpeg,
                remote_ssh=remote_ssh,
            )
            if synthetic:
                summary = f"SYNTHETIC TEST FOOTAGE - {movie.title}"
            elif remote_decode:
                summary = f"R510 REMOTE DECODE - {movie.title}"
            else:
                summary = f"LOCAL AUTHORIZED MOVIE - {movie.title}"
            return SourceResolution(sources=[source], status="MOVIE READY", source_summary=summary)

        player = LiveVideoPlayer(
            self.id, resolver, width=frame.w, pixel_height=pixel_height, fps=12,
            ffmpeg=self._ffmpeg, reconnect_base=0.3, reconnect_max=1.0,
            offline_retry=self._offline_retry, settings=self._settings,
            synthetic=synthetic, single_shot=True, allow_remote_decode=remote_decode,
        )
        self._player = player
        player.start()
        self._started = True
        self._last_progress_save = time.monotonic()
        self._start_subtitle_worker(movie, start_at_local_path=self._materialized_path)

    def _register_subtitle_proc(self, proc: subprocess.Popen[Any]) -> None:
        with self._subtitle_procs_lock:
            self._subtitle_procs.append(proc)

    def _start_subtitle_worker(self, movie: MovieEntry, start_at_local_path: Optional[str] = None) -> None:
        self._stop_subtitle_tasks()
        track_id = self.service.subtitle_selection(movie)
        self._subtitle_track_id = track_id
        track = self.service.subtitle_track(movie, track_id)
        all_tracks = self.service.subtitle_tracks(movie)
        with self._subtitle_lock:
            if track is None:
                if not all_tracks:
                    self.caption_manager = self._unavailable_manager("NO MOVIE SUBTITLES", "PRESS T TO SELECT TRACK")
                else:
                    self.caption_manager = self._unavailable_manager("SUBTITLES OFF", "PRESS T TO SELECT TRACK")
            elif track.kind == "whisper":
                # Automated Whisper captions always carry the AI caption label.
                self.caption_manager = CaptionManager(mode="whisper", last_error="")
            else:
                # Movie mode shows the CC MOVIE SUBTITLES label immediately;
                # cues appear as soon as the sidecar/embedded worker finishes.
                self.caption_manager = CaptionManager(mode="movie", last_error="")
        if track is None:
            return
        generation = self._subtitle_generation
        local_path = start_at_local_path
        worker_manager = self.caption_manager
        whisper_track = track.kind == "whisper"

        def worker() -> None:
            try:
                cues = self.service.load_subtitle_cues(
                    movie, track_id, local_path=local_path, register_proc=self._register_subtitle_proc,
                )
                error = "" if cues else "SUBTITLE TRACK EMPTY OR UNSUPPORTED"
            except Exception as exc:
                cues = []
                error = f"SUBTITLES UNAVAILABLE: {type(exc).__name__}"
            if self._closed or self._suspended or generation != self._subtitle_generation:
                return
            with self._subtitle_lock:
                if generation != self._subtitle_generation or self._closed:
                    return
                if cues:
                    if whisper_track:
                        manager = CaptionManager(mode="whisper")
                        manager.set_ai_cues(cues)
                    else:
                        manager = CaptionManager(mode="movie")
                        manager.set_movie_cues(cues)
                    manager.last_error = ""
                    self.caption_manager = manager
                else:
                    manager = self._unavailable_manager("SUBTITLES UNAVAILABLE", "PRESS T TO SELECT TRACK")
                    manager.last_error = error
                    manager.movie_cues = []
                    self.caption_manager = manager

        thread = threading.Thread(target=worker, name="catflix-cinema-subtitles", daemon=True)
        self._subtitle_thread = thread
        thread.start()

    def _reload_subtitles(self, movie: MovieEntry) -> None:
        if not self._started:
            # The next player start will read the saved selection.
            return
        self._start_subtitle_worker(movie, start_at_local_path=self._materialized_path)

    # -- on-demand controls --------------------------------------------------
    def start_on_demand(
        self, movie_id: str, *, from_beginning: bool = False,
        resume: bool = True, subtitle_track: Optional[str] = None,
    ) -> bool:
        """Select a specific movie for on-demand playback on next draw."""
        if self._closed:
            return False
        movie = self.service.find_movie(movie_id)
        if movie is None:
            # A movie might exist in a cache not yet loaded.
            try:
                self.service.refresh_catalog()
            except Exception:
                pass
            movie = self.service.find_movie(movie_id)
        if movie is None:
            return False
        if subtitle_track is not None:
            if subtitle_track in self.service.subtitle_order(movie):
                self.service.state.set_subtitle(movie.movie_id, subtitle_track, save=True)
        start = 0.0
        if not from_beginning:
            saved = self.service.state.position(movie.movie_id) if resume else 0.0
            if self.service.state.is_finished(movie.movie_id) and saved >= movie.effective_duration - 1.0:
                saved = 0.0
            start = max(0.0, saved)
        self._stop_player()
        self._stop_subtitle_tasks()
        self._stop_pending_work()
        self._on_demand = True
        self._manual_movie_id = movie.movie_id
        self._movie = movie
        self._slot = None
        self._pending_start = start
        self._base_position = start
        self._video_t = start
        self._video_started_at = None
        self._materialized_path = None
        self._materialize_error = ""
        self._loading = False
        self._ended_on_demand = False
        self._up_next.hide()
        self._return_to_detail_movie_id = ""
        with self._subtitle_lock:
            self.caption_manager = self._unavailable_manager("CINEMA READY", "PRESS T TO SELECT TRACK")
        return True

    def _seek_to(self, target: float, *, mark_on_demand: bool = True) -> None:
        movie = self._movie
        if movie is None or self._closed or self._suspended:
            return
        duration = movie.effective_duration
        pos = max(0.0, float(target))
        if movie.duration_known:
            pos = min(pos, max(0.0, duration - 0.5))
        if mark_on_demand:
            self._on_demand = True
            self._manual_movie_id = movie.movie_id
            self._slot = None
        self._stop_player()
        self._base_position = pos
        self._video_t = pos
        self._video_started_at = None
        self._pending_start = pos
        self._ended_on_demand = False
        self._up_next.hide()
        try:
            self.service.record_progress(movie, pos, finished=False, persist=True)
        except Exception:
            pass
        # Captions stay loaded for the same movie; only the player restarts.
        if movie.source == "ssh" and not self._materialized_path:
            self._materialized_path = None

    def seek_relative(self, delta: float) -> float:
        movie = self._movie
        if movie is None:
            return 0.0
        start = self._pending_start if self._pending_start is not None else self._current_position()
        self._seek_to(start + float(delta), mark_on_demand=True)
        return self._base_position

    def restart_from_beginning(self) -> bool:
        if self._movie is None:
            return False
        self._seek_to(0.0, mark_on_demand=True)
        return True

    # -- virtual linear controls -------------------------------------------
    def _set_notice(self, text: str, seconds: float = 2.8) -> None:
        self._virtual_notice = str(text or "")
        self._virtual_notice_until = time.monotonic() + max(0.2, float(seconds))

    def consume_notice(self) -> str:
        if self._virtual_notice and time.monotonic() <= self._virtual_notice_until:
            text = self._virtual_notice
            self._virtual_notice = ""
            return text
        self._virtual_notice = ""
        return ""

    def consume_action(self) -> Optional[Dict[str, Any]]:
        action = self._pending_action
        self._pending_action = None
        return dict(action) if isinstance(action, dict) else None

    @property
    def overlay_open(self) -> bool:
        return bool(self._overlay_mode)

    @property
    def start_over_active(self) -> bool:
        return bool(self._virtual_start_over)

    @property
    def linear(self) -> bool:
        return bool(self._virtual_linear)

    def close_overlay(self) -> bool:
        if not self._overlay_mode:
            return False
        self._overlay_mode = ""
        return True

    def _program_for_actions(self) -> Tuple[Optional[MovieEntry], Optional[Any]]:
        if self._virtual_start_over:
            movie = self._movie
            slot = self._start_over_slot or self._slot
            if movie is None and slot is not None:
                movie = getattr(slot, "movie", None)
            return movie, slot
        if self._virtual_linear:
            live = self.service.slot_at(time.time(), self.id)
            if live is not None:
                return live.movie, live
        movie = self._movie
        slot = self._slot
        if movie is None and slot is not None:
            movie = getattr(slot, "movie", None)
        return movie, slot

    def program_info(self) -> Dict[str, Any]:
        """Return current program details plus verified metadata when loaded."""
        movie, slot = self._program_for_actions()
        number = str(self._meta.get("number") or "").strip()
        name = str(self._meta.get("name") or self.name or "Virtual Channel")
        info: Dict[str, Any] = {
            "channel_key": self.id,
            "channel": f"CH {number} {name}".strip(),
            "title": str(getattr(movie, "title", "") or "NO PROGRAM"),
            "movie_id": str(getattr(movie, "movie_id", "") or ""),
            "description": "",
            "poster": "",
            "genres": [],
            "attribution": "",
            "metadata_source": "",
            "year": 0,
            "runtime": 0,
            "start_ts": float(getattr(slot, "start_ts", 0.0) or 0.0) if slot is not None else 0.0,
            "end_ts": float(getattr(slot, "feature_end_ts", 0.0) or 0.0) if slot is not None else 0.0,
            "mode": "START OVER" if self._virtual_start_over else "LIVE",
            "loading": bool(self._info_loading),
            "error": self._info_error,
        }
        if movie is not None:
            local_genres = [
                str(item) for item in (getattr(movie, "genres", ()) or ())
                if str(item).strip().lower() not in ("cinema", "movie", "series")
            ]
            info["genres"] = local_genres
            if getattr(movie, "media_kind", "") == "episode" and getattr(movie, "series", ""):
                info["series"] = str(getattr(movie, "series", ""))
                info["season"] = int(getattr(movie, "season", 0) or 0)
                info["episode"] = int(getattr(movie, "episode", 0) or 0)
            cached = self._info_cache.get(str(movie.movie_id))
            payload = cached if cached is not None else (
                self._info_record if self._info_movie_id == str(movie.movie_id) else None
            )
            if isinstance(payload, dict):
                info.update({k: v for k, v in payload.items() if k in info})
                info["description"] = str(payload.get("description") or "")
                info["poster"] = str(payload.get("poster") or "")
                info["genres"] = list(payload.get("genres") or local_genres)
                info["attribution"] = str(payload.get("attribution") or "")
                info["metadata_source"] = str(payload.get("source") or "")
                info["year"] = int(payload.get("year") or 0)
                info["runtime"] = int(payload.get("runtime") or 0)
        if not info["description"]:
            if self._info_loading and self._info_movie_id == info["movie_id"]:
                info["description"] = "LOADING VERIFIED METADATA..."
            elif self._info_error:
                info["description"] = self._info_error
            elif movie is not None:
                info["description"] = (
                    "No verified description is loaded. Genre labels are shown only "
                    "when provided by the owner's metadata."
                )
        return info

    def open_program_info(self) -> bool:
        if not self._virtual_linear or self._closed:
            return False
        movie, _slot = self._program_for_actions()
        self._overlay_mode = "info"
        self._stop_info_worker()
        if movie is None:
            self._info_movie_id = ""
            self._info_record = None
            self._info_poster = ""
            self._info_error = "NO SCHEDULED PROGRAM AVAILABLE"
            return True
        movie_id = str(movie.movie_id or "")
        self._info_movie_id = movie_id
        cached = self._info_cache.get(movie_id)
        if cached is not None:
            self._info_record = dict(cached)
            self._info_poster = str(cached.get("poster") or "")
            self._info_error = ""
            self._info_loading = False
            return True
        self._info_record = None
        self._info_poster = ""
        self._info_error = ""
        self._info_loading = True
        generation = self._info_generation

        def worker() -> None:
            meta = getattr(self.service, "metadata_service", None)
            if meta is None:
                try:
                    from metadata import MetadataService
                    meta = MetadataService(
                        state_dir=self.service.library.state_dir,
                        cache_dir=os.path.join(os.path.expanduser("~"), ".cache", "catflix", "metadata"),
                    )
                    self.service.metadata_service = meta
                except Exception:
                    meta = None
            payload: Optional[Dict[str, Any]] = None
            error = ""
            try:
                lookup = meta.lookup(movie) if meta is not None else None
                record = getattr(lookup, "record", None) if lookup is not None else None
                if record is not None:
                    poster = ""
                    try:
                        poster = str(meta.artwork_path(record, "poster") or "")
                    except Exception:
                        poster = ""
                    payload = {
                        "description": str(getattr(record, "overview", "") or ""),
                        "poster": poster,
                        "genres": [str(g) for g in (getattr(record, "genres", ()) or ())],
                        "attribution": str(getattr(record, "attribution", "") or ""),
                        "source": str(getattr(record, "source", "") or ""),
                        "year": int(getattr(record, "year", 0) or 0),
                        "runtime": int(getattr(record, "runtime", 0) or 0),
                    }
                    if not payload["description"]:
                        error = "NO VERIFIED DESCRIPTION IN METADATA"
                else:
                    error = str(getattr(lookup, "message", "") or "NO VERIFIED METADATA AVAILABLE")
            except Exception as exc:
                error = f"METADATA UNAVAILABLE: {type(exc).__name__}"
            if self._closed or generation != self._info_generation:
                return
            self._info_loading = False
            if payload is not None:
                self._info_cache[movie_id] = payload
                self._info_record = dict(payload)
                self._info_poster = str(payload.get("poster") or "")
                self._info_error = ""
            else:
                self._info_record = None
                self._info_poster = ""
                self._info_error = error or "NO VERIFIED METADATA AVAILABLE"

        thread = threading.Thread(target=worker, name="catflix-virtual-info", daemon=True)
        self._info_thread = thread
        thread.start()
        return True

    def start_over(self) -> bool:
        """Play the current live program from the beginning without editing the schedule."""
        if not self._virtual_linear or self._closed or self._suspended:
            return False
        slot = self.service.slot_at(time.time(), self.id)
        if slot is None or bool(getattr(slot, "in_intermission", False)):
            return False
        movie = slot.movie
        try:
            if not self.service.is_movie_available(movie):
                return False
        except Exception:
            return False
        self._stop_player()
        self._stop_subtitle_tasks()
        self._stop_pending_work()
        self._virtual_start_over = True
        self._start_over_pending = True
        self._start_over_slot = slot
        self._ended_start_over = False
        self._ended_on_demand = False
        self._up_next.hide()
        self._on_demand = False
        self._manual_movie_id = str(getattr(movie, "movie_id", "") or "")
        self._movie = movie
        self._slot = slot
        self._pending_start = 0.0
        self._base_position = 0.0
        self._video_t = 0.0
        self._video_started_at = None
        self._materialized_path = None
        self._using_remote_decode = False
        self._materialize_error = ""
        self._loading = False
        with self._subtitle_lock:
            self.caption_manager = self._unavailable_manager("START OVER", "PRESS T TO SELECT TRACK")
        return True

    def go_live(self) -> bool:
        """Return to the live virtual broadcast clock; never edits the schedule."""
        if not self._virtual_linear or self._closed:
            return False
        self._virtual_start_over = False
        self._start_over_pending = False
        self._start_over_slot = None
        self._ended_start_over = False
        self._ended_on_demand = False
        self._stop_player()
        self._stop_subtitle_tasks()
        self._stop_pending_work()
        self._up_next.hide()
        self._on_demand = False
        self._manual_movie_id = None
        self._movie = None
        self._slot = None
        self._pending_start = None
        self._base_position = 0.0
        self._video_t = 0.0
        self._materialized_path = None
        self._using_remote_decode = False
        self._materialize_error = ""
        self._loading = False
        with self._subtitle_lock:
            self.caption_manager = self._unavailable_manager("WATCH LIVE", "PRESS T TO SELECT TRACK")
        return True

    def watch_live(self) -> bool:
        return self.go_live()

    def watch_later_active(self) -> bool:
        movie, _slot = self._program_for_actions()
        if movie is None:
            return False
        try:
            return bool(self.service.state.is_watchlisted(str(getattr(movie, "movie_id", "") or "")))
        except Exception:
            return False

    def toggle_watch_later(self) -> bool:
        movie, _slot = self._program_for_actions()
        if movie is None:
            return False
        try:
            return bool(self.service.toggle_watchlist(movie))
        except Exception:
            try:
                return bool(self.service.state.toggle_watchlist(str(getattr(movie, "movie_id", "") or "")))
            except Exception:
                return False

    def _menu_items(self) -> List[Tuple[str, str]]:
        _movie, _slot = self._program_for_actions()
        live_label = "GO LIVE (RETURN TO BROADCAST)" if self._virtual_start_over else "WATCH LIVE (RESYNC BROADCAST)"
        saved = self.watch_later_active()
        return [
            ("live", live_label),
            ("start_over", "START OVER (CURRENT PROGRAM FROM BEGINNING)"),
            ("watch_later", "WATCH LATER: REMOVE" if saved else "WATCH LATER: ADD"),
            ("info", "PROGRAM INFO, DESCRIPTION AND POSTER"),
            ("cast", "CAST CURRENT PROGRAM (VERIFIED DEVICES)"),
            ("close", "CLOSE MENU"),
        ]

    def _activate_menu(self) -> None:
        items = self._menu_items()
        if not items:
            self._overlay_mode = ""
            return
        selected = max(0, min(len(items) - 1, int(self._menu_selected)))
        action = items[selected][0]
        if action == "live":
            was_start_over = self._virtual_start_over
            self.go_live()
            self._set_notice("GO LIVE" if was_start_over else "WATCH LIVE")
            self._overlay_mode = ""
        elif action == "start_over":
            ok = self.start_over()
            self._set_notice("START OVER" if ok else "START OVER UNAVAILABLE")
            if ok:
                self._overlay_mode = ""
        elif action == "watch_later":
            active = self.toggle_watch_later()
            self._set_notice("ADDED TO WATCH LATER" if active else "REMOVED FROM WATCH LATER")
            self._overlay_mode = ""
        elif action == "info":
            self.open_program_info()
        elif action == "cast":
            movie, _slot = self._program_for_actions()
            if movie is None:
                self._set_notice("NO PROGRAM TO CAST")
            else:
                self._pending_action = {
                    "action": "cast",
                    "movie_id": str(getattr(movie, "movie_id", "") or ""),
                    "title": str(getattr(movie, "title", "") or "Program"),
                }
                self._set_notice("CHOOSE A VERIFIED CAST DESTINATION")
            self._overlay_mode = ""
        else:
            self._overlay_mode = ""

    def _handle_overlay_key(self, key: int) -> bool:
        if key == 27 or key in (ord("o"), ord("O")):
            if self._overlay_mode == "info" and key in (ord("o"), ord("O")):
                self._overlay_mode = ""
                return True
            self._overlay_mode = ""
            return True
        if self._overlay_mode == "info":
            if key in (ord("i"), ord("I"), 10, 13, curses.KEY_ENTER, ord(" ")):
                self._overlay_mode = ""
            return True
        items = self._menu_items()
        if items and key in (curses.KEY_UP, ord("k"), ord("K")):
            self._menu_selected = (self._menu_selected - 1) % len(items)
            return True
        if items and key in (curses.KEY_DOWN, ord("j"), ord("J")):
            self._menu_selected = (self._menu_selected + 1) % len(items)
            return True
        if key in (10, 13, curses.KEY_ENTER, ord(" ")):
            self._activate_menu()
            return True
        if key in (ord("i"), ord("I")):
            self.open_program_info()
            return True
        if key in (ord("r"), ord("R")):
            ok = self.start_over()
            self._set_notice("START OVER" if ok else "START OVER UNAVAILABLE")
            if ok:
                self._overlay_mode = ""
            return True
        if key in (ord("v"), ord("V")):
            was = self._virtual_start_over
            self.go_live()
            self._set_notice("GO LIVE" if was else "WATCH LIVE")
            self._overlay_mode = ""
            return True
        if key in (ord("w"), ord("W")):
            active = self.toggle_watch_later()
            self._set_notice("ADDED TO WATCH LATER" if active else "REMOVED FROM WATCH LATER")
            self._overlay_mode = ""
            return True
        return True

    def handle_key(self, key: int) -> bool:
        if self._closed or self._suspended:
            return False
        if self._up_next.visible:
            action = self._up_next.handle_key(key)
            if action == "play":
                self._continue_up_next()
            elif action == "cancel":
                self._cancel_up_next()
            return True
        if self._overlay_mode:
            return self._handle_overlay_key(key)
        movie = self._movie
        if self._virtual_linear:
            if key in (ord("o"), ord("O")):
                self._overlay_mode = "menu"
                self._menu_selected = 0
                return True
            if key in (ord("i"), ord("I")):
                self.open_program_info()
                return True
            if key in (ord("r"), ord("R")):
                if self._materialize_error:
                    self._materialize_error = ""
                    self._catalog_attempted = False if not self.service.movies() else self._catalog_attempted
                    self._set_notice("RETRYING PROGRAM")
                    return True
                ok = self.start_over()
                self._set_notice("START OVER" if ok else "START OVER UNAVAILABLE")
                return True
            if key in (ord("v"), ord("V")):
                was = self._virtual_start_over
                self.go_live()
                self._set_notice("GO LIVE" if was else "WATCH LIVE")
                return True
            if key in (ord("w"), ord("W")):
                active = self.toggle_watch_later()
                self._set_notice("ADDED TO WATCH LATER" if active else "REMOVED FROM WATCH LATER")
                return True
            if key in (ord("b"), ord("B")):
                ok = self.start_over()
                self._set_notice("START OVER" if ok else "START OVER UNAVAILABLE")
                return True
            if key in (ord(","), ord("<"), ord("."), ord(">")):
                self._set_notice("USE R FOR START OVER OR V FOR LIVE")
                return True
        if key in (ord("t"), ord("T")):
            if movie is None:
                return False
            chosen = self.service.cycle_subtitle(movie, save=True)
            self._subtitle_track_id = chosen
            if self._started:
                self._start_subtitle_worker(movie, start_at_local_path=self._materialized_path)
            else:
                with self._subtitle_lock:
                    self.caption_manager = self._unavailable_manager(
                        "SUBTITLE TRACK SELECTED", self.service.subtitle_label(movie, chosen).upper()[:40]
                    )
            return True
        if key in (ord(","), ord("<")):
            if movie is None:
                return False
            self.seek_relative(-10.0)
            return True
        if key in (ord("."), ord(">")):
            if movie is None:
                return False
            self.seek_relative(10.0)
            return True
        if key in (ord("b"), ord("B")):
            if movie is None:
                return False
            self.restart_from_beginning()
            return True
        if key in (ord("r"), ord("R")) and self._materialize_error:
            self._materialize_error = ""
            self._catalog_attempted = False if not self.service.movies() else self._catalog_attempted
            return True
        return False

    # -- continuous playback -------------------------------------------------
    @staticmethod
    def _episode_label(movie: Any) -> str:
        series = str(getattr(movie, "series", "") or "").strip()
        season = int(getattr(movie, "season", 0) or 0)
        episode = int(getattr(movie, "episode", 0) or 0)
        title = str(getattr(movie, "title", "") or "Episode")
        if series and season and episode:
            return f"{series} - S{season:02d}E{episode:02d} {title}"
        return title

    def _schedule_on_demand_end(self) -> None:
        movie = self._movie
        if movie is None or self._ended_on_demand:
            return
        self._ended_on_demand = True
        try:
            self.service.record_progress(
                movie, movie.effective_duration, finished=True, persist=True,
            )
        except Exception:
            pass
        try:
            settings = AppSettingsStore().load()
        except Exception:
            settings = None
        try:
            next_episode = self.service.next_episode(movie)
        except Exception:
            next_episode = None
        if (
            settings is not None and settings.autoplay_next
            and getattr(movie, "media_kind", "") == "episode" and next_episode is not None
        ):
            self._up_next.show_episode(
                next_episode,
                title=self._episode_label(next_episode),
                description=f"Next episode of {movie.series}.",
                countdown=settings.autoplay_countdown,
                destination="local_ascii",
            )
            return
        self._up_next.hide()
        if getattr(movie, "media_kind", "") == "episode":
            self._return_to_detail_movie_id = movie.movie_id

    def _continue_up_next(self) -> None:
        next_id = self._up_next.next_movie_id
        pending_series = self._up_next.movie
        self._up_next.hide()
        if not next_id or not self.start_on_demand(next_id, from_beginning=True):
            # Missing episode file: go back to the series gracefully.
            self._ended_on_demand = True
            if self._movie is not None and getattr(self._movie, "media_kind", "") == "episode":
                self._return_to_detail_movie_id = self._movie.movie_id
            return
        if pending_series is not None:
            self._return_to_detail_movie_id = ""

    def _cancel_up_next(self) -> None:
        movie = self._movie
        self._up_next.hide()
        self._ended_on_demand = True
        if movie is not None and getattr(movie, "media_kind", "") == "episode":
            self._return_to_detail_movie_id = movie.movie_id

    def handle_up_next_spotlight(self, kind: str) -> bool:
        if not self._up_next.visible:
            return False
        action = self._up_next.handle_spotlight(kind)
        if action == "play":
            self._continue_up_next()
        elif action == "cancel":
            self._cancel_up_next()
        return True

    def consume_return_to_detail(self) -> str:
        movie_id = self._return_to_detail_movie_id
        self._return_to_detail_movie_id = ""
        return movie_id

    # -- frame intake / properties ------------------------------------------
    def _capture_latest(self) -> None:
        player = self._player
        if player is None:
            self._video_t = self._base_position
            return
        latest = player.latest_frame
        now = time.monotonic()
        if latest is not None and latest is not self._latest:
            self._latest = latest
            self._frame_received_at = now
            if self._video_started_at is None:
                self._video_started_at = latest.timestamp
        if self._latest is not None and self._video_started_at is not None:
            elapsed = max(0.0, float(self._latest.timestamp) - self._video_started_at)
            pos = self._base_position + elapsed
            if self._movie is not None and self._movie.duration_known:
                pos = min(pos, self._movie.effective_duration)
            self._video_t = max(0.0, pos)
        else:
            self._video_t = self._base_position

    def _update_scene(self, dt: float) -> None:
        self._capture_latest()
        self._autosave_progress()
        if (
            self._on_demand and self._movie is not None and not self._ended_on_demand
            and self._player is not None and self._player.state == "ended"
        ):
            self._schedule_on_demand_end()
        if (
            self._virtual_linear and self._virtual_start_over and self._movie is not None
            and not self._ended_start_over and self._player is not None
            and self._player.state == "ended"
        ):
            self._ended_start_over = True
            self._save_progress(True)
        if self._up_next.visible:
            action = self._up_next.tick(dt)
            if action == "play":
                self._continue_up_next()

    @property
    def video_time(self) -> float:
        """Movie playback clock used to synchronize subtitles."""
        return self._video_t

    @property
    def video_position(self) -> float:
        return self._current_position()

    @property
    def player_state(self) -> str:
        return self._player.state if self._player is not None else "idle"

    @property
    def caption_label(self) -> str:
        with self._subtitle_lock:
            return self.caption_manager.label

    @property
    def current_movie(self) -> Optional[MovieEntry]:
        return self._movie

    @property
    def on_demand(self) -> bool:
        return self._on_demand

    # -- drawing -------------------------------------------------------------
    def _draw_cinema_frame(self, frame: Frame, rendered: AsciiFrame, content_rows: int) -> None:
        cols = min(frame.w, rendered.width)
        for y in range(min(content_rows, rendered.height)):
            src = y * rendered.width
            dst = y * frame.w
            frame.chars[dst:dst + cols] = rendered.chars[src:src + cols]
            frame.styles[dst:dst + cols] = rendered.styles[src:src + cols]

    def _source_summary_text(self) -> str:
        return self.service.source_summary

    def _caption_source_text(self) -> str:
        movie = self._movie
        label = self._subtitle_track_id
        if movie is not None and movie.source == "synthetic":
            return "SYNTHETIC TEST FOOTAGE"
        if label != "off":
            try:
                return _clean_upper(self.service.subtitle_label(movie, label))
            except Exception:
                pass
        if movie is not None and movie.duration_known:
            return f"{_clock(self._video_t)} / {_clock(movie.effective_duration)}"
        return "ON-DEMAND" if self._on_demand else "SCHEDULED"

    def _draw_ended_slate(self, frame: Frame, *, start_over: bool = False) -> None:
        movie = self._movie
        title = movie.title if movie is not None else ""
        if start_over:
            draw_cinema_slate(
                frame, self._meta, "START OVER PROGRAM ENDED - PRESS V OR O FOR WATCH LIVE",
                self.service.source_summary, self.time,
                movie_title=title, headline="START OVER ENDED",
                ascii_only=frame.ascii_only,
                footer="V: WATCH LIVE  O: OPTIONS  LEFT/RIGHT: GUIDE",
            )
            return
        draw_cinema_slate(
            frame, self._meta, "ON-DEMAND MOVIE ENDED - WATCH HISTORY SAVED",
            self.service.source_summary, self.time,
            movie_title=title, headline="MOVIE ENDED",
            ascii_only=frame.ascii_only,
            footer="B: PLAY FROM BEGINNING  O: BROWSE  LEFT/RIGHT: GUIDE  ESC: QUIT",
        )

    @staticmethod
    def _format_air_time(ts: Any) -> str:
        try:
            value = float(ts or 0.0)
        except (TypeError, ValueError):
            value = 0.0
        if value <= 0.0:
            return "--:--"
        return time.strftime("%I:%M %p", time.localtime(value)).lstrip("0")

    def _air_time_text(self, info: Dict[str, Any]) -> str:
        start = self._format_air_time(info.get("start_ts"))
        end = self._format_air_time(info.get("end_ts"))
        if start == "--:--" and end == "--:--":
            return "NO SCHEDULED PROGRAM"
        return f"{start} - {end}"

    def _draw_virtual_menu(self, frame: Frame) -> None:
        w, h = frame.w, frame.h
        frame.fill(0, 0, w, h, " ", DEFAULT)
        frame.bg_style = None
        info = self.program_info()
        items = self._menu_items()
        selected = max(0, min(len(items) - 1, int(self._menu_selected))) if items else 0
        number = str(self._meta.get("number") or "").strip()
        name = _clean_upper(self._meta.get("name") or self.name or "Virtual TV")
        marker = ">" if frame.ascii_only else "\u25b6"
        if w < 38 or h < 12:
            frame.text(0, 0, f"CH {number} {name}"[:w], YELLOW, max_width=w)
            frame.text(0, 1, info["title"][:max(1, w - 2)].upper(), WHITE, max_width=w)
            frame.text(0, 2, f"MODE: {info['mode']}"[:w], CYAN, max_width=w)
            top = 3
            visible = max(1, h - top - 1)
            start = 0 if len(items) <= visible else max(0, min(len(items) - visible, selected - visible // 2))
            for row, idx in enumerate(range(start, min(len(items), start + visible))):
                action, label = items[idx]
                leading = f"{marker} " if idx == selected else "  "
                style = YELLOW if idx == selected else WHITE
                frame.text(0, top + row, (leading + label)[:w], style, max_width=w)
            frame.text(0, h - 1, "UP/DOWN ENTER  O/ESC CLOSE"[:w], SKY, max_width=w)
            return
        inner_x, inner_y = 2, 2
        inner_w, inner_h = w - 4, h - 4
        frame.box(inner_x, inner_y, inner_w, inner_h, YELLOW, double=True)
        frame.text(inner_x + 2, inner_y + 1, f"CH {number}  {name}", YELLOW, max_width=max(0, inner_w - 4))
        right_tag = "VIRTUAL LINEAR TV"
        if len(right_tag) + 12 < inner_w:
            frame.text(inner_x + inner_w - 2 - len(right_tag), inner_y + 1, right_tag, CYAN, max_width=len(right_tag))
        mode_text = (
            "START OVER - INDEPENDENT SESSION" if self._virtual_start_over
            else "LIVE - WALL-CLOCK BROADCAST"
        )
        frame.text(inner_x + 3, inner_y + 3, f"MODE: {mode_text}", CYAN, max_width=max(0, inner_w - 6))
        title = "NOW: " + (_clean_upper(info.get("title") or "NO PROGRAM"))
        frame.text(inner_x + 3, inner_y + 4, title, WHITE, max_width=max(0, inner_w - 6))
        airing = "AIRING: " + self._air_time_text(info)
        frame.text(inner_x + 3, inner_y + 5, airing, SKY, max_width=max(0, inner_w - 6))
        frame.hline(inner_y + 6, inner_x + 2, inner_x + inner_w - 3, "=" if frame.ascii_only else "\u2500", DIM)
        list_y = inner_y + 8
        max_rows = max(1, inner_h - 14)
        start = 0 if len(items) <= max_rows else max(0, min(len(items) - max_rows, selected - max_rows // 2))
        for row, idx in enumerate(range(start, min(len(items), start + max_rows))):
            action, label = items[idx]
            y = list_y + row
            leading = f"{marker} " if idx == selected else "  "
            text = leading + label
            if idx == selected:
                frame.fill(inner_x + 2, y, inner_w - 4, 1, " ", SELECT_BAR)
                frame.text(inner_x + 3, y, text, SELECT_BAR, max_width=max(0, inner_w - 6))
            else:
                frame.text(inner_x + 3, y, text, WHITE, max_width=max(0, inner_w - 6))
        footer_y = inner_y + inner_h - 3
        _center_text(frame, footer_y, "UP/DOWN CHOOSE  ENTER SELECT  O/ESC CLOSE", YELLOW, x=inner_x + 2, width=inner_w - 4)
        _center_text(
            frame, footer_y + 1,
            "START OVER IS INDEPENDENT AND NEVER CHANGES THE BROADCAST SCHEDULE",
            DIM, x=inner_x + 2, width=inner_w - 4,
        )

    def _draw_virtual_info(self, frame: Frame) -> None:
        w, h = frame.w, frame.h
        frame.fill(0, 0, w, h, " ", DEFAULT)
        frame.bg_style = None
        info = self.program_info()
        number = str(self._meta.get("number") or "").strip()
        name = _clean_upper(self._meta.get("name") or self.name or "Virtual TV")
        title = str(info.get("title") or "NO PROGRAM")
        description = str(info.get("description") or "")
        airing = self._air_time_text(info)
        if w < 44 or h < 12:
            y = 0
            frame.text(0, y, f"CH {number} {name} - PROGRAM INFO"[:w], YELLOW, max_width=w)
            y += 1
            frame.text(0, y, _clean_upper(title)[:w], WHITE, max_width=w)
            y += 1
            frame.text(0, y, f"AIRING: {airing}  MODE: {info.get('mode', 'LIVE')}"[:w], SKY, max_width=w)
            y += 1
            if info.get("series"):
                series_line = f"{info['series']} S{int(info.get('season', 0)):02d}E{int(info.get('episode', 0)):02d}"
                frame.text(0, y, series_line[:w], CYAN, max_width=w)
                y += 1
            for line in textwrap.wrap(description, max(12, w))[:max(1, h - y - 2)]:
                frame.text(0, y, line[:w], WHITE, max_width=w)
                y += 1
            if h >= 2:
                frame.text(0, h - 1, "O/I/ESC CLOSE  R START OVER  V LIVE  W WATCH LATER"[:w], YELLOW, max_width=w)
            return
        inner_x, inner_y = 1, 1
        inner_w, inner_h = w - 2, h - 2
        frame.box(inner_x, inner_y, inner_w, inner_h, YELLOW, double=True)
        header = f"CH {number} {name} - PROGRAM INFO"
        frame.text(inner_x + 2, inner_y + 1, header, YELLOW, max_width=max(0, inner_w - 4))
        right_tag = "VIRTUAL LINEAR TV"
        if len(right_tag) + len(header) + 6 < inner_w:
            frame.text(inner_x + inner_w - 2 - len(right_tag), inner_y + 1, right_tag, CYAN, max_width=len(right_tag))
        frame.hline(inner_y + 2, inner_x + 2, inner_x + inner_w - 3, "=" if frame.ascii_only else "\u2500", DIM)
        poster_x, poster_y = inner_x + 3, inner_y + 4
        poster_w = min(24, max(12, w // 4))
        poster_h = min(14, max(4, h - 9))
        poster = str(info.get("poster") or "")
        cells: List[Any] = []
        if poster:
            try:
                from artwork import poster_cells
                cells = poster_cells(poster, poster_w, poster_h, ascii_only=frame.ascii_only)
            except Exception:
                cells = []
        if cells:
            for y_off, row in enumerate(cells[:poster_h]):
                for x_off, cell in enumerate(row[:poster_w]):
                    try:
                        glyph, style = cell
                    except Exception:
                        glyph, style = " ", DIM
                    frame.put(poster_x + x_off, poster_y + y_off, glyph, style)
        else:
            frame.box(poster_x, poster_y, max(4, poster_w), max(3, poster_h), SKY, double=False)
            label = "POSTER LOADING" if info.get("loading") else "NO VERIFIED POSTER"
            _center_text(
                frame, poster_y + max(1, poster_h // 2), label, DIM,
                x=poster_x + 1, width=max(1, poster_w - 2),
            )
        right_x = poster_x + poster_w + 3
        right_w = w - right_x - 3
        if right_w >= 12:
            y = poster_y
            frame.text(right_x, y, "MODE: " + str(info.get("mode") or "LIVE"), CYAN, max_width=right_w)
            y += 1
            for line in textwrap.wrap(_clean_upper(title), right_w)[:2]:
                frame.text(right_x, y, line, WHITE, max_width=right_w)
                y += 1
            frame.text(right_x, y, "AIRING: " + airing, SKY, max_width=right_w)
            y += 1
            if info.get("series"):
                series_line = (
                    f"{info['series']} - S{int(info.get('season', 0)):02d}"
                    f"E{int(info.get('episode', 0)):02d}"
                )
                for line in textwrap.wrap(series_line, right_w)[:2]:
                    frame.text(right_x, y, line, CYAN, max_width=right_w)
                    y += 1
            meta_bits: List[str] = []
            if info.get("year"):
                meta_bits.append(str(int(info["year"])))
            if info.get("runtime"):
                meta_bits.append(f"{int(info['runtime'])} MIN")
            if meta_bits:
                frame.text(right_x, y, " / ".join(meta_bits), SKY, max_width=right_w)
                y += 1
            genres = [str(g) for g in (info.get("genres") or []) if str(g).strip()]
            if genres:
                for line in textwrap.wrap("GENRES: " + ", ".join(genres), right_w)[:2]:
                    frame.text(right_x, y, line, GREEN, max_width=right_w)
                    y += 1
            y += 1
            bottom_limit = inner_y + inner_h - 4
            for line in textwrap.wrap(description, max(12, right_w)):
                if y >= bottom_limit:
                    break
                frame.text(right_x, y, line, WHITE, max_width=right_w)
                y += 1
            attribution = str(info.get("attribution") or "")
            if attribution and y < inner_y + inner_h - 3:
                for line in textwrap.wrap(attribution, max(12, right_w))[:1]:
                    frame.text(right_x, inner_y + inner_h - 4, line, DIM, max_width=right_w)
        footer_y = inner_y + inner_h - 2
        _center_text(
            frame, footer_y,
            "O/I/ESC CLOSE  R: START OVER  V: LIVE  W: WATCH LATER",
            YELLOW, x=inner_x + 2, width=inner_w - 4,
        )

    def _draw_scene(self, frame: Frame) -> None:
        if self._closed:
            return
        if self._suspended:
            draw_cinema_slate(
                frame, self._meta, "CINEMA CHANNEL STANDBY", self.service.source_summary,
                self.time, ascii_only=frame.ascii_only,
            )
            return
        if self._overlay_mode == "menu":
            self._draw_virtual_menu(frame)
            return
        if self._overlay_mode == "info":
            self._draw_virtual_info(frame)
            return

        self._capture_latest()
        self._ensure_catalog()

        # Catalog loading from R510 is asynchronous; show a clear slate.
        if self._catalog_loading:
            draw_cinema_slate(
                frame, self._meta, "READING AUTHORIZED R510 MOVIE LIBRARY - READ ONLY",
                self.service.source_summary, self.time, connecting=True,
                headline="READING MOVIE LIBRARY", ascii_only=frame.ascii_only,
            )
            return
        if self._catalog_error and not self.service.movies():
            draw_cinema_slate(
                frame, self._meta, self._catalog_error, self.service.source_summary,
                self.time, headline="CINEMA LIBRARY UNAVAILABLE", ascii_only=frame.ascii_only,
            )
            return

        now_ts = time.time()
        start_over_active = bool(self._virtual_linear and self._virtual_start_over)

        # Original continuity block between scheduled movies: station ident,
        # upcoming-movie introduction and intermission.  No decoder runs here.
        # Start Over is an independent session and never shows live bumpers.
        broadcast_slot = None if (self._on_demand or start_over_active) else self.service.slot_at(now_ts, self.id)
        if broadcast_slot is not None and broadcast_slot.in_intermission:
            if self._started or self._player is not None:
                self._save_progress(True)
                self._stop_player()
                self._stop_subtitle_tasks()
            self._materialized_path = None
            self._using_remote_decode = False
            self._pending_start = None
            upcoming_slot = self.service.slot_at(broadcast_slot.end_ts + 0.5, self.id)
            next_title = upcoming_slot.movie.title if upcoming_slot is not None else ""
            elapsed = broadcast_slot.intermission_offset
            if elapsed < 7.0:
                phase = "ident"
            elif elapsed < 14.0:
                phase = "intro"
            else:
                phase = "intermission"
            draw_cinema_bumper_slate(
                frame, self._meta, self.service.source_summary, self.time,
                phase=phase, movie_title=next_title,
                countdown=max(0.0, CINEMA_INTERMISSION_SECONDS - elapsed),
                ascii_only=frame.ascii_only,
            )
            return

        if not self._started and self._player is None:
            if self._loading:
                draw_cinema_slate(
                    frame, self._meta, self._loading_status or "FETCHING MOVIE VIA READ-ONLY SSH",
                    self.service.source_summary, self.time, connecting=True,
                    movie_title=self._movie.title if self._movie else "",
                    headline="LOADING MOVIE", ascii_only=frame.ascii_only,
                )
                return
            if self._materialize_error:
                draw_cinema_slate(
                    frame, self._meta, self._materialize_error, self.service.source_summary,
                    self.time, movie_title=self._movie.title if self._movie else "",
                    headline="MOVIE UNAVAILABLE", ascii_only=frame.ascii_only,
                )
                return
            if self._ended_start_over:
                self._draw_ended_slate(frame, start_over=True)
                return
            if self._ended_on_demand:
                self._draw_ended_slate(frame)
                return
            if start_over_active:
                if self._start_over_pending:
                    self._start_over_pending = False
                    start = self._pending_start if self._pending_start is not None else 0.0
                    self._prepare_and_begin(
                        frame, self._movie, max(0.0, float(start)),
                        on_demand=False, slot=self._start_over_slot,
                    )
                elif self._movie is not None and (self._materialized_path or self._using_remote_decode):
                    self._start_player_now(frame)
            elif not self._virtual_linear and self._movie is not None and (self._materialized_path or self._using_remote_decode):
                # A remote fetch finished, or remote decode is ready to start.
                self._start_player_now(frame)
            elif self._on_demand and self._manual_movie_id:
                movie = self._movie if (self._movie and self._movie.movie_id == self._manual_movie_id) else self.service.find_movie(self._manual_movie_id)
                if movie is None:
                    draw_cinema_slate(
                        frame, self._meta, "SELECTED MOVIE NOT FOUND IN LOCAL CATALOG",
                        self.service.source_summary, self.time,
                        headline="MOVIE NOT FOUND", ascii_only=frame.ascii_only,
                    )
                    return
                start = self._pending_start
                if start is None:
                    start = self.service.state.position(movie.movie_id)
                    if self.service.state.is_finished(movie.movie_id) and start >= movie.effective_duration - 1.0:
                        start = 0.0
                self._prepare_and_begin(frame, movie, start, on_demand=True)
            elif self._movie is not None and self._pending_start is not None and self._on_demand:
                self._prepare_and_begin(frame, self._movie, self._pending_start, on_demand=True)
            else:
                slot = broadcast_slot if self._virtual_linear else self.service.slot_at(time.time(), self.id)
                if slot is None:
                    if self._virtual_linear:
                        status = self.service.virtual_channel_status(self.id, now_ts)
                        headline = "VIRTUAL CHANNEL UNAVAILABLE"
                    else:
                        status = self.service.status or "NO AUTHORIZED MOVIES IN LIBRARY"
                        headline = "CINEMA LIBRARY EMPTY" if self.service.library.configured else "CINEMA LIBRARY NOT CONFIGURED"
                    draw_cinema_slate(
                        frame, self._meta, status, self.service.source_summary, self.time,
                        headline=headline, ascii_only=frame.ascii_only,
                    )
                    return
                self._prepare_and_begin(frame, slot.movie, slot.offset, on_demand=False, slot=slot)

        if self._loading and not self._started:
            draw_cinema_slate(
                frame, self._meta, self._loading_status or "FETCHING MOVIE VIA READ-ONLY SSH",
                self.service.source_summary, self.time, connecting=True,
                movie_title=self._movie.title if self._movie else "", headline="LOADING MOVIE",
                ascii_only=frame.ascii_only,
            )
            return
        if not self._started and (self._materialized_path or self._using_remote_decode):
            # Fetch just finished, or remote decode is ready; start the decoder now.
            self._start_player_now(frame)
        if not self._started and self._materialize_error:
            draw_cinema_slate(
                frame, self._meta, self._materialize_error, self.service.source_summary,
                self.time, movie_title=self._movie.title if self._movie else "",
                headline="MOVIE UNAVAILABLE", ascii_only=frame.ascii_only,
            )
            return

        # Broadcast schedule: keep following wall-clock time.  Seeking or
        # playing from beginning enters on-demand mode and does not snap back.
        # Start Over and Go Live are separate virtual session states.
        if self._started and not self._on_demand and not start_over_active:
            now_ts = time.time()
            slot = self.service.slot_at(now_ts, self.id)
            if slot is None and self._virtual_linear:
                self._save_progress(False)
                self._stop_player()
                self._stop_subtitle_tasks()
                self._movie = None
                self._slot = None
                self._manual_movie_id = None
                self._materialized_path = None
                self._using_remote_decode = False
                self._pending_start = None
                draw_cinema_slate(
                    frame, self._meta, self.service.virtual_channel_status(self.id, now_ts),
                    self.service.source_summary, self.time,
                    headline="PROGRAM UNAVAILABLE", ascii_only=frame.ascii_only,
                )
                return
            current = self._movie
            same = (
                current is not None and self._slot is not None and slot is not None
                and slot.movie.movie_id == current.movie_id
                and abs(float(slot.start_ts) - float(self._slot.start_ts)) < 0.5
            )
            if slot is not None and not same:
                ended = self._player is not None and self._player.state == "ended"
                self._save_progress(bool(ended))
                self._prepare_and_begin(frame, slot.movie, slot.offset, on_demand=False, slot=slot)

        player = self._player
        state = player.state if player is not None else "idle"
        status = player.status_text if player is not None else "READY"
        movie = self._movie

        if self._on_demand and state == "ended" and movie is not None and not self._ended_on_demand:
            self._schedule_on_demand_end()
        if start_over_active and state == "ended" and movie is not None and not self._ended_start_over:
            self._ended_start_over = True
            self._save_progress(True)
        if self._up_next.visible:
            self._up_next.render(frame)
            return
        if self._ended_on_demand:
            self._draw_ended_slate(frame)
            return
        if self._ended_start_over:
            self._draw_ended_slate(frame, start_over=True)
            return

        content_rows = self._renderer.content_rows(frame.h)
        cap_rows = frame.h - content_rows
        frame_age = time.monotonic() - self._frame_received_at if self._latest is not None else 1e9
        show_frame = (
            self._latest is not None
            and state in ("live", "ended", "connecting", "resolving")
            and (state != "reconnecting" or frame_age <= 5.0)
            and frame_age <= 5.0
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
                self._draw_cinema_frame(frame, self._rendered, content_rows)
                with self._subtitle_lock:
                    manager = self.caption_manager
                draw_caption_area(
                    frame, manager, self._video_t,
                    start_row=content_rows, rows=cap_rows, ascii_only=frame.ascii_only,
                    source_text=self._caption_source_text(),
                )
                return

        # Connecting/loading/offline/ffmpeg-missing slates.
        connecting = state in ("resolving", "connecting", "idle")
        headline = "LOADING MOVIE" if connecting else "CINEMA SLATE"
        if state == "ffmpeg_missing":
            status = "FFmpeg is required to decode local movies. Install FFmpeg, then tune again."
        draw_cinema_slate(
            frame, self._meta, status or "CINEMA LIBRARY IDLE", self._source_summary_text(),
            self.time, connecting=connecting, ffmpeg_missing=(state == "ffmpeg_missing"),
            movie_title=movie.title if movie else "", headline=headline, ascii_only=frame.ascii_only,
        )


def create(
    key: str,
    width: int,
    height: int,
    ascii_only: bool = False,
    rng: Any = None,
    ui_visible: bool = True,
    **kwargs: Any,
) -> CinemaChannel:
    return CinemaChannel(
        key, width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible, **kwargs
    )

"""CH 38 MattFlix Cinema: scheduled and on-demand local movie playback.

The channel starts one FFmpeg decoder only while it is actually watched.  It
uses deterministic wall-clock scheduling for broadcast mode, keeps the bottom
rows free for synchronized movie subtitles, and shows true-black slates when
the library is unconfigured, loading or unavailable.  Guide/menu previews use
the lightweight decoder-free preview and never construct this channel's player.
"""

from __future__ import annotations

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
    footer: str = "O: BROWSE  T: SUBTITLES  , .: SEEK  LEFT/RIGHT: GUIDE",
) -> None:
    """Draw an attractive true-black cinema slate with honest status."""
    w, h = frame.w, frame.h
    frame.fill(0, 0, w, h, " ", DEFAULT)
    frame.bg_style = None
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
        _center_text(frame, footer_y, "O: BROWSE  T: SUBS", YELLOW, x=inner_x + 2, width=inner_w - 4)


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
        movie = self._movie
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

    def _draw_ended_slate(self, frame: Frame) -> None:
        movie = self._movie
        title = movie.title if movie is not None else ""
        draw_cinema_slate(
            frame, self._meta, "ON-DEMAND MOVIE ENDED - WATCH HISTORY SAVED",
            self.service.source_summary, self.time,
            movie_title=title, headline="MOVIE ENDED",
            ascii_only=frame.ascii_only,
            footer="B: PLAY FROM BEGINNING  O: BROWSE  LEFT/RIGHT: GUIDE  ESC: QUIT",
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

        # Original continuity block between scheduled movies: station ident,
        # upcoming-movie introduction and intermission.  No decoder runs here.
        broadcast_slot = None if self._on_demand else self.service.slot_at(time.time(), self.id)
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
            if self._ended_on_demand:
                self._draw_ended_slate(frame)
                return
            if self._movie is not None and (self._materialized_path or self._using_remote_decode):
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
                slot = self.service.slot_at(time.time(), self.id)
                if slot is None:
                    draw_cinema_slate(
                        frame, self._meta,
                        self.service.status or "NO AUTHORIZED MOVIES IN LIBRARY",
                        self.service.source_summary, self.time,
                        headline="CINEMA LIBRARY EMPTY" if self.service.library.configured else "CINEMA LIBRARY NOT CONFIGURED",
                        ascii_only=frame.ascii_only,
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
        if self._started and not self._on_demand:
            now_ts = time.time()
            slot = self.service.slot_at(now_ts, self.id)
            current = self._movie
            if slot is not None and (current is None or slot.movie.movie_id != current.movie_id):
                ended = self._player is not None and self._player.state == "ended"
                self._save_progress(bool(ended))
                self._prepare_and_begin(frame, slot.movie, slot.offset, on_demand=False, slot=slot)

        player = self._player
        state = player.state if player is not None else "idle"
        status = player.status_text if player is not None else "READY"
        movie = self._movie

        if self._on_demand and state == "ended" and movie is not None and not self._ended_on_demand:
            self._schedule_on_demand_end()
        if self._up_next.visible:
            self._up_next.render(frame)
            return
        if self._ended_on_demand:
            self._draw_ended_slate(frame)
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

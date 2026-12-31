"""Native Qt guide preview adapter for the existing MattFlix engines.

MPV is embedded in one Qt-owned native widget through the shared
``PlaybackSession`` controller. Original ASCII channels use their existing
``channels.create_channel`` animation classes and never start a decoder.
"""

from __future__ import annotations

import os
import queue
import threading
import time
from typing import Any, Dict, Optional, Tuple

from PyQt6.QtCore import QPointF, QRect, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import QWidget

from engine import Frame
from theme import style_hex


class PreviewSurface(QWidget):
    """Aspect-preserving MPV target and renderer for original ASCII channels."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_NativeWindow, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._mode = "status"
        self._status = "Preview is tuning"
        self._channel: Any = None
        self._last_tick = time.monotonic()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._advance)
        self._timer.start(80)

    def set_status(self, message: str) -> None:
        self._mode = "status"
        self._status = str(message or "Preview unavailable")
        self.update()

    def set_video(self) -> None:
        self._mode = "video"
        self._status = ""
        self.update()

    def set_channel(self, channel: Any) -> None:
        if self._channel is not None and self._channel is not channel:
            try:
                self._channel.close()
            except Exception:
                pass
        self._channel = channel
        self._mode = "ascii" if channel is not None else "status"
        self._last_tick = time.monotonic()
        self.update()

    def _advance(self) -> None:
        if self._mode != "ascii" or self._channel is None:
            return
        now = time.monotonic()
        dt = min(0.2, max(0.0, now - self._last_tick))
        self._last_tick = now
        try:
            self._channel.update(dt)
        except Exception:
            self._mode = "status"
            self._status = "Channel animation unavailable"
        self.update()

    def paintEvent(self, event: Any) -> None:  # noqa: N802 - Qt API
        if self._mode == "video":
            # MPV paints directly into this native child window.
            return
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#111113"))
        if self._mode == "ascii" and self._channel is not None:
            frame = Frame(96, 34, ascii_only=False)
            try:
                self._channel.draw(frame)
            except Exception:
                self._mode = "status"
                self._status = "Channel animation unavailable"
            else:
                pixel = max(7, min(13, int(min(self.width() / frame.w, self.height() / frame.h))))
                font = QFont("DejaVu Sans Mono")
                font.setPixelSize(pixel)
                painter.setFont(font)
                metrics = painter.fontMetrics()
                cell_w = max(1, metrics.horizontalAdvance("M"))
                cell_h = max(pixel, metrics.height())
                x0 = max(0, (self.width() - cell_w * frame.w) / 2)
                y0 = max(0, (self.height() - cell_h * frame.h) / 2)
                for row in range(frame.h):
                    base = row * frame.w
                    start = 0
                    while start < frame.w:
                        style = frame.styles[base + start]
                        end = start + 1
                        while end < frame.w and frame.styles[base + end] == style:
                            end += 1
                        text = "".join(frame.chars[base + start:base + end])
                        painter.setPen(QPen(QColor(style_hex(style))))
                        painter.drawText(
                            QPointF(x0 + start * cell_w, y0 + (row + 1) * cell_h - metrics.descent()),
                            text,
                        )
                        start = end
                painter.end()
                return
        painter.setPen(QPen(QColor("#E4B35B")))
        font = QFont("DejaVu Sans")
        font.setPixelSize(max(12, min(22, int(self.height() * 0.075))))
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(
            self.rect().adjusted(18, 14, -18, -14),
            int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap),
            self._status,
        )
        painter.end()


class PlaybackOverlaySurface(QWidget):
    """Native sibling painted above the embedded MPV surface.

    The widget never takes keyboard focus and never intercepts pointer events;
    PrototypeWindow keeps its hit regions and receives all mouse/keyboard input.
    """

    def __init__(self, parent: QWidget, window: Any) -> None:
        super().__init__(parent)
        self._window = window
        self.setAttribute(Qt.WidgetAttribute.WA_NativeWindow, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAutoFillBackground(False)

    def paintEvent(self, event: Any) -> None:  # noqa: N802 - Qt API
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        rect = QRectF(0, 0, self.width(), self.height())
        try:
            self._window._paint_playback_overlay(painter, rect)
        finally:
            painter.end()


class NativeGuidePreview:
    """Debounced preview owner; there is at most one active PlaybackSession."""

    def __init__(self, parent: QWidget, state: Any) -> None:
        self.parent = parent
        self.state = state
        self.surface = PreviewSurface(parent)
        self.surface.hide()
        self.target_key = ""
        self.target_program_start = 0.0
        self.target_program_end = 0.0
        self.session_key = ""
        self.session: Any = None
        self.changed_at = 0.0
        self.generation = 0
        self.failed_key = ""
        self.retry_after = 0.0
        self.pending_key = ""
        self.pending = False
        self.results: "queue.Queue[Tuple[int, str, Dict[str, Any]]]" = queue.Queue()
        self.engaged = False
        self._last_status = ""
        self._start_over = False
        self._ondemand_mount: Any = None
        self._ondemand_mount_key = ""
        self._ondemand_mount_lock = threading.Lock()
        self._resolve_thread: Optional[threading.Thread] = None
        self._settings_store: Any = None
        self.settings: Any = None
        self._load_settings()

    def _load_settings(self) -> None:
        try:
            from app_settings import AppSettingsStore

            path = self.state.env.get("CATFLIX_APP_SETTINGS") if isinstance(self.state.env, dict) else None
            self._settings_store = AppSettingsStore(path=path)
            self.settings = self._settings_store.load()
            self.state.guide_preview_audio = self.settings.guide_preview_mode == "live_audio"
            self.state.guide_preview_enabled = self.settings.guide_preview_mode != "off"
        except Exception:
            self.settings = None

    @property
    def mode(self) -> str:
        return str(getattr(self.settings, "guide_preview_mode", "live_muted") or "live_muted")

    def _save_mode(self, value: str) -> None:
        if self.settings is not None:
            if self._settings_store is not None:
                try:
                    self.settings = self._settings_store.load()
                except Exception:
                    pass
            self.settings.guide_preview_mode = value
            if self._settings_store is not None:
                self._settings_store.save(self.settings)
        self.state.guide_preview_audio = value == "live_audio"

    def toggle_audio(self) -> None:
        if self.mode == "off":
            self._save_mode("live_muted")
        else:
            self._save_mode("live_muted" if self.mode == "live_audio" else "live_audio")
        if self.session is not None:
            try:
                self.session.set_muted(self.mode != "live_audio")
            except Exception:
                pass
        self._set_status("Preview audio on" if self.mode == "live_audio" else "Preview muted")

    def set_audio(self, enabled: bool) -> None:
        mode = "live_audio" if enabled else "live_muted"
        if self.mode == "off" and not enabled:
            return
        self._save_mode(mode)
        if self.session is not None:
            try:
                self.session.set_muted(not enabled)
            except Exception:
                pass
        self._set_status("Preview audio on" if enabled else "Preview muted")

    def set_paused(self, paused: bool) -> None:
        """Keep the embedded player paused state aligned with the UI."""
        if self.session is not None:
            try:
                self.session.set_paused(bool(paused))
            except Exception:
                pass

    def set_muted(self, muted: bool) -> bool:
        """Route the playback mute control to the embedded player."""
        if self.session is not None:
            try:
                return bool(self.session.set_muted(bool(muted)))
            except Exception:
                return False
        return False

    def set_volume(self, volume: int) -> bool:
        """Route the playback volume control to the embedded player."""
        if self.session is not None:
            try:
                setter = getattr(self.session, "set_volume", None)
                if callable(setter):
                    return bool(setter(int(volume)))
            except Exception:
                return False
        return False

    def cycle_subtitles(self) -> str:
        """Cycle embedded captions and return the player's track label."""
        if self.session is not None:
            try:
                return str(self.session.cycle_subtitles())
            except Exception:
                return "SUBTITLES UNAVAILABLE"
        return "NO SUBTITLES"

    def cycle_mode(self) -> None:
        order = ("off", "live_muted", "live_audio")
        self._save_mode(order[(order.index(self.mode) + 1) % len(order)])
        self.state.guide_preview_enabled = self.mode != "off"
        if self.mode == "off":
            self._stop_player()
            self.surface.set_status("Live preview is off")
        elif self.session is not None:
            self.session.set_muted(self.mode != "live_audio")
        self._set_status({"off": "Preview off", "live_muted": "Preview muted", "live_audio": "Preview audio on"}[self.mode])

    def _set_status(self, value: str) -> None:
        self._last_status = str(value)
        if self.surface.isVisible() and self.session is None and self.surface._mode != "ascii":
            self.surface.set_status(self._last_status)

    def _stop_player(self) -> None:
        session = self.session
        self.session = None
        self.session_key = ""
        if session is not None:
            try:
                session.stop()
            finally:
                session.close()

    def close(self) -> None:
        self._stop_player()
        self.surface.set_channel(None)
        self.surface.hide()
        self._close_ondemand_mount()

    def _close_ondemand_mount(self) -> None:
        with self._ondemand_mount_lock:
            mount = self._ondemand_mount
            self._ondemand_mount = None
            self._ondemand_mount_key = ""
        if mount is not None:
            try:
                mount.unmount()
            except Exception:
                pass

    def _ondemand_local_path(self, movie: Any, service: Any) -> str:
        source = str(getattr(movie, "source", "") or "")
        path = str(getattr(movie, "path", "") or "")
        if source == "local":
            return path if path and os.path.isfile(path) else ""
        if source != "ssh":
            return ""
        cinema = getattr(self.state, "_cinema", None)
        library = getattr(cinema, "library", None) if cinema is not None else None
        if library is None:
            return ""
        try:
            library.validate_remote_path(path)
        except Exception:
            return ""
        host = str(getattr(getattr(library, "ssh_client", None), "host", "") or "r510")
        root = str(getattr(library, "remote_root", "") or "/srv/storage/MBMovies/MBDownload")
        mount_key = f"{host}:{root}"
        with self._ondemand_mount_lock:
            mount = self._ondemand_mount
            if mount is None or self._ondemand_mount_key != mount_key:
                old = mount
                mount = None
            else:
                old = None
        if old is not None:
            try:
                old.unmount()
            except Exception:
                pass
        if mount is None:
            from playback import SshfsMount

            candidate = SshfsMount(host, root)
            mounted = candidate.mount()
            if not mounted:
                return ""
            with self._ondemand_mount_lock:
                self._ondemand_mount = candidate
                self._ondemand_mount_key = mount_key
            mount = candidate
        resolve = getattr(service, "resolve_local_path", None)
        try:
            if callable(resolve):
                return str(resolve(movie, mount) or "")
            return str(mount.local_path(path) or "")
        except Exception:
            return ""

    def _resolve_ondemand(self, key: str, start_over: bool) -> Dict[str, Any]:
        movie_id = key.split(":", 1)[1]
        service = getattr(self.state, "ondemand", None)
        if service is None:
            return {"status": "On-demand library unavailable"}
        movie = service.find(movie_id)
        if movie is None:
            return {"status": "Title is not in the catalog"}
        path = self._ondemand_local_path(movie, service)
        if not path or not os.path.isfile(path):
            return {"status": "Title file is unavailable right now"}
        from playback import PlaybackMedia

        info = service.info(movie)
        resume = 0.0 if start_over else float(service.resume_position(movie))
        title = str(info.get("title") or getattr(movie, "title", "Program"))
        duration = float(getattr(movie, "effective_duration", getattr(movie, "duration", 0.0)) or 0.0)
        return {"media": PlaybackMedia(
            kind="movie", title=title, source=path, start_position=resume,
            duration=duration, movie_id=movie_id, schedule_key="ondemand",
        )}

    def update(
        self, *, visible: bool, key: str = "", rect: Optional[QRect] = None,
        fullscreen: bool = False, program_start: float = 0.0, program_end: float = 0.0,
        force: bool = False,
    ) -> None:
        if not visible or (self.mode == "off" and not force):
            self.engaged = False if not visible else self.engaged
            self.surface.hide()
            if not visible:
                self._stop_player()
                self.target_key = ""
            return
        self.engaged = True
        if rect is not None:
            self.surface.setGeometry(rect)
        self.surface.show()
        self._drain_results()

        if key and (key != self.target_key or round(float(program_start)) != round(self.target_program_start)):
            previous_key = self.target_key
            if previous_key and key != previous_key:
                # A new selection is obsolete work for the old decoder. Close
                # it and repaint a clean status immediately, then wait the
                # 800 ms dwell before starting the new player.
                self._stop_player()
                self.surface.set_channel(None)
                self.surface.set_status("Tuning selected channel…")
                self.surface.repaint()
            self.target_key = key
            self.target_program_start = float(program_start or 0.0)
            self.target_program_end = float(program_end or 0.0)
            self.changed_at = time.monotonic()
            self.failed_key = ""
            self._start_over = bool(getattr(self.state, "guide_start_over", False))
            self.state.guide_start_over = False

        if key and bool(getattr(self.state, "guide_start_over", False)):
            self._start_over = True
            if self.session is not None and self.session_key == key:
                try:
                    self.session.seek_absolute(0.0)
                except Exception:
                    pass
                self.state.guide_start_over = False

        is_future = bool(program_start and float(program_start) > time.time() + 1.0)
        if is_future and time.monotonic() - self.changed_at >= 0.8:
            self._stop_player()
            start_label = time.strftime("%I:%M %p", time.localtime(float(program_start))).lstrip("0")
            self._fail(key, f"Upcoming program · starts at {start_label}")
            self.retry_after = float(program_start)
            return
        if program_end and float(program_end) < time.time() - 1.0 and not self._start_over:
            if time.monotonic() - self.changed_at >= 0.8:
                self._stop_player()
                self._fail(key, "Program has ended")
                self.retry_after = time.time() + 30.0
            return

        if self.session is not None:
            try:
                if self.session.ipc is None:
                    self.session.connect_ipc(0.08)
                if self.session.poll() is not None:
                    self._stop_player()
                    self._fail(key, "Stream ended or unavailable")
                elif self.session.buffering():
                    self._set_status("Buffering live preview…")
                elif self.session_key == self.target_key:
                    self.surface.set_video()
            except Exception:
                self._stop_player()
                self._fail(key, "Playback unavailable")

        can_retry = self.failed_key != key or time.monotonic() >= self.retry_after
        if key and not self.pending and self.session_key != key and can_retry and time.monotonic() - self.changed_at >= 0.8:
            self._start_target(key, self._start_over)

        if fullscreen and self.session_key == key:
            self.surface.setGeometry(self.parent.rect())
            if self.session is not None:
                self.surface.set_video()

    def _drain_results(self) -> None:
        while True:
            try:
                generation, key, result = self.results.get_nowait()
            except queue.Empty:
                return
            self.pending = False
            self.pending_key = ""
            if generation != self.generation or key != self.target_key:
                continue
            if result.get("kind") == "ascii":
                self._stop_player()
                self.surface.set_channel(result.get("channel"))
                self.session_key = key
                continue
            if result.get("status"):
                self._fail(key, str(result["status"]))
                continue
            media = result.get("media")
            if media is None:
                self._fail(key, "Program unavailable")
                continue
            self._launch_player(key, media)

    def _fail(self, key: str, message: str) -> None:
        self.failed_key = key
        self.retry_after = time.monotonic() + 15.0
        self.surface.set_status(message)

    def _start_target(self, key: str, start_over: bool) -> None:
        if self.pending:
            return
        self._stop_player()
        self.surface.set_channel(None)
        self.surface.set_status("Tuning selected channel…")
        self.pending = True
        self.pending_key = key
        self.generation += 1
        generation = self.generation
        worker = threading.Thread(
            target=self._resolve_worker,
            args=(generation, key, start_over),
            name="mattflix-guide-preview-resolver",
            daemon=True,
        )
        self._resolve_thread = worker
        worker.start()

    def _resolve_worker(self, generation: int, key: str, start_over: bool) -> None:
        try:
            result = self._resolve(key, start_over)
        except Exception:
            result = {"status": "Preview unavailable"}
        self.results.put((generation, key, result))

    def _bounded_materialize(self, service: Any, movie: Any) -> Any:
        """Resolve remote catalog media with a bounded wait and honest timeout.

        A read-only R510 SSH fetch must never leave the guide preview stuck on
        Tuning forever.  When the remote does not answer quickly, cancel the
        active transfer and report an unavailable state.
        """
        try:
            timeout = max(1.0, float(os.environ.get("CATFLIX_PREVIEW_LIBRARY_TIMEOUT", "6") or 6.0))
        except (TypeError, ValueError):
            timeout = 6.0
        result: Dict[str, Any] = {}
        done = threading.Event()

        def worker() -> None:
            try:
                result["path"] = service.materialize_movie(movie)
            except Exception as exc:
                result["error"] = str(exc) or type(exc).__name__
            finally:
                done.set()

        thread = threading.Thread(target=worker, name="mattflix-preview-materialize", daemon=True)
        thread.start()
        if not done.wait(timeout):
            stopper = getattr(service, "stop_active_transfers", None)
            if callable(stopper):
                try:
                    stopper()
                except Exception:
                    pass
            raise TimeoutError(f"read-only library did not respond in {int(timeout)}s")
        if "error" in result:
            raise RuntimeError(result["error"])
        return result.get("path")

    def _resolve(self, key: str, start_over: bool) -> Dict[str, Any]:
        import channels

        if str(key).startswith("ondemand:"):
            return self._resolve_ondemand(key, start_over)
        from channels import CINEMA_KEYS, LIVE_KEYS
        if key in LIVE_KEYS:
            from live_sources import resolve_channel_sources

            resolution = resolve_channel_sources(key)
            if not resolution.sources:
                return {"status": getattr(resolution, "status", "Live source unavailable") or "Live source unavailable"}
            source = resolution.sources[0]
            from playback import PlaybackMedia

            return {"media": PlaybackMedia(
                kind="live", title=source.label or channels.channel_info(key)["name"],
                source=source.url, is_live=True, seekable=False, channel_key=key,
                http_headers=tuple(getattr(source, "headers", ()) or ()),
            )}
        if key in CINEMA_KEYS:
            service = getattr(self.state, "_cinema", None)
            if service is None:
                return {"status": "Cinema library unavailable"}
            slot = service.slot_at(time.time(), key)
            if slot is None:
                reason = str(service.virtual_channel_status(key, time.time()) or "")
                if any(marker in reason.lower() for marker in ("not configured", "catflix_", "set catflix")):
                    reason = "Cinema preview unavailable"
                return {"status": reason or "No scheduled program available"}
            movie = slot.movie
            position = 0.0 if start_over else max(0.0, float(slot.offset))
            duration = float(getattr(movie, "effective_duration", 0.0) or 0.0)
            if not start_over and duration > 0 and position >= duration:
                return {"status": "Scheduled intermission"}
            try:
                path = self._bounded_materialize(service, movie)
            except Exception as exc:
                reason = str(exc or type(exc).__name__).replace("\n", " ").strip()
                return {"status": f"Scheduled program unavailable · {reason}"[:110]}
            if not path or not os.path.isfile(path):
                return {"status": "Scheduled program unavailable"}
            from playback import PlaybackMedia

            return {"media": PlaybackMedia(
                kind="movie", title=str(getattr(movie, "title", "Program")),
                source=str(path), start_position=position, duration=duration,
                movie_id=str(getattr(movie, "movie_id", "")),
                channel_key=key, schedule_key=key,
            )}
        try:
            channel = channels.create_channel(key, 96, 34, ui_visible=False, cinema_service=getattr(self.state, "_cinema", None))
        except Exception as exc:
            return {"status": f"Channel animation unavailable ({type(exc).__name__})"}
        return {"kind": "ascii", "channel": channel}

    def _launch_player(self, key: str, media: Any) -> None:
        from playback import PlaybackSession, detect_player

        # Never leave an older decoder alive if a completion raced a tune.
        if self.session is not None:
            self._stop_player()
        player = detect_player("mpv", env=os.environ)
        if not player.available:
            self._fail(key, player.reason or "Embedded MPV unavailable")
            return
        try:
            window_id = int(self.surface.winId())
            session = PlaybackSession(
                media, "mpv", availability=player, env=os.environ,
                embed_window_id=window_id, muted=self.mode != "live_audio",
                ipc_connect_timeout=0.08,
            )
            if not session.start():
                self._fail(key, session.error or "Embedded playback unavailable")
                session.close()
                return
        except Exception as exc:
            self._fail(key, "Embedded playback unavailable")
            return
        self.session = session
        self.session_key = key
        self.failed_key = ""
        self.surface.set_video()


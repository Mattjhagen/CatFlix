"""CH 47 Aviation Live: silent authorized airport camera images as ASCII.

The channel reuses the V2.5 live player/offline-slate lifecycle but decodes a
still-image camera feed with optional Pillow instead of FFmpeg.  The default
source is AviationWX.org's public Scappoose Airport camera; the source list is
configurable in :mod:`aviation`.  No audio path exists.
"""

from __future__ import annotations

from typing import Any, Callable, Optional

from engine import DEFAULT, GREEN, SKY, WHITE, YELLOW

from aviation import (
    AVIATION_CHANNEL_META_BY_KEY,
    CameraImageDecoder,
    attribution_for_url,
    refresh_seconds_for_url,
)
from channels.live_tv import LiveTVChannel, draw_offline_slate
from live_video import (
    SyntheticDecoder,
    ResolvedSource,
    SourceResolution,
)
from live_sources import resolve_channel_sources


def aviation_decoder_factory(
    source: ResolvedSource,
    width: int,
    pixel_height: int,
    fps: int,
    *,
    refresh_seconds: Optional[float] = None,
) -> Any:
    """Create the synthetic decoder in test mode, otherwise a camera decoder."""
    if source.synthetic or str(source.url).startswith("synthetic://"):
        return SyntheticDecoder(
            width, pixel_height, fps=fps, seed=source.synthetic_seed,
            pattern=source.synthetic_pattern, start_seconds=source.start_seconds,
            duration=source.duration,
        )
    refresh = refresh_seconds if refresh_seconds is not None else refresh_seconds_for_url(source.url)
    return CameraImageDecoder(
        source.url, width, pixel_height, fps=fps,
        refresh_seconds=refresh, headers=source.headers,
    )


class AviationChannel(LiveTVChannel):
    """A silent aviation camera channel using the shared live player."""

    def __init__(
        self,
        key: str,
        width: int,
        height: int,
        ascii_only: bool = False,
        rng: Any = None,
        ui_visible: bool = True,
        *,
        resolver: Optional[Callable[[], SourceResolution]] = None,
        decoder_factory: Optional[Callable[[ResolvedSource, int, int, int], Any]] = None,
        synthetic: Optional[bool] = None,
        offline_retry: float = 12.0,
        **kwargs: Any,
    ) -> None:
        if key not in AVIATION_CHANNEL_META_BY_KEY:
            raise KeyError(f"Unknown aviation channel: {key!r}")
        # The camera path does not use FFmpeg or Whisper.  A truthy placeholder
        # lets the shared player skip its FFmpeg-required gate; the custom
        # decoder factory handles the image or synthetic source.
        super().__init__(
            key,
            width,
            height,
            ascii_only=ascii_only,
            rng=rng,
            ui_visible=ui_visible,
            resolver=resolver or (lambda: resolve_channel_sources(key)),
            ffmpeg="pillow-image",
            decoder_factory=decoder_factory or aviation_decoder_factory,
            synthetic=synthetic,
            whisper_enabled=False,
            offline_retry=offline_retry,
            **kwargs,
        )

    def _start_caption_tasks(self, source: ResolvedSource) -> None:
        # Aviation cameras are silent still-image feeds; no caption or Whisper
        # worker is started.
        return

    def _draw_footer_area(
        self,
        frame: Any,
        content_rows: int,
        cap_rows: int,
        state: str,
        source: Optional[ResolvedSource],
    ) -> None:
        """Draw attribution and camera identity instead of caption rows."""
        if cap_rows <= 0:
            return
        frame.fill(0, content_rows, frame.w, cap_rows, " ", DEFAULT)
        left = 2 if frame.w >= 40 else 0
        ascii_only = bool(getattr(frame, "ascii_only", False))
        url = source.url if source is not None else ""
        attribution = attribution_for_url(url) if url else self._meta.get("attribution", "Authorized aviation camera feed")
        if ascii_only:
            attribution = attribution.encode("ascii", "replace").decode("ascii")
        attribution = attribution[: max(0, frame.w - left)]
        frame.text(left, content_rows, attribution, SKY, max_width=max(0, frame.w - left))

        tag = "SILENT CAMERA" if state == "live" else "RECONNECTING"
        if frame.w >= len(attribution) + len(tag) + left + 6:
            frame.text(frame.w - len(tag) - 2, content_rows, tag, GREEN if state == "live" else YELLOW, max_width=len(tag) + 1)

        if cap_rows >= 2:
            label = (source.label if source is not None and source.label else self.name).upper()
            if ascii_only:
                label = label.encode("ascii", "replace").decode("ascii")
            frame.text(left, content_rows + 1, label, WHITE, max_width=max(0, frame.w - left))
        if cap_rows >= 3:
            # Keep the remaining reserved rows true black and uncluttered.
            frame.fill(0, content_rows + 2, frame.w, cap_rows - 2, " ", DEFAULT)


def create(
    key: str,
    width: int,
    height: int,
    ascii_only: bool = False,
    rng: Any = None,
    ui_visible: bool = True,
    **kwargs: Any,
) -> AviationChannel:
    return AviationChannel(
        key, width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible, **kwargs
    )

"""CH 21 -- The Old Library (Ambient Collection pilot)."""

from __future__ import annotations

from channels.ambient_collection import build_channel


def create(width: int, height: int, ascii_only: bool = False, rng=None, ui_visible: bool = True):
    return build_channel("old_library", width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible)

"""Channel registry for CatFlix."""

from __future__ import annotations

import importlib
import random
from typing import Any, Dict, List, Optional

CHANNELS: List[Dict[str, str]] = [
    {"key": "mice", "number": "1", "name": "Mouse Hunt", "tagline": "Scurrying mice, cheese, and very good hiding spots."},
    {"key": "birds", "number": "2", "name": "Bird Watch", "tagline": "Flapping wings, landing branches, and drifting feathers."},
    {"key": "aquarium", "number": "3", "name": "Aquarium", "tagline": "Colourful fish, rising bubbles, and swaying plants."},
    {"key": "bugs", "number": "4", "name": "Bug Invasion", "tagline": "Spiders, butterflies, beetles, ants, and sudden flies."},
    {"key": "laser", "number": "5", "name": "Laser Chase", "tagline": "One bright dot. Smooth moves. Total cat focus."},
    {"key": "winter", "number": "6", "name": "Winter Wonderland", "tagline": "Snow, trees, birds, running mice, and a Santa hat."},
    {"key": "city", "number": "7", "name": "Cat City", "tagline": "Cats on patrol: chasing, napping, stretching, and plotting."},
    {"key": "shuffle", "number": "8", "name": "CatFlix Shuffle", "tagline": "A new random scene every 30 to 90 seconds. Never the same show twice."},
]

SCRIPTED_KEYS: List[str] = ["mice", "birds", "aquarium", "bugs", "laser", "winter", "city"]
ALL_KEYS: List[str] = SCRIPTED_KEYS + ["shuffle"]

_MODULES: Dict[str, str] = {
    "mice": "channels.mice",
    "birds": "channels.birds",
    "aquarium": "channels.aquarium",
    "bugs": "channels.bugs",
    "laser": "channels.laser",
    "winter": "channels.winter",
    "city": "channels.city",
}

_ALIASES: Dict[str, str] = {
    "1": "mice", "mouse": "mice", "mice": "mice",
    "2": "birds", "bird": "birds", "birds": "birds",
    "3": "aquarium", "fish": "aquarium", "tank": "aquarium", "aquarium": "aquarium",
    "4": "bugs", "bug": "bugs", "insects": "bugs", "bugs": "bugs",
    "5": "laser", "dot": "laser", "laser": "laser",
    "6": "winter", "snow": "winter", "winter": "winter", "christmas": "winter",
    "7": "city", "cats": "city", "cat": "city", "city": "city",
    "8": "shuffle", "shuffle": "shuffle", "random": "shuffle", "mix": "shuffle",
}


def normalize_channel(value: Optional[str]) -> Optional[str]:
    """Return the canonical channel key for a CLI name or alias."""
    if value is None:
        return None
    return _ALIASES.get(str(value).strip().lower())


def channel_info(key: str) -> Dict[str, str]:
    for info in CHANNELS:
        if info["key"] == key:
            return info
    raise KeyError(key)


def create_channel(
    key: str,
    width: int,
    height: int,
    ascii_only: bool = False,
    rng: Optional[random.Random] = None,
    ui_visible: bool = True,
) -> Any:
    """Create one of the seven scripted scene channels."""
    if key not in _MODULES:
        raise KeyError(f"Unknown scene channel: {key!r}")
    module = importlib.import_module(_MODULES[key])
    return module.create(width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible)

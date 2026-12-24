"""Channel registry for CatFlix."""

from __future__ import annotations

import importlib
import random
from typing import Any, Dict, List, Optional

CHANNELS: List[Dict[str, str]] = [
    {"key": "mice", "number": "1", "name": "Mouse Hunt", "tagline": "Scurrying mice, cheese, twitching whiskers, and very good hiding spots."},
    {"key": "aquarium", "number": "2", "name": "Fish Tank", "tagline": "A sandy floor, rocks, coral, swaying seaweed, fish schools, crabs, and bubbles."},
    {"key": "birds", "number": "3", "name": "Bird Watch", "tagline": "A woodland watch with trees, branches, clouds, nests, flying birds, and falling feathers."},
    {"key": "bugs", "number": "4", "name": "Bug Invasion", "tagline": "A miniature garden of flowers, grass, spiderwebs, butterflies, ants, and fireflies."},
    {"key": "space", "number": "5", "name": "Space Cats", "tagline": "Planets, Saturn-like rings, starfields, comets, spaceships, UFOs, and astronaut cats."},
    {"key": "fireplace", "number": "6", "name": "Christmas Fireplace", "tagline": "A fully furnished living room: brick fireplace, flames, embers, stockings, tree, presents, snow, a sleeping cat, and occasional mice."},
    {"key": "laser", "number": "7", "name": "Laser Chase", "tagline": "Bonus channel: one bright dot. Smooth moves. Total cat focus."},
    {"key": "winter", "number": "8", "name": "Winter Wonderland", "tagline": "Bonus channel: snow, trees, birds, running mice, and a Santa hat."},
    {"key": "city", "number": "9", "name": "Cat City", "tagline": "Bonus channel: cats on patrol, chasing, napping, stretching, and plotting."},
    {"key": "shuffle", "number": "10", "name": "CatFlix Shuffle", "tagline": "A new random scene every 30 to 90 seconds. Never the same show twice."},
]

SCRIPTED_KEYS: List[str] = ["mice", "aquarium", "birds", "bugs", "space", "fireplace", "laser", "winter", "city"]
ALL_KEYS: List[str] = SCRIPTED_KEYS + ["shuffle"]

_MODULES: Dict[str, str] = {
    "mice": "channels.mice",
    "aquarium": "channels.aquarium",
    "birds": "channels.birds",
    "bugs": "channels.bugs",
    "space": "channels.space",
    "fireplace": "channels.fireplace",
    "laser": "channels.laser",
    "winter": "channels.winter",
    "city": "channels.city",
}

_ALIASES: Dict[str, str] = {
    "1": "mice", "mouse": "mice", "mice": "mice", "mouse hunt": "mice", "mouse_hunt": "mice",
    "2": "aquarium", "fish": "aquarium", "tank": "aquarium", "aquarium": "aquarium",
    "fish tank": "aquarium", "fish_tank": "aquarium", "fish-tank": "aquarium", "fishtank": "aquarium",
    "3": "birds", "bird": "birds", "birds": "birds", "bird watch": "birds", "bird_watch": "birds",
    "bird-watch": "birds", "birdwatch": "birds",
    "4": "bugs", "bug": "bugs", "insects": "bugs", "bugs": "bugs", "bug invasion": "bugs",
    "bug_invasion": "bugs", "bug-invasion": "bugs", "buginvasion": "bugs", "garden": "bugs",
    "5": "space", "space": "space", "spacecat": "space", "spacecats": "space",
    "space cats": "space", "space_cats": "space", "space-cats": "space", "cosmos": "space",
    "6": "fireplace", "fire": "fireplace", "fireplace": "fireplace",
    "xmas": "fireplace", "christmas": "fireplace", "santa": "fireplace",
    "christmas fireplace": "fireplace", "christmas_fireplace": "fireplace", "christmas-fireplace": "fireplace",
    "7": "laser", "dot": "laser", "laser": "laser", **{"laser chase": "laser", "laser_chase": "laser"},
    "8": "winter", "snow": "winter", "winter": "winter", "winter wonderland": "winter",
    "9": "city", "cats": "city", "cat": "city", "city": "city", "cat city": "city", "cat_city": "city",
    "0": "shuffle", "10": "shuffle", "shuffle": "shuffle", "random": "shuffle", "mix": "shuffle",
}


def normalize_channel(value: Optional[str]) -> Optional[str]:
    """Return the canonical channel key for a CLI name or alias."""
    if value is None:
        return None
    return _ALIASES.get(str(value).strip().lower())


def channel_info(key: str) -> Dict[str, str]:
    canonical = normalize_channel(key) or key
    for info in CHANNELS:
        if info["key"] == canonical:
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
    """Create one of the scripted scene channels (accepts names and aliases)."""
    key = normalize_channel(key) or key
    if key not in _MODULES:
        raise KeyError(f"Unknown scene channel: {key!r}")
    module = importlib.import_module(_MODULES[key])
    return module.create(width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible)

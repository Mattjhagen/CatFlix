"""Ambient Collection channel factory (CH 20-24, CH 27-33)."""

from __future__ import annotations

from typing import Any, Dict, Tuple

from ambient import AmbientChannel

SPECS: Dict[str, Dict[str, Any]] = {
    "rainy_night": {"number": 20, "name": "Rainy Night", "station": "RAINY", "tagline": "Soft rain on the roof, wet city lights, puddles and a warm window in the dark."},
    "old_library": {"number": 21, "name": "The Old Library", "station": "LIBRY", "tagline": "Tall bookshelves, a rain-streaked window, a warm reading lamp and drifting dust motes."},
    "midnight_express": {"number": 22, "name": "Midnight Express", "station": "EXPRS", "tagline": "A quiet night train carriage with rain on the glass and town lights passing by."},
    "mountain_retreat": {"number": 23, "name": "Mountain Retreat", "station": "MTN", "tagline": "Parallax mountain ridges, pines, a still lake and a cabin under a slowly turning sky."},
    "late_night_cafe": {"number": 24, "name": "Late Night Cafe", "station": "CAFE", "tagline": "A warm all-night cafe: pendant lamps, a rainy window, a cup of coffee and slow steam."},
    "lighthouse": {"number": 27, "name": "Lighthouse", "station": "LIGHT", "tagline": "A lighthouse on the rocks, a slow sweeping beam, stars and rippling sea reflections."},
    "zen_garden": {"number": 28, "name": "Zen Garden", "station": "ZEN", "tagline": "Raked sand, bamboo, a stone lantern, drifting leaves and koi in a quiet pond."},
    "northern_lights": {"number": 29, "name": "Northern Lights", "station": "AUROR", "tagline": "Slow aurora curtains above snowy pines and a frozen reflecting lake."},
    "orbital_observatory": {"number": 30, "name": "Orbital Observatory", "station": "ORBIT", "tagline": "A quiet observatory dome under a drifting starfield, slow orbits and a ringed planet."},
    "back_to_2002": {"number": 31, "name": "Back to 2002", "station": "2002", "tagline": "A warm retro bedroom desk with a glowing CRT, spinning CD, PC tower and city window."},
    "quiet_sanctuary": {"number": 32, "name": "Quiet Sanctuary", "station": "SANCT", "tagline": "Stone arches, stained-glass light beams, flickering candles and still rows of pews."},
    "ocean_sunset": {"number": 33, "name": "Ocean Sunset", "station": "OCEAN", "tagline": "A slow sun arc over layered ocean waves, sun glitter, clouds and a distant sail."},
}


class AmbientCollectionChannel(AmbientChannel):
    season = ""

    def __init__(self, key: str, width: int, height: int, ascii_only: bool = False,
                 rng=None, ui_visible: bool = True, season: str = "") -> None:
        spec = SPECS[key]
        self.id = key
        self.number = int(spec["number"])
        self.name = str(spec["name"])
        self.tagline = str(spec["tagline"])
        self.station = str(spec["station"])
        self.scene_key = key
        super().__init__(width, height, ascii_only=ascii_only, rng=rng,
                         ui_visible=ui_visible, season=season)


def build_channel(key: str, width: int, height: int, ascii_only: bool = False,
                  rng=None, ui_visible: bool = True) -> AmbientCollectionChannel:
    return AmbientCollectionChannel(key, width, height, ascii_only=ascii_only,
                                    rng=rng, ui_visible=ui_visible)


def create(key: str, width: int, height: int, ascii_only: bool = False,
           rng=None, ui_visible: bool = True) -> AmbientCollectionChannel:
    return build_channel(key, width, height, ascii_only=ascii_only,
                         rng=rng, ui_visible=ui_visible)

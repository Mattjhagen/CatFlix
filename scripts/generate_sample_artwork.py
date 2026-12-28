#!/usr/bin/env python3
"""Generate original fictional sample artwork for Midnight captures/tests.

No real movie posters, private media, or copyrighted frames are used.  The
images are abstract Midnight-colour compositions written with the standard
library PNG encoder in ``artwork.py``.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from artwork import encode_png

OUT_DIR = ROOT / "assets" / "midnight"


def _mix(a, b, t):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def make_poster(width: int = 240, height: int = 360) -> bytes:
    pixels = []
    for y in range(height):
        row = []
        ny = y / max(1, height - 1)
        for x in range(width):
            nx = x / max(1, width - 1)
            # Deep black-to-graphite vertical gradient.
            base = _mix((0, 0, 0), (24, 24, 24), ny * 0.9)
            # Amber moon disc.
            mx, my, mr = 0.66, 0.28, 0.17
            dist = math.hypot((nx - mx) * (width / height), ny - my)
            if dist < mr:
                glow = max(0.0, 1.0 - dist / mr)
                base = _mix(base, (231, 173, 88), 0.55 + 0.45 * glow)
            elif dist < mr * 1.35:
                glow = max(0.0, 1.0 - (dist - mr) / (mr * 0.35))
                base = _mix(base, (120, 82, 36), 0.35 * glow)
            # Abstract mountain ridges and a small cat silhouette.
            ridge = 0.72 + 0.07 * math.sin(nx * 9.0) + 0.04 * math.sin(nx * 23.0)
            if ny > ridge:
                base = _mix(base, (18, 30, 42), min(1.0, (ny - ridge) * 9.0))
            if 0.38 < nx < 0.62 and 0.62 < ny < 0.80:
                ear = (0.36 < nx < 0.42 or 0.58 < nx < 0.64) and 0.58 < ny < 0.66
                head = 0.44 < nx < 0.56 and 0.64 < ny < 0.74
                body = 0.41 < nx < 0.59 and 0.72 < ny < 0.81
                if ear or head or body:
                    base = (0, 0, 0)
            # Sparse amber stars.
            seed = (x * 374761393 + y * 668265263) & 0xFFFFFFFF
            if ny < 0.55 and (seed % 1409) == 0:
                base = (232, 232, 232)
            row.append(base)
        pixels.append(row)
    return encode_png(width, height, pixels)


def make_backdrop(width: int = 480, height: int = 270) -> bytes:
    pixels = []
    for y in range(height):
        row = []
        ny = y / max(1, height - 1)
        for x in range(width):
            nx = x / max(1, width - 1)
            base = _mix((0, 0, 0), (18, 18, 18), ny)
            glow = max(0.0, 1.0 - math.hypot(nx - 0.5, (ny - 0.45) * 0.8) * 2.2)
            if glow > 0:
                base = _mix(base, (131, 181, 222), glow * 0.30)
            ridge = 0.76 + 0.05 * math.sin(nx * 7.0 + 1.2)
            if ny > ridge:
                base = _mix(base, (0, 0, 0), min(1.0, (ny - ridge) * 12.0))
            row.append(base)
        pixels.append(row)
    return encode_png(width, height, pixels)


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    poster = OUT_DIR / "sample-poster.png"
    backdrop = OUT_DIR / "sample-backdrop.png"
    poster.write_bytes(make_poster())
    backdrop.write_bytes(make_backdrop())
    print(f"wrote {poster}")
    print(f"wrote {backdrop}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

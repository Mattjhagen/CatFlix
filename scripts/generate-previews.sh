#!/usr/bin/env bash
# Regenerate every README GIF (and the trailer) from the real MattFlix app.
#
# Usage:
#   scripts/generate-previews.sh                # all six channels + trailer
#   scripts/generate-previews.sh --only fish    # one channel (name, key, or number)
#   scripts/generate-previews.sh --only mouse-hunt,space-cats,trailer
#   scripts/generate-previews.sh --fps 12 --duration 8
#
# Dependencies (nothing is installed system-wide by this script):
#   - python3 with Pillow (python3 -m pip install --user Pillow)
#   - tmux
#   - DejaVu Sans Mono fonts (or set CATFLIX_GIF_FONT / CATFLIX_GIF_FONT_BOLD)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PYTHON_BIN="${PYTHON:-python3}"

if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
    echo "python3 was not found. Install Python 3.9+ first." >&2
    exit 1
fi
if ! "$PYTHON_BIN" -c 'import PIL' >/dev/null 2>&1; then
    echo "Pillow is required to render GIFs. Install it for your user account with:" >&2
    echo "  $PYTHON_BIN -m pip install --user Pillow" >&2
    exit 1
fi
if ! command -v tmux >/dev/null 2>&1; then
    echo "tmux is required to record the live app. Install tmux with your package manager first." >&2
    exit 1
fi

exec "$PYTHON_BIN" -u "$ROOT/scripts/record_gifs.py" "$@"
